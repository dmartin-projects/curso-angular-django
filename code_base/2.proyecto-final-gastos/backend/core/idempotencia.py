# core/idempotencia.py — Idempotency-Key: repetir un POST no repite su efecto (módulo 39)
"""El cliente manda una clave única por operación (Idempotency-Key: <uuid>) y la repite si
reintenta. La primera vez se ejecuta y se guarda lo que respondimos; las siguientes, con la misma
clave y el mismo cuerpo, reciben esa misma respuesta sin volver a ejecutar nada
(Idempotent-Replayed: true).

- La clave es de cada usuario: la de otro no choca con la tuya ni te deja ver su respuesta.
- Misma clave con otro cuerpo (u otra ruta) → 422: es un error del cliente, no un reintento.
- Si la primera aún se está ejecutando → 409: el cliente espera y reintenta.
- Solo se guardan los 2xx. Un error (400, 409 de negocio, 500) no ha cambiado nada: el reintento
  vuelve a ejecutarse y obtiene la respuesta que toque entonces.
"""

import functools
import hashlib
import json
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from core.models import ClaveIdempotencia

CABECERA_IDEMPOTENCIA = OpenApiParameter(
    "Idempotency-Key",
    str,
    OpenApiParameter.HEADER,
    description="Una clave única por operación (un UUID). Repetida con el mismo cuerpo, devuelve "
    "la misma respuesta sin volver a ejecutar nada (Idempotent-Replayed: true).",
)

VIGENCIA = timedelta(hours=24)  # lo que el cliente puede tardar en reintentar (y lo que se guarda)
# Una en curso desde hace más de esto no va a terminar (el proceso murió): se puede repetir
EN_CURSO_MAXIMO = timedelta(minutes=5)


class ClaveReutilizada(APIException):
    status_code = 422
    default_code = "clave_idempotencia_reutilizada"
    default_detail = _("Esta Idempotency-Key ya se usó con otra petición: genera una nueva para cada operación.")


class PeticionEnCurso(APIException):
    status_code = 409
    default_code = "peticion_en_curso"
    default_detail = _("La petición con esta Idempotency-Key aún se está procesando. Reinténtala en unos segundos.")


def idempotente(metodo):
    """Para el método de una view que crea algo (create de un ViewSet, post de una APIView)."""

    @functools.wraps(metodo)
    def envoltura(self, request, *args, **kwargs):
        clave = request.headers.get("Idempotency-Key")
        if clave is None:
            return metodo(self, request, *args, **kwargs)  # sin cabecera: como siempre
        if not (1 <= len(clave) <= 255 and clave.isprintable()):
            mensaje = _("Debe tener entre 1 y 255 caracteres imprimibles.")
            raise ValidationError({"Idempotency-Key": [mensaje]})
        registro = _reservar(request.user, clave, _huella(request))
        if registro.completada:
            repetida = {"Idempotent-Replayed": "true"}
            return Response(registro.cuerpo, status=registro.status, headers=repetida)
        try:
            respuesta = metodo(self, request, *args, **kwargs)
        except BaseException:
            registro.delete()  # no se hizo nada: que el reintento pueda ejecutarse
            raise
        if 200 <= respuesta.status_code < 300:
            registro.completada, registro.status = True, respuesta.status_code
            registro.cuerpo = respuesta.data
            registro.save(update_fields=["completada", "status", "cuerpo"])
        else:
            registro.delete()
        return respuesta

    return envoltura


def _huella(request) -> str:
    """Qué se pidió: método, ruta y cuerpo, con las claves ordenadas (el mismo JSON, la misma
    huella aunque llegue en otro orden)."""
    cuerpo = json.dumps(request.data, sort_keys=True, default=str)
    return hashlib.sha256(f"{request.method} {request.path}\n{cuerpo}".encode()).hexdigest()


def _reservar(usuario, clave: str, huella: str, intentos: int = 2) -> ClaveIdempotencia:
    """Crea la fila "en curso" en su propia transacción, ya confirmada: una petición simultánea
    con la misma clave la ve. Lo garantiza la UniqueConstraint; un get() y luego un create()
    sería una carrera (los dos get() a la vez no encuentran nada)."""
    try:
        with transaction.atomic():
            return ClaveIdempotencia.objects.create(usuario=usuario, clave=clave, huella=huella)
    except IntegrityError:
        pass
    registro = ClaveIdempotencia.objects.filter(usuario=usuario, clave=clave).first()
    ahora = timezone.now()
    caducada = registro and registro.creada < ahora - VIGENCIA
    abandonada = registro and not registro.completada and registro.creada < ahora - EN_CURSO_MAXIMO
    if registro is None or caducada or abandonada:
        if intentos == 0:
            raise PeticionEnCurso()  # otra petición la está reservando ahora mismo
        if registro:
            registro.delete()
        return _reservar(usuario, clave, huella, intentos - 1)
    if registro.huella != huella:
        raise ClaveReutilizada()
    if not registro.completada:
        raise PeticionEnCurso()
    return registro


def purgar_caducadas() -> int:
    """Las de hace más de VIGENCIA ya no sirven: la tarea diaria de core/tasks.py las borra."""
    limite = timezone.now() - VIGENCIA
    borradas, _por_modelo = ClaveIdempotencia.objects.filter(creada__lt=limite).delete()
    return borradas
