import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def agrupar(clave: str, segundos: int, tarea, *args) -> bool:
    """*Throttle* entre procesos, con ejecución al final de la ventana (*trailing*): encola `tarea` dentro de
    `segundos`, salvo que ya haya una pendiente.

    Borrar 500 movimientos emite 500 post_delete; sin agrupar serían 500 tareas idénticas.
    `cache.add` solo escribe si la clave no existe y es atómico en Redis: el primero gana y el resto
    se descarta. Como la tarea se ejecuta al final de la ventana, ve también los cambios de los demás.
    No es un *debounce* (`debounceTime`, módulo 46): ese reinicia la espera con cada evento, y una importación de
    20 000 filas podría no disparar hasta el final. Aquí la ventana la fija el primer evento.
    """
    if not settings.AGRUPAR_TAREAS:  # E2E (Celery "eager"): ver config/settings/e2e.py
        tarea.apply_async(args)
        return True
    try:
        if not cache.add(f"agrupar:{clave}", 1, timeout=segundos):
            return False
    except Exception:  # Redis caído: el aviso se pierde (es un refresco), la operación que avisa no
        logger.exception("No se pudo agrupar %s", clave)
        return False
    try:
        tarea.apply_async(args, countdown=segundos)
    except Exception:  # el broker no responde: sin borrar la clave, la ventana descartaría los demás avisos
        logger.exception("No se pudo encolar %s", clave)
        cache.delete(f"agrupar:{clave}")
        return False
    return True
