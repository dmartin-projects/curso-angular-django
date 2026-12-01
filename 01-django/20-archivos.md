# 20 · Archivos y storages

> **Objetivo:** subir archivos de forma segura, guardarlos en local o en un *storage* compatible con S3 (RustFS en desarrollo), servir descargas protegidas y eficientes, generar archivos al vuelo (*streaming*) y gestionar los *static files* en producción.
>
> **Documentación oficial:** [Gestión de archivos](https://docs.djangoproject.com/en/6.1/topics/files/) · [Subida de archivos](https://docs.djangoproject.com/en/6.1/topics/http/file-uploads/) · [`STORAGES`](https://docs.djangoproject.com/en/6.1/ref/settings/#storages) · [Archivos estáticos](https://docs.djangoproject.com/en/6.1/howto/static-files/) · [django-storages (S3)](https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html) · [WhiteNoise](https://whitenoise.readthedocs.io/) · [S3: CORS](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cors.html) · [S3: ciclo de vida](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lifecycle-mgmt.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de archivos en Django: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Los bibliotecarios quieren subir la **ficha en PDF** de cada libro, y solo el personal puede descargarla. Si lo haces a mano, aparecen problemas uno detrás de otro:

1. **¿Dónde lo guardas?** Si es en el disco del servidor, en producción **se pierde**: los *containers* son efímeros y, con dos réplicas, el archivo está en una y la *request* llega a la otra.
2. **¿Con qué nombre?** El del usuario (`Mi ficha (FINAL).pdf`) choca con otros, lleva caracteres raros y puede filtrar información.
3. **¿Te fías de lo que suben?** Un `.pdf` puede ser un HTML con *scripts* renombrado.
4. **¿Cómo lo descargan solo los que pueden?** Una URL pública fija la puede compartir cualquiera para siempre.

Django separa el problema en dos piezas: el ***field*** (`FileField`/`ImageField`) guarda en la base de datos **solo la ruta**; el ***storage*** guarda **los bytes** donde le digas (disco, un *bucket* S3 o memoria en los *tests*) (§2, §4). Encima pones *validators* (§3) y eliges cómo servir la descarga (§5).

Y no confundas los dos tipos de archivos: los ***static files*** (CSS, JS e imágenes **de tu código**, los del admin) y los ***media files*** (lo que **suben los usuarios**). Los primeros son tuyos y cambian en cada *deployment*; los segundos no son de fiar y cambian a cualquier hora (§1, §7).

### La idea en una imagen: ruta en la BD, bytes en el *storage*

![Al subir un archivo: FormData, request.FILES y validators, save() con upload_to; la base de datos guarda la ruta y el Storage (disco, S3 o memoria) los bytes](img/20-storage.svg)

- En la tabla solo hay un texto: `'fichas/9e6d5536.pdf'`. **El archivo no está en la base de datos.**
- **`upload_to`** decide ese nombre: usa un `uuid`, nunca el que manda el cliente.
- **`STORAGES["default"]`** decide dónde van los bytes. `libro.ficha.save()`, `.open()`, `.url` y `.delete()` son iguales con cualquier *backend*: en desarrollo, disco o RustFS; en producción, S3 o R2; en los *tests*, memoria.
- **Borrar el objeto no borra el archivo**: el *storage* no se entera de tu `delete()` (§2).

Piensa en el **guardarropa de un teatro**: tú te quedas una ficha con un número (la ruta en la BD) y el abrigo está en el guardarropa (el *storage*). Si pierdes la ficha, el abrigo sigue allí ocupando sitio.

Para las descargas privadas, la pregunta es **quién mueve los bytes**. La primera opción es una **URL firmada** (*signed URL*): la URL del archivo en el *bucket* con una fecha de caducidad y una firma en la *query string* (`?X-Amz-Expires=300&X-Amz-Signature=…`). La firma la calcula Django con la clave secreta del *bucket*, sin llamar a S3, y el *bucket* la comprueba al recibir la descarga. Es la misma idea que el enlace firmado del módulo 13: quien tenga el enlace puede usarlo, pero solo durante unos minutos y sin poder cambiar el archivo al que apunta.

![Tres formas de servir una descarga protegida: URL firmada de S3, FileResponse y X-Accel-Redirect con nginx](img/20-descargas.svg)

| | URL firmada (S3) | `FileResponse` | `X-Accel-Redirect` |
|---|---|---|---|
| Quién envía los bytes | El *bucket* | Django | nginx |
| Ocupa un *worker* de Django | Milisegundos | **Toda la descarga** | Milisegundos |
| Necesita | Un *storage* S3 | Nada | nginx delante y los archivos en su disco |
| Úsala para… | Producción con S3/R2 | Archivos pequeños, desarrollo, *tests* | Archivos locales grandes |

### Pruébalo: dónde acaba cada cosa

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/20-archivos/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `archivos.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/20-archivos && cd ~/cursos/labs/20-archivos
# crea archivos.py con el código de abajo
uv run --with "django==6.1.*" python archivos.py
```

```python
# archivos.py — FileField, Storage y validación, en un archivo
import uuid
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(
    INSTALLED_APPS=["__main__.Biblio"], MEDIA_URL="/media/",
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    STORAGES={"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}},
)
django.setup()

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import connection, models

def validar_pdf_real(archivo):
    cabecera = archivo.read(5); archivo.seek(0)
    if cabecera != b"%PDF-":
        raise ValidationError("No es un PDF.", code="no_pdf")

def ruta_ficha(instance, filename):  # nunca el nombre original
    return f"fichas/{uuid.uuid4().hex[:8]}.pdf"

class Libro(models.Model):
    titulo = models.CharField(max_length=100)
    ficha = models.FileField(upload_to=ruta_ficha, validators=[validar_pdf_real])

with connection.schema_editor() as editor:
    editor.create_model(Libro)

libro = Libro.objects.create(titulo="Dune")
libro.ficha.save("Mi ficha (FINAL).pdf", ContentFile(b"%PDF-1.4 hola"))  # sube y guarda
print("en la BD:  ", Libro.objects.values("ficha").get())
print("storage:   ", libro.ficha.storage.__class__.__name__,
      "· existe:", default_storage.exists(libro.ficha.name))
print("url:       ", libro.ficha.url)

falso = Libro(titulo="Falso", ficha=ContentFile(b"<html>", name="ficha.pdf"))
try:
    falso.full_clean()
except ValidationError as e:
    print("validación:", e.message_dict)

nombre = libro.ficha.name
libro.delete()
print("tras delete(), ¿sigue el archivo?", default_storage.exists(nombre))
```

```text
en la BD:   {'ficha': 'fichas/9e6d5536.pdf'}
storage:    InMemoryStorage · existe: True
url:        /media/fichas/9e6d5536.pdf
validación: {'ficha': ['No es un PDF.']}
tras delete(), ¿sigue el archivo? True
```

(El nombre cambia en cada ejecución: es un `uuid`.)

Lo que tienes que ver:

- **En la BD solo hay una ruta**, y no es `Mi ficha (FINAL).pdf`: la ha decidido `ruta_ficha`.
- **El *validator* mira el contenido**, no la extensión: `ficha.pdf` con `<html>` dentro no pasa. Ojo: los *validators* se ejecutan en `full_clean()` (y por tanto en un `ModelForm` o un *serializer*), **no** en `save()`.
- **`delete()` deja el archivo huérfano** en el *storage*. En la §2 verás cómo limpiarlo.
- Cambia `InMemoryStorage` por `FileSystemStorage` y añade `MEDIA_ROOT="media"` a `settings.configure()`: el resultado es el mismo, pero ahora el archivo aparece en `media/fichas/`. **Ninguna otra línea cambia.**

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `upload_to` con una función y `uuid` | Nombres únicos y seguros | Colisiones, nombres con datos personales o caracteres peligrosos |
| *Validators* (tamaño, tipo real) | No te fías del cliente | Te suben un HTML con *scripts* llamado `.pdf`, o 2 GB |
| `files=request.FILES` en el *form* | El *form* recibe el archivo | El *field* llega vacío: el archivo no se guarda (o, si es obligatorio, "Este campo es obligatorio") |
| `multipart/form-data` (Angular: `FormData`) | El navegador envía archivos | Llega el nombre del archivo, no su contenido |
| `STORAGES["default"]` con S3 | Los archivos sobreviven a los *containers* y se comparten entre réplicas | Archivos que desaparecen en cada *deployment* |
| URL firmada (`querystring_auth`) | Enlaces privados que caducan | Un enlace público para siempre |
| `post_delete` + `on_commit`, o limpieza periódica | Borrar el archivo con su objeto | Un *bucket* lleno de huérfanos que pagas cada mes |
| `collectstatic` + WhiteNoise | Servir los *static files* en producción | El admin sin CSS |

### Dónde lo verás en Gastos

- **`ruta_ticket`** (`tickets/models.py`, módulo 74): `tickets/<hogar>/<uuid>.<ext>`, "nunca se usa el nombre que manda el cliente". `importaciones/models.py` (módulo 75) e `informes/models.py` (módulo 78) siguen la misma idea.
- **La imagen de un ticket** (`tickets/api/views.py`, acción `archivo`, módulo 74): devuelve la **URL firmada** en un JSON, porque un `<img>` no puede enviar el JWT.
- **El PDF de un informe** (`informes/api/views.py`, acción `pdf`, módulo 78): un `FileResponse` con `as_attachment=True`.
- **`STORAGES`** (`config/settings/prod.py`, módulo 83): `S3Storage` contra S3 de AWS (sin claves: el rol de la máquina EC2, *Elastic Compute Cloud*); en desarrollo, RustFS.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Despliegas una nueva versión y las fotos de los tickets subidas ayer han desaparecido. ¿Qué ha pasado?</summary>

Se guardaban en el disco del *container* (`FileSystemStorage`), que se sustituye en cada *deployment*. Los *media files* van a un *storage* externo: S3, R2 o RustFS (§4).
</details>

<details>
<summary>2. ¿Por qué no basta con <code>FileExtensionValidator(["pdf"])</code>?</summary>

Porque la extensión la pone el cliente. Hay que mirar el contenido (los primeros bytes, `%PDF-`) y el tamaño. `ImageField` ya comprueba con Pillow que es una imagen de verdad (§3).
</details>

<details>
<summary>3. Tienes 2.000 usuarios descargando PDFs de 20 MB a la vez. ¿<code>FileResponse</code> o URL firmada?</summary>

URL firmada: Django autoriza y responde un 302 en milisegundos, y el *bucket* envía los bytes. Con `FileResponse`, cada descarga ocupa un *worker* de Django hasta que termina y te quedas sin *workers* (§5).
</details>

<details>
<summary>4. ¿Qué guarda exactamente la columna de un <code>FileField</code>?</summary>

Un texto con la ruta relativa al *storage* (`fichas/9e6d5536.pdf`). Ni los bytes ni la URL: la URL la calcula el *storage* cada vez que pides `.url`.
</details>

> **Ahora sí, el detalle.** *Static* frente a *media* (§1), los *fields* de archivo (§2), validar lo que se sube (§3), `STORAGES` y S3 con sus reglas de CORS y caducidad (§4), las tres formas de servir una descarga protegida (§5), generar archivos al vuelo con *streaming* (§6) y los *static files* en producción (§7).

---

## 1. *Static files* y *media files*: no son lo mismo

| | *Static* (`STATIC_*`) | *Media* (`MEDIA_*`) |
|---|---|---|
| Qué | CSS, JS e imágenes **del código** (admin, tu app) | Archivos **subidos por usuarios** |
| Cuándo cambian | En cada *deployment* | En cualquier momento |
| De quién te fías | De ti | De nadie: **hay que validarlos** |
| Producción | `collectstatic` + WhiteNoise o CDN (*Content Delivery Network*) | *Object storage* (S3, R2, RustFS) |

---

## 2. *Fields* de archivo

```python
import uuid
from pathlib import Path

from django.core.validators import FileExtensionValidator
from django.db import models


def ruta_portada(instance, filename: str) -> str:
    # Nunca uses el nombre original: puede colisionar o contener caracteres peligrosos
    extension = Path(filename).suffix.lower()
    return f"portadas/{instance.isbn}/{uuid.uuid4().hex}{extension}"


def ruta_ficha(instance, filename: str) -> str:
    return f"fichas/{instance.isbn}/{uuid.uuid4().hex}.pdf"


class Libro(ModeloConFechas):
    ...
    portada = models.ImageField(
        upload_to=ruta_portada,
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
    )
    ficha_pdf = models.FileField(upload_to=ruta_ficha, blank=True,
                                 validators=[FileExtensionValidator(["pdf"])])
```

- `ImageField` necesita **Pillow** (`uv add pillow`) y comprueba que el archivo es una imagen de verdad.
- En la BD solo se guarda la **ruta** (un `varchar`). El archivo vive en el *storage*.
- `upload_to` acepta una función `(instance, filename)` o un *string* con formato de fecha (`"fichas/%Y/%m/"`). Con un *string*, el archivo conserva el nombre que manda el cliente: úsalo solo si el nombre lo pones tú (`libro.ficha_pdf.save("x.pdf", …)`).

```python
libro.portada.name        # 'portadas/9788497593793/3f2a….jpg'
libro.portada.url         # '/media/portadas/…'  o una URL de S3 firmada
libro.portada.size
libro.portada.open("rb")
libro.portada.delete(save=True)    # borra el archivo y guarda el modelo
```

> ⚠️ **Borrar un objeto NO borra su archivo.** Ni `libro.delete()` ni cambiar la portada por otra eliminan el archivo antiguo. Hazlo con un *signal* `post_delete` + `on_commit` (módulo 15) o con un *command*/*task* de limpieza periódica.

---

## 3. Validar lo que se sube

Una extensión `.jpg` no garantiza que sea una imagen. Valida **tamaño, tipo real y contenido**:

```python
# core/validators.py
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible


@deconstructible
class TamanoMaximoValidator:
    def __init__(self, megas: int):
        self.megas = megas

    def __call__(self, archivo):
        if archivo.size > self.megas * 1024 * 1024:
            raise ValidationError(f"El archivo supera {self.megas} MB.", code="demasiado_grande")

    def __eq__(self, other):
        return isinstance(other, TamanoMaximoValidator) and self.megas == other.megas


def validar_pdf_real(archivo):
    cabecera = archivo.read(5)
    archivo.seek(0)                                  # ⚠️ vuelve al principio: si no, se guardaría sin sus primeros bytes
    if cabecera != b"%PDF-":
        raise ValidationError("El archivo no es un PDF válido.", code="no_pdf")
```

- Un *validator* con parámetros es una clase, y `makemigrations` tiene que escribir `TamanoMaximoValidator(2)` dentro de la *migration*. `@deconstructible` le enseña cómo; sin él, `makemigrations` falla con `Cannot serialize`.
- `__eq__` evita que `makemigrations` crea que el *validator* ha cambiado y genere una *migration* nueva cada vez (lo mismo que en el módulo 05 §3).
- Una función (`validar_pdf_real`) no necesita nada de eso: la *migration* la referencia por su nombre.

Otros límites de la *request*:

```python
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024   # tamaño máximo del cuerpo (sin archivos)
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440         # por encima, el archivo va a disco temporal
DATA_UPLOAD_MAX_NUMBER_FILES = 20
```

Ninguno de los tres rechaza un archivo por grande: el primero no cuenta los archivos y el segundo solo decide si van a memoria o a disco. Lo rechazan tu *validator* (`TamanoMaximoValidator`, cuando el archivo ya se ha subido) y, antes, nginx con `client_max_body_size` (módulo 65), el único que corta la subida a medias: así ni siquiera llega a Django.

### Subir desde una *view*

```python
class PortadaForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["portada"]

@require_POST
def subir_portada(request, pk):
    libro = get_object_or_404(Libro, pk=pk)
    form = PortadaForm(data=request.POST, files=request.FILES, instance=libro)   # ⚠️ files=
    if not form.is_valid():
        return JsonResponse({"errores": form.errors.get_json_data()}, status=400)
    form.save()
    return JsonResponse({"portada": libro.portada.url})
```

El cliente debe enviar `multipart/form-data` (Angular lo hace con `FormData`, módulo 51).

---

## 4. `STORAGES`: dónde se guardan

```python
STORAGES = {
    "default": {                          # media (FileField/ImageField)
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {                      # estáticos
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
```

En desarrollo, sirve los *media* con Django (nunca en producción):

```python
# config/urls.py
from django.conf import settings
from django.conf.urls.static import static

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
```

### S3 con django-storages

En producción los *containers* son efímeros y puede haber varias réplicas: los archivos subidos **no pueden vivir en el disco del *container***. Se guardan en un *object storage* con la API de S3: AWS S3 (el de producción, módulo 68), Cloudflare R2 o, en tu máquina, **RustFS**, que levantas en Docker con el servicio `s3` del módulo 00. Para Django los tres son iguales: solo cambian la URL y las credenciales (en una EC2, ni eso: las da el rol de la máquina).

```bash
uv add "django-storages[s3]"
docker compose up -d s3
# consola: http://localhost:9001/rustfs/console/ (rustfs / rustfs12345)
# el bucket "biblioteca" lo crea el comando configurar_bucket de más abajo
```

```python
# base.py
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("S3_BUCKET", default="biblioteca"),
            "endpoint_url": env("S3_ENDPOINT_URL", default="http://localhost:9000"),
            "access_key": env("S3_ACCESS_KEY", default="rustfs"),
            "secret_key": env("S3_SECRET_KEY", default="rustfs12345"),
            "region_name": "us-east-1",
            "signature_version": "s3v4",       # firma v4 (X-Amz-Signature); la v2 está obsoleta
            "default_acl": None,               # privado
            "querystring_auth": True,          # .url genera URLs firmadas temporales
            "querystring_expire": 300,         # válidas 5 minutos
            "file_overwrite": False,   # si ya existe un archivo con ese nombre, añade un sufijo en vez de pisarlo
        },
    },
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},  # estáticos: §7
}
```

En los *tests* no quieres depender de un S3 de verdad: en `config/settings/test.py` los archivos van a memoria (y los *static files* sin *manifest*, para no exigir `collectstatic`):

```python
# config/settings/test.py
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
WHITENOISE_AUTOREFRESH = True  # WhiteNoise busca los estáticos en las apps
```

Ahora `libro.portada.save(...)` sube al *bucket* y `libro.portada.url` devuelve una URL firmada que caduca. El código no cambia: **esa es la ventaja de la abstracción `Storage`**.

> 🔎 **No quites `signature_version: "s3v4"`.** Comprobado con botocore 1.43 (octubre de 2026): sin esa opción, las URLs firmadas salen con la **firma v2** (`?AWSAccessKeyId=…&Signature=…`) en `us-east-1`, en `eu-west-1` y en cualquier región de AWS. Solo con `region_name="auto"` (Cloudflare R2) sale la v4. AWS no acepta la v2 en los *buckets* creados desde 2020, así que el fallo aparecería el día que cambies de proveedor. Con la opción, todas llevan `X-Amz-Signature`.

### Reglas del *bucket*: CORS y caducidad

Que la URL firmada (*signed URL*) caduque (`querystring_expire`) protege el **enlace**; los **archivos** siguen ahí para siempre si nadie los borra. Y si el navegador lee el archivo desde JavaScript, el *bucket* tiene que permitirlo. Las dos cosas se configuran **en el *bucket***, no en Django:

| Necesitas CORS en el *bucket* si… | No lo necesitas si… |
|---|---|
| Angular hace `fetch`/`HttpClient` a la URL firmada (descargar como `Blob`, leer un CSV) | La muestras en `<img src>`, `<a href>` o un `<iframe>`: son navegaciones o recursos "simples" |
| El navegador **sube directamente** al *bucket* con una URL firmada de `PUT` (sin pasar por Django) | Los archivos suben a Django y Django los guarda |

Un *management command* que lo deja configurado (*idempotent*: ejecutarlo dos veces deja lo mismo), con `boto3`, que ya viene con `django-storages[s3]`. En desarrollo además crea el *bucket* si no existe:

```python
# core/management/commands/configurar_bucket.py
import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.core.management import BaseCommand


class Command(BaseCommand):
    help = "Crea el bucket de media si no existe y le aplica las reglas de CORS y de caducidad (idempotente)."

    def handle(self, *args, **opciones):
        o = settings.STORAGES["default"]["OPTIONS"]
        s3 = boto3.client(
            "s3",
            endpoint_url=o["endpoint_url"],
            aws_access_key_id=o["access_key"],
            aws_secret_access_key=o["secret_key"],
            region_name=o.get("region_name", "us-east-1"),
        )
        bucket = o["bucket_name"]

        try:
            # funciona aunque la clave solo tenga permiso sobre este bucket (R2)
            s3.head_bucket(Bucket=bucket)
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("404", "NoSuchBucket"):
                raise  # 403: la clave no vale o no tiene permiso; no lo tapes creando nada
            s3.create_bucket(Bucket=bucket)
            self.stdout.write(f"Bucket {bucket} creado")

        s3.put_bucket_cors(
            Bucket=bucket,
            CORSConfiguration={
                "CORSRules": [
                    {
                        "AllowedOrigins": settings.CORS_MEDIA_ORIGENES,  # ["https://gastos.example.com"], nunca "*"
                        # PUT solo si el navegador sube directo
                        "AllowedMethods": ["GET", "HEAD", "PUT"],
                        "AllowedHeaders": ["Content-Type"],
                        "ExposeHeaders": ["ETag", "Content-Disposition"],
                        "MaxAgeSeconds": 3600,  # el navegador cachea la respuesta OPTIONS una hora
                    }
                ]
            },
        )

        s3.put_bucket_lifecycle_configuration(
            Bucket=bucket,
            LifecycleConfiguration={
                "Rules": [
                    {
                        "ID": "borrar-temporales",
                        # subidas a medias, exportaciones de un solo uso
                        "Filter": {"Prefix": "tmp/"},
                        "Status": "Enabled",
                        "Expiration": {"Days": 1},
                    },
                    {
                        "ID": "informes-a-los-2-anios",
                        "Filter": {"Prefix": "informes/"},
                        "Status": "Enabled",
                        "Expiration": {"Days": 730},
                    },
                    {
                        "ID": "multipart-abandonados",
                        "Filter": {"Prefix": ""},
                        "Status": "Enabled",
                        "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
                    },
                ]
            },
        )
        reglas = s3.get_bucket_lifecycle_configuration(Bucket=bucket)["Rules"]
        cors = s3.get_bucket_cors(Bucket=bucket)["CORSRules"]
        self.stdout.write(
            self.style.SUCCESS(
                f"{bucket}: {len(cors)} regla CORS, {len(reglas)} reglas de caducidad"
            )
        )
```

```python
# settings
CORS_MEDIA_ORIGENES = env.list("CORS_MEDIA_ORIGENES", default=["http://localhost:4200"])
```

```bash
uv run python manage.py configurar_bucket
# biblioteca: 1 regla CORS, 3 reglas de caducidad
```

- **CORS**: el navegador no deja que el JavaScript de `localhost:4200` lea la respuesta de otro *origin* (el *bucket*) salvo que este lo autorice con el *header* `Access-Control-Allow-Origin`; antes de un `PUT` pregunta con una *request* `OPTIONS` (*preflight*). Detalle en el módulo 29. Solo tus *origins* (nunca `"*"` en un *bucket* privado), solo los métodos que usas, y `ExposeHeaders` si Angular tiene que leer `ETag` o `Content-Disposition` (por defecto el navegador oculta casi todos los *headers* a JavaScript).
- **Caducidad (*lifecycle*)**: el proveedor borra los objetos solo, una vez al día. Por **prefijo**: guarda lo temporal bajo `tmp/` (`upload_to="tmp/exportaciones/"`) y caducará al día siguiente. La regla de *multipart* abandonados borra los trozos de subidas grandes que nunca terminaron: no se ven en el listado, pero **se cobran**.
- ⚠️ Un archivo borrado por caducidad deja el `FileField` apuntando a nada: usa la caducidad para cosas que **la BD no referencia** (temporales) o borra también la fila (una *periodic task*, módulo 26).
- **Proveedores**: AWS S3, Cloudflare R2 y RustFS 1.0 aceptan las dos llamadas tal cual, incluida la regla `AbortIncompleteMultipartUpload` (el *multipart upload* de S3 sube un archivo grande en trozos; no tiene que ver con `multipart/form-data`).
- 🔎 Comprobado contra un S3 simulado (moto) y contra RustFS 1.0 en Docker: crea el *bucket*, las dos llamadas se aceptan, el *command* es repetible y `get_bucket_*` devuelve las reglas aplicadas. Con RustFS, además, la *preflight request* `OPTIONS` del navegador desde `http://localhost:4200` recibe `Access-Control-Allow-Origin` y desde otro *origin* recibe 403.

---

## 5. Descargas protegidas

Si los archivos son privados (las facturas de un socio, los tickets del proyecto final), **comprueba *permissions* antes de entregar el archivo**.

### Opción A: *signed URL* de S3 (la más escalable)

```python
@staff_member_required          # django.contrib.admin.views.decorators
def descargar_ficha(request, pk):
    libro = get_object_or_404(Libro, pk=pk)
    return redirect(libro.ficha_pdf.url)      # URL firmada de 5 minutos; descarga directa desde el bucket
```

Django no transfiere ni un byte: solo autoriza y hace un *redirect*. Aquí la regla es "solo *staff*"; con archivos de cada usuario (las facturas de un socio) filtrarías el *QuerySet* por dueño, como `PrestamosVisiblesMixin` en el módulo 14.

### Opción B: `FileResponse` (archivos locales o pequeños)

```python
from django.http import FileResponse

@staff_member_required
def descargar_ficha(request, pk):
    libro = get_object_or_404(Libro, pk=pk)
    return FileResponse(libro.ficha_pdf.open("rb"), as_attachment=True,
                        filename=f"{libro.isbn}.pdf")
```

`FileResponse` envía el archivo por bloques (*chunks*; no lo carga entero en memoria), pero **ocupa un *worker* de Django** durante toda la descarga.

### Opción C: `X-Accel-Redirect` con nginx

Django comprueba *permissions* y responde con un *header*; **nginx** envía el archivo:

```python
response = HttpResponse()
response["X-Accel-Redirect"] = f"/protegido/{libro.ficha_pdf.name}"
response["Content-Disposition"] = f'attachment; filename="{libro.isbn}.pdf"'
return response
```

```nginx
location /protegido/ {
    internal;                          # no accesible desde fuera
    alias /app/media/;
}
```

---

## 6. Generar archivos al vuelo: `StreamingHttpResponse`

Exportar 500.000 préstamos a CSV sin cargarlos en memoria ni bloquear con un archivo temporal:

```python
import csv
from django.http import StreamingHttpResponse


class Eco:
    """Objeto 'archivo' cuyo write devuelve lo escrito (para csv.writer)."""
    def write(self, valor):
        return valor


def exportar_prestamos(request):
    writer = csv.writer(Eco())
    filas = (
        Prestamo.objects.select_related("ejemplar__libro", "socio")
        .order_by("pk").iterator(chunk_size=2000)
    )

    def generar():
        yield writer.writerow(["id", "libro", "socio", "inicio", "estado"])
        for p in filas:
            yield writer.writerow([p.pk, p.ejemplar.libro.titulo, p.socio.email,
                                   p.fecha_inicio.isoformat(), p.estado])

    return StreamingHttpResponse(generar(), content_type="text/csv",
                                 headers={"Content-Disposition": 'attachment; filename="prestamos.csv"'})
```

`csv.writer` escribe en un "archivo" y `writerow()` devuelve lo que devuelva su `write()`. Con `Eco`, `write()` devuelve la propia línea, así que `writerow()` nos la da ya formateada (comillas, comas) y podemos hacer `yield` de ella sin acumular nada.

> Para exportaciones muy grandes o lentas, lo profesional es una ***Celery task*** que genera el archivo, lo sube a S3 y avisa al usuario con el enlace (módulos 25-26).

---

## 7. *Static files* en producción

```bash
uv run python manage.py collectstatic --noinput     # copia todos los estáticos a STATIC_ROOT
```

**WhiteNoise** sirve los *static files* desde Django de forma eficiente (comprimidos, con nombres con *hash* y *cache* de un año), sin configurar nginx para ello:

```bash
uv add whitenoise
```

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",       # justo después de Security
    ...
]
STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}
```

`ManifestStaticFilesStorage` renombra cada archivo con un *hash* de su contenido (`admin.3f2a9c.css`): cuando cambia, cambia el nombre, así que los navegadores pueden cachearlo para siempre (*cache busting*).

> Los *static files* de tu app Angular **no** pasan por `collectstatic`: los sirve nginx directamente (módulo 65). WhiteNoise se encarga de los del admin y DRF.

---

## ❌ Errores típicos

- Usar el nombre de archivo original del usuario.
- Validar solo la extensión.
- Olvidar `files=request.FILES` en el *form*.
- Servir *media* con `static()` en producción.
- Archivos privados con URL pública permanente.
- No borrar los archivos al borrar o reemplazar el objeto.
- Guardar archivos subidos en el disco de un *container*.

---

## 🏋️ Ejercicio

1. Añade `portada` (imagen, máximo 2 MB) y `ficha_pdf` (PDF real, máximo 5 MB) a `Libro`.
2. Configura el S3 local (RustFS) con django-storages y comprueba que las portadas se suben al *bucket* y que `.url` devuelve una *signed URL* que caduca.
3. Crea un *endpoint* de subida de portada y otro de descarga de la ficha que compruebe que el usuario es *staff* y haga *redirect* a la *signed URL*.
4. Crea `exportar_prestamos` en *streaming* y compara el consumo de memoria con generar la lista entera.
5. Añade el *signal* que borra la portada antigua al reemplazarla y al borrar el libro.

<details>
<summary>Solución</summary>

**1. *Fields*.** Los dos *fields* del §2 con los *validators* del §3, en `catalogo/models.py`:

```python
# catalogo/models.py (fragmento)
import uuid
from pathlib import Path

from django.core.validators import FileExtensionValidator

from core.validators import TamanoMaximoValidator, validar_pdf_real


def ruta_portada(instance, filename: str) -> str:
    extension = Path(filename).suffix.lower()
    return f"portadas/{instance.isbn}/{uuid.uuid4().hex}{extension}"


def ruta_ficha(instance, filename: str) -> str:
    # el nombre lo pone el servidor; la extensión ya la ha validado el field
    return f"fichas/{instance.isbn}/{uuid.uuid4().hex}.pdf"


class Libro(ModeloConFechas):
    # ...
    portada = models.ImageField(
        upload_to=ruta_portada,
        blank=True,
        validators=[
            FileExtensionValidator(["jpg", "jpeg", "png", "webp"]),
            TamanoMaximoValidator(2),
        ],
    )
    ficha_pdf = models.FileField(
        upload_to=ruta_ficha,
        blank=True,
        validators=[FileExtensionValidator(["pdf"]), TamanoMaximoValidator(5), validar_pdf_real],
    )
```

```bash
uv add pillow "django-storages[s3]" whitenoise   # ImageField necesita Pillow
uv run python manage.py makemigrations catalogo --name libro_portada_ficha
uv run python manage.py migrate
```

**2. S3 local.** `STORAGES` del §4 en `base.py` (con `signature_version: "s3v4"`) y el *bucket* creado:

```bash
docker compose up -d s3             # consola en http://localhost:9001/rustfs/console/ (rustfs / rustfs12345)
uv run python manage.py configurar_bucket   # crea el bucket "biblioteca" y le pone CORS y caducidad
uv run python manage.py shell
```

```python
>>> from django.core.files.base import ContentFile
>>> from catalogo.models import Libro
>>> libro = Libro.objects.first()
>>> libro.ficha_pdf.save("ficha.pdf", ContentFile(b"%PDF-1.4 prueba"))
>>> libro.ficha_pdf.url
'http://localhost:9000/biblioteca/fichas/9788497593793/5c0e…9a1b.pdf?X-Amz-Algorithm=...&X-Amz-Expires=300&X-Amz-Signature=...'
```

Abre la URL: descarga el archivo. Espera 5 minutos y ábrela otra vez: responde `AccessDenied` con el mensaje `Request has expired`. En la consola de RustFS verás el objeto bajo `fichas/<isbn>/`, con un nombre que no es `ficha.pdf`: lo puso `ruta_ficha`.

**3, 4. *Views*.** Subidas, descarga y exportación en un módulo propio:

```python
# catalogo/archivos.py — vistas de subida y descarga (módulo 20)
import csv

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_POST
from storages.backends.s3 import S3Storage

from prestamos.models import Prestamo

from .models import Libro


class PortadaForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["portada"]


class FichaForm(forms.ModelForm):
    class Meta:
        model = Libro
        fields = ["ficha_pdf"]


def _subir(request, pk, form_class, campo):
    libro = get_object_or_404(Libro, pk=pk)
    form = form_class(data=request.POST, files=request.FILES, instance=libro)  # ⚠️ files=
    if not form.is_valid():
        return JsonResponse({"errores": form.errors.get_json_data()}, status=400)
    form.save()
    return JsonResponse({campo: getattr(libro, campo).url})


@staff_member_required  # con sesión pero sin is_staff → redirige al login del admin (sin sesión, el 401 del módulo 14)
@require_POST
def subir_portada(request, pk):
    return _subir(request, pk, PortadaForm, "portada")


@staff_member_required
@require_POST
def subir_ficha(request, pk):
    return _subir(request, pk, FichaForm, "ficha_pdf")


@staff_member_required
@require_GET
def descargar_ficha(request, pk):
    libro = get_object_or_404(Libro, pk=pk)
    if not libro.ficha_pdf:
        raise Http404("Este libro no tiene ficha.")
    if isinstance(libro.ficha_pdf.storage, S3Storage):
        return redirect(libro.ficha_pdf.url)  # opción A: URL firmada, Django no transfiere bytes
    return FileResponse(  # opción B: almacenamiento local (desarrollo, tests)
        libro.ficha_pdf.open("rb"), as_attachment=True, filename=f"{libro.isbn}.pdf"
    )


class Eco:
    """Objeto 'archivo' cuyo write devuelve lo escrito (para csv.writer)."""

    def write(self, valor):
        return valor


CABECERA = ["id", "libro", "socio", "inicio", "estado"]


def filas_prestamos():
    """Generador: nunca hay más de chunk_size préstamos en memoria."""
    writer = csv.writer(Eco())
    yield writer.writerow(CABECERA)
    prestamos = (
        Prestamo.objects.select_related("ejemplar__libro", "socio")
        .order_by("pk")
        .iterator(chunk_size=2000)
    )
    for p in prestamos:
        yield writer.writerow(
            [p.pk, p.ejemplar.libro.titulo, p.socio.email, p.fecha_inicio.isoformat(), p.estado]
        )


@staff_member_required
@require_GET
def exportar_prestamos(request):
    return StreamingHttpResponse(
        filas_prestamos(),
        content_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="prestamos.csv"'},
    )
```

```python
# catalogo/urls.py (añade)
from . import archivos

    path("libros/<int:pk>/portada/", archivos.subir_portada, name="subir_portada"),
    path("libros/<int:pk>/ficha/", archivos.subir_ficha, name="subir_ficha"),
    path("libros/<int:pk>/ficha/descargar/", archivos.descargar_ficha, name="descargar_ficha"),
    path("prestamos/exportar/", archivos.exportar_prestamos, name="exportar_prestamos"),
```

Estas *views* las usa el personal desde el navegador, con la sesión del admin: por eso vale el *decorator* del admin, que redirige a su *login*. Para un *endpoint* que consuma Angular, 403 como en el módulo 14.

Para probarlo a mano, lo más cómodo es el `Client` de Django en el *shell*, que no comprueba CSRF. Con `curl` hacen falta las dos *cookies* y la cabecera CSRF (los valores, en DevTools → *Application* → *Cookies*, tras entrar en el admin); `-F "portada=@foto.png"` envía `multipart/form-data`:

```bash
curl -b "sessionid=…; csrftoken=…" -H "X-CSRFToken: …" -H "Referer: http://localhost:8000/" \
     -F "portada=@foto.png" localhost:8000/catalogo/libros/1/portada/
```

**5. *Signals*.** En `catalogo/signals.py`, para los dos *fields* de archivo:

```python
# ── módulo 20: no dejar archivos huérfanos en el almacenamiento ──
CAMPOS_ARCHIVO = ("portada", "ficha_pdf")


@receiver(pre_save, sender=Libro, dispatch_uid="libro_archivos_anteriores")
def guardar_archivos_anteriores(sender, instance, raw, **kwargs):
    instance._archivos_anteriores = {}
    if instance.pk and not raw:
        fila = sender.objects.filter(pk=instance.pk).values(*CAMPOS_ARCHIVO).first()
        instance._archivos_anteriores = fila or {}


@receiver(post_save, sender=Libro, dispatch_uid="libro_borrar_archivos_reemplazados")
def borrar_archivos_reemplazados(sender, instance, **kwargs):
    for campo, anterior in getattr(instance, "_archivos_anteriores", {}).items():
        archivo = getattr(instance, campo)
        if anterior and anterior != archivo.name:
            storage = archivo.storage
            # on_commit: si la transacción se deshace, el archivo antiguo sigue haciendo falta
            transaction.on_commit(lambda s=storage, n=anterior: s.delete(n))


@receiver(post_delete, sender=Libro, dispatch_uid="libro_borrar_archivos")
def borrar_archivos(sender, instance, **kwargs):
    for campo in CAMPOS_ARCHIVO:
        archivo = getattr(instance, campo)
        if archivo:
            transaction.on_commit(lambda s=archivo.storage, n=archivo.name: s.delete(n))
```

Fíjate en `lambda s=storage, n=anterior: ...`: los argumentos por defecto "congelan" los valores de esa vuelta del bucle; sin ellos, todas las *lambdas* usarían el último.

***Tests*.** Las subidas usan `InMemoryStorage` (*settings* de *test*); la parte de S3 usa **moto**, que simula S3 dentro del proceso (`uv add --dev "moto[s3]"`). El *test* de memoria compara el pico de `tracemalloc`:

```python
"""Ejercicio del módulo 20: archivos, descargas protegidas y exportación en streaming."""

import io
import tracemalloc

import boto3
import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from moto import mock_aws
from PIL import Image

from catalogo.archivos import filas_prestamos
from catalogo.models import Ejemplar, Libro
from core.validators import TamanoMaximoValidator, validar_pdf_real
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4\n%prueba\n"


def png(nombre="portada.png") -> SimpleUploadedFile:
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, "PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


@pytest.fixture
def libro():
    return Libro.objects.create(titulo="Dune", isbn="9788497593793")


@pytest.fixture
def staff(client):
    u = Usuario.objects.create_user("staff@example.com", password="x", is_staff=True)
    client.force_login(u)
    return u


# ── 1. Validadores ──
def test_validadores():
    with pytest.raises(ValidationError, match="supera 2 MB"):
        TamanoMaximoValidator(2)(ContentFile(b"x" * (2 * 1024 * 1024 + 1)))
    with pytest.raises(ValidationError, match="no es un PDF"):
        validar_pdf_real(ContentFile(b"<html>no soy un pdf</html>"))
    archivo = ContentFile(PDF)
    validar_pdf_real(archivo)
    assert archivo.read() == PDF  # el validador dejó el puntero al principio


# ── 3. Subida y descarga ──
def test_subir_portada_y_ficha(client, staff, libro):
    r = client.post(reverse("catalogo:subir_portada", args=[libro.pk]), {"portada": png()})
    assert r.status_code == 200, r.json()
    libro.refresh_from_db()
    assert libro.portada.name.startswith(f"portadas/{libro.isbn}/")
    assert not libro.portada.name.endswith("portada.png")  # nunca el nombre original

    r = client.post(
        reverse("catalogo:subir_ficha", args=[libro.pk]),
        {"ficha_pdf": SimpleUploadedFile("mi ficha.pdf", PDF, content_type="application/pdf")},
    )
    assert r.status_code == 200
    libro.refresh_from_db()
    assert libro.ficha_pdf.name.startswith(f"fichas/{libro.isbn}/")
    assert "mi ficha" not in libro.ficha_pdf.name  # tampoco aquí el nombre del cliente


def test_subida_rechaza_archivos_falsos(client, staff, libro):
    falso = SimpleUploadedFile("foto.png", b"no soy una imagen", content_type="image/png")
    r = client.post(reverse("catalogo:subir_portada", args=[libro.pk]), {"portada": falso})
    assert r.status_code == 400
    assert "portada" in r.json()["errores"]

    pdf_falso = SimpleUploadedFile("ficha.pdf", b"<html>", content_type="application/pdf")
    r = client.post(reverse("catalogo:subir_ficha", args=[libro.pk]), {"ficha_pdf": pdf_falso})
    assert r.json()["errores"]["ficha_pdf"][0]["code"] == "no_pdf"


def test_descarga_solo_staff(client, libro):
    libro.ficha_pdf.save("ficha.pdf", ContentFile(PDF))
    url = reverse("catalogo:descargar_ficha", args=[libro.pk])

    assert client.get(url).status_code == 401  # anónimo: el middleware del módulo 14 contesta antes
    socio = Usuario.objects.create_user("ana@example.com")
    client.force_login(socio)
    r = client.get(url)
    assert r.status_code == 302 and "/admin/login/" in r["Location"]

    socio.is_staff = True
    socio.save()
    r = client.get(url)
    assert r.status_code == 200
    assert r["Content-Disposition"] == f'attachment; filename="{libro.isbn}.pdf"'
    assert b"".join(r.streaming_content) == PDF


def test_subida_requiere_staff(client, libro):
    client.force_login(Usuario.objects.create_user("ana@example.com"))
    r = client.post(reverse("catalogo:subir_portada", args=[libro.pk]), {"portada": png()})
    assert r.status_code == 302
    libro.refresh_from_db()
    assert not libro.portada


# ── 2. S3 (RustFS en tu máquina; aquí, S3 simulado con moto) ──
S3 = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": "biblioteca",
            "endpoint_url": None,  # moto intercepta las llamadas a AWS
            "access_key": "test",
            "secret_key": "test",
            "region_name": "us-east-1",
            "signature_version": "s3v4",  # firma v4: la v2 está obsoleta
            "default_acl": None,
            "querystring_auth": True,
            "querystring_expire": 300,
            "file_overwrite": False,
        },
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@mock_aws
def test_s3_url_firmada_y_redireccion(settings, client, staff, libro):
    settings.STORAGES = S3
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="biblioteca")

    libro = Libro.objects.get(pk=libro.pk)  # recarga: el FieldFile toma el storage nuevo
    assert default_storage.__class__.__name__ == "S3Storage"  # LazyObject: __class__ es el real
    libro.ficha_pdf.save("ficha.pdf", ContentFile(PDF))
    claves = [o["Key"] for o in s3.list_objects_v2(Bucket="biblioteca")["Contents"]]
    assert claves == [libro.ficha_pdf.name]  # está en el bucket

    url = libro.ficha_pdf.url
    assert "X-Amz-Signature=" in url and "X-Amz-Expires=300" in url  # firmada y caduca

    r = client.get(reverse("catalogo:descargar_ficha", args=[libro.pk]))
    assert r.status_code == 302 and "X-Amz-Signature=" in r["Location"]

    settings.CORS_MEDIA_ORIGENES = ["http://localhost:4200"]
    salida = io.StringIO()
    call_command("configurar_bucket", stdout=salida)
    call_command("configurar_bucket", stdout=salida)  # idempotente
    assert "1 regla CORS, 3 reglas de caducidad" in salida.getvalue()


# ── 4. Exportación en streaming ──
@pytest.fixture
def muchos_prestamos(libro):
    n = 3000
    ejemplares = Ejemplar.objects.bulk_create(
        Ejemplar(libro=libro, codigo=f"E{i}") for i in range(n)
    )
    socio = Usuario.objects.create_user("ana@example.com")
    limite = timezone.now() + Prestamo.DURACION
    Prestamo.objects.bulk_create(
        Prestamo(ejemplar=e, socio=socio, fecha_limite=limite) for e in ejemplares
    )
    return n


def test_exportar_prestamos(client, staff, muchos_prestamos):
    r = client.get(reverse("catalogo:exportar_prestamos"))
    assert r.streaming
    lineas = b"".join(r.streaming_content).decode().splitlines()
    assert lineas[0] == "id,libro,socio,inicio,estado"
    assert len(lineas) == muchos_prestamos + 1


def pico_memoria(funcion) -> int:
    tracemalloc.start()
    funcion()
    _, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return pico


def test_streaming_usa_menos_memoria(muchos_prestamos):
    def en_streaming():
        for _ in filas_prestamos():  # cada fila se genera y se descarta
            pass

    def todo_en_lista():
        prestamos = list(Prestamo.objects.select_related("ejemplar__libro", "socio"))
        return [[p.pk, p.ejemplar.libro.titulo, p.socio.email] for p in prestamos]

    streaming, lista = pico_memoria(en_streaming), pico_memoria(todo_en_lista)
    print(f"\nstreaming: {streaming / 1e6:.1f} MB · lista: {lista / 1e6:.1f} MB")
    assert streaming < lista


# ── 5. Signals: no dejar archivos huérfanos ──
def test_reemplazar_y_borrar_limpia_archivos(libro, django_capture_on_commit_callbacks):
    libro.portada.save("a.png", png())
    primera = libro.portada.name
    assert default_storage.exists(primera)

    with django_capture_on_commit_callbacks(execute=True):
        libro.portada.save("b.png", png())
    segunda = libro.portada.name
    assert not default_storage.exists(primera)  # la antigua se borró
    assert default_storage.exists(segunda)

    with django_capture_on_commit_callbacks(execute=True):
        libro.titulo = "Dune (edición revisada)"
        libro.save()  # guardar sin cambiar la portada no borra nada
    assert default_storage.exists(segunda)

    with django_capture_on_commit_callbacks(execute=True):
        libro.delete()
    assert not default_storage.exists(segunda)


def test_si_la_transaccion_falla_no_se_borra(libro, django_capture_on_commit_callbacks):
    libro.portada.save("a.png", png())
    primera = libro.portada.name
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        libro.portada.save("b.png", png())
    assert callbacks  # el borrado espera al commit…
    assert default_storage.exists(primera)  # …y si no llega, el archivo sigue ahí
```

```bash
uv run pytest catalogo/tests/test_archivos.py -s
# streaming: 4.5 MB · lista: 9.6 MB      (3.000 préstamos; con 500.000, la lista no cabe)
```

`.iterator(chunk_size=2000)` limita lo que hay en memoria a 2.000 filas: con 3.000 préstamos la diferencia es de 2×; con medio millón, el *streaming* sigue en unos pocos MB y la lista ocupa gigas.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre *static files* y *media files*?
2. ¿Por qué no guardar los archivos subidos en el disco del *container*?
3. ¿Cómo servirías un archivo privado sin que Django transfiera los bytes?
4. ¿Qué validaciones harías a un archivo subido?
5. ¿Qué hace `ManifestStaticFilesStorage` y por qué permite cachear para siempre?
