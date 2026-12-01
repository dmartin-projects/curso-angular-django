# 18 · Django Admin a fondo

> **Objetivo:** convertir el admin en un *backoffice* profesional: listados con filtros y búsqueda eficientes, *inlines*, *actions*, filtros propios, columnas calculadas, *permissions*, *views* propias dentro del admin y personalización visual.
>
> **Documentación oficial:** [El sitio de administración](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/) · [Acciones](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/actions/) · [Filtros](https://docs.djangoproject.com/en/6.1/ref/contrib/admin/filters/)

> El admin es para **personal interno** (bibliotecarios, soporte, operaciones), no para clientes. En el proyecto final (Gastos) **no** se usa: el *backoffice* de soporte, con la revisión de tickets que la IA no ha podido leer bien, es una API propia con pantallas de Angular (módulos 79 y 81; el 79 explica por qué).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada del admin: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Los bibliotecarios necesitan corregir el título de un libro, ver qué préstamos están vencidos, renovar diez de golpe y exportarlos a CSV. **No son clientes**: es personal interno, y no quieres dedicar un *sprint* a construirles pantallas.

Hacerlo a mano es un *backoffice* entero: una tabla paginada con búsqueda y filtros, un *form* por *model* con su validación, *login*, *permissions* por usuario, protección CSRF, un historial de quién cambió qué… para cada *model*.

El **admin de Django** te da todo eso **leyendo tus *models***: con `admin.site.register(Libro)` ya tienes listado, alta, edición y borrado. El trabajo de este módulo es pasar de "funciona" a "un *backoffice* profesional": **declarar** en una clase `ModelAdmin` qué columnas, filtros, búsquedas y acciones quieres (§1-6), **quién** puede hacer qué (§7) y, sobre todo, que el listado **no haga una *query* por fila** (`get_queryset`, §1).

### La idea en una imagen: dos páginas por *model*, configuradas por atributos

Por cada *model* registrado, el admin genera sobre todo dos páginas: el **listado** (*changelist*) y la **edición** (*change form*). Casi todo lo que ves en ellas es un atributo de tu `ModelAdmin`:

![Página de listado del admin con cada zona señalada: search_fields, date_hierarchy, actions, list_display, get_queryset, list_per_page, list_filter](img/18-listado.svg)

![Página de edición del admin con cada zona señalada: fieldsets, readonly_fields, filter_horizontal, collapse, inlines, autocomplete_fields, save_model](img/18-formulario.svg)

- El admin es ***declarative***: no escribes *views* ni *templates*, describes **qué** quieres con atributos (`list_display = [...]`) y Django genera la página.
- Cuando un atributo no basta, hay un **método con el mismo nombre** que puedes sobrescribir: `get_queryset()`, `get_readonly_fields()`, `has_change_permission()`, `save_model()`, `get_urls()`… Reciben la `request`, así que pueden decidir **según el usuario**.
- **`get_queryset()` es la pieza más importante**: todas las columnas leen de él. Una columna que hace `obj.ejemplares.count()` es **una *query* por fila** (N+1); con `annotate()` en `get_queryset()`, el listado hace las mismas *queries* tenga 5 filas o 5.000.
- La página de edición es un `ModelForm` generado (módulo 05) y los *inlines* son *inline formsets*: lo que ya sabes de *forms* sirve aquí.

¿Admin o un *backoffice* propio? La pregunta sale en entrevistas:

| | Admin de Django | *Backoffice* propio (API + *frontend*) |
|---|---|---|
| Coste | Casi gratis | Escribir API y pantallas |
| Para quién | Personal técnico o de confianza | Personal no técnico, o usuarios finales |
| Reglas de negocio | Tienes que acordarte de llamar a tus *services* en cada `ModelAdmin` | Las mismas *views* y *services* que el resto de la app |
| Aspecto y UX (*User Experience*) | Los del admin (personalizables hasta cierto punto) | Los que quieras |

### Pruébalo: el N+1 de una columna calculada

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/18-admin/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `admin_n1.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/18-admin && cd ~/cursos/labs/18-admin
# crea admin_n1.py con el código de abajo
uv run --with "django==6.1.*" python admin_n1.py
```

La mitad del archivo es la configuración mínima que el admin necesita (*apps*, *middleware* y *templates*); lo interesante empieza en `LibroAdmin`:

```python
# admin_n1.py — el listado del admin y sus queries, en un archivo
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(
    DEBUG=True, SECRET_KEY="x", ROOT_URLCONF=__name__, ALLOWED_HOSTS=["*"],
    INSTALLED_APPS=["django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
                    "django.contrib.sessions", "django.contrib.messages", "__main__.Biblio"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    MIDDLEWARE=["django.contrib.sessions.middleware.SessionMiddleware",
                "django.contrib.auth.middleware.AuthenticationMiddleware",
                "django.contrib.messages.middleware.MessageMiddleware"],
    TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
                "OPTIONS": {"context_processors": ["django.template.context_processors.request",
                    "django.contrib.auth.context_processors.auth",
                    "django.contrib.messages.context_processors.messages"]}}],
)
django.setup()

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection, models
from django.db.models import Count
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import path

class Libro(models.Model):
    titulo = models.CharField(max_length=100)
    def __str__(self): return self.titulo

class Ejemplar(models.Model):
    libro = models.ForeignKey(Libro, on_delete=models.CASCADE, related_name="ejemplares")

@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    list_display = ["titulo", "n_ejemplares"]
    search_fields = ["titulo"]
    OPTIMIZADO = False

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(_n=Count("ejemplares")) if self.OPTIMIZADO else qs

    @admin.display(description="Ejemplares")
    def n_ejemplares(self, obj):
        return obj._n if self.OPTIMIZADO else obj.ejemplares.count()  # ← 1 query por fila

urlpatterns = [path("admin/", admin.site.urls)]

call_command("migrate", verbosity=0)
with connection.schema_editor() as editor:
    editor.create_model(Libro); editor.create_model(Ejemplar)
cliente = Client()
cliente.force_login(User.objects.create_superuser("admin", "a@example.com", "x"))

for optimizado in (False, True):
    LibroAdmin.OPTIMIZADO = optimizado
    for n in (5, 50):
        Libro.objects.all().delete()
        for i in range(n):
            Ejemplar.objects.create(libro=Libro.objects.create(titulo=f"Libro {i}"))
        with CaptureQueriesContext(connection) as q:
            r = cliente.get("/admin/biblio/libro/")
        print(f"optimizado={optimizado!s:5}  {n:2} libros → {r.status_code}, {len(q)} queries")
```

```text
optimizado=False   5 libros → 200, 10 queries
optimizado=False  50 libros → 200, 55 queries
optimizado=True    5 libros → 200, 5 queries
optimizado=True   50 libros → 200, 5 queries
```

Lo que tienes que ver:

- **Sin optimizar, las *queries* crecen con las filas**: 5 fijas (la *session*, el usuario, dos `COUNT(*)` y la página) **+ 1 por libro**. Con 50 libros, 55. Con `list_per_page = 100` y una tabla grande, cada carga del listado son cien *queries*.
- **Con `annotate()` en `get_queryset()`, siempre 5.** El número de ejemplares viene en la misma *query* que los libros. (Uno de los dos `COUNT(*)` es el total de la tabla: `show_full_result_count = False` lo quita, §1.)
- El listado **se ve igual** en los dos casos: el N+1 no se nota en desarrollo con diez filas. Por eso el ejercicio del módulo lo comprueba con un *test* que cuenta *queries* (§Ejercicio).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `get_queryset()` con `annotate` / `prefetch_related` | Columnas calculadas sin N+1 | Una *query* por fila en cada carga del listado |
| `search_fields` | Encontrar un registro entre miles | Paginar a mano buscando; y `autocomplete_fields` no funciona sin él |
| `list_filter` / `SimpleListFilter` | "Solo los vencidos", "solo de este género" | Filtrar a ojo |
| `autocomplete_fields` | FK a tablas grandes | Un `<select>` con 50.000 socios que congela el navegador |
| `inlines` | Editar libro y ejemplares en la misma página | Ir y volver entre páginas |
| `actions` (con tus *services*) | Operar sobre muchos a la vez | Editar uno a uno; o con `update()`, saltarte *signals* y reglas |
| `has_*_permission()` | Afinar quién puede añadir, cambiar o borrar | Cualquiera con la *permission* del *model* borra préstamos |
| `get_urls()` + `admin_view()` | Pantallas que no son CRUD (estadísticas) | Una *view* suelta sin *login* de *staff* ni CSRF |

### Dónde lo verás en Gastos

- **En ningún sitio, y a propósito.** Gastos no instala `django.contrib.admin`: el personal de soporte trabaja en un *backoffice* dentro de la app (`/api/v1/backoffice/`, módulo 79, con su pantalla Angular en el módulo 81). El módulo 79 explica por qué, con una tabla como la de arriba.
- Pero las **ideas** son las mismas: *permissions* por *model* y por acción, acciones que llaman a **los mismos *services*** que la API y un registro de quién hizo qué (`RegistroAuditoria`, módulo 72, en lugar del `LogEntry` del admin).
- En la biblioteca de prácticas sí: `catalogo/admin.py` y `prestamos/admin.py` son el ejercicio de este módulo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Añades al listado una columna "nº de préstamos" con <code>obj.prestamos.count()</code>. ¿Qué pasa con 100 filas por página?</summary>

Cien *queries* extra en cada carga (N+1). Se arregla con `annotate(_n=Count("prestamos"))` en `get_queryset()` y `@admin.display(ordering="_n")` para poder ordenar por ella.
</details>

<details>
<summary>2. Una acción del admin "marcar como devueltos" hace <code>queryset.update(estado="devuelto")</code>. ¿Qué problema tiene?</summary>

`update()` va directo a SQL: no llama a `save()`, no dispara *signals* y se salta tu lógica (liberar el ejemplar, notificar…). Usa el *service* de dominio en un bucle, como en §6.
</details>

<details>
<summary>3. Cada bibliotecario solo debe ver los préstamos de su sede. ¿Qué método sobrescribes?</summary>

`get_queryset(request)`: filtras por `request.user`. Como todas las páginas (listado, edición, acciones) parten de él, nadie ve ni toca lo de otra sede (§7).
</details>

<details>
<summary>4. ¿Por qué no darías acceso al admin a los socios de la biblioteca?</summary>

Es una herramienta para personal de confianza: expone los *models* casi tal cual, las reglas de negocio dependen de que te acuerdes de llamar a tus *services* y su superficie de ataque es una URL más. Para usuarios finales, una API y un *frontend* propios.
</details>

> **Ahora sí, el detalle.** El listado y su `get_queryset` (§1), el *form* de edición (§2), *inlines* (§3), FK con muchas opciones (§4), filtros propios (§5), acciones (§6), *permissions* y *hooks* de guardado (§7), *views* propias dentro del admin (§8), personalización (§9) y seguridad (§10).

---

## 1. Registro y listado (*changelist*)

> 📁 De aquí a §8, cada bloque es **un fragmento** de la misma clase: `LibroAdmin` en `catalogo/admin.py` y `PrestamoAdmin` en `prestamos/admin.py`. Un *model* solo se registra una vez: si pegas dos fragmentos con su `@admin.register`, Django lanza `AlreadyRegistered`. Ve sumando atributos y métodos a una sola clase; las clases enteras están en la solución del ejercicio.

```python
# catalogo/admin.py
from django.contrib import admin
from django.db.models import Count, Exists, OuterRef

from .models import Autor, Autoria, Ejemplar, Genero, Libro


@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    list_display = ["titulo", "isbn", "lista_autores", "publicado", "n_ejemplares", "disponible"]
    list_display_links = ["titulo"]
    list_filter = ["generos", ("publicado", admin.DateFieldListFilter)]
    search_fields = ["titulo", "isbn", "autores__nombre"]
    search_help_text = "Busca por título, ISBN o autor"
    date_hierarchy = "publicado"
    ordering = ["titulo"]
    list_per_page = 50
    show_full_result_count = False        # evita un COUNT(*) caro en tablas enormes

    def get_queryset(self, request):
        # Un número fijo de consultas para todo el listado: sin N+1
        disponible = Ejemplar.objects.filter(libro=OuterRef("pk"), estado=Ejemplar.Estado.DISPONIBLE)
        return (super().get_queryset(request)
                .prefetch_related("autores")
                .annotate(_n_ejemplares=Count("ejemplares", distinct=True),   # abajo, por qué distinct
                          _disponible=Exists(disponible)))

    @admin.display(description="Autores")
    def lista_autores(self, obj):
        return ", ".join(a.nombre for a in obj.autores.all())   # usa el prefetch

    @admin.display(description="Ejemplares", ordering="_n_ejemplares")
    def n_ejemplares(self, obj):
        return obj._n_ejemplares

    @admin.display(description="Disponible", boolean=True, ordering="_disponible")
    def disponible(self, obj):
        return obj._disponible      # ⚠️ no "tiene ejemplares": tiene alguno DISPONIBLE
```

- **`get_queryset` es la clave de la *performance* del admin.** Cada columna calculada que lea relaciones sin precargar (*prefetch*) es un N+1 en cada página.
- `@admin.display(ordering=...)` permite ordenar por una columna calculada si está anotada.
- `distinct=True` en el `Count`: al buscar por `autores__nombre` o filtrar por `generos`, el admin añade un `JOIN` que repite cada libro una vez por autor o por género. Sin `distinct`, un libro con 2 autores y 3 ejemplares contaría 6 ejemplares (la trampa del módulo 07 §7).
- Con `list_select_related = False` (el valor por defecto), si `list_display` tiene alguna FK el admin hace `select_related` solo. Desde Django 6.1 trae **solo las FK que aparecen en `list_display`** (antes, todas las FK del *model*), y solo ese primer salto: para `ejemplar__libro` hay que indicarlo. `list_select_related = True` (todas las FK) está *deprecated* en 6.1: indica la lista de *fields*.
- `search_fields` admite prefijos: `"^titulo"` (empieza por), `"=isbn"` (exacto), `"@sinopsis"` (*full-text search* en PostgreSQL).

## 2. *Form* de edición (*change form*)

```python
@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    ...
    fieldsets = [
        (None, {"fields": ["titulo", "isbn", "sinopsis"]}),
        ("Clasificación", {"fields": ["generos", "publicado", "paginas"]}),
        ("Metadatos", {"fields": ["metadatos", "creado", "actualizado"], "classes": ["collapse"]}),
    ]
    readonly_fields = ["creado", "actualizado"]
    filter_horizontal = ["generos"]                  # selector cómodo para M2M (sin through model)
    autocomplete_fields = []                         # sección 4
    prepopulated_fields = {}                         # {"slug": ["nombre"]} en Autor
    save_on_top = True
```

Cambiar dinámicamente según el usuario o el objeto:

```python
    def get_readonly_fields(self, request, obj=None):
        if obj and not request.user.is_superuser:
            return [*self.readonly_fields, "isbn"]     # el ISBN no se toca tras crear
        return self.readonly_fields
```

## 3. *Inlines*: editar objetos relacionados en la misma página

```python
class AutoriaInline(admin.TabularInline):        # en filas
    model = Autoria
    extra = 0
    min_num = 1                                   # al menos un autor
    autocomplete_fields = ["autor"]


class EjemplarInline(admin.StackedInline):       # en bloques
    model = Ejemplar
    extra = 0
    fields = ["codigo", "estado"]
    show_change_link = True                       # enlace a su página completa


@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    ...  # lo de los fragmentos anteriores
    inlines = [AutoriaInline, EjemplarInline]
```

Por debajo, los *inlines* son *inline formsets* (módulo 05). Para *generic relations* existe `GenericTabularInline` (módulo 17).

## 4. Relaciones con muchas opciones: `autocomplete_fields` y `raw_id_fields`

Un `<select>` con 50.000 socios bloquea el navegador.

```python
@admin.register(Autor)
class AutorAdmin(admin.ModelAdmin):
    search_fields = ["nombre"]                     # obligatorio para usarlo en autocomplete
    prepopulated_fields = {"slug": ["nombre"]}


@admin.register(Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    autocomplete_fields = ["socio", "ejemplar"]    # select con búsqueda por AJAX
    # raw_id_fields = ["socio"]                    # alternativa: un input con el id y una lupa
```

`search_fields` se pone en el `ModelAdmin` **del *model* al que apunta la FK**, no en el que tiene el `autocomplete_fields`. `["socio"]` busca con los `search_fields` del admin de `Usuario` (módulo 12) y `["ejemplar"]`, con los de `EjemplarAdmin`. Si ese *model* no está registrado en el admin, Django no arranca (`admin.E039`); si está registrado sin `search_fields`, tampoco (`admin.E040`). `raw_id_fields` no necesita nada de eso: muestra el id en un `<input>` con una lupa que abre el listado del otro *model*. Úsalo cuando ese *model* no tenga una búsqueda útil.

## 5. Filtros propios (`SimpleListFilter`)

```python
from datetime import timedelta

from django.utils import timezone


class RetrasoFilter(admin.SimpleListFilter):
    title = "situación"
    parameter_name = "situacion"

    def lookups(self, request, model_admin):
        return [
            ("en_plazo", "En plazo"),
            ("vencido", "Vencido"),
            ("muy_vencido", "Vencido > 30 días"),
        ]

    def queryset(self, request, queryset):
        ahora = timezone.now()
        activos = queryset.filter(estado="activo")
        match self.value():
            case "en_plazo":
                return activos.filter(fecha_limite__gte=ahora)
            case "vencido":
                return activos.filter(fecha_limite__lt=ahora)
            case "muy_vencido":
                return activos.filter(fecha_limite__lt=ahora - timedelta(days=30))
        return queryset


@admin.register(Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    ...  # lo de los fragmentos anteriores
    list_display = ["ejemplar", "socio", "fecha_inicio", "fecha_limite", "estado"]
    list_filter = [RetrasoFilter, "estado", ("socio", admin.RelatedOnlyFieldListFilter)]
    list_select_related = ["ejemplar__libro", "socio"]
```

- `parameter_name` es el parámetro de la URL (`?situacion=vencido`).
- `lookups()` devuelve pares (valor en la URL, texto que ve el usuario).
- `queryset()` recibe el *QuerySet* del listado y devuelve el filtrado; `self.value()` es el valor elegido, o `None` si no hay filtro.

Otros filtros incluidos: `EmptyFieldListFilter` (vacío / no vacío), `RelatedOnlyFieldListFilter` (solo opciones que aparecen en los datos), `ChoicesFieldListFilter`, `AllValuesFieldListFilter`.

## 6. *Actions*

Operaciones sobre los objetos seleccionados del listado:

```python
from django.contrib import admin, messages

from . import services


@admin.register(Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    ...  # lo de los fragmentos anteriores
    actions = ["renovar", "marcar_devueltos"]

    @admin.action(description="Renovar los préstamos seleccionados",
                  permissions=["renovar"])                          # requiere has_renovar_permission
    def renovar(self, request, queryset):
        renovados, rechazados = 0, []
        for prestamo in queryset:
            try:
                services.renovar(prestamo)      # la regla del service: activo y en plazo
                renovados += 1
            except services.PrestamoNoRenovable as error:
                rechazados.append(f"{prestamo}: {error}")
        if renovados:
            self.message_user(request, f"{renovados} préstamos renovados.", messages.SUCCESS)
        for motivo in rechazados:
            self.message_user(request, motivo, messages.WARNING)

    def has_renovar_permission(self, request):
        return request.user.has_perm("prestamos.renovar_prestamo")

    @admin.action(description="Marcar como devueltos")
    def marcar_devueltos(self, request, queryset):
        for prestamo in queryset.filter(estado="activo"):
            services.devolver(prestamo)      # usa el servicio: signals, ejemplar, notificaciones…
        self.message_user(request, "Préstamos devueltos.")
```

- `@admin.action(permissions=[...])` oculta la *action* a quien no tiene *permission*.
- **Usa tus *services* dentro de las *actions*** cuando la operación tiene lógica: un `update()` directo se salta *signals* y reglas. `renovar` llama al mismo `services.renovar()` que el enlace firmado (módulo 13) y la CBV (módulo 14): un préstamo vencido no se renueva desde ningún sitio, y el admin dice cuáles ha rechazado y por qué en vez de ignorarlos en silencio.
- Una *action* puede devolver una *response*: una página de confirmación intermedia o un archivo (exportar CSV).
- Desde Django 6.1, `@admin.action(location=...)` decide si la *action* aparece en el listado, en el *form* del objeto o en ambos, y `description_plural` personaliza el texto en plural.
- *Actions* para todo el sitio: `admin.site.add_action(funcion)`. Quitar la de borrar: `admin.site.disable_action("delete_selected")`.

## 7. *Permissions* en el admin

Para entrar hace falta `is_staff = True`; una vez dentro, cada usuario ve solo los *models* de los que tiene alguna *permission* (un *superuser*, todos). El admin respeta las *permissions* `add/change/delete/view` del *model*. Para afinar:

```python
class PrestamoAdmin(admin.ModelAdmin):
    ...  # lo de los fragmentos anteriores
    def has_delete_permission(self, request, obj=None):
        return False                                   # los préstamos no se borran nunca

    def has_change_permission(self, request, obj=None):
        if obj and obj.estado == "devuelto":
            return False                               # un préstamo cerrado no se edita
        return super().has_change_permission(request, obj)

    def get_queryset(self, request):                   # cada bibliotecario ve su sede
        qs = super().get_queryset(request)
        if request.user.has_perm("prestamos.ver_estadisticas"):
            return qs
        # imagina una biblioteca con varias sedes (Ejemplar.sede y Usuario.sede, que la nuestra no tiene)
        return qs.filter(ejemplar__sede=request.user.sede)
```

Es el mismo `PrestamoAdmin` que adelantó el módulo 14 (§5). Como la biblioteca no tiene sedes, este `get_queryset` no está en la solución.

*Hooks* para guardar con lógica:

```python
    def save_model(self, request, obj, form, change):
        if not change:
            obj.creado_por = request.user   # un campo imaginario: Prestamo no lo tiene
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)   # M2M e inlines ya guardados aquí
```

## 8. *Views* propias dentro del admin

Para pantallas que no son un CRUD (un *dashboard* de estadísticas, un importador):

```python
from django.template.response import TemplateResponse
from django.urls import path


@admin.register(Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    ...  # lo de los fragmentos anteriores
    change_list_template = "admin/prestamos/prestamo_change_list.html"   # añade un botón

    def get_urls(self):
        propias = [
            path("estadisticas/", self.admin_site.admin_view(self.estadisticas_view),
                 name="prestamos_prestamo_estadisticas"),
        ]
        return propias + super().get_urls()             # primero: <path:object_id>/ capturaría estadisticas/

    def estadisticas_view(self, request):
        contexto = {
            **self.admin_site.each_context(request),       # cabecera, menú, permisos
            "title": "Estadísticas de préstamos",
            "por_mes": Prestamo.objects.annotate(mes=TruncMonth("fecha_inicio"))
                       .values("mes").annotate(total=Count("id")).order_by("mes"),
        }
        return TemplateResponse(request, "admin/prestamos/estadisticas.html", contexto)
```

Las propias van primero porque el admin tiene un *pattern* `<path:object_id>/` que capturaría `estadisticas/` como si fuera un id (gana el primero que encaja, módulo 02). El botón lo pone la plantilla:

```django
{# templates/admin/prestamos/prestamo_change_list.html #}
{% extends "admin/change_list.html" %}
{% block object-tools-items %}
  <li><a href="{% url 'admin:prestamos_prestamo_estadisticas' %}">Estadísticas</a></li>
  {{ block.super }}
{% endblock %}
```

```html
{# templates/admin/prestamos/estadisticas.html #}
{% extends "admin/base_site.html" %}
{% block content %}
  <table>
    {% for fila in por_mes %}<tr><td>{{ fila.mes|date:"F Y" }}</td><td>{{ fila.total }}</td></tr>{% endfor %}
  </table>
{% endblock %}
```

`admin_view()` añade la comprobación de que el usuario es *staff* y la protección CSRF.

## 9. Personalización visual y del sitio

```python
# config/urls.py
admin.site.site_header = "Biblioteca · Administración"
admin.site.site_title = "Biblioteca"
admin.site.index_title = "Panel de gestión"
```

- Sobrescribe *templates* creando `templates/admin/base_site.html` (`{% extends "admin/base.html" %}` y cambia *blocks*).
- Un `AdminSite` propio permite tener **varios admins** (por ejemplo, uno para soporte con menos *models*).
- *Proxy models* (módulo 06) para tener secciones distintas del mismo *model* ("Préstamos vencidos").

## 10. Seguridad del admin

- Cambia la URL (`path("gestion-7f3a/", admin.site.urls)`): no es seguridad real, pero reduce el ruido de *bots*.
- Limita los intentos de *login* (`django-axes`) y, si puedes, accede solo por VPN o *allowlist* de IPs.
- Activa el *two-factor authentication* (2FA, `django-otp`) para el personal.
- El historial (`LogEntry`) registra quién cambió qué desde el admin.

---

## ❌ Errores típicos

- Columnas calculadas que provocan N+1 (no sobrescribir `get_queryset`).
- `<select>` gigantes en FK con muchos registros (usa `autocomplete_fields`).
- *Actions* con `update()` que se saltan la *business logic*.
- Dar acceso al admin a usuarios finales.
- *Templates* de *views* propias sin `each_context` (la página pierde el *header* y el menú).

---

## 🏋️ Ejercicio

1. Configura el admin completo de `Libro` (con *inlines* de autoría y ejemplares), `Autor`, `Ejemplar` y `Prestamo`.
2. Comprueba con django-debug-toolbar (módulo 30) o `connection.queries` que el listado de libros hace un número constante de *queries*.
3. Añade el filtro `RetrasoFilter` y las *actions* `renovar` (con *permission*) y `exportar_csv`.
4. Crea la *view* "Estadísticas" dentro del admin con préstamos por mes y los 10 libros más prestados.

<details>
<summary>Solución</summary>

**1 y 2.**

```python
# catalogo/admin.py
from django.contrib import admin
from django.db.models import Count, Exists, OuterRef

from .models import Autor, Ejemplar, Genero, Libro


class AutoriaInline(admin.TabularInline):  # en filas
    model = Libro.autores.through
    extra = 0
    min_num = 1  # al menos un autor
    autocomplete_fields = ["autor"]


class EjemplarInline(admin.StackedInline):  # en bloques
    model = Ejemplar
    extra = 0
    fields = ["codigo", "estado"]
    show_change_link = True  # enlace a su página completa


@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    list_display = ["titulo", "isbn", "lista_autores", "publicado", "n_ejemplares", "disponible"]
    list_display_links = ["titulo"]
    list_filter = ["generos", ("publicado", admin.DateFieldListFilter)]
    search_fields = ["titulo", "isbn", "autores__nombre"]
    search_help_text = "Busca por título, ISBN o autor"
    date_hierarchy = "publicado"
    ordering = ["titulo"]
    list_per_page = 50
    show_full_result_count = False  # evita un COUNT(*) caro en tablas enormes
    inlines = [AutoriaInline, EjemplarInline]
    fieldsets = [
        (None, {"fields": ["titulo", "isbn", "sinopsis"]}),
        ("Clasificación", {"fields": ["generos", "publicado", "paginas", "etiquetas"]}),
        ("Metadatos", {"fields": ["metadatos", "creado", "actualizado"], "classes": ["collapse"]}),
    ]
    readonly_fields = ["creado", "actualizado"]
    filter_horizontal = ["generos"]
    save_on_top = True

    def get_queryset(self, request):
        # Un número fijo de consultas para todo el listado: sin N+1
        disponible = Ejemplar.objects.filter(
            libro=OuterRef("pk"), estado=Ejemplar.Estado.DISPONIBLE
        )
        return (
            super()
            .get_queryset(request)
            .prefetch_related("autores")
            .annotate(
                _n_ejemplares=Count("ejemplares", distinct=True),
                _disponible=Exists(disponible),
            )
        )

    @admin.display(description="Autores")
    def lista_autores(self, obj):
        return ", ".join(a.nombre for a in obj.autores.all())  # usa el prefetch

    @admin.display(description="Ejemplares", ordering="_n_ejemplares")
    def n_ejemplares(self, obj):
        return obj._n_ejemplares

    @admin.display(description="Disponible", boolean=True, ordering="_disponible")
    def disponible(self, obj):
        return obj._disponible

    def get_readonly_fields(self, request, obj=None):
        if obj and not request.user.is_superuser:
            return [*self.readonly_fields, "isbn"]  # el ISBN no se toca tras crear
        return self.readonly_fields


@admin.register(Autor)
class AutorAdmin(admin.ModelAdmin):
    list_display = ["nombre", "apellidos", "slug"]
    search_fields = ["nombre", "apellidos"]  # obligatorio para usarlo en autocomplete
    prepopulated_fields = {"slug": ["nombre"]}


@admin.register(Ejemplar)
class EjemplarAdmin(admin.ModelAdmin):
    list_display = ["codigo", "libro", "estado"]
    list_filter = ["estado"]
    search_fields = ["codigo", "libro__titulo"]
    autocomplete_fields = ["libro"]


@admin.register(Genero)
class GeneroAdmin(admin.ModelAdmin):
    list_display = ["nombre", "padre"]
    search_fields = ["nombre"]
```

`AutoriaInline` usa `Libro.autores.through` (es `Autoria`): lo mismo, sin importar el *through model*.

**3 y 4.**

```python
# prestamos/admin.py
import csv
from datetime import timedelta

from django.contrib import admin, messages
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone

from catalogo.models import Libro

from . import services
from .models import Multa, Prestamo, PrestamoActivo


class RetrasoFilter(admin.SimpleListFilter):
    title = "situación"
    parameter_name = "situacion"

    def lookups(self, request, model_admin):
        return [
            ("en_plazo", "En plazo"),
            ("vencido", "Vencido"),
            ("muy_vencido", "Vencido > 30 días"),
        ]

    def queryset(self, request, queryset):
        ahora = timezone.now()
        activos = queryset.filter(estado="activo")
        match self.value():
            case "en_plazo":
                return activos.filter(fecha_limite__gte=ahora)
            case "vencido":
                return activos.filter(fecha_limite__lt=ahora)
            case "muy_vencido":
                return activos.filter(fecha_limite__lt=ahora - timedelta(days=30))
        return queryset


@admin.register(Prestamo)
class PrestamoAdmin(admin.ModelAdmin):
    list_display = ["ejemplar", "socio", "fecha_inicio", "fecha_limite", "estado"]
    list_filter = [RetrasoFilter, "estado", ("socio", admin.RelatedOnlyFieldListFilter)]
    list_select_related = ["ejemplar__libro", "socio"]
    autocomplete_fields = ["socio", "ejemplar"]
    actions = ["renovar", "marcar_devueltos", "exportar_csv"]
    change_list_template = "admin/prestamos/prestamo_change_list.html"  # añade un botón

    @admin.action(description="Renovar los préstamos seleccionados", permissions=["renovar"])
    def renovar(self, request, queryset):
        renovados, rechazados = 0, []
        for prestamo in queryset:
            try:
                services.renovar(prestamo)  # la regla del service: activo y en plazo
                renovados += 1
            except services.PrestamoNoRenovable as error:
                rechazados.append(f"{prestamo}: {error}")
        if renovados:
            self.message_user(request, f"{renovados} préstamos renovados.", messages.SUCCESS)
        for motivo in rechazados:
            self.message_user(request, motivo, messages.WARNING)

    def has_renovar_permission(self, request):
        return request.user.has_perm("prestamos.renovar_prestamo")

    @admin.action(description="Marcar como devueltos")
    def marcar_devueltos(self, request, queryset):
        for prestamo in queryset.filter(estado="activo"):
            services.devolver(prestamo)  # el servicio: ejemplar disponible, signal prestamo_devuelto…
        self.message_user(request, "Préstamos devueltos.")

    @admin.action(description="Exportar a CSV")
    def exportar_csv(self, request, queryset):
        respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
        respuesta["Content-Disposition"] = 'attachment; filename="prestamos.csv"'
        writer = csv.writer(respuesta)
        writer.writerow(["Libro", "Ejemplar", "Socio", "Inicio", "Límite", "Estado"])
        for p in queryset.select_related("ejemplar__libro", "socio"):
            writer.writerow(
                [
                    p.ejemplar.libro.titulo,
                    p.ejemplar.codigo,
                    p.socio.email,
                    p.fecha_inicio.date(),
                    p.fecha_limite.date(),
                    p.get_estado_display(),
                ]
            )
        return respuesta

    def has_delete_permission(self, request, obj=None):
        return False  # los préstamos no se borran nunca

    def get_urls(self):
        propias = [
            path(
                "estadisticas/",
                self.admin_site.admin_view(self.estadisticas_view),
                name="prestamos_prestamo_estadisticas",
            ),
        ]
        return propias + super().get_urls()  # primero: <path:object_id>/ capturaría estadisticas/

    def estadisticas_view(self, request):
        contexto = {
            **self.admin_site.each_context(request),  # cabecera, menú, permisos
            "title": "Estadísticas de préstamos",
            "por_mes": Prestamo.objects.annotate(mes=TruncMonth("fecha_inicio"))
            .values("mes")
            .annotate(total=Count("id"))
            .order_by("mes"),
            "mas_prestados": Libro.objects.annotate(n=Count("ejemplares__prestamos"))
            .filter(n__gt=0)
            .order_by("-n", "titulo")[:10],
        }
        return TemplateResponse(request, "admin/prestamos/estadisticas.html", contexto)


admin.site.register(Multa)


@admin.register(PrestamoActivo)
class PrestamoActivoAdmin(admin.ModelAdmin):
    list_display = ["ejemplar", "socio", "fecha_limite"]
```

```html
{# templates/admin/prestamos/estadisticas.html #}
{% extends "admin/base_site.html" %}
{% block content %}
  <h2>Préstamos por mes</h2>
  <table>
    {% for fila in por_mes %}<tr><td>{{ fila.mes|date:"F Y" }}</td><td>{{ fila.total }}</td></tr>{% endfor %}
  </table>
  <h2>Los 10 libros más prestados</h2>
  <table>
    {% for libro in mas_prestados %}<tr><td>{{ libro.titulo }}</td><td>{{ libro.n }}</td></tr>{% endfor %}
  </table>
{% endblock %}
```

```html
{# templates/admin/prestamos/prestamo_change_list.html #}
{% extends "admin/change_list.html" %}
{% block object-tools-items %}
  <li><a href="{% url 'admin:prestamos_prestamo_estadisticas' %}">Estadísticas</a></li>
  {{ block.super }}
{% endblock %}
```

Y el *site header*, al final de `config/urls.py` (sección 9).

**Comprobado** con *tests* que recorren el admin como lo haría un bibliotecario:

```python
# prestamos/tests/test_admin.py
"""Ejercicio del módulo 18."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


def crear_libros(n, desde=0):
    herbert, _ = Autor.objects.get_or_create(nombre="Frank Herbert", slug="herbert")
    for i in range(desde, desde + n):
        libro = Libro.objects.create(titulo=f"Libro {i:03d}", isbn=f"97884{i:08d}")
        libro.autores.add(herbert)
        Ejemplar.objects.create(libro=libro, codigo=f"E{i}")


@pytest.fixture
def admin_client(client):
    client.force_login(Usuario.objects.create_superuser("admin@example.com", "x"))
    return client


def test_listado_de_libros_con_consultas_constantes(admin_client):
    crear_libros(3)
    with CaptureQueriesContext(connection) as pocos:
        assert admin_client.get("/admin/catalogo/libro/").status_code == 200
    crear_libros(30, desde=3)
    with CaptureQueriesContext(connection) as muchos:
        r = admin_client.get("/admin/catalogo/libro/")
    assert b"Frank Herbert" in r.content
    assert len(pocos) == len(muchos)  # no crece con el número de libros


def test_paginas_del_admin(admin_client):
    crear_libros(1)
    libro = Libro.objects.get()
    for url in [
        "/admin/catalogo/libro/add/",
        f"/admin/catalogo/libro/{libro.pk}/change/",
        "/admin/catalogo/autor/",
        "/admin/catalogo/ejemplar/",
        "/admin/prestamos/prestamo/",
        "/admin/prestamos/prestamo/?situacion=vencido",
        "/admin/prestamos/prestamo/estadisticas/",
    ]:
        assert admin_client.get(url).status_code == 200, url


@pytest.fixture
def prestamos():
    crear_libros(2)
    socio = Usuario.objects.create_user("ana@example.com")
    ahora = timezone.now()
    e1, e2 = Ejemplar.objects.order_by("codigo")
    vencido = Prestamo.objects.create(
        ejemplar=e1,
        socio=socio,
        fecha_inicio=ahora - timedelta(days=60),
        fecha_limite=ahora - timedelta(days=39),
    )
    en_plazo = Prestamo.objects.create(
        ejemplar=e2, socio=socio, fecha_limite=ahora + timedelta(days=10)
    )
    return vencido, en_plazo


def accion(client, nombre, prestamos):
    return client.post(
        "/admin/prestamos/prestamo/",
        {"action": nombre, "_selected_action": [p.pk for p in prestamos]},
    )


def test_filtro_de_retraso(admin_client, prestamos):
    vencido, en_plazo = prestamos
    r = admin_client.get("/admin/prestamos/prestamo/?situacion=muy_vencido")
    assert list(r.context["cl"].result_list) == [vencido]
    r = admin_client.get("/admin/prestamos/prestamo/?situacion=en_plazo")
    assert list(r.context["cl"].result_list) == [en_plazo]


def test_acciones(admin_client, prestamos):
    vencido, en_plazo = prestamos
    limite, limite_vencido = en_plazo.fecha_limite, vencido.fecha_limite
    r = accion(admin_client, "renovar", [en_plazo, vencido])
    en_plazo.refresh_from_db()
    vencido.refresh_from_db()
    assert en_plazo.fecha_limite == limite + Prestamo.DURACION
    assert vencido.fecha_limite == limite_vencido  # la regla del service: vencido no se renueva
    avisos = [str(m) for m in r.wsgi_request._messages]
    assert "1 préstamos renovados." in avisos
    assert any("vencido no se renueva" in aviso for aviso in avisos)

    r = accion(admin_client, "exportar_csv", [vencido, en_plazo])
    filas = r.content.decode().splitlines()
    assert filas[0] == "Libro,Ejemplar,Socio,Inicio,Límite,Estado" and len(filas) == 3

    accion(admin_client, "marcar_devueltos", [vencido])
    vencido.refresh_from_db()
    assert vencido.estado == "devuelto" and vencido.ejemplar.estado == "disponible"


def test_renovar_solo_con_permiso(client, prestamos):
    staff = Usuario.objects.create_user("staff@example.com", is_staff=True)
    staff.groups.add(Group.objects.get(name="socios"))  # sin renovar_prestamo ni view_prestamo
    client.force_login(staff)
    assert client.get("/admin/prestamos/prestamo/").status_code == 403  # ni siquiera ve la lista
    staff.groups.add(Group.objects.get(name="bibliotecarios"))
    r = client.get("/admin/prestamos/prestamo/")
    acciones = [valor for valor, _ in r.context["action_form"].fields["action"].choices]
    assert "renovar" in acciones
    assert "delete_selected" not in acciones  # has_delete_permission = False
```

```text
$ uv run pytest -q
67 passed
```

- **Punto 2 sin herramientas externas**: el listado con 3 libros y con 33 hace **el mismo número de *queries***. Si alguien añade una columna que lea `obj.ejemplares.count()`, el *test* falla.
- `r.context["cl"].result_list` son las filas que el admin muestra: así se comprueba el filtro sin leer HTML.
- Un usuario *staff* sin `view_prestamo` recibe **403** en el listado: el admin respeta las *permissions* del módulo 14.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo optimizas un listado del admin con columnas calculadas?
2. ¿Diferencia entre `autocomplete_fields` y `raw_id_fields`?
3. ¿Cómo limitarías los objetos que ve cada usuario en el admin?
4. ¿Cómo añadirías una página propia dentro del admin?
5. ¿Por qué una *action* del admin debería usar el *domain service* en vez de `update()`?
