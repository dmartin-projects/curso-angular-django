# 31 · Testing en Django

> **Objetivo:** escribir *tests* que den confianza de verdad: **pytest-django** como *runner*, **factory-boy** para los datos, qué testear en cada *layer* (*models*, *services*, *views*, *tasks*, *signals*), control de *queries* con `assertNumQueries` y `FETCH_RAISE`, *mocks* de lo externo, tiempo congelado, *tests* de concurrencia y *coverage* en la CI.
>
> **Documentación oficial:** [Testing en Django](https://docs.djangoproject.com/en/6.1/topics/testing/) · [Herramientas de testing](https://docs.djangoproject.com/en/6.1/topics/testing/tools/) · [pytest-django](https://pytest-django.readthedocs.io/) · [factory_boy](https://factoryboy.readthedocs.io/) · [pytest](https://docs.pytest.org/) · [coverage.py](https://coverage.readthedocs.io/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de pytest: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En Gastos quitas un `prefetch_related` que "no parecía hacer nada". Todo sigue funcionando en tu máquina, con tus 5 movimientos. En producción, el listado de un hogar con 2.000 movimientos pasa a lanzar 2.001 *queries* y tarda 8 s. Nadie se da cuenta hasta que llegan las quejas. Y es solo un caso:

1. **Probar a mano no escala.** Cada cambio pide repasar en el navegador el *login*, subir un ticket, el *dashboard*, los permisos de cada rol… Así que no se repasa, y **te da miedo cambiar el código** (*refactoring*).
2. **Lo importante no se ve en la pantalla**: que Luis no pueda abrir los movimientos del hogar de Ana cambiando un id, que un ticket no genere dos gastos, cuántas *queries* hace un *endpoint*.
3. **Lo externo no se puede repetir a voluntad**: que la API de IA falle, que sean las 00:30 del día 1, que dos *requests* lleguen a la vez.

Un ***test*** automatizado es **código que comprueba tu código**, en segundos, cada vez que lo ejecutas (y en la CI, en cada *push*). Este módulo da las piezas: **pytest + pytest-django** para escribirlos y ejecutarlos, ***fixtures*** y ***factories*** para preparar los datos, una **BD de test que se deshace tras cada test**, ***mocks*** para lo externo, `django_assert_num_queries` para los N+1, `time_machine` para el reloj y ***coverage*** para ver qué no has probado.

### La idea en una imagen (1): la pirámide

![Pirámide de tests: muchos unit tests, la mayoría de integration en Django y pocos E2E](img/31-piramide.svg)

- ***Unit test***: una función sin BD ni red (parsear un extracto). Milisegundos.
- ***Integration test***: tu código **con** la BD real y el *framework* (un *service* que crea un préstamo, un *endpoint* con el *test client*). En Django, la mayoría son de este tipo, y está bien: el ORM y la BD **son** parte de tu lógica.
- ***End-to-end (E2E) test***: un navegador de verdad recorriendo Angular + API. Pocos, para los flujos críticos (módulo 62).

### La idea en una imagen (2): cómo se aísla cada test

![Cada test corre en una transaction: BEGIN, arrange, act, assert, ROLLBACK; lo externo se sustituye; on_commit no se ejecuta](img/31-aislamiento.svg)

- La *fixture* `db` envuelve cada test en una ***transaction*** que termina en ***rollback***: lo que crea un test no existe para el siguiente. Por eso **el orden de los tests no importa** (y si importa, tienes un *bug* en los *tests*).
- Cada test sigue el patrón ***Arrange / Act / Assert***: preparar los datos (con *factories*), ejecutar **una** acción y comprobar el resultado.
- La trampa más famosa: `transaction.on_commit()` espera un `COMMIT` que **nunca llega**. Si tu *service* encola un email ahí, en el test no se envía… salvo que lo pidas con `django_capture_on_commit_callbacks`.

La analogía: cada test es un **ensayo en un simulador de vuelo**. La cabina (la BD) se reinicia antes de cada ensayo, el tiempo y las averías (el reloj, la API caída) los decides tú, y puedes provocar la tormenta tantas veces como quieras.

| | *Fixture* de pytest | *Factory* (factory-boy) | *Mock* |
|---|---|---|---|
| Qué es | Una función que **prepara algo** para el test y lo recibe como argumento | Una receta que **crea objetos válidos** con valores por defecto | Un **doble** que sustituye algo real |
| Ejemplo | `socio`, `api_socio`, `mailoutbox`, `settings` | `PrestamoFactory(vencido=True)` | `mocker.patch("tickets.tasks.cliente_ia.extraer_ticket")` |
| Úsalo para | Lo que comparten muchos tests | Los datos (cambiando solo lo que el test comprueba) | Lo que **no controlas**: APIs, SMTP, el reloj |
| No lo uses para | — | — | Tu propio código: acabarías probando el *mock* |

### Pruébalo: aislamiento, la trampa de `on_commit` y un N+1

Un servicio pequeño (`alta_socio` y `socios_con_grupos`) y cinco *tests*. Django en memoria, sin proyecto.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/31-testing/` (la crea el primer comando), fuera de la biblioteca. Crea ahí los tres archivos de abajo (`conftest.py`, `servicios.py` y `test_servicios.py`) y lanza `pytest` con el comando desde esa carpeta. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala Django, pytest y pytest-django para esa ejecución, y `conftest.py` configura Django con `settings.configure()` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/31-testing && cd ~/cursos/labs/31-testing
# crea conftest.py, servicios.py y test_servicios.py con el código de abajo
uv run --with "django==6.1.*" --with pytest --with pytest-django pytest -q -p no:cacheprovider
```

```python
# conftest.py — Django en memoria para pytest-django (en un proyecto: DJANGO_SETTINGS_MODULE)
from django.conf import settings

def pytest_configure():
    settings.configure(INSTALLED_APPS=["django.contrib.contenttypes", "django.contrib.auth"],
                       DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}})
```

```python
# servicios.py — el código que vamos a probar
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction

def alta_socio(email):
    socio = User.objects.create(username=email, email=email)
    transaction.on_commit(lambda: send_mail("Bienvenida", "Hola", None, [email]))
    return socio

def socios_con_grupos():
    return [(u.email, [g.name for g in u.groups.all()]) for u in User.objects.prefetch_related("groups")]
```

```python
# test_servicios.py
from django.contrib.auth.models import Group, User
from servicios import alta_socio, socios_con_grupos

def test_alta_crea_el_socio(db):
    alta_socio("ana@example.com")                                   # act
    assert User.objects.get().email == "ana@example.com"            # assert

def test_cada_test_empieza_con_la_bd_vacia(db):
    assert User.objects.count() == 0                                # el ROLLBACK borró a Ana

def test_email_sin_capturar_on_commit(db, mailoutbox):
    alta_socio("ana@example.com")
    assert len(mailoutbox) == 0                                     # ¡el on_commit nunca se ejecutó!

def test_email_capturando_on_commit(db, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        alta_socio("ana@example.com")
    assert mailoutbox[0].subject == "Bienvenida"

def test_listado_sin_n_mas_1(db, django_assert_num_queries):
    grupo = Group.objects.create(name="socios")                     # arrange: 20, no 1
    for i in range(20):
        User.objects.create(username=f"s{i}", email=f"s{i}@example.com").groups.add(grupo)
    with django_assert_num_queries(2):                              # usuarios + grupos (prefetch)
        socios_con_grupos()
```

```text
.....                                                                    [100%]
5 passed in 0.19s
```

Lo que tienes que ver:

- **El segundo test no ve a Ana**, aunque el primero la creó: cada test acaba en *rollback*.
- **El tercero pasa con 0 emails.** No es un fallo del código: es que en un test con `db` no hay `COMMIT`. El cuarto lo arregla con `django_capture_on_commit_callbacks(execute=True)`. Si no conoces esta trampa, acabarás "arreglando" un *service* que funcionaba.
- **Rómpelo a propósito:** en `servicios.py`, cambia `User.objects.prefetch_related("groups")` por `User.objects.all()`. El último test falla con `Expected to perform 2 queries but 21 were done`: es el N+1 del principio, cazado antes de llegar a producción. Por eso se crean 20 objetos y no 1.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| pytest + pytest-django | *Tests* cortos con `assert` normal, *fixtures* y parametrización | Clases y `self.assertEqual` por todas partes; más código repetido |
| `config/settings/test.py` | *Settings* rápidos y sin efectos externos (MD5, locmem, *eager*) | *Tests* lentos (Argon2) o que envían emails de verdad |
| *Fixture* `db` (*transaction* + *rollback*) | Cada test empieza limpio | Un test depende de lo que dejó otro: falla según el orden |
| *Factories* | Datos válidos en una línea; solo especificas lo que importa | Añades un campo obligatorio y se rompen 200 tests |
| *Mocks* (`mocker`, respx) | Lo externo, a voluntad y sin red | *Tests* lentos, inestables y que gastan cuota (o que cobran) |
| `django_capture_on_commit_callbacks` | Ejecutar los `on_commit` en el test | Crees que la *task* no se encola, o no pruebas nada de lo que va después |
| `django_assert_num_queries` | Fijar el número de *queries* de un *endpoint* | Los N+1 vuelven en silencio |
| `time_machine` | Congelar y mover el reloj | *Tests* que fallan a medianoche o el 29 de febrero |
| `transactional_db` + hilos | Probar *race conditions* con `select_for_update` | El doble préstamo solo aparece en producción |
| *Coverage* en la CI | Ver qué no se ha probado nunca | Ramas de error que nadie ha ejecutado jamás |
| PostgreSQL en los tests | Mismo comportamiento que en producción | *Constraints*, *locks* o funciones que en SQLite funcionan distinto |

### Dónde lo verás en Gastos

- **`backend/conftest.py`** (módulo 82): las *factories* (`UsuarioFactory`, `HogarFactory`, `MembresiaFactory`, `MovimientoFactory`…) y las *fixtures* compartidas: `api`, `cliente(usuario)` y `hogar_con_roles`, un hogar con un usuario por rol más uno ajeno para probar los *permissions*. Y `cache_limpia`, `autouse`, por la lección del módulo 27.
- **`pytest.ini`** y **`config/settings/test.py`** (módulos 71 y 82): `DJANGO_SETTINGS_MODULE = config.settings.test`, con `ImmediateBackend` para `django.tasks`, *channel layer* en memoria y Celery *eager*.
- **Los *tests* de cada app**: `django_assert_num_queries` en los listados y el *dashboard* (`finanzas/tests/test_api.py`, `test_dashboard.py`), `django_capture_on_commit_callbacks` en los avisos (`notificaciones/tests/test_avisos.py`), respx en `tickets/tests/test_ia.py` y `time_machine` en los informes mensuales (`informes/tests/test_informes.py`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Tu <i>service</i> encola un email con <code>transaction.on_commit</code>. El test con <code>db</code> comprueba <code>len(mailoutbox) == 1</code> y falla con 0. ¿Está mal el <i>service</i>?</summary>

Probablemente no. Con la *fixture* `db`, el test acaba en *rollback* y nunca hay `COMMIT`, así que el `on_commit` no se ejecuta. Envuelve la llamada en `django_capture_on_commit_callbacks(execute=True)`.
</details>

<details>
<summary>2. ¿Por qué el test de N+1 crea 20 libros y no 1?</summary>

Con 1 objeto, un N+1 hace 1 + 1 = 2 *queries*: igual que la versión buena con `prefetch_related`. Con 20, la diferencia es 2 frente a 21 y el test la detecta.
</details>

<details>
<summary>3. ¿Mockearías el ORM en el test de <code>prestar()</code>?</summary>

No. El ORM y la BD son parte de tu lógica (*constraints*, `select_for_update`, filtros): si los *mockeas*, el test pasa aunque la *query* esté mal. Se mockea lo que **no controlas**: la API de IA, la pasarela de pago, el reloj.
</details>

<details>
<summary>4. ¿Cuándo necesitas <code>transactional_db</code> (o <code>TransactionTestCase</code>) en vez de <code>db</code>?</summary>

Cuando hace falta un `COMMIT` real: varios *threads* o conexiones que deben ver los datos (concurrencia con `select_for_update`, *consumers* de Channels, código asíncrono). Es más lento porque vacía las tablas al terminar.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes amplían lo que has visto: qué testear y cuánto (§1), `TestCase` frente a pytest (§2), la configuración (§3), *factories* y model_bakery (§4), *fixtures* (§5), *tests* de *services* (§6) y de *views* y API (§7), el número de *queries* (§8), *mocks* (§9), el tiempo (§10), `on_commit`, *signals* y *tasks* (§11), concurrencia (§12) y *coverage* en la CI (§13).

---

## 1. Qué testear y cuánto

La pirámide de *tests* (*test pyramid*) aplicada a Django + Angular:

| Tipo | Qué | Cantidad | Velocidad |
|---|---|---|---|
| ***Unit tests*** (unitarios) | Funciones puras, *validators*, *parsing*, cálculos | Muchos | ms |
| ***Integration tests*** (de integración) | *Services* con BD, *views*/API con el *test client*, *tasks* | **La mayoría en Django** | decenas de ms |
| ***End-to-end*** (E2E) | Angular + API reales en un navegador (Playwright, módulo 62) | Pocos (flujos críticos) | segundos |

Prioriza: **reglas de negocio** (no se puede prestar un ejemplar prestado; un ticket no genera dos gastos), ***permissions*** (un usuario no ve datos de otro), **número de *queries*** de los *endpoints* importantes y los **errores** (qué pasa si la API externa falla). No testees Django (que `CharField(max_length=10)` limite a 10) ni detalles de implementación.

## 2. `TestCase` de Django frente a pytest

Django trae su *runner* basado en `unittest`:

```python
from django.test import TestCase

class PrestamoTests(TestCase):
    @classmethod
    def setUpTestData(cls):                 # una vez por clase (rápido); se restaura entre tests
        cls.socio = Usuario.objects.create_user(email="ana@example.com", password="x", nombre="Ana")

    def test_no_presta_ejemplar_prestado(self):
        ...
        with self.assertRaises(EjemplarNoDisponible):
            prestar(ejemplar.pk, self.socio)
```

```bash
uv run python manage.py test --parallel auto
```

Clases: `SimpleTestCase` (sin BD), `TestCase` (cada test en una *transaction* que se deshace: rápido), `TransactionTestCase` (trunca tablas: necesario para probar `on_commit` real, `select_for_update` entre *threads* o código asíncrono con varias conexiones), `LiveServerTestCase` (servidor real para Playwright/Selenium).

**En el curso usaremos pytest + pytest-django**: menos código repetido (*fixtures* en vez de `setUp`), `assert` normal con mensajes claros, parametrización (*parametrize*) y un ecosistema de *plugins* enorme. Puede ejecutar también los `TestCase` existentes.

## 3. Configuración

```bash
uv add --dev pytest pytest-django pytest-cov pytest-mock factory-boy respx time-machine pytest-xdist
```

```toml
# pyproject.toml
[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "config.settings.test"
python_files = ["test_*.py", "tests.py"]
addopts = "--strict-markers -ra"
filterwarnings = ["error::RuntimeWarning"]     # p. ej. datetimes sin zona → fallo
```

No añadimos `--reuse-db` (conservar la BD de test entre ejecuciones): choca con los tests transaccionales; el porqué, al final del §12.

```python
# config/settings/test.py
from .base import *  # noqa

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]   # ⚡ crear usuarios 100× más rápido
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend", "QUEUES": ["default", "emails"]}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
```

Usa **PostgreSQL también en *tests*** (el de `docker compose`, o un servicio en la CI): *constraints*, *partial indexes*, `select_for_update` y funciones de BD se comportan distinto en SQLite. No hay que configurar nada: pytest-django crea en ese mismo servidor una BD aparte, `test_biblioteca`, le aplica las *migrations* y la borra al terminar. Tu BD de desarrollo no se toca.

```
backend/
├── conftest.py               # fixtures globales
└── prestamos/
    └── tests/
        ├── __init__.py
        ├── factories.py
        ├── test_services.py
        ├── test_api.py
        └── test_tasks.py
```

## 4. factory-boy (y model_bakery): datos de prueba (*test data*)

Crear objetos a mano en cada *test* es largo y frágil (añades un campo obligatorio y se rompen 200 *tests*). Las *factories* crean objetos válidos con valores por defecto y te dejan cambiar solo lo que importa en cada test.

Ojo con la palabra *fixture*. En Django, una *fixture* es un archivo JSON o YAML con filas (`dumpdata` / `loaddata`, módulo 10 §8, o `fixtures = ["libros.json"]` en un `TestCase`); en pytest (§5), una función que prepara algo. Las de Django envejecen mal: cada cambio de *model* obliga a regenerar el archivo, no se ve qué dato importa en cada test y todos los tests comparten los mismos datos. Por eso se usan *factories*.

```python
# catalogo/tests/factories.py
import factory
from factory.django import DjangoModelFactory

from catalogo.models import Autor, Ejemplar, Libro


def isbn13_valido(n: int) -> str:
    base = f"978{n:09d}"
    control = (10 - sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(base)) % 10) % 10
    return base + str(control)


class AutorFactory(DjangoModelFactory):
    class Meta:
        model = Autor
        django_get_or_create = ("slug",)

    nombre = factory.Faker("name", locale="es_ES")
    slug = factory.Sequence(lambda n: f"autor-{n}")


class LibroFactory(DjangoModelFactory):
    class Meta:
        model = Libro
        skip_postgeneration_save = True

    titulo = factory.Faker("sentence", nb_words=3, locale="es_ES")
    isbn = factory.Sequence(isbn13_valido)
    paginas = factory.Faker("pyint", min_value=80, max_value=900)

    @factory.post_generation
    def autores(self, create, extracted, **kwargs):
        if not create:
            return
        for autor in extracted or [AutorFactory()]:
            self.autores.add(autor)


class EjemplarFactory(DjangoModelFactory):
    class Meta:
        model = Ejemplar

    libro = factory.SubFactory(LibroFactory)
    codigo = factory.Sequence(lambda n: f"EJ-{n:05d}")
```

```python
# usuarios/tests/factories.py
class UsuarioFactory(DjangoModelFactory):
    class Meta:
        model = Usuario
        django_get_or_create = ("email",)

    email = factory.Sequence(lambda n: f"socio{n}@example.com")      # el Usuario del módulo 12 entra por email
    nombre = factory.Faker("first_name", locale="es_ES")
    apellidos = factory.Faker("last_name", locale="es_ES")
    password = factory.django.Password("clave-segura-123")          # guarda el hash, como set_password

    class Params:
        bibliotecario = factory.Trait(is_staff=True)       # UsuarioFactory(bibliotecario=True)
```

```python
# prestamos/tests/factories.py
class PrestamoFactory(DjangoModelFactory):
    class Meta:
        model = Prestamo

    ejemplar = factory.SubFactory(EjemplarFactory, estado=Ejemplar.Estado.PRESTADO)
    socio = factory.SubFactory(UsuarioFactory)
    fecha_limite = factory.LazyFunction(lambda: timezone.now() + timedelta(days=14))

    class Params:
        vencido = factory.Trait(fecha_limite=factory.LazyFunction(lambda: timezone.now() - timedelta(days=3)))
```

Cada declaración, qué hace:

| Declaración | Qué hace | En el código |
|---|---|---|
| `Sequence(lambda n: …)` | Un valor distinto en cada objeto (0, 1, 2…): para campos `unique` | `isbn`, `codigo`, `email` |
| `Faker("name")` | Un dato realista al azar | `nombre`, `titulo` |
| `SubFactory(OtraFactory)` | Crea también el objeto de la *foreign key* | `Ejemplar.libro` |
| `LazyFunction(f)` | Llama a `f` **al crear cada objeto**, no al importar (con `timezone.now()` directamente, todos compartirían la hora del arranque) | `fecha_limite` |
| `@post_generation` | Código **después** de guardar: para *many-to-many*, que necesitan el `pk`. `extracted` es lo que pasaste (`LibroFactory(autores=[…])`); `create` es `False` con `.build()` | `autores` |
| `Params` + `Trait` | Un estado con nombre que cambia varios campos | `PrestamoFactory(vencido=True)` |
| `django_get_or_create` | Si ya existe uno con ese valor, lo reutiliza en vez de fallar por `unique` | `slug`, `email` |
| `skip_postgeneration_save` | No hace un segundo `save()` tras el `post_generation` (añadir a una M2M no lo necesita) | `LibroFactory` |

> 🔎 **Comprobado:** con `PostGenerationMethodCall("set_password", ...)` y `skip_postgeneration_save = True`, la contraseña se fija **solo en memoria**: `usuario.check_password()` da `True` en el *test*, pero el *login* por la API falla porque en la BD no hay *hash*. `factory.django.Password` calcula el *hash* antes de crear el objeto y evita el problema.

```python
EjemplarFactory()                                  # crea libro, autor y ejemplar
EjemplarFactory.create_batch(5, libro=libro)
LibroFactory(autores=[tolkien], titulo="El hobbit")
PrestamoFactory(vencido=True)
LibroFactory.build()                               # sin guardar en BD (tests unitarios)
```

### La alternativa rápida: model_bakery

**model_bakery** (antes *model_mommy*) no necesita definir nada: lee el *model* y rellena cada campo obligatorio con un valor aleatorio válido, creando también las *foreign keys* obligatorias.

```bash
uv add --dev model-bakery
```

```python
from model_bakery import baker

mov = baker.make(Movimiento)                                   # crea también la Cuenta y su Hogar
movs = baker.make(Movimiento, concepto="NETFLIX", _quantity=3)
sin_guardar = baker.prepare(Movimiento, importe="-9.99")       # como .build(): sin BD
con_categoria = baker.make(Movimiento, _fill_optional=["categoria"])   # rellena también esa FK opcional
misma_cuenta = baker.make(Movimiento, cuenta=mov.cuenta, _quantity=2)
```

🔎 Probado con un *model* `Movimiento` (FK obligatoria a `Cuenta`, que la tiene a `Hogar`): los tres *tests* pasan, pero los datos son **aleatorios de verdad**: `concepto="FlhbsSFqLPXDyQkrVBsD"`, `importe=503416204.97`.

| | factory-boy | model_bakery |
|---|---|---|
| Preparación | Una *factory* por *model* | Ninguna |
| Datos | Realistas (Faker, secuencias, `LazyAttribute`) y **coherentes** entre campos | Aleatorios: válidos para la BD, no para tu negocio |
| Estados con nombre (`PrestamoFactory(vencido=True)`) | Sí (`Trait`) | No (las *recipes* se acercan) |
| Cuándo | El proyecto, los datos de los que dependen las reglas | *Tests* de un *model* concreto o de *permissions*, donde los demás campos dan igual |

En este curso usamos factory-boy porque los *tests* de lógica de negocio dependen de que los datos tengan sentido (un importe de 500 millones dispara alertas de presupuesto que nadie esperaba). Pero en un proyecto que ya usa baker, lo que importa es lo mismo: **solo especificar en el *test* lo que el *test* comprueba**.

## 5. *Fixtures* de pytest

```python
# conftest.py
import pytest

from usuarios.tests.factories import UsuarioFactory


@pytest.fixture
def socio(db):                               # `db` activa el acceso a la BD
    return UsuarioFactory()


@pytest.fixture
def bibliotecario(db):
    return UsuarioFactory(bibliotecario=True)
```

Con DRF (a partir del módulo 32), dos más, que usan §7 y §8:

```python
# conftest.py (añade, cuando tengas DRF)
from rest_framework.test import APIClient


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def api_socio(api, socio):
    api.force_authenticate(socio)            # sin pasar por login/JWT: rápido
    return api
```

Cómo funciona una *fixture*:

1. Un test la recibe poniendo **su nombre como argumento**. pytest la busca en el archivo y en los `conftest.py` de las carpetas de arriba, sin `import`.
2. Una *fixture* puede pedir otras: `api_socio(api, socio)`.
3. Con `yield` en vez de `return`, lo de antes prepara y lo de después limpia.
4. `autouse=True`: se aplica a todos los tests sin pedirla (la `cache_limpia` del módulo 23).
5. La BD se pide de tres formas equivalentes: el argumento `db`, `@pytest.mark.django_db` sobre el test, o `pytestmark = pytest.mark.django_db` al principio del archivo, para todos (§6). `transactional_db` equivale a `@pytest.mark.django_db(transaction=True)`. Sin ninguna, el test falla con *Database access not allowed*.

`db` (*transaction* por *test*), `transactional_db` (como `TransactionTestCase`), `client`, `admin_client`, `settings` (cambia *settings* solo en ese *test*), `django_assert_num_queries`, `django_capture_on_commit_callbacks`, `mailoutbox`… vienen con pytest-django.

## 6. *Tests* de *services* (la lógica de negocio)

```python
# prestamos/tests/test_services.py
import pytest

from catalogo.models import Ejemplar
from catalogo.tests.factories import EjemplarFactory
from prestamos.services import EjemplarNoDisponible, prestar


pytestmark = pytest.mark.django_db


def test_prestar_marca_ejemplar_como_prestado(socio):
    ejemplar = EjemplarFactory()

    prestamo = prestar(ejemplar.pk, socio)

    ejemplar.refresh_from_db()
    assert ejemplar.estado == Ejemplar.Estado.PRESTADO
    assert prestamo.socio == socio


def test_no_presta_ejemplar_ya_prestado(socio):
    ejemplar = EjemplarFactory(estado=Ejemplar.Estado.PRESTADO)
    with pytest.raises(EjemplarNoDisponible):
        prestar(ejemplar.pk, socio)


@pytest.mark.parametrize("estado", [Ejemplar.Estado.PRESTADO, Ejemplar.Estado.BAJA])
def test_solo_presta_disponibles(socio, estado):
    with pytest.raises(EjemplarNoDisponible):
        prestar(EjemplarFactory(estado=estado).pk, socio)
```

`prestar()` carga **su propia** instancia del ejemplar y la guarda; la variable `ejemplar` del test sigue con los valores antiguos hasta que la recargas con `refresh_from_db()`.

Estructura **Arrange / Act / Assert** (preparar, actuar, comprobar), un comportamiento por *test* y nombres que describen la regla.

## 7. *Tests* de *views* y API

Estos tests y los del §8 son de la API que construirás en la Parte 2 (módulos 32-39): léelos ahora y ejecútalos cuando la tengas. Con lo que ya hay, el mismo caso se prueba con el `client` de Django: `client.force_login(socio)` y `client.get(...)` sobre una *view* que filtre por dueño.

```python
def test_socio_no_ve_prestamos_de_otro(api_socio):
    ajeno = PrestamoFactory()                                 # de otro socio
    r = api_socio.get(f"/api/v1/prestamos/{ajeno.pk}/")
    assert r.status_code == 404                               # ni siquiera revela que existe


def test_anonimo_recibe_401(api):
    assert api.get("/api/v1/prestamos/").status_code == 401


def test_listado_de_libros(api_socio):
    LibroFactory.create_batch(3)
    r = api_socio.get("/api/v1/libros/", {"ordering": "titulo"})
    assert r.status_code == 200
    assert r.json()["count"] == 3
```

Por cada *endpoint*: el caso feliz (*happy path*), la validación (400), la *authentication* (401), los *permissions* (403/404) y el número de *queries*. DRF tiene su propio módulo de *testing* (39).

## 8. Controlar el número de *queries*

```python
def test_listado_sin_n_mas_1(api_socio, django_assert_num_queries):
    LibroFactory.create_batch(20)
    with django_assert_num_queries(4):          # COUNT (paginación) + libros + autores + géneros (prefetch)
        api_socio.get("/api/v1/libros/")
```

Con `force_authenticate` no hay *query* de sesión ni de usuario: las cuatro son del listado. Antes de fijar el número, mira cuáles son: `with django_assert_num_queries(0): …` falla enseñándolas todas.

Si alguien quita un `prefetch_related`, el *test* falla con la lista de *queries*. Con 20 objetos (no 1) para que un N+1 se note.

`django_assert_max_num_queries(n)` es más tolerante. Y con **`FETCH_RAISE`** (Django 6.1, módulo 09) en el *QuerySet* de un *service* crítico, cualquier *lazy loading* lanza `FieldFetchBlocked` en los *tests*:

```python
# prestamos/selectors.py — funciones que devuelven querysets ya optimizados
def prestamos_activos_con_detalle(socio):
    return (Prestamo.objects.filter(socio=socio, estado=Prestamo.Estado.ACTIVO)
            .select_related("ejemplar__libro"))


# test
from django.db import models

def test_selector_no_deja_cargas_perezosas(socio):
    PrestamoFactory.create_batch(5, socio=socio)
    qs = prestamos_activos_con_detalle(socio).fetch_mode(models.FETCH_RAISE)
    titulos = [p.ejemplar.libro.titulo for p in qs]      # FieldFetchBlocked si falta el select_related
    assert len(titulos) == 5
```

## 9. *Mocks*: aislar lo externo

Simula **lo que no controlas** (APIs, IA, SMTP, el reloj), no tu propio código. Este primer ejemplo es de Gastos (módulo 74), solo para leer; el ejecutable es el de la subsección siguiente.

```python
def test_procesar_ticket_guarda_gasto(db, mocker):
    ticket = TicketFactory()
    mocker.patch("tickets.tasks.cliente_ia.extraer_ticket", return_value=DatosTicket(
        comercio="Mercadona", fecha=date(2026, 11, 3), total=Decimal("23.45"), lineas=[],
    ))

    procesar_ticket(ticket.pk)

    gasto = Gasto.objects.get(ticket=ticket)
    assert gasto.importe == Decimal("23.45")


def test_ticket_queda_en_error_si_la_ia_falla(db, mocker):
    ticket = TicketFactory()
    mocker.patch("tickets.tasks.cliente_ia.extraer_ticket", side_effect=ErrorIA("timeout"))
    with pytest.raises(ErrorIA):
        procesar_ticket(ticket.pk)
    ticket.refresh_from_db()
    assert ticket.estado == Ticket.Estado.ERROR
```

- Parchea **donde se usa** (`tickets.tasks.cliente_ia`), no donde se define.
- HTTP: **respx** (módulo 27). Emails: `mailoutbox` (módulo 22). Archivos: `InMemoryStorage`.

### `unittest.mock` por debajo: un pago simulado

`mocker` (de **pytest-mock**) es una envoltura (*wrapper*) de **`unittest.mock`**, la librería estándar. Conviene conocer las dos: en proyectos con `TestCase` de Django verás `patch` como *decorator* o como `with`. Un *service* que cobra con una pasarela de pago (*payment gateway*: Stripe, Redsys…) que **nunca** debe llamarse desde un *test*:

```python
# pagos/pasarela.py
class PagoRechazado(Exception):
    pass


def cobrar(importe_cent: int, token_tarjeta: str) -> str:
    """Llamaría a la API de la pasarela (Stripe, Redsys…). En los tests NUNCA se ejecuta."""
    raise RuntimeError("¡un test ha llamado a la pasarela de verdad!")
```

```python
# pagos/servicios.py
from . import pasarela


def pagar_suscripcion(usuario: dict, token: str) -> dict:
    try:
        id_cobro = pasarela.cobrar(499, token)
    except pasarela.PagoRechazado as e:
        return {"ok": False, "motivo": str(e)}
    return {"ok": True, "cobro": id_cobro, "usuario": usuario["email"]}
```

```python
# pagos/tests/test_pagos.py
from unittest.mock import patch

from pagos import servicios
from pagos.pasarela import PagoRechazado


# unittest.mock.patch como decorador: el mock llega como argumento
@patch("pagos.servicios.pasarela.cobrar", return_value="ch_123")
def test_pago_correcto(cobrar):
    r = servicios.pagar_suscripcion({"email": "ana@example.com"}, "tok_visa")
    assert r == {"ok": True, "cobro": "ch_123", "usuario": "ana@example.com"}
    cobrar.assert_called_once_with(499, "tok_visa")          # se llamó UNA vez, con esos argumentos


# como gestor de contexto; side_effect lanza una excepción en lugar de devolver
def test_tarjeta_rechazada():
    with patch("pagos.servicios.pasarela.cobrar", side_effect=PagoRechazado("fondos insuficientes")) as cobrar:
        r = servicios.pagar_suscripcion({"email": "ana@example.com"}, "tok_sin_fondos")
    assert r == {"ok": False, "motivo": "fondos insuficientes"}
    assert cobrar.call_count == 1


# pytest-mock: lo mismo, sin anidar ni decorar; se deshace solo al acabar el test
def test_con_mocker(mocker):
    cobrar = mocker.patch("pagos.servicios.pasarela.cobrar", return_value="ch_456")
    servicios.pagar_suscripcion({"email": "luis@example.com"}, "tok_mc")
    assert cobrar.call_args.args == (499, "tok_mc")
```

- **`return_value`** fija lo que devuelve; **`side_effect`** lanza una excepción (o, con una lista, devuelve un valor distinto en cada llamada: `side_effect=[Timeout(), "ch_1"]` para probar un *retry*).
- **Comprueba cómo se llamó**: `assert_called_once_with(...)`, `call_count`, `call_args`. Un *mock* que devuelve lo correcto pero al que se llama con el importe equivocado es justo el error que quieres atrapar.
- La pasarela de verdad lanza `RuntimeError` si alguien la llama: si un *test* se olvida de parchearla, falla en lugar de cobrar (o de llamar al *sandbox* de Stripe, lento y que necesita red).
- 🔎 Los tres *tests* pasan con pytest y pytest-mock.

Aquí daría igual parchear `pagos.pasarela.cobrar`, porque `servicios.py` busca `pasarela.cobrar` en cada llamada. La regla "parchea **donde se usa**" importa cuando el código probado importa la función directamente:

| En `servicios.py` | ¿Qué hay que parchear? |
|---|---|
| `from . import pasarela` y llama a `pasarela.cobrar` | `pagos.pasarela.cobrar` o `pagos.servicios.pasarela.cobrar`: es el mismo objeto |
| `from .pasarela import cobrar` y llama a `cobrar` | Solo `pagos.servicios.cobrar` |

En el segundo caso, `servicios.py` tiene **su propia referencia** a la función. `patch("pagos.pasarela.cobrar")` cambiaría el nombre dentro de `pasarela`, pero `servicios.cobrar` seguiría apuntando a la real: el test llamaría a la pasarela de verdad (aquí, `RuntimeError`).

## 10. El tiempo

```python
import time_machine

def test_multa_por_retraso(db):
    limite = datetime(2026, 11, 11, 9, 0, tzinfo=ZoneInfo("Europe/Madrid"))
    prestamo = PrestamoFactory(fecha_limite=limite)
    with time_machine.travel(limite + timedelta(days=4), tick=False):   # 4 días tarde
        assert calcular_multa(prestamo).importe_base == Decimal("2.00")   # 0,50 €/día
```

Una fecha **absoluta** y el reloj movido a "4 días después": el test dice exactamente qué caso prueba. `tick=False` congela el reloj; sin él, arranca en esa hora y sigue avanzando.

Prueba los bordes (*edge cases*): el último segundo del plazo, el cambio de día en otra *time zone*, el cambio de hora, el 29 de febrero.

## 11. `on_commit`, *signals* y *tasks*

```python
def test_prestar_encola_confirmacion(socio, mocker, django_capture_on_commit_callbacks):
    tarea = mocker.patch("prestamos.services.enviar_confirmacion_prestamo")
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = prestar(EjemplarFactory().pk, socio)
    tarea.enqueue.assert_called_once_with(prestamo.pk)
```

> 🔎 **Comprobado:** `mocker.patch("...enviar_confirmacion_prestamo.enqueue")` **falla** con una *task* de `django.tasks`: las *tasks* son *dataclasses* congeladas (*frozen*) y, al deshacer el *patch*, salta `FrozenInstanceError: cannot delete field 'enqueue'`. Sustituye la *task* entera en el módulo que la usa. (Con Celery sí se puede parchear `.delay`, como en el módulo 26.)

Sin `django_capture_on_commit_callbacks` los `on_commit` **nunca** se ejecutan en un *test* con `db` (la *transaction* se deshace, no se confirma).

- ***Tasks* de Celery:** con `CELERY_TASK_ALWAYS_EAGER`, `tarea.delay(…)` se ejecuta en el acto dentro del *test*: prueba su efecto (`tarea.delay(pk).get()`). Los *retries*, con `tarea.apply()` y la *fixture* `celery_sin_propagar` (módulo 26 §18).
- ***Signals*:** prueba el efecto, no el mecanismo: crea el objeto y comprueba lo que el *receiver* debía hacer. Para aislar un *test* de un *receiver*, `factory.django.mute_signals(post_save)`.

## 12. Concurrencia

Las *race conditions* (dos *requests* a la vez prestan el mismo ejemplar) se prueban con *threads* y `transactional_db` (cada *thread* necesita su conexión y *transactions* reales). **Requiere PostgreSQL** (SQLite no soporta `select_for_update`):

```python
import time
from concurrent.futures import ThreadPoolExecutor

from django.db import connection


@pytest.fixture
def ventana_de_carrera(mocker):
    """Hace lenta la creación del préstamo para que los dos hilos se solapen SIEMPRE."""
    crear = Prestamo.objects.create

    def lento(**kwargs):
        time.sleep(0.3)
        return crear(**kwargs)

    mocker.patch.object(Prestamo.objects, "create", side_effect=lento)


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_dos_prestamos_simultaneos_solo_uno_gana(ventana_de_carrera):
    ejemplar = EjemplarFactory()
    socios = UsuarioFactory.create_batch(2)

    def intentar(socio):
        try:
            prestar(ejemplar.pk, socio)
            return "ok"
        except EjemplarNoDisponible:
            return "no"
        finally:
            connection.close()

    with ThreadPoolExecutor(2) as pool:
        resultados = sorted(pool.map(intentar, socios))
    assert resultados == ["no", "ok"]
```

La *fixture* `ventana_de_carrera` abre la ventana: hace lento el `create` del préstamo (0,3 s) para que los dos *threads* se solapen **siempre**. Sin ella, los dos rara vez llegan a la vez y el *test* pasaría casi siempre **aunque quitaras el `select_for_update()`**: no probaría nada. 🔎 Comprobado: con la ventana, quitar el `select_for_update()` hace fallar el *test* (los dos *threads* ven el ejemplar disponible y la *constraint* de la BD lanza `IntegrityError` en el segundo). `serialized_rollback=True` devuelve, al acabar, los datos de las *data migrations* que el `transaction=True` borra.

> ⚠️ **`--reuse-db` y las *data migrations* no se llevan bien.** `--reuse-db` conserva la BD de test entre ejecuciones (arranca más rápido). Pero los *tests* transaccionales (`transaction=True`: Channels en el módulo 25, concurrencia en la sección 12) **vacían todas las tablas** al terminar, incluidos los *groups* y géneros que crearon tus *data migrations*. `serialized_rollback=True` los restaura, pero solo si la BD se creó en esa misma ejecución. Comprobado: con `--reuse-db`, la **segunda** ejecución de la *suite* falla en todos los *tests* que necesitan esos *groups*. Si lo usas, recrea la BD cuando cambien las *migrations* o falle algo raro (`pytest --create-db`). En la biblioteca no lo ponemos por defecto; Gastos sí lo lleva en su `pytest.ini` (módulo 71), y ahí funciona porque sus *tests* no dependen de filas creadas por *data migrations*: los *groups* se crean en código con `get_or_create` (`core/grupos.py`) y lo demás con *factories* (comprobado: la segunda ejecución con `--reuse-db` también pasa).

## 13. *Coverage* y CI

```bash
uv run pytest --cov --cov-report=term-missing --cov-fail-under=85
uv run pytest -n auto              # en paralelo con pytest-xdist
uv run pytest -k prestar -x --lf   # solo los que coinciden, para al primer fallo, los que fallaron la última vez
```

Con `-n auto`, cada proceso tiene **su propia base de test** (`test_biblioteca_gw0`, `test_biblioteca_gw1`…), así que los tests no se pisan los datos. Lo que **no** es de una base sino de todo el servidor de PostgreSQL (los roles, la configuración de un rol) sí se comparte: si una migración lo crea, varios procesos pueden intentarlo a la vez. Lo verás en el módulo 101.

```toml
[tool.coverage.run]
source = ["."]
omit = ["*/migrations/*", "*/tests/*", "config/*", "manage.py"]
branch = true
```

La *coverage* dice qué **no** está probado, no que lo probado esté bien: 100 % de *coverage* con `assert True` no vale nada. Apunta a cubrir bien *services*, *permissions* y casos de error.

En la CI (módulo 66) también: `makemigrations --check --dry-run` (que no falten *migrations*), `check --deploy`, `ruff`, `mypy` opcional.

---

## ❌ Errores típicos

- *Tests* que dependen del orden o de datos de otro *test* (*cache* sin limpiar, ids fijos).
- Crear datos con `objects.create` y 15 campos en cada *test* (usa *factories*).
- *Mockear* tu propio código hasta que el *test* no prueba nada.
- SQLite en *tests* y PostgreSQL en producción.
- No probar los *permissions* (lo más crítico de una API).
- Olvidar `django_capture_on_commit_callbacks` y creer que la *task* no se encola.
- `time.sleep` en *tests* (usa `time_machine` o elimina la espera).
- *Password hasher* real en *tests* (lentísimo).

---

## 🏋️ Ejercicio

1. Configura pytest-django con `config.settings.test` y crea las *factories* de `Autor`, `Libro`, `Ejemplar`, `Usuario` y `Prestamo`.
2. Escribe los *tests* de `prestar()` (feliz, no disponible parametrizado, `on_commit`) y de `informe_socios()` (número de *queries*).
3. Escribe el *test* de concurrencia contra PostgreSQL y comprueba que **falla** si quitas `select_for_update()`.
4. Con `time_machine`, prueba el cálculo de multas en el borde del plazo.
5. Alcanza un 85 % de *coverage* en `prestamos` y revisa con `--cov-report=html` qué ramas no se prueban.

<details>
<summary>Solución</summary>

**1. Configuración y *factories*.** `uv add --dev pytest-cov pytest-xdist` (el resto ya lo tienes de módulos anteriores). En `pyproject.toml`, la sección `[tool.pytest.ini_options]` del §3 (sin `--reuse-db`) y `[tool.coverage.run]` del §13 (añade `"conftest.py"` a `omit`). Las tres *factories* del §4, en `catalogo/tests/factories.py`, `usuarios/tests/factories.py` (crea `usuarios/tests/__init__.py` si no existe) y:

```python
# prestamos/tests/factories.py
from datetime import timedelta

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from catalogo.models import Ejemplar
from catalogo.tests.factories import EjemplarFactory
from prestamos.models import Prestamo
from usuarios.tests.factories import UsuarioFactory


class PrestamoFactory(DjangoModelFactory):
    class Meta:
        model = Prestamo

    ejemplar = factory.SubFactory(EjemplarFactory, estado=Ejemplar.Estado.PRESTADO)
    socio = factory.SubFactory(UsuarioFactory)
    fecha_limite = factory.LazyFunction(lambda: timezone.now() + timedelta(days=14))

    class Params:
        vencido = factory.Trait(
            fecha_limite=factory.LazyFunction(lambda: timezone.now() - timedelta(days=3))
        )
```

```python
# usuarios/tests/factories.py
import factory
from factory.django import DjangoModelFactory

from usuarios.models import Usuario


class UsuarioFactory(DjangoModelFactory):
    class Meta:
        model = Usuario
        django_get_or_create = ("email",)

    email = factory.Sequence(
        lambda n: f"socio{n}@example.com"
    )  # el Usuario del módulo 12 entra por email
    nombre = factory.Faker("first_name", locale="es_ES")
    apellidos = factory.Faker("last_name", locale="es_ES")
    password = factory.django.Password("clave-segura-123")  # guarda el hash, como set_password

    class Params:
        bibliotecario = factory.Trait(is_staff=True)  # UsuarioFactory(bibliotecario=True)
```

El `conftest.py` raíz acumula ya las *fixtures* de varios módulos:

```python
# conftest.py — fixtures compartidas por todos los tests
import pytest
from django.conf import settings
from django.core.cache import cache
from django.utils import translation

from usuarios.tests.factories import UsuarioFactory


@pytest.fixture(autouse=True)
def idioma_por_defecto():
    """Una petición con Accept-Language deja el idioma activado en el hilo (módulo 28)."""
    translation.activate(settings.LANGUAGE_CODE)
    yield
    translation.activate(settings.LANGUAGE_CODE)


@pytest.fixture(autouse=True)
def cache_limpia():
    """Cada test empieza con la caché vacía (módulo 23): sin esto, un test ve lo que dejó otro."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def celery_sin_propagar(settings):
    """Para probar reintentos en modo eager (módulo 26).

    Con CELERY_TASK_EAGER_PROPAGATES, el primer self.retry() sale como excepción Retry.
    Sin propagar, apply() encadena los reintentos en el momento (sin esperar el backoff).
    Celery lee los CELERY_* de los settings de Django al consultarlos: basta con cambiarlos aquí.
    """
    settings.CELERY_TASK_EAGER_PROPAGATES = False


@pytest.fixture
def socio(db):  # `db` activa el acceso a la BD (módulo 31)
    return UsuarioFactory()


@pytest.fixture
def bibliotecario(db):
    return UsuarioFactory(bibliotecario=True)
```

`idioma_por_defecto` evita que un *test* dependa del orden: una *request* con `Accept-Language: en` deja el idioma activado en el *thread* (módulo 28), y los *tests* que vengan detrás, como los de *templates* del módulo 21, recibirían `"Good morning"` en vez del saludo en español.

**2, 3 y 4. *Tests* de *services*:**

```python
"""Ejercicio del módulo 31: tests de servicios con factories, consultas, concurrencia y tiempo."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
import time_machine
from django.db import IntegrityError, connection
from django.utils import timezone

from catalogo.models import Ejemplar
from catalogo.tests.factories import EjemplarFactory
from prestamos.models import Multa, Prestamo
from prestamos.services import EjemplarNoDisponible, informe_socios, prestar
from prestamos.tasks import calcular_multas
from prestamos.tests.factories import PrestamoFactory
from usuarios.tests.factories import UsuarioFactory

pytestmark = pytest.mark.django_db


# ── 2. prestar() ──
def test_prestar_marca_ejemplar_como_prestado(socio):
    ejemplar = EjemplarFactory()

    prestamo = prestar(ejemplar.pk, socio)

    ejemplar.refresh_from_db()
    assert ejemplar.estado == Ejemplar.Estado.PRESTADO
    assert prestamo.socio == socio
    assert prestamo.fecha_limite > timezone.now() + Prestamo.DURACION - timedelta(minutes=1)


@pytest.mark.parametrize(
    "estado",
    [Ejemplar.Estado.PRESTADO, Ejemplar.Estado.REPARACION, Ejemplar.Estado.BAJA],
)
def test_solo_presta_disponibles(socio, estado):
    with pytest.raises(EjemplarNoDisponible):
        prestar(EjemplarFactory(estado=estado).pk, socio)
    assert not Prestamo.objects.exists()


def test_prestar_encola_confirmacion(socio, mocker, django_capture_on_commit_callbacks):
    # Las tareas de django.tasks son dataclasses congeladas: no se puede parchear .enqueue,
    # se sustituye la tarea entera en el módulo que la usa
    tarea = mocker.patch("prestamos.services.enviar_confirmacion_prestamo")
    with django_capture_on_commit_callbacks(execute=True):
        prestamo = prestar(EjemplarFactory().pk, socio)
    tarea.enqueue.assert_called_once_with(prestamo.pk)


def test_sin_commit_no_se_encola(socio, mocker, django_capture_on_commit_callbacks):
    tarea = mocker.patch("prestamos.services.enviar_confirmacion_prestamo")
    with django_capture_on_commit_callbacks(execute=False):
        prestar(EjemplarFactory().pk, socio)
    tarea.enqueue.assert_not_called()


# ── 2. informe_socios(): número de consultas fijo ──
@pytest.mark.parametrize("n_socios", [1, 20])
def test_informe_socios_sin_n_mas_1(n_socios, django_assert_num_queries):
    for socio in UsuarioFactory.create_batch(n_socios):
        PrestamoFactory.create_batch(2, socio=socio)
    with django_assert_num_queries(2):  # socios con su suma + préstamos activos (prefetch)
        informe = informe_socios()
    assert len(informe) == n_socios
    assert all(len(fila["activos"]) == 2 for fila in informe)


def test_informe_suma_solo_multas_pendientes(socio):
    pagada, pendiente = PrestamoFactory.create_batch(2, socio=socio, vencido=True)
    Multa.objects.create(prestamo=pagada, importe_base=Decimal("5"), pagada=True)
    Multa.objects.create(prestamo=pendiente, importe_base=Decimal("1.50"))
    (fila,) = informe_socios()
    assert fila["multas_pendientes"] == Decimal("1.50")


# ── 3. Concurrencia (PostgreSQL de verdad, cada hilo con su conexión) ──
@pytest.fixture
def ventana_de_carrera(mocker):
    """Hace lenta la creación del préstamo para que los dos hilos se solapen SIEMPRE."""
    crear = Prestamo.objects.create

    def lento(**kwargs):
        time.sleep(0.3)
        return crear(**kwargs)

    mocker.patch.object(Prestamo.objects, "create", side_effect=lento)


def dos_a_la_vez(ejemplar):
    socios = UsuarioFactory.create_batch(2)

    def intentar(socio):
        try:
            prestar(ejemplar.pk, socio)
            return "ok"
        except EjemplarNoDisponible:
            return "no"
        except IntegrityError:
            return "IntegrityError"
        finally:
            connection.close()  # cada hilo abrió su propia conexión

    with ThreadPoolExecutor(2) as pool:
        return sorted(pool.map(intentar, socios))


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_dos_prestamos_simultaneos_solo_uno_gana(ventana_de_carrera):
    assert dos_a_la_vez(EjemplarFactory()) == ["no", "ok"]
    assert Prestamo.objects.count() == 1


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_sin_select_for_update_solo_salva_la_restriccion(ventana_de_carrera, mocker):
    # Simula haber quitado select_for_update(): los dos hilos leen "disponible" a la vez
    mocker.patch.object(Ejemplar.objects, "select_for_update", return_value=Ejemplar.objects.all())
    resultados = dos_a_la_vez(EjemplarFactory())
    # El segundo choca con la UniqueConstraint del módulo 06: no hay dos préstamos (la BD lo
    # impide), pero el usuario recibe un 500 en vez de "no disponible"
    assert resultados == ["IntegrityError", "ok"]
    assert Prestamo.objects.count() == 1


# ── 4. Multas en el borde del plazo ──
def test_multa_en_el_borde_del_plazo():
    limite = timezone.make_aware(timezone.datetime(2026, 11, 15, 9, 0))
    prestamo = PrestamoFactory(fecha_limite=limite)

    with time_machine.travel(limite - timedelta(seconds=1), tick=False):
        assert calcular_multas() == 0  # el último segundo del plazo: sin multa
    with time_machine.travel(limite + timedelta(seconds=1), tick=False):
        assert calcular_multas() == 1  # un segundo tarde: ya hay multa (mínimo, un día)
    assert Multa.objects.get(prestamo=prestamo).importe_base == Decimal("0.50")
    with time_machine.travel(limite + timedelta(days=4), tick=False):
        calcular_multas()
    assert Multa.objects.get(prestamo=prestamo).importe_base == Decimal("2.00")  # 0,50 €/día
```

- **Concurrencia.** Con `select_for_update()`, el segundo *thread* **espera** a que el primero confirme, relee el ejemplar (ya prestado) y recibe `EjemplarNoDisponible`. Sin él, los dos leen "disponible". El segundo choca con la `UniqueConstraint` del módulo 06 al crear su préstamo: la base de datos evita el doble préstamo, pero el usuario ve un **error 500** en vez de un mensaje claro. Son dos *layers*: el *lock* da el comportamiento correcto y la *constraint* es la red de seguridad.
- El *mock* del segundo *test* **simula** haber quitado la línea. Para hacerlo de verdad, bórrala de `services.py`, ejecuta el primer *test* y verás `['IntegrityError', 'ok'] != ['no', 'ok']`. Después, vuelve a ponerla.
- **Bordes del plazo.** Con `tick=False` el reloj no avanza durante el *test*: `limite - 1 s` es exactamente el último segundo del plazo.

**5. *Coverage*:**

```bash
uv run pytest --cov=prestamos --cov-report=term-missing --cov-report=html
```

```text
Name                                  Stmts   Miss Branch BrPart  Cover   Missing
prestamos/backends.py                    13      2      8      3    76%   16, 19
prestamos/eventos.py                     14      1      2      0    94%   19
prestamos/models.py                      70      2      0      0    97%   127, 145
prestamos/views.py                       78      0      8      1    99%   127->129
…
TOTAL                                   474      5     56      5    98%
```

Abre `htmlcov/index.html`: las líneas en rojo no se ejecutan nunca y las amarillas son **ramas** a medias (un `if` que nunca fue falso). En `backends.py` nunca se pide `view_prestamo` sobre un objeto (línea 16) ni un permiso desconocido sobre un préstamo (línea 19): son buenos candidatos para el siguiente *test*. El proyecto entero está en un 95 %.

```bash
uv run pytest -n 4          # 182 tests: 35 s en serie, 28 s en paralelo
```

Cada *worker* de pytest-xdist usa su propia BD (`test_biblioteca_gw0`, `_gw1`…). Con *tests* transaccionales y de concurrencia no hay conflictos entre ellos.
</details>

---

## 🎤 Preguntas de entrevista

1. Diferencia entre `TestCase` y `TransactionTestCase`. ¿Cuándo necesitas el segundo?
2. ¿Qué ventajas tienen las *factories* frente a las *fixtures* JSON?
3. ¿Cómo detectarías en un *test* que un *endpoint* tiene un N+1?
4. ¿Qué *mockearías* y qué no?
5. ¿Por qué los `on_commit` no se ejecutan en los *tests* normales y cómo lo resuelves?
6. ¿Cómo probarías una *race condition*?
