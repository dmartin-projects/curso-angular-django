# 36 · *Permissions* y *throttling*

> **Objetivo:** controlar **quién puede hacer qué** en la API (*authorization*): *permission classes* globales, por *view* y por *action*; *object permissions* (permisos de **objeto**); combinarlos con `&`, `|` y `~`; integrarlos con las *permissions* y los *groups* de Django (módulo 14); *permissions* por *field*; y limitar la frecuencia de *requests* con *throttling* (*rate limiting*).
>
> **Documentación oficial:** [Permissions](https://www.django-rest-framework.org/api-guide/permissions/) · [Throttling](https://www.django-rest-framework.org/api-guide/throttling/) · [Permisos en Django](https://docs.djangoproject.com/en/6.1/topics/auth/default/#permissions-and-authorization)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y basta con los módulos 34 (*ViewSets*) y 35 (*authentication*): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

El módulo 35 responde a "**¿quién eres?**" (*authentication*). Este responde a "**¿qué puedes hacer?**" (*authorization*). En el hogar de Gastos hay tres personas: Ana es `admin`, Luis es `miembro` y la abuela es `lector`. Las reglas:

1. Los tres **ven** los movimientos del hogar. Nadie de fuera los ve (ni sabe que existen).
2. Ana y Luis **crean y editan**; la abuela solo mira.
3. Solo Ana **borra** y gestiona miembros.
4. Y aparte: nadie debería poder probar **mil contraseñas por minuto** en el *login*, ni subir quinientos tickets por hora (cada uno cuesta OCR + IA).

Con `if` dentro de cada *view*, cada regla acaba copiada en `list`, `retrieve`, `update`, `destroy` y en cada `@action`. Y basta con olvidarla **una vez** (en la *action* nueva que añadiste el viernes) para tener un agujero.

DRF separa esas decisiones en piezas declarativas: ***permission classes*** para "¿puedes?" (`has_permission()` para el *endpoint*, `has_object_permission()` para un objeto concreto) y ***throttling*** para "¿cuántas veces?". Y una tercera pieza que ya conoces del módulo 34, `get_queryset()`, para "¿existe para ti?".

### La idea en una imagen: tres preguntas, tres sitios

![Tres preguntas, tres sitios](img/36-capas.svg)

- **`has_permission()` se ejecuta siempre**, antes del *handler*: "¿puedes usar este *endpoint*?". Ideal para "hay que estar autenticado" o "solo personal de la biblioteca escribe".
- **`get_queryset()` decide qué existe para ti.** Lo ajeno da **404**: ni confirmas que existe.
- **`has_object_permission()` solo se ejecuta cuando la *view* llama a `get_object()`**: *retrieve*, *update*, *destroy* y las `@action(detail=True)`. Decide **qué puedes hacer** con lo que sí ves (403).
- **El hueco de `create`:** al crear todavía no hay objeto, así que `has_object_permission()` no se llama. Si el cliente elige a qué hogar pertenece lo que crea, lo validas tú (§7).
- Varias clases en `permission_classes = [A, B]` se combinan con **Y**: todas deben dar `True`. Para "o", `A | B` (§4).

Piénsalo como un **edificio de oficinas**: el torno de la entrada (`has_permission`) deja pasar a cualquiera con tarjeta; el directorio del ascensor solo te muestra las plantas de tu empresa (`get_queryset`); y en tu planta, cada despacho comprueba si puedes abrir **ese** cajón (`has_object_permission`).

| | `has_permission(request, view)` | `has_object_permission(request, view, obj)` |
|---|---|---|
| Pregunta | ¿Puedes usar este *endpoint*? | ¿Puedes hacer esto con **este** objeto? |
| Cuándo se llama | Siempre, en `initial()` | Solo dentro de `get_object()` |
| ¿Protege `list`? | Sí (todo o nada) | **No**: la lista la protege `get_queryset()` |
| ¿Protege `create`? | Sí (todo o nada) | **No**: no hay objeto todavía |
| Ejemplo | `IsAuthenticated`, `EsBibliotecario` | "El autor edita su reseña; el resto la lee" |

Y la otra pieza, el *throttling*, cuenta *requests* en una ventana de tiempo:

![Throttling: una ventana deslizante](img/36-throttling.svg)

### Pruébalo: quién pregunta qué, y cuándo

Un `ModelViewSet` con una *permission class* que imprime cada vez que DRF la consulta, y un *throttle* de 4 *requests* por minuto.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/36-permisos/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `permisos_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/36-permisos && cd ~/cursos/labs/36-permisos
# crea permisos_lab.py con el código de abajo
uv run --with "django==6.1.*" --with "djangorestframework==3.18.*" python permisos_lab.py
```

```python
# permisos_lab.py: has_permission, has_object_permission y throttling
import logging
import django
from django.conf import settings

settings.configure(
    ROOT_URLCONF=__name__, SECRET_KEY="x", INSTALLED_APPS=[
        "django.contrib.auth", "django.contrib.contenttypes", "rest_framework", "__main__"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": {"notas": "4/min"}},
)
django.setup()
logging.disable()
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection, models
from rest_framework import permissions, routers, serializers, throttling, viewsets
from rest_framework.test import APIClient

class Nota(models.Model):
    autor = models.ForeignKey(User, on_delete=models.CASCADE)
    texto = models.CharField(max_length=50)

class NotaSerializer(serializers.ModelSerializer):
    class Meta:
        model, fields = Nota, ["id", "texto"]

class AutorEditaElRestoLee(permissions.BasePermission):
    def has_permission(self, request, view):                 # siempre, antes de todo
        print(f"   has_permission({view.action})")
        return request.user.is_authenticated

    def has_object_permission(self, request, view, nota):    # solo si se llama a get_object()
        print(f"   has_object_permission({view.action}, nota de {nota.autor})")
        return request.method in permissions.SAFE_METHODS or nota.autor == request.user

class NotaViewSet(viewsets.ModelViewSet):
    queryset = Nota.objects.all()
    serializer_class = NotaSerializer
    permission_classes = [AutorEditaElRestoLee]
    throttle_classes = [throttling.ScopedRateThrottle]
    throttle_scope = "notas"                                 # 4 requests por minuto y usuario

router = routers.SimpleRouter()
router.register("notas", NotaViewSet)
urlpatterns = router.urls
call_command("migrate", verbosity=0)
with connection.schema_editor() as editor:
    editor.create_model(Nota)
ana, luis = User.objects.create(username="ana"), User.objects.create(username="luis")
nota = Nota.objects.create(autor=luis, texto="La de Luis")

api = APIClient()
print("1. anónimo GET /notas/ →", api.get("/notas/").status_code)
api.force_authenticate(ana)
print("2. Ana GET /notas/ →", api.get("/notas/").status_code)
print("3. Ana GET /notas/1/ →", api.get("/notas/1/").status_code)
print("4. Ana PATCH /notas/1/ →", api.patch("/notas/1/", {"texto": "mía"}).status_code)
print("5. Ana GET /notas/ →", api.get("/notas/").status_code)
r = api.get("/notas/")
print("6. Ana GET /notas/ →", r.status_code, "Retry-After:", r["Retry-After"])
```

```text
   has_permission(list)
1. anónimo GET /notas/ → 403
   has_permission(list)
2. Ana GET /notas/ → 200
   has_permission(retrieve)
   has_object_permission(retrieve, nota de luis)
3. Ana GET /notas/1/ → 200
   has_permission(partial_update)
   has_object_permission(partial_update, nota de luis)
4. Ana PATCH /notas/1/ → 403
   has_permission(list)
5. Ana GET /notas/ → 200
   has_permission(list)
6. Ana GET /notas/ → 429 Retry-After: 60
```

Lo que tienes que ver:

- **En `list` (1, 2, 5, 6) nunca se llama a `has_object_permission()`.** Solo en 3 y 4, que pasan por `get_object()`.
- **3 y 4 son la misma nota**: leerla está permitido (`SAFE_METHODS`), editarla no, porque es de Luis. Es el **403**: Ana la ve, pero no puede tocarla.
- **El anónimo de 1 no gasta *throttle***: las *permissions* van antes. Ana sí: 2, 3, 4 y 5 son sus cuatro *requests* del minuto, y la 6 recibe **429** con `Retry-After`. La 4 también es un 403, pero cuenta: el orden es `has_permission()` → *throttles* → *handler* → `get_object()` → `has_object_permission()`. Un rechazo de `has_permission()` no llega al *throttle*; uno de `has_object_permission()` ya lo ha pasado.
- Juega con ello: haz que `has_permission()` devuelva `True` siempre. El anónimo de 1 recibe **200** y la lista entera. `has_object_permission()` no protege listas.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `DEFAULT_PERMISSION_CLASSES = [IsAuthenticated]` | Cerrado por defecto | Un *endpoint* nuevo queda abierto a anónimos |
| `has_permission()` | "¿Puedes usar este *endpoint*?" (rol, grupo, método) | Las reglas acaban como `if` dentro de cada *view* |
| `get_queryset()` filtrado | Lo ajeno no existe (404) | Listas con datos ajenos e *IDOR* en el detalle |
| `has_object_permission()` | "¿Puedes tocar **este** objeto?" (dueño, rol en su hogar) | Cualquiera que vea algo puede editarlo o borrarlo |
| Validar el padre al crear | `create` no tiene objeto que comprobar | Luis crea movimientos en un hogar donde es `lector` (o en uno ajeno) |
| `get_permissions()` / `@action(permission_classes=…)` | Reglas distintas por *action* | `vencidos` (solo personal) hereda la regla de `list` (cualquier socio) |
| *Throttling* (`ScopedRateThrottle` + `throttle_scope`) | *Brute force* en el *login*; abuso de lo caro (OCR + IA) | Mil contraseñas por minuto; una factura de IA disparada |
| Cache compartida (Redis) + `NUM_PROXIES` | Todos los procesos cuentan juntos; la IP real del cliente | Cada *worker* cuenta por su lado, o todos los anónimos comparten la IP de nginx |

### Dónde lo verás

- **En la biblioteca de prácticas**, `core/permissions.py` (`EsBibliotecario`, `SoloLectura`) y su uso en `catalogo/api/views.py` (`IsAuthenticated & (SoloLectura | EsBibliotecario)`). En `prestamos/api/views.py`, `EsSocioDelPrestamoOBibliotecario` (permiso de objeto) y `get_permissions()` por *action*.
- **En Gastos**, `hogares/permissions.py` (módulos 71 y 73): `HogarDesdeUrlMixin` saca el hogar de la URL y da **404** si no eres miembro; `RolEnHogar` exige un rol mínimo según el *HTTP method* o la *action* (`roles_por_accion`). Como el hogar va en la URL, se comprueba en `has_permission()` y el hueco de `create` no existe.
- **En Gastos**, `throttle_scope = "subidas"` (60/hora) solo en `create` y `reprocesar` de los tickets (`tickets/api/views.py`, módulo 74): lo que gasta OCR e IA.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pones <code>permission_classes = [IsAuthenticated, EsDueño]</code> con <code>EsDueño</code> solo en <code>has_object_permission</code>. ¿Qué ve un usuario en <code>GET /notas/</code>?</summary>

**Todas** las notas, también las ajenas: `has_object_permission` no se llama en `list`. La lista se protege filtrando en `get_queryset()`.
</details>

<details>
<summary>2. ¿<code>permission_classes = [EsBibliotecario, EsSocioDelPrestamo]</code> significa "uno u otro"?</summary>

No: significa **los dos**. La lista se combina con Y. Para "uno u otro", `[EsBibliotecario | EsSocioDelPrestamo]` (§4).
</details>

<details>
<summary>3. La abuela (rol <code>lector</code>) hace <code>POST /movimientos/</code> con <code>"hogar": 7</code> en el <i>body</i>. Tu <code>has_object_permission</code> comprueba el rol. ¿La para?</summary>

No. Al crear no hay objeto y `has_object_permission` no se ejecuta. Hay que validar el hogar destino en `perform_create()` o limitar el `queryset` del *field* en el *serializer* (§7). O, como Gastos, poner el hogar en la URL y comprobarlo en `has_permission()`.
</details>

<details>
<summary>4. Despliegas con 4 <i>workers</i> de gunicorn y <code>LocMemCache</code>. El <i>login</i> tiene 5/min. ¿Cuántos intentos puede hacer un atacante?</summary>

Hasta 20 por minuto: cada *worker* tiene su propia memoria y su propia cuenta. El *throttling* necesita una *cache* compartida (Redis). Y detrás de nginx, `NUM_PROXIES = 1`, o todos los anónimos parecen la misma IP.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: dónde se comprueba cada una (§1), las *permission classes* de DRF (§2), las propias (§3), cómo combinarlas (§4), por *action* (§5), con las *permissions* de Django (§6), las de objeto con el caso del hogar (§7), por *field* (§8) y el *throttling* (§9).

---

## 1. Dónde se comprueban las *permissions*

```
APIView.initial()
 └─ check_permissions(request)          → has_permission() de cada clase   (¿puede usar este endpoint?)
...
GenericAPIView.get_object()
 └─ check_object_permissions(request, obj) → has_object_permission()        (¿puede tocar ESTE objeto?)
```

- `has_permission(request, view)`: **siempre**, antes de ejecutar la *action*.
- `has_object_permission(request, view, obj)`: **solo** cuando la *view* llama a `get_object()` (retrieve, update, destroy y tus `@action(detail=True)` que lo usen). Si obtienes el objeto por tu cuenta (`get_object_or_404`, una *query* propia), llama tú a `self.check_object_permissions(request, obj)`: si no, el permiso de objeto no se comprueba. **No se ejecuta en `list`**: el listado lo protege `get_queryset()`.
- Todas las clases deben dar `True`; la primera que dé `False` corta con 403 (o 401 si no está autenticado y hay *header* `WWW-Authenticate`).

> 🔐 **Dos *layers* (capas), siempre:** `get_queryset()` decide **qué objetos existen** para el usuario (los ajenos dan 404); las *permissions* deciden **qué puede hacer** con los que ve (403). No sustituyas una por otra.

## 2. *Permissions* incluidas

| Clase | Deja pasar si… |
|---|---|
| `AllowAny` | Siempre |
| `IsAuthenticated` | Usuario autenticado |
| `IsAdminUser` | `user.is_staff` |
| `IsAuthenticatedOrReadOnly` | Autenticado, o el *method* es de lectura (`GET`, `HEAD`, `OPTIONS`) |
| `DjangoModelPermissions` | Tiene la *model permission* de Django para la *action* (`add_`, `change_`, `delete_`; `view_` opcional) |
| `DjangoModelPermissionsOrAnonReadOnly` | Igual, con lectura anónima |
| `DjangoObjectPermissions` | *Permissions* **por objeto** de un *backend* como django-guardian |

```python
# global (módulo 32): cerrado por defecto
"DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],

# por vista
class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticatedOrReadOnly]
```

## 3. *Permissions* propias

```python
# core/permissions.py
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import SAFE_METHODS, BasePermission


class EsBibliotecario(BasePermission):
    message = _("Solo el personal de la biblioteca puede hacer esto.")  # lazy: atributo de clase

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.is_staff or u.groups.filter(name="bibliotecarios").exists()))


class EsPropietarioOSoloLectura(BasePermission):
    """El autor de una reseña puede editarla; el resto solo leerla."""

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return obj.autor_id == request.user.id
```

- `message` (y `code`) personalizan el error.
- `has_permission` por defecto devuelve `True`, igual que `has_object_permission`: implementa solo lo que necesites.
- ⚠️ `groups.filter(...).exists()` es una *query* **por *request***. Si lo usas mucho, guárdalo en *cache* en el usuario (por ejemplo, un `cached_property` en el *model*) o usa las *permissions* de Django (`user.has_perm`, que se cachean por *request*).

## 4. Combinar *permissions*

```python
from rest_framework.permissions import IsAuthenticated, SAFE_METHODS, BasePermission


class SoloLectura(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS


class LibroViewSet(viewsets.ModelViewSet):
    # Cualquiera autenticado lee; solo bibliotecarios escriben
    permission_classes = [IsAuthenticated & (SoloLectura | EsBibliotecario)]
```

`&` (y), `|` (o) y `~` (no) componen clases. Más legible que escribir una clase por combinación.

## 5. *Permissions* por *action*

```python
class EsSocioDelPrestamoOBibliotecario(BasePermission):
    def has_object_permission(self, request, view, prestamo):
        return prestamo.socio_id == request.user.id or es_personal(request.user)


class PrestamoViewSet(...):
    def get_permissions(self):
        if self.action == "vencidos":
            return [EsBibliotecario()]
        if self.action == "devolver":
            return [IsAuthenticated(), EsSocioDelPrestamoOBibliotecario()]
        return [IsAuthenticated()]
```

O en el *decorator*: `@action(detail=True, methods=["post"], permission_classes=[EsBibliotecario])`.

> ⚠️ `get_permissions()` devuelve **instancias** (*instances*, con paréntesis), `permission_classes` lleva **clases**. Y **sustituyen**, no suman: lo que devuelve `get_permissions()` (o el `permission_classes` de un `@action`) es la lista completa para esa *action*; ni los de la clase ni los globales (`DEFAULT_PERMISSION_CLASSES`) se añaden. Por eso `IsAuthenticated()` se repite en cada rama.

## 6. Con las *permissions* de Django (módulo 14)

`DjangoModelPermissions` traduce el *HTTP method* a una *model permission*:

| *Method* | *Permission* exigida |
|---|---|
| `POST` | `app.add_modelo` |
| `PUT`/`PATCH` | `app.change_modelo` |
| `DELETE` | `app.delete_modelo` |
| `GET` | ninguno (cualquiera autenticado)… salvo que lo personalices |

```python
class DjangoModelPermissionsConLectura(DjangoModelPermissions):
    perms_map = {
        **DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
    }
```

Necesita que la *view* tenga `queryset` o `get_queryset()` (de ahí saca el *model*). Ventaja: las *permissions* se gestionan desde el **admin** asignando *groups*, sin tocar código. Para *permissions* propias (`prestamos.renovar_sin_limite`) usa `request.user.has_perm(...)` dentro de una clase.

## 7. *Object permissions*: el caso del hogar

Un ejemplo para ver las *object permissions* y el hueco de `create`: una API de gastos donde el hogar viaja en el *body* (`/gastos/`). Un **hogar** tiene miembros con rol (`admin`, `miembro`, `lector`) y un gasto pertenece a un hogar. Reglas: los miembros ven los gastos del hogar; `miembro` y `admin` crean y editan; solo `admin` borra y gestiona miembros. Gastos evita el hueco poniendo el hogar en la URL (`/hogares/{id}/movimientos/`) y comprobando el rol en `has_permission()` (`RolEnHogar`, módulo 73); aquí verás por qué.

```python
# (ejemplo) permisos.py
from rest_framework.permissions import SAFE_METHODS, BasePermission

from hogares.models import Membresia


def rol_en_hogar(usuario, hogar_id) -> str | None:
    return (Membresia.objects.filter(usuario=usuario, hogar_id=hogar_id)
            .values_list("rol", flat=True).first())


class PermisoGastoDeHogar(BasePermission):
    def has_object_permission(self, request, view, gasto):
        rol = rol_en_hogar(request.user, gasto.hogar_id)
        if rol is None:
            return False                                   # no debería pasar: get_queryset ya filtra
        if request.method in SAFE_METHODS:
            return True
        if request.method == "DELETE":
            return rol == Membresia.Rol.ADMIN
        return rol in (Membresia.Rol.ADMIN, Membresia.Rol.MIEMBRO)
```

```python
class GastoViewSet(viewsets.ModelViewSet):
    serializer_class = GastoSerializer
    permission_classes = [IsAuthenticated, PermisoGastoDeHogar]

    def get_queryset(self):
        return (Gasto.objects.filter(hogar__miembros=self.request.user)
                .select_related("categoria", "hogar"))

    def perform_create(self, serializer):
        # 🔐 has_object_permission no se ejecuta al crear: hay que comprobar el hogar destino a mano
        hogar = serializer.validated_data["hogar"]
        if rol_en_hogar(self.request.user, hogar.pk) not in (Membresia.Rol.ADMIN, Membresia.Rol.MIEMBRO):
            raise PermissionDenied("No puedes añadir gastos a este hogar.")
        serializer.save(creado_por=self.request.user)
```

> ⚠️ **El hueco de `create`:** al crear no hay objeto, así que `has_object_permission` no se llama. Si el cliente elige a qué hogar/proyecto pertenece lo que crea, valida ese padre (en `perform_create`, en el *serializer* limitando el `queryset` del *field*, módulo 33, o en el *service*).

Para *permissions* por objeto **guardadas en BD** y asignables desde el admin (este usuario puede editar *este* documento), existe **django-guardian** con `DjangoObjectPermissions`. Para reglas como las del hogar, que se deducen de tus datos, una clase propia (o la librería **django-rules**, que define predicados reutilizables) es más simple.

## 8. *Permissions* por *field*

A veces un rol ve o edita *fields* que otro no:

```python
class EjemplarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ejemplar
        fields = ["id", "codigo", "estado", "coste_adquisicion", "notas_internas"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if not (request and EsBibliotecario().has_permission(request, None)):
            for campo in ("coste_adquisicion", "notas_internas"):
                self.fields.pop(campo)
```

Si las diferencias son grandes, mejor dos *serializers* y elegir en `get_serializer_class()`.

## 9. *Throttling*: limitar la frecuencia

Protege de abuso, *brute force* (fuerza bruta) y clientes con bucles infinitos. DRF cuenta *requests* en la ***cache*** (Redis en producción; con `LocMemCache` cada proceso cuenta por separado).

```python
REST_FRAMEWORK = {
    ...,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",       # por IP
        "rest_framework.throttling.UserRateThrottle",       # por usuario
        "rest_framework.throttling.ScopedRateThrottle",     # por "ámbito" de vista
        # (la biblioteca usa estos tres con cabeceras RateLimit: ver "Cabeceras RateLimit", abajo)
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "30/min",
        "user": "300/min",
        "login": "5/min",
        "registro": "5/hour",
        "recuperar": "3/hour",
        "subidas": "30/hour",          # subir tickets (OCR + IA cuesta dinero)
    },
}
```

Cada *throttle* guarda en la *cache*, bajo una clave, la lista de instantes de las últimas *requests*; si en los últimos N segundos ya están todas las permitidas, responde 429. `"5/min"` son 5 en 60 s (valen `sec`, `min`, `hour` y `day`). Cada uno cuesta una lectura y una escritura en Redis, en toda la API, incluidos los `GET` baratos. No todos cuentan todas las *requests*:

| Clase | Clave | ¿Cuenta a los anónimos? | ¿Y a los autenticados? | Tasa |
|---|---|---|---|---|
| `AnonRateThrottle` | La IP | Sí | No | `anon` |
| `UserRateThrottle` | El `pk` (o la IP, si es anónimo) | Sí | Sí | `user` |
| `ScopedRateThrottle` | El *scope* + el `pk` o la IP | Solo en *views* con `throttle_scope` | Ídem | La del *scope* |

- Una *request* autenticada normal pasa por uno (`user`), y por dos si la *view* tiene *scope*. El *login* (anónimo y con `throttle_scope = "login"`) pasa por **los tres**.
- Sin *endpoints* públicos, `AnonRateThrottle` sobra: los anónimos reciben 401 antes de llegar a los *throttles* (DRF comprueba *authentication* y *permissions* primero).

```python
class TicketViewSet(...):
    throttle_scope = "subidas"         # solo afecta si ScopedRateThrottle está activo

# o en una FBV (DRF 3.18)
@api_view(["POST"])
@throttle_scope("subidas")
def subir_ticket(request, version): ...
```

Al superarlo: `429 Too Many Requests` con el *header* `Retry-After`. Angular puede leerla y avisar al usuario (módulo 51).

### Cabeceras `RateLimit`: avisar antes del 429

`Retry-After` llega tarde: solo cuando ya has chocado. Muchas APIs dicen además, en cada respuesta, cuál es la cuota y cuánto queda. GitHub y otras usan `X-RateLimit-Limit`, `X-RateLimit-Remaining` y `X-RateLimit-Reset`, pero cada una con su significado (`Reset` puede ser segundos, milisegundos o una fecha). El IETF (*Internet Engineering Task Force*) está estandarizando dos cabeceras sin `X-` (todavía en borrador: [draft-ietf-httpapi-ratelimit-headers](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/)):

```http
RateLimit-Policy: "user";q=300;w=60      ← la política: 300 por cada 60 segundos
RateLimit: "user";r=297;t=58             ← quedan 297; en 58 s deja de contar la más antigua
```

DRF no las manda. Un *mixin* sobre sus *throttles* apunta lo que ya sabe y un *middleware* lo pone en la respuesta. Los tres *throttles* heredan de `SimpleRateThrottle`, que en `allow_request()` deja en `self`:

- `rate` (`"300/min"`; `None` si esa clase no tiene tasa), `num_requests` y `duration` (300 y 60);
- `key`, la clave de *cache* (`None` si no le toca contar: `AnonRateThrottle` con un usuario autenticado);
- `history`, los instantes de las *requests* de la ventana, **el más reciente primero** (`history[-1]` es el más antiguo), y `now`.

```python
# core/throttling.py
import math

from rest_framework import throttling


class ConCabeceras:
    """Mixin para cualquier SimpleRateThrottle. Apunta la política y lo que queda en la request de
    Django (la de DRF no llega al middleware). Ventana deslizante: `t` es lo que falta para que la
    petición más antigua de la ventana deje de contar, no un reinicio a hora fija."""

    def allow_request(self, request, view):
        permitida = super().allow_request(request, view)
        if getattr(self, "rate", None) is None or getattr(self, "key", None) is None:  # no aplica
            return permitida
        restantes = max(0, self.num_requests - len(self.history))
        hasta = self.history[-1] + self.duration - self.now if self.history else self.duration
        limites = getattr(request._request, "limites_de_uso", [])
        limites.append((self.scope, self.num_requests, self.duration, restantes, math.ceil(hasta)))
        request._request.limites_de_uso = limites
        return permitida


class AnonConCabeceras(ConCabeceras, throttling.AnonRateThrottle):
    pass
# … y UserConCabeceras y ScopedConCabeceras, igual
```

```python
# core/middleware.py (añade)
class CabecerasDeLaAPIMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)          # los throttles se ejecutan dentro
        if limites := getattr(request, "limites_de_uso", None):
            response["RateLimit-Policy"] = ", ".join(f'"{n}";q={q};w={w}' for n, q, w, _r, _t in limites)
            response["RateLimit"] = ", ".join(f'"{n}";r={r};t={t}' for n, _q, _w, r, t in limites)
        return response
```

El módulo 39 le añadirá el `Cache-Control`.

En `DEFAULT_THROTTLE_CLASSES` van `core.throttling.AnonConCabeceras`, `UserConCabeceras` y `ScopedConCabeceras` en lugar de los de DRF; el *middleware*, en `MIDDLEWARE` (después de los de Django); y `RateLimit` y `RateLimit-Policy` en `CORS_EXPOSE_HEADERS`, o Angular no podrá leerlas (módulo 39).

- **Una entrada por *throttle* que ha contado**: en `POST /auth/login/` salen las tres (`"anon"`, `"user"` y `"login"`), por lo que se explica arriba. El cliente se fija en la que tiene menos `r`.
- **También en el 429**, con `r=0`. Si vienen `Retry-After` y `RateLimit`, el borrador dice que el cliente hace caso a `Retry-After`.
- **En un *endpoint* protegido, una *request* anónima no lleva cabeceras**: el 401 sale antes de los *throttles*. En los públicos (*login*), sí.
- **`request._request`**: la *request* de DRF envuelve la de Django, y el *middleware* solo ve la de Django. Lo mismo hace DRF con `request.user`.

Lo comprueba `core/tests/test_cabeceras_api.py`.

### *Throttle* propio

```python
from rest_framework.throttling import UserRateThrottle


class IAThrottle(UserRateThrottle):
    """Límite de llamadas a la IA por usuario y día, según su plan."""
    scope = "ia"

    def allow_request(self, request, view):
        if request.user.is_authenticated and request.user.es_premium:
            return True
        return super().allow_request(request, view)
```

Necesita su tasa (`"ia": "50/day"` en `DEFAULT_THROTTLE_RATES`) y se aplica con `throttle_classes = [IAThrottle]` en la *view*.

> ⚠️ **La IP detrás de un *proxy*:** DRF identifica a los anónimos por `REMOTE_ADDR` o por `X-Forwarded-For` según `NUM_PROXIES`:
>
> | `NUM_PROXIES` | Identidad del anónimo | Problema |
> |---|---|---|
> | `None` (por defecto) | Toda la cabecera `X-Forwarded-For` si llega; si no, `REMOTE_ADDR` | El cliente escribe esa cabecera: la cambia en cada *request* y se salta el límite |
> | `0` | `REMOTE_ADDR` | Detrás de nginx, es la IP de nginx: todos los anónimos comparten cuenta y se bloquean entre sí |
> | `1` (detrás de un nginx) | La última IP de `X-Forwarded-For`, la que añadió tu nginx | Ninguno, si de verdad hay **un** *proxy* tuyo delante |

> El *throttling* de DRF **no es una defensa contra DoS**: la *request* ya ha llegado a Python. Para eso, límites en nginx o en el proveedor (Cloudflare). DRF sirve para reglas de negocio y abuso de cuentas.

---

## ❌ Errores típicos

- Confiar en `has_object_permission` para el listado (no se ejecuta en `list`).
- Olvidar validar el padre en `create`.
- `permission_classes = [A, B]` creyendo que es "A o B" (es "A y B").
- Devolver instancias en `permission_classes` o clases en `get_permissions()`.
- Ocultar botones en Angular y no comprobar en el servidor.
- *Throttling* con `LocMemCache` y varios procesos, o sin `NUM_PROXIES` detrás de un *proxy*.
- Una *query* de *groups* por cada *permission* comprobada en cada *request*.

---

## 🏋️ Ejercicio

1. Crea `EsBibliotecario` y aplica: libros y autores de lectura para todos los autenticados y escritura solo para bibliotecarios (con `&` y `|`).
2. En `PrestamoViewSet`, `vencidos` solo para bibliotecarios; `devolver` para el socio del préstamo o un bibliotecario (que debe poder ver todos los préstamos: ajusta `get_queryset()` según el rol).
3. Cambia el CRUD de géneros a `DjangoModelPermissions` y asigna las *permissions* a un *group* desde el admin.
4. Configura *throttling* y escribe un test que haga 6 intentos de *login* y reciba `429` en el sexto.
5. Escribe tests de la matriz de *permissions*: anónimo, socio, otro socio, bibliotecario × listar, ver, crear, editar, borrar.

<details>
<summary>Solución</summary>

**1. `EsBibliotecario` y el catálogo.** El personal es `is_staff`, `is_superuser` o alguien de los *groups* `bibliotecarios` o `responsables` (módulo 14). La respuesta se guarda en el propio objeto usuario: una *query* por *request*, aunque se pregunte varias veces.

```python
# core/permissions.py — permisos de la API reutilizables (módulo 36)
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import SAFE_METHODS, BasePermission

GRUPOS_PERSONAL = ("bibliotecarios", "responsables")


def es_personal(usuario) -> bool:
    """Personal de la biblioteca. Se cachea en el objeto usuario: una consulta por petición, no por
    cada vez que se pregunta (un permiso de vista y otro de objeto preguntarían dos veces)."""
    if not (usuario and usuario.is_authenticated):
        return False
    if not hasattr(usuario, "_es_personal"):
        usuario._es_personal = (
            usuario.is_staff
            or usuario.is_superuser
            or usuario.groups.filter(name__in=GRUPOS_PERSONAL).exists()
        )
    return usuario._es_personal


class EsBibliotecario(BasePermission):
    message = _("Solo el personal de la biblioteca puede hacer esto.")

    def has_permission(self, request, view):
        return es_personal(request.user)


class SoloLectura(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS
```

```python
# catalogo/api/views.py
from rest_framework.permissions import DjangoModelPermissions, IsAuthenticated

from core.permissions import EsBibliotecario, SoloLectura

# cualquiera autenticado lee; solo el personal escribe
LECTURA_O_PERSONAL = [IsAuthenticated & (SoloLectura | EsBibliotecario)]


class LibroViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL  # (en el módulo 34: DjangoModelPermissions)
    ...


class AutorViewSet(viewsets.ModelViewSet):
    permission_classes = LECTURA_O_PERSONAL
    ...
```

> Cambia la regla del módulo 34: ahora **cualquier** bibliotecario borra libros y crea autores (antes dependía de `delete_libro`/`add_autor`). Actualiza esos dos tests. Ninguna de las dos es "la correcta": `EsBibliotecario` es más simple de razonar; `DjangoModelPermissions` permite afinar por grupo desde el admin sin tocar código (ejercicio 3).

**2. Préstamos.** `get_queryset` (vía `prestamos_visibles`) ya distinguía socio y personal; ahora usa `es_personal`, y la *view* gana *permissions* por *action* (el `message`, con `gettext_lazy`: es un atributo de clase y se evalúa al importar):

```python
# prestamos/api/views.py
def prestamos_visibles(user):
    """El socio, los suyos; el personal, todos (la regla del módulo 14)."""
    qs = Prestamo.objects.all()
    return qs if es_personal(user) else qs.filter(socio=user)


class EsSocioDelPrestamoOBibliotecario(BasePermission):
    message = gettext_lazy("Solo el socio del préstamo o el personal pueden hacer esto.")

    def has_object_permission(self, request, view, prestamo):
        return prestamo.socio_id == request.user.id or es_personal(request.user)
```

```python
# en PrestamoViewSet
    def get_permissions(self):
        if self.action == "vencidos":
            return [EsBibliotecario()]
        if self.action in ("devolver", "renovar"):
            # get_queryset ya deja fuera lo ajeno (404); esto es la segunda capa
            return [IsAuthenticated(), EsSocioDelPrestamoOBibliotecario()]
        return [IsAuthenticated()]
```

`EsSocioDelPrestamoOBibliotecario` parece redundante con `get_queryset`. El test `test_get_queryset_y_permiso_de_objeto_son_dos_capas` rompe a propósito la primera capa y comprueba que la segunda aguanta.

**3. Géneros con *model permissions*:**

```python
# catalogo/api/views.py
class GeneroViewSet(viewsets.ModelViewSet):
    """Permisos de modelo de Django: se gestionan desde el admin asignando grupos."""

    permission_classes = [DjangoModelPermissions]
    queryset = Genero.objects.select_related("padre").order_by("nombre")
    serializer_class = GeneroSerializer
```

```python
# catalogo/api/urls.py
router.register("generos", views.GeneroViewSet, basename="genero")
```

En `/admin/auth/group/add/` crea "catalogadores" con `catalogo | género | Can add género`, mete a un usuario y prueba `POST /api/v1/generos/`: pasa de 403 a 201 sin tocar el código. Ojo: las *permissions* se cachean en el objeto usuario, así que en un test hay que **recargarlo** después de cambiar sus *groups*.

**4. *Throttling*.** Las tres clases y sus tasas en `REST_FRAMEWORK` (§9, sin `subidas`, que llega con el proyecto), y en `prod.py`:

```python
# prod.py: detrás de Caddy/nginx la IP real viene en X-Forwarded-For
REST_FRAMEWORK = {**REST_FRAMEWORK, "NUM_PROXIES": 1}  # noqa: F405
```

Los contadores viven en la *cache*: Redis en desarrollo y producción (módulo 23) y, en tests, `LocMemCache` vaciada en cada test por el `conftest.py`. Sin vaciarla, el sexto test que hace *login* fallaría con 429.

**5. Matriz de *permissions*.** Una tabla de resultados esperados por rol, y un test parametrizado que la recorre. Si alguien cambia una *permission*, el fallo dice exactamente qué celda:

```python
"""Ejercicio del módulo 36: matriz de permisos, permisos de modelo y throttling."""

import pytest
from django.contrib.auth.models import Group, Permission
from rest_framework.test import APIClient

from catalogo.models import Genero
from catalogo.tests.factories import AutorFactory, LibroFactory
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


def como(rol: str, socio_del_prestamo=None) -> APIClient:
    api = APIClient()
    if rol == "anonimo":
        return api
    if rol == "socio":
        usuario = socio_del_prestamo
    else:
        usuario = UsuarioFactory()
        if rol == "bibliotecario":
            usuario.groups.add(Group.objects.get(name="bibliotecarios"))
    api.force_authenticate(usuario)
    return api


ROLES = ["anonimo", "socio", "otro_socio", "bibliotecario"]


# ── 5. Matriz de libros: listar, ver, crear, editar, borrar ──
LIBROS = {  # rol: (listar, ver, crear, editar, borrar)
    "anonimo": (401, 401, 401, 401, 401),
    "socio": (200, 200, 403, 403, 403),
    "otro_socio": (200, 200, 403, 403, 403),
    "bibliotecario": (200, 200, 201, 200, 204),
}


@pytest.mark.parametrize("rol", ROLES)
def test_matriz_libros(rol):
    socio = UsuarioFactory()
    api = como(rol, socio)
    libro = LibroFactory()
    autor = AutorFactory()
    nuevo = {"titulo": "Nuevo", "isbn": "9788498003253", "autores_ids": [autor.pk]}
    obtenidos = (
        api.get("/api/v1/libros/").status_code,
        api.get(f"/api/v1/libros/{libro.pk}/").status_code,
        api.post("/api/v1/libros/", nuevo).status_code,
        api.patch(f"/api/v1/libros/{libro.pk}/", {"titulo": "X"}).status_code,
        api.delete(f"/api/v1/libros/{libro.pk}/").status_code,
    )
    assert obtenidos == LIBROS[rol]


# ── 5. Matriz de préstamos (de un socio concreto) ──
PRESTAMOS = {  # rol: (listar → nº visibles, ver, devolver, vencidos)
    "anonimo": (401, 401, 401, 401),
    "socio": (1, 200, 200, 403),
    "otro_socio": (0, 404, 404, 403),  # 404: para él ese préstamo no existe
    "bibliotecario": (1, 200, 200, 200),
}


@pytest.mark.parametrize("rol", ROLES)
def test_matriz_prestamos(rol):
    prestamo = PrestamoFactory()
    api = como(rol, prestamo.socio)
    lista = api.get("/api/v1/prestamos/")
    obtenidos = (
        len(lista.json()) if lista.status_code == 200 else lista.status_code,
        api.get(f"/api/v1/prestamos/{prestamo.pk}/").status_code,
        api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/").status_code,
        api.get("/api/v1/prestamos/vencidos/").status_code,
    )
    assert obtenidos == PRESTAMOS[rol]


def test_get_queryset_y_permiso_de_objeto_son_dos_capas(mocker):
    """Aunque un fallo en get_queryset dejara pasar un préstamo ajeno, el permiso de objeto lo para."""
    prestamo = PrestamoFactory()
    intruso = UsuarioFactory()
    mocker.patch(
        "prestamos.api.views.prestamos_visibles", side_effect=lambda u: type(prestamo).objects.all()
    )
    api = APIClient()
    api.force_authenticate(intruso)
    assert api.get(f"/api/v1/prestamos/{prestamo.pk}/").status_code == 200  # ver: lo dejamos
    assert api.post(f"/api/v1/prestamos/{prestamo.pk}/devolver/").status_code == 403  # tocar: no


# ── 3. Géneros con DjangoModelPermissions: se gestionan desde el admin ──
def test_generos_segun_los_permisos_del_grupo():
    usuario = UsuarioFactory()
    api = APIClient()
    api.force_authenticate(usuario)
    assert api.get("/api/v1/generos/").status_code == 200  # GET: cualquiera autenticado
    assert api.post("/api/v1/generos/", {"nombre": "Novela gráfica"}).status_code == 403

    grupo = Group.objects.create(name="catalogadores")  # lo que harías en /admin/auth/group/
    grupo.permissions.add(Permission.objects.get(codename="add_genero"))
    usuario.groups.add(grupo)
    usuario = type(usuario).objects.get(pk=usuario.pk)  # los permisos se cachean en el objeto
    api.force_authenticate(usuario)
    assert api.post("/api/v1/generos/", {"nombre": "Novela gráfica"}).status_code == 201
    genero = Genero.objects.get(nombre="Novela gráfica")
    assert api.delete(f"/api/v1/generos/{genero.pk}/").status_code == 403  # sin delete_genero


# ── 4. Throttling ──
def test_sexto_login_es_429():
    UsuarioFactory(email="ana@example.com")
    api = APIClient()
    # cada intento, con otro email: así el bloqueo de django-axes (módulo 29) no se adelanta
    for i in range(5):
        r = api.post("/api/v1/auth/login/", {"email": f"ana{i}@example.com", "password": "mala"})
        assert r.status_code == 401
    r = api.post("/api/v1/auth/login/", {"email": "ana@example.com", "password": "mala"})
    assert r.status_code == 429 and int(r["Retry-After"]) > 0


def test_anonimos_por_ip():
    api = APIClient()
    respuestas = [api.get("/api/v1/estadisticas/").status_code for _ in range(31)]
    assert respuestas[:30] == [200] * 30 and respuestas[30] == 429  # anon: 30/min
    otra_ip = APIClient(REMOTE_ADDR="10.0.0.2")
    assert otra_ip.get("/api/v1/estadisticas/").status_code == 200
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre `has_permission` y `has_object_permission`? ¿Cuándo se llama cada una?
2. ¿Por qué no basta con *object permissions* para proteger un listado?
3. ¿Qué hueco de *security* hay al crear objetos hijos y cómo lo cierras?
4. ¿Cómo combinarías "lectura para todos, escritura para el staff"?
5. ¿Cómo funciona el *throttling* de DRF y qué necesitas en producción?
6. ¿Qué es `NUM_PROXIES` y por qué importa?
