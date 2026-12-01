# usuarios/api/auth.py
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.db import transaction
from django.http.request import validate_host
from rest_framework import permissions, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from core.seguridad import respuesta_de_bloqueo


def _poner_cookie_refresh(response, refresh: str):
    cfg = settings.JWT_REFRESH_COOKIE
    response.set_cookie(
        cfg["key"],
        refresh,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=cfg["path"],
        httponly=cfg["httponly"],
        secure=cfg["secure"],
        samesite=cfg["samesite"],
    )


def _bloquear(refresh: str) -> None:
    """SELECT … FOR UPDATE del token en la tabla de emitidos; el serializer lo valida después."""
    # Primero se verifica (firma y caducidad: un token inventado → TokenError → 401): ni una consulta con datos
    # sin firmar (un jti con un byte nulo sería un 500 de PostgreSQL). La lista negra la vuelve a mirar el
    # serializer, ya con la fila bloqueada. Con .get(): un token sin jti no tiene fila que bloquear
    jti = RefreshToken(refresh).get(api_settings.JTI_CLAIM)
    if jti:
        list(OutstandingToken.objects.select_for_update().filter(jti=jti))


class VistaPublicaAuth(APIView):
    """Base para login/refresh/registro: no autentica la petición, pero responde 401 (no 403)."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # un access caducado en la cabecera no debe estorbar

    def get_authenticate_header(self, request):
        return 'Bearer realm="api"'


class DesdeLaWeb(permissions.BasePermission):
    """Refresh y logout: solo desde una página de Gastos (Origin o, si falta, Referer de un host de ALLOWED_HOSTS).
    SameSite=Strict la frena desde otro *site*, pero otro subdominio del mismo dominio es el mismo *site*: su página
    podría cerrar la sesión o rotar el refresh. Sin Origin ni Referer, pasa: un navegador manda Origin en todo POST,
    así que no es una página ajena (es curl, un test…). "null" (un iframe con sandbox) no tiene host: 403."""

    message = "Origen no permitido."

    def has_permission(self, request, view):
        origen = request.headers.get("Origin") or request.headers.get("Referer")
        if origen is None:
            return True
        host = urlparse(origen).hostname
        return host is not None and validate_host(host, settings.ALLOWED_HOSTS)


class Login(VistaPublicaAuth):
    throttle_scope = "login"  # 5/min (DEFAULT_THROTTLE_RATES)

    def post(self, request, **kwargs):
        # campos: email (USERNAME_FIELD) y password. Con la request: django-axes cuenta los fallos (módulo 29)
        serializer = TokenObtainPairSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)  # credenciales malas → 401
        except AuthenticationFailed:
            # django-axes marca el bloqueo en ESTA request, la de DRF (envuelve la de Django): su middleware no lo
            # ve, así que el bloqueo lo responde la view
            if getattr(request, "axes_locked_out", False):
                return respuesta_de_bloqueo(request)
            raise
        # simplejwt no llama a login(): se avisa con su signal (django-axes pone a cero los fallos de este email e IP)
        user_logged_in.send(sender=type(serializer.user), request=request, user=serializer.user)
        tokens = serializer.validated_data
        response = Response({"access": tokens["access"]})
        _poner_cookie_refresh(response, tokens["refresh"])
        return response


class Refresh(VistaPublicaAuth):
    throttle_scope = "refresh"  # también las puertas públicas tienen límite
    permission_classes = [DesdeLaWeb]

    def post(self, request, **kwargs):
        refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE["key"])
        if not refresh:
            return Response({"detail": "Sin sesión."}, status=status.HTTP_401_UNAUTHORIZED)
        serializer = TokenRefreshSerializer(data={"refresh": refresh})
        try:
            # Rotación atómica: dos requests con la misma cookie (dos pestañas, un robo) se ponen en fila
            # con el bloqueo, y la segunda ya ve el token en la lista negra → 401. Sin él, las dos rotan
            with transaction.atomic():
                _bloquear(refresh)
                serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(exc.args[0]) from exc
        response = Response({"access": serializer.validated_data["access"]})
        _poner_cookie_refresh(response, serializer.validated_data["refresh"])  # rotación
        return response


class Logout(VistaPublicaAuth):
    permission_classes = [DesdeLaWeb]

    def post(self, request, **kwargs):
        cfg = settings.JWT_REFRESH_COOKIE
        if refresh := request.COOKIES.get(cfg["key"]):
            try:
                RefreshToken(refresh).blacklist()
            except TokenError:
                pass  # ya caducado o inválido: da igual
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(cfg["key"], path=cfg["path"], samesite=cfg["samesite"])
        return response
