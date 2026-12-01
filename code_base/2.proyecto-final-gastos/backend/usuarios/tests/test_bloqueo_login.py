"""Bloqueo por intentos fallidos de login (django-axes, módulo 29): por email e IP, 15 minutos."""

from datetime import timedelta

import pytest
from axes.models import AccessAttempt
from django.utils import timezone
from rest_framework.test import APIClient

from conftest import UsuarioFactory

pytestmark = pytest.mark.django_db
LOGIN = "/api/v1/auth/login/"


@pytest.fixture(autouse=True)
def sin_throttle(mocker):
    # el throttle "login" (5/min por IP) cortaría antes: aquí se prueba el bloqueo de la cuenta
    mocker.patch("rest_framework.throttling.ScopedRateThrottle.allow_request", return_value=True)


@pytest.fixture
def ana():
    return UsuarioFactory(email="ana@example.com")  # contraseña: clave-segura-123


def entrar(password, email="ana@example.com", ip="203.0.113.7", **extra):
    return APIClient().post(LOGIN, {"email": email, "password": password}, REMOTE_ADDR=ip, **extra)


def test_cinco_fallos_bloquean_incluso_con_la_contrasena_buena(ana):
    for _ in range(4):
        assert entrar("mal").status_code == 401
    assert entrar("mal").status_code == 429  # el quinto ya responde el bloqueo
    r = entrar("clave-segura-123")
    assert r.status_code == 429 and r["Retry-After"] == "900"
    assert r.json()["type"] == "cuenta_bloqueada" and "Demasiados intentos" in r.json()["title"]
    assert "refresh" not in r.cookies  # bloqueado: ni access ni cookie


def test_el_bloqueo_es_por_email_e_ip(ana):
    for _ in range(5):
        entrar("mal")
    # desde otra IP, Ana entra: nadie puede bloquear su cuenta desde fuera (denegación de servicio)
    assert entrar("clave-segura-123", ip="198.51.100.4").status_code == 200


def test_mayusculas_y_minusculas_son_la_misma_cuenta(ana):
    for email in ("ana@example.com", "ANA@example.com", "Ana@Example.com", "ana@EXAMPLE.com", "AnA@example.com"):
        entrar("mal", email=email)
    assert entrar("clave-segura-123").status_code == 429


def test_entrar_bien_pone_el_contador_a_cero(ana):
    for _ in range(4):
        entrar("mal")
    assert entrar("clave-segura-123").status_code == 200
    assert not AccessAttempt.objects.exists()


def test_pasado_el_bloqueo_se_puede_volver_a_entrar(ana):
    for _ in range(5):
        entrar("mal")
    AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
    assert entrar("clave-segura-123").status_code == 200


def test_detras_del_proxy_cuenta_la_ip_real(ana, settings):
    settings.IP_NUM_PROXIES = 1
    for i in range(5):  # cada uno con una X-Forwarded-For falsa a la izquierda: no le sirve
        entrar("mal", ip="10.0.0.2", HTTP_X_FORWARDED_FOR=f"1.1.1.{i}, 203.0.113.7")
    r = entrar("clave-segura-123", ip="10.0.0.2", HTTP_X_FORWARDED_FOR="203.0.113.7")
    assert r.status_code == 429
