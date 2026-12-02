# 71 · Proyecto: *backend* base

> **Objetivo:** arrancar el proyecto **Gastos** con la estructura profesional del curso: dependencias con `uv`, *settings* por entorno, infraestructura de desarrollo en Docker, el usuario por email (módulo 12), *authentication* JWT con cookie (módulo 35), el formato de errores (módulo 38) y la primera pieza de dominio: **hogares compartidos con roles**, con *permissions* por hogar reutilizables por todas las *views* anidadas (*nested*).
>
> **Módulos que se aplican:** 01, 12, 14, 26, 29, 30, 32-38, 64.
>
> 🔎 Todo el código de este módulo (y de los siguientes del proyecto) se ha ejecutado con Django 6.1.2, DRF 3.18.3 y **PostgreSQL**, con los tests incluidos pasando y `ruff` sin avisos.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el código completo de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Empiezas un proyecto Django "rápido": `startproject`, un `settings.py`, `DEBUG = True`, la `SECRET_KEY` escrita en el archivo, y cada *view* comprueba a su manera si el usuario puede hacer algo. Funciona hasta que:

1. **Hay que ejecutar los tests**: necesitas otra base de datos, *emails* que no salgan y Celery sin RabbitMQ. Llenas `settings.py` de `if "test" in sys.argv:`.
2. **Hay que desplegar**: `DEBUG = False`, HTTPS, S3… y la `SECRET_KEY` de producción acaba en git.
3. **Cada *view* comprueba los *permissions* a su manera.** En una devuelves 403, en otra 404, en otra se te olvida. Un usuario cambia el `3` de `/hogares/3/` por un `4` y ve un hogar ajeno.
4. **Las reglas de negocio están repartidas** por *views* y *serializers*: "un hogar no puede quedarse sin administrador" se cumple en el `PATCH` pero no en el `DELETE` (el ejercicio 2 de este módulo practica justo esa regla: salir del hogar sin dejarlo sin administrador).

Este módulo construye el esqueleto que evita todo eso **antes** de escribir la primera funcionalidad: *settings* por entorno (§3), piezas comunes en `core` (§4), el usuario y su *authentication* (§5) y la primera pieza de dominio, los hogares con roles y **un *permission* reutilizable por todas las *views* del hogar** (§6).

### La idea en dos imágenes

![Una request atraviesa las capas del backend; cada capa hace una comprobación](img/71-capas.svg)

- **Cada capa, una pregunta.** El *router* resuelve la URL; `JWTAuthentication`, quién eres; `HogarDesdeUrlMixin`, si perteneces al hogar; `RolEnHogar`, si tu rol permite ese método; el *serializer*, si los datos son válidos; el *service*, si la operación tiene sentido de negocio; y las *constraints* de PostgreSQL, la última red.
- ***Service layer***: la lógica vive en `hogares/services.py` (`crear_hogar`, `invitar`, `cambiar_rol`), no en las *views*. Una regla escrita en el *service* la cumplen todas las *views* que lo usan; ninguna puede saltársela.
- **Un solo formato de error.** Todo lo que sale mal, sea un 400 de validación o un `ErrorDeDominio` (409), pasa por el *exception handler* (`core/api/exceptions.py`) y llega a Angular con la misma forma (módulo 38).

![base.py y un archivo de settings por entorno](img/71-settings.svg)

- ***Settings* por entorno**: `base.py` con lo común, y `dev.py`, `test.py`, `prod.py`… que hacen `from .base import *` y cambian solo lo suyo. `DJANGO_SETTINGS_MODULE` elige cuál; los secretos vienen del entorno (`.env` con `django-environ`), nunca del código.

| | 401 *Unauthorized* | 403 *Forbidden* | 404 *Not Found* |
|---|---|---|---|
| Significa | No sé quién eres | Sé quién eres y no puedes | No existe… **para ti** |
| En Gastos | Sin *access token* o caducado | Un `lector` intenta escribir | No eres miembro del hogar |
| Lo que hace Angular | Pide un *refresh* o manda al *login* (módulo 80) | Muestra "no tienes permiso" | Muestra "no encontrado" |

### Pruébalo: el *permission* por hogar en 60 líneas

La pieza central de este módulo, reducida al mínimo y en un solo archivo: un *mixin* que resuelve el hogar de la URL, una clase de *permission* por rol y un *ViewSet* que solo ve filas de ese hogar.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/71-roles/`, fuera de Gastos. Crea ahí `roles.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# roles.py: el permiso por hogar de Gastos (HogarDesdeUrlMixin + RolEnHogar), reducido al mínimo
import django
from django.conf import settings

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "rest_framework", "__main__"],
                   ROOT_URLCONF="__main__", SECRET_KEY="x")
django.setup()
from django.contrib.auth.models import User
from django.db import connection, models
from rest_framework import permissions, routers, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.test import APIClient

class Hogar(models.Model):
    class Meta: app_label = "__main__"

class Membresia(models.Model):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE)
    usuario = models.ForeignKey(User, on_delete=models.CASCADE)
    rol = models.CharField(max_length=10)                      # admin · miembro · lector
    class Meta: app_label = "__main__"

class HogarDesdeUrlMixin:                                      # 1) ¿perteneces al hogar de la URL?
    @property
    def membresia(self):
        m = Membresia.objects.filter(hogar_id=self.kwargs["hogar_pk"], usuario=self.request.user).first()
        if m is None:
            raise NotFound()                                    # 404: ni confirma que el hogar existe
        return m

class RolEnHogar(permissions.BasePermission):                   # 2) ¿tu rol permite este método?
    def has_permission(self, request, view):
        nivel = {"lector": 0, "miembro": 1, "admin": 2}
        requerido = "lector" if request.method in permissions.SAFE_METHODS else "miembro"
        return nivel[view.membresia.rol] >= nivel[requerido]

class MiembrosViewSet(HogarDesdeUrlMixin, viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated, RolEnHogar]
    def list(self, request, hogar_pk):                          # 3) solo filas de ESTE hogar
        return Response([m.usuario.username for m in Membresia.objects.filter(hogar=self.membresia.hogar)])
    def create(self, request, hogar_pk):
        return Response(status=201)

router = routers.SimpleRouter()
router.register(r"hogares/(?P<hogar_pk>\d+)/miembros", MiembrosViewSet, basename="miembros")
urlpatterns = router.urls

with connection.schema_editor() as e:
    for m in (User, Hogar, Membresia): e.create_model(m)
casa, piso = Hogar.objects.create(), Hogar.objects.create()
ana, luis, eva = (User.objects.create(username=n) for n in ("ana", "luis", "eva"))
for hogar, quien, rol in ((casa, ana, "admin"), (casa, luis, "lector"), (piso, eva, "admin")):
    Membresia.objects.create(hogar=hogar, usuario=quien, rol=rol)

c = APIClient()
for quien, metodo in ((ana, "get"), (ana, "post"), (luis, "get"), (luis, "post"), (eva, "get")):
    c.force_authenticate(quien)
    r = getattr(c, metodo)(f"/hogares/{casa.pk}/miembros/")
    print(f"{quien.username:4} {metodo.upper():4} /hogares/{casa.pk}/miembros/ → {r.status_code} {r.content.decode()}")
```

```bash
uv run --with 'django==6.1.*' --with 'djangorestframework==3.18.*' python roles.py
```

```text
ana  GET  /hogares/1/miembros/ → 200 ["ana","luis"]
ana  POST /hogares/1/miembros/ → 201 
luis GET  /hogares/1/miembros/ → 200 ["ana","luis"]
luis POST /hogares/1/miembros/ → 403 {"detail":"You do not have permission to perform this action."}
eva  GET  /hogares/1/miembros/ → 404 {"detail":"Not found."}
```

Lo que tienes que ver:

- **Eva es admin… de otro hogar.** Para el hogar 1 no es nadie: 404, no 403. Un 403 le confirmaría que el hogar 1 existe.
- **Luis es `lector`**: lee (200) pero no escribe (403). La decisión está en **un** sitio (`RolEnHogar`), no repetida en cada método.
- **La *view* no escribe ningún `if`** de *permissions*. Cualquier *ViewSet* nuevo del hogar (cuentas, movimientos, tickets…) hereda el *mixin*, declara `permission_classes` y queda protegido igual. Prueba a quitar `RolEnHogar` de `permission_classes`: Luis podrá hacer el `POST` (201).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `uv` + `uv.lock` | Las mismas versiones en tu Mac, en la CI y en la *image* | "En mi máquina funciona" |
| `override-dependencies` (django-celery-beat) | Instalar la versión buena aunque declare `Django<6.1` | `uv` retrocede en silencio a la 2.1.0 de 2020, que no funciona |
| *Settings* por entorno + `django-environ` | Cada entorno cambia solo lo suyo; secretos fuera del código | `if` por todo `settings.py` y la `SECRET_KEY` en git |
| `AUTH_USER_MODEL` propio desde el principio | Login por email, campos propios (idioma, zona horaria) | Cambiarlo con datos es una de las *migrations* más dolorosas de Django |
| Registro solo con el email; la contraseña se elige desde el enlace (`usuarios/services.py`), que genera la *task* del email: en la cola solo va el id | Quien elige la contraseña es quien controla el buzón | Alguien registra tu email con su contraseña y, cuando confirmas el correo, entra en tu cuenta (*account pre-hijacking*) |
| `ModeloConFechas` (`core/models.py`) | `creado`/`actualizado` en todos los *models* | Cada *model* lo repite (o lo olvida) |
| *Exception handler* + `ErrorDeDominio` | Un formato de error único, con `request_id` | Angular tiene que entender cinco formatos distintos |
| `HogarDesdeUrlMixin` + `RolEnHogar` | Membresía y rol comprobados en un solo sitio | Un IDOR en la primera *view* que lo olvide |
| *Service layer* (`services.py`) | Reglas de negocio y *transactions* fuera de las *views* | El "último administrador" se cumple en un *endpoint* y en otro no |
| Signal propia `hogar_creado` | `finanzas` crea las categorías sin que `hogares` la conozca | *Coupling*: `hogares` importa `finanzas` y viceversa |
| `transaction.on_commit` al encolar | El email sale solo si la invitación se guardó | Un email de una invitación que hizo *rollback* |

### Dónde encaja en Gastos

- **Antes**: el módulo 70 decidió la arquitectura y que todo cuelga del hogar. Las piezas vienen de los módulos 12 (usuario), 35 (JWT con *cookie*), 36 (*permissions*), 38 (errores) y 64 (`compose.yaml`).
- **Aquí**: `config/settings/` (base, dev, test), `core/` (`models.py`, `exceptions.py`, `api/exceptions.py`, `api/paginacion.py`, `logging.py`, `views.py`), `usuarios/` y `hogares/` (`models.py`, `services.py`, `permissions.py`, `api/`).
- **Después**: el módulo 72 crea `finanzas` y escucha `hogar_creado` para las categorías por defecto; el 73 construye toda la API del dominio sobre `HogarDesdeUrlMixin` y `RolEnHogar`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un miembro de otro hogar pide <code>GET /hogares/3/miembros/</code>. ¿403 o 404? ¿Por qué?</summary>

404. Para él, el hogar 3 "no existe": un 403 le confirmaría que existe y que no tiene acceso. Lo lanza `HogarDesdeUrlMixin` con `NotFound()` cuando no encuentra la membresía (módulo 36).
</details>

<details>
<summary>2. ¿Dónde pondrías la regla "un hogar no puede quedarse sin administrador": en la <i>view</i>, en el <i>serializer</i> o en el <i>service</i>?</summary>

En el *service* (`cambiar_rol` y `quitar_miembro`), con `select_for_update` dentro de una *transaction*. Así la cumplen todas las *views* que cambian membresías, y dos admins degradándose a la vez no dejan el hogar vacío (*race condition*).
</details>

<details>
<summary>3. ¿Por qué <code>test.py</code> usa <code>MD5PasswordHasher</code> y <code>CELERY_TASK_ALWAYS_EAGER = True</code>?</summary>

Velocidad y aislamiento: MD5 hace que crear usuarios en los tests sea instantáneo (el *hasher* real es lento a propósito), y con *eager* las *tasks* de Celery se ejecutan en el mismo proceso, sin RabbitMQ. Ninguno de los dos se usaría jamás en producción.
</details>

<details>
<summary>4. ¿Por qué <code>crear_hogar</code> emite una signal propia en lugar de llamar a <code>finanzas.crear_categorias_por_defecto()</code>?</summary>

Para que `hogares` no dependa de `finanzas` (*decoupling*): `hogares` anuncia "se ha creado un hogar" y quien le interese reacciona. `finanzas`, que sí conoce a `hogares`, se suscribe en el módulo 72.
</details>

> **Ahora sí, el detalle.** Crear el proyecto con `uv` (§1), la infraestructura de desarrollo (§2), los *settings* completos (§3), `core` (§4), `usuarios` y su *authentication* (§5), los hogares con *models*, *services*, *permissions* y API (§6), y los tests (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Crear el proyecto

### La carpeta y el contenedor de desarrollo

Gastos se trabaja como la biblioteca: en un contenedor de desarrollo, con los servicios en Docker. Primero, en el Mac, la carpeta del proyecto con sus dos archivos de Compose:

- **`proyecto/compose.yaml`**: el `compose.yaml` del módulo 64 tal cual (PostgreSQL, Redis, RabbitMQ, S3 con RustFS y Mailpit, con `name: gastos-dev` y la base de datos `gastos`).
- **`proyecto/.devcontainer/`**: los tres archivos del contenedor de desarrollo. El `Dockerfile` es **el mismo del módulo 00** (cópialo de `biblioteca/.devcontainer/`); `compose.yaml` y `devcontainer.json` cambian lo propio de Gastos:

<details>
<summary><code>.devcontainer/compose.yaml</code></summary>

```yaml
# .devcontainer/compose.yaml — se suma a ../compose.yaml y añade `dev`, el contenedor donde trabajas. Los servicios de
# compose.yaml no se tocan: siguen igual, con sus puertos en tu Mac, y los `docker compose …` de los docs (desde la
# raíz, en la terminal del Mac) actúan sobre ellos como siempre. Dentro de `dev`, localhost:5432, :6379… llegan a
# db, redis… (los reenvía socat): la misma configuración de Django y de Angular que en los docs y en .env.example
services:
  dev:
    build:
      context: .devcontainer # las rutas, desde la carpeta del primer archivo (la raíz del repo), no desde esta
      dockerfile: Dockerfile
    ports:
      - "8000:8000" # Django (uvicorn)
      - "4200:4200" # Angular (ng serve)
    environment:
      # puerto en localhost → servicio:puerto
      REENVIOS: >-
        5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
        1025:mailpit:1025 8025:mailpit:8025
    command: ["reenviar-puertos"] # los reenvíos y a esperar: uvicorn, ng serve… los lanzas tú en la terminal
    init: true
    volumes:
      - .:/workspace:cached # la raíz del repo (el directorio del proyecto de compose)
      - venv-backend:/workspace/backend/.venv # encima del .venv de tu Mac: cada uno el suyo
      - node_modules:/workspace/frontend/node_modules
      - uvcache:/home/dev/.cache/uv
      - ${HOME}/cursos/labs:/home/dev/cursos/labs # los labs de los módulos: ~/cursos/labs, dentro y fuera
      - claude:/home/dev/.claude # la sesión de Claude Code dentro del contenedor (no se pierde al reconstruirlo)
    depends_on:
      db: { condition: service_healthy }

volumes:
  venv-backend:
  node_modules:
  uvcache:
  claude:
```
</details>

<details>
<summary><code>.devcontainer/devcontainer.json</code></summary>

```jsonc
// .devcontainer/devcontainer.json — VS Code: «Dev Containers: Reopen in Container» y trabajas dentro de `dev`
{
  "name": "Gastos",
  "dockerComposeFile": ["../compose.yaml", "compose.yaml"],
  "service": "dev",
  "runServices": ["db", "redis", "rabbitmq", "s3", "mailpit", "dev"],
  "workspaceFolder": "/workspace",
  "shutdownAction": "stopCompose",
  "remoteUser": "dev",
  "remoteEnv": { "NG_CLI_ANALYTICS": "false" }, // sin la pregunta de los datos de uso de ng (reescribiría angular.json)
  // la primera vez (y cada vez que reconstruyes): las dependencias de backend y frontend, las que ya existan (al
  // empezar el proyecto, ninguna: `uv init` y `ng new` se lanzan dentro). Los volúmenes nacen de root: primero, que
  // sean de dev
  "postCreateCommand": "sudo chown dev:dev backend/.venv frontend/node_modules /home/dev/.cache/uv /home/dev/.claude && if [ -f backend/uv.lock ]; then (cd backend && uv sync); fi && if [ -f frontend/package-lock.json ]; then (cd frontend && npm ci); fi",
  "customizations": {
    "vscode": {
      "extensions": [
        "anthropic.claude-code",
        "ms-python.python",
        "charliermarsh.ruff",
        "angular.ng-template",
        "dbaeumer.vscode-eslint",
        "esbenp.prettier-vscode",
        "batisteo.vscode-django",
        "KevinRose.vsc-python-indent",
        "mikestead.dotenv",
        "EditorConfig.EditorConfig",
        "yzhang.markdown-all-in-one",
        "mtxr.sqltools",
        "mtxr.sqltools-driver-pg",
        "redhat.vscode-yaml",
        "github.vscode-github-actions",
        "hashicorp.terraform",
        "zxh404.vscode-proto3",
        "tamasfe.even-better-toml"
      ],
      "settings": {
        "python.defaultInterpreterPath": "${workspaceFolder}/backend/.venv/bin/python",
        "python.testing.pytestEnabled": true,
        "python.testing.cwd": "${workspaceFolder}/backend",
        "editor.linkedEditing": true,
        "files.associations": { "backend/**/templates/**/*.html": "django-html" }
      }
    }
  }
}
```
</details>

Qué hace cada línea (el desglose largo está en el módulo 00, «Los tres archivos, línea a línea», y en el 64, «Anatomía del contenedor de desarrollo»):

| Línea | Qué hace |
|---|---|
| `build: context: .devcontainer` | Construye `dev` con el `Dockerfile` de al lado. Las rutas se cuentan desde la carpeta del primer archivo de Compose (`proyecto/`), de ahí el `.devcontainer` |
| `ports: 8000, 4200` | Django y Angular, publicados en tu Mac (arráncalos con `0.0.0.0`, como en el 00) |
| `REENVIOS` | Dentro de `dev`, `localhost:5432`, `:6379`… llegan a `db`, `redis`… (con `socat`): el mismo `.env` que fuera del contenedor |
| `command: ["reenviar-puertos"]` e `init: true` | Lanza los reenvíos y se queda esperando; uvicorn y `ng serve` los lanzas tú |
| `.:/workspace` | Tu carpeta `proyecto/`, montada: lo que editas en VS Code, el contenedor lo ve al instante |
| `venv-backend`, `node_modules` | *Volumes* encima de `backend/.venv` y `frontend/node_modules`: paquetes de Linux dentro, los de macOS fuera |
| `uvcache`, `claude`, `~/cursos/labs` | La caché de `uv`, tu sesión de Claude Code y la carpeta de los laboratorios, que sobreviven a reconstruir el contenedor |
| `depends_on: db … service_healthy` | `dev` espera a que PostgreSQL acepte conexiones |
| `"name": "Gastos"` | La etiqueta de abajo a la izquierda («Dev Container: Gastos») |
| `"dockerComposeFile": ["../compose.yaml", "compose.yaml"]` | Los dos archivos que se suman, en orden. Es la diferencia con la biblioteca, que tenía `../docker-compose.yml` |
| `"service"`, `"runServices"` | En qué servicio entra VS Code (`dev`) y cuáles arranca (los cinco del `compose.yaml`, y `dev`) |
| `"workspaceFolder"`, `"remoteUser"`, `"shutdownAction"` | Abre `/workspace` como el usuario `dev` y, al cerrar VS Code, para los *containers* |
| `"postCreateCommand"` | Al crear el contenedor: los *volumes* pasan a ser de `dev`, y `uv sync` y `npm ci` si ya existen `backend/uv.lock` y `frontend/package-lock.json` (hoy no: los creas tú) |
| `"remoteEnv"` | Variables para tus terminales de VS Code: `NG_CLI_ANALYTICS=false` evita que `ng` pregunte por los datos de uso y reescriba `angular.json` con otro formato (módulo 40) |
| `"customizations"` | Las extensiones dentro del contenedor, dónde están el Python y los tests, y dos ajustes del editor |

Las extensiones se instalan solas dentro del contenedor la primera vez que lo abres; en el Mac no hacen falta. Para escribir código:

- **Claude Code** (`anthropic.claude-code`): trabaja con el código del contenedor y lanza allí los tests.
- **Python** (`ms-python.python`): el intérprete de `backend/.venv`, el autocompletado (Pylance), los tests desde el editor y el *debugger*.
- **Ruff** (`charliermarsh.ruff`): marca los errores mientras escribes y formatea al guardar, con las mismas reglas que el CI.
- **Python Indent** (`KevinRose.vsc-python-indent`): al pulsar Enter dentro de paréntesis, listas o diccionarios, deja la sangría donde toca.
- **Django** (`batisteo.vscode-django`): resaltado y autocompletado en las plantillas de Django, las de los correos y el PDF. El ajuste `files.associations` limita ese modo a las carpetas `templates/` del *backend*, para que no se aplique a las plantillas de Angular.
- **Angular Language Service** (`angular.ng-template`), **ESLint** (`dbaeumer.vscode-eslint`) y **Prettier** (`esbenp.prettier-vscode`): autocompletado y errores en las plantillas de los componentes, las reglas del *frontend* y su formato.
- **EditorConfig** (`EditorConfig.EditorConfig`): aplica el `.editorconfig` de la raíz (abajo).
- **DotENV** (`mikestead.dotenv`): colorea los `.env` y `.env.example`.
- **Markdown All in One** (`yzhang.markdown-all-in-one`): índice automático, atajos y vista previa para el README y `docs/`.

Para la infraestructura y los datos de los módulos siguientes:

- **SQLTools** con su *driver* de PostgreSQL (`mtxr.sqltools`, `mtxr.sqltools-driver-pg`): consultas a la base de datos desde VS Code. Dentro del contenedor, `localhost:5432` llega a `db` por los reenvíos.
- **YAML** (`redhat.vscode-yaml`) y **GitHub Actions** (`github.vscode-github-actions`): validan y autocompletan los `compose*.yaml` y los *workflows* del CI.
- **Terraform** (`hashicorp.terraform`): la infraestructura de AWS del módulo 86.
- **Protobuf** (`zxh404.vscode-proto3`) y **Even Better TOML** (`tamasfe.even-better-toml`): los `.proto` del maquetador (118) y los `pyproject.toml`.

`"editor.linkedEditing": true` hace que, al cambiar el nombre de una etiqueta HTML de apertura, cambie a la vez la de cierre. Sirve en las plantillas de Angular y de Django, y no necesita extensión: es de VS Code. Cerrar la etiqueta al escribirla también lo hace VS Code solo.

El `.editorconfig` de la raíz fija lo básico para cualquier editor: UTF-8, saltos de línea de Linux, un salto al final del archivo, sin espacios al final de las líneas y la sangría (4 espacios en Python, 2 en lo demás). `frontend/` tiene el suyo, el que crea `ng new`, y manda dentro de esa carpeta:

<details>
<summary><code>.editorconfig</code></summary>

```ini
# .editorconfig — lo mismo en todos los editores (frontend/ tiene el suyo, el que crea `ng new`)
root = true

[*]
charset = utf-8
end_of_line = lf
insert_final_newline = true
trim_trailing_whitespace = true
indent_style = space
indent_size = 2

[*.py]
indent_size = 4

[*.md]
trim_trailing_whitespace = false
```
</details>

Ábrelo:

1. En el Mac: `mkdir -p ~/cursos/angular-django/proyecto/.devcontainer`, y guarda ahí los cinco archivos (`compose.yaml` y `.editorconfig` en `proyecto/`; los otros tres en `proyecto/.devcontainer/`).
2. En VS Code, **File → Open Folder** con `proyecto/` y, en la paleta de comandos (⇧⌘P), **Dev Containers: Reopen in Container**. Abajo a la izquierda verás «Dev Container: Gastos».
3. Abre una terminal (**Terminal → New Terminal**): el *prompt* es `dev@…:/workspace$`, y `/workspace` es tu `proyecto/`. Ahí van todos los comandos de la Parte 5; los `docker compose …`, en una terminal del Mac, desde `proyecto/`.

Los módulos que añaden un servicio de desarrollo amplían estos dos archivos con un *diff* (84, 85 y 91) y piden **Dev Containers: Rebuild Container**.

### El *backend*

Dentro del contenedor, en `/workspace`. La carpeta `backend/` ya existe, vacía salvo por el `.venv/` de su *volume* (como en la biblioteca, la crea Docker al montarlo):

```bash
cd backend
uv init --app --python 3.13 --name gastos
cat >> pyproject.toml <<'EOF'

[tool.uv]
# django-celery-beat 2.9 declara Django<6.1 aunque funciona con 6.1 (ver la nota de abajo)
override-dependencies = ["django>=6.1,<6.2"]
EOF
uv add "django>=6.1,<6.2" djangorestframework djangorestframework-simplejwt django-filter drf-spectacular \
       django-environ "psycopg[binary,pool]" channels channels-redis celery "django-celery-beat>=2.9" \
       "django-storages[s3]" whitenoise httpx tenacity pillow pytesseract python-json-logger sentry-sdk \
       django-tasks-db "redis[hiredis]" django-axes "uvicorn[standard]"
uv add --dev pytest pytest-django pytest-cov pytest-mock pytest-xdist factory-boy respx time-machine ruff
uv add --dev daphne   # solo para los tests: channels.testing lo importa (módulo 25)

uv run django-admin startproject config .
mkdir config/settings && mv config/settings.py config/settings/base.py && touch config/settings/__init__.py
for app in core usuarios hogares; do uv run python manage.py startapp $app; done
# cada app lleva su API y sus tests en paquetes; fuera lo que deja startapp y no se usa
# (core/views.py se queda: los health checks)
for app in core usuarios hogares; do mkdir -p $app/api $app/tests && touch $app/api/__init__.py $app/tests/__init__.py && rm $app/tests.py $app/admin.py; done
rm usuarios/views.py hogares/views.py
```

> 🔎 **Comprobado** (octubre de 2026): la última versión de django-celery-beat (2.9.0) declara `Django<6.1`. Sin la sección `[tool.uv]`, `uv add django-celery-beat` **no da ningún error**: retrocede hasta la 2.1.0, de 2020, que no tenía límite superior… y que no funciona con Django 6.1 (el formulario de `CrontabSchedule` del admin falla con `AttributeError: … TimeZoneField has no attribute 'CHOICES'` y `makemigrations --check` propone una *migration* dentro del paquete). Con `override-dependencies` uv ignora ese límite e instala la 2.9.0, que hemos probado con Django 6.1: *migrations*, admin y Beat con `DatabaseScheduler`. Revisa la versión instalada (`uv pip list | grep celery-beat`) y quita el *override* cuando publiquen una versión compatible.

Y en `manage.py`, `config/asgi.py` y `config/wsgi.py`: `DJANGO_SETTINGS_MODULE` por defecto `config.settings.dev`. En `asgi.py`, además, los estáticos de desarrollo: el servidor de desarrollo es uvicorn, el mismo que en producción, y con `DEBUG` el `ASGIStaticFilesHandler` sirve los de las apps (los de la API navegable de DRF) como lo haría `runserver` (módulo 25, §3). El módulo 76 le añade los WebSockets.

```python
# config/asgi.py
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django_asgi_app = get_asgi_application()

from django.conf import settings  # noqa: E402
from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler  # noqa: E402

if settings.DEBUG:
    # Desarrollo: uvicorn sirve los estáticos de las apps (los de la API navegable de DRF) sin collectstatic, como
    # runserver. Antes que WhiteNoise, que bajo ASGI los envía con un iterador síncrono (y Django avisa en cada archivo)
    django_asgi_app = ASGIStaticFilesHandler(django_asgi_app)

application = django_asgi_app
```

```bash
uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000   # el servidor de desarrollo
```

```toml
# pyproject.toml (añadir)
[tool.ruff]
line-length = 120
extend-exclude = ["*/migrations/*"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "DJ"]
ignore = ["E501"]

[tool.ruff.lint.per-file-ignores]
"config/settings/*.py" = ["F403", "F405"]
```

## 2. Infraestructura de desarrollo

Los servicios del `compose.yaml` (§1) ya están en marcha: los arranca el contenedor de desarrollo. Falta un `.env` (no se sube al repositorio):

```bash
# backend/.env
DJANGO_SECRET_KEY=dev-no-usar-en-produccion
JWT_SIGNING_KEY=dev-jwt-clave-larga-de-al-menos-32-bytes-no-usar-en-produccion
DATABASE_URL=postgres://gastos:gastos@localhost:5432/gastos
```

> 🔎 La clave JWT debe tener **al menos 32 bytes**: con una más corta, PyJWT emite `InsecureKeyLengthWarning` en cada token (HS256 requiere claves de 256 bits, RFC 7518). En producción, genera una con `secrets.token_urlsafe(50)`.

```bash
# en backend/, dentro de dev: el bucket "gastos" en el S3 local (o créalo en la consola: http://localhost:9001/rustfs/console/, rustfs / rustfs12345)
uv run python -c "import boto3; boto3.client('s3', endpoint_url='http://localhost:9000', aws_access_key_id='rustfs', aws_secret_access_key='rustfs12345', region_name='us-east-1').create_bucket(Bucket='gastos')"
```

## 3. Ajustes (*settings*)

`base.py` reúne lo visto en todo el curso. Merece la pena leerlo despacio: cada bloque remite a su módulo.

```python
"""Ajustes comunes a todos los entornos."""

from datetime import timedelta
from pathlib import Path

import environ
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent.parent
env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])

DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
]
TERCEROS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "channels",
    "django_celery_beat",
    "django_tasks_db",
    "axes",  # bloqueo por intentos de login (módulo 29)
]
PROPIAS = [
    "core",
    "usuarios",
    "hogares",
]
INSTALLED_APPS = DJANGO_APPS + TERCEROS + PROPIAS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "core.logging.request_id_middleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "axes.middleware.AxesMiddleware",  # el último: cambia la respuesta de un login bloqueado
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

AUTH_USER_MODEL = "usuarios.Usuario"
# El de axes, el primero: cuenta los fallos y rechaza a los bloqueados antes de mirar la contraseña
AUTHENTICATION_BACKENDS = ["axes.backends.AxesStandaloneBackend", "django.contrib.auth.backends.ModelBackend"]
# ── Bloqueo por intentos fallidos de login (módulo 29, django-axes) ──
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)  # se desbloquea solo; antes, con axes_reset_username
# Por email E IP: con solo el email, cualquiera bloquearía desde fuera la cuenta de otro
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True  # entrar bien pone el contador a cero
AXES_USERNAME_CALLABLE = "core.seguridad.usuario_del_intento"
AXES_CLIENT_IP_CALLABLE = "core.seguridad.ip_del_cliente"
AXES_LOCKOUT_CALLABLE = "core.seguridad.respuesta_de_bloqueo"
IP_NUM_PROXIES = env.int("IP_NUM_PROXIES", default=0)  # 1 detrás de Caddy (prod.py)
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es"
LANGUAGES = [("es", _("Español")), ("en", _("Inglés"))]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default='"Gastos" <no-responder@gastos.example>')
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:4200")

# ── Caché, Channels, Celery ──
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://localhost:6379/1"),
        "KEY_PREFIX": "gastos",
    }
}
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        # socket_timeout > 5: con redis-py 8 un WebSocket sin mensajes se cae cada 5 s (ver nota)
        "CONFIG": {
            "hosts": [{"address": env("REDIS_CHANNELS_URL", default="redis://localhost:6379/2"), "socket_timeout": 10}]
        },
    }
}
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="amqp://guest:guest@localhost:5672//")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_SERIALIZER = CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_HIJACK_ROOT_LOGGER = False  # el worker usa nuestro LOGGING (con request_id)
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 270
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {"tickets.tasks.*": {"queue": "ocr"}}

TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend", "QUEUES": ["default", "emails"]}}

# ── DRF ──
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser", "rest_framework.parsers.MultiPartParser"],
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ["v1"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.api.paginacion.PaginacionEstandar",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",
        "registro": "5/hour",
        "recuperar": "3/hour",
        # Lo que se hace con un enlace del correo (completar el registro, la contraseña nueva) y el refresh. El token
        # del enlace no se adivina, pero sin límite cada intento cuesta un hash de contraseña
        "enlace": "10/hour",
        "refresh": "60/min",
        "errores_cliente": "30/min",
        "subidas": "60/hour",
    },
    "EXCEPTION_HANDLER": "core.api.exceptions.manejador_errores",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=10),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "SIGNING_KEY": env("JWT_SIGNING_KEY"),
    "AUTH_HEADER_TYPES": ("Bearer",),
    # el token lleva un hash de la contraseña: al cambiarla, los access ya emitidos dejan de valer
    "CHECK_REVOKE_TOKEN": True,
}
JWT_REFRESH_COOKIE = {
    "key": "refresh",
    "path": "/api/v1/auth/",
    "httponly": True,
    "secure": not DEBUG,
    "samesite": "Strict",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "API Gastos",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "core.logging.RequestIdFilter"}},
    "formatters": {
        "texto": {"format": "{asctime} {levelname} {name} [{request_id}] {message}", "style": "{"},
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
            "fmt": "%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s",
        },
    },
    "handlers": {
        "consola": {
            "class": "logging.StreamHandler",
            "formatter": env("LOG_FORMAT", default="texto"),
            "filters": ["request_id"],
        }
    },
    "root": {"handlers": ["consola"], "level": "INFO"},
    "loggers": {"django.db.backends": {"level": "WARNING"}, "httpx": {"level": "WARNING"}},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
```

> 💡 **La lista negra, para entender cómo se revoca un JWT.** Es lo que trae simplejwt de serie y es una forma válida en producción (programando `manage.py flushexpiredtokens` para que la tabla no crezca sin fin): cerrar sesión o cambiar la contraseña revocan los *refresh* aunque su firma siga valiendo. La forma más profesional es guardar **sesiones** en el servidor: una fila por sesión con el `jti` vigente, que permite ver dónde has entrado, cerrar una sesión concreta ("la del móvil"), detectar un *refresh* robado y reutilizado, y saber con qué factores se entró. Es lo que hace el [módulo 92a, §7](../06-ampliaciones/92a-mfa-conceptos-dominio-aplicacion.md#7-las-sesiones), que sustituye esta lista negra en Gastos.

> ⚠️ **redis-py 8 y `channels_redis` (octubre de 2026).** redis-py 8.0 cambió el `socket_timeout` por defecto de "sin límite" a **5 segundos**, justo lo que espera `channels_redis` en su `BZPOPMIN` bloqueante. En un WebSocket que no recibe mensajes, la lectura del *socket* caduca a la vez que el comando: salta `redis.exceptions.TimeoutError: Timeout reading from…`, el *consumer* muere y el navegador ve la conexión cerrarse cada 5 s (con reconexión automática, como en el módulo 81, solo se nota en los *logs*). La solución es la forma de diccionario de `hosts` con `socket_timeout` mayor que 5 (o fijar `redis<8`). Ver el [*issue* #422 de `channels_redis`](https://github.com/django/channels_redis/issues/422).

> 🔎 **`CELERY_WORKER_HIJACK_ROOT_LOGGER = False`.** Por defecto, el *worker* de Celery quita los *handlers* del *root logger* al arrancar y pone los suyos: sus *logs* no pasarían por el `LOGGING` de arriba (ni JSON ni `request_id`, módulo 30). Comprobado con `LOG_FORMAT=json`: con el ajuste, el *worker* escribe `{"asctime": "…", "levelname": "INFO", "name": "celery.apps.worker", "request_id": "-", "message": "celery@vm ready."}`; sin él, `[2026-10-22 20:48:52,470: INFO/MainProcess] celery@vm ready.`. Lo fija un test de `core/tests/test_request_id.py`.

`config/settings/dev.py`:

```python
from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] += ["rest_framework.renderers.BrowsableAPIRenderer"]
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {"host": "localhost", "port": 1025},
    }
}
STORAGES["default"] = {
    "BACKEND": "storages.backends.s3.S3Storage",
    "OPTIONS": {
        "bucket_name": env("S3_BUCKET", default="gastos"),
        "endpoint_url": env("S3_ENDPOINT_URL", default="http://localhost:9000"),
        "access_key": env("S3_ACCESS_KEY", default="rustfs"),
        "secret_key": env("S3_SECRET_KEY", default="rustfs12345"),
        "region_name": "us-east-1",
        "signature_version": "s3v4",  # firma v4, como en producción (ver módulo 20)
        "querystring_auth": True,
    },
}
```

`config/settings/test.py`:

```python
from .base import *  # noqa: F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend", "QUEUES": ["default", "emails"]}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
```

> 🔎 **Comprobado:** si en `test.py` el `ImmediateBackend` de `django.tasks` no declara las mismas `QUEUES` que producción, **todos** los tests fallan al importar cualquier módulo con `@task(queue_name="emails")` (`InvalidTask: Queue 'emails' is not valid for backend`): las *queues* se validan al definir la *task*.

`prod.py` es el del módulo 67; `build.py` (secretos de mentira, solo para `collectstatic` al construir la *image*) es el del módulo 64. No hacen falta hasta el módulo 83.

`config/celery.py`:

```python
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

`config/__init__.py`:

```python
from .celery import app as celery_app

__all__ = ("celery_app",)
```

## 4. `core`: piezas comunes

- `core/models.py`: la base abstracta (*abstract model*) con fechas.
- `core/exceptions.py`: `ErrorDeDominio` (módulo 38).
- `core/api/exceptions.py`: el *exception handler* con el formato de error único (módulo 38).
- `core/api/paginacion.py`: `PaginacionEstandar` (módulo 37) y `PaginacionCursor`, una *cursor pagination* por ***keyset*** para listados largos: el cursor guarda **todos** los campos del orden (`fecha` e `id`), no solo el primero como `CursorPagination` de DRF (módulo 37 §5). La fecha de un movimiento es un `DateField`: los cientos de filas de una importación comparten día, y con DRF esos empates se paginarían por *offset*. Por qué y cómo, en el módulo 73.
- `core/logging.py`: el `request_id` (módulo 30). Si llega en la *header* `X-Request-ID` (del *proxy* o de Angular), solo se acepta con forma de id (letras, números y guiones, hasta 64); si no, se genera uno nuevo: un `\n` en esa *header* inyectaría líneas falsas en los *logs* (*log injection*). Lo comprueba `core/tests/test_request_id.py`.
- `core/views.py`: *health checks* (módulo 30).
- `core/seguridad.py`: el bloqueo por intentos fallidos con django-axes (módulo 29, §8); aquí el usuario es el `email` y el 429 sale con el formato de error del módulo 38.

Los que no se muestran enteros vienen de la biblioteca tal cual o casi: si dudas, compara con `code_base/2.proyecto-final-gastos/backend/`.

`core/models.py`:

```python
from django.db import models


class ModeloConFechas(models.Model):
    """Base abstracta: fechas de creación y actualización en todos los modelos."""

    creado = models.DateTimeField(auto_now_add=True, db_index=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
```

`core/api/paginacion.py`:

```python
import base64
import json

from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework.exceptions import NotFound
from rest_framework.pagination import CursorPagination, PageNumberPagination
from rest_framework.response import Response
from rest_framework.utils.urls import replace_query_param


class PaginacionEstandar(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"  # ?page_size=50
    max_page_size = 100  # 🔐 sin máximo, ?page_size=1000000

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.page.paginator.count,
                "total_pages": self.page.paginator.num_pages,
                "page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )

    def get_paginated_response_schema(self, schema):  # para que OpenAPI documente la forma (módulo 38)
        base = super().get_paginated_response_schema(schema)
        base["properties"].update(
            {
                "total_pages": {"type": "integer"},
                "page": {"type": "integer"},
                "page_size": {"type": "integer"},
            }
        )
        return base


class PaginacionCursor(CursorPagination):
    """Para listados largos con scroll infinito (movimientos): rendimiento constante y estable.

    Keyset sobre TODOS los campos de `ordering`: el cursor guarda la posición de la última fila
    (`fecha` e `id`) y la página siguiente es `WHERE fecha < f OR (fecha = f AND id < i)`, con el
    índice. CursorPagination de DRF solo guarda el PRIMER campo y resuelve los empates con un
    offset (módulo 37): con la fecha de un movimiento (un `DateField`, sin hora), los 300 de una
    importación son todos del mismo día, y la paginación pasaría a ser por offset, con repetidos si
    entran filas de ese día mientras se pagina. Aquí el `id` desempata, sin offset.
    """

    page_size = 50
    ordering = ("-fecha", "-id")

    def paginate_queryset(self, queryset, request, view=None):
        self.request, self.base_url = request, request.build_absolute_uri()
        self.page_size = self.get_page_size(request)
        self.campos = tuple(self.get_ordering(request, queryset, view))
        posicion, self.hacia_atras = self._leer_cursor(request)
        orden = self.campos if not self.hacia_atras else tuple(_invertir(c) for c in self.campos)
        qs = queryset.order_by(*orden)
        if posicion is not None:
            try:
                qs = qs.filter(_despues_de(self.campos, posicion, self.hacia_atras))
            except (ValidationError, ValueError, TypeError):  # {"p": ["patata", 1]}
                raise NotFound(self.invalid_cursor_message) from None
        filas = list(qs[: self.page_size + 1])
        hay_mas, self.filas = len(filas) > self.page_size, filas[: self.page_size]
        if self.hacia_atras:
            self.filas.reverse()
        # hacia delante, hay siguiente si sobra una fila; hacia atrás, siempre (es la página de la que se viene)
        self.hay_siguiente = hay_mas if not self.hacia_atras else True
        self.hay_anterior = posicion is not None if not self.hacia_atras else hay_mas
        return self.filas

    def get_next_link(self):
        if not (self.hay_siguiente and self.filas):
            return None
        return replace_query_param(self.base_url, self.cursor_query_param, self._cursor(self.filas[-1], False))

    def get_previous_link(self):
        if not (self.hay_anterior and self.filas):
            return None
        return replace_query_param(self.base_url, self.cursor_query_param, self._cursor(self.filas[0], True))

    def _cursor(self, fila, hacia_atras: bool) -> str:
        posicion = [_valor(getattr(fila, c.lstrip("-"))) for c in self.campos]
        return base64.urlsafe_b64encode(json.dumps({"p": posicion, "r": hacia_atras}).encode()).decode()

    def _leer_cursor(self, request):
        cursor = request.query_params.get(self.cursor_query_param)
        if not cursor:
            return None, False
        try:
            datos = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            posicion, hacia_atras = list(datos["p"]), bool(datos["r"])
        except (ValueError, KeyError, TypeError):
            raise NotFound(self.invalid_cursor_message) from None
        if len(posicion) != len(self.campos):
            raise NotFound(self.invalid_cursor_message)
        return posicion, hacia_atras


def _invertir(campo: str) -> str:
    return campo[1:] if campo.startswith("-") else f"-{campo}"


def _valor(v):
    return v.isoformat() if hasattr(v, "isoformat") else v  # fechas como texto ISO; enteros tal cual


def _despues_de(campos: tuple[str, ...], posicion: list, hacia_atras: bool) -> Q:
    """Las filas que van después de `posicion` en el orden de `campos` (o antes, si `hacia_atras`)."""
    condicion, iguales = Q(), Q()
    for campo, valor in zip(campos, posicion, strict=True):
        nombre = campo.lstrip("-")
        descendente = campo.startswith("-") != hacia_atras
        condicion |= iguales & Q(**{f"{nombre}__{'lt' if descendente else 'gt'}": valor})
        iguales &= Q(**{nombre: valor})
    return condicion
```

Un ejemplo con datos. La última fila de la página es un movimiento del 15 de enero con `id` 812, así que el enlace `next` lleva el cursor `{"p": ["2026-01-15", 812], "r": false}` (en *base64*). Con `ordering = ("-fecha", "-id")`, `_despues_de` construye:

```python
Q(fecha__lt="2026-01-15") | (Q(fecha="2026-01-15") & Q(id__lt=812))
```

Es decir, las filas de días anteriores, más las del mismo día con `id` menor. Se piden `page_size + 1` filas: si llega la que sobra, hay página siguiente, y no se cuenta nada con `COUNT(*)`. Hacia atrás (`"r": true`) se invierten el orden y las comparaciones, y las filas se dan la vuelta antes de responder.

`core/views.py`:

```python
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse


def health_live(request):
    """¿El proceso responde? (liveness)"""
    return JsonResponse({"ok": True})


def health_ready(request):
    """¿Puede atender? Comprueba base de datos y caché (readiness)."""
    estado = {}
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        estado["db"] = "ok"
    except Exception:
        estado["db"] = "error"
    try:
        cache.set("health", 1, 5)
        estado["cache"] = "ok" if cache.get("health") == 1 else "error"
    except Exception:
        estado["cache"] = "error"
    ok = all(v == "ok" for v in estado.values())
    return JsonResponse(estado, status=200 if ok else 503)
```

## 5. `usuarios`

| Archivo de Gastos | De dónde se copia | Qué cambia aquí |
|---|---|---|
| `usuarios/managers.py` | Módulo 12 | + `get_by_natural_key` sin distinguir mayúsculas |
| `usuarios/api/auth.py` | Módulo 35, §4 | + el límite del *refresh* (`throttle_scope = "refresh"`) |
| `usuarios/api/views.py` (`Yo`, `CambiarPassword`, `SolicitarRecuperacion`…) | Módulo 35, §7 | Usan `EnlaceNoValido` (formato de error del módulo 38); completar el registro y la contraseña nueva, con el límite `enlace` |

El *model* es el del módulo 12 con dos campos más (idioma y *time zone*, módulo 28):

```python
# usuarios/models.py
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from .managers import UsuarioManager


class Usuario(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField("email", unique=True)
    nombre = models.CharField(max_length=150, blank=True)
    apellidos = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    fecha_alta = models.DateTimeField(default=timezone.now)
    idioma = models.CharField(max_length=10, choices=settings.LANGUAGES, default="es")
    zona_horaria = models.CharField(max_length=50, default="Europe/Madrid")

    objects = UsuarioManager()

    USERNAME_FIELD = "email"  # campo con el que se identifica
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nombre"]  # los pide createsuperuser (además de email y password)

    class Meta:
        verbose_name = "usuario"
        constraints = [
            # Un email, una cuenta, sin importar las mayúsculas: "Ana@x.com" y "ana@x.com" son la misma persona
            models.UniqueConstraint(Lower("email"), name="usuario_email_unico_sin_mayusculas"),
        ]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return f"{self.nombre} {self.apellidos}".strip()

    def get_short_name(self):
        return self.nombre
```

El email **no distingue mayúsculas**, como espera cualquiera al escribirlo: `Ana@Example.com` y `ana@example.com` son la misma cuenta. Lo garantizan dos piezas:

- **La *constraint* `UniqueConstraint(Lower("email"))`**: un *index* único sobre `LOWER(email)` (*functional unique constraint*). La base de datos no admite dos emails que solo se diferencian en las mayúsculas, vengan de donde vengan (registro, `createsuperuser`, un *script*). Entra en la *migration* `0001_initial` al hacer `makemigrations` (§7). El `unique=True` del campo se queda: Django exige que el `USERNAME_FIELD` sea único (`auth.E003`), y una *constraint* sobre una expresión no cuenta.
- **`get_by_natural_key` en el *manager***: es lo que llama `ModelBackend` en el *login*. El de Django busca `email=…` tal cual, y `ANA@Example.com` no entraría en la cuenta `ana@example.com` (el registro la guarda en minúsculas):

```python
# usuarios/managers.py (el del módulo 12, con este método más)
    def get_by_natural_key(self, email):
        # Lo usa el login (ModelBackend): "Ana@Example.com" entra en la cuenta "ana@example.com".
        # Hay como mucho una: la constraint usuario_email_unico_sin_mayusculas lo garantiza.
        return self.get(email__iexact=email)
```

La *authentication* (`usuarios/api/auth.py`, `serializers.py`, `views.py`, `urls.py`, `services.py`) es la del módulo 35:

- ***Access* en memoria y *refresh* en *cookie* `HttpOnly` con rotación atómica** (módulo 35, §4). El `Refresh` comprueba la firma del token, lo bloquea con `select_for_update` en la tabla de emitidos y solo entonces lo valida el *serializer*: dos pestañas a la vez con la misma *cookie* no rotan las dos, un token inventado es un 401 sin llegar a la base de datos, y el `jti` se lee con `.get()`, porque un token puede no traerlo.
- **El *refresh* también tiene límite**: es una puerta pública (sin *authentication*), y sin límite cualquiera podría lanzarle *cookies* inventadas sin freno. Su tasa es la `"refresh": "60/min"` de `DEFAULT_THROTTLE_RATES` (§3), de sobra para una SPA que renueva cada 10 minutos, también con varias pestañas:

  ```python
  # usuarios/api/auth.py (extracto)
  class Refresh(VistaPublicaAuth):
      throttle_scope = "refresh"  # también las puertas públicas tienen límite
      permission_classes = [DesdeLaWeb]
  ```

- **`CHECK_REVOKE_TOKEN` en `SIMPLE_JWT`**: al cambiar la contraseña, también los *access* ya emitidos dejan de valer. Quien la cambia recibe un par nuevo en la respuesta y sigue dentro.
- **Registro solo con el email** (módulo 35, §6): la contraseña se elige desde el enlace del correo. Y recuperación y cambio de contraseña (§7).
- **El *login*, con el bloqueo de django-axes** del módulo 29 §8 tal como lo deja el 35 (la `request` en el `context`, el bloqueo respondido por la *view* y `user_logged_in` al entrar bien). `core/seguridad.py` está adaptado a este proyecto: el usuario es el `email` y el 429 sale con el formato de error.
- **`POST /api/v1/errores-cliente/`** (módulo 51): adonde el `ErrorHandler` de Angular manda lo que nadie ha capturado (módulo 80). `core/api/errores_cliente.py` es el de la biblioteca, y su ruta va en `config/api_urls.py` (abajo).

Lo que cambia respecto al 35: aquí ya existe el formato de error único del módulo 38, así que las *views* de los enlaces lo usan. Un enlace no válido o caducado es un error de dominio (el *frontend* lee `title`, como en cualquier otro error), y los motivos de una contraseña débil van en `errors.password`. `VistaPublicaAuth` es la clase base de `usuarios/api/auth.py` (módulo 35, §4): sin *authentication* ni *permissions*, pero responde 401 y no 403:

```python
# usuarios/exceptions.py
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class EnlaceNoValido(ErrorDeDominio):
    codigo = "enlace_no_valido"
    status = 400
    mensaje = _("Enlace no válido o caducado.")
```

Los enlaces de un solo uso, en `usuarios/enlaces.py` (como en el módulo 35):

```python
# usuarios/enlaces.py
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode


def generar_enlace(usuario, ruta_front: str) -> str:
    """Lo llama la task que manda el email, no quien la encola: el token no sale del proceso que envía el correo
    (los argumentos de una task se guardan en la base de datos)."""
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)
    return f"{settings.FRONTEND_URL}/{ruta_front}?uid={uid}&token={token}"  # una página de Angular


def usuario_desde_enlace(uid: str, token: str):
    Usuario = get_user_model()
    try:
        usuario = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
    except (Usuario.DoesNotExist, ValueError, TypeError, OverflowError):
        return None
    return usuario if default_token_generator.check_token(usuario, token) else None
```

Y el registro, en `usuarios/services.py`. A la *task* le pasa solo el id del usuario: el enlace lo genera la *task* al enviar el email. Los argumentos de una *task* se quedan en la tabla de la cola (`django_tasks_db`) también después de ejecutarse, y un enlace ahí valdría para completar el registro o cambiar la contraseña de otro durante 3 días (módulo 35 §6):

```python
# usuarios/services.py
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from .tasks import enviar_email_completar_registro, enviar_email_cuenta_existente, enviar_email_recuperacion

Usuario = get_user_model()


def registro_pendiente(usuario) -> bool:
    """Cuenta creada por el registro que aún no ha elegido su contraseña."""
    return not usuario.is_active and not usuario.has_usable_password()


def _enviar(tarea, usuario) -> None:
    # Solo el id: el enlace lo genera la task. Sus argumentos se quedan en la tabla de la cola (django_tasks_db),
    # también después de ejecutarse, y quien leyera esa tabla tendría enlaces válidos durante 3 días
    transaction.on_commit(lambda: tarea.enqueue(usuario.pk))  # módulo 26


def solicitar_registro(email: str, **datos) -> None:
    """El registro solo pide el email: la contraseña la elige quien abre el enlace del correo."""
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        usuario = Usuario(email=email, is_active=False, **datos)
        usuario.set_unusable_password()  # nadie puede entrar hasta completar el registro
        try:
            with transaction.atomic():  # savepoint: dos registros del mismo email a la vez, uno choca con la unique
                usuario.save()
        except IntegrityError:  # el otro llegó antes: como si ya estuviera, la misma respuesta (y no un 500)
            usuario = Usuario.objects.get(email__iexact=email)
    if registro_pendiente(usuario):  # nuevo, o registrado antes sin completar: el mismo correo
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:  # ya tiene cuenta: se lo decimos a él, no a quien rellena el formulario
        _enviar(enviar_email_cuenta_existente, usuario)
    # Una cuenta desactivada por soporte no recibe nada.


def completar_registro(usuario, password: str) -> None:
    usuario.set_password(password)  # cambia el hash → el enlace deja de valer
    usuario.is_active = True
    usuario.save(update_fields=["password", "is_active"])  # un solo UPDATE: las dos cosas o ninguna


def solicitar_recuperacion(email: str) -> None:
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        return
    if registro_pendiente(usuario):  # aún no tiene contraseña que recuperar: le falta elegirla
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:
        _enviar(enviar_email_recuperacion, usuario)
```

**Por qué así.** Si el registro pidiera la contraseña y el enlace del email solo activara la cuenta, alguien podría registrar **tu** email con **su** contraseña antes que tú. Te llega "confirma tu cuenta", lo pulsas (es tu email: parece tuyo) y la cuenta queda activa con una contraseña que conoce el atacante, que entra cuando quiere y ve todos los gastos de tus hogares. Es el ***account pre-hijacking*** (o ***pre-account takeover***, módulo 35 §6). Con este diseño, **quien elige la contraseña es quien controla el buzón**: un atacante que registre tu email solo consigue que te llegue un correo. Y como la respuesta es siempre la misma, el registro tampoco sirve para averiguar qué emails tienen cuenta (***user enumeration***): eso se le dice al dueño del email, por correo.

| Quien se registra con un email… | Se crea | Le llega |
|---|---|---|
| Sin cuenta | Un usuario inactivo y sin contraseña (`set_unusable_password()`) | "Completa tu registro", con el enlace a `/completar-registro` |
| Con el registro pendiente | Nada | El mismo "Completa tu registro" |
| Con una cuenta activa | Nada | "Ya tienes una cuenta", con el enlace para elegir otra contraseña (`/nueva-password`) |
| Con una cuenta desactivada por soporte (inactiva y **con** contraseña, módulo 79) | Nada | Ningún correo: ni el registro ni la recuperación la reactivan |

Las *views*:

```python
# usuarios/api/views.py — el registro y su enlace
def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django; todos los motivos, en el campo password (400, nunca 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError({"password": list(error.messages)}) from error


def datos(serializer_class, request) -> dict:
    """El body, siempre por un serializer: tipos y longitudes comprobados (un 400), nunca request.data.get."""
    s = serializer_class(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


class Registro(generics.GenericAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registro"

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        solicitar_registro(**s.validated_data)
        # 🔐 misma respuesta para un email nuevo, pendiente o con cuenta: no revela cuáles existen
        return Response({"detail": "Revisa tu email: te hemos enviado un enlace para continuar."}, status=202)


class CompletarRegistro(VistaPublicaAuth):  # base del módulo 35, §4
    throttle_scope = "enlace"  # también las puertas públicas tienen límite

    def post(self, request, **kwargs):
        enlace = datos(EnlaceSerializer, request)
        usuario = usuario_desde_enlace(enlace["uid"], enlace["token"])
        if usuario is None or not registro_pendiente(usuario):  # solo completa registros pendientes
            raise EnlaceNoValido()  # formato de error del módulo 38: type "enlace_no_valido"
        password = enlace["password"]
        validar_password(password, usuario)  # una contraseña débil no gasta el enlace: aún no se ha guardado nada
        completar_registro(usuario, password)  # contraseña + activa, a la vez
        return Response(status=204)
```

- **Una contraseña débil no gasta el enlace**: `validar_password` responde 400 con los motivos en `errors.password` antes de guardar nada, y el mismo enlace sirve para el segundo intento.
- **Contraseña y activación, juntas**: `completar_registro` las guarda en un único `UPDATE`. Cambia el *hash*, así que `default_token_generator` deja de aceptar el enlace (un solo uso).
- **Solo completa registros pendientes**: un enlace válido de recuperar la contraseña de una cuenta activa no sirve aquí, y una cuenta desactivada por soporte no se reactiva.
- **Completar no inicia sesión** (204; después, el *login* de siempre): así los *tokens* solo se emiten en un sitio, `/auth/login/`, con su *throttle*. El `"registro": "5/hour"` también limita el uso del registro para llenar de correos el buzón de alguien.

`RegistroSerializer` es un `Serializer`, no un `ModelSerializer`, y no comprueba si el email existe:

```python
# usuarios/api/serializers.py (extracto)
class RegistroSerializer(serializers.Serializer):
    """Solo datos que no son secretos: la contraseña se elige al completar el registro."""

    email = serializers.EmailField(max_length=254)
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_email(self, email):
        # Sin comprobar si ya existe: la respuesta es la misma para un email nuevo o registrado. Un ModelSerializer
        # añadiría el UniqueValidator del campo, y su 400 "ya existe" diría qué emails tienen cuenta.
        return Usuario.objects.normalize_email(email).lower()


class EnlaceSerializer(serializers.Serializer):
    """El enlace del email (uid y token) y la contraseña nueva. Vacíos valen (el enlace no será válido: 400
    enlace_no_valido); lo que no sea texto, no: con request.data.get, un número o una lista llegarían tal cual a los
    servicios y serían un 500."""

    uid = serializers.CharField(max_length=64, allow_blank=True, default="")
    token = serializers.CharField(max_length=128, allow_blank=True, default="")
    password = serializers.CharField(max_length=256, allow_blank=True, default="", trim_whitespace=False)


class EmailSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254, allow_blank=True, default="")  # sin EmailField: la misma respuesta
```

Y las tres *views* sin *serializer* propio (completar el registro, pedir y confirmar la recuperación) leen el *body* con `datos(EnlaceSerializer, request)`, no con `request.data.get("uid", "")`. Con JSON, `"uid": 5` o `"password": ["a"]` son válidos: sin un *serializer*, un número o una lista llegarían a `urlsafe_base64_decode` o a los validadores de contraseña y serían un 500 (un *endpoint* público que se cae a voluntad). El *serializer* comprueba tipo y longitud y devuelve un 400; `trim_whitespace=False` porque los espacios de una contraseña son suyos, y el `max_length` evita *hashear* un megabyte. `EmailSerializer` usa `CharField` y no `EmailField` a propósito: un email mal escrito recibe la misma respuesta que uno que no existe.

Al recuperar la contraseña se cierran todas las sesiones, como al cambiarla: quien la recupera suele creer que alguien más la tiene. La recuperación solo vale para cuentas activas: un registro pendiente que pide recuperar la contraseña recibe el enlace de completarlo (`solicitar_recuperacion`), porque aún no tiene contraseña que recuperar.

```python
# usuarios/api/views.py — ConfirmarRecuperacion
class ConfirmarRecuperacion(VistaPublicaAuth):  # base del módulo 35, §4
    throttle_scope = "enlace"  # también las puertas públicas tienen límite

    def post(self, request, **kwargs):
        enlace = datos(EnlaceSerializer, request)
        usuario = usuario_desde_enlace(enlace["uid"], enlace["token"])
        if usuario is None or not usuario.is_active:  # un registro pendiente se completa en completar-registro/
            raise EnlaceNoValido()  # formato de error del módulo 38: type "enlace_no_valido"
        password = enlace["password"]
        validar_password(password, usuario)
        usuario.set_password(password)
        usuario.save(update_fields=["password"])  # cambia el hash → el enlace deja de valer
        # Como al cambiarla: quien recupera la contraseña suele creer que alguien más la tiene. Fuera todas
        for t in OutstandingToken.objects.filter(user=usuario):
            BlacklistedToken.objects.get_or_create(token=t)
        return Response(status=204)
```

Los emails, con `django.tasks` (sencillos, sin *retries* complejos: módulo 26):

`usuarios/tasks.py`:

```python
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.tasks import task
from django.utils import translation
from django.utils.translation import gettext as _

from .enlaces import generar_enlace


@task(queue_name="emails")
def enviar_email_completar_registro(usuario_id: int) -> None:
    usuario = get_user_model().objects.get(pk=usuario_id)
    enlace = generar_enlace(usuario, "completar-registro")  # aquí, no al encolar: el token no se guarda en la cola
    with translation.override(usuario.idioma):
        send_mail(
            _("Completa tu registro"),
            _(
                "Hola %(nombre)s:\n\nPara completar tu registro, elige tu contraseña en este enlace:\n%(enlace)s\n\n"
                "Si no te has registrado tú, ignora este mensaje: sin ese paso la cuenta no se activa."
            )
            % {"nombre": usuario.nombre or usuario.email, "enlace": enlace},
            None,
            [usuario.email],
        )


@task(queue_name="emails")
def enviar_email_cuenta_existente(usuario_id: int) -> None:
    usuario = get_user_model().objects.get(pk=usuario_id)
    enlace = generar_enlace(usuario, "nueva-password")  # aquí, no al encolar: el token no se guarda en la cola
    with translation.override(usuario.idioma):
        send_mail(
            _("Ya tienes una cuenta"),
            _(
                "Hola %(nombre)s:\n\nAlguien ha intentado registrarse con este email, pero ya tienes una cuenta. "
                "Si no recuerdas la contraseña, elige una nueva aquí:\n%(enlace)s\n\n"
                "Si no has sido tú, ignora este mensaje: tu cuenta no ha cambiado."
            )
            % {"nombre": usuario.nombre or usuario.email, "enlace": enlace},
            None,
            [usuario.email],
        )


@task(queue_name="emails")
def enviar_email_recuperacion(usuario_id: int) -> None:
    usuario = get_user_model().objects.get(pk=usuario_id)
    enlace = generar_enlace(usuario, "nueva-password")  # aquí, no al encolar: el token no se guarda en la cola
    with translation.override(usuario.idioma):
        send_mail(
            _("Recupera tu contraseña"),
            _("Abre este enlace para elegir una contraseña nueva: %(enlace)s") % {"enlace": enlace},
            None,
            [usuario.email],
        )
```

Las *views* de *authentication* son `APIView` sin `serializer_class`, así que drf-spectacular las **omite** del *schema* (módulo 38). `Registro` sí tiene `serializer_class`, pero lo que responde (202 y un mensaje) no es ese *serializer*. `CambiarPassword` tampoco: su `serializer_class` es lo que **recibe** (`actual` y `nueva`), y lo que responde es un *access* nuevo. Las documentamos aparte, sin tocar su código:

```python
# usuarios/api/esquema.py
"""Documentación OpenAPI de las vistas de autenticación (APIView sin serializer_class, módulo 38)."""

from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from . import auth, views

Access = inline_serializer("Access", {"access": serializers.CharField()})
NuevaPassword = inline_serializer(
    "NuevaPassword",
    {"uid": serializers.CharField(), "token": serializers.CharField(), "password": serializers.CharField()},
)
Email = inline_serializer("Email", {"email": serializers.EmailField()})
Detalle = inline_serializer("Detalle", {"detail": serializers.CharField()})

extend_schema_view(post=extend_schema(request=TokenObtainPairSerializer, responses=Access))(auth.Login)
extend_schema_view(post=extend_schema(request=None, responses=Access))(auth.Refresh)
extend_schema_view(post=extend_schema(request=None, responses={204: None}))(auth.Logout)
extend_schema_view(post=extend_schema(responses={202: Detalle}))(views.Registro)
extend_schema_view(post=extend_schema(request=NuevaPassword, responses={204: None}))(views.CompletarRegistro)
extend_schema_view(post=extend_schema(request=Email, responses=Detalle))(views.SolicitarRecuperacion)
extend_schema_view(post=extend_schema(request=NuevaPassword, responses={204: None}))(views.ConfirmarRecuperacion)
extend_schema_view(post=extend_schema(responses=Access))(views.CambiarPassword)
```

```python
# usuarios/api/urls.py
from django.urls import path

from . import (
    auth,
    esquema,  # noqa: F401  (registra la documentación OpenAPI)
    views,
)

urlpatterns = [
    path("login/", auth.Login.as_view(), name="auth-login"),
    path("refresh/", auth.Refresh.as_view(), name="auth-refresh"),
    path("logout/", auth.Logout.as_view(), name="auth-logout"),
    path("registro/", views.Registro.as_view(), name="auth-registro"),
    path("completar-registro/", views.CompletarRegistro.as_view(), name="auth-completar-registro"),
    path("me/", views.Yo.as_view(), name="auth-me"),
    path("cambiar-password/", views.CambiarPassword.as_view(), name="auth-cambiar-password"),
    path("recuperar-password/", views.SolicitarRecuperacion.as_view(), name="auth-recuperar"),
    path("recuperar-password/confirmar/", views.ConfirmarRecuperacion.as_view(), name="auth-recuperar-confirmar"),
]
```

> 🔎 Con esto, `manage.py spectacular --validate --fail-on-warn` termina sin errores ni avisos (sin esta documentación: 6 *views* omitidas y 24 errores).

## 6. `hogares`: compartir cuentas con roles

### *Models*

`hogares/models.py`:

```python
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas


class Hogar(ModeloConFechas):
    nombre = models.CharField(_("nombre"), max_length=100)
    moneda = models.CharField(_("moneda"), max_length=3, default="EUR")
    zona_horaria = models.CharField(_("zona horaria"), max_length=50, default="Europe/Madrid")
    miembros = models.ManyToManyField(settings.AUTH_USER_MODEL, through="Membresia", related_name="hogares")

    class Meta:
        verbose_name = _("hogar")
        verbose_name_plural = _("hogares")

    def __str__(self):
        return self.nombre


class Membresia(ModeloConFechas):
    class Rol(models.TextChoices):
        ADMIN = "admin", _("Administrador")
        MIEMBRO = "miembro", _("Miembro")
        LECTOR = "lector", _("Solo lectura")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="membresias")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="membresias")
    rol = models.CharField(_("rol"), max_length=10, choices=Rol, default=Rol.MIEMBRO)

    class Meta:
        verbose_name = _("membresía")
        constraints = [models.UniqueConstraint(fields=["hogar", "usuario"], name="membresia_unica")]

    def __str__(self):
        return f"{self.usuario} en {self.hogar} ({self.rol})"


def _token():
    return secrets.token_urlsafe(32)


def _caducidad():
    return timezone.now() + timedelta(days=7)


class Invitacion(ModeloConFechas):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="invitaciones")
    email = models.EmailField()
    rol = models.CharField(max_length=10, choices=Membresia.Rol, default=Membresia.Rol.MIEMBRO)
    token = models.CharField(max_length=64, unique=True, default=_token)
    invitado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    caduca = models.DateTimeField(default=_caducidad)
    aceptada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("invitación")
        verbose_name_plural = _("invitaciones")
        constraints = [
            models.UniqueConstraint(
                fields=["hogar", "email"], condition=models.Q(aceptada__isnull=True), name="invitacion_pendiente_unica"
            ),
        ]

    @property
    def vigente(self) -> bool:
        return self.aceptada is None and self.caduca > timezone.now()
```

- `Hogar.miembros` es un M2M **a través de** `Membresia`, que guarda el rol (módulo 06).
- *Constraints* en la base de datos: una membresía por usuario y hogar; una invitación **pendiente** por email y hogar (*unique constraint* **condicional**, módulo 06).

### *Services*: la lógica, fuera de las *views*

`hogares/services.py`:

```python
from django.db import transaction
from django.utils import timezone

from .exceptions import InvitacionNoValida, UltimoAdministrador, YaEsMiembro
from .models import Hogar, Invitacion, Membresia
from .signals import hogar_creado


@transaction.atomic
def crear_hogar(*, usuario, nombre: str, moneda: str = "EUR", zona_horaria: str = "Europe/Madrid") -> Hogar:
    hogar = Hogar.objects.create(nombre=nombre, moneda=moneda, zona_horaria=zona_horaria)
    Membresia.objects.create(hogar=hogar, usuario=usuario, rol=Membresia.Rol.ADMIN)
    hogar_creado.send(sender=Hogar, hogar=hogar)  # finanzas crea las categorías por defecto (módulo 72)
    return hogar


def invitar(*, hogar: Hogar, email: str, rol: str, invitado_por) -> Invitacion:
    email = email.strip().lower()
    if hogar.miembros.filter(email__iexact=email).exists():
        raise YaEsMiembro()
    invitacion, _ = Invitacion.objects.update_or_create(
        hogar=hogar,
        email=email,
        aceptada__isnull=True,
        defaults={"rol": rol, "invitado_por": invitado_por, "caduca": Invitacion._meta.get_field("caduca").default()},
    )
    from .tasks import enviar_invitacion  # evita importación circular

    transaction.on_commit(lambda: enviar_invitacion.enqueue(invitacion.pk))
    return invitacion


@transaction.atomic
def aceptar_invitacion(*, token: str, usuario) -> Membresia:
    invitacion = Invitacion.objects.select_for_update().filter(token=token).first()
    if invitacion is None or not invitacion.vigente or invitacion.email != usuario.email.lower():
        raise InvitacionNoValida()
    membresia, creada = Membresia.objects.get_or_create(
        hogar_id=invitacion.hogar_id, usuario=usuario, defaults={"rol": invitacion.rol}
    )
    if not creada:
        raise YaEsMiembro()
    invitacion.aceptada = timezone.now()
    invitacion.save(update_fields=["aceptada"])
    return membresia


def _admins_bloqueados(hogar_id: int) -> int:
    """Bloquea las filas de los administradores del hogar (FOR UPDATE) y dice cuántos quedan.

    Con list() y no con count(): count() es un SELECT COUNT(*) y Django le quita el FOR UPDATE
    (no se puede bloquear un agregado), así que no bloquearía nada y dos admins degradándose a
    la vez dejarían el hogar sin administrador. Siempre en el mismo orden (pk): dos transacciones
    que bloquean las mismas filas en el mismo orden no se quedan esperándose (deadlock)."""
    admins = Membresia.objects.select_for_update().filter(hogar_id=hogar_id, rol=Membresia.Rol.ADMIN)
    return len(list(admins.order_by("pk").values_list("pk", flat=True)))


@transaction.atomic
def cambiar_rol(*, membresia: Membresia, rol: str) -> Membresia:
    if membresia.rol == Membresia.Rol.ADMIN and rol != Membresia.Rol.ADMIN:
        if _admins_bloqueados(membresia.hogar_id) <= 1:
            raise UltimoAdministrador()
    membresia.rol = rol
    membresia.save(update_fields=["rol"])
    return membresia


@transaction.atomic
def quitar_miembro(*, membresia: Membresia) -> None:
    """Expulsar (admin) o salir (uno mismo). Nunca deja el hogar sin administrador."""
    if membresia.rol == Membresia.Rol.ADMIN:
        if _admins_bloqueados(membresia.hogar_id) <= 1:
            raise UltimoAdministrador()
    membresia.delete()
```

`hogares/exceptions.py`:

```python
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class InvitacionNoValida(ErrorDeDominio):
    codigo = "invitacion_no_valida"
    status = 400
    mensaje = _("La invitación no existe, ha caducado o ya se ha usado.")


class YaEsMiembro(ErrorDeDominio):
    codigo = "ya_es_miembro"
    mensaje = _("Ya perteneces a este hogar.")


class UltimoAdministrador(ErrorDeDominio):
    codigo = "ultimo_administrador"
    mensaje = _("Un hogar necesita al menos un administrador.")
```

`hogares/signals.py`:

```python
from django.dispatch import Signal

hogar_creado = Signal()  # argumentos: hogar
```

`hogares/tasks.py`:

```python
from django.conf import settings
from django.core.mail import send_mail
from django.tasks import task
from django.utils.translation import gettext as _

from .models import Invitacion


@task(queue_name="emails")
def enviar_invitacion(invitacion_id: int) -> None:
    inv = Invitacion.objects.select_related("hogar", "invitado_por").get(pk=invitacion_id)
    enlace = f"{settings.FRONTEND_URL}/invitaciones/{inv.token}"
    send_mail(
        _("Te han invitado a «%(hogar)s»") % {"hogar": inv.hogar.nombre},
        _("%(quien)s te invita a compartir las cuentas de «%(hogar)s». Acepta aquí: %(enlace)s")
        % {
            "quien": inv.invitado_por.get_full_name() if inv.invitado_por else "",
            "hogar": inv.hogar.nombre,
            "enlace": enlace,
        },
        None,
        [inv.email],
    )
```

- `crear_hogar` emite la signal **propia** `hogar_creado` (módulo 15): la app `finanzas` (módulo 72) creará las categorías por defecto sin que `hogares` tenga que conocerla.
- `aceptar_invitacion` usa `select_for_update` (módulo 09): dos clics simultáneos no crean dos membresías.
- `cambiar_rol` impide dejar un hogar sin administrador (regla de negocio o *business rule* → `ErrorDeDominio` → 409).
- **Reinvitar no duplica**: `update_or_create` busca la invitación *pendiente* de ese email (`aceptada__isnull=True`) y le renueva rol y caducidad. La *constraint* condicional `invitacion_pendiente_unica` garantiza que no haya dos pendientes aunque dos administradores inviten a la vez.
- **`Invitacion._meta.get_field("caduca").default()`** llama a la misma función `_caducidad` del *model*: siete días desde ahora, sin repetir el número.
- **El email se encola con `on_commit`** (módulo 26). `invitar` no abre una *transaction*: si nadie la ha abierto, `on_commit` encola en el momento (el `INSERT` ya está confirmado). Si quien llama sí la abrió (otro *service*, un test), el email espera al `COMMIT` y no sale si hay *rollback*: es la fila de `on_commit` de la sección 0.

### *Permissions* por hogar: una pieza para todas las *views* anidadas

Todas las URLs del dominio cuelgan del hogar (`/hogares/{h}/movimientos/`…). Un *mixin* resuelve el hogar y la membresía **una vez**, y una clase de *permission* exige el rol mínimo:

`hogares/permissions.py`:

```python
from functools import cached_property

from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission

from .models import Membresia

NIVEL = {Membresia.Rol.LECTOR: 0, Membresia.Rol.MIEMBRO: 1, Membresia.Rol.ADMIN: 2}

ROLES_POR_METODO = {
    "GET": Membresia.Rol.LECTOR,
    "HEAD": Membresia.Rol.LECTOR,
    "OPTIONS": Membresia.Rol.LECTOR,
    "POST": Membresia.Rol.MIEMBRO,
    "PUT": Membresia.Rol.MIEMBRO,
    "PATCH": Membresia.Rol.MIEMBRO,
    "DELETE": Membresia.Rol.MIEMBRO,
}


class HogarDesdeUrlMixin:
    """Vistas anidadas en /hogares/<hogar_pk>/…

    Resuelve el hogar de la URL y la membresía del usuario. Si el usuario no pertenece
    al hogar, responde 404 (ni siquiera revela que el hogar existe).
    """

    hogar_url_kwarg = "hogar_pk"

    @cached_property
    def membresia(self) -> Membresia:
        m = (
            Membresia.objects.select_related("hogar")
            .filter(hogar_id=self.kwargs[self.hogar_url_kwarg], usuario=self.request.user)
            .first()
        )
        if m is None:
            raise NotFound()
        return m

    @property
    def hogar(self):
        return self.membresia.hogar

    def es_esquema(self) -> bool:
        """True mientras drf-spectacular genera el esquema (no hay usuario real)."""
        return getattr(self, "swagger_fake_view", False)


class RolEnHogar(BasePermission):
    """Exige un rol mínimo según el método HTTP (o según `roles_por_accion` de la vista)."""

    message = "Tu rol en este hogar no permite esta acción."

    def has_permission(self, request, view):
        if getattr(view, "swagger_fake_view", False):
            return True
        requerido = getattr(view, "roles_por_accion", {}).get(getattr(view, "action", None)) or getattr(
            view, "roles_por_metodo", ROLES_POR_METODO
        ).get(request.method, Membresia.Rol.ADMIN)
        return NIVEL[view.membresia.rol] >= NIVEL[requerido]
```

- Si el usuario no pertenece al hogar → **404** (no revela que existe, módulo 36).
- Rol mínimo por método (lectura → `lector`; escritura → `miembro`) o por acción concreta (`roles_por_accion`). Se mira primero la acción; si la *view* no la declara, el método; y un método que no está en el diccionario exige `admin` (cerrado por defecto):

| La *view* declara… | Petición | Rol exigido |
|---|---|---|
| nada | `GET` | `lector` (de `ROLES_POR_METODO`) |
| nada | `POST` | `miembro` |
| `roles_por_metodo = {"GET": LECTOR, "POST": ADMIN, …}` (`MiembrosViewSet`) | `POST …/miembros/invitar/` | `admin` |
| `roles_por_accion = {"destroy": ADMIN}` (categorías, módulo 73) | `DELETE …/categorias/5/` | `admin`: la acción gana al método |
| un `roles_por_metodo` sin `PUT` | `PUT` | `admin` |
- `swagger_fake_view`: para que drf-spectacular pueda generar el *schema* (módulo 38).

### API

`hogares/api/serializers.py`:

```python
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from hogares.models import Hogar, Invitacion, Membresia


class HogarSerializer(serializers.ModelSerializer):
    mi_rol = serializers.CharField(read_only=True)  # anotado en el queryset
    num_miembros = serializers.IntegerField(read_only=True)

    class Meta:
        model = Hogar
        fields = ["id", "nombre", "moneda", "zona_horaria", "mi_rol", "num_miembros", "creado"]
        read_only_fields = ["creado"]

    def validate_zona_horaria(self, valor):
        # El dashboard y los informes hacen ZoneInfo(hogar.zona_horaria): una zona inexistente sería un 500
        try:
            ZoneInfo(valor)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError("Zona horaria desconocida (p. ej. Europe/Madrid).") from None
        return valor


class MiembroSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="usuario.email", read_only=True)
    nombre = serializers.CharField(source="usuario.get_full_name", read_only=True)

    class Meta:
        model = Membresia
        fields = ["id", "email", "nombre", "rol", "creado"]
        read_only_fields = ["creado"]


class InvitarSerializer(serializers.Serializer):
    email = serializers.EmailField()
    rol = serializers.ChoiceField(choices=Membresia.Rol.choices, default=Membresia.Rol.MIEMBRO)


class InvitacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invitacion
        fields = ["id", "email", "rol", "caduca", "aceptada"]
```

`zona_horaria` se valida con `zoneinfo`: el *dashboard* y los informes (módulos 77 y 78) hacen `ZoneInfo(hogar.zona_horaria)`, y una zona inexistente guardada en la base de datos sería un 500 en cada pantalla del hogar. Mejor un 400 al guardarla, en `errors.zona_horaria`.

`hogares/api/views.py`:

```python
from django.db.models import Count, OuterRef, Subquery
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from hogares import services
from hogares.models import Hogar, Membresia
from hogares.permissions import HogarDesdeUrlMixin, RolEnHogar

from .serializers import HogarSerializer, InvitacionSerializer, InvitarSerializer, MiembroSerializer


class HogarViewSet(viewsets.ModelViewSet):
    """Mis hogares. Crear lo puede cualquiera; editar y borrar, solo administradores."""

    serializer_class = HogarSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Hogar.objects.none()
        mi_rol = Membresia.objects.filter(hogar=OuterRef("pk"), usuario=self.request.user).values("rol")[:1]
        # "Mis hogares" con pk__in y no con filter(membresias__usuario=…): filtrar por la relación
        # que luego se cuenta deja en el JOIN solo MI membresía, y num_miembros saldría siempre 1
        mios = Membresia.objects.filter(usuario=self.request.user).values("hogar_id")
        return (
            Hogar.objects.filter(pk__in=mios)
            .annotate(mi_rol=Subquery(mi_rol), num_miembros=Count("membresias"))
            .order_by("nombre")
        )

    def perform_create(self, serializer):
        serializer.instance = services.crear_hogar(usuario=self.request.user, **serializer.validated_data)

    def create(self, request, *args, **kwargs):
        respuesta = super().create(request, *args, **kwargs)
        respuesta.data = self.get_serializer(self.get_queryset().get(pk=respuesta.data["id"])).data  # con mi_rol
        return respuesta

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in ("GET", "HEAD", "OPTIONS") and obj.mi_rol != Membresia.Rol.ADMIN:
            self.permission_denied(request, message="Solo los administradores pueden modificar el hogar.")


class MiembrosViewSet(
    HogarDesdeUrlMixin,
    mixins.ListModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """/hogares/{h}/miembros/: ver (todos), cambiar rol y expulsar (admin)."""

    serializer_class = MiembroSerializer
    permission_classes = [IsAuthenticated, RolEnHogar]
    roles_por_metodo = {
        "GET": Membresia.Rol.LECTOR,
        "PATCH": Membresia.Rol.ADMIN,
        "PUT": Membresia.Rol.ADMIN,
        "DELETE": Membresia.Rol.ADMIN,
        "POST": Membresia.Rol.ADMIN,
    }
    pagination_class = None

    def get_queryset(self):
        if self.es_esquema():
            return Membresia.objects.none()
        return Membresia.objects.filter(hogar=self.hogar).select_related("usuario").order_by("creado")

    def perform_update(self, serializer):
        # PATCH es parcial: sin "rol" (un {} o solo campos de lectura) no cambia nada, en vez de un KeyError (500)
        rol = serializer.validated_data.get("rol", serializer.instance.rol)
        services.cambiar_rol(membresia=serializer.instance, rol=rol)

    def perform_destroy(self, instance):
        services.quitar_miembro(membresia=instance)  # la regla del último administrador, también al expulsar

    @extend_schema(request=InvitarSerializer, responses={201: InvitacionSerializer})
    @action(detail=False, methods=["post"])
    def invitar(self, request, *args, **kwargs):
        datos = InvitarSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        inv = services.invitar(hogar=self.hogar, invitado_por=request.user, **datos.validated_data)
        return Response(InvitacionSerializer(inv).data, status=status.HTTP_201_CREATED)


class AceptarInvitacion(APIView):
    @extend_schema(request=None, responses={200: MiembroSerializer})
    def post(self, request, version, token):
        membresia = services.aceptar_invitacion(token=token, usuario=request.user)
        return Response(MiembroSerializer(membresia).data)
```

`HogarViewSet` es la única *view* que **no** cuelga de `/hogares/{h}/…`: aquí el hogar es el propio objeto (`pk`), no un prefijo de la URL, así que no usa `HogarDesdeUrlMixin` ni `RolEnHogar`. La frontera es el `get_queryset`: solo mis hogares, así que uno ajeno es un 404. El rol se comprueba sobre el objeto, con la anotación `mi_rol`, en `check_object_permissions`. `perform_create` no llama a `serializer.save()`: crea con el *service* (hogar, membresía de administrador y *signal*) y le da el resultado al *serializer*. Y `create` vuelve a leer el hogar con el *queryset* anotado, para que la respuesta lleve `mi_rol` y `num_miembros` como el listado.

El `perform_destroy` por defecto de `DestroyModelMixin` borraría la fila sin pasar por ningún *service*, y el **único admin podría expulsarse a sí mismo** y dejar el hogar huérfano. Por eso llama a `quitar_miembro`: la regla del último administrador vive en dos *services* (`cambiar_rol` y `quitar_miembro`) y ninguna *view* puede saltársela. El `select_for_update` bloquea las filas de los admins (*row lock*): dos admins saliendo a la vez no pueden dejar el hogar vacío.

> ⚠️ **`select_for_update().count()` no bloquea nada.** `count()` es un `SELECT COUNT(*)`, y PostgreSQL no admite `FOR UPDATE` en un agregado, así que Django lo quita en silencio: las dos transacciones cuentan "2 admins" a la vez y las dos se degradan. Por eso `_admins_bloqueados` trae las filas con `list(...)` (un `SELECT … FOR UPDATE` de verdad) y las cuenta en Python. Y en orden de `pk`: si dos transacciones bloquean las mismas filas en el mismo orden, la segunda espera a la primera; en órdenes distintos, cada una se queda esperando a la otra (*deadlock*). Lo comprueba `test_la_regla_del_ultimo_admin_bloquea_las_filas`, que mira que la consulta lleve `FOR UPDATE`.

`hogares/api/urls.py`:

```python
from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("hogares", views.HogarViewSet, basename="hogar")
router.register(r"hogares/(?P<hogar_pk>\d+)/miembros", views.MiembrosViewSet, basename="hogar-miembros")

urlpatterns = router.urls + [
    path("invitaciones/<str:token>/aceptar/", views.AceptarInvitacion.as_view(), name="invitacion-aceptar"),
]
```

`config/urls.py`:

```python
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core import views as core_views

urlpatterns = [
    path("health/live/", core_views.health_live),
    path("health/ready/", core_views.health_ready),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/<str:version>/", include("config.api_urls")),
]
```

`config/api_urls.py`:

```python
from django.urls import include, path

from core.api.errores_cliente import ErroresDelCliente

urlpatterns = [
    path("auth/", include("usuarios.api.urls")),
    path("", include("hogares.api.urls")),
    # lo que Angular no ha capturado (su ErrorHandler, módulo 51)
    path("errores-cliente/", ErroresDelCliente.as_view(), name="errores-cliente"),
]
```

`api/<str:version>/` hace que toda *view* reciba `version` como argumento (`URLPathVersioning`, módulo 39): por eso los `post` llevan `**kwargs` o, como `AceptarInvitacion`, lo nombran.

> ⚠️ **El *token* de la invitación va en la ruta** (`/invitaciones/<token>/aceptar/`), y una ruta queda entera en el *access log* de gunicorn (`--access-logfile -`, módulo 64) y en el de cualquier *proxy*. Aquí se acepta porque leerlo del log no basta: `aceptar_invitacion` exige además una sesión con **ese mismo email**, y el *token* es de un solo uso y caduca. Si no fuera así (un enlace que actúa sin sesión, como el de recuperar la contraseña), iría en el cuerpo del `POST` (`{"token": …}`), que no se registra. Es el mismo razonamiento que el *ticket* del WebSocket del módulo 76: va en la URL, pero de un solo uso y con 30 s de vida, nunca el JWT.

> En el proyecto **no usamos el admin de Django**: todo lo que se gestiona, incluido el *backoffice* de soporte, se hace desde la propia app (módulo 79). Por eso `django.contrib.admin` no está en `INSTALLED_APPS`.

## 7. Tests

```ini
# pytest.ini
[pytest]
DJANGO_SETTINGS_MODULE = config.settings.test
python_files = test_*.py tests.py
addopts = --reuse-db -ra -p no:cacheprovider
filterwarnings =
    ignore:No directory at:UserWarning
```

```python
# conftest.py
import factory
import pytest
from factory.django import DjangoModelFactory
from rest_framework.test import APIClient

from hogares.models import Hogar, Membresia
from usuarios.models import Usuario


class UsuarioFactory(DjangoModelFactory):
    class Meta:
        model = Usuario
        django_get_or_create = ("email",)

    email = factory.Sequence(lambda n: f"usuario{n}@example.com")
    nombre = factory.Faker("first_name", locale="es_ES")
    password = factory.django.Password("clave-segura-123")


class HogarFactory(DjangoModelFactory):
    class Meta:
        model = Hogar

    nombre = factory.Sequence(lambda n: f"Hogar {n}")


class MembresiaFactory(DjangoModelFactory):
    class Meta:
        model = Membresia

    hogar = factory.SubFactory(HogarFactory)
    usuario = factory.SubFactory(UsuarioFactory)
    rol = Membresia.Rol.ADMIN


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def cliente():
    """cliente(usuario) → APIClient autenticado como ese usuario."""

    def _cliente(usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    return _cliente


@pytest.fixture
def hogar_con_roles(db):
    """Un hogar con un admin, un miembro, un lector y un usuario ajeno."""
    hogar = HogarFactory()
    roles = {rol: MembresiaFactory(hogar=hogar, rol=rol).usuario for rol in Membresia.Rol.values}
    roles["ajeno"] = UsuarioFactory()
    return hogar, roles
```

```python
# hogares/tests/test_api.py
import pytest
from django.core import mail

from hogares.models import Invitacion, Membresia

pytestmark = pytest.mark.django_db
URL = "/api/v1/hogares/"


def test_crear_hogar_me_hace_admin(cliente, django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    u = UsuarioFactory()
    r = cliente(u).post(URL, {"nombre": "Piso Lavapiés"})
    assert r.status_code == 201, r.json()
    assert r.json()["mi_rol"] == "admin" and r.json()["num_miembros"] == 1


@pytest.mark.parametrize("rol, esperado", [("admin", 200), ("miembro", 200), ("lector", 200), ("ajeno", 404)])
def test_ver_miembros(cliente, hogar_con_roles, rol, esperado):
    hogar, roles = hogar_con_roles
    assert cliente(roles[rol]).get(f"{URL}{hogar.pk}/miembros/").status_code == esperado


@pytest.mark.parametrize("rol, esperado", [("admin", 201), ("miembro", 403), ("lector", 403), ("ajeno", 404)])
def test_invitar_solo_admin(cliente, hogar_con_roles, rol, esperado, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_roles
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles[rol]).post(
            f"{URL}{hogar.pk}/miembros/invitar/", {"email": "Nuevo@Example.com", "rol": "lector"}
        )
    assert r.status_code == esperado, r.json()
    if esperado == 201:
        assert len(mail.outbox) == 1 and mail.outbox[0].to == ["nuevo@example.com"]


def test_aceptar_invitacion(cliente, hogar_con_roles, django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    hogar, roles = hogar_con_roles
    with django_capture_on_commit_callbacks(execute=True):
        cliente(roles["admin"]).post(
            f"{URL}{hogar.pk}/miembros/invitar/", {"email": "nuevo@example.com", "rol": "lector"}
        )
    token = Invitacion.objects.get(email="nuevo@example.com").token
    otro = UsuarioFactory(email="otro@example.com")
    assert cliente(otro).post(f"/api/v1/invitaciones/{token}/aceptar/").json()["type"] == "invitacion_no_valida"
    nuevo = UsuarioFactory(email="nuevo@example.com")
    r = cliente(nuevo).post(f"/api/v1/invitaciones/{token}/aceptar/")
    assert r.status_code == 200 and r.json()["rol"] == "lector"
    assert cliente(nuevo).post(f"/api/v1/invitaciones/{token}/aceptar/").status_code == 400  # ya usada


def test_no_se_puede_quitar_el_ultimo_admin(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    m = Membresia.objects.get(hogar=hogar, usuario=roles["admin"])
    r = cliente(roles["admin"]).patch(f"{URL}{hogar.pk}/miembros/{m.pk}/", {"rol": "miembro"})
    assert r.status_code == 409 and r.json()["type"] == "ultimo_administrador"


def test_el_unico_admin_no_puede_expulsarse(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    m = Membresia.objects.get(hogar=hogar, usuario=roles["admin"])
    r = cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/miembros/{m.pk}/")
    assert r.status_code == 409 and r.json()["type"] == "ultimo_administrador"
    assert Membresia.objects.filter(pk=m.pk).exists()


def test_solo_admin_edita_el_hogar(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    assert cliente(roles["miembro"]).patch(f"{URL}{hogar.pk}/", {"nombre": "x"}).status_code == 403
    assert cliente(roles["admin"]).patch(f"{URL}{hogar.pk}/", {"nombre": "x"}).status_code == 200
    assert cliente(roles["ajeno"]).get(f"{URL}{hogar.pk}/").status_code == 404


def test_zona_horaria_del_hogar_validada(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    c = cliente(roles["admin"])
    r = c.patch(f"{URL}{hogar.pk}/", {"zona_horaria": "Europe/Narnia"})
    assert r.status_code == 400 and "zona_horaria" in r.json()["errors"]
    assert c.patch(f"{URL}{hogar.pk}/", {"zona_horaria": "America/Mexico_City"}).status_code == 200


@pytest.mark.parametrize("operacion", ["cambiar_rol", "quitar_miembro"])
def test_la_regla_del_ultimo_admin_bloquea_las_filas(hogar_con_roles, operacion):
    """Dos admins que se degradan a la vez: el segundo tiene que esperar al primero. Eso solo
    pasa si la consulta que los cuenta lleva FOR UPDATE (count() lo perdería)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from conftest import MembresiaFactory
    from hogares import services

    hogar, roles = hogar_con_roles
    otro_admin = MembresiaFactory(hogar=hogar, rol=Membresia.Rol.ADMIN)
    with CaptureQueriesContext(connection) as consultas:
        if operacion == "cambiar_rol":
            services.cambiar_rol(membresia=otro_admin, rol=Membresia.Rol.MIEMBRO)
        else:
            services.quitar_miembro(membresia=otro_admin)
    bloqueo = [q["sql"] for q in consultas if "FOR UPDATE" in q["sql"]]
    assert bloqueo and '"rol" = ' in bloqueo[0]


def test_num_miembros_cuenta_a_todos(cliente, hogar_con_roles):
    """Con filter(membresias__usuario=…) antes del Count, solo contaría la membresía de quien pregunta."""
    hogar, roles = hogar_con_roles  # admin, miembro y lector
    for rol in ("admin", "lector"):
        (mio,) = cliente(roles[rol]).get(URL).json()["results"]
        assert mio["id"] == hogar.pk and mio["num_miembros"] == 3
```

```python
# usuarios/tests/test_auth.py
import re

import pytest
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
A = "/api/v1/auth/"


@pytest.fixture(autouse=True)
def limpiar_cache():
    cache.clear()


def enlace_del_email() -> tuple[str, str]:
    return re.search(r"uid=(\S+)&token=(\S+)", mail.outbox[-1].body).groups()


@pytest.fixture
def registrar(django_capture_on_commit_callbacks):
    def registrar(email, **datos):
        with django_capture_on_commit_callbacks(execute=True):
            return APIClient().post(A + "registro/", {"email": email, **datos})

    return registrar


def completar(uid, token, password):
    return APIClient().post(A + "completar-registro/", {"uid": uid, "token": token, "password": password})


def entrar(email, password):
    return APIClient().post(A + "login/", {"email": email, "password": password})


def test_registro_completar_login_refresh_logout(registrar):
    r = registrar("Ana@Example.com", nombre="Ana", password="la-ignora-77")  # sin contraseña: se ignora
    assert r.status_code == 202, r.json()
    ana = Usuario.objects.get(email="ana@example.com")  # normalizado
    assert not ana.is_active and not ana.has_usable_password()
    assert entrar("ana@example.com", "la-ignora-77").status_code == 401
    assert mail.outbox[-1].subject == "Completa tu registro"
    assert "http://localhost:4200/completar-registro?uid=" in mail.outbox[-1].body
    uid, token = enlace_del_email()
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204
    assert completar(uid, token, "otra-clave-muy-larga").status_code == 400  # de un solo uso
    c = APIClient()
    r = c.post(A + "login/", {"email": "ana@example.com", "password": "una-clave-muy-larga-77"})
    assert r.status_code == 200 and "access" in r.json() and r.cookies["refresh"]["httponly"]
    c2 = APIClient()
    c2.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    assert c2.get(A + "me/").json()["email"] == "ana@example.com"
    assert c.post(A + "refresh/").status_code == 200
    assert c.post(A + "logout/").status_code == 204
    assert c.post(A + "refresh/").status_code == 401


def test_registro_misma_respuesta_para_email_nuevo_pendiente_o_con_cuenta(registrar):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    nuevo = registrar("luis@example.com")
    pendiente = registrar("luis@example.com")
    con_cuenta = registrar("ana@example.com")
    assert nuevo.status_code == pendiente.status_code == con_cuenta.status_code == 202
    assert nuevo.json() == pendiente.json() == con_cuenta.json()
    assert [(m.to, m.subject) for m in mail.outbox] == [
        (["luis@example.com"], "Completa tu registro"),
        (["luis@example.com"], "Completa tu registro"),  # el mismo enlace, otra vez
        (["ana@example.com"], "Ya tienes una cuenta"),  # se lo decimos a Ana, no a quien rellena el formulario
    ]
    assert "http://localhost:4200/nueva-password?uid=" in mail.outbox[-1].body
    assert entrar("ana@example.com", "clave-segura-123").status_code == 200  # su cuenta no ha cambiado


def test_registrar_un_email_ajeno_no_da_acceso(registrar):
    # Alguien registra el email de Eva antes que ella, con una contraseña que conoce.
    registrar("eva@example.com", password="clave-del-otro-123")
    assert entrar("eva@example.com", "clave-del-otro-123").status_code == 401
    # Solo quien lee el buzón de Eva puede elegir la contraseña; y será la de Eva.
    uid, token = enlace_del_email()
    assert completar(uid, token, "clave-de-eva-456").status_code == 204
    assert entrar("eva@example.com", "clave-de-eva-456").status_code == 200
    assert entrar("eva@example.com", "clave-del-otro-123").status_code == 401


def test_completar_valida_la_password_sin_gastar_el_enlace(registrar):
    registrar("luisgarcia@example.com", nombre="Luis")
    uid, token = enlace_del_email()
    r = completar(uid, token, "luisgarcia")
    assert r.status_code == 400 and set(r.json()["errors"]) == {"password"}  # demasiado parecida al email
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204  # el enlace sigue valiendo


def test_el_enlace_de_otro_usuario_no_vale(registrar):
    registrar("luis@example.com")
    uid_luis, _ = enlace_del_email()
    registrar("eva@example.com")
    _, token_eva = enlace_del_email()
    assert completar(uid_luis, token_eva, "una-clave-muy-larga-77").status_code == 400


def test_recuperar_con_el_registro_pendiente_envia_el_de_completar(registrar, django_capture_on_commit_callbacks):
    registrar("luis@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "luis@example.com"})
    assert len(mail.outbox) == 2 and mail.outbox[-1].subject == "Completa tu registro"
    uid, token = enlace_del_email()
    datos = {"uid": uid, "token": token, "password": "una-clave-muy-larga-77"}
    assert APIClient().post(A + "recuperar-password/confirmar/", datos).status_code == 400  # no tiene qué recuperar
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 204


def test_completar_no_vale_para_una_cuenta_activa(django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "ana@example.com"})
    uid, token = enlace_del_email()  # un enlace válido… de recuperar la contraseña
    assert completar(uid, token, "una-clave-muy-larga-77").status_code == 400


def test_cuenta_desactivada_no_recibe_enlaces(registrar, django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com", is_active=False)  # la desactivó soporte: nada la reactiva desde fuera
    assert registrar("ana@example.com").status_code == 202
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": "ana@example.com"})
    assert mail.outbox == []


def test_cambiar_password_cierra_las_demas_sesiones_y_esta_sigue():
    from conftest import UsuarioFactory

    u = UsuarioFactory()
    otra = APIClient()  # el móvil, con su propia sesión
    assert otra.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    esta = APIClient()
    viejo = esta.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).json()["access"]
    esta.credentials(HTTP_AUTHORIZATION="Bearer " + viejo)
    r = esta.post(A + "cambiar-password/", {"actual": "clave-segura-123", "nueva": "otra-clave-larga-99"})
    assert r.status_code == 200
    assert esta.get(A + "me/").status_code == 401  # el access de antes ya no vale (CHECK_REVOKE_TOKEN)…
    esta.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
    assert esta.get(A + "me/").status_code == 200  # …pero esta pestaña sigue dentro, con el nuevo
    assert esta.post(A + "refresh/").status_code == 200  # y con su cookie nueva
    assert otra.post(A + "refresh/").status_code == 401  # el móvil vuelve a entrar


def test_el_email_no_distingue_mayusculas():
    from conftest import UsuarioFactory

    UsuarioFactory(email="ana@example.com")
    r = APIClient().post(A + "login/", {"email": "ANA@Example.com", "password": "clave-segura-123"})
    assert r.status_code == 200 and "access" in r.json()  # get_by_natural_key del manager
    with pytest.raises(IntegrityError), transaction.atomic():  # y la BD no admite otra "Ana@…"
        Usuario.objects.create_user("Ana@Example.com", "otra-clave-larga-99")


def test_enlaces_y_contrasenas_con_el_formato_de_error(api):
    from conftest import UsuarioFactory
    from usuarios.enlaces import generar_enlace

    falso = {"uid": "MQ", "token": "falso"}
    for ruta in ("completar-registro/", "recuperar-password/confirmar/"):
        r = api.post(A + ruta, falso | {"password": "una-clave-muy-larga-77"})
        assert r.status_code == 400 and r.json()["type"] == "enlace_no_valido"
        assert r.json()["title"] == "Enlace no válido o caducado."
    enlace = generar_enlace(UsuarioFactory(), "nueva-password")
    uid, token = re.search(r"uid=(\S+)&token=(\S+)", enlace).groups()
    r = api.post(A + "recuperar-password/confirmar/", {"uid": uid, "token": token, "password": "123"})
    assert r.status_code == 400 and set(r.json()["errors"]) == {"password"}  # todos los motivos, en su campo


def test_refresh_con_una_cookie_forjada_sin_jti_es_401():
    import time

    import jwt

    # sin jti y firmado con otra clave: no hay nada que bloquear, y el serializer lo rechaza
    falso = jwt.encode({"token_type": "refresh", "exp": int(time.time()) + 60}, "una-clave-que-no-es-la-del-servidor")
    c = APIClient()
    c.cookies["refresh"] = falso
    assert c.post(A + "refresh/").status_code == 401


# transaction=True: cada hilo usa su propia conexión y solo ve lo confirmado (como dos requests reales)
@pytest.mark.django_db(transaction=True)
def test_dos_refresh_a_la_vez_con_la_misma_cookie_solo_uno_rota(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection
    from rest_framework_simplejwt.tokens import RefreshToken

    from conftest import UsuarioFactory

    u = UsuarioFactory()
    c = APIClient()
    assert c.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    cookie = c.cookies["refresh"].value

    # Ensancha la carrera: cada request espera (hasta 1 s) a que la otra también haya comprobado que la
    # cookie no está en la lista negra. Sin el bloqueo, las dos pasan y las dos rotan
    original, barrera = RefreshToken.check_blacklist, threading.Barrier(2, timeout=1)

    def comprobar_y_esperar(token):
        original(token)
        try:
            barrera.wait()
        except threading.BrokenBarrierError:
            pass  # la otra request está esperando el bloqueo: no llegará

    monkeypatch.setattr(RefreshToken, "check_blacklist", comprobar_y_esperar)

    def refrescar(_):
        cliente = APIClient()
        cliente.cookies["refresh"] = cookie
        try:
            return cliente.post(A + "refresh/").status_code
        finally:
            connection.close()  # la conexión de este hilo

    with ThreadPoolExecutor(max_workers=2) as hilos:
        assert sorted(hilos.map(refrescar, range(2))) == [200, 401]


def test_refresh_con_un_jti_que_la_bd_no_acepta_es_401():
    import time

    import jwt

    # un byte nulo en el jti: se rechaza al verificar la firma, antes de llegar a PostgreSQL (500)
    falso = jwt.encode(
        {"token_type": "refresh", "exp": int(time.time()) + 60, "jti": "a\x00b"}, "una-clave-ajena-de-mas-de-32-bytes!!"
    )
    c = APIClient()
    c.cookies["refresh"] = falso
    assert c.post(A + "refresh/").status_code == 401


def test_la_cola_no_guarda_el_enlace(django_capture_on_commit_callbacks):
    """Los argumentos de una task se quedan en la tabla de la cola: solo el id; el token lo genera la task."""
    from django.tasks.signals import task_enqueued

    from conftest import UsuarioFactory

    u, encoladas = UsuarioFactory(), []
    task_enqueued.connect(apuntar := lambda sender, task_result, **_: encoladas.append(task_result.args))
    try:
        with django_capture_on_commit_callbacks(execute=True):
            APIClient().post(A + "recuperar-password/", {"email": u.email})
    finally:
        task_enqueued.disconnect(apuntar)
    assert encoladas == [[u.pk]]  # lo que guardaría django_tasks_db: el id, sin enlace
    assert enlace_del_email()  # y el email lleva su enlace


def test_recuperar_la_contrasena_cierra_las_sesiones(django_capture_on_commit_callbacks):
    from conftest import UsuarioFactory

    u = UsuarioFactory()
    c = APIClient()
    assert c.post(A + "login/", {"email": u.email, "password": "clave-segura-123"}).status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        APIClient().post(A + "recuperar-password/", {"email": u.email})
    uid, token = enlace_del_email()
    datos = {"uid": uid, "token": token, "password": "otra-clave-larga-99"}
    assert APIClient().post(A + "recuperar-password/confirmar/", datos).status_code == 204
    # quien recupera la contraseña suele creer que alguien más la tiene: la sesión de antes, fuera
    assert c.post(A + "refresh/").status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    "ruta, cuerpo",
    [
        ("completar-registro/", {"uid": [1], "token": "x", "password": "una-clave-muy-larga-77"}),
        ("recuperar-password/confirmar/", {"uid": "MQ", "token": 5, "password": ["x"]}),
        ("recuperar-password/", {"email": ["ana@example.com"]}),
    ],
)
def test_un_body_con_tipos_que_no_son_texto_es_400_y_no_500(ruta, cuerpo):
    # Con request.data.get, una lista o un número llegarían a los servicios y reventarían: un 500 en un endpoint público
    assert APIClient().post(A + ruta, cuerpo, format="json").status_code == 400
```

```bash
uv run python manage.py makemigrations && uv run python manage.py migrate
uv run pytest -q
# … passed, 0 failed (cuántos, depende de lo que lleves hecho: lo que importa es que no falle ninguno)
uv run ruff check . && uv run ruff format --check .
```

---

## ✅ Resultado de la fase

- Proyecto con *settings* por entorno, infraestructura en Docker y *health checks*.
- Registro solo con el email (la contraseña, desde el enlace del correo), login con JWT + cookie, *refresh* con rotación atómica, *logout*, `me`.
- Hogares con roles, invitaciones por email, protección del último administrador.
- *Permissions* por hogar reutilizables y probados con una matriz de roles.

## 🏋️ Ejercicio

1. Reproduce la fase completa y deja todos los tests en verde.
2. `DELETE /hogares/{h}/miembros/{id}/` es hoy solo para administradores (expulsar). Haz que cualquier miembro pueda además **salir** él mismo del hogar, sin poder expulsar a otros.
3. Añade `DELETE /hogares/{h}/invitaciones/{id}/` para que un administrador del hogar pueda anular una invitación pendiente.
4. Genera el *OpenAPI schema* y comprueba que no hay avisos.

<details>
<summary>Solución</summary>

**1.** Con PostgreSQL y Redis de `compose.yaml` levantados: `uv run pytest hogares usuarios` → todos en verde, ninguno falla. Si falla al importar `conftest`, falta el grupo `dev` (`uv sync --all-groups`) o las *environment variables* del `.env` (§2).

**2. Salir del hogar.** Hay que separar *quién* puede borrar (la *view*) de *qué* no puede pasar nunca (el *service*). El `DELETE` baja a `LECTOR` para que cualquiera llegue a la *view*; allí se decide si es uno mismo o un admin expulsando:

```python
# hogares/api/views.py — MiembrosViewSet
    roles_por_metodo = {
        "GET": Membresia.Rol.LECTOR,
        "PATCH": Membresia.Rol.ADMIN,
        "PUT": Membresia.Rol.ADMIN,
        "DELETE": Membresia.Rol.LECTOR,  # cualquiera puede salir; expulsar se comprueba en perform_destroy
        "POST": Membresia.Rol.ADMIN,
    }

    def perform_destroy(self, instance):
        es_uno_mismo = instance.usuario_id == self.request.user.pk
        if not es_uno_mismo and self.membresia.rol != Membresia.Rol.ADMIN:
            self.permission_denied(self.request, message="Solo los administradores pueden expulsar a otros miembros.")
        services.quitar_miembro(membresia=instance)
```

> 💡 El *service* no cambia: `quitar_miembro` (§6) ya sirve para salir y para expulsar, y con él el último admin tampoco puede **salir**. Bajar el rol del `DELETE` sin la comprobación de `perform_destroy` dejaría a cualquier miembro expulsar a los demás.

**3. Anular invitaciones.** Un *viewset* propio anidado, que además permite al admin **listar** las pendientes (sin eso, ¿de dónde saca el `id`?):

```python
# hogares/api/views.py
class InvitacionesViewSet(HogarDesdeUrlMixin, mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """/hogares/{h}/invitaciones/: ver y anular invitaciones pendientes (solo admin)."""

    serializer_class = InvitacionSerializer
    permission_classes = [IsAuthenticated, RolEnHogar]
    roles_por_metodo = {"GET": Membresia.Rol.ADMIN, "DELETE": Membresia.Rol.ADMIN}
    pagination_class = None

    def get_queryset(self):
        if self.es_esquema():
            return Invitacion.objects.none()
        # Solo pendientes: una invitación aceptada es historia y no se "anula" (para eso, expulsar al miembro).
        return Invitacion.objects.filter(hogar=self.hogar, aceptada__isnull=True).order_by("-creado")
```

```python
# hogares/api/urls.py (añadir)
router.register(r"hogares/(?P<hogar_pk>\d+)/invitaciones", views.InvitacionesViewSet, basename="hogar-invitaciones")
```

Filtrar por `self.hogar` en el *queryset* es lo que impide anular invitaciones de **otro** hogar cambiando el `id` en la URL (da 404, no 403: no se revela que existe). Borrar la fila basta para que el enlace del email deje de valer: `aceptar_invitacion` ya responde `invitacion_no_valida` si el token no existe.

Tests (`hogares/tests/test_salir_y_anular.py`):

```python
# hogares/tests/test_salir_y_anular.py
import pytest

from hogares.models import Invitacion, Membresia

pytestmark = pytest.mark.django_db
URL = "/api/v1/hogares/"


def _m(hogar, usuario):
    return Membresia.objects.get(hogar=hogar, usuario=usuario)


@pytest.mark.parametrize("rol", ["miembro", "lector"])
def test_puedo_salir_yo_mismo(cliente, hogar_con_roles, rol):
    hogar, roles = hogar_con_roles
    m = _m(hogar, roles[rol])
    assert cliente(roles[rol]).delete(f"{URL}{hogar.pk}/miembros/{m.pk}/").status_code == 204
    assert not Membresia.objects.filter(pk=m.pk).exists()
    # Ya no pertenezco: el hogar deja de existir para mí.
    assert cliente(roles[rol]).get(f"{URL}{hogar.pk}/").status_code == 404


def test_un_miembro_no_puede_expulsar_a_otro(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    lector = _m(hogar, roles["lector"])
    r = cliente(roles["miembro"]).delete(f"{URL}{hogar.pk}/miembros/{lector.pk}/")
    assert r.status_code == 403
    assert Membresia.objects.filter(pk=lector.pk).exists()


def test_el_admin_si_puede_expulsar(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    lector = _m(hogar, roles["lector"])
    assert cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/miembros/{lector.pk}/").status_code == 204


def test_el_ultimo_admin_no_puede_salir(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    m = _m(hogar, roles["admin"])
    r = cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/miembros/{m.pk}/")
    assert r.status_code == 409 and r.json()["type"] == "ultimo_administrador"
    # Si nombra antes a otro admin, ya puede irse.
    otro = _m(hogar, roles["miembro"])
    cliente(roles["admin"]).patch(f"{URL}{hogar.pk}/miembros/{otro.pk}/", {"rol": "admin"})
    assert cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/miembros/{m.pk}/").status_code == 204


def test_ajeno_no_ve_ni_borra(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    m = _m(hogar, roles["lector"])
    assert cliente(roles["ajeno"]).delete(f"{URL}{hogar.pk}/miembros/{m.pk}/").status_code == 404


@pytest.fixture
def invitacion(hogar_con_roles):
    hogar, roles = hogar_con_roles
    return Invitacion.objects.create(hogar=hogar, email="pendiente@example.com", invitado_por=roles["admin"])


@pytest.mark.parametrize("rol, esperado", [("admin", 204), ("miembro", 403), ("lector", 403), ("ajeno", 404)])
def test_anular_invitacion_solo_admin(cliente, hogar_con_roles, invitacion, rol, esperado):
    hogar, roles = hogar_con_roles
    r = cliente(roles[rol]).delete(f"{URL}{hogar.pk}/invitaciones/{invitacion.pk}/")
    assert r.status_code == esperado
    assert Invitacion.objects.filter(pk=invitacion.pk).exists() == (esperado != 204)


def test_invitacion_anulada_ya_no_se_puede_aceptar(cliente, hogar_con_roles, invitacion):
    from conftest import UsuarioFactory

    hogar, roles = hogar_con_roles
    cliente(roles["admin"]).delete(f"{URL}{hogar.pk}/invitaciones/{invitacion.pk}/")
    invitado = UsuarioFactory(email="pendiente@example.com")
    r = cliente(invitado).post(f"/api/v1/invitaciones/{invitacion.token}/aceptar/")
    assert r.status_code == 400 and r.json()["type"] == "invitacion_no_valida"


def test_no_se_anulan_aceptadas_ni_de_otro_hogar(cliente, hogar_con_roles, invitacion):
    from django.utils import timezone

    from conftest import HogarFactory

    hogar, roles = hogar_con_roles
    invitacion.aceptada = timezone.now()
    invitacion.save()
    ajena = Invitacion.objects.create(hogar=HogarFactory(), email="x@example.com")
    admin = cliente(roles["admin"])
    assert admin.delete(f"{URL}{hogar.pk}/invitaciones/{invitacion.pk}/").status_code == 404
    assert admin.delete(f"{URL}{hogar.pk}/invitaciones/{ajena.pk}/").status_code == 404
    assert admin.get(f"{URL}{hogar.pk}/invitaciones/").json() == []
```

```console
$ uv run pytest hogares
… passed (0 failed)
```

**4.** `uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn` termina sin avisos gracias a los `if self.es_esquema()` de los *querysets*. Si quitas el de `InvitacionesViewSet`, drf-spectacular intenta resolver `self.hogar` sin usuario y avisa. Regenera también los tipos del frontend (`npx openapi-typescript@7 ../backend/schema.yml -o src/app/core/api/esquema.ts`, módulo 80): el CI compara ambos con `git diff --exit-code`.

</details>
