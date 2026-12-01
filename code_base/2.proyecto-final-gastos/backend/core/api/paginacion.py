import base64
import json

from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework.exceptions import NotFound
from rest_framework.pagination import CursorPagination, PageNumberPagination
from rest_framework.response import Response
from rest_framework.utils.urls import replace_query_param


class PaginacionEstandar(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"  # ?page_size=50
    max_page_size = 100  # 🔐 sin máximo, ?page_size=1000000

    def get_paginated_response(self, data):
        return Response(
            {
                "count": self.page.paginator.count,
                "total_pages": self.page.paginator.num_pages,
                "page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )

    def get_paginated_response_schema(self, schema):  # para que OpenAPI documente la forma (módulo 38)
        base = super().get_paginated_response_schema(schema)
        base["properties"].update(
            {
                "total_pages": {"type": "integer"},
                "page": {"type": "integer"},
                "page_size": {"type": "integer"},
            }
        )
        return base


class PaginacionCursor(CursorPagination):
    """Para listados largos con scroll infinito (movimientos): rendimiento constante y estable.

    Keyset sobre TODOS los campos de `ordering`: el cursor guarda la posición de la última fila
    (`fecha` e `id`) y la página siguiente es `WHERE fecha < f OR (fecha = f AND id < i)`, con el
    índice. CursorPagination de DRF solo guarda el PRIMER campo y resuelve los empates con un
    offset (módulo 37): con la fecha de un movimiento (un `DateField`, sin hora), los 300 de una
    importación son todos del mismo día, y la paginación pasaría a ser por offset, con repetidos si
    entran filas de ese día mientras se pagina. Aquí el `id` desempata, sin offset.
    """

    page_size = 50
    ordering = ("-fecha", "-id")

    def paginate_queryset(self, queryset, request, view=None):
        self.request, self.base_url = request, request.build_absolute_uri()
        self.page_size = self.get_page_size(request)
        self.campos = tuple(self.get_ordering(request, queryset, view))
        posicion, self.hacia_atras = self._leer_cursor(request)
        orden = self.campos if not self.hacia_atras else tuple(_invertir(c) for c in self.campos)
        qs = queryset.order_by(*orden)
        if posicion is not None:
            try:
                qs = qs.filter(_despues_de(self.campos, posicion, self.hacia_atras))
            except (ValidationError, ValueError, TypeError, OverflowError):  # ["patata", 1] o [f, Infinity]
                raise NotFound(self.invalid_cursor_message) from None
        filas = list(qs[: self.page_size + 1])
        hay_mas, self.filas = len(filas) > self.page_size, filas[: self.page_size]
        if self.hacia_atras:
            self.filas.reverse()
        # hacia delante, hay siguiente si sobra una fila; hacia atrás, siempre (es la página de la que se viene)
        self.hay_siguiente = hay_mas if not self.hacia_atras else True
        self.hay_anterior = posicion is not None if not self.hacia_atras else hay_mas
        return self.filas

    def get_next_link(self):
        if not (self.hay_siguiente and self.filas):
            return None
        return replace_query_param(self.base_url, self.cursor_query_param, self._cursor(self.filas[-1], False))

    def get_previous_link(self):
        if not (self.hay_anterior and self.filas):
            return None
        return replace_query_param(self.base_url, self.cursor_query_param, self._cursor(self.filas[0], True))

    def _cursor(self, fila, hacia_atras: bool) -> str:
        posicion = [_valor(getattr(fila, c.lstrip("-"))) for c in self.campos]
        return base64.urlsafe_b64encode(json.dumps({"p": posicion, "r": hacia_atras}).encode()).decode()

    def _leer_cursor(self, request):
        cursor = request.query_params.get(self.cursor_query_param)
        if not cursor:
            return None, False
        try:
            datos = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            posicion, hacia_atras = list(datos["p"]), bool(datos["r"])
        except (ValueError, KeyError, TypeError):
            raise NotFound(self.invalid_cursor_message) from None
        if len(posicion) != len(self.campos):
            raise NotFound(self.invalid_cursor_message)
        return posicion, hacia_atras


def _invertir(campo: str) -> str:
    return campo[1:] if campo.startswith("-") else f"-{campo}"


def _valor(v):
    return v.isoformat() if hasattr(v, "isoformat") else v  # fechas como texto ISO; enteros tal cual


def _despues_de(campos: tuple[str, ...], posicion: list, hacia_atras: bool) -> Q:
    """Las filas que van después de `posicion` en el orden de `campos` (o antes, si `hacia_atras`)."""
    condicion, iguales = Q(), Q()
    for campo, valor in zip(campos, posicion, strict=True):
        nombre = campo.lstrip("-")
        descendente = campo.startswith("-") != hacia_atras
        condicion |= iguales & Q(**{f"{nombre}__{'lt' if descendente else 'gt'}": valor})
        iguales &= Q(**{nombre: valor})
    return condicion
