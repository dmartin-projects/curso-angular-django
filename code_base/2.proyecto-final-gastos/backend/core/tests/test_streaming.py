"""en_asincrono: lo que se envía en streaming con ASGI se lee por trozos, no entero (módulo 73)."""

import threading

import pytest
from django.http import StreamingHttpResponse

from core.streaming import en_asincrono


@pytest.mark.asyncio
async def test_lee_por_trozos_y_no_todo_de_golpe():
    leidas = []

    def filas():
        for i in range(10_000):
            leidas.append(i)
            yield f"{i}\n"

    trozos = en_asincrono(filas(), por_vuelta=500)
    primero = await anext(trozos)
    assert primero.startswith("0\n1\n") and len(leidas) == 500  # el primer trozo sale sin leer las 10.000
    resto = [t async for t in trozos]
    assert len(resto) == 19 and len(leidas) == 10_000


@pytest.mark.asyncio
async def test_cada_trozo_se_lee_en_el_mismo_hilo():
    """thread_sensitive=True: el hilo de la petición, el de su conexión a la base de datos (y su cursor)."""
    hilos = set()

    def filas():
        for _ in range(2000):
            hilos.add(threading.get_ident())
            yield "x"

    assert len([t async for t in en_asincrono(filas(), por_vuelta=100)]) == 20
    assert len(hilos) == 1


def test_django_la_sirve_como_asincrona_y_sin_consumirla():
    """Con un iterador síncrono, en ASGI Django lo consume entero antes del primer byte; con uno asíncrono, no."""
    assert StreamingHttpResponse(en_asincrono(iter(["a"]))).is_async
    assert not StreamingHttpResponse(iter(["a"])).is_async


@pytest.mark.asyncio
async def test_por_el_camino_de_asgi_el_primer_trozo_sale_antes_de_leerlo_todo():
    """Lo que hace el ASGIHandler de Django: `async for parte in respuesta`. Con un generador síncrono (lo de antes)
    no sale nada hasta haber leído las 10.000 filas; con en_asincrono, el primer trozo sale tras leer 500."""
    import warnings

    def contar(leidas):
        def filas():
            for i in range(10_000):
                leidas.append(i)
                yield f"{i}\n"

        return filas()

    antes: list[int] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "must consume synchronous iterators": es justo lo que se demuestra
        await anext(aiter(StreamingHttpResponse(contar(antes))))
    assert len(antes) == 10_000  # todo en memoria antes del primer byte

    ahora: list[int] = []
    await anext(aiter(StreamingHttpResponse(en_asincrono(contar(ahora), por_vuelta=500))))
    assert len(ahora) == 500
