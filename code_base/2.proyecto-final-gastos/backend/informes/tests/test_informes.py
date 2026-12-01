from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pypdfium2 as pdfium
import pytest
from django.conf import settings
from django.core import mail

from config.celery import app
from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from informes import services
from informes.models import InformeMensual
from informes.tasks import generar_informes_mensuales
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db
OCT = date(2026, 10, 1)


def texto_pdf(contenido: bytes) -> str:
    pdf = pdfium.PdfDocument(contenido)
    try:
        return "\n".join(p.get_textpage().get_text_range() for p in pdf)
    finally:
        pdf.close()


@pytest.fixture
def hogar_con_datos(hogar_con_roles):
    hogar, roles = hogar_con_roles
    hogar.nombre = "Piso Ruzafa"
    hogar.save()
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    MovimientoFactory(
        cuenta=cuenta, fecha=date(2026, 10, 2), importe=Decimal("-1234.50"), concepto="Muebles", categoria=comida
    )
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 5), importe=Decimal("-20"), concepto="Cine")
    MovimientoFactory(cuenta=cuenta, fecha=date(2026, 10, 1), importe=Decimal("2000"), concepto="Nómina")
    return hogar, roles


def test_el_pdf_lleva_el_resumen_y_los_movimientos_agrupados(hogar_con_datos):
    hogar, _ = hogar_con_datos

    contenido = services.pdf(hogar, OCT, idioma="es")

    assert contenido.startswith(b"%PDF-")
    texto = texto_pdf(contenido)
    assert "Informe mensual" in texto and "Octubre 2026" in texto
    assert "Piso Ruzafa · Octubre 2026" in texto  # la cabecera de página (string-set)
    assert "1\xa0254,50 €" in texto  # gastos, con el formato español (separador de miles: espacio duro)
    assert "Muebles" in texto and "Sin categoría" in texto and "Página 1 / 1" in texto


def test_generar_guarda_notifica_y_envia_por_email(hogar_con_datos, django_capture_on_commit_callbacks, monkeypatch):
    hogar, roles = hogar_con_datos
    eventos = []
    monkeypatch.setattr("notificaciones.receivers.emitir_a_hogar", lambda *a: eventos.append(a))

    with django_capture_on_commit_callbacks(execute=True):
        informe = services.generar(hogar.pk, OCT)

    assert eventos == [(hogar.pk, "informes_cambiados", {"id": informe.pk})]  # la lista se refresca sola

    assert informe.tamano > 1000 and informe.archivo.name.startswith(f"informes/{hogar.pk}/2026-10-")
    assert Notificacion.objects.filter(tipo="informe_listo").count() == 3  # admin, miembro y lector
    assert len(mail.outbox) == 3
    correo = mail.outbox[0]
    assert correo.subject == "Tu informe de 10/2026 · Piso Ruzafa"
    assert correo.attachments[0][0] == "gastos-2026-10.pdf" and correo.attachments[0][2] == "application/pdf"
    assert "Ver en la app" in correo.alternatives[0][0] and "1\xa0254,50 €" in correo.body


def test_regenerar_reemplaza_el_archivo(hogar_con_datos, django_capture_on_commit_callbacks):
    hogar, _ = hogar_con_datos
    with django_capture_on_commit_callbacks(execute=True):
        primero = services.generar(hogar.pk, OCT, enviar=False)
    viejo = primero.archivo.name
    with django_capture_on_commit_callbacks(execute=True):
        segundo = services.generar(hogar.pk, OCT, enviar=False)

    assert segundo.pk == primero.pk and segundo.archivo.name != viejo
    assert not segundo.archivo.storage.exists(viejo)
    assert len(mail.outbox) == 0


def test_la_tarea_de_beat_genera_el_mes_anterior_una_sola_vez(hogar_con_datos, time_machine):
    hogar, _ = hogar_con_datos
    HogarFactory()  # sin movimientos en octubre: no recibe informe
    time_machine.move_to(datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))

    assert generar_informes_mensuales() == 1
    assert InformeMensual.objects.get().mes == OCT
    assert generar_informes_mensuales() == 0  # relanzarla no duplica nada


def test_el_informe_automatico_se_manda_una_vez_y_el_que_pide_alguien_cada_vez(
    hogar_con_datos, django_capture_on_commit_callbacks
):
    """La coordinadora relanzada o una tarea que se vuelve a entregar (acks_late) generan el informe otra vez, pero el
    email no sale dos veces (enviado_en). Si un miembro pide que se mande, se manda."""
    hogar, roles = hogar_con_datos
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)  # Beat
        services.generar(hogar.pk, OCT)  # Beat, otra vez
    assert len(mail.outbox) == 3  # uno por miembro, una vez
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT, usuario=roles["admin"], enviar=True)
    assert len(mail.outbox) == 6


def test_relanzar_la_coordinadora_no_vuelve_a_encolar_lo_que_espera(hogar_con_datos, time_machine, mocker):
    """El exclude solo ve los informes YA generados; los que siguen en la cola los salta la reserva."""
    from informes import tasks

    encolar = mocker.patch.object(tasks.generar_informe, "delay")
    time_machine.move_to(datetime(2026, 11, 1, 7, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    assert generar_informes_mensuales() == 1
    assert generar_informes_mensuales() == 0  # ninguno se ha generado todavía: siguen en la cola
    assert encolar.call_count == 1
    time_machine.move_to(datetime(2026, 11, 1, 8, 0, tzinfo=ZoneInfo("Europe/Madrid")))
    assert generar_informes_mensuales() == 1  # una hora después, si sigue sin informe, se vuelve a intentar


@pytest.mark.django_db(transaction=True)
def test_dos_generaciones_a_la_vez_la_primera_vez_no_chocan(hogar_con_datos, mocker):
    """El SELECT … FOR UPDATE del informe no bloquea nada cuando aún no existe: se bloquea el hogar."""
    import threading

    from django.db import connection

    hogar, _ = hogar_con_datos
    mocker.patch.object(services, "pdf", return_value=b"%PDF-1.7 informe")
    errores, barrera = [], threading.Barrier(2)

    def generar():
        try:
            barrera.wait()
            services.generar(hogar.pk, OCT, enviar=False)
        except Exception as e:  # noqa: BLE001  (se comprueba abajo)
            errores.append(e)
        finally:
            connection.close()

    hilos = [threading.Thread(target=generar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert errores == [] and InformeMensual.objects.filter(hogar=hogar, mes=OCT).count() == 1


def hogar_en(zona: str, mes: date) -> HogarFactory:
    hogar = HogarFactory(zona_horaria=zona)
    MovimientoFactory(cuenta=CuentaFactory(hogar=hogar), fecha=mes.replace(day=10))
    return hogar


A, M, L = "Pacific/Auckland", "Europe/Madrid", "America/Los_Angeles"


@pytest.mark.parametrize(
    "ahora_utc, esperados",
    [
        (datetime(2026, 10, 31, 17, 0), set()),  # Auckland: 1 nov 06:00 (UTC+13) → aún no
        (datetime(2026, 10, 31, 18, 0), {A}),  # Auckland: 1 nov 07:00
        (datetime(2026, 11, 1, 5, 0), {A}),  # Madrid: 06:00 → aún no; Auckland sigue en su día 1
        (datetime(2026, 11, 1, 6, 0), {A, M}),  # Madrid: 07:00 (UTC+1 en noviembre)
        (datetime(2026, 11, 1, 11, 0), {M}),  # Auckland: ya es día 2
        (datetime(2026, 11, 1, 15, 0), {M, L}),  # Los Ángeles: 07:00 (UTC−8)
    ],
)
def test_cada_zona_a_sus_7_del_dia_1(time_machine, ahora_utc, esperados):
    # Con la hora de Madrid para todos, Los Ángeles recibiría su octubre antes de que acabara (allí, 31 a las 22:00)
    for zona in (A, M, L):
        hogar_en(zona, OCT)
    time_machine.move_to(ahora_utc.replace(tzinfo=ZoneInfo("UTC")))
    generar_informes_mensuales()
    assert set(InformeMensual.objects.values_list("hogar__zona_horaria", flat=True)) == esperados
    assert all(i.mes == OCT for i in InformeMensual.objects.all())


def test_las_tareas_programadas_existen():
    """Un error tipográfico en CELERY_BEAT_SCHEDULE solo se notaría cuando le tocara ejecutarse…"""
    app.loader.import_default_modules()  # autodiscover_tasks es perezoso: importa los tasks.py como el worker
    for entrada in settings.CELERY_BEAT_SCHEDULE.values():
        assert entrada["task"] in app.tasks


def test_api_generar_listar_y_descargar(hogar_con_datos, cliente, django_capture_on_commit_callbacks):
    hogar, roles = hogar_con_datos
    base = f"/api/v1/hogares/{hogar.pk}/informes/"

    assert cliente(roles["lector"]).post(base, {"mes": "2026-10"}).status_code == 403
    assert cliente(roles["miembro"]).post(base, {"mes": "2999-01"}).status_code == 400
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["miembro"]).post(base, {"mes": "2026-10"})
    assert r.status_code == 202 and r.data == {"mes": "2026-10", "estado": "generando"}
    assert r["Location"] == f"http://testserver{base}2026-10/" and r["Retry-After"] == "2"  # dónde y cuándo mirar
    assert len(mail.outbox) == 0  # bajo demanda no se envía salvo que se pida

    lector = cliente(roles["lector"])
    assert [i["mes"] for i in lector.get(base).data] == ["2026-10"]
    assert lector.get(base + "2026-10/").data["automatico"] is False
    r = lector.get(base + "2026-10/pdf/")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert r["Content-Disposition"] == 'attachment; filename="gastos-Piso Ruzafa-2026-10.pdf"'
    assert b"".join(r.streaming_content).startswith(b"%PDF-")
    assert lector.get(base + "2026-09/pdf/").status_code == 404
    assert lector.get(base + "2026-13/pdf/").status_code == 404
    assert cliente(roles["ajeno"]).get(base).status_code == 404


def test_el_pdf_no_pide_nada_fuera_ni_al_disco(hogar_con_datos, monkeypatch):
    """Una URL que acabara en el HTML o el CSS no sale del servidor (SSRF) ni lee sus archivos: solo data:."""
    import urllib.request

    hogar, _ = hogar_con_datos
    pedidas = []
    abrir = urllib.request.OpenerDirector.open

    def registrar(self, peticion, *args, **kwargs):
        url = getattr(peticion, "full_url", peticion)
        if not url.startswith("data:"):
            pedidas.append(url)
        return abrir(self, peticion, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", registrar)
    html = (
        '<link rel="stylesheet" href="http://169.254.169.254/latest/meta-data/x.css">'
        '<img src="file:///etc/hostname"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'
    )
    monkeypatch.setattr(services, "render_to_string", lambda *a, **k: html)

    assert services.pdf(hogar, OCT).startswith(b"%PDF-")
    assert pedidas == []


def test_si_la_transaccion_falla_el_pdf_ya_subido_se_borra(hogar_con_datos, mocker):
    """El archivo se sube antes de la transacción (con S3 es red); si esta no se confirma, no queda huérfano."""
    hogar, _ = hogar_con_datos
    storage = InformeMensual._meta.get_field("archivo").storage
    subida = mocker.spy(storage, "save")
    mocker.patch.object(InformeMensual, "save", side_effect=RuntimeError("la base de datos se cae"))

    with pytest.raises(RuntimeError):
        services.generar(hogar.pk, OCT, enviar=False)

    assert subida.call_count == 1 and not storage.exists(subida.spy_return)


def test_api_enviar_solo_admin_y_con_limite(hogar_con_datos, cliente, monkeypatch):
    """Cada generación es un PDF en el worker; con enviar, un email con adjunto a cada miembro."""
    from django.core.cache import cache
    from rest_framework.throttling import ScopedRateThrottle

    hogar, roles = hogar_con_datos
    base = f"/api/v1/hogares/{hogar.pk}/informes/"
    encolados = []
    monkeypatch.setattr("informes.api.views.generar_informe.delay", lambda *a: encolados.append(a))
    assert cliente(roles["miembro"]).post(base, {"mes": "2026-10", "enviar": True}).status_code == 403
    assert cliente(roles["admin"]).post(base, {"mes": "2026-10", "enviar": True}).status_code == 202

    cache.clear()
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "informes": "2/hour"}
    )
    codigos = [cliente(roles["miembro"]).post(base, {"mes": "2026-10"}).status_code for _ in range(3)]
    assert codigos == [202, 202, 429] and len(encolados) == 3


def test_el_html_lleva_el_idioma_de_quien_lo_lee(hogar_con_datos, django_capture_on_commit_callbacks):
    """LANGUAGE_CODE no está en el contexto de un template (no hay context processor de i18n): el lang sale de
    get_current_language, el idioma activo al renderizar."""
    from django.template.loader import render_to_string
    from django.utils import translation

    hogar, roles = hogar_con_datos
    roles["admin"].idioma = "en"
    roles["admin"].save(update_fields=["idioma"])
    with django_capture_on_commit_callbacks(execute=True):
        services.generar(hogar.pk, OCT)

    def html_de(usuario):
        return next(c.alternatives[0][0] for c in mail.outbox if c.to[0].addr_spec == usuario.email)

    assert '<html lang="en">' in html_de(roles["admin"])
    assert '<html lang="es">' in html_de(roles["miembro"])

    with translation.override("en"):
        assert '<html lang="en">' in render_to_string("informes/mensual.html", services.contexto(hogar, OCT))
