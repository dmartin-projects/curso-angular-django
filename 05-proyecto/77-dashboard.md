# 77 · Proyecto: el *dashboard* (*aggregations* y *cache*)

> **Objetivo:** un único *endpoint* con todo lo que necesita la pantalla principal: totales del mes y comparación con el anterior, gasto por categoría (las subcategorías suman en su padre), gasto diario y **acumulado con *window functions***, evolución de 12 meses, comercios más frecuentes, presupuestos y pendientes de revisión. Todo calculado **en la base de datos** (8 *queries*, sin bucles sobre movimientos), en *cache* en Redis con una **versión por hogar** que los *signals* incrementan, y con **ETag** para responder `304 Not Modified` sin calcular nada.
>
> **Módulos que se aplican:** 07 (*conditional aggregations*, `Coalesce`), 09 (número de *queries*), 11 (*window functions*), 15 (*signals*), 23 (*cache*, ETag), 28 (*time zones*), 73, 76.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla principal de cualquier app de finanzas: cuánto llevas gastado este mes, comparado con el anterior, por categoría, día a día y en los últimos doce meses. La primera versión que sale "sola":

```python
movs = Movimiento.objects.filter(hogar=hogar)        # todos, a memoria
gastos = sum(m.importe for m in movs if m.fecha >= mes and m.importe < 0)
por_categoria = {}
for m in movs:
    por_categoria[m.categoria.padre or m.categoria] = ...   # una query por movimiento (N+1)
```

Con 50 movimientos va bien. Con 50 000:

1. **Traes todo a Python para sumar.** Miles de filas por la red para devolver una docena de números, y un N+1 escondido en `m.categoria`.
2. **Lo recalculas en cada visita.** Abres el *dashboard*, cambias de pestaña, vuelves: el mismo cálculo, con los mismos datos, otra vez.
3. **Si usas *cache*, ¿cuándo invalidas?** Un gasto nuevo debe verse **ya**. Pero el hogar tiene una entrada de *cache* por mes y no sabes cuáles existen. La API de *cache* de Django no borra por patrón.
4. **Aunque esté en la *cache*, mandas los mismos 5 KB** a un navegador que ya los tiene.
5. **¿Qué mes es "este mes"?** El 31 a las 23:30 UTC ya es día 1 en Madrid.

Las piezas: **agregar en la base de datos** (*conditional aggregation*, `Coalesce` y *window functions*) para (1); ***cache* con una versión por hogar** para (2) y (3), que se sube con el *signal* `movimientos_cambiados`; **ETag y `304 Not Modified`** para (4); y **la zona horaria del hogar** para (5).

### La idea en una imagen

![Las tres salidas del endpoint del dashboard y cómo se invalida](img/77-capas.svg)

- Cada hogar tiene un número de **versión** en Redis. Con él se construyen la **clave de *cache*** (`dashboard:f1:3:v1730:2026-10`) y el **ETag** (`"dashboard-f1-3-v1730-2026-10"`); `f1` es el formato de la respuesta (§2).
- Si el navegador ya tiene esa versión (`If-None-Match`), la respuesta es `304` sin *body*: no se calcula ni se lee nada. Si no, se busca en la *cache*; solo si tampoco está, se calcula (siempre 8 *queries*).
- **Invalidar no borra nada: sube la versión** (`INCR`, atómico y O(1)). Las claves viejas dejan de leerse y caducan solas.
- La invalidación la dispara el *signal* `movimientos_cambiados` en `on_commit` (módulos 75 y 76): cubre `save`, `bulk_create`, `update()`, importaciones y deshacer.

**Analogía: el número de edición de un periódico.** No vas por los quioscos recogiendo los ejemplares de ayer (borrar por patrón). Imprimes la edición 1731 y todo el mundo pide "la última". Las de la 1730 nadie las vuelve a pedir y acaban en el reciclaje. Y si un lector te dice "ya tengo la 1731" (`If-None-Match`), no le vendes otra (`304`).

Para el acumulado día a día, una ***window function***: calcula un valor por fila mirando a otras filas, **sin juntarlas** como hace `GROUP BY`:

![GROUP BY frente a una window function sobre los gastos de octubre](img/77-ventana.svg)

| | Borrar claves por patrón | TTL corto (1 min) | Versión en la clave |
|---|---|---|---|
| Datos viejos | No | Hasta un minuto | No |
| Coste de invalidar | `SCAN` + `DEL` (lento con muchas claves) | Ninguno | **Un `INCR`** |
| Recalcula aunque nada cambie | No | Cada minuto | No |
| Lo permite la API de *cache* de Django | No | Sí | Sí |

### Pruébalo: agregar en la base de datos y guardar en *cache* con versión

Django en un solo archivo, con SQLite en memoria y `LocMemCache`. `CaptureQueriesContext` cuenta las *queries* de cada visita.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/77-dashboard/`, fuera de Gastos. Crea ahí `dashboard_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with 'django==6.1.*' python dashboard_lab.py
```

```python
# dashboard_lab.py
from datetime import date

import django
from django.conf import settings

settings.configure(
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
django.setup()
from django.core.cache import cache
from django.db import connection, models
from django.db.models import F, Q, Sum, Window
from django.test.utils import CaptureQueriesContext


class Mov(models.Model):
    fecha = models.DateField()
    importe = models.DecimalField(max_digits=8, decimal_places=2)
    class Meta: app_label = "lab"


with connection.schema_editor() as s:
    s.create_model(Mov)
OCT = date(2026, 10, 1)
for d, imp in [(date(2026, 9, 5), -30), (date(2026, 10, 1), -10), (date(2026, 10, 1), -5), (date(2026, 10, 3), -20)]:
    Mov.objects.create(fecha=d, importe=imp)


def calcular():
    # Agregación condicional: este mes y el anterior en UNA query (SUM … FILTER / CASE WHEN)
    t = Mov.objects.aggregate(
        gastos=Sum("importe", filter=Q(fecha__gte=OCT)), antes=Sum("importe", filter=Q(fecha__lt=OCT))
    )
    # Window function: el gasto de cada día y el acumulado, sin traer los movimientos a Python
    dias = (
        Mov.objects.filter(fecha__gte=OCT)
        .annotate(dia=Window(Sum("importe"), partition_by=[F("fecha")]),
                  acumulado=Window(Sum("importe"), order_by=F("fecha").asc()))
        .values_list("fecha__day", "dia", "acumulado").order_by("fecha").distinct()
    )
    return {"gastos": t["gastos"], "antes": t["antes"], "dias": list(dias)}


def version():
    cache.add("dashboard:version", 1, timeout=None)
    return cache.get("dashboard:version")


def obtener():  # la clave lleva la versión: invalidar no borra nada
    return cache.get_or_set(f"dashboard:v{version()}:2026-10", calcular)


for paso in ("1ª visita", "2ª visita", "nuevo gasto", "3ª visita"):
    if paso == "nuevo gasto":
        Mov.objects.create(fecha=date(2026, 10, 3), importe=-7)
        cache.incr("dashboard:version")  # lo que hace el receiver de movimientos_cambiados
        continue
    with CaptureQueriesContext(connection) as q:
        datos = obtener()
    dias = ", ".join(f"día {d}: {dia} (acum. {acum})" for d, dia, acum in datos["dias"])
    print(f"{paso}: {len(q)} queries · v{version()} · gastos {datos['gastos']} (antes {datos['antes']}) · {dias}")
```

```text
1ª visita: 2 queries · v1 · gastos -35 (antes -30) · día 1: -15 (acum. -15), día 3: -20 (acum. -35)
2ª visita: 0 queries · v1 · gastos -35 (antes -30) · día 1: -15 (acum. -15), día 3: -20 (acum. -35)
3ª visita: 2 queries · v2 · gastos -42 (antes -30) · día 1: -15 (acum. -15), día 3: -27 (acum. -42)
```

Lo que tienes que ver:

- **Dos *queries* para todo**, sean 4 movimientos o 400 000: una con las dos sumas condicionales (este mes y el anterior) y otra con la *window function*. A Python solo llegan los resultados.
- Las dos filas del día 1 comparten el acumulado (-15, no -10 y luego -15): con `ORDER BY`, el marco por defecto es `RANGE` y las filas con la misma fecha son "pares". Por eso basta un `DISTINCT`.
- **Rómpelo:** borra la línea del `cache.incr(...)`. La 3ª visita sale con **0 *queries*** y el total viejo (-35): una *cache* sin invalidación correcta es un *bug* que no da ningún error.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `Sum(..., filter=Q(...))` (*conditional aggregation*) | Dos meses, gastos e ingresos en una sola *query* | Una *query* por cifra, o sumar en Python |
| `Coalesce("categoria__padre", "categoria")` | Las subcategorías suman en su padre | "Fruta" y "Comida" como porciones separadas del gráfico |
| `Window(Sum(...))` con `partition_by` / `order_by` | Gasto diario y acumulado en SQL | Bucle con una variable acumuladora sobre todos los movimientos |
| Rellenar `evolucion` con ceros | El gráfico siempre tiene 12 barras | Meses sin gasto que desaparecen del eje |
| Versión por hogar en la clave + `invalidar()` (`INCR`) | Invalidar todos los meses de un hogar sin conocer sus claves | Borrar por patrón (no se puede) o datos viejos |
| Versión inicial = instante actual (ms) | Si Redis expulsa la versión, la nueva no choca con una antigua | Volver a `v1` y servir datos de la primera `v1` |
| *Receiver* de `movimientos_cambiados` (y de `Categoria`) | Invalidar en cuanto cambia algo, también con `bulk_create` | El *dashboard* no ve una importación ni un cambio de nombre |
| Invalidar en `on_commit` | Nadie recalcula y guarda en *cache* el estado de antes del `COMMIT` | Una *race condition* deja en *cache* los datos viejos |
| ETag + `If-None-Match` → `304` | No reenviar lo que el navegador ya tiene | 5 KB y una lectura de Redis por visita |
| `Cache-Control: private, no-cache` | El navegador guarda, pero pregunta; ningún *proxy* compartido lo guarda | Datos de un hogar en la *cache* de un *proxy* |
| `mes_actual()` con la zona del hogar | "Este mes" correcto en cada país | El día 1 por la noche, el *dashboard* enseña el mes anterior |

### Dónde encaja en Gastos

- **Antes.** El módulo 72 dio el *index* `(hogar, -fecha)` y el *manager* `del_hogar().del_mes().gastos()`; el 73, `HogarDesdeUrlMixin` y `RolEnHogar`; el 76, `con_gastado()` (la `Subquery` de los presupuestos) y el *signal* `movimientos_cambiados` emitido desde todas partes.
- **Este módulo.** Todo vive en `finanzas/`: `dashboard.py` (el cálculo, la versión y la *cache*), un *receiver* nuevo en `signals.py`, los *serializers* de solo salida en `api/serializers.py` y `DashboardView` en `api/views.py`.
- **Después.** El 78 reutiliza `dashboard.calcular()` para el informe mensual en PDF: los mismos números que la pantalla. El 81 lo pinta en `features/dashboard/pages/dashboard/dashboard.ts` y su `dashboard.html`, con Chart.js dentro de `@defer (on viewport)`. El 82 (testing) y el 83 (producción, con Redis `allkeys-lru`) lo dan por hecho.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué invalidar subiendo una versión en lugar de borrar las claves del hogar?</summary>

Porque no sabes qué claves existen (una por mes consultado) y la API de *cache* de Django no borra por patrón; en Redis, `SCAN` + `DEL` es lento con muchas claves. Subir la versión es un `INCR` atómico: la clave y el ETag cambian a la vez y las entradas viejas caducan solas.
</details>

<details>
<summary>2. ¿Qué diferencia hay entre <code>GROUP BY fecha</code> y <code>SUM(importe) OVER (PARTITION BY fecha)</code>?</summary>

`GROUP BY` **junta** las filas: una fila por día. La *window function* **conserva** todas las filas y añade a cada una la suma de su "ventana" (las del mismo día). Con `ORDER BY` en lugar de `PARTITION BY`, la ventana es "todo lo anterior": un acumulado.
</details>

<details>
<summary>3. El navegador manda <code>If-None-Match</code> con el ETag actual. ¿Cuántas <i>queries</i> hace la <i>view</i>, y por qué no cero?</summary>

Una: la de la membresía. El ETag se construye con la versión (que está en Redis), sin calcular nada. Pero **antes** hay que comprobar que el usuario pertenece al hogar (seguridad primero): quien no es miembro debe recibir un `404`, no un `304` que le diga que su copia sigue siendo la buena.
</details>

<details>
<summary>4. Importas 500 movimientos con <code>bulk_create</code>. ¿Cómo se entera el <i>dashboard</i>, si no hay <code>post_save</code>?</summary>

`finalizar()` de la importación envía `movimientos_cambiados` a mano, en `on_commit`, y el *receiver* `invalidar_dashboard` sube la versión del hogar. Por eso todo lo que cambia movimientos en bloque (importar, deshacer, recategorizar) emite ese *signal*.
</details>

> **Ahora sí, el detalle.** El apartado siguiente enseña la forma de la *response*. Después: el cálculo con *conditional aggregation*, `Coalesce` y *window functions* (§1), la *cache* con versión por hogar (§2), la invalidación con *signals* (§3), la *view* con ETag y `304` (§4) y los tests que cuentan *queries* (§5).

---

## Qué devuelve

```
GET /api/v1/hogares/{h}/dashboard/?mes=2026-10

{
  "mes": "2026-10", "gastos": "37.50", "ingresos": "1000.00", "balance": "962.50", "num_movimientos": 5,
  "gastos_mes_anterior": "30.00", "variacion": "25.0",                       ← tarjetas de resumen
  "por_categoria": [{"categoria": 3, "nombre": "Ocio", "color": "#…", "total": "20.00", "porcentaje": "53.3"}, …],   ← donut
  "acumulado": [{"fecha": "2026-10-01", "gasto": "15.00", "acumulado": "15.00"}, …],   ← línea del mes
  "evolucion": [{"mes": "2025-11", "gastos": "0.00", "ingresos": "0.00"}, …],          ← barras de 12 meses
  "top_comercios": [{"comercio": 1, "nombre": "Mercadona", "total": "15.00", "veces": 2}],
  "presupuestos": [{"categoria": "Comida", "importe": "10.00", "gastado": "17.50", "porcentaje": 175}],
  "pendientes_revision": 1
}
```

¿Un *endpoint* grande o varios pequeños? Para una pantalla que siempre se pinta entera, **uno**: una sola *request*, una sola entrada de *cache*, un solo ETag. Si una parte fuera opcional o mucho más cara (un informe anual), iría aparte.

## 1. El cálculo

```python
# finanzas/dashboard.py
"""Datos del dashboard de un mes: agregaciones en la base de datos (nunca bucles en Python sobre movimientos)."""

import time
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db.models import Count, F, Q, Sum, Window
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from .models import Categoria, Movimiento, Presupuesto
from .querysets import rango_mes

CERO = Decimal("0")
DURACION_CACHE = 60 * 60  # 1 h: de todos modos se invalida en cuanto cambia algo
# Sube a mano si cambia la FORMA de la respuesta (un campo nuevo, otro nombre): la clave y el ETag cambian con el
# despliegue, y ni la caché ni el navegador (con su 304) siguen sirviendo la forma vieja durante una hora.
FORMATO = 1


def mes_actual(hogar) -> date:
    """El mes "de hoy" en la zona horaria del hogar: a las 00:30 del día 1 en Madrid aún es el mes anterior en UTC."""
    return timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria)).replace(day=1)


def mes_anterior(mes: date) -> date:
    return date(mes.year - (mes.month == 1), (mes.month - 2) % 12 + 1, 1)


def _totales(hogar, mes: date) -> dict:
    """Totales del mes y del anterior en UNA consulta: agregación condicional (Sum(..., filter=Q(...)), módulo 07)."""
    anterior, fin = mes_anterior(mes), rango_mes(mes)[1]
    este_mes, mes_previo = Q(fecha__gte=mes), Q(fecha__lt=mes)
    return (
        Movimiento.objects.del_hogar(hogar)
        .filter(fecha__gte=anterior, fecha__lt=fin)  # el índice (hogar, -fecha) acota a dos meses
        .aggregate(
            gastos=Coalesce(Sum("importe", filter=este_mes & Q(importe__lt=0)), CERO),
            ingresos=Coalesce(Sum("importe", filter=este_mes & Q(importe__gt=0)), CERO),
            num=Count("id", filter=este_mes),
            gastos_antes=Coalesce(Sum("importe", filter=mes_previo & Q(importe__lt=0)), CERO),
        )
    )


def por_categoria(movimientos) -> list[dict]:
    """Gasto por categoría PRINCIPAL: las subcategorías suman en su padre (Coalesce(padre, categoría))."""
    filas = (
        movimientos.gastos()
        .annotate(principal=Coalesce("categoria__padre", "categoria"))
        .values("principal")
        .annotate(total=Sum("importe"))
        .order_by("total")  # negativos: el mayor gasto primero
    )
    nombres = {c.pk: c for c in Categoria.objects.filter(pk__in=[f["principal"] for f in filas if f["principal"]])}
    total = sum(f["total"] for f in filas) or Decimal("1")
    return [
        {
            "categoria": f["principal"],
            "nombre": nombres[f["principal"]].nombre if f["principal"] else "Sin categoría",
            "color": nombres[f["principal"]].color if f["principal"] else "#9e9e9e",
            "total": -f["total"],
            "porcentaje": round(f["total"] * 100 / total, 1),
        }
        for f in filas
    ]


def acumulado_diario(movimientos) -> list[dict]:
    """Gasto de cada día y acumulado del mes con funciones de ventana (módulo 11).

    Ventana con marco RANGE (el de por defecto con ORDER BY): las filas del mismo día son "pares" y
    comparten el acumulado del final del día. Por eso basta un DISTINCT sobre (fecha, dia, acumulado).
    """
    return list(
        movimientos.gastos()
        .annotate(
            dia=Window(Sum("importe"), partition_by=[F("fecha")]),
            acumulado=Window(Sum("importe"), order_by=F("fecha").asc()),
        )
        .values("fecha", "dia", "acumulado")
        .order_by("fecha")
        .distinct()
    )


def evolucion(hogar, hasta: date, meses: int = 12) -> list[dict]:
    desde = hasta
    for _ in range(meses - 1):
        desde = mes_anterior(desde)
    filas = (
        Movimiento.objects.del_hogar(hogar)
        .filter(fecha__gte=desde, fecha__lt=rango_mes(hasta)[1])
        .annotate(mes=TruncMonth("fecha"))
        .values("mes")
        .annotate(
            gastos=Coalesce(Sum("importe", filter=Q(importe__lt=0)), CERO),
            ingresos=Coalesce(Sum("importe", filter=Q(importe__gt=0)), CERO),
        )
        .order_by("mes")
    )
    por_mes = {f["mes"]: f for f in filas}
    resultado, mes = [], desde
    while mes <= hasta:  # rellena los meses sin movimientos con ceros (el gráfico necesita los 12)
        fila = por_mes.get(mes, {"gastos": CERO, "ingresos": CERO})
        resultado.append({"mes": mes, "gastos": -fila["gastos"], "ingresos": fila["ingresos"]})
        mes = rango_mes(mes)[1]
    return resultado


def calcular(hogar, mes: date) -> dict:
    del_mes = Movimiento.objects.del_hogar(hogar).del_mes(mes)
    t = _totales(hogar, mes)
    gastos, gastos_antes = -t["gastos"], -t["gastos_antes"]
    return {
        "mes": mes,
        "gastos": gastos,
        "ingresos": t["ingresos"],
        "balance": t["ingresos"] - gastos,
        "num_movimientos": t["num"],
        "gastos_mes_anterior": gastos_antes,
        "variacion": round((gastos - gastos_antes) * 100 / gastos_antes, 1) if gastos_antes else None,
        "por_categoria": por_categoria(del_mes),
        "acumulado": [
            {"fecha": f["fecha"], "gasto": -f["dia"], "acumulado": -f["acumulado"]} for f in acumulado_diario(del_mes)
        ],
        "evolucion": evolucion(hogar, mes),
        "top_comercios": list(
            del_mes.gastos()
            .filter(comercio__isnull=False)
            .values("comercio", nombre=F("comercio__nombre"))
            .annotate(total=-Sum("importe"), veces=Count("id"))
            .order_by("-total")[:5]
        ),
        "presupuestos": [
            {
                "categoria": p.categoria.nombre,
                "importe": p.importe,
                "gastado": -p.gastado,
                "porcentaje": int(-p.gastado * 100 / p.importe),
            }
            for p in Presupuesto.objects.filter(hogar=hogar, mes=mes).con_gastado().select_related("categoria")
        ],
        "pendientes_revision": Movimiento.objects.del_hogar(hogar).pendientes_revision().count(),
    }
```

Las ocho *queries* de `calcular`, ninguna por fila:

| # | Qué | Cómo |
|---|---|---|
| 1 | `_totales` | los dos meses en una, con *conditional aggregation* |
| 2 | `por_categoria` | `GROUP BY` del `Coalesce(padre, categoría)` |
| 3 | nombres y colores de esas categorías | `pk__in` |
| 4 | `acumulado_diario` | *window functions* |
| 5 | `evolucion` | 12 meses en un `GROUP BY` |
| 6 | `top_comercios` | `GROUP BY` comercio, las 5 primeras |
| 7 | `presupuestos` | `con_gastado`, con su `Subquery` |
| 8 | `pendientes_revision` | un `COUNT` |

Y la *view* hace una más, la de la membresía (`HogarDesdeUrlMixin`): 9 en total cuando hay que calcular.

### *Conditional aggregation*: dos meses en una *query*

`_totales` calcula gastos, ingresos y número de movimientos del mes **y** los gastos del mes anterior en **una** *query*: `Sum("importe", filter=Q(...))` se traduce a `SUM(importe) FILTER (WHERE …)` en PostgreSQL (módulo 07). El `filter(fecha__gte=anterior, fecha__lt=fin)` previo acota la lectura a dos meses con el *index* `(hogar, -fecha)` del módulo 72.

### Agrupar subcategorías en su padre

`Coalesce("categoria__padre", "categoria")` devuelve el padre si existe y, si no, la propia categoría: agrupando por esa expresión, "Fruta" suma en "Comida". Los nombres y colores se piden después en **una** *query* (`pk__in`), en vez de un `select_related` que obligaría a agrupar también por ellos.

### *Window functions*: el acumulado del mes

```sql
SELECT DISTINCT fecha,
       SUM(importe) OVER (PARTITION BY fecha)    AS dia,         -- gasto de ese día
       SUM(importe) OVER (ORDER BY fecha ASC)    AS acumulado    -- suma de todo lo anterior
FROM finanzas_movimiento
WHERE hogar_id = 3 AND importe < 0 AND fecha >= '2026-10-01' AND fecha < '2026-11-01'
ORDER BY 1
```

(Es el SQL que genera Django para `acumulado_diario`, simplificado.)

- Una *window function* **no agrupa**: calcula un valor por fila mirando a otras filas (su "ventana"). `PARTITION BY fecha` = las filas del mismo día; `ORDER BY fecha` = todas las anteriores.
- **El marco (*frame*) por defecto con `ORDER BY` es `RANGE … CURRENT ROW`**, que incluye a los **pares** (*peers*) (filas con la misma fecha). Por eso todas las filas del día 1 tienen el mismo acumulado, el del final del día, y un `DISTINCT` deja una fila por día. Con `ROWS` (`frame=RowRange(...)` en Django) cada fila tendría un acumulado distinto según el orden interno.
- Lo mismo en Python serían un bucle y una variable acumuladora sobre **todos** los movimientos del mes traídos a memoria. Aquí viajan 30 filas como mucho.

### Lo demás

- **`evolucion`** rellena con ceros los meses sin movimientos: un gráfico de barras necesita las 12 posiciones, y es más fácil hacerlo aquí que en cada cliente.
- **`top_comercios`**: `values()` + `annotate()` + `order_by()` + *slice* = `GROUP BY … ORDER BY … LIMIT 5`.
- **`presupuestos`** reutiliza `con_gastado()` (la `Subquery` del módulo 76).
- **`mes_anterior`**: `(mes.month == 1)` vale 1 solo en enero (resta un año) y `(mes.month - 2) % 12 + 1` convierte 1 en 12 y n en n − 1. Enero de 2026 → diciembre de 2025.
- **`mes_actual` usa la *time zone* del hogar** (módulo 28): el 31 de octubre a las 23:30 UTC ya es 1 de noviembre en Madrid, pero sigue siendo octubre en Nueva York. `timezone.localdate()` sin zona usaría la del servidor.

## 2. *Cache* con versión por hogar

```python
# finanzas/dashboard.py
# ── Caché con versión por hogar ──
def _clave_version(hogar_id: int) -> str:
    return f"dashboard:version:{hogar_id}"


def _inicial() -> int:
    # Empieza en "ahora" (ms), no en 1: si Redis expulsa la clave por falta de memoria, la versión nueva
    # nunca coincide con una antigua cuyos datos sigan en la caché.
    return time.time_ns() // 1_000_000


def version(hogar_id: int) -> int:
    clave = _clave_version(hogar_id)
    cache.add(clave, _inicial(), timeout=None)  # no caduca: es solo un contador
    return cache.get(clave) or _inicial()


def invalidar(hogar_id: int) -> None:
    """O(1): no hay que buscar ni borrar claves; las de versiones anteriores caducan solas."""
    clave = _clave_version(hogar_id)
    cache.add(clave, _inicial(), timeout=None)
    cache.incr(clave)  # atómico en Redis


def clave(hogar_id: int, v: int, mes: date) -> str:
    return f"dashboard:f{FORMATO}:{hogar_id}:v{v}:{mes:%Y-%m}"


def etag(hogar_id: int, v: int, mes: date) -> str:
    return f'"dashboard-f{FORMATO}-{hogar_id}-v{v}-{mes:%Y-%m}"'


def obtener(hogar, mes: date, v: int | None = None) -> tuple[dict, int]:
    """`v`: la versión que ya leyó quien llama (la view, para su ETag); si no, se lee aquí."""
    v = version(hogar.pk) if v is None else v
    datos = cache.get_or_set(clave(hogar.pk, v, mes), lambda: calcular(hogar, mes), DURACION_CACHE)
    return datos, v
```

¿Cómo se invalida "todo lo que hay en *cache* del hogar 3" (todos sus meses) cuando cambia un gasto? Opciones:

| Técnica | Problema |
|---|---|
| Borrar claves por patrón (`dashboard:3:*`) | La API de *cache* de Django no lo permite, y `SCAN` + `DEL` en Redis es lento con muchas claves |
| TTL corto (1 min) | Datos viejos durante un minuto y cálculos repetidos cada minuto aunque nada cambie |
| **Versión en la clave** | Ninguno: invalidar es **un `INCR`**; las claves viejas no se vuelven a leer y caducan solas |

- La clave de los datos incluye la versión (`dashboard:f1:3:v1729…:2026-10`); `invalidar` incrementa la versión y todas las claves antiguas quedan huérfanas al instante.
- `get_or_set` calcula solo si no está en la *cache*.
- **Lo que la versión no cubre: el código.** La versión sube cuando cambian los **datos**; no cuando un despliegue cambia la **forma** de la respuesta (un campo nuevo, como `comparativa` y `ranking` en los ejercicios 1 y 2). Sin más, durante una hora la *cache* serviría un diccionario sin esas claves, y el navegador recibiría `304` con el cuerpo viejo. Por eso `FORMATO` entra en la clave y en el ETag, y se sube a mano en el mismo *commit* que cambia la forma. Es la pregunta de entrevista que sigue a "¿cómo invalidas?".
- **La versión empieza en el instante actual (ms), no en 1**: si Redis expulsa la clave de la versión por falta de memoria (`maxmemory-policy allkeys-lru`), la nueva versión no coincidirá con una antigua cuyos datos sigan guardados.

## 3. Invalidación con *signals*

Todo lo que cambia el *dashboard* ya pasa por `movimientos_cambiados` (módulos 75 y 76): cambios de uno en uno, importaciones, recategorizaciones, deshacer, cambios de presupuestos y el borrado de categorías con movimientos. Solo falta escucharlo, y añadir las categorías (renombrar "Comida" cambia el *dashboard* sin tocar ningún movimiento) y los comercios (`top_comercios` lleva su nombre; se corrige en el admin):

```python
# finanzas/signals.py (extracto)
from . import dashboard  # nuevo import
from .models import Categoria, Comercio, Movimiento, Presupuesto  # + Comercio (el resto, del módulo 76)


@receiver(movimientos_cambiados, dispatch_uid="finanzas_invalidar_dashboard")
def invalidar_dashboard(sender, hogar_id, **kwargs):
    dashboard.invalidar(hogar_id)  # O(1): sube la versión del hogar (módulo 77)


@receiver([post_save, post_delete], sender=Categoria, dispatch_uid="finanzas_categoria_cambiada")
@receiver([post_save, post_delete], sender=Comercio, dispatch_uid="finanzas_comercio_cambiado")
def al_cambiar_categoria(sender, instance, **kwargs):
    # nombre, color o jerarquía cambian el dashboard aunque no cambie ningún movimiento; y el nombre de un comercio
    # (top_comercios), cuando soporte lo corrige en el backoffice (módulo 79)
    hogar_id = instance.hogar_id
    transaction.on_commit(lambda: dashboard.invalidar(hogar_id))
```

Los *signals* se emiten en `on_commit`, así que la invalidación ocurre **después** de que los datos nuevos estén confirmados. Si se invalidara en `post_save`, antes del `COMMIT`:

1. A guarda el gasto y sube la versión a v2 (Redis no espera a la transacción), sin confirmar todavía.
2. B pide el *dashboard*, lee v2, calcula (aún no ve el gasto de A) y guarda el resultado en la clave de v2.
3. A hace `COMMIT`.
4. Todos leen v2: datos viejos hasta el siguiente cambio, o una hora.

Con `on_commit`, el paso 1 ocurre después del 3.

## 4. La *view*: ETag y `304 Not Modified`

```python
# finanzas/api/serializers.py
# ── Dashboard (módulo 77): solo salida; documenta la forma en OpenAPI y formatea Decimal y fechas ──
class CategoriaDashboardSerializer(serializers.Serializer):
    categoria = serializers.IntegerField(allow_null=True)
    nombre = serializers.CharField()
    color = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    porcentaje = serializers.DecimalField(max_digits=5, decimal_places=1)


class DiaDashboardSerializer(serializers.Serializer):
    fecha = serializers.DateField()
    gasto = serializers.DecimalField(max_digits=12, decimal_places=2)
    acumulado = serializers.DecimalField(max_digits=12, decimal_places=2)


class MesDashboardSerializer(serializers.Serializer):
    mes = serializers.DateField(format="%Y-%m")
    gastos = serializers.DecimalField(max_digits=12, decimal_places=2)
    ingresos = serializers.DecimalField(max_digits=12, decimal_places=2)


class ComercioDashboardSerializer(serializers.Serializer):
    comercio = serializers.IntegerField()
    nombre = serializers.CharField()
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    veces = serializers.IntegerField()


class PresupuestoDashboardSerializer(serializers.Serializer):
    categoria = serializers.CharField()
    importe = serializers.DecimalField(max_digits=10, decimal_places=2)
    gastado = serializers.DecimalField(max_digits=12, decimal_places=2)
    porcentaje = serializers.IntegerField()


class DashboardSerializer(serializers.Serializer):
    mes = serializers.DateField(format="%Y-%m")
    gastos = serializers.DecimalField(max_digits=12, decimal_places=2)
    ingresos = serializers.DecimalField(max_digits=12, decimal_places=2)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2)
    num_movimientos = serializers.IntegerField()
    gastos_mes_anterior = serializers.DecimalField(max_digits=12, decimal_places=2)
    variacion = serializers.DecimalField(max_digits=7, decimal_places=1, allow_null=True)
    por_categoria = CategoriaDashboardSerializer(many=True)
    acumulado = DiaDashboardSerializer(many=True)
    evolucion = MesDashboardSerializer(many=True)
    top_comercios = ComercioDashboardSerializer(many=True)
    presupuestos = PresupuestoDashboardSerializer(many=True)
    pendientes_revision = serializers.IntegerField()
```

```python
# finanzas/api/views.py
class DashboardView(HogarDesdeUrlMixin, APIView):
    """Resumen del mes. Cacheado por hogar y versión; responde 304 si el cliente ya tiene la versión actual."""

    permission_classes = [IsAuthenticated, RolEnHogar]  # GET → lector

    @extend_schema(parameters=[MesQuerySerializer], responses={200: DashboardSerializer, 304: None})
    def get(self, request, *args, **kwargs):
        consulta = MesQuerySerializer(data=request.query_params)
        consulta.is_valid(raise_exception=True)
        mes = consulta.validated_data.get("mes") or dashboard.mes_actual(self.hogar)

        # ETag barato: no hace falta calcular nada para saber si el cliente ya lo tiene (módulo 23). La versión se
        # lee UNA vez y se pasa a obtener(): si se invalida entre medias, el ETag sigue siendo el de los datos
        v = dashboard.version(self.hogar.pk)
        etag = dashboard.etag(self.hogar.pk, v, mes)
        cabeceras = {"ETag": etag, "Cache-Control": "private, no-cache"}  # el navegador guarda, pero pregunta
        if etag in request.headers.get("If-None-Match", ""):
            return Response(status=status.HTTP_304_NOT_MODIFIED, headers=cabeceras)

        datos, _ = dashboard.obtener(self.hogar, mes, v)
        return Response(DashboardSerializer(datos).data, headers=cabeceras)
```

```python
# finanzas/api/urls.py
urlpatterns = router.urls + [
    path("hogares/<int:hogar_pk>/dashboard/", views.DashboardView.as_view(), name="dashboard"),
]
```

- **La versión se lee una vez** y se pasa a `obtener()`: si se invalida entre dos lecturas, la respuesta llevaría los datos nuevos con el ETag viejo (inofensivo, pero la siguiente visita pediría todo otra vez), y como `version()` son dos operaciones en Redis (`add` y `get`), leerla dos veces serían cuatro.
- **El ETag sale de la versión, sin calcular nada**: si el cliente manda `If-None-Match` con el ETag actual, se responde `304` sin *body* y sin tocar la *cache* de datos. Solo cuesta la *query* de la membresía (que hay que hacer de todos modos: seguridad primero).
- **`Cache-Control: private, no-cache`**: `private`, porque son datos de un usuario (ningún *proxy* compartido debe guardarlos); `no-cache` no significa "no guardes", sino "guarda, pero **pregunta** antes de usarlo". El navegador añade `If-None-Match` solo: con `fetch` (y por tanto con el `HttpClient` de Angular 22, módulo 51) un `304` llega al código como un `200` con el cuerpo que el navegador tenía guardado.
- **El *serializer* solo da forma** (decimales como texto, meses como `AAAA-MM`) y documenta la respuesta en OpenAPI; los datos ya vienen calculados.
- **`MesQuerySerializer`** (el del módulo 73, el de los presupuestos) valida el parámetro (`?mes=octubre` → `400`), igual que el *body* de una *request*. Y con un rango de años: la evolución retrocede 11 meses, y `?mes=0001-05` llegaría al año 0 (un `ValueError`, un 500).

## 5. Tests

```python
# finanzas/tests/test_dashboard.py
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
from finanzas import dashboard
from finanzas.models import Comercio, Presupuesto

pytestmark = pytest.mark.django_db
OCT = date(2026, 10, 1)


@pytest.fixture
def datos(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    comida = CategoriaFactory(hogar=hogar, nombre="Comida", color="#4caf50")
    fruta = CategoriaFactory(hogar=hogar, nombre="Fruta", padre=comida)
    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
    mercadona = Comercio.objects.create(hogar=hogar, nombre="Mercadona")

    def mov(dia, importe, categoria=None, mes=10, **extra):
        return MovimientoFactory(
            cuenta=cuenta, fecha=date(2026, mes, dia), importe=Decimal(importe), categoria=categoria, **extra
        )

    mov(1, "-10", comida, comercio=mercadona)
    mov(1, "-5", fruta, comercio=mercadona)
    mov(3, "-20", ocio)
    mov(3, "1000.00")
    mov(7, "-2.50", comida, revisado=False)
    mov(5, "-30", ocio, mes=9)
    Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=OCT, importe=Decimal("10"))
    return hogar, roles, comida, ocio


def url(hogar):
    return f"/api/v1/hogares/{hogar.pk}/dashboard/"


def test_calculo_del_mes(datos):
    hogar, _, comida, ocio = datos

    d = dashboard.calcular(hogar, OCT)

    assert (d["gastos"], d["ingresos"], d["balance"]) == (Decimal("37.50"), Decimal("1000.00"), Decimal("962.50"))
    assert d["gastos_mes_anterior"] == Decimal("30.00") and d["variacion"] == Decimal("25.0")
    # la subcategoría Fruta suma en Comida
    assert [(c["nombre"], c["total"]) for c in d["por_categoria"]] == [
        ("Ocio", Decimal("20")),
        ("Comida", Decimal("17.50")),
    ]
    assert [(f["fecha"].day, f["gasto"], f["acumulado"]) for f in d["acumulado"]] == [
        (1, Decimal("15.00"), Decimal("15.00")),
        (3, Decimal("20.00"), Decimal("35.00")),
        (7, Decimal("2.50"), Decimal("37.50")),
    ]
    assert len(d["evolucion"]) == 12 and d["evolucion"][0]["mes"] == date(2025, 11, 1)
    assert d["evolucion"][0]["gastos"] == 0 and d["evolucion"][-2]["gastos"] == Decimal("30.00")
    assert (
        d["top_comercios"][0] | {"nombre": "Mercadona", "total": Decimal("15.00"), "veces": 2} == d["top_comercios"][0]
    )
    assert d["presupuestos"] == [
        {"categoria": "Comida", "importe": Decimal("10.00"), "gastado": Decimal("17.50"), "porcentaje": 175}
    ]
    assert d["pendientes_revision"] == 1


def test_api_permisos_formato_y_validacion(datos, cliente):
    hogar, roles, _, _ = datos
    r = cliente(roles["lector"]).get(url(hogar), {"mes": "2026-10"})
    assert r.status_code == 200
    assert r.data["mes"] == "2026-10" and r.data["gastos"] == "37.50" and r.data["evolucion"][-1]["mes"] == "2026-10"
    assert cliente(roles["ajeno"]).get(url(hogar)).status_code == 404
    assert cliente(roles["lector"]).get(url(hogar), {"mes": "octubre"}).status_code == 400
    assert cliente(roles["lector"]).get(url(hogar), {"mes": "0001-05"}).status_code == 400  # la evolución, al año 0


@pytest.mark.parametrize("zona, esperado", [("Europe/Madrid", "2026-11"), ("America/New_York", "2026-10")])
def test_el_mes_por_defecto_depende_de_la_zona_del_hogar(datos, cliente, time_machine, zona, esperado):
    hogar, roles, _, _ = datos
    hogar.zona_horaria = zona
    hogar.save()
    time_machine.move_to(datetime(2026, 10, 31, 23, 30, tzinfo=ZoneInfo("UTC")))  # en Madrid ya es 1 de noviembre
    assert cliente(roles["lector"]).get(url(hogar)).data["mes"] == esperado


def test_cache_etag_e_invalidacion(datos, cliente, django_assert_num_queries, django_capture_on_commit_callbacks):
    hogar, roles, _, ocio = datos
    c = cliente(roles["miembro"])

    primera = c.get(url(hogar), {"mes": "2026-10"})
    with django_assert_num_queries(1):  # solo la membresía: el resto sale de la caché
        assert c.get(url(hogar), {"mes": "2026-10"}).data == primera.data
    etag = primera.headers["ETag"]
    assert c.get(url(hogar), {"mes": "2026-10"}, HTTP_IF_NONE_MATCH=etag).status_code == 304

    with django_capture_on_commit_callbacks(execute=True):  # un gasto nuevo → movimientos_cambiados → versión nueva
        c.post(
            f"/api/v1/hogares/{hogar.pk}/movimientos/",
            {"fecha": "2026-10-09", "importe": "-12.50", "concepto": "Cine", "cuenta": ocio.hogar.cuentas.first().pk},
        )

    r = c.get(url(hogar), {"mes": "2026-10"}, HTTP_IF_NONE_MATCH=etag)
    assert r.status_code == 200 and r.headers["ETag"] != etag
    assert r.data["gastos"] == "50.00"


def test_renombrar_una_categoria_invalida(datos, cliente, django_capture_on_commit_callbacks):
    hogar, roles, comida, _ = datos
    c = cliente(roles["admin"])
    c.get(url(hogar), {"mes": "2026-10"})
    with django_capture_on_commit_callbacks(execute=True):
        c.patch(f"/api/v1/hogares/{hogar.pk}/categorias/{comida.pk}/", {"nombre": "Alimentación"})
    nombres = [x["nombre"] for x in c.get(url(hogar), {"mes": "2026-10"}).data["por_categoria"]]
    assert "Alimentación" in nombres


def test_borrar_un_presupuesto_invalida(datos, cliente, django_capture_on_commit_callbacks):
    hogar, roles, comida, _ = datos
    c = cliente(roles["admin"])
    assert len(c.get(url(hogar), {"mes": "2026-10"}).data["presupuestos"]) == 1
    presupuesto = Presupuesto.objects.get(hogar=hogar, categoria=comida)
    with django_capture_on_commit_callbacks(execute=True):
        assert c.delete(f"/api/v1/hogares/{hogar.pk}/presupuestos/{presupuesto.pk}/").status_code == 204
    assert c.get(url(hogar), {"mes": "2026-10"}).data["presupuestos"] == []


def test_renombrar_un_comercio_invalida(datos, cliente, django_capture_on_commit_callbacks):
    """top_comercios lleva el nombre: corregirlo (en el admin) no toca ningún movimiento, pero cambia el dashboard."""
    hogar, roles, _, _ = datos
    c = cliente(roles["miembro"])
    c.get(url(hogar), {"mes": "2026-10"})
    with django_capture_on_commit_callbacks(execute=True):
        mercadona = Comercio.objects.get(hogar=hogar, nombre="Mercadona")
        mercadona.nombre = "Mercadona Centro"
        mercadona.save()
    assert c.get(url(hogar), {"mes": "2026-10"}).data["top_comercios"][0]["nombre"] == "Mercadona Centro"


def test_el_etag_es_el_de_los_datos_y_cambia_con_el_formato(datos, cliente, monkeypatch):
    """La versión se lee una vez por petición (el ETag y los datos son de la misma), y FORMATO entra en el ETag:
    tras un despliegue que cambia la forma, el navegador no recibe un 304 con el cuerpo viejo."""
    hogar, roles, _, _ = datos
    c = cliente(roles["miembro"])
    lecturas = []
    original = dashboard.version
    monkeypatch.setattr(dashboard, "version", lambda hogar_id: lecturas.append(hogar_id) or original(hogar_id))
    etag = c.get(url(hogar), {"mes": "2026-10"}).headers["ETag"]
    assert lecturas == [hogar.pk]

    monkeypatch.setattr(dashboard, "FORMATO", dashboard.FORMATO + 1)  # el despliegue que cambia la forma
    r = c.get(url(hogar), {"mes": "2026-10"}, HTTP_IF_NONE_MATCH=etag)
    assert r.status_code == 200 and r.headers["ETag"] != etag
```

```bash
uv run pytest finanzas/tests/test_dashboard.py -q
uv run pytest -q
# todos en verde, 0 failed
```

> 🔎 **Comprobado** con `CaptureQueriesContext`: la primera *request* del mes hace **9 *queries*** (la membresía y 8 del cálculo); la segunda, **1** (la membresía: el resto sale de la *cache*); y un `If-None-Match` correcto responde `304` con esa misma única *query*. Con 10 movimientos o con 100 000 son las mismas 9 *queries*: ninguna depende del número de filas.

## 6. Pruébalo a mano

```bash
curl -si "localhost:8000/api/v1/hogares/1/dashboard/?mes=2026-10" -H "Authorization: Bearer $TOKEN" | grep -i etag
# ETag: "dashboard-f1-1-v1760870000000-2026-10"   (el tuyo será otro: cópialo en la siguiente)

curl -si "localhost:8000/api/v1/hogares/1/dashboard/?mes=2026-10" -H "Authorization: Bearer $TOKEN" \
  -H 'If-None-Match: "dashboard-f1-1-v1760870000000-2026-10"' | head -1
# HTTP/1.1 304 Not Modified
```

Crea un gasto y repite la segunda *request*: `200` con un ETag nuevo.

---

## ✅ Resultado de la fase

Un *dashboard* completo en una *request*, calculado con SQL (*conditional aggregation*, `Coalesce`, *window functions*), con un coste constante de 9 *queries*, en *cache* por versión, invalidado por *signals* en el momento exacto y con revalidación HTTP. En el módulo 81 lo pintaremos con Chart.js dentro de un `@defer`.

## 🏋️ Ejercicio

1. **Comparativa diaria**: añade al acumulado el del mes anterior por número de día (día 1 con día 1…), para pintar dos líneas. Pista: una segunda *query* igual sobre el mes anterior y unir por `fecha.day` en Python (son 31 filas).
2. **Ranking**: usa la *window function* `Rank()` para devolver, por categoría, en qué posición quedó este mes respecto a los 12 anteriores.
3. **Calentar la *cache*** (*cache warming*): tras invalidar, encola (agrupado con `core/agrupar.py`) una *task* que recalcule el mes actual, para que el primer usuario que entre no espere.
4. **Medir**: añade el tiempo de cálculo a los *logs* (módulo 30) y compáralo con y sin el *index* `mov_hogar_cat_fecha`.

<details>
<summary>Solución</summary>

Lo que las soluciones añaden arriba de `finanzas/dashboard.py`:

```python
# finanzas/dashboard.py (añadido)
import calendar
import logging

from django.db.models.functions import Coalesce, Rank, TruncMonth  # + Rank

logger = logging.getLogger(__name__)


def hoy(hogar) -> date:
    """La fecha de hoy en la zona horaria del hogar."""
    return timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria))
```

**1. Comparativa diaria y 2. Ranking** (`finanzas/dashboard.py`):

```python
def comparativa_diaria(hogar, mes: date, acumulado: list[dict]) -> list[dict]:
    """Acumulado de este mes y del anterior, día 1 con día 1: las dos líneas del gráfico.

    `acumulado` es el de este mes (ya calculado); solo hace falta UNA consulta más, la del mes anterior.
    Los días sin gasto repiten el acumulado anterior (la línea no baja a 0) y los días que aún
    no han llegado van a None (la línea se corta en "hoy").
    """
    anterior = mes_anterior(mes)
    este = {f["fecha"].day: -f["acumulado"] for f in acumulado}
    antes = {
        f["fecha"].day: -f["acumulado"] for f in acumulado_diario(Movimiento.objects.del_hogar(hogar).del_mes(anterior))
    }
    dias_este = calendar.monthrange(mes.year, mes.month)[1]
    dias_antes = calendar.monthrange(anterior.year, anterior.month)[1]
    hoy_ = hoy(hogar)
    hasta = hoy_.day if (hoy_.year, hoy_.month) == (mes.year, mes.month) else dias_este
    filas, a, b = [], CERO, CERO
    for dia in range(1, max(dias_este, dias_antes) + 1):
        a, b = este.get(dia, a), antes.get(dia, b)
        filas.append(
            {"dia": dia, "este_mes": a if dia <= hasta else None, "mes_anterior": b if dia <= dias_antes else None}
        )
    return filas


def ranking(hogar, mes: date, meses_atras: int = 12) -> list[dict]:
    """Para cada categoría con gasto este mes: en qué puesto queda frente a los 12 meses anteriores (1 = el que más).

    GROUP BY (categoría principal, mes) y, SOBRE ese resultado, Rank() particionado por categoría.
    La ventana se calcula después de agrupar: por eso puede ordenar por la suma.
    """
    desde = mes
    for _ in range(meses_atras):
        desde = mes_anterior(desde)
    filas = (
        Movimiento.objects.del_hogar(hogar)
        .gastos()
        .filter(fecha__gte=desde, fecha__lt=rango_mes(mes)[1])
        .annotate(principal=Coalesce("categoria__padre", "categoria"), m=TruncMonth("fecha"))
        .values("principal", "m")
        .annotate(total=Sum("importe"))
        .annotate(
            posicion=Window(Rank(), partition_by=F("principal"), order_by=F("total").asc()),  # negativos
            meses=Window(Count("principal"), partition_by=F("principal")),
        )
        .order_by()
    )
    # Filtrar por mes en SQL iría al WHERE, ANTES de la ventana, y cada categoría quedaría sola (puesto 1).
    # Son ≤ 13 filas por categoría: se elige el mes en Python.
    de_este_mes = [f for f in filas if f["m"] == mes and f["principal"]]
    nombres = dict(Categoria.objects.filter(pk__in=[f["principal"] for f in de_este_mes]).values_list("pk", "nombre"))
    return sorted(
        (
            {
                "categoria": f["principal"],
                "nombre": nombres[f["principal"]],
                "posicion": f["posicion"],
                "de": f["meses"],
            }
            for f in de_este_mes
        ),
        key=lambda r: (r["posicion"], r["nombre"]),
    )
```

En `calcular()`, el acumulado se calcula una vez y se reutiliza:

```python
    acumulado = acumulado_diario(del_mes)
    return {
        ...
        "acumulado": [{"fecha": f["fecha"], "gasto": -f["dia"], "acumulado": -f["acumulado"]} for f in acumulado],
        "comparativa": comparativa_diaria(hogar, mes, acumulado),
        "ranking": ranking(hogar, mes),
        ...
    }
```

Y como la respuesta cambia de forma, `FORMATO` sube (§2): lo que hubiera en la *cache* o en el navegador sin `comparativa` ni `ranking` deja de servirse en cuanto se despliega.

```python
FORMATO = 2  # 2: los ejercicios 1 y 2 añaden comparativa y ranking
```

```python
# finanzas/api/serializers.py (y los dos campos en DashboardSerializer)
class ComparativaDiaSerializer(serializers.Serializer):
    dia = serializers.IntegerField()
    este_mes = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    mes_anterior = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)


class RankingSerializer(serializers.Serializer):
    categoria = serializers.IntegerField()
    nombre = serializers.CharField()
    posicion = serializers.IntegerField(help_text="1 = el mes de más gasto en esa categoría")
    de = serializers.IntegerField(help_text="Meses con gasto en esa categoría (hasta 13)")
```

La trampa del ranking está comentada en el código: **filtrar por el mes en el ORM rompe la ventana**. `.filter(m=mes)` va al `WHERE`, que se evalúa **antes** que `Rank()`, así que cada categoría quedaría sola en su partición, siempre en el puesto 1 de 1. Comprobado: con ese filtro, el test da `(1, 1)` en vez de `(2, 13)`. Para filtrar **después** de una ventana hace falta una *subquery* (SQL estándar no tiene `QUALIFY`). Aquí son pocas filas y se filtra en Python.

En el *frontend* (módulo 81), el gráfico de línea pasa a dos series y el ranking a una tarjeta:

```typescript
  /** Dos líneas, día 1 con día 1 (módulo 77, ejercicio 1). `null` corta la línea (días que no han llegado). */
  protected readonly acumulado = computed<ChartData<'line'>>(() => {
    const dias = this.resumen.data()?.comparativa ?? [];
    const numero = (v: string | null) => (v === null ? null : Number(v));
    return {
      labels: dias.map((d) => d.dia),
      datasets: [
        { label: 'Este mes', data: dias.map((d) => numero(d.este_mes)), fill: true, tension: 0.2 },
        {
          label: 'Mes anterior',
          data: dias.map((d) => numero(d.mes_anterior)),
          borderDash: [6, 4],
          tension: 0.2,
        },
      ],
    };
  });
```

```html
    <mat-card class="p-4">
      <h2 class="mb-2 font-medium">Comparado con el último año</h2>
      @for (r of d.ranking; track r.categoria) {
        <div class="flex justify-between border-b py-1 text-sm">
          <span>{{ r.nombre }}</span>
          <span [class.text-gasto]="r.posicion === 1 && r.de > 1">
            @if (r.de === 1) {
              Primer mes con gasto
            } @else {
              {{ r.posicion }}.º mes de más gasto de {{ r.de }}
            }
          </span>
        </div>
      } @empty {
        <p class="text-sm text-texto-suave">Sin gastos este mes.</p>
      }
    </mat-card>
```

> 💡 Con datos reales, a mitad de mes todas las categorías salen "13.º de 13": el mes **aún no ha terminado**. Es correcto, pero poco útil. La mejora natural es comparar "a estas alturas" (hasta el mismo día de cada mes), con la misma consulta y un filtro `fecha__day__lte=hoy.day`.

**3. Calentar la *cache*.**

```python
# finanzas/tasks.py
@shared_task(ignore_result=True)
def calentar_dashboard(hogar_id: int) -> None:
    """Recalcula el mes actual tras una invalidación: el primero que entre ya lo encuentra en caché."""
    from hogares.models import Hogar

    from . import dashboard

    if hogar := Hogar.objects.filter(pk=hogar_id).first():  # puede haberse borrado entretanto
        dashboard.obtener(hogar, dashboard.mes_actual(hogar))

# finanzas/signals.py
@receiver(movimientos_cambiados, dispatch_uid="finanzas_invalidar_dashboard")
def invalidar_dashboard(sender, hogar_id, **kwargs):
    dashboard.invalidar(hogar_id)  # O(1): sube la versión del hogar (módulo 77)
    calentar(hogar_id)


def calentar(hogar_id: int) -> None:
    from .tasks import calentar_dashboard

    # agrupado: una importación de 500 filas o 20 ediciones seguidas → UN recálculo al final de la ventana
    agrupar(f"calentar-dashboard:{hogar_id}", 5, calentar_dashboard, hogar_id)

# y al cambiar una categoría: transaction.on_commit(lambda: (dashboard.invalidar(hogar_id), calentar(hogar_id)))
```

El test usa `clave(hogar_id, v, mes)` (§2) para comprobar que la entrada de la versión **nueva** existe. Solo se calienta el mes actual, que es el que abre casi todo el mundo; calentar los 13 meses multiplicaría el trabajo por un acceso improbable.

**4. Medir.**

```python
def _calcular_midiendo(hogar, mes: date) -> dict:
    inicio = time.perf_counter()
    datos = calcular(hogar, mes)
    ms = (time.perf_counter() - inicio) * 1000
    # en el mensaje para leerlo en consola; en `extra` para filtrar/agregar con LOG_FORMAT=json (módulo 30)
    logger.info(
        "Dashboard %s de %s calculado en %.1f ms",
        f"{mes:%Y-%m}",
        hogar.pk,
        ms,
        extra={"hogar_id": hogar.pk, "mes": f"{mes:%Y-%m}", "duracion_ms": round(ms, 1)},
    )
    return datos


# y obtener() calcula con ella:
    datos = cache.get_or_set(clave(hogar.pk, v, mes), lambda: _calcular_midiendo(hogar, mes), DURACION_CACHE)
```

Medido con `seed --movimientos 50000` (mediana de 15 ejecuciones de `calcular`, 6 presupuestos), con dos formas de escribir "lo gastado en el mes del presupuesto" y quitando y volviendo a crear el *index* con SQL:

| `con_gastado` filtra el mes… | Con `mov_hogar_cat_fecha` | Sin él |
|---|---|---|
| con `TruncMonth("fecha") = mes` | 268 ms | 300 ms |
| con un rango (`fecha >= mes AND fecha < mes + 1 mes`), como en los módulos 72, 73 y 76 | **124 ms** | 135 ms |

El *index* apenas influye; la forma de la consulta, mucho. Con `TruncMonth`, **135 de los 268 ms son de los presupuestos**, y `EXPLAIN ANALYZE` dice por qué:

```text
Index Scan using finanzas_movimiento_hogar_id_c619cebe on finanzas_movimiento "U0" (... rows=1876 loops=6)
  Filter: ((importe < '0'::numeric) AND (date_trunc('month', (fecha)::timestamp with time zone) = finanzas_presupuesto.mes))
  Rows Removed by Filter: 48142
```

`TruncMonth("fecha") = mes` aplica una función a la columna, así que ningún *index* sobre `fecha` sirve: PostgreSQL lee los 50.000 movimientos del hogar **por cada presupuesto**. Con un rango usa `mov_hogar_fecha` y la *subquery* pasa de 161 ms a 9 ms. Por eso el código del proyecto usa el rango desde el módulo 72: la función `MesSiguiente` de `querysets.py` calcula "mes + 1" en SQL, porque dentro de una `Subquery` el mes es una columna y no se puede usar `rango_mes` de Python.

La lección: **antes de añadir un *index*, mide qué *query* es la lenta y mira su plan**. Un *index* no ayuda a una *query* que no puede usarlo. `mov_hogar_cat_fecha` aporta poco aquí (un 8 %) porque las sumas por categoría incluyen sus subcategorías, y ese `OR` le impide filtrar solo por `categoria_id`; se queda por las consultas de **una sola** categoría ordenadas por fecha, sobre todo la de los movimientos sin categoría (`?sin_categoria=true`, `categoria_id IS NULL`, que un *B-tree* también indexa), la lista que se revisa a mano. Es una decisión con fecha de revisión: en producción, `pg_stat_user_indexes` dice cuántas veces se usa (`idx_scan`), y un *index* que no se usa solo cuesta en cada `INSERT`.

Tests (`finanzas/tests/test_dashboard_ejercicios.py`). `time_machine` fija "hoy":

```python
# finanzas/tests/test_dashboard_ejercicios.py
import logging
from datetime import date
from decimal import Decimal

import pytest
from django.core.cache import cache

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from finanzas import dashboard

pytestmark = pytest.mark.django_db
OCTUBRE = date(2026, 10, 1)


@pytest.fixture
def casa(db):
    hogar = HogarFactory()
    return hogar, CuentaFactory(hogar=hogar)


def gasto(cuenta, fecha, importe, categoria=None):
    return MovimientoFactory(cuenta=cuenta, fecha=fecha, importe=Decimal(importe), categoria=categoria)


# ── 1. Comparativa diaria ──
def test_comparativa_dia_a_dia_con_el_mes_anterior(casa, time_machine):
    time_machine.move_to(date(2026, 10, 15))
    hogar, cuenta = casa
    gasto(cuenta, date(2026, 9, 1), "-10")
    gasto(cuenta, date(2026, 9, 10), "-5")
    gasto(cuenta, date(2026, 10, 2), "-3")
    gasto(cuenta, date(2026, 10, 2), "-4")
    gasto(cuenta, date(2026, 10, 5), "-1")

    filas = {f["dia"]: f for f in dashboard.calcular(hogar, OCTUBRE)["comparativa"]}
    assert len(filas) == 31  # octubre manda (septiembre tiene 30)
    assert (filas[1]["este_mes"], filas[1]["mes_anterior"]) == (0, 10)
    assert (filas[2]["este_mes"], filas[9]["mes_anterior"]) == (7, 10)  # sin gasto ese día: se mantiene
    assert (filas[15]["este_mes"], filas[15]["mes_anterior"]) == (8, 15)
    assert filas[16]["este_mes"] is None  # el futuro no se pinta
    assert filas[31]["mes_anterior"] is None  # septiembre no tiene día 31


def test_comparativa_de_un_mes_pasado_llega_hasta_el_final(casa, time_machine):
    time_machine.move_to(date(2026, 10, 15))
    hogar, cuenta = casa
    gasto(cuenta, date(2026, 9, 20), "-10")
    filas = dashboard.calcular(hogar, date(2026, 9, 1))["comparativa"]
    assert len(filas) == 31 and filas[29]["este_mes"] == 10  # día 30: septiembre completo


# ── 2. Ranking con Rank() ──
def test_ranking_frente_a_los_12_meses_anteriores(casa):
    hogar, cuenta = casa
    super_ = CategoriaFactory(hogar=hogar, nombre="Súper")
    fruta = CategoriaFactory(hogar=hogar, nombre="Fruta", padre=super_)
    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
    mes = OCTUBRE
    for i in range(13):  # octubre 2026 (100) y los 12 anteriores, crecientes hacia atrás: 110, 120… 220
        gasto(cuenta, mes.replace(day=10), f"-{100 + i * 10}", super_)
        mes = dashboard.mes_anterior(mes)
    gasto(cuenta, date(2026, 10, 11), "-115", fruta)  # octubre: 100 + 115 = 215 → solo lo supera el 220
    gasto(cuenta, date(2025, 9, 1), "-999", super_)  # hace 13 meses: fuera de la ventana
    gasto(cuenta, date(2026, 10, 3), "-5", ocio)  # primera vez que se gasta en ocio

    r = {f["nombre"]: f for f in dashboard.ranking(hogar, OCTUBRE)}
    assert (r["Súper"]["posicion"], r["Súper"]["de"]) == (2, 13)  # la hija suma en el padre
    assert (r["Ocio"]["posicion"], r["Ocio"]["de"]) == (1, 1)
    assert list(r) == ["Ocio", "Súper"]  # ordenado por puesto


def test_ranking_en_la_api(casa, cliente):
    from conftest import MembresiaFactory

    hogar, cuenta = casa
    m = MembresiaFactory(hogar=hogar, rol="lector")
    gasto(cuenta, date(2026, 10, 3), "-5", CategoriaFactory(hogar=hogar, nombre="Ocio"))
    r = cliente(m.usuario).get(f"/api/v1/hogares/{hogar.pk}/dashboard/", {"mes": "2026-10"})
    assert r.data["ranking"][0]["posicion"] == 1 and len(r.data["comparativa"]) == 31


# ── 3. Calentar la caché ──
def test_tras_un_cambio_el_mes_actual_ya_esta_en_cache(casa, cliente, django_capture_on_commit_callbacks):
    from conftest import MembresiaFactory

    hogar, cuenta = casa
    m = MembresiaFactory(hogar=hogar, rol="miembro")
    hoy = dashboard.hoy(hogar)
    with django_capture_on_commit_callbacks(execute=True):
        cliente(m.usuario).post(
            f"/api/v1/hogares/{hogar.pk}/movimientos/",
            {"fecha": hoy, "importe": "-9.99", "concepto": "Pan", "cuenta": cuenta.pk},
        )
    v = dashboard.version(hogar.pk)
    calentado = cache.get(dashboard.clave(hogar.pk, v, hoy.replace(day=1)))
    assert calentado is not None and calentado["gastos"] == Decimal("9.99")


def test_calentar_se_agrupa(casa, monkeypatch, django_capture_on_commit_callbacks):
    from finanzas import tasks

    hogar, cuenta = casa
    llamadas = []
    monkeypatch.setattr(tasks.calentar_dashboard, "apply_async", lambda args, **kw: llamadas.append(args))
    with django_capture_on_commit_callbacks(execute=True):
        for _ in range(20):
            gasto(cuenta, dashboard.hoy(hogar), "-1")
    assert llamadas == [(hogar.pk,)]  # 20 cambios, un recálculo


# ── 4. Medir ──
def test_el_calculo_queda_en_los_logs(casa, caplog):
    hogar, _ = casa
    with caplog.at_level(logging.INFO, logger="finanzas.dashboard"):
        dashboard.obtener(hogar, OCTUBRE)
        dashboard.obtener(hogar, OCTUBRE)  # de la caché: no se recalcula ni se registra
    registros = [r for r in caplog.records if "calculado en" in r.getMessage()]
    assert len(registros) == 1 and registros[0].duracion_ms > 0 and registros[0].mes == "2026-10"
```

```console
$ uv run pytest finanzas/tests/test_dashboard_ejercicios.py
7 passed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Qué diferencia hay entre `GROUP BY` y una *window function*? ¿Y entre los *frames* `RANGE` y `ROWS`?
2. ¿Cómo invalidas todas las entradas de *cache* de un hogar sin conocer sus claves?
3. ¿Qué significan `private` y `no-cache` en `Cache-Control`? ¿Cuándo devuelve tu API un `304`?
4. ¿Por qué el mes "actual" depende de la *time zone* del hogar?
5. ¿Por qué invalidar en `on_commit` y no en `post_save` directamente?
