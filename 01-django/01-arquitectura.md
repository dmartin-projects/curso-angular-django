# 01 · Arquitectura de Django y ciclo de una *request*

> **Objetivo:** entender qué pasa desde que llega una *request* HTTP hasta que Django responde, organizar un proyecto como en una empresa (*settings* por entorno, *environment variables*, *apps*) y dejar creado el esqueleto de la práctica.
>
> **Documentación oficial:** [Cómo procesa Django una request](https://docs.djangoproject.com/en/6.1/topics/http/urls/#how-django-processes-a-request) · [Settings](https://docs.djangoproject.com/en/6.1/topics/settings/) · [Applications](https://docs.djangoproject.com/en/6.1/ref/applications/) · [Usuario personalizado al empezar un proyecto](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#using-a-custom-user-model-when-starting-a-project)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está el mapa de por dónde pasa una *request* y por qué se organiza así un proyecto. El resto del módulo es el detalle y los comandos.

### El problema, con un ejemplo que ya conoces

Tu primera semana con un proyecto Django. Escribes una *view* de cinco líneas y te pasan tres cosas que no entiendes:

1. **Haces un `POST` y te devuelve `403 CSRF verification failed`.** Tu *view* ni siquiera se ha ejecutado. ¿Quién ha contestado?
2. **En tu *view* usas `request.user` y funciona**, pero no lo has creado tú. ¿De dónde sale?
3. **Subes el proyecto y el `settings.py` lleva la contraseña de la base de datos de tu portátil, `DEBUG = True` y la `SECRET_KEY`**. Ahora están en GitHub, y en producción cualquier error enseña tu código al mundo.

Las dos primeras tienen la misma respuesta: **antes y después de tu *view* hay una cadena de capas, el *middleware***, que añade cosas a la *request* (`request.session`, `request.user`) y puede contestar por su cuenta (el 403). La tercera se resuelve con ***settings* por entorno** y ***environment variables***: el código es el mismo en todas partes y lo que cambia viene de fuera.

### La idea en una imagen

![El ciclo de una request: el middleware envuelve a la view como capas de cebolla](img/01-ciclo.svg)

- **Django no es un servidor web.** Un servidor (gunicorn, uvicorn; en desarrollo, `runserver`) recibe los bytes HTTP y se los pasa a Django por una interfaz estándar: ***WSGI*** (*Web Server Gateway Interface*, síncrona) o ***ASGI*** (*Asynchronous Server Gateway Interface*, asíncrona, para WebSockets).
- El *handler* convierte esos bytes en un objeto **`HttpRequest`**, y la *request* atraviesa el ***middleware*** de fuera hacia dentro, en el orden de la lista `MIDDLEWARE`.
- El ***URL resolver*** busca qué *view* corresponde a la ruta. Si ninguna coincide: 404.
- **Una *view* es una función que recibe un `HttpRequest` y devuelve un `HttpResponse`.** Todo lo demás (*templates*, ORM, DRF) son ayudas para construir esa *response*.
- La *response* sale por las mismas capas **en orden inverso**. Cualquier capa puede **cortar el camino** y responder ella (el 403 de CSRF).

Piénsalo como **el control de un aeropuerto**. Antes de llegar a la puerta de embarque (tu *view*) pasas por seguridad, por el control de pasaportes y por la tarjeta de embarque, siempre en el mismo orden. Cada control añade un sello (`request.session`, `request.user`) o te para (403). A la vuelta pasas por los mismos controles, en orden inverso.

Y la configuración:

![Settings por entorno: base.py, dev/test/prod y las environment variables](img/01-settings.svg)

| | *Project* (`config/`) | *App* (`catalogo/`, `prestamos/`…) |
|---|---|---|
| Qué es | La configuración global: *settings*, URLs raíz, WSGI/ASGI | Un paquete con **una** responsabilidad de negocio: *models*, *views*, URLs, *admin*, *tests* |
| Cuántos hay | Uno | Varios (uno por "subdominio" que expliques en una frase) |
| Se activa con | `DJANGO_SETTINGS_MODULE` | Su nombre en `INSTALLED_APPS` |

### Pruébalo: el *middleware* en acción

Un Django entero en un archivo: un *middleware* propio que imprime lo que entra y lo que sale, una *view* y tres *requests* con el cliente de *tests*.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-ciclo/`, fuera de la biblioteca. Crea ahí `ciclo.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python ciclo.py
```

```python
# ciclo.py
import django
from django.conf import settings
from django.http import HttpResponse
from django.urls import path


def registro(get_response):            # un middleware: envuelve TODO lo que hay debajo
    def middleware(request):
        print(f"→ entra {request.method} {request.path}")
        response = get_response(request)
        print(f"← sale  {response.status_code}")
        return response
    return middleware


def hola(request):                     # la view: recibe HttpRequest, devuelve HttpResponse
    print(f"   view: user={request.user}")
    return HttpResponse("hola")


settings.configure(
    DEBUG=True, SECRET_KEY="demo", ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"],
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    MIDDLEWARE=[
        f"{__name__}.registro",
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.middleware.csrf.CsrfViewMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
    ],
)
django.setup()
urlpatterns = [path("hola/", hola)]

from django.test import Client  # noqa: E402

c = Client(enforce_csrf_checks=True)
c.get("/hola/")
c.post("/hola/")                       # sin token CSRF
c.get("/adios/")                       # ninguna URL coincide
```

```text
→ entra GET /hola/
   view: user=AnonymousUser
← sale  200
→ entra POST /hola/
Forbidden (CSRF cookie not set.): /hola/
← sale  403
→ entra GET /adios/
← sale  404
Not Found: /adios/
```

Lo que tienes que ver:

- **En el `POST` la *view* no se ejecuta** (no hay línea `view:`): `CsrfViewMiddleware` contestó 403 por su cuenta. Y aun así, la *response* salió por `registro`: todas las capas exteriores la ven.
- **`request.user` existe sin que lo crees.** Lo pone `AuthenticationMiddleware`. Borra esa línea de `MIDDLEWARE` y el `GET` falla con `AttributeError: 'WSGIRequest' object has no attribute 'user'`.
- **En `/adios/` tampoco hay *view***: el *URL resolver* no encontró ninguna y Django respondió 404 (`Not Found: /adios/`, que aparece en el *log*).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| WSGI / ASGI (`wsgi.py`, `asgi.py`) | Conectar Django con un servidor de producción | Producción con `runserver`: un solo proceso, sin seguridad ni rendimiento |
| Lista `MIDDLEWARE` (y su orden) | Lo que se hace en **todas** las *requests*: *session*, CSRF, *authentication* | Sin `AuthenticationMiddleware`, no hay `request.user`; en mal orden, capas que dependen de otra fallan |
| `ROOT_URLCONF` | Saber qué *view* atiende cada ruta | Todo es 404 |
| *Settings* por entorno (`base`/`dev`/`test`/`prod`) | Un código, varias configuraciones | Un `settings.py` lleno de `if DEBUG:`, o `DEBUG = True` en producción |
| `.env` + `django-environ` | Secretos y valores por máquina fuera del código | La `SECRET_KEY` y las contraseñas en Git |
| `INSTALLED_APPS` | Que Django encuentre los *models*, *migrations*, *templates* y *admin* de cada *app* | La *app* existe, pero sus tablas no se crean nunca |
| Usuario personalizado (`AUTH_USER_MODEL`) | Poder cambiar el usuario sin rehacer la base de datos | Querer *login* por email con datos ya en producción: la *migration* más dolorosa |
| `AppConfig.ready()` | Código de arranque (registrar *signals*) | *Signals* que nunca se conectan |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca** (el código de referencia, en `code_base/1.biblioteca-practica/`; tu copia es `biblioteca/`): `backend/config/settings/` con `base.py`, `dev.py`, `test.py` y `prod.py`, el `.env.example` y las *apps* `usuarios`, `catalogo` y `prestamos`, exactamente como las crea este módulo.
- **Gastos, `backend/config/settings/`** (módulo 71): los mismos cuatro, más `e2e.py` (*tests* de Playwright, módulo 82) y `build.py` (para construir la *image* de Docker sin secretos, módulo 64). Mismo *pattern*: `from .base import *` y sobrescribir.
- **Gastos, `usuarios/models.py`** (módulo 71): el usuario personalizado se identifica por email (`USERNAME_FIELD = "email"`). Es justo el cambio que, sin un usuario personalizado desde el principio, sería una pesadilla.
- **Gastos, `MIDDLEWARE` en `base.py`**: los de este módulo más WhiteNoise (sirve los estáticos), `LocaleMiddleware` (idioma, módulo 28) y uno propio que pone un *request id* en los *logs* (módulo 30).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Una <i>request</i> <code>POST</code> sin token CSRF. ¿Se ejecuta tu <i>view</i>? ¿Quién responde?</summary>

No. Responde `CsrfViewMiddleware` con un 403, antes de llegar a la *view*. La *response* sale igualmente por las capas de *middleware* exteriores.
</details>

<details>
<summary>2. ¿Diferencia entre WSGI y ASGI? ¿Cuándo necesitas ASGI?</summary>

Las dos son la interfaz entre el servidor y Django. WSGI es síncrona: un *worker* atiende una *request* de principio a fin. ASGI es asíncrona: permite *views* `async` y conexiones largas. La necesitas para WebSockets (Channels, módulo 25) o para muchas conexiones que pasan el tiempo esperando.
</details>

<details>
<summary>3. Tu compañero tiene PostgreSQL en otro puerto y otra contraseña. ¿Qué cambia en el código?</summary>

Nada. Cambia su `.env` (`DATABASE_URL=...`), que no está en Git. `base.py` lo lee con `env.db("DATABASE_URL")`. En producción la variable la pone el sistema (Docker, el *orchestrator*), no un archivo.
</details>

<details>
<summary>4. ¿Por qué crear un usuario personalizado el primer día, aunque sea idéntico al de Django?</summary>

Porque `AUTH_USER_MODEL` no se puede cambiar cómodamente cuando ya hay tablas y datos: todas las *foreign keys* a usuario y las *migrations* dependen de él. Con tu propia clase desde el principio, añadir campos o cambiar a *login* por email es una *migration* normal.
</details>

> **Ahora sí, el detalle.** El ciclo de la *request* capa a capa (§1), *project* y *apps* (§2), *settings* por entorno con `.env` (§3), crear las *apps* y `AppConfig` (§4), el usuario personalizado (§5), las primeras *migrations* y comandos (§6) y las URLs raíz (§7).

---

## 🏗️ En tu biblioteca

> El Pruébalo de arriba era un laboratorio aparte. **Desde aquí, lo que escribes va en tu proyecto:** `biblioteca/backend/`, con la terminal de VS Code dentro del contenedor (`cd /workspace/backend`). Este módulo convierte el `config/settings.py` de `startproject` en *settings* por entorno y crea las tres *apps* con el usuario personalizado.
>
> **Qué copiar y qué no.** Los bloques de código que empiezan con su ruta (`# catalogo/views.py`) van a ese archivo de tu biblioteca. Si la ruta dice *provisional* u *opcional*, es para probarlo y puedes quitarlo después. Los bloques sin ruta son ejemplos para entender la idea: no los copies.

| Paso | Qué haces | Archivos | Dónde |
|---|---|---|---|
| 1 | Partir `settings.py` en un paquete con un archivo por entorno | `config/settings/__init__.py`, `base.py`, `dev.py`, `test.py`, `prod.py`; borras `config/settings.py` | §3 |
| 2 | Crear los secretos y su plantilla | `.env` y `.env.example` (al lado de `manage.py`) | §3 |
| 3 | Elegir el entorno por defecto | `manage.py`, `config/wsgi.py`, `config/asgi.py`, `pyproject.toml` | §3, «Elegir el entorno» |
| 4 | Crear las *apps* | `usuarios/`, `catalogo/`, `prestamos/` (`django-admin startapp`); `catalogo/apps.py` | §4 |
| 5 | El usuario personalizado | `usuarios/models.py`, `usuarios/admin.py` | §5 |
| 6 | Primeras *migrations* y superusuario | `usuarios/migrations/0001_initial.py` | §6 |
| 7 | Las URLs raíz | `config/urls.py` | §7 |
| 8 | El ejercicio, que deja el proyecto listo | — | 🏋️ Ejercicio |

**Al terminar, comprueba:**

```bash
uv run python manage.py check            # System check identified no issues (0 silenced).
uv run python manage.py runserver 0.0.0.0:8000
# http://localhost:8000/admin → entras con tu superusuario
```

> **Si te pierdes:** el código de referencia está en `code_base/1.biblioteca-practica/backend/`. Los módulos 01-05 comparten su primer *commit* (`git log` → «hasta 05»): ahí ves cómo queda todo al terminar el 05.

---

## 1. El ciclo de una *request*

```
Navegador / Angular
      │  GET /api/libros/?page=2
      ▼
Servidor web (nginx)            ← sirve estáticos, TLS, reparte carga
      │
      ▼
Servidor de aplicación          ← gunicorn (WSGI) o uvicorn/daphne (ASGI)
      │  convierte la petición HTTP en un objeto Python
      ▼
Handler de Django (WSGIHandler / ASGIHandler)
      │  crea el HttpRequest
      ▼
Middleware (de arriba abajo)    ← sesiones, CSRF, autenticación, seguridad…
      │
      ▼
URL resolver (ROOT_URLCONF)     ← busca qué vista corresponde a la ruta
      │
      ▼
Vista                           ← tu código: lee request, usa el ORM, devuelve HttpResponse
      │
      ▼
Middleware (de abajo arriba)    ← puede modificar la respuesta
      │
      ▼
Servidor de aplicación → nginx → cliente
```

Puntos clave:

- **Django no es un servidor web.** `runserver` es un servidor de desarrollo; en producción usarás gunicorn/uvicorn detrás de nginx (módulos 64-65).
- **WSGI** (`config/wsgi.py`) es la interfaz síncrona clásica: un *thread* atiende una *request* de principio a fin.
- **ASGI** (`config/asgi.py`) es la interfaz asíncrona: permite *views* `async`, WebSockets (Channels) y conexiones largas. La veremos en los módulos 24 y 25.
- **El *middleware* envuelve a la *view* como capas de una cebolla**: lo que entra pasa por todas las capas en orden, y la *response* vuelve en orden inverso (módulo 16).
- **Una *view* es una función (o clase) que recibe un `HttpRequest` y devuelve un `HttpResponse`.** Todo lo demás (*templates*, ORM, DRF) es ayuda para construir esa *response*.

---

## 2. *Project* y *apps*

- El **proyecto** (*project*) es la configuración global: *settings*, URLs raíz, WSGI/ASGI. En nuestra práctica es el paquete `config/`.
- Una **app** es un paquete Python con una responsabilidad de negocio: *models*, *views*, URLs, *admin*, *tests*… Se registra en `INSTALLED_APPS`.

Regla para decidir apps: **una app por "subdominio" de negocio que podrías explicar en una frase.** Para la biblioteca:

| App | Responsabilidad |
|---|---|
| `usuarios` | Usuario personalizado, perfiles de socio |
| `catalogo` | Autores, géneros, libros, ejemplares |
| `prestamos` | Préstamos, devoluciones, multas |

> ❌ Ni una sola app gigante con todo, ni una app por *model*. Ambos extremos complican las *dependencies*.

---

## 3. Settings por entorno

Un único `settings.py` con `if DEBUG:` acaba siendo inmanejable. El *pattern* habitual es un **paquete** de *settings*:

```
config/
├── settings/
│   ├── __init__.py
│   ├── base.py      ← común a todos los entornos
│   ├── dev.py       ← desarrollo local
│   ├── test.py      ← tests
│   └── prod.py      ← producción
├── urls.py
├── asgi.py
└── wsgi.py
```

Y **ningún secreto en el código**: todo lo sensible o que cambia entre entornos va en ***environment variables***. Usaremos `django-environ` para leerlas con tipos.

> 📁 **Dónde y en qué orden** (todo en `backend/`):
> 1. Crea la carpeta `config/settings/` con un `__init__.py` vacío y **borra `config/settings.py`**: un archivo y un paquete con el mismo nombre no pueden convivir.
> 2. Crea `.env` y `.env.example` en `backend/`, al lado de `manage.py` (es donde los busca `BASE_DIR / ".env"`).
> 3. Escribe `base.py`, `dev.py`, `test.py` y `prod.py` dentro de `config/settings/`.
> 4. Cambia `manage.py`, `wsgi.py` y `asgi.py` ("Elegir el entorno").
> 5. Genera una `SECRET_KEY` (al final de esta sección) y pégala en `DJANGO_SECRET_KEY` de `.env`.
>
> El punto de comprobación llega al final de §5, cuando existan las apps y el usuario personalizado al que apunta `AUTH_USER_MODEL`.

### `.env` (no se sube a Git)

```dotenv
DJANGO_SECRET_KEY=cambia-esto-por-una-clave-larga-y-aleatoria
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DATABASE_URL=postgres://biblioteca:biblioteca@localhost:5432/biblioteca
```

Y un `.env.example` (sí se sube) con las mismas claves y valores de ejemplo, para que cualquier compañero sepa qué variables hacen falta.

### `config/settings/base.py`

```python
# config/settings/base.py
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent   # .../backend

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")   # en producción las variables vienen del sistema, no del archivo

SECRET_KEY = env("DJANGO_SECRET_KEY")   # sin default: si falta, Django no arranca
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
THIRD_PARTY_APPS: list[str] = []
LOCAL_APPS = [
    "usuarios",
    "catalogo",
    "prestamos",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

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

DATABASES = {
    "default": env.db("DATABASE_URL"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)  # segundos que vive una conexión; con 0 (el valor de Django) se abre y se cierra una por request
# comprueba la conexión antes de reutilizarla: sin esto, tras un reinicio de PostgreSQL la primera
# petición de cada worker falla con OperationalError
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

AUTH_USER_MODEL = "usuarios.Usuario"   # ⚠️ ver sección 5

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-es"
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True          # guarda las fechas en UTC y convierte al mostrarlas

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Desde Django 6.0 el valor por defecto ya es BigAutoField; no hace falta declararlo.
```

Dos cosas de `django-environ` que hay que saber leer:

- **`env("X")` sin `default`** lanza `ImproperlyConfigured: Set the X environment variable` si la variable no existe. Es lo que quieres para la `SECRET_KEY`: mejor no arrancar que arrancar sin clave.
- **`env.db("DATABASE_URL")`** convierte la URL en el diccionario que espera `DATABASES`. Con la del `.env`:

```python
{"ENGINE": "django.db.backends.postgresql", "NAME": "biblioteca", "USER": "biblioteca",
 "PASSWORD": "biblioteca", "HOST": "localhost", "PORT": 5432}
```

> 🔗 **`CONN_MAX_AGE` no es la única forma de reutilizar conexiones.** Con un servidor ASGI y carga, cada hilo se queda su conexión abierta y PostgreSQL se queda sin plazas ("too many clients"); ahí va el ***connection pool* de psycopg 3** (`"OPTIONS": {"pool": {...}}`, desde Django 5.1). Se explica en el módulo 09 §10, se mide en el 83 y se configura en producción en el 67.

### `config/settings/dev.py`

```python
# config/settings/dev.py
from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Herramientas de desarrollo que nunca deben llegar a producción
INSTALLED_APPS += []  # noqa: F405  (django-debug-toolbar en el módulo 30)
```

`dev.py` fija `DEBUG` y `ALLOWED_HOSTS` **después** de que `base.py` los haya leído del `.env`, así que en desarrollo gana el archivo. El orden es siempre el mismo: *environment variable* (o `.env`) → `base.py` → el archivo del entorno, que pisa lo que quiera. Quién decide cada valor:

| Ajuste | `dev` | `test` | `prod` |
|---|---|---|---|
| `DEBUG` | `True`, fijo en `dev.py` | `False`: el *test runner* lo fuerza, diga lo que diga el `.env` | `False`, fijo en `prod.py` |
| `ALLOWED_HOSTS` | Fijo en `dev.py` | `DJANGO_ALLOWED_HOSTS` (el *test client* usa `testserver`, que Django admite siempre en tests) | `DJANGO_ALLOWED_HOSTS` |
| `SECRET_KEY` | `DJANGO_SECRET_KEY` | `DJANGO_SECRET_KEY` | `DJANGO_SECRET_KEY` |
| `DATABASES` | `DATABASE_URL` | `DATABASE_URL` (los tests crean `test_biblioteca` a su lado) | `DATABASE_URL` |

Por eso `DJANGO_DEBUG` y `DJANGO_ALLOWED_HOSTS` están en el `.env` aunque `dev.py` los pise: son las que leerá producción, y el `.env.example` documenta qué variables existen.

### `config/settings/test.py`

```python
# config/settings/test.py
from .base import *  # noqa: F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # el hasher normal es lento a propósito; los tests crean cientos de usuarios
```

### `config/settings/prod.py`

```python
# config/settings/prod.py
from .base import *  # noqa: F403

DEBUG = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # nginx termina TLS y avisa a Django con esta header
SESSION_COOKIE_SECURE = True  # la cookie de sesión solo viaja por HTTPS
CSRF_COOKIE_SECURE = True  # y la de CSRF, igual
# El resto de ajustes de seguridad, en el módulo 29
```

### Elegir el entorno

Django lee la variable `DJANGO_SETTINGS_MODULE`. Cambia el valor por defecto en `manage.py` (desarrollo) y en `wsgi.py`/`asgi.py` (producción):

```python
# manage.py
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

# config/wsgi.py y config/asgi.py
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")
```

En producción se fija explícitamente con la *environment variable*, así que el valor por defecto da igual. Para los tests, en `pyproject.toml`:

```toml
# pyproject.toml (añadido)
[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "config.settings.test"
```

Borra el `config/settings.py` original y genera una `SECRET_KEY` de verdad:

```bash
uv run python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

---

## 4. Crear las apps

```bash
uv run django-admin startapp usuarios
uv run django-admin startapp catalogo
uv run django-admin startapp prestamos
```

> ⚠️ Con `django-admin`, no con `manage.py`: `manage.py` carga los *settings*, y `base.py` ya lista `usuarios`, `catalogo` y `prestamos` en `INSTALLED_APPS`. Como aún no existen, `manage.py startapp` falla con `ModuleNotFoundError: No module named 'usuarios'`. `django-admin startapp` solo copia el *template* de la app, sin cargar nada. (La alternativa es crear las apps **antes** de escribir `LOCAL_APPS`.)

Cada app queda así:

```
catalogo/
├── __init__.py
├── admin.py        ← registro en el admin
├── apps.py         ← AppConfig: configuración y punto de arranque de la app
├── migrations/     ← historial de cambios del esquema
├── models.py
├── tests.py        ← lo cambiaremos por una carpeta tests/
└── views.py
```

### `AppConfig` y `ready()`

```python
# catalogo/apps.py
from django.apps import AppConfig

class CatalogoConfig(AppConfig):
    name = "catalogo"
    verbose_name = "Catálogo"

    def ready(self):
        # Se ejecuta una vez cuando Django ha cargado todas las apps.
        # Aquí se registran las signals (módulo 15). Descoméntalo cuando exista signals.py:
        # from . import signals  # noqa: F401
        pass
```

> ⚠️ En `ready()` no hagas *queries* a la base de datos: se ejecuta también en `migrate`, en los tests y antes de que existan las tablas.

---

## 5. Usuario personalizado desde el minuto cero

La documentación oficial lo recomienda expresamente: **crea tu propio *user model* al empezar el proyecto, aunque sea idéntico al de Django.** Cambiarlo después, con datos y *migrations* existentes, es de las *migrations* más dolorosas que hay.

```python
# usuarios/models.py
from django.contrib.auth.models import AbstractUser

class Usuario(AbstractUser):
    """Usuario del sistema. De momento igual que el de Django; lo ampliaremos en el módulo 12."""
    pass
```

```python
# usuarios/admin.py
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Usuario

admin.site.register(Usuario, UserAdmin)
```

Y en `base.py` ya tienes `AUTH_USER_MODEL = "usuarios.Usuario"`.

> 💡 Para las relaciones, nunca importes `Usuario` directamente: usa `settings.AUTH_USER_MODEL` en los *models*. En código reutilizable (una *app* que otros proyectos instalan), `get_user_model()` en el resto, para no depender de qué clase concreta es el usuario. Dentro de tu propio proyecto puedes importar `Usuario` en *services* y tests, y es lo que hace la biblioteca (`from usuarios.models import Usuario`).
>
> ```python
> socio = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)   # la cadena "usuarios.Usuario"
> Usuario = get_user_model()   # la clase, en views, services y tests
> ```

Punto de comprobación de §3 a §5, desde `backend/`:

```bash
uv run python manage.py check
# System check identified no issues (0 silenced).
```

---

## 6. Primeras *migrations* y comandos esenciales

PostgreSQL ya está arrancado con el contenedor de desarrollo (si no, `docker compose up -d db` en una terminal del Mac: dentro del contenedor no hay Docker). En la terminal de VS Code, desde `backend/`:

```bash
uv run python manage.py makemigrations usuarios
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver 0.0.0.0:8000
# http://localhost:8000/admin en el navegador del Mac
```

| Comando | Para qué |
|---|---|
| `check` | Revisa la configuración y los *models* (`check --deploy` para producción) |
| `makemigrations` / `migrate` | Generar y aplicar cambios de esquema |
| `showmigrations` / `sqlmigrate app 0001` | Ver el estado y el SQL de una *migration* |
| `shell` | Consola con Django cargado (desde 5.2 importa los *models* automáticamente) |
| `dbshell` | Consola de la base de datos |
| `createsuperuser` | Crear un administrador |
| `diffsettings` | Ver qué settings difieren de los valores por defecto |

---

## 7. URLs raíz

```python
# config/urls.py
from django.contrib import admin
from django.urls import include, path  # noqa: F401  (include, en el módulo 02)

urlpatterns = [
    path("admin/", admin.site.urls),
    # path("catalogo/", include("catalogo.urls")),   # descoméntalo en el módulo 02, cuando exista catalogo/urls.py
]
```

---

## ❌ Errores típicos

- Subir `.env` o la `SECRET_KEY` a Git.
- `DEBUG = True` en producción: expone código, settings y SQL en las páginas de error.
- Empezar con el `User` de Django y querer cambiarlo cuando ya hay datos.
- Importar *models* de otra app a nivel de módulo en `apps.py` o `__init__.py` (error `AppRegistryNotReady`).
- Una única app "core" con todo dentro.

---

## 🏋️ Ejercicio

1. Deja el proyecto de práctica con settings por entorno, `.env`, `.env.example` y las tres apps.
2. Comprueba que `.env.example` tiene las cuatro claves de `.env` (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL`), sin valores reales.
3. Ejecuta `uv run python manage.py check` y `uv run python manage.py check --deploy --settings=config.settings.prod`. Lee los avisos de la segunda: los resolveremos en el módulo 29.
4. Dibuja (en papel o en un `.md`) el recorrido de una *request* `GET /admin/` por las capas del apartado 1.

<details>
<summary>Pistas</summary>

- Si `check --deploy` avisa de la `SECRET_KEY` (`security.W009`), es que sigues con la de ejemplo, que es corta: en producción la misma variable tendrá una clave larga y aleatoria.
- Si `migrate` falla con `relation "usuarios_usuario" does not exist`, has migrado antes de crear el usuario personalizado: borra la base de datos (`docker compose down -v` en una terminal del Mac) y repite en orden.
</details>

---

## 🎤 Preguntas de entrevista

1. Describe el ciclo de una *request* en Django (*request lifecycle*).
2. ¿Diferencia entre WSGI y ASGI? ¿Cuándo necesitas ASGI?
3. ¿Por qué hay que crear un usuario personalizado al empezar?
4. ¿Cómo gestionas la configuración de distintos entornos?
5. ¿Qué es `AppConfig.ready()` y qué no debes hacer en él?
