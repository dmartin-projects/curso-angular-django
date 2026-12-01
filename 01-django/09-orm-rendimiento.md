# 09 · Performance e integridad del ORM

> **Objetivo:** detectar y eliminar el problema N+1, traer solo lo necesario, insertar y actualizar en lote (*bulk operations*), usar *transactions* correctamente, bloquear filas (*row locks*) para evitar *race conditions*, leer planes de ejecución (*query plans*) y usar el ORM *async*.
>
> **Documentación oficial:** [Database access optimization](https://docs.djangoproject.com/en/6.1/topics/db/optimization/) · [`select_related`](https://docs.djangoproject.com/en/6.1/ref/models/querysets/#select-related) · [`prefetch_related`](https://docs.djangoproject.com/en/6.1/ref/models/querysets/#prefetch-related) · [Fetch modes](https://docs.djangoproject.com/en/6.1/topics/db/fetch-modes/) · [Transactions](https://docs.djangoproject.com/en/6.1/topics/db/transactions/) · [Async queries](https://docs.djangoproject.com/en/6.1/topics/async/#queries-the-orm)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 07: el resto de este módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El mostrador de la biblioteca. Una pantalla lista los préstamos del día con el título del libro y el email del socio, y un botón "Prestar" crea un préstamo y marca el ejemplar como prestado. En desarrollo va perfecto. En producción aparecen dos tipos de problemas:

**Lentitud (*performance*).**

1. **El listado tarda segundos.** Por cada préstamo, `p.libro.titulo` y `p.socio.email` lanzan una *query* cada uno: 50 préstamos, 101 *queries*. Es el **problema N+1**, y no da ningún error: solo va lento, y más cuantas más filas.
2. **Importar 10.000 ejemplares tarda minutos**, porque cada `create()` es un `INSERT` y un viaje a la base de datos.

**Integridad.**

3. **Dos bibliotecarios prestan el mismo ejemplar a la vez.** Los dos leen "disponible" y los dos crean el préstamo: una *race condition*.
4. **Algo falla a mitad.** Se crea el préstamo, pero el `save()` del ejemplar lanza una excepción: queda un préstamo de un ejemplar "disponible".
5. **El email llega antes que los datos.** El *worker* de Celery recibe "envía la confirmación del préstamo 42" y el préstamo 42 aún no existe (o no existirá nunca, porque hubo `ROLLBACK`).

Cada problema tiene su pieza: `select_related`/`prefetch_related` (y los *fetch modes*) para el N+1, `bulk_create`/`update()` para el lote, `select_for_update` (o una *constraint*) para la *race condition*, `transaction.atomic` para el "todo o nada" y `on_commit` para el email.

### La idea en una imagen: N+1 y sus dos arreglos

![N+1 frente a select_related y prefetch_related](img/09-n-mas-1.svg)

- Las relaciones son ***lazy***: `p.libro` no está cargado hasta que lo tocas, y tocarlo es una *query*. En un bucle, **una por fila**.
- **`select_related`** es para relaciones **a uno** (`ForeignKey`, `OneToOneField`): un `JOIN` y todo llega en la misma fila.
- **`prefetch_related`** es para relaciones **a muchos** (M2M, *reverse* FK): una *query* más por relación, con `WHERE … IN (…)`, y Django reparte los resultados en Python.
- Lo que importa no es cuántas *queries* hagas, sino que **el número no crezca con N**. Eso es lo que comprueban los tests con `assertNumQueries`.

| | `select_related` | `prefetch_related` |
|---|---|---|
| Relaciones | A uno: `ForeignKey`, `OneToOneField` | A muchos: `ManyToManyField`, *reverse* FK (`libro.prestamos`) |
| SQL | Un `JOIN` en la misma *query* | Una *query* extra por relación (`IN (…)`) |
| Une los datos | La base de datos | Python |
| Cuidado con | `JOIN`s de muchas tablas anchas | Filtrar después (`.filter()`) ignora el *prefetch*: usa `Prefetch(…)` |

Piénsalo como **ir al súper**. N+1 es salir de casa con la lista, comprar la leche, volver, mirar la lista, salir a por el pan… `select_related` es coger cada producto con lo que va pegado (el cartón de huevos con sus huevos); `prefetch_related`, ir una vez a la frutería con la lista entera de la fruta.

La segunda mitad del módulo es **integridad**: que dos *requests* a la vez, o un error a mitad, no dejen datos imposibles.

![atomic, select_for_update y on_commit con dos requests concurrentes](img/09-transaccion-lock.svg)

- **`transaction.atomic`** convierte varias operaciones en una ***transaction***: o se confirman todas (`COMMIT`) o ninguna (`ROLLBACK`).
- **`select_for_update()`** (`SELECT … FOR UPDATE`) **bloquea la fila** (un *lock*) hasta el final de la *transaction*: la segunda *request* espera y luego lee el valor ya actualizado. Solo funciona dentro de `atomic`.
- **`transaction.on_commit(f)`** ejecuta `f` **solo si** la *transaction* se confirma, y después del `COMMIT`. Es el sitio para encolar tareas de Celery y enviar emails.

### Pruébalo: contar las *queries* y deshacer una *transaction*

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/09-rendimiento/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `nmas1.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/09-rendimiento && cd ~/cursos/labs/09-rendimiento
# crea nmas1.py con el código de abajo
uv run --with "django==6.1.*" python nmas1.py
```

```python
# nmas1.py — Django en un solo archivo, SQLite en memoria
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["__main__.Biblio"])
django.setup()
from django.core.exceptions import FieldFetchBlocked
from django.db import connection, models, transaction
from django.test.utils import CaptureQueriesContext

class Libro(models.Model):
    titulo = models.CharField(max_length=100)

class Prestamo(models.Model):
    libro = models.ForeignKey(Libro, on_delete=models.CASCADE, related_name="prestamos")

with connection.schema_editor() as editor:
    editor.create_model(Libro)
    editor.create_model(Prestamo)
for i in range(10):                                        # 10 libros × 3 préstamos
    libro = Libro.objects.create(titulo=f"Libro {i}")
    Prestamo.objects.bulk_create([Prestamo(libro=libro) for _ in range(3)])

def medir(nombre, recorrido):
    with CaptureQueriesContext(connection) as q:
        recorrido()
    print(f"{nombre:<34} {len(q):>2} queries")

medir("préstamos → p.libro (a uno)", lambda: [p.libro.titulo for p in Prestamo.objects.all()])
medir("  + select_related('libro')", lambda: [p.libro.titulo for p in Prestamo.objects.select_related("libro")])
medir("libros → l.prestamos (a muchos)", lambda: [len(l.prestamos.all()) for l in Libro.objects.all()])
medir("  + prefetch_related('prestamos')", lambda: [len(l.prestamos.all()) for l in Libro.objects.prefetch_related("prestamos")])
try:
    [p.libro for p in Prestamo.objects.fetch_mode(models.FETCH_RAISE)]
except FieldFetchBlocked as e:
    print("FETCH_RAISE:", e)

try:
    with transaction.atomic():                             # todo o nada
        Prestamo.objects.create(libro=libro)
        raise RuntimeError("falla el paso 2")
except RuntimeError:
    pass
print("préstamos tras el ROLLBACK:", Prestamo.objects.count())
```

```text
préstamos → p.libro (a uno)        31 queries
  + select_related('libro')         1 queries
libros → l.prestamos (a muchos)    11 queries
  + prefetch_related('prestamos')   2 queries
FETCH_RAISE: Fetching of Prestamo.libro blocked.
préstamos tras el ROLLBACK: 30
```

Lo que tienes que ver:

- **El código del bucle es idéntico** en cada pareja de líneas. Lo único que cambia es el `QuerySet` de partida: el N+1 no se arregla en el bucle, sino en la *query*.
- **`FETCH_RAISE`** (nuevo en Django 6.1) convierte el N+1 silencioso en una excepción. En tests y en desarrollo te avisa en cuanto alguien olvida un `select_related`.
- Juega con ello: quita la línea `with transaction.atomic():` (y saca de ella las dos de dentro). Ahora sale **31**: el `create()` ya se había confirmado (*autocommit*) cuando llegó el error.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `select_related` | Relaciones a uno en la misma *query* (`JOIN`) | N+1: una *query* por fila al tocar `p.socio` |
| `prefetch_related` / `Prefetch` | Relaciones a muchos en una *query* más (`IN`) | N+1 con M2M y *reverse* FK; con `.filter()` encima, el *prefetch* se ignora |
| *Fetch modes* (`FETCH_RAISE`, `FETCH_PEERS`) | Detectar (o amortiguar) las cargas *lazy* | El N+1 vuelve sin que nadie se entere |
| `only()` / `defer()` / `values()` | No traer columnas pesadas que no usas | `TextField`/`JSONField` enormes viajando para nada |
| `bulk_create` / `bulk_update` / `update()` | Miles de filas en pocos `INSERT`/`UPDATE` | Una *query* por fila. Ojo: **no** llaman a `save()` ni emiten *signals* |
| `transaction.atomic` | Todo o nada | Datos a medias tras un error |
| `select_for_update` | Leer-comprobar-escribir sin que otro se cuele | Dos préstamos del mismo ejemplar |
| `transaction.on_commit` | Efectos externos (Celery, email) solo tras el `COMMIT` | Tareas que no encuentran el objeto o emails de cosas que no pasaron |
| `explain()` | Ver si la *query* usa un *index* | Adivinar por qué va lenta |

### Dónde lo verás en Gastos

- **`finanzas/api/views.py`** (módulo 73): el `get_queryset()` del listado de movimientos usa `con_detalle()` (un `select_related` de cuenta, categoría y comercio), y `finanzas/tests/test_api.py` lo protege con `test_listado_consultas_constantes` (`django_assert_num_queries`).
- **`hogares/services.py`** (módulo 71): `aceptar_invitacion()` es `@transaction.atomic` + `select_for_update()` para que la misma invitación no se acepte dos veces; `cambiar_rol()` bloquea los administradores para que un hogar nunca se quede sin ninguno; `invitar()` encola el email con `on_commit`.
- **`informes/services.py`** (módulo 78): al regenerar un informe, `select_for_update()` sobre el informe y tres `on_commit` (borrar el PDF anterior, avisar, enviar por email) que solo se ejecutan si todo ha ido bien.
- **`notificaciones/services.py`** (módulo 76): `bulk_create` de las notificaciones de todos los miembros de un hogar en un solo `INSERT`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Una <i>view</i> lista 20 préstamos con el título del libro (<code>p.ejemplar.libro</code>, FK) y sus autores (<code>libro.autores</code>, M2M). ¿Qué pones en el <code>QuerySet</code>? ¿Cuántas <i>queries</i> esperas?</summary>

`Prestamo.objects.select_related("ejemplar__libro").prefetch_related("ejemplar__libro__autores")`: **2 *queries*** (préstamos con `JOIN` a ejemplar y libro, y autores con `IN`), sean 20 préstamos o 2.000. Sin nada serían 1 + 20 (ejemplares) + 20 (libros) + 20 (autores) = 61.
</details>

<details>
<summary>2. Haces <code>prefetch_related("autores")</code> y en el bucle escribes <code>libro.autores.filter(activo=True)</code>. ¿Qué pasa?</summary>

Vuelve el N+1: `.filter()` crea una *query* nueva e ignora lo precargado. Filtra en el *prefetch*: `Prefetch("autores", queryset=Autor.objects.filter(activo=True), to_attr="autores_activos")`.
</details>

<details>
<summary>3. Entrevista: "Dentro de un <code>atomic</code> encolas una tarea de Celery que lee el objeto que acabas de crear. A veces falla con <code>DoesNotExist</code>. ¿Por qué?"</summary>

El *worker* es más rápido que tu `COMMIT`: lee la base de datos cuando la fila aún no es visible para otras conexiones. Encola dentro de `transaction.on_commit(lambda: tarea.delay(obj.pk))`; así además no se encola nada si hay `ROLLBACK`.
</details>

<details>
<summary>4. Para "prestar si está disponible", ¿<code>select_for_update</code> o un <code>update()</code> condicional?</summary>

Si basta con cambiar el estado, el `update()` condicional es más simple y no bloquea: `Ejemplar.objects.filter(pk=id, estado="disponible").update(estado="prestado")` devuelve 0 si otro llegó antes. `select_for_update` cuando tienes que leer, decidir con lógica de Python y escribir varias cosas. Y si la regla se puede expresar como *constraint* en la base de datos, ponla también: es la última defensa (§8).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: el N+1 y cómo detectarlo (§1), `select_related` (§2), `prefetch_related` y `Prefetch` (§3), *fetch modes* (§4), traer solo lo necesario (§5), operaciones en lote (§6), *transactions* y `on_commit` (§7), *race conditions* y `select_for_update` (§8), planes de ejecución (§9), conexiones (§10) y el ORM *async* (§11). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. El problema N+1

```python
prestamos = Prestamo.objects.all()[:50]          # 1 consulta
for p in prestamos:
    print(p.socio.email, p.ejemplar.libro.titulo)
    # cada p.socio → 1 consulta; cada p.ejemplar → 1; cada .libro → 1
# Total: 1 + 50 × 3 = 151 consultas
```

> En la biblioteca no lo verás tal cual: desde el módulo 08, `Prestamo.objects` ya trae ejemplar, libro y socio (el `PrestamoManager` hace `select_related`), y el bucle da **1** *query*. Para ver las 151, quita ese `select_related` con `Prestamo.objects.select_related(None)[:50]`.

Pasa porque las relaciones son ***lazy***: `p.socio` es un *descriptor* (un atributo que ejecuta código al leerlo; `00-preparacion/01-python-para-django.md`, §5) que lanza la *query* la primera vez: cada acceso a una relación no cargada lanza una *query*. Es el problema de *performance* más común en Django, y en una API con *nested serializers* (módulo 39) es muy fácil provocarlo sin darte cuenta.

### Cómo detectarlo

- `connection.queries` con `DEBUG=True` (módulo 07).
- **django-debug-toolbar** o **django-silk** (módulo 30): muestran cada *query* y las duplicadas.
- En tests: `self.assertNumQueries(3)` (módulo 31). Es la mejor protección contra regresiones.
- **Desde Django 6.1, `FETCH_RAISE`** (sección 4): convierte cada carga *lazy* en una *exception*.

---

## 2. `select_related`: JOIN para relaciones "a uno"

Para `ForeignKey` y `OneToOneField` (en cualquier dirección "a uno"). Hace **un JOIN** y trae todo en la misma *query*.

```python
Prestamo.objects.select_related("socio", "ejemplar__libro")[:50]   # 1 consulta
```

> 📝 En Django 6.1, `select_related()` **sin argumentos** está *deprecated*: nombra siempre los campos.

## 3. `prefetch_related`: *queries* separadas para relaciones "a muchos"

Para `ManyToMany` y *reverse relations* de FK (`autor.libros`). Hace **una *query* adicional por relación** y une los resultados en Python.

```python
libros = Libro.objects.prefetch_related("autores", "generos")[:50]
# 3 consultas: libros, autores (WHERE libro_id IN (...)), géneros (IN (...))
for libro in libros:
    [a.nombre for a in libro.autores.all()]       # sin consultas extra
```

> ⚠️ Si después **filtras** la relación (`l.autores.filter(...)`), Django ignora el *prefetch* y lanza otra *query*. Para eso existe `Prefetch`.

### `Prefetch`: controlar la *query* del *prefetch*

```python
from django.db.models import Prefetch

socios = Usuario.objects.prefetch_related(
    Prefetch(
        "prestamos",
        queryset=Prestamo.objects.filter(estado="activo").select_related("ejemplar__libro"),
        to_attr="prestamos_activos",        # lista aparte: sin to_attr, s.prestamos.all() solo traería los activos
    )
)
for s in socios:
    for p in s.prestamos_activos:           # lista ya filtrada, sin consultas
        print(p.ejemplar.libro.titulo)
```

Combinar ambos es lo habitual: `select_related` para lo "a uno" y `prefetch_related` (con `Prefetch` si hace falta filtrar u optimizar a su vez) para lo "a muchos".

---

## 4. *Fetch modes* (Django 6.1)

Django 6.1 añade **modos de carga** (*fetch modes*) para los campos y relaciones que no has pedido explícitamente:

```python
from django.db import models

# FETCH_ONE (por defecto): el comportamiento de siempre, una consulta por objeto
# FETCH_PEERS: al acceder a la relación de UN objeto, la carga para TODOS los del mismo queryset
for e in Ejemplar.objects.fetch_mode(models.FETCH_PEERS):
    e.libro.titulo        # 2 consultas en total, como un prefetch automático

# FETCH_RAISE: lanza FieldFetchBlocked si algo se carga de forma perezosa
for e in Ejemplar.objects.fetch_mode(models.FETCH_RAISE):
    e.libro.titulo        # 💥 FieldFetchBlocked → te obliga a poner select_related
```

> 🔎 Comprobado en Django 6.1: recorrer 4 ejemplares accediendo a `e.libro` hace 5 *queries* con `FETCH_ONE` y 2 con `FETCH_PEERS`.

> 🔎 **El modo no se hereda en los *prefetch*.** `Usuario.objects.fetch_mode(FETCH_RAISE).prefetch_related(Prefetch("prestamos", queryset=…))` solo vigila los usuarios: los préstamos precargados se cargan de forma *lazy* sin avisar. Pon `.fetch_mode(FETCH_RAISE)` también en el `queryset` del `Prefetch` (comprobado con la solución del ejercicio).

Cómo usarlos en un proyecto profesional:
- **`FETCH_RAISE` en tests y en desarrollo** sobre las *queries* críticas: detecta N+1 en cuanto aparecen.
- **`FETCH_PEERS`** como red de seguridad en código donde es difícil prever qué relaciones se usarán (por ejemplo, *templates* o *serializers* genéricos).
- Para el código que controlas, `select_related`/`prefetch_related` explícitos siguen siendo lo más claro.

---

## 5. Traer solo lo necesario

```python
Libro.objects.only("id", "titulo")             # solo esas columnas (el resto, perezoso)
Libro.objects.defer("sinopsis")                # todas menos esa
Libro.objects.values("id", "titulo")           # dicts, sin instancias (más rápido)
Libro.objects.values_list("id", flat=True)
```

- `only`/`defer` ayudan con columnas pesadas (`TextField`, `JSONField`) que no vas a usar.
- ⚠️ Si luego accedes a un campo diferido (*deferred*), se hace **una *query* por objeto** (otro N+1). Con `FETCH_RAISE` lo detectas.
- Para listados de solo lectura (exportaciones, informes), `values()` es lo más eficiente.

### `iterator()`: recorrer millones de filas sin cargarlas en memoria

```python
for libro in Libro.objects.order_by("pk").iterator(chunk_size=2000):
    procesar(libro)
```

No guarda la *result cache* del `QuerySet`. Con `prefetch_related` necesita `chunk_size`.

### Contar y comprobar sin traer datos

```python
qs.exists()       # SELECT 1 ... LIMIT 1
qs.count()        # SELECT COUNT(*)
```

---

## 6. Operaciones en lote (*bulk operations*)

### `bulk_create`

```python
Ejemplar.objects.bulk_create(
    [Ejemplar(libro=libro, codigo=f"L{libro.pk}-{i}") for i in range(500)],
    batch_size=1000,
)
```

- Un solo `INSERT` (por lote). En PostgreSQL devuelve los objetos con `pk`.
- **No llama a `save()` ni emite `pre_save`/`post_save`** y no ejecuta `full_clean()`.

*Upsert* (insertar o actualizar si ya existe):

```python
Libro.objects.bulk_create(
    libros_importados,
    update_conflicts=True,          # INSERT … ON CONFLICT (isbn) DO UPDATE SET titulo = …
    unique_fields=["isbn"],         # cómo se detecta que ya existe
    update_fields=["titulo", "paginas", "publicado"],  # qué se sobrescribe
)
# o ignorar los que ya existen:
Libro.objects.bulk_create(libros_importados, ignore_conflicts=True)   # los objetos devueltos no traen pk
```

### `bulk_update` y `update`

```python
for e in ejemplares:
    e.estado = "reparacion"
Ejemplar.objects.bulk_update(ejemplares, ["estado"], batch_size=500)

# Si el valor es el mismo para todos, update() es mucho mejor: un único UPDATE
Ejemplar.objects.filter(libro=libro).update(estado="reparacion")
```

### Borrado masivo

`qs.delete()` carga los objetos para emitir *signals* y resolver `on_delete` en Python. Para borrar muchísimas filas, `DB_CASCADE` (módulo 06) o `qs._raw_delete()` (privado, úsalo sabiendo lo que haces) evitan esa carga.

---

## 7. *Transactions*

Por defecto Django funciona en ***autocommit***: cada *query* se confirma al momento. Para que varias operaciones sean **todo o nada**, usa `atomic`:

```python
from django.db import transaction

@transaction.atomic
def prestar(ejemplar_id: int, socio) -> Prestamo:
    ejemplar = Ejemplar.objects.get(pk=ejemplar_id)
    prestamo = Prestamo.objects.create(ejemplar=ejemplar, socio=socio,
                                       fecha_limite=timezone.now() + Prestamo.DURACION)
    ejemplar.estado = Ejemplar.Estado.PRESTADO
    ejemplar.save(update_fields=["estado"])
    return prestamo
    # Si algo lanza una excepción, se deshace TODO (ROLLBACK)
```

### `atomic` anidado y *savepoints*

Un `atomic` dentro de otro crea un ***savepoint***: un punto intermedio de la *transaction* al que se puede volver sin deshacerla entera.

```python
with transaction.atomic():               # transacción
    crear_socio()
    try:
        with transaction.atomic():       # savepoint
            enviar_a_crm()               # si falla, se deshace solo esta parte
    except ErrorCRM:
        registrar_pendiente()
```

> ⚠️ **No captures *exceptions* de base de datos dentro de un `atomic` y sigas usándolo.** Tras un error de la base de datos, PostgreSQL da la *transaction* por rota y rechaza todo lo que venga después (`current transaction is aborted, commands ignored until end of transaction block`) hasta un `ROLLBACK`. Django se adelanta y no te deja ni intentarlo. Comprobado con la biblioteca:
>
> ```python
> # ❌ el error se captura dentro del mismo atomic
> with transaction.atomic():
>     try:
>         Prestamo.objects.create(...)     # IntegrityError: el ejemplar ya está prestado
>     except IntegrityError:
>         pass
>     Ejemplar.objects.count()
>     # TransactionManagementError: An error occurred in the current transaction.
>     # You can't execute queries until the end of the 'atomic' block.
>
> # ✅ un atomic interno (savepoint) alrededor de lo que puede fallar
> with transaction.atomic():
>     try:
>         with transaction.atomic():
>             Prestamo.objects.create(...)
>     except IntegrityError:
>         raise EjemplarNoDisponible()     # o seguir: la transaction exterior sigue viva
> ```
>
> El `atomic` interno deshace su *savepoint* al salir con la excepción, y la *transaction* exterior queda utilizable.

### `ATOMIC_REQUESTS`

`DATABASES["default"]["ATOMIC_REQUESTS"] = True` envuelve **cada *request*** en una *transaction*. Es cómodo, pero mantiene la *transaction* abierta mientras la *view* hace cualquier cosa (llamadas HTTP, generar PDFs…). En proyectos profesionales se prefiere `atomic` explícito donde hace falta.

### `on_commit`: hacer algo solo si la *transaction* se confirma

```python
@transaction.atomic
def prestar(...):
    prestamo = Prestamo.objects.create(...)
    transaction.on_commit(lambda: enviar_email_confirmacion.delay(prestamo.pk))
    return prestamo
```

**Imprescindible al encolar *tasks* de Celery o enviar notificaciones** (módulo 26): si encolas dentro de la *transaction* y el *worker* es más rápido que el `COMMIT`, la *task* busca un préstamo que aún no existe. Y si la *transaction* hace ROLLBACK, habrías enviado un email de algo que no ha ocurrido.

> 🔗 Las reglas de *transactions* de una API (dónde va el `atomic`, `on_commit`, `select_for_update`, `set_rollback()` en el *exception handler* y el *streaming*) están juntas en una tabla en el módulo 39 §5.

---

## 8. *Race conditions* y `select_for_update`

Dos bibliotecarios prestan el mismo ejemplar a la vez:

```
Petición A: lee ejemplar → estado "disponible"
Petición B: lee ejemplar → estado "disponible"
Petición A: crea préstamo, marca "prestado"
Petición B: crea préstamo, marca "prestado"   ← dos préstamos del mismo ejemplar
```

Tres defensas, de más a menos fuerte:

1. **Una *constraint* en la BD** (`un_prestamo_activo_por_ejemplar`, módulo 06): la segunda inserción falla con `IntegrityError`. Siempre que se pueda expresar como *constraint*, hazlo.
2. ***Conditional updates* atómicos**:
   ```python
   actualizados = Ejemplar.objects.filter(pk=ejemplar_id, estado="disponible").update(estado="prestado")
   if actualizados == 0:
       raise EjemplarNoDisponible()
   ```
3. ***Row lock*** con `select_for_update` (`SELECT ... FOR UPDATE`):
   ```python
   @transaction.atomic
   def prestar(ejemplar_id, socio):
       # se bloquea el ejemplar, no el préstamo: el préstamo aún no existe y no se puede bloquear.
       # Se bloquea la fila "padre" que las dos peticiones leen antes de decidir
       ejemplar = Ejemplar.objects.select_for_update().get(pk=ejemplar_id)  # B espera aquí a que A termine
       if ejemplar.estado != Ejemplar.Estado.DISPONIBLE:
           raise EjemplarNoDisponible()
       ...
   ```

No se excluyen. La *constraint* se pone siempre: es la última defensa, la que salta aunque alguien se salte tu código. Encima eliges la 2 si basta con cambiar un campo con una condición, o la 3 si hay que leer, decidir en Python y escribir en varias tablas (como `prestar`, que crea el préstamo y cambia el ejemplar).

Opciones de `select_for_update`:

| Opción | Efecto |
|---|---|
| `nowait=True` | Si la fila está bloqueada, error inmediato en vez de esperar |
| `skip_locked=True` | Salta las filas bloqueadas (ideal para *job queues*: varios *workers* cogiendo *tasks*) |
| `of=("self",)` | Bloquea solo las tablas indicadas cuando hay JOINs |
| `no_key=True` | *Lock* más débil (`FOR NO KEY UPDATE`): no bloquea inserciones que referencian la fila |

> Solo funciona **dentro de una *transaction***. Fuera de `atomic` lanza `TransactionManagementError`.

Estas tres defensas valen cuando la lectura y la escritura ocurren en la **misma *request***. Hay otra carrera más lenta: dos personas abren el mismo libro en un formulario, la primera guarda, la segunda guarda después con lo que cargó antes y **pisa** el cambio de la primera (*lost update*). Bloquear la fila mientras alguien edita no sirve (puede tener el formulario abierto diez minutos). La salida es el **bloqueo optimista** (*optimistic locking*): un campo `version` que sube con cada guardado (`F("version") + 1`) y, al guardar, la comprobación de que sigue siendo la versión que se leyó, en un solo paso:

```python
actualizados = Libro.objects.filter(pk=libro_id, version=version_leida).update(
    titulo=nuevo_titulo, version=F("version") + 1
)
if actualizados == 0:
    raise VersionCambiada()  # alguien lo cambió entretanto: avisar, no pisar
```

Es el *conditional update* del punto 2 con la versión como condición. En una API, la versión viaja en la ETag y en la cabecera `If-Match`, y la respuesta al conflicto es un 412: lo construye el módulo 39 (§13).

---

## 9. Leer un plan de ejecución (*query plan*)

```python
# select_related(None) quita los JOIN que añade el PrestamoManager (módulo 08): así el plan es corto
qs = Prestamo.objects.select_related(None).filter(estado="activo", fecha_limite__lt=timezone.now())
print(qs.explain(analyze=True))
```

Con 20.000 préstamos, 2.000 activos y 51 vencidos (salida real):

```
Sort  (cost=10.56..10.69 rows=50 width=72) (actual time=0.031..0.033 rows=51 loops=1)
  Sort Key: fecha_inicio DESC
  Sort Method: quicksort  Memory: 29kB
  ->  Index Scan using prestamo_activo_limite on prestamos_prestamo  (cost=0.28..9.15 rows=50 width=72) (actual time=0.007..0.020 rows=51 loops=1)
        Index Cond: (fecha_limite < '2026-11-15 15:04:57.645136+00'::timestamp with time zone)
Planning Time: 0.235 ms
Execution Time: 0.047 ms
```

Se lee de dentro afuera: primero el `Index Scan`, luego el `Sort` (el `ordering = ["-fecha_inicio"]` del *model*). Cada línea tiene dos paréntesis:

- `cost=0.28..9.15`: la estimación del planificador, en unidades internas (lo que tarda en dar la primera fila..la última). Solo sirve para comparar planes entre sí.
- `rows=50` es lo que **estimó**; `actual … rows=51`, lo que **salió de verdad**. Si difieren mucho (50 frente a 50.000), las estadísticas están viejas: el comando `ANALYZE prestamos_prestamo` las recalcula. No confundirlo con `EXPLAIN ANALYZE`, que es lo que hace `explain(analyze=True)`: ejecutar la *query* de verdad y medirla.
- `Index Cond`: la condición que resuelve el *index*. Si en su lugar ves `Filter` y `Rows Removed by Filter: 1900`, PostgreSQL ha leído esas filas y las ha tirado: el *index* no cubre esa condición.

Qué buscar:

- **Seq Scan** en una tabla grande con un filtro selectivo (que deja pasar pocas filas) → probablemente falta un *index*.
- **Index Scan / Index Only Scan** → usa *index*.
- **Con pocas filas verás `Seq Scan` aunque el *index* exista**: leer entera una tabla pequeña es más barato. Pruébalo con miles de filas (el `bulk_create` del ejercicio 4). Y con datos de prueba poco realistas el planificador puede elegir otro *index*: el de arriba sale con fechas que crecen con el orden de inserción, como en la vida real; con fechas al azar, PostgreSQL prefirió recorrer `un_prestamo_activo_por_ejemplar` y filtrar.

*Indexes*: crea los que tus *queries* necesitan (filtros, `ORDER BY`, JOINs frecuentes), no "por si acaso": cada *index* ralentiza las escrituras.

---

## 10. Conexiones a la base de datos

Abrir una conexión con PostgreSQL cuesta milisegundos y memoria en el servidor, y PostgreSQL admite un número limitado (`max_connections`, 100 por defecto). Hay cuatro formas de gestionarlas:

| Opción | Qué hace | Cuándo |
|---|---|---|
| Nada (`CONN_MAX_AGE = 0`, el valor de Django) | Abre y cierra una conexión por *request* | Desarrollo |
| `CONN_MAX_AGE` + `CONN_HEALTH_CHECKS` (módulo 01) | Cada proceso, o cada hilo, conserva su conexión entre *requests* | WSGI con pocos *workers* (procesos de un hilo) |
| ***Connection pool* de psycopg 3** (desde Django 5.1) | Un grupo de N conexiones que comparten los hilos de **un** proceso | ASGI (módulo 24), donde cada *request* síncrona corre en un hilo distinto |
| PgBouncer | Un *pooler* (un programa aparte) delante de PostgreSQL, compartido por **todos** los procesos | Muchos procesos o muchas máquinas |

`CONN_HEALTH_CHECKS = True` va siempre con `CONN_MAX_AGE`: si PostgreSQL cerró la conexión (un reinicio, un *failover* a otra máquina, un *proxy* que corta las inactivas), Django lo detecta al empezar la *request* y abre otra; sin ello, la primera *request* de cada proceso falla con `OperationalError`. Cuesta una comprobación (`SELECT 1`) al reutilizar una conexión.

El *pool*:

```python
DATABASES["default"]["OPTIONS"] = {"pool": {"min_size": 2, "max_size": 10}}
# requiere: uv add "psycopg[binary,pool]"  y  CONN_MAX_AGE = 0
```

Con ASGI, *pool* y no `CONN_MAX_AGE`: con `CONN_MAX_AGE`, cada hilo se quedaría su propia conexión y PostgreSQL se quedaría sin plazas.

> 📝 En Gastos se mide en el módulo 83 (sin *pool*, un 20 % de errores con 8 clientes simultáneos). El `prod.py` del módulo 67 activa el *pool* solo en la web (`DB_POOL_MAX`): los *workers* de Celery son de un hilo, y un *pool* no convive bien con `fork()` (la forma en que Celery crea sus procesos copiando el padre, conexiones abiertas incluidas).

---

## 11. ORM *async*

En *views* `async` (módulo 24) no puedes llamar al ORM síncrono directamente: una *query* síncrona bloquearía el *event loop* (y con él todas las demás *requests*), así que Django lanza `SynchronousOnlyOperation`. Hay versiones `a…` de los métodos que consultan:

```python
libro = await Libro.objects.aget(pk=1)
n = await Libro.objects.filter(publicado__year=2020).acount()
existe = await Libro.objects.filter(isbn=isbn).aexists()
autor = await Autor.objects.acreate(nombre="X", slug="x")
await libro.asave()
await libro.adelete()

async for libro in Libro.objects.filter(publicado__year__gte=2020):
    ...

ejemplares = [e async for e in Ejemplar.objects.select_related("libro").filter(libro_id=1)]
```

> ⚠️ Acceder a una relación no cargada en código `async` (`libro.autores.all()` sin prefetch, `prestamo.socio`) lanza `SynchronousOnlyOperation`. Carga todo con `select_related`/`prefetch_related` antes. Las *transactions* (`atomic`) aún no tienen versión *async*: envuélvelas en `sync_to_async`.

---

## ❌ Errores típicos

- Bucles que acceden a relaciones sin `select_related`/`prefetch_related`.
- Filtrar una relación precargada (`obj.rel.filter()`) y perder el *prefetch*.
- `only()` y luego acceder a campos *deferred*.
- `bulk_create` esperando que se ejecuten `save()` o *signals*.
- Encolar *tasks* o enviar emails dentro de una *transaction* sin `on_commit`.
- "Leer, comprobar y escribir" sin *lock* ni *constraint*.
- *Indexes* en todas las columnas "por si acaso".

---

## 🏋️ Ejercicio

1. Escribe una función `informe_socios()` que, para cada socio, devuelva su email, sus préstamos activos (título del libro y fecha límite) y el total de multas pendientes. Mide las *queries* con `connection.queries` antes y después de optimizar. Objetivo: un número **constante** de *queries*, independientemente del número de socios.
2. Repite el recorrido con `fetch_mode(models.FETCH_RAISE)` para demostrar que no queda ninguna carga *lazy*.
3. Implementa `prestar(ejemplar_id, socio)` en `prestamos/services.py` con `atomic`, `select_for_update` y `on_commit` (que de momento solo haga `print`).
4. Importa 10.000 ejemplares con `bulk_create` y compara el tiempo con un bucle de `create()`.

<details>
<summary>Solución</summary>

**1 y 3.**

```python
# prestamos/services.py
from django.db import transaction
from django.db.models import DecimalField, Prefetch, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from catalogo.models import Ejemplar
from usuarios.models import Usuario

from .models import Prestamo


class EjemplarNoDisponible(Exception):
    pass


def informe_socios():
    socios = Usuario.objects.annotate(
        multas_pendientes=Coalesce(
            Sum("prestamos__multa__total", filter=Q(prestamos__multa__pagada=False)),
            Value(0),
            output_field=DecimalField(),
        ),
    ).prefetch_related(
        Prefetch(
            "prestamos",
            queryset=Prestamo.objects.filter(estado="activo").select_related("ejemplar__libro"),
            to_attr="activos",
        )
    )
    return [
        {
            "socio": s.email,
            "activos": [(p.ejemplar.libro.titulo, p.fecha_limite) for p in s.activos],
            "multas_pendientes": s.multas_pendientes,
        }
        for s in socios
    ]  # 2 consultas, tengas 10 o 10.000 socios


@transaction.atomic
def prestar(ejemplar_id: int, socio) -> Prestamo:
    ejemplar = Ejemplar.objects.select_for_update().get(pk=ejemplar_id)
    if ejemplar.estado != Ejemplar.Estado.DISPONIBLE:
        raise EjemplarNoDisponible(f"El ejemplar {ejemplar.codigo} no está disponible")

    prestamo = Prestamo.objects.create(
        ejemplar=ejemplar,
        socio=socio,
        fecha_limite=timezone.now() + Prestamo.DURACION,
    )
    ejemplar.estado = Ejemplar.Estado.PRESTADO
    ejemplar.save(update_fields=["estado"])

    transaction.on_commit(lambda: print(f"Préstamo {prestamo.pk} confirmado"))
    return prestamo
```

`prestar` usa la defensa 3 (§8), y la *constraint* `un_prestamo_activo_por_ejemplar` del módulo 06 debajo, porque lee el ejemplar, decide en Python y escribe en dos tablas: un *conditional update* no cubriría el `create` del préstamo.

**2.** El *mismo* recorrido con `FETCH_RAISE` en las dos *queries* (la de socios y la del `Prefetch`). Si alguien quita el `select_related`, el primer acceso *lazy* lanza `FieldFetchBlocked: Fetching of Prestamo.ejemplar blocked.` Es lo que comprueba el test de abajo.

**4.** En la máquina en la que se probó: `10.000 create(): 4.47 s · 10.000 en bulk_create: 0.43 s`. Diez veces más rápido: un `INSERT` por cada 2.000 filas en lugar de uno por fila (y una ida y vuelta a PostgreSQL por cada uno).

Todo, con tests:

```python
# prestamos/tests/test_rendimiento.py
"""Ejercicio del módulo 09."""

import time
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import FieldFetchBlocked
from django.db import connection, models
from django.db.models import Prefetch
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Multa, Prestamo
from prestamos.services import EjemplarNoDisponible, informe_socios, prestar
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


def crear_socios(n):
    libro = Libro.objects.create(titulo=f"Libro {n}", isbn=f"97884{n:08d}")
    for i in range(n):
        socio = Usuario.objects.create_user(f"s{n}-{i}@example.com")
        for j in range(2):
            e = Ejemplar.objects.create(libro=libro, codigo=f"{n}-{i}-{j}")
            p = Prestamo.objects.create(
                ejemplar=e, socio=socio, fecha_limite=timezone.now() + timedelta(days=5)
            )
        Multa.objects.create(prestamo=p, importe_base=Decimal("1.50"), recargo=Decimal("0.50"))


def test_informe_con_consultas_constantes():
    crear_socios(3)
    with CaptureQueriesContext(connection) as pocos:
        informe = informe_socios()
    assert len(informe) == 3 and informe[0]["multas_pendientes"] == Decimal("2.00")
    assert len(informe[0]["activos"]) == 2
    crear_socios(30)
    with CaptureQueriesContext(connection) as muchos:
        assert len(informe_socios()) == 33
    assert len(pocos) == len(muchos) == 2


def test_la_version_ingenua_hace_n_mas_1():
    crear_socios(10)
    with CaptureQueriesContext(connection) as consultas:
        for s in Usuario.objects.all():
            for p in s.prestamos.filter(estado="activo"):
                p.ejemplar.libro.titulo  # noqa: B018
    assert len(consultas) == 1 + 10  # el manager de Prestamo ya trae ejemplar y libro: "solo" 1 + N


def test_fetch_raise_no_encuentra_cargas_perezosas():
    crear_socios(3)
    raise_ = models.FETCH_RAISE
    # el modo NO se hereda en los prefetch: hay que ponerlo también en la consulta interna
    socios = Usuario.objects.fetch_mode(raise_).prefetch_related(
        Prefetch(
            "prestamos",
            queryset=Prestamo.objects.filter(estado="activo")
            .select_related("ejemplar__libro")
            .fetch_mode(raise_),
            to_attr="activos",
        )
    )
    for s in socios:
        for p in s.activos:
            assert p.ejemplar.libro.titulo

    # sin el select_related, salta en el primer acceso perezoso
    sin = Usuario.objects.fetch_mode(raise_).prefetch_related(
        Prefetch(
            "prestamos",
            # select_related(None) quita el select_related que pone el PrestamoManager
            queryset=Prestamo.objects.select_related(None).fetch_mode(raise_),
            to_attr="activos",
        )
    )
    with pytest.raises(FieldFetchBlocked, match="Fetching of Prestamo.ejemplar blocked"):
        for s in sin:
            for p in s.activos:
                p.ejemplar  # noqa: B018


def test_prestar(django_capture_on_commit_callbacks, capsys):
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ejemplar = Ejemplar.objects.create(libro=libro, codigo="D1")
    socio = Usuario.objects.create_user("ana@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = prestar(ejemplar.pk, socio)
    assert f"Préstamo {prestamo.pk} confirmado" in capsys.readouterr().out
    ejemplar.refresh_from_db()
    assert ejemplar.estado == Ejemplar.Estado.PRESTADO
    with pytest.raises(EjemplarNoDisponible):
        prestar(ejemplar.pk, socio)


def test_bulk_create_frente_a_create():
    """No es un test de rendimiento fiable (depende de la máquina): imprime los tiempos para compararlos."""
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    inicio = time.perf_counter()
    for i in range(10_000):
        Ejemplar.objects.create(libro=libro, codigo=f"C-{i}")
    uno_a_uno = time.perf_counter() - inicio
    inicio = time.perf_counter()
    Ejemplar.objects.bulk_create(
        [Ejemplar(libro=libro, codigo=f"B-{i}") for i in range(10_000)], batch_size=2000
    )
    en_lote = time.perf_counter() - inicio
    print(f"\n10.000 create(): {uno_a_uno:.2f} s · 10.000 en bulk_create: {en_lote:.2f} s")
    assert Ejemplar.objects.count() == 20_000
```

```text
$ uv run pytest prestamos/tests/test_rendimiento.py -q -s
10.000 create(): 4.47 s · 10.000 en bulk_create: 0.43 s
5 passed
```

- `test_informe_con_consultas_constantes` es la forma profesional de "medir antes y después": con 3 socios y con 33, **2 *queries***. Si alguien rompe la optimización, el test falla.
- `test_la_version_ingenua_hace_n_mas_1`: el bucle obvio hace 1 + N *queries* (aquí "solo" 1 + N y no 1 + 3N porque el `PrestamoManager` del módulo 08 ya hace `select_related` del ejemplar, el libro y el socio).
- `django_capture_on_commit_callbacks(execute=True)` ejecuta los `on_commit` al salir del bloque: en un test, la *transaction* nunca se confirma y sin esto el `print` no se vería (módulo 31).
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué es el problema N+1 y cómo lo detectas y lo solucionas?
2. ¿Diferencia entre `select_related` y `prefetch_related`?
3. ¿Qué aportan los *fetch modes* de Django 6.1?
4. ¿Qué no hace `bulk_create` que sí hace `save()`?
5. ¿Para qué sirve `transaction.on_commit`? Pon un ejemplo con Celery.
6. ¿Cómo evitas que dos *requests* presten el mismo ejemplar?
7. ¿Qué hace `skip_locked` y en qué caso lo usarías?
