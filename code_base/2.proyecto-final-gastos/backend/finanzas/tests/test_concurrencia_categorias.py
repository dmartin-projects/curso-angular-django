"""La regla de los dos niveles se comprueba LEYENDO: dos peticiones a la vez la cumplirían cada una con lo que leyó y
dejarían tres niveles entre las dos. Con PostgreSQL de verdad y dos hilos, cada uno con su conexión."""

import threading
import time

import pytest
from django.db import connection
from rest_framework.test import APIClient

from conftest import CategoriaFactory, HogarFactory, MembresiaFactory
from finanzas.api.serializers import CategoriaSerializer
from finanzas.models import Categoria


@pytest.mark.django_db(transaction=True)
def test_dos_cambios_de_padre_a_la_vez_no_dejan_tres_niveles(mocker):
    hogar = HogarFactory()
    usuario = MembresiaFactory(hogar=hogar, rol="miembro").usuario
    x, y, z = (CategoriaFactory(hogar=hogar, nombre=n) for n in ("X", "Y", "Z"))  # las tres, raíces
    dentro, respuestas = threading.Event(), {}
    actualizar = CategoriaSerializer.update

    def actualizar_y_esperar(self, instancia, datos):
        resultado = actualizar(self, instancia, datos)
        if instancia.pk == x.pk:  # A ya ha validado y guardado, pero aún no ha hecho commit
            dentro.set()
            time.sleep(0.5)  # el hueco en el que B, sin bloqueo, leería "Y no tiene hijas"
        return resultado

    mocker.patch.object(CategoriaSerializer, "update", actualizar_y_esperar)

    def mover(nombre, categoria, padre):
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        try:
            r = cliente.patch(f"/api/v1/hogares/{hogar.pk}/categorias/{categoria.pk}/", {"padre": padre.pk})
            respuestas[nombre] = r.status_code
        finally:
            connection.close()

    a = threading.Thread(target=mover, args=("A", x, y))  # X bajo Y
    b = threading.Thread(target=mover, args=("B", y, z))  # Y bajo Z
    a.start()
    assert dentro.wait(5)
    b.start()
    a.join(10)
    b.join(10)

    assert respuestas == {"A": 200, "B": 400}  # B esperó al commit de A, y ya vio a X debajo de Y
    padres = dict(Categoria.objects.filter(hogar=hogar).values_list("nombre", "padre__nombre"))
    assert padres == {"X": "Y", "Y": None, "Z": None}
