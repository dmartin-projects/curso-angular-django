from django.dispatch import Signal

# Argumentos: usuario_id. Todas sus sesiones dejan de valer: ha cambiado o recuperado la contraseña, o soporte ha
# desactivado la cuenta. El WebSocket se autentica una vez, al conectar (módulo 76): notificaciones lo cierra para
# que no siga recibiendo avisos con una sesión que ya no existe. Se envía al confirmarse el cambio.
sesiones_revocadas = Signal()
