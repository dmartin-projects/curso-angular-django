from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from .signals import sesiones_revocadas
from .tasks import enviar_email_completar_registro, enviar_email_cuenta_existente, enviar_email_recuperacion

Usuario = get_user_model()


def registro_pendiente(usuario) -> bool:
    """Cuenta creada por el registro que aún no ha elegido su contraseña."""
    return not usuario.is_active and not usuario.has_usable_password()


def _enviar(tarea, usuario) -> None:
    # Solo el id: el enlace lo genera la task. Sus argumentos se quedan en la tabla de la cola (django_tasks_db),
    # también después de ejecutarse, y quien leyera esa tabla tendría enlaces válidos durante 3 días
    transaction.on_commit(lambda: tarea.enqueue(usuario.pk))  # módulo 26


def solicitar_registro(email: str, **datos) -> None:
    """El registro solo pide el email: la contraseña la elige quien abre el enlace del correo."""
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        usuario = Usuario(email=email, is_active=False, **datos)
        usuario.set_unusable_password()  # nadie puede entrar hasta completar el registro
        try:
            with transaction.atomic():  # savepoint: dos registros del mismo email a la vez, uno choca con la unique
                usuario.save()
        except IntegrityError:  # el otro llegó antes: como si ya estuviera, la misma respuesta (y no un 500)
            usuario = Usuario.objects.get(email__iexact=email)
    if registro_pendiente(usuario):  # nuevo, o registrado antes sin completar: el mismo correo
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:  # ya tiene cuenta: se lo decimos a él, no a quien rellena el formulario
        _enviar(enviar_email_cuenta_existente, usuario)
    # Una cuenta desactivada por soporte no recibe nada.


def completar_registro(usuario, password: str) -> None:
    usuario.set_password(password)  # cambia el hash → el enlace deja de valer
    usuario.is_active = True
    usuario.save(update_fields=["password", "is_active"])  # un solo UPDATE: las dos cosas o ninguna


def solicitar_recuperacion(email: str) -> None:
    usuario = Usuario.objects.filter(email__iexact=email).first()
    if usuario is None:
        return
    if registro_pendiente(usuario):  # aún no tiene contraseña que recuperar: le falta elegirla
        _enviar(enviar_email_completar_registro, usuario)
    elif usuario.is_active:
        _enviar(enviar_email_recuperacion, usuario)


def avisar_sesiones_revocadas(usuario_id: int) -> None:
    """Al confirmarse: quien tenga un WebSocket abierto de esta cuenta lo pierde (notificaciones/receivers.py)."""
    transaction.on_commit(lambda: sesiones_revocadas.send_robust(sender=Usuario, usuario_id=usuario_id))
