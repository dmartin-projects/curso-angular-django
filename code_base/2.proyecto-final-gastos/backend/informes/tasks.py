import logging
from datetime import date
from email.headerregistry import Address
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.tasks import task
from django.template.loader import render_to_string
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from core.emails import enviar_con_reintentos
from finanzas import dashboard
from finanzas.models import Movimiento
from hogares.models import Hogar

from . import services
from .models import InformeMensual

logger = logging.getLogger(__name__)


HORA_INFORMES = 7  # la hora DEL HOGAR a la que sale el informe del mes anterior


def mes_a_informar(ahora_local) -> date | None:
    """El mes cuyo informe toca en esa zona: el anterior, si allí es día 1 y ya son las 7:00. Si no, None."""
    if ahora_local.day != 1 or ahora_local.hour < HORA_INFORMES:
        return None
    return dashboard.mes_anterior(ahora_local.date())


@shared_task(ignore_result=True)
def generar_informes_mensuales() -> int:
    """Coordinadora, CADA HORA (Celery Beat): en cada zona horaria donde ya son las 7:00 del día 1, encola UNA
    tarea por hogar que aún no tenga su informe (módulo 26). Durante el resto del día 1 recoge los que una
    hora caída se dejara. Relanzarla no duplica nada: el `exclude` salta los hechos, la reserva los que esperan
    en la cola y `enviado_en` que el email salga dos veces."""
    ahora, total = timezone.now(), 0
    for zona in Hogar.objects.order_by().values_list("zona_horaria", flat=True).distinct():
        if (mes := mes_a_informar(ahora.astimezone(ZoneInfo(zona)))) is None:
            continue
        con_movimientos = Movimiento.objects.del_mes(mes).values("hogar_id").distinct()
        pendientes = (
            Hogar.objects.filter(zona_horaria=zona, pk__in=con_movimientos)
            .exclude(informes__mes=mes)
            .values_list("pk", flat=True)
        )
        encolados = 0
        for hogar_id in pendientes:
            # El exclude solo ve los informes YA generados: relanzada dentro de la misma hora (Beat que se reinicia),
            # volvería a encolar todos los que siguen en la cola. La reserva lo evita; el email, de todas formas,
            # sale una sola vez (enviado_en). Caduca antes de la siguiente hora, que recoge los que fallaron.
            if cache.add(f"informes:reservado:{hogar_id}:{mes:%Y-%m}", 1, timeout=50 * 60):
                generar_informe.delay(hogar_id, mes.isoformat())
                encolados += 1
        logger.info("Informes de %s encolados en %s: %s", f"{mes:%Y-%m}", zona, encolados)
        total += encolados
    return total


@shared_task(acks_late=True, autoretry_for=(OSError,), retry_backoff=60, max_retries=3)
def generar_informe(hogar_id: int, mes: str, usuario_id: int | None = None, enviar: bool = True) -> int:
    usuario = get_user_model().objects.filter(pk=usuario_id).first() if usuario_id else None
    return services.generar(hogar_id, date.fromisoformat(mes), usuario=usuario, enviar=enviar).pk


@task(queue_name="emails")  # django.tasks: un email por destinatario (y sus reintentos, core/emails.py)
def enviar_informe(informe_id: int, usuario_id: int) -> None:
    informe = InformeMensual.objects.select_related("hogar").get(pk=informe_id)
    usuario = get_user_model().objects.get(pk=usuario_id)
    with translation.override(usuario.idioma):
        contexto = {
            "usuario": usuario,
            "informe": informe,
            "resumen": dashboard.calcular(informe.hogar, informe.mes),
            "enlace": f"/hogares/{informe.hogar_id}/informes",
            "frontend_url": settings.FRONTEND_URL,
        }
        mensaje = EmailMultiAlternatives(
            subject=_("Tu informe de %(mes)s · %(hogar)s")
            % {"mes": f"{informe.mes:%m/%Y}", "hogar": informe.hogar.nombre},
            body=render_to_string("informes/email_informe.txt", contexto),
            to=[Address(display_name=usuario.get_full_name(), addr_spec=usuario.email)],  # módulo 22
        )
        mensaje.attach_alternative(render_to_string("informes/email_informe.html", contexto), "text/html")
    with informe.archivo.open("rb") as f:
        mensaje.attach(f"gastos-{informe.mes:%Y-%m}.pdf", f.read(), "application/pdf")
    enviar_con_reintentos(mensaje.send)
