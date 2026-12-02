# 82 · Proyecto: *testing* — pytest, Vitest y Playwright *end-to-end*

> **Objetivo:** cerrar la fase de construcción con una red de seguridad en tres niveles: **249 tests de *backend*** (con PostgreSQL de verdad, Celery en *eager mode*, la IA simulada (*mock*) con `respx` y el reloj controlado con `time-machine`) y una ***coverage* mínima del 85 %** que el CI hace cumplir; ***unit tests* del *frontend*** con Vitest en las piezas donde un error es caro (el *interceptor* de *authentication*, la sincronización en *real-time*, un *form* con Signal Forms); y ***end-to-end (E2E) tests* con Playwright** contra el *backend* real, con OCR de verdad, WebSocket de verdad y la IA sustituida por una *view* falsa (un *fake*). Y todo eso, en GitHub Actions.
>
> **Módulos que se aplican:** 31 (*testing* en Django), 62 (*testing* en Angular), 66 (CI), 74-81.
>
> **Documentación oficial:** [pytest-django: *fixtures*](https://pytest-django.readthedocs.io/en/latest/helpers.html) · [Coverage.py: configuration](https://coverage.readthedocs.io/en/latest/config.html) · [Testing en Angular](https://angular.dev/guide/testing) · [Playwright: web servers](https://playwright.dev/docs/test-webserver) · [Service containers en GitHub Actions](https://docs.github.com/en/actions/tutorials/use-containerized-services/use-docker-service-containers)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está el porqué de cada decisión de *testing* de Gastos, y el resto del módulo es cómo se monta.

### El problema, con un ejemplo que ya conoces

Mañana cambias el *serializer* de `Movimiento`, o el *interceptor* de autenticación. ¿Qué se ha roto? Para saberlo a mano tendrías que entrar, crear un gasto, subir un ticket, esperar al OCR, importar un extracto y abrir Soporte. Son veinte minutos por cambio, así que **no lo harás**, y el fallo lo encontrará un usuario.

Así que automatizas. Y al automatizar aparecen cuatro trampas, una por cada pieza de este módulo:

1. **Los servicios externos.** La IA cuesta dinero, tarda y no contesta dos veces lo mismo. Un test que la llama es lento, caro y *flaky* (a veces pasa y a veces no). Solución: sustituirla por un ***test double*** (`respx`, una vista falsa).
2. **Lo que pasa después del `COMMIT`.** Gastos encola las *tasks* en `transaction.on_commit` (módulo 26). Un test de Django corre dentro de una *transaction* que **nunca se confirma**, así que la tarea no se encola nunca. Solución: `django_capture_on_commit_callbacks`.
3. **El *state* que se cuela de un test a otro.** La *cache* en memoria vive lo que vive el proceso: un *throttle* que un test agotó hace fallar al siguiente, pero solo **en cierto orden**. Solución: una *fixture* `autouse` que la vacía.
4. **Lo que solo se ve en un navegador.** *Cookies*, el *proxy*, el WebSocket, un botón que el CSS tapa. Ningún *unit test* lo ve. Solución: unos pocos ***end-to-end (E2E) tests*** con Playwright.

### La idea en una imagen: la *test pyramid*

![La test pyramid de Gastos: unit, integration y E2E](img/82-piramide.svg)

- **Abajo, muchos y baratos**: los *unit tests* prueban lógica aislada (un lector de CSV, el *refresh* único del *interceptor*) en milisegundos.
- **En medio, la mayoría del *backend***: los *integration tests* llaman a la API con `APIClient` contra un **PostgreSQL de verdad**. Prueban *permissions*, *transactions*, *signals* y *tasks* **juntos**.
- **Arriba, pocos y caros**: ocho E2E con Playwright. No repiten cada regla de negocio, solo **los recorridos que, si fallan, la app no sirve**.
- **Cada nivel atrapa lo que el de abajo no ve.** Una *race condition* de carga, un 429 sin mensaje o una *cookie* de *refresh* que rota solo se ven desde un navegador (§4): ningún *unit test* los encuentra.

Es como **revisar un coche**: cada pieza en el banco de pruebas (*unit*), el motor montado (*integration*) y una vuelta por la ciudad (E2E). Solo con la vuelta no sabrías qué pieza falla; solo con el banco no sabrías si el coche arranca.

### Qué es de verdad y qué es falso

La pregunta de cada nivel es **qué sustituyes y qué dejas real**:

![Qué es real y qué es un fake en pytest, en los E2E y en producción](img/82-dobles.svg)

La regla: **se sustituye lo que está fuera de tu control** (la IA: dinero, Internet, respuestas distintas) **o lo que exige otro proceso** (el *worker* de Celery, Redis). Lo que quieres probar se queda real: PostgreSQL (el `select_for_update` o la búsqueda *trigram* no existen en SQLite) y Tesseract en los E2E.

Los nombres de los *test doubles* se confunden mucho, y son pregunta de entrevista:

| *Test double* | Qué es | En Gastos |
|---|---|---|
| ***Fake*** | Una implementación de verdad, pero simplificada | La vista `/e2e/ia/` que contesta como Chat Completions; `InMemoryChannelLayer` |
| ***Stub*** | Devuelve una respuesta programada; no comprueba nada | `mocker.patch(..., side_effect=...)` para que Redis "esté caído" |
| ***Mock*** | Respuesta programada **y** comprueba cómo lo llamaron | `respx_mock`: si la IA no recibe la llamada esperada, el test falla |
| ***Spy*** | Envuelve el objeto real y apunta las llamadas | `vi.spyOn(queryClient, 'invalidateQueries')` en el test de `Sincronizacion` |

### Pruébalo: dos trampas en 50 líneas

Un archivo, Django sin proyecto. El primer par de tests muestra la trampa del `on_commit`; el segundo, la *cache* que pasa de un test a otro.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/82-tests/` (la crea el primer comando), fuera de Gastos. Crea ahí `test_gastos.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto de Django ni *virtual environment*: `uv run --with` instala lo necesario para esa ejecución y el propio archivo configura Django con `settings.configure()`. Los tests usan `unittest` y el `TestCase` de Django: no hace falta pytest (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/82-tests && cd ~/cursos/labs/82-tests
# crea test_gastos.py con el código de abajo
uv run --with 'django==6.1.*' python test_gastos.py
```

```python
# test_gastos.py — dos trampas de los tests de Gastos: on_commit y la cache compartida
import unittest

import django
from django.conf import settings

settings.configure(
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
django.setup()
from django.core.cache import cache
from django.db import transaction
from django.test import TestCase

encoladas = []  # hace de cola de Celery


def subir_ticket(id):
    with transaction.atomic():
        # … aquí se guardaría el Ticket …
        transaction.on_commit(lambda: encoladas.append(id))  # encolar SOLO si el INSERT se confirma
    return 202


def subir_con_throttle(usuario):  # como el throttle de subidas: máximo 1 (para el ejemplo)
    n = cache.get(usuario, 0) + 1
    cache.set(usuario, n)
    return 429 if n > 1 else 202


class Tickets(TestCase):
    def test_1_sin_capturar(self):
        subir_ticket(1)
        self.assertIn(1, encoladas)  # el TestCase nunca hace COMMIT

    def test_2_capturando(self):
        with self.captureOnCommitCallbacks(execute=True):
            subir_ticket(2)
        self.assertIn(2, encoladas)


class Throttle(TestCase):
    def test_a(self):
        self.assertEqual(subir_con_throttle("ana"), 202)

    def test_b(self):
        self.assertEqual(subir_con_throttle("ana"), 202)  # ¿hereda la cache de test_a?


if __name__ == "__main__":
    unittest.main(verbosity=2)
```

```text
test_a (__main__.Throttle.test_a) ... ok
test_b (__main__.Throttle.test_b) ... FAIL
test_1_sin_capturar (__main__.Tickets.test_1_sin_capturar) ... FAIL
test_2_capturando (__main__.Tickets.test_2_capturando) ... ok
…
AssertionError: 429 != 202
…
AssertionError: 1 not found in []
```

Lo que tienes que ver:

- **`test_1` falla aunque el código está bien**: el `TestCase` envuelve cada test en una *transaction* que deshace al final (*rollback*), así que `on_commit` no se dispara nunca. `captureOnCommitCallbacks(execute=True)` (en pytest, la *fixture* `django_capture_on_commit_callbacks`) los ejecuta al salir del bloque.
- **`test_b` falla solo por ir detrás de `test_a`.** Ejecútalo solo (`python test_gastos.py Throttle.test_b`) y pasa. Un test que depende del orden es el *flaky test* más típico.
- Arréglalo como Gastos: añade a `Throttle` un `setUp` con `cache.clear()` (el equivalente de la *fixture* `autouse` `cache_limpia`), y `test_b` pasa en cualquier orden. La base de datos no tiene este problema: el *rollback* la limpia sola. La *cache* no está en la *transaction*.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| PostgreSQL de verdad en los tests | Probar `select_for_update`, `GeneratedField` y la búsqueda *trigram* | Con SQLite los tests pasan y producción falla |
| `django_capture_on_commit_callbacks(execute=True)` | Ejecutar lo que se encola en `on_commit` | La *task* nunca corre y el test no prueba el flujo (o falla sin motivo) |
| `CELERY_TASK_ALWAYS_EAGER` (*eager mode*) | La *task* corre en el mismo proceso, sin *broker* | Cada test necesitaría RabbitMQ y un *worker* levantados |
| `respx_mock` | Ningún test sale a Internet | Tests lentos, que gastan cuota y fallan si la IA está caída |
| `cache_limpia` (`autouse`) | Cada test empieza con la *cache* vacía | *Flaky tests* que fallan según el orden |
| `time_machine` | "El mes actual" no depende del día en que corre el test | Un test que solo falla el día 31 a las 23:30 |
| `branch = true` y `fail_under = 85` | La *coverage* mide las dos ramas de cada `if` y no puede bajar | La cobertura cae poco a poco sin que nadie se entere |
| `provideHttpClientTesting` + `HttpTestingController` | Los *interceptors* reales sobre un HTTP falso | Pruebas el *component* sin el tratamiento de errores de la app real |
| Una `QueryClient` nueva y sin *retries* por test | Aislamiento y velocidad | Un error se reintenta tres veces (segundos) o se ve la *cache* del test anterior |
| `getByRole('button', { name: 'Guardar' })` | Buscar como un *screen reader* | Tests que se rompen al cambiar una clase CSS, y botones que nadie puede usar sin ratón |
| `needs: [backend, frontend]` en el CI | Los E2E solo corren si lo barato ya pasó | Diez minutos de E2E para descubrir un fallo que Vitest daba en siete segundos |

### Dónde encaja en Gastos

- **Antes**: todo lo construido en los módulos 71-81. Este módulo no añade funciones, añade la **red de seguridad**. Los tests de cada fase ya existían en sus módulos; aquí se ordenan, se completan y se meten en el CI.
- **Archivos**: `backend/conftest.py` (*fixtures* comunes), `[tool.coverage]` en `backend/pyproject.toml`, `config/settings/test.py` y `config/settings/e2e.py` con `config/urls_e2e.py` (la IA falsa y los correos), el comando `preparar_e2e`, `frontend/src/app/testing/proveedores.ts`, `frontend/playwright.config.ts`, `frontend/e2e/` y el *job* `e2e` de `.github/workflows/ci.yml`.
- **Después**, el módulo 83 publica una versión solo si este CI pasa en verde: los tests son la puerta del *deployment*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "Tienes un 100 % de <i>coverage</i>. ¿Tu código está bien probado?"</summary>

No necesariamente. La *coverage* dice qué líneas **se ejecutaron**, no que algo comprobara el resultado: un test sin `assert` también cubre. Es un suelo, no un objetivo. Un 60 % sí dice algo: hay código que nadie ha ejecutado nunca. Por eso Gastos usa `show_missing` para ver **qué** falta, y `branch = true` para contar las dos ramas de cada `if`.
</details>

<details>
<summary>2. Un test pasa solo y falla cuando corre toda la suite. ¿Qué buscas primero?</summary>

*State* compartido que no limpia la *transaction*: la *cache* en memoria, *caches* de proceso (el `ContentType` del §2), variables de módulo, archivos. Para destaparlo, cambia el orden (`pytest-randomly`) o ejecuta el test suelto.
</details>

<details>
<summary>3. ¿Por qué no usar la IA real en los E2E, si son "de verdad"?</summary>

Porque cuesta dinero, depende de Internet y no es determinista: el mismo ticket podría dar otra categoría y el test fallaría sin que nada esté roto. Lo que el E2E quiere probar es que **las piezas encajan** (subida, Celery, OCR, notificación, WebSocket). Para eso basta un *fake* que hable el mismo protocolo: el cliente de IA no sabe que está en un test.
</details>

<details>
<summary>4. Tu equipo quiere 200 tests E2E "para estar seguros". ¿Qué les dices?</summary>

Que la pirámide se invertiría. Serían lentos (minutos u horas), más *flaky* (más piezas, más *timing*) y, cuando fallaran, no dirían **qué** pieza falla. Las reglas de negocio van en *integration tests*, que son rápidos y precisos. Los E2E se quedan para los pocos recorridos críticos.
</details>

> **Ahora sí, el detalle.** Qué se prueba en cada nivel (§1), el *backend* con pytest, la *coverage* y las *fixtures* (§2), los *unit tests* del *frontend* con Vitest (§3), los E2E contra el *backend* real (§4) y cómo entra todo en el CI (§5). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué se prueba en cada nivel

| Nivel | Herramienta | Cuántos | Qué atrapa | Coste |
|---|---|---|---|---|
| *Unit* (*backend*) | pytest | lectores (*parsers*) de extractos, OCR, cliente de IA, *querysets* | Lógica pura: un CSV con preámbulo, un PDF de banco, una *response* de IA inservible | Milisegundos |
| *Integration* (*backend*) | pytest + `APIClient` + PostgreSQL | la mayoría | Que la API, las *permissions*, las *transactions*, los *signals* y las tareas funcionan **juntos**: subir un ticket crea el gasto; un lector recibe 403; un ajeno, 404 | Decenas de ms |
| WebSocket (*backend*) | `WebsocketCommunicator` de Channels | 4 | *Authentication* por ticket, cierre `4401`, *groups* por usuario y hogar | Decenas de ms |
| *Unit* (*frontend*) | Vitest (`ng test`) | 43 | El *refresh* único con tres 401 a la vez, qué *queries* invalida cada *event*, los *forms* y sus errores (también los de la cuenta: enlace no válido, contraseña débil) | Milisegundos |
| *End-to-end* (E2E) | Playwright | 8 | Lo que ninguno de los anteriores ve: que **las piezas encajan** en un navegador (CORS, cookies, *proxy*, WebSocket, *race conditions* de carga, CSS que tapa un botón) | Segundos |

La forma es la de siempre, la *test pyramid* (módulos 31 y 62): **muchos tests baratos abajo, pocos caros arriba**. Los E2E no prueban cada regla de negocio (*business rule*; eso ya lo hace el *backend*), sino **los recorridos (*user flows*) que, si fallan, la app no sirve**: darse de alta, crear un gasto, subir un ticket, importar un extracto y que el personal entre en Soporte.

## 2. *Backend*: pytest con *coverage*

### Ejecutar

```bash
cd backend
uv run pytest -n 4 --cov            # 4 procesos (pytest-xdist): cada uno con su propia BD de test
uv run pytest tickets -k circuito   # solo una app, solo los que coincidan
uv run pytest --lf                  # solo los que fallaron la última vez
```

`--cov` deja en `backend/` el archivo de datos `.coverage` (y `htmlcov/` si pides el informe HTML): van en `backend/.gitignore`, para que un `git add -A` no los suba.

```text
# backend/.gitignore — módulo 82: los datos de coverage
.coverage
.coverage.*
htmlcov/
```

```text
Name                                       Stmts   Miss Branch BrPart  Cover   Missing
--------------------------------------------------------------------------------------
importaciones/lectores.py                    143     10     54      6    92%   67, 74-75, 117, 139, 180-181, 187, 200, 212
tickets/services.py                          142      6     40      7    93%   100, 102, 104, 117, 163->exit, 248, 254
usuarios/api/views.py                         87      1     10      1    98%   76
…
--------------------------------------------------------------------------------------
TOTAL                                       3769    153    520     66    95%

91 files skipped due to complete coverage.
Required test coverage of 85.0% reached. Total coverage: 94.52%
249 passed in 21.43s
```

### La configuración de la *coverage*

```toml
# backend/pyproject.toml
[tool.coverage.run]
source = ["."]
omit = ["*/migrations/*", "*/tests/*", "conftest.py", "manage.py", "config/asgi.py", "config/wsgi.py", "config/settings/*", "config/urls_e2e.py", ".venv/*"]
branch = true

[tool.coverage.report]
fail_under = 85  # RNF8 (módulo 70)
show_missing = true
skip_covered = true
```

- **`branch = true`** (*branch coverage*): no basta con pasar por una línea; cuenta si se han probado **las dos ramas** de cada `if`. `163->exit` en el informe significa "nunca se ha salido de la función por ahí".
- **`fail_under = 85`** es el requisito RNF8 del módulo 70. Si la *coverage* baja, `pytest --cov` **falla**, en tu máquina y en el CI.
- **Se omite lo que no es código de la app**: *migrations*, los propios tests, los *settings* y los puntos de entrada ASGI/WSGI. Lo que **no** se omite (el comando `seed`, al 0 %) cuenta en contra a propósito: es código que alguien ejecuta.

> 🔎 **La *coverage* es un suelo, no un objetivo.** Un 92 % no dice que el código esté bien probado; un 60 % sí dice que hay partes que nadie ha ejecutado nunca. Por eso `show_missing`: lo útil del informe es **qué líneas** faltan. Lo que le falta a `usuarios/api/views.py` (98 %, le falta una línea) es la contraseña actual incorrecta y el final del restablecimiento de contraseña, probados en el módulo 35 pero no en este proyecto: un buen ejercicio (abajo).

### *Fixtures* comunes

```python
# conftest.py
@pytest.fixture(autouse=True)
def cache_limpia():
    """La caché locmem vive mientras dura el proceso: sin esto, un test hereda la del anterior (módulo 31)."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def cliente():
    """cliente(usuario) → APIClient autenticado como ese usuario."""

    def _cliente(usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    return _cliente


@pytest.fixture
def hogar_con_roles(db):
    """Un hogar con un admin, un miembro, un lector y un usuario ajeno."""
    hogar = HogarFactory()
    roles = {rol: MembresiaFactory(hogar=hogar, rol=rol).usuario for rol in Membresia.Rol.values}
    roles["ajeno"] = UsuarioFactory()
    return hogar, roles


class CuentaFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Cuenta"

    hogar = factory.SubFactory(HogarFactory)
    nombre = factory.Sequence(lambda n: f"Cuenta {n}")


class CategoriaFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Categoria"

    hogar = factory.SubFactory(HogarFactory)
    nombre = factory.Sequence(lambda n: f"Categoría {n}")


class MovimientoFactory(DjangoModelFactory):
    class Meta:
        model = "finanzas.Movimiento"

    cuenta = factory.SubFactory(CuentaFactory)
    hogar = factory.SelfAttribute("cuenta.hogar")
    fecha = factory.Faker("date_this_year")
    importe = factory.Faker("pydecimal", left_digits=3, right_digits=2, max_value=-1, min_value=-500)
    concepto = factory.Faker("company", locale="es_ES")
```

`cache_limpia` es `autouse`: se aplica a **todos** los tests sin pedirlo. Sin ella, la *cache* en memoria (que vive lo que el proceso) pasaría de un test a otro: el *throttle* de subidas, la versión del *dashboard* o un ticket de WebSocket de un test aparecerían en el siguiente, que fallaría **según el orden** en que se ejecuten (*flaky tests*, módulo 31).

> 🔎 **Las *caches* del proceso también cuentan.** `test_listado_consultas_constantes` (módulo 73) cuenta las *queries* del listado de movimientos: dos. Pero la primera vez que un proceso necesita el `ContentType` de `Movimiento` (lo pide la *generic relation* de los adjuntos), Django hace una *query* más y lo guarda en una *cache* **del proceso**. Así, el mismo test contaría tres o dos según si otro test del mismo proceso lo pidió antes, y eso depende de cómo reparta `pytest-xdist` los tests. Por eso el test hace una *request* antes de contar, como ocurre en producción, donde esa *query* se hace una vez por proceso. Moraleja: de vez en cuando, ejecuta un test suelto o cambia el orden (el *plugin* `pytest-randomly` baraja los tests en cada ejecución).

### Un *integration test* típico

`ocr_falso`, `archivo_ticket()`, `datos_ia()`, `respuesta_ia()` y `URL_IA` vienen de `tickets/tests/conftest.py` (módulo 74), y `E` es `Ticket.Estado`. En los tests de la API el OCR se sustituye (`ocr_falso`): el Tesseract real se prueba aparte, en `test_ocr.py`, y en los E2E.

```python
# tickets/tests/test_api.py
@pytest.fixture
def escenario(hogar_con_roles, ocr_falso):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar, nombre="Común")
    super_ = CategoriaFactory(hogar=hogar, nombre="Supermercado")
    return hogar, roles, cuenta, super_


def url(hogar, sufijo=""):
    return f"/api/v1/hogares/{hogar.pk}/tickets/{sufijo}"


@pytest.fixture
def subir(cliente, django_capture_on_commit_callbacks):
    """Sube un ticket ejecutando lo que se encola en on_commit (Celery en modo eager)."""

    def _subir(hogar, usuario, cuenta, archivo=None):
        with django_capture_on_commit_callbacks(execute=True):
            return cliente(usuario).post(
                url(hogar), {"archivo": archivo or archivo_ticket(), "cuenta": cuenta.pk}, format="multipart"
            )

    return _subir


def test_subir_procesa_el_ticket_y_crea_el_gasto(escenario, subir, respx_mock):
    hogar, roles, cuenta, super_ = escenario
    respx_mock.post(URL_IA).mock(return_value=respuesta_ia(datos_ia()))

    r = subir(hogar, roles["miembro"], cuenta)

    assert r.status_code == 202, r.data
    assert r.data["estado"] == E.PENDIENTE  # la respuesta sale antes de procesar
    ticket = Ticket.objects.get(pk=r.data["id"])
    assert ticket.estado == E.PROCESADO and ticket.intentos == 1
    assert ticket.archivo.name.startswith(f"tickets/{hogar.pk}/") and ticket.archivo.name.endswith(".jpg")
    mov = ticket.movimiento
    assert mov.importe == Decimal("-4.85") and mov.origen == Movimiento.Origen.TICKET
    assert mov.revisado and mov.categoria == super_ and mov.comercio.nombre == "Mercadona"
    assert mov.creado_por == roles["miembro"]
    assert [linea.importe for linea in ticket.lineas.all()] == [Decimal("1.90"), Decimal("0.60"), Decimal("2.35")]
```

Todo lo que aprendiste en el módulo 31 en un solo test:

- **BD de verdad** (PostgreSQL): los `select_for_update`, el `GeneratedField` de las líneas y la búsqueda por *trigrams* del comercio solo se prueban así.
- **`django_capture_on_commit_callbacks(execute=True)`**: la tarea se encola en `transaction.on_commit` (módulo 26). En un test, la *transaction* nunca se confirma (*commit*) y la tarea **nunca se encolaría**; esto ejecuta los *callbacks* al salir del bloque, y como Celery está en *eager mode* en `config.settings.test`, la tarea corre ahí mismo.
- **`respx_mock`**: intercepta las llamadas de `httpx` a la IA. Ningún test sale a Internet ni gasta cuota.
- **La *response* sale antes del trabajo**: `202` y estado `pendiente` en la *response*, `procesado` en la BD justo después.

Los *patterns* menos evidentes, reunidos:

| Situación | Solución | Dónde |
|---|---|---|
| Un `self.retry()` en *eager mode* lanza `Retry` en vez de reintentar | `monkeypatch.setitem(app.conf, "CELERY_TASK_EAGER_PROPAGATES", False)` — con la **clave con prefijo**, que es como la carga `config_from_object(namespace="CELERY")` | `tickets/tests/test_api.py` Con `False`, los reintentos se ejecutan en el mismo proceso y el test comprueba el recorrido completo: 6 intentos, el circuito abierto y el ticket en `error`. |
| La tarea de Beat no aparece en `app.tasks` | `app.loader.import_default_modules()`: `autodiscover_tasks` es *lazy* | `informes/tests/test_informes.py` |
| "El mes actual" depende de la hora y de la zona del hogar | `time_machine.move_to(datetime(2026, 10, 31, 23, 30, tzinfo=UTC))` — en Madrid ya es noviembre | `finanzas/tests/test_dashboard.py` |
| Un *health check endpoint* que debe devolver 503 si Redis cae | `mocker.patch(...)` con `side_effect` | abajo |

```python
# core/tests/test_health.py
import pytest


@pytest.mark.django_db
def test_health(client, mocker):
    assert client.get("/health/live/").json() == {"ok": True}
    assert client.get("/health/ready/").json() == {"db": "ok", "cache": "ok"}

    mocker.patch("core.views.cache.set", side_effect=ConnectionError("Redis caído"))
    r = client.get("/health/ready/")
    assert r.status_code == 503 and r.json()["cache"] == "error"  # el proxy/Docker deja de enviarle tráfico
```

## 3. *Frontend*: *unit tests* con Vitest

```bash
cd frontend
npx ng test --watch=false     # Vitest + jsdom (el runner por defecto desde Angular 21, módulo 62)
```

Los *specs* del proyecto, con dónde se explica cada uno:

| *Spec* | Qué prueba | Dónde se explica |
|---|---|---|
| `core/auth/auth.interceptor.spec.ts` | un solo *refresh* con tres 401 a la vez | aquí, §3 |
| `core/tiempo-real/sincronizacion.spec.ts` | qué *queries* invalida cada *event* | aquí, §3 |
| `features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.spec.ts` | el *form* y sus errores | aquí, §3 |
| `shared/components/selector-categoria/selector-categoria.spec.ts` | el selector de categorías | aquí, §3 |
| `features/auth/pages/pedir-enlace/pedir-enlace.spec.ts` | pedir el enlace de registro o recuperación | aquí, §3 |
| `features/auth/pages/elegir-password/elegir-password.spec.ts` | enlace no válido, contraseña débil | aquí, §3 |
| `core/auth/cerrar-sesion.spec.ts`, `core/auth/guards.spec.ts` | cerrar la sesión y los *guards* | módulo 80 |
| `core/errores/cliente-consultas.spec.ts`, `core/errores/errores-globales.spec.ts`, `core/errores/recarga.spec.ts`, `core/http/errores.spec.ts` | errores de las *queries*, el `ErrorHandler`, la recarga tras un despliegue y los errores que llegan en un `Blob` | módulo 80 |
| `features/soporte/pages/usuarios-soporte/usuarios-soporte.spec.ts`, `features/tickets/pages/tickets/tickets.spec.ts` | soporte y la paginación de tickets | módulo 81 |
| `core/tiempo-real/tiempo-real.spec.ts`, `features/movimientos/services/movimientos-api.spec.ts` | la espera entre reconexiones del *socket* (1, 2, 4… 30 s) y las cabeceras `Idempotency-Key` e `If-Match` del *service* de movimientos | solo en el proyecto de referencia (`frontend/src/app/…`): cópialos |

Son 43 tests en 16 archivos; los de las soluciones de los ejercicios de los módulos 80 y 81 (`ejercicios-80.spec.ts`, `ejercicios-81.spec.ts`) suben a 65 en 18.

### Los *providers* comunes

```ts
// src/app/testing/proveedores.ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { provideRouter } from '@angular/router';
import { provideTanStackQuery, QueryClient } from '@tanstack/angular-query-experimental';

import { authInterceptor } from '../core/auth/auth.interceptor';
import { erroresInterceptor } from '../core/http/errores';

/** Proveedores comunes de los tests: HTTP falso con los interceptores de verdad, router vacío y una caché nueva. */
export function proveedoresDeTest(
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  return [
    provideZonelessChangeDetection(),
    // sin animaciones de Material (no hace falta @angular/animations, que está obsoleto)
    { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
    provideRouter([]),
    provideHttpClient(withInterceptors([erroresInterceptor, authInterceptor])),
    provideHttpClientTesting(),
    provideTanStackQuery(queryClient),
  ];
}
```

- **Los *interceptors* de verdad** sobre un HTTP falso (`provideHttpClientTesting`): los tests de *components* también prueban cómo se tratan los errores, igual que en la app.
- **Una `QueryClient` nueva por test** y **sin *retries***: si no, una *query* que falla se reintentaría tres veces con espera y el test tardaría segundos (o vería datos del test anterior).
- **`MATERIAL_ANIMATIONS`** en lugar de `provideNoopAnimations()`: este último es de `@angular/animations`, un paquete obsoleto que la app ya no instala (módulo 59). Material 22 lee este *token* para desactivar sus animaciones.

### El *interceptor* de *authentication*

```ts
// src/app/core/auth/auth.interceptor.spec.ts
import { HttpClient } from '@angular/common/http';
import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { proveedoresDeTest } from '../../testing/proveedores';
import { ErrorApi } from '../http/errores';
import { AuthStore } from './auth-store';

describe('authInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  let auth: AuthStore;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthStore);
    // sesión iniciada con un token que la API va a dar por caducado
    auth.login('a@b.c', 'x').subscribe();
    ctrl.expectOne('/api/v1/auth/login/').flush({ access: 'viejo' });
    ctrl.expectOne('/api/v1/auth/me/').flush({ id: 1, email: 'a@b.c', es_personal: false });
  });

  afterEach(() => ctrl.verify());

  it('tres 401 a la vez → un solo refresh y las tres se repiten con el token nuevo', () => {
    const urls = ['/api/v1/a/', '/api/v1/b/', '/api/v1/c/'];
    const respuestas: unknown[] = [];
    urls.forEach((u) => http.get(u).subscribe((r) => respuestas.push(r)));
    urls.forEach((u) => {
      const r = ctrl.expectOne(u);
      expect(r.request.headers.get('Authorization')).toBe('Bearer viejo');
      r.flush({}, { status: 401, statusText: 'Unauthorized' });
    });

    ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'nuevo' }); // expectOne: si hubiera dos, falla

    urls.forEach((u) => {
      const r = ctrl.expectOne(u);
      expect(r.request.headers.get('Authorization')).toBe('Bearer nuevo');
      r.flush({ ok: u });
    });
    expect(respuestas).toHaveLength(3);
  });

  it('si el servidor rechaza el refresh: sesión cerrada sin POST /logout/, a /login y ErrorApi', () => {
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    let error: unknown;
    http.get('/api/v1/a/').subscribe({ error: (e) => (error = e) });
    ctrl.expectOne('/api/v1/a/').flush({}, { status: 401, statusText: 'Unauthorized' });
    ctrl
      .expectOne('/api/v1/auth/refresh/')
      .flush(
        { type: 'no_autenticado', title: 'Debes iniciar sesión.' },
        { status: 401, statusText: 'U' },
      );
    // sin POST /logout/: no queda nada que invalidar (y enviaría la cookie que otra pestaña acaba de recibir)
    ctrl.expectNone('/api/v1/auth/logout/');

    expect(navegar).toHaveBeenCalledWith('/login');
    expect(auth.autenticado()).toBe(false);
    expect(error).toBeInstanceOf(ErrorApi);
  });

  it('un fallo transitorio del refresh (503) no cierra la sesión: solo falla esa petición', () => {
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    let error: unknown;
    http.get('/api/v1/a/').subscribe({ error: (e) => (error = e) });
    ctrl.expectOne('/api/v1/a/').flush({}, { status: 401, statusText: 'Unauthorized' });
    ctrl
      .expectOne('/api/v1/auth/refresh/')
      .flush({}, { status: 503, statusText: 'Service Unavailable' });

    expect(error).toBeInstanceOf(ErrorApi);
    expect(navegar).not.toHaveBeenCalled();
    expect(auth.autenticado()).toBe(true); // la cookie puede seguir valiendo: se reintenta más tarde
  });

  it('si con el token recién refrescado vuelve a dar 401, la sesión ha terminado', () => {
    const navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    let error: unknown;
    http.get('/api/v1/a/').subscribe({ error: (e) => (error = e) });
    ctrl.expectOne('/api/v1/a/').flush({}, { status: 401, statusText: 'Unauthorized' });
    ctrl.expectOne('/api/v1/auth/refresh/').flush({ access: 'nuevo' });
    // la contraseña cambió en otro dispositivo: el access nuevo tampoco vale
    ctrl.expectOne('/api/v1/a/').flush({}, { status: 401, statusText: 'Unauthorized' });

    expect(error).toBeInstanceOf(ErrorApi);
    expect(navegar).toHaveBeenCalledWith('/login');
    expect(auth.autenticado()).toBe(false);
  });

  it('no pone el JWT fuera de nuestra API', () => {
    http.get('https://otro.example/datos').subscribe();
    expect(ctrl.expectOne('https://otro.example/datos').request.headers.has('Authorization')).toBe(
      false,
    );
  });
});
```

El primer test es **el** caso que justifica el diseño del módulo 80: al abrir la app con el *access token* caducado, tres *requests* en paralelo reciben 401 a la vez. Si cada una pidiera su *refresh*, la segunda usaría una *cookie* que la primera ya ha **rotado** (y puesto en la *blacklist*, módulo 35): la *session* se perdería. El test comprueba que hay **un solo** `POST /auth/refresh/` y que las tres se repiten con el token nuevo.

### La sincronización en *real-time*

```ts
// src/app/core/tiempo-real/sincronizacion.spec.ts
import { DestroyRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { QueryClient } from '@tanstack/angular-query-experimental';
import { Subject } from 'rxjs';

import { proveedoresDeTest } from '../../testing/proveedores';
import { NotificacionesStore } from '../notificaciones/notificaciones-store';
import { MensajeWs } from './interfaces/tiempo-real.models';
import { Sincronizacion } from './sincronizacion';
import { TiempoReal } from './tiempo-real';

describe('Sincronizacion', () => {
  const mensajes = new Subject<MensajeWs>();
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = new QueryClient();
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(queryClient),
        { provide: TiempoReal, useValue: { mensajes$: mensajes } },
      ],
    });
    TestBed.inject(Sincronizacion).iniciar(TestBed.inject(DestroyRef));
  });

  it('un evento de movimientos invalida movimientos, dashboard y presupuestos de ESE hogar', () => {
    const invalidar = vi.spyOn(queryClient, 'invalidateQueries');
    mensajes.next({ tipo: 'evento', evento: 'movimientos_cambiados', hogar: 3, datos: {} });
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toEqual([
      ['hogar', 3, 'movimientos'],
      ['hogar', 3, 'dashboard'],
      ['hogar', 3, 'presupuestos'],
    ]);
  });

  it('un evento de categorías invalida las categorías y lo que enseña sus nombres', () => {
    // La que crea otro miembro aparece en el selector sin esperar los 5 min de staleTime
    const invalidar = vi.spyOn(queryClient, 'invalidateQueries');
    mensajes.next({ tipo: 'evento', evento: 'categorias_cambiadas', hogar: 3, datos: {} });
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toEqual([
      ['hogar', 3, 'categorias'],
      ['hogar', 3, 'movimientos'],
      ['hogar', 3, 'dashboard'],
      ['hogar', 3, 'presupuestos'],
    ]);
  });

  it('una notificación refresca también la página de notificaciones', () => {
    const invalidar = vi.spyOn(queryClient, 'invalidateQueries');
    mensajes.next({
      tipo: 'notificacion',
      datos: {
        id: 1,
        tipo: 'informe_listo',
        titulo: 'Listo',
        mensaje: '',
        enlace: '',
        hogar: 3,
        creado: '',
      },
    } as MensajeWs);
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(['notificaciones']);
  });

  it('un informe generado refresca la lista de informes de ese hogar', () => {
    const invalidar = vi.spyOn(queryClient, 'invalidateQueries');
    mensajes.next({ tipo: 'evento', evento: 'informes_cambiados', hogar: 3, datos: { id: 5 } });
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toEqual([['hogar', 3, 'informes']]);
  });

  it('el progreso de una importación se escribe en la caché sin pedir nada', () => {
    queryClient.setQueryData(['hogar', 3, 'importaciones', 9], {
      id: 9,
      estado: 'importando',
      progreso: 10,
    });
    mensajes.next({
      tipo: 'evento',
      evento: 'importacion_progreso',
      hogar: 3,
      datos: { id: 9, progreso: 60 },
    });
    expect(queryClient.getQueryData(['hogar', 3, 'importaciones', 9])).toMatchObject({
      progreso: 60,
    });
  });

  it('las notificaciones suben el contador de la campana', () => {
    const store = TestBed.inject(NotificacionesStore);
    mensajes.next({ tipo: 'conectado', no_leidas: 2 });
    mensajes.next({
      tipo: 'notificacion',
      datos: {
        id: 1,
        tipo: 'ticket_procesado',
        titulo: 'Listo',
        mensaje: '',
        enlace: '',
        hogar: 3,
        creado: '',
      },
    });
    expect(store.noLeidas()).toBe(3);
    expect(store.recientes()[0].titulo).toBe('Listo');
  });
});
```

Sin navegador ni WebSocket: un `Subject` hace de servidor y se espía `invalidateQueries` (un *spy*). Lo que se prueba es la **tabla del módulo 81**: qué *query keys* invalida cada *event*, y que el progreso se escribe en la *cache* sin pedir nada.

### Un *form* con Signal Forms

```ts
// src/app/features/movimientos/components/dialogs/formulario-movimiento/formulario-movimiento.spec.ts
import { signal, WritableSignal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { By } from '@angular/platform-browser';

import { ErrorApi } from '../../../../../core/http/errores';
import { erroresDelServidor } from '../../../../../core/http/errores-formulario';
import { proveedoresDeTest } from '../../../../../testing/proveedores';
import { Cuenta, DatosFormularioMovimiento } from '../../../interfaces/movimientos.models';
import { FormularioMovimiento } from './formulario-movimiento';

describe('FormularioMovimiento', () => {
  const cerrar = vi.fn();

  /** El diálogo recibe de su page los catálogos y cómo guardar: aquí, un guardar falso. */
  async function crear(guardar: DatosFormularioMovimiento['guardar']) {
    const datos: DatosFormularioMovimiento = {
      cuentas: signal([{ id: 5, nombre: 'Común', saldo: '0' } as Cuenta]),
      categorias: signal([]),
      guardar,
    };
    TestBed.configureTestingModule({
      providers: [
        ...proveedoresDeTest(),
        { provide: MAT_DIALOG_DATA, useValue: datos },
        { provide: MatDialogRef, useValue: { close: cerrar } },
      ],
    });
    const fixture = TestBed.createComponent(FormularioMovimiento);
    await fixture.whenStable();
    return fixture;
  }

  function escribir(fixture: Awaited<ReturnType<typeof crear>>, etiqueta: string, valor: string) {
    const campo = fixture.debugElement
      .queryAll(By.css('mat-form-field'))
      .find((c) => c.nativeElement.textContent.includes(etiqueta))!
      .query(By.css('input'));
    campo.nativeElement.value = valor;
    campo.nativeElement.dispatchEvent(new Event('input'));
  }

  /** La cuenta, sin abrir el panel del mat-select: el modelo es protected, pero el test lo ve. */
  function elegirCuenta(fixture: Awaited<ReturnType<typeof crear>>, cuenta: number) {
    const formulario = fixture.componentInstance as unknown as {
      modelo: WritableSignal<{ cuenta: number | null }>;
    };
    formulario.modelo.update((m) => ({ ...m, cuenta }));
  }

  /** La acción de `submission` es una promesa propia: whenStable() no la espera. Un turno del bucle de eventos, sí. */
  async function terminarEnvio(fixture: Awaited<ReturnType<typeof crear>>) {
    await new Promise((r) => setTimeout(r));
    await fixture.whenStable();
  }

  const enviar = (fixture: Awaited<ReturnType<typeof crear>>) =>
    fixture.debugElement.query(By.css('form')).nativeElement.dispatchEvent(new Event('submit'));

  it('un gasto se guarda con importe negativo y cierra el diálogo', async () => {
    const guardar = vi.fn().mockResolvedValue(null);
    const fixture = await crear(guardar);
    escribir(fixture, 'Importe', '12.5');
    escribir(fixture, 'Concepto', 'Cine');
    elegirCuenta(fixture, 5);
    enviar(fixture);
    await terminarEnvio(fixture);

    expect(guardar).toHaveBeenCalledOnce();
    expect(guardar.mock.calls[0][0]).toMatchObject({
      importe: '-12.50',
      concepto: 'Cine',
      cuenta: 5,
    });
    expect(cerrar).toHaveBeenCalledWith(true);
  });

  it('sin importe ni concepto no intenta guardar y muestra los errores', async () => {
    const guardar = vi.fn();
    const fixture = await crear(guardar);
    enviar(fixture);
    await fixture.whenStable();
    expect(guardar).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain('Indica el importe');
  });

  it('los errores de validación de la API aparecen en su campo', async () => {
    cerrar.mockClear();
    // lo que hace la page si la API responde 400: erroresDelServidor() pone cada error en su campo
    const fixture = await crear(async (_cuerpo, formulario) =>
      erroresDelServidor(
        new ErrorApi(400, 'validacion', 'Datos no válidos', { concepto: ['Demasiado corto.'] }),
        formulario,
      ),
    );
    escribir(fixture, 'Importe', '3');
    escribir(fixture, 'Concepto', 'X');
    elegirCuenta(fixture, 5);
    enviar(fixture);
    await terminarEnvio(fixture);
    expect(fixture.nativeElement.textContent).toContain('Demasiado corto.');
    expect(cerrar).not.toHaveBeenCalled();
  });
});
```

> 🔎 **`whenStable()` no espera al envío.** La acción de `submission` de Signal Forms es una *promise* que Angular no rastrea como tarea pendiente: tras `flush()`, `whenStable()` vuelve antes de que el *form* procese la *response* y el test ve el *state* de antes. Un turno del *event loop* (`setTimeout`) lo deja terminar: es lo que hace `terminarEnvio`.

El diálogo es *presentational* (módulo 80): recibe de su *page* los catálogos y `guardar`, así que el test no necesita HTTP; le da un `guardar` falso (`vi.fn()`) y comprueba **qué** le pide guardar (el importe en negativo, la cuenta) y que se cierra con `true`. El tercer test cierra el círculo con el *backend*: su `guardar` hace lo que hace la *page* ante un 400 con el formato de errores del módulo 38 (`erroresDelServidor` sobre un `ErrorApi` con `{ concepto: [...] }`), y el mensaje acaba en el `mat-error` **de ese *field***. Es la integración Material + Signal Forms más frágil de la app, y ahora está cubierta.

### Un *custom control*

```ts
// src/app/shared/components/selector-categoria/selector-categoria.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { form, FormField } from '@angular/forms/signals';

import { OpcionCategoria } from '../../interfaces/opcion-categoria';
import { SelectorCategoria } from './selector-categoria';

const CATEGORIAS = [
  { id: 1, nombre: 'Comida', color: '#0a0', padre: null },
  { id: 2, nombre: 'Fruta', color: '#0b0', padre: 1 },
  { id: 3, nombre: 'Ocio', color: '#00a', padre: null },
] satisfies OpcionCategoria[];

@Component({
  imports: [SelectorCategoria, FormField],
  template: `<app-selector-categoria [formField]="f.categoria" [categorias]="categorias" />`,
})
class Anfitrion {
  readonly modelo = signal({ categoria: null as number | null });
  readonly f = form(this.modelo);
  readonly categorias = CATEGORIAS;
}

describe('SelectorCategoria como control de Signal Forms', () => {
  it('ordena padres e hijas, y elegir dos veces la misma la desmarca', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const botones = () =>
      [...fixture.nativeElement.querySelectorAll('button')] as HTMLButtonElement[];
    expect(botones().map((b) => b.textContent!.trim())).toEqual(['Comida', '· Fruta', 'Ocio']);

    botones()[1].click();
    await fixture.whenStable();
    expect(fixture.componentInstance.modelo().categoria).toBe(2);
    expect(botones()[1].getAttribute('aria-pressed')).toBe('true');
    expect(fixture.componentInstance.f.categoria().touched()).toBe(true);

    botones()[1].click();
    await fixture.whenStable();
    expect(fixture.componentInstance.modelo().categoria).toBeNull();
    expect(botones()[1].getAttribute('aria-pressed')).toBe('false');
  });
});
```

`SelectorCategoria` es un *custom control* de Signal Forms (módulo 80): solo tiene sentido dentro de un `[formField]`, así que el test lo monta en un *component* anfitrión mínimo con su propio `form()`. Comprueba lo que promete el control: escribe el valor en el *model*, marca el *field* como `touched` y refleja la selección en `aria-pressed`.

### Las pantallas de la cuenta

Las cuatro pantallas del registro y de la recuperación de la contraseña (módulo 80) son dos *components* con un `input()` `para` que en la app pone la *route*. En el test lo pone `setInput`, igual que el `uid` y el `token` del enlace:

```ts
// src/app/features/auth/pages/pedir-enlace/pedir-enlace.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { SIN_AUTH } from '../../../../core/http/contexto';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import { Para } from '../../interfaces/auth.models';
import PedirEnlace from './pedir-enlace';

describe('PedirEnlace (/registro y /recuperar)', () => {
  let ctrl: HttpTestingController;

  async function pintar(para: Para) {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    ctrl = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(PedirEnlace);
    fixture.componentRef.setInput('para', para); // en la app, lo pone la ruta (data)
    await fixture.whenStable();
    return fixture;
  }

  afterEach(() => ctrl.verify());

  async function pedir(fixture: ComponentFixture<PedirEnlace>, email: string) {
    const pagina = fixture.nativeElement as HTMLElement;
    const input = pagina.querySelector('input')!;
    input.value = email;
    input.dispatchEvent(new Event('input'));
    pagina.querySelector('form')!.dispatchEvent(new Event('submit'));
    await fixture.whenStable();
  }

  /** La acción de `submission` es una promesa propia: whenStable() no la espera. Un turno del bucle de eventos, sí. */
  async function terminarEnvio(fixture: ComponentFixture<PedirEnlace>) {
    await new Promise((r) => setTimeout(r));
    await fixture.whenStable();
  }

  const texto = (fixture: ComponentFixture<PedirEnlace>) =>
    (fixture.nativeElement as HTMLElement).textContent;

  it('registro: envía solo el email, sin JWT, y enseña la respuesta de la API', async () => {
    const fixture = await pintar('registro');
    expect(texto(fixture)).toContain('Crear una cuenta');
    await pedir(fixture, 'ana@example.com');

    const peticion = ctrl.expectOne('/api/v1/auth/registro/');
    expect(peticion.request.body).toEqual({ email: 'ana@example.com' });
    expect(peticion.request.context.get(SIN_AUTH)).toBe(true);
    peticion.flush(
      { detail: 'Revisa tu email: te hemos enviado un enlace para continuar.' },
      { status: 202, statusText: 'Accepted' },
    );
    await terminarEnvio(fixture);

    const pagina = fixture.nativeElement as HTMLElement;
    expect(pagina.querySelector('mat-card-title')!.textContent).toContain('Revisa tu email');
    expect(pagina.querySelector('[role=status]')!.textContent).toContain(
      'Revisa tu email: te hemos enviado un enlace para continuar.',
    );
    expect(pagina.querySelector('form')).toBeNull();
  });

  it('recuperar: pide el enlace a recuperar-password/', async () => {
    const fixture = await pintar('recuperar');
    expect(texto(fixture)).toContain('Recuperar la contraseña');
    await pedir(fixture, 'ana@example.com');

    const peticion = ctrl.expectOne('/api/v1/auth/recuperar-password/');
    expect(peticion.request.body).toEqual({ email: 'ana@example.com' });
    peticion.flush({ detail: 'Si el email existe, te hemos enviado un enlace.' });
    await terminarEnvio(fixture);
    expect(texto(fixture)).toContain('Si el email existe, te hemos enviado un enlace.');
  });

  it('un email mal escrito no llama a la API', async () => {
    const fixture = await pintar('registro');
    await pedir(fixture, 'ana@');
    ctrl.expectNone('/api/v1/auth/registro/');
    expect(texto(fixture)).toContain('No parece un email');
  });

  it('el límite de peticiones (429) se explica en la pantalla', async () => {
    const fixture = await pintar('registro');
    await pedir(fixture, 'ana@example.com');
    ctrl
      .expectOne('/api/v1/auth/registro/')
      .flush(
        { type: 'throttled', title: 'Demasiadas peticiones.' },
        { status: 429, statusText: 'Too Many Requests' },
      );
    await terminarEnvio(fixture);
    expect(
      (fixture.nativeElement as HTMLElement).querySelector('[role=alert]')!.textContent,
    ).toContain('Demasiadas solicitudes. Espera un rato y vuelve a probar.');
    expect(texto(fixture)).not.toContain('Revisa tu email');
  });
});
```

```ts
// src/app/features/auth/pages/elegir-password/elegir-password.spec.ts
import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { Avisos } from '../../../../core/http/avisos';
import { proveedoresDeTest } from '../../../../testing/proveedores';
import ElegirPassword from './elegir-password';
import { Para } from '../../interfaces/auth.models';

describe('ElegirPassword (/completar-registro y /nueva-password)', () => {
  let ctrl: HttpTestingController;
  let navegar: ReturnType<typeof vi.spyOn>;
  let exito: ReturnType<typeof vi.spyOn>;

  const ENLACE = { uid: 'MQ', token: 'cz4k1a-0123456789abcdef' };

  async function pintar(para: Para, enlace: Record<string, string> = ENLACE) {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    ctrl = TestBed.inject(HttpTestingController);
    navegar = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    exito = vi.spyOn(TestBed.inject(Avisos), 'exito').mockImplementation(() => undefined);
    const fixture = TestBed.createComponent(ElegirPassword);
    fixture.componentRef.setInput('para', para); // la ruta (data) y la query del enlace
    for (const [nombre, valor] of Object.entries(enlace))
      fixture.componentRef.setInput(nombre, valor);
    await fixture.whenStable();
    return fixture;
  }

  afterEach(() => ctrl.verify());

  async function enviar(
    fixture: ComponentFixture<ElegirPassword>,
    password: string,
    otra = password,
  ) {
    const [nueva, repetida] = (fixture.nativeElement as HTMLElement).querySelectorAll('input');
    for (const [input, valor] of [
      [nueva, password],
      [repetida, otra],
    ] as const) {
      input.value = valor;
      input.dispatchEvent(new Event('input'));
    }
    (fixture.nativeElement as HTMLElement)
      .querySelector('form')!
      .dispatchEvent(new Event('submit'));
    await fixture.whenStable();
  }

  /** La acción de `submission` es una promesa propia: whenStable() no la espera. Un turno del bucle de eventos, sí. */
  async function terminarEnvio(fixture: ComponentFixture<ElegirPassword>) {
    await new Promise((r) => setTimeout(r));
    await fixture.whenStable();
  }

  const texto = (fixture: ComponentFixture<ElegirPassword>) =>
    (fixture.nativeElement as HTMLElement).textContent;

  it('completar el registro: envía el enlace con la contraseña y lleva al login con un aviso', async () => {
    const fixture = await pintar('registro');
    expect(texto(fixture)).toContain('Completa tu registro');
    await enviar(fixture, 'una-clave-bien-larga');

    const peticion = ctrl.expectOne('/api/v1/auth/completar-registro/');
    expect(peticion.request.body).toEqual({ ...ENLACE, password: 'una-clave-bien-larga' });
    peticion.flush(null, { status: 204, statusText: 'No Content' });
    await terminarEnvio(fixture);
    expect(exito).toHaveBeenCalledWith('Cuenta activada. Ya puedes entrar.');
    expect(navegar).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });

  it('nueva contraseña: la misma pantalla confirma la recuperación', async () => {
    const fixture = await pintar('recuperar');
    expect(texto(fixture)).toContain('Elige otra contraseña');
    await enviar(fixture, 'otra-clave-bien-larga');

    const peticion = ctrl.expectOne('/api/v1/auth/recuperar-password/confirmar/');
    expect(peticion.request.body).toEqual({ ...ENLACE, password: 'otra-clave-bien-larga' });
    peticion.flush(null, { status: 204, statusText: 'No Content' });
    await terminarEnvio(fixture);
    expect(exito).toHaveBeenCalledWith('Contraseña cambiada. Entra con la nueva.');
    expect(navegar).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });

  it('las dos contraseñas tienen que coincidir, y no se llama a la API', async () => {
    const fixture = await pintar('registro');
    await enviar(fixture, 'una-clave-bien-larga', 'una-clave-bien-largo');
    ctrl.expectNone('/api/v1/auth/completar-registro/');
    expect(texto(fixture)).toContain('Las dos contraseñas no coinciden');
  });

  it('los motivos de la API (errors.password) salen en el campo, y el enlace sirve para reintentar', async () => {
    const fixture = await pintar('registro');
    await enviar(fixture, 'password123');
    ctrl.expectOne('/api/v1/auth/completar-registro/').flush(
      {
        type: 'validacion',
        title: 'Datos no válidos',
        errors: { password: ['Esta contraseña es demasiado común.'] },
      },
      { status: 400, statusText: 'Bad Request' },
    );
    await terminarEnvio(fixture);
    expect(texto(fixture)).toContain('Esta contraseña es demasiado común.');
    expect(navegar).not.toHaveBeenCalled();

    await enviar(fixture, 'una-clave-bien-larga');
    ctrl
      .expectOne('/api/v1/auth/completar-registro/')
      .flush(null, { status: 204, statusText: 'No Content' });
    await terminarEnvio(fixture);
    expect(navegar).toHaveBeenCalledWith('/login', { replaceUrl: true });
  });

  it('un enlace caducado o ya usado: lo dice y ofrece pedir otro', async () => {
    const fixture = await pintar('recuperar');
    await enviar(fixture, 'una-clave-bien-larga');
    ctrl
      .expectOne('/api/v1/auth/recuperar-password/confirmar/')
      .flush(
        { type: 'enlace_no_valido', title: 'Enlace no válido o caducado.' },
        { status: 400, statusText: 'Bad Request' },
      );
    await terminarEnvio(fixture);
    const pagina = fixture.nativeElement as HTMLElement;
    expect(pagina.querySelector('[role=alert]')!.textContent).toContain(
      'Este enlace no es válido: ha caducado o ya se ha usado.',
    );
    expect(pagina.querySelector('form')).toBeNull();
    expect(pagina.querySelector('a')!.getAttribute('href')).toBe('/recuperar');
    expect(navegar).not.toHaveBeenCalled();
  });

  it('sin uid ni token no enseña el formulario', async () => {
    const fixture = await pintar('registro', {});
    const pagina = fixture.nativeElement as HTMLElement;
    expect(pagina.querySelector('form')).toBeNull();
    expect(pagina.querySelector('a')!.getAttribute('href')).toBe('/registro');
  });
});
```

- **La *request* que sale es la que la API espera**: solo el email al pedir el enlace; `uid`, `token` y `password` al elegir la contraseña, y nada más (la confirmación se queda en el cliente). `SIN_AUTH` en el *context*: sin *session*, no hay JWT que poner.
- **Cada *response* de error, con su comportamiento**: `errors.password` en su *field* y el *form* sigue ahí para reintentar con el mismo enlace; `enlace_no_valido` cambia la pantalla y ofrece pedir otro; el `429`, su mensaje. Son los tres casos que la API del módulo 71 distingue.
- **`navigateByUrl` y `Avisos.exito` espiados (*spy*)**: el router de los tests no tiene la *route* `/login`, y lo que importa es **adónde** se va y **qué** se avisa, no el *snackbar* de Material.

## 4. *End-to-end* con Playwright

> Si es la primera vez que usas Playwright, empieza por el **módulo 62, §12**: instalación, configuración, *locators*, *assertions*, *codegen*, cómo depurar (*debug*) un fallo y *fixtures* propios, con ejemplos comprobados contra esta misma app. Aquí se da todo eso por sabido y se ve cómo montarlo contra el *backend* real.

Los E2E corren contra **el *backend* de verdad** (Django, PostgreSQL, Tesseract, Channels) pero con lo mínimo alrededor: solo PostgreSQL y Redis (el `compose.yaml` de desarrollo). Redis no se usa para la *cache* ni para Channels (en memoria, en `config/settings/e2e.py`), solo como *result backend* de Celery: el *chord* de la importación guarda ahí el resultado de cada lote, también en *eager mode*. Fuera quedan RabbitMQ, S3 y la IA real.

### El *backend* en modo E2E

```python
# config/settings/e2e.py
"""Backend para las pruebas de punta a punta (Playwright, módulo 82): todo en un proceso, sin servicios externos.

DJANGO_SETTINGS_MODULE=config.settings.e2e uv run python manage.py runserver 8000
"""

from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "config.urls_e2e"
DATABASES["default"]["NAME"] = env("E2E_DB_NAME", default="gastos_e2e")

STORAGES["default"] = {"BACKEND": "django.core.files.storage.FileSystemStorage"}
MEDIA_ROOT = BASE_DIR / "media-e2e"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}  # un solo proceso (daphne)
CELERY_TASK_ALWAYS_EAGER = True  # las tareas se ejecutan al encolarlas (en on_commit, tras responder)
CELERY_TASK_EAGER_PROPAGATES = False
# Con "eager" no hay countdown: la tarea agrupada se ejecutaría al PRINCIPIO de la ventana y los cambios
# de los 10 s siguientes se descartarían (un presupuesto creado y, justo después, el gasto que lo supera:
# el aviso no llegaría nunca). En E2E cada cambio lanza su tarea (módulo 82).
AGRUPAR_TAREAS = False
TASKS = {"default": {"BACKEND": "django.tasks.backends.immediate.ImmediateBackend", "QUEUES": ["default", "emails"]}}
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}

# La "IA" es una vista de este mismo servidor que contesta como Chat Completions (config/urls_e2e.py)
IA_BASE_URL = "http://localhost:8000/e2e/ia/"
IA_API_KEY = "e2e"

# Los tests entran muchas veces por minuto: el límite real de "login" (5/min, módulo 35) los haría fallar
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    **REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
    **{alcance: "1000/min" for alcance in ("login", "enlace", "refresh")},
}
```

| Pieza | En producción | En E2E | Por qué |
|---|---|---|---|
| Tareas Celery | *Worker* + RabbitMQ | `ALWAYS_EAGER` | Se ejecutan en el mismo proceso, justo tras el `on_commit` |
| Tareas `django.tasks` (*emails*) | `db_worker` | `ImmediateBackend` | Ídem |
| *Channel layer* | Redis | En memoria | Un solo proceso (`runserver` con Daphne) |
| *Cache* | Redis | En memoria (`LocMemCache`) | Un solo proceso |
| Resultados de Celery | Redis | Redis | El *chord* los necesita también en *eager* |
| Archivos | S3/R2 con URLs firmadas | Disco, servidos por Django | Sin credenciales |
| IA | Gemini | Una *view* del propio servidor (un *fake*) | Determinista y gratis |
| *Emails* | SMTP | En memoria (`locmem`), legibles en `GET /e2e/correos` | El E2E del registro lee el enlace como la persona |
| OCR | Tesseract | **Tesseract** | Lo que queremos probar de verdad |

```python
# config/urls_e2e.py
import json

from django.conf import settings
from django.conf.urls.static import static
from django.core import mail
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

from .urls import urlpatterns as urls_normales


@csrf_exempt
def ia_falsa(request):
    """Responde siempre el mismo ticket (lo que leería un modelo de verdad de la foto de ejemplo)."""
    datos = {
        "comercio": "Mercadona",
        "nif": "",
        "fecha": "2026-10-12",
        "total": 4.85,
        "moneda": "EUR",
        "categoria": "Supermercado",
        "lineas": [{"descripcion": "Leche", "cantidad": 1, "precio_unitario": 4.85}],
        "confianza": 0.95,
    }
    return JsonResponse({"choices": [{"message": {"role": "assistant", "content": json.dumps(datos)}}]})


def correos(request):
    """Los correos que ha "enviado" este proceso (backend de email en memoria): el E2E lee el enlace como la persona.

    GET /e2e/correos?para=ana@example.com → {"correos": [{"asunto": …, "cuerpo": …}, …]}, del más antiguo al último.
    """
    para = request.GET.get("para", "")
    enviados = getattr(mail, "outbox", [])  # la lista la crea el backend locmem con el primer envío
    return JsonResponse({"correos": [{"asunto": m.subject, "cuerpo": m.body} for m in enviados if para in m.to]})


# en E2E los archivos están en disco (en producción, URLs firmadas de S3/R2): Django los sirve con DEBUG
urlpatterns = [
    path("e2e/ia/chat/completions", ia_falsa),
    path("e2e/correos", correos),
    *urls_normales,
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]
```

La "IA" habla el mismo protocolo que la de verdad (Chat Completions, módulo 74): el cliente de IA **no sabe** que está en un test. Solo cambia `IA_BASE_URL`.

`correos` es la otra pieza falsa. Con el *backend* de email `locmem`, Django guarda cada correo en la lista `mail.outbox` del proceso, y el `runserver` del E2E es **un solo proceso**: la *task* que envía el email corre en él (`ImmediateBackend`). La *view* enseña esa lista, y el E2E del registro saca de ahí el enlace, como lo haría la persona desde su buzón. Como `ia_falsa`, solo existe en `config.urls_e2e`.

```python
# core/management/commands/preparar_e2e.py
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management import BaseCommand, CommandError, call_command

from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Deja la BD de pruebas E2E en un estado conocido (solo con config.settings.e2e)."

    def handle(self, *args, **opciones):
        if settings.ROOT_URLCONF != "config.urls_e2e":
            raise CommandError("Solo con DJANGO_SETTINGS_MODULE=config.settings.e2e: borra todos los datos.")
        call_command("flush", interactive=False, verbosity=0)  # vacía las tablas; post_migrate recrea los grupos
        call_command("seed", movimientos=300, forzar=True, verbosity=0)  # demo@example.com / demo12345-demo
        soporte = Usuario.objects.create_user("soporte@example.com", "soporte12345", nombre="Soporte", is_staff=True)
        soporte.groups.add(Group.objects.get(name="Soporte"))
        self.stdout.write(self.style.SUCCESS("BD E2E preparada"))
```

- **La comprobación del principio (*guard clause*) no es opcional**: el comando hace `flush`. Ejecutarlo por error con los *settings* de producción vaciaría la base de datos.
- `flush` vacía las tablas pero no las *migrations*: el *signal* `post_migrate` del módulo 79 vuelve a crear el grupo Soporte con sus *permissions*.

El comando no lo lanzas tú: lo ejecuta Playwright cada vez que arranca el *backend* (lo verás en `webServer`, más abajo). Lo único manual, una sola vez, es crear la BD y aplicar las *migrations*:

```bash
docker compose exec db createdb -U gastos gastos_e2e
cd backend
DJANGO_SETTINGS_MODULE=config.settings.e2e uv run python manage.py migrate
```

### Los ficheros de prueba (*test fixtures*)

`e2e/fixtures/extracto.csv` es un extracto mínimo con el formato de un banco español (separador `;`, coma decimal):

```text
Fecha;Concepto;Importe
01/10/2026;COMPRA FRUTERIA LOLA;-12,40
03/10/2026;LIBRERIA PARIS;-23,95
06/10/2026;TRANSFERENCIA DE ANA;150,00
```

Y `e2e/fixtures/ticket.png` es **la misma imagen** que usan los tests de OCR del *backend*, generada con Pillow:

```bash
cd backend
DJANGO_SETTINGS_MODULE=config.settings.test uv run python -c "
import django; django.setup()
from tickets.tests.conftest import imagen_ticket
open('../frontend/e2e/fixtures/ticket.png', 'wb').write(imagen_ticket(formato='PNG'))"
```

### La configuración

```bash
cd frontend
npm i -D @playwright/test
# el navegador ya está en el contenedor de desarrollo (módulo 00); fuera de él: npx playwright install chromium
```

```ts
// playwright.config.ts
import { defineConfig, devices } from '@playwright/test';

/**
 * Pruebas de punta a punta contra el backend de verdad (config.settings.e2e, módulo 82).
 * Playwright arranca los dos servidores; el del backend, siempre nuevo y con la BD recién preparada.
 */
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false, // comparten una base de datos: en serie
  workers: 1,
  retries: process.env['CI'] ? 1 : 0,
  reporter: process.env['CI'] ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://localhost:4200',
    locale: 'es-ES',
    timezoneId: 'Europe/Madrid',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        // en el contenedor de este curso Chromium ya está instalado aquí; en tu máquina, `npx playwright install chromium`
        launchOptions: process.env['CHROMIUM_PATH']
          ? { executablePath: process.env['CHROMIUM_PATH'] }
          : {},
      },
      grepInvert: /@movil/,
    },
    {
      name: 'movil',
      use: {
        ...devices['Pixel 7'],
        launchOptions: process.env['CHROMIUM_PATH']
          ? { executablePath: process.env['CHROMIUM_PATH'] }
          : {},
      },
      grep: /@movil/,
    },
  ],
  webServer: [
    {
      command:
        'uv run python manage.py preparar_e2e && uv run python manage.py runserver 8000 --noreload',
      cwd: '../backend',
      env: { DJANGO_SETTINGS_MODULE: 'config.settings.e2e' },
      url: 'http://localhost:8000/health/live/',
      reuseExistingServer: false, // siempre un proceso nuevo: su caché en memoria también empieza vacía
      stdout: 'ignore',
      timeout: 120_000,
    },
    {
      command: 'npx ng serve --port 4200',
      url: 'http://localhost:4200',
      reuseExistingServer: !process.env['CI'],
      timeout: 180_000,
    },
  ],
});
```

- **Playwright arranca los dos servidores** (`webServer`) y espera a que respondan. El del *backend* **nunca se reutiliza**: cada ejecución empieza con la BD recién preparada y la *cache* en memoria vacía (si reutilizaras uno ya levantado, los *throttles* y los tickets de WebSocket de la ejecución anterior seguirían ahí).
- **En serie** (`workers: 1`): los tests comparten la base de datos. Paralelizarlos exige una BD por *worker*; con ocho tests no compensa. Y compartirla acopla: los *specs* entran en `/hogares/1/…` a fuego y esperan un solo hogar, así que el de "recordar el último hogar" (ejercicio del 80) tiene que borrar al final el que crea; si falla a medias, los siguientes fallan por otra causa. La salida habitual, cuando crecen: que cada test cree lo suyo por la API (`request.post` en un `test.beforeEach` o un *fixture*) y navegue por el menú en vez de por id.
- **Dos proyectos**: escritorio y un Pixel 7. Los tests marcados `@movil` solo corren en el segundo.
- **`trace: 'retain-on-failure'`**: si un test falla en el CI, la *trace* (DOM, red y consola paso a paso) se sube como *artifact* y se abre con `npx playwright show-trace`.
- **`stdout: 'ignore'`** silencia el arranque del *backend*; su *log* (por *stderr*) sigue saliendo intercalado con el informe, y es lo primero que mirar cuando un test falla.

### Utilidades

```ts
// e2e/ayuda.ts
import { expect, Page } from '@playwright/test';

export const DEMO = { email: 'demo@example.com', password: 'demo12345-demo' };
export const SOPORTE = { email: 'soporte@example.com', password: 'soporte12345' };

/**
 * Login por la interfaz en cada test. No sirve guardar la sesión con `storageState`: el refresh token ROTA
 * en cada uso (ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION, módulo 35) y la cookie guardada quedaría
 * en la lista negra tras el primer test.
 */
export async function entrar(page: Page, usuario = DEMO) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(usuario.email);
  await page.getByLabel('Contraseña').fill(usuario.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).not.toHaveURL(/login/);
}

/** Falla el test si la página escribe errores en la consola (salvo el 401 esperado del primer refresh). */
export function vigilarConsola(page: Page) {
  const errores: string[] = [];
  page.on('pageerror', (e) => errores.push(e.message));
  page.on('console', (m) => {
    // Solo ese 401 (comprobado: Chromium lo escribe con la URL del recurso en location()). Otro 401 a mitad del
    // recorrido, o un mensaje que contenga "401", sí cuenta
    const refreshSinCookie =
      m.location().url.endsWith('/auth/refresh/') && m.text().includes('status of 401');
    if (m.type() === 'error' && !refreshSinCookie) errores.push(m.text());
  });
  return () => expect(errores, errores.join('\n')).toEqual([]);
}
```

> 🔎 **`storageState` no sirve con *refresh tokens* que rotan.** La receta habitual de Playwright es entrar una vez, guardar las *cookies* y reutilizarlas en todos los tests. Aquí, el primer test usa la *cookie* de *refresh*, el servidor la **rota** y pone la antigua en la *blacklist* (módulo 35): el segundo test arranca con una *cookie* revocada y acaba en `/login`. Entrar por la *UI* en cada test cuesta menos de un segundo y, de paso, prueba el *login* ocho veces.

> 🔎 **El *throttle* de *login* también se aplica a los tests.** Ocho *logins* en menos de un minuto superan el límite de 5/min del módulo 35: el sexto test recibiría un 429. Por eso el límite se sube **solo** en `config.settings.e2e`. Y por eso también el *login* muestra "Demasiados intentos. Espera un minuto y vuelve a probar." ante un 429 (módulo 80): sin ese mensaje, el *form* no diría nada y el usuario (o quien lee un E2E fallido) no sabría qué pasa.

`vigilarConsola` convierte cualquier error de JavaScript en un fallo del test. Un `TypeError` en la consola casi nunca rompe el recorrido que se está probando, pero es un error real que, sin esto, nadie vería.

### Los recorridos

```ts
// e2e/movimientos.spec.ts
import { expect, test } from '@playwright/test';

import { entrar, vigilarConsola } from './ayuda';

test('crear un gasto y encontrarlo con la búsqueda', async ({ page }) => {
  const sinErrores = vigilarConsola(page);
  await entrar(page);
  await page.getByRole('link', { name: 'Movimientos' }).click();

  await page.getByRole('button', { name: 'Nuevo' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Importe (€)').fill('18.40');
  await dialogo.getByLabel('Concepto').fill('Cena cumpleaños');
  await dialogo.getByRole('combobox', { name: /Cuenta/ }).click();
  await page.getByRole('option', { name: 'Cuenta común' }).click();
  await dialogo.getByRole('button', { name: /Restaurantes/ }).click();
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await expect(dialogo).toBeHidden();

  await page.getByRole('searchbox', { name: 'Buscar' }).fill('cumpleaños');
  await expect(page).toHaveURL(/q=cumplea/); // el filtro vive en la URL
  const fila = page.locator('[data-fila]', { hasText: 'Cena cumpleaños' }); // la fila (no es un botón: módulo 82)
  await expect(fila).toContainText('-18,40 €');
  await expect(fila).toContainText('Restaurantes');

  // Cada filtro es una entrada del historial: "atrás" lo deshace y deja la búsqueda
  await page.getByRole('radio', { name: 'Ingresos' }).click();
  await expect(page).toHaveURL(/tipo=ingreso/);
  await expect(fila).toBeHidden();
  await page.goBack();
  await expect(page).not.toHaveURL(/tipo=/);
  await expect(page).toHaveURL(/q=cumplea/);
  await expect(fila).toBeVisible();
  sinErrores();
});

test('los errores de validación se ven sin llamar a la API', async ({ page }) => {
  await entrar(page);
  await page.goto('/hogares/1/movimientos');
  await page.getByRole('button', { name: 'Nuevo' }).click();
  let peticiones = 0;
  page.on(
    'request',
    (r) => r.method() === 'POST' && r.url().includes('/movimientos/') && peticiones++,
  );
  await page.getByRole('dialog').getByRole('button', { name: 'Guardar' }).click();
  await expect(page.getByText('Indica el importe')).toBeVisible();
  expect(peticiones).toBe(0);
});
```

Se busca por **rol y nombre accesible** (*role* y *accessible name*: `getByRole('button', { name: 'Guardar' })`, `getByLabel('Concepto')`), como un *screen reader*: si un test no encuentra un botón así, probablemente un usuario con *screen reader* tampoco (módulo 59). El segundo test comprueba algo que solo se ve desde fuera: la *client-side validation* **no llama a la API**.

```ts
// e2e/tickets.spec.ts
import { expect, test } from '@playwright/test';

import { entrar, vigilarConsola } from './ayuda';

test('subir la foto de un ticket: OCR + IA y el gasto aparece solo, sin recargar', async ({
  page,
}) => {
  const sinErrores = vigilarConsola(page);
  await entrar(page);
  await page.getByRole('link', { name: 'Tickets' }).click();

  // las cuentas llegan de la API: el botón se habilita cuando hay una elegida
  await expect(page.getByRole('button', { name: 'Hacer foto o elegir archivo' })).toBeEnabled();
  await page.locator('input[type=file]').setInputFiles('e2e/fixtures/ticket.png');

  // OCR real (Tesseract) + IA simulada en el backend E2E; el estado llega por WebSocket
  const ticket = page.getByRole('link', { name: /Mercadona/ });
  await expect(ticket).toContainText('Listo', { timeout: 30_000 });
  await expect(ticket).toContainText('-4,85 €');
  // y la notificación llega por el WebSocket (los tests comparten BD: no se cuenta, se busca el aviso)
  await expect(page.getByText('Ticket de Mercadona procesado')).toBeVisible();

  await ticket.click();
  await expect(page.getByRole('img', { name: 'Foto del ticket' })).toBeVisible();
  sinErrores();
});
```

Es el test más valioso del proyecto: recorre **toda la arquitectura** de los módulos 74 y 76. Subida *multipart* → `202` → Celery → Tesseract lee la imagen → la "IA" responde → se crea el gasto → el *signal* `ticket_terminado` → el *receiver* crea la notificación → Channels la envía por el WebSocket → `Sincronizacion` invalida la lista → TanStack Query vuelve a pedirla → el estado cambia a "Listo" **sin que el test recargue**.

> 🔎 **Una *race condition* que solo ve un E2E.** La lista de cuentas llega de la API; si el usuario (o Playwright) eligiera un archivo antes de que llegue, la subida saldría sin cuenta ("Elige una cuenta"). Por eso la app deja el botón **deshabilitado** hasta que hay una cuenta elegida (módulo 81), y el test espera a que se habilite (`toBeEnabled()`), como haría una persona. Un test que subiera el archivo nada más abrir la página fallaría de vez en cuando.

```ts
// e2e/importaciones.spec.ts
import { expect, test } from '@playwright/test';

import { entrar, vigilarConsola } from './ayuda';

test('importar un extracto: vista previa, confirmar y movimientos creados', async ({ page }) => {
  const sinErrores = vigilarConsola(page);
  await entrar(page);
  await page.getByRole('link', { name: 'Importar extracto' }).click();
  // las cuentas llegan de la API: el botón se habilita cuando hay una elegida
  await expect(page.getByRole('button', { name: 'Elegir archivo' })).toBeEnabled();
  await page.locator('input[type=file]').setInputFiles('e2e/fixtures/extracto.csv');

  await expect(page.getByText('Lista para revisar')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('3 de 3')).toBeVisible();
  await expect(page.getByText('LIBRERIA PARIS')).toBeVisible();

  await page.getByRole('button', { name: /Importar 3 movimientos/ }).click();
  await expect(page.getByText('Completada', { exact: false }).first()).toBeVisible({
    timeout: 15_000,
  });

  await page.getByRole('link', { name: 'Movimientos' }).click();
  // Buscarlo: la lista es virtual (solo hay en el DOM las filas visibles) y el seed pone fechas
  // aleatorias, así que el 6 de octubre puede quedar fuera de la pantalla según el día
  await page.getByRole('searchbox', { name: 'Buscar' }).fill('transferencia de ana');
  await expect(page.locator('[data-fila]', { hasText: 'TRANSFERENCIA DE ANA' })).toContainText(
    '150,00 €',
  );
  sinErrores();
});
```

```ts
// e2e/soporte.spec.ts
import { expect, test } from '@playwright/test';

import { entrar, SOPORTE } from './ayuda';

test('un usuario normal no ve ni puede abrir el backoffice', async ({ page }) => {
  await entrar(page);
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await expect(page.getByRole('menuitem', { name: 'Soporte' })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.goto('/soporte');
  await expect(page).not.toHaveURL(/soporte/);
});

test('el personal de soporte ve el panel y la auditoría', async ({ page }) => {
  await entrar(page, SOPORTE);
  await page.getByRole('button', { name: 'Mi cuenta' }).click();
  await page.getByRole('menuitem', { name: 'Soporte' }).click();
  await expect(page.getByText('Tickets atascados')).toBeVisible();
  await page.getByRole('tab', { name: 'Hogares' }).click();
  await expect(page.getByRole('link', { name: 'Casa demo' })).toBeVisible();
  await page.getByRole('tab', { name: 'Auditoría' }).click();
  await expect(page.getByRole('combobox', { name: 'Tipo' })).toBeVisible();
});
```

Lo importante del primer test es lo que **no** se ve: un usuario normal no tiene la entrada "Soporte" en el menú y, si escribe la URL, `canMatch` le devuelve fuera. La API ya lo impedía (404, módulo 79); esto prueba que la *UI* no deja ni la puerta pintada.

```ts
// e2e/registro.spec.ts
import { APIRequestContext, expect, test } from '@playwright/test';

import { entrar, vigilarConsola } from './ayuda';

/** El enlace del último correo a `para`, leído del backend E2E (correos en memoria: config/urls_e2e.py). */
async function enlaceDelCorreo(request: APIRequestContext, para: string, asunto: string) {
  const r = await request.get('http://localhost:8000/e2e/correos', { params: { para } });
  const { correos } = (await r.json()) as { correos: { asunto: string; cuerpo: string }[] };
  const ultimo = correos.at(-1);
  expect(ultimo?.asunto).toBe(asunto);
  const enlace = new URL(ultimo!.cuerpo.match(/https?:\/\/\S+/)![0]);
  return enlace.pathname + enlace.search; // /completar-registro?uid=…&token=…
}

test('crear una cuenta: el email, el enlace del correo, la contraseña y entrar', async ({
  page,
  request,
}) => {
  const sinErrores = vigilarConsola(page);
  const email = `nueva-${Date.now()}@example.com`; // con reintentos (CI), cada intento con un email sin usar
  const password = 'una-clave-bien-larga';

  await page.goto('/login');
  await page.getByRole('link', { name: 'Crear cuenta' }).click();
  await expect(page).toHaveURL(/\/registro$/); // antes de escribir: el login también tiene «Email»
  await page.getByLabel('Email').fill(email);
  await page.getByRole('button', { name: 'Crear cuenta' }).click();
  await expect(page.getByRole('status')).toHaveText(
    'Revisa tu email: te hemos enviado un enlace para continuar.',
  );

  await page.goto(await enlaceDelCorreo(request, email, 'Completa tu registro'));
  await page.getByLabel('Contraseña nueva').fill(password);
  await page.getByLabel('Repite la contraseña').fill(password);
  await page.getByRole('button', { name: 'Activar la cuenta' }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText('Cuenta activada. Ya puedes entrar.')).toBeVisible();

  await entrar(page, { email, password });
  await expect(page.getByRole('heading', { name: 'Mis hogares' })).toBeVisible(); // aún sin hogares
  sinErrores();
});
```

Es el recorrido de alguien que llega sin cuenta, y cruza tres cosas que ningún *unit test* junta: el enlace del login, el email que manda la *task* (con el enlace que construye el *backend*: `FRONTEND_URL` + `/completar-registro?uid=…&token=…`) y la cuenta recién activada entrando por el login de siempre. El enlace se abre como **ruta relativa** (`pathname + search`): así vale aunque el *frontend* no esté en `localhost:4200`.

- **El email es nuevo en cada ejecución** (`Date.now()`): con los reintentos del CI, el segundo intento usa la misma BD; si el primero llegó a completar el registro, la API enviaría "Ya tienes una cuenta" (lo correcto) y el test no encontraría "Completa tu registro".
- **`toHaveURL(/\/registro$/)` antes de escribir**: el login también tiene un *field* "Email". Si `getByLabel('Email')` se resuelve antes de que termine la navegación, el test escribe en el del login y la pantalla nueva aparece vacía.

```ts
// e2e/movil.spec.ts
import { expect, test } from '@playwright/test';

import { entrar } from './ayuda';

test('en el móvil el menú lateral se abre con el botón @movil', async ({ page }) => {
  await entrar(page);
  await expect(page.getByRole('link', { name: 'Movimientos' })).toBeHidden();
  await page.getByRole('button', { name: 'Menú' }).click();
  await page.getByRole('link', { name: 'Movimientos' }).click();
  await expect(page.getByRole('heading', { name: 'Movimientos' })).toBeVisible();
});
```

### Ejecutar

```bash
cd frontend
npx playwright test                  # los dos proyectos
npx playwright test tickets --headed # uno, viendo el navegador
npx playwright test --ui             # modo interactivo: paso a paso, con la traza en vivo
```

```text

Running 8 tests using 1 worker

  ✓  1 [chromium] › e2e/importaciones.spec.ts:5:5 › importar un extracto: vista previa, confirmar y movimientos creados (4.0s)
  ✓  2 [chromium] › e2e/movimientos.spec.ts:5:5 › crear un gasto y encontrarlo con la búsqueda (3.5s)
  ✓  3 [chromium] › e2e/movimientos.spec.ts:37:5 › los errores de validación se ven sin llamar a la API (2.6s)
  ✓  4 [chromium] › e2e/registro.spec.ts:15:5 › crear una cuenta: el email, el enlace del correo, la contraseña y entrar (3.4s)
  ✓  5 [chromium] › e2e/soporte.spec.ts:5:5 › un usuario normal no ve ni puede abrir el backoffice (2.4s)
  ✓  6 [chromium] › e2e/soporte.spec.ts:14:5 › el personal de soporte ve el panel y la auditoría (2.7s)
  ✓  7 [chromium] › e2e/tickets.spec.ts:5:5 › subir la foto de un ticket: OCR + IA y el gasto aparece solo, sin recargar (3.1s)
  ✓  8 [movil] › e2e/movil.spec.ts:5:5 › en el móvil el menú lateral se abre con el botón @movil (3.1s)

  8 passed (35.0s)
```

Añade al `.gitignore` del *frontend* `/test-results/` y `/playwright-report/`, y al del *backend* `media-e2e/` (los tickets que suben los E2E).

## 5. En el CI

El `ci.yml` del módulo 66 ya tiene los *jobs* `backend` (con `--cov-fail-under=85`) y `frontend` (con `ng test`). Falta el tercero:

```yaml
# .github/workflows/ci.yml (continúa: dentro de jobs:)
  e2e:
    needs: [backend, frontend]                 # solo si lo rápido ya pasa: E2E es lo más lento
    runs-on: ubuntu-latest
    timeout-minutes: 20

    services:
      postgres:
        image: postgres:17
        env:
          POSTGRES_DB: gastos_e2e                # el nombre que usa config.settings.e2e
          POSTGRES_USER: gastos
          POSTGRES_PASSWORD: gastos
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U gastos -d gastos_e2e" --health-interval 5s --health-timeout 5s --health-retries 10
      redis:                                   # backend de resultados de Celery (el chord de importaciones)
        image: redis:7-alpine
        ports: ["6379:6379"]

    env:
      DATABASE_URL: postgres://gastos:gastos@localhost:5432/gastos_e2e
      DJANGO_SECRET_KEY: ci-no-es-secreto
      JWT_SIGNING_KEY: ci-no-es-secreto
      CELERY_RESULT_BACKEND: redis://localhost:6379/0

    steps:
      - uses: actions/checkout@v6

      - name: Sistema (Tesseract para el OCR real)
        run: sudo apt-get update && sudo apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-spa

      - uses: astral-sh/setup-uv@v7
        with:
          enable-cache: true
          cache-dependency-glob: backend/uv.lock

      - name: Backend preparado
        working-directory: backend
        env:
          DJANGO_SETTINGS_MODULE: config.settings.e2e
        run: |
          uv sync --locked
          uv run python manage.py migrate --noinput

      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json

      - name: Frontend y navegador
        working-directory: frontend
        run: |
          npm ci
          npx playwright install --with-deps chromium

      - name: Playwright
        working-directory: frontend
        run: npx playwright test               # arranca runserver (con preparar_e2e) y ng serve él solo

      - name: Informe y trazas si algo falla
        if: failure()
        uses: actions/upload-artifact@v6
        with:
          name: playwright-report
          path: |
            frontend/playwright-report/
            frontend/test-results/
          retention-days: 7
```

- **`needs: [backend, frontend]`**: si un *unit test* falla, no se gastan diez minutos en E2E.
- **`playwright install --with-deps chromium`**: el navegador y las librerías del sistema que necesita, solo Chromium.
- **Redis** está solo como *result backend* de Celery: el *chord* de la importación (módulo 75) necesita guardar los resultados de cada lote (*batch*) para lanzar el final, también en modo *eager*.
- **Si algo falla**, el informe HTML y las *traces* se suben como *artifact* durante 7 días.
- El *workflow* completo pasa `actionlint` (módulo 66).

### Las fronteras, en el *job* `frontend`

Las reglas de dependencia del módulo 80 (*features*, `core` y `shared`, comprobadas por ESLint) son un paso del *job* `frontend`, justo después del formato:

```yaml
# .github/workflows/ci.yml (extracto: el job frontend)
  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v6
        with:
          node-version: 24
          cache: npm
          cache-dependency-path: frontend/package-lock.json

      - run: npm ci
      - run: npx prettier --check .                           # formato
      - name: fronteras (reglas de dependencia entre features, core y shared, módulo 80)
        run: npm run lint
      - run: npm run api:tipos # la versión exacta de package.json: una nueva no cambia esquema.ts por su cuenta
      - run: git diff --exit-code src/app/core/api/esquema.ts    # tipos sincronizados con la API (módulo 80)
      - run: npx ng test --watch=false
      - run: npx ng build --configuration production          # falla si se superan los budgets (módulo 57)
      - run: npm audit --audit-level=high
        continue-on-error: true
```

Si el paso "fronteras" falla, el *job* falla y el *pull request* no se puede fusionar (con la *branch protection* del módulo 66). **Contraprueba** con el error más típico: un *component* de `shared/` que tira de un *singleton* de `core/` "porque estaba a mano":

```diff
diff --git a/src/app/shared/components/importe/importe.ts b/src/app/shared/components/importe/importe.ts
--- a/src/app/shared/components/importe/importe.ts
+++ b/src/app/shared/components/importe/importe.ts
@@ -1,5 +1,7 @@
 import { CurrencyPipe } from '@angular/common';
-import { Component, computed, input } from '@angular/core';
+import { Component, computed, inject, input } from '@angular/core';
+
+import { HogarStore } from '../../../core/hogar/hogar-store';
 
 /** Importe con signo y color: rojo los gastos, verde los ingresos. Acepta el texto decimal de la API ("-45.30"). */
 @Component({
@@ -14,5 +16,6 @@ import { Component, computed, input } from '@angular/core';
 })
 export class Importe {
   readonly valor = input.required<string | number>();
+  private readonly hogar = inject(HogarStore);
   protected readonly numero = computed(() => Number(this.valor()));
 }
```

Lo que ejecutan los pasos del *job*, en el mismo orden (formato y fronteras):

```console
$ npx prettier --check . && npm run lint
Checking formatting...
All matched files use Prettier code style!

> gastos@0.0.0 lint
> ng lint


Linting "gastos"...

…/frontend/src/app/shared/components/importe/importe.ts
  4:28  error  shared no puede importar core (reglas de dependencia del módulo 80)  boundaries/dependencies

✖ 1 problem (1 error, 0 warnings)

Lint errors found in the listed files.
$ echo $?
1
```

Prettier pasa (el código está bien formateado), pero ESLint sale con `1`: GitHub marca el paso "fronteras" en rojo y no llegan a ejecutarse ni los tests ni el *build*. La corrección no es tocar la regla, sino mover la dependencia a su sitio: si `Importe` necesitara algo del hogar, se lo daría su *page* por `input()`.

---

## ✅ Resultado de la fase

| | Tests | Tiempo |
|---|---|---|
| *Backend* (pytest, 4 procesos) | 249, *coverage* 94,5 % | ~20-55 s, según la carga de la máquina |
| *Frontend* (Vitest) | 43, en 16 archivos (65 en 18 con los de los ejercicios) | ~4 s |
| *End-to-end* (Playwright) | 8 (7 escritorio + 1 móvil) | ~45 s, con el arranque de los servidores |

Y una lección que se repite: problemas como la *race condition* de las cuentas, el 429 sin mensaje o la *session* que no sobrevive a `storageState` **no los encuentra ningún *unit test***. Los E2E son pocos, pero son los únicos que miran la app como la usa una persona.

## 🏋️ Ejercicio

1. **Cubre lo que falta de `usuarios`**: tests de registro (*sign-up*: el email de una cuenta que ya existe, escrito en otras mayúsculas; una contraseña débil al completar el registro) y de restablecimiento de contraseña (*password reset*: token válido, caducado y reutilizado), hasta que `usuarios/api/views.py` y `usuarios/services.py` lleguen al 100 %.
2. **Un E2E de presupuestos**: crea un presupuesto de 10 € para "Restaurantes", añade un gasto de 18,40 € en esa categoría y comprueba que aparece la notificación "Presupuesto superado" y que la barra del *dashboard* está en rojo.
3. **Accesibilidad automática** (*automated accessibility testing*): instala `@axe-core/playwright` y añade a `ayuda.ts` una función `sinViolaciones(page)` que falle si axe encuentra problemas graves. Llámala en cada recorrido.
4. **E2E en paralelo**: haz que cada *worker* de Playwright use su propia BD (`gastos_e2e_0`, `gastos_e2e_1`…) con `E2E_DB_NAME` y un puerto de *backend* distinto. ¿Cuánto se reduce el tiempo?

<details>
<summary>Solución</summary>

> 💡 Estos cuatro ejercicios ponen a prueba cinco detalles del proyecto que conviene conocer:
>
> 1. **Registrarse con el email de una cuenta, en otras mayúsculas.** Un `ModelSerializer` añadiría el `UniqueValidator` del email, que compararía `"ANA@x.com"` **antes** de pasarlo a minúsculas: el `INSERT` chocaría con la *constraint* `UNIQUE` (un 500). Y cuando sí lo encuentra, su "ya existe" dice qué emails tienen cuenta (*user enumeration*). Por eso el *serializer* de registro es un `Serializer` que solo normaliza, y `solicitar_registro` busca con `email__iexact` y responde siempre lo mismo (módulos 35 y 71).
> 2. **Los errores de una contraseña débil van en `password`**, no en `non_field_errors`, para que el *form* pueda marcar el *field* (al completar el registro y al recuperar la contraseña).
> 3. **Accesibilidad** (axe): filas de movimientos que no son un botón con otros botones dentro, barras de progreso con nombre, cada opción de *chip* dentro de su `listbox` y un verde de ingresos con contraste suficiente (módulos 80 y 81).
> 4. **`agrupar()` con Celery *eager*.** En los E2E no hay `countdown`: la tarea agrupada se ejecutaría al **principio** de la ventana y lo que cambiase en los 10 s siguientes se perdería (crear un presupuesto y añadir enseguida el gasto que lo supera no avisaría). Por eso el *setting* `AGRUPAR_TAREAS` es `False` solo en `e2e.py` (módulos 76 y 82).
> 5. **E2E sobre una lista virtual.** Con *virtual scroll* solo están en el DOM las filas visibles, y el *seed* pone fechas aleatorias: según el día, la fila buscada puede quedar fuera de la pantalla. Por eso el test la busca antes de comprobarla.

**1. *Coverage* de `usuarios`.** Primero, medir qué falta:

```console
$ uv run pytest usuarios --cov=usuarios --cov-report=term-missing
usuarios/api/views.py      72      4      8      1    94%   66, 104-106
usuarios/services.py       45      1     12      1    96%   60
```

Las líneas sin cubrir son la contraseña actual incorrecta, el final de la confirmación de la recuperación y el envío del enlace de recuperar a una cuenta activa (el enlace falso ya lo prueba `test_enlaces_y_contrasenas_con_el_formato_de_error`, módulo 71). Los tests:

```python
# usuarios/tests/test_cobertura.py
"""Módulo 82, ejercicio 1: lo que falta por probar de usuarios/api/views.py y usuarios/services.py."""

import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from django.core import mail
from django.utils import timezone

from conftest import UsuarioFactory
from usuarios.models import Usuario

pytestmark = pytest.mark.django_db
A = "/api/v1/auth/"


def enlace_del_email() -> dict:
    url = re.search(r"https?://\S+", mail.outbox[-1].body).group(0)
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}  # {"uid": …, "token": …}


# ── Registro ──
def test_registro_con_el_email_de_una_cuenta_en_otras_mayusculas(api, django_capture_on_commit_callbacks):
    UsuarioFactory(email="ana@example.com")
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(A + "registro/", {"email": "ANA@Example.com", "nombre": "Ana"})
    assert r.status_code == 202  # la misma respuesta que con un email nuevo
    assert Usuario.objects.filter(email__iexact="ana@example.com").count() == 1
    assert (mail.outbox[-1].to, mail.outbox[-1].subject) == (["ana@example.com"], "Ya tienes una cuenta")


@pytest.mark.parametrize(
    "password, motivo",
    [("123", "corta"), ("password123", "común"), ("ana@example.com", "parecida al email"), ("12345678901", "numérica")],
)
def test_completar_registro_con_password_debil(api, django_capture_on_commit_callbacks, password, motivo):
    with django_capture_on_commit_callbacks(execute=True):
        api.post(A + "registro/", {"email": "ana@example.com", "nombre": "Ana"})
    r = api.post(A + "completar-registro/", enlace_del_email() | {"password": password})
    assert r.status_code == 400 and "password" in r.json()["errors"], motivo
    assert not Usuario.objects.get().is_active


def test_completar_registro_con_enlace_falso(api):
    assert api.post(A + "completar-registro/", {"uid": "MQ", "token": "falso"}).status_code == 400
    assert api.post(A + "completar-registro/", {"uid": "%%%", "token": "x"}).status_code == 400  # uid ilegible


# ── Restablecer la contraseña ──
@pytest.fixture
def con_enlace(api, django_capture_on_commit_callbacks):
    u = UsuarioFactory(email="luis@example.com")
    u.set_password("la-antigua-123")
    u.save()
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(A + "recuperar-password/", {"email": "LUIS@example.com"})
    assert r.status_code == 200
    return u, enlace_del_email()


def test_solicitar_no_revela_si_el_email_existe(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = api.post(A + "recuperar-password/", {"email": "nadie@example.com"})
    assert r.status_code == 200 and r.json()["detail"].startswith("Si el email existe")
    assert len(mail.outbox) == 0


def test_token_valido_cambia_la_password(api, con_enlace):
    u, enlace = con_enlace
    r = api.post(A + "recuperar-password/confirmar/", enlace | {"password": "la-nueva-larga-456"})
    assert r.status_code == 204
    u.refresh_from_db()
    assert u.check_password("la-nueva-larga-456")


def test_token_reutilizado_no_vale(api, con_enlace):
    _, enlace = con_enlace
    assert api.post(A + "recuperar-password/confirmar/", enlace | {"password": "la-nueva-larga-456"}).status_code == 204
    # el token incluye el hash de la contraseña: al cambiarla, el mismo enlace deja de servir
    r = api.post(A + "recuperar-password/confirmar/", enlace | {"password": "otra-mas-larga-789"})
    assert r.status_code == 400


def test_token_caducado(api, con_enlace, settings, time_machine):
    _, enlace = con_enlace
    # Un día de margen: el generador de tokens usa datetime.now() (hora local, sin zona) y time_machine
    # interpreta las fechas con zona en UTC; con el margen, la diferencia de 1-2 h no importa.
    time_machine.move_to(timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT) + timedelta(days=1))
    r = api.post(A + "recuperar-password/confirmar/", enlace | {"password": "la-nueva-larga-456"})
    assert r.status_code == 400 and "caducado" in r.json()["title"]


def test_password_nueva_debil_no_se_acepta(api, con_enlace):
    u, enlace = con_enlace
    r = api.post(A + "recuperar-password/confirmar/", enlace | {"password": "123"})
    assert r.status_code == 400
    u.refresh_from_db()
    assert u.check_password("la-antigua-123")  # y el enlace sigue valiendo para un segundo intento
    assert api.post(A + "recuperar-password/confirmar/", enlace | {"password": "ahora-si-larga-1"}).status_code == 204


def test_me_lee_y_edita_solo_lo_permitido(cliente):
    u = UsuarioFactory(nombre="Ana")
    c = cliente(u)
    assert c.get(A + "me/").json()["nombre"] == "Ana"
    r = c.patch(A + "me/", {"nombre": "Ana María", "email": "otro@example.com", "es_personal": True})
    assert r.status_code == 200 and r.json()["nombre"] == "Ana María"
    u.refresh_from_db()
    assert u.email != "otro@example.com" and not u.is_staff  # los read_only se ignoran


def test_cambiar_password_con_la_actual_mal(cliente):
    u = UsuarioFactory()
    u.set_password("la-de-siempre-1")
    u.save()
    r = cliente(u).post(A + "cambiar-password/", {"actual": "no-es-esta", "nueva": "otra-larga-nueva-2"})
    assert r.status_code == 400 and "actual" in r.json()["errors"]
```

```console
$ uv run pytest usuarios --cov=usuarios --cov-report=term-missing
TOTAL     282     12     28      2    95%      ← views.py y services.py ya no aparecen: 100 % (skip_covered)
34 passed
```

El test que más aporta es el **primero**, no el porcentaje: el email de una cuenta que ya existe, escrito con otras mayúsculas. Con un `ModelSerializer`, el `UniqueValidator` del campo lo compararía **antes** de pasarlo a minúsculas y el `INSERT` acabaría en un **500**; y, cuando lo encuentra, su "ya existe" revela qué emails tienen cuenta. El *serializer*, como en el módulo 35, solo normaliza; `solicitar_registro` busca con `email__iexact` y avisa al dueño por correo:

```python
# usuarios/api/serializers.py (extracto)
class RegistroSerializer(serializers.Serializer):
    """Solo datos que no son secretos: la contraseña se elige al completar el registro."""

    email = serializers.EmailField(max_length=254)
    nombre = serializers.CharField(max_length=150, required=False, allow_blank=True)
    apellidos = serializers.CharField(max_length=150, required=False, allow_blank=True)

    def validate_email(self, email):
        # Sin comprobar si ya existe: la respuesta es la misma para un email nuevo o registrado. Un ModelSerializer
        # añadiría el UniqueValidator del campo, y su 400 "ya existe" diría qué emails tienen cuenta.
        return Usuario.objects.normalize_email(email).lower()
```

Dos detalles de los tests. El enlace se saca **del email** (`mail.outbox`), como lo usaría la persona. Y el test del token caducado mueve el reloj con un día de margen: `PasswordResetTokenGenerator` usa `datetime.now()` (hora local, sin zona) y `time_machine` interpreta las fechas con zona en UTC, así que el desfase de 1-2 h haría el test frágil sin ese margen.

> 💡 En la misma línea, el *login* tampoco distingue mayúsculas: `ANA@x.com` entra si existe `ana@x.com`, gracias a `get_by_natural_key` en el *manager* (`self.get(email__iexact=email)`), y una *constraint* `UniqueConstraint(Lower("email"), …)` hace que la BD lo garantice (módulo 71).

**2. E2E de presupuestos.**

```ts
// e2e/presupuestos.spec.ts
import { DEMO, entrar, expect, sinViolaciones, test, vigilarConsola } from './ayuda';

test('superar un presupuesto avisa en tiempo real y pinta la barra en rojo', async ({
  page,
  request,
}) => {
  test.setTimeout(60_000); // espera a Celery + WebSocket; con varios workers la máquina va cargada
  const sinErrores = vigilarConsola(page);
  // El seed pone gastos aleatorios: lo ya gastado este mes en Restaurantes se lee de la API, y el límite
  // se fija 10 € por encima (así el aviso lo provoca el gasto del test, no la creación del presupuesto)
  const { access } = await (await request.post('/api/v1/auth/login/', { data: DEMO })).json();
  const resumen = await (
    await request.get('/api/v1/hogares/1/dashboard/', {
      headers: { Authorization: `Bearer ${access}` },
    })
  ).json();
  const yaGastado = Number(
    resumen.por_categoria.find((c: { nombre: string }) => c.nombre === 'Restaurantes')?.total ?? 0,
  );
  const limite = (Math.ceil(yaGastado) + 10).toString();

  await entrar(page);
  await page.goto('/hogares/1/presupuestos');
  await expect(page.getByRole('heading', { name: /Presupuestos de/ })).toBeVisible();
  // mat-select no se abre sin opciones: hasta que llegan las categorías está desactivado (presupuestos.ts)
  const categoria = page.getByRole('combobox', { name: 'Categoría' });
  await expect(categoria).toBeEnabled();
  await categoria.click();
  await page.getByRole('option', { name: 'Restaurantes', exact: true }).click();
  await page.getByLabel('Límite (€)').fill(limite);
  await page.getByRole('button', { name: 'Añadir' }).click();
  await expect(page.getByText(new RegExp(`/ ${limite},00 €`))).toBeVisible();
  await sinViolaciones(page);

  await page.getByRole('link', { name: 'Movimientos' }).click();
  await page.getByRole('button', { name: 'Nuevo' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Importe (€)').fill('18.40');
  await dialogo.getByLabel('Concepto').fill('Cena de aniversario');
  await dialogo.getByRole('combobox', { name: /Cuenta/ }).click();
  await page.getByRole('option', { name: 'Cuenta común' }).click();
  await dialogo.getByRole('button', { name: /Restaurantes/ }).click();
  await dialogo.getByRole('button', { name: 'Guardar' }).click();

  // por el WebSocket: Celery comprueba el presupuesto y la notificación llega sin recargar
  await expect(page.getByText('Presupuesto de Restaurantes superado')).toBeVisible({
    timeout: 15_000,
  });

  await page.getByRole('link', { name: 'Resumen' }).click();
  const fila = page.locator('div.mb-3', { hasText: 'Restaurantes' });
  await expect(fila.locator('mat-progress-bar')).toHaveClass(/excedido/);
  sinErrores();
});
```

Dos ajustes respecto al enunciado, explicados en el código:

- **El límite no es 10 €, sino "lo ya gastado + 10".** El *seed* pone gastos aleatorios en Restaurantes, y con 10 € el presupuesto ya nacería superado: el aviso saldría al crearlo y no al añadir el gasto.
- **`toBeEnabled()` antes de abrir el desplegable.** `mat-select` no se abre si no tiene opciones, y las categorías llegan en una petición aparte; por eso `presupuestos.ts` lo tiene desactivado hasta que llegan (módulo 81), y el test espera a que esté activo, como en tickets con el botón de la cámara. Si un test necesita `toPass()` (reintentar hasta que salga) para un clic, primero se busca qué está esperando la persona.

Este test es el que necesita `AGRUPAR_TAREAS = False` en *eager* (el punto 4 de arriba).

**3. Accesibilidad automática** (`npm i -D @axe-core/playwright`):

```typescript
// e2e/ayuda.ts
import AxeBuilder from '@axe-core/playwright';

/**
 * Módulo 82: accesibilidad automática con axe-core. Falla con los problemas GRAVES (serious/critical)
 * de WCAG 2.1 A/AA en lo que se ve ahora mismo. No sustituye a probar con teclado y lector de pantalla:
 * axe detecta en torno a un tercio de los problemas reales.
 */
export async function sinViolaciones(page: Page) {
  // Antes, que acaben las animaciones: un diálogo a medio aparecer (opacidad < 1) da falsos fallos de contraste
  // (allSettled: una animación cancelada rechaza su `finished` con AbortError, y también vale)
  await page.evaluate(() => Promise.allSettled(document.getAnimations().map((a) => a.finished)));
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze();
  const graves = violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map(
      (v) =>
        `${v.id} (${v.impact}): ${v.help} → ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`,
    );
  expect(graves, graves.join('\n')).toEqual([]);
}
```

Se llama en cada recorrido: la lista de movimientos y su diálogo, la *preview* de importación, el ticket, el panel de soporte, el modo oscuro, el móvil… Estas son las cuatro reglas de axe que más afectan a pantallas como las de Gastos, y cómo las cumple la app:

| Regla de axe | Qué la incumpliría | Cómo se cumple en Gastos |
|---|---|---|
| `nested-interactive` (serious) | Una fila de movimientos con `role="button"` y, dentro, el menú de acciones y el chip de categoría | La fila no es interactiva. El concepto es un `<button>` cuyo `::before` cubre toda la fila (*pattern* *stretched link*), y los demás botones van encima con `relative z-10` |
| `aria-progressbar-name` (serious) | Una `mat-progress-bar` sin nombre (la app tiene 10) | `aria-label` en cada una ("Gastado de Ocio", "Subida del ticket"…) |
| `aria-required-parent` (critical) | Un chip como "Por revisar" (`role="option"`) sin `listbox` | Envuelto en `<mat-chip-listbox aria-label="Revisión">` |
| `color-contrast` (serious) | Un verde de ingresos como `oklch(0.55 …)` sobre blanco | `light-dark(oklch(0.46 0.12 150), oklch(0.8 0.14 150))`: 4,5:1 en claro **y** en oscuro |

Como la fila no es un botón, los tests la buscan con `page.locator('[data-fila]', { hasText: 'Cena cumpleaños' })` y no con `page.getByRole('button', …)`.

> ⚠️ axe encuentra en torno a un tercio de los problemas reales. El *focus* tras cerrar un diálogo, el orden de tabulación (*tab order*) o lo que anuncia un *screen reader* se siguen probando a mano (módulo 59).

**4. E2E en paralelo.** Cada *worker* necesita **su** BD y **sus** servidores. Playwright admite varios `webServer`; se generan dos por *worker*:

```typescript
// playwright.config.ts
/**
 * Módulo 82: E2E en paralelo. Cada worker tiene SU backend (puerto 8000+i, BD gastos_e2e_i) y SU
 * `ng serve` (4200+i). `e2e/ayuda.ts` apunta cada test al de su worker (testInfo.parallelIndex).
 * E2E_WORKERS=1 (por defecto) es el comportamiento de siempre.
 */
const WORKERS = Number(process.env['E2E_WORKERS'] ?? 1);
const indices = [...Array(WORKERS).keys()];

/**
 * Pruebas de punta a punta contra el backend de verdad (config.settings.e2e, módulo 82).
 * Playwright arranca los dos servidores; el del backend, siempre nuevo y con la BD recién preparada.
 */

export default defineConfig({
  ...
  fullyParallel: false, // dentro de un worker, en serie (comparten su BD)
  workers: WORKERS,
  webServer: indices.flatMap((i) => [
    {
      // --crear-bd: crea gastos_e2e_i si no existe y migra; después, datos conocidos
      command: `uv run python manage.py preparar_e2e --crear-bd && uv run python manage.py runserver ${8000 + i} --noreload`,
      cwd: '../backend',
      env: {
        DJANGO_SETTINGS_MODULE: 'config.settings.e2e',
        E2E_DB_NAME: WORKERS > 1 ? `gastos_e2e_${i}` : 'gastos_e2e',
        E2E_PUERTO: String(8000 + i),
      },
      url: `http://localhost:${8000 + i}/health/live/`,
      reuseExistingServer: false, // siempre un proceso nuevo: su caché en memoria también empieza vacía
      stdout: 'ignore' as const,
      timeout: 120_000,
    },
    {
      command: `npx ng serve --port ${4200 + i} --proxy-config e2e/proxy.e2e.mjs`,
      env: { BACKEND_PORT: String(8000 + i) },
      url: `http://localhost:${4200 + i}`,
      reuseExistingServer: !process.env['CI'],
      timeout: 180_000,
    },
  ]),
});
```

```javascript
// Proxy de `ng serve` para los E2E en paralelo (módulo 82): cada worker tiene su backend en BACKEND_PORT.
const destino = `http://localhost:${process.env['BACKEND_PORT'] ?? 8000}`;

export default {
  '/api': { target: destino, secure: false },
  '/media': { target: destino, secure: false },
  '/ws': { target: destino, secure: false, ws: true },
};
```

Cada test apunta a los servidores de su *worker* mediante el índice `parallelIndex` (0, 1…). Por eso todos los *specs* importan `test` y `expect` de `./ayuda` en vez de `@playwright/test`:

```typescript
// e2e/ayuda.ts
/**
 * El `test` de todos los specs: igual que el de Playwright, pero con la baseURL del worker
 * (http://localhost:4200, 4201…). Así `page.goto('/…')` y `request` van a SU servidor (módulo 82).
 */
export const test = base.extend({
  // eslint-disable-next-line no-empty-pattern
  baseURL: async ({}, usar, info) => usar(`http://localhost:${4200 + info.parallelIndex}`),
});
export { expect };
```

En el *backend*, el puerto de la "IA" simulada pasa a depender del *worker* (`IA_BASE_URL = f"http://localhost:{env('E2E_PUERTO', default='8000')}/e2e/ia/"`), el E2E del registro lee los correos del *backend* de su *worker* (`http://localhost:${8000 + test.info().parallelIndex}/e2e/correos`), y `preparar_e2e` aprende a crear su BD:

```python
# core/management/commands/preparar_e2e.py
import psycopg
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.management import BaseCommand, CommandError, call_command
from psycopg import sql

from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Deja la BD de pruebas E2E en un estado conocido (solo con config.settings.e2e)."

    # Los checks del sistema se conectan a la BD (GeneratedField pregunta qué admite PostgreSQL) y con
    # --crear-bd todavía no existe: se omiten aquí; migrate (call_command) no los necesita.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--crear-bd", action="store_true", help="Crea la BD si no existe y aplica migraciones")

    def handle(self, *args, crear_bd=False, **opciones):
        if settings.ROOT_URLCONF != "config.urls_e2e":
            raise CommandError("Solo con DJANGO_SETTINGS_MODULE=config.settings.e2e: borra todos los datos.")
        if crear_bd:  # módulo 82: una BD por worker de Playwright (gastos_e2e_0, gastos_e2e_1…)
            self._crear_bd()
            call_command("migrate", interactive=False, verbosity=0)
        call_command("flush", interactive=False, verbosity=0)  # vacía las tablas; post_migrate recrea los grupos
        call_command("seed", movimientos=300, forzar=True, verbosity=0)  # demo@example.com / demo12345-demo
        soporte = Usuario.objects.create_user("soporte@example.com", "soporte12345", nombre="Soporte", is_staff=True)
        soporte.groups.add(Group.objects.get(name="Soporte"))
        self.stdout.write(self.style.SUCCESS("BD E2E preparada"))

    def _crear_bd(self):
        bd = settings.DATABASES["default"]
        # se conecta a la BD "postgres" (siempre existe) para crear la de este worker
        with psycopg.connect(
            dbname="postgres",
            user=bd["USER"],
            password=bd["PASSWORD"],
            host=bd["HOST"],
            port=bd["PORT"] or 5432,
            autocommit=True,  # CREATE DATABASE no puede ir dentro de una transacción
        ) as conexion:
            existe = conexion.execute("SELECT 1 FROM pg_database WHERE datname = %s", [bd["NAME"]]).fetchone()
            if not existe:
                conexion.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(bd["NAME"])))
```

`requires_system_checks = []` hace falta: los *checks* de Django **se conectan a la BD** (el de `GeneratedField` pregunta qué admite PostgreSQL) y fallarían antes de crearla.

**¿Cuánto se reduce el tiempo?** Medido en esta máquina, que tiene **2 CPU**:

| | Total | Tests |
|---|---|---|
| `E2E_WORKERS=1` | 1 min 30 s | 17 ✔ |
| `E2E_WORKERS=2` | 1 min 19 s | 17 ✔ |

(Los 17 son los 8 del módulo más los de las soluciones de los ejercicios de los módulos 80-82 que había al medir: por eso la base es 1 min 30 s y no 45 s.)

**Un 12 %, mucho menos que la mitad**, y la medida explica por qué. Arrancar los servidores (dos `ng serve` compilando a la vez, dos *backends* aplicando *migrations* y sembrando datos) se come buena parte del tiempo, y con 2 CPU el OCR de Tesseract y los navegadores compiten entre sí. El paralelismo compensa con muchos tests y máquinas con más núcleos. En el CI, mejor que más *workers* en una máquina es repartir los tests entre varias máquinas (*sharding*): `npx playwright test --shard=1/3` en tres *jobs*.

</details>

## 🎤 Preguntas de entrevista

1. ¿Qué aporta la *branch coverage* frente a la *line coverage*? ¿Por qué un 100 % no garantiza nada?
2. ¿Por qué hace falta `django_capture_on_commit_callbacks` para probar una tarea que se encola en `on_commit`?
3. ¿Cómo probarías una integración con un servicio externo (la IA) sin llamarlo nunca en los tests (*mock*)? ¿Y en los E2E (*fake*)?
4. ¿Qué es un test *flaky* y qué dos causas de este módulo lo habrían provocado?
5. ¿Por qué buscar elementos por rol y nombre accesible en lugar de por clases CSS o `data-testid`?
