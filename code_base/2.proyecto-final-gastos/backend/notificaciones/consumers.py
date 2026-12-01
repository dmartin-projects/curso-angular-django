import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from hogares.models import Membresia

from . import grupos
from .models import Notificacion


class NotificacionesConsumer(AsyncJsonWebsocketConsumer):
    """Un socket por pestaña. Recibe: notificaciones del usuario y eventos de sus hogares."""

    async def connect(self):
        usuario = self.scope["user"]
        if not usuario.is_authenticated:
            # Aceptar y cerrar: si se cierra antes de accept(), el navegador solo ve un handshake fallido
            # (código 1006) y no puede distinguir "ticket caducado" de "servidor caído".
            await self.accept()
            await self.close(code=4401)
            return
        hogares, no_leidas = await self._estado_inicial(usuario)
        self.grupos = [grupos.de_usuario(usuario.pk), *(grupos.de_hogar(h) for h in hogares)]
        for grupo in self.grupos:
            await self.channel_layer.group_add(grupo, self.channel_name)
        await self.accept()
        await self.send_json({"tipo": "conectado", "no_leidas": no_leidas})

    async def disconnect(self, code):
        for grupo in getattr(self, "grupos", []):
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        # Solo se aceptan objetos JSON en texto. Lo demás (binario, texto que no es JSON, una lista) cierra con 1003
        # ("datos que no se aceptan"): sin esto, la excepción tumbaba el consumer con un traceback en el log por cada
        # mensaje, y cualquier cliente autenticado podía llenarlo
        try:
            contenido = json.loads(text_data) if text_data else None
        except ValueError:
            contenido = None
        if not isinstance(contenido, dict):
            await self.close(code=1003)
            return
        await self.receive_json(contenido, **kwargs)

    async def receive_json(self, contenido, **kwargs):
        if contenido.get("accion") == "ping":  # latido del cliente: mantiene viva la conexión tras proxies
            await self.send_json({"tipo": "pong"})

    # ── Mensajes de la channel layer: "type" → método ──
    async def notificacion_nueva(self, evento):
        await self.send_json({"tipo": "notificacion", "datos": evento["datos"]})

    async def hogar_evento(self, evento):
        await self.send_json(
            {"tipo": "evento", "evento": evento["evento"], "hogar": evento["hogar"], "datos": evento["datos"]}
        )

    async def grupos_cambiados(self, evento):
        await self.close(code=4000)  # el cliente reconecta y recibe los grupos actualizados

    async def sesion_cerrada(self, evento):
        await self.close(code=4401)  # como un ticket que no vale: si la sesión sigue (otra pestaña), reconecta

    @database_sync_to_async
    def _estado_inicial(self, usuario):
        hogares = list(Membresia.objects.filter(usuario=usuario).values_list("hogar_id", flat=True))
        return hogares, Notificacion.objects.filter(usuario=usuario, leida=False).count()
