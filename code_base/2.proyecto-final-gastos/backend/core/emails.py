"""Mandar un email desde una task de django.tasks, con reintentos (módulos 76 y 78).

django.tasks no reintenta una tarea que falla (ni el backend de base de datos de django-tasks-db): si el servidor de
correo no responde, la tarea queda como fallida y nadie la vuelve a lanzar. Un fallo pasajero del SMTP es lo más
normal, así que se reintenta aquí, dentro de la propia tarea, un par de veces y con una espera corta. Si sigue
fallando, la tarea queda como FAILED y se ve en su tabla (el backoffice): para algo más, Celery (autoretry_for).
"""

import logging
import smtplib
import time

logger = logging.getLogger(__name__)


def enviar_con_reintentos(enviar, *, intentos: int = 3, espera: float = 2.0):
    """Llama a `enviar` (el send() del mensaje) hasta `intentos` veces si el servidor de correo falla."""
    for intento in range(1, intentos + 1):
        try:
            return enviar()
        except (smtplib.SMTPException, OSError):
            if intento == intentos:
                raise
            logger.warning("El email ha fallado (intento %s de %s): se reintenta", intento, intentos)
            time.sleep(espera * intento)
