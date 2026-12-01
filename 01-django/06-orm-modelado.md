# 06 · Modelado con el ORM (*data modeling*)

> **Objetivo:** modelar datos como en un proyecto profesional: *field types* y sus opciones, *relationships* (incluida M2M, *many-to-many*, con *through model*), `choices`, `Meta`, *indexes* y *constraints*, `GeneratedField`, `db_default`, *composite primary keys*, los tres tipos de *model inheritance* y *custom fields*. Al terminar tendrás los *models* definitivos de la biblioteca.
>
> **Documentación oficial:** [Models](https://docs.djangoproject.com/en/6.1/topics/db/models/) · [Model field reference](https://docs.djangoproject.com/en/6.1/ref/models/fields/) · [Opciones `Meta`](https://docs.djangoproject.com/en/6.1/ref/models/options/) · [Constraints](https://docs.djangoproject.com/en/6.1/ref/models/constraints/) · [Indexes](https://docs.djangoproject.com/en/6.1/ref/models/indexes/) · [Composite primary keys](https://docs.djangoproject.com/en/6.1/topics/composite-primary-key/) · [Custom model fields](https://docs.djangoproject.com/en/6.1/howto/custom-model-fields/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está la idea que separa un *model* "que funciona" de uno que protege tus datos. El resto del módulo es cada opción en detalle.

### El problema, con un ejemplo que ya conoces

La biblioteca presta ejemplares. Tu primer *model* de préstamo funciona en la demo, pero en producción pasa esto:

1. **El mismo ejemplar, prestado dos veces.** Tu *view* comprueba "¿tiene un préstamo activo?" y, si no, lo crea. Dos bibliotecarios pulsan "Prestar" a la vez: las dos comprobaciones dicen "no" y se crean los dos préstamos. Es una ***race condition***, y ningún `if` en Python la evita.
2. **Borras un socio y desaparece su historial**, porque la `ForeignKey` tenía `on_delete=CASCADE`. O al revés: no puedes borrar nada y no sabes por qué.
3. **"Sin dato" de dos maneras.** Unas filas tienen `NULL` y otras `""` en el `telefono` del socio, y tu filtro `telefono__isnull=True` se deja la mitad. Y los importes en `FloatField` suman `0.30000000000000004`.

La solución no está en la *view*: está en **el *model***. Un *model* es a la vez **la definición de una tabla** (lo que `migrate` crea en PostgreSQL) y **unas reglas de Python** (las que aplican el *admin*, los *forms* y `full_clean()`). La clave es saber **qué parte de cada opción llega a la base de datos**, porque solo esa se cumple siempre.

### La idea en una imagen

![Qué parte de un model llega a PostgreSQL y qué se queda en Python](img/06-tabla.svg)

- **`null`** es de la base de datos (la columna admite `NULL`); **`blank`** es solo de validación (el *form* deja el campo vacío). Son independientes.
- **`choices` y `default`** viven en Python: un `INSERT` a mano con `estado = 'perdido'` entra sin problema. **`on_delete`** también lo ejecuta Django en Python (decide entre `PROTECT`, `CASCADE`, `SET_NULL`…); en la BD solo queda la *foreign key*, que impide dejar filas huérfanas pero no sabe nada de cascadas (salvo con `DB_CASCADE`, en la tabla de `on_delete` de más abajo).
- **`db_default`, las *constraints* (`UniqueConstraint`, `CheckConstraint`) y los *indexes*** se convierten en SQL. Una ***constraint*** la comprueba PostgreSQL en cada escritura: **es lo único que resuelve la *race condition***, porque la segunda escritura falla aunque las dos *views* hayan dicho "adelante".
- `ModelForm` y `full_clean()` también validan las *constraints* en Python, para dar un error bonito ("Este ejemplar ya está prestado") antes de llegar a la base de datos.

Piénsalo como **un edificio con portero y con cerradura**. El portero (la validación en Python) es amable: te explica por qué no puedes pasar. Pero si alguien entra por el garaje (un `bulk_create`, un *script*, otro servicio), el portero no lo ve. La cerradura (la *constraint*) no habla, pero no la salta nadie. Quieres las dos.

Y las relaciones del *model* definitivo de la biblioteca, cada una con su `on_delete`:

![Los models de la biblioteca, sus relaciones y su on_delete](img/06-relaciones.svg)

| Herencia | Tablas | Para qué | Ojo |
|---|---|---|---|
| *Abstract* (`abstract = True`) | Una por hija; la base no existe en la BD | Reutilizar campos (`creado`, `actualizado`) | La más usada |
| *Multi-table* | Una por clase, unidas por un `OneToOne` implícito | "Una revista **es una** publicación" | Un `JOIN` en cada lectura |
| *Proxy* (`proxy = True`) | Ninguna nueva: la misma tabla | Otro comportamiento u otro *admin* sobre los mismos datos | No añade campos |

### Pruébalo: la *constraint* que salva los préstamos

Un archivo que hace de *app* (por eso el `AppConfig` del principio) con `Ejemplar` y `Prestamo`, y cuatro intentos de romper las reglas.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/06-modelos/`, fuera de la biblioteca. Crea ahí `modelos.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with "django==6.1.*" python modelos.py
```

```python
# modelos.py
import django
from django.apps import AppConfig
from django.conf import settings


class Biblioteca(AppConfig):                    # este mismo archivo hace de app
    name, label = "__main__", "biblioteca"


settings.configure(
    INSTALLED_APPS=["__main__.Biblioteca"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.core.exceptions import ValidationError  # noqa: E402
from django.db import IntegrityError, connection, models, transaction  # noqa: E402


class Ejemplar(models.Model):
    codigo = models.CharField(max_length=20, unique=True)


class Prestamo(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activo"
        DEVUELTO = "devuelto", "Devuelto"

    ejemplar = models.ForeignKey(Ejemplar, on_delete=models.PROTECT, related_name="prestamos")
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.ACTIVO)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["ejemplar"], condition=models.Q(estado="activo"),
            name="un_prestamo_activo_por_ejemplar", violation_error_message="Este ejemplar ya está prestado.")]


with connection.schema_editor() as editor:      # lo que haría migrate
    editor.create_model(Ejemplar)
    editor.create_model(Prestamo)
with connection.cursor() as c:                  # el SQL que ha creado Django para la constraint
    c.execute("SELECT sql FROM sqlite_master WHERE name = 'un_prestamo_activo_por_ejemplar'")
    print("SQL:", c.fetchone()[0])

e = Ejemplar.objects.create(codigo="E-1")
Prestamo.objects.create(ejemplar=e)
try:                                            # 1) Python: full_clean (lo que hace un ModelForm)
    Prestamo(ejemplar=e).full_clean()
except ValidationError as error:
    print("full_clean:", error.messages)
try:                                            # 2) La base de datos, aunque Python no valide
    with transaction.atomic():
        Prestamo.objects.create(ejemplar=e)
except IntegrityError as error:
    print("BD:", error)
# 3) choices: ¿y un estado que no existe?
p = Prestamo.objects.create(ejemplar=Ejemplar.objects.create(codigo="E-2"), estado="perdido")
print("choices no es una regla de la BD:", p.estado)
try:                                            # 4) on_delete=PROTECT
    e.delete()
except models.ProtectedError:
    print("PROTECT: no se puede borrar un ejemplar con préstamos")
```

```text
SQL: CREATE UNIQUE INDEX "un_prestamo_activo_por_ejemplar" ON "biblioteca_prestamo" ("ejemplar_id") WHERE "estado" = 'activo'
full_clean: ['Este ejemplar ya está prestado.']
BD: UNIQUE constraint failed: biblioteca_prestamo.ejemplar_id
choices no es una regla de la BD: perdido
PROTECT: no se puede borrar un ejemplar con préstamos
```

Lo que tienes que ver:

- **La *constraint* es SQL de verdad**: un *partial unique index* (`WHERE "estado" = 'activo'`). Puede haber muchos préstamos devueltos del mismo ejemplar, pero solo uno activo. (Aquí es SQLite; en PostgreSQL el SQL es casi idéntico.)
- **Dos defensas, dos mensajes.** `full_clean()` da el mensaje para el usuario; `objects.create()` no valida en Python y es **la base de datos** quien rechaza el `INSERT` con un `IntegrityError`. Esa segunda es la que gana a la *race condition*.
- **`'perdido'` se guarda**: `choices` es una regla de *forms* y del *admin*, no de la tabla. Si el valor debe estar acotado siempre, añade un `CheckConstraint`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `null` / `blank` bien puestos | Un único valor para "sin dato" | `NULL` y `""` mezclados; filtros que se dejan filas |
| `DecimalField` para dinero | Aritmética exacta | `FloatField`: céntimos que aparecen y desaparecen |
| `on_delete` pensado (PROTECT / CASCADE / SET_NULL) | Qué pasa con los hijos al borrar | Historial borrado en cascada, o `IntegrityError` inesperados |
| `TextChoices` | Valores con nombre y etiqueta (`get_estado_display()`) | *Strings* sueltos repetidos en el código |
| `UniqueConstraint` / `CheckConstraint` | Reglas que la BD garantiza siempre (incluso con concurrencia) | *Race conditions* y datos imposibles que entran por un *script* |
| `Meta.indexes` (incluidos los parciales) | Consultas rápidas sobre lo que realmente filtras | *Full table scans* cuando crece la tabla |
| `through` en una M2M | Guardar datos de la relación (rol, orden) | Una tabla intermedia que no puedes ampliar sin migrar datos |
| Herencia *abstract* | Campos comunes sin repetirlos | `creado`/`actualizado` copiados en cada *model* |
| `GeneratedField` / `db_default` | Valores que calcula o pone la BD | Valores desincronizados con sus columnas de origen |

### Dónde lo verás en la práctica y en Gastos

- **La biblioteca, `catalogo/models.py` y `prestamos/models.py`**: los *models* definitivos de la §11, con `un_prestamo_activo_por_ejemplar`, la M2M `Autoria` y la `Multa` con `GeneratedField`.
- **Gastos, `core/models.py`** (módulo 71): `ModeloConFechas`, la misma herencia *abstract* de la §8.1, base de todos los *models* del proyecto.
- **Gastos, `finanzas/models.py`** (módulo 72): `Movimiento.importe` es `DecimalField` (con signo: negativo = gasto); `cuenta` es `PROTECT` y `categoria`/`comercio` son `SET_NULL` (borrar una categoría no borra tus gastos). Sus *constraints*: `movimiento_importe_no_cero` (*check*) y `movimiento_huella_unica` (*unique* parcial: la misma línea del extracto no se importa dos veces, ADR-002).
- **Gastos, `hogares/models.py`** (módulo 71): `Membresia.Rol` es un `TextChoices` y `membresia_unica` impide que un usuario esté dos veces en el mismo hogar.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Diferencia entre <code>null=True</code> y <code>blank=True</code>? ¿Qué pondrías en un <code>CharField</code> opcional?</summary>

`null` es de la base de datos (la columna admite `NULL`); `blank` es de validación (el *form* acepta el campo vacío). En un `CharField` opcional, solo `blank=True`: el vacío se guarda como `""` y no hay dos formas de decir "sin dato". (Excepción: si además es `unique`, `null=True` para que varios vacíos no choquen.)
</details>

<details>
<summary>2. Dos <i>requests</i> simultáneas intentan prestar el mismo ejemplar. La <i>view</i> comprueba antes con <code>exists()</code>. ¿Por qué no basta, y qué lo arregla?</summary>

Porque entre el `exists()` y el `INSERT` de una *request* cabe el `INSERT` de la otra: las dos comprueban "no hay préstamo" y las dos lo crean (*race condition*). Lo arregla una `UniqueConstraint` con `condition=Q(estado="activo")`: la base de datos rechaza el segundo `INSERT` con `IntegrityError`, que la *view* convierte en un error para el usuario.
</details>

<details>
<summary>3. ¿Qué <code>on_delete</code> pondrías entre <code>Prestamo</code> y el socio? ¿Y entre <code>Ejemplar</code> y <code>Libro</code>?</summary>

Préstamo → socio: `PROTECT`. El historial de préstamos importa (multas, estadísticas); no puedes borrar un socio con préstamos sin decidir antes qué hacer (darlo de baja, anonimizarlo). Ejemplar → libro: `CASCADE`. Un ejemplar no tiene sentido sin su libro.
</details>

<details>
<summary>4. Pones <code>choices=Estado</code> en un campo. ¿Puede acabar en la base de datos un valor que no está en <code>Estado</code>?</summary>

Sí. `choices` solo lo validan los *forms*, el *admin* y `full_clean()`. Un `create()`, un `update()` o un *script* SQL lo guardan sin quejarse. Si debe ser imposible, `CheckConstraint(condition=Q(estado__in=Estado.values), ...)`.
</details>

> **Ahora sí, el detalle.** Las opciones de campo y `null` frente a `blank` (§1), los tipos de campo (§2), `choices` (§3), las relaciones y `on_delete` (§4), `Meta` con *indexes* y *constraints* (§5), `GeneratedField` y `db_default` (§6), las *primary keys* (§7), los tres tipos de herencia (§8), los métodos del *model* (§9), los *custom fields* (§10) y los *models* definitivos de la biblioteca (§11).

---

## 1. *Field options* que hay que dominar

| Opción | Nivel | Significado |
|---|---|---|
| `null=True` | **Base de datos** | La columna admite `NULL` |
| `blank=True` | **Validación** | El *form*/admin permite dejarlo vacío |
| `default=` | Python | Valor por defecto **al crear la instancia en Python** |
| `db_default=` | Base de datos | Valor por defecto **en la columna** (lo pone la BD) |
| `unique=True` | Base de datos | *Unique index* |
| `db_index=True` | Base de datos | *Index* simple (mejor declararlo en `Meta.indexes`) |
| `choices=` | Validación | Valores permitidos |
| `editable=False` | *Forms* | No aparece en *forms* ni en el admin |
| `verbose_name`, `help_text` | Presentación | Nombres en admin y *forms* |
| `db_comment=` | Base de datos | Comentario en la columna (documentación del esquema) |
| `validators=` | Validación | *Validators* (módulo 05) |

### `null` frente a `blank`

| Campo | Recomendación |
|---|---|
| Texto (`CharField`, `TextField`) opcional | `blank=True` **sin** `null=True` (vacío = `""`). Así no hay dos valores para "sin dato" |
| Texto opcional y `unique` | `null=True, blank=True` (varios `NULL` no chocan; varios `""` sí) |
| Número, fecha, FK (*Foreign Key*) opcional | `null=True, blank=True` |

---

## 2. *Field types*

| Uso | Campo |
|---|---|
| Texto corto / largo | `CharField(max_length=…)` / `TextField` |
| Enteros | `IntegerField`, `PositiveIntegerField`, `SmallIntegerField`, `BigIntegerField` |
| Dinero | `DecimalField(max_digits=10, decimal_places=2)` — **nunca** `FloatField` |
| Fechas | `DateField`, `DateTimeField` (con `USE_TZ=True` se guarda en UTC (*Coordinated Universal Time*)), `TimeField`, `DurationField` |
| Sí/no | `BooleanField` |
| Identificadores | `SlugField`, `UUIDField`, `EmailField`, `URLField`, `GenericIPAddressField` |
| Archivos | `FileField`, `ImageField` (módulo 20) |
| JSON | `JSONField` (módulo 11) |
| Calculado por la BD | `GeneratedField` (sección 6) |

Fechas automáticas:

```python
creado = models.DateTimeField(auto_now_add=True)   # al crear
actualizado = models.DateTimeField(auto_now=True)  # en cada save()
```

> ⚠️ `auto_now` **no** se actualiza con `QuerySet.update()` ni con `bulk_update()`, porque no pasan por `save()`.

---

## 3. `choices` con *enums*

```python
class Prestamo(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activo"
        DEVUELTO = "devuelto", "Devuelto"

    estado = models.CharField(max_length=10, choices=Estado, default=Estado.ACTIVO)
```

"Vencido" no es un estado guardado: se calcula (activo y con `fecha_limite` pasada), como verás en §8.3. Guardarlo obligaría a un proceso que lo cambie a medianoche, y mientras tanto el dato mentiría.

```python
p.estado == Prestamo.Estado.ACTIVO     # True
p.get_estado_display()                 # 'Activo'
Prestamo.Estado.choices                # [('activo', 'Activo'), ...]
Prestamo.Estado.labels
```

`IntegerChoices` para valores enteros. Desde Django 5.0 puedes pasar la clase directamente (`choices=Estado`) o incluso un *callable*.

> 💡 Cambiar las etiquetas (*labels*) no requiere *data migration*, pero cambiar los **valores** sí (los datos guardados tienen el valor antiguo).

---

## 4. *Relationships*

### `ForeignKey` (muchos a uno)

```python
autor = models.ForeignKey(
    "catalogo.Autor",
    on_delete=models.PROTECT,
    related_name="libros",          # autor.libros.all()
    related_query_name="libro",     # Autor.objects.filter(libro__titulo=...)
)
```

`on_delete` define qué pasa al borrar el objeto referenciado:

| Opción | Efecto | Uso típico |
|---|---|---|
| `CASCADE` | Borra también los que apuntan | Líneas de un pedido |
| `PROTECT` | Impide el borrado (`ProtectedError`) | Autor con libros, categoría con gastos |
| `RESTRICT` | Como `PROTECT`, pero permite el borrado si llega por otro `CASCADE` | Casos con varias rutas de borrado |
| `SET_NULL` | Pone `NULL` (requiere `null=True`) | Datos históricos que deben sobrevivir |
| `SET_DEFAULT` / `SET(...)` | Valor por defecto / calculado | Reasignar a un "usuario eliminado" |
| `DO_NOTHING` | Nada (la BD decide; puede violar integridad) | Casi nunca |
| `DB_CASCADE`, `DB_SET_NULL`, `DB_SET_DEFAULT` (**6.1**) | Igual, pero lo hace la **base de datos** con `ON DELETE` | Borrados masivos rápidos |

`RESTRICT` y `PROTECT` solo se distinguen cuando hay dos caminos de borrado. Un caso imaginario (la `Multa` de la biblioteca no lleva `socio`): una `Multa` apunta a su `Prestamo` con `CASCADE` y a su `socio` con `RESTRICT`; el `Prestamo` apunta al `socio` con `CASCADE`. Al borrar un socio, Django borra sus préstamos, y con ellos sus multas: como esas multas ya caen por el `CASCADE` del préstamo, `RESTRICT` deja pasar el borrado. Con `PROTECT` en `Multa.socio`, el mismo borrado fallaría con `ProtectedError`. Y si una multa del socio colgara de un préstamo de otro socio (sin camino de `CASCADE`), `RESTRICT` también lo impediría, con `RestrictedError` (comprobado en Django 6.1).

> ⚠️ Con `CASCADE` Django carga los objetos para borrarlos uno a uno (y emite signals). Con `DB_CASCADE` lo hace PostgreSQL directamente: mucho más rápido, pero **no se emiten `pre_delete`/`post_delete`** ni se ejecuta código Python.

### `OneToOneField` (uno a uno)

```python
class PerfilSocio(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="socio")
```

`usuario.socio` y `perfil.usuario`. Si no existe, `usuario.socio` lanza `PerfilSocio.DoesNotExist` (no devuelve `None`).

### `ManyToManyField` (muchos a muchos)

```python
generos = models.ManyToManyField("catalogo.Genero", related_name="libros", blank=True)
```

Django crea una tabla intermedia automática. Cuando la relación **tiene datos propios**, defines tú el *model* intermedio (*through model*) con `through`:

```python
class Libro(models.Model):
    autores = models.ManyToManyField("Autor", through="Autoria", related_name="libros")

class Autoria(models.Model):
    class Rol(models.TextChoices):
        AUTOR = "autor", "Autor"
        TRADUCTOR = "traductor", "Traductor"
        ILUSTRADOR = "ilustrador", "Ilustrador"

    libro = models.ForeignKey(Libro, on_delete=models.CASCADE)
    autor = models.ForeignKey(Autor, on_delete=models.PROTECT)
    rol = models.CharField(max_length=12, choices=Rol, default=Rol.AUTOR)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["libro", "autor", "rol"], name="autoria_unica"),
        ]
        ordering = ["orden"]
```

```python
libro.autores.add(autor, through_defaults={"rol": "traductor"})
Autoria.objects.create(libro=libro, autor=autor, rol="ilustrador")
libro.autores.filter(autoria__rol="autor")   # autoria: el nombre del model en minúsculas, el related_query_name por defecto de una FK sin related_name
```

### *Relationships* a sí mismo y referencias por texto

```python
padre = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="hijos")
autor = models.ForeignKey("catalogo.Autor", ...)    # "app.Modelo": evita imports circulares
usuario = models.ForeignKey(settings.AUTH_USER_MODEL, ...)   # siempre así para el usuario
```

---

## 5. `Meta`: orden, nombres, *indexes* y *constraints*

```python
class Prestamo(models.Model):
    ...
    class Meta:
        ordering = ["-fecha_inicio"]
        verbose_name = "préstamo"
        verbose_name_plural = "préstamos"
        indexes = [
            models.Index(fields=["socio", "estado"], name="prestamo_socio_estado"),
            # Índice parcial: solo las filas activas (más pequeño y rápido)
            models.Index(
                fields=["fecha_limite"],
                name="prestamo_activo_limite",
                condition=models.Q(estado="activo"),
            ),
        ]
        constraints = [
            # Un ejemplar solo puede tener UN préstamo activo a la vez
            models.UniqueConstraint(
                fields=["ejemplar"],
                condition=models.Q(estado="activo"),
                name="un_prestamo_activo_por_ejemplar",
                violation_error_message="Este ejemplar ya está prestado.",
            ),
            models.CheckConstraint(
                condition=models.Q(fecha_devolucion__isnull=True)
                | models.Q(fecha_devolucion__gte=models.F("fecha_inicio")),
                name="devolucion_posterior_a_inicio",
            ),
        ]
```

Es la primera vez que sale un *index*. Lo que hace cada uno:

- Un ***index*** es una estructura ordenada aparte de la tabla que permite encontrar filas sin leerla entera, a cambio de escrituras algo más lentas (cada `INSERT` o `UPDATE` lo actualiza).
- `["socio", "estado"]` sirve a `filter(socio=…)` y a `filter(socio=…, estado=…)` ("los préstamos de este socio"), pero no a `filter(estado=…)` solo: el orden de las columnas importa, como en una guía ordenada por apellido y luego por nombre.
- El parcial, `prestamo_activo_limite`, sirve a "préstamos activos que vencen antes de X" (la *query* de `vencidos()` del módulo 08). Solo indexa las filas activas, así que es más pequeño que uno sobre toda la tabla, donde la mayoría de préstamos están ya devueltos. El módulo 09 §9 mide cuándo los usa PostgreSQL.

- **Las *constraints* las garantiza la base de datos**: da igual si el dato llega por el admin, la API, un *script* o un `bulk_create`. Son la última línea de defensa y la mejor forma de evitar *race conditions*.
- `UniqueConstraint` sustituye a `unique_together` (que está en desuso).
- `CheckConstraint` usa `condition=` (antes `check=`).
- `ModelForm` y `full_clean()` también validan las *constraints* y muestran `violation_error_message`.

---

## 6. `GeneratedField` y `db_default`

### `db_default`: valor por defecto en la base de datos

```python
from django.db.models.functions import Now

class Prestamo(models.Model):
    fecha_inicio = models.DateTimeField(db_default=Now())
```

La diferencia con `default` es que el valor lo pone PostgreSQL, así que también funciona con inserciones que no pasan por Django. Antes de guardar, el atributo no tiene fecha: `Prestamo().fecha_inicio` es un marcador `DatabaseDefault` (comprobado en 6.1); tras `save()` o `create()` ya trae la que puso PostgreSQL.

### `GeneratedField`: columna calculada por la base de datos

```python
from django.db.models import F, Value
from django.db.models.functions import Concat, Lower

class Multa(models.Model):
    importe_base = models.DecimalField(max_digits=8, decimal_places=2)
    recargo = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.GeneratedField(
        expression=F("importe_base") + F("recargo"),
        output_field=models.DecimalField(max_digits=9, decimal_places=2),
        db_persist=True,      # columna almacenada (STORED)
    )

class Autor(models.Model):
    nombre = models.CharField(max_length=200)
    nombre_busqueda = models.GeneratedField(
        expression=Lower("nombre"),
        output_field=models.CharField(max_length=200),
        db_persist=True,
    )
```

Los dos son ejemplos para ver el mecanismo: la biblioteca no los lleva (en §11 verás sus *models* definitivos, y el ejercicio 4 añade un campo generado a `Libro`).

- El valor se recalcula solo y **siempre es coherente** con sus columnas de origen.
- Se puede filtrar, ordenar e indexar.
- Tras `save()` el objeto en Python ya tiene el valor calculado: desde Django 6.0, `save()` lo trae de la BD con `RETURNING` (PostgreSQL, SQLite 3.35+, Oracle). Si cambias la fila con `update()` (que no toca ninguna instancia) o en *backends* sin `RETURNING`, sigue haciendo falta `refresh_from_db()`.
- `db_persist=False` (columna virtual) está soportado en PostgreSQL 18+ desde Django 6.1.
- La expresión solo puede usar columnas de la misma fila y funciones deterministas (nada de `Now()`).

---

## 7. *Primary keys*

- Por defecto, cada *model* tiene `id = BigAutoField` (por defecto desde Django 6.0).
- `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` si no quieres exponer ids secuenciales en URLs públicas. Desde 6.1 tienes las funciones de BD `UUID4()` y `UUID7()` (UUID7 es ordenable por tiempo: mejor para los *indexes*).

### *Composite primary keys* (Django 5.2+)

```python
class Valoracion(models.Model):
    pk = models.CompositePrimaryKey("socio_id", "libro_id")
    socio = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    libro = models.ForeignKey("catalogo.Libro", on_delete=models.CASCADE)
    puntuacion = models.PositiveSmallIntegerField()
```

```python
Valoracion.objects.get(pk=(socio.pk, libro.pk))
```

> ⚠️ Limitaciones actuales: un *model* con *composite primary key* **no puede ser destino de una `ForeignKey`**, y el admin y DRF los soportan solo de forma parcial. Úsalas sobre todo para **mapear tablas existentes** o tablas puente sin vida propia. Para *models* nuevos, un `id` normal + `UniqueConstraint` sigue siendo lo más práctico.

---

## 8. *Model inheritance*

### 8.1 *Abstract*: reutilizar campos (la más usada)

```python
# core/models.py   (crea la app: uv run python manage.py startapp core y añádela a LOCAL_APPS)
from django.db import models


class ModeloConFechas(models.Model):
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Autor(ModeloConFechas):
    nombre = models.CharField(max_length=200)
```

→ una sola tabla `catalogo_autor` con `id, creado, actualizado, nombre`; `ModeloConFechas` no tiene tabla ni `objects`.

### 8.2 *Multi-table*: "es un" con tablas separadas

```python
class Publicacion(models.Model):
    titulo = models.CharField(max_length=300)

class Revista(Publicacion):          # tabla propia + OneToOne implícito con Publicacion
    numero = models.PositiveIntegerField()
```

`Revista.objects.all()` hace un JOIN; `Publicacion.objects.all()` devuelve todas (las revistas y cualquier otro hijo que añadas) como `Publicacion`. El `Libro` de la biblioteca no hereda de `Publicacion`: este es un ejemplo aparte. Cada lectura de un hijo cuesta un JOIN: úsala con cabeza. Si necesitas "un listado polimórfico de contenidos distintos", valora también `contenttypes` (módulo 17).

### 8.3 *Proxy*: mismo *model*, otro comportamiento

```python
class PrestamoVencidoManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(estado=Prestamo.Estado.ACTIVO,
                                              fecha_limite__lt=timezone.now())

class PrestamoVencido(Prestamo):
    objects = PrestamoVencidoManager()

    class Meta:
        proxy = True               # no crea tabla
        verbose_name = "préstamo vencido"
        ordering = ["fecha_limite"]

    def enviar_recordatorio(self):
        ...
```

Muy útil para tener en el admin una sección "Préstamos vencidos" con su propio listado y acciones.

---

## 9. Métodos del *model*

```python
class Libro(ModeloConFechas):
    ...
    def __str__(self):                       # siempre: lo usan admin, shell y logs
        return self.titulo

    def get_absolute_url(self):
        return reverse("catalogo:detalle_libro", kwargs={"pk": self.pk})

    @property
    def disponible(self) -> bool:
        return self.ejemplares.filter(estado=Ejemplar.Estado.DISPONIBLE).exists()

    def clean(self):                         # validación entre campos (la llama full_clean)
        if self.publicado and self.publicado > timezone.localdate():
            raise ValidationError({"publicado": "La fecha no puede ser futura."})

    def save(self, *args, **kwargs):         # sobrescribe solo para lógica del propio objeto
        self.titulo = self.titulo.strip()
        super().save(*args, **kwargs)
```

Es un ejemplo de qué va en cada método (le faltan los *imports* de `reverse`, `timezone`, `ValidationError` y `Ejemplar`). De ellos, la biblioteca solo conserva `__str__` y `get_absolute_url` (§11); la normalización del ISBN la hace `ISBNField` (§10).

> 💡 ***Fat models, thin views*** (*models* "gordos", *views* finas): la lógica que pertenece a una entidad (cálculos, reglas, transiciones de estado) va en el *model* o en su *manager*. Si un proceso coordina varios *models* y servicios externos ("prestar un libro": comprobar socio, ejemplar, multas, notificar), sácalo a una **función de *service*** (`prestamos/services.py`). Encaja con tu experiencia en *hexagonal architecture*: el *service* es el *use case*.

> ⚠️ Lógica en `save()`: no se ejecuta con `QuerySet.update()`, `bulk_create()` ni `bulk_update()`.

---

## 10. *Custom fields*

Cuando un tipo de dato se repite con su validación y normalización, un *custom field* lo encapsula. Sus métodos los llama Django en momentos distintos:

| Método | Quién lo llama y cuándo | Para qué |
|---|---|---|
| `deconstruct()` | `makemigrations`, al escribir el campo en la *migration* | Dice con qué argumentos se reconstruye el campo. Aquí se quita `max_length` porque `__init__` ya lo fija siempre: si quedara, la *migration* lo repetiría como si fuera configurable |
| `to_python(value)` | Al validar (`full_clean`, *forms*) y al cargar *fixtures* | Convierte lo que llega en el valor Python |
| `get_prep_value(value)` | Justo antes de cada `INSERT`/`UPDATE`, y con el valor de los filtros | Prepara el valor para la base de datos: también `filter(isbn="978-84-…")` se normaliza |

```python
# catalogo/fields.py
from django.db import models

from .validators import validar_isbn13


class ISBNField(models.CharField):
    description = "ISBN-13 normalizado sin guiones"

    def __init__(self, *args, **kwargs):
        kwargs["max_length"] = 13
        kwargs.setdefault("validators", [validar_isbn13])
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        # Necesario para las migraciones: qué argumentos reconstruyen el campo
        name, path, args, kwargs = super().deconstruct()
        del kwargs["max_length"]
        return name, path, args, kwargs

    def to_python(self, value):
        value = super().to_python(value)
        return value.replace("-", "").strip() if isinstance(value, str) else value

    def get_prep_value(self, value):
        # Python → base de datos
        value = super().get_prep_value(value)
        return value.replace("-", "").strip() if isinstance(value, str) else value
```

> 🔎 Comprobado en Django 6.1: con `Libro.objects.create(isbn="978-84-9759-379-3")` la base de datos guarda `9788497593793` (lo normaliza `get_prep_value`), pero **el objeto en memoria sigue teniendo los guiones** hasta que haces `refresh_from_db()`. `to_python` solo se ejecuta al validar (`full_clean`, *forms*). Si necesitas el valor normalizado también en memoria, normaliza en `pre_save()` (como el siguiente ejemplo) o en `save()` del *model*.

Con `validar_isbn13` en el *field* del *model*, el `LibroForm` del módulo 05 ya no necesita añadirlo en su `__init__`: `is_valid()` de un `ModelForm` ejecuta la validación del *model* (`full_clean()`, módulo 05 §4), así que el *validator* se aplica igual en el *form*, en el admin y en DRF. En la biblioteca, `catalogo/forms.py` queda sin ese `__init__` a partir de este módulo.

Otro ejemplo clásico (el `OrderField` de muchos cursos): un entero que, si no se indica, toma el siguiente número dentro de un grupo:

```python
class OrdenField(models.PositiveIntegerField):
    def __init__(self, *args, para_campos=None, **kwargs):
        self.para_campos = para_campos or []
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if self.para_campos:
            kwargs["para_campos"] = self.para_campos
        return name, path, args, kwargs

    def pre_save(self, model_instance, add):
        if getattr(model_instance, self.attname) is None:
            qs = self.model.objects.all()
            if self.para_campos:
                filtro = {campo: getattr(model_instance, campo) for campo in self.para_campos}
                qs = qs.filter(**filtro)
            ultimo = qs.order_by(f"-{self.attname}").values_list(self.attname, flat=True).first()
            setattr(model_instance, self.attname, (ultimo or 0) + 1)
        return super().pre_save(model_instance, add)
```

Ilustrativo: la biblioteca no lo usa. `attname` es el nombre del atributo en la instancia. Dos guardados a la vez pueden obtener el mismo número: si el orden debe ser único, añade una `UniqueConstraint` sobre (`para_campos`, orden).

> 📝 Desde Django 6.0, `pre_save()` puede llamarse más de una vez: debe ser ***idempotent*** (dar el mismo resultado si se repite), como el de arriba.

---

## 11. Los *models* definitivos de la biblioteca

```python
# core/models.py   (crea la app: uv run python manage.py startapp core y añádela a LOCAL_APPS)
from django.db import models

class ModeloConFechas(models.Model):
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
```

```python
# catalogo/models.py
from django.db import models
from django.urls import reverse

from core.models import ModeloConFechas

from .fields import ISBNField


class Autor(ModeloConFechas):
    nombre = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    biografia = models.TextField(blank=True)
    nacimiento = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = "autores"

    def __str__(self):
        return self.nombre


class Genero(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    padre = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="subgeneros"
    )

    def __str__(self):
        return self.nombre


class Libro(ModeloConFechas):
    titulo = models.CharField(max_length=300)
    isbn = ISBNField(unique=True)
    autores = models.ManyToManyField(Autor, through="Autoria", related_name="libros")
    generos = models.ManyToManyField(Genero, related_name="libros", blank=True)
    publicado = models.DateField(null=True, blank=True)
    paginas = models.PositiveIntegerField(null=True, blank=True)
    sinopsis = models.TextField(blank=True)

    class Meta:
        ordering = ["titulo"]
        indexes = [models.Index(fields=["publicado"], name="libro_publicado")]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        return reverse("catalogo:detalle_libro", kwargs={"pk": self.pk})


class Autoria(models.Model):
    class Rol(models.TextChoices):
        AUTOR = "autor", "Autor"
        TRADUCTOR = "traductor", "Traductor"
        ILUSTRADOR = "ilustrador", "Ilustrador"

    libro = models.ForeignKey(Libro, on_delete=models.CASCADE)
    autor = models.ForeignKey(Autor, on_delete=models.PROTECT)
    rol = models.CharField(max_length=12, choices=Rol, default=Rol.AUTOR)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["orden"]
        constraints = [
            models.UniqueConstraint(fields=["libro", "autor", "rol"], name="autoria_unica"),
        ]

    def __str__(self):
        return f"{self.autor} ({self.get_rol_display()}) · {self.libro}"


class Ejemplar(ModeloConFechas):
    class Estado(models.TextChoices):
        DISPONIBLE = "disponible", "Disponible"
        PRESTADO = "prestado", "Prestado"
        REPARACION = "reparacion", "En reparación"
        BAJA = "baja", "De baja"

    libro = models.ForeignKey(Libro, on_delete=models.CASCADE, related_name="ejemplares")
    codigo = models.CharField(max_length=20, unique=True)
    estado = models.CharField(max_length=12, choices=Estado, default=Estado.DISPONIBLE)

    class Meta:
        verbose_name_plural = "ejemplares"

    def __str__(self):
        return f"{self.codigo} · {self.libro}"
```

```python
# prestamos/models.py
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Now

from core.models import ModeloConFechas


class Prestamo(ModeloConFechas):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activo"
        DEVUELTO = "devuelto", "Devuelto"

    ejemplar = models.ForeignKey(
        "catalogo.Ejemplar", on_delete=models.PROTECT, related_name="prestamos"
    )
    socio = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="prestamos"
    )
    fecha_inicio = models.DateTimeField(db_default=Now())
    fecha_limite = models.DateTimeField()
    fecha_devolucion = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=Estado, default=Estado.ACTIVO)

    DURACION = timedelta(days=21)

    class Meta:
        ordering = ["-fecha_inicio"]
        indexes = [
            models.Index(fields=["socio", "estado"], name="prestamo_socio_estado"),
            models.Index(
                fields=["fecha_limite"],
                name="prestamo_activo_limite",
                condition=models.Q(estado="activo"),
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["ejemplar"],
                condition=models.Q(estado="activo"),
                name="un_prestamo_activo_por_ejemplar",
                violation_error_message="Este ejemplar ya está prestado.",
            ),
            models.CheckConstraint(
                condition=models.Q(fecha_devolucion__isnull=True)
                | models.Q(fecha_devolucion__gte=models.F("fecha_inicio")),
                name="devolucion_posterior_a_inicio",
            ),
        ]

    def __str__(self):
        return f"{self.ejemplar} → {self.socio}"


class Multa(ModeloConFechas):
    prestamo = models.OneToOneField(Prestamo, on_delete=models.CASCADE, related_name="multa")
    importe_base = models.DecimalField(max_digits=8, decimal_places=2)
    recargo = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.GeneratedField(
        expression=models.F("importe_base") + models.F("recargo"),
        output_field=models.DecimalField(max_digits=9, decimal_places=2),
        db_persist=True,
    )
    pagada = models.BooleanField(default=False)
```

Como cambias los *models* del módulo 02 (un único `autor` pasa a `autores` M2M), lo más limpio en esta fase de aprendizaje es empezar de cero:

```bash
docker compose down -v && docker compose up -d db
rm catalogo/migrations/0*.py
uv run python manage.py makemigrations
uv run python manage.py migrate
uv run python manage.py createsuperuser
```

> En un proyecto con datos reales nunca harías esto: escribirías una *data migration* (módulo 10).

### Adaptar lo de los módulos 03-05

Las *views*, el *form* y los *tests* anteriores usaban `libro.autor`; ahora un libro tiene **varios** autores. Sin estos cambios, `uv run pytest` falla al cargar los tests:

```python
# catalogo/views.py y catalogo/mixins.py
def libro_a_dict(libro: Libro) -> dict:
    return {
        "id": libro.pk,
        "titulo": libro.titulo,
        "isbn": libro.isbn,
        "autores": [autor.nombre for autor in libro.autores.all()],
        "publicado": libro.publicado.isoformat() if libro.publicado else None,
    }

# en cada consulta de libros: select_related("autor") → prefetch_related("autores")  (módulo 09)
libros = Libro.objects.prefetch_related("autores").order_by("titulo")
# y el filtro por autor recorre la M2M; distinct() evita repetir un libro con dos autores que coinciden
libros = libros.filter(autores__slug=autor).distinct()

# en el CSV, una columna "autores" con los nombres separados por "; "
autores = "; ".join(autor.nombre for autor in libro.autores.all())
```

```python
# catalogo/forms.py → LibroForm
fields = ["titulo", "isbn", "autores", "publicado"]   # el ModelForm crea las Autoria (rol y orden por defecto)
```

```python
# en los tests: primero el libro, después sus autores
dune = Libro.objects.create(titulo="Dune", isbn="9788497593793", publicado=dt.date(1965, 8, 1))
dune.autores.add(herbert)
```

Y en el admin, los autores de un libro se editan con un *inline* del *through model*:

```python
# catalogo/admin.py
from django.contrib import admin

from .models import Autor, Autoria, Ejemplar, Genero, Libro

admin.site.register([Autor, Genero, Autoria, Ejemplar])


class AutoriaInline(admin.TabularInline):
    model = Autoria
    extra = 1


@admin.register(Libro)
class LibroAdmin(admin.ModelAdmin):
    inlines = [AutoriaInline]
```

> 🔎 Comprobado siguiendo el curso desde cero: con estos cambios, los 9 tests de los módulos 03-05 vuelven a pasar sobre los *models* nuevos.

---

## ❌ Errores típicos

- `null=True` en campos de texto sin necesidad (dos formas de decir "vacío").
- `FloatField` para dinero.
- `on_delete=CASCADE` por defecto en todo, incluso donde borrar en cascada destruye historia (préstamos de un socio).
- Validar reglas importantes solo en Python en vez de con `constraints`.
- Importar el *user model* en vez de usar `settings.AUTH_USER_MODEL`.
- Lógica crítica en `save()` que luego se salta con `update()` o `bulk_create()`.
- *Multi-table inheritance* "porque queda elegante" y JOINs en cada *query*.

---

## 🏋️ Ejercicio

1. Implementa los *models* de la sección 11, regístralos en el admin y crea datos de prueba.
2. Intenta crear dos préstamos activos del mismo ejemplar desde el admin. ¿Qué mensaje ves? Ahora hazlo desde el `shell` con `Prestamo.objects.create(...)`. ¿Qué excepción lanza y quién la genera?
3. Crea el *proxy* `PrestamoActivo` con un *manager* que solo devuelva préstamos activos y regístralo en el admin como sección aparte.
4. Añade a `Libro` un `GeneratedField` `titulo_busqueda` en minúsculas y comprueba en `dbshell` (`\d catalogo_libro`) cómo lo define PostgreSQL.

<details>
<summary>Solución</summary>

**1.** Los *models* y el admin son los de la sección 11. Datos de prueba: desde el admin, o en el `shell` (en el módulo 19 harás un comando `seed`).

**2 y 3.** El *proxy* va al final de `prestamos/models.py` y se registra como un *model* más:

```python
# prestamos/models.py (al final)
class PrestamoActivoManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(estado=Prestamo.Estado.ACTIVO)


class PrestamoActivo(Prestamo):
    """Proxy: la misma tabla, solo los activos. En el admin aparece como sección propia."""

    objects = PrestamoActivoManager()

    class Meta:
        proxy = True
        verbose_name = "préstamo activo"
        verbose_name_plural = "préstamos activos"
        ordering = ["fecha_limite"]
```

```python
# prestamos/admin.py
from django.contrib import admin

from .models import Multa, Prestamo, PrestamoActivo

admin.site.register([Prestamo, Multa])


@admin.register(PrestamoActivo)
class PrestamoActivoAdmin(admin.ModelAdmin):
    list_display = ["ejemplar", "socio", "fecha_limite"]
```

`makemigrations` crea una *migration* para el *proxy* aunque no tenga tabla (guarda sus opciones de `Meta`).

**4.** En `Libro`:

```python
from django.db.models.functions import Lower

    titulo_busqueda = models.GeneratedField(
        expression=Lower("titulo"),
        output_field=models.CharField(max_length=300),
        db_persist=True,
    )
```

```text
$ uv run python manage.py dbshell
biblioteca=> \d catalogo_libro
 titulo_busqueda | character varying(300) | | | generated always as (lower(titulo::text)) stored
```

Todo junto, comprobado con un test (borra el `prestamos/tests.py` que crea `startapp` y usa una carpeta `tests/`, como en `catalogo`):

```python
# prestamos/tests/test_modelos.py
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.forms import modelform_factory
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo, PrestamoActivo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def ejemplar():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    return Ejemplar.objects.create(libro=libro, codigo="E-1")


@pytest.fixture
def socio():
    return Usuario.objects.create_user("ana@example.com", password="x")


def test_un_solo_prestamo_activo_por_ejemplar(ejemplar, socio):
    limite = timezone.now() + Prestamo.DURACION
    Prestamo.objects.create(ejemplar=ejemplar, socio=socio, fecha_limite=limite)

    # 1) Como el admin: un ModelForm valida las constraints y muestra el mensaje
    Form = modelform_factory(Prestamo, fields=["ejemplar", "socio", "fecha_limite", "estado"])
    form = Form(
        data={
            "ejemplar": ejemplar.pk,
            "socio": socio.pk,
            "fecha_limite": limite,
            "estado": "activo",
        }
    )
    assert not form.is_valid()
    assert form.errors["__all__"] == ["Este ejemplar ya está prestado."]

    # 2) Como el shell: sin validación en Python, PostgreSQL rechaza el INSERT
    with (
        pytest.raises(IntegrityError, match="un_prestamo_activo_por_ejemplar"),
        transaction.atomic(),
    ):
        Prestamo.objects.create(ejemplar=ejemplar, socio=socio, fecha_limite=limite)

    # devuelto el primero, se puede volver a prestar
    Prestamo.objects.update(estado=Prestamo.Estado.DEVUELTO, fecha_devolucion=timezone.now())
    Prestamo.objects.create(ejemplar=ejemplar, socio=socio, fecha_limite=limite)


def test_proxy_solo_activos(ejemplar, socio):
    limite = timezone.now() + timedelta(days=21)
    Prestamo.objects.create(ejemplar=ejemplar, socio=socio, fecha_limite=limite, estado="devuelto")
    activo = Prestamo.objects.create(ejemplar=ejemplar, socio=socio, fecha_limite=limite)
    assert list(PrestamoActivo.objects.values_list("pk", flat=True)) == [activo.pk]
    assert Prestamo.objects.count() == 2  # misma tabla


def test_titulo_busqueda_lo_calcula_la_bd():
    libro = Libro.objects.create(titulo="El Señor de los Anillos", isbn="9788445073728")
    assert libro.titulo_busqueda == "el señor de los anillos"  # save() lo trae con RETURNING
    assert Libro.objects.filter(titulo_busqueda__startswith="el señor").count() == 1
    libro.titulo = "Dune"
    libro.save()
    assert libro.titulo_busqueda == "dune"  # también al actualizar, sin refresh_from_db()
```

- **Desde el admin** (pregunta 2) el *form* de alta ejecuta `validate_constraints()` y verás *"Este ejemplar ya está prestado."* junto al *form*. El test lo comprueba con un `ModelForm` como el que genera el admin.
- **Desde el `shell`**, `objects.create()` no valida en Python: es **PostgreSQL** quien rechaza el `INSERT` y Django lo convierte en `IntegrityError` (con el nombre de la *constraint* en el mensaje). El `transaction.atomic()` del test es necesario porque, tras un error de la BD, la *transaction* queda rota hasta que se deshace (módulo 09 §7).
- El campo generado: tras `create()` (y tras cada `save()`), `libro.titulo_busqueda` ya tiene el valor que calculó la BD, porque Django lo pide en el mismo `INSERT`/`UPDATE` con `RETURNING`; y en la BD se puede filtrar por él.

```text
$ uv run pytest -q
12 passed
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre `null=True` y `blank=True`?
2. ¿Qué `on_delete` usarías entre préstamo y socio, y por qué?
3. ¿Por qué poner una regla de negocio como `UniqueConstraint` en vez de comprobarla en la *view*?
4. ¿Cuándo usarías herencia *abstract*, *multi-table* y *proxy*?
5. ¿Diferencia entre `default` y `db_default`?
6. ¿Qué limitaciones tienen las *composite primary keys*?
