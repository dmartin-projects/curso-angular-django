# 86b · Ampliación: los tickets, leídos en una Lambda detrás de SQS

> **Objetivo:** sacar de la EC2 lo más pesado de *Gastos*, leer los tickets (OCR con Tesseract y la IA), y llevarlo a una **Lambda** que lee de una cola **SQS** (*Simple Queue Service*): solo se paga (o se gasta del nivel gratuito) cuando hay tickets, aguanta los picos sin quitarle memoria a la web y, si un ticket falla tres veces, acaba en una **DLQ** (*Dead-Letter Queue*) que avisa por email. Sin tocar los *use cases*: la arquitectura hexagonal (módulos 87 y 88) lo convierte en **un puerto con dos *adapters*** (Celery o SQS, por configuración) y un *adapter* de entrada más (la Lambda, como una tarea de Celery).
>
> **Se lee después del 86** (y el 86, después del 88c). La infraestructura (§4 y §5) añade lo suyo a los archivos del 86 (Terraform, *workflows*, `.env`), y el código de la app (§1 a §3) usa la estructura hexagonal de los tickets de los módulos 87 y 88: puertos y *adapters*, *use cases* con su *input DTO*, *read models*, `IUnidadDeTrabajo`, `IPublicadorEventos`, `container.py`, las capas de import-linter y `ProcesarTicketUseCase` (88b).
>
> **Parte 6 · Ampliaciones.** Parte del módulo 86 (AWS), en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en el *commit* «Módulo 86b: los tickets, leídos en una Lambda detrás de SQS…» de ese repo (`git log --oneline --grep "Módulo 86b"` lo encuentra; `git show --stat <commit>` para ver qué añade). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 26 (Celery), 27 (*webhooks* firmados con HMAC), 74 (OCR e IA de los tickets), 85 (idempotencia y entrega "al menos una vez"), 86 (AWS, Terraform, el rol de la máquina, SSM) y 87-88 (puertos y *adapters*).
>
> **Documentación oficial:** [Lambda con imágenes de contenedor](https://docs.aws.amazon.com/lambda/latest/dg/images-create.html) · [El *Runtime Interface Client* de Python](https://github.com/aws/aws-lambda-python-runtime-interface-client) · [Lambda con SQS](https://docs.aws.amazon.com/lambda/latest/dg/with-sqs.html) · [*Partial batch response*](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-errorhandling.html#services-sqs-batchfailurereporting) · [*Maximum concurrency* del *event source mapping*](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-scaling.html) · [SQS: *visibility timeout*](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html) · [SQS: colas de mensajes fallidos (DLQ)](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html) · [El nivel gratuito de Lambda, SQS y SNS](https://aws.amazon.com/free/serverless)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el porqué de cada pieza.

### El problema, con un ejemplo que ya conoces

Desde el módulo 74, un ticket se lee así: la web lo guarda, encola una tarea de Celery en la cola `ocr` de RabbitMQ, y el `worker-ocr` (con Tesseract) lo lee, llama a la IA y apunta el gasto. Funciona, pero en la EC2 del módulo 86:

1. **El OCR compite con la web.** Una foto de 12 megapíxeles con Tesseract se come una CPU y varios cientos de MB durante segundos. En una máquina de 2 vCPU, la web lo nota.
2. **La máquina guarda sitio para el peor ticket**: el OCR y la IA de una foto grande piden cientos de MB de golpe, y ese hueco tiene que estar libre en la EC2 aunque nadie suba tickets en todo el día.
3. **Un ticket que rompe el OCR** (una imagen corrupta, un PDF raro) se reintenta y se olvida. Nadie se entera de que hay tickets que nunca se leen.

La respuesta habitual en AWS es ***serverless*** **para el trabajo a ráfagas**: una cola (SQS) y una función (Lambda) que AWS arranca cuando hay mensajes, tantas copias como le dejes, y apaga cuando no hay. Se paga por invocación y por memoria × tiempo, con un nivel gratuito **permanente** (no depende de los créditos ni de los seis meses): 1 millón de invocaciones y 400.000 GB-segundo al mes. Con 2 GB y unos 10 segundos por ticket, eso son 20.000 tickets al mes gratis.

### La idea en una imagen

![Un ticket de la subida a la lectura: la web encola el id en SQS, la Lambda reclama, descarga, lee y entrega por la API firmada; tres fallos van a la DLQ y avisan por SNS](img/86b-flujo.svg)

- **En la cola solo viaja el id** (`{"ticket_id": 7}`): ni el nombre del comercio, ni el importe, ni la foto. Nada personal queda en SQS, en la DLQ ni en sus *logs*.
- **La Lambda no tiene permisos sobre la base de datos ni sobre S3.** Hace tres peticiones: **reclama** el ticket a la API (que lo pasa a `procesando` y le da una URL firmada del archivo y las categorías del hogar), **descarga** el archivo con esa URL (que caduca en 5 minutos) y **entrega** lo leído a la API, que apunta el gasto. Lo lento y lo que gasta memoria (OCR e IA) pasa en la Lambda; lo que escribe, en la app.
- **El `worker-ocr` sigue arrancado**, aunque deja de leer tickets: en su cola va también el barrido de los atascados (el que reencola los que la Lambda no terminó). Lo que se va de la máquina es el trabajo (los picos de CPU y memoria del OCR y la IA), no el proceso.
- **Las peticiones van firmadas con HMAC**, como un *webhook* (módulo 27): la Lambda no es una persona, no tiene sesión ni JWT. Comparte un secreto con la API (`TICKETS_LAMBDA_SECRETO`, en SSM).
- **SQS entrega "al menos una vez"**: el mismo mensaje puede llegar dos veces. Por eso reclamar y entregar son **idempotentes**: una entrega repetida no crea otro gasto.
- **Si un ticket falla, solo ese vuelve a la cola** (*partial batch response*), y a la tercera entrega fallida va a la **DLQ**, cuya alarma manda un email.

### Un puerto, dos *adapters*

El *use case* que sube un ticket no sabe quién lo va a leer. Publica un evento, y el publicador lo encola en un **puerto**, `IColaDeTickets`, que tiene dos *adapters*:

| | `ColaDeTicketsCelery` | `ColaDeTicketsSqs` |
|---|---|---|
| A dónde va | La cola `ocr` de RabbitMQ, en la máquina | Una cola SQS, en AWS |
| Quién lee | El `worker-ocr` (Celery, con Tesseract) | La Lambda (con Tesseract, la misma imagen base) |
| Con qué permisos | Los de la app: base de datos y S3 | Ninguno sobre datos: pide lo justo a la API |
| Cuándo | Desarrollo, tests, y si quieres volver atrás | Producción y *staging* en AWS |

Se elige con **una variable**, `TICKETS_COLA` (`celery` o `sqs`), en el *container* de dependencias. Es exactamente para lo que sirven los puertos: cambiar una pieza de infraestructura sin tocar el dominio ni los *use cases*. Y la Lambda es un ***adapter* de entrada** más, como una tarea de Celery: traduce el mensaje a un *input DTO*, pide el *use case* al *container* y no tiene lógica de negocio.

### Pruébalo: un lote, un fallo y la DLQ

Lo propio de SQS + Lambda es el **lote**: la Lambda recibe hasta 5 mensajes a la vez (`batch_size`). ¿Qué pasa si falla uno? Con moto (un AWS de mentira en memoria, sin cuenta), una cola con su DLQ y una "Lambda" que falla siempre con el ticket 3.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/86b-lotes/`, fuera de Gastos. Crea ahí `lote.py` y ejecútalo con el comando. `uv run --with` instala moto y boto3 solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# lote.py — una cola SQS con su DLQ y una "Lambda" que lee lotes, en memoria (moto: AWS de mentira, sin cuenta)
import json
import sys

import boto3
from moto import mock_aws

PARCIAL = sys.argv[1:] != ["sin-parcial"]  # ¿el handler devuelve SOLO los mensajes que fallaron?

with mock_aws():
    sqs = boto3.client("sqs", region_name="eu-west-1")
    dlq = sqs.create_queue(QueueName="tickets-dlq")["QueueUrl"]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    cola = sqs.create_queue(QueueName="tickets", Attributes={
        "VisibilityTimeout": "0",  # en AWS, 6 × el timeout de la Lambda + la ventana del lote; aquí 0
        "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": "3"}),
    })["QueueUrl"]
    for ticket in range(1, 6):
        sqs.send_message(QueueUrl=cola, MessageBody=json.dumps({"ticket_id": ticket}))

    leidos = []

    def manejar(evento):  # la Lambda: el ticket 3 falla siempre (una foto que rompe el OCR, por ejemplo)
        fallidos = []
        for r in evento["Records"]:
            ticket = json.loads(r["body"])["ticket_id"]
            if ticket == 3:
                fallidos.append({"itemIdentifier": r["messageId"]})
            else:
                leidos.append(ticket)
        if not PARCIAL and fallidos:  # sin partial batch response, un fallo es el lote entero
            return {"batchItemFailures": [{"itemIdentifier": r["messageId"]} for r in evento["Records"]]}
        return {"batchItemFailures": fallidos}

    for vuelta in range(1, 6):  # lo que hace el event source mapping de Lambda, vuelta a vuelta
        msgs = sqs.receive_message(QueueUrl=cola, MaxNumberOfMessages=10).get("Messages", [])
        if not msgs:
            print(f"vuelta {vuelta}: cola vacía")
            break
        fallidos = {f["itemIdentifier"] for f in manejar(
            {"Records": [{"messageId": m["MessageId"], "body": m["Body"]} for m in msgs]})["batchItemFailures"]}
        for m in msgs:  # borra los que no fallaron; los demás vuelven a ser visibles
            if m["MessageId"] not in fallidos:
                sqs.delete_message(QueueUrl=cola, ReceiptHandle=m["ReceiptHandle"])
        print(f"vuelta {vuelta}: recibidos {sorted(json.loads(m['Body'])['ticket_id'] for m in msgs)}, "
              f"vuelven a la cola {len(fallidos)}")

    print("leídos:", sorted(leidos))
    print("en la DLQ:", [json.loads(m["Body"]) for m in sqs.receive_message(QueueUrl=dlq, MaxNumberOfMessages=10).get("Messages", [])])
```

```bash
uv run --no-project --with "moto[sqs]==5.*" --with boto3 python lote.py
uv run --no-project --with "moto[sqs]==5.*" --with boto3 python lote.py sin-parcial
```

```text
vuelta 1: recibidos [1, 2, 3, 4, 5], vuelven a la cola 1
vuelta 2: recibidos [3], vuelven a la cola 1
vuelta 3: recibidos [3], vuelven a la cola 1
vuelta 4: cola vacía
leídos: [1, 2, 4, 5]
en la DLQ: [{'ticket_id': 3}]
```

Y sin *partial batch response*:

```text
vuelta 1: recibidos [1, 2, 3, 4, 5], vuelven a la cola 5
vuelta 2: recibidos [1, 2, 3, 4, 5], vuelven a la cola 5
vuelta 3: recibidos [1, 2, 3, 4, 5], vuelven a la cola 5
vuelta 4: cola vacía
leídos: [1, 1, 1, 2, 2, 2, 4, 4, 4, 5, 5, 5]
en la DLQ: [{'ticket_id': 1}, {'ticket_id': 2}, {'ticket_id': 3}, {'ticket_id': 4}, {'ticket_id': 5}]
```

Lo que tienes que ver:

- **Con *partial batch response***, la Lambda devuelve solo el mensaje que falló (`batchItemFailures`) y AWS borra los demás. El ticket 3 se reintenta dos veces más y, a la tercera entrega (`maxReceiveCount = 3`), va a la DLQ. Los otros cuatro se leen **una** vez.
- **Sin ella**, un fallo devuelve el lote entero: los cuatro tickets buenos se leen **tres veces** (tres OCR y tres llamadas a la IA pagadas cada uno) y, al final, **todos** acaban en la DLQ, mezclados con el único que de verdad fallaba.
- En AWS, la opción se llama `ReportBatchItemFailures` y está en el *event source mapping* (§4). El *handler* de *Gastos* devuelve exactamente ese diccionario.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `IColaDeTickets` y sus dos *adapters* | Cambiar quién lee los tickets sin tocar los *use cases* | Un `if settings…` dentro del dominio, o dos versiones del *pipeline* |
| Solo el id en el mensaje | Nada personal en SQS, la DLQ ni sus *logs* | Importes y comercios guardados 14 días en una DLQ que nadie mira |
| La API de la Lambda (reclamar y entregar) | La Lambda lee sin permisos sobre los datos | Un rol de Lambda con acceso a Aurora y a S3: una función comprometida llega a todo |
| Firma HMAC con ventana de 5 minutos | Solo la Lambda llama a esas dos vistas | Cualquiera puede marcar tickets como leídos con datos inventados |
| `@interno` en Caddy | La Lambda llega a Django sin pasar por Vercel | 403 a cada `reclamar`: ningún ticket se lee |
| Reclamar y entregar idempotentes | Una entrega repetida no crea otro gasto | SQS entrega dos veces y el hogar ve el mismo gasto duplicado |
| *Partial batch response* | Solo el mensaje que falla vuelve a la cola | Los buenos se leen otra vez (OCR e IA pagados dos veces) |
| *Visibility timeout* = 6 × el de la Lambda + la ventana del lote | Un mensaje que aún se está leyendo no lo coge otra instancia | Dos Lambdas leyendo el mismo ticket a la vez |
| DLQ + alarma + SNS (*Simple Notification Service*) | Te enteras de los tickets que no se pueden leer | Fallan en silencio para siempre |
| `maximum_concurrency = 2` | Como mucho dos Lambdas a la vez | Un pico de 50 tickets lanza 50 Lambdas y agota la cuota de la IA |
| Imagen propia con Tesseract (ECR, *Elastic Container Registry*) | El mismo OCR que el *worker*, en Lambda | Los *runtimes* gestionados de Python no traen Tesseract |

### Dónde encaja en Gastos

- **Antes**: el módulo 86 (AWS). La subida y el *pipeline* de los tickets, los de los módulos 74 y 88.
- **En el *backend***: el puerto `tickets/application/ports/i_cola_de_tickets.py` y sus dos *adapters* en `tickets/infrastructure/messaging/`; el puerto `i_api_de_tickets.py` (la app vista desde la Lambda) y su *adapter* HTTP en `tickets/infrastructure/remoto/`; tres *use cases* (`ReclamarParaLeer`, `EntregarLectura` y `LeerTicketEnRemoto`) que comparten con el de Celery el `AplicadorDeLectura`; las dos vistas firmadas; el *handler* en `tickets/infrastructure/lambda_/`; los ajustes `config/settings/lambda_.py`; y la firma en `core/infrastructure/security/firma_de_peticiones.py`.
- **En la infraestructura**: la etapa `lambda` del `Dockerfile`, `infra/terraform/tickets.tf`, la ruta `@interno` del `Caddyfile` y, en los *workflows* del 86, la imagen a ECR y `update-function-code`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué la Lambda no lee el ticket de la base de datos directamente, si sería más simple?</summary>

Porque entonces su rol necesitaría `rds-db:connect` y permisos sobre S3: una Lambda comprometida (una dependencia del OCR con una vulnerabilidad, por ejemplo) llegaría a todos los datos. Así, su rol solo puede leer su cola, sus *logs* y sus dos secretos. Lo que necesita se lo da la API, ticket a ticket, y la URL del archivo caduca en 5 minutos. Es el mínimo privilegio aplicado a un servicio.
</details>

<details>
<summary>2. SQS entrega el mismo mensaje dos veces. ¿Qué pasa con el gasto del ticket?</summary>

Nada: las dos entregas reclaman el ticket (la segunda lo encuentra en `procesando` o ya terminado) y, al entregar, el `AplicadorDeLectura` bloquea el ticket y solo apunta el gasto si sigue en `procesando`. La segunda entrega devuelve "omitido". Por eso SQS estándar (no FIFO) basta: no hace falta "exactamente una vez" si la operación es idempotente.
</details>

<details>
<summary>3. Un lote de 5 mensajes y falla uno. ¿Qué devuelve el <i>handler</i> y qué hace AWS?</summary>

Devuelve `{"batchItemFailures": [{"itemIdentifier": "<id del que falló>"}]}`. Con `ReportBatchItemFailures` en el *event source mapping*, AWS borra los cuatro buenos de la cola y deja que el malo vuelva a ser visible cuando caduque su *visibility timeout*. A la tercera entrega fallida, la *redrive policy* lo manda a la DLQ.
</details>

<details>
<summary>4. ¿Por qué el <i>visibility timeout</i> de la cola es 6 veces el <i>timeout</i> de la Lambda?</summary>

Mientras la Lambda lee un mensaje, SQS lo oculta durante el *visibility timeout*. Si fuera más corto que lo que puede durar la invocación (el lote entero, hasta 5 tickets seguidos), el mensaje volvería a ser visible a mitad de lectura y otra instancia lo cogería: dos lecturas del mismo ticket a la vez. AWS recomienda 6 veces el *timeout* de la función más la ventana del lote (`maximum_batching_window_in_seconds`), y no solo un poco más, porque el reloj del *visibility timeout* empieza cuando el *event source mapping* recibe el lote, no cuando arranca la función: el lote puede esperar a que se llene (`maximum_batching_window_in_seconds`) y, si la función está limitada (*throttled*, por ejemplo por `maximum_concurrency`), Lambda reintenta la invocación con los mismos mensajes. Ese tiempo también cuenta. El precio: un mensaje que falla tarda esos 12 minutos (6 × 120 s + 5 s, 725 s) en volver (§4, *Un ticket que falla, minuto a minuto*).
</details>

> **Ahora sí, el detalle.** El puerto y sus *adapters* (§1), los *use cases* y la API de la Lambda (§2), la Lambda: su imagen, su *handler* y sus ajustes (§3), la infraestructura en Terraform (§4) y cómo se despliega y se comprueba (§5).

---

## 1. El puerto y sus dos *adapters*

```python
# tickets/application/ports/i_cola_de_tickets.py — quién procesa los tickets subidos (módulo 86b)
from abc import ABC, abstractmethod


class IColaDeTickets(ABC):
    """Encolar un ticket para que alguien lo lea. Dos adapters, elegidos por configuración (TICKETS_COLA): la tarea de
    Celery de siempre (el worker con Tesseract, en la misma máquina) o una cola SQS que lee una Lambda. Solo el id:
    en la cola no viaja nada del ticket."""

    @abstractmethod
    def encolar(self, ticket_id: int) -> None: ...
```

```python
# tickets/infrastructure/messaging/cola_de_tickets_sqs.py — IColaDeTickets con SQS (módulo 86b)
import json
from functools import cache

import boto3
from django.conf import settings

from tickets.application.ports.i_cola_de_tickets import IColaDeTickets


@cache
def _sqs():
    return boto3.client("sqs", region_name=settings.AWS_REGION)  # las credenciales: el rol de la EC2


class ColaDeTicketsSqs(IColaDeTickets):
    """Una cola SQS que lee una Lambda (módulo 86b). En el mensaje, solo el id: nada del ticket (ni nombres, ni
    importes) queda en la cola, en la DLQ ni en sus logs. Lo demás lo pide la Lambda a la API, firmado."""

    def encolar(self, ticket_id: int) -> None:
        _sqs().send_message(QueueUrl=settings.TICKETS_SQS_URL, MessageBody=json.dumps({"ticket_id": ticket_id}))
```

```python
# tickets/infrastructure/messaging/cola_de_tickets_celery.py — IColaDeTickets con Celery (módulos 74 y 86b)
from celery import current_app

from tickets.application.ports.i_cola_de_tickets import IColaDeTickets

PROCESAR_TICKET = "tickets.tasks.procesar_ticket"


class ColaDeTicketsCelery(IColaDeTickets):
    """La tarea de siempre, en la cola "ocr" de RabbitMQ: la lee el worker con Tesseract de la misma máquina."""

    def encolar(self, ticket_id: int) -> None:
        # La tarea, por su nombre (el de name=, módulo 87): messaging no importa tasks/, que está por encima
        current_app.tasks[PROCESAR_TICKET].delay(ticket_id)
```

```python
# tickets/infrastructure/container.py (extracto) — quién lee los tickets
def cola_de_tickets() -> IColaDeTickets:
    """Módulo 86b: quién lee los tickets subidos. TICKETS_COLA = "celery" (el worker con Tesseract) o "sqs" (la
    Lambda). Lo único que cambia entre las dos: este adapter. Los use cases no lo saben."""
    return ColaDeTicketsSqs() if settings.TICKETS_COLA == "sqs" else ColaDeTicketsCelery()
```

Las tres variables, en los ajustes, con valores por defecto: sin configurar, los tickets los sigue leyendo Celery, como en el 88b.

```python
# backend/config/settings/base.py (extracto: tras TICKETS_TAMANO_MAXIMO)
# Módulo 86b: quién lee los tickets. "celery" (el worker con Tesseract de la misma máquina) o "sqs" (una cola SQS que
# lee una Lambda, que devuelve lo leído a la API firmando con TICKETS_LAMBDA_SECRETO)
TICKETS_COLA = env("TICKETS_COLA", default="celery")
TICKETS_SQS_URL = env("TICKETS_SQS_URL", default="")
TICKETS_LAMBDA_SECRETO = env("TICKETS_LAMBDA_SECRETO", default="")  # sin él, la API de la Lambda no deja entrar a nadie
```

- **`boto3` sin claves**: en la EC2, las credenciales son las del rol de la máquina, que puede `sqs:SendMessage` en las dos colas y nada más (`iam.tf`, §4).
- **`@cache` en el cliente**: se crea una vez por proceso (crear un cliente de boto3 cuesta decenas de milisegundos).
- **La tarea de Celery, por su nombre**: `messaging` está por debajo de `tasks` en las capas de import-linter (módulo 87), así que no la importa; la pide a Celery por el `name=` con el que se registró.

Quien llama a `encolar` es el publicador de eventos de los tickets (módulo 88b): el *use case* que sube un ticket publica `TicketPendienteEvent`, y el publicador lo convierte en un `encolar` en la cola que le da el *container*. Respecto al del 88b, pierde su `_encolar` (lo hace `ColaDeTicketsCelery`) y recibe la cola en el constructor:

```diff
diff --git a/backend/tickets/infrastructure/messaging/publicador_eventos_django.py b/backend/tickets/infrastructure/messaging/publicador_eventos_django.py
--- a/backend/tickets/infrastructure/messaging/publicador_eventos_django.py
+++ b/backend/tickets/infrastructure/messaging/publicador_eventos_django.py
@@ -2,25 +2,17 @@
 #
 # Cada use case publica un hecho y aquí se decide qué significa. Todo con on_commit: si la transacción se deshace,
 # ni se encola la tarea ni se avisa; y el worker nunca lee un ticket que aún no está guardado.
-from celery import current_app
 from django.core.files.storage import default_storage
 from django.db import transaction
 
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
+from tickets.application.ports.i_cola_de_tickets import IColaDeTickets
 from tickets.domain.events.ticket_borrado_event import TicketBorradoEvent
 from tickets.domain.events.ticket_pendiente_event import TicketPendienteEvent
 from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
 from tickets.infrastructure.database.models.ticket_model import Ticket as TicketModel
 from tickets.infrastructure.signals import tickets_signals
 
-PROCESAR_TICKET = "tickets.tasks.procesar_ticket"
-
-
-def _encolar(ticket_id: int) -> None:
-    # La tarea, por su nombre (el de name=, módulo 87): el publicador no importa tasks/, que está por encima
-    # (tasks → container → messaging)
-    current_app.tasks[PROCESAR_TICKET].delay(ticket_id)
-
 
 def _avisar_terminado(ticket_id: int) -> None:
     ticket = TicketModel.objects.select_related("hogar", "subido_por").get(pk=ticket_id)
@@ -28,11 +20,14 @@ def _avisar_terminado(ticket_id: int) -> None:
 
 
 class PublicadorEventosDjango(IPublicadorEventos):
+    def __init__(self, cola: IColaDeTickets):
+        self.cola = cola  # módulo 86b: Celery o SQS, la que elija el container
+
     def publicar(self, *eventos: object) -> None:
         for evento in eventos:
             match evento:
                 case TicketPendienteEvent(ticket_id=pk):
-                    transaction.on_commit(lambda pk=pk: _encolar(pk))
+                    transaction.on_commit(lambda pk=pk: self.cola.encolar(pk))
                 case TicketTerminadoEvent(ticket_id=pk):
                     transaction.on_commit(lambda pk=pk: _avisar_terminado(pk))
                 case TicketBorradoEvent(archivo=nombre):
```

`PROCESAR_TICKET` se va del publicador a `cola_de_tickets_celery.py`, y la tarea de Celery, que la usa como su `name=`, cambia su `import` (si no, al arrancar el *worker*, un `ImportError`):

```diff
diff --git a/backend/tickets/infrastructure/tasks/procesar_ticket_task.py b/backend/tickets/infrastructure/tasks/procesar_ticket_task.py
--- a/backend/tickets/infrastructure/tasks/procesar_ticket_task.py
+++ b/backend/tickets/infrastructure/tasks/procesar_ticket_task.py
@@ -11,7 +11,7 @@ from tickets.domain.enums.estado_ticket import EstadoTicket
 from tickets.infrastructure import container
 from tickets.infrastructure.ia.configuracion_ia_exception import ConfiguracionIAException
 from tickets.infrastructure.ia.transitorio_ia_exception import TransitorioIAException
-from tickets.infrastructure.messaging.publicador_eventos_django import PROCESAR_TICKET
+from tickets.infrastructure.messaging.cola_de_tickets_celery import PROCESAR_TICKET
 
 logger = logging.getLogger(__name__)
 
```

```python
# tickets/infrastructure/container.py (extracto) — los use cases que publican eventos reciben la cola elegida
def _transaccion_y_eventos() -> dict:
    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango(cola_de_tickets())}
```

- **Con `on_commit`**: el mensaje sale cuando se confirma la transacción de la subida. La Lambda nunca reclama un ticket que aún no está guardado, y si la subida se deshace no hay mensaje.
- **El publicador no sabe qué cola es**: la recibe en el constructor. Por eso el *use case* de la subida es el mismo con Celery y con SQS.

## 2. Los *use cases* y la API de la Lambda

La Lambda parte el *pipeline* del módulo 74 en tres pasos. Los dos que escriben (reclamar y entregar) están en la app; el que lee, en la Lambda.

```python
# tickets/application/reclamar_para_leer_use_case/reclamar_para_leer_use_case.py (módulo 86b)
from tickets.application.ports.i_gastos import IGastos
from tickets.application.reclamar_para_leer_use_case.dtos.reclamar_para_leer_input_dto import ReclamarParaLeerInputDTO
from tickets.application.reclamar_para_leer_use_case.i_reclamar_para_leer_use_case import IReclamarParaLeerUseCase
from tickets.domain.read_models.ticket_para_leer import TicketParaLeer
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository


class ReclamarParaLeerUseCase(IReclamarParaLeerUseCase):
    """La primera mitad del pipeline cuando lee la Lambda: el ticket pasa a `procesando` (como en el worker) y se le da
    lo que necesita para leerlo sin tocar la base de datos. Idempotente: el mismo reclamar que usa Celery, que admite
    un ticket ya en `procesando` (un reintento). Lo pide un proceso firmado, sin persona: no exige rol."""

    def __init__(self, *, tickets: ITicketCommandRepository, gastos: IGastos):
        self.tickets, self.gastos = tickets, gastos

    def ejecutar(self, entrada: ReclamarParaLeerInputDTO) -> TicketParaLeer | None:
        ticket = self.tickets.reclamar(entrada.ticket_id)
        if ticket is None:
            return None  # ya terminado, o borrado: nada que hacer
        return TicketParaLeer(
            ticket_id=ticket.id,
            tipo_archivo=ticket.tipo_archivo,
            url_archivo=self.tickets.url_del_archivo(ticket),
            texto=ticket.texto_ocr if ticket.texto_reutilizable else "",
            categorias=tuple(self.gastos.nombres_de_categorias(ticket.hogar_id)),
        )
```

```python
# tickets/application/entregar_lectura_use_case/entregar_lectura_use_case.py (módulo 86b)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from tickets.application.entregar_lectura_use_case.dtos.entregar_lectura_input_dto import EntregarLecturaInputDTO
from tickets.application.entregar_lectura_use_case.i_entregar_lectura_use_case import IEntregarLecturaUseCase
from tickets.application.ports.i_gastos import IGastos
from tickets.application.shared.aplicador_de_lectura import AplicadorDeLectura
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository


class EntregarLecturaUseCase(IEntregarLecturaUseCase):
    """La segunda mitad del pipeline cuando lee la Lambda: lo que ella leyó termina igual que en el worker
    (AplicadorDeLectura). Idempotente: SQS entrega "al menos una vez" y una entrega repetida no crea otro gasto.
    Lo pide un proceso firmado, sin persona: no exige rol."""

    def __init__(
        self,
        *,
        tickets: ITicketCommandRepository,
        gastos: IGastos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        umbral_confianza: float,
    ):
        self.tickets = tickets
        self.aplicador = AplicadorDeLectura(
            tickets=tickets, gastos=gastos, eventos=eventos, uow=uow, reloj=reloj, umbral_confianza=umbral_confianza
        )

    def ejecutar(self, entrada: EntregarLecturaInputDTO) -> EstadoTicket | None:
        """El estado final, o None si ya estaba terminado. Lo de una entrega repetida lo resuelve el aplicador: con
        datos, bloquea el ticket y solo sigue si está en `procesando`; sin datos, solo cambia uno sin terminar."""
        if entrada.texto:
            self.tickets.guardar_texto(entrada.ticket_id, entrada.texto)  # un reprocesado sin OCR lo aprovecha
        if entrada.fallo:
            return self.aplicador.sin_datos(entrada.ticket_id, EstadoTicket.ERROR, entrada.fallo)
        if entrada.ilegible:
            return self.aplicador.sin_datos(entrada.ticket_id, EstadoTicket.REVISAR, entrada.ilegible)
        return self.aplicador.con_datos(entrada.ticket_id, entrada.datos)  # TicketNoEncontradoException si ya no está
```

- **El mismo `reclamar` que usa el *worker* de Celery**: admite un ticket ya en `procesando` (un reintento) y devuelve `None` si ya terminó o lo borraron.
- **La URL del archivo** (`url_del_archivo`) es `archivo.url`: en producción, S3 la firma y caduca a los 300 s (`querystring_expire`, módulo 83). La Lambda descarga **ese** archivo, durante 5 minutos, sin ningún permiso sobre el *bucket*.
- **`AplicadorDeLectura`** (`tickets/application/shared/`) es el final del *pipeline*: apuntar el gasto o dejar el ticket para revisar, con la transacción, el bloqueo y los eventos. Lo usan `ProcesarTicketUseCase` (Celery) y `EntregarLecturaUseCase` (la Lambda): el final del *pipeline* es **uno**, se lea donde se lea.
- **Sin rol de persona**: los llama un proceso firmado, no un usuario. La autorización es la firma (abajo).

La idempotencia de la entrega está en `AplicadorDeLectura` y en un método del repositorio:

```python
# tickets/application/shared/aplicador_de_lectura.py — el último paso del pipeline, el que escribe (módulos 74, 88 y 86b)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.vo.actor import Actor
from tickets.application.ports.i_gastos import IGastos
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository
from tickets.domain.services.motivos_de_revision import motivos_de_revision
from tickets.domain.vo.datos_ticket import DatosTicket


class AplicadorDeLectura:
    """Lo leído (o que no se pudo leer) se convierte en el estado del ticket y, si hay total, en su gasto.

    Lo comparten el pipeline de Celery (ProcesarTicketUseCase, todo en el worker) y la Lambda (EntregarLecturaUseCase,
    que recibe lo que ella leyó): las dos lecturas terminan igual. Con el ticket bloqueado y solo si sigue en
    `procesando`: una entrega duplicada (Celery con acks_late, SQS "al menos una vez") no crea otro gasto."""

    def __init__(
        self,
        *,
        tickets: ITicketCommandRepository,
        gastos: IGastos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        umbral_confianza: float,
    ):
        self.tickets, self.gastos, self.eventos = tickets, gastos, eventos
        self.uow, self.reloj, self.umbral = uow, reloj, umbral_confianza

    def sin_datos(self, ticket_id: int, estado: EstadoTicket, mensaje: str) -> EstadoTicket | None:
        """`revisar` (la IA no sacó nada útil: lo completará la persona) o `error` (reprocesable)."""
        with self.uow:
            if not self.tickets.terminar_sin_gasto(ticket_id, estado, mensaje[:1000], self.reloj.ahora()):
                return None  # ya estaba terminado
            self.eventos.publicar(TicketTerminadoEvent(ticket_id))
        return estado

    def con_datos(self, ticket_id: int, datos: DatosTicket) -> EstadoTicket:
        with self.uow:
            ticket = self.tickets.bloquear(ticket_id)
            if ticket.estado != EstadoTicket.PROCESANDO:
                return ticket.estado  # otro worker (u otra entrega) ya lo terminó
            motivos = motivos_de_revision(datos, hoy=self.reloj.hoy(), umbral=self.umbral)
            gasto = None
            if datos.total is not None:  # sin total no hay gasto: lo completará la persona al confirmar
                gasto = self.gastos.apuntar(
                    hogar_id=ticket.hogar_id,
                    actor=Actor.sistema(en_nombre_de=ticket.subido_por_id),  # el gasto, a nombre de quien lo subió
                    cuenta_id=ticket.cuenta_id,
                    fecha=datos.fecha or self.reloj.hoy(),
                    total=datos.total,
                    concepto=datos.comercio or "Ticket",
                    comercio=datos.comercio,
                    nif=datos.nif,
                    categoria_sugerida=datos.categoria,
                    revisado=not motivos,
                )
            ticket.aplicar(datos, motivos, gasto, self.reloj.ahora())
            self.tickets.guardar(ticket)
            self.eventos.publicar(TicketTerminadoEvent(ticket.id))
        return ticket.estado
```

Es el final del *pipeline* que el 88b tenía dentro de `ProcesarTicketUseCase`, sacado a una clase para que lo compartan los dos *use cases*. `ProcesarTicketUseCase` crea su aplicador en el constructor, termina con `aplicador.sin_datos` o `aplicador.con_datos`, y los `import` que solo usaba ese final (`Actor`, `TicketTerminadoEvent`, `motivos_de_revision`) se van con él:

```diff
diff --git a/backend/tickets/application/procesar_ticket_use_case/procesar_ticket_use_case.py b/backend/tickets/application/procesar_ticket_use_case/procesar_ticket_use_case.py
--- a/backend/tickets/application/procesar_ticket_use_case/procesar_ticket_use_case.py
+++ b/backend/tickets/application/procesar_ticket_use_case/procesar_ticket_use_case.py
@@ -2,18 +2,16 @@
 from core.application.ports.i_publicador_eventos import IPublicadorEventos
 from core.application.ports.i_reloj import IReloj
 from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
-from core.domain.vo.actor import Actor
 from tickets.application.ports.i_extractor_de_datos import IExtractorDeDatos
 from tickets.application.ports.i_gastos import IGastos
 from tickets.application.ports.i_lector_de_tickets import ILectorDeTickets
 from tickets.application.procesar_ticket_use_case.dtos.procesar_ticket_input_dto import ProcesarTicketInputDTO
 from tickets.application.procesar_ticket_use_case.i_procesar_ticket_use_case import IProcesarTicketUseCase
+from tickets.application.shared.aplicador_de_lectura import AplicadorDeLectura
 from tickets.domain.bo.ticket import Ticket
 from tickets.domain.enums.estado_ticket import EstadoTicket
-from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
 from tickets.domain.exceptions.datos_ilegibles_exception import DatosIlegiblesException
 from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository
-from tickets.domain.services.motivos_de_revision import motivos_de_revision
 
 
 class ProcesarTicketUseCase(IProcesarTicketUseCase):
@@ -38,7 +36,9 @@ class ProcesarTicketUseCase(IProcesarTicketUseCase):
         umbral_confianza: float,
     ):
         self.tickets, self.lector, self.extractor, self.gastos = tickets, lector, extractor, gastos
-        self.eventos, self.uow, self.reloj, self.umbral = eventos, uow, reloj, umbral_confianza
+        self.aplicador = AplicadorDeLectura(
+            tickets=tickets, gastos=gastos, eventos=eventos, uow=uow, reloj=reloj, umbral_confianza=umbral_confianza
+        )
 
     def _leer(self, ticket: Ticket) -> tuple[str, bytes | None]:
         """El texto (el de un intento anterior, si sirvió) y la imagen solo si el OCR no ha leído nada útil."""
@@ -58,32 +58,6 @@ class ProcesarTicketUseCase(IProcesarTicketUseCase):
         try:
             datos = self.extractor.extraer(texto, self.gastos.nombres_de_categorias(ticket.hogar_id), imagen)
         except DatosIlegiblesException as e:  # reintentar no lo arreglará: que lo complete la persona
-            with self.uow:
-                if self.tickets.terminar_sin_gasto(
-                    ticket_id, EstadoTicket.REVISAR, str(e.mensaje)[:1000], self.reloj.ahora()
-                ):
-                    self.eventos.publicar(TicketTerminadoEvent(ticket_id))
+            self.aplicador.sin_datos(ticket_id, EstadoTicket.REVISAR, str(e.mensaje))
             return EstadoTicket.REVISAR
-        with self.uow:
-            ticket = self.tickets.bloquear(ticket_id)
-            if ticket.estado != EstadoTicket.PROCESANDO:
-                return ticket.estado  # otro worker ya lo terminó
-            motivos = motivos_de_revision(datos, hoy=self.reloj.hoy(), umbral=self.umbral)
-            gasto = None
-            if datos.total is not None:  # sin total no hay gasto: lo completará la persona al confirmar
-                gasto = self.gastos.apuntar(
-                    hogar_id=ticket.hogar_id,
-                    actor=Actor.sistema(en_nombre_de=ticket.subido_por_id),  # el gasto, a nombre de quien lo subió
-                    cuenta_id=ticket.cuenta_id,
-                    fecha=datos.fecha or self.reloj.hoy(),
-                    total=datos.total,
-                    concepto=datos.comercio or "Ticket",
-                    comercio=datos.comercio,
-                    nif=datos.nif,
-                    categoria_sugerida=datos.categoria,
-                    revisado=not motivos,
-                )
-            ticket.aplicar(datos, motivos, gasto, self.reloj.ahora())
-            self.tickets.guardar(ticket)
-            self.eventos.publicar(TicketTerminadoEvent(ticket.id))
-        return ticket.estado
+        return self.aplicador.con_datos(ticket_id, datos)
```

Y el método del repositorio:

```python
# tickets/infrastructure/database/repositories/ticket_command_repository_orm.py (extracto)
class TicketCommandRepositoryORM(ITicketCommandRepository):
    def terminar_sin_gasto(self, ticket_id: int, estado: EstadoTicket, mensaje: str, ahora) -> bool:
        return bool(
            TicketModel.objects.filter(pk=ticket_id, estado__in=SIN_TERMINAR).update(
                estado=estado, error=mensaje, procesado_en=ahora
            )
        )

    def url_del_archivo(self, ticket: Ticket) -> str:
        # En producción, S3 con querystring_auth: firmada y con caducidad (querystring_expire, 5 min)
        return TicketModel.objects.get(pk=ticket.id).archivo.url
```

- **Con datos, el ticket bloqueado y solo si sigue en `procesando`** (`if ticket.estado != EstadoTicket.PROCESANDO: return ticket.estado`): una segunda entrega del mismo mensaje espera al bloqueo de la primera, encuentra el ticket ya terminado y no apunta otro gasto.
- **Sin datos, un `UPDATE` con condición** (`filter(estado__in=SIN_TERMINAR)`, es decir, `pendiente` o `procesando`): si el ticket ya estaba terminado, cambia 0 filas, `sin_datos` devuelve `None` y la vista contesta `"omitido"`.

Las dos vistas:

```python
# tickets/infrastructure/api/v1/views/lectura_remota_views.py — la API de la Lambda de los tickets (módulo 86b)
"""Dos vistas, solo para la Lambda: sin sesión ni JWT, con la petición firmada (PeticionFirmada). La Lambda no tiene
permisos sobre la base de datos ni sobre S3: todo lo que necesita se lo da esta API, y lo que lee se lo devuelve."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.infrastructure.api.permissions.peticion_firmada import PeticionFirmada
from tickets.application.entregar_lectura_use_case.dtos.entregar_lectura_input_dto import EntregarLecturaInputDTO
from tickets.application.reclamar_para_leer_use_case.dtos.reclamar_para_leer_input_dto import ReclamarParaLeerInputDTO
from tickets.domain.exceptions.ticket_no_encontrado_exception import TicketNoEncontradoException
from tickets.infrastructure import container
from tickets.infrastructure.api.v1.serializers.entregar_lectura_serializer import EntregarLecturaSerializer
from tickets.infrastructure.ia.extractor_ia import a_datos


class _DeLaLambda(APIView):
    authentication_classes: list = []  # ni sesión ni JWT (ni CSRF, que va con la sesión): la firma
    permission_classes = [PeticionFirmada]
    secreto_ajuste = "TICKETS_LAMBDA_SECRETO"
    throttle_classes: list = []  # la limita maximum_concurrency del event source mapping (tickets.tf), no un usuario
    schema = None  # fuera del OpenAPI público


class ReclamarParaLeerView(_DeLaLambda):
    def post(self, request, ticket_id: int, **ruta):  # ruta: la versión de la URL (v1)
        ticket = container.reclamar_para_leer().ejecutar(ReclamarParaLeerInputDTO(ticket_id))
        if ticket is None:
            return Response(status=status.HTTP_204_NO_CONTENT)  # nada que hacer: la Lambda da el mensaje por bueno
        return Response(
            {
                "ticket_id": ticket.ticket_id,
                "tipo_archivo": ticket.tipo_archivo,
                "url_archivo": ticket.url_archivo,
                "texto": ticket.texto,
                "categorias": list(ticket.categorias),
            }
        )


class EntregarLecturaView(_DeLaLambda):
    def post(self, request, ticket_id: int, **ruta):  # ruta: la versión de la URL (v1)
        s = EntregarLecturaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        entrada = EntregarLecturaInputDTO(
            ticket_id,
            d["texto"],
            datos=a_datos(d["datos"]) if d.get("datos") else None,  # lo validado, como la respuesta de la IA
            ilegible=d["ilegible"],
            fallo=d["fallo"],
        )
        try:
            estado = container.entregar_lectura().ejecutar(entrada)
        except TicketNoEncontradoException:
            estado = None  # lo borraron mientras se leía: nada que entregar, y no es un error de la Lambda
        return Response({"estado": estado or "omitido"})
```

Lo que valida `entregar`, y dónde se registran las dos rutas:

```python
# tickets/infrastructure/api/v1/serializers/entregar_lectura_serializer.py (módulo 86b)
from rest_framework import serializers

from tickets.infrastructure.ia.datos_ticket_serializer import DatosTicketSerializer


class EntregarLecturaSerializer(serializers.Serializer):
    """Lo que devuelve la Lambda. Viene firmado, pero es una entrada externa más: los datos se validan con el mismo
    serializer que la respuesta de la IA (que es de donde salen)."""

    texto = serializers.CharField(max_length=20_000, allow_blank=True, trim_whitespace=False)
    datos = DatosTicketSerializer(required=False)
    ilegible = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    fallo = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if sum(map(bool, (attrs.get("datos"), attrs["ilegible"], attrs["fallo"]))) != 1:
            raise serializers.ValidationError("Una lectura lleva datos, o ilegible, o fallo: exactamente uno.")
        return attrs
```

```python
# tickets/infrastructure/api/v1/urls.py (extracto) — las dos rutas de la Lambda
# Módulo 86b: solo para la Lambda que lee los tickets (peticiones firmadas)
urlpatterns = [
    *router.urls,
    path("interno/tickets/<int:ticket_id>/reclamar/", ReclamarParaLeerView.as_view(), name="ticket-reclamar"),
    path("interno/tickets/<int:ticket_id>/entregar/", EntregarLecturaView.as_view(), name="ticket-entregar"),
]
```

- **Exactamente uno** de `datos`, `ilegible` o `fallo`: es la regla de la entrega. Una entrega vacía, o con datos y fallo a la vez, es un 400.
- **Las rutas**, en el `urls.py` de la app, que el *router* principal (`config/api_v1.py`, módulo 87) monta en `/api/<version>/`: de ahí `/api/v1/interno/tickets/<id>/reclamar/`, lo que llama el *adapter* HTTP y lo que deja pasar la ruta `@interno` de Caddy (abajo). Y de ahí también el `**ruta` de las vistas: recibe la versión.

La firma de las peticiones:

```python
# core/infrastructure/security/firma_de_peticiones.py — peticiones firmadas entre servicios (módulo 86b)
"""Una Lambda que llama a la API no es una persona: no tiene sesión ni JWT. Firma cada petición con un secreto que
comparte con la API (HMAC-SHA256), como un webhook (módulo 27).

Lo firmado: el momento, el método, la ruta y el cuerpo. Cambiar cualquiera rompe la firma. El momento acota la
repetición: una petición capturada solo vale VENTANA segundos (y además las operaciones son idempotentes).
Cabeceras: X-Firma-Momento (segundos desde 1970) y X-Firma (hex)."""

import hashlib
import hmac
import time

VENTANA = 300  # s: el reloj de la Lambda y el de la EC2 (los dos con NTP de AWS) no se separan tanto


def firmar(secreto: str, momento: int, metodo: str, ruta: str, cuerpo: bytes) -> str:
    mensaje = b"\n".join([str(momento).encode(), metodo.upper().encode(), ruta.encode(), cuerpo])
    return hmac.new(secreto.encode(), mensaje, hashlib.sha256).hexdigest()


def cabeceras(secreto: str, metodo: str, ruta: str, cuerpo: bytes, ahora: float | None = None) -> dict[str, str]:
    momento = int(ahora if ahora is not None else time.time())
    return {"X-Firma-Momento": str(momento), "X-Firma": firmar(secreto, momento, metodo, ruta, cuerpo)}


def es_valida(
    secreto: str, momento: str, firma: str, metodo: str, ruta: str, cuerpo: bytes, ahora: float | None = None
) -> bool:
    if not secreto or not momento.isdigit() or not firma:
        return False  # sin secreto configurado, nadie entra (mejor que todos)
    if abs((ahora if ahora is not None else time.time()) - int(momento)) > VENTANA:
        return False
    return hmac.compare_digest(firmar(secreto, int(momento), metodo, ruta, cuerpo), firma)  # en tiempo constante
```

```python
# core/infrastructure/api/permissions/peticion_firmada.py — solo peticiones firmadas con el secreto (módulo 86b)
from django.conf import settings
from rest_framework.permissions import BasePermission

from core.infrastructure.security.firma_de_peticiones import es_valida


class PeticionFirmada(BasePermission):
    """Para las vistas que llama otro servicio (la Lambda de los tickets): firma HMAC de la ruta y el cuerpo con
    `secreto_ajuste` (el nombre del ajuste que guarda el secreto). Sin firma válida, 403."""

    secreto_ajuste = "TICKETS_LAMBDA_SECRETO"

    def has_permission(self, request, view):
        secreto = getattr(settings, getattr(view, "secreto_ajuste", self.secreto_ajuste), "")
        return es_valida(
            secreto,
            request.headers.get("X-Firma-Momento", ""),
            request.headers.get("X-Firma", ""),
            request.method,
            request.get_full_path(),
            request.body,
        )
```

- **Lo firmado**: el momento, el método, la ruta **con su *query string*** y el cuerpo. Cambiar cualquiera rompe la firma, así que una firma de `reclamar` del ticket 7 no sirve para el ticket 8, ni para `entregar`.
- **La ventana de 5 minutos** acota la repetición de una petición capturada (y, de todas formas, las dos operaciones son idempotentes).
- **`hmac.compare_digest`**: comparar en tiempo constante, para no dar pistas por el tiempo de respuesta.
- **Sin secreto configurado, nadie entra** (`if not secreto … return False`): mejor eso que una API abierta porque falta una variable.
- **`authentication_classes = []`, `throttle_classes = []`, `schema = None`**: ni sesión, ni JWT, ni CSRF; la limita `maximum_concurrency` del *event source mapping* (§4), no un contador por usuario; y fuera del OpenAPI público.

Y para llegar a esas vistas, Caddy necesita una ruta que no exija el secreto de Vercel (la Lambda llama directa a `api.gastos…`):

```caddyfile
# infra/Caddyfile (extracto) — la ruta de la Lambda
	# Módulo 86b: lo que llama la Lambda de los tickets, que no pasa por Vercel. Directo a Django, que exige la firma
	# HMAC (PeticionFirmada): sin ella, 403. Antes que @vercel y @directo: un handle por petición, el primero que encaja
	@interno path /api/v1/interno/*
	handle @interno {
		reverse_proxy {args[0]}
	}
```

> 🔎 **Sin esta ruta, la Lambda recibe 403 en cada `reclamar`**: el resto de `/api/*` solo se acepta con el secreto de Vercel (módulo 86, §5). Probado con `caddy:2.10-alpine` y un Django de mentira: `/api/v1/interno/…` sin secreto llega a Django (200); `/api/v1/hogares/` sin secreto, 403. Y la contraprueba: sin `@interno`, la Lambda recibe 403.

## 3. La Lambda: imagen, *handler* y ajustes

```python
# tickets/infrastructure/lambda_/handler.py — adapter de entrada: un lote de mensajes de SQS (módulo 86b)
"""El punto de entrada de la Lambda (CMD de su imagen): tickets.infrastructure.lambda_.handler.manejar.

Como una tarea de Celery: traduce el mensaje a un input DTO, pide el use case al container y no tiene lógica de
negocio. Lo propio de SQS es el LOTE: con *partial batch response* (ReportBatchItemFailures en el event source
mapping) se devuelven solo los mensajes que fallaron, y solo esos vuelven a la cola. Sin ella, un fallo devolvería
el lote entero y los tickets ya leídos se leerían otra vez (idempotente, pero OCR e IA pagados dos veces).

El timeout de la función es del LOTE (hasta 5 tickets seguidos), y un timeout es un fallo de la invocación: vuelve
el lote entero, sin partial batch response. Por eso un ticket solo se empieza si queda tiempo para el peor caso
(la IA hasta IA_TIMEOUT); si no, vuelve a la cola sin leerse, como fallido."""

import json
import logging
import os

import django
from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.lambda_")
django.setup()  # una vez por instancia (el arranque en frío); las invocaciones siguientes lo reutilizan

from tickets.application.leer_ticket_en_remoto_use_case.dtos.leer_ticket_en_remoto_input_dto import (  # noqa: E402
    LeerTicketEnRemotoInputDTO,
)
from tickets.infrastructure import container  # noqa: E402
from tickets.infrastructure.ia.configuracion_ia_exception import ConfiguracionIAException  # noqa: E402

logger = logging.getLogger(__name__)


def _margen_ms() -> int:
    """El peor caso de un ticket: la IA hasta su timeout, más el OCR y las dos llamadas a la API."""
    return int((settings.IA_TIMEOUT + 15) * 1000)


def manejar(evento: dict, contexto=None) -> dict:
    fallidos = []
    registros = evento.get("Records", [])
    for i, registro in enumerate(registros):
        mensaje = registro["messageId"]
        if contexto is not None and contexto.get_remaining_time_in_millis() < _margen_ms():
            logger.warning("Sin tiempo para %s tickets más: vuelven a la cola sin leerse", len(registros) - i)
            fallidos.extend({"itemIdentifier": r["messageId"]} for r in registros[i:])
            break
        try:
            ticket_id = int(json.loads(registro["body"])["ticket_id"])
        except (ValueError, KeyError, TypeError):
            # Nunca va a funcionar: fallido, y tras maxReceiveCount entregas acaba en la DLQ (y su alarma avisa)
            logger.error("Mensaje sin ticket_id válido: %s", mensaje)  # el id del mensaje, nunca su cuerpo
            fallidos.append({"itemIdentifier": mensaje})
            continue
        try:
            try:
                resultado = container.leer_ticket_en_remoto().ejecutar(LeerTicketEnRemotoInputDTO(ticket_id))
            except ConfiguracionIAException as e:  # todos fallarían igual: a `error`, reprocesable (como en Celery)
                # Dentro del try de fuera: si esta entrega falla (la API caída), vuelve ESTE mensaje, no el lote
                resultado = container.api_de_tickets().entregar(ticket_id, texto="", fallo=str(e))
        except Exception:
            logger.exception("Ticket %s: fallo al leerlo (mensaje %s), vuelve a la cola", ticket_id, mensaje)
            fallidos.append({"itemIdentifier": mensaje})
            continue
        logger.info("Ticket %s leído: %s", ticket_id, resultado)
    return {"batchItemFailures": fallidos}
```

```python
# tickets/application/leer_ticket_en_remoto_use_case/leer_ticket_en_remoto_use_case.py (módulo 86b)
from tickets.application.leer_ticket_en_remoto_use_case.dtos.leer_ticket_en_remoto_input_dto import (
    LeerTicketEnRemotoInputDTO,
)
from tickets.application.leer_ticket_en_remoto_use_case.i_leer_ticket_en_remoto_use_case import (
    ILeerTicketEnRemotoUseCase,
)
from tickets.application.ports.i_api_de_tickets import IApiDeTickets
from tickets.application.ports.i_extractor_de_datos import IExtractorDeDatos
from tickets.application.ports.i_lector_de_tickets import ILectorDeTickets
from tickets.domain.exceptions.datos_ilegibles_exception import DatosIlegiblesException


class LeerTicketEnRemotoUseCase(ILeerTicketEnRemotoUseCase):
    """Lo que hace la Lambda con cada mensaje: reclamar, OCR, IA y entregar. Lo lento (y lo que pide memoria: el OCR)
    pasa aquí; lo que escribe, en la app. Los mismos lector y extractor que el worker de Celery.

    Los errores pasajeros (red, 429 de la IA, la API caída) se propagan: el handler marca el mensaje como fallido y
    SQS lo vuelve a entregar. Reclamar y entregar son idempotentes, así que repetir es seguro."""

    def __init__(self, *, api: IApiDeTickets, lector: ILectorDeTickets, extractor: IExtractorDeDatos):
        self.api, self.lector, self.extractor = api, lector, extractor

    def ejecutar(self, entrada: LeerTicketEnRemotoInputDTO) -> str:
        ticket = self.api.reclamar(entrada.ticket_id)
        if ticket is None:
            return "omitido"
        if ticket.texto:  # el de un intento anterior, que sirvió
            texto, imagen = ticket.texto, None
        else:
            lectura = self.lector.leer(self.api.descargar(ticket), ticket.tipo_archivo)
            texto, imagen = lectura.texto, None if lectura.es_util else lectura.imagen_png
        try:
            datos = self.extractor.extraer(texto, list(ticket.categorias), imagen)
        except DatosIlegiblesException as e:  # reintentar no lo arreglará: que lo complete la persona
            return self.api.entregar(ticket.ticket_id, texto=texto, ilegible=str(e.mensaje))
        return self.api.entregar(ticket.ticket_id, texto=texto, datos=datos)
```

```python
# tickets/application/ports/i_api_de_tickets.py — la app vista desde la Lambda (módulo 86b)
from abc import ABC, abstractmethod

from tickets.domain.read_models.ticket_para_leer import TicketParaLeer
from tickets.domain.vo.datos_ticket import DatosTicket


class IApiDeTickets(ABC):
    """La Lambda no toca la base de datos ni S3 con sus permisos: pide el ticket a la API, descarga el archivo por su
    URL firmada y le devuelve lo leído. Los errores de red o un 5xx se propagan: la cola volverá a entregar el
    mensaje."""

    @abstractmethod
    def reclamar(self, ticket_id: int) -> TicketParaLeer | None:
        """None si no hay nada que hacer (ya terminado, borrado): el mensaje se da por bueno."""

    @abstractmethod
    def descargar(self, ticket: TicketParaLeer) -> bytes: ...

    @abstractmethod
    def entregar(
        self, ticket_id: int, *, texto: str, datos: DatosTicket | None = None, ilegible: str = "", fallo: str = ""
    ) -> str:
        """Lo leído (datos), o por qué no se pudo (ilegible: a revisar; fallo: a error). Devuelve el estado final."""
```

```python
# tickets/infrastructure/remoto/api_de_tickets_http.py — IApiDeTickets por HTTP, firmado (módulo 86b)
import json

import httpx

from core.infrastructure.security.firma_de_peticiones import cabeceras
from tickets.application.ports.i_api_de_tickets import IApiDeTickets
from tickets.domain.read_models.ticket_para_leer import TicketParaLeer
from tickets.infrastructure.database.mappers.ticket_mapper import datos_a_json

TIEMPO = httpx.Timeout(20, connect=5)  # la API responde enseguida: lo lento (OCR, IA) es de la Lambda


class ApiDeTicketsHttp(IApiDeTickets):
    """La Lambda habla con la API como un webhook: cada petición, firmada (HMAC) con un secreto que comparten. Los
    4xx y 5xx se propagan (raise_for_status): el mensaje se marca como fallido y SQS lo vuelve a entregar."""

    def __init__(self, *, origen: str, secreto: str, cliente: httpx.Client | None = None):
        self.origen, self.secreto = origen.rstrip("/"), secreto
        self.http = cliente or httpx.Client(timeout=TIEMPO)

    def _post(self, ruta: str, cuerpo: dict) -> httpx.Response:
        datos = json.dumps(cuerpo, separators=(",", ":")).encode()
        firma = cabeceras(self.secreto, "POST", ruta, datos)
        r = self.http.post(self.origen + ruta, content=datos, headers={"Content-Type": "application/json", **firma})
        r.raise_for_status()
        return r

    def reclamar(self, ticket_id):
        r = self._post(f"/api/v1/interno/tickets/{ticket_id}/reclamar/", {})
        if r.status_code == 204:
            return None
        j = r.json()
        return TicketParaLeer(
            ticket_id=j["ticket_id"],
            tipo_archivo=j["tipo_archivo"],
            url_archivo=j["url_archivo"],
            texto=j["texto"],
            categorias=tuple(j["categorias"]),
        )

    def descargar(self, ticket):
        # La URL firmada de S3 ya lleva su permiso (y caduca en 5 min): sin credenciales ni cabeceras nuestras
        r = self.http.get(ticket.url_archivo)
        r.raise_for_status()
        return r.content

    def entregar(self, ticket_id, *, texto, datos=None, ilegible="", fallo=""):
        cuerpo = {"texto": texto, "ilegible": ilegible, "fallo": fallo}
        if datos is not None:
            cuerpo["datos"] = datos_a_json(datos)
        return self._post(f"/api/v1/interno/tickets/{ticket_id}/entregar/", cuerpo).json()["estado"]
```

```python
# tickets/infrastructure/container.py (extracto) — lo que corre en la Lambda
# …y lo que corre en la Lambda: sin base de datos, habla con la app por la API
def api_de_tickets() -> IApiDeTickets:
    return ApiDeTicketsHttp(origen=settings.TICKETS_API_URL, secreto=settings.TICKETS_LAMBDA_SECRETO)


def leer_ticket_en_remoto() -> ILeerTicketEnRemotoUseCase:
    return LeerTicketEnRemotoUseCase(api=api_de_tickets(), lector=LectorTesseract(), extractor=ExtractorIA())
```

- **`django.setup()` una vez por instancia**: el código de fuera de la función se ejecuta en el arranque en frío (*cold start*), y las invocaciones siguientes de esa instancia lo reutilizan. Lo mismo con el modelo de Tesseract y el cliente HTTP.
- **Los errores pasajeros se propagan** (la red, un 429 de la IA, la API caída): el *handler* marca el mensaje como fallido y SQS lo vuelve a entregar. **Los que no se arreglan reintentando** no se propagan: un ticket ilegible va a `revisar` (que lo complete la persona) y una IA sin configurar va a `error` (reprocesable cuando se arregle).
- **La entrega de ese `error` va dentro del `try` de fuera**: si la API también está caída, la excepción de `entregar` marca como fallido **ese** mensaje y el resto del lote sigue. Fuera del `try`, saldría del *handler* y Lambda daría por fallido el lote entero.
- **Antes de cada ticket, el tiempo que queda** (`contexto.get_remaining_time_in_millis()`): si es menos de `IA_TIMEOUT + 15` s, ese ticket y los que faltan vuelven como fallidos sin leerse. Así el *timeout* de 120 s (§4) no se lleva por delante los que ya se leyeron.
- **Un mensaje sin `ticket_id` válido** falla sin tocar nada y acaba en la DLQ. En el *log*, el id del mensaje, **nunca su cuerpo**.
- **Los mismos lector y extractor** que el *worker* de Celery (con el *circuit breaker* de la IA del módulo 74): la Lambda no duplica la lógica de leer un ticket, solo cambia de dónde saca el archivo y a dónde manda el resultado.

```python
# config/settings/lambda_.py (extracto) — los ajustes de la Lambda
"""Los ajustes de la Lambda que lee los tickets (módulo 86b): Django sin base de datos ni Redis.

La Lambda usa el MISMO código que el worker de Celery (el lector de Tesseract, el extractor de la IA y su circuit
breaker), que lee settings. Pero no toca la base de datos ni S3: lo que necesita se lo da la API. Así su rol de IAM
solo puede leer sus dos secretos de SSM, y una Lambda comprometida no llega a los datos."""

import os

# base.py exige estas; aquí no se usan (no hay sesiones, ni JWT, ni base de datos)
os.environ.setdefault("DJANGO_SECRET_KEY", "sin-uso-en-la-lambda")
os.environ.setdefault("DATABASE_URL", "sqlite://:memory:")

from core.infrastructure.secretos.parametros_ssm import parametros_de_ssm  # noqa: E402

from .base import *  # noqa: E402, F403
from .base import env  # noqa: E402

DEBUG = False
DATABASES = {}  # ni una consulta: si algo lo intentara, ImproperlyConfigured
# El circuit breaker de la IA cuenta los fallos en la caché: en memoria, por instancia de la Lambda (cada una tiene
# el suyo, como cada worker de Celery tendría el suyo si no compartieran Redis)
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

TICKETS_API_URL = env("TICKETS_API_URL", default="")  # el origen de la API: https://api.gastos.example.com
SSM_PREFIJO = env("SSM_PREFIJO", default="")  # /gastos/produccion
if SSM_PREFIJO:  # en AWS. En los tests, los ponen ellos
    globals().update(parametros_de_ssm(SSM_PREFIJO, ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"], region=AWS_REGION))  # noqa: F405
```

- **Sin base de datos** (`DATABASES = {}`): si algo intentara una consulta, `ImproperlyConfigured`. Es una garantía, no una convención.
- **Los secretos, de SSM al arrancar** (`parametros_de_ssm`): en las variables de entorno de la Lambda solo están el origen de la API y el prefijo. Las variables de una Lambda se ven en la consola y en `GetFunctionConfiguration`; los parámetros de SSM, solo con permiso para leerlos.
- **Un secreto que falta es un error al arrancar** la Lambda (en el arranque en frío), no en el primer ticket: `parametros_de_ssm` lanza si SSM no tiene alguno.

```python
# core/infrastructure/secretos/parametros_ssm.py (extracto) — los secretos, de SSM Parameter Store (módulo 86)
import boto3


def parametros_de_ssm(prefijo: str, nombres: list[str], *, region: str, cliente=None) -> dict[str, str]:
    """{nombre: valor} de /prefijo/NOMBRE. Uno que falte es un error al arrancar, no a la primera petición."""
    ssm = cliente or boto3.client("ssm", region_name=region)
    rutas = {f"{prefijo.rstrip('/')}/{n}": n for n in nombres}
    valores = {}
    lista = list(rutas)
    for i in range(0, len(lista), 10):  # GetParameters admite 10 nombres por llamada
        respuesta = ssm.get_parameters(Names=lista[i : i + 10], WithDecryption=True)
        if respuesta["InvalidParameters"]:
            raise RuntimeError(f"Faltan en SSM: {', '.join(respuesta['InvalidParameters'])}")
        valores |= {rutas[p["Name"]]: p["Value"] for p in respuesta["Parameters"]}
    return valores
```

La imagen, otra etapa del mismo `Dockerfile`:

```dockerfile
# backend/Dockerfile (extracto) — la imagen de la Lambda
############ Módulo 86b: la Lambda que lee los tickets (docker build --target lambda) ############
# Antes que la imagen final a propósito: sin --target, Docker construye la ÚLTIMA etapa, y esa es la de la web.
FROM builder AS builder-lambda
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev --group lambda

FROM python:3.13-slim AS lambda
# Solo el OCR: sin WeasyPrint (la Lambda no lo usa, y cada MB es arranque en frío)
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa libpq5 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Lambda monta el sistema de archivos de solo lectura salvo /tmp: las cachés y los temporales de Tesseract, ahí
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 XDG_CACHE_HOME=/tmp/.cache \
    DJANGO_SETTINGS_MODULE=config.settings.lambda_
COPY --from=builder-lambda /app/.venv /app/.venv
COPY . /app
# El Runtime Interface Client habla con la API de Lambda: así una imagen propia (Debian, con Tesseract) es una Lambda
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["tickets.infrastructure.lambda_.handler.manejar"]
```

- **Antes que la etapa final**, a propósito: sin `--target`, Docker construye la última, y esa tiene que seguir siendo la de la web.
- **Solo lo que usa la Lambda**: Tesseract en español y `libpq` (que necesita psycopg al importar Django), sin WeasyPrint. Cada MB de imagen es arranque en frío.
- **`awslambdaric`** (el *Runtime Interface Client*, en el grupo de dependencias `lambda`): es lo que convierte una imagen Debian cualquiera en una Lambda. Habla con la API de ejecución de Lambda, recibe los eventos y llama a `manejar`.
- **`XDG_CACHE_HOME=/tmp/.cache`**: en Lambda todo el sistema de archivos es de solo lectura salvo `/tmp`.
- 🔎 Construida en local (1,24 GB), el *handler* arranca con el sistema de archivos de solo lectura y Tesseract 5.5 lee en español.

## 4. La infraestructura: `tickets.tf`

```hcl
# infra/terraform/tickets.tf — la lectura de tickets en una Lambda detrás de SQS (módulo 86b), una por entorno
#
#   web (Django) ──SendMessage {"ticket_id"}──▶ cola ──lote──▶ Lambda (OCR + IA) ──HTTP firmado──▶ API
#                                                │ 3 entregas fallidas
#                                                ▼
#                                               DLQ ──alarma──▶ SNS (email)

locals {
  # El LOTE entero (hasta 5 tickets seguidos, unos 10 s cada uno). Cada ticket empieza solo si quedan IA_TIMEOUT + 15 s
  # (handler.py): si no, vuelve a la cola sin leerse, en vez de que un timeout devuelva también los ya leídos
  lambda_segundos = 120
  ventana_lote    = 5 # maximum_batching_window_in_seconds del event source mapping
}

resource "aws_sqs_queue" "tickets_dlq" {
  for_each                  = local.entornos
  name                      = "gastos-tickets-dlq-${each.key}"
  message_retention_seconds = 14 * 24 * 3600 # el máximo: tiempo para mirar qué pasó y devolverlos a la cola
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "tickets" {
  for_each = local.entornos
  name     = "gastos-tickets-${each.key}"
  # 6 × el timeout de la Lambda + la ventana del lote (lo que recomienda AWS): si no, un mensaje que aún se está
  # leyendo se vuelve visible y lo coge otra instancia (dos lecturas a la vez del mismo ticket). Es también lo que
  # tarda en volver un mensaje fallido: unos 12 minutos
  visibility_timeout_seconds = 6 * local.lambda_segundos + local.ventana_lote
  receive_wait_time_seconds  = 20 # long polling: menos peticiones vacías (cada una cuenta para el gratuito)
  message_retention_seconds  = 4 * 24 * 3600
  sqs_managed_sse_enabled    = true # cifrado en reposo, gestionado por SQS (sin coste ni clave que administrar)
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.tickets_dlq[each.key].arn
    # Tres entregas fallidas (una cada ~12 min) → DLQ y su alarma, a los ~36 min. El ticket sigue en "procesando":
    # lo reencola después el barrido de beat (módulo 74), que espera a que lleve una hora quieto
    maxReceiveCount = 3
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "tickets_dlq" {
  for_each  = local.entornos
  queue_url = aws_sqs_queue.tickets_dlq[each.key].id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.tickets[each.key].arn]
  })
}

# La imagen de la Lambda (docker build --target lambda): ECR, porque Lambda no lee de GHCR
resource "aws_ecr_repository" "lambda" {
  name                 = "gastos-lambda-tickets"
  image_tag_mutability = "IMMUTABLE" # sha-1a2b3c4 es siempre la misma imagen
  force_delete         = true
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "lambda" {
  repository = aws_ecr_repository.lambda.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Las 10 últimas: 500 MB gratis al mes en ECR"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}

# Lambda descarga la imagen con el permiso del repositorio (no con el de su rol)
data "aws_iam_policy_document" "ecr_lambda" {
  statement {
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:sourceArn"
      values   = ["arn:aws:lambda:${var.region}:${local.cuenta}:function:gastos-tickets-*"]
    }
  }
}

resource "aws_ecr_repository_policy" "lambda" {
  repository = aws_ecr_repository.lambda.name
  policy     = data.aws_iam_policy_document.ecr_lambda.json
}

resource "aws_cloudwatch_log_group" "tickets" {
  for_each          = local.entornos
  name              = "/aws/lambda/gastos-tickets-${each.key}"
  retention_in_days = 14 # sin esto, para siempre (y se paga por GB guardado)
}

data "aws_iam_policy_document" "lambda_asume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "tickets" {
  for_each           = local.entornos
  name               = "gastos-lambda-tickets-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.lambda_asume.json
}

# Nada de la base de datos ni de S3: lo que la Lambda necesita se lo da la API (y el archivo, una URL firmada)
data "aws_iam_policy_document" "tickets" {
  for_each = local.entornos
  statement {
    sid       = "SusLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.tickets[each.key].arn}:*"]
  }
  statement {
    sid       = "SuCola"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"]
    resources = [aws_sqs_queue.tickets[each.key].arn]
  }
  statement {
    sid     = "SusDosSecretos"
    actions = ["ssm:GetParameters"]
    resources = [for n in ["IA_API_KEY", "TICKETS_LAMBDA_SECRETO"] :
    "arn:aws:ssm:${var.region}:${local.cuenta}:parameter/gastos/${each.key}/${n}"]
  }
}

resource "aws_iam_role_policy" "tickets" {
  for_each = local.entornos
  name     = "gastos-lambda-tickets-${each.key}"
  role     = aws_iam_role.tickets[each.key].id
  policy   = data.aws_iam_policy_document.tickets[each.key].json
}

resource "aws_lambda_function" "tickets" {
  for_each      = var.lambda_imagen_tag == "" ? toset([]) : local.entornos
  function_name = "gastos-tickets-${each.key}"
  role          = aws_iam_role.tickets[each.key].arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.lambda.repository_url}:${var.lambda_imagen_tag}"
  architectures = ["x86_64"]
  memory_size   = 2048 # Tesseract con una foto de 12 MP; y más memoria = más CPU (Lambda las da juntas)
  timeout       = local.lambda_segundos
  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.tickets[each.key].name
  }
  environment {
    variables = {
      TICKETS_API_URL = "https://api.${each.key == "staging" ? "staging." : ""}gastos.${var.dominio}"
      SSM_PREFIJO     = "/gastos/${each.key}" # los secretos, de SSM al arrancar: no en estas variables
    }
  }
  lifecycle {
    ignore_changes = [image_uri] # la cambia el CI en cada despliegue (update-function-code)
  }
}

resource "aws_lambda_event_source_mapping" "tickets" {
  for_each                           = aws_lambda_function.tickets
  event_source_arn                   = aws_sqs_queue.tickets[each.key].arn
  function_name                      = each.value.arn
  batch_size                         = 5
  maximum_batching_window_in_seconds = local.ventana_lote
  function_response_types            = ["ReportBatchItemFailures"] # partial batch response: el handler lo usa
  scaling_config {
    # Como mucho 2 a la vez: no saturar la cuota de la IA. Mejor que la concurrencia reservada, que una cuenta
    # nueva (límite de 10) ni siquiera puede reservar
    maximum_concurrency = 2
  }
}

# ── Avisos ──
resource "aws_sns_topic" "alertas" {
  name = "gastos-alertas"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alertas.arn
  protocol  = "email"
  endpoint  = var.alertas_email # llega un correo para confirmar: hasta entonces, no avisa
}

resource "aws_cloudwatch_metric_alarm" "dlq" {
  for_each            = local.entornos
  alarm_name          = "gastos-tickets-dlq-${each.key}"
  alarm_description   = "Hay tickets que la Lambda no pudo leer tras 3 intentos (cola ${aws_sqs_queue.tickets_dlq[each.key].name})"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.tickets_dlq[each.key].name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alertas.arn]
  ok_actions          = [aws_sns_topic.alertas.arn]
}
```

- **Una cola, una DLQ, un rol y una Lambda por entorno** (`for_each = local.entornos`): *staging* y producción no comparten mensajes ni permisos.
- **El rol de la Lambda** puede escribir en **sus** *logs*, leer y borrar de **su** cola y leer **sus dos** secretos. Nada de la base de datos ni de S3 (lo comprueba el *run* `permisos` de `terraform test`, abajo).
- **La imagen la descarga Lambda con el permiso del repositorio** (`aws_ecr_repository_policy`), limitado a las funciones `gastos-tickets-*`; las etiquetas son inmutables (`sha-1a2b3c4` es siempre la misma imagen) y solo se guardan las 10 últimas.
- **`ignore_changes = [image_uri]`**: la imagen la cambia el CI en cada despliegue (`update-function-code`, §5). Si Terraform la gestionara, cada `apply` volvería a la de `terraform.tfvars`.
- **Sin `lambda_imagen_tag`, no hay Lambdas** (pero sí las colas): la primera imagen la sube el CI, y hasta entonces no hay nada que desplegar.
- **2048 MB**: Lambda da la CPU en proporción a la memoria; con 2 GB, el OCR de una foto grande va bien y la factura sigue en el nivel gratuito.
- **120 s para el lote, no para un ticket**: una invocación recibe hasta 5 tickets (`batch_size`) y los lee uno tras otro. En lo normal, unos 10 s por ticket, y caben los cinco; pero con la IA al límite de `IA_TIMEOUT` (30 s por llamada), cinco tickets seguidos pasarían de 120 s. Un *timeout* es un fallo de la invocación: Lambda corta la función antes de que devuelva `batchItemFailures`, y volverían a la cola los cinco mensajes, también los ya leídos (idempotente, pero OCR e IA otra vez). Por eso el *handler* (§3) solo empieza un ticket si quedan `IA_TIMEOUT + 15` s (45 s con 30 s de IA): los que no caben vuelven a la cola sin leerse, como fallidos del *partial batch response*.
- **`visibility_timeout_seconds = 6 * 120 + 5`** (725 s): la recomendación de AWS, con `ventana_lote` en un `local` para que la cola y el *event source mapping* usen el mismo número.
- **`maximum_concurrency = 2`** en el *event source mapping*, no la concurrencia reservada de la función: una cuenta nueva tiene un límite de 10 ejecuciones a la vez y no puede reservar parte de ellas. Y dos a la vez es lo que aguanta la cuota de la IA.
- **La DLQ guarda 14 días** (el máximo): tiempo para mirar qué pasó y devolver los mensajes a la cola (ejercicio 1).
- **El *topic* de SNS `gastos-alertas`** lo usa también el módulo 86c. La suscripción por email hay que **confirmarla** (llega un correo de AWS): hasta entonces, no avisa.

`tickets.tf` necesita dos variables, y el rol de la EC2, poder encolar. Lo que añade a los archivos del módulo 86:

```diff
diff --git a/infra/terraform/variables.tf b/infra/terraform/variables.tf
--- a/infra/terraform/variables.tf
+++ b/infra/terraform/variables.tf
@@ -24,6 +24,15 @@ variable "aurora_cluster" {
   default     = "gastos"
   description = "El identificador del clúster que crea infra/aws/crear-aurora.sh (Terraform aún no sabe crearlo en el Free Plan)"
 }
+variable "lambda_imagen_tag" {
+  type        = string
+  default     = ""
+  description = "La etiqueta de la imagen de la Lambda en ECR (sha-1a2b3c4). Vacía: sin Lambdas (la primera imagen la sube el CI)"
+}
+variable "alertas_email" {
+  type        = string
+  description = "Dónde avisan las alarmas (la DLQ de los tickets). Hay que confirmar la suscripción"
+}
 
 # ── Nombres ──
 variable "dominio" {
```

```diff
diff --git a/infra/terraform/iam.tf b/infra/terraform/iam.tf
--- a/infra/terraform/iam.tf
+++ b/infra/terraform/iam.tf
@@ -1,8 +1,8 @@
 # infra/terraform/iam.tf — el rol de la EC2 (módulo 86): lo justo, recurso a recurso y sin "*"
 #
 # Las dos apps (producción y staging) viven en la misma máquina: su rol puede lo de las dos. Aislarlas del todo
-# pediría una máquina (y un rol) por entorno: el doble de coste. Lo que sí queda separado: los buckets, los
-# parámetros de SSM y los usuarios de la base de datos de cada entorno.
+# pediría una máquina (y un rol) por entorno: el doble de coste. Lo que sí queda separado: los buckets, las colas,
+# los parámetros de SSM y los usuarios de la base de datos de cada entorno.
 
 data "aws_iam_policy_document" "ec2_asume" {
   statement {
@@ -41,6 +41,11 @@ data "aws_iam_policy_document" "ec2" {
     actions   = ["s3:GetObject"]
     resources = ["${aws_s3_bucket.despliegues.arn}/*"]
   }
+  statement {
+    sid       = "EncolarTickets" # módulo 86b
+    actions   = ["sqs:SendMessage"]
+    resources = [for c in aws_sqs_queue.tickets : c.arn]
+  }
   statement {
     sid     = "SecretosDeSusEntornos" # SecureString con la clave aws/ssm: no hace falta permiso de KMS aparte
     actions = ["ssm:GetParametersByPath", "ssm:GetParameters"]
```

```diff
diff --git a/infra/terraform/outputs.tf b/infra/terraform/outputs.tf
--- a/infra/terraform/outputs.tf
+++ b/infra/terraform/outputs.tf
@@ -14,16 +14,22 @@ output "aurora_endpoint" {
   value       = data.aws_rds_cluster.gastos.endpoint
 }
 
+output "colas_tickets" {
+  description = "Para TICKETS_SQS_URL en infra/entornos/*.env"
+  value       = { for e, c in aws_sqs_queue.tickets : e => c.url }
+}
+
 output "buckets_archivos" {
   description = "Para S3_BUCKET en infra/entornos/*.env"
   value       = { for e, b in aws_s3_bucket.archivos : e => b.bucket }
 }
 
 output "github" {
-  description = "Para GitHub (variables del repo): AWS_ROL_DESPLIEGUE y AWS_BUCKET_DESPLIEGUES"
+  description = "Para GitHub (variables del repo): AWS_ROL_DESPLIEGUE, AWS_BUCKET_DESPLIEGUES, AWS_ECR_LAMBDA"
   value = {
     AWS_ROL_DESPLIEGUE     = aws_iam_role.despliegue.arn
     AWS_BUCKET_DESPLIEGUES = aws_s3_bucket.despliegues.bucket
+    AWS_ECR_LAMBDA         = aws_ecr_repository.lambda.repository_url
   }
 }
 
```

- **`alertas_email` no tiene valor por defecto**: va en `terraform.tfvars` (§5).
- **`EncolarTickets`**: la web solo puede **encolar** (`sqs:SendMessage`) en las dos colas; leer y borrar es de la Lambda.
- **`colas_tickets`**: las URLs para `TICKETS_SQS_URL` (§5). Y `AWS_ECR_LAMBDA`, para el *workflow* que sube la imagen.

Lo comprueba `terraform test` sin cuenta, con los *providers* simulados del módulo 86: los ARN de los recursos nuevos, la variable `alertas_email`, un `assert` en `apagada` (sin imagen no hay Lambdas, pero las colas sí), el *run* `tickets` y, en `permisos`, el de la Lambda. Con él, seis *runs*:

```diff
diff --git a/infra/terraform/tests/plan.tftest.hcl b/infra/terraform/tests/plan.tftest.hcl
--- a/infra/terraform/tests/plan.tftest.hcl
+++ b/infra/terraform/tests/plan.tftest.hcl
@@ -1,18 +1,33 @@
 # infra/terraform/tests/plan.tftest.hcl — terraform test, SIN credenciales ni red (módulo 86): los providers
-# son simulados (mock_provider) y se comprueba lo que se va a crear: la máquina bajo demanda, sus permisos, el DNS
-# y Vercel.
+# son simulados (mock_provider) y se comprueba lo que se va a crear: la máquina bajo demanda, sus permisos, las
+# colas de los tickets, el DNS y Vercel.
 
 mock_provider "aws" {
   # Los ARN que usan otros recursos: el simulado inventaría cadenas que no lo son
+  mock_resource "aws_sns_topic" {
+    defaults = { arn = "arn:aws:sns:eu-west-1:123456789012:gastos-alertas" }
+  }
+  mock_resource "aws_sqs_queue" {
+    defaults = { arn = "arn:aws:sqs:eu-west-1:123456789012:gastos-tickets", url = "https://sqs.eu-west-1.amazonaws.com/123456789012/gastos-tickets" }
+  }
   mock_resource "aws_iam_role" {
     defaults = { arn = "arn:aws:iam::123456789012:role/gastos" }
   }
+  mock_resource "aws_cloudwatch_log_group" {
+    defaults = { arn = "arn:aws:logs:eu-west-1:123456789012:log-group:/aws/lambda/gastos-tickets" }
+  }
+  mock_resource "aws_lambda_function" {
+    defaults = { arn = "arn:aws:lambda:eu-west-1:123456789012:function:gastos-tickets" }
+  }
   mock_resource "aws_iam_openid_connect_provider" {
     defaults = { arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com" }
   }
   mock_resource "aws_s3_bucket" {
     defaults = { arn = "arn:aws:s3:::gastos-bucket" }
   }
+  mock_resource "aws_ecr_repository" {
+    defaults = { arn = "arn:aws:ecr:eu-west-1:123456789012:repository/gastos-lambda-tickets", repository_url = "123456789012.dkr.ecr.eu-west-1.amazonaws.com/gastos-lambda-tickets" }
+  }
   mock_data "aws_iam_policy_document" { # el simulado inventaría el JSON; los roles exigen uno válido
     defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
   }
@@ -55,6 +70,7 @@ variables {
   dominio                   = "tudominio.com"
   vercel_equipo             = "davids-projects"
   github_repo               = "david/gastos"
+  alertas_email             = "alertas@tudominio.com"
   origen_secreto_produccion = "secreto-de-produccion"
   origen_secreto_staging    = "secreto-de-staging"
 }
@@ -70,6 +86,10 @@ run "apagada" {
     condition     = hostinger_dns_record.api_produccion.value == "203.0.113.10" && hostinger_dns_record.api_staging.value == "203.0.113.10"
     error_message = "El DNS apunta a la Elastic IP, exista o no la máquina"
   }
+  assert {
+    condition     = length(aws_lambda_function.tickets) == 0 && length(aws_sqs_queue.tickets) == 2
+    error_message = "Sin imagen en ECR no hay Lambdas, pero las colas (una por entorno) sí"
+  }
 }
 
 run "encendida" {
@@ -99,6 +119,37 @@ run "encendida" {
   }
 }
 
+run "tickets" {
+  command = apply
+  variables {
+    lambda_imagen_tag = "sha-1a2b3c4"
+  }
+  assert {
+    condition     = aws_lambda_function.tickets["produccion"].environment[0].variables.TICKETS_API_URL == "https://api.gastos.tudominio.com" && aws_lambda_function.tickets["staging"].environment[0].variables.TICKETS_API_URL == "https://api.staging.gastos.tudominio.com"
+    error_message = "Cada Lambda habla con la API de su entorno"
+  }
+  assert {
+    condition     = !contains(keys(aws_lambda_function.tickets["produccion"].environment[0].variables), "IA_API_KEY")
+    error_message = "Los secretos no van en variables de entorno: los lee de SSM al arrancar"
+  }
+  assert {
+    condition     = aws_sqs_queue.tickets["produccion"].visibility_timeout_seconds >= 6 * aws_lambda_function.tickets["produccion"].timeout
+    error_message = "visibility timeout ≥ 6 × el timeout de la Lambda (si no, dos lecturas a la vez del mismo ticket)"
+  }
+  assert {
+    condition     = jsondecode(aws_sqs_queue.tickets["staging"].redrive_policy).maxReceiveCount == 3
+    error_message = "Tres entregas fallidas y a la DLQ"
+  }
+  assert {
+    condition     = aws_lambda_event_source_mapping.tickets["produccion"].function_response_types == toset(["ReportBatchItemFailures"])
+    error_message = "Partial batch response: solo vuelven a la cola los mensajes que fallan"
+  }
+  assert {
+    condition     = length(aws_cloudwatch_metric_alarm.dlq) == 2 && aws_cloudwatch_metric_alarm.dlq["produccion"].alarm_actions == toset([aws_sns_topic.alertas.arn])
+    error_message = "Una alarma por DLQ, que avisa por email"
+  }
+}
+
 run "permisos" {
   command = apply
   assert {
@@ -114,6 +165,10 @@ run "permisos" {
     condition     = toset(flatten([for s in data.aws_iam_policy_document.github_asume.statement : [for c in s.condition : c.values if c.variable == "token.actions.githubusercontent.com:sub"]])) == toset(["repo:david/gastos:environment:produccion", "repo:david/gastos:environment:staging"])
     error_message = "El rol de despliegue, solo para los environments de ESTE repo"
   }
+  assert {
+    condition     = alltrue([for s in data.aws_iam_policy_document.tickets["produccion"].statement : !contains(s.actions, "s3:GetObject") && !anytrue([for a in s.actions : startswith(a, "rds")])])
+    error_message = "La Lambda no toca S3 ni la base de datos: se lo da la API"
+  }
 }
 
 run "dns_y_vercel" {
```

### Un ticket que falla, minuto a minuto

Un mensaje fallido no vuelve enseguida: vuelve cuando caduca su *visibility timeout*, 725 s (6 × 120 + 5): unos 12 minutos. Y mientras tanto el ticket sigue en `procesando`: `reclamar` lo dejó así, y nadie lo cambia hasta que se lee o hasta que lo recoge el barrido de beat del módulo 74 (`RescatarTicketsAtascadosUseCase`, cada 15 minutos). El barrido vuelve a encolar los tickets sin terminar que llevan una hora quietos y pasa a `error` los que tienen 8 intentos o más. Cada `reclamar` suma un intento y pone la hora de quieto a cero.

Con un fallo pasajero que dura (la IA caída unas horas, por ejemplo), un ticket hace esto:

| Minuto | Qué pasa | Qué ve la persona |
|---|---|---|
| 0 | Primera entrega: `reclamar` (intento 1), y la IA falla | «Leyendo…» |
| 12 | Segunda entrega (intento 2), falla | «Leyendo…» |
| 24 | Tercera entrega (intento 3), falla | «Leyendo…» |
| 36 | El mensaje ya tiene 3 entregas: SQS lo mueve a la DLQ | «Leyendo…» |
| unos minutos después | La alarma de la DLQ (periodo de 5 minutos) manda el email | «Leyendo…» |
| ≈ 1 h 30 | El primer barrido con el ticket una hora quieto lo vuelve a encolar: un mensaje nuevo, con otras tres entregas (intentos 4 a 6) | «Leyendo…»; «Listo» si la IA ya responde |
| ≈ 3 h | Otra vez a la DLQ y otro barrido (intentos 7 a 9) | Igual |
| ≈ 4 h 30 | El barrido lo encuentra con 9 intentos (8 o más): a `error` | «Error», con el botón «Volver a procesar» |

- **Un solo email**: la alarma salta al pasar a `ALARM` y se queda ahí mientras la DLQ tenga mensajes. Al final, la DLQ guarda tres mensajes del mismo ticket; devolverlos a la cola (ejercicio 1) es seguro, porque `reclamar` no hace nada con un ticket terminado.
- **Las horas del barrido son aproximadas**: corre cada cuarto de hora, así que cada vuelta tarda entre 60 y 75 minutos desde el último `reclamar`.

Lo mismo, frente a Celery:

| | Con Celery (el `worker-ocr`) | Con SQS (la Lambda) |
|---|---|---|
| Qué se reintenta | Los errores pasajeros de la IA (`autoretry_for`); cualquier otro, a `error` a la primera | Cualquier excepción que llega al *handler* |
| Espera entre intentos | Creciente y aleatoria: hasta 30 s, 60 s, 120 s, 240 s y 480 s (`retry_backoff=30`, con *jitter*) | 12 minutos fijos (el *visibility timeout*) |
| Cuántos | 6: el primero y 5 reintentos (`max_retries`) | 3 entregas (`maxReceiveCount`), y después las vueltas del barrido |
| Al agotarlos | `on_failure`: el ticket, a `error` | El mensaje, a la DLQ, y un email; el ticket sigue en `procesando` hasta que el barrido lo reencola o lo pasa a `error` |

## 5. Desplegarlo y comprobarlo

Los *workflows* del módulo 86 (§10) ganan la imagen de la Lambda: el *job* `backend` de *staging* la construye (`--target lambda`) y la sube a ECR con la etiqueta del *commit*, y `desplegar-por-ssm.sh` termina con `update-function-code` a esa imagen. Producción usa la misma imagen de ECR que probó *staging*. El rol de despliegue puede las dos cosas, y nada más:

```diff
diff --git a/infra/terraform/github.tf b/infra/terraform/github.tf
--- a/infra/terraform/github.tf
+++ b/infra/terraform/github.tf
@@ -55,11 +55,21 @@ data "aws_iam_policy_document" "despliegue" {
     actions   = ["ssm:SendCommand"]
     resources = ["arn:aws:ssm:${var.region}::document/AWS-RunShellScript"]
   }
+  statement {
+    sid       = "SubirLaImagenDeLaLambda"
+    actions   = ["ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage"]
+    resources = [aws_ecr_repository.lambda.arn]
+  }
+  statement {
+    sid       = "ActualizarLaLambda"
+    actions   = ["lambda:UpdateFunctionCode", "lambda:GetFunction"]
+    resources = ["arn:aws:lambda:${var.region}:${local.cuenta}:function:gastos-tickets-*"]
+  }
   statement {
     # Estas acciones no admiten permisos por recurso en IAM: o "*" o nada (lo dice la referencia de cada servicio).
-    # Solo leen: qué máquina hay y cómo fue el comando
+    # Solo leen (qué máquina hay, cómo fue el comando) o dan el token de login de ECR
     sid       = "SinPermisosPorRecurso"
-    actions   = ["ec2:DescribeInstances", "ssm:GetCommandInvocation"]
+    actions   = ["ec2:DescribeInstances", "ssm:GetCommandInvocation", "ecr:GetAuthorizationToken"]
     resources = ["*"]
   }
 }
```

```diff
diff --git a/.github/workflows/staging.yml b/.github/workflows/staging.yml
--- a/.github/workflows/staging.yml
+++ b/.github/workflows/staging.yml
@@ -62,6 +62,7 @@ jobs:
     env:
       AWS_REGION: ${{ vars.AWS_REGION }}
       BUCKET: ${{ vars.AWS_BUCKET_DESPLIEGUES }}
+      ECR_LAMBDA: ${{ vars.AWS_ECR_LAMBDA }}
     steps:
       - uses: actions/checkout@v4
         with:
@@ -77,11 +78,25 @@ jobs:
         with:
           role-to-assume: ${{ vars.AWS_ROL_DESPLIEGUE }} # terraform output github
           aws-region: ${{ vars.AWS_REGION }}
+      - uses: aws-actions/amazon-ecr-login@v2
+      - uses: docker/setup-buildx-action@v3
+      # Módulo 86b: la imagen de la Lambda de los tickets, a ECR (Lambda no lee de GHCR). La misma para producción
+      - uses: docker/build-push-action@v6
+        with:
+          context: backend
+          target: lambda
+          platforms: linux/amd64
+          provenance: false # Lambda solo acepta una imagen, no un índice con la attestation al lado
+          push: true
+          tags: ${{ vars.AWS_ECR_LAMBDA }}:${{ steps.etiqueta.outputs.version }}
+          cache-from: type=gha,scope=lambda
+          cache-to: type=gha,mode=max,scope=lambda
       # Sin SSH ni secretos en GitHub: el paquete a S3 y la EC2 lo despliega por SSM Run Command, con los secretos
       # que lee de SSM con SU rol. Si la máquina está apagada, queda como la versión que levantará al encenderla
       - name: Desplegar
         env:
           VERSION: ${{ steps.etiqueta.outputs.version }} # por variable, no dentro del texto del script
+          IMAGEN_LAMBDA: ${{ steps.etiqueta.outputs.version }}
         run: infra/aws/desplegar-por-ssm.sh staging "$VERSION"
 
   frontend:
```

```diff
diff --git a/.github/workflows/produccion.yml b/.github/workflows/produccion.yml
--- a/.github/workflows/produccion.yml
+++ b/.github/workflows/produccion.yml
@@ -1,7 +1,8 @@
 # .github/workflows/produccion.yml — una versión a producción, con aprobación (módulos 66, 83 y 86)
 #   git tag v1.4.0 <commit que ya está en staging> && git push --tags
 # No se construye nada: las imágenes de ESE commit (sha-…) ya pasaron por staging; se les pone la etiqueta
-# 1.4.0. El environment "produccion" de GitHub exige que lo apruebes tú (Required reviewers) antes de seguir.
+# 1.4.0 (la de la Lambda, en ECR, se usa tal cual). El environment "produccion" de GitHub exige que lo apruebes tú
+# (Required reviewers) antes de seguir.
 name: Producción
 
 on:
@@ -51,6 +52,7 @@ jobs:
     env:
       AWS_REGION: ${{ vars.AWS_REGION }}
       BUCKET: ${{ vars.AWS_BUCKET_DESPLIEGUES }}
+      ECR_LAMBDA: ${{ vars.AWS_ECR_LAMBDA }}
     steps:
       - uses: actions/checkout@v4
       - uses: aws-actions/configure-aws-credentials@v4
@@ -60,7 +62,9 @@ jobs:
       - name: Desplegar
         env:
           VERSION: ${{ github.ref_name }} # como variable: dentro del texto del script, una tag v1$(…) se ejecutaría
-        run: infra/aws/desplegar-por-ssm.sh produccion "$VERSION"
+        run: |
+          # La Lambda, a la imagen que ya pasó por staging (la del mismo commit, en ECR)
+          IMAGEN_LAMBDA="sha-${GITHUB_SHA::7}" infra/aws/desplegar-por-ssm.sh produccion "$VERSION"
 
   frontend:
     needs: backend
```

```diff
diff --git a/infra/aws/desplegar-por-ssm.sh b/infra/aws/desplegar-por-ssm.sh
--- a/infra/aws/desplegar-por-ssm.sh
+++ b/infra/aws/desplegar-por-ssm.sh
@@ -3,15 +3,16 @@
 #   infra/aws/desplegar-por-ssm.sh staging sha-1a2b3c4
 #   infra/aws/desplegar-por-ssm.sh produccion v1.4.0
 # Sin SSH: deja el paquete (sin secretos) en S3 y pide a la EC2, con SSM Run Command, que lo despliegue. La máquina
-# lee los secretos de SSM con su propio rol.
-# Variables: AWS_REGION y BUCKET (el de despliegues).
+# lee los secretos de SSM con su propio rol. Luego, la Lambda de los tickets, a la imagen de ese mismo commit.
+# Variables: AWS_REGION, BUCKET (el de despliegues), ECR_LAMBDA (la URL del repositorio), IMAGEN_LAMBDA (sha-…).
 set -euo pipefail
 ENTORNO="${1:?Uso: $0 produccion|staging VERSION}"
 VERSION="${2:?Uso: $0 produccion|staging VERSION}"
 case "$ENTORNO" in produccion | staging) ;; *) echo "::error::Entorno desconocido: $ENTORNO"; exit 1 ;; esac
 # La versión acaba en una orden que interpreta el shell de la máquina: solo con el formato esperado
 [[ $VERSION =~ ^(v[0-9]+\.[0-9]+\.[0-9]+|sha-[0-9a-f]{7})$ ]] || { echo "::error::Versión no válida: $VERSION"; exit 1; }
-: "${AWS_REGION:?}" "${BUCKET:?}"
+[[ ${IMAGEN_LAMBDA:-} =~ ^sha-[0-9a-f]{7}$ ]] || { echo "::error::IMAGEN_LAMBDA no válida: ${IMAGEN_LAMBDA:-}"; exit 1; }
+: "${AWS_REGION:?}" "${BUCKET:?}" "${ECR_LAMBDA:?}"
 
 # ── 1. El paquete: lo que necesita el entorno en la máquina (sin un solo secreto) ──
 paquete=$(mktemp)
@@ -50,4 +51,13 @@ else
   aws s3 cp "$paquete" "s3://$BUCKET/$ENTORNO/actual.tar" --region "$AWS_REGION" --only-show-errors
 fi
 
+# ── 4. La Lambda de los tickets (módulo 86b), a la imagen de este commit ──
+FUNCION="gastos-tickets-$ENTORNO"
+if aws lambda get-function --region "$AWS_REGION" --function-name "$FUNCION" >/dev/null 2>&1; then
+  aws lambda update-function-code --region "$AWS_REGION" --function-name "$FUNCION" \
+    --image-uri "$ECR_LAMBDA:$IMAGEN_LAMBDA" --query LastUpdateStatus --output text
+  aws lambda wait function-updated-v2 --region "$AWS_REGION" --function-name "$FUNCION"
+else
+  echo "::notice::$FUNCION aún no existe: lambda_imagen_tag = \"$IMAGEN_LAMBDA\" en terraform.tfvars y apply"
+fi
 echo "✅ $ENTORNO: $VERSION"
```

- **A ECR, no a GHCR**: Lambda no lee imágenes de GHCR. `provenance: false`: con la *attestation* de BuildKit, el registro guarda un índice de varias imágenes, y Lambda solo acepta una.
- **`ecr:GetAuthorizationToken`** (el *login* de ECR) no admite permisos por recurso: va con las otras dos acciones de solo lectura, en `SinPermisosPorRecurso`.
- **Producción no construye**: la Lambda recibe la imagen `sha-…` del mismo *commit*, la que ya probó *staging* (ECR no necesita otra etiqueta).
- **Si la función aún no existe**, el paso 4 no falla: avisa (la primera vez, abajo).

Y la configuración de cada entorno, en claro y en SOPS (`staging.env`, igual con `gastos-tickets-staging`):

```diff
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -24,12 +24,15 @@ SECURE_HSTS_SECONDS=3600
 METRICAS_GLOBALES=false
 LOG_FORMAT=json
 
-# ── AWS (módulo 86): Aurora con IAM (sin contraseña), S3 con el rol de la EC2 ──
+# ── AWS (módulo 86): Aurora con IAM (sin contraseña), S3 y SQS con el rol de la EC2 ──
 AWS_REGION=eu-west-1
 DB_IAM=true
 DB_HOST=gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com # terraform output aurora_endpoint
 DATABASE_URL=postgres://gastos@gastos.cluster-XXXXXXXXXXXX.eu-west-1.rds.amazonaws.com:5432/gastos
 ESTADISTICAS_DB_USUARIO=estadisticas # y su base de datos, que se llama igual
+# Módulo 86b: los tickets los lee una Lambda (TICKETS_SQS_URL: terraform output colas_tickets)
+TICKETS_COLA=sqs
+TICKETS_SQS_URL=https://sqs.eu-west-1.amazonaws.com/ID_DE_CUENTA/gastos-tickets-produccion
 # ── Redis y RabbitMQ (en la red privada del entorno) ──
 REDIS_URL=redis://redis:6379/1
 REDIS_CHANNELS_URL=redis://redis:6379/2
```

```diff
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -2,7 +2,7 @@
 #   cp infra/secretos/plantilla.env infra/secretos/staging.env   # rellénalo (y lo mismo para produccion.env)
 #   sops encrypt -i infra/secretos/staging.env                    # cifrado ANTES del primer git add
 #   sops edit infra/secretos/staging.env                          # para cambiarlo después (descifra en memoria)
-#   infra/aws/subir-secretos.sh staging                           # y a SSM, de donde los lee la EC2
+#   infra/aws/subir-secretos.sh staging                           # y a SSM, de donde los leen la EC2 y la Lambda
 # Sin comentarios al final de una línea con valor: SOPS los cifraría como parte del valor.
 # Claves y contraseñas: python3 -c "import secrets; print(secrets.token_urlsafe(50))"
 # ORIGEN_SECRETO: openssl rand -hex 32 (solo letras y cifras: va en una cabecera y en el Caddyfile)
@@ -28,6 +28,9 @@ IA_API_KEY=
 SENTRY_DSN=
 GRAFANA_CLOUD_TOKEN=
 
+# Módulo 86b: lo comparten la API y la Lambda de los tickets (firma de sus peticiones). openssl rand -hex 32
+TICKETS_LAMBDA_SECRETO=
+
 # ── Solo staging (ejercicio 2 del módulo 86): la contraseña de TODOS los usuarios tras anonimizar ──
 STAGING_PASSWORD=
 
```

La primera vez:

1. `alertas_email` en `terraform.tfvars` y `terraform apply`: las colas con sus DLQ, el repositorio de ECR y el tema de SNS (las Lambdas aún no: falta la imagen). Confirma el email de la suscripción de SNS: hasta entonces, no avisa.
2. En `infra/entornos/*.env`, `TICKETS_SQS_URL` con la URL de tu cola, la de `terraform output colas_tickets` (en el repositorio lleva `ID_DE_CUENTA` en lugar de tu número de cuenta). `TICKETS_LAMBDA_SECRETO`, en `infra/secretos/*.env` y en SSM (`subir-secretos.sh`). En GitHub, la variable `AWS_ECR_LAMBDA` del repositorio (`terraform output github`).
3. El primer despliegue de *staging* sube la imagen y avisa: `gastos-tickets-staging aún no existe`.
4. `lambda_imagen_tag = "sha-…"` (la del aviso) en `terraform.tfvars`, y `terraform apply`: se crean las dos Lambdas y sus *event source mappings*. Los tickets subidos entre el paso 3 y este esperan en la cola (hasta 4 días, `message_retention_seconds`) y se leen en cuanto existe la Lambda.

Comprobaciones:

| Qué | Cómo | Lo que tienes que ver |
|---|---|---|
| Un ticket de punta a punta | Sube una foto en `https://staging.gastos…` | Pasa a "Listo" por WebSocket, como con Celery |
| La Lambda lo leyó | CloudWatch → *Log groups* → `/aws/lambda/gastos-tickets-staging` | `Ticket 7 leído: listo` (y `INIT_DURATION` en la primera invocación: el arranque en frío) |
| La firma | `curl -X POST https://api.staging.gastos…/api/v1/interno/tickets/1/reclamar/` | `403` (sin firma, PeticionFirmada no deja pasar) |
| La DLQ y su alarma | `aws sqs send-message --queue-url <cola de staging> --message-body '{"nada": 1}'` | Tres entregas fallidas (una cada 12 minutos), el mensaje en la DLQ a los 36 minutos y, unos minutos después, el email de la alarma: más de media hora, no es que haya fallado |
| Volver a Celery | `TICKETS_COLA=celery` en `infra/entornos/staging.env` y desplegar | Los tickets nuevos los lee el `worker-ocr`, que sigue arrancado (en su cola va el barrido de los atascados); los que ya estaban en SQS, la Lambda (idempotente) |

Los dos tests que enseñan a probar SQS + Lambda sin cuenta. El del lote parcial, con el *use case* sustituido:

```python
# tickets/tests/infrastructure/lambda_/test_handler.py (extracto)
"""El handler de la Lambda (módulo 86b): con partial batch response, solo vuelven a la cola los mensajes que fallan."""

import json

import pytest

from tickets.infrastructure.ia.configuracion_ia_exception import ConfiguracionIAException
from tickets.infrastructure.lambda_ import handler


def _evento(*cuerpos):
    return {"Records": [{"messageId": f"m{i}", "body": c} for i, c in enumerate(cuerpos)]}


class _UseCase:
    """Cada ticket hace lo que diga RESPUESTAS: devolver un estado o lanzar."""

    def __init__(self, respuestas):
        self.respuestas, self.pedidos = respuestas, []

    def ejecutar(self, entrada):
        self.pedidos.append(entrada.ticket_id)
        r = self.respuestas[entrada.ticket_id]
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def use_case(monkeypatch):
    def montar(respuestas):
        uc = _UseCase(respuestas)
        monkeypatch.setattr(handler.container, "leer_ticket_en_remoto", lambda: uc)
        return uc

    return montar


def test_solo_vuelven_a_la_cola_los_que_fallan(use_case):
    uc = use_case({1: "procesado", 2: ConnectionError("la API no responde"), 3: "revisar"})
    evento = _evento(*(json.dumps({"ticket_id": i}) for i in (1, 2, 3)))

    assert handler.manejar(evento) == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
    assert uc.pedidos == [1, 2, 3]  # el fallo del segundo no impide leer el tercero

```

Y de punta a punta: la subida encola en SQS (moto), el *handler* lee el mensaje y habla con las vistas de Django por HTTP firmado, sin red:

```python
# tickets/tests/infrastructure/api/v1/test_lectura_remota.py (extracto)
"""Módulo 86b: el ticket lo lee una Lambda. De punta a punta con las piezas de verdad salvo AWS y la IA: la subida
encola en SQS (moto), el handler de la Lambda lee el mensaje y habla con las vistas de Django por HTTP firmado."""

import json
from urllib.parse import urlsplit

import boto3
import httpx
import pytest
from django.core.files.storage import default_storage
from django.test import Client
from moto import mock_aws

from core.infrastructure.security.firma_de_peticiones import cabeceras
from finanzas.models import Movimiento
from tickets.infrastructure.lambda_ import handler
from tickets.infrastructure.messaging import cola_de_tickets_sqs
from tickets.infrastructure.remoto.api_de_tickets_http import ApiDeTicketsHttp
from tickets.models import Ticket
from tickets.tests.conftest import URL_IA, datos_ia, respuesta_ia
from tickets.tests.infrastructure.api.v1.test_api import escenario, subir, url  # noqa: F401 (fixtures)

pytestmark = pytest.mark.django_db
E_ = Ticket.Estado
SECRETO = "secreto-de-prueba"


@pytest.fixture
def cola(settings, monkeypatch):
    """Una cola SQS simulada y la app configurada para usarla."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    cola_de_tickets_sqs._sqs.cache_clear()
    with mock_aws():
        sqs = boto3.client("sqs", region_name="eu-west-1")
        settings.TICKETS_COLA = "sqs"
        settings.TICKETS_SQS_URL = sqs.create_queue(QueueName="gastos-tickets")["QueueUrl"]
        settings.TICKETS_LAMBDA_SECRETO = SECRETO
        yield sqs
    cola_de_tickets_sqs._sqs.cache_clear()


def _recibir(sqs, url_cola):
    mensajes = sqs.receive_message(QueueUrl=url_cola, MaxNumberOfMessages=10).get("Messages", [])
    return {"Records": [{"messageId": m["MessageId"], "body": m["Body"]} for m in mensajes]}


@pytest.fixture
def lambda_contra_django(monkeypatch, django_capture_on_commit_callbacks):
    """La Lambda, con su cliente HTTP apuntando a Django (sin red): la firma se comprueba en las vistas de verdad.
    El archivo se "descarga" de la URL que da el storage de los tests."""
    django = Client()

    def responder(peticion: httpx.Request) -> httpx.Response:
        if peticion.url.path.startswith("/media/"):
            return httpx.Response(200, content=default_storage.open(peticion.url.path.removeprefix("/media/")).read())
        cabeceras_ = {k: v for k, v in peticion.headers.items() if k.lower().startswith("x-firma")}
        with django_capture_on_commit_callbacks(execute=True):  # lo que la vista deja para on_commit
            r = django.generic(
                peticion.method, peticion.url.raw_path.decode(), peticion.content,
                content_type=peticion.headers.get("content-type", ""), headers=cabeceras_,
            )  # fmt: skip
        return httpx.Response(r.status_code, content=r.content, headers={"content-type": r.get("Content-Type", "")})

    http = httpx.Client(base_url="https://api.test", transport=httpx.MockTransport(responder))
    api = ApiDeTicketsHttp(origen="https://api.test", secreto=SECRETO, cliente=http)
    monkeypatch.setattr(handler.container, "api_de_tickets", lambda: api)
    return api


def test_de_la_subida_a_la_lambda_y_vuelta(escenario, subir, cola, lambda_contra_django, respx_mock, settings):  # noqa: F811
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    r = subir(hogar, roles["miembro"], cuenta)
    assert r.status_code == 202
    ticket_id = r.json()["id"]

    evento = _recibir(cola, settings.TICKETS_SQS_URL)
    assert [json.loads(m["body"]) for m in evento["Records"]] == [{"ticket_id": ticket_id}]  # solo el id

    assert handler.manejar(evento) == {"batchItemFailures": []}
    ticket = Ticket.objects.get(pk=ticket_id)
    assert ticket.estado == E_.PROCESADO and ticket.texto_ocr.startswith("MERCADONA")
    assert Movimiento.objects.filter(hogar=hogar).count() == 1

    # SQS entrega "al menos una vez": el mismo mensaje otra vez no crea otro gasto ni vuelve a llamar a la IA
    llamadas_ia = respx_mock.calls.call_count
    assert handler.manejar(evento) == {"batchItemFailures": []}
```

- **`httpx.MockTransport`**: el cliente de la Lambda es el de verdad (`ApiDeTicketsHttp`, con su firma), pero cada petición la contesta una función que se la pasa al `Client` de pruebas de Django. Las vistas comprueban la firma como en producción.
- **`django_capture_on_commit_callbacks(execute=True)`**: en los tests, cada uno dentro de una transacción que se deshace, `on_commit` no llegaría a ejecutarse; así se ejecuta lo que la vista deja para después del *commit* (el aviso de ticket terminado).
- **El mismo evento dos veces**: es la entrega "al menos una vez" de SQS. Ni otro gasto ni otra llamada a la IA.
- En el mismo archivo, `test_con_la_ia_caida_el_mensaje_vuelve_a_la_cola_y_el_ticket_espera` comprueba lo de *Un ticket que falla* (§4): el mensaje, en `batchItemFailures`; el ticket, en `procesando`.

🔎 **Comprobado sin cuenta**: los *use cases* con *fakes* (10 tests); las vistas firmadas (6 tests); el *handler* con lotes y fallos parciales (5 tests); la firma (3 tests); y **de punta a punta** con moto (SQS de mentira) y la Lambda hablando con Django por `httpx.MockTransport`: subir un ticket, el mensaje en SQS, la Lambda lo reclama, lo lee y lo entrega, y el gasto queda apuntado (`test_de_la_subida_a_la_lambda_y_vuelta`). **Con AWS de verdad solo se puede comprobar en tu cuenta** (la tabla de arriba).

---

## ❌ Errores típicos

- **Meter el ticket entero en el mensaje** (importes, comercio, la foto en base64): queda en SQS, en la DLQ y en sus *logs*, y un mensaje tiene un límite de 256 KB.
- **Dar a la Lambda acceso a la base de datos "porque es más fácil"**: una función con dependencias de OCR expuestas a ficheros de usuarios es justo la que no debería llegar a todo.
- **Olvidar `ReportBatchItemFailures`**: un fallo devuelve el lote entero, y los buenos se leen otra vez.
- **Un *visibility timeout* menor que el *timeout* de la Lambda**: dos instancias leyendo el mismo ticket.
- **Operaciones no idempotentes con SQS estándar**: "al menos una vez" significa a veces dos.
- **Una DLQ sin alarma**: los mensajes se acumulan 14 días y luego desaparecen, sin que nadie lo sepa.
- **Los secretos en las variables de entorno de la Lambda**: se ven en la consola y en la API de Lambda.
- **Sin límite de concurrencia**: un pico lanza decenas de Lambdas y agota la cuota de la IA (o la de la cuenta).
- **Escribir fuera de `/tmp` en Lambda** (cachés, temporales de Tesseract): `Read-only file system`.

---

## 🏋️ Ejercicio

1. **Vaciar la DLQ.** Un ticket fue a la DLQ porque la IA estuvo caída una hora. Ya funciona. Devuelve los mensajes de la DLQ a su cola sin escribir código. ¿Por qué hace falta la `redrive_allow_policy` de `tickets.tf`?
2. **Medir el arranque en frío.** ¿Cuánto tarda la primera invocación de una instancia, y cuánto las siguientes? Escribe la consulta de CloudWatch Logs Insights y di dos formas de bajarlo (y cuánto costaría cada una).
3. **Un tercer *adapter*.** Sin tocar los *use cases*, ¿qué harías para que, en local, los tickets se leyeran **en el mismo proceso** (sin Celery ni SQS), como hace `ImmediateBackend` con las tareas de `django.tasks`? ¿Dónde lo elegirías y qué test lo comprobaría?

<details>
<summary>Solución</summary>

**1. Vaciar la DLQ.** SQS tiene un *redrive* de vuelta (*DLQ redrive*): mueve los mensajes de la DLQ a su cola de origen.

```bash
DLQ=$(aws sqs get-queue-url --queue-name gastos-tickets-dlq-produccion --query QueueUrl --output text)
ARN=$(aws sqs get-queue-attributes --queue-url "$DLQ" --attribute-names QueueArn --query Attributes.QueueArn --output text)
aws sqs start-message-move-task --source-arn "$ARN"     # sin --destination-arn: a la cola de la que vinieron
aws sqs list-message-move-tasks --source-arn "$ARN"      # el progreso
```

La `redrive_allow_policy` dice **qué colas pueden usar esta DLQ** (`byQueue`, solo la de su entorno). Sin ella, cualquier cola de la cuenta podría mandar ahí sus mensajes fallidos, y el *redrive* devolvería a "su origen" mensajes que no son tickets. Antes de vaciarla, mira un mensaje (`aws sqs receive-message --queue-url "$DLQ"`): si el ticket falla por algo que no se arregla reintentando, volverá a la DLQ tres entregas después. Y como reclamar y entregar son idempotentes, un ticket que mientras tanto alguien reprocesó a mano no se duplica.

**2. El arranque en frío.** Cada invocación deja en el *log* una línea `REPORT` con `Duration`, y la primera de cada instancia, además, `Init Duration`:

```text
filter @type = "REPORT"
| stats count(*) as invocaciones, avg(@initDuration) as arranque_ms, avg(@duration) as lectura_ms,
        max(@maxMemoryUsed / 1024 / 1024) as memoria_mb by bin(1d)
```

El arranque incluye cargar la imagen, `django.setup()` y leer los dos secretos de SSM. Formas de bajarlo:

- **Una imagen más pequeña** (sin dependencias que la Lambda no importa): gratis, y menos MB que descargar en cada instancia nueva.
- **Más memoria**: Lambda da más CPU con más memoria, y el arranque (que es CPU) baja. Con el nivel gratuito por GB-segundo, más memoria y menos tiempo pueden salir casi igual.
- ***Provisioned concurrency***: instancias ya arrancadas, siempre. Elimina el arranque en frío, pero se paga por hora aunque no haya tickets, y no entra en el nivel gratuito. Para leer tickets (nadie espera la respuesta en pantalla: llega por WebSocket), un arranque de unos segundos no merece ese coste.

**3. Un tercer *adapter*.** `ColaDeTicketsEnProceso(IColaDeTickets)`, cuyo `encolar` llama directamente a `container.procesar_ticket().ejecutar(...)` (el mismo *use case* que la tarea de Celery). Se elige en `container.cola_de_tickets()` con `TICKETS_COLA = "proceso"`. Ojo: se ejecutaría **dentro** de la transacción de la subida si se llamara desde el publicador; por eso el publicador de eventos ya encola con `transaction.on_commit`, y el nuevo *adapter* lo aprovecha. El test: con `TICKETS_COLA = "proceso"` y los *fakes* del lector y el extractor, subir un ticket lo deja en `listo` sin que haya ninguna cola, Y si escribes un *contract test* del puerto (el mismo para los tres *adapters*, como los de los repositorios del módulo 88), compruebas también que `encolar` acepta cualquier id válido sin lanzar nada.
</details>

---

## 🎤 Preguntas de entrevista

<details>
<summary>¿Cuándo usarías una Lambda en vez de un <i>worker</i> en tu servidor?</summary>

Para trabajo a ráfagas, que se puede hacer en segundo plano y que pesa: leer tickets con OCR e IA es eso. La Lambda escala con los mensajes y se apaga cuando no hay, no compite con la web por la CPU y, con el nivel gratuito permanente, sale gratis a mi escala. No la usaría para algo que necesita conexiones largas, estado en memoria entre peticiones o latencia baja garantizada (el arranque en frío), ni si el volumen es constante y alto: ahí un *worker* sale más barato.
</details>

<details>
<summary>SQS entrega "al menos una vez". ¿Cómo evitas procesar dos veces?</summary>

No lo evito: hago que procesar dos veces no tenga efecto. Reclamar admite un ticket ya en `procesando` y no hace nada con uno terminado; entregar bloquea el ticket y solo apunta el gasto si sigue en `procesando`. La segunda entrega devuelve "omitido". Además, *partial batch response* para no repetir los buenos de un lote, y un *visibility timeout* de 6 veces el *timeout* de la función para que dos instancias no lean el mismo mensaje a la vez. FIFO daría deduplicación de 5 minutos, pero no la necesito si la operación es idempotente.
</details>

<details>
<summary>¿Cómo autenticas una llamada entre dos servicios tuyos sin usuario?</summary>

Con una firma HMAC de la petición entera (momento, método, ruta y cuerpo) con un secreto compartido que está en SSM y que leen los dos con su rol de IAM, como un *webhook*. La ventana de 5 minutos acota la repetición y la comparación es en tiempo constante. Una alternativa en AWS sería firmar con SigV4 y un API Gateway con autorización IAM delante, sin secreto compartido; aquí la API está detrás de Caddy en una EC2, así que HMAC es lo directo.
</details>

<details>
<summary>¿Qué ganas con la arquitectura hexagonal en un cambio así?</summary>

Que el cambio cabe en la capa de infraestructura. El *use case* que sube un ticket publica un evento y el publicador lo encola en un puerto, `IColaDeTickets`; añadir SQS fue escribir un *adapter* y elegirlo en el *container* con una variable. La Lambda es un *adapter* de entrada, como una tarea de Celery, y reutiliza el lector, el extractor y el final del *pipeline*. Los tests de los *use cases* no cambiaron, y volver a Celery es cambiar una variable.
</details>

<details>
<summary>¿Qué haces con los mensajes que fallan siempre?</summary>

Después de tres entregas fallidas, la *redrive policy* los manda a una DLQ que los guarda 14 días, y una alarma de CloudWatch sobre los mensajes visibles de la DLQ avisa por SNS. Miro uno, arreglo la causa y los devuelvo a la cola con `start-message-move-task`; como el procesado es idempotente, no hay riesgo de duplicar. Lo que nunca se arreglará reintentando (un ticket ilegible) no va a la DLQ: va a `revisar`, para que lo complete la persona.
</details>
