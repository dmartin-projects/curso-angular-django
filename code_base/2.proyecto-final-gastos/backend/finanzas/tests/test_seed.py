"""Módulo 72: el seed de desarrollo."""

from datetime import date

import pytest
import time_machine
from django.core.management import CommandError, call_command

from finanzas.models import Movimiento

pytestmark = pytest.mark.django_db


@time_machine.travel("2026-03-01 10:00", tick=False)
def test_una_nomina_por_mes_aunque_se_ejecute_el_dia_1():
    """Con "30 días por mes", desde el 1 de marzo saldrían enero y dos veces diciembre, y faltaría febrero."""
    call_command("seed", movimientos=0, forzar=True, stdout=None)
    meses = sorted(Movimiento.objects.filter(concepto="NOMINA").values_list("fecha", flat=True))
    assert meses[-1] == date(2026, 2, 28) and meses[0] == date(2024, 10, 28)
    assert len({(f.year, f.month) for f in meses}) == len(meses) == 17


def test_sin_debug_no_se_ejecuta_a_menos_que_se_fuerce(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="solo con DEBUG, o --forzar"):
        call_command("seed", movimientos=0, stdout=None)
    assert not Movimiento.objects.exists()
