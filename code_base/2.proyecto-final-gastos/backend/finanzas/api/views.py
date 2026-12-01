import csv

from django.db import IntegrityError, transaction
from django.db.models import Count, DecimalField, F, RestrictedError, Sum, Value
from django.db.models.functions import Coalesce
from django.forms.models import model_to_dict
from django.http import StreamingHttpResponse
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.api.condiciones import CABECERA_IF_MATCH, VersionCambiada, etag_de, version_esperada
from core.api.paginacion import PaginacionCursor, PaginacionEstandar
from core.auditoria import registrar
from core.hojas_de_calculo import texto_csv
from core.idempotencia import CABECERA_IDEMPOTENCIA, idempotente
from core.models import RegistroAuditoria
from core.streaming import en_asincrono
from finanzas import dashboard
from finanzas.exceptions import CuentaConMovimientos
from finanzas.models import Categoria, Cuenta, Movimiento, Presupuesto
from finanzas.services.comercios import reconocer_comercio
from finanzas.signals import movimientos_cambiados
from hogares.models import Membresia
from hogares.permissions import HogarDesdeUrlMixin, RolEnHogar

from .filters import MovimientoFilter, OrdenConDesempate
from .serializers import (
    CategoriaSerializer,
    CuentaSerializer,
    DashboardSerializer,
    MesQuerySerializer,
    MovimientoSerializer,
    PresupuestoSerializer,
    RecategorizarSerializer,
    ReordenarSerializer,
)


class DelHogarViewSet(HogarDesdeUrlMixin, viewsets.ModelViewSet):
    """Base de los recursos anidados en /hogares/{h}/…: permisos por rol, contexto y hogar automáticos."""

    permission_classes = [IsAuthenticated, RolEnHogar]
    modelo = None

    def get_queryset(self):
        if self.es_esquema():
            return self.modelo.objects.none()
        return self.modelo.objects.filter(hogar=self.hogar)

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        if not self.es_esquema():
            contexto["hogar"] = self.hogar
        return contexto

    def perform_create(self, serializer):
        serializer.save(hogar=self.hogar)


class CuentaViewSet(DelHogarViewSet):
    modelo = Cuenta
    serializer_class = CuentaSerializer
    pagination_class = None
    roles_por_metodo = {
        "GET": Membresia.Rol.LECTOR,
        "POST": Membresia.Rol.ADMIN,
        "PUT": Membresia.Rol.ADMIN,
        "PATCH": Membresia.Rol.ADMIN,
        "DELETE": Membresia.Rol.ADMIN,
    }

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .annotate(saldo=Coalesce(Sum("movimientos__importe"), Value(0), output_field=DecimalField()))
            .order_by("nombre")
        )

    # validate_nombre mira antes de guardar, pero dos peticiones con el mismo nombre a la vez pasan las dos esa
    # comprobación, y la segunda choca con la UniqueConstraint: el mismo error de campo, no un 500. En un savepoint,
    # para que la transacción de la petición siga viva. El nombre de la constraint, de psycopg (diag), no del mensaje
    def _guardar(self, serializer, **extra):
        try:
            with transaction.atomic():
                serializer.save(**extra)
        except IntegrityError as e:
            if getattr(getattr(e.__cause__, "diag", None), "constraint_name", None) == "cuenta_nombre_unico_por_hogar":
                raise serializers.ValidationError({"nombre": ["Ya hay una cuenta con ese nombre."]}) from e
            raise

    def perform_create(self, serializer):
        self._guardar(serializer, hogar=self.hogar)

    def perform_update(self, serializer):
        self._guardar(serializer)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except RestrictedError:  # Movimiento.cuenta es RESTRICT: el historial no se borra con la cuenta
            raise CuentaConMovimientos() from None


class CategoriaViewSet(DelHogarViewSet):
    modelo = Categoria
    serializer_class = CategoriaSerializer
    pagination_class = None
    # Borrar una raíz borra sus hijas y sus presupuestos (CASCADE) y deja sin categoría sus movimientos: como borrar
    # un presupuesto, cosa del administrador. Crear, renombrar y reordenar, cualquier miembro
    roles_por_accion = {"destroy": Membresia.Rol.ADMIN}

    @transaction.atomic
    def perform_destroy(self, instance):
        registrar(instance, RegistroAuditoria.Accion.BORRAR, self.request.user)
        instance.delete()

    # La regla de los dos niveles se comprueba LEYENDO (validate: el padre es raíz, la que se cuelga no tiene hijas).
    # Dos peticiones a la vez la cumplirían cada una con lo que leyó (A cuelga X de Y; B, Y de Z) y entre las dos
    # dejarían tres niveles. Así, validar y guardar van en una transacción con el árbol del hogar bloqueado: la segunda
    # espera al commit de la primera y valida con lo que ya hay (en orden de pk: sin deadlocks entre ellas).
    def create(self, request, *args, **kwargs):
        with transaction.atomic():
            self._bloquear_arbol()
            return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):  # también el PATCH (partial_update llama aquí)
        with transaction.atomic():
            self._bloquear_arbol()
            return super().update(request, *args, **kwargs)

    def _bloquear_arbol(self):
        list(Categoria.objects.select_for_update().filter(hogar=self.hogar).order_by("pk").values_list("pk"))

    @extend_schema(request=ReordenarSerializer, responses={204: None})
    @action(detail=False, methods=["post"])
    def reordenar(self, request, *args, **kwargs):
        datos = ReordenarSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        categorias = {c.pk: c for c in self.get_queryset().filter(pk__in=datos.validated_data["ids"])}
        for orden, pk in enumerate(datos.validated_data["ids"]):
            if pk in categorias:
                categorias[pk].orden = orden
        Categoria.objects.bulk_update(categorias.values(), ["orden"])  # una consulta (módulo 09)
        return Response(status=status.HTTP_204_NO_CONTENT)


# PUT y PATCH de movimientos: la versión leída en If-Match (módulo 39)
EDITAR = {
    200: MovimientoSerializer,
    412: OpenApiResponse(description="Otra persona lo ha modificado desde que se leyó (version_cambiada)."),
    428: OpenApiResponse(description="Falta If-Match (falta_if_match)."),
}


class MovimientoViewSet(DelHogarViewSet):
    modelo = Movimiento
    serializer_class = MovimientoSerializer
    filterset_class = MovimientoFilter
    # los de siempre (settings), con el orden que desempata por -id al final
    filter_backends = [DjangoFilterBackend, SearchFilter, OrdenConDesempate]
    search_fields = ["concepto", "comercio__nombre", "notas"]
    ordering_fields = ["fecha", "importe", "concepto"]
    ordering = ["-fecha", "-id"]
    pagination_class = PaginacionCursor
    roles_por_accion = {"destroy": Membresia.Rol.ADMIN, "recategorizar": Membresia.Rol.MIEMBRO}

    def get_queryset(self):
        qs = super().get_queryset().con_detalle()
        if self.action == "list":
            qs = qs.annotate(num_adjuntos=Count("adjuntos"))
        return qs

    @property
    def paginator(self):
        # El cursor necesita un orden fijo: si el usuario ordena por importe, paginación normal (módulo 37)
        if not hasattr(self, "_paginator"):
            ordenado = self.request.query_params.get("ordering") if hasattr(self, "request") else None
            self._paginator = PaginacionEstandar() if ordenado else PaginacionCursor()
        return self._paginator

    @extend_schema(parameters=[CABECERA_IDEMPOTENCIA])
    @idempotente  # módulo 39
    def create(self, request, *args, **kwargs):
        """Con Idempotency-Key, repetir el alta (un reintento tras un corte) no crea otro movimiento: devuelve el
        de la primera vez."""
        return super().create(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        respuesta = super().retrieve(request, *args, **kwargs)
        respuesta["ETag"] = etag_de(respuesta.data["version"])
        return respuesta

    @extend_schema(parameters=[CABECERA_IF_MATCH], responses=EDITAR)
    def update(self, request, *args, **kwargs):
        """Exige If-Match con la versión leída (la ETag del detalle o el campo `version`): si ha cambiado desde
        entonces, 412. La respuesta trae la ETag nueva."""
        respuesta = super().update(request, *args, **kwargs)
        respuesta["ETag"] = etag_de(respuesta.data["version"])
        return respuesta

    @extend_schema(parameters=[CABECERA_IF_MATCH], responses=EDITAR)
    def partial_update(self, request, *args, **kwargs):
        """Como PUT: con If-Match (la categoría en línea de la lista manda el `version` de su fila)."""
        return super().partial_update(request, *args, **kwargs)

    @transaction.atomic  # el movimiento y su registro de auditoría, o los dos o ninguno
    def perform_create(self, serializer):
        mov = serializer.save(hogar=self.hogar, creado_por=self.request.user, comercio=self._comercio(serializer))
        registrar(mov, RegistroAuditoria.Accion.CREAR, self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        esperada = version_esperada(self.request)  # sin If-Match, 428
        # Comparar y guardar sin que otro se cuele entre medias. El bloqueo dura lo que esta escritura, no lo que
        # el usuario tarda en editar: por eso es bloqueo OPTIMISTA (módulo 39)
        movimientos = Movimiento.objects.select_for_update().values_list("version", flat=True)
        if esperada is not None and movimientos.get(pk=serializer.instance.pk) != esperada:
            raise VersionCambiada()
        antes = model_to_dict(serializer.instance)
        mov = serializer.save()
        registrar(mov, RegistroAuditoria.Accion.MODIFICAR, self.request.user, antes=antes)

    @transaction.atomic
    def perform_destroy(self, instance):
        registrar(instance, RegistroAuditoria.Accion.BORRAR, self.request.user)
        instance.delete()

    def _comercio(self, serializer):
        """Reconoce el comercio por similitud del concepto (índice trigram, módulo 72)."""
        return reconocer_comercio(self.hogar, serializer.validated_data.get("concepto", ""))

    @extend_schema(
        request=RecategorizarSerializer,
        responses={200: {"type": "object", "properties": {"actualizados": {"type": "integer"}}}},
    )
    @action(detail=False, methods=["post"])
    def recategorizar(self, request, *args, **kwargs):
        datos = RecategorizarSerializer(data=request.data, context=self.get_serializer_context())
        datos.is_valid(raise_exception=True)
        with transaction.atomic():
            seleccion = self.get_queryset().filter(pk__in=datos.validated_data["ids"])
            meses = set(seleccion.dates("fecha", "month"))
            antes = {m.pk: model_to_dict(m) for m in seleccion}
            # update() no pasa por save(): la versión se sube aquí (un If-Match de antes ya no vale)
            n = seleccion.update(categoria=datos.validated_data["categoria"], revisado=True, version=F("version") + 1)
            for mov in Movimiento.objects.filter(pk__in=antes):  # auditado uno a uno, como en el backoffice
                registrar(mov, RegistroAuditoria.Accion.MODIFICAR, request.user, antes=antes[mov.pk])
            # update() no emite post_save: se avisa a mano (dashboard y presupuestos, módulos 76 y 77)
            transaction.on_commit(
                lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=self.hogar.pk, meses=meses)
            )
        return Response({"actualizados": n})

    @extend_schema(responses={(200, "text/csv"): str})
    @action(detail=False, methods=["get"])
    def exportar(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset()).values_list(
            "fecha", "concepto", "importe", "cuenta__nombre", "categoria__nombre", "etiquetas"
        )

        class Eco:
            def write(self, valor):
                return valor

        escritor = csv.writer(Eco(), delimiter=";")
        cabecera = escritor.writerow(["fecha", "concepto", "importe", "cuenta", "categoría", "etiquetas"])
        filas = (
            # el texto (de terceros) sin fórmulas; el importe, tal cual: "-12,50" es un número
            escritor.writerow(
                [f, texto_csv(c), str(i).replace(".", ","), texto_csv(cu), texto_csv(ca or ""), texto_csv(",".join(e))]
            )
            for f, c, i, cu, ca, e in qs.iterator(chunk_size=2000)
        )
        # Asíncrono: con ASGI, un generador síncrono se consumiría entero antes de enviar nada (core/streaming.py)
        respuesta = StreamingHttpResponse(
            en_asincrono(x for bloque in ([cabecera], filas) for x in bloque), content_type="text/csv; charset=utf-8"
        )
        respuesta["Content-Disposition"] = f'attachment; filename="movimientos-{self.hogar.pk}.csv"'
        respuesta["X-Accel-Buffering"] = "no"  # y que el proxy no lo acumule tampoco (módulo 65)
        return respuesta


class PresupuestoViewSet(DelHogarViewSet):
    modelo = Presupuesto
    serializer_class = PresupuestoSerializer
    pagination_class = None
    roles_por_metodo = {
        "GET": Membresia.Rol.LECTOR,
        "POST": Membresia.Rol.ADMIN,
        "PUT": Membresia.Rol.ADMIN,
        "PATCH": Membresia.Rol.ADMIN,
        "DELETE": Membresia.Rol.ADMIN,
    }

    @extend_schema(parameters=[OpenApiParameter("mes", str, description="Mes en formato AAAA-MM")])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset().select_related("categoria")
        if not self.es_esquema():
            # Validado, como en el dashboard: con el texto tal cual, ?mes=octubre llegaba al ORM y era un 500
            consulta = MesQuerySerializer(data=self.request.query_params)
            consulta.is_valid(raise_exception=True)
            if mes := consulta.validated_data.get("mes"):
                qs = qs.filter(mes=mes)
        return qs.con_gastado().order_by("categoria__orden")  # Subquery correlacionada (módulos 07 y 76)

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._con_gastado(serializer)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        self._con_gastado(serializer)

    def _con_gastado(self, serializer):
        # La instancia recién guardada no lleva la anotación `gastado`: sin releerla, la response no lo incluiría
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)


class DashboardView(HogarDesdeUrlMixin, APIView):
    """Resumen del mes. Cacheado por hogar y versión; responde 304 si el cliente ya tiene la versión actual."""

    permission_classes = [IsAuthenticated, RolEnHogar]  # GET → lector

    @extend_schema(parameters=[MesQuerySerializer], responses={200: DashboardSerializer, 304: None})
    def get(self, request, *args, **kwargs):
        consulta = MesQuerySerializer(data=request.query_params)
        consulta.is_valid(raise_exception=True)
        mes = consulta.validated_data.get("mes") or dashboard.mes_actual(self.hogar)

        # ETag barato: no hace falta calcular nada para saber si el cliente ya lo tiene (módulo 23). La versión se
        # lee UNA vez y se pasa a obtener(): si se invalida entre medias, el ETag sigue siendo el de los datos
        v = dashboard.version(self.hogar.pk)
        etag = dashboard.etag(self.hogar.pk, v, mes)
        cabeceras = {"ETag": etag, "Cache-Control": "private, no-cache"}  # el navegador guarda, pero pregunta
        if etag in request.headers.get("If-None-Match", ""):
            return Response(status=status.HTTP_304_NOT_MODIFIED, headers=cabeceras)

        datos, _ = dashboard.obtener(self.hogar, mes, v)
        return Response(DashboardSerializer(datos).data, headers=cabeceras)
