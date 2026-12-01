# 26 · *Background tasks*: `django.tasks` y Celery + RabbitMQ

> **Objetivo:** sacar de la *request* todo lo lento o poco fiable (emails, PDFs, OCR, llamadas a APIs, importaciones). Primero con **`django.tasks`**, el *framework* de *tasks* incluido desde Django 6.0. Después con **Celery + RabbitMQ**, el estándar para cargas serias: *retries*, *idempotency*, *workflows* (*chains*, *groups*, *chords*), *queues* y prioridades, *periodic tasks* con Beat y *monitoring* con Flower. Y, por último, **RabbitMQ sin Celery**: *exchanges*, *routing*, garantías de entrega y *retries* con *dead-letter* para comunicar servicios con *events*.
>
> **Documentación oficial:** [Django Tasks](https://docs.djangoproject.com/en/6.1/topics/tasks/) · [Referencia de Tasks](https://docs.djangoproject.com/en/6.1/ref/tasks/) · [django-tasks-db](https://pypi.org/project/django-tasks-db/) · [Celery](https://docs.celeryq.dev/en/stable/) · [Celery con Django](https://docs.celeryq.dev/en/stable/django/first-steps-with-django.html) · [Canvas (workflows)](https://docs.celeryq.dev/en/stable/userguide/canvas.html) · [RabbitMQ](https://www.rabbitmq.com/docs) · [RabbitMQ: exchanges y enrutado](https://www.rabbitmq.com/tutorials/amqp-concepts) · [Confirmaciones](https://www.rabbitmq.com/docs/confirms) · [Dead letter exchanges](https://www.rabbitmq.com/docs/dlx) · [Colas quorum](https://www.rabbitmq.com/docs/quorum-queues) · [kombu](https://docs.celeryq.dev/projects/kombu/en/stable/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de Celery ni de RabbitMQ: el módulo es largo (Partes A, B y C), y todo él es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Prestas un libro. Además de guardar el préstamo, la *view* genera el PDF del recibo (3 s) y lo envía por email (2 s). Todo dentro de la *request*:

1. **El usuario espera 5 s** mirando un *spinner* por algo que no necesita ver en ese momento.
2. **Un tercero que falla tumba tu *request*.** Si el servidor de correo no responde, el usuario ve un 500. ¿Y el préstamo? Depende de dónde estuviera la *transaction*: quizá guardado sin email, quizá deshecho.
3. **No hay reintento.** Si el SMTP vuelve en 30 s, nadie lo vuelve a intentar.
4. **Hay cosas que no empiezan con una *request***: el recordatorio "tu préstamo vence mañana" se envía cada día a las 9:00, lo pida alguien o no.

La solución es separar **"pedir que algo se haga"** de **"hacerlo"**. La *view* deja un mensaje ("envía el email del préstamo 42") en una ***queue*** y responde al momento (`202 Accepted`). Otro proceso, el ***worker***, recoge los mensajes y los ejecuta: esa función es una ***background task***. Si falla, la reintenta. Y un reloj (Celery Beat) deja mensajes a las horas programadas.

### La idea en una imagen (1): la misma *request*, sin y con *background task*

![Una request de 5 s frente a una que encola y responde en 60 ms mientras un worker hace el trabajo y reintenta](img/26-antes-despues.svg)

La analogía es la de un restaurante. El camarero (la *view*) **no cocina**: apunta tu pedido en una comanda, la cuelga en la barra de la cocina y te atiende a ti y a otras mesas. Los cocineros (los *workers*) cogen comandas de la barra. **La barra es el *broker***: si un cocinero se desmaya con una comanda en la mano, la comanda no se tira hasta que el plato sale (*ack*), así que otro la recoge.

### La idea en una imagen (2): las cuatro piezas

![Producers encolan en las queues del broker; los workers consumen, confirman con ack y guardan el resultado](img/26-piezas.svg)

- **Producer**: quien encola. Una *view*, un *signal*, un *management command* o Celery Beat. Llama a `.delay()` (Celery) o `.enqueue()` (`django.tasks`) y sigue.
- **Broker**: donde esperan los mensajes. RabbitMQ (hecho para esto), Redis, o tu propia PostgreSQL con `django.tasks`. Puede tener **varias *queues*** para que lo lento (OCR) no bloquee lo urgente (emails).
- **Worker**: un proceso aparte, con **tu mismo código**, que coge mensajes, ejecuta la función y manda un ***ack*** ("hecho, bórralo"). Escalas añadiendo *workers*.
- **Result backend** (opcional): donde se guarda el estado (`PENDING`, `SUCCESS`, `FAILURE`) y lo que devolvió la *task*. En Gastos casi siempre es mejor guardar el estado en tu propio *model* (§16).

Lo que viaja por el *broker* es un **mensaje JSON**: el nombre de la función y sus argumentos. Por eso se pasan **ids, no objetos**: el *worker* lee el estado actual de la base de datos cuando le toca.

### Tres herramientas, tres trabajos (las Partes A, B y C)

| | `django.tasks` (Parte A) | Celery + RabbitMQ (Parte B) | RabbitMQ sin Celery (Parte C) |
|---|---|---|---|
| El mensaje dice | "Haz esto" | "Haz esto" | "**Ha pasado** esto" (un *event*) o "haz esto" a **otro** servicio (un *command*), con su propio contrato |
| *Broker* | Tu BD (django-tasks-db) | RabbitMQ (o Redis) | RabbitMQ |
| *Retries*, *workflows*, *periodic tasks* | No | **Sí** | Los montas tú (*dead-letter*) |
| Quién lo recibe | Un *worker* de tu app | Un *worker* de tu app | Cero, uno o varios **servicios** |
| Úsalo para | Emails sencillos, sin infraestructura extra | OCR, IA, importaciones, *cron jobs* | Avisar a otros servicios (*event-driven*) o pedirle algo a uno |

No lo confundas con `async` (módulo 24): `async` hace que **esperar** no bloquee *dentro* de la *request*; una *background task* saca el trabajo **fuera** de la *request*, a otro proceso.

En la Parte C cambia la pregunta: ya no es "quién hace esto", sino "quién quiere enterarse". El *publisher* publica en un ***exchange*** y los ***bindings*** deciden qué *queues* reciben copia:

![Un exchange topic reparte prestamo.creado a notificaciones y a analítica, y socio.alta solo a analítica](img/26-exchange.svg)

### Pruébalo: Celery de verdad, sin Docker

Un *broker* en memoria (`memory://`) y un *worker* en un hilo del mismo proceso (`start_worker`, la herramienta de *testing* de Celery). Las cuatro piezas son reales; solo cambia dónde viven.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/26-celery/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `tareas_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala Celery solo para esa ejecución. Tampoco Docker ni RabbitMQ: el *broker* y el *worker* viven dentro del script (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/26-celery && cd ~/cursos/labs/26-celery
# crea tareas_lab.py con el código de abajo
uv run --with "celery==5.6.*" python tareas_lab.py
```

```python
# tareas_lab.py — productor, broker, worker y result backend con Celery de verdad (sin Docker)
import time
from celery import Celery
from celery.contrib.testing.worker import start_worker

app = Celery("lab", broker="memory://", backend="cache+memory://")  # en real: amqp:// y redis://
T0 = time.perf_counter()
def t(): return f"{time.perf_counter() - T0:4.1f} s"

@app.task(bind=True, autoretry_for=(ConnectionError,), retry_backoff=1, retry_jitter=False)
def enviar_email(self, prestamo_id):
    print(f"{t()}  [worker] email del préstamo {prestamo_id}, intento {self.request.retries + 1}")
    if self.request.retries == 0:
        raise ConnectionError("SMTP caído")    # la 1.ª vez falla: Celery lo reintentará solo
    time.sleep(2)                              # el SMTP es lento
    return "enviado"

def vista_prestar(prestamo_id):                # el productor: encola y responde
    resultado = enviar_email.delay(prestamo_id)  # solo deja un mensaje en el broker
    print(f"{t()}  [vista]  202 Accepted · task {resultado.id[:8]}… · {resultado.status}")
    return resultado

with start_worker(app, perform_ping_check=False):  # el worker, en otro hilo
    r = vista_prestar(42)
    print(f"{t()}  [vista]  ya ha respondido; el usuario sigue navegando")
    valor = r.get(timeout=10)                    # esperar aquí es solo para la demo
    print(f"{t()}  [result backend] {valor} · {r.status}")
```

```text
 0.0 s  [vista]  202 Accepted · task 22465a5c… · PENDING
 0.0 s  [vista]  ya ha respondido; el usuario sigue navegando
 1.0 s  [worker] email del préstamo 42, intento 1
 2.0 s  [worker] email del préstamo 42, intento 2
 4.0 s  [result backend] enviado · SUCCESS
```

Lo que tienes que ver:

- **El *worker* tarda 1 s en coger el mensaje**: el *broker* `memory://` se consulta por sondeo cada segundo (`polling_interval = 1.0` de kombu); con RabbitMQ la entrega es inmediata.
- **`delay()` no ejecuta nada**: deja un mensaje y devuelve un `AsyncResult` en `PENDING`. La "*view*" responde en 0,0 s; el trabajo pasa después, en el *worker*.
- **El primer intento falla y nadie se entera**: `autoretry_for` lo reintenta 1 s después (`retry_backoff`). En el mundo real, eso es "el SMTP volvió a los 30 s y el email salió".
- **Rómpelo a propósito (1):** cambia la línea `with start_worker(...)` por `if True:`. La *task* se queda en `PENDING` para siempre y `r.get()` acaba en `TimeoutError`: **sin *worker*, encolar no hace nada**. Es el error número uno al montar Celery ("¡no se envían los emails!": el *worker* no estaba arrancado).
- **Rómpelo a propósito (2):** cambia esa misma línea por `app.conf.task_always_eager = True` y debajo `if True:`. Ahora la "*view*" tarda **2,0 s**: *eager* ejecuta la *task* dentro de la llamada. Es lo que quieres en los *tests* (`CELERY_TASK_ALWAYS_EAGER`) y lo que **nunca** quieres en producción.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `transaction.on_commit(lambda: tarea.delay(id))` | Encola solo cuando el dato ya está guardado | El *worker* corre antes del `COMMIT`: `DoesNotExist`; o la *transaction* hace *rollback* y la *task* ya está en marcha |
| Pasar **ids**, no objetos | Mensajes JSON pequeños; el *worker* lee el estado actual | Error de serialización, o la *task* trabaja con datos viejos |
| `autoretry_for` + `retry_backoff` | Reintenta errores **transitorios** con esperas crecientes | Un corte de 30 s del SMTP = email perdido |
| *Idempotency* (§12) | Ejecutarla dos veces da lo mismo | Con *retries* y `acks_late`: emails o gastos **duplicados** |
| `acks_late` | El mensaje se borra al **terminar**, no al empezar | Si el *worker* muere a mitad, la *task* se pierde |
| Varias *queues* + *routing* | Lo lento no bloquea lo urgente | 500 tickets de OCR retrasan el email de "recuperar contraseña" |
| `time_limit` | Mata una *task* colgada | Un *worker* ocupado para siempre |
| Un único Celery Beat | Lanza las *periodic tasks* a su hora | Con dos Beat, todo se ejecuta **dos veces** |
| *Result backend* | Consultar estado y valor devuelto | No puedes preguntar por `r.status` ni por el valor; los `chord` no funcionan |

### Dónde lo verás en Gastos

- **`tickets/tasks.py`** (módulo 74): `procesar_ticket`, la *task* de Celery que lee un ticket con OCR + IA. Lleva `acks_late=True`, `autoretry_for` con `retry_backoff=30`, `rate_limit="30/m"` y es idempotente. `CELERY_TASK_ROUTES` (`config/settings/base.py`) la manda a la *queue* `ocr`.
- **`importaciones/tasks.py`** (módulo 75): importa un extracto en lotes en paralelo con un `chord`: cuando terminan **todos** los lotes, se ejecuta el cierre (`finalizar_importacion`).
- **`notificaciones/tasks.py`, `usuarios/tasks.py`, `informes/tasks.py`**: emails sencillos con `django.tasks` (`@task(queue_name="emails")`), sin Celery.
- **`CELERY_BEAT_SCHEDULE`** (módulo 78): los informes mensuales, el día 1 a las 7:00. Y en **`compose.prod.yaml`** (módulo 83) verás cada pieza como un servicio: `worker` de `default`, `worker` de `ocr`, `beat` y `db_worker`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Encolas el email de confirmación dentro del <code>atomic()</code> del préstamo, sin <code>on_commit</code>. ¿Qué dos cosas pueden salir mal?</summary>

El *worker* puede ser más rápido que el `COMMIT` y no encontrar el préstamo (`DoesNotExist`). O la *transaction* hace *rollback* y el socio recibe la confirmación de un préstamo que no existe. Con `transaction.on_commit`, el mensaje sale solo si los datos se guardaron.
</details>

<details>
<summary>2. Con <code>acks_late=True</code>, el <i>worker</i> muere justo después de enviar el email y antes del <i>ack</i>. ¿Qué pasa?</summary>

El *broker* entrega el mensaje a otro *worker* y **el email se envía dos veces**. Es la garantía *at-least-once*: nunca se pierde, pero puede repetirse. Por eso las *tasks* deben ser *idempotent* (comprobar "¿ya lo envié?" antes de actuar).
</details>

<details>
<summary>3. Solo tienes que enviar un email de bienvenida al registrarse. ¿Celery o <code>django.tasks</code>?</summary>

`django.tasks` con django-tasks-db: no añade RabbitMQ ni Redis, la *queue* es tu PostgreSQL. Celery compensa cuando necesitas *retries* con *backoff*, *workflows*, *periodic tasks* o mucho volumen.
</details>

<details>
<summary>4. ¿Qué diferencia hay entre encolar <code>enviar_email(42)</code> y publicar <code>prestamo.creado</code>?</summary>

La primera es una **orden** a tu propio *worker*: sabes qué función se ejecutará. La segunda es un ***event***: dices qué ha pasado y no sabes (ni te importa) quién lo escucha; cada servicio interesado pone su *queue* con su *binding*. Lo primero es Celery; lo segundo, RabbitMQ directamente (Parte C).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: las piezas (§1); la Parte A, `django.tasks`, con su configuración, cómo encolar, los resultados y las reglas de diseño (§2-8); la Parte B, Celery + RabbitMQ: arquitectura e instalación (§9-10), *retries* (§11), *idempotency* (§12), *workflows* (§13), *queues* y *routing* (§14), Beat (§15), estado para el *frontend*, operación y *tests* (§16-18); y la Parte C, RabbitMQ para *events* entre servicios: *exchanges*, garantías y *dead-letter* (§19-22). La tabla del §23 resume cuándo usar cada cosa.

---

## 1. Por qué *background tasks*

Una *request* HTTP debe responder en **milisegundos**. Todo lo que:

- tarda (generar un PDF, procesar un ticket con OCR + IA, importar un extracto de 5.000 líneas),
- depende de terceros que pueden fallar (SMTP, una API de IA, un banco),
- o debe ejecutarse más tarde o periódicamente (recordatorios, informes mensuales),

se convierte en una ***task***: la *view* la **encola** (*enqueue*) y responde enseguida (`202 Accepted`); un ***worker*** (otro proceso) la ejecuta.

```
Vista ──enqueue──▶ [ cola / broker ] ──▶ worker ──▶ resultado (BD, S3, email, WebSocket)
   └─▶ 202 Accepted {"tarea_id": ...}
```

Piezas que siempre aparecen:

| Pieza | Qué es | Ejemplos |
|---|---|---|
| ***Producer*** | Quien encola | La *view*, un *signal*, un *management command* |
| ***Broker*** | Donde esperan las *tasks* (en *queues*) | La base de datos, RabbitMQ, Redis |
| ***Worker*** | Proceso que las ejecuta | `db_worker`, `celery worker` |
| ***Result backend*** | Donde se guarda el estado/resultado | BD, Redis |

---

## Parte A · `django.tasks` (Django 6.0+)

### 2. Qué es y qué no es

Django 6.0 incluye una **API estándar para definir y encolar *tasks***: el *decorator* `@task`, `.enqueue()`, el *setting* `TASKS` y los resultados (`TaskResult`). Es a las *tasks* lo que `CACHES` es a la *cache*: una *interface* común con *backends* intercambiables.

⚠️ **Django no incluye un *worker* de producción.** Los *backends* incluidos son:

| Backend | Qué hace | Para qué |
|---|---|---|
| `ImmediateBackend` (por defecto) | Ejecuta la *task* **en el momento**, dentro de la *request* | Desarrollo y *tests* |
| `DummyBackend` | La guarda en memoria y **no la ejecuta** | *Tests* que comprueban que se encola |

Para ejecutarlas de verdad en segundo plano necesitas un *backend* externo. El de referencia es **django-tasks-db** (de los autores de la funcionalidad): guarda las *tasks* en tu base de datos y trae el *command* `db_worker`.

### 3. Configuración

```bash
uv add django-tasks-db
```

```python
# base.py
INSTALLED_APPS = [..., "django_tasks_db"]

TASKS = {
    "default": {
        "BACKEND": "django_tasks_db.DatabaseBackend",
        "QUEUES": ["default", "emails"],        # colas permitidas (encolar en otra da error)
    },
}

# test.py
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend", "QUEUES": ["default", "emails"]}}
```

```bash
uv run python manage.py migrate                          # crea la tabla de tareas
uv run python manage.py db_worker                        # procesa la cola "default"
uv run python manage.py db_worker --queue-name "*"       # todas las colas
uv run python manage.py db_worker --queue-name emails --interval 5
uv run python manage.py prune_db_task_results --min-age-days 14   # limpia resultados viejos (programarlo)
```

> 🔎 **Comprobado:** las *queues* se validan **al definir la *task***, contra el *backend* configurado. Si en `test.py` pones `ImmediateBackend` sin `QUEUES`, toda *task* con `queue_name="emails"` hace fallar el *import* del módulo con `InvalidTask: Queue 'emails' is not valid for backend`, y con ello todos los *tests* que tocan ese código. Declara las mismas *queues* en todos los entornos.

### 4. Definir y encolar

```python
# prestamos/tasks.py
from django.tasks import task

from .emails import enviar_confirmacion           # compone y envía el email (módulo 22)
from .models import Prestamo


@task(queue_name="emails", priority=10)          # priority: de -100 a 100 (más alto, antes)
def enviar_confirmacion_prestamo(prestamo_id: int) -> None:
    prestamo = Prestamo.objects.select_related("socio", "ejemplar__libro").get(pk=prestamo_id)
    enviar_confirmacion(prestamo)
```

```python
# prestamos/services.py
from django.db import transaction
from .tasks import enviar_confirmacion_prestamo

def prestar(ejemplar_id, socio):
    with transaction.atomic():
        ...
        prestamo = Prestamo.objects.create(...)
    # Fuera del with ya hay COMMIT… salvo que quien llama a prestar() tenga su propio atomic()
    # (otro service, un test, ATOMIC_REQUESTS). on_commit vale para los dos casos: sin transaction
    # abierta se ejecuta al momento; con ella, espera al COMMIT de la de fuera.
    transaction.on_commit(lambda: enviar_confirmacion_prestamo.enqueue(prestamo.pk))
    return prestamo
```

Las *tasks* importan de `emails.py`, no de `services.py`, porque `services.py` ya importa `tasks.py` para encolar: si `tasks.py` importara `services.py`, el primer `import prestamos.services` fallaría con un *circular import* (`ImportError: … partially initialized module`). Regla: **la *task* depende de piezas más bajas (*models*, `emails.py`), nunca del *service* que la encola.**

Opciones al encolar con `.using()` (devuelve una copia de la *task* con otros parámetros):

```python
from datetime import timedelta
from django.utils import timezone

enviar_recordatorio.using(run_after=timezone.now() + timedelta(days=13)).enqueue(prestamo.pk)
enviar_recordatorio.using(priority=50, queue_name="default").enqueue(prestamo.pk)
await enviar_recordatorio.aenqueue(prestamo.pk)        # versión asíncrona
```

Si la *task* necesita su propio id o el número de intento. `attempt` existe en la *interface* para los *backends* que reintentan; con django-tasks-db una *task* que lanza una excepción queda en `FAILED` y **no se reintenta sola** (§5, §8): si la quieres repetir, la vuelves a encolar tú.

```python
@task(takes_context=True)
def importar(context, archivo_id: int):
    logger.info("Tarea %s, intento %s", context.task_result.id, context.attempt)
```

### 5. Resultados

```python
resultado = enviar_confirmacion_prestamo.enqueue(prestamo.pk)
resultado.id            # guárdalo si quieres consultar el estado luego
resultado.status        # READY → RUNNING → SUCCESSFUL | FAILED  (TaskResultStatus)

# más tarde, en otra petición
r = enviar_confirmacion_prestamo.get_result(tarea_id)
r.refresh()             # o await r.arefresh()
r.status, r.return_value, r.errors, r.attempts, r.enqueued_at, r.finished_at
```

> 🔎 **Comprobado en Django 6.1:** con `django-tasks-db` y `db_worker --batch`, una *task* que lanza `ValueError` queda en `FAILED` con `errors[0].exception_class_path == "builtins.ValueError"` y el *traceback* guardado; una *task* con `run_after` en el futuro se queda en `READY` hasta su hora. Con el `ImmediateBackend`, `enqueue()` devuelve ya `SUCCESSFUL`.

### 6. Reglas de diseño (valen igual para Celery)

1. **Argumentos serializables a JSON**: pasa **ids**, nunca instancias de *model*. El objeto podría cambiar entre que encolas y se ejecuta; la *task* debe leer el estado actual. (Las listas que devuelvas también pasan por JSON: una tupla vuelve como lista.)
2. **Encola con `transaction.on_commit`**: si encolas dentro de la *transaction*, el *worker* puede ejecutarse antes del `COMMIT` y no encontrar la fila (`DoesNotExist`), o la *transaction* hace *rollback* y la *task* ya está en marcha.
3. ***Tasks* idempotentes** (*idempotent*): ejecutarla dos veces debe dar el mismo resultado (sección 12).
4. ***Tasks* pequeñas y con un solo propósito.**

### 7. *Signals* de *tasks*

```python
from django.tasks.signals import task_enqueued, task_started, task_finished

@receiver(task_finished, dispatch_uid="log_tareas_fallidas")
def registrar_fallo(sender, task_result, **kwargs):
    if task_result.status == TaskResultStatus.FAILED:
        logger.error("Tarea %s falló", task_result.task.name)
```

### 8. Cuándo `django.tasks` se queda corto

`django.tasks` es perfecto para **emails, avisos, pequeños procesos** en proyectos que no quieren otra pieza de infraestructura (la *queue* es tu PostgreSQL). Pero hoy **no** ofrece:

- *retries* automáticos con *backoff*;
- *workflows* (encadenar *tasks*, ejecutar en paralelo y combinar resultados);
- *periodic tasks* (tipo cron);
- *time limits*, *rate limiting*, *routing* avanzado;
- *monitoring* tipo Flower;
- *throughput* alto (sondear una tabla de BD escala peor que un *broker*).

Para eso, Celery.

> 📝 Como `django.tasks` es una ***interface***, es previsible que aparezcan *backends* sobre RQ, Celery, etc. Tu código (`@task`, `.enqueue`) no cambiaría. En el proyecto final usaremos `django.tasks` para los emails sencillos y Celery para el *pipeline* de OCR + IA.

---

## Parte B · Celery + RabbitMQ

### 9. Arquitectura

```
Django ──publica──▶ RabbitMQ (broker)  ──▶ worker(s) Celery  ──▶ Redis (resultados)
                        ▲                         │
                    Celery Beat              Flower (monitor)
                  (tareas periódicas)
```

- **RabbitMQ** como *broker*: diseñado para mensajería (*messaging*); confirmaciones (*acks*), *queues* duraderas (*durable*), prioridades, *routing*. Redis también puede ser *broker* (más simple, menos garantías).
- **Redis** como *result backend* (solo si necesitas consultar resultados).

### 10. Instalación y configuración

```bash
uv add "celery>=5.6" flower
docker compose up -d rabbitmq redis       # RabbitMQ UI en http://localhost:15672 (guest/guest)
```

> 🔎 **Comprobado (octubre de 2026): no uses `"celery[redis]"`.** Ese extra exige `redis<6.5`, y tú ya tienes redis-py 8 (caché, módulo 23). En vez de fallar, uv **retrocede sin avisar a Celery 5.3.1** (de 2023), la última versión cuyo extra no tenía ese límite. Celery usa Redis como *result backend* con el `redis` que ya tienes instalado: el extra no hace falta. Igual que con django-celery-beat (§15): después de `uv add`, mira qué versión se ha instalado (`uv pip list | grep celery`).

> 🔎 **Comprobado (octubre de 2026): RabbitMQ 4.3 o posterior no funciona con Celery 5.6.** Esas versiones rechazan por defecto dos funciones obsoletas que kombu 5.6 (la librería de *messaging* de Celery) todavía usa: las *queues* no duraderas y no exclusivas (`transient_nonexcl_queues`, la *queue* `celery@….celery.pidbox` del control remoto) y el QoS global (`global_qos`). El *worker* se conecta y cae una y otra vez con `INTERNAL_ERROR - Feature transient_nonexcl_queues is deprecated`. Con la etiqueta `rabbitmq:4-…` te bajarías la 4.4 y te pasaría. Por eso el curso fija **`rabbitmq:4.2-…`**, que solo avisa en el *log* (`Deprecated features … can still be used for now`). La corrección está en kombu 5.7 (aún en *release candidate*): cuando salga, sube kombu, comprueba que el *worker* arranca y entonces sube RabbitMQ. Es la misma lección del S3 del módulo 00: **fija versiones** y actualiza la infraestructura a propósito, no por accidente.

```python
# config/celery.py
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")   # lee los ajustes CELERY_*
app.autodiscover_tasks()                                            # busca tasks.py en cada app
```

```python
# config/__init__.py
from .celery import app as celery_app

__all__ = ("celery_app",)
```

```python
# base.py
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="amqp://guest:guest@localhost:5672//")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]

CELERY_TASK_ACKS_LATE = True             # confirma al TERMINAR: si el worker muere, la tarea se reentrega
CELERY_TASK_REJECT_ON_WORKER_LOST = True # si el proceso muere de golpe, el mensaje vuelve a la queue
CELERY_WORKER_PREFETCH_MULTIPLIER = 1    # cada worker reserva de una en una (abajo, por qué)
CELERY_TASK_TIME_LIMIT = 300             # mata la tarea a los 5 min
CELERY_TASK_SOFT_TIME_LIMIT = 270        # SoftTimeLimitExceeded a los 4:30 para limpiar
CELERY_RESULT_EXPIRES = 60 * 60 * 24
CELERY_TASK_TRACK_STARTED = True         # estado STARTED visible
CELERY_WORKER_SEND_TASK_EVENTS = True    # sin eventos, Flower ve los workers pero NO las tareas
CELERY_TASK_SEND_SENT_EVENT = True

# test.py
CELERY_TASK_ALWAYS_EAGER = True          # ejecuta en el momento (solo tests)
CELERY_TASK_EAGER_PROPAGATES = True
```

- **`PREFETCH_MULTIPLIER`**: por defecto cada proceso reserva 4 mensajes. Con *tasks* de 2 minutos, un *worker* tiene 3 esperando en su bolsillo mientras otro está libre. Con 1, coge la siguiente solo cuando termina la que tiene.
- **`REJECT_ON_WORKER_LOST`**: si el proceso muere de golpe (sin memoria, `kill -9`), el mensaje vuelve a la *queue* en vez de darse por fallido.
- ⚠️ Con `acks_late` y `REJECT_ON_WORKER_LOST`, una *task* que **mata** al *worker* (porque se come la memoria) se reentrega una y otra vez. Por eso los `TIME_LIMIT` y vigilar la *queue* (§17).

Para arrancarlo, desde `backend/`:

```bash
uv run celery -A config worker -l info                       # worker
uv run celery -A config worker -l info -Q ocr -c 2 -n ocr@%h # worker dedicado a la cola "ocr", 2 procesos
uv run celery -A config beat -l info                          # planificador de tareas periódicas
uv run celery -A config flower                               # monitor en http://localhost:5555
```

> La interfaz web de Flower funciona sin más; su **API** (`/api/tasks`) responde 401 salvo que la arranques con `FLOWER_UNAUTHENTICATED_API=1` (solo en local) o configures *authentication* (`--basic-auth=usuario:clave`).

#### Redis como *broker* (sin RabbitMQ)

Si ya tienes Redis (*cache*, Channels) y no quieres otro servicio, Redis puede hacer de *broker*. Solo cambia la URL (no hay que instalar nada: el paquete `redis` ya lo tienes):

```python
# base.py
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/3")   # otra BD que la caché
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/4")
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "visibility_timeout": 60 * 60 * 2,   # ⚠️ más que la tarea más larga Y que el countdown/eta más largo
}
```

```text
$ celery -A config worker -l info
- ** ---------- .> transport:   redis://localhost:6379/3
[… INFO/MainProcess] Connected to redis://localhost:6379/3
```

Comprobado con Celery 5.6: `delay()` y `apply_async(countdown=2)` funcionan igual que con RabbitMQ; el código de las *tasks* **no cambia**. Las diferencias están en las garantías:

| | RabbitMQ | Redis |
|---|---|---|
| Confirmación (`acks_late`) | Nativa: si el *worker* muere, el mensaje vuelve a la *queue* al cerrarse su conexión | **Simulada** con `visibility_timeout`: un mensaje no confirmado en ese tiempo se **reentrega**, aunque el *worker* siga trabajando en él |
| *Tasks* con `eta`/`countdown` largos | Sin problema | Si superan el `visibility_timeout`, **se ejecutan varias veces** (cada vez que vence) |
| Persistencia | *Queues* duraderas en disco | Depende de que Redis tenga AOF/RDB activado; con `maxmemory-policy allkeys-lru` puede **expulsar mensajes** |
| Prioridades, *routing* avanzado | Sí | Limitado |
| Operar | Un servicio más | El que ya tienes |

Regla práctica: para un proyecto pequeño, Redis como *broker* es razonable **si** pones un `visibility_timeout` mayor que tu *task* más larga, das a Redis su propia instancia o al menos `noeviction` (nunca la misma con LRU, *Least Recently Used*, que la *cache*) y tus *tasks* son *idempotent* (sección 12). Con *tasks* largas, *retries* con espera o mucho volumen, RabbitMQ. Por eso el proyecto final usa RabbitMQ para las *tasks* y Redis solo para resultados, *cache* y Channels.

### 11. Una *task*

```python
# prestamos/tasks.py
import logging
from smtplib import SMTPException

from celery import shared_task

from .emails import enviar_recordatorio as componer_y_enviar_recordatorio   # módulo 22
from .models import Prestamo

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,                                   # self = la tarea (reintentos, id, intentos)
    autoretry_for=(SMTPException, ConnectionError),
    retry_backoff=5,                             # espera MÁXIMA 5, 10, 20, 40… s (con jitter: al azar hasta ahí)
    retry_backoff_max=600,
    max_retries=8,
)
def enviar_recordatorio(self, prestamo_id: int) -> str:
    prestamo = (Prestamo.objects.select_related("socio", "ejemplar__libro")
                .filter(pk=prestamo_id, estado=Prestamo.Estado.ACTIVO).first())
    if prestamo is None:                         # ya devuelto o borrado: nada que hacer
        logger.info("Préstamo %s ya no está activo", prestamo_id)
        return "no activo"
    componer_y_enviar_recordatorio(prestamo.socio, [prestamo])   # el email del módulo 22
    return "enviado"                             # el resultado se ve en Flower y en los tests (§18)
```

```python
enviar_recordatorio.delay(prestamo.pk)                         # atajo de apply_async
enviar_recordatorio.apply_async(args=[prestamo.pk], countdown=60)          # dentro de 60 s
enviar_recordatorio.apply_async(args=[prestamo.pk], eta=prestamo.fecha_limite - timedelta(days=1))
enviar_recordatorio.apply_async(args=[prestamo.pk], queue="emails", priority=5)
transaction.on_commit(lambda: enviar_recordatorio.delay(prestamo.pk))   # ✅ siempre así desde servicios
```

> 🔎 **Comprobado:** con `retry_backoff=True` y `max_retries=5`, el *jitter* (activo por defecto) elige una espera al azar entre 0 y 1, 2, 4, 8, 16 s: en la práctica salieron `Retry in 0s` tres veces seguidas y la *task* se rindió **en 8 segundos**. Si el SMTP está caído un minuto, el email se pierde. Calcula cuánto tiempo deben cubrir tus *retries*: con `retry_backoff=5` y 8 *retries*, hasta unos 20 minutos.

`@shared_task` (en vez de `@app.task`) hace que la app no dependa de la instancia de Celery: es lo correcto en apps de Django.

#### *Retries* manuales

```python
@shared_task(bind=True, max_retries=3)
def consultar_isbn(self, libro_id):
    try:
        datos = cliente_openlibrary.buscar(...)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:                       # nos limitan: espera lo que digan
            raise self.retry(exc=exc, countdown=int(exc.response.headers.get("Retry-After", 30)))
        if exc.response.status_code >= 500:
            raise self.retry(exc=exc, countdown=2 ** self.request.retries * 10)
        raise                                                     # 4xx: reintentar no lo arregla
```

Reintenta solo **errores transitorios** (red, 5xx, 429, *locks*). Un error de datos fallará igual 5 veces.

### 12. *Idempotency*

Con `acks_late` y *retries*, **una *task* puede ejecutarse más de una vez** (el *worker* muere tras enviar el email pero antes de confirmar). Diseña para que no importe:

```python
@shared_task(bind=True, autoretry_for=(OpenAIError,), retry_backoff=True, max_retries=4)
def procesar_ticket(self, ticket_id: int) -> str:
    # 1. Marca y comprueba estado de forma atómica: solo una ejecución "gana"
    actualizados = Ticket.objects.filter(
        pk=ticket_id, estado__in=[Ticket.Estado.PENDIENTE, Ticket.Estado.ERROR]
    ).update(estado=Ticket.Estado.PROCESANDO, intentos=F("intentos") + 1)
    if not actualizados:
        return "ya procesado o en proceso"

    ticket = Ticket.objects.get(pk=ticket_id)
    try:
        datos = extraer_con_ia(ticket.texto)
    except Exception:
        # Vuelve a ERROR para que un reintento (automático o manual) pueda "ganar" otra vez
        Ticket.objects.filter(pk=ticket_id).update(estado=Ticket.Estado.ERROR)
        raise

    with transaction.atomic():
        # 2. update_or_create con clave natural: repetirlo no duplica
        Gasto.objects.update_or_create(ticket=ticket, defaults=datos)
        ticket.estado = Ticket.Estado.PROCESADO
        ticket.save(update_fields=["estado"])
    return "procesado"
```

- `filter(...).update(...)` es **un solo** `UPDATE … WHERE estado IN ('pendiente', 'error')`. La base de datos garantiza que solo una ejecución cambia la fila: `actualizados` vale 1 para la que gana y 0 para las demás.
- Si la IA falla, el ticket vuelve a `ERROR`. Sin ese `except`, se quedaría en `PROCESANDO` y el *retry* automático, al no ganar el `update()`, se rendiría con "ya procesado": el ticket, colgado para siempre.
- Si el *worker* muere a mitad, el ticket se queda en `PROCESANDO` y la reentrega de `acks_late` tampoco gana. Hace falta una *periodic task* que rescate los que llevan demasiado tiempo así: en Gastos, `rescatar_atascados` (módulo 74 §7.1).

Técnicas: comprobar estado antes de actuar, `update_or_create`/`get_or_create`, *constraints* `unique` que impiden duplicados, *idempotency keys* en APIs externas (Stripe, bancos), registrar "email X enviado para préstamo Y".

### 13. *Workflows*: *chain*, *group*, *chord*

```python
from celery import chain, chord, group

# chain: secuencial; el resultado de cada una es el primer argumento de la siguiente
chain(
    descargar_extracto.s(importacion_id),        # .s() = "signature": tarea + argumentos, sin ejecutar
    parsear_extracto.s(),
    categorizar_movimientos.s(),
).apply_async()

# group: en paralelo
group(procesar_ticket.s(tid) for tid in ids).apply_async()

# chord: group en paralelo + una tarea final con la lista de resultados
chord(
    (categorizar_lote.s(lote) for lote in lotes),
    resumen_importacion.s(importacion_id),        # recibe [resultado1, resultado2, ...] como primer argumento
).apply_async()
```

- `.si()` (*immutable signature*) ignora el resultado anterior: `chain(a.s(1), b.si(2))`.
- Errores: `link_error=` para ejecutar una *task* si falla.
- Los **chords requieren *result backend*** (para reunir resultados).

Si un paso falla, en un `chain` los siguientes no se ejecutan, y en un `chord` la *task* final no se llama.

En Gastos, la importación de extractos usa un `chord` (módulo 75). El ticket, en cambio, es **una sola** *task*: sus pasos comparten estado y el *retry* debe continuar donde se quedó (módulo 74).

### 14. *Queues*, *routing* y prioridades

Separa trabajo por naturaleza para que lo lento no bloquee lo urgente:

```python
CELERY_TASK_ROUTES = {
    "tickets.tasks.ocr_*": {"queue": "ocr"},              # CPU/IA, lento
    "*.tasks.enviar_*": {"queue": "emails"},              # rápido, muchos
    "informes.tasks.*": {"queue": "informes"},
}
CELERY_TASK_DEFAULT_QUEUE = "default"
```

Y lanza *workers* distintos (`-Q ocr -c 2`, `-Q emails,default -c 8`). Así 500 tickets en la *queue* no retrasan el email de "recuperar contraseña".

- El patrón se compara con el **nombre** de la *task*: ruta del módulo más función (`prestamos.tasks.enviar_recordatorio`). Solo afecta a *tasks* de Celery.
- ⚠️ Un *worker* sin `-Q` solo consume `default`. Si enrutas a `emails` y ningún *worker* arranca con `-Q emails`, las *tasks* se acumulan sin error (se ve en RabbitMQ Management, §17).
- La `emails` de la Parte A es otra cosa con el mismo nombre. Se llaman igual, no se mezclan:

| *Task* | Dónde espera | Quién la recoge |
|---|---|---|
| `@task(queue_name="emails")` (`django.tasks`) | Una tabla de PostgreSQL | `manage.py db_worker --queue-name emails` |
| `@shared_task` enrutada a `emails` (Celery) | Una *queue* de RabbitMQ | `celery -A config worker -Q emails` |

### 15. *Periodic tasks* con Celery Beat

```python
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "recordatorios-diarios": {
        "task": "prestamos.tasks.enviar_recordatorios_vencimiento",
        "schedule": crontab(hour=9, minute=0),
    },
    "calcular-multas": {
        "task": "prestamos.tasks.calcular_multas",
        "schedule": crontab(hour=1, minute=30),
    },
    "precalentar-dashboard": {
        "task": "informes.tasks.recalcular_estadisticas",
        "schedule": 60 * 10,                     # cada 10 minutos
    },
}
```

Con **django-celery-beat** (`INSTALLED_APPS += ["django_celery_beat"]`) las programaciones se guardan en la BD y se editan desde el admin:

```bash
uv run celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
```

> ⚠️ **Un único proceso Beat.** Dos Beat duplican todas las *periodic tasks*.

> 🔎 **Comprobado** (octubre de 2026): django-celery-beat 2.9.0 declara `Django<6.1`. Con Django 6.1, uv (y pip) **retroceden sin avisar** hasta la 2.1.0 de 2020, que no funciona con Django 6.1. Hay que pedir `"django-celery-beat>=2.9"` y decirle a uv que ignore ese límite con `[tool.uv] override-dependencies = ["django>=6.1,<6.2"]` (lo hacemos en el módulo 71). Moraleja: después de añadir una dependencia, mira **qué versión** se ha instalado.

Las *periodic tasks* que recorren muchos registros deben **repartir**: una *task* "coordinadora" que encola una *task* por elemento (o por lote), no un bucle de 3 horas en una sola *task*.

### 16. Estado y resultados para el *frontend*

```python
# vista: lanza y devuelve el id
def importar_extracto(request):
    importacion = Importacion.objects.create(usuario=request.user, archivo=request.FILES["archivo"])
    transaction.on_commit(lambda: procesar_importacion.delay(importacion.pk))
    return JsonResponse({"importacion_id": importacion.pk}, status=202)
```

Mejor que exponer el estado interno de Celery (`AsyncResult(id).state`), **guarda el estado en tu *model*** (`Importacion.estado`, `progreso`, `errores`): sobrevive a la caducidad de resultados, tiene *permissions* y lo puedes listar. Y avisa del final por WebSocket (módulo 25).

```python
@shared_task(bind=True)
def procesar_importacion(self, importacion_id):
    imp = Importacion.objects.get(pk=importacion_id)
    filas = leer_filas(imp.archivo)
    for i, lote in enumerate(lotes(filas, 200), 1):
        guardar_lote(imp, lote)
        Importacion.objects.filter(pk=imp.pk).update(progreso=int(i * 200 / len(filas) * 100))
    ...
    notificar_usuario(imp.usuario_id, {"evento": "importacion_terminada", "id": imp.pk})
```

### 17. *Monitoring* y operación

- **Flower**: *tasks* en curso, fallidas, tiempos, *retries*; puede revocar *tasks*.
- **RabbitMQ Management** (puerto 15672): longitud de las *queues*, mensajes sin confirmar (*unacked*).
- `celery -A config inspect active` / `inspect scheduled` / `purge` (vacía *queues*, ⚠️).
- Alertas: *queue* creciendo sin parar = *workers* insuficientes o atascados.
- *Deployment*: el *worker* y Beat son **servicios separados** en Docker (módulo 64), con el mismo código que la web. Reinícialos en cada *deployment*.

### 18. Tests

```python
# Opción 1: comprobar que se encola (sin ejecutar). Es una task de django.tasks (§4): se encola con enqueue.
# Se sustituye la task entera: parchear .enqueue falla (las tasks son dataclasses congeladas, módulo 31 §11)
def test_prestar_encola_email(db, mocker, django_capture_on_commit_callbacks, ejemplar, socio):
    tarea = mocker.patch("prestamos.services.enviar_confirmacion_prestamo")
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = prestar(ejemplar.pk, socio)
    tarea.enqueue.assert_called_once_with(prestamo.pk)

# Opción 2: ejecutar la lógica directamente (la tarea es una función)
def test_procesar_ticket_idempotente(db, ticket, mock_ia):
    procesar_ticket(ticket.pk)
    procesar_ticket(ticket.pk)
    assert Gasto.objects.filter(ticket=ticket).count() == 1
```

`django_capture_on_commit_callbacks` (pytest-django) o `TestCase.captureOnCommitCallbacks` ejecutan los `on_commit`, que en *tests* con *transaction* nunca se disparan solos.

**Probar *retries* en modo *eager*.** Con `CELERY_TASK_EAGER_PROPAGATES = True`, el primer `self.retry()` sale del *test* como excepción `Retry`. Desactívalo solo en esos *tests* (Celery lee los `CELERY_*` de Django cada vez, así que basta el *fixture* `settings`) y `apply()` encadenará los *retries* al momento, sin esperar el *backoff*:

```python
@pytest.fixture
def celery_sin_propagar(settings):
    settings.CELERY_TASK_EAGER_PROPAGATES = False


def test_reintenta(celery_sin_propagar, mocker, prestamo):
    enviar = mocker.patch("prestamos.tasks.componer_y_enviar_recordatorio",
                          side_effect=[ConnectionRefusedError, None])
    assert enviar_recordatorio.apply(args=[prestamo.pk]).get() == "enviado"
    assert enviar.call_count == 2
```

`socio` está en el `conftest.py` raíz; `ejemplar`, `prestamo`, `ticket` y `mock_ia` son *fixtures* del propio archivo de *tests* (la solución del ejercicio los crea con `libro`, `socio` y `nuevo_prestamo`).

---

## Parte C · RabbitMQ más allá de Celery: *events* entre servicios

Celery usa RabbitMQ para una cosa muy concreta: **"ejecuta esta función más tarde"**, dentro de tu propia aplicación. Quien encola sabe exactamente qué *task* se va a ejecutar y con qué argumentos. En cuanto hay **varios servicios** (el de préstamos, el de notificaciones, un servicio de analítica de otro equipo), entre ellos **no se comparten *tasks* de Celery**: una *task* es el nombre de una función de **tu** código, con sus argumentos en el formato de Celery, y el otro servicio puede no tener ese código (ni ser Python). Lo que viaja entre servicios es un **mensaje con contrato propio**: un formato acordado por los dos lados, que cada uno procesa como quiere. Ese mensaje puede ser de dos clases:

- Un ***event***: *"se ha creado el préstamo 42"*. Quien lo publica **no sabe ni le importa** quién lo escucha: cero, uno o varios servicios.
- Un ***command***: *"envía el aviso del préstamo 42"*. Va dirigido a **un** servicio concreto, el que sabe hacerlo, y quien lo manda espera que se haga.

Esta Parte trabaja con *events*, lo más habitual entre servicios; un *command* viaja igual (un *exchange*, una *queue*, un *consumer*), con un solo destinatario. Para los dos se usa RabbitMQ directamente, con [kombu](https://docs.celeryq.dev/projects/kombu/) (la librería de *messaging* sobre la que está construido Celery: ya la tienes instalada).

| | *Task* de Celery | *Domain event* | *Command* entre servicios |
|---|---|---|---|
| Qué dice | "Haz esto" (`enviar_email(42)`) | "Ha pasado esto" (`prestamo.creado`) | "Haz esto" a otro servicio (`enviar_aviso`, préstamo 42) |
| Quién lo recibe | Un *worker* de **tu** app, con **tu** código | Cero, uno o varios servicios, que pueden no existir aún | Un servicio concreto, el que sabe hacerlo |
| *Coupling* | *Producer* y *task* comparten código | Solo comparten el formato del mensaje | Solo comparten el formato del mensaje |
| Herramienta | Celery | kombu / pika, o Celery en cada servicio para su trabajo interno | kombu / pika |

### 19. Cómo funciona RabbitMQ

```text
productor ──▶ EXCHANGE ──(binding: routing key)──▶ COLA ──▶ consumidor (ack)
```

Un *producer* **nunca publica en una *queue***: publica en un *exchange* con una *routing key*, y el *exchange* decide a qué *queues* copiarlo según sus *bindings*:

| Tipo de *exchange* | Enruta | Ejemplo |
|---|---|---|
| `direct` | A las *queues* cuyo *binding* es **igual** a la *routing key* | Celery: una *queue* por nombre (`ocr`, `default`) |
| `topic` | Por patrón: `*` = una palabra, `#` = cero o más | `prestamo.*` recibe `prestamo.creado` y `prestamo.devuelto`; `#` recibe todo |
| `fanout` | A **todas** sus *queues*, ignorando la clave | Difundir "*cache* invalidada" a todas las réplicas |
| `headers` | Por las *headers* del mensaje | Poco usado |
| *Default exchange* (`""`) | A la *queue* que se llama **igual** que la *routing key* | Mandar algo a una *queue* concreta sin *bindings* |

Y las garantías, que hay que **pedir** una por una:

- ***Durability***: *exchanges* y *queues* `durable=True` sobreviven a un reinicio de RabbitMQ; los mensajes, solo si además se publican **persistentes** (*persistent*, `delivery_mode=2`).
- ***Publisher confirms***: sin ellas, `publish()` vuelve sin saber si el mensaje llegó.
- ***Consumer acks***: el mensaje solo se borra cuando el *consumer* lo confirma. Si muere antes, RabbitMQ lo **reentrega** a otro.
- ***Prefetch***: cuántos mensajes sin confirmar puede tener a la vez un *consumer*.
- ***At-least-once delivery*** (al menos una vez): con todo lo anterior, un mensaje puede llegar **dos veces** (el *consumer* lo procesó y murió antes del *ack*), nunca cero. Por eso el *consumer* debe ser ***idempotent*** (§12).

### 20. *Retries* con espera: *dead-letter exchanges*

![El circuito de los reintentos: rechazo, dead-letter exchange, cola de espera con TTL y vuelta a la cola de trabajo](img/26-reintentos.svg)

Un ***dead-letter exchange*** (DLX) es el *exchange* al que una *queue* manda los mensajes que **rechazas** o que **caducan**. Con él se monta el circuito del dibujo, que es lo que construye el código del §21:

Si el *consumer* falla (el servidor de correo no responde), `reject(requeue=True)` lo devolvería a la *queue* **al instante**, y el *consumer* lo volvería a coger en un bucle a toda velocidad. Lo correcto es que **espere**: el mensaje rechazado va al *dead-letter exchange* de su *queue*, de ahí a una *queue* de espera **sin *consumers*** con un TTL de 2 s, y al caducar vuelve a la *queue* de trabajo. RabbitMQ lleva la cuenta en la *header* `x-death`; al tercer intento, el *consumer* lo **aparca** (*parking queue*) en otra *queue* para revisarlo a mano, en vez de reintentarlo para siempre.

> 🔎 **Al volver de la espera, el mensaje no debe pasar otra vez por el *exchange* `topic`.** Lo intuitivo es que la *queue* de espera lo devuelva a `biblioteca.eventos` con su clave original (`prestamo.creado`). Pero ese *exchange* también lo copia a `analitica.eventos` (`#`): probado, **un solo *event* llegó tres veces** a analítica tras dos *retries* de notificaciones. Por eso la *queue* de espera lo devuelve por el *default exchange* (`""`), con la clave igual al nombre de **su** *queue*: vuelve solo a quien falló.

### 21. La topología, el *publisher* y el *consumer*

Los números de los comentarios son los pasos del dibujo del §20.

```python
# mensajeria/topologia.py
"""Exchanges y colas de los eventos de la biblioteca (módulo 26, Parte C).

Todo es durable (sobrevive a un reinicio de RabbitMQ) y los mensajes se publican persistentes.
"""

from kombu import Exchange, Queue, binding

EVENTOS = Exchange("biblioteca.eventos", type="topic", durable=True)
REINTENTOS = Exchange("biblioteca.reintentos", type="direct", durable=True)
APARCADOS = Exchange("biblioteca.aparcados", type="fanout", durable=True)

ESPERA_REINTENTO_MS = 2_000
MAX_INTENTOS = 3


def con_reintentos(nombre: str, *claves: str) -> tuple[Queue, Queue]:
    """Una cola de trabajo y su cola de espera: lo rechazado espera ahí y vuelve a la cola."""
    principal = Queue(
        nombre,
        bindings=[binding(EVENTOS, routing_key=clave) for clave in claves],
        durable=True,
        queue_arguments={
            "x-queue-type": "quorum",  # replicada: la recomendada en RabbitMQ 4
            # (3) reject(requeue=False) → el mensaje va a este exchange (el DLX), con esta clave
            "x-dead-letter-exchange": REINTENTOS.name,
            "x-dead-letter-routing-key": nombre,
        },
    )
    espera = Queue(
        f"{nombre}.reintento",
        exchange=REINTENTOS,
        routing_key=nombre,
        durable=True,
        queue_arguments={
            "x-message-ttl": ESPERA_REINTENTO_MS,  # (4) espera aquí, sin consumers
            # (5) Al caducar, al exchange por defecto ("") con clave = su cola: vuelve SOLO a ella.
            # Si volviera a biblioteca.eventos, analitica.eventos (#) lo recibiría dos veces.
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": nombre,
        },
    )
    return principal, espera


NOTIFICACIONES, NOTIFICACIONES_ESPERA = con_reintentos("notificaciones.prestamos", "prestamo.*")
ANALITICA = Queue("analitica.eventos", exchange=EVENTOS, routing_key="#", durable=True)
APARCADOS_COLA = Queue("biblioteca.aparcados", exchange=APARCADOS, durable=True)

TODAS = [NOTIFICACIONES, NOTIFICACIONES_ESPERA, ANALITICA, APARCADOS_COLA]


def declarar(conexion) -> None:
    """Crea exchanges, colas y bindings si no existen (idempotente): al arrancar el consumidor."""
    canal = conexion.default_channel
    for cola in TODAS:
        cola(canal).declare()
```

> 💡 Las *quorum queues* son las recomendadas en RabbitMQ 4 para datos que importan: se replican entre los nodos de un *cluster* (con un solo nodo funcionan igual). Las *classic queues* siguen existiendo y son las que crea Celery por defecto.

```python
# mensajeria/publicar.py
"""Publicar eventos de dominio en RabbitMQ (módulo 26, Parte C)."""

import uuid
from datetime import UTC, datetime

from django.conf import settings
from django.db import transaction
from kombu import Connection

from .topologia import EVENTOS


def publicar(tipo: str, datos: dict, *, url: str | None = None) -> str:
    """Publica YA un evento ('prestamo.creado'…) y espera a que el broker confirme que lo tiene.

    - delivery_mode=2 (persistente): se escribe a disco; un reinicio de RabbitMQ no lo pierde.
    - confirm_publish: publish() no vuelve hasta que RabbitMQ dice "lo tengo" (o lanza excepción).
    - message_id: los consumidores lo usan para no procesar dos veces el mismo evento.
    """
    id_evento = str(uuid.uuid4())
    opciones = {"confirm_publish": True}
    with Connection(url or settings.EVENTOS_BROKER_URL, transport_options=opciones) as conexion:
        conexion.Producer().publish(
            {"tipo": tipo, "datos": datos, "fecha": datetime.now(UTC).isoformat()},
            exchange=EVENTOS,
            routing_key=tipo,  # el topic enruta por aquí: prestamo.creado, socio.alta…
            declare=[EVENTOS],
            serializer="json",
            delivery_mode=2,
            message_id=id_evento,
            retry=True,  # si la conexión se ha caído, reconecta y reintenta (hasta 3 veces)
            retry_policy={"max_retries": 3, "interval_start": 0.5, "interval_step": 1},
        )
    return id_evento


def publicar_al_confirmar(tipo: str, datos: dict) -> None:
    """Lo que se llama desde los servicios: el evento sale SOLO si la transacción se confirma.

    Sin on_commit, un rollback dejaría en la cola un 'prestamo.creado' de un préstamo que no existe.
    Y si el proceso muere justo entre el COMMIT y el publish, el evento se pierde: para no perder
    ninguno hace falta el patrón outbox (módulo 85).
    """
    transaction.on_commit(lambda: publicar(tipo, datos))
```

El *consumer* usa `ConsumerMixin` de kombu, un ***mixin*** en el mismo sentido que `LoginRequiredMixin` o los *mixins* de DRF: la *base class* trae el bucle, la reconexión y la parada limpia (*graceful shutdown*), y tú solo dices qué *queues* escuchas y qué haces con cada mensaje:

```python
# mensajeria/consumidor.py
"""Consumidor de eventos con kombu (módulo 26, Parte C): ack manual, prefetch y reintentos."""

import logging
from collections.abc import Callable

from kombu import Connection, Producer
from kombu.mixins import ConsumerMixin

from .topologia import APARCADOS, MAX_INTENTOS

log = logging.getLogger(__name__)


def intentos(mensaje) -> int:
    """Cuántas veces se ha intentado ya: RabbitMQ lo apunta en la cabecera x-death."""
    muertes = (mensaje.headers or {}).get("x-death") or []
    return 1 + sum(m["count"] for m in muertes if m.get("reason") == "rejected")


class Consumidor(ConsumerMixin):
    """ConsumerMixin pone el bucle y la reconexión; la subclase, las colas y qué hacer con cada una.

    Es un mixin como los de las vistas de Django (módulo 4): la base aporta lo genérico (run(),
    reconectar, parar limpio con should_stop) y pide dos cosas: get_consumers() y el callback.
    """

    def __init__(self, conexion: Connection, cola, manejar: Callable[[dict], None], *, prefetch=10):
        self.connection = conexion  # el nombre que exige ConsumerMixin
        self.cola = cola
        self.manejar = manejar
        self.prefetch = prefetch
        # En producción, una tabla con UNIQUE(message_id) (idempotencia, §12): un set no sobrevive
        # a un reinicio ni se comparte entre réplicas
        self.vistos: set[str] = set()

    def get_consumers(self, Consumer, channel):
        # prefetch_count: como mucho N mensajes sin confirmar en este proceso. Sin límite, RabbitMQ
        # le mandaría TODA la cola a un consumidor lento y los demás se quedarían mirando.
        return [
            Consumer(
                queues=[self.cola],
                callbacks=[self.al_recibir],
                accept=["json"],
                prefetch_count=self.prefetch,
            )
        ]

    def al_recibir(self, cuerpo: dict, mensaje) -> None:
        id_evento = mensaje.properties.get("message_id")
        if id_evento in self.vistos:
            # Entrega duplicada (RabbitMQ garantiza "al menos una vez"): ya hecho, se confirma y ya
            mensaje.ack()
            return
        try:
            self.manejar(cuerpo)
        except Exception:
            n = intentos(mensaje)
            if n < MAX_INTENTOS:
                log.warning("Evento %s falló (intento %d de %d)", id_evento, n, MAX_INTENTOS)
                # → x-dead-letter-exchange → <cola>.reintento → vuelve a la cola en 2 s
                mensaje.reject(requeue=False)
                return
            log.exception("Evento %s aparcado tras %d intentos", id_evento, n)
            Producer(mensaje.channel).publish(
                cuerpo,
                exchange=APARCADOS,
                routing_key="",
                headers={**(mensaje.headers or {}), "intentos": n},
                message_id=id_evento,
                delivery_mode=2,
                serializer="json",
            )
            mensaje.ack()  # fuera de la cola de trabajo: ya está a salvo en biblioteca.aparcados
            return
        self.vistos.add(id_evento)
        # ack SOLO después de hacer el trabajo: si el proceso muere antes, RabbitMQ lo reentrega
        mensaje.ack()
```

```python
# mensajeria/management/commands/consumir_notificaciones.py
"""manage.py consumir_notificaciones: un servicio más en Docker, como los workers de Celery."""

from django.conf import settings
from django.core.management.base import BaseCommand
from kombu import Connection

from mensajeria.consumidor import Consumidor
from mensajeria.topologia import NOTIFICACIONES, declarar
from prestamos.notificaciones import notificar_evento  # lo que hace tu app con cada evento


class Command(BaseCommand):
    help = "Consume los eventos de préstamos de RabbitMQ (Ctrl+C o SIGTERM para parar)."

    def handle(self, *args, **opciones):
        with Connection(settings.EVENTOS_BROKER_URL, heartbeat=30) as conexion:
            declarar(conexion)
            consumidor = Consumidor(conexion, NOTIFICACIONES, notificar_evento, prefetch=10)
            try:
                consumidor.run()  # bloquea; reconecta solo si RabbitMQ se reinicia
            except KeyboardInterrupt:
                consumidor.should_stop = True
```

El *handler* es una función que recibe el *event* ya decodificado:

```python
# prestamos/notificaciones.py
from notificaciones.services import notificar_usuario   # módulo 25


def notificar_evento(evento: dict) -> None:
    datos = evento.get("datos", {})
    if (socio := datos.get("socio")) is not None:
        notificar_usuario(socio, {"tipo": evento["tipo"], **datos})
```

En la biblioteca todo vive en un proyecto, así que este *consumer* **hace el papel** del servicio de notificaciones. En un sistema real sería otro repositorio, quizá en otro lenguaje, que solo comparte con la biblioteca el formato del mensaje: por eso un *event* en RabbitMQ y no una *task* de Celery, que exige el mismo código Python a los dos lados.

En Django, el *publisher* se llama desde el *service*, igual que se encola una *task*:

```python
# prestamos/services.py
from mensajeria.publicar import publicar_al_confirmar

@transaction.atomic
def prestar(ejemplar_id: int, socio) -> Prestamo:
    ...
    publicar_al_confirmar("prestamo.creado", {"id": prestamo.pk, "socio": socio.pk, "libro": libro.pk})
    return prestamo
```

```python
# config/settings/base.py
EVENTOS_BROKER_URL = env("EVENTOS_BROKER_URL", default=CELERY_BROKER_URL)  # el mismo RabbitMQ sirve
```

Y en Docker, el *consumer* es un servicio más, con la misma *image* (módulo 64):

```yaml
  consumidor-notificaciones:
    <<: *backend
    command: ["python", "manage.py", "consumir_notificaciones"]
    stop_grace_period: 30s # SIGTERM: termina el mensaje en curso; lo que no tenga ack, RabbitMQ lo reentrega
```

### 22. Probarlo contra un RabbitMQ de verdad

Aquí un *mock* no sirve: lo que hay que comprobar son los *bindings*, los TTL y las *headers* que pone RabbitMQ. Con `docker run -d -p 5672:5672 rabbitmq:4.2-alpine`:

```python
# test_mensajeria.py
"""Contra un RabbitMQ de verdad (módulo 26, Parte C): docker run -p 5672:5672 rabbitmq:4.2-alpine"""

import threading
import time

import pytest
from kombu import Connection, Producer

from mensajeria import topologia
from mensajeria.consumidor import Consumidor
from mensajeria.publicar import publicar

URL = "amqp://guest:guest@localhost:5672//"


def rabbit_disponible() -> bool:
    try:
        with Connection(URL, connect_timeout=1) as c:
            c.ensure_connection(max_retries=1)
        return True
    except Exception:  # sin broker: kombu lanza OperationalError (o el error de socket)
        return False


# sin RabbitMQ la suite completa sigue en verde: estos tests se saltan con su motivo
pytestmark = pytest.mark.skipif(not rabbit_disponible(), reason="docker compose up -d rabbitmq")


@pytest.fixture
def conexion():
    with Connection(URL) as c:
        canal = c.default_channel
        for cola in topologia.TODAS:  # cada test empieza con las colas vacías
            cola(canal).delete()
        topologia.declarar(c)
        yield c


def vaciar(conexion, cola) -> list:
    mensajes = []
    while (m := cola(conexion.default_channel).get(no_ack=True)) is not None:
        mensajes.append(m)
    return mensajes


@pytest.fixture
def consumir(conexion):
    hilos = []

    def arrancar(manejar):
        c = Consumidor(Connection(URL), topologia.NOTIFICACIONES, manejar, prefetch=5)
        hilo = threading.Thread(target=c.run, daemon=True)
        hilo.start()
        hilos.append((c, hilo))
        return c

    yield arrancar
    for c, hilo in hilos:
        c.should_stop = True
        hilo.join(5)


def esperar(condicion, segundos=15):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if condicion():
            return
        time.sleep(0.1)
    raise AssertionError("no se cumplió a tiempo")


def test_topic_cada_cola_recibe_lo_suyo(conexion):
    publicar("prestamo.creado", {"id": 1}, url=URL)
    publicar("socio.alta", {"id": 7}, url=URL)
    assert [m.payload["tipo"] for m in vaciar(conexion, topologia.NOTIFICACIONES)] == [
        "prestamo.creado"
    ]
    assert sorted(m.payload["tipo"] for m in vaciar(conexion, topologia.ANALITICA)) == [
        "prestamo.creado",
        "socio.alta",
    ]


def test_falla_dos_veces_y_a_la_tercera_va_sin_duplicar_en_otras_colas(conexion, consumir):
    llamadas = []

    def manejar(evento):
        llamadas.append(time.monotonic())
        if len(llamadas) < 3:
            raise ConnectionError("el servicio de correo no responde")

    consumir(manejar)
    publicar("prestamo.creado", {"id": 1}, url=URL)
    esperar(lambda: len(llamadas) == 3)
    time.sleep(0.5)
    assert len(llamadas) == 3
    assert (
        llamadas[2] - llamadas[0] >= 2 * topologia.ESPERA_REINTENTO_MS / 1000 * 0.9
    )  # esperó en .reintento
    assert (
        len(vaciar(conexion, topologia.ANALITICA)) == 1
    )  # los reintentos NO vuelven a pasar por el topic
    assert vaciar(conexion, topologia.APARCADOS_COLA) == []


def test_siempre_falla_acaba_aparcado_con_su_id_y_sus_intentos(conexion, consumir):
    llamadas = []

    def manejar(evento):
        llamadas.append(1)
        raise ValueError("datos imposibles")

    consumir(manejar)
    id_evento = publicar("prestamo.devuelto", {"id": 3}, url=URL)
    aparcados = []
    esperar(
        lambda: aparcados.extend(vaciar(conexion, topologia.APARCADOS_COLA)) or aparcados,
        segundos=20,
    )
    [m] = aparcados
    assert len(llamadas) == topologia.MAX_INTENTOS
    assert m.properties["message_id"] == id_evento
    assert m.headers["intentos"] == topologia.MAX_INTENTOS


def test_entrega_duplicada_se_procesa_una_vez(conexion, consumir):
    llamadas = []
    c = consumir(llamadas.append)
    producer = Producer(conexion.default_channel)
    for _ in range(2):  # el mismo evento dos veces (p. ej., el publicador reintentó tras un corte)
        producer.publish(
            {"tipo": "prestamo.creado", "datos": {}},
            exchange=topologia.EVENTOS,
            routing_key="prestamo.creado",
            message_id="evento-repetido",
            serializer="json",
        )
    esperar(lambda: "evento-repetido" in c.vistos)
    time.sleep(0.5)
    assert len(llamadas) == 1


def test_un_mensaje_sin_confirmar_vuelve_si_el_consumidor_muere(conexion):
    publicar("prestamo.creado", {"id": 4}, url=URL)
    with Connection(URL) as otra:  # un consumidor que recibe y "muere" sin ack (cierra la conexión)
        m = topologia.NOTIFICACIONES(otra.default_channel).get(no_ack=False)
        assert m is not None
    [vuelto] = vaciar(conexion, topologia.NOTIFICACIONES)
    assert vuelto.payload["datos"] == {"id": 4}
    assert vuelto.delivery_info["redelivered"] is True
```

```console
$ uv run pytest test_mensajeria.py -q
.....                                                                    [100%]
5 passed in 11.71s
```

El último *test* es la garantía más importante de RabbitMQ y la menos intuitiva: un *consumer* que recibe un mensaje y **muere sin confirmarlo** no lo pierde; RabbitMQ se lo da al siguiente con `redelivered=True`.

Sin RabbitMQ levantado, `rabbit_disponible()` falla al conectar y el `pytestmark` del principio salta los cinco con su motivo, en vez de dejar la *suite* en rojo (el mismo criterio que el Redis del módulo 13 y el del 23):

```text
$ uv run pytest test_mensajeria.py -q
SKIPPED [1] test_mensajeria.py:73: docker compose up -d rabbitmq
…
SKIPPED [1] test_mensajeria.py:144: docker compose up -d rabbitmq
5 skipped, 1 warning in 2.01s
```

---

## 23. ¿Cuál uso?

| Necesidad | Elección |
|---|---|
| Enviar emails / avisos, poco volumen, sin infraestructura extra | `django.tasks` + django-tasks-db |
| *Retries* automáticos con *backoff*, *time limits*, *rate limiting* | Celery |
| *Pipelines* (importar en lotes y resumir), procesamiento en paralelo | Celery (chain/group/chord) |
| *Periodic tasks* | Celery Beat (o cron + *management command*, módulo 19) |
| Mucho volumen, *queues* separadas por prioridad | Celery + RabbitMQ |
| Avisar a **otros servicios** de que algo ha pasado (*domain events*) | RabbitMQ con un *exchange* `topic` (Parte C) |
| Pedirle a **otro servicio** que haga algo (un *command*) | RabbitMQ con un mensaje con su contrato, no una *task* de Celery (Parte C) |

---

## ❌ Errores típicos

- Pasar instancias de *model* como argumentos.
- Encolar dentro de la *transaction* (sin `on_commit`).
- *Tasks* no *idempotent* con `acks_late` y *retries* (emails duplicados, gastos duplicados).
- Reintentar errores que no son transitorios.
- Una *queue* para todo: el OCR bloquea los emails.
- Dos procesos Beat.
- Olvidar reiniciar los *workers* en cada *deployment* (ejecutan el código viejo).
- Usar `ImmediateBackend` o `CELERY_TASK_ALWAYS_EAGER` fuera de *tests* y creer que "va en segundo plano".
- Sin `time_limit`: una *task* colgada ocupa un *worker* para siempre.
- *Events* entre servicios: publicar sin *publisher confirms* ni mensajes persistentes (se pierden al reiniciar RabbitMQ); hacer `ack` **antes** de procesar; `reject(requeue=True)` en bucle sin espera; *retries* que vuelven a pasar por el *exchange* `topic` (duplicados en las demás *queues*); *consumers* que no toleran recibir el mismo mensaje dos veces.

---

## 🏋️ Ejercicio

1. Con `django.tasks` + django-tasks-db: envía el email de confirmación de préstamo en segundo plano (*queue* `emails`) y arranca `db_worker`.
2. Monta Celery con RabbitMQ y Redis. Crea `enviar_recordatorio` con *retries* y *backoff*, y comprueba en Flower qué pasa si paras Mailpit.
3. Programa con Beat `calcular_multas` (cada noche) y `enviar_recordatorios_vencimiento` (a las 9:00) como coordinadora que encola una *task* por préstamo.
4. Crea un `chord` que procese 10 lotes de libros importados en paralelo y al final guarde un resumen.
5. Demuestra con un *test* que `procesar_ticket` (versión simplificada) es *idempotent*.

<details>
<summary>Solución</summary>

***Settings*.** Todo lo de este módulo en `base.py` (`django_tasks_db` va en `THIRD_PARTY_APPS`; `from celery.schedules import crontab` arriba del todo):

```python
# ── Tareas (módulo 26) ──
# django.tasks: emails sencillos, cola en PostgreSQL (manage.py db_worker)
TASKS = {
    "default": {
        "BACKEND": "django_tasks_db.DatabaseBackend",
        "QUEUES": ["default", "emails"],
    },
}

# Celery: RabbitMQ como broker, Redis para resultados
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="amqp://guest:guest@localhost:5672//")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/0")
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 270
CELERY_RESULT_EXPIRES = 60 * 60 * 24
CELERY_TASK_TRACK_STARTED = True
CELERY_WORKER_SEND_TASK_EVENTS = True  # sin eventos, Flower ve los workers pero no las tareas
CELERY_TASK_SEND_SENT_EVENT = True
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    "*.tasks.enviar_*": {"queue": "emails"},
    "tickets.tasks.*": {"queue": "ocr"},
}
CELERY_BEAT_SCHEDULE = {
    "calcular-multas": {
        "task": "prestamos.tasks.calcular_multas",
        "schedule": crontab(hour=1, minute=30),  # cada noche
    },
    "recordatorios-diarios": {
        "task": "prestamos.tasks.enviar_recordatorios_vencimiento",
        "schedule": crontab(hour=9, minute=0),
    },
}
```

```python
# config/settings/test.py (añade)
TASKS = {
    "default": {
        "BACKEND": "django.tasks.backends.immediate.ImmediateBackend",
        "QUEUES": ["default", "emails"],
    }
}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_RESULT_BACKEND = "cache+memory://"  # los chords necesitan un result backend; sin Redis
```

`config/celery.py` y `config/__init__.py`, tal cual del §10.

**1. Confirmación con `django.tasks`.** El email, en `prestamos/emails.py` (módulo 22):

```python
def enviar_confirmacion(prestamo) -> None:
    """Módulo 26: lo envía una tarea de django.tasks, nunca la petición."""
    EmailMultiAlternatives(
        subject=f"Préstamo confirmado: {prestamo.ejemplar.libro.titulo}",
        body=(
            f"Hola {prestamo.socio.get_short_name()}:\n\n"
            f"Te has llevado «{prestamo.ejemplar.libro.titulo}». "
            f"Devuélvelo antes del {prestamo.fecha_limite:%d/%m/%Y}.\n\nBiblioteca"
        ),
        to=[destinatario(prestamo.socio)],
    ).send()
```

La *task* y el resto de *tasks* de préstamos, en un solo `prestamos/tasks.py` (Celery solo registra las `@shared_task`; las `@task` de Django las ignora):

```python
# prestamos/tasks.py
import logging
from datetime import timedelta
from decimal import Decimal
from smtplib import SMTPException

from celery import shared_task
from django.tasks import task
from django.utils import timezone

from .emails import enviar_confirmacion
from .emails import enviar_recordatorio as componer_y_enviar_recordatorio
from .models import Multa, Prestamo

logger = logging.getLogger(__name__)

MULTA_POR_DIA = Decimal("0.50")


# ── Parte A: django.tasks (cola en la BD, manage.py db_worker) ──
@task(queue_name="emails", priority=10)
def enviar_confirmacion_prestamo(prestamo_id: int) -> None:
    prestamo = Prestamo.objects.select_related("socio", "ejemplar__libro").get(pk=prestamo_id)
    enviar_confirmacion(prestamo)


# ── Parte B: Celery ──
@shared_task(
    bind=True,
    autoretry_for=(SMTPException, ConnectionError),  # ConnectionRefusedError: Mailpit parado
    retry_backoff=5,  # espera máxima 5, 10, 20, 40… s; el jitter elige un valor al azar hasta ahí
    retry_backoff_max=600,
    max_retries=8,  # cubre una caída de varios minutos (con True y 5 reintentos, unos segundos)
)
def enviar_recordatorio(self, prestamo_id: int) -> str:
    prestamo = Prestamo.objects.activos().filter(pk=prestamo_id).first()
    if prestamo is None:  # ya devuelto o borrado: nada que hacer
        logger.info("Préstamo %s ya no está activo", prestamo_id)
        return "no activo"
    componer_y_enviar_recordatorio(prestamo.socio, [prestamo])
    return "enviado"


@shared_task
def enviar_recordatorios_vencimiento(dias: int = 2) -> int:
    """Coordinadora: NO envía nada; encola una tarea por préstamo (se reparten entre workers)."""
    ahora = timezone.now()
    ids = list(
        Prestamo.objects.activos()
        .filter(fecha_limite__range=(ahora, ahora + timedelta(days=dias)))
        .values_list("pk", flat=True)
    )
    for prestamo_id in ids:
        enviar_recordatorio.delay(prestamo_id)
    return len(ids)


@shared_task
def calcular_multas() -> int:
    """Idempotente: ejecutarla dos veces la misma noche deja las mismas multas."""
    ahora = timezone.now()
    n = 0
    for prestamo in Prestamo.objects.vencidos().select_related(None).only("pk", "fecha_limite"):
        dias = max((ahora - prestamo.fecha_limite).days, 1)
        multa, creada = Multa.objects.get_or_create(
            prestamo=prestamo, defaults={"importe_base": dias * MULTA_POR_DIA}
        )
        if not creada and not multa.pagada:
            multa.importe_base = dias * MULTA_POR_DIA  # crece cada día hasta que la paga
            multa.save(update_fields=["importe_base"])
        n += 1
    return n
```

En `prestar()` (módulo 09), el `print` del `on_commit` se convierte en el encolado:

```python
# prestamos/services.py
from .tasks import enviar_confirmacion_prestamo

    # módulo 26: el email sale en segundo plano, y solo si el préstamo llega a confirmarse
    transaction.on_commit(lambda: enviar_confirmacion_prestamo.enqueue(prestamo.pk))
```

> Actualiza el *test* `test_prestar` del módulo 09: ya no hay `print`, ahora comprueba el email (`mailoutbox[0].subject == "Préstamo confirmado: Dune"`; en *tests* el `ImmediateBackend` lo ejecuta al momento).

```bash
uv add django-tasks-db && uv run python manage.py migrate
uv run python manage.py shell -c "from prestamos.services import prestar; from catalogo.models import Ejemplar; from usuarios.models import Usuario; prestar(Ejemplar.objects.filter(estado='disponible').first().pk, Usuario.objects.first())"
uv run python manage.py db_worker --queue-name "*"
# Task id=c8ed… path=prestamos.tasks.enviar_confirmacion_prestamo state=RUNNING
# Subject: Préstamo confirmado: …          (el email, por la consola)
# Task id=c8ed… path=prestamos.tasks.enviar_confirmacion_prestamo state=SUCCESSFUL
```

**2. Celery y Flower con Mailpit parado.** Arranca el *worker* con Mailpit configurado (`USAR_MAILPIT=1`, módulo 22) pero **parado** (`docker compose stop mailpit`), encola un recordatorio y arranca Mailpit a los 20 s:

```bash
uv run celery -A config worker -l info -Q default,emails,ocr      # terminal 1
uv run celery -A config flower                                   # terminal 2 → http://localhost:5555
uv run python manage.py shell -c "from prestamos.models import Prestamo; from prestamos.tasks import enviar_recordatorio; enviar_recordatorio.delay(Prestamo.objects.activos().first().pk)"
docker compose start mailpit                                      # a los ~20 s
```

```text
… retry: Retry in 5s: ConnectionRefusedError(111, 'Connection refused')
… retry: Retry in 2s: ConnectionRefusedError(111, 'Connection refused')
… retry: Retry in 6s: ConnectionRefusedError(111, 'Connection refused')
… retry: Retry in 18s: ConnectionRefusedError(111, 'Connection refused')
… Task prestamos.tasks.enviar_recordatorio[c544…] succeeded in 0.02s: 'enviado'
```

En Flower verás la *task* en `RETRY` y luego `SUCCESS` (pestaña *Tasks*; si no aparece ninguna *task*, te falta `CELERY_WORKER_SEND_TASK_EVENTS`). Con `retry_backoff=True` y 5 *retries* (lo que pone casi todo tutorial) la *task* se habría rendido antes de que volviera Mailpit.

**3. Beat.** Las dos programaciones están en `CELERY_BEAT_SCHEDULE` (arriba). `calcular_multas` es *idempotent* (`get_or_create` + recalcular, nunca sumar) y `enviar_recordatorios_vencimiento` solo encola. Para verlas funcionar sin esperar a la noche:

```bash
uv run celery -A config beat -l info            # "beat: Starting..." y las dos entradas
uv run python manage.py shell -c "from prestamos.tasks import calcular_multas; print(calcular_multas.delay().get())"
```

**4. *Chord* de importación.** Un *model* para guardar el resumen (`makemigrations catalogo`):

```python
# catalogo/models.py (añade)
class Importacion(models.Model):
    """Resumen de una importación en lotes con Celery (módulo 26)."""

    class Estado(models.TextChoices):
        EN_CURSO = "en_curso", "En curso"
        TERMINADA = "terminada", "Terminada"

    estado = models.CharField(max_length=10, choices=Estado, default=Estado.EN_CURSO)
    lotes = models.PositiveIntegerField(default=0)
    creados = models.PositiveIntegerField(default=0)
    existentes = models.PositiveIntegerField(default=0)
    errores = models.JSONField(default=list, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    terminada = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "importaciones"

    def __str__(self):
        return f"Importación {self.pk} ({self.estado})"
```

Cada lote reutiliza el *service* todo-o-nada del módulo 19:

```python
# catalogo/tasks.py — importación en lotes paralelos con un chord (módulo 26)
from dataclasses import asdict

from celery import chord, shared_task
from django.utils import timezone

from .models import Importacion
from .services import importar_libros


@shared_task
def importar_lote(filas: list[dict]) -> dict:
    """Cada lote es todo-o-nada (módulo 19); devuelve un dict: los resultados viajan como JSON."""
    return asdict(importar_libros(filas))


@shared_task
def resumen_importacion(resultados: list[dict], importacion_id: int) -> dict:
    """El callback del chord: recibe la lista con lo que devolvió cada lote."""
    resumen = {
        "creados": sum(r["creados"] for r in resultados),
        "existentes": sum(r["existentes"] for r in resultados),
        "errores": [e for r in resultados for e in r["errores"]],
    }
    Importacion.objects.filter(pk=importacion_id).update(
        estado=Importacion.Estado.TERMINADA, terminada=timezone.now(), **resumen
    )
    return resumen


def lanzar_importacion(filas: list[dict], tam_lote: int = 100) -> Importacion:
    lotes = [filas[i : i + tam_lote] for i in range(0, len(filas), tam_lote)]
    importacion = Importacion.objects.create(lotes=len(lotes))
    chord(
        (importar_lote.s(lote) for lote in lotes),
        resumen_importacion.s(importacion.pk),
    ).apply_async()
    return importacion
```

Con el *worker* arrancado, 1.000 libros en 10 lotes (las filas las genera el *helper* del *test* de abajo):

```bash
uv run python manage.py shell -c "from catalogo.tests.test_importacion_lotes import filas; from catalogo.tasks import lanzar_importacion; print(lanzar_importacion(filas(1000), 100).pk)"
# en el log del worker: 10 × importar_lote succeeded y
# resumen_importacion succeeded: {'creados': 1000, 'existentes': 0, 'errores': []}
```

**5. `procesar_ticket` *idempotent*.** Una app mínima `tickets` (anticipo del proyecto final; `startapp tickets`, añádela a `LOCAL_APPS` **después** de crearla, `makemigrations tickets`):

```python
# tickets/models.py — versión simplificada del proyecto final (módulo 26)
from django.db import models


class Ticket(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PROCESANDO = "procesando", "Procesando"
        PROCESADO = "procesado", "Procesado"
        ERROR = "error", "Error"

    texto = models.TextField(help_text="Lo que 'leería' el OCR")
    estado = models.CharField(max_length=12, choices=Estado, default=Estado.PENDIENTE)
    intentos = models.PositiveSmallIntegerField(default=0)
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Ticket {self.pk} ({self.estado})"


class Gasto(models.Model):
    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="gasto")
    comercio = models.CharField(max_length=100)
    importe = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.comercio}: {self.importe} €"
```

```python
# tickets/ia.py — el "proveedor de IA" (en el proyecto final, una llamada a una API real)
import re
from decimal import Decimal


class ErrorIA(ConnectionError):
    """Error transitorio del proveedor (red, 5xx, 429): reintentar tiene sentido."""


def extraer_con_ia(texto: str) -> dict:
    """Simulación: 'MERCADONA ... TOTAL 23,45' → {'comercio': 'MERCADONA', 'importe': 23.45}."""
    total = re.search(r"TOTAL\s+(\d+[.,]\d{2})", texto)
    if not total:
        raise ValueError("No se encuentra el total")  # error de datos: reintentar no lo arregla
    return {
        "comercio": texto.split()[0],
        "importe": Decimal(total.group(1).replace(",", ".")),
    }
```

```python
# tickets/tasks.py
from celery import shared_task
from django.db import transaction
from django.db.models import F

from .ia import ErrorIA, extraer_con_ia
from .models import Gasto, Ticket


@shared_task(bind=True, autoretry_for=(ErrorIA,), retry_backoff=True, max_retries=4)
def procesar_ticket(self, ticket_id: int) -> str:
    # 1. Marca el estado de forma atómica: solo una ejecución "gana"
    actualizados = Ticket.objects.filter(
        pk=ticket_id, estado__in=[Ticket.Estado.PENDIENTE, Ticket.Estado.ERROR]
    ).update(estado=Ticket.Estado.PROCESANDO, intentos=F("intentos") + 1)
    if not actualizados:
        return "ya procesado o en proceso"

    ticket = Ticket.objects.get(pk=ticket_id)
    try:
        datos = extraer_con_ia(ticket.texto)
    except Exception:
        # Vuelve a ERROR para que un reintento (automático o manual) pueda "ganar" otra vez
        Ticket.objects.filter(pk=ticket_id).update(estado=Ticket.Estado.ERROR)
        raise

    with transaction.atomic():
        # 2. update_or_create con la clave natural (el ticket): repetirlo no duplica
        Gasto.objects.update_or_create(ticket=ticket, defaults=datos)
        ticket.estado = Ticket.Estado.PROCESADO
        ticket.save(update_fields=["estado"])
    return "procesado"
```

Es la *task* del §12, con la excepción de la IA de esta app mínima (`ErrorIA`).

**Tests.** El *fixture* para probar *retries* va en el `conftest.py` raíz:

```python
# conftest.py (añade)
@pytest.fixture
def celery_sin_propagar(settings):
    """Con CELERY_TASK_EAGER_PROPAGATES, el primer self.retry() sale como excepción Retry.
    Sin propagar, apply() encadena los reintentos en el momento (sin esperar el backoff)."""
    settings.CELERY_TASK_EAGER_PROPAGATES = False
```

```python
"""Ejercicio del módulo 26 (1-3): django.tasks, Celery con reintentos y tareas periódicas."""

from datetime import timedelta
from decimal import Decimal
from smtplib import SMTPServerDisconnected

import pytest
import time_machine
from django.tasks import TaskResultStatus, default_task_backend
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Multa, Prestamo
from prestamos.services import devolver, prestar
from prestamos.tasks import (
    calcular_multas,
    enviar_confirmacion_prestamo,
    enviar_recordatorio,
    enviar_recordatorios_vencimiento,
)
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def libro():
    return Libro.objects.create(titulo="Dune", isbn="9788497593793")


@pytest.fixture
def socio():
    return Usuario.objects.create_user("ana@example.com", nombre="Ana")


def nuevo_prestamo(libro, socio, codigo, vence_en: timedelta) -> Prestamo:
    return Prestamo.objects.create(
        ejemplar=Ejemplar.objects.create(libro=libro, codigo=codigo),
        socio=socio,
        fecha_limite=timezone.now() + vence_en,
    )


# ── 1. django.tasks ──
def test_prestar_encola_la_confirmacion(
    settings, django_capture_on_commit_callbacks, libro, socio, mailoutbox
):
    settings.TASKS = {
        "default": {
            "BACKEND": "django.tasks.backends.dummy.DummyBackend",  # guarda, no ejecuta
            "QUEUES": ["default", "emails"],
        }
    }
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1")
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        prestamo = prestar(ejemplar.pk, socio)
    assert default_task_backend.results == []  # dentro de la transacción no se encola nada
    for callback in callbacks:  # el COMMIT (hay más: la invalidación de caché del módulo 23)
        callback()
    (resultado,) = default_task_backend.results
    assert resultado.task.name == "enviar_confirmacion_prestamo"
    assert resultado.task.queue_name == "emails"
    assert resultado.args == [prestamo.pk]  # un id, no el objeto
    assert mailoutbox == []  # DummyBackend no ejecuta


def test_la_tarea_envia_el_email(libro, socio, mailoutbox):
    prestamo = nuevo_prestamo(libro, socio, "D1", timedelta(days=21))
    resultado = enviar_confirmacion_prestamo.enqueue(prestamo.pk)  # ImmediateBackend
    assert resultado.status == TaskResultStatus.SUCCESSFUL
    assert mailoutbox[0].subject == "Préstamo confirmado: Dune"


# ── 2. Celery: reintentos ──
def test_recordatorio_reintenta_si_el_smtp_falla(
    celery_sin_propagar, mocker, libro, socio, mailoutbox
):
    prestamo = nuevo_prestamo(libro, socio, "D1", timedelta(days=1))
    enviar = mocker.patch(
        "prestamos.tasks.componer_y_enviar_recordatorio",
        side_effect=[ConnectionRefusedError, SMTPServerDisconnected, None],
    )
    # apply(): ejecuta aquí mismo y encadena los reintentos sin esperar el backoff
    resultado = enviar_recordatorio.apply(args=[prestamo.pk])
    assert resultado.get() == "enviado"
    assert enviar.call_count == 3


def test_recordatorio_se_rinde_tras_max_retries(celery_sin_propagar, mocker, libro, socio):
    prestamo = nuevo_prestamo(libro, socio, "D1", timedelta(days=1))
    enviar = mocker.patch(
        "prestamos.tasks.componer_y_enviar_recordatorio", side_effect=ConnectionRefusedError
    )
    with pytest.raises(ConnectionRefusedError):
        enviar_recordatorio.apply(args=[prestamo.pk]).get()
    assert enviar.call_count == 9  # 1 + max_retries=8


def test_recordatorio_de_prestamo_devuelto_no_envia(libro, socio, mailoutbox):
    prestamo = devolver(nuevo_prestamo(libro, socio, "D1", timedelta(days=1)))
    assert enviar_recordatorio.delay(prestamo.pk).get() == "no activo"
    assert mailoutbox == []


# ── 3. Periódicas ──
def test_coordinadora_encola_una_por_prestamo(mocker, libro, socio):
    pronto = nuevo_prestamo(libro, socio, "D1", timedelta(days=1))
    nuevo_prestamo(libro, socio, "D2", timedelta(days=10))  # aún lejos
    nuevo_prestamo(libro, socio, "D3", -timedelta(days=1))  # ya vencido: eso es otra tarea
    delay = mocker.patch("prestamos.tasks.enviar_recordatorio.delay")
    assert enviar_recordatorios_vencimiento() == 1
    delay.assert_called_once_with(pronto.pk)


def test_calcular_multas_es_idempotente_y_crece(libro, socio):
    prestamo = nuevo_prestamo(libro, socio, "D1", -timedelta(days=3, hours=1))
    nuevo_prestamo(libro, socio, "D2", timedelta(days=5))  # en plazo: sin multa

    assert calcular_multas() == 1
    assert calcular_multas() == 1  # dos veces la misma noche…
    assert Multa.objects.count() == 1  # …una sola multa
    assert Multa.objects.get().total == Decimal("1.50")

    with time_machine.travel(timezone.now() + timedelta(days=2)):
        calcular_multas()
    assert Multa.objects.get(prestamo=prestamo).total == Decimal("2.50")


def test_multa_pagada_no_cambia(libro, socio):
    prestamo = nuevo_prestamo(libro, socio, "D1", -timedelta(days=3, hours=1))
    Multa.objects.create(prestamo=prestamo, importe_base=Decimal("1.00"), pagada=True)
    calcular_multas()
    assert Multa.objects.get().importe_base == Decimal("1.00")


def test_beat_tiene_las_dos_programaciones(settings):
    programa = settings.CELERY_BEAT_SCHEDULE
    assert programa["calcular-multas"]["task"] == "prestamos.tasks.calcular_multas"
    assert programa["recordatorios-diarios"]["schedule"].hour == {9}
```

```python
"""Ejercicio del módulo 26 (4): chord que importa lotes en paralelo y guarda un resumen."""

import pytest

from catalogo.models import Importacion, Libro
from catalogo.tasks import lanzar_importacion

pytestmark = pytest.mark.django_db


def isbn13(n: int) -> str:
    """Genera un ISBN-13 válido (calcula el dígito de control)."""
    base = f"978{n:09d}"
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(base))
    return base + str((10 - suma % 10) % 10)


def filas(n: int, desde: int = 0) -> list[dict]:
    return [
        {"titulo": f"Libro {i}", "isbn": isbn13(i), "autor": f"Autor {i % 7}", "publicado": ""}
        for i in range(desde, desde + n)
    ]


def test_chord_importa_10_lotes_y_resume():
    Libro.objects.create(titulo="Ya estaba", isbn=isbn13(3))
    importacion = lanzar_importacion(filas(1000), tam_lote=100)  # 10 lotes

    importacion.refresh_from_db()
    assert importacion.lotes == 10
    assert importacion.estado == Importacion.Estado.TERMINADA
    assert (importacion.creados, importacion.existentes) == (999, 1)
    assert importacion.errores == []
    assert Libro.objects.count() == 1000


def test_un_lote_malo_no_tumba_los_demas():
    datos = filas(30)
    datos[15]["isbn"] = "9780000000000"  # dígito de control incorrecto (lote 2 de 3)
    importacion = lanzar_importacion(datos, tam_lote=10)
    importacion.refresh_from_db()
    assert importacion.creados == 20  # lotes 1 y 3; el 2, todo o nada
    assert len(importacion.errores) == 1 and "Fila 6" in importacion.errores[0]
```

```python
"""Ejercicio del módulo 26 (5): procesar_ticket es idempotente."""

from decimal import Decimal

import pytest

from tickets.ia import ErrorIA
from tickets.models import Gasto, Ticket
from tickets.tasks import procesar_ticket

pytestmark = pytest.mark.django_db


@pytest.fixture
def ticket():
    return Ticket.objects.create(texto="MERCADONA calle Mayor 1 TOTAL 23,45")


def test_dos_ejecuciones_un_solo_gasto(ticket):
    assert procesar_ticket(ticket.pk) == "procesado"
    assert procesar_ticket(ticket.pk) == "ya procesado o en proceso"  # acks_late la reentrega
    assert Gasto.objects.filter(ticket=ticket).count() == 1
    gasto = Gasto.objects.get()
    assert (gasto.comercio, gasto.importe) == ("MERCADONA", Decimal("23.45"))
    ticket.refresh_from_db()
    assert ticket.intentos == 1


def test_una_ejecucion_en_curso_no_se_duplica(ticket):
    Ticket.objects.filter(pk=ticket.pk).update(estado=Ticket.Estado.PROCESANDO)  # otro worker
    assert procesar_ticket(ticket.pk) == "ya procesado o en proceso"
    assert not Gasto.objects.exists()


def test_error_transitorio_reintenta_y_acaba_bien(celery_sin_propagar, mocker, ticket):
    mocker.patch(
        "tickets.tasks.extraer_con_ia",
        side_effect=[ErrorIA("503"), {"comercio": "DIA", "importe": Decimal("5.00")}],
    )
    assert procesar_ticket.apply(args=[ticket.pk]).get() == "procesado"
    ticket.refresh_from_db()
    assert (ticket.estado, ticket.intentos) == (Ticket.Estado.PROCESADO, 2)
    assert Gasto.objects.get().comercio == "DIA"


def test_error_de_datos_no_reintenta(celery_sin_propagar, mocker, ticket):
    Ticket.objects.filter(pk=ticket.pk).update(texto="ilegible")
    with pytest.raises(ValueError):
        procesar_ticket.apply(args=[ticket.pk]).get()
    ticket.refresh_from_db()
    assert (ticket.estado, ticket.intentos) == (Ticket.Estado.ERROR, 1)  # un intento, no cinco
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué incluye `django.tasks` y qué no incluye?
2. ¿Por qué pasar ids y no objetos a una *task*?
3. ¿Qué pasa si encolas una *task* dentro de una *transaction* que luego hace *rollback*?
4. ¿Qué es una *task* *idempotent* y cómo la consigues?
5. ¿Qué hacen `acks_late` y `prefetch_multiplier=1`?
6. Diferencia entre *chain*, *group* y *chord*.
7. ¿Por qué separar *queues* y cómo hacer el *routing* de *tasks* a cada una?
8. ¿Por qué solo debe haber un proceso Beat?
9. ¿Qué diferencia hay entre encolar una *task* de Celery y publicar un *domain event* en RabbitMQ?
10. Explica los tipos de *exchange* (`direct`, `topic`, `fanout`). ¿Qué recibe una *queue* con *binding* `pedido.*`? ¿Y con `#`?
11. ¿Qué tienes que configurar para no perder un mensaje si se reinicia RabbitMQ o si el *consumer* muere a mitad?
12. ¿Por qué RabbitMQ garantiza *at-least-once* ("al menos una vez") y no *exactly-once* ("exactamente una vez")? ¿Qué implica para el *consumer*?
13. ¿Cómo implementarías *retries* con espera y una *dead-letter queue* (mensajes "muertos")?
