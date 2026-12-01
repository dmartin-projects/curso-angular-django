# 00 · Entorno de trabajo

> **Objetivo:** dejar tu Mac listo para todo el curso con solo tres instalaciones (Docker Desktop, VS Code y Git) y trabajar dentro de un **contenedor de desarrollo** que ya trae Python con `uv`, Node y los paquetes de sistema de producción; PostgreSQL y los demás servicios, cada uno en su *container*; y el proyecto de práctica creado.
>
> **Documentación oficial:** [Instalar Django](https://docs.djangoproject.com/en/6.1/topics/install/) · [uv](https://docs.astral.sh/uv/) · [Angular: instalación](https://angular.dev/installation) · [Docker Desktop](https://docs.docker.com/desktop/) · [Dev Containers](https://code.visualstudio.com/docs/devcontainers/containers)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está el porqué de cada herramienta que vas a instalar; el resto del módulo son los comandos.

### El problema, con un ejemplo que ya conoces

Tienes en el Mac un proyecto antiguo de la empresa con Django 5.2 y empiezas este curso, que usa Django 6.1. Si instalas paquetes "a pelo" con `pip install` en el Python del sistema, pasan cuatro cosas:

1. **Los proyectos se pisan.** Solo cabe un Django en ese Python. Instalas el 6.1 para el curso y el proyecto antiguo deja de arrancar.
2. **"En mi máquina funciona".** Pones `django>=6.1` en un `requirements.txt`. Tú instalaste la 6.1.2 en octubre; tu compañero instala en diciembre y le toca la 6.1.4, con otro *bug*. Nadie sabe qué versiones exactas tenía el que funcionaba.
3. **Los servicios ensucian el Mac.** Instalar PostgreSQL, Redis y RabbitMQ con Homebrew deja procesos arrancados siempre, versiones distintas de las de producción y una desinstalación que nunca queda limpia.
4. **Los paquetes de sistema no son los del servidor.** Algunas librerías de Python llaman a programas del sistema: WeasyPrint (los PDF, *Portable Document Format*; módulo 21) usa Pango, el OCR (*Optical Character Recognition*) de tickets (módulo 74) usa Tesseract y `python-magic` (módulo 38), libmagic. Con `brew install` tendrías otras versiones que las del servidor, que es Linux, y un test podría pasar en tu Mac y fallar en producción (o al revés).

Cada problema tiene su pieza: un ***virtual environment*** por proyecto (1), un ***lockfile*** con las versiones exactas (2), los servicios en ***containers*** de Docker (3) y un **contenedor de desarrollo** con la misma base y los mismos paquetes que la *image* de producción (4). `uv` se encarga de las dos primeras; Docker Compose, de la tercera; *Dev Containers* (una extensión de VS Code), de la cuarta.

### La idea en una imagen

![Los procesos de tu Mac y los containers de Docker durante el curso](img/00-mapa.svg)

- **Tu código corre en el contenedor de desarrollo** (`dev`): `ng serve` (Angular, puerto 4200) y `runserver` (Django, puerto 8000). Tu carpeta del Mac está montada dentro, así que tienes *hot reload* (guardas en VS Code y se recarga) y el *debugger* del editor: VS Code se conecta al contenedor, y la terminal, las extensiones y Claude Code corren allí.
- **Lo que no es tu código va en sus *containers***: PostgreSQL, Redis, RabbitMQ, S3 y Mailpit. Arrancan con el contenedor de desarrollo; un `docker compose down` (en una terminal del Mac) los para y el Mac queda limpio.
- **Una sola red**: `dev` y los servicios forman un único proyecto de Compose, con una red privada en la que cada *container* encuentra a los demás por el nombre de su servicio: `db`, `redis`… (despacio, en el apartado siguiente).
- **Todo en `localhost`**: dentro de `dev`, `localhost:5432` llega a PostgreSQL y `localhost:6379` a Redis, y tu navegador del Mac ve Django y Angular en `localhost:8000` y `localhost:4200`. La configuración de Django y de Angular es la misma que si todo estuviera instalado en el Mac (cómo se consigue, en el apartado siguiente).
- **Los datos viven en un *volume*** (`pgdata`): puedes borrar y recrear el *container* de PostgreSQL sin perder la base de datos.
- El navegador solo habla con el 4200; `ng serve` reenvía lo que empieza por `/api` a Django con un *proxy* (lo configurarás en el módulo 51).

### Docker Compose en cinco ideas: *container*, proyecto, red, `localhost` y puertos

Las dos viñetas de la red y de `localhost` resumen cinco ideas. Si no has usado mucho Docker, léelas en orden: cada una se apoya en la anterior, y el dibujo las junta al final.

**1. Un *container* es como un ordenador pequeño dentro de tu Mac.** Tiene sus propios archivos, sus propios programas y su propia tarjeta de red, con su dirección IP (*Internet Protocol*). Lo que corre dentro no ve el Mac, y el Mac no ve lo de dentro, salvo por las puertas que abras a propósito (las ideas 3 y 5).

**2. Un proyecto de Compose es un grupo de *containers* que se arrancan y se paran juntos.** Docker Compose lee uno o varios archivos YAML (*YAML Ain't Markup Language*) y los suma. Aquí son dos: `docker-compose.yml` (los servicios: `db`, `redis`, `rabbitmq`, `s3`, `mailpit`) y `.devcontainer/compose.yaml` (añade uno más, `dev`). Un *service* es una entrada de ese YAML; el *container* es el que Docker arranca a partir de ella. La línea `name: biblioteca-dev` le pone nombre al grupo, y de él salen los nombres de todo lo demás:

| Qué | Nombre | Dónde lo ves (terminal del Mac) |
|---|---|---|
| El proyecto | `biblioteca-dev` | `docker compose ls` |
| El *container* del *service* `db` | `biblioteca-dev-db-1` | `docker compose ps` |
| La red | `biblioteca-dev_default` | `docker network ls` |
| El *volume* `pgdata` | `biblioteca-dev_pgdata` | `docker volume ls` |

Como VS Code (al abrir el contenedor de desarrollo) y tus `docker compose …` usan el mismo nombre de proyecto, los dos hablan de los mismos *containers*: si paras `db` desde el Mac, Django lo nota dentro.

**¿Por qué partido en dos archivos?** Porque son dos cosas distintas que cambian por motivos distintos:

| Archivo | Qué lleva | Quién lo usa |
|---|---|---|
| `docker-compose.yml` | Los servicios de apoyo: PostgreSQL, Redis, RabbitMQ, S3 y Mailpit | Tú, con `docker compose …` desde el Mac; y VS Code |
| `.devcontainer/compose.yaml` | Solo `dev`: tu carpeta montada, `socat`, los puertos 8000 y 4200 | VS Code, al abrir el contenedor de desarrollo |

`docker-compose.yml` es el mismo uses o no el contenedor de desarrollo: si un día trabajas sin VS Code, o alguien del equipo prefiere otro editor, los servicios siguen arrancando igual con `docker compose up -d`. Y si cambias algo del entorno de trabajo (otro paquete de sistema, otra extensión), solo tocas `.devcontainer/`, sin riesgo de romper los servicios.

**Quién da la orden de juntarlos.** Ninguno de los dos YAML: la da `devcontainer.json`, con esta línea (las rutas son relativas a `.devcontainer/`, de ahí el `../` del primero):

```jsonc
"dockerComposeFile": ["../docker-compose.yml", "compose.yaml"],
```

Al elegir **Dev Containers: Reopen in Container**, VS Code lee `devcontainer.json` y lanza por debajo un `docker compose` con los dos archivos, en ese orden. A mano, desde `biblioteca/`, sería:

```bash
docker compose -f docker-compose.yml -f .devcontainer/compose.yaml up -d
```

Cada `-f` añade un archivo. Compose los lee en orden y los suma en uno: un servicio que solo está en uno (como `dev`) se añade; uno que estuviera en los dos se completaría con lo del segundo. Después VS Code arranca lo que dice `"runServices"` y se conecta a `"service": "dev"`: por eso tu terminal queda dentro de `dev`. Como el nombre del proyecto (`biblioteca-dev`) está en el primer archivo, todo acaba en el mismo proyecto y en la misma red.

Dos detalles que solo se entienden sabiendo que se suman:

- **`compose.yaml` no funciona solo.** Dice `depends_on: db`, y `db` está en el otro archivo. `docker compose -f .devcontainer/compose.yaml up` falla con `service "dev" depends on undefined service "db"`: para ese archivo suelto, `db` no existe.
- **Las rutas relativas se cuentan desde la carpeta del primer archivo** (la raíz, `biblioteca/`), aunque estén escritas en `.devcontainer/compose.yaml`. Por eso ahí pone `context: .devcontainer` (y no `.`), y `- .:/workspace` monta toda `biblioteca/`, no solo `.devcontainer/`.

![Dos archivos YAML que Compose suma en un solo proyecto, biblioteca-dev](img/00-compose-dos.svg)

Y aunque en la terminal del Mac lances `docker compose ps` solo con el primer archivo (el que Compose lee por defecto en esa carpeta), verás también `dev`: Compose busca los *containers* por el nombre del proyecto, no por el archivo en que se escribieron.

**3. La red del proyecto: los *containers* se llaman por el nombre de su *service*.** Compose crea una red privada para cada proyecto (`biblioteca-dev_default`), sin que la escribas en el YAML, y conecta a ella todos sus *containers*. Cada uno recibe una IP interna (del estilo de `172.18.0.3`), que cambia al recrearlo; por eso nadie la usa. Docker añade a la red un DNS (*Domain Name System*) propio: preguntar por `db` devuelve la IP del *container* de PostgreSQL, preguntar por `redis`, la del de Redis.

Piénsalo como **la centralita de una oficina**: desde dentro, marcas la extensión «db» y suena el teléfono de PostgreSQL; desde la calle, esas extensiones no existen. Otro proyecto de Compose (el de Gastos, más adelante) es otra oficina con su propia centralita: su `db` no es la tuya.

**4. `localhost` es distinto en cada *container*.** `localhost` (la IP `127.0.0.1`) significa «esta misma máquina». En el Mac es el Mac; dentro de `dev`, es `dev`. Así que si Django, que corre dentro de `dev`, se conecta a `localhost:5432`, busca un PostgreSQL **dentro de `dev`**, y ahí no hay ninguno: `Connection refused`.

Hay dos formas de arreglarlo:

- Escribir en la configuración `db:5432` en vez de `localhost:5432`. Funciona, y es lo que harás en producción (módulo 64), pero entonces la configuración de desarrollo depende de Docker, y la de los docs y la de `backend/.env.example` ya no valdría si un día ejecutas algo fuera del contenedor.
- Que haya algo **dentro de `dev`** escuchando en `localhost:5432` y que pase cada conexión a `db:5432` por la red. Es lo que hace `socat`: un programa pequeño que escucha en un puerto y reenvía lo que llega a otra dirección. El contenedor de desarrollo arranca un `socat` por servicio, según la lista `REENVIOS` de `.devcontainer/compose.yaml` (`5432:db:5432 6379:redis:6379 …`).

El curso usa la segunda: `DATABASE_URL=postgres://biblioteca:biblioteca@localhost:5432/biblioteca` vale igual dentro de `dev` que si tuvieras PostgreSQL instalado en el Mac, y Django no sabe que hay un intermediario.

**5. Los puertos publicados: la puerta del Mac hacia un *container*.** La red del proyecto es privada: desde el Mac no se llega a `db` por su nombre. Para eso está `ports:` en el YAML. `"5432:5432"` quiere decir «el puerto 5432 del Mac lleva al 5432 del *container*» (a la izquierda, el Mac; a la derecha, el *container*). Sin esa línea, el *container* solo es accesible desde dentro de la red.

`db` publica el 5432 (por eso un `psql -h localhost` desde la terminal del Mac llega a PostgreSQL) y `dev` publica el 8000 y el 4200 (por eso tu navegador ve Django y Angular). Por esa puerta llega la conexión a la interfaz de red de `dev`, no a su `localhost`: de ahí la regla de arrancar Django y Angular con `0.0.0.0` que verás en el §3.

![Un proyecto de Compose: el Mac, la red biblioteca-dev_default y las tres formas de conectarse](img/00-red.svg)

Los tres caminos del dibujo, en una tabla:

| Quién se conecta | A qué dirección | Cómo llega |
|---|---|---|
| Tu navegador, en el Mac | `localhost:8000` | Por el puerto publicado de `dev`, hasta `runserver` (que escucha en `0.0.0.0`) |
| Django, dentro de `dev` | `localhost:5432` | `socat`, dentro de `dev`, la pasa a `db:5432` por la red del proyecto |
| `psql`, en la terminal del Mac | `localhost:5432` | Por el puerto publicado de `db` |

La misma dirección, `localhost:5432`, llega a PostgreSQL por dos caminos distintos según desde dónde llames.

#### Pruébalo: la red por dentro

📁 Dónde: cuando tengas abierto el contenedor de desarrollo (§3), en `biblioteca/`. Unos comandos en la terminal del Mac y otros en la de VS Code (dentro de `dev`); lo indica cada bloque.

En la **terminal del Mac**, el proyecto, sus *containers* y su red:

```bash
docker compose ps --format 'table {{.Name}}\t{{.Service}}\t{{.Ports}}'
docker network ls --filter name=biblioteca-dev
```

```text
NAME                       SERVICE    PORTS
biblioteca-dev-db-1        db         0.0.0.0:5432->5432/tcp
biblioteca-dev-dev-1       dev        0.0.0.0:4200->4200/tcp, 0.0.0.0:4201->4201/tcp, 0.0.0.0:4873->4873/tcp, 0.0.0.0:8000->8000/tcp
…
NETWORK ID     NAME                     DRIVER    SCOPE
2167ffc55e0a   biblioteca-dev_default   bridge    local
```

(Las líneas de `redis`, `rabbitmq`, `s3` y `mailpit` van en el `…`; tu *network ID* (identificador) será otro.) `0.0.0.0:5432->5432/tcp` es la idea 5: el 5432 del Mac lleva al 5432 de `db`.

En la **terminal de VS Code** (dentro de `dev`), el DNS de la red y los dos `localhost`:

```bash
getent hosts db            # ¿qué IP tiene «db» en la red del proyecto?
getent hosts localhost     # ¿y «localhost», dentro de dev?
PGPASSWORD=biblioteca psql -h db -U biblioteca -tAc 'select 1'          # por la red, con el nombre
PGPASSWORD=biblioteca psql -h localhost -U biblioteca -tAc 'select 1'   # por socat
PGPASSWORD=biblioteca psql -h localhost -p 5433 -U biblioteca -tAc 'select 1'   # 5433: no lo reenvía nadie
ps -eo args | grep [s]ocat | head -2
```

```text
172.18.0.3      db
127.0.0.1       localhost
1
1
psql: error: connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused
	Is the server running on that host and accepting TCP/IP connections?
socat TCP4-LISTEN:5432,bind=127.0.0.1,fork,reuseaddr TCP:db:5432
socat TCP6-LISTEN:5432,bind=[::1],ipv6only=1,fork,reuseaddr TCP:db:5432
```

- `db` tiene una IP de la red del proyecto (la tuya puede acabar en otro número), y `localhost` es `127.0.0.1`, el propio `dev`.
- Los dos `select 1` llegan al mismo PostgreSQL: el primero, directo por la red; el segundo, por `socat`.
- En el 5433 no escucha nadie dentro de `dev`: es exactamente lo que vería Django con `localhost:5432` si no estuviera `socat`.
- Las dos líneas de `socat` son el reenvío del 5432, en IPv4 y en IPv6. Hay un par por cada servicio de `REENVIOS`.

### Y el lado de Python

![pyproject.toml, uv.lock y .venv](img/00-uv.svg)

Piénsalo como **una receta y un ticket de la compra**. `pyproject.toml` es la receta: "Django 6.1, la que haya". `uv.lock` es el ticket: "Django 6.1.2, asgiref 3.12.1, sqlparse…", lo que se compró de verdad. Con el ticket, cualquiera vuelve a la tienda y sale con lo mismo. `.venv/` es la despensa: lo que tienes en casa, y se rellena desde el ticket.

|                       | `pip` + `venv` (lo clásico)                            | `uv` (lo que usa el curso)                                         |
| --------------------- | ------------------------------------------------------ | ------------------------------------------------------------------ |
| *Virtual environment* | Lo creas y lo activas tú (`source .venv/bin/activate`) | Lo crea solo; `uv run` lo usa sin activarlo                        |
| Versiones exactas     | `pip freeze > requirements.txt`, a mano                | `uv.lock`, siempre al día                                          |
| Versión de Python     | La que tengas instalada                                | `uv python install 3.13`, y `.python-version` la fija por proyecto |
| Velocidad             | Segundos o minutos                                     | Milisegundos (*cache* global)                                      |

### Los laboratorios (Pruébalo)

Cada módulo trae en esta sección 0 un **Pruébalo**: un ejemplo pequeño que ejecutas para ver la idea funcionando antes de leer el detalle. Todos siguen las mismas reglas:

- **Cada Pruébalo es un laboratorio aparte.** Nunca va dentro de la biblioteca (`biblioteca/`) ni de Gastos (`proyecto/`), salvo que el texto lo diga. Lo puedes borrar al terminar sin romper nada.
- **Cada uno en su carpeta, junto a la del curso:** `~/cursos/labs/<NN>-<nombre>/`, donde `NN` es el número del módulo (`~/cursos/labs/07-orm/`, `~/cursos/labs/70-huella/`).
- **Cada Pruébalo empieza con una línea 📁 Dónde:** la carpeta, los archivos que creas en ella y lo que necesitas tener arrancado.
- **Dentro y fuera, la misma carpeta.** `~/cursos/labs` del Mac está montada en el contenedor de desarrollo en la misma ruta (`~/cursos/labs`; dentro, `~` es `/home/dev`): los laboratorios de Python, Node y Angular se ejecutan en la terminal de VS Code y sus archivos los ves también en el Finder.

| Tipo de laboratorio                     | Qué necesitas                          | Cómo se ejecuta                                           |
| --------------------------------------- | -------------------------------------- | --------------------------------------------------------- |
| Python o Django en un solo archivo      | Solo `uv`                              | `uv run --with "django==6.1.*" python archivo.py`         |
| Python estándar                         | Python 3.13                            | `python3 archivo.py`                                      |
| Un *spec* o un *component* de Angular   | La app `angular-lab` (se crea una vez) | `ng test --watch=false --include=src/app/archivo.spec.ts` |
| TypeScript o RxJS sin Angular           | Su carpeta, con `npm init -y`          | `npx tsx archivo.ts`                                      |
| Con PostgreSQL, nginx u otros servicios | Docker Desktop arrancado               | Lo que diga su línea **Dónde**                            |

**Python y Django en un solo archivo.** No necesitas proyecto, ni *virtual environment*, ni `startproject`. `uv run --with django==6.1.*` instala las *dependencies* en la *cache* de uv solo para esa ejecución (la primera vez tarda unos segundos; las siguientes, nada) y no deja nada en la carpeta. Django se configura dentro del propio archivo con `settings.configure()` y una base de datos SQLite en memoria (`"NAME": ":memory:"`), así que cada ejecución empieza vacía. Las excepciones lo dicen en su línea **Dónde**: el de este módulo crea dos proyectos de uv porque enseña los *virtual environments*, y el de las *migrations* (módulo 10) crea un proyecto de Django porque las *migrations* son archivos de un proyecto.

**Angular: una sola app de laboratorio.** Créala una vez, al llegar al módulo 40 (tarda un par de minutos):

```bash
cd ~/cursos/labs                 # en la terminal de VS Code: dentro del contenedor, la misma carpeta que en el Mac
npx -y @angular/cli@22 new angular-lab --style=css --ssr=false --ai-config=none
```

El CLI (*Command-Line Interface*) de Angular no está instalado de forma global en el contenedor: se usa el de cada proyecto con `npx ng …`. Donde un laboratorio diga `ng test …`, en `angular-lab/` es `npx ng test …`.

- Los *specs* (`lista.spec.ts`, `di.spec.ts`…) van en `angular-lab/src/app/` y se lanzan uno a uno, desde `angular-lab/`, con `ng test --watch=false --include=src/app/<archivo>.spec.ts`. El `--include` importa: sin él, `ng test` ejecuta todos los *specs* de la app, también los de laboratorios anteriores.
- Los que sustituyen `src/app/app.ts` (módulos 55-57) se hacen en la misma app: cada uno pisa el del anterior.
- Los que transforman la app (`ng add @angular/ssr` en el 58, `ng add @angular/localize` en el 59, `ng generate library` en el 63) se hacen en una copia, `cp -r angular-lab 58-ssr`, para que `angular-lab` siga sirviendo a los demás.
- Los de TypeScript o RxJS que no usan Angular no la necesitan: van en su carpeta, con su `package.json` (`npm init -y`) y `npx tsx archivo.ts`.

**Con servicios.** Los pocos laboratorios que necesitan PostgreSQL, nginx o varios *containers* dicen en su línea **Dónde** qué arrancar y desde dónde: el PostgreSQL de la biblioteca (`docker compose up -d db` en `biblioteca/`), un *container* de usar y tirar con `docker run`, o su propio `compose.yaml` dentro de la carpeta del laboratorio. Los comandos `docker` (`docker run`, `docker compose …`) van en una **terminal del Mac**: el contenedor de desarrollo no lleva Docker dentro.

### Pruébalo: dos Django en la misma máquina

> 📁 **Dónde:** hazlo al terminar §3, en la terminal de VS Code (dentro del contenedor, que es donde está `uv`); si es tu primera lectura, lee el código y la salida y vuelve luego. Carpeta nueva `~/cursos/labs/00-uv/` (la crea el primer comando). Es el único laboratorio que crea proyectos de uv (`viejo/` y `nuevo/`, con `uv init`), porque lo que enseña son los *virtual environments*. `version.py` va en la carpeta del laboratorio, al lado de `viejo/` y `nuevo/`, no dentro de ellos (ver [Los laboratorios](#los-laboratorios-pruébalo), justo arriba).

```bash
mkdir -p ~/cursos/labs/00-uv && cd ~/cursos/labs/00-uv
uv init --app viejo && uv add --project viejo "django>=5.2,<5.3"
uv init --app nuevo && uv add --project nuevo "django>=6.1,<6.2"
# crea version.py con el código de abajo
uv run --project viejo python version.py
uv run --project nuevo python version.py
python3 version.py          # el Python del contenedor, sin uv
```

si usanmos el comando: `uv add --project viejo "xxx>=2.1,xx<2.3"` le tenemos q pasar la ruta donde se encuentra el pyproject.toml. Otra alternativa es situarnos dentro del proyecto y ejecutar: `uv add "xxx>=2.1,xx<2.3"` entonces el comando busca el pyproject.toml en la carpeta actual y en las superiores e instala las dependencias.

```python
# version.py
import os, sys
import django

print(f"Django {django.get_version()}, instalado en {os.path.relpath(sys.prefix)}")
```

```text
Django 5.2.18, instalado en viejo/.venv
Django 6.1.2, instalado en nuevo/.venv
ModuleNotFoundError: No module named 'django'
```

Lo que tienes que ver:

- **El mismo archivo, dos Django distintos.** Lo que decide qué Django se importa es el *virtual environment* con el que lo ejecutas (`sys.prefix`), no el archivo.
- **El Python del sistema no sabe nada de Django.** No has instalado nada global: borrar `~/cursos/labs/00-uv/` lo deja todo como estaba.
- Abre `nuevo/uv.lock` y busca `name = "django"`: verás `version = "6.1.2"` y su *hash*. Eso es lo que tu compañero instalará con `uv sync`, aunque en PyPI ya haya una 6.1.4.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza                                 | Problema que resuelve                                                                                                                                                | Si la olvidas…                                                               |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `.venv/` (*virtual environment*)      | Cada proyecto, sus paquetes                                                                                                                                          | Un proyecto rompe al otro al actualizar                                      |
| `uv.lock` (*lockfile*)                | Versiones exactas y reproducibles                                                                                                                                    | "En mi máquina funciona"; en CI (*Continuous Integration*) o en producción se instala otra cosa         |
| `.python-version`                     | Fija la versión de Python del proyecto                                                                                                                               | Alguien lo arranca con 3.11 y falla en cuanto usas sintaxis nueva            |
| `uv run …`                            | Ejecuta con el Python del `.venv`                                                                                                                                    | Usas el Python del sistema sin darte cuenta: `ModuleNotFoundError`           |
| `docker-compose.yml` / `compose.yaml` | Servicios con versión fija, arrancables y borrables (es el mismo formato: `compose.yaml` es el nombre canónico de Compose V2, y `docker-compose.yml` sigue valiendo) | Instalaciones a mano en el Mac, distintas de producción                      |
| `.devcontainer/` (contenedor de desarrollo) | El mismo Python, Node y paquetes de sistema para todos, y los de producción | `brew install` de otra versión de Pango o Tesseract: el test pasa en tu Mac y falla en el servidor |
| *Volume* `pgdata`                     | Los datos sobreviven al *container*                                                                                                                                  | `docker compose down -v` (o recrear el *container*) y adiós base de datos    |
| Ruff                                  | *Lint* y formato automáticos                                                                                                                                         | Discusiones de estilo en cada *code review*; *imports* sin usar que nadie ve |
| `.gitignore`                          | `.venv/`, `node_modules/` y `.env` fuera del repositorio                                                                                                             | Subes cientos de MB, o peor, tus contraseñas                                 |


`Ruff` es una herramienta de desarrollo para Python que sirve para analizar, limpiar y mantener la calidad del código del backend.

Es un **linter** y **formatter** escrito en Rust, por lo que es extremadamente rápido.

En proyectos Django o FastAPI, Ruff es una alternativa moderna a varias herramientas tradicionales de Python.

1. ¿Para qué sirve?
Ruff tiene principalmente dos funciones:

A. Linter (análisis estático)

Detecta problemas en tu código sin necesidad de ejecutarlo:
- Imports que no utilizas.
- Variables declaradas pero nunca utilizadas.
- Errores habituales de programación.
- Código duplicado o innecesario en determinados casos.
- Incumplimientos de convenciones de Python (PEP 8; un PEP es una *Python Enhancement Proposal*).
- Posibles errores relacionados con buenas prácticas.

Ejemplo:
```python
import os
import json
def get_user():    
  name = "David"
  return "Hello"
```

Ruff detectaría que os, json y name no se utilizan.

B. Formatter (formateador)

Organiza automáticamente el código para mantener un estilo consistente.

Por ejemplo:

Antes:
```python
def calculate_total(price,quantity):    
  return(price*quantity)

```
Después:
```python
def calculate_total(price, quantity):    
  return price * quantity
 
```
### Dónde lo verás en Gastos

- **`backend/pyproject.toml`, `backend/uv.lock` y `backend/.python-version`** (módulo 71): exactamente estas tres piezas, con todas las *dependencies* del proyecto final.
- **`compose.yaml`** (módulos 64 y 71): los mismos cinco servicios de este módulo, para desarrollo.
- **`.devcontainer/`**: el contenedor de desarrollo de Gastos, con el mismo `Dockerfile` de este módulo; su `compose.yaml` se suma al del proyecto, igual que aquí.
- **`frontend/proxy.conf.json`**: el *proxy* de `ng serve` que manda `/api`, `/media` y `/ws` al puerto 8000.
- **`compose.prod.yaml`** (módulo 83): en producción, al revés: también Django y Angular van en *containers*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Clonas el repositorio de un compañero. ¿Qué comando te deja exactamente sus versiones de los paquetes, y por qué?</summary>

`uv sync`. Lee `uv.lock` (que está en Git) e instala esas versiones exactas en tu `.venv/`. `pyproject.toml` solo tiene rangos; sin el *lockfile* podrías acabar con otras versiones.
</details>

<details>
<summary>2. ¿Por qué <code>.venv/</code> va en el <code>.gitignore</code> y <code>uv.lock</code> no?</summary>

`.venv/` es el resultado (pesa cientos de MB y depende del sistema operativo); se reconstruye desde `uv.lock` en segundos. `uv.lock` es la información que no se puede reconstruir: qué versiones exactas funcionaban.
</details>

<details>
<summary>3. Ejecutas <code>python manage.py runserver</code> (sin <code>uv run</code>) y sale <code>ModuleNotFoundError: No module named 'django'</code>. ¿Qué ha pasado?</summary>

Has usado el Python del sistema, que no tiene Django. Django está en el `.venv/` del proyecto: usa `uv run python manage.py runserver` o activa antes el *virtual environment*.
</details>

<details>
<summary>4. Haces <code>docker compose down</code> y luego <code>up -d db</code>. ¿Sigue ahí la base de datos? ¿Y con <code>down -v</code>?</summary>

Con `down`, sí: el *container* se borra pero el *volume* `pgdata` no. Con `down -v` también se borran los *volumes*: base de datos vacía.
</details>

<details>
<summary>5. ¿Por qué no instalas Pango y Tesseract con <code>brew</code> en el Mac, si es más rápido?</summary>

Porque el servidor es Linux y su *image* sale de `python:3.13-slim` con sus paquetes de `apt-get`. El contenedor de desarrollo sale de la misma base con la misma lista: si los tests pasan dentro, pasan en producción. Con `brew` tendrías otras versiones, en otro sistema operativo.
</details>

> **Ahora sí, el detalle.** Las herramientas y su instalación (§1), el proyecto de práctica (§2), los servicios en Docker y el contenedor de desarrollo (§3), el *backend* con `uv` (§4), el *frontend* (§5), el editor con Ruff (§6) y Git (§7).

---

## 1. Herramientas y versiones

En el Mac solo van Docker Desktop, VS Code y Git. Python, `uv` y Node vienen **dentro del contenedor de desarrollo** (§3); el Angular CLI se instala con cada proyecto (`ng new` lo deja en su `node_modules`) y se usa con `npx ng`, con sus versiones fijadas en su `Dockerfile` y en cada proyecto:

| Herramienta    | Versión                                                       | Para qué                                                                                                                |
| -------------- | ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Python         | 3.13 (Django 6.1 admite de 3.12 a 3.15; la 3.15, desde 6.1.3) | Backend                                                                                                                 |
| `uv`           | 0.13 (fijado en los `Dockerfile`)                             | Gestor de Python, *virtual environments* y *dependencies* (sustituye a `pip` + `venv` + `pip-tools`)                    |
| Node.js        | 24 LTS (*Long-Term Support*, 24.15 o superior)                                     | Angular CLI. 🔎 El CLI de Angular 22.2 exige Node 22.22.3+, 24.15+ o 26+, y se niega a arrancar con versiones anteriores |
| Angular CLI    | 22                                                            | `npx ng new`, `npx ng generate`, `npx ng serve`                                                                                    |
| Docker Desktop | última                                                        | PostgreSQL, Redis, RabbitMQ, S3 (RustFS) y, al final, todo el stack                                                     |
| Git            | última                                                        | Control de versiones                                                                                                    |

### Instalación en macOS

```bash
# Docker Desktop: descárgalo de docker.com, instálalo y arráncalo
docker --version
docker compose version

# VS Code: descárgalo de code.visualstudio.com. Después, la extensión Dev Containers: desde su panel de extensiones,
# o con el comando `code` (en VS Code: «Shell Command: Install 'code' command in PATH»)
code --install-extension ms-vscode-remote.remote-containers

# Git: viene con las Command Line Tools de Xcode
xcode-select --install
git --version
```

> Python, `uv`, Node y el Angular CLI **no se instalan en el Mac**: los tres primeros están en la *image* del contenedor de desarrollo (§3) y el CLI, en el `node_modules` de cada proyecto de Angular. Si ya los tienes por otros proyectos, no molestan; el curso no los usa. La extensión de Claude Code también se instala sola dentro del contenedor (está en `devcontainer.json`).

> 📝 **Por qué `uv`:** es el gestor de Python que se ha impuesto en 2025-2026. Crea el *virtual environment*, resuelve las *dependencies* en milisegundos, genera un *lockfile* (`uv.lock`) reproducible y gestiona incluso la versión de Python. En muchas empresas seguirás viendo `pip` + `requirements.txt` o Poetry. Los conceptos son los mismos.

---

## 2. Crea el proyecto biblioteca

Los módulos de Django, DRF (*Django REST Framework*) y Angular comparten un proyecto de práctica: **una biblioteca** (libros, autores, géneros, socios y préstamos). Es un dominio sencillo que deja sitio a relaciones de todo tipo, *permissions*, archivos (portadas), *background tasks* (recordatorios de devolución) y *real-time* (aviso de libro disponible).

```
cursos/angular-django/
└── biblioteca/
    ├── .devcontainer/  ← el contenedor de desarrollo: Dockerfile, compose.yaml y devcontainer.json (§3)
    ├── backend/        ← Django + DRF
    ├── frontend/       ← Angular
    └── docker-compose.yml   ← servicios de apoyo (PostgreSQL, Redis, RabbitMQ, S3, Mailpit)
```

El proyecto final (control de gastos) empieza de cero en la Parte 5, en `cursos/angular-django/proyecto/`.

> 🏗️ **En tu biblioteca.** Este módulo crea la carpeta `biblioteca/` y su esqueleto. Desde aquí hasta el módulo 63, cada módulo le añade una pieza, y todos acaban con un apartado **🏗️ En tu biblioteca** que dice qué archivos tocas.
>
> | Paso | Qué haces | Dónde |
> |---|---|---|
> | 1 | Crear `biblioteca/` con `docker-compose.yml` y `.devcontainer/`, y abrirla en el contenedor | §3 |
> | 2 | Crear el *backend*: `biblioteca/backend/` con `uv init` y `startproject config .` | §4 |
> | 3 | Crear el *frontend*: `biblioteca/frontend/` con `ng new frontend` | §5 |
> | 4 | Configurar Ruff en `backend/pyproject.toml` | §6 |
> | 5 | `git init` en `biblioteca/` con su `.gitignore` | §7 |
>
> El código de referencia de todo el proyecto está en `code_base/1.biblioteca-practica/`: compáralo con el tuyo si algo no te cuadra.

---

## 3. Servicios de apoyo con Docker

Durante el curso **Django y Angular corren en el contenedor de desarrollo** (con tu carpeta montada, para depurar cómodo) y los servicios de apoyo, cada uno en su *container*. En la Parte 4 harás la *image* de producción, con la misma base.

```yaml
# biblioteca/docker-compose.yml
name: biblioteca-dev   # el nombre del proyecto: el mismo para VS Code y para tus `docker compose …`
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_DB: biblioteca
      POSTGRES_USER: biblioteca
      POSTGRES_PASSWORD: biblioteca
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U biblioteca"]
      interval: 5s
      retries: 10

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

  rabbitmq:
    image: rabbitmq:4.2-management-alpine
    ports:
      - "5672:5672"     # AMQP (Celery)
      - "15672:15672"   # panel web: http://localhost:15672 (guest/guest)
    environment:
      RABBITMQ_NODENAME: rabbit@localhost   # fijo: las colas se guardan con el nombre del nodo, y el que trae por
                                            # defecto cambia cada vez que se recrea el container

  s3:
    image: rustfs/rustfs:1.0.0      # almacenamiento compatible con S3 (módulo 20)
    environment:
      RUSTFS_ACCESS_KEY: rustfs
      RUSTFS_SECRET_KEY: rustfs12345
      RUSTFS_CONSOLE_ENABLE: "true"
    ports:
      - "9000:9000"     # API S3
      - "9001:9001"     # consola web: http://localhost:9001/rustfs/console/
    volumes:
      - s3data:/data

  mailpit:
    image: axllent/mailpit          # servidor de correo de pruebas (módulo 22)
    ports:
      - "1025:1025"     # SMTP
      - "8025:8025"     # bandeja web: http://localhost:8025

volumes:
  pgdata:
  s3data:
```

> **¿Por qué RustFS y no MinIO?** Muchos tutoriales usan MinIO como S3 local. En 2025 MinIO dejó de publicar *images* gratuitas y en septiembre de 2026 Docker Hub borró `minio/minio`: un `docker compose up` con esa *image* hoy falla con `pull access denied`. [RustFS](https://github.com/rustfs/rustfs) (Apache 2.0, versión 1.0 de septiembre de 2026) es compatible con la API (*Application Programming Interface*) de S3 y se usa igual. Lección de paso: **fija la versión de las *images*** (`rustfs/rustfs:1.0.0`, no `latest`) y ten presente que una *dependency* de infraestructura también puede desaparecer.

### El contenedor de desarrollo (`.devcontainer/`)

Ahora el sitio donde vas a trabajar todo el curso. Son tres archivos en `biblioteca/.devcontainer/`:

| Archivo | Qué es, en una frase |
|---|---|
| `Dockerfile` | La receta de la «máquina» de trabajo: Linux con Python 3.13, `uv`, Node 24 y los paquetes de sistema de producción (Pango, Tesseract…) |
| `compose.yaml` | Añade a `docker-compose.yml` un servicio más, `dev`, con tu carpeta montada dentro |
| `devcontainer.json` | Las instrucciones para VS Code: en qué servicio entrar, qué extensiones instalar dentro y qué hacer la primera vez |

**No hace falta entenderlos para seguir:** cópialos tal cual. Si quieres saber ya qué hace cada línea, debajo de los tres archivos tienes el desplegable «Los tres archivos, línea a línea»; en el módulo 64, con más base de Docker, los vuelves a ver al hacer la *image* de producción.

<details>
<summary><code>.devcontainer/Dockerfile</code></summary>

```dockerfile
# syntax=docker/dockerfile:1
# .devcontainer/Dockerfile — el entorno de DESARROLLO: donde se ejecutan Django, Celery, Angular y los tests.
# La misma base y los mismos paquetes de sistema que la imagen de producción (backend/Dockerfile): lo que funciona
# aquí funciona en el servidor. Lleva todo lo que usa el curso, desde el primer módulo: no cambia de un módulo a otro.
FROM python:3.13-slim

# Lo de producción: libpq (psycopg), Pango y HarfBuzz (WeasyPrint, módulos 21 y 78), Tesseract en español (OCR,
# módulo 74) y las fuentes DejaVu. Lo de la biblioteca: libmagic (el tipo real de un archivo, módulo 38) y gettext
# (las traducciones, módulo 28). Y lo de desarrollo: git, el cliente de PostgreSQL (psql), age (los secretos del
# módulo 86), socat (los reenvíos de abajo) y lo básico de una shell
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu-core \
        tesseract-ocr tesseract-ocr-spa curl libmagic1t64 gettext \
        git postgresql-client age socat sudo less procps openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# uv (la misma versión que la imagen de producción) y Node 24 (el de Angular), copiados de sus imágenes oficiales
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# El navegador de Playwright (los E2E, módulo 82) con sus librerías: la versión, la de frontend/package-lock.json.
# Con NAVEGADOR=0, solo las librerías (unos 400 MB menos; los E2E no se podrán ejecutar)
ARG PLAYWRIGHT_VERSION=1.64.1 NAVEGADOR=1
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$NAVEGADOR" = 1 ]; then npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium; \
    else npx -y playwright@${PLAYWRIGHT_VERSION} install-deps chromium; fi \
    && mkdir -p /opt/playwright && chmod -R a+rX /opt/playwright && rm -rf /var/lib/apt/lists/* /root/.npm

# localhost:5432 → db:5432, y así con cada servicio de compose (la lista, REENVIOS, en compose.yaml): Django y
# Angular encuentran los servicios donde dicen los docs, y compose.yaml no cambia. En IPv4 y en IPv6 (Node prueba
# primero ::1). Si el servicio no está arrancado, la conexión se abre y se corta enseguida (en tu Mac, se rechaza)
COPY --chmod=755 <<'EOF' /usr/local/bin/reenviar-puertos
#!/bin/bash
for r in $REENVIOS; do
    puerto=${r%%:*} destino=${r#*:}
    socat TCP4-LISTEN:$puerto,bind=127.0.0.1,fork,reuseaddr TCP:$destino &
    socat TCP6-LISTEN:$puerto,bind=[::1],ipv6only=1,fork,reuseaddr TCP:$destino 2>/dev/null &
done
exec sleep infinity
EOF

# Un usuario normal con el uid de tu usuario del Mac (1000 en Linux; Docker Desktop traduce los permisos en macOS)
ARG USUARIO=dev UID=1000
RUN useradd --create-home --uid ${UID} --shell /bin/bash ${USUARIO} \
    && echo "${USUARIO} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/${USUARIO}
USER ${USUARIO}

# Los .venv y node_modules de dentro van en volúmenes (compose.yaml), encima de los de tu carpeta: los de tu Mac son
# de macOS y estos, de Linux. Los .pyc, también aparte: los de tu Mac llevan sus rutas, y un traceback dentro no
# encontraría el código
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PYTHONPYCACHEPREFIX=/home/dev/.cache/pycache
WORKDIR /workspace
```
</details>

<details>
<summary><code>.devcontainer/compose.yaml</code></summary>

```yaml
# .devcontainer/compose.yaml — se suma a ../docker-compose.yml y añade `dev`, el contenedor donde trabajas. Los
# servicios de docker-compose.yml no se tocan: siguen igual, con sus puertos en tu Mac, y los `docker compose …` de
# los docs (desde esta carpeta, en la terminal del Mac) actúan sobre ellos como siempre. Dentro de `dev`,
# localhost:5432, :6379… llegan a db, redis… (los reenvía socat): la misma configuración de Django y de Angular que
# en los docs y en backend/.env.example
services:
  dev:
    build:
      context: .devcontainer # las rutas, desde la carpeta del primer archivo (la raíz), no desde esta
      dockerfile: Dockerfile
    ports:
      - "8000:8000" # Django (runserver / uvicorn)
      - "4200:4200" # Angular (ng serve)
      - "4201:4201" # la segunda app del workspace (módulo 63)
      - "4873:4873" # Verdaccio, el registro npm privado (módulo 63)
    environment:
      # puerto en localhost → servicio:puerto
      REENVIOS: >-
        5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
        1025:mailpit:1025 8025:mailpit:8025
    command: ["reenviar-puertos"] # los reenvíos y a esperar: runserver, ng serve… los lanzas tú en la terminal
    init: true
    volumes:
      - .:/workspace:cached # la carpeta de la biblioteca: backend/, frontend/, gastos-ws/ y consumidor/
      - venv-backend:/workspace/backend/.venv # encima del .venv de tu Mac: cada uno el suyo
      - node-frontend:/workspace/frontend/node_modules
      - node-gastos-ws:/workspace/gastos-ws/node_modules
      - node-consumidor:/workspace/consumidor/node_modules
      - uvcache:/home/dev/.cache/uv
      - ${HOME}/cursos/labs:/home/dev/cursos/labs # los labs de los módulos: ~/cursos/labs, dentro y fuera
      - claude:/home/dev/.claude # la sesión de Claude Code dentro del contenedor (no se pierde al reconstruirlo)
    depends_on:
      db: { condition: service_healthy }

volumes:
  venv-backend:
  node-frontend:
  node-gastos-ws:
  node-consumidor:
  uvcache:
  claude:
```
</details>

<details>
<summary><code>.devcontainer/devcontainer.json</code></summary>

```jsonc
// .devcontainer/devcontainer.json — VS Code: «Dev Containers: Reopen in Container» y trabajas dentro de `dev`
{
  "name": "Biblioteca",
  "dockerComposeFile": ["../docker-compose.yml", "compose.yaml"],
  "service": "dev",
  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "dev"],
  "workspaceFolder": "/workspace",
  "shutdownAction": "stopCompose",
  "remoteUser": "dev",
  // la primera vez (y cada vez que reconstruyes): las dependencias de backend y frontend, las que ya existan (en el
  // módulo 00, ninguna: `uv init` y `ng new` se lanzan dentro; las de gastos-ws y consumidor, con su npm ci, en el
  // módulo 63). Los volúmenes nacen de root: primero, que sean de dev
  "postCreateCommand": "sudo chown dev:dev backend/.venv frontend/node_modules gastos-ws/node_modules consumidor/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
  "customizations": {
    "vscode": {
      "extensions": [
        "anthropic.claude-code",
        "ms-python.python",
        "charliermarsh.ruff",
        "angular.ng-template",
        "dbaeumer.vscode-eslint",
        "esbenp.prettier-vscode"
      ],
      "settings": {
        "python.defaultInterpreterPath": "${workspaceFolder}/backend/.venv/bin/python",
        "python.testing.pytestEnabled": true,
        "python.testing.cwd": "${workspaceFolder}/backend"
      }
    }
  }
}
```
</details>

Las líneas de `gastos-ws/`, `consumidor/` y los puertos 4201 y 4873 son del módulo 63; puedes dejarlas desde ya.

<details>
<summary><strong>Los tres archivos, línea a línea</strong> (ábrelo si quieres entenderlos ya)</summary>

#### `.devcontainer/Dockerfile`: la receta de la máquina de trabajo

Antes de las líneas, tres ideas sin las que el resto no se entiende:

1. **Una *image* y un *container* son como una clase y su instancia.** El `Dockerfile` es el código fuente; `docker build` lo «compila» en una ***image***, una plantilla de solo lectura con un Linux, unos programas y unos archivos. Un ***container*** es una instancia de esa *image* en marcha. De una *image* salen muchos *containers*; si borras uno, la *image* sigue ahí.
2. **Construir no es ejecutar.** Las instrucciones del `Dockerfile` (`RUN`, `COPY`…) se ejecutan **una vez, al construir la *image***. Lo que hace el *container* al arrancar lo decide otra cosa: aquí, el `command:` de `compose.yaml`. Un `RUN apt-get install` instala programas *en la plantilla*; no se repite cada vez que arrancas.
3. **Cada instrucción es una capa, y las capas se reutilizan.** Docker apila el resultado de cada instrucción. Si reconstruyes y una instrucción no ha cambiado, reutiliza su capa en lugar de repetirla. Por eso muchos comandos van juntos en un solo `RUN` con `&&`, y lo que cambia poco va arriba.

**La *image* de partida**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim
```

- La primera línea elige la versión de la sintaxis del `Dockerfile`: hace falta para escribir un archivo dentro con `<<'EOF'` (más abajo).
- `FROM` dice **de qué *image* partes**. No empiezas de cero: partes de la oficial de Python, un Linux Debian mínimo (*slim*) con Python 3.13 instalado. Todo lo demás se añade encima, como al heredar de una clase.

**Los programas del sistema**

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 … tesseract-ocr tesseract-ocr-spa curl libmagic1t64 gettext \
        git postgresql-client age socat sudo less procps openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*
```

`RUN` ejecuta un comando de terminal dentro de la *image* mientras se construye. `apt-get` es el instalador de paquetes de Debian (el `brew` de Linux).

- `apt-get update` descarga la lista de paquetes disponibles; sin ella, `install` no sabe qué hay.
- `-y` contesta «sí» a todo: al construir no hay nadie para pulsar teclas.
- `--no-install-recommends` instala solo lo imprescindible de cada paquete, sin los «recomendados»: la *image* sale mucho más pequeña.
- Las `\` al final de línea parten un comando largo; sigue siendo una sola orden.
- Tres grupos de paquetes: **los de producción**, que usan tus librerías de Python (`libpq5` para psycopg, Pango y HarfBuzz para los PDF, Tesseract en español para el OCR, las fuentes); **los de la biblioteca** (`libmagic`, `gettext`); y **los de trabajar** (`git`, `psql`, `socat`, `sudo`, `less`, `procps` para tener `ps`…).
- `rm -rf /var/lib/apt/lists/*` borra la lista que descargó `update`, que ya no sirve. Va **en el mismo `RUN`** por la idea 3: en otro `RUN`, la lista ya estaría guardada en la capa anterior y la *image* no adelgazaría.

**`uv` y Node, copiados de otras *images***

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
```

Un `COPY` normal copia archivos de tu carpeta a la *image*. Con `--from=otra-image`, los saca **de otra *image***: así se cogen `uv` de la oficial de `uv` y Node de la oficial de Node, en versiones exactas y sin scripts de instalación. `/usr/local/bin/` es la carpeta donde Linux busca los programas: lo que hay ahí se ejecuta escribiendo solo su nombre.

`COPY` admite **varios orígenes y un solo destino, que es siempre el último**:

```text
COPY --from=<otra image>   <origen 1>  <origen 2>  …  <destino>
                           └── en la otra image ──┘    └ en la tuya ┘
```

- `/uv` y `/uvx` son dos archivos de la raíz de la *image* de `uv` (que casi no tiene nada más). `uvx` es un atajo de `uv` para ejecutar herramientas sin instalarlas (`uvx ruff` = `uv tool run ruff`). El destino acaba en `/`: es una carpeta, y cada archivo queda dentro con su nombre (`/usr/local/bin/uv` y `/usr/local/bin/uvx`).
- `/usr/local/bin/node` es **un archivo**, el ejecutable de Node. Copiado a la carpeta de destino, queda como `/usr/local/bin/node`: no se crea ninguna carpeta `node`.
- Cuando el origen es **una carpeta**, `COPY` copia **su contenido**, no la carpeta. Por eso el tercer `COPY` repite el nombre en el destino (`/usr/local/lib/node_modules`): con `/usr/local/lib/` a secas, lo de dentro (la carpeta `npm/`…) quedaría suelto en `lib/`.

El `ln -s` crea un **enlace simbólico**: un acceso directo, como un alias del Mac, que no tiene contenido propio y solo dice «en realidad soy ese otro». El orden es `ln -s <a dónde apunta> <dónde se crea>`.

Hace falta porque, al escribir `npm`, Linux busca un archivo llamado `npm` en `/usr/local/bin/`, y no lo hay: npm es un programa en JavaScript dentro de la carpeta que acabas de copiar (`node_modules/npm/bin/npm-cli.js`). El enlace crea ese `npm`, que lleva al `npm-cli.js`. Dentro del contenedor se ve así:

```bash
ls -l /usr/local/bin/npm
```

```text
lrwxrwxrwx 1 root root 38 … /usr/local/bin/npm -> ../lib/node_modules/npm/bin/npm-cli.js
```

La `l` del principio y la flecha dicen que es un enlace y a dónde va. `../lib/…` es relativo a la carpeta del enlace: desde `/usr/local/bin/`, `..` sube a `/usr/local/` y baja a `lib/node_modules/…`. Y un `.js` funciona como comando porque su primera línea es `#!/usr/bin/env node` (el *shebang*: «ejecútame con `node`»). En la *image* oficial de Node, `npm` y `npx` son estos mismos enlaces; aquí se rehacen porque de ella solo se han copiado `node` y `node_modules`.

**El navegador de los tests E2E (*End-to-End*): `ARG` frente a `ENV`**

```dockerfile
ARG PLAYWRIGHT_VERSION=1.64.1 NAVEGADOR=1
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$NAVEGADOR" = 1 ]; then npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium; \
    else npx -y playwright@${PLAYWRIGHT_VERSION} install-deps chromium; fi \
    && mkdir -p /opt/playwright && chmod -R a+rX /opt/playwright && rm -rf /var/lib/apt/lists/* /root/.npm
```

- **`ARG`** es una variable **solo de construcción**: existe mientras se construye la *image* y desaparece después. Sirve para parametrizar, con un valor por defecto (`NAVEGADOR=1`) que se puede cambiar al construir (desde Compose, con `build: args:`).
- **`ENV`** es una variable de entorno que **queda guardada en la *image*** y que ve todo lo que corre en el *container*. `PLAYWRIGHT_BROWSERS_PATH` tiene que ser `ENV` porque Playwright la lee al ejecutar los tests, no solo al construir.
- El `if` instala Chromium para los tests E2E (módulo 82). Con `NAVEGADOR=0`, solo sus librerías de sistema: unos 400 MB menos, pero sin poder ejecutar los E2E.
- `chmod -R a+rX` da permiso de lectura a todos los usuarios: el usuario `dev` (más abajo) tiene que poder usar el navegador. Al final se borran cachés que ya no sirven.

**El script de los reenvíos**

```dockerfile
COPY --chmod=755 <<'EOF' /usr/local/bin/reenviar-puertos
#!/bin/bash
for r in $REENVIOS; do
    puerto=${r%%:*} destino=${r#*:}
    socat TCP4-LISTEN:$puerto,bind=127.0.0.1,fork,reuseaddr TCP:$destino &
    socat TCP6-LISTEN:$puerto,bind=[::1],ipv6only=1,fork,reuseaddr TCP:$destino 2>/dev/null &
done
exec sleep infinity
EOF
```

Este bloque **escribe un archivo dentro de la *image***: el texto que va desde la primera línea hasta la línea `EOF` acaba en `/usr/local/bin/reenviar-puertos`, y `--chmod=755` lo hace ejecutable. Es un script de `bash`, el que arranca el `command: ["reenviar-puertos"]` de `compose.yaml`.

La marca va entre comillas (`<<'EOF'`) para que Docker copie el texto **tal cual**, con `$REENVIOS` sin sustituir. Sin comillas intentaría sustituirlo al construir, cuando esa variable aún no existe (llega al arrancar el *container*, desde `environment:`), y el bucle quedaría vacío.

Línea a línea:

- `for r in $REENVIOS`: recorre la lista de `REENVIOS`. En cada vuelta, `r` vale, por ejemplo, `5432:db:5432`. (Cómo una sola cadena se convierte en una lista, en `compose.yaml`, más abajo.)
- `puerto=${r%%:*}`: quita desde el **primer** `:` hasta el final → `5432`.
- `destino=${r#*:}`: quita desde el principio hasta el primer `:`, incluido → `db:5432`.
- `socat TCP4-LISTEN:5432,bind=127.0.0.1,fork,reuseaddr TCP:db:5432 &`: `TCP4-LISTEN:5432`, escucha en el 5432 (IPv4); `bind=127.0.0.1`, solo en el `localhost` del *container*, no hacia fuera; `fork`, una copia de sí mismo por cada conexión (sin él atendería una sola y terminaría); `reuseaddr`, puede reutilizar el puerto aunque se acabe de liberar; `TCP:db:5432`, a dónde pasa cada conexión, por la red del proyecto. El `&` lo deja en segundo plano para que el bucle siga.
- La segunda línea de `socat` es lo mismo en IPv6 (`[::1]` es el `localhost` de IPv6): Node prueba primero IPv6 al buscar `localhost`. `2>/dev/null` tira los errores por si el *container* no tiene IPv6.
- `exec sleep infinity`: **un *container* vive mientras vive su proceso principal**. Si el script terminara tras lanzar los `socat`, el *container* se pararía; `sleep infinity` lo mantiene encendido. `exec` hace que `sleep` sustituya al script en lugar de quedar como un proceso hijo suyo.

**Un usuario normal**

```dockerfile
ARG USUARIO=dev UID=1000
RUN useradd --create-home --uid ${UID} --shell /bin/bash ${USUARIO} \
    && echo "${USUARIO} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/${USUARIO}
USER ${USUARIO}
```

- Hasta aquí todo se ha hecho como `root`, el administrador. Trabajar siempre como `root` es mala práctica: un error tuyo o de un paquete puede romper cualquier cosa.
- `useradd` crea el usuario `dev` con su carpeta personal (`--create-home`) y `bash` como terminal. `UID=1000` es su número de usuario: en Linux coincidiría con el tuyo, para que los archivos que cree en tu carpeta montada sean tuyos; en macOS, Docker Desktop traduce los permisos por su cuenta.
- La línea de `sudoers` deja a `dev` usar `sudo` sin contraseña (lo usa el `postCreateCommand` para el `chown`).
- `USER dev`: **de aquí en adelante**, todo se ejecuta como `dev`, también lo que hagas en la terminal de VS Code.

**Variables de entorno y carpeta de trabajo**

```dockerfile
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PYTHONPYCACHEPREFIX=/home/dev/.cache/pycache
WORKDIR /workspace
```

- `UV_LINK_MODE=copy`: `uv` suele enlazar los paquetes de su caché al `.venv` en vez de copiarlos (más rápido), pero aquí la caché (*volume* `uvcache`) y el `.venv` (*volume* `venv-backend`) están en sistemas de archivos distintos, y entre ellos no se puede enlazar.
- `UV_PYTHON_DOWNLOADS=never`: que `uv` use el Python 3.13 de la *image* y no descargue otro.
- `PYTHONUNBUFFERED=1`: los `print` y los logs de Django salen al instante, sin esperar a juntarse en bloques.
- `PYTHONPYCACHEPREFIX`: los `.pyc` (Python compilado) van a una carpeta aparte y no se mezclan con los de tu Mac en la carpeta montada.
- `WORKDIR /workspace`: la carpeta donde empiezan los comandos; ahí se monta tu `biblioteca/`.

**Cuándo se vuelve a construir.** La *image* se construye la primera vez que abres el contenedor y después se reutiliza. Si cambias el `Dockerfile`, no se aplica solo: **Dev Containers: Rebuild Container**. Gracias a las capas, Docker solo repite desde la primera instrucción que cambió.

#### `.devcontainer/compose.yaml`: el servicio `dev`

| Clave | Qué hace |
|---|---|
| `build: context: .devcontainer, dockerfile: Dockerfile` | `dev` no usa una *image* ya hecha: Compose la construye con el `Dockerfile` de arriba. El `context` es la carpeta que Compose empaqueta y entrega a Docker para construir: el `Dockerfile` se busca dentro y un `COPY` solo puede coger archivos de ahí. Va `.devcontainer` y no `.` porque, al sumar archivos, las rutas se cuentan desde la carpeta del primero (`biblioteca/`): con `.` buscaría `biblioteca/Dockerfile`, que no existe, y empaquetaría toda tu carpeta (`backend/`, `node_modules`…) para nada. |
| `ports: "8000:8000"`, `"4200:4200"`… | Los puertos publicados (idea 5 del §0): del Mac al *container*. 8000, Django; 4200, Angular; 4201 y 4873, los del módulo 63. |
| `environment: REENVIOS: >- 5432:db:5432 …` | Variables de entorno del *container* **mientras corre** (para la construcción existe otra clave, `build: args:`). La lista de reenvíos («puerto en `localhost` → servicio:puerto») la lee el script `reenviar-puertos` al arrancar, no el `Dockerfile`: por eso añadir un reenvío solo pide recrear el contenedor, no reconstruir la *image*. Lo de `>-`, debajo de la tabla. |
| `command: ["reenviar-puertos"]` | Lo que hace el *container* al arrancar: lanzar los `socat` y esperar. `runserver` y `ng serve` no van aquí: los arrancas tú en la terminal, para poder pararlos y ver su salida. |
| `init: true` | Pone delante un proceso mínimo (`tini`) que recoge los procesos hijos que terminan y pasa bien las señales (Ctrl+C, parar). Con tantos `socat` haciendo `fork`, evita procesos «zombis». |
| `volumes:` | Ver la tabla de debajo. |
| `depends_on: db: { condition: service_healthy }` | No arranca `dev` hasta que el *healthcheck* de `db` (`pg_isready`) diga que PostgreSQL acepta conexiones. Solo funciona porque `db` viene del otro archivo, sumado. |
| `volumes:` al final, sin sangría | La lista de *volumes* con nombre que usa el archivo: Docker los crea si no existen. |

**`>-` y la lista de `REENVIOS`.** `>-` es sintaxis de YAML para escribir un texto largo en varias líneas: `>` (*folded*) junta las líneas en una, cambiando cada salto por un espacio, y `-` quita el salto final. Lo de `compose.yaml` equivale a `REENVIOS: "5432:db:5432 6379:redis:6379 … 8025:mailpit:8025"` en una sola línea. (Sus parientes: `|` conserva los saltos de línea; `>` sin guion deja uno al final.)

Una variable de entorno **siempre es un único texto**: no hay variables que sean listas. La lista la hace `bash`: en `for r in $REENVIOS`, la variable va **sin comillas**, y `bash` la parte por los espacios; el bucle da ocho vueltas. Con comillas (`"$REENVIOS"`) daría una sola, con la cadena entera. Compruébalo dentro de `dev`:

```bash
echo "$REENVIOS"                          # la cadena entera, en una línea
for r in $REENVIOS; do echo "$r"; done    # partida por bash: un par por línea
```

Los `volumes:` del servicio son de dos tipos, y se distinguen por lo que va a la izquierda de los dos puntos:

| Tipo | Ejemplo | Dónde viven los datos |
|---|---|---|
| *Bind mount*: una ruta del Mac | `.:/workspace`, `${HOME}/cursos/labs:/home/dev/cursos/labs` | En tu Mac, en esa carpeta. Lo que cambias dentro, cambia fuera, y al revés. |
| *Volume* con nombre | `venv-backend:/workspace/backend/.venv` | Dentro de la máquina Linux de Docker Desktop (`/var/lib/docker/volumes/biblioteca-dev_venv-backend/_data`). No los ves en el Finder; los lista `docker volume ls`. Sobreviven a borrar o reconstruir el *container* y solo se van con `docker compose down -v` o `docker volume rm`. |

Por qué hay tantos *volumes* con nombre:

- `venv-backend`, `node-frontend`, `node-gastos-ws`, `node-consumidor`: se montan **encima** del `.venv` y de los `node_modules` de tu carpeta y los tapan. Lo que se instala dentro está compilado para Linux y lo de tu Mac para macOS: no se pueden compartir. Además, miles de archivos pequeños van mucho más rápido en un *volume* que a través del montaje del Mac.
- `uvcache`: la caché de descargas de `uv`. Al reconstruir el contenedor no se vuelve a descargar todo.
- `claude`: la sesión de Claude Code dentro del contenedor, para no volver a iniciar sesión tras cada reconstrucción.

El `pgdata` de `docker-compose.yml` es del mismo tipo: por eso puedes borrar el *container* de PostgreSQL sin perder la base de datos.

**Un *bind mount* no es una copia: son los mismos archivos.** `.:/workspace` no copia tu carpeta dentro del *container*: le abre una ventana a ella. Lo que crees, cambies o borres en `/workspace` desde la terminal de VS Code pasa **en tu Mac**, al instante, y al revés. Si haces `rm` de un archivo dentro, desaparece de tu carpeta del Mac, y sin pasar por la Papelera: no se puede recuperar (salvo con `git`, si estaba guardado en un *commit*).

Con los *volumes* con nombre pasa lo contrario. El `node_modules` que ves dentro de `frontend/` es el del *volume* `node-frontend`, montado **encima** del de tu Mac, que queda tapado. Si lo borras dentro, se vacía el *volume*; la carpeta `node_modules` de tu Mac (si existe) ni se entera. Lo mismo con `backend/.venv`.

**Montar tu carpeta o copiarla dentro: desarrollo frente a producción.** En el módulo 64 harás la *image* de producción, y allí el código no se monta: se copia dentro con `COPY` en el `Dockerfile`. Las dos formas meten tu código en el *container*, pero sirven para cosas opuestas:

| | *Volume* (este contenedor de desarrollo) | `COPY` (la *image* de producción, módulo 64) |
|---|---|---|
| Dónde está el código | En tu Mac; el *container* lo ve en directo | Dentro de la *image*, congelado al construirla |
| Un cambio de código | Llega al instante: `runserver` y `ng serve` recargan (*hot reload*) | Pide reconstruir la *image* y volver a desplegar |
| La *image* lleva | Solo el entorno: Python, Node, Pango… | El entorno, el código y las dependencias ya instaladas |
| Sin tu carpeta del Mac | El *container* está vacío | Funciona igual en cualquier máquina |
| Qué corre | Lo que tengas guardado ahora mismo | Una versión exacta, etiquetada (`gastos:v1.4.2`) |

- **En desarrollo** quieres cambiar el código cada minuto y verlo al momento: una *image* por cada vez que guardas sería insufrible. Por eso la *image* solo lleva el entorno y el código se monta.
- **En producción** quieres lo contrario: algo cerrado que no cambie hasta la siguiente versión. El servidor no tiene tu repositorio ni le hace falta: descarga la *image* y la arranca. La *image* que pasó los tests en el CI (*Continuous Integration*) es la misma que va a staging y a producción; volver atrás es arrancar la anterior; y nadie puede editar en caliente lo que corre.
- **El *frontend* de producción ni siquiera lleva tu código.** Su `Dockerfile` tiene dos etapas (*multi-stage*): una con Node que ejecuta `ng build` y deja HTML (*HyperText Markup Language*), JavaScript y CSS (*Cascading Style Sheets*) compilados, y la final, la del servidor web, que copia solo esos archivos. Ni Node, ni `node_modules`, ni TypeScript llegan a producción.
- **Las dependencias del *backend*,** igual: aquí el `.venv` vive en un *volume* y lo rellena el `postCreateCommand` con `uv sync`; en producción, `uv sync --frozen` se ejecuta dentro del `Dockerfile` y queda instalado en la *image* junto al código.

Y es en ese `COPY` donde el `context` del que hablaba la tabla de `compose.yaml` importa de verdad: decide qué archivos de tu carpeta pueden entrar en la *image*.

#### `.devcontainer/devcontainer.json`: las instrucciones para VS Code

| Clave | Qué hace |
|---|---|
| `"name": "Biblioteca"` | Solo la etiqueta que ves abajo a la izquierda («Dev Container: Biblioteca»). No tiene nada que ver con el nombre del proyecto de Compose (`biblioteca-dev`, que sale de `name:` en `docker-compose.yml`). |
| `"dockerComposeFile": [...]` | Los archivos de Compose que hay que sumar, en orden (§0, «Quién da la orden de juntarlos»). |
| `"runServices": [...]` | Qué servicios arrancar: los seis. Sin esta clave arrancaría todos los de los archivos, que aquí es lo mismo; escrita, se ve qué se levanta. |
| `"service": "dev"` | En cuál de ellos se mete VS Code: ahí corren la terminal, las extensiones y Claude Code. Los demás funcionan, pero no entras en ellos. |
| `"workspaceFolder": "/workspace"` | La carpeta, **dentro del contenedor**, que VS Code abre en el explorador y donde empieza la terminal. Es donde `compose.yaml` monta tu `biblioteca/` (`.:/workspace`). |
| `"shutdownAction": "stopCompose"` | Al cerrar la ventana de VS Code, para los *containers* del proyecto (no los borra). |
| `"remoteUser": "dev"` | VS Code trabaja dentro como el usuario `dev`, no como `root`. |
| `"postCreateCommand": "…"` | Un comando que se ejecuta **una vez**, al crear el contenedor (y en cada *Rebuild*). Lo desglosamos debajo. |
| `"customizations": { "vscode": … }` | Las extensiones que se instalan dentro del contenedor (Claude Code, Python, Ruff, Angular…) y unos ajustes: qué Python usar y dónde están los tests. |

El `postCreateCommand` son tres órdenes unidas con `&&` («sigue solo si lo anterior ha ido bien»):

1. `sudo chown dev:dev backend/.venv frontend/node_modules … /home/dev/.claude`: los *volumes* con nombre nacen siendo de `root`, y `dev` no podría escribir en ellos (`uv sync` y `npm ci` fallarían con «permiso denegado»). `chown` los hace de `dev`.
2. `if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi`: si ya existe el *lockfile* del *backend*, instala sus dependencias. El `if` existe porque en este módulo todavía no hay *backend* (lo creas dentro, en el §4): sin él, el comando fallaría. Los paréntesis hacen que el `cd` solo valga para ese trozo.
3. Lo mismo para el *frontend*, con `npm ci`.

</details>

Ábrelo:

1. En el Mac, crea las carpetas: `mkdir -p ~/cursos/angular-django/biblioteca/.devcontainer ~/cursos/labs` (`labs/` es la de los laboratorios, que el contenedor también ve).
2. Guarda el `docker-compose.yml` de arriba en `biblioteca/` y los tres archivos de esta sección en `biblioteca/.devcontainer/`.
3. En VS Code, **File → Open Folder** con `biblioteca/` y, en la paleta de comandos (⇧⌘P), **Dev Containers: Reopen in Container**. La primera vez construye la *image* (unos minutos) y arranca los servicios; abajo a la izquierda verás «Dev Container: Biblioteca». Al abrirse aparecen `backend/`, `frontend/`, `gastos-ws/` y `consumidor/` vacías (solo con el `.venv/` o el `node_modules/` de su *volume*): las crea Docker al montar los *volumes*.
4. Abre una terminal (**Terminal → New Terminal**). Ya es **dentro** del contenedor: el *prompt* dice `dev@…:/workspace$`, y `/workspace` es tu `biblioteca/`. Ahí van todos los comandos del curso (`uv`, `npx ng`, `psql`, `git`…). Si el *prompt* es el de tu Mac, no estás dentro.

Dos reglas para todo el curso:

- **Django y Angular, con `0.0.0.0`.** Dentro del contenedor, arráncalos con `runserver 0.0.0.0:8000` y `ng serve --host 0.0.0.0`; si no, tu navegador no los ve. Por defecto escuchan en `127.0.0.1` del contenedor, y el puerto publicado llega por su interfaz de red, no por su *loopback*: `0.0.0.0` significa "todas las interfaces". Luego entras como siempre, por `localhost:8000` y `localhost:4200`.
- **Los comandos `docker`, en una terminal del Mac.** `docker compose ps`, `docker compose logs -f db`, `docker compose up -d redis`… se lanzan en `biblioteca/` desde una terminal del Mac (el contenedor no tiene Docker dentro) y actúan sobre los mismos *containers*.

Compruébalo desde la terminal de VS Code:

```bash
PGPASSWORD=biblioteca psql -h localhost -U biblioteca -c 'select version()'   # PostgreSQL 17, en su container
python3 --version && uv --version && node --version
```

> Redis, RabbitMQ, S3 y Mailpit arrancan ya con el contenedor, aunque no los uses hasta su módulo. Cuando un módulo diga `docker compose up -d redis`, ya lo tienes; si lo lanzas igualmente, contesta `Running` y no hace nada.
>
> Si cambias algo de `.devcontainer/` (otra versión de Playwright, un paquete de sistema): **Dev Containers: Rebuild Container**.

---

## 4. Crear el backend

```bash
cd /workspace/backend      # en la terminal de VS Code: biblioteca/backend (ya existe: ahí va el volumen del .venv)
uv init --app --name biblioteca --python 3.13 --vcs none   # sin --vcs none crearía backend/.git (§7)
uv add "django>=6.1,<6.2" "psycopg[binary]" django-environ
uv add --dev ruff pytest pytest-django ipython

uv run django-admin startproject config .
rm main.py                  # uv init crea un main.py de ejemplo que no usaremos
```

El `.` final es importante: crea el proyecto en la carpeta actual en vez de anidar otra carpeta `config/config`. Resultado:

```
backend/
├── config/
│   ├── __init__.py
│   ├── asgi.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── .python-version
├── README.md
├── manage.py
├── pyproject.toml
└── uv.lock
```

`uv init` crea también `README.md` y `.python-version` (la versión de Python que usa `uv` en esta carpeta). Con `--vcs none` no crea un repositorio de Git: el repositorio es `biblioteca/` entero (§7), y uno dentro de `backend/` dejaría el código del *backend* fuera de los *commits*.

Comprueba que arranca:

```bash
uv run python manage.py runserver 0.0.0.0:8000
# http://localhost:8000 en el navegador del Mac → página de bienvenida de Django
```

> 📝 Todo comando de Python va con `uv run …`. Así siempre usas el *virtual environment* del proyecto sin tener que activarlo. Si prefieres activarlo: `source .venv/bin/activate`.

En el módulo 01 reorganizaremos `settings.py` en varios archivos por entorno y crearemos las apps.

---

## 5. Crear el frontend

> **En el contenedor de desarrollo ya tienes Node 24** (`node -v`): lo de `nvm` de este apartado solo hace falta si algún día trabajas fuera de él.

Primero usar como gestor de versiones de node `nvm`. Comprobamos nuestra version instalada
```bash
node -v
npm -v
```
para angular 22 necesitamos al menos una version de node 24.15.0 o superior, si no es así debemos actualizar nuestro node a la última version de node 24 

```bash
nvm install 24
nvm use 24
nvm alias default 24
```
Después de instalar la verison correcta de node vamos a instalar el cli de la versión de angular q queramos pero en local (no lo instalamos global porque podemos tener varios proyectos en distintas versiones de angular) para ello

```bash
npm install @angular/cli@22 --save-dev
```

ahora ya tenemos el CLI de angular instalado y para usar ese cli en local debemos usar el comando `npx ng ...` así q para generar nuetsro proyecto de angular hacemos:

```bash
cd ../   # biblioteca/
npx ng new frontend --style=scss --ssr=false
cd frontend
npx ng serve --host 0.0.0.0   # 0.0.0.0: que lo vea el navegador del Mac
# http://localhost:4200
```

El CLI te preguntará por herramientas de IA (inteligencia artificial, opcional) y te generará un proyecto **standalone, zoneless y con Vitest** (es lo que trae Angular 22 por defecto). Lo veremos en la Parte 3.

---

## 6. Editor

El curso usa **VS Code** con la extensión *Dev Containers* (§3). Las demás se instalan solas dentro del contenedor (las lista `devcontainer.json`):

- **Claude Code**.
- **Python** y **Ruff** (*linter* y *formatter* de Python).
- **Angular Language Service** (autocompletado y errores en *templates*).
- **ESLint** y **Prettier**.

Configura Ruff en `backend/pyproject.toml`:

```toml
[tool.ruff]
line-length = 100
target-version = "py313"
extend-exclude = ["*/migrations/*"]        # las migraciones las genera Django: no se tocan a mano

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "DJ"]  # DJ = reglas específicas de Django
ignore = ["E501"]                          # la longitud la gestiona `ruff format`; un comentario largo no es un error

[tool.ruff.lint.per-file-ignores]
"config/settings/*.py" = ["F403", "F405"]  # `from .base import *` es el patrón de los settings por entorno
```
### Ruff: configuración y reglas para un backend Django

Esta configuración define **qué reglas debe aplicar Ruff a tu backend Django**, qué archivos debe excluir y qué excepciones debe permitir.

Vamos a explicar cada apartado y, especialmente, por qué se utilizan esas reglas en un proyecto Django.

#### 1. Configuración general: `[tool.ruff]`

```toml
[tool.ruff]
line-length = 100
target-version = "py313"
extend-exclude = ["*/migrations/*"]
```

| Configuración              | Significado                                                                     |
| -------------------------- | ------------------------------------------------------------------------------- |
| `line-length = 100`        | Establece 100 caracteres como longitud de referencia para las líneas de código. |
| `target-version = "py313"` | Ruff adapta sus comprobaciones y modernizaciones a Python 3.13.                 |
| `extend-exclude`           | Excluye determinados archivos del análisis.                                     |

##### ¿Por qué excluir las migraciones?

Django genera automáticamente archivos como:

```text
migrations/
├── 0001_initial.py
├── 0002_add_user_field.py
└── 0003_alter_product.py
```

Estos archivos contienen código generado por Django. No suele tener sentido aplicarles las mismas reglas de calidad que al código que escribes manualmente.

Además, `extend-exclude` amplía las exclusiones predeterminadas de Ruff, no las sustituye.

#### 2. Reglas del linter: `[tool.ruff.lint]`

```toml
[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "DJ"]
ignore = ["E501"]
```

Aquí está la parte más importante.

`select` indica qué familias de reglas quieres activar.

| Código | Nombre         | Qué comprueba                                                                             |
| ------ | -------------- | ----------------------------------------------------------------------------------------- |
| `E`    | pycodestyle    | Errores de estilo y convenciones de Python.                                               |
| `F`    | Pyflakes       | Imports sin utilizar, variables no utilizadas y errores similares.                        |
| `I`    | isort          | Orden y organización de imports.                                                          |
| `B`    | flake8-bugbear | Posibles errores y malas prácticas que pueden generar bugs.                               |
| `UP`   | pyupgrade      | Código antiguo que puede modernizarse utilizando características de Python más recientes. |
| `DJ`   | flake8-django  | Problemas y malas prácticas específicas de Django.                                        |

##### Algunos ejemplos prácticos

###### E: errores de estilo

```python
x=10
```

Ruff puede indicar que falta un espacio alrededor del operador.

###### F: errores de código

```python
import os

def get_user():
    return "David"
```

Detecta que `os` no se utiliza.

###### I: organización de imports

Antes:

```python
import django
import os
from django.db import models
import json
```

Después de ordenar:

```python
import json
import os

import django
from django.db import models
```

###### B: posibles bugs

```python
def process_items(items=[]):
    return items
```

Detecta el uso de una lista mutable como argumento predeterminado.

Esto puede provocar comportamientos inesperados porque Python comparte ese objeto entre llamadas.

###### UP: modernización de Python

Por ejemplo, Ruff puede detectar código antiguo:

```python
from typing import List

def get_users() -> List[str]:
    return []
```

Y recomendar:

```python
def get_users() -> list[str]:
    return []
```

Esto es posible desde Python 3.9.

###### DJ: reglas específicas de Django

Por ejemplo, puede detectar patrones problemáticos relacionados con:

- Configuración de `Model`.
- Consultas ORM (*Object-Relational Mapping*).
- Uso de `null` y `blank`.
- Configuración de campos.
- Patrones habituales de Django.

Es especialmente interesante porque añade comprobaciones que un linter genérico de Python no conoce.

##### ¿Qué significa `ignore = ["E501"]`?

`E501` comprueba si una línea supera la longitud máxima establecida.

En tu caso:

```toml
line-length = 100
ignore = ["E501"]
```

Aunque estableces 100 caracteres, desactivas la comprobación de longitud de línea del linter.

¿Por qué?

Porque dejas que `ruff format` se encargue del formato del código.

Por ejemplo:

```bash
ruff format .
```

**Matiz importante:** `ruff format` intenta respetar `line-length`, pero no garantiza que todas las líneas tengan como máximo 100 caracteres. Hay expresiones que no puede dividir automáticamente.

#### 3. Excepciones por archivo

```toml
[tool.ruff.lint.per-file-ignores]
"config/settings/*.py" = ["F403", "F405"]
```

Esto permite ignorar determinadas reglas exclusivamente en los archivos que coincidan con ese patrón.

En este caso, dentro de `config/settings/*.py` se ignoran dos reglas:

| Regla  | Significado                                                                                           |
| ------ | ----------------------------------------------------------------------------------------------------- |
| `F403` | Detecta imports mediante `from module import *`.                                                      |
| `F405` | Detecta nombres utilizados que podrían proceder de un import con `*`, sin poder determinar su origen. |

##### ¿Por qué se hace esto en Django?

Es habitual tener una estructura de configuración por entornos:

```text
config/
└── settings/
    ├── __init__.py
    ├── base.py
    ├── development.py
    ├── production.py
    └── testing.py
```

Por ejemplo:

**development.py**

```python
from .base import *

DEBUG = True
```

**production.py**

```python
from .base import *

DEBUG = False
```

El problema es que Ruff detecta:

- `F403`: estás importando todo mediante `*`.
- `F405`: Ruff no puede determinar de dónde proceden las variables heredadas de `base.py`.

Sin embargo, es un patrón intencionado en esta arquitectura de settings.

Por eso permites esas excepciones exclusivamente en esa carpeta.

#### 4. Resumen: ¿qué estás consiguiendo?

| Elemento           | Configuración         |
| ------------------ | --------------------- |
| Versión de Python  | Python 3.13           |
| Longitud de línea  | 100 caracteres        |
| Migraciones Django | Excluidas             |
| E                  | Estilo                |
| F                  | Errores estáticos     |
| I                  | Imports               |
| B                  | Posibles bugs         |
| UP                 | Modernización         |
| DJ                 | Django                |
| F403               | Excepción en settings |
| F405               | Excepción en settings |

Con esta configuración consigues:

- Mantener un estilo consistente.
- Detectar errores potenciales antes de ejecutar el código.
- Organizar automáticamente los imports.
- Modernizar código Python.
- Aplicar comprobaciones específicas de Django.
- Evitar analizar archivos generados automáticamente.
- Permitir patrones intencionados en la configuración por entornos.

#### 5. Comandos para trabajar con esta configuración

```bash
# Analizar todo el backend
ruff check .

# Corregir automáticamente los problemas solucionables
ruff check . --fix

# Formatear el código
ruff format .

# Comprobar el formato sin modificar archivos
ruff format --check .
```

```bash
uv run ruff check . --fix
uv run ruff format .
```

---

## 7. Git

```bash
cd /workspace   # en la terminal de VS Code: biblioteca/ (el contenedor solo ve esta carpeta)
git init
```

`.gitignore` mínimo en la raíz:

```gitignore
# Python
__pycache__/
*.pyc
.venv/
.env

# Node / Angular
node_modules/
dist/
.angular/

# Varios
.DS_Store
*.log
media/
```

> 💡 Haz un *commit* al terminar cada módulo (`git commit -m "módulo 07: consultas ORM"`). Te permite volver atrás y comparar.

---

## ✅ Checklist

- [ ] Docker Desktop, VS Code con *Dev Containers* y Git instalados en el Mac.
- [ ] **Dev Containers: Reopen in Container** abre `biblioteca/` dentro del contenedor, y `psql -h localhost` llega a PostgreSQL.
- [ ] `uv run python manage.py runserver 0.0.0.0:8000` muestra la página de Django en `localhost:8000`.
- [ ] `npx ng serve --host 0.0.0.0` muestra la app de Angular en `localhost:4200`.
- [ ] Repositorio Git inicializado con su `.gitignore`.
