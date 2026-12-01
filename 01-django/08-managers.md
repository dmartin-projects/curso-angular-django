# 08 · Managers, QuerySets y lookups propios

> **Objetivo:** encapsular *queries* en *custom managers* y *custom QuerySets* para que la lógica de acceso a datos sea reutilizable y legible, crear *lookups* y *transforms* propios, y saber cuándo bajar a SQL directo (*raw SQL*).
>
> **Documentación oficial:** [Managers](https://docs.djangoproject.com/en/6.1/topics/db/managers/) · [Custom lookups](https://docs.djangoproject.com/en/6.1/howto/custom-lookups/) · [Performing raw SQL queries](https://docs.djangoproject.com/en/6.1/topics/db/sql/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 07: el resto de este módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

"Libros disponibles" (que tienen al menos un ejemplar libre) aparece en muchos sitios de la biblioteca: el listado, la API, el buscador, el email semanal de novedades. En cada uno alguien escribió su versión:

```python
Libro.objects.filter(ejemplares__estado="disponible").distinct()   # la view del listado
Libro.objects.filter(ejemplares__estado="disponible")              # la API… sin distinct(): duplicados
```

Pasan tres cosas:

1. **La regla cambia y hay que buscarla.** Mañana "disponible" también excluye los ejemplares reservados. Hay que encontrar las diez copias, y siempre se escapa una.
2. **Las copias divergen.** Una lleva `distinct()` y otra no; el listado dice 40 libros y la API 52.
3. **La *view* sabe demasiado.** Para leer `lista_libros` tienes que entender `JOIN`s y estados de ejemplares, cuando lo que hace es "dame los disponibles de este autor".

**La solución es darle nombre a la *query*** y escribirla una sola vez, en el *model*: `Libro.objects.disponibles()`. Este módulo te da las piezas: el ***custom QuerySet*** (métodos con nombre que se encadenan), el ***custom manager*** (cambia el punto de partida o añade métodos que no se encadenan), los ***custom lookups*** (tu propio `__algo`) y, cuando el ORM no llega, **SQL directo sin *SQL injection***.

### La idea en una imagen: la puerta y el pasillo

![Libro.objects devuelve un LibroQuerySet y sus métodos se encadenan](img/08-manager-queryset.svg)

- `Libro.objects` es el ***manager***: la puerta por la que entra toda *query* del *model*. Su `get_queryset()` fabrica el `QuerySet` de partida.
- Si ese `QuerySet` es **tuyo** (`LibroQuerySet`), cada método devuelve otro `LibroQuerySet`. Por eso `de("Herbert").disponibles()` y `disponibles().de("Herbert")` funcionan, y también `autor.libros.disponibles()`.
- Un método que pones **solo en el *manager*** está en la puerta, no en el pasillo: tras un `filter()` ya no existe. Sirve para cosas que empiezan de cero (`crear_lote()`, `create_user()`).
- **Lo normal es `QuerySet` propio + `as_manager()`**. Un *manager* propio solo cuando quieres cambiar el punto de partida (`get_queryset()`).

Piénsalo como la **carta de un restaurante**: en vez de explicarle al cocinero la receta cada vez ("pasta, nata, huevo, panceta, sin ajo…"), pides "una carbonara". Si la receta cambia, cambia en la cocina, no en cada mesa.

| | `QuerySet` propio + `as_manager()` | *Manager* propio | `Manager.from_queryset(QS)` |
|---|---|---|---|
| Para | *Queries* con nombre: `disponibles()`, `del_mes()` | Cambiar el `QuerySet` de partida, métodos "de fábrica" | Las dos cosas |
| ¿Se encadena? | **Sí**, en cualquier orden | No (solo `Libro.objects.metodo()`) | Sí, los del `QuerySet` |
| Ejemplo | `LibroQuerySet` | `EjemplarManager` (sin bajas), `UsuarioManager.create_user()` | `PrestamoManager` (`select_related` siempre) |

Cambiar el punto de partida tiene un precio. El **primer *manager*** que declaras es el ***default manager***, y Django lo usa en sitios que no ves:

![Dónde se aplica el filtro del default manager y dónde no](img/08-default-manager.svg)

### Pruébalo: una *query* con nombre y un *manager* que oculta filas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/08-managers/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `managers.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/08-managers && cd ~/cursos/labs/08-managers
# crea managers.py con el código de abajo
uv run --with "django==6.1.*" python managers.py
```

```python
# managers.py — Django en un solo archivo, SQLite en memoria
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "biblio"

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["__main__.Biblio"])
django.setup()
from django.db import connection, models

class LibroQuerySet(models.QuerySet):                  # queries con nombre, encadenables
    def disponibles(self):
        return self.filter(ejemplares__estado="disponible").distinct()

    def de(self, autor):
        return self.filter(autor=autor)

class Libro(models.Model):
    titulo = models.CharField(max_length=100)
    autor = models.CharField(max_length=100)
    objects = LibroQuerySet.as_manager()

class EjemplarManager(models.Manager):                 # cambia el QuerySet de partida
    def get_queryset(self):
        return super().get_queryset().exclude(estado="baja")

class Ejemplar(models.Model):
    libro = models.ForeignKey(Libro, on_delete=models.CASCADE, related_name="ejemplares")
    estado = models.CharField(max_length=12)
    objects = EjemplarManager()                        # el primero declarado: default manager
    todos = models.Manager()

class Prestamo(models.Model):
    ejemplar = models.ForeignKey(Ejemplar, on_delete=models.CASCADE)

with connection.schema_editor() as editor:
    for modelo in (Libro, Ejemplar, Prestamo):
        editor.create_model(modelo)
dune = Libro.objects.create(titulo="Dune", autor="Herbert")
hijos = Libro.objects.create(titulo="Hijos de Dune", autor="Herbert")
Ejemplar.objects.create(libro=dune, estado="disponible")
Ejemplar.objects.create(libro=hijos, estado="prestado")
roto = Ejemplar.objects.create(libro=dune, estado="baja")
Prestamo.objects.create(ejemplar=roto)

print("1)", Libro.objects.de("Herbert").disponibles().values_list("titulo", flat=True))
print("2) Ejemplar.objects:", Ejemplar.objects.count(), "| Ejemplar.todos:", Ejemplar.todos.count())
print("3) dune.ejemplares (reverse):", dune.ejemplares.count())
print("4) prestamo.ejemplar (FK):", Prestamo.objects.get().ejemplar.estado)
```

```text
1) <LibroQuerySet ['Dune']>
2) Ejemplar.objects: 2 | Ejemplar.todos: 3
3) dune.ejemplares (reverse): 1
4) prestamo.ejemplar (FK): baja
```

Lo que tienes que ver:

- **El tipo es `LibroQuerySet`, no `QuerySet`.** Por eso, tras `de()`, sigue existiendo `disponibles()`.
- **El filtro del *default manager* se cuela en las *reverse relations***: Dune tiene dos ejemplares y `dune.ejemplares.count()` dice 1. En cambio, `prestamo.ejemplar` (la FK "hacia delante") usa el ***base manager***, que no filtra, y encuentra el ejemplar de baja.
- Juega con ello: cambia `class LibroQuerySet(models.QuerySet)` por `class LibroQuerySet(models.Manager)` y `objects = LibroQuerySet.as_manager()` por `objects = LibroQuerySet()`. El punto 1 falla con `AttributeError: 'QuerySet' object has no attribute 'disponibles'`: los métodos del *manager* no se encadenan.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `QuerySet` propio | Una regla de negocio ("disponible", "del mes") escrita una vez y con nombre del dominio | Copias de la misma *query* en cada *view*, que divergen con el tiempo |
| `as_manager()` | Que `Libro.objects` exponga los métodos del `QuerySet` | `objects` es un `Manager` normal y `Libro.objects.disponibles()` no existe |
| `get_queryset()` en un *manager* | Cambiar el punto de partida: `select_related` siempre, ocultar bajas | Repetir ese filtro o ese `select_related` en todas partes |
| Un segundo *manager* sin filtro (`todos`) | Acceso a **todas** las filas (admin, auditoría, scripts) | Filas que nadie puede ver ni arreglar |
| *Soft delete* con `UniqueConstraint(condition=…)` | "Borrar" sin perder el dato | El registro "borrado" sigue ocupando el `unique` y no puedes volver a crearlo |
| *Custom lookup* / *transform* | Una comparación propia reutilizable (`__ne`, `__longitud`) | `extra()` o SQL suelto repetido |
| `raw()` / `cursor.execute()` con `%s` | Lo que el ORM no expresa (CTE, *Common Table Expression*; `LATERAL`), **con parámetros** | Con f-strings: *SQL injection* |

### Dónde lo verás en Gastos

- **`finanzas/querysets.py`** (módulo 72): `MovimientoQuerySet` con `del_hogar()`, `del_mes()`, `gastos()`, `buscar()`, `con_detalle()`…, montado con `objects = MovimientoQuerySet.as_manager()` en `finanzas/models.py`. El dashboard (`finanzas/dashboard.py`, módulo 77) se lee como una frase: `Movimiento.objects.del_hogar(hogar).del_mes(mes)` y luego `.gastos()`.
- **`informes/services.py`** (módulo 78) reutiliza `del_hogar(hogar)…con_detalle()`: la misma regla que el dashboard, sin copiarla.
- **`usuarios/managers.py`** (módulo 71; lo construyes en el 12): `UsuarioManager(BaseUserManager)` con `create_user()`/`create_superuser()`, el ejemplo clásico de método que **no** se encadena.
- En la biblioteca de prácticas: `LibroQuerySet` en `catalogo/models.py`, `PrestamoManager` (con `from_queryset`) en `prestamos/models.py`, el *lookup* `__ne` en `core/lookups.py` y el SQL directo en `prestamos/consultas.py`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Escribes <code>Prestamo.objects.filter(socio=ana).vencidos()</code> y falla con <code>AttributeError</code>. ¿Qué has hecho mal al definir <code>vencidos()</code>?</summary>

Lo has puesto en el *manager* (`PrestamoManager`) en vez de en el `QuerySet`. `filter()` devuelve un `QuerySet`, que no tiene ese método. Muévelo a `PrestamoQuerySet` y usa `as_manager()` o `Manager.from_queryset(PrestamoQuerySet)`.
</details>

<details>
<summary>2. Quieres que el código normal no vea los movimientos borrados (<i>soft delete</i>), pero el admin sí. ¿Cómo declaras los <i>managers</i>?</summary>

Dos *managers*: `objects` filtra los borrados y otro (`todos`) no filtra. Como el admin usa el *default manager*, sobrescribe `get_queryset()` en el `ModelAdmin` para usar `Movimiento.todos`. Alternativa más segura: `objects` sin filtro y un *manager* con nombre (`Movimiento.vivos`) para el código normal.
</details>

<details>
<summary>3. Entrevista: "¿<code>raw()</code> es inseguro?"</summary>

No por sí mismo. Es inseguro **construir el SQL con los datos del usuario** (f-strings, `%`, `+`). Con `raw("… WHERE titulo = %s", [q])` el *driver* envía el valor como parámetro y nunca se interpreta como SQL.
</details>

<details>
<summary>4. ¿Por qué meter <code>select_related</code> en el <code>get_queryset()</code> de <code>PrestamoManager</code> y no en cada <i>view</i>?</summary>

Porque casi todos los usos de un préstamo necesitan el libro y el socio: así ninguna *view* se olvida y no aparece el problema N+1 (módulo 09). El precio: el `JOIN` se hace también cuando no los necesitas (por ejemplo, al recorrer préstamos solo para mirar su `estado`).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué es un *manager* (§1), `QuerySet` propio y `as_manager()` (§2), *manager* propio, `from_queryset` y el cuidado con el *default manager* (§3), *soft delete* (§4), *custom lookups* y *transforms* (§5) y SQL directo (§6). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué es un *manager*

`Libro.objects` es un ***manager***: la puerta de entrada a las *queries* de un *model*. Cada vez que llamas a `Libro.objects.filter(...)`, el *manager* crea un `QuerySet`.

Si escribes `Libro.objects.filter(ejemplares__estado="disponible").distinct()` en diez sitios, cuando cambie la regla tendrás que cambiar diez sitios. La solución es **darle nombre a la *query***.

---

## 2. *Custom* `QuerySet` + `as_manager()` (la forma recomendada)

```python
# catalogo/models.py
from django.db import models
from django.db.models import Count, Exists, OuterRef, Q


class LibroQuerySet(models.QuerySet):
    def disponibles(self):
        hay_disponible = Ejemplar.objects.filter(libro=OuterRef("pk"), estado=Ejemplar.Estado.DISPONIBLE)
        # Exists en vez de JOIN + distinct() (módulo 07 §8): no duplica filas y se combina con annotate
        return self.filter(Exists(hay_disponible))

    def de_autor(self, slug: str):
        return self.filter(autores__slug=slug).distinct()

    def buscar(self, texto: str):
        return self.filter(Q(titulo__icontains=texto) | Q(autores__nombre__icontains=texto)).distinct()

    def con_estadisticas(self):
        return self.annotate(
            n_ejemplares=Count("ejemplares", distinct=True),
            n_prestamos=Count("ejemplares__prestamos", distinct=True),
        )

    def para_listado(self):
        """Todo lo que necesita la vista de listado, optimizado."""
        return self.prefetch_related("autores", "generos").con_estadisticas()


class Libro(ModeloConFechas):
    ...
    objects = LibroQuerySet.as_manager()
```

Los métodos **se encadenan** porque cada uno devuelve un `QuerySet` del mismo tipo:

```python
Libro.objects.disponibles().de_autor("herbert").para_listado().order_by("titulo")
autor.libros.disponibles()          # también funciona desde relaciones
```

> 💡 Esto es la *layer* de *repository* de una *hexagonal architecture*, pero sin ceremonia: la *query* tiene un nombre del dominio (`disponibles`) y la *view* no conoce los detalles.

---

## 3. *Custom manager*

Un *manager* propio sirve para **cambiar el `QuerySet` base** o añadir métodos que no tienen sentido encadenados (crear objetos con lógica, por ejemplo).

Este primer ejemplo es para ver el mecanismo: **no lo añadas a la biblioteca**. Esconder las bajas en el *manager* por defecto tiene un coste que verás enseguida (la regla práctica del final de esta sección).

```python
class EjemplarManager(models.Manager):
    def get_queryset(self):
        # Por defecto, nunca mostrar ejemplares dados de baja
        return super().get_queryset().exclude(estado="baja")

    def crear_lote(self, libro, cantidad: int, prefijo: str):
        return self.bulk_create(  # un solo INSERT para todos (módulo 09)
            Ejemplar(libro=libro, codigo=f"{prefijo}-{i:04d}") for i in range(1, cantidad + 1)
        )


class Ejemplar(ModeloConFechas):
    ...
    objects = EjemplarManager()            # el que usará todo el código
    todos = models.Manager()               # acceso sin filtrar (admin, auditoría)
```

### Combinar *manager* y `QuerySet`: `from_queryset`

`Manager.from_queryset(QS)` fabrica una clase *manager* que copia los métodos de `QS`. Heredas de ella (por eso la sintaxis rara de heredar del resultado de una llamada) para poder sobrescribir además `get_queryset()`. `QS.as_manager()` es el atajo cuando no necesitas tocar `get_queryset()`.

```python
class PrestamoQuerySet(models.QuerySet):
    def activos(self):
        return self.filter(estado=Prestamo.Estado.ACTIVO)

    def vencidos(self):
        return self.activos().filter(fecha_limite__lt=timezone.now())

    def de_socio(self, socio):
        return self.filter(socio=socio)


class PrestamoManager(models.Manager.from_queryset(PrestamoQuerySet)):
    def get_queryset(self):
        return super().get_queryset().select_related("ejemplar__libro", "socio")


class Prestamo(ModeloConFechas):
    ...
    objects = PrestamoManager()
```

### ⚠️ Cuidado con filtrar en `get_queryset` del *manager* por defecto

El **primer *manager*** declarado (o el indicado en `Meta.default_manager_name`) es el *default manager*: lo usan `dumpdata`, `Model._default_manager` y las ***reverse relations*** (`libro.ejemplares` se construye con su clase). Si filtra filas (como `EjemplarManager` excluyendo bajas), esos objetos "desaparecen" en algunos contextos: `dune.ejemplares.count()` no cuenta los de baja (§0). La FK "hacia delante" (`prestamo.ejemplar`), en cambio, usa el ***base manager***, un `models.Manager` sin filtrar, y sí los encuentra. Opciones:

- Que el *manager* por defecto no filtre y crear otro con nombre (`Ejemplar.activos`).
- O declarar `Meta.default_manager_name = "todos"`: `Ejemplar.objects` sigue filtrando cuando lo usas tú, pero las *reverse relations* y `dumpdata` ven todas las filas. `Meta.base_manager_name` no sirve para esto: solo cambia el *manager* de la FK hacia delante, que ya no filtraba (🔎 comprobado con Django 6.1).

> Regla práctica: **no ocultes filas en el *manager* por defecto** salvo que sea una decisión de negocio clara (por ejemplo, *soft delete*) y lo documentes.

---

## 4. El *pattern* *soft delete*

Un caso típico de *manager* propio: marcar como borrado en vez de borrar.

```python
class SoftDeleteQuerySet(models.QuerySet):
    def delete(self):
        return self.update(eliminado=timezone.now())

    def hard_delete(self):
        return super().delete()

    def vivos(self):
        return self.filter(eliminado__isnull=True)


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(eliminado__isnull=True)


class SoftDeleteModel(models.Model):
    eliminado = models.DateTimeField(null=True, blank=True, editable=False)

    objects = SoftDeleteManager()
    todos = models.Manager.from_queryset(SoftDeleteQuerySet)()

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False):
        self.eliminado = timezone.now()
        self.save(update_fields=["eliminado"])
```

Hay dos `delete()` porque son dos caminos distintos: `qs.delete()` no llama al `delete()` de cada objeto. En uso:

```python
# si Multa heredara de SoftDeleteModel (en la biblioteca no lo hace)
multa.delete()                                  # Model.delete(): marca eliminado, no borra
Multa.objects.filter(pagada=True).delete()      # QuerySet.delete(): un solo UPDATE
Multa.objects.count()                           # no cuenta las marcadas
Multa.todos.count()                             # sí las cuenta
Multa.todos.filter(pk=multa.pk).hard_delete()   # DELETE de verdad
```

Aquí `objects` filtra a propósito: es la excepción a la regla de §3, una decisión de negocio documentada. Las consecuencias son las de §3: las *reverse relations* tampoco ven los borrados, y como nada se borra de verdad, los `CASCADE` no se ejecutan.

> ⚠️ El *soft delete* complica las *unique constraints* (un registro "borrado" sigue ocupando el `unique`). Se resuelve con `UniqueConstraint(..., condition=Q(eliminado__isnull=True))`.

---

## 5. *Custom lookups*

Un *lookup* es lo que va tras `__` en un *filter* (`__icontains`, `__gt`). Puedes crear los tuyos:

```python
# core/lookups.py
from django.db.models import CharField, Lookup, TextField


class NoEs(Lookup):
    """campo__ne=valor  →  campo <> valor"""
    lookup_name = "ne"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = self.process_lhs(compiler, connection)
        rhs, rhs_params = self.process_rhs(compiler, connection)
        return f"{lhs} <> {rhs}", (*lhs_params, *rhs_params)   # params como tupla (Django 6.0+)


CharField.register_lookup(NoEs)
TextField.register_lookup(NoEs)
```

```python
# core/apps.py
class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from . import lookups  # noqa: F401  ← registra los lookups al arrancar
```

```python
Libro.objects.filter(titulo__ne="Dune")
```

`lhs` (*left-hand side*) es la columna, ya escrita en SQL (`"catalogo_libro"."titulo"`); `rhs`, el valor, que llega como `%s` con su parámetro aparte (nunca pegado en el SQL). `compiler` y `connection` son los que construyen la *query* para la base de datos activa. El resultado es `"catalogo_libro"."titulo" <> %s` con los parámetros `('Dune',)`.

¿No es esto `exclude(titulo="Dune")`? Casi: `exclude` genera `NOT ("catalogo_libro"."titulo" = %s)`, y para un campo sin `NULL` da lo mismo. El *lookup* propio sirve para aprender el mecanismo y para operadores que el ORM no tiene.

### *Transforms*

Un *transform* convierte el valor antes de comparar (como `__year` o `__date`, que ya vienen; `Lower` se puede registrar igual: `CharField.register_lookup(Lower)` → `titulo__lower`) y permite encadenar *lookups* detrás:

```python
from django.db.models import IntegerField, Transform

class LongitudTitulo(Transform):
    lookup_name = "longitud"
    function = "LENGTH"
    output_field = IntegerField()

CharField.register_lookup(LongitudTitulo)
```

```python
Libro.objects.filter(titulo__longitud__gt=40)
```

> 📝 Desde Django 6.0, `as_sql()` debe devolver los parámetros como **tupla**. Si mantienes código para varias versiones, desempaquétalos: `params = (*lhs_params, *rhs_params)`.

---

## 6. SQL directo: cuándo y cómo

Primero agota el ORM: `annotate`, `Subquery`, `Window`, funciones… cubren casi todo. Baja a SQL cuando:

- La *query* usa algo que el ORM no expresa (CTE recursivas, `LATERAL`, funciones muy específicas). Una CTE (*common table expression*) es una subconsulta con nombre: `WITH por_mes AS (…) SELECT … FROM por_mes`. `LATERAL` deja que una subconsulta del `FROM` use columnas de las tablas anteriores.
- Hay un problema de *performance* demostrado y la versión SQL es claramente mejor.

### `raw()`: SQL que devuelve instancias del *model*

```python
libros = Libro.objects.raw(
    """
    SELECT l.*, COUNT(p.id) AS n_prestamos
    FROM catalogo_libro l
    LEFT JOIN catalogo_ejemplar e ON e.libro_id = l.id
    LEFT JOIN prestamos_prestamo p ON p.ejemplar_id = e.id
    WHERE l.publicado >= %s
    GROUP BY l.id
    ORDER BY n_prestamos DESC
    """,
    [date(2000, 1, 1)],
)
for libro in libros:
    print(libro.titulo, libro.n_prestamos)
```

- La *query* tiene que incluir la *primary key* (aquí con `l.*`): sin ella, `raw()` no puede construir las instancias.
- Las columnas que no son del *model* (`n_prestamos`) aparecen como atributos de cada instancia.

### `connection.cursor()`: SQL sin *model*

```python
from django.db import connection

def resumen_mensual() -> list[dict]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            WITH por_mes AS (
                SELECT date_trunc('month', fecha_inicio) AS mes, COUNT(*) AS total
                FROM prestamos_prestamo
                GROUP BY 1
            )
            SELECT mes, total, SUM(total) OVER (ORDER BY mes) AS acumulado
            FROM por_mes ORDER BY mes
            """
        )
        columnas = [c.name for c in cursor.description]
        return [dict(zip(columnas, fila)) for fila in cursor.fetchall()]
```

(Esto resuelve el "acumulado sobre meses agregados" que el ORM no permitía en el módulo 07.)

### `RawSQL` dentro de una *query* del ORM

```python
from django.db.models.expressions import RawSQL

Libro.objects.annotate(puntuacion=RawSQL("similarity(titulo, %s)", ["dune"]))   # similarity necesita pg_trgm (módulo 11)
```

> ⛔ **Nunca** construyas SQL con f-strings o `%` con datos del usuario: `f"WHERE titulo = '{q}'"` es una *SQL injection*. Pasa siempre los valores como **parámetros** (`%s` + lista), y el *driver* los escapa. El `%s` de los ejemplos no es el formato de Python (`"… %s" % q`, prohibido): es el marcador que el *driver* rellena con la lista de parámetros.

---

## ❌ Errores típicos

- Repetir la misma *query* en varias *views* en vez de nombrarla en el `QuerySet`.
- Métodos de **`QuerySet`** que devuelven listas (rompen el *chaining*): devuelve siempre `QuerySet`. Los métodos de fábrica del *manager* (`crear_lote`, `create_user`) sí devuelven objetos: no se encadenan.
- Filtrar filas en el *manager* por defecto y que luego "desaparezcan" objetos en relaciones.
- SQL directo con datos interpolados.
- Bajar a SQL antes de intentar `Subquery`/`Window`.

---

## 🏋️ Ejercicio

1. Crea `LibroQuerySet` con `disponibles()`, `de_autor(slug)`, `buscar(texto)` y `para_listado()`, y úsalo en las *views* de los módulos 03-04.
2. Crea `PrestamoManager` con `from_queryset` y los métodos `activos()`, `vencidos()` y `de_socio(socio)`. Comprueba en el `shell` que `Prestamo.objects.vencidos().de_socio(u)` funciona.
3. Registra el lookup `__ne` y úsalo.
4. Escribe `resumen_mensual()` con SQL directo y compáralo con lo que puedes sacar con el ORM.

<details>
<summary>Solución</summary>

**1.** En `catalogo/models.py`, antes de `Libro` (usa `Ejemplar`, definido más abajo, pero solo al **ejecutarse** el método, cuando ya existe):

```python
from django.db.models import Count, Exists, OuterRef, Q

class LibroQuerySet(models.QuerySet):
    def disponibles(self):
        hay_disponible = Ejemplar.objects.filter(
            libro=OuterRef("pk"), estado=Ejemplar.Estado.DISPONIBLE
        )
        return self.filter(Exists(hay_disponible))

    def de_autor(self, slug: str):
        return self.filter(autores__slug=slug).distinct()

    def buscar(self, texto: str):
        return self.filter(
            Q(titulo__icontains=texto) | Q(autores__nombre__icontains=texto)
        ).distinct()

    def con_estadisticas(self):
        return self.annotate(
            n_ejemplares=Count("ejemplares", distinct=True),
            n_prestamos=Count("ejemplares__prestamos", distinct=True),
        )

    def para_listado(self):
        """Todo lo que necesita la vista de listado, optimizado."""
        return self.prefetch_related("autores", "generos").con_estadisticas()



class Libro(ModeloConFechas):
    ...
    objects = LibroQuerySet.as_manager()
```

Y las *views* dejan de saber cómo se busca:

```python
# catalogo/views.py → lista_libros  (y lo mismo en FiltrosLibroMixin.get_queryset)
libros = Libro.objects.para_listado().order_by("titulo")
if q := request.GET.get("q"):
    libros = libros.buscar(q)            # ahora busca también por autor
if autor := request.GET.get("autor"):
    libros = libros.de_autor(autor)
```

`makemigrations` dice *No changes detected*: un *manager* no cambia el *schema*.

**2.** En `prestamos/models.py` (con `from django.utils import timezone`):

```python
class PrestamoQuerySet(models.QuerySet):
    def activos(self):
        return self.filter(estado=Prestamo.Estado.ACTIVO)

    def vencidos(self):
        return self.activos().filter(fecha_limite__lt=timezone.now())

    def de_socio(self, socio):
        return self.filter(socio=socio)


class PrestamoManager(models.Manager.from_queryset(PrestamoQuerySet)):
    def get_queryset(self):
        return super().get_queryset().select_related("ejemplar__libro", "socio")



class Prestamo(ModeloConFechas):
    ...
    objects = PrestamoManager()
```

**3.** El *lookup* y el *transform* de la sección 5 en `core/lookups.py`, importados desde `CoreConfig.ready()`.

**4.**

```python
# prestamos/consultas.py
from django.db import connection
from django.db.models import Count
from django.db.models.functions import TruncMonth

from .models import Prestamo


def resumen_mensual() -> list[dict]:
    """Préstamos por mes y acumulado, en SQL (CTE + window function sobre el agregado)."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            WITH por_mes AS (
                SELECT date_trunc('month', fecha_inicio) AS mes, COUNT(*) AS total
                FROM prestamos_prestamo
                GROUP BY 1
            )
            SELECT mes, total, SUM(total) OVER (ORDER BY mes) AS acumulado
            FROM por_mes ORDER BY mes
            """
        )
        columnas = [c.name for c in cursor.description]
        return [dict(zip(columnas, fila, strict=True)) for fila in cursor.fetchall()]


def resumen_mensual_orm() -> list[dict]:
    """Lo mismo con el ORM: agrega en la BD y acumula en Python (módulo 07, sección 10)."""
    filas = (
        Prestamo.objects.annotate(mes=TruncMonth("fecha_inicio"))
        .values("mes")
        .annotate(total=Count("id"))
        .order_by("mes")
    )
    acumulado = 0
    resultado = []
    for fila in filas:
        acumulado += fila["total"]
        resultado.append({**fila, "acumulado": acumulado})
    return resultado
```

La versión SQL hace el acumulado en la BD con una *window function* sobre el resultado del `GROUP BY` (lo que el ORM no permite, módulo 07); la del ORM agrega en la BD y acumula en Python. Para unos cientos de meses, las dos sirven; la del ORM es más fácil de mantener y no depende del nombre de las tablas.

Comprobado todo con tests:

```python
# prestamos/tests/test_consultas.py
"""Ejercicio del módulo 08: querysets, manager, lookup y SQL directo."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from catalogo.models import Autor, Ejemplar, Libro
from prestamos.consultas import resumen_mensual, resumen_mensual_orm
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
UTC = ZoneInfo("UTC")


@pytest.fixture
def biblioteca():
    herbert = Autor.objects.create(nombre="Frank Herbert", slug="herbert")
    dune = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    dune.autores.add(herbert)
    hijos = Libro.objects.create(titulo="Hijos de Dune", isbn="9788497593809")
    hijos.autores.add(herbert)
    Ejemplar.objects.create(libro=dune, codigo="D1")
    Ejemplar.objects.create(libro=hijos, codigo="H1", estado="prestado")
    return dune, hijos


def test_libro_queryset_encadenable(biblioteca):
    dune, hijos = biblioteca
    assert list(Libro.objects.disponibles()) == [dune]
    assert Libro.objects.de_autor("herbert").count() == 2
    assert list(Libro.objects.disponibles().de_autor("herbert").buscar("dune")) == [dune]
    assert Libro.objects.buscar("HERBERT").count() == 2  # título o autor, sin duplicados
    herbert = Autor.objects.get(slug="herbert")
    assert list(herbert.libros.disponibles()) == [dune]  # también desde relaciones
    libro = Libro.objects.para_listado().get(pk=dune.pk)
    assert (libro.n_ejemplares, libro.n_prestamos) == (1, 0)


def test_prestamo_manager(biblioteca):
    dune, _ = biblioteca
    ana = Usuario.objects.create_user("ana@example.com")
    luis = Usuario.objects.create_user("luis@example.com")
    ejemplar = dune.ejemplares.get()
    ahora = timezone.now()
    vencido = Prestamo.objects.create(
        ejemplar=ejemplar,
        socio=ana,
        fecha_inicio=ahora - timedelta(days=30),
        fecha_limite=ahora - timedelta(days=9),
    )
    Prestamo.objects.filter(pk=vencido.pk).update(estado="devuelto", fecha_devolucion=ahora)
    en_plazo = Prestamo.objects.create(
        ejemplar=ejemplar, socio=luis, fecha_limite=ahora + timedelta(days=21)
    )
    assert list(Prestamo.objects.activos()) == [en_plazo]
    assert list(Prestamo.objects.vencidos()) == []
    # ahora el de ana sigue activo y fuera de plazo (y el de luis, devuelto)
    Prestamo.objects.filter(pk=en_plazo.pk).update(
        estado="devuelto", fecha_devolucion=timezone.now()
    )
    Prestamo.objects.filter(pk=vencido.pk).update(estado="activo", fecha_devolucion=None)
    assert list(Prestamo.objects.vencidos().de_socio(ana)) == [vencido]
    assert list(Prestamo.objects.vencidos().de_socio(luis)) == []
    # el manager ya trae libro y socio en la misma consulta
    with CaptureQueriesContext(connection) as consultas:
        p = Prestamo.objects.get(pk=vencido.pk)
        assert (p.ejemplar.libro.titulo, str(p.socio)) == ("Dune", "ana@example.com")
    assert len(consultas) == 1


def test_lookup_ne_y_transformacion(biblioteca):
    assert list(Libro.objects.filter(titulo__ne="Dune").values_list("titulo", flat=True)) == [
        "Hijos de Dune"
    ]
    assert Libro.objects.filter(titulo__longitud__gt=4).count() == 1


def test_resumen_mensual_sql_y_orm_coinciden(biblioteca):
    dune, _ = biblioteca
    ejemplar = dune.ejemplares.get()
    socio = Usuario.objects.create_user("ana@example.com")
    for mes, cantidad in [(1, 2), (2, 1), (4, 3)]:
        for _ in range(cantidad):
            inicio = datetime(2026, mes, 10, tzinfo=UTC)
            Prestamo.objects.create(
                ejemplar=ejemplar,
                socio=socio,
                fecha_inicio=inicio,
                fecha_limite=inicio + timedelta(days=21),
                estado="devuelto",
            )
    sql = resumen_mensual()
    assert [(f["mes"].month, f["total"], f["acumulado"]) for f in sql] == [
        (1, 2, 2),
        (2, 1, 3),
        (4, 3, 6),
    ]
    orm = resumen_mensual_orm()
    assert [(f["mes"].month, f["total"], f["acumulado"]) for f in orm] == [
        (1, 2, 2),
        (2, 1, 3),
        (4, 3, 6),
    ]
```

```text
$ uv run pytest -q
24 passed
```

> 🔎 Fíjate en el `timezone.now()` del segundo `update()`. El préstamo de Luis no indica `fecha_inicio`: la pone PostgreSQL al insertar (`db_default=Now()`), un instante **después** de calcular `ahora`. Si lo devolvieras con `fecha_devolucion=ahora`, PostgreSQL lo rechazaría con *"violates check constraint devolucion_posterior_a_inicio"*: la *constraint* del módulo 06 protege también frente a los *tests*. Por eso la fecha de devolución se calcula en el momento de devolver.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre un *custom manager* y un *custom QuerySet*? ¿Cuándo usas cada uno?
2. ¿Qué riesgo tiene filtrar filas en el *default manager*?
3. ¿Cómo implementarías un *soft delete* sin romper las *unique constraints*?
4. ¿Cuándo está justificado escribir SQL directo?
5. ¿Cómo evitas la *SQL injection* con `raw()` o `cursor.execute()`?
