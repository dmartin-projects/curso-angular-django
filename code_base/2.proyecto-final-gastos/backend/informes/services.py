from datetime import date

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone, translation
from weasyprint import HTML, URLFetcher

from finanzas import dashboard
from finanzas.models import Movimiento
from hogares.models import Hogar

from .models import InformeMensual
from .signals import informe_generado


def contexto(hogar: Hogar, mes: date) -> dict:
    return {
        "hogar": hogar,
        "resumen": dashboard.calcular(hogar, mes),  # los mismos números que el dashboard (módulo 77)
        "movimientos": (
            Movimiento.objects.del_hogar(hogar)
            .del_mes(mes)
            .con_detalle()
            # {% regroup %} agrupa elementos CONSECUTIVOS: la lista debe venir ordenada por el grupo
            .order_by("categoria__nombre", "categoria_id", "fecha", "id")
        ),
        "generado": timezone.localtime(),
    }


def pdf(hogar: Hogar, mes: date, idioma: str | None = None) -> bytes:
    with translation.override(idioma or settings.LANGUAGE_CODE):
        html = render_to_string("informes/mensual.html", contexto(hogar, mes))
    # Sin red ni disco: el informe no necesita nada de fuera (estilos y gráfico van dentro del HTML), y así una URL
    # que acabara en el HTML o el CSS no podría pedir http://169.254.169.254/… (SSRF) ni leer file:///etc/… del servidor
    return HTML(string=html, url_fetcher=URLFetcher(allowed_protocols={"data"})).write_pdf()


def generar(hogar_id: int, mes: date, *, usuario=None, enviar: bool = True) -> InformeMensual:
    """Genera (o regenera) el PDF del mes. Idempotente: un informe por hogar y mes (restricción única)."""
    hogar = Hogar.objects.get(pk=hogar_id)
    contenido = pdf(hogar, mes)  # fuera de la transacción: puede tardar segundos
    # El archivo se sube ANTES de la transacción: con S3 es red, y dentro tendría el hogar bloqueado mientras tanto.
    # Si algo falla y ningún informe lo referencia (la transacción no se confirmó), se borra: quedaría huérfano
    campo = InformeMensual._meta.get_field("archivo")
    destino = campo.generate_filename(InformeMensual(hogar=hogar, mes=mes), "informe.pdf")
    nuevo = campo.storage.save(destino, ContentFile(contenido))
    try:
        with transaction.atomic():
            # Se bloquea el HOGAR, no el informe: la primera vez el informe no existe, y un SELECT … FOR UPDATE que no
            # encuentra filas no bloquea nada. Dos generaciones a la vez (Beat y un usuario) acabarían las dos en un
            # INSERT, y la segunda, en un IntegrityError por la restricción única. Así, la segunda espera y ve la fila.
            Hogar.objects.select_for_update().filter(pk=hogar_id).exists()
            informe = InformeMensual.objects.filter(hogar=hogar, mes=mes).first()
            anterior = informe.archivo.name if informe else None
            if informe is None:
                informe = InformeMensual(hogar=hogar, mes=mes)
            informe.generado_por = usuario
            informe.tamano = len(contenido)
            informe.archivo.name = nuevo
            # El email: si lo pide alguien, cada vez que lo pide; el automático (sin usuario), solo la primera vez
            enviar = enviar and (usuario is not None or informe.enviado_en is None)
            if enviar:
                informe.enviado_en = timezone.now()
            informe.save()
            if anterior:
                storage = informe.archivo.storage
                transaction.on_commit(lambda: storage.delete(anterior))
            transaction.on_commit(
                lambda: informe_generado.send_robust(sender=InformeMensual, informe=informe, enviar=enviar)
            )
            if enviar:
                transaction.on_commit(lambda: enviar_a_miembros(informe))
    except BaseException:
        # (y no "si salta una excepción": un on_commit que falle llega aquí con el informe ya guardado)
        if not InformeMensual.objects.filter(archivo=nuevo).exists():
            campo.storage.delete(nuevo)
        raise
    return informe


def enviar_a_miembros(informe: InformeMensual) -> None:
    from .tasks import enviar_informe

    for usuario_id in informe.hogar.membresias.filter(usuario__is_active=True).values_list("usuario_id", flat=True):
        enviar_informe.enqueue(informe.pk, usuario_id)
