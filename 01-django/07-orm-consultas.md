# 07 · Queries con el ORM

> **Objetivo:** dominar el `QuerySet`: *lazy evaluation*, *lookups*, recorrer relaciones, `F`, `Q`, `annotate`, `aggregate`, `Subquery`, `OuterRef`, `Exists`, *database functions*, *window functions*, `values`, *pagination* y cómo ver el SQL que genera Django.
>
> **Documentación oficial:** [Making queries](https://docs.djangoproject.com/en/6.1/topics/db/queries/) · [API de QuerySet](https://docs.djangoproject.com/en/6.1/ref/models/querysets/) · [Aggregation](https://docs.djangoproject.com/en/6.1/topics/db/aggregation/) · [Query expressions](https://docs.djangoproject.com/en/6.1/ref/models/expressions/) · [Database functions](https://docs.djangoproject.com/en/6.1/ref/models/database-functions/) · [Pagination](https://docs.djangoproject.com/en/6.1/topics/pagination/)
>
> Practica todo en `uv run python manage.py shell`. Desde Django 5.2 importa tus *models* automáticamente.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta recordar nada del ORM: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla del catálogo de la biblioteca: una lista de libros, cada uno con **cuántas veces se ha prestado**, un buscador "título o autor", y arriba el **total de días prestados**. La forma ingenua es traerse los datos a Python y calcular allí:

```python
libros = list(Libro.objects.all())                        # todos los libros a memoria
for libro in libros:
    libro.n = len(libro.prestamos.all())                  # una query por libro… y todas sus filas
total = sum(p.dias for p in Prestamo.objects.all())       # todas las filas para sacar UN número
```

Funciona con tres libros. Con 50.000 falla por tres sitios:

1. **Demasiadas *queries*.** Una por libro, más la del listado. La base de datos sabe contar; Python tiene que pedirle las filas una a una.
2. **Demasiados datos.** Para un número (el total) viajan miles de filas por la red y se convierten en miles de objetos.
3. **Resultados incorrectos con concurrencia.** El contador `veces_prestado` se incrementa en Python (`libro.veces += 1; libro.save()`). Dos préstamos a la vez y uno se pierde: una *race condition*.

**La regla del módulo: que la base de datos haga el trabajo y a Python llegue solo el resultado.** El ORM te deja escribir ese SQL en Python: el `QuerySet` *lazy* para montar la *query* por partes, los *lookups* (`titulo__icontains`) y `Q` para los filtros, `annotate()`/`aggregate()` para contar y sumar, `F()` para que la suma la haga el `UPDATE`, y `Subquery`/`Exists`/`Window` para lo que no cabe en un `GROUP BY`.

### La idea en una imagen: el `QuerySet` es una *query* preparada

![Un QuerySet se construye por partes y solo consulta al evaluarse](img/07-queryset-lazy.svg)

- Cada `filter()`, `exclude()`, `order_by()`… **devuelve un `QuerySet` nuevo** con un trozo más de SQL. No toca la base de datos: es ***lazy***.
- La *query* sale **una sola vez**, cuando **evalúas** el `QuerySet`: lo recorres con `for`, haces `list()`, `len()` o `if qs:`.
- Los resultados se quedan en la ***result cache*** de ese `QuerySet`: recorrerlo otra vez no consulta. Un `QuerySet` nuevo (`Libro.objects.all()` otra vez), sí.
- `qs[0]` e imprimirlo también consultan, pero **sin** llenar la caché: cada vez es una *query* nueva, con `LIMIT` (§1).
- `get()`, `count()`, `exists()`, `aggregate()`, `update()`… no devuelven un `QuerySet`: **consultan en el acto**.

Piénsalo como una **comanda** en un restaurante: el camarero apunta (`filter`, `order_by`), tacha, añade… y la cocina no enciende el fuego hasta que la entrega (evaluar). Por eso puedes montar un filtro en varias líneas según lo que venga en la *request* sin pagar nada.

La segunda idea: **contar y sumar es cosa de la base de datos**. Las tres formas de pedirlo se confunden a menudo:

![aggregate, annotate y values().annotate() sobre los mismos datos](img/07-aggregate-annotate.svg)

| Quieres… | Usa | Devuelve | En SQL |
|---|---|---|---|
| Un número para todo el conjunto ("total de días prestados") | `aggregate()` | Un `dict`. **Se acabó el `QuerySet`** | `SELECT SUM(…)` |
| Un dato extra en **cada** objeto ("préstamos de cada libro") | `annotate()` | Un `QuerySet` de objetos con un atributo más | `GROUP BY libro.id` |
| Una fila **por grupo** ("días por libro", "gasto por mes") | `values()` + `annotate()` | Un `QuerySet` de `dict` | `GROUP BY` las columnas de `values()` |
| Un cálculo sobre un grupo **sin perder las filas** ("ranking", "acumulado del mes") | `Window()` | Cada fila, con su cálculo | `OVER (PARTITION BY … ORDER BY …)` |

Y la tercera: **`F("campo")` es la columna en la base de datos, no el valor que tienes en Python**. Con ella el incremento ocurre dentro del `UPDATE`, y la *race condition* del contador desaparece:

![F() evita el lost update de dos requests concurrentes](img/07-f-race-condition.svg)

### Pruébalo: contar en Python frente a contar en SQL

Django en un solo archivo, con SQLite en memoria.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/07-orm/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `consultas.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/07-orm && cd ~/cursos/labs/07-orm
# crea consultas.py con el código de abajo
uv run --with "django==6.1.*" python consultas.py
```

```python
# consultas.py — Django en un solo archivo, SQLite en memoria
import django
from django.apps import AppConfig
from django.conf import settings


class Biblio(AppConfig):  # una "app" dentro de este mismo archivo: tablas biblio_libro, biblio_prestamo
    name, label = "__main__", "biblio"


settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["__main__.Biblio"])
django.setup()

from django.db import connection, models
from django.db.models import Count, Sum
from django.test.utils import CaptureQueriesContext


class Libro(models.Model):
    titulo = models.CharField(max_length=100)


class Prestamo(models.Model):
    libro = models.ForeignKey(Libro, on_delete=models.CASCADE, related_name="prestamos")
    dias = models.IntegerField()


with connection.schema_editor() as editor:
    editor.create_model(Libro)
    editor.create_model(Prestamo)
for titulo, dias in [("Dune", [7, 14, 21]), ("Terramar", [10]), ("El hobbit", [])]:
    libro = Libro.objects.create(titulo=titulo)
    for d in dias:
        Prestamo.objects.create(libro=libro, dias=d)

with CaptureQueriesContext(connection) as sql:
    qs = Libro.objects.filter(titulo__icontains="e").order_by("titulo")  # lazy: aún no consulta
    print("1) tras construir el QuerySet:", len(sql), "queries")
    contados = {libro.titulo: libro.prestamos.count() for libro in qs}    # ❌ en Python
    print("2) contar en Python:", contados, "→", len(sql), "queries")

with CaptureQueriesContext(connection) as sql:
    contados = dict(qs.annotate(n=Count("prestamos")).values_list("titulo", "n"))  # ✅ en SQL
    print("3) annotate(Count):", contados, "→", len(sql), "query")
    print("4) aggregate(Sum):", Prestamo.objects.aggregate(total=Sum("dias")))
print(sql[0]["sql"])
```

```text
1) tras construir el QuerySet: 0 queries
2) contar en Python: {'Dune': 3, 'El hobbit': 0, 'Terramar': 1} → 4 queries
3) annotate(Count): {'Dune': 3, 'El hobbit': 0, 'Terramar': 1} → 1 query
4) aggregate(Sum): {'total': 52}
SELECT "biblio_libro"."titulo" AS "titulo", COUNT("biblio_prestamo"."id") AS "n" FROM "biblio_libro" LEFT OUTER JOIN "biblio_prestamo" ON ("biblio_libro"."id" = "biblio_prestamo"."libro_id") WHERE "biblio_libro"."titulo" LIKE '%e%' ESCAPE '\' GROUP BY "biblio_libro"."id", 1 ORDER BY 1 ASC
```

Lo que tienes que ver:

- **Construir el `QuerySet` cuesta 0 *queries*.** La primera sale en el `for`. Las otras tres son los `count()` de cada libro: con 50.000 libros serían 50.001.
- **Mismo resultado, una sola *query*:** `annotate(Count(...))` se convierte en `LEFT OUTER JOIN` + `GROUP BY`. El `LEFT` es el que hace que "El hobbit" salga con 0 en vez de desaparecer.
- Juega con ello: añade `print(qs)` justo después de construirlo. El paso 1 pasa a **1 query** (imprimir evalúa) y el 2 a **5**: `print()` no rellena la *result cache*, así que el `for` vuelve a consultar.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `QuerySet` *lazy* | Montar la *query* en varios pasos (filtros opcionales de la *request*) sin coste | Nada que olvidar, pero si no lo entiendes, evalúas sin querer (`len(qs)`, `if qs:`) y traes todas las filas |
| *Lookups* (`__icontains`, `__gte`, `autor__nombre`) | Filtrar y recorrer relaciones con `JOIN` desde Python | Filtras en Python con un `if`, después de traerte toda la tabla |
| `Q` | `OR`, `NOT` y filtros que se construyen según los parámetros | Varias *queries* y unir resultados a mano |
| `F()` | Comparar columnas entre sí y hacer `UPDATE` atómicos (`F("n") + 1`) | *Lost update*: dos *requests* leen 5 y las dos guardan 6 |
| `aggregate()` / `annotate()` | Contar y sumar en la base de datos | Una *query* por objeto y miles de filas para un número |
| `Count(..., distinct=True)` | Dos *aggregates* sobre relaciones distintas sin multiplicar filas | Números inflados: el `JOIN` multiplica libros × géneros (§7) |
| `Subquery` / `OuterRef` / `Exists` | "El último préstamo de cada libro", "¿tiene algún ejemplar libre?" | `JOIN` + `distinct()` lentos, o un bucle con una *query* por fila |
| `Window()` | *Rankings* y acumulados sin perder las filas | Calcularlo en Python o con SQL a mano |

### Dónde lo verás en Gastos

- **`finanzas/querysets.py`** (módulo 72): `MovimientoQuerySet.buscar()` es un `Q(...) | Q(...)`; `total()` es un `aggregate(Sum)` con `Coalesce` (0 en vez de `None` si no hay movimientos); `PresupuestoQuerySet.con_gastado()`, una `Subquery` con `OuterRef` que calcula lo gastado de **todos** los presupuestos en una sola *query*.
- **`finanzas/dashboard.py`** (módulo 77): `_totales()` saca los gastos e ingresos de este mes y del anterior en **una** *query* con *aggregates* condicionales (`Sum("importe", filter=Q(...))`); `por_categoria()` es un `values().annotate()`; `acumulado_diario()` usa `Window(Sum(...))`.
- **`importaciones/services.py`** (módulo 75) y **`tickets/services.py`** (módulo 74): los contadores (`procesadas=F("procesadas") + len(ids)`, `intentos=F("intentos") + 1`) se incrementan con `F()` dentro de un `update()`, porque varios *workers* de Celery trabajan a la vez.
- En la biblioteca de prácticas, el ejercicio de este módulo vive en `catalogo/tests/test_consultas.py`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. <code>qs = Libro.objects.filter(paginas__gt=300)</code> y luego <code>if qs:</code> y <code>for l in qs:</code>. ¿Cuántas <i>queries</i>? ¿Y si cambias <code>if qs:</code> por <code>if qs.exists():</code>?</summary>

Con `if qs:` sale **una**: `bool()` evalúa el `QuerySet`, trae todas las filas y las guarda en su *result cache*; el `for` las reutiliza. Con `exists()` salen **dos** (un `SELECT 1 … LIMIT 1` y luego el `for`). `exists()` gana cuando **solo** quieres saber si hay algo y no vas a recorrerlo.
</details>

<details>
<summary>2. Quieres "número de préstamos de cada socio" y "total de préstamos de la biblioteca". ¿<code>annotate</code> o <code>aggregate</code> para cada uno?</summary>

Por socio, `annotate(n=Count("prestamos"))`: un dato **en cada objeto**. El total, `aggregate(total=Count("id"))` sobre `Prestamo`: **un número** (un `dict`) para todo el conjunto.
</details>

<details>
<summary>3. ¿Por qué <code>update(veces=F("veces") + 1)</code> es seguro con dos <i>requests</i> a la vez y <code>libro.veces += 1; libro.save()</code> no?</summary>

Con `save()`, Python **lee** el valor, lo suma y **escribe** el resultado: entre leer y escribir, otra *request* puede leer el mismo valor viejo (*lost update*). Con `F()`, el SQL es `UPDATE … SET veces = veces + 1`: la base de datos lee y escribe en la misma operación atómica.
</details>

<details>
<summary>4. Entrevista: "¿En qué se diferencia una <i>window function</i> de un <code>GROUP BY</code>?"</summary>

`GROUP BY` **colapsa** las filas: una por grupo. Una *window function* **conserva todas las filas** y añade a cada una un cálculo sobre su grupo (su *partition*): el puesto en un *ranking*, el acumulado hasta esa fecha, el valor de la fila anterior (`Lag`).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: la evaluación *lazy* y la *result cache* (§1), ver el SQL (§2), los *lookups* (§3), `Q` (§4), `F` (§5), `aggregate`/`annotate` y sus trampas (§7), `Subquery`/`Exists` (§8), *database functions* (§9), *window functions* (§10) y *pagination* (§12). Si te pierdes, vuelve a las tres imágenes de arriba.

---

## 1. El `QuerySet` es *lazy*

```python
qs = Libro.objects.filter(publicado__year__gte=2000)   # no consulta nada
qs = qs.exclude(paginas__isnull=True)                   # sigue sin consultar
qs = qs.order_by("-publicado")                          # tampoco

for libro in qs:        # ← AQUÍ se ejecuta la consulta (una sola)
    ...
```

Hay dos maneras de que un `QuerySet` lance su *query*, y solo una deja los resultados guardados:

- **Evalúan y llenan la *result cache***: iterarlo, `list()`, `len()`, `bool()` (`if qs:`). Desde ese momento, el mismo `QuerySet` ya no vuelve a consultar.
- **Consultan sin llenarla** (cada vez una *query* nueva, con `LIMIT`): el índice (`qs[0]`), un *slice* con paso (`qs[::2]`) y `repr()`/`print()` (el `shell` lo hace al mostrarlo; trae 21 filas). Un *slice* sin paso (`qs[5:10]`) no consulta: devuelve otro `QuerySet` *lazy* con `LIMIT`/`OFFSET`.

```python
qs = Libro.objects.all()
qs[0]        # consulta (LIMIT 1)
qs[0]        # consulta otra vez: indexar no usa ni llena la caché
list(qs)     # consulta y llena la result cache
list(qs)     # NO consulta: usa la caché
qs[0]        # NO consulta: ahora qs ya está evaluado y el índice sale de la caché
```

Métodos que **consultan inmediatamente** y no devuelven un `QuerySet`: `get()`, `first()`, `last()`, `count()`, `exists()`, `aggregate()`, `create()`, `update()`, `delete()`, `in_bulk()`.

> 💡 `exists()` y `count()` son más baratos que traerse los objetos: `if qs.exists():` en vez de `if qs:` cuando no vas a usar los resultados.

---

## 2. Ver el SQL

```python
qs = Libro.objects.filter(titulo__icontains="dune")
print(qs.query)                       # SQL aproximado (sin comillas en los parámetros)
print(qs.explain(analyze=True))       # plan de ejecución de PostgreSQL (módulo 09)

from django.db import connection, reset_queries
reset_queries()
list(qs)
connection.queries                    # consultas ejecutadas (solo con DEBUG=True)
```

---

## 3. *Filters* y *lookups*

```python
Libro.objects.filter(titulo="Dune")                  # exact (por defecto)
Libro.objects.filter(titulo__iexact="dune")          # sin mayúsculas
Libro.objects.filter(titulo__contains="Du")          # LIKE '%Du%'
Libro.objects.filter(titulo__icontains="du")
Libro.objects.filter(titulo__startswith="El ")
Libro.objects.filter(paginas__gt=300, paginas__lte=600)
Libro.objects.filter(paginas__range=(300, 600))
Libro.objects.filter(pk__in=[1, 2, 3])
Libro.objects.filter(publicado__isnull=True)
Libro.objects.filter(publicado__year=1965)
Libro.objects.filter(publicado__month__in=[6, 7, 8])
Prestamo.objects.filter(fecha_inicio__date=timezone.localdate())   # con USE_TZ, el "hoy" de la zona del proyecto
Libro.objects.filter(titulo__regex=r"^[0-9]")
```

Varios argumentos en el mismo `filter()` son **AND**. Encadenar `filter()` también es AND, pero ⚠️ en relaciones *multi-valued* (a muchos) hay una diferencia sutil:

```python
# Libros con UNA autoría que sea de "herbert" Y rol "traductor"
Libro.objects.filter(autoria__autor__slug="herbert", autoria__rol="traductor")

# Libros con alguna autoría de "herbert" Y alguna autoría (quizá otra) con rol "traductor"
Libro.objects.filter(autoria__autor__slug="herbert").filter(autoria__rol="traductor")
```

Con datos: *Dune* tiene dos autorías, Herbert como autor y Domingo Santos como traductor. La primera *query* **no** devuelve *Dune*: ninguna autoría es a la vez de Herbert y de traductor. La segunda **sí**: una autoría cumple la primera condición y otra, la segunda. Un `filter()` pone las condiciones sobre **la misma** fila relacionada; dos `filter()` encadenados hacen dos `JOIN`, y cada condición la puede cumplir una fila distinta.

### Recorrer *relationships* con `__`

```python
Libro.objects.filter(autores__nombre__icontains="herbert")       # hacia M2M
Prestamo.objects.filter(ejemplar__libro__titulo="Dune")          # FK encadenadas
Autor.objects.filter(libros__publicado__year__lt=1970)           # relación inversa
Prestamo.objects.filter(socio__email="david@example.com")
```

> ⚠️ Filtrar por relaciones *to-many* ("a muchos") puede **duplicar filas** (un libro con dos autores que encajan aparece dos veces). Usa `.distinct()` cuando ocurra.

---

## 4. `Q`: OR, NOT y *queries* dinámicas

```python
from django.db.models import Q

Libro.objects.filter(Q(titulo__icontains="dune") | Q(sinopsis__icontains="dune"))
Libro.objects.filter(~Q(generos__nombre="Infantil"))
Libro.objects.filter(Q(paginas__gt=500) & (Q(publicado__year__lt=1980) | Q(publicado__isnull=True)))
```

Construir *filters* a partir de parámetros opcionales:

```python
def buscar(q: str | None = None, generos: list[str] | None = None) -> QuerySet[Libro]:
    filtro = Q()
    if q:
        filtro &= Q(titulo__icontains=q) | Q(autores__nombre__icontains=q)
    if generos:
        filtro &= Q(generos__nombre__in=generos)
    return Libro.objects.filter(filtro).distinct()
```

---

## 5. `F`: referirse a columnas

`F("campo")` representa el **valor de una columna en la base de datos**, no en Python.

```python
from django.db.models import F

# Comparar dos columnas
Prestamo.objects.filter(fecha_devolucion__gt=F("fecha_limite"))     # devueltos tarde

# Actualizaciones atómicas (sin condición de carrera)
# (veces_prestado es un contador hipotético que podrías añadir a Libro)
Libro.objects.filter(pk=libro.pk).update(veces_prestado=F("veces_prestado") + 1)

# ❌ Condición de carrera: dos peticiones leen 5 y las dos guardan 6
libro.veces_prestado += 1
libro.save()
```

> 📝 Después de `obj.campo = F("campo") + 1; obj.save()`, el atributo ya vale el número nuevo: desde Django 6.0, `save()` recarga los *fields* asignados con una *expression* usando `RETURNING` (PostgreSQL, SQLite 3.35+, Oracle). Con `update()` no: no toca ninguna instancia, y **otra variable** que apunte a la misma fila tampoco se entera. Ahí, `refresh_from_db(fields=["campo"])`.

---

## 6. Ordenar, limitar, valores

```python
Libro.objects.order_by("-publicado", "titulo")
Libro.objects.order_by(F("publicado").desc(nulls_last=True))
Libro.objects.order_by("?")                      # aleatorio (lento en tablas grandes)
Libro.objects.all()[:10]                         # LIMIT 10
Libro.objects.all()[20:40]                       # OFFSET 20 LIMIT 20

Libro.objects.values("id", "titulo")             # dicts
Libro.objects.values_list("id", "titulo")        # tuplas
Libro.objects.values_list("isbn", flat=True)     # lista plana de un solo campo; values_list(flat=True) sin nombrar el campo está deprecated en 6.1
Libro.objects.in_bulk([1, 2, 3])                 # {1: <Libro>, 2: <Libro>, 3: <Libro>}
Libro.objects.in_bulk(["978..."], field_name="isbn")

Autor.objects.distinct()
Libro.objects.dates("publicado", "year")         # años distintos con publicaciones
```

---

## 7. *Aggregations*: `aggregate` y `annotate`

- **`aggregate()`** resume **todo el `QuerySet`** en un diccionario.
- **`annotate()`** añade un valor calculado **a cada objeto** (agrupando cuando hay *aggregates*).

```python
from django.db.models import Avg, Count, Max, Min, Sum

Libro.objects.aggregate(total=Count("id"), media_paginas=Avg("paginas"), mas_largo=Max("paginas"))
# {'total': 120, 'media_paginas': 342.5, 'mas_largo': 1104}

autores = Autor.objects.annotate(num_libros=Count("libros")).order_by("-num_libros")
autores[0].num_libros
```

### *Aggregates* condicionales (`filter=`)

```python
Libro.objects.annotate(
    prestamos_totales=Count("ejemplares__prestamos"),
    prestamos_activos=Count("ejemplares__prestamos", filter=Q(ejemplares__prestamos__estado="activo")),
)
```

### Agrupar con `values()` + `annotate()` (el `GROUP BY` de SQL)

```python
# Préstamos por mes
from django.db.models.functions import TruncMonth

(Prestamo.objects
    .annotate(mes=TruncMonth("fecha_inicio"))
    .values("mes")
    .annotate(total=Count("id"))
    .order_by("mes"))
# <QuerySet [{'mes': datetime(2026, 1, 1), 'total': 34}, ...]>
```

El orden importa: `values()` **antes** de `annotate()` agrupa; **después**, no. Con seis préstamos, cuatro activos y dos devueltos:

```python
Prestamo.objects.values("estado").annotate(n=Count("id"))
# [{'estado': 'activo', 'n': 4}, {'estado': 'devuelto', 'n': 2}]    ← una fila por grupo

Prestamo.objects.annotate(n=Count("id")).values("estado", "n")
# seis filas, todas con n=1    ← agrupa por préstamo y luego elige columnas
```

### ⚠️ La trampa de combinar dos *aggregates* sobre relaciones distintas

```python
# ❌ Resultados inflados: el JOIN multiplica filas (libros × géneros)
Autor.objects.annotate(n_libros=Count("libros"), n_generos=Count("libros__generos"))

# ✅ distinct=True o subconsultas (sección 8)
Autor.objects.annotate(
    n_libros=Count("libros", distinct=True),
    n_generos=Count("libros__generos", distinct=True),
)
```

Con números: Le Guin tiene 2 libros, los dos con los mismos 3 géneros. El `JOIN` produce 2 × 3 = 6 filas, y sin `distinct` sale `n_libros=6`, `n_generos=6`; con `distinct=True`, 2 y 3. Ojo: `distinct=True` solo arregla `Count`. En un `Sum` o un `Avg` quitaría los importes repetidos (dos multas de 5 € sumarían 5): con dos relaciones, usa una `Subquery` para cada una (§8).

### `alias()`: calcular sin devolver

```python
Autor.objects.alias(n=Count("libros")).filter(n__gte=5)   # no añade 'n' al SELECT
```

---

## 8. *Subqueries*: `Subquery`, `OuterRef` y `Exists`

`OuterRef("campo")` hace referencia a la fila de la *query* **exterior** (*outer query*).

```python
from django.db.models import Exists, OuterRef, Subquery

# Fecha del último préstamo de cada libro
ultimo = (Prestamo.objects
          .filter(ejemplar__libro=OuterRef("pk"))
          .order_by("-fecha_inicio")
          .values("fecha_inicio")[:1])    # una Subquery anotada debe dar UNA columna (values) y UNA fila ([:1])

Libro.objects.annotate(ultimo_prestamo=Subquery(ultimo))

# Libros con algún ejemplar disponible (más eficiente que un JOIN + distinct: abajo, por qué)
disponibles = Ejemplar.objects.filter(libro=OuterRef("pk"), estado=Ejemplar.Estado.DISPONIBLE)
Libro.objects.filter(Exists(disponibles))
Libro.objects.annotate(hay_disponible=Exists(disponibles))
```

Con un `JOIN`, un libro con cinco ejemplares disponibles sale cinco veces, y `distinct()` tiene que ordenar o agrupar todas las filas para quitar los duplicados. `EXISTS` se detiene en el primer ejemplar que encuentra para cada libro y nunca duplica filas.

Contar en una *subquery* (evita la trampa de los JOINs múltiples):

```python
from django.db.models import IntegerField

class SubqueryCount(Subquery):
    template = "(SELECT COUNT(*) FROM (%(subquery)s) _cuenta)"
    output_field = IntegerField()

Autor.objects.annotate(
    n_libros=SubqueryCount(Libro.objects.filter(autores=OuterRef("pk")).values("pk")),
)
```

`template` es el SQL que escribe la clase: `%(subquery)s` se sustituye por el SQL de la *subquery* (los libros de ese autor) y `_cuenta` es el alias que PostgreSQL exige a toda subconsulta puesta en un `FROM`. El resultado es `(SELECT COUNT(*) FROM (SELECT … los libros del autor de esta fila …) _cuenta)`: un número por autor, sin `JOIN` que multiplique filas.

---

## 9. *Database functions* y *expressions*

```python
from django.db.models import Case, ExpressionWrapper, Value, When, DecimalField, DurationField
from django.db.models.functions import (
    Coalesce, Concat, Extract, Greatest, Length, Lower, Now, Round, Substr, TruncDate, Upper,
)

Autor.objects.annotate(inicial=Upper(Substr("nombre", 1, 1)))
Libro.objects.annotate(paginas_o_cero=Coalesce("paginas", 0))
Libro.objects.order_by(Length("titulo").desc())

# Expresiones aritméticas con tipo de salida explícito: hace falta cuando Django no puede deducir
# el tipo (sumar un número y un texto: "FieldError: Cannot infer type of '+' expression… You must
# set output_field"). Aquí lo deduciría solo (fecha - fecha = DurationField); se ve la forma
Prestamo.objects.annotate(
    duracion=ExpressionWrapper(F("fecha_devolucion") - F("fecha_inicio"), output_field=DurationField()),
)

# Lógica condicional en SQL (CASE WHEN)
Prestamo.objects.annotate(
    situacion=Case(
        When(estado="devuelto", then=Value("devuelto")),
        When(fecha_limite__lt=Now(), then=Value("vencido")),
        default=Value("en plazo"),
    ),
)
```

---

## 10. *Window functions*

Calculan sobre una *window* ("ventana") de filas relacionadas **sin agruparlas** (cada fila conserva su identidad). Ideal para *rankings*, acumulados (*running totals*) y comparaciones con la fila anterior.

```python
from django.db.models import Window
from django.db.models.functions import Lag, Rank, RowNumber

# Ranking de libros por número de préstamos
(Libro.objects
    .annotate(n=Count("ejemplares__prestamos"))
    .annotate(posicion=Window(Rank(), order_by=F("n").desc())))

# Préstamos de cada socio numerados del más reciente al más antiguo
Prestamo.objects.annotate(
    orden=Window(RowNumber(), partition_by=F("socio"), order_by=F("fecha_inicio").desc()),
)

# Total acumulado de multas: global y reiniciado cada mes
Multa.objects.annotate(
    acumulado=Window(Sum("total"), order_by=F("creado").asc()),
    acumulado_mes=Window(Sum("total"), partition_by=TruncMonth("creado"), order_by=F("creado").asc()),
)
```

`partition_by` es el grupo de cada fila; `order_by`, el orden dentro del grupo. Con `order_by`, el cálculo abarca desde el principio del grupo **hasta la fila actual**: por eso `Sum` acumula en vez de dar el total. Con cuatro multas:

| `creado` | `total` | `acumulado` | `acumulado_mes` |
|---|---|---|---|
| 3 de enero | 5 | 5 | 5 |
| 20 de enero | 3 | 8 | 8 |
| 2 de febrero | 4 | 12 | 4 |
| 15 de febrero | 6 | 18 | 10 |

Sin `order_by`, cada fila tendría el total de su ventana entera (18 en `acumulado`; 8 o 10 en `acumulado_mes`).

> 🔎 Comprobado en Django 6.1: puedes **ordenar o particionar** una ventana por un *aggregate* (el `Rank()` del primer ejemplo, ordenado por `n`), pero **no agregar otra vez** un *aggregate* dentro de la ventana (`Window(Sum("total_mes"))` tras `values("mes").annotate(total_mes=Sum(...))` lanza `Cannot compute Sum('total_mes'): 'total_mes' is an aggregate`). Para "acumulado por meses agregados", agrega primero y calcula el acumulado en Python, o usa SQL directo (módulo 08).

Desde Django 4.2 puedes filtrar por una *window function* directamente:

```python
# El último préstamo de cada socio
Prestamo.objects.annotate(
    orden=Window(RowNumber(), partition_by=F("socio"), order_by=F("fecha_inicio").desc()),
).filter(orden=1)
```

> En el proyecto final usarás *window functions* para el dashboard de gastos (gasto acumulado del mes, comparación con el mes anterior).

---

## 11. Crear, actualizar y borrar

```python
autor = Autor.objects.create(nombre="Ursula K. Le Guin", slug="le-guin")

autor, creado = Autor.objects.get_or_create(slug="le-guin", defaults={"nombre": "Ursula K. Le Guin"})
autor, creado = Autor.objects.update_or_create(slug="le-guin", defaults={"biografia": "…"},
                                               create_defaults={"nombre": "Ursula K. Le Guin"})

Libro.objects.filter(publicado__isnull=True).update(sinopsis="Pendiente")   # un UPDATE; sin save()
Libro.objects.filter(pk=7).delete()        # devuelve (n_borrados, {modelo: n})
```

Los tres diccionarios de `get_or_create` y `update_or_create` hacen cosas distintas:

| Argumento | `get_or_create` | `update_or_create` |
|---|---|---|
| Los de nombre propio (`slug=`) | Con qué se busca | Con qué se busca |
| `defaults` | Valores que se ponen **solo al crear** | Valores que se escriben **siempre** (al crear y al actualizar) |
| `create_defaults` | — | Valores que se ponen **solo al crear** |

El campo de búsqueda debe tener `unique` (o una `UniqueConstraint`): si no, dos *requests* simultáneas pueden no encontrar nada y crear dos filas.

`bulk_create`, `bulk_update` y *transactions* se ven en el módulo 09.

### `get()` y sus *exceptions*

```python
try:
    libro = Libro.objects.get(isbn="9788497593793")
except Libro.DoesNotExist:
    ...
except Libro.MultipleObjectsReturned:
    ...

Libro.objects.filter(isbn=isbn).first()    # None si no existe; no lanza
```

---

## 12. *Pagination*

```python
from django.core.paginator import Paginator

paginador = Paginator(Libro.objects.order_by("titulo"), per_page=20)
pagina = paginador.get_page(request.GET.get("page"))   # tolera 'abc', -1, 9999
pagina.object_list, pagina.number, pagina.has_next(), paginador.num_pages, paginador.count
```

> ⚠️ Pagina siempre un `QuerySet` **ordenado** (si no, Django avisa con `UnorderedObjectListWarning` y las páginas pueden repetir o saltarse filas). En tablas enormes, `OFFSET` alto es lento: la *cursor pagination* (DRF, módulo 37) lo evita.

---

## 13. *Queries* combinadas

```python
recientes = Libro.objects.filter(publicado__year__gte=2020)
populares = Libro.objects.annotate(n=Count("ejemplares__prestamos")).filter(n__gte=10)

recientes.values_list("id", "titulo").union(populares.values_list("id", "titulo"))
# UNION: mismo número de columnas y tipos compatibles, en el mismo orden; order_by() solo
# sobre el resultado de la unión
recientes & populares                      # AND de dos querysets
recientes | populares                      # OR
```

---

## ❌ Errores típicos

- Evaluar el mismo `QuerySet` muchas veces creando uno nuevo en cada línea.
- `len(qs)` para contar (trae todas las filas) en vez de `qs.count()`.
- `if qs:` cuando solo quieres saber si hay algo (`qs.exists()`).
- Varios `Count` sobre relaciones distintas sin `distinct=True`.
- Incrementar contadores en Python en vez de con `F()`.
- Paginar sin `order_by`.
- Olvidar `.distinct()` al filtrar por relaciones a muchos.

---

## 🏋️ Ejercicio

Con los datos de prueba de la biblioteca, escribe estas *queries* (una línea o pocas cada una):

1. Libros cuyo título o algún autor contenga "le" (sin duplicados).
2. Número de libros por género, de mayor a menor.
3. Socios con más de 2 préstamos activos.
4. Para cada libro: número de ejemplares, número de préstamos totales y si tiene algún ejemplar disponible (sin resultados inflados).
5. Préstamos devueltos con retraso y los días de retraso de cada uno.
6. *Ranking* de autores por préstamos de sus libros, con su posición.
7. El último préstamo de cada socio.

<details>
<summary>Solución</summary>

```python
from django.db.models import Count, DurationField, Exists, ExpressionWrapper, F, OuterRef, Q, Window
from django.db.models.functions import Rank, RowNumber

# 1
Libro.objects.filter(Q(titulo__icontains="le") | Q(autores__nombre__icontains="le")).distinct()

# 2
Genero.objects.annotate(n=Count("libros")).order_by("-n")

# 3
Usuario.objects.annotate(
    activos=Count("prestamos", filter=Q(prestamos__estado="activo")),
).filter(activos__gt=2)

# 4
disponible = Ejemplar.objects.filter(libro=OuterRef("pk"), estado="disponible")
Libro.objects.annotate(
    n_ejemplares=Count("ejemplares", distinct=True),
    n_prestamos=Count("ejemplares__prestamos", distinct=True),
    hay_disponible=Exists(disponible),
)

# 5
Prestamo.objects.filter(fecha_devolucion__gt=F("fecha_limite")).annotate(
    retraso=ExpressionWrapper(F("fecha_devolucion") - F("fecha_limite"), output_field=DurationField()),
)

# 6
Autor.objects.annotate(
    n=Count("libros__ejemplares__prestamos"),
).annotate(posicion=Window(Rank(), order_by=F("n").desc())).order_by("posicion")

# 7
Prestamo.objects.annotate(
    orden=Window(RowNumber(), partition_by=F("socio"), order_by=F("fecha_inicio").desc()),
).filter(orden=1)
```

Para **comprobarlas** con datos cuyo resultado conoces de antemano (y no solo "parece que sale algo"), conviértelas en tests. Con tres libros, cinco ejemplares y seis préstamos:

```python
# catalogo/tests/test_consultas.py
"""Ejercicio del módulo 07: las siete consultas, con datos conocidos."""

from datetime import timedelta

import pytest
from django.db.models import (
    Count,
    DurationField,
    Exists,
    ExpressionWrapper,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Window,
)
from django.db.models.functions import Rank, RowNumber
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Genero, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def datos():
    ahora = timezone.now()
    le_guin = Autor.objects.create(nombre="Ursula K. Le Guin", slug="le-guin")
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    tolkien = Autor.objects.create(nombre="J. R. R. Tolkien", slug="tolkien")
    sf, fantasia = (
        # get_or_create: a partir del módulo 10, una migración de datos ya crea "Ciencia ficción"
        Genero.objects.get_or_create(nombre="Ciencia ficción")[0],
        Genero.objects.create(nombre="Fantasía"),
    )
    dune = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    dune.autores.add(herbert)
    dune.generos.add(sf)
    terramar = Libro.objects.create(titulo="Un mago de Terramar", isbn="9788445076187")
    terramar.autores.add(le_guin)
    terramar.generos.add(fantasia, sf)
    hobbit = Libro.objects.create(titulo="El hobbit", isbn="9788445073728")  # "le" no está
    hobbit.autores.add(tolkien)
    hobbit.generos.add(fantasia)
    ana, luis = (
        Usuario.objects.create_user("ana@example.com"),
        Usuario.objects.create_user("luis@example.com"),
    )
    ejemplares = {
        "D1": Ejemplar.objects.create(libro=dune, codigo="D1"),
        "D2": Ejemplar.objects.create(libro=dune, codigo="D2"),
        "D3": Ejemplar.objects.create(libro=dune, codigo="D3", estado="prestado"),
        "T1": Ejemplar.objects.create(libro=terramar, codigo="T1", estado="prestado"),
        "H1": Ejemplar.objects.create(libro=hobbit, codigo="H1", estado="prestado"),
    }

    def prestar(socio, codigo, dias_atras, activo=True, devuelto_dias_tarde=None):
        inicio = ahora - timedelta(days=dias_atras)
        p = Prestamo.objects.create(
            ejemplar=ejemplares[codigo],
            socio=socio,
            fecha_inicio=inicio,
            fecha_limite=inicio + timedelta(days=21),
            estado="activo" if activo else "devuelto",
        )
        if devuelto_dias_tarde is not None:
            p.fecha_devolucion = p.fecha_limite + timedelta(days=devuelto_dias_tarde)
            p.save()
        return p

    # ana: 3 activos; luis: 1 activo y 2 devueltos (uno tarde)
    prestar(ana, "D3", 2)
    prestar(ana, "T1", 3)
    prestar(ana, "H1", 4)
    prestar(luis, "D1", 1)
    prestar(luis, "D2", 60, activo=False, devuelto_dias_tarde=5)
    prestar(luis, "D2", 30, activo=False, devuelto_dias_tarde=-2)
    return locals()


def test_1_titulo_o_autor_con_le(datos):
    qs = Libro.objects.filter(
        Q(titulo__icontains="le") | Q(autores__nombre__icontains="le")
    ).distinct()
    assert set(qs.values_list("titulo", flat=True)) == {"Un mago de Terramar"}  # Le Guin


def test_2_libros_por_genero(datos):
    qs = Genero.objects.annotate(n=Count("libros")).order_by("-n", "nombre")
    assert [(g.nombre, g.n) for g in qs[:2]] == [("Ciencia ficción", 2), ("Fantasía", 2)]


def test_3_socios_con_mas_de_2_activos(datos):
    qs = Usuario.objects.annotate(activos=Count("prestamos", filter=Q(prestamos__estado="activo")))
    assert list(qs.filter(activos__gt=2).values_list("pk", flat=True)) == [datos["ana"].pk]


def test_4_ejemplares_prestamos_disponible(datos):
    disponible = Ejemplar.objects.filter(libro=OuterRef("pk"), estado="disponible")
    qs = Libro.objects.annotate(
        n_ejemplares=Count("ejemplares", distinct=True),
        n_prestamos=Count("ejemplares__prestamos", distinct=True),
        hay_disponible=Exists(disponible),
    )
    dune = qs.get(titulo="Dune")
    assert (dune.n_ejemplares, dune.n_prestamos, dune.hay_disponible) == (3, 4, True)
    assert qs.get(titulo="El hobbit").hay_disponible is False


def test_5_devueltos_con_retraso(datos):
    qs = Prestamo.objects.filter(fecha_devolucion__gt=F("fecha_limite")).annotate(
        retraso=ExpressionWrapper(
            F("fecha_devolucion") - F("fecha_limite"), output_field=DurationField()
        ),
    )
    assert [p.retraso.days for p in qs] == [5]


def test_6_ranking_de_autores(datos):
    qs = (
        Autor.objects.annotate(n=Count("libros__ejemplares__prestamos"))
        .annotate(posicion=Window(Rank(), order_by=F("n").desc()))
        .order_by("posicion", "nombre")
    )
    assert [(a.slug, a.n, a.posicion) for a in qs] == [
        ("herbert", 4, 1),
        ("tolkien", 1, 2),
        ("le-guin", 1, 2),
    ]


def test_7_ultimo_prestamo_de_cada_socio(datos):
    qs = Prestamo.objects.annotate(
        orden=Window(RowNumber(), partition_by=F("socio"), order_by=F("fecha_inicio").desc()),
    ).filter(orden=1)
    assert {(str(p.socio), p.ejemplar.codigo) for p in qs} == {
        ("ana@example.com", "D3"),
        ("luis@example.com", "D1"),
    }


def test_subquery_count_de_la_seccion_8(datos):
    class SubqueryCount(Subquery):
        template = "(SELECT COUNT(*) FROM (%(subquery)s) _cuenta)"
        output_field = IntegerField()

    qs = Autor.objects.annotate(
        n_libros=SubqueryCount(Libro.objects.filter(autores=OuterRef("pk")).values("pk")),
    )
    assert {a.slug: a.n_libros for a in qs} == {"herbert": 1, "le-guin": 1, "tolkien": 1}
```

```text
$ uv run pytest catalogo/tests/test_consultas.py -q
8 passed
```

Fíjate en el 6: con `Rank`, dos autores empatados comparten posición (2 y 2) y el siguiente sería el 4; con `DenseRank` sería el 3.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué significa que un `QuerySet` sea *lazy*? ¿Cuándo se ejecuta?
2. ¿Diferencia entre `annotate()` y `aggregate()`?
3. ¿Para qué sirve `F()` y cómo evita *race conditions*?
4. ¿Por qué dos `Count` sobre relaciones distintas dan resultados inflados?
5. ¿Qué es una *window function* y en qué se diferencia de un `GROUP BY`?
6. ¿Cuándo usarías `Exists` en vez de un *filter* con JOIN?
