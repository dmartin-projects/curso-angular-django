# 39 · *Performance* y *testing* de la API

> **Objetivo:** dejar la API rápida y probada antes de conectar Angular: eliminar *N+1 queries* en *serializers*, ajustar el `QuerySet` por *action*, guardar en *cache* las *responses* caras (y saber cuándo no), *conditional requests* con ETag, medir; una estrategia de tests de API: *test client*, *authentication* en tests, matriz de *permissions*, número de *queries*, formato de errores y contrato OpenAPI; y escrituras que aguantan reintentos y ediciones a la vez: `Idempotency-Key` e `If-Match`.
>
> **Documentación oficial:** [Testing en DRF](https://www.django-rest-framework.org/api-guide/testing/) · [Caching en DRF](https://www.django-rest-framework.org/api-guide/caching/) · [Optimización de BD en Django](https://docs.djangoproject.com/en/6.1/topics/db/optimization/) · [Peticiones condicionales](https://docs.djangoproject.com/en/6.1/topics/conditional-view-processing/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y basta con los módulos 33-37: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La API de la biblioteca funciona y responde al instante… con los 10 libros de tu base de datos de pruebas. En producción hay 25.000 libros y 50.000 préstamos, y pasan dos cosas:

1. **Es lenta, y no sabes por qué.** El listado de libros tarda un segundo. La causa casi nunca es Python: es el **número de *queries*** (un *serializer* que sigue una relación lanza una *query* por fila: ***N+1 queries***) o *queries* sin *index*. Y el *dashboard* recalcula los mismos totales en cada *request*.
2. **Funciona hoy, pero ¿y mañana?** Alguien añade un *field* al *serializer* y mete un N+1; otro cambia una *permission* y un socio puede ver préstamos ajenos. Nadie se entera hasta producción.
3. **Las escrituras se repiten y se pisan.** Un reintento tras un corte de red da "ese ISBN ya existe" (el libro sí se creó) o presta dos veces; dos bibliotecarios editan el mismo libro y el segundo borra sin saberlo lo que guardó el primero.

Este módulo tiene tres partes. ***Performance***: medir primero, un `QuerySet` por *action* (`select_related`, `prefetch_related`, `only()`, `annotate`), *cache* de lo caro y *conditional requests* con `ETag`. ***Testing***: `APIClient`, la **matriz de *permissions*** como test parametrizado, el **número de *queries* constante** y el formato de errores y el contrato. Y **escrituras seguras**: `Idempotency-Key` para que repetir un `POST` no repita su efecto, e `If-Match` para que una edición no pise otra.

### La idea en una imagen: un N+1 se ve contando

![Un N+1 se ve al contar queries con pocas filas y con muchas](img/39-n-mas-1.svg)

- **El *serializer* no sabe de *queries***: cada vez que pinta `libro.autor.nombre`, Django va a la BD si el autor no se cargó antes. Con 30 libros, 30 *queries* extra. Eso es el N+1.
- **El arreglo está en `get_queryset()`**, no en el *serializer*: `select_related` para FK (un `JOIN`), `prefetch_related` para M2M y FK inversas (una *query* más por relación, no por fila), `annotate` para totales.
- **El test que lo detecta no mira un número exacto**: mide con pocas filas y con muchas. Si el número **crece con las filas**, hay un N+1. Así no se rompe cuando añades, con motivo, una *query* fija.
- **Mide antes de optimizar** (silk en desarrollo, Sentry en producción, `EXPLAIN ANALYZE`): el 90 % de las veces el problema es el número de *queries* o un *index* que falta (§1).

Piénsalo como **ir al súper**: con N+1 haces un viaje por cada producto de la lista; con `select_related` o `prefetch_related`, uno (o dos) con el carro lleno. La lista de la compra es la misma; lo que cambia es cuántas veces sales de casa.

Y la segunda idea: la tabla de "quién puede qué" que diseñaste en el módulo 36 **es** un test.

![La matriz de permissions es un test parametrizado](img/39-matriz.svg)

¿Qué *cache* usar? Depende de **para quién** es el dato:

| | `cache_page` (la *response* entera) | *Low-level cache* (`cache.get_or_set`) | `ETag` + `If-None-Match` |
|---|---|---|---|
| Qué guarda | La *response* HTTP | El resultado de un cálculo caro | Nada: compara versiones |
| Para datos… | Iguales para todos (géneros, catálogos) | Por usuario u hogar (*dashboard*), con clave versionada | De un objeto concreto (el detalle de un libro) |
| Ahorra | Todo, incluso la *view* | El cálculo caro (el resto de la *view* se ejecuta) | La serialización y la transferencia (304 sin *body*) |
| Cuidado con | **Datos por usuario**: se servirían a otro | Invalidar cuando cambian los datos (*signals*, versión) | Un `ETag` que no cambia cuando el dato sí (M2M) |

### Pruébalo: un N+1 delante de tus ojos

Dos *views* con el mismo *serializer*; una con `select_related` y otra sin él. Cuenta las *queries* con 3 libros y con 30.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/39-consultas/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `consultas_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/39-consultas && cd ~/cursos/labs/39-consultas
# crea consultas_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python consultas_lab.py
```

```python
# consultas_lab.py: detectar un N+1 contando queries con 3 y con 30 filas
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x", ALLOWED_HOSTS=["*"], INSTALLED_APPS=[
        "django.contrib.auth", "django.contrib.contenttypes", "rest_framework", "__main__"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    REST_FRAMEWORK={"DEFAULT_PERMISSION_CLASSES": []},
)
django.setup()
from django.db import connection, models
from django.test.utils import CaptureQueriesContext
from django.urls import path
from rest_framework import generics, serializers
from rest_framework.test import APIClient

class Autor(models.Model):
    nombre = models.CharField(max_length=50)

class Libro(models.Model):
    titulo = models.CharField(max_length=50)
    autor = models.ForeignKey(Autor, on_delete=models.CASCADE)

class LibroSerializer(serializers.ModelSerializer):
    autor = serializers.CharField(source="autor.nombre")          # sigue una relación

    class Meta:
        model, fields = Libro, ["id", "titulo", "autor"]

class SinOptimizar(generics.ListAPIView):
    queryset = Libro.objects.all()
    serializer_class = LibroSerializer

class Optimizada(SinOptimizar):
    queryset = Libro.objects.select_related("autor")           # un JOIN: el autor viene con el libro

urlpatterns = [path("lenta/", SinOptimizar.as_view()), path("rapida/", Optimizada.as_view())]
with connection.schema_editor() as editor:
    editor.create_model(Autor)
    editor.create_model(Libro)

def queries(url):
    with CaptureQueriesContext(connection) as capturadas:
        APIClient().get(url)
    return len(capturadas)

for total in (3, 30):
    while Libro.objects.count() < total:
        Libro.objects.create(titulo="Dune", autor=Autor.objects.create(nombre="Frank Herbert"))
    print(f"{total:2} libros → queries en /lenta/: {queries('/lenta/'):2} · en /rapida/: {queries('/rapida/')}")
```

```text
 3 libros → queries en /lenta/:  4 · en /rapida/: 1
30 libros → queries en /lenta/: 31 · en /rapida/: 1
```

Lo que tienes que ver:

- **`/lenta/` hace 1 + N *queries***: una para los libros y una por cada autor. Con 3 libros, 4 *queries* parecen poca cosa; con 30, ya son 31. En una página de 20 sobre 25.000 libros, el problema no es el total de la tabla sino las *queries* **por página**.
- **`/rapida/` hace 1 *query* siempre**: el `JOIN` trae el autor con el libro. El *serializer* es el mismo; solo ha cambiado el `QuerySet`.
- **`CaptureQueriesContext` es lo que usa `django_assert_num_queries`** (pytest-django) por debajo: el test del §9 hace exactamente esta comparación.
- Juega con ello: cambia `select_related("autor")` por `prefetch_related("autor")`. Verás **2** *queries* constantes: una para los libros y otra para **todos** los autores a la vez. Para una FK basta el `JOIN`; para M2M (`autores`), `prefetch_related` es lo que toca.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Medir (silk, Sentry, `EXPLAIN ANALYZE`) | Saber **qué** es lento antes de tocar nada | Optimizas lo que no era y el problema sigue |
| `select_related` / `prefetch_related` / `annotate` en `get_queryset()` | Las relaciones del *serializer* en pocas *queries* | N+1: la lista tarda más cuantos más datos hay |
| Un `QuerySet` por *action* (+ `only()`) | La lista carga poco; el detalle, todo | Listas que traen `sinopsis` y JSON de OCR que nadie pinta |
| *Pagination* (o *cursor* si el `COUNT` pesa) | Respuestas acotadas | 20.000 objetos serializados en una *response* |
| `cache_page` + `vary_on_headers` | Respuestas iguales para todos, sin recalcular | Recalcular el catálogo de géneros en cada *request* |
| *Low-level cache* con clave versionada | El cálculo caro por hogar, invalidado al cambiar los datos | El *dashboard* recalcula todo en cada visita (o enseña datos viejos) |
| `ETag` + `If-None-Match` | 304 sin *body* si el cliente ya tiene la versión | Se serializa y se envía lo mismo una y otra vez |
| `APIClient` + `force_authenticate()` | Tests rápidos de *permissions* y lógica sin pasar por el *login* | Cada test hace *login* real: lento y frágil |
| Matriz de *permissions* con `parametrize` | Quién puede qué, en una tabla que se lee y se prueba | Una regresión de *security* que nadie ve |
| Test de *queries* constantes (pocas filas frente a muchas) | Detecta N+1 sin fijar números exactos | El N+1 que alguien añade el mes que viene llega a producción |
| Test del *schema* OpenAPI sin *warnings* | El contrato con Angular no se degrada | *Endpoints* sin documentar y tipos `any` en Angular |
| `Idempotency-Key` (clave del cliente + respuesta guardada) | Reintentar un `POST` sin repetir su efecto | Un corte de red y el reintento crea dos préstamos, o da 400 "ya existe" por un libro que sí se creó |
| `If-Match` + 412 (y 428 si falta) | Guardar solo si nadie lo ha cambiado desde que se leyó | El segundo que guarda borra sin saberlo el cambio del primero (*lost update*) |

### Dónde lo verás

- **En la biblioteca de prácticas**, `catalogo/api/views.py` (`LibroViewSet` con `only()` y `con_disponibles()` en `list`, `ETag` en `retrieve`, `If-Match` en `update` y `Idempotency-Key` en `create`; `cache_page` en `GeneroViewSet`), `catalogo/models.py` (la subconsulta de `con_disponibles()` que bajó el listado de 90 a 13 ms, y la versión del libro), `core/idempotencia.py` y `core/api/condiciones.py`.
- **En Gastos**, `finanzas/dashboard.py` (módulo 77): la *low-level cache* del *dashboard* con clave `dashboard:{hogar}:v{versión}:{mes}`; cambiar la versión invalida todos los meses de golpe.
- **En Gastos**, `finanzas/tests/test_api.py` (módulo 73) y `test_dashboard.py` (módulo 77) cuentan *queries*, y `hogares/tests/test_api.py` (módulo 71) es la matriz de roles (`admin`, `miembro`, `lector`, `ajeno`) con `parametrize`. El módulo 82 repasa la estrategia completa.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un test dice <code>django_assert_num_queries(4)</code> en el listado y pasa. ¿Garantiza que no hay N+1?</summary>

No: con los datos del test puede haber justo tres filas, y 1 + N = 4 por casualidad. Lo robusto es medir con pocas filas y con muchas y comprobar que el número **no cambia** (§9).
</details>

<details>
<summary>2. ¿Pondrías <code>cache_page(60 * 15)</code> en <code>GET /api/v1/movimientos/</code>?</summary>

No. Son datos **por usuario**: sin `vary_on_headers("Authorization")`, la *cache* podría servir los movimientos de Ana a Luis. Y aun con él, no podrías invalidarla al crear un movimiento. Para datos por usuario u hogar, *low-level cache* del cálculo caro con una clave versionada.
</details>

<details>
<summary>3. El listado de préstamos necesita <code>ejemplar.libro.titulo</code> y la multa (OneToOne inversa). ¿<code>select_related</code> o <code>prefetch_related</code>?</summary>

`select_related("ejemplar__libro", "multa")`: son relaciones "a uno" (FK y OneToOne, también la inversa) y caben en un `JOIN`. `prefetch_related` es para relaciones "a muchos" (M2M, FK inversa), donde un `JOIN` multiplicaría las filas.
</details>

<details>
<summary>4. ¿Qué celdas son las más importantes de una matriz de <i>permissions</i>?</summary>

Las que prueban lo que **no** se puede hacer: el anónimo (401), el que ve pero no puede tocar (403) y, sobre todo, el **otro usuario** que no debe ni ver lo ajeno (404). El caso feliz con un superusuario no prueba nada de *security*.
</details>

<details>
<summary>5. El <i>interceptor</i> de reintentos repite un <code>POST /prestamos/</code> tras un 503. ¿Qué hace falta para que no preste dos veces?</summary>

Una `Idempotency-Key` generada por el cliente para esa operación y repetida en cada reintento. El servidor guarda la respuesta de la primera ejecución y, ante la misma clave con el mismo cuerpo, la devuelve sin ejecutar nada (§12).
</details>

<details>
<summary>6. Ana y Luis abren el mismo libro; Ana guarda primero. ¿Qué responde la API al <code>PATCH</code> de Luis y por qué no "gana el último"?</summary>

412 Precondition Failed: su `If-Match` lleva la versión que leyó (la de antes del cambio de Ana) y ya no es la actual. Su formulario le avisa y le ofrece cargar la versión nueva, en vez de borrar sin saberlo lo que guardó Ana (§13).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión. **Parte A (*performance*):** medir (§1), el N+1 en *serializers* y su arreglo (§2), la *pagination* y el `COUNT` (§3), la *cache* de *responses* y el `ETag` (§4) y otros ajustes (§5). **Parte B (*testing*):** las herramientas (§6), la *authentication* en los tests (§7), la matriz de *permissions* (§8), el número de *queries* (§9), el formato de errores y el contrato (§10) y qué testear en cada *endpoint* (§11). **Parte C (escrituras seguras):** `Idempotency-Key` (§12) e `If-Match` (§13).

---

## Parte A · *Performance*

### 1. Mide primero

Antes de optimizar, mira **qué** es lento (módulo 30): silk en desarrollo (*queries* y tiempo por *endpoint*), Sentry *performance* en producción, y `EXPLAIN ANALYZE` para las *queries* que destacan. El 90 % de los problemas de una API Django son de **número de *queries*** o de ***queries* sin *index***, no de Python.

### 2. N+1 en *serializers*: el *pattern* de arreglo

Cada *field* de un *serializer* que sigue una relación es una *query* **por fila** si no está precargado (*prefetched*):

| En el *serializer* | En `get_queryset()` |
|---|---|
| `categoria = CategoriaSerializer()` (FK) | `.select_related("categoria")` |
| `source="ejemplar.libro.titulo"` | `.select_related("ejemplar__libro")` |
| `autores = AutorSerializer(many=True)` (M2M) | `.prefetch_related("autores")` |
| `lineas = LineaSerializer(many=True)` (FK inversa) | `.prefetch_related("lineas")` |
| Hijos filtrados u ordenados | `.prefetch_related(Prefetch("lineas", queryset=Linea.objects.order_by("orden")))` |
| `total_lineas = IntegerField()` | `.annotate(total_lineas=Count("lineas"))` |
| `SerializerMethodField` que consulta | `annotate` / `Subquery` / `Exists`, y el método lee el atributo |

```python
class GastoViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Gasto.objects.none()
        qs = Gasto.objects.filter(hogar__membresias__usuario=self.request.user)
        if self.action == "list":
            return (qs.select_related("categoria")
                      .annotate(tiene_ticket=Exists(Ticket.objects.filter(gasto=OuterRef("pk"))))
                      .only("id", "fecha", "concepto", "importe", "categoria__id", "categoria__nombre",
                            "categoria__color"))        # 📝 only(): menos columnas en listados grandes
        return qs.select_related("categoria", "ticket", "creado_por").prefetch_related("lineas", "etiquetas")
```

- **Un `QuerySet` por *action***: el listado necesita poco; el detalle, todo.
- `only()`/`defer()` cuando hay columnas pesadas (un `TextField` largo, un `JSONField` con el texto del OCR) que el listado no muestra. ⚠️ Acceder a un *field* diferido (*deferred*) hace una *query* **por fila**: el test de número de *queries* (sección 9) o `FETCH_RAISE` (módulo 09) te avisarán.

> 📝 Con el modo `FETCH_PEERS` de Django 6.1 (módulo 09), un acceso *lazy* a una relación carga **todas las filas del mismo lote** de una vez. Mitiga N+1 olvidados, pero no sustituye a `select_related`/`prefetch_related` explícitos: sigue siendo una *query* extra por relación y nivel, y oculta el problema en vez de mostrarlo.

### 3. *Pagination* y `COUNT`

`PageNumberPagination` hace `SELECT COUNT(*)` sobre el `QuerySet` filtrado. Si el `QuerySet` tiene `annotate` con `JOIN`s, Django los incluye en el `COUNT`. Si notas lentitud:

- Cuenta sobre un `QuerySet` más simple: un `Paginator` cuyo `count` quite las *annotations* y el orden.

  ```python
  from django.core.paginator import Paginator
  from django.utils.functional import cached_property
  from rest_framework.pagination import PageNumberPagination


  class PaginatorLigero(Paginator):
      @cached_property
      def count(self):
          return self.object_list.values("pk").order_by().count()   # SELECT COUNT(*) sin JOINs de más


  class PaginacionEstandar(PageNumberPagination):
      django_paginator_class = PaginatorLigero
  ```
- O usa ***cursor*** (sin `COUNT`) donde no hace falta el total (módulo 37).

### 4. *Cache* de *responses*

#### Lo que sí suele merecer la pena

Datos **caros de calcular**, **iguales para muchos usuarios** o que **cambian poco**: estadísticas del *dashboard*, catálogos de referencia (categorías por defecto, bancos soportados), resultados de APIs externas.

```python
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from django.views.decorators.vary import vary_on_headers


class GeneroViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Genero.objects.order_by("nombre")
    serializer_class = GeneroSerializer
    pagination_class = None

    @method_decorator(cache_page(60 * 15))                    # por fuera: al guardar, la response ya lleva el Vary
    @method_decorator(vary_on_headers("Accept-Language"))    # traducciones (módulo 28)
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)
```

`cache_page` además añade a la *response* `Cache-Control: max-age=900` (y `Expires`): no solo la guarda Django, también el navegador. Para los géneros es lo que quieres; para cualquier otra cosa, tenlo en cuenta.

#### `Cache-Control` en toda la API

¿Y las respuestas que no dicen nada? Sin `Cache-Control`, el navegador puede guardarlas con su propia **heurística** (RFC 9111), y un *proxy* intermedio, si la petición iba con *cookie* de sesión y no con `Authorization`, también. Para datos de un usuario no quieres ninguna de las dos cosas. Un *middleware* lo decide para todo `/api/` en un sitio:

```python
# core/middleware.py: el CabecerasDeLaAPIMiddleware del módulo 36 §9, con tres líneas más
from django.utils.cache import patch_cache_control


class CabecerasDeLaAPIMiddleware:
    ...
    def __call__(self, request):
        response = self.get_response(request)
        ...                                              # las cabeceras RateLimit (módulo 36)
        if request.path.startswith("/api/") and not response.has_header("Cache-Control"):
            if response.has_header("ETag"):
                patch_cache_control(response, private=True, no_cache=True)
            else:
                patch_cache_control(response, no_store=True)
        return response
```

- **Lo que la *view* ya decidió, se respeta**: `cache_page` de los géneros (arriba) o el `no-cache` del SSE de préstamos (módulo 24).
- **Con ETag, `private, no-cache`**: `no-cache` no es "no guardes", sino "guarda, pero pregunta antes de usarlo". El navegador manda `If-None-Match` y recibe un 304 sin cuerpo (las *conditional requests* de abajo). `private`: ningún *proxy* compartido.
- **Sin ETag, `no-store`**: no hay forma barata de revalidar, así que mejor que no se quede en el disco de un ordenador compartido.

El mismo *middleware* pone las cabeceras `RateLimit` del módulo 36. Gastos hace lo mismo en el *dashboard*, a mano (`"Cache-Control": "private, no-cache"`, módulo 77).

⚠️ `cache_page` en datos **por usuario** solo con `vary_on_headers("Authorization")`, y aun así cada usuario tiene su copia y no puedes invalidarla al cambiar un gasto. Para datos de usuario, mejor ***low-level cache*** (caché de bajo nivel) del cálculo caro (no de la *response* HTTP), con *key* por usuario/hogar e invalidación con *signals* (módulo 23):

```python
class Dashboard(APIView):
    @extend_schema(responses=DashboardSerializer)
    def get(self, request, version):
        hogar = hogar_activo(request)
        consulta = MesQuerySerializer(data=request.query_params)   # ?mes=octubre → 400, no un 500
        consulta.is_valid(raise_exception=True)
        mes = f"{consulta.validated_data.get('mes') or timezone.localdate():%Y-%m}"
        clave = f"dashboard:h{hogar.pk}:v{version_hogar(hogar.pk)}:{mes}"     # versión → invalidación en bloque
        datos = cache.get_or_set(clave, lambda: calcular_dashboard(hogar, mes), timeout=60 * 60)
        return Response(datos)
```

El ejemplo es de Gastos (módulo 77): `hogar_activo` es el hogar de la URL, ya comprobado. `version_hogar(id)` lee de la *cache* un contador por hogar, y una *signal* lo incrementa cada vez que se guarda o borra un movimiento de ese hogar: es el versionado del módulo 23 (§4). Al subir, las claves antiguas (`…:v7:…`) dejan de pedirse y caducan solas: se invalidan todos los meses a la vez sin borrar nada. En la biblioteca, lo mismo es `estadisticas_cacheadas()` de la solución.

> 🔐 **El `?mes=` va en la *key* de la *cache*: valídalo antes.** Leído a pelo con `query_params.get()`, `?mes=octubre` llega hasta `calcular_dashboard` (un 500), y `?mes=1`, `?mes=2`… crea una entrada de *cache* por cada valor inventado: cualquiera puede llenar Redis. El *serializer* de abajo lo resuelve.

#### *Query params* con un *serializer*

Un *serializer* no es solo para el *body*: valida igual de bien un `QueryDict`. Es lo que hay que usar en cuanto un *endpoint* lee un parámetro de la URL que no es un filtro de `django-filter` (esos ya los valida el `FilterSet`, módulo 37):

```python
class MesQuerySerializer(serializers.Serializer):
    mes = serializers.DateField(input_formats=["%Y-%m"], required=False, help_text="AAAA-MM (por defecto, el actual)")
```

- **Errores con el formato de siempre**: `is_valid(raise_exception=True)` da el mismo 400 que un *body* mal formado (módulo 38), con el nombre del parámetro como *field*.
- **Tipos ya convertidos**: `validated_data["mes"]` es un `date`, `IntegerField(min_value=1)` da un `int` y rechaza `0` o `abc`. Se acabó el `if carpeta.isdigit()` a mano.
- **Documentado en OpenAPI**: `@extend_schema(parameters=[MesQuerySerializer])` saca cada *field* como un parámetro *query*, con su tipo y su `help_text`. Un `OpenApiParameter` escrito a mano dice lo mismo dos veces y puede no coincidir con lo que la *view* hace.

En Gastos lo usan el *dashboard* (módulo 77), el listado de presupuestos y el de conversaciones del asistente (`ConversacionesQuerySerializer`, con `carpeta` y `q`).

#### *Conditional requests* (ETag)

El navegador (o Angular) guarda la *response* con su `ETag`; en la siguiente *request* envía `If-None-Match` y, si nada ha cambiado, el servidor responde **304 sin *body***. Así:

1. `GET /libros/7/` → `200`, `ETag: "4"`.
2. `GET /libros/7/` con `If-None-Match: "4"` → `304`, sin cuerpo.
3. Alguien edita el libro; el mismo `GET` → `200`, `ETag: "5"`.

Ahorra transferencia y serialización.

La ETag tiene que cambiar con **todo** lo que pinta el detalle. `actualizado` (`auto_now`) no vale: no cambia al añadir un autor (M2M) ni al renombrarlo, y un ETag hecho con él diría "no ha cambiado" cuando sí. Le damos al libro un número de **versión** que sube con cada cambio:

```python
# catalogo/models.py, en Libro
    version = models.PositiveIntegerField(default=1, editable=False)  # módulo 39: su ETag

    def save(self, *args, **kwargs):
        """Módulo 39: cada cambio sube la versión. F() la suma en la BD (dos guardados a la vez
        suben dos) y, desde Django 6.0, save() relee con RETURNING lo asignado con una expresión:
        después, libro.version ya es el número nuevo."""
        if not self._state.adding:
            self.version = models.F("version") + 1
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "version"}
        super().save(*args, **kwargs)
```

Lo que cambia el detalle sin pasar por `save()` del libro (sus autores y géneros, que son M2M, y el nombre de un autor) sube la versión con *signals*:

```python
# catalogo/signals.py
# ── módulo 39: la versión de un libro (su ETag) sube con todo lo que cambia su detalle ──
def _subir_version(libro_ids) -> None:
    Libro.objects.filter(pk__in=list(libro_ids)).update(version=F("version") + 1)


@receiver(m2m_changed, sender=Libro.autores.through, dispatch_uid="libro_autores_version")
@receiver(m2m_changed, sender=Libro.generos.through, dispatch_uid="libro_generos_version")
def relacion_cambiada(sender, instance, action, reverse, pk_set, **kwargs):
    if reverse and action == "pre_clear":  # autor.libros.clear(): después ya no se sabe cuáles
        _subir_version(instance.libros.values_list("pk", flat=True))
    elif action in {"post_add", "post_remove"}:
        _subir_version(pk_set if reverse else [instance.pk])
    elif action == "post_clear" and not reverse:
        _subir_version([instance.pk])


@receiver(post_save, sender=Autor, dispatch_uid="autor_renombrado_version")
def autor_renombrado(sender, instance, created, raw, **kwargs):
    if not (created or raw):  # su nombre sale en el detalle de sus libros
        _subir_version(instance.libros.values_list("pk", flat=True))
```

Y la ETag es esa versión:

```python
from django.utils.decorators import method_decorator
from django.views.decorators.http import condition


def etag_libro(request, pk, **kwargs) -> str | None:
    """Módulo 39: la ETag del detalle es la versión del libro, con una query de una columna (sin
    cargarlo ni serializarlo). Sube con todo lo que cambia el detalle: Libro.save() y signals.py."""
    version = Libro.objects.filter(pk=pk).values_list("version", flat=True).first()
    return None if version is None else str(version)  # None: no existe → el 404 de siempre


class LibroViewSet(viewsets.ModelViewSet):
    @method_decorator(condition(etag_func=etag_libro))
    def retrieve(self, request, *args, **kwargs):
        """Módulo 39: ETag. Si el cliente ya tiene esta versión, 304 sin serializar nada."""
        return super().retrieve(request, *args, **kwargs)
```

- **`condition()`** es el *decorator* de Django para *conditional requests*: llama a `etag_func` **antes** que a la *view* y, si el `If-None-Match` del cliente coincide, responde 304 sin ejecutarla (ni `get_object()` ni *serializer*). Compara como manda el RFC 9110: listas de ETags, ETags débiles (`W/"…"`) y el comodín `*`. Escribirlo a mano con un `if etag in cabecera` es fácil de hacer mal. Pone las comillas: devuelves `"7"` sin ellas y la cabecera sale `ETag: "7"`.
- `etag_func` recibe la *request* y los `kwargs` de la URL (`pk`, y `version` por el *versioning*). Con una *query* de una columna basta: la gracia es no cargar ni serializar el libro.
- **Lo que no está en el detalle no sube la versión.** Un préstamo cambia los ejemplares disponibles, que salen en el **listado**, no en el detalle: la ETag del detalle no tiene por qué cambiar (y no debe: §13 la usa para detectar ediciones, y un préstamo no lo es).
- **Ojo con los *permissions*:** DRF comprueba la *authentication* y los *permissions* de la *view* antes de llamar a `retrieve`, pero en un 304 `get_object()` no llega a ejecutarse: ni el filtro de `get_queryset()` ni `check_object_permissions()`. En el catálogo da igual (todos los libros son visibles para cualquier usuario autenticado). Con recursos por usuario (los movimientos de un hogar en Gastos), calcula el ETag sobre **el mismo *queryset* filtrado** que usa la *view*, o devuelve `None` si el usuario no puede ver el objeto. Si no, un 304 le confirmaría a quien no tiene acceso que el recurso existe y no ha cambiado.
- `method_decorator` adapta un *decorator* de *views* de función a un método de la *view* (el mismo que ya usaste con `cache_page`).
- La misma ETag sirve para lo contrario: **no pisar el cambio de otro** al modificar (`If-Match` y 412). Es la Parte C (§13).

Para toda la API existe `ConditionalGetMiddleware` de Django: calcula un ETag del ***body*** (ahorra transferencia, no trabajo del servidor). El ETag calculado a partir de la versión ahorra también la carga del objeto y la serialización. Ojo con CORS: el navegador oculta a Angular las cabeceras que no estén en `CORS_EXPOSE_HEADERS` (con `ETag` dentro).

### 5. Otros ajustes

- **Compresión**: gzip/brotli en nginx (módulo 65), no en Django.
- **Renderer JSON más rápido**: `drf-orjson-renderer` sustituye a `JSONRenderer` (orjson es varias veces más rápido serializando). Notable en respuestas grandes.
- ***Responses* grandes de solo lectura** (datos de un gráfico): `values()` + `Response(list(...))` sin *serializer*.
- **`ATOMIC_REQUESTS`**: cómodo, pero abre una *transaction* por *request* incluso en `GET`. En APIs con mucho tráfico de lectura, *transactions* explícitas en los *services*.
- ***Persistent connections***: `CONN_MAX_AGE` y `CONN_HEALTH_CHECKS = True`, o el *connection pool* de psycopg 3 (`"OPTIONS": {"pool": True}`, módulo 11).
- **Async**: DRF es síncrono: su *authentication*, sus *permissions* y su *throttling* son código síncrono, y una *view* `async` tendría que pasar por `sync_to_async` en cada *request*. Para *endpoints* que esperan a varias APIs externas, una *async view* de Django (módulo 24) o `adrf`. No hagas async una API CRUD normal.


#### *Transactions* en la API: las reglas en un sitio

Están repartidas por el curso (módulos 09, 30, 34 y 38); juntas, caben en una tabla:

| Regla | Por qué | Dónde se explica |
|---|---|---|
| `@transaction.atomic` en el *service* que escribe en varias tablas, no `ATOMIC_REQUESTS` | La *transaction* dura lo que dura la escritura, no la *request* entera (ni los `GET`). La biblioteca lo hace así: `prestamos/services.py` | 09 §7 |
| `select_for_update()` dentro de ese `atomic` cuando dos *requests* pueden leer y escribir la misma fila (el último ejemplar) | Sin bloqueo, las dos leen "queda 1" y las dos prestan | 09 §8 |
| Tareas de Celery, *emails* y avisos, con `transaction.on_commit(...)` | Si la *transaction* se deshace, la tarea no debe salir; y si sale antes del `COMMIT`, el *worker* no encuentra la fila | 09 §7 |
| En los tests, `django_capture_on_commit_callbacks(execute=True)` | Cada test de `pytest-django` corre dentro de una *transaction* que nunca se confirma: sin esto, los `on_commit` no se ejecutan y el test no ve la tarea | 31, `usuarios/tests/test_api_auth.py` |
| `set_rollback()` en el *exception handler* propio | Si usas `ATOMIC_REQUESTS`, que un 409 o un 500 *respondido* no confirme lo que la *view* ya escribió | 38 |
| No escribas en la BD dentro del generador de un `StreamingHttpResponse` | La *view* devuelve antes de generar el cuerpo: un `atomic` abierto en la *view* ya se cerró cuando el generador corre | 30 §4 (es el mismo motivo por el que allí se pierde el contexto) |

> 💡 **¿Y si un día pones `ATOMIC_REQUESTS = True`?** Las reglas siguen valiendo: el `atomic` del *service* pasa a ser un *savepoint* dentro de la *transaction* de la *request*, `on_commit` espera al `COMMIT` final y `set_rollback()` ya está en el *handler*. Lo único que cambia es el coste: una *transaction* por cada `GET`.
---

## Parte B · *Testing* de la API

### 6. Herramientas

```python
from rest_framework.test import APIClient, APIRequestFactory, APITestCase, force_authenticate
```

- **`APIClient`**: como el `Client` de Django, pero envía el cuerpo como `multipart` salvo que pases `format="json"` o fijes `"TEST_REQUEST_DEFAULT_FORMAT": "json"` en `REST_FRAMEWORK` (la biblioteca lo tiene desde el módulo 32: por eso los tests no lo repiten); además, `credentials()` y `force_authenticate()`. Lo usaremos casi siempre (con pytest, módulo 31).
- **`APIRequestFactory`**: construye *requests* para llamar a una *view* directamente, sin URLs ni *middleware*. Útil para probar una *permission class* o un *mixin* aislado.
- **`APITestCase`**: `TestCase` con `self.client` = `APIClient`.

### 7. *Authentication* en los tests

```python
@pytest.fixture
def api_socio(socio):
    c = APIClient()
    c.force_authenticate(socio)          # salta la autenticación: rápido; prueba permisos y lógica
    return c


@pytest.fixture
def api_jwt(socio):
    c = APIClient()
    token = RefreshToken.for_user(socio).access_token
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")     # autenticación real
    return c
```

- `force_authenticate` en la mayoría de tests.
- *Tokens* reales en los tests **de *authentication*** (módulo 35) y en alguno *end-to-end* (E2E).

### 8. Matriz de *permissions* con `parametrize`

Lo más importante que testear en una API. Una tabla deja claro **quién puede qué** y detecta regresiones:

```python
import pytest

ANON, SOCIO, OTRO, BIBLIO = "anonimo", "socio", "otro_socio", "bibliotecario"


@pytest.fixture
def clientes(socio, otro_socio, bibliotecario):
    def cliente(rol):
        c = APIClient()
        usuario = {SOCIO: socio, OTRO: otro_socio, BIBLIO: bibliotecario}.get(rol)
        if usuario:
            c.force_authenticate(usuario)
        return c
    return cliente


@pytest.mark.django_db
@pytest.mark.parametrize("rol, metodo, esperado", [
    (ANON,   "get",    401),
    (SOCIO,  "get",    200),
    (OTRO,   "get",    404),     # 🔐 no existe para él
    (BIBLIO, "get",    200),
    (SOCIO,  "delete", 405),     # sin destroy: un préstamo no se borra…
    (BIBLIO, "delete", 405),     # …ni siquiera el bibliotecario
])
def test_permisos_detalle_prestamo(clientes, prestamo_de_socio, rol, metodo, esperado):
    url = f"/api/v1/prestamos/{prestamo_de_socio.pk}/"
    respuesta = getattr(clientes(rol), metodo)(url)
    assert respuesta.status_code == esperado, respuesta.json()
```

### 9. Número de *queries* por *endpoint*

```python
from django.db import connection
from django.test.utils import CaptureQueriesContext


def consultas(api, url) -> int:
    with CaptureQueriesContext(connection) as capturadas:
        assert api.get(url).status_code == 200
    return len(capturadas)


@pytest.mark.django_db
def test_listado_libros_consultas_constantes(api_socio):
    LibroFactory.create_batch(3)
    pocas = consultas(api_socio, "/api/v1/libros/")
    LibroFactory.create_batch(30)
    assert consultas(api_socio, "/api/v1/libros/") == pocas    # 🔑 las mismas con 33 libros que con 3
```

`django_assert_num_queries(n)` queda para cuando sí importa el número exacto, como en `test_only_no_provoca_cargas_perezosas` de la solución (una sola *query*).

> 🔎 **Comprobado:** si `LibroListaSerializer` tuviera `genero_principal = CharField(source="generos.first.nombre")`, este test daría **7 *queries* con 3 libros** (4 + una por libro) y 37 con 33: el N+1 que describe el módulo 33 aparece a la primera. Con `generos` como `SlugRelatedField(many=True)` sobre el `prefetch_related`, se queda en 4.

Comparar con más datos es la forma más robusta de detectar N+1: el número exacto puede cambiar por motivos legítimos, pero **no debe crecer con las filas**.

### 10. Formato de errores y contrato

```python
@pytest.mark.django_db
def test_error_de_validacion_con_formato(api_bibliotecario):
    r = api_bibliotecario.post("/api/v1/libros/", {"titulo": "", "isbn": "123"})
    assert r.status_code == 400
    cuerpo = r.json()
    assert cuerpo["type"] == "validacion"
    assert set(cuerpo["errors"]) >= {"titulo", "isbn", "autores_ids"}
    assert cuerpo["request_id"]


def test_esquema_openapi_sin_avisos():
    from django.core.management import call_command
    call_command("spectacular", "--validate", "--fail-on-warn", "--file", "/dev/null")
```

Y en la CI, comparar el `schema.yml` generado con el del repositorio: si cambia sin que nadie lo haya revisado, el *pipeline* falla (módulo 66). Angular regenera sus tipos a partir de él.

### 10b. El contrato, comprobado por la máquina: schemathesis

El `schema.yml` promete cosas: qué *status* devuelve cada *endpoint*, qué forma tiene el JSON, qué parámetros acepta. Los tests de arriba comprueban los casos que se te ocurren. **[schemathesis](https://schemathesis.readthedocs.io/)** lee el *schema*, genera cientos de *requests* con *property-based testing* (Hypothesis: un id negativo, un texto de mil caracteres, un filtro con un espacio) y comprueba cada respuesta contra lo prometido:

Se instala con `uv add --dev schemathesis` y necesita el `schema.yml` del módulo 38 (`uv run python manage.py spectacular --file schema.yml`):

```python
# core/tests/test_contrato_schemathesis.py
from pathlib import Path

import pytest
import schemathesis
from django.conf import settings
from django.core.signals import request_finished, request_started
from django.db import close_old_connections
from hypothesis import HealthCheck
from hypothesis import settings as hypothesis_settings
from rest_framework_simplejwt.tokens import RefreshToken
from schemathesis.checks import negative_data_rejection, positive_data_acceptance

from config.wsgi import application

ESQUEMA = schemathesis.openapi.from_path(Path(settings.BASE_DIR) / "schema.yml")
ESQUEMA.app = application  # las requests van a la app WSGI, sin servidor ni red
# Solo lectura: escribir con datos al azar no deja nada que comprobar y ensucia la BD de cada
# caso. Fuera también lo que no es JSON (el CSV de exportar)
LECTURAS = ESQUEMA.include(method="GET").exclude(path_regex=r"/exportar/$")

# Dos checks dan por hecho que el schema dice todo lo que se valida, y aquí no puede:
# - ?genero=0 cumple el schema (un integer) y es un 400 legítimo: ese género no existe.
# - ?page_size=abc no lo cumple y DRF lo ignora (usa el de por defecto) en vez de dar un 400.
# Los demás (ningún 500, status documentados, JSON con la forma del schema...) siguen activos.
NO_APLICAN = [positive_data_acceptance, negative_data_rejection]


@pytest.fixture
def sin_cerrar_la_conexion():
    """Llamar a la app WSGI directamente dispara request_finished, que cierra la conexión a la BD
    (close_old_connections) y con ella la transacción del test. El Client de Django hace lo mismo
    que aquí: desconectarlo mientras dura la request."""
    request_started.disconnect(close_old_connections)
    request_finished.disconnect(close_old_connections)
    yield
    request_started.connect(close_old_connections)
    request_finished.connect(close_old_connections)


@pytest.fixture
def token(bibliotecario, sin_cerrar_la_conexion):
    return str(RefreshToken.for_user(bibliotecario).access_token)


@pytest.mark.django_db
@LECTURAS.parametrize()
@hypothesis_settings(
    max_examples=25,  # por operación: suficiente para la CI y por debajo del throttle (300/min)
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],  # el token sirve para todos
)
def test_la_api_cumple_su_schema(case, token):
    case.call_and_validate(
        headers={"Authorization": f"Bearer {token}"}, excluded_checks=NO_APLICAN
    )
```

Sale un test por operación (`test_la_api_cumple_su_schema[GET /api/v1/libros/{id}/]`), y cada fallo trae el `curl` para reproducirlo. La primera vez que corrió en la biblioteca encontró tres cosas que ningún test había visto:

| Lo que encontró | Por qué | El arreglo |
|---|---|---|
| `GET /libros/%20/` → **500** | El *router* acepta cualquier cosa como `pk` (`[^/.]+`), y la ETag del detalle consultaba la BD con `pk=" "` antes que `get_object()` | `lookup_value_regex = r"\d+"` en los *ViewSets* con `id` numérico: `/libros/abc/` ya no casa con la URL (404) |
| `/prestamos/vencidos/` devolvía una lista paginada y el *schema* decía "un `Prestamo`" | Una `@action` no sabe qué devuelve: drf-spectacular usa el *serializer* tal cual | `@extend_schema(responses=PrestamoSerializer(many=True))` |
| 400, 401, 403, 404 y 429 sin documentar en casi todo | drf-spectacular solo escribe el 200/201 | Una `AutoSchema` propia, abajo |

```python
# core/api/esquema.py — "DEFAULT_SCHEMA_CLASS": "core.api.esquema.EsquemaConErrores"
ESCRIBEN = {"POST", "PUT", "PATCH"}


class EsquemaConErrores(AutoSchema):
    def _get_response_bodies(self, direction="response"):
        respuestas = super()._get_response_bodies(direction)
        for codigo in self._errores_posibles():
            respuestas.setdefault(codigo, self._get_response_for_code(ProblemaSerializer, codigo))
        return dict(sorted(respuestas.items()))

    def _errores_posibles(self):
        listado = self.method == "GET" and self._is_list_view()
        if self.method in ESCRIBEN or listado:  # datos mal formados o un filtro inválido
            yield "400"
        if not all(isinstance(p, AllowAny) for p in self.view.get_permissions()):
            yield from ("401", "403")
        if "{" in self.path or listado:  # un id que no existe, o una página que no existe
            yield "404"
        if self.view.get_throttles():
            yield "429"
```

- **`setdefault`**: si la *view* ya documenta un código (el 401 del login, los 412/428 de `If-Match`), manda la *view*. `_get_response_bodies` y `_get_response_for_code` son métodos internos de drf-spectacular (empiezan por `_`): fija la versión y revisa este archivo al actualizar.
- **Los tipos de Angular ganan**: `npm run api:tipos` regenera `schema.d.ts` y cada operación lleva sus errores con la forma de `Problema` (módulo 51).
- **Solo `GET`** en la CI: rápido (unos segundos) y sin efectos. Para las escrituras, schemathesis tiene modo *stateful* (encadena `POST` → `GET` → `DELETE` siguiendo los *links* del *schema*); merece la pena contra un entorno desechable, no en cada *push*.
- **La conexión a la BD.** Es el detalle que más cuesta encontrar: sin `sin_cerrar_la_conexion`, cada *request* cierra la conexión del test y todo lo que sigue falla con `the connection is closed`.

> 💡 **También desde la terminal**, contra un servidor arrancado: `uv run schemathesis run http://localhost:8000/api/schema/ --header "Authorization: Bearer …"`. Útil para explorar; el test de pytest es lo que queda en la CI.

### 11. Qué testear en cada *endpoint* (lista de comprobación)

- ✅ Caso feliz (*happy path*) y forma de la *response* (*fields* clave).
- ✅ Validación: un test por regla de negocio importante (400 con el *field*).
- ✅ *Authentication* (401) y la matriz de *permissions* (403/404).
- ✅ Errores de dominio (*domain errors*: 409/422 con su `type`).
- ✅ *Filters*, *search*, *ordering* y *pagination* principales.
- ✅ Número de *queries* constante en listados.
- ✅ Efectos secundarios (*side effects*): *task* encolada (`on_commit`), email, notificación, auditoría.
- ✅ Archivos: tipo y tamaño no permitidos.

## Parte C · Escrituras que aguantan reintentos y ediciones a la vez

Las lecturas se pueden repetir sin miedo: un `GET` dos veces devuelve lo mismo. Las escrituras, no. Dos situaciones que pasan todos los días en una API con usuarios reales:

- **La respuesta se pierde.** El bibliotecario pulsa "Guardar", el `POST /libros/` llega, el libro se crea… y la red se corta antes de que vuelva el 201. Angular solo ve un error. Si reintenta (él o el *interceptor* del módulo 51), el segundo `POST` da **400: "ya existe un libro con ese ISBN"**, y el usuario cree que no se guardó. Con `POST /prestamos/` es peor: el reintento choca con el préstamo que hizo el primero (409) o, en un *endpoint* sin regla de unicidad, **crea otro**.
- **Dos personas editan lo mismo.** Ana y Luis abren la ficha de *Dune* a la vez. Ana corrige el título y guarda; Luis cambia las páginas y guarda después, con el formulario que cargó antes: su `PATCH` lleva el título viejo y **pisa el de Ana** sin que nadie se entere (*lost update*, la actualización perdida).

### 12. *Idempotency-Key*: repetir un `POST` no repite su efecto

Una operación es **idempotente** si hacerla una vez o varias deja lo mismo (`GET`, `PUT`, `DELETE` lo son por definición en HTTP; `POST`, no). El *pattern* estándar para que un `POST` también lo sea es la cabecera `Idempotency-Key` (la usan Stripe, PayPal o Adyen, y la describe el *draft* del IETF [The Idempotency-Key HTTP Header Field](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/)):

1. El cliente genera una **clave única por operación** (un UUID) y la manda: `Idempotency-Key: 6f1c…`. Si reintenta, manda **la misma**.
2. El servidor, la primera vez, ejecuta y **guarda lo que respondió** con esa clave.
3. Si llega otra petición con la misma clave y el mismo cuerpo, responde **lo guardado sin ejecutar nada**, con `Idempotent-Replayed: true` para que se note.

Las decisiones que lo hacen correcto (y que suelen salir en una entrevista):

| Decisión | Por qué |
|---|---|
| La clave es **de cada usuario** (`UniqueConstraint(usuario, clave)`) | La de otro no choca con la tuya ni te deja leer su respuesta |
| Se guarda una **huella** (*hash*) del método, la ruta y el cuerpo | Misma clave con otro cuerpo es un error del cliente: **422**, no se devuelve la respuesta de otra cosa |
| La fila se reserva **antes** de ejecutar, en su propia transacción | Dos peticiones simultáneas con la misma clave: la segunda ve la primera "en curso" y recibe **409** (el cliente espera y reintenta). Un `get()` seguido de `create()` sería una carrera: los dos `get()` no encuentran nada |
| Solo se guardan los **2xx** | Un 400, un 409 de negocio o un 500 no cambiaron nada: el reintento se ejecuta otra vez y obtiene la respuesta que toque entonces |
| Una reserva **abandonada** (en curso desde hace más de 5 minutos) no bloquea | Si el proceso murió a medias, la clave no se queda inservible para siempre |
| Caducan a las **24 h** (una tarea diaria las borra) | Lo que el cliente puede tardar en reintentar; no es un histórico |

El modelo, en `core`:

```python
# core/models.py
class ClaveIdempotencia(models.Model):
    """Módulo 39: una Idempotency-Key ya vista y lo que respondimos (core/idempotencia.py)."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    clave = models.CharField(max_length=255)
    huella = models.CharField(max_length=64)  # sha256 del método, la ruta y el cuerpo
    completada = models.BooleanField(default=False)  # False: la primera aún se está ejecutando
    status = models.PositiveSmallIntegerField(null=True)
    cuerpo = models.JSONField(null=True, encoder=DjangoJSONEncoder)  # Decimal y fechas, como texto
    creada = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario", "clave"], name="clave_idempotencia_unica")
        ]
        # la purga diaria busca por fecha
        indexes = [models.Index(fields=["creada"], name="clave_idempotencia_creada")]

    def __str__(self):
        return self.clave
```

Y el *decorator*, que envuelve el método de la *view* que crea algo:

```python
# core/idempotencia.py — Idempotency-Key: repetir un POST no repite su efecto (módulo 39)
"""El cliente manda una clave única por operación (Idempotency-Key: <uuid>) y la repite si
reintenta. La primera vez se ejecuta y se guarda lo que respondimos; las siguientes, con la misma
clave y el mismo cuerpo, reciben esa misma respuesta sin volver a ejecutar nada
(Idempotent-Replayed: true).

- La clave es de cada usuario: la de otro no choca con la tuya ni te deja ver su respuesta.
- Misma clave con otro cuerpo (u otra ruta) → 422: es un error del cliente, no un reintento.
- Si la primera aún se está ejecutando → 409: el cliente espera y reintenta.
- Solo se guardan los 2xx. Un error (400, 409 de negocio, 500) no ha cambiado nada: el reintento
  vuelve a ejecutarse y obtiene la respuesta que toque entonces.
"""

import functools
import hashlib
import json
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from core.models import ClaveIdempotencia

CABECERA_IDEMPOTENCIA = OpenApiParameter(
    "Idempotency-Key",
    str,
    OpenApiParameter.HEADER,
    description="Una clave única por operación (un UUID). Repetida con el mismo cuerpo, devuelve "
    "la misma respuesta sin volver a ejecutar nada (Idempotent-Replayed: true).",
)

VIGENCIA = timedelta(hours=24)  # lo que el cliente puede tardar en reintentar (y lo que se guarda)
# Una en curso desde hace más de esto no va a terminar (el proceso murió): se puede repetir
EN_CURSO_MAXIMO = timedelta(minutes=5)


class ClaveReutilizada(APIException):
    status_code = 422
    default_code = "clave_idempotencia_reutilizada"
    default_detail = _(
        "Esta Idempotency-Key ya se usó con otra petición: genera una nueva para cada operación."
    )


class PeticionEnCurso(APIException):
    status_code = 409
    default_code = "peticion_en_curso"
    default_detail = _(
        "La petición con esta Idempotency-Key aún se está procesando. Reinténtala en unos segundos."
    )


def idempotente(metodo):
    """Para el método de una view que crea algo (create de un ViewSet, post de una APIView)."""

    @functools.wraps(metodo)
    def envoltura(self, request, *args, **kwargs):
        clave = request.headers.get("Idempotency-Key")
        if clave is None:
            return metodo(self, request, *args, **kwargs)  # sin cabecera: como siempre
        if not (1 <= len(clave) <= 255 and clave.isprintable()):
            mensaje = _("Debe tener entre 1 y 255 caracteres imprimibles.")
            raise ValidationError({"Idempotency-Key": [mensaje]})
        registro = _reservar(request.user, clave, _huella(request))
        if registro.completada:
            repetida = {"Idempotent-Replayed": "true"}
            return Response(registro.cuerpo, status=registro.status, headers=repetida)
        try:
            respuesta = metodo(self, request, *args, **kwargs)
        except BaseException:
            registro.delete()  # no se hizo nada: que el reintento pueda ejecutarse
            raise
        if 200 <= respuesta.status_code < 300:
            registro.completada, registro.status = True, respuesta.status_code
            registro.cuerpo = respuesta.data
            registro.save(update_fields=["completada", "status", "cuerpo"])
        else:
            registro.delete()
        return respuesta

    return envoltura


def _huella(request) -> str:
    """Qué se pidió: método, ruta y cuerpo, con las claves ordenadas (el mismo JSON, la misma
    huella aunque llegue en otro orden)."""
    cuerpo = json.dumps(request.data, sort_keys=True, default=str)
    return hashlib.sha256(f"{request.method} {request.path}\n{cuerpo}".encode()).hexdigest()


def _reservar(usuario, clave: str, huella: str, intentos: int = 2) -> ClaveIdempotencia:
    """Crea la fila "en curso" en su propia transacción, ya confirmada: una petición simultánea
    con la misma clave la ve. Lo garantiza la UniqueConstraint; un get() y luego un create()
    sería una carrera (los dos get() a la vez no encuentran nada)."""
    try:
        with transaction.atomic():
            return ClaveIdempotencia.objects.create(usuario=usuario, clave=clave, huella=huella)
    except IntegrityError:
        pass
    registro = ClaveIdempotencia.objects.filter(usuario=usuario, clave=clave).first()
    ahora = timezone.now()
    caducada = registro and registro.creada < ahora - VIGENCIA
    abandonada = registro and not registro.completada and registro.creada < ahora - EN_CURSO_MAXIMO
    if registro is None or caducada or abandonada:
        if intentos == 0:
            raise PeticionEnCurso()  # otra petición la está reservando ahora mismo
        if registro:
            registro.delete()
        return _reservar(usuario, clave, huella, intentos - 1)
    if registro.huella != huella:
        raise ClaveReutilizada()
    if not registro.completada:
        raise PeticionEnCurso()
    return registro


def purgar_caducadas() -> int:
    """Las de hace más de VIGENCIA ya no sirven: la tarea diaria de core/tasks.py las borra."""
    limite = timezone.now() - VIGENCIA
    borradas, _por_modelo = ClaveIdempotencia.objects.filter(creada__lt=limite).delete()
    return borradas
```

- **`transaction.atomic()` alrededor del `create()`**: sin `ATOMIC_REQUESTS` (nuestro caso) es una transacción que se confirma al salir del `with`, y por eso una petición simultánea ya ve la fila. Si hay una transacción abierta (los tests), es un *savepoint*: si la `UniqueConstraint` salta, se deshace solo ese `INSERT` y se puede seguir, pero la reserva no se ve desde otra conexión hasta el `COMMIT` final. Con `ATOMIC_REQUESTS = True`, este diseño necesitaría reservar fuera de la transacción de la *request*.
- **`request.data`, no `request.body`**: DRF ya ha leído el cuerpo; la huella se calcula sobre lo parseado, con `sort_keys=True`, para que `{"a":1,"b":2}` y `{"b":2,"a":1}` sean la misma petición.
- **`respuesta.data`** se guarda en un `JSONField` con `DjangoJSONEncoder` (los `Decimal` y las fechas, como texto, que es como los envía el *serializer*).

Se aplica a los dos *endpoints* que crean algo que un socio o un bibliotecario no querría duplicar:

```python
# catalogo/api/views.py
@extend_schema_view(
    create=extend_schema(parameters=[CABECERA_IDEMPOTENCIA]),   # el update y el partial_update, en §13
)
class LibroViewSet(viewsets.ModelViewSet):
    ...

    @idempotente  # módulo 39 (el docstring es la descripción en OpenAPI)
    def create(self, request, *args, **kwargs):
        """Con Idempotency-Key, repetir el alta no crea otro libro: devuelve el de la primera vez."""
        return super().create(request, *args, **kwargs)
```

```python
# prestamos/api/views.py, en PrestamoViewSet
    @extend_schema(
        request=PrestarSerializer,
        parameters=[CABECERA_IDEMPOTENCIA],  # módulo 39
        responses={...},
    )
    @idempotente  # módulo 39: el reintento de un préstamo no presta dos veces
    def create(self, request, *args, **kwargs):  # POST /prestamos/ → servicio
        ...
```

`CABECERA_IDEMPOTENCIA` documenta la cabecera en el *schema* (y Angular la ve en sus tipos generados). La cabecera es **opcional**: sin ella, el *endpoint* funciona como siempre. Y la purga, en `core/tasks.py` con su entrada en `CELERY_BEAT_SCHEDULE` (módulo 26):

```python
# core/tasks.py
from celery import shared_task

from core.idempotencia import purgar_caducadas


@shared_task
def purgar_claves_idempotencia() -> int:
    """Módulo 39: cada noche, las Idempotency-Key de hace más de 24 h (ya no hay reintentos)."""
    return purgar_caducadas()
```

```python
# config/settings/base.py
CELERY_BEAT_SCHEDULE = {
    "purgar-claves-idempotencia": {  # módulo 39
        "task": "core.tasks.purgar_claves_idempotencia",
        "schedule": crontab(hour=3, minute=0),
    },
    ...
}
```

`ClaveReutilizada` (422) y `PeticionEnCurso` (409) son `APIException` propias. Para que salgan en el formato único con su `default_code` como `type`, el `manejador_errores` del módulo 38 necesita una línea más:

```python
# core/api/exceptions.py, en manejador_errores, donde se elige el tipo y el título
    codigo = respuesta.status_code
    # Las de la tabla, con su código; una APIException propia (409, 412, 422, 428…), con el suyo
    propio = (getattr(exc, "default_code", "error"), getattr(exc, "default_detail", _("Error.")))
    tipo, titulo = TITULOS.get(codigo) or propio
    ...
    if detalle is not None and str(detalle) == str(titulo):
        detalle = None  # el título ya lo dice
```

Los tests dicen lo que importa:

```python
# catalogo/tests/test_escrituras_seguras.py
from rest_framework.test import APIClient

from catalogo.tests.factories import AutorFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db
LIBROS = "/api/v1/libros/"


def personal():                                   # un bibliotecario autenticado
    api = APIClient()
    api.usuario = UsuarioFactory(bibliotecario=True)
    api.force_authenticate(api.usuario)
    return api


def alta(isbn="9780441172719", titulo="Dune"):    # el body de un alta válida
    return {"titulo": titulo, "isbn": isbn, "autores_ids": [AutorFactory().pk]}


def test_reintentar_un_alta_con_la_misma_clave_no_crea_otro_libro():
    api, datos = personal(), alta()
    primera = api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"})
    repetida = api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"})
    assert primera.status_code == repetida.status_code == 201
    assert repetida.json() == primera.json() and repetida["Idempotent-Replayed"] == "true"
    assert Libro.objects.count() == 1
    # sin la clave, el reintento es un 400 (el ISBN ya existe): el usuario creería que no se guardó
    assert api.post(LIBROS, datos).status_code == 400


def test_la_misma_clave_con_otro_cuerpo_es_422():
    api, datos = personal(), alta()
    assert api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"}).status_code == 201
    r = api.post(LIBROS, {**datos, "titulo": "Otro"}, headers={"Idempotency-Key": "alta-1"})
    assert (r.status_code, r.json()["type"]) == (422, "clave_idempotencia_reutilizada")
    assert Libro.objects.count() == 1


def test_un_error_no_se_guarda_y_el_reintento_vuelve_a_ejecutarse():
    api, datos = personal(), alta()
    r = api.post(LIBROS, {**datos, "autores_ids": []}, headers={"Idempotency-Key": "alta-1"})
    assert r.status_code == 400 and not ClaveIdempotencia.objects.exists()
    assert api.post(LIBROS, datos, headers={"Idempotency-Key": "alta-1"}).status_code == 201


def test_prestar_dos_veces_con_la_misma_clave_es_un_solo_prestamo(socio):
    ejemplar = EjemplarFactory()
    api = APIClient()
    api.force_authenticate(socio)
    cuerpo = {"ejemplar_id": ejemplar.pk}
    primera = api.post("/api/v1/prestamos/", cuerpo, headers={"Idempotency-Key": "prestar-1"})
    repetida = api.post("/api/v1/prestamos/", cuerpo, headers={"Idempotency-Key": "prestar-1"})
    assert primera.status_code == repetida.status_code == 201
    assert repetida.json()["id"] == primera.json()["id"] and Prestamo.objects.count() == 1
    # sin la clave, el reintento choca con el préstamo que ya hizo la primera
    assert api.post("/api/v1/prestamos/", cuerpo).json()["type"] == "ejemplar_no_disponible"
```

> 🔎 **Comprobado:** sin `@idempotente`, `test_reintentar_un_alta_con_la_misma_clave_no_crea_otro_libro` falla en la segunda petición con un **400** (`isbn: Ya existe un libro con este ISBN`), y el de préstamos con un **409** `ejemplar_no_disponible`: exactamente lo que vería el usuario tras un corte de red.

En el lado de Angular (módulos 51 y 53), la clave la genera quien hace la operación y se reutiliza en cada reintento: con ella, el *interceptor* de reintentos también puede repetir un `POST`.

### 13. Ediciones simultáneas: `If-Match` y 412

Dos formas de evitar el *lost update*:

- **Bloqueo pesimista** (*pessimistic locking*): bloquear el libro mientras alguien lo edita. En una web no sirve: el usuario puede tener el formulario abierto diez minutos (o cerrar la pestaña y no volver), y nadie más podría tocarlo.
- **Bloqueo optimista** (*optimistic locking*, *optimistic concurrency*): no se bloquea nada mientras se edita. Al **guardar**, se comprueba que nadie lo ha cambiado desde que se leyó; si alguien lo hizo, se rechaza y el usuario decide. Es lo normal en una API.

HTTP ya tiene las piezas, y la ETag de §4 es justo "la versión que leí":

1. `GET /libros/7/` → `ETag: "4"`.
2. `PATCH /libros/7/` con `If-Match: "4"`: "modifícalo solo si sigue siendo la versión 4".
3. Si es la 4: se guarda y la respuesta trae `ETag: "5"`. Si ya no lo es (Ana guardó antes): **412 Precondition Failed** y no se toca nada.
4. Sin `If-Match`: **428 Precondition Required** (RFC 6585). Exigirla es la diferencia entre "protegemos las ediciones" y "las protegemos si el cliente se acuerda".

```python
# core/api/condiciones.py — ediciones simultáneas: If-Match, 412 y 428 (módulo 39)
"""Optimistic concurrency (bloqueo optimista) con la ETag del detalle. El cliente guarda la ETag
que leyó y la devuelve en If-Match al modificar: si el recurso ha cambiado entretanto, 412
Precondition Failed en vez de pisar el cambio de otro. Sin If-Match, 428 Precondition Required:
modificar "a ciegas" no se permite."""

from django.utils.http import parse_etags, quote_etag
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException

CABECERA_IF_MATCH = OpenApiParameter(
    "If-Match",
    str,
    OpenApiParameter.HEADER,
    required=True,
    description="La ETag de la versión que se ha leído (la del GET). Si ya no es la actual, 412.",
)


class FaltaIfMatch(APIException):
    status_code = 428
    default_code = "falta_if_match"
    default_detail = _("Para modificarlo, envía If-Match con la ETag de la versión que has leído.")


class VersionCambiada(APIException):
    status_code = 412
    default_code = "version_cambiada"
    default_detail = _("Otra persona lo ha modificado mientras lo editabas. Vuelve a cargarlo.")


def etag_de(version: int) -> str:
    return quote_etag(str(version))  # 7 → "7" (con comillas: así es una ETag)


def version_esperada(request) -> int | None:
    """La versión que el cliente dice estar modificando. None con If-Match: * ("la que haya")."""
    cabecera = request.headers.get("If-Match")
    if not cabecera:
        raise FaltaIfMatch()
    etiquetas = parse_etags(cabecera)
    if etiquetas == ["*"]:
        return None
    # If-Match compara en modo fuerte (RFC 9110): una ETag débil (W/"7") o ajena nunca coincide
    unica = etiquetas[0] if len(etiquetas) == 1 else ""
    if not (unica.startswith('"') and unica.strip('"').isdecimal()):
        raise VersionCambiada()
    return int(unica.strip('"'))
```

- **`parse_etags`** de Django entiende la cabecera como manda el RFC (listas, comillas, `W/`).
- **`If-Match` compara en modo fuerte**: una ETag débil (`W/"4"`) nunca coincide. Por eso nuestra ETag es fuerte (sin `W/`): el detalle es idéntico byte a byte para la misma versión.
- **`If-Match: *`** es "la que haya": el cliente dice explícitamente que no le importa pisar. Para un script de mantenimiento, no para un formulario.

En el *ViewSet*, `update` (PUT) y `partial_update` (PATCH, que llama a `update`):

```python
# catalogo/api/views.py, en LibroViewSet
    @idempotente  # módulo 39 (el docstring es la descripción en OpenAPI)
    def create(self, request, *args, **kwargs):
        """Con Idempotency-Key, repetir el alta no crea otro libro: devuelve el de la primera vez."""
        return super().create(request, *args, **kwargs)

    # módulo 39: PUT y PATCH (partial_update llama a update); con la ETag nueva, el cliente puede
    # seguir editando sin volver a leer
    def update(self, request, *args, **kwargs):
        """Exige If-Match con la ETag leída: si el libro ha cambiado desde entonces, 412. La
        respuesta trae la ETag nueva."""
        respuesta = super().update(request, *args, **kwargs)
        respuesta["ETag"] = etag_de(self.version_guardada)
        return respuesta

    def perform_update(self, serializer):
        esperada = version_esperada(self.request)  # sin If-Match, 428
        with transaction.atomic():
            # Comparar y guardar sin que otro se cuele entre medias. El bloqueo dura lo que esta
            # escritura, no lo que el usuario tarda en editar: por eso es bloqueo OPTIMISTA
            libros = Libro.objects.select_for_update().values_list("version", flat=True)
            if esperada is not None and libros.get(pk=serializer.instance.pk) != esperada:
                raise VersionCambiada()
            self.version_guardada = serializer.save().version
```

La comparación y el guardado van **en la misma transacción, con el libro bloqueado** (`select_for_update`). Sin el bloqueo, dos `PATCH` con `If-Match: "4"` a la vez podrían comprobar los dos que es la 4 antes de que ninguno guarde (la *race condition* del módulo 09). El bloqueo dura lo que tarda **esa escritura**, milisegundos; la parte larga (de `GET` a `PATCH`, lo que tarda el usuario en editar) va sin bloquear nada. Por eso sigue siendo bloqueo optimista.

El 412 y el 428 son `APIException` propias, como las del §12: el *exception handler* las convierte al formato único con su `default_code` como `type` (la línea que se añadió en el §12).

En el *ViewSet*, el *schema* de las dos ediciones lleva la *header* nueva:

```python
# catalogo/api/views.py
EDITAR = extend_schema(
    parameters=[CABECERA_IF_MATCH],
    responses={200: LibroSerializer, 412: ProblemaSerializer, 428: ProblemaSerializer},
)


@extend_schema_view(
    create=extend_schema(parameters=[CABECERA_IDEMPOTENCIA]),
    update=EDITAR,
    partial_update=EDITAR,
)
class LibroViewSet(viewsets.ModelViewSet):
    ...
```

Y para que el navegador deje pasar las cabeceras nuevas desde otro origen:

```python
# config/settings/base.py
from corsheaders.defaults import default_headers

# Cabeceras que Angular puede leer (por defecto el navegador oculta casi todas) — módulos 36, 38 y 39
CORS_EXPOSE_HEADERS = [
    "Content-Disposition",
    "ETag",
    "Idempotent-Replayed",
    "RateLimit",  # módulo 36: Angular puede avisar antes del 429
    "RateLimit-Policy",
    "Retry-After",
    "X-Request-ID",
]
# Las que manda Angular además de las de serie: sin ellas, el preflight la corta
CORS_ALLOW_HEADERS = [*default_headers, "idempotency-key", "if-match", "x-request-id", "x-timezone"]
```

```python
# catalogo/tests/test_escrituras_seguras.py (sigue)
def detalle(libro):
    return f"{LIBROS}{libro.pk}/"


def test_modificar_sin_if_match_es_428():
    libro = LibroFactory()
    r = personal().patch(detalle(libro), {"titulo": "Otro"})
    assert (r.status_code, r.json()["type"]) == (428, "falta_if_match")


def test_dos_ediciones_desde_la_misma_version_la_segunda_es_412():
    libro, ana, luis = LibroFactory(titulo="Dune"), personal(), personal()
    etag = ana.get(detalle(libro))["ETag"]
    assert luis.get(detalle(libro))["ETag"] == etag  # los dos leen la versión 1
    assert (
        ana.patch(detalle(libro), {"titulo": "Dune (Ana)"}, headers={"If-Match": etag}).status_code
        == 200
    )
    r = luis.patch(detalle(libro), {"titulo": "Dune (Luis)"}, headers={"If-Match": etag})
    assert (r.status_code, r.json()["type"]) == (412, "version_cambiada")
    libro.refresh_from_db()
    assert libro.titulo == "Dune (Ana)"  # el cambio de Ana no se ha pisado


@pytest.mark.parametrize(
    "if_match, esperado", [('W/"1"', 412), ('"otro"', 412), ('"1", "2"', 412), ("*", 200)]
)
def test_if_match_compara_en_modo_fuerte(if_match, esperado):
    libro = LibroFactory()
    Libro.objects.filter(pk=libro.pk).update(version=1)
    assert (
        personal()
        .patch(detalle(libro), {"titulo": "Otro"}, headers={"If-Match": if_match})
        .status_code
        == esperado
    )


def test_un_prestamo_no_cambia_la_version():
    """Un préstamo no es una edición del libro: si subiera la versión, el bibliotecario que lo
    edita recibiría un 412 sin que nadie hubiera tocado lo que edita."""
    ejemplar = EjemplarFactory()
    antes = Libro.objects.get(pk=ejemplar.libro_id).version
    Ejemplar.objects.filter(pk=ejemplar.pk).update(estado=Ejemplar.Estado.PRESTADO)
    ejemplar.estado = Ejemplar.Estado.DISPONIBLE
    ejemplar.save()
    assert Libro.objects.get(pk=ejemplar.libro_id).version == antes
```

Los demás tests que modifican un libro mandan la versión que leen (`If-Match` con la ETag del `GET`); la matriz de *permissions*, que prueba quién puede y no qué versión, usa `If-Match: *`.

> 💡 **¿ETag o un campo `version` en el JSON?** Las dos funcionan. Con un campo, el cliente lo devuelve en el cuerpo del `PATCH` y el servidor responde 409. Con ETag e `If-Match` se usa lo que HTTP ya define: los mismos 304 de §4, códigos que cualquier cliente entiende (412/428) y nada que añadir al *serializer*. Las APIs de Azure, Google Cloud o GitHub usan ETag; muchas internas, el campo. Lo importante es la comparación **atómica** al guardar.

En Angular (módulo 53), el formulario guarda la ETag del libro que cargó, la manda en `If-Match` y, ante un 412, avisa y ofrece cargar la versión actual.

---

## ❌ Errores típicos

- Optimizar sin medir.
- El mismo `QuerySet` pesado para `list` y `retrieve`.
- `only()` sin test de *queries* (N+1 por *fields* diferidos).
- `cache_page` en *endpoints* por usuario.
- Tests que solo prueban el caso feliz con un superusuario.
- Tests de API que comprueban el JSON completo carácter a carácter (frágiles): comprueba lo importante.
- No probar que un usuario no ve datos de otro.
- Reintentar un `POST` (en el cliente o en un *interceptor*) sin `Idempotency-Key`: el reintento crea otro.
- Comprobar `If-Match` y guardar en dos pasos sin bloquear la fila: dos ediciones a la vez pasan las dos la comprobación.
- Una ETag que no cambia con todo lo que pinta el detalle (`actualizado` no ve los M2M): 304 con datos viejos y ediciones que no detectan el conflicto.

---

## 🏋️ Ejercicio

1. Con silk, encuentra el *endpoint* más lento de tu API de biblioteca y redúcelo a un número de *queries* constante.
2. Ajusta `get_queryset()` por *action* en libros y préstamos, con `only()` en los listados.
3. Cachea la lista de géneros con `cache_page` + `vary_on_headers("Accept-Language")`, y las estadísticas con *low-level cache* invalidada por *signals*.
4. Añade ETag a `GET /libros/{id}/` y compruébalo con `curl -H 'If-None-Match: …'`.
5. Escribe la matriz de *permissions* completa de préstamos y los tests de *queries* constantes de todos los listados.
6. Añade el test del *schema* OpenAPI sin *warnings*.

<details>
<summary>Solución</summary>

Las medidas son con los datos del `seed` del módulo 38: 25.000 libros, 50.047 ejemplares y 50.000 préstamos.

**1. El *endpoint* más lento.** En silk (`/silk/requests/`, ordenado por tiempo), todos los listados tenían ya un número **constante** de *queries* (4-5: el trabajo de los módulos 09, 33 y 34). El más lento era `GET /api/v1/libros/`, con unos 90 ms, y casi todo en dos *queries*:

```text
/api/v1/libros/   90.5 ms   consultas: usuario 0 | COUNT 33 | libros 71 | autores 1 | géneros 1  (ms)
```

Con 50.000 ejemplares se nota cómo calcula PostgreSQL la anotación: el `Count(..., filter=..., distinct=True)` del módulo 33 hace un `JOIN` con todos los ejemplares y un `GROUP BY` de **todos** los libros antes de ordenar y quedarse con 20; y el `COUNT` de la *pagination* arrastra el mismo `JOIN`. Con un catálogo pequeño las dos formas son igual de rápidas; a esta escala, la medida decide. Con una ***correlated subquery*** (subconsulta correlacionada), PostgreSQL ordena, corta (`LIMIT 20`) y solo entonces cuenta los ejemplares de esos 20:

```python
# catalogo/models.py, en LibroQuerySet
    def con_disponibles(self):
        """ejemplares_disponibles en la misma consulta (para LibroListaSerializer, módulo 33).

        Subconsulta correlacionada (módulo 39): PostgreSQL ordena y corta (LIMIT 20) antes de
        calcularla, y el COUNT de la paginación no la arrastra.
        """
        disponibles = (
            Ejemplar.objects.filter(libro=OuterRef("pk"), estado="disponible")
            .order_by()
            .values("libro")
            .annotate(n=Count("pk"))
            .values("n")
        )
        return self.annotate(ejemplares_disponibles=Coalesce(Subquery(disponibles), 0))
```

Más dos *indexes* (`makemigrations catalogo --name indices_listado`): uno para el orden por defecto del listado y otro para la *subquery*.

```python
# Libro.Meta.indexes
            models.Index(fields=["titulo", "id"], name="libro_titulo_id"),
# Ejemplar.Meta
        indexes = [models.Index(fields=["libro", "estado"], name="ejemplar_libro_estado")]
```

```text
                                        antes      subconsulta   + índices
/api/v1/libros/                         90.5 ms    23.0 ms       13.3 ms   (COUNT 33→2 ms, libros 71→1 ms)
/api/v1/libros/?page=500                114.5 ms   55.7 ms       33.2 ms   (el OFFSET sigue costando)
/api/v1/libros/?ordering=-ejemplares…   85.6 ms    68.5 ms       67.3 ms   (ordenar por la subconsulta obliga a calcularla para todos)
```

El último caso no mejora y no puede mejorar así: para ordenar por disponibles hay que calcularlo para los 25.000. Si fuera un orden habitual, la solución sería guardar el número en una columna (*denormalization*) y mantenerla con *signals* o en los *services*.

**2. *QuerySets* por *action* con `only()`:**

```python
# catalogo/api/views.py, LibroViewSet
    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            # módulo 39: solo las columnas que pinta LibroListaSerializer (ni sinopsis, ni el vector
            # de búsqueda, ni los metadatos JSON) y la anotación solo donde se usa
            return qs.only("id", "titulo", "isbn", "publicado").con_disponibles()
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return LibroListaSerializer
        if self.action == "portada":
            return PortadaSerializer
        return LibroSerializer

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

    @method_decorator(condition(etag_func=etag_libro))
    def retrieve(self, request, *args, **kwargs):
        """Módulo 39: ETag. Si el cliente ya tiene esta versión, 304 sin serializar nada."""
        return super().retrieve(request, *args, **kwargs)
```

```python
# prestamos/api/views.py, PrestamoViewSet
    def get_queryset(self):
        qs = prestamos_visibles(self.request.user).select_related("ejemplar__libro", "multa")
        if self.action in ("list", "vencidos"):
            # módulo 39: solo lo que pinta PrestamoSerializer. Con select_related hay que incluir
            # también las FK que se recorren (ejemplar, ejemplar__libro, multa)
            qs = qs.only(
                "id", "estado", "fecha_inicio", "fecha_limite", "socio_id",
                "ejemplar__codigo", "ejemplar__libro__titulo", "ejemplar__libro__isbn",
                "multa__importe_base",
            )  # fmt: skip
        return qs  # sin order_by: lo pone PaginacionCursorPrestamos
```

Con `select_related` + `only()`, Django exige incluir los *fields* de las relaciones que recorre (`ejemplar__codigo`…). Si falta alguno, no da error: hace una *query* **por fila**. El test `test_only_no_provoca_cargas_perezosas` fija el número de *queries* para detectarlo.

**3. *Cache*.** Géneros con `cache_page` (iguales para todos; varían por idioma):

```python
class GeneroViewSet(viewsets.ModelViewSet):
    """Permisos de modelo de Django: se gestionan desde el admin asignando grupos (módulo 36)."""

    permission_classes = [DjangoModelPermissions]
    queryset = Genero.objects.select_related("padre").order_by("nombre")
    serializer_class = GeneroSerializer
    pagination_class = None  # lista corta y acotada

    # Módulo 39: igual para todos los usuarios y casi nunca cambia. Varía por idioma (módulo 28)
    @method_decorator(cache_page(60 * 15))
    @method_decorator(vary_on_headers("Accept-Language"))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)
```

Las estadísticas, con *low-level cache* y la versión del catálogo:

```python
def estadisticas_cacheadas() -> dict:
    """Módulo 39: caché de bajo nivel con la versión del catálogo (módulo 23). Cualquier cambio en
    libros, autores, autorías o ejemplares sube la versión y la clave antigua deja de usarse."""
    clave = f"catalogo:v{obtener_version('catalogo')}:estadisticas"
    return cache.get_or_set(clave, _estadisticas, timeout=60 * 60)


@extend_schema(responses=EstadisticasSerializer)
@api_view(["GET"])
@permission_classes([AllowAny])  # pública: lo declara explícitamente
def estadisticas_catalogo(request, version):
    return Response(estadisticas_cacheadas())
```

Para que la versión suba también cuando cambia un ejemplar, el receptor del módulo 23 escucha además a `Ejemplar`:

```python
# catalogo/signals.py
@receiver([post_save, post_delete], sender=Libro, dispatch_uid="libro_invalida_catalogo")
@receiver([post_save, post_delete], sender=Autor, dispatch_uid="autor_invalida_catalogo")
@receiver(m2m_changed, sender=Libro.autores.through, dispatch_uid="autoria_invalida_catalogo")
@receiver([post_save, post_delete], sender=Ejemplar, dispatch_uid="ejemplar_invalida_catalogo")
def invalidar_catalogo(sender, **kwargs): ...
```

> ⚠️ Por eso `devolver()` marca el ejemplar como disponible con `ejemplar.save(update_fields=["estado"])` y no con `Ejemplar.objects.filter(...).update(...)`: `update()` **no** emite `post_save`, y las estadísticas no se enterarían. Es la trampa de `update()` y las *signals* (módulos 15 y 23).

**4. ETag** en el detalle de libros, con la versión del libro: el campo `version`, `Libro.save()` y las *signals* que la suben, y `etag_libro` en `retrieve`, como en §4. Para comprobarlo:

```bash
curl -s -D - -o /dev/null -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/libros/9771/ | grep -i etag
# ETag: "3"                (la versión de ese libro: 1 al crearlo, +1 con cada cambio)
curl -s -o /dev/null -w "%{http_code} (%{size_download} bytes)\n" -H "Authorization: Bearer $TOKEN" \
     -H 'If-None-Match: "3"' localhost:8000/api/v1/libros/9771/
# 304 (0 bytes)          sin la cabecera: 200, con el libro entero
```

Y en `base.py`, para que Angular pueda leer esos *headers* (con los de la Parte C):

```python
CORS_EXPOSE_HEADERS = [
    "Content-Disposition",
    "ETag",
    "Idempotent-Replayed",
    "RateLimit",  # módulo 36: Angular puede avisar antes del 429
    "RateLimit-Policy",
    "Retry-After",
    "X-Request-ID",
]
```

**5 y 6. Tests.** El del esquema ya lo tienes del módulo 38 (`test_esquema_sin_avisos`). La matriz completa de préstamos y las *queries* constantes de todos los listados:

```python
"""Ejercicio del módulo 39: consultas constantes, caché, ETag y matriz completa de préstamos."""

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from catalogo.tests.factories import AutorFactory, EjemplarFactory, LibroFactory
from prestamos.models import Prestamo
from prestamos.services import devolver
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


def cliente(usuario=None):
    api = APIClient()
    if usuario:
        api.force_authenticate(usuario)
    return api


def consultas(api, url) -> int:
    with CaptureQueriesContext(connection) as capturadas:
        r = api.get(url)
    assert r.status_code == 200, r.content
    return len(capturadas)


# ── 5. Consultas constantes en TODOS los listados (3 filas frente a 30) ──
def crear_libros(n):
    for _ in range(n):
        EjemplarFactory(libro=LibroFactory(autores=[AutorFactory()]))


def crear_prestamos(n, socio):
    PrestamoFactory.create_batch(n, socio=socio, vencido=True)


@pytest.mark.parametrize(
    ("url", "crear"),
    [
        ("/api/v1/libros/", lambda n, socio: crear_libros(n)),
        ("/api/v1/autores/", lambda n, socio: AutorFactory.create_batch(n)),
        ("/api/v1/prestamos/", crear_prestamos),
        ("/api/v1/prestamos/vencidos/", crear_prestamos),
    ],
)
def test_listados_con_consultas_constantes(url, crear, bibliotecario):
    api = cliente(bibliotecario)
    crear(3, bibliotecario)
    pocas = consultas(api, url)
    crear(27, bibliotecario)
    assert consultas(api, url) == pocas  # 🔑 no crece con las filas


def test_only_no_provoca_cargas_perezosas(bibliotecario, django_assert_num_queries):
    """Con only() en el listado, acceder a un campo diferido sería una consulta por fila."""
    crear_prestamos(10, bibliotecario)
    with django_assert_num_queries(1):  # is_staff: ni siquiera consulta grupos. Solo la página
        cliente(bibliotecario).get("/api/v1/prestamos/")


# ── 3. Caché ──
def test_generos_cacheados_por_idioma(socio):
    api = cliente(socio)
    assert consultas(api, "/api/v1/generos/") == 1
    assert consultas(api, "/api/v1/generos/") == 0  # de la caché: ni la consulta
    r = api.get("/api/v1/generos/", headers={"accept-language": "en"})
    assert "Accept-Language" in r["Vary"]  # cada idioma, su copia


def test_estadisticas_cacheadas_e_invalidadas(django_capture_on_commit_callbacks):
    api = cliente()
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = PrestamoFactory()  # su ejemplar, prestado
        EjemplarFactory()  # otro libro, disponible
    assert api.get("/api/v1/estadisticas/").json() == {"libros": 2, "con_ejemplares_disponibles": 1}
    assert (
        consultas(api, "/api/v1/estadisticas/") <= 1
    )  # versión del catálogo; el cálculo, cacheado

    with django_capture_on_commit_callbacks(execute=True):
        devolver(prestamo)  # el ejemplar vuelve a estar disponible → post_save → nueva versión
    assert api.get("/api/v1/estadisticas/").json()["con_ejemplares_disponibles"] == 2


# ── 4. ETag ──
def test_etag_304(socio, django_capture_on_commit_callbacks):
    libro = LibroFactory()
    api = cliente(socio)
    r = api.get(f"/api/v1/libros/{libro.pk}/")
    etag = r["ETag"]
    r = api.get(f"/api/v1/libros/{libro.pk}/", headers={"if-none-match": etag})
    assert r.status_code == 304 and not r.content

    for cabecera in (f'"otro", {etag}', f"W/{etag}", "*"):  # lista, ETag débil y comodín
        r = api.get(f"/api/v1/libros/{libro.pk}/", headers={"if-none-match": cabecera})
        assert r.status_code == 304, cabecera

    with django_capture_on_commit_callbacks(execute=True):
        libro.autores.add(AutorFactory())  # no cambia 'actualizado', pero sí la versión
    r = api.get(f"/api/v1/libros/{libro.pk}/", headers={"if-none-match": etag})
    assert r.status_code == 200 and r["ETag"] != etag
    assert api.get("/api/v1/libros/999999/").status_code == 404  # sin ETag, el 404 de siempre


# ── 5. Matriz completa de préstamos ──
ROLES = ["anonimo", "socio", "otro_socio", "bibliotecario"]
#           ver  listar devolver renovar exportar vencidos  crear  put  delete
MATRIZ = {
    "anonimo": (401, 401, 401, 401, 401, 401, 401, 401, 401),
    "socio": (200, 200, 200, 200, 200, 403, 201, 405, 405),
    "otro_socio": (404, 200, 404, 404, 200, 403, 201, 405, 405),
    "bibliotecario": (200, 200, 200, 200, 200, 200, 201, 405, 405),
}


@pytest.mark.parametrize("rol", ROLES)
@pytest.mark.parametrize("accion", ["devolver", "renovar"])
def test_matriz_prestamos(rol, accion):
    prestamo = PrestamoFactory()
    usuario = {"socio": prestamo.socio, "anonimo": None}.get(rol, UsuarioFactory())
    if rol == "bibliotecario":
        usuario.groups.add(Group.objects.get(name="bibliotecarios"))
    api = cliente(usuario)
    base = f"/api/v1/prestamos/{prestamo.pk}/"
    obtenidos = (
        api.get(base).status_code,
        api.get("/api/v1/prestamos/").status_code,
        api.post(base + f"{accion}/").status_code if accion == "devolver" else None,
        api.post(base + f"{accion}/").status_code if accion == "renovar" else None,
        api.get("/api/v1/prestamos/exportar/").status_code,
        api.get("/api/v1/prestamos/vencidos/").status_code,
        api.post("/api/v1/prestamos/", {"ejemplar_id": EjemplarFactory().pk}).status_code,
        api.put(base, {}).status_code,
        api.delete(base).status_code,
    )
    esperado = list(MATRIZ[rol])
    esperado[2 if accion == "renovar" else 3] = None  # cada caso prueba una de las dos acciones
    assert obtenidos == tuple(esperado)
    if rol in ("socio", "bibliotecario"):
        prestamo.refresh_from_db()
        assert prestamo.estado == ("devuelto" if accion == "devolver" else "activo")
    else:
        assert Prestamo.objects.get(pk=prestamo.pk).estado == "activo"  # nadie más lo toca
```

```bash
uv run pytest -n 4
# 329 passed, 5 warnings in 55.83s   (los avisos son de WeasyPrint en esta máquina)
```

Con esto la API de la biblioteca está terminada y cubierta: lo siguiente es Angular.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo detectas y corriges un N+1 provocado por un *serializer*?
2. ¿Por qué tener un `QuerySet` distinto para `list` y `retrieve`?
3. ¿Cuándo usarías `cache_page` y cuándo *low-level cache* en una API?
4. ¿Qué es un ETag y qué ahorra?
5. ¿Cómo testearías que un *endpoint* no tiene N+1 de forma robusta?
6. ¿Qué incluirías en la matriz de *permissions* de un *resource*?
7. Un cliente reintenta un `POST` tras un *timeout*. ¿Cómo evitas que cree el recurso dos veces?
8. Bloqueo optimista o pesimista en una API: ¿cuál y por qué? ¿Cómo lo harías con ETag?
