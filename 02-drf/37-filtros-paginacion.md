# 37 · *Filtering*, *search*, *ordering* y *pagination*

> **Objetivo:** que Angular pueda pedir exactamente lo que necesita (`/gastos/?categoria=3&fecha_after=2026-10-01&search=mercadona&ordering=-importe&page=2`) de forma segura y eficiente: **django-filter** con `FilterSet`, `SearchFilter` (incluido el *search* sin acentos de DRF 3.18), `OrderingFilter`, y los tres *paginators* (por página, *limit/offset* y por *cursor* para el *infinite scroll*).
>
> **Documentación oficial:** [Filtering](https://www.django-rest-framework.org/api-guide/filtering/) · [Pagination](https://www.django-rest-framework.org/api-guide/pagination/) · [django-filter](https://django-filter.readthedocs.io/) · [Integración con DRF](https://django-filter.readthedocs.io/en/stable/guide/rest_framework.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y basta con el módulo 34 (*generic views*): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla de movimientos de Gastos. Un hogar con cinco años de datos tiene 20.000 movimientos, y Angular quiere **solo** "los de comida de este año, que contengan *mercadona*, del más caro al más barato, de 20 en 20". Todo eso viaja en la *query string*:

```text
GET /api/v1/hogares/1/movimientos/?categoria=3&fecha_after=2026-01-01&search=mercadona&ordering=-importe&page=2
```

Hacerlo a mano en la *view* es leer `request.query_params`, convertir cada valor (¿y si la fecha es "ayer"? → 500), construir el `filter()`, el `order_by()`, cortar la página, calcular el total y los enlaces "siguiente" y "anterior"… en cada listado. Y con dos trampas de *security*:

1. **Filtrar por un id ajeno.** `?categoria=57` (de otro hogar) no debe enseñar nada, ni siquiera confirmar que esa categoría existe.
2. **Ordenar por lo que no ves.** Si dejas `?ordering=` libre, ordenar por un *field* oculto (el coste, una nota interna) permite deducir su valor sin verlo.

DRF lo resuelve con tres ***filter backends*** (`DjangoFilterBackend` para filtrar por *field*, `SearchFilter` para buscar texto, `OrderingFilter` para ordenar) y un ***paginator*** (`PageNumberPagination`, `LimitOffsetPagination` o `CursorPagination`). Tú declaras **qué se permite**; DRF lee, valida y aplica.

### La idea en una imagen: un *pipeline* sobre el `QuerySet`

![list() es un pipeline sobre el QuerySet](img/37-pipeline.svg)

- **Todo empieza en `get_queryset()`**, que ya está limitado a lo que el usuario puede ver (módulo 36). Cada *backend* recibe el `QuerySet` del anterior y **solo puede reducirlo**: ningún parámetro te enseña datos ajenos.
- **Nada toca la BD hasta el *paginator***: los *backends* solo encadenan `filter()` y `order_by()` sobre un `QuerySet` *lazy*. La *query* sale ya filtrada, ordenada y con su `LIMIT`.
- **Tú declaras lo permitido** en la *view*: `filterset_fields` o `filterset_class`, `search_fields`, `ordering_fields`. Lo que no está, se ignora (o da 400 si el valor es inválido).
- **El *paginator* cambia la forma de la *response***: de `[...]` a `{"count", "next", "previous", "results"}`. Angular tiene que saberlo (módulo 55).

¿Qué *paginator* elegir? Depende de qué pasa cuando entran datos nuevos mientras el usuario pasa páginas:

![Offset frente a cursor](img/37-cursor.svg)

| | `PageNumberPagination` | `LimitOffsetPagination` | `CursorPagination` |
|---|---|---|---|
| La URL dice | `?page=3` | `?limit=20&offset=40` | `?cursor=cD0yMDI2…` (opaco) |
| Ir a la página N / total | Sí / Sí (`COUNT(*)`) | Sí / Sí (`COUNT(*)`) | No / No |
| Coste de la página 500 | Crece (`OFFSET` lee y descarta) | Crece | Constante (*index*) |
| Si entran filas nuevas | Repetidos o saltados | Repetidos o saltados | Estable, si el primer campo del orden es casi único |
| Úsalo para | Tablas con paginador | Clientes que piden trozos de tamaño variable | *Infinite scroll*, *feeds*, movimientos |

### Pruébalo: un listado con filtros, búsqueda, orden y páginas

Un `ListAPIView` con los tres *backends* y un *paginator* de 2 en 2 (máximo 3), sobre cinco movimientos.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/37-listado/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `listado_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/37-listado && cd ~/cursos/labs/37-listado
# crea listado_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" --with "django-filter==26.*" python listado_lab.py
```

```python
# listado_lab.py: filtros, búsqueda, orden y paginación sobre el mismo listado
import logging
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x", ALLOWED_HOSTS=["*"], INSTALLED_APPS=[
        "django.contrib.auth", "django.contrib.contenttypes", "rest_framework", "django_filters", "__main__"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()
logging.disable()
from django.db import connection, models
from django.urls import path
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, generics, pagination, permissions, serializers
from rest_framework.test import APIClient

class Movimiento(models.Model):
    concepto = models.CharField(max_length=50)
    categoria = models.CharField(max_length=20)
    importe = models.DecimalField(max_digits=8, decimal_places=2)

class MovimientoSerializer(serializers.ModelSerializer):
    class Meta:
        model, fields = Movimiento, ["id", "concepto", "importe"]

class Paginacion(pagination.PageNumberPagination):
    page_size, page_size_query_param, max_page_size = 2, "page_size", 3

class Movimientos(generics.ListAPIView):
    queryset = Movimiento.objects.all()                    # en la vida real: solo los tuyos
    serializer_class = MovimientoSerializer
    permission_classes = [permissions.AllowAny]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = {"categoria": ["exact"], "importe": ["gte"]}
    search_fields = ["concepto"]
    ordering_fields = ["importe"]                          # 🔐 lista blanca
    ordering = ["id"]
    pagination_class = Paginacion

urlpatterns = [path("movimientos/", Movimientos.as_view())]
with connection.schema_editor() as editor:
    editor.create_model(Movimiento)
for c, cat, imp in [("Mercadona", "comida", 45), ("Mercadona", "comida", 80), ("Taxi", "transporte", 12),
                    ("Lidl", "comida", 23), ("Mercadona online", "comida", 61)]:
    Movimiento.objects.create(concepto=c, categoria=cat, importe=imp)

api = APIClient()
for q in ["?categoria=comida&search=mercadona&ordering=-importe",
          "?categoria=comida&search=mercadona&ordering=-importe&page=2",
          "?importe__gte=mucho", "?ordering=-categoria", "?page_size=1000"]:
    r = api.get("/movimientos/" + q)
    datos = r.json()
    if "results" in datos:                                 # sin next/previous, para que quepa
        datos = {"count": datos["count"], "results": [(m["concepto"], m["importe"]) for m in datos["results"]]}
    print(q, "\n   →", r.status_code, datos)
```

```text
?categoria=comida&search=mercadona&ordering=-importe
   → 200 {'count': 3, 'results': [('Mercadona', '80.00'), ('Mercadona online', '61.00')]}
?categoria=comida&search=mercadona&ordering=-importe&page=2
   → 200 {'count': 3, 'results': [('Mercadona', '45.00')]}
?importe__gte=mucho
   → 400 {'importe__gte': ['Enter a number.']}
?ordering=-categoria
   → 200 {'count': 5, 'results': [('Mercadona', '45.00'), ('Mercadona', '80.00')]}
?page_size=1000
   → 200 {'count': 5, 'results': [('Mercadona', '45.00'), ('Mercadona', '80.00'), ('Taxi', '12.00')]}
```

Lo que tienes que ver:

- **Las tres piezas se combinan solas**: filtro por categoría, búsqueda en el concepto, orden por importe y página 2. `count` es el total **después** de filtrar (3), no el de la tabla (5).
- **Un valor inválido da 400 con el error en su parámetro**, no un 500: django-filter valida la *query string* como un *form*.
- **`?ordering=-categoria` se ignora** (sale el orden por defecto) porque `categoria` no está en `ordering_fields`. Y **`?page_size=1000` se queda en 3** (`max_page_size`).
- Juega con ello: cambia `ordering_fields` por `"__all__"`. Ahora `?ordering=-categoria` pone el Taxi primero: has ordenado por un *field* que la *response* no enseña y has deducido algo de él.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `get_queryset()` filtrado por usuario | Los *backends* parten de lo que puedes ver | Un `?param=` cualquiera recorre datos ajenos |
| `FilterSet` (django-filter) | Lee, valida y aplica cada filtro; 400 si el valor es inválido | Conversión a mano, y 500 con `?fecha=ayer` |
| `queryset=` de un filtro por FK, limitado al usuario | Solo puedes nombrar tus categorías | `?categoria=57` confirma que existe la categoría de otro hogar |
| `search_fields` | Búsqueda de texto en varios *fields* (`icontains`, `=`, `^`, `@`) | Un `Q(...) \| Q(...)` a mano en cada *view* |
| `ordering_fields` explícito (*allowlist*) | Solo se ordena por lo permitido | Se puede deducir un *field* oculto ordenando por él |
| Orden único (`"-fecha", "-id"`) | Paginación estable | Filas con la misma fecha que saltan de página o se repiten |
| *Paginator* + `max_page_size` | Respuestas acotadas | `?page_size=1000000`, o 20.000 movimientos en un JSON |
| `CursorPagination` | *Infinite scroll* rápido y estable | `OFFSET` cada vez más lento y repetidos al entrar datos nuevos |
| `.distinct()` (o `Exists()`) al filtrar por M2M | Una fila por objeto | Un libro con dos géneros aparece dos veces |

### Dónde lo verás

- **En la biblioteca de prácticas**, `catalogo/api/filters.py` (`LibroFilter`) y el `LibroViewSet` de `catalogo/api/views.py` con `search_fields` y `ordering_fields`; `prestamos/api/filters.py` limita `?socio=` a lo que el usuario puede nombrar, y el historial de préstamos usa cursor.
- **En Gastos**, `finanzas/api/filters.py` (módulo 73): `MovimientoFilter` limita `cuenta` y `categoria` al hogar de la URL. `core/api/paginacion.py` (módulo 71) tiene `PaginacionEstandar` y `PaginacionCursor`.
- **En Gastos**, `MovimientoViewSet` (`finanzas/api/views.py`) usa cursor para el *infinite scroll*… salvo que el usuario pida `?ordering=`: entonces cambia a paginación por página, porque el cursor necesita un orden fijo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un usuario pide <code>?hogar=99</code> (un hogar ajeno) en un listado cuyo <code>get_queryset()</code> ya filtra por sus hogares. ¿Qué ve?</summary>

Nada ajeno: los filtros se aplican **sobre** `get_queryset()` y solo pueden reducir. Como mucho, una lista vacía. Lo ideal además es que el `queryset` del filtro solo admita sus hogares, y entonces recibe un 400 que no confirma si el 99 existe.
</details>

<details>
<summary>2. Pantalla de movimientos con <i>infinite scroll</i> y 50.000 filas. ¿Qué <i>paginator</i>?</summary>

`CursorPagination`: coste constante en la página 500 (filtra con `WHERE creado < …` usando el *index*, en vez de `OFFSET`) y sin repetidos si entran movimientos nuevos mientras haces *scroll*. A cambio, no hay total ni "ir a la página N". Y una condición: que el primer campo del orden apenas tenga empates (§5).
</details>

<details>
<summary>3. Ordenas por <code>-fecha</code> y paginas de 20 en 20. Hay 30 movimientos del mismo día. ¿Qué puede pasar?</summary>

Que alguno salga en dos páginas y otro en ninguna: con empates, la BD no garantiza el mismo orden en dos *queries*. Desempata con un *field* único: `ordering = ["-fecha", "-id"]`.
</details>

<details>
<summary>4. ¿Por qué no basta con no devolver el <i>field</i> <code>coste_adquisicion</code> en el <i>serializer</i>?</summary>

Porque si se puede **ordenar** por él (`ordering_fields = "__all__"`), el orden de la lista revela qué ejemplar costó más. Lo que no se ve tampoco debe poder usarse para filtrar ni ordenar.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: cómo se encadenan los *filter backends* (§1), django-filter y los `FilterSet` (§2), `SearchFilter` y la búsqueda sin acentos (§3), `OrderingFilter` (§4), los tres *paginators* (§5), todo junto (§6) y cómo aplicarlos en una `@action` (§7).

---

## 1. Cómo funcionan los *filter backends*

En `list()`, la *view* hace:

```python
queryset = self.filter_queryset(self.get_queryset())   # aplica cada backend en orden
page = self.paginate_queryset(queryset)                # recorta
```

Cada *backend* recibe el `QuerySet` y la *request* y devuelve un `QuerySet` más filtrado. **Siempre partiendo de `get_queryset()`**, que ya está limitado a lo que el usuario puede ver: los *filters* solo pueden **reducir**, nunca ampliar.

```python
REST_FRAMEWORK = {
    ...,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.PaginacionEstandar",
    "PAGE_SIZE": 20,
}
```

- Son los valores **por defecto** de todas las *views*; cada una puede cambiarlos con `filter_backends = [...]` y `pagination_class = ...` (§5 y el ejercicio).
- `PaginacionEstandar` la escribimos en el §5. `PAGE_SIZE` solo lo usan los *paginators* que no fijan su propio `page_size`.
- django-filter ya está instalado y en `INSTALLED_APPS` desde el módulo 32.

## 2. django-filter: *filters* por *field*

### Lo rápido: `filterset_fields`

```python
class LibroViewSet(viewsets.ModelViewSet):
    filterset_fields = ["generos", "publicado"]       # ?generos=3&publicado=2001-05-01 (igualdad)
```

```python
    filterset_fields = {                               # con lookups
        "publicado": ["exact", "year", "gte", "lte"],  # ?publicado__year=2001&publicado__gte=1990-01-01
        "paginas": ["lte", "gte"],
    }
```

### Lo profesional: un `FilterSet`

`filterset_fields` basta para igualdad y *lookups* directos sobre campos del *model*. Un `FilterSet` hace falta cuando el parámetro se llama distinto que el campo (`?autor=` → `autores__slug`), cuando la lógica es propia (`method=`) o cuando el `queryset` depende del usuario. Los sufijos de la URL salen del tipo de *filter*:

| Declaras | En la URL |
|---|---|
| `titulo = CharFilter(lookup_expr="icontains")` | `?titulo=dune` |
| `publicado_desde = DateFilter(field_name="publicado", lookup_expr="gte")` | `?publicado_desde=1990-01-01` |
| `paginas = RangeFilter()` | `?paginas_min=100&paginas_max=300` |
| `fecha = DateFromToRangeFilter()` | `?fecha_after=…&fecha_before=…` |
| `genero = ModelMultipleChoiceFilter(...)` | `?genero=3&genero=5` |

```python
# catalogo/api/filters.py
import django_filters
from django.db.models import Q

from catalogo.models import Ejemplar, Genero, Libro


class LibroFilter(django_filters.FilterSet):
    titulo = django_filters.CharFilter(lookup_expr="icontains")
    autor = django_filters.CharFilter(field_name="autores__slug")                     # ?autor=frank-herbert
    genero = django_filters.ModelMultipleChoiceFilter(                                 # ?genero=3&genero=5
        field_name="generos", queryset=Genero.objects.all(), conjoined=False,          # False = OR, True = AND
    )
    publicado_desde = django_filters.DateFilter(field_name="publicado", lookup_expr="gte")
    publicado_hasta = django_filters.DateFilter(field_name="publicado", lookup_expr="lte")
    paginas = django_filters.RangeFilter()                                             # ?paginas_min=100&paginas_max=300
    disponible = django_filters.BooleanFilter(method="filtrar_disponible")             # ?disponible=true

    class Meta:
        model = Libro
        fields = ["titulo", "autor", "genero", "publicado_desde", "publicado_hasta", "paginas", "disponible"]

    def filtrar_disponible(self, queryset, name, valor):
        hay = Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE)
        return queryset.filter(hay).distinct() if valor else queryset.exclude(hay)
```

```python
class LibroViewSet(viewsets.ModelViewSet):
    filterset_class = LibroFilter
```

- `Meta.fields` genera automáticamente un *filter* de igualdad para cada campo del *model* que nombres y que no esté declarado (el `metodo_pago` del `GastoFilter` de abajo). Los declarados en la clase existen aunque no estén en la lista.
- Los valores inválidos (`?publicado_desde=ayer`) devuelven **400** con el error en el *field*, en vez de un 500.
- `method=` para *filters* con lógica propia.
- Filtrar por M2M o FK inversa puede **duplicar filas** (un libro con dos géneros que coinciden aparecería dos veces). 🔎 Comprobado: `ModelMultipleChoiceFilter` ya aplica `distinct()` por defecto (`distinct=True`), pero en tus *filters* con `method=` o en `CharFilter` sobre relaciones es responsabilidad tuya: `.distinct()`, o mejor un `Exists()` (módulo 07).

### *Filters* que dependen del usuario

El ejemplo es de Gastos (módulo 73), donde las categorías son de cada hogar; en la biblioteca, el caso equivalente es `?socio=` (ejercicio 5). La función va **antes** de la clase: el cuerpo de una clase se ejecuta al importar el módulo, y con la función debajo daría `NameError`.

```python
def categorias_del_usuario(request):
    if request is None:                                   # p. ej., al generar el esquema OpenAPI
        return Categoria.objects.none()
    return Categoria.objects.filter(hogar__miembros=request.user)


class GastoFilter(django_filters.FilterSet):
    categoria = django_filters.ModelChoiceFilter(queryset=categorias_del_usuario)   # función que recibe request
    fecha = django_filters.DateFromToRangeFilter()                                  # ?fecha_after=…&fecha_before=…
    importe_min = django_filters.NumberFilter(field_name="importe", lookup_expr="gte")
    importe_max = django_filters.NumberFilter(field_name="importe", lookup_expr="lte")
    sin_categoria = django_filters.BooleanFilter(field_name="categoria", lookup_expr="isnull")

    class Meta:
        model = Gasto
        fields = ["categoria", "fecha", "metodo_pago"]
```

django-filter acepta un *callable* como `queryset` y lo llama con la `request` al construir el *form* del `FilterSet` ([documentación](https://django-filter.readthedocs.io/en/stable/ref/filters.html#queryset)); de ahí el parámetro, y el `None` cuando no hay *request*.

🔐 Igual que en los *serializers* (módulo 33): el `queryset` de un *filter* por FK es lo que el usuario **puede nombrar**. Con `Categoria.objects.all()` podría descubrir si existe la categoría 57 de otro hogar (aunque no vea sus gastos).

## 3. *Search* de texto: `SearchFilter`

```python
class LibroViewSet(viewsets.ModelViewSet):
    search_fields = ["titulo", "autores__nombre", "=isbn"]    # ?search=dune; el ISBN, exacto
```

| Prefijo | *Lookup* |
|---|---|
| (ninguno) | `icontains` |
| `^` | empieza por |
| `=` | igual (sin distinguir mayúsculas) |
| `@` | *full-text search* (búsqueda de texto completo, PostgreSQL) |
| `$` | *regex* (expresión regular) |

Divide el término en palabras, y cada palabra debe aparecer en al menos un campo, no necesariamente el mismo: `?search=frank dune` encuentra *Dune* porque "frank" está en `autores__nombre` y "dune" en `titulo`.

### Sin acentos (DRF 3.18)

Un usuario que busca "garcia" espera encontrar "García". Con PostgreSQL y la extensión `unaccent` (módulo 11):

```python
INSTALLED_APPS += ["django.contrib.postgres"]

# migración que instala la extensión (una vez)
from django.contrib.postgres.operations import UnaccentExtension
class Migration(migrations.Migration):
    operations = [UnaccentExtension()]
```

```python
from rest_framework.filters import UnaccentedSearchFilter

class AutorViewSet(viewsets.ModelViewSet):
    filter_backends = [DjangoFilterBackend, UnaccentedSearchFilter, OrderingFilter]
    search_fields = ["nombre"]
```

> Para catálogos grandes o búsquedas "inteligentes" (relevancia, sinónimos, errores tipográficos) `icontains` no escala: usa el *full-text search* de PostgreSQL con `SearchVector`, `SearchRank` y un *index* GIN (módulo 11), o *trigrams* (`pg_trgm`) para tolerar errores. Puedes exponerlo como un *filter* `method=` de tu `FilterSet`.

## 4. *Ordering*: `OrderingFilter`

```python
class LibroViewSet(viewsets.ModelViewSet):
    ordering_fields = ["titulo", "publicado", "paginas", "ejemplares_disponibles"]   # 🔐 lista blanca
    ordering = ["titulo"]                                                           # por defecto
# ?ordering=-publicado,titulo
```

- **Siempre `ordering_fields` explícito** (*allowlist*). Sin él, DRF deja ordenar por cualquier *field* legible del *serializer* (también los que llegan por `source` desde otra relación, cada uno con un `ORDER BY` quizá sin *index*); con `"__all__"`, por **cualquier *field* del *model***, y ordenar por un *field* permite **deducir valores** que no ves (ordenar por `coste_adquisicion` aunque no te lo devuelvan).
- Puedes ordenar por *annotations* (`ejemplares_disponibles`) si están en el `QuerySet`.
- Termina el orden con un *field* único (`"titulo", "id"`) para que la *pagination* sea estable: si dos libros se llaman igual, sin desempate podrían saltar de página o repetirse.

## 5. *Pagination*

**Pagina siempre los listados.** Sin *pagination*, `/gastos/` de un usuario con 5 años de datos devuelve 20.000 objetos.

### Por número de página (la más común)

```python
# core/pagination.py
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class PaginacionEstandar(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"      # ?page_size=50
    max_page_size = 100                      # 🔐 sin máximo, ?page_size=1000000

    def get_paginated_response(self, data):
        return Response({
            "count": self.page.paginator.count,
            "total_pages": self.page.paginator.num_pages,
            "page": self.page.number,
            "page_size": self.get_page_size(self.request),
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": data,
        })

    def get_paginated_response_schema(self, schema):     # para que OpenAPI documente la forma (módulo 38)
        base = super().get_paginated_response_schema(schema)
        base["properties"].update({
            "total_pages": {"type": "integer"}, "page": {"type": "integer"}, "page_size": {"type": "integer"},
        })
        return base
```

Respuesta:

```json
{"count": 137, "total_pages": 7, "page": 2, "page_size": 20,
 "next": "http://…/libros/?page=3", "previous": "http://…/libros/?page=1",
 "results": [ … ]}
```

Angular la mapea a un *paginator* de Material (`mat-paginator`, módulo 55).

⚠️ `count` lanza un `SELECT COUNT(*)` en cada *request*: en tablas de millones de filas con filtros complejos puede ser lento.

### *Limit/offset*

```python
class PaginacionOffset(LimitOffsetPagination):
    default_limit = 20
    max_limit = 100
# ?limit=20&offset=40
```

Útil cuando el cliente decide cuántos quiere desde dónde ("dame 37 a partir del 120": una tabla con *virtual scroll*, una exportación por lotes). Mismo problema de `COUNT` y, con *offset* grande, PostgreSQL tiene que **recorrer y descartar** todas las filas anteriores.

### Por *cursor* (para *infinite scroll*)

```python
class PaginacionCursorMovimientos(CursorPagination):
    page_size = 50
    ordering = ("-creado", "-id")             # creado: DateTimeField con microsegundos; con fecha (sin hora), empates
    cursor_query_param = "cursor"
```

```json
{"next": "http://…/movimientos/?cursor=cD0yMDI2LTEwLTAx…", "previous": null, "results": [ … ]}
```

- **No hay `count` ni números de página**: solo "siguiente" y "anterior".
- *Performance* **constante** aunque vayas por la página 500. El *cursor* guarda una **posición**: el valor del **primer** campo de `ordering` en el último elemento de la página. La siguiente es `WHERE creado < posición ORDER BY creado DESC, id DESC LIMIT 51` (pide una fila de más para saber si hay página siguiente), que usa el *index* en vez de `OFFSET`.
- **Solo el primer campo entra en el `WHERE`.** El `-id` hace el orden determinista, pero no forma parte de la posición. Si varias filas comparten el primer campo en el borde de la página, DRF añade al *cursor* un *offset* para saltarlas ("posición + *offset*", como lo llama su documentación). Por eso el primer campo debe ser **casi único e inmutable**: un `DateTimeField` con microsegundos (`fecha_inicio` de los préstamos) va bien. Con un `DateField`, decenas de movimientos del mismo día (una importación) son un empate, y ahí el *cursor* vuelve a ser un `OFFSET`, con sus repetidos si entra una fila nueva en ese día. El test `test_cursor_con_empates_en_el_primer_campo_es_un_offset` del ejercicio lo enseña.
- Resultados **estables** aunque se inserten filas nuevas mientras el usuario hace *scroll* (con *offset*, una inserción desplaza todo y verías duplicados).
- El *cursor* es opaco (base64), el cliente no lo construye.
- Ideal para el listado de movimientos bancarios con *virtual scroll* + *infinite scroll* en Angular (módulos 55 y 57). Necesita un *index* sobre los *fields* de `ordering`.

| | PageNumber | LimitOffset | Cursor |
|---|---|---|---|
| Ir a la página N | ✅ | ✅ | ❌ |
| Total de resultados | ✅ | ✅ | ❌ |
| *Performance* con mucho *offset* | ❌ | ❌ | ✅ |
| Estable ante inserciones | ❌ | ❌ | ✅, si el primer campo del orden es casi único |
| Uso típico | Tablas con *paginator* | Trozos de tamaño variable (*virtual scroll*, exportación por lotes) | *Infinite scroll*, *feeds* |

### *Pagination* por *view*

```python
class MovimientoViewSet(viewsets.ReadOnlyModelViewSet):
    pagination_class = PaginacionCursorMovimientos

class CategoriaViewSet(viewsets.ModelViewSet):
    pagination_class = None          # listas cortas y acotadas (las categorías del hogar)
```

## 6. Todo junto

```python
class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated & (SoloLectura | EsBibliotecario)]
    filterset_class = LibroFilter
    search_fields = ["titulo", "=isbn", "autores__nombre"]
    ordering_fields = ["titulo", "publicado", "ejemplares_disponibles"]
    ordering = ["titulo", "id"]

    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            qs = qs.annotate(ejemplares_disponibles=Count(
                "ejemplares", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True))
        return qs
```

```
GET /api/v1/libros/?genero=3&disponible=true&search=herbert&ordering=-publicado&page=2&page_size=10
```

> 🔎 **Comprobado:** el `Count` de `get_queryset()` lleva `distinct=True` por la búsqueda. El *filter* `search` por `autores__nombre` añade un `JOIN` con los autores, y sin `distinct` un libro de Frank **y** Brian Herbert con un solo ejemplar disponible devolvería `ejemplares_disponibles: 2`. Cualquier *annotation* con `Count` que conviva con *filters* sobre relaciones necesita `distinct=True` (o un `Subquery`, módulo 07). La lista en sí no se duplica: `SearchFilter` quita los repetidos cuando busca por una relación "a muchos"; lo que no puede arreglar es una *annotation* que ya contó de más.

## 7. *Filters* en `@action`

Las *extra actions* no aplican *filters* ni *pagination* solas. Llama a los mismos métodos:

```python
@action(detail=False)
def vencidos(self, request, **kwargs):
    qs = self.filter_queryset(self.get_queryset().vencidos())
    page = self.paginate_queryset(qs)
    if page is not None:   # None si la view no pagina (pagination_class = None)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)
    return Response(self.get_serializer(qs, many=True).data)
```

---

## ❌ Errores típicos

- Listados sin paginar o sin `max_page_size`.
- `ordering_fields = "__all__"` (o sin definir).
- *Filters* por FK con `queryset=Modelo.objects.all()` en datos privados.
- Duplicados al filtrar por relaciones M2M sin `distinct()`.
- Orden no único con *pagination* (filas que saltan o se repiten).
- `OFFSET` de 100.000 en una tabla grande: *cursor*.
- Filtrar en Python (`[x for x in qs if …]`) en vez de en el `QuerySet`.

---

## 🏋️ Ejercicio

1. Crea `LibroFilter` con título, autor (slug), géneros (OR), rango de publicación, rango de páginas y disponible.
2. Añade *search* por título, ISBN exacto y autor; y en autores, *search* sin acentos con `UnaccentedSearchFilter` (con PostgreSQL).
3. Define `PaginacionEstandar` con `total_pages` y úsala por defecto; desactívala en géneros.
4. Crea `PaginacionCursorPrestamos` para el historial de préstamos de un socio ordenado por `-fecha_inicio, -id` y añade el *index*.
5. Tests: *filter* inválido → 400; `page_size=1000` → 100 resultados como máximo; ordenar por un *field* no permitido se ignora; un socio no puede filtrar los préstamos por otro socio (`?socio=<id ajeno>` → 400). Para eso, un `PrestamoFilter` (`socio`, `estado`, `desde`).

<details>
<summary>Solución</summary>

**Ajustes.** `DEFAULT_FILTER_BACKENDS`, `DEFAULT_PAGINATION_CLASS` y `PAGE_SIZE` del §1 dentro de `REST_FRAMEWORK`.

> ⚠️ Activar la *pagination* por defecto **cambia la forma** de todos los listados: de `[...]` a `{"count": …, "results": [...]}`. Los tests anteriores que hacían `len(r.json())` pasan a `len(r.json()["results"])`, y el listado de libros hace una *query* más (el `COUNT`). Es un cambio incompatible del contrato (*breaking change*): en una API ya publicada iría en una versión nueva (módulo 32).

**1. `LibroFilter`**, el del §2 tal cual en `catalogo/api/filters.py`.

**2 y 3. *Search*, *ordering* y *pagination* en el catálogo** (`catalogo/api/views.py`):

```python
class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL  # (en el módulo 34: DjangoModelPermissions)
    queryset = Libro.objects.none()  # para el esquema OpenAPI
    filterset_class = LibroFilter  # módulo 37
    search_fields = ["titulo", "=isbn", "autores__nombre"]
    ordering_fields = [
        "titulo",
        "publicado",
        "paginas",
        "ejemplares_disponibles",
    ]  # 🔐 lista blanca
    ordering = ["titulo", "id"]  # el id desempata: paginación estable

    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            qs = qs.con_disponibles()  # la anotación solo donde se usa
        return qs
```

```python
class AutorViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL
    queryset = Autor.objects.all()
    serializer_class = AutorSerializer
    lookup_field = "slug"  # /autores/frank-herbert/
    # módulo 37: "garcia" encuentra "García" (necesita la extensión unaccent, módulo 11)
    filter_backends = [UnaccentedSearchFilter, OrderingFilter]
    search_fields = ["nombre", "apellidos"]
    ordering_fields = ["nombre"]
    ordering = ["nombre", "id"]
    # perform_create y la action en_bloque (POST /autores/en-bloque/), como en el módulo 33 §11b
```

```python
class GeneroViewSet(viewsets.ModelViewSet):
    ...
    pagination_class = None  # lista corta y acotada
```

`UnaccentedSearchFilter` necesita la extensión `unaccent`, instalada en el módulo 11. `core/pagination.py` con `PaginacionEstandar` del §5 y:

```python
class PaginacionCursorPrestamos(CursorPagination):
    """Historial de préstamos: scroll infinito, estable aunque entren préstamos nuevos."""

    page_size = 20
    # el cursor filtra por el 1.er campo (fecha_inicio: casi única, con microsegundos); el id solo
    # hace el orden determinista. Índice en Prestamo.Meta
    ordering = ("-fecha_inicio", "-id")
    cursor_query_param = "cursor"
```

**4. Historial con *cursor*, *index* y *filter* por socio.** El *index* que hace eficiente `WHERE socio_id = … ORDER BY fecha_inicio DESC, id DESC` (`makemigrations prestamos --name indice_historial`):

```python
# prestamos/models.py, en Prestamo.Meta.indexes
            models.Index(
                "socio", models.F("fecha_inicio").desc(), models.F("id").desc(),
                name="prestamo_socio_historial",
            ),
```

El *filter* del ejercicio 5 (la "categoría ajena" de la biblioteca es el **socio** ajeno):

```python
# prestamos/api/filters.py (módulo 37)
import django_filters
from django.contrib.auth import get_user_model

from core.permissions import es_personal
from prestamos.models import Prestamo

Usuario = get_user_model()


def socios_que_puede_nombrar(request):
    """🔐 Lo que el usuario puede poner en ?socio=: el personal, cualquiera; un socio, solo él."""
    if request is None:  # al generar el esquema OpenAPI
        return Usuario.objects.none()
    if es_personal(request.user):
        return Usuario.objects.all()
    return Usuario.objects.filter(pk=request.user.pk)


class PrestamoFilter(django_filters.FilterSet):
    socio = django_filters.ModelChoiceFilter(queryset=socios_que_puede_nombrar)
    estado = django_filters.ChoiceFilter(choices=Prestamo.Estado.choices)
    desde = django_filters.DateFilter(field_name="fecha_inicio", lookup_expr="date__gte")

    class Meta:
        model = Prestamo
        fields = ["socio", "estado", "desde"]
```

```python
class PrestamoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Sin update ni destroy: un préstamo cambia solo con acciones de negocio."""

    serializer_class = PrestamoSerializer
    queryset = Prestamo.objects.none()  # solo para el esquema OpenAPI: el real es get_queryset()
    pagination_class = PaginacionCursorPrestamos  # módulo 37: historial con scroll infinito
    filter_backends = [DjangoFilterBackend]  # el orden lo fija el cursor (sin ?ordering=)
    filterset_class = PrestamoFilter
    ...

    def get_queryset(self):
        return (
            prestamos_visibles(self.request.user)
            .select_related("ejemplar__libro", "multa")
        )  # sin order_by: lo pone PaginacionCursorPrestamos
```

`filter_backends = [DjangoFilterBackend]` en la *view* quita `OrderingFilter`. Con *cursor*, el orden lo decide el *paginator*: si el cliente pudiera cambiarlo, los *cursors* dejarían de ser válidos.

**5. Tests:**

```python
"""Ejercicio del módulo 37: filtros, búsqueda, ordenación y paginación."""

from datetime import date, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from catalogo.models import Ejemplar, Genero
from catalogo.tests.factories import AutorFactory, EjemplarFactory, LibroFactory
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(socio):
    cliente = APIClient()
    cliente.force_authenticate(socio)
    return cliente


def titulos(r):
    assert r.status_code == 200, r.json()
    return [libro["titulo"] for libro in r.json()["results"]]


@pytest.fixture
def catalogo():
    herbert = AutorFactory(nombre="Frank Herbert", slug="frank-herbert")
    garcia = AutorFactory(nombre="Gabriel García Márquez", slug="garcia-marquez")
    scifi, _ = Genero.objects.get_or_create(nombre="Ciencia ficción")
    novela, _ = Genero.objects.get_or_create(nombre="Novela")
    dune = LibroFactory(titulo="Dune", autores=[herbert], publicado=date(1965, 8, 1), paginas=600)
    dune.generos.set([scifi, novela])  # dos géneros: tentación de duplicados
    cien = LibroFactory(
        titulo="Cien años de soledad", autores=[garcia], publicado=date(1967, 5, 30), paginas=471
    )
    cien.generos.set([novela])
    hijos = LibroFactory(
        titulo="Hijos de Dune", autores=[herbert], publicado=date(1976, 1, 1), paginas=420
    )
    EjemplarFactory(libro=dune)
    EjemplarFactory(libro=cien, estado=Ejemplar.Estado.PRESTADO)
    return {"scifi": scifi, "novela": novela, "dune": dune, "cien": cien, "hijos": hijos}


# ── 1. LibroFilter ──
def test_filtros_de_libros(api, catalogo):
    g = catalogo
    assert titulos(api.get("/api/v1/libros/", {"titulo": "dune"})) == ["Dune", "Hijos de Dune"]
    assert titulos(api.get("/api/v1/libros/", {"autor": "garcia-marquez"})) == [
        "Cien años de soledad"
    ]
    r = api.get("/api/v1/libros/", {"genero": [g["scifi"].pk, g["novela"].pk]})  # OR
    assert titulos(r) == ["Cien años de soledad", "Dune"]  # Dune una vez aunque tenga los dos
    r = api.get(
        "/api/v1/libros/", {"publicado_desde": "1966-01-01", "publicado_hasta": "1970-12-31"}
    )
    assert titulos(r) == ["Cien años de soledad"]
    assert titulos(api.get("/api/v1/libros/", {"paginas_min": 450, "paginas_max": 500})) == [
        "Cien años de soledad"
    ]
    assert titulos(api.get("/api/v1/libros/", {"disponible": "true"})) == ["Dune"]
    assert titulos(api.get("/api/v1/libros/", {"disponible": "false"})) == [
        "Cien años de soledad",
        "Hijos de Dune",
    ]


def test_filtro_invalido_es_400(api, catalogo):
    r = api.get("/api/v1/libros/", {"publicado_desde": "ayer"})
    assert r.status_code == 400 and "publicado_desde" in r.json()
    r = api.get("/api/v1/libros/", {"genero": 9999})
    assert r.status_code == 400 and "genero" in r.json()


# ── 2. Búsqueda ──
def test_busqueda(api, catalogo):
    assert titulos(api.get("/api/v1/libros/", {"search": "herbert hijos"})) == ["Hijos de Dune"]
    isbn = catalogo["dune"].isbn
    assert titulos(api.get("/api/v1/libros/", {"search": isbn})) == ["Dune"]  # =isbn: exacto
    assert titulos(api.get("/api/v1/libros/", {"search": isbn[:6]})) == []  # parcial: nada


def test_busqueda_de_autores_sin_acentos(api, catalogo):
    r = api.get("/api/v1/autores/", {"search": "garcia marquez"})
    assert [a["nombre"] for a in r.json()["results"]] == ["Gabriel García Márquez"]


# ── Ordenación ──
def test_ordenacion_y_lista_blanca(api, catalogo):
    r = api.get("/api/v1/libros/", {"ordering": "-publicado"})
    assert titulos(r) == ["Hijos de Dune", "Cien años de soledad", "Dune"]
    r = api.get("/api/v1/libros/", {"ordering": "-ejemplares_disponibles,titulo"})
    assert titulos(r)[0] == "Dune"
    r = api.get("/api/v1/libros/", {"ordering": "-sinopsis"})  # no está en ordering_fields
    assert titulos(r) == [
        "Cien años de soledad",
        "Dune",
        "Hijos de Dune",
    ]  # se ignora: el de defecto


# ── 3. Paginación ──
def test_paginacion_estandar_con_maximo(api):
    LibroFactory.create_batch(120)
    r = api.get("/api/v1/libros/", {"page_size": 1000}).json()
    assert len(r["results"]) == 100  # max_page_size
    assert (r["count"], r["total_pages"], r["page"], r["page_size"]) == (120, 2, 1, 100)
    r = api.get("/api/v1/libros/", {"page": 2}).json()
    assert (len(r["results"]), r["total_pages"], r["previous"] is not None) == (20, 6, True)
    assert api.get("/api/v1/libros/", {"page": 99}).status_code == 404


def test_generos_sin_paginar(api):
    assert isinstance(api.get("/api/v1/generos/").json(), list)


# ── 4. Cursor en el historial de préstamos ──
def test_cursor_estable_aunque_entren_prestamos(socio):
    api = APIClient()
    api.force_authenticate(socio)
    ahora = timezone.now()
    for i in range(25):
        p = PrestamoFactory(socio=socio)
        type(p).objects.filter(pk=p.pk).update(fecha_inicio=ahora - timedelta(days=i))
    primera = api.get("/api/v1/prestamos/").json()
    assert len(primera["results"]) == 20 and "count" not in primera  # sin COUNT(*)

    PrestamoFactory(socio=socio)  # llega uno nuevo mientras hace scroll
    segunda = api.get(primera["next"]).json()
    ids = [p["id"] for p in primera["results"] + segunda["results"]]
    assert len(ids) == 25 == len(set(ids))  # ni repetidos ni saltados
    assert segunda["next"] is None


def test_cursor_con_empates_en_el_primer_campo_es_un_offset(socio):
    """El cursor solo filtra por el primer campo de ordering; los empates se saltan con offset."""
    api = APIClient()
    api.force_authenticate(socio)
    mismo_instante = timezone.now() - timedelta(days=1)
    for _ in range(25):
        p = PrestamoFactory(socio=socio)
        type(p).objects.filter(pk=p.pk).update(fecha_inicio=mismo_instante)
    primera = api.get("/api/v1/prestamos/").json()

    nuevo = PrestamoFactory(socio=socio)  # mismo instante e id mayor: se ordena el primero
    type(nuevo).objects.filter(pk=nuevo.pk).update(fecha_inicio=mismo_instante)
    segunda = api.get(primera["next"]).json()
    ids = [p["id"] for p in primera["results"] + segunda["results"]]
    assert len(ids) == 26 and len(set(ids)) == 25  # uno repetido: con empates, es OFFSET 20


# ── 5. Un socio no puede nombrar a otro socio en un filtro ──
def test_filtro_por_socio_ajeno_es_400(socio):
    otro = UsuarioFactory()
    PrestamoFactory(socio=otro)
    api = APIClient()
    api.force_authenticate(socio)
    r = api.get("/api/v1/prestamos/", {"socio": otro.pk})
    assert r.status_code == 400 and "socio" in r.json()  # ni siquiera confirma que existe
    assert api.get("/api/v1/prestamos/", {"socio": socio.pk}).status_code == 200
```

`?socio=<otro>` da **400** ("Escoja una opción válida"), no 404 ni una lista vacía: para el socio, ese usuario no está entre las opciones posibles, y la respuesta es la misma tanto si existe como si no.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Por qué los *filters* deben aplicarse sobre `get_queryset()` y no sobre `Modelo.objects.all()`?
2. ¿Qué riesgo tiene no limitar `ordering_fields`?
3. Diferencias entre *pagination* por página, *offset* y *cursor*. ¿Cuál usarías para *infinite scroll* y por qué?
4. ¿Por qué el orden debe ser único para paginar?
5. ¿Por qué un *filter* por M2M puede devolver duplicados y cómo lo evitas?
