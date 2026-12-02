# 30 · *Logging*, *observability* y *debugging*

> **Objetivo:** saber qué pasa en tu aplicación, en desarrollo y en producción: configurar `logging`, *structured logs* en JSON con un ***request id*** que permite seguir una *request* por la web, Celery y los *logs*; capturar errores con **Sentry**; medir con **django-debug-toolbar** y **django-silk**; y exponer *health checks*.
>
> **Documentación oficial:** [`logging.config.dictConfig`](https://docs.python.org/3/library/logging.config.html#logging-config-dictschema) · [Handlers con rotación](https://docs.python.org/3/library/logging.handlers.html#rotatingfilehandler) · [Logging en Django](https://docs.djangoproject.com/en/6.1/topics/logging/) · [Referencia de logging](https://docs.djangoproject.com/en/6.1/ref/logging/) · [logging de Python](https://docs.python.org/3/library/logging.html) · [Sentry para Django](https://docs.sentry.io/platforms/python/integrations/django/) · [django-debug-toolbar](https://django-debug-toolbar.readthedocs.io/) · [django-silk](https://github.com/jazzband/django-silk)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada del módulo `logging`: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Lunes, 10:40. Ana escribe: *"Subí un ticket a las 10:32 y no ha aparecido"*. Abres el servidor y te encuentras con esto:

1. **Tus `print()` no están.** Los escribiste en desarrollo; en producción, la salida de tres procesos de gunicorn y dos *workers* de Celery está mezclada, sin hora, sin nivel y sin saber de qué módulo viene cada línea.
2. **Hay 40.000 líneas de esa mañana.** Las de Ana están ahí, intercaladas con las de otros cien usuarios. Y la mitad de su historia ni siquiera está en la web: el ticket lo procesó un *worker*, en otro proceso.
3. **El error que importaba nadie lo vio.** La IA devolvió un 500 a las 10:33; se registró y ya. Ningún aviso.
4. **"Va lento" no es un dato.** ¿Qué *endpoint*? ¿Cuántas *queries* hace?
5. **El orquestador (Kubernetes) reinicia el contenedor cada 5 minutos** porque cree que está muerto, cuando solo la BD estaba caída.

Cada pieza del módulo resuelve uno: ***logging*** con niveles y nombre de módulo (1), un ***request_id*** (*correlation id*) que une las líneas de una operación aunque cambie de proceso (2), **Sentry** que agrupa los errores y **te avisa** (3), **debug-toolbar** y **silk** para medir en desarrollo (4), y ***health checks*** que distinguen "el proceso está vivo" de "puede atender" (5). A todo junto se le llama ***observability***: poder responder qué pasó **sin tener que reproducirlo**.

### La idea en una imagen (1): el camino de una línea de *log*

![Un logger con nombre, un level que filtra y varios handlers, cada uno con su filter, formatter y destino](img/30-camino-log.svg)

- El **código** solo dice **qué** pasó y **con qué *level***: `logger.warning("la IA tarda: retry del ticket %s", 7)`. No decide adónde va.
- El ***logger*** tiene el nombre del módulo (`getLogger(__name__)` → `tickets.tasks`) y los mensajes **suben** por la jerarquía hasta `root`. Así puedes subir el *level* solo de `tickets` sin tocar el resto.
- Cada ***handler*** es un destino (la consola, Sentry, un archivo) con su propio *level*, sus ***filters*** (que añaden datos como el `request_id`) y su ***formatter*** (texto para ti; JSON para Loki o Datadog).
- Todo eso se configura en **un solo sitio**, el *setting* `LOGGING`, que es el `dictConfig` de la librería estándar.

### La idea en una imagen (2): un `request_id` para seguir una operación

![Angular envía X-Request-ID; Django lo pone en sus logs y en el mensaje a RabbitMQ; el worker lo restaura y lo usa en los suyos](img/30-request-id.svg)

La analogía: es **el número de expediente** que te dan al poner una reclamación. Pasa por tres departamentos, pero cualquiera de ellos, con ese número, encuentra todo lo que se ha hecho con tu caso. Técnicamente se guarda en un `ContextVar`, una variable que tiene **un valor distinto por *request*** (por *thread* o por *coroutine*), así que las *requests* simultáneas no se pisan.

| Herramienta | Responde a… | Cuándo la miras | En este curso |
|---|---|---|---|
| ***Logs*** | ¿Qué pasó, paso a paso? | Cuando investigas algo concreto | `logging` + JSON + `request_id` |
| **Errores** | ¿Qué ha fallado, cuántas veces, desde qué versión? | **Te avisa** | Sentry |
| ***Metrics*** | ¿Cuánto? (*requests*/s, latencia p95, longitud de las *queues*) | En un *dashboard*, de un vistazo | django-prometheus (§8), Flower |
| ***Traces*** | ¿En qué se fue el tiempo de esta *request*, paso a paso y entre servicios? | Cuando algo es lento | OpenTelemetry (módulo 84) |
| ***Health checks*** | ¿Está vivo? ¿Puede atender? | Lo pregunta Docker o el *load balancer* cada pocos segundos | `/health/live/` y `/health/ready/` |

### Pruébalo: dos *requests* a la vez y una *task*

Solo librería estándar. Dos *threads* hacen de *requests* simultáneas, otro hace de *worker*, y una `queue.Queue` hace de RabbitMQ.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/30-logs/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `logs_lab.py` con el código de abajo y ejecútalo con los comandos. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/30-logs && cd ~/cursos/labs/30-logs
# crea logs_lab.py con el código de abajo
python3 logs_lab.py
python3 logs_lab.py 2>&1 | grep a1f3      # solo la historia de una subida
```

```python
# logs_lab.py — dos requests a la vez y una task: el request_id une sus líneas de log
import contextvars, logging.config, queue, threading, time

request_id_var = contextvars.ContextVar("request_id", default="-")

class RequestIdFilter(logging.Filter):            # como core/logging.py
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True

logging.config.dictConfig({
    "version": 1, "disable_existing_loggers": False,
    "filters": {"request_id": {"()": RequestIdFilter}},
    "formatters": {"texto": {"format": "{levelname:7} {name:18} [{request_id}] {message}", "style": "{"}},
    "handlers": {"consola": {"class": "logging.StreamHandler", "formatter": "texto", "filters": ["request_id"]}},
    "root": {"handlers": ["consola"], "level": "INFO"},
})
broker = queue.Queue()                            # hace de RabbitMQ

def request(rid, ticket):                         # lo que hace RequestIdMiddleware + la view
    request_id_var.set(rid)
    log = logging.getLogger("tickets.views")
    log.info("subida del ticket %s", ticket)
    time.sleep(0.01)
    broker.put({"headers": {"request_id": request_id_var.get()}, "ticket": ticket})  # .delay()
    log.info("202 Accepted")

def worker():                                     # el worker de Celery, en otro proceso
    for _ in range(2):
        msg = broker.get()
        request_id_var.set(msg["headers"]["request_id"])   # task_prerun
        logging.getLogger("tickets.tasks").warning("la IA tarda: retry del ticket %s", msg["ticket"])

hilos = [threading.Thread(target=request, args=("a1f3", 7)), threading.Thread(target=request, args=("9c2e", 8)),
         threading.Thread(target=worker)]
for h in hilos: h.start()
for h in hilos: h.join()
```

```text
INFO    tickets.views      [a1f3] subida del ticket 7
INFO    tickets.views      [9c2e] subida del ticket 8
INFO    tickets.views      [a1f3] 202 Accepted
WARNING tickets.tasks      [a1f3] la IA tarda: retry del ticket 7
INFO    tickets.views      [9c2e] 202 Accepted
WARNING tickets.tasks      [9c2e] la IA tarda: retry del ticket 8
```

Y con el `grep`:

```text
INFO    tickets.views      [a1f3] subida del ticket 7
INFO    tickets.views      [a1f3] 202 Accepted
WARNING tickets.tasks      [a1f3] la IA tarda: retry del ticket 7
```

Lo que tienes que ver:

- **Las líneas salen mezcladas** (y el orden puede cambiar de una ejecución a otra), igual que en producción. Lo que no cambia es el id: **cada *thread* ve su propio valor del `ContextVar`**.
- **El código de las *views* no escribe el id**: lo añade el *filter* a cada línea. Es lo que hace `RequestIdFilter` en el §4.
- **Rómpelo a propósito:** en `worker()`, cambia la línea `request_id_var.set(...)` por `pass`. Las líneas de `tickets.tasks` salen con `[-]`: el *worker* es otro proceso y no hereda nada. Por eso hacen falta las *signals* de Celery del §4 (`before_task_publish` y `task_prerun`).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `getLogger(__name__)` | Saber de qué módulo viene cada línea y ajustar su *level* | Un *logger* global: todo mezclado, todo o nada |
| *Levels* (`INFO`, `WARNING`…) | Separar lo normal de lo grave | O no ves nada, o te ahoga el ruido |
| `%s` con argumentos (no *f-strings*) | El texto solo se construye si se va a escribir; Sentry agrupa por la plantilla | Cada mensaje es distinto: mil "errores diferentes" que son el mismo |
| `disable_existing_loggers: False` | Mantiene los *loggers* de Django y de las librerías | Desaparecen los *logs* de Django, Celery, httpx… |
| *Formatter* JSON | Cada campo se puede filtrar en Loki o Datadog | Buscar con expresiones regulares en texto libre |
| `request_id` (`ContextVar` + *filter*) | Seguir una operación entre líneas y procesos | 40.000 líneas y ninguna forma de aislar las de Ana |
| Validar el `X-Request-ID` recibido | Lo pone el cliente: puede traer `\n` | *Log injection*: líneas falsas en tus *logs* |
| Sentry | Agrupa errores, con *traceback*, versión y frecuencia, y avisa | Te enteras de los errores por los usuarios |
| debug-toolbar / silk (solo en desarrollo) | Ver las *queries* y tiempos de cada *request* | Los N+1 llegan a producción |
| `/health/live/` y `/health/ready/` | Distinguir "proceso colgado" de "dependencia caída" | El orquestador reinicia un contenedor sano porque la BD no responde |

### Dónde lo verás en Gastos

- **`core/logging.py`** (módulo 71): el `request_id_var`, el `RequestIdFilter` y el *middleware* que lee (validándolo con una *regex*) o genera el `X-Request-ID` y lo devuelve en la *response*. Y `LOGGING` en `config/settings/base.py`, con el *formatter* JSON.
- **`core/views.py` y `config/urls.py`** (módulo 83): `/health/live/` y `/health/ready/`, que usan los *healthchecks* de Docker en `compose.prod.yaml`. Por eso `prod.py` exime `^health/` de la redirección a HTTPS.
- **`config/settings/prod.py`** (módulo 83): `sentry_sdk.init(...)` solo si hay `SENTRY_DSN`.
- **`frontend/src/app/core/http/cabeceras.ts`** (módulo 80): Angular envía un `X-Request-ID` nuevo en cada *request*. En la versión ampliada (módulo 84), OpenTelemetry lleva esta idea más lejos con *traces* y su `trace_id`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué <code>logger.info("Ticket %s procesado", ticket_id)</code> y no <code>logger.info(f"Ticket {ticket_id} procesado")</code>?</summary>

Con `%s`, el texto final solo se construye si el *level* está activo (con `DEBUG` desactivado, un `logger.debug` con *f-string* formatea para nada). Y las herramientas como Sentry agrupan por la plantilla `"Ticket %s procesado"`: con la *f-string* cada mensaje es distinto y no se agrupan.
</details>

<details>
<summary>2. Pones <code>"disable_existing_loggers": True</code>. ¿Qué dejas de ver?</summary>

Los *logs* de todos los *loggers* creados antes de aplicar la configuración: los de Django (incluidos los errores 500 de `django.request`), Celery, httpx… Te quedas casi solo con los tuyos.
</details>

<details>
<summary>3. La BD se cae. ¿Qué deben responder <code>/health/live/</code> y <code>/health/ready/</code>, y por qué importa?</summary>

`live` → 200 (el proceso responde) y `ready` → 503 (no puede atender). El orquestador deja de mandarle tráfico (*readiness*) pero **no lo reinicia** (*liveness*): reiniciar no arregla la BD y solo añade caos.
</details>

<details>
<summary>4. Escribes los <i>logs</i> en <code>/app/logs/gastos.log</code> dentro de un contenedor. ¿Qué problemas tienes?</summary>

Se pierden al recrear el contenedor, nadie los rota (llenan el disco) y Docker no los ve (`docker compose logs` sale vacío). En contenedores, a *stdout*: Docker los recoge y los rota.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: las piezas de `logging` (§1), la configuración con `LOGGING` y los archivos con rotación (§2), los *logs* en JSON (§3), el `request_id` y su viaje a Celery (§4), Sentry (§5), debug-toolbar y silk (§6), los *health checks* (§7) y las *metrics* (§8).

---

## 1. Conceptos de `logging`

| Pieza | Qué es |
|---|---|
| ***Logger*** | Con nombre jerárquico (`prestamos.services`); el código escribe en él |
| ***Level*** (nivel) | `DEBUG` < `INFO` < `WARNING` < `ERROR` < `CRITICAL` |
| ***Handler*** | A dónde va el mensaje (consola, archivo, Sentry) |
| ***Formatter*** | Cómo se escribe (texto, JSON) |
| ***Filter*** | Añade datos o descarta mensajes |

Los mensajes **suben** por la jerarquía (*propagation*): lo que se escribe en `prestamos.services` llega a los *handlers* de `prestamos` y de la raíz (`root`).

```python
import logging

logger = logging.getLogger(__name__)            # siempre __name__: "prestamos.services"


def prestar(ejemplar_id, socio):
    logger.info("Préstamo solicitado ejemplar=%s socio=%s", ejemplar_id, socio.pk)
    try:
        ...
    except EjemplarNoDisponible:
        logger.warning("Ejemplar %s no disponible", ejemplar_id)
        raise
    except Exception:
        logger.exception("Error inesperado al prestar")   # nivel ERROR + traceback
        raise
```

- Usa **`%s` con argumentos**, no *f-strings*: el texto solo se construye si el *level* está activo, y herramientas como Sentry agrupan por plantilla.
- `logger.exception` solo dentro de un `except`.
- ¿Qué *level*? `DEBUG` detalles para depurar; `INFO` *events* de negocio normales ("importación terminada: 312 movimientos"); `WARNING` algo raro pero controlado (un *retry*); `ERROR` algo falló y afecta al usuario.

## 2. Configuración

Es la configuración completa, y no arranca hasta que instales `python-json-logger` (§3) y crees `core/logging.py` (§4): sin ellos, uvicorn (y cualquier `manage.py`) falla al arrancar con `ValueError: Unable to configure filter 'request_id'`. Léela ahora y aplícala al terminar el §4.

```python
# base.py
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,                  # ⚠️ si es True, silencias los loggers de Django y librerías
    "filters": {
        "request_id": {"()": "core.logging.RequestIdFilter"},
    },
    "formatters": {
        "texto": {"format": "{asctime} {levelname} {name} [{request_id}] {message}", "style": "{"},
        "json": {"()": "pythonjsonlogger.json.JsonFormatter",
                 "fmt": "%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s"},
    },
    "handlers": {
        "consola": {
            "class": "logging.StreamHandler",
            "formatter": env("LOG_FORMAT", default="texto"),    # "json" en producción
            "filters": ["request_id"],
        },
    },
    "root": {"handlers": ["consola"], "level": "INFO"},
    "loggers": {
        "django": {"level": "INFO"},
        "django.db.backends": {"level": env("SQL_LOG_LEVEL", default="WARNING")},   # DEBUG = ver todo el SQL
        "celery": {"level": "INFO"},
        "httpx": {"level": "WARNING"},
        # Nuestras apps no tienen entrada: usan el level de root y, por propagation, su handler
    },
}
```

Con esta configuración, ¿sale cada línea en la consola?

| Llamada | ¿Sale? | Por qué |
|---|---|---|
| `getLogger("prestamos.services").info(…)` | Sí | Sin configuración propia: usa el *level* de `root` (`INFO`) y sube (*propagation*) hasta su *handler* |
| `getLogger("prestamos.services").debug(…)` | No | `DEBUG` está por debajo de `INFO` |
| `getLogger("httpx").info(…)` | No | Su *logger* está en `WARNING`: se descarta antes de subir |
| `getLogger("django.db.backends").debug(…)` con `SQL_LOG_LEVEL=DEBUG` (y `DEBUG=True`) | Sí | Pasa su *logger*, y el *handler* no tiene *level* propio |

Tres claves de `dictConfig` que no se explican solas:

- `"class"` (en los *handlers*): la clase del *handler*. `"()"` (en *filters* y *formatters*): "construye el objeto llamando a esto"; hace falta cuando no es la clase por defecto de `logging`.
- `"style": "{"`: la plantilla usa `{campo}` en vez de `%(campo)s`.
- En el *formatter* JSON, `fmt` no da formato: solo dice **qué campos** del registro entran en el JSON.

`LOGGING` es exactamente el diccionario que acepta `logging.config.dictConfig()` de la librería estándar: Django se lo pasa al arrancar. Todo lo que sepas de `dictConfig` vale aquí (y lo que no encuentres en la documentación de Django, búscalo en la de Python).

### ¿Consola o archivos?

En *containers*, **escribe en la salida estándar** (*stdout*, la consola), no en archivos: Docker y la plataforma recogen la salida, la rotan (en el proyecto, `max-size: 10m` y `max-file: 3` en el *compose*, módulo 64) y la envían a donde toque. Es la práctica *12-factor*: la app no decide dónde acaban sus *logs*.

Si despliegas **sin *containers*** (gunicorn con systemd en un servidor), o te piden un archivo además de la consola, usa un *handler* que **rote**: un archivo que crece sin límite acaba llenando el disco.

```python
# settings/prod.py (sin Docker): además de la consola
LOGGING["handlers"] |= {
    "archivo": {
        "class": "logging.handlers.RotatingFileHandler",   # rota por TAMAÑO
        "filename": BASE_DIR / "logs" / "gastos.log",
        "maxBytes": 10 * 1024 * 1024,                       # 10 MB por archivo
        "backupCount": 5,                                   # gastos.log.1 … gastos.log.5; el 6º se borra
        "encoding": "utf-8",
        "formatter": "json",
        "filters": ["request_id"],
    },
    "errores": {
        "class": "logging.handlers.TimedRotatingFileHandler",   # rota por TIEMPO
        "filename": BASE_DIR / "logs" / "errores.log",
        "when": "midnight",                                 # uno por día: errores.log.2026-10-18…
        "backupCount": 30,                                  # 30 días
        "encoding": "utf-8",
        "formatter": "texto",
        "level": "ERROR",                                   # este archivo solo recibe ERROR y CRITICAL
    },
}
LOGGING["root"]["handlers"] = ["consola", "archivo", "errores"]
```

- **Comprobado** con `dictConfig` y `maxBytes` diminuto: 20 mensajes producen `gastos.log`, `gastos.log.1`, `.2` y `.3` (los más antiguos se borran), y `errores.log` solo contiene el `ERROR`.
- ⚠️ **Varios procesos escribiendo el mismo archivo** (gunicorn con 3 *workers*, Celery): cada proceso rota por su cuenta y se pisan, perdiendo líneas. Con varios procesos, usa la consola y que rote otro (journald con systemd, Docker), o `WatchedFileHandler` y `logrotate` del sistema, que rota desde fuera y el *handler* reabre el archivo.
- `level` en un *handler* filtra lo que **ese** destino recibe; en un *logger*, lo que se emite. Un mensaje `INFO` de `tickets` llega a la consola y a `gastos.log`, pero no a `errores.log`.

Con el *logger* `django.db.backends` en *level* `DEBUG` (`SQL_LOG_LEVEL=DEBUG`), Django escribe cada *query*; pero solo las registra si además el *setting* `DEBUG = True`. Útil puntualmente; para analizar *queries*, mejor las herramientas de la sección 6.

## 3. *Structured logs* (JSON)

En producción, los *logs* los lee una máquina (Grafana Loki, Datadog, CloudWatch): en JSON cada campo se puede filtrar.

```bash
uv add python-json-logger
```

```python
logger.info("Ticket procesado", extra={"ticket_id": t.pk, "duracion_ms": 1840, "proveedor_ia": "gemini"})
# {"asctime": "...", "levelname": "INFO", "name": "tickets.tasks", "request_id": "...",
#  "message": "Ticket procesado", "ticket_id": 42, "duracion_ms": 1840, "proveedor_ia": "gemini"}
```

## 4. *Request id* (*correlation id*)

Con muchas *requests* a la vez, los *logs* se mezclan. Asignar un id a cada *request* (y propagarlo a las *tasks* que encola) permite seguir **una operación completa**.

La mitad ya la tienes: el `RequestIdMiddleware` del módulo 16 guarda el id en `request_id_var` (un `ContextVar`) y lo devuelve en la *header* `X-Request-ID`. Falta el *filter* que lo pone en cada línea de *log*:

```python
# core/logging.py
import logging

from .middleware import request_id_var  # lo fija RequestIdMiddleware (módulo 16)


class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True
```

`ContextVar` (no una variable global ni `threading.local`) funciona tanto con *threads* como con código asíncrono.

> 📝 Este `import` explica por qué el `LoginRequeridoMiddleware` del módulo 14 vive en su propio archivo, `core/login_requerido.py`. Django configura el *logging* **antes** de cargar las *apps*, y el *filter* importa `core/middleware.py`. Si ese archivo importara también el *middleware* de *auth* de Django, que necesita los *models* de usuarios, la carga fallaría con un error poco claro: `Unable to configure filter 'request_id'`. `core/middleware.py` solo importa cosas que no tocan *models*.

> ⚠️ El `X-Request-ID` que llega lo pone **el cliente**: si lo escribes tal cual en los *logs*, un `\n` permite inyectar líneas falsas (*log injection*): `x\nINFO admin ha entrado`. Por eso el `RequestIdMiddleware` del módulo 16 solo lo acepta si tiene forma de id (`^[A-Za-z0-9-]{1,64}$`) y si no genera uno nuevo. Lo tienes en la solución.

Propagarlo a Celery con *signals* de Celery:

```python
# core/celery_signals.py — propagar el id de petición a las tareas de Celery (módulo 30)
from celery.signals import before_task_publish, task_postrun, task_prerun

from .middleware import request_id_var


@before_task_publish.connect(dispatch_uid="request_id_publicar")
def anadir_request_id(headers=None, **kwargs):
    # Se ejecuta en el proceso que ENCOLA (la petición): viaja en las cabeceras del mensaje
    if headers is not None:
        headers["request_id"] = request_id_var.get()


@task_prerun.connect(dispatch_uid="request_id_ejecutar")
def recuperar_request_id(task=None, **kwargs):
    # Se ejecuta en el worker: las cabeceras propias aparecen como atributos de task.request
    task._request_id_token = request_id_var.set(getattr(task.request, "request_id", None) or "-")


@task_postrun.connect(dispatch_uid="request_id_limpiar")
def limpiar_request_id(task=None, **kwargs):
    token = getattr(task, "_request_id_token", None)
    if token is not None:
        request_id_var.reset(token)  # el siguiente mensaje del mismo proceso no lo hereda
        task._request_id_token = None
```

Dos ajustes más: importa el módulo en `CoreConfig.ready()` (si nadie lo importa, las *signals* no se conectan) y `CELERY_WORKER_HIJACK_ROOT_LOGGER = False`, porque por defecto el *worker* sustituye la configuración de *logging* por la suya, sin `request_id`.

Y en Angular, un *interceptor* puede enviar `X-Request-ID` (módulo 51) para enlazar un error de la interfaz con los *logs* del servidor.

> ⚠️ El `request_id` no llega al cuerpo de una `StreamingHttpResponse`: lo explica "El contexto dentro de un *streaming*", justo abajo.

### El contexto dentro de un *streaming*

`RequestIdMiddleware` fija el id antes de la *view* y lo restaura en su `finally`, al volver. Para una respuesta normal es justo lo que quieres. Pero el cuerpo de un `StreamingHttpResponse` (el CSV del módulo 04, el SSE del 24) **no se genera en la *view***: se genera después, mientras el servidor lo envía, cuando todos los *middleware* ya han vuelto. Un log escrito al final de una exportación a CSV saldría con el id `-`. Y no es solo el id: la zona horaria y el idioma activos (`timezone.activate`, `translation.activate`) viven en `asgiref.Local`, que también usa *contextvars*, y para entonces pueden ser otros.

La solución es copiar el contexto **al crear la respuesta** y generar cada trozo dentro de esa copia:

```python
# core/streaming.py
import contextvars


def con_el_contexto_de_la_peticion(trozos):
    # Una función normal y no un generador: si lo fuera, esta línea no se ejecutaría al llamarla,
    # sino en el primer next(), ya fuera de la view, y copiaría el contexto equivocado
    contexto = contextvars.copy_context()

    def generar():
        iterador = iter(trozos)
        while True:
            try:
                yield contexto.run(next, iterador)
            except StopIteration:
                return

    return generar()
```

```python
# catalogo/archivos.py
return StreamingHttpResponse(con_el_contexto_de_la_peticion(filas_prestamos()), content_type="text/csv", ...)
```

> 🔎 **Comprobado:** si el envoltorio es un generador (`def …: contexto = copy_context(); … yield …`), no arregla nada: el test sigue viendo `-`. Es la trampa del propio problema: el cuerpo de un generador no se ejecuta al llamarlo, sino en la primera vuelta. El test que lo vigila crea las dos versiones "en la *view*", restaura el id como haría el *middleware* y las consume después: sin el envoltorio sale `-`, con él, el id de la petición.

Lo que **sí** sobrevive sin hacer nada: la conexión a la base de datos (Django la cierra con `request_finished`, que se dispara al terminar de enviar, no al volver de la *view*). Lo que **no**: un `transaction.atomic()` abierto en la *view* (se cerró al volver: un generador que escribe en la BD lo hace fuera de esa transacción) y cualquier `with` de la *view* en general. En Gastos, el chat del asistente en *streaming* (módulo 97) tiene el mismo problema con el `request_id` del mensaje de error, y lo resuelve igual, en su versión asíncrona.

## 5. Sentry: errores en producción

Los *logs* te dicen qué pasó si los buscas; **Sentry te avisa**: agrupa excepciones, muestra *traceback*, variables, la *request*, el usuario, la versión desplegada (*release*) y cuántas veces ocurre. Tiene plan gratuito (módulo 68).

```bash
uv add "sentry-sdk[django,celery]"
```

```python
# prod.py
import sentry_sdk

sentry_sdk.init(
    dsn=env("SENTRY_DSN"),   # DSN (data source name): la URL de tu proyecto en Sentry, con su clave
    environment=env("ENTORNO", default="produccion"),
    release=env("GIT_SHA", default=None),            # para saber qué despliegue introdujo el error
    traces_sample_rate=0.1,                          # 10 % de peticiones con medición de rendimiento
    # Por defecto NO envía datos personales (usuario, cookies, IP). Para afinar qué se recoge:
    # data_collection={"user_info": False, "http_bodies": []}
)
```

> 🔎 **Comprobado (sentry-sdk 2.72, octubre de 2026):** `send_default_pii` está **obsoleto** y lanza un `DeprecationWarning`; lo sustituye `data_collection`, un diccionario por categorías (datos del usuario, *cookies*, *headers*, *bodies* HTTP, variables locales…). Si no pasas ninguno de los dos, el SDK (*Software Development Kit*) se comporta como `send_default_pii=False`, que es lo que quieres.

La integración con Django y Celery se activa sola al detectar los paquetes. Errores no capturados → Sentry; `logger.error(...)` también se envía como evento.

```python
sentry_sdk.set_tag("hogar_id", hogar.pk)                      # para filtrar
sentry_sdk.capture_exception(exc)                             # una excepción controlada que quieres ver
```

Sentry tiene también SDK para Angular (`@sentry/angular`): mismo proyecto, errores del *frontend* y del *backend* enlazados.

## 6. *Debugging* y medir en desarrollo

### django-debug-toolbar

Panel en páginas HTML (admin, *browsable API* de DRF) con *queries* SQL (y duplicadas), tiempos, *cache*, *signals*, *templates*.

```bash
uv add --dev django-debug-toolbar
```

```python
# dev.py
INSTALLED_APPS += ["debug_toolbar"]
MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware", *MIDDLEWARE]
INTERNAL_IPS = ["127.0.0.1"]   # la toolbar solo se muestra a estas IPs; si no la ves, mira request.META["REMOTE_ADDR"]

# config/urls.py
if settings.DEBUG:
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
```

### django-silk

Para una **API** (*responses* JSON, sin HTML donde pintar la barra) es más útil **silk**: registra cada *request* con sus *queries* SQL y tiempos, y lo muestra en `/silk/`.

```bash
uv add --dev django-silk
```

```python
INSTALLED_APPS += ["silk"]
MIDDLEWARE = ["silk.middleware.SilkyMiddleware", *MIDDLEWARE]
urlpatterns += [path("silk/", include("silk.urls", namespace="silk"))]
```

Llama desde Angular a tu API y revisa en `/silk/` qué *endpoint* lanza 80 *queries*.

### Otras herramientas

- `connection.queries` y `assertNumQueries` (módulo 31).
- `FETCH_RAISE` de Django 6.1 (módulo 09) en *tests*: convierte cualquier *lazy query* no prevista en un error.
- `breakpoint()` + `pdb`, o el *debugger* de VS Code/PyCharm (con uvicorn sin `--reload` o *attach*).
- `uv run python manage.py shell` (con *imports* automáticos desde Django 5.2) para probar *queries*.
- `EXPLAIN ANALYZE`: `print(qs.explain(analyze=True))` (módulo 11).

## 7. *Health checks*

El orquestador (Kubernetes, el *load balancer*, el `healthcheck` de Docker) necesita saber si la aplicación está viva (*liveness*) y lista (*readiness*):

```python
# core/views.py
from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.core.cache import cache
from django.http import JsonResponse


@login_not_required                           # módulo 14: el orquestador no tiene sesión
def health_live(request):                     # ¿el proceso responde?
    return JsonResponse({"ok": True})


@login_not_required
def health_ready(request):                    # ¿puede atender? (BD y caché)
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

Quién pregunta a cada una, y qué hace si falla:

| Quién pregunta | A qué | Si falla… |
|---|---|---|
| Kubernetes, *liveness probe* | `/health/live/` | **Reinicia** el contenedor |
| Kubernetes, *readiness probe*; el *load balancer*; Caddy | `/health/ready/` | Deja de enviarle tráfico; no reinicia |
| Docker Compose, `healthcheck` | `/health/ready/` | Lo marca *unhealthy* y **no reinicia**: los servicios con `depends_on: condition: service_healthy` esperan |

Por eso la BD caída no debe tumbar `live`: un orquestador que reinicia mataría un proceso sano. Con Compose solo, nadie reinicia por la sonda.

Cuatro condiciones: sin *authentication* (el `@login_not_required` de arriba), sin datos sensibles (solo `ok`/`error`, nunca el mensaje de la excepción), fuera del *access log* y fuera del *throttling*. Las dos últimas, a continuación.

### Fuera del *access log*

El `healthcheck` de Docker pregunta por `/health/ready/` cada 30 segundos: unas 2.900 líneas al día por contenedor, todas iguales, que entierran las que importan. Un filtro de *logging* las calla en los *loggers* que escriben una línea por petición, y **solo si van bien**: una sonda que responde 503 es justo lo que quieres ver.

```python
# core/logging.py
class SinSondasDeSalud(logging.Filter):
    SONDA = re.compile(r'"?(?:GET|HEAD) /health/\S* (?:HTTP/[\d.]+"? )?2\d\d\b')

    def filter(self, record):
        return not self.SONDA.search(record.getMessage())
```

Calla `"GET /health/ready/ HTTP/1.1" 200 21` (runserver, gunicorn) y `127.0.0.1:5123 - "GET /health/live/ HTTP/1.1" 200` (uvicorn). Deja pasar `"GET /health/ready/ HTTP/1.1" 503 34` y cualquier otra ruta.

```python
# config/settings/base.py
ACCESS_LOG = {"handlers": ["consola"], "filters": ["sin_sondas"], "propagate": False}
LOGGING = {
    ...
    "filters": {
        "request_id": {"()": "core.logging.RequestIdFilter"},
        "sin_sondas": {"()": "core.logging.SinSondasDeSalud"},
    },
    "loggers": {
        ...
        "django.server": ACCESS_LOG,           # runserver
        "uvicorn.access": ACCESS_LOG,          # uvicorn: en desarrollo y, con gunicorn, en producción
        "gunicorn.access": ACCESS_LOG,
    },
}
```

> 🔎 **Comprobado:** con solo `{"filters": ["sin_sondas"]}` en cada *logger*, con *gunicorn* en producción **el *access log* desaparece entero**, no solo las sondas. Al declarar un *logger*, `dictConfig` le **quita los *handlers* que ya tuviera** (los que acababa de poner `UvicornWorker`), y como uvicorn desactiva la propagación de `uvicorn.access`, sus líneas no llegaban a ninguna parte. Por eso cada *logger* lleva su *handler* y `propagate: False` explícitos (y de paso el *access log* sale con el mismo formato que el resto: JSON en producción). Un test lo vigila: `logging.getLogger("uvicorn.access").handlers` no puede estar vacío.

En Gastos, además, las trazas de OpenTelemetry tampoco incluyen las sondas: `DjangoInstrumentor().instrument(excluded_urls="health/live,health/ready")` (módulo 84).

### Fuera del *throttling*

El *throttling* de DRF (módulo 36) no las toca: son *views* de Django, no de DRF. El peligro está en el *proxy*: si nginx limita por IP todo lo que pasa por él, las sondas del *load balancer* (siempre desde la misma IP, cada pocos segundos) acaban recibiendo 429 y el *load balancer* saca de servicio una instancia sana. En la configuración del módulo 65, `/health/` tiene su propio `location`, sin `limit_req` y con `access_log off`.

## 8. *Metrics* (para ir más allá)

*Logs* = qué pasó; errores = qué falló; ***metrics*** = cuánto (*requests*/segundo, latencia p95, longitud de las *queues*; p95 = el 95 % de las *requests* tarda eso o menos: describe a los usuarios lentos, que la media esconde). **django-prometheus** expone *metrics* que Grafana puede dibujar. En el proyecto nos bastará con Sentry (*performance* incluida) y Flower para Celery.

---

## ❌ Errores típicos

- `print()` en vez de `logging`.
- `disable_existing_loggers: True` (desaparecen los *logs* de Django).
- *f-strings* en mensajes de *log*.
- Registrar contraseñas, *tokens*, *headers* `Authorization` o datos personales.
- Capturar excepciones y no registrarlas (`except Exception: pass`).
- debug-toolbar o silk activos en producción.
- Escribir *logs* en archivos dentro de un *container*.

---

## 🏋️ Ejercicio

1. Configura `LOGGING` con formato texto en desarrollo y JSON en producción (`LOG_FORMAT`).
2. Implementa el *middleware* de `request_id`, devuélvelo en la *header* y propágalo a Celery. Comprueba que el *log* de una *task* lleva el id de la *request* que la encoló.
3. Crea una cuenta gratuita de Sentry, provoca un error en una *view* y otro en una *task*, y míralos.
4. Instala silk, recorre la API y encuentra el *endpoint* con más *queries*.
5. Añade `/health/live/` y `/health/ready/` y prueba a parar PostgreSQL.

<details>
<summary>Solución</summary>

```bash
uv add python-json-logger "sentry-sdk[django,celery]"
uv add --dev django-silk django-debug-toolbar
```

**1. `LOGGING`** en `base.py`. `LOG_FORMAT=json` en el `.env` de producción. `weasyprint` y `fontTools` a `WARNING`, porque en `INFO` escriben una línea por cada paso de cada PDF:

```python
# ── Logging (módulo 30) ──
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,  # ⚠️ con True silenciarías los loggers de Django y librerías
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
            "formatter": env("LOG_FORMAT", default="texto"),  # "json" en producción
            "filters": ["request_id"],
        },
    },
    "root": {"handlers": ["consola"], "level": "INFO"},
    "loggers": {
        "django": {"level": "INFO"},
        "django.db.backends": {"level": env("SQL_LOG_LEVEL", default="WARNING")},
        "celery": {"level": "INFO"},
        "httpx": {"level": "WARNING"},
        "weasyprint": {"level": "WARNING"},  # INFO es muy ruidoso (cada paso del PDF)
        "fontTools": {"level": "WARNING"},
    },
}
```

```text
2026-10-20 00:29:37,498 INFO catalogo.tasks [peticion-de-prueba-42] Completando libro 137 …
```

**2. *Request id*.** El *middleware* del módulo 16. Fíjate en `ID_VALIDO`: es la validación del aviso del §4 contra la *log injection*:

```python
# core/middleware.py
request_id_var = contextvars.ContextVar("request_id", default="-")
ID_VALIDO = re.compile(r"^[A-Za-z0-9-]{1,64}$")


class RequestIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        recibido = request.headers.get("X-Request-ID", "")
        # Viene del cliente: solo si tiene forma de id (si no, inyectaría texto en los logs)
        request_id = recibido if ID_VALIDO.match(recibido) else uuid.uuid4().hex
        request.id = request_id
        token = request_id_var.set(request_id)  # accesible desde los logs (módulo 30)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = request_id
        return response
```

`core/logging.py` y `core/celery_signals.py` como arriba, y:

```python
# core/apps.py
class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from . import celery_signals, lookups  # noqa: F401  ← registran lookups y signals al arrancar
```

```python
# base.py, con el resto de CELERY_*
CELERY_WORKER_HIJACK_ROOT_LOGGER = False  # el worker usa nuestro LOGGING (con request_id)
```

Para comprobarlo, la *task* del módulo 27 escribe un *log* al empezar (`logger.info("Completando libro %s (ISBN %s) desde Open Library", libro_id, libro.isbn)`). Con el *worker* arrancado, lanza la *action* del admin enviando tú el id:

```bash
uv run celery -A config worker -l info                     # terminal 1
uv run python manage.py shell -c "
from django.test import Client
from usuarios.models import Usuario
from catalogo.models import Libro
c = Client(SERVER_NAME='localhost'); c.force_login(Usuario.objects.filter(is_superuser=True).first())
r = c.post('/admin/catalogo/libro/', {'action': 'completar_desde_openlibrary',
           '_selected_action': [Libro.objects.first().pk]}, headers={'x-request-id': 'peticion-de-prueba-42'})
print(r.status_code, r.headers['X-Request-ID'])"
```

En el *log* del *worker* (comprobado con RabbitMQ):

```text
… INFO catalogo.tasks [peticion-de-prueba-42] Completando libro 137 (ISBN 9788448889920) desde Open Library
… INFO celery.app.trace [peticion-de-prueba-42] Task catalogo.tasks.completar_desde_openlibrary[42a9…] succeeded …
```

**3. Sentry.** En `prod.py`, solo si hay DSN (*Data Source Name*, así el proyecto arranca sin cuenta):

```python
# ── Sentry (módulo 30): solo si hay DSN ──
if SENTRY_DSN := env("SENTRY_DSN", default=""):  # noqa: F405
    import sentry_sdk

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=env("ENTORNO", default="produccion"),  # noqa: F405
        release=env("GIT_SHA", default=None),  # noqa: F405
        traces_sample_rate=0.1,
    )
```

Con tu cuenta, crea un proyecto Django en sentry.io, copia el DSN y provoca los dos errores desde `shell` con `SENTRY_DSN=… DJANGO_SETTINGS_MODULE=config.settings.prod`, o temporalmente en `dev.py`: una *view* que haga `1 / 0` y `procesar_ticket` sobre un ticket ilegible (módulo 26). Los *tests* de abajo hacen lo mismo sin cuenta, con un *transport* que guarda los *events* en una lista.

**4. silk** (y debug-toolbar), solo en `dev.py` y desactivable:

```python
# config/settings/dev.py
# USAR_SILK=0 para desactivarlo: silk guarda CADA petición en la BD (sin BD, nada responde)
if env.bool("USAR_SILK", default=True):  # noqa: F405
    INSTALLED_APPS += ["debug_toolbar", "silk"]  # noqa: F405
    MIDDLEWARE = [  # noqa: F405
        "debug_toolbar.middleware.DebugToolbarMiddleware",
        "silk.middleware.SilkyMiddleware",
        *MIDDLEWARE,  # noqa: F405
    ]
    INTERNAL_IPS = ["127.0.0.1"]
```

```python
# config/urls.py
if "silk" in settings.INSTALLED_APPS:  # solo con dev.py
    urlpatterns += [
        path("__debug__/", include("debug_toolbar.urls")),
        path("silk/", include("silk.urls", namespace="silk")),
    ]
```

`uv run python manage.py migrate` (silk tiene tablas), recorre la API y ordena en `/silk/requests/` por número de *queries*, o desde el `shell`:

```python
from silk.models import Request
for r in Request.objects.order_by("-num_sql_queries")[:4]:
    print(f"{r.num_sql_queries:4d} consultas  {r.time_taken:7.1f} ms  {r.path}")
#    5 consultas    161.5 ms  /catalogo/libros/
#    5 consultas    128.9 ms  /admin/catalogo/libro/
#    5 consultas     44.7 ms  /catalogo/v2/libros/
#    4 consultas    295.6 ms  /catalogo/v2/libros/exportar/
```

Ningún *endpoint* pasa de 5 *queries*: es el trabajo del módulo 09 (`para_listado`, `select_related`). Para ver a silk "cazar" algo, quita el `prefetch_related("autores", "generos")` de `para_listado` y repite: `/catalogo/libros/` pasa de 5 a unas 60 *queries* (comprobado), varias por cada uno de los 20 libros de la página.

**5. Health checks:**

```python
# core/views.py
# ── módulo 30: health checks ── (login_not_required, en el import de django.contrib.auth.decorators)
from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402


@login_not_required  # módulo 14: el orquestador no tiene sesión
def health_live(request):  # ¿el proceso responde? (no toca nada más)
    return JsonResponse({"ok": True})


@login_not_required
def health_ready(request):  # ¿puede atender? (BD y caché)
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

```python
# config/urls.py
    path("health/live/", core_views.health_live, name="health_live"),
    path("health/ready/", core_views.health_ready, name="health_ready"),
```

```bash
USAR_SILK=0 DJANGO_SETTINGS_MODULE=config.settings.dev uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
curl localhost:8000/health/ready/        # {"db": "ok", "cache": "ok"} 200
docker compose stop db
curl localhost:8000/health/live/         # {"ok": true} 200
curl localhost:8000/health/ready/        # {"db": "error", "cache": "ok"} 503
docker compose start db
curl localhost:8000/health/ready/        # {"db": "ok", "cache": "ok"} 200  (se recupera solo)
```

> 🔎 Con silk activo, **todo** da 500 sin base de datos, incluido `/health/live/`: silk guarda cada *request* en la BD. Por eso `USAR_SILK=0` para esta prueba (y por eso silk nunca va a producción). En `prod.py`, añade `r"^health/"` a `SECURE_REDIRECT_EXEMPT`: las sondas internas llegan por HTTP.

**Tests:**

```python
"""Ejercicio del módulo 30: request_id en logs y en Celery, JSON, health checks y Sentry."""

import json
import logging
from types import SimpleNamespace

import pytest
import sentry_sdk
from django.db import connection
from django.http import HttpResponse
from django.urls import path
from pythonjsonlogger.json import JsonFormatter

from core.celery_signals import anadir_request_id, limpiar_request_id, recuperar_request_id
from core.logging import RequestIdFilter
from core.middleware import request_id_var

pytestmark = pytest.mark.django_db


def vista_que_registra(request):
    logging.getLogger("prestamos.services").info("Préstamo solicitado")
    return HttpResponse("ok")


def vista_que_falla(request):
    raise ZeroDivisionError("ups")


urlpatterns = [path("registra/", vista_que_registra), path("falla/", vista_que_falla)]


# ── 2. El id de petición en cada línea de log ──
@pytest.mark.urls(__name__)
def test_el_log_lleva_el_id_de_la_peticion(client, caplog):
    caplog.handler.addFilter(RequestIdFilter())  # como el handler "consola" de LOGGING
    r = client.get("/registra/", headers={"x-request-id": "angular-1234"})
    assert r["X-Request-ID"] == "angular-1234"
    (registro,) = [x for x in caplog.records if x.name == "prestamos.services"]
    assert registro.request_id == "angular-1234"


@pytest.mark.urls(__name__)
def test_un_id_malicioso_se_sustituye(client):
    r = client.get("/registra/", headers={"x-request-id": "x\nINFO falso: admin ha entrado"})
    assert len(r["X-Request-ID"]) == 32 and "\n" not in r["X-Request-ID"]  # uno nuevo


def test_fuera_de_una_peticion_el_id_es_un_guion():
    registro = logging.LogRecord("x", logging.INFO, __file__, 1, "hola", None, None)
    RequestIdFilter().filter(registro)
    assert registro.request_id == "-"


def test_formato_json_con_campos_extra():
    formato = JsonFormatter("%(asctime)s %(levelname)s %(name)s %(request_id)s %(message)s")
    registro = logging.LogRecord(
        "tickets.tasks", logging.INFO, __file__, 1, "Ticket procesado", None, None
    )
    registro.request_id = "abc"
    registro.ticket_id = 42  # lo que añade extra={"ticket_id": 42}
    linea = json.loads(formato.format(registro))
    assert linea["request_id"] == "abc" and linea["ticket_id"] == 42
    assert linea["message"] == "Ticket procesado" and linea["levelname"] == "INFO"


# ── 2. Propagación a Celery (las signals, sin broker) ──
def test_el_id_viaja_en_las_cabeceras_y_se_recupera_en_el_worker():
    token = request_id_var.set("peticion-7")  # estamos "dentro" de la petición
    cabeceras = {}
    anadir_request_id(headers=cabeceras)
    request_id_var.reset(token)
    assert cabeceras == {"request_id": "peticion-7"}

    # en el worker, las cabeceras propias llegan como atributos de task.request
    tarea = SimpleNamespace(request=SimpleNamespace(request_id="peticion-7"))
    recuperar_request_id(task=tarea)
    assert request_id_var.get() == "peticion-7"
    limpiar_request_id(task=tarea)
    assert request_id_var.get() == "-"  # el siguiente mensaje no lo hereda


# ── 5. Health checks ──
def test_health_live_y_ready(client):
    assert client.get("/health/live/").json() == {"ok": True}
    assert client.get("/health/ready/").json() == {"db": "ok", "cache": "ok"}


def test_ready_da_503_sin_base_de_datos(client, mocker):
    mocker.patch.object(connection, "cursor", side_effect=Exception("BD caída"))
    r = client.get("/health/ready/")
    assert r.status_code == 503 and r.json() == {"db": "error", "cache": "ok"}
    assert client.get("/health/live/").status_code == 200  # el proceso sigue vivo


# ── 3. Sentry (sin cuenta: un transporte que guarda los eventos en una lista) ──
class TransporteDePrueba(sentry_sdk.transport.Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.eventos = []

    def capture_envelope(self, envelope):
        self.eventos += [item.payload.json for item in envelope.items if item.type == "event"]


@pytest.fixture
def sentry():
    transporte = TransporteDePrueba()
    sin_sentry = sentry_sdk.get_client()
    sentry_sdk.init(dsn="https://clave@sentry.example/1", transport=transporte)
    yield transporte
    # sentry_sdk.init() sin DSN no lo apaga del todo: crea un cliente que deja las integraciones (Django, Celery)
    # activas para el resto de tests. Con el cliente de antes, no hacen nada
    sentry_sdk.get_global_scope().set_client(sin_sentry)


@pytest.mark.urls(__name__)
def test_un_error_en_una_vista_llega_a_sentry(client, sentry):
    client.raise_request_exception = False
    assert client.get("/falla/", headers={"x-request-id": "rid-99"}).status_code == 500
    sentry_sdk.flush()
    (evento,) = sentry.eventos
    excepcion = evento["exception"]["values"][-1]
    assert excepcion["type"] == "ZeroDivisionError" and excepcion["value"] == "ups"
    assert evento["transaction"] == "/falla/"  # agrupa por ruta
    assert evento.get("user") is None  # sin datos personales: es lo que hace por defecto


def test_un_error_en_una_tarea_llega_a_sentry(sentry, celery_sin_propagar, mocker):
    from tickets.models import Ticket
    from tickets.tasks import procesar_ticket

    ticket = Ticket.objects.create(texto="ilegible")
    procesar_ticket.apply(args=[ticket.pk])  # ValueError dentro de la tarea
    sentry_sdk.flush()
    tipos = [e["exception"]["values"][-1]["type"] for e in sentry.eventos]
    assert "ValueError" in tipos
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Por qué `logger = logging.getLogger(__name__)` y no un *logger* global?
2. ¿Qué ventajas tienen los *logs* en JSON?
3. ¿Qué es un *correlation id* y cómo lo propagas a *tasks* asíncronas?
4. ¿Qué aporta Sentry frente a leer *logs*?
5. ¿Cómo detectarías un N+1 en una API sin HTML?
6. ¿Diferencia entre *liveness* y *readiness*?
