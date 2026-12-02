# 74 · Proyecto: tickets con OCR + IA

> **Objetivo:** que el usuario haga una foto a un ticket y la app cree el gasto sola. El archivo se sube y se valida por su contenido, se responde `202` al instante y un *worker* de Celery lo procesa en *background*: **OCR local** (*Optical Character Recognition*) con Tesseract (o la capa de texto si es un PDF), **IA** con *structured output* para convertir ese texto en datos (comercio, fecha, total, líneas, categoría), validación de lo que devuelve la IA, reconocimiento del comercio, la categoría que **el hogar suele usar** y, si algo no cuadra, una **cola de revisión** donde el usuario confirma o corrige. Todo es *idempotent*: *retries*, entregas duplicadas y reprocesados nunca crean dos gastos.
>
> **Módulos que se aplican:** 06 (`GeneratedField`, *constraints*), 07 (*aggregations*), 09 (*transactions*, `select_for_update`), 11 (*trigrams*), 15 (*signals* y `on_commit`), 17 (*audit log*), 20 (archivos y S3), 26 (Celery: *queues*, *retries*, `acks_late`), 27 (APIs externas, *circuit breaker*), 29 y 38 (*uploads* seguros), 31 (tests con respx), 33 (*validation*), 73.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Haces una foto al ticket del súper y pulsas "Subir". La forma ingenua: la *view* recibe la foto, llama a Tesseract, llama a la IA, crea el `Movimiento` y responde. En tu máquina funciona. En producción pasan cuatro cosas:

1. **La *request* tarda de 2 a 20 segundos.** El OCR gasta CPU y la IA es un servicio externo. Mientras tanto, ese *worker* de gunicorn no atiende a nadie más, el móvil enseña un *spinner* y, si la conexión se corta en el metro, el usuario no sabe si se guardó.
2. **La IA falla a ratos.** Un `503`, un `429` (cuota agotada), un *timeout*. Dentro de la *request*, eso es un error en pantalla y una subida perdida. Lo sensato sería reintentar dentro de un minuto, pero no puedes tener al usuario esperando un minuto.
3. **Todo puede ocurrir dos veces.** Doble toque en el botón. El mismo mensaje entregado dos veces al *worker*. Un *retry* que repite un paso que ya había terminado. Cada repetición, un gasto duplicado.
4. **La IA se equivoca.** Lee 48,50 donde pone 4,85, se inventa la categoría "Alimentación" que tu hogar no tiene o devuelve una fecha de 2019.

Cada problema tiene su pieza en este módulo: **responder `202` y procesar en una *background task* de Celery** (1); **retries con *backoff* y un *circuit breaker*** (2); **idempotencia en tres capas: huella del archivo, `UPDATE` condicional y `select_for_update`** (3); y ***structured output*, validación con un *serializer* y una cola de revisión humana** (4).

### La idea en una imagen

![Subir un ticket: la request guarda y encola; el worker hace el OCR y llama a la IA](img/74-flujo.svg)

- La *view* hace lo mínimo: valida el archivo (tipo real por *magic bytes*, tamaño, huella), guarda un `Ticket` en estado `pendiente` y encola el trabajo **en `on_commit`**, es decir, solo si la *transaction* se confirmó. Responde **`202 Accepted`**: "recibido, pero aún no está hecho".
- RabbitMQ guarda el mensaje en la *queue* `ocr`. Si no hay *worker* libre, espera. Si el *worker* muere a mitad, con `acks_late` el mensaje vuelve a la *queue* y lo recoge otro.
- El *worker* hace lo lento: OCR local con Tesseract y una llamada al LLM que devuelve **JSON con un *schema* fijo** (*structured output*). Esa respuesta se valida como cualquier *payload* externo.
- Al terminar, un *signal* (`ticket_terminado`) avisa al navegador por WebSocket (módulo 76). El *frontend* no tiene que preguntar cada pocos segundos (*polling*).

**Analogía: la tintorería.** Dejas la chaqueta, te dan un resguardo con un número (el `202` con el `id`) y te vas; nadie espera en el mostrador mientras la limpian. Si la máquina se estropea, la meten otra vez más tarde (el *retry*). Si la mancha no sale, te llaman para que decidas tú (la revisión). Y si alguien entrega dos veces el mismo resguardo, no limpian dos chaquetas (la idempotencia).

El ciclo de vida del ticket es una ***state machine*** explícita. Cada flecha es una función de `services.py`; ninguna *view* escribe `ticket.estado` a mano:

![Los estados de Ticket y quién provoca cada transición](img/74-estados.svg)

| | `201 Created` | `202 Accepted` |
|---|---|---|
| Significa | El recurso existe y está terminado | Recibido; el trabajo sigue en curso |
| El *body* trae | El recurso final | Un `id` y un `estado` para seguirlo |
| En Gastos | Crear un movimiento a mano (módulo 73) | Subir un ticket; importar un extracto (módulo 75) |

### Pruébalo: un ticket con una IA falsa

Django en un solo archivo, con SQLite en memoria. La IA es una función que devuelve datos ya validados; lo que importa es el flujo y la idempotencia de la *task*.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/74-ticket/`, fuera de Gastos. Crea ahí `ticket_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with 'django==6.1.*' python ticket_lab.py
```

```python
# ticket_lab.py
from decimal import Decimal

import django
from django.conf import settings

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
django.setup()
from django.db import connection, models, transaction
from django.db.models import F


class Ticket(models.Model):
    estado = models.CharField(max_length=12, default="pendiente")
    intentos = models.IntegerField(default=0)
    class Meta: app_label = "lab"


class Movimiento(models.Model):
    ticket_id = models.IntegerField()
    importe = models.DecimalField(max_digits=8, decimal_places=2)
    revisado = models.BooleanField()
    class Meta: app_label = "lab"


with connection.schema_editor() as s:
    s.create_model(Ticket)
    s.create_model(Movimiento)


def ia_falsa(texto):  # lo que devolvería el LLM, ya validado
    return {"total": Decimal("4.85"), "confianza": 0.55 if "borroso" in texto else 0.93}


def procesar_ticket(ticket_id, texto):  # la task de Celery
    # 1. Reclamar con un UPDATE condicional (atómico): 0 filas = no hay nada que hacer
    reclamado = Ticket.objects.filter(pk=ticket_id, estado__in=["pendiente", "procesando"]).update(
        estado="procesando", intentos=F("intentos") + 1
    )
    if not reclamado:
        return "omitido"
    datos = ia_falsa(texto)  # 2-3. OCR + IA: lo lento, fuera de la request
    with transaction.atomic():  # 4. aplicar (en PostgreSQL, select_for_update bloquea la fila)
        t = Ticket.objects.select_for_update().get(pk=ticket_id)
        dudoso = datos["confianza"] < 0.8
        Movimiento.objects.create(ticket_id=t.pk, importe=-datos["total"], revisado=not dudoso)
        t.estado = "revisar" if dudoso else "procesado"
        t.save()
    return t.estado


a = Ticket.objects.create()  # la view: guarda el ticket y responde 202
print("202 Accepted ->", a.estado)
print("entrega 1   ->", procesar_ticket(a.pk, "MERCADONA TOTAL 4,85"))
print("entrega 2   ->", procesar_ticket(a.pk, "MERCADONA TOTAL 4,85"))  # acks_late: el mismo mensaje otra vez
b = Ticket.objects.create()
print("borroso     ->", procesar_ticket(b.pk, "M3RC4D0N4 borroso"))
for m in Movimiento.objects.all():
    print(f"gasto del ticket {m.ticket_id}: {m.importe} revisado={m.revisado}")
```

```text
202 Accepted -> pendiente
entrega 1   -> procesado
entrega 2   -> omitido
borroso     -> revisar
gasto del ticket 1: -4.85 revisado=True
gasto del ticket 2: -4.85 revisado=False
```

Lo que tienes que ver:

- La *response* sale con `pendiente`: cuando el usuario la recibe, el trabajo aún no se ha hecho.
- **La entrega 2 no crea otro gasto.** El `UPDATE … WHERE estado IN ('pendiente', 'procesando')` devuelve 0 filas porque el ticket ya está `procesado`. Eso es lo que hace segura una *task* con `acks_late`.
- El ticket "borroso" (confianza 0,55, por debajo de 0,8) crea el gasto con `revisado=False` y pasa a `revisar`: decide un humano.
- **Rómpelo:** añade `"procesado"` a la lista de `estado__in`. La entrega 2 vuelve a procesar y salen **dos gastos del ticket 1**. Es el *bug* que pasa los tests (que entregan cada mensaje una vez) y aparece en producción.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `202` + `procesar_ticket.delay()` | La *request* no espera al OCR ni a la IA | *Requests* de 20 s, *workers* de gunicorn bloqueados, *timeouts* en el móvil |
| `transaction.on_commit` | Encolar solo cuando el ticket ya está guardado | El *worker* busca un ticket que aún no existe, o uno que desapareció con un *rollback* |
| `huella_archivo` + `UniqueConstraint` | Doble toque = la misma foto | Dos tickets y dos gastos de la misma compra |
| *Magic bytes* + `Image.verify()` | El tipo real lo dice el contenido, no la extensión | Un HTML renombrado a `.jpg` llega hasta Tesseract |
| `empezar()` (`UPDATE` condicional) | Un ticket ya terminado no se vuelve a procesar (admite `procesando` para los reintentos) | Una entrega tardía reprocesaría un ticket ya resuelto. Dos entregas **a la vez** sí repiten OCR e IA: lo que evita el segundo gasto es `aplicar()`, con su bloqueo |
| `aplicar()` con `select_for_update` | Garantía final si dos entregas llegan a la vez | Dos gastos del mismo ticket |
| `leer()` guarda `texto_ocr` | Un *retry* no repite el OCR | Cada *retry* gasta otra vez segundos de CPU |
| `response_format` con `json_schema` y `enum` | La IA devuelve siempre la misma forma, y solo categorías del hogar | Parsear texto libre; categorías inventadas |
| `DatosTicketSerializer` | Valida los valores: fecha real, total > 0, confianza entre 0 y 1 | Un `total: -3` o una `confianza: 7` en la base de datos |
| `autoretry_for` + `retry_backoff` + `CircuitBreaker` | IA caída: reintentar más tarde sin machacarla | Tickets en `error` por un `503` de diez segundos, o miles de llamadas a una API caída |
| `motivos_de_revision()` + estado `revisar` | No fiarse solo de la confianza que declara la IA | Gastos mal leídos que nadie revisa |
| `on_failure` | *Retries* agotados → `error` | Tickets "procesando" para siempre |

### Dónde encaja en Gastos

- **Antes.** El módulo 71 dejó la *queue* `ocr` preparada (`CELERY_TASK_ROUTES`); el 72, los *models* `Movimiento` y `Comercio` con su *index* *trigram*; el 73, `DelHogarViewSet` y `DelHogarMixin`, que aquí impiden subir un ticket a la cuenta de otro hogar.
- **Este módulo.** Crea la app `tickets/` (`models.py`, `ocr.py`, `ia.py`, `services.py`, `tasks.py`, `api/`) y saca a piezas compartidas lo que usarán otros: `core/circuito.py`, `core/archivos.py` (`huella_archivo`) y `finanzas/services/comercios.py`. En producción lo ejecuta el servicio `worker-ocr` de `compose.prod.yaml` (módulo 83).
- **Después.** El 75 (extractos) reutiliza la huella, el reconocimiento de comercios y el patrón `202` + *task*. El 76 conecta `ticket_terminado` con las notificaciones (`notificaciones/receivers.py`). El 79 lista los tickets atascados y los reprocesa desde el *backoffice*. El 81 pinta la subida y la revisión (`features/tickets/`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. La IA devuelve <code>503</code> tres veces seguidas y a la cuarta responde bien. ¿Qué ve el usuario y cómo acaba el ticket?</summary>

Recibió `202` al instante y ve el ticket como "procesando". `ErrorTransitorioIA` está en `autoretry_for`, así que la *task* se reintenta con *backoff* (en algún momento de los primeros 30 s, luego de los primeros 60, de los primeros 120…: el *jitter* de Celery elige al azar entre 0 y ese tope). A la cuarta, `aplicar()` lo deja en `procesado` (o en `revisar`) y la notificación llega por WebSocket. **El usuario nunca vio un error.**
</details>

<details>
<summary>2. ¿Por qué <code>procesar_ticket.delay(id)</code> va dentro de <code>transaction.on_commit</code> y no justo después del <code>create()</code>?</summary>

Porque el *worker* puede arrancar la *task* antes del `COMMIT`: buscaría el ticket y no lo encontraría. Y si la *transaction* hace *rollback*, se procesaría un ticket que no existe. Con `on_commit`, el mensaje solo sale si los datos ya están en la base de datos.
</details>

<details>
<summary>3. La IA ya usa <i>structured output</i> con un JSON Schema. ¿Para qué validar también con un <i>serializer</i>?</summary>

El *schema* garantiza la **forma** (qué claves y de qué tipo), no los **valores**: un total negativo, una confianza de 7, la fecha "2026-02-30" o `4.849999` cumplen el *schema*. La respuesta de un LLM es una entrada externa, igual que una *request*.
</details>

<details>
<summary>4. ¿Por qué los <i>retries</i> los hace Celery y no tenacity dentro del cliente de IA?</summary>

tenacity duerme **dentro** del *worker* y lo tiene ocupado sin hacer nada. El *retry* de Celery devuelve el mensaje al *broker* con un retardo y deja el *worker* libre para otros tickets. Y reintentar en las dos capas multiplica las llamadas (3 × 6 = 18 por ticket).
</details>

> **Ahora sí, el detalle.** El apartado siguiente resume el flujo paso a paso. Después: Tesseract y el proveedor de IA (§1), los *models* con la huella y el `GeneratedField` (§2), el OCR (§3), el reconocimiento de comercios (§4), el cliente de IA con *structured output* y la clasificación de errores (§5), la *state machine* en `services.py` (§6), la *task* de Celery con *retries* y `acks_late` (§7), la API con la subida segura (§8) y los tests (§9).

---

## El flujo completo

```
Angular ──POST multipart──▶ API ── valida tipo real, tamaño y duplicado
                             │      guarda el archivo (S3) y el Ticket(pendiente)
                             │      on_commit → procesar_ticket.delay(id)
                             ◀── 202 {id, estado: "pendiente"}

RabbitMQ (cola "ocr") ──▶ worker-ocr: procesar_ticket(id)
   1. empezar()   UPDATE … SET estado='procesando' WHERE estado IN ('pendiente','procesando')
   2. leer()      Tesseract / capa de texto del PDF  (se guarda: un reintento no repite el OCR)
   3. IA          texto (+ imagen si el OCR no sirvió) → JSON validado
   4. aplicar()   SELECT … FOR UPDATE · líneas · comercio · categoría · Movimiento
                  estado = procesado | revisar           → signal ticket_terminado (módulo 76)
   ✗ IA caída     reintento con backoff (hasta 30 s, 60 s, 120 s…) · circuito abierto → esperar
   ✗ sin remedio  estado = error (se puede reprocesar) · respuesta inservible → revisar
```

¿Por qué no hacer el OCR o la IA dentro de la *request*? Porque tardan entre 2 y 20 segundos, consumen CPU y dependen de un tercero que puede fallar (RNF2 del módulo 70). La *request* solo guarda y encola.

## 1. Preparación

### Tesseract

Tesseract es el motor de OCR libre de referencia. Necesita el binario y el idioma español:

```bash
# ya está en el contenedor de desarrollo (módulo 00) y en la imagen de producción (módulo 64): solo comprobarlo

tesseract --version          # tesseract 5.x
tesseract --list-langs       # debe aparecer "spa"
```

`pytesseract` y `httpx` ya estaban en las dependencias (módulo 71). Añadimos `pypdfium2` para leer los tickets en PDF (texto y *rendering* de la página, sin dependencias del sistema):

```bash
uv add pypdfium2
uv run python manage.py startapp tickets
mkdir -p tickets/api tickets/tests && touch tickets/api/__init__.py tickets/tests/__init__.py
rm tickets/tests.py tickets/views.py
```

Registra `"tickets"` en `PROPIAS` (`config/settings/base.py`). El *routing* a la *queue* `ocr` ya lo dejamos preparado en el módulo 71 (`CELERY_TASK_ROUTES = {"tickets.tasks.*": {"queue": "ocr"}}`).

### El proveedor de IA

El cliente que vamos a escribir habla el formato **Chat Completions** de OpenAI, que hoy aceptan casi todos los proveedores (Gemini, OpenAI, Mistral, Groq…) y también **Ollama** en tu máquina. Cambiar de proveedor es cambiar tres variables:

```python
# config/settings/base.py
# ── Tickets: OCR + IA (módulo 74) ──
# Cualquier API compatible con Chat Completions de OpenAI. Por defecto, Gemini; en local, Ollama:
# IA_BASE_URL=http://localhost:11434/v1/  IA_MODELO=<un modelo multimodal descargado>  IA_API_KEY=ollama
IA_BASE_URL = env("IA_BASE_URL", default="https://generativelanguage.googleapis.com/v1beta/openai/")
IA_API_KEY = env("IA_API_KEY", default="")
IA_MODELO = env("IA_MODELO", default="gemini-3.8-flash")
IA_TIMEOUT = env.float("IA_TIMEOUT", default=30.0)
TICKETS_UMBRAL_CONFIANZA = env.float("TICKETS_UMBRAL_CONFIANZA", default=0.8)
TICKETS_TAMANO_MAXIMO = 10 * 1024 * 1024  # 10 MB
```

```bash
# .env — opción A: Gemini (tiene nivel gratuito; consigue la clave en Google AI Studio)
IA_API_KEY=tu-clave

# .env — opción B: todo en local y gratis con Ollama (https://ollama.com), sin enviar datos fuera
IA_BASE_URL=http://localhost:11434/v1/
IA_MODELO=<un modelo multimodal que hayas descargado con "ollama pull">
IA_API_KEY=ollama
```

> ⚠️ **Privacidad.** Un ticket contiene datos personales (dónde compras, a veces tu nombre o los últimos dígitos de la tarjeta). Antes de enviarlo a un proveedor externo **lee sus condiciones**: en los niveles gratuitos de algunos proveedores los datos pueden usarse para mejorar sus modelos. Si no te convence, usa Ollama o el nivel de pago. Y en cualquier caso, **envía el texto del OCR, no la imagen**, siempre que se pueda (es lo que hace este módulo).

> 💡 Los nombres de modelo cambian a menudo: consulta la lista actual en la documentación del proveedor y ponla en `IA_MODELO`. El código no depende del modelo concreto, pero sí de que admita *structured output* con JSON Schema (`response_format` con `strict`) y `temperature: 0`: un proveedor "compatible" que no lo admite responde `400`, y eso llega como `ErrorRespuestaIA`. Antes de cambiar de modelo, pruébalo con un ticket.

## 2. *Models*

```python
# tickets/models.py
import uuid
from pathlib import Path

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from finanzas.models import Cuenta, Movimiento
from hogares.models import Hogar


def ruta_ticket(instancia: "Ticket", nombre: str) -> str:
    """Nunca se usa el nombre que manda el cliente: evita colisiones, rutas raras y filtrar datos (módulo 20)."""
    return f"tickets/{instancia.hogar_id}/{uuid.uuid4().hex}{Path(nombre).suffix.lower()}"


class Ticket(ModeloConFechas):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", _("Pendiente")
        PROCESANDO = "procesando", _("Procesando")
        REVISAR = "revisar", _("Pendiente de revisión")
        PROCESADO = "procesado", _("Procesado")
        ERROR = "error", _("Error")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="tickets")
    cuenta = models.ForeignKey(Cuenta, on_delete=models.RESTRICT, related_name="tickets")
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    archivo = models.FileField(_("archivo"), upload_to=ruta_ticket)
    nombre_original = models.CharField(max_length=200)
    tipo = models.CharField(max_length=40)  # image/jpeg, image/png, application/pdf
    huella_archivo = models.CharField(max_length=64, editable=False)  # sha256 del contenido

    estado = models.CharField(max_length=12, choices=Estado, default=Estado.PENDIENTE)
    intentos = models.PositiveSmallIntegerField(default=0)
    texto_ocr = models.TextField(blank=True)
    datos_ia = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)  # Decimal y date → texto
    confianza = models.DecimalField(max_digits=3, decimal_places=2, null=True, blank=True)
    error = models.TextField(blank=True)
    procesado_en = models.DateTimeField(null=True, blank=True)
    movimiento = models.OneToOneField(
        Movimiento, on_delete=models.SET_NULL, null=True, blank=True, related_name="ticket"
    )

    class Meta:
        verbose_name = _("ticket")
        ordering = ["-creado"]
        indexes = [models.Index(fields=["hogar", "estado", "-creado"], name="ticket_hogar_estado")]
        constraints = [
            # el mismo archivo no se puede subir dos veces al mismo hogar
            models.UniqueConstraint(fields=["hogar", "huella_archivo"], name="ticket_archivo_unico_por_hogar"),
            models.CheckConstraint(
                condition=Q(confianza__isnull=True) | Q(confianza__gte=0, confianza__lte=1),
                name="ticket_confianza_0_1",
            ),
        ]

    def __str__(self):
        return f"Ticket {self.pk} ({self.get_estado_display()})"


class LineaTicket(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="lineas")
    orden = models.PositiveSmallIntegerField()
    descripcion = models.CharField(max_length=200)
    cantidad = models.DecimalField(max_digits=8, decimal_places=3, default=1)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    # GeneratedField (módulo 06): la base de datos calcula y guarda el importe; nunca se desincroniza
    importe = models.GeneratedField(
        expression=F("cantidad") * F("precio_unitario"),
        output_field=models.DecimalField(max_digits=12, decimal_places=2),
        db_persist=True,
    )

    class Meta:
        ordering = ["orden"]
        constraints = [models.UniqueConstraint(fields=["ticket", "orden"], name="linea_orden_unico")]

    def __str__(self):
        return self.descripcion
```

```bash
uv run python manage.py makemigrations tickets
uv run python manage.py migrate
```

Decisiones:

- **`ruta_ticket`**: el nombre que manda el cliente nunca llega al *storage*. Se usa un UUID y la extensión en minúsculas, dentro de una carpeta por hogar (útil para borrar los datos de un hogar o aplicar reglas de ciclo de vida en el *bucket*). El nombre original se guarda aparte, solo para mostrarlo.
- **`huella_archivo`** (*hash* SHA-256 del contenido) con *unique constraint* por hogar: subir dos veces la misma foto es un error frecuente (doble toque en el móvil, *retry* de la red) y la base de datos lo impide aunque dos *requests* lleguen a la vez (la *view* lo convierte en un 400, §8).
- **`intentos`**, **`error`**, **`procesado_en`**: lo que necesitas para depurar y para el *backoffice* (módulo 79).
- **`datos_ia` con `DjangoJSONEncoder`**: lo que devuelve la IA ya validado contiene `Decimal` y `date`, que el `json` estándar no sabe serializar.
- **`movimiento` `OneToOneField` con `SET_NULL`**: un ticket genera como mucho un gasto; si borras el gasto el ticket se queda (y al revés, lo decide el *service* `borrar`). Desde el movimiento: `movimiento.ticket`.
- **`LineaTicket.importe` es un `GeneratedField`** (módulo 06): PostgreSQL calcula `cantidad × precio_unitario` al guardar. No se puede desincronizar y se puede filtrar y usar en *aggregations* como cualquier columna. Fíjate en que `bulk_create` no lo necesita: lo rellena la base de datos.
- ***Index* `(hogar, estado, -creado)`**: es exactamente la *query* de la cola de revisión (`?estado=revisar`, más recientes primero).

## 3. OCR: leer el ticket

```python
# tickets/ocr.py
"""Lectura del ticket: texto con Tesseract (imágenes) o la capa de texto del PDF.

Todo es local y gratis. Se ejecuta en el worker de la cola "ocr" (CPU), nunca en la petición.
"""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageOps

MIN_CARACTERES = 40  # por debajo, el OCR no ha leído nada útil
LADO_MINIMO = 1500  # Tesseract lee mal el texto pequeño: se amplía la imagen
# Techos de lo que FABRICAMOS nosotros: MAX_IMAGE_PIXELS de Pillow mira el archivo subido, no la imagen ampliada ni
# la página renderizada. Sin ellos, un PNG de 50 × 50.000 px (unos KB, 2,5 megapíxeles: pasa todos los controles) se
# ampliaría ×30 hasta 1500 × 1.500.000 px (más de 2 GB en memoria), y un PDF con una página de 5 × 5 metros
# renderizado a 200 ppp, igual. El worker moriría por memoria y, con reject_on_worker_lost, el mensaje volvería a la cola
FACTOR_MAXIMO = 4
MAX_PIXELES = 40_000_000  # 40 megapíxeles en escala de grises: 40 MB, de sobra para un ticket a 300 ppp
MAX_LADO_PDF = 6000  # px de la página renderizada (un A4 a 200 ppp son 1654 × 2339)


@dataclass
class Lectura:
    texto: str
    imagen_png: bytes  # la imagen que se ha leído (por si hay que enviársela a la IA)

    @property
    def es_util(self) -> bool:
        return len(self.texto.strip()) >= MIN_CARACTERES


def _preparar(imagen: Image.Image) -> Image.Image:
    imagen = ImageOps.exif_transpose(imagen)  # fotos del móvil giradas
    imagen = ImageOps.grayscale(imagen)
    imagen = ImageOps.autocontrast(imagen, cutoff=1)
    if (lado := min(imagen.size)) < LADO_MINIMO:
        # Ampliar, pero con techo: como mucho ×4, y nunca más de MAX_PIXELES en total
        factor = min(LADO_MINIMO / lado, FACTOR_MAXIMO, (MAX_PIXELES / (imagen.width * imagen.height)) ** 0.5)
        if factor > 1:
            ancho, alto = round(imagen.width * factor), round(imagen.height * factor)
            imagen = imagen.resize((ancho, alto), Image.Resampling.LANCZOS)
    return imagen


def _escala(pagina) -> float:
    """200 ppp, salvo que la página sea enorme: entonces, la que deja su lado mayor en MAX_LADO_PDF."""
    ancho, alto = pagina.get_size()  # en puntos (1/72 de pulgada)
    return min(200 / 72, MAX_LADO_PDF / max(ancho, alto, 1))


def _png(imagen: Image.Image) -> bytes:
    salida = io.BytesIO()
    imagen.save(salida, format="PNG", optimize=True)
    return salida.getvalue()


def leer_imagen(contenido: bytes) -> Lectura:
    with Image.open(io.BytesIO(contenido)) as original:
        imagen = _preparar(original)
    # --psm 4: una columna de texto de tamaños variables (justo un ticket)
    texto = pytesseract.image_to_string(imagen, lang="spa", config="--psm 4", timeout=60)
    return Lectura(texto=texto, imagen_png=_png(imagen))


def leer_pdf(contenido: bytes) -> Lectura:
    pdf = pdfium.PdfDocument(contenido)
    try:
        pagina = pdf[0]
        texto = pagina.get_textpage().get_text_range()  # ticket electrónico: ya trae texto
        imagen = pagina.render(scale=_escala(pagina)).to_pil()  # 200 ppp, con techo
        if len(texto.strip()) < MIN_CARACTERES:  # PDF escaneado: no hay capa de texto → OCR
            return leer_imagen(_png(imagen))
        return Lectura(texto=texto, imagen_png=_png(imagen))
    finally:
        pdf.close()


def leer(contenido: bytes, tipo: str) -> Lectura:
    return leer_pdf(contenido) if tipo == "application/pdf" else leer_imagen(contenido)
```

- ***Preprocessing***: girar según el EXIF (las fotos del móvil vienen "tumbadas" con una etiqueta que dice cómo girarlas), escala de grises, autocontraste y ampliar si la imagen es pequeña. Son cuatro líneas que mejoran mucho la lectura de Tesseract, que está pensado para texto impreso de unos 300 ppp.
- **Techos en lo que fabricamos nosotros.** `Image.MAX_IMAGE_PIXELS` (§8) protege del archivo **subido**, no de lo que hace el código después. Sin techo, ampliar "lo que haga falta" convertiría un PNG de 50 × 50.000 px (unos KB, 2,5 megapíxeles, pasa todos los controles) en 1500 × 1.500.000 px: más de 2 GB de memoria antes de llegar a Tesseract. Y una página de PDF de 5 × 5 metros, renderizada a 200 ppp, igual. Por eso `FACTOR_MAXIMO`, `MAX_PIXELES` y `_escala()`. Si el *worker* muere por memoria, el mensaje vuelve a la cola (`reject_on_worker_lost`, módulo 71) y otro *worker* muere con él: un *poison message*. El techo lo corta antes. La segunda red, que el proyecto no tiene, sería contar las entregas (`intentos`) y pasar el ticket a `error` a partir de la tercera.
- **`--psm 4`** (*page segmentation mode*): "una columna de texto de tamaños variables", que es justo un ticket. El modo por defecto (3) intenta detectar columnas y a veces mezcla precios y descripciones.
- **`timeout=60`**: una imagen patológica no debe bloquear el *worker* para siempre (además del `CELERY_TASK_TIME_LIMIT` del módulo 71).
- **PDF**: un ticket electrónico (el que te envía el comercio por email) ya trae **capa de texto**: se extrae sin OCR, en milisegundos y sin errores. Si no la tiene (un escaneo), se hace *render* de la página y se pasa por Tesseract.
- **`Lectura.es_util`**: si el OCR apenas ha leído nada (foto movida, ticket térmico desvaído), se conserva la imagen para dársela a la IA (los modelos multimodales leen imágenes directamente).

Pruébalo en el *shell* con cualquier foto de un ticket:

```python
>>> from tickets import ocr
>>> print(ocr.leer(open("ticket.jpg", "rb").read(), "image/jpeg").texto)
MERCADONA S.A.
NIF A-46103834
...
TOTAL 4,85
```

## 4. *Refactor*: reconocer comercios y sugerir categorías

`finanzas/services/comercios.py` (módulo 73) ya reconoce el comercio de un movimiento. Los tickets necesitan dos cosas más: dar de alta el comercio que lee la IA si el hogar aún no lo tiene, y sugerir una categoría. El archivo queda así:

```python
# finanzas/services/comercios.py
from django.contrib.postgres.search import TrigramSimilarity
from django.db import IntegrityError, transaction
from django.db.models import Count

from ..models import Categoria, Comercio, Movimiento
from ..normalizacion import normalizar

SIMILITUD_MINIMA = 0.4


def reconocer_comercio(hogar, texto: str) -> Comercio | None:
    """El comercio del hogar más parecido al texto ("MERCADONA S.A. 1234" → Mercadona), o None. Solo los de ESE hogar:
    los comercios son de cada hogar (módulo 70).

    El filtro `trigram_similar` (operador % de pg_trgm) es el que aprovecha el índice GIN del módulo 72;
    la anotación solo sirve para ordenar los candidatos.
    """
    normalizado = normalizar(texto)
    if not normalizado:
        return None
    return (
        Comercio.objects.filter(hogar=hogar, nombre_normalizado__trigram_similar=normalizado)
        .annotate(sim=TrigramSimilarity("nombre_normalizado", normalizado))
        .filter(sim__gte=SIMILITUD_MINIMA)
        .order_by("-sim")
        .first()
    )


def reconocer_o_crear_comercio(hogar, nombre: str, nif: str = "") -> Comercio | None:
    if not normalizar(nombre):
        return None
    if comercio := reconocer_comercio(hogar, nombre):
        return comercio
    try:
        with transaction.atomic():  # savepoint: si otro proceso lo crea a la vez, la restricción única salta
            return Comercio.objects.create(hogar=hogar, nombre=nombre.strip()[:120], nif=nif)
    except IntegrityError:
        return Comercio.objects.get(hogar=hogar, nombre_normalizado=normalizar(nombre))


def sugerir_categoria(hogar, comercio: Comercio | None, nombre_sugerido: str = "") -> Categoria | None:
    """1º lo que este hogar suele elegir para ese comercio; 2º la categoría que propone la IA."""
    if comercio is not None:
        habitual = (
            Movimiento.objects.filter(hogar=hogar, comercio=comercio, categoria__isnull=False, revisado=True)
            .values("categoria")
            .annotate(veces=Count("id"))
            .order_by("-veces", "categoria")  # a igualdad de veces, siempre la misma (la más antigua)
            .first()
        )
        if habitual:
            return Categoria.objects.get(pk=habitual["categoria"])
    if nombre_sugerido:
        return Categoria.objects.filter(hogar=hogar, nombre__iexact=nombre_sugerido).first()
    return None
```

- **Siempre con el hogar**: `reconocer_comercio(hogar, texto)` (módulo 73) y `reconocer_o_crear_comercio(hogar, nombre)` solo miran y crean los comercios de ese hogar (módulo 72, §9). El "Mercadona" de otro hogar no se reconoce aquí, y lo que lee la IA en un ticket no sale del hogar que lo subió.
- **Crear sin duplicar**: `(hogar, nombre_normalizado)` es único (`comercio_unico_por_hogar`, módulo 72): si dos *workers* crean "Mercadona" a la vez, uno recibe `IntegrityError` y lo lee. El `transaction.atomic()` interior es un *savepoint*: sin él, el error rompería la *transaction* exterior (`aplicar` se ejecuta dentro de una).
- **La categoría la decide primero el hogar**: si en este hogar los gastos de Mercadona se suelen apuntar en "Comida", eso pesa más que lo que diga la IA. Es "aprendizaje" sin ningún modelo de IA: una *aggregation* (`values` + `annotate(Count)`, módulo 07) sobre los movimientos **revisados** (los que un humano ha validado).

```python
# finanzas/tests/test_modelo.py (añadido)
from finanzas.services.comercios import reconocer_comercio, reconocer_o_crear_comercio


def test_los_comercios_son_de_cada_hogar():
    """Módulo 70: el hogar es el tenant. Lo que confirma un hogar (de un ticket: un nombre que lee la IA) ni se
    reconoce en otro ni choca con el suyo."""
    nuestro, otro = HogarFactory(), HogarFactory()
    clinica = reconocer_o_crear_comercio(nuestro, "Clínica Dental Dra. Pérez")
    assert reconocer_comercio(otro, "CLINICA DENTAL DRA PEREZ") is None
    suya = reconocer_o_crear_comercio(otro, "Clínica Dental Dra. Pérez")  # el mismo nombre, otra fila
    assert suya.pk != clinica.pk and reconocer_comercio(nuestro, "clinica dental") == clinica
```

## 5. El cliente de IA

Primero, el *circuit breaker* del módulo 27 pasa a `core`, porque lo usará cualquier integración. Es el de tres estados: cerrado, abierto y **semiabierto** (*half-open*), con el estado en la *cache* (Redis) para que lo compartan todos los procesos:

```python
# core/circuito.py
"""Circuit breaker compartido entre procesos (estado en la caché/Redis). Visto en el módulo 27."""

from django.core.cache import cache


class CircuitoAbierto(Exception):
    pass


class CircuitBreaker:
    """CLOSED → (umbral fallos seguidos) → OPEN → (enfriamiento) → HALF-OPEN: una sola llamada de prueba.

    El estado vive en la caché (Redis), así que lo comparten todos los procesos.

    `cuentan`: las excepciones que dicen "el servicio no está" (por defecto, todas). Las demás pasan sin tocar el
    contador: un ticket ilegible (la IA contesta, pero con un JSON que no vale) no es un proveedor caído, y cinco de
    un mismo usuario en dos minutos abrirían el circuito para TODOS los hogares.
    """

    def __init__(
        self, nombre: str, umbral: int = 5, enfriamiento: int = 60, cuentan: tuple[type[Exception], ...] = (Exception,)
    ):
        self.clave_fallos = f"cb:{nombre}:fallos"
        self.clave_abierto = f"cb:{nombre}:abierto"  # existe mientras está abierto (TTL)
        self.clave_por_probar = f"cb:{nombre}:por_probar"  # se abrió y aún no ha vuelto a cerrar
        self.clave_probando = f"cb:{nombre}:probando"  # la llamada de prueba en curso
        self.umbral, self.enfriamiento, self.cuentan = umbral, enfriamiento, cuentan

    @property
    def abierto(self) -> bool:
        return bool(cache.get(self.clave_abierto))

    def llamar(self, funcion, *args, **kwargs):
        if self.abierto:
            raise CircuitoAbierto(self.clave_abierto)
        semiabierto = bool(cache.get(self.clave_por_probar))
        # cache.add es atómico: de todas las llamadas que llegan a la vez, solo una prueba
        if semiabierto and not cache.add(self.clave_probando, True, timeout=self.enfriamiento):
            raise CircuitoAbierto(self.clave_probando)
        try:
            resultado = funcion(*args, **kwargs)
        except self.cuentan:
            if semiabierto:
                self._abrir(self.enfriamiento)  # la prueba falla: abierto otra vez, sin esperar a `umbral` fallos
                raise
            cache.add(self.clave_fallos, 0, timeout=self.enfriamiento)  # crea el contador si no existe
            if cache.incr(self.clave_fallos) >= self.umbral:  # incremento atómico en Redis
                self._abrir(self.enfriamiento)
            raise
        except Exception:
            self._contesto(semiabierto)  # contestó (mal, pero contestó): para el circuito es una llamada buena
            raise
        self._contesto(semiabierto)
        return resultado

    def _contesto(self, semiabierto: bool) -> None:
        if semiabierto:  # la prueba ha salido bien: cerrado
            cache.delete_many([self.clave_fallos, self.clave_por_probar, self.clave_probando])
        else:  # una llamada que empezó antes de abrirse no cierra nada: solo pone a cero los fallos
            cache.delete(self.clave_fallos)

    def _abrir(self, segundos: float) -> None:
        cache.set(self.clave_abierto, True, timeout=max(1, round(segundos)))
        cache.set(self.clave_por_probar, True, timeout=None)  # al caducar 'abierto': semiabierto
        cache.delete_many([self.clave_fallos, self.clave_probando])
```

El estado son cuatro claves en la *cache*:

| Clave | Existe cuando… | La crea | La borra |
|---|---|---|---|
| `fallos` | hay fallos seguidos sin llegar al umbral | el primer fallo (`add` + `incr`) | una llamada que contesta, o `_abrir` |
| `abierto` | el circuito está abierto (su TTL es el enfriamiento) | `_abrir` | caduca sola |
| `por_probar` | se abrió y aún no ha vuelto a cerrarse | `_abrir` | la prueba que sale bien |
| `probando` | hay una llamada de prueba en curso | la primera llamada en semiabierto (`cache.add`) | la prueba, salga bien (`_contesto`) o mal (`_abrir`) |

Y de esas claves salen los tres estados:

| Estado | Claves | Qué hace `llamar` |
|---|---|---|
| Cerrado | ni `abierto` ni `por_probar` | llama; si falla, suma a `fallos` y, al llegar a `umbral`, abre |
| Abierto | `abierto` | `CircuitoAbierto` sin llamar |
| Semiabierto | `por_probar`, sin `abierto` (caducó) | solo una llamada consigue `probando` y hace de prueba; las demás, `CircuitoAbierto` |

- **Al terminar el enfriamiento no deja pasar a todos de golpe.** Si la IA sigue caída, serían cientos de llamadas a la vez contra ella. `cache.add` es atómico en Redis: de las llamadas que llegan, solo **una** consigue `probando`. Si sale bien, el circuito se cierra; si falla, se abre otra vez en el acto, sin esperar a otros `umbral` fallos.
- **No todo fallo cuenta (`cuentan`).** El circuito protege de un **servicio caído**, no de un ticket que el modelo no entiende. Si un JSON inservible (`ErrorRespuestaIA`) sumara como un 503, cinco tickets borrosos de una misma persona en dos minutos abrirían el circuito para **todos** los hogares. Una respuesta mala sigue siendo una respuesta: el servicio está, y en semiabierto cierra el circuito.

Y el cliente:

```python
# tickets/ia.py
"""Cliente de IA: convierte el texto (y si hace falta la imagen) de un ticket en datos estructurados.

Habla el formato *Chat Completions* de OpenAI, que hoy entienden casi todos los proveedores
(Gemini, OpenAI, Mistral, Groq…) y también Ollama en local. Cambiar de proveedor = cambiar
IA_BASE_URL, IA_MODELO e IA_API_KEY. El resto del proyecto solo conoce `extraer_ticket()`.
"""

import base64
import functools
import json
import logging
from decimal import ROUND_HALF_UP, Decimal

import httpx
from django.conf import settings
from rest_framework import serializers

from core.circuito import CircuitBreaker


class ErrorIA(Exception):
    pass


class ErrorTransitorioIA(ErrorIA):
    """Timeout, 429, 5xx, red: tiene sentido reintentar más tarde."""


class ErrorRespuestaIA(ErrorIA):
    """La IA respondió, pero algo no cuadra (JSON inválido, datos imposibles, 4xx): reintentar no ayuda."""


class ErrorConfiguracionIA(ErrorIA):
    """401/403/404: la clave, la URL o el modelo están mal configurados. No es cosa del ticket (todos fallarían):
    el ticket va a `error` (se puede reprocesar cuando se arregle) y queda en el log como error, para la alerta."""


logger = logging.getLogger(__name__)


# Solo cuenta lo transitorio: un ErrorRespuestaIA (un ticket que el modelo no entiende) es culpa del ticket
breaker_ia = CircuitBreaker("ia", umbral=5, enfriamiento=120, cuentan=(ErrorTransitorioIA,))

INSTRUCCIONES = """Extraes datos de tickets de compra (normalmente españoles) a partir del texto de un OCR,
que puede tener errores de lectura. Reglas:
- comercio: nombre comercial corto, sin forma jurídica ni dirección ("Mercadona", no "MERCADONA S.A. C/ Mayor 3").
- fecha: AAAA-MM-DD; las fechas españolas vienen como DD/MM/AAAA. Cadena vacía si no aparece.
- total: el importe TOTAL pagado, positivo, con punto decimal. null si no lo encuentras.
- lineas: los productos con cantidad y precio unitario; no incluyas subtotales, IVA ni el total.
- categoria: una de las categorías permitidas, o cadena vacía si ninguna encaja.
- confianza: de 0 a 1, cuánto te fías de comercio, fecha y total. Baja si el texto está muy dañado.
No inventes datos: si algo no aparece, déjalo vacío."""


def esquema(categorias: list[str]) -> dict:
    """JSON Schema de la respuesta. Las categorías del hogar van como enum: la IA no puede inventarlas."""
    linea = {
        "type": "object",
        "properties": {
            "descripcion": {"type": "string"},
            "cantidad": {"type": "number"},
            "precio_unitario": {"type": "number"},
        },
        "required": ["descripcion", "cantidad", "precio_unitario"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "comercio": {"type": "string"},
            "nif": {"type": "string"},
            "fecha": {"type": "string"},
            "total": {"type": ["number", "null"]},
            "moneda": {"type": "string"},
            "categoria": {"type": "string", "enum": [*categorias, ""]},
            "lineas": {"type": "array", "items": linea},
            "confianza": {"type": "number"},
        },
        "required": ["comercio", "nif", "fecha", "total", "moneda", "categoria", "lineas", "confianza"],
        "additionalProperties": False,
    }


# ── Validación: la salida de la IA es una entrada externa más; se valida igual que una petición ──
class DecimalRedondeado(serializers.DecimalField):
    """Redondea en vez de rechazar: un LLM devuelve 4.849999 donde el ticket dice 4,85.

    El parámetro `rounding` de DecimalField no basta: DRF comprueba los decimales ANTES de redondear.
    """

    def validate_precision(self, valor):
        return super().validate_precision(valor.quantize(Decimal(1).scaleb(-self.decimal_places), ROUND_HALF_UP))


class LineaIASerializer(serializers.Serializer):
    descripcion = serializers.CharField(max_length=200)
    cantidad = DecimalRedondeado(max_digits=8, decimal_places=3, min_value=Decimal("0.001"))
    precio_unitario = DecimalRedondeado(max_digits=10, decimal_places=2)


class DatosTicketSerializer(serializers.Serializer):
    comercio = serializers.CharField(max_length=120, allow_blank=True, trim_whitespace=True)
    nif = serializers.CharField(max_length=15, allow_blank=True, required=False, default="")
    fecha = serializers.DateField(allow_null=True)
    total = DecimalRedondeado(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), allow_null=True)
    moneda = serializers.CharField(max_length=3, required=False, default="EUR")
    categoria = serializers.CharField(max_length=60, allow_blank=True, required=False, default="")
    lineas = LineaIASerializer(many=True, required=False, default=list)
    confianza = serializers.FloatField(min_value=0, max_value=1)

    def to_internal_value(self, datos):
        if isinstance(datos, dict) and datos.get("fecha") == "":
            datos = {**datos, "fecha": None}
        return super().to_internal_value(datos)


def validar(datos) -> dict:
    s = DatosTicketSerializer(data=datos)
    if not s.is_valid():
        raise ErrorRespuestaIA(f"Datos de la IA no válidos: {s.errors}")
    return s.validated_data


class ClienteIA:
    def __init__(self, *, base_url: str, api_key: str, modelo: str, timeout: float = 30.0, compartido=False):
        self.modelo = modelo
        self._compartido = compartido
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(timeout, connect=5.0),
        )

    @classmethod
    def desde_settings(cls) -> "ClienteIA":
        """El cliente del proceso: se crea una vez y lo reutilizan todos los tickets.

        Crear un httpx.Client no es gratis (carga los certificados y prepara el contexto TLS: decenas de ms),
        y reutilizarlo mantiene la conexión abierta (keep-alive): con la IA real, por HTTPS, cada llamada se
        ahorra además el saludo TLS. Se crea en el primer uso, ya dentro del proceso hijo de Celery: una
        conexión abierta antes del fork quedaría compartida entre procesos.
        """
        return _cliente_del_proceso(settings.IA_BASE_URL, settings.IA_API_KEY, settings.IA_MODELO, settings.IA_TIMEOUT)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if not self._compartido:  # el del proceso vive mientras viva el proceso
            self._http.close()

    def extraer_ticket(self, texto: str, categorias: list[str], imagen_png: bytes | None = None) -> dict:
        contenido: list[dict] = [
            {"type": "text", "text": f"Categorías permitidas: {', '.join(categorias)}\n\nTexto del ticket:\n{texto}"}
        ]
        if imagen_png:  # el OCR no ha leído nada útil: que la IA mire la imagen (modelos multimodales)
            datos_url = "data:image/png;base64," + base64.b64encode(imagen_png).decode()
            contenido.append({"type": "image_url", "image_url": {"url": datos_url}})
        cuerpo = {
            "model": self.modelo,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": INSTRUCCIONES},
                {"role": "user", "content": contenido},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "ticket", "strict": True, "schema": esquema(categorias)},
            },
        }
        return validar(self._enviar(cuerpo))

    def _enviar(self, cuerpo: dict) -> dict:
        try:
            r = self._http.post("chat/completions", json=cuerpo)
        except httpx.TransportError as e:  # timeouts, conexión rechazada, DNS…
            raise ErrorTransitorioIA(f"Error de red: {e.__class__.__name__}") from e
        if r.status_code == 429 or r.status_code >= 500:
            raise ErrorTransitorioIA(f"HTTP {r.status_code}")
        # El cuerpo del error, al log y no al ticket: el usuario lo vería (TicketSerializer.error), y algunos
        # proveedores ponen ahí parte de la clave enmascarada, el proyecto o el modelo
        if r.status_code in (401, 403, 404):
            logger.error("IA mal configurada (HTTP %s): %s", r.status_code, r.text[:300])
            raise ErrorConfiguracionIA(f"HTTP {r.status_code}")
        if r.is_error:  # un 400: la petición no le vale (un JSON Schema que no admite, por ejemplo)
            logger.warning("La IA rechaza la petición (HTTP %s): %s", r.status_code, r.text[:300])
            raise ErrorRespuestaIA(f"HTTP {r.status_code}")
        try:
            return json.loads(r.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ErrorRespuestaIA("La respuesta no contiene un JSON válido") from e


@functools.lru_cache(maxsize=4)  # uno por configuración (en los tests, settings cambia entre pruebas)
def _cliente_del_proceso(base_url: str, api_key: str, modelo: str, timeout: float) -> ClienteIA:
    return ClienteIA(base_url=base_url, api_key=api_key, modelo=modelo, timeout=timeout, compartido=True)
```

Lo importante:

1. ***Structured output*** (`response_format` con `json_schema` y `strict`): en lugar de pedir "devuélveme un JSON, por favor" y rezar, se le da a la API un JSON Schema y el proveedor restringe la generación para que la respuesta lo cumpla. Las **categorías del hogar van como `enum`**: la IA no puede inventarse "Alimentación" si el hogar la llama "Comida".
2. **`temperature: 0`**: queremos extracción, no creatividad.
3. **La respuesta de la IA es una entrada externa más** y se valida con un *serializer* de DRF, igual que una *request* (módulo 33). El *schema* garantiza la *forma*; el *serializer* garantiza los *valores* (fecha real, total positivo, confianza entre 0 y 1).
4. **Clasificar los errores** decide qué se hace después:

| Qué pasa | *Exception* | Qué hace la *task* |
|---|---|---|
| *Timeout*, red, `429`, `5xx` | `ErrorTransitorioIA` | *Retry* más tarde (*backoff*) |
| Circuito abierto (*open circuit*: demasiados fallos seguidos) | `CircuitoAbierto` | *Retry* cuando se enfríe, **sin llamar** |
| `401`/`403`/`404` | `ErrorConfiguracionIA` | Sin *retry*: es la configuración (clave, modelo). El ticket pasa a `error` con un mensaje neutro y se reprocesa cuando se arregle |
| `400` | `ErrorRespuestaIA` | Sin *retry*: a la IA no le vale esta petición (la imagen, el *schema*). El ticket pasa a `revisar` |
| JSON inválido, datos imposibles | `ErrorRespuestaIA` | Sin *retry*: a `revisar`, el usuario lo completa a mano |

5. **Un cliente HTTP por proceso** (`desde_settings`): el `httpx.Client` se crea la primera vez y lo reutilizan todos los tickets que procese ese *worker*. Crear uno no es gratis (carga los certificados y prepara el contexto TLS: 🔎 medido, entre 30 y 70 ms en la máquina del curso), y uno reutilizado mantiene la conexión abierta (*keep-alive*): con la IA real, por HTTPS, cada ticket se ahorra además el saludo TCP (*Transmission Control Protocol*) + TLS. `functools.lru_cache` guarda uno por configuración (en los tests, `settings` cambia entre pruebas); se crea en el primer uso, ya dentro del proceso hijo de Celery (una conexión abierta antes del *fork* quedaría compartida entre procesos), y el `with` de `procesar()` no lo cierra (`compartido=True`). Un cliente propio, como el de los tests, sí se cierra al salir del `with`.

> 🔎 **Comprobado:** el parámetro `rounding` de `serializers.DecimalField` **no** evita el error "Asegúrese de que no haya más de 2 decimales": DRF valida los decimales *antes* de redondear (`quantize(validate_precision(valor))`). Un LLM devuelve a menudo `4.849999` en lugar de `4.85`, así que `DecimalRedondeado` redondea antes de validar.

> 💡 **¿Y tenacity (módulo 27)?** Aquí los *retries* los hace **Celery**, no el cliente. Un *retry* con tenacity duerme *dentro* del *worker*, ocupándolo; `self.retry` de Celery devuelve el mensaje a RabbitMQ con un retardo y deja el *worker* libre para otros tickets. Reintentar en las dos capas multiplicaría las llamadas (3 × 6 = 18 por ticket).

## 6. *Services*: la *state machine*

```python
# tickets/exceptions.py
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class EstadoNoPermitido(ErrorDeDominio):
    codigo = "ticket_estado_no_permitido"
    mensaje = _("El ticket no está en un estado que permita esta operación.")
```

```python
# tickets/signals.py
from django.dispatch import Signal

# Se emite al terminar el pipeline (con éxito, para revisar o con error).
# Argumentos: ticket. El módulo 76 lo conecta con las notificaciones en tiempo real.
ticket_terminado = Signal()
```

```python
# tickets/services.py
"""Ciclo de vida de un ticket. Toda transición de estado pasa por aquí (nunca `ticket.estado = …` en una vista).

pendiente ──▶ procesando ──▶ procesado
    ▲             │   └────▶ revisar ──(confirmar)──▶ procesado
    │             └────────▶ error
    └──────── (reprocesar) ── revisar / error
"""

from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.forms.models import model_to_dict
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.auditoria import registrar
from core.models import RegistroAuditoria
from finanzas.models import Movimiento
from finanzas.services.comercios import reconocer_comercio, reconocer_o_crear_comercio, sugerir_categoria

from . import ocr
from .exceptions import EstadoNoPermitido
from .ia import ClienteIA, breaker_ia
from .models import LineaTicket, Ticket
from .signals import ticket_terminado

E = Ticket.Estado
TOLERANCIA_SUMA = Decimal("0.05")


def _encolar(ticket_id: int) -> None:
    from .tasks import procesar_ticket  # evita la importación circular tasks ↔ services

    # on_commit: si la transacción se deshace, no se encola nada; y el worker nunca lee un ticket aún sin guardar
    transaction.on_commit(lambda: procesar_ticket.delay(ticket_id))


def _terminado(ticket: Ticket) -> None:
    # send_robust y no send: el ticket ya está guardado; si un receiver falla (Redis caído), se registra el error y
    # los demás receivers se ejecutan igual. Con send(), la excepción llegaría hasta el worker (módulo 76 lo amplía)
    transaction.on_commit(lambda: ticket_terminado.send_robust(sender=Ticket, ticket=ticket))


# ── 1. Subida ──
def subir(*, hogar, cuenta, archivo, tipo: str, huella_archivo: str, usuario) -> Ticket:
    ticket = Ticket.objects.create(
        hogar=hogar,
        cuenta=cuenta,
        subido_por=usuario,
        archivo=archivo,
        nombre_original=archivo.name[:200],
        tipo=tipo,
        huella_archivo=huella_archivo,
    )
    _encolar(ticket.pk)
    return ticket


# ── 2. Procesado (lo llama la tarea de Celery) ──
def empezar(ticket_id: int) -> Ticket | None:
    """Reclama el ticket con un UPDATE condicional (atómico). None si ya no hay nada que hacer.

    Se admite `procesando` para que los reintentos de la tarea puedan continuar.
    """
    reclamado = Ticket.objects.filter(pk=ticket_id, estado__in=[E.PENDIENTE, E.PROCESANDO]).update(
        estado=E.PROCESANDO, intentos=F("intentos") + 1, error="", actualizado=timezone.now()  # update() no toca auto_now
    )
    return Ticket.objects.select_related("hogar").get(pk=ticket_id) if reclamado else None


def leer(ticket: Ticket) -> tuple[str, bytes | None]:
    """Texto del ticket (reutiliza el de un intento anterior) y la imagen si el OCR no ha servido."""
    if len(ticket.texto_ocr.strip()) >= ocr.MIN_CARACTERES:
        return ticket.texto_ocr, None
    with ticket.archivo.open("rb") as f:
        lectura = ocr.leer(f.read(), ticket.tipo)
    Ticket.objects.filter(pk=ticket.pk).update(texto_ocr=lectura.texto)
    ticket.texto_ocr = lectura.texto
    return lectura.texto, None if lectura.es_util else lectura.imagen_png


def procesar(ticket: Ticket) -> Ticket:
    texto, imagen = leer(ticket)
    categorias = list(ticket.hogar.categorias.values_list("nombre", flat=True))
    with ClienteIA.desde_settings() as cliente:
        datos = breaker_ia.llamar(cliente.extraer_ticket, texto, categorias, imagen)
    return aplicar(ticket.pk, datos)


def motivos_de_revision(datos: dict, hogar) -> list[str]:
    motivos = []
    hoy = timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria))  # el "hoy" del hogar, no el del servidor
    if datos["confianza"] < settings.TICKETS_UMBRAL_CONFIANZA:
        motivos.append(f"La IA no está segura ({datos['confianza']:.2f}).")
    if datos["total"] is None:
        motivos.append("No se ha encontrado el total.")
    if datos["fecha"] is None:
        motivos.append("No se ha encontrado la fecha.")
    elif not hoy - timedelta(days=365) <= datos["fecha"] <= hoy:
        motivos.append("La fecha no es plausible.")
    if not datos["comercio"]:
        motivos.append("No se ha encontrado el comercio.")
    if datos["lineas"] and datos["total"] is not None:
        suma = sum(linea["cantidad"] * linea["precio_unitario"] for linea in datos["lineas"])
        if abs(suma - datos["total"]) > TOLERANCIA_SUMA:
            motivos.append(f"Las líneas suman {suma:.2f} y el total es {datos['total']}.")
    return motivos


@transaction.atomic
def aplicar(ticket_id: int, datos: dict) -> Ticket:
    """Guarda lo extraído y crea el gasto. El bloqueo hace que una entrega duplicada de la tarea no cree otro."""
    ticket = Ticket.objects.select_for_update().select_related("hogar", "cuenta").get(pk=ticket_id)
    if ticket.estado != E.PROCESANDO:
        return ticket  # otro worker ya lo terminó

    ticket.lineas.all().delete()
    LineaTicket.objects.bulk_create(
        LineaTicket(
            ticket=ticket,
            orden=i,
            descripcion=linea["descripcion"],
            cantidad=linea["cantidad"],
            precio_unitario=linea["precio_unitario"],
        )
        for i, linea in enumerate(datos["lineas"], start=1)
    )
    comercio = reconocer_o_crear_comercio(ticket.hogar, datos["comercio"], datos.get("nif", ""))
    motivos = motivos_de_revision(datos, ticket.hogar)

    if datos["total"] is not None:  # sin total no se puede crear el gasto: el usuario lo completará
        ticket.movimiento = Movimiento.objects.create(
            hogar=ticket.hogar,
            cuenta=ticket.cuenta,
            fecha=datos["fecha"] or timezone.localdate(timezone=ZoneInfo(ticket.hogar.zona_horaria)),
            importe=-datos["total"],
            concepto=(comercio.nombre if comercio else datos["comercio"]) or "Ticket",
            comercio=comercio,
            categoria=sugerir_categoria(ticket.hogar, comercio, datos["categoria"]),
            origen=Movimiento.Origen.TICKET,
            revisado=not motivos,
            creado_por=ticket.subido_por,
        )

    ticket.datos_ia = datos
    ticket.confianza = Decimal(str(round(datos["confianza"], 2)))
    ticket.estado = E.REVISAR if motivos else E.PROCESADO
    ticket.error = "\n".join(motivos)
    ticket.procesado_en = timezone.now()
    ticket.save()
    _terminado(ticket)
    return ticket


def marcar_error(ticket_id: int, mensaje: str, estado: str = E.ERROR) -> None:
    """Termina sin gasto: `error` (se puede reprocesar) o `revisar` (el usuario introduce los datos a mano)."""
    with transaction.atomic():
        actualizados = Ticket.objects.filter(pk=ticket_id, estado__in=[E.PENDIENTE, E.PROCESANDO]).update(
            estado=estado, error=mensaje[:1000], procesado_en=timezone.now()
        )
        if actualizados:
            _terminado(Ticket.objects.get(pk=ticket_id))


# ── 3. Acciones del usuario ──
@transaction.atomic
def confirmar(ticket: Ticket, *, datos: dict, usuario) -> Ticket:
    """El usuario revisa (y corrige) lo que propuso la IA. Crea o actualiza el gasto y lo marca como revisado."""
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if ticket.estado != E.REVISAR:
        raise EstadoNoPermitido()
    campos = {
        "fecha": datos["fecha"],
        "importe": -datos["total"],
        "concepto": datos["concepto"],
        "categoria": datos.get("categoria"),
        "revisado": True,
    }
    if (mov := ticket.movimiento) is not None:
        antes = model_to_dict(mov)
        for campo, valor in campos.items():
            setattr(mov, campo, valor)
        mov.save()
        registrar(mov, RegistroAuditoria.Accion.MODIFICAR, usuario, antes=antes)
    else:
        mov = Movimiento.objects.create(
            hogar_id=ticket.hogar_id,
            cuenta_id=ticket.cuenta_id,
            origen=Movimiento.Origen.TICKET,
            creado_por=usuario,
            comercio=reconocer_comercio(ticket.hogar, datos["concepto"]),  # texto libre: reconocer, nunca dar de alta
            **campos,
        )
        registrar(mov, RegistroAuditoria.Accion.CREAR, usuario)
    ticket.movimiento = mov
    ticket.estado = E.PROCESADO
    ticket.save(update_fields=["movimiento", "estado", "actualizado"])
    return ticket


@transaction.atomic
def reprocesar(ticket: Ticket, *, repetir_ocr: bool = False) -> Ticket:
    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if ticket.estado not in (E.REVISAR, E.ERROR):
        raise EstadoNoPermitido()
    if ticket.movimiento is not None and ticket.movimiento.revisado:
        # Alguien ya lo corrigió (desde la lista de movimientos): reprocesar crearía OTRO gasto al lado del bueno
        raise EstadoNoPermitido(_("Su gasto ya está revisado: corrígelo desde los movimientos."))
    if ticket.movimiento is not None:
        ticket.movimiento.delete()  # el gasto propuesto (sin revisar) se descarta: el nuevo procesado lo sustituye
    ticket.movimiento = None
    ticket.lineas.all().delete()
    ticket.estado, ticket.intentos, ticket.error = E.PENDIENTE, 0, ""
    ticket.datos_ia, ticket.confianza, ticket.procesado_en = {}, None, None
    if repetir_ocr:
        ticket.texto_ocr = ""
    ticket.save()
    _encolar(ticket.pk)
    return ticket


def borrar(ticket: Ticket) -> None:
    """Borra el ticket y, cuando la transacción se confirma, su archivo (el gasto, si existe, se queda)."""
    nombre, storage = ticket.archivo.name, ticket.archivo.storage
    ticket.delete()
    transaction.on_commit(lambda: storage.delete(nombre))
```

Las piezas clave:

- **`_encolar` con `transaction.on_commit`** (módulo 26): si se encolara antes del `COMMIT`, el *worker* podría leer el ticket antes de que exista en la base de datos; y si la *transaction* fallara, procesaría un ticket fantasma.
- **`empezar` es un `UPDATE` condicional**: `UPDATE … WHERE estado IN ('pendiente', 'procesando')` es atómico en PostgreSQL. Si el ticket ya está `procesado` (porque otra entrega del mismo mensaje lo terminó) devuelve 0 filas y la *task* se retira. Se admite `procesando` para que los ***retries*** de la propia *task* puedan continuar.
- **`leer` reutiliza el OCR** de un intento anterior: si la IA falla, el *retry* no repite los segundos de Tesseract.
- **`aplicar` bloquea la fila** (*row lock* con `select_for_update`) y vuelve a comprobar el estado: es la **garantía final** de *idempotency*. Con `acks_late` (siguiente apartado) el mismo mensaje puede entregarse dos veces; dos *workers* pueden llegar aquí a la vez, pero el segundo espera al *lock*, ve `procesado` y no crea otro gasto.
- **`motivos_de_revision`**: la IA da una confianza, pero no basta con fiarse de ella. Se añaden comprobaciones **deterministas**: hay total, hay fecha y es plausible (ni futura ni de hace más de un año, contando desde el "hoy" del hogar: en Auckland ya es mañana cuando en Madrid aún no), las líneas suman el total (con 5 céntimos de tolerancia por redondeos). Si hay cualquier motivo, el gasto se crea con `revisado=False` y el ticket va a `revisar`. El *partial index* `mov_pendientes_revision` del módulo 72 hace que listar esos gastos sea instantáneo.
- **Sin total no hay gasto** (la *constraint* `movimiento_importe_no_cero` lo impediría de todos modos): el ticket va a revisión y `confirmar` lo creará con lo que escriba el usuario.
- **`confirmar` audita** (*audit log*, módulo 17) el cambio del gasto, porque es el momento en que un humano corrige a la máquina.
- **`confirmar` solo reconoce el comercio** (`reconocer_comercio`), no lo da de alta: lo que el usuario escribe en el concepto es texto libre ("Cena con Ana"), no un nombre comercial. El nombre que propone la IA en `aplicar` sí puede crear uno (`reconocer_o_crear_comercio`): es el nombre comercial que el *prompt* le pide, sin dirección ni forma jurídica.
- **`ticket_terminado` se emite en `on_commit`**: el *receiver* (las notificaciones *real-time* del módulo 76) nunca avisará de algo que luego se deshizo.
- **`borrar` elimina el archivo después del `COMMIT`**: si la *transaction* falla, el archivo sigue ahí; borrarlo antes dejaría un ticket apuntando a la nada.

## 7. La *task* de Celery

```python
# tickets/tasks.py
import logging

from celery import Task, shared_task

from core.circuito import CircuitoAbierto

from . import services
from .ia import ErrorConfiguracionIA, ErrorRespuestaIA, ErrorTransitorioIA
from .models import Ticket

logger = logging.getLogger(__name__)


class TareaTicket(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Fallo definitivo (sin más reintentos o error no previsto): el ticket queda en `error`."""
        logger.warning("Ticket %s fallido: %r", args[0], exc)
        services.marcar_error(args[0], f"{exc.__class__.__name__}: {exc}")


@shared_task(
    base=TareaTicket,
    bind=True,
    acks_late=True,  # si el worker muere a mitad, RabbitMQ entrega el mensaje a otro (por eso es idempotente)
    autoretry_for=(ErrorTransitorioIA, CircuitoAbierto),
    retry_backoff=30,  # topes de 30 s, 60 s, 120 s… hasta retry_backoff_max; con jitter, entre 0 y el tope
    retry_backoff_max=900,
    retry_jitter=True,
    max_retries=5,
    rate_limit="30/m",  # por worker: no saturar la cuota del proveedor de IA
)
def procesar_ticket(self, ticket_id: int) -> str:
    ticket = services.empezar(ticket_id)
    if ticket is None:
        return "omitido"
    try:
        ticket = services.procesar(ticket)
    except ErrorRespuestaIA as e:
        # la IA ha respondido algo inservible: reintentar no lo arreglará → el usuario lo completa a mano
        services.marcar_error(ticket_id, str(e), estado=Ticket.Estado.REVISAR)
        return Ticket.Estado.REVISAR
    except ErrorConfiguracionIA:  # todos los tickets fallarían: a `error`, reprocesable, con un mensaje neutro
        services.marcar_error(ticket_id, "El servicio de IA no está disponible. Podrás reprocesarlo más tarde.")
        return Ticket.Estado.ERROR
    return ticket.estado
```

- **Una *task*, no una cadena (`chain`)**: los pasos comparten *state* (el ticket) y el *retry* debe continuar donde se quedó, cosa que `leer` ya resuelve guardando el texto. Con `chain(ocr.s(), ia.s(), aplicar.s())` habría que pasar el texto y la imagen por el *broker* entre *tasks* y gestionar el fallo de cada eslabón. Los `chain` y los *chords* tienen su sitio cuando hay trabajo **paralelo**: lo veremos en la importación de extractos (módulo 75).
- **`autoretry_for` + `retry_backoff=30` + `retry_jitter`**: el retardo crece 30 s, 60 s, 120 s, 240 s, 480 s (con `retry_backoff_max=900` como techo), y con *jitter* Celery no suma un poco al azar: elige un valor **entre 0 y ese retardo** (*full jitter*). El primer reintento puede salir a los 2 s; el tercero, en cualquier momento de los primeros dos minutos. Así cien tickets que fallaron a la vez no reintentan todos en el mismo segundo.
- **`acks_late=True`**: el mensaje solo se confirma a RabbitMQ al **terminar**. Si el *worker* muere a mitad (un despliegue, falta de memoria), otro lo recoge. A cambio, la *task* **debe ser *idempotent***, y lo es (apartado anterior).
- **`on_failure` en una clase base**: se ejecuta cuando la *task* falla **definitivamente** (agotó los *retries* o lanzó un error no previsto, como una imagen que Tesseract no puede abrir). El ticket queda en `error` en lugar de quedarse "procesando" para siempre.
- **`rate_limit="30/m"`**: es **por *worker***, no global. Si tienes dos *workers* `ocr`, el total es 60/min. Para un límite global de verdad, un contador en Redis (módulo 27).

Arranca el *worker* de la *queue* `ocr` en otra terminal (en producción es el servicio `worker-ocr` de `compose.prod.yaml`, módulos 64 y 83; el Compose de desarrollo solo trae la infraestructura):

```bash
uv run celery -A config worker -Q ocr -c 2 -n ocr@%h --loglevel=info
```

`-c 2`: el OCR usa CPU, así que tantos procesos como núcleos quieras dedicarle. En la EC2 del módulo 68 (2 vCPU) 1 o 2 es lo razonable.

### 7.1 Lo que se queda atascado

Los reintentos cubren lo que falla **dentro** de la *task*. Queda lo que pasa fuera: `subir` encola en `on_commit`, **después** del `COMMIT`, y si RabbitMQ no responde en ese momento el `delay()` falla con el ticket ya guardado en `pendiente`. El usuario ve un 500, volver a subir la foto da "Este ticket ya se subió" (`ticket_archivo_unico_por_hogar`) y `reprocesar` exige `revisar` o `error`: sin salida. Lo mismo si el mensaje se pierde. Un barrido cada 15 minutos lo arregla:

```python
# tickets/services.py (extracto)
def rescatar_atascados(*, minutos: int = 60, max_intentos: int = 8) -> int:
    """Los tickets que se han quedado en pendiente o procesando sin nadie que los procese.

    Pasa si el broker no responde al encolar (el delay() va en on_commit, DESPUÉS del commit: el usuario ve un 500 y
    el ticket queda guardado en pendiente, y volver a subirlo da "ya se subió") o si se pierde el mensaje. Con los
    reintentos de procesar_ticket, un ticket vivo se reclama al menos cada 15 minutos (empezar actualiza la fecha):
    una hora quieto es que nadie lo tiene. Se vuelve a encolar, y es seguro (empezar es idempotente). Si ya lleva
    `max_intentos` entregas, algo en él tumba al worker (un poison message): a error, para que no dé vueltas."""
    from .tasks import procesar_ticket

    ahora = timezone.now()
    atascados = Ticket.objects.filter(
        estado__in=[E.PENDIENTE, E.PROCESANDO], actualizado__lt=ahora - timedelta(minutes=minutos)
    )
    rescatados = 0
    for ticket_id, intentos in atascados.values_list("pk", "intentos"):
        if intentos >= max_intentos:
            marcar_error(ticket_id, "No se ha podido procesar el ticket. Puedes volver a intentarlo.")
        else:
            Ticket.objects.filter(pk=ticket_id).update(actualizado=ahora)  # que el siguiente barrido espere su turno
            procesar_ticket.delay(ticket_id)
        rescatados += 1
    return rescatados
```

```python
# tickets/tasks.py (extracto)
@shared_task(ignore_result=True)
def rescatar_tickets_atascados() -> int:
    return services.rescatar_atascados()
```

Y `empezar` actualiza `actualizado` al reclamar (`update()` no toca los `auto_now`): así "una hora quieto" significa de verdad "nadie lo tiene". Añade su entrada al `CELERY_BEAT_SCHEDULE` de `config/settings/base.py` (el del módulo 73):

```python
    "rescatar-tickets-atascados": {  # módulo 74: lo que se quedó en pendiente o procesando sin nadie
        "task": "tickets.tasks.rescatar_tickets_atascados",
        "schedule": crontab(minute="*/15"),
    },
```

Y para verlo funcionar, *beat* en otra terminal: `uv run celery -A config beat --loglevel=info` (módulo 26). La alternativa de fondo es un ***transactional outbox***: guardar el mensaje en la misma transacción que el ticket y que otro proceso lo publique (Parte 06).

## 8. La API

La huella (*hash*) del archivo es genérica (la reutilizará la importación de extractos en el módulo 75), así que va a `core`:

```python
# core/archivos.py
import hashlib


def huella_archivo(archivo) -> str:
    """SHA-256 del contenido, leyendo por trozos (no carga el archivo entero en memoria)."""
    h = hashlib.sha256()
    for trozo in archivo.chunks():
        h.update(trozo)
    archivo.seek(0)
    return h.hexdigest()
```

```python
# tickets/api/serializers.py
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers

from core.archivos import huella_archivo
from finanzas.api.serializers import DelHogarMixin
from finanzas.models import Categoria, Cuenta, Movimiento
from tickets.models import LineaTicket, Ticket

# Firmas ("magic bytes"): el tipo real lo dice el contenido, no la extensión ni el Content-Type del cliente
FIRMAS = {
    b"%PDF-": "application/pdf",
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
}


def detectar_tipo(archivo) -> str | None:
    cabecera = archivo.read(16)
    archivo.seek(0)
    if cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP":
        return "image/webp"
    return next((tipo for firma, tipo in FIRMAS.items() if cabecera.startswith(firma)), None)


class SubirTicketSerializer(DelHogarMixin, serializers.Serializer):
    campos_del_hogar = {"cuenta": Cuenta}
    archivo = serializers.FileField()
    cuenta = serializers.PrimaryKeyRelatedField(queryset=Cuenta.objects.none())

    def validate_archivo(self, archivo):
        if archivo.size > settings.TICKETS_TAMANO_MAXIMO:
            raise serializers.ValidationError("El archivo no puede superar los 10 MB.")
        tipo = detectar_tipo(archivo)
        if tipo is None:
            raise serializers.ValidationError("Sube una foto (JPEG, PNG o WebP) o un PDF.")
        if tipo.startswith("image/"):
            try:
                with Image.open(archivo) as imagen:
                    imagen.verify()  # detecta imágenes truncadas o corruptas sin decodificarlas enteras
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
                raise serializers.ValidationError("La imagen está dañada.") from e
            finally:
                archivo.seek(0)
        self.context["tipo"] = tipo
        return archivo

    def validate(self, datos):
        datos["tipo"] = self.context.pop("tipo")
        datos["huella_archivo"] = huella_archivo(datos["archivo"])
        repetido = Ticket.objects.filter(hogar=self.context["hogar"], huella_archivo=datos["huella_archivo"]).first()
        if repetido:
            raise serializers.ValidationError({"archivo": f"Este ticket ya se subió (ticket {repetido.pk})."})
        return datos


class LineaTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = LineaTicket
        fields = ["orden", "descripcion", "cantidad", "precio_unitario", "importe"]


class MovimientoDeTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = Movimiento
        fields = ["id", "fecha", "importe", "concepto", "categoria", "revisado"]


class TicketSerializer(serializers.ModelSerializer):
    lineas = LineaTicketSerializer(many=True, read_only=True)
    movimiento = MovimientoDeTicketSerializer(read_only=True)

    class Meta:
        model = Ticket
        fields = [
            "id",
            "estado",
            "cuenta",
            "nombre_original",
            "tipo",
            "confianza",
            "error",
            "datos_ia",
            "intentos",
            "lineas",
            "movimiento",
            "creado",
            "procesado_en",
        ]
        read_only_fields = fields


class ConfirmarTicketSerializer(DelHogarMixin, serializers.Serializer):
    campos_del_hogar = {"categoria": Categoria}
    fecha = serializers.DateField()
    total = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    concepto = serializers.CharField(max_length=255)
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.none(), allow_null=True, required=False)

    def validate_fecha(self, valor):
        hogar = self.context.get("hogar")  # "hoy" es el del hogar, como en MovimientoSerializer (módulo 73)
        if valor > timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria) if hogar else None):
            raise serializers.ValidationError("La fecha no puede ser futura.")
        return valor


class ReprocesarTicketSerializer(serializers.Serializer):
    repetir_ocr = serializers.BooleanField(default=False)


class UrlArchivoSerializer(serializers.Serializer):
    url = serializers.URLField()
```

```python
# tickets/api/views.py
from django.db import IntegrityError, transaction
from django.forms.models import model_to_dict
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.auditoria import registrar
from core.models import RegistroAuditoria
from finanzas.api.views import DelHogarViewSet
from tickets import services
from tickets.models import Ticket

from .serializers import (
    ConfirmarTicketSerializer,
    ReprocesarTicketSerializer,
    SubirTicketSerializer,
    TicketSerializer,
    UrlArchivoSerializer,
)


class TicketViewSet(DelHogarViewSet):
    """Tickets del hogar. Subir responde 202: el procesado (OCR + IA) ocurre en segundo plano."""

    modelo = Ticket
    serializer_class = TicketSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]  # un ticket no se edita: se confirma
    filterset_fields = ["estado", "cuenta"]
    search_fields = ["nombre_original", "texto_ocr"]
    ordering_fields = ["creado"]
    ordering = ["-creado"]

    def get_queryset(self):
        return super().get_queryset().select_related("movimiento").prefetch_related("lineas")

    def get_serializer_class(self):
        return {
            "create": SubirTicketSerializer,
            "confirmar": ConfirmarTicketSerializer,
            "reprocesar": ReprocesarTicketSerializer,
        }.get(self.action, TicketSerializer)

    def get_throttles(self):
        # límite "subidas" (60/h) solo en lo que dispara OCR + IA, que cuesta CPU y dinero
        self.throttle_scope = "subidas" if self.action in ("create", "reprocesar") else None
        return super().get_throttles()

    def _respuesta(self, ticket, codigo=status.HTTP_200_OK):
        return Response(TicketSerializer(ticket, context=self.get_serializer_context()).data, status=codigo)

    @extend_schema(responses={202: TicketSerializer})
    def create(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                ticket = services.subir(hogar=self.hogar, usuario=request.user, **entrada.validated_data)
        except IntegrityError as error:
            # Dos subidas simultáneas del mismo archivo pasan las dos la validación: decide la constraint
            if "ticket_archivo_unico_por_hogar" not in str(error):
                raise
            raise serializers.ValidationError({"archivo": "Este ticket ya se subió."}) from None
        return self._respuesta(ticket, status.HTTP_202_ACCEPTED)

    def perform_destroy(self, instance):
        with transaction.atomic():
            services.borrar(instance)

    @extend_schema(request=ConfirmarTicketSerializer, responses={200: TicketSerializer})
    @action(detail=True, methods=["post"])
    def confirmar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ticket = services.confirmar(self.get_object(), datos=entrada.validated_data, usuario=request.user)
        return self._respuesta(self.get_queryset().get(pk=ticket.pk))

    @extend_schema(request=ReprocesarTicketSerializer, responses={202: TicketSerializer})
    @action(detail=True, methods=["post"])
    def reprocesar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ticket = self.get_object()
        antes = model_to_dict(ticket)
        with transaction.atomic():  # se audita igual que desde el backoffice (módulo 79)
            ticket = services.reprocesar(ticket, **entrada.validated_data)
            registrar(ticket, RegistroAuditoria.Accion.MODIFICAR, request.user, antes=antes)
        return self._respuesta(ticket, status.HTTP_202_ACCEPTED)

    @extend_schema(responses={200: UrlArchivoSerializer})
    @action(detail=True, methods=["get"])
    def archivo(self, request, *args, **kwargs):
        """URL temporal del archivo (firmada en S3/R2: caduca sola). Un <img> no puede enviar el JWT."""
        return Response({"url": request.build_absolute_uri(self.get_object().archivo.url)})
```

```python
# tickets/api/urls.py
from rest_framework.routers import DefaultRouter

from .views import TicketViewSet

router = DefaultRouter()
router.register(r"hogares/(?P<hogar_pk>\d+)/tickets", TicketViewSet, basename="ticket")

urlpatterns = router.urls
```

```python
# config/api_urls.py
urlpatterns = [
    path("auth/", include("usuarios.api.urls")),
    path("", include("hogares.api.urls")),
    path("", include("finanzas.api.urls")),
    path("", include("tickets.api.urls")),
]
```

Seguridad del *upload* (módulos 29 y 38):

- **El tipo real lo dice el contenido** (*magic bytes*), no la extensión ni el *header* `Content-Type`, que controla el cliente. Un `.jpg` que en realidad es un HTML o un ejecutable se rechaza.
- **`Image.verify()`** detecta imágenes truncadas o corruptas sin decodificarlas, y Pillow protege de las "bombas de descompresión" (*decompression bombs*: una imagen de 50 KB que ocupa 20 GB al abrirla) con `Image.MAX_IMAGE_PIXELS`.
- **Tamaño máximo** en el *serializer* y también en el *proxy* (Caddy `request_body max_size`, módulo 83), para cortar antes de que el archivo llegue a Django.
- **`DelHogarMixin`** limita `cuenta` (y `categoria` al confirmar) a las del hogar de la URL: no se puede cargar un ticket a la cuenta de otro.
- **`throttle_scope = "subidas"`** solo para `create` y `reprocesar`, que son las acciones que gastan CPU y cuota de IA.
- **Dos subidas simultáneas de la misma foto** pasan las dos la comprobación de la huella del *serializer*. Decide la *constraint* `ticket_archivo_unico_por_hogar`, y la *view* traduce su `IntegrityError` a un 400 en `errors.archivo` en vez de un 500. Las demás `IntegrityError` siguen su camino (`raise`).
- **`reprocesar` se audita** en la misma *transaction*: descarta el gasto propuesto y vuelve a empezar, así que queda quién lo pidió, igual que cuando lo hace el personal desde el *backoffice* (módulo 79).
- **`archivo` devuelve una URL, no el archivo**: en producción es una URL firmada de S3/R2 que caduca sola (módulo 20). El *frontend* la usa en un `<img [src]>`, que no podría enviar el *header* `Authorization` del JWT.
- **`202 Accepted`** comunica que la *request* se aceptó pero el trabajo no ha terminado. El *frontend* (módulo 81) mostrará el ticket como "procesando" y se actualizará con la notificación *real-time*.

> 💡 Los iPhone guardan las fotos en **HEIC**, que Pillow no lee sin el *plugin* `pillow-heif`. Normalmente no hace falta: cuando una web pide una imagen con `<input type="file" accept="image/*">`, iOS la convierte a JPEG al entregarla. Si algún día te llegan HEIC, el *serializer* las rechazará con un mensaje claro (no tienen ninguna de las firmas admitidas) y bastará con añadir `pillow-heif` y su firma.

## 9. Tests

Utilidades compartidas (*fixtures* y *helpers*). El ticket de prueba se **dibuja** con Pillow, de forma que el test del OCR usa Tesseract de verdad:

```python
# tickets/tests/conftest.py
import io
import json

import httpx
import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont

from tickets import ocr

URL_IA = "https://ia.test/v1/chat/completions"

LINEAS_TICKET = [
    "MERCADONA S.A.",
    "NIF A-46103834",
    "C/ MAYOR 3, VALENCIA",
    "12/10/2026 18:32",
    "LECHE ENTERA 2 x 0,95    1,90",
    "PAN BARRA                0,60",
    "TOMATES                  2,35",
    "TOTAL                    4,85",
]


def imagen_ticket(lineas=LINEAS_TICKET, formato="JPEG") -> bytes:
    """Un ticket «fotografiado» de verdad: texto negro sobre fondo claro."""
    fuente = ImageFont.truetype("DejaVuSansMono.ttf", 36)
    imagen = Image.new("RGB", (900, 90 + 60 * len(lineas)), "#f4f1ea")
    dibujo = ImageDraw.Draw(imagen)
    for i, linea in enumerate(lineas):
        dibujo.text((40, 40 + 60 * i), linea, fill="#111", font=fuente)
    salida = io.BytesIO()
    imagen.save(salida, format=formato)
    return salida.getvalue()


def archivo_ticket(nombre="ticket.jpg", contenido=None, tipo="image/jpeg"):
    return SimpleUploadedFile(nombre, contenido or imagen_ticket(), content_type=tipo)


def datos_ia(**cambios):
    datos = {
        "comercio": "Mercadona",
        "nif": "A46103834",
        "fecha": "2026-10-12",
        "total": 4.85,
        "moneda": "EUR",
        "categoria": "Supermercado",
        "lineas": [
            {"descripcion": "Leche entera", "cantidad": 2, "precio_unitario": 0.95},
            {"descripcion": "Pan barra", "cantidad": 1, "precio_unitario": 0.60},
            {"descripcion": "Tomates", "cantidad": 1, "precio_unitario": 2.35},
        ],
        "confianza": 0.93,
    }
    return datos | cambios


def respuesta_ia(datos) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": json.dumps(datos)}}]})


@pytest.fixture(autouse=True)
def entorno_ia(settings):
    settings.IA_BASE_URL = "https://ia.test/v1/"
    settings.IA_API_KEY = "clave-de-prueba"
    settings.IA_MODELO = "modelo-de-prueba"
    cache.clear()  # el circuit breaker guarda su estado en la caché: cada test empieza con el circuito cerrado


@pytest.fixture
def ocr_falso(monkeypatch):
    """Sustituye Tesseract (lento) en los tests de la API; el OCR real se prueba en test_ocr.py."""

    def _leer(contenido, tipo):
        return ocr.Lectura(texto="\n".join(LINEAS_TICKET), imagen_png=b"")

    monkeypatch.setattr(ocr, "leer", _leer)
```

El OCR, con Tesseract real (se salta si no está instalado):

```python
# tickets/tests/test_ocr.py
import io
import shutil

import pytest
from PIL import Image

from tickets import ocr

from .conftest import imagen_ticket

pytestmark = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract no está instalado")


def test_lee_una_foto_de_ticket():
    lectura = ocr.leer(imagen_ticket(), "image/jpeg")
    assert "MERCADONA" in lectura.texto
    assert "TOTAL" in lectura.texto and "4,85" in lectura.texto
    assert lectura.es_util


def test_pdf_escaneado_sin_capa_de_texto_pasa_por_el_ocr():
    salida = io.BytesIO()
    Image.open(io.BytesIO(imagen_ticket())).save(salida, format="PDF", resolution=150)
    lectura = ocr.leer(salida.getvalue(), "application/pdf")
    assert "MERCADONA" in lectura.texto


def test_imagen_sin_texto_no_es_util_y_conserva_la_imagen_para_la_ia():
    salida = io.BytesIO()
    Image.new("RGB", (400, 600), "white").save(salida, format="PNG")
    lectura = ocr.leer(salida.getvalue(), "image/png")
    assert not lectura.es_util
    assert lectura.imagen_png.startswith(b"\x89PNG")
```

El cliente de IA, con respx (módulo 31):

```python
# tickets/tests/test_ia.py
import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from core.circuito import CircuitBreaker, CircuitoAbierto
from tickets.ia import ClienteIA, ErrorConfiguracionIA, ErrorRespuestaIA, ErrorTransitorioIA

from .conftest import URL_IA, datos_ia, respuesta_ia


@pytest.fixture
def cliente():
    with ClienteIA(base_url="https://ia.test/v1/", api_key="k", modelo="m") as c:
        yield c


def test_envia_esquema_con_las_categorias_del_hogar_y_valida_la_respuesta(cliente, respx_mock):
    ruta = respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    datos = cliente.extraer_ticket("MERCADONA…", ["Supermercado", "Ocio"])

    cuerpo = json.loads(ruta.calls.last.request.content)
    assert ruta.calls.last.request.headers["Authorization"] == "Bearer k"
    esquema = cuerpo["response_format"]["json_schema"]["schema"]
    assert esquema["properties"]["categoria"]["enum"] == ["Supermercado", "Ocio", ""]
    assert cuerpo["temperature"] == 0
    assert len(cuerpo["messages"][1]["content"]) == 1  # sin imagen
    assert datos["total"] == Decimal("4.85") and datos["fecha"] == date(2026, 10, 12)
    assert datos["lineas"][0]["cantidad"] == Decimal("2.000")


def test_si_el_ocr_no_sirve_envia_la_imagen(cliente, respx_mock):
    ruta = respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    cliente.extraer_ticket("", ["Ocio"], imagen_png=b"\x89PNG...")
    parte = json.loads(ruta.calls.last.request.content)["messages"][1]["content"][1]
    assert parte["type"] == "image_url" and parte["image_url"]["url"].startswith("data:image/png;base64,")


def test_normaliza_lo_que_devuelve_la_ia(cliente, respx_mock):
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(fecha="", total=4.849999)))
    datos = cliente.extraer_ticket("…", [])
    assert datos["fecha"] is None
    assert datos["total"] == Decimal("4.85")  # redondeado, no rechazado


@pytest.mark.parametrize(
    "respuesta, error",
    [
        (httpx.Response(429), ErrorTransitorioIA),
        (httpx.Response(503), ErrorTransitorioIA),
        (httpx.ConnectTimeout("lento"), ErrorTransitorioIA),
        (httpx.Response(401, json={"error": "clave"}), ErrorConfiguracionIA),
        (httpx.Response(400, json={"error": "schema"}), ErrorRespuestaIA),
        (httpx.Response(200, json={"choices": [{"message": {"content": "no es json"}}]}), ErrorRespuestaIA),
        (respuesta_ia(datos_ia(total=-3)), ErrorRespuestaIA),  # el total no puede ser negativo
        (respuesta_ia(datos_ia(confianza=7)), ErrorRespuestaIA),
    ],
)
def test_clasifica_los_errores(cliente, respx_mock, respuesta, error):
    ruta = respx_mock.post(URL_IA)
    if isinstance(respuesta, Exception):
        ruta.mock(side_effect=respuesta)
    else:
        ruta.mock(return_value=respuesta)
    with pytest.raises(error):
        cliente.extraer_ticket("…", [])


def test_circuit_breaker_deja_de_llamar_tras_el_umbral():
    llamadas = []

    def falla():
        llamadas.append(1)
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba", umbral=3, enfriamiento=60)
    for _ in range(3):
        with pytest.raises(ErrorTransitorioIA):
            breaker.llamar(falla)
    with pytest.raises(CircuitoAbierto):
        breaker.llamar(falla)
    assert len(llamadas) == 3


def test_circuit_breaker_semiabierto_deja_pasar_una_sola_prueba():
    from django.core.cache import cache

    def falla():
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba-semiabierto", umbral=3, enfriamiento=60)
    for _ in range(3):
        with pytest.raises(ErrorTransitorioIA):
            breaker.llamar(falla)
    cache.delete(breaker.clave_abierto)  # pasa el enfriamiento: semiabierto

    def prueba_que_falla():
        with pytest.raises(CircuitoAbierto):  # mientras dura la prueba, nadie más pasa
            breaker.llamar(lambda: "otra")
        raise ErrorTransitorioIA("503")

    with pytest.raises(ErrorTransitorioIA):
        breaker.llamar(prueba_que_falla)
    assert breaker.abierto  # una prueba fallida lo abre otra vez, sin esperar a 3 fallos

    cache.delete(breaker.clave_abierto)
    assert breaker.llamar(lambda: "ok") == "ok"  # la prueba sale bien: cerrado
    assert breaker.llamar(lambda: "otra vez") == "otra vez"


def test_circuit_breaker_una_llamada_de_antes_de_abrirse_no_lo_cierra():
    from django.core.cache import cache

    def falla():
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba-tardia", umbral=3, enfriamiento=60)

    def lenta_que_acaba_bien():
        for _ in range(3):  # mientras tanto, otras fallan y lo abren
            with pytest.raises(ErrorTransitorioIA):
                breaker.llamar(falla)
        return "tarde"

    assert breaker.llamar(lenta_que_acaba_bien) == "tarde"
    assert breaker.abierto
    cache.delete(breaker.clave_abierto)  # enfriado: sigue semiabierto, con UNA sola prueba

    def prueba():
        with pytest.raises(CircuitoAbierto):
            breaker.llamar(lambda: "otra")
        return "ok"

    assert breaker.llamar(prueba) == "ok"


def test_el_cliente_de_la_ia_se_reutiliza_en_el_proceso():
    with ClienteIA.desde_settings() as primero:
        pass
    with ClienteIA.desde_settings() as segundo:
        assert segundo is primero  # el mismo httpx.Client: sus conexiones abiertas se reutilizan
        assert not segundo._http.is_closed  # salir del with no cierra el del proceso
```

El flujo completo a través de la API, con Celery en modo *eager*:

```python
# tickets/tests/test_api.py
from decimal import Decimal

import httpx
import pytest
from django.core.files.storage import default_storage

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
from core.models import RegistroAuditoria
from finanzas.models import Comercio, Movimiento
from tickets.models import Ticket
from tickets.tasks import procesar_ticket

from .conftest import URL_IA, archivo_ticket, datos_ia, imagen_ticket, respuesta_ia

pytestmark = pytest.mark.django_db
E = Ticket.Estado


@pytest.fixture
def escenario(hogar_con_roles, ocr_falso):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    super_ = CategoriaFactory(hogar=hogar, nombre="Supermercado")
    return hogar, roles, cuenta, super_


def url(hogar, sufijo=""):
    return f"/api/v1/hogares/{hogar.pk}/tickets/{sufijo}"


@pytest.fixture
def subir(cliente, django_capture_on_commit_callbacks):
    """Sube un ticket ejecutando lo que se encola en on_commit (Celery en modo eager)."""

    def _subir(hogar, usuario, cuenta, archivo=None):
        with django_capture_on_commit_callbacks(execute=True):
            return cliente(usuario).post(
                url(hogar), {"archivo": archivo or archivo_ticket(), "cuenta": cuenta.pk}, format="multipart"
            )

    return _subir


def test_subir_procesa_el_ticket_y_crea_el_gasto(escenario, subir, respx_mock):
    hogar, roles, cuenta, super_ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    r = subir(hogar, roles["miembro"], cuenta)

    assert r.status_code == 202, r.data
    assert r.data["estado"] == E.PENDIENTE  # la respuesta sale antes de procesar
    ticket = Ticket.objects.get(pk=r.data["id"])
    assert ticket.estado == E.PROCESADO and ticket.intentos == 1
    assert ticket.archivo.name.startswith(f"tickets/{hogar.pk}/") and ticket.archivo.name.endswith(".jpg")
    mov = ticket.movimiento
    assert mov.importe == Decimal("-4.85") and mov.origen == Movimiento.Origen.TICKET
    assert mov.revisado and mov.categoria == super_ and mov.comercio.nombre == "Mercadona"
    assert mov.creado_por == roles["miembro"]
    assert [linea.importe for linea in ticket.lineas.all()] == [Decimal("1.90"), Decimal("0.60"), Decimal("2.35")]


def test_la_categoria_habitual_del_hogar_gana_a_la_de_la_ia(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    mercadona = Comercio.objects.create(hogar=hogar, nombre="MERCADONA S.A.")
    MovimientoFactory.create_batch(2, cuenta=cuenta, comercio=mercadona, categoria=comida)
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    r = subir(hogar, roles["miembro"], cuenta)

    mov = Ticket.objects.get(pk=r.data["id"]).movimiento
    assert mov.comercio == mercadona  # reconocido por similitud, no duplicado
    assert mov.categoria == comida


def test_a_igualdad_de_veces_la_categoria_sugerida_es_siempre_la_misma(escenario):
    from finanzas.services.comercios import sugerir_categoria

    hogar, _, cuenta, _ = escenario
    antigua, nueva = CategoriaFactory(hogar=hogar, nombre="Comida"), CategoriaFactory(hogar=hogar, nombre="Hogar")
    mercadona = Comercio.objects.create(hogar=hogar, nombre="Mercadona")
    MovimientoFactory(cuenta=cuenta, comercio=mercadona, categoria=nueva)
    MovimientoFactory(cuenta=cuenta, comercio=mercadona, categoria=antigua)
    assert sugerir_categoria(hogar, mercadona) == antigua  # empate a una: desempata el id, no el azar


def test_con_dudas_va_a_revision_y_el_usuario_confirma(escenario, subir, cliente, respx_mock):
    hogar, roles, cuenta, super_ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(confianza=0.55, total=5.85)))

    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])

    assert ticket.estado == E.REVISAR
    assert "no está segura" in ticket.error and "Las líneas suman 4.85" in ticket.error
    assert ticket.movimiento.revisado is False  # el gasto existe, pero marcado para revisar

    r = cliente(roles["miembro"]).post(
        url(hogar, f"{ticket.pk}/confirmar/"),
        {"fecha": "2026-10-12", "total": "4.85", "concepto": "Mercadona", "categoria": super_.pk},
    )

    assert r.status_code == 200, r.data
    assert r.data["estado"] == E.PROCESADO and r.data["movimiento"]["revisado"] is True
    ticket.movimiento.refresh_from_db()
    assert ticket.movimiento.importe == Decimal("-4.85")
    assert RegistroAuditoria.objects.filter(accion="modificar", object_id=str(ticket.movimiento.pk)).exists()


def test_sin_total_no_hay_gasto_hasta_confirmar(escenario, subir, cliente, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(total=None, lineas=[])))

    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    assert ticket.estado == E.REVISAR and ticket.movimiento is None

    r = cliente(roles["miembro"]).post(
        url(hogar, f"{ticket.pk}/confirmar/"), {"fecha": "2026-10-12", "total": "12.40", "concepto": "Mercadona"}
    )

    assert r.status_code == 200
    assert Movimiento.objects.get(pk=r.data["movimiento"]["id"]).importe == Decimal("-12.40")


def test_confirmar_no_da_de_alta_comercios_con_el_texto_del_usuario(escenario, subir, cliente, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(total=None, lineas=[])))
    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    comercios = set(Comercio.objects.values_list("nombre", flat=True))

    r = cliente(roles["miembro"]).post(
        url(hogar, f"{ticket.pk}/confirmar/"),
        {"fecha": "2026-10-12", "total": "3.10", "concepto": "La frutería de Ana"},
    )

    assert r.status_code == 200
    # El texto libre del usuario solo se reconoce: no es un nombre comercial y no da de alta un comercio
    assert set(Comercio.objects.values_list("nombre", flat=True)) == comercios
    assert Movimiento.objects.get(pk=r.data["movimiento"]["id"]).comercio is None


def test_respuesta_inservible_de_la_ia_pasa_a_revision_sin_reintentar(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    ruta = respx_mock.post(URL_IA).mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "lo siento"}}]})
    )

    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])

    assert ticket.estado == E.REVISAR and "JSON" in ticket.error
    assert ruta.call_count == 1


def test_ia_caida_reintenta_abre_el_circuito_y_acaba_en_error(escenario, subir, respx_mock, monkeypatch):
    hogar, roles, cuenta, _ = escenario
    ruta = respx_mock.post(URL_IA).mock(return_value=httpx.Response(503))
    # Con task_eager_propagates=True, un reintento en modo eager lanza Retry en vez de reintentar
    monkeypatch.setitem(procesar_ticket.app.conf, "CELERY_TASK_EAGER_PROPAGATES", False)

    subir(hogar, roles["miembro"], cuenta)

    ticket = Ticket.objects.get()
    assert ticket.estado == E.ERROR and ticket.intentos == 6  # 1 intento + 5 reintentos
    assert ruta.call_count == 5  # el 6º ni siquiera llama: el circuito está abierto
    assert "CircuitoAbierto" in ticket.error


def test_reprocesar_un_ticket_con_error(escenario, cliente, respx_mock, django_capture_on_commit_callbacks):
    hogar, roles, cuenta, _ = escenario
    ticket = Ticket.objects.create(
        hogar=hogar, cuenta=cuenta, archivo=archivo_ticket(), tipo="image/jpeg", huella_archivo="x", estado=E.ERROR
    )
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["miembro"]).post(url(hogar, f"{ticket.pk}/reprocesar/"), {})

    assert r.status_code == 202
    ticket.refresh_from_db()
    assert ticket.estado == E.PROCESADO and ticket.movimiento is not None
    registro = RegistroAuditoria.objects.get(object_id=str(ticket.pk), usuario=roles["miembro"])
    assert registro.cambios["estado"] == ["error", "pendiente"]  # auditado, como desde el backoffice


def test_una_entrega_duplicada_de_la_tarea_no_crea_otro_gasto(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    ticket_id = subir(hogar, roles["miembro"], cuenta).data["id"]

    assert procesar_ticket.delay(ticket_id).get() == "omitido"
    assert Movimiento.objects.count() == 1


def test_confirmar_fuera_de_revision_es_409(escenario, cliente):
    hogar, roles, cuenta, _ = escenario
    ticket = Ticket.objects.create(hogar=hogar, cuenta=cuenta, archivo=archivo_ticket(), tipo="image/jpeg")
    r = cliente(roles["miembro"]).post(
        url(hogar, f"{ticket.pk}/confirmar/"), {"fecha": "2026-10-12", "total": "1", "concepto": "x"}
    )
    assert r.status_code == 409 and r.data["type"] == "ticket_estado_no_permitido"


def test_el_mismo_archivo_no_se_sube_dos_veces(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    contenido = imagen_ticket()
    primero = subir(hogar, roles["miembro"], cuenta, archivo_ticket(contenido=contenido))

    r = subir(hogar, roles["miembro"], cuenta, archivo_ticket("otro-nombre.jpg", contenido=contenido))

    assert r.status_code == 400
    assert f"ticket {primero.data['id']}" in r.data["errors"]["archivo"][0]


def test_dos_subidas_simultaneas_del_mismo_archivo(escenario, subir, monkeypatch):
    from tickets import services

    hogar, roles, cuenta, _ = escenario
    original = services.subir

    def otra_subida_a_la_vez(**datos):
        # la otra request pasó la misma validación e inserta antes: aquí salta la constraint
        Ticket.objects.create(
            hogar=datos["hogar"],
            cuenta=datos["cuenta"],
            archivo="tickets/otro.jpg",
            nombre_original="otro.jpg",
            tipo=datos["tipo"],
            huella_archivo=datos["huella_archivo"],
        )
        return original(**datos)

    monkeypatch.setattr(services, "subir", otra_subida_a_la_vez)
    r = subir(hogar, roles["miembro"], cuenta)
    assert r.status_code == 400 and r.json()["errors"]["archivo"] == ["Este ticket ya se subió."]  # no un 500


@pytest.mark.parametrize(
    "nombre, contenido, error",
    [
        ("ticket.jpg", b"esto no es una imagen", "Sube una foto"),
        ("ticket.jpg", imagen_ticket()[:300], "dañada"),  # JPEG truncado
        ("ticket.pdf", b"%PDF-1.7\n" + b"0" * (10 * 1024 * 1024), "10 MB"),
    ],
)
def test_valida_el_archivo_por_su_contenido(escenario, cliente, nombre, contenido, error):
    hogar, roles, cuenta, _ = escenario
    r = cliente(roles["miembro"]).post(
        url(hogar), {"archivo": archivo_ticket(nombre, contenido), "cuenta": cuenta.pk}, format="multipart"
    )
    assert r.status_code == 400 and error in r.data["errors"]["archivo"][0]


def test_no_se_puede_usar_una_cuenta_de_otro_hogar(escenario, cliente):
    hogar, roles, _, _ = escenario
    ajena = CuentaFactory()
    r = cliente(roles["miembro"]).post(
        url(hogar), {"archivo": archivo_ticket(), "cuenta": ajena.pk}, format="multipart"
    )
    assert r.status_code == 400 and "cuenta" in r.data["errors"]


@pytest.mark.parametrize("rol, esperado", [("lector", 403), ("ajeno", 404)])
def test_permisos_de_subida(escenario, cliente, rol, esperado):
    hogar, roles, cuenta, _ = escenario
    r = cliente(roles[rol]).post(url(hogar), {"archivo": archivo_ticket(), "cuenta": cuenta.pk}, format="multipart")
    assert r.status_code == esperado


def test_listar_filtrar_ver_archivo_y_borrar(escenario, subir, cliente, respx_mock, django_capture_on_commit_callbacks):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(confianza=0.4)))
    ticket_id = subir(hogar, roles["miembro"], cuenta).data["id"]
    lector = cliente(roles["lector"])

    assert [t["id"] for t in lector.get(url(hogar), {"estado": "revisar"}).data["results"]] == [ticket_id]
    assert lector.get(url(hogar), {"estado": "procesado"}).data["results"] == []
    enlace = lector.get(url(hogar, f"{ticket_id}/archivo/")).data["url"]
    assert enlace.startswith("http://testserver/media/tickets/")

    nombre = Ticket.objects.get().archivo.name
    with django_capture_on_commit_callbacks(execute=True):
        assert cliente(roles["miembro"]).delete(url(hogar, f"{ticket_id}/")).status_code == 204
    assert not default_storage.exists(nombre)
    assert Movimiento.objects.count() == 1  # el gasto se conserva


@pytest.mark.parametrize(("zona", "plausible"), [("Pacific/Auckland", True), ("Europe/Madrid", False)])
def test_hoy_es_el_del_hogar(time_machine, zona, plausible):
    """El 1 de noviembre a las 12:00 UTC, en Auckland ya es día 2; en Madrid, aún día 1. Un ticket del día 2 es de
    hoy para un hogar de Auckland y del futuro para uno de Madrid: lo deciden la revisión y la confirmación."""
    from datetime import date

    from conftest import HogarFactory
    from tickets.api.serializers import ConfirmarTicketSerializer
    from tickets.services import motivos_de_revision

    time_machine.move_to("2026-11-01 12:00:00+00:00", tick=False)
    hogar = HogarFactory(zona_horaria=zona)
    datos = {
        "confianza": 0.99,
        "total": Decimal("10"),
        "fecha": date(2026, 11, 2),
        "comercio": "Mercadona",
        "lineas": [],
    }
    assert ("La fecha no es plausible." not in motivos_de_revision(datos, hogar)) is plausible
    confirmar = ConfirmarTicketSerializer(
        data={"fecha": "2026-11-02", "total": "10", "concepto": "Mercadona"}, context={"hogar": hogar}
    )
    assert confirmar.is_valid() is plausible
```

```bash
uv run pytest tickets -q
# 39 passed
uv run pytest -q
# 126 passed
uv run ruff check . && uv run ruff format --check .
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
```

> 🔎 **Comprobado:** con `CELERY_TASK_EAGER_PROPAGATES = True` (los *settings* de test del módulo 71), un `self.retry()` en modo *eager* **no reintenta**: lanza `celery.exceptions.Retry` y el test falla con esa excepción. Celery solo ejecuta los reintentos en *eager* cuando la propagación está desactivada. Por eso el test de reintentos la desactiva con `monkeypatch.setitem(app.conf, "CELERY_TASK_EAGER_PROPAGATES", False)`. Ojo: hay que usar el nombre **con el prefijo** `CELERY_`, porque la configuración se cargó desde los *settings* de Django con `namespace="CELERY"`; cambiar `task_eager_propagates` no tiene efecto.

> 🔎 **Comprobado:** el *state* del *circuit breaker* vive en la *cache*. Sin el `cache.clear()` del `conftest`, el circuito que abre un test sigue abierto en el siguiente y lo hace fallar según el orden de ejecución.

`django_capture_on_commit_callbacks(execute=True)` (de pytest-django) ejecuta los `on_commit` al salir del bloque: sin él, en un test con `django_db` (que envuelve cada test en una *transaction* que nunca se confirma) la *task* **nunca** se encolaría.

## 10. Pruébalo de punta a punta

Con la infraestructura en marcha (`docker compose up -d`, módulo 64: PostgreSQL, Redis, RabbitMQ y el S3 local, RustFS), y dos terminales desde `backend/`: en una, `uv run uvicorn config.asgi:application --reload`; en la otra, el *worker* de la *queue* `ocr` (§7). En `.env`, la opción A o B de §1: sin clave, el ticket acaba en `error` con "El servicio de IA no está disponible".

```bash
# 1. Token (usuario del seed del módulo 72: el comando imprime el id del hogar)
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login/ -H 'Content-Type: application/json' \
  -d '{"email": "demo@example.com", "password": "demo12345-demo"}' | jq -r .access)

# 2. Subir (-F manda multipart/form-data). El hogar 1 y la cuenta 1 son los del seed; para ver los ids:
#    curl -s localhost:8000/api/v1/hogares/ -H "Authorization: Bearer $TOKEN" | jq
curl -s -X POST localhost:8000/api/v1/hogares/1/tickets/ -H "Authorization: Bearer $TOKEN" \
  -F archivo=@ticket.jpg -F cuenta=1 | jq '{id, estado}'
# {"id": 1, "estado": "pendiente"}

# 3. Unos segundos después
curl -s localhost:8000/api/v1/hogares/1/tickets/1/ -H "Authorization: Bearer $TOKEN" \
  | jq '{estado, confianza, error, movimiento}'
```

En el *log* del *worker* verás `Task tickets.tasks.procesar_ticket[…] received` y, si la IA falla, `retry: Retry in 34s: ErrorTransitorioIA('HTTP 503')`.

---

## ✅ Resultado de la fase

Subir una foto o un PDF crea el gasto en *background*, con OCR local, IA intercambiable, validación de lo que dice la IA, reconocimiento de comercio y categoría aprendida del hogar. Lo dudoso va a una cola de revisión con confirmación y *audit log*. Los *retries*, el *circuit breaker* y el *row lock* hacen que ningún fallo deje un ticket colgado ni duplique un gasto. 37 tests nuevos, incluido un OCR real.

## 🏋️ Ejercicio

1. **Aprender del usuario**: cuando se confirma un ticket con categoría, guarda el nombre de esa categoría en `Comercio.categoria_sugerida` si el comercio aún no tenía ninguna, y úsala en `sugerir_categoria` como tercera opción (detrás del historial del hogar y antes que la IA). Test incluido.
2. **Coste**: guarda en `Ticket` los *tokens* consumidos (`usage.prompt_tokens` y `usage.completion_tokens` de la respuesta). Cuando llegues al *backoffice* (módulo 79) y a su panel (81), muéstralo en el resumen como total del mes: la solución trae esa parte, pero a estas alturas aún no existen.
3. **Imágenes grandes**: antes de guardar, reduce las fotos de más de 2500 px de lado y conviértelas a JPEG de calidad 85 con Pillow (en una *task*, no en la *request*). ¿Qué pasa con `huella_archivo` si conviertes la imagen? ¿De qué archivo debe ser la huella?
4. **Varias páginas**: amplía `leer_pdf` para tickets de más de una página (facturas largas), uniendo el texto de todas.

<details>
<summary>Solución</summary>

**1. Aprender del usuario.** Dos funciones en `finanzas/services/comercios.py`:

```python
def sugerir_categoria(hogar, comercio: Comercio | None, nombre_sugerido: str = "") -> Categoria | None:
    """1º lo que este hogar suele elegir para ese comercio; 2º lo aprendido del comercio; 3º lo que propone la IA."""
    if comercio is not None:
        habitual = (
            Movimiento.objects.filter(hogar=hogar, comercio=comercio, categoria__isnull=False, revisado=True)
            .values("categoria")
            .annotate(veces=Count("id"))
            .order_by("-veces", "categoria")  # a igualdad de veces, siempre la misma (la más antigua)
            .first()
        )
        if habitual:
            return Categoria.objects.get(pk=habitual["categoria"])
        if comercio.categoria_sugerida and (
            aprendida := Categoria.objects.filter(hogar=hogar, nombre__iexact=comercio.categoria_sugerida).first()
        ):
            return aprendida
    if nombre_sugerido:
        return Categoria.objects.filter(hogar=hogar, nombre__iexact=nombre_sugerido).first()
    return None


def aprender_categoria(comercio: Comercio | None, categoria: Categoria | None) -> bool:
    """Lo que un usuario confirma enseña al comercio (que es de su hogar), pero solo la primera vez.

    UPDATE condicional: dos confirmaciones simultáneas no se pisan, y una vez aprendida no cambia: lo que el hogar
    elija después ya lo recoge su historial, que gana siempre.
    """
    if comercio is None or categoria is None:
        return False
    return bool(
        Comercio.objects.filter(pk=comercio.pk, categoria_sugerida="").update(categoria_sugerida=categoria.nombre[:60])
    )
```

En `tickets/services.confirmar`, justo antes de marcar el ticket como procesado: `aprender_categoria(mov.comercio, mov.categoria)`.

Lo que se aprende es el **nombre** de la categoría, no su id: sobrevive a que el hogar la borre y la vuelva a crear, y se busca sin distinguir mayúsculas. Y se queda en el hogar, porque el comercio es suyo (módulo 72, §9): el "Mercadona" de otro hogar es otra fila, que aprende de lo que elija ese hogar. Tampoco se ve fuera: `ComercioSerializer` no expone `categoria_sugerida`.

**2. Coste.** La respuesta de la API compatible con OpenAI trae `usage`. `_enviar` lo devuelve junto al contenido y `extraer_ticket` lo añade a los datos como `"uso"`:

```python
# tickets/ia.py
    def extraer_ticket(self, texto, categorias, imagen_png=None) -> dict:
        ...
        contenido, uso = self._enviar(cuerpo)
        return validar(contenido) | {"uso": uso}

    def _enviar(self, cuerpo: dict) -> tuple[dict, dict]:
        ...  # errores HTTP como antes
        try:
            respuesta = r.json()
            contenido = json.loads(respuesta["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ErrorRespuestaIA("La respuesta no contiene un JSON válido") from e
        uso = respuesta.get("usage") or {}  # opcional en algunos proveedores compatibles
        return contenido, {"entrada": uso.get("prompt_tokens", 0), "salida": uso.get("completion_tokens", 0)}
```

```python
# tickets/models.py — Ticket (+ makemigrations)
    tokens_entrada = models.PositiveIntegerField(default=0)  # usage.prompt_tokens (acumulado)
    tokens_salida = models.PositiveIntegerField(default=0)  # usage.completion_tokens (acumulado)

# tickets/services.py — aplicar(), antes de guardar datos_ia
    uso = datos.pop("uso", None) or {}  # lo añade ClienteIA; los tests que llaman a aplicar() directo no lo traen
    ticket.tokens_entrada += uso.get("entrada", 0)  # se acumula: reprocesar también cuesta
    ticket.tokens_salida += uso.get("salida", 0)
```

El total del mes va en el resumen del *backoffice*:

```python
# backoffice/api/serializers.py
class IAMesSerializer(serializers.Serializer):
    tickets = serializers.IntegerField()
    tokens_entrada = serializers.IntegerField()
    tokens_salida = serializers.IntegerField()

class ResumenSerializer(serializers.Serializer):
    ...
    ia_mes = IAMesSerializer(help_text="Consumo de la IA en el mes en curso (coste)")

# backoffice/api/views.py — ResumenView.get
        inicio_mes = timezone.make_aware(datetime.combine(timezone.localdate().replace(day=1), time.min))
        ia_mes = Ticket.objects.filter(procesado_en__gte=inicio_mes).aggregate(
            tickets=Count("id"),
            tokens_entrada=Coalesce(Sum("tokens_entrada"), 0),
            tokens_salida=Coalesce(Sum("tokens_salida"), 0),
        )
```

En el panel de soporte (módulo 81), una línea más bajo los tickets de 24 h. Importa `DecimalPipe` para los separadores de miles:

```html
<p class="text-sm text-texto-suave">
  IA este mes: {{ r.ia_mes.tickets }} tickets · {{ r.ia_mes.tokens_entrada | number }} tokens de entrada ·
  {{ r.ia_mes.tokens_salida | number }} de salida
</p>
```

> 💡 Se guardan *tokens*, no euros: el precio por millón cambia y depende del modelo. Multiplica en el *frontend* o en un informe. Hay un hueco conocido: si la IA responde algo inservible (`ErrorRespuestaIA`), esos *tokens* se pagan pero no se apuntan. Para contarlos también, la excepción tendría que llevar el `uso`.

**3. Imágenes grandes.**

```python
# tickets/imagenes.py
import io

from PIL import Image, ImageOps

LADO_MAXIMO = 2500
CALIDAD = 85


def reducir(contenido: bytes) -> bytes | None:
    """JPEG de calidad 85 con el lado mayor ≤ 2500 px, o None si la imagen ya es suficientemente pequeña."""
    with Image.open(io.BytesIO(contenido)) as original:
        if max(original.size) <= LADO_MAXIMO:
            return None
        imagen = ImageOps.exif_transpose(original)  # girar ANTES: al guardar sin EXIF se pierde la orientación
        imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.Resampling.LANCZOS)  # conserva la proporción
        if imagen.mode not in ("RGB", "L"):
            imagen = imagen.convert("RGB")  # JPEG no admite transparencia (PNG RGBA) ni paleta
        salida = io.BytesIO()
        # Sin exif=…: el EXIF no se copia. De paso desaparecen el GPS y el modelo del móvil (privacidad).
        imagen.save(salida, format="JPEG", quality=CALIDAD, optimize=True)
        return salida.getvalue()
```

```python
# tickets/services.py
def optimizar_imagen(ticket: Ticket) -> bool:
    """Fotos enormes → JPEG de 2500 px como máximo. Idempotente: un reintento ya encuentra la pequeña.

    `huella_archivo` NO cambia: es la del archivo que subió el usuario, la que se compara al volver a subirlo.
    """
    if not ticket.tipo.startswith("image/"):
        return False
    with ticket.archivo.open("rb") as f:
        reducida = imagenes.reducir(f.read())
    if reducida is None:
        return False
    anterior, storage = ticket.archivo.name, ticket.archivo.storage
    ticket.archivo.save("reducida.jpg", ContentFile(reducida), save=False)  # upload_to genera el nombre real
    ticket.tipo = "image/jpeg"
    Ticket.objects.filter(pk=ticket.pk).update(archivo=ticket.archivo.name, tipo=ticket.tipo)
    storage.delete(anterior)  # después de apuntar al nuevo: si falla, sobra un archivo, pero no falta ninguno
    return True


def procesar(ticket: Ticket) -> Ticket:
    optimizar_imagen(ticket)  # en el worker de OCR, nunca en la petición
    texto, imagen = leer(ticket)
    ...
```

**¿De qué archivo debe ser la huella?** Del que **subió el usuario**, y por eso no se recalcula. La huella existe para detectar "esta foto ya la subiste". Si fuera la del JPEG reducido, volver a subir la misma foto daría otro hash (el original nunca coincide con su versión reducida) y se colaría un ticket duplicado. El test lo comprueba subiendo la misma foto grande dos veces.

Dos detalles que solo aparecen con fotos de móvil reales. Hay que girar según el EXIF **antes** de guardar, porque al no copiar el EXIF se pierde la orientación y el ticket quedaría tumbado. Y al no copiarlo desaparecen también las coordenadas GPS de casa del usuario.

**4. Varias páginas.**

```python
# tickets/ocr.py
MAX_PAGINAS = 10  # una factura larga sí; un PDF de 300 páginas subido por error, no


def _apilar(imagenes: list[Image.Image]) -> Image.Image:
    """Las páginas una debajo de otra: una sola imagen para la IA (el total suele estar en la última)."""
    ancho = max(i.width for i in imagenes)
    lienzo = Image.new("RGB", (ancho, sum(i.height for i in imagenes)), "white")
    y = 0
    for i in imagenes:
        lienzo.paste(i, (0, y))
        y += i.height
    return lienzo


def leer_pdf(contenido: bytes) -> Lectura:
    pdf = pdfium.PdfDocument(contenido)
    try:
        textos, imagenes = [], []
        for n in range(min(len(pdf), MAX_PAGINAS)):
            pagina = pdf[n]
            texto = pagina.get_textpage().get_text_range()  # ticket electrónico: ya trae texto
            imagen = pagina.render(scale=_escala(pagina)).to_pil()  # 200 ppp, con techo
            if len(texto.strip()) < MIN_CARACTERES:  # página escaneada: no hay capa de texto → OCR de ESA página
                lectura = leer_imagen(_png(imagen))
                texto, imagen = lectura.texto, Image.open(io.BytesIO(lectura.imagen_png))
            textos.append(texto.strip())
            imagenes.append(imagen)
        # Un separador visible: a la IA le ayuda saber dónde acaba cada página
        texto = (
            "\n\n".join(f"--- Página {n} ---\n{t}" for n, t in enumerate(textos, 1)) if len(textos) > 1 else textos[0]
        )
        return Lectura(texto=texto, imagen_png=_png(_apilar(imagenes[:3]) if len(imagenes) > 1 else imagenes[0]))
    finally:
        pdf.close()
```

La decisión se toma **por página**: un PDF puede mezclar una página generada (con texto) y un albarán escaneado. El test lo construye uniendo un PDF de WeasyPrint y uno de imagen con `pdfium.import_pages`.

Tests (`tickets/tests/test_ejercicios.py`). El PDF con texto lo genera WeasyPrint, que ya está en el proyecto para los informes:

> Este archivo es el del final del curso: los tests del ejercicio 4 que usan `pdf_con_texto` necesitan WeasyPrint (módulo 78), y las tres últimas líneas de `test_tokens_se_guardan_acumulan_y_salen_en_el_resumen`, el *backoffice* (módulo 79). Hasta entonces, déjalos fuera.

```python
# tickets/tests/test_ejercicios.py
import hashlib
import io
import json
import shutil

import httpx
import pytest
from django.contrib.auth.models import Group
from PIL import Image
from weasyprint import HTML

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, UsuarioFactory
from finanzas.models import Comercio
from finanzas.services.comercios import reconocer_comercio, reconocer_o_crear_comercio, sugerir_categoria
from tickets import ocr
from tickets.models import Ticket

from .conftest import URL_IA, archivo_ticket, datos_ia, imagen_ticket
from .test_api import E, url

pytestmark = pytest.mark.django_db


def respuesta(datos, entrada=812, salida=143):
    cuerpo = {
        "choices": [{"message": {"role": "assistant", "content": json.dumps(datos)}}],
        "usage": {"prompt_tokens": entrada, "completion_tokens": salida, "total_tokens": entrada + salida},
    }
    return httpx.Response(200, json=cuerpo)


@pytest.fixture
def escenario(hogar_con_roles, ocr_falso):
    hogar, roles = hogar_con_roles
    return hogar, roles, CuentaFactory(hogar=hogar), CategoriaFactory(hogar=hogar, nombre="Supermercado")


@pytest.fixture
def subir(cliente, django_capture_on_commit_callbacks):
    def _subir(hogar, usuario, cuenta, archivo=None):
        with django_capture_on_commit_callbacks(execute=True):
            return cliente(usuario).post(
                url(hogar), {"archivo": archivo or archivo_ticket(), "cuenta": cuenta.pk}, format="multipart"
            )

    return _subir


# ── 1. Aprender del usuario ──
def test_confirmar_ensena_al_comercio_y_lo_aprendido_no_sale_del_hogar(escenario, subir, cliente, respx_mock):
    hogar, roles, cuenta, super_ = escenario
    # La IA propone una categoría que el hogar no tiene y duda: el usuario elige "Supermercado"
    respx_mock.post(URL_IA).mock(return_value=respuesta(datos_ia(confianza=0.5, categoria="Alimentación")))
    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    assert ticket.estado == E.REVISAR and ticket.movimiento.categoria is None
    cliente(roles["miembro"]).post(
        url(hogar, f"{ticket.pk}/confirmar/"),
        {"fecha": "2026-10-12", "total": "4.85", "concepto": "Mercadona", "categoria": super_.pk},
    )
    mercadona = Comercio.objects.get(hogar=hogar, nombre="Mercadona")
    assert mercadona.categoria_sugerida == "Supermercado"

    # Otro hogar: los comercios son de cada hogar (módulo 70), y lo que aprendió este no le llega
    otro = HogarFactory()
    assert reconocer_comercio(otro, "Mercadona") is None
    suyo = reconocer_o_crear_comercio(otro, "Mercadona")
    assert suyo.pk != mercadona.pk and suyo.categoria_sugerida == ""


def test_orden_historial_aprendida_ia(escenario):
    from conftest import MovimientoFactory

    hogar, _, cuenta, super_ = escenario
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    otros = CategoriaFactory(hogar=hogar, nombre="Otros")
    lidl = Comercio.objects.create(hogar=hogar, nombre="Lidl", categoria_sugerida="Supermercado")
    assert sugerir_categoria(hogar, lidl, "Otros") == super_  # 2º aprendida, antes que la IA
    MovimientoFactory(cuenta=cuenta, comercio=lidl, categoria=comida)
    assert sugerir_categoria(hogar, lidl, "Otros") == comida  # 1º el historial del hogar
    sin_aprender = Comercio.objects.create(hogar=hogar, nombre="Bazar")
    assert sugerir_categoria(hogar, sin_aprender, "Otros") == otros  # 3º la IA


def test_lo_aprendido_no_se_sobrescribe(escenario):
    from finanzas.services.comercios import aprender_categoria

    hogar, _, _, super_ = escenario
    c = Comercio.objects.create(hogar=hogar, nombre="Lidl")
    assert aprender_categoria(c, super_) is True
    assert aprender_categoria(c, CategoriaFactory(hogar=hogar, nombre="Ocio")) is False
    c.refresh_from_db()
    assert c.categoria_sugerida == "Supermercado"


# ── 2. Coste: tokens ──
def test_tokens_se_guardan_acumulan_y_salen_en_el_resumen(
    escenario, subir, cliente, respx_mock, django_capture_on_commit_callbacks
):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta(datos_ia(confianza=0.5)))
    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    assert (ticket.tokens_entrada, ticket.tokens_salida) == (812, 143)
    assert "uso" not in ticket.datos_ia  # el consumo no se mezcla con lo extraído

    with django_capture_on_commit_callbacks(execute=True):
        cliente(roles["miembro"]).post(url(hogar, f"{ticket.pk}/reprocesar/"))
    ticket.refresh_from_db()
    assert (ticket.tokens_entrada, ticket.tokens_salida) == (1624, 286)  # reprocesar también cuesta

    personal = UsuarioFactory(is_staff=True)
    personal.groups.add(Group.objects.get(name="Soporte"))
    r = cliente(personal).get("/api/v1/backoffice/resumen/")
    assert r.data["ia_mes"] == {"tickets": 1, "tokens_entrada": 1624, "tokens_salida": 286}


def test_proveedor_sin_usage_no_rompe(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    cuerpo = {"choices": [{"message": {"role": "assistant", "content": json.dumps(datos_ia())}}]}
    respx_mock.post(URL_IA).mock(return_value=httpx.Response(200, json=cuerpo))
    ticket = Ticket.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    assert ticket.estado == E.PROCESADO and ticket.tokens_entrada == 0


# ── 3. Imágenes grandes ──
def foto_grande(ancho=3000, alto=4000, formato="PNG") -> bytes:
    salida = io.BytesIO()
    imagen = Image.new("RGBA" if formato == "PNG" else "RGB", (ancho, alto), "#f4f1ea")
    imagen.paste(Image.open(io.BytesIO(imagen_ticket())), (100, 100))
    imagen.save(salida, format=formato)
    return salida.getvalue()


def test_foto_grande_se_reduce_a_jpeg_y_conserva_la_huella_original(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta(datos_ia()))
    original = foto_grande()
    r = subir(hogar, roles["miembro"], cuenta, archivo_ticket("grande.png", original, "image/png"))
    ticket = Ticket.objects.get(pk=r.data["id"])

    assert ticket.tipo == "image/jpeg" and ticket.archivo.name.endswith(".jpg")
    with ticket.archivo.open("rb") as f, Image.open(f) as guardada:
        assert guardada.format == "JPEG" and guardada.size == (1875, 2500)  # proporción 3:4 conservada
    assert ticket.huella_archivo == hashlib.sha256(original).hexdigest()

    # Por eso la huella es la del ORIGINAL: volver a subir la misma foto se sigue detectando
    otra = subir(hogar, roles["miembro"], cuenta, archivo_ticket("de-nuevo.png", original, "image/png"))
    assert otra.status_code == 400 and f"ticket {ticket.pk}" in otra.data["errors"]["archivo"][0]


def test_foto_pequena_no_se_toca(escenario, subir, respx_mock):
    hogar, roles, cuenta, _ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta(datos_ia()))
    pequena = foto_grande(1200, 1600)
    ticket = Ticket.objects.get(
        pk=subir(hogar, roles["miembro"], cuenta, archivo_ticket("p.png", pequena, "image/png")).data["id"]
    )
    assert ticket.tipo == "image/png"
    with ticket.archivo.open("rb") as f:
        assert f.read() == pequena


def test_reducir_gira_segun_exif_y_quita_el_gps():
    from tickets.imagenes import reducir

    salida = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: girada 90°
    exif[0x8825] = {1: "N", 2: (40.0, 25.0, 0.0)}  # GPSInfo
    Image.new("RGB", (4000, 3000), "white").save(salida, format="JPEG", exif=exif)
    with Image.open(io.BytesIO(reducir(salida.getvalue()))) as r:
        assert r.size == (1875, 2500)  # vertical: el giro se aplicó
        assert not r.getexif()  # ni orientación (ya aplicada) ni GPS


# ── 4. PDF de varias páginas ──
requiere_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract no está instalado")


def pdf_con_texto(*paginas: str) -> bytes:
    cuerpo = "".join(f'<section style="break-after: page">{p}</section>' for p in paginas)
    return HTML(string=f"<html><body>{cuerpo}</body></html>").write_pdf()


def test_pdf_de_varias_paginas_une_el_texto():
    lectura = ocr.leer_pdf(
        pdf_con_texto(
            "FACTURA 2026/0193 · Ferretería López · NIF B12345678 · Tornillos 3,20",
            "Página dos: Brocas 7,50 · Martillo 12,00 · Base imponible 22,70",
            "TOTAL FACTURA 27,47 EUR · IVA 21 % incluido · Gracias por su compra",
        )
    )
    assert lectura.texto.index("Ferretería") < lectura.texto.index("Brocas") < lectura.texto.index("TOTAL")
    assert "--- Página 3 ---" in lectura.texto
    with Image.open(io.BytesIO(lectura.imagen_png)) as apiladas:
        assert apiladas.height > 3 * apiladas.width  # tres páginas A4 una debajo de otra


@requiere_tesseract
def test_pdf_mixto_texto_y_pagina_escaneada():
    import pypdfium2 as pdfium

    escaneada = io.BytesIO()
    Image.open(io.BytesIO(imagen_ticket())).save(escaneada, format="PDF", resolution=150)
    pdf = pdfium.PdfDocument(pdf_con_texto("Albarán adjunto al ticket de compra, ver página siguiente."))
    pdf.import_pages(pdfium.PdfDocument(escaneada.getvalue()))
    salida = io.BytesIO()
    pdf.save(salida)

    lectura = ocr.leer_pdf(salida.getvalue())
    assert "Albarán" in lectura.texto and "MERCADONA" in lectura.texto  # la 2ª, por OCR


def test_limite_de_paginas(monkeypatch):
    monkeypatch.setattr(ocr, "MAX_PAGINAS", 2)
    lectura = ocr.leer_pdf(
        pdf_con_texto(*[f"Página número {n} con texto suficiente para no ser escaneada" for n in range(5)])
    )
    assert "--- Página 2 ---" in lectura.texto and "--- Página 3 ---" not in lectura.texto
```

```console
$ uv run pytest tickets/tests/test_ejercicios.py
11 passed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Por qué una subida que dispara un procesado largo responde `202` y no `201`?
2. ¿Qué tres mecanismos hacen que una *task* con `acks_late` sea segura frente a entregas duplicadas?
3. ¿Por qué validar con un *serializer* lo que devuelve una IA que ya usa *structured output*?
4. ¿Por qué el filtro `trigram_similar` y no solo ordenar por `TrigramSimilarity`?
5. ¿Dónde pondrías los *retries* de una llamada externa hecha desde una *task* de Celery, y por qué no en las dos capas?
