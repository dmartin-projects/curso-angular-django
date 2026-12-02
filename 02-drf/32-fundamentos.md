# 32 · Fundamentos de Django REST Framework

> **Objetivo:** diseñar una API REST bien hecha y montar la base con DRF: `Request` y `Response`, *parsers* y *renderers*, *status codes*, la API navegable (*browsable API*), `@api_view` (FBV) y `APIView` (CBV), *versioning* y la estructura de carpetas que usaremos en el resto del curso.
>
> **Documentación oficial:** [Django REST framework](https://www.django-rest-framework.org/) · [Tutorial](https://www.django-rest-framework.org/tutorial/quickstart/) · [Requests](https://www.django-rest-framework.org/api-guide/requests/) · [Responses](https://www.django-rest-framework.org/api-guide/responses/) · [Views](https://www.django-rest-framework.org/api-guide/views/) · [Versioning](https://www.django-rest-framework.org/api-guide/versioning/) · [Status codes](https://www.django-rest-framework.org/api-guide/status-codes/)
>
> Versión usada: **DRF 3.18** (compatible con Django 6.1).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de DRF: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En el módulo 04 hiciste una API JSON con una *view* de Django y `JsonResponse`. Funciona… mientras el cliente se porta bien. Ahora la consume Angular, y aparecen los casos raros:

1. **Llega un JSON mal formado.** Tu `json.loads(request.body)` lanza una excepción y Django responde **500 con una página HTML**. Angular esperaba JSON y no sabe qué hacer con ella.
2. **Llega un `GET` a un *endpoint* que solo admite `POST`.** Otra vez 500: tu *view* no mira el método, intenta `json.loads()` de un *body* vacío y falla. Debería ser un **405**.
3. **Llega alguien sin sesión.** `@login_required` responde con un **302 a la página de *login***: perfecto para un navegador, absurdo para una API. Angular necesita un **401 o 403** en JSON.
4. **Y todo eso, en cada *view***: parsear el *body*, comprobar el método, autenticar, dar formato a los errores… La misma decena de líneas, copiada en cincuenta sitios.

**Django REST Framework (DRF) es la capa que hace eso por ti, igual en todos los *endpoints*.** Tú escribes "qué hacer con los datos"; DRF se encarga del protocolo: *parsers* para leer el *body* (`request.data`), *authentication* y *permissions* para el acceso, *exceptions* que se convierten en respuestas JSON con su *status code*, y *renderers* para la salida.

### La idea en una imagen: una cadena de controles

![El viaje de una request por APIView.dispatch()](img/32-dispatch.svg)

- Toda *view* de DRF es una **`APIView`**: una *class-based view* de Django con un `dispatch()` más rico. `@api_view` convierte una función en una `APIView` por debajo, así que el viaje es el mismo.
- **Antes de tu código**, la *request* pasa tres controles: *authentication* (¿quién eres?), *permissions* (¿puedes?) y *throttling* (¿demasiadas *requests*?). Si alguno falla, **tu *handler* ni se ejecuta**.
- **Tú devuelves datos de Python** (`Response({"id": 7})`), no JSON. El *renderer* decide el formato al final (*content negotiation*: JSON para Angular, HTML para la API navegable).
- **Cualquier error sale por el mismo sitio.** Una `APIException` (o un `Http404`) se convierte en `{"detail": "…"}` con su *status code*. No hay `try/except` en cada *view*.

Piénsalo como el **control de un aeropuerto**: el mostrador comprueba tu identidad (*authentication*), la puerta de embarque comprueba que tu billete es para ese vuelo (*permissions*) y, si hay demasiada gente, te hacen esperar (*throttling*). El piloto (tu *handler*) no comprueba nada de eso: si estás en el avión, ya pasaste.

Dos parejas que se confunden mucho:

| | `@api_view` (FBV) | `APIView` (CBV) |
|---|---|---|
| Qué es | Una función decorada | Una clase con métodos `get()`, `post()`… |
| Por debajo | Se convierte en una `APIView` | Es la `APIView` |
| Configurar | Decoradores (`@permission_classes([...])`) | Atributos (`permission_classes = [...]`) |
| Úsala para | Un *endpoint* suelto y sencillo | Lo mismo, y es el paso previo a *generic views* y *ViewSets* (módulo 34) |

| *Status code* | Significa | Ejemplo en la biblioteca |
|---|---|---|
| **401** *Unauthorized* | "No sé quién eres" (falta el *token* o es inválido) | *Request* sin `Authorization` |
| **403** *Forbidden* | "Sé quién eres, y no puedes" | Un socio intenta crear un libro |
| **404** *Not Found* | "No existe… o no te dejo saber que existe" | Un socio pide el préstamo de otro |
| **400** *Bad Request* | "Lo que mandas no es válido" | Fecha de devolución en el pasado |
| **409** *Conflict* | "Válido, pero choca con el *state* actual" | Devolver un préstamo ya devuelto |
| **422** *Unprocessable Content* | "Válido y sin choque con ese recurso, pero una regla de negocio dice que no" | El socio ya tiene el máximo de préstamos |

### Pruébalo: la misma *view* con y sin DRF

Un solo archivo con Django + DRF, SQLite en memoria y el `APIClient` de DRF para hacer las *requests* (no hace falta servidor).

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/32-drf/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `api_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/32-drf && cd ~/cursos/labs/32-drf
# crea api_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python api_lab.py
```

```python
# api_lab.py: la misma operación con Django "a pelo" y con DRF
import json
import logging
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x", ALLOWED_HOSTS=["*"],
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "rest_framework"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()
logging.disable()                         # sin trazas de error en la consola

from django.http import JsonResponse
from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.test import APIClient

def a_mano(request):                      # módulo 04: JsonResponse
    datos = json.loads(request.body)      # ¿y si el JSON está mal?
    return JsonResponse({"recibido": datos}, status=201)

@api_view(["POST"])
def con_drf(request):                     # módulo 32: DRF
    return Response({"recibido": request.data}, status=201)

urlpatterns = [path("a-mano/", a_mano), path("drf/", con_drf)]

c = APIClient(raise_request_exception=False)
for url in ("/a-mano/", "/drf/"):
    print(url)
    for nombre, r in [
        ("POST bien  ", c.post(url, {"titulo": "Dune"}, format="json")),
        ("JSON roto  ", c.post(url, "{titulo: Dune", content_type="application/json")),
        ("GET        ", c.get(url)),
    ]:
        print(" ", nombre, r.status_code, r["Content-Type"].split(";")[0], r.content.decode()[:42].replace("\n", " "))
```

```text
/a-mano/
  POST bien   201 application/json {"recibido": {"titulo": "Dune"}}
  JSON roto   500 text/html  <!doctype html> <html lang="en"> <head>
  GET         500 text/html  <!doctype html> <html lang="en"> <head>
/drf/
  POST bien   201 application/json {"recibido":{"titulo":"Dune"}}
  JSON roto   400 application/json {"detail":"JSON parse error - Expecting pr
  GET         405 application/json {"detail":"Method \"GET\" not allowed."}
```

Lo que tienes que ver:

- **Cuando todo va bien, las dos son iguales.** La diferencia está en los casos raros: la *view* a mano da **500 en HTML**; la de DRF, **400 y 405 en JSON**, sin una sola línea de tu parte.
- `request.data` ya viene parseado (por el *parser* que corresponde al `Content-Type`), y `Response` recibe un `dict`: el *renderer* lo convierte en JSON.
- Juega con el orden del diagrama: añade `@permission_classes([IsAuthenticated])` (de `rest_framework.decorators` y `rest_framework.permissions`) debajo de `@api_view`. Ahora las **tres** *requests* de `/drf/` dan **403**, incluido el `GET` y el JSON roto: las *permissions* se comprueban **antes** de elegir el *handler* y antes de leer el *body*. ¿Por qué 403 y no 401, si son anónimos? La *authentication* por defecto de DRF empieza por la de *session*, que no define el *header* `WWW-Authenticate`, y sin él DRF convierte el 401 en 403. Lo verás en el §9; con JWT (módulo 35) pasará a ser 401.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `Request` / `request.data` | Lee el *body* (JSON, *multipart*) según el `Content-Type` | Vuelves a `json.loads()` a mano y a los 500 con JSON roto |
| `Response` + *renderers* | Devuelves datos; el formato lo decide la *content negotiation* | Con `JsonResponse` fijas JSON: ni API navegable ni cabecera `Accept` |
| `APIException` y sus hijas | Un error en cualquier punto acaba en `{"detail": …}` con su *status code* | Un `try/except` en cada *view*, y errores con formatos distintos |
| `DEFAULT_PERMISSION_CLASSES = IsAuthenticated` | Cerrado por defecto (*secure by default*) | Un *endpoint* nuevo que olvides proteger queda abierto a cualquiera |
| `URLPathVersioning` (`/api/v1/`) | Poder romper el contrato en `v2` sin romper a los clientes de `v1` | El día que cambies un campo, la app móvil antigua deja de funcionar |
| Lógica en `services.py`, no en la *view* | La *view* solo traduce HTTP ↔ *service* | La misma regla de negocio, copiada en la API, el admin y la *task* de Celery |
| `rest_framework.status` | `HTTP_409_CONFLICT` se lee mejor que `409` | Nada grave; se lee peor |

### Dónde lo verás

- **En la biblioteca de prácticas**, `config/api_urls.py` agrupa las APIs de cada app bajo `/api/<version>/`, y `catalogo/api/views.py` tiene `estadisticas_catalogo` (con `@api_view`) y `EstadisticasCatalogo` (con `APIView`): las dos de este módulo. La devolución de préstamos acaba como `@action` en `prestamos/api/views.py` (módulo 34).
- **En Gastos**, el bloque `REST_FRAMEWORK` de `config/settings/base.py` (módulo 71) es el del §3 crecido: JWT, *filters*, *pagination*, *throttling* y un *exception handler* propio.
- **En Gastos**, `DashboardView` (`finanzas/api/views.py`, módulo 77) es una `APIView` a secas: no es un CRUD, así que no necesita más.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un anónimo hace <code>GET</code> a un <i>endpoint</i> con <code>IsAuthenticated</code> que solo admite <code>POST</code>. ¿405 o 401/403?</summary>

401/403. Las *permissions* se comprueban en `initial()`, **antes** de buscar el *handler* del método. El 405 solo lo vería alguien autenticado.
</details>

<details>
<summary>2. Devuelves <code>Response({"total": Decimal("23.45")})</code>. ¿Qué recibe Angular: <code>23.45</code> o <code>"23.45"</code>?</summary>

`23.45`, un número (comprobado con DRF 3.18): el *renderer* JSON de DRF convierte un `Decimal` suelto en `float`. Quien lo pasa a cadena es el *serializer* (`DecimalField`, módulo 33, con `COERCE_DECIMAL_TO_STRING`). Por eso el §8 hace `str(multa.importe_base)` a mano.
</details>

<details>
<summary>3. Un socio pide <code>/api/v1/prestamos/42/</code>, que es de otro socio. ¿403 o 404?</summary>

404. Un 403 confirmaría que el préstamo 42 existe: estarías filtrando información. Por eso la *view* busca en `prestamos_visibles(request.user)`, no en todos.
</details>

<details>
<summary>4. ¿Dónde pondrías la regla "una devolución tardía genera multa": en la <i>view</i>, en el <i>serializer</i> o en un <i>service</i>?</summary>

En un *service* (`devolver()` en `services.py`). Así la usan igual la API, el admin y la *task* nocturna de Celery, y la *view* se queda en traducir HTTP: recibir, llamar al *service*, responder.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: el diseño REST (§2), la configuración (§3-4), `Request` y `Response` (§5), `@api_view` y `APIView` con su `dispatch()` (§6-7), un *endpoint* que escribe con su *service* (§8), las *exceptions* (§9), el *versioning* (§10) y la API navegable (§11).

---

## 1. Por qué DRF

En el módulo 04 construimos una API JSON "a mano" con CBV y `JsonResponse`: parsear el *body*, validar, serializar, devolver errores con formato, paginar, autenticar por *token*… DRF resuelve todo eso de forma estándar:

| Problema | Lo que trae DRF |
|---|---|
| Convertir *models* ↔ JSON y validar la entrada | **Serializers** (módulo 33) |
| *Views* CRUD repetitivas | ***Generic views* y *ViewSets*** (34) |
| *Token*, JWT, *session* | ***Authentication*** enchufable (35) |
| Quién puede hacer qué | ***Permissions*** y *throttling* (36) |
| *Filtering*, *search*, *ordering*, *pagination* | ***Filter backends* y *paginators*** (37) |
| Errores con formato, documentación OpenAPI | ***Exception handler***, *schema* (38) |
| Probar la API | **APIClient / APITestCase** (39) |

Y encaja con lo que ya sabes: las *views* de DRF **son** *views* de Django (CBV) con un `dispatch` más rico.

## 2. Diseño REST en 10 reglas

Antes de escribir código, el contrato. Angular dependerá de él.

1. ***Resources* (recursos) con sustantivos en plural**: `/api/v1/libros/`, `/api/v1/libros/42/`. Nada de `/getLibros`.
2. **El *HTTP method* (el verbo) es la acción**:

   | *Method* | URL | Acción | Éxito |
   |---|---|---|---|
   | `GET` | `/libros/` | Listar | `200` |
   | `POST` | `/libros/` | Crear | `201` + el *resource* creado |
   | `GET` | `/libros/42/` | Detalle | `200` |
   | `PUT` | `/libros/42/` | Reemplazar completo | `200` |
   | `PATCH` | `/libros/42/` | Modificar parcialmente | `200` |
   | `DELETE` | `/libros/42/` | Borrar | `204` sin *body* |

3. **Relaciones como *sub-resources*** cuando tiene sentido: `/libros/42/ejemplares/`.
4. **Acciones que no son CRUD** como *sub-resource* con `POST`: `POST /prestamos/7/devolver/`, `POST /tickets/3/reprocesar/`.
5. ***Filtering*, *ordering* y *pagination* en la *query string***: `/libros/?genero=3&ordering=-publicado&page=2`.
6. ***Status codes* correctos**: `400` datos inválidos, `401` no autenticado, `403` autenticado sin permiso, `404` no existe (o no puedes verlo), `409` la petición choca con el *state* actual de **ese** recurso (el ejemplar ya está prestado, el préstamo ya está devuelto), `422` la petición es correcta pero una regla de negocio la rechaza (el socio ya tiene el máximo de préstamos), `429` demasiadas *requests*, `500` error nuestro.
7. **Un formato de error único** en toda la API (módulo 38).
8. **Fechas en ISO 8601 con zona** y decimales como ***strings*** (`"23.45"`) para no perder precisión en JavaScript.
9. **Versión en la URL** (`/api/v1/`): sencilla, visible, cacheable.
10. **Sin *state* en el servidor entre *requests*** (*stateless*): cada *request* lleva su *authentication*.

Convención de nombres de los *fields* JSON: usaremos **`snake_case`** (lo natural en Python). Angular lo consume tal cual con *interfaces* TypeScript generadas desde el *schema* OpenAPI (módulo 38), así que no hace falta convertir a `camelCase`.

## 3. Instalación y *settings*

```bash
uv add djangorestframework django-filter drf-spectacular
```

`django-filter` (filtros por *query string*, módulo 37) y `drf-spectacular` (genera el *schema* OpenAPI, módulo 38) se instalan ya porque `REST_FRAMEWORK` los nombra.

```python
# base.py
THIRD_PARTY_APPS = [
    ...,
    "rest_framework",
    "django_filters",
    "drf_spectacular",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",   # para la API navegable / admin
        # JWT en el módulo 35
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",            # ✅ cerrado por defecto
    ],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",                # subida de archivos (módulo 38)
    ],
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ["v1"],                                  # /api/v9/… → 404
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",  # OpenAPI (módulo 38)
    "COERCE_DECIMAL_TO_STRING": True,                            # por defecto: decimales como "23.45"
    "TEST_REQUEST_DEFAULT_FORMAT": "json",                       # en los tests, api.post(url, dict) envía JSON
}
```

```python
# dev.py: la API navegable solo en desarrollo
REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [
    "rest_framework.renderers.JSONRenderer",
    "rest_framework.renderers.BrowsableAPIRenderer",
]
```

> **Cerrado por defecto** (*secure by default*): con `IsAuthenticated` global, un *endpoint* nuevo que olvides proteger no queda abierto. Los públicos lo declaran explícitamente con `AllowAny`.

## 4. Estructura de carpetas

Cada app expone su API en un *subpackage* `api/`, y un único archivo agrupa todas bajo `/api/v1/`:

```
backend/
├── config/
│   ├── urls.py               # path("api/<version>/", include("config.api_urls"))
│   └── api_urls.py           # incluye las urls de cada app
├── catalogo/
│   ├── models.py
│   ├── services.py           # lógica de negocio (no depende de DRF)
│   ├── selectors.py          # consultas reutilizables
│   └── api/
│       ├── __init__.py
│       ├── serializers.py
│       ├── views.py
│       ├── filters.py
│       ├── permissions.py
│       └── urls.py
└── prestamos/
    └── api/ ...
```

```python
# config/urls.py
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/<str:version>/", include("config.api_urls")),
]
```

> Incluye solo los `urls.py` que ya existan: un `include()` de un módulo que no está hace fallar **todas** las URLs del proyecto al arrancar.

```python
# config/api_urls.py
from django.urls import include, path

urlpatterns = [
    path("", include("catalogo.api.urls")),
    path("", include("prestamos.api.urls")),
    path("auth/", include("usuarios.api.urls")),   # ← cuando exista (módulo 35)
]
```

> ***Layers*** **(capas):** la *view* de DRF **traduce HTTP** (recibe, valida con el *serializer*, llama al *service*, responde). La ***business logic*** vive en `services.py` (módulo 09: `prestar()`), que no sabe nada de HTTP ni de DRF. Así la misma lógica sirve desde la API, el admin, un *management command* o una *task* de Celery. Esto es una ***service layer***, Django idiomático. En los módulos 87-89 Gastos pasa a arquitectura hexagonal (*ports and adapters*): la *view* de DRF será un *adapter* de entrada y el *service*, un *use case*. La disciplina de ahora ("la *view* solo traduce HTTP") es la que hace posible ese paso.

## 5. `Request` y `Response`

DRF envuelve el `HttpRequest` de Django en su propio `Request`:

```python
request.data          # cuerpo ya parseado (JSON, multipart, form) → dict / QueryDict
request.query_params  # = request.GET, con un nombre más honesto
request.user          # usuario autenticado por las clases de autenticación de DRF
request.auth          # el token/credencial usada (o None)
request.version       # "v1" con el versionado configurado
```

Y `Response` recibe **datos de Python** (no JSON): el *renderer* elegido por *content negotiation* (*header* `Accept`) los convierte.

```python
from rest_framework import status
from rest_framework.response import Response

return Response({"detalle": "Préstamo creado"}, status=status.HTTP_201_CREATED)
return Response(status=status.HTTP_204_NO_CONTENT)
```

Usa las constantes de `rest_framework.status` (`HTTP_409_CONFLICT`): son más legibles que los números.

## 6. Primer *endpoint* con función: `@api_view`

```python
# catalogo/api/views.py
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from catalogo.models import Ejemplar, Libro


@api_view(["GET"])
@permission_classes([AllowAny])
def estadisticas_catalogo(request, version):
    datos = Libro.objects.aggregate(
        libros=Count("id", distinct=True),       # ⚠️ el JOIN con ejemplares repite cada libro
        con_ejemplares_disponibles=Count(
            "id", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True
        ),
    )
    return Response(datos)
```

- `version` llega porque la URL es `api/<str:version>/…` (§4): Django pasa cada trozo capturado de la URL como *keyword argument* a la *view*. Si lo quitas de la firma, `TypeError: got an unexpected keyword argument 'version'`. En las clases se puede recoger con `**kwargs`.
- El `distinct=True` de `libros`: el `filter=Q(ejemplares__…)` del **otro** `Count` añade un `JOIN` a toda la consulta. Con 2 libros, uno de ellos con 2 ejemplares, el `JOIN` devuelve 3 filas (A, A, B), y sin `distinct` `libros` valdría 3.

Y su URL, para poder abrirla (§11, §12):

```python
# catalogo/api/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("estadisticas/", views.estadisticas_catalogo, name="api-estadisticas"),
]
```

`@api_view` convierte la función en una `APIView`: te da `Request`, `Response`, *content negotiation*, *authentication*, *permissions*, *throttling* y errores con formato (por ejemplo, `405 Method Not Allowed` para un `POST`). Con *decorators* ajustas cada pieza: `@permission_classes`, `@authentication_classes`, `@throttle_classes`, `@parser_classes`, `@renderer_classes`, y desde DRF 3.17/3.18 también `@versioning_class`, `@metadata_class`, `@content_negotiation_class` y `@throttle_scope`.

## 7. El mismo *endpoint* con clase: `APIView`

```python
from rest_framework.views import APIView


class EstadisticasCatalogo(APIView):
    permission_classes = [AllowAny]

    def get(self, request, version):
        return Response(Libro.objects.aggregate(...))
```

`APIView` es una `View` de Django (módulo 04) con un `dispatch` que añade, **antes** de llamar a tu método: construir el `Request`, negociar el formato, determinar la versión (*versioning*), autenticar (*authentication*) y comprobar *permissions* y *throttling*; y **después**: capturar *exceptions* y convertirlas en *responses* de error, y renderizar (*rendering*).

```
dispatch()
 ├─ initialize_request()      → Request de DRF
 ├─ initial()
 │    ├─ perform_content_negotiation()  (elige el renderer)
 │    ├─ determine_version()            (→ request.version)
 │    ├─ perform_authentication()       (lee request.user: aquí se ejecutan las authentication classes)
 │    ├─ check_permissions()
 │    └─ check_throttles()
 ├─ handler = get/post/...
 ├─ handle_exception()        → APIException → Response con su status
 └─ finalize_response()       → renderer
```

## 8. Un *endpoint* que escribe: devolver un préstamo

Un caso típico de acción de negocio (no CRUD). Son tres piezas: la regla del importe (`prestamos/multas.py`), el *service* `devolver` y la *view*. La regla va en su propio archivo porque también la usa la *task* nocturna `calcular_multas` (módulo 26): si cada una la calculara a su manera, la multa cambiaría según quién llegue primero.

```python
# prestamos/multas.py
from decimal import Decimal

MULTA_POR_DIA = Decimal("0.50")


def importe_multa(fecha_limite, momento) -> Decimal | None:
    """La usan devolver() y la tarea nocturna calcular_multas: siempre el mismo importe."""
    if momento <= fecha_limite:
        return None
    dias = max((momento - fecha_limite).days, 1)  # un retraso de horas ya cuenta como un día
    return dias * MULTA_POR_DIA
```

Ahora completamos el *service* `devolver` del módulo 15 para que libere el ejemplar y genere la multa:

```python
# prestamos/services.py (añade a lo que ya tenías: transaction, timezone, Ejemplar y
# prestamo_devuelto ya están importados desde los módulos 09 y 15)
from .models import Multa, Prestamo
from .multas import importe_multa


class PrestamoYaDevuelto(Exception):
    pass


@transaction.atomic
def devolver(prestamo: Prestamo) -> Prestamo:
    # select_for_update: dos devoluciones simultáneas no pueden pasar las dos la comprobación
    prestamo = Prestamo.objects.select_for_update().get(pk=prestamo.pk)
    if prestamo.estado == Prestamo.Estado.DEVUELTO:
        raise PrestamoYaDevuelto(prestamo.pk)

    prestamo.estado = Prestamo.Estado.DEVUELTO
    prestamo.fecha_devolucion = timezone.now()
    prestamo.save(update_fields=["estado", "fecha_devolucion"])
    # save() y no update(): así el ejemplar envía post_save, como cualquier otro cambio
    ejemplar = prestamo.ejemplar
    ejemplar.estado = Ejemplar.Estado.DISPONIBLE
    ejemplar.save(update_fields=["estado"])

    if importe := importe_multa(prestamo.fecha_limite, prestamo.fecha_devolucion):
        # puede que la tarea nocturna ya la creara: se actualiza (si no está pagada), no se duplica
        Multa.objects.filter(prestamo=prestamo, pagada=False).update(importe_base=importe)
        Multa.objects.get_or_create(prestamo=prestamo, defaults={"importe_base": importe})

    prestamo_devuelto.send(sender=Prestamo, prestamo=prestamo)
    return prestamo
```

> ⚠️ `Multa.objects.create(...)` a secas fallaría con `IntegrityError` (la multa es `OneToOne`) si la *task* nocturna ya había multado ese préstamo vencido.

```python
# prestamos/tasks.py, en calcular_multas (módulo 26): la misma regla
from .multas import importe_multa
        importe = importe_multa(prestamo.fecha_limite, ahora)
```

Y la *view* solo traduce HTTP ↔ *service*:

```python
# prestamos/api/views.py
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from prestamos.models import Prestamo
from prestamos.services import PrestamoYaDevuelto, devolver


def prestamos_visibles(user):
    """El socio, los suyos; el bibliotecario, todos (la regla del módulo 14)."""
    qs = Prestamo.objects.all()
    return qs if user.has_perm("prestamos.view_prestamo") else qs.filter(socio=user)


class DevolverPrestamo(APIView):
    def post(self, request, version, pk):
        prestamo = get_object_or_404(prestamos_visibles(request.user), pk=pk)   # ajeno → 404
        try:
            prestamo = devolver(prestamo)
        except PrestamoYaDevuelto:
            return Response({"detail": _("El préstamo ya estaba devuelto.")}, status=status.HTTP_409_CONFLICT)
        # OneToOne inverso: si no hay multa, prestamo.multa lanza RelatedObjectDoesNotExist (un AttributeError)
        multa = getattr(prestamo, "multa", None)
        return Response({
            "id": prestamo.pk,
            "estado": prestamo.estado,
            "multa": str(multa.importe_base) if multa else None,     # decimales como cadena
        })
```

Su URL:

```python
# prestamos/api/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("prestamos/<int:pk>/devolver/", views.DevolverPrestamo.as_view(), name="api-devolver"),
]
```

En el módulo 38 sustituiremos ese `try/except` por *domain exceptions* (excepciones de dominio) que el *exception handler* traduce solas.

## 9. *Exceptions* de DRF

Cualquier `APIException` lanzada en la *view* (o en un *serializer*, una *permission*…) se convierte en una *response*:

```python
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError, APIException

raise ValidationError({"fecha": ["No puede ser futura."]})        # 400
raise PermissionDenied("Solo bibliotecarios.")                    # 403
raise NotFound()                                                  # 404


class Conflicto(APIException):
    status_code = 409
    default_detail = "Conflicto con el estado actual del recurso."
    default_code = "conflicto"
```

`Conflicto` es solo un ejemplo de excepción propia. En el §8 el 409 se devuelve con `Response` porque quien falla es el *service*, que no conoce DRF y lanza una excepción de Python normal; el módulo 38 une las dos cosas con un *exception handler*.

> 🔎 **Comprobado:** con solo `SessionAuthentication` configurada, un usuario **anónimo** recibe **403**, no 401. DRF devuelve 401 solo si la **primera** *authentication class* define un *header* `WWW-Authenticate` (la de *session* no lo define; las de *token* y JWT sí). Por eso, cuando en el módulo 35 pongamos JWT primero, los anónimos recibirán 401, que es lo que el *interceptor* de Angular espera para refrescar el *token* o llevar al *login*.

`Http404` y `PermissionDenied` de Django también se traducen (404 y 403). Cualquier otra *exception* es un `500` (y llega a Sentry).

## 10. *Versioning*

Con `URLPathVersioning` la versión es parte de la URL (`/api/v1/`) y llega como `request.version`. La regla de oro: **evoluciona sin romper** (*backward compatible*) mientras puedas. Añadir *fields* o *endpoints* es compatible; quitar, renombrar o cambiar el tipo de un *field*, no. Angular y la API se despliegan juntos en nuestro proyecto, pero una app móvil antigua no se actualiza al instante, y un cliente de otra empresa, cuando él quiere.

Cuando hay que romper el contrato (*breaking change*), se publica una versión nueva **al lado** de la vieja, se avisa de que la vieja se va a retirar y, cuando nadie la usa, se retira. Las formas de decir qué versión se pide:

| Estrategia (DRF) | Cómo se ve | A favor | En contra |
|---|---|---|---|
| `URLPathVersioning` | `/api/v2/libros/` | Visible en *logs*, en el navegador y en la *cache*; la elige cualquiera con un enlace | La versión "ensucia" las URL de los recursos |
| `NamespaceVersioning` | Igual, con `namespace` en `include()` | Cada versión con su `urls.py` | Más *boilerplate* si casi todo es igual |
| `AcceptHeaderVersioning` | `Accept: application/json; version=2.0` | URLs limpias (la "más REST") | Invisible en los *logs* y difícil de probar desde el navegador; los *proxies* deben variar por `Accept` |
| `HostNameVersioning` | `v2.api.biblioteca.com` | Se puede desplegar cada versión aparte | DNS y certificados por versión |
| `QueryParameterVersioning` | `/libros/?version=2` | Fácil de añadir | Se cuela en *caches* y enlaces; poco habitual en APIs públicas |

La biblioteca usa la primera: es la más habitual en APIs públicas y la más fácil de depurar. Lo que hace falta para versionar bien (lo implementa el módulo 38, cuando ya existen los *serializers*, el formato de errores y el *schema* OpenAPI):

- **El mismo código sirve las dos versiones**: el *ViewSet* elige el *serializer* según `request.version`; la lógica de negocio no se duplica.
- **Deprecación anunciada en la propia respuesta**: `Deprecation` (RFC 9745, desde cuándo está deprecada; un RFC, *Request for Comments*, es un documento de los estándares de Internet), `Sunset` (RFC 8594, cuándo dejará de funcionar) y `Link` con la sucesora. Un cliente bien hecho lo registra y avisa a su equipo.
- **Telemetría**: un aviso en los *logs* por cada petición a la versión deprecada, con su *User-Agent*. Se retira cuando el contador llega a cero, no en la fecha que se anunció si todavía hay clientes.
- **Retirada**: pasada la fecha, `410 Gone` (ya no existe, y no va a volver) con el enlace a la sucesora; mejor que un 404 genérico.
- **Un *schema* OpenAPI por versión**, para que cada cliente genere sus tipos de la suya.
- **Cuidado con lo que lleva la versión dentro**: la *cookie* del *refresh* del módulo 35 tiene `path=/api/v1/auth/`. Con `/api/v2/auth/`, el navegador no la enviaría. La autenticación no es un recurso que cambie con v2: se queda fuera del versionado (solo en v1).

## 11. La API navegable (*browsable API*)

Con `BrowsableAPIRenderer` (en desarrollo) abre `http://localhost:8000/api/v1/estadisticas/` en el navegador: verás una página con la *response*, *forms* para `POST`/`PUT` y botón de *login* (usa la *session* del admin). Muy útil para explorar. En producción, solo JSON (y la documentación OpenAPI, módulo 38).

## 12. Probar con `curl` o HTTPie

```bash
curl -s http://localhost:8000/api/v1/estadisticas/ | jq
# hoy responde 403: el token Bearer llega con JWT en el módulo 35; de momento, pruébalo desde la browsable API
uvx --from httpie http POST :8000/api/v1/prestamos/7/devolver/ "Authorization: Bearer $TOKEN"
```

---

## ❌ Errores típicos

- Verbos en las URLs (`/api/crearLibro/`).
- Devolver `200` con `{"error": ...}` en el *body* (Angular no lo detecta como error).
- *Business logic* en la *view* o en el *serializer* en vez de en un *service*.
- `AllowAny` por defecto y proteger *endpoint* a *endpoint*.
- Olvidar el parámetro `version` en la firma de los métodos (con `URLPathVersioning` llega como *kwarg*).
- Decimales como `float` en JSON (`0.1 + 0.2`).
- *Browsable API* activa en producción.

---

## 🏋️ Ejercicio

1. Instala DRF, configura `REST_FRAMEWORK` (cerrado por defecto) y la estructura `config/api_urls.py` + `app/api/`.
2. Crea `estadisticas_catalogo` con `@api_view` (pública) y otra vez como `APIView`.
3. Implementa el *service* `devolver(prestamo)` y el *endpoint* `POST /api/v1/prestamos/<pk>/devolver/` con `409` si ya estaba devuelto.
4. Explora ambos con la *browsable API* y con `curl`.
5. Diseña en papel el contrato REST de la app de gastos (*resources*, URLs, *methods* y *status codes*) antes de llegar al proyecto final.

<details>
<summary>Solución</summary>

**1. Instalación y estructura.** `REST_FRAMEWORK` tal cual del §3 en `base.py`. Las tres apps van en `THIRD_PARTY_APPS`, y la *browsable API* solo en `dev.py`. En `config/urls.py`, `path("api/<str:version>/", include("config.api_urls"))` junto a las rutas que ya tenías:

```python
# config/api_urls.py — todas las API bajo /api/<version>/
from django.urls import include, path

urlpatterns = [
    path("", include("catalogo.api.urls")),
    path("", include("prestamos.api.urls")),
    # path("auth/", include("usuarios.api.urls")),  ← en el módulo 35
]
```

Crea `catalogo/api/__init__.py` y `prestamos/api/__init__.py` (vacíos).

> 🔎 **Comprobado:** drf-spectacular revisa el *schema* OpenAPI dentro de `manage.py check`. Las `APIView` sin *serializer* generan *warnings* `drf_spectacular.W002`, y el test de `check --deploy --fail-level WARNING` del módulo 29 empieza a fallar. Hasta que las documentes (módulo 38), silencia ese *warning* concreto:
>
> ```python
> # base.py
> SILENCED_SYSTEM_CHECKS = ["drf_spectacular.W002"]  # ← quítalo en el módulo 38
> ```

**2. Estadísticas, como función y como clase:**

```python
# catalogo/api/views.py
from django.db.models import Count, Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from catalogo.models import Ejemplar, Libro


def _estadisticas() -> dict:
    return Libro.objects.aggregate(
        libros=Count("id", distinct=True),  # el JOIN con ejemplares repite cada libro
        con_ejemplares_disponibles=Count(
            "id", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True
        ),
    )


@api_view(["GET"])
@permission_classes([AllowAny])  # pública: lo declara explícitamente
def estadisticas_catalogo(request, version):
    return Response(_estadisticas())


class EstadisticasCatalogo(APIView):
    permission_classes = [AllowAny]

    def get(self, request, version):
        return Response(_estadisticas())
```

```python
# catalogo/api/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("estadisticas/", views.estadisticas_catalogo, name="api-estadisticas"),
    path("estadisticas-cbv/", views.EstadisticasCatalogo.as_view(), name="api-estadisticas-cbv"),
]
```

> 🔎 Fíjate en el `distinct=True` de `libros=Count("id", distinct=True)`: el `filter` sobre `ejemplares` añade un `JOIN`, y sin `distinct` un libro con dos ejemplares contaría dos veces (3 libros en vez de 2). El test de abajo lo comprueba con dos ejemplares del mismo libro.

**3. Devolver.** El *service* del §8 y su *view*. El bibliotecario **también** puede devolver (es quien recoge el libro en el mostrador):

```python
# prestamos/api/views.py
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from prestamos.models import Prestamo
from prestamos.services import PrestamoYaDevuelto, devolver


def prestamos_visibles(user):
    """El socio, los suyos; el bibliotecario, todos (la regla del módulo 14)."""
    qs = Prestamo.objects.all()
    return qs if user.has_perm("prestamos.view_prestamo") else qs.filter(socio=user)


class DevolverPrestamo(APIView):
    def post(self, request, version, pk):
        prestamo = get_object_or_404(prestamos_visibles(request.user), pk=pk)  # ajeno → 404
        try:
            prestamo = devolver(prestamo)
        except PrestamoYaDevuelto:
            return Response(
                {"detail": _("El préstamo ya estaba devuelto.")}, status=status.HTTP_409_CONFLICT
            )
        multa = getattr(prestamo, "multa", None)
        return Response(
            {
                "id": prestamo.pk,
                "estado": prestamo.estado,
                "multa": str(multa.importe_base) if multa else None,  # decimales como cadena
            }
        )
```

```python
# prestamos/api/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("prestamos/<int:pk>/devolver/", views.DevolverPrestamo.as_view(), name="api-devolver"),
]
```

**4. Explorarlo** con uvicorn arrancado (comprobado):

```bash
curl -s localhost:8000/api/v1/estadisticas/
# {"libros":1500,"con_ejemplares_disponibles":452}           (con los datos del comando seed)
curl -s -X POST localhost:8000/api/v1/prestamos/1/devolver/
# {"detail":"Las credenciales de autenticación no se proveyeron."}   → 403 (sin JWT todavía)
```

En el navegador, entra antes en `/admin/` y abre `http://localhost:8000/api/v1/prestamos/<id de un préstamo activo>/devolver/`: la *browsable API* muestra un botón **POST**. Con la *session* del admin la devolución funciona; repítela y verás el `409`.

**5. Contrato de la app de gastos (borrador).** Una propuesta razonable; la del proyecto final (módulos 72-79) es muy parecida:

| *Resource* | URL | *Methods* | Notas |
|---|---|---|---|
| *Session* | `/api/v1/auth/login/`, `refresh/`, `logout/`, `me/` | POST / GET | JWT (módulo 35) |
| Registro | `/api/v1/auth/registro/`, `completar-registro/` | POST | `202` con el mismo cuerpo exista o no el email; la contraseña se elige al completar (módulo 35) |
| Hogares | `/api/v1/hogares/`, `/hogares/{id}/` | GET, POST, PATCH, DELETE | solo los míos (`404` si no) |
| Miembros | `/api/v1/hogares/{id}/miembros/` | GET, POST, DELETE | solo el propietario invita (`403`) |
| Cuentas, categorías | `/api/v1/hogares/{id}/cuentas/`, `/categorias/` | CRUD | |
| Movimientos | `/api/v1/hogares/{id}/movimientos/?desde=&hasta=&categoria=&ordering=-fecha&page=` | CRUD | importes como *string* |
| Presupuestos | `/api/v1/hogares/{id}/presupuestos/` | CRUD | `409` si ya hay uno para ese mes y categoría |
| Tickets | `/api/v1/hogares/{id}/tickets/` (POST multipart) · `/tickets/{id}/reprocesar/` | GET, POST | `202` al subir: el OCR va en *background* |
| Importaciones | `/api/v1/hogares/{id}/importaciones/` (POST multipart) · `/{id}/confirmar/` | GET, POST | `202`; `409` si ya está confirmada |
| Dashboard | `/api/v1/hogares/{id}/dashboard/?mes=2026-10` | GET | con *cache* |
| Informes | `/api/v1/hogares/{id}/informes/` · `/{id}/descargar/` | GET, POST | PDF en *background* |
| Notificaciones | `/api/v1/notificaciones/` · `/{id}/leer/` · `ws/notificaciones/` | GET, POST | aviso por WebSocket |

**Tests** (con las *factories* del módulo 31; `APIClient.force_authenticate` se salta la *authentication*):

```python
"""Ejercicio del módulo 32: primeros endpoints de DRF y el servicio devolver()."""

from datetime import timedelta
from decimal import Decimal

import pytest
import time_machine
from django.contrib.auth.models import Group
from django.utils import timezone
from rest_framework.test import APIClient

from catalogo.models import Ejemplar
from catalogo.tests.factories import EjemplarFactory, LibroFactory
from prestamos.models import Multa, Prestamo
from prestamos.services import PrestamoYaDevuelto, devolver
from prestamos.tasks import calcular_multas
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return APIClient()


# ── 2. Estadísticas públicas ──
@pytest.mark.parametrize("url", ["/api/v1/estadisticas/", "/api/v1/estadisticas-cbv/"])
def test_estadisticas_publicas(api, url):
    libro = LibroFactory()
    EjemplarFactory(libro=libro)
    EjemplarFactory(libro=libro)  # dos disponibles del mismo libro cuentan una vez
    EjemplarFactory(estado=Ejemplar.Estado.PRESTADO)
    r = api.get(url)
    assert r.status_code == 200
    assert r.json() == {"libros": 2, "con_ejemplares_disponibles": 1}


def test_version_desconocida_da_404(api):
    assert api.get("/api/v9/estadisticas/").status_code == 404
    assert api.post("/api/v1/estadisticas/").status_code == 405  # @api_view(["GET"])


# ── 3. Devolver ──
def test_devolver_en_plazo(api):
    prestamo = PrestamoFactory()
    api.force_authenticate(prestamo.socio)
    r = api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    assert r.status_code == 200
    assert r.json() == {"id": prestamo.pk, "estado": "devuelto", "multa": None}
    prestamo.ejemplar.refresh_from_db()
    assert prestamo.ejemplar.estado == Ejemplar.Estado.DISPONIBLE

    r = api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    assert r.status_code == 409 and r.json() == {"detail": "El préstamo ya estaba devuelto."}


def test_devolver_tarde_genera_multa_como_cadena(api):
    prestamo = PrestamoFactory(fecha_limite=timezone.now() - timedelta(days=3, hours=2))
    api.force_authenticate(prestamo.socio)
    r = api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    assert r.json()["multa"] == "1.50"  # 3 días × 0,50 €, como cadena


def test_misma_multa_que_la_tarea_nocturna():
    limite = timezone.now() - timedelta(days=2, hours=5)
    prestamo = PrestamoFactory(fecha_limite=limite)
    calcular_multas()  # la tarea de la noche ya creó la multa…
    with time_machine.travel(timezone.now() + timedelta(days=1), tick=False):
        devolver(prestamo)  # …y al devolver un día después se actualiza, no se duplica
    assert Multa.objects.get(prestamo=prestamo).importe_base == Decimal("1.50")


def test_ajeno_da_404_y_bibliotecario_puede(api):
    prestamo = PrestamoFactory()
    api.force_authenticate(UsuarioFactory())
    assert api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/").status_code == 404

    bibliotecaria = UsuarioFactory()
    bibliotecaria.groups.add(Group.objects.get(name="bibliotecarios"))
    api.force_authenticate(bibliotecaria)
    assert api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/").status_code == 200


def test_anonimo_recibe_403_con_solo_sesion(api):
    prestamo = PrestamoFactory()
    r = api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/")
    assert r.status_code == 403  # sin WWW-Authenticate no hay 401 (cambia con JWT, módulo 35)
    assert Prestamo.objects.get().estado == Prestamo.Estado.ACTIVO


def test_servicio_rechaza_doble_devolucion():
    prestamo = devolver(PrestamoFactory())
    with pytest.raises(PrestamoYaDevuelto):
        devolver(prestamo)
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué aporta DRF sobre una *view* de Django que devuelve `JsonResponse`?
2. ¿Diferencia entre `PUT` y `PATCH`? ¿Qué código devuelve un `DELETE` correcto?
3. ¿401 o 403? ¿Y cuándo 404 en vez de 403?
4. ¿Qué hace `APIView.dispatch` además del `dispatch` de Django?
5. ¿Dónde pondrías la lógica de "devolver un préstamo" y por qué no en la *view*?
6. ¿Cómo versionarías una API (*versioning*) y cómo la evolucionarías sin romper clientes?
