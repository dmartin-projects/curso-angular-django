# 64 · Docker para Django + Angular

> **Objetivo:** empaquetar todo el *stack* en *containers* como se hace en producción: *images* **multi-stage** pequeñas y seguras para Django (con `uv`) y para Angular (compilado y servido como *static files*), un **Docker Compose** de desarrollo y otro de producción con web, *worker* y *beat* de Celery, PostgreSQL, Redis, RabbitMQ y RustFS (S3 local), con *healthchecks*, *volumes*, *environment variables* y *migrations*.
>
> **Documentación oficial:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) · [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/) · [Compose file reference](https://docs.docker.com/reference/compose-file/) · [uv en Docker](https://docs.astral.sh/uv/guides/integration/docker/) · [Desplegar Django con ASGI](https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/) · [Gunicorn](https://docs.gunicorn.org/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de Docker: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Los ejemplos de esta parte usan **Gastos**, el proyecto final (módulo 70): una app de gastos domésticos con una web Django, dos *workers* de Celery (uno general y otro para leer tickets con OCR), *beat*, un *worker* de `django.tasks` para los emails, PostgreSQL, Redis, RabbitMQ y un *proxy*. Es la biblioteca con más procesos.

Cuando tengas Gastos funcionando en tu contenedor de desarrollo (Parte 5), querrás ponerlo en un servidor. Para que arranque allí necesitas:

1. **El mismo Python y las mismas librerías.** Python 3.13, los 220 paquetes de `uv.lock`, y además librerías **del sistema**: `libpq` para PostgreSQL, Pango para los PDF, Tesseract para el OCR. Si el servidor tiene otra versión de cualquiera, aparece el clásico "*en mi máquina funciona*".
2. **Diez procesos a la vez.** La web, dos *workers* de Celery, *beat*, el *worker* de los emails, PostgreSQL, Redis, RabbitMQ, el *proxy*… Cada uno con su comando, su orden de arranque y su forma de reiniciarse si se cae.
3. **Que no se pisen.** PostgreSQL de producción y el de pruebas en la misma máquina, *ports* que chocan, datos que no deben perderse al actualizar.

A mano, eso es un documento de 40 pasos que nadie sigue igual dos veces. **Docker empaqueta cada proceso con todo lo que necesita en una *image*** (el sistema, Python, las librerías y tu código), y esa *image* arranca igual en tu Mac, en la CI y en el servidor. **Docker Compose describe en un archivo YAML todos los procesos juntos** (*services*), cómo se conectan y en qué orden arrancan.

### La idea en una imagen: *image*, *container*, *volume*

![Del Dockerfile a la image y de la image a los containers](img/64-capas.svg)

- El **`Dockerfile`** es la receta. Cada instrucción crea una ***layer*** (capa), y Docker las guarda en *cache*: si una *layer* no cambia, no se rehace. Por eso **las dependencias van antes que el código**: tocas `app.py` y `pip install` no se repite.
- La ***image*** es el resultado: un paquete **inmutable** (no cambia nunca) con su etiqueta (*tag*), p. ej. `gastos-backend:1.4.2`.
- Un ***container*** es una *image* en marcha. Piensa en una clase y sus instancias: **de una *image* salen muchos *containers***. En Gastos, `web`, `worker` y `beat` son la misma *image* con distinto *command*.
- Todo lo que un *container* escribe va a una *writable layer* que **se pierde al borrarlo**. Lo que tiene que sobrevivir (la base de datos, los archivos subidos) va en un ***volume***.

| | *Image* | *Container* | *Volume* |
|---|---|---|---|
| Es como… | Una clase (o un `.iso`) | Una instancia en marcha | Un disco externo enchufado |
| ¿Cambia? | No: inmutable | Sí, pero lo pierde al borrarse | Sí, y lo conserva |
| Se crea con | `docker build` | `docker run` / `compose up` | `volumes:` en el Compose |
| Si la borras… | La vuelves a construir o a descargar | Arrancas otro igual | **Pierdes los datos** |

### Pruébalo: la *layer cache* y un *container* que olvida

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/64-docker/`, fuera de la biblioteca, con Docker Desktop arrancado. Crea ahí los tres archivos de abajo (`requirements.txt`, `app.py` y `Dockerfile`) y lanza los comandos desde esa carpeta. No necesitas Python ni Django en el Mac: todo se instala dentro de la *image* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```text
# requirements.txt
django==6.1.*
```

```python
# app.py
import django, platform, getpass
print(f"Django {django.get_version()} · Python {platform.python_version()} · usuario {getpass.getuser()}")
```

```dockerfile
# Dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
CMD ["python", "app.py"]
```

```bash
docker build --progress=plain -t hola .     # 1.ª vez: lo construye todo
docker run --rm hola
echo 'print("cambio en el código")' >> app.py
docker build --progress=plain -t hola .     # 2.ª vez: solo cambia app.py
docker run --rm hola
```

```text
#8 [4/5] RUN pip install --no-cache-dir -r requirements.txt
#8 DONE 4.8s                                         ← 1.ª vez: instala Django
Django 6.1.2 · Python 3.13.18 · usuario root

#8 [4/5] RUN pip install --no-cache-dir -r requirements.txt
#8 CACHED                                            ← 2.ª vez: no ha cambiado nada antes
#9 [5/5] COPY app.py .
#9 DONE 0.0s
Django 6.1.2 · Python 3.13.18 · usuario root
cambio en el código
```

Ahora, el sistema de archivos efímero y el *volume*:

```bash
docker run --rm hola sh -c 'echo "un dato" > /app/nota.txt && ls -C /app'   # app.py nota.txt requirements.txt
docker run --rm hola ls -C /app                                           # app.py requirements.txt  ← nota.txt ya no está
docker run --rm -v datos-demo:/datos hola sh -c 'echo "un dato" > /datos/nota.txt'
docker run --rm -v datos-demo:/datos hola cat /datos/nota.txt             # un dato  ← el volume lo conserva
```

Lo que tienes que ver:

- **En la 2.ª *build*, `pip install` sale `CACHED`.** Ahora cambia el orden (`COPY . .` antes del `RUN pip install`) y repítelo: cada cambio en `app.py` vuelve a instalar Django (`#8 DONE 5.7s` en nuestra prueba). Con 220 paquetes, son minutos en cada *build*.
- **El *container* corre como `root`.** La *image* de Gastos crea un usuario sin privilegios (`USER app`, §3) para que, si alguien explota la app, no sea *root*.
- **Cada `docker run` es un *container* nuevo desde la misma *image***: nada de lo que escribió el anterior existe. Por eso PostgreSQL siempre lleva un *volume*.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Multi-stage build* (`AS builder` + `COPY --from`) | La *image* final no lleva compiladores, `uv` ni *caches* | *Images* de 1 GB, más lentas de subir y con más superficie de ataque |
| Dependencias antes que el código | La *layer* de `uv sync` se reutiliza | Cada cambio de una línea reinstala todo |
| `.dockerignore` | No envía `.venv`, `.git` ni `.env` al *build* | *Builds* lentos y, peor, **tu `.env` dentro de la *image*** |
| `USER app` | El proceso no es *root* | Un fallo en la app da *root* dentro del *container* |
| `HEALTHCHECK` / `healthcheck:` | Docker sabe si el proceso **responde**, no solo si existe | El *proxy* manda tráfico a una web colgada |
| *Volume* (`pgdata`) | Los datos sobreviven al *container* | `docker compose down` y adiós base de datos |
| *Service* `migrate` + `depends_on` | Las *migrations* corren una vez y antes que todo | *Race conditions* entre *replicas*; `beat` falla con `relation … does not exist` |
| `restart: unless-stopped` | Si el proceso muere, Docker lo levanta | Una caída a las 3 de la mañana deja la app parada hasta que te enteras |
| *Log rotation* (`max-size`) | Los *logs* no llenan el disco | Una VM (*Virtual Machine*) pequeña sin disco en semanas |
| *Environment variables* (`env_file`) | Los secretos llegan al arrancar, no en la *image* | Cualquiera con acceso al *registry* lee tu `SECRET_KEY` |

### Dónde lo verás en Gastos

- **`backend/Dockerfile`** (módulo 83): la *image* *multi-stage* con `uv`, usuario `app`, `collectstatic` en el *build* con `config/settings/build.py` y Gunicorn + Uvicorn (ASGI). Es el código del §3.
- **`compose.yaml`** (módulo 71): la infraestructura de **desarrollo** (PostgreSQL, Redis, RabbitMQ, RustFS, Mailpit); Django, Celery y Angular corren en su contenedor de desarrollo (`.devcontainer/`, módulo 71, con el `Dockerfile` del 00), que se suma a este archivo.
- **`compose.prod.yaml`** e **`infra/proxy.Dockerfile`** (módulo 83): la imagen de abajo hecha realidad, con el *proxy* Caddy que lleva dentro la SPA de Angular.

![Los services de compose.prod.yaml y cómo se conectan](img/64-compose.svg)

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Cambias una línea de una <i>view</i> y reconstruyes. Tarda tres minutos. ¿Qué está mal en el <code>Dockerfile</code>?</summary>

El orden de las *layers*: se copia el código (`COPY . .`) **antes** de instalar las dependencias, así que cualquier cambio invalida la *layer cache* de la instalación. Primero `pyproject.toml` + `uv.lock` y `uv sync`; después el código (§3).
</details>

<details>
<summary>2. Haces <code>docker compose down</code> y luego <code>up</code>. ¿Sigues teniendo tus datos de PostgreSQL? ¿Y con <code>down -v</code>?</summary>

Con `down`, sí: los *containers* se borran, pero el *volume* `pgdata` no. Con `down -v` se borran también los *volumes*: base de datos vacía. En producción, nunca `-v`.
</details>

<details>
<summary>3. Dentro del Compose, Django intenta conectarse a PostgreSQL en <code>localhost:5432</code> y falla. ¿Por qué?</summary>

Cada *container* tiene su propio `localhost`: dentro del *container* `web`, `localhost` es el propio `web`. Los *services* se encuentran **por nombre** en la *network* de Compose: `db:5432`.
</details>

<details>
<summary>4. ¿Por qué <code>web</code>, <code>worker</code> y <code>beat</code> son la misma <i>image</i> y no tres?</summary>

Para que ejecuten **exactamente el mismo código**: si la web se actualiza y el *worker* no, las *tasks* se ejecutan con código viejo (y modelos que ya no coinciden con la base de datos). Una *image*, una versión; lo único que cambia es el *command* (§6).
</details>

> **Ahora sí, el detalle.** Los conceptos en una tabla (§1), la *image* de Django paso a paso (§3) y la de Angular (§4), el Compose de desarrollo (§5) y el de producción con todos los *services* (§6), los secretos en `.env` (§7) y la depuración (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Conceptos en un minuto

| Concepto | Qué es |
|---|---|
| **Image** | Plantilla inmutable con el sistema, dependencias y tu código (se construye con un `Dockerfile`) |
| **Container** | Una *image* en ejecución (con su proceso, *network* y sistema de archivos efímero) |
| **Layer** | Cada instrucción del `Dockerfile` crea una *layer* cacheada: si no cambia, no se reconstruye |
| **Volume** | Datos que sobreviven al *container* (la base de datos, los archivos subidos) |
| **Network** | Los *services* de un Compose se ven por **nombre** (`db`, `redis`, `rabbitmq`) |
| **Multi-stage build** | Varias etapas (*stages*) en un `Dockerfile`: compilar en una "gorda" y copiar solo el resultado a una final "delgada" |

**Un proceso por *container***: web, *worker* de Celery y *beat* son ***containers* distintos** a partir de **la misma *image*** con distinto *command*.

## 2. Estructura del proyecto

```
proyecto/
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── config/
│   └── …apps
├── frontend/                # sin Dockerfile: la SPA va dentro de la image del proxy (§4)
│   └── …
├── infra/
│   ├── Caddyfile            # o nginx/ (módulo 65)
│   ├── proxy.Dockerfile     # Caddy + la SPA compilada (§4)
│   ├── proxy.Dockerfile.dockerignore
│   ├── desplegar.sh         # módulo 66
│   └── backup.sh            # módulo 67
├── compose.yaml             # desarrollo
├── compose.prod.yaml        # producción
└── .env.example             # variables documentadas (el .env real NO va al repositorio)
```

## 3. *Image* de Django (*multi-stage* con `uv`)

```dockerfile
# syntax=docker/dockerfile:1
# backend/Dockerfile

############ Etapa 1: dependencias ############
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Primero SOLO los archivos de dependencias: esta capa se cachea mientras no cambien
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev
# (Solo las dependencias: el código no hace falta aquí. El proyecto no es un paquete, no tiene [build-system],
# así que no hay nada más que instalar con él)

############ Etapa 2: imagen final ############
FROM python:3.13-slim AS runtime

# Librerías del sistema que necesita la app en ejecución:
# libpq (psycopg), pango/harfbuzz (WeasyPrint, módulo 21; Gastos lo usa en el 78), tesseract (OCR, módulo 74),
# gettext (compilemessages)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu-core \
        tesseract-ocr tesseract-ocr-spa gettext curl \
    && rm -rf /var/lib/apt/lists/*

# Usuario sin privilegios
RUN groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    XDG_CACHE_HOME=/tmp/.cache \
    DJANGO_SETTINGS_MODULE=config.settings.prod

# Por capas, de lo que menos cambia a lo que más: primero las dependencias (cientos de MB), al final el código
# (unos MB). Una versión nueva solo construye y sube la última
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app . /app

# Estáticos y traducciones en el build, con unos ajustes que no necesitan BD ni secretos reales
RUN DJANGO_SETTINGS_MODULE=config.settings.build python manage.py collectstatic --noinput \
 && if [ -d locale ]; then DJANGO_SETTINGS_MODULE=config.settings.build python manage.py compilemessages --ignore=.venv; fi

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:8000/health/live/ || exit 1

# ASGI: vistas normales, async, SSE y WebSockets (Channels) en el mismo servidor
CMD ["gunicorn", "config.asgi:application", \
     "--worker-class", "uvicorn_worker.UvicornWorker", \
     "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--max-requests", "1000", "--max-requests-jitter", "100", \
     "--graceful-timeout", "30", "--access-logfile", "-", \
     "--no-control-socket"]
```

Es la versión general, con traducciones (`gettext` y `compilemessages`). Gastos no tiene carpeta `locale/`, así que su `Dockerfile` (solución 1) no lleva esas dos piezas.

> 🔎 **`XDG_CACHE_HOME=/tmp/.cache`.** Comprobado con la *image* oficial `python:3.13-slim`: `/app` (el `HOME` del usuario `app`) es de `root`, porque lo crea `WORKDIR` antes del `COPY --chown`, y el usuario `app` no puede escribir en él. Es lo que queremos: el código no se puede modificar desde dentro. Pero fontconfig, que usa WeasyPrint para los PDF, guarda su *cache* en `~/.cache` y, sin sitio donde escribir, saca `Fontconfig error: No writable cache directories` en cada proceso. Con la *cache* en `/tmp` desaparece el aviso y el código sigue siendo de solo lectura.

> 🔎 **`--no-control-socket`.** Desde la 25.1, gunicorn abre un *control socket* para [`gunicornc`](https://gunicorn.org/guides/gunicornc/) (ver los *workers*, cambiar cuántos hay, recargar) en `$XDG_RUNTIME_DIR/gunicorn.ctl` o, si esa variable no existe, en `~/.gunicorn/gunicorn.ctl`. En la *image*, `~` es `/app`, que es de `root`: con el socket activo, cada arranque deja en el *log* `Control server error: [Errno 13] Permission denied: '/app/.gunicorn'` (y sigue sin socket). Se desactiva en lugar de llevarlo a `/tmp` (`--control-socket /tmp/gunicorn.ctl`) porque de los procesos ya se encarga Docker: los reinicia, los replica y les pone un límite de memoria pensado para tres *workers*, que cambiarlos en caliente se saltaría.

```python
# config/settings/build.py
"""SOLO para los comandos del build de la imagen (collectstatic): sin BD ni secretos reales (módulo 64)."""

import os

for variable in ("DJANGO_SECRET_KEY", "JWT_SIGNING_KEY", "IA_API_KEY", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY",
                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):  # fmt: skip
    os.environ.setdefault(variable, "solo-para-el-build")
for variable in ("DJANGO_CSRF_TRUSTED_ORIGINS", "FRONTEND_URL", "S3_ENDPOINT_URL"):
    os.environ.setdefault(variable, "https://build.invalid")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "build.invalid")
os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/build.db")

from .prod import *  # noqa: E402,F401,F403
```

Claves:

- **`# syntax=` va en la PRIMERA línea**, antes de cualquier comentario. 🔎 Comprobado: con un comentario delante, BuildKit la trata como un comentario más y la ignora sin avisar (aquí no se nota porque el *frontend* integrado ya entiende `RUN --mount`, pero la directiva no hace nada).
- **Orden de las *layers***: dependencias antes que el código, **también en la *image* final**. Cambiar una *view* no reinstala los paquetes (la *cache* del *builder*) y, además, la versión nueva solo trae una *layer* nueva: la del código. Si la etapa final copiara `/app` entero (`.venv` y código juntos) en un solo `COPY`, cada cambio de una línea generaría una *layer* de cientos de MB, que el CI sube a GHCR (*GitHub Container Registry*) y la VM descarga en cada despliegue. Con dos `COPY`, la del `.venv` tiene el mismo *digest* mientras no cambie `uv.lock`, y ni se sube ni se descarga.
- **`--mount=type=cache`**: la *cache* de `uv` persiste entre *builds* (en la máquina que construye), y **no** acaba en la *image*.
- **`UV_COMPILE_BYTECODE=1` y `PYTHONDONTWRITEBYTECODE=1` no se contradicen.** El primero (en el *builder*) deja las dependencias ya compiladas a `.pyc`, y cada proceso arranca antes. El segundo (en la *image* final) hace que Python no intente escribir los `.pyc` de tu código en `/app`, donde el usuario `app` no puede escribir. Y `UV_LINK_MODE=copy`: la *cache* de uv está en otro sistema de archivos (el `--mount`), y desde ahí no se pueden hacer *hard links*.
- `uv sync --locked`: falla si `uv.lock` no coincide con `pyproject.toml` (*builds* reproducibles). `--no-dev`: sin pytest, ruff…
- La etapa final (*final stage*) no tiene `uv`, compiladores ni *caches*: solo el *virtual environment* y el código.
- **Usuario sin privilegios** (`USER app`): si alguien explota la app, no es *root* en el *container*.
- `collectstatic` en el *build*: los *static files* van dentro de la *image* y los sirve WhiteNoise o el *proxy* (módulo 65).
- Número de *workers*: la regla clásica es `2 × núcleos + 1` (5 con 2 vCPU). Aquí son 3 porque la máquina no es solo de la web: comparte CPU y memoria con PostgreSQL y los *workers* de Celery, y el *service* `web` tiene un límite de 1 GB (§6). Además, cada *worker* de uvicorn atiende muchas conexiones a la vez (ASGI), así que hacen falta menos procesos.
- `--max-requests` recicla *workers* periódicamente (mitiga *memory leaks* de librerías).

> 📝 **ARM (*Advanced RISC Machines*) y x86**: la EC2 del módulo 68 es x86 (`amd64`), y un Mac con Apple Silicon es ARM. `python:3.13-slim` es multiplataforma, así que la misma `Dockerfile` sirve para las dos, pero una *image* construida en el Mac es ARM y en la EC2 da `exec format error`: constrúyela con `docker buildx build --platform linux/amd64` (o déjaselo al CI, que corre en x86). Las máquinas Graviton de AWS (`t4g`) son ARM: para ellas, `linux/arm64`. Algunos paquetes Python sin *wheels* para ARM necesitarían compiladores en el *stage* `builder`.

```gitignore
# backend/.dockerignore
.venv
**/__pycache__/
**/*.pyc
.env
.env.*
media/
staticfiles/
.pytest_cache/
.ruff_cache/
.coverage
htmlcov/
.git
```

> ⚠️ **`**/` delante**: a diferencia de `.gitignore`, los patrones de `.dockerignore` se anclan a la raíz del *build context*. `__pycache__/` solo excluiría el de la raíz; `**/__pycache__/` excluye también el de cada *app* y cada subcarpeta (`config/settings/__pycache__/`…).

> 🔐 **Sin secretos en la *image***: nada de `.env` copiado ni `ENV DJANGO_SECRET_KEY=…`. Las *images* se suben a *registries* y cualquiera con acceso puede leer sus *layers*. Los secretos llegan como ***environment variables*** al arrancar el *container*.

## 4. *Image* de Angular

El *frontend* compilado son *static files*: se construyen con Node y se sirven con un servidor web (en nuestro caso, el mismo *proxy*, Caddy; módulo 65). Del Node solo hace falta un *stage* que **produzca** `dist/`:

```dockerfile
# el stage de build (en Gastos, dentro de infra/proxy.Dockerfile: módulo 65, §3)
FROM node:24-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ .
RUN npx ng build --configuration production      # → /app/dist/gastos/browser
```

No hay `frontend/Dockerfile` ni una *image* "del *frontend*": la *image* del *proxy* copia `dist/gastos/browser` de este *stage* y lo sirve. Una *image* menos que versionar, y el *proxy* y la SPA siempre van juntos. La carpeta lleva el nombre del proyecto de Angular (`gastos`, en `angular.json`).

## 5. Compose de desarrollo

Este `compose.yaml` es la **infraestructura** de desarrollo. Django, Celery y Angular corren en el **contenedor de desarrollo** (`.devcontainer/`: el de la biblioteca, del módulo 00; el de Gastos, del 71), que se suma a este archivo sin cambiarlo (dentro de él, `localhost:5432`, `:6379`… llegan a estos servicios): con recarga al guardar, el *debugger* de VS Code y los mismos paquetes de sistema que la *image* de producción de la sección 3 (abajo, *El contenedor de desarrollo y la image de producción*):

```yaml
# compose.yaml
name: gastos-dev                             # nombre del proyecto: ver la nota de la sección 6
services:
  db:
    image: postgres:17
    environment:
      POSTGRES_DB: gastos
      POSTGRES_USER: gastos
      POSTGRES_PASSWORD: gastos
    ports: ["5432:5432"]
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U gastos -d gastos"]
      interval: 5s
      retries: 10

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

  rabbitmq:
    image: rabbitmq:4.2-management-alpine
    ports: ["5672:5672", "15672:15672"]          # 15672: panel web (guest/guest)
    environment:
      # El nombre del nodo, fijo. RabbitMQ guarda sus datos en /var/lib/rabbitmq/mnesia/<nodo>, y el nodo se llama
      # por defecto como el hostname del contenedor, que cambia cada vez que Compose lo recrea: con otro nombre, el
      # broker arrancaría vacío (sin las colas ni los mensajes pendientes) aunque Compose le deje el mismo volumen
      RABBITMQ_NODENAME: rabbit@localhost

  s3:
    image: rustfs/rustfs:1.0.0                   # S3 local (MinIO ya no publica imágenes: módulo 00)
    environment:
      RUSTFS_ACCESS_KEY: rustfs
      RUSTFS_SECRET_KEY: rustfs12345
      RUSTFS_CONSOLE_ENABLE: "true"
    ports: ["9000:9000", "9001:9001"]            # 9001: consola en /rustfs/console/
    volumes: [s3data:/data]

  mailpit:
    image: axllent/mailpit
    ports: ["1025:1025", "8025:8025"]

volumes:
  pgdata:
  s3data:
```

```bash
docker compose up -d                   # levanta la infraestructura
docker compose logs -f rabbitmq
docker compose down                    # para (los volúmenes se conservan)
docker compose down -v                 # para y BORRA los volúmenes (BD desde cero)
```

**RabbitMQ, con el nombre de nodo fijo** (`RABBITMQ_NODENAME`). RabbitMQ guarda las *queues* en un directorio con el nombre del nodo, y ese nombre sale por defecto del *hostname* del *container*, que cambia cada vez que Compose lo recrea (`docker compose up` con una *image* o una configuración nueva): la *image* guarda `/var/lib/rabbitmq` en un *volume* propio y Compose se lo deja al recrearlo, pero el *broker* busca otro directorio y arranca vacío. 🔎 Comprobado (noviembre de 2026) con `rabbitmq:4.2-management-alpine`: una *queue* duradera con un mensaje desaparece al recrear el *container*, y con `rabbit@localhost` sigue ahí, con su mensaje.

¿Y Django? En desarrollo corre en el contenedor de desarrollo (el siguiente apartado), con tu código montado, y desde ahí llegan también los *E2E tests* (módulo 62). Para probar la *image* de producción con todos sus *services* está `compose.prod.yaml` (§6 y el módulo 83). En muchos tutoriales verás un *service* `web` con `runserver` dentro de este mismo archivo. Aquí no lo hay; el porqué, en "Un contenedor para trabajar, no un servicio por proceso", más abajo.

### El contenedor de desarrollo y la *image* de producción

Las dos salen de `python:3.13-slim` e instalan **los mismos paquetes de sistema** (libpq, Pango, Tesseract…): por eso
lo que pasa los tests en tu contenedor pasa en el servidor. Cambia lo demás:

| | `.devcontainer/Dockerfile` (desarrollo) | `backend/Dockerfile` (producción) |
|---|---|---|
| Código | Montado desde tu carpeta (`.:/workspace`): lo editas y se recarga | Copiado dentro (`COPY . /app`): inmutable |
| Dependencias | `uv sync` con las de desarrollo (pytest, ruff…), en un volumen | `uv sync --no-dev`, en una capa de la *image* |
| Además | Node, Angular, Playwright, git, psql | Solo lo que necesita Django para servir |
| Usuario | `dev`, con `sudo` | `app`, sin privilegios |
| Arranca con | `reenviar-puertos` (`localhost:5432`, `:6379`… hacia `db`, `redis`…, con socat) y a esperar: los procesos los lanzas tú | `gunicorn` (o el `command` de cada *service*) |

Y una regla que conviene seguir siempre: un paquete de sistema nuevo (una librería de C, un programa) se añade **a
los dos** `Dockerfile` en el mismo *commit*. Si solo va al de desarrollo, en tu máquina funciona y en producción no.

### Anatomía del contenedor de desarrollo

En el módulo 00 copiaste los tres archivos de `biblioteca/.devcontainer/` sin entrar en ellos. Ahora que sabes qué son una *image*, un *volume* y una *network*, vamos a desmontarlos. El de Gastos (módulo 71) usa el mismo `Dockerfile`; su `compose.yaml` y su `devcontainer.json` cambian lo propio del proyecto (`../compose.yaml` en lugar de `../docker-compose.yml`, sus *volumes* y su nombre), y lo que se ve aquí vale igual para los dos.

#### Qué pasa al pulsar *Reopen in Container*

1. VS Code lee **`devcontainer.json`**: qué archivos de Compose usar, en qué servicio entrar (`dev`) y cuáles arrancar.
2. Ejecuta en tu Mac un `docker compose up` normal con **dos archivos**: `docker compose -f docker-compose.yml -f .devcontainer/compose.yaml up -d …`. Compose los fusiona en **un solo proyecto** (`biblioteca-dev`) y crea su *network* (`biblioteca-dev_default`).
3. Construye la *image* de `dev` con **`.devcontainer/Dockerfile`** (solo la primera vez: después la reutiliza, como cualquier *image*).
4. Arranca `db`, `redis`… y, cuando `db` está sano, `dev`.
5. Ejecuta dentro de `dev` el **`postCreateCommand`**: `uv sync` y `npm ci`.
6. Instala en `dev` un pequeño servidor suyo y las extensiones. La ventana sigue en tu Mac; la terminal, Python, Ruff y Claude Code trabajan dentro.

```
Tu Mac                                       red del proyecto (biblioteca-dev_default)
┌────────────────────────┐        ┌──────────────────────────────────────────────────────┐
│ VS Code (la ventana)   │──────▶ │ dev   (tu carpeta en /workspace)                     │
│ navegador :4200 :8000  │──────▶ │   runserver :8000   ng serve :4200   (los lanzas tú) │
│ terminal: docker …     │        │   socat: localhost:5432 → db:5432, :6379 → redis…    │
└────────────────────────┘        │ db   redis   rabbitmq   s3   mailpit  (uno por servicio) │
                                  └──────────────────────────────────────────────────────┘
```

#### El `Dockerfile`, por partes

```dockerfile
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 … tesseract-ocr tesseract-ocr-spa … libmagic1t64 gettext \
        git postgresql-client age socat sudo less procps openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*
```

La misma base que la *image* de producción (§3) y los mismos paquetes de sistema (libpq, Pango, Tesseract), más las herramientas de trabajar: `git`, `psql`, `socat`… Es tu `brew install`, pero en Linux y fijado en un archivo.

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /usr/local/bin/
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/
```

`COPY --from=<image>` copia archivos **desde otra *image***, sin heredar de ella. Así uv y Node llegan ya compilados de sus *images* oficiales, en vez de instalarlos a mano. Es el mismo mecanismo que el *multi-stage build* de la §3.

```dockerfile
ARG PLAYWRIGHT_VERSION=1.64.1 NAVEGADOR=1
RUN … npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium …
```

Chromium y sus librerías, para los E2E (módulos 62 y 82). `ARG` es un parámetro de construcción: `NAVEGADOR=0` construye la *image* sin el navegador (más ligera, sin E2E). Tú no lo necesitas.

```dockerfile
COPY --chmod=755 <<'EOF' /usr/local/bin/reenviar-puertos
#!/bin/bash
for r in $REENVIOS; do
    puerto=${r%%:*} destino=${r#*:}
    socat TCP4-LISTEN:$puerto,bind=127.0.0.1,fork,reuseaddr TCP:$destino &
    …
done
exec sleep infinity
EOF
```

Un *script* escrito dentro del propio `Dockerfile` (un *heredoc*: todo hasta `EOF` es el contenido del archivo). Para cada entrada de `REENVIOS` (`5432:db:5432`…) arranca un `socat`. Lo explica el apartado de `socat`, más abajo. Al final, `sleep infinity`: el contenedor se queda esperando a que tú lances cosas.

```dockerfile
RUN useradd --create-home --uid 1000 … dev
USER dev
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1 PYTHONPYCACHEPREFIX=/home/dev/.cache/pycache
WORKDIR /workspace
```

Un usuario normal (`dev`) en vez de `root`, como en producción. Las `ENV` son ajustes finos: uv no descarga otro Python (usa el 3.13 de la base), los `print` salen al momento, y los `.pyc` van fuera de tu carpeta para que no se mezclen con los del Mac.

#### `.devcontainer/compose.yaml`: un servicio más

```yaml
services:
  dev:
    build: { context: .devcontainer, dockerfile: Dockerfile }
    ports: ["8000:8000", "4200:4200", …]
    environment:
      REENVIOS: >-
        5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 9000:s3:9000 1025:mailpit:1025 …
    command: ["reenviar-puertos"]
    volumes:
      - .:/workspace:cached
      - venv-backend:/workspace/backend/.venv
      - node-frontend:/workspace/frontend/node_modules
      - ${HOME}/cursos/labs:/home/dev/cursos/labs
      - claude:/home/dev/.claude
    depends_on: { db: { condition: service_healthy } }
```

- **Solo añade `dev`.** `docker-compose.yml` no cambia: sus servicios siguen igual, con sus puertos en tu Mac. Las rutas (`context`, `.`) se resuelven desde la carpeta del **primer** archivo de Compose (`biblioteca/`), no desde `.devcontainer/`.
- **`ports`**: los de los procesos que lanzas dentro (Django, Angular), para que tu navegador los vea.
- **`.:/workspace`**: un *bind mount*. Tu carpeta del Mac aparece dentro: editas en VS Code, y el contenedor lo ve al instante.
- **Los *volumes* encima de `.venv` y `node_modules`.** Montar un *volume* en una subcarpeta del *bind mount* lo «tapa»: dentro, `backend/.venv` es el *volume* (paquetes de Linux), no la carpeta de tu Mac (paquetes de macOS). Por eso no se pisan.
- **`claude`**: tu sesión de Claude Code sobrevive aunque reconstruyas el contenedor.

#### `devcontainer.json`

```jsonc
{
  "dockerComposeFile": ["../docker-compose.yml", "compose.yaml"],
  "service": "dev",
  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "dev"],
  "workspaceFolder": "/workspace",
  "shutdownAction": "stopCompose",
  "remoteUser": "dev",
  "postCreateCommand": "sudo chown dev:dev backend/.venv … && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && …",
  "customizations": { "vscode": { "extensions": ["anthropic.claude-code", "ms-python.python", "charliermarsh.ruff", …] } }
}
```

`shutdownAction: stopCompose` para los servicios al cerrar VS Code. El `chown` del `postCreateCommand` existe porque los *volumes* nuevos nacen de `root` y `dev` no podría escribir en ellos. Los `if` instalan solo lo que ya existe: en el módulo 00 aún no había ni `backend/` ni `frontend/`.

#### `socat`: por qué `localhost` funciona dentro

Dentro de un *container*, **`localhost` es el propio *container***. PostgreSQL no está en `dev`: está en `db`, otro *container* de la misma *network*. Así que, en `dev`, nadie escucha en `localhost:5432`.

[`socat`](http://www.dest-unreach.org/socat/) es un programa de Linux que hace de **puente**: escucha en un puerto y pasa todo lo que recibe a otra dirección. `TCP4-LISTEN:5432,…,fork TCP:db:5432` significa: «escucha en `localhost:5432` y, por cada conexión, abre otra a `db:5432` y pasa los bytes en los dos sentidos». Para Django, PostgreSQL está en `localhost`, como si lo hubieras instalado.

¿Por qué no poner directamente `db:5432` en el `.env`? Se puede, y es lo más común. Aquí no compensa por dos servicios a los que también entra tu navegador:

| | Con `socat` (`localhost`) | Con los nombres (`db`, `s3`, `oidc`…) |
|---|---|---|
| `.env` y docs | Iguales que fuera del contenedor | Otros valores dentro del contenedor |
| Enlaces firmados de S3 (módulo 20) | Django los firma para `localhost:9000`, y tu navegador los abre | Django los firmaría para `s3:9000`, que tu navegador no conoce: harían falta dos direcciones de S3 |
| Emisor de OpenID Connect (módulo 91) | `localhost:8089` para Django y para el navegador | El navegador ve `localhost:8089` y Django `oidc:8080`; el emisor debe ser el mismo y la validación falla |

**`socat` es solo de desarrollo.** En producción no hay puente ni `localhost`: Django, Celery y el resto van cada uno en su *container* y usan los nombres de la *network* (`db:5432`, `redis:6379`…, en el `.env` del servidor, §6 y §7). Y lo que también abre el navegador, S3 y el proveedor de login, son direcciones reales de internet (el S3 de tu proveedor, `accounts.google.com`), las mismas para Django y para el navegador: el problema de la tabla no existe.

#### Un contenedor para trabajar, no un servicio por proceso

Podrías añadir a `docker-compose.yml` dos servicios, `backend` (con `runserver`) y `frontend` (con `ng serve`), y `docker compose up` levantaría la aplicación entera. Va bien para una demo, pero no para programar. Cada comando sería un `docker compose exec backend …`, VS Code solo entra en uno de los dos, y hay tareas que necesitan Python y Node juntos: los E2E arrancan Django y Angular a la vez, y Claude Code trabaja en los dos lados. `dev` es tu puesto de trabajo: no arranca nada por sí mismo, tiene todas las herramientas, y desde su terminal lanzas lo que toque. La versión de un *container* por pieza es la de producción (§6).

#### Pruébalo: mira dentro

> 📁 **Dónde:** en `biblioteca/`, con el contenedor abierto. Los comandos del primer bloque, en la terminal de VS Code (dentro); el segundo, en una terminal del Mac.

```bash
uname -a && head -2 /etc/os-release          # Linux Debian, no macOS
which python && ls /workspace                # el Python de Linux y tu carpeta del Mac
ps aux | grep '[s]ocat' | head -3            # los puentes: uno por puerto
getent hosts db redis                        # la network del proyecto: cada servicio, su nombre y su IP
PGPASSWORD=biblioteca psql -h localhost -U biblioteca -c 'select 1'   # por el puente
PGPASSWORD=biblioteca psql -h db -U biblioteca -c 'select 1'          # directo, por nombre
```

```bash
docker ps --format '{{.Names}}  {{.Ports}}'          # biblioteca-dev-dev-1 con 8000 y 4200; cada servicio con el suyo
docker network inspect biblioteca-dev_default --format '{{range .Containers}}{{.Name}} {{end}}'
```

Lo que tienes que ver: el mismo PostgreSQL por los dos caminos, y en la *network* todos los *containers* del proyecto, `dev` incluido.

<details>
<summary>¿Por qué el <code>.venv</code> de dentro no es el de tu Mac, si la carpeta está montada?</summary>

Porque `compose.yaml` monta un *volume* en `/workspace/backend/.venv`, encima del *bind mount*: dentro se ve el *volume*, con paquetes compilados para Linux. El `.venv` de tu Mac (si existe) sigue en tu disco, sin tocar.
</details>

<details>
<summary>Paras <code>db</code> y lanzas los tests dentro de <code>dev</code>. ¿Qué error esperas?</summary>

Un error de conexión: `socat` acepta en `localhost:5432` pero no puede llegar a `db`, y corta la conexión. Con `docker compose up -d db` (en la terminal del Mac) vuelve a funcionar, sin reiniciar `dev`.
</details>

## 6. Compose de producción

> 🔎 **Cada compose con su `name:`.** Comprobado (octubre de 2026) con `compose.prod.yaml` en la misma carpeta que `compose.yaml`: sin `name:`, los dos toman el nombre del proyecto **de la carpeta** y comparten *volumes*. El PostgreSQL de producción arranca entonces sobre el *volume* `pgdata` de desarrollo, que ya tiene la contraseña `gastos`; como un *volume* con datos ignora `POSTGRES_PASSWORD`, `migrate` falla con `password authentication failed for user "gastos"`. Con `name: gastos-dev` y `name: gastos` cada uno tiene sus *containers* (`gastos-dev-db-1`, `gastos-db-1`) y sus *volumes* (`gastos-dev_pgdata`, `gastos_pgdata`).

Antes, una pieza de YAML que el archivo usa mucho, las anclas:

```yaml
x-base: &base { image: app, restart: always }   # x-…: Compose lo ignora; &base: guarda el trozo
web: { <<: *base, command: gunicorn }           # *base: lo pega; <<: lo fusiona con lo de al lado
# equivale a: web: { image: app, restart: always, command: gunicorn }
```

`<<:` solo fusiona el primer nivel: si un *service* define su propio `depends_on`, sustituye entero al del ancla (por eso `x-tras-migrar` se pega aparte, con `depends_on: *tras-migrar`).

```yaml
# compose.prod.yaml — producción en una sola VM (módulos 64, 68 y 83)
name: gastos # nombre del proyecto: contenedores gastos-web-1…, volúmenes gastos_pgdata… (distinto de gastos-dev)
x-backend: &backend
  image: ghcr.io/${GHCR_OWNER}/gastos-backend:${VERSION:-latest}
  env_file: .env
  restart: unless-stopped
  depends_on:
    db: { condition: service_healthy }
    redis: { condition: service_started }
    rabbitmq: { condition: service_healthy }
  healthcheck:
    disable: true # la imagen trae el de la web (curl :8000); los demás procesos no escuchan en ese puerto
  logging:
    driver: json-file
    options: { max-size: "10m", max-file: "3" }

# Los procesos que usan la BD esperan a las migraciones. Sin esto, en el PRIMER despliegue beat y
# tasks-worker arrancan antes que migrate, fallan con "relation … does not exist" y solo se
# recuperan porque restart: unless-stopped los relanza (comprobado con docker compose up).
x-tras-migrar: &tras-migrar
  migrate: { condition: service_completed_successfully }
  redis: { condition: service_started }
  rabbitmq: { condition: service_healthy }

x-celery-ping: &celery-ping
  test: ["CMD-SHELL", "celery -A config inspect ping -d celery@$$HOSTNAME --timeout 10 || exit 1"]
  interval: 60s
  timeout: 20s
  retries: 3

services:
  migrate:
    <<: *backend
    command: ["python", "manage.py", "migrate", "--noinput"]
    restart: "no"

  web:
    <<: *backend
    depends_on: *tras-migrar
    environment:
      DB_POOL_MAX: "4" # pool de conexiones por proceso (prod.py): ASGI + CONN_MAX_AGE agota PostgreSQL
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://localhost:8000/health/ready/"]
      interval: 30s
      timeout: 5s
      start_period: 20s
    expose: ["8000"]
    deploy:
      resources:
        limits: { memory: 1g }

  worker: # importaciones, presupuestos, informes (cola "default")
    <<: *backend
    depends_on: *tras-migrar
    command: ["celery", "-A", "config", "worker", "-l", "info", "-Q", "default", "-c", "2", "-n", "default@%h"]
    healthcheck:
      <<: *celery-ping
      test: ["CMD-SHELL", "celery -A config inspect ping -d default@$$HOSTNAME --timeout 10 || exit 1"]

  worker-ocr: # tickets: Tesseract + IA (cola "ocr"), uno a uno y reciclado cada 50
    <<: *backend
    depends_on: *tras-migrar
    command: ["celery", "-A", "config", "worker", "-l", "info", "-Q", "ocr", "-c", "1",
              "--max-tasks-per-child", "50", "-n", "ocr@%h"]
    healthcheck:
      <<: *celery-ping
      test: ["CMD-SHELL", "celery -A config inspect ping -d ocr@$$HOSTNAME --timeout 10 || exit 1"]
    deploy:
      resources:
        limits: { memory: 2g }

  beat: # UNO solo: informes del día 1 y limpieza nocturna (módulo 78)
    <<: *backend
    depends_on: *tras-migrar
    command: ["celery", "-A", "config", "beat", "-l", "info",
              "--scheduler", "django_celery_beat.schedulers:DatabaseScheduler"]

  tasks-worker: # django.tasks: los correos (módulo 26)
    <<: *backend
    depends_on: *tras-migrar
    command: ["python", "manage.py", "db_worker", "--queue-name", "*", "--no-reload"]

  db:
    image: postgres:17
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 10s
      retries: 10
    shm_size: 256mb

  redis: # caché, channel layer y resultados de Celery
    image: redis:7-alpine
    restart: unless-stopped
    command: ["redis-server", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "allkeys-lru"]
    volumes: [redisdata:/data]

  rabbitmq: # el broker de Celery
    image: rabbitmq:4.2-alpine
    restart: unless-stopped
    environment:
      RABBITMQ_DEFAULT_USER: ${RABBITMQ_USER}
      RABBITMQ_DEFAULT_PASS: ${RABBITMQ_PASSWORD}
      # El nombre del nodo, fijo. RabbitMQ guarda sus datos en /var/lib/rabbitmq/mnesia/<nodo>, y el nodo se llama
      # por defecto como el hostname del contenedor, que cambia cada vez que Compose lo recrea: con otro nombre, el
      # broker arrancaría vacío (sin las colas ni los mensajes pendientes) aunque el volumen siga ahí
      RABBITMQ_NODENAME: rabbit@localhost
    volumes: [rabbitdata:/var/lib/rabbitmq]
    configs:
      # Sin plugins. La imagen trae activado rabbitmq_prometheus, que sirve sus métricas en el 15692 sin
      # autenticación: cualquier contenedor de la red interna leería los nombres de las colas y las conexiones
      - { source: rabbitmq-plugins, target: /etc/rabbitmq/enabled_plugins }
    healthcheck:
      test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
      interval: 30s
      retries: 5

  proxy: # Caddy + la SPA (infra/proxy.Dockerfile); el único que publica puertos
    image: ghcr.io/${GHCR_OWNER}/gastos-proxy:${VERSION:-latest}
    restart: unless-stopped
    environment:
      DOMINIO: ${DOMINIO}
      ACME_EMAIL: ${ACME_EMAIL}
    ports: ["80:80", "443:443", "443:443/udp"] # 443/udp: HTTP/3
    volumes: [caddydata:/data, caddyconfig:/config]
    depends_on:
      web: { condition: service_healthy }

configs:
  rabbitmq-plugins:
    content: "[]." # la lista de plugins activados de RabbitMQ: vacía

volumes:
  pgdata:
  redisdata:
  rabbitdata:
  caddydata:
  caddyconfig:
```

Puntos importantes:

- **Solo el *proxy* publica *ports*** (80/443). La base de datos, Redis y RabbitMQ **no** están expuestos a Internet.
- ***Migrations*** en un *service* `migrate` que termina antes de arrancar `web` (`service_completed_successfully`). Ejecutarlas al arrancar cada *container* web (con varias *replicas*) provoca *race conditions*.
- **Y no solo la web espera a `migrate`**. 🔎 Comprobado con `docker compose up` sobre una base de datos vacía: si `beat` y `tasks-worker` solo dependen de `db`, arrancan antes que las *migrations* y fallan (`relation "django_celery_beat_crontabschedule" does not exist`). Se "arreglan" solos porque `restart: unless-stopped` los vuelve a lanzar, pero el primer *deployment* llena los *logs* de errores. Con el ancla `*tras-migrar`, todos esperan.
- **Misma *image*** para `web`, `worker`, `worker-ocr`, `beat`, `tasks-worker` y `migrate`: el mismo código en todos (si actualizas uno y no otro, las *tasks* se ejecutan con código viejo).
- **Un solo `beat`** (módulo 26).
- **Dos *healthchecks***: la *image* trae uno contra `/health/live/` (¿el proceso responde?), que vale para un `docker run` suelto. En Compose, `&backend` lo desactiva (los *workers* no escuchan en el 8000) y `web` pone el suyo contra `/health/ready/` (¿responden además PostgreSQL y Redis?, módulo 30): es el que espera el *proxy* para arrancar.
- **Dos sistemas de *tasks*, dos tipos de *worker***: las *tasks* de Celery se consumen de RabbitMQ (`worker`, `worker-ocr`); las de `django.tasks` se guardan en PostgreSQL y las ejecuta `manage.py db_worker` (`tasks-worker`). Sin este último, los emails encolados con `.enqueue()` se quedarían en la tabla sin enviarse.
- `restart: unless-stopped`: si el proceso muere, Docker lo levanta. 🔎 Pero **no** si lo paras tú: `docker kill` y `docker stop` cuentan como parada manual, y el *container* se queda en `Exited (137)` hasta que lo arranques. Para simular una caída de verdad, mata el proceso: `kill -9 $(docker inspect -f '{{.State.Pid}}' gastos-web-1)`; ahí sí vuelve (`RestartCount` = 1) y en unos segundos está `healthy`.
- ***Log rotation***: el *driver* `json-file` sin límites llena el disco de una VM pequeña en semanas.
- *Memory limits* (`deploy.resources.limits`): en una máquina de 4 GB, que el OCR no deje sin memoria a PostgreSQL.
- Las variables `${...}` se leen de un archivo `.env` junto al `compose.prod.yaml` (o del entorno).
- **RabbitMQ, con el nombre de nodo fijo y sin *plugins***. RabbitMQ guarda sus datos en un directorio con el nombre del nodo, y ese nombre sale por defecto del *hostname* del *container*, que cambia cada vez que Compose lo recrea (`docker compose up` con una *image* o una configuración nueva): con otro nombre, el *broker* arranca vacío aunque el *volume* `rabbitdata` siga ahí, y las *tasks* pendientes se pierden. 🔎 Comprobado (noviembre de 2026) con `rabbitmq:4.2-alpine`: una *queue* duradera desaparece al recrear el *container*, y con `RABBITMQ_NODENAME: rabbit@localhost` sigue. La misma *image* trae activado `rabbitmq_prometheus`, que sirve métricas en el puerto 15692 **sin autenticación**: no está publicado, pero cualquier *container* de la red interna leería los nombres de las *queues* y las conexiones. El `config` `rabbitmq-plugins` (con su contenido dentro del propio `compose.prod.yaml`) deja vacía la lista de *plugins*.
- **S3 es externo** (el de AWS, módulo 68): por eso en producción no hay RustFS ni un *volume* `media`.
- **Un solo Redis con `allkeys-lru`** para la *cache*, la *channel layer* de Channels y los resultados de Celery: si se llena, Redis expulsa **cualquier** clave, también el resultado de un *chord* a medias o un grupo de WebSockets, no solo la *cache*. Con 256 MB y el tráfico de una app personal no llega a pasar, y una instancia menos es memoria para PostgreSQL. Cuando el tráfico crece, se separan: la *cache* en su Redis con `allkeys-lru`, lo demás en otro con `noeviction` (no `volatile-lru`: solo expulsa claves con caducidad, y los resultados de Celery la tienen, `result_expires`, un día por defecto).

```bash
# en el servidor
docker compose -f compose.prod.yaml pull
docker compose -f compose.prod.yaml up -d
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs -f web worker
docker compose -f compose.prod.yaml exec web python manage.py createsuperuser
```

## 7. `.env` de producción

```bash
# .env.example — cópialo a /opt/gastos/.env en el servidor (chmod 600) y rellénalo. NUNCA en git con valores.
# python -c "import secrets; print(secrets.token_urlsafe(50))"  → para cada clave y contraseña

# ── Despliegue ──
VERSION=latest
GHCR_OWNER=tu-usuario
DOMINIO=gastos.example.com
ACME_EMAIL=tu@email.com

# ── Django ──
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=
# Al rotar la clave: la anterior aquí (separadas por comas) unos días; luego, vacío (runbook)
DJANGO_SECRET_KEY_FALLBACKS=
JWT_SIGNING_KEY=
DJANGO_ALLOWED_HOSTS=gastos.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://gastos.example.com
FRONTEND_URL=https://gastos.example.com
SECURE_HSTS_SECONDS=3600
LOG_FORMAT=json

# ── PostgreSQL ──
POSTGRES_DB=gastos
POSTGRES_USER=gastos
POSTGRES_PASSWORD=
DATABASE_URL=postgres://gastos:LA_MISMA_CONTRASEÑA@db:5432/gastos

# ── Redis y RabbitMQ ──
REDIS_URL=redis://redis:6379/1
REDIS_CHANNELS_URL=redis://redis:6379/2
CELERY_RESULT_BACKEND=redis://redis:6379/0
RABBITMQ_USER=gastos
RABBITMQ_PASSWORD=
CELERY_BROKER_URL=amqp://gastos:LA_MISMA_CONTRASEÑA@rabbitmq:5672//

# ── Archivos: S3 de AWS (módulo 68). Sin claves: la EC2 lleva un rol de IAM que puede leer y escribir el bucket ──
S3_BUCKET=gastos-archivos-ID_DE_CUENTA
S3_REGION=eu-west-1
# el origen de las URLs firmadas (ábrete una foto de un ticket y mira su host): img-src de la CSP
S3_PUBLIC_ORIGIN=https://*.s3.eu-west-1.amazonaws.com
# Solo para un S3 compatible de fuera de AWS (Cloudflare R2, MinIO): su endpoint y sus claves
S3_ENDPOINT_URL=
S3_ACCESS_KEY=
S3_SECRET_KEY=
# Las copias de PostgreSQL (infra/backup.sh): otro bucket, en el que el rol solo puede escribir
S3_BACKUP_BUCKET=gastos-copias-ID_DE_CUENTA
# El check de Healthchecks.io que avisa si un día no llega la copia (módulo 68); vacío, no avisa
HEALTHCHECK_BACKUP_UUID=

# ── Correo (Brevo, Resend, SES…: módulo 68) ──
DEFAULT_FROM_EMAIL='"Gastos" <no-responder@gastos.example.com>'
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=

# ── IA (Gemini por defecto, módulo 74) ──
IA_API_KEY=
IA_MODELO=gemini-3.8-flash

# ── Observabilidad (módulo 30) ──
SENTRY_DSN=
```

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"      # genera DJANGO_SECRET_KEY, JWT_SIGNING_KEY…
chmod 600 .env                                                    # solo el usuario que despliega puede leerlo
```

## 8. Buenas prácticas y depuración

- ***Images* pequeñas**: `-slim`/`-alpine`, *multi-stage*, `--no-install-recommends`, borrar listas de `apt`. Una *image* de Django con WeasyPrint y Tesseract rondará los 400-600 MB; sin ellos, ~150 MB.
- ***Immutable tags***: despliega `gastos-backend:1.4.2` o `:sha-abc123`, no solo `:latest`, para poder volver atrás (*rollback*, módulo 66).
- ***Vulnerability scanning***: `docker scout cves imagen` o Trivy en la CI.
- *Debugging*: `docker compose exec web bash`, `docker compose exec web python manage.py shell`, `docker compose logs --since 10m web`, `docker stats` (memoria y CPU por *container*).
- `docker system df` y `docker system prune` para recuperar disco (con cuidado: `-a --volumes` borra también *images* y *volumes* no usados).

---

## ❌ Errores típicos

- Secretos en la *image* (`COPY .env`, `ENV DJANGO_SECRET_KEY`).
- Copiar todo el código antes de instalar dependencias (cada cambio reinstala todo).
- Ejecutar como *root*.
- Publicar los *ports* de PostgreSQL/Redis/RabbitMQ en producción.
- `localhost` en vez del nombre del *service* (`db`, `redis`) dentro de la *network* de Compose.
- *Migrations* en el arranque de cada *replica*.
- *Logs* sin *rotation*.
- `docker compose down -v` en producción (borra la base de datos).
- Actualizar `web` sin actualizar `worker` y `beat`.

---

## 🏋️ Ejercicio

> 📌 **Sobre qué proyecto.** Los ejercicios de la Parte 4 se hacen sobre **Gastos**, que todavía no existe: ahora lee los enunciados y las soluciones para ver el resultado, y vuelve a hacerlos en el módulo 83, cuando tengas el proyecto. Con la biblioteca puedes hacer ya los puntos 1, 3 y 5 (su `backend/`, sin `worker-ocr`).

1. Escribe el `Dockerfile` del *backend* con `uv` y *multi-stage*; construye la *image* y comprueba su tamaño (`docker images`) y que corre como usuario `app` (`docker run --rm imagen whoami`).
2. Escribe `infra/proxy.Dockerfile`: un *stage* de Node que compile Angular y un *stage* final de Caddy que copie `dist/gastos/browser` (§4).
3. Levanta la infraestructura de desarrollo con `compose.yaml` y comprueba con `docker compose ps` que están en marcha y que `db` llega a `healthy` (el único con *healthcheck* en desarrollo).
4. Escribe `compose.prod.yaml` con `migrate`, `web`, `worker`, `worker-ocr`, `beat`, `tasks-worker`, `db`, `redis`, `rabbitmq` y `proxy`, y valida la sintaxis con `docker compose -f compose.prod.yaml config`.
5. Provoca la caída del proceso de `web` y comprueba que el *container* se reinicia solo. Prueba primero con `docker kill` y fíjate en qué pasa.
6. Construye la *image* para `linux/arm64` con `buildx` (una máquina Graviton de AWS, o tu Mac con Apple Silicon).
<details>
<summary>Solución</summary>

La solución son los archivos del proyecto final (`code_base/2.proyecto-final-gastos/`). Aquí están y, debajo, lo que pasó al construirlos y levantarlos.

**1. *Image* del *backend*:**

```dockerfile
# syntax=docker/dockerfile:1
# backend/Dockerfile — una imagen para web, workers, beat, tasks-worker y migrate (módulos 64 y 83)

############ Etapa 1: dependencias ############
FROM python:3.13-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

############ Etapa 2: imagen final ############
FROM python:3.13-slim AS runtime

# libpq (psycopg), pango/harfbuzz (WeasyPrint, módulo 78), Tesseract en español (OCR, módulo 74)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 fonts-dejavu-core \
        tesseract-ocr tesseract-ocr-spa curl \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    XDG_CACHE_HOME=/tmp/.cache \
    DJANGO_SETTINGS_MODULE=config.settings.prod

# Por capas, de lo que menos cambia a lo que más: primero las dependencias, al final el código. Una versión nueva
# solo construye y sube la capa del código (unos MB): la de las dependencias (cientos) ya está en el registro y en la
# VM. (El proyecto no es un paquete, no hay [build-system]: no hace falta un segundo uv sync con el código.)
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app . /app

# Estáticos en el build (los de DRF y drf-spectacular; los sirve WhiteNoise). Sin traducciones que compilar:
# si añades locale/, añade aquí compilemessages (y gettext arriba).
RUN DJANGO_SETTINGS_MODULE=config.settings.build python manage.py collectstatic --noinput

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:8000/health/live/ || exit 1

# ASGI: API, WebSockets (Channels) y descargas en el mismo servidor. --no-control-socket: el socket de gunicornc
# (gunicorn 25.1+) iría a ~/.gunicorn, dentro de /app, donde el usuario app no escribe; y los procesos ya los gestiona
# Docker (reinicios, réplicas, límite de memoria): cambiar los workers en caliente no está previsto
CMD ["gunicorn", "config.asgi:application", \
     "--worker-class", "uvicorn_worker.UvicornWorker", \
     "--bind", "0.0.0.0:8000", "--workers", "3", \
     "--max-requests", "1000", "--max-requests-jitter", "100", \
     "--graceful-timeout", "30", "--access-logfile", "-", \
     "--no-control-socket"]
```

```gitignore
# backend/.dockerignore
.venv
**/__pycache__/
**/*.pyc
.env
.env.*
media/
media-e2e/
staticfiles/
.pytest_cache/
.ruff_cache/
.coverage
htmlcov/
.git
```

```python
# backend/config/settings/build.py
"""SOLO para los comandos del build de la imagen (collectstatic): sin BD ni secretos reales (módulo 64)."""

import os

for variable in ("DJANGO_SECRET_KEY", "JWT_SIGNING_KEY", "IA_API_KEY", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY",
                 "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):  # fmt: skip
    os.environ.setdefault(variable, "solo-para-el-build")
for variable in ("DJANGO_CSRF_TRUSTED_ORIGINS", "FRONTEND_URL", "S3_ENDPOINT_URL"):
    os.environ.setdefault(variable, "https://build.invalid")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "build.invalid")
os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/build.db")

from .prod import *  # noqa: E402,F401,F403
```

```text
$ docker build -t gastos-backend .
…  27 static files copied to '/app/staticfiles', 101 post-processed.   ← collectstatic en el build, sin BD ni secretos
$ docker run --rm gastos-backend whoami
app
$ docker run --rm gastos-backend sh -c 'tesseract --list-langs; which uv || echo "sin uv"'
eng  osd  spa
sin uv                                                     ← la etapa final no lleva uv ni cachés
$ docker build --check backend/
Check complete, no warnings found.
```

**2. *Image* del *frontend***: en el proyecto, la SPA va **dentro** de la *image* del *proxy* (Caddy):

```dockerfile
# syntax=docker/dockerfile:1
# infra/proxy.Dockerfile — Caddy con la SPA dentro (contexto: la raíz del proyecto)
# --platform=$BUILDPLATFORM: Angular se compila en la arquitectura del runner. Lo que sale son archivos estáticos,
# iguales para cualquier plataforma: si un día se publica también arm64, no se compila otra vez bajo QEMU
FROM --platform=$BUILDPLATFORM node:24-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ .
RUN npx ng build --configuration production
# La CSP de la cabecera, con los hashes que autoCsp ha calculado para ESTE index.html (módulo 83)
COPY infra/csp.mjs /tmp/csp.mjs
RUN node /tmp/csp.mjs dist/gastos/browser/index.html > /tmp/csp.caddy

FROM caddy:2.10-alpine
COPY infra/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /tmp/csp.caddy /etc/caddy/csp.caddy
COPY --from=frontend /app/dist/gastos/browser /srv/frontend
```

```gitignore
# Contexto = raíz del proyecto: solo hace falta frontend/ (sin dependencias ni builds locales) e infra/
backend
**/node_modules
**/.angular
**/dist
frontend/test-results
frontend/playwright-report
.git
.github
```

Las tres líneas de la CSP (`csp.mjs` y `csp.caddy`) son del módulo 83: el `Caddyfile` hace `import /etc/caddy/csp.caddy`, y sin ellas Caddy no arrancaría.

El nombre importa: `proxy.Dockerfile.dockerignore`, junto al `Dockerfile`, es el `.dockerignore` de **ese** *build* (el *build context* es la raíz del proyecto y sin él se enviarían `node_modules`, `.venv`…).

**3 y 4. Compose.** El de desarrollo es el del §5 (`docker compose config` lo valida, y `docker compose ps` enseña los *services* en marcha, `db` con su `(healthy)`). El de producción es el del §6; el módulo 83 le añade `stop_grace_period` en los *workers* y `SECURE_HSTS_SECONDS` en el *proxy*. Validarlo y levantarlo:

```bash
cp .env.example .env && chmod 600 .env      # y rellenarlo
docker compose -f compose.prod.yaml config --quiet && echo OK
docker compose -f compose.prod.yaml up -d
```

> 🔎 **Comprobado** levantando `compose.prod.yaml` completo en local. Para las piezas externas se añadió un `compose.local.yaml` con S3 (moto), SMTP e IA falsos. Con la base de datos **vacía**:
>
> ```
> SERVICE        STATUS
> beat           Up 12 minutes
> db             Up 12 minutes (healthy)
> ia             Up 12 minutes
> migrate        Exited (0) 2 minutes ago
> proxy          Up 6 minutes
> rabbitmq       Up 12 minutes (healthy)
> redis          Up 12 minutes
> s3             Up 12 minutes
> smtp           Up 12 minutes
> tasks-worker   Up 12 minutes
> web            Up 2 minutes (healthy)
> worker         Up 12 minutes (healthy)
> worker-ocr     Up 12 minutes (healthy)
> ```
>
> Ningún *container* reiniciado y ningún error en los *logs*: gracias al ancla `*tras-migrar`, `beat` y `tasks-worker` esperan a `migrate` y no llegan a ver una base de datos sin tablas (si solo esperase `web`, fallarían una vez con `relation … does not exist`). Después, `manage.py seed --forzar` dentro de `web` (sin `DEBUG`, el *seed* hay que pedirlo a sabiendas: módulo 72) y una prueba con Playwright contra `https://localhost` (el certificado local de Caddy):
>
> ```
> URL https://localhost/hogares/1/dashboard
> ticket Listo en 55 ms (sin recargar)
> src foto: http://s3:9000/gastos/tickets/1/ec2c8fbffc4a4b089abf5b9c1b7cd1b7.png?AWSAccessKeyId=moto&Signature=…&Expires=1792510174
> service worker: sin SW
> WS abiertos: 1 | wss://localhost/ws/notificaciones/?ticket=c5J3BwdK1ohbXpl9BD1bRh6ESc9vYJdiEc5toQN8x8E | ← {"tipo": "conectado", "no_leidas": 2} | ← {"tipo": "pong"}
> ```
>
> Es decir: login y *dashboard*, un ticket subido que pasa por el `worker-ocr` (Tesseract dentro del *container*) y la IA, y llega "Listo" **sin recargar** por WebSocket (Caddy → Channels). También responde el *backoffice* de soporte. El *service worker* no se registra con un certificado autofirmado (*self-signed*): es lo esperado en local.

**5. Reinicio automático (*restart policy*):**

```text
$ docker kill gastos-web-1
$ docker compose -f compose.prod.yaml ps -a web
Exited (137)                                   ← parada MANUAL: unless-stopped no la deshace
$ docker compose -f compose.prod.yaml start web
$ kill -9 $(docker inspect -f '{{.State.Pid}}' gastos-web-1)   ← una caída de verdad
$ docker compose -f compose.prod.yaml ps web
Up 3 seconds (health: starting)   RestartCount=1
Up 7 seconds (healthy)            curl https://localhost/health/ready/ → 200
```

**6. ARM.** `docker buildx build --platform linux/arm64,linux/amd64 …` necesita emulación QEMU en la máquina que construye (Docker Desktop la trae; en Linux, `docker run --privileged --rm tonistiigi/binfmt --install arm64`). Lo que suele romper un *build* ARM son los paquetes **sin *wheel*** para `aarch64`. Se comprueba sin construir nada:

```bash
uv export --locked --no-dev --no-hashes --no-emit-project > /tmp/req.txt
uv pip install --target /tmp/arm --python-platform aarch64-manylinux_2_28 --python-version 3.13 \
  --only-binary :all: -r /tmp/req.txt
```

> 🔎 Comprobado: los 220 paquetes de producción del proyecto tienen *wheel* para ARM (`psycopg_binary`, `uvloop` y los demás se instalan como `ELF … ARM aarch64`). Con *wheels* para todo, la *image* ARM no necesita compiladores en el *stage* `builder`.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué ventajas tiene un *multi-stage build*?
2. ¿Por qué copiar primero los archivos de dependencias y luego el código?
3. ¿Por qué web, *worker* y *beat* son *containers* distintos de la misma *image*?
4. ¿Dónde y cuándo ejecutarías las *migrations* en producción?
5. ¿Cómo pasas los secretos (*secrets*) a un *container* sin meterlos en la *image*?
6. ¿Qué *services* publicarías al exterior y cuáles no?
