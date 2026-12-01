# 11 · PostgreSQL desde Django

> **Objetivo:** aprovechar lo que PostgreSQL ofrece y Django expone: `JSONField`, `ArrayField`, *ranges* con *exclusion constraints*, *full-text search*, *trigram similarity*, `unaccent` e *indexes* GIN (*Generalized Inverted Index*).
>
> **Documentación oficial:** [`django.contrib.postgres`](https://docs.djangoproject.com/en/6.1/ref/contrib/postgres/) · [Full text search](https://docs.djangoproject.com/en/6.1/ref/contrib/postgres/search/) · [PostgreSQL specific model fields](https://docs.djangoproject.com/en/6.1/ref/contrib/postgres/fields/) · [`JSONField`](https://docs.djangoproject.com/en/6.1/topics/db/queries/#querying-jsonfield) · [PostgreSQL specific model indexes](https://docs.djangoproject.com/en/6.1/ref/contrib/postgres/indexes/)

Añade la *app* a `INSTALLED_APPS` en `base.py`:

```python
DJANGO_APPS = [
    ...,
    "django.contrib.postgres",
]
```

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber SQL avanzado: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El buscador del catálogo, hecho con lo que ya sabes: `Libro.objects.filter(titulo__icontains=q)`. Funciona en desarrollo, con 20 libros. Luego llegan los usuarios:

1. **Busca "viaje espacial" y no sale "Viajes espaciales".** `icontains` compara letras; no sabe que "viajes" y "viaje" son la misma palabra.
2. **Busca "herbet" (con errata) o "garcia" (sin tilde)** y no encuentra a Herbert ni a García.
3. **Los resultados no tienen orden.** El libro que lo menciona una vez en la sinopsis sale antes que el que lo lleva en el título.
4. **Con 200.000 libros va lento.** `LIKE '%…%'` no puede usar un *index* normal: lee la tabla entera (*Seq Scan*).

Y fuera del buscador:

5. **Datos con forma variable** (lo que devuelve la API de cada editorial, la respuesta cruda de una IA) que no caben en columnas fijas.
6. **Dos reservas de la misma sala que se solapan.** Comprobarlo en Python ("¿hay alguna reserva que se cruce?") tiene la misma *race condition* del módulo 09.

PostgreSQL resuelve todo esto en la base de datos, y `django.contrib.postgres` lo expone en el ORM: ***full-text search*** (1, 3, 4), ***trigram similarity*** (2, erratas), ***unaccent*** (2, tildes), **`JSONField`/`ArrayField`** (5) y ***exclusion constraints*** (6). Cada uno con su *index* **GIN** o **GiST** para que sea rápido.

### La idea en una imagen: buscar texto de verdad

![ILIKE, full-text search, trigramas y unaccent con salidas reales de PostgreSQL](img/11-buscar-texto.svg)

- ***Full-text search*** no compara letras: convierte el texto en un **`tsvector`**, una lista de **raíces** (*lexemes*) sin palabras vacías ("por", "el"), según el idioma (`config="spanish"`). La búsqueda pasa por lo mismo, y coinciden "viaje" y "viajes". `SearchRank` da la **relevancia** y los *weights* ("A" para el título, "B" para la sinopsis) la ajustan.
- **Trigramas** (`pg_trgm`): parte el texto en grupos de tres letras y cuenta cuántos comparte con el otro. "herbet" y "Herbert" comparten 5 trigramas de los 7 de "herbet": **0,71 de parecido** (es `word_similarity`, que mide el trozo más parecido; comparando las cadenas enteras sale 0,5, §5). Es lo que tolera erratas.
- **`unaccent`** quita las tildes antes de comparar. Se combina con lo demás.
- El ***index* GIN** es un **índice invertido**: como el índice al final de un libro de texto, va de cada palabra (o trigrama) a las filas donde aparece. Por eso la búsqueda no lee la tabla entera.

| | `icontains` | *Full-text search* | Trigramas | `unaccent` |
|---|---|---|---|---|
| "viaje" encuentra "viajes" | ✕ | **✓** (raíces) | Más o menos | ✕ |
| "herbet" encuentra "Herbert" | ✕ | ✕ | **✓** | ✕ |
| "garcia" encuentra "García" | ✕ | ✕ | Más o menos | **✓** |
| Ordena por relevancia | ✕ | **✓** `SearchRank` | ✓ por parecido | — |
| *Index* | Ninguno normal (sí uno de trigramas) | GIN sobre el `tsvector` | GIN con `gin_trgm_ops` | — |
| Para | Filtros pequeños | Buscar en textos largos (sinopsis) | Nombres cortos, autocompletar | Junto a los otros |

La otra idea grande: **que la base de datos garantice las reglas**. Una *exclusion constraint* es un `unique` generalizado: en vez de "no puede haber dos iguales", "no puede haber dos que **se solapen**":

![Una ExclusionConstraint rechaza la reserva que se solapa](img/11-exclusion-constraint.svg)

### Pruébalo: lo que hace PostgreSQL por debajo

Esta vez en SQL, para ver el mecanismo sin el ORM. Contra el PostgreSQL de la práctica (módulo 00).

> 📁 **Dónde:** `postgres.sql` va en una carpeta nueva, `~/cursos/labs/11-postgresql/`; la base de datos es el PostgreSQL de la biblioteca, que se arranca desde `~/cursos/angular-django/biblioteca/` (donde está su `docker-compose.yml`). Por eso los comandos se lanzan desde `biblioteca/` y leen el archivo del laboratorio con su ruta completa. No toca las tablas de la biblioteca: activa tres *extensions* (las mismas que el módulo añade después con *migrations*) y usa una tabla `TEMP`, que desaparece al terminar (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea ~/cursos/labs/11-postgresql/postgres.sql con el código de abajo
cd ~/cursos/angular-django/biblioteca && docker compose up -d db
docker compose exec -T db psql -X -q -U biblioteca -d biblioteca < ~/cursos/labs/11-postgresql/postgres.sql
```

```sql
-- postgres.sql: lo que PostgreSQL hace por debajo de django.contrib.postgres
CREATE EXTENSION IF NOT EXISTS pg_trgm;      -- trigramas
CREATE EXTENSION IF NOT EXISTS unaccent;     -- quitar acentos
CREATE EXTENSION IF NOT EXISTS btree_gist;   -- "=" en una exclusion constraint

-- 1. icontains (ILIKE) frente a full-text search
SELECT 'Viajes espaciales por el desierto' ILIKE '%viaje espacial%' AS icontains,
       to_tsvector('spanish', 'Viajes espaciales por el desierto')
         @@ plainto_tsquery('spanish', 'viaje espacial') AS full_text;
SELECT to_tsvector('spanish', 'Viajes espaciales por el desierto') AS vector;

-- 2. Trigramas: parecido aunque haya erratas
SELECT show_trgm('herbet') AS trigramas;
SELECT word_similarity('herbet', 'Frank Herbert') AS parecido;

-- 3. unaccent: García = garcia
SELECT 'García' ILIKE '%garcia%' AS sin_unaccent, unaccent('García') ILIKE '%garcia%' AS con_unaccent;

-- 4. jsonb: ¿contiene?
SELECT '{"editorial": "Debolsillo", "formatos": ["ebook"]}'::jsonb @> '{"formatos": ["ebook"]}' AS contiene;

-- 5. Exclusion constraint: dos reservas de la misma sala no se solapan
CREATE TEMP TABLE reserva (sala int, periodo tstzrange, EXCLUDE USING gist (sala WITH =, periodo WITH &&));
INSERT INTO reserva VALUES (1, '[2026-11-03 10:00, 2026-11-03 12:00)');
INSERT INTO reserva VALUES (1, '[2026-11-03 12:00, 2026-11-03 13:00)');  -- justo después
INSERT INTO reserva VALUES (2, '[2026-11-03 10:00, 2026-11-03 12:00)');  -- otra sala
INSERT INTO reserva VALUES (1, '[2026-11-03 11:00, 2026-11-03 14:00)');  -- se solapa
```

```text
 icontains | full_text
-----------+-----------
 f         | t

              vector
-----------------------------------
 'desiert':5 'espacial':2 'viaj':1

              trigramas
-------------------------------------
 {"  h"," he",bet,erb,"et ",her,rbe}

  parecido
------------
 0.71428573

 sin_unaccent | con_unaccent
--------------+--------------
 f            | t

 contiene
----------
 t

ERROR:  conflicting key value violates exclusion constraint "reserva_sala_periodo_excl"
DETAIL:  Key (sala, periodo)=(1, ["2026-11-03 11:00:00+00","2026-11-03 14:00:00+00")) conflicts with existing key (sala, periodo)=(1, ["2026-11-03 10:00:00+00","2026-11-03 12:00:00+00")).
```

(Comprobado con PostgreSQL 16; la práctica usa el 17 y la salida es la misma. Quitamos las líneas `(1 row)`. Si lo ejecutas otra vez, antes salen unos `NOTICE: extension … already exists`.)

Lo que tienes que ver:

- **El `tsvector` es lo que se indexa**: raíces (`viaj`, `espacial`, `desiert`) con su posición. "por" y "el" desaparecen. En Django, `SearchVector("titulo", config="spanish")` genera ese `to_tsvector`, y `SearchQuery` el `plainto_tsquery`.
- **Solo falla el cuarto `INSERT`.** El segundo empieza justo cuando acaba el primero y no choca: los rangos son `[inicio, fin)`, el final no está incluido.
- Juega con ello: cambia `'spanish'` por `'simple'` en las dos funciones del punto 1. `full_text` pasa a `f`: sin el diccionario del idioma no hay raíces, y "viaje" ya no es "viajes".

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `"django.contrib.postgres"` en `INSTALLED_APPS` | Activa los *lookups* (`__unaccent`, `__trigram_similar`, `__len` en arrays) | `FieldError: Unsupported lookup 'unaccent__icontains' for CharField…` |
| *Extensions* en una *migration* (`TrigramExtension()`…) | Que `pg_trgm`, `unaccent` o `btree_gist` existan en **todos** los entornos | Funciona en tu máquina (la activaste a mano) y falla en CI o producción |
| `SearchVector` / `SearchQuery` / `SearchRank` | Buscar por palabras (con raíces) y ordenar por relevancia | `icontains`: sin plurales, sin orden, *Seq Scan* |
| `SearchVectorField` + `GinIndex` | No recalcular el vector en cada búsqueda | Cada búsqueda calcula el `tsvector` de toda la tabla |
| `TrigramSimilarity` + GIN `gin_trgm_ops` | Erratas en nombres cortos (autocompletar) | "herbet" no encuentra nada |
| `JSONField` (`jsonb`) | Datos de forma variable, consultables (`metadatos__editorial`) | Columnas vacías para cada caso o un `TextField` con JSON que no puedes filtrar |
| `ArrayField` | Listas simples (etiquetas) sin tabla extra | Una tabla intermedia para guardar *strings* |
| `ExclusionConstraint` | "No se solapan" garantizado por la base de datos | *Race condition*: dos reservas a la vez pasan la comprobación en Python |

### Dónde lo verás en Gastos

- **`finanzas/services/comercios.py`** (módulo 74): `reconocer_comercio()` convierte "MERCADONA S.A. 1234" del ticket en el comercio "Mercadona" con `trigram_similar` + `TrigramSimilarity`, apoyado en el `GinIndex(..., opclasses=["gin_trgm_ops"])` de `Comercio` en `finanzas/models.py` (módulo 72).
- **`finanzas/migrations/0001_initial.py`** (módulo 72): `TrigramExtension()` y `UnaccentExtension()` como primeras *operations*, antes de los *indexes* que las necesitan.
- **`finanzas/models.py`** (módulo 72): `Movimiento.etiquetas` es un `ArrayField` con su `GinIndex`.
- **`tickets/models.py`** (módulo 74): `datos_ia` es un `JSONField` con la respuesta cruda de la IA; el importe y el comercio, en columnas normales.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Autocompletar de autores: el usuario escribe "garsia marq". ¿<i>Full-text search</i> o trigramas?</summary>

Trigramas (con `unaccent`): son nombres cortos con erratas, y el *full-text search* trabaja con palabras completas del diccionario de un idioma. *Full-text search* es para buscar en textos largos (sinopsis, descripciones).
</details>

<details>
<summary>2. Activas <code>pg_trgm</code> con <code>CREATE EXTENSION</code> en tu base de datos y todo funciona. En CI falla. ¿Por qué?</summary>

La base de datos de CI (y la de producción, y la de tus compañeros) no tiene la *extension*. Se activa con una *migration* (`TrigramExtension()`), que se aplica sola en todos los entornos, y **antes** de la *migration* que crea el *index* `gin_trgm_ops`.
</details>

<details>
<summary>3. Guardas el importe de cada ticket dentro de <code>datos_ia</code> (JSON). ¿Qué problema tendrás?</summary>

Lo filtrarás y sumarás constantemente (dashboard, presupuestos), y en JSON no tiene tipo (`Decimal`), ni *constraints*, ni un *index* B-tree normal. Un dato con forma fija que se consulta va en su columna; el JSON, para lo variable.
</details>

<details>
<summary>4. Entrevista: "¿Por qué una <code>ExclusionConstraint</code> y no validar en el <code>clean()</code> del <i>model</i>?"</summary>

El `clean()` comprueba y luego guarda: entre las dos cosas, otra *request* puede guardar una reserva que se solape (*race condition*). La *constraint* la comprueba PostgreSQL en el mismo `INSERT`. Lo ideal son las dos: `clean()` da un mensaje bonito en el formulario (Django la valida en `full_clean()`) y la base de datos es la última defensa.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: `JSONField` (§1), `ArrayField` (§2), rangos y *exclusion constraints* (§3), *full-text search* y su *index* (§4), trigramas (§5), `unaccent` (§6), tipos de *index* (§7) y *aggregates* propios de PostgreSQL (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. `JSONField`

Para datos **semiestructurados** (*semi-structured*) cuya forma varía (metadatos de un proveedor, respuesta cruda de una API, preferencias). Funciona en todas las bases de datos, pero PostgreSQL lo guarda como `jsonb` (indexable).

```python
class Libro(ModeloConFechas):
    ...
    metadatos = models.JSONField(default=dict, blank=True)   # ⚠️ default=dict, nunca default={}
```

```python
Libro.objects.create(titulo="Dune", isbn="…", metadatos={
    "editorial": "Debolsillo",
    "formatos": ["tapa blanda", "ebook"],
    "dimensiones": {"alto": 19, "ancho": 12.5},
})

Libro.objects.filter(metadatos__editorial="Debolsillo")
Libro.objects.filter(metadatos__dimensiones__alto__gte=19)
Libro.objects.filter(metadatos__formatos__contains=["ebook"])
Libro.objects.filter(metadatos__has_key="editorial")
Libro.objects.filter(metadatos__contains={"editorial": "Debolsillo"})   # puede usar el índice GIN
Libro.objects.values("metadatos__editorial")
```

El *index* hay que crearlo: `GinIndex(fields=["metadatos"], name="libro_metadatos_gin")` en `Meta.indexes` (está en la solución). Con él, lo usan `__contains`, `__has_key`, `__has_keys` y `__has_any_keys`. `metadatos__editorial="Debolsillo"` y `metadatos__dimensiones__alto__gte=19` no: extraen el valor fila a fila. Si filtras mucho por una clave, escríbelo como `metadatos__contains={"editorial": "…"}` o, mejor, pásala a una columna normal.

- Desde Django 6.1, para buscar un `null` JSON explícito usa `JSONNull()` (pasar `None` está *deprecated*).
- **No uses `JSONField` como "cajón de sastre"** para datos que consultas y validas a menudo: si un dato tiene forma fija y se filtra, debe ser una columna. Lo verás en el proyecto final: la respuesta cruda de la IA va en JSON; el importe y el comercio, en columnas.

## 2. `ArrayField`

Listas de un tipo simple en una columna.

```python
from django.contrib.postgres.fields import ArrayField

class Libro(ModeloConFechas):
    etiquetas = ArrayField(models.CharField(max_length=50), default=list, blank=True)
```

```python
Libro.objects.filter(etiquetas__contains=["clásico"])        # contiene todos estos
Libro.objects.filter(etiquetas__overlap=["clásico", "saga"]) # contiene alguno
Libro.objects.filter(etiquetas__len__gt=2)
Libro.objects.filter(etiquetas__0="clásico")                 # por posición
```

> ¿`ArrayField` o una tabla relacionada? Si los elementos tienen datos propios o necesitas *referential integrity* (que existan en otra tabla), usa una relación. Para etiquetas libres, `ArrayField` es más simple y rápido.

## 3. *Ranges* y *exclusion constraints*

Los *range fields* guardan un intervalo. Combinados con `ExclusionConstraint` resuelven un problema clásico: **impedir solapamientos** (reservas de sala, turnos, alquileres).

```python
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators

class ReservaSala(models.Model):
    sala = models.ForeignKey("Sala", on_delete=models.CASCADE)
    periodo = DateTimeRangeField()

    class Meta:
        constraints = [
            ExclusionConstraint(
                name="sin_solapamiento_por_sala",
                expressions=[
                    ("sala", RangeOperators.EQUAL),
                    ("periodo", RangeOperators.OVERLAPS),
                ],
            ),
        ]
```

Requiere la *extension* `btree_gist` (por la igualdad sobre `sala`):

```python
from django.contrib.postgres.operations import BtreeGistExtension

class Migration(migrations.Migration):
    operations = [BtreeGistExtension(), ...]
```

```python
from psycopg.types.range import Range
ReservaSala.objects.create(sala=sala, periodo=(inicio, fin))   # una tupla: [inicio, fin), el final no está incluido
ReservaSala.objects.create(sala=sala, periodo=Range(inicio, fin, bounds="[]"))   # Range, para elegir los límites
ReservaSala.objects.filter(periodo__overlap=(inicio, fin))
ReservaSala.objects.filter(periodo__contains=un_momento)
```

## 4. *Full-text search*

`icontains` es un `LIKE '%texto%'`: no entiende de idiomas (no encuentra "viajes" buscando "viaje"), no ordena por relevancia y no usa *indexes* normales. El *full-text search* de PostgreSQL **normaliza palabras** (plurales, conjugaciones) según el idioma y **calcula relevancia** (*ranking*).

```python
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector

vector = (
    SearchVector("titulo", weight="A", config="spanish")
    + SearchVector("sinopsis", weight="B", config="spanish")
)
query = SearchQuery("viajes espaciales", config="spanish", search_type="websearch")

(Libro.objects
    .annotate(rank=SearchRank(vector, query))
    .filter(rank__gt=0.05)    # rank > 0 = coincide; un umbral algo mayor descarta coincidencias débiles
    .order_by("-rank"))
```

- `weight` ("A" a "D") da más importancia al título que a la sinopsis.
- `search_type="websearch"` entiende la sintaxis de los buscadores: `"frase exacta"`, `-excluir`, `or`.
- `SearchHeadline` devuelve el fragmento con las palabras resaltadas.

### Hacerlo rápido: columna precalculada + *index* GIN

Calcular el vector en cada búsqueda no escala. Guárdalo en una columna e indexa:

```python
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField

class Libro(ModeloConFechas):
    ...
    busqueda = SearchVectorField(null=True, editable=False)

    class Meta:
        indexes = [GinIndex(fields=["busqueda"], name="libro_busqueda_gin")]
```

Y mantenla actualizada:

```python
# Tras guardar (por ejemplo, en una signal post_save o en el servicio que crea libros)
Libro.objects.filter(pk=libro.pk).update(
    busqueda=SearchVector("titulo", weight="A", config="spanish")
    + SearchVector("sinopsis", weight="B", config="spanish")
)

# Búsqueda: ahora usa el índice. En un SearchVectorField, = significa "coincide con" (el @@ de §0)
Libro.objects.filter(busqueda=SearchQuery("viajes espaciales", config="spanish"))
```

Hay tres formas de mantener la columna, y se eligen por dos preguntas:

| Opción | ¿Se actualiza con `update()` y `bulk_create()`? | ¿Puede usar datos de otras tablas? |
|---|---|---|
| `GeneratedField` con `expression=SearchVector(...)` | Sí: lo recalcula PostgreSQL en cada escritura | No: solo columnas de la misma fila |
| `save()`, un *signal* o el *service* que crea libros | No: hay que recalcular a mano tras una operación masiva | Sí |
| Un *trigger* de PostgreSQL | Sí | Sí, pero es SQL que vive fuera de tu código Python |

Si el vector solo usa columnas de `Libro`, el `GeneratedField` es lo más cómodo (comprobado en Django 6.1 con `SearchVector` y `config="spanish"`). La biblioteca usa `save()` en la solución porque en el módulo 15 el vector añade los nombres de los autores, que están en otra tabla, y eso un `GeneratedField` no lo puede hacer.

## 5. *Trigram similarity*: búsquedas tolerantes a errores

Un trigrama (*trigram*) es cada grupo de 3 letras de una palabra. Comparándolos, PostgreSQL encuentra textos **parecidos** aunque tengan erratas: "Dnue" encuentra "Dune", "herbet" encuentra "Herbert".

```python
# Migración: activar la extensión
from django.contrib.postgres.operations import TrigramExtension
operations = [TrigramExtension()]
```

Hay dos funciones, y dan números muy distintos para el mismo par (medido en PostgreSQL):

| Función | Qué compara | "herbet" frente a "Frank Herbert" | Para qué |
|---|---|---|---|
| `TrigramSimilarity("nombre", q)` | Las dos cadenas enteras: baja mucho si una es más larga | 0,31 | Textos de longitud parecida |
| `TrigramWordSimilarity(q, "nombre")` | `q` como fragmento dentro del campo (ojo al orden: primero el texto, luego el campo) | 0,71 | Autocompletar: lo que escribe el usuario contra nombres completos |

El 0,71 del principio del módulo es este segundo número. `__trigram_similar` aplica el umbral `pg_trgm.similarity_threshold` (0,3 por defecto), y `__trigram_word_similar`, el suyo (`pg_trgm.word_similarity_threshold`, 0,6). Con 0,31, "herbet" pasa el primero por muy poco; por eso la solución del ejercicio usa `TrigramWordSimilarity`.

```python
from django.contrib.postgres.search import TrigramSimilarity

# El lookup filtra con el operador % (umbral 0,3): es lo que puede usar el index de abajo.
# La anotación solo calcula la similitud de los pocos que pasan, para ordenarlos.
(Autor.objects
    .filter(nombre__trigram_similar="herbet")
    .annotate(similitud=TrigramSimilarity("nombre", "herbet"))
    .order_by("-similitud"))
```

*Index* para que sea rápido:

```python
from django.contrib.postgres.indexes import GinIndex, OpClass

class Meta:
    indexes = [GinIndex(OpClass("nombre", name="gin_trgm_ops"), name="autor_nombre_trgm")]
```

El *index* solo lo usan los **operadores** de trigramas: los *lookups* `trigram_similar` (`%`), `trigram_word_similar` (`%>`) e `icontains`. Si en vez del *lookup* anotas la función y filtras por el número, PostgreSQL tiene que calcularla fila a fila. Medido con 50.000 autores (`explain(analyze=True)`, módulo 09 §9):

| Consulta | Plan | Tiempo |
|---|---|---|
| `.annotate(similitud=TrigramSimilarity(...)).filter(similitud__gt=0.3)` | `Seq Scan` · `Rows Removed by Filter: 50000` | 51 ms |
| `.filter(nombre__trigram_similar="herbet")` | `Bitmap Index Scan on autor_nombre_trgm` | 0,15 ms |

## 6. Ignorar acentos: `unaccent`

```python
from django.contrib.postgres.operations import UnaccentExtension
operations = [UnaccentExtension()]

Autor.objects.filter(nombre__unaccent__icontains="garcia")   # encuentra "García"
```

Combinado con trigramas: `nombre__unaccent__trigram_similar="garsia"`.

## 7. Otros *indexes* útiles

| *Index* | Para qué |
|---|---|
| `GinIndex` | `jsonb`, arrays, *full-text search*, trigramas |
| `GistIndex` | Un árbol para preguntas de "se solapa con" o "está cerca de", no de igualdad u orden: *ranges*, geometrías, *exclusion constraints* |
| `BrinIndex` | Tablas enormes con datos ordenados físicamente (*logs*, fechas de inserción): *index* diminuto |
| `BTreeIndex` | El `models.Index` de siempre (igualdad, rangos, `ORDER BY`); la clase solo hace falta para opciones de almacenamiento |
| `HashIndex` | Solo igualdad |

## 8. *Aggregates* específicos

```python
from django.db.models import StringAgg, Value
from django.contrib.postgres.aggregates import ArrayAgg, JSONBAgg

Libro.objects.annotate(
    # dos relaciones a muchos en la misma query: el JOIN multiplica filas (módulo 07 §7),
    # así que distinct=True en las dos
    autores_txt=StringAgg("autores__nombre", delimiter=Value(", "), order_by="autores__nombre", distinct=True),
    ids_generos=ArrayAgg("generos__id", distinct=True),
)
```

Sin `distinct=True`, un libro con un autor y dos géneros da `"Frank Herbert, Frank Herbert"`. Y el `delimiter` va en un `Value`: un texto suelto (`delimiter=", "`) se toma por el nombre de un campo y falla con `FieldError: Cannot resolve keyword ', '`.

> 📝 Desde 6.0, `StringAgg` está en `django.db.models` (la versión de `contrib.postgres` está *deprecated*), y los *aggregates* usan `order_by=` (el antiguo `ordering=` se eliminó en 6.1).

---

## ❌ Errores típicos

- `default={}` o `default=[]` (comparten el mismo objeto entre instancias): usa `default=dict` / `default=list`.
- Meter en `JSONField` datos que se filtran y validan constantemente.
- Búsquedas con `icontains` sobre tablas grandes "porque funciona" en desarrollo.
- Olvidar la configuración de idioma (`config="spanish"`) en el *full-text search*.
- Activar *extensions* a mano en la BD en vez de con una *migration* (en otro entorno no existirán).

---

## 🏋️ Ejercicio

1. Añade `metadatos` (JSON) y `etiquetas` (array) a `Libro`. Filtra los libros cuya editorial sea una concreta y los que tengan la etiqueta "clásico".
2. Añade el *full-text search*: `SearchVectorField` + `GinIndex` + actualización tras guardar. Crea una *view* `buscar_libros` que ordene por relevancia.
3. Activa `pg_trgm` y `unaccent` con *migrations* y crea un *endpoint* de *autocomplete* de autores tolerante a erratas y acentos.
4. (Opcional) Crea `ReservaSala` con la `ExclusionConstraint` y comprueba que dos reservas solapadas de la misma sala fallan.

<details>
<summary>Solución</summary>

Recuerda añadir `"django.contrib.postgres"` a `DJANGO_APPS` (principio del módulo): sin ella no existen los *lookups* `__unaccent`, `__trigram_similar` ni `__len` de los arrays.

**1 y 2.** `Libro` queda así (las líneas nuevas: `metadatos`, `etiquetas`, `busqueda`, los dos `GinIndex` y `save()`):

```python
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField

class Libro(ModeloConFechas):
    titulo = models.CharField(max_length=300)
    isbn = ISBNField(unique=True)
    autores = models.ManyToManyField(Autor, through="Autoria", related_name="libros")
    generos = models.ManyToManyField(Genero, related_name="libros", blank=True)
    publicado = models.DateField(null=True, blank=True)
    paginas = models.PositiveIntegerField(null=True, blank=True)
    sinopsis = models.TextField(blank=True)
    metadatos = models.JSONField(default=dict, blank=True)
    etiquetas = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    busqueda = SearchVectorField(null=True, editable=False)
    titulo_busqueda = models.GeneratedField(
        expression=Lower("titulo"),
        output_field=models.CharField(max_length=300),
        db_persist=True,
    )

    objects = LibroQuerySet.as_manager()

    class Meta:
        ordering = ["titulo"]
        indexes = [
            models.Index(fields=["publicado"], name="libro_publicado"),
            GinIndex(fields=["busqueda"], name="libro_busqueda_gin"),
            GinIndex(fields=["metadatos"], name="libro_metadatos_gin"),
        ]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("catalogo:detalle_libro", kwargs={"pk": self.pk})

    VECTOR_BUSQUEDA = SearchVector("titulo", weight="A", config="spanish") + SearchVector(
        "sinopsis", weight="B", config="spanish"
    )

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # el vector lo calcula PostgreSQL a partir de las columnas ya guardadas
        type(self).objects.filter(pk=self.pk).update(busqueda=self.VECTOR_BUSQUEDA)

```

- `save()` guarda y, a continuación, pide a PostgreSQL que calcule el vector con un `UPDATE` (la *expression* se evalúa en la BD, sobre las columnas recién guardadas). Un *signal* `post_save` haría lo mismo (módulo 15); un `GeneratedField` también, porque solo usa columnas de la misma tabla.
- ⚠️ `QuerySet.update()` y `bulk_create()` no pasan por `save()`: tras una importación masiva, recalcula el vector con un único `Libro.objects.update(busqueda=Libro.VECTOR_BUSQUEDA)`.

```bash
uv run python manage.py makemigrations catalogo --name libro_metadatos_etiquetas_busqueda
```

**3.** Primero las *extensions*, en su propia *migration* (vacía y editada a mano; los números son de ejemplo, los tuyos con `showmigrations`):

```python
# catalogo/migrations/0007_extensiones.py
from django.contrib.postgres.operations import TrigramExtension, UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0006_libro_metadatos_etiquetas_busqueda")]
    operations = [TrigramExtension(), UnaccentExtension()]
```

Y **después**, en otra *migration*, el *index* de trigramas de `Autor.nombre` (`Meta.indexes` de la sección 5): si van en la misma *migration* que la *extension*, en el orden equivocado, el `CREATE INDEX … gin_trgm_ops` falla porque el operador aún no existe.

> Crear *extensions* requiere un usuario con *permissions* de superusuario en PostgreSQL. El de Docker (`POSTGRES_USER`) lo es; en un servidor gestionado (RDS, *Relational Database Service*; Cloud SQL) se activan desde su consola o las crea el administrador.

Las dos *views*:

```python
# catalogo/views.py
# ── Módulo 11: búsqueda de texto completo y autocompletado tolerante a erratas ──
import unicodedata  # noqa: E402

from django.contrib.postgres.lookups import Unaccent  # noqa: E402
from django.contrib.postgres.search import (  # noqa: E402
    SearchHeadline,
    SearchQuery,
    SearchRank,
    TrigramWordSimilarity,
)
from django.db.models import F  # noqa: E402


@require_GET
def buscar_libros(request):
    texto = request.GET.get("q", "").strip()
    if not texto:
        return JsonResponse({"results": []})
    consulta = SearchQuery(texto, config="spanish", search_type="websearch")
    libros = (
        Libro.objects.filter(busqueda=consulta)  # usa el índice GIN
        .annotate(
            relevancia=SearchRank(F("busqueda"), consulta),
            fragmento=SearchHeadline("sinopsis", consulta, config="spanish", max_words=20),
        )
        .order_by("-relevancia", "titulo")[:20]
    )
    return JsonResponse(
        {
            "results": [
                {"id": libro.pk, "titulo": libro.titulo, "fragmento": libro.fragmento}
                for libro in libros
            ]
        }
    )


def sin_acentos(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


@require_GET
def autocompletar_autores(request):
    q = sin_acentos(request.GET.get("q", "").strip())
    if len(q) < 2:
        return JsonResponse({"results": []})
    autores = (
        Autor.objects.annotate(similitud=TrigramWordSimilarity(q, Unaccent("nombre")))
        .filter(similitud__gt=0.3)
        .order_by("-similitud")[:10]
    )
    return JsonResponse({"results": [{"id": a.pk, "nombre": a.nombre} for a in autores]})
```

Esta consulta **no usa el *index* `autor_nombre_trgm`**, por dos motivos: anota la función y filtra por el número (§5), y compara contra `unaccent(nombre)`, una expresión distinta de la columna indexada. Recorre la tabla entera: medido con 50.000 autores, unos 100 ms. Con los pocos miles de autores de una biblioteca es aceptable, y a cambio ignora los acentos.

Si la tabla crece, el arreglo es un *index* sobre la expresión. `unaccent` no puede ir en un *index* tal cual, porque PostgreSQL no la marca `IMMUTABLE` (su resultado depende de un diccionario que se puede cambiar). Se envuelve en una función que sí lo es y se consulta con un *lookup*:

```python
# en una migration, después de la de las extensions
migrations.RunSQL(
    "CREATE FUNCTION f_unaccent(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT "
    "AS $$ SELECT public.unaccent('public.unaccent', $1) $$",
    reverse_sql="DROP FUNCTION f_unaccent(text)",
),
migrations.RunSQL(
    "CREATE INDEX autor_nombre_sin_acentos_trgm ON catalogo_autor USING gin (f_unaccent(nombre) gin_trgm_ops)",
    reverse_sql="DROP INDEX autor_nombre_sin_acentos_trgm",
),

# en la view
sin_acentos_sql = Func(F("nombre"), function="f_unaccent", output_field=models.CharField())
autores = (
    Autor.objects.alias(nombre_sin_acentos=sin_acentos_sql)
    .filter(nombre_sin_acentos__trigram_word_similar=q)       # operador %>: usa el index
    .annotate(similitud=TrigramWordSimilarity(q, sin_acentos_sql))
    .order_by("-similitud")[:10]
)
```

Con los mismos 50.000 autores, `Bitmap Index Scan on autor_nombre_sin_acentos_trgm` y 0,13 ms, y "garcia" sigue encontrando a "Gabriel García Márquez".

```python
# catalogo/urls.py (antes de "autores/<slug:slug>/", o "autocompletar" se tomaría por un slug)
path("libros/buscar/", views.buscar_libros, name="buscar_libros"),
path("autores/autocompletar/", views.autocompletar_autores, name="autocompletar_autores"),
```

Para ignorar acentos, se quitan **en los dos lados**: en el texto del usuario con `unicodedata` (Python) y en la columna con `Unaccent("nombre")`, el *transform* de `django.contrib.postgres` usado como *expression*. Así "marqes" encuentra "Gabriel García Márquez".

**4.**

```bash
uv run python manage.py makemigrations prestamos --empty --name btree_gist   # operations = [BtreeGistExtension()]
uv run python manage.py makemigrations prestamos --name salas
```

```python
# prestamos/models.py (con los imports de la sección 3)
class Sala(models.Model):
    nombre = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.nombre


class ReservaSala(models.Model):
    sala = models.ForeignKey(Sala, on_delete=models.CASCADE, related_name="reservas")
    socio = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    periodo = DateTimeRangeField()

    class Meta:
        constraints = [
            ExclusionConstraint(
                name="sin_solapamiento_por_sala",
                expressions=[("sala", RangeOperators.EQUAL), ("periodo", RangeOperators.OVERLAPS)],
                violation_error_message="La sala ya está reservada en ese horario.",
            ),
        ]

    def __str__(self):
        return f"{self.sala} · {self.periodo}"
```

**Comprobado todo** con tests:

```python
# catalogo/tests/test_postgresql.py
"""Ejercicio del módulo 11."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from catalogo.models import Autor, Libro
from prestamos.models import ReservaSala, Sala
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def libros():
    dune = Libro.objects.create(
        titulo="Dune",
        isbn="9788497593793",
        sinopsis="Una saga de viajes espaciales, política y religión en el planeta desierto Arrakis.",
        metadatos={"editorial": "Debolsillo", "formatos": ["tapa blanda", "ebook"]},
        etiquetas=["clásico", "saga"],
    )
    fundacion = Libro.objects.create(
        titulo="Fundación",
        isbn="9788497593809",
        sinopsis="La caída de un imperio galáctico y un plan para acortar la edad oscura.",
        metadatos={"editorial": "Debolsillo"},
        etiquetas=["clásico"],
    )
    hobbit = Libro.objects.create(
        titulo="El hobbit",
        isbn="9788445073728",
        sinopsis="Un viaje inesperado con trece enanos y un dragón.",
        metadatos={"editorial": "Minotauro"},
    )
    return dune, fundacion, hobbit


def test_json_y_array(libros):
    dune, fundacion, _ = libros
    assert set(Libro.objects.filter(metadatos__editorial="Debolsillo")) == {dune, fundacion}
    assert list(Libro.objects.filter(metadatos__formatos__contains=["ebook"])) == [dune]
    assert set(Libro.objects.filter(etiquetas__contains=["clásico"])) == {dune, fundacion}
    assert list(Libro.objects.filter(etiquetas__len__gt=1)) == [dune]


def test_busqueda_por_relevancia(client, libros):
    # "viaje" encuentra "viajes" (raíz en español); el título (peso A) pesa más que la sinopsis (B)
    r = client.get("/catalogo/libros/buscar/", {"q": "viaje"}).json()["results"]
    assert {x["titulo"] for x in r} == {"Dune", "El hobbit"}
    assert "<b>" in r[0]["fragmento"]  # SearchHeadline resalta las palabras encontradas
    r = client.get("/catalogo/libros/buscar/", {"q": "dune -hobbit"}).json()["results"]
    assert [x["titulo"] for x in r] == ["Dune"]
    # el vector se mantiene al editar
    libros[2].titulo = "El hobbit: un viaje inesperado"
    libros[2].save()
    r = client.get("/catalogo/libros/buscar/", {"q": "inesperado"}).json()["results"]
    assert r[0]["titulo"] == "El hobbit: un viaje inesperado"


def test_autocompletar_tolera_erratas_y_acentos(client):
    Autor.objects.create(nombre="Gabriel García Márquez", slug="garcia-marquez")
    Autor.objects.create(nombre="Frank Herbert", slug="herbert")

    def nombres(q):
        r = client.get("/catalogo/autores/autocompletar/", {"q": q}).json()["results"]
        return [a["nombre"] for a in r]

    assert nombres("herbet") == ["Frank Herbert"]  # errata
    assert nombres("garcia") == ["Gabriel García Márquez"]  # sin acento
    assert nombres("marqes") == ["Gabriel García Márquez"]  # sin acento y con errata
    assert nombres("x") == []


def test_reservas_solapadas_de_la_misma_sala():
    sala, otra = Sala.objects.create(nombre="Estudio 1"), Sala.objects.create(nombre="Estudio 2")
    socio = Usuario.objects.create_user("ana@example.com")
    t = datetime(2026, 11, 3, 10, tzinfo=ZoneInfo("Europe/Madrid"))
    ReservaSala.objects.create(sala=sala, socio=socio, periodo=(t, t + timedelta(hours=2)))
    # otra sala a la misma hora, o la misma sala justo después: sin problema
    ReservaSala.objects.create(sala=otra, socio=socio, periodo=(t, t + timedelta(hours=2)))
    ReservaSala.objects.create(
        sala=sala, socio=socio, periodo=(t + timedelta(hours=2), t + timedelta(hours=3))
    )
    solapada = ReservaSala(
        sala=sala, socio=socio, periodo=(t + timedelta(hours=1), t + timedelta(hours=4))
    )
    with pytest.raises(ValidationError, match="La sala ya está reservada"):
        solapada.full_clean()  # lo que haría un formulario o el admin
    with pytest.raises(IntegrityError, match="sin_solapamiento_por_sala"), transaction.atomic():
        solapada.save()  # y la BD, aunque nadie valide
```

```text
$ uv run pytest catalogo/tests/test_postgresql.py -q
4 passed
```

Fíjate en la reserva de 12:00 a 13:00 justo después de otra de 10:00 a 12:00: no se solapan, porque los *ranges* de PostgreSQL son por defecto `[inicio, fin)` (el final no está incluido).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cuándo usarías `JSONField` y cuándo columnas normales?
2. ¿Por qué `icontains` no sirve como buscador en una tabla grande?
3. ¿Qué es una `ExclusionConstraint` y qué problema resuelve?
4. ¿Qué aporta la *trigram similarity* frente al *full-text search*?
5. ¿Qué tipo de *index* usarías para un campo `jsonb`?
