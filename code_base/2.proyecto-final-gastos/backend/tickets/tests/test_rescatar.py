"""Los tickets que se quedan en pendiente o procesando sin nadie que los procese (módulo 74).

Un fallo del broker al encolar (on_commit, después del commit) o un mensaje perdido los dejaba ahí para siempre:
volver a subir la foto da "ya se subió" y reprocesar exige revisar o error."""

from datetime import timedelta

import pytest
from django.utils import timezone

from conftest import CuentaFactory
from tickets import services
from tickets.models import Ticket

E = Ticket.Estado
pytestmark = pytest.mark.django_db


def ticket(cuenta, estado, *, hace_minutos, intentos=0):
    t = Ticket.objects.create(
        hogar=cuenta.hogar, cuenta=cuenta, archivo=f"tickets/{estado}-{hace_minutos}-{intentos}.jpg",
        nombre_original="t.jpg", tipo="image/jpeg", huella_archivo=f"{estado}{hace_minutos}{intentos}".ljust(64, "0"),
        estado=estado, intentos=intentos,
    )  # fmt: skip
    Ticket.objects.filter(pk=t.pk).update(actualizado=timezone.now() - timedelta(minutes=hace_minutos))
    return t


def test_se_vuelve_a_encolar_lo_atascado_y_nada_mas(mocker):
    encolar = mocker.patch("tickets.tasks.procesar_ticket.delay")
    cuenta = CuentaFactory()
    olvidado = ticket(cuenta, E.PENDIENTE, hace_minutos=90)  # el broker no respondió al subirlo
    huerfano = ticket(cuenta, E.PROCESANDO, hace_minutos=90, intentos=1)  # el worker murió
    reciente = ticket(cuenta, E.PROCESANDO, hace_minutos=5, intentos=2)  # reintentando: vivo
    terminado = ticket(cuenta, E.REVISAR, hace_minutos=900)

    assert services.rescatar_atascados() == 2
    assert sorted(c.args[0] for c in encolar.call_args_list) == sorted([olvidado.pk, huerfano.pk])
    assert Ticket.objects.get(pk=reciente.pk).estado == E.PROCESANDO
    assert Ticket.objects.get(pk=terminado.pk).estado == E.REVISAR
    assert services.rescatar_atascados() == 0  # el siguiente barrido espera a que la entrega llegue


def test_el_que_tumba_al_worker_una_y_otra_vez_acaba_en_error(mocker):
    """Un poison message: cada entrega mata al worker (y con reject_on_worker_lost vuelve a la cola)."""
    encolar = mocker.patch("tickets.tasks.procesar_ticket.delay")
    venenoso = ticket(CuentaFactory(), E.PROCESANDO, hace_minutos=90, intentos=8)

    services.rescatar_atascados()

    venenoso.refresh_from_db()
    assert venenoso.estado == E.ERROR and "No se ha podido procesar" in venenoso.error
    encolar.assert_not_called()
