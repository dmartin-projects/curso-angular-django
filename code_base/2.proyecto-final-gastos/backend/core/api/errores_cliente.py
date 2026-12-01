# core/api/errores_cliente.py — los errores de JavaScript, a los logs y a Sentry (módulo 51)
"""Angular informa aquí de lo que nadie ha capturado (su ErrorHandler). Un error en el navegador no
deja rastro en el servidor: así queda en los mismos logs que el resto, con el X-Request-ID que el
usuario ve en el aviso, y en Sentry si está configurado (su SDK convierte los logs de nivel ERROR
en eventos). Sin SDK en el frontend: nada más que descargar, y ni la CSP ni un bloqueador de
anuncios lo impiden (los bloqueadores cortan sentry.io; un endpoint propio, no)."""

import logging

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger("frontend")
# Lo escribe el cliente: sin saltos de línea ni caracteres de control, no puede inventarse líneas
# de log (log injection)
SIN_CONTROL = dict.fromkeys(range(32), " ")


class ErrorDelClienteSerializer(serializers.Serializer):
    mensaje = serializers.CharField(max_length=500)
    pila = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    url = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ErroresDelCliente(APIView):
    permission_classes = [AllowAny]  # también falla la pantalla de login, sin sesión
    throttle_scope = "errores_cliente"  # un bucle en el navegador no llena los logs

    @extend_schema(request=ErrorDelClienteSerializer, responses={204: None})
    def post(self, request, **kwargs):
        entrada = ErrorDelClienteSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        logger.error(
            "Error en el navegador: %s",
            datos["mensaje"].translate(SIN_CONTROL),
            extra={
                "url_cliente": datos.get("url", "").translate(SIN_CONTROL),
                "pila": datos.get("pila", ""),  # va como campo: el formato JSON la escapa
                "usuario_id": request.user.pk,  # None si no hay sesión
                "user_agent": request.headers.get("User-Agent", "")[:200],
            },
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
