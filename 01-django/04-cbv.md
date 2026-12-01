# 04 · *Class-based views* (CBV)

> **Objetivo:** entender las CBV por dentro (`as_view`, `setup`, `dispatch`), conocer todas las *generic views* y sus *hooks*, escribir *mixins* propios y saber **cuándo usar una CBV y cuándo una FBV**.
>
> **Documentación oficial:** [Introducción a las CBV](https://docs.djangoproject.com/en/6.1/topics/class-based-views/intro/) · [Generic views](https://docs.djangoproject.com/en/6.1/topics/class-based-views/generic-display/) · [Mixins](https://docs.djangoproject.com/en/6.1/topics/class-based-views/mixins/) · [Referencia de CBV](https://docs.djangoproject.com/en/6.1/ref/class-based-views/)
>
> 🔎 Herramienta imprescindible: [ccbv.co.uk](https://ccbv.co.uk/) muestra, para cada *generic view*, todos sus atributos y métodos con el código fuente y de qué clase viene cada uno.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está la idea que hace que las CBV (y después DRF) dejen de parecer magia. El resto del módulo es cada pieza en detalle.

### El problema, con un ejemplo que ya conoces

La biblioteca crece y tienes treinta FBV. Casi todas repiten el mismo esqueleto: comprobar el método, buscar el objeto o 404, filtrar por el usuario, paginar, construir la *response*. Y empiezan los problemas:

1. **Copiar y pegar.** Decides añadir `select_related("autor")` a todos los listados de libros. Son nueve sitios; te dejas dos.
2. **Un olvido es un agujero de seguridad.** En "mis préstamos" filtras por `socio=request.user`; en el detalle de un préstamo, se te olvida. Cualquiera ve el préstamo de otro cambiando el número de la URL.
3. **Lo mismo con otra salida.** Ya tienes el listado filtrado en JSON y ahora quieres exportarlo a CSV. Copias la función entera para cambiar las últimas cinco líneas.

Las ***class-based views*** (CBV) convierten ese esqueleto en **una clase con huecos (*hooks*)**: Django ejecuta siempre los mismos pasos y tú sobrescribes solo el que cambia. Los ***mixins*** son piezas sueltas (un filtro, una comprobación, una forma de responder) que se combinan con herencia. Escribes cada cosa **una vez**.

### La idea en una imagen

![El esqueleto de una CBV de listado y sus hooks](img/04-hooks.svg)

- **`as_view()` se ejecuta una vez**, al cargar `urls.py`, y fabrica una función normal: para el *URL resolver* no hay diferencia entre FBV y CBV.
- **Cada *request* crea una instancia nueva.** Lo que guardes en `self` es solo de esa *request*. (Los atributos de clase, en cambio, se comparten entre todas.)
- **`dispatch()`** mira el método HTTP y llama a `get()`, `post()`… o devuelve 405. Es la puerta: ahí se enganchan los *mixins* de *permissions*.
- **`get()`** es el algoritmo, y llama a los ***hooks***: `get_queryset()` (qué objetos), `get_context_data()` (qué datos extra), `render_to_response()` (cómo se responde). Es el *pattern* ***Template Method***.

Piénsalo como **un contrato de alquiler de una inmobiliaria**. Las cláusulas generales ya están escritas y revisadas por un abogado (el esqueleto de Django). Tú solo rellenas los huecos: nombre, precio, fecha (los *hooks*). Y si quieres algo especial, añades un anexo estándar: "admite mascotas" (un *mixin*). No redactas el contrato entero cada vez.

¿Y cómo se combinan los *mixins*? Por el *MRO* (Parte 00, módulo 01 *Python para Django*, §4): Python busca cada método de izquierda a derecha y se queda con el primero que encuentra.

![Qué clase pone cada método en LibroListJSON](img/04-mro.svg)

| | FBV | CBV genérica (`ListView`, `DetailView`…) | CBV `View` a secas |
|---|---|---|---|
| Qué escribes | Todo, de arriba abajo | Solo los *hooks* que cambian | Un método por verbo (`get`, `patch`…) |
| Reutilizar | *Decorators* y funciones auxiliares | *Mixins* y herencia | *Mixins* y herencia |
| Gratis | Nada | 404, *pagination*, *template*, 405 | 405 |
| Brilla en | Acciones sueltas | CRUD repetitivo | Varios verbos sobre un recurso |

### Pruébalo: dos *mixins* sobre `BaseListView`

`BaseListView` sabe listar y paginar, pero no sabe responder. Le damos un *mixin* que filtra y otro que responde en JSON, sin escribir ni un `get()`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/04-cbv/`, fuera de la biblioteca. Crea ahí `cbv.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python cbv.py
```

```python
# cbv.py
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
from django.test import Client  # noqa: E402
from django.urls import path  # noqa: E402
from django.views.generic.list import BaseListView  # noqa: E402


class Libro(models.Model):
    titulo = models.CharField(max_length=200)
    disponible = models.BooleanField(default=True)

    class Meta:
        app_label = "demo"


class JSONResponseMixin:                         # cambia la SALIDA: JSON en vez de template
    def render_to_response(self, context, **kwargs):
        print("   render_to_response ← JSONResponseMixin")
        return JsonResponse({"page": context["page_obj"].number,
                             "results": [libro.titulo for libro in context["object_list"]]})


class SoloDisponiblesMixin:                      # cambia QUÉ objetos: filtra
    def get_queryset(self):
        print("   get_queryset       ← SoloDisponiblesMixin")
        return super().get_queryset().filter(disponible=True)


class LibroListJSON(JSONResponseMixin, SoloDisponiblesMixin, BaseListView):
    model = Libro
    ordering = ["titulo"]
    paginate_by = 2                              # paginación: gratis, de BaseListView


urlpatterns = [path("libros/", LibroListJSON.as_view())]

with connection.schema_editor() as editor:
    editor.create_model(Libro)
for titulo, disponible in [("Dune", True), ("Emma", False), ("Fundación", True), ("Ubik", True)]:
    Libro.objects.create(titulo=titulo, disponible=disponible)

c = Client()
print("GET  ?page=2 →", c.get("/libros/?page=2").json())
print("POST         →", c.post("/libros/").status_code)
print([k.__name__ for k in LibroListJSON.__mro__][:4], "…")
```

```text
   get_queryset       ← SoloDisponiblesMixin
   render_to_response ← JSONResponseMixin
GET  ?page=2 → {'page': 2, 'results': ['Ubik']}
POST         → 405
['LibroListJSON', 'JSONResponseMixin', 'SoloDisponiblesMixin', 'BaseListView'] …
```

Lo que tienes que ver:

- **No has escrito `get()` ni la paginación.** `BaseListView.get()` llamó a tus dos *hooks* en su momento, y `?page=2` funcionó solo. Emma no aparece (no está disponible) y en la página 2 queda solo Ubik.
- **`super().get_queryset()` dentro del *mixin*** lleva al siguiente del *MRO* (`MultipleObjectMixin`), que aplica `model` y `ordering`. Tu *mixin* solo añade el filtro.
- **`POST → 405` sin código**: `dispatch()` no encontró un método `post`.
- Mueve `BaseListView` a la izquierda: `class LibroListJSON(BaseListView, JSONResponseMixin, SoloDisponiblesMixin)`. La página 2 pasa a ser `['Fundación', 'Ubik']` y ya no se imprime `get_queryset ← SoloDisponiblesMixin`: el `get_queryset` de `MultipleObjectMixin` gana y **Emma se cuela sin ningún error**. El JSON sigue saliendo porque ninguna clase de la izquierda define `render_to_response`. Un *bug* silencioso: por eso los *mixins*, a la izquierda.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `as_view()` | Convertir la clase en la función que espera `urls.py` | `path("x/", MiVista)` sin `.as_view()`: `runserver` no arranca (`urls.E009 … pass MiVista.as_view() instead of MiVista`) |
| Instancia por *request* | Guardar estado en `self` sin mezclar usuarios | (Si lo guardas en un atributo de **clase** mutable, sí se mezcla) |
| `dispatch()` | Un sitio para comprobar antes de todo | Comprobaciones repetidas en `get`, `post`… |
| `get_queryset()` | Decidir **qué objetos** existen para esta *request* | Filtrar en otro sitio: el objeto ajeno sigue accesible por URL |
| `get_context_data()` | Añadir datos al *template* | Mezclar consultas y presentación en el `get` |
| `render_to_response()` | Decidir **cómo** se responde (HTML, JSON, CSV) | Copiar la *view* entera para cambiar el formato |
| *Mixin* a la izquierda + `super()` | Componer comportamientos en cadena | El *mixin* no se ejecuta, o corta la cadena |
| `reverse_lazy` en `success_url` | URLs en atributos de clase | Error al importar el módulo |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca, `catalogo/mixins.py` y `catalogo/views.py`**: `JSONResponseMixin` y `FiltrosLibroMixin`, combinados en `LibroListJSON` y en `ExportarLibrosCSV`. **El mismo filtro, dos salidas**: exactamente el problema 3.
- **Gastos, `finanzas/api/views.py`** (módulo 73): `DelHogarViewSet(HogarDesdeUrlMixin, viewsets.ModelViewSet)`. Su `get_queryset()` devuelve solo los objetos del hogar de la URL, y todos los recursos del hogar (cuentas, categorías, movimientos, presupuestos) heredan de él. Es el problema 2 resuelto **una vez**.
- **Gastos, `DashboardView(HogarDesdeUrlMixin, APIView)`** (módulo 77): el mismo *mixin* sobre una `APIView` (el equivalente DRF de `View`). Las *views* de DRF (módulo 34) son CBV con exactamente este diseño.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Se comparte la instancia de una CBV entre dos <i>requests</i> simultáneas?</summary>

No: la función que fabrica `as_view()` crea una instancia nueva en cada *request*. Lo que sí se comparte son los **atributos de clase**: un `lista = []` declarado en la clase y modificado con `append` lo verían todas las *requests*.
</details>

<details>
<summary>2. Quieres que cada socio solo vea sus préstamos, en la lista y en el detalle. ¿Qué método sobrescribes y por qué ahí?</summary>

`get_queryset()`. La lista lo usa para listar, y la `DetailView` lo usa en `get_object()` para buscar por `pk`: si el préstamo no está en el *queryset* del socio, da 404. Filtrar en `get_context_data` solo escondería datos de la página, pero el objeto ajeno seguiría accesible por URL.
</details>

<details>
<summary>3. <code>class Exportar(BaseListView, FiltrosLibroMixin)</code>. ¿Se aplican los filtros?</summary>

No. En el *MRO*, `BaseListView` (y detrás `MultipleObjectMixin`) va antes que `FiltrosLibroMixin`, así que el `get_queryset` de `MultipleObjectMixin` gana y el del *mixin* nunca se llama. Con `model = Libro` saldrían todos los libros sin filtrar; sin `model`, `ImproperlyConfigured`. Los *mixins*, a la izquierda.
</details>

<details>
<summary>4. Tu CBV sobrescribe cinco métodos para "desactivar" cosas de la genérica. ¿Qué te dice eso?</summary>

Que la genérica no encaja con lo que haces. Una FBV o una `View` simple con un método por verbo será más corta y más honesta. Usa la genérica cuando encaje con naturalidad.
</details>

> **Ahora sí, el detalle.** Por qué existen las CBV (§1), `as_view`/`setup`/`dispatch` por dentro (§2), el mapa de las *generic views* (§3), las de visualización y sus *hooks* (§4), las de edición (§5), un *mixin* de *response* JSON (§6), *mixins* propios (§7), *decorators* en CBV (§8), CBV `async` (§9) y el criterio FBV o CBV (§10).

---

## 🏗️ En tu biblioteca

> El Pruébalo de arriba era un laboratorio aparte. **Desde aquí, lo que escribes va en tu proyecto:** `biblioteca/backend/`, con la terminal de VS Code dentro del contenedor (`cd /workspace/backend`). Este módulo añade versiones CBV de la lista y del detalle de autor (con *mixins* propios) y una exportación a CSV. Las FBV del 03 se quedan, para comparar.
>
> **Qué copiar y qué no.** Los bloques de código que empiezan con su ruta (`# catalogo/views.py`) van a ese archivo de tu biblioteca. Si la ruta dice *provisional* u *opcional*, es para probarlo y puedes quitarlo después. Los bloques sin ruta son ejemplos para entender la idea: no los copies.

| Paso | Qué haces | Archivos | Dónde |
|---|---|---|---|
| 1 | *Opcional:* `LibroDetalleView`, la FBV `detalle_libro` reescrita como CBV. La biblioteca se queda con la FBV | `catalogo/views.py` | §2 |
| 2 | *Provisional:* `ListView` y `DetailView` con dos *templates*, para verlas funcionar. Después quítalas: la biblioteca es una API JSON | `catalogo/views.py`, `catalogo/urls.py`, `catalogo/templates/catalogo/` | §4 |
| 3 | `JSONResponseMixin` y `FiltrosLibroMixin` | `catalogo/mixins.py` | §6 y 🏋️ Ejercicio |
| 4 | `LibroListJSON`, `AutorDetailJSON` y `ExportarLibrosCSV` | `catalogo/views.py` | 🏋️ Ejercicio |
| 5 | Sus rutas `v2/…`, junto a las FBV | `catalogo/urls.py` | 🏋️ Ejercicio |
| 6 | El *test* de las CBV | `catalogo/tests/test_vistas_cbv.py` | 🏋️ Ejercicio |

**Al terminar, comprueba:**

```bash
uv run pytest catalogo/tests/   # los del 03 y los nuevos, en verde
curl -s 'localhost:8000/catalogo/v2/libros/?q=dune'
curl -s localhost:8000/catalogo/v2/libros/exportar/   # CSV
```

> **Si te pierdes:** el código de referencia está en `code_base/1.biblioteca-practica/backend/`. Los módulos 01-05 comparten su primer *commit* (`git log` → «hasta 05»): ahí ves cómo queda todo al terminar el 05.

---

## 1. Por qué existen las CBV

Con FBV, el mismo esqueleto se repite en decenas de *views*: obtener el objeto o 404, comprobar el método, paginar, validar un *form*, redirigir… Las CBV convierten ese esqueleto en **clases reutilizables con *hooks*** (métodos que sobrescribes para cambiar un paso concreto) y permiten **componer comportamiento con *mixins*** (Parte 00, módulo 01 *Python para Django*, §4).

---

## 2. Cómo funciona una CBV por dentro

```python
from django.http import JsonResponse
from django.views import View

class HolaView(View):
    saludo = "Hola"

    def get(self, request, *args, **kwargs):
        return JsonResponse({"mensaje": self.saludo})

# urls.py
path("hola/", HolaView.as_view(saludo="Buenas"), name="hola")
```

Lo que pasa, paso a paso (simplificado del código fuente de `django.views.generic.base.View`):

```python
class View:
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options", "trace"]

    @classmethod
    def as_view(cls, **initkwargs):
        # 1. Se ejecuta UNA vez, al cargar urls.py. Valida initkwargs.
        def view(request, *args, **kwargs):
            # 2. Se ejecuta en CADA petición: crea una instancia NUEVA.
            self = cls(**initkwargs)
            self.setup(request, *args, **kwargs)   # guarda request, args, kwargs en self
            return self.dispatch(request, *args, **kwargs)
        return view                                # 3. urls.py recibe una función normal

    def setup(self, request, *args, **kwargs):
        self.request = request
        self.args = args
        self.kwargs = kwargs

    def dispatch(self, request, *args, **kwargs):
        # 4. Elige el método según el verbo HTTP
        if request.method.lower() in self.http_method_names:
            handler = getattr(self, request.method.lower(), self.http_method_not_allowed)
        else:
            handler = self.http_method_not_allowed
        return handler(request, *args, **kwargs)
```

Conclusiones importantes:

1. **`as_view()` es un `classmethod` que fabrica una FBV.** Para el *URL resolver* no hay diferencia entre FBV y CBV. Es un `classmethod` porque al cargar `urls.py` todavía no hay instancia: la crea él, una por *request*. Los argumentos de `as_view()` sobrescriben atributos de clase que ya existan (`saludo`); uno que no exista da `TypeError`.
2. **Cada *request* crea una instancia nueva.** Puedes guardar cosas en `self` durante la *request* sin miedo a que se mezclen entre usuarios.
3. **Los atributos de clase sí se comparten** entre *requests*. No guardes en ellos listas o diccionarios que vayas a modificar.
4. `self.request`, `self.args` y `self.kwargs` están disponibles en todos los métodos.
5. **`dispatch` es el punto de entrada de toda la lógica**: los *mixins* de *permissions* lo sobrescriben para comprobar antes de seguir.
6. Si un verbo no tiene método, la *response* es **405 Method Not Allowed** automáticamente. `OPTIONS` y `HEAD` se resuelven solos.

### La FBV del módulo 03 como CBV

```python
# catalogo/views.py (opcional, para comparar: la biblioteca se queda con la FBV detalle_libro; va debajo de libro_a_dict)
import json

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from .models import Libro


class LibroDetalleView(View):
    http_method_names = ["get", "patch", "delete"]

    def comprobar(self, permiso):
        # como en la FBV: la lectura es pública, las dos escrituras no
        if not self.request.user.has_perm(permiso):
            raise PermissionDenied

    def get_object(self):
        return get_object_or_404(Libro.objects.select_related("autor"), pk=self.kwargs["pk"])

    def get(self, request, *args, **kwargs):
        return JsonResponse(libro_a_dict(self.get_object()))

    def patch(self, request, *args, **kwargs):
        self.comprobar("catalogo.change_libro")
        libro = self.get_object()
        try:
            datos = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"error": "JSON inválido"}, status=400)
        if "titulo" in datos:
            libro.titulo = datos["titulo"]
            libro.save(update_fields=["titulo"])
        return JsonResponse(libro_a_dict(libro))

    def delete(self, request, *args, **kwargs):
        self.comprobar("catalogo.delete_libro")
        self.get_object().delete()
        return HttpResponse(status=204)
```

Un método por verbo, y `get_object` y `comprobar` reutilizados: más fácil de leer y de extender que la cadena de `if`, con el mismo control de acceso que la FBV.

---

## 3. Mapa de las *generic views*

| Grupo | *Views* | Para qué |
|---|---|---|
| **Base** | `View`, `TemplateView`, `RedirectView` | Lo mínimo, un *template*, un *redirect* |
| **Visualización** | `ListView`, `DetailView` | Listado de objetos (con *pagination*) y un objeto |
| **Edición** | `FormView`, `CreateView`, `UpdateView`, `DeleteView` | *Forms* genéricos y CRUD de *models* |
| **Por fechas** | `ArchiveIndexView`, `YearArchiveView`, `MonthArchiveView`, `WeekArchiveView`, `DayArchiveView`, `TodayArchiveView`, `DateDetailView` | Archivos cronológicos (blogs, noticias) |

Cada *generic view* es una **composición de *mixins*** (*composition*). Por ejemplo:

```
ListView
├── MultipleObjectTemplateResponseMixin   → elige y renderiza la plantilla
│   └── TemplateResponseMixin
└── BaseListView
    ├── MultipleObjectMixin                → queryset, paginación, contexto
    │   └── ContextMixin
    └── View
```

Por eso existen versiones `Base*` (`BaseListView`, `BaseDetailView`…): tienen toda la lógica **sin la parte de *templates***, y puedes combinarlas con tu propio *mixin* de *response* (sección 6).

> 📝 Las *generic views* de visualización y edición están pensadas para HTML. Como el frontend será Angular, en la API usarás sus equivalentes de DRF (módulo 34), que siguen **exactamente el mismo diseño**: `ListAPIView`, `RetrieveAPIView`, `get_queryset`, `get_object`… Dominar las de Django te hace dominar las de DRF.

---

## 4. *Display views* y sus *hooks*

En la biblioteca la API es JSON, así que estas *views* no se quedan montadas: son para probarlas y entenderlas. Para verlas funcionar necesitas sus rutas y dos *templates* mínimos, en `catalogo/templates/catalogo/`. `APP_DIRS: True` busca en la carpeta `templates/` de cada *app*; la subcarpeta `catalogo/` repite el nombre para que dos *apps* con un `libro_list.html` no choquen.

```python
# catalogo/urls.py (provisional, para probar este apartado)
path("html/libros/", views.LibroListView.as_view(), name="libro_list_html"),
path("html/autores/<slug:slug>/", views.AutorDetailView.as_view(), name="autor_detail_html"),
```

### `ListView`

```python
# catalogo/views.py (provisional, para probar este apartado)
from django.views.generic import ListView

class LibroListView(ListView):
    model = Libro                          # o queryset = Libro.objects...
    paginate_by = 20
    ordering = ["titulo"]
    context_object_name = "libros"         # por defecto: object_list y libro_list
    # template_name = "catalogo/libro_list.html"  ← nombre por defecto: <app>/<modelo>_list.html

    def get_queryset(self):
        qs = super().get_queryset().select_related("autor")
        if q := self.request.GET.get("q"):
            qs = qs.filter(titulo__icontains=q)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        return ctx
```

```html
<!-- catalogo/templates/catalogo/libro_list.html -->
<h1>Libros</h1>
<ul>
  {% for libro in libros %}
    <li><a href="{{ libro.get_absolute_url }}">{{ libro.titulo }}</a> · {{ libro.autor }}</li>
  {% empty %}
    <li>No hay libros.</li>
  {% endfor %}
</ul>
{% if page_obj.has_next %}<a href="?page={{ page_obj.next_page_number }}&q={{ q }}">Siguiente</a>{% endif %}
```

Con `paginate_by`, el *context* incluye `paginator`, `page_obj` e `is_paginated`. `libro.get_absolute_url` es el método del módulo 02 (URLs), §6: si tu *model* aún no lo tiene, el enlace sale vacío, sin error (las plantillas callan los atributos que no existen).

### `DetailView`

```python
# catalogo/views.py (provisional, para probar este apartado)
from django.views.generic import DetailView

class AutorDetailView(DetailView):
    model = Autor
    slug_field = "slug"            # campo del modelo
    slug_url_kwarg = "slug"        # nombre del parámetro en la URL
    # Por defecto busca por pk (pk_url_kwarg = "pk") o por slug

    def get_queryset(self):
        return super().get_queryset().prefetch_related("libros")
```

```html
<!-- catalogo/templates/catalogo/autor_detail.html -->
<h1>{{ autor.nombre }}</h1>
<ul>
  {% for libro in autor.libros.all %}<li>{{ libro.titulo }}</li>{% endfor %}
</ul>
```

### Orden de ejecución de una `DetailView` en un GET

```
as_view() → setup() → dispatch() → get()
  get()
   ├── self.object = self.get_object()
   │     └── get_queryset() → filtra por pk/slug → 404 si no existe
   ├── context = self.get_context_data(object=self.object)
   └── return self.render_to_response(context)
         └── get_template_names()
```

**Regla práctica:**
- Para cambiar **qué objetos** se ven → `get_queryset` (filtrar por usuario, optimizar *queries*).
- Para añadir **datos extra** → `get_context_data`.
- Para cambiar **cómo se busca un objeto** → `get_object`.

---

## 5. *Editing views*

```python
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, UpdateView

class LibroCreateView(CreateView):
    model = Libro
    fields = ["titulo", "isbn", "autor", "publicado"]   # o form_class = LibroForm (módulo 05)
    # success_url: si no lo pones, usa libro.get_absolute_url()

    def form_valid(self, form):
        # Hook: el formulario es válido, antes de guardar
        form.instance.creado_por = self.request.user      # si el modelo tuviera ese campo
        return super().form_valid(form)                   # guarda y redirige


class LibroUpdateView(UpdateView):
    model = Libro
    fields = ["titulo", "publicado"]


class LibroDeleteView(DeleteView):
    model = Libro
    success_url = reverse_lazy("catalogo:lista_libros")   # reverse_lazy: atributo de clase
```

Flujo de un `POST` en `CreateView`:

```
post()
 ├── form = self.get_form()            ← get_form_class() + get_form_kwargs() (data, files, instance)
 ├── form.is_valid()?
 │     ├── sí → form_valid(form) → self.object = form.save() → redirect(get_success_url())
 │     └── no → form_invalid(form) → vuelve a pintar la plantilla con los errores
```

Estas tres son para leer: no las montes en la biblioteca, donde crear y borrar libros va por JSON. Si quieres probarlas, cada una busca su *template* y le pasa este *context*:

| *View* | *Template* por defecto | Variables del *context* |
|---|---|---|
| `LibroCreateView` | `catalogo/libro_form.html` | `form` |
| `LibroUpdateView` | `catalogo/libro_form.html` (el mismo) | `form`, `object` y `libro` |
| `LibroDeleteView` | `catalogo/libro_confirm_delete.html` | `form` (vacío, solo para el botón), `object` y `libro` |

`FormView` es lo mismo sin *model*: útil para *forms* que no crean un objeto (contacto, búsqueda avanzada, "importar CSV").

> 📝 Desde Django 4.0, `DeleteView` también usa un *form* y `form_valid`, así que la lógica extra al borrar va en `form_valid`, no en `delete()`.

---

## 6. CBV que devuelven JSON: tu propio *mixin* de *response*

La documentación oficial muestra este *pattern*: separar **la lógica** (los `Base*`) de **cómo se construye la *response*** (un *mixin*).

```python
# catalogo/mixins.py
from django.http import JsonResponse


class JSONResponseMixin:
    """Sustituye el renderizado de plantillas por JSON."""

    def render_to_response(self, context, **response_kwargs):
        return JsonResponse(self.get_data(context), **response_kwargs)

    def get_data(self, context):
        raise NotImplementedError
```

```python
# catalogo/views.py
from django.views.generic.detail import BaseDetailView
from django.views.generic.list import BaseListView

from .mixins import JSONResponseMixin


class LibroListJSON(JSONResponseMixin, BaseListView):
    paginate_by = 20

    def get_queryset(self):
        return Libro.objects.select_related("autor").order_by("titulo")

    def get_data(self, context):
        pagina = context["page_obj"]
        return {
            "count": context["paginator"].count,
            "page": pagina.number,
            "results": [libro_a_dict(libro) for libro in context["object_list"]],
        }


class AutorDetailJSON(JSONResponseMixin, BaseDetailView):
    model = Autor

    def get_data(self, context):
        autor = context["object"]
        return {"id": autor.pk, "nombre": autor.nombre}
```

Has reutilizado toda la lógica de *pagination* y búsqueda de objetos de Django cambiando solo la "salida". **Esto es exactamente lo que hace DRF**, con más capas encima.

---

## 7. *Mixins* propios

Un *mixin* bien diseñado hace una cosa, llama a `super()` y se coloca **a la izquierda** de la *view*.

### Filtrar el queryset por el usuario

```python
class SoloMisObjetosMixin:
    """Limita el queryset a los objetos del usuario. El modelo debe tener el campo `usuario`."""
    campo_usuario = "usuario"

    def get_queryset(self):
        # con campo_usuario = "socio" equivale a .filter(socio=self.request.user)
        return super().get_queryset().filter(**{self.campo_usuario: self.request.user})
```

```python
from django.contrib.auth.mixins import LoginRequiredMixin

class MisPrestamosView(LoginRequiredMixin, SoloMisObjetosMixin, ListView):
    model = Prestamo
    campo_usuario = "socio"
```

(`Prestamo` llega en el módulo 06; de momento, para leer.)

Si intentas ver el préstamo de otro usuario con una `DetailView` que use este *mixin*, recibes **404** (no existe *para ti*), que es más seguro que un 403 (no revela que el objeto existe).

### Añadir datos comunes al *context*

```python
class TituloPaginaMixin:
    titulo_pagina = ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo_pagina"] = self.titulo_pagina
        return ctx
```

### *Mixins* de *authentication* y *permissions* de Django

```python
from django.contrib.auth.mixins import (
    LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin,
)

class PanelBibliotecario(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "panel.html"

    def test_func(self):
        return self.request.user.groups.filter(name="bibliotecarios").exists()


class LibroUpdateView(LoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    permission_required = "catalogo.change_libro"
    raise_exception = True       # 403 en vez de redirigir al login
    model = Libro
    fields = ["titulo"]
```

---

## 8. *Decorators* en CBV

Los *decorators* de FBV no se aplican directamente a métodos (esperan `request` como primer argumento, y los métodos reciben `self`). Se usa `method_decorator`:

```python
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from django.views.decorators.csrf import csrf_exempt

@method_decorator(cache_page(60 * 5), name="dispatch")    # a toda la vista
class CatalogoPublico(ListView):
    model = Libro

class WebhookPago(View):
    @method_decorator(csrf_exempt)                          # a un método concreto
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)
```

O en `urls.py`: `path("x/", cache_page(300)(MiVista.as_view()))`.

> 💡 Si existe un *mixin* equivalente (`LoginRequiredMixin`), prefiérelo al *decorator*: se combina mejor con la herencia (*inheritance*).

---

## 9. CBV asíncronas

Si **todos** los métodos de verbo (`get`, `post`…) son `async def`, la *view* es asíncrona:

```python
class EstadoExterno(View):
    async def get(self, request, *args, **kwargs):
        ...
```

No se pueden mezclar métodos síncronos y asíncronos en la misma *view* (Django lanza `ImproperlyConfigured`). Más en el módulo 24.

---

## 10. FBV o CBV: el criterio

| Situación | Elige | Por qué |
|---|---|---|
| CRUD estándar de un *model* | **CBV genérica** (en la API, DRF `ViewSet`) | El esqueleto ya está hecho; solo ajustas *hooks* |
| Varios verbos HTTP sobre un recurso con lógica distinta | **CBV `View`** (o `APIView`) | Un método por verbo, `get_object` compartido |
| Mismo comportamiento en muchas *views* (filtrar por usuario, auditoría) | **CBV + *mixin*** | *Inheritance* y *composition* |
| Acción puntual que no es CRUD ("devolver libro", "renovar préstamo") | **FBV** (o `@action` en DRF) | Lineal y explícita |
| *Webhook* de un servicio externo, *health check* | **FBV** | Una sola responsabilidad, sin ceremonia |
| Exportación (CSV/PDF) de un listado filtrado | **CBV** reutilizando `get_queryset` del listado, o FBV si es única | Reutilización frente a simplicidad |
| Lógica muy ramificada que pelea con los *hooks* | **FBV** | Si sobrescribes cinco métodos para "desactivar" la genérica, no te conviene |

> **Regla de oro:** usa la CBV genérica si encaja con naturalidad. Si te pasas el rato luchando contra ella, una FBV (o una `View` simple) es más honesta y legible.

---

## ❌ Errores típicos

- Poner la *generic view* a la izquierda de los *mixins* (los *mixins* nunca se ejecutan).
- `reverse()` en un atributo de clase en vez de `reverse_lazy()`.
- Guardar estado mutable en atributos de clase (se comparte entre *requests*).
- Filtrar por usuario en `get_context_data` en vez de en `get_queryset` (el objeto ajeno sigue siendo accesible por URL).
- Olvidar `super()` en un *mixin*: corta la cadena y desactiva los demás.
- Hacer *queries* en `get_context_data` que podrían ir con `select_related` en `get_queryset`.

---

## 🏋️ Ejercicio

1. Convierte `lista_libros` y `detalle_autor` del módulo 03 en `LibroListJSON` y `AutorDetailJSON` usando `JSONResponseMixin` y las clases `Base*`. Conserva los filtros `q`, `autor` y `desde`.
2. Crea un *mixin* `FiltrosLibroMixin` con la lógica de filtros, para reutilizarla en la lista JSON y en una futura exportación CSV.
3. Crea `ExportarLibrosCSV(FiltrosLibroMixin, BaseListView)` que devuelva un CSV con los libros filtrados (sin paginar). Pista: sobrescribe `render_to_response` y usa el módulo `csv` de Python con `HttpResponse(content_type="text/csv")`.
4. Escribe en un comentario, para cada *view* que tienes, si la harías FBV o CBV y por qué.

<details>
<summary>Solución</summary>

```python
# catalogo/mixins.py
from django.http import JsonResponse


class JSONResponseMixin:
    """Sustituye el renderizado de plantillas por JSON."""

    def render_to_response(self, context, **response_kwargs):
        return JsonResponse(self.get_data(context), **response_kwargs)

    def get_data(self, context):
        raise NotImplementedError


class FiltrosLibroMixin:
    def get_queryset(self):
        # amplía el queryset de la view (su model), no lo sustituye: llama a super(), como pide §7
        qs = super().get_queryset().select_related("autor").order_by("titulo")
        params = self.request.GET
        if q := params.get("q"):
            qs = qs.filter(titulo__icontains=q)
        if autor := params.get("autor"):
            qs = qs.filter(autor__slug=autor)
        desde = params.get("desde", "")  # como en lista_libros: solo un año de verdad, o se ignora (nunca un 500)
        if desde.isascii() and desde.isdigit() and 1 <= int(desde) <= 9999:
            qs = qs.filter(publicado__year__gte=int(desde))
        return qs
```

```python
# catalogo/views.py (añadidos; libro_a_dict y el import de Libro son los del módulo 03)
import csv

from django.http import HttpResponse
from django.views.generic.detail import BaseDetailView
from django.views.generic.list import BaseListView

from .mixins import FiltrosLibroMixin, JSONResponseMixin


class LibroListJSON(JSONResponseMixin, FiltrosLibroMixin, BaseListView):
    model = Libro
    paginate_by = 20

    def get_data(self, context):
        return {
            "count": context["paginator"].count,
            "page": context["page_obj"].number,
            "results": [libro_a_dict(libro) for libro in context["object_list"]],
        }


class AutorDetailJSON(JSONResponseMixin, BaseDetailView):
    model = Autor  # busca por slug porque la URL trae <slug:slug> (slug_url_kwarg = "slug")

    def get_queryset(self):
        return super().get_queryset().prefetch_related("libros")

    def get_data(self, context):
        autor = context["object"]
        return {
            "id": autor.pk,
            "nombre": autor.nombre,
            "libros": [{"id": libro.pk, "titulo": libro.titulo} for libro in autor.libros.all()],
        }


class ExportarLibrosCSV(FiltrosLibroMixin, BaseListView):
    model = Libro

    def render_to_response(self, context, **response_kwargs):
        respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
        respuesta["Content-Disposition"] = 'attachment; filename="libros.csv"'
        writer = csv.writer(respuesta)
        writer.writerow(["id", "titulo", "isbn", "autor"])
        for libro in context["object_list"]:
            writer.writerow([libro.pk, libro.titulo, libro.isbn, libro.autor.nombre])
        return respuesta
```

```python
# catalogo/urls.py (añadidos): junto a las FBV del módulo 03, para comparar
path("v2/libros/", views.LibroListJSON.as_view(), name="lista_libros_cbv"),
path("v2/libros/exportar/", views.ExportarLibrosCSV.as_view(), name="exportar_libros"),
path("v2/autores/<slug:slug>/", views.AutorDetailJSON.as_view(), name="detalle_autor_cbv"),
```

`JSONResponseMixin` va primero porque define `render_to_response`. `FiltrosLibroMixin` va antes que `BaseListView` porque amplía su `get_queryset`: parte de lo que devuelve `super()` (el `model` de la *view*) y le añade los filtros. `AutorDetailJSON` busca por *slug* sin configurar nada: `BaseDetailView` usa `slug_url_kwarg = "slug"` y `slug_field = "slug"` por defecto.

```python
# catalogo/tests/test_vistas_cbv.py
import datetime as dt

import pytest

from catalogo.models import Autor, Libro

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def datos():
    le_guin = Autor.objects.create(nombre="Ursula K. Le Guin", slug="le-guin")
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    Libro.objects.create(
        titulo="Dune", isbn="9788497593793", autor=herbert, publicado=dt.date(1965, 8, 1)
    )
    Libro.objects.create(
        titulo="Los desposeídos", isbn="9788445076187", autor=le_guin, publicado=dt.date(1974, 5, 1)
    )


def test_lista_cbv_con_los_mismos_filtros(client):
    assert client.get("/catalogo/v2/libros/").json()["count"] == 2
    assert (
        client.get("/catalogo/v2/libros/?desde=1970").json()["results"][0]["titulo"]
        == "Los desposeídos"
    )
    assert client.get("/catalogo/v2/libros/?autor=herbert&q=du").json()["count"] == 1
    assert client.post("/catalogo/v2/libros/").status_code == 405  # BaseListView solo define get


def test_autor_cbv(client):
    r = client.get("/catalogo/v2/autores/le-guin/").json()
    assert r["nombre"] == "Ursula K. Le Guin" and r["libros"][0]["titulo"] == "Los desposeídos"
    assert client.get("/catalogo/v2/autores/nadie/").status_code == 404


def test_exportar_csv_filtrado(client):
    r = client.get("/catalogo/v2/libros/exportar/?autor=herbert")
    assert r["Content-Type"] == "text/csv; charset=utf-8"
    filas = r.content.decode().splitlines()
    assert filas == [
        "id,titulo,isbn,autor",
        f"{Libro.objects.get(titulo='Dune').pk},Dune,9788497593793,Frank Herbert",
    ]
```

🔎 Comprobado: los tres tests pasan. Fíjate en el `405` de la lista: `BaseListView` solo define `get`, así que un POST se rechaza sin escribir nada.

**4. FBV o CBV**: `health` → FBV (una sola cosa, sin *model*); `detalle_libro` con GET/PATCH/DELETE → CBV `View` (un método por verbo); lista y detalle → CBV genéricas (*pagination* y 404 gratis); exportar CSV → CBV, porque reutiliza los filtros de la lista con el *mixin*.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué hace `as_view()` y por qué es un `classmethod`?
2. ¿Se comparte la instancia de una CBV entre *requests*?
3. ¿Qué método sobrescribes para limitar los objetos que ve un usuario, y por qué ahí y no en otro?
4. Explica el flujo de un POST en una `CreateView`.
5. ¿Qué es un *mixin* y por qué va a la izquierda?
6. ¿Cuándo prefieres una FBV a una CBV?
