from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics, permissions, serializers
from rest_framework.response import Response
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from usuarios.enlaces import usuario_desde_enlace
from usuarios.exceptions import EnlaceNoValido
from usuarios.services import (
    avisar_sesiones_revocadas,
    completar_registro,
    registro_pendiente,
    solicitar_recuperacion,
    solicitar_registro,
)

from .auth import VistaPublicaAuth, _poner_cookie_refresh
from .serializers import EmailSerializer, EnlaceSerializer, RegistroSerializer, UsuarioSerializer


def validar_password(password: str, usuario) -> None:
    """Los AUTH_PASSWORD_VALIDATORS de Django; todos los motivos, en el campo password (400, nunca 500)."""
    try:
        password_validation.validate_password(password, user=usuario)
    except DjangoValidationError as error:
        raise serializers.ValidationError({"password": list(error.messages)}) from error


def datos(serializer_class, request) -> dict:
    """El body, siempre por un serializer: tipos y longitudes comprobados (un 400), nunca request.data.get."""
    s = serializer_class(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


class Registro(generics.GenericAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registro"

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        solicitar_registro(**s.validated_data)
        # 🔐 misma respuesta para un email nuevo, pendiente o con cuenta: no revela cuáles existen
        return Response({"detail": "Revisa tu email: te hemos enviado un enlace para continuar."}, status=202)


class CompletarRegistro(VistaPublicaAuth):  # base del módulo 35, §4
    throttle_scope = "enlace"  # también las puertas públicas tienen límite

    def post(self, request, **kwargs):
        enlace = datos(EnlaceSerializer, request)
        usuario = usuario_desde_enlace(enlace["uid"], enlace["token"])
        if usuario is None or not registro_pendiente(usuario):  # solo completa registros pendientes
            raise EnlaceNoValido()  # formato de error del módulo 38: type "enlace_no_valido"
        password = enlace["password"]
        validar_password(password, usuario)  # una contraseña débil no gasta el enlace: aún no se ha guardado nada
        completar_registro(usuario, password)  # contraseña + activa, a la vez
        return Response(status=204)


class Yo(generics.RetrieveUpdateAPIView):
    serializer_class = UsuarioSerializer

    def get_object(self):
        return self.request.user


class CambiarPasswordSerializer(serializers.Serializer):
    actual = serializers.CharField(write_only=True)
    nueva = serializers.CharField(write_only=True)

    def validate_actual(self, valor):
        if not self.context["request"].user.check_password(valor):
            raise serializers.ValidationError("La contraseña actual no es correcta.")
        return valor

    def validate_nueva(self, valor):
        password_validation.validate_password(valor, user=self.context["request"].user)
        return valor


class CambiarPassword(generics.GenericAPIView):
    serializer_class = CambiarPasswordSerializer

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        request.user.set_password(s.validated_data["nueva"])
        request.user.save(update_fields=["password"])
        # Todas las sesiones fuera (la lista negra), y CHECK_REVOKE_TOKEN deja sin valor los access de antes,
        # también el de esta pestaña: se le da un par nuevo, y quien cambia la contraseña sigue dentro
        for t in OutstandingToken.objects.filter(user=request.user):
            BlacklistedToken.objects.get_or_create(token=t)
        avisar_sesiones_revocadas(request.user.pk)  # los WebSocket abiertos, fuera (el de esta pestaña reconecta)
        refresh = RefreshToken.for_user(request.user)
        response = Response({"access": str(refresh.access_token)})
        _poner_cookie_refresh(response, str(refresh))
        return response


class SolicitarRecuperacion(VistaPublicaAuth):  # base del módulo 35, §4
    throttle_scope = "recuperar"

    def post(self, request, **kwargs):
        solicitar_recuperacion(datos(EmailSerializer, request)["email"])
        # 🔐 misma respuesta exista o no: no reveles qué emails están registrados
        return Response({"detail": "Si el email existe, te hemos enviado un enlace."})


class ConfirmarRecuperacion(VistaPublicaAuth):  # base del módulo 35, §4
    throttle_scope = "enlace"  # también las puertas públicas tienen límite

    def post(self, request, **kwargs):
        enlace = datos(EnlaceSerializer, request)
        usuario = usuario_desde_enlace(enlace["uid"], enlace["token"])
        if usuario is None or not usuario.is_active:  # un registro pendiente se completa en completar-registro/
            raise EnlaceNoValido()  # formato de error del módulo 38: type "enlace_no_valido"
        password = enlace["password"]
        validar_password(password, usuario)
        usuario.set_password(password)
        usuario.save(update_fields=["password"])  # cambia el hash → el enlace deja de valer
        # Como al cambiarla: quien recupera la contraseña suele creer que alguien más la tiene. Fuera todas
        for t in OutstandingToken.objects.filter(user=usuario):
            BlacklistedToken.objects.get_or_create(token=t)
        avisar_sesiones_revocadas(usuario.pk)
        return Response(status=204)
