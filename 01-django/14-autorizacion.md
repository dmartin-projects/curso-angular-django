# 14 · *Authorization*: *permissions*, *groups* y *object-level permissions*

> **Objetivo:** controlar qué puede hacer cada usuario: *permissions* automáticos y propios (*custom permissions*), *groups* (roles), comprobación en FBV y CBV, gestión de *permissions* desde código y ***object-level permissions*** con un *backend* propio.
>
> **Documentación oficial:** [Permissions and authorization](https://docs.djangoproject.com/en/6.1/topics/auth/default/#permissions-and-authorization) · [Custom permissions](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#custom-permissions) · [Handling authorization in custom backends](https://docs.djangoproject.com/en/6.1/topics/auth/customizing/#handling-authorization-in-custom-backends)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 12: el resto de este módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La biblioteca tiene tres tipos de persona: **socios** (ven y renuevan **sus** préstamos), **bibliotecarios** (gestionan todos los préstamos) y **responsables** (además, condonan multas y ven estadísticas). Sabes quién es cada uno (módulo 12). Ahora hay que decidir **qué puede hacer**. Lo que sale sin pensar:

```python
if request.user.email in ["marta@biblio.es", "jorge@biblio.es"]:   # ¿y cuando llegue Lucía?
    ...
if request.user.is_staff:                                           # ¿staff = bibliotecario = responsable?
    ...
```

1. **Las reglas están repartidas en `if`s.** Cuando entra una bibliotecaria nueva, hay que tocar código y desplegar.
2. **No hay roles.** Dar a Lucía lo mismo que a Marta es copiar permiso a permiso, y olvidarse de uno.
3. **"Sus préstamos" no es un permiso de *model*.** "Puede renovar préstamos" vale para el bibliotecario, pero el socio solo puede renovar **los suyos**: depende del objeto.
4. **Ocultar el botón no protege.** El *frontend* esconde "Renovar", pero cualquiera puede hacer el `POST` a mano.
5. **El id de la URL no es un permiso.** Si la *view* de detalle busca por id, Ana cambia `/prestamos/41/` por `/prestamos/42/` y ve el préstamo de Luis: un **IDOR** (*Insecure Direct Object Reference*).

Django resuelve las tres primeras con ***permissions*** (los automáticos de cada *model* y los tuyos), ***groups*** (roles) y ***object-level permissions*** (un *backend* que mira el objeto). La cuarta se resuelve comprobando el *permission* en la *view* del *backend*, no solo en el *frontend* (§4). La quinta no la resuelve ningún *permission*: se resuelve **filtrando en `get_queryset()`** (§7).

### La idea en una imagen: dos preguntas distintas

![has_perm global frente a has_perm por objeto, con resultados reales](img/14-has-perm.svg)

- Cada *model* tiene cuatro *permissions* automáticos (`add_`, `change_`, `delete_`, `view_`). Los tuyos (`renovar_prestamo`) van en `Meta.permissions`. Se nombran `"app_label.codename"`.
- Un ***group*** es un rol: un conjunto de *permissions*. Asignas el usuario al *group*, no los *permissions* uno a uno. Los *groups* se crean con una *data migration* (o en `post_migrate`) para que existan en todos los entornos.
- **`has_perm(perm)`** pregunta "¿puede hacer esto con **cualquier** objeto del *model*?". Lo responde `ModelBackend` mirando el usuario y sus *groups*.
- **`has_perm(perm, obj)`** pregunta "¿puede hacerlo con **este** objeto?". `ModelBackend` la ignora (siempre `False`): la responde **tu *backend*** de *object-level permissions*. Django pregunta a todos los *backends* y **basta con que uno diga `True`**.

Piénsalo como **las tarjetas de un edificio de oficinas**: la tarjeta de tu departamento (el *group*) abre todas las salas de reuniones de tu planta (*permission* global). La llave de **tu** despacho abre solo ese (*permission* por objeto). Y el directorio de la entrada no debería listar los despachos de los demás con lo que hay dentro (filtrar en `get_queryset()`).

| | *Permission* global | *Object-level permission* | Filtrar en `get_queryset()` |
|---|---|---|---|
| Pregunta | ¿Puede renovar préstamos? | ¿Puede renovar **este** préstamo? | ¿Qué préstamos **existen** para él? |
| Código | `user.has_perm("prestamos.renovar_prestamo")` | `user.has_perm("prestamos.renovar_prestamo", prestamo)` | `Prestamo.objects.filter(socio=request.user)` |
| Lo responde | `ModelBackend` (usuario + *groups*) | Tu *backend* (o django-rules / django-guardian) | Tu *view* |
| Protege | Acciones por rol | Acciones sobre lo propio | Listados y detalles (IDOR) |

La tercera columna es la que más se olvida, y la que causa más fugas de datos:

![Buscar por id frente a filtrar primero por usuario](img/14-idor.svg)

### Pruébalo: *groups*, *backend* por objeto y un 404

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/14-permisos/` (la crea el primer comando), fuera de la biblioteca. Crea ahí `permisos.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/14-permisos && cd ~/cursos/labs/14-permisos
# crea permisos.py con el código de abajo
uv run --with "django==6.1.*" python permisos.py
```

```python
# permisos.py — Django en un solo archivo, SQLite en memoria
import django
from django.apps import AppConfig
from django.conf import settings

class Biblio(AppConfig):
    name, label = "__main__", "prestamos"
    def import_models(self):                        # este archivo hace de models.py
        super().import_models()
        self.models_module = __import__(__name__)

settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
                   INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "__main__.Biblio"],
                   AUTHENTICATION_BACKENDS=["django.contrib.auth.backends.ModelBackend",    # por model (grupos)
                                            "__main__.PrestamoPermisosBackend"])            # por objeto
django.setup()
from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.db import models
from django.http import Http404
from django.shortcuts import get_object_or_404

class Prestamo(models.Model):
    socio = models.ForeignKey(User, on_delete=models.CASCADE)
    class Meta:
        permissions = [("renovar_prestamo", "Puede renovar préstamos")]   # permiso propio

class PrestamoPermisosBackend:                      # no autentica: solo responde has_perm(perm, obj)
    def authenticate(self, request, **kwargs):
        return None
    def has_perm(self, user, perm, obj=None):
        return isinstance(obj, Prestamo) and perm == "prestamos.renovar_prestamo" and obj.socio_id == user.pk

call_command("migrate", run_syncdb=True, verbosity=0)          # crea tablas y los permisos
bibliotecarios = Group.objects.create(name="bibliotecarios")
bibliotecarios.permissions.add(Permission.objects.get(codename="renovar_prestamo"))
ana, luis, biblio = (User.objects.create_user(n) for n in ("ana", "luis", "biblio"))
biblio.groups.add(bibliotecarios)
de_ana, de_luis = Prestamo.objects.create(socio=ana), Prestamo.objects.create(socio=luis)

print("permisos de Prestamo:", sorted(Permission.objects.filter(content_type__model="prestamo").values_list("codename", flat=True)))
print("biblio, global:      ", biblio.has_perm("prestamos.renovar_prestamo"))
print("ana, global:         ", ana.has_perm("prestamos.renovar_prestamo"))
print("ana, el suyo:        ", ana.has_perm("prestamos.renovar_prestamo", de_ana))
print("ana, el de luis:     ", ana.has_perm("prestamos.renovar_prestamo", de_luis))
try:                                                # lo que hace una view con get_queryset() filtrado
    get_object_or_404(Prestamo.objects.filter(socio=ana), pk=de_luis.pk)
except Http404 as e:
    print("ana pide el de luis: ", type(e).__name__, e)
```

```text
permisos de Prestamo: ['add_prestamo', 'change_prestamo', 'delete_prestamo', 'renovar_prestamo', 'view_prestamo']
biblio, global:       True
ana, global:          False
ana, el suyo:         True
ana, el de luis:      False
ana pide el de luis:  Http404 No Prestamo matches the given query.
```

Lo que tienes que ver:

- **`migrate` creó cinco *permissions***: los cuatro automáticos y el de `Meta.permissions`. Biblio lo tiene por su *group*; Ana, no.
- **Ana puede renovar el suyo, pero no tiene el permiso global**: lo decide `PrestamoPermisosBackend` mirando `obj.socio_id`.
- Juega con ello: quita `"__main__.PrestamoPermisosBackend"` de `AUTHENTICATION_BACKENDS`. "ana, el suyo" pasa a `False`: `ModelBackend` no sabe nada de objetos. Y prueba `biblio.has_perm("prestamos.renovar_prestamo", de_luis)`: también `False`, porque es la otra pregunta.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Permissions* automáticos y `Meta.permissions` | Nombrar cada acción ("renovar", "condonar") | `if`s con emails o `is_staff` repartidos por el código |
| *Groups* creados en una *data migration* | Roles iguales en todos los entornos | Roles creados a mano en producción que nadie sabe reproducir |
| `@permission_required` / `PermissionRequiredMixin` | Comprobar el *permission* antes de ejecutar la *view* | Cualquiera autenticado ejecuta la acción |
| `raise_exception=True` | En una API, 403 en vez de redirigir a un *login* HTML | Una redirección 302 que el *frontend* no entiende |
| `LoginRequiredMiddleware` (+ `@login_not_required`) | Todo protegido por defecto (Django 5.1+); lo público, marcado a propósito | La *view* nueva que olvidaste proteger queda abierta |
| *Backend* de *object-level permissions* | "Solo lo suyo" con `has_perm(perm, obj)` | `has_perm(perm, obj)` es siempre `False` |
| Filtrar en `get_queryset()` | Listados y detalles solo con lo propio (404 para lo ajeno) | IDOR: cambiar el id en la URL enseña datos de otros |
| Comprobar en el *backend*, no solo en el *frontend* | La regla se cumple aunque llamen a la API a mano | Botones ocultos que no protegen nada |

### Dónde lo verás en Gastos

- **`hogares/permissions.py`** (módulo 71): `HogarDesdeUrlMixin` resuelve la membresía del usuario en el hogar de la URL y responde **404** si no pertenece (ni revela que existe); `RolEnHogar` exige un rol mínimo (lector, miembro, admin) según el método HTTP. Es *object-level permission* hecho a medida: el "objeto" es el hogar.
- **`finanzas/api/views.py`** (módulo 73): el `get_queryset()` base filtra `self.modelo.objects.filter(hogar=self.hogar)`: la defensa contra IDOR de esta sección, en todas las *views* del hogar a la vez.
- **`DEFAULT_PERMISSION_CLASSES = [IsAuthenticated]`** (módulo 71): Gastos es una API de DRF, así que su "cerrado por defecto" es ese y no `LoginRequiredMiddleware`. Las pocas *views* de Django que tiene son públicas por protocolo (los *health checks* y, desde el módulo 90, los *endpoints* de OAuth: `token`, `revoke_token`, el descubrimiento, las claves públicas), y con el *middleware* solo se llenarían de `@login_not_required`.
- **`backoffice/permisos.py`** y **`core/grupos.py`** (módulo 79): el personal de soporte usa los *permissions* automáticos de Django (`view_ticket`, `change_ticket`…) agrupados en un *group* "Soporte" definido en código, y `PermisosPorAccion` comprueba `request.user.has_perms(...)` por acción.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Un socio ve todos los préstamos en <code>/prestamos/</code>. La <i>view</i> filtra con "si tiene <code>view_prestamo</code>, ve todo". ¿Dónde está el error?</summary>

En haberle dado `view_prestamo` al *group* de socios. Un *permission* global significa "sobre **todos** los objetos del *model*". Lo que un socio puede ver de lo suyo va por objeto (o por el filtro de `get_queryset()`), no con el *permission* global (el aviso de la solución del ejercicio, §3).
</details>

<details>
<summary>2. El detalle de un préstamo ajeno, ¿debe devolver 403 o 404?</summary>

404. Con 403 confirmas que ese préstamo existe (y, probando ids, cuántos hay). Si el `get_queryset()` filtra por usuario, el 404 sale solo: para él, ese objeto no existe.
</details>

<details>
<summary>3. Entrevista: "¿Cómo implementarías permisos por objeto en Django?"</summary>

Con un *authentication backend* que solo implemente `has_perm(user, perm, obj)` (y `authenticate()` devolviendo `None`), añadido a `AUTHENTICATION_BACKENDS`; o con una librería: **django-rules** (reglas como funciones, sin tablas) o **django-guardian** (permisos por objeto guardados en tablas). Y, aparte, filtrar siempre los *QuerySets* por usuario.
</details>

<details>
<summary>4. Le quitas a Marta el <i>group</i> "bibliotecarios" desde el admin, pero en la misma <i>request</i> <code>marta.has_perm(...)</code> sigue diciendo <code>True</code>. ¿Por qué?</summary>

Los *permissions* se guardan en una *cache* dentro del objeto usuario la primera vez que se consultan. Vuelve a cargar el usuario (`get_user_model().objects.get(pk=...)`) para verlos actualizados. En la siguiente *request* ya se cargan de nuevo.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: *permissions* automáticos (§1) y propios (§2), *groups* y su *data migration* (§3), comprobar en las *views* (§4), el admin (§5), *object-level permissions* (§6) y filtrar en `get_queryset()` (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. *Permissions* automáticos

Por cada *model*, Django crea (al hacer `migrate`) cuatro *permissions*:

| Codename | Significado |
|---|---|
| `add_libro` | Crear |
| `change_libro` | Editar |
| `delete_libro` | Borrar |
| `view_libro` | Ver |

Se identifican como `"<app_label>.<codename>"`: `"catalogo.change_libro"`.

```python
usuario.has_perm("catalogo.change_libro")
usuario.has_perms(["catalogo.add_libro", "catalogo.change_libro"])
usuario.has_module_perms("catalogo")        # ¿algún permiso en la app?
usuario.get_all_permissions()               # set de strings
```

- **Un *superuser* tiene todos los *permissions*** (`has_perm` siempre devuelve `True` si está activo).
- Un usuario inactivo no tiene ninguno.
- Los *permissions* se **guardan en una *cache* del objeto usuario** durante la *request*: si se los cambias, vuelve a cargarlo (`get_user_model().objects.get(pk=...)`) para verlos.

## 2. *Custom permissions*

Para acciones que no son CRUD:

```python
class Prestamo(ModeloConFechas):
    ...
    class Meta:
        permissions = [
            ("renovar_prestamo", "Puede renovar préstamos"),
            ("condonar_multa", "Puede condonar multas"),
            ("ver_estadisticas", "Puede ver estadísticas de préstamos"),
        ]
```

Tras `makemigrations` + `migrate` existen como `"prestamos.renovar_prestamo"`.

## 3. *Groups* = roles

Un ***group*** es un conjunto de *permissions*. Asignas usuarios a *groups* en vez de *permissions* sueltos a cada usuario:

| *Group* | *Permissions* |
|---|---|
| `socios` | `view_libro`. Sus préstamos los ven por **objeto** (sección 6), no con `view_prestamo`: ese *permission* global significa "ver **todos** los préstamos" |
| `bibliotecarios` | `add/change/view_libro`, `add/change_ejemplar`, `add/change/view_prestamo` (**`view_prestamo` = ve todos los préstamos**, sección 7) y `renovar_prestamo`. Ningún `delete_`: dar de baja no es borrar |
| `responsables` | Lo de bibliotecarios + `condonar_multa`, `ver_estadisticas` |

### Crear los *groups* con una *data migration*

Los *groups* son parte de la configuración del sistema: deben existir en todos los entornos. Lo correcto es una ***data migration***:

```python
from django.db import migrations

ROLES = {
    "socios": ["catalogo.view_libro"],  # sus préstamos los ve por objeto (sección 6), no todos
    "bibliotecarios": [
        "catalogo.add_libro", "catalogo.change_libro", "catalogo.view_libro",
        "catalogo.add_ejemplar", "catalogo.change_ejemplar",
        "prestamos.add_prestamo", "prestamos.change_prestamo", "prestamos.view_prestamo",
        "prestamos.renovar_prestamo",
    ],
    "responsables": ["prestamos.condonar_multa", "prestamos.ver_estadisticas"],
}


def crear_roles(apps, schema_editor):
    from django.contrib.auth.management import create_permissions

    # Los permisos se crean en una signal post_migrate: forzamos su creación aquí (abajo, por qué)
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for nombre, perms in ROLES.items():
        grupo, _ = Group.objects.get_or_create(name=nombre)
        for perm in perms:
            app_label, codename = perm.split(".")
            grupo.permissions.add(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )
    # Los responsables heredan los permisos de bibliotecarios
    Group.objects.get(name="responsables").permissions.add(
        *Group.objects.get(name="bibliotecarios").permissions.all()
    )


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("catalogo", "0008_autor_nombre_trgm"),  # la última de cada app (las tuyas pueden llamarse distinto)
        ("prestamos", "0006_permisos_propios"),
        ("usuarios", "0001_initial"),
    ]
    operations = [migrations.RunPython(crear_roles, migrations.RunPython.noop)]
```

Las tres líneas de `models_module` tienen su motivo. Django crea los *permissions* al **terminar** `migrate` (en el *signal* `post_migrate`). En una base de datos nueva (los tests, un entorno recién creado), cuando se ejecuta esta *migration* todavía no existen, y `Permission.objects.get(...)` fallaría con `DoesNotExist`. `create_permissions()` los crea ya, pero se salta las *apps* sin módulo de *models*; y dentro de una *migration* las *apps* son versiones históricas con `models_module = None`. Por eso se pone a `True` un momento y se deja como estaba.

> Ponla en la *app* que quieras (aquí, `usuarios`), pero declara en `dependencies` la última *migration* de **cada *app* cuyos *permissions* uses**: así Django la ejecuta cuando ya existen esos *models*.

### Asignar desde código

```python
from django.contrib.auth.models import Group, Permission

usuario.groups.add(Group.objects.get(name="bibliotecarios"))

perm = Permission.objects.get(codename="condonar_multa", content_type__app_label="prestamos")
usuario.user_permissions.add(perm)

perm.user_perm_str        # 'prestamos.condonar_multa'  (Django 6.1)
```

---

## 4. Comprobar *permissions* en las *views*

### FBV

```python
from django.contrib.auth.decorators import login_required, permission_required

@login_required
@permission_required("prestamos.renovar_prestamo", raise_exception=True)   # 403 en vez de redirigir
def renovar(request, pk):
    ...
```

### CBV

```python
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin

class EstadisticasView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    permission_required = "prestamos.ver_estadisticas"
    raise_exception = True

class LibroEditar(PermissionRequiredMixin, UpdateView):
    permission_required = ("catalogo.change_libro", "catalogo.view_libro")   # todos
```

*Permissions* dinámicos:

```python
class PrestamoAccion(PermissionRequiredMixin, View):
    def get_permission_required(self):
        if self.request.method == "DELETE":
            return ("prestamos.delete_prestamo",)
        return ("prestamos.change_prestamo",)
```

### Desde Django 5.1: `LoginRequiredMiddleware`, cerrado por defecto

Con *decorators* y *mixins*, cada *view* nueva nace **abierta** hasta que alguien se acuerda de protegerla. `LoginRequiredMiddleware` le da la vuelta: **toda *view* exige sesión salvo las que marques** con `@login_not_required`. Es lo que se llama *secure by default*: olvidarse de algo deja una *view* cerrada (y alguien se queja), no abierta (y nadie se entera).

Un *middleware* es una capa por la que pasan todas las *requests* antes de llegar a la *view* (el módulo 16 lo explica entero); aquí solo se sobrescribe el método que decide qué responder a quien no tiene sesión. En la biblioteca no usamos el de Django tal cual, sino una subclase de cinco líneas. Sin sesión, el de Django **redirige** al *login* (302), y eso vale para un navegador, pero nuestras *views* de Django responden JSON: un `fetch` o Angular recibirían una página HTML. Así que, a quien no pide HTML, 401 en JSON. El JSON lo arma una función pequeña de `core/views.py`, que el módulo 38 ampliará para que todos los errores de la API tengan el mismo formato:

```python
# core/views.py (añade)
from django.http import JsonResponse


def _problema_json(status, tipo, titulo):
    return JsonResponse({"type": tipo, "title": titulo, "status": status}, status=status)
```

Un anónimo que pide, sin `Accept: text/html`, una *view* que exige sesión recibe `401` con `{"type": "sin_sesion", "title": "Inicia sesión para continuar.", "status": 401}`. El *middleware*:

```python
# core/login_requerido.py
from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.utils.translation import gettext as _

from core.views import _problema_json


class LoginRequeridoMiddleware(LoginRequiredMiddleware):
    def handle_no_permission(self, request, view_func):
        # Un navegador que navega pide HTML: a él, al formulario de login
        if "text/html" in request.headers.get("Accept", ""):
            return super().handle_no_permission(request, view_func)
        return _problema_json(401, "sin_sesion", _("Inicia sesión para continuar."))
```

```python
# config/settings/base.py
MIDDLEWARE = [
    ...,
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.login_requerido.LoginRequeridoMiddleware",  # después de Auth: necesita request.user
    ...,
]
```

Va en su propio archivo, `core/login_requerido.py`, y no en el `core/middleware.py` que nacerá en el módulo 16: es un problema de orden de importación con el *logging*, que se explica en el módulo 30.

Las públicas se marcan una a una, y cada marca es una decisión que se ve en el código:

```python
from django.contrib.auth.decorators import login_not_required
from django.utils.decorators import method_decorator


@login_not_required  # el catálogo de una biblioteca es público
@require_GET
def lista_libros(request): ...


@method_decorator(login_not_required, name="dispatch")  # en una CBV, sobre dispatch
class LibroListJSON(JSONResponseMixin, FiltrosLibroMixin, BaseListView): ...
```

En la biblioteca son públicas: el catálogo (lista, detalle, autores, búsquedas, exportar a CSV), los *health checks* (los llama el orquestador, sin sesión), cuando lleguen, el informe de CSP (*Content Security Policy*, módulo 29, lo envía el navegador) y la renovación con enlace firmado (el *token* del enlace es la autorización). Las vistas de `django.contrib.auth` (*login*, recuperar contraseña) ya vienen marcadas por Django.

Tres cosas que conviene saber:

- **401 frente a 403.** Con el *middleware*, quien no tiene sesión recibe 401 antes de llegar a la *view*; el 403 queda para quien sí tiene sesión pero no el *permission*. Los dos casos distintos, con dos códigos distintos.
- **Las *views* de DRF no pasan por él.** DRF (3.16+) marca sus `APIView` y `ViewSet` con `login_required = False`, porque autentica (JWT, en la Parte 02) **dentro** de la *view*, después del *middleware*. En la API, lo equivalente a "cerrado por defecto" es `DEFAULT_PERMISSION_CLASSES = ["rest_framework.permissions.IsAuthenticated"]` (módulo 32).
- **Los *decorators* no sobran del todo.** `@login_required` en una *view* que ya está detrás del *middleware* no cambia nada, pero `@permission_required` sí: el *middleware* solo pregunta "¿quién eres?", nunca "¿puedes?".

### En *templates*

```html
{% if perms.prestamos.renovar_prestamo %}<button>Renovar</button>{% endif %}
```

En una SPA, el *frontend* **oculta** botones según los *permissions* que le envíe la API, pero **la comprobación real siempre está en el *backend***.

---

## 5. Limitar el acceso en el admin

El admin respeta los *permissions* automáticamente (un usuario con solo `view_libro` ve los libros pero no puede editarlos). Puedes afinar con métodos del `ModelAdmin` (módulo 18):

```python
class PrestamoAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False                     # los préstamos no se borran nunca (ni el superusuario)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.has_perm("prestamos.ver_estadisticas"):
            return qs
        # imagina una biblioteca con varias sedes (Ejemplar.sede y Usuario.sede, que la nuestra no tiene)
        return qs.filter(ejemplar__sede=request.user.sede)
```

---

## 6. *Object-level permissions*

Los *permissions* de Django son **por *model***: "puede editar libros" (todos). Muchas aplicaciones necesitan ***object-level permissions*** (permisos por objeto): "puede editar **este** préstamo porque es el suyo", "puede ver los gastos de **este** hogar porque es miembro".

La API ya está preparada: `has_perm(perm, obj)`. El `ModelBackend` por defecto **ignora `obj`** (devuelve `False` si pasas un objeto). Para implementarlos, escribes un *backend*:

```python
# prestamos/backends.py
class PrestamoPermisosBackend:
    """Permisos por objeto sobre préstamos. No autentica: solo autoriza."""

    def authenticate(self, request, **kwargs):
        return None

    def has_perm(self, user_obj, perm, obj=None):
        if obj is None or not user_obj.is_active:
            return False
        if isinstance(obj, Prestamo):
            if perm == "prestamos.view_prestamo":
                return obj.socio_id == user_obj.pk
            if perm == "prestamos.renovar_prestamo":
                return obj.socio_id == user_obj.pk and obj.estado == Prestamo.Estado.ACTIVO
        return False
```

```python
AUTHENTICATION_BACKENDS = [
    "usuarios.backends.EmailONumeroSocioBackend",
    "django.contrib.auth.backends.ModelBackend",
    "prestamos.backends.PrestamoPermisosBackend",
]
```

```python
usuario.has_perm("prestamos.renovar_prestamo")              # permiso global (por grupo)
usuario.has_perm("prestamos.renovar_prestamo", prestamo)    # permiso sobre ESE préstamo
```

Django pregunta a todos los *backends* y **basta con que uno diga `True`**.

En una CBV, `PermissionRequiredMixin` llama a `has_permission()` antes de ejecutar la *view*. Por defecto solo hace la pregunta **global** (`user.has_perms(permission_required)`), así que un socio recibiría 403 siempre. Lo sobrescribimos para hacer las dos preguntas; y como la segunda necesita el objeto, lo cargamos ahí con `get_object()`:

```python
class RenovarPrestamo(LoginRequiredMixin, PermissionRequiredMixin, SingleObjectMixin, View):
    model = Prestamo
    permission_required = "prestamos.renovar_prestamo"

    def has_permission(self):
        self.object = self.get_object()
        user = self.request.user
        # global (bibliotecario) O sobre el objeto (el propio socio)
        return user.has_perm(self.permission_required) or user.has_perm(self.permission_required, self.object)
```

Librerías conocidas: **django-rules** (reglas como funciones/*predicates*, sin tablas; muy recomendable) y **django-guardian** (guarda *object-level permissions* en tablas, útil cuando se asignan individualmente).

---

## 7. Filtrar por usuario en `get_queryset`: la otra mitad

Comprobar *object-level permissions* en el detalle no basta: **el listado también debe filtrar**. Si no, un socio puede ver los préstamos de todos en `/prestamos/`.

```python
class MisPrestamos(LoginRequiredMixin, ListView):
    def get_queryset(self):
        qs = Prestamo.objects.select_related("ejemplar__libro")
        if self.request.user.has_perm("prestamos.view_prestamo"):   # bibliotecario: todo
            return qs
        return qs.filter(socio=self.request.user)                    # socio: lo suyo
```

> 🔐 **Principio de seguridad**: filtra **siempre** en `get_queryset`. Así, un objeto ajeno da 404 en el detalle (no se revela que existe), y los listados, búsquedas y exportaciones no dejan escapar datos de otros. Es la causa número uno de fugas de datos en APIs (IDOR: *Insecure Direct Object Reference*).

---

## ❌ Errores típicos

- Comprobar *permissions* solo en el *frontend*.
- Proteger el detalle pero no filtrar el listado (IDOR).
- Asignar *permissions* sueltos a usuarios en vez de usar *groups*.
- Crear *groups* a mano en producción en vez de con una *migration*.
- Olvidar que el *superuser* tiene todos los *permissions* al probar.
- Esperar que `has_perm(perm, obj)` funcione sin un *backend* de *object-level permissions*.

---

## 🏋️ Ejercicio

1. Añade los *custom permissions* `renovar_prestamo`, `condonar_multa` y `ver_estadisticas`.
2. Crea los *groups* `socios`, `bibliotecarios` y `responsables` con una *data migration*.
3. Implementa `PrestamoPermisosBackend` y una *view* `renovar` que permita renovar a un bibliotecario cualquier préstamo y a un socio solo los suyos.
4. Crea la *view* `MisPrestamos` que filtre según el rol, y comprueba con dos usuarios que un socio recibe 404 al pedir el préstamo de otro.
5. (Opcional) Reescribe las reglas con **django-rules** y compara.

<details>
<summary>Solución</summary>

**1.** `Meta.permissions` de la sección 2 en `Prestamo` y `makemigrations prestamos --name permisos_propios`.

**2.** `uv run python manage.py makemigrations usuarios --empty --name roles` y el contenido de la sección 3. Compruébalo:

```text
$ uv run python manage.py shell -c "from django.contrib.auth.models import Group; print(Group.objects.values_list('name', flat=True))"
<QuerySet ['bibliotecarios', 'responsables', 'socios']>
```

> 🔐 **Cuidado con `view_prestamo` en el *group* de socios.** La *view* de la sección 7 decide "si tiene `view_prestamo`, ve todo": si el *group* de socios lo tuviera, cualquier socio vería los préstamos de todos. Un *permission* **global** es "sobre todos los objetos del *model*"; lo que un socio puede hacer con **sus** préstamos va por objeto. El test `test_mis_prestamos_y_404_para_ajenos` lo vigila.

**3 y 4.** El *backend* de la sección 6 (con `from .models import Prestamo` arriba) en `AUTHENTICATION_BACKENDS`, y las *views* (JSON, como las de los módulos 03-04):

```python
# prestamos/views.py
# ── Módulo 14: permisos globales y por objeto ──
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin  # noqa: E402
from django.views import View  # noqa: E402
from django.views.generic.detail import BaseDetailView, SingleObjectMixin  # noqa: E402
from django.views.generic.list import BaseListView  # noqa: E402


def prestamo_a_dict(p: Prestamo) -> dict:
    return {
        "id": p.pk,
        "libro": p.ejemplar.libro.titulo,
        "socio": str(p.socio),
        "fecha_limite": p.fecha_limite.isoformat(),
        "estado": p.estado,
    }


class PrestamosVisiblesMixin(LoginRequiredMixin):
    """Filtra SIEMPRE por rol: el detalle de un préstamo ajeno da 404 y el listado no lo incluye."""

    raise_exception = True  # con sesión y sin permiso: 403 (sin sesión, el middleware ya dio 401)

    def get_queryset(self):
        qs = Prestamo.objects.all()  # el manager ya hace select_related (módulo 08)
        if self.request.user.has_perm("prestamos.view_prestamo"):  # bibliotecario: todo
            return qs
        return qs.filter(socio=self.request.user)  # socio: lo suyo


class MisPrestamos(PrestamosVisiblesMixin, BaseListView):
    def render_to_response(self, context):
        return JsonResponse({"results": [prestamo_a_dict(p) for p in context["object_list"]]})


class DetallePrestamo(PrestamosVisiblesMixin, BaseDetailView):
    def render_to_response(self, context):
        return JsonResponse(prestamo_a_dict(context["object"]))


class RenovarPrestamo(LoginRequiredMixin, PermissionRequiredMixin, SingleObjectMixin, View):
    model = Prestamo
    permission_required = "prestamos.renovar_prestamo"
    raise_exception = True
    http_method_names = ["post"]

    def has_permission(self):
        self.object = self.get_object()
        user = self.request.user
        # global (bibliotecario) O sobre el objeto (el propio socio, si sigue activo)
        return user.has_perm(self.permission_required) or user.has_perm(
            self.permission_required, self.object
        )

    def post(self, request, *args, **kwargs):
        try:
            prestamo = services.renovar(self.object)  # la misma regla que el enlace del módulo 13
        except services.PrestamoNoRenovable as error:
            return JsonResponse({"error": str(error)}, status=409)
        return JsonResponse(prestamo_a_dict(prestamo))
```

```python
# prestamos/urls.py
from django.urls import path

from . import views

app_name = "prestamos"

urlpatterns = [
    path("renovar/<str:token>/", views.renovar, name="renovar"),
    path("", views.MisPrestamos.as_view(), name="lista"),
    path("<int:pk>/", views.DetallePrestamo.as_view(), name="detalle"),
    path("<int:pk>/renovar/", views.RenovarPrestamo.as_view(), name="renovar_pk"),
]
```

`PrestamosVisiblesMixin` es el principio de la sección 7 aplicado a la vez al listado y al detalle: como el detalle busca en el mismo `get_queryset`, el préstamo de otro socio **no existe** para él (404).

**5.** Con django-rules (`uv add rules`) las reglas son funciones (*predicates*) que se combinan:

```python
# prestamos/reglas.py
"""Las mismas reglas del backend, con django-rules: predicados que se combinan con & | ~."""

import rules

from .models import Prestamo


@rules.predicate
def es_su_prestamo(user, prestamo):
    return prestamo is not None and prestamo.socio_id == user.pk


@rules.predicate
def esta_activo(user, prestamo):
    return prestamo is not None and prestamo.estado == Prestamo.Estado.ACTIVO


es_bibliotecario = rules.is_group_member("bibliotecarios") | rules.is_group_member("responsables")

reglas = rules.RuleSet()
reglas.add_rule("ver_prestamo", es_bibliotecario | es_su_prestamo)
reglas.add_rule("renovar_prestamo", es_bibliotecario | (es_su_prestamo & esta_activo))
```

Para que `user.has_perm()` las use, se añade su *backend* (`"rules.permissions.ObjectPermissionBackend"`) y se registran con `rules.add_perm("prestamos.renovar_prestamo", …)`. Comparado con el *backend* escrito a mano: las reglas se leen como la especificación ("bibliotecario **o** (su préstamo **y** activo)"), se prueban por separado y no hay que recordar que `has_perm(perm)` y `has_perm(perm, obj)` son dos preguntas distintas. A cambio, es una dependencia más.

Todo con tests:

```python
# prestamos/tests/test_permisos.py
"""Ejercicio del módulo 14."""

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone

from catalogo.models import Ejemplar, Libro
from prestamos.models import Prestamo
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db


@pytest.fixture
def escena():
    libro = Libro.objects.create(titulo="Dune", isbn="9788497593793")
    ana = Usuario.objects.create_user("ana@example.com")
    luis = Usuario.objects.create_user("luis@example.com")
    biblio = Usuario.objects.create_user("biblio@example.com")
    ana.groups.add(Group.objects.get(name="socios"))
    luis.groups.add(Group.objects.get(name="socios"))
    biblio.groups.add(Group.objects.get(name="bibliotecarios"))

    def prestamo(socio, codigo):
        e = Ejemplar.objects.create(libro=libro, codigo=codigo)
        return Prestamo.objects.create(
            ejemplar=e, socio=socio, fecha_limite=timezone.now() + Prestamo.DURACION
        )

    return {
        "ana": ana,
        "luis": luis,
        "biblio": biblio,
        "de_ana": prestamo(ana, "E1"),
        "de_luis": prestamo(luis, "E2"),
    }


def test_los_grupos_existen_con_sus_permisos(escena):
    assert escena["biblio"].has_perm("prestamos.renovar_prestamo")
    assert not escena["ana"].has_perm("prestamos.renovar_prestamo")  # global, no
    assert escena["ana"].has_perm("prestamos.renovar_prestamo", escena["de_ana"])  # el suyo, sí
    assert not escena["ana"].has_perm("prestamos.renovar_prestamo", escena["de_luis"])
    responsables = Group.objects.get(name="responsables")
    assert responsables.permissions.filter(codename="renovar_prestamo").exists()  # heredado


def test_renovar_segun_rol(client, escena):
    url = lambda p: f"/prestamos/{p.pk}/renovar/"  # noqa: E731
    client.force_login(escena["ana"])
    assert client.post(url(escena["de_ana"])).status_code == 200
    assert client.post(url(escena["de_luis"])).status_code == 403
    assert client.get(url(escena["de_ana"])).status_code == 405  # solo POST
    client.force_login(escena["biblio"])
    assert client.post(url(escena["de_luis"])).status_code == 200
    escena["de_luis"].estado = "devuelto"
    escena["de_luis"].fecha_devolucion = timezone.now()
    escena["de_luis"].save()
    assert client.post(url(escena["de_luis"])).status_code == 409


def test_mis_prestamos_y_404_para_ajenos(client, escena):
    assert client.get("/prestamos/").status_code == 401  # sin sesión: el middleware de este módulo contesta antes
    client.force_login(escena["ana"])
    ids = [p["id"] for p in client.get("/prestamos/").json()["results"]]
    assert ids == [escena["de_ana"].pk]
    assert client.get(f"/prestamos/{escena['de_ana'].pk}/").status_code == 200
    assert (
        client.get(f"/prestamos/{escena['de_luis'].pk}/").status_code == 404
    )  # ni se sabe que existe
    client.force_login(escena["biblio"])
    assert len(client.get("/prestamos/").json()["results"]) == 2
```

Renovar el préstamo de otro da **403**, no 404 como el detalle: el bibliotecario puede renovar cualquiera, así que `get_object()` busca en **todos** los préstamos. Para un socio, el ajeno existe y no tiene *permission*. Un 404 pediría un `get_queryset()` que dependa del usuario, como el de `PrestamosVisiblesMixin`.

```python
# prestamos/tests/test_reglas.py
"""Ejercicio 5 del módulo 14: las mismas reglas con django-rules."""

import pytest

from prestamos.reglas import reglas
from prestamos.tests.test_permisos import escena  # noqa: F401  (reutiliza el fixture)

pytestmark = pytest.mark.django_db


def test_mismas_decisiones_que_el_backend(escena):  # noqa: F811
    ana, biblio = escena["ana"], escena["biblio"]
    de_ana, de_luis = escena["de_ana"], escena["de_luis"]
    for usuario, prestamo in [(ana, de_ana), (ana, de_luis), (biblio, de_luis)]:
        con_backend = usuario.has_perm("prestamos.renovar_prestamo") or usuario.has_perm(
            "prestamos.renovar_prestamo", prestamo
        )
        assert reglas.test_rule("renovar_prestamo", usuario, prestamo) == con_backend
    de_ana.estado = "devuelto"
    assert not reglas.test_rule("renovar_prestamo", ana, de_ana)
    assert reglas.test_rule("ver_prestamo", ana, de_ana)
```

```text
$ uv run pytest -q
50 passed
```

Sin sesión, el *middleware* de §4 responde 401 antes de llegar a la *view*. `raise_exception = True` cubre el otro caso: con sesión pero sin *permission*, 403 en vez de una redirección a una página de *login* HTML que Angular no entiende. `LoginRequiredMixin` queda como segunda barrera, por si un día alguien quita el *middleware*.
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué *permissions* crea Django para cada *model*?
2. ¿Por qué usar *groups* en vez de *permissions* individuales?
3. ¿Cómo implementarías *object-level permissions* en Django?
4. ¿Qué es un IDOR y cómo lo evitas en Django?
5. ¿Qué aporta `LoginRequiredMiddleware`?
