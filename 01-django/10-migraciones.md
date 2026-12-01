# 10 · Migrations

> **Objetivo:** entender cómo funcionan las *migrations*, escribir *data migrations*, aplicar cambios sin cortar el servicio (*zero downtime*), compactar el historial (*squash*) y cargar datos con *fixtures*.
>
> **Documentación oficial:** [Migrations](https://docs.djangoproject.com/en/6.1/topics/migrations/) · [Migration operations](https://docs.djangoproject.com/en/6.1/ref/migration-operations/) · [Writing migrations](https://docs.djangoproject.com/en/6.1/howto/writing-migrations/) · [Fixtures](https://docs.djangoproject.com/en/6.1/topics/db/fixtures/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas saber definir un *model* (módulo 06): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Añades un campo a un *model*: `apellidos` en `Autor`. Cambias `models.py`, recargas la página y:

```text
django.db.utils.OperationalError: no such column: catalogo_autor.apellidos
```

Claro: el código habla de una columna que la tabla no tiene. Sin *migrations*, el arreglo es a mano, y se complica enseguida:

1. **Hay muchas bases de datos.** La tuya, la de cada compañero, la de CI, la de *staging*, la de producción. Cada una necesita el mismo `ALTER TABLE`, y nadie sabe cuál lo tiene ya.
2. **El orden importa.** Primero se crea la tabla, luego la columna, luego el *index*. Un compañero que llega tarde tiene que aplicar todo, y en orden.
3. **A veces no basta con cambiar la estructura: hay que mover datos.** Separar "Ursula K. Le Guin" en nombre y apellidos para las filas que ya existen.
4. **Producción no se para.** Mientras despliegas, el código viejo y el nuevo atienden *requests* a la vez sobre la misma base de datos. Si la columna cambia de nombre de golpe, el viejo revienta.

Las *migrations* resuelven los tres primeros: **archivos Python en Git que describen cada cambio de *schema* (o de datos), en orden**, y una tabla, `django_migrations`, en la que cada base de datos apunta cuáles ya aplicó. El cuarto se resuelve con un *pattern*: ***expand → migrate → contract***.

### La idea en una imagen: dos comandos, dos trabajos

![makemigrations genera archivos; migrate los aplica en cada base de datos](img/10-makemigrations-migrate.svg)

- **`makemigrations`** compara `models.py` con el estado que resulta de **reproducir las *migrations* existentes**. No mira la base de datos. Lo que ha cambiado lo escribe en un archivo nuevo (`0002_autor_apellidos.py`) con *operations* (`AddField`, `AlterField`…).
- **`migrate`** mira la tabla `django_migrations` de **esta** base de datos, ejecuta en orden las que faltan (traducidas a SQL) y las apunta.
- Los archivos **van a Git** con el código. Todos los entornos aplican exactamente los mismos.
- Las *data migrations* (`RunPython`) son *migrations* que cambian datos en vez de columnas. Usan el ***historical model*** (`apps.get_model`), no el de `models.py`.

Piénsalo como **Git para el *schema* de la base de datos**: cada *migration* es un *commit*, `makemigrations` es hacer el *commit* (a partir de tus cambios) y `migrate` es traer a tu copia los *commits* que te faltan. `django_migrations` es el registro de qué *commits* tiene esa copia.

| | `makemigrations` | `migrate` |
|---|---|---|
| Lee | `models.py` y los archivos de `migrations/` | Los archivos de `migrations/` y la tabla `django_migrations` |
| Escribe | Un archivo `.py` nuevo | La base de datos (SQL) y una fila en `django_migrations` |
| ¿Toca la base de datos? | **No** | **Sí** |
| Cuándo | Al cambiar un *model*, en tu máquina | En cada entorno: tu máquina, CI, cada *deployment* |

Y en producción, el cambio peligroso se reparte en varios *deployments*, para que el código viejo y el nuevo funcionen siempre con las columnas que hay:

![Expandir, migrar y contraer para renombrar una columna sin cortes](img/10-expand-contract.svg)

### Pruébalo: un campo nuevo, una *data migration* y vuelta atrás

Un proyecto mínimo con SQLite. Los comandos y su salida, recortada a lo importante (`dj` es un *alias* para no repetir `uv run …`).

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/10-migra/` (la crea el primer comando), fuera de la biblioteca. Aquí **sí** hay un proyecto de Django, porque las *migrations* son archivos de un proyecto: lo crea `startproject` dentro de esa carpeta, con su SQLite (`db.sqlite3`). Sigue sin hacer falta *virtual environment*: el *alias* `dj` pone Django en cada comando con `uv run --with`. `catalogo/models.py` y la *migration* `0003` los generan los comandos; tú solo los editas (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/10-migra && cd ~/cursos/labs/10-migra
alias dj='uv run -q --with "django==6.1.*" python manage.py'
uv run -q --with "django==6.1.*" django-admin startproject config .
dj startapp catalogo           # y añade "catalogo" a INSTALLED_APPS en config/settings.py
```

```python
# catalogo/models.py
from django.db import models


class Autor(models.Model):
    nombre = models.CharField(max_length=200)
```

```text
$ dj makemigrations catalogo
Migrations for 'catalogo':
  catalogo/migrations/0001_initial.py
    + Create model Autor
$ dj migrate catalogo
  Applying catalogo.0001_initial... OK
$ dj shell -v 0 -c "Autor.objects.create(nombre='Ursula K. Le Guin'); Autor.objects.create(nombre='Homero')"

# añade a Autor:  apellidos = models.CharField(max_length=200, blank=True)
$ dj shell -v 0 -c "print(Autor.objects.all())"
django.db.utils.OperationalError: no such column: catalogo_autor.apellidos
$ dj makemigrations catalogo
Migrations for 'catalogo':
  catalogo/migrations/0002_autor_apellidos.py
    + Add field apellidos to autor
$ dj showmigrations catalogo
catalogo
 [X] 0001_initial
 [ ] 0002_autor_apellidos
$ dj migrate catalogo
  Applying catalogo.0002_autor_apellidos... OK
$ dj makemigrations catalogo --empty --name separar_apellidos
Migrations for 'catalogo':
  catalogo/migrations/0003_separar_apellidos.py
```

Rellena la *migration* vacía:

```python
# catalogo/migrations/0003_separar_apellidos.py
from django.db import migrations


def separar(apps, schema_editor):
    Autor = apps.get_model("catalogo", "Autor")   # el model "histórico", no el de models.py
    for autor in Autor.objects.all():
        nombre, _, apellidos = autor.nombre.rpartition(" ")
        if nombre:                                 # "Homero" no tiene apellidos
            autor.nombre, autor.apellidos = nombre, apellidos
            autor.save()


def unir(apps, schema_editor):
    Autor = apps.get_model("catalogo", "Autor")
    for autor in Autor.objects.exclude(apellidos=""):
        autor.nombre, autor.apellidos = f"{autor.nombre} {autor.apellidos}", ""
        autor.save()


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0002_autor_apellidos")]
    operations = [migrations.RunPython(separar, reverse_code=unir)]
```

```text
$ dj migrate catalogo
  Applying catalogo.0003_separar_apellidos... OK
$ dj shell -v 0 -c "print(list(Autor.objects.values_list('nombre', 'apellidos')))"
[('Ursula K. Le', 'Guin'), ('Homero', '')]
$ dj migrate catalogo 0002
  Rendering model states... DONE
  Unapplying catalogo.0003_separar_apellidos... OK
$ dj shell -v 0 -c "print(list(Autor.objects.values_list('nombre', 'apellidos')))"
[('Ursula K. Le Guin', ''), ('Homero', '')]
```

Lo que tienes que ver:

- **Cambiar `models.py` no cambia la base de datos.** Hasta el `migrate`, la columna no existe y cualquier *query* falla.
- **`showmigrations` enseña lo que dice `django_migrations`**: `[X]` aplicada, `[ ]` pendiente. Prueba `dj sqlmigrate catalogo 0002` para ver el SQL. En SQLite reconstruye la tabla entera; en PostgreSQL es un `ALTER TABLE … ADD COLUMN "apellidos" varchar(200) DEFAULT '' NOT NULL` (y luego `DROP DEFAULT`).
- **`migrate catalogo 0002` va hacia atrás** ejecutando `unir`. Juega con ello: quita `reverse_code=unir` y repítelo. Falla con `IrreversibleError: Operation <RunPython …> in catalogo.0003_separar_apellidos is not reversible`. Y fíjate en "Ursula K. Le" + "Guin": separar nombres es una heurística, y las *data migrations* así se revisan con datos reales.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Archivo de *migration* en Git | El mismo cambio, en el mismo orden, en todos los entornos | `ALTER TABLE` a mano en cada base de datos y entornos que divergen |
| `django_migrations` | Saber qué se aplicó en **esta** base de datos | Aplicar dos veces o saltarse una |
| `dependencies` | El orden entre *migrations* (y entre *apps*) | Una FK a una tabla que aún no existe |
| `RunPython` + `apps.get_model` | Cambiar datos con el *model* tal como era en ese punto del historial | Con el *model* importado, la *migration* falla meses después, cuando el *model* cambie |
| `reverse_code` | Poder deshacer (`migrate app 000N`) | `IrreversibleError`: un *rollback* del *deployment* se queda a medias |
| `makemigrations --check` en CI | Nadie sube un cambio de *model* sin su *migration* | Producción con un *model* que no coincide con la tabla |
| *Expand → migrate → contract* | Cambios sin cortar el servicio | Errores 500 durante el *deployment* (columna que no existe para el código viejo) |
| `AddIndexConcurrently` | Crear un *index* sin bloquear escrituras | La tabla de movimientos bloqueada minutos en producción |
| `SeparateDatabaseAndState` | Cambiar lo que Django cree que hay sin tocar la tabla (o al revés) | Tener que borrar y recrear una tabla para mover un *model* |

### Dónde lo verás en Gastos

- **`finanzas/migrations/0002_categorias_hogares_existentes.py`** (módulo 72): una *data migration* que crea las categorías básicas en los hogares que ya existían, con `apps.get_model` y `bulk_create`.
- **`finanzas/migrations/0001_initial.py`** (módulo 72): activa las *extensions* de PostgreSQL `pg_trgm` y `unaccent` (`TrigramExtension()`, `UnaccentExtension()`) antes de crear los *indexes* que las usan (módulo 11).
- **`.github/workflows/ci.yml`** (módulos 66 y 71): `makemigrations --check --dry-run` hace fallar CI si falta una *migration*.
- **`infra/desplegar.sh`** (módulo 83): `docker compose run --rm migrate` aplica las *migrations* **con el código nuevo mientras el viejo sigue sirviendo**. Por eso cada *migration* tiene que ser compatible con el código anterior.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Borras tu <code>db.sqlite3</code> y ejecutas <code>makemigrations</code>. ¿Genera algo nuevo?</summary>

No (si los *models* no han cambiado). `makemigrations` compara con los **archivos** de *migrations*, no con la base de datos. Lo que necesitas es `migrate`, que crea todo desde la 0001 en la base de datos vacía.
</details>

<details>
<summary>2. Un compañero hace <code>git pull</code> y la app falla con <i>no such column</i>. ¿Qué le falta?</summary>

`migrate`. Los archivos ya los tiene (vinieron con el *pull*), pero su base de datos aún no los ha aplicado. `showmigrations` le enseñará los `[ ]` pendientes.
</details>

<details>
<summary>3. ¿Por qué una <i>data migration</i> usa <code>apps.get_model("catalogo", "Autor")</code> y no <code>from catalogo.models import Autor</code>?</summary>

Porque la *migration* se ejecutará también dentro de un año, en una base de datos nueva (CI, un compañero). Para entonces `models.py` puede tener campos que en ese punto del historial aún no existen, y la *query* fallaría. `apps.get_model` da el *historical model*: el *model* tal como era justo en esa *migration*.
</details>

<details>
<summary>4. Entrevista: "¿Cómo añades un campo obligatorio a una tabla de 50 millones de filas sin cortar el servicio?"</summary>

En varios pasos (*expand → migrate → contract*): añadirlo como `null=True` (o con `db_default`, que rellena la base de datos), desplegar código que ya lo escribe, rellenar los antiguos por lotes (un comando o una *task*, no dentro de la *migration*) y, en otro *deployment*, pasarlo a `null=False`. Si además lleva un *index*, `AddIndexConcurrently` (§4).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué es una *migration* y sus comandos (§1), las reglas de oro (§2), *data migrations* con `RunPython` y `RunSQL` (§3), *zero downtime* (§4), `SeparateDatabaseAndState` (§5), conflictos (§6), `squashmigrations` (§7) y *fixtures* (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué es una *migration*

Un archivo Python en `app/migrations/` que describe **un cambio en el *schema*** (o en los datos) como una lista de *operations*. Django guarda qué *migrations* se han aplicado en la tabla `django_migrations`.

```python
# catalogo/migrations/0003_libro_paginas.py
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("catalogo", "0002_autoria")]

    operations = [
        migrations.AddField(
            model_name="libro",
            name="paginas",
            field=models.PositiveIntegerField(null=True, blank=True),
        ),
    ]
```

- `makemigrations` **compara tus *models* con el estado que resulta de aplicar todas las *migrations*** (no con la base de datos) y genera las *operations* que faltan.
- `migrate` ejecuta las pendientes en orden de dependencias. En PostgreSQL cada *migration* va dentro de una *transaction*: o se aplica entera o no se aplica (si falla a mitad, no queda nada a medias).
- **Las *migrations* se versionan en Git** y forman parte del código: todos los entornos aplican exactamente las mismas.

```bash
uv run python manage.py makemigrations                 # todas las apps
uv run python manage.py makemigrations catalogo --name libro_paginas
uv run python manage.py migrate
uv run python manage.py migrate catalogo 0002          # volver atrás hasta la 0002
uv run python manage.py showmigrations
uv run python manage.py sqlmigrate catalogo 0003       # ver el SQL
uv run python manage.py makemigrations --check --dry-run   # en CI: falla si faltan migraciones
```

---

## 2. Reglas de oro

1. **Nunca edites una *migration* ya aplicada en otro entorno** (producción, la de un compañero). Crea una nueva.
2. **Revisa siempre la *migration* generada** antes de hacer *commit*: Django a veces interpreta un renombrado como "borrar y crear" (perdiendo datos). Si te pregunta "Did you rename…?", lee con atención.
3. **Una *migration*, un propósito**: separa *schema migrations* y *data migrations*.
4. **Comprueba en CI** con `makemigrations --check` que nadie olvidó generar una *migration*.
5. **Las *migrations* deben funcionar hacia atrás** cuando sea posible (`reverse_code`), para poder deshacer un *deployment*.

---

## 3. *Data migrations* con `RunPython`

Cuando cambias la forma de los datos, no solo el *schema*. Ejemplo: separar `nombre` del autor en `nombre` y `apellidos`.

```bash
uv run python manage.py makemigrations catalogo --empty --name separar_apellidos
```

```python
from django.db import migrations


def separar(apps, schema_editor):
    # ⚠️ Usa apps.get_model: el modelo "histórico" tal como era en ESTA migración
    Autor = apps.get_model("catalogo", "Autor")
    autores = list(Autor.objects.all())
    for autor in autores:
        partes = autor.nombre.rsplit(" ", 1)
        if len(partes) == 2:
            autor.nombre, autor.apellidos = partes
    Autor.objects.bulk_update(autores, ["nombre", "apellidos"], batch_size=1000)


def unir(apps, schema_editor):
    Autor = apps.get_model("catalogo", "Autor")
    for autor in Autor.objects.exclude(apellidos=""):
        autor.nombre = f"{autor.nombre} {autor.apellidos}"
        autor.apellidos = ""
        autor.save(update_fields=["nombre", "apellidos"])


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0003_autor_apellidos")]   # la que añadió el campo (número de ejemplo: el tuyo, con showmigrations)

    operations = [
        migrations.RunPython(separar, reverse_code=unir),
    ]
```

> ⛔ **Nunca importes tus *models* reales** (`from catalogo.models import Autor`) en una *migration*. El *model* actual puede tener campos que en ese punto del historial aún no existen, y la *migration* fallará en el futuro. Los métodos propios del *model* y los *custom managers* tampoco están disponibles en los *historical models* (salvo `use_in_migrations = True`: ese atributo en un *manager* lo copia a las *migrations* para que `apps.get_model(…).objects` lo tenga; lo usa el `UsuarioManager` del módulo 12).

`RunSQL` hace lo mismo con SQL:

```python
migrations.RunSQL(
    sql="CREATE EXTENSION IF NOT EXISTS pg_trgm;",
    reverse_sql=migrations.RunSQL.noop,
)
```

---

## 4. *Migrations* sin cortes de servicio (*zero downtime*)

En producción, durante un *deployment* conviven unos segundos (o minutos) **el código viejo y el nuevo** sobre la misma base de datos. Una *migration* "normal" puede romper el código viejo. El *pattern* para los cambios peligrosos es **expandir → migrar → contraer** (*expand → migrate → contract*), en varios *deployments*:

### Añadir una columna obligatoria

Si la añades directamente como `NOT NULL`, el código viejo, que sigue vivo durante el despliegue, hace `INSERT` sin esa columna y cada uno falla con `NotNullViolation`. Mientras convivan los dos códigos, **alguien tiene que poder hacer `INSERT` sin ella**:

```
Despliegue 1: AddField(null=True)                       ← el código viejo la ignora
              el código nuevo ya escribe el campo
              relleno de los antiguos, por lotes
Despliegue 2: AlterField(null=False)                    ← cuando todo tiene valor
```

El relleno va en un *management command* o en una *task* que se lanza tras el despliegue (lo explica "*Data migrations* de millones de filas", al final de esta sección); una *data migration* solo si son pocas filas.

O, mejor, añadirla con `db_default` (la BD rellena las filas existentes y las nuevas del código viejo).

### Renombrar una columna

Renombrar de golpe rompe el código viejo, que sigue usando el nombre antiguo:

```
Despliegue 1: añadir la columna nueva + escribir en las dos + copiar datos
Despliegue 2: leer de la nueva (sigue escribiendo en las dos)
Despliegue 3: dejar de escribir en la vieja (quitarla del model, no de la tabla)
Despliegue 4: borrar la columna vieja
```

Son cuatro, no tres, por la regla de la sección siguiente: dejar de usar una columna y borrarla van en *deployments* distintos. Si el 3 la borrara, el código del 2, que aún está vivo mientras se despliega, seguiría escribiendo en una columna que ya no existe.

### Borrar una columna

Si quitas el campo del *model* y ejecutas `makemigrations`, sale un `RemoveField` que **borra la columna** en el mismo despliegue: el código viejo, aún vivo, la sigue leyendo y escribiendo, y falla. Por eso se hace en dos:

| *Deployment* | Código | Base de datos |
|---|---|---|
| 1 | El *model* ya no tiene el campo. La *migration* lo quita solo del *state* con `SeparateDatabaseAndState` (§5, justo abajo: separa lo que Django cree que hay de lo que hay en la tabla) | Si era `NOT NULL`: `AlterField` con `db_default` o `null=True`, para que el código nuevo pueda insertar sin ella |
| 2 | — | Borrar la columna, con `RunSQL` (el campo ya no está en el *state*, §5) |

Es la regla de "añadir una columna obligatoria", al revés: mientras la columna exista, **alguien tiene que poder hacer `INSERT` sin ella**. Un `TextField(blank=True)` es `NOT NULL` sin `DEFAULT` en la BD (el `default` de Django vive en Python), así que, en cuanto el código deje de escribirla, cada `INSERT` fallaría con `NotNullViolation` hasta que se borre.

### *Indexes* en tablas grandes

En PostgreSQL, `CREATE INDEX` normal **bloquea las escrituras** de la tabla mientras se construye. Usa la versión *concurrent*:

```python
from django.contrib.postgres.operations import AddIndexConcurrently

class Migration(migrations.Migration):
    atomic = False      # CONCURRENTLY no puede ir en una transacción

    operations = [
        AddIndexConcurrently("prestamo", models.Index(fields=["fecha_limite"], name="prestamo_limite")),
    ]
```

`atomic = False` quita la *transaction* de §1 para esta *migration*. El precio: si falla a mitad, queda a medias (un *index* marcado `INVALID` que hay que borrar a mano antes de repetir). Por eso va sola, sin más *operations*.

### *Data migrations* de millones de filas

No hagas `for obj in Model.objects.all(): obj.save()` dentro de una *migration*: es lento y bloquea. Procesa **por lotes** (*batches*), o saca la *data migration* a un ***management command*** (módulo 19) o a una ***task* de Celery** que se ejecuta después del *deployment*.

---

## 5. `SeparateDatabaseAndState`

Permite que el ***state*** de Django (lo que cree que hay) y la **base de datos** (lo que hay de verdad) cambien por separado. Útil para mover un *model* de *app* sin recrear la tabla, o para quitar un campo del *model* sin borrar aún la columna:

```python
migrations.SeparateDatabaseAndState(
    state_operations=[migrations.RemoveField("libro", "campo_viejo")],
    database_operations=[],          # la columna sigue existiendo
)
```

La otra mitad llega en un *deployment* posterior. Para Django el campo ya no existe, así que un `RemoveField` no encuentra qué borrar (falla con `KeyError: 'campo_viejo'`). Se borra con SQL, que no toca el *state*:

```python
migrations.RunSQL(
    'ALTER TABLE catalogo_libro DROP COLUMN "campo_viejo"',
    reverse_sql=migrations.RunSQL.noop,   # deshacerla no recupera la columna ni sus datos
)
```

---

## 6. Conflictos y *dependencies*

- Si dos *branches* crean `0005_…` en la misma *app*, al juntarlas `migrate` falla con "Conflicting migrations". Se resuelve con `makemigrations --merge`, que crea una *merge migration* que depende de las dos (o renumerando una si aún no se ha desplegado).
- Las *migrations* de una *app* pueden depender de las de otra (por ejemplo, una FK a `usuarios.Usuario`): Django lo gestiona en `dependencies`.
- `run_before` fuerza que una *migration* se ejecute antes que otra de otra *app*: por ejemplo, una tuya que debe ir antes que una de una *app* de terceros que no puedes editar.

```text
0004 ─┬─ 0005_isbn (rama A) ────┬─ 0006_merge   dependencies = [("catalogo", "0005_isbn"), ("catalogo", "0005_paginas")]
      └─ 0005_paginas (rama B) ─┘
```

---

## 7. Compactar el historial: `squashmigrations`

Con los años una *app* acumula cientos de *migrations* y los tests tardan en crear la base de datos.

```bash
uv run python manage.py squashmigrations catalogo 0001 0040
```

Genera una *migration* que sustituye (`replaces = [...]`) a las 40. Los entornos que ya tenían aplicadas las antiguas siguen funcionando. Cuando **todos** los entornos han pasado por la versión con la *squashed migration*, puedes borrar las antiguas y quitar el `replaces`.

> ⚠️ Las `RunPython` no se pueden fusionar automáticamente: revísalas (a menudo ya no hacen falta: `RunPython(…, elidable=True)` marca la *operation* como prescindible y `squashmigrations` la descarta).

---

## 8. *Fixtures*: `dumpdata` y `loaddata`

Un *fixture* es un archivo (JSON, YAML, XML; XML, *Extensible Markup Language*) con datos para cargar en la base de datos.

```bash
uv run python manage.py dumpdata catalogo.Genero --indent 2 -o catalogo/fixtures/generos.json
uv run python manage.py loaddata generos           # busca en <app>/fixtures/
# --natural-primary: no escribe el pk (usa natural_key())
# --natural-foreign: escribe las FK como clave natural ("padre": ["Novela"]); loaddata las resuelve con get_by_natural_key()
# -e contenttypes -e auth.Permission: tablas que migrate ya crea en el destino; cargarlas duplicaría filas
uv run python manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission > backup.json
```

```json
[
  {"model": "catalogo.genero", "pk": 1, "fields": {"nombre": "Ciencia ficción", "padre": null}}
]
```

***Natural keys*** (claves naturales): en vez de depender de los `pk` (que cambian entre bases de datos), identificar objetos por un campo único:

```python
class GeneroManager(models.Manager):
    def get_by_natural_key(self, nombre):
        return self.get(nombre=nombre)

class Genero(models.Model):
    objects = GeneroManager()
    def natural_key(self):
        return (self.nombre,)
```

Cuándo usar cada cosa:

| Necesidad | Herramienta |
|---|---|
| Datos de referencia que el sistema **necesita** (géneros, categorías, *permissions* de *groups*) | *Data migration* (`RunPython`) — se aplica sola en todos los entornos |
| Datos de ejemplo para desarrollo | *Management command* de *seed* (módulo 19) con datos generados |
| Datos fijos para tests | *Factories* (módulo 31); los *fixtures* en tests son frágiles |
| Copias de datos entre entornos | `dumpdata`/`loaddata` con *natural keys* |

> ⚠️ `loaddata` no llama a `save()` del *model*: inserta directamente (los *signals* reciben `raw=True`).

---

## ❌ Errores típicos

- Editar *migrations* ya aplicadas en otros entornos.
- Importar *models* reales dentro de `RunPython`.
- Aceptar un "renombrado" que en realidad borra y crea la columna.
- Añadir un campo `NOT NULL` sin valor por defecto a una tabla grande en caliente.
- Crear *indexes* sin `CONCURRENTLY` en tablas grandes de producción.
- *Data migrations* sin `reverse_code` (no puedes deshacer el *deployment*).
- No ejecutar `makemigrations --check` en CI.

---

## 🏋️ Ejercicio

1. Añade a `Autor` el campo `apellidos = CharField(max_length=200, blank=True)`, genera la *migration* y escribe la *data migration* que separa `nombre` en `nombre` y `apellidos` (con `reverse_code`). Prueba a migrar hacia delante y hacia atrás.
2. Crea una *data migration* que inserte los géneros básicos (Novela, Ensayo, Poesía, Ciencia ficción con padre Novela, Infantil) si no existen.
3. Genera un *fixture* de géneros con *natural keys* y cárgalo en una base de datos vacía.
4. Escribe en un `.md` el plan, *deployment* a *deployment*, para renombrar `Libro.sinopsis` a `Libro.resumen` sin cortar el servicio.

<details>
<summary>Solución</summary>

> Los números de las *migrations* dependen de tu historial: si hiciste el ejercicio 4 del módulo 06 (`titulo_busqueda`), tus *migrations* de `catalogo` serán `0003_autor_apellidos`, `0004_separar_apellidos`… Pon en `dependencies` la que te haya generado `makemigrations` (`showmigrations catalogo` las lista).

**1.**

```bash
# tras añadir apellidos = models.CharField(max_length=200, blank=True) a Autor
uv run python manage.py makemigrations catalogo --name autor_apellidos
uv run python manage.py makemigrations catalogo --empty --name separar_apellidos
```

```python
# catalogo/migrations/0004_separar_apellidos.py
from django.db import migrations


def separar(apps, schema_editor):
    # ⚠️ Usa apps.get_model: el modelo "histórico" tal como era en ESTA migración
    Autor = apps.get_model("catalogo", "Autor")
    autores = list(Autor.objects.all())
    for autor in autores:
        partes = autor.nombre.rsplit(" ", 1)
        if len(partes) == 2:
            autor.nombre, autor.apellidos = partes
    Autor.objects.bulk_update(autores, ["nombre", "apellidos"], batch_size=1000)


def unir(apps, schema_editor):
    Autor = apps.get_model("catalogo", "Autor")
    for autor in Autor.objects.exclude(apellidos=""):
        autor.nombre = f"{autor.nombre} {autor.apellidos}"
        autor.apellidos = ""
        autor.save(update_fields=["nombre", "apellidos"])


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0003_autor_apellidos")]  # la que añadió el campo

    operations = [
        migrations.RunPython(separar, reverse_code=unir),
    ]
```

```text
$ uv run python manage.py migrate catalogo          # adelante
  ('Homero', '') · ('Ursula K. Le', 'Guin')
$ uv run python manage.py migrate catalogo 0003     # atrás
  ('Homero', '') · ('Ursula K. Le Guin', '')
```

Dos cosas que enseña la prueba:
- **`unir` también debe vaciar `apellidos`**: si no, al volver a la 0003 quedarían "Ursula K. Le Guin" *y* "Guin" (el campo sigue existiendo en la 0003; solo desaparece si vuelves a la 0002).
- **Separar nombres es heurística**: "Ursula K. Le Guin" queda en "Ursula K. Le" + "Guin". Las *data migrations* con reglas así se revisan **con datos reales** antes de desplegarlas (una *query* que liste los casos dudosos).

**2.**

```python
# catalogo/migrations/0005_generos_basicos.py
from django.db import migrations

GENEROS = [
    ("Novela", None),
    ("Ensayo", None),
    ("Poesía", None),
    ("Ciencia ficción", "Novela"),
    ("Infantil", None),
]


def crear_generos(apps, schema_editor):
    Genero = apps.get_model("catalogo", "Genero")
    for nombre, padre in GENEROS:
        padre_obj = Genero.objects.get(nombre=padre) if padre else None
        Genero.objects.get_or_create(nombre=nombre, defaults={"padre": padre_obj})


def borrar_generos(apps, schema_editor):
    Genero = apps.get_model("catalogo", "Genero")
    # al revés: primero los hijos (padre usa PROTECT) y solo los que no tengan libros
    for nombre, _ in reversed(GENEROS):
        Genero.objects.filter(nombre=nombre, libros__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("catalogo", "0004_separar_apellidos")]
    operations = [migrations.RunPython(crear_generos, reverse_code=borrar_generos)]
```

El orden de `GENEROS` importa al crear ("Novela" antes que "Ciencia ficción", que la usa como padre) y **al borrar, al revés**: `padre` usa `PROTECT`, así que hay que borrar las hijas primero.

> 🔎 **Las *data migrations* también se ejecutan en la BD de los tests.** Si en un test creas `Genero.objects.create(nombre="Ciencia ficción")`, a partir de ahora falla con *duplicate key value violates unique constraint*: el género ya existe. Por eso el test del módulo 07 usa `get_or_create`. Es una ventaja (los datos de referencia están siempre), pero hay que tenerlo en cuenta.

**3.** *Natural keys* en `Genero`:

```python
class GeneroManager(models.Manager):
    def get_by_natural_key(self, nombre):
        return self.get(nombre=nombre)


class Genero(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    padre = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="subgeneros"
    )

    objects = GeneroManager()

    def __str__(self):
        return self.nombre

    def natural_key(self):
        return (self.nombre,)

```

No cambia el *schema* (`makemigrations` → *No changes detected*).

```bash
mkdir -p catalogo/fixtures
uv run python manage.py dumpdata catalogo.Genero --natural-foreign --natural-primary --indent 2 -o catalogo/fixtures/generos.json
```

```json
[
{
  "model": "catalogo.genero",
  "fields": {
    "nombre": "Ciencia ficción",
    "padre": ["Novela"]
  }
}
]
```

Sin `pk`, y el padre referenciado **por nombre**: se puede cargar en cualquier base de datos. Comprobado con un test que vacía los géneros y carga el *fixture*:

```python
# catalogo/tests/test_migraciones.py
"""Ejercicio del módulo 10: la migración de datos y el fixture con claves naturales."""

import pytest
from django.core.management import call_command

from catalogo.models import Genero

pytestmark = pytest.mark.django_db


def test_la_migracion_crea_los_generos_basicos():
    # la BD de test se crea aplicando TODAS las migraciones, también las de datos
    assert Genero.objects.get(nombre="Ciencia ficción").padre.nombre == "Novela"
    assert Genero.objects.count() == 5


def test_fixture_con_claves_naturales_en_bd_vacia():
    Genero.objects.filter(padre__isnull=False).delete()
    Genero.objects.all().delete()
    call_command("loaddata", "generos", verbosity=0)  # busca catalogo/fixtures/generos.json
    hija = Genero.objects.get(nombre="Ciencia ficción")
    assert hija.padre == Genero.objects.get(
        nombre="Novela"
    )  # el padre se resuelve por nombre, no por pk
```

**4.** Plan para renombrar `Libro.sinopsis` → `Libro.resumen` sin cortar el servicio:

| *Deployment* | Código | Base de datos |
|---|---|---|
| 1 · Expandir | Añade `resumen` al *model*; **escribe en los dos** campos (en `save()`, en el *serializer*, en todo lo que guarde) y sigue **leyendo** de `sinopsis` | `AddField(resumen, TextField(blank=True, db_default=""))`: el código viejo, que no la conoce, sigue pudiendo insertar. Cuando ya no quede código viejo, un comando copia `sinopsis` → `resumen` por lotes |
| 2 · Cambiar la lectura | Lee de `resumen`; sigue escribiendo en los dos (el código del *deployment* 1 aún puede estar vivo durante el cambio) | — |
| 3 · Contraer | Quita `sinopsis` del *model* con `SeparateDatabaseAndState` (deja de escribirla) | En la misma *migration*, antes: `AlterField(sinopsis, TextField(blank=True, db_default=""))`. Sin ese `DEFAULT`, cada `INSERT` del código nuevo fallaría (`NotNullViolation`), porque la columna sigue ahí y es `NOT NULL` |
| 4 · Limpiar (cuando ya no quede código viejo) | — | `RunSQL('ALTER TABLE catalogo_libro DROP COLUMN "sinopsis"', reverse_sql=migrations.RunSQL.noop)`: un `RemoveField` fallaría, porque el campo ya no está en el *state* (§5) |

Entre cada paso, el código viejo y el nuevo funcionan con el *schema* que hay. Un `RenameField` directo rompería, durante el *deployment*, todas las instancias que aún ejecutan el código anterior.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Con qué compara `makemigrations` tus *models*?
2. ¿Por qué no se deben importar los *models* reales en una *migration*?
3. ¿Cómo añadirías un campo obligatorio a una tabla con millones de filas sin cortar el servicio?
4. ¿Qué hace `SeparateDatabaseAndState`?
5. ¿Cuándo usarías una *data migration* y cuándo un *fixture*?
