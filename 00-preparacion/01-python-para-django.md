# 01 · Python que usa Django por dentro

> **Objetivo:** repasar las piezas de Python que Django usa constantemente y que, si no las dominas, hacen que Django parezca magia: *decorators*, *multiple inheritance* y MRO (*Method Resolution Order*), *mixins*, *descriptors*, *context managers*, *generators*, *comprehensions* y *type hints* comprobados con mypy.
>
> **Documentación oficial:** [Python: clases](https://docs.python.org/3/tutorial/classes.html) · [Glosario: decorator](https://docs.python.org/3/glossary.html#term-decorator) · [MRO](https://docs.python.org/3/howto/mro.html) · [Descriptors](https://docs.python.org/3/howto/descriptor.html) · [Comprehensions](https://docs.python.org/3/tutorial/datastructures.html#list-comprehensions) · [`typing`](https://docs.python.org/3/library/typing.html) · [mypy](https://mypy.readthedocs.io/) · [django-stubs](https://github.com/typeddjango/django-stubs)

No es un curso de Python: asumo que lo dominas. Aquí solo lo que necesitas para entender **por qué** Django funciona como funciona.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí verás que la "magia" de Django es Python normal. El resto del módulo es cada mecanismo en detalle.

### El problema, con un ejemplo que ya conoces

Escribes unas pocas líneas de Django y pasan cosas que tu código no dice por ningún lado:

1. Pones `@login_required` encima de una *view* y, si no has iniciado sesión, te manda a `/login/`. **¿Quién ejecuta eso, si tu función no lo menciona?**
2. Escribes `class Prestamos(LoginRequiredMixin, ListView)` y funciona. Cambias el orden a `(ListView, LoginRequiredMixin)` y **la página se abre sin login**. Ni un error, ni un aviso.
3. Lees `libro.autor` en un bucle de 100 libros y Django lanza **100 *queries*** SQL (*Structured Query Language*). Parece un atributo normal.
4. Declaras `class Libro(models.Model)` con un campo y aparece `Libro.objects`, que no has escrito.

Mientras no sepas qué hay debajo, Django es una caja negra: copias recetas y, cuando algo falla, no sabes por dónde empezar. **Cada una de esas "magias" es un mecanismo de Python**: (1) un *decorator*, (2) el *MRO* y `super()`, (3) un *descriptor*, (4) una *metaclass*.

### La idea en una imagen

![Cada magia de Django y el mecanismo de Python que la hace funcionar](img/01-magia.svg)

- Un ***decorator*** es una función que **recibe tu función y devuelve otra que la envuelve**. `@login_required` devuelve una "envoltura" que comprueba el usuario y, solo si lo hay, llama a tu *view*.
- Un ***mixin*** es una clase pequeña con **un solo comportamiento** (comprobar el login, comprobar un *permission*), pensada para combinarse. `super()` pasa el turno a la **siguiente clase del *MRO*** (*Method Resolution Order*), no "al padre".
- Un ***descriptor*** es un atributo de clase con `__get__`: **leer el atributo ejecuta código**. Así `libro.autor` puede lanzar un `SELECT`.
- Una ***metaclass*** decide cómo se construye una clase. La de los *models* (`ModelBase`) añade `objects` y `_meta` al definir la clase.
- `with` (*context manager*) y la evaluación *lazy* (*generators*, `QuerySet`) completan la lista: algo se ejecuta al salir del bloque, o al recorrer, no al escribirlo.

El orden de los *mixins* es lo que más *bugs* silenciosos causa. Míralo en una imagen:

![super() sigue el MRO: con el mixin detrás, el login nunca se comprueba](img/01-mro.svg)

Piensa en el *MRO* como **una fila de porteros**. Cada portero (*mixin*) comprueba lo suyo y, si todo está bien, deja pasar al siguiente (`super()`). La *view* de verdad (`View`, `ListView`) es la sala: no deja pasar a nadie más porque es el final. Si pones la sala delante de los porteros, **entras sin que nadie te mire**.

| | Herencia "normal" | *Mixin* |
|---|---|---|
| Qué aporta | Una clase completa que funciona sola | Un comportamiento suelto (*login*, *permissions*, *cache*) |
| ¿Funciona sola? | Sí | No: necesita algo detrás en el *MRO* |
| Dónde va en la lista de bases | A la derecha (al final) | **A la izquierda** (primero) |
| `super()` lleva a… | La clase base | La siguiente clase del *MRO*, que **puede ser otro *mixin*** |

### Pruébalo: un Django de juguete en 50 líneas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-magia/`, fuera de cualquier proyecto. Crea ahí `magia.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
python3 magia.py      # sin dependencias: Python puro
```

```python
# magia.py
import functools

consultas = 0

class ForeignKey:                      # un descriptor, como libro.autor en Django
    def __set_name__(self, owner, name):
        self.cache = f"_{name}_cache"

    def __get__(self, obj, objtype=None):
        global consultas
        if not hasattr(obj, self.cache):           # primera lectura: "SELECT … FROM autor"
            consultas += 1
            setattr(obj, self.cache, f"Autor #{obj.autor_id}")
        return getattr(obj, self.cache)            # siguientes: de la cache

class Libro:
    autor = ForeignKey()
    def __init__(self, autor_id):
        self.autor_id = autor_id

def login_required(vista):             # un decorator: envuelve la view
    @functools.wraps(vista)
    def envoltura(request):
        if request["user"] is None:
            return "302 → /login/"
        return vista(request)
    return envoltura

@login_required
def detalle(request):
    libro = Libro(autor_id=7)
    return f"200 {libro.autor}, {libro.autor}"

print("anónimo:", detalle({"user": None}))
print("david:  ", detalle({"user": "david"}), f"(consultas: {consultas})")

class View:                            # mixins + MRO, como en una CBV
    def dispatch(self, request):
        return "200 lista de libros"

class LoginRequiredMixin:
    def dispatch(self, request):
        if request["user"] is None:
            return "302 → /login/"
        return super().dispatch(request)   # la SIGUIENTE clase del MRO

class Bien(LoginRequiredMixin, View): pass
class Mal(View, LoginRequiredMixin): pass

print("Bien:", Bien().dispatch({"user": None}))
print("Mal: ", Mal().dispatch({"user": None}), [c.__name__ for c in Mal.__mro__])
```

```text
anónimo: 302 → /login/
david:   200 Autor #7, Autor #7 (consultas: 1)
Bien: 302 → /login/
Mal:  200 lista de libros ['Mal', 'View', 'LoginRequiredMixin', 'object']
```

Lo que tienes que ver:

- **`detalle` no sabe nada del login.** Lo que llamas al escribir `detalle(...)` ya es la `envoltura`: `@login_required` es exactamente `detalle = login_required(detalle)`.
- **`libro.autor` se lee dos veces y hay una sola "consulta".** El *descriptor* hace la *query* la primera vez y guarda el resultado en el objeto. Cada libro **nuevo** vuelve a consultar: en un bucle de 100 libros, 100 *queries* (el problema N+1 del módulo 09).
- **`Mal` responde 200 a un anónimo.** El *MRO* empieza por `View`, que responde sin llamar a `super()`: el *mixin* nunca se ejecuta. Cambia el orden de `Mal` y verás el 302.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `@functools.wraps` en un *decorator* | La envoltura conserva `__name__` y `__doc__` de la original | Todas tus *views* se llaman `envoltura` en *logs*, errores y herramientas |
| `super()` en cada *mixin* | Pasa el turno al siguiente del *MRO* | La cadena se corta: los *mixins* de detrás no se ejecutan |
| *Mixins* a la izquierda | El *MRO* los recorre antes que la *view* | *Login* o *permissions* que no se comprueban, sin ningún error |
| *Descriptor* con *cache* | Leer `libro.autor` dos veces = una *query* | Una *query* por cada lectura |
| `with transaction.atomic()` (*context manager*) | Todo o nada: `ROLLBACK` si algo falla dentro | Un préstamo guardado con el libro aún "disponible" |
| *Generator* / `QuerySet` *lazy* | No cargar millones de filas en memoria | Un CSV (*Comma-Separated Values*) de 2 GB entero en RAM |
| *Type hints* + mypy | Detectar el `None` antes de producción | `TypeError: unsupported operand type(s)` en producción, un viernes |

### Dónde lo verás en Gastos

- **`hogares/permissions.py`** (módulo 71): `HogarDesdeUrlMixin`, un *mixin* que resuelve el hogar de la URL (*Uniform Resource Locator*); `finanzas/api/views.py` (módulo 73) lo pone **a la izquierda**: `class DelHogarViewSet(HogarDesdeUrlMixin, viewsets.ModelViewSet)`. Usa además `@cached_property`, un *descriptor* con *cache* como el de arriba.
- **`hogares/services.py`** (módulo 71): `@transaction.atomic` usado como *decorator* sobre `crear_hogar` (el hogar y su primera membresía se crean juntos o no se crea nada).
- **`importaciones/lectores.py`** (módulo 75): `@dataclass` (`FilaLeida`, `Lectura`) para las filas de un extracto, que no son *models*.
- **Los `TextChoices`** de casi todos los *models* (`Membresia.Rol`, `Ticket.Estado`…): los *enums* de Django (§10).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Escribes <code>@login_required</code> sobre una <i>view</i>. ¿Qué objeto queda guardado con el nombre de tu función?</summary>

La función que devuelve el *decorator* (la "envoltura"), no la tuya. `@d` encima de `def f` equivale a `f = d(f)`. Tu función sigue existiendo, pero solo la llama la envoltura.
</details>

<details>
<summary>2. <code>class Panel(ListView, PermissionRequiredMixin)</code>. ¿Qué pasa con un usuario sin <i>permission</i>, y por qué no da error?</summary>

Ve la página. El *MRO* empieza por `ListView`, que hace su trabajo sin llamar a `super().dispatch()`, así que `PermissionRequiredMixin.dispatch()` nunca corre. Python no da error porque el código es válido: solo el orden está mal.
</details>

<details>
<summary>3. Un compañero dice: "<code>libro.autor</code> es un atributo, no puede hacer una <i>query</i>". ¿Qué le contestas?</summary>

Que es un *descriptor*: un objeto en la clase con `__get__`, que se ejecuta al leer el atributo. El de Django (`ForwardManyToOneDescriptor`) hace un `SELECT` la primera vez y guarda el autor en el objeto. Por eso existe el N+1, y por eso `select_related` lo arregla.
</details>

<details>
<summary>4. ¿Cuándo usarías <code>(m for m in qs)</code> en vez de <code>[m for m in qs]</code>?</summary>

Cuando solo vas a recorrer una vez (`sum`, `any`, `max`, escribir un CSV): el *generator* va valor a valor y no crea la lista entera en memoria. Para sumar importes de la base de datos, mejor aún `aggregate(Sum(...))`: que sume PostgreSQL.
</details>

> **Ahora sí, el detalle.** Funciones como objetos y `**kwargs` (§1), *decorators* con y sin argumentos (§2), `classmethod`/`property` (§3), herencia múltiple, *MRO* y *mixins* (§4), *descriptors* (§5), *metaclasses* (§6), excepciones (`try`/`except`/`else`/`finally`) y *context managers* (§7), *generators* (§8), *type hints* y mypy (§9), `dataclasses` y `Enum` (§10) y *comprehensions* (§11).

---

## 1. Funciones como objetos, `*args` y `**kwargs`

En Python una función es un objeto: se puede pasar, devolver y guardar. Django lo aprovecha en todas partes (`path("libros/", lista_libros)` recibe la función, no su resultado).

```python
def saludo(nombre: str, *args, **kwargs) -> str:
    # args: tupla con los posicionales extra
    # kwargs: dict con los nombrados extra
    return f"Hola {nombre} {args} {kwargs}"

saludo("David", 1, 2, idioma="es")
# 'Hola David (1, 2) {'idioma': 'es'}'

datos = (1, 2)
extra = {"idioma": "es"}
saludo("David", *datos, **extra)   # igual que saludo("David", 1, 2, idioma="es")
```

En la definición, `*` y `**` **recogen**; en la llamada, **reparten**. Los *decorators* de §2 usan las dos cosas a la vez.

Django pasa los parámetros de la URL a la *view* como `**kwargs`:

```python
# urls.py:  path("libros/<int:pk>/", detalle_libro)
def detalle_libro(request, pk):   # Django llama a detalle_libro(request, pk=7)
    ...
```

---

## 2. *Decorators*

### Qué es un *decorator*, desde cero

#### Paso 0: dos cosas que Python permite hacer con funciones

Ya viste en §1 que una función es un objeto. Eso permite dos cosas que son **todo** lo que necesita un *decorator*:

**1. Definir una función dentro de otra y devolverla** (sin llamarla: sin paréntesis).

**2. La función de dentro recuerda las variables de la de fuera**, incluso cuando la de fuera ya terminó. Eso se llama ***closure***.

```python
def crear_saludo(saludo):
    def saludar(nombre):
        return f"{saludo}, {nombre}"   # usa `saludo`, que es de la función de fuera
    return saludar                     # devuelve la función, no la llama

hola = crear_saludo("Hola")            # crear_saludo ya terminó...
hola("Ana")                            # ...y aun así 'Hola, Ana': saludar recuerda `saludo`
```

`hola` es una función "fabricada" que lleva dentro el valor `"Hola"`. Quédate con esta idea: un *decorator* es una fábrica igual, pero lo que lleva dentro es **otra función**.

#### El problema: el mismo código al principio de muchas funciones

Tienes diez *views* que solo pueden ver usuarios con sesión iniciada:

```python
def perfil(request):
    if not request.user.is_authenticated:      # ┐
        return redirect("/login/")             # ┘ repetido…
    ...

def mis_prestamos(request):
    if not request.user.is_authenticated:      # ┐
        return redirect("/login/")             # ┘ …en las diez
    ...
```

Diez copias de la misma comprobación. Si un día cambia la URL del login, hay diez sitios que tocar, y basta olvidar uno para que una página quede abierta. Lo que quieres es escribir la comprobación **una vez** y "ponérsela" a cualquier *view*, sin tocar su código.

#### La definición

Un ***decorator*** es una función que **recibe una función y devuelve otra** (normalmente una que envuelve a la original). Escribir `@decorador` encima de una función es solo un atajo:

```python
@login_required          # esto…
def perfil(request): ...

def perfil(request): ... # …es exactamente esto
perfil = login_required(perfil)
```

Después de esa línea, el nombre `perfil` ya **no apunta a tu función**, sino a la que devolvió el *decorator*. Cuando Django llama a `perfil(request)`, llama a la envoltura, y la envoltura decide si llama a la tuya.

La analogía: tu función es un regalo y el *decorator* es el **papel de regalo**. Por fuera ves el papel, no el regalo; quien lo abre (la envoltura) puede hacer algo antes de llegar al regalo, después, o decidir no abrirlo.

| | Copiar el código en cada función | *Decorator* |
|---|---|---|
| Dónde está la lógica | Repetida en cada función | En un solo sitio |
| ¿Toca tu función? | Sí, la ensucia | No: tu función solo hace lo suyo |
| Cómo se activa | Escribiendo el código | Una línea: `@nombre` |
| Cómo se quita | Borrando en N sitios | Borrando una línea |

#### Anatomía de un *decorator*

```python
import functools

def log(func):                                # 1. recibe TU función
    @functools.wraps(func)                    # 5. copia nombre y docstring de func
    def envoltura(*args, **kwargs):           # 2. acepta cualquier argumento
        print(f"→ {func.__name__}{args}")     # 3. algo ANTES
        resultado = func(*args, **kwargs)     #    llama a tu función (closure: recuerda func)
        print(f"← {resultado}")               #    algo DESPUÉS
        return resultado                      # 4. devuelve lo que devolvió tu función
    return envoltura                          # 6. devuelve la envoltura, SIN paréntesis
```

1. **El parámetro `func` es tu función.** La de fuera se ejecuta una vez, al decorar.
2. **`*args, **kwargs`** (§1): la envoltura no sabe qué argumentos tendrá tu función, así que acepta cualquiera y los pasa tal cual. Así el mismo *decorator* sirve para `sumar(a, b)` y para `detalle(request, pk)`.
3. **Antes y después**: el sitio para tu lógica (comprobar, medir, registrar). Si en vez de llamar a `func` devuelves otra cosa, **cortas** la ejecución: eso hace `login_required`.
4. **`return resultado`**: si lo olvidas, tu función devuelve `None` siempre. En Django: `The view … didn't return an HttpResponse object`.
5. **`@functools.wraps(func)`**: sin él, la función decorada se llama `envoltura` en *logs*, errores y herramientas.
6. **`return envoltura`**, sin paréntesis: devuelves la función. Con paréntesis la ejecutarías en ese momento.

#### En Django: la envoltura casi siempre empieza por `request`

La anatomía de arriba es la de un *decorator* **genérico**. Los *decorators* de Django pensados para *views* escriben la envoltura así:

```python
def _wrapper_view(request, *args, **kwargs):    # así es en django/contrib/auth/decorators.py
```

| Firma de la envoltura | Cuándo se usa | Por qué |
|---|---|---|
| `envoltura(*args, **kwargs)` | *Decorators* **genéricos**, que sirven para cualquier función (`log`, `@transaction.atomic`) | No saben qué argumentos tendrá la función, así que los aceptan todos sin mirarlos |
| `envoltura(request, *args, **kwargs)` | *Decorators* **de views** (`@login_required`, `@require_POST`, `@cache_page`) | Saben que una *view* **siempre** recibe `request` primero, y lo necesitan con nombre para usarlo (`request.user`, `request.method`) |

En el fondo es lo mismo. `*args` también recogería el `request`, pero tendrías que escribir `args[0].user`, que es feo y frágil. Poner `request` explícito delante es decir "este *decorator* solo vale para *views*, y el primer argumento me interesa". El resto (`pk=7`, `slug="dune"`…) lo recogen `*args, **kwargs` sin mirarlo y lo reenvían tal cual.

Quién pasa cada cosa: tu *view* no le pasa `request` a la envoltura. En `urls.py`, el nombre de tu *view* ya apunta a la envoltura, así que **Django** llama a `envoltura(request, pk=7)`, y es la envoltura la que llama a tu *view* con el mismo `request` (si deja pasar).

Hay dos matices que conviene saber:

- **Encima de un método de una CBV (*Class-Based View*), esa firma falla.** En `def get(self, request, ...)` el primer argumento es `self`, no `request`. La envoltura tomaría `self` como si fuera `request`, y por eso existe `@method_decorator(login_required)`, que lo adapta (módulo 04, §8).
- **Las *views* `async def`.** Desde Django 5, estos *decorators* detectan si tu *view* es asíncrona y fabrican una envoltura `async def _wrapper_view(request, *args, **kwargs)`. La firma es la misma; solo cambia que es `async` (módulo 24).

#### Cuándo se ejecuta cada parte

Esto confunde mucho al principio. Un *decorator* tiene **dos momentos**:

```text
@log                       ┐  MOMENTO 1: al DEFINIR la función (al importar el módulo)
def sumar(a, b): ...       ┘  se ejecuta log(sumar) → el código de fuera corre UNA vez

sumar(2, 3)                ┐  MOMENTO 2: cada vez que se LLAMA
                           ┘  se ejecuta envoltura(2, 3) → el código de dentro
```

Por eso lo que pongas **fuera** de `envoltura` se ejecuta una sola vez al arrancar Django, y lo que pongas **dentro**, en cada petición.

#### Los tres tipos de *decorator*

**Tipo 1: envuelven y hacen algo antes o después.** Llaman siempre a tu función. Ejemplos: medir tiempo, registrar en el *log*, `@transaction.atomic` (abre una transacción antes y hace `COMMIT` o `ROLLBACK` después).

**Tipo 2: envuelven y pueden cortar.** Comprueban algo y, si no se cumple, devuelven su propia respuesta **sin llamar a tu función**. Ejemplos: `@login_required` (302 al login), `@permission_required` (403), `@require_POST` (405 si llega un GET).

**Tipo 3: registran y devuelven la misma función.** No envuelven nada: apuntan tu función en algún sitio y te la devuelven intacta. Ejemplos: `@admin.register(Libro)`, `@receiver(post_save)`, `@register.filter`. Por eso no necesitan `wraps`.

```python
RUTAS = {}

def ruta(url):
    def decorador(vista):
        RUTAS[url] = vista      # la apunta…
        return vista            # …y la devuelve tal cual
    return decorador
```

#### *Decorators* con argumentos: un nivel más

`@login_required` va sin paréntesis, pero `@permission_required("libros.change_libro")` lleva un argumento. ¿Cómo? Con **una función más por fuera**: `permission_required("…")` **no es** el *decorator*, es una función que **devuelve** el *decorator*.

```python
def requiere_rol(rol):                       # nivel 1: recibe el argumento
    def decorador(vista):                    # nivel 2: el decorator de verdad
        @functools.wraps(vista)
        def envoltura(request, *args, **kwargs):   # nivel 3: la envoltura
            if request.user.rol != rol:
                return HttpResponseForbidden()
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador

@requiere_rol("bibliotecario")   # 1º: requiere_rol("bibliotecario") → devuelve `decorador`
def panel(request): ...          # 2º: decorador(panel) → devuelve `envoltura`
```

> ⚠️ **`@requiere_rol` sin paréntesis no da error al definir.** Python hace `requiere_rol(panel)`: `rol` recibe tu función, y `panel` pasa a ser `decorador`. El fallo llega después, al llamar a la *view*, con un error que no apunta al *decorator*. Si un *decorator* lleva argumentos, los paréntesis son obligatorios.

#### Varios *decorators* a la vez: el orden importa

```python
@login_required        # 2º en aplicarse → la capa de FUERA → se ejecuta PRIMERO
@require_POST          # 1º en aplicarse → la capa de DENTRO
def borrar_libro(request, pk): ...
```

Equivale a `borrar_libro = login_required(require_POST(borrar_libro))`. Se **aplican de abajo arriba** y se **ejecutan de arriba abajo**, como capas de una cebolla:

```text
petición → login_required → require_POST → borrar_libro
             ¿sesión?         ¿es POST?
             no → 302         no → 405
```

Si los inviertes, un anónimo que haga GET recibe un 405 en vez de ir al login. Las dos versiones "funcionan", pero responden distinto. Es la misma idea que el orden de los *mixins* (§4): el primero de la lista es el primero en ejecutarse.

#### Pruébalo: los tres tipos, los argumentos y el orden

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-decoradores/`. Crea `decoradores.py` con este código y ejecútalo. Python puro, sin instalar nada.

```bash
python3 decoradores.py
```

```python
# decoradores.py
import functools

# ── 1. Una closure: la función de dentro recuerda las variables de fuera ──
def crear_saludo(saludo):
    def saludar(nombre):
        return f"{saludo}, {nombre}"             # `saludo` sigue vivo aquí dentro
    return saludar                               # devuelve la función, SIN llamarla

hola = crear_saludo("Hola")
print("1.", hola("Ana"), "|", crear_saludo("Buenas")("Luis"))

# ── 2. Un decorator que envuelve: hace algo antes y después ──
def log(func):
    print(f"   [decorando {func.__name__}]")    # se ejecuta UNA vez, al definir
    @functools.wraps(func)
    def envoltura(*args, **kwargs):
        print(f"   → {func.__name__}{args}")
        resultado = func(*args, **kwargs)
        print(f"   ← {resultado}")
        return resultado
    return envoltura

print("2.")
@log
def sumar(a, b):
    return a + b

print("   llamando…")
sumar(2, 3)

# ── 3. Un decorator que corta: no llama a la original ──
def login_required(vista):
    @functools.wraps(vista)
    def envoltura(request):
        if request["user"] is None:
            return "302 → /login/"               # la vista ni se ejecuta
        return vista(request)
    return envoltura

@login_required
def perfil(request):
    return f"200 perfil de {request['user']}"

print("3.", perfil({"user": None}), "|", perfil({"user": "ana"}))

# ── 4. Sin functools.wraps la función pierde su identidad ──
def sin_wraps(func):
    def envoltura(*args, **kwargs):
        return func(*args, **kwargs)
    return envoltura

@sin_wraps
def borrar_libro(request):
    """Borra un libro."""

print("4.", perfil.__name__, "|", borrar_libro.__name__, borrar_libro.__doc__)

# ── 5. Un decorator que registra: devuelve la MISMA función ──
RUTAS = {}

def ruta(url):                                   # con argumentos: 2 niveles, sin envoltura
    def decorador(vista):
        RUTAS[url] = vista
        return vista                             # no envuelve nada
    return decorador

@ruta("/libros/")
def lista_libros(request):
    return "200 lista"

print("5.", {url: f.__name__ for url, f in RUTAS.items()})

# ── 6. Con argumentos: requiere_rol("x") DEVUELVE el decorator ──
def requiere_rol(rol):
    def decorador(vista):
        @functools.wraps(vista)
        def envoltura(request):
            if request["rol"] != rol:
                return "403 prohibido"
            return vista(request)
        return envoltura
    return decorador

@requiere_rol("bibliotecario")
def panel(request):
    return "200 panel"

print("6.", panel({"rol": "socio"}), "|", panel({"rol": "bibliotecario"}))

# ── 7. Apilados: se aplican de abajo arriba, se ejecutan de arriba abajo ──
def etiqueta(nombre):
    def decorador(func):
        @functools.wraps(func)
        def envoltura():
            return f"{nombre}({func()})"
        return envoltura
    return decorador

@etiqueta("A")
@etiqueta("B")
def nucleo():
    return "vista"

print("7.", nucleo())
```

```text
1. Hola, Ana | Buenas, Luis
2.
   [decorando sumar]
   llamando…
   → sumar(2, 3)
   ← 5
3. 302 → /login/ | 200 perfil de ana
4. perfil | envoltura None
5. {'/libros/': 'lista_libros'}
6. 403 prohibido | 200 panel
7. A(B(vista))
```

Lo que tienes que ver:

- **1. `crear_saludo` ya terminó y `hola` sigue recordando `"Hola"`.** Esa memoria (la *closure*) es lo que permite que la envoltura recuerde a `func`.
- **2. `[decorando sumar]` sale antes de `llamando…`.** El código de fuera de la envoltura se ejecuta al definir `sumar`, no al llamarla.
- **3. Con `user = None`, `perfil` ni se ejecuta.** La envoltura corta y responde ella.
- **4. Sin `wraps`, `borrar_libro` se llama `envoltura` y ha perdido su *docstring*.** Con `wraps`, `perfil` conserva su nombre.
- **5. `lista_libros` no está envuelta**: el *decorator* la apuntó en `RUTAS` y la devolvió intacta. Así funciona `@admin.register`.
- **6. `requiere_rol("bibliotecario")` fabrica un *decorator* distinto para cada rol**, gracias a la *closure*.
- **7. `A` envuelve a `B`, que envuelve a la vista.** El de arriba es la capa exterior.

#### Errores típicos

| Error | Qué pasa | Cómo se arregla |
|---|---|---|
| Olvidar `return resultado` en la envoltura | La función decorada devuelve siempre `None` | `return func(*args, **kwargs)` |
| `return envoltura()` con paréntesis | Se ejecuta al decorar, y el nombre pasa a ser su resultado | `return envoltura` |
| `@requiere_rol` sin paréntesis en uno que lleva argumentos | Error raro al llamar, no al definir | `@requiere_rol("bibliotecario")` |
| Olvidar `@functools.wraps` | La función pierde `__name__` y `__doc__` | Ponlo siempre en *decorators* que envuelven |
| Un *decorator* de *view* encima de un método de una CBV | `self` ocupa el lugar de `request` y falla | `@method_decorator(login_required)` (módulo 04, §8) o un *mixin* (§4) |

#### Cuándo **no** escribir un *decorator*

- **Si la lógica solo se usa en una función**, escríbela dentro de la función. Un *decorator* compensa a partir de dos o tres usos.
- **Si es una CBV**, el equivalente natural es un *mixin* (§4): `LoginRequiredMixin` en vez de `@login_required`.
- **Si tiene que guardar mucho estado o configuración**, quizá es mejor una clase normal, o un *middleware* de Django (módulo 16) si afecta a todas las peticiones.

En el día a día **usarás muchos más *decorators* de los que escribirás**. Lo importante es saber leerlos: cuando veas `@algo`, piensa "`funcion = algo(funcion)`, y lo que llama Django ya no es mi función, es lo que devolvió `algo`".

#### Los *decorators* de Django que usarás

| *Decorator* | Tipo | Qué hace |
|---|---|---|
| `@login_required` | Corta | Sin sesión, redirige al login |
| `@permission_required("app.permiso")` | Corta (con argumentos) | Sin el *permission*, 403 o login |
| `@require_POST`, `@require_http_methods([...])` | Corta | Otro método HTTP (*HyperText Transfer Protocol*), 405 |
| `@cache_page(60)` | Envuelve (con argumentos) | Guarda la respuesta 60 s y la sirve sin ejecutar la *view* |
| `@transaction.atomic` | Envuelve | Todo dentro de una transacción: `COMMIT` o `ROLLBACK` |
| `@csrf_exempt` | Envuelve | Desactiva la protección CSRF (*Cross-Site Request Forgery*) de esa *view* (úsalo con cuidado) |
| `@admin.register(Libro)` | Registra | Apunta la clase en el *admin* |
| `@receiver(post_save, sender=Libro)` | Registra | Conecta la función a un *signal* (módulo 15) |
| `@register.filter` | Registra | Crea un filtro de plantilla |
| `@property`, `@cached_property`, `@classmethod` | Crean un *descriptor* (§5) | Cambian cómo se lee el atributo |
| `@dataclass` | Decora una **clase** | Le genera `__init__`, `__repr__`, `__eq__` (§10) |

---

## 3. Clases: `classmethod`, `staticmethod` y `property`

```python
class Libro:
    iva = 0.04                       # atributo de clase (compartido)

    def __init__(self, titulo: str, precio: float):
        self.titulo = titulo          # atributo de instancia
        self.precio = precio

    @property
    def precio_con_iva(self) -> float:   # se usa como atributo: libro.precio_con_iva
        return round(self.precio * (1 + self.iva), 2)

    @classmethod
    def desde_dict(cls, datos: dict) -> "Libro":   # constructor alternativo
        return cls(datos["titulo"], datos["precio"])

    @staticmethod
    def normalizar_isbn(isbn: str) -> str:          # utilidad sin acceso a cls ni self
        return isbn.replace("-", "").strip()
```

- **`classmethod`** recibe la clase (`cls`). Django lo usa en `View.as_view()`, que es un `classmethod` que fabrica la función *view*.
- **`staticmethod`** no recibe nada implícito. Es una función que vive dentro de la clase por organización.
- **`property`** convierte un método en atributo calculado. Lo usarás en los *models* (`@property def nombre_completo`).

---

## 4. *Multiple inheritance*, MRO y *mixins* (clave para las CBV)

### Qué es un *mixin*, desde cero

#### El problema: el mismo código en clases que no tienen nada que ver

Tienes `Libro` y `Socio`. Quieres que los dos sepan convertirse a JSON (*JavaScript Object Notation*). Hay tres caminos:

1. **Copiar el método `to_json()` en las dos clases.** Funciona hasta que cambias uno y te olvidas del otro.
2. **Crear una clase padre común `Exportable` y heredar de ella.** Funciona... hasta que también quieres un `__repr__` bonito, y un registro de cambios, y solo algunas clases necesitan cada cosa. Acabas con `ExportableConRepr`, `ExportableConLog`, `ExportableConReprYLog`... una explosión de clases.
3. **Escribir cada comportamiento una sola vez, en una clase pequeña, y "enchufárselo" a quien lo necesite.** Eso es un *mixin*.

#### La definición

Un ***mixin*** es una clase **pequeña** que aporta **un solo comportamiento** y que **no está pensada para usarse sola**, sino para mezclarse (*mix in*) con otras clases mediante herencia múltiple.

La mejor analogía son los *toppings* de un helado: el helado (la clase base) funciona solo; el sirope o las nueces (*mixins*) no son un postre por sí mismos, pero se añaden a cualquier helado.

| | Clase "normal" | *Mixin* |
|---|---|---|
| Qué representa | Una **cosa** (`Libro`, `ListView`) | Una **capacidad** ("se puede exportar", "exige login") |
| ¿Se instancia sola? | Sí | No (o no tiene sentido) |
| Tamaño | Lo que haga falta | Pequeño: uno o pocos métodos |
| Nombre | Un sustantivo | Por convención, acaba en `Mixin` |
| Relación | "`Libro` **es un** `Recurso`" | "`Libro` **tiene la capacidad** de exportarse" |

#### Anatomía de un *mixin*

```python
class LoginMixin:                        # 1. no hereda de nada (o solo de object)
    login_url = "/login/"                # 2. atributos de configuración, con valor por defecto

    def dispatch(self, request):         # 3. uno o pocos métodos con UNA responsabilidad
        if request["user"] is None:
            return f"302 → {self.login_url}"
        return super().dispatch(request) # 4. si sobrescribe un método, llama a super()
```

1. **No hereda de la clase con la que se va a combinar.** `LoginMixin` no hereda de `Vista`: así se puede mezclar con cualquier vista.
2. **Atributos de configuración.** La clase que usa el *mixin* los sobrescribe para personalizarlo, sin tocar el *mixin*. Es exactamente lo que haces en Django con `login_url`, `permission_required` o `paginate_by`.
3. **Una sola responsabilidad.** Si tu *mixin* hace login **y** logs **y** caché, son tres *mixins*.
4. **`super()`** para pasar el turno a la siguiente clase (lo vemos abajo). Sin él, la cadena se corta.

#### Los dos tipos de *mixin*

**Tipo 1: añaden métodos nuevos.** Es el caso fácil: el *mixin* aporta un método que la clase no tenía. No hay conflicto con nadie, el orden da igual.

```python
class JsonMixin:
    def to_json(self) -> str:
        return json.dumps(vars(self))    # vars(self): los atributos del objeto como dict

class Libro(JsonMixin):
    def __init__(self, titulo): self.titulo = titulo

class Socio(JsonMixin):
    def __init__(self, nombre): self.nombre = nombre

Libro("Dune").to_json()   # '{"titulo": "Dune"}'
Socio("Ana").to_json()    # '{"nombre": "Ana"}'  ← el mismo código, escrito una vez
```

Fíjate en que `JsonMixin` usa `self` sin saber qué clase será. Esa es su "dependencia": funciona con cualquier objeto que tenga atributos.

**Tipo 2: envuelven un método que ya existe.** Es el caso de Django. El *mixin* define un método **con el mismo nombre** que la clase base (`dispatch`), hace algo **antes** o **después**, y llama a `super()` para que siga la cadena:

```python
class LogMixin:
    def dispatch(self, request):
        respuesta = super().dispatch(request)   # primero deja trabajar al resto...
        print(f"[log] {respuesta}")             # ...y después hace lo suyo
        return respuesta
```

Aquí **el orden importa muchísimo**, y por eso existe el resto de esta sección.

#### Cómo se usa: la regla de oro

```python
class Perfil(LogMixin, LoginMixin, Vista):
    #        ^^^^^^^^^^^^^^^^^^^^  ^^^^^
    #        mixins a la IZQUIERDA  clase "real" a la DERECHA, la última
    login_url = "/cuentas/entrar/"   # personalizas un mixin con un atributo
```

Python recorre la lista **de izquierda a derecha** (ese recorrido es el MRO; cuando las bases tienen padres propios, se intercalan, como verás más abajo). Cada *mixin* hace lo suyo y llama a `super()`, que pasa al siguiente. La clase real (`Vista`) es la última y **no** llama a `super()`: es la que responde de verdad.

```text
Perfil().dispatch(request)
   │
   ▼
LogMixin.dispatch     → llama a super() ──┐   (y al volver, imprime el log)
                                          ▼
LoginMixin.dispatch   → ¿hay usuario? no → devuelve 302 (corta aquí)
                        sí → llama a super() ──┐
                                               ▼
Vista.dispatch        → devuelve "200 hola ana" (fin de la cadena)
```

> ⚠️ **`super()` no es "mi padre".** `LoginMixin` no tiene padre, y aun así su `super()` lleva a `Vista`. `super()` significa "**la siguiente clase en el MRO del objeto real**". Por eso un *mixin* solo funciona cuando lo combinas: el que decide qué hay "después" es la clase final (`Perfil`), no el *mixin*.

#### Pruébalo: dos *mixins* de cada tipo

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-mixins/`. Crea `mixins.py` con este código y ejecútalo. Python puro, sin instalar nada.

```bash
python3 mixins.py
```

```python
# mixins.py
import json

# ── Tipo 1: el mixin AÑADE métodos nuevos ─────────────────────────
class JsonMixin:
    def to_json(self) -> str:
        return json.dumps(vars(self), ensure_ascii=False)

class ReprMixin:
    def __repr__(self) -> str:
        campos = ", ".join(f"{k}={v!r}" for k, v in vars(self).items())
        return f"{type(self).__name__}({campos})"

class Libro(JsonMixin, ReprMixin):
    def __init__(self, titulo, paginas):
        self.titulo = titulo
        self.paginas = paginas

class Socio(JsonMixin, ReprMixin):
    def __init__(self, nombre):
        self.nombre = nombre

print(Libro("Dune", 600).to_json())
print(Socio("Ana"))

# ── Tipo 2: el mixin ENVUELVE un método que está más adelante ─────
class Vista:
    def dispatch(self, request) -> str:
        return f"200 hola {request['user']}"

class LoginMixin:
    login_url = "/login/"                    # configurable desde la subclase

    def dispatch(self, request) -> str:
        if request["user"] is None:
            return f"302 → {self.login_url}"
        return super().dispatch(request)     # pasa el turno al siguiente del MRO

class LogMixin:
    def dispatch(self, request) -> str:
        respuesta = super().dispatch(request)
        print(f"  [log] {request['user']} → {respuesta}")
        return respuesta

class Perfil(LogMixin, LoginMixin, Vista):
    login_url = "/cuentas/entrar/"           # personaliza el mixin sin tocarlo

print([c.__name__ for c in Perfil.__mro__])
print(Perfil().dispatch({"user": "ana"}))
print(Perfil().dispatch({"user": None}))

# ── Un mixin solo no funciona ──────────────────────────────────────
try:
    LoginMixin().dispatch({"user": "ana"})
except AttributeError as e:
    print("Error:", e)
```

```text
{"titulo": "Dune", "paginas": 600}
Socio(nombre='Ana')
['Perfil', 'LogMixin', 'LoginMixin', 'Vista', 'object']
  [log] ana → 200 hola ana
200 hola ana
  [log] None → 302 → /cuentas/entrar/
302 → /cuentas/entrar/
Error: 'super' object has no attribute 'dispatch'
```

Lo que tienes que ver:

- **`Libro` y `Socio` no comparten padre**, pero los dos tienen `to_json()` y `__repr__`: el código está escrito una vez.
- **El MRO es la lista de izquierda a derecha** que escribiste en `class Perfil(...)`, más `object` al final.
- **`LogMixin` registra incluso el 302**: va el primero, así que envuelve a todos los de detrás, también la respuesta de `LoginMixin`.
- **`login_url` de `Perfil` gana** al de `LoginMixin`: `self.login_url` busca primero en la clase del objeto.
- **`LoginMixin` solo revienta**: su `super()` es `object`, que no tiene `dispatch`. Un *mixin* necesita algo detrás.

> 💡 VS Code (Pylance) marcará en rojo el `super().dispatch(...)` de los *mixins*: analiza `LoginMixin` aislado y ve que detrás solo hay `object`. Es el mismo motivo del último punto, pero el *linter* no sabe con qué lo combinarás. Se ejecuta bien; si quieres silenciarlo, añade al final de la línea `# pyright: ignore[reportAttributeAccessIssue]`.

#### Cuándo **no** usar un *mixin*

- **Si la clase tiene sentido sola**, no es un *mixin*: es herencia normal.
- **Si necesita guardar estado propio complejo** o tiene su propio `__init__` con argumentos, probablemente es mejor la **composición**: un atributo `self.exportador = ExportadorJson()` en vez de heredar.
- **Si para entender una clase tienes que abrir siete *mixins***, te has pasado. Dos o tres por clase es lo normal.

#### Los *mixins* de Django que usarás

| *Mixin* | Qué aporta | Se configura con |
|---|---|---|
| `LoginRequiredMixin` | Redirige al login si no hay usuario | `login_url`, `redirect_field_name` |
| `PermissionRequiredMixin` | 403 si el usuario no tiene el *permission* | `permission_required` |
| `UserPassesTestMixin` | 403 si tu función `test_func()` devuelve `False` | El método `test_func()` |
| `SuccessMessageMixin` | Mensaje "Guardado correctamente" tras un formulario | `success_message` |
| `ContextMixin` (por dentro de las CBV) | Construye el contexto de la plantilla | `extra_context`, `get_context_data()` |

Todos siguen la anatomía de arriba: pequeños, con atributos de configuración, y llamando a `super()`. Con eso ya puedes leer el resto de la sección, que mira el MRO con más detalle.

### Varios *mixins* a la vez: el MRO en detalle

Python permite heredar de varias clases. El orden en que busca un método es el **MRO** (*Method Resolution Order*), calculado con el algoritmo C3, que garantiza dos cosas: una clase va siempre antes que sus padres, y las bases conservan el orden en que las escribiste. Se consulta con `Clase.__mro__`.

```python
class Base:
    def procesar(self):
        return ["Base"]

class LogMixin:
    def procesar(self):
        return ["Log"] + super().procesar()

class CacheMixin:
    def procesar(self):
        return ["Cache"] + super().procesar()

class Vista(LogMixin, CacheMixin, Base):
    pass

Vista().procesar()   # ['Log', 'Cache', 'Base']
[c.__name__ for c in Vista.__mro__]
# ['Vista', 'LogMixin', 'CacheMixin', 'Base', 'object']
```

Claves:

1. **`super()` no llama "al padre"**: llama a la **siguiente clase del MRO**. Por eso `LogMixin` (que no hereda de nadie) puede llamar a `super().procesar()` y acaba en `CacheMixin`.
2. Un ***mixin*** es una clase pequeña que aporta un comportamiento concreto y está pensada para combinarse. No funciona sola.
3. **Los *mixins* van a la izquierda** y la clase base "real" a la derecha. El primero de la lista es el primero en ejecutarse.

Así se componen las *class-based views* (CBV) de Django:

```python
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import ListView

class PrestamosVencidos(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    permission_required = "prestamos.view_prestamo"
    ...

[c.__name__ for c in PrestamosVencidos.__mro__]
# ['PrestamosVencidos', 'LoginRequiredMixin', 'PermissionRequiredMixin', 'AccessMixin',
#  'ListView', 'MultipleObjectTemplateResponseMixin', 'TemplateResponseMixin',
#  'BaseListView', 'MultipleObjectMixin', 'ContextMixin', 'View', 'object']
```

Aquí se ven las dos reglas de C3. Los dos *mixins* heredan de `AccessMixin`, así que esa clase va detrás de ambos, no justo detrás del primero. Y `ListView` arrastra a sus antepasados (`MultipleObjectMixin`, `ContextMixin`…), que se colocan antes de `View`. Es la lista que leerás en el módulo 04.

`LoginRequiredMixin.dispatch()` comprueba el login y llama a `super().dispatch()`, que va a `PermissionRequiredMixin.dispatch()`, que comprueba el *permission* y llama a `super().dispatch()`, que llega a `ListView`. Si pones `ListView` primero, los *mixins* nunca se ejecutan.

> 💡 En el módulo 04 abriremos el código fuente de las CBV y verás este *pattern* por todas partes.

---

## 5. *Descriptors* (por qué `libro.autor` hace una *query*)

### Qué es un *descriptor*, desde cero

#### Paso 0: qué pasa normalmente cuando lees un atributo

Cada objeto guarda sus atributos en un diccionario, `obj.__dict__` (lo ves con `vars(obj)`):

```python
class Socio:
    def __init__(self, nombre):
        self.nombre = nombre

s = Socio("Ana")
vars(s)      # {'nombre': 'Ana'}
s.nombre     # Python busca "nombre" en ese diccionario → 'Ana'
```

Leer `s.nombre` es, en el caso normal, **mirar un diccionario**. No se ejecuta nada tuyo.

#### El problema: quiero que se ejecute código al leer o escribir un atributo

Quieres que `multa.importe` y `multa.dias` **no acepten negativos**. La primera herramienta que conoces es `@property` (§3):

```python
class Multa:
    @property
    def importe(self):
        return self._importe

    @importe.setter
    def importe(self, valor):
        if valor < 0:
            raise ValueError("importe no puede ser negativo")
        self._importe = valor

    # …y ahora copia las mismas 8 líneas para `dias`, y para `paginas` en Libro…
```

Funciona, pero **la lógica no se puede reutilizar**: una `property` sirve para un atributo de una clase. Con diez campos validados, diez copias.

Lo que quieres es escribir la regla "no negativo" **una vez**, como una pieza, y ponerla en cualquier atributo de cualquier clase:

```python
class Multa:
    importe = Positivo()   # ← la regla, enchufada al atributo
    dias = Positivo()
```

Esa pieza (`Positivo`) es un *descriptor*. Y te sonará: es **exactamente** la forma de un *model* de Django (`titulo = models.CharField()`).

#### La definición

Un ***descriptor*** es un objeto que se pone **como atributo de una clase** y que tiene un método `__get__` (y opcionalmente `__set__`). Cuando alguien lee ese atributo **desde un objeto**, Python no devuelve el descriptor: **llama a su `__get__`** y devuelve lo que este devuelva.

Dicho corto: **un descriptor convierte "leer un atributo" en "llamar a una función"**.

La analogía: un atributo normal es un **cajón**, abres y coges lo que hay. Un descriptor es una **ventanilla**: pides el dato y alguien detrás (el descriptor) decide qué darte, si mirar en un archivo, ir a buscarlo al almacén (la base de datos) o negarse.

| | Atributo normal | *Descriptor* |
|---|---|---|
| Dónde se define | En `__init__`: `self.x = …` | En el **cuerpo de la clase**: `x = MiDescriptor()` |
| Qué pasa al leer `obj.x` | Python mira `obj.__dict__` | Python llama a `MiDescriptor.__get__` |
| Qué pasa al escribir `obj.x = v` | Se guarda en `obj.__dict__` | Python llama a `MiDescriptor.__set__` (si existe) |
| Cuántos hay | Uno por objeto | **Uno por clase**, compartido por todos los objetos |
| Ejemplo en Django | Un atributo tuyo en una *view* | `libro.autor`, `libro.titulo`, `@cached_property` |

#### Anatomía de un *descriptor*

```python
class Positivo:
    def __set_name__(self, owner, name):        # 1. se llama UNA vez, al crear la clase
        self.nombre = name                      #    name = "importe"; owner = Multa

    def __get__(self, obj, objtype=None):       # 2. se llama al LEER multa.importe
        if obj is None:                         # 3. leído desde la clase (Multa.importe)
            return self
        return obj.__dict__[self.nombre]        # 4. el valor se guarda en el OBJETO

    def __set__(self, obj, valor):              # 5. se llama al ESCRIBIR multa.importe = v
        if valor < 0:
            raise ValueError(f"{self.nombre} no puede ser negativo: {valor}")
        obj.__dict__[self.nombre] = valor
```

1. **`__set_name__(owner, name)`**: Python te dice en qué clase te han puesto y con qué nombre. Así el mismo `Positivo` sabe si es `importe` o `dias` y puede dar errores con el nombre correcto.
2. **`__get__(obj, objtype)`**: `obj` es **el objeto** desde el que se lee (`multa`), `objtype` su clase (`Multa`). Lo que devuelvas es lo que verá quien escribió `multa.importe`.
3. **`if obj is None: return self`**: si se lee desde la clase (`Multa.importe`) no hay objeto. Por convención se devuelve el propio descriptor. Por eso en Django `Libro.autor` te da el descriptor y `libro.autor` te da el autor.
4. **El valor vive en el objeto, no en el descriptor.** Esta es la regla más importante (abajo verás por qué).
5. **`__set__(obj, valor)`**: opcional. Si existe, intercepta las asignaciones, también la de `__init__`.

> ⚠️ **El descriptor es uno solo para toda la clase.** `importe = Positivo()` se ejecuta una vez, al definir `Multa`. Todas las multas comparten ese mismo objeto `Positivo`. Si guardas el valor en `self` (el descriptor), **todas las multas tendrán el mismo importe**. Guárdalo siempre en `obj`.

#### Los dos tipos de *descriptor*

**Tipo 1: *data descriptor*, con `__get__` y `__set__`.** Controla la lectura **y** la escritura. Manda siempre: aunque el objeto tenga una clave con el mismo nombre en su `__dict__`, Python llama al descriptor. Así funciona `Positivo`, y así funciona `@property`.

**Tipo 2: *non-data descriptor*, solo con `__get__`.** Solo controla la lectura, y **cede el paso** al `__dict__` del objeto: si el objeto ya tiene ese nombre guardado, Python lo usa directamente y el descriptor ni se entera. Suena a detalle técnico, pero es un truco muy útil: el descriptor calcula el valor la primera vez, lo guarda en `obj.__dict__` con el **mismo nombre**, y a partir de ahí Python ya no lo llama. Es una *cache* gratis. Así funciona `@cached_property`.

El orden completo en que Python busca `obj.x`:

```text
obj.x
  │
  ├─ 1. ¿Hay un DATA descriptor "x" en la clase?   → sí: llama a su __get__ (fin)
  │
  ├─ 2. ¿Hay "x" en obj.__dict__?                  → sí: devuelve ese valor (fin)
  │
  ├─ 3. ¿Hay un NON-DATA descriptor "x" en la clase? → sí: llama a su __get__ (fin)
  │
  ├─ 4. ¿Hay un atributo normal "x" en la clase?   → sí: lo devuelve (fin)
  │
  └─ 5. AttributeError
```

> 💡 **Ya usas *descriptors* sin saberlo.** Los métodos son *non-data descriptors*: `libro.prestar` no es la función tal cual, es lo que devuelve el `__get__` de la función, un *bound method* con `self` ya puesto. Por eso no escribes `Libro.prestar(libro)`. `property`, `classmethod` y `staticmethod` también son *descriptors*.

#### Cómo los usa Django: `libro.autor` y el N+1

```python
class Libro(models.Model):
    autor = models.ForeignKey(Autor, on_delete=models.CASCADE)
```

Al crear la clase, Django **sustituye** `autor` por un descriptor, `ForwardManyToOneDescriptor`. En la base de datos, la tabla `libro` solo tiene la columna `autor_id`. Cuando lees `libro.autor`:

```text
libro.autor
   │
   ▼
ForwardManyToOneDescriptor.__get__(libro)
   │
   ├─ ¿El autor ya está en la cache del objeto?  → sí: lo devuelve, 0 queries
   │
   └─ no: SELECT * FROM autor WHERE id = libro.autor_id
          lo guarda en la cache del objeto (libro._state.fields_cache)
          y lo devuelve
```

Por eso pasa esto:

```python
for libro in Libro.objects.all():     # 1 query: SELECT * FROM libro
    print(libro.autor.nombre)         # +1 query POR CADA libro (cada uno tiene su cache vacía)
# 100 libros → 1 + 100 = 101 queries: el problema N+1
```

El código parece leer un atributo; en realidad el descriptor está lanzando un `SELECT` en cada vuelta. Y la solución:

```python
for libro in Libro.objects.select_related("autor"):   # 1 query con JOIN: libro + autor
    print(libro.autor.nombre)                         # 0 queries: la cache ya está llena
```

`select_related` no cambia el descriptor: **rellena su *cache* por adelantado** con un `JOIN`. Cuando el descriptor mira, el autor ya está y no consulta. Lo verás a fondo en el módulo 09.

#### Pruébalo: un validador, el error típico, una *ForeignKey* de juguete y `cached_property`

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-descriptores/`. Crea `descriptores.py` con este código y ejecútalo. Python puro, sin instalar nada.

```bash
python3 descriptores.py
```

```python
# descriptores.py
from functools import cached_property

# ── 1. Un validador reutilizable (descriptor con __get__ y __set__) ──
class Positivo:
    def __set_name__(self, owner, name):
        self.nombre = name                       # "importe", "dias"…

    def __get__(self, obj, objtype=None):
        if obj is None:                          # leído desde la clase: Multa.importe
            return self
        return obj.__dict__[self.nombre]         # el valor vive en el OBJETO

    def __set__(self, obj, valor):
        if valor < 0:
            raise ValueError(f"{self.nombre} no puede ser negativo: {valor}")
        obj.__dict__[self.nombre] = valor

class Multa:
    importe = Positivo()
    dias = Positivo()

    def __init__(self, importe, dias):
        self.importe = importe                   # ← esto ya llama a Positivo.__set__
        self.dias = dias

m = Multa(5, 3)
print("1.", m.importe, m.dias, vars(m))
try:
    m.dias = -1
except ValueError as e:
    print("   Error:", e)
print("  ", type(Multa.__dict__["importe"]).__name__)

# ── 2. El error típico: guardar el valor en el descriptor ──
class Compartido:
    def __get__(self, obj, objtype=None):
        return self.valor
    def __set__(self, obj, valor):
        self.valor = valor                       # ✗ self es el descriptor, uno por CLASE

class Socio:
    nombre = Compartido()

a, b = Socio(), Socio()
a.nombre = "Ana"
b.nombre = "Luis"
print("2.", a.nombre, b.nombre)

# ── 3. Una ForeignKey de juguete: el N+1 y select_related ──
consultas = 0

class ForeignKey:
    def __set_name__(self, owner, name):
        self.cache = f"_{name}_cache"

    def __get__(self, obj, objtype=None):
        global consultas
        if obj is None:
            return self
        if self.cache not in obj.__dict__:      # primera lectura: va a la base de datos
            consultas += 1
            print(f"   SELECT * FROM autor WHERE id = {obj.autor_id}")
            obj.__dict__[self.cache] = f"Autor #{obj.autor_id}"
        return obj.__dict__[self.cache]          # siguientes: de la cache

class Libro:
    autor = ForeignKey()
    def __init__(self, autor_id):
        self.autor_id = autor_id

print("3. Sin select_related:")
print("   SELECT * FROM libro")
consultas = 1
libros = [Libro(autor_id=i) for i in (1, 2, 3)]
for libro in libros:
    libro.autor
for libro in libros:
    libro.autor                                  # segunda vuelta: ninguna query
print(f"   consultas: {consultas}")

print("   Con select_related:")
print("   SELECT * FROM libro JOIN autor ON …")    # una sola query trae los dos
consultas = 1
libros = [Libro(autor_id=i) for i in (1, 2, 3)]
for libro in libros:
    libro.__dict__["_autor_cache"] = f"Autor #{libro.autor_id}"
for libro in libros:
    libro.autor
print(f"   consultas: {consultas}")

# ── 4. cached_property: un descriptor que se "borra" a sí mismo ──
class Informe:
    @cached_property
    def total(self):
        print("   calculando…")
        return 42

i = Informe()
print("4.", vars(i))
print("  ", i.total)                             # 1ª lectura: ejecuta el método
print("  ", i.total, vars(i))                    # 2ª: ya está en el __dict__
```

```text
1. 5 3 {'importe': 5, 'dias': 3}
   Error: dias no puede ser negativo: -1
   Positivo
2. Luis Luis
3. Sin select_related:
   SELECT * FROM libro
   SELECT * FROM autor WHERE id = 1
   SELECT * FROM autor WHERE id = 2
   SELECT * FROM autor WHERE id = 3
   consultas: 4
   Con select_related:
   SELECT * FROM libro JOIN autor ON …
   consultas: 1
4. {}
   calculando…
   42
   42 {'total': 42}
```

Lo que tienes que ver:

- **1. `self.importe = importe` en `__init__` ya pasa por el validador.** Los valores acaban en `vars(m)` (el objeto), y en la clase lo que hay es el descriptor `Positivo`. Un solo `Positivo` sirve para `importe` y para `dias` gracias a `__set_name__`.
- **2. Ana se convierte en Luis.** El valor se guardó en el descriptor, que es uno para toda la clase: el segundo socio pisa al primero.
- **3. `libro.autor` parece un atributo y lanza un `SELECT`.** Sin `select_related`: 1 + 3 = 4 *queries* (el N+1). La segunda vuelta no consulta: la *cache* ya está. Con `select_related`, la *cache* se llena antes y basta una.
- **4. `cached_property` calcula una sola vez.** Antes de leer, el `__dict__` está vacío; después tiene `total`. Como es un *non-data descriptor*, el `__dict__` del objeto gana y Python ya no lo llama.

#### Cuándo **no** escribir un *descriptor*

- **Si es un solo atributo de una sola clase**, usa `@property`: es un descriptor ya hecho y se lee mejor.
- **Si solo quieres un valor calculado una vez**, usa `@cached_property`: no lo reinventes.
- **Si la validación es de un *model* de Django**, usa los `validators` del *field* o `clean()` (módulos 05 y 06). Escribir tu propio descriptor tiene sentido en librerías o en código Python fuera de Django, no en el día a día.

En la práctica **leerás muchos más *descriptors* de los que escribirás**. Lo importante es reconocerlos: cuando un atributo "hace cosas" (una *query*, un cálculo, una validación), hay un descriptor detrás.

#### Los *descriptors* de Django que usarás

| Lo que escribes | Descriptor que hay detrás | Qué hace al leerlo |
|---|---|---|
| `libro.autor` (*ForeignKey*) | `ForwardManyToOneDescriptor` | `SELECT` del autor si no está en *cache* |
| `autor.libro_set` (relación inversa) | `ReverseManyToOneDescriptor` | Devuelve un *manager* para consultar sus libros |
| `libro.etiquetas` (*ManyToMany*) | `ManyToManyDescriptor` | Devuelve un *manager* de la relación |
| `libro.titulo` (*field* normal) | `DeferredAttribute` | Si lo excluiste con `.only()`/`.defer()`, hace un `SELECT` para traerlo |
| `@cached_property` en una *view* o *model* | `cached_property` | Calcula una vez y lo guarda en el objeto |
| `@property` en un *model* | `property` | Ejecuta tu método en cada lectura |

---

## 6. *Metaclasses* (solo para entenderlas)

Una *metaclass* es "la clase de una clase": controla cómo se **crea** la clase. Django usa `ModelBase` como *metaclass* de `models.Model`. Cuando escribes:

```python
class Libro(models.Model):
    titulo = models.CharField(max_length=200)
```

`ModelBase` recoge los *fields*, crea `Libro._meta`, añade `Libro.objects` (el *manager*), registra el *model* en la app… todo **al definir la clase**, antes de crear ninguna instancia. No vas a escribir *metaclasses*, pero saber que existen explica por qué los *models* "aparecen" con atributos que no declaraste. Una de juguete, para verlo:

```python
class ModelBase(type):
    def __new__(mcs, name, bases, attrs):
        print("creando", name)
        cls = super().__new__(mcs, name, bases, attrs)
        cls.objects = f"Manager de {name}"
        return cls

class Libro(metaclass=ModelBase):
    pass

print(Libro.objects)
```

```text
creando Libro
Manager de Libro
```

"creando Libro" sale **al definir la clase**, sin crear ningún objeto: es justo cuando `ModelBase` de Django añade `objects` y `_meta`.

---

## 7. Excepciones y *context managers*

### Antes: excepciones en Python (`try`, `except`, `else`, `finally`)

Un *context manager* existe para que algo se ejecute **aunque haya una excepción**. Así que antes conviene tener claro qué es una excepción y qué hace cada bloque de `try`.

#### Qué es una excepción

Una ***exception*** es un objeto que Python **lanza** (*raise*) cuando algo no puede seguir: dividir entre 0, leer una clave que no está en un `dict`, convertir `"cuatro"` en `int`. Al lanzarse, la función se **corta** en esa línea y la excepción **sube** por la cadena de llamadas (*call stack*): primero a quien llamó a la función, luego a quien llamó a esa, y así hasta que alguien la **captura** (*catch*). Si nadie la captura, el programa termina y enseña el *traceback*.

La analogía: es una **alarma de incendios**. Quien la oye primero y sabe qué hacer, la atiende. Si nadie sabe, se desaloja el edificio entero.

#### Los cuatro bloques

```python
try:
    ...          # lo que puede fallar
except ValueError as e:
    ...          # solo si el try lanzó un ValueError (o una hija)
else:
    ...          # solo si el try NO lanzó nada
finally:
    ...          # siempre: con error, sin error, con return, con break
```

| Bloque | Cuándo se ejecuta | Para qué |
|---|---|---|
| `try` | Siempre, hasta la línea que falle | Envolver **lo que puede fallar**, y nada más |
| `except X` | Si el `try` lanzó una `X` (o una subclase de `X`) | Recuperarte, traducir el error, o apuntarlo y relanzarlo |
| `else` | Si el `try` terminó **sin** excepción | Lo que va después del éxito, **fuera** de la protección del `except` |
| `finally` | **Siempre**, al salir, pase lo que pase | Cerrar, liberar, deshacer: lo que no puede quedarse a medias |

Solo `try` es obligatorio, acompañado de al menos un `except` o un `finally`. `else` necesita algún `except` delante.

El orden de ejecución, en los dos casos:

```text
Sin error:  try (entero) → else → finally
Con error:  try (hasta la línea que falla) → except que encaje → finally
```

Y si ningún `except` encaja, se ejecuta el `finally` y la excepción **sigue subiendo**.

#### `except`: cuál captura

- **Gana el primero que encaja**, de arriba abajo. Pon los concretos antes que los generales: un `except Exception` arriba del todo se queda con todo y los de debajo no se ejecutan nunca.
- **"Encaja" incluye las hijas.** `except LookupError` captura `KeyError` e `IndexError`, porque heredan de ella. Por eso una jerarquía de excepciones propias (más abajo) permite capturarlas todas con un solo `except`.
- **Varias a la vez, con una tupla**: `except (KeyError, ValueError) as e:`.
- **`as e`** te da el objeto: `str(e)` es el mensaje y `type(e).__name__` el nombre.
- **`except Exception`, no `except:` a secas.** El `except:` sin nada (y `except BaseException`) captura también `KeyboardInterrupt` (Ctrl+C) y `SystemExit` (`sys.exit()`), que heredan de `BaseException` y no de `Exception` precisamente para que un `except Exception` no las pare.

```text
BaseException
 ├── KeyboardInterrupt, SystemExit   ← no las captures
 └── Exception                       ← todo lo demás hereda de aquí
      ├── ValueError
      ├── LookupError
      │    ├── KeyError
      │    └── IndexError
      └── ErrorDeDominio             ← las tuyas, también aquí
```

#### `else`: para qué existe

Parece que sobra: lo que va en el `else` podría ir al final del `try`. La diferencia es que **lo que está en el `try` queda protegido por el `except`**, y a veces no quieres eso:

```python
try:
    unidades = stock[producto]
    return config["minimo_stock"] - unidades   # ✗ errata: la clave es "minimo"
except KeyError:
    return "producto no encontrado"            # ✗ responde esto también por la errata
```

El `except KeyError` estaba pensado para el producto que no existe, pero también se come el `KeyError` de la errata. El programa contesta "producto no encontrado" para un producto que sí existe, y nadie se entera del fallo. Con `else`, el `try` envuelve solo la línea que puede fallar por el dato:

```python
try:
    unidades = stock[producto]                 # lo que puede fallar
except KeyError:
    return "producto no encontrado"
else:
    return config["minimo_stock"] - unidades   # un error aquí sube y se ve
```

La regla: **el `try`, lo más pequeño posible**. El `else` es donde va lo que viene después y no tiene que ver con ese error.

#### `finally`: siempre, también con `return`

El `finally` se ejecuta aunque el `try` o el `except` hagan `return`: primero se calcula el valor que se va a devolver, luego corre el `finally` y después la función sale con ese valor. Es lo que lo hace fiable para cerrar recursos (lo verás en el problema de la conexión, justo abajo).

Lo que **no** debes hacer es un `return` **dentro** del `finally`: gana a cualquier otro `return` y, si había una excepción subiendo, **se la traga** sin dejar rastro. Desde Python 3.14 es un `SyntaxWarning` ([PEP 765](https://peps.python.org/pep-0765/)). Lo mismo con `break` y `continue`.

#### Lanzar y relanzar

| Escribes | Qué hace | Cuándo |
|---|---|---|
| `raise ValueError("mensaje")` | Lanza una excepción nueva | Algo no puede seguir |
| `raise` (a secas, dentro de un `except`) | Relanza **la misma** excepción, con su *traceback* original | Apuntas el error en el *log* y dejas que siga subiendo |
| `raise NuevaError(...) from e` | Lanza otra excepción y guarda la original en `__cause__` | **Traducir**: de un error técnico (`InvalidOperation`) a uno que tu código entiende (`ImportacionFallida`) |
| `raise NuevaError(...) from None` | Lanza otra y **oculta** la original en el *traceback* | Cuando la original no aporta nada a quien lo lea |

Con `from e`, el *traceback* enseña las dos, unidas por *"The above exception was the direct cause of the following exception"*. Sin `from`, si lanzas dentro de un `except`, Python también enseña las dos, pero con *"During handling of the above exception, another exception occurred"*: parece que tu `except` tiene un bug.

#### Excepciones propias

Una excepción propia es una clase que hereda de `Exception`. Suele bastar con una línea, y puede llevar datos:

```python
class ErrorDeDominio(Exception):
    """Base de los errores de negocio."""

class SaldoInsuficiente(ErrorDeDominio):
    def __init__(self, saldo, importe):
        super().__init__(f"saldo {saldo} €, necesitas {importe} €")
        self.saldo = saldo
        self.importe = importe
```

La clase base común permite capturarlas todas con `except ErrorDeDominio`, y las hijas, una a una. Es lo que hará el curso en el módulo 38: los *services* lanzan *domain exceptions* que heredan de `ErrorDeDominio`, y un único *exception handler* de DRF las traduce a HTTP.

#### Pruébalo: el orden, el `else`, el `return` en `finally`, relanzar y excepciones propias

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-excepciones/`. Crea `excepciones.py` con este código y ejecútalo. Python puro, sin instalar nada.

```bash
python3 excepciones.py
```

```python
# excepciones.py
from decimal import Decimal, InvalidOperation

# ── 1. El orden: qué bloques se ejecutan en cada caso ──
def dividir(a, b):
    try:
        resultado = a / b
    except ZeroDivisionError:
        print("   except: no se puede dividir entre 0")
        return None
    else:
        print("   else: ha ido bien")
        return resultado
    finally:
        print("   finally: siempre, también después del return")

print("1. Sin error:")
print("   devuelve", dividir(10, 2))
print("   Con error:")
print("   devuelve", dividir(10, 0))

# ── 2. Gana el primer except que encaja: de lo concreto a lo general ──
def convertir(texto):
    try:
        return int(texto)
    except ValueError:
        return "ValueError: no es un número"
    except Exception as e:
        return f"otra cosa: {type(e).__name__}"

print("2. Qué except captura:")
print("  ", convertir("412"))
print("  ", convertir("cuatro"))
print("  ", convertir(None))                     # TypeError: lo coge el general

# ── 3. Para qué existe else: el try envuelve SOLO lo que puede fallar ──
stock = {"pan": 3}
config = {"minimo": 5}

def faltan_mal(producto):
    try:
        unidades = stock[producto]
        return config["minimo_stock"] - unidades  # ✗ errata: la clave es "minimo"
    except KeyError:
        return "producto no encontrado"          # ✗ y el except se come la errata

def faltan_bien(producto):
    try:
        unidades = stock[producto]               # solo lo que puede fallar
    except KeyError:
        return "producto no encontrado"
    else:
        return config["minimo_stock"] - unidades  # la misma errata, fuera del try

print("3. try demasiado grande:")
print("   mal: ", faltan_mal("pan"))
try:
    faltan_bien("pan")
except KeyError as e:
    print("   bien: KeyError", e, "→ la errata se ve")

# ── 4. return dentro de finally: gana y se traga la excepción ──
def siempre_cero():
    try:
        raise ValueError("este error se pierde")
    finally:
        return 0                                 # ✗ no lo hagas

print("4. return en finally:")
print("   devuelve", siempre_cero(), "y el ValueError ha desaparecido")

# ── 5. Relanzar: raise a secas y raise ... from e ──
class ImportacionFallida(Exception):
    pass

def leer_importe(fila, texto):
    try:
        return Decimal(texto)
    except InvalidOperation as e:
        raise ImportacionFallida(f"fila {fila}: importe {texto!r} no válido") from e

def con_log(fila, texto):
    try:
        return leer_importe(fila, texto)
    except ImportacionFallida:
        print("   (apunto el error en el log)")
        raise                                    # la MISMA excepción, sigue subiendo

print("5. Traducir y relanzar:")
try:
    con_log(7, "12,50")
except ImportacionFallida as e:
    print("  ", e)
    print("   causa:", type(e.__cause__).__name__)

# ── 6. Excepciones propias: una jerarquía y un except para todas ──
class ErrorDeDominio(Exception):
    """Base de los errores de negocio."""

class SaldoInsuficiente(ErrorDeDominio):
    def __init__(self, saldo, importe):
        super().__init__(f"saldo {saldo} €, necesitas {importe} €")
        self.saldo = saldo
        self.importe = importe

def pagar(saldo, importe):
    if importe > saldo:
        raise SaldoInsuficiente(saldo, importe)
    return saldo - importe

print("6. Excepciones propias:")
for importe in (30, 80):
    try:
        nuevo = pagar(50, importe)
    except ErrorDeDominio as e:                  # coge cualquier hija
        print(f"   {type(e).__name__}: {e} (faltan {e.importe - e.saldo} €)")
    else:
        print("   pagado, quedan", nuevo, "€")

# ── 7. except Exception no coge Ctrl+C ──
print("7. Exception frente a BaseException:")
try:
    try:
        raise KeyboardInterrupt                  # lo que lanza Python con Ctrl+C
    except Exception:
        print("   ✗ esto no se imprime")
except BaseException as e:
    print("   pasa de largo:", type(e).__name__, "no es una Exception")
```

Salida:

```text
1. Sin error:
   else: ha ido bien
   finally: siempre, también después del return
   devuelve 5.0
   Con error:
   except: no se puede dividir entre 0
   finally: siempre, también después del return
   devuelve None
2. Qué except captura:
   412
   ValueError: no es un número
   otra cosa: TypeError
3. try demasiado grande:
   mal:  producto no encontrado
   bien: KeyError 'minimo_stock' → la errata se ve
4. return en finally:
   devuelve 0 y el ValueError ha desaparecido
5. Traducir y relanzar:
   (apunto el error en el log)
   fila 7: importe '12,50' no válido
   causa: InvalidOperation
6. Excepciones propias:
   pagado, quedan 20 €
   SaldoInsuficiente: saldo 50 €, necesitas 80 € (faltan 30 €)
7. Exception frente a BaseException:
   pasa de largo: KeyboardInterrupt no es una Exception
```

Lo que tienes que ver:

- **1. El `finally` sale en los dos casos, y antes del "devuelve".** Corre al salir de la función, después de calcular el `return` y antes de que quien llamó reciba el valor. Sin error se ejecuta el `else`; con error, el `except`, y el `else` no.
- **2. Cada error, a su `except`.** `None` no es un texto: `int(None)` lanza `TypeError`, que no es `ValueError`, y lo coge el `except Exception`. Si pusieras el general primero, "ValueError" no saldría nunca.
- **3. La versión "mal" miente.** El pan existe, pero responde "producto no encontrado" porque el `except` se comió el `KeyError` de la errata. La versión con `else` deja que la errata suba y se vea.
- **4. El `ValueError` no aparece por ningún lado.** El `return 0` del `finally` lo ha tapado. Con Python 3.14 o posterior verás además un `SyntaxWarning` al arrancar el script.
- **5. Primero el log, luego el error.** `raise` a secas deja seguir la misma excepción, y `from e` guarda la original: `__cause__` es la `InvalidOperation` de `Decimal("12,50")` (con coma no es un número válido).
- **6. Un `except` para toda la familia.** `except ErrorDeDominio` captura `SaldoInsuficiente`, y como la excepción lleva `saldo` e `importe`, puedes calcular cuánto falta. Con 30 € no hay error y se ejecuta el `else`.
- **7. `except Exception` no para Ctrl+C.** El `KeyboardInterrupt` pasa de largo y solo lo coge el `except BaseException` de fuera.

#### Errores típicos

- **`except Exception: pass`.** El error desaparece y el programa sigue con datos a medias. Si de verdad quieres ignorar una excepción concreta, nómbrala: `except FileNotFoundError: pass`, o `contextlib.suppress(FileNotFoundError)`.
- **Un `try` que envuelve media función.** El `except` acaba capturando errores que no eran para él (el caso 3). Mete en el `try` solo lo que puede fallar y usa `else` para el resto.
- **`except:` a secas.** Captura también Ctrl+C y `sys.exit()`. Como mínimo, `except Exception`.
- **`raise e` en vez de `raise`.** Funciona, pero el *traceback* añade la línea del `raise e`, que no es donde nació el error. Para relanzar la misma excepción, `raise` a secas.
- **Traducir sin `from`.** El *traceback* dice "During handling…, another exception occurred" y parece que el fallo está en tu `except`. Con `from e` queda claro que una causó la otra.
- **`return` en `finally`.** Se traga las excepciones (caso 4).
- **Excepciones de negocio que heredan de `Exception` sueltas.** Sin una base común, quien las captura tiene que listarlas todas, y cuando añades una nueva se le escapa.

#### Cuándo **no** capturar

- **Si no sabes qué hacer con el error, déjalo subir.** Capturarlo solo para imprimir un mensaje y seguir es peor que no capturarlo: el fallo sigue ahí y además se esconde. En Django, lo que nadie captura se convierte en un 500 que queda en los *logs* (y en Sentry, módulo 30).
- **Para controlar el flujo normal, mejor no**, salvo cuando es lo idiomático: Python prefiere "inténtalo y captura el error" (*EAFP*, *easier to ask forgiveness than permission*) a comprobar antes (*LBYL*, *look before you leap*). `try: d[k] except KeyError` está bien; para un valor por defecto, `d.get(k, 0)` es más claro.
- **Si lo que quieres es cerrar algo, no escribas el `try/finally` cada vez.** Para eso está el *context manager*, que es lo que viene ahora.

### Qué es un *context manager*, desde cero

#### Paso 0: muchas cosas van en pareja

Hay operaciones que siempre vienen de dos en dos: lo que abres lo tienes que **cerrar**, lo que empiezas lo tienes que **terminar**.

| Empiezas… | …y siempre tienes que |
|---|---|
| Abrir un fichero | Cerrarlo |
| Abrir una conexión | Cerrarla |
| Empezar una transacción (`BEGIN`) | Confirmarla (`COMMIT`) o deshacerla (`ROLLBACK`) |
| Coger un *lock* | Soltarlo |
| Poner en marcha un cronómetro | Pararlo y apuntar el tiempo |

La primera parte es fácil de recordar: sin ella no puedes trabajar. La segunda es la que se olvida, o la que **no llega a ejecutarse**.

#### El problema: si algo falla en medio, el cierre no llega

```python
con = abrir_conexion()
importar_catalogo(con)     # ← lanza una excepción en la fila 7
con.cerrar()               # ✗ nunca se ejecuta: la excepción salta esta línea
```

Una excepción **interrumpe** la función y salta todo lo que queda por debajo, incluido el `cerrar()`. La conexión se queda abierta. En una web que atiende miles de peticiones, eso acaba en "demasiadas conexiones abiertas" y el servidor deja de responder.

La solución clásica es `try/finally` (lo acabas de ver): lo que va en `finally` se ejecuta **siempre**, haya error o no:

```python
con = abrir_conexion()
try:
    importar_catalogo(con)
finally:
    con.cerrar()           # ✓ se ejecuta pase lo que pase
```

Funciona, pero tiene dos problemas:

1. **Hay que acordarse cada vez.** Si en diez sitios abres conexiones, son diez `try/finally`, y basta con olvidar uno.
2. **La pareja está repartida.** Quien abre y quien cierra están en sitios distintos, y la regla "esto se cierra así" no está escrita en ninguna parte reutilizable.

Lo que quieres es escribir la pareja "abrir / cerrar pase lo que pase" **una vez** y usarla con una sola línea:

```python
with abierta() as con:     # ← abre al entrar
    importar_catalogo(con)
                           # ← cierra al salir, SIEMPRE (también si hubo excepción)
```

Eso es un *context manager*.

#### La definición

Un ***context manager*** es un objeto que sabe **qué hacer al entrar** en un bloque y **qué hacer al salir** de él. Se usa con `with`, y Python **garantiza** que la parte de salida se ejecuta siempre: si el bloque termina bien, si hace `return` o si lanza una excepción.

Dicho corto: **un *context manager* es un `try/finally` empaquetado para reutilizarlo**.

La analogía: es la **puerta de una cámara frigorífica que se cierra sola**. Tú solo entras y haces tu trabajo. Salgas andando, corriendo o porque se ha ido la luz, la puerta se cierra detrás de ti. No depende de que te acuerdes.

| | `try/finally` a mano | `with` + *context manager* |
|---|---|---|
| Dónde está la lógica de cierre | Repetida en cada sitio donde se usa | **Una vez**, dentro del *context manager* |
| Si te olvidas | El recurso se queda abierto | No puedes olvidarte: el `with` lo hace |
| Qué se lee en el código | La mecánica (abrir, try, finally, cerrar) | La intención: "esto va dentro de una transacción" |
| Ejemplo en Django | — | `with transaction.atomic():` |

#### Anatomía de un *context manager*

Un *context manager* es una clase con dos métodos especiales: `__enter__` (entrar) y `__exit__` (salir).

```python
class Abierta:
    def __enter__(self):                         # 1. se llama al ENTRAR en el with
        print("abrir conexión")
        return "conexión#1"                      # 2. esto es lo que recibe `as`

    def __exit__(self, tipo, valor, traza):      # 3. se llama al SALIR, siempre
        print("cerrar conexión")
        return False                             # 4. False: si hubo excepción, que siga
```

```python
with Abierta() as c:      # Python llama a __enter__ y guarda lo que devuelve en c
    usar(c)               # tu bloque
                          # Python llama a __exit__, haya ido bien o mal
```

1. **`__enter__()`**: lo que hay que hacer **antes** del bloque (abrir, empezar, coger).
2. **Lo que devuelve `__enter__` va a la variable del `as`.** Es opcional: si no necesitas nada, escribe `with Abierta():` sin `as`. Ojo: `c` **no** es el objeto `Abierta()`, es lo que devolvió `__enter__`.
3. **`__exit__(tipo, valor, traza)`**: lo que hay que hacer **después** (cerrar, terminar, soltar). Recibe la excepción que ocurrió dentro del bloque, si la hubo:
   - si **todo fue bien**, los tres llegan como `None`;
   - si **hubo un error**, `tipo` es la clase (`ValueError`), `valor` la excepción concreta y `traza` el *traceback*. Así `__exit__` puede decidir, por ejemplo, entre `COMMIT` y `ROLLBACK`.
4. **Lo que devuelve `__exit__`** decide qué pasa con esa excepción: `False` (o nada) la deja seguir su camino; `True` **se la traga** y el programa continúa como si no hubiera pasado nada. Casi siempre quieres `False`.

Lo que hace Python por dentro con un `with` es, más o menos, esto:

```python
cm = Abierta()
c = cm.__enter__()
try:
    usar(c)                              # tu bloque
except BaseException as e:
    if not cm.__exit__(type(e), e, e.__traceback__):
        raise                            # __exit__ devolvió False → la excepción sigue
else:
    cm.__exit__(None, None, None)        # sin error → los tres a None
```

Es decir: **el `try/finally` que antes escribías tú, ahora lo escribe Python**. El `else` es el de antes: solo corre si el bloque no lanzó nada, y entonces `__exit__` recibe los tres `None`.

#### Los dos tipos de *context manager*

**Tipo 1: una clase con `__enter__` y `__exit__`.** Es lo que acabas de ver. Úsalo cuando el *context manager* necesita guardar estado o cuando, además, quieres usarlo como *decorator* (así está hecho `transaction.atomic`).

**Tipo 2: una función con `@contextmanager`.** Para los casos sencillos, escribir una clase con dos métodos es mucho texto. El *decorator* `@contextmanager` de la librería estándar te deja escribirlo como **una función partida en dos por un `yield`**:

```python
from contextlib import contextmanager

@contextmanager
def abierta():
    print("abrir conexión")       # ← antes del yield: lo que hacía __enter__
    try:
        yield "conexión#2"        # ← aquí se ejecuta el bloque del with; lo que va
                                  #   detrás del yield es lo que recibe `as`
    finally:
        print("cerrar conexión")  # ← en el finally: lo que hacía __exit__
```

Cómo leerlo: la función **se pausa en el `yield`**, Python ejecuta tu bloque del `with`, y al terminar el bloque la función **continúa** desde el `yield` hasta el final. (El `yield` y las pausas se explican a fondo en §8; para esto basta con "aquí se para y aquí sigue".)

```text
with abierta() as c:            abierta()
    usar(c)                       print("abrir conexión")
                                  try:
         ┌──────────────────────── yield "conexión#2"   ← se pausa; c = "conexión#2"
         │  usar(c)                                     ← tu bloque
         └───────────────────────► (continúa)
                                  finally:
                                    print("cerrar conexión")
```

> ⚠️ **El `try/finally` alrededor del `yield` no es opcional.** Si dentro del bloque hay una excepción, Python la "relanza" justo en la línea del `yield`. Sin `finally`, la excepción salta todo lo que va debajo y **el cierre no se ejecuta**: has vuelto al problema del principio. Lo verás en el punto 4 del laboratorio.

| | Clase (`__enter__`/`__exit__`) | Función (`@contextmanager`) |
|---|---|---|
| Entrar | `__enter__` | Lo que va antes del `yield` |
| Valor del `as` | Lo que devuelve `__enter__` | Lo que va detrás del `yield` |
| Salir | `__exit__` | El `finally` |
| Ver la excepción | Parámetros de `__exit__` | `except` alrededor del `yield` |
| Cuándo | Con estado, o para usarlo también como `@decorator` | Casos sencillos: el 90 % de los que escribirás |

#### Cómo lo usa Django: `transaction.atomic`

El *context manager* que más vas a usar es `transaction.atomic`. Resuelve el problema de "todo o nada": un préstamo son varias escrituras, y si falla una a mitad no puedes dejar las otras hechas.

```python
from django.db import transaction

with transaction.atomic():           # __enter__: BEGIN
    prestamo.save()                  # 1ª escritura
    libro.disponible = False
    libro.save()                     # 2ª escritura
                                     # __exit__: sin excepción → COMMIT
                                     #           con excepción → ROLLBACK
```

```text
with transaction.atomic():
   │
   ▼
__enter__  →  BEGIN
   │
   ├─ prestamo.save()   INSERT INTO prestamo …
   ├─ libro.save()      UPDATE libro SET disponible = false …
   │
   ▼
__exit__(tipo, valor, traza)
   │
   ├─ tipo is None       → COMMIT     (las dos escrituras se quedan)
   │
   └─ tipo = ValueError  → ROLLBACK   (ninguna se queda) y la excepción sigue
```

Sin `atomic`, si `libro.save()` falla te quedaría un préstamo guardado con el libro todavía "disponible": dos socios podrían llevarse el mismo libro. Con `atomic`, o se guardan las dos cosas o ninguna.

`transaction.atomic` funciona como *context manager* **y** como *decorator*: es una clase con `__enter__` y `__exit__` que además hereda de `ContextDecorator`. Por eso también vale así, para envolver una *view* entera:

```python
@transaction.atomic
def crear_prestamo(request):
    ...                              # toda la función va dentro de una transacción
```

#### Pruébalo: el problema, una clase, el error típico, `@contextmanager` y un `atomic` de juguete

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/01-context-managers/`. Crea `context_managers.py` con este código y ejecútalo. Python puro, sin instalar nada.

```bash
python3 context_managers.py
```

```python
# context_managers.py
from contextlib import contextmanager

# ── 1. Sin with: si algo falla, el cierre no llega ──
class Conexion:
    def abrir(self):
        print("   abrir conexión")
    def cerrar(self):
        print("   cerrar conexión")

def importar(con):
    raise ValueError("fila 7 mal formada")

print("1. Sin with:")
con = Conexion()
try:
    con.abrir()
    importar(con)
    con.cerrar()                                 # ✗ nunca se ejecuta
except ValueError as e:
    print("   Error:", e)

# ── 2. Con una clase: __enter__ al entrar, __exit__ al salir (siempre) ──
class Abierta:
    def __enter__(self):
        print("   __enter__: abrir conexión")
        return "conexión#1"                      # esto es lo que recibe `as`

    def __exit__(self, tipo, valor, traza):
        print(f"   __exit__: cerrar conexión (excepción: {tipo.__name__ if tipo else None})")
        return False                             # False: la excepción sigue su camino

print("2. Con with, sin error:")
with Abierta() as c:
    print("   dentro, usando", c)

print("   Con with y un error dentro:")
try:
    with Abierta() as c:
        print("   dentro, usando", c)
        raise ValueError("fila 7 mal formada")
        print("   esto no se imprime")
except ValueError as e:
    print("   Error:", e)

# ── 3. El error típico: __exit__ que devuelve True se traga la excepción ──
class Silenciosa:
    def __enter__(self):
        return self
    def __exit__(self, tipo, valor, traza):
        return True                              # ✗ "ya me encargo yo"… y no se encarga

print("3. __exit__ devuelve True:")
with Silenciosa():
    raise ValueError("esto debería verse")
print("   …y el programa sigue como si nada")

# ── 4. Con @contextmanager: antes del yield = entrar, finally = salir ──
@contextmanager
def abierta():
    print("   abrir conexión")
    try:
        yield "conexión#2"                       # aquí se ejecuta el bloque del with
    finally:
        print("   cerrar conexión")

print("4. @contextmanager con un error dentro:")
try:
    with abierta() as c:
        print("   dentro, usando", c)
        raise ValueError("fila 7 mal formada")
except ValueError as e:
    print("   Error:", e)

@contextmanager
def sin_finally():
    print("   abrir conexión")
    yield
    print("   cerrar conexión")                  # ✗ sin try/finally, si hay error no llega

print("   Lo mismo sin try/finally:")
try:
    with sin_finally():
        raise ValueError("fila 7 mal formada")
except ValueError as e:
    print("   Error:", e)

# ── 5. Un transaction.atomic de juguete: todo o nada ──
base_de_datos = {"libro_1": "disponible"}

class atomic:
    def __enter__(self):
        self.copia = dict(base_de_datos)         # BEGIN: foto del estado
    def __exit__(self, tipo, valor, traza):
        if tipo is None:
            print("   COMMIT")
        else:
            base_de_datos.clear()
            base_de_datos.update(self.copia)     # ROLLBACK: vuelve a la foto
            print("   ROLLBACK")
        return False

print("5. Préstamo que falla a mitad:")
try:
    with atomic():
        base_de_datos["prestamo_1"] = "libro_1 → Ana"
        base_de_datos["libro_1"] = "prestado"
        raise ValueError("Ana tiene multas pendientes")
except ValueError as e:
    print("   Error:", e)
print("  ", base_de_datos)

print("   Préstamo que sale bien:")
with atomic():
    base_de_datos["prestamo_1"] = "libro_1 → Luis"
    base_de_datos["libro_1"] = "prestado"
print("  ", base_de_datos)
```

```text
1. Sin with:
   abrir conexión
   Error: fila 7 mal formada
2. Con with, sin error:
   __enter__: abrir conexión
   dentro, usando conexión#1
   __exit__: cerrar conexión (excepción: None)
   Con with y un error dentro:
   __enter__: abrir conexión
   dentro, usando conexión#1
   __exit__: cerrar conexión (excepción: ValueError)
   Error: fila 7 mal formada
3. __exit__ devuelve True:
   …y el programa sigue como si nada
4. @contextmanager con un error dentro:
   abrir conexión
   dentro, usando conexión#2
   cerrar conexión
   Error: fila 7 mal formada
   Lo mismo sin try/finally:
   abrir conexión
   Error: fila 7 mal formada
5. Préstamo que falla a mitad:
   ROLLBACK
   Error: Ana tiene multas pendientes
   {'libro_1': 'disponible'}
   Préstamo que sale bien:
   COMMIT
   {'libro_1': 'prestado', 'prestamo_1': 'libro_1 → Luis'}
```

Lo que tienes que ver:

- **1. Falta "cerrar conexión".** La excepción salta la línea de `cerrar()`. Es el problema que resuelve el `with`.
- **2. `__exit__` se ejecuta en los dos casos**, y **antes** de que el `except` de fuera vea el error: primero se cierra, luego la excepción sigue. `c` vale `"conexión#1"`, lo que devolvió `__enter__`, no el objeto `Abierta`. Y "esto no se imprime" no se imprime: el bloque se corta en el `raise`.
- **3. El error desaparece.** No hay "Error:" ni *traceback*: `__exit__` devolvió `True` y Python se tragó la excepción. Un fallo real pasaría desapercibido.
- **4. Con `try/finally`, el cierre llega aunque haya error. Sin él, no.** En la segunda versión falta "cerrar conexión": la excepción se relanzó en el `yield` y saltó la línea de debajo.
- **5. Todo o nada.** Con error, el `ROLLBACK` deja la "base de datos" como estaba: ni préstamo ni libro prestado. Sin error, `COMMIT` y se quedan las dos escrituras. Es lo que hace `transaction.atomic` con una base de datos de verdad.

#### Errores típicos

- **`@contextmanager` sin `try/finally`.** Funciona en las pruebas (donde nada falla) y deja recursos abiertos en producción (donde algo falla). Pon siempre el `yield` dentro de un `try` y el cierre en el `finally`.
- **`__exit__` que devuelve `True` "por si acaso".** Silencia todos los errores del bloque. Devuelve `False` (o no devuelvas nada) salvo que quieras ignorar a propósito una excepción concreta, y entonces compruébala: `return tipo is FileNotFoundError`.
- **Confundir el objeto con el valor del `as`.** En `with open("f") as f`, `f` es lo que devolvió `__enter__` (aquí coincide con el propio fichero, pero no siempre: en `Abierta` es un texto).
- **Capturar la excepción dentro de `transaction.atomic`.** Si haces `try/except` **dentro** del `with` y te comes el error, `__exit__` ve que todo fue bien y hace `COMMIT` de lo que se guardó a medias. El `try/except` va **fuera** del `with`.

#### Cuándo **no** escribir un *context manager*

- **Si no hay una pareja "entrar / salir"**, no lo necesitas: una función normal basta.
- **Si ya existe uno**, úsalo: `open()`, `transaction.atomic()`, `override_settings()`, `contextlib.suppress()`… Escribir el tuyo es raro en el día a día.
- **Si solo se usa en un sitio**, un `try/finally` directo se lee igual de bien. El *context manager* compensa cuando la misma pareja aparece en varios sitios.

Como con los *descriptors*: **usarás muchos más de los que escribirás**. Lo importante es reconocer el patrón: cuando ves un `with`, hay algo que se hace al entrar y algo que se hace **seguro** al salir.

#### Los *context managers* que usarás

| Lo que escribes | Qué hace al entrar | Qué hace al salir |
|---|---|---|
| `with open("datos.csv") as f:` | Abre el fichero | Lo cierra |
| `with transaction.atomic():` | `BEGIN` | `COMMIT`, o `ROLLBACK` si hubo excepción |
| `with override_settings(DEBUG=True):` (*tests*) | Cambia un *setting* | Lo deja como estaba |
| `with self.assertRaises(ValueError):` (*tests*) | Prepara la comprobación | Falla el test si **no** hubo esa excepción (y se la traga si la hubo) |
| `with pytest.raises(ValueError):` (*tests*) | Igual que el anterior, en pytest | Igual que el anterior |
| `with self.assertNumQueries(1):` (*tests*) | Empieza a contar *queries* | Falla si no fue exactamente 1 (te protege del N+1, §5) |
| `with contextlib.suppress(FileNotFoundError):` | Nada | Se traga **solo** esa excepción |

---

## 8. *Generators* e *iterators*

Un *generator* produce valores de uno en uno (`yield`) sin cargar todo en memoria.

```python
def leer_csv_grande(ruta):
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            yield linea.rstrip("\n").split(";")

for fila in leer_csv_grande("catalogo.csv"):   # nunca hay más de una línea en memoria
    ...
```

En Django:
- Un `QuerySet` es ***lazy***: no consulta la base de datos hasta que lo iteras. Así puedes encadenar `.filter().order_by()[:20]` y Django lanza una sola *query* con todo, en el momento de recorrerlo (módulo 07).
- `QuerySet.iterator()` recorre millones de filas en bloques sin cargarlas todas.
- `StreamingHttpResponse` recibe un *generator* para enviar archivos o CSV enormes poco a poco.

---

## 9. *Type hints* y mypy

Python no comprueba los tipos al ejecutar: las anotaciones son documentación que **una herramienta** verifica. Django no las exige, pero en un proyecto profesional ahorran errores (sobre todo los de `None`) y hacen que el editor autocomplete de verdad.

```python
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any, Literal, Optional, TypedDict, Union


# Optional[X] == X | None: puede faltar
def buscar_categoria(nombre: str, categorias: Mapping[str, int]) -> Optional[int]:
    return categorias.get(nombre)


# La sintaxis moderna (Python 3.10+): X | None y A | B, sin importar nada
def buscar(nombre: str, categorias: Mapping[str, int]) -> int | None:
    return categorias.get(nombre)


def a_decimal(valor: Union[str, int, Decimal]) -> Decimal:   # == str | int | Decimal
    return Decimal(str(valor))


# Any: "cualquier cosa, no compruebes nada". Último recurso (lo que viene de un JSON externo, por ejemplo)
def registrar(evento: str, datos: dict[str, Any]) -> None:
    print(evento, datos)


# Literal: solo esos valores; TypedDict: la forma de un diccionario
Estado = Literal["pendiente", "procesado", "error"]


class DatosTicket(TypedDict):
    comercio: str
    total: Decimal
    estado: Estado


def total_de(tickets: Sequence[DatosTicket]) -> Decimal:
    return sum((t["total"] for t in tickets), Decimal("0"))


def aplicar(valores: Iterable[Decimal], f: Callable[[Decimal], Decimal]) -> list[Decimal]:
    return [f(v) for v in valores]


def importe_de(categoria_id: int | None) -> str:
    # return categoria_id + 1      ← mypy: Unsupported operand types for + ("None" and "int")
    if categoria_id is None:       # "estrechar" (narrowing): a partir de aquí mypy sabe que es int
        return "sin categoría"
    return str(categoria_id + 1)
```

| Anotación | Significa | Forma moderna |
|---|---|---|
| `Optional[int]` | `int` o `None` (¡no "parámetro opcional"!) | `int \| None` |
| `Union[str, int]` | Uno de varios tipos | `str \| int` |
| `Any` | Cualquier cosa: desactiva la comprobación | (evítalo; si no sabes el tipo, `object` obliga a comprobar) |
| `list[int]`, `dict[str, Decimal]` | Colecciones con su contenido | Sin importar `List`/`Dict` de `typing` (Python 3.9+) |
| `Iterable[T]` (de `collections.abc`) | Algo que solo se recorre | Para **parámetros**: listas, tuplas, *generators*, `QuerySet` |
| `Sequence[T]` | Además, `len()` e índice | Listas y tuplas (un `QuerySet` no: mypy con django-stubs lo rechaza) |
| `Mapping[K, V]` | Un diccionario de solo lectura | Parámetros que solo consultan claves |
| `Literal["a", "b"]`, `TypedDict` | Valores concretos; la forma de un `dict` | — |
| `Callable[[Decimal], Decimal]` | Una función con esa firma | — |

`Optional` y `Union` siguen apareciendo en código y librerías antiguas; en código nuevo usa `X | None`.

### Comprobarlos con mypy

> 📁 **Dónde:** `uv add` y `mal.py`, en `backend/`. El bloque `[tool.mypy]` de más abajo, con los *plugins*, añádelo al terminar el módulo 01 de Django (§3), cuando exista `config/settings/test.py`: el *plugin* carga esos *settings* y sin ellos no arranca. Hasta entonces, `uv run mypy mal.py` funciona sin el bloque.

```bash
uv add --dev mypy "django-stubs[compatible-mypy]" djangorestframework-stubs
```

```python
# mal.py
def importe_de(categoria_id: int | None) -> int:
    return categoria_id + 1


importe_de("3")
```

```text
$ uv run mypy mal.py
mal.py:2: error: Unsupported operand types for + ("None" and "int")  [operator]
mal.py:5: error: Argument 1 to "importe_de" has incompatible type "str"; expected "int | None"  [arg-type]
```

Para un proyecto Django, mypy necesita entender el ORM (que `Movimiento.objects.filter()` devuelve un `QuerySet[Movimiento]`, que `mov.cuenta` es una `Cuenta`): eso lo aportan los *plugins* de **django-stubs** y **djangorestframework-stubs**, que cargan tus *settings*:

```toml
# pyproject.toml
[tool.mypy]
python_version = "3.13"
plugins = ["mypy_django_plugin.main", "mypy_drf_plugin.main"]
check_untyped_defs = true          # revisa también el interior de las funciones sin anotar
warn_unused_ignores = true
exclude = ["migrations/", "tests/"]

[tool.django-stubs]
django_settings_module = "config.settings.test"

# librerías sin tipos (sin "py.typed" ni stubs): que no cuenten como error
[[tool.mypy.overrides]]
module = ["environ", "celery", "celery.*", "django_celery_beat.*"]
ignore_missing_imports = true
```

> 🔎 **Probado sobre el proyecto final** (`uv run mypy core usuarios`, 33 archivos, 8 s). Sin el bloque `overrides`, la mitad de los errores eran *"module is installed, but missing library stubs"* de django-environ, Celery y django-celery-beat. Con él quedan errores de verdad, como este en la paginación:
> ```text
> core/api/paginacion.py:13: error: Item "None" of "Page[Any] | None" has no attribute "paginator"  [union-attr]
> ```
> `self.page` vale `None` hasta que se llama a `paginate_queryset()`; DRF garantiza el orden, pero mypy no lo sabe. Se arregla con *narrowing* (`assert self.page is not None`) o con un `# type: ignore[union-attr]` comentado. En todo el *backend* salen 67: adoptar mypy en un proyecto existente se hace **por partes** (una app cada vez, o empezando con `check_untyped_defs = false`), y en uno nuevo, desde el primer día y en el CI (módulo 66).

## 10. `dataclasses` y `Enum`

```python
from dataclasses import dataclass
from enum import StrEnum

class EstadoPrestamo(StrEnum):
    ACTIVO = "activo"
    DEVUELTO = "devuelto"
    VENCIDO = "vencido"

@dataclass(frozen=True)  # frozen=True: no se puede reasignar un campo después de crearlo
class ResultadoImportacion:
    creados: int
    actualizados: int
    errores: list[str]
```

Django tiene su propia versión de los *enums* para los `choices` de los *models* (`models.TextChoices`, módulo 06). Las `dataclasses` son útiles para *service objects* que no son *models* (resultados de una importación, DTOs entre *layers*). Un DTO (*data transfer object*) es un objeto que solo lleva datos de una capa a otra, sin lógica.

## 11. *Comprehensions*

La forma idiomática de construir una lista, un diccionario o un conjunto a partir de otro iterable, en una línea y sin `append`:

```python
from decimal import Decimal

movimientos = [
    {"id": 1, "concepto": "MERCADONA", "importe": Decimal("-42.10"), "categoria": "Supermercado"},
    {"id": 2, "concepto": "NOMINA", "importe": Decimal("2150.00"), "categoria": "Nómina"},
    {"id": 3, "concepto": "NETFLIX", "importe": Decimal("-13.00"), "categoria": None},
    {"id": 4, "concepto": "LIDL", "importe": Decimal("-18.35"), "categoria": "Supermercado"},
]

# List comprehension: [expresión for elemento in iterable if condición]
gastos = [m for m in movimientos if m["importe"] < 0]
conceptos = [m["concepto"].title() for m in gastos]                  # ['Mercadona', 'Netflix', 'Lidl']

# Dict comprehension: {clave: valor for …}
por_id = {m["id"]: m for m in movimientos}                          # índice para buscar en O(1)
importes = {m["concepto"]: abs(m["importe"]) for m in gastos}

# Set comprehension: {expresión for …} → sin repetidos
categorias = {m["categoria"] for m in movimientos if m["categoria"]}  # {'Supermercado', 'Nómina'}

# Expresión generadora: como una list comprehension con () — no crea la lista, va valor a valor
total_gastos = sum(m["importe"] for m in gastos)                    # Decimal('-73.45')

# Condicional en la expresión (if/else va DELANTE del for)
signos = ["gasto" if m["importe"] < 0 else "ingreso" for m in movimientos]

# Anidada: aplanar (se lee como dos for seguidos, en el mismo orden)
lineas_por_ticket = [["leche", "pan"], ["gasolina"]]
lineas = [linea for ticket in lineas_por_ticket for linea in ticket]  # ['leche', 'pan', 'gasolina']
```

- **Cuándo**: transformar o filtrar una colección. **Cuándo no**: si necesitas más de un `if` y un `for`, o efectos secundarios (guardar, enviar), un `for` normal se lee mejor.
- **`[...]` crea la lista entera**; **`(...)` es una *generator expression*** que produce los valores de uno en uno (sección 8): para `sum`, `any`, `max` o recorrer una vez, no hace falta la lista. `sum(m.importe for m in qs)` sobre un *queryset* de millones de filas no las tiene todas en memoria… pero sí las trae de la BD (base de datos): para sumar, `aggregate(Sum("importe"))` (módulo 07).
- **En Django las verás a diario**: `{c.pk: c for c in categorias}` para no lanzar una *query* en cada vuelta de un bucle (módulo 09), `[Movimiento(**datos) for datos in filas]` antes de un `bulk_create`, `choices=[(c.value, c.label) for c in Estado]`.

---

## ❌ Errores típicos

- Llamar a la función al registrarla: `path("libros/", lista_libros())` (le pasas el resultado, no la función).
- Olvidar `functools.wraps` en los *decorators*.
- Leer `Optional[int]` como "parámetro opcional": significa "`int` o `None`" (que tenga valor por defecto es otra cosa).
- *Comprehensions* anidadas de tres niveles o con efectos secundarios dentro: un `for` normal se lee mejor.
- Poner la *generic view* antes que los *mixins* en la herencia.
- Usar `float` para importes.
- Cargar listas enormes en memoria en vez de iterar.

---

## 🏋️ Ejercicio

1. Escribe un *decorator* `@reintentar(veces=3, espera=1.0)` que reintente una función si lanza una excepción, esperando `espera` segundos entre intentos y relanzando la última excepción si se agotan.
2. Crea dos *mixins*, `TimestampMixin` (añade `"ts"` al dict que devuelve `datos()`) y `AutorMixin` (añade `"autor"`), y una clase `Base` con `datos()` que devuelve `{}`. Combínalos para que `datos()` devuelva las dos claves. Imprime el MRO.

<details>
<summary>Solución</summary>

```python
import functools
import time

def reintentar(veces: int = 3, espera: float = 1.0):
    def decorador(func):
        @functools.wraps(func)
        def envoltura(*args, **kwargs):
            ultimo_error = None
            for intento in range(1, veces + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:  # en código real, captura excepciones concretas
                    ultimo_error = e
                    if intento < veces:
                        time.sleep(espera)
            raise ultimo_error
        return envoltura
    return decorador


class Base:
    def datos(self) -> dict:
        return {}

class TimestampMixin:
    def datos(self) -> dict:
        return {**super().datos(), "ts": time.time()}

class AutorMixin:
    def datos(self) -> dict:
        return {**super().datos(), "autor": "david"}

class Recurso(TimestampMixin, AutorMixin, Base):
    pass

print(Recurso().datos())
print([c.__name__ for c in Recurso.__mro__])
# ['Recurso', 'TimestampMixin', 'AutorMixin', 'Base', 'object']
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué hace `super()` en *multiple inheritance*?
2. ¿Qué es un *mixin* y por qué el orden de herencia importa en las CBV de Django?
3. ¿Qué es un descriptor? Pon un ejemplo de Django.
4. ¿Por qué un `QuerySet` no hace la *query* al crearlo?
5. ¿Cómo escribirías un *decorator* que acepte argumentos?
6. ¿Diferencia entre `[x for x in …]` y `(x for x in …)`?
7. ¿Qué aporta django-stubs a mypy y por qué sin él mypy no entiende el ORM?
8. ¿En qué orden se ejecutan `try`, `except`, `else` y `finally`? ¿Para qué sirve el `else` si podrías poner ese código al final del `try`?
9. ¿Qué diferencia hay entre `raise`, `raise e` y `raise NuevaError(...) from e`? ¿Por qué no se captura `BaseException`?
