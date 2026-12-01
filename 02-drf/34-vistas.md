# 34 · *Views* de DRF: *generic views*, *mixins*, *ViewSets* y *routers*

> **Objetivo:** conocer toda la escalera de *views* de DRF (de `@api_view` a `ModelViewSet`), entender **qué hace cada una por dentro**, sus *hooks* (`get_queryset`, `get_serializer_class`, `perform_create`…), las *extra actions* con `@action`, los *routers*, y decidir con criterio qué usar en cada *endpoint*, igual que hicimos con FBV y CBV en Django.
>
> **Documentación oficial:** [Generic views](https://www.django-rest-framework.org/api-guide/generic-views/) · [ViewSets](https://www.django-rest-framework.org/api-guide/viewsets/) · [Routers](https://www.django-rest-framework.org/api-guide/routers/) · [Classy DRF](https://www.cdrf.co/) (todas las clases con sus métodos heredados)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y basta con el módulo 32 (`APIView`) y el 33 (*serializers*): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Con `APIView` (módulo 32) ya sabes hacer un *endpoint*. Ahora toca el CRUD de los gastos: listar, crear, ver uno, editarlo (entero o en parte) y borrarlo. Son **seis operaciones en dos URLs**, y cada una repite lo mismo:

1. **Buscar los objetos** del usuario (y solo los suyos).
2. **Buscar uno por `pk`** dentro de esos, o responder 404.
3. **Crear el *serializer*** con el `context`, validar y guardar.
4. **Responder** con el *status code* que toca: 200, 201 con el *resource* creado, 204 sin *body*.
5. **Paginar y filtrar** la lista.

Ahora multiplica por libros, autores, préstamos, categorías, cuentas… Son cientos de líneas casi idénticas. Y lo peligroso no es escribirlas, es **olvidarse una vez** del filtro por usuario: un *endpoint* de detalle que busca en `Gasto.objects.all()` deja ver gastos ajenos cambiando el id de la URL (*IDOR*, *Insecure Direct Object Reference*).

DRF ya trae ese código escrito, en piezas que se combinan: ***generic views*** (`GenericAPIView`), ***mixins*** (una *action* cada uno), ***ViewSets*** (todas las *actions* de un *resource* en una clase) y ***routers*** (generan las URLs). Tú solo rellenas los huecos (*hooks*): **qué objetos** (`get_queryset()`), **con qué *serializer*** (`get_serializer_class()`) y **qué añadir al guardar** (`perform_create()`).

### La idea en una imagen: una escalera

![La escalera de views de DRF](img/34-escalera.svg)

- **Cada peldaño escribe por ti un poco más que el anterior.** Es una escalera de abstracción, no de herencia: `ModelViewSet` no hereda de `ListCreateAPIView`. La herencia real:

  ```text
  APIView → GenericAPIView
  GenericAPIView + ListModelMixin + CreateModelMixin = ListCreateAPIView
  GenericAPIView + ViewSetMixin                      = GenericViewSet
  GenericViewSet + los cinco mixins                  = ModelViewSet
  APIView + ViewSetMixin                             = ViewSet
  ```

  `ViewSetMixin` es lo que cambia `get()`/`post()` por *actions* y permite el *router*.
- **Bajar no es mejor ni peor**: ganas código hecho a cambio de convenciones que tienes que conocer. Un CRUD estándar baja hasta `ModelViewSet`; un *dashboard* se queda en `APIView`.
- **`GenericAPIView` es el peldaño clave**: todo lo que hay debajo usa sus métodos (`get_queryset()`, `get_object()`, `get_serializer()`). Si filtras en `get_queryset()`, **lista, detalle, edición y borrado quedan protegidos a la vez**.

![Un ViewSet + un router](img/34-router.svg)

- Un ***ViewSet*** no tiene métodos `get()`/`post()`, sino ***actions***: `list`, `create`, `retrieve`, `update`, `partial_update`, `destroy`. Dentro, `self.action` te dice cuál se está ejecutando.
- El ***router*** traduce cada pareja (*HTTP method*, URL) a una *action* y genera las URLs (y sus nombres: `gasto-list`, `gasto-detail`).
- Las operaciones que no son CRUD (`devolver`, `exportar`) son ***extra actions*** con `@action`: `detail=True` cuelga de un objeto (`/gastos/7/devolver/`); `detail=False`, de la colección (`/gastos/exportar/`).

Piénsalo como una **franquicia**: el *ViewSet* es el local con la cocina ya montada (las *actions*), el *router* es el cartel que dice a cada cliente a qué ventanilla ir, y tú solo decides la carta del día (`get_queryset`) y qué se apunta en cada pedido (`perform_create`).

| | Sobrescribir la *action* (`create()`) | Sobrescribir el *hook* (`perform_create()`) |
|---|---|---|
| Qué cambias | Todo: validar, guardar, responder | Solo el "guardar" |
| Lo que sigue funcionando solo | Nada: lo reescribes tú | Validación, 201, el formato de la *response* |
| Úsalo cuando | La entrada o la salida son distintas (un *serializer* de entrada y otro de salida, un *service*) | Hay que añadir datos que no vienen del cliente (`usuario`, `hogar`) |

### Pruébalo: un CRUD completo en una clase

Un solo archivo con un *model*, un *serializer*, un `ModelViewSet` y un *router*. Ana crea, lista, edita y borra; Luis tiene un gasto que Ana no debe ver.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/34-viewset/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `viewset_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/34-viewset && cd ~/cursos/labs/34-viewset
# crea viewset_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python viewset_lab.py
```

```python
# viewset_lab.py: un CRUD completo con ModelViewSet + router
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x", INSTALLED_APPS=[
        "django.contrib.auth", "django.contrib.contenttypes", "rest_framework", "__main__"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    REST_FRAMEWORK={"DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"]},
)
django.setup()
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection, models
from rest_framework import routers, serializers, viewsets
from rest_framework.test import APIClient

class Gasto(models.Model):
    usuario = models.ForeignKey(User, on_delete=models.CASCADE)
    concepto = models.CharField(max_length=50)
    importe = models.DecimalField(max_digits=8, decimal_places=2)

class GastoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Gasto
        fields = ["id", "concepto", "importe"]

class GastoViewSet(viewsets.ModelViewSet):            # list, create, retrieve, update, destroy
    serializer_class = GastoSerializer

    def get_queryset(self):                           # 🔐 solo los míos
        return Gasto.objects.filter(usuario=self.request.user)

    def perform_create(self, serializer):             # el dueño lo pone el servidor
        serializer.save(usuario=self.request.user)

router = routers.SimpleRouter()
router.register("gastos", GastoViewSet, basename="gasto")
urlpatterns = router.urls

call_command("migrate", verbosity=0)               # tablas de auth
with connection.schema_editor() as editor:            # y la de Gasto, sin migrations
    editor.create_model(Gasto)
ana, luis = User.objects.create(username="ana"), User.objects.create(username="luis")
del_luis = Gasto.objects.create(usuario=luis, concepto="Taxi", importe="12.00")

print([str(u.pattern) for u in urlpatterns])
api = APIClient()
api.force_authenticate(ana)
r = api.post("/gastos/", {"concepto": "Mercadona", "importe": "23.45"}, format="json")
print("POST   /gastos/  ", r.status_code, r.json())
print("GET    /gastos/  ", api.get("/gastos/").json())
print(f"GET    /gastos/{del_luis.pk}/", api.get(f"/gastos/{del_luis.pk}/").status_code, "(el de Luis)")
print(f"PATCH  /gastos/{r.json()['id']}/", api.patch(f"/gastos/{r.json()['id']}/", {"importe": "20"}).json())
print(f"DELETE /gastos/{r.json()['id']}/", api.delete(f"/gastos/{r.json()['id']}/").status_code)
```

```text
['^gastos/$', '^gastos/(?P<pk>[^/.]+)/$']
POST   /gastos/   201 {'id': 2, 'concepto': 'Mercadona', 'importe': '23.45'}
GET    /gastos/   [{'id': 2, 'concepto': 'Mercadona', 'importe': '23.45'}]
GET    /gastos/1/ 404 (el de Luis)
PATCH  /gastos/2/ {'id': 2, 'concepto': 'Mercadona', 'importe': '20.00'}
DELETE /gastos/2/ 204
```

Lo que tienes que ver:

- **El *router* genera dos URLs** (lista y detalle) y el *ViewSet* responde a cinco *HTTP methods* con seis *actions*. Tú has escrito dos métodos de tres líneas.
- **El gasto de Luis da 404, no 403.** `get_object()` busca **dentro** de `get_queryset()`: para Ana, ese gasto no existe. Y no le dices que existe.
- **Ana no envía `usuario`**: lo pone `perform_create()`. El cliente no puede crear gastos a nombre de otro.
- Juega con ello: cambia el `get_queryset()` por un atributo `queryset = Gasto.objects.all()`. Ahora el `GET /gastos/` devuelve **los dos** gastos y el de Luis da **200**. Es el *IDOR* de arriba, y nada falla ni avisa.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `get_queryset()` filtrado por usuario | Qué objetos existen para quien pide (lista **y** detalle) | *IDOR*: cualquiera ve, edita o borra lo ajeno cambiando el id |
| `perform_create()` / `perform_update()` | Añadir lo que no viene del cliente (`usuario`, `hogar`) | El cliente lo envía (y puede mentir) o la BD da `IntegrityError` |
| `get_serializer_class()` + `self.action` | Un *serializer* ligero para la lista y otro completo para el detalle | Listas lentas con todo anidado, o un detalle pobre |
| `get_serializer()` (no `MiSerializer(...)`) | El *serializer* recibe el `context` (`request`, `view`) | Sin URLs absolutas ni `queryset` filtrados por usuario en el *serializer* |
| *Mixins* a medida (`GenericViewSet` + …) | Exponer solo las *actions* que tienen sentido | Un `PUT` o un `DELETE` de préstamos que nadie pidió |
| `@action(detail=True/False)` | Operaciones de negocio con su URL (`/prestamos/7/devolver/`) | La regla escondida en un `perform_update` ("si el estado pasa a devuelto…") |
| *Router* | Las URLs y sus nombres, siempre iguales | `path()` a mano para cada *resource*, con nombres distintos en cada app |
| `select_related` / `prefetch_related` en `get_queryset()` | Las relaciones del *serializer* en pocas *queries* | *N+1 queries* en la lista |

### Dónde lo verás

- **En la biblioteca de prácticas**, `catalogo/api/views.py`: `LibroViewSet` (`ModelViewSet`, *serializer* distinto para `list`) y `AutorViewSet` (por `slug`). En `prestamos/api/views.py`, `PrestamoViewSet`: solo `list` y `retrieve` + `create` propio + las *actions* `devolver`, `renovar` y `vencidos`.
- **En Gastos**, `finanzas/api/views.py` (módulo 73): `DelHogarViewSet` es la base de todos los *resources* de un hogar (`get_queryset()` filtra por el hogar de la URL y `perform_create()` lo asigna), y `MovimientoViewSet` añade las *actions* `recategorizar` y `exportar` (`detail=False`). `finanzas/api/urls.py` los registra en un `DefaultRouter`.
- **En Gastos**, `DashboardView` (módulo 77) se queda en `APIView`: no hay *resource* que listar ni editar.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En un <code>ModelViewSet</code> filtras por usuario en <code>get_queryset()</code>. ¿Qué pasa con un <code>DELETE /gastos/{id ajeno}/</code>?</summary>

404. `destroy()` llama a `get_object()`, que busca dentro de `get_queryset()`. Un único filtro protege `retrieve`, `update`, `partial_update` y `destroy` a la vez.
</details>

<details>
<summary>2. Al crear un movimiento hay que asignar el hogar de la URL. ¿Sobrescribes <code>create()</code> o <code>perform_create()</code>?</summary>

`perform_create()`: `serializer.save(hogar=self.hogar)`. La validación, el 201 y la *response* siguen siendo los de DRF. `create()` solo si cambian la entrada o la salida.
</details>

<details>
<summary>3. Los préstamos se listan y se consultan, pero nunca se editan ni se borran: solo se devuelven y se renuevan. ¿Qué clase usas?</summary>

`GenericViewSet` + `ListModelMixin` + `RetrieveModelMixin` + dos `@action(detail=True)`. Con `ModelViewSet` expondrías un `PUT` y un `DELETE` que se saltan las reglas de negocio (§9).
</details>

<details>
<summary>4. <code>GET /api/v1/dashboard/?mes=2026-10</code>: totales por categoría y por día. ¿<code>ViewSet</code> o <code>APIView</code>?</summary>

`APIView`. No hay un *resource* que listar, crear o borrar: es un cálculo. Un *ViewSet* solo te daría convenciones que no usas.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son la escalera peldaño a peldaño: la escalera (§1), `GenericAPIView` (§2), los *mixins* (§3), las *generic views* concretas y sus *hooks* (§4), *ViewSets* y *routers* (§5), las *extra actions* con `@action` (§6), los *resources* anidados (§7), detalles útiles (§8) y cómo elegir para cada *endpoint* (§9).

---

## 1. La escalera de abstracción (*abstraction*)

```
@api_view (función)                ← control total, nada automático
APIView (clase)                    ← métodos get/post…, sin modelo
GenericAPIView                     ← + queryset, serializer_class, get_object, paginación, filtros
GenericAPIView + mixins            ← + list/create/retrieve/update/destroy ya escritos
ListCreateAPIView, RetrieveUpdateDestroyAPIView…   ← mixins ya combinados
ViewSet / GenericViewSet           ← varias acciones en una clase + router
ModelViewSet                       ← CRUD completo en 3 líneas
```

Cuanto más arriba, más control y más código; cuanto más abajo, menos código y más convenciones que conocer. **Ninguna es "la buena"**: se eligen por *endpoint* (sección 9).

## 2. `GenericAPIView`: la base de todo

Añade a `APIView` lo necesario para trabajar con un *model*:

| Atributo / método | Para qué |
|---|---|
| `queryset` / `get_queryset()` | Los objetos que la *view* puede ver |
| `serializer_class` / `get_serializer_class()` | Qué *serializer* usar |
| `get_serializer(*args, **kwargs)` | Instancia el *serializer* **con el `context`** (*request*, *view*) |
| `get_object()` | Busca por `lookup_field` (por defecto `pk`) **dentro de `get_queryset()`**, comprueba las *object permissions* (¿puede este usuario tocar **este** objeto?, módulo 36) y lanza 404 |
| `lookup_field` | Campo del *model* por el que se busca (`pk` por defecto; `slug`, `uuid`…) |
| `lookup_url_kwarg` | Nombre del parámetro en la URL si no coincide con `lookup_field` (por ejemplo, `libro_pk`) |
| `filter_queryset(qs)` | Aplica los `filter_backends` (módulo 37) |
| `paginate_queryset(qs)` / `get_paginated_response(data)` | *Pagination* (módulo 37) |

> 🔐 **`get_queryset()` es tu primera barrera de *security*.** `get_object()` busca dentro de él, así que si el `queryset` ya está filtrado por usuario, un id ajeno da **404** automáticamente.

## 3. Los *mixins*

Cada *mixin* implementa **una *action*** usando los métodos de `GenericAPIView`:

```python
# Así es (simplificado) CreateModelMixin en el código de DRF
class CreateModelMixin:
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def perform_create(self, serializer):
        serializer.save()
```

| *Mixin* | Método | *Hook* para personalizar |
|---|---|---|
| `ListModelMixin` | `list()` | `get_queryset`, *filters*, *pagination* |
| `CreateModelMixin` | `create()` | `perform_create(serializer)` |
| `RetrieveModelMixin` | `retrieve()` | `get_object` |
| `UpdateModelMixin` | `update()`, `partial_update()` | `perform_update(serializer)` |
| `DestroyModelMixin` | `destroy()` | `perform_destroy(instance)` |

Lo normal es **no** sobrescribir (*override*) `create()` sino el *hook* `perform_create()`.

## 4. *Generic views* concretas

Combinaciones listas para usar:

```python
# catalogo/api/views.py
from django.db.models import Count, Q
from rest_framework import generics, permissions

from catalogo.models import Ejemplar, Libro
from .serializers import LibroListaSerializer, LibroSerializer


class LibroListCreate(generics.ListCreateAPIView):            # GET lista, POST crea
    serializer_class = LibroSerializer

    def get_queryset(self):
        return (Libro.objects
                .annotate(ejemplares_disponibles=Count(
                    "ejemplares", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True))
                .prefetch_related("autores", "generos")
                .order_by("titulo"))

    def get_serializer_class(self):
        return LibroListaSerializer if self.request.method == "GET" else LibroSerializer


class LibroDetalle(generics.RetrieveUpdateDestroyAPIView):    # GET, PUT, PATCH, DELETE
    serializer_class = LibroSerializer
    queryset = Libro.objects.prefetch_related("autores", "generos")
```

Disponibles: `CreateAPIView`, `ListAPIView`, `RetrieveAPIView`, `DestroyAPIView`, `UpdateAPIView`, `ListCreateAPIView`, `RetrieveUpdateAPIView`, `RetrieveDestroyAPIView`, `RetrieveUpdateDestroyAPIView`.

> ⚠️ **Atributo `queryset` o método `get_queryset()`**: dos cosas que conviene separar.
> - **El atributo se construye una sola vez**, cuando Python lee la clase: en ese momento no hay `request` ni usuario, así que `queryset = Gasto.objects.filter(usuario=???)` no puede filtrar por quien pide. Todo lo que dependa de la *request* va en `get_queryset()`.
> - **Construirlo no es ejecutarlo.** El atributo es un *QuerySet* sin evaluar, y el `get_queryset()` de DRF devuelve `self.queryset.all()`: una copia nueva, sin resultados, en cada *request*. Si sobrescribes `get_queryset()` y devuelves `self.queryset` tal cual, la primera *request* llenaría su *cache* de resultados y las siguientes verían datos viejos. Es una pregunta típica de entrevista.

### Los *hooks* en la práctica

```python
class GastoListCreate(generics.ListCreateAPIView):
    serializer_class = GastoSerializer

    def get_queryset(self):
        # 🔐 solo gastos de los hogares del usuario
        return (Gasto.objects
                .filter(hogar__miembros=self.request.user)
                .select_related("categoria", "creado_por"))

    def perform_create(self, serializer):
        # datos que no vienen del cliente
        serializer.save(creado_por=self.request.user, hogar=self.request.user.hogar_activo)
```

## 5. *ViewSets*

Un *ViewSet* agrupa **todas las *actions* de un *resource*** en una clase. En vez de `get`/`post`, define ***actions***: `list`, `create`, `retrieve`, `update`, `partial_update`, `destroy`. Un ***router*** genera las URLs.

```python
# catalogo/api/views.py
from rest_framework import viewsets
from rest_framework.permissions import DjangoModelPermissions


class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = [DjangoModelPermissions]   # escribir, según los groups (la nota de abajo)
    queryset = Libro.objects.none()                 # para el schema OpenAPI (módulo 38)

    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            qs = qs.annotate(ejemplares_disponibles=Count(
                "ejemplares", filter=Q(ejemplares__estado=Ejemplar.Estado.DISPONIBLE), distinct=True))
        return qs.order_by("titulo")

    def get_serializer_class(self):
        if self.action == "list":
            return LibroListaSerializer
        return LibroSerializer
```

```python
# catalogo/api/urls.py
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("libros", views.LibroViewSet, basename="libro")
router.register("autores", views.AutorViewSet, basename="autor")

urlpatterns = router.urls
```

URLs generadas:

| URL | *Method* | *Action* | Nombre |
|---|---|---|---|
| `/libros/` | GET | `list` | `libro-list` |
| `/libros/` | POST | `create` | `libro-list` |
| `/libros/{pk}/` | GET | `retrieve` | `libro-detail` |
| `/libros/{pk}/` | PUT / PATCH | `update` / `partial_update` | `libro-detail` |
| `/libros/{pk}/` | DELETE | `destroy` | `libro-detail` |

`basename` es el prefijo de los nombres de las URLs (`libro-list`, `libro-detail`). El *router* lo deduce del atributo `queryset`, pero aquí el `queryset` de la clase está vacío (el de verdad sale de `get_queryset()`), así que se lo damos. `DefaultRouter` es igual que `SimpleRouter` más una *view* en `/api/v1/` que lista los *endpoints* (la *API root*) y sufijos de formato (`/libros.json`): no los necesitamos.

`self.action` te dice qué *action* se está ejecutando: úsalo para cambiar el *serializer*, el `queryset` o las *permissions* por *action*.

> 🔐 `permission_classes`: con solo el `IsAuthenticated` global del módulo 32, **cualquier socio** crearía, editaría y borraría libros. `DjangoModelPermissions` deja leer a todos los autenticados y escribir según las *permissions* `add/change/delete_libro` de los *groups* del módulo 14; deduce el *model* de `get_queryset()`. Los afinarás en el módulo 36.
>
> `queryset = Libro.objects.none()`: drf-spectacular (módulo 38) lo usa al generar el *schema*, cuando no siempre puede llamar a `get_queryset()` (no hay usuario real).

### *ViewSets* parciales

No todo *resource* necesita todas las *actions*. Combina `GenericViewSet` con los *mixins* que quieras:

```python
from rest_framework import mixins, viewsets


class PrestamoViewSet(mixins.ListModelMixin,
                      mixins.RetrieveModelMixin,
                      mixins.CreateModelMixin,
                      viewsets.GenericViewSet):            # sin update ni destroy
    ...
```

`ReadOnlyModelViewSet` = list + retrieve. `viewsets.ViewSet` (sin "Generic") es como `APIView`: defines tú cada *action* sin `queryset` ni *serializer*.

## 6. *Extra actions* con `@action`

Para operaciones que no son CRUD (`devolver`, `renovar`, `reprocesar`, `exportar`):

```python
# prestamos/api/views.py
from django.utils.translation import gettext as _
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from catalogo.models import Ejemplar
from prestamos import services
from prestamos.models import Prestamo

from .serializers import PrestamoSerializer, PrestarSerializer


def prestamos_visibles(user):
    """El socio, los suyos; el bibliotecario, todos (la regla del módulo 14)."""
    qs = Prestamo.objects.all()
    return qs if user.has_perm("prestamos.view_prestamo") else qs.filter(socio=user)


def conflicto(error: Exception) -> Response:
    return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)


class PrestamoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Sin update ni destroy: un préstamo cambia solo con acciones de negocio."""

    serializer_class = PrestamoSerializer
    queryset = Prestamo.objects.none()  # solo para el esquema OpenAPI: el real es get_queryset()

    def get_queryset(self):
        return (
            prestamos_visibles(self.request.user)
            .select_related("ejemplar__libro", "multa")
            .order_by("-fecha_inicio")
        )

    def create(self, request, *args, **kwargs):  # POST /prestamos/ → servicio
        entrada = PrestarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            prestamo = services.prestar(entrada.validated_data["ejemplar_id"], request.user)
        except Ejemplar.DoesNotExist:
            return Response(
                {"ejemplar_id": [_("No existe ese ejemplar.")]}, status=status.HTTP_400_BAD_REQUEST
            )
        except services.EjemplarNoDisponible as error:
            return conflicto(error)
        except services.LimitePrestamosAlcanzado as error:  # el máximo del perfil (módulo 15)
            return Response({"detail": str(error)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        prestamo = self.get_queryset().get(pk=prestamo.pk)  # fecha_inicio la pone la BD
        return Response(self.get_serializer(prestamo).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/devolver/
    def devolver(self, request, pk=None, **kwargs):
        try:
            prestamo = services.devolver(self.get_object())  # get_object: ajeno → 404
        except services.PrestamoYaDevuelto:
            return conflicto(_("El préstamo ya estaba devuelto."))
        return Response(self.get_serializer(prestamo).data)

    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/renovar/
    def renovar(self, request, pk=None, **kwargs):
        try:
            prestamo = services.renovar(self.get_object())
        except services.PrestamoNoRenovable as error:
            return conflicto(error)
        return Response(self.get_serializer(prestamo).data)

    @action(detail=False, methods=["get"])  # GET /prestamos/vencidos/
    def vencidos(self, request, **kwargs):
        qs = self.filter_queryset(self.get_queryset().vencidos())
        pagina = self.paginate_queryset(qs)
        if pagina is None:  # sin paginación configurada (llega en el módulo 37)
            return Response(self.get_serializer(qs, many=True).data)
        return self.get_paginated_response(self.get_serializer(pagina, many=True).data)
```

- `detail=True` → sobre un objeto (`/{pk}/accion/`); `detail=False` → sobre la colección.
- Las excepciones del *service* se traducen aquí: 409 si la petición choca con el *state* del préstamo o del ejemplar (`EjemplarNoDisponible`, `PrestamoYaDevuelto`, `PrestamoNoRenovable`) y 422 si la rechaza una regla del socio (`LimitePrestamosAlcanzado`), como en el módulo 32 §2. Sin el `try/except` serían un 500. En el módulo 38 un *exception handler* hará esa traducción para toda la API y estos `try/except` desaparecen.
- `vencidos` llama a mano a `filter_queryset` y `paginate_queryset` porque una *action* no hereda lo que hace `list()`: sin ellas no se aplicarían los filtros ni la paginación. `paginate_queryset` devuelve `None` si no hay *pagination* configurada, y `get_paginated_response(None)` fallaría: de ahí el `if`.
- `prestamos_visibles` es la regla del módulo 32: el socio ve los suyos y el bibliotecario, todos (por eso puede devolver un préstamo ajeno). `get_object()` busca dentro de ese *queryset*: un préstamo ajeno da 404.
- Opciones: `url_path="exportar-csv"`, `serializer_class=...`, `permission_classes=[...]`, `throttle_classes=[...]`.
- `**kwargs` recoge `version` (por el *versioning* en la URL).
- Como `create` ya no hereda de `CreateModelMixin`, lo hemos escrito nosotros: el *router* lo detecta igualmente porque el método se llama `create`.

> 💡 Se importa el módulo (`services.devolver(...)`) porque las *actions* `devolver` y `renovar` se llaman igual que las funciones del *service*.

## 7. *Resources* anidados (*nested resources*)

`/libros/{libro_pk}/ejemplares/`: sin librerías extra, con una *view* que filtra por el *kwarg*:

```python
class EjemplaresDeLibro(generics.ListCreateAPIView):
    serializer_class = EjemplarSerializer

    def get_libro(self):
        return get_object_or_404(Libro, pk=self.kwargs["libro_pk"])

    def get_queryset(self):
        return Ejemplar.objects.filter(libro_id=self.kwargs["libro_pk"]).order_by("codigo")

    def perform_create(self, serializer):
        serializer.save(libro=self.get_libro())

# urls.py
urlpatterns = router.urls + [
    path("libros/<int:libro_pk>/ejemplares/", views.EjemplaresDeLibro.as_view(), name="libro-ejemplares"),
]
```

Para anidamientos más profundos existe `drf-nested-routers`. Regla práctica: **no anides más de un nivel**; `/ejemplares/{pk}/` también debe existir para acceder directamente.

## 8. Cosas que conviene saber

- **`get_serializer` y no `MiSerializer(...)`** dentro de las *views*: así lleva el `context` (la *request* para URLs absolutas, el usuario para *permissions* por *field*).
- **`perform_destroy`** para borrado lógico (*soft delete*, módulo 08): `instance.borrar()` en vez de `instance.delete()`.
- **`get_success_headers`** solo añade el *header* `Location` al 201 si los datos tienen un *field* `url` (`HyperlinkedModelSerializer`); con nuestros `ModelSerializer`, que llevan `id`, devuelve `{}`. `Location` es opcional en REST: el cliente ya recibe el `id` en el *body*. Si lo quieres, sobrescribe `get_success_headers()` con `reverse("libro-detail", kwargs={"pk": data["id"]}, request=self.request)`.
- ***Transactions***: si `perform_create` toca varias tablas, `ATOMIC_REQUESTS = True` (módulo 09) o, mejor, `@transaction.atomic` en el *service*. Todas las reglas juntas (`on_commit`, `select_for_update`, `set_rollback`), en el módulo 39 §5.
- **Escrituras en bloque**: una *action* `@action(detail=False, methods=["post"], url_path="en-bloque")` con `get_serializer(data=request.data, many=True, allow_empty=False, max_length=100)`; el `ListSerializer` propio y el `bulk_create`, en el módulo 33 §11b (`POST /autores/en-bloque/`).
- ***Responses* que no son JSON** (CSV, PDF): devuelve un `HttpResponse`/`StreamingHttpResponse`/`FileResponse` de Django desde una *action*; DRF lo deja pasar sin renderizar (módulo 38).

## 9. ¿Qué uso para cada *endpoint*?

Como con FBV/CBV (módulo 04), elige por *endpoint*:

| Situación | Elección | Ejemplo del proyecto |
|---|---|---|
| CRUD estándar de un *resource* | `ModelViewSet` | Categorías, presupuestos, cuentas |
| *Resource* con algunas *actions* CRUD + acciones de negocio | `GenericViewSet` + *mixins* + `@action` | Préstamos, tickets (`reprocesar`), importaciones |
| Un *endpoint* suelto sobre un *model* | *Generic view* concreta | `GET /me/` (`RetrieveUpdateAPIView` con `get_object` = `request.user`) |
| Lógica que no encaja en un *resource* (estadísticas, búsqueda global, *webhooks*) | `APIView` o `@api_view` | Dashboard, `POST /webhooks/banco/` |
| Algo muy pequeño y único | `@api_view` | `GET /health/`, `GET /estadisticas/` |

Señales de que has bajado demasiado en la escalera: sobrescribes `create()`, `list()` **y** `retrieve()` enteros de un `ModelViewSet` → probablemente era una `APIView`. Señales de que te has quedado arriba: copias el mismo `get`/`post` con *pagination* y *filters* en cinco `APIView` → es un *ViewSet*.

### `GET /me/` con una *generic view*

```python
class Yo(generics.RetrieveUpdateAPIView):
    serializer_class = UsuarioSerializer

    def get_object(self):
        return self.request.user
```

---

## ❌ Errores típicos

- `queryset = Modelo.objects.all()` en datos privados sin `get_queryset()` filtrado (IDOR).
- Instanciar el *serializer* a mano sin `context`.
- Sobrescribir `create()` del *mixin* cuando bastaba `perform_create()`.
- `ModelViewSet` para todo, exponiendo `DELETE` y `PUT` que nadie pidió.
- Acciones de negocio metidas en `perform_update` según qué *field* cambia ("si estado pasa a devuelto…") en vez de un `@action` explícito.
- Olvidar `**kwargs` (o `version`) en las *actions* con *versioning* en la URL.
- N+1 por no poner `select_related`/`prefetch_related` en `get_queryset()`.

---

## 🏋️ Ejercicio

1. Convierte el CRUD de libros a `LibroViewSet` con *router*, *serializer* de lista distinto y `ejemplares_disponibles` anotado solo en `list`.
2. Crea `AutorViewSet` (ModelViewSet) buscando por `slug` (`lookup_field = "slug"`).
3. Crea `PrestamoViewSet` sin update/destroy, con `create` que use el *service* `prestar` y las *actions* `devolver`, `renovar` (los *services* de los módulos 32 y 13) y `vencidos`.
4. Añade `GET/PATCH /api/v1/auth/me/` con `RetrieveUpdateAPIView`.
5. Explica por escrito, para cada *endpoint* de tu API, por qué has elegido ese tipo de *view*.

<details>
<summary>Solución</summary>

**1 y 2. Catálogo.** Al final de `catalogo/api/views.py`. El listado usa `con_disponibles()` del módulo 33; borrar un libro con préstamos es `409` (la BD lo impide con `PROTECT`); el `slug` del autor lo genera el servidor:

```python
# ── módulo 34: ViewSets ──
from django.db.models import ProtectedError  # noqa: E402
from django.utils.translation import gettext as _  # noqa: E402
from rest_framework import status, viewsets  # noqa: E402
from rest_framework.permissions import DjangoModelPermissions  # noqa: E402

from catalogo.models import Autor  # noqa: E402

from .serializers import AutorSerializer, LibroListaSerializer, LibroSerializer  # noqa: E402


class LibroViewSet(viewsets.ModelViewSet):
    # Leer: cualquier usuario autenticado. Crear/editar/borrar: quien tenga add/change/delete_libro
    # (los bibliotecarios). Sin esto, cualquier socio podría borrar el catálogo. Más en el módulo 36.
    permission_classes = [DjangoModelPermissions]
    queryset = Libro.objects.none()  # para el esquema OpenAPI

    def get_queryset(self):
        qs = Libro.objects.prefetch_related("autores", "generos")
        if self.action == "list":
            qs = qs.con_disponibles()  # la anotación solo donde se usa
        return qs.order_by("titulo")

    def get_serializer_class(self):
        return LibroListaSerializer if self.action == "list" else LibroSerializer

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:  # tiene ejemplares con préstamos: la BD lo impide (PROTECT)
            return Response(
                {"detail": _("El libro tiene préstamos registrados y no se puede borrar.")},
                status=status.HTTP_409_CONFLICT,
            )


class AutorViewSet(viewsets.ModelViewSet):
    permission_classes = [DjangoModelPermissions]
    queryset = Autor.objects.order_by("nombre")
    serializer_class = AutorSerializer
    lookup_field = "slug"  # /autores/frank-herbert/

    def perform_create(self, serializer):
        from django.utils.text import slugify

        serializer.save(slug=slugify(serializer.validated_data["nombre"]))
```

```python
# catalogo/api/urls.py
from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()  # DefaultRouter añadiría una vista raíz que no necesitamos
router.register("libros", views.LibroViewSet, basename="libro")
router.register("autores", views.AutorViewSet, basename="autor")

urlpatterns = [
    path("estadisticas/", views.estadisticas_catalogo, name="api-estadisticas"),
    path("estadisticas-cbv/", views.EstadisticasCatalogo.as_view(), name="api-estadisticas-cbv"),
    *router.urls,
]
```

> Con los *groups* del módulo 14, un bibliotecario **crea y edita** libros pero **no los borra** (no tiene `delete_libro`), ni crea autores (no tiene `add_autor`). `DjangoModelPermissions` lo respeta sin una línea más; los tests lo comprueban. Si quieres que puedan, añade la *permission* en una *data migration*, no en el código de la *view*.

**3. Préstamos.** No hace falta lógica nueva: `renovar` es el *service* del módulo 13 (el mismo que usan el enlace firmado, la CBV del 14 y el admin del 18), y la *action* solo lo expone por HTTP.

El *serializer* de salida gana el *field* `multa`, porque `devolver` ahora responde con el préstamo completo:

```python
# prestamos/api/serializers.py
from rest_framework import serializers

from catalogo.models import Libro
from prestamos.models import Prestamo


class PrestarSerializer(serializers.Serializer):
    """ENTRADA: lo único que el cliente puede decidir. El socio es quien llama."""

    ejemplar_id = serializers.IntegerField(min_value=1)


class LibroMiniSerializer(serializers.ModelSerializer):
    class Meta:
        model = Libro
        fields = ["id", "titulo", "isbn"]


class PrestamoSerializer(serializers.ModelSerializer):
    """SALIDA: el préstamo con su libro anidado."""

    libro = LibroMiniSerializer(source="ejemplar.libro", read_only=True)
    ejemplar = serializers.CharField(source="ejemplar.codigo", read_only=True)
    multa = serializers.SerializerMethodField()

    class Meta:
        model = Prestamo
        fields = ["id", "libro", "ejemplar", "estado", "fecha_inicio", "fecha_limite", "multa"]
        read_only_fields = fields

    def get_multa(self, prestamo) -> str | None:
        # select_related("multa") en la vista: si no, una consulta por préstamo
        multa = getattr(prestamo, "multa", None)  # OneToOne inverso: no existe → AttributeError
        return str(multa.importe_base) if multa else None
```

El `ViewSet` sustituye a `CrearPrestamo` y `DevolverPrestamo` de los módulos 32 y 33. Se importa el **módulo** `services` para que las *actions* `devolver`/`renovar` no se confundan con las funciones del mismo nombre:

```python
# prestamos/api/views.py
from django.utils.translation import gettext as _
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from catalogo.models import Ejemplar
from prestamos import services
from prestamos.models import Prestamo

from .serializers import PrestamoSerializer, PrestarSerializer


def prestamos_visibles(user):
    """El socio, los suyos; el bibliotecario, todos (la regla del módulo 14)."""
    qs = Prestamo.objects.all()
    return qs if user.has_perm("prestamos.view_prestamo") else qs.filter(socio=user)


def conflicto(error: Exception) -> Response:
    return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)


class PrestamoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Sin update ni destroy: un préstamo cambia solo con acciones de negocio."""

    serializer_class = PrestamoSerializer
    queryset = Prestamo.objects.none()  # solo para el esquema OpenAPI: el real es get_queryset()

    def get_queryset(self):
        return (
            prestamos_visibles(self.request.user)
            .select_related("ejemplar__libro", "multa")
            .order_by("-fecha_inicio")
        )

    def create(self, request, *args, **kwargs):  # POST /prestamos/ → servicio
        entrada = PrestarSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            prestamo = services.prestar(entrada.validated_data["ejemplar_id"], request.user)
        except Ejemplar.DoesNotExist:
            return Response(
                {"ejemplar_id": [_("No existe ese ejemplar.")]}, status=status.HTTP_400_BAD_REQUEST
            )
        except services.EjemplarNoDisponible as error:
            return conflicto(error)
        except services.LimitePrestamosAlcanzado as error:  # el máximo del perfil (módulo 15)
            return Response({"detail": str(error)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        prestamo = self.get_queryset().get(pk=prestamo.pk)  # fecha_inicio la pone la BD
        return Response(self.get_serializer(prestamo).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/devolver/
    def devolver(self, request, pk=None, **kwargs):
        try:
            prestamo = services.devolver(self.get_object())  # get_object: ajeno → 404
        except services.PrestamoYaDevuelto:
            return conflicto(_("El préstamo ya estaba devuelto."))
        return Response(self.get_serializer(prestamo).data)

    @action(detail=True, methods=["post"])  # POST /prestamos/{pk}/renovar/
    def renovar(self, request, pk=None, **kwargs):
        try:
            prestamo = services.renovar(self.get_object())
        except services.PrestamoNoRenovable as error:
            return conflicto(error)
        return Response(self.get_serializer(prestamo).data)

    @action(detail=False, methods=["get"])  # GET /prestamos/vencidos/
    def vencidos(self, request, **kwargs):
        qs = self.filter_queryset(self.get_queryset().vencidos())
        pagina = self.paginate_queryset(qs)
        if pagina is None:  # sin paginación configurada (llega en el módulo 37)
            return Response(self.get_serializer(qs, many=True).data)
        return self.get_paginated_response(self.get_serializer(pagina, many=True).data)
```

```python
# prestamos/api/urls.py
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("prestamos", views.PrestamoViewSet, basename="prestamo")

urlpatterns = router.urls
```

> Adapta el test del módulo 32 `test_devolver_en_plazo`: la respuesta ya no es `{"id", "estado", "multa"}` sino el préstamo completo, así que comprueba esos tres *fields* dentro de `r.json()`.

- `queryset = Prestamo.objects.none()`: drf-spectacular lo usa para saber el *model* (y el tipo del `{id}` de la URL). Sin él, `manage.py check` da `drf_spectacular.W001` y el test de `check --deploy` del módulo 29 falla.
- `select_related("ejemplar__libro", "multa")`: `multa` es un `OneToOne` inverso y también se puede traer en el mismo `JOIN`. Sin él, el `get_multa` del *serializer* haría una *query* por préstamo.

**4. `/auth/me/`:**

```python
# usuarios/api/serializers.py
from rest_framework import serializers

from usuarios.models import Usuario


class UsuarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Usuario
        fields = ["id", "email", "nombre", "apellidos", "idioma", "zona_horaria"]
        read_only_fields = [
            "id",
            "email",
        ]  # el email no se cambia con un PATCH (exigiría verificarlo)
```

```python
# usuarios/api/views.py
from rest_framework import generics

from .serializers import UsuarioSerializer


class Yo(generics.RetrieveUpdateAPIView):
    """GET/PATCH /api/v1/auth/me/: el usuario autenticado, sin id en la URL (no hay IDOR posible)."""

    serializer_class = UsuarioSerializer
    http_method_names = ["get", "patch", "head", "options"]  # sin PUT

    def get_object(self):
        return self.request.user
```

```python
# usuarios/api/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("me/", views.Yo.as_view(), name="auth-me"),
]
```

Y en `config/api_urls.py`, descomenta `path("auth/", include("usuarios.api.urls"))`. Crea `usuarios/api/__init__.py`.

**5. Por qué cada tipo de *view*:**

| *Endpoint* | *View* | Motivo |
|---|---|---|
| `/estadisticas/` | `@api_view` | Un cálculo suelto, sin *model* ni *serializer* |
| `/libros/`, `/autores/` | `ModelViewSet` | CRUD completo y estándar; el *router* da las 5 URLs |
| `/prestamos/` | `GenericViewSet` + 2 *mixins* + `@action` | Listar y ver sí; crear, devolver y renovar son **reglas de negocio** (*services*), y editar o borrar un préstamo a mano no debe existir |
| `/auth/me/` | `RetrieveUpdateAPIView` | Un único objeto, que no sale de la URL sino del usuario |

**Tests:**

```python
"""Ejercicio del módulo 34: ViewSets, routers, @action y /auth/me/."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from rest_framework.test import APIClient

from catalogo.models import Libro
from catalogo.tests.factories import AutorFactory, EjemplarFactory, LibroFactory
from prestamos.models import Multa
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


def cliente(usuario=None, grupo=None):
    if grupo:
        usuario.groups.add(Group.objects.get(name=grupo))
    api = APIClient()
    if usuario:
        api.force_authenticate(usuario)
    return api


# ── 1. LibroViewSet ──
def test_listado_y_detalle_usan_serializers_distintos(socio, django_assert_num_queries):
    for _ in range(5):
        EjemplarFactory.create_batch(2, libro=LibroFactory())
    api = cliente(socio)
    with django_assert_num_queries(3):  # libros (con la anotación) + autores + géneros
        lista = api.get("/api/v1/libros/").json()
    assert len(lista) == 5 and lista[0]["ejemplares_disponibles"] == 2
    detalle = api.get(f"/api/v1/libros/{lista[0]['id']}/").json()
    assert "ejemplares_disponibles" not in detalle and "sinopsis" in detalle
    assert isinstance(detalle["autores"][0], dict)  # anidado en el detalle


def test_socio_lee_pero_no_escribe(socio):
    api = cliente(socio)
    libro = LibroFactory()
    assert api.get(f"/api/v1/libros/{libro.pk}/").status_code == 200
    assert api.delete(f"/api/v1/libros/{libro.pk}/").status_code == 403
    assert api.patch(f"/api/v1/libros/{libro.pk}/", {"titulo": "X"}).status_code == 403


def test_bibliotecario_crea_y_edita_pero_no_borra():
    api = cliente(UsuarioFactory(), "bibliotecarios")
    autor = AutorFactory()
    r = api.post(
        "/api/v1/libros/",
        {"titulo": "Dune", "isbn": "978-0-441-17271-9", "autores_ids": [autor.pk]},
    )
    assert r.status_code == 201, r.json()
    pk = r.json()["id"]
    assert api.patch(f"/api/v1/libros/{pk}/", {"titulo": "Dune (2026)"}).json()["titulo"] == (
        "Dune (2026)"
    )
    assert api.delete(f"/api/v1/libros/{pk}/").status_code == 403  # su grupo no tiene delete_libro
    admin = cliente(UsuarioFactory(is_superuser=True))
    assert admin.delete(f"/api/v1/libros/{pk}/").status_code == 204


def test_borrar_libro_con_prestamos_es_409():
    prestamo = PrestamoFactory()
    api = cliente(UsuarioFactory(is_superuser=True))
    r = api.delete(f"/api/v1/libros/{prestamo.ejemplar.libro_id}/")
    assert r.status_code == 409
    assert Libro.objects.filter(pk=prestamo.ejemplar.libro_id).exists()


# ── 2. AutorViewSet por slug ──
def test_autor_por_slug():
    AutorFactory(nombre="Frank Herbert", slug="frank-herbert")
    assert (
        cliente(UsuarioFactory(), "bibliotecarios")
        .post(  # no tiene add_autor
            "/api/v1/autores/", {"nombre": "X"}
        )
        .status_code
        == 403
    )
    api = cliente(UsuarioFactory(is_superuser=True))
    assert api.get("/api/v1/autores/frank-herbert/").json()["nombre"] == "Frank Herbert"
    r = api.post("/api/v1/autores/", {"nombre": "Ursula K. Le Guin"})
    assert r.status_code == 201 and r.json()["slug"] == "ursula-k-le-guin"


# ── 3. PrestamoViewSet ──
def test_flujo_completo_de_un_prestamo(socio):
    api = cliente(socio)
    ejemplar = EjemplarFactory()
    r = api.post("/api/v1/prestamos/", {"ejemplar_id": ejemplar.pk})
    assert r.status_code == 201
    pk = r.json()["id"]

    limite = r.json()["fecha_limite"]
    r = api.post(f"/api/v1/prestamos/{pk}/renovar/")
    assert r.status_code == 200 and r.json()["fecha_limite"] > limite

    assert api.get("/api/v1/prestamos/").json()[0]["id"] == pk
    r = api.post(f"/api/v1/prestamos/{pk}/devolver/")
    assert r.json()["estado"] == "devuelto"
    assert api.post(f"/api/v1/prestamos/{pk}/devolver/").status_code == 409
    assert api.post(f"/api/v1/prestamos/{pk}/renovar/").status_code == 409


def test_no_hay_put_ni_delete(socio):
    prestamo = PrestamoFactory(socio=socio)
    api = cliente(socio)
    assert api.put(f"/api/v1/prestamos/{prestamo.pk}/", {}).status_code == 405
    assert api.delete(f"/api/v1/prestamos/{prestamo.pk}/").status_code == 405


def test_vencido_no_se_renueva_y_aparece_en_vencidos(socio):
    vencido = PrestamoFactory(socio=socio, vencido=True)
    PrestamoFactory(socio=socio)  # en plazo
    PrestamoFactory(vencido=True)  # de otro socio
    api = cliente(socio)
    assert api.post(f"/api/v1/prestamos/{vencido.pk}/renovar/").status_code == 409
    assert [p["id"] for p in api.get("/api/v1/prestamos/vencidos/").json()] == [vencido.pk]


def test_ajeno_da_404_y_el_bibliotecario_lo_ve_todo(socio):
    ajeno = PrestamoFactory()
    assert cliente(socio).get(f"/api/v1/prestamos/{ajeno.pk}/").status_code == 404
    assert cliente(socio).post(f"/api/v1/prestamos/{ajeno.pk}/devolver/").status_code == 404
    biblio = cliente(UsuarioFactory(), "bibliotecarios")
    assert len(biblio.get("/api/v1/prestamos/").json()) == 1


def test_listado_de_prestamos_sin_n_mas_1(socio, django_assert_num_queries):
    for prestamo in PrestamoFactory.create_batch(10, socio=socio, vencido=True)[:3]:
        Multa.objects.create(prestamo=prestamo, importe_base=Decimal("1.50"))
    api = cliente(socio)
    with django_assert_num_queries(3):  # grupos+permisos del usuario (has_perm) y préstamos
        assert len(api.get("/api/v1/prestamos/").json()) == 10


# ── 4. /auth/me/ ──
def test_me(socio):
    api = cliente(socio)
    assert api.get("/api/v1/auth/me/").json()["email"] == socio.email
    r = api.patch(
        "/api/v1/auth/me/", {"nombre": "Ana", "email": "otro@example.com", "idioma": "en"}
    )
    assert r.status_code == 200
    socio.refresh_from_db()
    assert (socio.nombre, socio.email, socio.idioma) == ("Ana", r.json()["email"], "en")
    assert socio.email != "otro@example.com"  # read_only: se ignora
    assert api.put("/api/v1/auth/me/", {"nombre": "X"}).status_code == 405
    assert cliente().get("/api/v1/auth/me/").status_code == 403
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué añade `GenericAPIView` a `APIView`?
2. ¿Por qué filtrar en `get_queryset()` protege también el detalle?
3. ¿Diferencia entre sobrescribir `create()` y `perform_create()`?
4. ¿Qué es un *ViewSet* y qué hace un *router*?
5. ¿Para qué sirve `@action` y qué significa `detail=True`?
6. ¿Cuándo usarías una `APIView` en lugar de un *ViewSet*?
