# 83 · Proyecto: a producción en AWS

> **Objetivo:** llevar *Gastos* a Internet con todo lo de la Parte 4 aplicado **a este proyecto**: los *settings* de producción con lo que la app necesita de verdad, una *image* para todos los procesos de Python, Caddy con la SPA dentro y una política de *cache* que no rompa las actualizaciones, el `compose.prod.yaml` con sus siete procesos, el alta del personal **sin Django admin**, el *pipeline* de *release* con *rollback* automático y el primer *deployment* en una EC2 del plan gratuito de AWS. Y, antes de subir nada, **todo probado en local con la configuración de producción**: hay cuatro fallos que solo aparecen con la configuración de producción: la app sin estilos por la CSP, un WebSocket que se cierra cada 5 s, *chunks* mal cacheados y un *healthcheck* que nunca pasa. Cada uno tiene su ajuste en este módulo o en el suyo.
>
> **Módulos que se aplican:** 29 (*security*), 30 (*logs*), 60 (CSP), 61 (PWA), 64 (Docker), 65 (Caddy), 66 (CI/CD), 67 (puesta en producción), 68 (AWS con el plan gratuito).
>
> **Documentación oficial:** [Django: *deployment checklist*](https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/) · [Caddy: *matchers*](https://caddyserver.com/docs/caddyfile/matchers) · [Angular: opciones de optimización](https://angular.dev/reference/configs/workspace-config#optimization-configuration) · [Docker: `.dockerignore` por Dockerfile](https://docs.docker.com/build/concepts/context/#filename-and-location) · [GitHub: *deployment environments*](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) · [channels_redis #422: `socket_timeout` con redis-py 8](https://github.com/django/channels_redis/issues/422)

![La app servida por Caddy con HTTPS y la configuración de producción](img/83-produccion-local.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está el mapa de lo que se despliega y el porqué de cada ajuste, y el resto del módulo es la configuración completa.

### El problema, con un ejemplo que ya conoces

En tu máquina, Gastos funciona: uvicorn con `--reload`, `ng serve` con su *proxy*, `DEBUG = True`, sin HTTPS y sin CSP. Producción es **otra app**, aunque el código sea el mismo:

- **Otra forma de servir**: gunicorn con varios *workers* de uvicorn, no un solo uvicorn con `--reload`. La SPA ya no la sirve `ng serve`, sino Caddy, como archivos estáticos.
- **Otros ajustes**: sin `DEBUG`, con HTTPS obligatorio, una CSP estricta y secretos que no pueden tener valor por defecto.
- **Otros procesos**: la web, dos *workers* de Celery, Beat, el *worker* de `django.tasks` y las *migrations*, cada uno en su *container*, que tienen que arrancar **en orden**.
- **Usuarios que no recargan**: alguien tiene la app abierta desde ayer y publicas una versión nueva.

Cada diferencia es un sitio donde algo que "funciona" en desarrollo puede romperse. Por eso este módulo lo prueba todo en local con la configuración de producción **antes** de subir (§9): hay cinco fallos que solo aparecen ahí y que ningún test de los módulos anteriores puede ver: la app sin estilos por la CSP, un WebSocket que se cierra cada 5 s, *chunks* mal cacheados, el *hash* de la contraseña en la auditoría y un *healthcheck* que nunca pasa. Cada uno tiene su ajuste en este módulo o en el suyo.

### La idea en una imagen: qué corre en producción

![Gastos en producción: proxy con la SPA, una image de backend para seis procesos y los servicios](img/83-produccion.svg)

- **Dos *images* propias**: `gastos-proxy` (Caddy con la SPA ya compilada dentro) y `gastos-backend`. Se construyen en paralelo en el *release*.
- **Una *image*, seis procesos de Python** (el séptimo del *compose* es Caddy, con su propia *image*): `web`, `migrate`, `worker`, `worker-ocr`, `beat` y `tasks-worker` son el mismo código; solo cambia el `command`. Se construye una vez, y todos ejecutan **la misma versión**.
- **Solo el proxy publica puertos**: Caddy reenvía `/api`, `/ws` y `/health` a la web y sirve el resto (la SPA). Para el navegador es **un solo origen**, igual que con `proxy.conf.json` en desarrollo: sin CORS y con la *cookie* de *refresh* funcionando.
- **El orden de arranque lo marcan los *healthchecks***: `migrate` espera a la base de datos, la web espera a `migrate` y el proxy espera a que la web esté *healthy*. Si no, el primer arranque da 502.

Este módulo es el **ensayo general** de una obra de teatro: el mismo decorado, el mismo vestuario y las mismas luces que el día del estreno, pero sin público. Lo que falla en el ensayo (§9) no falla en el estreno.

| | Desarrollo | Producción |
|---|---|---|
| Servidor de Django | uvicorn con `--reload`, un proceso (ASGI) | gunicorn + `UvicornWorker` (ASGI) |
| La SPA | `ng serve`, en memoria, sin optimizar | `ng build`: archivos con *hash*, servidos por Caddy |
| HTTPS | No | Automático (Caddy pide el certificado) |
| Ajustes | `config.settings.dev`, valores por defecto cómodos | `config.settings.prod`: sin `DEBUG` y sin *defaults* para los secretos |
| *Headers* | Ninguna especial | HSTS, CSP, `Cache-Control` por tipo de archivo |
| Conexiones a PostgreSQL | Una por proceso, sin problema | Un *connection pool* en la web (ASGI + hilos agotan las conexiones) |

### La *cache* del navegador: lo más delicado de una SPA

Angular pone un ***hash*** del contenido en el nombre de cada archivo (`main-NLPK26ND.js`). Si cambia el contenido, cambia el nombre. Eso permite una regla muy agresiva: **lo que tiene *hash* se cachea un año; lo que dice qué *hash* cargar (`index.html`, `ngsw.json`) no se cachea nunca**.

![Las tres reglas de Cache-Control del Caddyfile](img/83-cache.svg)

### Pruébalo: las reglas del Caddyfile, en Python

No hace falta Docker: estas son las mismas tres reglas del Caddyfile de Gastos, con su misma *regex*.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/83-cache-spa/`, fuera de Gastos. Crea ahí `cache_spa.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
python3 cache_spa.py
```

```python
# cache_spa.py — las reglas de caché del Caddyfile de Gastos, en Python
import re

DIST = {"index.html", "main-NLPK26ND.js", "chunk-9nkvBYMH.js", "chunk-BAK_5sRo.js", "ngsw.json"}  # lo que hay en la imagen
CON_HASH = re.compile(r"-[0-9A-Za-z_-]{8}\.(js|css|woff2?)$")   # la del Caddyfile de Gastos
# CON_HASH = re.compile(r"-[0-9A-Z]{8,}\.(js|css|woff2?)$")    # otra regex: solo mayúsculas y números


def caddy(ruta):
    archivo = ruta.lstrip("/")
    if CON_HASH.search(ruta) and archivo in DIST:
        return 200, archivo, "public, max-age=31536000, immutable"
    if CON_HASH.search(ruta):
        return 404, "-", "-"                       # un chunk de la versión anterior: NUNCA index.html
    servido = archivo if archivo in DIST else "index.html"   # try_files {path} /index.html
    return 200, servido, "no-cache"


for ruta in ["/main-NLPK26ND.js", "/chunk-9nkvBYMH.js", "/chunk-BAK_5sRo.js", "/chunk-OLDVER12.js",
             "/", "/hogares/3/tickets", "/ngsw.json"]:
    estado, servido, cache = caddy(ruta)
    print(f"{ruta:22} {estado}  {servido:18} {cache}")
```

```text
/main-NLPK26ND.js      200  main-NLPK26ND.js   public, max-age=31536000, immutable
/chunk-9nkvBYMH.js     200  chunk-9nkvBYMH.js  public, max-age=31536000, immutable
/chunk-BAK_5sRo.js     200  chunk-BAK_5sRo.js  public, max-age=31536000, immutable
/chunk-OLDVER12.js     404  -                  -
/                      200  index.html         no-cache
/hogares/3/tickets     200  index.html         no-cache
/ngsw.json             200  ngsw.json          no-cache
```

Lo que tienes que ver:

- **`/hogares/3/tickets` no existe como archivo**: es una *route* de Angular. Caddy responde con `index.html` y `no-cache`, y es el *router* de Angular el que pinta la pantalla. Así funcionan F5 y los enlaces profundos (*deep links*).
- **`/chunk-OLDVER12.js` da 404**: es lo que pide una pestaña abierta antes del *deployment*. Si recibiera `index.html` con un 200, el navegador intentaría ejecutar HTML como JavaScript y, con la regla de un año, **lo guardaría un año**.
- Rompe algo: cambia a la *regex* de la línea comentada, que solo admite mayúsculas y números. `chunk-9nkvBYMH.js` y `chunk-BAK_5sRo.js` pierden la *cache* larga, porque los nombres de Angular 22 llevan minúsculas y `_`. Es el fallo 3 de §9.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `FRONTEND_URL` e `IA_API_KEY` sin valor por defecto | Un ajuste olvidado impide **arrancar** | El primer correo sale con un enlace a `localhost` |
| `localhost` en `ALLOWED_HOSTS` | El *healthcheck* llama a la web desde dentro del *container* | `DisallowedHost`, la web nunca está *healthy* y el proxy no arranca |
| `DB_POOL_MAX` (*connection pool* de psycopg 3) | ASGI ejecuta cada *request* síncrona en un hilo con su conexión | `too many clients` en PostgreSQL con poca carga |
| Una *image* de *backend* para seis procesos | *Build once, run anywhere* | Seis *builds*, y procesos con versiones distintas del código |
| `healthcheck` + `depends_on: service_healthy` | El orden de arranque | El proxy reenvía a una web que aún aplica *migrations*: 502 |
| `immutable` para lo que tiene *hash*, `no-cache` para el resto | Rápido **y** actualizado | Usuarios atascados en la versión vieja, o descargando todo en cada visita |
| `autoCsp` + la CSP generada en el *build* (`infra/csp.mjs`) | El *critical CSS* de Angular mete un `<script>` *inline* que una CSP fija bloquea | La app sin estilos, solo en producción (o una CSP con `'unsafe-inline'`, que ya no protege) |
| `manage.py personal` | Dar acceso a Soporte sin Django admin | Tocar `is_staff` y los *groups* a mano en la base de datos |
| *Release* por *tag* + `desplegar.sh` con *rollback* | Desplegar es `git tag v1.2.0`, y volver atrás es automático | Una versión que no pasa la sonda se queda en producción |
| Probar `compose.prod.yaml` en local (§9) | Ver los fallos que solo existen con la configuración de producción | Los encuentran tus usuarios |

### Dónde encaja en Gastos

- **Antes**: la Parte 4 (módulos 64-68) explicó Docker, Caddy, el CI/CD y AWS en general; este módulo los aplica a Gastos. Del 82 viene el `ci.yml`, que tiene que estar en verde antes de publicar nada.
- **Archivos**: `backend/config/settings/prod.py`, `backend/Dockerfile`, `infra/Caddyfile` e `infra/proxy.Dockerfile`, `compose.prod.yaml`, `infra/desplegar.sh` e `infra/backup.sh`, `.github/workflows/release.yml` y el comando `core/management/commands/personal.py`.
- **Después**: es el final del proyecto. Las ampliaciones se montan sobre este *deployment*. El 84 añade *observability* con OpenTelemetry y el 85 un servicio FastAPI con Kafka, cada uno con sus *containers* en el *compose*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "¿Qué <code>Cache-Control</code> pones a <code>index.html</code> y a <code>main-NLPK26ND.js</code>?"</summary>

`main-NLPK26ND.js`: un año e `immutable`, porque su nombre cambia si cambia su contenido. `index.html`: `no-cache` (el navegador puede guardarlo, pero **revalida** siempre), porque es lo que dice qué nombres cargar. Si `index.html` se cacheara, el usuario no vería nunca la versión nueva.
</details>

<details>
<summary>2. Publicas una versión. Un usuario con la app abierta desde ayer navega a una pantalla nueva y su navegador pide <code>chunk-OLDVER12.js</code>, que ya no existe. ¿Qué debe responder el servidor?</summary>

Un 404. El *lazy loading* de esa *route* falla con un error limpio, que la app puede tratar (por ejemplo, recargando para coger la versión nueva). Si respondiera `index.html` con un 200, el navegador intentaría ejecutar HTML como JavaScript, y encima lo cachearía un año por la regla de los archivos con *hash*.
</details>

<details>
<summary>3. Todo funciona con <code>ng serve</code> y en los E2E, pero en producción la app sale sin estilos. ¿Por dónde empiezas?</summary>

Por lo que **solo existe en producción**: la CSP (el *header* de Caddy) y las optimizaciones del *build* de producción. La consola del navegador lo dice (*"Refused to execute inline script"*): el `<script>` del CSS crítico. Por eso la CSP del *header* se genera en el *build* con los *hashes* de `autoCsp`, y el *build* de producción se prueba detrás del proxy de producción (§4, §9).
</details>

<details>
<summary>4. ¿Por qué una sola <i>image</i> para la web y los <i>workers</i>, y no una por proceso?</summary>

Porque comparten el código: una *task* de Celery usa los mismos *models* y *services* que la API. Con una *image* se construye una vez y todos ejecutan **exactamente la misma versión**. Con varias, un *deployment* a medias podría dejar una web nueva con un *worker* viejo que no entiende las *tasks* nuevas.
</details>

> **Ahora sí, el detalle.** Qué cambia respecto a la Parte 4 (§1), los ajustes de producción (§2), la *image* del *backend* (§3), Caddy con la SPA, la *cache* y la CSP (§4), el `compose.prod.yaml` (§5), el personal sin Django admin (§6), el *release* con *rollback* y las copias (§7), el primer *deployment* paso a paso (§8), el ensayo en local y los cuatro fallos que solo se ven ahí (§9) y cómo operarlo (§10). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué cambia respecto a la Parte 4

Los módulos 64-68 explicaron cada pieza en general. Este proyecto tiene sus particularidades:

| Pieza | En general (módulos 64-68) | En *Gastos* | Por qué |
|---|---|---|---|
| *Proxy* | `/api`, `/admin`, `/ws`, `/static` | `/api`, `/ws`, `/health` | **No hay Django admin** (módulo 79); los pocos *static files* de Django (DRF, Swagger) los sirve WhiteNoise |
| *Image* del *proxy* | Copia los *static files* de la *image* del *backend* | Solo la SPA | Las dos *images* se construyen en paralelo, sin depender una de otra |
| Traducciones (*translations*) | `compilemessages` en el *build* | No hay `locale/` | `compilemessages` **falla** si no encuentra ninguna carpeta `locale` |
| *Application server* | gunicorn + uvicorn | Igual: uvicorn ya está (es el servidor de desarrollo, módulo 71); se **añaden** gunicorn y su *worker* | `uv add gunicorn uvicorn-worker` |
| Procesos | web, worker, beat | web, **worker** (*queue* `default`), **worker-ocr** (*queue* `ocr`), beat, **tasks-worker**, migrate | *Task routes* de Celery del módulo 71; `django.tasks` para los *emails* |
| Personal | `createsuperuser` + admin | `createsuperuser` + **`manage.py personal`** | Sin admin no hay pantalla para dar *permissions* |
| *Environment variables* obligatorias | Las de Django | + `FRONTEND_URL`, `IA_API_KEY` | Que falte una debe impedir **arrancar**, no aparecer en el primer correo con un enlace a `localhost` |

## 2. *Settings* de producción

```python
# config/settings/prod.py
"""Producción (módulo 83): lo del módulo 67, con lo propio de este proyecto."""

from .base import *  # noqa: F403

DEBUG = False
# + localhost: el healthcheck de Docker llama a http://localhost:8000/health/live/ desde dentro del contenedor
ALLOWED_HOSTS = [*env.list("DJANGO_ALLOWED_HOSTS"), "localhost"]
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS")
FRONTEND_URL = env("FRONTEND_URL")  # enlaces de los correos: sin valor por defecto, que no salgan a localhost

# ── HTTPS detrás del proxy (módulos 29 y 65) ──
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]  # las sondas de Docker hablan HTTP dentro de la red interna
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)  # súbelo a 1 año cuando todo funcione
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# La lista "preload" de los navegadores es casi irreversible: solo cuando HTTPS lleve meses funcionando bien
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS = ["security.W021"]  # decisión consciente, no un aviso olvidado
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
JWT_REFRESH_COOKIE["secure"] = True  # módulo 35

# ── Base de datos: pool en la web (ASGI) ──
# Con gunicorn + UvicornWorker cada petición síncrona corre en un hilo, y con CONN_MAX_AGE cada hilo se
# queda SU conexión abierta hasta 60 s: con carga, PostgreSQL responde "too many clients" (medido en el
# módulo 83: un 20 % de errores con 8 clientes). La documentación de Django lo dice: con ASGI, nada de
# conexiones persistentes; un pool. Solo en la web (DB_POOL_MAX en compose): los workers de Celery son
# procesos de un hilo, donde CONN_MAX_AGE va bien, y un pool (con su hilo) no se lleva bien con fork().
if POOL := env.int("DB_POOL_MAX", default=0):
    DATABASES["default"]["CONN_MAX_AGE"] = 0  # obligatorio con pool
    DATABASES["default"]["CONN_HEALTH_CHECKS"] = False
    DATABASES["default"]["OPTIONS"] = {
        **DATABASES["default"].get("OPTIONS", {}),
        "pool": {"min_size": 1, "max_size": POOL, "timeout": 10},  # si se agota, espera hasta 10 s
    }

# ── Archivos: S3 (módulo 68) con URLs firmadas ──
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("S3_BUCKET"),
            # En AWS (módulo 68), sin claves ni endpoint: boto3 usa el rol de la EC2 (credenciales temporales que
            # rota AWS; nada que filtrar). Las claves y el endpoint, solo para un S3 compatible de fuera (R2, MinIO).
            # Vacías = None: boto3 tomaría "" por una clave.
            "endpoint_url": env("S3_ENDPOINT_URL", default="") or None,
            "access_key": env("S3_ACCESS_KEY", default="") or None,
            "secret_key": env("S3_SECRET_KEY", default="") or None,
            "region_name": env("S3_REGION", default="eu-west-1"),  # R2 usa "auto"
            "signature_version": "s3v4",  # sin esto, en AWS las URLs firmadas salen con la firma v2 (obsoleta)
            "default_acl": None,
            "querystring_auth": True,  # los tickets y los extractos son privados
            "querystring_expire": 300,
            "file_overwrite": False,
        },
    },
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# ── Email (módulo 22) ──
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env("SMTP_HOST"),
            "port": env.int("SMTP_PORT", default=587),
            "username": env("SMTP_USER"),
            "password": env("SMTP_PASSWORD"),
            "use_tls": True,
            "timeout": 10,
        },
    },
}

# ── IA (módulo 74): sin clave no hay tickets; que falle al arrancar, no con el primer ticket ──
IA_API_KEY = env("IA_API_KEY")

# ── Logs en JSON (módulo 30) ──
LOGGING["handlers"]["consola"]["formatter"] = "json"

# ── DRF (módulos 32 y 36) ──
REST_FRAMEWORK["NUM_PROXIES"] = 1  # la IP real para el throttling llega en X-Forwarded-For (Caddy)
IP_NUM_PROXIES = 1  # y la del bloqueo de logins (django-axes, core/seguridad.py)
# El esquema y Swagger, solo para el personal (en desarrollo, abiertos)
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.IsAdminUser"]

# ── Sentry (módulo 30) ──
if dsn := env("SENTRY_DSN", default=""):
    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn,
        environment="produccion",
        release=env("VERSION", default=None),
        traces_sample_rate=0.1,
        # sin datos personales: es el comportamiento por defecto (send_default_pii está obsoleto)
    )
```

Sobre el `prod.py` del módulo 67:

- **`ALLOWED_HOSTS` + `localhost`**: el *healthcheck* de la *image* llama a `http://localhost:8000/health/live/` desde **dentro** del *container*. Con solo el dominio, Django responde 400 (`DisallowedHost`), Docker marca la web como `unhealthy` y el *proxy*, que espera `service_healthy`, **no arranca nunca**. `localhost` no es accesible desde fuera: Caddy solo reenvía las *requests* de `{$DOMINIO}`.
- **`NUM_PROXIES` e `IP_NUM_PROXIES` a 1**: detrás de Caddy, la IP real llega en `X-Forwarded-For`; sin ellos, el *throttling* y el bloqueo de *logins* contarían a todos los usuarios como la IP del *proxy*.
- **`SECURE_REDIRECT_EXEMPT`** para `/health/`: las sondas internas (*probes*) hablan HTTP; sin la excepción reciben un 301 a HTTPS.
- **`SECURE_HSTS_PRELOAD`**: `check --deploy` avisa (W021) si no está activado, y con `--fail-level WARNING` el CI falla. Activarlo a la ligera es peligroso (salir de la lista *preload* de los navegadores tarda meses), así que se silencia **ese** aviso de forma explícita y comentada mientras no se active.
- **El *OpenAPI schema* y Swagger, solo para el personal**: en desarrollo son públicos; en producción no hace falta enseñar el mapa de la API.
- **`IA_API_KEY` y `FRONTEND_URL` sin valor por defecto**: el *container* no arranca si faltan.
- **`DB_POOL_MAX` (*connection pool*, Django ≥ 5.1 + psycopg 3)**: la web es ASGI y cada *request* síncrona corre en un hilo (*thread*); con `CONN_MAX_AGE` cada hilo **se queda** su conexión y, con carga, PostgreSQL responde `too many clients` (medido en el ejercicio 3: un 20 % de `/health/ready/` en error con 8 clientes; con el pool, 0 % y la mediana de 130 a 50 ms). Se activa solo en la web desde el *compose*: los *workers* de Celery son de un hilo y un *pool* no se lleva bien con `fork()`.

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

```bash
# con las variables de producción (las del CI del módulo 66, o tu .env)
uv run python manage.py check --deploy --fail-level WARNING
# System check identified no issues (1 silenced).
```

## 3. La *image* del *backend*

```bash
cd backend
uv add gunicorn uvicorn-worker   # uvicorn[standard] (websockets y uvloop) ya está desde el módulo 71
```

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

Es la del módulo 64 con dos cambios: sin `gettext` ni `compilemessages` (no hay traducciones; si las añades, vuelven), y la nota de que **la misma *image*** ejecuta los seis procesos de Python: lo que cambia es el `command` de cada servicio en el *compose*.

## 4. El *proxy*: Caddy con la SPA dentro

```caddyfile
# infra/Caddyfile — el proxy del proyecto (módulos 65 y 83)
# DOMINIO, ACME_EMAIL y SECURE_HSTS_SECONDS llegan como variables de entorno del contenedor (compose.prod.yaml)
{
	email {$ACME_EMAIL}
}

{$DOMINIO} {
	encode zstd gzip
	# La CSP: la genera infra/csp.mjs en el build con los hashes de autoCsp (cambian con cada versión de index.html)
	import /etc/caddy/csp.caddy

	header {
		# El mismo valor que Django (SECURE_HSTS_SECONDS): esta cabecera escribe encima de la suya. Empieza en
		# una hora y se sube a un año cuando todo funcione (módulo 65)
		Strict-Transport-Security "max-age={$SECURE_HSTS_SECONDS:3600}; includeSubDomains"
		X-Content-Type-Options "nosniff"
		Referrer-Policy "same-origin"
		X-Frame-Options "DENY"
		Permissions-Policy "geolocation=(), microphone=()"
		-Server
	}

	# API, WebSockets y sondas → Django (no hay /admin: el backoffice está en la app, módulo 79)
	# X-Request-ID: el que manda Angular pasa tal cual (Django lo valida, o crea uno si falta o no es válido).
	@django path /api/* /ws/* /health/*
	handle @django {
		request_body {
			max_size 12MB # tickets de hasta 10 MB (módulo 74) + la envoltura multipart
		}
		reverse_proxy web:8000
	}

	# La SPA de Angular (y sus fuentes, en /fuentes)
	root * /srv/frontend

	# main-NLPK26ND.js, chunk-C-wDPNTR.js, roboto-latin-400-normal-LOX3CHMS.woff2: el nombre cambia con el contenido
	@conHash {
		path_regexp -[0-9A-Za-z_-]{8}\.(js|css|woff2?)$
		file
	}
	handle @conHash {
		header Cache-Control "public, max-age=31536000, immutable"
		file_server
	}
	# Uno con hash que no existe (un chunk de la versión anterior, pedido por una pestaña abierta antes del
	# despliegue): 404 de verdad, NUNCA index.html, o el navegador intentaría ejecutar HTML como JavaScript
	@hashPerdido path_regexp -[0-9A-Za-z_-]{8}\.(js|css|woff2?)$
	handle @hashPerdido {
		respond 404
	}

	# Todo lo demás (index.html, también cuando responde a /hogares/3/tickets; ngsw.json; el manifest…)
	# se revalida siempre: es lo que dice QUÉ versión cargar
	handle {
		header Cache-Control "no-cache"
		try_files {path} /index.html
		file_server
	}
}
```

La *cache* es lo más delicado de una SPA con *service worker*:

| *Request* | *Response* | `Cache-Control` | Por qué |
|---|---|---|---|
| `/main-NLPK26ND.js`, `/chunk-C-wDPNTR.js`, `/fuentes/…-LOX3CHMS.woff2` | El archivo | 1 año, `immutable` | El nombre cambia si cambia el contenido |
| `/chunk-ABCDEFGH.js` (ya no existe) | **404** | — | Una pestaña abierta antes de un *deployment* pide un *chunk* de la versión anterior: si recibiera `index.html`, el navegador intentaría ejecutar HTML como JavaScript y lo guardaría un año |
| `/`, `/hogares/3/tickets`, `/ngsw.json`, `/manifest.webmanifest`, `/icons/…` | El archivo o `index.html` | `no-cache` | Dicen **qué versión** cargar: deben revalidarse siempre |

> 🔎 **Dos detalles de *cache* que solo se ven con el *build* real.** El `no-cache` no puede limitarse a las *routes* `/` e `/index.html`: un enlace profundo (*deep link*) como `/hogares/3/tickets`, que también responde con `index.html`, saldría **sin** *header*, y el navegador podría guardarlo con su heurística. Y una *regex* como `-[0-9A-Z]{8,}` es de cuando los nombres de Angular solo llevaban mayúsculas y números: con Angular 22 los *chunks* se llaman `chunk-9nkvBYMH.js` o `chunk-BAK_5sRo.js` (minúsculas, `_` y `-`), y se quedarían **sin *cache***. Por eso el Caddyfile (el mismo del módulo 65) usa `-[0-9A-Za-z_-]{8}\.(js|css|woff2?)$`, el *matcher* `file` para distinguir "existe" de "no existe", y `no-cache` por defecto para todo lo demás.

### La CSP y el *critical CSS*

El *header* `Content-Security-Policy` es el del módulo 60 con una pieza más: los *hashes* de los *scripts* *inline* de `index.html`. El *build* de producción deja dos: el cargador de `main.js` y el que activa la hoja de estilos tras el *critical CSS*.

> 🔎 **El *critical CSS* de Angular necesita un `<script>` *inline*.** Con `inlineCritical` (activado por defecto en producción), el *build* incrusta en `index.html` el CSS "de la primera pantalla" y carga la hoja completa con `media="print"`, más un pequeño **`<script>` *inline*** que la cambia a `media="all"` al cargar. Una CSP fija sin ese *script* en `script-src` lo bloquea (*"Refused to execute inline script…"*), la hoja de estilos se queda en `print` y la app se ve rota: iconos convertidos en texto, la barra lateral sin maquetar, los títulos en Times. Nada de esto aparece con `ng serve` (no aplica esa optimización) ni en los E2E (no hay CSP): solo con el *build* de producción **detrás del *proxy* de producción**.

Hay tres salidas:

| Salida | Cómo | Pega |
|---|---|---|
| *Hash* a mano en `script-src` | copiar el `sha256-…` del *script* | cambia si Angular cambia el *script* |
| Sin *critical CSS* | `"inlineCritical": false` | se pierde ~9 % de FCP; el LCP no cambia (ejercicio 2) |
| **`autoCsp` + CSP generada en el *build*** (la de Gastos) | `"security": { "autoCsp": true }` (módulo 60) + `infra/csp.mjs` | `autoCsp` es experimental en Angular 22 |

`autoCsp` sigue siendo experimental (el esquema de `@angular/build` dice que será `true` por defecto "once we are out of experimental/preview phases"). Si cambia el formato del `<meta>`, `csp.mjs` falla en el *build* (no encuentra los *hashes*) en vez de publicar una CSP que rompa la app:

```json
// frontend/angular.json → projects.gastos.architect.build.configurations.production
"optimization": {
  "scripts": true,
  "styles": { "minify": true, "inlineCritical": true },
  "fonts": true
},
"security": { "autoCsp": true }
```

Con `autoCsp`, el *build* deja en `index.html` un `<meta http-equiv="Content-Security-Policy">` con el *hash* de cada *script* *inline* y `'strict-dynamic'`. Pero el *header* de Caddy **también** se aplica (el navegador exige las dos políticas a la vez), así que tiene que permitir esos mismos *hashes*. Como cambian con cada versión de `index.html`, no se escriben a mano en el Caddyfile: los saca del `index.html` recién construido un *script* de Node, en el *build* de la *image* del *proxy*:

```javascript
// infra/csp.mjs — genera la cabecera CSP de Caddy a partir del index.html del build (módulo 83)
// Con "autoCsp", Angular calcula el hash de cada <script> en línea de index.html (el cargador de main.js y el
// que activa la hoja de estilos tras el CSS crítico) y los pone en un <meta>. Una CSP en <meta> no basta:
// la cabecera del proxy también se aplica, y la política efectiva es la intersección de las dos.
// Uso: node infra/csp.mjs dist/gastos/browser/index.html > csp.caddy
import { readFileSync } from "node:fs";

const html = readFileSync(process.argv[2], "utf8");
const meta = html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/);
const scriptSrc = meta?.[1].match(/script-src ([^;]+)/)?.[1];
if (!scriptSrc?.includes("'sha256-")) {
  console.error("index.html sin CSP de autoCsp: ¿falta security.autoCsp en angular.json?");
  process.exit(1);
}
const politica = [
  "default-src 'self'",
  `script-src ${scriptSrc}`, // 'strict-dynamic' + hashes: lo que cargue el cargador hereda la confianza
  "worker-src 'self'", // el service worker no se rige por 'strict-dynamic'
  // Solo el origen del S3 (las URLs firmadas de los tickets), y no "https:": cualquier servidor HTTPS es el canal
  // típico para sacar datos si alguna vez se cuela HTML. Caddy lo rellena en cada petición desde el .env
  "img-src 'self' data: blob: {env.S3_PUBLIC_ORIGIN}",
  "style-src 'self' 'unsafe-inline'", // Angular Material y el CSS crítico usan estilos en línea
  "font-src 'self'",
  "connect-src 'self'", // incluye wss:// del mismo dominio
  "object-src 'none'",
  "base-uri 'self'",
  "frame-ancestors 'none'",
].join("; ");
console.log(`header Content-Security-Policy "${politica}"`);
```

El Caddyfile la importa (`import /etc/caddy/csp.caddy`, arriba) y la *image* la genera (abajo). El *deployment* no cambia: la CSP viaja dentro de la *image*, junto al `index.html` cuyos *hashes* contiene.

> 🔎 **Comprobado** con el *build* de producción detrás de Caddy 2.10 (`DOMINIO=localhost`): `caddy validate` da `Valid configuration`, el *header* empieza por `default-src 'self'; script-src 'strict-dynamic' 'sha256-…'`, la hoja de estilos (*stylesheet*) termina en `media="all"`, los títulos salen en Roboto y hay **cero** violaciones de CSP; un `<img onerror=…>` inyectado no se ejecuta. El *service worker* necesita `worker-src 'self'`: su *script* no se rige por `'strict-dynamic'`. Y un detalle para los tests: `page.waitForFunction("…")` de Playwright evalúa una **cadena**, y la propia CSP (sin `'unsafe-eval'`) lo bloquea; con `page.evaluate` de una función, no.

### La *image*

```dockerfile
# syntax=docker/dockerfile:1
# infra/proxy.Dockerfile — Caddy con la SPA dentro (contexto: la raíz del proyecto)
FROM node:24-alpine AS frontend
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
# infra/proxy.Dockerfile.dockerignore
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

El *build context* es la raíz del proyecto (necesita `frontend/` e `infra/`). Sin el `.dockerignore` específico (`<Dockerfile>.dockerignore`, que BuildKit busca junto al Dockerfile), Docker enviaría al *daemon* `backend/.venv` y `frontend/node_modules`: cientos de MB en cada *build*.

## 5. El *compose* de producción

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
    # SIGTERM: Celery termina la tarea en curso (warm shutdown). Docker espera 10 s antes de SIGKILL; con el
    # límite de las tareas (CELERY_TASK_TIME_LIMIT = 300 s), un despliegue no corta un ticket a medias
    # (ACKS_LATE lo repetiría: otra llamada a la IA)
    stop_grace_period: 5m
    command: ["celery", "-A", "config", "worker", "-l", "info", "-Q", "default", "-c", "2", "-n", "default@%h"]
    healthcheck:
      <<: *celery-ping
      test: ["CMD-SHELL", "celery -A config inspect ping -d default@$$HOSTNAME --timeout 10 || exit 1"]

  worker-ocr: # tickets: Tesseract + IA (cola "ocr"), uno a uno y reciclado cada 50
    <<: *backend
    depends_on: *tras-migrar
    # SIGTERM: Celery termina la tarea en curso (warm shutdown). Docker espera 10 s antes de SIGKILL; con el
    # límite de las tareas (CELERY_TASK_TIME_LIMIT = 300 s), un despliegue no corta un ticket a medias
    # (ACKS_LATE lo repetiría: otra llamada a la IA)
    stop_grace_period: 5m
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
      SECURE_HSTS_SECONDS: ${SECURE_HSTS_SECONDS:-3600} # el de Django: HSTS tiene un solo valor (módulo 83)
      S3_PUBLIC_ORIGIN: ${S3_PUBLIC_ORIGIN:?falta S3_PUBLIC_ORIGIN en .env} # img-src de la CSP (infra/csp.mjs)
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

Sobre el del módulo 64:

- **El *healthcheck* de la *image* solo sirve para la web.** Los seis procesos usan la misma *image*, y todos heredarían `curl localhost:8000`, que en un *worker* falla siempre: `docker compose ps` los mostraría `unhealthy` para siempre. Por eso el bloque común lo desactiva, la web lo vuelve a definir (contra `/health/ready/`, que comprueba BD y Redis) y los *workers* de Celery usan `inspect ping` **con su propio nombre** (`-n default@%h`, `-n ocr@%h`).
- **El *proxy* espera a que la web esté sana** (`service_healthy`): sin esto, en el primer arranque Caddy enviaría *requests* a una web que aún aplica *migrations* y respondería 502.
- **`DOMINIO` y `ACME_EMAIL`** llegan al Caddyfile como *environment variables*: la misma *image* sirve para cualquier dominio.
- **`caddyconfig`**, además de `caddydata` (dos *volumes*): Caddy guarda ahí su configuración activa.
- **443/udp**: HTTP/3, que Caddy activa solo.
- **`S3_PUBLIC_ORIGIN`**: el origen de las URLs firmadas, para el `img-src` de la CSP (§4). `:?` hace que `docker compose` se niegue a arrancar sin él: mejor que una CSP que bloquee las fotos de los tickets sin avisar.
- **`stop_grace_period: 5m` en los dos *workers***: al parar un contenedor, Docker manda SIGTERM y, a los 10 s, SIGKILL. Celery con SIGTERM termina la tarea en curso (*warm shutdown*), pero un ticket (OCR + IA) puede tardar más de 10 s: con `ACKS_LATE` y `REJECT_ON_WORKER_LOST` no se pierde, se repite, y cada despliegue que pille uno a medias pagaría otra llamada a la IA. 5 minutos es el `CELERY_TASK_TIME_LIMIT`: ninguna tarea dura más.
- **RabbitMQ, con el nombre de nodo fijo y sin *plugins***. RabbitMQ guarda sus datos en un directorio con el nombre del nodo, y ese nombre sale por defecto del *hostname* del *container*, que cambia cada vez que Compose lo recrea (`docker compose up` con una *image* o una configuración nueva): con otro nombre, el *broker* arranca vacío aunque el *volume* `rabbitdata` siga ahí, y las *tasks* pendientes se pierden. 🔎 Comprobado (noviembre de 2026) con `rabbitmq:4.2-alpine`: una *queue* duradera desaparece al recrear el *container*, y con `RABBITMQ_NODENAME: rabbit@localhost` sigue. La misma *image* trae activado `rabbitmq_prometheus`, que sirve métricas en el puerto 15692 **sin autenticación**: no está publicado, pero cualquier *container* de la red interna leería los nombres de las *queues* y las conexiones. El `config` `rabbitmq-plugins` (con su contenido dentro del propio `compose.prod.yaml`) deja vacía la lista de *plugins*.
- **Un solo Redis con `allkeys-lru`** (la decisión del módulo 64, con su porqué): *cache*, *channel layer* y resultados de Celery comparten memoria, y si se llenara podría expulsar el resultado de un lote del *chord* de importaciones. Con 256 MB y una app personal no pasa; cuando crezca, dos instancias.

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
# HSTS, para Django y para Caddy (un solo valor): una hora al principio, un año (31536000) cuando todo funcione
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

> ⚠️ **Comillas en el `.env`.** `DEFAULT_FROM_EMAIL="Gastos" <no-responder@…>` sin comillas exteriores rompe `docker compose` (*unexpected character "<"*). Con comillas simples alrededor, lo leen igual Docker Compose y `bash` (el *script* de copias (*backups*) lo carga con `. .env`).

## 6. El personal, sin Django admin

El primer usuario con todas las *permissions* se crea como siempre:

```bash
docker compose -f compose.prod.yaml run --rm web python manage.py createsuperuser
```

Pero un *superuser* es para el dueño del proyecto. Para el equipo de soporte (que ve tickets, importaciones y auditoría y puede reprocesar, pero no desactivar usuarios ni pausar tareas, módulo 79) hay que marcar `is_staff` y asignar el grupo, algo que normalmente se hace desde el admin. Sin admin, un comando:

```python
# core/management/commands/personal.py
from django.contrib.auth.models import Group
from django.core.management import BaseCommand, CommandError
from django.db import transaction
from django.forms.models import model_to_dict

from core.auditoria import registrar
from core.grupos import GRUPOS
from core.models import RegistroAuditoria
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Da o quita acceso al backoffice (is_staff + grupo). Sin Django admin, el alta del personal es esto."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--grupo", default="Soporte", choices=sorted(GRUPOS))
        parser.add_argument("--quitar", action="store_true", help="retira el acceso y todos los grupos")

    @transaction.atomic
    def handle(self, email, grupo, quitar, **opciones):
        try:
            usuario = Usuario.objects.select_for_update().get(email__iexact=email)
        except Usuario.DoesNotExist:
            raise CommandError(
                f"No hay ningún usuario con el email {email}: que se registre primero en la app."
            ) from None
        antes = model_to_dict(usuario, fields=["is_staff", "groups"])

        usuario.is_staff = not quitar
        usuario.save(update_fields=["is_staff"])
        if quitar:
            usuario.groups.clear()
        else:
            usuario.groups.add(Group.objects.get(name=grupo))

        registrar(usuario, RegistroAuditoria.Accion.MODIFICAR, antes=antes)  # sin usuario: fue desde el servidor
        estado = "ya no es personal" if quitar else f"es personal ({grupo})"
        self.stdout.write(self.style.SUCCESS(f"{usuario.email} {estado}"))
```

```python
# core/tests/test_personal.py
import pytest
from django.core.management import CommandError, call_command

from conftest import UsuarioFactory
from core.models import RegistroAuditoria

pytestmark = pytest.mark.django_db


def test_dar_y_quitar_acceso_al_backoffice(api):
    usuario = UsuarioFactory(email="ana@example.com")
    api.force_authenticate(usuario)
    assert api.get("/api/v1/backoffice/resumen/").status_code == 404  # para un usuario normal no existe

    call_command("personal", "ANA@example.com")  # el email, sin distinguir mayúsculas
    usuario.refresh_from_db()
    assert usuario.is_staff and list(usuario.groups.values_list("name", flat=True)) == ["Soporte"]
    assert api.get("/api/v1/backoffice/resumen/").status_code == 200

    call_command("personal", "ana@example.com", "--quitar")
    usuario.refresh_from_db()
    assert not usuario.is_staff and not usuario.groups.exists()
    cambios = [r.cambios["is_staff"] for r in RegistroAuditoria.objects.order_by("fecha")]
    assert cambios == [["False", "True"], ["True", "False"]]


def test_el_usuario_tiene_que_existir():
    with pytest.raises(CommandError, match="que se registre primero"):
        call_command("personal", "nadie@example.com")
```

```bash
# la persona se registra en la app como cualquier usuario; después, en el servidor:
docker compose -f compose.prod.yaml exec web python manage.py personal ana@empresa.com
# ana@empresa.com es personal (Soporte)
docker compose -f compose.prod.yaml exec web python manage.py personal ana@empresa.com --quitar
```

- **El usuario tiene que existir**: el comando no crea cuentas ni maneja contraseñas (las contraseñas se eligen en la app, no se pasan por la terminal ni quedan en el historial).
- **Queda en la auditoría** (*audit log*; sin usuario: se hizo desde el servidor) y se ve en la pantalla de Soporte.
- `--grupo` acepta los grupos de `core/grupos.py`: si mañana hay un grupo "Finanzas", el comando ya lo admite.

> 🔐 **La auditoría nunca guarda el *hash* de la contraseña.** `registrar()` (módulo 72) solo compara los campos que se le pasan en `antes` y excluye `password` siempre. Si comparase *todos* los campos del *model*, al auditar solo `is_active` el resto saldría como "cambiado de `None` a su valor", **incluido el *hash* de la contraseña**, y el personal de soporte podría leerlo en la pantalla de auditoría. El test de este comando y el de desactivar usuarios del módulo 79 lo comprueban: `cambios == {"is_active": ["True", "False"]}`.

## 7. *Release*, *deployment* y copias (*backups*)

```yaml
# .github/workflows/release.yml — imágenes a GHCR y despliegue en la VM (módulos 66 y 83)
name: Release

on:
  push:
    tags: ["v*"]                    # git tag v1.0.0 && git push --tags
  workflow_dispatch:

permissions:
  contents: read # cada job pide lo suyo: solo `imagenes` publica en GHCR

jobs:
  ci: # la suite entera, sobre ESTE commit: una tag no publica ni despliega lo que no pasa los tests
    uses: ./.github/workflows/ci.yml

  imagenes:
    needs: ci
    permissions:
      contents: read
      packages: write # el único job que lo necesita: el que despliega no puede publicar imágenes
    strategy:
      matrix:
        include:
          - nombre: backend
            contexto: backend
            dockerfile: backend/Dockerfile
          - nombre: proxy
            contexto: .
            dockerfile: infra/proxy.Dockerfile
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - id: meta
        uses: docker/metadata-action@v6
        with:
          images: ghcr.io/${{ github.repository_owner }}/gastos-${{ matrix.nombre }}
          tags: |
            type=semver,pattern={{version}}
            type=sha,prefix=sha-
            type=raw,value=latest,enable=${{ startsWith(github.ref, 'refs/tags/v') }} # no desde un workflow_dispatch en otra rama
      - uses: docker/build-push-action@v7
        with:
          context: ${{ matrix.contexto }}
          file: ${{ matrix.dockerfile }}
          platforms: linux/amd64 # la EC2 (c7i-flex, módulo 68) es x86_64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha,scope=${{ matrix.nombre }}
          cache-to: type=gha,mode=max,scope=${{ matrix.nombre }}

  desplegar:
    needs: imagenes
    if: startsWith(github.ref, 'refs/tags/v')
    runs-on: ubuntu-latest
    environment: produccion
    concurrency: produccion           # nunca dos despliegues a la vez
    steps:
      - uses: actions/checkout@v6
      # ssh y tar del runner, sin actions de terceros: una action fijada por etiqueta (@v1) puede cambiar sin que
      # cambie la etiqueta, y recibiría la clave SSH de producción
      - name: Preparar SSH
        env:
          SSH_KEY: ${{ secrets.SERVIDOR_SSH_KEY }}
          KNOWN_HOSTS: ${{ secrets.SERVIDOR_KNOWN_HOSTS }} # la huella de la VM: sin ella, ssh confiaría en quien conteste
        run: |
          install -m 700 -d ~/.ssh
          printf '%s\n' "$SSH_KEY" > ~/.ssh/despliegue && chmod 600 ~/.ssh/despliegue
          printf '%s\n' "$KNOWN_HOSTS" > ~/.ssh/known_hosts
      - name: Copiar compose e infra
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
        run: |
          tar -cf - compose.prod.yaml infra/desplegar.sh infra/backup.sh \
            | ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "tar -xf - -C /opt/gastos"
      - name: Desplegar
        env:
          SERVIDOR: ${{ secrets.SERVIDOR_USUARIO }}@${{ secrets.SERVIDOR_HOST }}
          VERSION: ${{ github.ref_name }} # como variable: dentro del texto del script, una tag v1$(…) se ejecutaría
        run: |
          # La orden remota es TEXTO que interpreta el shell del servidor: solo una versión con el formato esperado
          [[ $VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Versión no válida: $VERSION"; exit 1; }
          ssh -i ~/.ssh/despliegue -o StrictHostKeyChecking=yes "$SERVIDOR" "cd /opt/gastos && VERSION=$VERSION ./infra/desplegar.sh"
      - name: Borrar la clave del runner
        if: always()
        run: rm -f ~/.ssh/despliegue
```

- **Las dos *images* en paralelo** (*matrix*): el *proxy* no depende de la *image* del *backend*.
- **`desplegar` solo con *tags*** `v*` (con `workflow_dispatch` se construyen *images*, pero no se despliega) y **`concurrency: produccion`**: dos *tags* seguidos no despliegan a la vez.
- **`environment: produccion`**: en *Settings → Environments* puedes exigir aprobación manual (*required reviewers*) antes de desplegar.

Lo que hace, paso a paso:

1. Valida el formato de la versión: acaba en el `.env`, en un `sed` y en el nombre de la *image*.
2. `pull` de las *images* nuevas.
3. Levanta la base de datos, Redis y RabbitMQ si no lo estaban.
4. `migrate` con el código **nuevo** mientras sigue sirviendo el viejo: por eso las *migrations* tienen que ser compatibles con la versión anterior (módulo 66).
5. `up -d --no-deps` de los seis servicios: sin `--no-deps`, Compose repetiría `migrate` con la web parada.
6. Sonda: hasta 30 intentos, uno cada 2 s, a `/health/ready/` **por el dominio público**, la misma ruta que siguen los usuarios.
7. Si responde, apunta la versión en `.version-actual` y en `.env` y limpia las *images* viejas. Si no, vuelve a la anterior (o, en el primer despliegue, para y avisa).

```bash
#!/usr/bin/env bash
# infra/desplegar.sh — se ejecuta EN el servidor: VERSION=v1.4.0 ./infra/desplegar.sh (módulos 66 y 83)
set -euo pipefail
cd "$(dirname "$0")/.."                         # /opt/gastos
NUEVA="${VERSION:?Indica la versión: VERSION=v1.4.0 $0}"   # la del entorno: gana a la que Compose lee de .env
# La versión viene del nombre de una tag (o del commit): solo con el formato esperado, que acaba en el .env,
# en un sed y en el nombre de la imagen
[[ $NUEVA =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "❌ Versión no válida: '$NUEVA'"; exit 1; }
# De .env, solo el dominio (para la comprobación de salud). Sin ". ./.env": Compose y bash no leen igual las comillas,
# los $ ni los espacios (una contraseña con $, un DEFAULT_FROM_EMAIL="Gastos <…>"). Compose ya lee .env él solo
DOMINIO=$(grep -E '^DOMINIO=' .env | cut -d= -f2-)
export VERSION="${NUEVA#v}"                    # v1.4.0 → 1.4.0 (la etiqueta de la imagen)
COMPOSE="docker compose -f compose.prod.yaml"
SERVICIOS="web worker worker-ocr beat tasks-worker proxy"

echo "▶ Desplegando $VERSION"
ANTERIOR=$(cat .version-actual 2>/dev/null || true)  # vacío en el primer despliegue: no hay a qué volver

$COMPOSE pull --quiet
$COMPOSE up -d db redis rabbitmq
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
# --no-deps: migrate ya se ejecutó. Sin él, compose lo vuelve a lanzar (su imagen ha cambiado) con la web y
# el proxy YA parados: ~12 s más sin servicio (medido). Y || : si algo no arranca, con set -e
# el script terminaría AQUÍ, sin volver atrás; quien decide es la comprobación de salud de abajo.
# shellcheck disable=SC2086
$COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"

echo "▶ Comprobando salud…"
for _ in $(seq 1 30); do
  if curl -fsS "https://${DOMINIO}/health/ready/" >/dev/null; then
    echo "$VERSION" > .version-actual
    # y en .env: cualquier "docker compose …" que se lance después a mano (run, up -d) usará ESTA
    # versión y no la que hubiera en .env (latest, que tras una vuelta atrás puede ser la rota)
    sed -i "s/^VERSION=.*/VERSION=$VERSION/" .env
    docker image prune -f >/dev/null
    echo "✅ $VERSION desplegada"
    exit 0
  fi
  sleep 2
done

if [[ -z $ANTERIOR ]]; then  # "latest" sería la imagen que se acaba de publicar: la misma que no responde
  echo "❌ La versión $VERSION no responde, y es el primer despliegue: no hay versión anterior. Mira los logs."
  exit 1
fi
echo "❌ La versión $VERSION no responde: volviendo a $ANTERIOR"
# shellcheck disable=SC2086
VERSION=$ANTERIOR $COMPOSE up -d --no-deps $SERVICIOS
sed -i "s/^VERSION=.*/VERSION=$ANTERIOR/" .env
exit 1
```

> 🔎 **`VERSION` está en dos sitios**: en el entorno (la que pides) y en `.env` (la que usa cualquier `docker compose` lanzado a mano). El *script* exporta la pedida, que gana a la de `.env` porque Compose da prioridad a las variables del entorno, y al terminar bien la escribe en `.env`. De `.env` solo lee el dominio, con `grep`: cargarlo entero con `. ./.env` falla con una contraseña que lleve `$` o un valor con espacios, porque `bash` y Compose no leen igual ese archivo. En el primer despliegue no hay `.version-actual`: si la versión no responde, el *script* para y no "vuelve" a `latest`, que es justo la *image* que acaba de fallar. El ejercicio 3 cambia la web y el *proxy* de sitio para no cortar peticiones.

```bash
#!/usr/bin/env bash
# infra/backup.sh — cron diario en el servidor (módulos 67 y 68): copia de PostgreSQL a S3
set -euo pipefail
umask 077                                      # el volcado, solo legible por este usuario (en /tmp lo vería cualquiera)
cd /opt/gastos
FECHA=$(date +%F-%H%M)
ARCHIVO="/tmp/gastos-${FECHA}.dump"
trap 'rm -f "$ARCHIVO"' EXIT

docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner > "$ARCHIVO"

# Otro bucket que el de los archivos. Sin claves: el rol de la EC2 (módulo 68), que solo puede ESCRIBIR aquí (una
# máquina comprometida no puede borrar las copias). Las de más de 30 días las borra la regla de ciclo de vida del bucket
aws s3 cp "$ARCHIVO" "s3://${S3_BACKUP_BUCKET:?Falta S3_BACKUP_BUCKET}/postgres/" --only-show-errors

if [ -n "${HEALTHCHECK_BACKUP_UUID:-}" ]; then           # "la copia se hizo" (healthchecks.io, módulo 68)
  curl -fsS -m 10 --retry 3 "https://hc-ping.com/${HEALTHCHECK_BACKUP_UUID}" >/dev/null
fi
```

```cron
# crontab -e en el servidor
15 3 * * * set -a; . /opt/gastos/.env; set +a; /opt/gastos/infra/backup.sh >> /opt/gastos/backup.log 2>&1
```

Los dos *scripts* pasan `shellcheck` y los dos *workflows* (`ci.yml` con el *job* E2E del módulo 82, y `release.yml`) pasan `actionlint`.

## 8. El primer *deployment*, paso a paso

Antes, ensáyalo todo en local (§9): lo que falla allí no falla delante de los usuarios. La cuenta, el presupuesto, S3, el rol, la EC2 y Docker son los del módulo 68 (§3.1-3.4). Después:

1. **DNS**: un registro `A` de tu dominio (o un subdominio de DuckDNS) a la Elastic IP de la EC2. Comprueba con `dig +short gastos.tudominio.com` antes de seguir: Caddy necesita que el dominio ya apunte al servidor para obtener el certificado.
2. **S3**: los dos *buckets* del módulo 68 (§3.2), `gastos-archivos-<cuenta>` y `gastos-copias-<cuenta>`, privados, y el rol `gastos-ec2` de la máquina. **Sin claves**: en `.env`, `S3_ACCESS_KEY` y `S3_SECRET_KEY` se quedan vacías y boto3 usa el rol. El rol puede leer y escribir los archivos, pero en las copias **solo escribir**: si alguien entra en la máquina, no puede borrar el historial de copias.
3. **En el servidor**, la carpeta:

```bash
sudo mkdir -p /opt/gastos/infra && sudo chown "$USER" /opt/gastos
```

   **Desde tu máquina**, los archivos:

```bash
scp compose.prod.yaml .env.example servidor:/opt/gastos/
scp infra/*.sh servidor:/opt/gastos/infra/
```

   Y **de nuevo en el servidor**:

```bash
cd /opt/gastos
cp .env.example .env && chmod 600 .env && nano .env           # valores reales; claves con secrets.token_urlsafe(50)
echo "$TOKEN_GHCR" | docker login ghcr.io -u tu-usuario --password-stdin   # token con read:packages (si las imágenes son privadas)
```

4. **Secretos (*secrets*) en GitHub** (*Settings → Environments → produccion*): `SERVIDOR_HOST`, `SERVIDOR_USUARIO`, `SERVIDOR_SSH_KEY` (una clave **solo** para desplegar) y `SERVIDOR_KNOWN_HOSTS`: la huella de la VM (`ssh-keyscan -t ed25519 <host>`, comparada una vez a mano con `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` en el servidor). Sin ella, el *runner* aceptaría la clave de cualquiera que se pusiera en medio.
5. **La primera versión**:

```bash
git tag v1.0.0 && git push --tags      # Actions: imágenes amd64 → GHCR → desplegar.sh en la EC2
```

6. **Cuentas**: regístrate en la app y luego:

```bash
cd /opt/gastos
docker compose -f compose.prod.yaml run --rm web python manage.py createsuperuser   # el dueño
docker compose -f compose.prod.yaml exec web python manage.py personal soporte@tuempresa.com
```

7. **Comprobaciones**:

```bash
curl -sI https://gastos.tudominio.com | grep -iE "strict|content-security|cache"    # cabeceras
curl -sI https://gastos.tudominio.com/api/v1/ | grep -i strict                    # una sola Strict-Transport-Security, con el max-age de SECURE_HSTS_SECONDS
curl -s https://gastos.tudominio.com/health/ready/                                 # {"db": "ok", "cache": "ok"}
docker compose -f compose.prod.yaml ps                                             # web y workers "healthy"
docker compose -f compose.prod.yaml logs worker-ocr --tail 20                      # "ocr@… ready."
docker stats --no-stream                                                           # memoria (módulo 68)
```

Y en el navegador: entrar, subir la foto de un ticket desde el móvil y ver cómo pasa a "Listo" sin recargar; instalar la app (PWA) desde el menú del navegador; y, en *Soporte → Tareas*, comprobar que Beat ha registrado las dos tareas periódicas.

8. **Alrededor** (módulo 68): UptimeRobot contra `/health/ready/`, Healthchecks.io para la copia diaria, Sentry con `SENTRY_DSN` y el presupuesto de AWS (módulo 68, §3.1). Y la máquina, **apagada cuando no la uses** (módulo 68, §3.9): los créditos se gastan por horas encendida.

## 9. Probado antes de subir: producción en local

Antes del primer *deployment* real (§8), ensaya **toda la configuración de producción** en local. Se superpone a `compose.prod.yaml` el `compose.ci.yaml` del ejercicio 4, con *test doubles* de lo que en producción es externo (S3, SMTP y la IA), y se genera un `.env` de usar y tirar. Desde la raíz del repositorio:

```bash
infra/ci/env.sh > .env                          # en la raíz (el de desarrollo es backend/.env): DOMINIO=localhost…
echo "127.0.0.1 s3" | sudo tee -a /etc/hosts     # las URLs firmadas apuntan a http://s3:9000
docker build -t ghcr.io/ci/gastos-backend:ci backend
docker build -t ghcr.io/ci/gastos-proxy:ci -f infra/proxy.Dockerfile .
docker compose -f compose.prod.yaml -f compose.ci.yaml up -d --wait --wait-timeout 300
# el bucket del S3 local y unos datos (sin DEBUG: seed --forzar)
docker compose -f compose.prod.yaml -f compose.ci.yaml exec -T web python manage.py shell -c \
  "from django.core.files.storage import default_storage as s; s.connection.meta.client.create_bucket(Bucket=s.bucket_name)"
docker compose -f compose.prod.yaml -f compose.ci.yaml exec -T web python manage.py seed --movimientos 50 --forzar
```

Arranca `config.settings.prod` con gunicorn y tres *workers* uvicorn, los dos *workers* de Celery contra **RabbitMQ**, Beat con el `DatabaseScheduler`, `db_worker`, Redis, PostgreSQL, un S3 local (RustFS) con URLs firmadas (*signed URLs*), una IA falsa (un *fake*) compatible con Chat Completions y **Caddy 2.10 con este mismo Caddyfile** (`DOMINIO=localhost`: Caddy emite un certificado de su propia CA (*Certificate Authority*) local). Abre `https://localhost` y haz un recorrido por HTTPS: entrar, *dashboard*, subir un ticket, esperar a "Listo" por el WebSocket, abrir la foto, pasar 20 s sin hacer nada y entrar en Soporte. 🔎 Comprobado en octubre de 2026 con las **imágenes oficiales** de Docker Hub (`python:3.13-slim`, `node:24-alpine`, `caddy:2.10-alpine`, `postgres:17`, `redis:7-alpine`, `rabbitmq:4.2-alpine`): las dos *images* del proyecto se construyen, `up -d --wait` deja los 13 *containers* sanos en unos 45 s, el recorrido de Playwright del ejercicio 4 pasa y una copia hecha con `pg_dump` se restaura en un PostgreSQL 17 vacío con los mismos movimientos.

Lo que solo se ve con esta prueba:

| # | Fallo | Síntoma | Ajuste que lo evita |
|---|---|---|---|
| 1 | *Critical CSS* + CSP | La app sin estilos: iconos como texto, sin maquetación | `autoCsp` y la CSP generada en el *build* (§4) |
| 2 | **redis-py 8 + `channels_redis`** | Cada WebSocket sin tráfico se cierra a los 5 s con `TimeoutError: Timeout reading from localhost:6379`; el cliente reconecta y nadie lo ve salvo en los *logs* | `socket_timeout: 10` en `CHANNEL_LAYERS` (módulos 25 y 71) |
| 3 | *Cache* de *deep links* y *chunks* | *Deep links* sin `no-cache`; *chunks* de Angular 22 sin *cache* larga; *chunks* inexistentes respondidos con `index.html` | Caddyfile (§4) |
| 4 | *Healthcheck* | `DisallowedHost` desde dentro del *container* | `localhost` en `ALLOWED_HOSTS` (§2) |

Y lo que se comprueba además (el recorrido por Soporte confirma en pantalla lo que ya prueban los tests de auditoría: el *hash* de la contraseña no aparece): HTTP→HTTPS (308), HSTS y el resto de *headers*, compresión `zstd`, `/health/ready/` a través del *proxy*, la *cookie* de *refresh* con `Secure` y `path=/api/v1/auth/`, el *OpenAPI schema* cerrado (401), el *service worker* activo, el ticket procesado por `worker-ocr` vía RabbitMQ en menos de 3 s, su foto en el S3 con URL firmada (sin firma: 403) y **un solo WebSocket** durante toda la *session*, incluidos los 20 s de inactividad.

> 🔎 **Por qué ningún test anterior ve el fallo 2.** Los tests de WebSocket (módulo 76) usan la *channel layer* en memoria; los E2E (módulo 82), también; y la prueba con Redis de verdad del módulo 76 abre y usa la conexión en pocos segundos. redis-py 8.0 cambió el `socket_timeout` por defecto de "sin límite" a 5 s, exactamente el tiempo que `channels_redis` espera en su `BZPOPMIN`: solo falla **una conexión inactiva**, que es justo lo que no hace ningún test. Es el argumento más claro de este curso para probar con la configuración de producción antes de producción (un entorno *production-like*).

## 10. Operar

| Tarea | Cómo |
|---|---|
| Publicar una versión | `git tag v1.2.0 && git push --tags` |
| Volver a la anterior (*rollback*) | `VERSION=v1.1.0 ./infra/desplegar.sh` en el servidor (*migrations* compatibles hacia atrás, *backward compatible*, módulo 66) |
| Ver errores | Sentry; `docker compose -f compose.prod.yaml logs -f web worker worker-ocr` (JSON con `request_id`, módulo 30) |
| Un ticket atascado | *Soporte → Tickets atascados → Reprocesar* (módulo 79) |
| Pausar los informes del día 1 | *Soporte → Tareas* (solo *superuser*) |
| Dar o quitar acceso a soporte | `manage.py personal` |
| Restaurar una copia | Módulo 67, §3 (pruébalo antes de necesitarlo) |
| Rotar `JWT_SIGNING_KEY` | Cambiarla en `.env` y reiniciar la web: todas las *sessions* caducan (todos vuelven a entrar) |

---

## ✅ Resultado del proyecto

*Gastos* en producción con los créditos del plan gratuito: una EC2 de AWS con siete procesos (web, dos *workers*, Beat, `db_worker`, *migrations* y Caddy) más PostgreSQL, Redis y RabbitMQ; HTTPS automático; archivos privados en S3 con URLs firmadas y sin una sola clave (el rol de la máquina); una PWA instalable con *cache* que no se queda en versiones viejas; *deployments* con un *tag* de git y *rollback* automático; copias diarias fuera del servidor; y el *backoffice* entero dentro de la app.

## 🏋️ Ejercicio

1. **Separar la base de datos**: crea un volumen de EBS (10 GB, gp3), móntalo en `/mnt/datos` y lleva allí `pgdata`. ¿Qué ganas si la EC2 se rompe?
2. **¿Cuánto aporta el *critical CSS*?** Con Lighthouse, compara el *First Contentful Paint* y el *Largest Contentful Paint* de `/login` con el *build* del §4 (*critical CSS* + `autoCsp`) y con `"inlineCritical": false`. ¿Compensa en una app detrás de un *login*? ¿Y la CSP generada?
3. ***Zero-downtime deployment***: con dos réplicas de `web` (`deploy.replicas: 2`) y `reverse_proxy web:8000` con `lb_policy`, ¿se cae alguna *request* durante `desplegar.sh`? Pruébalo con `hey` o `k6`.
4. **Prueba de producción en el CI**: un *job* que levante `compose.prod.yaml` con las *images* recién construidas (y `DOMINIO=localhost`) y ejecute contra él el recorrido de Playwright del módulo 82. Así los fallos 1 y 3 de §9 se detectan en cada *pull request*.
<details>
<summary>Solución</summary>

> 💡 Dos ajustes de la configuración de producción que estos ejercicios miden (están en `prod.py` y `desplegar.sh`, módulos 66, 67 y 83):
>
> 1. **Con ASGI, un *pool* en vez de `CONN_MAX_AGE`.** Con gunicorn + `UvicornWorker`, cada *request* síncrona de Django corre en un hilo (*thread*) distinto, y con `CONN_MAX_AGE=60` cada hilo **se queda** su conexión abierta. Medido en el ejercicio 3, sin *pool*: un 20 % de las *requests* a `/health/ready/` fallan **sin desplegar nada**, con 8 clientes (`{"db": "error"}` y, en el *log* de PostgreSQL, `too many clients already`). Django lo advierte en su documentación: con ASGI, conexiones persistentes no; un *pool*. `prod.py` activa el *pool* de psycopg 3 con `DB_POOL_MAX` (solo en la web, desde el *compose*): **0 % de errores** y la mediana de 130 a 50 ms.
> 2. **`--no-deps` en el `up` de `desplegar.sh`.** `docker compose up -d web … proxy` arrastra a sus dependencias: sin `--no-deps`, `migrate` (cuya *image* acaba de cambiar) se recrearía y volvería a ejecutarse **después** de parar la web y el *proxy*: ~12 s sin servicio (*downtime*) en cada *deployment*. Las *migrations* ya se aplicaron justo antes, así que no hace falta repetirlas.

**1. La base de datos en un volumen de EBS.** El volumen tiene que estar en la **misma zona de disponibilidad** que la máquina (un disco de EBS solo se conecta a máquinas de su zona). Desde tu ordenador:

```bash
INSTANCIA=$(aws ec2 describe-instances --filters Name=tag:Name,Values=gastos \
  --query 'Reservations[].Instances[].InstanceId' --output text)
ZONA=$(aws ec2 describe-instances --instance-ids "$INSTANCIA" \
  --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)
VOL=$(aws ec2 create-volume --availability-zone "$ZONA" --size 10 --volume-type gp3 --encrypted \
  --tag-specifications 'ResourceType=volume,Tags=[{Key=Name,Value=gastos-datos}]' --query VolumeId --output text)
aws ec2 wait volume-available --volume-ids "$VOL"
aws ec2 attach-volume --volume-id "$VOL" --instance-id "$INSTANCIA" --device /dev/sdf
```

En la EC2:

```bash
lsblk                                         # en una c7i (Nitro), el volumen aparece como /dev/nvme1n1, sin particiones
sudo mkfs.ext4 -L datos /dev/nvme1n1
sudo mkdir -p /mnt/datos
# Por la etiqueta, no por /dev/nvme1n1: el orden de los discos NVMe puede cambiar al reiniciar.
# nofail: si el volumen no está, la máquina arranca igual
echo "LABEL=datos /mnt/datos ext4 defaults,nofail 0 2" | sudo tee -a /etc/fstab
sudo mount -a && df -h /mnt/datos

# Mover los datos: con PostgreSQL PARADO (copiar ficheros de una BD en marcha da una copia corrupta)
cd /opt/gastos
docker compose -f compose.prod.yaml stop web worker worker-ocr beat tasks-worker db
sudo rsync -aHAX /var/lib/docker/volumes/gastos_pgdata/_data/ /mnt/datos/pgdata/   # -a conserva el dueño (uid 999)
echo "PGDATA_DIR=/mnt/datos/pgdata" >> .env
docker compose -f compose.prod.yaml up -d
docker compose -f compose.prod.yaml exec db psql -U gastos -c "select count(*) from finanzas_movimiento"
# ¿de verdad usa el directorio nuevo? Debe decir "bind" y /mnt/datos/pgdata (no "volume")
docker inspect "$(docker compose -f compose.prod.yaml ps -q db)" --format '{{json .Mounts}}'
```

La variable la lee la línea de `volumes` del servicio `db`:

```yaml
# compose.prod.yaml (extracto)
  db:
    # PGDATA_DIR=/mnt/datos/pgdata en .env: los datos en el volumen de bloque (ejercicio 1); sin ella, el volumen pgdata
    volumes: ["${PGDATA_DIR:-pgdata}:/var/lib/postgresql/data"]
```

> ⚠️ Sin esa línea, `PGDATA_DIR` no hace nada y PostgreSQL arranca **con el volumen antiguo**, sin ningún error: parece migrado y no lo está. Por eso la comprobación de `docker inspect`, no solo el `count(*)`, que da lo mismo en los dos.

Probado en local con un directorio en lugar del *volume*: la copia de una BD pequeña tardó 16 s, los 218 movimientos seguían ahí y `docker inspect` muestra el montaje como `bind` (*bind mount*) en `/mnt/datos/pgdata`. El *volume* `pgdata` antiguo se puede borrar **cuando todo funcione**.

¿Qué se gana? El disco de arranque y los datos **viven por separado**: si la EC2 se rompe (una actualización que no arranca, un disco de arranque corrupto, un `terminate` por error), se crea otra, se le **conecta el mismo volumen** y PostgreSQL arranca con los datos tal como estaban, en minutos y sin restaurar copias. Un volumen conectado después de crear la máquina **no se borra** con ella (su `DeleteOnTermination` es `false`), al revés que el disco de arranque. Además, se puede **ampliar** sin parar la máquina (`aws ec2 modify-volume --size 20` y `resize2fs`) y tiene sus propias **copias de bloque** (*snapshots*: `aws ec2 create-snapshot`, o programadas con *Data Lifecycle Manager*). Cuesta lo que ocupa: 10 GB de gp3, menos de 1 $ al mes, encendida o apagada. Lo que **no** da: protección contra un error lógico (un `DELETE` sin `WHERE` se escribe igual en el volumen). Las copias de `pg_dump` en S3 del módulo 67 siguen haciendo falta.

**2. ¿Cuánto aporta el *critical CSS*?** Sin *critical CSS* basta `"inlineCritical": false` en la configuración `production` de `angular.json`; la CSP generada funciona igual (con un *script* *inline* menos).

Lighthouse (móvil, *throttling* simulado, mediana de 5 pasadas sobre `/login`):

| | FCP | LCP | CLS | Puntuación |
|---|---|---|---|---|
| Sin *critical CSS* | 2030 ms | 2803 ms | 0 | 0,82 |
| *Critical CSS* + `autoCsp` | 1838 ms (−9 %) | 2800 ms (igual) | 0 | 0,83 |

El *critical CSS* adelanta el **primer** pintado (*First Contentful Paint*) (el fondo y la estructura llegan con el HTML), pero el **LCP no cambia**: el elemento más grande es el título de la tarjeta de *login*, y ese lo pinta **Angular**, así que depende de descargar y ejecutar `main.js`, no del CSS. En una SPA detrás de un *login*, el *critical CSS* aporta poco, y desactivarlo es una alternativa válida y más simple. Lo que sí aporta la CSP generada, con o sin *critical CSS*, es una política **estricta** (*scripts* solo por *hash* y `'strict-dynamic'`) que se mantiene sola en cada *build*, a cambio de un paso más en el *build* de la *image* del *proxy*.

**3. *Zero-downtime deployment*.** Con **una** réplica (*replica*), `up -d` recrea la web: entre que se para la vieja y la nueva está *healthy* pasan unos segundos, y Caddy responde 502. Medido con 8 clientes contra `/health/ready/` durante un *deployment*: **22 % de errores**.

Dos réplicas no bastan por sí solas: `reverse_proxy web:8000` resuelve `web` **una vez** al arrancar. El *upstream* dinámico de Caddy vuelve a preguntar al DNS de Docker (un registro por *container*) cada segundo, y `lb_try_duration` reintenta en otra réplica la *request* que llega a una que se está parando:

```caddyfile
# infra/Caddyfile (extracto)
		reverse_proxy {
			# Todas las réplicas de "web" (DNS de Docker: un registro A por contenedor), releído cada segundo
			dynamic a web 8000 {
				refresh 1s
			}
			lb_policy round_robin
			# Si una réplica no responde (se está parando), reintenta en otra durante hasta 10 s
			lb_try_duration 10s
			lb_try_interval 250ms
			fail_duration 10s # y la aparta 10 s (comprobación pasiva)
		}
```

```yaml
# compose.prod.yaml (extracto)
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
      replicas: 2 # ejercicio 3: se cambian de una en una (infra/rotar-web.sh) sin cortar peticiones
      resources:
        limits: { memory: 1g }
```

Aun así, `up -d` con `deploy.replicas: 2` **recrea las dos a la vez**. Hace falta rotarlas: arrancar las nuevas **antes** de parar las viejas.

```bash
#!/usr/bin/env bash
# infra/rotar-web.sh — cambia las réplicas de "web" sin cortar peticiones (módulo 83, ejercicio 3)
# 1) arranca tantas réplicas NUEVAS como viejas haya (con la imagen de VERSION), 2) espera a que estén
# healthy, 3) para las viejas (SIGTERM: terminan lo que tienen en curso). Caddy (dynamic a + lb_try_duration)
# deja de enviarles tráfico en cuanto no responden y reintenta en otra réplica.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE="docker compose -f compose.prod.yaml ${COMPOSE_EXTRA:-}"

mapfile -t viejas < <($COMPOSE ps -q web)
n=${#viejas[@]}
if ((n == 0)); then # primer despliegue: no hay nada que rotar
  $COMPOSE up -d --no-deps --wait web
  exit 0
fi
echo "→ $n réplicas viejas; arrancando $n nuevas"
$COMPOSE up -d --no-deps --no-recreate --scale "web=$((n * 2))" web

for c in $($COMPOSE ps -q web); do
  [[ " ${viejas[*]} " == *" $c "* ]] && continue
  for _ in $(seq 1 60); do # hasta 2 min por réplica
    [[ "$(docker inspect -f '{{.State.Health.Status}}' "$c")" == healthy ]] && break
    sleep 2
  done
  [[ "$(docker inspect -f '{{.State.Health.Status}}' "$c")" == healthy ]] || {
    echo "✗ $c no llega a healthy: se retiran las nuevas y se quedan las viejas"
    mapfile -t nuevas < <($COMPOSE ps -q web | grep -vxF -f <(printf '%s\n' "${viejas[@]}"))
    docker stop "${nuevas[@]}" >/dev/null && docker rm "${nuevas[@]}" >/dev/null
    exit 1
  }
done
echo "→ nuevas healthy; parando las viejas"
docker stop -t 30 "${viejas[@]}" >/dev/null # SIGTERM y hasta 30 s para terminar lo que tengan en curso
docker rm "${viejas[@]}" >/dev/null
echo "✓ $($COMPOSE ps -q web | wc -l) réplicas, todas nuevas"
```

```bash
# infra/desplegar.sh (extracto)
COMPOSE="docker compose -f compose.prod.yaml ${COMPOSE_EXTRA:-}"  # para ensayarlo en local: COMPOSE_EXTRA="-f compose.ci.yaml"
SERVICIOS="worker worker-ocr beat tasks-worker" # web y proxy van aparte
export COMPOSE_EXTRA                           # rotar-web.sh usa el mismo
...
$COMPOSE pull --quiet
$COMPOSE up -d db redis rabbitmq
$COMPOSE run --rm migrate                      # con el código NUEVO, mientras sirve el viejo
# Si la web nueva no llega a "healthy", up falla (el proxy espera a web: service_healthy) y, con
# set -e, el script terminaría AQUÍ, sin volver atrás. Por eso || : decide la comprobación de abajo.
# La web, réplica a réplica: las nuevas entran antes de que salgan las viejas (sin peticiones cortadas)
./infra/rotar-web.sh || echo "⚠️  la web nueva no llegó a healthy"
# --no-deps: sin él, compose vuelve a ejecutar migrate (su imagen cambió) con el proxy YA parado: ~12 s sin servicio
# shellcheck disable=SC2086
$COMPOSE up -d --no-deps --remove-orphans $SERVICIOS || echo "⚠️  docker compose up terminó con error"
# El proxy, solo y al final: es el único corte (~2 s, el cambio de contenedor en los puertos 80/443)
$COMPOSE up -d --no-deps proxy || echo "⚠️  el proxy no arrancó"
...
# y la vuelta atrás, igual: primero la web, réplica a réplica, y luego el resto con el proxy
VERSION=$ANTERIOR ./infra/rotar-web.sh
# shellcheck disable=SC2086
VERSION=$ANTERIOR $COMPOSE up -d --no-deps $SERVICIOS proxy
```

Resultados (8 clientes concurrentes, `/health/ready/` a través de Caddy):

| Escenario | Errores |
|---|---|
| 1 réplica, `up -d` (lo de §7) | 22 % (502/503) |
| 2 réplicas, en reposo, **sin** *pool* | 20 %: el ajuste 1 de arriba, no el *deployment* |
| *Pool* + 2 réplicas, `up -d --force-recreate` | 0,23 % (8 *timeouts*) |
| *Pool* + `rotar-web.sh` | **0 %** (6185 *requests*) |
| `desplegar.sh` completo, sin `--no-deps` | ~12 s sin servicio (el *proxy*, parado mientras se repiten las *migrations*) |
| `desplegar.sh` completo, con `--no-deps` | La web, 0 errores; el *proxy*, **~3-5 s** |

Queda un corte: el ***proxy***. Cada versión trae una *image* nueva de Caddy (la SPA va dentro), y dos *containers* no pueden escuchar a la vez en los puertos 80 y 443: entre que se para uno y arranca el otro pasan unos segundos. Por eso `desplegar.sh` lo cambia **solo y al final**. Para quien ya tiene la PWA abierta, la app sigue en pantalla (la sirve el *service worker*); las lecturas a la API se reintentan una vez (`retry: 1`) y el WebSocket reconecta solo. Quitarlo del todo exigiría no recrear Caddy: servir la SPA desde un *volume* que la *image* nueva rellena, y aplicar los cambios del Caddyfile con `caddy reload`, que es instantáneo. Para una app como esta, unos segundos por *deployment* no lo justifican.

**4. Producción en el CI.** Tres piezas. Primero, ***test doubles*** de lo que en producción es externo (S3, Brevo y Gemini), en un *compose* que se superpone al de producción sin tocarlo:

```yaml
# compose.ci.yaml — SOLO para probar compose.prod.yaml en el CI (o en tu máquina), módulo 83, ejercicio 4:
#   docker compose -f compose.prod.yaml -f compose.ci.yaml up -d --wait
# Añade dobles de los servicios externos; todo lo demás (imágenes, Caddy, RabbitMQ, ajustes) es el de producción.
services:
  s3:
    image: rustfs/rustfs:1.0.0 # un S3 de verdad (el de desarrollo) en lugar del de AWS
    environment:
      RUSTFS_ACCESS_KEY: ${S3_ACCESS_KEY}
      RUSTFS_SECRET_KEY: ${S3_SECRET_KEY}
    # las URLs firmadas apuntan a http://s3:9000: el navegador del test las resuelve con /etc/hosts
    ports: ["9000:9000"]
  smtp:
    build: { context: infra/ci, dockerfile: dobles.Dockerfile }
    image: gastos-dobles:ci
    command: ["python", "-m", "aiosmtpd", "-n", "-l", "0.0.0.0:1025"]
  ia:
    image: gastos-dobles:ci
    depends_on: [smtp] # misma imagen: que la construya smtp una sola vez
    command: ["python", "/ia_falsa.py"]
```

```dockerfile
# infra/ci/dobles.Dockerfile — los servicios EXTERNOS de producción, de mentira, para el CI (módulo 83, ejercicio 4)
# SMTP (aiosmtpd, en vez de Brevo) e IA (un servidor de 20 líneas, en vez de Gemini). El S3 es RustFS.
FROM python:3.13-slim
RUN pip install --no-cache-dir "aiosmtpd==1.*"
COPY ia_falsa.py /ia_falsa.py
```

`infra/ci/ia_falsa.py` es la IA falsa del módulo 82, pero como servidor HTTP independiente: responde siempre el mismo ticket a `POST /chat/completions`. El `.env`, con secretos aleatorios de usar y tirar:

```bash
#!/usr/bin/env bash
# infra/ci/env.sh > .env — el .env de producción para probarla en el CI (módulo 83, ejercicio 4).
# Las mismas variables que el .env del servidor (módulo 83, §8), con secretos aleatorios de usar y tirar
# y los servicios externos apuntando a los dobles de compose.ci.yaml.
set -euo pipefail
secreto() { openssl rand -hex 32; }
PG=$(secreto)
RABBIT=$(secreto)
cat <<FIN
VERSION=${VERSION:-ci}
GHCR_OWNER=${GHCR_OWNER:-ci}
DOMINIO=localhost
ACME_EMAIL=ci@example.com
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=$(secreto)
JWT_SIGNING_KEY=$(secreto)
DJANGO_ALLOWED_HOSTS=localhost
DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost
FRONTEND_URL=https://localhost
SECURE_HSTS_SECONDS=60
LOG_FORMAT=json
POSTGRES_DB=gastos
POSTGRES_USER=gastos
POSTGRES_PASSWORD=$PG
DATABASE_URL=postgres://gastos:$PG@db:5432/gastos
REDIS_URL=redis://redis:6379/1
REDIS_CHANNELS_URL=redis://redis:6379/2
CELERY_RESULT_BACKEND=redis://redis:6379/0
RABBITMQ_USER=gastos
RABBITMQ_PASSWORD=$RABBIT
CELERY_BROKER_URL=amqp://gastos:$RABBIT@rabbitmq:5672//
S3_BUCKET=gastos
S3_ENDPOINT_URL=http://s3:9000
# Los dos esquemas: la página va por https://localhost y Chromium sube a https las imágenes http de una página
# https (mixed content autoupgrade); con solo http://s3:9000, la CSP bloquea esa petición ya subida
S3_PUBLIC_ORIGIN="http://s3:9000 https://s3:9000"
S3_REGION=us-east-1
S3_ACCESS_KEY=ci-s3
S3_SECRET_KEY=$(secreto)
DEFAULT_FROM_EMAIL='"Gastos" <no-responder@localhost>'
SMTP_HOST=smtp
SMTP_PORT=1025
SMTP_USER=ci
SMTP_PASSWORD=ci
IA_API_KEY=ci
IA_BASE_URL=http://ia:9100/
IA_MODELO=falso
SENTRY_DSN=
FIN
```

Después, el recorrido. No sirven los *specs* del módulo 82 tal cual: dependen de `config.settings.e2e` (la IA falsa dentro de Django, `preparar_e2e` borrando la BD), que en producción **no existe**, y así debe ser. Uno nuevo, con una configuración propia sin `webServer`, comprueba precisamente lo que solo se ve en producción:

```typescript
import { defineConfig, devices } from '@playwright/test';

/**
 * Módulo 83, ejercicio 4: el recorrido contra la PRODUCCIÓN levantada en local (compose.prod.yaml +
 * compose.ci.yaml, DOMINIO=localhost). Sin webServer: el stack ya está arriba.
 *   npx playwright test -c playwright.produccion.config.ts
 */
export default defineConfig({
  testDir: 'e2e-produccion',
  timeout: 120_000,
  workers: 1,
  reporter: process.env['CI'] ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env['PROD_URL'] ?? 'https://localhost',
    // Caddy firma el certificado de "localhost" con su propia CA local, que el navegador no conoce
    ignoreHTTPSErrors: true,
    locale: 'es-ES',
    timezoneId: 'Europe/Madrid',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    launchOptions: {
      ...(process.env['CHROMIUM_PATH'] ? { executablePath: process.env['CHROMIUM_PATH'] } : {}),
      args: ['--ignore-certificate-errors'], // también para el service worker (ignoreHTTPSErrors no llega)
    },
  },
});
```

```typescript
import { expect, test } from '@playwright/test';

/**
 * Módulo 83, ejercicio 4. Lo que solo se ve con la configuración de producción detrás de Caddy: cada
 * bloque comprueba uno de los fallos de la tabla del §9, que ni los tests unitarios ni los E2E del
 * módulo 82 (ng serve + uvicorn, sin CSP, channel layer en memoria) podían ver.
 */
const DEMO = { email: 'demo@example.com', password: 'demo12345-demo' };

test('producción: estilos con CSP, caché, ticket por RabbitMQ y un solo WebSocket', async ({
  page,
  request,
}) => {
  const sockets: string[] = [];
  page.on('websocket', (ws) => sockets.push(ws.url()));
  const csp: string[] = [];
  page.on('console', (m) => {
    if (m.text().includes('Content Security Policy')) csp.push(m.text());
  });

  // Fallo 1: CSS crítico + CSP. La hoja completa debe acabar en media="all" y los iconos con su fuente
  await page.goto('/login');
  await expect
    .poll(() =>
      page.evaluate(() =>
        [...document.querySelectorAll<HTMLLinkElement>('link[rel=stylesheet]')].map((l) => l.media),
      ),
    )
    .toEqual(['all']);
  await page.getByLabel('Email').fill(DEMO.email);
  await page.getByLabel('Contraseña').fill(DEMO.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).not.toHaveURL(/login/);
  await expect(page.locator('mat-icon').first()).toHaveCSS('font-family', /Material Symbols/);

  // Fallo 3: caché. Un enlace profundo se revalida; lo que lleva hash, un año; un chunk viejo, 404
  const profundo = await request.get('/hogares/1/tickets');
  expect(profundo.headers()['cache-control']).toBe('no-cache');
  expect(profundo.headers()['strict-transport-security']).toContain('max-age=');
  expect(profundo.headers()['content-security-policy']).toContain("frame-ancestors 'none'");
  const main = (await profundo.text()).match(/main-[\w-]{8}\.js/)![0];
  expect((await request.get(`/${main}`)).headers()['cache-control']).toContain('immutable');
  expect((await request.get('/chunk-NOEXISTE.js')).status()).toBe(404);

  // El ticket: proxy → web → S3 (doble) → RabbitMQ → worker-ocr (Tesseract + IA doble) → WebSocket
  await page.getByRole('link', { name: 'Tickets' }).click();
  await expect(page.getByRole('button', { name: 'Hacer foto o elegir archivo' })).toBeEnabled();
  await page.locator('input[type=file]').setInputFiles('e2e/fixtures/ticket.png');
  const ticket = page.getByRole('link', { name: /Mercadona/ });
  await expect(ticket).toContainText('Listo', { timeout: 60_000 });
  await expect(ticket).toContainText('-4,85 €');
  await ticket.click();
  // la foto, con URL firmada: con firma se descarga, sin firma no
  const foto = await page.getByRole('img', { name: 'Foto del ticket' }).getAttribute('src');
  expect(foto).toContain('X-Amz-Signature='); // firma v4 (signature_version s3v4), igual que en AWS
  expect((await request.get(foto!)).ok()).toBe(true);
  expect((await request.get(foto!.split('?')[0])).ok()).toBe(false);

  // Fallo 2: un WebSocket inactivo no debe cerrarse (redis-py 8 + channels_redis lo cerraba a los 5 s)
  await page.waitForTimeout(20_000);
  expect(sockets).toHaveLength(1);
  expect(csp, csp.join('\n')).toEqual([]);
});
```

Y el *job*, al final de `ci.yml`:

```yaml
  produccion: # módulo 83, ejercicio 4: la configuración de producción de verdad, en cada pull request
    needs: [backend, frontend]
    runs-on: ubuntu-latest
    timeout-minutes: 30
    env:
      GHCR_OWNER: ci
      VERSION: ci
      COMPOSE: docker compose -f compose.prod.yaml -f compose.ci.yaml
    steps:
      - uses: actions/checkout@v6
      - uses: docker/setup-buildx-action@v4

      # Las mismas imágenes que publica release.yml (solo amd64 y sin subirlas); la caché es la suya
      - uses: docker/build-push-action@v7
        with:
          context: backend
          load: true
          tags: ghcr.io/ci/gastos-backend:ci
          cache-from: type=gha,scope=backend
      - uses: docker/build-push-action@v7
        with:
          context: .
          file: infra/proxy.Dockerfile
          load: true
          tags: ghcr.io/ci/gastos-proxy:ci
          cache-from: type=gha,scope=proxy

      - name: Producción en local (DOMINIO=localhost)
        run: |
          infra/ci/env.sh > .env
          echo "127.0.0.1 s3" | sudo tee -a /etc/hosts   # las URLs firmadas apuntan a http://s3:9000
          $COMPOSE up -d --wait --wait-timeout 300

      - name: Datos de prueba
        run: |
          $COMPOSE exec -T web python manage.py shell -c \
            "from django.core.files.storage import default_storage as s; s.connection.meta.client.create_bucket(Bucket=s.bucket_name)"
          $COMPOSE exec -T web python manage.py seed --movimientos 50 --forzar  # sin DEBUG: producción de verdad

      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - name: Navegador
        working-directory: frontend
        run: |
          npm ci
          npx playwright install --with-deps chromium

      - name: Recorrido contra producción
        working-directory: frontend
        run: npx playwright test -c playwright.produccion.config.ts

      - name: Logs e informe si algo falla
        if: failure()
        run: $COMPOSE logs --no-color > compose.log
      - if: failure()
        uses: actions/upload-artifact@v6
        with:
          name: produccion
          path: |
            compose.log
            frontend/playwright-report/
            frontend/test-results/
          retention-days: 7
```

Comprobado en local con los mismos pasos (`actionlint` sin avisos): `up --wait` deja todos los *containers* *healthy* en 2 min y el recorrido pasa en 28 s. Y la prueba que importa: si se provoca el fallo 1 de §9 (*critical CSS* sin `autoCsp`, con una CSP fija en el Caddyfile), el *job* **falla** en la primera comprobación (`media` sigue en `print`). El fallo 3 (*headers* de *cache*) lo cubren las *requests* a `/hogares/1/tickets`, `main-….js` y un *chunk* inexistente; el 2 (un WebSocket que se cerraría a los 5 s), los 20 s de espera con un solo WebSocket.

> 💡 Si `docker build` falla en tu máquina con *"failed to resolve source metadata for docker.io/docker/dockerfile:1"*, es la línea `# syntax=` de los Dockerfile, que descarga el *frontend* de BuildKit de Docker Hub: sin acceso a Docker Hub, quítala (en GitHub Actions no hace falta).

</details>


## 🎤 Preguntas de entrevista

1. ¿Qué *header* `Cache-Control` pondrías a `index.html`, a `main-ABC123.js` y a `ngsw.json`, y por qué?
2. ¿Por qué un *chunk* que ya no existe debe responder 404 y no `index.html`?
3. Un WebSocket se cierra cada pocos segundos solo en producción. ¿Qué mirarías?
4. ¿Cómo darías *permissions* de *backoffice* sin Django admin y sin dar acceso a la base de datos?
5. ¿Qué pasa si una *migration* no es compatible con la versión anterior del código durante un *deployment*?
