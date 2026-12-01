import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from django.core.cache import cache

from core.circuito import CircuitBreaker, CircuitoAbierto
from tickets.ia import ClienteIA, ErrorConfiguracionIA, ErrorRespuestaIA, ErrorTransitorioIA, breaker_ia

from .conftest import URL_IA, datos_ia, respuesta_ia


@pytest.fixture
def cliente():
    with ClienteIA(base_url="https://ia.test/v1/", api_key="k", modelo="m") as c:
        yield c


def test_envia_esquema_con_las_categorias_del_hogar_y_valida_la_respuesta(cliente, respx_mock):
    ruta = respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    datos = cliente.extraer_ticket("MERCADONA…", ["Supermercado", "Ocio"])

    cuerpo = json.loads(ruta.calls.last.request.content)
    assert ruta.calls.last.request.headers["Authorization"] == "Bearer k"
    esquema = cuerpo["response_format"]["json_schema"]["schema"]
    assert esquema["properties"]["categoria"]["enum"] == ["Supermercado", "Ocio", ""]
    assert cuerpo["temperature"] == 0
    assert len(cuerpo["messages"][1]["content"]) == 1  # sin imagen
    assert datos["total"] == Decimal("4.85") and datos["fecha"] == date(2026, 10, 12)
    assert datos["lineas"][0]["cantidad"] == Decimal("2.000")


def test_si_el_ocr_no_sirve_envia_la_imagen(cliente, respx_mock):
    ruta = respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))
    cliente.extraer_ticket("", ["Ocio"], imagen_png=b"\x89PNG...")
    parte = json.loads(ruta.calls.last.request.content)["messages"][1]["content"][1]
    assert parte["type"] == "image_url" and parte["image_url"]["url"].startswith("data:image/png;base64,")


def test_normaliza_lo_que_devuelve_la_ia(cliente, respx_mock):
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia(fecha="", total=4.849999)))
    datos = cliente.extraer_ticket("…", [])
    assert datos["fecha"] is None
    assert datos["total"] == Decimal("4.85")  # redondeado, no rechazado


@pytest.mark.parametrize(
    "respuesta, error",
    [
        (httpx.Response(429), ErrorTransitorioIA),
        (httpx.Response(503), ErrorTransitorioIA),
        (httpx.ConnectTimeout("lento"), ErrorTransitorioIA),
        (httpx.Response(401, json={"error": "clave"}), ErrorConfiguracionIA),
        (httpx.Response(400, json={"error": "schema"}), ErrorRespuestaIA),
        (httpx.Response(200, json={"choices": [{"message": {"content": "no es json"}}]}), ErrorRespuestaIA),
        (respuesta_ia(datos_ia(total=-3)), ErrorRespuestaIA),  # el total no puede ser negativo
        (respuesta_ia(datos_ia(confianza=7)), ErrorRespuestaIA),
    ],
)
def test_clasifica_los_errores(cliente, respx_mock, respuesta, error):
    ruta = respx_mock.post(URL_IA)
    if isinstance(respuesta, Exception):
        ruta.mock(side_effect=respuesta)
    else:
        ruta.mock(return_value=respuesta)
    with pytest.raises(error):
        cliente.extraer_ticket("…", [])


def test_circuit_breaker_deja_de_llamar_tras_el_umbral():
    llamadas = []

    def falla():
        llamadas.append(1)
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba", umbral=3, enfriamiento=60)
    for _ in range(3):
        with pytest.raises(ErrorTransitorioIA):
            breaker.llamar(falla)
    with pytest.raises(CircuitoAbierto):
        breaker.llamar(falla)
    assert len(llamadas) == 3


def test_circuit_breaker_semiabierto_deja_pasar_una_sola_prueba():
    from django.core.cache import cache

    def falla():
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba-semiabierto", umbral=3, enfriamiento=60)
    for _ in range(3):
        with pytest.raises(ErrorTransitorioIA):
            breaker.llamar(falla)
    cache.delete(breaker.clave_abierto)  # pasa el enfriamiento: semiabierto

    def prueba_que_falla():
        with pytest.raises(CircuitoAbierto):  # mientras dura la prueba, nadie más pasa
            breaker.llamar(lambda: "otra")
        raise ErrorTransitorioIA("503")

    with pytest.raises(ErrorTransitorioIA):
        breaker.llamar(prueba_que_falla)
    assert breaker.abierto  # una prueba fallida lo abre otra vez, sin esperar a 3 fallos

    cache.delete(breaker.clave_abierto)
    assert breaker.llamar(lambda: "ok") == "ok"  # la prueba sale bien: cerrado
    assert breaker.llamar(lambda: "otra vez") == "otra vez"


def test_circuit_breaker_una_llamada_de_antes_de_abrirse_no_lo_cierra():
    from django.core.cache import cache

    def falla():
        raise ErrorTransitorioIA("503")

    breaker = CircuitBreaker("prueba-tardia", umbral=3, enfriamiento=60)

    def lenta_que_acaba_bien():
        for _ in range(3):  # mientras tanto, otras fallan y lo abren
            with pytest.raises(ErrorTransitorioIA):
                breaker.llamar(falla)
        return "tarde"

    assert breaker.llamar(lenta_que_acaba_bien) == "tarde"
    assert breaker.abierto
    cache.delete(breaker.clave_abierto)  # enfriado: sigue semiabierto, con UNA sola prueba

    def prueba():
        with pytest.raises(CircuitoAbierto):
            breaker.llamar(lambda: "otra")
        return "ok"

    assert breaker.llamar(prueba) == "ok"


def test_el_cliente_de_la_ia_se_reutiliza_en_el_proceso():
    with ClienteIA.desde_settings() as primero:
        pass
    with ClienteIA.desde_settings() as segundo:
        assert segundo is primero  # el mismo httpx.Client: sus conexiones abiertas se reutilizan
        assert not segundo._http.is_closed  # salir del with no cierra el del proceso


def _lanza(error):
    def funcion():
        raise error

    return funcion


def test_circuit_breaker_no_cuenta_un_ticket_ilegible():
    """La IA contesta, pero con algo que no vale (JSON roto, un 400 por la imagen): culpa del ticket, no del
    proveedor. Cinco seguidos de un mismo usuario abrían el circuito para todos los hogares."""
    breaker = CircuitBreaker("prueba-ilegible", umbral=3, enfriamiento=60, cuentan=(ErrorTransitorioIA,))
    for _ in range(5):
        with pytest.raises(ErrorRespuestaIA):
            breaker.llamar(_lanza(ErrorRespuestaIA("La respuesta no contiene un JSON válido")))
    assert not breaker.abierto
    assert breaker_ia.cuentan == (ErrorTransitorioIA,)  # y el de la IA está configurado así


def test_circuit_breaker_semiabierto_se_cierra_si_el_servicio_contesta_aunque_sea_mal():
    breaker = CircuitBreaker("prueba-contesta", umbral=1, enfriamiento=60, cuentan=(ErrorTransitorioIA,))
    with pytest.raises(ErrorTransitorioIA):
        breaker.llamar(_lanza(ErrorTransitorioIA("503")))
    assert breaker.abierto
    cache.delete(breaker.clave_abierto)  # pasa el enfriamiento: semiabierto
    with pytest.raises(ErrorRespuestaIA):
        breaker.llamar(_lanza(ErrorRespuestaIA("JSON")))
    assert not breaker.abierto and not cache.get(breaker.clave_por_probar)  # contestó: cerrado
