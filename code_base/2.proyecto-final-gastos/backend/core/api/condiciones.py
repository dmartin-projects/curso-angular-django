# core/api/condiciones.py — ediciones simultáneas: If-Match, 412 y 428 (módulo 39)
"""Optimistic concurrency (bloqueo optimista) con la ETag del detalle. El cliente guarda la ETag
que leyó y la devuelve en If-Match al modificar: si el recurso ha cambiado entretanto, 412
Precondition Failed en vez de pisar el cambio de otro. Sin If-Match, 428 Precondition Required:
modificar "a ciegas" no se permite."""

from django.utils.http import parse_etags, quote_etag
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import APIException

CABECERA_IF_MATCH = OpenApiParameter(
    "If-Match",
    str,
    OpenApiParameter.HEADER,
    required=True,
    description="La ETag de la versión que se ha leído (la del GET). Si ya no es la actual, 412.",
)


class FaltaIfMatch(APIException):
    status_code = 428
    default_code = "falta_if_match"
    default_detail = _("Para modificarlo, envía If-Match con la ETag de la versión que has leído.")


class VersionCambiada(APIException):
    status_code = 412
    default_code = "version_cambiada"
    default_detail = _("Otra persona lo ha modificado mientras lo editabas. Vuelve a cargarlo.")


def etag_de(version: int) -> str:
    return quote_etag(str(version))  # 7 → "7" (con comillas: así es una ETag)


def version_esperada(request) -> int | None:
    """La versión que el cliente dice estar modificando. None con If-Match: * ("la que haya")."""
    cabecera = request.headers.get("If-Match")
    if not cabecera:
        raise FaltaIfMatch()
    etiquetas = parse_etags(cabecera)
    if etiquetas == ["*"]:
        return None
    # If-Match compara en modo fuerte (RFC 9110): una ETag débil (W/"7") o ajena nunca coincide
    unica = etiquetas[0] if len(etiquetas) == 1 else ""
    if not (unica.startswith('"') and unica.strip('"').isdecimal()):
        raise VersionCambiada()
    return int(unica.strip('"'))
