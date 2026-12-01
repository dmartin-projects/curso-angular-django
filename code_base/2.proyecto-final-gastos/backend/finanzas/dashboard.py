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
