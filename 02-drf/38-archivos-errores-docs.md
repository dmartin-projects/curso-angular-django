# 38 · Archivos, errores y documentación de la API

> **Objetivo:** tres piezas que separan una API de aficionado de una profesional: **subir y descargar archivos** (*upload*/*download* de tickets, extractos, PDFs) con validación y *permissions*; un **formato de error único** con un *exception handler* propio y *domain exceptions* (excepciones de dominio); y **documentación OpenAPI** con drf-spectacular, de la que Angular generará sus *types* de TypeScript, con una v2 del contrato y la retirada anunciada de v1 (`Deprecation`, `Sunset`, 410).
>
> **Documentación oficial:** [Parsers](https://www.django-rest-framework.org/api-guide/parsers/) · [FileField en serializers](https://www.django-rest-framework.org/api-guide/fields/#filefield) · [Exceptions](https://www.django-rest-framework.org/api-guide/exceptions/) · [drf-spectacular](https://drf-spectacular.readthedocs.io/) · [RFC 9457: Problem Details](https://www.rfc-editor.org/rfc/rfc9457) · [openapi-typescript](https://openapi-ts.dev/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y basta con los módulos 32-37: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La API de Gastos ya funciona con datos JSON. Ahora le pides tres cosas que separan una API de prácticas de una profesional:

1. **Archivos.** El usuario sube la foto de un ticket. ¿Y si "foto.jpg" es en realidad un ejecutable renombrado? ¿Y si pesa 200 MB? ¿Cómo descarga después **su** ticket sin que la URL sirva a cualquiera? ¿Y cómo exportas 100.000 movimientos a CSV sin llenar la memoria del servidor?
2. **Errores.** Ahora mismo cada error tiene una forma: `{"detail": "…"}`, `{"importe": ["…"]}`, `{"non_field_errors": […]}`… y una regla de negocio que falla en un *service* (`PrestamoYaDevuelto`) es un **500 en HTML** si la *view* no la captura. El *interceptor* de Angular se llena de `if`.
3. **Contrato.** Angular escribe a mano `interface Movimiento { importe: string; … }`. El día que renombras un *field* en el *serializer*, Angular compila igual y falla en producción.

Este módulo tiene una pieza para cada problema: ***parsers*** y validación por **contenido** para los *uploads* (con *streaming* para las descargas grandes); un ***exception handler*** propio + ***domain exceptions*** para los errores; y **OpenAPI** con drf-spectacular para el contrato, del que Angular genera sus tipos.

### La idea en una imagen: un único formato de error

![Muchas exceptions, un solo formato](img/38-errores.svg)

- **Cualquier *exception* que salga de una *view* de DRF pasa por `EXCEPTION_HANDLER`** (lo viste en el `dispatch()` del módulo 32). Por defecto es el de DRF; tú lo cambias por uno propio y **todas** las respuestas de error salen con la misma forma.
- **Los *services* lanzan *domain exceptions*** (`PrestamoYaDevuelto`, `EjemplarNoDisponible`), que heredan de `ErrorDeDominio` y no saben nada de HTTP. El *handler* las traduce a su *status code* (409, 422…). Las *views* se quedan **sin `try/except`**.
- **Lo inesperado (un bug) sale como 500 sin detalles**: nada de *traceback* ni mensajes internos al cliente. El detalle va a los *logs* (y a Sentry) con el `request_id` que también recibe el cliente.
- **`type` es un código estable** para el `switch` de Angular; `errors` trae los errores de validación con las claves aplanadas (`lineas.1.precio_unitario`) para casarlos con los controles del *form*.

Piénsalo como la **ventanilla de reclamaciones** de una empresa: los departamentos (*serializers*, *permissions*, *services*) no atienden al público; mandan el problema a una sola ventanilla, que siempre contesta con el mismo impreso. El cliente (Angular) solo tiene que saber leer ese impreso.

Y para el contrato, el mismo truco: una sola fuente de verdad.

![La API se describe sola](img/38-contrato.svg)

| Problema | Pieza | Dónde (§) |
|---|---|---|
| Un "jpg" que no lo es | Validar el tipo **por el contenido** (*magic bytes*), no por la extensión ni el `Content-Type` | §1 |
| Un archivo enorme | Límites que cuadran: nginx (`client_max_body_size`), Django y el *serializer* | §1 |
| Archivos privados | `get_object()` (con sus *permissions*) + URL firmada de corta duración o `FileResponse` | §3 |
| Exportar 100.000 filas | `StreamingHttpResponse` + `.iterator()`: memoria constante | §3 |
| Errores con mil formas | `EXCEPTION_HANDLER` propio + `ErrorDeDominio` | §4-8 |
| Interfaces a mano que se desincronizan | drf-spectacular → `schema.yml` → openapi-typescript | §9-11 |

### Pruébalo: los mismos errores, con dos *handlers*

Una *view* que falla de tres formas (validación, regla de negocio y un bug), primero con el *handler* de DRF y después con uno propio, versión mínima del de §7.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/38-errores/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `errores_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/38-errores && cd ~/cursos/labs/38-errores
# crea errores_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python errores_lab.py
```

```python
# errores_lab.py: cuatro errores, con el handler de DRF y con uno propio
import logging
import django
from django.conf import settings

settings.configure(ROOT_URLCONF=__name__, SECRET_KEY="x", ALLOWED_HOSTS=["*"],
                   INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "rest_framework"])
django.setup()
logging.disable()
from django.test import override_settings
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIClient
from rest_framework.views import exception_handler as handler_drf

class ErrorDeDominio(Exception):                       # lo lanzan los services: no saben de HTTP
    codigo, status = "error_de_dominio", 409

class PrestamoYaDevuelto(ErrorDeDominio):
    codigo = "prestamo_ya_devuelto"

TIPOS = {400: "validacion", 401: "no_autenticado", 403: "sin_permiso", 404: "no_encontrado", 405: "metodo_no_permitido"}

def manejador(exc, context):                           # un único sitio que traduce errores
    if isinstance(exc, ErrorDeDominio):
        return Response({"type": exc.codigo, "status": exc.status, "errors": None}, status=exc.status)
    r = handler_drf(exc, context)                      # lo que DRF ya sabe tratar
    if r is None:                                      # cualquier otra cosa: 500 sin detalles
        return Response({"type": "error_interno", "status": 500, "errors": None}, status=500)
    errores = r.data if isinstance(exc, serializers.ValidationError) else None
    return Response({"type": TIPOS.get(r.status_code, "error"), "status": r.status_code, "errors": errores},
                    status=r.status_code, headers=dict(r.items()))

class GastoSerializer(serializers.Serializer):
    importe = serializers.DecimalField(max_digits=8, decimal_places=2)

@api_view(["POST"])
@permission_classes([AllowAny])
def operar(request, que):
    if que == "validar":
        GastoSerializer(data=request.data).is_valid(raise_exception=True)
    if que == "devolver":
        raise PrestamoYaDevuelto()                     # una regla de negocio
    if que == "romper":
        raise RuntimeError("password=secreta")         # un bug
    return Response({"ok": True})

urlpatterns = [path("<str:que>/", operar)]
api = APIClient(raise_request_exception=False)
for nombre, handler in [("handler de DRF", "rest_framework.views.exception_handler"),
                        ("handler propio", "__main__.manejador")]:
    print(nombre)
    with override_settings(REST_FRAMEWORK={"EXCEPTION_HANDLER": handler}):
        for que in ("validar", "devolver", "romper"):
            r = api.post(f"/{que}/", {"importe": "abc"}, format="json")
            print(f"   {que:9}", r.status_code, r.content.decode()[:70].replace("\n", " "))
        r = api.get("/validar/")
        print(f"   {'GET':9}", r.status_code, r.content.decode()[:70])
```

```text
handler de DRF
   validar   400 {"importe":["A valid number is required."]}
   devolver  500  <!doctype html> <html lang="en"> <head>   <title>Server Error (500)</
   romper    500  <!doctype html> <html lang="en"> <head>   <title>Server Error (500)</
   GET       405 {"detail":"Method \"GET\" not allowed."}
handler propio
   validar   400 {"type":"validacion","status":400,"errors":{"importe":["A valid number
   devolver  409 {"type":"prestamo_ya_devuelto","status":409,"errors":null}
   romper    500 {"type":"error_interno","status":500,"errors":null}
   GET       405 {"type":"metodo_no_permitido","status":405,"errors":null}
```

Lo que tienes que ver:

- **Con el *handler* de DRF hay tres formas distintas** (`{"importe": …}`, `{"detail": …}` y HTML), y la regla de negocio es un **500**: DRF no sabe que `PrestamoYaDevuelto` es "culpa" del cliente.
- **Con el propio, las cuatro respuestas tienen la misma forma** y la regla de negocio es un **409** con su `type`. La *view* no tiene ni un `try/except`.
- **El 500 no enseña `password=secreta`**: el cliente recibe `error_interno` y nada más. En el *handler* real (§7), un `logger.exception` manda el *traceback* a los *logs* y a Sentry.
- Juega con ello: quita la primera rama (`if isinstance(exc, ErrorDeDominio)`) del *handler* propio. `devolver` vuelve a ser un 500, ahora en JSON: el *handler* no sabe que es un error de dominio.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `MultiPartParser` + `FileField` | Recibir archivos (`FormData` de Angular) | `415 Unsupported Media Type`, o el archivo no llega |
| Validar el tipo real (*magic bytes*) | El contenido manda, no el nombre | Un "jpg" que es un HTML con JavaScript, servido desde tu dominio |
| Límites de tamaño coherentes | Rechazar pronto y con un mensaje claro | Un 413 de nginx que Angular no entiende, o 200 MB en memoria |
| URL firmada de corta duración / `FileResponse` tras `get_object()` | Archivos privados que solo ve su dueño | Una URL pública que, si se comparte, sirve a cualquiera para siempre |
| `StreamingHttpResponse` + `.iterator()` | Exportar sin cargarlo todo en memoria | Un CSV de 500.000 filas tumba el *worker* (en la solución, con 50.000 filas: 9 MB frente a 197 MB) |
| `ErrorDeDominio` | Los *services* expresan errores de negocio sin saber de HTTP | `try/except` en cada *view*, o un 500 por una regla de negocio |
| `EXCEPTION_HANDLER` propio | Una sola forma de error y 500 sin detalles internos | Un *interceptor* con un `if` por forma, y *tracebacks* filtrados al cliente |
| `handler404` / `handler500` de Django | `/api/no-existe/` también responde en JSON | Una página HTML de Django en mitad de la API |
| drf-spectacular + `@extend_schema` | Un *schema* OpenAPI fiel y sin *warnings* | *Endpoints* sin documentar y tipos `any` en Angular |
| openapi-typescript | Los tipos de Angular salen del *schema* | Interfaces a mano que se desincronizan en silencio |

### Dónde lo verás

- **En la biblioteca de prácticas**, `core/api/exceptions.py` (el *handler*), `prestamos/exceptions.py` (las *domain exceptions*), `core/api/serializers.py` (`ProblemaSerializer` para documentar el error) y la *action* `portada` de `catalogo/api/views.py` (subida y descarga).
- **En Gastos**, el mismo `core/api/exceptions.py` (`manejador_errores`, módulo 71) y `core/exceptions.py` (`ErrorDeDominio`). `tickets/api/serializers.py` (módulo 74) valida el tipo real del ticket con sus *magic bytes* (`detectar_tipo`).
- **En Gastos**, `backend/schema.yml` y su reflejo en Angular: `frontend/src/app/core/api/esquema.ts` (generado con openapi-typescript) y `tipos.ts`, que les da nombres cortos (módulo 80). La *action* `exportar` de `MovimientoViewSet` (módulo 73) es el CSV en *streaming*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un <i>service</i> lanza <code>EjemplarNoDisponible</code>. ¿Por qué no hacer que herede de <code>APIException</code> con <code>status_code = 409</code> y ahorrarte el <i>handler</i>?</summary>

Porque entonces el *service* depende de DRF: no podrías usarlo igual desde un *management command*, el admin o una *task* de Celery sin arrastrar HTTP. Con `ErrorDeDominio`, el *service* habla de negocio y la traducción a HTTP vive en un solo sitio.
</details>

<details>
<summary>2. Validas los tickets con <code>FileExtensionValidator(["jpg", "png", "pdf"])</code>. ¿Es suficiente?</summary>

No. La extensión la pone el cliente, igual que el `Content-Type`. Hay que mirar el **contenido** (*magic bytes*, `python-magic`, o abrirlo con Pillow), además de limitar el tamaño.
</details>

<details>
<summary>3. Hay un bug en una <i>view</i> y lanza <code>KeyError('iban')</code>. ¿Qué debe recibir Angular y dónde miras tú el error?</summary>

Angular: un 500 con `{"type": "error_interno", …, "request_id": "9c1f…"}`, sin el mensaje interno. Tú: en los *logs*/Sentry, buscando ese `request_id`, donde está el *traceback* completo.
</details>

<details>
<summary>4. Renombras <code>importe</code> a <code>cantidad</code> en <code>MovimientoSerializer</code>. ¿Cuándo te enteras de lo que se rompe en Angular?</summary>

Al regenerar el *schema* y los tipos: `ng build` falla en cada sitio que usaba `importe`. Sin ese paso (interfaces escritas a mano), te enterarías en producción, con un `undefined` en pantalla.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión. **Parte A (archivos):** la subida con `multipart/form-data` (§1), las subidas directas a S3 (§2) y las descargas, privadas y en *streaming* (§3). **Parte B (errores):** el problema (§4), el formato (§5), las *domain exceptions* (§6), el *exception handler* (§7) y los errores fuera de DRF (§8). **Parte C (OpenAPI):** generar el *schema* (§9), ayudar al generador (§10) pasar de OpenAPI a TypeScript (§11) y versionar el contrato: v2 y la retirada de v1 (§12).

---

## Parte A · Archivos

### 1. *Upload* con `multipart/form-data`

El navegador sube archivos con `multipart/form-data` (Angular: un `FormData`, módulo 51). DRF lo parsea con `MultiPartParser` (lo activamos en el módulo 32) y el archivo llega en `request.data` / `request.FILES` como `UploadedFile`.

Casi todos los formatos empiezan por unos bytes fijos, su firma (*magic bytes*): un PNG por `\x89PNG`, un PDF por `%PDF`, un JPEG por `\xff\xd8\xff`. libmagic lee el principio del archivo y reconoce el formato por esa firma, diga lo que diga el nombre.

```python
# tickets/api/serializers.py
from django.core.validators import FileExtensionValidator
from django.utils.translation import gettext as _
from rest_framework import serializers

from tickets.models import Ticket

TAMANO_MAXIMO = 10 * 1024 * 1024        # 10 MB
TIPOS_PERMITIDOS = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


def validar_tipo_real(archivo):
    """Comprueba el tipo por el CONTENIDO, no por la extensión ni el Content-Type del cliente."""
    import magic                                     # uv add python-magic (necesita libmagic)
    cabecera = archivo.read(2048)                    # la firma está al principio: bastan los primeros 2 KB
    archivo.seek(0)                                  # rebobina: quien lea después (el storage) empieza en el byte 0
    tipo = magic.from_buffer(cabecera, mime=True)
    if tipo not in TIPOS_PERMITIDOS:
        raise serializers.ValidationError(_("Tipo de archivo no admitido (%(tipo)s).") % {"tipo": tipo})


class SubirTicketSerializer(serializers.ModelSerializer):
    imagen = serializers.FileField(
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp", "pdf"]), validar_tipo_real],
    )

    class Meta:
        model = Ticket
        fields = ["id", "imagen", "hogar", "estado", "creado"]
        read_only_fields = ["estado", "creado"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 🔐 hogar es una FK: solo puede nombrar los suyos (la regla del módulo 33 §9). Sin esto, cualquier id vale
        if request := self.context.get("request"):
            self.fields["hogar"].queryset = Hogar.objects.filter(miembros=request.user)

    def validate_imagen(self, archivo):
        if archivo.size > TAMANO_MAXIMO:
            raise serializers.ValidationError(_("El archivo supera los 10 MB."))
        return archivo
```

```python
# tickets/api/views.py
class TicketViewSet(mixins.CreateModelMixin, mixins.ListModelMixin,
                    mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    parser_classes = [MultiPartParser]          # solo multipart en esta vista
    throttle_scope = "subidas"

    def get_serializer_class(self):
        return SubirTicketSerializer if self.action == "create" else TicketSerializer

    def get_queryset(self):
        return Ticket.objects.filter(hogar__miembros=self.request.user)

    def perform_create(self, serializer):
        ticket = serializer.save(subido_por=self.request.user)      # ImageField/FileField → STORAGES (S3, módulo 20)
        transaction.on_commit(lambda: procesar_ticket.delay(ticket.pk))   # OCR + IA en Celery (módulo 26)
```

Respuesta `201` inmediata con `estado: "pendiente"`; el resultado llega por WebSocket (módulo 25).

Límites a tener en cuenta (todos deben cuadrar):

| Dónde | Ajuste | ¿Rechaza el archivo? |
|---|---|---|
| nginx | `client_max_body_size 12m;` | **Sí, y antes de recibirlo**: 413 sin que llegue a Django. Es **el** límite de tamaño de verdad |
| Django | `DATA_UPLOAD_MAX_MEMORY_SIZE` (*body* **sin** contar los archivos; DRF 3.17.2+ lo respeta al parsear) | No con archivos: limita el resto del *body* (campos, JSON) |
| Django | `FILE_UPLOAD_MAX_MEMORY_SIZE` | No: solo decide dónde se guarda mientras llega (memoria o archivo temporal en disco) |
| Serializer | `validate_imagen` | Sí, con un mensaje claro para el usuario, pero el archivo **ya se ha recibido** entero |

Por eso el límite de nginx va un poco por encima del del *serializer*: lo que se pasa por poco recibe el 400 con el mensaje en `errors.imagen`; lo desproporcionado ni siquiera entra. Ese 413 lo genera nginx, no nuestro *handler*: no lleva el formato de error del §5. El *interceptor* de Angular (módulo 51) lo convierte en un `ErrorApi` con `type` `'error'`, así que el mensaje para el usuario se decide por el *status* 413.

### 2. *Uploads* grandes directos a S3 (*presigned URLs*)

Para archivos de decenas de MB (un extracto bancario de varios años, un vídeo), que el archivo **no pase por Django**:

1. Angular pide `POST /api/v1/importaciones/url-subida/` → Django genera una ***presigned URL*** (URL prefirmada) de subida de S3 válida 5 minutos para una *key* (clave) concreta.
2. Angular hace `PUT` del archivo directamente a S3.
3. Angular avisa `POST /api/v1/importaciones/` con la *key* → Django comprueba que existe y encola el procesamiento.

```python
from storages.backends.s3 import S3Storage

def url_subida_prefirmada(clave: str, content_type: str) -> str:
    s3 = S3Storage().connection.meta.client
    return s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": clave, "ContentType": content_type},
        ExpiresIn=300,
    )
```

Para el proyecto (extractos de pocos MB) el *upload* normal basta; este *pattern* es el siguiente paso.

### 3. *Downloads*

Archivos **privados** (el ticket de un usuario, el PDF de su informe): nunca una URL pública fija.

```python
@action(detail=True, methods=["get"])
def archivo(self, request, pk=None, **kwargs):
    ticket = self.get_object()                                   # 🔐 get_queryset + permisos de objeto
    if isinstance(ticket.imagen.storage, S3Storage):              # en tests: InMemoryStorage
        # redirige a una URL firmada de corta duración (módulo 20)
        return redirect(ticket.imagen.storage.url(ticket.imagen.name, expire=60))
    return FileResponse(ticket.imagen.open("rb"), as_attachment=True,
                        filename=f"ticket-{ticket.pk}{Path(ticket.imagen.name).suffix}")
```

En producción con disco local, servir el archivo desde Django ocupa un *worker* durante toda la descarga. La pieza profesional: Django solo **autoriza** y responde con la *header* `X-Accel-Redirect` (nginx) o `X-Sendfile` (Apache), y es el servidor web quien envía los bytes. Con S3, la URL firmada ya hace eso.

Generados al vuelo (exportar a CSV o Excel). `csv.writer` necesita un objeto con `write()`; `Eco` (módulo 20) no guarda nada: devuelve la línea ya formateada, y así `writerow()` nos da el texto de cada fila para enviarlo según se genera:

```python
import csv
from django.http import StreamingHttpResponse


class Eco:
    def write(self, valor):
        return valor


@action(detail=False, methods=["get"], url_path="exportar")
def exportar(self, request, **kwargs):
    qs = self.filter_queryset(self.get_queryset()).values_list("fecha", "concepto", "categoria__nombre", "importe")
    escritor = csv.writer(Eco(), delimiter=";")

    def generar():                                   # streaming: memoria constante
        yield escritor.writerow(["fecha", "concepto", "categoría", "importe"])
        for fila in qs.iterator(chunk_size=2000):
            yield escritor.writerow(fila)

    response = StreamingHttpResponse(generar(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="gastos.csv"'
    return response
```

Reutiliza los *filters* de la *view*: el usuario exporta **lo que está viendo**. Para exportaciones muy grandes o en Excel (openpyxl), genera el archivo en una *task* de Celery y avisa cuando esté listo.

> En Angular, la *download* se hace con `HttpClient` y `responseType: 'blob'` (si hay que enviar el *token* en el *header*) y se ofrece al usuario con un enlace temporal (`URL.createObjectURL`). Lo veremos en el módulo 51. Recuerda exponer el *header*: `CORS_EXPOSE_HEADERS = ["Content-Disposition"]` si hay CORS.

---

## Parte B · Errores con un formato único

### 4. El problema

Por defecto, los errores de DRF tienen formas distintas:

```json
{"detail": "Not found."}                                   // 404
{"titulo": ["This field is required."]}                    // 400 de validación
{"non_field_errors": ["…"]}                                // 400 de validate()
[ "…" ]                                                    // ValidationError("texto") en una vista
```

Y un error de tu código (una `ValidationError` de Django, un `IntegrityError`) es un 500 **en HTML**: la página técnica con el *traceback* si `DEBUG=True`, y "Server Error (500)" si no. En ningún caso el JSON que espera Angular, que necesita **una única forma** para mostrar errores con un solo *interceptor*.

### 5. Formato elegido

Inspirado en *Problem Details* (RFC 9457), simplificado:

```json
{
  "type": "validacion",
  "title": "Los datos enviados no son válidos.",
  "status": 400,
  "detail": null,
  "errors": {"importe": ["El importe debe ser positivo."], "lineas.1.precio_unitario": ["Introduzca un número válido."]},
  "request_id": "9c1f…"
}
```

- `type`: código estable que Angular puede usar en un `switch` (`validacion`, `no_autenticado`, `sin_permiso`, `no_encontrado`, `metodo_no_permitido`, `tipo_no_soportado`, `limite_peticiones`, `en_uso`, `error_interno`, `error` para cualquier otro *status*, o códigos de dominio como `ejemplar_no_disponible`).
- `title`: el mensaje para el usuario, fijo por tipo de error y traducido.
- `detail`: información adicional de **este** error. Puede ser un texto (el mensaje concreto de DRF, si aporta algo) o, en los errores de dominio, un objeto con el contexto (`{"prestamo_id": 7}`): Angular tiene que aceptar las dos formas.
- `errors`: solo en validación, con las claves **aplanadas** (`lineas.1.precio_unitario`) para casarlas con los *controls* del *form*.
- `request_id`: para buscar el error en los *logs* (módulo 30).

Un error de dominio, un 409:

```json
{"type": "prestamo_ya_devuelto", "title": "El préstamo ya estaba devuelto.", "status": 409,
 "detail": {"prestamo_id": 7}, "errors": null, "request_id": "9c1f…"}
```

Qué se simplifica respecto al RFC, y qué cuesta. El RFC pide que `type` sea una URI (*Uniform Resource Identifier*, `https://biblioteca.example/errores/ejemplar-no-disponible`) y que la *response* lleve `Content-Type: application/problem+json`. Aquí `type` es un código corto y el *content type* es `application/json`: el único *client* es nuestro Angular, que hace `switch` sobre `type` y lee el JSON igual. El coste es que una herramienta o un *client* genérico que reconozca *problem details* por su *media type* no reconocerá estas respuestas. Si la API fuera pública o la consumieran terceros, cambia a lo del RFC: `type` como URI, el código corto en un campo extra (`code`) y `content_type="application/problem+json"` en `_problema`.

### 6. *Domain exceptions* (excepciones de dominio)

Los *services* lanzan *exceptions* **propias**, sin saber nada de HTTP; un único sitio las traduce:

```python
# core/exceptions.py
from django.utils.translation import gettext_lazy as _  # atributos de clase: lazy (módulo 28)


class ErrorDeDominio(Exception):
    """Base de los errores de negocio. Cada subclase dice cómo se ve en la API."""
    codigo = "error_de_dominio"
    status = 409
    mensaje = _("La operación no es posible en el estado actual.")

    def __init__(self, mensaje: str | None = None, **contexto):
        super().__init__(mensaje or self.mensaje)
        self.mensaje = mensaje or self.mensaje
        self.contexto = contexto


# prestamos/exceptions.py
class EjemplarNoDisponible(ErrorDeDominio):
    codigo = "ejemplar_no_disponible"
    mensaje = _("El ejemplar no está disponible.")


class PrestamoYaDevuelto(ErrorDeDominio):
    codigo = "prestamo_ya_devuelto"
    mensaje = _("El préstamo ya estaba devuelto.")


class LimitePrestamosAlcanzado(ErrorDeDominio):
    codigo = "limite_prestamos"
    status = 422  # la petición es válida, pero la regla del socio la rechaza
    mensaje = _("Has alcanzado el máximo de préstamos activos.")
```

El criterio del 409 frente al 422 es el del módulo 32 §2: 409 cuando choca con el *state* de ese recurso; 422 cuando la petición es correcta pero una regla de negocio la rechaza.

Los *services* de los módulos 09, 13, 15 y 32 pasan a heredar de `ErrorDeDominio` (antes eran `Exception`) y las *views* **ya no necesitan `try/except`**.

### 7. El *exception handler*

```python
# core/api/exceptions.py
import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.utils.translation import gettext_lazy as _
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as handler_drf
from rest_framework.views import set_rollback

from core.exceptions import ErrorDeDominio
from core.logging import request_id_var

logger = logging.getLogger(__name__)

# gettext_lazy: se traducen al responder, según el Accept-Language de cada petición (módulo 28).
TITULOS = {
    400: ("validacion", _("Los datos enviados no son válidos.")),
    401: ("no_autenticado", _("Debes iniciar sesión.")),
    403: ("sin_permiso", _("No tienes permiso para realizar esta acción.")),
    404: ("no_encontrado", _("El recurso no existe.")),
    405: ("metodo_no_permitido", _("Método no permitido.")),
    415: ("tipo_no_soportado", _("Tipo de contenido no soportado.")),
    429: ("limite_peticiones", _("Demasiadas peticiones. Inténtalo más tarde.")),
}


def _aplanar(errores, prefijo=""):
    """{"lineas": {1: {"precio": ["…"]}}} → {"lineas.1.precio": ["…"]}"""
    if isinstance(errores, dict):
        plano = {}
        for clave, valor in errores.items():
            plano.update(_aplanar(valor, f"{prefijo}.{clave}" if prefijo else str(clave)))
        return plano
    if isinstance(errores, list) and errores and isinstance(errores[0], (dict, list)):
        plano = {}
        for i, valor in enumerate(errores):
            if valor:
                plano.update(_aplanar(valor, f"{prefijo}.{i}" if prefijo else str(i)))
        return plano
    lista = errores if isinstance(errores, list) else [errores]
    return {prefijo or "non_field_errors": [str(e) for e in lista]}


def _problema(status_code, tipo, titulo, detail=None, errors=None, headers=None):
    return Response(
        {
            "type": tipo,
            "title": titulo,
            "status": status_code,
            "detail": detail,
            "errors": errors,
            "request_id": request_id_var.get(),
        },
        status=status_code,
        headers=headers,
    )


def manejador_errores(exc, context):
    # Respondemos en vez de dejar subir la excepción: con ATOMIC_REQUESTS, la transacción de la
    # petición se confirmaría con lo que se escribió antes del error. DRF lo evita en su handler
    # con set_rollback(); como devolvemos respuestas propias, lo llamamos aquí, para todas.
    set_rollback()

    # 1. Errores de dominio → su status y código
    if isinstance(exc, ErrorDeDominio):
        return _problema(exc.status, exc.codigo, exc.mensaje, detail=exc.contexto or None)

    # 1b. Borrar algo que otros registros protegen (on_delete=PROTECT): conflicto, no 500
    if isinstance(exc, ProtectedError):
        return _problema(409, "en_uso", _("No se puede borrar: hay registros que dependen de él."))

    # 2. ValidationError de Django (validate_password, full_clean, validadores de modelo) → 400
    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(
            exc.message_dict if hasattr(exc, "error_dict") else {"non_field_errors": exc.messages}
        )

    # 3. Lo que DRF ya sabe tratar (APIException, Http404, PermissionDenied)
    respuesta = handler_drf(exc, context)
    if respuesta is None:
        # 4. Cualquier otra cosa: 500 sin detalles internos (el traceback va a logs/Sentry)
        logger.exception("Error no controlado en %s", context["view"].__class__.__name__)
        return _problema(500, "error_interno", _("Ha ocurrido un error inesperado."))

    codigo = respuesta.status_code
    tipo, titulo = TITULOS.get(codigo, ("error", _("Error.")))
    cabeceras = {k: v for k, v in respuesta.items()}  # conserva WWW-Authenticate, Retry-After…
    if isinstance(exc, exceptions.ValidationError):
        return _problema(codigo, tipo, titulo, errors=_aplanar(respuesta.data), headers=cabeceras)
    detalle = respuesta.data.get("detail") if isinstance(respuesta.data, dict) else respuesta.data
    return _problema(
        codigo, tipo, titulo, detail=str(detalle) if detalle else None, headers=cabeceras
    )
```

```python
REST_FRAMEWORK = {
    ...,
    "EXCEPTION_HANDLER": "core.api.exceptions.manejador_errores",
}
```

Los títulos de `TITULOS` van con `gettext_lazy` porque el diccionario se crea **al importar** el módulo, antes de que haya *request*: con `gettext` se quedarían en el idioma del arranque (la pregunta de entrevista del módulo 28). Con `gettext_lazy`, cada respuesta sale en el idioma de su *request*; Angular manda `Accept-Language` y su versión en inglés (módulo 59) recibe *"The submitted data is not valid."*. Después, como en el módulo 28: `makemessages -l en`, los `msgstr` en `locale/en/LC_MESSAGES/django.po` y `compilemessages`.

> ⚠️ Al devolver nosotros la respuesta en el caso 4, Django **no** ve la *exception*: el `logger.exception` es lo que la envía a Sentry (la integración captura los `ERROR` de *logging*). Por la misma razón, en los tests `DEBUG_PROPAGATE_EXCEPTIONS` no cambia nada (DRF solo relanza si el *handler* devuelve `None`, y el nuestro nunca lo hace): el *traceback* se ve en el *log*, y así lo comprueba `test_500_sin_detalles_internos` con `caplog`. No dependas de leer un 500 genérico.

> 🔐 **`set_rollback()` al principio del *handler*.** El *handler* de DRF marca la *transaction* de la *request* para *rollback* cuando convierte una *exception* en *response*; el nuestro devuelve *responses* propias (casos 1, 1b y 4), así que lo llamamos nosotros, para todas. Sin `ATOMIC_REQUESTS` no hace nada. Con `ATOMIC_REQUESTS = True` (módulo 34 §8), evita que se confirme lo que la *view* escribió antes del error: Django solo deshace la *transaction* si la *exception* sale de la *view*, y aquí no sale, se convierte en un 409 o un 500. Lo comprueba `test_un_error_respondido_deshace_lo_escrito_con_atomic_requests`.

Y la *view* del módulo 32 queda así:

```python
class DevolverPrestamo(APIView):
    def post(self, request, version, pk):
        prestamo = get_object_or_404(Prestamo.objects.filter(socio=request.user), pk=pk)
        prestamo = devolver(prestamo)            # PrestamoYaDevuelto → 409 {"type": "prestamo_ya_devuelto", …}
        return Response(PrestamoSerializer(prestamo).data)
```

### 8. Errores fuera de DRF

Las URLs que no pasan por DRF (una ruta inexistente, `/admin/`) usan los *handlers* de Django. Para que `/api/v1/no-existe/` también devuelva JSON:

```python
# config/urls.py
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"

# core/views.py
def error_404(request, exception):
    if request.path.startswith("/api/"):
        return JsonResponse({"type": "no_encontrado", "title": _("El recurso no existe."), "status": 404}, status=404)
    return page_not_found(request, exception)


def error_500(request):  # sin exception: Django no la pasa al de 500
    if request.path.startswith("/api/"):
        return JsonResponse({"type": "error_interno", "title": _("Ha ocurrido un error inesperado."), "status": 500}, status=500)
    return server_error(request)
```

Django solo usa `handler404` y `handler500` con `DEBUG=False`. Con `DEBUG=True`, `/api/v1/no-existe/` sigue enseñando la página técnica amarilla: para verlo en desarrollo, arranca con `DEBUG=False` o confía en el test (`test_404_fuera_de_drf_tambien_en_json`: los tests corren siempre con `DEBUG=False`). Los *imports* (`page_not_found`, `server_error`, `JsonResponse`) y la versión final con `_problema_json`, en la solución.

Lo mismo con el bloqueo por intentos de *login* (módulo 29 §8): la respuesta la construye django-axes, fuera de DRF, así que su función también da el formato único en la API (`type: "cuenta_bloqueada"`, con `Retry-After`):

```python
# core/seguridad.py
def respuesta_de_bloqueo(request, original_response=None, credentials=None):
    """Lo que recibe quien ha superado los intentos (429, con Retry-After). En la API, JSON."""
    segundos = int(get_cool_off(request).total_seconds())
    mensaje = _("Demasiados intentos fallidos. Vuelve a intentarlo dentro de %(minutos)d minutos.")
    mensaje %= {"minutos": max(1, segundos // 60)}
    cabeceras = {"Retry-After": str(segundos)}
    if request.path.startswith("/api/"):  # el formato de error de la API (módulo 38)
        cuerpo = {
            "type": "cuenta_bloqueada",
            "title": mensaje,
            "status": 429,
            "detail": None,
            "errors": None,
            "request_id": request_id_var.get(),
        }
        return JsonResponse(cuerpo, status=429, headers=cabeceras)
    return HttpResponse(mensaje, status=429, headers=cabeceras, content_type="text/plain")
```

---

## Parte C · Documentación OpenAPI con drf-spectacular

### 9. Generar el *schema*

```python
# base.py
SPECTACULAR_SETTINGS = {
    "TITLE": "API de la Biblioteca",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,         # no listar /api/schema/ dentro del propio schema
    "COMPONENT_SPLIT_REQUEST": True,       # esquemas distintos para petición y respuesta (read_only/write_only)
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]",  # quita /api/v1 de los nombres de las operaciones y de las etiquetas
    # dos models tienen un enum "Estado": sin nombre propio, spectacular inventa uno (EstadoXyzEnum) y avisa
    "ENUM_NAME_OVERRIDES": {"EstadoPrestamoEnum": "prestamos.models.Prestamo.Estado"},
}
```

```python
# config/urls.py
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

urlpatterns += [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
```

```bash
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn
```

`/api/docs/` muestra Swagger UI: puedes autenticarte con el botón *Authorize* (Bearer) y probar cada *endpoint*. En producción, protégela (solo *staff*) con `SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.IsAdminUser"]` (se autentica con las *authentication classes* de la API, que incluyen la *session*), o sírvela solo en preproducción.

### 10. Ayudar al generador (*schema generator*)

drf-spectacular deduce casi todo de *serializers*, *views*, *filters* y *pagination*. Donde no puede (*views* `APIView` sin *serializer*, *responses* distintas por código, `SerializerMethodField` sin *type*):

```python
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view


@extend_schema_view(
    list=extend_schema(summary="Listar libros", description="Admite filtros, búsqueda y orden."),
    retrieve=extend_schema(summary="Detalle de un libro"),
)
class LibroViewSet(viewsets.ModelViewSet): ...


class PrestamoViewSet(...):
    @extend_schema(
        request=None,
        responses={
            200: PrestamoSerializer,
            409: OpenApiResponse(response=ProblemaSerializer, description="El préstamo ya estaba devuelto."),
        },
    )
    @action(detail=True, methods=["post"])
    def devolver(self, request, pk=None, **kwargs): ...


class EstadisticasCatalogo(APIView):
    @extend_schema(responses=EstadisticasSerializer)    # un Serializer solo para documentar la forma
    def get(self, request, version): ...
```

> 🔎 **Comprobado al generar el *schema* de la biblioteca:** hay dos casos que drf-spectacular no resuelve solo, y que aparecen en casi cualquier API.
> 1. **`get_queryset()` que usa `request.user`** falla al generar el *schema* (no hay usuario real: `Field 'id' expected a number but got AnonymousUser`). drf-spectacular avisa y no puede deducir el *type* del `id`. Hay dos formas de evitarlo, y basta una. La biblioteca declara `queryset = Prestamo.objects.none()` en la clase (módulo 37): drf-spectacular lo usa para deducir el *model* y no llama a `get_queryset()`. Gastos corta dentro de `get_queryset()` (`hogares/api/views.py`):
>    ```python
>    def get_queryset(self):
>        if getattr(self, "swagger_fake_view", False):     # generación del esquema
>            return Prestamo.objects.none()
>        return Prestamo.objects.filter(socio=self.request.user)...
>    ```
> 2. **`APIView` y `@api_view` sin *serializer*** (*login*, *refresh*, estadísticas, verificar email) se **omiten** del *schema* con "unable to guess serializer". Decóralas con `@extend_schema(request=..., responses=...)` o conviértelas en `GenericAPIView` con `serializer_class`. Si no, Angular no tendrá sus *types*.

- *Types* en `SerializerMethodField`: anotación de retorno (`-> str | None`, módulo 33) o `@extend_schema_field(OpenApiTypes.URI)`.
- `ProblemaSerializer` documenta nuestro formato de error para que Angular tenga su *type*.
- *Warnings* del comando `spectacular`: trátalos como errores en la CI; cada *warning* es un *type* `any` en Angular.

### 11. De OpenAPI a TypeScript

Con el *schema*, Angular **no escribe a mano** las *interfaces* de la API:

```bash
# en el frontend
npx openapi-typescript http://localhost:8000/api/schema/ -o src/app/api/schema.d.ts
```

```ts
import type { components } from './api/schema';
export type Libro = components['schemas']['Libro'];
export type PaginatedLibroListaList = components['schemas']['PaginatedLibroListaList'];
```

Si cambias un *field* en Django, el *build* de Angular falla donde se use: el contrato está verificado por el compilador. Lo integraremos en el módulo 51 y en la CI (módulo 66): generar el *schema*, generar los *types* y comprobar que no hay cambios sin *commitear*.

> Alternativas que generan también los *services* (`ng-openapi-gen`, `openapi-generator` con `typescript-angular`). En el curso generamos **solo *types*** y escribimos los *services* a mano con `HttpClient`/`httpResource`, para controlar la *cache*, los errores y los *signals*.

### 12. Versionar el contrato: v2 y la retirada de v1

El módulo 32 (§10) explica cuándo hace falta una versión nueva. Aquí, el ejemplo completo: en v2, el *field* `publicado` de los libros se llama `fecha_publicacion`. Renombrar rompe a cualquier cliente que lea `publicado`, así que no puede hacerse en v1.

**1. Los *serializers* de v2 heredan de los de v1** y solo cambian lo que cambia:

```python
# catalogo/api/serializers.py
# ── módulo 38: v2 del contrato de libros ──
def _en_v2(campos: list[str]) -> list[str]:
    return ["fecha_publicacion" if c == "publicado" else c for c in campos]


class LibroListaV2Serializer(LibroListaSerializer):
    """v2: "publicado" se llama "fecha_publicacion". Renombrar un campo rompe a los clientes que
    lo leen: por eso es otra versión y no un cambio en v1."""

    fecha_publicacion = serializers.DateField(source="publicado", read_only=True)

    class Meta(LibroListaSerializer.Meta):
        fields = _en_v2(LibroListaSerializer.Meta.fields)


class LibroV2Serializer(LibroSerializer):
    fecha_publicacion = serializers.DateField(source="publicado", required=False, allow_null=True)

    class Meta(LibroSerializer.Meta):
        fields = _en_v2(LibroSerializer.Meta.fields)

    def validate_fecha_publicacion(self, valor):
        return self.validate_publicado(valor)  # la misma regla que v1, con el nombre de v2
```

`source="publicado"` hace que el *field* de v2 lea y escriba la misma columna. `_en_v2()` deriva la lista de *fields* de la de v1: un *field* que se añada en v1 (compatible) aparece también en v2 sin tocar nada.

**2. El *ViewSet* elige por versión.** La lógica, los permisos y las *queries* son los mismos:

```python
# catalogo/api/views.py, en LibroViewSet
    def get_serializer_class(self):
        v2 = self.request.version == "v2"  # módulo 38: el mismo ViewSet sirve las dos versiones
        if self.action == "list":
            return LibroListaV2Serializer if v2 else LibroListaSerializer
        if self.action == "portada":
            return PortadaSerializer
        return LibroV2Serializer if v2 else LibroSerializer
```

**3. La versión se admite en *settings*** (`"ALLOWED_VERSIONS": ["v1", "v2"]` en `REST_FRAMEWORK`). Una que no esté (`/api/v3/`) es un 404. **La autenticación se queda en v1**, porque la *cookie* del *refresh* lleva `path=/api/v1/auth/` (módulo 35): con `/api/v2/auth/refresh/`, el navegador no la enviaría. Un cliente de v2 se autentica en v1 y usa v2 para los libros:

```python
# config/urls.py
urlpatterns = [
    path("admin/", admin.site.urls),
    # La autenticación no se versiona con los recursos: solo existe en v1, y su cookie de refresh
    # lleva path=/api/v1/auth/ (módulo 35). Con /api/v2/auth/, el navegador no la enviaría
    re_path(r"^api/(?P<version>v1)/auth/", include("usuarios.api.urls")),  # módulo 38
    path("api/<str:version>/", include("config.api_urls")),  # módulo 32
    # módulo 38: esquema OpenAPI y documentación (Swagger UI y Redoc)
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/schema/v2/", SpectacularAPIView.as_view(api_version="v2"), name="schema-v2"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
```

La `re_path` con `(?P<version>v1)` va **antes** que la ruta con `<str:version>`, y `config/api_urls.py` ya no incluye `auth/`: `/api/v2/auth/login/` no existe. Cada versión tiene su *schema*: `/api/schema/` es el de v1 (el `schema.yml` que compara la CI y del que Angular genera sus tipos) y `/api/schema/v2/` el de v2 (`SpectacularAPIView(api_version="v2")`; con el comando, `spectacular --api-version v2`).

**4. Anunciar la retirada.** Cuando los clientes de v1 tienen adónde ir, se fija la fecha en *settings*:

```python
# config/settings/base.py
# ── Versiones de la API que se van a retirar (módulo 38) ──
# Cuando los clientes de una versión tienen sucesora, se anuncia aquí. Por ejemplo:
#   "v1": {"deprecada": datetime(2027, 1, 1, tzinfo=UTC),
#          "retirada": datetime(2027, 7, 1, tzinfo=UTC), "sucesora": "v2",
#          "documentacion": "https://biblioteca.example.com/api/migrar-a-v2"}
# Desde "deprecada", sus respuestas llevan Deprecation, Sunset y Link; desde "retirada", 410 Gone.
API_VERSIONES_DEPRECADAS: dict = {}
```

Y un *middleware* hace el resto. Lo hace un *middleware* y no cada *view* porque la deprecación es de **toda** la versión, también de los *endpoints* que no cambian:

```python
# core/middleware.py
class VersionesDeprecadasMiddleware:
    """Módulo 38: avisa a quien usa una versión de la API que se va a retirar y, pasada la fecha,
    la retira. Las fechas, en settings.API_VERSIONES_DEPRECADAS.

    - Deprecation (RFC 9745): desde cuándo está deprecada, como fecha estructurada (@segundos).
    - Sunset (RFC 8594): cuándo dejará de funcionar.
    - Link: la sucesora (rel="successor-version") y la guía de migración (rel="deprecation").
    - Un aviso en los logs por petición: quién sigue usándola (con su User-Agent), para saber
      cuándo se puede retirar sin romper a nadie.
    """

    VERSION = re.compile(r"^/api/(v\d+)/")
    logger = logging.getLogger("api.versiones")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        coincide = self.VERSION.match(request.path)
        plan = coincide and settings.API_VERSIONES_DEPRECADAS.get(coincide.group(1))
        if not plan or timezone.now() < plan["deprecada"]:
            return self.get_response(request)
        version = coincide.group(1)
        enlaces = f'</api/{plan["sucesora"]}/>; rel="successor-version"'
        if plan.get("documentacion"):
            enlaces += f', <{plan["documentacion"]}>; rel="deprecation"'
        if timezone.now() >= plan["retirada"]:
            respuesta = JsonResponse(
                {
                    "type": "version_retirada",
                    "title": _("Esta versión de la API ya no existe. Usa %(sucesora)s.")
                    % {"sucesora": plan["sucesora"]},
                    "status": 410,
                    "detail": None,
                    "errors": None,
                    "request_id": request_id_var.get(),
                },
                status=410,
            )
            respuesta["Link"] = enlaces
            return respuesta
        respuesta = self.get_response(request)  # request.user: ya el del JWT (DRF lo asigna)
        respuesta["Deprecation"] = f"@{int(plan['deprecada'].timestamp())}"
        respuesta["Sunset"] = http_date(plan["retirada"].timestamp())
        respuesta["Link"] = enlaces
        self.logger.warning(
            "Petición a la API %s, deprecada: %s %s",
            version,
            request.method,
            request.path,
            extra={
                "version_api": version,
                "usuario_id": getattr(request.user, "pk", None),
                "user_agent": request.headers.get("User-Agent", "")[:200],
            },
        )
        return respuesta
```

Va en `MIDDLEWARE` después de `RequestIdMiddleware` (el 410 lleva `request_id`) y de `AuthenticationMiddleware` (el aviso de los *logs* usa `request.user`):

```python
MIDDLEWARE = [
    "core.middleware.RequestIdMiddleware",
    ...,
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    ...,
    "core.middleware.VersionesDeprecadasMiddleware",   # módulo 38: avisa (y retira) versiones
]
```

- **`Deprecation: @1767225600`** es una *structured field date* (RFC 9745): "deprecada desde esa fecha" en segundos desde 1970. Antes del RFC se usaba `Deprecation: true`; es la misma idea.
- **`Sunset`** (RFC 8594) es una fecha HTTP (`Wed, 01 Jul 2027 00:00:00 GMT`), la de `http_date()`.
- **`Link`** apunta a la sucesora (`rel="successor-version"`) y a la guía de migración (`rel="deprecation"`).
- **El aviso en los *logs*** dice quién sigue en v1. Con el `User-Agent` sabes qué cliente (la app de iOS 2.3, un script de otra empresa) y con el `usuario_id`, a quién escribir. Va **después** de `get_response()`: el usuario del JWT lo pone DRF durante la *view*, y antes sería anónimo.
- **Pasada `retirada`, 410 Gone**, en el formato de errores de la API y con el `Link` a la sucesora. No se ejecuta nada.

```python
# catalogo/tests/test_versiones.py
def plan(deprecada, retirada):
    return {
        "v1": {
            "deprecada": deprecada,
            "retirada": retirada,
            "sucesora": "v2",
            "documentacion": "https://biblioteca.example.com/api/migrar-a-v2",
        }
    }


def test_v1_y_v2_del_mismo_libro(api):
    libro = LibroFactory(publicado="1965-08-01")
    v1 = api.get(f"/api/v1/libros/{libro.pk}/").json()
    v2 = api.get(f"/api/v2/libros/{libro.pk}/").json()
    assert v1["publicado"] == v2["fecha_publicacion"] == "1965-08-01"
    assert "fecha_publicacion" not in v1 and "publicado" not in v2
    fila = api.get("/api/v2/libros/").json()["results"][0]
    assert fila["fecha_publicacion"] == "1965-08-01" and "publicado" not in fila


def test_la_autenticacion_solo_esta_en_v1(socio):
    datos = {"email": socio.email, "password": "clave-segura-123"}
    assert APIClient().post("/api/v2/auth/login/", datos).status_code == 404
    assert APIClient().post("/api/v1/auth/login/", datos).status_code == 200


def test_una_version_deprecada_lo_dice_en_cada_respuesta(api, settings, caplog):
    deprecada = datetime(2026, 1, 1, tzinfo=UTC)
    settings.API_VERSIONES_DEPRECADAS = plan(deprecada, timezone.now() + timedelta(days=30))
    with caplog.at_level(logging.WARNING, logger="api.versiones"):
        r = api.get("/api/v1/libros/")
    assert r.status_code == 200
    assert r["Deprecation"] == f"@{int(deprecada.timestamp())}"
    assert r["Sunset"].endswith(" GMT")  # una fecha HTTP
    assert '</api/v2/>; rel="successor-version"' in r["Link"]
    assert 'rel="deprecation"' in r["Link"]
    assert caplog.records[0].version_api == "v1"  # quién la sigue usando, en los logs
    assert "Deprecation" not in api.get("/api/v2/libros/")  # la sucesora, no


def test_una_version_retirada_es_410(api, settings):
    settings.API_VERSIONES_DEPRECADAS = plan(
        datetime(2026, 1, 1, tzinfo=UTC), timezone.now() - timedelta(minutes=1)
    )
    r = api.get("/api/v1/libros/")
    assert (r.status_code, r.json()["type"]) == (410, "version_retirada")
    assert 'rel="successor-version"' in r["Link"]
```

Con `settings.API_VERSIONES_DEPRECADAS = …` (la *fixture* `settings` de pytest-django) cada test prueba un momento del calendario sin tocar el reloj.

---

## ❌ Errores típicos

- Validar archivos por extensión o por el `Content-Type` del cliente.
- Límites de tamaño que no cuadran entre nginx, Django y el *serializer*.
- URLs públicas permanentes para archivos privados.
- Cargar un CSV de 500.000 filas en memoria para exportarlo.
- Cada *view* con su propio formato de error; `try/except` repetidos en las *views*.
- Devolver el mensaje de una *exception* interna al cliente (información sensible).
- Documentación con *warnings* ignorados (*types* `any` en el frontend).
- *Interfaces* TypeScript escritas a mano que se desincronizan de la API.

---

## 🏋️ Ejercicio

1. Expón por la API la `portada` de `Libro` (el campo es del módulo 20): un *endpoint* de *upload* que valide tamaño y tipo real, y una *action* que la descargue.
2. Crea `exportar` en préstamos (CSV en *streaming*, respetando filtros) y pruébalo con 50.000 filas generadas por el comando `seed` (módulo 19), vigilando la memoria.
3. Implementa `ErrorDeDominio`, migra las *exceptions* de `prestar`/`devolver`, el *exception handler* y quita los `try/except` de las *views*.
4. Escribe tests del formato de error: 400 con errores aplanados (incluida una lista anidada), 401, 403, 404, 409 de dominio, 429 con `Retry-After`, y un 500 provocado.
5. Configura drf-spectacular, revisa `/api/docs/` y deja `spectacular --validate --fail-on-warn` sin *warnings*.

<details>
<summary>Solución</summary>

**1. Portada por la API.** El *field* ya existe (módulo 20). Para el tipo real, un *validator* reutilizable con **libmagic** (`uv add python-magic`; libmagic, la librería de sistema, ya está en el contenedor de desarrollo del módulo 00):

```python
# core/validators.py (añade)
@deconstructible
class TipoRealValidator:
    """Comprueba el tipo por el CONTENIDO (libmagic), no por la extensión ni el Content-Type."""

    def __init__(self, tipos: list[str]):
        self.tipos = list(tipos)

    def __call__(self, archivo):
        import magic  # uv add python-magic (libmagic: en el contenedor de desarrollo, módulo 00)

        cabecera = archivo.read(2048)
        archivo.seek(0)
        tipo = magic.from_buffer(cabecera, mime=True)
        if tipo not in self.tipos:
            raise ValidationError(
                _("Tipo de archivo no admitido (%(tipo)s)."),
                code="tipo_no_admitido",
                params={"tipo": tipo},
            )

    def __eq__(self, other):
        return isinstance(other, TipoRealValidator) and self.tipos == other.tipos
```

```python
# catalogo/api/serializers.py (añade)
class PortadaSerializer(serializers.ModelSerializer):
    """PUT /libros/{id}/portada/ (multipart)."""

    # Declarar el campo sustituye a los validadores del modelo: se repiten los del módulo 20
    portada = serializers.ImageField(
        validators=[
            FileExtensionValidator(["jpg", "jpeg", "png", "webp"]),
            TamanoMaximoValidator(2),
            TipoRealValidator(["image/jpeg", "image/png", "image/webp"]),
        ]
    )

    class Meta:
        model = Libro
        fields = ["portada"]

    def to_representation(self, libro):
        request = self.context.get("request")
        url = libro.portada.url if libro.portada else None
        return {"portada": request.build_absolute_uri(url) if (url and request) else url}
```

En `LibroViewSet`, una *action* con `GET` (descargar) y `PUT` (subir, solo personal: `PUT` no es un *safe method* y `LECTURA_O_PERSONAL` lo exige). `get_serializer_class` devuelve `PortadaSerializer` cuando `self.action == "portada"` (el mensaje del 404, con `gettext as _` entre los *imports*, y `from storages.backends.s3 import S3Storage` para saber si la portada está en S3):

```python
    @action(detail=True, methods=["get", "put"], parser_classes=[MultiPartParser])
    def portada(self, request, pk=None, **kwargs):
        """GET descarga la portada; PUT (multipart, solo personal) la sustituye. Módulo 38."""
        libro = self.get_object()  # get_queryset + permisos (PUT no es SAFE → EsBibliotecario)
        if request.method == "PUT":
            serializer = self.get_serializer(libro, data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save()  # la signal del módulo 20 borra la antigua al confirmar
            return Response(serializer.data)
        if not libro.portada:
            raise NotFound(_("Este libro no tiene portada."))
        if isinstance(libro.portada.storage, S3Storage):
            return redirect(libro.portada.url)  # URL firmada de 5 minutos (módulo 20)
        return FileResponse(libro.portada.open("rb"), filename=Path(libro.portada.name).name)
```

> 🔎 Al declarar `portada = serializers.ImageField(...)` en el *serializer*, **se pierden** los *validators* del *field* del *model* (extensión y 2 MB del módulo 20): `ModelSerializer` solo los copia en los *fields* que genera él. Por eso se repiten. Y el `ImageField` de DRF ya abre el archivo con Pillow **antes** de los *validators*: un "PNG" que en realidad es un PDF da "Adjunte una imagen válida". `TipoRealValidator` es la segunda red, útil sobre todo con `FileField` (PDF de los tickets), donde Pillow no interviene.

**2. Exportar préstamos** (en `PrestamoViewSet`; `Eco` es la clase del módulo 20):

```python
    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    @action(detail=False, methods=["get"])  # GET /prestamos/exportar/?estado=…&desde=…
    def exportar(self, request, **kwargs):
        """CSV en streaming con los MISMOS filtros que el listado: exportas lo que ves."""
        filas = (
            self.filter_queryset(self.get_queryset())
            .order_by("-fecha_inicio", "-id")
            .values_list("id", "ejemplar__libro__titulo", "socio__email", "fecha_inicio", "estado")
            .iterator(chunk_size=2000)  # memoria constante aunque sean 500.000
        )
        escritor = csv.writer(Eco(), delimiter=";")

        def generar():
            yield escritor.writerow(["id", "libro", "socio", "inicio", "estado"])
            for pk, titulo, email, inicio, estado in filas:
                yield escritor.writerow([pk, titulo, email, inicio.isoformat(), estado])

        response = StreamingHttpResponse(generar(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="prestamos.csv"'
        return response
```

Con 50.000 préstamos del comando `seed` (`uv run python manage.py seed --borrar --libros 25000 --prestamos 50000`, algo más de un minuto), comprobado:

```text
streaming:         50000 filas en 2.2 s, pico de memoria 9.1 MB
lista de objetos:  50000 préstamos con select_related, pico 197.2 MB
```

(Con silk activo el pico sube a ~15 MB: silk también guarda la *request*. Mide con `USAR_SILK=0`.)

**3. *Domain exceptions* y *exception handler*.** `core/exceptions.py` del §6. Las de préstamos pasan a `prestamos/exceptions.py`:

```python
# prestamos/exceptions.py (módulo 38)
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class EjemplarNoDisponible(ErrorDeDominio):
    codigo = "ejemplar_no_disponible"
    mensaje = _("El ejemplar no está disponible.")


class PrestamoYaDevuelto(ErrorDeDominio):
    codigo = "prestamo_ya_devuelto"
    mensaje = _("El préstamo ya estaba devuelto.")


class PrestamoNoRenovable(ErrorDeDominio):
    codigo = "prestamo_no_renovable"
    mensaje = _("Este préstamo no se puede renovar.")


class LimitePrestamosAlcanzado(ErrorDeDominio):
    codigo = "limite_prestamos"
    status = 422  # la petición es válida, pero la regla del socio la rechaza
    mensaje = _("Has alcanzado el máximo de préstamos activos.")
```

En `services.py` se importan desde ahí (así `from prestamos.services import EjemplarNoDisponible` sigue funcionando) y se lanzan con contexto: `raise PrestamoYaDevuelto(prestamo_id=prestamo.pk)`.

> ⚠️ Con `ErrorDeDominio`, los datos van **como palabras clave** y aparecen en `detail`. El primer argumento posicional es el mensaje: `raise PrestamoYaDevuelto(prestamo.pk)` pondría el **id como mensaje**, y el `title` del error sería `7`.

El *handler* del §7 (ya con la rama de `ProtectedError`, que sustituye al `try/except` de `destroy` del módulo 34) y, en `REST_FRAMEWORK`, `"EXCEPTION_HANDLER": "core.api.exceptions.manejador_errores"`. Las *views* quedan sin `try/except`:

```python
    @extend_schema(
        request=PrestarSerializer,
        responses={
            201: PrestamoSerializer,
            400: ProblemaSerializer,
            409: ProblemaSerializer,
            422: ProblemaSerializer,
        },
    )
    def create(self, request, *args, **kwargs):  # POST /prestamos/ → servicio
        entrada = PrestarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        # EjemplarNoDisponible → 409 con su código: lo traduce el exception handler (módulo 38)
        prestamo = services.prestar(entrada.validated_data["ejemplar_id"], request.user)
        prestamo = self.get_queryset().get(pk=prestamo.pk)  # fecha_inicio la pone la BD
        return Response(self.get_serializer(prestamo).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={200: PrestamoSerializer, 409: ProblemaSerializer})
    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/devolver/
    def devolver(self, request, pk=None, **kwargs):
        prestamo = services.devolver(self.get_object())  # PrestamoYaDevuelto → 409
        return Response(self.get_serializer(prestamo).data)

    @extend_schema(request=None, responses={200: PrestamoSerializer, 409: ProblemaSerializer})
    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/renovar/
    def renovar(self, request, pk=None, **kwargs):
        prestamo = services.renovar(self.get_object())  # PrestamoNoRenovable → 409
        return Response(self.get_serializer(prestamo).data)
```

`PrestarSerializer` comprueba que el ejemplar existe (`validate_ejemplar_id`) para que un id inexistente sea un 400 en el *field* y no un 500. Y lo mismo en la *authentication*. Las *responses* de error construidas a mano (`Response({"detail": …}, status=400)`) **no** pasan por el *handler*, así que se convierten en *exceptions*:

```python
# usuarios/exceptions.py
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class EnlaceNoValido(ErrorDeDominio):
    codigo = "enlace_no_valido"
    status = 400
    mensaje = _("Enlace no válido o caducado.")
```

```python
# usuarios/api/views.py: CompletarRegistro (y lo mismo en ConfirmarRecuperacion)
        if usuario is None or not registro_pendiente(usuario):
            raise EnlaceNoValido()
        try:
            validar_password(s.validated_data["password"], usuario)
        except serializers.ValidationError as error:  # con la clave del campo, como el resto
            raise serializers.ValidationError({"password": error.detail}) from error
# usuarios/api/auth.py: Refresh
            raise NotAuthenticated(_("Sin sesión."))   # rest_framework.exceptions
```

Los 404 fuera de DRF. `_problema_json`, la del módulo 14, crece hasta el formato completo (`detail`, `errors` y el `request_id` del módulo 16):

```python
# core/views.py (añade y amplía)
# ── módulo 38: errores fuera de DRF con el mismo formato, solo bajo /api/ ──
from django.utils.translation import gettext as _  # noqa: E402
from django.views.defaults import page_not_found, server_error  # noqa: E402

from .middleware import request_id_var  # noqa: E402


def _problema_json(status, tipo, titulo):
    return JsonResponse(
        {
            "type": tipo,
            "title": titulo,
            "status": status,
            "detail": None,
            "errors": None,
            "request_id": request_id_var.get(),
        },
        status=status,
    )


def error_404(request, exception):
    if request.path.startswith("/api/"):
        return _problema_json(404, "no_encontrado", _("El recurso no existe."))
    return page_not_found(request, exception)


def error_500(request):
    if request.path.startswith("/api/"):
        return _problema_json(500, "error_interno", _("Ha ocurrido un error inesperado."))
    return server_error(request)
```

```python
# config/urls.py
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
```

> Los tests anteriores que miraban `r.json()["campo"]` o `{"detail": …}` pasan a `r.json()["errors"]["campo"]` y `r.json()["type"]`. Es el último cambio de forma de los errores: a partir de aquí, el contrato es estable y Angular lo maneja con un único *interceptor* (módulo 51).

**5. OpenAPI sin *warnings*.** `SPECTACULAR_SETTINGS` del §9 (añade también `"EstadoEjemplarEnum": "catalogo.models.Ejemplar.Estado"` a `ENUM_NAME_OVERRIDES`: hay dos `Estado`) y las URLs `schema`/`docs`/`redoc`. **Quita** `SILENCED_SYSTEM_CHECKS` del módulo 32. Sin más, `spectacular` da 8 errores "unable to guess serializer": estadísticas (FBV y CBV) y las seis *views* de *authentication* que heredan de `APIView`. Se documentan con *serializers* que solo describen la forma:

```python
# core/api/serializers.py — solo para DOCUMENTAR formas comunes en OpenAPI (módulo 38)
from rest_framework import serializers


class ProblemaSerializer(serializers.Serializer):
    """El formato único de error de la API (core.api.exceptions)."""

    type = serializers.CharField()
    title = serializers.CharField()
    status = serializers.IntegerField()
    detail = serializers.JSONField(allow_null=True)
    errors = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()), allow_null=True
    )
    request_id = serializers.CharField()


class MensajeSerializer(serializers.Serializer):
    detail = serializers.CharField()
```

```python
# usuarios/api/serializers.py (añade)
class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class AccessSerializer(serializers.Serializer):
    access = serializers.CharField(help_text="JWT de acceso; el refresh va en una cookie HttpOnly")
```

```python
# usuarios/api/auth.py
class Login(VistaPublicaAuth):
    throttle_scope = "login"

    @extend_schema(
        request=LoginSerializer, responses={200: AccessSerializer, 401: ProblemaSerializer}
    )
    def post(self, request, **kwargs): ...


class Refresh(VistaPublicaAuth):
    permission_classes = [DesdeLaWeb]

    @extend_schema(
        request=None, responses={200: AccessSerializer, 401: ProblemaSerializer, 403: ProblemaSerializer}
    )
    def post(self, request, **kwargs): ...


class Logout(VistaPublicaAuth):
    permission_classes = [DesdeLaWeb]

    @extend_schema(request=None, responses={204: None, 403: ProblemaSerializer})
    def post(self, request, **kwargs): ...
```

El 403 de `Refresh` y `Logout` es el de `DesdeLaWeb` (módulo 35): una página que no es de la web.

Igual con `CompletarRegistro` (`request=CompletarRegistroSerializer`), `SolicitarRecuperacion` (`request=EmailSerializer`, el que ya valida su *body* desde el módulo 35, y `responses=MensajeSerializer`), `ConfirmarRecuperacion`, las estadísticas (`EstadisticasSerializer` con `libros` y `con_ejemplares_disponibles`) y el *ticket* del WebSocket del módulo 35 (`TicketWebSocketView`: `@extend_schema(request=None, responses={201: TicketWsSerializer})`, con `ticket` y `caduca_en` en `notificaciones/api/serializers.py`). Las *actions* del `ViewSet` de préstamos declaran sus 409 con `ProblemaSerializer`. `Registro` no da error (tiene `serializer_class`), pero ese *serializer* describe la *request*, no la *response*: se le declara `@extend_schema(responses={202: MensajeSerializer})`.

```bash
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn   # sin salida, exit 0
```

Abre `http://localhost:8000/api/docs/`, pulsa **Authorize**, pega un `access` de `/auth/login/` y prueba `GET /api/v1/prestamos/`.

> ⚠️ Swagger UI carga su JavaScript de un CDN, y la CSP **obligatoria** de producción (módulo 29) lo bloquea. En producción, o no publiques `/api/docs/` (sirve el *schema* solo en preproducción), o instala `drf-spectacular-sidecar` para servir esos archivos desde tu dominio.

**4 y tests:**

```python
"""Ejercicio del módulo 38: archivos, formato único de error y esquema OpenAPI."""

import io
import tracemalloc
from datetime import timedelta

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection, transaction
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from catalogo.models import Libro
from catalogo.tests.factories import EjemplarFactory, LibroFactory
from core.api.exceptions import _aplanar
from core.exceptions import ErrorDeDominio
from prestamos.models import Prestamo
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
CLAVES = {"type", "title", "status", "detail", "errors", "request_id"}


@pytest.fixture
def api(socio):
    cliente = APIClient()
    cliente.force_authenticate(socio)
    return cliente


@pytest.fixture
def personal(bibliotecario):
    cliente = APIClient()
    cliente.force_authenticate(bibliotecario)  # is_staff → personal (módulo 36)
    return cliente


def imagen(formato="PNG", nombre="tapa.png") -> SimpleUploadedFile:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buffer, formato)
    return SimpleUploadedFile(nombre, buffer.getvalue())


def png() -> SimpleUploadedFile:
    return imagen()


# ── 4. Formato de error único ──
def test_400_con_errores_aplanados(personal):
    r = personal.post("/api/v1/libros/", {"titulo": "", "isbn": "123", "autores_ids": [999]})
    assert r.status_code == 400
    cuerpo = r.json()
    assert set(cuerpo) == CLAVES and cuerpo["type"] == "validacion"
    assert set(cuerpo["errors"]) == {"titulo", "isbn", "autores_ids"}
    assert cuerpo["request_id"] == r["X-Request-ID"]  # se puede buscar en los logs


def test_aplanar_listas_anidadas():
    # lo que devuelve DRF 3.18 con many=True: un dict indexado por posición
    errores = {"lineas": {1: {"precio_unitario": ["Introduzca un número válido."]}}, "total": ["x"]}
    assert _aplanar(errores) == {
        "lineas.1.precio_unitario": ["Introduzca un número válido."],
        "total": ["x"],
    }
    assert _aplanar([{}, {"cantidad": ["Mal"]}], "lineas") == {"lineas.1.cantidad": ["Mal"]}


def test_401_403_404_405():
    anonimo = APIClient()
    r = anonimo.get("/api/v1/prestamos/")
    assert (r.status_code, r.json()["type"]) == (401, "no_autenticado")
    assert r["WWW-Authenticate"].startswith("Bearer")  # la cabecera se conserva

    socio = APIClient()
    socio.force_authenticate(UsuarioFactory())
    r = socio.get("/api/v1/prestamos/vencidos/")
    assert (r.status_code, r.json()["type"]) == (403, "sin_permiso")
    r = socio.get("/api/v1/prestamos/999999/")
    assert (r.status_code, r.json()["type"]) == (404, "no_encontrado")
    r = socio.delete("/api/v1/prestamos/1/")
    assert (r.status_code, r.json()["type"]) == (405, "metodo_no_permitido")


def test_404_fuera_de_drf_tambien_en_json():
    r = APIClient().get("/api/v1/no-existe/")
    assert r.status_code == 404 and r.json()["type"] == "no_encontrado"
    assert r["Content-Type"] == "application/json"


def test_409_de_dominio_sin_try_except_en_la_vista(api, socio):
    prestamo = PrestamoFactory(socio=socio)
    api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    r = api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    assert r.status_code == 409
    cuerpo = r.json()
    assert cuerpo["type"] == "prestamo_ya_devuelto"
    assert cuerpo["title"] == "El préstamo ya estaba devuelto."
    assert cuerpo["detail"] == {"prestamo_id": prestamo.pk}  # el contexto de la excepción

    ocupado = EjemplarFactory(estado="prestado")
    r = api.post("/api/v1/prestamos/", {"ejemplar_id": ocupado.pk})
    assert (r.status_code, r.json()["type"]) == (409, "ejemplar_no_disponible")


def test_un_error_respondido_deshace_lo_escrito_con_atomic_requests(socio, monkeypatch):
    class EscribeYFalla(APIView):
        def post(self, request):
            Libro.objects.create(titulo="A medias", isbn="9788497593793")
            raise ErrorDeDominio("falla después de escribir")

    monkeypatch.setitem(connection.settings_dict, "ATOMIC_REQUESTS", True)
    request = APIRequestFactory().post("/")
    force_authenticate(request, user=socio)
    with transaction.atomic():  # lo que hace Django con cada vista si ATOMIC_REQUESTS = True
        assert EscribeYFalla.as_view()(request).status_code == 409
    assert not Libro.objects.filter(titulo="A medias").exists()  # set_rollback(): no se confirma


def test_422_al_superar_el_maximo_de_prestamos(api, socio):
    socio.socio.max_prestamos = 1
    socio.socio.save(update_fields=["max_prestamos"])
    assert api.post("/api/v1/prestamos/", {"ejemplar_id": EjemplarFactory().pk}).status_code == 201
    r = api.post("/api/v1/prestamos/", {"ejemplar_id": EjemplarFactory().pk})
    assert (r.status_code, r.json()["type"]) == (422, "limite_prestamos")


def test_409_al_borrar_algo_protegido(personal):
    prestamo = PrestamoFactory()
    r = personal.delete(f"/api/v1/libros/{prestamo.ejemplar.libro_id}/")
    assert (r.status_code, r.json()["type"]) == (409, "en_uso")


def test_429_con_retry_after():
    UsuarioFactory(email="ana@example.com")
    api = APIClient()
    for _ in range(6):
        r = api.post("/api/v1/auth/login/", {"email": "ana@example.com", "password": "mala"})
    assert (r.status_code, r.json()["type"]) == (429, "limite_peticiones")
    assert int(r["Retry-After"]) > 0


def test_500_sin_detalles_internos(api, mocker, caplog):
    mocker.patch(
        "prestamos.api.views.prestamos_visibles", side_effect=RuntimeError("clave=secreta")
    )
    r = api.get("/api/v1/prestamos/")
    assert r.status_code == 500
    assert r.json()["type"] == "error_interno" and "secreta" not in r.text
    assert "Error no controlado en PrestamoViewSet" in caplog.text  # → logs y Sentry


# ── 1. Portada ──
def test_subir_y_descargar_portada(personal, api):
    libro = LibroFactory()
    url = f"/api/v1/libros/{libro.pk}/portada/"
    assert api.get(url).status_code == 404  # aún no tiene

    r = personal.put(url, {"portada": png()}, format="multipart")
    assert r.status_code == 200, r.json()
    assert r.json()["portada"].startswith("http://testserver/")
    libro.refresh_from_db()
    assert default_storage.exists(libro.portada.name)

    r = api.get(url)  # cualquier autenticado la descarga
    assert r.status_code == 200 and b"".join(r.streaming_content).startswith(b"\x89PNG")
    assert api.put(url, {"portada": png()}, format="multipart").status_code == 403  # socio


@pytest.mark.parametrize(
    ("archivo", "fragmento"),
    [
        (SimpleUploadedFile("tapa.png", b"%PDF-1.4 falso", content_type="image/png"), "imagen"),
        (imagen("GIF", "tapa.gif"), "extensión"),  # imagen de verdad, formato no admitido
    ],
)
def test_portada_rechaza_lo_que_no_es_imagen(personal, archivo, fragmento):
    libro = LibroFactory()
    r = personal.put(
        f"/api/v1/libros/{libro.pk}/portada/", {"portada": archivo}, format="multipart"
    )
    assert r.status_code == 400
    assert fragmento in " ".join(r.json()["errors"]["portada"]).lower()


def test_portada_valida_el_tipo_real_aunque_pillow_la_acepte(personal):
    """Un SVG con extensión .png: Pillow no lo abre, pero aquí lo para libmagic antes."""
    from core.validators import TipoRealValidator

    svg = SimpleUploadedFile("x.png", b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    with pytest.raises(Exception, match="no admitido"):
        TipoRealValidator(["image/png"])(svg)


# ── 2. Exportar en streaming, respetando filtros ──
def test_exportar_respeta_filtros_y_permisos(personal, api, socio):
    PrestamoFactory.create_batch(3, socio=socio)
    devuelto = PrestamoFactory(socio=socio)
    Prestamo.objects.filter(pk=devuelto.pk).update(estado="devuelto")
    PrestamoFactory()  # de otro

    r = api.get("/api/v1/prestamos/exportar/", {"estado": "activo"})
    assert r["Content-Disposition"] == 'attachment; filename="prestamos.csv"'
    lineas = b"".join(r.streaming_content).decode().splitlines()
    assert lineas[0] == "id;libro;socio;inicio;estado"
    assert len(lineas) == 1 + 3  # solo los suyos y activos
    todas = b"".join(personal.get("/api/v1/prestamos/exportar/").streaming_content)
    assert len(todas.decode().splitlines()) == 1 + 5  # el personal, todos


def test_exportar_con_memoria_constante(personal):
    socio = UsuarioFactory()
    libro = LibroFactory()
    from catalogo.models import Ejemplar

    ejemplares = Ejemplar.objects.bulk_create(
        Ejemplar(libro=libro, codigo=f"M{i}") for i in range(6000)
    )
    limite = timezone.now() + timedelta(days=5)
    Prestamo.objects.bulk_create(
        Prestamo(ejemplar=e, socio=socio, fecha_limite=limite) for e in ejemplares
    )
    r = personal.get("/api/v1/prestamos/exportar/")
    tracemalloc.start()
    n = sum(1 for _ in r.streaming_content)
    _, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"\n{n - 1} filas · pico {pico / 1e6:.1f} MB")
    assert n == 6001 and pico < 10e6


# ── 5. Esquema OpenAPI sin avisos ──
def test_esquema_sin_avisos(tmp_path):
    call_command("spectacular", "--file", tmp_path / "schema.yml", "--validate", "--fail-on-warn")
    esquema = (tmp_path / "schema.yml").read_text()
    assert "/api/v1/auth/login/" in esquema and "Problema" in esquema


def test_docs_publicadas(client):
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo validarías que un archivo subido es realmente una imagen?
2. ¿Cómo servirías archivos privados de S3 sin hacerlos públicos?
3. ¿Cómo exportarías un millón de filas a CSV sin agotar la memoria?
4. ¿Por qué centralizar los errores en un *exception handler* y usar *domain exceptions*?
5. ¿Qué ganas generando los *types* de Angular desde el *schema* OpenAPI?
6. Tienes que renombrar un *field* que usan clientes que no controlas. ¿Cómo lo haces sin romperlos y cómo sabes cuándo puedes retirar la versión vieja?
