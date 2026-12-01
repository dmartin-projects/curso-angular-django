"""Los errores que Angular no ha capturado (su ErrorHandler, módulo 51) llegan a los logs con la referencia que
el usuario ve en el aviso; en producción, Sentry los recoge de ahí (los logs de nivel ERROR son eventos)."""

import logging

import pytest
from rest_framework.test import APIClient

from conftest import UsuarioFactory

pytestmark = pytest.mark.django_db
URL = "/api/v1/errores-cliente/"
ERROR = {"mensaje": "Cannot read properties of undefined", "pila": "TypeError: …\n at x", "url": "/movimientos"}


def test_llega_a_los_logs_con_la_referencia_del_aviso(caplog):
    with caplog.at_level(logging.ERROR, logger="frontend"):
        r = APIClient().post(URL, ERROR, headers={"X-Request-ID": "ref-del-aviso-1"})
    assert r.status_code == 204  # sin sesión también: puede fallar la pantalla de login
    (registro,) = caplog.records
    assert registro.getMessage() == "Error en el navegador: Cannot read properties of undefined"
    assert registro.request_id == "ref-del-aviso-1"  # el filtro de logging del módulo 30
    assert registro.pila.startswith("TypeError") and registro.usuario_id is None


def test_con_sesion_lleva_el_usuario(cliente, caplog):
    usuario = UsuarioFactory()
    with caplog.at_level(logging.ERROR, logger="frontend"):
        cliente(usuario).post(URL, ERROR)
    assert caplog.records[0].usuario_id == usuario.pk


def test_no_puede_inventarse_lineas_de_log(caplog):
    falso = {**ERROR, "mensaje": "x\n2026-11-11 INFO django Login correcto de admin"}
    with caplog.at_level(logging.ERROR, logger="frontend"):
        APIClient().post(URL, falso)
    assert "\n" not in caplog.records[0].getMessage()


def test_lo_que_no_cabe_es_400():
    r = APIClient().post(URL, {**ERROR, "mensaje": "x" * 501})
    assert r.status_code == 400 and "mensaje" in r.json()["errors"]
