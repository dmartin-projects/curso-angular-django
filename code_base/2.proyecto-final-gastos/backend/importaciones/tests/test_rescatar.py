"""Las importaciones que se quedan en pendiente, analizando o importando sin nadie (módulo 75)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from conftest import CuentaFactory
from importaciones import services
from importaciones.models import FilaImportacion, Importacion

E = Importacion.Estado
pytestmark = pytest.mark.django_db


def importacion(cuenta, estado, *, hace_minutos, creada_hace_horas=1):
    imp = Importacion.objects.create(
        hogar=cuenta.hogar, cuenta=cuenta, archivo=f"importaciones/{estado}-{hace_minutos}.csv",
        nombre_original="e.csv", formato="csv", huella_archivo=f"{estado}{hace_minutos}{creada_hace_horas}".ljust(64, "0"),
        estado=estado,
    )  # fmt: skip
    ahora = timezone.now()
    Importacion.objects.filter(pk=imp.pk).update(
        actualizado=ahora - timedelta(minutes=hace_minutos), creado=ahora - timedelta(hours=creada_hace_horas)
    )
    return imp


def fila(imp, numero, accion):
    return FilaImportacion.objects.create(
        importacion=imp, numero=numero, fecha=date(2026, 10, numero), concepto=f"Fila {numero}",
        importe=Decimal("-1"), huella=f"{imp.pk}-{numero}".ljust(64, "0"), accion=accion,
    )  # fmt: skip


def test_se_relanza_cada_una_desde_donde_se_quedo(mocker):
    analizar = mocker.patch("importaciones.tasks.analizar_importacion.delay")
    lanzar = mocker.patch("importaciones.tasks.lanzar_importacion")
    cuenta = CuentaFactory()
    olvidada = importacion(cuenta, E.PENDIENTE, hace_minutos=90)  # el broker no respondió al subirla
    a_medias = importacion(cuenta, E.ANALIZANDO, hace_minutos=90)  # el worker murió analizando
    importando = importacion(cuenta, E.IMPORTANDO, hace_minutos=90)  # se perdió el cierre del chord
    pendiente = fila(importando, 1, FilaImportacion.Accion.CREAR)
    fila(importando, 2, FilaImportacion.Accion.DUPLICADA)
    viva = importacion(cuenta, E.IMPORTANDO, hace_minutos=5)

    assert services.rescatar_atascados() == 3
    assert sorted(c.args[0] for c in analizar.call_args_list) == sorted([olvidada.pk, a_medias.pk])
    assert Importacion.objects.get(pk=a_medias.pk).estado == E.PENDIENTE  # para que analizar la pueda reclamar
    lanzar.assert_called_once_with(importando.pk, [pendiente.pk])  # solo lo que falta, sin las duplicadas
    assert Importacion.objects.get(pk=viva.pk).estado == E.IMPORTANDO


def test_pasadas_unas_horas_va_a_error(mocker):
    mocker.patch("importaciones.tasks.analizar_importacion.delay")
    vieja = importacion(CuentaFactory(), E.ANALIZANDO, hace_minutos=90, creada_hace_horas=7)

    services.rescatar_atascados()

    vieja.refresh_from_db()
    assert vieja.estado == E.ERROR and "se interrumpió" in vieja.error
