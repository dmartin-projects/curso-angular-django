# 03 · *Function-based views* (FBV)

> **Objetivo:** dominar las *views* como funciones: el objeto `HttpRequest`, los tipos de *response*, los *decorators* de *views* y saber cuándo una FBV (*Function-Based View*) es la mejor elección.
>
> **Documentación oficial:** [Writing views](https://docs.djangoproject.com/en/6.1/topics/http/views/) · [Request y response](https://docs.djangoproject.com/en/6.1/ref/request-response/) · [View decorators](https://docs.djangoproject.com/en/6.1/topics/http/decorators/) · [Shortcuts](https://docs.djangoproject.com/en/6.1/topics/http/shortcuts/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está qué recibe una *view*, qué devuelve y qué piezas la protegen. El resto del módulo es el detalle.

### El problema, con un ejemplo que ya conoces

Angular quiere cambiar el título de un libro: manda `PATCH /catalogo/libros/7/` con un JSON. Escribes la *view* más ingenua posible:

```python
def detalle_libro(request, pk):
    libro = Libro.objects.get(pk=pk)
    libro.titulo = request.POST["titulo"]
    libro.save()
    return HttpResponse("ok")
```

Y falla de tres maneras:

1. **`request.POST` está vacío**: el JSON no está ahí, está en `request.body`. `KeyError` y un 500.
2. **Si el libro 99 no existe**, `get()` lanza `DoesNotExist`: otro 500, cuando lo correcto es un 404.
3. **Acepta cualquier método**: un `GET` (un enlace, un *crawler*, la precarga del navegador) también modifica datos. Y no comprueba quién eres.

Las piezas de este módulo resuelven cada una: saber **dónde vive cada dato en `HttpRequest`** (1), los **atajos** como `get_object_or_404` (2) y los ***decorators*** de *views* como `@require_http_methods` y `@login_required` (3). Y devolver una `JsonResponse` con el ***status code*** correcto, no un `"ok"` en texto.

### La idea en una imagen

![De la request HTTP al objeto HttpRequest](img/03-request.svg)

- Una ***view*** es **un *callable* que recibe un `HttpRequest` y devuelve un `HttpResponse`**. Una FBV (*function-based view*) es la forma más directa: una función.
- El `HttpRequest` es la *request* HTTP **ya troceada**: el método, la *query string* (`request.GET`), las *headers*, las *cookies*, el cuerpo (`request.body`) y lo que han añadido los *middlewares* (`request.user`, `request.session`).
- **El cuerpo va a un sitio u otro según su formato**: un formulario HTML rellena `request.POST`; el JSON de Angular solo está en `request.body`. `request.GET` y `request.POST` no tienen que ver con el método HTTP, sino con **de dónde salen los datos** (URL o cuerpo de formulario).

Y alrededor de tu código, las capas que contestan antes que él:

![Los decorators y los atajos pueden responder antes que tu lógica](img/03-capas.svg)

Piénsalo como **una ventanilla de un ayuntamiento**. Antes de atenderte, el vigilante comprueba que tienes cita (`@login_required`) y que vienes a la ventanilla correcta (`@require_http_methods`). Ya en la ventanilla, el funcionario busca tu expediente (`get_object_or_404`) y comprueba que el impreso está bien rellenado (`json.loads`). Solo entonces hace el trámite. Cada paso puede mandarte a casa con un "no" distinto.

| | FBV | CBV (módulo 04) |
|---|---|---|
| Qué es | Una función | Una clase con un método por verbo HTTP (`get`, `post`…) |
| Varios métodos | `if request.method == …` | `def get()`, `def patch()`… |
| Reutilizar comportamiento | *Decorators* | *Mixins* y herencia |
| Brilla en | Acciones concretas: *health check*, *webhook*, "marcar como devuelto" | CRUD (*Create, Read, Update, Delete*) repetitivo |

### Pruébalo: una FBV que responde bien

Las primeras líneas solo montan "Django en un archivo" con un *model* en una base de datos en memoria; lo interesante es `detalle_libro` y lo que imprime.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/03-fbv/`, fuera de la biblioteca. Crea ahí `fbv.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python fbv.py
```

```python
# fbv.py
import json

import django
from django.conf import settings

settings.configure(
    SECRET_KEY="demo", ROOT_URLCONF=__name__, ALLOWED_HOSTS=["testserver"],
    INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import connection, models  # noqa: E402
from django.http import JsonResponse  # noqa: E402
from django.shortcuts import get_object_or_404  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import path  # noqa: E402
from django.views.decorators.http import require_http_methods  # noqa: E402


class Libro(models.Model):
    titulo = models.CharField(max_length=200)

    class Meta:
        app_label = "demo"


@require_http_methods(["GET", "PATCH"])          # otro método → 405, sin entrar
def detalle_libro(request, pk):                  # pk ya es int (converter)
    libro = get_object_or_404(Libro, pk=pk)      # no existe → 404, no 500
    if request.method == "PATCH":
        print(f"   request.POST={dict(request.POST)}  request.body={request.body}")
        libro.titulo = json.loads(request.body)["titulo"]
        libro.save()
    return JsonResponse({"id": libro.pk, "titulo": libro.titulo})


urlpatterns = [path("libros/<int:pk>/", detalle_libro)]

with connection.schema_editor() as editor:      # crea la tabla (en un proyecto: migrate)
    editor.create_model(Libro)
Libro.objects.create(titulo="Dune")

c = Client()
for metodo, url, datos in [("get", "/libros/1/", None), ("patch", "/libros/1/", {"titulo": "Dune (2026)"}),
                           ("get", "/libros/99/", None), ("delete", "/libros/1/", None)]:
    extra = {"data": json.dumps(datos), "content_type": "application/json"} if datos else {}
    r = getattr(c, metodo)(url, **extra)
    cuerpo = r.json() if r["Content-Type"] == "application/json" else ""
    print(f"{metodo.upper():6} {url:11} → {r.status_code} {cuerpo}")
```

```text
GET    /libros/1/  → 200 {'id': 1, 'titulo': 'Dune'}
   request.POST={}  request.body=b'{"titulo": "Dune (2026)"}'
PATCH  /libros/1/  → 200 {'id': 1, 'titulo': 'Dune (2026)'}
GET    /libros/99/ → 404 
DELETE /libros/1/  → 405 
```

Lo que tienes que ver:

- **`request.POST={}` con un JSON en el cuerpo.** El dato está en `request.body`, en bytes. Por eso DRF inventó `request.data` (módulo 32), que mira el `Content-Type` y lo resuelve por ti.
- **404 y 405 sin una línea de código tuya.** El 404 lo lanza `get_object_or_404` (con `Libro.objects.get` sería un 500); el 405 lo devuelve el *decorator* antes de entrar en la función.
- Prueba a quitar `@require_http_methods`: el `DELETE` devuelve **200** y el libro sigue ahí. Una *view* que no limita los métodos contesta "bien" a cosas que no sabe hacer.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `request.GET` / `request.POST` / `request.body` | Leer cada dato de donde realmente viene | `request.POST` vacío con JSON; `KeyError`, 500 |
| `JsonResponse(..., status=…)` | Devolver JSON con el *status code* correcto | Angular recibe texto, o un 200 con un error dentro |
| `get_object_or_404` | "No existe" = 404 | `DoesNotExist` sin capturar = 500 |
| `@require_http_methods` / `@require_POST` | Solo los métodos que la *view* sabe atender (405 si no) | Un `GET` que borra o modifica datos |
| `@login_required` / `@permission_required` | *Authentication* y *authorization* antes de entrar | Cualquiera, incluso anónimo, ejecuta la acción |
| Orden de los *decorators* | El de arriba es la capa más externa | Comprobar el método antes que el *login*, o al revés, sin querer |
| Lógica fuera de la *view* (*models*, *services*) | La *view* solo orquesta: lee, llama, responde | *Views* de 200 líneas imposibles de testear o reutilizar |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca, `catalogo/views.py`**: `lista_libros` y `detalle_libro` son exactamente las FBV de este módulo. `detalle_libro` deja leer a cualquiera, pero para `PATCH` y `DELETE` comprueba `catalogo.change_libro` / `catalogo.delete_libro` (§5), y `crear_libro` (módulo 05) lleva `@permission_required("catalogo.add_libro", raise_exception=True)` encima de `@require_POST`. Toda *view* que crea o cambia datos declara quién puede usarla, porque **un control de acceso olvidado es un agujero**: la *view* funciona igual de bien para un anónimo.
- **Gastos, `core/views.py`** (módulo 71): `health_live` y `health_ready` son FBV puras. Una comprueba que el proceso responde; la otra, que llegan la base de datos y la *cache* (503 si no). Es el caso típico de "una acción concreta que no es CRUD".
- El resto de la API de Gastos usa *views* de DRF (módulos 34 y 73), que son CBV: lo que aprendes aquí (*request*, *status codes*, capas que contestan antes) sigue siendo lo mismo por debajo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Angular manda un <code>POST</code> con <code>Content-Type: application/json</code>. ¿Qué hay en <code>request.POST</code>?</summary>

Nada: un `QueryDict` vacío. `request.POST` solo se rellena con cuerpos de formulario (`application/x-www-form-urlencoded` o `multipart/form-data`). El JSON está en `request.body` y hay que hacer `json.loads(request.body)`.
</details>

<details>
<summary>2. ¿Qué devuelve tu <i>view</i> si haces <code>Libro.objects.get(pk=99)</code> y no existe? ¿Y con <code>get_object_or_404</code>?</summary>

Con `get()`, la excepción `Libro.DoesNotExist` sube sin capturar: 500. `get_object_or_404` la captura y lanza `Http404`, que Django convierte en un 404.
</details>

<details>
<summary>3. Apilas <code>@login_required</code> encima de <code>@require_POST</code>. Un anónimo hace un <code>GET</code>. ¿Qué recibe, 302 o 405?</summary>

302 al *login*. Los *decorators* se aplican de abajo arriba, así que el de arriba es la capa más externa y se ejecuta primero: `@login_required` lo para antes de que `@require_POST` mire el método.
</details>

<details>
<summary>4. ¿Por qué no deberías poner un borrado en una <i>view</i> que acepta <code>GET</code>?</summary>

Porque `GET` debe ser un método seguro (*safe*): no cambia nada. Los navegadores precargan enlaces, los *crawlers* los siguen y los *proxies* los cachean. Un `GET` que borra se dispara sin que nadie lo pida. Además, la protección CSRF de Django solo se aplica a los métodos no seguros (`POST`, `PUT`, `PATCH`, `DELETE`).
</details>

> **Ahora sí, el detalle.** Qué es una *view* (§1), el `HttpRequest` campo a campo (§2), los tipos de *response* (§3), una FBV completa con filtros y *pagination* (§4), varios métodos en una FBV (§5), los *decorators* de *views* (§6), los atajos (§7), las *views* `async` (§8) y cuándo elegir FBV (§9).

---

## 🏗️ En tu biblioteca

> El Pruébalo de arriba era un laboratorio aparte. **Desde aquí, lo que escribes va en tu proyecto:** `biblioteca/backend/`, con la terminal de VS Code dentro del contenedor (`cd /workspace/backend`). Este módulo cambia los `HttpResponse("ok")` del 02 por *views* de verdad que devuelven JSON, y añade un *health check*.
>
> **Qué copiar y qué no.** Los bloques de código que empiezan con su ruta (`# catalogo/views.py`) van a ese archivo de tu biblioteca. Si la ruta dice *provisional* u *opcional*, es para probarlo y puedes quitarlo después. Los bloques sin ruta son ejemplos para entender la idea: no los copies.

| Paso | Qué haces | Archivos | Dónde |
|---|---|---|---|
| 1 | `lista_libros` con filtros y *pagination*, y `libro_a_dict` | `catalogo/views.py` | §4 |
| 2 | `detalle_libro` con `GET`, `PATCH` y `DELETE`, y sus *permissions* | `catalogo/views.py` | §5 |
| 3 | `detalle_autor` | `catalogo/views.py` | 🏋️ Ejercicio |
| 4 | `libro_por_isbn` y `libros_por_anio`, las *views* de las rutas con *converter* del 02 | `catalogo/views.py` | aquí debajo |
| 5 | `health`, que comprueba la base de datos | `config/views.py`; ruta en `config/urls.py` | 🏋️ Ejercicio |
| 6 | El *test* de las *views* | `catalogo/tests/__init__.py`, `catalogo/tests/test_vistas_fbv.py`; borras `catalogo/tests.py` | 🏋️ Ejercicio |

El paso 4 no tiene apartado propio: es aplicar `libro_a_dict` (§4) a las dos rutas con *converter* del módulo 02.

```python
# catalogo/views.py (añadido: sustituye a los dos HttpResponse("ok") del módulo 02)
@require_GET
def libro_por_isbn(request, isbn):
    return JsonResponse(libro_a_dict(get_object_or_404(Libro, isbn=isbn)))


@require_GET
def libros_por_anio(request, anio):
    libros = Libro.objects.select_related("autor").filter(publicado__year=anio)
    return JsonResponse([libro_a_dict(libro) for libro in libros], safe=False)   # safe=False: la respuesta es una lista
```

**Al terminar, comprueba:**

```bash
uv run pytest catalogo/tests/test_vistas_fbv.py   # todos en verde
curl -s localhost:8000/catalogo/libros/ | head   # JSON con la lista
curl -s localhost:8000/health/                    # {"status": "ok"}
```

> **Si te pierdes:** el código de referencia está en `code_base/1.biblioteca-practica/backend/`. Los módulos 01-05 comparten su primer *commit* (`git log` → «hasta 05»): ahí ves cómo queda todo al terminar el 05.

---

## 1. Qué es una *view*

> Una *view* es un *callable* que recibe un `HttpRequest` y devuelve un `HttpResponse`.

Eso es todo. Una FBV lo cumple de la forma más directa:

```python
from django.http import HttpResponse

def hola(request):
    return HttpResponse("Hola")
```

---

## 2. El objeto `HttpRequest`

| Atributo / método | Contenido |
|---|---|
| `request.method` | `"GET"`, `"POST"`, `"PUT"`… |
| `request.GET` | *Query string* como `QueryDict` (`?page=2&q=dune`) |
| `request.POST` | Cuerpo de *forms* HTML (`application/x-www-form-urlencoded` o `multipart/form-data`) |
| `request.body` | Cuerpo (*body*) crudo en bytes (para JSON) |
| `request.FILES` | Archivos subidos |
| `request.headers` | *Headers*, sin distinguir mayúsculas: `request.headers["Authorization"]` |
| `request.COOKIES` | Cookies |
| `request.user` | Usuario autenticado o `AnonymousUser` (lo pone `AuthenticationMiddleware`) |
| `request.session` | *Session* (lo pone `SessionMiddleware`) |
| `request.path`, `request.get_full_path()` | Ruta, con o sin *query string* |
| `request.build_absolute_uri(ruta)` | URL absoluta (para emails, enlaces externos) |
| `request.content_type` | Tipo MIME (*Multipurpose Internet Mail Extensions*) del cuerpo |

### `QueryDict`: claves repetidas

```python
# GET /catalogo/libros/?genero=novela&genero=ensayo&page=2
request.GET.get("page", "1")          # '2'  (siempre str)
request.GET.getlist("genero")         # ['novela', 'ensayo']
request.GET.get("genero")             # 'ensayo' (el último)
```

> ⚠️ `request.POST` **no** contiene JSON. Si Angular envía `Content-Type: application/json`, el cuerpo está en `request.body` y hay que hacer `json.loads(request.body)`. DRF lo resuelve automáticamente con `request.data`.

---

## 3. Tipos de *response*

```python
from django.http import (
    FileResponse, HttpResponse, HttpResponseNotAllowed,
    JsonResponse, StreamingHttpResponse,
)

HttpResponse("texto", content_type="text/plain", status=200)
JsonResponse({"ok": True})                       # serializa a JSON
JsonResponse([1, 2, 3], safe=False)              # por defecto solo acepta un dict; con safe=False, cualquier cosa serializable
JsonResponse({"error": "no encontrado"}, status=404)
FileResponse(open(ruta, "rb"), as_attachment=True, filename="portada.jpg")  # módulo 20
StreamingHttpResponse(generador(), content_type="text/csv")                  # módulo 20
```

Puedes modificar la *response* antes de devolverla:

```python
respuesta = JsonResponse(datos)
respuesta["Cache-Control"] = "max-age=60"
respuesta.set_cookie("visto", "1", max_age=3600, httponly=True, samesite="Lax")
return respuesta
```

---

## 4. Una FBV completa: listado con filtros y *pagination*

```python
# catalogo/views.py
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .models import Libro


def libro_a_dict(libro: Libro) -> dict:
    return {
        "id": libro.pk,
        "titulo": libro.titulo,
        "isbn": libro.isbn,
        "autor": libro.autor.nombre,
        "publicado": libro.publicado.isoformat() if libro.publicado else None,
    }


@require_GET
def lista_libros(request):
    libros = Libro.objects.select_related("autor").order_by("titulo")

    if q := request.GET.get("q"):
        libros = libros.filter(titulo__icontains=q)
    if autor := request.GET.get("autor"):
        libros = libros.filter(autor__slug=autor)

    paginador = Paginator(libros, per_page=20)
    pagina = paginador.get_page(request.GET.get("page"))   # "abc" o vacío → página 1; un número demasiado alto → la última

    return JsonResponse({
        "count": paginador.count,
        "num_pages": paginador.num_pages,
        "page": pagina.number,
        "results": [libro_a_dict(libro) for libro in pagina],
    })
```

`campo__icontains` es "contiene, sin distinguir mayúsculas", y `autor__slug` cruza la relación hasta el autor (los dos, en el módulo 07).

> 📝 `select_related("autor")` evita una *query* extra por cada libro al leer `libro.autor.nombre` (el problema N+1, módulo 09).

## 5. Manejar varios métodos en una FBV

```python
# catalogo/views.py (sustituye al detalle_libro provisional del módulo 02)
import json

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

@require_http_methods(["GET", "PATCH", "DELETE"])
def detalle_libro(request, pk):
    libro = get_object_or_404(Libro.objects.select_related("autor"), pk=pk)

    if request.method == "GET":
        return JsonResponse(libro_a_dict(libro))

    # leer es público; cambiar o borrar exige el permission de ese verbo (anónimo incluido → 403)
    permiso = "catalogo.change_libro" if request.method == "PATCH" else "catalogo.delete_libro"
    if not request.user.has_perm(permiso):
        raise PermissionDenied

    if request.method == "PATCH":
        try:
            datos = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido"}, status=400)
        if "titulo" in datos:
            libro.titulo = datos["titulo"]
            libro.save(update_fields=["titulo"])
        return JsonResponse(libro_a_dict(libro))

    libro.delete()
    return HttpResponse(status=204)   # 204 = sin contenido: no lleva cuerpo
```

El *permission* se comprueba **dentro**, por verbo, porque la misma URL mezcla una lectura pública con dos escrituras que no lo son: un `@permission_required` encima de la función cerraría también el `GET`. `PermissionDenied` se convierte en un 403, también para un anónimo (`AnonymousUser.has_perm()` siempre es `False`). Los *permissions* `change_libro` y `delete_libro` los crea Django para cada *model*; quién los tiene lo verás en el módulo 14.

> ⚠️ Si la pruebas a mano con `curl -X PATCH`, verás un 403 de CSRF (`CSRF verification failed`) y no el tuyo: `CsrfViewMiddleware` corta antes de llegar a la *view* (módulo 01, §0). Para ver tu lógica usa el test de la solución: el `Client` de los tests no exige el *token*. CSRF se explica en el módulo 29.

Funciona, pero fíjate en el `if request.method == ...`: cuando una *view* atiende varios métodos con lógica distinta, **una CBV lo organiza mejor** (un método por verbo). Lo veremos en el módulo 04.

---

## 6. *Decorators* de *views*

| *Decorator* | Efecto |
|---|---|
| `@require_GET`, `@require_POST`, `@require_safe` | Solo esos métodos (si no, 405) |
| `@require_http_methods(["GET", "POST"])` | Lista explícita de métodos |
| `@login_required` | Redirige a `LOGIN_URL` si no hay *session* |
| `@permission_required("catalogo.change_libro", raise_exception=True)` | 403 si falta el *permission* |
| `@user_passes_test(lambda u: u.is_staff)` | Condición arbitraria |
| `@csrf_exempt` | Desactiva CSRF (solo para *webhooks* externos, módulo 29) |
| `@cache_page(60 * 15)` | Cachea la *response* 15 minutos (módulo 23) |
| `@never_cache` | *Headers* para que nadie cachee |
| `@vary_on_headers("Accept-Language")` | La *cache* varía según la *header* |
| `@condition(etag_func=..., last_modified_func=...)` | *Responses* 304 con ETag/Last-Modified |
| `@sensitive_post_parameters("password")` | Oculta ese campo en los informes de error |

Se apilan; **se aplican de abajo arriba** (el más cercano a la función envuelve primero):

```python
@login_required
@permission_required("prestamos.add_prestamo", raise_exception=True)
@require_POST
def crear_prestamo(request):
    ...
```

Se **aplican** de abajo arriba, pero al llegar una *request* se **ejecutan** de arriba abajo: el de arriba es la capa exterior. Cada capa responde por su cuenta y la siguiente no llega a ejecutarse:

```text
anónimo                        → @login_required        → 302 a LOGIN_URL
con sesión, sin el permission  → @permission_required   → 403
con permission, pero un GET    → @require_POST          → 405
todo bien                      → crear_prestamo
```

En una API JSON se suele omitir `@login_required`: su 302 lleva a una página HTML de login que a Angular no le sirve. Con `raise_exception=True`, `@permission_required` ya responde 403 al anónimo (no tiene ningún *permission*). Por eso `crear_libro` (módulo 05) solo lleva `@permission_required`.

---

## 7. Atajos (*shortcuts*): `get_object_or_404`, `get_list_or_404`, `render`, `redirect`

```python
from django.shortcuts import get_list_or_404, get_object_or_404, redirect, render

libro = get_object_or_404(Libro, isbn=isbn)
libros = get_list_or_404(Libro, autor__slug=slug)    # 404 si la lista está vacía
return render(request, "catalogo/libro.html", {"libro": libro})   # plantilla (módulo 21)
return redirect("catalogo:lista_libros")
```

---

## 8. *Views* asíncronas (adelanto)

Una FBV puede ser `async def`. Tiene sentido cuando la *view* **espera a algo externo** (APIs, varias llamadas en paralelo). Solo para leer: `httpx` se instala en el módulo 24.

```python
import httpx
from django.http import JsonResponse

async def portada_externa(request, isbn):
    async with httpx.AsyncClient(timeout=5) as client:
        r = await client.get(f"https://openlibrary.org/isbn/{isbn}.json")
    return JsonResponse(r.json(), status=r.status_code)
```

Lo veremos a fondo en el módulo 24.

---

## 9. ¿Cuándo una FBV?

**Elige FBV cuando:**
- El endpoint hace **una cosa concreta** que no encaja en "listar / ver / crear / editar / borrar": un *health check*, un *webhook* de un proveedor externo, una exportación puntual, una acción como "marcar préstamo como devuelto".
- La lógica es lineal y se lee mejor de arriba abajo.
- Quieres máxima claridad para alguien que no conoce Django.

**Elige CBV cuando:**
- Atiendes varios métodos HTTP sobre el mismo recurso.
- El *pattern* es CRUD y una *generic view* te ahorra código.
- Quieres reutilizar comportamiento con *mixins* entre muchas *views*.

> 💡 No es religión: en un proyecto profesional conviven las dos. El criterio está en el módulo 04, y en la API usarás las versiones de DRF (módulo 34).

---

## ❌ Errores típicos

- Leer JSON de `request.POST` (llega vacío).
- No limitar los métodos HTTP: una *view* que borra cosas aceptando GET.
- Devolver una lista con `JsonResponse` sin `safe=False` (lanza `TypeError`).
- Hacer `Libro.objects.get(pk=pk)` sin capturar `DoesNotExist` (error 500 en vez de 404).
- Meter toda la lógica de negocio en la *view*. La *view* debería **orquestar**: leer la *request*, llamar a la lógica (*models*, *managers*, *services*) y construir la *response*.

---

## 🏋️ Ejercicio

En `catalogo/views.py`, con FBV:

1. `lista_libros` con filtros `q`, `autor` (slug) y `desde` (año mínimo de publicación) y *pagination*.
2. `detalle_autor(request, slug)` que devuelva el autor con la lista de sus libros (id y título).
3. `health(request)` en `config/views.py` que devuelva `{"status": "ok"}` y compruebe que la base de datos responde (`connection.ensure_connection()`), devolviendo 503 si falla.

<details>
<summary>Solución</summary>

```python
# catalogo/views.py (añadidos)
from django.shortcuts import get_object_or_404
from .models import Autor

@require_GET
def lista_libros(request):
    libros = Libro.objects.select_related("autor").order_by("titulo")
    if q := request.GET.get("q"):
        libros = libros.filter(titulo__icontains=q)
    if autor := request.GET.get("autor"):
        libros = libros.filter(autor__slug=autor)
    if desde := request.GET.get("desde"):
        # isascii(): "²" también es isdigit() y int() falla; y un año fuera de 1-9999 revienta en la BD (500)
        if desde.isascii() and desde.isdigit() and 1 <= int(desde) <= 9999:
            libros = libros.filter(publicado__year__gte=int(desde))
    pagina = Paginator(libros, 20).get_page(request.GET.get("page"))
    return JsonResponse({
        "count": pagina.paginator.count,
        "page": pagina.number,
        "results": [libro_a_dict(libro) for libro in pagina],
    })


@require_GET
def detalle_autor(request, slug):
    autor = get_object_or_404(Autor.objects.prefetch_related("libros"), slug=slug)
    return JsonResponse({
        "id": autor.pk,
        "nombre": autor.nombre,
        "libros": [{"id": libro.pk, "titulo": libro.titulo} for libro in autor.libros.all()],
    })
```

```python
# config/views.py
from django.db import connection
from django.db.utils import OperationalError
from django.http import JsonResponse
from django.views.decorators.http import require_GET

@require_GET
def health(request):
    try:
        connection.ensure_connection()
    except OperationalError:
        return JsonResponse({"status": "db_unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
```

```python
# config/urls.py (añadido)
from . import views

urlpatterns = [
    # ...
    path("health/", views.health, name="health"),
]
```

El test va en una carpeta `tests/`: borra el `catalogo/tests.py` que creó `startapp`, crea `catalogo/tests/` con un `__init__.py` vacío y guarda ahí el archivo. `uv run pytest` usa `config.settings.test` (módulo 01 de Django, §3) y crea una base de datos de pruebas aparte.

```python
# catalogo/tests/test_vistas_fbv.py: comprobarlo (pytest, módulo 31; de momento: uv run pytest)
import datetime as dt

import pytest

from catalogo.models import Autor, Libro

pytestmark = pytest.mark.django_db


def test_filtros_y_detalle(client):
    le_guin = Autor.objects.create(nombre="Ursula K. Le Guin", slug="le-guin")
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    Libro.objects.create(titulo="Dune", isbn="9788497593793", autor=herbert, publicado=dt.date(1965, 8, 1))
    Libro.objects.create(titulo="Los desposeídos", isbn="9788445076187", autor=le_guin, publicado=dt.date(1974, 5, 1))

    assert client.get("/catalogo/libros/").json()["count"] == 2
    assert client.get("/catalogo/libros/?desde=1970").json()["count"] == 1
    assert client.get("/catalogo/libros/?desde=abc").json()["count"] == 2      # un año inválido no rompe nada
    assert client.get("/catalogo/libros/?autor=herbert").json()["results"][0]["titulo"] == "Dune"
    assert client.post("/catalogo/libros/").status_code == 405                  # require_GET
    assert len(client.get("/catalogo/autores/le-guin/").json()["libros"]) == 1
    assert client.get("/catalogo/autores/nadie/").status_code == 404


def test_detalle_libro_exige_permiso_para_cambiar_o_borrar(client, admin_client):
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793", autor=herbert)
    url = f"/catalogo/libros/{libro.pk}/"
    cambio = {"data": {"titulo": "Otro"}, "content_type": "application/json"}

    assert client.get(url).status_code == 200  # leer es público
    assert client.patch(url, **cambio).status_code == 403  # anónimo: ni cambia…
    assert client.delete(url).status_code == 403  # …ni borra
    assert Libro.objects.get(pk=libro.pk).titulo == "Dune"

    assert admin_client.patch(url, **cambio).json()["titulo"] == "Otro"  # con el permission, sí
    assert admin_client.delete(url).status_code == 204
    assert not Libro.objects.filter(pk=libro.pk).exists()


def test_health(client):
    assert client.get("/health/").json() == {"status": "ok"}
```

`admin_client` es un *fixture* de pytest-django: un superusuario ya autenticado, que tiene todos los *permissions*.

🔎 Comprobado: los tests pasan con PostgreSQL.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué es exactamente una *view* en Django?
2. ¿Por qué `request.POST` está vacío cuando el cliente envía JSON?
3. ¿En qué orden se aplican los *decorators* apilados?
4. ¿Cuándo eliges una FBV frente a una CBV?
5. ¿Qué hace `get_object_or_404`?
