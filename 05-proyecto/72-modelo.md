# 72 · Proyecto: modelo de datos (*data model*)

> **Objetivo:** construir el corazón del dominio (`finanzas`): cuentas, categorías jerárquicas, comercios normalizados, movimientos y presupuestos, con ***constraints* en la base de datos**, *indexes* pensados para las *queries* reales, un *QuerySet* propio, extensiones de PostgreSQL, una *data migration*, categorías por defecto mediante una *signal* propia, adjuntos genéricos y auditoría (*audit log*) con contenttypes, y un *management command* `seed` para tener datos realistas.
>
> **Módulos que se aplican:** 06, 07, 08, 09, 10, 11, 15, 17, 19, 31.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el código completo de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tienes los *models* de Gastos escritos "a lo rápido": campos, `ForeignKey` y poco más. Las reglas ("el color es un hexadecimal", "un importe no puede ser 0", "no hay dos categorías con el mismo nombre") están en los *serializers*. Durante un tiempo todo va bien. Hasta que:

1. **La importación de extractos usa `bulk_create()`** para meter 5.000 filas de golpe… y `bulk_create()` no pasa por ningún *serializer*. Entran importes a 0.
2. **Creas dos categorías raíz "Comida"** y la *unique constraint* no salta. En SQL, `NULL ≠ NULL`: dos filas con `padre = NULL` no se consideran iguales.
3. **El listado del mes tarda 2 segundos** con 50.000 movimientos: el `WHERE` no usa ningún *index*.
4. **Alguien borra una cuenta** y se lleva por delante tres años de movimientos (`on_delete=CASCADE`).

Las reglas que importan no pueden depender de **por dónde** entra el dato. Este módulo construye `finanzas` con la base de datos como **última línea de defensa**: *constraints* (§3), *indexes* pensados para las *queries* reales (§3), un *QuerySet* propio que se encadena (§3), extensiones de PostgreSQL y una *data migration* (§4), categorías por defecto con una *signal* (§5), adjuntos y auditoría genéricos (§6) y datos de ejemplo con `seed` (§7).

### La idea en dos imágenes

![Los models de finanzas con sus ForeignKey y constraints](img/72-modelo.svg)

- **Cada regla, en la *constraint* que le corresponde.** `UniqueConstraint` para "no repetido", `CheckConstraint` para "valor válido", y `on_delete` para qué pasa al borrar: `CASCADE` (se borra con el padre), `RESTRICT` (impide borrar el padre mientras tenga hijos, salvo que caigan los dos a la vez: borrar una cuenta con movimientos falla, borrar el hogar entero no) y `SET_NULL` (el hijo se queda sin él).
- **Los *indexes*, para las *queries* reales**, no "por si acaso": `(hogar, -fecha, -id)` para el listado y la *cursor pagination*, `(hogar, categoria, fecha)` para el *dashboard*, un *partial index* para los pendientes de revisar y GIN para `etiquetas` y la búsqueda *trigram*.
- **`MovimientoQuerySet`**: el vocabulario del dominio como métodos encadenables: `Movimiento.objects.del_hogar(h).gastos().del_mes(oct).con_detalle()`. Se lee como una frase y cada método es una línea testeable.

![Qué capa comprueba una regla según por dónde entra la escritura](img/72-defensa.svg)

- **Validar arriba da buenos mensajes; la *constraint* de abajo da la garantía.** El *serializer* explica al usuario qué ha hecho mal; PostgreSQL impide que el dato incorrecto exista, venga de donde venga. Se necesitan los dos: en Gastos, cada *constraint* de este módulo que una *request* podría violar tiene su validación en los *serializers* del módulo 73.

| | Validación en el *serializer* / `clean()` | *Constraint* en la base de datos |
|---|---|---|
| Mensaje de error | Claro, por campo, traducible | `IntegrityError` genérico |
| ¿La salta `.update()` / `bulk_create()`? | **Sí** | No |
| ¿Funciona con dos *requests* a la vez? | No (*race condition*) | **Sí** |
| ¿Puede mirar otras tablas? | Sí | No (`CheckConstraint` es por fila) |

### Pruébalo: lo que solo PostgreSQL garantiza

Contra un PostgreSQL de verdad, en un *container* de usar y tirar.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/72-restricciones/`, fuera de Gastos, con Docker Desktop arrancado. Arranca antes el PostgreSQL de usar y tirar con `docker run -d --name pg72 -e POSTGRES_PASSWORD=x -p 5433:5432 postgres:17` (en el 5433, para no chocar con otro PostgreSQL en el 5432). Crea `restricciones.py` con el código de abajo y ejecútalo con los comandos. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()`. Al terminar, `docker rm -f pg72` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# restricciones.py: la base de datos como última línea de defensa (PostgreSQL)
import sys
import django
from django.conf import settings

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.postgresql", "HOST": "localhost",
                                          "PORT": 5433, "NAME": "postgres", "USER": "postgres", "PASSWORD": "x"}},
                   INSTALLED_APPS=["__main__"])
django.setup()
from django.db import IntegrityError, connection, models, transaction
from django.db.models import Q

COMO_SQL = "--como-sql" in sys.argv          # sin nulls_distinct=False: el comportamiento por defecto de SQL

class Categoria(models.Model):
    padre = models.ForeignKey("self", null=True, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=60)
    color = models.CharField(max_length=7, default="#607d8b")
    class Meta:
        app_label, db_table = "__main__", "categoria"
        constraints = [
            models.UniqueConstraint(fields=["padre", "nombre"], nulls_distinct=COMO_SQL, name="categoria_unica"),
            models.CheckConstraint(condition=Q(color__regex=r"^#[0-9a-fA-F]{6}$"), name="categoria_color_hex"),
        ]

def intenta(texto, accion):
    try:
        with transaction.atomic():
            accion()
        print(f"✓ {texto}")
    except IntegrityError as error:
        print(f"✕ {texto}  →  {str(error).splitlines()[0]}")

with connection.schema_editor() as e:
    e.create_model(Categoria)
with connection.cursor() as c:
    c.execute("select pg_get_constraintdef(oid) from pg_constraint where conname = 'categoria_unica'")
    print("SQL:", c.fetchone()[0])

intenta("1.ª raíz «Comida» (padre NULL)", lambda: Categoria.objects.create(nombre="Comida"))
intenta("2.ª raíz «Comida» (padre NULL)", lambda: Categoria.objects.create(nombre="Comida"))
intenta(".update(color='rojo'): sin save(), sin serializer", lambda: Categoria.objects.update(color="rojo"))

with connection.schema_editor() as e:
    e.delete_model(Categoria)
```

```bash
uv run --with 'django==6.1.*' --with 'psycopg[binary]' python restricciones.py
uv run --with 'django==6.1.*' --with 'psycopg[binary]' python restricciones.py --como-sql
```

```text
SQL: UNIQUE NULLS NOT DISTINCT (padre_id, nombre)
✓ 1.ª raíz «Comida» (padre NULL)
✕ 2.ª raíz «Comida» (padre NULL)  →  duplicate key value violates unique constraint "categoria_unica"
✕ .update(color='rojo'): sin save(), sin serializer  →  new row for relation "categoria" violates check constraint "categoria_color_hex"
---
SQL: UNIQUE (padre_id, nombre)
✓ 1.ª raíz «Comida» (padre NULL)
✓ 2.ª raíz «Comida» (padre NULL)                  ← NULL ≠ NULL: la constraint no salta
✕ .update(color='rojo'): sin save(), sin serializer  →  new row for relation "categoria" violates check constraint "categoria_color_hex"
```

Lo que tienes que ver:

- **`nulls_distinct=False` cambia el SQL** a `UNIQUE NULLS NOT DISTINCT` (PostgreSQL 15+). Sin él, dos categorías raíz con el mismo nombre conviven tan tranquilas: es exactamente el *bug* 2 de arriba.
- **El `.update()` no llama a `save()` ni a ningún *serializer***, y aun así el color inválido no entra: lo para la `CheckConstraint`. Lo mismo pasaría con `bulk_create()`, con una *migration* o con `psql`.
- **Cada intento va en `transaction.atomic()`**: tras un `IntegrityError`, PostgreSQL invalida la *transaction* en curso; el bloque atómico (un *savepoint*) permite seguir. Es lo que hacen los tests del §8.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `DecimalField` para el importe | Céntimos exactos | `float`: `0.1 + 0.2 = 0.30000000000000004` en tu saldo |
| `DateField` para la fecha | Un gasto es de un día | Con `DateTimeField` y UTC, el gasto de las 23:30 cae en otro día (y otro mes) |
| `UniqueConstraint(..., nulls_distinct=False)` | Unicidad también entre raíces (`padre` NULL) | Dos "Comida" raíz en el mismo hogar |
| `CheckConstraint` | Reglas por fila (color, importe ≠ 0, día 1) | Datos imposibles que entran por `bulk_create()` o el *shell* |
| *Unique constraint* **condicional** `(cuenta, huella)` | *Idempotency* de las importaciones (módulo 75) | Extractos duplicados; o, sin la condición, los manuales (huella vacía) chocarían entre sí |
| `on_delete=RESTRICT` en `cuenta` | No se borra una cuenta con movimientos (pero sí el hogar entero) | Borrar una cuenta borra su historia |
| *Indexes* a medida | El listado y el *dashboard* no leen la tabla entera | *Seq Scan* sobre 50.000 filas en cada página |
| `del_mes` por **rango** de fechas | La *query* usa el *index* | `fecha__month=10` extrae el mes fila a fila: sin *index* |
| `MovimientoQuerySet` | Un vocabulario del dominio reutilizable | Los mismos `filter()` copiados en diez *views* |
| Extensiones en la *migration* (`pg_trgm`, `unaccent`) | El *index trigram* se puede crear en cualquier base de datos | La *migration* falla en la máquina de otro (o en la CI) |
| `seed` con `bulk_create(batch_size=1000)` | Datos realistas en segundos | Probar el *performance* con 12 filas |

### Dónde encaja en Gastos

- **Antes**: el módulo 70 dibujó el modelo de datos; el 71 creó `core.ModeloConFechas`, `Hogar`, `Membresia` y la *signal* `hogar_creado`, que aquí escucha `finanzas` para crear las categorías por defecto.
- **Aquí**: `finanzas/normalizacion.py`, `models.py`, `querysets.py`, `services/categorias.py`, `signals.py`, `migrations/` y `management/commands/seed.py`; y en `core/`, `Adjunto` y `RegistroAuditoria` (contenttypes) con `core/auditoria.py`.
- **Después**: el módulo 73 expone estos *models* en la API; el 75 usa la `huella`; el 77 agrega con el *index* `(hogar, categoria, fecha)`; el 79 escribe en `RegistroAuditoria`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Ya validas en el <i>serializer</i> que el importe no sea 0. ¿Para qué el <code>CheckConstraint</code>?</summary>

Porque no todo pasa por el *serializer*: `bulk_create()` en las importaciones, `.update()`, una *data migration*, el *shell* o `psql`. El *serializer* da el buen mensaje al usuario de la API; la *constraint* garantiza que el dato incorrecto no exista nunca.
</details>

<details>
<summary>2. <code>Movimiento.objects.filter(fecha__month=10, fecha__year=2026)</code> funciona. ¿Por qué el módulo usa <code>fecha__gte</code> / <code>fecha__lt</code>?</summary>

Porque el rango (`fecha >= '2026-10-01' AND fecha < '2026-11-01'`) puede usar el *index* `(hogar, -fecha, -id)`; extraer el mes de cada fila (`EXTRACT(MONTH FROM fecha)`) obliga a leerlas todas (módulo 11).
</details>

<details>
<summary>3. ¿Por qué la <code>cuenta</code> de un movimiento es <code>RESTRICT</code> y la <code>categoria</code> es <code>SET_NULL</code>?</summary>

Borrar una cuenta con movimientos es casi siempre un error: `RESTRICT` lo impide (`RestrictedError`), y si de verdad quieres, la desactivas (`activa=False`). Y, a diferencia de `PROTECT`, deja borrar el hogar entero: la cuenta y sus movimientos caen a la vez por el `CASCADE` desde `Hogar`. Con `PROTECT`, borrar un hogar con movimientos lanzaría `ProtectedError` (un 500). Borrar una categoría no debe borrar gastos: con `SET_NULL` se quedan "sin categoría" y se pueden recategorizar.
</details>

<details>
<summary>4. ¿Por qué la <i>unique constraint</i> de la huella es condicional (<code>condition=~Q(huella="")</code>)?</summary>

Porque los movimientos manuales y los de tickets no tienen huella (cadena vacía). Sin la condición, el segundo movimiento manual de una cuenta chocaría con el primero (`(cuenta, "")` repetido). Con ella, la unicidad solo se aplica a los importados.
</details>

> **Ahora sí, el detalle.** La app (§1), la normalización de comercios (§2), los *models*, sus decisiones y el *QuerySet* (§3), las *migrations* con extensiones y datos (§4), las categorías por defecto con la *signal* (§5), adjuntos y auditoría con contenttypes (§6), `seed` (§7) y los tests de *constraints* (§8). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. La app

```bash
uv run python manage.py startapp finanzas
# INSTALLED_APPS += ["finanzas"]
```

## 2. Normalizar nombres de comercios

Los extractos y los tickets escriben el mismo comercio de mil formas ("MERCADONA, S.A. 1234", "Mercadona sa"). Una función pura (*pure function*, fácil de testear) los reduce a una forma canónica:

```python
# finanzas/normalizacion.py
import re
import unicodedata

# Ruido típico de conceptos bancarios y tickets (se aplica DESPUÉS de quitar la puntuación)
_RUIDO = re.compile(
    r"\b(s a u|s l u|s a|s l|sau|slu|sa|sl|sociedad|compra|tarj|tarjeta|pago|cargo|recibo|ref|n|\d{4,}|www|com|es)\b"
)


def normalizar(texto: str) -> str:
    """'MERCADONA, S.A. 1234 MADRID' → 'mercadona madrid' (minúsculas, sin acentos, sin ruido)."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = _RUIDO.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()
```

> 🔎 **El orden importa**: el filtro de "ruido" va **después** de quitar la puntuación. Al revés, "S.A." llegaría al filtro como `s.a.`, no casaría con `s a` y el resultado conservaría un `"s a"` suelto. Lo comprueba el test parametrizado (por eso hay tests de funciones "triviales").

## 3. *Models*

```python
# finanzas/models.py
from decimal import Decimal

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from hogares.models import Hogar

from .normalizacion import normalizar
from .querysets import MovimientoQuerySet


class Cuenta(ModeloConFechas):
    class Tipo(models.TextChoices):
        BANCO = "banco", _("Cuenta bancaria")
        TARJETA = "tarjeta", _("Tarjeta")
        EFECTIVO = "efectivo", _("Efectivo")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="cuentas")
    nombre = models.CharField(_("nombre"), max_length=80)
    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo, default=Tipo.BANCO)
    iban = models.CharField(_("IBAN"), max_length=34, blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        verbose_name = _("cuenta")
        constraints = [models.UniqueConstraint(fields=["hogar", "nombre"], name="cuenta_nombre_unico_por_hogar")]

    def __str__(self):
        return self.nombre


class Categoria(ModeloConFechas):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="categorias")
    padre = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="hijas")
    nombre = models.CharField(_("nombre"), max_length=60)
    color = models.CharField(_("color"), max_length=7, default="#607d8b")
    icono = models.CharField(_("icono"), max_length=40, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)
    es_ingreso = models.BooleanField(_("es de ingresos"), default=False)

    class Meta:
        verbose_name = _("categoría")
        ordering = ["orden", "nombre"]
        constraints = [
            # nulls_distinct=False: dos categorías raíz (padre NULL) con el mismo nombre también chocan
            models.UniqueConstraint(
                fields=["hogar", "padre", "nombre"], nulls_distinct=False, name="categoria_unica_por_nivel"
            ),
            models.CheckConstraint(condition=Q(color__regex=r"^#[0-9a-fA-F]{6}$"), name="categoria_color_hex"),
        ]

    def __str__(self):
        return f"{self.padre} › {self.nombre}" if self.padre_id else self.nombre


class Comercio(ModeloConFechas):
    """Un comercio de UN hogar, con nombre normalizado para reconocerlo.

    Del hogar, como todo lo demás (el hogar es el tenant, módulo 70): los nombres salen de los tickets (lo que lee la IA
    de una foto) y de lo que confirma la persona, y en una tabla compartida el nombre de una clínica o de un autónomo
    de un hogar aparecería en los movimientos de otro, y cualquiera podría sembrar los nombres que quisiera."""

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="comercios")
    nombre = models.CharField(_("nombre"), max_length=120)
    nombre_normalizado = models.CharField(max_length=120, editable=False)
    nif = models.CharField(_("NIF"), max_length=15, blank=True)
    categoria_sugerida = models.CharField(_("categoría sugerida"), max_length=60, blank=True)

    class Meta:
        verbose_name = _("comercio")
        constraints = [
            models.UniqueConstraint(fields=["hogar", "nombre_normalizado"], name="comercio_unico_por_hogar"),
        ]
        indexes = [GinIndex(fields=["nombre_normalizado"], opclasses=["gin_trgm_ops"], name="comercio_trgm")]

    def save(self, *args, **kwargs):
        self.nombre_normalizado = normalizar(self.nombre)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nombre


class Movimiento(ModeloConFechas):
    class Origen(models.TextChoices):
        MANUAL = "manual", _("Manual")
        TICKET = "ticket", _("Ticket")
        EXTRACTO = "extracto", _("Extracto bancario")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="movimientos")
    cuenta = models.ForeignKey(Cuenta, on_delete=models.RESTRICT, related_name="movimientos")
    fecha = models.DateField(_("fecha"))
    importe = models.DecimalField(_("importe"), max_digits=12, decimal_places=2)  # < 0 gasto, > 0 ingreso
    concepto = models.CharField(_("concepto"), max_length=255)
    comercio = models.ForeignKey(Comercio, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")
    categoria = models.ForeignKey(
        Categoria, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos"
    )
    etiquetas = ArrayField(models.CharField(max_length=30), default=list, blank=True)
    notas = models.TextField(blank=True)
    origen = models.CharField(max_length=10, choices=Origen, default=Origen.MANUAL)
    huella = models.CharField(max_length=64, blank=True, editable=False)  # importaciones (módulo 75)
    revisado = models.BooleanField(_("revisado"), default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    adjuntos = GenericRelation("core.Adjunto", related_query_name="movimiento")  # módulo 17
    version = models.PositiveIntegerField(default=1, editable=False)  # su ETag: If-Match al editar (módulo 39)

    objects = MovimientoQuerySet.as_manager()

    class Meta:
        verbose_name = _("movimiento")
        ordering = ["-fecha", "-id"]
        indexes = [
            models.Index(fields=["hogar", "-fecha", "-id"], name="mov_hogar_fecha"),  # listado + cursor
            models.Index(fields=["hogar", "categoria", "fecha"], name="mov_hogar_cat_fecha"),  # sin categoría (77)
            models.Index(fields=["hogar"], condition=Q(revisado=False), name="mov_pendientes_revision"),
            GinIndex(fields=["etiquetas"], name="mov_etiquetas"),
        ]
        constraints = [
            models.CheckConstraint(condition=~Q(importe=Decimal("0")), name="movimiento_importe_no_cero"),
            models.UniqueConstraint(
                fields=["cuenta", "huella"], condition=~Q(huella=""), name="movimiento_huella_unica"
            ),
        ]

    def save(self, *args, **kwargs):
        """Cada cambio sube la versión. F() la suma en la BD (dos guardados a la vez suben dos) y, desde Django 6.0,
        save() relee con RETURNING lo asignado con una expresión: después, mov.version ya es el número nuevo."""
        if not self._state.adding:
            self.version = models.F("version") + 1
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "version"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.fecha} {self.concepto} {self.importe}"

    @property
    def es_gasto(self) -> bool:
        return self.importe < 0


class Presupuesto(ModeloConFechas):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="presupuestos")
    categoria = models.ForeignKey(Categoria, on_delete=models.CASCADE, related_name="presupuestos")
    mes = models.DateField(_("mes"))  # siempre día 1
    importe = models.DecimalField(_("importe"), max_digits=10, decimal_places=2)
    alerta_enviada = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = _("presupuesto")
        constraints = [
            models.UniqueConstraint(fields=["hogar", "categoria", "mes"], name="presupuesto_unico"),
            models.CheckConstraint(condition=Q(mes__day=1), name="presupuesto_mes_dia_1"),
            models.CheckConstraint(condition=Q(importe__gt=0), name="presupuesto_importe_positivo"),
        ]
```

Decisiones (módulo 06):

| Detalle | Por qué |
|---|---|
| `importe` con signo, `DecimalField` | Sumar ingresos y gastos sin casos especiales; nunca `float` con dinero |
| `fecha` es `DateField` | Un gasto es de un día, sin *time zone* (módulo 28) |
| `UniqueConstraint(..., nulls_distinct=False)` en categorías | En SQL, `NULL ≠ NULL`: sin esto podrías tener dos categorías **raíz** "Comida". Requiere PostgreSQL 15+ (genera `UNIQUE NULLS NOT DISTINCT`) |
| `CheckConstraint` (color, importe ≠ 0, presupuesto en día 1 e importe > 0) | Las reglas se cumplen aunque alguien escriba en la BD desde el *shell*, un script o el admin |
| `UniqueConstraint(cuenta, huella)` **condicional** | *Idempotency* de las importaciones (módulo 75) sin afectar a los movimientos manuales (huella vacía) |
| *Index* `(hogar, -fecha, -id)` | El listado principal y la *cursor pagination* (módulo 37) |
| *Index* `(hogar, categoria, fecha)` | Las *aggregations* del dashboard (módulo 77), y también la lista de movimientos sin categoría |
| *Partial index* `revisado=False` | La cola "pendientes de revisar" es pequeña: el *index* también |
| `GinIndex` en `etiquetas` (`ArrayField`) | `etiquetas__contains=["vacaciones"]` rápido (módulo 11) |
| `GinIndex` *trigram* en comercios | Reconocer "MERCADONNA SA 0042 MADRID" (un error de OCR) como "Mercadona" por similitud, donde `normalizar` no basta. El *index* lo aprovecha el filtro `trigram_similar` de `reconocer_comercio` (módulo 74) |
| `Comercio.hogar` y `UniqueConstraint(hogar, nombre_normalizado)` | Cada hogar tiene sus comercios, como sus cuentas y sus categorías: el hogar es el *tenant* (módulo 70) y ninguna tabla del dominio cruza esa frontera. Un catálogo global enseñaría a todos lo que lee la IA en los tickets de uno (la clínica, el autónomo con su NIF). Cómo se cambió con datos dentro, en §9 |
| `on_delete=RESTRICT` en `cuenta` | No se borra una cuenta con movimientos por accidente; el hogar entero, sí (`CASCADE`) |
| `version` | El ETag del movimiento: bloqueo optimista (*optimistic locking*, módulo 39), explicado debajo |
| `revisado` | `False` cuando un ticket deja dudas (módulo 74): la cola "pendientes de revisar" |
| `origen` | Quién lo creó: a mano, un ticket o un extracto |
| `huella` vacía en los manuales | Solo las importaciones la rellenan; por eso la *unique constraint* es condicional |

`version` es el bloqueo optimista del módulo 39 (§13): en un hogar varias personas editan los mismos movimientos, y sin él la segunda en guardar pisa en silencio el cambio de la primera. Cada `save()` de un movimiento que ya existe la sube con `F("version") + 1` (en la base de datos: dos guardados a la vez suben dos, no uno), y Django 6 la relee con `RETURNING`, así que después de `mov.save()` `mov.version` ya es el número nuevo. Lo que cambia filas con `update()` no pasa por `save()`: esos sitios (recategorizar en bloque, módulo 73; fusionar comercios, módulo 79) la suben en el mismo `update()`. La API la usa como ETag (módulo 73). Si quien guarda limita los campos (`save(update_fields=[…])`), `save()` añade `version` a la lista para que también se escriba.

```python
# finanzas/querysets.py
from datetime import date

from django.db import models
from django.db.models import DateField, Func, Q, Sum
from django.db.models.functions import Coalesce


def rango_mes(mes: date) -> tuple[date, date]:
    """(primer día, primer día del mes siguiente)"""
    inicio = mes.replace(day=1)
    fin = date(inicio.year + (inicio.month == 12), inicio.month % 12 + 1, 1)
    return inicio, fin


class MesSiguiente(Func):
    """`mes + 1 mes` calculado en PostgreSQL, para filtrar por RANGO dentro de una Subquery."""

    template = "(%(expressions)s + interval '1 month')::date"
    output_field = DateField()


class MovimientoQuerySet(models.QuerySet):
    def del_hogar(self, hogar):
        return self.filter(hogar=hogar)

    def visibles_para(self, usuario):
        return self.filter(hogar__membresias__usuario=usuario)

    def gastos(self):
        return self.filter(importe__lt=0)

    def ingresos(self):
        return self.filter(importe__gt=0)

    def del_mes(self, mes: date):
        inicio, fin = rango_mes(mes)
        return self.filter(fecha__gte=inicio, fecha__lt=fin)  # rango: usa el índice (no __month)

    def pendientes_revision(self):
        return self.filter(revisado=False)

    def total(self):
        return self.aggregate(t=Coalesce(Sum("importe"), models.Value(0), output_field=models.DecimalField()))["t"]

    def con_detalle(self):
        return self.select_related("cuenta", "categoria", "categoria__padre", "comercio")

    def buscar(self, texto: str):
        return self.filter(
            Q(concepto__icontains=texto) | Q(comercio__nombre__icontains=texto) | Q(notas__icontains=texto)
        )
```

`del_mes` filtra por **rango** (`fecha >= 1-oct AND fecha < 1-nov`) en lugar de `fecha__month=10`: el rango usa el *index*; la extracción del mes, no (módulo 11). `MesSiguiente` es el mismo rango cuando el mes no es un valor de Python sino una columna de otra tabla (`OuterRef("mes")`): lo usará el "gastado" de los presupuestos en el módulo 73.

```python
Movimiento.objects.del_hogar(h).gastos().del_mes(date(2026, 10, 1)).con_detalle()
```

## 4. *Migrations*: extensiones y datos

El orden de los comandos de esta sección, desde `backend/`:

```bash
uv run python manage.py makemigrations core finanzas      # core: Adjunto y RegistroAuditoria (§6)
# editar finanzas/migrations/0001_initial.py: las extensiones, abajo
uv run python manage.py makemigrations finanzas --empty -n categorias_hogares_existentes
# escribir la 0002 (abajo)
uv run python manage.py migrate
uv run python manage.py sqlmigrate finanzas 0001          # comprobar el SQL
```

> ⚠️ **`core.Adjunto` es de §6**, pero `Movimiento` ya lo nombra en su `GenericRelation`. Escribe los dos *models* de §6 en `core/models.py` antes del primer `makemigrations`: si no, Django no arranca (`fields.E300`, la relación apunta a un *model* que no existe).

El *index trigram* necesita la extensión `pg_trgm`, y la búsqueda sin acentos, `unaccent`. Se activan **en la *migration***, antes de crear el *index*:

```python
# finanzas/migrations/0001_initial.py (inicio, editado a mano)
# Generated by Django 6.1.2 on 2026-10-19 11:52

import django.contrib.postgres.fields
import django.contrib.postgres.indexes
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.contrib.postgres.operations import TrigramExtension, UnaccentExtension  # ← a mano
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("hogares", "0002_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        TrigramExtension(),  # pg_trgm: índice de similitud para comercios (módulo 11)    ← a mano
        UnaccentExtension(),  # unaccent: búsqueda sin acentos (módulo 37)                 ← a mano
        migrations.CreateModel(
            name="Categoria",
            ...
```

Lo que se escribe a mano son las tres líneas marcadas: el `import` y las dos extensiones, **al principio** de `operations`. Lo demás lo generó `makemigrations`. El orden importa: si van después del `CreateModel` de `Comercio`, `migrate` falla al crear su índice (`operator class "gin_trgm_ops" does not exist`), porque esa *operator class* la trae `pg_trgm`. `CREATE EXTENSION` lo puede ejecutar el dueño de la base de datos sin ser superusuario: `pg_trgm` y `unaccent` son extensiones *trusted* desde PostgreSQL 13.

Los hogares creados en el módulo 71, antes de que existiera la *signal* de §5, no tienen categorías. La `0002` es una *data migration* que se las crea, con los *models* históricos (`apps.get_model`):

```python
# finanzas/migrations/0002_categorias_hogares_existentes.py
from django.db import migrations

# ⚠️ En una migración de datos se usan los modelos HISTÓRICOS (apps.get_model), nunca los importados:
# el código de finanzas/models.py puede cambiar en el futuro y esta migración debe seguir funcionando.
# Por lo mismo, la lista va COPIADA (congelada) y no importada de services/categorias.py: un hogar anterior a esta
# migración queda igual que uno creado hoy (con sus subcategorías y sus categorías de ingresos), y si mañana cambia
# la lista del service, esta sigue haciendo lo que hizo el día que se escribió.
CATEGORIAS = [
    ("Supermercado", "#2e7d32", "shopping_cart", []),
    ("Hogar", "#6d4c41", "home", ["Alquiler / hipoteca", "Luz", "Agua", "Gas", "Internet y móvil"]),
    ("Transporte", "#1565c0", "directions_car", ["Combustible", "Transporte público", "Parking"]),
    ("Restaurantes", "#ef6c00", "restaurant", []),
    ("Salud", "#c62828", "medical_services", ["Farmacia"]),
    ("Ocio", "#8e24aa", "theaters", ["Suscripciones", "Viajes"]),
    ("Ropa", "#ad1457", "checkroom", []),
    ("Educación", "#00838f", "school", []),
    ("Otros", "#607d8b", "category", []),
]
INGRESOS = [("Nómina", "#1b5e20", "payments"), ("Otros ingresos", "#33691e", "savings")]


def crear(apps, schema_editor):
    Hogar = apps.get_model("hogares", "Hogar")
    Categoria = apps.get_model("finanzas", "Categoria")
    for hogar in Hogar.objects.filter(categorias__isnull=True).iterator():
        # Dos INSERT por hogar, como el service: las raíces (PostgreSQL devuelve sus pk) y todas las hijas
        raices = Categoria.objects.bulk_create(
            [Categoria(hogar=hogar, nombre=n, color=c, icono=i, orden=o) for o, (n, c, i, _) in enumerate(CATEGORIAS)]
            + [
                Categoria(hogar=hogar, nombre=n, color=c, icono=i, orden=len(CATEGORIAS) + k, es_ingreso=True)
                for k, (n, c, i) in enumerate(INGRESOS)
            ]
        )
        Categoria.objects.bulk_create(
            Categoria(hogar=hogar, padre=padre, nombre=h, color=padre.color, icono=padre.icono, orden=k)
            for padre, (*_, nombres) in zip(raices[: len(CATEGORIAS)], CATEGORIAS, strict=True)
            for k, h in enumerate(nombres)
        )


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0001_initial"), ("hogares", "0001_initial")]
    operations = [migrations.RunPython(crear, migrations.RunPython.noop)]
```

> 🔎 `sqlmigrate finanzas 0001` muestra `CREATE EXTENSION pg_trgm`, `UNIQUE NULLS NOT DISTINCT (...)` y `USING gin (nombre_normalizado gin_trgm_ops)`: comprueba siempre el SQL de las *migrations* que tocan *constraints* o *indexes* especiales.

## 5. Categorías por defecto con una *signal* propia

`hogares` emite `hogar_creado` (módulo 71); `finanzas` la escucha. `send()` llama al *receiver* en el acto, dentro de la *transaction* de `crear_hogar`: si crear las categorías falla, tampoco queda el hogar. Desacoplado en el código, no en el tiempo (módulo 15). Así `hogares` no depende de `finanzas` (módulo 15):

```python
# finanzas/services/categorias.py
from django.db import transaction

from ..models import Categoria

# (nombre, color, icono, [subcategorías])
CATEGORIAS_POR_DEFECTO = [
    ("Supermercado", "#2e7d32", "shopping_cart", []),
    ("Hogar", "#6d4c41", "home", ["Alquiler / hipoteca", "Luz", "Agua", "Gas", "Internet y móvil"]),
    ("Transporte", "#1565c0", "directions_car", ["Combustible", "Transporte público", "Parking"]),
    ("Restaurantes", "#ef6c00", "restaurant", []),
    ("Salud", "#c62828", "medical_services", ["Farmacia"]),
    ("Ocio", "#8e24aa", "theaters", ["Suscripciones", "Viajes"]),
    ("Ropa", "#ad1457", "checkroom", []),
    ("Educación", "#00838f", "school", []),
    ("Otros", "#607d8b", "category", []),
]
INGRESOS_POR_DEFECTO = [("Nómina", "#1b5e20", "payments"), ("Otros ingresos", "#33691e", "savings")]


@transaction.atomic
def crear_categorias_por_defecto(hogar) -> int:
    """Dos INSERT: las raíces (gastos e ingresos), que PostgreSQL devuelve ya con su pk, y todas las hijas."""
    base = len(CATEGORIAS_POR_DEFECTO)
    raices = Categoria.objects.bulk_create(
        [
            Categoria(hogar=hogar, nombre=n, color=c, icono=i, orden=o)
            for o, (n, c, i, _) in enumerate(CATEGORIAS_POR_DEFECTO)
        ]
        + [
            Categoria(hogar=hogar, nombre=n, color=c, icono=i, orden=base + k, es_ingreso=True)
            for k, (n, c, i) in enumerate(INGRESOS_POR_DEFECTO)
        ]
    )
    hijas = Categoria.objects.bulk_create(
        Categoria(hogar=hogar, padre=padre, nombre=h, color=padre.color, icono=padre.icono, orden=k)
        for padre, (*_, nombres) in zip(raices[:base], CATEGORIAS_POR_DEFECTO, strict=True)
        for k, h in enumerate(nombres)
    )
    return len(raices) + len(hijas)
```

- **Dos `INSERT`, no uno por categoría**: `bulk_create` devuelve los objetos con su `pk` en PostgreSQL (`INSERT … RETURNING`). Primero todas las raíces, gastos e ingresos; luego todas las hijas, con su `padre` ya puesto. La *data migration* `0002` hace lo mismo con su copia de la lista.
- **`bulk_create` no emite `post_save`**: aquí no importa, porque el hogar acaba de nacer y nadie escucha todavía sus categorías.

```python
# finanzas/signals.py
from django.dispatch import receiver

from hogares.signals import hogar_creado

from .services.categorias import crear_categorias_por_defecto


@receiver(hogar_creado, dispatch_uid="finanzas_categorias_por_defecto")
def al_crear_hogar(sender, hogar, **kwargs):
    crear_categorias_por_defecto(hogar)
```

```python
# finanzas/apps.py
from django.apps import AppConfig


class FinanzasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "finanzas"

    def ready(self):
        from . import signals  # noqa: F401  (registra los receptores, módulo 15)
```

## 6. Adjuntos y auditoría genéricos (contenttypes)

En `core`, dos *models* que sirven para **cualquier** otro (módulo 17):

```python
# core/models.py (añadido)
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.db import models



class Adjunto(ModeloConFechas):
    """Archivo adjunto a CUALQUIER objeto (movimiento, presupuesto…) mediante contenttypes (módulo 17)."""

    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")
    archivo = models.FileField(upload_to="adjuntos/%Y/%m/")
    nombre = models.CharField(max_length=200)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.nombre


class RegistroAuditoria(models.Model):
    """Quién cambió qué y cuándo, sobre cualquier modelo (módulos 15 y 17)."""

    class Accion(models.TextChoices):
        CREAR = "crear"
        MODIFICAR = "modificar"
        BORRAR = "borrar"

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    accion = models.CharField(max_length=10, choices=Accion)
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.CharField(max_length=40)
    objeto = GenericForeignKey("content_type", "object_id")
    representacion = models.CharField(max_length=200)
    cambios = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id", "-fecha"])]
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} {self.accion} {self.representacion}"
```

```python
# core/auditoria.py
from django.contrib.contenttypes.models import ContentType
from django.forms.models import model_to_dict

from .models import RegistroAuditoria

NUNCA = {"password"}  # ni siquiera el hash: la auditoría la lee el personal de soporte


def registrar(objeto, accion: str, usuario=None, antes: dict | None = None) -> RegistroAuditoria:
    """Guarda qué cambió. Solo se comparan los campos de `antes`: quien pasa uno o dos campos audita esos."""
    cambios = {}
    if antes and accion != RegistroAuditoria.Accion.BORRAR:
        despues = model_to_dict(objeto, fields=list(antes))
        cambios = {k: [str(antes[k]), str(v)] for k, v in despues.items() if k not in NUNCA and antes[k] != v}
    return RegistroAuditoria.objects.create(
        usuario=usuario if usuario and usuario.is_authenticated else None,
        accion=accion,
        content_type=ContentType.objects.get_for_model(objeto),
        object_id=str(objeto.pk),
        representacion=str(objeto)[:200],
        cambios=cambios,
    )
```

En `Movimiento`, `adjuntos = GenericRelation("core.Adjunto", related_query_name="movimiento")` permite `movimiento.adjuntos.all()` y filtrar `Movimiento.objects.filter(adjuntos__nombre=...)`. La auditoría se alimentará desde los *services* y *signals* (módulo 79).


> 🔐 **Compara solo lo que te pasan.** Si `registrar` comparase *todos* los campos del *model* con `antes.get(k)`, al auditar un cambio de `is_active` en un usuario los campos que no están en `antes` saldrían como "cambiados de `None` a su valor"… incluido el *hash* de la contraseña, visible para el personal de soporte en la pantalla de auditoría. Por eso `fields=list(antes)` y la lista `NUNCA`. Lo fija un test del módulo 83 (`cambios == {"is_active": ["True", "False"]}`).

## 7. Datos de ejemplo: `seed`

```python
# finanzas/management/commands/seed.py
import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from finanzas.models import Comercio, Cuenta, Movimiento, Presupuesto
from hogares.services import crear_hogar
from usuarios.models import Usuario

COMERCIOS = [
    ("Mercadona", "Supermercado", (-120, -8)),
    ("Lidl", "Supermercado", (-80, -5)),
    ("Repsol", "Combustible", (-70, -30)),
    ("Metro de Madrid", "Transporte público", (-20, -2)),
    ("Netflix", "Suscripciones", (-13, -13)),
    ("Farmacia Sol", "Farmacia", (-35, -4)),
    ("Bar Manolo", "Restaurantes", (-45, -6)),
    ("Zara", "Ropa", (-90, -15)),
]


class Command(BaseCommand):
    help = "Crea un usuario demo con un hogar y movimientos de ejemplo (solo desarrollo)."

    def add_arguments(self, parser):
        parser.add_argument("--movimientos", type=int, default=2000)
        parser.add_argument("--email", default="demo@example.com")
        parser.add_argument("--forzar", action="store_true", help="Sin DEBUG (la CI de producción, los tests)")

    @transaction.atomic
    def handle(self, *args, movimientos, email, forzar=False, **opciones):
        # Crea un usuario con una contraseña publicada en el curso: en producción, solo si se pide a sabiendas
        if not settings.DEBUG and not forzar:
            raise CommandError("seed crea demo@example.com con una contraseña conocida: solo con DEBUG, o --forzar.")
        usuario, creado = Usuario.objects.get_or_create(email=email, defaults={"nombre": "Demo", "is_active": True})
        if creado:
            usuario.set_password("demo12345-demo")
            usuario.save()
        hogar = crear_hogar(usuario=usuario, nombre="Casa demo")
        cuenta = Cuenta.objects.create(hogar=hogar, nombre="Cuenta común")
        categorias = {c.nombre: c for c in hogar.categorias.all()}
        comercios = [(Comercio.objects.get_or_create(hogar=hogar, nombre=n)[0], cat, r) for n, cat, r in COMERCIOS]

        hoy = date.today()
        nuevos = []
        for _ in range(movimientos):
            comercio, cat, (minimo, maximo) = random.choice(comercios)
            importe = Decimal(random.uniform(minimo, maximo)).quantize(Decimal("0.01"))
            nuevos.append(
                Movimiento(
                    hogar=hogar,
                    cuenta=cuenta,
                    fecha=hoy - timedelta(days=random.randint(0, 540)),
                    importe=importe,
                    concepto=comercio.nombre.upper(),
                    comercio=comercio,
                    categoria=categorias.get(cat),
                    creado_por=usuario,
                )
            )
        for mes in range(18):  # nóminas
            # restando meses de verdad: con "30 días por mes", desde el 1 de marzo saldrían enero y dos diciembres
            anio, indice = divmod(hoy.year * 12 + hoy.month - 1 - mes, 12)
            dia = date(anio, indice + 1, 28)
            if dia > hoy:  # la de este mes, solo si ya ha llegado el 28
                continue
            nuevos.append(
                Movimiento(
                    hogar=hogar,
                    cuenta=cuenta,
                    fecha=dia,
                    importe=Decimal("2150.00"),
                    concepto="NOMINA",
                    categoria=categorias["Nómina"],
                    creado_por=usuario,
                )
            )
        Movimiento.objects.bulk_create(nuevos, batch_size=1000)
        Presupuesto.objects.create(
            hogar=hogar, categoria=categorias["Supermercado"], mes=hoy.replace(day=1), importe=Decimal("400")
        )
        self.stdout.write(self.style.SUCCESS(f"Hogar {hogar.pk} con {len(nuevos)} movimientos para {email}"))
```

```bash
uv run python manage.py seed --movimientos 5000
# Hogar 1 con 5017 movimientos para demo@example.com (o 5018: la nómina de este mes, solo a partir del 28)
```

`bulk_create(batch_size=1000)`: miles de filas en pocas *queries* (módulo 09). Útil para probar el *performance* del listado y del dashboard con volumen real.

- **Solo con `DEBUG`.** El *seed* crea `demo@example.com` con una contraseña que está en el curso: en producción (`DEBUG=False`) es un `CommandError`, salvo con `--forzar`, que piden a sabiendas la CI de producción (módulo 83) y el comando `preparar_e2e` del módulo 82. Los tests también corren sin `DEBUG` (Django lo apaga), así que lo llaman con `forzar=True`.
- **Meses de verdad.** Las nóminas se calculan restando meses (`divmod` sobre `año × 12 + mes`), no "30 días por mes": con eso, desde el 1 de marzo saldrían enero y dos veces diciembre, y faltaría febrero. Lo comprueba un test con `time-machine` fijado en el 1 de marzo.

## 8. Tests

```python
# conftest.py (extracto: junto a HogarFactory, del módulo 71)
class CuentaFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Cuenta"

    hogar = factory.SubFactory(HogarFactory)
    nombre = factory.Sequence(lambda n: f"Cuenta {n}")


class CategoriaFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Categoria"

    hogar = factory.SubFactory(HogarFactory)
    nombre = factory.Sequence(lambda n: f"Categoría {n}")


class MovimientoFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Movimiento"

    cuenta = factory.SubFactory(CuentaFactory)
    hogar = factory.SelfAttribute("cuenta.hogar")
    fecha = factory.Faker("date_this_year")
    importe = factory.Faker("pydecimal", left_digits=3, right_digits=2, max_value=-1, min_value=-500)
    concepto = factory.Faker("company", locale="es_ES")
```

```python
# finanzas/tests/test_modelo.py
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.postgres.search import TrigramSimilarity
from django.db import IntegrityError, transaction

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory, UsuarioFactory
from finanzas.models import Categoria, Comercio, Movimiento, Presupuesto
from finanzas.normalizacion import normalizar
from hogares.services import crear_hogar

pytestmark = pytest.mark.django_db


def test_crear_hogar_crea_categorias_por_defecto():
    hogar = crear_hogar(usuario=UsuarioFactory(), nombre="Casa")
    assert hogar.categorias.filter(padre__isnull=True, es_ingreso=False).count() == 9
    assert hogar.categorias.get(nombre="Luz").padre.nombre == "Hogar"
    assert hogar.categorias.filter(es_ingreso=True).count() == 2


def test_las_categorias_por_defecto_en_dos_insert():
    """Módulo 72: los padres y los de ingreso en un INSERT (PostgreSQL devuelve sus pk) y todas las hijas en otro."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from finanzas.services.categorias import CATEGORIAS_POR_DEFECTO, INGRESOS_POR_DEFECTO, crear_categorias_por_defecto

    hogar = HogarFactory()  # sin crear_hogar: sin categorías todavía
    with CaptureQueriesContext(connection) as consultas:
        creadas = crear_categorias_por_defecto(hogar)
    assert [q["sql"].split()[0] for q in consultas if q["sql"].startswith("INSERT")] == ["INSERT", "INSERT"]

    esperadas = sorted(
        [(None, n, c, i, o, False) for o, (n, c, i, _) in enumerate(CATEGORIAS_POR_DEFECTO)]
        + [(n, h, c, i, k, False) for n, c, i, hijas in CATEGORIAS_POR_DEFECTO for k, h in enumerate(hijas)]
        + [(None, n, c, i, len(CATEGORIAS_POR_DEFECTO) + k, True) for k, (n, c, i) in enumerate(INGRESOS_POR_DEFECTO)],
        key=lambda f: (f[0] or "", f[1]),
    )
    filas = hogar.categorias.values_list("padre__nombre", "nombre", "color", "icono", "orden", "es_ingreso")
    assert sorted(filas, key=lambda f: (f[0] or "", f[1])) == esperadas
    assert creadas == len(esperadas) == 22


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("MERCADONA, S.A. 1234 MADRID", "mercadona madrid"),
        ("Compra tarj. *4321 LIDL SUPERMERCADOS", "lidl supermercados"),
        ("Farmacia Ñandú", "farmacia nandu"),
    ],
)
def test_normalizar(texto, esperado):
    assert normalizar(texto) == esperado


def test_importe_cero_no_permitido():
    with pytest.raises(IntegrityError), transaction.atomic():
        MovimientoFactory(importe=Decimal("0"))


def test_categoria_raiz_duplicada_choca_aunque_padre_sea_null():
    c = CategoriaFactory(nombre="Comida")
    with pytest.raises(IntegrityError), transaction.atomic():
        Categoria.objects.create(hogar=c.hogar, nombre="Comida")


def test_presupuesto_debe_ser_dia_1():
    c = CategoriaFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        Presupuesto.objects.create(hogar=c.hogar, categoria=c, mes=date(2026, 10, 15), importe=100)


def test_huella_unica_por_cuenta_pero_vacia_permitida():
    cuenta = CuentaFactory()
    MovimientoFactory(cuenta=cuenta, huella="")
    MovimientoFactory(cuenta=cuenta, huella="")  # sin huella (manuales): no chocan
    MovimientoFactory(cuenta=cuenta, huella="abc")
    with pytest.raises(IntegrityError), transaction.atomic():
        MovimientoFactory(cuenta=cuenta, huella="abc")


def test_queryset_del_mes_y_total():
    cuenta = CuentaFactory()
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 9, 30), importe=Decimal("-10"))
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 1), importe=Decimal("-20.5"))
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 31), importe=Decimal("100"))
    octubre = Movimiento.objects.del_hogar(cuenta.hogar).del_mes(date(2026, 10, 1))
    assert octubre.count() == 2
    assert octubre.gastos().total() == Decimal("-20.50")
    assert Movimiento.objects.del_mes(date(2026, 12, 1)).total() == 0


def test_busqueda_trigram_de_comercios():
    hogar = HogarFactory()
    for n in ["Mercadona", "Carrefour Express", "Mercado de San Miguel"]:
        Comercio.objects.create(hogar=hogar, nombre=n)
    leido = normalizar("MERCADONNA SA 0042 MADRID")  # un error de OCR y la ciudad: "mercadonna madrid"
    assert not Comercio.objects.filter(nombre_normalizado=leido).exists()  # normalizar no basta
    mejor = (
        Comercio.objects.annotate(sim=TrigramSimilarity("nombre_normalizado", leido))
        .filter(sim__gt=0.3)
        .order_by("-sim")
        .first()
    )
    assert mejor.nombre == "Mercadona"


def test_adjunto_generico_y_auditoria():
    from django.core.files.base import ContentFile

    from core.auditoria import registrar
    from core.models import Adjunto, RegistroAuditoria

    m = MovimientoFactory(concepto="Cena")
    Adjunto.objects.create(objeto=m, archivo=ContentFile(b"x", name="factura.pdf"), nombre="factura.pdf")
    assert m.adjuntos.count() == 1
    assert Movimiento.objects.filter(adjuntos__nombre="factura.pdf").get() == m  # related_query_name
    from django.forms.models import model_to_dict

    antes = model_to_dict(m)
    m.concepto = "Cena de cumpleaños"
    m.save()
    r = registrar(m, RegistroAuditoria.Accion.MODIFICAR, antes=antes)
    assert r.cambios == {"concepto": ["Cena", "Cena de cumpleaños"]}
    assert r.objeto == m
```

```bash
uv run pytest -q
# … passed, 0 failed (los del 71 y estos)
```

`test_las_categorias_por_defecto_en_dos_insert` cuenta las *queries* con `CaptureQueriesContext`: dos `INSERT`, y las 22 categorías con su padre, color, icono y orden.

Los tests de *constraints* usan `transaction.atomic()` dentro de `pytest.raises(IntegrityError)`: tras un error de integridad, PostgreSQL invalida la *transaction* en curso, y el bloque atómico (un *savepoint*) permite seguir usando la conexión en el resto del test.

## 9. Cambiar el modelo con datos dentro: los comercios, de cada hogar

Si empiezas de cero, el `Comercio` de §3 ya trae su `hogar` desde la `0001` y esta sección es de lectura. En el repo, `Comercio` nació **global** (un catálogo para todos los hogares, con `nombre_normalizado` único) y pasó a ser de cada hogar cuando ya había datos: el caso típico de cambiar un modelo en producción.

Los números de las *migrations* dependen de qué repositorio mires. El código de abajo es el del repositorio de soluciones (`3.`), donde los ejercicios de este módulo y el del 76 ya habían añadido las suyas:

| *Migration* | Referencia (`2.`) | Soluciones (`3.`) | Si empiezas de cero |
|---|---|---|---|
| Comercios por hogar (esta sección) | 0003-0005 | 0006-0008 | no existen: el `hogar` ya va en la 0001 |
| Categoría del mismo hogar (ejercicio 1) | — | 0003 | 0003 |
| Asignar comercios (ejercicio 2) | — | 0004 | 0004 |
| `aviso_enviado` en `Presupuesto` (ejercicio 2 del módulo 76) | — | 0005 | cuando llegues al 76 |
| Cuenta y comercio del mismo hogar (ejercicio 1) | — | 0009 | junto a la 0003 |

**Por qué.** El catálogo se alimenta de lo que lee la IA en los tickets (módulo 74). Global, el nombre de la clínica de un hogar, o el de un autónomo con su NIF, se reconocía en los movimientos de otro; y cualquiera podía sembrar nombres subiendo fotos. Era la única tabla del dominio que cruzaba la frontera del *tenant* (el hogar, módulo 70).

**Tres *migrations*, no una:**

```python
# finanzas/migrations/0006_comercios_por_hogar.py
import django.db.models.deletion
from django.db import migrations, models

# Los comercios pasan a ser de cada hogar (el hogar es el tenant, módulo 70). Los datos, en 0007; la unicidad, en 0008.


class Migration(migrations.Migration):
    """1 de 3: la columna (vacía) y sin la unicidad global. Tres migraciones y no una: los movimientos apuntan a los
    comercios con una FK diferida, y PostgreSQL no deja hacer ALTER TABLE en la misma transacción que acaba de cambiar
    filas con triggers pendientes ("pending trigger events")."""

    dependencies = [("finanzas", "0005_presupuesto_aviso_enviado"), ("hogares", "0002_initial")]

    operations = [
        migrations.AddField(
            model_name="comercio",
            name="hogar",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.CASCADE, related_name="comercios", to="hogares.hogar"
            ),
        ),
        migrations.AlterField(
            model_name="comercio",
            name="nombre_normalizado",
            field=models.CharField(editable=False, max_length=120),
        ),
    ]
```

```python
# finanzas/migrations/0007_repartir_comercios.py
from django.db import migrations

# Los comercios pasan a ser de cada hogar (el hogar es el tenant, módulo 70). Cada comercio global se reparte entre los
# hogares que lo usan: el primero se queda con la fila, los demás reciben una copia y sus movimientos apuntan a ella. Un
# comercio que no usa ningún movimiento no es de nadie y se borra (lo creó un ticket que luego se borró, o el seed).
# Con los modelos HISTÓRICOS (apps.get_model): Comercio.save() no rellena aquí nombre_normalizado, se copia a mano.


def repartir(apps, schema_editor):
    Comercio = apps.get_model("finanzas", "Comercio")
    Movimiento = apps.get_model("finanzas", "Movimiento")
    for comercio in Comercio.objects.order_by("pk").iterator():
        hogares = list(
            Movimiento.objects.filter(comercio=comercio)
            .values_list("hogar_id", flat=True)
            .distinct()
            .order_by("hogar_id")
        )
        if not hogares:
            comercio.delete()
            continue
        comercio.hogar_id = hogares[0]
        comercio.save(update_fields=["hogar"])
        for hogar_id in hogares[1:]:
            copia = Comercio.objects.create(
                hogar_id=hogar_id,
                nombre=comercio.nombre,
                nombre_normalizado=comercio.nombre_normalizado,
                nif=comercio.nif,
                categoria_sugerida=comercio.categoria_sugerida,
            )
            Movimiento.objects.filter(comercio=comercio, hogar_id=hogar_id).update(comercio=copia)


def juntar(apps, schema_editor):
    """Hacia atrás: un comercio por nombre normalizado (el primero), con los movimientos de todas las copias."""
    Comercio = apps.get_model("finanzas", "Comercio")
    Movimiento = apps.get_model("finanzas", "Movimiento")
    primeros = {}
    for comercio in Comercio.objects.order_by("pk").iterator():
        if (primero := primeros.setdefault(comercio.nombre_normalizado, comercio)) is not comercio:
            Movimiento.objects.filter(comercio=comercio).update(comercio=primero)
            comercio.delete()


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0006_comercios_por_hogar")]
    operations = [migrations.RunPython(repartir, juntar)]
```

```python
# finanzas/migrations/0008_comercio_unico_por_hogar.py
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """3 de 3: cada comercio, de un hogar, y su nombre, único dentro de él."""

    dependencies = [("finanzas", "0007_repartir_comercios")]

    operations = [
        migrations.AlterField(
            model_name="comercio",
            name="hogar",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="comercios", to="hogares.hogar"
            ),
        ),
        migrations.AddConstraint(
            model_name="comercio",
            constraint=models.UniqueConstraint(fields=("hogar", "nombre_normalizado"), name="comercio_unico_por_hogar"),
        ),
    ]
```

- **0006, el esquema que admite las dos formas.** La columna nace `null=True` (las filas que ya hay no tienen hogar) y se quita el `unique` global (dos hogares tendrán su "Mercadona").
- **0007, los datos.** Cada comercio va al primer hogar que lo usa; los demás hogares reciben una **copia** y sus movimientos pasan a apuntarla. Un comercio sin movimientos no es de nadie y se borra. Con modelos históricos, como toda *data migration* (§4): el `save()` que normaliza no existe aquí, así que `nombre_normalizado` se copia a mano. Y tiene vuelta atrás (`juntar`): deshacer deja un comercio por nombre, con los movimientos de todas sus copias.
- **0008, la regla.** `hogar` ya no admite `NULL` y la unicidad pasa a ser por hogar.

Juntas en una, fallan: Django crea las FK `DEFERRABLE INITIALLY DEFERRED`, así que al cambiar `Movimiento.comercio` en 0007 quedan comprobaciones pendientes hasta el `COMMIT`, y PostgreSQL no deja hacer `ALTER TABLE` en esa misma *transaction* (`cannot ALTER TABLE "finanzas_movimiento" because it has pending trigger events`). Cada *migration* va en su propia *transaction*: separadas, funciona. Es la receta general para un cambio con datos: **esquema que admite lo viejo y lo nuevo → datos → restricción**.

El test usa `MigrationExecutor`, como el de la *data migration* del ejercicio 2: vuelve a antes de la 0006, crea un comercio usado por dos hogares y otro sin usar, y migra:

```python
# finanzas/tests/test_comercios_por_hogar.py
"""Módulo 70: los comercios pasan a ser de cada hogar. La migración reparte los globales entre quienes los usan."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

ANTES, DESPUES = [("finanzas", "0005_presupuesto_aviso_enviado")], [("finanzas", "0008_comercio_unico_por_hogar")]


@pytest.mark.django_db(transaction=True)
def test_la_migracion_da_a_cada_hogar_su_copia_y_borra_los_de_nadie():
    executor = MigrationExecutor(connection)
    executor.migrate(ANTES)
    apps = executor.loader.project_state(ANTES).apps  # modelos HISTÓRICOS: sin save() que normalice
    Hogar, Cuenta = apps.get_model("hogares", "Hogar"), apps.get_model("finanzas", "Cuenta")
    Comercio, Movimiento = apps.get_model("finanzas", "Comercio"), apps.get_model("finanzas", "Movimiento")
    a, b = Hogar.objects.create(nombre="A"), Hogar.objects.create(nombre="B")
    mercadona = Comercio.objects.create(nombre="Mercadona", nombre_normalizado="mercadona", categoria_sugerida="Súper")
    Comercio.objects.create(nombre="Nadie", nombre_normalizado="nadie")
    for hogar in (a, b):
        cuenta = Cuenta.objects.create(hogar=hogar, nombre="Común")
        Movimiento.objects.create(
            hogar=hogar, cuenta=cuenta, fecha="2026-10-01", importe="-10", concepto="MERCADONA", comercio=mercadona
        )

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(DESPUES)
    apps = executor.loader.project_state(DESPUES).apps
    Comercio, Movimiento = apps.get_model("finanzas", "Comercio"), apps.get_model("finanzas", "Movimiento")

    assert sorted(Comercio.objects.values_list("hogar_id", "nombre", "categoria_sugerida")) == [
        (a.pk, "Mercadona", "Súper"),
        (b.pk, "Mercadona", "Súper"),
    ]
    for m in Movimiento.objects.select_related("comercio"):
        assert m.comercio.hogar_id == m.hogar_id  # cada movimiento, con el comercio de su hogar

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())  # y la base de datos, como la esperan los demás tests
```

Lo que cambia en el código que usa los comercios (reconocer y crear reciben el hogar) está en los módulos 74 (tickets), 75 (extractos) y 79 (fusionar, solo dentro de un hogar). La API no tiene un listado de comercios: el *frontend* solo muestra el de cada movimiento.

---

## ✅ Resultado de la fase

Dominio completo en la base de datos, con integridad garantizada por PostgreSQL, *indexes* para las *queries* reales y datos de ejemplo.

## 🏋️ Ejercicio

1. Añade una *constraint* para que la categoría de un movimiento pertenezca al **mismo hogar** que el movimiento. (Pista: no se puede con un `CheckConstraint` porque implica otra tabla; hazlo en el `clean()`/serializer y en el *service*, y piensa por qué una FK compuesta (*composite foreign key*) lo resolvería en la BD.)
2. Escribe una *data migration* que asigne `comercio` a los movimientos existentes cuyo `concepto` normalizado coincida exactamente con un comercio.
3. Ejecuta `seed` con 50.000 movimientos y mira con `EXPLAIN ANALYZE` (módulo 11) que la *query* del listado de un mes usa `mov_hogar_fecha`.

<details>
<summary>Solución</summary>

**1. Categoría del mismo hogar, en tres capas (*layers*).**

*Serializer (módulo 73).* `MovimientoSerializer` declarará `campos_del_hogar = {"cuenta": Cuenta, "categoria": Categoria}`, así que una categoría de otro hogar ni siquiera existe para él: `400 "Clave primaria inválida"`. Es la capa que ve el usuario.

*Model.* `clean()` cubre lo que no pasa por el serializer pero sí por `full_clean()` (el backoffice, scripts, *forms*):

```python
# finanzas/models.py — dentro de Movimiento (y `from django.core.exceptions import ValidationError`)
    def clean(self):
        # Defensa en Python (formularios, full_clean, backoffice). La garantía real la da la BD:
        # FK compuesta (categoria_id, hogar_id) de la migración 0003.
        errores = {}
        if self.categoria_id and self.hogar_id and self.categoria.hogar_id != self.hogar_id:
            errores["categoria"] = _("La categoría pertenece a otro hogar.")
        if self.cuenta_id and self.hogar_id and self.cuenta.hogar_id != self.hogar_id:
            errores["cuenta"] = _("La cuenta pertenece a otro hogar.")
        if errores:
            raise ValidationError(errores)
```

*Services.* Revisa quién asigna categorías fuera de la API: importaciones y tickets usan `sugerir_categoria(hogar, …)`, que busca **dentro** del hogar, y la recategorización masiva valida con un serializer con `campos_del_hogar`. Ninguno puede cruzar hogares, pero nada lo garantiza: `.update()`, `bulk_create()` y el SQL a mano se saltan `clean()` y los serializers.

*Base de datos: la respuesta a "¿por qué una FK compuesta?".* Una FK normal solo dice "esta categoría existe". Una FK `(categoria_id, hogar_id) → categoria(id, hogar_id)` dice "existe **y es de este hogar**", porque obliga a que el par coincida. Django no tiene FK compuestas, pero PostgreSQL sí, y una *migration* `RunSQL` las crea:

```python
# finanzas/migrations/0003_categoria_mismo_hogar.py
from django.db import migrations

# Django no tiene claves foráneas compuestas, pero PostgreSQL sí. Dos pasos:
# 1. (id, hogar_id) único en categoría: es el destino al que puede apuntar una FK compuesta.
# 2. FK (categoria_id, hogar_id) → categoría(id, hogar_id): la BD rechaza una categoría de otro hogar.
#    MATCH SIMPLE (el defecto): si categoria_id es NULL no se comprueba nada.
#    ON DELETE SET NULL (categoria_id): PostgreSQL ≥ 15 permite anular SOLO esa columna; sin la lista,
#    borrar una categoría intentaría poner también hogar_id a NULL y fallaría por NOT NULL.
#    DEFERRABLE INITIALLY DEFERRED, igual que las FK que crea Django.
SQL = """
ALTER TABLE finanzas_categoria
    ADD CONSTRAINT categoria_id_hogar_unico UNIQUE (id, hogar_id);
ALTER TABLE finanzas_movimiento
    ADD CONSTRAINT movimiento_categoria_mismo_hogar
    FOREIGN KEY (categoria_id, hogar_id) REFERENCES finanzas_categoria (id, hogar_id)
    ON DELETE SET NULL (categoria_id) DEFERRABLE INITIALLY DEFERRED;
"""
REVERSE = """
ALTER TABLE finanzas_movimiento DROP CONSTRAINT movimiento_categoria_mismo_hogar;
ALTER TABLE finanzas_categoria DROP CONSTRAINT categoria_id_hogar_unico;
"""


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0002_categorias_hogares_existentes")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
```

Las dos trampas están comentadas en la *migration*. La primera: sin `UNIQUE (id, hogar_id)` PostgreSQL no deja apuntar al par, aunque `id` ya sea único. La segunda: sin la lista `SET NULL (categoria_id)` (PostgreSQL 15+), borrar una categoría intentaría vaciar también `hogar_id`.

La categoría no es la única FK de un movimiento hacia algo de un hogar: la **cuenta** también, y el **comercio** desde §9. `clean()` y el *serializer* ya las comprueban, pero un `update(cuenta=…)` se los salta. En el repo, la misma FK compuesta para las dos llega más tarde, cuando el comercio ya es de cada hogar (la `0009`); si empiezas de cero, ponla junto a la de la categoría:

```python
# finanzas/migrations/0009_cuenta_y_comercio_mismo_hogar.py
from django.db import migrations

# Lo mismo que 0003 con la categoría, para las otras dos FK de un movimiento que apuntan a algo de un hogar:
# - la cuenta: ON DELETE RESTRICT, como la FK de Django (una cuenta con movimientos no se borra);
# - el comercio, que desde 0006-0008 también es de un hogar: ON DELETE SET NULL (comercio_id), solo esa columna.
# Así un update(cuenta=…) o update(comercio=…) con algo de otro hogar no entra, aunque se salte clean() y el
# serializer: la frontera entre hogares, también en la base de datos.
SQL = """
ALTER TABLE finanzas_cuenta
    ADD CONSTRAINT cuenta_id_hogar_unico UNIQUE (id, hogar_id);
ALTER TABLE finanzas_movimiento
    ADD CONSTRAINT movimiento_cuenta_mismo_hogar
    FOREIGN KEY (cuenta_id, hogar_id) REFERENCES finanzas_cuenta (id, hogar_id)
    ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE finanzas_comercio
    ADD CONSTRAINT comercio_id_hogar_unico UNIQUE (id, hogar_id);
ALTER TABLE finanzas_movimiento
    ADD CONSTRAINT movimiento_comercio_mismo_hogar
    FOREIGN KEY (comercio_id, hogar_id) REFERENCES finanzas_comercio (id, hogar_id)
    ON DELETE SET NULL (comercio_id) DEFERRABLE INITIALLY DEFERRED;
"""
REVERSE = """
ALTER TABLE finanzas_movimiento DROP CONSTRAINT movimiento_comercio_mismo_hogar;
ALTER TABLE finanzas_comercio DROP CONSTRAINT comercio_id_hogar_unico;
ALTER TABLE finanzas_movimiento DROP CONSTRAINT movimiento_cuenta_mismo_hogar;
ALTER TABLE finanzas_cuenta DROP CONSTRAINT cuenta_id_hogar_unico;
"""


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0008_comercio_unico_por_hogar")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
```

Es la pieza que cierra la frontera entre hogares en la base de datos (módulo 70, §9). Aquí va en un ejercicio para que la construyas tú; en tu proyecto, no la dejes para el final.

**2. *Data migration*.** Usa los *models* **históricos** (*historical models*) y una copia **congelada** de `normalizar` (si mañana cambias la función, la *migration* debe seguir haciendo lo mismo). Solo toca movimientos sin comercio, solo coincidencias exactas, y cada hogar con **sus** comercios: la clave es `(hogar_id, nombre_normalizado)` y cada `update` filtra también por hogar. (La del repositorio es de cuando el comercio era global, §9; esta es la que corresponde al modelo que tienes.)

```python
# finanzas/migrations/0004_asignar_comercios.py
import re
from collections import defaultdict
import unicodedata

from django.db import migrations

# Copia CONGELADA de finanzas.normalizacion.normalizar: si mañana cambia la función, esta migración
# debe seguir haciendo lo mismo que hizo el día que se escribió (por eso no se importa).
_RUIDO = re.compile(
    r"\b(s a u|s l u|s a|s l|sau|slu|sa|sl|sociedad|compra|tarj|tarjeta|pago|cargo|recibo|ref|n|\d{4,}|www|com|es)\b"
)


def normalizar(texto):
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = _RUIDO.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def asignar(apps, schema_editor):
    Comercio = apps.get_model("finanzas", "Comercio")
    Movimiento = apps.get_model("finanzas", "Movimiento")
    # cada hogar tiene sus comercios: la clave es (hogar, nombre normalizado)
    por_clave = {(h, n): pk for h, n, pk in Comercio.objects.values_list("hogar_id", "nombre_normalizado", "id")}
    if not por_clave:
        return
    # Se normalizan los pares (hogar, concepto) DISTINTOS (pocos) y se hace UN update por comercio. Con el
    # seed de 50.000 movimientos, `migrate` tarda unos segundos; fila a fila con bulk_update, varias veces más.
    conceptos_por_comercio = defaultdict(list)
    sin_comercio = Movimiento.objects.filter(comercio__isnull=True).values_list("hogar_id", "concepto").distinct()
    for hogar_id, concepto in sin_comercio.iterator():
        comercio_id = por_clave.get((hogar_id, normalizar(concepto)))
        if comercio_id:
            conceptos_por_comercio[(hogar_id, comercio_id)].append(concepto)
    for (hogar_id, comercio_id), conceptos in conceptos_por_comercio.items():
        Movimiento.objects.filter(hogar_id=hogar_id, comercio__isnull=True, concepto__in=conceptos).update(
            comercio_id=comercio_id
        )


class Migration(migrations.Migration):
    dependencies = [("finanzas", "0003_categoria_mismo_hogar")]
    # Reversa noop: no sabemos qué movimientos ya tenían comercio antes; quitarlos todos sería destructivo.
    operations = [migrations.RunPython(asignar, migrations.RunPython.noop)]
```

Tests (`finanzas/tests/test_mismo_hogar.py`). El de la *migration* usa `MigrationExecutor`: vuelve a `0003`, crea datos "antiguos" y migra hacia delante. Necesita `transaction=True` y, sobre todo, ***historical models*** (`executor.loader.project_state(...).apps`). Con las *factories* (los *models* actuales) el test pasaría hoy, pero se rompería en cuanto una *migration* posterior añada una columna, como la que el ejercicio 2 del módulo 76 añade a `Presupuesto`: al volver a `0003` esa columna no existe, y los *models* actuales (vía la *signal* `post_save` que comprueba presupuestos) la consultarían. Es la misma regla que dentro de una *data migration*.

```python
# finanzas/tests/test_mismo_hogar.py
import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from finanzas.models import Movimiento


@pytest.fixture
def dos_hogares(db):
    a, b = HogarFactory(), HogarFactory()
    return a, b, CuentaFactory(hogar=a), CategoriaFactory(hogar=b)


def test_clean_rechaza_categoria_de_otro_hogar(dos_hogares):
    a, b, cuenta_a, categoria_b = dos_hogares
    m = MovimientoFactory.build(hogar=a, cuenta=cuenta_a, categoria=categoria_b)
    with pytest.raises(ValidationError) as e:
        m.full_clean()
    assert "categoria" in e.value.message_dict


def test_la_bd_rechaza_categoria_de_otro_hogar(dos_hogares):
    a, b, cuenta_a, categoria_b = dos_hogares
    m = MovimientoFactory(hogar=a, cuenta=cuenta_a)
    # update() se salta clean() y el serializer: solo la BD puede pararlo.
    # La FK es DEFERRABLE INITIALLY DEFERRED: el error salta al confirmar, por eso SET CONSTRAINTS ALL IMMEDIATE.
    with pytest.raises(IntegrityError, match="movimiento_categoria_mismo_hogar"), transaction.atomic():
        with connection.cursor() as c:
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
        Movimiento.objects.filter(pk=m.pk).update(categoria=categoria_b)


def test_borrar_la_categoria_solo_anula_categoria(db):
    hogar = HogarFactory()
    categoria = CategoriaFactory(hogar=hogar)
    m = MovimientoFactory(hogar=hogar, cuenta=CuentaFactory(hogar=hogar), categoria=categoria)
    categoria.delete()
    m.refresh_from_db()
    assert m.categoria_id is None and m.hogar_id == hogar.pk


def test_api_tampoco_acepta_categoria_ajena(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    ajena = CategoriaFactory(hogar=HogarFactory())
    r = cliente(roles["miembro"]).post(
        f"/api/v1/hogares/{hogar.pk}/movimientos/",
        {"cuenta": cuenta.pk, "categoria": ajena.pk, "fecha": "2026-01-10", "importe": "-5", "concepto": "x"},
    )
    assert r.status_code == 400 and "categoria" in str(r.json())


@pytest.mark.django_db(transaction=True)
def test_migracion_asigna_comercios():
    antes = [("finanzas", "0003_categoria_mismo_hogar")]
    executor = MigrationExecutor(connection)
    executor.migrate(antes)  # la BD, como estaba ANTES de la migración de datos
    # ⚠️ Modelos HISTÓRICOS, no los de models.py ni las factories: las tablas aún no tienen las columnas
    # de migraciones posteriores, y los modelos actuales (y sus señales) las consultarían.
    apps = executor.loader.project_state(antes).apps
    Hogar, Cuenta = apps.get_model("hogares", "Hogar"), apps.get_model("finanzas", "Cuenta")
    Comercio, Movimiento = apps.get_model("finanzas", "Comercio"), apps.get_model("finanzas", "Movimiento")
    hogar = Hogar.objects.create(nombre="Casa")
    cuenta = Cuenta.objects.create(hogar=hogar, nombre="Común")
    # el modelo histórico no tiene el save() que normaliza: se rellena a mano
    mercadona = Comercio.objects.create(hogar=hogar, nombre="Mercadona", nombre_normalizado="mercadona")
    lidl = Comercio.objects.create(hogar=hogar, nombre="Lidl", nombre_normalizado="lidl")

    def mov(concepto, comercio=None):
        return Movimiento.objects.create(
            hogar=hogar, cuenta=cuenta, fecha="2026-10-01", importe=-1, concepto=concepto, comercio=comercio
        ).pk

    coincide, parecido, ya_tenia = mov("MERCADONA, S.A. 1234"), mov("MERCADONA MADRID"), mov("Mercadona", lidl)

    executor = MigrationExecutor(connection)  # el grafo cambió: hay que recargarlo
    executor.migrate(executor.loader.graph.leaf_nodes())

    comercio = dict(Movimiento.objects.values_list("pk", "comercio_id"))  # vale el histórico: solo leemos ids
    assert comercio[coincide] == mercadona.pk  # coincidencia exacta tras normalizar
    assert comercio[parecido] is None  # "mercadona madrid" ≠ "mercadona": nada de aproximaciones
    assert comercio[ya_tenia] == lidl.pk  # no pisa lo que ya estaba
```

```console
$ uv run pytest finanzas/tests/test_mismo_hogar.py
5 passed
$ uv run python manage.py migrate finanzas 0002 && uv run python manage.py migrate   # ida y vuelta
  Unapplying finanzas.0004_asignar_comercios... OK
  Unapplying finanzas.0003_categoria_mismo_hogar... OK
  Applying finanzas.0003_categoria_mismo_hogar... OK
  Applying finanzas.0004_asignar_comercios... OK
```

> 💡 Recorrer los 50.000 movimientos con `iterator()` + `bulk_update` tarda ~17 s. La de arriba normaliza solo los **conceptos distintos** (unas decenas) y lanza un `UPDATE` por comercio: ~6 s, y la mayoría es arrancar Django. En una *data migration*, piensa en conjuntos y no en filas.

**3. `EXPLAIN ANALYZE`.** Cuando hayas hecho el módulo 76, crear un presupuesto encola una *task* (la comprobación de alertas, vía `post_save`; los movimientos entran con `bulk_create`, que no avisa): entonces `seed` necesita RabbitMQ levantado (`docker compose up -d`) o `CELERY_BROKER_URL=memory://`. En este punto del curso no hace falta:

```console
$ uv run python manage.py seed --movimientos 50000
Hogar 2 con 50018 movimientos para demo@example.com
$ uv run python manage.py shell -c "
from finanzas.models import Movimiento
qs = Movimiento.objects.filter(hogar_id=2, fecha__gte='2026-09-01', fecha__lt='2026-10-01').select_related('categoria', 'cuenta')[:50]
print(qs.explain(analyze=True))"
Limit  (cost=0.73..54.41 rows=50 width=752) (actual time=0.118..0.447 rows=50 loops=1)
  ->  Nested Loop Left Join  (...)
        ->  Nested Loop  (...)
              ->  Index Scan using mov_hogar_fecha on finanzas_movimiento  (cost=0.42..2841.11 rows=2778 width=106) (actual time=0.071..0.295 rows=50 loops=1)
                    Index Cond: ((hogar_id = 2) AND (fecha >= '2026-09-01'::date) AND (fecha < '2026-10-01'::date))
              ->  Memoize  (...)  Hits: 49  Misses: 1
                    ->  Index Scan using finanzas_cuenta_pkey on finanzas_cuenta (...)
        ->  Memoize  (...)  Hits: 43  Misses: 7
              ->  Index Scan using categoria_id_hogar_unico on finanzas_categoria (...)
Execution Time: 0.573 ms
```

Fíjate en tres cosas. `Index Scan using mov_hogar_fecha` con las dos condiciones en `Index Cond`: el *index* filtra y además ya da el orden `-fecha, -id`, así que no hay `Sort`. `rows=50` en el `Limit`: PostgreSQL para al llegar a 50, no lee los ~2.800 del mes. Y los `Memoize`: las 50 filas comparten 1 cuenta y 7 categorías, y PostgreSQL 14+ las cachea. Haz `ANALYZE finanzas_movimiento` si acabas de cargar los datos; con estadísticas viejas el *query plan* puede ser otro.

</details>
