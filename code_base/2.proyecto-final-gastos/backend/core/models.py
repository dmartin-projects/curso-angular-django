from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.db.models.functions import Now


class ModeloConFechas(models.Model):
    """Base abstracta: fechas de creación y actualización en todos los modelos."""

    creado = models.DateTimeField(auto_now_add=True, db_index=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Adjunto(ModeloConFechas):
    """Archivo adjunto a CUALQUIER objeto (movimiento, presupuesto…) mediante contenttypes (módulo 17)."""

    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    objeto = GenericForeignKey("content_type", "object_id")
    archivo = models.FileField(upload_to="adjuntos/%Y/%m/")
    nombre = models.CharField(max_length=200)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.nombre


class RegistroAuditoria(models.Model):
    """Quién cambió qué y cuándo, sobre cualquier modelo (módulos 15 y 17)."""

    class Accion(models.TextChoices):
        CREAR = "crear"
        MODIFICAR = "modificar"
        BORRAR = "borrar"

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    accion = models.CharField(max_length=10, choices=Accion)
    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE)
    object_id = models.CharField(max_length=40)
    objeto = GenericForeignKey("content_type", "object_id")
    representacion = models.CharField(max_length=200)
    cambios = models.JSONField(default=dict, blank=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id", "-fecha"])]
        ordering = ["-fecha"]

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} {self.accion} {self.representacion}"


class ClaveIdempotencia(models.Model):
    """Una Idempotency-Key ya vista y lo que respondimos (core/idempotencia.py, módulo 39)."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    clave = models.CharField(max_length=255)
    huella = models.CharField(max_length=64)  # sha256 del método, la ruta y el cuerpo
    completada = models.BooleanField(default=False)  # False: la primera aún se está ejecutando
    status = models.PositiveSmallIntegerField(null=True)
    cuerpo = models.JSONField(null=True, encoder=DjangoJSONEncoder)  # Decimal y fechas, como texto
    creada = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "clave"], name="clave_idempotencia_unica")]
        indexes = [models.Index(fields=["creada"], name="clave_idempotencia_creada")]  # la purga busca por fecha

    def __str__(self):
        return self.clave
