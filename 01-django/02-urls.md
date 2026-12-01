# 02 · URLs

> **Objetivo:** dominar el *URL routing* de Django: `path` y `re_path`, *path converters* (incluidos los propios), `include`, *namespaces*, `reverse` y *redirects*.
>
> **Documentación oficial:** [URL dispatcher](https://docs.djangoproject.com/en/6.1/topics/http/urls/) · [`django.urls` functions](https://docs.djangoproject.com/en/6.1/ref/urls/) · [`reverse()`](https://docs.djangoproject.com/en/6.1/ref/urlresolvers/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está la idea de cómo Django pasa de una URL a tu código y de tu código a una URL. El resto del módulo es el detalle.

### El problema, con un ejemplo que ya conoces

La biblioteca tiene una página por libro: `/catalogo/libros/7/`. Sin un sistema de URLs decente, pasa esto:

1. **El enlace está escrito a mano en quince sitios**: *templates*, redirecciones, emails de recordatorio, el JSON de la API. Un día cambias `catalogo/` por `biblioteca/` y **media aplicación apunta a páginas que ya no existen**, sin ningún error que te avise.
2. **`/catalogo/libros/abc/` revienta con un 500**, porque tu código hace `int("abc")`. Y aunque no reviente, el `7` te llega como el texto `"7"`: comparar con un `int` falla en silencio.
3. Añades `/catalogo/libros/nuevos/` y **muestra "libro no encontrado"**: otra ruta más genérica, escrita antes, se ha quedado con la URL.

Cada problema tiene su pieza: los **nombres de URL** con `reverse` (1), los ***path converters*** (2) y entender que **gana el primer *pattern* que encaja** (3). `include` y los *namespaces* hacen que cada *app* tenga sus URLs sin pisarse con las demás.

### La idea en una imagen

![Cómo resuelve Django /catalogo/libros/7/](img/02-resolver.svg)

- Django recorre `urlpatterns` **en orden** y se queda con el **primer** *pattern* que encaja con la ruta completa. Si ninguno encaja, 404.
- **`include()`** quita el prefijo que ya ha encajado (`catalogo/`) y sigue buscando en el `urls.py` de la *app*. Así cada *app* define sus rutas sin saber dónde la "montarán".
- Un ***path converter*** (`<int:pk>`) hace dos cosas: **filtra** (`abc` no encaja con `int`: 404, no 500) y **convierte** (la *view* recibe `pk=7`, un `int`).
- Cada ruta tiene un **nombre** (`name="detalle_libro"`) y cada *app* un ***namespace*** (`app_name = "catalogo"`): `"catalogo:detalle_libro"` es la dirección "postal" de la *view*, independiente de cómo sea la URL.

Y el mismo mapa sirve en sentido contrario:

![resolve y reverse: el mismo urls.py en las dos direcciones](img/02-reverse.svg)

Piénsalo como **la agenda del móvil**. No te sabes los teléfonos: llamas a "Mamá". Si ella cambia de número, lo actualizas una vez en la agenda y todas tus llamadas siguen funcionando. `urls.py` es la agenda; `reverse("catalogo:detalle_libro", ...)` es llamar por el nombre.

| | `path` + *converter* | `re_path` |
|---|---|---|
| Sintaxis | `"libros/<int:pk>/"` | `r"^libros/(?P<pk>[0-9]+)/$"` |
| *Type* que recibe la *view* | El del *converter* (`int`, `UUID`…) | Siempre `str` |
| Cuándo | Casi siempre | Casos raros que un *converter* propio no cubre |

### Pruébalo: el *URL resolver* sin servidor

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/02-rutas/`, fuera de la biblioteca. Crea ahí `rutas.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python rutas.py
```

```python
# rutas.py
import django
from django.conf import settings
from django.http import HttpResponse
from django.urls import Resolver404, include, path, resolve, reverse

settings.configure(ROOT_URLCONF=__name__)
django.setup()


def detalle(request, pk): return HttpResponse()
def por_slug(request, slug): return HttpResponse()
def nuevos(request): return HttpResponse()


catalogo = [                                        # lo que sería catalogo/urls.py
    path("libros/<int:pk>/", detalle, name="detalle_libro"),
    path("libros/<slug:slug>/", por_slug, name="por_slug"),
    path("libros/nuevos/", nuevos, name="nuevos"),  # ¿se alcanza alguna vez?
]
urlpatterns = [path("catalogo/", include((catalogo, "catalogo")))]  # config/urls.py; la tupla, en §5

for url in ["/catalogo/libros/7/", "/catalogo/libros/dune/", "/catalogo/libros/nuevos/", "/catalogo/autores/"]:
    try:
        m = resolve(url)                            # lo que hace Django con cada request
        print(f"{url:26} → {m.view_name:18} {m.kwargs}")
    except Resolver404:
        print(f"{url:26} → 404")

print(reverse("catalogo:detalle_libro", kwargs={"pk": 7}))   # y al revés: nombre → URL
```

```text
/catalogo/libros/7/        → catalogo:detalle_libro {'pk': 7}
/catalogo/libros/dune/     → catalogo:por_slug  {'slug': 'dune'}
/catalogo/libros/nuevos/   → catalogo:por_slug  {'slug': 'nuevos'}
/catalogo/autores/         → 404
/catalogo/libros/7/
```

Lo que tienes que ver:

- **`{'pk': 7}` sin comillas**: el *converter* `int` ya entregó un número. Y `dune` no encajó con `int`, así que Django siguió probando y lo atrapó el *pattern* de `slug`.
- **`nuevos` lo atrapa `por_slug`**: la ruta concreta está detrás de una genérica que también encaja. Mueve `"libros/nuevos/"` a la primera línea y vuelve a ejecutar: ahora va a `catalogo:nuevos`.
- **`reverse` genera la URL a partir del nombre.** Cambia `"catalogo/"` por `"biblioteca/"` en `urlpatterns`: el `reverse` devuelve `/biblioteca/libros/7/` sin tocar nada más.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Orden de `urlpatterns` | Decide qué *view* atiende cada ruta | Una ruta genérica se come a la concreta: la *view* equivocada, sin error |
| *Path converter* (`<int:pk>`) | Filtra y convierte el parámetro | `int("abc")` en tu *view*: 500; o comparas `"7"` con `7` |
| *Converter* propio (`<isbn:isbn>`) | Reutilizar una regla (ISBN, año) en muchas rutas | La misma *regex* copiada en cada `re_path`, y el valor siempre como `str` |
| `include()` | Cada *app* define sus rutas; el *project* decide el prefijo | Un `config/urls.py` gigante que conoce todas las *views* |
| `app_name` (*namespace*) | Dos *apps* pueden tener una ruta `detalle` | Los nombres chocan y `reverse` devuelve la de otra *app* |
| `name=` + `reverse` / `{% url %}` | Escribir cada URL una sola vez | Enlaces rotos al cambiar una ruta |
| `reverse_lazy` | `reverse` en un atributo de clase (`success_url`) | `ImproperlyConfigured` al importar: las URLs aún no están cargadas |
| `redirect()` y 301/302/307 | Mandar al navegador a otra URL (tras un `POST`, una URL antigua) | El usuario recarga y reenvía el formulario |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca, `catalogo/urls.py` y `catalogo/converters.py`**: los *converters* `isbn` y `anio` de este módulo, con las rutas concretas (`libros/nuevo/`, `libros/buscar/`) **antes** de `libros/<int:pk>/`, por claridad: `nuevo` no encajaría con `int`, pero sí con `<slug:…>` o `<str:…>`.
- **Gastos, `config/urls.py`** (módulo 73): `path("api/<str:version>/", include("config.api_urls"))`: la versión de la API es un parámetro más de la URL, y `config/api_urls.py` hace `include` de las URLs de cada *app*.
- **Gastos, `finanzas/api/urls.py`** (módulos 73 y 77): las rutas de un hogar cuelgan de `hogares/<int:hogar_pk>/…`, como `hogares/<int:hogar_pk>/dashboard/`. El resto las genera un *router* de DRF (módulo 34).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tienes <code>path("libros/&lt;str:slug&gt;/", ...)</code> y debajo <code>path("libros/nuevos/", ...)</code>. ¿Qué <i>view</i> atiende <code>/libros/nuevos/</code>? ¿Cómo lo arreglas?</summary>

La de `slug`, con `slug="nuevos"`: gana el primer *pattern* que encaja. Se arregla poniendo los *patterns* concretos antes que los genéricos.
</details>

<details>
<summary>2. ¿Qué devuelve Django para <code>/libros/abc/</code> si la ruta es <code>libros/&lt;int:pk&gt;/</code>? ¿Y si fuera <code>libros/&lt;pk&gt;/</code> con <code>int(pk)</code> dentro de la <i>view</i>?</summary>

Con `<int:pk>`, un 404: `abc` no encaja y Django sigue buscando. Con `<pk>` (un `str`), la ruta encaja, la *view* hace `int("abc")` y lanza `ValueError`: un 500.
</details>

<details>
<summary>3. ¿Por qué <code>success_url = reverse("catalogo:lista_libros")</code> en una CBV falla y con <code>reverse_lazy</code> no?</summary>

Un atributo de clase se evalúa **al importar** el módulo, y en ese momento las URLs aún no están cargadas (incluso puede haber una importación circular con `urls.py`). `reverse_lazy` devuelve un objeto *lazy* que calcula la URL la primera vez que se usa, cuando ya está todo cargado.
</details>

<details>
<summary>4. Después de procesar un <code>POST</code> con éxito, ¿por qué se responde con un <code>redirect</code> y no con la página directamente?</summary>

Por el *pattern* *Post/Redirect/Get*: si respondes con la página, al recargar el navegador repite el `POST` (y se crearía otro préstamo). Con un 302 a una URL `GET`, recargar solo repite el `GET`.
</details>

> **Ahora sí, el detalle.** Cómo resuelve Django una URL (§1), `path` y los *converters* (§2), *converters* propios (§3), `re_path` (§4), `include` y *namespaces* (§5), `reverse` y `get_absolute_url` (§6), redirecciones (§7) y los *status codes* de error (§8). Antes, crea los *models* mínimos de la sección siguiente.

---

## 🏗️ En tu biblioteca

> El Pruébalo de arriba era un laboratorio aparte. **Desde aquí, lo que escribes va en tu proyecto:** `biblioteca/backend/`, con la terminal de VS Code dentro del contenedor (`cd /workspace/backend`). Este módulo da a `catalogo` sus primeros *models* y sus URLs, con dos *converters* propios.
>
> **Qué copiar y qué no.** Los bloques de código que empiezan con su ruta (`# catalogo/views.py`) van a ese archivo de tu biblioteca. Si la ruta dice *provisional* u *opcional*, es para probarlo y puedes quitarlo después. Los bloques sin ruta son ejemplos para entender la idea: no los copies.

| Paso | Qué haces | Archivos | Dónde |
|---|---|---|---|
| 1 | *Models* mínimos `Autor` y `Libro`, con su *migration* y el admin | `catalogo/models.py`, `catalogo/admin.py` | «Antes de empezar» |
| 2 | Las rutas de `catalogo`, con `app_name` | `catalogo/urls.py` | §2 |
| 3 | Los *converters* `isbn` y `anio` | `catalogo/converters.py`; rutas en `catalogo/urls.py` | §3 |
| 4 | Colgar `catalogo` de la raíz con `include` | `config/urls.py` | §5 |
| 5 | Las *views* de las rutas, de momento con `return HttpResponse("ok")` (las de verdad llegan en el 03) | `catalogo/views.py` | 🏋️ Ejercicio, punto 1 |
| 6 | La redirección `/libros/` → lista | `config/urls.py` | 🏋️ Ejercicio, punto 3 |

**Al terminar, comprueba:**

```bash
uv run python manage.py check
uv run python manage.py runserver 0.0.0.0:8000
# http://localhost:8000/catalogo/libros/       → ok
# http://localhost:8000/libros/                → redirige a /catalogo/libros/
# http://localhost:8000/catalogo/libros/isbn/9788497593793/ → ok
```

> **Si te pierdes:** el código de referencia está en `code_base/1.biblioteca-practica/backend/`. Los módulos 01-05 comparten su primer *commit* (`git log` → «hasta 05»): ahí ves cómo queda todo al terminar el 05.

---

## Antes de empezar: *models* mínimos para practicar

Para tener datos en los módulos de *views*, crea estos *models* ahora. Los explicaremos a fondo en el módulo 06.

```python
# catalogo/models.py
from django.db import models

class Autor(models.Model):
    nombre = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)

    def __str__(self):
        return self.nombre

class Libro(models.Model):
    titulo = models.CharField(max_length=300)
    isbn = models.CharField(max_length=13, unique=True)
    autor = models.ForeignKey(Autor, on_delete=models.PROTECT, related_name="libros")
    publicado = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.titulo
```

```python
# catalogo/admin.py
from django.contrib import admin
from .models import Autor, Libro

admin.site.register(Autor)
admin.site.register(Libro)
```

```bash
uv run python manage.py makemigrations catalogo
uv run python manage.py migrate
```

Crea unos cuantos autores y libros desde `/admin/`.

---

## 1. Cómo resuelve Django una URL

1. Toma `ROOT_URLCONF` (`config.urls`) y recorre `urlpatterns` **en orden**.
2. Se queda con el **primer** *pattern* que encaja con la ruta (sin el dominio ni la *query string*).
3. Llama a la *view* con `request` y los parámetros capturados como argumentos con nombre (*keyword arguments*).
4. Si ninguno encaja, devuelve 404.

> ⚠️ **El orden importa.** Un *pattern* genérico antes que uno concreto se "come" la ruta:
> ```python
> path("libros/<str:slug>/", detalle),
> path("libros/nuevos/", nuevos),       # nunca se alcanza: "nuevos" encaja como slug
> ```
> Pon siempre los *patterns* concretos primero.

---

## 2. `path` y los *converters*

Para que el proyecto arranque mientras lees, crea en `catalogo/views.py` las *views* que nombran estas rutas con `return HttpResponse("ok")` (como pide el ejercicio): sin ellas, `runserver` cae con `AttributeError`. El módulo 03 las rellena.

```python
# catalogo/urls.py
from django.urls import path

from . import views

app_name = "catalogo"      # namespace de la app (sección 5)

urlpatterns = [
    path("libros/", views.lista_libros, name="lista_libros"),
    path("libros/<int:pk>/", views.detalle_libro, name="detalle_libro"),
    path("autores/<slug:slug>/", views.detalle_autor, name="detalle_autor"),
]
```

*Converters* incluidos:

| *Converter* | Encaja con | *Type* que recibe la *view* |
|---|---|---|
| `str` (por defecto) | cualquier cosa sin `/` | `str` |
| `int` | `0` o entero positivo | `int` |
| `slug` | letras, números, `-` y `_` | `str` |
| `uuid` | un UUID (*Universally Unique Identifier*) | `uuid.UUID` |
| `path` | cualquier cosa, incluida `/` | `str` |

```python
def detalle_libro(request, pk: int):   # pk ya llega como int
    ...
```

## 3. *Converters* propios

Útiles cuando un tipo de parámetro se repite. Un *converter* es una clase con `regex`, `to_python` y `to_url`:

```python
# catalogo/converters.py
class ISBNConverter:
    regex = r"\d{13}"

    def to_python(self, value: str) -> str:
        return value

    def to_url(self, value: str) -> str:
        return value.replace("-", "")


class AnioConverter:
    regex = r"\d{4}"

    def to_python(self, value: str) -> int:
        anio = int(value)
        if not 1450 <= anio <= 2100:
            raise ValueError   # ValueError = "no encaja" → Django prueba el siguiente patrón
        return anio

    def to_url(self, value: int) -> str:
        return f"{value:04d}"
```

```python
# catalogo/urls.py
from django.urls import path, register_converter

from . import converters, views

register_converter(converters.ISBNConverter, "isbn")
register_converter(converters.AnioConverter, "anio")

urlpatterns = [
    path("libros/isbn/<isbn:isbn>/", views.libro_por_isbn, name="libro_por_isbn"),
    path("libros/anio/<anio:anio>/", views.libros_por_anio, name="libros_por_anio"),
    # ...
]
```

Cada pieza actúa en un sentido distinto:

| Pieza | Cuándo se usa | Si no encaja |
|---|---|---|
| `regex` | Al resolver una URL que llega: qué texto acepta el parámetro | Django prueba el siguiente patrón |
| `to_python` | Al resolver: convierte el texto de la URL en lo que recibe la *view* | `ValueError` = no encaja; si ningún patrón encaja, 404 |
| `to_url` | Al construir una URL con `reverse` o `{% url %}` (§6): convierte el valor en texto | `ValueError` = `NoReverseMatch` |

Con datos:

```python
# /catalogo/libros/anio/1965/  → libros_por_anio(request, anio=1965)   (un int, no "1965")
# /catalogo/libros/anio/3000/  → 404: to_python lanza ValueError
reverse("catalogo:libro_por_isbn", kwargs={"isbn": "978-84-9759-379-3"})
# '/catalogo/libros/isbn/9788497593793/'   ← to_url quitó los guiones
```

## 4. `re_path`: *regular expressions*

Para casos que los *converters* no cubren. Usa grupos con nombre (*named groups*):

```python
from django.urls import re_path

re_path(r"^archivo/(?P<anio>[0-9]{4})/(?P<mes>0[1-9]|1[0-2])/$", views.archivo, name="archivo")
```

> Los valores capturados por `re_path` llegan siempre como `str`. Hoy casi siempre se prefiere `path` + *converter* propio, que es más legible y da el *type* correcto.

---

## 5. `include` y *namespaces*

`include` delega una parte de la URL en otro `urls.py`:

```python
# config/urls.py
urlpatterns = [
    path("admin/", admin.site.urls),
    path("catalogo/", include("catalogo.urls")),      # usa app_name = "catalogo"
    path("prestamos/", include("prestamos.urls")),   # cuando exista prestamos/urls.py
]
```

El **namespace** (`app_name`) evita choques de nombres entre apps: dos apps pueden tener una URL llamada `detalle`, y las distingues con `catalogo:detalle` y `prestamos:detalle`.

También puedes agrupar varias rutas sin crear otro archivo. Con una lista en vez de un archivo no hay dónde escribir `app_name`, así que se pasa una tupla `(patterns, app_name)`:

```python
api_v1 = [
    path("libros/", views.api_libros, name="libros"),
    path("autores/", views.api_autores, name="autores"),
]

urlpatterns = [
    path("api/v1/", include((api_v1, "api"), namespace="v1")),
]

reverse("v1:libros")   # '/api/v1/libros/'
```

Son dos nombres distintos. `app_name` (aquí `"api"`) es el *application namespace*: qué conjunto de rutas es. `namespace=` es el *instance namespace*: cuál de sus montajes. Sirve para montar las mismas rutas dos veces: con un segundo `path("api/v2/", include((api_v1, "api"), namespace="v2"))`, `reverse("v2:libros")` da `/api/v2/libros/`.

---

## 6. `reverse`: nunca escribas URLs a mano

Si escribes `"/catalogo/libros/7/"` en el código y mañana cambias la ruta, se rompe en silencio. Con **nombres** de URL y `reverse` el código sigue funcionando:

```python
from django.urls import reverse

reverse("catalogo:detalle_libro", kwargs={"pk": 7})    # '/catalogo/libros/7/'
reverse("catalogo:lista_libros")                       # '/catalogo/libros/'
reverse("catalogo:libro_por_isbn", kwargs={"isbn": "9788497593793"})
```

- En *templates*: `{% url "catalogo:detalle_libro" pk=libro.pk %}`.
- `reverse_lazy` es la versión *lazy*. Úsala donde la URL se evalúa al importar el módulo (atributos de clase como `success_url` en las CBV), porque en ese momento las URLs aún no están cargadas.

### `get_absolute_url`

Convención de Django para "la URL canónica de un objeto":

```python
class Libro(models.Model):
    ...
    def get_absolute_url(self):
        return reverse("catalogo:detalle_libro", kwargs={"pk": self.pk})
```

La usan el admin (botón "Ver en el sitio"), `redirect(objeto)` y las *generic editing views*.

---

## 7. *Redirects*

```python
from django.shortcuts import redirect

def antiguo(request, pk):
    return redirect("catalogo:detalle_libro", pk=pk)        # por nombre de URL
    # return redirect(libro)                                # por objeto (usa get_absolute_url)
    # return redirect("https://example.com")                # URL absoluta
    # return redirect("catalogo:lista_libros", permanent=True)  # 301 en vez de 302
    # return redirect("catalogo:lista_libros", preserve_request=True)  # 307: conserva method y body
```

| Código | Significado | Cuándo |
|---|---|---|
| 301 | Permanente | La URL ha cambiado para siempre (SEO, *Search Engine Optimization*; navegadores la cachean) |
| 302 | Temporal | *Redirect* puntual (después de un POST, por ejemplo) |
| 307 / 308 | Temporal / permanente **conservando *method* y *body*** | Redirigir un POST sin convertirlo en GET |

También hay una *generic view* para *redirects* simples:

```python
from django.views.generic import RedirectView

path("catalogo/", RedirectView.as_view(pattern_name="catalogo:lista_libros", permanent=False)),
```

`RedirectView` también acepta `preserve_request=True` para usar 307/308.

---

## 8. *Status codes* y errores

```python
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404

def detalle_libro(request, pk):
    libro = get_object_or_404(Libro, pk=pk)     # lanza Http404 si no existe
    return JsonResponse({"id": libro.pk, "titulo": libro.titulo})

def libros_por_anio(request, anio):
    if not Libro.objects.filter(publicado__year=anio).exists():
        raise Http404("No hay libros de ese año")   # lo mismo, a mano
    ...
```

Puedes personalizar las *views* de error en `config/urls.py` (solo se usan con `DEBUG=False`):

```python
handler404 = "config.views.error_404"
handler500 = "config.views.error_500"
```

Y las dos *views*, en un archivo nuevo `config/views.py`. La de 404 recibe la excepción; la de 500, no:

```python
# config/views.py
from django.http import JsonResponse


def error_404(request, exception):
    return JsonResponse({"error": "no encontrado"}, status=404)


def error_500(request):
    return JsonResponse({"error": "error del servidor"}, status=500)
```

Para una API que consume Angular, lo habitual es que los errores salgan en JSON. DRF lo hace por ti (módulo 38).

---

## ❌ Errores típicos

- URLs escritas a mano en el código en vez de `reverse`.
- `reverse` en un atributo de clase (falla al importar): usa `reverse_lazy`.
- *Patterns* genéricos antes que los concretos.
- Olvidar la barra final: por defecto, `APPEND_SLASH=True` redirige `/libros` a `/libros/`. Con un `POST` (o `PUT`, `PATCH`, `DELETE`) a `/libros`, en `DEBUG=True` Django lanza `RuntimeError` para que lo veas; en producción responde `301` a `/libros/`, y el navegador repite un `POST` como `GET` **sin el cuerpo**: los datos se pierden sin ningún error. Sé consistente: barra final siempre.
- Olvidar `app_name` y tener nombres repetidos entre apps.

---

## 🏋️ Ejercicio

1. Crea `catalogo/urls.py` con `app_name = "catalogo"` y estas rutas (las *views* pueden devolver de momento `HttpResponse("ok")`):
   - `libros/` → lista.
   - `libros/<int:pk>/` → detalle.
   - `libros/isbn/<isbn:isbn>/` → con el *converter* propio.
   - `autores/<slug:slug>/` → detalle de autor.
   - `libros/anio/<anio:anio>/` → libros de un año.
2. En `uv run python manage.py shell`, comprueba que `reverse` genera cada URL.
3. Haz que `/libros/` (sin `catalogo/`) redirija temporalmente a la lista.

<details>
<summary>Solución</summary>

```python
# catalogo/urls.py
from django.urls import path, register_converter

from . import converters, views

register_converter(converters.ISBNConverter, "isbn")
register_converter(converters.AnioConverter, "anio")

app_name = "catalogo"

urlpatterns = [
    path("libros/", views.lista_libros, name="lista_libros"),
    path("libros/isbn/<isbn:isbn>/", views.libro_por_isbn, name="libro_por_isbn"),
    path("libros/anio/<anio:anio>/", views.libros_por_anio, name="libros_por_anio"),
    path("libros/<int:pk>/", views.detalle_libro, name="detalle_libro"),
    path("autores/<slug:slug>/", views.detalle_autor, name="detalle_autor"),
]
```

```python
# config/urls.py
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("catalogo/", include("catalogo.urls")),
    path("libros/", RedirectView.as_view(pattern_name="catalogo:lista_libros")),
]
```

```python
>>> from django.urls import reverse
>>> reverse("catalogo:libros_por_anio", kwargs={"anio": 1965})
'/catalogo/libros/anio/1965/'
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo decide Django qué *view* atiende una *request*?
2. ¿Para qué sirve el *namespace* de una app?
3. ¿Diferencia entre `reverse` y `reverse_lazy`?
4. ¿Cuándo usarías un *converter* propio en vez de `re_path`?
5. ¿Diferencia entre un *redirect* 302 y uno 307?
