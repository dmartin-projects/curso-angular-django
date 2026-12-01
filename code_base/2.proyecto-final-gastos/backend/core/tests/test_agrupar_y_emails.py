"""Lo que avisa no rompe lo avisado: agrupar con Redis o el broker caídos, las signals con send_robust y los emails
con reintentos (módulos 76 y 78)."""

import smtplib

import pytest
from django.core.cache import cache

from core.agrupar import agrupar
from core.emails import enviar_con_reintentos


class Tarea:
    def __init__(self, falla=False):
        self.falla, self.llamadas = falla, 0

    def apply_async(self, args, countdown=None):
        self.llamadas += 1
        if self.falla:
            raise ConnectionRefusedError("el broker no responde")


@pytest.fixture
def agrupando(settings):
    settings.AGRUPAR_TAREAS = True


def test_con_el_broker_caido_no_lanza_y_no_se_queda_la_ventana(agrupando):
    assert agrupar("x", 5, Tarea(falla=True), 1) is False
    tarea = Tarea()
    assert agrupar("x", 5, tarea, 1) is True and tarea.llamadas == 1  # la clave se borró: el siguiente, encola


def test_con_redis_caido_no_lanza(agrupando, mocker):
    mocker.patch.object(cache, "add", side_effect=ConnectionError("Redis no responde"))
    assert agrupar("x", 5, Tarea(), 1) is False


def test_un_receiver_que_falla_no_convierte_el_movimiento_en_un_500(
    hogar_con_roles, cliente, mocker, django_capture_on_commit_callbacks
):
    """movimientos_cambiados se envía con send_robust: si un receiver falla (aquí, el del dashboard), la API responde
    y los demás receivers (el aviso al WebSocket) se ejecutan igual. Con send(): un 500 con el movimiento guardado."""
    from conftest import CuentaFactory

    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    mocker.patch("finanzas.dashboard.invalidar", side_effect=ConnectionError("Redis no responde"))
    aviso = mocker.patch("notificaciones.receivers.agrupar")
    with django_capture_on_commit_callbacks(execute=True):
        r = cliente(roles["admin"]).post(
            f"/api/v1/hogares/{hogar.pk}/movimientos/",
            {"fecha": "2026-10-09", "importe": "-12.50", "concepto": "Cine", "cuenta": cuenta.pk},
        )
    assert r.status_code == 201 and aviso.called


def test_el_email_se_reintenta_y_al_final_falla(mocker):
    mocker.patch("core.emails.time.sleep")
    intentos = []

    def enviar():
        intentos.append(1)
        if len(intentos) < 3:
            raise smtplib.SMTPServerDisconnected("se ha cortado")
        return 1

    assert enviar_con_reintentos(enviar) == 1 and len(intentos) == 3
    with pytest.raises(smtplib.SMTPServerDisconnected):
        enviar_con_reintentos(lambda: (_ for _ in ()).throw(smtplib.SMTPServerDisconnected("caído")))
