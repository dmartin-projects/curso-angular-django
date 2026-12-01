"""Escrituras de movimientos que aguantan reintentos (Idempotency-Key) y ediciones a la vez (If-Match), como en
la Parte C del módulo 39."""

from datetime import timedelta

import pytest
from django.utils import timezone

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory, UsuarioFactory
from core.models import ClaveIdempotencia
from core.tasks import purgar_claves_idempotencia
from finanzas.models import Movimiento

pytestmark = pytest.mark.django_db


@pytest.fixture
def casa(hogar_con_roles, cliente):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    return hogar, cuenta, cliente(roles["miembro"]), cliente(roles["admin"])


def lista(hogar):
    return f"/api/v1/hogares/{hogar.pk}/movimientos/"


def detalle(mov):
    return f"/api/v1/hogares/{mov.hogar_id}/movimientos/{mov.pk}/"


def gasto(cuenta, concepto="Pan"):
    return {"fecha": "2026-10-01", "importe": "-2.40", "concepto": concepto, "cuenta": cuenta.pk}


# ── Idempotency-Key ──
def test_reintentar_el_alta_con_la_misma_clave_no_duplica_el_gasto(casa):
    hogar, cuenta, ana, _ = casa
    primera = ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"})
    repetida = ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"})
    assert primera.status_code == repetida.status_code == 201
    assert repetida.json() == primera.json() and repetida["Idempotent-Replayed"] == "true"
    assert Movimiento.objects.count() == 1
    # sin la clave, el reintento crea otro: dos gastos de pan donde hubo uno
    assert ana.post(lista(hogar), gasto(cuenta)).status_code == 201
    assert Movimiento.objects.count() == 2


def test_la_misma_clave_con_otro_cuerpo_es_422(casa):
    hogar, cuenta, ana, _ = casa
    assert ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"}).status_code == 201
    r = ana.post(lista(hogar), gasto(cuenta, "Leche"), headers={"Idempotency-Key": "alta-1"})
    assert (r.status_code, r.json()["type"]) == (422, "clave_idempotencia_reutilizada")
    assert Movimiento.objects.count() == 1


def test_la_clave_es_de_cada_usuario(casa):
    hogar, cuenta, ana, luis = casa
    assert ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "k"}).status_code == 201
    r = luis.post(lista(hogar), gasto(cuenta, "Leche"), headers={"Idempotency-Key": "k"})
    assert r.status_code == 201 and r.json()["concepto"] == "Leche"  # ni choca con la de Ana ni ve su respuesta
    assert Movimiento.objects.count() == 2


def test_un_error_no_se_guarda_y_el_reintento_vuelve_a_ejecutarse(casa):
    hogar, cuenta, ana, _ = casa
    r = ana.post(lista(hogar), {**gasto(cuenta), "importe": "0"}, headers={"Idempotency-Key": "alta-1"})
    assert r.status_code == 400 and not ClaveIdempotencia.objects.exists()
    assert ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"}).status_code == 201


def test_mientras_la_primera_se_ejecuta_la_segunda_es_409(casa, hogar_con_roles, monkeypatch):
    hogar, cuenta, ana, _ = casa
    monkeypatch.setattr("core.idempotencia._huella", lambda request: "la-misma")
    miembro = hogar_con_roles[1]["miembro"]
    ClaveIdempotencia.objects.create(usuario=miembro, clave="alta-1", huella="la-misma")  # aún en curso
    r = ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"})
    assert (r.status_code, r.json()["type"]) == (409, "peticion_en_curso")
    assert not Movimiento.objects.exists()


@pytest.mark.parametrize("hace, completada", [(timedelta(minutes=6), False), (timedelta(hours=25), True)])
def test_una_reserva_abandonada_o_caducada_no_bloquea(casa, hogar_con_roles, monkeypatch, hace, completada):
    hogar, cuenta, ana, _ = casa
    monkeypatch.setattr("core.idempotencia._huella", lambda request: "la-misma")
    ClaveIdempotencia.objects.create(
        usuario=hogar_con_roles[1]["miembro"],
        clave="alta-1",
        huella="la-misma",
        completada=completada,
        status=201,
        cuerpo={"id": 999},
        creada=timezone.now() - hace,
    )
    r = ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "alta-1"})
    assert r.status_code == 201 and r.json()["id"] != 999 and "Idempotent-Replayed" not in r


def test_clave_no_valida_es_400(casa):
    hogar, cuenta, ana, _ = casa
    r = ana.post(lista(hogar), gasto(cuenta), headers={"Idempotency-Key": "x" * 256})
    assert r.status_code == 400 and "Idempotency-Key" in r.json()["errors"]


def test_la_purga_borra_las_de_mas_de_24_horas():
    usuario = UsuarioFactory()
    vieja = timezone.now() - timedelta(days=2)
    ClaveIdempotencia.objects.create(usuario=usuario, clave="vieja", huella="h", creada=vieja)
    ClaveIdempotencia.objects.create(usuario=usuario, clave="nueva", huella="h")
    assert purgar_claves_idempotencia() == 1
    assert list(ClaveIdempotencia.objects.values_list("clave", flat=True)) == ["nueva"]


# ── If-Match ──
def test_el_detalle_lleva_su_version_como_etag_y_la_lista_el_campo(casa):
    hogar, cuenta, ana, _ = casa
    mov = MovimientoFactory(cuenta=cuenta)
    assert ana.get(detalle(mov))["ETag"] == '"1"'
    assert ana.get(lista(hogar)).json()["results"][0]["version"] == 1


def test_modificar_sin_if_match_es_428(casa):
    _, cuenta, ana, _ = casa
    r = ana.patch(detalle(MovimientoFactory(cuenta=cuenta)), {"concepto": "Otro"})
    assert (r.status_code, r.json()["type"]) == (428, "falta_if_match")


def test_modificar_la_version_leida_sube_la_etag(casa):
    _, cuenta, ana, _ = casa
    mov = MovimientoFactory(cuenta=cuenta)
    r = ana.patch(detalle(mov), {"concepto": "Otro"}, headers={"If-Match": '"1"'})
    assert r.status_code == 200 and r["ETag"] == '"2"' and r.json()["version"] == 2  # se puede seguir editando
    assert ana.put(detalle(mov), gasto(cuenta, "Pan de pueblo"), headers={"If-Match": r["ETag"]}).status_code == 200


def test_dos_ediciones_desde_la_misma_version_la_segunda_es_412(casa):
    _, cuenta, ana, luis = casa
    mov = MovimientoFactory(cuenta=cuenta, concepto="Pan")
    etag = ana.get(detalle(mov))["ETag"]
    assert luis.get(detalle(mov))["ETag"] == etag  # los dos leen la versión 1
    assert ana.patch(detalle(mov), {"concepto": "Pan (Ana)"}, headers={"If-Match": etag}).status_code == 200
    r = luis.patch(detalle(mov), {"notas": "de Luis"}, headers={"If-Match": etag})
    assert (r.status_code, r.json()["type"]) == (412, "version_cambiada")
    mov.refresh_from_db()
    assert (mov.concepto, mov.notas) == ("Pan (Ana)", "")  # el cambio de Ana no se ha pisado


@pytest.mark.parametrize("if_match, esperado", [('W/"1"', 412), ('"otro"', 412), ('"1", "2"', 412), ("*", 200)])
def test_if_match_compara_en_modo_fuerte(casa, if_match, esperado):
    _, cuenta, ana, _ = casa
    r = ana.patch(detalle(MovimientoFactory(cuenta=cuenta)), {"concepto": "Otro"}, headers={"If-Match": if_match})
    assert r.status_code == esperado


def test_recategorizar_tambien_sube_la_version(casa):
    hogar, cuenta, ana, _ = casa
    mov = MovimientoFactory(cuenta=cuenta)
    comida = CategoriaFactory(hogar=hogar)
    r = ana.post(f"{lista(hogar)}recategorizar/", {"ids": [mov.pk], "categoria": comida.pk})
    assert r.status_code == 200
    # quien tenía la lista abierta con la versión 1 ya no pisa la categoría nueva
    assert ana.patch(detalle(mov), {"notas": "x"}, headers={"If-Match": '"1"'}).status_code == 412


# ── Cuentas: dos peticiones con el mismo nombre a la vez ──
@pytest.mark.parametrize("metodo", ["post", "patch"])
def test_dos_cuentas_con_el_mismo_nombre_a_la_vez_dan_400_no_500(hogar_con_roles, cliente, monkeypatch, metodo):
    # validate_nombre comprueba antes de guardar; la otra petición guarda "Común" justo después de esa comprobación
    from finanzas.api.serializers import CuentaSerializer

    hogar, roles = hogar_con_roles
    otra = CuentaFactory(hogar=hogar, nombre="Ahorro")
    monkeypatch.setattr(CuentaSerializer, "validate_nombre", lambda self, nombre: nombre)
    CuentaFactory(hogar=hogar, nombre="Común")
    admin = cliente(roles["admin"])
    base = f"/api/v1/hogares/{hogar.pk}/cuentas/"
    if metodo == "post":
        r = admin.post(base, {"nombre": "Común"}, format="json")
    else:
        r = admin.patch(f"{base}{otra.pk}/", {"nombre": "Común"}, format="json")
    assert r.status_code == 400
    assert r.json()["errors"] == {"nombre": ["Ya hay una cuenta con ese nombre."]}
