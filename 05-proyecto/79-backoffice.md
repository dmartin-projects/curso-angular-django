# 79 · Proyecto: el *backoffice* de soporte, dentro de la app

> **Objetivo:** dar al equipo de soporte (RF12) sus herramientas **en la propia aplicación**, no en el admin de Django: un resumen de salud, tickets atascados o con error y reprocesarlos, importaciones y deshacerlas, búsqueda de hogares y usuarios, activar y desactivar cuentas, recategorizar en bloque, consultar una **auditoría de solo lectura** y pausar *periodic tasks*. Aquí construimos la **API** `/api/v1/backoffice/` con *permissions* de dos niveles (ser personal y tener el *permission* de *model* concreto) y un *group* **Soporte** definido en código; la sección "Soporte" de Angular llega en el módulo 81.
>
> **Módulos que se aplican:** 09 (*queries* sin N+1), 14 (*permissions* y *groups*), 15 (`post_migrate`), 17 (*audit log*), 34 y 36 (*views* y *permissions* de DRF), 74-78.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Llega un email a soporte: "Subí un ticket ayer y sigue *procesando*". Para resolverlo, alguien del equipo tiene que ver ese ticket (de un hogar que no es el suyo) y reprocesarlo. ¿Cómo?

1. **Entrar al servidor y abrir `manage.py shell`.** Funciona, pero cualquiera con acceso puede hacer cualquier cosa, y no queda rastro de quién cambió qué.
2. **Activar el admin de Django.** Es rápido, pero es otra aplicación, con otro *login* (sesión y *cookie* en lugar del JWT), que expone **todos los *models*** con sus botones de editar y borrar. Y si soporte cambia `ticket.estado` a mano en un formulario, se salta el *service*: ni `on_commit`, ni el *signal*, ni la *task*.
3. **Hacer *endpoints* "de soporte" sin más.** Ahora el riesgo es el contrario: un cliente que descubre `/api/v1/backoffice/`, un *endpoint* nuevo que alguien añade a una *view* y queda abierto sin querer, un listado de hogares con un `.count()` por fila (N+1).

Este módulo hace la tercera opción, bien: ***permissions* en dos niveles que cierran por defecto** (ser personal y tener el permiso del *model* para esa *action*), **un *group* definido en código**, **los mismos *services* que la API normal**, **un *audit log* de solo lectura** y **contadores con *subqueries* correlacionadas**.

¿Por qué no el admin de Django? El admin (módulo 18) es una herramienta magnífica para un panel interno rápido. En este proyecto preferimos **no usarlo**:

| | Admin de Django | *Backoffice* en la app |
|---|---|---|
| Interfaz | Otra aplicación, con su aspecto y sus *templates* | La misma app Angular (Material, móvil, *real-time*) |
| *Authentication* | *Session* y *cookie* de Django, con su *login* | El mismo JWT que el resto de la API |
| Reglas de negocio | Hay que acordarse de repetirlas en cada `ModelAdmin` | Las *actions* llaman a **los mismos *services*** que la API |
| *Permissions* | Por *model*, con la interfaz del admin | Por *model* y **por *action***, cerrados por defecto |
| Superficie de ataque | Una URL más que proteger (`/gestion/`, módulo 29) | Ninguna nueva: todo es la API |
| Coste | Casi gratis | Hay que escribir la API y las pantallas |

La regla que seguimos: **todo lo que se gestiona, se gestiona desde la app**, y el único "superpoder" del personal es ver y actuar sobre **todos** los hogares.

### La idea en una imagen

![Los tres filtros de una request al backoffice](img/79-permisos.svg)

- **`EsPersonal` responde 404, no 403**, a un usuario normal: para él, el *backoffice* no existe. Es la misma idea que con los hogares ajenos.
- **`PermisosPorAccion` cierra por defecto.** Cada *view* declara qué *permissions* de *model* exige cada *action* (`{"reprocesar": ["tickets.change_ticket"]}`). Una *action* que no está en esa lista **se deniega**, aunque exista el método.
- Los *permissions* son los que Django crea solo para cada *model* (`view_ticket`, `change_ticket`…) y se reparten en un ***group* Soporte definido en código**, que `post_migrate` deja igual en cada entorno.
- Lo que pasa los tres filtros llama al **mismo *service*** que la API de los usuarios y **queda en el *audit log*** con el usuario de soporte que lo hizo.

**Analogía: el personal de un hotel.** Un huésped no sabe ni que existe la puerta de "Solo personal" (404). Un empleado entra por ella, pero su tarjeta solo abre las salas de su puesto: la de recepción no abre la caja fuerte (403). Las tarjetas se programan desde una lista central (el *group* en código), una puerta nueva empieza cerrada para todos, y cada apertura queda registrada.

Y para los listados, contar dentro de la base de datos y solo lo de la página:

![Tres formas de contar movimientos por hogar en un listado paginado](img/79-contar.svg)

### Pruébalo: los dos niveles de *permissions*

Una *view* de soporte con DRF y cuatro usuarios: anónimo, cliente, personal sin grupo y personal del grupo Soporte (que solo puede **ver** tickets). La *action* `destroy` existe, pero nadie la puso en `permisos_por_accion`.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/79-permisos/`, fuera de Gastos. Crea ahí `permisos_lab.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with 'django==6.1.*' --with djangorestframework python permisos_lab.py
```

```python
# permisos_lab.py
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "rest_framework"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    REST_FRAMEWORK={"DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.BasicAuthentication"]},
)  # en Gastos, la autenticación es JWT: también responde 401 sin credenciales
django.setup()
from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate


class EsPersonal(permissions.BasePermission):
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False  # → 401
        if not request.user.is_staff:
            raise NotFound()  # → 404: un cliente ni sabe que el backoffice existe
        return True


class PermisosPorAccion(permissions.BasePermission):
    def has_permission(self, request, view):
        requeridos = view.permisos_por_accion.get(view.action)
        return requeridos is not None and request.user.has_perms(requeridos)  # cierra por defecto


class TicketSoporte(viewsets.ViewSet):
    permission_classes = [EsPersonal, PermisosPorAccion]
    permisos_por_accion = {"list": ["tickets.view_ticket"], "reprocesar": ["tickets.change_ticket"]}

    def list(self, request, *args, **kwargs):
        return Response(["ticket 7: error"])

    @action(detail=False, methods=["post"])
    def reprocesar(self, request, *args, **kwargs):
        return Response({"hechos": 1})

    def destroy(self, request, *args, **kwargs):  # alguien lo añadió… pero no está en permisos_por_accion
        return Response(status=204)


def pedir(metodo, accion, usuario):  # lo que haría el router con GET /, POST /reprocesar/ y DELETE /7/
    request = getattr(APIRequestFactory(), metodo)("/api/v1/backoffice/tickets/")
    if usuario:
        force_authenticate(request, user=usuario)
    return TicketSoporte.as_view({metodo: accion})(request, pk=7).status_code


call_command("migrate", verbosity=0)
ticket = ContentType.objects.create(app_label="tickets", model="ticket")
grupo = Group.objects.create(name="Soporte")  # en Gastos lo crea core/grupos.py en post_migrate
grupo.permissions.add(Permission.objects.create(content_type=ticket, codename="view_ticket", name="ver"))
usuarios = {
    "anónimo": None,
    "cliente": User.objects.create(username="ana"),
    "personal sin grupo": User.objects.create(username="luis", is_staff=True),
    "grupo Soporte": User.objects.create(username="eva", is_staff=True),
}
usuarios["grupo Soporte"].groups.add(grupo)
for nombre, u in usuarios.items():
    print(f"{nombre:18}  ver {pedir('get', 'list', u)} · reprocesar {pedir('post', 'reprocesar', u)}"
          f" · borrar {pedir('delete', 'destroy', u)}")
```

```text
anónimo             ver 401 · reprocesar 401 · borrar 401
cliente             ver 404 · reprocesar 404 · borrar 404
personal sin grupo  ver 403 · reprocesar 403 · borrar 403
grupo Soporte       ver 200 · reprocesar 403 · borrar 403
```

Lo que tienes que ver:

- **Tres códigos distintos para tres situaciones distintas**: sin credenciales, 401; cliente, 404 (no existe para él); personal sin ese permiso, 403.
- El grupo Soporte **ve** (tiene `view_ticket`) pero **no reprocesa** (le falta `change_ticket`). Los *permissions* son por *action*, no "todo o nada".
- **Rómpelo:** cambia la última línea de `PermisosPorAccion` por `return request.user.has_perms(requeridos or [])`. Parece lo mismo, pero `has_perms([])` es `True`: el `destroy` que nadie declaró pasa a responder `204` a todo el personal. Así se abre un agujero sin tocar ningún permiso.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `EsPersonal` (404 si no es `is_staff`) | Un cliente no descubre que existe el *backoffice* | Un 403 le confirma que ahí hay algo que probar |
| `PermisosPorAccion` (cierra por defecto) | Cada *action* exige su *permission* de *model* | Un método nuevo en una *view* queda abierto sin querer |
| *Group* en código + `post_migrate` | El mismo *group* en desarrollo, tests y producción | *Groups* hechos a mano en producción que nadie recuerda |
| `create_permissions` antes de `set()` | En una BD nueva, los *permissions* de todas las apps ya existen | El *group* se queda sin los de `tickets` o `finanzas` según el orden de `INSTALLED_APPS` |
| Llamar a los *services* (`tickets.reprocesar`, `importaciones.deshacer`) | Las mismas reglas, `on_commit`, *signals* y *tasks* | Un `update()` directo se salta todo eso |
| `registrar()` en cada *action* | Queda quién hizo qué y qué cambió | Nadie sabe quién reprocesó o desactivó algo |
| *Audit log* sin *actions* de escritura | Ni el superusuario puede borrar un registro | Una auditoría editable no sirve para nada |
| `contar()` (*correlated subquery*) | Contadores por fila sin N+1 y sin agregar toda la tabla | 21 *queries* por página, o un `GROUP BY` de millones de filas |
| `is_active=False` | `JWTAuthentication` rechaza al usuario en la siguiente *request* | Un *access token* robado sigue valiendo hasta que caduque |
| `es_personal` en `/auth/me/` | El *frontend* sabe si enseñar la sección "Soporte" | (Ocultar el menú es comodidad: quien protege es la API) |

### Dónde encaja en Gastos

- **Antes.** Casi todo lo que soporte necesita ya existe: `tickets.reprocesar()` (módulo 74), `importaciones.deshacer()` (75), `movimientos_cambiados` (76), el `PeriodicTask` del `DatabaseScheduler` (78) y `RegistroAuditoria` con `registrar()` en `core/` (módulo 72). Faltan dos *services* para lo atascado, que se añaden aquí: `tickets.desatascar()` e `importaciones.abandonar()`. El módulo 71 ya arrancó **sin** `django.contrib.admin`.
- **Este módulo.** Crea la app `backoffice/` (`permisos.py` y `api/` con los *viewsets* de soporte), `core/grupos.py` (el grupo Soporte), `core/consultas.py` (`contar()`), dos funciones nuevas en `tickets/services.py` e `importaciones/services.py`, y añade `es_personal` a `/auth/me/`.
- **Después.** El 81 pone la interfaz dentro de Angular, en `features/soporte/` (`panel.ts`, `hogares-soporte.ts`, `auditoria.ts`, `tareas.ts`…), visible solo si `es_personal`. El 82 añade un test E2E (`e2e/soporte.spec.ts`): un usuario normal no ve ni puede abrir el *backoffice*. En producción (83) no hay ninguna URL `/admin/` que proteger.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un cliente llama a <code>/api/v1/backoffice/tickets/</code>. ¿Por qué 404 y no 403?</summary>

Un 403 dice "esto existe, pero no puedes": le confirma que ahí hay un *backoffice* que atacar. Un 404 le dice que no hay nada. Es la misma regla que con los hogares ajenos: no revelar lo que no te pertenece.
</details>

<details>
<summary>2. Un compañero añade <code>def destroy(...)</code> a una <i>view</i> del <i>backoffice</i> y se olvida de los <i>permissions</i>. ¿Qué pasa?</summary>

Nada malo: `PermisosPorAccion` **cierra por defecto**. Como `destroy` no está en `permisos_por_accion`, se deniega (403) para todos. Con un sistema que abre por defecto, ese olvido sería un agujero.
</details>

<details>
<summary>3. ¿Por qué el grupo Soporte se crea en <code>post_migrate</code> y no en una <i>data migration</i>?</summary>

Porque en una base de datos nueva Django crea los *permissions* **después** de las *migrations*, en `post_migrate`. Una *data migration* no encontraría `change_ticket` y el *group* se quedaría vacío. Además, `post_migrate` lo deja idéntico al código en cada `migrate`.
</details>

<details>
<summary>4. Soporte reprocesa un ticket desde el <i>backoffice</i>. ¿Por qué llamar a <code>tickets.reprocesar()</code> en lugar de hacer <code>Ticket.objects.filter(...).update(estado="pendiente")</code>?</summary>

Porque el *service* comprueba que el estado lo permite, descarta el gasto propuesto, limpia las líneas y **encola la *task* en `on_commit`**. Un `update()` solo cambiaría una columna: el ticket quedaría `pendiente` para siempre, sin nadie que lo procese.
</details>

> **Ahora sí, el detalle.** Cómo arrancar sin el admin (§1), los *permissions* en dos niveles y el *group* en código (§2), contar sin N+1 (§3), la API completa del *backoffice* (§4) y los tests de los tres códigos de respuesta (§5).

---

## 1. Sin admin desde el principio

El módulo 71 no añade `django.contrib.admin` a `INSTALLED_APPS` ni la ruta del admin a `config/urls.py`, y ningún módulo del proyecto escribe `admin.py`. Si partes de un proyecto que sí lo tenía:

> 🔎 **Comprobado:** si la base de datos ya tenía las tablas del admin, quitar la app de `INSTALLED_APPS` deja huérfana `django_admin_log`, que tiene una *foreign key* a `django_content_type`. Los tests con `--reuse-db` fallan entonces al vaciar las tablas: `cannot truncate a table referenced in a foreign key constraint … django_admin_log`. Lo correcto es deshacer sus *migrations* **antes** de quitarla: `uv run python manage.py migrate admin zero` (y en los tests, una vez, `pytest --create-db`).

## 2. *Permissions* en dos niveles

Primero, la app: `uv run python manage.py startapp backoffice` y `"backoffice"` en `INSTALLED_APPS` (`config/settings/base.py`). No tiene *models* ni *migrations*: borra `models.py`, `admin.py` y `views.py`, y crea `permisos.py`, `api/` y `tests/` (con su `__init__.py`).

```python
# backoffice/permisos.py
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission


class EsPersonal(BasePermission):
    """Solo personal de la empresa (is_staff). Un usuario normal no sabe ni que existe: 404, no 403."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False  # → 401
        if not request.user.is_staff:
            raise NotFound()
        return True


class PermisosPorAccion(BasePermission):
    """Permisos de modelo de Django (los del grupo Soporte, módulo 14) por acción de la vista.

    Cierra por defecto: una acción que no aparezca en `permisos_por_accion` no se puede usar.
    """

    message = "Tu usuario de personal no tiene permiso para esta acción."

    def has_permission(self, request, view):
        requeridos = getattr(view, "permisos_por_accion", {}).get(getattr(view, "action", None))
        if requeridos is None:
            return False
        return request.user.has_perms(requeridos)
```

1. **`EsPersonal`**: solo usuarios con `is_staff`. A un usuario normal le responde **404**, no 403: no tiene por qué saber que existe un *backoffice* (lo mismo que con los hogares ajenos, módulo 71).
2. **`PermisosPorAccion`**: cada *view* declara qué ***permissions* de *model*** (los que Django crea solos: `view_ticket`, `change_ticket`…, módulo 14) exige cada *action*. Si una *action* no está en la lista, **se deniega**. Así, añadir un método nuevo a una *view* no lo abre por accidente.

En las *views*, la lista es `PERSONAL = [IsAuthenticated, EsPersonal, PermisosPorAccion]`: `IsAuthenticated` va primero para que el 401 lo dé la clase estándar de DRF (el primer filtro de la imagen del §0); los dos niveles propios son los otros dos.

El reparto de *permissions* vive en un *group* definido en código:

```python
# core/grupos.py
"""Grupos de personal con sus permisos, definidos en código (versionados y repetibles en cada entorno)."""

from django.apps import apps
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission
from django.db.models import Q

GRUPOS = {
    "Soporte": {
        "tickets.ticket": ["view", "change"],
        "importaciones.importacion": ["view", "change"],
        "finanzas.movimiento": ["view", "change"],
        "finanzas.categoria": ["view"],
        "finanzas.comercio": ["view", "change"],
        "hogares.hogar": ["view"],
        "hogares.membresia": ["view"],
        "usuarios.usuario": ["view"],
        "core.registroauditoria": ["view"],
        "django_celery_beat.periodictask": ["view"],
    },
}


def crear_grupos(sender=None, **kwargs):
    """Receptor de post_migrate: deja los grupos exactamente como dice GRUPOS (idempotente)."""
    # post_migrate se emite app por app y los permisos de cada app se crean en SU señal: cuando llega la de
    # "core" (de las primeras en INSTALLED_APPS), los de tickets o finanzas aún no existen en una BD nueva.
    for app_config in apps.get_app_configs():
        create_permissions(app_config, verbosity=0)
    for nombre, por_modelo in GRUPOS.items():
        filtro = Q(pk__in=[])
        for etiqueta, acciones in por_modelo.items():
            app_label, modelo = etiqueta.split(".")
            codigos = [f"{accion}_{modelo}" for accion in acciones]
            filtro |= Q(content_type__app_label=app_label, codename__in=codigos)
        grupo, _ = Group.objects.get_or_create(name=nombre)
        grupo.permissions.set(Permission.objects.filter(filtro))
```

```python
# core/apps.py
from django.apps import AppConfig
from django.db.models.signals import post_migrate


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from .grupos import crear_grupos

        # Una data migration no sirve: en una BD nueva los permisos se crean DESPUÉS de las migraciones
        post_migrate.connect(crear_grupos, sender=self, dispatch_uid="core_crear_grupos")
```

- **Definido en código**: el *group* es igual en desarrollo, en los tests y en producción, y los cambios quedan en Git. Crear *groups* a mano en producción es configuración que nadie recuerda.
- **¿Por qué `post_migrate` y no una *data migration*?** En una base de datos nueva, los *permissions* los crea Django en `post_migrate`, **después** de las *migrations*: una *data migration* no los encontraría.
- **`create_permissions` para todas las apps**: `post_migrate` se emite app por app en el orden de `INSTALLED_APPS`, y `core` va de las primeras; cuando llega su *signal*, los *permissions* de `tickets` o `finanzas` aún no existen. Crearlos antes (es idempotente) evita depender del orden.
- **`grupo.permissions.set(...)`** deja el *group* exactamente como dice el código: si quitas un *permission* de `GRUPOS`, desaparece en el siguiente `migrate`.
- **Soporte puede mirar casi todo y actuar sobre tickets, importaciones y movimientos**, pero no desactivar usuarios ni pausar *periodic tasks*: eso queda para un superusuario (que tiene todos los *permissions*). Para dar acceso a alguien: `is_staff=True` y el *group* Soporte. Los *permissions* de `finanzas.comercio` los usa el ejercicio 2.

El *frontend* necesita saber si mostrar la sección "Soporte": `/auth/me/` devuelve ahora `es_personal`.

```python
# usuarios/api/serializers.py
class UsuarioSerializer(serializers.ModelSerializer):
    es_personal = serializers.BooleanField(source="is_staff", read_only=True)  # el frontend muestra "Soporte"

    class Meta:
        model = Usuario
        fields = ["id", "email", "nombre", "apellidos", "fecha_alta", "es_personal"]
        read_only_fields = ["id", "email", "fecha_alta", "es_personal"]
```

Ocultar el menú es solo comodidad: quien protege es la API.

## 3. Contar sin N+1 ni *aggregations* gigantes

```python
# core/consultas.py
from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce


def contar(modelo, campo: str):
    """COUNT correlacionado: se calcula solo para las filas de la página, no para toda la tabla.

    Con `annotate(Count("movimientos"))` el GROUP BY con JOIN agregaría TODOS los movimientos de TODOS
    los hogares antes de aplicar el LIMIT de la paginación.
    """
    sub = modelo.objects.filter(**{campo: OuterRef("pk")}).order_by().values(campo).annotate(n=Count("pk")).values("n")
    return Coalesce(Subquery(sub, output_field=IntegerField()), Value(0))
```

- `filter(**{campo: OuterRef("pk")})`: las filas del *model* contado que apuntan a la fila de fuera, el hogar (módulo 07).
- `order_by()`: quita el `Meta.ordering` del *model*, que añadiría columnas al `GROUP BY`.
- `values(campo).annotate(n=Count("pk")).values("n")`: `values()` antes de `annotate()` es el `GROUP BY` (módulo 08), y el segundo `values("n")` deja una sola columna, que es lo que admite una `Subquery`.
- `Coalesce(..., Value(0))`: un hogar sin movimientos no da ninguna fila en la *subquery* (`NULL`), y se muestra como 0.

Un listado de hogares con "nº de miembros" y "nº de movimientos" es el N+1 clásico si cada fila hace su `.count()`. Con `annotate(Count(...))` desaparece el N+1, pero el `GROUP BY` sobre el `JOIN` agrega **todos** los movimientos de **todos** los hogares antes de paginar. Con una `Subquery` correlacionada (*correlated subquery*), PostgreSQL cuenta solo para las filas de la página, usando el *index* `(hogar, …)` de cada tabla. Se puede ordenar por ella (`?ordering=-num_movimientos`), pero eso ya no es gratis: para ordenar, PostgreSQL calcula la *subquery* para **todos** los hogares antes del `LIMIT`. La ventaja de arriba es con el orden por defecto (`-creado`); si la tabla crece y ese orden se usa, toca un contador desnormalizado (una columna que se mantiene al crear y borrar).

## 4. La API

Siete recursos y un resumen, todos con `PERSONAL` y su `permisos_por_accion`:

| *Request* | *Permission* | Qué hace |
|---|---|---|
| `GET /backoffice/resumen/` | ver tickets e importaciones | Tickets de las últimas 24 h por estado, atascados, importaciones en curso y con error |
| `GET /backoffice/tickets/?estado=&atascado=true&search=` | `view_ticket` | Tickets de **todos** los hogares |
| `POST /backoffice/tickets/reprocesar/` `{"ids": [..]}` | `change_ticket` | Reprocesa los de error o revisión (*service* del módulo 74) y vuelve a encolar los atascados (`tickets.desatascar`), auditado; `{"hechos", "omitidos"}` |
| `GET /backoffice/importaciones/?parada=true` · `POST …/{id}/deshacer/` · `POST …/{id}/detener/` | `view`/`change_importacion` | Deshacer: *service* del módulo 75. Detener: una parada pasa a `error` (`importaciones.abandonar`). Auditados |
| `GET /backoffice/hogares/` · `…/{id}/` | `view_hogar` (+ `view_membresia`) | Con contadores; el detalle, con sus miembros |
| `GET /backoffice/usuarios/` · `PATCH …/{id}/` `{"is_active": false}` | `view`/`change_usuario` | Desactivar corta el acceso al instante |
| `GET /backoffice/movimientos/?hogar=` · `POST …/recategorizar/` | `view`/`change_movimiento` | Nunca con la categoría de otro hogar; emite `movimientos_cambiados` |
| `GET /backoffice/auditoria/?modelo=finanzas.movimiento&object_id=` | `view_registroauditoria` | Solo lectura, también para el superusuario |
| `GET /backoffice/tareas/` · `PATCH …/{id}/` `{"enabled": false}` | `view`/`change_periodictask` | Pausar una *periodic task* de Celery Beat (módulo 78) |

### Lo atascado se puede desatascar

El correo del §0 es de un ticket en `procesando`, y `reprocesar()` solo admite `revisar` y `error`; `deshacer()`, solo `completada` y `error`. Sin nada más, soporte vería el problema y solo le quedaría `manage.py shell`. Los barridos de los módulos 74 y 75 lo arreglan solos (cada 15 minutos, lo quieto una hora), pero quien atiende el correo no tiene por qué esperar. Por eso hay dos *services* más, y los dos solo actúan sobre lo que lleva `ATASCADO` (30 minutos) **sin moverse**: un ticket vivo se reclama cada 15 minutos como mucho (`retry_backoff_max=900`) y una importación viva toca la fecha al analizar y en cada lote, así que no se corta nada que avance. ¿Por qué 30 y no 15? Un ticket sano puede pasar hasta 15 minutos sin moverse, esperando su reintento más largo (`retry_backoff_max=900`): con un umbral de 15, la lista de atascados lo incluiría. Con 30 hay margen.

```python
# tickets/services.py (sección 2, junto a rescatar_atascados)
def desatascar(ticket: Ticket, *, quieto: timedelta) -> bool:
    """Soporte: vuelve a encolar un ticket parado en pendiente o procesando, sin esperar al barrido.

    Solo si lleva `quieto` sin moverse: uno vivo se reclama al menos cada 15 minutos (empezar actualiza la fecha),
    y encolar uno que se está procesando sería trabajo doble. Los intentos vuelven a 0: lo pide una persona."""
    ahora = timezone.now()
    movidos = Ticket.objects.filter(
        pk=ticket.pk, estado__in=[E.PENDIENTE, E.PROCESANDO], actualizado__lt=ahora - quieto
    ).update(actualizado=ahora, intentos=0)
    if movidos:
        _encolar(ticket.pk)
    return bool(movidos)


# importaciones/services.py (sección 3, junto a rescatar_atascados)
def abandonar(imp: Importacion, *, quieta: timedelta) -> bool:
    """Soporte: da por fallida una importación parada (`quieta` sin moverse), para poder deshacerla ya.

    Una viva actualiza la fecha en cada paso (analizar, cada lote), así que no se corta una que avanza. Los lotes
    que aún estén en la cola ven el estado error y no hacen nada."""
    ahora = timezone.now()
    with transaction.atomic():
        paradas = Importacion.objects.filter(
            pk=imp.pk, estado__in=[E.PENDIENTE, E.ANALIZANDO, E.IMPORTANDO], actualizado__lt=ahora - quieta
        ).update(
            estado=E.ERROR, error="Soporte ha detenido la importación. Puedes deshacer y repetir.", terminado_en=ahora
        )
        if paradas:
            _avisar(importacion_terminada, imp.pk)
    return bool(paradas)
```

La condición va **dentro del `UPDATE`**, no en un `if` de Python antes: si el *worker* reclama el ticket o un lote toca la importación entre medias, el `UPDATE` no encuentra la fila y no hace nada. Un `if` seguido de un `save()` tendría esa carrera.

### El código

```python
# backoffice/api/serializers.py
from django.contrib.auth import get_user_model
from django_celery_beat.models import PeriodicTask
from rest_framework import serializers

from core.models import RegistroAuditoria
from finanzas.models import Movimiento
from hogares.models import Hogar
from importaciones.models import Importacion
from tickets.models import Ticket


class TicketSoporteSerializer(serializers.ModelSerializer):
    hogar_nombre = serializers.CharField(source="hogar.nombre", read_only=True)
    subido_por = serializers.EmailField(source="subido_por.email", read_only=True, default=None, allow_null=True)

    class Meta:
        model = Ticket
        fields = [
            "id",
            "hogar",
            "hogar_nombre",
            "subido_por",
            "estado",
            "intentos",
            "confianza",
            "error",
            "nombre_original",
            "creado",
            "actualizado",
        ]
        read_only_fields = fields


class ImportacionSoporteSerializer(serializers.ModelSerializer):
    hogar_nombre = serializers.CharField(source="hogar.nombre", read_only=True)
    progreso = serializers.IntegerField(read_only=True)

    class Meta:
        model = Importacion
        fields = [
            "id",
            "hogar",
            "hogar_nombre",
            "nombre_original",
            "estado",
            "progreso",
            "total_filas",
            "creados",
            "conciliados",
            "duplicados",
            "error",
            "creado",
        ]
        read_only_fields = fields


class HogarSoporteSerializer(serializers.ModelSerializer):
    num_miembros = serializers.IntegerField(read_only=True)
    num_movimientos = serializers.IntegerField(read_only=True)

    class Meta:
        model = Hogar
        fields = ["id", "nombre", "zona_horaria", "num_miembros", "num_movimientos", "creado"]
        read_only_fields = fields


class MiembroSoporteSerializer(serializers.Serializer):
    usuario = serializers.IntegerField(source="usuario_id")
    email = serializers.EmailField(source="usuario.email")
    rol = serializers.CharField()


class HogarDetalleSoporteSerializer(HogarSoporteSerializer):
    miembros = MiembroSoporteSerializer(source="membresias", many=True, read_only=True)

    class Meta(HogarSoporteSerializer.Meta):
        fields = [*HogarSoporteSerializer.Meta.fields, "miembros"]
        read_only_fields = fields


class UsuarioSoporteSerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = ["id", "email", "nombre", "apellidos", "is_active", "is_staff", "fecha_alta", "last_login"]
        read_only_fields = ["id", "email", "nombre", "apellidos", "is_staff", "fecha_alta", "last_login"]


class MovimientoSoporteSerializer(serializers.ModelSerializer):
    categoria_nombre = serializers.CharField(source="categoria.nombre", read_only=True, default=None, allow_null=True)

    class Meta:
        model = Movimiento
        fields = ["id", "hogar", "fecha", "importe", "concepto", "categoria", "categoria_nombre", "origen", "revisado"]
        read_only_fields = fields


class RecategorizarSoporteSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=1000)
    categoria = serializers.IntegerField()


class ResultadoLoteSerializer(serializers.Serializer):
    hechos = serializers.IntegerField()
    omitidos = serializers.IntegerField()


class IdsSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=500)


class AuditoriaSerializer(serializers.ModelSerializer):
    usuario = serializers.EmailField(source="usuario.email", read_only=True, default=None, allow_null=True)
    modelo = serializers.SerializerMethodField()
    # Un JSONField sale en OpenAPI sin tipo (unknown en TypeScript); siempre es un objeto
    # {campo: [antes, después]} o {motivo, jti}, y así lo dice el esquema
    cambios = serializers.DictField(read_only=True)

    class Meta:
        model = RegistroAuditoria
        fields = ["id", "fecha", "usuario", "accion", "modelo", "object_id", "representacion", "cambios"]
        read_only_fields = fields

    def get_modelo(self, registro) -> str:
        return f"{registro.content_type.app_label}.{registro.content_type.model}"


class TareaProgramadaSerializer(serializers.ModelSerializer):
    horario = serializers.CharField(source="crontab", read_only=True, default=None, allow_null=True)

    class Meta:
        model = PeriodicTask
        fields = ["id", "name", "task", "horario", "enabled", "last_run_at", "total_run_count"]
        read_only_fields = ["id", "name", "task", "horario", "last_run_at", "total_run_count"]


class PorEstadoSerializer(serializers.Serializer):
    clave = serializers.CharField()
    total = serializers.IntegerField()


class ResumenSerializer(serializers.Serializer):
    tickets_24h = PorEstadoSerializer(many=True)
    tickets_atascados = serializers.IntegerField()
    importaciones_en_curso = serializers.IntegerField()
    importaciones_con_error_7d = serializers.IntegerField()
    hogares = serializers.IntegerField()
    usuarios_activos = serializers.IntegerField()
```

```python
# backoffice/api/views.py
"""API del backoffice: lo que el equipo de soporte necesita, para TODOS los hogares, desde la propia app.

Las acciones llaman a los mismos servicios que la API de los usuarios (mismas reglas, señales y tareas)
y quedan registradas en la auditoría con el usuario de soporte que las hizo.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F, Q
from django.forms.models import model_to_dict
from django.utils import timezone
from django_celery_beat.models import PeriodicTask
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from backoffice.permisos import EsPersonal, PermisosPorAccion
from core.auditoria import registrar
from core.consultas import contar
from core.models import RegistroAuditoria
from finanzas.models import Categoria, Movimiento
from finanzas.signals import movimientos_cambiados
from hogares.models import Hogar, Membresia
from importaciones import services as importaciones
from importaciones.exceptions import EstadoNoPermitido as ImportacionNoDeshacible
from importaciones.models import Importacion
from tickets import services as tickets
from tickets.exceptions import EstadoNoPermitido as TicketNoReprocesable
from tickets.models import Ticket
from usuarios.services import avisar_sesiones_revocadas

from . import serializers as s

PERSONAL = [IsAuthenticated, EsPersonal, PermisosPorAccion]
ATASCADO = timedelta(minutes=30)  # un ticket vivo se reclama cada 15 min como mucho (retry_backoff_max=900)
M = RegistroAuditoria.Accion.MODIFICAR


def _ticket_atascado():
    return Q(estado__in=[Ticket.Estado.PENDIENTE, Ticket.Estado.PROCESANDO], actualizado__lt=timezone.now() - ATASCADO)


def _importacion_parada():
    return Q(estado__in=["pendiente", "analizando", "importando"], actualizado__lt=timezone.now() - ATASCADO)


class ResumenView(APIView):
    """La primera pantalla de soporte: ¿va todo bien?"""

    permission_classes = PERSONAL
    permisos_por_accion = {None: ["tickets.view_ticket", "importaciones.view_importacion"]}

    @extend_schema(responses=s.ResumenSerializer)
    def get(self, request, *args, **kwargs):
        ahora = timezone.now()
        por_estado = (
            Ticket.objects.filter(creado__gte=ahora - timedelta(hours=24))
            .values("estado")
            .annotate(total=Count("id"))
            .order_by("estado")
        )
        importaciones_qs = Importacion.objects.aggregate(
            en_curso=Count("id", filter=Q(estado__in=["pendiente", "analizando", "importando"])),
            con_error=Count("id", filter=Q(estado="error", creado__gte=ahora - timedelta(days=7))),
        )
        datos = {
            "tickets_24h": [{"clave": f["estado"], "total": f["total"]} for f in por_estado],
            "tickets_atascados": Ticket.objects.filter(_ticket_atascado()).count(),
            "importaciones_en_curso": importaciones_qs["en_curso"],
            "importaciones_con_error_7d": importaciones_qs["con_error"],
            "hogares": Hogar.objects.count(),
            "usuarios_activos": get_user_model().objects.filter(is_active=True).count(),
        }
        return Response(s.ResumenSerializer(datos).data)


class TicketSoporteViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.TicketSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["tickets.view_ticket"],
        "retrieve": ["tickets.view_ticket"],
        "reprocesar": ["tickets.change_ticket"],
    }
    filterset_fields = ["estado", "hogar"]
    search_fields = ["=id", "hogar__nombre", "subido_por__email"]
    ordering = ["-creado"]

    def get_queryset(self):
        qs = Ticket.objects.select_related("hogar", "subido_por")
        if self.request.query_params.get("atascado") == "true":
            qs = qs.filter(_ticket_atascado())
        return qs

    @extend_schema(
        parameters=[OpenApiParameter("atascado", bool, description="Más de 30 min sin moverse")],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(request=s.IdsSerializer, responses=s.ResultadoLoteSerializer)
    @action(detail=False, methods=["post"])
    def reprocesar(self, request, *args, **kwargs):
        """Reprocesa varios tickets: los de error o revisión empiezan de cero; los atascados se vuelven a encolar.

        Se omiten los procesados y los que siguen vivos (en pendiente o procesando, pero moviéndose)."""
        ids = s.IdsSerializer(data=request.data)
        ids.is_valid(raise_exception=True)
        hechos = omitidos = 0
        for ticket in Ticket.objects.filter(pk__in=ids.validated_data["ids"]):
            antes = model_to_dict(ticket)
            try:
                with transaction.atomic():
                    if ticket.estado in (Ticket.Estado.PENDIENTE, Ticket.Estado.PROCESANDO):
                        if not tickets.desatascar(ticket, quieto=ATASCADO):
                            raise TicketNoReprocesable()
                        ticket.refresh_from_db()
                    else:
                        ticket = tickets.reprocesar(ticket)
                    registrar(ticket, M, request.user, antes=antes)
                hechos += 1
            except TicketNoReprocesable:
                omitidos += 1
        return Response({"hechos": hechos, "omitidos": omitidos})


class ImportacionSoporteViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.ImportacionSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["importaciones.view_importacion"],
        "retrieve": ["importaciones.view_importacion"],
        "deshacer": ["importaciones.change_importacion"],
        "detener": ["importaciones.change_importacion"],
    }
    filterset_fields = ["estado", "hogar"]
    search_fields = ["=id", "hogar__nombre", "nombre_original"]
    ordering = ["-creado"]

    def get_queryset(self):
        qs = Importacion.objects.select_related("hogar")
        if self.request.query_params.get("parada") == "true":
            qs = qs.filter(_importacion_parada())
        return qs

    @extend_schema(parameters=[OpenApiParameter("parada", bool, description="Más de 30 min sin moverse")])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(request=None, responses=s.ImportacionSoporteSerializer)
    @action(detail=True, methods=["post"])
    def deshacer(self, request, *args, **kwargs):
        importacion = self.get_object()
        antes = model_to_dict(importacion)
        try:
            with transaction.atomic():
                importacion = importaciones.deshacer(importacion)
                registrar(importacion, M, request.user, antes=antes)
        except ImportacionNoDeshacible as e:
            raise ValidationError({"estado": [str(e)]}) from e
        return Response(self.get_serializer(importacion).data)

    @extend_schema(request=None, responses=s.ImportacionSoporteSerializer)
    @action(detail=True, methods=["post"])
    def detener(self, request, *args, **kwargs):
        """Una importación parada pasa a error; desde ahí, soporte o el usuario pueden deshacerla."""
        importacion = self.get_object()
        antes = model_to_dict(importacion)
        with transaction.atomic():
            if not importaciones.abandonar(importacion, quieta=ATASCADO):
                raise ValidationError({"estado": ["La importación no está parada: sigue avanzando o ya terminó."]})
            importacion.refresh_from_db()
            registrar(importacion, M, request.user, antes=antes)
        return Response(self.get_serializer(importacion).data)


class HogarSoporteViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = PERSONAL
    permisos_por_accion = {"list": ["hogares.view_hogar"], "retrieve": ["hogares.view_hogar", "hogares.view_membresia"]}
    search_fields = ["nombre", "=id", "membresias__usuario__email"]
    ordering_fields = ["creado", "num_movimientos"]
    ordering = ["-creado"]

    def get_queryset(self):
        qs = Hogar.objects.annotate(
            num_miembros=contar(Membresia, "hogar"), num_movimientos=contar(Movimiento, "hogar")
        )
        if self.action == "retrieve":
            qs = qs.prefetch_related("membresias__usuario")
        return qs.distinct() if self.request.query_params.get("search") else qs  # el JOIN de la búsqueda duplica

    def get_serializer_class(self):
        return s.HogarDetalleSoporteSerializer if self.action == "retrieve" else s.HogarSoporteSerializer


class UsuarioSoporteViewSet(mixins.UpdateModelMixin, viewsets.ReadOnlyModelViewSet):
    """Ver usuarios; activar o desactivar (solo quien tenga usuarios.change_usuario, no el grupo Soporte)."""

    serializer_class = s.UsuarioSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["usuarios.view_usuario"],
        "retrieve": ["usuarios.view_usuario"],
        "partial_update": ["usuarios.change_usuario"],
    }
    http_method_names = ["get", "patch", "head", "options"]
    queryset = get_user_model().objects.order_by("-fecha_alta")
    filterset_fields = ["is_active", "is_staff"]
    search_fields = ["email", "nombre", "apellidos"]

    @transaction.atomic  # el cambio y su registro de auditoría, o los dos o ninguno (como en el módulo 73)
    def perform_update(self, serializer):
        if serializer.instance == self.request.user:
            raise ValidationError({"is_active": ["No puedes desactivar tu propia cuenta."]})
        # change_usuario no basta para tocar a alguien de más nivel: el grupo "Administración" (ejercicio 4) no puede
        # desactivar a un superusuario y dejar el sistema sin ninguno
        if serializer.instance.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Solo un superusuario puede cambiar a otro superusuario.")
        antes = model_to_dict(serializer.instance, fields=["is_active"])
        usuario = serializer.save()
        # un usuario desactivado deja de poder usar su access token en la siguiente petición:
        # JWTAuthentication rechaza a los usuarios inactivos (módulo 35). Y su WebSocket abierto, que no vuelve a
        # preguntar, se cierra (módulo 76)
        if antes["is_active"] and not usuario.is_active:
            avisar_sesiones_revocadas(usuario.pk)
        registrar(usuario, M, self.request.user, antes=antes)


class MovimientoSoporteViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = s.MovimientoSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["finanzas.view_movimiento"],
        "retrieve": ["finanzas.view_movimiento"],
        "recategorizar": ["finanzas.change_movimiento"],
    }
    filterset_fields = ["hogar", "revisado", "origen", "categoria"]
    search_fields = ["concepto", "comercio__nombre"]
    ordering = ["-fecha", "-id"]
    queryset = Movimiento.objects.select_related("categoria")

    @extend_schema(request=s.RecategorizarSoporteSerializer, responses=s.ResultadoLoteSerializer)
    @action(detail=False, methods=["post"])
    def recategorizar(self, request, *args, **kwargs):
        datos = s.RecategorizarSoporteSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        categoria = Categoria.objects.filter(pk=datos.validated_data["categoria"]).first()
        if categoria is None:
            raise ValidationError({"categoria": ["No existe."]})
        ids = datos.validated_data["ids"]
        with transaction.atomic():
            del_hogar = Movimiento.objects.filter(pk__in=ids, hogar_id=categoria.hogar_id)  # nunca de otro hogar
            antes = {m.pk: model_to_dict(m) for m in del_hogar}
            meses = {datos["fecha"].replace(day=1) for datos in antes.values()}
            n = del_hogar.update(categoria=categoria, revisado=True, version=F("version") + 1)  # If-Match
            for mov in Movimiento.objects.filter(pk__in=antes):
                registrar(mov, M, request.user, antes=antes[mov.pk])
            transaction.on_commit(
                lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=categoria.hogar_id, meses=meses)
            )
        return Response({"hechos": n, "omitidos": len(set(ids)) - n})


class AuditoriaViewSet(viewsets.ReadOnlyModelViewSet):
    """Solo lectura, también para el superusuario: una auditoría que se puede editar no sirve."""

    serializer_class = s.AuditoriaSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {"list": ["core.view_registroauditoria"], "retrieve": ["core.view_registroauditoria"]}
    filterset_fields = ["accion", "object_id"]
    search_fields = ["representacion", "usuario__email"]
    queryset = RegistroAuditoria.objects.select_related("usuario", "content_type")

    @extend_schema(parameters=[OpenApiParameter("modelo", str, description="app.modelo, p. ej. finanzas.movimiento")])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset()
        if modelo := self.request.query_params.get("modelo"):
            app, _, nombre = modelo.partition(".")
            qs = qs.filter(content_type__app_label=app, content_type__model=nombre)
        return qs


class TareaProgramadaViewSet(mixins.UpdateModelMixin, viewsets.ReadOnlyModelViewSet):
    """Las tareas de Celery Beat (DatabaseScheduler): verlas y pausarlas/reanudarlas."""

    serializer_class = s.TareaProgramadaSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["django_celery_beat.view_periodictask"],
        "retrieve": ["django_celery_beat.view_periodictask"],
        "partial_update": ["django_celery_beat.change_periodictask"],
    }
    http_method_names = ["get", "patch", "head", "options"]
    queryset = PeriodicTask.objects.select_related("crontab").order_by("name")
    pagination_class = None

    @transaction.atomic
    def perform_update(self, serializer):
        antes = model_to_dict(serializer.instance, fields=["enabled"])
        tarea = serializer.save()  # PeriodicTask.save avisa a Beat de que la programación cambió
        registrar(tarea, M, self.request.user, antes=antes)
```

```python
# backoffice/api/urls.py
from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("tickets", views.TicketSoporteViewSet, basename="soporte-ticket")
router.register("importaciones", views.ImportacionSoporteViewSet, basename="soporte-importacion")
router.register("hogares", views.HogarSoporteViewSet, basename="soporte-hogar")
router.register("usuarios", views.UsuarioSoporteViewSet, basename="soporte-usuario")
router.register("movimientos", views.MovimientoSoporteViewSet, basename="soporte-movimiento")
router.register("auditoria", views.AuditoriaViewSet, basename="soporte-auditoria")
router.register("tareas", views.TareaProgramadaViewSet, basename="soporte-tarea")

urlpatterns = [path("resumen/", views.ResumenView.as_view(), name="soporte-resumen"), *router.urls]
```

```python
# config/api_urls.py
    path("backoffice/", include("backoffice.api.urls")),
```

Detalles:

- **Las *actions* usan los *services*** (`tickets.reprocesar`, `importaciones.deshacer`): las mismas comprobaciones de estado, los mismos `on_commit`, los mismos *signals*. Un `update()` directo se las saltaría.
- **Todo lo que hace soporte queda en la auditoría** con su usuario, y la auditoría **no tiene** *actions* de escritura: ni siquiera el superusuario puede borrar un registro desde la API.
- **Desactivar un usuario** basta para echarlo: `JWTAuthentication` rechaza a los usuarios inactivos en cada *request* (y el *refresh* también falla), así que su *access token* deja de valer en la siguiente llamada. Lo que no pasa por `JWTAuthentication` es su WebSocket abierto (módulo 76): por eso desactivar envía `sesiones_revocadas`, como cambiar la contraseña, y el socket se cierra con `4401`. El test del WebSocket del módulo 76 (`test_desactivar_la_cuenta_o_cambiar_la_contrasena_cierra_el_socket`) ya trae los dos casos, y el de desactivar usa este *endpoint*: vuelve a ejecutarlo ahora (`uv run pytest notificaciones -q`). Nadie puede desactivarse a sí mismo.
- **Recategorizar audita después del `update()`**: `registrar` compara el estado anterior (guardado antes) con el actual; si se registrara antes de cambiar, no habría diferencias que guardar. Y como `update()` no pasa por `save()`, la `version` (el ETag del módulo 73) se sube a mano: si un usuario tiene abierto uno de esos movimientos, su `If-Match` ya no coincide y recibe un 412 en lugar de pisar el cambio de soporte.
- **`ResumenView` es una `APIView`** (sin `action`): su entrada en `permisos_por_accion` usa la clave `None`.
- **Pausar una *periodic task***: `PeriodicTask.save()` marca la programación como cambiada y Beat (`DatabaseScheduler`) la relee en su siguiente ciclo, sin reiniciar nada.

> 🔎 **Comprobado:** el *serializer* del resumen se llama `PorEstadoSerializer` y no `Contador` porque el módulo 76 ya tiene un componente `Contador` (el de la campana, con `inline_serializer`), y drf-spectacular avisa si dos componentes comparten nombre. Y los campos `estado` de tickets e importaciones tienen opciones distintas: sin nombre propio, el *schema* los llama `Estado158Enum`. Se les da nombre con `ENUM_NAME_OVERRIDES` en `SPECTACULAR_SETTINGS` (`config/settings/base.py`):

```python
    "ENUM_NAME_OVERRIDES": {
        "EstadoTicketEnum": "tickets.models.Ticket.Estado",
        "EstadoImportacionEnum": "importaciones.models.Importacion.Estado",
    },
```

Son nombres que acaban en los tipos de TypeScript que se generan del *schema* (módulo 80): merece la pena que sean legibles.

## 5. Tests

```python
# backoffice/tests/test_backoffice.py
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone
from django_celery_beat.models import CrontabSchedule, PeriodicTask
from rest_framework_simplejwt.tokens import AccessToken

from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MembresiaFactory, MovimientoFactory, UsuarioFactory
from core.models import RegistroAuditoria
from finanzas.models import Movimiento
from importaciones.models import Importacion
from tickets.models import Ticket
from tickets.tests.conftest import archivo_ticket

pytestmark = pytest.mark.django_db
URL = "/api/v1/backoffice/"


@pytest.fixture
def soporte(cliente):
    usuario = UsuarioFactory(is_staff=True)
    usuario.groups.add(Group.objects.get(name="Soporte"))  # lo crea post_migrate (core/grupos.py)
    c = cliente(usuario)
    c.usuario = usuario
    return c


@pytest.fixture
def superusuario(cliente):
    return cliente(UsuarioFactory(is_staff=True, is_superuser=True))


def ticket(hogar=None, estado=Ticket.Estado.ERROR, huella="a", **extra):
    hogar = hogar or HogarFactory()
    return Ticket.objects.create(
        hogar=hogar,
        cuenta=CuentaFactory(hogar=hogar),
        archivo=archivo_ticket(),
        huella_archivo=huella,
        estado=estado,
        **extra,
    )


def test_quien_no_es_personal_ni_sabe_que_existe(cliente, api):
    usuario = MembresiaFactory().usuario  # usuario normal, admin de su hogar
    assert cliente(usuario).get(URL + "tickets/").status_code == 404
    assert api.get(URL + "tickets/").status_code == 401


def test_personal_sin_el_permiso_concreto_recibe_403(cliente):
    sin_grupo = cliente(UsuarioFactory(is_staff=True))
    assert sin_grupo.get(URL + "tickets/").status_code == 403


def test_resumen(soporte):
    ticket(huella="a")
    atascado = ticket(huella="b", estado=Ticket.Estado.PROCESANDO)
    Ticket.objects.filter(pk=atascado.pk).update(actualizado=timezone.now() - timedelta(hours=1))
    r = soporte.get(URL + "resumen/")
    assert r.status_code == 200
    assert r.data["tickets_atascados"] == 1
    assert {f["clave"]: f["total"] for f in r.data["tickets_24h"]} == {"error": 1, "procesando": 1}


def test_tickets_de_todos_los_hogares_filtro_atascados_y_reprocesar(soporte, django_capture_on_commit_callbacks):
    con_error = ticket(huella="a")
    procesado = ticket(huella="b", estado=Ticket.Estado.PROCESADO)
    atascado = ticket(huella="c", estado=Ticket.Estado.PROCESANDO, intentos=8)
    Ticket.objects.filter(pk=atascado.pk).update(actualizado=timezone.now() - timedelta(hours=1))
    vivo = ticket(huella="d", estado=Ticket.Estado.PROCESANDO)  # se está procesando ahora mismo

    assert soporte.get(URL + "tickets/").data["count"] == 4  # de cualquier hogar
    assert [t["id"] for t in soporte.get(URL + "tickets/", {"atascado": "true"}).data["results"]] == [atascado.pk]

    with django_capture_on_commit_callbacks() as encolados:  # se encola el OCR, pero no se ejecuta en el test
        r = soporte.post(URL + "tickets/reprocesar/", {"ids": [con_error.pk, procesado.pk, atascado.pk, vivo.pk]})

    assert r.data == {"hechos": 2, "omitidos": 2}
    con_error.refresh_from_db()
    atascado.refresh_from_db()
    assert con_error.estado == Ticket.Estado.PENDIENTE and len(encolados) == 2
    assert atascado.intentos == 0 and atascado.actualizado > timezone.now() - timedelta(minutes=1)
    registro = RegistroAuditoria.objects.get(object_id=str(con_error.pk))
    assert registro.usuario == soporte.usuario and registro.cambios["estado"] == ["error", "pendiente"]


def test_detener_una_importacion_parada_para_poder_deshacerla(soporte):
    cuenta = CuentaFactory()

    def importacion(huella, hace_minutos):
        imp = Importacion.objects.create(
            hogar=cuenta.hogar, cuenta=cuenta, archivo=f"importaciones/{huella}.csv", nombre_original="e.csv",
            formato="csv", huella_archivo=huella.ljust(64, "0"), estado=Importacion.Estado.IMPORTANDO,
        )  # fmt: skip
        Importacion.objects.filter(pk=imp.pk).update(actualizado=timezone.now() - timedelta(minutes=hace_minutos))
        return imp

    parada, viva = importacion("a", 45), importacion("b", 2)
    assert [i["id"] for i in soporte.get(URL + "importaciones/", {"parada": "true"}).data["results"]] == [parada.pk]

    r = soporte.post(URL + f"importaciones/{viva.pk}/detener/")
    assert r.status_code == 400 and "sigue avanzando" in r.data["errors"]["estado"][0]

    r = soporte.post(URL + f"importaciones/{parada.pk}/detener/")
    assert r.status_code == 200 and r.data["estado"] == "error"
    assert RegistroAuditoria.objects.get(object_id=str(parada.pk)).cambios["estado"] == ["importando", "error"]
    assert soporte.post(URL + f"importaciones/{parada.pk}/deshacer/").data["estado"] == "deshecha"


def test_hogares_con_contadores_y_miembros(soporte, django_assert_max_num_queries):
    m = MembresiaFactory()
    MovimientoFactory.create_batch(3, cuenta=CuentaFactory(hogar=m.hogar))
    HogarFactory.create_batch(5)
    with django_assert_max_num_queries(5):  # sin N+1 aunque haya muchos hogares
        r = soporte.get(URL + "hogares/", {"ordering": "-num_movimientos"})
    assert r.data["results"][0] | {"num_miembros": 1, "num_movimientos": 3} == r.data["results"][0]
    detalle = soporte.get(URL + f"hogares/{m.hogar_id}/").data
    assert detalle["miembros"] == [{"usuario": m.usuario_id, "email": m.usuario.email, "rol": "admin"}]


def test_recategorizar_en_bloque_solo_dentro_del_hogar(soporte, django_capture_on_commit_callbacks):
    cuenta = CuentaFactory()
    destino = CategoriaFactory(hogar=cuenta.hogar)
    mios = MovimientoFactory.create_batch(2, cuenta=cuenta)
    ajeno = MovimientoFactory()
    with django_capture_on_commit_callbacks(execute=True):
        r = soporte.post(
            URL + "movimientos/recategorizar/", {"ids": [*[m.pk for m in mios], ajeno.pk], "categoria": destino.pk}
        )
    assert r.data == {"hechos": 2, "omitidos": 1}
    assert Movimiento.objects.filter(categoria=destino).count() == 2
    registro = RegistroAuditoria.objects.filter(object_id=str(mios[0].pk)).get()
    assert registro.cambios["categoria"][1] == str(destino.pk) and registro.usuario == soporte.usuario


def test_soporte_ve_usuarios_pero_solo_un_superusuario_los_desactiva(soporte, superusuario, api):
    usuario = UsuarioFactory()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(usuario)}")  # un JWT de verdad
    assert api.get("/api/v1/auth/me/").status_code == 200
    assert soporte.get(URL + "usuarios/", {"search": usuario.email}).data["count"] == 1
    assert soporte.patch(URL + f"usuarios/{usuario.pk}/", {"is_active": False}).status_code == 403

    assert superusuario.patch(URL + f"usuarios/{usuario.pk}/", {"is_active": False}).data["is_active"] is False
    assert api.get("/api/v1/auth/me/").status_code == 401  # su access token deja de valer al instante
    registro = RegistroAuditoria.objects.get(object_id=str(usuario.pk))
    assert registro.cambios == {"is_active": ["True", "False"]}  # solo lo que cambió: nunca el hash de la contraseña


def test_la_auditoria_es_de_solo_lectura(soporte):
    soporte.post(URL + "tickets/reprocesar/", {"ids": [ticket().pk]})
    lista = soporte.get(URL + "auditoria/", {"modelo": "tickets.ticket"}).data["results"]
    assert len(lista) == 1 and lista[0]["accion"] == "modificar"
    # DELETE no es una acción de la vista: PermisosPorAccion cierra por defecto (403) antes incluso del 405
    assert soporte.delete(URL + f"auditoria/{lista[0]['id']}/").status_code == 403


def test_pausar_una_tarea_programada(soporte, superusuario):
    tarea = PeriodicTask.objects.create(
        name="informes-mensuales",
        task="informes.tasks.generar_informes_mensuales",
        crontab=CrontabSchedule.objects.create(minute="0", hour="7", day_of_month="1"),
    )
    assert soporte.get(URL + "tareas/").data[0]["name"] == "informes-mensuales"
    assert soporte.patch(URL + f"tareas/{tarea.pk}/", {"enabled": False}).status_code == 403  # Soporte solo mira
    assert superusuario.patch(URL + f"tareas/{tarea.pk}/", {"enabled": False}).data["enabled"] is False


def test_si_falla_la_auditoria_no_se_guarda_el_cambio(superusuario, monkeypatch):
    usuario = UsuarioFactory()
    tarea = PeriodicTask.objects.create(
        name="informes-mensuales",
        task="informes.tasks.generar_informes_mensuales",
        crontab=CrontabSchedule.objects.create(minute="0", hour="7", day_of_month="1"),
    )

    def auditoria_caida(*args, **kwargs):
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr("backoffice.api.views.registrar", auditoria_caida)
    assert superusuario.patch(URL + f"usuarios/{usuario.pk}/", {"is_active": False}).status_code == 500
    assert superusuario.patch(URL + f"tareas/{tarea.pk}/", {"enabled": False}).status_code == 500
    # los dos perform_update son atómicos: sin su registro de auditoría, el cambio no queda
    usuario.refresh_from_db()
    tarea.refresh_from_db()
    assert usuario.is_active and tarea.enabled


def test_me_dice_si_es_personal(soporte, cliente):
    assert soporte.get("/api/v1/auth/me/").data["es_personal"] is True
    assert cliente(UsuarioFactory()).get("/api/v1/auth/me/").data["es_personal"] is False


def test_con_change_usuario_no_se_desactiva_a_un_superusuario(cliente):
    """El permiso deja tocar usuarios, no a alguien de más nivel: siempre queda quien administra el sistema."""
    from django.contrib.auth.models import Permission

    admin = UsuarioFactory(is_staff=True)
    admin.user_permissions.add(*Permission.objects.filter(codename__in=["view_usuario", "change_usuario"]))
    jefe, normal = UsuarioFactory(is_staff=True, is_superuser=True), UsuarioFactory()
    c = cliente(admin)
    assert c.patch(URL + f"usuarios/{jefe.pk}/", {"is_active": False}).status_code == 403
    assert c.patch(URL + f"usuarios/{normal.pk}/", {"is_active": False}).status_code == 200
    jefe.refresh_from_db()
    assert jefe.is_active
```

```bash
uv run pytest backoffice -q
uv run pytest -q
# todos en verde, 0 failed
```

- **Tres respuestas distintas, a propósito**: sin sesión, 401; usuario normal, 404 (no existe para él); personal sin el *permission* concreto, 403.
- **Un JWT de verdad** en el test de desactivar: `force_authenticate` se salta la *authentication*, así que no probaría que el *token* deja de valer.
- **`django_assert_max_num_queries(5)`** en el listado de hogares: si alguien vuelve a poner un `.count()` por fila, el test falla.

---

## ✅ Resultado de la fase

Un *backoffice* completo como API, protegido en dos niveles, que reutiliza los *services* del dominio y deja rastro de todo. Sin admin de Django, sin un segundo sistema de *login* y sin *templates*. En el módulo 81 le ponemos la interfaz dentro de la app Angular.

## 🏋️ Ejercicio

1. **Salud de las *queues***: añade al resumen el número de *workers* vivos y los mensajes pendientes de cada *queue* (`app.control.inspect().active_queues()` con un `timeout` corto, en *cache* 30 s para no bloquear la *request*).
2. **Fusionar comercios**: `POST /backoffice/comercios/fusionar/` `{"origen": [ids], "destino": id}` que reasigne los movimientos y borre los duplicados, en una *transaction* y auditado.
3. **Suplantar (*impersonate*) con cuidado**: un *endpoint* que emita un *access token* de 5 minutos de solo lectura para ver la app como un usuario concreto, registrado en la auditoría. ¿Qué riesgos tiene y cómo los limitarías?
4. **Grupo "Administración"**: crea un segundo *group* en `GRUPOS` con `change_usuario` y `change_periodictask`, para no depender de superusuarios.

<details>
<summary>Solución</summary>

**1. Salud de las *queues*.** Hay dos preguntas distintas y van a sitios distintos. **¿Qué *workers* están vivos y qué *queues* consumen?** se pregunta a los *workers* (`inspect`, difusión con espera). **¿Cuántos mensajes esperan?** se pregunta al ***broker***, declarando la *queue* en modo pasivo:

```python
# backoffice/salud.py
"""Salud de Celery para el resumen del backoffice (módulo 79, ejercicio 1)."""

import logging

from django.conf import settings
from django.core.cache import cache

from config.celery import app

logger = logging.getLogger(__name__)
CLAVE, DURACION = "backoffice:salud-colas", 30


def _pendientes(conexion, nombres: list[str]) -> dict[str, int | None]:
    """Mensajes esperando en cada cola, preguntando al broker (no a los workers)."""
    resultado = {}
    for nombre in nombres:
        # Un canal por cola: en AMQP, declarar en pasivo una cola que no existe CIERRA el canal
        try:
            with conexion.channel() as canal:
                resultado[nombre] = canal.queue_declare(queue=nombre, passive=True).message_count
        except Exception:  # cola aún no creada…  # noqa: BLE001
            resultado[nombre] = None
    return resultado


def calcular(timeout: float = 1.0) -> dict:
    try:
        conexion = app.connection_for_write()
        # Sin reintentos: si el broker está caído, el resumen lo dice en 1 s en vez de colgarse reintentando
        conexion.ensure_connection(max_retries=1, timeout=timeout)
    except Exception as e:  # el resumen no se puede caer porque el broker lo esté  # noqa: BLE001
        logger.warning("No se pudo contactar con el broker: %r", e)
        return {"workers": 0, "colas": [], "error": "No se puede contactar con el broker."}
    try:
        # inspect() difunde la pregunta y espera `timeout` segundos a que respondan los workers vivos
        activas = app.control.inspect(timeout=timeout, connection=conexion).active_queues() or {}
        por_cola: dict[str, int] = {}
        for colas in activas.values():
            for cola in colas:
                por_cola[cola["name"]] = por_cola.get(cola["name"], 0) + 1
        nombres = sorted(set(por_cola) | {settings.CELERY_TASK_DEFAULT_QUEUE, "ocr"})
        pendientes = _pendientes(conexion, nombres)
    except Exception as e:  # noqa: BLE001
        logger.warning("No se pudo consultar Celery: %r", e)
        return {"workers": 0, "colas": [], "error": "No se pudo consultar Celery."}
    finally:
        conexion.release()
    return {
        "workers": len(activas),
        "colas": [{"nombre": n, "workers": por_cola.get(n, 0), "pendientes": pendientes[n]} for n in nombres],
        "error": "",
    }


def salud_colas() -> dict:
    """Cacheado 30 s: con varios del equipo mirando el panel, el broker recibe una pregunta cada 30 s, no una por visita."""
    return cache.get_or_set(CLAVE, calcular, DURACION)
```

En `ResumenView`: `"celery": salud.salud_colas()`, con su `SaludColasSerializer` (`workers`, `colas[]` con `nombre`/`workers`/`pendientes`, `error`), y una línea en el panel de soporte que se pone en rojo si no hay *workers*.

Probado contra el RabbitMQ 4 y los *workers* reales de `compose.prod.yaml` (módulo 64):

```console
>>> salud.calcular()
{'workers': 2, 'colas': [{'nombre': 'default', 'workers': 1, 'pendientes': 0}, {'nombre': 'ocr', 'workers': 1, 'pendientes': 0}], 'error': ''}
>>> # 3 mensajes en una cola sin consumidor, y una cola que no existe
>>> salud._pendientes(conexion, ["pruebas-salud", "no-existe"])
{'pruebas-salud': 3, 'no-existe': None}
```

Dos detalles que importan:

- **Con el broker caído**, Celery reintenta la conexión: con los reintentos por defecto, el resumen tardaría **6 s** en responder. Con `ensure_connection(max_retries=1, timeout=1)` falla en 1-2 s y el panel muestra el error en vez de colgarse.
- **Un canal (*channel*) por *queue*.** En AMQP (*Advanced Message Queuing Protocol*), un `queue_declare(passive=True)` sobre una *queue* inexistente **cierra el canal**, y las consultas siguientes en ese canal fallarían.

**2. Fusionar comercios.**

```python
# backoffice/services.py
from django.db import transaction
from django.db.models import F
from django.db.models.functions import TruncMonth
from django.forms.models import model_to_dict
from rest_framework.exceptions import ValidationError

from core.auditoria import registrar
from core.models import RegistroAuditoria
from finanzas.models import Comercio, Movimiento
from finanzas.signals import movimientos_cambiados

A = RegistroAuditoria.Accion


@transaction.atomic
def fusionar_comercios(origen: list[int], destino: int, usuario) -> dict:
    """Los movimientos de `origen` pasan a `destino` y los duplicados se borran. Todo o nada, y auditado."""
    ids = sorted(set(origen) | {destino})
    # FOR UPDATE en orden de id: dos fusiones a la vez no se bloquean mutuamente (deadlock)
    comercios = {c.pk: c for c in Comercio.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    if faltan := set(ids) - comercios.keys():
        raise ValidationError({"origen": [f"No existen: {sorted(faltan)}"]})
    if len({c.hogar_id for c in comercios.values()}) > 1:  # cada hogar tiene los suyos (módulo 72, §9): no se mezclan
        raise ValidationError({"origen": ["Solo se fusionan comercios del mismo hogar."]})
    final, duplicados = comercios[destino], [comercios[i] for i in sorted(set(origen))]

    movimientos = Movimiento.objects.filter(comercio__in=duplicados)
    afectados = set(movimientos.annotate(mes=TruncMonth("fecha")).values_list("hogar_id", "mes").distinct())
    reasignados = movimientos.update(comercio=final, version=F("version") + 1)  # su detalle cambia: If-Match

    # lo que el destino no tenga y algún duplicado sí, se conserva
    antes = model_to_dict(final, fields=["nif", "categoria_sugerida"])
    final.nif = final.nif or next((c.nif for c in duplicados if c.nif), "")
    final.categoria_sugerida = final.categoria_sugerida or next(
        (c.categoria_sugerida for c in duplicados if c.categoria_sugerida), ""
    )
    final.save(update_fields=["nif", "categoria_sugerida", "actualizado"])
    registrar(final, A.MODIFICAR, usuario, antes=antes)
    for c in duplicados:
        registrar(c, A.BORRAR, usuario)  # la auditoría guarda su nombre (representacion)
    Comercio.objects.filter(pk__in=[c.pk for c in duplicados]).delete()

    # update() no emite post_save: dashboards (top comercios) de cada hogar y mes afectados
    por_hogar: dict[int, set] = {}
    for hogar_id, mes in afectados:
        por_hogar.setdefault(hogar_id, set()).add(mes)

    def avisar():
        for h, meses in por_hogar.items():
            movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=h, meses=meses)

    transaction.on_commit(avisar)
    return {"reasignados": reasignados, "borrados": len(duplicados)}
```

```python
# backoffice/api/views.py (+ router.register("comercios", …) en urls.py)
class ComercioSoporteViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Los comercios de los hogares con su uso, para detectar y fusionar duplicados (dentro de un hogar: ?hogar=)."""

    serializer_class = s.ComercioSoporteSerializer
    permission_classes = PERSONAL
    permisos_por_accion = {
        "list": ["finanzas.view_comercio"],
        "fusionar": ["finanzas.change_comercio", "finanzas.delete_comercio", "finanzas.change_movimiento"],
    }
    search_fields = ["nombre", "nif"]
    filterset_fields = ["hogar"]
    ordering = ["hogar", "nombre"]

    def get_queryset(self):
        return Comercio.objects.annotate(num_movimientos=contar(Movimiento, "comercio"))

    @extend_schema(request=s.FusionarComerciosSerializer, responses=s.ResultadoFusionSerializer)
    @action(detail=False, methods=["post"])
    def fusionar(self, request, *args, **kwargs):
        datos = s.FusionarComerciosSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        return Response(backoffice.fusionar_comercios(usuario=request.user, **datos.validated_data))
```

Fusionar **borra** comercios, así que exige `delete_comercio`, y solo dentro de un hogar: cada hogar tiene sus comercios (módulo 72, §9), y el "Mercadona" de otro no es un duplicado del nuestro. El listado se filtra con `?hogar=` para buscarlos. El *group* Soporte gana esos permisos en `GRUPOS`. Al reasignar con `update()` no se emite `post_save`, así que se avisa a mano con `movimientos_cambiados` por cada hogar y mes afectado: el "Dónde más gastas" del dashboard cambia.

> ⚠️ Queda un hueco: el nombre del comercio borrado desaparece, y el próximo extracto con "MERCADONA S.A. VALENCIA" puede volver a crear el duplicado si la similitud no llega al umbral. La solución completa es un campo `alias` (un `ArrayField` con los `nombre_normalizado` fusionados) que `reconocer_comercio` consulte también.

Además, para que funcione:

- En `backoffice/api/views.py`, `from backoffice import services as backoffice` (y `contar`, `Comercio` y `Movimiento` en los *imports*).
- En el grupo Soporte (`core/grupos.py`), `"delete"` en `"finanzas.comercio"`: `["view", "change", "delete"]` (fusionar borra). `"finanzas.movimiento": ["view", "change"]` ya estaba.
- En `backoffice/api/serializers.py`: `ComercioSoporteSerializer` (los campos del comercio, de solo lectura, más `num_movimientos`), `FusionarComerciosSerializer` (`origen`: lista de ids, entre 1 y 100; `destino`: un id que no esté en `origen`) y `ResultadoFusionSerializer` (`reasignados`, `borrados`).

**3. Suplantar.**

```python
# backoffice/api/views.py — UsuarioSoporteViewSet (permiso "suplantar": view_usuario + suplantar_usuario)
    @extend_schema(request=s.SuplantarSerializer, responses={201: s.TokenSuplantacionSerializer})
    @action(detail=True, methods=["post"])
    def suplantar(self, request, *args, **kwargs):
        """Un access token de 5 minutos, de SOLO LECTURA, para ver la app como este usuario (soporte).

        Sin refresh token: cuando caduca, se acabó. No se puede suplantar a personal (escalada de privilegios).
        """
        objetivo = self.get_object()
        if objetivo.is_staff or objetivo == request.user or not objetivo.is_active:
            raise ValidationError({"usuario": ["Solo se puede suplantar a usuarios normales y activos."]})
        datos = s.SuplantarSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        token = AccessToken.for_user(objetivo)
        token.set_exp(lifetime=SUPLANTACION)
        token["suplantado_por"] = request.user.pk  # JWTConSuplantacion: solo lectura y log de cada petición
        RegistroAuditoria.objects.create(
            usuario=request.user,
            accion=RegistroAuditoria.Accion.SUPLANTAR,
            content_type=ContentType.objects.get_for_model(objetivo),
            object_id=str(objetivo.pk),
            representacion=str(objetivo),
            cambios={"motivo": datos.validated_data["motivo"], "jti": token["jti"]},
        )
        caduca = int(SUPLANTACION.total_seconds())
        return Response({"access": str(token), "caduca_en": caduca}, status=status.HTTP_201_CREATED)
```

El token lleva el *claim* `suplantado_por`, y una subclase de `JWTAuthentication` (en `DEFAULT_AUTHENTICATION_CLASSES`) lo hace cumplir **en todas las *views***:

```python
# core/autenticacion.py
import logging

from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication

logger = logging.getLogger("gastos.suplantacion")


class JWTConSuplantacion(JWTAuthentication):
    """JWT normal + tokens de suplantación (módulo 79): solo lectura y cada petición queda en el log.

    Va en la AUTENTICACIÓN y no en un permiso: casi todas las vistas definen sus propios
    `permission_classes`, y un permiso por defecto se perdería en ellas; la autenticación es común.
    """

    def authenticate(self, request):
        resultado = super().authenticate(request)
        if resultado is None:
            return None
        usuario, token = resultado
        if suplantador := token.get("suplantado_por"):
            logger.info(
                "Suplantación: personal %s como usuario %s → %s %s",
                suplantador,
                usuario.pk,
                request.method,
                request.path,
                extra={"suplantador": suplantador, "usuario_id": usuario.pk},
            )
            if request.method not in SAFE_METHODS:
                raise PermissionDenied("Sesión de suplantación: solo lectura.")
        return usuario, token


class EsquemaJWTConSuplantacion(SimpleJWTScheme):
    """drf-spectacular reconoce JWTAuthentication, pero no a sus subclases: se le dice que es el mismo esquema."""

    target_class = JWTConSuplantacion
```

**Riesgos y cómo se limitan aquí:**

| Riesgo | Límite |
|---|---|
| Que el personal **haga** cosas en nombre del usuario | Solo lectura en la *authentication*, común a todas las *views*. Un *permission* por defecto no serviría: casi todas definen sus `permission_classes` |
| Token robado o reutilizado | 5 minutos y **sin *refresh***; cada *request* queda en el *log* con quién suplanta |
| Uso caprichoso ("a ver qué gasta mi cuñado") | Motivo obligatorio en la auditoría y un *permission* propio (`suplantar_usuario`) que **no está en ningún *group***: se da a mano |
| Escalada: suplantar a otro miembro del personal o a un superusuario | Prohibido: solo usuarios normales y activos |
| Qué puede **leer** | Todo lo que vería el usuario, **archivos incluidos**: las URL firmadas de los tickets (`GET …/tickets/{id}/archivo/`) y los PDF de los informes. "Solo lectura" significa "solo métodos seguros" (`SAFE_METHODS`): protege mientras ningún `GET` tenga efectos, y eso hay que vigilarlo (un test que recorra las rutas del *router* comprobando que ningún `GET` escribe). Cada petición va al *log* (`gastos.suplantacion`), no a la auditoría del *backoffice*: una mejora es guardar en `RegistroAuditoria` un registro por sesión con el número de peticiones |
| Privacidad / RGPD | Avisar en la política de privacidad; una mejora es notificar al usuario ("el soporte vio tu cuenta el …") o pedirle permiso antes |
| Un token que sigue vivo tras revocar el *permission* | 5 minutos como máximo. Para cortarlo antes: lista negra (*denylist*) por `jti`, que ya se guarda en la auditoría |

Que el *frontend* use el token (abrir una pestaña "viendo como Ana", con un aviso visible) se deja fuera. Para eso falta otro detalle: el *ticket* del WebSocket es un `POST`, así que en modo suplantación no hay *real-time*.

> ⚠️ drf-spectacular reconoce `JWTAuthentication`, pero no a sus subclases. Sin `EsquemaJWTConSuplantacion` (al final del archivo de arriba), el *schema* pierde la seguridad `jwtAuth` y `--fail-on-warn` rompe el CI.

Además, para que funcione:

- El *permission* propio en `Usuario.Meta`: `permissions = [("suplantar_usuario", "Puede ver la app como otro usuario (solo lectura, 5 min)")]`, y su *migration* (`makemigrations usuarios`).
- `SUPLANTAR = "suplantar"` en `RegistroAuditoria.Accion` (`core/models.py`), con su *migration*.
- `SUPLANTACION = timedelta(minutes=5)` arriba de `backoffice/api/views.py`, y en `UsuarioSoporteViewSet.permisos_por_accion`, `"suplantar": ["usuarios.view_usuario", "usuarios.suplantar_usuario"]`.
- `SuplantarSerializer` (`motivo`, de 10 a 300 caracteres) y `TokenSuplantacionSerializer` (`access`, `caduca_en`).
- `"core.autenticacion.JWTConSuplantacion"` en lugar de `JWTAuthentication` en `DEFAULT_AUTHENTICATION_CLASSES`.

**4. Grupo "Administración". Una entrada más en `GRUPOS` (`core/grupos.py`). `crear_grupos` la aplica en el siguiente `migrate` gracias a `post_migrate`:

```python
    # Módulo 79: lo que antes exigía un superusuario. Sin tickets ni movimientos: no es soporte.
    "Administración": {
        "usuarios.usuario": ["view", "change"],
        "django_celery_beat.periodictask": ["view", "change"],
        "core.registroauditoria": ["view"],
    },
```

El test comprueba los dos sentidos. Administración activa y desactiva usuarios y pausa *periodic tasks*, y Soporte no puede. Administración **no** ve tickets ni reprocesa, y nadie es superusuario. Se puede pertenecer a los dos *groups*.

Tests (`backoffice/tests/test_ejercicios.py`):

```python
# backoffice/tests/test_ejercicios.py
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django_celery_beat.models import CrontabSchedule, PeriodicTask
from rest_framework_simplejwt.tokens import AccessToken

from backoffice import salud
from conftest import CuentaFactory, HogarFactory, MembresiaFactory, MovimientoFactory, UsuarioFactory
from core.models import RegistroAuditoria
from finanzas.models import Comercio, Movimiento
from tickets.models import Ticket

from .test_backoffice import URL, ticket

pytestmark = pytest.mark.django_db


def personal(cliente, *grupos, permisos=()):
    u = UsuarioFactory(is_staff=True)
    for g in grupos:
        u.groups.add(Group.objects.get(name=g))
    for p in permisos:
        app, codigo = p.split(".")
        u.user_permissions.add(Permission.objects.get(content_type__app_label=app, codename=codigo))
    c = cliente(u)
    c.usuario = u
    return c


# ── 1. Salud de las colas ──
def test_resumen_con_la_salud_de_celery(cliente, monkeypatch):
    llamadas = []

    def falso(timeout=1.0):
        llamadas.append(1)
        return {"workers": 2, "colas": [{"nombre": "ocr", "workers": 1, "pendientes": 7}], "error": ""}

    monkeypatch.setattr(salud, "calcular", falso)
    cache.delete(salud.CLAVE)
    c = personal(cliente, "Soporte")
    for _ in range(3):
        r = c.get(URL + "resumen/")
    assert r.data["celery"]["workers"] == 2 and r.data["celery"]["colas"][0]["pendientes"] == 7
    assert len(llamadas) == 1  # cacheado 30 s: tres visitas, una pregunta al broker


def test_broker_caido_no_tumba_el_resumen(monkeypatch):
    from config.celery import app

    # Cambiar app.conf.broker_url aquí no sirve: la app ya está configurada y seguiría usando el broker
    # real (el test pasaría solo con RabbitMQ parado). Se le da la URL a la conexión que abre calcular().
    original = app.connection_for_write
    cerrado = "amqp://nadie:nada@127.0.0.1:1//"  # puerto cerrado
    monkeypatch.setattr(app, "connection_for_write", lambda: original(url=cerrado))
    datos = salud.calcular(timeout=0.5)
    assert datos == {"workers": 0, "colas": [], "error": "No se puede contactar con el broker."}


# ── 2. Fusionar comercios ──
@pytest.fixture
def duplicados(db):
    hogar = HogarFactory()
    cuenta = CuentaFactory(hogar=hogar)
    bueno = Comercio.objects.create(hogar=hogar, nombre="Mercadona")
    malos = [
        Comercio.objects.create(hogar=hogar, nombre="MERCADONA S.A. VALENCIA", nif="A46103834"),
        Comercio.objects.create(hogar=hogar, nombre="Mercadona Online", categoria_sugerida="Supermercado"),
    ]
    for c in [bueno, *malos]:
        MovimientoFactory(cuenta=cuenta, comercio=c, fecha=date(2026, 10, 3), importe=Decimal("-10"))
    return hogar, bueno, malos


def test_fusionar_reasigna_borra_y_audita(cliente, duplicados, django_capture_on_commit_callbacks):
    hogar, bueno, malos = duplicados
    c = personal(cliente, "Soporte")
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(URL + "comercios/fusionar/", {"origen": [m.pk for m in malos], "destino": bueno.pk})
    assert r.status_code == 200, r.data
    assert r.data == {"reasignados": 2, "borrados": 2}
    assert set(Movimiento.objects.values_list("comercio_id", flat=True)) == {bueno.pk}
    assert not Comercio.objects.filter(pk__in=[m.pk for m in malos]).exists()
    bueno.refresh_from_db()
    assert (bueno.nif, bueno.categoria_sugerida) == ("A46103834", "Supermercado")  # se conserva lo útil
    borrados = RegistroAuditoria.objects.filter(accion="borrar", usuario=c.usuario)
    assert {b.representacion for b in borrados} == {"MERCADONA S.A. VALENCIA", "Mercadona Online"}
    assert RegistroAuditoria.objects.get(accion="modificar", object_id=str(bueno.pk)).cambios["nif"] == [
        "",
        "A46103834",
    ]
    assert c.get(URL + "comercios/", {"search": "mercadona"}).data["results"][0]["num_movimientos"] == 3


def test_fusionar_es_todo_o_nada(cliente, duplicados):
    _, bueno, malos = duplicados
    c = personal(cliente, "Soporte")
    r = c.post(URL + "comercios/fusionar/", {"origen": [malos[0].pk, 999999], "destino": bueno.pk})
    assert r.status_code == 400
    assert Comercio.objects.count() == 3 and Movimiento.objects.filter(comercio=malos[0]).exists()
    r = c.post(URL + "comercios/fusionar/", {"origen": [bueno.pk], "destino": bueno.pk})
    assert r.status_code == 400


def test_no_se_fusionan_comercios_de_hogares_distintos(cliente, duplicados):
    """Cada hogar tiene sus comercios (módulo 72, §9): el Mercadona de otro hogar no es un duplicado del nuestro."""
    _, bueno, _ = duplicados
    suyo = Comercio.objects.create(hogar=HogarFactory(), nombre="Mercadona")
    r = personal(cliente, "Soporte").post(URL + "comercios/fusionar/", {"origen": [suyo.pk], "destino": bueno.pk})
    assert r.status_code == 400 and "mismo hogar" in str(r.data)
    assert Comercio.objects.filter(pk=suyo.pk).exists()


def test_fusionar_requiere_permisos(cliente, duplicados):
    _, bueno, malos = duplicados
    c = personal(cliente, "Administración")  # ve usuarios y tareas, no comercios
    assert c.post(URL + "comercios/fusionar/", {"origen": [malos[0].pk], "destino": bueno.pk}).status_code == 403


# ── 3. Suplantar ──
@pytest.fixture
def victima(db):
    u = UsuarioFactory()
    m = MembresiaFactory(usuario=u, rol="admin")
    return u, m.hogar


def test_suplantar_solo_lectura_auditado(cliente, api, victima):
    usuario, hogar = victima
    c = personal(cliente, "Soporte", permisos=["usuarios.suplantar_usuario"])
    r = c.post(f"{URL}usuarios/{usuario.pk}/suplantar/", {"motivo": "No ve sus movimientos de octubre"})
    assert r.status_code == 201 and r.data["caduca_en"] == 300
    token = AccessToken(r.data["access"])
    assert token["user_id"] == str(usuario.pk) and token["suplantado_por"] == c.usuario.pk
    assert token["exp"] - token["iat"] == 300

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    assert api.get(f"/api/v1/hogares/{hogar.pk}/movimientos/").status_code == 200  # ve lo que ve el usuario
    r = api.post(f"/api/v1/hogares/{hogar.pk}/cuentas/", {"nombre": "Nueva"})
    assert r.status_code == 403 and "solo lectura" in str(r.data)
    assert api.delete(f"/api/v1/hogares/{hogar.pk}/").status_code == 403

    registro = RegistroAuditoria.objects.get(accion="suplantar")
    assert registro.usuario == c.usuario and registro.object_id == str(usuario.pk)
    assert registro.cambios["motivo"] == "No ve sus movimientos de octubre"


def test_suplantar_cada_peticion_queda_en_el_log(cliente, api, victima, caplog):
    usuario, hogar = victima
    c = personal(cliente, permisos=["usuarios.view_usuario", "usuarios.suplantar_usuario"])
    acceso = c.post(f"{URL}usuarios/{usuario.pk}/suplantar/", {"motivo": "Revisar un error de importación"})
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {acceso.data['access']}")
    with caplog.at_level("INFO", logger="gastos.suplantacion"):
        api.get(f"/api/v1/hogares/{hogar.pk}/dashboard/")
    assert (
        f"personal {c.usuario.pk} como usuario {usuario.pk} → GET /api/v1/hogares/{hogar.pk}/dashboard/" in caplog.text
    )


def test_suplantar_limites(cliente, victima):
    usuario, _ = victima
    sin_permiso = personal(cliente, "Soporte", "Administración")
    assert sin_permiso.post(f"{URL}usuarios/{usuario.pk}/suplantar/", {"motivo": "x" * 20}).status_code == 403
    c = personal(cliente, "Soporte", permisos=["usuarios.suplantar_usuario"])
    assert c.post(f"{URL}usuarios/{usuario.pk}/suplantar/", {"motivo": "corto"}).status_code == 400
    otro_personal = UsuarioFactory(is_staff=True)
    r = c.post(f"{URL}usuarios/{otro_personal.pk}/suplantar/", {"motivo": "Quiero ver su panel"})
    assert r.status_code == 400  # nunca a personal: sería escalar privilegios
    assert c.post(f"{URL}usuarios/{c.usuario.pk}/suplantar/", {"motivo": "A mí mismo, por probar"}).status_code == 400


# ── 4. Grupo Administración ──
def test_grupo_administracion(cliente):
    admin = personal(cliente, "Administración")
    soporte = personal(cliente, "Soporte")
    u = UsuarioFactory()
    tarea = PeriodicTask.objects.create(
        name="prueba", task="core.tasks.limpiar_resultados_de_tareas", crontab=CrontabSchedule.objects.create()
    )

    assert admin.patch(f"{URL}usuarios/{u.pk}/", {"is_active": False}).status_code == 200
    assert soporte.patch(f"{URL}usuarios/{u.pk}/", {"is_active": True}).status_code == 403
    assert admin.patch(f"{URL}tareas/{tarea.pk}/", {"enabled": False}).status_code == 200
    assert soporte.patch(f"{URL}tareas/{tarea.pk}/", {"enabled": True}).status_code == 403
    assert admin.get(URL + "auditoria/").status_code == 200
    # Administración no es soporte: ni tickets ni reprocesar
    t = ticket(huella="z", estado=Ticket.Estado.ERROR)
    assert admin.get(URL + "tickets/").status_code == 403
    assert admin.post(URL + "tickets/reprocesar/", {"ids": [t.pk]}).status_code == 403
    assert not admin.usuario.is_superuser
```

```console
$ uv run pytest backoffice
todos en verde, 0 failed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Cuándo usarías el admin de Django y cuándo construirías un *backoffice* propio?
2. ¿Por qué responder 404 y no 403 a un usuario que no es personal?
3. ¿Qué significa que un sistema de *permissions* "cierre por defecto" (*deny by default*)? ¿Cómo lo consigues en DRF?
4. ¿Por qué no se pueden crear *groups* con *permissions* en una *data migration* en una base de datos nueva?
5. ¿Cómo se consigue que desactivar a un usuario corte su acceso aunque tenga un JWT válido?
