# core/streaming.py — una respuesta en streaming que de verdad va en streaming con ASGI (módulo 73)
"""La web corre con ASGI (gunicorn + UvicornWorker, módulo 64). Con ASGI, Django sirve una StreamingHttpResponse
RECORRIÉNDOLA desde el bucle de eventos, y un iterador SÍNCRONO no puede recorrerlo sin bloquear el bucle: lo consume
ENTERO en un hilo (sync_to_async(list)) y después envía. El CSV de 50.000 movimientos acababa montado en memoria antes
del primer byte, que es lo que el streaming quiere evitar (django/http/response.py, StreamingHttpResponse.__aiter__,
con el aviso "must consume synchronous iterators in order to serve them asynchronously").

en_asincrono() lo envuelve en un generador asíncrono que pide los trozos de `por_vuelta` en `por_vuelta`, cada vez en
el hilo de la petición (thread_sensitive=True: la misma conexión a la base de datos, y el cursor del ORM sigue abierto
entre vuelta y vuelta). En memoria, como mucho un trozo."""

from collections.abc import AsyncIterator, Iterable
from itertools import islice

from asgiref.sync import sync_to_async


def en_asincrono(trozos: Iterable[str], *, por_vuelta: int = 500) -> AsyncIterator[str]:
    iterador = iter(trozos)
    siguiente = sync_to_async(lambda: "".join(islice(iterador, por_vuelta)), thread_sensitive=True)

    async def generar() -> AsyncIterator[str]:
        while trozo := await siguiente():
            yield trozo

    return generar()
