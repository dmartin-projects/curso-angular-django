# 75 · Proyecto: importar extractos bancarios

> **Objetivo:** importar el extracto del banco (CSV de cualquier banco o PDF) en dos fases: un **análisis** que lee, normaliza y clasifica cada fila **sin crear nada** (vista previa con duplicados y coincidencias), y, cuando el usuario confirma, una **importación por lotes en paralelo** con un *chord* de Celery, con progreso, *idempotent* por huella (*hash*), que **concilia** los gastos que ya se habían apuntado a mano o con un ticket, y que se puede **deshacer**.
>
> **Módulos que se aplican:** 06 (*conditional constraints*), 09 (`bulk_create`, `bulk_update`, `select_for_update`, *expressions* `F`), 15 (*signals*), 20 (archivos), 26 (Celery: `chord`, *errbacks*, *retries*), 31 (tests), 37 (*pagination*), 73, 74.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Primero de mes. Descargas el CSV del banco y quieres meterlo en la app. La versión ingenua son diez líneas: `csv.DictReader`, un `float()` para el importe y un `Movimiento.objects.create()` por fila. Falla de cinco maneras:

1. **El archivo no es el CSV que esperabas.** Tu banco usa `;`, está en Windows-1252 (las tildes salen como `Ã³`), tiene tres líneas con el titular y el IBAN antes de la cabecera y escribe `1.234,56`. `float("1.234,56")` revienta.
2. **Lo importas dos veces.** El extracto de noviembre repite los últimos días de octubre, o simplemente lo subes otra vez. Cada fila repetida es un gasto duplicado y el *dashboard* miente.
3. **Ya lo habías apuntado.** El gasto del súper lo creaste con la foto del ticket (módulo 74). El banco lo trae otra vez: duplicado.
4. **Te equivocas de cuenta.** Has creado 300 movimientos en la cuenta que no era. Borrarlos a mano es imposible.
5. **Un extracto de un año tiene miles de filas.** En la *request*, *timeout*. En una sola *task*, un minuto sin saber si va bien.

Importar un extracto parece fácil hasta que lo intentas:

| Problema | Solución en este módulo |
|---|---|
| Cada banco exporta distinto: `;` o `,`, UTF-8 o Windows-1252, líneas antes de la cabecera, importe en una columna o en dos (cargo/abono), `1.234,56` o `1,234.56` | Un lector que **detecta** todo eso y devuelve siempre la misma estructura |
| Los PDF no tienen columnas: solo texto, y un concepto largo ocupa dos líneas | Reconstruir registros por líneas, con *regular expressions*, y comprobar los saldos |
| El extracto de noviembre repite los últimos días de octubre | **Huella** (*hash*) por movimiento con *unique constraint* (RNF4) |
| Dos cafés iguales el mismo día son dos gastos, no un duplicado | Número de ocurrencia dentro de la huella |
| El gasto del súper ya se apuntó con el ticket (módulo 74) | **Conciliación** (*reconciliation*): la fila del banco se vincula al gasto existente |
| Un extracto de un año tiene miles de filas | Lotes en paralelo (*chord*) y progreso |
| "Me he equivocado de cuenta" | **Deshacer** la importación entera |

### La idea en una imagen

![Las dos fases de una importación: análisis en staging y chord de lotes](img/75-fases.svg)

- **Fase 1, análisis.** Una *task* lee el archivo, calcula una huella por fila y la clasifica: `crear`, `duplicada` o `conciliar`. Lo guarda en `FilaImportacion`, una tabla de ***staging*** (área de preparación). **No toca `Movimiento`.** El usuario ve la vista previa: qué se creará, qué se omite y qué se vinculará con un gasto que ya tenía.
- **Fase 2, importación.** Solo tras confirmar. Las filas se reparten en lotes de 500 y un ***chord*** de Celery los ejecuta en paralelo; cuando terminan **todos**, `finalizar` cierra la importación. Si uno falla sin remedio, el *errback* la marca como `error`.
- **Deshacer** es posible porque cada fila de *staging* sabe qué `Movimiento` creó o concilió.
- `bulk_create` no emite `post_save`, así que al terminar se envía un *signal* propio, `movimientos_cambiados`. Lo escuchan las alertas de presupuesto (76) y la *cache* del *dashboard* (77).

**Analogía: una mudanza.** Antes de meter nada en casa, lo descargas todo en el garaje (*staging*) y lo revisas con el inventario: esto es nuevo, esto ya lo tenía, esto es lo mismo que compré ayer. Solo entonces lo subes, en varios viajes a la vez (el *chord*). Y como cada caja lleva su etiqueta, si te has equivocado de piso, sabes exactamente qué devolver.

¿Cómo sabe el sistema que una fila "ya existe"? Con una **huella**: un *hash* de lo que identifica a un movimiento del banco.

![Cómo se calcula la huella y por qué el número de ocurrencia importa](img/75-huella.svg)

| | Huella del archivo (`huella_archivo`) | Huella del movimiento (`huella`) |
|---|---|---|
| Qué identifica | El archivo entero, byte a byte | Un movimiento del banco |
| Detecta | "Este CSV ya lo subiste" | "Esta fila ya está, aunque venga en otro extracto" |
| Dónde | `core/archivos.py` (módulo 74), en la subida | `importaciones/deduplicacion.py`, en el análisis |
| Garantía | `UniqueConstraint` condicional en `Importacion` | `UniqueConstraint(cuenta, huella)` en `Movimiento` (módulo 72) |

### Pruébalo: leer un CSV de banco y reimportar sin duplicar

Solo Python estándar. Dos extractos que se solapan: el de noviembre repite los dos cafés del día 5, escritos de otra forma.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/75-extracto/`, fuera de Gastos. Crea ahí `extracto_lab.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
python3 extracto_lab.py
```

```python
# extracto_lab.py
import csv
import hashlib
import io
from collections import Counter
from decimal import Decimal

OCTUBRE = "Titular;ANA\n\nFecha;Concepto;Importe\n04/10/2026;RECIBO LUZ;-61,22\n05/10/2026;CAFETERÍA LA PLAZA;-1,50\n05/10/2026;CAFETERÍA LA PLAZA;-1,50\n"
NOVIEMBRE = "Fecha;Concepto;Importe\n05/10/2026;Cafeteria la Plaza;-1,50\n05/10/2026;CAFETERIA LA PLAZA;-1,50\n06/10/2026;FARMACIA;-1.008,95\n"


def importe(texto):  # "-1.008,95" → Decimal("-1008.95")
    return Decimal(texto.replace(".", "").replace(",", "."))


def normalizar(texto):  # "CAFETERÍA LA PLAZA" y "Cafeteria la Plaza" → lo mismo
    return texto.lower().replace("í", "i").strip()


def decodificar(datos):  # muchos bancos españoles exportan en Windows-1252
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252")


def leer(contenido):
    filas = list(csv.reader(io.StringIO(contenido), delimiter=";"))
    i = next(n for n, f in enumerate(filas) if f[:1] == ["Fecha"])  # la cabecera no está en la línea 1
    return [(f[0], f[1], importe(f[2])) for f in filas[i + 1 :] if f]


def huellas(cuenta, filas):
    vistas = Counter()
    for fecha, concepto, imp in filas:
        base = (cuenta, fecha, f"{imp:.2f}", normalizar(concepto))
        vistas[base] += 1  # nº de ocurrencia: el 2º café del día es #2, no un duplicado
        yield hashlib.sha256("|".join(map(str, (*base, vistas[base]))).encode()).hexdigest()[:8], concepto, imp


en_bd = set()  # en Gastos: UniqueConstraint(cuenta, huella) en PostgreSQL
for nombre, archivo in (("octubre", OCTUBRE.encode("cp1252")), ("noviembre", NOVIEMBRE.encode())):
    for h, concepto, imp in huellas(1, leer(decodificar(archivo))):
        accion = "duplicada" if h in en_bd else "crear"
        en_bd.add(h)
        print(f"{nombre:9} {h} {accion:9} {concepto:20} {imp:>9}")
```

```text
octubre   53d78355 crear     RECIBO LUZ              -61.22
octubre   01fbc837 crear     CAFETERÍA LA PLAZA       -1.50
octubre   485ff76c crear     CAFETERÍA LA PLAZA       -1.50
noviembre 01fbc837 duplicada Cafeteria la Plaza       -1.50
noviembre 485ff76c duplicada CAFETERIA LA PLAZA       -1.50
noviembre f2d5447c crear     FARMACIA              -1008.95
```

Lo que tienes que ver:

- El primer archivo está en Windows-1252 y con la cabecera en la línea 3; el segundo, en UTF-8. **A partir de `leer()`, los dos son la misma lista de tuplas.** Es lo que hace `lectores.py` con muchos más casos.
- Los cafés de noviembre están escritos distinto, pero **dan la misma huella** que los de octubre: el concepto se normaliza antes del *hash*. Solo se crea la farmacia.
- **Rómpelo:** cambia `(*base, vistas[base])` por `base` (sin número de ocurrencia). El segundo café de octubre sale como `duplicada`: has perdido un gasto real. Es el error contrario al duplicado, y es más difícil de ver.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `_decodificar` (UTF-16 si trae su BOM (*Byte Order Mark*); si no, `utf-8-sig` y luego `cp1252`) | Bancos que exportan en Windows-1252 o UTF-16; el BOM de Excel | Tildes rotas, o `UnicodeDecodeError` |
| `_localizar_cabecera` (separadores × sinónimos) | Cabecera desplazada, `;` o `,`, nombres de columna distintos | Un lector por banco, o `csv.Sniffer` que se confunde |
| `parsear_importe` | `1.234,56`, `1,234.56`, `(12,00)`, `12,00-` | Importes multiplicados por mil o con el signo cambiado |
| `comprobar_saldos` | Detectar filas mal leídas o perdidas | Un PDF mal interpretado pasa sin avisar |
| `FilaImportacion` (*staging*) | Vista previa sin crear nada; base para deshacer | Importar a ciegas; no saber qué borrar al deshacer |
| Huella + nº de ocurrencia + `UniqueConstraint` | Reimportar sin duplicar, sin perder gastos repetidos legítimos | Duplicados, o el segundo café descartado |
| Conciliación (`coincide_con`) | El gasto ya existía (manual o de ticket) | El súper aparece dos veces |
| `chord` + `importar_lote` con `select_for_update` | Miles de filas en paralelo; una entrega duplicada no crea nada | Una *task* eterna, o lotes repetidos que duplican |
| *Errback* (`on_error`) | Un lote que falla no deja la importación colgada | `importando` para siempre |
| `movimientos_cambiados` | `bulk_create` y `update()` no emiten `post_save` | *Dashboard* con datos viejos; alertas que no saltan |
| `deshacer` | "Me he equivocado de cuenta" | Borrar cientos de movimientos a mano |

### Dónde encaja en Gastos

- **Antes.** El módulo 72 puso `Movimiento.huella` y la `UniqueConstraint(cuenta, huella)`. El 73 dio `DelHogarViewSet` y `roles_por_accion` (aquí, solo un `admin` puede deshacer). El 74 dejó el patrón `202` + *task* idempotente, `core/archivos.py` (`huella_archivo`) y `finanzas/services/comercios.py`, que aquí reconoce el comercio y sugiere la categoría de cada fila.
- **Este módulo.** Crea la app `importaciones/`: `lectores.py` (CSV y PDF), `deduplicacion.py` (huellas), `services.py` (las dos fases y deshacer), `tasks.py` (el *chord*) y `api/`. Añade el *signal* `movimientos_cambiados` en `finanzas/signals.py`.
- **Después.** El 76 escucha `importacion_analizada`, `importacion_progreso` e `importacion_terminada` para la barra de progreso en *real-time*, y `movimientos_cambiados` para las alertas de presupuesto. El 77 invalida la *cache* del *dashboard* con ese mismo *signal*. El 79 deshace importaciones desde el *backoffice*. El 81 pinta la subida, la vista previa y el progreso (`features/importaciones/`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué separar el análisis de la importación, si se podría crear todo directamente?</summary>

Porque el usuario tiene que **ver antes de crear**: cuántas filas son nuevas, cuáles se omiten y cuáles se vincularán con gastos que ya tenía, y poder separar una conciliación equivocada. Y porque la tabla de *staging* es la que permite deshacer: cada fila sabe qué movimiento creó.
</details>

<details>
<summary>2. Dos cafés de 1,50 € el mismo día en el mismo bar. ¿Qué pasa con y sin número de ocurrencia en la huella?</summary>

Sin él, los dos tienen la misma huella y el segundo se descarta como duplicado: **pierdes un gasto real**. Con él, son `…|1` y `…|2`, y lo siguen siendo en cualquier otro extracto que traiga ese día, así que reimportar sigue sin duplicar.
</details>

<details>
<summary>3. Dos importaciones solapadas confirman a la vez y las dos van a crear la misma fila. ¿Quién lo impide?</summary>

La base de datos. La `UniqueConstraint(cuenta, huella)` hace que una de las dos reciba `IntegrityError`. Su lote se deshace entero (*transaction*), la *task* se reintenta (`autoretry_for=(IntegrityError, …)`) y en el *retry* esa fila ya aparece como duplicada. El código de la aplicación no tiene que ganar ninguna *race condition*.
</details>

<details>
<summary>4. Importas 400 movimientos con <code>bulk_create</code> y el <i>dashboard</i> sigue enseñando el total de ayer. ¿Por qué?</summary>

La *cache* del *dashboard* se invalida con `post_save`/`post_delete`, y `bulk_create` (como `QuerySet.update()`) **no emite `post_save`**. `QuerySet.delete()` sí emite `post_delete`, pero uno por fila. Por eso `finalizar` y `deshacer` envían `movimientos_cambiados` en `on_commit`, un solo aviso con el hogar y los meses afectados.
</details>

> **Ahora sí, el detalle.** La preparación y el *signal* `movimientos_cambiados` (§1), los *models* con la tabla de *staging* (§2), los lectores de CSV y PDF (§3), la huella de cada movimiento (§4), los *services* con el análisis, la importación por lotes y deshacer (§5), el *chord* de *tasks* (§6), la API (§7) y los tests (§8).

---

## 1. Preparación

```bash
uv run python manage.py startapp importaciones
mkdir -p importaciones/api importaciones/tests && touch importaciones/api/__init__.py importaciones/tests/__init__.py
rm importaciones/tests.py importaciones/views.py
uv add weasyprint     # la usaremos para los informes (módulo 78); en los tests, para fabricar PDF de prueba
```

WeasyPrint necesita Pango en el sistema (módulo 21): ya está en el contenedor de desarrollo (módulo 00) y en la imagen de producción (módulo 64). Como registra cada paso de cada PDF en nivel `INFO`, sube sus *loggers* a `WARNING` en `LOGGING` (módulo 30):

```python
# config/settings/base.py (LOGGING)
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
        "httpx": {"level": "WARNING"},
        "weasyprint": {"level": "WARNING"},  # registra cada paso de cada PDF en INFO
        "fontTools": {"level": "WARNING"},
    },
```

Registra `"importaciones"` en `PROPIAS` y añade sus URL en `config/api_urls.py` (`path("", include("importaciones.api.urls"))`). Ajustes:

```python
# config/settings/base.py
# ── Importación de extractos (módulo 75) ──
IMPORTACION_TAMANO_MAXIMO = 5 * 1024 * 1024  # 5 MB
IMPORTACION_TAMANO_LOTE = 500  # filas por tarea del chord
IMPORTACION_DIAS_CONCILIACION = 3  # un gasto manual o de ticket y la fila del banco pueden diferir unos días
```

La huella del archivo para detectar subidas repetidas ya la tenemos en `core/archivos.py` (módulo 74). Lo que falta es un *signal* propio en `finanzas` para avisar de **cambios en bloque** (*bulk*): `bulk_create` y `QuerySet.update()` **no emiten `post_save`** (módulo 15), y `QuerySet.delete()` emite un `post_delete` por cada fila borrada (Django las carga en memoria para poder avisar), no uno por la operación. Sin un aviso propio, quien guarde en *cache* datos de movimientos (el *dashboard*, módulo 77) o vigile presupuestos (módulo 76) no se enteraría de una importación:

```python
# finanzas/signals.py
from django.dispatch import Signal, receiver

from hogares.signals import hogar_creado

from .services.categorias import crear_categorias_por_defecto

# Cambios en bloque: bulk_create y update() de QuerySet no emiten post_save; delete() de QuerySet emite un
# post_delete por fila. Este aviso es uno por operación.
# Argumentos: hogar_id, meses (set de date, día 1). Lo escuchan el dashboard (77) y las alertas (76).
movimientos_cambiados = Signal()


@receiver(hogar_creado, dispatch_uid="finanzas_categorias_por_defecto")
def al_crear_hogar(sender, hogar, **kwargs):
    crear_categorias_por_defecto(hogar)
```

## 2. *Models*: importación y área de preparación (*staging*)

```python
# importaciones/models.py
import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from finanzas.models import Cuenta, Movimiento
from hogares.models import Hogar


def ruta_importacion(instancia: "Importacion", nombre: str) -> str:
    return f"importaciones/{instancia.hogar_id}/{uuid.uuid4().hex}{Path(nombre).suffix.lower()}"


class Importacion(ModeloConFechas):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", _("Pendiente")
        ANALIZANDO = "analizando", _("Analizando")
        VISTA_PREVIA = "vista_previa", _("Vista previa")
        IMPORTANDO = "importando", _("Importando")
        COMPLETADA = "completada", _("Completada")
        ERROR = "error", _("Error")
        DESHECHA = "deshecha", _("Deshecha")

    class Formato(models.TextChoices):
        CSV = "csv", "CSV"
        PDF = "pdf", "PDF"

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="importaciones")
    cuenta = models.ForeignKey(Cuenta, on_delete=models.RESTRICT, related_name="importaciones")
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    archivo = models.FileField(upload_to=ruta_importacion)
    nombre_original = models.CharField(max_length=200)
    formato = models.CharField(max_length=3, choices=Formato)
    huella_archivo = models.CharField(max_length=64, editable=False)

    estado = models.CharField(max_length=12, choices=Estado, default=Estado.PENDIENTE)
    total_filas = models.PositiveIntegerField(default=0)
    procesadas = models.PositiveIntegerField(default=0)  # avanza lote a lote (progreso)
    creados = models.PositiveIntegerField(default=0)
    conciliados = models.PositiveIntegerField(default=0)
    duplicados = models.PositiveIntegerField(default=0)
    avisos = models.JSONField(default=list, blank=True)  # [{"linea": 7, "mensaje": "…"}]
    resumen = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    terminado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("importación")
        verbose_name_plural = _("importaciones")
        ordering = ["-creado"]
        constraints = [
            # el mismo extracto no se importa dos veces… salvo que la importación anterior se deshiciera o fallara
            models.UniqueConstraint(
                fields=["hogar", "huella_archivo"],
                condition=~Q(estado__in=["deshecha", "error"]),
                name="importacion_archivo_unico_activo",
            ),
        ]

    def __str__(self):
        return f"{self.nombre_original} ({self.get_estado_display()})"

    @property
    def progreso(self) -> int:
        if self.estado == self.Estado.COMPLETADA:
            return 100
        a_importar = self.resumen.get("a_importar", 0)
        return min(100, self.procesadas * 100 // a_importar) if a_importar else 0


class FilaImportacion(models.Model):
    """Área de preparación (*staging*): lo leído del archivo, ya normalizado, antes de crear nada."""

    class Accion(models.TextChoices):
        CREAR = "crear", _("Crear")
        DUPLICADA = "duplicada", _("Ya existe")
        CONCILIAR = "conciliar", _("Coincide con un gasto existente")

    importacion = models.ForeignKey(Importacion, on_delete=models.CASCADE, related_name="filas")
    numero = models.PositiveIntegerField()  # línea del archivo (para los mensajes)
    fecha = models.DateField()
    concepto = models.CharField(max_length=255)
    importe = models.DecimalField(max_digits=12, decimal_places=2)
    huella = models.CharField(max_length=64)
    accion = models.CharField(max_length=10, choices=Accion)
    coincide_con = models.ForeignKey(Movimiento, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    movimiento = models.ForeignKey(Movimiento, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["numero"]
        constraints = [models.UniqueConstraint(fields=["importacion", "numero"], name="fila_numero_unico")]
        indexes = [models.Index(fields=["importacion", "accion"], name="fila_importacion_accion")]

    def __str__(self):
        return f"{self.fecha} {self.concepto} {self.importe}"
```

```bash
uv run python manage.py makemigrations importaciones && uv run python manage.py migrate
```

- **`FilaImportacion` es un área de preparación (*staging*)**: el análisis guarda aquí lo leído, ya normalizado y clasificado, **sin tocar `Movimiento`**. La vista previa es una *query* normal y paginada sobre esta tabla; confirmar es procesar sus filas; deshacer es seguir sus enlaces. Es el patrón de cualquier importación seria (ETL).
- **`accion`** dice qué se hará con cada fila: `crear`, `duplicada` (ya existe, se omite) o `conciliar`: coincide con un gasto que ya existía y no tiene huella (manual o de ticket). No se crea otro movimiento: ese gasto recibe la huella de la fila, y desde entonces cuenta como importado.
- ***Conditional unique constraint*** (módulo 06): el mismo archivo no se importa dos veces en el mismo hogar… **salvo** que la importación anterior se deshiciera o fallara. Una `UniqueConstraint` normal impediría reintentarlo nunca.
- **Contadores separados** (`procesadas`, `creados`, `conciliados`, `duplicados`): los actualizan varios lotes **a la vez**, así que se incrementan con `F()` en la base de datos (módulo 09), nunca leyendo y escribiendo desde Python (sería una *race condition*).
- **`progreso`** es una *property* calculada que el *serializer* expone: el *frontend* pinta una barra con ella (y en el módulo 76, en *real-time*).

## 3. Leer cualquier extracto

```python
# importaciones/lectores.py
"""Lectura de extractos bancarios: CSV (cualquier banco) y PDF (formato de líneas habitual).

Cada banco exporta a su manera: separador `;` o `,`, codificación UTF-8 o Windows-1252, líneas de
cabecera antes de la tabla, importe en una columna o en dos (cargo/abono), "1.234,56" o "1,234.56"…
Aquí se detecta todo eso y se devuelve siempre lo mismo: una lista de `FilaLeida`.
"""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pypdfium2 as pdfium


class ExtractoNoValido(Exception):
    pass


@dataclass
class FilaLeida:
    numero: int
    fecha: date
    concepto: str
    importe: Decimal
    saldo: Decimal | None = None


@dataclass
class Lectura:
    filas: list[FilaLeida] = field(default_factory=list)
    avisos: list[dict] = field(default_factory=list)

    def aviso(self, linea: int, mensaje: str) -> None:
        self.avisos.append({"linea": linea, "mensaje": mensaje})


# ── Valores ──
FORMATOS_FECHA = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y")


def parsear_fecha(texto: str) -> date:
    texto = texto.strip()
    for formato in FORMATOS_FECHA:
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(f"Fecha no reconocida: {texto!r}")


def parsear_importe(texto: str) -> Decimal:
    """'-1.234,56' · '1,234.56' · '45,3 €' · '(12,00)' · '12,00-' · '−3,10' → Decimal."""
    t = re.sub(r"[\s\xa0€]|EUR", "", texto.strip()).replace("−", "-")
    negativo = t.startswith("-") or t.endswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("-+()")
    if "," in t and "." in t:  # el separador decimal es el que aparece el último
        miles, decimal = (".", ",") if t.rfind(",") > t.rfind(".") else (",", ".")
    elif "," in t or "." in t:
        sep = "," if "," in t else "."
        # "1.234" o "12,345" (tres cifras tras un único separador) son miles; "45,3" o "45.30", decimales
        miles, decimal = (sep, None) if t.count(sep) > 1 or len(t.rsplit(sep, 1)[1]) == 3 else (None, sep)
    else:
        miles = decimal = None
    if miles:
        t = t.replace(miles, "")
    if decimal:
        t = t.replace(decimal, ".")
    try:
        valor = Decimal(t)
    except InvalidOperation as e:
        raise ValueError(f"Importe no reconocido: {texto!r}") from e
    return -valor if negativo else valor


def _limpiar_concepto(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()[:255]


# ── CSV ──
SINONIMOS = {  # por prioridad: "fecha operación" antes que "fecha valor"
    "fecha": ("fecha operacion", "fecha", "f operacion", "fecha de operacion", "fecha valor", "date"),
    "concepto": ("concepto", "descripcion", "movimiento", "detalle", "concepto comun", "description"),
    "importe": ("importe", "importe eur", "cantidad", "amount"),
    "cargo": ("cargo", "cargos", "debe"),
    "abono": ("abono", "abonos", "haber"),
    "saldo": ("saldo", "balance"),
}


def _clave(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", t)).strip()


def _columnas(cabecera: list[str]) -> dict[str, int] | None:
    claves = [_clave(c) for c in cabecera]
    columnas = {}
    for campo, sinonimos in SINONIMOS.items():
        for sinonimo in sinonimos:
            if sinonimo in claves:
                columnas[campo] = claves.index(sinonimo)
                break
    tiene_importe = "importe" in columnas or {"cargo", "abono"} <= columnas.keys()
    return columnas if {"fecha", "concepto"} <= columnas.keys() and tiene_importe else None


def _decodificar(contenido: bytes) -> str:
    if contenido.startswith((b"\xff\xfe", b"\xfe\xff")):  # UTF-16 con BOM: Excel ("Texto Unicode") y algún banco
        return contenido.decode("utf-16")
    for codificacion in ("utf-8-sig", "cp1252"):  # cp1252 descodifica casi todo: va la última
        try:
            return contenido.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise ExtractoNoValido("No se reconoce la codificación del archivo.")


def _localizar_cabecera(texto: str) -> tuple[list[list[str]], int, dict[str, int]]:
    """Prueba cada separador: el bueno es el que permite encontrar la cabecera.

    `csv.Sniffer` no sirve aquí: se confunde con las líneas de antes de la tabla (titular, IBAN…),
    que tienen otro número de columnas.
    """
    for separador in (";", ",", "\t", "|"):
        filas = list(csv.reader(io.StringIO(texto), delimiter=separador))
        for i, fila in enumerate(filas[:25]):  # la cabecera puede no estar en la primera línea
            if columnas := _columnas(fila):
                return filas, i, columnas
    raise ExtractoNoValido("No se encuentran las columnas de fecha, concepto e importe.")


def leer_csv(contenido: bytes) -> Lectura:
    filas, i, columnas = _localizar_cabecera(_decodificar(contenido))
    lectura = Lectura()
    for numero, fila in enumerate(filas[i + 1 :], start=i + 2):
        if not any(c.strip() for c in fila):
            continue
        try:
            if "importe" in columnas:
                importe = parsear_importe(fila[columnas["importe"]])
            else:  # dos columnas: cargo (positivo, es un gasto) y abono
                cargo, abono = fila[columnas["cargo"]].strip(), fila[columnas["abono"]].strip()
                # Por el valor, no por el texto: muchos bancos rellenan con "0,00" la columna que no toca
                importe = (parsear_importe(abono) if abono else 0) - abs(parsear_importe(cargo) if cargo else 0)
            if importe == 0:  # una comisión de 0,00: no es un movimiento (y la constraint lo rechazaría)
                lectura.aviso(numero, "Fila sin importe: se ignora.")
                continue
            saldo = (
                parsear_importe(fila[columnas["saldo"]]) if "saldo" in columnas and fila[columnas["saldo"]] else None
            )
            lectura.filas.append(
                FilaLeida(
                    numero=numero,
                    fecha=parsear_fecha(fila[columnas["fecha"]]),
                    concepto=_limpiar_concepto(fila[columnas["concepto"]]),
                    importe=importe,
                    saldo=saldo,
                )
            )
        except (ValueError, IndexError) as e:
            lectura.aviso(numero, f"Fila ignorada: {e}")
    return lectura


# ── PDF ──
FECHA = r"\d{2}/\d{2}/\d{4}"
IMPORTE = r"[-−]?\d{1,3}(?:\.\d{3})*,\d{2}"
INICIO = re.compile(rf"^{FECHA}\s")
COMPLETO = re.compile(rf"\s{IMPORTE}$")
REGISTRO = re.compile(
    rf"^(?P<fecha>{FECHA})\s+(?:{FECHA}\s+)?(?P<concepto>.+?)\s+(?P<importe>{IMPORTE})(?:\s+(?P<saldo>{IMPORTE}))?$"
)


def leer_pdf(contenido: bytes) -> Lectura:
    try:
        pdf = pdfium.PdfDocument(contenido)
    except pdfium.PdfiumError as e:
        raise ExtractoNoValido("El PDF está dañado o protegido con contraseña.") from e
    try:
        texto = "\n".join(pagina.get_textpage().get_text_range() for pagina in pdf)
    finally:
        pdf.close()
    if not texto.strip():
        raise ExtractoNoValido("El PDF no tiene texto (¿es un escaneo?). Descarga el extracto en CSV.")

    # Un movimiento empieza por una fecha y termina con su importe; un concepto largo ocupa varias líneas
    registros: list[list[str]] = []
    for linea in (linea.strip() for linea in texto.splitlines()):
        if INICIO.match(linea):
            registros.append([linea])
        elif registros and linea and not COMPLETO.search(" ".join(registros[-1])):
            registros[-1].append(linea)  # continuación del concepto; cabeceras y pies de página se ignoran

    lectura = Lectura()
    for numero, partes in enumerate(registros, start=1):
        if (m := REGISTRO.match(" ".join(partes))) and parsear_importe(m["importe"]) == 0:
            lectura.aviso(numero, "Fila sin importe: se ignora.")
        elif m:
            lectura.filas.append(
                FilaLeida(
                    numero=numero,
                    fecha=parsear_fecha(m["fecha"]),
                    concepto=_limpiar_concepto(m["concepto"]),
                    importe=parsear_importe(m["importe"]),
                    saldo=parsear_importe(m["saldo"]) if m["saldo"] else None,
                )
            )
        else:
            lectura.aviso(numero, f"No se ha podido leer: {' '.join(partes)[:80]}")
    return lectura


def comprobar_saldos(lectura: Lectura) -> None:
    """Si hay saldo, cada fila debe cuadrar con la anterior: detecta filas mal leídas o que faltan."""
    anterior = None
    for fila in lectura.filas:
        if fila.saldo is None:
            anterior = None
            continue
        if anterior is not None:
            # el extracto puede venir en orden ascendente o descendente
            if fila.saldo != anterior.saldo + fila.importe and anterior.saldo != fila.saldo + anterior.importe:
                lectura.aviso(fila.numero, "El saldo no cuadra con la fila anterior: revisa que no falte ninguna.")
        anterior = fila


def leer(contenido: bytes, formato: str) -> Lectura:
    lectura = leer_pdf(contenido) if formato == "pdf" else leer_csv(contenido)
    comprobar_saldos(lectura)
    return lectura
```

- **El separador correcto es el que permite encontrar la cabecera.** Se prueba `;`, `,`, tabulador y `|`; con cada uno se buscan, en las 25 primeras líneas, las columnas de fecha, concepto e importe (o cargo y abono) por **sinónimos normalizados** (sin acentos ni puntuación: "Fecha operación", "F. Operación" y "FECHA OPERACION" son lo mismo).

> 🔎 **Comprobado:** `csv.Sniffer().sniff()` lanza `csv.Error: Could not determine delimiter` con el CSV de ejemplo del banco "A" de los tests, porque las líneas de antes de la tabla (titular, IBAN, una línea vacía) tienen otro número de columnas. Probar separadores contra la cabecera esperada es más fiable para este caso.

- ***Encoding***: si el archivo empieza por el BOM de UTF-16 (`FF FE` o `FE FF`: Excel lo hace al guardar como "Texto Unicode", y algún banco también), UTF-16. Si no, primero UTF-8 (`utf-8-sig` además quita el BOM que añade Excel); si falla, Windows-1252, que es lo que exportan muchos bancos españoles. Va la última porque descodifica casi cualquier secuencia de bytes, aunque sea basura.
- **`parsear_importe`** resuelve la ambigüedad con una regla simple: si el texto tiene **un punto y también una coma**, el decimal es el que aparece el último (`1.234,56` → coma; `1,234.56` → punto); si solo tiene uno de los dos, tres cifras detrás significan miles (`1.234`) y una o dos, decimales (`45,3`). También entiende negativos como `(12,00)`, `12,00-` y el signo menos tipográfico `−` que pegan algunos PDF.
- **Una fila mala no para la importación**: se registra un aviso con su número de línea y se sigue. El usuario lo verá en la vista previa.
- **Cargo y abono se deciden por el valor, no por el texto.** Muchos bancos escriben `0,00` en la columna que no toca: con `if cargo: importe = -cargo`, una fila `Cargo=0,00; Abono=2.100,00` daría 0, porque la celda de cargo no está vacía.
- **Una fila de importe 0 se ignora con aviso** (una "comisión de mantenimiento 0,00"): no es un movimiento, y la *constraint* `movimiento_importe_no_cero` (módulo 72) la rechazaría al importar. En el §6 verás que un `IntegrityError` así haría fallar su lote entero: tres reintentos que fallarían igual (no es una carrera) y la importación en `error` a medias.
- **PDF**: el texto de un PDF no tiene columnas. Un movimiento **empieza** por una fecha a principio de línea y **termina** cuando aparece su importe; las líneas intermedias son la continuación del concepto. Las cabeceras y pies de página ("Página 1 de 3") se ignoran porque llegan cuando el registro anterior ya está completo.

> 🔎 **Comprobado:** en el PDF que fabrica el test (una tabla HTML de 12 cm convertida con WeasyPrint), pypdfium2 devuelve las fechas en una línea, el concepto "COMPRA TARJ. MERCADONA VALENCIA CENTRO COMERCIAL" **partido en seis** (una palabra por línea, porque la celda es estrecha) y los importes en otra. Por eso los registros se reconstruyen línea a línea hasta encontrar el importe.

- **`comprobar_saldos`**: si el extracto trae saldo, cada fila debe cumplir `saldo = saldo anterior + importe` (o al revés, si viene en orden descendente). Si no cuadra, falta una fila o se ha leído mal: aviso. Es la mejor defensa contra un PDF mal interpretado.
- **No hay un lector "universal" de PDF.** Este entiende el formato de líneas más habitual (fecha, fecha valor opcional, concepto, importe, saldo opcional). Si tu banco usa otro, añade su *regular expression*; y si el PDF es un escaneo sin texto, el mensaje pide el CSV (que todos los bancos ofrecen).

## 4. La huella de cada movimiento

```python
# importaciones/deduplicacion.py
"""Huella de un movimiento importado: lo identifica aunque se importe otra vez (RNF4)."""

import hashlib
from collections import Counter

from finanzas.normalizacion import normalizar

from .lectores import FilaLeida


def huellas(cuenta_id: int, filas: list[FilaLeida]) -> list[str]:
    """sha256(cuenta | fecha | importe | concepto normalizado | nº de ocurrencia).

    El nº de ocurrencia distingue dos movimientos idénticos legítimos (dos cafés de 1,50 € el mismo día
    en el mismo bar): el primero es #1 y el segundo #2, en este extracto y en cualquier otro que los incluya.
    """
    vistas: Counter = Counter()
    resultado = []
    for fila in filas:
        base = (cuenta_id, fila.fecha.isoformat(), f"{fila.importe:.2f}", normalizar(fila.concepto))
        vistas[base] += 1
        texto = "|".join(map(str, (*base, vistas[base])))
        resultado.append(hashlib.sha256(texto.encode()).hexdigest())
    return resultado
```

La huella identifica un movimiento **del banco** de forma estable: el mismo movimiento produce la misma huella aunque venga en otro extracto, con otro orden o con el concepto escrito de otra forma ("CAFETERÍA LA PLAZA" y "Cafeteria la Plaza" normalizan igual). Con la *unique constraint* `(cuenta, huella)` del módulo 72, la base de datos **garantiza** que nunca habrá dos.

El número de ocurrencia resuelve el caso difícil: dos cafés de 1,50 € el mismo día en el mismo bar son dos gastos legítimos. Sin él tendrían la misma huella y el segundo se descartaría como duplicado. Con él, son `…|1` y `…|2` en este extracto **y en cualquier otro** que incluya ese día.

Tiene dos límites. Si otro extracto trae solo uno de los dos cafés, será el #1 y saldrá `duplicada` aunque sea el segundo: se pierde un gasto. Si el banco cambia el concepto entre "retenido" y "liquidado", la huella cambia y sale `crear`: un duplicado. Para los dos, la red es la vista previa: el usuario ve las acciones antes de confirmar.

## 5. *Services*

```python
# importaciones/exceptions.py
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class EstadoNoPermitido(ErrorDeDominio):
    codigo = "importacion_estado_no_permitido"
    mensaje = _("La importación no está en un estado que permita esta operación.")
```

```python
# importaciones/signals.py
from django.dispatch import Signal

# Argumentos: importacion. Los escucha el módulo 76 (notificaciones y barra de progreso en tiempo real).
importacion_analizada = Signal()
importacion_progreso = Signal()
importacion_terminada = Signal()
```

```python
# importaciones/services.py
"""Importación de extractos en dos fases: análisis con vista previa y, tras confirmar, importación por lotes.

pendiente ─▶ analizando ─▶ vista_previa ─(confirmar)─▶ importando ─▶ completada ─(deshacer)─▶ deshecha
                 └────────────────────────────────────────┴─▶ error
"""

from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone

from finanzas.models import Movimiento
from finanzas.normalizacion import normalizar
from finanzas.services.comercios import reconocer_comercio, sugerir_categoria
from finanzas.signals import movimientos_cambiados

from . import lectores
from .deduplicacion import huellas
from .exceptions import EstadoNoPermitido
from .models import FilaImportacion, Importacion
from .signals import importacion_analizada, importacion_progreso, importacion_terminada

E = Importacion.Estado
A = FilaImportacion.Accion


def _avisar(senal, importacion_id: int) -> None:
    transaction.on_commit(
        lambda: senal.send_robust(sender=Importacion, importacion=Importacion.objects.get(pk=importacion_id))
    )


# ── 1. Subida ──
def subir(*, hogar, cuenta, archivo, formato: str, huella_archivo: str, usuario) -> Importacion:
    from .tasks import analizar_importacion

    importacion = Importacion.objects.create(
        hogar=hogar,
        cuenta=cuenta,
        subido_por=usuario,
        archivo=archivo,
        nombre_original=archivo.name[:200],
        formato=formato,
        huella_archivo=huella_archivo,
    )
    transaction.on_commit(lambda: analizar_importacion.delay(importacion.pk))
    return importacion


# ── 2. Análisis: leer, normalizar y clasificar cada fila (sin crear ningún movimiento) ──
def analizar(importacion_id: int) -> Importacion | None:
    reclamar = Importacion.objects.filter(pk=importacion_id, estado=E.PENDIENTE)
    if not reclamar.update(estado=E.ANALIZANDO, actualizado=timezone.now()):  # update() no toca auto_now
        return None  # entrega duplicada: otro worker ya lo está analizando
    imp = Importacion.objects.get(pk=importacion_id)
    try:
        with imp.archivo.open("rb") as f:
            lectura = lectores.leer(f.read(), imp.formato)
    except lectores.ExtractoNoValido as e:
        fallar(importacion_id, str(e))
        return None
    if not lectura.filas:
        fallar(importacion_id, "No se ha encontrado ningún movimiento en el archivo.")
        return None

    filas = clasificar(imp, lectura.filas)
    duplicadas = sum(f.accion == A.DUPLICADA for f in filas)
    with transaction.atomic():
        FilaImportacion.objects.bulk_create(filas, batch_size=1000)
        imp.total_filas = len(filas)
        imp.duplicados = duplicadas
        imp.avisos = lectura.avisos
        imp.resumen = {
            "desde": min(f.fecha for f in filas).isoformat(),
            "hasta": max(f.fecha for f in filas).isoformat(),
            "gastos": str(sum(f.importe for f in filas if f.importe < 0)),
            "ingresos": str(sum(f.importe for f in filas if f.importe > 0)),
            "duplicadas": duplicadas,
            "conciliar": sum(f.accion == A.CONCILIAR for f in filas),
            "a_importar": len(filas) - duplicadas,
        }
        imp.estado = E.VISTA_PREVIA
        imp.save()
        _avisar(importacion_analizada, imp.pk)
    return imp


def clasificar(imp: Importacion, leidas: list[lectores.FilaLeida]) -> list[FilaImportacion]:
    """Cada fila: DUPLICADA (ya importada), CONCILIAR (coincide con un gasto manual o de ticket) o CREAR."""
    hs = huellas(imp.cuenta_id, leidas)
    existentes = set(Movimiento.objects.filter(cuenta_id=imp.cuenta_id, huella__in=hs).values_list("huella", flat=True))
    margen = timedelta(days=settings.IMPORTACION_DIAS_CONCILIACION)
    fechas = [f.fecha for f in leidas]
    candidatos = defaultdict(list)  # importe → movimientos de la cuenta sin huella (manuales o de tickets)
    for mov in Movimiento.objects.filter(
        cuenta_id=imp.cuenta_id, huella="", fecha__range=(min(fechas) - margen, max(fechas) + margen)
    ).only("id", "fecha", "importe"):
        candidatos[mov.importe].append(mov)

    filas = []
    for leida, huella in zip(leidas, hs, strict=True):
        fila = FilaImportacion(
            importacion=imp,
            numero=leida.numero,
            fecha=leida.fecha,
            concepto=leida.concepto,
            importe=leida.importe,
            huella=huella,
            accion=A.CREAR,
        )
        if huella in existentes:
            fila.accion = A.DUPLICADA
        elif mov := _emparejar(candidatos[leida.importe], leida.fecha, margen):
            fila.accion, fila.coincide_con = A.CONCILIAR, mov
        filas.append(fila)
    return filas


def _emparejar(movimientos: list[Movimiento], fecha, margen) -> Movimiento | None:
    """El de fecha más cercana dentro del margen; se retira para no emparejarlo con dos filas."""
    cercanos = [m for m in movimientos if abs(m.fecha - fecha) <= margen]
    if not cercanos:
        return None
    mejor = min(cercanos, key=lambda m: abs(m.fecha - fecha))
    movimientos.remove(mejor)
    return mejor


# ── 3. Confirmación e importación por lotes ──
@transaction.atomic
def confirmar(imp: Importacion, *, separar: list[int] = ()) -> Importacion:
    """`separar`: filas marcadas para conciliar que el usuario quiere importar como movimientos nuevos."""
    imp = Importacion.objects.select_for_update().get(pk=imp.pk)
    if imp.estado != E.VISTA_PREVIA:
        raise EstadoNoPermitido()
    if separar:
        imp.filas.filter(pk__in=separar, accion=A.CONCILIAR).update(accion=A.CREAR, coincide_con=None)
    ids = list(imp.filas.exclude(accion=A.DUPLICADA).values_list("pk", flat=True))
    imp.estado, imp.procesadas = E.IMPORTANDO, 0
    imp.save(update_fields=["estado", "procesadas", "actualizado"])

    from .tasks import lanzar_importacion

    transaction.on_commit(lambda: lanzar_importacion(imp.pk, ids))
    return imp


@transaction.atomic
def importar_lote(importacion_id: int, ids: list[int]) -> dict:
    # FOR KEY SHARE hasta el commit del lote: deshacer (FOR UPDATE) espera a que termine, y borra también lo que
    # este lote crea; sin él, deshacer podía acabar antes y dejar movimientos de una importación ya "deshecha". Los
    # lotes no se esperan entre sí: el UPDATE de procesadas de abajo (FOR NO KEY UPDATE) no choca con KEY SHARE
    with connection.cursor() as c:
        c.execute("SELECT 1 FROM importaciones_importacion WHERE id = %s FOR KEY SHARE", [importacion_id])
    imp = Importacion.objects.select_related("hogar").get(pk=importacion_id)  # el estado, después del bloqueo
    if imp.estado != E.IMPORTANDO:
        return {"omitido": True}
    # FOR UPDATE: una entrega duplicada del mismo lote espera aquí y después ya no encuentra filas pendientes
    filas = list(
        FilaImportacion.objects.select_for_update(of=("self",))
        .select_related("coincide_con")
        .filter(importacion_id=importacion_id, pk__in=ids, movimiento__isnull=True)
        .exclude(accion=A.DUPLICADA)
    )
    # Los gastos a conciliar, bloqueados y releídos (en orden de pk): otro extracto solapado que se importe a la vez
    # podría conciliar el mismo gasto con OTRA fila (huellas distintas: la UniqueConstraint no lo para) y ganaría la
    # última. select_related los leyó sin bloquear: su huella puede ser vieja
    a_conciliar = [f.coincide_con_id for f in filas if f.accion == A.CONCILIAR and f.coincide_con_id]
    huella_de = dict(
        Movimiento.objects.select_for_update().filter(pk__in=a_conciliar).order_by("pk").values_list("pk", "huella")
    )
    # otra importación (un extracto solapado) puede haber creado alguna desde el análisis
    ya = set(
        Movimiento.objects.filter(cuenta_id=imp.cuenta_id, huella__in=[f.huella for f in filas]).values_list(
            "huella", flat=True
        )
    )
    nuevas, conciliadas, duplicadas = [], [], 0
    for fila in filas:
        if fila.huella in ya:
            fila.accion = A.DUPLICADA
            duplicadas += 1
        elif fila.accion == A.CONCILIAR and fila.coincide_con and not huella_de.get(fila.coincide_con_id):
            fila.coincide_con.huella = huella_de[fila.coincide_con_id] = fila.huella  # el gasto manual la "absorbe"
            fila.movimiento = fila.coincide_con
            conciliadas.append(fila)
        else:
            fila.accion = A.CREAR
            nuevas.append(fila)

    clasificados: dict[str, tuple] = {}  # caché por concepto: el mismo comercio se repite mucho en un extracto

    def comercio_y_categoria(concepto):
        clave = normalizar(concepto)
        if clave not in clasificados:
            comercio = reconocer_comercio(imp.hogar, concepto)
            clasificados[clave] = (comercio, sugerir_categoria(imp.hogar, comercio))
        return clasificados[clave]

    movimientos = Movimiento.objects.bulk_create(  # en PostgreSQL devuelve los objetos con su pk
        Movimiento(
            hogar=imp.hogar,
            cuenta_id=imp.cuenta_id,
            fecha=fila.fecha,
            importe=fila.importe,
            concepto=fila.concepto,
            comercio=(cc := comercio_y_categoria(fila.concepto))[0],
            categoria=cc[1],
            origen=Movimiento.Origen.EXTRACTO,
            huella=fila.huella,
            creado_por=imp.subido_por,
        )
        for fila in nuevas
    )
    for fila, mov in zip(nuevas, movimientos, strict=True):
        fila.movimiento = mov
    Movimiento.objects.bulk_update([f.coincide_con for f in conciliadas], ["huella"])
    # y su versión (módulo 39): quien lo editaba con un If-Match de antes de conciliar recibe un 412
    Movimiento.objects.filter(pk__in=[f.coincide_con_id for f in conciliadas]).update(version=F("version") + 1)
    FilaImportacion.objects.bulk_update(filas, ["accion", "movimiento"])
    Importacion.objects.filter(pk=importacion_id).update(
        procesadas=F("procesadas") + len(filas),  # las de esta ejecución: una entrega duplicada no suma otra vez
        actualizado=timezone.now(),  # para rescatar_atascados: este lote está vivo
        creados=F("creados") + len(nuevas),
        conciliados=F("conciliados") + len(conciliadas),
        duplicados=F("duplicados") + duplicadas,
    )
    _avisar(importacion_progreso, importacion_id)
    return {"creados": len(nuevas), "conciliados": len(conciliadas), "duplicados": duplicadas}


def _meses(filas) -> set:
    return set(filas.dates("fecha", "month"))


@transaction.atomic
def finalizar(importacion_id: int) -> Importacion:
    imp = Importacion.objects.select_for_update().get(pk=importacion_id)
    if imp.estado != E.IMPORTANDO:
        return imp
    imp.estado, imp.terminado_en = E.COMPLETADA, timezone.now()
    imp.save(update_fields=["estado", "terminado_en", "actualizado"])
    # bulk_create no emite post_save: se avisa explícitamente a quien cachea o vigila presupuestos
    meses = _meses(imp.filas.exclude(movimiento=None))
    transaction.on_commit(lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=imp.hogar_id, meses=meses))
    _avisar(importacion_terminada, imp.pk)
    return imp


def fallar(importacion_id: int, mensaje: str) -> None:
    with transaction.atomic():
        actualizadas = Importacion.objects.filter(
            pk=importacion_id, estado__in=[E.PENDIENTE, E.ANALIZANDO, E.IMPORTANDO]
        ).update(estado=E.ERROR, error=mensaje[:1000], terminado_en=timezone.now())
        if actualizadas:
            _avisar(importacion_terminada, importacion_id)


# ── 4. Deshacer ──
@transaction.atomic
def deshacer(imp: Importacion) -> Importacion:
    """Borra lo creado por esta importación y devuelve los gastos conciliados a su estado anterior.

    También vale para una importación con error a medias (algunos lotes terminaron y otros no).
    """
    imp = Importacion.objects.select_for_update().get(pk=imp.pk)
    if imp.estado not in (E.COMPLETADA, E.ERROR):
        raise EstadoNoPermitido()
    creadas = imp.filas.filter(accion=A.CREAR, movimiento__isnull=False)
    meses = _meses(creadas)
    Movimiento.objects.filter(pk__in=creadas.values("movimiento")).delete()
    Movimiento.objects.filter(pk__in=imp.filas.filter(accion=A.CONCILIAR).values("movimiento")).update(huella="")
    imp.estado = E.DESHECHA
    imp.save(update_fields=["estado", "actualizado"])
    transaction.on_commit(lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=imp.hogar_id, meses=meses))
    return imp
```

### Análisis

- **Reclamar con `UPDATE` condicional** (`pendiente → analizando`), igual que los tickets: una entrega duplicada del mensaje no analiza dos veces.
- **`clasificar`** hace **dos *queries*** para todo el archivo, sea del tamaño que sea: las huellas que ya existen (`huella__in=…`) y los candidatos a conciliar (movimientos **sin huella** de esa cuenta en el rango de fechas del extracto, ±3 días). El emparejamiento se hace en memoria, agrupando por importe.
- **Conciliar**: un gasto apuntado a mano el día 2 por 45,30 € y la fila del banco del día 1 por 45,30 € son, casi seguro, el mismo. Se elige el de fecha más cercana y se retira de la lista para no emparejarlo con dos filas. El usuario puede **separar** las que no lo sean al confirmar.

Con el `CSV_BANCO_A` de los tests (§8) y un gasto manual de −45,30 € el día 2, sin importaciones anteriores, cada fila recibe esta acción:

| Fila del extracto | Acción | Por qué | Si subes el mismo extracto otra vez |
|---|---|---|---|
| 01/10 Mercadona −45,30 | `conciliar` | el gasto manual del día 2, mismo importe, a 1 día (margen de ±3) | `duplicada` |
| 02/10 Nómina +2.100,00 | `crear` | ningún gasto sin huella con ese importe a ±3 días | `duplicada` |
| 03/10 Iberdrola −61,22 | `crear` | ningún gasto sin huella con ese importe a ±3 días | `duplicada` |
| 05/10 Cafetería −1,50 | `crear` | ningún gasto sin huella con ese importe a ±3 días | `duplicada` |
| 05/10 Cafetería −1,50 | `crear` | misma base que la anterior, ocurrencia 2: otra huella | `duplicada` |

La segunda vez todas son `duplicada`: sus huellas ya están en movimientos, también la de la fila conciliada, que dejó su huella en el gasto manual.

### Importación por lotes

Los bloqueos de fila de PostgreSQL que se usan aquí, de más débil a más fuerte:

| Bloqueo | Lo toma | Compatible con | Choca con |
|---|---|---|---|
| `FOR KEY SHARE` | `importar_lote`, sobre la importación | otro `KEY SHARE` y `FOR NO KEY UPDATE` | `FOR UPDATE` |
| `FOR NO KEY UPDATE` | cualquier `UPDATE` que no cambia la clave (los contadores del final del lote) | `FOR KEY SHARE` | otro `NO KEY UPDATE` y `FOR UPDATE` |
| `FOR UPDATE` | `select_for_update()`: `confirmar`, `finalizar` y `deshacer` | nada | todos |

Varios lotes a la vez: sí. Un lote y `deshacer` a la vez: no, `deshacer` espera. Un `select_for_update()` normal en `importar_lote` serializaría los lotes del *chord*.

- **El lote retiene la importación (`FOR KEY SHARE`) hasta su *commit*.** Si `importar_lote` leyera el estado sin bloquear, con la importación ya en `error` (falló otro lote) y este todavía creando movimientos, `deshacer` podría terminar antes que él y dejar movimientos de una importación `deshecha`. `deshacer` toma `FOR UPDATE`, que choca con `KEY SHARE`: espera a que el lote acabe y borra también lo suyo. Django no tiene `FOR KEY SHARE` en el ORM, de ahí el `SELECT` con `cursor` (el id va como parámetro, nunca en el texto).
- **`select_for_update(of=("self",))`** bloquea (*row lock*) solo las filas de `FilaImportacion` del lote, no las de las tablas unidas (*joins*) con `select_related`. Si RabbitMQ entrega el mismo lote dos veces, la segunda ejecución espera al *lock* y después ya no encuentra filas pendientes (`movimiento__isnull=True`).
> 🔎 **Comprobado:** sin `of=("self",)`, `select_for_update().select_related("coincide_con")` falla en PostgreSQL con `NotSupportedError: FOR UPDATE cannot be applied to the nullable side of an outer join`: `coincide_con` es una FK que admite nulos, así que `select_related` hace un `LEFT OUTER JOIN`, y PostgreSQL no puede bloquear filas que quizá no existan.

- **Los gastos a conciliar se bloquean aparte, y se relee su huella.** Justo por eso: `of=("self",)` deja sin bloquear el gasto que trae `select_related`, y su huella puede estar vieja. Dos extractos solapados importados a la vez verían el mismo gasto libre, los dos lo conciliarían con su fila (huellas distintas: la *unique constraint* no lo para) y ganaría la última. Un `SELECT … FOR UPDATE` de esos gastos, en orden de *pk*, hace que el segundo espere y vea el gasto ya conciliado: su fila se crea como movimiento nuevo. Y conciliar sube la `version` del gasto (módulo 39): quien lo estaba editando con un `If-Match` de antes recibe un 412 en vez de pisar la huella.
- **Se vuelven a comprobar las huellas**: entre el análisis y la confirmación, otra importación solapada puede haber creado alguna. Y si dos lo hacen **exactamente** a la vez, la *unique constraint* lanza `IntegrityError`, la *transaction* del lote se deshace entera y la *task* se reintenta (siguiente apartado): en el *retry*, esas filas salen como duplicadas.
- **`procesadas` suma `len(filas)`**, las que este lote ha bloqueado y procesado, no `len(ids)`: una entrega duplicada no encuentra filas pendientes y no suma nada. Si sumara `len(ids)`, una entrega duplicada contaría dos veces: la barra no lo notaría (`min(100, …)`), pero el contador del *backoffice* quedaría inflado.
- **`bulk_create` devuelve los objetos con su `pk`** en PostgreSQL (usa `INSERT … RETURNING`), así que cada fila queda enlazada a su movimiento y deshacer es exacto. Con `ignore_conflicts=True` esto **no** ocurre: Django no puede saber qué filas se insertaron, por eso aquí se filtran los duplicados antes.
- ***Cache* por concepto**: un extracto repite mucho el mismo comercio. Reconocerlo (búsqueda por *trigrams*) y sugerir su categoría se hace una vez por concepto normalizado, no una vez por fila.

> 🔎 **Comprobado** con `CaptureQueriesContext`: analizar un CSV de 500 filas hace **8 *queries***; importar esas 500 filas en un único lote, con 40 conceptos distintos, hace **48** (sin la *cache* por concepto serían más de 500).

### Cierre y deshacer

- **`finalizar`** pasa a `completada` y emite `movimientos_cambiados` con los meses afectados (`.dates("fecha", "month")`), porque `bulk_create` no emite `post_save`.
- **`deshacer`** borra lo que creó esta importación (las filas `crear` enlazadas), quita la huella a los gastos que había conciliado (vuelven a ser "manuales") y emite el mismo *signal*. Funciona también sobre una importación con error a medias.
- **Los avisos salen con `send_robust()`, no con `send()`**, y en `on_commit`: cuando se envían, los datos ya están guardados, así que un *receiver* que falle (Redis caído) no debe convertir la respuesta en un 500 ni dejar sin avisar a los demás. `send_robust()` llama a todos y registra el error de cada uno que falla (módulo 76 lo amplía).

## 6. *Tasks*: un *chord* de lotes

```python
# importaciones/tasks.py
import logging

from celery import Task, chord, shared_task
from django.conf import settings
from django.db import IntegrityError, OperationalError

from . import services

logger = logging.getLogger(__name__)


class TareaImportacion(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        logger.warning("Importación %s fallida en %s: %r", args[0], self.name, exc)
        services.fallar(args[0], "Error inesperado al procesar el archivo.")


@shared_task(base=TareaImportacion, acks_late=True)
def analizar_importacion(importacion_id: int) -> None:
    services.analizar(importacion_id)


@shared_task(
    base=TareaImportacion,
    acks_late=True,
    # IntegrityError: un extracto solapado creó la misma huella a la vez → el reintento la verá como duplicada
    autoretry_for=(IntegrityError, OperationalError),
    retry_backoff=5,
    max_retries=3,
)
def importar_lote(importacion_id: int, ids: list[int]) -> dict:
    return services.importar_lote(importacion_id, ids)


@shared_task(acks_late=True)
def finalizar_importacion(importacion_id: int) -> None:
    services.finalizar(importacion_id)


@shared_task
def importacion_fallida(importacion_id: int) -> None:
    services.fallar(importacion_id, "No se pudieron importar todos los movimientos. Puedes deshacer y repetir.")


def lanzar_importacion(importacion_id: int, ids: list[int]) -> None:
    """Chord (módulo 26): los lotes en paralelo en todos los workers y, cuando terminan TODOS, el cierre."""
    tam = settings.IMPORTACION_TAMANO_LOTE
    lotes = [ids[i : i + tam] for i in range(0, len(ids), tam)]
    if not lotes:
        finalizar_importacion.delay(importacion_id)
        return
    cierre = finalizar_importacion.si(importacion_id).on_error(importacion_fallida.si(importacion_id))
    chord(importar_lote.si(importacion_id, lote) for lote in lotes)(cierre)
```

```
confirmar ─on_commit─▶ chord( importar_lote(1-500) ─┐
                              importar_lote(501-1000) ├─▶ finalizar_importacion ─▶ completada
                              importar_lote(1001-…)  ─┘          │ (si un lote falla definitivamente)
                                                                 └─▶ importacion_fallida ─▶ error
```

- **`chord`** = un `group` (*tasks* en paralelo, repartidas entre todos los *workers*) + un *callback* que se ejecuta cuando **todas** han terminado. Necesita un *result backend* (Redis, módulo 26) para llevar la cuenta.
- **`.si()`** (*immutable signature*): los lotes y el cierre no reciben los resultados de la *task* anterior; leen lo que necesitan de la base de datos. Los mensajes viajan pequeños.
- **`on_error` en el *callback***: si un lote falla definitivamente, el *chord* no llama a `finalizar_importacion` (se quedaría `importando` para siempre). El *errback* marca la importación como `error`; lo que sí se importó se puede deshacer.
- **`autoretry_for=(IntegrityError, OperationalError)`**: el `IntegrityError` de dos importaciones simultáneas o un *deadlock* (`OperationalError`) se resuelven con un *retry*: el lote es *idempotent*.

> 🔎 **Comprobado con un *worker* real** (Celery 5.6 con Redis como *broker*, 3 procesos, `IMPORTACION_TAMANO_LOTE=2`): el CSV de ejemplo genera 3 lotes que se ejecutan **a la vez** en los 3 procesos y, al terminar el último, `finalizar_importacion`: estado `completada`, 5 procesadas, 5 creadas. En los tests, Celery en modo *eager* ejecuta el *chord* de forma secuencial (mismo resultado, sin paralelismo).

### 6.1 Lo que se queda atascado

Tres caminos pueden dejar una importación sin salida: (1) el *broker* no responde al encolar (`subir` y `confirmar` encolan en `on_commit`, después del `COMMIT`, así que la importación ya está guardada); (2) el *worker* muere analizando, y la segunda entrega de `acks_late` encuentra `analizando` y no hace nada, porque el reclamo (`pendiente → analizando`) la toma por un duplicado; o (3) se pierde el cierre del *chord*. Un barrido cada 15 minutos, como el de los tickets (módulo 74), las vuelve a lanzar:

```python
# importaciones/services.py (extracto)
def rescatar_atascados(*, minutos: int = 60, horas_maximo: int = 6) -> int:
    """Las importaciones en pendiente, analizando o importando sin nadie que las procese.

    Tres caminos llevan ahí: el broker no responde al encolar (subir y confirmar encolan en on_commit); el worker
    muere analizando (la segunda entrega encuentra "analizando" y no hace nada: el propio reclamo anula el
    acks_late), o falla el cierre del chord. Volver a lanzar es seguro: analizar crea las filas en la misma
    transacción que cambia el estado (si se quedó en analizando, no hay filas), e importar_lote salta las filas que
    ya tienen movimiento. Pasadas `horas_maximo` desde que se subió, a error: deshacer y repetir."""
    from .tasks import analizar_importacion, lanzar_importacion

    ahora = timezone.now()
    atascadas = Importacion.objects.filter(
        estado__in=[E.PENDIENTE, E.ANALIZANDO, E.IMPORTANDO], actualizado__lt=ahora - timedelta(minutes=minutos)
    )
    rescatadas = 0
    for imp in atascadas:
        rescatadas += 1
        if imp.creado < ahora - timedelta(hours=horas_maximo):
            fallar(imp.pk, "La importación se interrumpió. Puedes deshacer y repetir.")
            continue
        Importacion.objects.filter(pk=imp.pk).update(actualizado=ahora)  # que el siguiente barrido espere su turno
        if imp.estado == E.IMPORTANDO:
            pendientes = imp.filas.filter(movimiento__isnull=True).exclude(accion=A.DUPLICADA)
            lanzar_importacion(imp.pk, list(pendientes.values_list("pk", flat=True)))
        else:
            Importacion.objects.filter(pk=imp.pk, estado=E.ANALIZANDO).update(estado=E.PENDIENTE)
            analizar_importacion.delay(imp.pk)
    return rescatadas
```

La *task* que lo llama y su entrada en el calendario de Beat, junto a la de los tickets. Empieza en el minuto 7 para que los dos barridos no coincidan:

```python
# importaciones/tasks.py
@shared_task(ignore_result=True)
def rescatar_importaciones_atascadas() -> int:
    return services.rescatar_atascados()

# config/settings/base.py
CELERY_BEAT_SCHEDULE = {
    ...
    "rescatar-importaciones-atascadas": {  # módulo 75: lo mismo con los extractos
        "task": "importaciones.tasks.rescatar_importaciones_atascadas",
        "schedule": crontab(minute="7-59/15"),
    },
}
```

Volver a lanzar es seguro por cómo están hechas las piezas: `analizar` crea las filas en la misma transacción que cambia el estado, e `importar_lote` solo toca filas sin movimiento. `analizar` e `importar_lote` actualizan `actualizado` (con `update()` hay que hacerlo a mano): un *chord* largo que avanza no parece atascado.

## 7. La API

```python
# importaciones/api/serializers.py
from django.conf import settings
from rest_framework import serializers

from core.archivos import huella_archivo
from finanzas.api.serializers import DelHogarMixin
from finanzas.models import Cuenta
from importaciones.models import FilaImportacion, Importacion


class SubirImportacionSerializer(DelHogarMixin, serializers.Serializer):
    campos_del_hogar = {"cuenta": Cuenta}
    archivo = serializers.FileField()
    cuenta = serializers.PrimaryKeyRelatedField(queryset=Cuenta.objects.none())

    def validate_archivo(self, archivo):
        if archivo.size > settings.IMPORTACION_TAMANO_MAXIMO:
            raise serializers.ValidationError("El archivo no puede superar los 5 MB.")
        cabecera = archivo.read(2048)
        archivo.seek(0)
        if cabecera.startswith(b"%PDF-"):
            self.context["formato"] = Importacion.Formato.PDF
        elif cabecera.startswith((b"\xff\xfe", b"\xfe\xff")):  # CSV en UTF-16 con BOM: lleva bytes nulos, y es texto
            self.context["formato"] = Importacion.Formato.CSV
        elif b"\x00" in cabecera:  # un CSV es texto: un byte nulo delata un binario (xlsx, imagen…)
            raise serializers.ValidationError("Sube el extracto en CSV o PDF.")
        else:
            self.context["formato"] = Importacion.Formato.CSV
        return archivo

    def validate(self, datos):
        datos["formato"] = self.context.pop("formato")
        datos["huella_archivo"] = huella_archivo(datos["archivo"])
        repetida = (
            Importacion.objects.filter(hogar=self.context["hogar"], huella_archivo=datos["huella_archivo"])
            .exclude(estado__in=[Importacion.Estado.DESHECHA, Importacion.Estado.ERROR])
            .first()
        )
        if repetida:
            raise serializers.ValidationError({"archivo": f"Este extracto ya se importó (importación {repetida.pk})."})
        return datos


class ImportacionSerializer(serializers.ModelSerializer):
    progreso = serializers.IntegerField(read_only=True)

    class Meta:
        model = Importacion
        fields = [
            "id",
            "estado",
            "cuenta",
            "nombre_original",
            "formato",
            "total_filas",
            "procesadas",
            "progreso",
            "creados",
            "conciliados",
            "duplicados",
            "resumen",
            "avisos",
            "error",
            "creado",
            "terminado_en",
        ]
        read_only_fields = fields


class FilaImportacionSerializer(serializers.ModelSerializer):
    coincide_con_concepto = serializers.CharField(
        source="coincide_con.concepto", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = FilaImportacion
        fields = [
            "id",
            "numero",
            "fecha",
            "concepto",
            "importe",
            "accion",
            "coincide_con",
            "coincide_con_concepto",
            "movimiento",
        ]
        read_only_fields = fields


class ConfirmarImportacionSerializer(serializers.Serializer):
    separar = serializers.ListField(child=serializers.IntegerField(), required=False, default=list, max_length=5000)
```

```python
# importaciones/api/views.py
from django.db import IntegrityError, transaction
from django.forms.models import model_to_dict
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.auditoria import registrar
from core.models import RegistroAuditoria
from finanzas.api.views import DelHogarViewSet
from hogares.models import Membresia
from importaciones import services
from importaciones.models import FilaImportacion, Importacion

from .serializers import (
    ConfirmarImportacionSerializer,
    FilaImportacionSerializer,
    ImportacionSerializer,
    SubirImportacionSerializer,
)


class ImportacionViewSet(DelHogarViewSet):
    """Extractos bancarios: subir (202) → vista previa → confirmar (202) → progreso → completada."""

    modelo = Importacion
    serializer_class = ImportacionSerializer
    http_method_names = ["get", "post", "head", "options"]
    filterset_fields = ["estado", "cuenta"]
    ordering = ["-creado"]
    roles_por_accion = {"deshacer": Membresia.Rol.ADMIN}

    def get_serializer_class(self):
        return {
            "create": SubirImportacionSerializer,
            "confirmar": ConfirmarImportacionSerializer,
            "filas": FilaImportacionSerializer,
        }.get(self.action, ImportacionSerializer)

    def get_throttles(self):
        self.throttle_scope = "subidas" if self.action == "create" else None
        return super().get_throttles()

    def _respuesta(self, importacion, codigo=status.HTTP_200_OK):
        return Response(ImportacionSerializer(importacion).data, status=codigo)

    @extend_schema(responses={202: ImportacionSerializer})
    def create(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                importacion = services.subir(hogar=self.hogar, usuario=request.user, **entrada.validated_data)
        except IntegrityError as error:
            # Dos subidas simultáneas del mismo archivo pasan las dos la validación: decide la constraint
            if "importacion_archivo_unico_activo" not in str(error):
                raise
            raise serializers.ValidationError({"archivo": "Este extracto ya se importó."}) from None
        return self._respuesta(importacion, status.HTTP_202_ACCEPTED)

    @extend_schema(parameters=[OpenApiParameter("accion", enum=FilaImportacion.Accion.values)])
    @action(detail=True, methods=["get"])
    def filas(self, request, *args, **kwargs):
        """La vista previa: cada fila con lo que se hará con ella (?accion=crear|duplicada|conciliar)."""
        filas = FilaImportacion.objects.filter(importacion=self.get_object()).select_related("coincide_con")
        if (accion := request.query_params.get("accion")) in FilaImportacion.Accion.values:
            filas = filas.filter(accion=accion)
        pagina = self.paginate_queryset(filas.order_by("numero"))
        return self.get_paginated_response(self.get_serializer(pagina, many=True).data)

    @extend_schema(request=ConfirmarImportacionSerializer, responses={202: ImportacionSerializer})
    @action(detail=True, methods=["post"])
    def confirmar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        importacion = services.confirmar(self.get_object(), **entrada.validated_data)
        return self._respuesta(importacion, status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses={200: ImportacionSerializer})
    @action(detail=True, methods=["post"])
    def deshacer(self, request, *args, **kwargs):
        importacion = self.get_object()
        antes = model_to_dict(importacion)
        with transaction.atomic():  # se audita igual que desde el backoffice (módulo 79)
            importacion = services.deshacer(importacion)
            registrar(importacion, RegistroAuditoria.Accion.MODIFICAR, request.user, antes=antes)
        return self._respuesta(importacion)
```

```python
# importaciones/api/urls.py
from rest_framework.routers import DefaultRouter

from .views import ImportacionViewSet

router = DefaultRouter()
router.register(r"hogares/(?P<hogar_pk>\d+)/importaciones", ImportacionViewSet, basename="importacion")

urlpatterns = router.urls
```

| *Request* | *Response* |
|---|---|
| `POST …/importaciones/` (multipart: `archivo`, `cuenta`) | `202` y el análisis en *background* |
| `GET …/importaciones/{id}/` | Estado, `resumen` (rango de fechas, totales, cuántas se crearán/conciliarán), `avisos` y `progreso` |
| `GET …/importaciones/{id}/filas/?accion=conciliar` | La vista previa, paginada |
| `POST …/importaciones/{id}/confirmar/` `{"separar": [ids]}` | `202` y el *chord* en marcha |
| `POST …/importaciones/{id}/deshacer/` (solo `admin`) | `200` |

- **CSV o PDF por contenido**: `%PDF-` al principio es un PDF; un byte nulo en los primeros 2 KB delata un binario (un `.xlsx` es un ZIP, una imagen…); lo demás se trata como texto y el lector dirá si tiene columnas reconocibles.
- **`filas` como *action* (`@action`) con *pagination* propia**: la vista previa de un extracto de un año puede tener miles de filas, así que se pagina igual que cualquier listado (módulo 37).
- **`deshacer` exige `admin`** con `roles_por_accion` (módulo 73): es destructivo. Y se audita en la misma *transaction* (`registrar`, módulo 72), igual que cuando lo hace el personal desde el *backoffice* (módulo 79): la misma operación deja el mismo rastro, la lance quien la lance.
- **Dos subidas simultáneas del mismo extracto** pasan las dos la comprobación de la huella del *serializer*. Decide la *constraint* `importacion_archivo_unico_activo`, y la *view* traduce su `IntegrityError` a un 400 en `errors.archivo` en vez de un 500. Las demás `IntegrityError` siguen su camino (`raise`).

## 8. Tests

```python
# importaciones/tests/conftest.py
from django.core.files.uploadedfile import SimpleUploadedFile
from weasyprint import HTML

# Banco "A": separador ;, Windows-1252, tres líneas antes de la cabecera, importe con signo
CSV_BANCO_A = (
    "Titular;ANA GARCÍA\n"
    "Cuenta;ES12 3456 7890 1234\n"
    "\n"
    "Fecha operación;Fecha valor;Concepto;Importe;Saldo\n"
    "01/10/2026;01/10/2026;COMPRA TARJ. MERCADONA VALENCIA;-45,30;1.954,70\n"
    "02/10/2026;02/10/2026;NÓMINA OCTUBRE ACME SL;2.100,00;4.054,70\n"
    "03/10/2026;04/10/2026;RECIBO IBERDROLA CLIENTES;-61,22;3.993,48\n"
    "05/10/2026;05/10/2026;CAFETERÍA LA PLAZA;-1,50;3.991,98\n"
    "05/10/2026;05/10/2026;CAFETERÍA LA PLAZA;-1,50;3.990,48\n"
).encode("cp1252")

# Banco "B": separador ",", UTF-8 con BOM, fechas ISO, cargo y abono en columnas separadas
CSV_BANCO_B = (
    "﻿Date,Description,Cargo,Abono\n"
    "2026-10-05,CAFETERÍA LA PLAZA,1.50,\n"
    "2026-10-07,BIZUM DE LUIS,,25.00\n"
    '2026-10-08,"AMAZON EU, SARL","1,234.56",\n'
).encode()


def pdf_extracto(filas, pie="Página 1 de 1") -> bytes:
    celdas = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in fila) + "</tr>" for fila in filas)
    html = f"""<h1>Extracto de movimientos</h1><p>Cuenta ES12 3456</p>
    <table style="width: 12cm"><tr><th>Fecha</th><th>F. valor</th><th>Concepto</th><th>Importe</th><th>Saldo</th></tr>
    {celdas}</table><p>{pie}</p>"""
    return HTML(string=html).write_pdf()


def archivo(contenido: bytes, nombre="extracto.csv"):
    return SimpleUploadedFile(nombre, contenido, content_type="text/csv")
```

```python
# importaciones/tests/test_lectores.py
from datetime import date
from decimal import Decimal

import pytest

from importaciones.deduplicacion import huellas
from importaciones.lectores import ExtractoNoValido, FilaLeida, leer, parsear_importe

from .conftest import CSV_BANCO_A, CSV_BANCO_B, pdf_extracto


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("-1.234,56", "-1234.56"),
        ("1,234.56", "1234.56"),
        ("45,3 €", "45.3"),
        ("45.30", "45.30"),
        ("1.234", "1234"),
        ("(12,00)", "-12.00"),
        ("12,00-", "-12.00"),
        ("−3,10", "-3.10"),
        ("2.100,00", "2100.00"),
        ("1 234,56 EUR", "1234.56"),
    ],
)
def test_parsear_importe(texto, esperado):
    assert parsear_importe(texto) == Decimal(esperado)


def test_csv_con_cabecera_desplazada_y_windows_1252():
    lectura = leer(CSV_BANCO_A, "csv")
    assert len(lectura.filas) == 5 and lectura.avisos == []
    primera = lectura.filas[0]
    assert (primera.numero, primera.fecha, primera.importe) == (5, date(2026, 10, 1), Decimal("-45.30"))
    assert lectura.filas[1].concepto == "NÓMINA OCTUBRE ACME SL"


def test_csv_en_utf16_con_bom():
    """Excel ("Texto Unicode") y algún banco exportan UTF-16 con BOM: bytes nulos, pero texto."""
    lectura = leer(CSV_BANCO_A.decode("cp1252").encode("utf-16"), "csv")
    assert len(lectura.filas) == 5 and lectura.filas[1].concepto == "NÓMINA OCTUBRE ACME SL"


def test_csv_con_cargo_y_abono_en_columnas_separadas():
    lectura = leer(CSV_BANCO_B, "csv")
    assert [f.importe for f in lectura.filas] == [Decimal("-1.50"), Decimal("25.00"), Decimal("-1234.56")]
    assert lectura.filas[2].concepto == "AMAZON EU, SARL"


def test_los_ceros_de_relleno_en_cargo_o_abono_no_cambian_el_importe():
    # Muchos bancos escriben "0,00" en la columna que no toca: el ingreso no puede leerse como 0
    contenido = b"Fecha;Concepto;Cargo;Abono\n01/10/2026;NOMINA;0,00;2.100,00\n02/10/2026;LUZ;45,30;0,00\n"
    lectura = leer(contenido, "csv")
    assert [f.importe for f in lectura.filas] == [Decimal("2100.00"), Decimal("-45.30")]


def test_una_fila_de_importe_cero_se_ignora_con_aviso():
    # Si llegara a la importación, la constraint movimiento_importe_no_cero haría fallar el lote entero
    contenido = b"Fecha;Concepto;Importe\n01/10/2026;COMISION MANTENIMIENTO;0,00\n02/10/2026;LUZ;-45,30\n"
    lectura = leer(contenido, "csv")
    assert [f.concepto for f in lectura.filas] == ["LUZ"]
    assert lectura.avisos == [{"linea": 2, "mensaje": "Fila sin importe: se ignora."}]


def test_filas_ilegibles_se_avisan_sin_parar_la_importacion():
    contenido = b"Fecha;Concepto;Importe\n01/10/2026;OK;-1,00\n31/02/2026;FECHA IMPOSIBLE;-2,00\n"
    lectura = leer(contenido, "csv")
    assert len(lectura.filas) == 1
    assert lectura.avisos == [{"linea": 3, "mensaje": "Fila ignorada: Fecha no reconocida: '31/02/2026'"}]


def test_csv_sin_columnas_reconocibles():
    with pytest.raises(ExtractoNoValido, match="columnas"):
        leer(b"nombre;edad\nana;30\n", "csv")


def test_pdf_con_conceptos_en_varias_lineas_y_pie_de_pagina():
    contenido = pdf_extracto(
        [
            ("01/10/2026", "01/10/2026", "COMPRA TARJ. MERCADONA VALENCIA CENTRO COMERCIAL", "-45,30", "1.954,70"),
            ("02/10/2026", "02/10/2026", "NOMINA OCTUBRE ACME SL", "2.100,00", "4.054,70"),
        ]
    )
    lectura = leer(contenido, "pdf")
    assert [(f.fecha.day, f.importe, f.saldo) for f in lectura.filas] == [
        (1, Decimal("-45.30"), Decimal("1954.70")),
        (2, Decimal("2100.00"), Decimal("4054.70")),
    ]
    assert lectura.filas[0].concepto == "COMPRA TARJ. MERCADONA VALENCIA CENTRO COMERCIAL"
    assert lectura.avisos == []


def test_el_saldo_delata_una_fila_que_falta():
    contenido = pdf_extracto(
        [
            ("01/10/2026", "01/10/2026", "UNO", "-10,00", "990,00"),
            ("03/10/2026", "03/10/2026", "TRES", "-10,00", "970,00"),  # falta la del día 2
        ]
    )
    assert leer(contenido, "pdf").avisos[0]["linea"] == 2


def test_huellas_estables_y_distintas_para_movimientos_repetidos():
    cafe = FilaLeida(numero=1, fecha=date(2026, 10, 5), concepto="CAFETERÍA LA PLAZA", importe=Decimal("-1.50"))
    otro_cafe = FilaLeida(numero=2, fecha=date(2026, 10, 5), concepto="Cafeteria la Plaza", importe=Decimal("-1.5"))
    primera, segunda = huellas(1, [cafe, otro_cafe])
    assert primera != segunda  # el mismo café dos veces el mismo día: ocurrencias 1 y 2
    assert huellas(1, [cafe]) == [primera]  # otro extracto que solo trae el primero → misma huella
    assert huellas(2, [cafe]) != [primera]  # otra cuenta, otro movimiento
```

```python
# importaciones/tests/test_api.py
import threading
import time
from datetime import date
from decimal import Decimal

import pytest
from django.db import connection

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
from core.models import RegistroAuditoria
from finanzas.models import Comercio, Movimiento
from finanzas.signals import movimientos_cambiados
from importaciones import services
from importaciones.models import FilaImportacion, Importacion

from .conftest import CSV_BANCO_A, archivo

pytestmark = pytest.mark.django_db
E, A = Importacion.Estado, FilaImportacion.Accion


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    return hogar, roles, CuentaFactory(hogar=hogar, nombre="Nómina")


def url(hogar, sufijo=""):
    return f"/api/v1/hogares/{hogar.pk}/importaciones/{sufijo}"


@pytest.fixture
def en_commit(django_capture_on_commit_callbacks):
    """Ejecuta lo que se encola en on_commit (Celery eager): análisis, chord de lotes y cierre."""

    def _ejecutar(funcion, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return funcion(*args, **kwargs)

    return _ejecutar


@pytest.fixture
def subir(cliente, en_commit):
    def _subir(hogar, usuario, cuenta, contenido=CSV_BANCO_A, nombre="extracto.csv"):
        datos = {"archivo": archivo(contenido, nombre), "cuenta": cuenta.pk}
        return en_commit(cliente(usuario).post, url(hogar), datos, format="multipart")

    return _subir


def test_flujo_completo_vista_previa_conciliacion_e_importacion(escenario, subir, cliente, en_commit, settings):
    hogar, roles, cuenta = escenario
    settings.IMPORTACION_TAMANO_LOTE = 2  # 5 filas → 3 lotes en el chord
    luz = CategoriaFactory(hogar=hogar, nombre="Luz")
    iberdrola = Comercio.objects.create(hogar=hogar, nombre="Iberdrola")
    MovimientoFactory(cuenta=cuenta, comercio=iberdrola, categoria=luz, fecha=date(2026, 9, 3))  # historial
    # el usuario ya apuntó a mano el gasto del súper (el día 2; el banco lo carga el día 1)
    a_mano = MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 2), importe=Decimal("-45.30"), concepto="Súper")

    r = subir(hogar, roles["miembro"], cuenta)

    assert r.status_code == 202 and r.data["estado"] == E.PENDIENTE
    imp = Importacion.objects.get(pk=r.data["id"])
    assert imp.estado == E.VISTA_PREVIA and imp.formato == "csv"
    assert imp.resumen | {"gastos": "-109.52", "ingresos": "2100.00", "conciliar": 1, "a_importar": 5} == imp.resumen
    assert Movimiento.objects.filter(origen="extracto").count() == 0  # la vista previa no crea nada

    filas = cliente(roles["lector"]).get(url(hogar, f"{imp.pk}/filas/"), {"accion": "conciliar"}).data["results"]
    assert len(filas) == 1 and filas[0]["coincide_con"] == a_mano.pk

    cambios = []
    movimientos_cambiados.connect(lambda **kw: cambios.append(kw), weak=False, dispatch_uid="test")
    try:
        r = en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp.pk}/confirmar/"), {})
    finally:
        movimientos_cambiados.disconnect(dispatch_uid="test")

    assert r.status_code == 202
    imp.refresh_from_db()
    assert (imp.estado, imp.procesadas, imp.creados, imp.conciliados) == (E.COMPLETADA, 5, 4, 1)
    a_mano.refresh_from_db()
    assert a_mano.huella  # el gasto manual queda vinculado a la fila del banco: no se duplica
    recibo = Movimiento.objects.get(concepto="RECIBO IBERDROLA CLIENTES")
    assert recibo.comercio == iberdrola and recibo.categoria == luz  # categoría aprendida del hogar
    assert Movimiento.objects.filter(concepto="CAFETERÍA LA PLAZA").count() == 2  # dos cafés legítimos
    assert cambios[0]["hogar_id"] == hogar.pk and cambios[0]["meses"] == {date(2026, 10, 1)}


def test_reimportar_un_extracto_solapado_solo_crea_lo_nuevo(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    primero = subir(hogar, roles["miembro"], cuenta).data["id"]
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{primero}/confirmar/"), {})
    # el extracto del mes siguiente repite los dos últimos días y trae uno nuevo
    solapado = (
        "Fecha;Concepto;Importe\n"
        "05/10/2026;CAFETERIA LA PLAZA;-1,50\n05/10/2026;Cafetería la Plaza;-1,50\n06/10/2026;FARMACIA;-8,95\n"
    ).encode()

    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta, solapado).data["id"])

    assert imp.duplicados == 2 and imp.resumen["a_importar"] == 1
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp.pk}/confirmar/"), {})
    assert Movimiento.objects.filter(concepto__icontains="cafeter").count() == 2
    assert Movimiento.objects.filter(concepto="FARMACIA").exists()


def test_separar_una_fila_que_no_era_el_mismo_gasto(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 1), importe=Decimal("-45.30"))
    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    fila = imp.filas.get(accion=A.CONCILIAR)

    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp.pk}/confirmar/"), {"separar": [fila.pk]})

    imp.refresh_from_db()
    assert (imp.creados, imp.conciliados) == (5, 0)
    assert Movimiento.objects.filter(importe=Decimal("-45.30")).count() == 2


def test_deshacer_solo_admin_y_deja_todo_como_estaba(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    a_mano = MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 1), importe=Decimal("-45.30"))
    imp_id = subir(hogar, roles["miembro"], cuenta).data["id"]
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp_id}/confirmar/"), {})

    assert cliente(roles["miembro"]).post(url(hogar, f"{imp_id}/deshacer/")).status_code == 403
    r = en_commit(cliente(roles["admin"]).post, url(hogar, f"{imp_id}/deshacer/"))

    assert r.status_code == 200 and r.data["estado"] == E.DESHECHA
    assert list(Movimiento.objects.all()) == [a_mano]
    assert RegistroAuditoria.objects.filter(accion="modificar", object_id=str(imp_id), usuario=roles["admin"]).exists()
    a_mano.refresh_from_db()
    assert a_mano.huella == ""
    # deshecha: el mismo archivo se puede volver a subir
    assert subir(hogar, roles["miembro"], cuenta).status_code == 202


def test_el_mismo_extracto_no_se_sube_dos_veces(escenario, subir):
    hogar, roles, cuenta = escenario
    subir(hogar, roles["miembro"], cuenta)
    r = subir(hogar, roles["miembro"], cuenta, nombre="copia.csv")
    assert r.status_code == 400 and "ya se importó" in r.data["errors"]["archivo"][0]


def test_dos_subidas_simultaneas_del_mismo_extracto(escenario, subir, monkeypatch):
    hogar, roles, cuenta = escenario
    original = services.subir

    def otra_subida_a_la_vez(**datos):
        Importacion.objects.create(
            hogar=datos["hogar"],
            cuenta=datos["cuenta"],
            archivo="importaciones/otro.csv",
            nombre_original="otro.csv",
            formato=datos["formato"],
            huella_archivo=datos["huella_archivo"],
        )
        return original(**datos)

    monkeypatch.setattr(services, "subir", otra_subida_a_la_vez)
    r = subir(hogar, roles["miembro"], cuenta)
    assert r.status_code == 400 and r.json()["errors"]["archivo"] == ["Este extracto ya se importó."]


def test_borrar_un_hogar_con_importaciones_y_tickets(escenario, subir, cliente):
    from tickets.models import Ticket

    hogar, roles, cuenta = escenario
    subir(hogar, roles["miembro"], cuenta)
    Ticket.objects.create(
        hogar=hogar, cuenta=cuenta, archivo="tickets/x.jpg", nombre_original="x.jpg", tipo="image/jpeg"
    )
    # Importacion.cuenta y Ticket.cuenta son RESTRICT: borrar el hogar entero sí puede (y no da un 500)
    assert cliente(roles["admin"]).delete(f"/api/v1/hogares/{hogar.pk}/").status_code == 204
    assert not Importacion.objects.filter(hogar=hogar).exists() and not Ticket.objects.filter(hogar=hogar).exists()


def test_archivo_binario_se_rechaza_y_csv_ilegible_acaba_en_error(escenario, subir):
    hogar, roles, cuenta = escenario
    assert subir(hogar, roles["miembro"], cuenta, b"PK\x03\x04\x00\x00", "extracto.xlsx").status_code == 400

    # Un CSV en UTF-16 lleva bytes nulos, pero con su BOM es texto: se acepta
    assert subir(hogar, roles["miembro"], cuenta, "Fecha;Concepto;Importe\n".encode("utf-16")).status_code == 202
    r = subir(hogar, roles["miembro"], cuenta, b"nombre;edad\nana;30\n")

    imp = Importacion.objects.get(pk=r.data["id"])
    assert imp.estado == E.ERROR and "columnas" in imp.error


def test_una_entrega_duplicada_de_un_lote_no_crea_nada(escenario, subir, cliente):
    hogar, roles, cuenta = escenario
    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    ids = list(imp.filas.values_list("pk", flat=True))
    Importacion.objects.filter(pk=imp.pk).update(estado=E.IMPORTANDO)

    assert services.importar_lote(imp.pk, ids)["creados"] == 5
    assert services.importar_lote(imp.pk, ids)["creados"] == 0
    assert Movimiento.objects.count() == 5
    assert Importacion.objects.get(pk=imp.pk).procesadas == 5  # la segunda entrega no las vuelve a contar


def test_confirmar_dos_veces_es_409(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    imp_id = subir(hogar, roles["miembro"], cuenta).data["id"]
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp_id}/confirmar/"), {})
    r = cliente(roles["miembro"]).post(url(hogar, f"{imp_id}/confirmar/"), {})
    assert r.status_code == 409


@pytest.mark.django_db(transaction=True)
def test_deshacer_espera_al_lote_que_esta_creando_movimientos(escenario, subir, mocker):
    """Otro lote ha fallado (la importación está en error) mientras este sigue creando: deshacer tiene que esperar a
    que termine y borrar también lo suyo. Sin el bloqueo del lote, deshacer acababa antes y sus 5 movimientos se
    quedaban, de una importación ya deshecha."""
    hogar, roles, cuenta = escenario
    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    ids = list(imp.filas.values_list("pk", flat=True))
    Importacion.objects.filter(pk=imp.pk).update(estado=E.IMPORTANDO)
    dentro = threading.Event()
    reconocer = services.reconocer_comercio

    def reconocer_despacio(hogar, concepto):
        if not dentro.is_set():
            dentro.set()
            time.sleep(0.5)  # el lote, a mitad: ha leído el estado y aún no ha hecho commit
        return reconocer(hogar, concepto)

    mocker.patch.object(services, "reconocer_comercio", reconocer_despacio)

    def lote():
        try:
            services.importar_lote(imp.pk, ids)
        finally:
            connection.close()

    def deshacer():
        try:
            Importacion.objects.filter(pk=imp.pk).update(estado=E.ERROR)  # otro lote falló entretanto
            services.deshacer(Importacion.objects.get(pk=imp.pk))
        finally:
            connection.close()

    a = threading.Thread(target=lote)
    a.start()
    assert dentro.wait(5)
    b = threading.Thread(target=deshacer)
    b.start()
    a.join(10)
    b.join(10)

    assert Importacion.objects.get(pk=imp.pk).estado == E.DESHECHA
    assert not Movimiento.objects.filter(cuenta=cuenta).exists()


@pytest.mark.parametrize("rol, esperado", [("lector", 403), ("ajeno", 404)])
def test_permisos_de_subida(escenario, cliente, rol, esperado):
    hogar, roles, cuenta = escenario
    r = cliente(roles[rol]).post(url(hogar), {"archivo": archivo(CSV_BANCO_A), "cuenta": cuenta.pk}, format="multipart")
    assert r.status_code == esperado
```

```bash
uv run pytest importaciones -q
uv run pytest -q
# todos en verde, 0 failed (el repositorio es el estado final del proyecto: no tiene sentido una cifra de esta fase)
```

El test de `deshacer` frente a un lote en vuelo es de los pocos que necesitan `transaction=True` y dos hilos: con la *transaction* de cada test, los dos hilos no verían los datos del otro, y lo que se prueba es justo cómo se esperan dos conexiones en PostgreSQL. Cada hilo cierra su conexión al terminar (si no, el *teardown* no puede borrar la base de datos). **Rómpelo:** quita el `SELECT … FOR KEY SHARE` de `importar_lote` y el test falla: `deshacer` termina primero y los cinco movimientos se quedan.

`settings.IMPORTACION_TAMANO_LOTE = 2` en el primer test fuerza un *chord* de tres lotes con solo cinco filas: así se prueba el reparto sin fabricar archivos enormes.

## 9. Pruébalo a mano

Necesitas un *worker* escuchando la cola `default`, donde van las *tasks* de importaciones (los tickets van a `ocr`). En otra terminal, desde `backend/`:

```bash
uv run celery -A config worker -l info -Q default,ocr
```

Sin él, la importación se queda en `pendiente` y las siguientes llamadas no cambian nada.

```bash
curl -s -X POST localhost:8000/api/v1/hogares/1/importaciones/ -H "Authorization: Bearer $TOKEN" \
  -F archivo=@extracto.csv -F cuenta=1 | jq '{id, estado}'
# {"id": 1, "estado": "pendiente"}

curl -s localhost:8000/api/v1/hogares/1/importaciones/1/ -H "Authorization: Bearer $TOKEN" | jq '{estado, resumen, avisos}'
curl -s "localhost:8000/api/v1/hogares/1/importaciones/1/filas/?accion=conciliar" -H "Authorization: Bearer $TOKEN" | jq .results
curl -s -X POST localhost:8000/api/v1/hogares/1/importaciones/1/confirmar/ -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"separar": []}' | jq .estado
```

---

## ✅ Resultado de la fase

Cualquier extracto CSV (y los PDF con el formato de líneas habitual) se importa con vista previa, sin duplicados aunque se repita o se solape, conciliando lo que ya se había apuntado, en lotes paralelos con progreso y con posibilidad de deshacer. El *signal* `movimientos_cambiados` deja preparado el terreno para el *dashboard* y las alertas.

## 🏋️ Ejercicio

1. **Perfiles de banco**: añade un *model* `PerfilBanco` (nombre, separador, columnas, formato de fecha) que el usuario pueda elegir cuando la detección automática falle, y úsalo en `leer_csv`.
2. **Excel**: acepta `.xlsx` leyendo la primera hoja con `openpyxl` y reutilizando `_columnas` sobre sus filas.
3. **Vista previa editable**: permite cambiar la categoría de una fila antes de confirmar (`PATCH …/filas/{id}/`) y que `importar_lote` la respete.
4. **Caducidad**: una *periodic task* (Celery Beat, módulo 26; la entrada va en `CELERY_BEAT_SCHEDULE`, junto a la del §6.1) que borre las importaciones que llevan más de 7 días en `vista_previa`, con su archivo.

<details>
<summary>Solución</summary>

Los cuatro ejercicios tocan `importaciones`: *models*, lector, *services* y API. Al final, una *migration* (`makemigrations importaciones`) con el *model* nuevo, dos campos y `formato` ampliado a 4 caracteres para `"xlsx"`.

**1. Perfiles de banco.** El perfil es del hogar, y el lector no debe depender de Django: recibe una *dataclass* con lo que necesita.

```python
# importaciones/models.py
class PerfilBanco(ModeloConFechas):
    """Cómo leer el CSV/Excel de un banco cuando la detección automática no lo consigue."""

    class Separador(models.TextChoices):
        PUNTO_Y_COMA = ";", _("Punto y coma (;)")
        COMA = ",", _("Coma (,)")
        TABULADOR = "\t", _("Tabulador")
        BARRA = "|", _("Barra (|)")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="perfiles_banco")
    nombre = models.CharField(_("nombre"), max_length=80)
    separador = models.CharField(max_length=1, choices=Separador, default=Separador.PUNTO_Y_COMA)
    filas_a_saltar = models.PositiveSmallIntegerField(default=1, help_text=_("Líneas antes del primer movimiento"))
    columnas = models.JSONField(help_text=_('Posición (desde 0) de cada campo: {"fecha": 0, "concepto": 2, …}'))
    formato_fecha = models.CharField(max_length=20, default="%d/%m/%Y")

    class Meta:
        verbose_name = _("perfil de banco")
        verbose_name_plural = _("perfiles de banco")
        ordering = ["nombre"]
        constraints = [models.UniqueConstraint(fields=["hogar", "nombre"], name="perfil_banco_unico")]

    def __str__(self):
        return self.nombre

    def como_lector(self):
        from .lectores import Perfil

        return Perfil(self.separador, self.columnas, self.formato_fecha, self.filas_a_saltar)

# y en Importacion:
    perfil = models.ForeignKey(PerfilBanco, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
```

```python
# importaciones/lectores.py
@dataclass
class Perfil:
    """Lo que el lector necesita de un `PerfilBanco` (este módulo no depende de Django)."""

    separador: str
    columnas: dict[str, int]  # {"fecha": 0, "concepto": 2, "importe": 3}: posiciones desde 0
    formato_fecha: str
    filas_a_saltar: int = 1  # líneas antes del primer movimiento, cabecera incluida

    def fecha(self, texto: str) -> date:
        try:
            return datetime.strptime(texto.strip(), self.formato_fecha).date()
        except ValueError:
            return parsear_fecha(texto)  # las celdas de fecha de un Excel llegan ya como dd/mm/aaaa
```

El bucle de `leer_csv` se convierte en `_leer_tabla`, que recibe las filas ya separadas en celdas. Así lo comparten el CSV detectado, el CSV con perfil y el Excel. La localización de la cabecera también se separa del CSV (`_buscar_cabecera`) para reutilizarla:

```python
def _buscar_cabecera(filas: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    for i, fila in enumerate(filas[:25]):  # la cabecera puede no estar en la primera línea
        if columnas := _columnas(fila):
            return i, columnas
    return None


NO_ENCONTRADA = (
    "No se encuentran las columnas de fecha, concepto e importe. Crea un perfil de banco y elígelo al subir."
)


def _localizar_cabecera(texto: str) -> tuple[list[list[str]], int, dict[str, int]]:
    """Prueba cada separador: el bueno es el que permite encontrar la cabecera.

    `csv.Sniffer` no sirve aquí: se confunde con las líneas de antes de la tabla (titular, IBAN…),
    que tienen otro número de columnas.
    """
    for separador in (";", ",", "\t", "|"):
        filas = list(csv.reader(io.StringIO(texto), delimiter=separador))
        if encontrada := _buscar_cabecera(filas):
            return filas, *encontrada
    raise ExtractoNoValido(NO_ENCONTRADA)


def _leer_tabla(filas: list[list[str]], inicio: int, columnas: dict[str, int], fecha=parsear_fecha) -> Lectura:
    """Las filas de datos (desde `inicio`, 0-based) ya separadas en celdas: igual para CSV, Excel o perfil."""
    lectura = Lectura()
    for numero, fila in enumerate(filas[inicio:], start=inicio + 1):
        if not any(c.strip() for c in fila):
            continue
        try:
            if "importe" in columnas:
                importe = parsear_importe(fila[columnas["importe"]])
            else:  # dos columnas: cargo (positivo, es un gasto) y abono
                cargo, abono = fila[columnas["cargo"]].strip(), fila[columnas["abono"]].strip()
                # Por el valor, no por el texto: muchos bancos rellenan con "0,00" la columna que no toca
                importe = (parsear_importe(abono) if abono else 0) - abs(parsear_importe(cargo) if cargo else 0)
            if importe == 0:  # una comisión de 0,00: no es un movimiento (y la constraint lo rechazaría)
                lectura.aviso(numero, "Fila sin importe: se ignora.")
                continue
            saldo = (
                parsear_importe(fila[columnas["saldo"]]) if "saldo" in columnas and fila[columnas["saldo"]] else None
            )
            lectura.filas.append(
                FilaLeida(
                    numero=numero,
                    fecha=fecha(fila[columnas["fecha"]]),
                    concepto=_limpiar_concepto(fila[columnas["concepto"]]),
                    importe=importe,
                    saldo=saldo,
                )
            )
        except (ValueError, IndexError) as e:
            lectura.aviso(numero, f"Fila ignorada: {e}")
    return lectura


def leer_csv(contenido: bytes, perfil: Perfil | None = None) -> Lectura:
    texto = _decodificar(contenido)
    if perfil:  # el usuario ya ha dicho cómo es su banco: nada de adivinar
        filas = list(csv.reader(io.StringIO(texto), delimiter=perfil.separador))
        return _leer_tabla(filas, perfil.filas_a_saltar, perfil.columnas, perfil.fecha)
    filas, i, columnas = _localizar_cabecera(texto)
    return _leer_tabla(filas, i + 1, columnas)


# ── Excel ──
def _texto(valor) -> str:
    """Celda de openpyxl → el mismo texto que tendría en un CSV."""
    if valor is None:
        return ""
    if isinstance(valor, datetime | date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, float):  # 45.3 → "45.30": con 2 decimales, parsear_importe no lo confunde con miles
        return f"{Decimal(repr(valor)).quantize(Decimal('0.01'))}"
    return str(valor)


# arriba del módulo: import zipfile · from itertools import islice
# un .xlsx es un ZIP de XML: se mira lo que ocupa descomprimido ANTES de abrirlo
MAX_DESCOMPRIMIDO = 50 * 1024 * 1024  # 50 MB de XML: un extracto de años cabe de sobra
MAX_FILAS, MAX_COLUMNAS = 20_000, 30


def _comprobar_zip(contenido: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            descomprimido = sum(i.file_size for i in z.infolist())  # lo que dice la cabecera de cada entrada
    except zipfile.BadZipFile as e:
        raise ExtractoNoValido("No se puede abrir el Excel. Guárdalo como .xlsx o expórtalo en CSV.") from e
    if descomprimido > MAX_DESCOMPRIMIDO:
        raise ExtractoNoValido("El Excel es demasiado grande. Expórtalo en CSV o por periodos más cortos.")


def leer_xlsx(contenido: bytes, perfil: Perfil | None = None) -> Lectura:
    _comprobar_zip(contenido)
    try:
        # read_only: no carga el libro entero en memoria; data_only: el valor calculado, no la fórmula
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # zip dañado, no es un xlsx, xls antiguo…  # noqa: BLE001
        raise ExtractoNoValido("No se puede abrir el Excel. Guárdalo como .xlsx o expórtalo en CSV.") from e
    try:
        hoja = libro.worksheets[0].iter_rows(max_col=MAX_COLUMNAS, values_only=True)
        filas = [[_texto(c) for c in fila] for fila in islice(hoja, MAX_FILAS + 1)]  # una de más: así se sabe si sobran
    finally:
        libro.close()
    if len(filas) > MAX_FILAS:
        raise ExtractoNoValido(f"El Excel tiene más de {MAX_FILAS} filas. Divídelo por periodos.")
    if perfil:
        return _leer_tabla(filas, perfil.filas_a_saltar, perfil.columnas, perfil.fecha)
    if not (encontrada := _buscar_cabecera(filas)):
        raise ExtractoNoValido(NO_ENCONTRADA)
    i, columnas = encontrada
    return _leer_tabla(filas, i + 1, columnas)
```

```python
def leer(contenido: bytes, formato: str, perfil: Perfil | None = None) -> Lectura:
    if formato == "pdf":
        lectura = leer_pdf(contenido)
    elif formato == "xlsx":
        lectura = leer_xlsx(contenido, perfil)
    else:
        lectura = leer_csv(contenido, perfil)
    comprobar_saldos(lectura)
    return lectura
```

El JSON de `columnas` es entrada del usuario: hay que validarlo a fondo, o el error aparecería en el *worker* como un `KeyError`:

```python
# importaciones/api/serializers.py
class PerfilBancoSerializer(serializers.ModelSerializer):
    class Meta:
        model = PerfilBanco
        fields = ["id", "nombre", "separador", "filas_a_saltar", "columnas", "formato_fecha"]

    def validate_columnas(self, columnas):
        if not isinstance(columnas, dict) or not columnas:
            raise serializers.ValidationError('Un objeto como {"fecha": 0, "concepto": 2, "importe": 3}.')
        if desconocidas := set(columnas) - CAMPOS_PERFIL:
            raise serializers.ValidationError(f"Campos desconocidos: {', '.join(sorted(desconocidas))}.")
        if any(type(v) is not int or not 0 <= v < 100 for v in columnas.values()):  # bool es int: type() lo excluye
            raise serializers.ValidationError("Cada posición es un número entero desde 0.")
        if not {"fecha", "concepto"} <= columnas.keys():
            raise serializers.ValidationError("Faltan las columnas de fecha y concepto.")
        if "importe" not in columnas and not {"cargo", "abono"} <= columnas.keys():
            raise serializers.ValidationError("Indica la columna de importe, o las de cargo y abono.")
        if len(set(columnas.values())) != len(columnas):
            raise serializers.ValidationError("Dos campos no pueden estar en la misma columna.")
        return columnas

    def validate_formato_fecha(self, formato):
        # Ida y vuelta con una fecha que lo distingue todo (día 31 > 12): "%d" sin "%m" o "%m/%d" no pasan
        if "%Y" not in formato and "%y" not in formato:
            raise serializers.ValidationError("Falta el año (%Y o %y).")
        prueba = date(2026, 1, 31)
        try:
            ok = datetime.strptime(prueba.strftime(formato), formato).date() == prueba
        except (ValueError, re.error):  # "%d/%d/%Y": directiva repetida
            ok = False
        if not ok:
            raise serializers.ValidationError("Formato no válido. Ejemplos: %d/%m/%Y, %Y-%m-%d, %d.%m.%y")
        return formato
```

En `SubirImportacionSerializer`, el perfil es opcional y del hogar (`campos_del_hogar = {"cuenta": Cuenta, "perfil": PerfilBanco}`). `services.subir` lo guarda y `analizar` lo pasa al lector: `lectores.leer(f.read(), imp.formato, imp.perfil.como_lector() if imp.perfil else None)`. El CRUD es un `DelHogarViewSet` más en `hogares/{h}/perfiles-banco/`.

El flujo para el usuario: sube el CSV, la detección falla y la importación acaba en `error` con el mensaje "Crea un perfil de banco y elígelo al subir". Crea el perfil y **vuelve a subir el mismo archivo**, cosa que la *constraint* `importacion_archivo_unico_activo` permite porque la anterior está en `error`.

**2. Excel.** Un `.xlsx` es un ZIP: la subida lo reconoce por `PK\x03\x04` en vez de rechazarlo por binario, y si no es un Excel de verdad, el análisis termina en `error`. Lo delicado son las celdas, que no son texto: `_texto` las convierte al texto que tendrían en un CSV. Las fechas pasan a `dd/mm/aaaa` y los `float` a dos decimales. Sin eso, `45.3` llegaría como `"45.3"` y `1954.7` como `"1954.7"`, que se leen bien, pero un `12.345` (un importe en otra moneda, o el resultado de una fórmula) se tomaría por "doce mil". El test lo comprueba con los saldos: si un importe se leyera mal, `comprobar_saldos` dejaría un aviso.

> ⚠️ Un `.xlsx` lo sube cualquiera, y es un ZIP de XML. Dos defensas:
> - **XML**: `openpyxl` no se protege solo de *XML entities* ni del "billion laughs", pero si `defusedxml` está instalado lo usa sin tocar nada. Por eso es una dependencia más (`uv add defusedxml`), y un test comprueba `openpyxl.DEFUSEDXML is True`: si alguien la quita, falla.
> - **ZIP**: los 5 MB de la subida no bastan, porque un ZIP comprime mucho (50 MB de ceros caben en unos KB). `_comprobar_zip` suma el tamaño descomprimido que declara cada entrada antes de abrir el libro, y la lectura se corta en `MAX_FILAS` filas y `MAX_COLUMNAS` columnas con `islice` y `max_col`.
>
> Los tests están en `importaciones/tests/test_xlsx_limites.py`: una "bomba ZIP" de menos de 1 MB se rechaza, y con `MAX_FILAS` bajado por `monkeypatch` también un Excel con filas de más.

**3. Vista previa editable.** La fila gana un campo y `importar_lote` le da prioridad:

```python
# FilaImportacion
    # elegida por el usuario en la vista previa; vacía = la que se sugiera al importar
    categoria = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

# services.importar_lote: .select_related("coincide_con", "categoria") y al crear cada movimiento
            categoria=fila.categoria or cc[1],  # lo que eligió el usuario en la vista previa manda
```

```python
# services.py
@transaction.atomic
def cambiar_categoria(fila: FilaImportacion, categoria) -> FilaImportacion:
    imp = Importacion.objects.select_for_update().get(pk=fila.importacion_id)  # serializa con confirmar()
    if imp.estado != E.VISTA_PREVIA:
        raise EstadoNoPermitido()  # ya se está importando: cambiarla ahora no tendría efecto
    fila.categoria = categoria
    fila.save(update_fields=["categoria"])
    return fila
```

La API es un *viewset* propio en `importaciones/{i}/filas/{id}/` que **solo** admite `PATCH`. Añadir `"patch"` a `ImportacionViewSet` habría abierto también el `PATCH` de la importación entera:

```python
class FilaImportacionViewSet(HogarDesdeUrlMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """PATCH /importaciones/{i}/filas/{id}/: elegir la categoría de una fila antes de confirmar."""

    serializer_class = FilaImportacionSerializer
    permission_classes = [IsAuthenticated, RolEnHogar]  # PATCH → miembro
    http_method_names = ["patch", "options"]

    def get_queryset(self):
        if self.es_esquema():
            return FilaImportacion.objects.none()
        return FilaImportacion.objects.filter(
            importacion__hogar=self.hogar, importacion_id=self.kwargs["importacion_pk"]
        ).exclude(accion=FilaImportacion.Accion.DUPLICADA)  # una duplicada no se importa: no hay nada que elegir

    @extend_schema(request=CambiarFilaSerializer, responses={200: FilaImportacionSerializer})
    def partial_update(self, request, *args, **kwargs):
        fila = self.get_object()
        entrada = CambiarFilaSerializer(data=request.data, context={"hogar": self.hogar})
        entrada.is_valid(raise_exception=True)
        fila = services.cambiar_categoria(fila, entrada.validated_data["categoria"])
        return Response(FilaImportacionSerializer(fila).data)
```

```python
# urls.py (además del de importaciones)
router.register(
    r"hogares/(?P<hogar_pk>\d+)/importaciones/(?P<importacion_pk>\d+)/filas",
    FilaImportacionViewSet,
    basename="importacion-fila",
)
```

No choca con la *action* `GET …/{pk}/filas/` (el listado de la vista previa): el router genera `filas/$` para una y `filas/{id}/$` para la otra. `CambiarFilaSerializer` limita la categoría al hogar con `DelHogarMixin`.

**4. Caducidad.**

```python
# services.py
def caducar(dias: int = 7) -> int:
    """Borra las vistas previas abandonadas (con sus filas y su archivo). La lanza Celery Beat cada noche."""
    limite = timezone.now() - timedelta(days=dias)
    with transaction.atomic():
        # FOR UPDATE SKIP LOCKED: si alguien está confirmando una justo ahora, se deja para mañana
        viejas = list(
            Importacion.objects.select_for_update(skip_locked=True)
            .filter(estado=E.VISTA_PREVIA, actualizado__lt=limite)
            .only("id", "archivo")
        )
        archivos = [(i.archivo.storage, i.archivo.name) for i in viejas]
        Importacion.objects.filter(pk__in=[i.pk for i in viejas]).delete()  # CASCADE: también sus filas
        # el archivo, solo si el borrado se confirma (si no, quedaría una importación sin archivo)
        transaction.on_commit(lambda: [storage.delete(nombre) for storage, nombre in archivos])
    return len(viejas)
```

```python
# tasks.py
@shared_task(ignore_result=True)
def caducar_vistas_previas() -> int:
    return services.caducar(dias=settings.IMPORTACION_DIAS_VISTA_PREVIA)

# settings/base.py
IMPORTACION_DIAS_VISTA_PREVIA = 7  # una vista previa sin confirmar se borra pasado este tiempo
CELERY_BEAT_SCHEDULE = {
    ...
    "caducar-vistas-previas": {
        "task": "importaciones.tasks.caducar_vistas_previas",
        "schedule": crontab(minute=15, hour=4),
    },
}
```

`confirmar()` también hace `select_for_update` sobre la importación. Si coinciden, o la *task* la salta (`skip_locked`) o `confirmar` ya no la encuentra: nunca se borra una importación a medio confirmar. Pero "ya no la encuentra" tiene que ser un 409 con un mensaje, no un 500: la *view* leyó la importación con `get_object()` antes de que la *task* la borrara, y el `.get(pk=…)` de `confirmar` lanzaría `DoesNotExist` sin capturar. Por eso `confirmar` cambia así:

```python
# importaciones/services.py
from django.utils.translation import gettext_lazy as _


@transaction.atomic
def confirmar(imp: Importacion, *, separar: list[int] = ()) -> Importacion:
    """`separar`: filas marcadas para conciliar que el usuario quiere importar como movimientos nuevos."""
    # .first() y no .get(): la tarea de caducidad (ejercicio 4) puede haberla borrado desde que la view la leyó
    imp = Importacion.objects.select_for_update().filter(pk=imp.pk).first()
    if imp is None:
        raise EstadoNoPermitido(_("La vista previa ha caducado: vuelve a subir el extracto."))
    if imp.estado != E.VISTA_PREVIA:
        raise EstadoNoPermitido()
    ...  # el resto, igual
```

Tests (`importaciones/tests/test_ejercicios.py`). Las *fixtures* `escenario`, `subir` y `en_commit` pasan de `test_api.py` a `importaciones/tests/conftest.py` para compartirlas:

```python
# importaciones/tests/test_ejercicios.py
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook

from conftest import CategoriaFactory, HogarFactory
from finanzas.models import Movimiento
from importaciones import services
from importaciones.exceptions import EstadoNoPermitido
from importaciones.models import FilaImportacion, Importacion, PerfilBanco
from importaciones.tasks import caducar_vistas_previas

from .conftest import CSV_BANCO_A, url

pytestmark = pytest.mark.django_db
E, A = Importacion.Estado, FilaImportacion.Accion

# Un banco "raro": cabeceras que no se parecen a nada conocido y fechas a la americana
CSV_RARO = (
    b"Op;Txt;Ref;Cant\n"
    b"10/01/2026;PANADERIA SOL;8812;-2,40\n"
    b"10/02/2026;GASOLINERA NORTE;8813;-50,00\n"
    b"10/15/2026;TRANSFERENCIA RECIBIDA;8814;300,00\n"
)


@pytest.fixture
def subir_con_perfil(cliente, django_capture_on_commit_callbacks):
    def _subir(usuario, hogar, cuenta, contenido, perfil, nombre="extracto.csv"):
        datos = {"archivo": SimpleUploadedFile(nombre, contenido), "cuenta": cuenta.pk, "perfil": perfil}
        with django_capture_on_commit_callbacks(execute=True):
            return cliente(usuario).post(url(hogar), datos, format="multipart")

    return _subir


def perfiles(hogar):
    return f"/api/v1/hogares/{hogar.pk}/perfiles-banco/"


# ── 1. Perfiles de banco ──
def test_sin_perfil_falla_y_con_perfil_se_lee(escenario, subir, cliente, subir_con_perfil):
    hogar, roles, cuenta = escenario
    r = subir(hogar, roles["miembro"], cuenta, CSV_RARO)
    fallida = Importacion.objects.get(pk=r.data["id"])
    assert fallida.estado == E.ERROR and "perfil de banco" in fallida.error

    r = cliente(roles["miembro"]).post(
        perfiles(hogar),
        {
            "nombre": "Banco raro",
            "separador": ";",
            "columnas": {"fecha": 0, "concepto": 1, "importe": 3},
            "formato_fecha": "%m/%d/%Y",
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    # el mismo archivo se puede volver a subir: la importación anterior acabó en error
    r = subir_con_perfil(roles["miembro"], hogar, cuenta, CSV_RARO, r.data["id"])
    imp = Importacion.objects.get(pk=r.data["id"])
    assert imp.estado == E.VISTA_PREVIA and imp.perfil.nombre == "Banco raro"
    filas = list(imp.filas.values_list("numero", "fecha", "concepto", "importe"))
    assert filas[0] == (2, date(2026, 10, 1), "PANADERIA SOL", Decimal("-2.40"))
    assert filas[2][1] == date(2026, 10, 15)  # mes/día: 15 no puede ser un mes


@pytest.mark.parametrize(
    "cambios, error",
    [
        ({"columnas": {"fecha": 0, "concepto": 1}}, "importe"),
        ({"columnas": {"fecha": 0, "concepto": 1, "importe": "3"}}, "entero"),
        ({"columnas": {"fecha": 0, "concepto": 0, "importe": 3}}, "misma columna"),
        ({"columnas": {"fecha": 0, "concepto": 1, "importe": 3, "iban": 4}}, "desconocidos"),
        ({"formato_fecha": "%d"}, "Falta el año"),
        ({"formato_fecha": "%d/%d/%Y"}, "Formato no válido"),
        ({"formato_fecha": "hola"}, "Falta el año"),
    ],
)
def test_validacion_del_perfil(escenario, cliente, cambios, error):
    hogar, roles, _ = escenario
    datos = {"nombre": "X", "columnas": {"fecha": 0, "concepto": 1, "importe": 3}} | cambios
    r = cliente(roles["miembro"]).post(perfiles(hogar), datos, format="json")
    assert r.status_code == 400 and error in str(r.data)


def test_no_se_usa_el_perfil_de_otro_hogar(escenario, subir_con_perfil):
    hogar, roles, cuenta = escenario
    ajeno = PerfilBanco.objects.create(hogar=HogarFactory(), nombre="Ajeno", columnas={"fecha": 0})
    r = subir_con_perfil(roles["miembro"], hogar, cuenta, CSV_RARO, ajeno.pk)
    assert r.status_code == 400 and "perfil" in r.data["errors"]


# ── 2. Excel ──
def xlsx(filas) -> bytes:
    libro = Workbook()
    hoja = libro.active
    for fila in filas:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


EXCEL = xlsx(
    [
        ["Movimientos de la cuenta ES12 3456"],  # título antes de la tabla
        [],
        ["Fecha operación", "Concepto", "Importe (EUR)", "Importe", "Saldo"],
        [datetime(2026, 10, 1), "COMPRA MERCADONA", None, -45.3, 1954.7],  # fecha y números de verdad
        [datetime(2026, 10, 2), "NÓMINA ACME", None, 2100, 4054.7],
        ["03/10/2026", "RECIBO LUZ", None, "-61,22", "3.993,48"],  # algunos bancos guardan texto
    ]
)


def test_excel_reutiliza_la_deteccion_de_columnas(escenario, subir):
    hogar, roles, cuenta = escenario
    r = subir(hogar, roles["miembro"], cuenta, EXCEL, "extracto.xlsx")
    imp = Importacion.objects.get(pk=r.data["id"])
    assert imp.formato == "xlsx" and imp.estado == E.VISTA_PREVIA, imp.error
    assert list(imp.filas.values_list("numero", "fecha", "importe")) == [
        (4, date(2026, 10, 1), Decimal("-45.30")),
        (5, date(2026, 10, 2), Decimal("2100")),
        (6, date(2026, 10, 3), Decimal("-61.22")),
    ]
    assert imp.avisos == []  # los saldos cuadran: ni floats con decimales raros ni filas perdidas


def test_excel_con_perfil(escenario, subir_con_perfil):
    hogar, roles, cuenta = escenario
    contenido = xlsx([["Dia", "Texto", "Cantidad"], ["2026-10-05", "BIZUM", 25.5]])
    perfil = PerfilBanco.objects.create(
        hogar=hogar, nombre="Excel", columnas={"fecha": 0, "concepto": 1, "importe": 2}, formato_fecha="%Y-%m-%d"
    )
    r = subir_con_perfil(roles["miembro"], hogar, cuenta, contenido, perfil.pk, "e.xlsx")
    fila = Importacion.objects.get(pk=r.data["id"]).filas.get()
    assert (fila.fecha, fila.importe) == (date(2026, 10, 5), Decimal("25.50"))


# ── 3. Vista previa editable ──
def test_cambiar_categoria_de_una_fila_antes_de_confirmar(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    cafe = imp.filas.filter(concepto="CAFETERÍA LA PLAZA").first()
    base = f"{url(hogar)}{imp.pk}/filas/"

    assert cliente(roles["lector"]).patch(f"{base}{cafe.pk}/", {"categoria": ocio.pk}).status_code == 403
    ajena = CategoriaFactory(hogar=HogarFactory())
    assert cliente(roles["miembro"]).patch(f"{base}{cafe.pk}/", {"categoria": ajena.pk}).status_code == 400
    r = cliente(roles["miembro"]).patch(f"{base}{cafe.pk}/", {"categoria": ocio.pk})
    assert r.status_code == 200 and r.data["categoria"] == ocio.pk

    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{imp.pk}/confirmar/"), {})
    cafe.refresh_from_db()
    assert cafe.movimiento.categoria == ocio  # importar_lote respeta lo elegido
    # ya importada: cambiarla no tendría efecto → 409
    assert cliente(roles["miembro"]).patch(f"{base}{cafe.pk}/", {"categoria": None}).status_code == 409


def test_filas_de_otra_importacion_o_duplicadas_no_se_editan(escenario, subir, cliente, en_commit):
    hogar, roles, cuenta = escenario
    primera = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    en_commit(cliente(roles["miembro"]).post, url(hogar, f"{primera.pk}/confirmar/"), {})
    # el mismo contenido con una fila más: las 5 anteriores salen duplicadas
    otra = CSV_BANCO_A + "06/10/2026;06/10/2026;FARMACIA;-9,99;3.980,49\n".encode("cp1252")
    segunda = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta, otra).data["id"])
    duplicada = segunda.filas.filter(accion=A.DUPLICADA).first()
    c = cliente(roles["miembro"])
    assert c.patch(f"{url(hogar)}{segunda.pk}/filas/{duplicada.pk}/", {"categoria": None}).status_code == 404
    de_la_primera = primera.filas.first()
    assert c.patch(f"{url(hogar)}{segunda.pk}/filas/{de_la_primera.pk}/", {"categoria": None}).status_code == 404


# ── 4. Caducidad ──
def test_caducar_borra_vistas_previas_abandonadas_con_su_archivo(escenario, subir, django_capture_on_commit_callbacks):
    hogar, roles, cuenta = escenario
    vieja = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    reciente = Importacion.objects.get(
        pk=subir(hogar, roles["miembro"], cuenta, CSV_BANCO_A + b"\n", "otro.csv").data["id"]
    )
    completada_vieja = Importacion.objects.create(
        hogar=hogar,
        cuenta=cuenta,
        archivo="importaciones/x.csv",
        formato="csv",
        huella_archivo="z",
        estado=E.COMPLETADA,
    )
    hace = timezone.now() - timedelta(days=8)
    Importacion.objects.filter(pk__in=[vieja.pk, completada_vieja.pk]).update(actualizado=hace)
    Importacion.objects.filter(pk=reciente.pk).update(actualizado=timezone.now() - timedelta(days=6))
    archivo = vieja.archivo.name
    assert default_storage.exists(archivo)

    with django_capture_on_commit_callbacks(execute=True):  # el archivo se borra al confirmar la transacción
        assert caducar_vistas_previas() == 1

    assert not Importacion.objects.filter(pk=vieja.pk).exists()
    assert not FilaImportacion.objects.filter(importacion_id=vieja.pk).exists()
    assert not default_storage.exists(archivo)
    assert Importacion.objects.filter(pk__in=[reciente.pk, completada_vieja.pk]).count() == 2
    assert not Movimiento.objects.exists()


def test_confirmar_una_vista_previa_que_acaba_de_caducar_es_409_y_no_500(escenario, subir):
    """La tarea de caducidad la borra entre el get_object() de la view y el select_for_update de confirmar."""
    hogar, roles, cuenta = escenario
    imp = Importacion.objects.get(pk=subir(hogar, roles["miembro"], cuenta).data["id"])
    Importacion.objects.filter(pk=imp.pk).delete()  # caducada por la tarea, después de que la view la leyera
    with pytest.raises(EstadoNoPermitido, match="ha caducado"):
        services.confirmar(imp)


def test_caducar_esta_en_beat(settings):
    tareas = {t["task"] for t in settings.CELERY_BEAT_SCHEDULE.values()}
    assert "importaciones.tasks.caducar_vistas_previas" in tareas
    assert services.caducar(dias=7) == 0  # sin nada que borrar, no falla
```

```console
$ uv run pytest importaciones
todos en verde, 0 failed
```

Uno de los tests existentes cambia de verdad: el que esperaba un 400 al subir un ZIP. Ahora un ZIP pasa la subida y el análisis decide.

</details>

## 🎤 Preguntas de entrevista

1. ¿Por qué separar el análisis (vista previa) de la importación?
2. ¿Cómo evitas duplicados al importar el mismo extracto dos veces? ¿Y si se importan dos a la vez?
3. ¿Qué diferencia hay entre `bulk_create` con y sin `ignore_conflicts` en PostgreSQL?
4. ¿Qué es un *chord* y qué pasa si una de sus *tasks* falla?
5. ¿Por qué `bulk_create` y `QuerySet.update()` pueden dejar una *cache* desactualizada, y cómo lo evitas?
