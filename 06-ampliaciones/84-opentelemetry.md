# 84 · Ampliación: OpenTelemetry y Grafana

> **Objetivo:** ver **por dentro** lo que hace Gastos en producción. Hasta ahora había *logs* sueltos (módulo 30) y errores en Sentry (módulo 83): sabías *que* algo iba mal, pero no *dónde*. Con **OpenTelemetry** cada *request* deja una ***trace*** que la sigue de la web a RabbitMQ, al *worker* de OCR, a la IA y de vuelta al WebSocket, con lo que tarda cada paso; las ***metrics*** dicen cómo va el sistema en conjunto; y cada línea de *log* lleva el `trace_id` de su *trace*. Todo se ve en **Grafana**: en local con su *stack* completo (Tempo, Loki, Prometheus), en producción con **Grafana Cloud**, gratis. Sin tocar la lógica de negocio (*business logic*) y **apagado por defecto**: sin `OTEL_ENABLED=true`, Gastos se comporta igual que en el módulo 83.
>
> **Parte 6 · Ampliaciones.** Este módulo parte del Gastos terminado en el módulo 83 (`code_base/2.proyecto-final-gastos/`) y **no lo modifica**: el resultado está en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en los *commits* `84` (el cuerpo del módulo, «84: OpenTelemetry y Grafana») y `84 ejercicios` de ese repo (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 23 (*cache*), 26 (Celery), 30 (*logs* y Sentry), 31 (tests), 64 (Docker), 66 (CI/CD), 68 (producción gratis), 74 (tickets), 77 (*dashboard*), 79 (soporte), 83 (producción).
>
> **Documentación oficial:** [OpenTelemetry: concepts](https://opentelemetry.io/docs/concepts/) · [OpenTelemetry para Python](https://opentelemetry.io/docs/languages/python/) · [*Instrumentations* de Python](https://opentelemetry-python-contrib.readthedocs.io/) · [*Environment variables* del SDK](https://opentelemetry.io/docs/specs/otel/configuration/sdk-environment-variables/) · [*Semantic conventions* HTTP](https://opentelemetry.io/docs/specs/semconv/http/http-spans/) · [El *collector*](https://opentelemetry.io/docs/collector/) · [*Tail sampling*](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/processor/tailsamplingprocessor) · [Grafana Tempo](https://grafana.com/docs/tempo/latest/) · [Loki y OTLP](https://grafana.com/docs/loki/latest/send-data/otel/) · [Prometheus: OTLP](https://prometheus.io/docs/guides/opentelemetry/) · [Grafana: *provisioning*](https://grafana.com/docs/grafana/latest/administration/provisioning/) · [Grafana Cloud: OpenTelemetry](https://grafana.com/docs/grafana-cloud/send-data/otlp/)

![El panel de Gastos en Grafana, con datos reales del recorrido de prueba](img/84-dashboard.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está la idea que hay detrás de cada pieza del módulo, y el resto es cómo se monta en Gastos.

### El problema, con un ejemplo que ya conoces

Un usuario escribe a soporte: "subir un ticket tarda una eternidad". Abres lo que tienes hasta ahora:

- **Los *logs*** (módulo 30): miles de líneas de la web, del *worker* y de Beat, mezcladas. ¿Cuáles son de **ese** ticket?
- **Sentry** (módulo 83): no hay ningún error. Lento no es roto.
- **Tu intuición**: "seguro que es la IA". ¿O el OCR? ¿O S3? ¿O RabbitMQ? ¿O la base de datos?

El problema es que **una subida de ticket no ocurre en un sitio**. Empieza en la web, pasa por RabbitMQ, sigue en otro proceso (el *worker*), llama a Tesseract, a la IA y a S3, y acaba avisando por el WebSocket. Ningún *log* ve el recorrido entero. Sabes **que** algo va mal, pero no **dónde**.

***Observability*** es poder responder a esa pregunta sin tocar el código: mirando lo que la app ya emite. Y **OpenTelemetry** es el estándar para emitirlo: ***traces*** (el recorrido de una *request*), ***metrics*** (cómo va el sistema en conjunto) y ***logs*** que saben a qué *trace* pertenecen.

### La idea en una imagen: una *trace* que cruza procesos

![La trace real de un ticket: la request en la web y la task en el worker, con el mismo trace_id](img/84-trace.svg)

- **Cada barra es un *span***: una operación con nombre, inicio y duración, que cuelga de su padre. Todos comparten un `trace_id`.
- **La *trace* cruza procesos** gracias a la ***context propagation***: al encolar la *task*, Celery mete el *header* `traceparent` (estándar W3C (*World Wide Web Consortium*)) en el mensaje de RabbitMQ, y el *worker* lo lee. Sin ella, tendrías dos *traces* sueltas.
- **La mayoría de *spans* salen solos** (*auto-instrumentation*: Django, Celery, psycopg, Redis, httpx, boto3). Los que dicen **qué significa** cada trozo (`ticket.ocr`, `ticket.ia`) se ponen a mano.
- **La respuesta a "¿dónde?" está en la imagen**: el OCR es el 90 % del tiempo. Y se ve cuánto pesa cada parte: la llamada a la IA y su `ticket.ia` son unos pocos ms.

Es como el **seguimiento de un paquete**. El número de seguimiento es el `trace_id`. Cada escaneo en un almacén es un *span*. La etiqueta pegada en la caja, que cada almacén lee y vuelve a pegar, es el `traceparent`. Si un almacén no lee la etiqueta, el paquete "desaparece" del seguimiento, aunque siga viajando.

### Del código a Grafana

![Del SDK al collector y de ahí a Tempo, Loki, Prometheus y Grafana](img/84-pipeline.svg)

- **El SDK de cada proceso no sabe a dónde va nada**: lo envía todo por **OTLP** (*OpenTelemetry Protocol*) al ***collector***, en segundo plano (*batch*). Una *request* nunca espera a la telemetría.
- **El *collector* decide**: reparte cada *signal* a su *backend* (Tempo, Loki, Prometheus), guarda las credenciales y, en producción, hace ***tail sampling***: guarda **todas** las *traces* con error o lentas y un 10 % del resto.
- **Grafana enlaza los tres *backends***: de una *alert* a la *metric*, de la *metric* a buscar una *trace* lenta de esa *route*, de la *trace* a sus *logs*.

### Pruébalo: la propagación, en 36 líneas

Sin Docker ni collector: el SDK guarda los *spans* en memoria y una lista hace de RabbitMQ.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/84-otel/` (la crea el primer comando), fuera de Gastos. Crea ahí `traza.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala el SDK de OpenTelemetry solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/84-otel && cd ~/cursos/labs/84-otel
# crea traza.py con el código de abajo
uv run --with 'opentelemetry-sdk==1.*' python traza.py
```

```python
# traza.py — una traza que cruza dos procesos gracias a la cabecera traceparent
import time

from opentelemetry import propagate, trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

exportador = InMemorySpanExporter()  # en Gastos: OTLP hacia el collector
proveedor = TracerProvider()
proveedor.add_span_processor(SimpleSpanProcessor(exportador))
trace.set_tracer_provider(proveedor)
tracer = trace.get_tracer("gastos")

PROPAGAR = True  # cámbialo a False: el worker empieza una traza nueva
cola = []        # hace de RabbitMQ: cada mensaje lleva sus cabeceras

# ── proceso "web": la petición encola la tarea ──
with tracer.start_as_current_span("POST /hogares/<hogar>/tickets/"):
    with tracer.start_as_current_span("INSERT ticket"):
        time.sleep(0.01)
    cabeceras = {}
    if PROPAGAR:
        propagate.inject(cabeceras)  # escribe {"traceparent": "00-<trace_id>-<span_id>-<flags>"}
    cola.append({"tarea": "procesar_ticket", "headers": cabeceras})

# ── proceso "worker": otro proceso, segundos después ──
mensaje = cola.pop()
print("cabeceras del mensaje:", mensaje["headers"])
with tracer.start_as_current_span("run/procesar_ticket", context=propagate.extract(mensaje["headers"])):
    with tracer.start_as_current_span("ticket.ocr"):
        time.sleep(0.03)

for s in sorted(exportador.get_finished_spans(), key=lambda s: s.start_time):
    padre = f"{s.parent.span_id:016x}"[:8] if s.parent else "(raíz)"
    print(f"trace {s.context.trace_id:032x}"[:18], f"span {s.context.span_id:016x}"[:13], f"padre {padre:8}", s.name)
```

```text
cabeceras del mensaje: {'traceparent': '00-ed3242ae470c762d11bfaaea50ffcf3b-3cc4c6f38e1e0c70-03'}
trace ed3242ae470c span 3cc4c6f3 padre (raíz)   POST /hogares/<hogar>/tickets/
trace ed3242ae470c span f4d63d15 padre 3cc4c6f3 INSERT ticket
trace ed3242ae470c span 167eb79f padre 3cc4c6f3 run/procesar_ticket
trace ed3242ae470c span 03fab38c padre 167eb79f ticket.ocr
```

Lo que tienes que ver:

- **El mismo `trace_id` en los cuatro *spans***, aunque los dos últimos los crea "otro proceso". `run/procesar_ticket` cuelga de la *request* (`padre 3cc4c6f3`).
- **Lo único que cruza es un *header* de texto**: `traceparent`. Así cruza una *queue*, una *request* HTTP (httpx la añade sola) o un lenguaje distinto: el servicio FastAPI del módulo 85 la entiende igual.
- Rompe algo: pon `PROPAGAR = False`. El mensaje sale sin *headers* y la *task* aparece como **otra *trace***, con su propia raíz. Es lo mismo que pasa con "S3 en otro *thread*" (§5): un `S3.PutObject` sin padre, porque el *context* no cruza.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `OTEL_ENABLED`, apagado por defecto | El proyecto funciona igual sin *collector* (tests, desarrollo) | La app intenta enviar telemetría a un *collector* que no existe |
| `configurar()` en `ready()`, antes de conectar | La *instrumentation* engancha conexiones y *middlewares* al crearlos | Faltan *spans* (de psycopg, de Django) y ningún error te avisa |
| *Spans* propios (`ticket.ocr`, `ticket.ia`) | Dar significado a los trozos de la *trace* | Ves "una *task* de 2 s", pero no cuánto es OCR y cuánto IA |
| `traceparent` (*context propagation*) | Una *trace* que cruza web, RabbitMQ y *worker* | Dos *traces* sueltas que nadie sabe relacionar |
| *Batch processor* | Enviar en segundo plano | Cada *request* espera a la red del *collector* |
| *Collector* entre la app y Grafana Cloud | Credenciales, filtrado y *sampling* en un solo sitio | Credenciales en cada proceso y ningún sitio donde muestrear |
| *Tail sampling* en el *collector* | Guardar todos los errores y las lentas, y poco del resto | Con *head sampling* en el SDK pierdes justo las *traces* de los errores |
| `trace_id` en cada *log* | De una línea de *log* a su *trace*, con un clic | Vuelves a buscar a ojo entre miles de líneas |
| Atributos, nunca contenido (`ocr.caracteres`, no el texto) | No enviar datos personales a un tercero (RGPD) | El texto de un ticket o un email acaban en Grafana Cloud |
| Contadores inicializados con `add(0, …)` | `increase()` cuenta también el primer *event* | El panel marca uno menos por cada proceso arrancado |

### Dónde encaja en Gastos

- **Antes**: el Gastos terminado del módulo 83, con sus *logs* JSON con `request_id` (módulo 30) y Sentry. Es la **Parte 6 · Ampliaciones**: el código está en `code_base/4.proyecto-final-ampliado/`, en el *commit* "84: OpenTelemetry y Grafana".
- **Archivos**: `backend/core/telemetria.py` (`configurar()`, la `View` de los histogramas y el vaciado al salir), los *spans* de `tickets/`, `compose.observabilidad.yaml` con `infra/observabilidad/` (collector, Tempo, Loki, Prometheus y Grafana con su panel y alertas) y `otelcol.prod.yaml` para producción.
- **Después**: el módulo 85 añade un segundo servicio (FastAPI) y Kafka. La misma *context propagation* hace que una *trace* pueda seguir un *event* de Django a Kafka y al *consumer*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "¿En qué se diferencian <i>logging</i>, <i>metrics</i> y <i>tracing</i>?"</summary>

Las ***metrics*** son números agregados (*requests* por segundo, p95): baratas, ideales para alertas, pero no dicen qué *request* fue. Una ***trace*** sigue **una** *request* concreta por todos los procesos, con lo que tarda cada paso. Un ***log*** cuenta qué pasó en un punto exacto. El valor está en enlazarlos por el `trace_id`.
</details>

<details>
<summary>2. La <i>trace</i> de una subida termina en <code>apply_async</code> y la <i>task</i> aparece como otra <i>trace</i> sin padre. ¿Qué falla?</summary>

La *context propagation*: el `traceparent` no ha viajado en el mensaje, o el *worker* no lo ha leído. En Gastos lo hace la *instrumentation* de Celery, así que mira si está activa en **los dos** procesos (el que encola y el que ejecuta).
</details>

<details>
<summary>3. Para ahorrar, alguien propone enviar solo el 10 % de las <i>traces</i> desde el SDK. ¿Qué pierdes?</summary>

El 90 % de los errores y de las *requests* lentas: al **empezar** una *request* no se sabe cómo acabará, así que el SDK descarta al azar. El *tail sampling* del *collector* espera a tener la *trace* completa y guarda siempre las que importan.
</details>

<details>
<summary>4. ¿Por qué la <i>label</i> de la <i>metric</i> es la <i>route</i> (<code>hogares/&lt;hogar&gt;/movimientos/</code>) y no la URL (<code>/hogares/7/movimientos/</code>)?</summary>

Por la ***cardinality***: cada valor distinto de una *label* crea una serie nueva, que ocupa memoria y se paga. Con la URL habría una serie por hogar; con el patrón, una por *endpoint*. Lo concreto (qué hogar) se busca en las *traces*, no en las *metrics*.
</details>

> **Ahora sí, el detalle.** El vocabulario (§1), cómo se instrumenta Gastos (§2), los *spans* y *metrics* propios (§3), los *logs* con `trace_id` (§4), la privacidad (§5), los tests de la telemetría (§6), Grafana en local con la *trace* real de un ticket (§7), producción con el *collector* y Grafana Cloud (§8) y cuánto cuesta (§9). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Las tres *signals* y el vocabulario mínimo

| *Signal* | Qué responde | Ejemplo en Gastos | Dónde se guarda (local) |
|---|---|---|---|
| ***Traces*** | ¿Por dónde ha pasado **esta** *request* y cuánto ha tardado cada paso? | Subir un ticket: 43 ms en la web, 690 ms de OCR en el *worker*, 3 ms de llamada a la IA (la *trace* del §7) | Tempo |
| ***Metrics*** | ¿Cómo va el sistema **en conjunto**? | *Requests* por segundo, *latency* p95 por *route*, tickets procesados por estado | Prometheus |
| ***Logs*** | ¿Qué ha pasado, contado por el propio código? | `Ticket 42 terminado: procesado`, con el `trace_id` de su *trace* | Loki |

- Una ***trace*** es un árbol de ***spans***. Un *span* es una operación con nombre, inicio, duración, ***attributes*** (`http.route`, `db.statement`…), un *status* (correcto o error) y un ***kind***, que dice qué papel tiene: `SERVER` (recibe una *request*), `CLIENT` (hace una llamada saliente: SQL, HTTP, S3), `PRODUCER` (encola un mensaje), `CONSUMER` (lo ejecuta) e `INTERNAL` (lo demás, como `ticket.ocr`). El primero es la raíz (*root span*); los demás cuelgan de su padre (*parent*).
- El ***context*** (el `trace_id` y el `span_id` en curso) viaja con la *request*: dentro del proceso, en una *context variable* de Python; entre procesos, en un ***header*** (`traceparent`, el estándar W3C). Celery lo mete en el mensaje de RabbitMQ y el *worker* lo lee: por eso la tarea cuelga de la *request* que la encoló, aunque corra en otro proceso y segundos después. Es la ***propagation***.
- Un **Resource** dice **quién** genera la telemetría: `service.name=gastos-web`, `service.version`, `deployment.environment.name`.
- **OTLP** es el protocolo de OpenTelemetry. El SDK de Python no habla con Tempo, Loki ni Prometheus: envía todo por OTLP al ***collector***, que lo reparte. Cambiar de proveedor (*vendor*: Grafana Cloud, Datadog, Honeycomb…) es cambiar la configuración del *collector*, no el código.
- La ***auto-instrumentation*** son paquetes que enganchan las librerías (Django, Celery, psycopg, Redis, httpx, boto3) y crean sus *spans* solos. La ***manual instrumentation*** son los *spans* y *metrics* que pones tú donde la automática no ve.

```text
 Django (web) ─┐                        ┌─▶ Tempo ──────┐
 Celery ───────┼── OTLP ─▶ collector ───┼─▶ Loki ───────┼──▶ Grafana
 Beat, db_worker┘    (4318)              └─▶ Prometheus ─┘
```

## 2. Instrumentar Gastos

```bash
cd backend
uv add opentelemetry-sdk opentelemetry-exporter-otlp-proto-http opentelemetry-instrumentation-django \
       opentelemetry-instrumentation-asgi opentelemetry-instrumentation-celery opentelemetry-instrumentation-psycopg \
       opentelemetry-instrumentation-redis opentelemetry-instrumentation-httpx opentelemetry-instrumentation-botocore \
       opentelemetry-instrumentation-logging
```

> 🔎 **Las versiones van en dos líneas.** El SDK y la API son estables (1.45 en el momento de escribir esto); las *instrumentations* aún son *beta* (0.66b1) y cada una exige su versión de `opentelemetry-instrumentation`. Si `uv add` se queja de conflictos, añade todas a la vez, como arriba, para que `uv` busque un conjunto compatible.

Todo vive en un módulo:

```python
# backend/core/telemetria.py
"""OpenTelemetry: trazas, métricas y logs de Gastos (módulo 84).

Apagado por defecto: solo se activa con OTEL_ENABLED=true. Sin esa variable no se carga el SDK (solo la
API de OpenTelemetry, que sin SDK no hace nada) y la aplicación se comporta igual que en el módulo 83.

Todo lo demás se configura con las variables ESTÁNDAR de OpenTelemetry, que entiende cualquier SDK
(Python, Java, Node…) y cualquier backend (Grafana, Datadog, Honeycomb…):

    OTEL_SERVICE_NAME=gastos-web                       quién genera la telemetría
    OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318  a dónde se envía (el collector, por HTTP)
    OTEL_TRACES_SAMPLER=parentbased_traceidratio       opcional: qué trazas se guardan…
    OTEL_TRACES_SAMPLER_ARG=0.1                        …y en qué proporción (0.1 = una de cada diez)
                                                       Sin ellas: parentbased_always_on, todas.
    OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=produccion

Se llama UNA vez por proceso, desde CoreConfig.ready() (core/apps.py): la web, cada worker de Celery,
beat y los comandos de manage.py pasan todos por ahí.
"""

import logging
import os
import re
import traceback

logger = logging.getLogger(__name__)

_configurado = False


def activo() -> bool:
    return os.environ.get("OTEL_ENABLED", "").lower() in {"1", "true", "yes"}


def configurar(servicio: str, *, exportadores=None) -> bool:
    """Prepara los proveedores de trazas, métricas y logs e instrumenta las librerías.

    `servicio` es el nombre por defecto (gastos-web, gastos-worker…); OTEL_SERVICE_NAME lo sustituye.
    `exportadores` solo para tests: {"trazas": ..., "metricas": ..., "logs": ...} en memoria.
    Devuelve True si OpenTelemetry ha quedado activo.
    """
    global _configurado
    if _configurado:
        return True
    if not (activo() or exportadores):
        return False

    from opentelemetry import metrics, trace
    from opentelemetry._logs import set_logger_provider
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, SimpleLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
    from opentelemetry.sdk.resources import SERVICE_NAME, SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    # Resource: quién es este proceso. Resource.create() añade OTEL_SERVICE_NAME y OTEL_RESOURCE_ATTRIBUTES
    recurso = Resource.create(
        {
            SERVICE_NAME: os.environ.get("OTEL_SERVICE_NAME", servicio),
            SERVICE_VERSION: os.environ.get("VERSION", "dev"),
        }
    )

    # ── Trazas ── El sampler sale de OTEL_TRACES_SAMPLER/OTEL_TRACES_SAMPLER_ARG (por defecto: todas)
    trazas = TracerProvider(resource=recurso)
    trazas.add_span_processor(SinDatosPersonales())  # antes de exportar: limpia atributos sensibles
    if exportadores:
        trazas.add_span_processor(SimpleSpanProcessor(exportadores["trazas"]))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        # Batch: acumula y envía en segundo plano; la petición del usuario no espera al collector
        trazas.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(trazas)

    # ── Métricas ── Se agregan en memoria y se envían cada OTEL_METRIC_EXPORT_INTERVAL ms (60 s)
    if exportadores:
        lector = exportadores["metricas"]
    else:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter

        lector = PeriodicExportingMetricReader(OTLPMetricExporter())
    # Una View cambia cómo se agrega una métrica. La duración de las tareas de Celery viene con los
    # cubos por defecto (0, 5, 10, 25… s): un OCR de 2 s y un aviso de 30 ms caen en el mismo y el p95
    # sale 4,75 s para TODAS las tareas. Con cubos pensados para nuestras tareas, el p95 dice algo.
    cubos_tareas = View(
        instrument_name="flower.task.runtime.seconds",
        aggregation=ExplicitBucketHistogramAggregation([0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60]),
    )
    metrics.set_meter_provider(MeterProvider(resource=recurso, metric_readers=[lector], views=[cubos_tareas]))

    # ── Logs ── Los logging.* de siempre salen también por OTLP (a Loki), con el trace_id de su traza
    logs = LoggerProvider(resource=recurso)
    if exportadores:
        logs.add_log_record_processor(SimpleLogRecordProcessor(exportadores["logs"]))
    else:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter

        logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(logs)
    manejador = ManejadorSinDatos(level=logging.INFO, logger_provider=logs)  # sin los mensajes de las excepciones
    # Los avisos del propio SDK ("no puedo conectar con el collector") NO se envían por OTLP: con el
    # collector caído, cada aviso generaría otro envío fallido y otro aviso (lo detecta y lo corta con
    # "recursive logging", pero llena la consola). Siguen saliendo por la consola, que es donde sirven.
    manejador.addFilter(lambda registro: not registro.name.startswith("opentelemetry"))
    logging.getLogger().addHandler(manejador)

    _instrumentar()
    _vaciar_al_salir(trazas, metrics.get_meter_provider(), logs)
    _configurado = True
    logger.info("OpenTelemetry activo", extra={"servicio": recurso.attributes[SERVICE_NAME]})
    return True


def _vaciar_al_salir(*proveedores) -> None:
    """Envía lo pendiente cuando un proceso hijo de Celery termina.

    Los procesadores "batch" acumulan y envían cada pocos segundos, y vacían su cola al salir… con
    atexit. Pero los hijos de Celery salen con os._exit(), que se salta atexit: con
    --max-tasks-per-child (worker-ocr recicla su proceso cada 50 tickets) se perderían los spans de la
    última tarea de cada hijo. Con --max-tasks-per-child 1 se ve enseguida: de cada ticket solo llegaría
    a Tempo la parte de la petición web.
    """
    from celery.signals import worker_process_shutdown

    def vaciar(**_):
        for proveedor in proveedores:
            proveedor.force_flush(timeout_millis=5000)

    worker_process_shutdown.connect(vaciar, weak=False)


def _instrumentar() -> None:
    """Instrumentación automática: cada librería crea sus spans sin tocar nuestro código."""
    # Nombres de atributos ESTABLES de las convenciones semánticas HTTP (url.query,
    # http.response.status_code…). Sin esto, las instrumentaciones usan aún los antiguos (http.url…)
    os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "http")
    from opentelemetry.instrumentation.botocore import BotocoreInstrumentor
    from opentelemetry.instrumentation.celery import CeleryInstrumentor
    from opentelemetry.instrumentation.django import DjangoInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.propagators import TraceResponsePropagator, set_global_response_propagator
    from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor

    # Cabecera "traceresponse" en cada respuesta: el trace_id de la petición, para buscarla en Grafana
    # desde las herramientas del navegador o desde un informe de error del frontend
    set_global_response_propagator(TraceResponsePropagator())
    # Las sondas de Docker (cada 30 s, por réplica) llenarían Tempo de trazas sin interés
    DjangoInstrumentor().instrument(excluded_urls="health/live,health/ready")
    CeleryInstrumentor().instrument()  # encolar y ejecutar; propaga la traza en las cabeceras del mensaje
    PsycopgInstrumentor().instrument()  # cada consulta SQL, con el texto pero SIN los valores
    RedisInstrumentor().instrument()  # caché, channel layer y resultados de Celery
    HTTPXClientInstrumentor().instrument()  # las llamadas a la IA
    BotocoreInstrumentor().instrument()  # S3/R2: subir y leer las fotos de los tickets


# ── Privacidad ──

# Parámetros de la URL que pueden llevar datos personales o secretos: ?search=farmacia, ?token=…
_QUERY = re.compile(r"([?&][^=&#]+=)[^&#]*")
_ATRIBUTOS_URL = ("url.query", "url.full", "http.url", "http.target")


def _sin_valores(url: str) -> str:
    """/api/v1/movimientos/?search=farmacia&page=2 → /api/v1/movimientos/?search=…&page=…"""
    return _QUERY.sub(r"\1…", url)


try:
    from opentelemetry.sdk.trace import SpanProcessor as _Base
except ImportError:  # OpenTelemetry no instalado: la clase no se usa
    _Base = object


class SinDatosPersonales(_Base):
    """Quita los VALORES de los parámetros de las URLs antes de que el span salga del proceso.

    Los nombres se conservan (saber que se buscó es útil; qué se buscó, no hace falta). Las cabeceras
    y los cuerpos no se capturan por defecto, y las consultas SQL llegan con %s en lugar de los valores.
    """

    def on_start(self, span, parent_context=None) -> None:
        # Las instrumentaciones ponen la URL al CREAR el span: aquí aún se puede cambiar. En on_end
        # ya no (un span terminado es de solo lectura).
        for clave in _ATRIBUTOS_URL:
            valor = (span.attributes or {}).get(clave)
            if isinstance(valor, str) and "=" in valor:
                span.set_attribute(clave, _sin_valores(valor))


def pila_sin_mensajes(error: BaseException) -> str:
    """La pila de una excepción con DÓNDE (archivo, línea, función) y QUÉ tipo, sin mensajes ni código.

    El mensaje es donde más datos personales se escapan: el DETAIL de un IntegrityError lleva el email
    repetido, un ValidationError el valor rechazado. Tampoco va la línea de código de cada frame (puede
    llevar un literal). Con las excepciones encadenadas (raise … from, o una dentro de un except).
    """
    lineas: list[str] = []
    actual: BaseException | None = error
    while actual is not None:
        bloque = ["Traceback (most recent call last):"]
        for frame in traceback.extract_tb(actual.__traceback__):
            bloque.append(f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}')
        bloque.append(f"{type(actual).__module__}.{type(actual).__qualname__}")
        lineas = bloque + (["", "The above exception was the direct cause of:", ""] + lineas if lineas else [])
        actual = actual.__cause__ or (None if actual.__suppress_context__ else actual.__context__)
    return "\n".join(lineas)


try:
    from opentelemetry.instrumentation.logging.handler import LoggingHandler as _BaseManejador
except ImportError:  # OpenTelemetry no instalado: la clase no se usa
    _BaseManejador = object


def _admitido(valor) -> bool:
    """¿Puede ir en un atributo de un log OTLP? Texto, número, booleano, bytes o None, y listas y dicts de ellos."""
    if valor is None or isinstance(valor, (str, bool, int, float, bytes)):
        return True
    if isinstance(valor, (list, tuple)):
        return all(_admitido(v) for v in valor)
    if isinstance(valor, dict):
        return all(isinstance(k, str) and _admitido(v) for k, v in valor.items())
    return False


class ManejadorSinDatos(_BaseManejador):
    """El LoggingHandler de OpenTelemetry, sin el mensaje de las excepciones (como SinDatosPersonales en los spans)
    y sin los atributos que OTLP no admite.

    El original añade a cada logger.exception() exception.message y exception.stacktrace con el mensaje
    dentro. Aquí sale el tipo y la pila (pila_sin_mensajes): para depurar basta saber qué y dónde; el
    detalle está en Sentry, con su propio filtrado (send_default_pii=False).

    Y copia como atributo todo lo que lleva el registro, también los objetos del `extra`: Django pone la request
    en cada log de django.request (un 404, un 500). Un objeto no cabe en OTLP, y el SDK avisa en cada línea y lo
    convierte en texto, y el texto de la request es la URL con su query string (`?search=farmacia`). Por eso se
    quitan, no se convierten.
    """

    def _get_attributes(self, record: logging.LogRecord):
        atributos, evento = super()._get_attributes(record)
        atributos = {clave: valor for clave, valor in atributos.items() if _admitido(valor)}
        if record.exc_info and record.exc_info[1] is not None:
            atributos.pop("exception.message", None)
            atributos["exception.stacktrace"] = pila_sin_mensajes(record.exc_info[1])
        return atributos, evento


# ── Sentry → Grafana ──


def enlazar_sentry(evento: dict, hint) -> dict:
    """before_send de Sentry: añade al error el trace_id de OpenTelemetry y un enlace a su traza.

    Sentry dice QUÉ se ha roto (la excepción, la línea); Grafana, POR DÓNDE pasó esa petición antes
    (qué consultas, qué tarea, cuánto tardó cada paso). Con el trace_id como etiqueta, desde el error en
    Sentry se abre la traza completa en Grafana con un clic, y se puede buscar al revés.
    """
    from opentelemetry import trace

    contexto = trace.get_current_span().get_span_context()
    if not contexto.is_valid:
        return evento
    trace_id = format(contexto.trace_id, "032x")
    evento.setdefault("tags", {})["otel.trace_id"] = trace_id
    if base := os.environ.get("GRAFANA_TRAZA_URL"):  # p. ej. https://tu-stack.grafana.net/explore?…
        evento.setdefault("contexts", {})["grafana"] = {"traza": base.replace("{trace_id}", trace_id)}
    return evento
```

Lo importante, por partes:

- **Apagado por defecto.** Sin `OTEL_ENABLED=true`, `configurar()` vuelve sin hacer nada. El código que crea *spans* y *metrics* usa la **API** de OpenTelemetry (`trace.get_tracer`, `metrics.get_meter`), que sin SDK no hace nada (*no-op*): el proyecto funciona exactamente igual que antes. Los tests de siempre siguen pasando sin cambios.
- ***Environment variables* estándar.** `OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_TRACES_SAMPLER`… las entiende cualquier SDK de OpenTelemetry, en cualquier lenguaje. No hay *settings* de Django propios para esto.
- ***Batch processors*.** El SDK acumula y envía en segundo plano (*background*): una *request* nunca espera al *collector*, y si el *collector* cae, el SDK reintenta y descarta. La aplicación sigue funcionando.
- **El *collector*, siempre.** El SDK envía a `localhost:4318` (local) o a `collector:4318` (producción). Nunca directamente a Grafana Cloud: así las credenciales y el *sampling* viven en un solo sitio.

El resto del archivo se explica donde se usa:

| Pieza de `telemetria.py` | Dónde se explica |
|---|---|
| `OTEL_SEMCONV_STABILITY_OPT_IN` en `_instrumentar()` | Aquí abajo, «Dos detalles más» |
| El *filter* de `opentelemetry.*` en el *handler* de *logs* | §4, detalle 3 |
| `SinDatosPersonales`, `pila_sin_mensajes`, `ManejadorSinDatos` | §5, la tabla de privacidad |
| La `View` `cubos_tareas` | §7, nota de los *buckets* |
| `_vaciar_al_salir()` | §7, nota de la última tarea de cada proceso |
| `TraceResponsePropagator` | §8, «¿Y el navegador?» |
| `enlazar_sentry()` | §8, «De un error de Sentry a su *trace*» |

¿Dónde se llama? En `ready()`:

```python
# backend/core/apps.py
from django.apps import AppConfig
from django.db.models.signals import post_migrate


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from .grupos import crear_grupos

        # Una data migration no sirve: en una BD nueva los permisos se crean DESPUÉS de las migraciones
        post_migrate.connect(crear_grupos, sender=self, dispatch_uid="core_crear_grupos")

        # OpenTelemetry (módulo 84). Aquí y no en asgi.py: ready() se ejecuta en TODOS los procesos que
        # cargan Django (la web, los workers de Celery, Beat, db_worker, manage.py) y ANTES de que la web
        # cargue sus middlewares, que es cuando la instrumentación de Django tiene que estar puesta.
        # Sin OTEL_ENABLED=true no hace nada. Cada servicio se nombra con OTEL_SERVICE_NAME (compose).
        from .telemetria import configurar

        configurar("gastos")
```

> 🔎 **Primero se instrumenta, después se conecta.** La *instrumentation* de psycopg engancha la **conexión** al crearla: una conexión abierta antes de `configurar()` no genera *spans*. En los tests, por ejemplo, las *queries* de una conexión que abrió un test anterior no aparecen. En producción no pasa porque `ready()` se ejecuta en todos los procesos (web, *workers*, Beat, `db_worker`, `manage.py`) antes de la primera *query* y antes de que la web cargue sus *middlewares*, que es cuando la *instrumentation* de Django tiene que estar puesta.

Cada proceso se distingue con `OTEL_SERVICE_NAME` (`gastos-web`, `gastos-worker-ocr`…), que se pone en el *compose* (§7).

> 🔎 **Dos detalles más.** Sin `OTEL_SEMCONV_STABILITY_OPT_IN=http`, las *instrumentations* usan aún los nombres **antiguos** de las *semantic conventions* (`http.url`, `http.status_code`…), y las *queries* de los *panels* no coinciden con la documentación actual. Y el nombre del *span* de cada *request* es el **patrón** de la *route* de Django, no la URL: `GET api/<str:version>/hogares/(?P<hogar_pk>\d+)/movimientos/$` (es el patrón que genera el *router* de DRF). Parece feo, pero es lo que hay que tener: todas las *requests* a esa *view* se agrupan, sea cual sea el hogar. Con la URL (`/api/v1/hogares/7/movimientos/`) habría una serie por hogar en las *metrics*.

## 3. Lo que la *auto-instrumentation* no ve

La automática ve la *request*, las *queries*, Redis, S3, la llamada HTTP a la IA y la tarea de Celery. Lo que no ve es **qué significa** cada trozo: cuánto es OCR y cuánto IA, o cuántos tickets acaban bien. Para eso, *spans* y *metrics* propios.

```python
# backend/tickets/services.py
E = Ticket.Estado
TOLERANCIA_SUMA = Decimal("0.05")
# Módulo 84: spans propios para los dos pasos que la instrumentación automática no ve por dentro.
# Sin OpenTelemetry activo, get_tracer() devuelve un tracer que no hace nada (coste casi nulo).
tracer = trace.get_tracer("gastos.tickets")

# …

def leer(ticket: Ticket) -> tuple[str, bytes | None]:
    """Texto del ticket (reutiliza el de un intento anterior) y la imagen si el OCR no ha servido."""
    if len(ticket.texto_ocr.strip()) >= ocr.MIN_CARACTERES:
        return ticket.texto_ocr, None
    with tracer.start_as_current_span("ticket.ocr") as span:
        with ticket.archivo.open("rb") as f:
            lectura = ocr.leer(f.read(), ticket.tipo)
        # Atributos para filtrar en Tempo: cuántos caracteres y si sirvió. NUNCA el texto (datos personales)
        span.set_attributes(
            {"ticket.tipo": ticket.tipo, "ocr.caracteres": len(lectura.texto), "ocr.util": lectura.es_util}
        )
    Ticket.objects.filter(pk=ticket.pk).update(texto_ocr=lectura.texto)
    ticket.texto_ocr = lectura.texto
    return lectura.texto, None if lectura.es_util else lectura.imagen_png


def procesar(ticket: Ticket) -> Ticket:
    texto, imagen = leer(ticket)
    categorias = list(ticket.hogar.categorias.values_list("nombre", flat=True))
    with tracer.start_as_current_span("ticket.ia") as span:
        span.set_attribute("ia.con_imagen", imagen is not None)
        with ClienteIA.desde_settings() as cliente:
            datos = breaker_ia.llamar(cliente.extraer_ticket, texto, categorias, imagen)
        span.set_attribute("ia.confianza", datos["confianza"])
    return aplicar(ticket.pk, datos)
```

- ***Attributes*, nunca contenido.** El *span* de OCR guarda cuántos caracteres ha leído y si ha servido; **nunca** el texto del ticket (comercios, importes: datos personales). El de la IA guarda la confianza.
- `start_as_current_span` hace que todo lo que pase dentro (la llamada HTTP a la IA, las *queries*) cuelgue de ese *span*.

Y una *metric* de **negocio** (*business metric*):

```python
# backend/tickets/tasks.py
logger = logging.getLogger(__name__)

# Módulo 84: una métrica de NEGOCIO. Las automáticas dicen cuánto tarda la web; esta, cuántos tickets
# terminan bien, en revisión o con error. En Prometheus: gastos_tickets_procesados_total{estado="…"}
procesados = metrics.get_meter("gastos.tickets").create_counter(
    "gastos.tickets.procesados", unit="{ticket}", description="Tickets que terminan de procesarse, por estado"
)
# Las tres series a 0 desde el arranque del proceso: increase() no ve el salto "no existía → 1", y el PRIMER
# ticket de cada proceso no contaría (el panel marcaría uno menos por cada proceso arrancado)
for _estado in (Ticket.Estado.PROCESADO, Ticket.Estado.REVISAR, Ticket.Estado.ERROR):
    procesados.add(0, {"estado": _estado})
# … y en la tarea:
        services.marcar_error(ticket_id, str(e), estado=Ticket.Estado.REVISAR)
        procesados.add(1, {"estado": Ticket.Estado.REVISAR})
        return Ticket.Estado.REVISAR
    procesados.add(1, {"estado": ticket.estado})
    logger.info("Ticket %s terminado: %s", ticket_id, ticket.estado)  # dentro de la traza: Loki ↔ Tempo
    return ticket.estado
```

Un ***counter*** solo sube; Prometheus calcula cuánto ha subido en un intervalo con `increase()`. Los *attributes* (`estado`) se convierten en *labels*: `gastos_tickets_procesados_total{estado="revisar"}`.

> 🔎 **Las series, a 0 desde el arranque.** Sin esos `add(0, …)`, el *panel* de "tickets procesados" marcaría **uno menos por cada proceso arrancado**. Un *counter* nuevo aparece en Prometheus directamente con valor 1, y `increase()` no puede contar el salto de "no existía" a 1. Con la serie creada a 0 al arrancar, el primer ticket sí cuenta. La opción `created-timestamp-zero-ingestion` de Prometheus 3.5 no lo resuelve con *metrics* OTLP (comprobado): inicializar en el código es lo fiable.

> 🔎 **Con una condición: después de `configurar()`.** Antes de que haya un *provider* real, los *instruments* son *proxies* y `add` no hace nada (`_ProxyCounter.add`, comprobado en el SDK). `tickets.tasks` se importa tarde: `services.py` lo importa dentro de la función que encola (`_encolar`), no al cargar el módulo, y el *worker* de Celery carga las *tasks* con las apps ya listas. Un `import` de ese módulo desde un `models.py`, o desde el `ready()` de una app anterior a `core` en `INSTALLED_APPS`, perdería los `add(0, …)` sin avisar. En los tests pasa justo eso (el *provider* en memoria se pone después de importar el módulo): por eso los tests leen el valor de antes con `.get(…, 0)` (§6 y ejercicio 1). Si añades tu propio *counter* (ejercicio 1), comprueba lo mismo: quién importa el módulo y cuándo.

## 4. *Logs* que saben a qué *trace* pertenecen

Dos cambios. El primero: que cada línea de la consola (y del JSON de producción, módulo 30) lleve el `trace_id`:

```python
# backend/core/logging.py
class RequestIdFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        # Módulo 84: el trace_id de la traza en curso, para buscar en Grafana la traza de una línea de log
        # de la consola. Sin OpenTelemetry activo, el span actual es "inválido" y queda "-".
        # Se llama "traza" y no "trace_id": el log que sale por OTLP ya lleva su trace_id, y un atributo
        # con el mismo nombre lo pisaría en Loki (y los logs de fuera de una traza llegarían con "-")
        contexto = trace.get_current_span().get_span_context()
        record.traza = format(contexto.trace_id, "032x") if contexto.is_valid else "-"
        return True
```

```python
# config/settings/base.py (extracto)
"texto": {"format": "{asctime} {levelname} {name} [{request_id}] [{traza}] {message}", "style": "{"},
"json": {"()": "pythonjsonlogger.json.JsonFormatter", "fmt": "%(asctime)s %(levelname)s %(name)s %(request_id)s %(traza)s %(message)s"},
```

El segundo ya está en `configurar()`: un `LoggingHandler` en el *root logger* que envía **los mismos** `logging.info(...)` de siempre por OTLP a Loki, con el `trace_id` y el `span_id` como metadatos. Desde Grafana, una línea de *log* abre su *trace* y una *trace* muestra sus *logs* (§7).

> 🔎 **Tres detalles de los *logs* que solo se ven mirando Loki:**
>
> 1. **Que Celery no se quede el *root logger*.** Celery, al arrancar el *worker*, **quita** los *handlers* del *root logger* y pone los suyos: se llevaría por delante el de OpenTelemetry, y de las tareas no llegaría nada (solo el "OpenTelemetry activo" del proceso principal). Por eso `CELERY_WORKER_HIJACK_ROOT_LOGGER = False` (en `base.py` desde el módulo 71): así Celery usa el `LOGGING` de Django.
> 2. **El *attribute* se llama `traza`, no `trace_id`.** El *log* OTLP ya trae su `trace_id`, y un *attribute* del mismo nombre añadido por el *filter* lo sustituiría en Loki: los *logs* de fuera de una *trace* llegarían con `trace_id="-"`.
> 3. **Con el *collector* caído, sin bucles.** El SDK avisa con `logging.warning("Transient error… retrying")`; si ese aviso pasara por el *handler* de OpenTelemetry, este intentaría enviarlo, fallaría y volvería a avisar. El SDK lo detecta y lo corta ("recursive logging"), pero llenaría la consola. Por eso los *logs* de `opentelemetry.*` no se envían por OTLP: siguen en la consola, que es donde sirven.

## 5. Privacidad: qué **no** debe salir

Una *trace* es una copia de lo que hace tu aplicación, y va a un servicio externo. Lo que se manda:

| Dato | ¿Sale? | Por qué |
|---|---|---|
| *Route* de la *request* (`http.route`) | Sí | Es el patrón, sin ids |
| URL con parámetros (`?search=farmacia`) | **No** en el servidor; en los clientes, **sin valores** | Con las *semantic conventions* estables, el *span* del servidor no guarda la *query string*; `SinDatosPersonales` limpia los valores en el resto (`?search=…`) |
| SQL (`db.statement`) | Sí, **con `%s`** en lugar de los valores | psycopg pasa los parámetros aparte: el texto nunca lleva el email ni el importe |
| *Headers* y *bodies* | **No** | Las *instrumentations* no los capturan salvo que se lo pidas |
| Texto del ticket, comercio, importes | **No** | Los *spans* propios solo llevan recuentos y la confianza |
| Usuario | **No** | Ni id ni email: con el `trace_id` se llega a lo demás si hace falta, dentro de tu sistema |
| Mensajes de *log* y de excepciones | El texto del *log*, sí; el **mensaje de la excepción**, no | Todo `logging.*` de INFO para arriba sale por OTLP, y el `LoggingHandler` original añade a cada `logger.exception()` el mensaje de la excepción: el `DETAIL` de un `IntegrityError` lleva el email repetido. `ManejadorSinDatos` deja el tipo y la pila (archivo, línea y función, sin el código). El texto de cada `logger.*` lo escribes tú: no le pongas datos personales |
| Objetos del `extra` de un *log* (la *request* en los de `django.request`) | **No** | El `LoggingHandler` copia como *attribute* todo lo del registro. Un objeto no cabe en OTLP: el SDK avisa en cada línea y lo convierte en texto, y el texto de la *request* es la URL con su *query string* (`?search=farmacia`). `ManejadorSinDatos` quita lo que no es texto, número, booleano o una lista o un *dict* de ellos; el `status_code` del mismo `extra` sí sale |

Y no basta con creerlo: hay tests que lo comprueban (§6).

Lo que queda abierto: las *instrumentations* también apuntan la excepción en su *span* (`record_exception`, un *event* con `exception.message`), y un *span* terminado ya no se puede cambiar en un *processor*. Si eso importa, se filtra en el *collector* del §8 (el *processor* `transform`, sobre los *events* del *span*): es el sitio natural para una regla que valga para todos los servicios.

> 💡 Si un día añades `OTEL_INSTRUMENTATION_HTTP_CAPTURE_HEADERS_SERVER_REQUEST`, o `span.set_attribute("usuario", request.user.email)`, estás mandando datos personales a un tercero. En la UE eso tiene consecuencias legales (RGPD): trátalo como cualquier otro tratamiento de datos.

### Huecos en la *trace*: S3 en otro *thread*

Sin más ajustes, la *trace* de la **primera** subida de cada proceso de la web tiene un hueco de unos 200 ms sin nada dentro entre las *queries* y el `INSERT`, y **ninguna** llamada a S3, aunque el archivo se sube. boto3 sube **en otro *thread*** (para trocear archivos grandes), el *context* de OpenTelemetry no cruza solo de un *thread* a otro, y el `S3.PutObject` sale como una *trace* suelta, sin padre. Con ficheros de 10 MB como máximo, los *threads* no aportan nada:

```python
# config/settings/prod.py y dev.py: STORAGES["default"]["OPTIONS"]
"use_threads": False,  # módulo 84: sin hilos, la subida a S3 cuelga de la petición que la hace
```

Así, el `S3.PutObject` cuelga de la *request* (16 ms en esa primera subida; 6 ms en la del §7, con el cliente ya creado). El resto del hueco sigue ahí, y es otra lección: **un hueco en una *trace* es trabajo que nadie está midiendo.** Aquí es CPU (validar la imagen, calcular su *hash*) y, la primera vez en cada *thread*, crear el cliente de boto3 (entre 85 y 150 ms, medido aparte). Otras veces es una llamada que se ha escapado a otro *thread*, como la de S3.

## 6. Tests de la telemetría

Los *providers* globales de OpenTelemetry solo se pueden fijar **una vez por proceso**, así que la *fixture* los configura una vez por sesión de tests (*session scope*), con *exporters* **en memoria**, y cada test empieza con ellos vacíos:

```python
# backend/conftest.py
# ── OpenTelemetry en los tests (módulo 84) ──
class Telemetria:
    """Lo que ha generado el código bajo prueba: spans, métricas y logs, en memoria."""

    def __init__(self, trazas, metricas, logs):
        self._trazas, self._metricas, self._logs = trazas, metricas, logs

    def spans(self, nombre=None):
        todos = self._trazas.get_finished_spans()
        return [s for s in todos if nombre is None or s.name == nombre]

    def logs(self):
        return [r.log_record for r in self._logs.get_finished_logs()]

    def metrica(self, nombre) -> dict:
        """{atributos (como tupla ordenada): valor} de una métrica de suma (contador)."""
        datos = self._metricas.get_metrics_data()
        valores = {}
        for rm in datos.resource_metrics if datos else []:
            for sm in rm.scope_metrics:
                for m in sm.metrics:
                    if m.name == nombre:
                        for p in m.data.data_points:
                            valores[tuple(sorted(p.attributes.items()))] = p.value
        return valores

    def limpiar(self):
        self._trazas.clear()
        self._logs.clear()


@pytest.fixture(scope="session")
def _telemetria_sesion():
    # Los proveedores globales de OpenTelemetry solo se pueden fijar UNA vez por proceso: se configura
    # al primer uso y se reutiliza en toda la sesión (cada test empieza con los exportadores vacíos)
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from core import telemetria

    trazas, metricas, logs = InMemorySpanExporter(), InMemoryMetricReader(), InMemoryLogRecordExporter()
    telemetria.configurar("gastos-tests", exportadores={"trazas": trazas, "metricas": metricas, "logs": logs})
    return Telemetria(trazas, metricas, logs)


@pytest.fixture
def _conexion_instrumentada(_telemetria_sesion):
    """psycopg se instrumenta al CONECTAR: una conexión abierta por un test anterior no generaría spans.
    En producción no pasa: configurar() se ejecuta en ready(), antes de la primera conexión."""
    from django.db import connections
    from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

    for conexion in connections.all():
        if conexion.connection is not None and not getattr(
            conexion.connection, "_is_instrumented_by_opentelemetry", False
        ):
            PsycopgInstrumentor.instrument_connection(conexion.connection)


@pytest.fixture
def telemetria(_telemetria_sesion, db, _conexion_instrumentada):
    _telemetria_sesion.limpiar()
    return _telemetria_sesion
```

```python
# backend/core/tests/test_telemetria.py
"""OpenTelemetry (módulo 84): qué se genera, y qué NO debe salir del proceso."""

import logging

import pytest
from django.urls import path
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from conftest import MovimientoFactory
from core import telemetria as modulo

pytestmark = pytest.mark.django_db


def test_apagado_por_defecto_no_configura_nada(monkeypatch):
    monkeypatch.setattr(modulo, "_configurado", False)
    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    assert modulo.configurar("gastos") is False


def test_una_peticion_es_una_traza_con_sus_consultas(telemetria, hogar_con_roles, cliente):
    hogar, roles = hogar_con_roles
    MovimientoFactory.create_batch(3, cuenta__hogar=hogar, concepto="Farmacia Sol")

    r = cliente(roles["miembro"]).get(f"/api/v1/hogares/{hogar.pk}/movimientos/?search=farmacia&page=1")
    assert r.status_code == 200

    [servidor] = [s for s in telemetria.spans() if s.kind == SpanKind.SERVER]
    # el nombre es la RUTA (el patrón de Django, aquí el que genera el router de DRF), no la URL:
    # todas las peticiones a esta vista se agrupan igual en Tempo y en las métricas, sea cual sea el hogar
    assert servidor.name == r"GET api/<str:version>/hogares/(?P<hogar_pk>\d+)/movimientos/$"
    assert str(hogar.pk) not in servidor.name
    assert servidor.attributes["http.response.status_code"] == 200
    # las consultas de ESTA petición son spans hijos dentro de su misma traza (las de los factories, no)
    consultas = [
        s
        for s in telemetria.spans()
        if s.attributes.get("db.system") == "postgresql" and s.context.trace_id == servidor.context.trace_id
    ]
    assert len(consultas) >= 2  # la membresía (permisos) y los movimientos
    assert all(s.parent.span_id == servidor.context.span_id for s in consultas)


def test_ningun_dato_personal_sale_en_la_traza(telemetria, hogar_con_roles, cliente):
    hogar, roles = hogar_con_roles
    MovimientoFactory(cuenta__hogar=hogar, concepto="Farmacia Sol")

    cliente(roles["miembro"]).get(f"/api/v1/hogares/{hogar.pk}/movimientos/?search=farmacia")

    texto = repr([(s.name, dict(s.attributes)) for s in telemetria.spans()])
    assert "farmacia" not in texto.lower()  # ni en la URL ni en los parámetros del SQL
    assert roles["miembro"].email not in texto
    [servidor] = [s for s in telemetria.spans() if s.kind == SpanKind.SERVER]
    assert "url.query" not in servidor.attributes  # con las convenciones estables, el servidor no la guarda


def test_las_urls_salen_sin_los_valores_de_sus_parametros(telemetria):
    # Un cliente HTTP (httpx a la IA, por ejemplo) sí guarda la URL completa: el procesador la limpia
    tracer = trace.get_tracer("pruebas")
    with tracer.start_as_current_span("llamada", attributes={"url.full": "https://api.x/v1/?q=farmacia&token=abc"}):
        pass
    [span] = telemetria.spans("llamada")
    assert span.attributes["url.full"] == "https://api.x/v1/?q=…&token=…"


def test_los_logs_llevan_el_trace_id_de_su_traza(telemetria):
    from core.logging import RequestIdFilter

    tracer = trace.get_tracer("pruebas")
    with tracer.start_as_current_span("operacion") as span:
        logging.getLogger("gastos.pruebas").info("algo ha pasado")
        # el filtro del handler de consola, aplicado a un registro creado dentro del span
        registro = logging.LogRecord("x", logging.INFO, __file__, 1, "dentro", None, None)
        RequestIdFilter().filter(registro)
    trace_id = format(span.get_span_context().trace_id, "032x")

    assert registro.traza == trace_id  # 1) en la consola (y en los logs JSON de producción)
    [enviado] = [log for log in telemetria.logs() if log.body == "algo ha pasado"]
    assert format(enviado.trace_id, "032x") == trace_id  # 2) en el log que sale por OTLP hacia Loki


def test_sin_traza_el_log_lleva_un_guion():
    from core.logging import RequestIdFilter

    registro = logging.LogRecord("x", logging.INFO, __file__, 1, "fuera", None, None)
    RequestIdFilter().filter(registro)
    assert registro.traza == "-"


def test_un_error_en_sentry_lleva_el_enlace_a_su_traza(monkeypatch, telemetria):
    monkeypatch.setenv("GRAFANA_TRAZA_URL", "https://grafana.example/traza/{trace_id}")
    with trace.get_tracer("pruebas").start_as_current_span("peticion") as span:
        evento = modulo.enlazar_sentry({"exception": {}}, hint=None)
    trace_id = format(span.get_span_context().trace_id, "032x")
    assert evento["tags"]["otel.trace_id"] == trace_id
    assert evento["contexts"]["grafana"]["traza"] == f"https://grafana.example/traza/{trace_id}"
    assert modulo.enlazar_sentry({}, hint=None) == {}  # fuera de una traza, el evento sale igual


def _vista_que_falla(request):
    raise ZeroDivisionError("fallo de prueba")


urlpatterns = [path("falla/", _vista_que_falla)]  # este módulo hace de ROOT_URLCONF en el test siguiente


def test_sentry_y_la_traza_comparten_trace_id_en_un_error_real(telemetria, settings, client):
    """De punta a punta: un 500 de verdad, capturado por la integración de Django de Sentry."""
    import sentry_sdk
    from sentry_sdk.transport import Transport

    capturados = []

    class EnMemoria(Transport):
        def capture_envelope(self, envelope):
            capturados.extend(item.payload.json for item in envelope.items if item.type == "event")

    settings.ROOT_URLCONF = __name__
    sin_sentry = sentry_sdk.get_client()
    sentry_sdk.init(dsn="https://clave@sentry.example/1", transport=EnMemoria, before_send=modulo.enlazar_sentry)
    try:
        client.raise_request_exception = False
        assert client.get("/falla/").status_code == 500
    finally:
        sentry_sdk.get_client().close()
        # Los parches de las integraciones se quedan en el proceso, y sentry_sdk.init() sin DSN crea un cliente
        # que los mantiene activos; con el cliente de antes no hacen nada en el resto de tests
        sentry_sdk.get_global_scope().set_client(sin_sentry)

    [evento] = capturados
    [servidor] = [s for s in telemetria.spans() if s.name.startswith("GET falla")]
    assert evento["tags"]["otel.trace_id"] == format(servidor.context.trace_id, "032x")


def test_al_salir_un_hijo_de_celery_se_envia_lo_pendiente():
    """Los hijos de Celery salen con os._exit() (sin atexit): la señal es la última oportunidad."""
    from celery.signals import worker_process_shutdown

    vaciados = []

    class Proveedor:
        def force_flush(self, timeout_millis):
            vaciados.append(timeout_millis)

    modulo._vaciar_al_salir(Proveedor(), Proveedor())
    worker_process_shutdown.send(sender=None, pid=1, exitcode=0)
    assert vaciados == [5000, 5000]


def test_los_avisos_del_propio_sdk_no_se_envian_por_otlp(telemetria):
    # con el collector caído, cada aviso de exportación generaría otro envío fallido (un bucle)
    logging.getLogger("opentelemetry.exporter.otlp").warning("no hay collector")
    logging.getLogger("gastos.pruebas").warning("esto sí")
    cuerpos = [log.body for log in telemetria.logs()]
    assert "esto sí" in cuerpos and "no hay collector" not in cuerpos


def test_el_mensaje_de_una_excepcion_no_sale_en_los_logs(telemetria):
    """El DETAIL de un IntegrityError lleva el email: sale el tipo y dónde, no el mensaje."""
    from django.db import IntegrityError

    try:
        raise IntegrityError("duplicate key value\nDETAIL:  Key (email)=(ana@example.com) already exists.")
    except IntegrityError:
        logging.getLogger("gastos.pruebas").exception("No se pudo crear el usuario")
    [enviado] = [log for log in telemetria.logs() if log.body == "No se pudo crear el usuario"]

    assert "ana@example.com" not in str(dict(enviado.attributes))
    assert "exception.message" not in enviado.attributes
    pila = enviado.attributes["exception.stacktrace"]
    assert pila.startswith("Traceback") and "test_telemetria.py" in pila  # dónde, sí
    assert pila.splitlines()[-1] == "django.db.utils.IntegrityError"  # qué tipo, sí


def test_un_log_de_django_request_sale_sin_la_request(telemetria, client, caplog):
    """Django pone la request en el extra de django.request: un objeto, que OTLP no admite y cuyo texto lleva la URL
    con su query string. Fuera, sin el aviso del SDK; lo demás del extra (status_code), sí."""
    with caplog.at_level(logging.WARNING):
        assert client.get("/no-existe/?search=farmacia").status_code == 404
    [enviado] = [log for log in telemetria.logs() if log.body == "Not Found: /no-existe/"]

    assert enviado.attributes["status_code"] == 404
    assert "request" not in enviado.attributes
    assert "farmacia" not in str(dict(enviado.attributes))
    assert not [r for r in caplog.records if r.name.startswith("opentelemetry")]  # «Invalid type ASGIRequest…»


def test_la_pila_de_excepciones_encadenadas_tampoco_lleva_mensajes():
    try:
        try:
            raise KeyError("ana@example.com")
        except KeyError as e:
            raise ValueError("email ana@example.com no válido") from e
    except ValueError as error:
        pila = modulo.pila_sin_mensajes(error)
    assert "ana@" not in pila
    assert pila.count("Traceback") == 2 and "builtins.KeyError" in pila and pila.endswith("builtins.ValueError")
```

```python
# backend/tickets/tests/test_telemetria.py
"""Módulo 84: la traza de un ticket, de la subida al gasto, y su métrica de negocio."""

import pytest
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from .conftest import URL_IA, datos_ia, respuesta_ia
from .test_api import escenario, subir  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db
PROCESADOS = "gastos.tickets.procesados"


def test_subir_un_ticket_es_una_sola_traza_de_punta_a_punta(telemetria, escenario, subir, respx_mock):  # noqa: F811
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    antes = telemetria.metrica(PROCESADOS).get((("estado", "procesado"),), 0)

    # En el test, los on_commit (el .delay()) se ejecutan al salir de django_capture_on_commit_callbacks,
    # DESPUÉS de la petición. En producción se ejecutan dentro de ella, al confirmar la transacción.
    # Un span alrededor hace de "petición" para que la tarea cuelgue de la misma traza, como en producción.
    with trace.get_tracer("pruebas").start_as_current_span("peticion") as raiz:
        r = subir(hogar, roles["miembro"], cuenta)
    assert r.status_code == 202
    traza = raiz.get_span_context().trace_id

    # (dentro de otro span, Django marca el suyo como INTERNAL en vez de SERVER; y en modo eager Celery no
    # publica nada, así que no hay span de "encolar": el recorrido real por RabbitMQ se ve en Tempo: §7 del módulo)
    [servidor] = [s for s in telemetria.spans() if s.name.startswith("POST api/")]
    [tarea] = telemetria.spans("run/tickets.tasks.procesar_ticket")
    [ocr] = telemetria.spans("ticket.ocr")
    [ia] = telemetria.spans("ticket.ia")
    [llamada] = [s for s in telemetria.spans() if s.kind == SpanKind.CLIENT and s.name == "POST"]
    assert {s.context.trace_id for s in (servidor, tarea, ocr, ia, llamada)} == {traza}
    assert tarea.kind == SpanKind.CONSUMER
    assert ocr.parent.span_id == ia.parent.span_id == tarea.context.span_id  # los dos pasos, dentro de la tarea
    assert llamada.parent.span_id == ia.context.span_id  # la llamada HTTP a la IA, dentro de ticket.ia
    # atributos útiles para filtrar en Tempo, nunca el contenido del ticket
    assert ocr.attributes["ocr.caracteres"] > 0 and ocr.attributes["ocr.util"] is True
    assert ia.attributes["ia.confianza"] == 0.93
    assert "Mercadona" not in repr([dict(s.attributes) for s in telemetria.spans()])

    assert telemetria.metrica(PROCESADOS)[(("estado", "procesado"),)] == antes + 1
```

El test `test_sentry_y_la_traza_comparten_trace_id_en_un_error_real` es el más útil: un 500 **de verdad** pasa por la integración de Django de Sentry y por la de OpenTelemetry, y el *event* de Sentry lleva el mismo `trace_id` que la *trace* (§8).

> 🔎 **Por qué el test del ticket abre su propio *span*.** En los tests, `django_capture_on_commit_callbacks` ejecuta lo encolado con `on_commit` al **salir** del bloque, cuando la *request* ya ha terminado: la tarea quedaría en una *trace* aparte. En producción el `.delay()` se ejecuta al confirmar la *transaction*, **dentro** de la *request*. El *span* `peticion` de alrededor reproduce eso. Y en *eager mode* Celery no publica nada en RabbitMQ: el recorrido real, con el *header* `traceparent` viajando en el mensaje, se comprueba en el §7 contra un RabbitMQ de verdad.


## 7. Grafana en local

Cinco piezas, cada una con su *image* oficial y su fichero de configuración, en un *compose* que se superpone al de desarrollo (módulo 71):

```yaml
# compose.observabilidad.yaml — OpenTelemetry + Grafana EN LOCAL (módulo 84)
#   docker compose -f compose.yaml -f compose.observabilidad.yaml up -d
# Django y Celery corren en dev (el contenedor de desarrollo); envían su telemetría al collector con (en backend/.env):
#   OTEL_ENABLED=true  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
# y OTEL_SERVICE_NAME en el comando de cada proceso (gastos-web, gastos-worker): el .env es común a los dos.
# Grafana: http://localhost:3000 (sin contraseña en local). Las versiones, fijas: son las probadas.
services:
  collector:
    image: otel/opentelemetry-collector-contrib:0.163.1
    command: ["--config=/etc/otelcol/config.yaml"]
    volumes: ["./infra/observabilidad/otelcol.yaml:/etc/otelcol/config.yaml:ro"]
    ports: ["127.0.0.1:4317:4317", "127.0.0.1:4318:4318"] # OTLP por gRPC y por HTTP; solo desde este equipo
    depends_on: [tempo, loki, prometheus]

  tempo: # trazas
    image: grafana/tempo:3.1.0
    command: ["-config.file=/etc/tempo.yaml"]
    volumes: ["./infra/observabilidad/tempo.yaml:/etc/tempo.yaml:ro", "tempodata:/var/tempo"]

  loki: # logs
    image: grafana/loki:3.7.9
    command: ["-config.file=/etc/loki/config.yaml"]
    volumes: ["./infra/observabilidad/loki.yaml:/etc/loki/config.yaml:ro", "lokidata:/loki"]

  prometheus: # métricas
    image: prom/prometheus:v3.5.0
    command:
      - --config.file=/etc/prometheus/prometheus.yml
      - --web.enable-otlp-receiver # acepta métricas OTLP en /api/v1/otlp (las empuja el collector)
    volumes: ["./infra/observabilidad/prometheus.yml:/etc/prometheus/prometheus.yml:ro", "promdata:/prometheus"]

  grafana:
    image: grafana/grafana:13.2.4
    environment:
      GF_AUTH_ANONYMOUS_ENABLED: "true" # SOLO en local: entras sin usuario
      GF_AUTH_ANONYMOUS_ORG_ROLE: Admin
      GF_ANALYTICS_REPORTING_ENABLED: "false"
    volumes:
      - ./infra/observabilidad/grafana/provisioning:/etc/grafana/provisioning:ro # fuentes, paneles y alertas
      - ./infra/observabilidad/grafana/dashboards:/var/lib/grafana/dashboards:ro
      - grafanadata:/var/lib/grafana
    ports: ["127.0.0.1:3000:3000"] # Admin anónimo: que no entre nadie desde la wifi
    depends_on: [tempo, loki, prometheus]

volumes:
  tempodata:
  lokidata:
  promdata:
  grafanadata:
```

Primero, el *stack* de observabilidad (en una terminal del Mac, desde la raíz del proyecto):

```bash
docker compose -f compose.yaml -f compose.observabilidad.yaml up -d
```

El *collector* entra en el mismo proyecto de Compose (`gastos-dev`), así que `dev` lo ve por su nombre. Para que Django y Celery, que corren en `dev`, lo encuentren en `localhost:4318` como el resto de servicios, el contenedor de desarrollo reenvía sus dos puertos:

```diff
diff --git a/.devcontainer/compose.yaml b/.devcontainer/compose.yaml
--- a/.devcontainer/compose.yaml
+++ b/.devcontainer/compose.yaml
@@ -11,10 +11,11 @@ services:
       - "8000:8000" # Django (uvicorn)
       - "4200:4200" # Angular (ng serve)
     environment:
-      # puerto en localhost → servicio:puerto
+      # puerto en localhost → servicio:puerto. Los de compose.observabilidad.yaml (collector, módulo 84) responden
+      # cuando los arrancas; mientras, la conexión se corta
       REENVIOS: >-
         5432:db:5432 6379:redis:6379 5672:rabbitmq:5672 15672:rabbitmq:15672 9000:s3:9000 9001:s3:9001
-        1025:mailpit:1025 8025:mailpit:8025
+        1025:mailpit:1025 8025:mailpit:8025 4317:collector:4317 4318:collector:4318
     command: ["reenviar-puertos"] # los reenvíos y a esperar: uvicorn, ng serve… los lanzas tú en la terminal
     init: true
     volumes:
```

Tras cambiar `.devcontainer/`, en VS Code: **Dev Containers: Rebuild Container**. Mientras el *collector* no esté arrancado, los dos reenvíos abren la conexión y la cortan enseguida, y el SDK lo reintenta sin parar la aplicación.

Después, tres variables en `backend/.env` (en desarrollo, Django y Celery corren en `dev`, como siempre):

```bash
# backend/.env
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
OTEL_METRIC_EXPORT_INTERVAL=5000          # métricas cada 5 s (por defecto, 60 s): para verlas enseguida
```

Y los dos procesos, cada uno con su nombre:

```bash
OTEL_SERVICE_NAME=gastos-web uv run uvicorn config.asgi:application --reload --host 0.0.0.0 --port 8000
OTEL_SERVICE_NAME=gastos-worker uv run celery -A config worker -l info -Q ocr,default
```

El nombre va en el comando y no en `.env` porque `.env` es común a los dos procesos: con `OTEL_SERVICE_NAME` ahí, web y *worker* se llamarían igual en Grafana. Si está en los dos sitios gana el del comando: `read_env` (django-environ) no pisa lo que ya está en el entorno.

Grafana queda en `http://localhost:3000`, con los *data sources*, el *dashboard* y las *alerts* ya creados. Los puertos se publican **solo en `127.0.0.1`**: con `"3000:3000"` Docker escucha en todas las interfaces, y en una wifi compartida cualquiera entraría en Grafana como `Admin` (anónimo, con tus trazas y tus *logs*) o te mandaría telemetría. Django y Celery corren en tu equipo y llegan por `localhost`; lo mismo vale para Kafka en el 85.

### El *collector* y los almacenes (*backends*)

```yaml
# infra/observabilidad/otelcol.yaml — el collector de OpenTelemetry EN LOCAL (módulo 84)
# Recibe trazas, métricas y logs de Django y Celery por OTLP y reparte cada señal a su almacén.
receivers:
  otlp:
    protocols:
      grpc: { endpoint: 0.0.0.0:4317 }
      http: { endpoint: 0.0.0.0:4318 } # el que usa el SDK de Python (OTEL_EXPORTER_OTLP_ENDPOINT)

processors:
  memory_limiter: # primero: si el collector se queda sin memoria, rechaza en vez de morir
    check_interval: 1s
    limit_mib: 400
  batch: {} # agrupa antes de enviar: menos peticiones a Tempo/Loki/Prometheus

exporters:
  otlp_grpc/tempo: # trazas → Tempo
    endpoint: tempo:4317
    tls: { insecure: true } # red interna de Docker
  otlp_http/loki: # logs → Loki (acepta OTLP de forma nativa desde la 3.0)
    endpoint: http://loki:3100/otlp
  otlp_http/prometheus: # métricas → Prometheus (receptor OTLP, --web.enable-otlp-receiver)
    endpoint: http://prometheus:9090/api/v1/otlp
    tls: { insecure: true }

service:
  pipelines:
    traces: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_grpc/tempo] }
    metrics: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/prometheus] }
    logs: { receivers: [otlp], processors: [memory_limiter, batch], exporters: [otlp_http/loki] }
```

```yaml
# infra/observabilidad/tempo.yaml — almacén de trazas (local: en disco)
# Tempo 3: sin bloque "compactor" (la 3.0 cambió su arquitectura interna; un bloque de la 2.x hace que
# no arranque: "field compactor not found")
stream_over_http_enabled: true # búsquedas en streaming desde Grafana
server:
  http_listen_port: 3200
distributor:
  receivers:
    otlp:
      protocols:
        grpc: { endpoint: 0.0.0.0:4317 }
storage:
  trace:
    backend: local
    local: { path: /var/tempo/traces }
    wal: { path: /var/tempo/wal }
```

```yaml
# infra/observabilidad/loki.yaml — almacén de logs (local: un solo proceso, en disco)
auth_enabled: false
server:
  http_listen_port: 3100
common:
  path_prefix: /loki
  replication_factor: 1
  ring: { kvstore: { store: inmemory } }
  storage:
    filesystem:
      chunks_directory: /loki/chunks
      rules_directory: /loki/rules
schema_config:
  configs:
    - from: 2024-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index: { prefix: index_, period: 24h }
limits_config:
  allow_structured_metadata: true # los atributos OTLP (trace_id, request_id…) llegan como metadatos
  retention_period: 168h
```

```yaml
# infra/observabilidad/prometheus.yml — almacén de métricas
# No raspa nada (scrape_configs vacío): las métricas le llegan EMPUJADAS por el collector vía OTLP
global:
  evaluation_interval: 30s
otlp:
  # service.name → etiqueta job (lo hace solo); además, estos atributos del Resource como etiquetas
  promote_resource_attributes: [service.version, deployment.environment.name]
```

- **Prometheus no "raspa" (*scrape*) nada.** Lo normal en Prometheus es que él vaya a buscar las *metrics* (*pull*). Aquí se las **empuja** (*push*) el *collector* por OTLP (`--web.enable-otlp-receiver`), así que la aplicación no expone ningún `/metrics`. El nombre de servicio se convierte en la *label* `job` (`job="gastos-web"`); los nombres cambian de forma (`gastos.tickets.procesados` → `gastos_tickets_procesados_total`; la regla, en «Leer una *query* de PromQL», más abajo).
- **Loki recibe OTLP de forma nativa** (desde la 3.0). Los *attributes* del *log* llegan como "metadatos estructurados" (*structured metadata*): `trace_id`, `request_id`, `severity_text`… se pueden filtrar sin ser *labels*.

### Grafana: *data sources* enlazados, *dashboard* y *alerts*

```yaml
# infra/observabilidad/grafana/provisioning/datasources/datasources.yaml
# Fuentes de datos de Grafana, ENLAZADAS entre sí (módulo 84): de una traza a sus logs y de un log a su
# traza. De una métrica a una traza no hay enlace: se busca en Tempo (TraceQL). Los uid fijos son los que
# usan el panel y la alerta.
apiVersion: 1
datasources:
  - name: Prometheus
    uid: prometheus
    type: prometheus
    url: http://prometheus:9090
    isDefault: true
    jsonData:
      timeInterval: 15s
  - name: Tempo
    uid: tempo
    type: tempo
    url: http://tempo:3200
    jsonData:
      tracesToLogsV2: # desde un span: "ver los logs de esta traza"
        datasourceUid: loki
        filterByTraceID: true
        spanStartTimeShift: -1m
        spanEndTimeShift: 1m
        tags: [{ key: service.name, value: service_name }]
      tracesToMetrics:
        datasourceUid: prometheus
      nodeGraph: { enabled: true }
  - name: Loki
    uid: loki
    type: loki
    url: http://loki:3100
    jsonData:
      derivedFields: # desde una línea de log: botón "abrir la traza"
        - name: Traza
          matcherType: label # el trace_id llega como metadato estructurado del log OTLP
          matcherRegex: trace_id
          datasourceUid: tempo
          url: "$${__value.raw}"
          urlDisplayLabel: Ver la traza
```

Los enlaces entre *data sources* son lo que convierte tres almacenes en una herramienta: desde un *span*, el botón **"Logs for this trace"** abre en Loki los *logs* de esa *trace*; desde una línea de *log*, **"Ver la traza"** abre la *trace* en Tempo. De la *metric* a la *trace* no hay botón (no se configuran *exemplars*): se busca. En *Explore → Tempo*, con TraceQL, `{ resource.service.name = "gastos-web" && span.http.route =~ ".*movimientos.*" && duration > 1s }` devuelve las *requests* lentas de esa *route*.

```yaml
# infra/observabilidad/grafana/provisioning/dashboards/dashboards.yaml
apiVersion: 1
providers:
  - name: gastos
    folder: Gastos
    type: file
    options:
      path: /var/lib/grafana/dashboards # infra/observabilidad/grafana/dashboards, montado en el compose
```

#### Leer una *query* de PromQL

El *dashboard* y las *alerts* hablan **PromQL**, el lenguaje de *queries* de Prometheus. Para leerlas hacen falta dos cosas: cómo se llama en Prometheus cada *metric* de OpenTelemetry y cuatro funciones.

| En OpenTelemetry | En Prometheus | Ejemplo |
|---|---|---|
| Puntos en el nombre y en los *attributes* | Guiones bajos | `http.route` → `http_route` |
| La unidad | Un sufijo; las unidades entre llaves (`{ticket}`) no se añaden | `s` → `_seconds` |
| Un *counter* | Acaba en `_total` | `gastos.tickets.procesados` → `gastos_tickets_procesados_total` |
| Un *histogram* | Tres series: `_bucket` (con la *label* `le`, «menor o igual que»), `_count` y `_sum` | `gastos.ia.duracion` → `gastos_ia_duracion_seconds_bucket{le="0.5"}` |
| `service.name` del Resource | La *label* `job` | `job="gastos-web"` |

| Función | Qué devuelve |
|---|---|
| `rate(x[5m])` | Lo que sube un *counter* por segundo, de media en la ventana (`$__rate_interval` es una ventana que calcula Grafana según el zoom de la gráfica) |
| `increase(x[24h])` | Lo que ha subido en total en la ventana |
| `sum by (a, b) (…)` | Suma las series y conserva solo esas *labels* |
| `histogram_quantile(0.95, …)` | El valor por debajo del cual queda el 95 % de las medidas, interpolando en línea recta dentro del *bucket* donde cae |

Así se lee la del p95 por *route* de la tabla de abajo: `rate(…_bucket[…])` da cuántas *requests* por segundo caen en cada *bucket*; `sum by (le, http_route)` junta los procesos y conserva el *bucket* y la *route*; `histogram_quantile(0.95, …)` saca el p95 de cada *route*. `le` tiene que quedar en el `by`: sin él no quedan *buckets* de los que sacar el percentil.

El *dashboard* (`infra/observabilidad/grafana/dashboards/gastos.json`, en `code_base/4.proyecto-final-ampliado/`) tiene estas *queries*:

| *Panel* | *Query* (PromQL / LogQL) |
|---|---|
| *Requests* por segundo | `sum(rate(http_server_request_duration_seconds_count{job="gastos-web"}[$__rate_interval]))` |
| Errores 5xx | las de código `5..` entre todas |
| *Latency* p95 de la API y por *route* | `histogram_quantile(0.95, sum by (le, http_route) (rate(http_server_request_duration_seconds_bucket{job="gastos-web"}[$__rate_interval])))` |
| Tickets procesados (24 h) | `round(sum by (estado) (increase(gastos_tickets_procesados_total[24h])))` |
| Duración p95 de las *tasks* de Celery | `histogram_quantile(0.95, sum by (le, task) (rate(flower_task_runtime_seconds_bucket[$__rate_interval])))` |
| Llamadas a la IA: p95 | igual, con `http_client_request_duration_seconds_bucket` |
| *Warnings* y errores en los *logs* | `{service_name=~"gastos-.+"} \| severity_text=~"WARN\|WARNING\|ERROR\|CRITICAL"` |

Dos detalles del fichero: las *routes* se acortan con *transformations* "Rename by regex" (`hogares/<hogar>/movimientos/` en lugar del patrón completo), y los *data sources* son **variables** (`${prometheus}`, `${loki}`). Así el mismo JSON funciona aquí y en Grafana Cloud, donde los *data sources* tienen otros nombres (§8).

> 🔎 **Los *buckets* por defecto no sirven para estas tareas.** La *instrumentation* de Celery crea el *histogram* `flower.task.runtime.seconds` con los *buckets* por defecto (0, 5, 10, 25… segundos): un OCR de 2 s y un aviso de 30 ms caerían en el mismo *bucket*, el de 0 a 5 s, y el p95 saldría 4,75 s para cualquier tarea: `histogram_quantile` interpola en línea recta dentro de ese *bucket*, 0 + 0,95 × 5 = 4,75 s, tarden 30 ms o 2 s. La `View` de `configurar()` le pone *buckets* pensados para estas tareas (de 10 ms a 60 s): así el *panel* separa `procesar_ticket` (759 ms en la *trace* de abajo; más con una foto grande) de los milisegundos de las demás.

Y las *alerts*:

```yaml
# infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
# Alertas de Grafana (módulo 84). Se evalúan cada minuto; "for" evita avisar por un pico de segundos.
apiVersion: 1
groups:
  - orgId: 1
    name: gastos-api
    folder: Gastos
    interval: 1m
    rules:
      - uid: api-lenta
        title: La API va lenta (p95 > 1 s)
        condition: C
        for: 5m
        annotations:
          summary: "El 95 % de las peticiones a la API tarda más de 1 s desde hace 5 minutos"
          description: "Mira el panel 'Latencia p95 por ruta' y abre una traza lenta de esa ruta en Tempo"
        labels: { severidad: aviso }
        noDataState: OK # sin tráfico no hay latencia: no es un problema
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 300, to: 0 }
            datasourceUid: prometheus
            model:
              expr: histogram_quantile(0.95, sum by (le) (rate(http_server_request_duration_seconds_bucket{job="gastos-web"}[5m])))
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [1] } }] }
      - uid: api-errores
        title: Errores 5xx en la API (> 5 %)
        condition: C
        for: 5m
        annotations:
          summary: "Más del 5 % de las peticiones termina en un error 5xx"
          description: "Busca el error en Sentry (lleva el trace_id) o filtra en Loki por severity_text=ERROR"
        labels: { severidad: critica }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 300, to: 0 }
            datasourceUid: prometheus
            model:
              expr: (sum(rate(http_server_request_duration_seconds_count{job="gastos-web",http_response_status_code=~"5.."}[5m])) or vector(0)) / sum(rate(http_server_request_duration_seconds_count{job="gastos-web"}[5m]))
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.05] } }] }
```

`for: 5m` evita avisar por un pico de segundos, y `noDataState: OK` evita avisar de madrugada porque no hay tráfico (sin *requests* no hay *latency* que calcular). Dónde llegan los avisos (email, Telegram, Slack…) se configura en *Alerting → Contact points*.

### El recorrido de un ticket, de verdad

Con todo en marcha (Django como en producción, con gunicorn + uvicorn, un *worker* de Celery contra RabbitMQ, S3 y una IA de mentira que contesta al momento), un usuario entra, mira el *dashboard*, busca y sube la foto de un ticket. Su *trace* en Tempo, tal cual (el segundo ticket del *worker*; del primero, abajo):

| Empieza | Dura | Proceso | *Span* |
|---|---|---|---|
| 0 ms | 43 ms | gastos-web | `POST …/hogares/<hogar>/tickets/` |
| 7–17 ms | ~1 ms c/u | gastos-web | 5 `SELECT` (usuario, *permissions*, cuenta) y `GET`/`SET` de Redis (*rate limiting*) |
| 19 ms | 6 ms | gastos-web | `S3.PutObject` (la foto) |
| 25 ms | 3 ms | gastos-web | `INSERT` del ticket |
| 38 ms | 0,4 ms | gastos-web | `apply_async/tickets.tasks.procesar_ticket`: publica en RabbitMQ |
| 43 ms | 759 ms | gastos-worker | `run/tickets.tasks.procesar_ticket`: **otro proceso**, la misma *trace* |
| 61 ms | 690 ms | gastos-worker | `ticket.ocr`: dos `S3.HeadObject` y un `S3.GetObject` (10 ms) y Tesseract (el resto) |
| 755 ms | 9 ms | gastos-worker | `ticket.ia`, con su `POST` a la IA (3 ms) |
| 764–777 ms | | gastos-worker | el gasto: líneas, `INSERT` del movimiento, `UPDATE` del ticket |
| ~2,8 s | 5 ms | gastos-worker | `run/notificaciones.tasks.emitir_evento_hogar` (el aviso por WebSocket) |
| ~10,8 s | 13 ms | gastos-worker | `run/finanzas.tasks.comprobar_presupuestos_tarea` |

En una sola vista se ve lo que antes había que adivinar:

- **El OCR es el 90 % del tiempo.** Si un día los tickets tardan, empieza por ahí, no por la IA.
- **`ticket.ia` es casi solo la llamada a la IA** (9 ms, con la IA de mentira): el cliente HTTP es uno por proceso (módulo 74). El primer ticket de cada *worker* tarda más porque lo crea: en la misma prueba, `ticket.ia` del primer ticket, 59 ms, con un `POST` de 1,5 ms. (La primera petición de cada proceso de la web también: la conexión con RabbitMQ, el cliente de boto3…)
- **La comprobación de presupuestos llega 10 s después**, con la misma *trace*: es la agrupación de 10 s del módulo 76 (`agrupar()`), que junta en una sola comprobación los cambios de esa ventana.

![La trace del ticket en Tempo: la request, la tarea en otro proceso y cada query](img/84-traza.png)

![De una línea de log ("Ticket 19 terminado") a su trace, con un clic](img/84-log-a-traza.png)

> 🔎 **Los *spans* de la última tarea de cada proceso.** `worker-ocr` recicla su proceso cada 50 tickets (`--max-tasks-per-child 50`, módulo 83). Los *batch processors* vacían su *queue* al salir… con `atexit`, y los procesos hijos (*child processes*) de Celery salen con `os._exit()`, que se salta `atexit`. Probado con `--max-tasks-per-child 1` (un proceso por ticket): sin más, de cada ticket solo llega a Tempo la parte de la web. Por eso `_vaciar_al_salir()` engancha el *signal* `worker_process_shutdown`, que Celery envía **en el hijo** justo antes de salir: con él llegan completas las *traces* de todos los tickets.

> 🔎 **Cómo se probó.** Con las ***images* oficiales** de Docker Hub de este *compose* (collector 0.163.1, Tempo 3.1.0, Loki 3.7.9, Prometheus 3.5.0, Grafana 13.2.4): `docker compose -f compose.yaml -f compose.observabilidad.yaml up -d`, Django y el *worker* en local con `OTEL_ENABLED=true`, y Grafana arranca con los tres *data sources*, el *dashboard* «Gastos · visión general» y las dos *alerts* del módulo (tres con la del ejercicio 2). Las *traces*, los *logs* y las *metrics* llegan. Los avisos de arranque de Tempo (`no jobs found`) y de Loki (`empty ring`) son normales y desaparecen solos. 🔎 El *collector* 0.163 avisa de que los *exporters* `otlp` y `otlphttp` se han renombrado a `otlp_grpc` y `otlp_http`: el curso ya usa los nombres nuevos (los dos ficheros pasan `otelcol validate` sin avisos).

> 🔎 **Tempo 3 cambió su configuración.** Los ejemplos de Tempo 2 llevan un bloque `compactor:` con la retención; en la 3.x ese bloque **no existe** y Tempo no arranca ("field compactor not found in type app.Config"). Si copias una configuración de un artículo, mira para qué versión es.

## 8. Producción: el *collector* y Grafana Cloud

En la VM solo se añade **el *collector***. Los procesos de Python le envían todo por la red interna (`collector:4318`), y él lo reenvía a Grafana Cloud con las credenciales. Tempo, Loki, Prometheus y Grafana los pone Grafana Cloud, con su capa gratuita: nada que mantener.

```yaml
# infra/observabilidad/otelcol.prod.yaml — el collector EN PRODUCCIÓN (módulo 84)
# Corre en la máquina junto a Gastos y reenvía todo a Grafana Cloud. Los procesos de Python no saben nada
# de Grafana Cloud: hablan con "collector:4318" en la red interna. Cambiar de proveedor = cambiar este fichero.
extensions:
  basicauth/grafana_cloud: # Grafana Cloud: usuario = id de la instancia, contraseña = token de acceso
    client_auth:
      username: ${env:GRAFANA_CLOUD_INSTANCE_ID}
      password: ${env:GRAFANA_CLOUD_TOKEN}

receivers:
  otlp:
    protocols:
      http: { endpoint: 0.0.0.0:4318 }

processors:
  memory_limiter: { check_interval: 1s, limit_mib: 200 }
  # Muestreo de COLA: se decide con la traza ya completa. Se guardan TODAS las que tienen un error o
  # tardan más de 1 s, y un 10 % del resto. En el SDK no se puede (al empezar no se sabe cómo acabará).
  tail_sampling:
    decision_wait: 10s # espera a que lleguen todos los spans de la traza (Celery incluido)
    policies:
      - { name: errores, type: status_code, status_code: { status_codes: [ERROR] } }
      - { name: lentas, type: latency, latency: { threshold_ms: 1000 } }
      - { name: el-resto, type: probabilistic, probabilistic: { sampling_percentage: 10 } }
  batch: {}

exporters:
  otlp_http/grafana_cloud: # trazas, métricas y logs, todo al mismo endpoint OTLP de Grafana Cloud
    endpoint: ${env:GRAFANA_CLOUD_OTLP_ENDPOINT} # https://otlp-gateway-prod-<región>.grafana.net/otlp
    auth: { authenticator: basicauth/grafana_cloud }

service:
  # (sin health_check: la imagen es distroless, sin shell ni curl, y Docker no tendría con qué consultarlo)
  extensions: [basicauth/grafana_cloud]
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, tail_sampling, batch]
      exporters: [otlp_http/grafana_cloud]
    metrics: # las métricas NO se muestrean: son agregados, ya son baratas
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp_http/grafana_cloud]
    logs:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp_http/grafana_cloud]
```

**El muestreo de cola** (*tail sampling*) es lo que hace barata la producción. En el SDK no se muestrea: no se fija `OTEL_TRACES_SAMPLER`, y el valor por defecto (`parentbased_always_on`) lo envía todo. Muestrear ahí, al empezar la *trace*, es el ***head sampling***, y no sirve para esto: al **empezar** una *request* no se sabe si acabará en error o será lenta. El *collector* espera 10 s a tener la *trace* completa y entonces decide: **todas** las que tienen un error o tardan más de 1 s, y un 10 % del resto. Las *metrics* no se muestrean: ya son agregados, y son baratas.

Probado con un *script* que envía al *collector* de producción 200 *traces* rápidas, 5 con error y 5 de 1,5 s, y un segundo *collector* haciendo de Grafana Cloud (con la misma autenticación básica):

| Enviadas | Guardadas | |
|---|---|---|
| 200 rápidas (20 ms) | **21** | ~10 %, como se pidió |
| 5 con error | **5** | todas |
| 5 lentas (1,5 s) | **5** | todas |

Y con credenciales: sin ellas o con un *token* incorrecto, `401`; con las buenas, `200`. Una *trace* de ticket real (que dura más de 1 s por el OCR) llegó **completa**, incluida la tarea de presupuestos, que llega más de 10 s después (la agrupación del módulo 76), fuera de la ventana de 10 s: el *processor* recuerda las *traces* que ya decidió guardar.

En `compose.prod.yaml`, el servicio nuevo y un nombre por proceso:

```yaml
# compose.prod.yaml
  collector: # módulo 84: recibe la telemetría de todos los procesos y la envía a Grafana Cloud
    image: otel/opentelemetry-collector-contrib:0.163.1
    restart: unless-stopped
    command: ["--config=/etc/otelcol/config.yaml"]
    volumes: ["./infra/observabilidad/otelcol.prod.yaml:/etc/otelcol/config.yaml:ro"]
    environment: # solo estas tres: el collector no necesita (ni debe ver) el resto del .env
      GRAFANA_CLOUD_OTLP_ENDPOINT: ${GRAFANA_CLOUD_OTLP_ENDPOINT:-}
      GRAFANA_CLOUD_INSTANCE_ID: ${GRAFANA_CLOUD_INSTANCE_ID:-}
      GRAFANA_CLOUD_TOKEN: ${GRAFANA_CLOUD_TOKEN:-}
    expose: ["4318"] # solo en la red interna: nada de OTLP abierto a Internet
    # Sin healthcheck: la imagen no trae shell ni curl (distroless). Si cae, los SDK reintentan y
    # descartan; la aplicación sigue funcionando igual.
    deploy:
      resources:
        limits: { memory: 256m }
    logging:
      driver: json-file
      options: { max-size: "10m", max-file: "3" }
```

```yaml
# compose.prod.yaml (extracto): cada proceso de Python, con su nombre en Grafana
  migrate:      { environment: { OTEL_SERVICE_NAME: gastos-migrate } }
  web:          { environment: { OTEL_SERVICE_NAME: gastos-web, DB_POOL_MAX: "4" } }
  worker:       { environment: { OTEL_SERVICE_NAME: gastos-worker } }
  worker-ocr:   { environment: { OTEL_SERVICE_NAME: gastos-worker-ocr } }
  beat:         { environment: { OTEL_SERVICE_NAME: gastos-beat } }
  tasks-worker: { environment: { OTEL_SERVICE_NAME: gastos-tasks-worker } }
```

```bash
# .env.example
# ── OpenTelemetry → Grafana Cloud (módulo 84) ──
# Sin OTEL_ENABLED=true, Gastos no genera telemetría (y el collector no recibe nada).
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318
OTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=produccion
# Grafana Cloud → tu stack → OpenTelemetry → Configure: el endpoint, el "Instance ID" y un token
GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-prod-eu-west-2.grafana.net/otlp
GRAFANA_CLOUD_INSTANCE_ID=
GRAFANA_CLOUD_TOKEN=
# Enlace a la traza desde los errores de Sentry ({trace_id} se sustituye)
GRAFANA_TRAZA_URL=
```

Y dos líneas de *deployment*: `release.yml` copia también `infra/observabilidad/otelcol.prod.yaml` a la VM, y `desplegar.sh` arranca el *collector* junto a la base de datos (`up -d db redis rabbitmq collector`), antes que los procesos que le envían datos.

### Grafana Cloud, paso a paso

1. **Cuenta gratuita** en [grafana.com](https://grafana.com/) y un *stack*. Elige una región de la UE (los datos de tu app, cerca y bajo el RGPD).
2. En el portal del *stack*, la tarjeta **OpenTelemetry**: copia la **URL del endpoint OTLP** (termina en `/otlp`) y el **Instance ID**. No pulses "Generate now".
3. **Un *token***: en tu Grafana Cloud, *Administration → Users and access → Cloud access policies → Create access policy*, con las *permissions* `metrics:write`, `logs:write` y `traces:write`. Después, *Add token*, y cópialo (empieza por `glc_`; solo se muestra una vez).
4. En el `.env` del servidor: `OTEL_ENABLED=true`, `GRAFANA_CLOUD_OTLP_ENDPOINT`, `GRAFANA_CLOUD_INSTANCE_ID` y `GRAFANA_CLOUD_TOKEN`. Despliega.
5. **El *dashboard***: *Dashboards → New → Import*, sube `gastos.json` y elige arriba los *data sources* de tu *stack* (`grafanacloud-…-prom` y `grafanacloud-…-logs`).
6. **Las *alerts***: créalas en *Alerting → Alert rules → New alert rule* con las mismas *queries* y umbrales (*thresholds*) de `reglas.yaml` (con el *data source* de tu *stack*), y un *contact point* con tu email. A mano está bien para dos reglas; en una empresa se versionan como el resto de la infraestructura, con el *provider* de Terraform de Grafana (`grafana_rule_group`, el mismo enfoque que el 86 usa para Vercel) o importando `reglas.yaml` por la API de *provisioning* de Grafana.
7. **Comprobar**: *Explore → Tempo → Search*, `service.name = gastos-web`. Si no llega nada: `docker compose -f compose.prod.yaml logs collector` (un 401 es el *token*; un "connection refused", el endpoint).

> 💡 La capa gratuita (*free tier*) de Grafana Cloud tiene límites de series de *metrics*, de GB de *logs* y *traces* y de retención; consulta los actuales en [grafana.com/pricing](https://grafana.com/pricing/). Para hacerte una idea: con 5 procesos, Gastos generaba unas **650 series** activas, y casi todas son los *buckets* del *histogram* de *latency* (15 *buckets* × *routes* × códigos). El *tail sampling* es lo que mantiene las *traces* a raya.

### De un error de Sentry a su *trace*

Sentry sigue siendo quien avisa de los errores (módulo 30). Con OpenTelemetry activo, sus *traces* de *performance* sobran (`traces_sample_rate=0.0`), y cada error lleva el `trace_id` de su *trace*:

```python
# backend/config/settings/prod.py
# ── Sentry (módulo 30) ──
if dsn := env("SENTRY_DSN", default=""):
    import sentry_sdk

    from core.telemetria import enlazar_sentry

    sentry_sdk.init(
        dsn=dsn,
        environment="produccion",
        release=env("VERSION", default=None),
        # Con OpenTelemetry activo (módulo 84) las trazas van a Grafana: Sentry solo para errores
        traces_sample_rate=0.0 if env.bool("OTEL_ENABLED", default=False) else 0.1,
        # sin datos personales: es el comportamiento por defecto (send_default_pii está obsoleto)
        before_send=enlazar_sentry,  # cada error lleva el trace_id de su traza en Grafana (módulo 84)
    )
```

```python
# backend/core/telemetria.py
# ── Sentry → Grafana ──


def enlazar_sentry(evento: dict, hint) -> dict:
    """before_send de Sentry: añade al error el trace_id de OpenTelemetry y un enlace a su traza.

    Sentry dice QUÉ se ha roto (la excepción, la línea); Grafana, POR DÓNDE pasó esa petición antes
    (qué consultas, qué tarea, cuánto tardó cada paso). Con el trace_id como etiqueta, desde el error en
    Sentry se abre la traza completa en Grafana con un clic, y se puede buscar al revés.
    """
    from opentelemetry import trace

    contexto = trace.get_current_span().get_span_context()
    if not contexto.is_valid:
        return evento
    trace_id = format(contexto.trace_id, "032x")
    evento.setdefault("tags", {})["otel.trace_id"] = trace_id
    if base := os.environ.get("GRAFANA_TRAZA_URL"):  # p. ej. https://tu-stack.grafana.net/explore?…
        evento.setdefault("contexts", {})["grafana"] = {"traza": base.replace("{trace_id}", trace_id)}
    return evento
```

`GRAFANA_TRAZA_URL` es la dirección de una *trace* en tu Grafana con `{trace_id}` en lugar del id: abre cualquier *trace* en *Explore*, copia la URL del navegador y sustituye el id. En Sentry, el error trae el *tag* `otel.trace_id` y el enlace en el contexto "grafana". Lo comprueba el test `test_sentry_y_la_traza_comparten_trace_id_en_un_error_real` (§6).

> 💡 **¿Y el navegador?** La *trace* empieza en Django. El *frontend* recibe el *header* `traceresponse` en cada *response* (con el `trace_id`), útil para incluirlo en un informe de error. Instrumentar el propio Angular (tiempos de carga, errores de JavaScript, la *request* desde el clic) se hace con [Grafana Faro](https://grafana.com/docs/grafana-cloud/monitor-applications/frontend-observability/), que envía a Grafana Cloud: queda fuera de este módulo, pero encaja con todo lo de aquí.

## 9. Cuánto cuesta

Misma máquina (2 CPU), mismo *script* de carga (*load test*: 8 clientes durante 40 s contra la lista de movimientos), dos pasadas por configuración. Atención: el *collector*, Tempo, Loki, Prometheus y Grafana corrían en **la misma máquina**; en producción la mayoría está en Grafana Cloud.

| | *Requests*/s | p50 | p99 |
|---|---|---|---|
| Sin OpenTelemetry | 24,9 · 25,9 | 324 · 331 ms | 767 · 693 ms |
| Con OpenTelemetry | 24,6 · 24,7 | 311 · 316 ms | 808 · 841 ms |

Un ~3 % menos de *requests* por segundo y algo más de cola en el p99, y la mediana dentro del ruido. Es el precio habitual de la *auto-instrumentation*. Si algún día pesa, lo primero es quitar *spans* que no aportan (por ejemplo, los de Redis), no apagarlo todo.

---

## ✅ Resultado del módulo

*Gastos* se ve por dentro: cada *request* es una *trace* que cruza procesos y RabbitMQ, cada *log* sabe a qué *trace* pertenece, y un *dashboard* de Grafana dice cómo va todo, con *alerts* cuando no va bien. En local con el *stack* completo de Grafana, y en producción con un *collector* que filtra y envía a Grafana Cloud. Apagado por defecto y sin tocar la *business logic*. Y siete detalles, cada uno con su ajuste, que solo se ven mirando la telemetría de verdad: conexiones sin instrumentar, S3 en otro *thread*, *logs* de Celery que no llegan, un *attribute* que pisaría el `trace_id`, *spans* perdidos al reciclar procesos, un bucle de avisos con el *collector* caído y *counters* que no cuentan el primer *event*.

## ❌ Errores típicos

- **Instrumentar tarde**: después de abrir conexiones o de cargar los *middlewares*. No hay error: simplemente faltan *spans*.
- **Datos personales en las *traces***: emails, importes o el texto de un ticket como *attributes*, o capturar *headers* y *bodies*.
- ***Labels* de alta *cardinality* en las *metrics***: el id del usuario o la URL con ids. Cada valor distinto es una serie; con miles de usuarios, miles de series (y la factura).
- **Muestrear en el SDK** (*head sampling*) "para ahorrar": pierdes justo las *traces* de los errores. Muestrea en el *collector*, con la *trace* completa.
- **Enviar directamente a Grafana Cloud desde la app**: credenciales en cada proceso y sin un sitio para filtrar o muestrear.
- **Olvidar los procesos que salen con `os._exit()`** (los hijos de Celery): sin vaciar los *batch*, se pierden los últimos datos.
- **Creerse los *buckets* por defecto de un *histogram***: un p95 calculado con *buckets* mal elegidos es un número inventado.
- ***Counters* que nacen con el primer *event***: `increase()` no cuenta ese primero. Inicializa las series a 0.
- **Copiar configuraciones de otra versión** (Tempo 2 frente a 3, *semantic conventions* antiguas frente a estables).


## 🏋️ Ejercicio

Cuatro mejoras que salen de **mirar** la telemetría. Haz cada una con su test.

1. ***Metrics* de las importaciones.** Un *counter* `gastos.importaciones` con las *labels* `formato` y `estado` (completada / error), y otro `gastos.importaciones.movimientos` con los movimientos creados. Añade un *panel* "Importaciones (24 h)". Pista: ¿por qué el *counter* de tickets se inicializa a 0 al arrancar?
2. **Tickets atascados.** El *backoffice* (módulo 79) ya sabe qué tickets llevan demasiado tiempo en "procesando". Publícalo como un *gauge* `gastos.tickets.atascados` y crea una *alert* "Hay tickets atascados" (más de 0 durante 15 minutos). Pista: no es un *counter*; es un valor que se **lee** cuando se exportan las métricas.
3. **¿Cuánto tarda la IA de verdad (y cuánto gasta)?** Con la IA de mentira del §7, la llamada son unos milisegundos; con un modelo de verdad, segundos, y depende del modelo. Añade a `ticket.ia` los *attributes* de las *semantic conventions* de GenAI de OpenTelemetry (`gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`) y un *histogram* `gastos.ia.duracion` con la duración de cada llamada, por modelo, con su *panel* "IA: duración p95 por modelo". Pista: los *tokens* vienen en la *response* (`usage`); el texto del ticket **no** debe salir.
4. **N+1 con *traces*.** Un test que cuente los *spans* SQL de las listas de movimientos, presupuestos y categorías y del *dashboard* con 2 y con 22 filas, y falle si el número de *queries* crece con las filas. Rompe a propósito un `select_related` para ver que lo detecta.

<details>
<summary>Solución</summary>

### 1. *Metrics* de las importaciones

```diff
diff --git a/backend/importaciones/services.py b/backend/importaciones/services.py
index 0757aaa..6e9a8b6 100644
--- a/backend/importaciones/services.py
+++ b/backend/importaciones/services.py
@@ -11,6 +11,7 @@ from django.conf import settings
 from django.db import transaction
 from django.db.models import F
 from django.utils import timezone
+from opentelemetry import metrics
 
 from finanzas.models import Movimiento
 from finanzas.normalizacion import normalizar
@@ -26,6 +27,22 @@ from .signals import importacion_analizada, importacion_progreso, importacion_te
 E = Importacion.Estado
 A = FilaImportacion.Accion
 
+# Módulo 84, ejercicio 1: métricas de negocio de las importaciones. En Prometheus:
+#   gastos_importaciones_total{formato="csv",estado="completada"}  y  gastos_importaciones_movimientos_total
+_medidor = metrics.get_meter("gastos.importaciones")
+importaciones = _medidor.create_counter(
+    "gastos.importaciones", unit="{importacion}", description="Importaciones terminadas, por formato y estado"
+)
+movimientos_creados = _medidor.create_counter(
+    "gastos.importaciones.movimientos", unit="{movimiento}", description="Movimientos nuevos creados al importar"
+)
+# Todas las series, a 0 desde el arranque: increase() de Prometheus no puede contar el salto "no existía → 1",
+# y sin esto la PRIMERA importación de cada proceso no aparecería en el panel (marcaría 0)
+for _formato in Importacion.Formato.values:
+    movimientos_creados.add(0, {"formato": _formato})
+    for _estado in (E.COMPLETADA, E.ERROR):
+        importaciones.add(0, {"formato": _formato, "estado": _estado})
+
 
 def _avisar(senal, importacion_id: int) -> None:
     transaction.on_commit(
@@ -227,6 +244,8 @@ def finalizar(importacion_id: int) -> Importacion:
         return imp
     imp.estado, imp.terminado_en = E.COMPLETADA, timezone.now()
     imp.save(update_fields=["estado", "terminado_en", "actualizado"])
+    importaciones.add(1, {"formato": imp.formato, "estado": E.COMPLETADA})
+    movimientos_creados.add(imp.creados, {"formato": imp.formato})
     # bulk_create no emite post_save: se avisa explícitamente a quien cachea o vigila presupuestos
     meses = _meses(imp.filas.exclude(movimiento=None))
     transaction.on_commit(lambda: movimientos_cambiados.send(sender=Movimiento, hogar_id=imp.hogar_id, meses=meses))
@@ -241,6 +260,8 @@ def fallar(importacion_id: int, mensaje: str) -> None:
         ).update(estado=E.ERROR, error=mensaje[:1000], terminado_en=timezone.now())
         if actualizadas:
             _avisar(importacion_terminada, importacion_id)
+            formato = Importacion.objects.filter(pk=importacion_id).values_list("formato", flat=True).get()
+            importaciones.add(1, {"formato": formato, "estado": E.ERROR})
 
 
 # ── 4. Deshacer ──
```

```python
# backend/importaciones/tests/test_telemetria.py
"""Módulo 84, ejercicio 1: las métricas de negocio de las importaciones."""

import pytest

from .conftest import CSV_BANCO_A
from .test_api import en_commit, escenario, subir, url  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db
TOTAL, MOVIMIENTOS = "gastos.importaciones", "gastos.importaciones.movimientos"
CSV_OK = (("estado", "completada"), ("formato", "csv"))
CSV_ERROR = (("estado", "error"), ("formato", "csv"))


def test_una_importacion_completada_suma_y_registra_sus_movimientos(
    telemetria,
    escenario,  # noqa: F811 (fixture de test_api)
    subir,  # noqa: F811
    cliente,
    en_commit,  # noqa: F811
):
    hogar, roles, cuenta = escenario
    # (en producción las series existen desde el arranque, a 0; en los tests, el proveedor de métricas se
    # configura después de importar el módulo y esos add(0) se pierden: de ahí el .get(…, 0))
    antes = telemetria.metrica(TOTAL).get(CSV_OK, 0)
    movimientos = telemetria.metrica(MOVIMIENTOS).get((("formato", "csv"),), 0)

    imp = subir(hogar, roles["miembro"], cuenta, CSV_BANCO_A).data
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp['id']}/confirmar/"), {})

    assert telemetria.metrica(TOTAL)[CSV_OK] == antes + 1
    assert telemetria.metrica(MOVIMIENTOS)[(("formato", "csv"),)] == movimientos + 5  # 5 filas nuevas


def test_una_importacion_fallida_cuenta_como_error(telemetria, escenario, subir):  # noqa: F811 (fixtures)
    hogar, roles, cuenta = escenario
    antes = telemetria.metrica(TOTAL).get(CSV_ERROR, 0)

    subir(hogar, roles["miembro"], cuenta, b"nombre;edad\nana;30\n")

    assert telemetria.metrica(TOTAL)[CSV_ERROR] == antes + 1
```

En Prometheus: `round(sum by (formato, estado) (increase(gastos_importaciones_total[24h])))`. Comprobado contra el Prometheus real: sin la inicialización a 0, la primera importación de cada proceso **no** sale en el *panel* (`increase()` necesita dos puntos, y la serie nace ya valiendo 1); con ella, cuenta desde la primera.

### 2. Tickets atascados: un *observable gauge*

```python
# backend/tickets/metricas.py
"""Módulo 84, ejercicio 2: los tickets atascados como métrica, para poder avisar de ellos.

Hasta ahora solo se veían si alguien abría la pantalla de soporte (módulo 79). Como métrica, Grafana
puede avisar cuando aparecen, aunque nadie esté mirando.
"""

from django.db import connection
from django.db.models import Q
from django.utils import timezone
from opentelemetry import metrics
from opentelemetry.metrics import Observation

from core import telemetria

from .models import ATASCADO, Ticket  # el mismo criterio que la pantalla de soporte: 30 min


def contar_atascados() -> int:
    limite = timezone.now() - ATASCADO
    return Ticket.objects.filter(
        Q(estado__in=[Ticket.Estado.PENDIENTE, Ticket.Estado.PROCESANDO]), actualizado__lt=limite
    ).count()


def _observar(_opciones):
    """La llama el SDK al exportar (cada 60 s), en SU hilo, no en el de una petición."""
    try:
        yield Observation(contar_atascados())
    except Exception:  # sin base de datos no hay dato: mejor un hueco en la gráfica que un valor falso
        return
    finally:
        # Ese hilo no pasa por el ciclo petición/respuesta de Django, que es quien cierra las conexiones:
        # sin esto, cada proceso dejaría una conexión abierta para siempre. (En los tests se lee la
        # métrica dentro de la transacción del test: ahí no se puede cerrar.)
        if not connection.in_atomic_block:
            connection.close()


def registrar() -> None:
    if not telemetria.metricas_globales():  # un solo proceso las exporta (Beat, en producción)
        return
    # Un gauge "observable": no se actualiza en el código, se LEE cuando toca exportar. Lo exporta un solo
    # proceso (metricas_globales); en Grafana sigue con max(), por si un despliegue deja dos a la vez
    metrics.get_meter("gastos.tickets").create_observable_gauge(
        "gastos.tickets.atascados",
        callbacks=[_observar],
        unit="{ticket}",
        description="Tickets pendientes o procesando sin cambios desde hace más de 30 minutos",
    )
```

**Un solo proceso lo exporta.** `registrar()` se llama en el `ready()` de la app, así que lo ejecutaría cada proceso con OpenTelemetry: los *workers* de gunicorn, los de Celery, Beat, `db_worker`… Cada uno haría su `COUNT` por minuto para exportar el mismo número. Es una métrica del sistema, no del proceso, y la exporta uno: Beat, que también es único. `metricas_globales()` (en `core/telemetria.py`) lee `METRICAS_GLOBALES`: `METRICAS_GLOBALES=false` en el `.env` de producción y `true` en el servicio `beat` de `compose.prod.yaml`; sin la variable (desarrollo, tests, donde hay un solo proceso), sí se registra. Las métricas del sistema que llegan después (la del *outbox*, en el módulo 85) siguen la misma regla.

```python
# backend/core/telemetria.py
def metricas_globales() -> bool:
    """¿Exporta ESTE proceso las métricas del sistema (como los tickets atascados)?"""
    return os.environ.get("METRICAS_GLOBALES", "true").lower() in {"1", "true", "yes"}
```

```yaml
# compose.prod.yaml (extracto)
  beat: # UNO solo: informes del día 1 y limpieza nocturna (módulo 78)
    environment: { OTEL_SERVICE_NAME: gastos-beat, METRICAS_GLOBALES: "true" } # las métricas del sistema, solo aquí
```

"Atascado" (pendiente o procesando sin moverse desde hace más de 30 minutos) es un criterio **de los tickets**, y ahora lo usan dos: la pantalla de soporte (módulo 79) y la métrica. La constante `ATASCADO` pasa a `tickets/models.py`, junto al modelo, y el *backoffice* la importa de ahí. Así `tickets` no depende del *backoffice* (que ya depende de `tickets`):

```diff
diff --git a/backend/backoffice/api/views.py b/backend/backoffice/api/views.py
index b581d05..8831b80 100644
--- a/backend/backoffice/api/views.py
+++ b/backend/backoffice/api/views.py
@@ -32,12 +32,11 @@ from importaciones.exceptions import EstadoNoPermitido as ImportacionNoDeshacibl
 from importaciones.models import Importacion
 from tickets import services as tickets
 from tickets.exceptions import EstadoNoPermitido as TicketNoReprocesable
-from tickets.models import Ticket
+from tickets.models import ATASCADO, Ticket
 
 from . import serializers as s
 
 PERSONAL = [IsAuthenticated, EsPersonal, PermisosPorAccion]
-ATASCADO = timedelta(minutes=30)  # un ticket vivo se reclama cada 15 min como mucho (retry_backoff_max=900)
 M = RegistroAuditoria.Accion.MODIFICAR
 
 
diff --git a/backend/tickets/models.py b/backend/tickets/models.py
index e061691..f723b64 100644
--- a/backend/tickets/models.py
+++ b/backend/tickets/models.py
@@ -1,4 +1,5 @@
 import uuid
+from datetime import timedelta
 from pathlib import Path
 
 from django.conf import settings
@@ -11,6 +12,9 @@ from core.models import ModeloConFechas
 from finanzas.models import Cuenta, Movimiento
 from hogares.models import Hogar
 
+# Pendiente o procesando sin moverse desde hace más de esto: atascado (pantalla de soporte y métrica, módulo 84)
+ATASCADO = timedelta(minutes=30)
+
 
 def ruta_ticket(instancia: "Ticket", nombre: str) -> str:
     """Nunca se usa el nombre que manda el cliente: evita colisiones, rutas raras y filtrar datos (módulo 20)."""
```

Y la métrica se registra al arrancar la app:

```diff
diff --git a/backend/tickets/apps.py b/backend/tickets/apps.py
index 0e6b40a..af5903c 100644
--- a/backend/tickets/apps.py
+++ b/backend/tickets/apps.py
@@ -4,3 +4,8 @@ from django.apps import AppConfig
 class TicketsConfig(AppConfig):
     default_auto_field = "django.db.models.BigAutoField"
     name = "tickets"
+
+    def ready(self):
+        from . import metricas
+
+        metricas.registrar()  # sin OpenTelemetry activo, el SDK nunca llama a la función
```

```python
# backend/tickets/tests/test_metricas.py
"""Módulo 84, ejercicio 2: el gauge de tickets atascados."""

from datetime import timedelta

import pytest
from django.utils import timezone

from conftest import CuentaFactory
from tickets.models import Ticket

pytestmark = pytest.mark.django_db


def _ticket(hogar, estado, hace):
    t = Ticket.objects.create(
        hogar=hogar,
        cuenta=CuentaFactory(hogar=hogar),
        archivo="tickets/x.jpg",
        tipo="image/jpeg",
        huella_archivo=f"{estado}-{hace}",
        estado=estado,
    )
    Ticket.objects.filter(pk=t.pk).update(actualizado=timezone.now() - hace)  # auto_now: hay que forzarlo


def test_cuenta_solo_los_que_llevan_mas_de_30_minutos_sin_moverse(telemetria, hogar_con_roles):
    hogar, _ = hogar_con_roles
    _ticket(hogar, Ticket.Estado.PENDIENTE, timedelta(minutes=40))  # atascado
    _ticket(hogar, Ticket.Estado.PROCESANDO, timedelta(hours=3))  # atascado
    _ticket(hogar, Ticket.Estado.PENDIENTE, timedelta(minutes=2))  # recién subido: no
    _ticket(hogar, Ticket.Estado.PROCESADO, timedelta(days=2))  # terminado hace mucho: no

    assert telemetria.metrica("gastos.tickets.atascados") == {(): 2}
```

La *alert*, junto a las otras:

```diff
diff --git a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
index b75aa28..387b374 100644
--- a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
+++ b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
@@ -46,3 +46,30 @@ groups:
           - refId: C
             datasourceUid: __expr__
             model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.05] } }] }
+  # Ejercicios del módulo 84: alertas de NEGOCIO (las de arriba son técnicas)
+  - orgId: 1
+    name: gastos-negocio
+    folder: Gastos
+    interval: 1m
+    rules:
+      - uid: tickets-atascados
+        title: Hay tickets atascados
+        condition: C
+        for: 15m # un ticket recién subido puede esperar en la cola; atascado de verdad, no se mueve
+        annotations:
+          summary: "{{ $values.A }} ticket(s) llevan más de 30 minutos pendientes o procesando"
+          description: "Soporte → Tickets atascados → Reprocesar (módulo 79). ¿Está vivo worker-ocr?"
+        labels: { severidad: aviso }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 300, to: 0 }
+            datasourceUid: prometheus
+            model:
+              # max, no sum: en producción lo exporta Beat (en desarrollo, cada proceso) y un despliegue puede dejar dos a la vez
+              expr: max(gastos_tickets_atascados)
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
```

Se usa `max()` y no `sum()` aunque en producción lo exporte un solo proceso: si un despliegue deja dos Beat a la vez (el que se va y el que llega), o en desarrollo, donde sin `METRICAS_GLOBALES` lo exporta cada proceso (`gastos-web`, `gastos-worker`), todos leen la misma tabla y `sum()` multiplicaría el número. Comprobado: con dos tickets dejados en "procesando" hace una hora, el *panel* marca 2 y la *alert* pasa a *Pending* (pasaría a *Firing* tras 15 minutos así).

### 3. ¿Cuánto tarda la IA de verdad (y cuánto gasta)?

El sitio es `ClienteIA._enviar`, y no `services.procesar`: el modelo que ha contestado y los *tokens* vienen en la *response*, que solo ve el cliente, y la duración medida alrededor del `post` es la de la IA, no la de nuestro código:

```diff
diff --git a/backend/tickets/ia.py b/backend/tickets/ia.py
index b1d1a9a..91afb3d 100644
--- a/backend/tickets/ia.py
+++ b/backend/tickets/ia.py
@@ -8,10 +8,12 @@ IA_BASE_URL, IA_MODELO e IA_API_KEY. El resto del proyecto solo conoce `extraer_
 import base64
 import functools
 import json
+import time
 from decimal import ROUND_HALF_UP, Decimal
 
 import httpx
 from django.conf import settings
+from opentelemetry import metrics, trace
 from rest_framework import serializers
 
 from core.circuito import CircuitBreaker
@@ -31,7 +33,17 @@ class ErrorRespuestaIA(ErrorIA):
 
 # Solo cuenta lo transitorio: un ErrorRespuestaIA (un ticket que el modelo no entiende) es culpa del ticket
 breaker_ia = CircuitBreaker("ia", umbral=5, enfriamiento=120, cuentan=(ErrorTransitorioIA,))
 
+# Módulo 84, ejercicio 3: cuánto tarda la IA, por modelo. Cubos pensados para un LLM (de 10 ms a 30 s): con
+# los cubos por defecto el p95 no diría nada (lo mismo que con la duración de las tareas, §2).
+# En Prometheus: gastos_ia_duracion_seconds_bucket{gen_ai_request_model="…"}
+duracion_ia = metrics.get_meter("gastos.tickets").create_histogram(
+    "gastos.ia.duracion",
+    unit="s",
+    description="Duración de las llamadas a la IA, por modelo",
+    explicit_bucket_boundaries_advisory=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30],
+)
+
 INSTRUCCIONES = """Extraes datos de tickets de compra (normalmente españoles) a partir del texto de un OCR,
 que puede tener errores de lectura. Reglas:
 - comercio: nombre comercial corto, sin forma jurídica ni dirección ("Mercadona", no "MERCADONA S.A. C/ Mayor 3").
@@ -161,10 +173,15 @@ class ClienteIA:
         return validar(self._enviar(cuerpo))
 
     def _enviar(self, cuerpo: dict) -> dict:
+        modelo = {"gen_ai.request.model": self.modelo}
+        inicio = time.perf_counter()
         try:
             r = self._http.post("chat/completions", json=cuerpo)
         except httpx.TransportError as e:  # timeouts, conexión rechazada, DNS…
+            duracion_ia.record(time.perf_counter() - inicio, modelo | {"error.type": e.__class__.__name__})
             raise ErrorTransitorioIA(f"Error de red: {e.__class__.__name__}") from e
+        duracion_ia.record(time.perf_counter() - inicio, modelo)
+        self._anotar_span(r)
         if r.status_code == 429 or r.status_code >= 500:
             raise ErrorTransitorioIA(f"HTTP {r.status_code}")
         if r.is_error:  # 400/401/403/404: petición o configuración incorrectas
@@ -174,6 +191,28 @@ class ClienteIA:
         except (KeyError, IndexError, TypeError, ValueError) as e:
             raise ErrorRespuestaIA("La respuesta no contiene un JSON válido") from e
 
+    def _anotar_span(self, r: httpx.Response) -> None:
+        """Atributos GenAI (semantic conventions de OpenTelemetry) en el span en curso: ticket.ia.
+
+        El modelo y los tokens (lo que se paga) sí; el prompt y la respuesta, nunca: son el texto del ticket.
+        """
+        span = trace.get_current_span()
+        if not span.is_recording():
+            return
+        span.set_attributes({"gen_ai.operation.name": "chat", "gen_ai.request.model": self.modelo})
+        try:
+            respuesta = r.json()
+        except ValueError:
+            return
+        if not isinstance(respuesta, dict):
+            return
+        if modelo := respuesta.get("model"):  # el que ha contestado de verdad (p. ej. con fecha de versión)
+            span.set_attribute("gen_ai.response.model", modelo)
+        uso = respuesta.get("usage") or {}  # Chat Completions: prompt_tokens / completion_tokens
+        for origen, destino in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens")):
+            if isinstance(uso.get(origen), int):
+                span.set_attribute(f"gen_ai.usage.{destino}", uso[origen])
+
 
 @functools.lru_cache(maxsize=4)  # uno por configuración (en los tests, settings cambia entre pruebas)
 def _cliente_del_proceso(base_url: str, api_key: str, modelo: str, timeout: float) -> ClienteIA:
```

- **Los nombres son los de las *semantic conventions* de GenAI** (`gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.*`): Tempo, Grafana o cualquier otro *backend* que las conozca los entienden sin configurar nada. Están en estado *Development*: los nombres pueden cambiar, como cambiaron los de HTTP antes de ser estables (§2).
- **Los *attributes* van al *span* en curso**, que es `ticket.ia` (el del cliente HTTP ya se ha cerrado al volver el `post`). `is_recording()`: sin SDK, ni se lee el JSON.
- **El modelo pedido y el que contesta** pueden no ser el mismo (`gemini-…-flash` frente a una versión con fecha): los dos ayudan a explicar un cambio de latencia o de calidad.
- **Ni el *prompt* ni la respuesta**: son el texto del ticket (§5). Los *tokens* sí: son lo que se paga, y con ellos en la *trace* se ve qué tickets salen caros (los que van con imagen).
- **El *histogram***, por modelo: pocos valores distintos (*cardinality* baja). Con `explicit_bucket_boundaries_advisory`, los cubos de un LLM (de 10 ms a 30 s) vienen con el instrumento, sin una `View` en `telemetria.py`; es la misma lección que la de las tareas de Celery (§2). Los errores de red se miden también, con `error.type`.

`metrica()` aprende a leer *histograms*: de un *counter* devuelve su valor; de un *histogram*, la pareja `(cuántas medidas, suma)`. Un punto de *histogram* no tiene `.value`, y sin este cambio el test de abajo da `AttributeError`:

```diff
diff --git a/backend/conftest.py b/backend/conftest.py
index a80d00e..9e0e126 100644
--- a/backend/conftest.py
+++ b/backend/conftest.py
@@ -110,7 +110,7 @@ class Telemetria:
         return [r.log_record for r in self._logs.get_finished_logs()]
 
     def metrica(self, nombre) -> dict:
-        """{atributos (como tupla ordenada): valor} de una métrica de suma (contador)."""
+        """{atributos (como tupla ordenada): valor} de una métrica (contador o histograma)."""
         datos = self._metricas.get_metrics_data()
         valores = {}
         for rm in datos.resource_metrics if datos else []:
@@ -118,7 +118,9 @@ class Telemetria:
                 for m in sm.metrics:
                     if m.name == nombre:
                         for p in m.data.data_points:
-                            valores[tuple(sorted(p.attributes.items()))] = p.value
+                            clave = tuple(sorted(p.attributes.items()))
+                            # contador: su valor; histograma: (cuántas medidas, suma)
+                            valores[clave] = p.value if hasattr(p, "value") else (p.count, p.sum)
         return valores
 
     def limpiar(self):
```

El test, con una respuesta que trae `model` y `usage`:

```diff
diff --git a/backend/tickets/tests/test_telemetria.py b/backend/tickets/tests/test_telemetria.py
index 8320f84..945685d 100644
--- a/backend/tickets/tests/test_telemetria.py
+++ b/backend/tickets/tests/test_telemetria.py
@@ -1,5 +1,6 @@
 """Módulo 84: la traza de un ticket, de la subida al gasto, y su métrica de negocio."""
 
+import httpx
 import pytest
 from opentelemetry import trace
 from opentelemetry.trace import SpanKind
@@ -9,6 +10,7 @@ from .test_api import escenario, subir  # noqa: F401 (fixtures)
 
 pytestmark = pytest.mark.django_db
 PROCESADOS = "gastos.tickets.procesados"
+DURACION_IA = "gastos.ia.duracion"
 
 
 def test_subir_un_ticket_es_una_sola_traza_de_punta_a_punta(telemetria, escenario, subir, respx_mock):  # noqa: F811
@@ -41,3 +43,32 @@ def test_subir_un_ticket_es_una_sola_traza_de_punta_a_punta(telemetria, escenari
     assert "Mercadona" not in repr([dict(s.attributes) for s in telemetria.spans()])
 
     assert telemetria.metrica(PROCESADOS)[(("estado", "procesado"),)] == antes + 1
+
+
+def test_ticket_ia_lleva_el_modelo_y_los_tokens_y_su_duracion_va_al_histograma(
+    telemetria,
+    escenario,  # noqa: F811 (fixture de test_api)
+    subir,  # noqa: F811
+    respx_mock,
+):
+    """Módulo 84, ejercicio 3: cuánto tarda la IA de verdad, y cuánto gasta, por modelo."""
+    hogar, roles, cuenta, _ = escenario
+    respuesta = respuesta_ia(datos_ia())
+    cuerpo = respuesta.json() | {
+        "model": "modelo-de-prueba-2026-10",
+        "usage": {"prompt_tokens": 412, "completion_tokens": 96},
+    }
+    respx_mock.post(URL_IA).mock(return_value=httpx.Response(200, json=cuerpo))
+    clave = (("gen_ai.request.model", "modelo-de-prueba"),)
+    antes = telemetria.metrica(DURACION_IA).get(clave, (0, 0))
+
+    assert subir(hogar, roles["miembro"], cuenta).status_code == 202
+
+    [ia] = telemetria.spans("ticket.ia")
+    assert ia.attributes["gen_ai.operation.name"] == "chat"
+    assert ia.attributes["gen_ai.request.model"] == "modelo-de-prueba"  # IA_MODELO
+    assert ia.attributes["gen_ai.response.model"] == "modelo-de-prueba-2026-10"  # el que contestó
+    assert ia.attributes["gen_ai.usage.input_tokens"] == 412
+    assert ia.attributes["gen_ai.usage.output_tokens"] == 96
+    veces, segundos = telemetria.metrica(DURACION_IA)[clave]
+    assert veces == antes[0] + 1 and segundos > antes[1]  # una llamada más, con su duración
```

Y el *panel*, debajo de los de los ejercicios 1 y 2 (el de *logs* baja una fila):

```json
{
  "id": 13,
  "title": "IA: duración p95 por modelo",
  "type": "timeseries",
  "datasource": {
    "type": "prometheus",
    "uid": "${prometheus}"
  },
  "gridPos": {
    "x": 0,
    "y": 28,
    "w": 24,
    "h": 8
  },
  "description": "Ejercicio 3: la llamada a la IA medida en nuestro código (histograma gastos.ia.duracion), por modelo",
  "targets": [
    {
      "refId": "A",
      "datasource": {
        "type": "prometheus",
        "uid": "${prometheus}"
      },
      "expr": "histogram_quantile(0.95, sum by (le, gen_ai_request_model) (rate(gastos_ia_duracion_seconds_bucket[$__rate_interval])))",
      "legendFormat": "{{gen_ai_request_model}}"
    }
  ],
  "fieldConfig": {
    "defaults": {
      "unit": "s"
    },
    "overrides": []
  },
  "options": {
    "legend": {
      "displayMode": "list",
      "placement": "right",
      "showLegend": true
    },
    "tooltip": {
      "mode": "multi"
    }
  }
}
```

Comprobado con el *stack* del §7 y una IA de mentira que contesta `model` y `usage` como lo hace Chat Completions: en Tempo, `ticket.ia` lleva `gen_ai.request.model = ia-de-mentira`, `gen_ai.response.model = ia-de-mentira-1`, `gen_ai.usage.input_tokens = 380` y `gen_ai.usage.output_tokens = 90`; en Prometheus aparece `gastos_ia_duracion_seconds_bucket{gen_ai_request_model="ia-de-mentira"}` y el *panel* dibuja su p95. Con la IA de mentira, todas las llamadas caen en el primer cubo (hasta 10 ms); con una de verdad, el *panel* es el que dice si cambiar de modelo compensa.

### 4. N+1 detectadas con *traces*

```python
# backend/finanzas/tests/test_consultas_trazas.py
"""Módulo 84, ejercicio 4: detectar consultas N+1 con las trazas, en un test.

Las trazas de producción enseñan las N+1 cuando ya están ahí (una petición con 200 spans SELECT).
El mismo dato, en un test: cuántas consultas SQL cuelgan de la traza de una petición. Si crece con el
número de filas, hay una N+1.
"""

import pytest
from django.core.cache import cache
from django.utils import timezone
from opentelemetry.trace import SpanKind

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory

pytestmark = pytest.mark.django_db


def consultas_de_la_peticion(telemetria) -> list[str]:
    """Las sentencias SQL de la (única) petición registrada, en orden."""
    [servidor] = [s for s in telemetria.spans() if s.kind == SpanKind.SERVER]
    hijos = [
        s
        for s in telemetria.spans()
        if s.attributes.get("db.system") == "postgresql" and s.context.trace_id == servidor.context.trace_id
    ]
    return [s.attributes["db.statement"] for s in sorted(hijos, key=lambda s: s.start_time)]


@pytest.mark.parametrize(
    "ruta",
    ["movimientos/", "presupuestos/", "categorias/", "dashboard/"],
)
def test_las_consultas_no_crecen_con_el_numero_de_filas(telemetria, hogar_con_roles, cliente, ruta):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)

    def medir(n):
        for _ in range(n):
            categoria = CategoriaFactory(hogar=hogar)
            # este mes: con fechas al azar, el dashboard se salta alguna consulta si un mes queda vacío,
            # y el test fallaría por los datos, no por una N+1
            MovimientoFactory(cuenta=cuenta, categoria=categoria, fecha=timezone.localdate())
        url = f"/api/v1/hogares/{hogar.pk}/{ruta}"
        cliente(roles["miembro"]).get(url)  # la 1.ª petición rellena cachés de Django (ContentType…)
        cache.clear()  # el dashboard se cachea (módulo 77): se mide el cálculo, no la caché
        telemetria.limpiar()
        assert cliente(roles["miembro"]).get(url).status_code == 200
        return consultas_de_la_peticion(telemetria)

    pocas, muchas = medir(2), medir(20)  # 2 y 22 movimientos con su categoría
    assert len(muchas) == len(pocas), "\n".join(c[:120] for c in muchas)
```

Probado rompiéndolo: quitando el `select_related` de la lista de movimientos, el test falla con **24 *queries* frente a 4**. Es lo mismo que `django_assert_num_queries`, pero contando lo que verías en Tempo, y sin fijar el número exacto: solo exige que no crezca con las filas.

Con los cuatro ejercicios, el *dashboard* tiene 12 gráficos (*panels*):

![El panel de Gastos en Grafana, con los paneles de los ejercicios](img/84-dashboard.png)

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>¿Qué es OpenTelemetry y qué problema resuelve?</summary>

Un estándar abierto (de la CNCF) para generar y enviar *traces*, *metrics* y *logs*: una API, SDKs para cada lenguaje, *instrumentations* para las librerías habituales y un protocolo (OTLP). Resuelve el "casarse" con un proveedor (*vendor lock-in*): instrumentas una vez y envías a Grafana, Datadog, Honeycomb… cambiando la configuración del *collector*, no el código.
</details>

<details>
<summary><i>Trace</i>, <i>span</i>, <i>metric</i> y <i>log</i>: ¿qué responde cada uno?</summary>

Una ***metric*** dice *cuánto* y *si va mal* (*latency* p95, errores por segundo): barata y agregada, ideal para *alerts*. Una ***trace*** dice *por dónde pasó una request concreta y cuánto tardó cada paso*; está hecha de *spans*, uno por operación, con su padre. Un ***log*** dice *qué pasó exactamente* en un punto. El valor está en enlazarlos: de la *alert* a la *metric*, de ahí a una *trace* lenta, y de la *trace* a sus *logs*.
</details>

<details>
<summary>¿Cómo sigue una <i>trace</i> de Django a un <i>worker</i> de Celery?</summary>

Por ***context propagation***: la *instrumentation* de Celery escribe el *header* `traceparent` (W3C Trace Context: `trace_id` y `span_id` del padre) en el mensaje al encolarlo, y el *worker* lo lee al ejecutarlo y crea su *span* como hijo. Lo mismo hace httpx con las *requests* HTTP salientes.
</details>

<details>
<summary>¿Para qué sirve el <i>collector</i>? ¿No puede la app enviar directamente a Grafana Cloud?</summary>

Podría, pero el *collector* separa la app del destino: las credenciales están en un solo sitio, la app envía rápido por la red local y no espera a Internet, y es donde se filtra, se agrupa (*batch*), se limita la memoria y se **muestrea** (*sampling*) con la *trace* completa. Cambiar de proveedor es cambiar su configuración.
</details>

<details>
<summary><i>Head sampling</i> frente a <i>tail sampling</i></summary>

El ***head sampling*** decide al empezar la *trace* (un 10 %, al azar): barato, pero descarta errores y *requests* lentas igual que las demás, porque aún no se sabe cómo acabarán. El ***tail sampling*** decide al final, con la *trace* completa: se guardan todos los errores y todas las lentas y una muestra del resto. Cuesta memoria en el *collector* y una espera (10 s en Gastos). Aquí: 21 de 200 *traces* rápidas, 5 de 5 con error y 5 de 5 lentas.
</details>

<details>
<summary>¿Qué es la <i>cardinality</i> y por qué importa en las <i>metrics</i>?</summary>

El número de series distintas: cada combinación de valores de las *labels* es una serie, que ocupa memoria y se paga. *Labels* como el id del usuario, el email o la URL con ids la disparan. Se usan valores acotados (la *route* como patrón, el *status code*, el estado de un ticket), y lo concreto se busca en las *traces*. Gastos genera unas 650 series, casi todas *buckets* de *histograms*.
</details>

<details>
<summary>¿Cómo evitas que salgan datos personales en la telemetría?</summary>

Qué se captura: la *instrumentation* no captura *headers* ni *bodies* por defecto, y las *queries* SQL salen con `%s` en lugar de los valores. Qué se añade: *attributes* que describen (`ocr.caracteres`, `ia.confianza`), nunca el contenido. Y un `SpanProcessor` que quita los valores de los parámetros de la URL antes de exportar. Con tests que lo comprueban, porque basta un cambio para que se cuele un email.
</details>

<details>
<summary>¿Cómo relacionas un <i>log</i> con su <i>trace</i>?</summary>

El `trace_id` va en cada registro de *log* (*log record*): como metadato en Loki (para el enlace "Ver la traza") y en el texto de la consola. Grafana tiene los enlaces configurados en los *data sources*: de Loki a Tempo por el `trace_id`, y de Tempo a Loki por el `trace_id` y el servicio.
</details>

<details>
<summary>¿Para qué tienes Sentry si ya tienes Grafana?</summary>

Hacen cosas distintas. Sentry agrupa los errores, enseña la excepción con su código y sus variables, y avisa de los nuevos. Grafana enseña el comportamiento: *latencies*, volumen, qué hizo una *request*. Cada error de Sentry lleva el `trace_id` y un enlace a su *trace* en Grafana; las *traces* de *performance* de Sentry se apagan para no pagar dos veces lo mismo.
</details>

<details>
<summary>¿Cuánto cuesta instrumentar?</summary>

Medido en Gastos: un ~3 % de *requests* por segundo y algo más de p99; la mediana, dentro del ruido. Los *spans* se exportan en segundo plano (*batch*). Si pesa, se quitan *spans* que no aportan o se muestrea en el SDK solo lo poco interesante (por ejemplo, las sondas de salud (*health checks*), que aquí ya se excluyen).
</details>

<details>
<summary>Cuéntame un problema que encontraste gracias a la telemetría</summary>

La propia telemetría hay que vigilarla: *spans* que se pierden al reciclar procesos de Celery (salen con `os._exit()`, que se salta `atexit`), *logs* de Celery que no llegan a Loki si Celery se queda el *root logger*, o un *histogram* con *buckets* por defecto que da 4,75 s para cualquier tarea. Ninguno da un error: simplemente faltan datos, o mienten. Por eso lo comprobé mirando Tempo, Loki y Prometheus de verdad (con `--max-tasks-per-child 1`, con el *collector* parado) y cada ajuste tiene su test: los *spans* de la última tarea se vacían con la *signal* `worker_process_shutdown`, los avisos del propio SDK no se reenvían por OTLP y los *counters* nacen a 0.
</details>
