# 89 · Ampliación: arquitectura hexagonal (III): el microservicio de estadísticas (FastAPI)

> **Viene del 86c**: el bloque de despliegue en AWS (86, 86b y 86c) se lee entre el 88c y este, y el 86 dejó en el motor del servicio Aurora con IAM (§7.3).
>
> **Objetivo:** llevar el servicio de estadísticas del módulo 85 (FastAPI + SQLAlchemy 2 + Alembic + un *consumer* de Kafka) a **arquitectura hexagonal con exactamente la misma estructura de carpetas que las apps de Django** de los módulos 87 y 88: `domain/{bo,vo,enums,exceptions,events,services,read_models,repositories}`, un paquete por ***use case*** con su interfaz y sus DTOs (aquí, de Pydantic), `application/ports`, y una `infrastructure/` con `api/v1/{routers,schemas}`, `api/exceptions`, `database/{models,repositories}` (SQLAlchemy) y un `container.py` que FastAPI usa con `Depends`. Interfaces con `abc.ABC`, un archivo por clase, CQRS con *command repositories* y *query services*, **tests en espejo** (dominio y *use cases* sin PostgreSQL ni Kafka), ***contract tests*** e **import-linter** en el CI. Todo **sin cambiar nada de lo que usa Angular ni de lo que opera quien despliega**: misma API (`/estadisticas/v1/...`, esquema OpenAPI byte a byte igual), los mismos comandos y el mismo consumo de Kafka. La base de datos gana **una tabla**, `versiones_borradas`, para que un borrado recuerde su versión (§7.4); lo demás que cambia a propósito está en §14.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 86c y no toca el proyecto base. El código de referencia está en los *commits* `89` (el cuerpo del módulo) y `89 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el tercero de la serie: el **87** fijó la arquitectura y las convenciones (con la app de finanzas) y el **88** las aplicó al resto de apps de Django. Aquí no se toca ni una línea de Django: se aplican **las mismas convenciones** a un servicio que no es Django, y por eso este módulo es, sobre todo, una tabla de equivalencias.
>
> **Módulos que se aplican:** 31 (tests), 36 (permisos por hogar), 66 (CI), 84 (OpenTelemetry), 85 (Kafka, el *outbox* y el servicio de estadísticas, con sus ejercicios: retraso del *consumer*, mensajes aparcados, reconstruir), 86 (Aurora con IAM en el motor), 87 (las convenciones: estructura, interfaces, DTOs, *composition root*, CQRS, tests en espejo, import-linter) y 88 (las mismas convenciones en todas las apps).
>
> **Este módulo parte del servicio del 85 con sus ejercicios 2-5** (el retraso del *consumer*, los mensajes aparcados, `revisado` y reconstruir, varios consumidores) y los lleva a la nueva estructura (§3.10, §5.1, §6.3, §6.5, §7.1, §8.2, §8.4 y §12.8). Si no los hiciste, hazlos antes o copia sus soluciones del 85: el cuerpo del 89 cuenta con esas piezas.
>
> **Documentación oficial:** [FastAPI: *Dependencies*](https://fastapi.tiangolo.com/tutorial/dependencies/) · [FastAPI: *Testing Dependencies with Overrides*](https://fastapi.tiangolo.com/advanced/testing-dependencies/) · [FastAPI: *Bigger Applications* (`APIRouter`)](https://fastapi.tiangolo.com/tutorial/bigger-applications/) · [FastAPI: *Handling Errors* (*exception handlers*)](https://fastapi.tiangolo.com/tutorial/handling-errors/) · [Pydantic: *Models* (`from_attributes`, `frozen`)](https://docs.pydantic.dev/latest/concepts/models/) · [SQLAlchemy 2: *Session* y transacciones](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html) · [SQLAlchemy 2: `begin_nested()` (*savepoints*)](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#using-savepoint) · [SQLAlchemy: `INSERT … ON CONFLICT` de PostgreSQL](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert) · [Alembic: `compare_metadata`](https://alembic.sqlalchemy.org/en/latest/api/autogenerate.html#alembic.autogenerate.compare_metadata) · [confluent-kafka: `Consumer`](https://docs.confluent.io/platform/current/clients/confluent-kafka-python/html/index.html#consumer) · [Python: `abc` (*abstract base classes*)](https://docs.python.org/3/library/abc.html) · [PEP 634: *structural pattern matching*](https://peps.python.org/pep-0634/) · [import-linter](https://import-linter.readthedocs.io/en/stable/) · [Alistair Cockburn: *Hexagonal Architecture*](https://alistair.cockburn.us/hexagonal-architecture/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. Si has hecho el 87 y el 88, ya conoces las ideas y el árbol de carpetas: aquí verás **cómo se traducen a FastAPI** (`Depends`, Pydantic, SQLAlchemy) y qué cambia cuando lo que entra no son *requests* sino mensajes de Kafka.

### El problema, con un ejemplo que ya conoces

El servicio de estadísticas del módulo 85 cabe en ocho archivos: `bd.py`, `proyeccion.py`, `consumidor.py`, `api.py`… Para lo que hacía es la forma adecuada: poco código, todo a la vista. Pero el servicio **crece**, y con él tres preguntas:

- **"Quiero reintentar los mensajes aparcados ahora que he desplegado el arreglo."** La lógica de un lote (una *transaction*, el reintento con un *savepoint* por mensaje si hay un venenoso, aparcar, anotar el progreso, confirmar los aparcados antes del `COMMIT`) vive en `consumidor.py`, mezclada con la API de `confluent_kafka` (`msg.topic()`, `msg.key()`), la `Session` de SQLAlchemy y el *span* de OpenTelemetry. Un comando nuevo tendría que **copiarla**.
- **"¿Qué pasa si no se puede guardar un aparcado?"** Es una regla delicada (no se confirma nada y el lote se repite). Para probarla hoy necesitas PostgreSQL **y** Kafka: los 34 tests del servicio usan PostgreSQL y 7 de ellos, además, Kafka.
- **"La Parte 7 quiere una API v2."** ¿Dónde va? ¿Y cómo pruebas que la v1 no cambia?

Y una cuarta, de equipo: **quien viene del monolito** abre `estadisticas/` y no encuentra nada donde lo espera. En `finanzas` sabe que los *business objects* están en `domain/bo/`, los contratos en `domain/repositories/i_*.py`, cada *use case* en su paquete y la API en `infrastructure/api/v1/`. Aquí, en ocho archivos planos.

Ninguna de las cuatro señala un error: señalan que **el servicio ya tiene un núcleo** (qué significa un mensaje, qué versión gana, qué hacer con uno que nunca se podrá aplicar, qué meses entran en "los últimos 12") y que ese núcleo merece estar **separado de Kafka, de SQLAlchemy y de FastAPI**, **con el mismo árbol que el resto de Gastos**:

- **Las reglas** van en `domain/`: los *business objects* `Movimiento` y `Membresia` (fotos con versión), los *value objects* `Mes` y `Periodo`, los eventos (`MovimientoGuardadoEvent`…) y el *domain service* `interpretar()` (de bytes y *headers* a un evento).
- **Cada operación** es un ***use case*** con su interfaz: `ProcesarLoteUseCase` (lo usan el *consumer* y el comando de reintentar), `ReconstruirProyeccionUseCase` y los tres de consulta de la API (`ObtenerTendenciaUseCase`…).
- Lo que el núcleo necesita de fuera se declara como **interfaces** (`abc.ABC`): *command repositories* y *query services* en `domain/repositories/`, y la transacción, el *topic* de aparcados, las trazas, el *consumer group* y el reloj como ***ports*** en `application/ports/`. SQLAlchemy, Kafka y OpenTelemetry los cumplen con ***adapters*** en `infrastructure/`.
- **Quién monta qué**, en un solo sitio: `infrastructure/container.py`, el ***composition root***. FastAPI lo usa con `Depends`.
- **Que nadie se salte las capas**, lo vigila **import-linter** en el CI.

### La idea en una imagen

![Ports and adapters en el servicio de estadísticas: la API, Kafka y los comandos llaman a los use cases; el dominio y las interfaces en el centro; los adapters de salida las implementan; infrastructure/container.py lo monta](img/89-hexagono.svg)

- **Cuatro entradas, un núcleo.** La API, el *consumer* de Kafka y los comandos (`reconstruir`, y en el ejercicio 1 `reintentar`) son *driving adapters*: convierten lo suyo (una *request*, un `confluent_kafka.Message`, unos argumentos) en el InputDTO del *use case* y lo llaman.
- **La API también pasa por *use cases***, de consulta: `ObtenerTendenciaUseCase` decide el periodo con el dominio (`Periodo`) y lee con un *query service* (`IMovimientoQueryService`) que agrega en PostgreSQL. Es el CQRS del 87: escribir con *command repositories*, leer con *query services*, y nunca mezclados.
- **A la derecha, los *driven adapters***: repositorios y *query services* de SQLAlchemy (asíncronos, con `AsyncSession`), la unidad de trabajo (`UnidadDeTrabajoSQL`), el *topic* de aparcados, las trazas de OpenTelemetry, el *consumer group* y el reloj. Cada uno hereda de su interfaz.
- **`infrastructure/container.py`** monta los *use cases*. FastAPI lo usa con `Depends(container.obtener_tendencia)`; el *consumer* y los comandos lo llaman directamente. En un test, `app.dependency_overrides` cambia una pieza sin tocar el código.

Es como **la cocina de un restaurante con varias ventanillas**: la de sala, la de comida para llevar y la de *catering* (los *adapters* de entrada) pasan comandas distintas, pero en la cocina **la receta es una** (el *use case*). La cocina pide ingredientes a "un proveedor de verduras" (la interfaz), no a "la frutería de la esquina" (el *adapter*); quién es el proveedor lo decide el gerente una vez (el *composition root*). Y todas las cocinas de la cadena tienen **la misma distribución**: quien cambia de local sabe dónde está cada cosa.

| | Servicio del 85 | Servicio hexagonal (89) |
|---|---|---|
| Dónde está cada cosa | Ocho archivos planos | El árbol de las apps de Django: `domain/bo/`, `application/<x>_use_case/`, `infrastructure/api/v1/routers/`… |
| Qué significa un mensaje | `aplicar()` en `proyeccion.py`, con la `Session` | `interpretar()` en `domain/services/interpretacion.py`: Python puro |
| "Solo gana una versión más nueva" | Un `INSERT … ON CONFLICT … WHERE` | La misma sentencia, como **contrato** de una interfaz con dos implementaciones probadas igual |
| Lote, venenosos, *savepoints*, progreso | `consumidor.py`, junto a Kafka y OpenTelemetry | `ProcesarLoteUseCase`; el *consumer* solo traduce y confirma *offsets* |
| Un *endpoint* | Autenticación, SQL y fechas en `api.py` | Router (traduce) → *use case* de consulta (fechas) → *query service* (SQL) → *schema* |
| Probar "si no se guarda un aparcado, no se confirma nada" | PostgreSQL + Kafka | *Fakes*: milisegundos |
| Un segundo punto de entrada (reintentar) | Copiar el bucle | `container.procesar_lote().ejecutar(entrada)` |
| Cambiar "hoy" en un test de la API | Imposible sin parchear `date` | `app.dependency_overrides[container.reloj]` |

![Un lote de Kafka: el consumer traduce, ProcesarLoteUseCase orquesta en una transacción, el dominio interpreta, los repositorios escriben y los venenosos se aparcan](img/89-lote.svg)

- **El *consumer* traduce** cada mensaje a un `MensajeInputDTO` (un mensaje de Kafka **sin** Kafka) y, **solo cuando el *use case* ha confirmado**, confirma los *offsets*.
- **El *use case* orquesta**: abre la transacción, pide al dominio que interprete cada mensaje y a los repositorios que guarden; si hay un venenoso, deshace y repite con un *savepoint* por mensaje.
- **Los repositorios traducen** lo que PostgreSQL rechaza (`DataError`) a una excepción del dominio (`EventoInvalidoException`): el *use case* no sabe de SQLAlchemy.

### Pruébalo: un *use case* detrás de `Depends`, y un *fake* con `dependency_overrides`

Un *use case* con su interfaz y su transacción (`@with_transaction` sobre un *port*), la interfaz de un repositorio y su *fake* (que **hereda** de ella), un *endpoint* `async def` que pide el *use case* al "container" con `Depends`, y un test que cambia esa pieza.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/89-puertos/`, fuera de Gastos. Crea ahí `puertos_fastapi.py` con el código de abajo y ejecútalo con el comando. No necesitas proyecto ni *virtual environment*: `uv run --with` instala FastAPI y httpx solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
uv run --with fastapi==0.159.1 --with httpx python puertos_fastapi.py
```

```python
# puertos_fastapi.py — un use case con su interfaz y su transacción (@with_transaction sobre un port), un repositorio
# con su interfaz y su fake; FastAPI y Depends como composition root. Sin base de datos
import functools
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


@dataclass(frozen=True)
class Movimiento:  # domain/bo: una foto con versión
    id: int
    importe: str
    version: int


class IMovimientoCommandRepository(ABC):  # domain/repositories: "guarda si es más nuevo"
    @abstractmethod
    async def guardar(self, m: Movimiento) -> bool: ...


class IUnidadDeTrabajo(ABC):  # application/ports: QUÉ va junto; el CÓMO, en infrastructure
    @abstractmethod
    async def __aenter__(self): ...

    @abstractmethod
    async def __aexit__(self, *excepcion): ...


def with_transaction(metodo):  # application/decorators: solo conoce el port
    @functools.wraps(metodo)
    async def en_transaccion(self, *args, **kwargs):
        async with self.uow:
            return await metodo(self, *args, **kwargs)

    return en_transaccion


class IAplicarUseCase(ABC):  # application/aplicar_use_case/i_aplicar_use_case.py
    @abstractmethod
    async def ejecutar(self, m: Movimiento) -> str: ...


class AplicarUseCase(IAplicarUseCase):  # no sabe de HTTP, de SQL ni de FastAPI
    def __init__(self, *, uow: IUnidadDeTrabajo, movimientos: IMovimientoCommandRepository):
        self.uow = uow
        self.movimientos = movimientos

    @with_transaction
    async def ejecutar(self, m: Movimiento) -> str:
        return "guardado" if await self.movimientos.guardar(m) else "ignorado"


class MovimientoCommandRepositoryFake(IMovimientoCommandRepository):  # tests/fakes: hereda de la interfaz
    def __init__(self):
        self.filas: dict[int, Movimiento] = {}

    async def guardar(self, m: Movimiento) -> bool:
        if m.id in self.filas and self.filas[m.id].version >= m.version:
            return False
        self.filas[m.id] = m
        return True


class UnidadDeTrabajoFake(IUnidadDeTrabajo):  # tests/fakes: cuenta las transacciones
    confirmadas = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, tipo, *_):
        self.confirmadas += tipo is None


def aplicar() -> IAplicarUseCase:  # infrastructure/container.py: en producción, con SQLAlchemy
    raise RuntimeError("aquí iría PostgreSQL")


app = FastAPI()


@app.post("/movimientos/{pk}")  # infrastructure/api/v1/routers: traduce y llama, con await
async def recibir(pk: int, importe: str, version: int, caso: Annotated[IAplicarUseCase, Depends(aplicar)]) -> dict:
    return {"resultado": await caso.ejecutar(Movimiento(pk, importe, version))}


repo, uow = MovimientoCommandRepositoryFake(), UnidadDeTrabajoFake()
app.dependency_overrides[aplicar] = lambda: AplicarUseCase(uow=uow, movimientos=repo)  # UNA pieza
with TestClient(app) as cliente:
    for importe, version in [("-10.00", 2), ("-99.00", 1), ("-12.50", 3)]:
        print(version, cliente.post("/movimientos/7", params={"importe": importe, "version": version}).json())
print("queda:", repo.filas[7], "| transacciones:", uow.confirmadas)
print("¿SQLAlchemy cargado?", "sqlalchemy" in __import__("sys").modules)


class RepositorioAMedias(IMovimientoCommandRepository):  # a una implementación le falta un método…
    pass


try:
    RepositorioAMedias()
except TypeError as e:
    print("TypeError:", e)
```

```text
2 {'resultado': 'guardado'}
1 {'resultado': 'ignorado'}
3 {'resultado': 'guardado'}
queda: Movimiento(id=7, importe='-12.50', version=3) | transacciones: 3
¿SQLAlchemy cargado? False
TypeError: Can't instantiate abstract class RepositorioAMedias without an implementation for abstract method 'guardar'
```

Lo que tienes que ver:

- **La versión 1 llega tarde y se ignora**: es la regla de idempotencia de la proyección (módulo 85), y el *use case* ni la conoce: la cumple quien implementa la interfaz.
- **Cada llamada, una transacción, y el *use case* ni la abre a mano**: `@with_transaction` hace `async with self.uow` alrededor de `ejecutar()`. El decorador solo conoce el *port* (`IUnidadDeTrabajo`); qué hay detrás (SQLAlchemy en el servicio, un contador aquí) lo decide quien monta el *use case*.
- **El *endpoint* no sabe qué hay detrás**: pide un `IAplicarUseCase` a `Depends(aplicar)`. En el servicio, esa función vive en `infrastructure/container.py` y monta el repositorio de SQLAlchemy.
- **Comenta la línea de `dependency_overrides`** y el test intenta usar la pieza de producción: `RuntimeError: aquí iría PostgreSQL`. Con el *override*, ni se importa SQLAlchemy.
- **A una implementación le falta un método y falla al instanciarla** (`TypeError`), no cuando alguien lo llama: es lo que da `ABC` frente a `typing.Protocol` (módulo 87, §3.3).

¿Y si alguien, con prisa, importa SQLAlchemy en el dominio "solo para un `func`", un *use case* importa un repositorio concreto o uno de consulta reutiliza el DTO de otro? `uv run lint-imports` (y el CI) lo para y dice dónde (salida recortada):

```text
El dominio y la aplicación no conocen la infraestructura, FastAPI, SQLAlchemy, 
Kafka, OpenTelemetry ni la configuración BROKEN
El dominio es Python puro: ni siquiera Pydantic KEPT
estadisticas: cada capa solo importa las de debajo BROKEN
Un use case no importa otro: lo que comparten va en application/shared o en 
ports BROKEN

Contracts: 1 kept, 3 broken.
…
estadisticas.application is not allowed to import estadisticas.infrastructure:

-   estadisticas.application.procesar_lote_use_case.procesar_lote_use_case -> 
estadisticas.infrastructure.database.repositories.movimiento_command_repository_
sql (l.13)
…
estadisticas.domain is not allowed to import sqlalchemy:

-   estadisticas.domain.vo.periodo -> sqlalchemy (l.8)
…
estadisticas.application.obtener_tendencia_use_case is not allowed to import 
estadisticas.application.obtener_sin_revisar_use_case:

- estadisticas.application.obtener_tendencia_use_case.obtener_tendencia_use_case
-> 
estadisticas.application.obtener_sin_revisar_use_case.dtos.mes_sin_revisar_outpu
t_dto (l.8)
```

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| **La misma estructura que el monolito** | Quien conoce una app de Django sabe dónde está cada cosa en el servicio | Cada servicio con su propia organización: hay que aprender cada uno |
| **`interpretar()`** (`domain/services/`) | Un solo sitio dice qué significa un mensaje: *schema*, versión, *tombstone*, clave | El formato se interpreta en el *consumer*, en los tests y en cada comando nuevo, cada uno a su manera |
| ***Business objects* como fotos** (`domain/bo/`, `frozen`) | Una versión completa de un dato de Django, que otra más nueva sustituye entera | Diccionarios sueltos que viajan del JSON a la `Session` |
| ***Value objects*** (`Mes`, `Periodo`) | "Los últimos 12 meses", "el mes en curso solo hasta hoy", "cuántos martes": probados sin BD | Aritmética de fechas repartida por los *endpoints* y probada solo a través de HTTP |
| ***Use cases*** con su interfaz | La política del lote, o qué periodo se pide, en un sitio, reutilizable por cualquier entrada | El bucle de Kafka o el *router* la contienen; reintentar, una v2 o una *tool* la copian |
| **InputDTO / OutputDTO** (Pydantic) | La entrada y la salida del *use case* sin `confluent_kafka` ni FastAPI | El *use case* recibe un `Message` de Kafka o devuelve el *schema* de la API |
| ***Schemas*** (`api/v1/schemas/`) | El contrato OpenAPI, separado del de la aplicación | Cambiar un DTO cambia la API sin que nadie lo note |
| **Interfaces** (`I…CommandRepository`, `I…QueryService`, *ports*) | El núcleo dice qué necesita; dos implementaciones (la de verdad y el *fake*) | El *use case* importa SQLAlchemy y Kafka: adiós a probarlo sin infraestructura |
| ***Command repositories*** de SQLAlchemy | La regla de las versiones en **una** sentencia; `DataError` → `EventoInvalidoException` | *Race conditions* con "leer y luego escribir"; excepciones de SQLAlchemy en el *use case* |
| ***Query services*** | Agregar en PostgreSQL y devolver *read models* del dominio | Consultas sueltas en los *routers*, sin frontera que comparta la v2 o un agente |
| **`IUnidadDeTrabajo`** + **`@with_transaction`** (`application/`) | Qué operaciones van juntas lo dice el *use case*, sin saber de SQLAlchemy | La transacción se abre en el *router* o en cada repositorio: o nada es atómico, o la aplicación importa la base de datos |
| ***Composition root*** (`infrastructure/container.py`) | Un sitio decide qué *adapter* va con cada interfaz; FastAPI lo usa con `Depends` | Cada *router*, el *consumer* y cada comando montan lo suyo; un test no puede cambiar una pieza |
| ***Exception handler*** (`api/exceptions/`) | Una excepción del dominio sale como el HTTP de siempre (422) | `HTTPException` dentro del *use case*: deja de servir al *consumer* |
| ***Fakes*** + ***contract tests*** | Tests de *use cases* en milisegundos que no mienten | Todo con PostgreSQL y Kafka (lento), o *fakes* que se portan distinto que la base de datos |
| **import-linter** | Las capas no se degradan | El primer "solo esta vez" es el comienzo de las carpetas sin arquitectura |

### Dónde encaja en Gastos

- **Antes**: el servicio de estadísticas del módulo 85 (con sus ejercicios: retraso del *consumer*, *dead letter queue*, `revisado` recuperado reconstruyendo), con lo que le añadió el 86 (Aurora con IAM en `bd.py` y `ajustes.py`); el 87, el 88, el 86b y el 86c no lo tocan.
- **En este módulo**: todo `estadisticas/estadisticas/` y `estadisticas/tests/`, `migraciones/env.py` (de dónde salen las tablas) y una *migration* nueva (`0003_versiones_borradas.py`), los contratos de import-linter en `estadisticas/pyproject.toml`, dos *steps* del *job* `estadisticas` de `.github/workflows/ci.yml` y la sección del servicio en `docs/arquitectura.md` (§12, con la tabla de equivalencias Django ↔ FastAPI). Los comandos (`uvicorn estadisticas.api:app`, `python -m estadisticas.consumidor`, `python -m estadisticas.reconstruir --si`), el `Dockerfile`, `compose.prod.yaml` y el *frontend* no cambian.
- **Después**: la **Parte 7** (agentes de IA). Sus *tools* serán *driving adapters* de los mismos *use cases*, también los de este servicio; y si un cliente necesita otra forma de los datos, una `api/v2` como la del ejercicio 2.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "En FastAPI ya tienes <code>Depends</code>. ¿Para qué quieres un <i>composition root</i>?"</summary>

`Depends` es un mecanismo de *dependency injection*, pero no dice **dónde** se decide qué implementación va detrás de cada interfaz. Si cada *router* escribe `Depends(lambda: ObtenerTendenciaUseCase(MovimientoQueryServiceSQL(...), ...))`, esa decisión está repartida, y el *consumer* de Kafka o un comando de línea (que no pasan por FastAPI) la repiten. Con un `infrastructure/container.py`, `Depends` **apunta** al *composition root* (`Depends(container.obtener_tendencia)`), el *consumer* y los comandos piden ahí su *use case* (`container.procesar_lote()`), y un test cambia una pieza en un solo sitio (`app.dependency_overrides[container.reloj]` o `monkeypatch.setattr(container, ...)`).
</details>

<details>
<summary>2. Los <i>endpoints</i> de estadísticas solo leen. ¿Por qué pasan por un <i>use case</i> y por un <i>query service</i> con interfaz?</summary>

Por tres motivos. **La frontera de lectura es una**: la v1, la v2 del ejercicio 2 y, en la Parte 7, la *tool* de un agente piden "la tendencia de este hogar" al mismo `ObtenerTendenciaUseCase`; si la lógica estuviera en el *router*, cada entrada la copiaría. **Hay reglas**: qué meses entran, que un `hasta` futuro cuenta como el mes actual, que el mes en curso solo cuenta hasta hoy (con un reloj que el test controla); eso no es SQL ni HTTP. **Y es la misma convención que el monolito** (módulo 87, §3.9): toda lectura pasa por un *query service* del dominio y un *use case* de consulta, que traduce los *read models* a su OutputDTO. El SQL sigue donde rinde, dentro del *query service*.
</details>

<details>
<summary>3. Si "solo gana una versión más nueva" se cumple en una sentencia SQL, ¿qué pinta en el dominio?</summary>

Es una regla de negocio de la proyección, así que se **declara** en el dominio: en el contrato de la interfaz (`IMovimientoCommandRepository.guardar`: "lo guarda si su versión es más nueva; `True` si lo ha guardado"). Cada implementación la **cumple** a su manera: la de SQLAlchemy en una sola sentencia (`INSERT … ON CONFLICT DO UPDATE … WHERE version < excluded.version`), sin "leer y luego escribir", que con dos *consumers* sería una *race condition*; el *fake*, comparando en un diccionario. Los *contract tests* ejecutan los mismos tests contra las dos.
</details>

<details>
<summary>4. Los <i>fakes</i> deshacen sus cambios si la transacción falla. ¿Basta con eso para confiar en los tests de los <i>use cases</i>?</summary>

No del todo. Los *contract tests* garantizan que los *fakes* cumplen el contrato de los repositorios, pero hay comportamientos de PostgreSQL que un *fake* no imita: tras un error dentro de una transacción, PostgreSQL la deja **rota** y rechaza todo lo que venga detrás hasta el `ROLLBACK`. Por eso el *use case* usa un *savepoint* por mensaje al repetir un lote. Si lo quitas, los tests con *fakes* siguen en verde; el que lo detecta es un test del *use case* con los repositorios de verdad (`test_procesar_lote_sql.py`, §12). Regla práctica: *fakes* para la orquestación, y al menos un test de integración por cada propiedad que dependa de la base de datos.
</details>

> **Ahora sí, el detalle.** Por qué ahora (§1); la misma estructura que el monolito, y su equivalencia con la habitual en FastAPI (§2); las decisiones (§3); el mapa antes/después (§4); el dominio (§5); la aplicación (§6); la base de datos (§7); Kafka (§8); telemetría (§9); la API (§10); el *composition root* y los puntos de entrada (§11); los tests en espejo (§12); import-linter y CI (§13); la verificación (§14) y `docs/arquitectura.md` (§15).

---

## 1. Por qué ahora: el servicio crece

El servicio del módulo 85 se diseñó **plano** a propósito: un microservicio de lectura, ocho archivos, cada uno con una responsabilidad clara (`bd.py`, `proyeccion.py`, `consumidor.py`, `api.py`…). Con ese tamaño, una arquitectura por capas habría sido ceremonia. Lo que cambia ahora es **lo que se le va a pedir** y **quién lo va a mantener**:

- **Más puntos de entrada para la misma operación.** Reintentar los mensajes aparcados cuando se ha desplegado un arreglo (ejercicio 1), un *backfill* desde un fichero, y en la Parte 7 las *tools* de un agente. Todos quieren "aplica estos mensajes como lo haría el *consumer*".
- **Más formas de leer.** Una v2 de la API para un cliente nuevo (ejercicio 2) sin tocar la v1 que usa Angular.
- **Reglas que merecen tests rápidos.** La política de un lote es lo más delicado del servicio, y solo se puede probar con PostgreSQL y Kafka arrancados.
- **El mismo equipo que mantiene el monolito.** Desde el 88, todas las apps de Django tienen el mismo árbol. Un servicio con otro es un segundo mapa que aprender.

Así es el corazón del *consumer* del 85:

```python
# estadisticas/estadisticas/consumidor.py (extracto)
def _aplicar(validos, *, con_cuidado: bool) -> None:
    progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
    aparcados = 0
    with sesion() as s, s.begin():
        for msg in validos:
            cabeceras = _cabeceras(msg)
            clave = (msg.key() or b"").decode(errors="replace")
            # Este span cuelga del de publicación del relay, que cuelga de la petición que hizo el cambio
            with tracer.start_as_current_span(
                f"process {msg.topic()}",
                context=propagate.extract(cabeceras),
                kind=SpanKind.CONSUMER,
                attributes={
                    "messaging.system": "kafka",
                    "messaging.operation.type": "process",
                    "messaging.destination.name": msg.topic(),
                    "messaging.destination.partition.id": str(msg.partition()),
                    "messaging.kafka.offset": msg.offset(),
                    "messaging.kafka.message.key": clave,
                },
            ) as span:
                if not con_cuidado:
                    try:
                        resultado = aplicar(s, msg.topic(), clave, msg.value(), cabeceras)
                    except VENENOSOS as e:
                        raise _HayVenenosos from e  # deshace el lote y se repite con cuidado
                else:
                    try:
                        with s.begin_nested():  # SAVEPOINT: si este mensaje falla, se deshace solo él
                            resultado = aplicar(s, msg.topic(), clave, msg.value(), cabeceras)
                    except VENENOSOS as e:
                        _aparcar(msg, e)
                        aparcados += 1
                        resultado = "aparcado"
                span.set_attribute("estadisticas.resultado", resultado)
            _tipo, marca_ms = msg.timestamp()
            progreso[(msg.topic(), msg.partition())] = (msg.offset(), datetime.fromtimestamp(marca_ms / 1000, UTC))
        for (topic, particion), (offset, marca) in progreso.items():
            fila = insert(Progreso).values(topic=topic, particion=particion, offset=offset, marca=marca)
            s.execute(fila.on_conflict_do_update(index_elements=["topic", "particion"], set_=fila.excluded))
        # Antes de confirmar nada: los aparcados tienen que estar a salvo en Kafka. Si no, excepción → el
        # lote se repite (y quizá se aparquen dos veces: mejor eso que perder el mensaje)
        if aparcados and (_productor_dlq().flush(10) or _fallos_dlq):
            raise RuntimeError("No se pudieron guardar los mensajes aparcados")
```

Es código correcto y probado (módulo 85, ejercicio 3). Pero en cuarenta líneas conviven **cuatro cosas**: la API de `confluent_kafka` (`msg.topic()`, `msg.key()`, `msg.timestamp()`), la `Session` de SQLAlchemy y su `begin_nested()`, el *span* de OpenTelemetry y **la política** (lote entero; si hay venenosos, otra vez con *savepoints*; aparcar; progreso; confirmar los aparcados antes del `COMMIT`). La política es lo único que un segundo punto de entrada quiere reutilizar, y no se puede sacar sin llevarse lo demás.

Lo mismo pasa, a menor escala, en `proyeccion.py`: `aplicar()` decide qué significa un mensaje **y** escribe en PostgreSQL, así que todos sus tests (versiones, *tombstones*, *schema* desconocido, *tolerant reader*) necesitan la base de datos. Y en `api.py`: autenticación, dependencias, DTOs, SQL y aritmética de fechas en un archivo de 230 líneas.

> 🔎 **Medido antes de tocar nada**: los 34 tests del servicio tardan 35,0 s; todos necesitan PostgreSQL y 7 de ellos, además, Kafka. Los 27 que no usan Kafka tardan 1,3 s, y ninguno se puede ejecutar sin PostgreSQL. Después (§12 y §14): los 41 de dominio y *use cases* **corren en unas décimas de segundo sin PostgreSQL ni Kafka**.

---

## 2. La misma estructura que el monolito (y la habitual en FastAPI)

En proyectos FastAPI con arquitectura hexagonal es habitual una estructura como esta, por *bounded context*:

```text
<contexto>/
├── domain/
│   ├── bo/              business objects: las entidades
│   ├── enums/
│   ├── exceptions/
│   └── repositories/    interfaces: un command repository y un query service por agregado
├── application/
│   └── <use_case>/      una carpeta por use case: el use case, su interfaz, sus command models de entrada y salida
│                        y una factory que lo monta
└── infrastructure/
    ├── api/
    │   ├── exceptions/  los exception handlers
    │   └── v1/, v2/     routers versionados
    └── database/sql/
        ├── models/      tablas de SQLAlchemy
        └── repositories/
```

Es la misma idea que el módulo 87 eligió para Django, y **el servicio de *Gastos* la sigue tal cual, con los nombres del monolito**. A propósito: quien sabe dónde está algo en `finanzas` sabe dónde está en `estadisticas`, y al revés. Lo que cambia entre los dos son los *adapters*:

![La misma estructura en el monolito y en el microservicio: domain y application iguales; en infrastructure, views/serializers/urls.py frente a routers/schemas/router.py, Django ORM frente a SQLAlchemy, y container.py en los dos](img/89-estructura.svg)

| Estructura habitual en FastAPI | En *Gastos* (Django y FastAPI) | Por qué |
|---|---|---|
| Por *bounded context* | El servicio **es** un *bounded context* (estadísticas): un paquete con `domain`, `application` e `infrastructure`, como cada app de Django | Si un día tuviera dos contextos, cada uno sería un subpaquete con sus tres capas |
| `domain/bo/`, `enums/`, `exceptions/`, `repositories/` | Igual, y además `vo/`, `events/`, `services/`, `read_models/` y `repositories/queries/` | Las mismas carpetas del monolito: aquí hay *value objects* (`Mes`, `Periodo`), eventos (lo que publica Django), un *domain service* (`interpretar`) y *read models* |
| `application/<use_case>/` con interfaz y *command models* | Igual: `i_<x>_use_case.py`, `<x>_use_case.py` y `dtos/` (`…InputDTO`, `…OutputDTO`, de Pydantic) | "DTO" y no "*command model*" ni "*serializer*", para no confundirlo con los *serializers* de DRF ni con los *schemas* de la API |
| Una `*_factory.py` por *use case* | Una función por *use case* en `infrastructure/container.py` | La *factory* necesita los repositorios de SQLAlchemy, y `application` no puede importar `infrastructure` (la regla de las capas) |
| `infrastructure/api/v1/`, `v2/` y `exceptions/` | Igual: `api/v1/{routers,schemas}/` + `router.py` (el `urls.py` de Django), `api/exceptions/`, y `api/app.py` como router principal | Versionar el *router* deja convivir dos contratos; cada versión tiene sus *schemas* |
| `infrastructure/database/sql/{models,repositories}` | `infrastructure/database/{models,repositories}` | Sin el nivel `sql/`: hay una base de datos, como en el monolito |
| Tests, casi todos con base de datos | Tests **en espejo** (`tests/domain`, `tests/application`, `tests/fakes`, `tests/infrastructure`), *contract tests* e import-linter | La ventaja principal de la arquitectura es probar el núcleo sin infraestructura; sin *contract tests*, los *fakes* pueden mentir |

Lo que no tiene equivalente en la estructura habitual, porque no es HTTP ni SQL, va en `infrastructure/` con el nombre de su papel, como en el monolito: **Kafka de entrada** (`consumer/`), **Kafka de salida** (`messaging/`: el *topic* de aparcados y el *consumer group*), los **comandos** (`cli/`), la **métrica** del retraso (`metrics/`), **OpenTelemetry** (`telemetry/`) y el **reloj** (`clock/`).

La tabla de equivalencias pieza a pieza (*views* ↔ *routers*, *serializers* ↔ *schemas*, Django ORM ↔ SQLAlchemy, el *container* con `Depends`…) está en `docs/arquitectura.md`, §12 (la verás entera en §15).

---

## 3. Las decisiones (y sus alternativas)

### 3.1 La estructura

```text
estadisticas/
├── application/
│   ├── obtener_dias_semana_use_case/
│   │   ├── dtos/
│   │   │   ├── dia_semana_output_dto.py
│   │   │   ├── dias_semana_output_dto.py
│   │   │   └── obtener_dias_semana_input_dto.py
│   │   ├── i_obtener_dias_semana_use_case.py
│   │   └── obtener_dias_semana_use_case.py
│   ├── obtener_sin_revisar_use_case/
│   │   ├── dtos/
│   │   │   ├── mes_sin_revisar_output_dto.py
│   │   │   ├── obtener_sin_revisar_input_dto.py
│   │   │   └── sin_revisar_output_dto.py
│   │   ├── i_obtener_sin_revisar_use_case.py
│   │   └── obtener_sin_revisar_use_case.py
│   ├── obtener_tendencia_use_case/
│   │   ├── dtos/
│   │   │   ├── mes_de_tendencia_output_dto.py
│   │   │   ├── obtener_tendencia_input_dto.py
│   │   │   └── tendencia_output_dto.py
│   │   ├── i_obtener_tendencia_use_case.py
│   │   └── obtener_tendencia_use_case.py
│   ├── decorators/
│   │   └── with_transaction.py
│   ├── ports/
│   │   ├── i_aparcados.py
│   │   ├── i_grupo_de_consumidores.py
│   │   ├── i_reloj.py
│   │   ├── i_traza.py
│   │   ├── i_trazas.py
│   │   └── i_unidad_de_trabajo.py
│   ├── procesar_lote_use_case/
│   │   ├── dtos/
│   │   │   └── procesar_lote_input_dto.py
│   │   ├── i_procesar_lote_use_case.py
│   │   └── procesar_lote_use_case.py
│   ├── reconstruir_proyeccion_use_case/
│   │   ├── i_reconstruir_proyeccion_use_case.py
│   │   └── reconstruir_proyeccion_use_case.py
│   └── shared/
│       ├── dtos/
│       │   └── mensaje_input_dto.py
│       └── mes_hasta.py
├── domain/
│   ├── bo/
│   │   ├── membresia.py
│   │   └── movimiento.py
│   ├── enums/
│   │   ├── resultado.py
│   │   └── topic.py
│   ├── events/
│   │   ├── evento.py
│   │   ├── membresia_eliminada_event.py
│   │   ├── membresia_guardada_event.py
│   │   ├── movimiento_eliminado_event.py
│   │   └── movimiento_guardado_event.py
│   ├── exceptions/
│   │   ├── consumidor_activo_exception.py
│   │   ├── esquema_desconocido_exception.py
│   │   ├── evento_invalido_exception.py
│   │   └── mes_mal_formado_exception.py
│   ├── read_models/
│   │   ├── mes_de_tendencia.py
│   │   └── mes_sin_revisar.py
│   ├── repositories/
│   │   ├── queries/
│   │   │   └── periodo_del_hogar_query.py
│   │   ├── i_membresia_command_repository.py
│   │   ├── i_membresia_query_service.py
│   │   ├── i_movimiento_command_repository.py
│   │   ├── i_movimiento_query_service.py
│   │   ├── i_progreso_command_repository.py
│   │   └── i_progreso_query_service.py
│   ├── services/
│   │   ├── interpretacion.py
│   │   └── medias_por_dia.py
│   └── vo/
│       ├── mes.py
│       └── periodo.py
├── infrastructure/
│   ├── api/
│   │   ├── dependencies/
│   │   │   ├── hogar_permitido.py
│   │   │   └── usuario_actual.py
│   │   ├── exceptions/
│   │   │   └── mes_mal_formado_handler.py
│   │   ├── v1/
│   │   │   ├── routers/
│   │   │   │   ├── dias_semana_router.py
│   │   │   │   ├── salud_router.py
│   │   │   │   ├── sin_revisar_router.py
│   │   │   │   └── tendencia_router.py
│   │   │   ├── schemas/
│   │   │   │   ├── dia_semana_schema.py
│   │   │   │   ├── dias_semana_schema.py
│   │   │   │   ├── mes_schema.py
│   │   │   │   ├── mes_sin_revisar_schema.py
│   │   │   │   ├── sin_revisar_schema.py
│   │   │   │   └── tendencia_schema.py
│   │   │   ├── parametros.py
│   │   │   └── router.py
│   │   └── app.py
│   ├── cli/
│   │   └── reconstruir_cli.py
│   ├── clock/
│   │   └── reloj_sistema.py
│   ├── consumer/
│   │   └── consumidor_kafka.py
│   ├── database/
│   │   ├── models/
│   │   │   ├── membresia_model.py
│   │   │   ├── movimiento_model.py
│   │   │   ├── progreso_model.py
│   │   │   └── version_borrada_model.py
│   │   ├── repositories/
│   │   │   ├── membresia_command_repository_sql.py
│   │   │   ├── membresia_query_service_sql.py
│   │   │   ├── movimiento_command_repository_sql.py
│   │   │   ├── movimiento_query_service_sql.py
│   │   │   ├── progreso_command_repository_sql.py
│   │   │   └── progreso_query_service_sql.py
│   │   ├── sql/
│   │   │   ├── repositories/
│   │   │   │   └── i_database_repository_sql.py
│   │   │   ├── base.py
│   │   │   ├── session_context.py
│   │   │   ├── session_manager.py
│   │   │   ├── sqlalchemy_setup.py
│   │   │   └── unidad_de_trabajo_sql.py
│   │   ├── guardado.py
│   │   ├── metadata.py
│   │   └── versiones_borradas.py
│   ├── messaging/
│   │   ├── aparcados_kafka.py
│   │   └── grupo_kafka.py
│   ├── metrics/
│   │   └── retraso_consumidor.py
│   ├── telemetry/
│   │   ├── telemetria.py
│   │   ├── traza_otel.py
│   │   └── trazas_otel.py
│   └── container.py
├── ajustes.py
├── api.py
├── consumidor.py
└── reconstruir.py
```

Las reglas, las del monolito (módulo 87, §3.1): **un archivo por clase**, que se llama como la clase en `snake_case`; estructura y sufijos en inglés (`bo`, `use_case`, `command_repository`, `query_service`, `InputDTO`, `_model`, `_sql`, `i_`) y el dominio en castellano; *imports* absolutos (`from estadisticas.domain.bo.movimiento import Movimiento`) y `__init__.py` vacíos; cada archivo empieza con un comentario con su ruta, salvo los de `tests/`, que empiezan con su *docstring* (en este documento, la ruta va en la primera línea del bloque para que sepas dónde va). No hay carpetas vacías: el servicio no tiene `mappers/` (el *mapping* es un `asdict`, dentro del repositorio).

### 3.2 *Business objects* que son fotos

En finanzas (87), un `Movimiento` es un BO que **cambia** con métodos que validan (`modificar`, `colgar_de`). Aquí no: el servicio no decide nada sobre un movimiento, solo **guarda la última foto** que le manda Django. Cada evento trae la foto entera y su **versión** (el id del evento en el *outbox*); una foto más nueva sustituye a la vieja **entera**. Por eso son `@dataclass(frozen=True, slots=True)`: inmutables, sin métodos de cambio. Lo que tienen de reglas está en cómo se **construyen** desde un evento (`Movimiento.desde_evento`, el *tolerant reader* del 85) y en cuál gana (§3.3).

### 3.3 La regla de las versiones, en el contrato del repositorio

"Solo cambia algo si el evento es más nuevo" es **la** regla de la proyección: es lo que la hace *idempotent* frente a duplicados, *rebalances* y reconstrucciones. Se **declara** en el dominio, en el contrato de `IMovimientoCommandRepository.guardar` / `eliminar`, y cada implementación la **cumple**: la de SQLAlchemy con la sentencia del 85 (`INSERT … ON CONFLICT DO UPDATE … WHERE version < excluded.version … RETURNING`), que además no deja entrar lo que llega tras su borrado (§7.4); el *fake*, comparando versiones en un diccionario. Los *contract tests* (§12) ejecutan los mismos tests contra los dos.

La alternativa "de libro" sería que el *use case* leyera la versión guardada y decidiera. Son dos sentencias, y con dos *consumers* (o un *rebalance* a medias) los dos podrían leer la versión vieja a la vez: una *race condition*. La regla en una sentencia no es un detalle de SQL: es lo que la hace correcta.

### 3.4 Las interfaces (y quién las implementa)

Toda interfaz es una clase `ABC` con `@abstractmethod`, y sus implementaciones **heredan** de ella, como en el monolito (módulo 87, §3.3: el contrato se ve en el árbol y en el IDE, y a una implementación incompleta le falla el constructor).

| Interfaz | Dónde | De verdad | *Fake* | Para qué |
|---|---|---|---|---|
| `IMovimientoCommandRepository`, `IMembresiaCommandRepository`, `IProgresoCommandRepository` | `domain/repositories/` | `…CommandRepositorySQL` | `…CommandRepositoryFake` | Escribir la proyección (la regla de las versiones) |
| `IMovimientoQueryService`, `IMembresiaQueryService`, `IProgresoQueryService` | `domain/repositories/` | `…QueryServiceSQL` | `MovimientoQueryServiceFake` y `ProgresoQueryServiceFake` (devuelven lo que les da el test y apuntan qué se les preguntó: para las reglas del periodo); las sumas, con PostgreSQL, por la API | Leer: agregados por mes y día, "¿es miembro?", el último evento aplicado |
| `IUnidadDeTrabajo` (`async with`, con `savepoint()`) | `application/ports/` | `UnidadDeTrabajoSQL` (`infrastructure/database/sql/`: `session_manager()`, `begin_nested()`) | `UnidadDeTrabajoFake` | La transacción de cada *use case* |
| `IAparcados` | `application/ports/` | `AparcadosKafka` (un `Producer`) | `AparcadosFake` | La *dead letter queue* |
| `ITrazas` (y la `ITraza` que entrega) | `application/ports/` | `TrazasOTel` (OpenTelemetry) | `TrazasFake` | Un *span* por mensaje, hijo del de Django |
| `IGrupoDeConsumidores` | `application/ports/` | `GrupoKafka` (`AdminClient`) | `GrupoDeConsumidoresFake` | Olvidar los *offsets* para reconstruir |
| `IReloj` | `application/ports/` | `RelojSistema` (en la zona del proyecto, `ajustes().zona_horaria`: el contenedor va en UTC) | `RelojFake` | Qué día es hoy (el mes en curso, `hasta` por defecto) |
| `I<Verbo><X>UseCase` (cinco) | `application/<x>_use_case/` | `<Verbo><X>UseCase` | — | Lo que piden los *adapters* de entrada y devuelve el *container* |

Los repositorios y los *query services* van en `domain` porque hablan del dominio (BOs, *read models*, *queries*); los *ports*, en `application`, porque son de la orquestación, como `IUnidadDeTrabajo` en `core/application/ports/` del monolito (aquí, con el mismo nombre y asíncrona). El reloj es un *port* y no `date.today()` por lo mismo que en el 87: un test fija el día sin parchear nada.

### 3.5 Pydantic: DTOs en `application`, *schemas* en la API

En el monolito, los DTOs son *dataclasses* y el contrato de la API son los *serializers* de DRF. En FastAPI, el contrato de la API es **Pydantic** (`response_model` → esquema OpenAPI), y Pydantic se usa también para los DTOs:

- **Los DTOs** (`application/<x>_use_case/dtos/`, `application/shared/dtos/`) son modelos de Pydantic con `ConfigDict(frozen=True)`: inmutables, como las *dataclasses* `frozen` del monolito, y con la validación de tipos que Pydantic da gratis en la frontera del *use case*. Se llaman con sufijo (`ObtenerTendenciaInputDTO`, `TendenciaOutputDTO`, `MensajeInputDTO`).
- **Los *schemas*** (`infrastructure/api/v1/schemas/`) son el contrato HTTP. Su nombre de clase **es** el nombre del esquema en OpenAPI (`components/schemas/Tendencia`), así que no lleva sufijo, como el modelo de Django conserva el suyo: el sufijo va en el archivo (`tendencia_schema.py`). **Sin *docstrings***: irían al esquema como `description`.
- **El *router* traduce** el OutputDTO al *schema* con `Tendencia.model_validate(dto, from_attributes=True)`: los mismos campos, sin lógica. Es el papel del *presenter* del monolito.
- **`domain` no puede importar Pydantic** (un contrato de import-linter lo prohíbe): BOs, *value objects*, eventos y *read models* son *dataclasses* puras.

¿Por qué dos clases casi iguales (`TendenciaOutputDTO` y `Tendencia`)? Porque cambian por motivos distintos: el DTO, cuando cambia lo que el *use case* sabe; el *schema*, cuando cambia el contrato con Angular. La v2 del ejercicio 2 lo enseña: otra forma de respuesta (`TendenciaConTasa`) con el **mismo** *use case* y el mismo DTO, y la v1 sin tocar.

### 3.6 El *composition root*, con `Depends`

`infrastructure/container.py` es el del monolito (una función por *use case*, sin sufijo, con la interfaz como tipo de retorno), con una diferencia que viene de FastAPI: las funciones que usa la API **declaran sus propias dependencias**.

```python
# estadisticas/estadisticas/infrastructure/container.py (extracto)
def obtener_tendencia(r: Reloj) -> IObtenerTendenciaUseCase:
    movimientos, progreso = MovimientoQueryServiceSQL(), ProgresoQueryServiceSQL()
    return ObtenerTendenciaUseCase(
        uow=UnidadDeTrabajoSQL(movimientos, progreso), movimientos=movimientos, progreso=progreso, reloj=r
    )
```

`Reloj` es `Annotated[IReloj, Depends(reloj)]`. El *router* pide `Depends(container.obtener_tendencia)` y FastAPI resuelve el resto: crea el reloj y monta el *use case* con su unidad de trabajo, que recibe **la lista de sus repositorios**. No hay una sesión por petición: la transacción es del *use case* (§3.7). Fuera de FastAPI, nada cambia: el *consumer* llama a `container.procesar_lote()` y el comando a `container.reconstruir_proyeccion()`.

Así, las tres entradas (la API, el *consumer* y el comando de reconstruir; con el ejercicio 1, cuatro) sacan todo del mismo sitio, y los tests cambian piezas con la herramienta de cada mundo: `app.dependency_overrides[container.reloj]` en la API, `monkeypatch.setattr(container, "MovimientoCommandRepositorySQL", ...)` en el *consumer*. Nada de `dependency-injector` ni de *singletons*: funciones que se leen de un vistazo.

### 3.7 La transacción: `@with_transaction` sobre el *use case*, con una `AsyncSession`

El servicio es **asíncrono de punta a punta**: los *ports* de base de datos, los *use cases*, los repositorios (con `AsyncSession`) y los *routers* (`async def` con `await`). Es lo que hace que una *query* no pare el *event loop* (módulo 85, §6). Queda una pregunta: **¿quién abre la transacción, y cómo llega la sesión a los repositorios?**

**Qué es atómico lo decide la aplicación; cómo se hace una transacción, la infraestructura.** "Un lote se aplica entero o nada" o "vaciar las tres tablas a la vez" son reglas del *use case*: tienen que leerse en él. Que eso sea un `BEGIN` de PostgreSQL con una `AsyncSession` de un *pool* es un detalle que puede cambiar sin tocar la regla. Por eso hay dos piezas:

- **El *port* `IUnidadDeTrabajo`** (`application/ports/i_unidad_de_trabajo.py`): un *context manager* asíncrono. `async with uow:` abre una transacción **o se une a la que ya esté abierta**, y al salir de la de fuera hace `COMMIT` (o `ROLLBACK` si hubo excepción). Con `savepoint()` para el reintento con cuidado.
- **El *decorator* `@with_transaction`** (`application/decorators/with_transaction.py`): envuelve un método del *use case* en `async with self.uow`. Vive en `application` y solo conoce el *port*: import-linter lo deja (y no dejaría que importara nada de `infrastructure`).

Lo de infraestructura va en `infrastructure/database/sql/`, con una estructura habitual en proyectos FastAPI:

| Archivo | Qué hace |
|---|---|
| `sqlalchemy_setup.py` | Los motores. El asíncrono lo crea `iniciar()` al arrancar el proceso (el *lifespan* de la API, el *consumer*, los comandos), **nunca al importar**; el síncrono queda para Alembic y los tests |
| `session_context.py` | La `ContextVar` `current_session`: la sesión de la transacción en curso **de esta tarea** de asyncio. Dos peticiones a la vez son dos tareas, y nunca comparten sesión |
| `session_manager.py` | `session_manager()`: si hay sesión en la `ContextVar`, la misma (la transacción se junta con la abierta); si no, una nueva con `async with sesiones() as s, s.begin()`, que confirma o deshace al salir |
| `unidad_de_trabajo_sql.py` | `UnidadDeTrabajoSQL`, la que cumple `IUnidadDeTrabajo`: abre con `session_manager()` y le da la sesión a **sus** repositorios con `set_session()` |
| `repositories/i_database_repository_sql.py` | La base de los repositorios SQL: `set_session()` y la propiedad `sesion`, que avisa si se usa fuera de su unidad de trabajo |
| `base.py` | La base declarativa de los modelos |

**Qué repositorios reciben la sesión, lo dice el *composition root***: `UnidadDeTrabajoSQL(movimientos, membresias, progreso)`. Es explícito y tipado (cada uno es un `IDatabaseRepositorySQL`); nada de recorrer los atributos del *use case* buscando cuáles parecen repositorios.

**Dos formas de colocar la transacción, igual de válidas en FastAPI:**

| | `@with_transaction` en el *use case* + *port* (la de aquí) | Envolver el *use case* en `container.py` (o una dependencia con `yield` que abre la sesión de la petición) |
|---|---|---|
| Dónde se ve qué es atómico | En el *use case*: `@with_transaction` sobre el método | En el montaje: hay que ir a `container.py` para saberlo |
| Una transacción por… | Operación: `ProcesarLoteUseCase` abre una por intento (`_aplicar`), y reconstruir solo la abre para vaciar, después de comprobar el grupo | Llamada (o petición) entera, aunque parte del trabajo no toque la base de datos |
| Otros puntos de entrada | Igual: el *consumer* y los comandos llaman al mismo *use case* y obtienen la misma transacción | Cada entrada tiene que acordarse de envolverlo |
| Hexagonal | La aplicación conoce un *port*, no SQLAlchemy | La aplicación no ve nada; el precio es que la regla de negocio ("esto va junto") queda fuera de ella |

**La estructura habitual en proyectos FastAPI, y lo que cambia aquí.** Es muy común encontrar esta misma organización (un `sqlalchemy_setup.py`, una `ContextVar`, un `session_manager()` y un `@with_transaction` en los *use cases*) en versión **síncrona**: `create_engine` y `sessionmaker` al importar el módulo, y *routers* `async def` que llaman a esos *use cases* síncronos. Cada *query* bloquea el *event loop* (es la tercera fila de la tabla del módulo 85, §6). La versión de este servicio mantiene la idea y cambia cuatro cosas:

- **Asíncrona**: `@asynccontextmanager`, `async_sessionmaker`, `AsyncSession` y el *decorator* `async`. Los *routers* esperan con `await` y no bloquean nada.
- **El motor no se crea al importar**: lo crea `iniciar()` al arrancar, y los tests pueden iniciar otro con otra configuración.
- **La sesión se reparte de forma explícita**: la unidad de trabajo conoce la lista de sus repositorios; en lugar de recorrer `dir(instancia)` buscando atributos de un tipo.
- **`expire_on_commit=False`** (sin él, leer un atributo tras el `COMMIT` sería una *query* sin `await`: `MissingGreenlet`), y `pool_pre_ping` (módulo 85, §6).

**Fuera de un *use case*** (comprobar que eres del hogar, el *health check*), el *query service* llega con su propia unidad de trabajo: `container.membresia_query_service()` devuelve un `async with` que abre y cierra la transacción solo para esa consulta (§10.1).

### 3.8 Excepciones con su decisión

| Excepción | Quién la lanza | Qué se hace |
|---|---|---|
| `EsquemaDesconocidoException` | `interpretar()` | El *consumer* **se para** sin confirmar nada (módulo 85, §6 y §10) |
| `EventoInvalidoException(causa)` | `interpretar()` (JSON roto, falta un campo…) y los repositorios (`DataError`, `IntegrityError`) | El *use case* lo **aparca** y sigue. `causa` es el error original: lo que se anota en la cabecera `error` del aparcado, como en el 85 |
| `ConsumidorActivoException` | `GrupoKafka.olvidar()` | `reconstruir` termina con un mensaje, sin tocar la base de datos |
| `MesMalFormadoException` | `Mes.desde_texto()`, dentro de los *use cases* de consulta | El *exception handler* de `api/exceptions/` responde 422 `hasta: formato AAAA-MM`, como siempre |
| Cualquier otra (PostgreSQL caído…) | — | El *consumer* rebobina y reintenta con *backoff* (módulo 85) |

Que el repositorio traduzca `DataError` a `EventoInvalidoException` es lo que permite que el *use case* no sepa de SQLAlchemy y, a la vez, que un importe que no cabe en `Numeric(12, 2)` se aparque en vez de bloquear la partición. Y que `MesMalFormadoException` se traduzca en un *handler* (y no con un `HTTPException` en el *use case*) es lo que deja usar el mismo *use case* desde algo que no sea HTTP.

Los 401 y 404 no son excepciones del dominio: los lanzan las dependencias de autenticación y autorización (`usuario_actual`, `hogar_permitido`), que son de la API, como `HogarDesdeUrlMixin` en el monolito.

### 3.9 Los comandos no cambian

`uvicorn estadisticas.api:app`, `python -m estadisticas.consumidor` y `python -m estadisticas.reconstruir --si` están en el `Dockerfile`, en `compose.prod.yaml`, en `infra/staging-desde-produccion.sh` y en el módulo 85. Cambiarlos para reorganizar el código sería romper a quien opera el servicio. Así que esos tres módulos se quedan en la raíz del paquete, **como puntos de entrada de pocas líneas** que delegan en `infrastructure` (`api/app.py`, `consumer/consumidor_kafka.py`, `cli/reconstruir_cli.py`, que es el *adapter* de línea de comandos, como un *management command* de Django). import-linter los pone en la capa más alta.

### 3.10 Lo que no cambia

- **Las tablas del 85**: `database/models/` son las clases de `bd.py`, un archivo por tabla, con el sufijo `Model` (en SQLAlchemy el nombre de la clase no está en ninguna *migration*); para ellas, `alembic check` no ve diferencias. Lo único que el módulo añade a la base de datos es una tabla, `versiones_borradas`, con su *migration* (§7.4).
- **La API**: mismos *paths*, parámetros, nombres de función (son el `operationId`), *docstrings* (son la descripción) y *schemas* (`Mes`, `Tendencia`… con los mismos nombres). El esquema OpenAPI sale byte a byte igual (§14).
- **El consumo de Kafka**: misma configuración del `Consumer`, *offsets* confirmados después del `COMMIT`, rebobinar con *backoff*, misma cabecera `error` en los aparcados.
- **El retraso del *consumer*** (`retraso.py`, ejercicio 2 del 85) solo cambia de carpeta.

---

## 4. El mapa: antes y después

| Antes (módulo 85) | Después (módulo 89) | Qué cambia |
|---|---|---|
| `bd.py` | `infrastructure/database/models/` (una tabla por archivo) + `metadata.py` + `sql/` (`base.py`, `sqlalchemy_setup.py`) | Las tablas, como `MovimientoModel`…; los motores y las sesiones, aparte. Las tres tablas, sin tocar |
| `proyeccion.py` | `domain/services/interpretacion.py` + `domain/bo/` + `domain/events/` + `database/repositories/*_command_repository_sql.py` | Qué significa un mensaje, sin BD; las sentencias, en los repositorios (las mismas) |
| `consumidor.py` | `infrastructure/consumer/consumidor_kafka.py` (el bucle) + `application/procesar_lote_use_case/` + `messaging/aparcados_kafka.py` + `telemetry/trazas_otel.py` | El bucle solo traduce, llama y confirma *offsets*; la política, en el *use case* |
| `api.py` | `infrastructure/api/` (`app.py`, `dependencies/`, `exceptions/`, `v1/{routers,schemas}/`) + `application/obtener_*_use_case/` + `database/repositories/*_query_service_sql.py` + `domain/vo/` | Los *routers* traducen; el periodo, en los *use cases* y el dominio; el SQL, en *query services* |
| `reconstruir.py` | `application/reconstruir_proyeccion_use_case/` + `messaging/grupo_kafka.py` + `cli/reconstruir_cli.py` | El orden ("primero el grupo") es del *use case* |
| `retraso.py`, `telemetria.py` | `infrastructure/metrics/retraso_consumidor.py`, `infrastructure/telemetry/telemetria.py` | Solo de sitio (y `TrazasOTel`, nuevo) |
| `api.py`, `consumidor.py`, `reconstruir.py` (como comandos) | Los mismos, de pocas líneas | Puntos de entrada estables |
| — | `domain/{vo,enums,exceptions,read_models,repositories}/`, `application/ports/`, `application/shared/`, `infrastructure/container.py`, `clock/` | Nuevos |
| — | `database/versiones_borradas.py` + `models/version_borrada_model.py` + `migraciones/versions/0003_versiones_borradas.py` | Nuevos: un borrado recuerda su versión (§7.4) |

---

## 5. El dominio

Python puro. Nada de fuera de la biblioteca estándar (ni siquiera Pydantic): por eso sus tests corren sin instalar nada más. Las mismas carpetas que el dominio de una app de Django.

### 5.1 Los *business objects*: fotos con versión

```python
# estadisticas/domain/bo/movimiento.py — lo que el servicio sabe de un movimiento de Gastos (módulos 85 y 89)
#
# No es un business object que cambie poco a poco, como los de finanzas (módulo 87): es una FOTO. Cada evento trae
# la foto completa y una versión (el id del evento en el outbox de Django, que crece con cada cambio); una foto más
# nueva sustituye a la vieja entera. Por eso es inmutable (`frozen`): nadie modifica una foto, se cambia por otra.
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Movimiento:
    id: int  # el id de Django
    hogar_id: int
    cuenta_id: int
    fecha: date
    importe: Decimal  # negativo: gasto; positivo: ingreso
    categoria_id: int | None
    comercio_id: int | None
    origen: str
    revisado: bool
    version: int

    @classmethod
    def desde_evento(cls, pk: int, datos: dict, version: int) -> "Movimiento":
        """Lector tolerante (tolerant reader): coge los campos que usa e ignora el resto. Si falta uno o no tiene
        la forma esperada, KeyError, ValueError… (interpretacion.py los convierte en EventoInvalidoException)."""
        return cls(
            id=pk,
            hogar_id=datos["hogar_id"],
            cuenta_id=datos["cuenta_id"],
            fecha=date.fromisoformat(datos["fecha"]),
            importe=Decimal(datos["importe"]),
            categoria_id=datos["categoria_id"],
            comercio_id=datos["comercio_id"],
            origen=datos["origen"],
            revisado=datos.get("revisado", True),  # .get: los mensajes antiguos sin el campo siguen valiendo
            version=version,
        )
```

```python
# estadisticas/domain/bo/membresia.py — quién es miembro de qué hogar (módulos 85 y 89)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Membresia:
    """Quién es miembro de qué hogar: para decidir quién puede ver qué, sin preguntar a Django."""

    hogar_id: int
    usuario_id: int
    rol: str
    version: int
```

- **`desde_evento` es el *tolerant reader* del 85**, línea a línea: coge los campos que usa, ignora el resto, y `revisado` por defecto `True` (los mensajes anteriores al ejercicio 4 del 85 no lo traen).
- **No valida tipos** (no hace `int(datos["hogar_id"])`): el 85 tampoco, y PostgreSQL rechaza lo que no encaja con un `DataError`, que el repositorio convierte en `EventoInvalidoException` (§7.4). Se conserva el comportamiento exacto.
- **`slots=True`**: menos memoria por objeto y error si alguien escribe un atributo que no existe. Con `frozen=True`, además, nadie modifica una foto.

### 5.2 Los *value objects*: meses y periodos

```python
# estadisticas/domain/vo/mes.py — value object (módulo 89)
import re
from dataclasses import dataclass
from datetime import MAXYEAR, MINYEAR, date

from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException

AAAA_MM = re.compile(r"([0-9]{4})-([0-9]{2})")  # [0-9], no \d (que acepta "２０２６"); "2026-1" no vale


@dataclass(frozen=True, order=True, slots=True)
class Mes:
    """Un mes del calendario (value object): igual por valor, ordenable, y suma y resta meses."""

    anio: int
    numero: int

    def __post_init__(self):
        if not 1 <= self.numero <= 12:
            raise MesMalFormadoException(f"Mes {self.numero} fuera de 1-12")
        if not MINYEAR <= self.anio <= MAXYEAR:  # los de date: más allá, primer_dia sería un ValueError (un 500)
            raise MesMalFormadoException(f"Año {self.anio} fuera de {MINYEAR}-{MAXYEAR}")

    @classmethod
    def de(cls, fecha: date) -> "Mes":
        return cls(fecha.year, fecha.month)

    @classmethod
    def desde_texto(cls, texto: str) -> "Mes":
        """Del texto "2026-10" a Mes(2026, 10)."""
        if (partes := AAAA_MM.fullmatch(texto)) is None:
            raise MesMalFormadoException(f"{texto!r} no es un mes AAAA-MM")
        return cls(int(partes[1]), int(partes[2]))  # el mes y el año, comprobados en __post_init__

    def mas(self, meses: int) -> "Mes":
        """Este mes más (o menos, si es negativo) `meses` meses."""
        total = self.anio * 12 + self.numero - 1 + meses
        return Mes(total // 12, total % 12 + 1)

    @property
    def primer_dia(self) -> date:
        return date(self.anio, self.numero, 1)

    def __str__(self) -> str:
        return f"{self.primer_dia:%Y-%m}"
```

```python
# estadisticas/domain/vo/periodo.py — value object (módulo 89)
#
# La aritmética de fechas de las estadísticas, en Python puro: qué meses entran en "los últimos 12", hasta qué día
# cuenta el mes en curso, cuántos martes tiene un periodo. Se prueba sin base de datos.
from dataclasses import dataclass
from datetime import date, timedelta

from estadisticas.domain.vo.mes import Mes


@dataclass(frozen=True, slots=True)
class Periodo:
    """Los días [desde, antes_de): lo que entra en una consulta (el último día NO entra, como en SQL)."""

    desde: date
    antes_de: date

    @classmethod
    def de_meses(cls, ultimo: Mes, meses: int) -> "Periodo":
        """Los `meses` meses que terminan en `ultimo`, incluido."""
        return cls(ultimo.mas(1 - meses).primer_dia, ultimo.mas(1).primer_dia)

    @classmethod
    def de_meses_hasta_hoy(cls, ultimo: Mes, meses: int, hoy: date) -> "Periodo":
        """Como `de_meses`, pero sin pasar de hoy: un mes futuro cuenta como el actual (si no, el periodo empezaría
        después de terminar), y del mes en curso solo los días que ya han llegado."""
        completo = cls.de_meses(min(ultimo, Mes.de(hoy)), meses)
        return cls(completo.desde, min(completo.antes_de, hoy + timedelta(days=1)))

    @property
    def hasta(self) -> date:
        """El último día que entra."""
        return self.antes_de - timedelta(days=1)

    def meses(self) -> list[Mes]:
        """Todos los meses del periodo, en orden: también los que no tengan movimientos (para el gráfico)."""
        resultado, mes = [], Mes.de(self.desde)
        while mes.primer_dia < self.antes_de:
            resultado.append(mes)
            mes = mes.mas(1)
        return resultado

    def dias_de_la_semana(self) -> dict[int, int]:
        """{1: cuántos lunes tiene el periodo, …, 7: cuántos domingos}."""
        dias = (self.antes_de - self.desde).days
        primero = self.desde.isoweekday()
        return {d: dias // 7 + (1 if (d - primero) % 7 < dias % 7 else 0) for d in range(1, 8)}
```

- **`Mes`** sustituye a las funciones `_mes()` y `_restar_meses()` del `api.py` del 85. Como *value object* (`frozen`, `order`) se compara, se ordena y sirve de clave de un diccionario: `por_mes.get(m, …)` en los *query services*.
- **`Periodo` es semiabierto** (`[desde, antes_de)`), igual que las consultas SQL (`fecha >= desde AND fecha < antes_de`). `hasta` es el último día incluido, el que devuelve la API.
- **`de_meses_hasta_hoy`** recoge las dos reglas del 85: el mes en curso, solo hasta hoy (si no, los días que aún no han llegado bajarían la media), y un `hasta` de un mes futuro cuenta como el actual (si no, el periodo empezaría después de terminar). Recibe `hoy` en vez de llamar a `date.today()`: se prueba con cualquier fecha.
- **`dias_de_la_semana`** es la fórmula del 85 para contar cuántos lunes, martes… tiene un periodo, sin recorrerlo día a día. Con el caso del test (§12.1): septiembre de 2026 tiene 30 días y empieza en martes (`primero = 2`). `30 // 7 = 4` semanas completas: cuatro de cada día. Sobran `30 % 7 = 2` días, que son los dos primeros del ciclo, martes y miércoles: esos tienen 5. `(d - primero) % 7` es la posición de cada día contando desde el primero del periodo; si es menor que el resto, le toca uno más.

### 5.3 Los valores cerrados

```python
# estadisticas/domain/enums/topic.py (módulo 89)
from enum import StrEnum


class Topic(StrEnum):
    """Qué cuenta cada topic de Kafka. Los nombres reales ("gastos.movimientos"…) son configuración: el dominio
    no los conoce, y en los tests se usan topics de usar y tirar."""

    MOVIMIENTOS = "movimientos"
    MEMBRESIAS = "membresias"
```

```python
# estadisticas/domain/enums/resultado.py (módulo 89)
from enum import StrEnum


class Resultado(StrEnum):
    """Qué ha pasado con un mensaje: lo que se anota en su span y lo que comprueban los tests."""

    GUARDADO = "guardado"
    BORRADO = "borrado"
    IGNORADO = "ignorado"  # una versión vieja, un duplicado o un topic que no es de este servicio
    APARCADO = "aparcado"  # nunca se podrá aplicar: va al topic de aparcados (dead letter queue)
```

- **`Topic`** es el *topic* **lógico**: qué cuenta. El nombre real (`gastos.movimientos`, o `test.movimientos.1a2b3c4d` en los tests) es configuración, y el *composition root* hace la traducción (§11).
- **`Resultado`** es un `StrEnum`: sigue siendo un `str` (el atributo del *span* es el texto de siempre) y el *type checker* conoce los cuatro valores.

### 5.4 Las excepciones

```python
# estadisticas/domain/exceptions/esquema_desconocido_exception.py (módulos 85 y 89)
#
# Cada excepción del servicio lleva su decisión: parar, aparcar o devolver un 422.


class EsquemaDesconocidoException(Exception):
    """Un mensaje con un formato que este servicio todavía no entiende (módulo 85, §6 y §10).

    El consumidor se PARA en vez de saltárselo: se actualiza el servicio y, al volver, sigue por ese mensaje.
    """
```

```python
# estadisticas/domain/exceptions/evento_invalido_exception.py (módulos 85 y 89)


class EventoInvalidoException(Exception):
    """Un evento que NUNCA se va a poder aplicar: JSON roto, falta un campo, un importe "abc", un número que no
    cabe en la columna… Se aparca y se sigue. Guarda el error original (`causa`): es lo que se anota al aparcarlo.
    """

    def __init__(self, causa: Exception):
        super().__init__(repr(causa))
        self.causa = causa
```

```python
# estadisticas/domain/exceptions/consumidor_activo_exception.py (módulos 85 y 89)


class ConsumidorActivoException(Exception):
    """No se puede reconstruir la proyección con un consumidor conectado al grupo."""
```

```python
# estadisticas/domain/exceptions/mes_mal_formado_exception.py (módulo 89)


class MesMalFormadoException(ValueError):
    """Un mes que no tiene la forma AAAA-MM. La API responde 422 (infrastructure/api/exceptions)."""
```

- **`EventoInvalidoException` guarda la `causa`.** El 85 aparcaba con `repr(error)` del error original (`JSONDecodeError(...)`, `KeyError('hogar_id')`, `DataError(...)`), y los tests de Kafka comprueban esa cabecera. El dominio envuelve el error para que el *use case* sepa **qué hacer** (aparcar) sin conocer los tipos de Python o de SQLAlchemy, y conserva el original para decir **qué pasó**.
- **`MesMalFormadoException` hereda de `ValueError`**: quien no la conozca puede seguir capturando `ValueError`.
- **`Mes` valida el texto y el año**: `desde_texto` exige `[0-9]{4}-[0-9]{2}` (`strptime` acepta `2026-1`; `[0-9]` y no `\d`, que acepta cifras de otros alfabetos), y `__post_init__` el rango de `date`. Sin eso, un mes que `date` no puede representar (`9999-12` más uno, en `Mes.mas(1).primer_dia`) saldría como `ValueError: year 10000 is out of range`: un 500. Con la validación es un 422, como cualquier otro mes mal escrito. El `_mes()` del 85 usa `strptime`, así que `?hasta=2026-1` y `?hasta=9999-12` responden distinto (§14).
- Sin una base común como la `DominioException` del monolito: aquí nadie captura "cualquier excepción del dominio"; cada una tiene su propio tratamiento (§3.8).

### 5.5 Los eventos: lo que publica Gastos

```python
# estadisticas/domain/events/movimiento_guardado_event.py — Gastos ha creado o cambiado un movimiento (módulo 89)
from dataclasses import dataclass

from estadisticas.domain.bo.movimiento import Movimiento


@dataclass(frozen=True, slots=True)
class MovimientoGuardadoEvent:
    movimiento: Movimiento
```

```python
# estadisticas/domain/events/movimiento_eliminado_event.py — un tombstone del topic de movimientos (módulo 89)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MovimientoEliminadoEvent:
    id: int
    version: int
```

```python
# estadisticas/domain/events/membresia_guardada_event.py — alguien entra en un hogar o cambia de rol (módulo 89)
from dataclasses import dataclass

from estadisticas.domain.bo.membresia import Membresia


@dataclass(frozen=True, slots=True)
class MembresiaGuardadaEvent:
    membresia: Membresia
```

```python
# estadisticas/domain/events/membresia_eliminada_event.py — un tombstone del topic de membresías (módulo 89)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MembresiaEliminadaEvent:
    hogar_id: int
    usuario_id: int
    version: int
```

```python
# estadisticas/domain/events/evento.py — cualquiera de los cuatro eventos que publica Gastos (módulo 89)
#
# Un alias de tipo (una unión), no una clase: el use case los distingue con `match` (PEP 634).
from estadisticas.domain.events.membresia_eliminada_event import MembresiaEliminadaEvent
from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardadaEvent
from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent

Evento = MovimientoGuardadoEvent | MovimientoEliminadoEvent | MembresiaGuardadaEvent | MembresiaEliminadaEvent
```

Son los eventos de dominio **de Gastos**, vistos desde este servicio: en pasado, `frozen`, con el sufijo `Event` del monolito. Un *tombstone* (`valor is None`) es un `…EliminadoEvent`. El contrato del otro lado (qué viaja, la clave, los *tombstones*) está en el productor: `eventos/domain/services/mensajes.py` y `eventos/domain/vo/mensaje.py` del monolito (módulo 88).

### 5.6 Los *domain services*: qué significa un mensaje, y las medias

```python
# estadisticas/domain/services/interpretacion.py — qué significa cada mensaje que publica Gastos (módulos 85 y 89)
#
# De bytes y cabeceras a un evento del dominio. Las reglas del formato (módulo 85, §3): la cabecera "esquema" dice
# qué formato trae (este servicio entiende el "1"); la cabecera "version" es el id del evento en el outbox de
# Django; un valor vacío (tombstone) es un borrado; la clave es el id del movimiento, o "hogar:usuario" en las
# membresías.
import json

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.bo.movimiento import Movimiento
from estadisticas.domain.enums.topic import Topic
from estadisticas.domain.events.evento import Evento
from estadisticas.domain.events.membresia_eliminada_event import MembresiaEliminadaEvent
from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardadaEvent
from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
from estadisticas.domain.exceptions.esquema_desconocido_exception import EsquemaDesconocidoException
from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException

ESQUEMAS = {"1"}  # versiones del formato que este servicio entiende
# La cabecera que pone el adapter de entrada a un mensaje con la clave o una cabecera que no son UTF-8: mal formado
ILEGIBLE = "x-ilegible"
# Lo que lanza Python al leer un mensaje mal formado: JSON roto (ValueError), falta un campo (KeyError), un
# importe "abc" (decimal.InvalidOperation, un ArithmeticError), un null donde va un texto (TypeError)…
ERRORES_DE_FORMATO = (ValueError, KeyError, TypeError, ArithmeticError)


def interpretar(topic: Topic | None, clave: str, valor: bytes | None, cabeceras: dict[str, str]) -> Evento | None:
    """El evento que trae un mensaje, o None si el topic no es de este servicio.

    EsquemaDesconocidoException si el formato es de una versión que aún no se entiende; EventoInvalidoException
    si el mensaje está mal formado (no se podrá aplicar nunca).
    """
    if cabeceras.get(ILEGIBLE):  # antes que el esquema: una cabecera ilegible no es un formato nuevo
        raise EventoInvalidoException(ValueError(f"{topic} {clave!r}: la clave o una cabecera no son UTF-8"))
    if cabeceras.get("esquema") not in ESQUEMAS:
        raise EsquemaDesconocidoException(f"{topic} {clave}: esquema {cabeceras.get('esquema')!r}")
    try:
        version = int(cabeceras["version"])
        datos = None if valor is None else json.loads(valor)
        if topic is Topic.MOVIMIENTOS:
            pk = int(clave)
            if datos is None:
                return MovimientoEliminadoEvent(pk, version)
            return MovimientoGuardadoEvent(Movimiento.desde_evento(pk, datos, version))
        if topic is Topic.MEMBRESIAS:
            hogar_id, usuario_id = (int(x) for x in clave.split(":"))
            if datos is None:
                return MembresiaEliminadaEvent(hogar_id, usuario_id, version)
            return MembresiaGuardadaEvent(Membresia(hogar_id, usuario_id, datos["rol"], version))
        return None
    except ERRORES_DE_FORMATO as e:
        raise EventoInvalidoException(e) from e
```

- **El orden**: primero, lo ilegible (una clave o una cabecera que no son UTF-8, que el *adapter* de Kafka marca con la cabecera `x-ilegible`: §8.1); después el *schema* (si no se entiende, se para, aunque el resto esté mal), la versión y el JSON, y por último el *topic*. Es el orden del 85 con lo ilegible delante, porque una cabecera ilegible no es un formato nuevo y no debe parar el *consumer*. Un mensaje de un *topic* ajeno con un JSON roto se aparca, como en el 85.
- **`ILEGIBLE` está en el dominio** porque es parte del formato que `interpretar()` entiende; el *adapter* de entrada la importa de aquí (la dependencia va hacia dentro).
- **`ERRORES_DE_FORMATO`** son los cuatro de la lista `VENENOSOS` del 85 que vienen de Python; los dos de SQLAlchemy (`DataError`, `IntegrityError`) los traduce el repositorio.
- **Una función y no un método**: interpretar no es de un BO (decide **cuál** construir), así que es un *domain service*, como `normalizacion.py` en finanzas.

```python
# estadisticas/domain/services/medias_por_dia.py — el gasto medio de cada día de la semana (módulos 85 y 89)
from decimal import Decimal

from estadisticas.domain.vo.periodo import Periodo

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")  # isoweekday() - 1


def gasto_medio_por_dia(totales: dict[int, Decimal], periodo: Periodo) -> list[tuple[int, str, Decimal]]:
    """[(1, "lunes", media), …]: el gasto de cada día de la semana ÷ cuántos de ese día tiene el periodo."""
    cuantos = periodo.dias_de_la_semana()
    # Un periodo de menos de 7 días (?meses=1 los primeros días del mes) no tiene algún día: su media es 0, no un 0/0
    return [
        (
            d,
            DIAS[d - 1],
            (Decimal(totales.get(d, 0)) / cuantos[d]).quantize(Decimal("0.01")) if cuantos[d] else Decimal("0.00"),
        )
        for d in range(1, 8)
    ]
```

El gasto medio de cada día de la semana: PostgreSQL da los totales; la división por "cuántos martes tiene el periodo" es aritmética del dominio.

### 5.7 Los *read models* y la *query*

```python
# estadisticas/domain/read_models/mes_de_tendencia.py — un mes de la tendencia, tal como se lee (módulo 89)
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class MesDeTendencia:
    mes: str  # "2026-10"
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal
```

```python
# estadisticas/domain/read_models/mes_sin_revisar.py — lo que queda por revisar en un mes (módulo 89)
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class MesSinRevisar:
    mes: str
    movimientos: int
    gastos: Decimal
```

```python
# estadisticas/domain/repositories/queries/periodo_del_hogar_query.py — qué se pide: un hogar y unos días (módulo 89)
from dataclasses import dataclass

from estadisticas.domain.vo.periodo import Periodo


@dataclass(frozen=True, slots=True)
class PeriodoDelHogarQuery:
    hogar_id: int
    periodo: Periodo
```

Lo que devuelven los *query services* (*read models*, *dataclasses* planas) y lo que reciben (la *query*, con un `Periodo` del dominio). Como en el monolito (módulo 87, §3.9): la interfaz de lectura está en el dominio, y el dominio no puede devolver un DTO de `application`.

### 5.8 Las interfaces de los repositorios

```python
# estadisticas/domain/repositories/i_movimiento_command_repository.py — el lado de ESCRITURA (CQRS, módulo 89)
#
# Lo que la proyección necesita para ESCRIBIR, sin decir cómo. Dos implementaciones: SQLAlchemy
# (infrastructure/database/repositories) y la de memoria (tests/fakes).
#
# LA REGLA de la proyección vive en el contrato de `guardar` y `eliminar`: solo cambia algo si el evento es MÁS
# NUEVO que lo guardado. Así da igual recibir un mensaje dos veces o releer el topic entero (idempotencia). Cada
# implementación la cumple a su manera, y los contract tests comprueban que las dos igual: la de SQLAlchemy, en
# UNA sentencia (sin "leer y luego escribir", que con dos consumidores sería una race condition).
from abc import ABC, abstractmethod

from estadisticas.domain.bo.movimiento import Movimiento


class IMovimientoCommandRepository(ABC):
    @abstractmethod
    async def guardar(self, movimiento: Movimiento) -> bool:
        """Lo guarda si no existe o si su versión es más nueva que la guardada. True si lo ha guardado.
        EventoInvalidoException si la base de datos no lo puede guardar (un importe que no cabe…)."""

    @abstractmethod
    async def eliminar(self, movimiento_id: int, version: int) -> bool:
        """Lo borra si la versión guardada es más vieja que `version`, y recuerda que se borró en esa versión: un
        guardar() anterior que llegue después no lo resucita. True si lo ha borrado."""

    @abstractmethod
    async def vaciar(self) -> None: ...
```

```python
# estadisticas/domain/repositories/i_membresia_command_repository.py — el lado de ESCRITURA (CQRS, módulo 89)
#
# La misma regla que los movimientos: solo gana una versión más nueva.
from abc import ABC, abstractmethod

from estadisticas.domain.bo.membresia import Membresia


class IMembresiaCommandRepository(ABC):
    @abstractmethod
    async def guardar(self, membresia: Membresia) -> bool: ...

    @abstractmethod
    async def eliminar(self, hogar_id: int, usuario_id: int, version: int) -> bool: ...

    @abstractmethod
    async def vaciar(self) -> None: ...
```

```python
# estadisticas/domain/repositories/i_progreso_command_repository.py — el lado de ESCRITURA (CQRS, módulo 89)
from abc import ABC, abstractmethod
from datetime import datetime


class IProgresoCommandRepository(ABC):
    """Hasta dónde ha llegado la proyección en cada partición (para decir "datos de hace X segundos")."""

    @abstractmethod
    async def guardar(self, topic: str, particion: int, offset: int, marca: datetime) -> None: ...

    @abstractmethod
    async def vaciar(self) -> None: ...
```

- **La regla de las versiones es el contrato** (§3.3). El *docstring* de `guardar` y `eliminar` es lo que los *contract tests* comprueban.
- **Devuelven `bool`**: si han cambiado algo. Es lo que el *use case* traduce a `GUARDADO`/`BORRADO` o `IGNORADO` (el resultado que va al *span*).
- **`vaciar()`**: para reconstruir. En SQLAlchemy es un `TRUNCATE` por tabla, dentro de la transacción del *use case*.

```python
# estadisticas/domain/repositories/i_movimiento_query_service.py — el lado de LECTURA (CQRS, módulo 89)
#
# Las agregaciones de las estadísticas. Devuelve read models del dominio (domain/read_models), no DTOs: el dominio
# no puede importar application. Cada use case de consulta los traduce a su OutputDTO.
from abc import ABC, abstractmethod
from decimal import Decimal

from estadisticas.domain.read_models.mes_de_tendencia import MesDeTendencia
from estadisticas.domain.read_models.mes_sin_revisar import MesSinRevisar
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery


class IMovimientoQueryService(ABC):
    @abstractmethod
    async def tendencia(self, query: PeriodoDelHogarQuery) -> list[MesDeTendencia]:
        """Gastos, ingresos y ahorro de cada mes del periodo, también de los que no tienen movimientos."""

    @abstractmethod
    async def gasto_por_dia_de_la_semana(self, query: PeriodoDelHogarQuery) -> dict[int, Decimal]:
        """{1: lo gastado en lunes, …}: solo los días con gastos."""

    @abstractmethod
    async def sin_revisar(self, query: PeriodoDelHogarQuery) -> list[MesSinRevisar]:
        """Cuántos movimientos sin revisar (y cuánto gasto) hay en cada mes del periodo."""
```

```python
# estadisticas/domain/repositories/i_membresia_query_service.py — el lado de LECTURA (CQRS, módulo 89)
from abc import ABC, abstractmethod


class IMembresiaQueryService(ABC):
    @abstractmethod
    async def es_miembro(self, hogar_id: int, usuario_id: int) -> bool: ...
```

```python
# estadisticas/domain/repositories/i_progreso_query_service.py — el lado de LECTURA (CQRS, módulo 89)
from abc import ABC, abstractmethod
from datetime import datetime


class IProgresoQueryService(ABC):
    @abstractmethod
    async def ultimo_evento(self) -> datetime | None:
        """Cuándo se publicó el último cambio que ya está aplicado (None si no hay ninguno)."""
```

El lado de lectura: `IMovimientoQueryService` agrega para los tres *endpoints*; `IMembresiaQueryService` responde "¿es miembro?" (el permiso por hogar, §10.1); `IProgresoQueryService`, cuándo se publicó el último cambio aplicado ("datos de hace X segundos").

---

## 6. La aplicación: los *use cases*

### 6.1 La entrada de `ProcesarLoteUseCase`: un mensaje sin Kafka

```python
# estadisticas/application/shared/dtos/mensaje_input_dto.py — un mensaje de Kafka, SIN Kafka (módulo 89)
#
# Lo reciben ProcesarLoteUseCase y los ports de aparcados y trazas. Los adapters de entrada de Kafka
# (infrastructure/consumer/) convierten cada `confluent_kafka.Message` en uno de estos; los tests los construyen a
# mano. Así los use cases no dependen de la librería de Kafka.
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MensajeInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    topic: str
    particion: int
    offset: int
    clave: str
    valor: bytes | None  # None: tombstone (un borrado)
    marca: datetime  # cuándo se publicó (el timestamp del mensaje)
    cabeceras: dict[str, str] = {}
```

```python
# estadisticas/application/procesar_lote_use_case/dtos/procesar_lote_input_dto.py — lo que llega en un lote
# (módulo 89)
from pydantic import BaseModel, ConfigDict

from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO


class ProcesarLoteInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    mensajes: list[MensajeInputDTO]
```

- El *adapter* de Kafka construye un `MensajeInputDTO` por cada `confluent_kafka.Message` (§8.1); los tests, a mano. En el 85, el test de trazas necesitaba una clase `MensajeFalso` que imitaba los métodos de `confluent_kafka.Message` (`topic()`, `headers()`, `timestamp()`…): era la señal de que el núcleo dependía de la librería.
- **En `application/shared/dtos/`** y no en el paquete del *use case*: también lo reciben dos *ports* (`IAparcados.aparcar`, `ITrazas.procesando`), y un *port* no debe depender del paquete de un *use case* concreto: lo que comparten varios va en `shared/`.
- **Pydantic con `frozen=True`**: un `MensajeInputDTO` que ya es una instancia no se vuelve a validar al meterlo en la lista de `ProcesarLoteInputDTO` (Pydantic no revalida instancias por defecto), así que un lote de 500 no paga dos veces.

### 6.2 Los *ports* de la orquestación

```python
# estadisticas/application/ports/i_unidad_de_trabajo.py — la transacción del use case (módulo 89)
#
# Qué operaciones van juntas lo decide la aplicación; cómo se hace una transacción (SQLAlchemy, una ContextVar, un
# pool) es de infraestructura (infrastructure/database/sql/unidad_de_trabajo_sql.py).
from abc import ABC, abstractmethod
from contextlib import AbstractAsyncContextManager


class IUnidadDeTrabajo(ABC):
    """`async with uow:` todo lo de dentro se confirma junto o no se confirma. Si ya hay una transacción abierta (una
    unidad de trabajo dentro de otra), se une a ella: la confirma la de fuera."""

    @abstractmethod
    async def __aenter__(self) -> "IUnidadDeTrabajo": ...

    @abstractmethod
    async def __aexit__(self, *excepcion) -> None: ...

    @abstractmethod
    def savepoint(self) -> AbstractAsyncContextManager:
        """Una transacción dentro de la transacción: si falla lo de dentro, se deshace solo eso."""
```

```python
# estadisticas/application/decorators/with_transaction.py — el método de un use case, en una transacción (módulo 89)
#
# En application y sin importar nada de infraestructura: solo usa el port, `self.uow`, que el use case recibe
# en su constructor (lo monta container.py). Leyendo el use case se ve qué operación es atómica.
import functools
from collections.abc import Awaitable, Callable


def with_transaction[**P, R](metodo: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    @functools.wraps(metodo)
    async def en_transaccion(*args: P.args, **kwargs: P.kwargs) -> R:
        async with args[0].uow:  # args[0] es self: el use case
            return await metodo(*args, **kwargs)

    return en_transaccion
```

```python
# estadisticas/application/ports/i_aparcados.py — la dead letter queue (módulos 85 y 89)
from abc import ABC, abstractmethod

from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO


class IAparcados(ABC):
    """Dónde van los mensajes que nunca se podrán aplicar (dead letter queue), con el error y su origen."""

    @abstractmethod
    def aparcar(self, mensaje: MensajeInputDTO, error: Exception) -> None: ...

    @abstractmethod
    def confirmar(self) -> None:
        """Espera a que lo aparcado esté a salvo. Si no lo está, lanza: mejor repetir el lote que perderlo."""
```

```python
# estadisticas/application/ports/i_trazas.py — un span por mensaje (módulos 84, 85 y 89)
from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

from estadisticas.application.ports.i_traza import ITraza
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO


class ITrazas(ABC):
    """Un span por mensaje, hijo del que lo publicó (módulo 84): la traza cruza de Django a este servicio."""

    @abstractmethod
    def procesando(self, mensaje: MensajeInputDTO) -> AbstractContextManager[ITraza]: ...
```

```python
# estadisticas/application/ports/i_traza.py — lo que se anota de un mensaje mientras se procesa (módulo 89)
from abc import ABC, abstractmethod

from estadisticas.domain.enums.resultado import Resultado


class ITraza(ABC):
    @abstractmethod
    def resultado(self, resultado: Resultado) -> None: ...
```

```python
# estadisticas/application/ports/i_grupo_de_consumidores.py — el consumer group, para reconstruir (módulo 89)
from abc import ABC, abstractmethod


class IGrupoDeConsumidores(ABC):
    @abstractmethod
    def olvidar(self) -> None:
        """Olvida hasta dónde ha leído el grupo: el próximo arranque lee los topics desde el principio.
        ConsumidorActivoException si hay alguno conectado."""
```

```python
# estadisticas/application/ports/i_reloj.py — qué día es hoy (módulo 89)
from abc import ABC, abstractmethod
from datetime import date


class IReloj(ABC):
    """La fecha de hoy: la del sistema en producción, una fija en los tests (como IReloj en el monolito)."""

    @abstractmethod
    def hoy(self) -> date: ...
```

- **`IUnidadDeTrabajo`** es un *context manager* **asíncrono** (`__aenter__`/`__aexit__`): abrir una transacción espera a que el *pool* dé una conexión, y confirmarla, a PostgreSQL. Su `savepoint()` lo necesita el reintento "con cuidado" (§6.3): en SQLAlchemy es `begin_nested()`; en el *fake*, una copia del estado que se restaura si algo falla.
- **`@with_transaction`** usa `self.uow`, el *port* que cada *use case* recibe en su constructor. Con `ParamSpec` (`[**P, R]`), el método decorado conserva su firma para el editor y para mypy.
- **`IAparcados.confirmar()`** es el `flush(10)` del 85: si lo aparcado no está a salvo, lanza, y el *use case* no confirma la transacción.
- **`ITrazas.procesando()`** es un *context manager* que entrega una `ITraza` donde anotar el resultado. En producción es el *span* de OpenTelemetry (§9); en los tests, un diccionario `offset → resultado`.
- **`IReloj`** solo tiene `hoy()`: es lo único que el servicio necesita (el del monolito tiene además `ahora()`).

### 6.3 `ProcesarLoteUseCase`

```python
# estadisticas/application/procesar_lote_use_case/i_procesar_lote_use_case.py (módulo 89)
from abc import ABC, abstractmethod

from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dto import ProcesarLoteInputDTO


class IProcesarLoteUseCase(ABC):
    @abstractmethod
    async def ejecutar(self, entrada: ProcesarLoteInputDTO) -> int: ...
```

```python
# estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py — aplicar un lote de mensajes a la
# proyección (módulo 89; la lógica, del módulo 85 y su ejercicio 3)
#
# Un lote, UNA transacción: los cambios y el progreso se confirman juntos. Lo normal es aplicar el lote entero de
# una vez (rápido). Solo si algún mensaje es venenoso se repite mensaje a mensaje, cada uno en un savepoint, para
# aparcar los malos y aplicar los buenos. Medido con 20.000 mensajes en el módulo 85: con savepoint siempre, 34 s;
# así, 21 s (el savepoint por mensaje cuesta un 60 %).
#
# La transacción la marca @with_transaction sobre _aplicar(): cada intento, la suya.
# Ni Kafka, ni SQLAlchemy, ni OpenTelemetry: todo llega por interfaces. Los offsets de Kafka los confirma el adapter
# de entrada DESPUÉS de que este use case haya confirmado su transacción.
import logging
from datetime import datetime

from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.ports.i_aparcados import IAparcados
from estadisticas.application.ports.i_trazas import ITrazas
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dto import ProcesarLoteInputDTO
from estadisticas.application.procesar_lote_use_case.i_procesar_lote_use_case import IProcesarLoteUseCase
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.domain.enums.resultado import Resultado
from estadisticas.domain.enums.topic import Topic
from estadisticas.domain.events.membresia_eliminada_event import MembresiaEliminadaEvent
from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardadaEvent
from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
from estadisticas.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from estadisticas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
from estadisticas.domain.repositories.i_progreso_command_repository import IProgresoCommandRepository
from estadisticas.domain.services.interpretacion import interpretar

logger = logging.getLogger(__name__)


class _HayVenenososException(Exception):
    """Interna: el primer intento ha encontrado un venenoso y hay que repetir el lote con cuidado."""


class ProcesarLoteUseCase(IProcesarLoteUseCase):
    def __init__(
        self,
        *,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoCommandRepository,
        membresias: IMembresiaCommandRepository,
        progreso: IProgresoCommandRepository,
        aparcados: IAparcados,
        trazas: ITrazas,
        topics: dict[str, Topic],  # {"gastos.movimientos": Topic.MOVIMIENTOS, …}: los nombres son configuración
    ):
        self.uow = uow
        self.movimientos = movimientos
        self.membresias = membresias
        self.progreso = progreso
        self.aparcados = aparcados
        self.trazas = trazas
        self.topics = topics

    async def ejecutar(self, entrada: ProcesarLoteInputDTO) -> int:
        """Aplica el lote. Devuelve cuántos mensajes tenía. EsquemaDesconocidoException (y cualquier error que no
        sea del mensaje, como una base de datos caída) sale de aquí sin haber confirmado nada."""
        try:
            await self._aplicar(entrada.mensajes, con_cuidado=False)
        except _HayVenenososException:
            await self._aplicar(entrada.mensajes, con_cuidado=True)  # la transacción anterior se deshizo entera
        return len(entrada.mensajes)

    @with_transaction
    async def _aplicar(self, mensajes: list[MensajeInputDTO], *, con_cuidado: bool) -> None:
        progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
        aparcados = 0
        for m in mensajes:
            with self.trazas.procesando(m) as traza:
                if not con_cuidado:
                    try:
                        resultado = await self._aplicar_uno(m)
                    except EventoInvalidoException as e:
                        raise _HayVenenososException from e  # deshace el lote y se repite con cuidado
                else:
                    try:
                        async with self.uow.savepoint():  # si este mensaje falla, se deshace solo él
                            resultado = await self._aplicar_uno(m)
                    except EventoInvalidoException as e:
                        self.aparcados.aparcar(m, e.causa)
                        aparcados += 1
                        resultado = Resultado.APARCADO
                traza.resultado(resultado)
            progreso[(m.topic, m.particion)] = (m.offset, m.marca)
        for (topic, particion), (offset, marca) in progreso.items():
            await self.progreso.guardar(topic, particion, offset, marca)
        # Antes de confirmar nada: los aparcados tienen que estar a salvo. Si no, excepción → el lote se
        # repite (y quizá se aparquen dos veces: mejor eso que perder el mensaje)
        if aparcados:
            self.aparcados.confirmar()

    async def _aplicar_uno(self, m: MensajeInputDTO) -> Resultado:
        evento = interpretar(self.topics.get(m.topic), m.clave, m.valor, m.cabeceras)
        match evento:
            case MovimientoGuardadoEvent(movimiento):
                return Resultado.GUARDADO if await self.movimientos.guardar(movimiento) else Resultado.IGNORADO
            case MovimientoEliminadoEvent(movimiento_id, version):
                borrado = await self.movimientos.eliminar(movimiento_id, version)
                return Resultado.BORRADO if borrado else Resultado.IGNORADO
            case MembresiaGuardadaEvent(membresia):
                return Resultado.GUARDADO if await self.membresias.guardar(membresia) else Resultado.IGNORADO
            case MembresiaEliminadaEvent(hogar_id, usuario_id, version):
                borrada = await self.membresias.eliminar(hogar_id, usuario_id, version)
                return Resultado.BORRADO if borrada else Resultado.IGNORADO
            case None:
                logger.warning("Topic desconocido: %s", m.topic)
                return Resultado.IGNORADO
```

- **Es el `procesar_lote()` + `_aplicar()` del 85, sin Kafka, SQLAlchemy ni OpenTelemetry.** Mismo algoritmo: el lote entero en una transacción; si un mensaje es venenoso (`EventoInvalidoException`), se deshace todo y se repite con un *savepoint* por mensaje, aparcando los malos; el progreso por partición; los aparcados confirmados **antes** del `COMMIT`.
- **Las dependencias, *keyword-only* y tipadas con interfaces**, como en el monolito. `topics` traduce el nombre real del *topic* al lógico: un *topic* que no está en el diccionario da `None` y `interpretar()` lo trata como ajeno.
- **`match evento`**: *structural pattern matching* (PEP 634) sobre las *dataclasses* del dominio. `case MovimientoGuardadoEvent(movimiento)` comprueba el tipo y saca el campo a la vez (las *dataclasses* generan `__match_args__`).
- **`_HayVenenososException`** es privada del *use case* (solo la usa él), así que vive en su archivo.
- **Lo que no captura sale tal cual**: `EsquemaDesconocidoException` y cualquier error de infraestructura (PostgreSQL caído, un `ConnectionError`) salen de la transacción de `@with_transaction`, que deshace. El *consumer* decide qué hacer (parar o rebobinar), como en el 85.

> 🔎 **El *savepoint* se ve con PostgreSQL, no con *fakes***. Quitando el `async with self.uow.savepoint():` del reintento "con cuidado", los 12 tests de `tests/application` **siguen en verde**: el *fake* no tiene transacciones rotas. El que falla es `test_procesar_lote_sql.py` (§12.7), el mismo *use case* con los repositorios de verdad:
>
> ```text
> E           estadisticas.domain.exceptions.evento_invalido_exception.EventoInvalidoException: DataError('(psycopg.errors.NumericValueOutOfRange) numeric field overflow\nDETAIL:  A field with precision 12, scale 2 must round to an absolute value less than 10^10.')
> E           sqlalchemy.exc.InternalError: (psycopg.errors.InFailedSqlTransaction) current transaction is aborted, commands ignored until end of transaction block
> ```
>
> Tras el `DataError`, PostgreSQL rechaza todo lo que venga detrás en esa transacción. Con el *savepoint*, solo se deshace ese mensaje.

### 6.4 `ReconstruirProyeccionUseCase`

```python
# estadisticas/application/reconstruir_proyeccion_use_case/i_reconstruir_proyeccion_use_case.py (módulo 89)
from abc import ABC, abstractmethod


class IReconstruirProyeccionUseCase(ABC):
    @abstractmethod
    async def ejecutar(self) -> None: ...
```

```python
# estadisticas/application/reconstruir_proyeccion_use_case/reconstruir_proyeccion_use_case.py — reconstruir la
# proyección desde cero (módulo 89; la operación, del módulo 85)
#
# Para cuando cambias cómo se calcula algo (una columna nueva, un cálculo distinto) o pierdes la base de datos: se
# olvida hasta dónde había leído el grupo y se vacían las tablas. Al arrancar, el consumidor relee los topics
# compactados desde el principio y la base de datos queda igual que si hubiera escuchado desde el primer día.
from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.ports.i_grupo_de_consumidores import IGrupoDeConsumidores
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.application.reconstruir_proyeccion_use_case.i_reconstruir_proyeccion_use_case import (
    IReconstruirProyeccionUseCase,
)
from estadisticas.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from estadisticas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
from estadisticas.domain.repositories.i_progreso_command_repository import IProgresoCommandRepository


class ReconstruirProyeccionUseCase(IReconstruirProyeccionUseCase):
    def __init__(
        self,
        *,
        grupo: IGrupoDeConsumidores,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoCommandRepository,
        membresias: IMembresiaCommandRepository,
        progreso: IProgresoCommandRepository,
    ):
        self.grupo = grupo
        self.uow = uow
        self.movimientos = movimientos
        self.membresias = membresias
        self.progreso = progreso

    async def ejecutar(self) -> None:
        # PRIMERO el grupo: si hay un consumidor conectado, ConsumidorActivoException y la base de datos ni se toca
        self.grupo.olvidar()
        await self._vaciar()

    @with_transaction
    async def _vaciar(self) -> None:
        await self.movimientos.vaciar()
        await self.membresias.vaciar()
        await self.progreso.vaciar()
```

Es pequeño, pero tiene una regla que en el 85 era un comentario ("Después de borrar el grupo, no antes: si hay un consumidor en marcha, ni se toca la base de datos") y aquí es un test sin Kafka (§12.4). Además, vaciar la proyección va en la misma transacción. Sin InputDTO: no recibe nada (y no tiene carpeta `dtos/`: no se crean carpetas vacías).

### 6.5 Los *use cases* de consulta

Uno por *endpoint*, como `ObtenerDashboardUseCase` en finanzas: usan *query services* (nunca un *command repository*), no abren transacción y traducen los *read models* a su OutputDTO.

```python
# estadisticas/application/obtener_tendencia_use_case/dtos/obtener_tendencia_input_dto.py (módulo 89)
from pydantic import BaseModel, ConfigDict


class ObtenerTendenciaInputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    meses: int
    hasta: str | None = None  # "2026-10"; sin él, el mes de hoy
```

```python
# estadisticas/application/obtener_tendencia_use_case/dtos/mes_de_tendencia_output_dto.py (módulo 89)
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class MesDeTendenciaOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    mes: str  # "2026-10"
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal
```

```python
# estadisticas/application/obtener_tendencia_use_case/dtos/tendencia_output_dto.py (módulo 89)
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from estadisticas.application.obtener_tendencia_use_case.dtos.mes_de_tendencia_output_dto import (
    MesDeTendenciaOutputDTO,
)


class TendenciaOutputDTO(BaseModel):
    model_config = ConfigDict(frozen=True)

    hogar_id: int
    # Cuándo se publicó el último cambio que ya está aplicado. El servicio va unos instantes por detrás de
    # Django (consistencia eventual): la interfaz puede decir "datos de hace X segundos"
    ultimo_evento: datetime | None
    meses: list[MesDeTendenciaOutputDTO]
```

```python
# estadisticas/application/obtener_tendencia_use_case/i_obtener_tendencia_use_case.py (módulo 89)
from abc import ABC, abstractmethod

from estadisticas.application.obtener_tendencia_use_case.dtos.obtener_tendencia_input_dto import (
    ObtenerTendenciaInputDTO,
)
from estadisticas.application.obtener_tendencia_use_case.dtos.tendencia_output_dto import TendenciaOutputDTO


class IObtenerTendenciaUseCase(ABC):
    @abstractmethod
    async def ejecutar(self, entrada: ObtenerTendenciaInputDTO) -> TendenciaOutputDTO: ...
```

```python
# estadisticas/application/obtener_tendencia_use_case/obtener_tendencia_use_case.py — un use case de CONSULTA
# (módulo 89)
#
# Lado de lectura de CQRS: usa query services (nunca un command repository), y su unidad de trabajo solo le da la
# sesión: lee, y no hay nada que confirmar. Su trabajo es
# decidir el periodo (el dominio sabe de meses) y traducir los read models a su OutputDTO.
from dataclasses import asdict

from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.obtener_tendencia_use_case.dtos.mes_de_tendencia_output_dto import (
    MesDeTendenciaOutputDTO,
)
from estadisticas.application.obtener_tendencia_use_case.dtos.obtener_tendencia_input_dto import (
    ObtenerTendenciaInputDTO,
)
from estadisticas.application.obtener_tendencia_use_case.dtos.tendencia_output_dto import TendenciaOutputDTO
from estadisticas.application.obtener_tendencia_use_case.i_obtener_tendencia_use_case import IObtenerTendenciaUseCase
from estadisticas.application.ports.i_reloj import IReloj
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.application.shared.mes_hasta import mes_hasta
from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery
from estadisticas.domain.vo.periodo import Periodo


class ObtenerTendenciaUseCase(IObtenerTendenciaUseCase):
    def __init__(
        self,
        *,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoQueryService,
        progreso: IProgresoQueryService,
        reloj: IReloj,
    ):
        self.uow = uow
        self.movimientos = movimientos
        self.progreso = progreso
        self.reloj = reloj

    @with_transaction
    async def ejecutar(self, entrada: ObtenerTendenciaInputDTO) -> TendenciaOutputDTO:
        periodo = Periodo.de_meses(mes_hasta(entrada.hasta, self.reloj.hoy()), entrada.meses)
        meses = await self.movimientos.tendencia(PeriodoDelHogarQuery(entrada.hogar_id, periodo))
        return TendenciaOutputDTO(
            hogar_id=entrada.hogar_id,
            ultimo_evento=await self.progreso.ultimo_evento(),
            meses=[MesDeTendenciaOutputDTO(**asdict(m)) for m in meses],
        )
```

- **El periodo es del *use case***: `hasta` llega como texto (lo que escribió el cliente) y `mes_hasta` lo convierte en un `Mes` del dominio, o usa el mes de hoy según el `IReloj`. Un texto mal formado sale como `MesMalFormadoException` (§10.3 la traduce a 422).
- **Dos *query services***: los meses, de `IMovimientoQueryService`; el último evento, de `IProgresoQueryService`. En el mismo orden que el 85 (primero los datos, después la marca).
- **`MesDeTendenciaOutputDTO(**asdict(m))`**: el *read model* y el DTO tienen los mismos campos; se copian, sin lógica.

```python
# estadisticas/application/shared/mes_hasta.py — el último mes que se pide (módulo 89)
from datetime import date

from estadisticas.domain.vo.mes import Mes


def mes_hasta(hasta: str | None, hoy: date) -> Mes:
    """El parámetro `hasta` ("2026-10") como Mes del dominio; sin él, el mes de hoy.
    MesMalFormadoException si no tiene la forma AAAA-MM."""
    if hasta is None:
        return Mes.de(hoy)
    return Mes.desde_texto(hasta)
```

`application/shared/` es para lo que comparten varios *use cases* (como `autorizacion_por_hogar.py` en finanzas): los tres de consulta interpretan `hasta` igual.

Los otros dos siguen el mismo patrón. `ObtenerDiasSemanaUseCase` usa además el *domain service* de las medias y un periodo que no pasa de hoy:

```python
# estadisticas/application/obtener_dias_semana_use_case/obtener_dias_semana_use_case.py — un use case de CONSULTA
# (módulo 89)
#
# PostgreSQL suma lo gastado cada día de la semana; la media (÷ cuántos lunes, martes… tiene el periodo) es del
# dominio, y el periodo, sin pasar de hoy: los días que aún no han llegado bajarían la media.
from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.obtener_dias_semana_use_case.dtos.dia_semana_output_dto import DiaSemanaOutputDTO
from estadisticas.application.obtener_dias_semana_use_case.dtos.dias_semana_output_dto import DiasSemanaOutputDTO
from estadisticas.application.obtener_dias_semana_use_case.dtos.obtener_dias_semana_input_dto import (
    ObtenerDiasSemanaInputDTO,
)
from estadisticas.application.obtener_dias_semana_use_case.i_obtener_dias_semana_use_case import (
    IObtenerDiasSemanaUseCase,
)
from estadisticas.application.ports.i_reloj import IReloj
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.application.shared.mes_hasta import mes_hasta
from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery
from estadisticas.domain.services.medias_por_dia import gasto_medio_por_dia
from estadisticas.domain.vo.periodo import Periodo


class ObtenerDiasSemanaUseCase(IObtenerDiasSemanaUseCase):
    def __init__(
        self,
        *,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoQueryService,
        progreso: IProgresoQueryService,
        reloj: IReloj,
    ):
        self.uow = uow
        self.movimientos = movimientos
        self.progreso = progreso
        self.reloj = reloj

    @with_transaction
    async def ejecutar(self, entrada: ObtenerDiasSemanaInputDTO) -> DiasSemanaOutputDTO:
        hoy = self.reloj.hoy()
        periodo = Periodo.de_meses_hasta_hoy(mes_hasta(entrada.hasta, hoy), entrada.meses, hoy)
        totales = await self.movimientos.gasto_por_dia_de_la_semana(PeriodoDelHogarQuery(entrada.hogar_id, periodo))
        dias = [DiaSemanaOutputDTO(dia=d, nombre=n, gasto_medio=m) for d, n, m in gasto_medio_por_dia(totales, periodo)]
        return DiasSemanaOutputDTO(
            hogar_id=entrada.hogar_id,
            ultimo_evento=await self.progreso.ultimo_evento(),
            desde=periodo.desde,
            hasta=periodo.hasta,
            dias=dias,
        )
```

```python
# estadisticas/application/obtener_sin_revisar_use_case/obtener_sin_revisar_use_case.py — un use case de CONSULTA
# (módulo 89; lo que se mide, del módulo 85, ejercicio 4)
from dataclasses import asdict

from estadisticas.application.decorators.with_transaction import with_transaction
from estadisticas.application.obtener_sin_revisar_use_case.dtos.mes_sin_revisar_output_dto import (
    MesSinRevisarOutputDTO,
)
from estadisticas.application.obtener_sin_revisar_use_case.dtos.obtener_sin_revisar_input_dto import (
    ObtenerSinRevisarInputDTO,
)
from estadisticas.application.obtener_sin_revisar_use_case.dtos.sin_revisar_output_dto import SinRevisarOutputDTO
from estadisticas.application.obtener_sin_revisar_use_case.i_obtener_sin_revisar_use_case import (
    IObtenerSinRevisarUseCase,
)
from estadisticas.application.ports.i_reloj import IReloj
from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.application.shared.mes_hasta import mes_hasta
from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery
from estadisticas.domain.vo.periodo import Periodo


class ObtenerSinRevisarUseCase(IObtenerSinRevisarUseCase):
    def __init__(
        self,
        *,
        uow: IUnidadDeTrabajo,
        movimientos: IMovimientoQueryService,
        progreso: IProgresoQueryService,
        reloj: IReloj,
    ):
        self.uow = uow
        self.movimientos = movimientos
        self.progreso = progreso
        self.reloj = reloj

    @with_transaction
    async def ejecutar(self, entrada: ObtenerSinRevisarInputDTO) -> SinRevisarOutputDTO:
        periodo = Periodo.de_meses(mes_hasta(entrada.hasta, self.reloj.hoy()), entrada.meses)
        meses = await self.movimientos.sin_revisar(PeriodoDelHogarQuery(entrada.hogar_id, periodo))
        return SinRevisarOutputDTO(
            hogar_id=entrada.hogar_id,
            ultimo_evento=await self.progreso.ultimo_evento(),
            meses=[MesSinRevisarOutputDTO(**asdict(m)) for m in meses],
        )
```

Sus interfaces y DTOs (`IObtenerDiasSemanaUseCase`, `ObtenerDiasSemanaInputDTO`, `DiasSemanaOutputDTO`, `DiaSemanaOutputDTO`; `IObtenerSinRevisarUseCase`, `ObtenerSinRevisarInputDTO`, `SinRevisarOutputDTO`, `MesSinRevisarOutputDTO`) son como los de la tendencia, con sus campos; están en el *commit*.

---

## 7. La base de datos: `infrastructure/database/`

### 7.1 Los modelos

`bd.py` se parte en una tabla por archivo, más la base declarativa:

```python
# estadisticas/infrastructure/database/sql/base.py — la base declarativa de SQLAlchemy 2 (módulos 85 y 89)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
```

```python
# estadisticas/infrastructure/database/models/movimiento_model.py — la tabla `movimientos` (módulos 85 y 89)
#
# Solo la conoce la infraestructura. El sufijo Model la distingue del business object (domain/bo/movimiento.py):
# en SQLAlchemy el nombre de la clase no está en ninguna migración (Alembic compara tablas y columnas).
from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, Index, Numeric, String, true
from sqlalchemy.orm import Mapped, mapped_column

from estadisticas.infrastructure.database.sql.base import Base


class MovimientoModel(Base):
    __tablename__ = "movimientos"
    __table_args__ = (Index("movimientos_hogar_fecha", "hogar_id", "fecha"),)  # todas las consultas: hogar + fechas

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # el id de Django
    hogar_id: Mapped[int] = mapped_column(BigInteger)
    cuenta_id: Mapped[int] = mapped_column(BigInteger)
    fecha: Mapped[date] = mapped_column(Date)
    importe: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    categoria_id: Mapped[int | None] = mapped_column(BigInteger)
    comercio_id: Mapped[int | None] = mapped_column(BigInteger)
    origen: Mapped[str] = mapped_column(String(10))
    # Módulo 85, ejercicio 4. Las filas que existían antes de la migración 0002 recibieron True; para que
    # tengan el valor real se reconstruye desde los topics (ReconstruirProyeccionUseCase)
    revisado: Mapped[bool] = mapped_column(Boolean, server_default=true())
    version: Mapped[int] = mapped_column(BigInteger)  # el id del evento en el outbox: crece con cada cambio
```

```python
# estadisticas/infrastructure/database/models/membresia_model.py — la tabla `membresias` (módulos 85 y 89)
from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from estadisticas.infrastructure.database.sql.base import Base


class MembresiaModel(Base):
    __tablename__ = "membresias"

    hogar_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    usuario_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rol: Mapped[str] = mapped_column(String(10))
    version: Mapped[int] = mapped_column(BigInteger)
```

```python
# estadisticas/infrastructure/database/models/progreso_model.py — la tabla `progreso` (módulos 85 y 89)
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from estadisticas.infrastructure.database.sql.base import Base


class ProgresoModel(Base):
    __tablename__ = "progreso"

    topic: Mapped[str] = mapped_column(String(100), primary_key=True)
    particion: Mapped[int] = mapped_column(Integer, primary_key=True)
    offset: Mapped[int] = mapped_column(BigInteger)
    marca: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # cuándo se publicó el último aplicado
```

- **`MovimientoModel` y no `Movimiento`**: en los repositorios conviven el BO y el modelo, y así nunca se confunden. En Django el modelo conserva su nombre porque está en las *migrations*, los permisos y el `ContentType`; en SQLAlchemy el nombre de la clase no está en ninguna parte: Alembic compara **tablas y columnas**. `alembic check` sigue diciendo `No new upgrade operations detected`, y un test lo comprueba en cada ejecución (§12.9).
- **Los *docstrings* de las clases desaparecen** porque lo que explicaban (qué es un movimiento para este servicio) está en el dominio.

### 7.2 La puerta de entrada de los modelos

```python
# estadisticas/infrastructure/database/metadata.py — todas las tablas del servicio (módulo 89)
#
# La puerta de entrada de los modelos, como `<app>/models.py` en Django: un modelo solo entra en
# `Base.metadata` cuando se importa su archivo. Lo leen Alembic (migraciones/env.py) y el test de las migraciones.
from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
from estadisticas.infrastructure.database.models.version_borrada_model import VersionBorradaModel
from estadisticas.infrastructure.database.sql.base import Base

metadata = Base.metadata

__all__ = [
    "metadata",
    "MembresiaModel",
    "MovimientoModel",
    "ProgresoModel",
    "VersionBorradaModel",
]
```

Con un modelo por archivo aparece un detalle que en Django resuelve `<app>/models.py`: **un modelo solo existe en `Base.metadata` si alguien ha importado su archivo**. Si Alembic importara solo `base.py`, vería una base de datos sin tablas y `--autogenerate` propondría borrarlas todas. `metadata.py` importa los cuatro y es lo que leen `migraciones/env.py` (§11.3) y el test de las migraciones.

### 7.3 Motores, sesiones y unidad de trabajo: `infrastructure/database/sql/`

```python
# estadisticas/infrastructure/database/sql/sqlalchemy_setup.py — los motores de SQLAlchemy (módulos 85, 86 y 89)
#
# El ASÍNCRONO es el de los use cases. Nunca se crea al importar: lo crea quien arranca el proceso, con iniciar() (el
# lifespan de la API, el consumidor, los comandos), y lo cierra con cerrar(). Así sus conexiones son del event loop que
# las usa, y un test puede iniciar otro con otra configuración.
# El SÍNCRONO queda para lo que no tiene event loop: Alembic y los tests, que preparan y miran las tablas con él.
import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache, lru_cache

import boto3
import certifi
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.ext import asyncio as sqlalchemy_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session, sessionmaker

from estadisticas.ajustes import Ajustes, ajustes

_motor: AsyncEngine | None = None
_sesiones: async_sessionmaker[AsyncSession] | None = None


@cache
def _cliente_rds(region: str):
    return boto3.client("rds", region_name=region)


def _opciones_tls() -> dict:
    """El gateway de Aurora presenta certificados de las Amazon Root CA, que vienen en el bundle de certifi."""
    return {"sslmode": "verify-full", "sslrootcert": certifi.where()}


def _opciones_de_conexion(a: Ajustes) -> dict:
    # Módulo 86: con Aurora, TLS verificado y un token de IAM por conexión. connect_timeout: si Aurora estaba en
    # pausa (scale-to-zero), la primera conexión espera a que despierte
    return {**_opciones_tls(), "connect_timeout": 10} if a.db_iam else {}


def _con_token_de_iam(engine: Engine, a: Ajustes) -> None:
    """Módulo 86: antes de CADA conexión nueva del pool, un token de IAM como contraseña. El token sirve 15 minutos
    para abrir una conexión: en la URL caducaría, y desde entonces cada conexión nueva fallaría. Los eventos son del
    motor síncrono: en el asíncrono, de su `sync_engine`, el que lleva dentro."""

    @event.listens_for(engine, "do_connect")
    def con_token_de_iam(dialect, conn_rec, cargs, cparams):
        cparams["password"] = _cliente_rds(a.aws_region).generate_db_auth_token(
            DBHostname=cparams["host"], Port=int(cparams.get("port", 5432)), DBUsername=cparams["user"]
        )


# ── El motor asíncrono: los use cases ──
def crear_motor_asincrono(a: Ajustes) -> AsyncEngine:
    """La misma DATABASE_URL que el síncrono: con create_async_engine, `postgresql+psycopg` elige solo la variante
    asíncrona de psycopg 3. pool_pre_ping: si PostgreSQL se ha reiniciado, la conexión rota se descarta."""
    # Por el módulo y no `from … import create_async_engine`: con OpenTelemetry activo, su instrumentor ha envuelto
    # sqlalchemy.ext.asyncio.create_async_engine, y así el motor sale con un span por consulta (telemetria.py)
    engine = sqlalchemy_asyncio.create_async_engine(
        a.database_url, pool_pre_ping=True, pool_size=5, connect_args=_opciones_de_conexion(a)
    )
    if a.db_iam:
        _con_token_de_iam(engine.sync_engine, a)
    return engine


def iniciar(a: Ajustes | None = None) -> None:
    """Crea el motor del proceso. expire_on_commit=False: tras un commit, los objetos cargados se siguen pudiendo
    leer; con True, el siguiente acceso a un atributo iría a la base de datos sin `await` (MissingGreenlet)."""
    global _motor, _sesiones
    _motor = crear_motor_asincrono(a or ajustes())
    _sesiones = async_sessionmaker(_motor, expire_on_commit=False)


async def cerrar() -> None:
    """Cierra las conexiones del pool (al parar la API, el consumidor o un comando)."""
    global _motor, _sesiones
    if _motor is not None:
        await _motor.dispose()
    _motor = _sesiones = None


def fabrica_de_sesiones() -> async_sessionmaker[AsyncSession]:
    if _sesiones is None:
        raise RuntimeError("La base de datos no está iniciada: falta sqlalchemy_setup.iniciar() al arrancar")
    return _sesiones


@contextmanager
def bucle_con_base_de_datos() -> Iterator[asyncio.Runner]:
    """Para los procesos sin event loop (el consumidor, los comandos): UN event loop para todo el proceso, con el motor
    iniciado. `bucle.run(caso.ejecutar(…))` ejecuta un use case y vuelve; entre una vez y otra, el pool sigue abierto
    y sus conexiones son de este mismo loop."""
    with asyncio.Runner() as bucle:
        iniciar()
        try:
            yield bucle
        finally:
            bucle.run(cerrar())


# ── El motor síncrono: Alembic y los tests ──
def crear_motor(a: Ajustes) -> Engine:
    engine = create_engine(a.database_url, pool_pre_ping=True, pool_size=5, connect_args=_opciones_de_conexion(a))
    if a.db_iam:
        _con_token_de_iam(engine, a)
    return engine


@lru_cache
def motor() -> Engine:
    return crear_motor(ajustes())


def sesion() -> Session:
    return sessionmaker(motor(), expire_on_commit=False)()
```

```python
# estadisticas/infrastructure/database/sql/session_context.py — la sesión de la transacción en curso (módulo 89)
#
# Una ContextVar y no una variable global: cada petición de la API es su propia tarea de asyncio, y cada tarea ve
# solo su valor. Dos peticiones a la vez nunca comparten sesión.
from contextvars import ContextVar

from sqlalchemy.ext.asyncio import AsyncSession

current_session: ContextVar[AsyncSession | None] = ContextVar("current_session", default=None)
```

```python
# estadisticas/infrastructure/database/sql/session_manager.py — abrir una transacción o unirse a la abierta (módulo 89)
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from estadisticas.infrastructure.database.sql.session_context import current_session
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import fabrica_de_sesiones


@asynccontextmanager
async def session_manager() -> AsyncIterator[AsyncSession]:
    """La sesión de la transacción en curso, si la hay: lo de dentro va en ESA transacción, y la confirma quien la
    abrió. Si no la hay, una nueva: COMMIT al salir sin excepción, ROLLBACK con ella, y la conexión vuelve al pool."""
    actual = current_session.get()
    if actual is not None:
        yield actual
        return
    async with fabrica_de_sesiones()() as sesion, sesion.begin():
        marca = current_session.set(sesion)
        try:
            yield sesion
        finally:
            current_session.reset(marca)
```

```python
# estadisticas/infrastructure/database/sql/repositories/i_database_repository_sql.py — la base de los repositories
# SQL (módulo 89)
#
# El repository no abre sesiones: usa la de la transacción en la que está. Se la da su unidad de trabajo al empezar
# (UnidadDeTrabajoSQL.__aenter__), y solo a los repositories que el composition root le ha pasado: nada de buscarlos.
from sqlalchemy.ext.asyncio import AsyncSession


class IDatabaseRepositorySQL:
    _sesion: AsyncSession | None = None

    def set_session(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    @property
    def sesion(self) -> AsyncSession:
        if self._sesion is None:  # usado fuera de su unidad de trabajo: un error de montaje, no de datos
            raise RuntimeError(f"{type(self).__name__} sin sesión: úsalo dentro de su unidad de trabajo")
        return self._sesion
```

```python
# estadisticas/infrastructure/database/sql/unidad_de_trabajo_sql.py — IUnidadDeTrabajo con SQLAlchemy (módulo 89)
#
# El «cómo» de la transacción: session_manager() la abre (o se une a la que ya esté abierta) y la sesión se reparte a
# los repositories del use case, los que container.py le pasa al crearla. La lista es explícita y tipada.
from contextlib import AbstractAsyncContextManager

from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL
from estadisticas.infrastructure.database.sql.session_context import current_session
from estadisticas.infrastructure.database.sql.session_manager import session_manager


class UnidadDeTrabajoSQL(IUnidadDeTrabajo):
    def __init__(self, *repositorios: IDatabaseRepositorySQL):
        self._repositorios = repositorios
        self._abiertas: list[AbstractAsyncContextManager] = []  # una por `async with` anidado

    async def __aenter__(self) -> "UnidadDeTrabajoSQL":
        transaccion = session_manager()
        sesion = await transaccion.__aenter__()
        self._abiertas.append(transaccion)
        for repositorio in self._repositorios:
            repositorio.set_session(sesion)
        return self

    async def __aexit__(self, *excepcion) -> None:
        await self._abiertas.pop().__aexit__(*excepcion)  # COMMIT o ROLLBACK, si la abrió ella

    def savepoint(self) -> AbstractAsyncContextManager:
        sesion = current_session.get()
        if sesion is None:
            raise RuntimeError("savepoint() fuera de la unidad de trabajo")
        return sesion.begin_nested()  # SAVEPOINT … RELEASE / ROLLBACK TO SAVEPOINT
```

- **`sqlalchemy_setup.py`** es lo que había al final de `bd.py`: los dos motores. El **asíncrono** lo crea `iniciar()` al arrancar el proceso y lo cierra `cerrar()`: el *lifespan* de la API (§10.4), el *consumer* y los comandos (con `bucle_con_base_de_datos()`, §8.1). Si algo lo usa sin iniciar, `fabrica_de_sesiones()` lo dice con un `RuntimeError` claro. El **síncrono** (`motor()`, `sesion()`) queda para Alembic (§11.3) y para que los tests preparen y miren las tablas.
- **Lo que el 86 añadió al motor se viene con él**: con `db_iam` (Aurora), TLS verificado y el *listener* `do_connect` que pone un *token* de IAM recién firmado en cada conexión nueva del *pool*. En el motor asíncrono, el *listener* va en `engine.sync_engine`: los eventos de SQLAlchemy son del motor síncrono que el asíncrono lleva dentro. Su test (`tests/infrastructure/database/test_aurora_iam.py`) le pasa a `crear_motor(a)` unos ajustes con `db_iam=True` sin tocar los del servicio.
- **`session_manager()`** es la pieza que junta transacciones: si la `ContextVar` ya tiene una sesión, la entrega tal cual (y no confirma nada: lo hará quien la abrió); si no, abre una con `async with sesiones() as s, s.begin()`, la pone en la `ContextVar` mientras dura, y al salir `COMMIT` o `ROLLBACK` y la conexión vuelve al *pool*. `current_session.reset(marca)` deja la `ContextVar` como estaba, también si hay una excepción.
- **`UnidadDeTrabajoSQL`** cumple `IUnidadDeTrabajo` con `session_manager()` y reparte la sesión a **sus** repositorios (`set_session()`), los que `container.py` le pasa al crearla. Guarda una pila de transacciones abiertas porque la misma unidad de trabajo puede entrar dos veces, una dentro de otra (lo prueba `test_una_unidad_de_trabajo_dentro_de_otra_se_une_a_ella`, §12.6).
- **`IDatabaseRepositorySQL`** es la base de los repositorios y *query services* SQL: ya no reciben la sesión en el constructor, sino de su unidad de trabajo. Usado fuera de ella, `self.sesion` lanza `RuntimeError`: un error de montaje, que sale en el primer test.
- Está todo en `database/sql/` y no en `repositories/` porque no son repositorios: en el monolito, `UnidadDeTrabajoDjango` vive en `core/infrastructure/database/`.

### 7.4 Los *command repositories*

```python
# estadisticas/infrastructure/database/guardado.py — ejecutar una escritura de los repositorios (módulo 89)
#
# Traduce lo que PostgreSQL no puede guardar (DataError, IntegrityError) a EventoInvalidoException: el use case no
# sabe de SQLAlchemy, solo que ese evento no se podrá aplicar nunca y hay que aparcarlo.
from sqlalchemy import CursorResult, Executable
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException


async def ejecutar_escritura(sesion: AsyncSession, sentencia: Executable) -> CursorResult:
    try:
        return await sesion.execute(sentencia)
    except (DataError, IntegrityError) as e:  # un valor que no cabe o no encaja: no se arregla reintentando
        raise EventoInvalidoException(e) from e
```

```python
# estadisticas/infrastructure/database/repositories/movimiento_command_repository_sql.py — IMovimientoCommandRepository
# con SQLAlchemy y PostgreSQL (módulo 89; las sentencias, del módulo 85)
from dataclasses import asdict

from sqlalchemy import delete, literal, select, text
from sqlalchemy.dialects.postgresql import insert

from estadisticas.domain.bo.movimiento import Movimiento
from estadisticas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
from estadisticas.infrastructure.database import versiones_borradas
from estadisticas.infrastructure.database.guardado import ejecutar_escritura
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class MovimientoCommandRepositorySQL(IDatabaseRepositorySQL, IMovimientoCommandRepository):
    async def guardar(self, movimiento: Movimiento) -> bool:
        fila = asdict(movimiento)
        # INSERT … ON CONFLICT DO UPDATE … WHERE: un "upsert" que solo pisa la fila si el evento es más nuevo. El
        # INSERT sale de un SELECT con la condición de que no se haya borrado en esa versión o después: un mensaje
        # anterior que llegue tras su tombstone no resucita el movimiento
        columnas = [getattr(MovimientoModel, k) for k in fila]
        valores = select(*(literal(v, c.type) for v, c in zip(fila.values(), columnas, strict=True))).where(
            versiones_borradas.sin_borrar_despues("movimiento", str(movimiento.id), movimiento.version)
        )
        sentencia = insert(MovimientoModel).from_select(list(fila), valores)
        sentencia = sentencia.on_conflict_do_update(
            index_elements=[MovimientoModel.id],
            set_={k: getattr(sentencia.excluded, k) for k in fila if k != "id"},
            where=MovimientoModel.version < sentencia.excluded.version,
        ).returning(MovimientoModel.id)
        # RETURNING y no rowcount: en un upsert, el rowcount que da SQLAlchemy es -1 ("no lo sé")
        return (await ejecutar_escritura(self.sesion, sentencia)).first() is not None

    async def eliminar(self, movimiento_id: int, version: int) -> bool:
        sentencia = delete(MovimientoModel).where(
            MovimientoModel.id == movimiento_id, MovimientoModel.version < version
        )
        borrado = (await ejecutar_escritura(self.sesion, sentencia)).rowcount > 0
        await versiones_borradas.anotar(self.sesion, "movimiento", str(movimiento_id), version)  # aunque no existiera
        return borrado

    async def vaciar(self) -> None:
        await self.sesion.execute(text("TRUNCATE movimientos"))
        await versiones_borradas.vaciar(self.sesion, "movimiento")
```

```python
# estadisticas/infrastructure/database/repositories/membresia_command_repository_sql.py — IMembresiaCommandRepository
# con SQLAlchemy y PostgreSQL (módulo 89; las sentencias, del módulo 85)
from dataclasses import asdict

from sqlalchemy import delete, literal, select, text
from sqlalchemy.dialects.postgresql import insert

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from estadisticas.infrastructure.database import versiones_borradas
from estadisticas.infrastructure.database.guardado import ejecutar_escritura
from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class MembresiaCommandRepositorySQL(IDatabaseRepositorySQL, IMembresiaCommandRepository):
    async def guardar(self, membresia: Membresia) -> bool:
        fila = asdict(membresia)
        clave = f"{membresia.hogar_id}:{membresia.usuario_id}"
        columnas = [getattr(MembresiaModel, k) for k in fila]
        valores = select(*(literal(v, c.type) for v, c in zip(fila.values(), columnas, strict=True))).where(
            versiones_borradas.sin_borrar_despues("membresia", clave, membresia.version)  # como los movimientos
        )
        sentencia = insert(MembresiaModel).from_select(list(fila), valores)
        sentencia = sentencia.on_conflict_do_update(
            index_elements=[MembresiaModel.hogar_id, MembresiaModel.usuario_id],
            set_={"rol": sentencia.excluded.rol, "version": sentencia.excluded.version},
            where=MembresiaModel.version < sentencia.excluded.version,
        ).returning(MembresiaModel.hogar_id)
        return (await ejecutar_escritura(self.sesion, sentencia)).first() is not None

    async def eliminar(self, hogar_id: int, usuario_id: int, version: int) -> bool:
        sentencia = delete(MembresiaModel).where(
            MembresiaModel.hogar_id == hogar_id,
            MembresiaModel.usuario_id == usuario_id,
            MembresiaModel.version < version,
        )
        borrada = (await ejecutar_escritura(self.sesion, sentencia)).rowcount > 0
        await versiones_borradas.anotar(self.sesion, "membresia", f"{hogar_id}:{usuario_id}", version)
        return borrada

    async def vaciar(self) -> None:
        await self.sesion.execute(text("TRUNCATE membresias"))
        await versiones_borradas.vaciar(self.sesion, "membresia")
```

**El borrado recuerda su versión: la tabla nueva del módulo.** Con el contrato escrito en el dominio ("solo gana lo más nuevo", §3.3), le toca cubrir el caso que el 85 dejó para este módulo (85, §5, «Un solo *relay*»): un *tombstone* borra la fila y, con ella, su versión; un mensaje anterior que llegue **después** (dos *relays* publicando a la vez, una reconstrucción a medias) entra por el `INSERT`, que no tiene con quién chocar, y resucita el objeto. Con un solo *relay* y el *log* en orden no pasa, que es lo que garantiza el 85; pero un contrato del dominio no puede depender de cuántos *relays* hay. Cada borrado deja su versión en `versiones_borradas`, y el `INSERT` del *upsert* sale de un `SELECT … WHERE NOT EXISTS` sobre esa tabla: la misma sentencia, sin "leer y luego escribir". La alternativa, no borrar y marcar `borrado = true`, obliga a filtrar en todas las consultas.

```python
# estadisticas/infrastructure/database/versiones_borradas.py — los tombstones recuerdan su versión (módulo 89)
#
# Lo comparten los command repositories de movimientos y membresías: `anotar` al borrar y `sin_borrar_despues` en
# el INSERT de guardar, en la MISMA sentencia (INSERT … SELECT … WHERE NOT EXISTS), sin leer y luego escribir.
from sqlalchemy import ColumnElement, delete, exists, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from estadisticas.infrastructure.database.guardado import ejecutar_escritura
from estadisticas.infrastructure.database.models.version_borrada_model import VersionBorradaModel as V


async def anotar(sesion: AsyncSession, entidad: str, clave: str, version: int) -> None:
    """El tombstone, con su versión (si llegan dos, se queda la mayor)."""
    sentencia = insert(V).values(entidad=entidad, clave=clave, version=version)
    sentencia = sentencia.on_conflict_do_update(
        index_elements=[V.entidad, V.clave], set_={"version": func.greatest(V.version, sentencia.excluded.version)}
    )
    await ejecutar_escritura(sesion, sentencia)


def sin_borrar_despues(entidad: str, clave: str, version: int) -> ColumnElement[bool]:
    """La condición del INSERT: que no haya un tombstone de esa versión o posterior."""
    return ~exists().where(V.entidad == entidad, V.clave == clave, V.version >= version)


async def vaciar(sesion: AsyncSession, entidad: str) -> None:
    await sesion.execute(delete(V).where(V.entidad == entidad))
```

```python
# estadisticas/infrastructure/database/models/version_borrada_model.py — la tabla `versiones_borradas` (módulo 89)
from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from estadisticas.infrastructure.database.sql.base import Base


class VersionBorradaModel(Base):
    """Hasta qué versión se borró cada objeto. Un tombstone borra la fila y, sin esto, con ella se iría la versión:
    un mensaje anterior que llegara después (dos relays, una reconstrucción a medias) entraría por el INSERT y
    resucitaría el objeto. Una fila por objeto borrado: pocas, y nunca se consultan más que por su clave."""

    __tablename__ = "versiones_borradas"

    entidad: Mapped[str] = mapped_column(String(20), primary_key=True)  # "movimiento" o "membresia"
    clave: Mapped[str] = mapped_column(String(40), primary_key=True)  # el id, o "hogar:usuario"
    version: Mapped[int] = mapped_column(BigInteger)
```

Su *migration*, la tercera del servicio:

```python
# estadisticas/migraciones/versions/0003_versiones_borradas.py
"""versiones borradas: los tombstones recuerdan su versión (módulo 89)

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-13 20:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "versiones_borradas",
        sa.Column("entidad", sa.String(length=20), nullable=False),
        sa.Column("clave", sa.String(length=40), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("entidad", "clave"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("versiones_borradas")
```

`alembic revision --autogenerate -m "versiones borradas"` la escribe casi entera a partir de `metadata.py` (por eso el modelo tiene que estar importado ahí, §7.2); en producción la aplica el servicio `estadisticas-migrate` de `compose.prod.yaml` (`alembic upgrade head`), del que dependen la API y el *consumer*. La tabla empieza vacía y se llena con los borrados que vayan llegando. `vaciar()` de cada repositorio borra también sus versiones (reconstruir empieza de cero). Los *fakes* hacen lo mismo con un diccionario (`Memoria.borrados`, §12.2), y el *contract test* `test_un_mensaje_anterior_que_llega_despues_de_su_tombstone_no_resucita_nada` comprueba que los dos se portan igual.

```python
# estadisticas/infrastructure/database/repositories/progreso_command_repository_sql.py — IProgresoCommandRepository
# con SQLAlchemy y PostgreSQL (módulo 89; la sentencia, del módulo 85)
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from estadisticas.domain.repositories.i_progreso_command_repository import IProgresoCommandRepository
from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class ProgresoCommandRepositorySQL(IDatabaseRepositorySQL, IProgresoCommandRepository):
    async def guardar(self, topic: str, particion: int, offset: int, marca: datetime) -> None:
        fila = insert(ProgresoModel).values(topic=topic, particion=particion, offset=offset, marca=marca)
        await self.sesion.execute(fila.on_conflict_do_update(index_elements=["topic", "particion"], set_=fila.excluded))

    async def vaciar(self) -> None:
        await self.sesion.execute(text("TRUNCATE progreso"))
```

- **Las sentencias son las del 85, con el borrado que recuerda su versión**: el *upsert* (`ON CONFLICT DO UPDATE … WHERE version < excluded.version … RETURNING`), cuyo `INSERT` sale de un `SELECT … WHERE NOT EXISTS` sobre `versiones_borradas`, y `DELETE … WHERE version < :version`, que anota su versión. `asdict(movimiento)` da exactamente el diccionario `fila` que el 85 construía a mano (las columnas, para el `SELECT`, salen de sus claves): el *mapping* BO → fila es una línea, y por eso no hay `mappers/`.
- **`ejecutar_escritura` traduce `DataError` e `IntegrityError` a `EventoInvalidoException`**: un valor que no cabe o no encaja no se arregla reintentando. Cualquier otro error (conexión perdida, `ProgrammingError`) sale tal cual, y el *consumer* reintenta el lote. Es la pieza que comparten los repositorios, como `guardar_fila` en `core/infrastructure/database/guardado.py` del monolito.
- **El `TRUNCATE` de `vaciar()`** va dentro de la transacción del *use case*: en PostgreSQL, `TRUNCATE` es transaccional (si algo falla, las tablas vuelven a estar como estaban).

> 🔎 **`RETURNING` y no `rowcount` en el *upsert***: en un `INSERT … ON CONFLICT DO UPDATE … WHERE`, SQLAlchemy da `rowcount = -1` ("no lo sé"), así que la única forma fiable de saber si se escribió es pedirle a PostgreSQL la fila (`RETURNING id`): si el `WHERE` la descarta, no devuelve nada. En el `DELETE`, en cambio, `rowcount` es exacto. Los *contract tests* comprueban los dos casos contra PostgreSQL.

### 7.5 Los *query services*

```python
# estadisticas/infrastructure/database/repositories/movimiento_query_service_sql.py — IMovimientoQueryService con
# SQLAlchemy (módulo 89; las consultas, del módulo 85)
#
# SQLAlchemy agrupa y suma en PostgreSQL y devuelve read models del dominio. La aritmética de fechas (qué meses,
# cuántos martes, hasta hoy) es del dominio (domain/vo/periodo.py), que se prueba sin base de datos.
from decimal import Decimal

from sqlalchemy import Integer, case, cast, extract, func, select

from estadisticas.domain.read_models.mes_de_tendencia import MesDeTendencia
from estadisticas.domain.read_models.mes_sin_revisar import MesSinRevisar
from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from estadisticas.domain.repositories.queries.periodo_del_hogar_query import PeriodoDelHogarQuery
from estadisticas.domain.vo.mes import Mes
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL

_mes = func.date_trunc("month", MovimientoModel.fecha).label("mes")
_gastos = func.coalesce(func.sum(case((MovimientoModel.importe < 0, -MovimientoModel.importe), else_=0)), 0)


def _en_periodo(query: PeriodoDelHogarQuery):
    return (
        MovimientoModel.hogar_id == query.hogar_id,
        MovimientoModel.fecha >= query.periodo.desde,
        MovimientoModel.fecha < query.periodo.antes_de,
    )


class MovimientoQueryServiceSQL(IDatabaseRepositorySQL, IMovimientoQueryService):
    async def tendencia(self, query: PeriodoDelHogarQuery) -> list[MesDeTendencia]:
        ingresos = func.coalesce(func.sum(case((MovimientoModel.importe > 0, MovimientoModel.importe), else_=0)), 0)
        consulta = select(_mes, _gastos, ingresos).where(*_en_periodo(query)).group_by(_mes)
        filas = (await self.sesion.execute(consulta)).all()
        por_mes = {Mes.de(f.mes): (Decimal(f[1]), Decimal(f[2])) for f in filas}
        meses = []
        for m in query.periodo.meses():  # todos los meses, también los que no tienen movimientos (para el gráfico)
            gastos, ingresos = por_mes.get(m, (Decimal("0"), Decimal("0")))
            meses.append(MesDeTendencia(mes=str(m), gastos=gastos, ingresos=ingresos, ahorro=ingresos - gastos))
        return meses

    async def gasto_por_dia_de_la_semana(self, query: PeriodoDelHogarQuery) -> dict[int, Decimal]:
        dia = cast(extract("isodow", MovimientoModel.fecha), Integer).label("dia")
        consulta = (
            select(dia, func.sum(-MovimientoModel.importe))
            .where(*_en_periodo(query), MovimientoModel.importe < 0)
            .group_by(dia)
        )
        return dict((await self.sesion.execute(consulta)).all())

    async def sin_revisar(self, query: PeriodoDelHogarQuery) -> list[MesSinRevisar]:
        consulta = (
            select(_mes, func.count(), _gastos)
            .where(*_en_periodo(query), MovimientoModel.revisado.is_(False))
            .group_by(_mes)
        )
        filas = (await self.sesion.execute(consulta)).all()
        por_mes = {Mes.de(f.mes): (f[1], Decimal(f[2])) for f in filas}
        meses = []
        for m in query.periodo.meses():
            n, gastos = por_mes.get(m, (0, Decimal("0")))
            meses.append(MesSinRevisar(mes=str(m), movimientos=n, gastos=gastos))
        return meses
```

```python
# estadisticas/infrastructure/database/repositories/membresia_query_service_sql.py — IMembresiaQueryService con
# SQLAlchemy (módulo 89; la consulta, del módulo 85)
from sqlalchemy import func, select

from estadisticas.domain.repositories.i_membresia_query_service import IMembresiaQueryService
from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class MembresiaQueryServiceSQL(IDatabaseRepositorySQL, IMembresiaQueryService):
    async def es_miembro(self, hogar_id: int, usuario_id: int) -> bool:
        return bool(
            await self.sesion.scalar(
                select(func.count()).where(MembresiaModel.hogar_id == hogar_id, MembresiaModel.usuario_id == usuario_id)
            )
        )
```

```python
# estadisticas/infrastructure/database/repositories/progreso_query_service_sql.py — IProgresoQueryService con
# SQLAlchemy (módulo 89; la consulta, del módulo 85)
from datetime import datetime

from sqlalchemy import func, select

from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL


class ProgresoQueryServiceSQL(IDatabaseRepositorySQL, IProgresoQueryService):
    async def ultimo_evento(self) -> datetime | None:
        return await self.sesion.scalar(select(func.max(ProgresoModel.marca)))
```

- **El SQL es el de los *endpoints* del 85**: `date_trunc('month', fecha)`, sumas condicionales con `CASE`, `extract('isodow', fecha)`. `_en_periodo()` evita repetir el filtro de hogar y fechas en las tres consultas.
- **Las fechas las pone el dominio**: qué meses entran (`periodo.meses()`, también los vacíos); la media por día la calcula el *use case* con el *domain service* (§6.5).
- **Devuelven *read models*** del dominio, y el *use case* los traduce a sus DTOs. Como el `QuerySet` en Django, el `select()` no sale de la infraestructura.

El *health check* (§10.2) lee el último evento con `IProgresoQueryService`: si PostgreSQL no responde, esa misma consulta falla y la respuesta es un 500.

---

## 8. Kafka

### 8.1 El *consumer*: un *adapter* de entrada

```python
# estadisticas/infrastructure/consumer/consumidor_kafka.py — el consumidor de Kafka (módulo 85): el adapter de
# ENTRADA que alimenta el use case ProcesarLoteUseCase (módulo 89)
#
# Un proceso aparte de la API: se escala por separado (hasta tantos consumidores como particiones) y si se cae, la
# API sigue respondiendo con los datos que ya tiene.
#
# Ciclo: leer un lote → el use case lo aplica en UNA transacción y la confirma → confirmar a Kafka el offset ("hasta
# aquí he procesado"). Si el proceso muere entre los dos commits, al volver relee ese lote: la proyección es
# idempotente, así que no pasa nada (al menos una vez + idempotencia).
#
# El bucle es síncrono, como confluent-kafka: consume() espera mensajes en este hilo, y el proceso no tiene nada más
# que hacer mientras tanto. El use case es asíncrono (el mismo para cualquier adapter de entrada): se ejecuta con
# bucle.run(), en UN event loop para todo el proceso (sqlalchemy_setup.bucle_con_base_de_datos).
#
# Lo que es de Kafka se queda aquí: crear el Consumer, convertir cada mensaje, confirmar offsets, rebobinar.
import logging
import signal
import threading
from contextlib import closing
from datetime import UTC, datetime

from confluent_kafka import Consumer, KafkaError, KafkaException, Message, TopicPartition

from estadisticas.ajustes import ajustes
from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dto import ProcesarLoteInputDTO
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.domain.exceptions.esquema_desconocido_exception import EsquemaDesconocidoException
from estadisticas.domain.services.interpretacion import ILEGIBLE
from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_base_de_datos
from estadisticas.infrastructure.messaging.aparcados_kafka import comprobar_topic
from estadisticas.infrastructure.telemetry import telemetria

logger = logging.getLogger("estadisticas.consumidor")


def crear_consumidor() -> Consumer:
    a = ajustes()
    return Consumer(
        {
            "bootstrap.servers": a.kafka_bootstrap_servers,
            "group.id": a.kafka_grupo,
            "client.id": "estadisticas",
            # Sin offset guardado para el grupo (la primera vez, o tras reconstruir): desde el principio
            "auto.offset.reset": "earliest",
            # Los offsets los confirmamos NOSOTROS, después de guardar en PostgreSQL. Con el autocommit,
            # Kafka podría dar por leído un mensaje que todavía no está en la base de datos.
            "enable.auto.commit": False,
            # Reparto incremental: al entrar o salir un consumidor, solo se mueven las particiones necesarias
            "partition.assignment.strategy": "cooperative-sticky",
        }
    )


def _texto(valor: bytes | None) -> tuple[str, bool]:
    """Bytes de Kafka → texto, y si se ha podido leer. Sin lanzar: un mensaje que no se puede traducir aquí nunca
    llegaría al use case ni a la dead letter queue, y se repetiría sin fin (bloquearía su partición)."""
    if valor is None:
        return "", True
    try:
        return valor.decode(), True
    except UnicodeDecodeError:
        return valor.decode(errors="replace"), False


def a_mensaje(msg: Message) -> MensajeInputDTO:
    """De confluent_kafka.Message al InputDTO del use case. Una clave o una cabecera que no son UTF-8 se marcan
    (ILEGIBLE): interpretar() las trata como un mensaje mal formado y el use case lo aparca."""
    _tipo, marca_ms = msg.timestamp()
    clave, legible = _texto(msg.key())
    cabeceras = {}
    for k, v in msg.headers() or []:
        cabeceras[k], ok = _texto(v)
        legible = legible and ok
    if not legible:
        cabeceras[ILEGIBLE] = "1"
    return MensajeInputDTO(
        topic=msg.topic(),
        particion=msg.partition(),
        offset=msg.offset(),
        clave=clave,
        valor=msg.value(),
        marca=datetime.fromtimestamp(marca_ms / 1000, UTC),
        cabeceras=cabeceras,
    )


def _rebobinar(consumidor: Consumer, mensajes: list[Message]) -> None:
    """Tras un fallo, vuelve al primer mensaje del lote en cada partición: sin esto, el siguiente consume()
    seguiría DESPUÉS del lote fallido y esos mensajes se perderían hasta reiniciar el proceso."""
    primeros: dict[tuple[str, int], int] = {}
    for m in mensajes:
        if not m.error():
            clave = (m.topic(), m.partition())
            primeros[clave] = min(primeros.get(clave, m.offset()), m.offset())
    for (topic, particion), offset in primeros.items():
        consumidor.seek(TopicPartition(topic, particion, offset))


def ejecutar(parar: threading.Event, consumidor: Consumer | None = None) -> None:
    a = ajustes()
    consumidor = consumidor or crear_consumidor()
    comprobar_topic(consumidor, a.topic_dlq)  # sin él, un mensaje venenoso no tendría dónde ir
    procesar = container.procesar_lote()  # el use case, montado por el composition root
    consumidor.subscribe([a.topic_movimientos, a.topic_membresias])
    espera = 1.0
    # closing(): al salir, consumidor.close() avisa al grupo, y sus particiones pasan a otro sin esperar
    with bucle_con_base_de_datos() as bucle, closing(consumidor):
        while not parar.is_set():
            mensajes = consumidor.consume(num_messages=500, timeout=1.0)
            if not mensajes:
                continue
            for m in mensajes:
                if m.error() and m.error().code() != KafkaError._PARTITION_EOF:
                    logger.error("Error de Kafka: %s", m.error())
            validos = [m for m in mensajes if not m.error()]
            if not validos:  # solo errores (el broker no responde): nada que aplicar ni que confirmar
                continue
            try:
                n = bucle.run(procesar.ejecutar(ProcesarLoteInputDTO(mensajes=[a_mensaje(m) for m in validos])))
            except EsquemaDesconocidoException:
                # Un formato nuevo que este servicio no entiende: parar en vez de saltárselo en silencio.
                # Se actualiza el servicio y, al volver, sigue por aquí (el offset no se ha confirmado).
                logger.exception("Mensaje con un esquema desconocido: el consumidor se detiene")
                raise
            except Exception:  # PostgreSQL caído, un bug…: nada confirmado ni en la BD ni en Kafka
                logger.exception("No se pudo aplicar el lote; reintento en %.0f s", espera)
                _rebobinar(consumidor, mensajes)
                parar.wait(espera)
                espera = min(espera * 2, 30)
                continue
            espera = 1.0
            try:
                consumidor.commit(asynchronous=False)  # DESPUÉS de confirmar en PostgreSQL
            except KafkaException as e:
                # Un rebalance a mitad, el broker caído… El lote ya está en PostgreSQL: si alguien lo relee (este
                # consumidor tras reiniciar, u otro que recibe la partición), la proyección es idempotente. No
                # hay que parar: el siguiente commit confirma también estos offsets.
                logger.warning("No se pudo confirmar el offset en Kafka: %s", e)
            logger.info("Aplicados %s eventos", n)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    telemetria.configurar("estadisticas-consumidor")
    parar = threading.Event()
    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, lambda *_: parar.set())
    ejecutar(parar)
```

Comparado con el `ejecutar()` del 85, el bucle es el mismo; cambian dos líneas:

- **`procesar = container.procesar_lote()`** al arrancar: el *use case* montado, en lugar de una función del mismo archivo.
- **`bucle.run(procesar.ejecutar(ProcesarLoteInputDTO(mensajes=[a_mensaje(m) for m in validos])))`**: cada mensaje se traduce a un `MensajeInputDTO`, y el *use case*, que es asíncrono, se ejecuta en el *event loop* del proceso.

**El bucle sigue siendo síncrono, y el *use case* es asíncrono.** confluent-kafka es síncrono: `consume()` espera mensajes en este hilo, y el proceso no tiene nada más que hacer mientras tanto, así que un *event loop* no le aportaría nada. El *use case* sí es asíncrono, porque es **el mismo** que usa cualquier otra entrada. `bucle_con_base_de_datos()` (en `sqlalchemy_setup.py`) abre **un** `asyncio.Runner` para todo el proceso e inicia el motor dentro: `bucle.run(...)` ejecuta un lote y vuelve, y entre un lote y otro el *pool* sigue abierto, con conexiones de ese mismo *loop*. `asyncio.run()` en cada lote crearía y cerraría un *event loop* (y un *pool*) cada vez. `closing(consumidor)` hace el `consumidor.close()` del `finally` del 85.

#### ¿Síncrono o asíncrono en el consumidor? Cómo se hace en las empresas

**La API, asíncrona.** A una API le llegan muchas peticiones a la vez, y casi todo su tiempo es esperar a la base de datos. El *event loop* solapa esas esperas: mientras una petición espera su *query*, atiende otra.

**Los *consumers* de Kafka, normalmente síncronos, con confluent-kafka.** Es la librería oficial (envuelve librdkafka), la más rápida y la que mejor soporta SASL, TLS y las *transactions* de Kafka. Un *consumer* procesa cada *partition* en orden, un mensaje (o un *batch*) detrás de otro, así que el *event loop* no tendría nada que solapar. La concurrencia sale de tener más procesos o más *pods*, como mucho uno por *partition*, y suelen vivir en un proceso aparte de la API, como en Gastos.

En la práctica se ven tres formas de juntarlo con el resto del código:

- **Todo síncrono en el *worker***: el *consumer* tiene sus propios *use cases* síncronos. Es lo más simple de leer, pero hay dos formas de abrir transacciones (una síncrona y otra asíncrona) y la lógica de negocio acaba duplicada o repartida.
- **Todo asíncrono**, con aiokafka o FastStream: es lo más coherente si el equipo lo tiene todo en `asyncio`, pero cambia de librería, y su soporte de seguridad y de *transactions* está menos maduro que el de confluent-kafka. En Gastos obligaría a rehacer el módulo 121 (SASL/SCRAM, TLS y ACLs).
- **La de Gastos**: el bucle síncrono con confluent-kafka y los mismos *use cases* asíncronos que usa la API, ejecutados con un `asyncio.Runner` por proceso. La lógica de negocio se escribe una sola vez, con una sola forma de abrir transacciones, y se conserva la librería más robusta para hablar con Kafka.

Se elige la tercera porque Gastos ya tenía resuelto el *consumer* con confluent-kafka (y su seguridad en el 121) y la API ya era asíncrona: así no se duplica ni un *use case*. La respuesta corta de entrevista: *"la API es asíncrona porque solapa muchas peticiones que esperan I/O; el consumer de Kafka es síncrono con confluent-kafka porque procesa cada partición en orden y escala con más procesos; los use cases son los mismos, asíncronos, y el consumer los ejecuta en un event loop propio".*

Y un detalle que cambia de sitio: **lo ilegible**. En el 85, la clave se lee con `decode(errors="replace")` y `aplicar()` la rechaza. Aquí `_texto()` tampoco lanza y, además, **marca** el mensaje con la cabecera `x-ilegible` si la clave o alguna cabecera no son UTF-8: `interpretar()` lo trata como mal formado (`EventoInvalidoException`) **antes** de mirar el *schema* (§5.6), y el *use case* lo aparca. Se hace en el *adapter* marcando, y no lanzando, porque un mensaje que no llega al *use case* tampoco llega a la *dead letter queue*: el lote se rebobinaría y volvería a fallar sin fin.

El resto del bucle es el del 85, también en los dos casos que no son del *use case*: un lote con solo errores de Kafka no se procesa ni se confirma (`if not validos: continue`), y un `commit()` de *offsets* que falla se registra y el bucle sigue (la proyección es *idempotent*).

Todo lo de Kafka sigue aquí y solo aquí: la configuración del `Consumer` (`enable.auto.commit: False`, `cooperative-sticky`), el `commit()` **después** del *use case*, `_rebobinar()` y el *backoff*. Y `main()` se queda igual: *logging*, telemetría, señales y `ejecutar(parar)`.

### 8.2 Los aparcados: un *adapter* de salida

```python
# estadisticas/infrastructure/messaging/aparcados_kafka.py — IAparcados con un topic de Kafka, la dead letter queue
# (módulo 85, ejercicio 3; aquí desde el 89)
#
# Un mensaje que NUNCA se va a poder aplicar bloquearía su partición para siempre (falla, se rebobina, vuelve a
# fallar…). Se aparca en otro topic, con el error y de dónde venía, y se sigue.
import logging

from confluent_kafka import Consumer, KafkaError, Producer

from estadisticas.application.ports.i_aparcados import IAparcados
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO

logger = logging.getLogger("estadisticas.consumidor")


def comprobar_topic(consumidor: Consumer, topic: str) -> None:
    """El topic de aparcados lo crea `manage.py crear_topics` (Django), con los demás: el consumidor lee y escribe,
    pero no crea topics. Si falta, mejor no arrancar que descubrirlo al aparcar el primer mensaje."""
    meta = consumidor.list_topics(topic, timeout=10).topics[topic]
    if meta.error is not None:  # UNKNOWN_TOPIC_OR_PART: no existe
        raise RuntimeError(f"Falta el topic {topic}: créalo con `manage.py crear_topics` ({meta.error})")


class AparcadosKafka(IAparcados):
    def __init__(self, servidores: str, topic: str):
        self.servidores = servidores
        self.topic = topic
        self._productor: Producer | None = None  # se crea al aparcar el primero: casi nunca hace falta
        self._fallos: list[KafkaError] = []  # las entregas que han fallado desde el último confirmar()

    def _producir(self) -> Producer:
        if self._productor is None:
            self._productor = Producer({"bootstrap.servers": self.servidores, "enable.idempotence": True})
        return self._productor

    def aparcar(self, mensaje: MensajeInputDTO, error: Exception) -> None:
        cabeceras = [(k, v.encode()) for k, v in mensaje.cabeceras.items()] + [
            ("error", repr(error)[:500].encode()),
            ("origen", f"{mensaje.topic}/{mensaje.particion}/{mensaje.offset}".encode()),
        ]
        self._producir().produce(
            self.topic, key=mensaje.clave.encode(), value=mensaje.valor, headers=cabeceras, on_delivery=self._entregado
        )
        logger.error("Mensaje aparcado %s/%s/%s: %r", mensaje.topic, mensaje.particion, mensaje.offset, error)

    def _entregado(self, error: KafkaError | None, _mensaje) -> None:
        if error is not None:  # demasiado grande, sin permiso, el topic borrado…
            self._fallos.append(error)

    def confirmar(self) -> None:
        # flush() devuelve cuántos quedan EN COLA. Un mensaje cuya entrega termina con error sale de la cola y no
        # cuenta: solo lo dice su on_delivery. Sin mirarlo, un aparcado perdido se daría por guardado
        pendientes = self._producir().flush(10)
        fallos, self._fallos = self._fallos, []
        if pendientes or fallos:
            raise RuntimeError(f"No se pudieron guardar los mensajes aparcados: {pendientes} sin entregar, {fallos}")
```

**`confirmar()` mira también las entregas que fallan.** `flush()` solo cuenta lo que queda **en cola**; una entrega que termina en error (demasiado grande, sin permiso, el *topic* borrado) sale de la cola y solo la dice su `on_delivery`. Por eso `confirmar()` mira las dos cosas, como el `_fallos_dlq` del 85. El contrato de `IAparcados.confirmar` ("si no están a salvo, lanza") lo cumple el *fake* en los tests de los *use cases*; que el *adapter* también lo cumple lo comprueba su propio test, sin Kafka, con un productor de mentira que falla como el de verdad:

```python
# estadisticas/tests/infrastructure/messaging/test_aparcados_kafka.py
"""El topic de aparcados sin Kafka (módulo 89): una entrega fallida no cuenta como "a salvo", y el consumidor no
arranca si el topic no existe."""

import threading
from datetime import UTC, datetime

import pytest
from confluent_kafka import KafkaError
from confluent_kafka.admin import ClusterMetadata, TopicMetadata

from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.infrastructure.consumer import consumidor_kafka
from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka, comprobar_topic

MENSAJE = MensajeInputDTO(
    topic="t", particion=0, offset=7, clave="1", valor=b"{", marca=datetime(2026, 10, 15, tzinfo=UTC),
    cabeceras={"version": "1"},
)  # fmt: skip


class ProductorQueFalla:
    """Como el de confluent_kafka: flush() devuelve cuántos quedan EN COLA, y una entrega que falla sale de la cola
    (0 pendientes): solo lo cuenta su on_delivery."""

    def __init__(self, error=None):
        self.error, self.entregas = error, []

    def produce(self, topic, key, value, headers, on_delivery):
        self.entregas.append(on_delivery)

    def flush(self, timeout):
        for avisar in self.entregas:
            avisar(self.error, None)
        self.entregas = []
        return 0


def test_una_entrega_fallida_hace_que_confirmar_lance():
    aparcados = AparcadosKafka("kafka:9092", "aparcados")
    aparcados._productor = ProductorQueFalla(KafkaError(KafkaError.MSG_SIZE_TOO_LARGE))
    aparcados.aparcar(MENSAJE, ValueError("JSON roto"))
    with pytest.raises(RuntimeError):  # el use case deshace el lote y lo repite: mejor eso que perderlo
        aparcados.confirmar()


def test_si_se_entrega_confirmar_no_lanza():
    aparcados = AparcadosKafka("kafka:9092", "aparcados")
    aparcados._productor = ProductorQueFalla()
    aparcados.aparcar(MENSAJE, ValueError("JSON roto"))
    aparcados.confirmar()


# ── El topic lo crea `manage.py crear_topics`; el consumidor solo comprueba que existe ──
class ConsumidorFake:
    """Lo que el consumidor usa al arrancar: list_topics() (los metadatos, como el broker) y subscribe()."""

    def __init__(self, existentes):
        self.existentes, self.suscrito = existentes, None

    def list_topics(self, topic, timeout):
        meta, cluster = TopicMetadata(), ClusterMetadata()
        meta.topic = topic
        if topic not in self.existentes:  # lo que responde el broker si no existe (y no los crea solo)
            meta.error = KafkaError(KafkaError.UNKNOWN_TOPIC_OR_PART)
        cluster.topics = {topic: meta}
        return cluster

    def subscribe(self, topics):
        self.suscrito = topics


def test_comprobar_topic_pasa_si_existe_y_lanza_si_no():
    comprobar_topic(ConsumidorFake({"estadisticas.aparcados"}), "estadisticas.aparcados")
    with pytest.raises(RuntimeError, match="crear_topics"):
        comprobar_topic(ConsumidorFake(set()), "estadisticas.aparcados")


def test_sin_el_topic_de_aparcados_el_consumidor_no_arranca():
    """Ni crea el topic ni empieza a leer: un mensaje venenoso no tendría dónde ir."""
    consumidor = ConsumidorFake({"gastos.movimientos", "gastos.membresias"})  # todos menos el de aparcados
    with pytest.raises(RuntimeError, match="estadisticas.aparcados"):
        consumidor_kafka.ejecutar(threading.Event(), consumidor)
    assert consumidor.suscrito is None
```

- **Lo mismo que `_productor_dlq`, `_fallos_dlq`, `comprobar_dlq` y `_aparcar` del 85**, como una clase que hereda de `IAparcados` y recibe su configuración del *composition root* en lugar de leer `ajustes()`. Mismas cabeceras (las originales + `error` + `origen`), misma clave, mismo valor.
- **El `Producer` se crea al aparcar el primero**: casi nunca hace falta, y crear uno abre conexiones con el *broker*.
- **`comprobar_topic`** lo llama el *consumer* al arrancar, con su propio `Consumer` (`list_topics`, sin `AdminClient`): el topic lo crea `manage.py crear_topics` en Django (85, ejercicio 3), con los demás. Si falta, el *consumer* no arranca: un mensaje venenoso no tendría dónde ir. Sus dos tests, en el mismo archivo, usan un `Consumer` falso que responde como el *broker* (`UNKNOWN_TOPIC_OR_PART`).

### 8.3 El *consumer group*: otro *adapter* de salida

```python
# estadisticas/infrastructure/messaging/grupo_kafka.py — IGrupoDeConsumidores con el AdminClient de Kafka, para
# reconstruir (módulos 85 y 89)
from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient

from estadisticas.application.ports.i_grupo_de_consumidores import IGrupoDeConsumidores
from estadisticas.domain.exceptions.consumidor_activo_exception import ConsumidorActivoException


class GrupoKafka(IGrupoDeConsumidores):
    def __init__(self, servidores: str, grupo: str):
        self.servidores = servidores
        self.grupo = grupo

    def olvidar(self) -> None:
        """Borra el grupo en Kafka: sin offsets guardados, `auto.offset.reset=earliest` lo pondrá a leer desde
        el principio de los topics compactados, que guardan el último estado de cada movimiento."""
        admin = AdminClient({"bootstrap.servers": self.servidores})
        try:
            admin.delete_consumer_groups([self.grupo], request_timeout=15)[self.grupo].result()
        except KafkaException as e:
            codigo = e.args[0].code()
            if codigo == KafkaError.NON_EMPTY_GROUP:  # Kafka no deja borrar un grupo con consumidores conectados
                raise ConsumidorActivoException("Para el consumidor antes de reconstruir") from e
            if codigo != KafkaError.GROUP_ID_NOT_FOUND:  # no existía: nada que olvidar
                raise
```

La primera mitad del `reconstruir()` del 85. `NON_EMPTY_GROUP` (hay un *consumer* conectado) se traduce a `ConsumidorActivoException`, del dominio; `GROUP_ID_NOT_FOUND` (nada que olvidar) no es un error.

### 8.4 El retraso del *consumer*

`retraso.py` (ejercicio 2 del 85) es una métrica que publica la API, así que va en `metrics/`, como los *gauges* del monolito. Solo cambia de carpeta, de *import* y de cabecera:

```diff
--- estadisticas/estadisticas/retraso.py   (módulo 85)
+++ estadisticas/estadisticas/infrastructure/metrics/retraso_consumidor.py   (módulo 89)
@@ -1,9 +1,8 @@
-"""Módulo 85, ejercicio 2: el retraso del consumidor (lag), medido DESDE FUERA del consumidor.
-
-Retraso de una partición = último offset escrito (high watermark) − último offset confirmado por el grupo.
-Lo mide la API, no el consumidor: si el consumidor se cae, es justo cuando el retraso crece, y un
-consumidor muerto no puede contar nada. Es lo mismo que enseña `kafka-consumer-groups.sh --describe`.
-"""
-
+# estadisticas/infrastructure/metrics/retraso_consumidor.py — el retraso del consumidor (lag), medido DESDE FUERA
+# del consumidor (módulo 85, ejercicio 2; aquí desde el 89)
+#
+# Retraso de una partición = último offset escrito (high watermark) − último offset confirmado por el grupo.
+# Lo mide la API, no el consumidor: si el consumidor se cae, es justo cuando el retraso crece, y un
+# consumidor muerto no puede contar nada. Es lo mismo que enseña `kafka-consumer-groups.sh --describe`.
 import logging
 
@@ -11,5 +10,5 @@ from confluent_kafka import ConsumerGroupTopicPartitions, TopicPartition
 from confluent_kafka.admin import AdminClient, OffsetSpec
 
-from .ajustes import ajustes
+from estadisticas.ajustes import ajustes
 
 logger = logging.getLogger(__name__)
```

---

## 9. Telemetría

```diff
--- estadisticas/estadisticas/telemetria.py   (módulo 85)
+++ estadisticas/estadisticas/infrastructure/telemetry/telemetria.py   (módulo 89)
@@ -1,10 +1,11 @@
-"""OpenTelemetry del servicio (módulo 85, sobre lo del 84). Apagado salvo con OTEL_ENABLED=true.
-
-Mismas variables estándar que Django (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo
-collector: en Grafana, una petición a Django y su procesamiento aquí aparecen en la misma traza.
-"""
-
+# estadisticas/infrastructure/telemetry/telemetria.py — OpenTelemetry del servicio (módulo 85, sobre lo del 84;
+# aquí desde el 89). Apagado salvo con OTEL_ENABLED=true.
+#
+# Mismas variables estándar que Django (OTEL_SERVICE_NAME, OTEL_EXPORTER_OTLP_ENDPOINT…) y el mismo collector: en
+# Grafana, una petición a Django y su procesamiento aquí aparecen en la misma traza.
 import logging
 import os
+
+from opentelemetry import trace
 
 logger = logging.getLogger(__name__)
@@ -23,5 +24,4 @@ def configurar(servicio: str, *, exportador=None, lector_met
     if not (activo() or exportador):
         return False
-    from opentelemetry import trace
     from opentelemetry.sdk.resources import SERVICE_NAME, Resource
     from opentelemetry.sdk.trace import TracerProvider
@@ -37,5 +37,5 @@ def configurar(servicio: str, *, exportador=None, lector_met
     trace.set_tracer_provider(proveedor)
 
-    # Métricas (ejercicio 2): se agregan en memoria y se envían cada OTEL_METRIC_EXPORT_INTERVAL ms
+    # Métricas (módulo 85, ejercicio 2): se agregan en memoria y se envían cada OTEL_METRIC_EXPORT_INTERVAL ms
     from opentelemetry import metrics
     from opentelemetry.sdk.metrics import MeterProvider
@@ -51,10 +51,8 @@ def configurar(servicio: str, *, exportador=None, lector_met
     from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
 
-    from .bd import motor
-
-    # Un span por consulta, como psycopg en Django: en el motor síncrono (el consumidor) y en cada motor asíncrono que
-    # se cree después (el de la API, en su lifespan: el instrumentor envuelve create_async_engine). skip_dep_check: la
-    # 0.66b1 declara sqlalchemy < 2.1 y, sin él, avisa y no instrumenta nada; con la 2.1 funciona (test_trazas.py)
-    SQLAlchemyInstrumentor().instrument(engine=motor(), skip_dep_check=True)
+    # Un span por consulta, como psycopg en Django: el instrumentor envuelve create_async_engine, y cada motor que se
+    # cree después (sqlalchemy_setup.iniciar(), al arrancar el proceso) sale instrumentado. skip_dep_check: la 0.66b1
+    # declara sqlalchemy < 2.1 y, sin él, avisa y no instrumenta nada; con la 2.1 funciona (test_trazas_otel.py)
+    SQLAlchemyInstrumentor().instrument(skip_dep_check=True)
     _configurado = True
     logger.info("OpenTelemetry activo")
```

- **El instrumentor de SQLAlchemy, sin motor**: `SQLAlchemyInstrumentor().instrument()` envuelve `create_engine` y `create_async_engine`, y cada motor que se cree **después** sale con un *span* por consulta. Como el motor asíncrono lo crea `iniciar()` al arrancar (después de `configurar()`), no hace falta pasárselo. Por dentro, el instrumentor se engancha a `engine.sync_engine`, el motor síncrono que lleva dentro el asíncrono. Por eso `sqlalchemy_setup.py` llama a `sqlalchemy_asyncio.create_async_engine` a través del módulo: un `from … import create_async_engine` guardaría la función de antes de envolverla. Lo comprueba `test_la_api_da_un_span_por_consulta` (§12.8).

Y el *adapter* de `ITrazas`, nuevo, en dos archivos (uno por clase):

```python
# estadisticas/infrastructure/telemetry/trazas_otel.py — ITrazas con OpenTelemetry: el span de cada mensaje
# (módulos 84, 85 y 89)
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import propagate, trace
from opentelemetry.trace import SpanKind

from estadisticas.application.ports.i_trazas import ITrazas
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.infrastructure.telemetry.traza_otel import TrazaOTel


class TrazasOTel(ITrazas):
    def __init__(self):
        self.tracer = trace.get_tracer("estadisticas.consumidor")

    @contextmanager
    def procesando(self, mensaje: MensajeInputDTO) -> Iterator[TrazaOTel]:
        # Este span cuelga del de publicación del relay, que cuelga de la petición que hizo el cambio
        with self.tracer.start_as_current_span(
            f"process {mensaje.topic}",
            context=propagate.extract(mensaje.cabeceras),
            kind=SpanKind.CONSUMER,
            attributes={
                "messaging.system": "kafka",
                "messaging.operation.type": "process",
                "messaging.destination.name": mensaje.topic,
                "messaging.destination.partition.id": str(mensaje.particion),
                "messaging.kafka.offset": mensaje.offset,
                "messaging.kafka.message.key": mensaje.clave,
            },
        ) as span:
            yield TrazaOTel(span)
```

```python
# estadisticas/infrastructure/telemetry/traza_otel.py — ITraza sobre un span de OpenTelemetry (módulo 89)
from opentelemetry.trace import Span

from estadisticas.application.ports.i_traza import ITraza
from estadisticas.domain.enums.resultado import Resultado


class TrazaOTel(ITraza):
    def __init__(self, span: Span):
        self.span = span

    def resultado(self, resultado: Resultado) -> None:
        self.span.set_attribute("estadisticas.resultado", resultado.value)
```

- **`TrazasOTel`** es el *span* que el 85 abría dentro de `_aplicar()`, con los mismos atributos (`messaging.*` de las convenciones semánticas) y el mismo nombre (`process <topic>`). `propagate.extract(mensaje.cabeceras)` saca el `traceparent` que puso el *relay* de Django: la traza sigue cruzando de Django a este servicio (módulo 84).
- **Un lote con un venenoso deja dos *spans* por mensaje** (sin ejecutar con Tempo; sale de leer el código): el primer pase abre uno por mensaje y, al llegar al venenoso, `_HayVenenososException` sale por dentro de `procesando()`, así que ese *span* acaba en error y los anteriores ya se cerraron diciendo `guardado`, aunque el lote se deshace. El segundo pase (un *savepoint* por mensaje) abre otro por mensaje, con el resultado de verdad. En Tempo, un lote de 500 con un venenoso son hasta 1.000 *spans*: los buenos son los del segundo pase. Es raro (solo con un venenoso) y se acepta; si molestara, el primer pase podría no abrir *spans* de mensaje.
- **El *tracer* se pide al construir el *adapter***: el *composition root* lo hace después de `configurar()`, así que ya es el del `TracerProvider` de verdad (y si no lo fuera, el *proxy tracer* de OpenTelemetry delega en el que se configure después).

---

## 10. La API: el *adapter* de entrada HTTP

![Una petición, capa por capa: app.py monta la v1, v1/router.py reúne los routers, el router traduce a un InputDTO; antes, Depends resuelve el hogar permitido y monta el use case con su unidad de trabajo y su reloj; el use case pide los datos al query service y la vuelta pasa por el OutputDTO y el schema](img/89-peticion.svg)

### 10.1 Las dependencias: quién llama y a qué hogar

```python
# estadisticas/infrastructure/api/dependencies/usuario_actual.py — quién llama: el JWT de Django (módulos 85 y 89)
#
# Autenticación con el MISMO JWT que emite Django: el servicio comprueba la firma con la pública de Django y saca el
# usuario del token, sin llamar a Django. La clave se pide al composition root con Depends.
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from estadisticas.infrastructure import container

bearer = HTTPBearer(auto_error=False)


def usuario_actual(
    credenciales: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    clave: Annotated[str, Depends(container.clave_jwt)],
    emisor: Annotated[str, Depends(container.emisor_jwt)],
) -> int:
    no_autenticado = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Credenciales no válidas", {"WWW-Authenticate": "Bearer"}
    )
    if credenciales is None:
        raise no_autenticado
    try:
        datos = jwt.decode(
            credenciales.credentials,
            clave,
            algorithms=["RS256"],  # SIEMPRE la lista explícita: nunca aceptar el algoritmo que diga el token
            audience="gastos-estadisticas",  # un token para otra API no sirve aquí
            issuer=emisor,
            options={"require": ["exp", "iss", "aud", "user_id", "token_type"]},
        )
    except jwt.InvalidTokenError as e:  # firma mala, caducado, mal formado…
        raise no_autenticado from e
    if datos["token_type"] != "access":  # un refresh token no sirve para llamar a la API
        raise no_autenticado
    return int(datos["user_id"])
```

```python
# estadisticas/infrastructure/api/dependencies/hogar_permitido.py — el hogar de la URL, si quien llama es miembro
# (módulos 36, 85 y 89)
#
# Como HogarDesdeUrlMixin en el monolito: la autorización es del adapter de entrada y va ANTES que nada (también
# antes de validar los query params del endpoint).
from contextlib import AbstractAsyncContextManager
from typing import Annotated

from fastapi import Depends, HTTPException, status

from estadisticas.domain.repositories.i_membresia_query_service import IMembresiaQueryService
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.usuario_actual import usuario_actual


async def hogar_permitido(
    hogar_id: int,
    usuario: Annotated[int, Depends(usuario_actual)],
    membresias: Annotated[
        AbstractAsyncContextManager[IMembresiaQueryService], Depends(container.membresia_query_service)
    ],
) -> int:
    async with membresias as m:  # su transacción, solo para esta comprobación
        es_miembro = await m.es_miembro(hogar_id, usuario)
    if not es_miembro:  # 404 y no 403: no revelar que el hogar existe (módulo 36)
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontrado")
    return hogar_id


Hogar = Annotated[int, Depends(hogar_permitido)]
```

- **`usuario_actual` y `hogar_permitido` son los del 85**, con dos cambios: la clave del JWT llega por `Depends(container.clave_jwt)` en lugar de leer `ajustes()` (así, cuando el 90 la descargue del JWKS de Django, solo cambia el *container*), y "¿es miembro?" se pregunta a `IMembresiaQueryService`, que también da el *container*.
- **La autorización es del *adapter* de entrada**, como `HogarDesdeUrlMixin` en el monolito, y **va antes que nada**: FastAPI resuelve las dependencias de un *endpoint* antes de validar sus *query params*, así que un no miembro recibe 404 aunque pida `meses=37` (que a un miembro le daría 422). Comprobado con el `TestClient`: `no miembro, meses=37: 404 {'detail': 'No encontrado'}`.
- **`Hogar`** es un alias `Annotated[int, Depends(hogar_permitido)]`: los *endpoints* lo declaran como parámetro. `hogar_permitido` es `async def` y no está dentro de un *use case*: `container.membresia_query_service()` le da el *query service* **con su propia unidad de trabajo**, y `async with membresias as m:` abre la transacción solo para esa consulta. Al salir, la conexión vuelve al *pool* antes de que empiece el *use case*. `usuario_actual` sigue siendo `def`: solo comprueba una firma, sin I/O, y FastAPI la ejecuta en su *threadpool*.

### 10.2 Los *routers* y los *schemas*

Un *endpoint* por archivo en `routers/`, como una *view* por archivo en Django:

```python
# estadisticas/infrastructure/api/v1/routers/tendencia_router.py — GET /hogares/{hogar_id}/tendencia (módulos 85
# y 89)
#
# Solo traduce: parámetros → InputDTO → use case (del container, con Depends) → schema. Nada de SQL ni de fechas.
# OJO: el nombre de la función y su docstring son el operationId, el summary y la descripción del esquema OpenAPI
# (un cambio aquí cambia el contrato).
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.application.obtener_tendencia_use_case.dtos.obtener_tendencia_input_dto import (
    ObtenerTendenciaInputDTO,
)
from estadisticas.application.obtener_tendencia_use_case.i_obtener_tendencia_use_case import IObtenerTendenciaUseCase
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.hogar_permitido import Hogar
from estadisticas.infrastructure.api.v1.parametros import Meses
from estadisticas.infrastructure.api.v1.schemas.tendencia_schema import Tendencia

router = APIRouter()


@router.get("/hogares/{hogar_id}/tendencia", response_model=Tendencia)
async def tendencia(
    hogar_id: Hogar,
    caso: Annotated[IObtenerTendenciaUseCase, Depends(container.obtener_tendencia)],
    meses: Meses = 12,
    hasta: str | None = None,
) -> Tendencia:
    """Gastos, ingresos y ahorro de los últimos `meses` (incluido el de `hasta`, por defecto el actual)."""
    dto = await caso.ejecutar(ObtenerTendenciaInputDTO(hogar_id=hogar_id, meses=meses, hasta=hasta))
    return Tendencia.model_validate(dto, from_attributes=True)
```

- **Cada *endpoint* traduce**: parámetros → InputDTO → `caso.ejecutar(...)` → *schema*. Nada de SQL ni de fechas.
- **El *use case* llega por `Depends(container.obtener_tendencia)`**, tipado con su interfaz. Es un parámetro nuevo, pero no cambia el esquema: una dependencia sin parámetros de *request* no aparece en OpenAPI.
- **Los nombres de las funciones y sus *docstrings* no cambian**: son el `operationId` (`tendencia_estadisticas_v1_hogares__hogar_id__tendencia_get`), el `summary` y la `description` del esquema. El prefijo que pone `app.py` al montar la v1 entra en el `operationId` igual que antes entraba el del `APIRouter`.

Los otros tres, igual:

```python
# estadisticas/infrastructure/api/v1/routers/dias_semana_router.py — GET /hogares/{hogar_id}/dias-semana (módulos 85
# y 89)
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.application.obtener_dias_semana_use_case.dtos.obtener_dias_semana_input_dto import (
    ObtenerDiasSemanaInputDTO,
)
from estadisticas.application.obtener_dias_semana_use_case.i_obtener_dias_semana_use_case import (
    IObtenerDiasSemanaUseCase,
)
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.hogar_permitido import Hogar
from estadisticas.infrastructure.api.v1.parametros import Meses
from estadisticas.infrastructure.api.v1.schemas.dias_semana_schema import DiasSemana

router = APIRouter()


@router.get("/hogares/{hogar_id}/dias-semana", response_model=DiasSemana)
async def dias_semana(
    hogar_id: Hogar,
    caso: Annotated[IObtenerDiasSemanaUseCase, Depends(container.obtener_dias_semana)],
    meses: Meses = 6,
    hasta: str | None = None,
) -> DiasSemana:
    """Cuánto se gasta de media cada día de la semana: total de ese día ÷ cuántos hubo en el periodo."""
    dto = await caso.ejecutar(ObtenerDiasSemanaInputDTO(hogar_id=hogar_id, meses=meses, hasta=hasta))
    return DiasSemana.model_validate(dto, from_attributes=True)
```

```python
# estadisticas/infrastructure/api/v1/routers/sin_revisar_router.py — GET /hogares/{hogar_id}/sin-revisar (módulo 85,
# ejercicio 4; aquí desde el 89)
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.application.obtener_sin_revisar_use_case.dtos.obtener_sin_revisar_input_dto import (
    ObtenerSinRevisarInputDTO,
)
from estadisticas.application.obtener_sin_revisar_use_case.i_obtener_sin_revisar_use_case import (
    IObtenerSinRevisarUseCase,
)
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.hogar_permitido import Hogar
from estadisticas.infrastructure.api.v1.parametros import Meses
from estadisticas.infrastructure.api.v1.schemas.sin_revisar_schema import SinRevisar

router = APIRouter()


@router.get("/hogares/{hogar_id}/sin-revisar", response_model=SinRevisar)
async def sin_revisar(
    hogar_id: Hogar,
    caso: Annotated[IObtenerSinRevisarUseCase, Depends(container.obtener_sin_revisar)],
    meses: Meses = 6,
    hasta: str | None = None,
) -> SinRevisar:
    """Cuántos movimientos (y cuánto gasto) quedan por revisar, mes a mes: lo que trajo la IA o el banco."""
    dto = await caso.ejecutar(ObtenerSinRevisarInputDTO(hogar_id=hogar_id, meses=meses, hasta=hasta))
    return SinRevisar.model_validate(dto, from_attributes=True)
```

```python
# estadisticas/infrastructure/api/v1/routers/salud_router.py — GET /salud, para el healthcheck del Dockerfile
# (módulos 85 y 89). Fuera del esquema OpenAPI.
from contextlib import AbstractAsyncContextManager
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.infrastructure import container

router = APIRouter()


@router.get("/salud", include_in_schema=False)
async def salud(
    progreso: Annotated[AbstractAsyncContextManager[IProgresoQueryService], Depends(container.progreso_query_service)],
) -> dict:
    async with progreso as p:
        return {"bd": "ok", "ultimo_evento": await p.ultimo_evento()}  # si PostgreSQL no responde, un 500
```

`salud` está fuera del esquema (`include_in_schema=False`) y no tiene reglas: comprueba la conexión y lee el último evento con su *query service*, como el `health.py` de core en el monolito.

Los *schemas*, uno por archivo, con los nombres, campos y comentarios del 85 (los comentarios no llegan al esquema; un *docstring* sí):

```python
# estadisticas/infrastructure/api/v1/schemas/mes_schema.py (módulos 85 y 89)
#
# Un schema de la API: el equivalente FastAPI de un serializer de DRF. El nombre de la clase es el del esquema en
# OpenAPI (components/schemas/Mes): por eso no lleva sufijo, como el modelo de Django. Sin docstring: iría al
# esquema como "description".
from decimal import Decimal

from pydantic import BaseModel


class Mes(BaseModel):
    mes: str  # "2026-10"
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal
```

```python
# estadisticas/infrastructure/api/v1/schemas/tendencia_schema.py (módulos 85 y 89)
from datetime import datetime

from pydantic import BaseModel

from estadisticas.infrastructure.api.v1.schemas.mes_schema import Mes


class Tendencia(BaseModel):
    hogar_id: int
    # Cuándo se publicó el último cambio que ya está aplicado. El servicio va unos instantes por detrás de
    # Django (consistencia eventual): la interfaz puede decir "datos de hace X segundos"
    ultimo_evento: datetime | None
    meses: list[Mes]
```

Los otros cuatro (`DiaSemana`, `DiasSemana`, `MesSinRevisar`, `SinRevisar`) son iguales en forma; están en el *commit*. Y el parámetro común:

```python
# estadisticas/infrastructure/api/v1/parametros.py — query params comunes de la v1 (módulos 85 y 89)
from typing import Annotated

from fastapi import Query

Meses = Annotated[int, Query(ge=1, le=36)]
```

### 10.3 El *exception handler*

```python
# estadisticas/infrastructure/api/exceptions/mes_mal_formado_handler.py — MesMalFormadoException → 422 (módulo 89)
#
# El exception handler de FastAPI que traduce una excepción del dominio a HTTP (en el monolito, el de DRF en
# core/infrastructure/api/exceptions). El único mes que llega de la API es el parámetro `hasta`.
from fastapi import Request, status
from fastapi.responses import JSONResponse

from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException


async def mes_mal_formado(request: Request, exc: MesMalFormadoException) -> JSONResponse:
    return JSONResponse({"detail": "hasta: formato AAAA-MM"}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)
```

La misma respuesta que el `HTTPException(422, "hasta: formato AAAA-MM")` del 85: `{"detail": ...}` con el mismo *status*. Un *exception handler* es la forma de FastAPI de traducir una excepción del dominio a HTTP sin que el *use case* sepa de HTTP (en el monolito, el *exception handler* de DRF de core).

### 10.4 El router de la v1 y la aplicación

```python
# estadisticas/infrastructure/api/v1/router.py — la versión 1 de la API: lo que consulta Angular (módulos 85 y 89)
#
# El equivalente del urls.py de una app de Django: reúne los routers de routers/ (uno por endpoint) y nada más.
# app.py lo monta con su prefijo.
from fastapi import APIRouter

from estadisticas.infrastructure.api.v1.routers import (
    dias_semana_router,
    salud_router,
    sin_revisar_router,
    tendencia_router,
)

router = APIRouter()
router.include_router(salud_router.router)
router.include_router(tendencia_router.router)
router.include_router(dias_semana_router.router)
router.include_router(sin_revisar_router.router)
```

```python
# estadisticas/infrastructure/api/app.py — la aplicación FastAPI: el router principal (módulos 85 y 89)
#
# Como config/api_v1.py en el monolito, solo MONTA: la telemetría, cada versión de la API con su prefijo y los
# exception handlers. Ni un endpoint.
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from estadisticas.ajustes import ajustes
from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
from estadisticas.infrastructure.api.exceptions.mes_mal_formado_handler import mes_mal_formado
from estadisticas.infrastructure.api.v1.router import router as v1
from estadisticas.infrastructure.database.sql import sqlalchemy_setup
from estadisticas.infrastructure.metrics.retraso_consumidor import registrar_metrica
from estadisticas.infrastructure.telemetry import telemetria


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    """El motor asíncrono nace con la aplicación, dentro de su event loop, y se cierra con ella."""
    sqlalchemy_setup.iniciar()
    yield
    await sqlalchemy_setup.cerrar()


def crear_app() -> FastAPI:
    if telemetria.configurar("estadisticas-api"):
        registrar_metrica()  # módulo 85, ejercicio 2: el retraso del consumidor, medido desde la API
    app = FastAPI(
        title="Estadísticas de Gastos",
        version="1.0",
        # En producción, sin documentación ni esquema públicos (Django tampoco publica el suyo)
        docs_url="/estadisticas/docs" if ajustes().publicar_docs else None,
        openapi_url="/estadisticas/openapi.json" if ajustes().publicar_docs else None,
        redoc_url=None,
        lifespan=ciclo_de_vida,
    )
    # El mismo prefijo en desarrollo y detrás de Caddy: sin reescribir rutas. Una v2 sería otro router en api/v2
    app.include_router(v1, prefix="/estadisticas/v1")
    app.add_exception_handler(MesMalFormadoException, mes_mal_formado)
    telemetria.instrumentar_api(app)
    return app
```

- **`ciclo_de_vida` es el *lifespan***: `sqlalchemy_setup.iniciar()` crea el motor asíncrono al arrancar, dentro del *event loop* de uvicorn, y `await sqlalchemy_setup.cerrar()` cierra las conexiones del *pool* al parar. Es lo que hacía el *lifespan* de `api.py` en el 85, ahora en su sitio.
- **Los *routers* son `async def`** y esperan al *use case* con `await caso.ejecutar(...)`: nada bloquea el *event loop*.
- **`v1/router.py` es el `urls.py` de la app**: reúne los *routers* de la versión, sin lógica.
- **`app.py` es el router principal**, como `config/api_v1.py`: monta cada versión con su prefijo, registra los *handlers* y nada más. Una *factory* (`crear_app()`) en lugar de un `app` creado al importar: se lee de arriba abajo (telemetría, aplicación, *routers*, *handlers*, instrumentación). Mismo `title`, `version`, `docs_url` y `openapi_url` (los dos últimos, solo si `publicar_docs`: en producción no).
- **Un router por versión**, y no una carpeta `api_v1/` común: aquí hay un solo *bounded context*, pero si el servicio creciera, cada contexto traería su `api/v1/` y `app.py` los montaría (módulo 87, §3.13).

---

## 11. El *composition root* y los puntos de entrada

### 11.1 `infrastructure/container.py`

```python
# estadisticas/infrastructure/container.py — composition root del servicio de estadísticas (módulo 89)
#
# El ÚNICO sitio que sabe qué implementación va detrás de cada interfaz y de dónde sale cada cosa (configuración,
# sesiones, reloj). Una función por use case, como en el monolito (módulo 87), con la interfaz como tipo de
# retorno. La usan los tres adapters de entrada:
#
# - la API, con Depends: `Depends(container.obtener_tendencia)`. Las funciones de los use cases de consulta piden a
#   su vez su reloj con Depends, así que FastAPI monta el use case de cada petición (y en un test se cambia una pieza
#   con app.dependency_overrides[container.reloj]);
# - el consumidor de Kafka, que pide container.procesar_lote() al arrancar;
# - el comando de reconstruir, que pide container.reconstruir_proyeccion().
#
# Cada use case recibe su unidad de trabajo (UnidadDeTrabajoSQL) con la lista de SUS repositories: al empezar la
# transacción, ella les da la sesión. Nada de sesiones por petición: la transacción es del use case.
#
# Funciones y no un framework de DI: montar un use case cuesta microsegundos y se lee de un vistazo. En un test con
# base de datos, una pieza se cambia con monkeypatch.setattr(container, "MovimientoCommandRepositorySQL", …).
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated

from fastapi import Depends

from estadisticas.ajustes import ajustes
from estadisticas.application.obtener_dias_semana_use_case.i_obtener_dias_semana_use_case import (
    IObtenerDiasSemanaUseCase,
)
from estadisticas.application.obtener_dias_semana_use_case.obtener_dias_semana_use_case import (
    ObtenerDiasSemanaUseCase,
)
from estadisticas.application.obtener_sin_revisar_use_case.i_obtener_sin_revisar_use_case import (
    IObtenerSinRevisarUseCase,
)
from estadisticas.application.obtener_sin_revisar_use_case.obtener_sin_revisar_use_case import (
    ObtenerSinRevisarUseCase,
)
from estadisticas.application.obtener_tendencia_use_case.i_obtener_tendencia_use_case import IObtenerTendenciaUseCase
from estadisticas.application.obtener_tendencia_use_case.obtener_tendencia_use_case import ObtenerTendenciaUseCase
from estadisticas.application.ports.i_reloj import IReloj
from estadisticas.application.procesar_lote_use_case.i_procesar_lote_use_case import IProcesarLoteUseCase
from estadisticas.application.procesar_lote_use_case.procesar_lote_use_case import ProcesarLoteUseCase
from estadisticas.application.reconstruir_proyeccion_use_case.i_reconstruir_proyeccion_use_case import (
    IReconstruirProyeccionUseCase,
)
from estadisticas.application.reconstruir_proyeccion_use_case.reconstruir_proyeccion_use_case import (
    ReconstruirProyeccionUseCase,
)
from estadisticas.domain.enums.topic import Topic
from estadisticas.domain.repositories.i_membresia_query_service import IMembresiaQueryService
from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService
from estadisticas.infrastructure.clock.reloj_sistema import RelojSistema
from estadisticas.infrastructure.database.repositories.membresia_command_repository_sql import (
    MembresiaCommandRepositorySQL,
)
from estadisticas.infrastructure.database.repositories.membresia_query_service_sql import MembresiaQueryServiceSQL
from estadisticas.infrastructure.database.repositories.movimiento_command_repository_sql import (
    MovimientoCommandRepositorySQL,
)
from estadisticas.infrastructure.database.repositories.movimiento_query_service_sql import MovimientoQueryServiceSQL
from estadisticas.infrastructure.database.repositories.progreso_command_repository_sql import (
    ProgresoCommandRepositorySQL,
)
from estadisticas.infrastructure.database.repositories.progreso_query_service_sql import ProgresoQueryServiceSQL
from estadisticas.infrastructure.database.sql.repositories.i_database_repository_sql import IDatabaseRepositorySQL
from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import UnidadDeTrabajoSQL
from estadisticas.infrastructure.messaging.aparcados_kafka import AparcadosKafka
from estadisticas.infrastructure.messaging.grupo_kafka import GrupoKafka
from estadisticas.infrastructure.telemetry.trazas_otel import TrazasOTel


# ── Lo que viene de fuera (dependencias de FastAPI) ──
def reloj() -> IReloj:
    return RelojSistema(ajustes().zona_horaria)  # "hoy" en la zona del proyecto, no en la del contenedor (UTC)


Reloj = Annotated[IReloj, Depends(reloj)]


def clave_jwt() -> str:
    return ajustes().jwt_public_key.replace("\\n", "\n")  # la pública: verifica, no firma


def emisor_jwt() -> str:
    return ajustes().jwt_issuer


# ── Query services que usa la API fuera de un use case (el permiso por hogar y la salud) ──
@asynccontextmanager
async def _con_su_transaccion[T: IDatabaseRepositorySQL](servicio: T) -> AsyncIterator[T]:
    """El servicio, con una unidad de trabajo solo para él: quien lo usa la abre y la cierra con `async with`, y la
    transacción no se queda abierta el resto de la petición."""
    async with UnidadDeTrabajoSQL(servicio):
        yield servicio


def membresia_query_service() -> AbstractAsyncContextManager[IMembresiaQueryService]:
    return _con_su_transaccion(MembresiaQueryServiceSQL())


def progreso_query_service() -> AbstractAsyncContextManager[IProgresoQueryService]:
    return _con_su_transaccion(ProgresoQueryServiceSQL())


# ── Los use cases de consulta (la API) ──
def obtener_tendencia(r: Reloj) -> IObtenerTendenciaUseCase:
    movimientos, progreso = MovimientoQueryServiceSQL(), ProgresoQueryServiceSQL()
    return ObtenerTendenciaUseCase(
        uow=UnidadDeTrabajoSQL(movimientos, progreso), movimientos=movimientos, progreso=progreso, reloj=r
    )


def obtener_dias_semana(r: Reloj) -> IObtenerDiasSemanaUseCase:
    movimientos, progreso = MovimientoQueryServiceSQL(), ProgresoQueryServiceSQL()
    return ObtenerDiasSemanaUseCase(
        uow=UnidadDeTrabajoSQL(movimientos, progreso), movimientos=movimientos, progreso=progreso, reloj=r
    )


def obtener_sin_revisar(r: Reloj) -> IObtenerSinRevisarUseCase:
    movimientos, progreso = MovimientoQueryServiceSQL(), ProgresoQueryServiceSQL()
    return ObtenerSinRevisarUseCase(
        uow=UnidadDeTrabajoSQL(movimientos, progreso), movimientos=movimientos, progreso=progreso, reloj=r
    )


# ── Los use cases de comando (el consumidor y los comandos) ──
def procesar_lote() -> IProcesarLoteUseCase:
    a = ajustes()
    movimientos, membresias = MovimientoCommandRepositorySQL(), MembresiaCommandRepositorySQL()
    progreso = ProgresoCommandRepositorySQL()
    return ProcesarLoteUseCase(
        uow=UnidadDeTrabajoSQL(movimientos, membresias, progreso),  # los tres, en la misma transacción
        movimientos=movimientos,
        membresias=membresias,
        progreso=progreso,
        aparcados=AparcadosKafka(a.kafka_bootstrap_servers, a.topic_dlq),
        trazas=TrazasOTel(),
        topics={a.topic_movimientos: Topic.MOVIMIENTOS, a.topic_membresias: Topic.MEMBRESIAS},
    )


def reconstruir_proyeccion() -> IReconstruirProyeccionUseCase:
    a = ajustes()
    movimientos, membresias = MovimientoCommandRepositorySQL(), MembresiaCommandRepositorySQL()
    progreso = ProgresoCommandRepositorySQL()
    return ReconstruirProyeccionUseCase(
        grupo=GrupoKafka(a.kafka_bootstrap_servers, a.kafka_grupo),
        uow=UnidadDeTrabajoSQL(movimientos, membresias, progreso),
        movimientos=movimientos,
        membresias=membresias,
        progreso=progreso,
    )
```

- **Es el único archivo que conoce a la vez los *use cases* y los *adapters* concretos.** Los *routers* le piden sus *use cases* (y él pide a FastAPI el reloj); el *consumer*, `procesar_lote()`; el comando, `reconstruir_proyeccion()`.
- **Cada *use case*, su `UnidadDeTrabajoSQL` con la lista de sus repositorios**: `UnidadDeTrabajoSQL(movimientos, membresias, progreso)`. Al empezar la transacción, ella les da la sesión; nada más sabe quién es quién.
- **Ni sesiones ni motores aquí**: el motor lo inicia quien arranca el proceso, y la sesión la abre la unidad de trabajo cuando el *use case* empieza. El *consumer* monta `ProcesarLoteUseCase` una vez al arrancar y lo usa en cada lote; cada `ejecutar()` abre su transacción.
- **`membresia_query_service()` y `progreso_query_service()`** (los que usa la API fuera de un *use case*) devuelven un `async with`: el *query service* con una unidad de trabajo solo para él (`_con_su_transaccion`).
- **Lee `ajustes()` al montar**, no al importar: los tests de Kafka cambian los nombres de los *topics* con `monkeypatch` antes de arrancar el *consumer*, y el *use case* los recibe ya cambiados.
- **Las clases de los *adapters* se importan con su nombre** a nivel de módulo: es lo que permite `monkeypatch.setattr(container, "AparcadosKafka", …)` en un test.

El reloj que monta `reloj()` es el único *adapter* de salida que falta por ver:

```python
# estadisticas/infrastructure/clock/reloj_sistema.py — IReloj con el reloj del sistema (módulo 89)
from datetime import date, datetime
from zoneinfo import ZoneInfo

from estadisticas.application.ports.i_reloj import IReloj


class RelojSistema(IReloj):
    def __init__(self, zona: str, ahora=datetime.now):  # `ahora`: para el test, que no puede esperar a medianoche
        self.zona, self._ahora = ZoneInfo(zona), ahora

    def hoy(self) -> date:
        return self._ahora(self.zona).date()  # no date.today(): esa es la del contenedor (UTC)
```

- **`RelojSistema` recibe la zona** (`ajustes().zona_horaria`, la del 85): el contenedor va en UTC, y con `date.today()` el mes cambiaría dos horas tarde (entre las 00:00 y las 02:00 de Madrid, "hoy" sería ayer). Es el `hoy()` del `api.py` del 85, detrás de `IReloj`.
- **El parámetro `ahora`** es para su test (`tests/infrastructure/clock/test_reloj_sistema.py`), que no puede esperar a medianoche: le pasa un instante fijo (el 31 de octubre a las 23:30 UTC, que en Madrid ya es 1 de noviembre).

### 11.2 Los puntos de entrada y el comando

```python
# estadisticas/api.py — punto de entrada de la API: `uvicorn estadisticas.api:app` (el CMD del Dockerfile, módulo 85)
#
# El código está en infrastructure/api (módulo 89). Este archivo solo existe para que el comando no cambie.
import logging

from estadisticas.infrastructure.api.app import crear_app

# Los logs del servicio. uvicorn configura solo los suyos (uvicorn, uvicorn.access, sin propagar): sin esto, un INFO de
# estadisticas.* no saldría por ningún sitio. Antes de crear la app, que ya escribe alguno ("OpenTelemetry activo")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = crear_app()
```

`api.py` configura también los *logs* del proceso, como en el 85 y antes de `crear_app()`: uvicorn configura solo sus propios *loggers*, y sin esa línea los INFO de `estadisticas.*` no salen por ningún sitio.

```python
# estadisticas/consumidor.py — punto de entrada del consumidor de Kafka: `python -m estadisticas.consumidor`
# (compose.prod.yaml, módulo 85)
#
# El código está en infrastructure/consumer/consumidor_kafka.py (módulo 89). Este archivo solo existe para que el
# comando no cambie.
from estadisticas.infrastructure.consumer.consumidor_kafka import main

if __name__ == "__main__":
    main()
```

```python
# estadisticas/reconstruir.py — punto de entrada para reconstruir la proyección: `python -m estadisticas.reconstruir
# --si` (módulo 85)
#
# El código está en infrastructure/cli/reconstruir_cli.py (módulo 89). Este archivo solo existe para que el comando
# no cambie.
from estadisticas.infrastructure.cli.reconstruir_cli import main

if __name__ == "__main__":
    main()
```

```python
# estadisticas/infrastructure/cli/reconstruir_cli.py — el adapter de línea de comandos del use case
# ReconstruirProyeccionUseCase (módulos 85 y 89), como un management command de Django
"""Reconstruir la proyección desde cero (módulo 85): `python -m estadisticas.reconstruir --si`.

Con el consumidor PARADO: olvida hasta dónde había leído el grupo y vacía las tablas; al arrancar, el consumidor
relee los topics desde el principio.
"""

import argparse
import asyncio
import sys

from estadisticas.domain.exceptions.consumidor_activo_exception import ConsumidorActivoException
from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.sql import sqlalchemy_setup


async def reconstruir() -> None:
    sqlalchemy_setup.iniciar()
    try:
        await container.reconstruir_proyeccion().ejecutar()
    finally:
        await sqlalchemy_setup.cerrar()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--si", action="store_true", help="Confirmo que quiero vaciar la base de datos del servicio")
    if not p.parse_args().si:
        sys.exit("Vacía la base de datos del servicio. Para hacerlo: --si")
    try:
        asyncio.run(reconstruir())
    except ConsumidorActivoException as e:
        sys.exit(str(e))
    print("Hecho. Arranca el consumidor: leerá los topics desde el principio.")
```

`reconstruir_cli.py` es el *adapter* de línea de comandos (como un *management command* de Django): `argparse`, el `--si` de confirmación y `ConsumidorActivoException` → un mensaje y código de salida 1. La primera línea de su *docstring* sigue siendo la descripción de `--help`: la salida de `python -m estadisticas.reconstruir --help` es idéntica a la del 85.

### 11.3 Alembic

`migraciones/env.py` toma las tablas de la puerta de entrada (§7.2) y el motor de su sitio:

```diff
diff --git a/estadisticas/migraciones/env.py b/estadisticas/migraciones/env.py
--- a/estadisticas/migraciones/env.py
+++ b/estadisticas/migraciones/env.py
@@ -4,6 +4,7 @@ from alembic import context
 
 from estadisticas.ajustes import ajustes
-from estadisticas.bd import Base, motor
+from estadisticas.infrastructure.database.metadata import metadata
+from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor
 
 config = context.config
-target_metadata = Base.metadata  # para `alembic revision --autogenerate`
+target_metadata = metadata  # para `alembic revision --autogenerate`
```

---

## 12. Los tests, en espejo

```text
tests/
├── application/
│   ├── test_obtener_dias_semana_use_case.py
│   ├── test_procesar_lote_use_case.py
│   └── test_reconstruir_proyeccion_use_case.py
├── domain/
│   ├── services/
│   │   ├── test_interpretacion.py
│   │   └── test_medias_por_dia.py
│   └── vo/
│       ├── test_mes.py
│       └── test_periodo.py
├── fakes/
│   ├── aparcados_fake.py
│   ├── grupo_de_consumidores_fake.py
│   ├── membresia_command_repository_fake.py
│   ├── memoria.py
│   ├── movimiento_command_repository_fake.py
│   ├── movimiento_query_service_fake.py
│   ├── mundo.py
│   ├── progreso_command_repository_fake.py
│   ├── progreso_query_service_fake.py
│   ├── reloj_fake.py
│   ├── traza_fake.py
│   ├── trazas_fake.py
│   └── unidad_de_trabajo_fake.py
└── infrastructure/
    ├── api/
    │   └── v1/
    │       └── test_api.py
    ├── clock/
    │   └── test_reloj_sistema.py
    ├── consumer/
    │   └── test_consumidor_kafka.py
    ├── database/
    │   ├── models/
    │   │   └── test_migraciones.py
    │   ├── repositories/
    │   │   └── test_command_repositories.py
    │   ├── test_aurora_iam.py
    │   └── test_procesar_lote_sql.py
    ├── messaging/
    │   └── test_aparcados_kafka.py
    ├── telemetry/
    │   └── test_trazas_otel.py
    └── conftest.py
```

| Carpeta | Qué prueba | PostgreSQL | Kafka | Tests |
|---|---|---|---|---|
| `tests/domain/{services,vo}` | `interpretar()`, las medias, `Mes`, `Periodo` | No | No | 29 |
| `tests/application` | `ProcesarLoteUseCase`, `ReconstruirProyeccionUseCase` y `ObtenerDiasSemanaUseCase` con *fakes* | No | No | 12 |
| `tests/fakes` | Un *fake* por interfaz (heredan de ella), `Memoria` y `Mundo` | — | — | — |
| `tests/infrastructure` | *Contract tests* (8, contra las dos implementaciones: 16), el *use case* con SQL, la API, el *consumer*, las trazas, las migraciones, el motor con IAM y dos *adapters* que se prueban sin nada de fuera (el reloj y los aparcados) | Casi todos | 8 de ellos | El resto |

**Los tests de *use cases* son `async def`**, y los ejecuta el *plugin* de pytest de **anyio** (`pytestmark = pytest.mark.anyio`). Se elige anyio y no pytest-asyncio porque ya está instalado (FastAPI y Starlette lo usan por debajo: el `TestClient` también) y no hace falta configurar nada más; `tests/conftest.py` solo fija `anyio_backend = "asyncio"`, el *event loop* de uvicorn. Un *fixture* también puede ser `async def`: `motor_asincrono` (en `tests/infrastructure/conftest.py`) inicia el motor en el *event loop* del test y lo cierra al acabar, como el *lifespan*.

Las dos primeras carpetas: **41 tests en unas décimas de segundo**. La configuración de los de infraestructura (`conftest.py`) solo se carga en `tests/infrastructure`: los de dominio y aplicación ni siquiera leen `DATABASE_URL`. El CI los ejecuta con una URL que no existe para demostrarlo (§13).

### 12.1 Dominio

```python
# estadisticas/tests/domain/services/test_interpretacion.py
"""interpretar(): qué significa cada mensaje. Formato, lector tolerante y mensajes mal formados (módulo 89). Sin
base de datos."""

import json
from datetime import date
from decimal import Decimal, InvalidOperation

import pytest

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.enums.topic import Topic
from estadisticas.domain.events.membresia_eliminada_event import MembresiaEliminadaEvent
from estadisticas.domain.events.membresia_guardada_event import MembresiaGuardadaEvent
from estadisticas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from estadisticas.domain.events.movimiento_guardado_event import MovimientoGuardadoEvent
from estadisticas.domain.exceptions.esquema_desconocido_exception import EsquemaDesconocidoException
from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
from estadisticas.domain.services.interpretacion import interpretar

CAB = {"version": "7", "esquema": "1"}


def datos(**extra) -> bytes:
    base = {"id": 3, "hogar_id": 1, "cuenta_id": 2, "fecha": "2026-10-01", "importe": "-12.50",
            "categoria_id": 4, "comercio_id": None, "origen": "manual", "revisado": False}  # fmt: skip
    return json.dumps(base | extra).encode()


def test_un_movimiento():
    evento = interpretar(Topic.MOVIMIENTOS, "3", datos(), CAB)
    assert isinstance(evento, MovimientoGuardadoEvent)
    m = evento.movimiento
    assert (m.id, m.fecha, m.importe, m.revisado, m.version) == (3, date(2026, 10, 1), Decimal("-12.50"), False, 7)


def test_un_tombstone_es_un_borrado():
    assert interpretar(Topic.MOVIMIENTOS, "3", None, CAB) == MovimientoEliminadoEvent(3, 7)
    assert interpretar(Topic.MEMBRESIAS, "1:5", None, CAB) == MembresiaEliminadaEvent(1, 5, 7)


def test_una_membresia():
    valor = json.dumps({"hogar_id": 1, "usuario_id": 5, "rol": "lector"}).encode()
    assert interpretar(Topic.MEMBRESIAS, "1:5", valor, CAB) == MembresiaGuardadaEvent(Membresia(1, 5, "lector", 7))


def test_lector_tolerante():
    """Django puede AÑADIR campos sin romper a quien no los usa; y un mensaje antiguo sin "revisado" vale True."""
    assert isinstance(interpretar(Topic.MOVIMIENTOS, "3", datos(etiquetas=["viaje"], moneda="EUR"), CAB),
                      MovimientoGuardadoEvent)  # fmt: skip
    sin_revisado = json.loads(datos())
    del sin_revisado["revisado"]
    evento = interpretar(Topic.MOVIMIENTOS, "3", json.dumps(sin_revisado).encode(), CAB)
    assert evento.movimiento.revisado is True


@pytest.mark.parametrize("esquema", ["2", None])
def test_un_esquema_desconocido_para(esquema):
    cabeceras = {"version": "7"} | ({"esquema": esquema} if esquema else {})
    with pytest.raises(EsquemaDesconocidoException):
        interpretar(Topic.MOVIMIENTOS, "3", datos(), cabeceras)


@pytest.mark.parametrize(
    ("topic", "clave", "valor", "cabeceras", "causa"),
    [
        (Topic.MOVIMIENTOS, "3", b"{esto no es JSON", CAB, json.JSONDecodeError),
        (Topic.MOVIMIENTOS, "3", json.dumps({"id": 3, "importe": "abc"}).encode(), CAB, KeyError),
        (Topic.MOVIMIENTOS, "3", datos(importe="abc"), CAB, InvalidOperation),
        (Topic.MOVIMIENTOS, "3", datos(fecha=None), CAB, TypeError),
        (Topic.MOVIMIENTOS, "tres", datos(), CAB, ValueError),
        (Topic.MOVIMIENTOS, "3", datos(), {"esquema": "1"}, KeyError),  # sin versión
        (Topic.MEMBRESIAS, "1", None, CAB, ValueError),  # la clave es "hogar:usuario"
    ],
)
def test_un_mensaje_mal_formado_es_un_evento_invalido(topic, clave, valor, cabeceras, causa):
    with pytest.raises(EventoInvalidoException) as error:
        interpretar(topic, clave, valor, cabeceras)
    assert type(error.value.causa) is causa  # el error original: es lo que se anota al aparcarlo


def test_un_topic_que_no_es_de_este_servicio():
    assert interpretar(None, "x", datos(), CAB) is None


def test_un_mensaje_ilegible_es_un_evento_invalido_no_un_esquema_desconocido():
    """El adapter marca la clave o una cabecera que no son UTF-8: se aparca (no para el consumidor)."""
    from estadisticas.domain.services.interpretacion import ILEGIBLE

    with pytest.raises(EventoInvalidoException):
        interpretar(Topic.MOVIMIENTOS, "�", datos(), {"version": "�", "esquema": "1", ILEGIBLE: "1"})
```

```python
# estadisticas/tests/domain/vo/test_mes.py
"""El value object Mes (módulo 89). Sin base de datos."""

from datetime import date

import pytest

from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
from estadisticas.domain.vo.mes import Mes


def test_mes():
    assert Mes.desde_texto("2026-10") == Mes(2026, 10) == Mes.de(date(2026, 10, 31))
    assert str(Mes(2026, 1).mas(-1)) == "2025-12"
    assert Mes(2025, 12).mas(1) == Mes(2026, 1) and Mes(2026, 3).mas(-14) == Mes(2025, 1)
    assert Mes(2026, 2) < Mes(2026, 10)


@pytest.mark.parametrize("texto", ["octubre", "2026-13", "2026/10", "", "2026-1", "0000-01", "2026-10 "])
def test_mes_mal_formado(texto):
    with pytest.raises(MesMalFormadoException):
        Mes.desde_texto(texto)


def test_los_extremos_son_mes_mal_formado_no_un_500():
    # 9999-12 + 1 y 0001-01 − 1 se salen de date: el error del dominio (un 422), no un ValueError de datetime
    with pytest.raises(MesMalFormadoException):
        Mes(9999, 12).mas(1)
    with pytest.raises(MesMalFormadoException):
        Mes.desde_texto("0001-01").mas(-11)
```

```python
# estadisticas/tests/domain/vo/test_periodo.py
"""El value object Periodo: qué meses entran, hasta qué día, cuántos de cada día (módulo 89). Sin base de datos."""

from datetime import date

from estadisticas.domain.vo.mes import Mes
from estadisticas.domain.vo.periodo import Periodo


def test_los_ultimos_meses_incluyen_los_vacios_y_cruzan_el_anio():
    periodo = Periodo.de_meses(Mes(2026, 2), 4)
    assert (periodo.desde, periodo.antes_de, periodo.hasta) == (date(2025, 11, 1), date(2026, 3, 1), date(2026, 2, 28))
    assert [str(m) for m in periodo.meses()] == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_el_mes_en_curso_solo_cuenta_hasta_hoy():
    hoy = date(2026, 10, 15)
    assert Periodo.de_meses_hasta_hoy(Mes(2026, 10), 1, hoy) == Periodo(date(2026, 10, 1), date(2026, 10, 16))
    assert Periodo.de_meses_hasta_hoy(Mes(2026, 9), 1, hoy).hasta == date(2026, 9, 30)  # un mes pasado, entero
    # un mes futuro cuenta como el actual: nunca un periodo que empiece después de terminar
    assert Periodo.de_meses_hasta_hoy(Mes(2027, 3), 2, hoy) == Periodo(date(2026, 9, 1), date(2026, 10, 16))


def test_cuantos_dias_de_cada():
    # Septiembre de 2026: empieza en martes y tiene 30 días → 5 martes y 5 miércoles, 4 de los demás
    assert Periodo.de_meses(Mes(2026, 9), 1).dias_de_la_semana() == {1: 4, 2: 5, 3: 5, 4: 4, 5: 4, 6: 4, 7: 4}
    assert sum(Periodo.de_meses(Mes(2026, 12), 12).dias_de_la_semana().values()) == 365
```

```python
# estadisticas/tests/domain/services/test_medias_por_dia.py
"""El domain service de las medias por día de la semana (módulo 89). Sin base de datos."""

from decimal import Decimal

from estadisticas.domain.services.medias_por_dia import gasto_medio_por_dia
from estadisticas.domain.vo.mes import Mes
from estadisticas.domain.vo.periodo import Periodo


def test_gasto_medio_por_dia():
    medias = gasto_medio_por_dia({2: Decimal("100"), 1: Decimal("40")}, Periodo.de_meses(Mes(2026, 9), 1))
    assert medias[:3] == [(1, "lunes", Decimal("10.00")), (2, "martes", Decimal("20.00")), (3, "miércoles", 0)]


def test_un_periodo_de_menos_de_siete_dias_no_divide_entre_cero():
    # ?meses=1 el día 4 del mes: del 1 al 3, solo tres días de la semana tienen alguno (sin cuidarlo, 0/0: un 500)
    from datetime import date

    periodo = Periodo.de_meses_hasta_hoy(Mes(2026, 11), 1, date(2026, 11, 4))
    medias = dict((d, m) for d, _, m in gasto_medio_por_dia({7: Decimal("30")}, periodo))
    assert medias[7] == Decimal("30.00") and medias[4] == Decimal("0.00")
```

- **`test_un_mensaje_mal_formado_es_un_evento_invalido`** recorre los tipos de error que el 85 trataba como venenosos y comprueba que `causa` es **el error original**: es lo que acaba en la cabecera `error` del aparcado.
- **`test_cuantos_dias_de_cada`** comprueba la fórmula con septiembre de 2026 (empieza en martes, 30 días) y con un año entero (365).
- **`test_un_periodo_de_menos_de_siete_dias_no_divide_entre_cero`** cubre la otra rama de `gasto_medio_por_dia` (`if cuantos[d] else Decimal("0.00")`): del 1 al 3 de noviembre de 2026 (domingo, lunes y martes) no hay ningún jueves, y su media es 0.

### 12.2 Los *fakes*

Uno por interfaz y por archivo, como en el monolito (`tests/fakes/<x>_fake.py`), y todos **heredan de su interfaz**: si la interfaz gana un método, el *fake* que no lo tenga falla al instanciarse.

```python
# estadisticas/tests/fakes/memoria.py
"""Las "tablas" de los fakes (módulo 89): lo que la unidad de trabajo copia al empezar y restaura si algo falla."""

import copy
from datetime import datetime

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.bo.movimiento import Movimiento


class Memoria:
    def __init__(self):
        self.movimientos: dict[int, Movimiento] = {}
        self.membresias: dict[tuple[int, int], Membresia] = {}
        self.progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
        self.borrados: dict[tuple[str, object], int] = {}  # hasta qué versión se borró cada objeto

    def foto(self) -> dict:
        return copy.deepcopy(vars(self))

    def restaurar(self, foto: dict) -> None:
        vars(self).update(foto)
```

```python
# estadisticas/tests/fakes/unidad_de_trabajo_fake.py
"""IUnidadDeTrabajo en memoria (módulo 89): la transacción y el savepoint DESHACEN de verdad, y una unidad de trabajo
dentro de otra se une a la de fuera, como la de SQLAlchemy."""

from contextlib import asynccontextmanager

from estadisticas.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from tests.fakes.memoria import Memoria


class UnidadDeTrabajoFake(IUnidadDeTrabajo):
    def __init__(self, memoria: Memoria):
        self.memoria = memoria
        self.confirmadas = self.deshechas = 0
        self._fotos: list[dict | None] = []  # None: unida a la de fuera (no confirma ni deshace)

    async def __aenter__(self):
        self._fotos.append(None if self._fotos else self.memoria.foto())
        return self

    async def __aexit__(self, tipo, *_):
        foto = self._fotos.pop()
        if foto is None:
            return
        if tipo is None:
            self.confirmadas += 1
        else:
            self.memoria.restaurar(foto)
            self.deshechas += 1

    @asynccontextmanager
    async def savepoint(self):
        foto = self.memoria.foto()
        try:
            yield
        except BaseException:
            self.memoria.restaurar(foto)
            raise
```

```python
# estadisticas/tests/fakes/movimiento_command_repository_fake.py
"""IMovimientoCommandRepository en memoria (módulo 89): solo gana una versión más nueva, y lo que no cabría en
PostgreSQL es un EventoInvalidoException. Que se porta igual que el de SQLAlchemy lo comprueban los contract tests
(tests/infrastructure/database/repositories/test_command_repositories.py)."""

from decimal import Decimal

from estadisticas.domain.bo.movimiento import Movimiento
from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
from estadisticas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
from tests.fakes.memoria import Memoria

CABE = Decimal("1e10")  # Numeric(12, 2): diez dígitos enteros


class MovimientoCommandRepositoryFake(IMovimientoCommandRepository):
    def __init__(self, memoria: Memoria):
        self.memoria = memoria

    async def guardar(self, movimiento: Movimiento) -> bool:
        if abs(movimiento.importe) >= CABE:
            raise EventoInvalidoException(ValueError("numeric field overflow"))
        actual = self.memoria.movimientos.get(movimiento.id)
        if actual is not None and actual.version >= movimiento.version:
            return False
        if self.memoria.borrados.get(("movimiento", movimiento.id), 0) >= movimiento.version:
            return False  # llega tarde: ya se borró en esa versión o después
        self.memoria.movimientos[movimiento.id] = movimiento
        return True

    async def eliminar(self, movimiento_id: int, version: int) -> bool:
        clave = ("movimiento", movimiento_id)
        self.memoria.borrados[clave] = max(self.memoria.borrados.get(clave, 0), version)
        actual = self.memoria.movimientos.get(movimiento_id)
        if actual is None or actual.version >= version:
            return False
        del self.memoria.movimientos[movimiento_id]
        return True

    async def vaciar(self) -> None:
        self.memoria.movimientos.clear()
        self.memoria.borrados = {k: v for k, v in self.memoria.borrados.items() if k[0] != "movimiento"}
```

```python
# estadisticas/tests/fakes/aparcados_fake.py
"""IAparcados en memoria (módulo 89). Como Kafka: lo aparcado NO se deshace con la transacción (por eso puede
aparcarse dos veces)."""

from estadisticas.application.ports.i_aparcados import IAparcados
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO


class AparcadosFake(IAparcados):
    def __init__(self, *, caido: bool = False):
        self.caido = caido
        self.pendientes: list[tuple[MensajeInputDTO, Exception]] = []
        self.guardados: list[tuple[MensajeInputDTO, Exception]] = []

    def aparcar(self, mensaje: MensajeInputDTO, error: Exception) -> None:
        self.pendientes.append((mensaje, error))

    def confirmar(self) -> None:
        if self.caido:
            raise RuntimeError("No se pudieron guardar los mensajes aparcados")
        self.guardados += self.pendientes
        self.pendientes = []
```

```python
# estadisticas/tests/fakes/trazas_fake.py
"""ITrazas en memoria (módulo 89): anota qué ha pasado con cada mensaje (por su offset), lo que en producción va
al span."""

from contextlib import contextmanager

from estadisticas.application.ports.i_trazas import ITrazas
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.domain.enums.resultado import Resultado
from tests.fakes.traza_fake import TrazaFake


class TrazasFake(ITrazas):
    def __init__(self):
        self.resultados: dict[int, Resultado] = {}

    @contextmanager
    def procesando(self, mensaje: MensajeInputDTO):
        traza = TrazaFake()
        yield traza
        self.resultados[mensaje.offset] = traza.valor
```

```python
# estadisticas/tests/fakes/mundo.py
"""Todos los fakes juntos y los use cases montados con ellos: el container.py de los tests (módulo 89).

Y los mensajes, como los que publica el relay de Django. Con esto se prueban los use cases sin PostgreSQL ni Kafka.
"""

import json
from datetime import UTC, datetime

from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dto import ProcesarLoteInputDTO
from estadisticas.application.procesar_lote_use_case.procesar_lote_use_case import ProcesarLoteUseCase
from estadisticas.application.reconstruir_proyeccion_use_case.reconstruir_proyeccion_use_case import (
    ReconstruirProyeccionUseCase,
)
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.domain.enums.topic import Topic
from tests.fakes.aparcados_fake import AparcadosFake
from tests.fakes.grupo_de_consumidores_fake import GrupoDeConsumidoresFake
from tests.fakes.membresia_command_repository_fake import MembresiaCommandRepositoryFake
from tests.fakes.memoria import Memoria
from tests.fakes.movimiento_command_repository_fake import MovimientoCommandRepositoryFake
from tests.fakes.progreso_command_repository_fake import ProgresoCommandRepositoryFake
from tests.fakes.trazas_fake import TrazasFake
from tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake

MOV, MEMB = "gastos.movimientos", "gastos.membresias"
TOPICS = {MOV: Topic.MOVIMIENTOS, MEMB: Topic.MEMBRESIAS}


class Mundo:
    def __init__(self, *, dlq_caida: bool = False, con_consumidores: bool = False):
        self.memoria = Memoria()
        self.uow = UnidadDeTrabajoFake(self.memoria)
        self.movimientos = MovimientoCommandRepositoryFake(self.memoria)
        self.membresias = MembresiaCommandRepositoryFake(self.memoria)
        self.progreso = ProgresoCommandRepositoryFake(self.memoria)
        self.aparcados = AparcadosFake(caido=dlq_caida)
        self.trazas = TrazasFake()
        self.grupo = GrupoDeConsumidoresFake(con_consumidores=con_consumidores)

    def procesar_lote(self, trazas=None) -> ProcesarLoteUseCase:
        return ProcesarLoteUseCase(
            uow=self.uow,
            movimientos=self.movimientos,
            membresias=self.membresias,
            progreso=self.progreso,
            aparcados=self.aparcados,
            trazas=trazas or self.trazas,
            topics=TOPICS,
        )

    def reconstruir_proyeccion(self) -> ReconstruirProyeccionUseCase:
        return ReconstruirProyeccionUseCase(
            grupo=self.grupo,
            uow=self.uow,
            movimientos=self.movimientos,
            membresias=self.membresias,
            progreso=self.progreso,
        )


# ── Mensajes como los que publica el relay de Django ──
MARCA = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


def lote(mensajes: list[MensajeInputDTO]) -> ProcesarLoteInputDTO:
    return ProcesarLoteInputDTO(mensajes=mensajes)


def mensaje(topic: str, clave: str, valor: bytes | None, version: int, *, offset: int = 0, particion: int = 0,
            esquema: str = "1", **cabeceras) -> MensajeInputDTO:  # fmt: skip
    return MensajeInputDTO(
        topic=topic,
        particion=particion,
        offset=offset,
        clave=clave,
        valor=valor,
        marca=MARCA,
        cabeceras={"version": str(version), "esquema": esquema} | cabeceras,
    )


def movimiento(pk: int, importe: str = "-10.00", version: int = 1, **kw) -> MensajeInputDTO:
    datos = {"id": pk, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": importe,
             "categoria_id": None, "comercio_id": None, "origen": "manual", "revisado": True}  # fmt: skip
    return mensaje(MOV, str(pk), json.dumps(datos).encode(), version, **kw)


def borrado(pk: int, version: int, **kw) -> MensajeInputDTO:
    return mensaje(MOV, str(pk), None, version, **kw)


def membresia(hogar_id: int, usuario_id: int, rol: str = "lector", version: int = 1, **kw) -> MensajeInputDTO:
    valor = json.dumps({"hogar_id": hogar_id, "usuario_id": usuario_id, "rol": rol}).encode()
    return mensaje(MEMB, f"{hogar_id}:{usuario_id}", valor, version, **kw)
```

- **`Memoria` son las "tablas"**, compartidas por los tres repositorios *fake*; `UnidadDeTrabajoFake` hace una copia al empezar (`foto()`) y la restaura si algo falla. El *savepoint*, igual, pero solo con lo de dentro. Y una unidad de trabajo dentro de otra se une a la de fuera (no copia ni confirma), como `UnidadDeTrabajoSQL`.
- **`AparcadosFake` no se deshace con la transacción**, como Kafka: lo aparcado en un intento fallido se queda en `pendientes` (y por eso un mensaje puede aparcarse dos veces: el 85 lo eligió así, "mejor eso que perderlo").
- **`CABE`** imita la columna `Numeric(12, 2)`: el *fake* rechaza lo que PostgreSQL rechazaría. Si no lo hiciera, los *contract tests* lo dirían (§12.6).
- **`Mundo`** es el `container.py` de los tests: los *fakes* juntos y los *use cases* montados con ellos. Con los constructores de mensajes como los del *relay* de Django (`movimiento()`, `borrado()`, `membresia()`) y `lote()`, que los envuelve en el InputDTO.

El de membresías sigue el de movimientos, también con `borrados`:

```python
# estadisticas/tests/fakes/membresia_command_repository_fake.py
"""IMembresiaCommandRepository en memoria (módulo 89)."""

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from tests.fakes.memoria import Memoria


class MembresiaCommandRepositoryFake(IMembresiaCommandRepository):
    def __init__(self, memoria: Memoria):
        self.memoria = memoria

    async def guardar(self, membresia: Membresia) -> bool:
        clave = (membresia.hogar_id, membresia.usuario_id)
        actual = self.memoria.membresias.get(clave)
        if actual is not None and actual.version >= membresia.version:
            return False
        if self.memoria.borrados.get(("membresia", clave), 0) >= membresia.version:
            return False
        self.memoria.membresias[clave] = membresia
        return True

    async def eliminar(self, hogar_id: int, usuario_id: int, version: int) -> bool:
        clave = ("membresia", (hogar_id, usuario_id))
        self.memoria.borrados[clave] = max(self.memoria.borrados.get(clave, 0), version)
        actual = self.memoria.membresias.get((hogar_id, usuario_id))
        if actual is None or actual.version >= version:
            return False
        del self.memoria.membresias[(hogar_id, usuario_id)]
        return True

    async def vaciar(self) -> None:
        self.memoria.membresias.clear()
        self.memoria.borrados = {k: v for k, v in self.memoria.borrados.items() if k[0] != "membresia"}
```

Los demás (`ProgresoCommandRepositoryFake`, `TrazaFake`, `GrupoDeConsumidoresFake`, `RelojFake`) siguen el mismo patrón y están en el *commit*.

### 12.3 `ProcesarLoteUseCase`

```python
# estadisticas/tests/application/test_procesar_lote_use_case.py
"""ProcesarLoteUseCase con fakes (módulo 89): idempotencia, venenosos, transacción. Sin PostgreSQL ni Kafka."""

from decimal import Decimal

import pytest

from estadisticas.domain.enums.resultado import Resultado
from estadisticas.domain.exceptions.esquema_desconocido_exception import EsquemaDesconocidoException
from tests.fakes.mundo import MARCA, MEMB, MOV, Mundo, borrado, lote, membresia, mensaje, movimiento

pytestmark = pytest.mark.anyio  # los use cases son async: anyio ejecuta cada test en un event loop

G, IG, B, A = Resultado.GUARDADO, Resultado.IGNORADO, Resultado.BORRADO, Resultado.APARCADO


def importes(mundo: Mundo) -> dict[int, Decimal]:
    return {pk: m.importe for pk, m in mundo.memoria.movimientos.items()}


async def test_aplica_el_lote_en_una_transaccion_y_anota_el_progreso():
    mundo = Mundo()
    mensajes = [
        movimiento(1, offset=10),
        movimiento(2, offset=11, particion=1),
        membresia(1, 5, offset=12, particion=1),
    ]
    assert await mundo.procesar_lote().ejecutar(lote(mensajes)) == 3
    assert importes(mundo) == {1: Decimal("-10.00"), 2: Decimal("-10.00")}
    assert mundo.memoria.membresias[(1, 5)].rol == "lector"
    assert mundo.memoria.progreso == {(MOV, 0): (10, MARCA), (MOV, 1): (11, MARCA), (MEMB, 1): (12, MARCA)}
    assert (mundo.uow.confirmadas, mundo.uow.deshechas) == (1, 0)


async def test_idempotente_por_version():
    """Al menos una vez → a veces dos; y una versión vieja que llega tarde no pisa una nueva."""
    mundo = Mundo()
    caso = mundo.procesar_lote()
    await caso.ejecutar(
        lote([movimiento(7, "-20.00", version=9, offset=0), movimiento(7, "-20.00", version=9, offset=1)])
    )
    await caso.ejecutar(lote([movimiento(7, "-10.00", version=4, offset=2), borrado(7, version=3, offset=3)]))
    assert importes(mundo) == {7: Decimal("-20.00")}
    assert mundo.trazas.resultados == {0: G, 1: IG, 2: IG, 3: IG}
    await caso.ejecutar(
        lote([borrado(7, version=10, offset=4), borrado(7, version=10, offset=5)])
    )  # el tombstone, repetido
    assert importes(mundo) == {} and (mundo.trazas.resultados[4], mundo.trazas.resultados[5]) == (B, IG)


async def test_un_venenoso_se_aparca_y_los_demas_se_aplican():
    mundo = Mundo()
    mensajes = [
        movimiento(1, offset=0),
        mensaje(MOV, "2", b"{esto no es JSON", 1, offset=1),
        movimiento(3, importe="abc", offset=2),
        movimiento(4, importe="99999999999.00", offset=3),  # no cabe en Numeric(12, 2): lo dice el repositorio
        movimiento(5, offset=4),
    ]
    assert await mundo.procesar_lote().ejecutar(lote(mensajes)) == 5
    assert set(importes(mundo)) == {1, 5}
    assert [(m.offset, type(e).__name__) for m, e in mundo.aparcados.guardados] == [
        (1, "JSONDecodeError"),
        (2, "InvalidOperation"),
        (3, "ValueError"),
    ]
    assert mundo.trazas.resultados == {0: G, 1: A, 2: A, 3: A, 4: G}
    assert mundo.memoria.progreso[(MOV, 0)][0] == 4  # los aparcados también cuentan como procesados
    assert (mundo.uow.confirmadas, mundo.uow.deshechas) == (
        1,
        1,
    )  # el primer intento (sin cuidado) se deshizo


async def test_sin_aparcados_a_salvo_no_se_confirma_nada():
    mundo = Mundo(dlq_caida=True)
    with pytest.raises(RuntimeError):
        await mundo.procesar_lote().ejecutar(lote([movimiento(1), mensaje(MOV, "2", b"roto", 1, offset=1)]))
    assert importes(mundo) == {} and mundo.memoria.progreso == {}  # el lote se repetirá entero


async def test_un_esquema_desconocido_para_sin_confirmar_nada():
    mundo = Mundo()
    with pytest.raises(EsquemaDesconocidoException):
        await mundo.procesar_lote().ejecutar(lote([movimiento(1), movimiento(2, offset=1, esquema="2")]))
    assert importes(mundo) == {} and mundo.aparcados.guardados == []


async def test_un_topic_ajeno_se_ignora():
    mundo = Mundo()
    await mundo.procesar_lote().ejecutar(lote([mensaje("otro.topic", "1", b"{}", 1)]))
    assert mundo.trazas.resultados == {0: IG} and mundo.memoria.progreso == {("otro.topic", 0): (0, MARCA)}


async def test_membresias():
    mundo = Mundo()
    caso = mundo.procesar_lote()
    await caso.ejecutar(lote([membresia(1, 5, "lector", version=1), membresia(1, 5, "admin", version=2, offset=1)]))
    assert mundo.memoria.membresias[(1, 5)].rol == "admin"
    await caso.ejecutar(lote([mensaje(MEMB, "1:5", None, 3, offset=2)]))
    assert mundo.memoria.membresias == {}
```

Estos siete tests cubren lo que en el 85 solo se podía probar con PostgreSQL y Kafka arrancados: el lote en una transacción, la idempotencia, los venenosos (de formato y de base de datos) aparcados con su causa, el primer intento deshecho, "sin aparcados a salvo no se confirma nada", el *schema* desconocido y un *topic* ajeno.

### 12.4 `ReconstruirProyeccionUseCase`

```python
# estadisticas/tests/application/test_reconstruir_proyeccion_use_case.py
"""ReconstruirProyeccionUseCase con fakes (módulo 89): el orden importa. Sin PostgreSQL ni Kafka."""

import pytest

from estadisticas.domain.exceptions.consumidor_activo_exception import ConsumidorActivoException
from tests.fakes.mundo import Mundo, lote, membresia, movimiento

pytestmark = pytest.mark.anyio  # los use cases son async: anyio ejecuta cada test en un event loop


async def test_olvida_el_grupo_y_vacia_la_proyeccion():
    mundo = Mundo()
    await mundo.procesar_lote().ejecutar(lote([movimiento(1), membresia(1, 5, offset=1)]))
    await mundo.reconstruir_proyeccion().ejecutar()
    assert mundo.grupo.olvidado
    assert (mundo.memoria.movimientos, mundo.memoria.membresias, mundo.memoria.progreso) == ({}, {}, {})


async def test_con_un_consumidor_conectado_no_toca_nada():
    mundo = Mundo(con_consumidores=True)
    await mundo.procesar_lote().ejecutar(lote([movimiento(1)]))
    with pytest.raises(ConsumidorActivoException):
        await mundo.reconstruir_proyeccion().ejecutar()
    assert set(mundo.memoria.movimientos) == {1}  # si vaciara primero, el consumidor la rellenaría a medias
```


### 12.5 Un *use case* de consulta: `ObtenerDiasSemanaUseCase`

Los *use cases* de consulta también tienen reglas: el periodo (el mes en curso, solo hasta hoy), un `hasta` futuro que cuenta como el mes actual, un mes mal escrito. Con un *query service fake* (devuelve lo que le da el test y apunta qué se le preguntó) y `RelojFake`, se prueban sin PostgreSQL; las sumas de verdad siguen probándose por la API.

```python
# estadisticas/tests/fakes/movimiento_query_service_fake.py
"""IMovimientoQueryService sin base de datos: devuelve lo que el test le da y apunta qué le preguntaron (módulo 89).

Las sumas de verdad las hace PostgreSQL (se prueban por la API); aquí lo que interesa es la regla del use case:
qué periodo pide (el mes en curso, solo hasta hoy; un `hasta` futuro, como el actual).
"""

from decimal import Decimal

from estadisticas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService


class MovimientoQueryServiceFake(IMovimientoQueryService):
    def __init__(self, por_dia: dict[int, Decimal] | None = None):
        self.por_dia = por_dia or {}
        self.consultas = []  # las PeriodoDelHogarQuery que ha recibido

    async def tendencia(self, query):
        self.consultas.append(query)
        return []

    async def gasto_por_dia_de_la_semana(self, query):
        self.consultas.append(query)
        return self.por_dia

    async def sin_revisar(self, query):
        self.consultas.append(query)
        return []
```

```python
# estadisticas/tests/application/test_obtener_dias_semana_use_case.py
"""ObtenerDiasSemanaUseCase con fakes: el periodo que pide y la media (módulo 89). Sin base de datos."""

from datetime import date
from decimal import Decimal

import pytest

from estadisticas.application.obtener_dias_semana_use_case.dtos.obtener_dias_semana_input_dto import (
    ObtenerDiasSemanaInputDTO,
)
from estadisticas.application.obtener_dias_semana_use_case.obtener_dias_semana_use_case import (
    ObtenerDiasSemanaUseCase,
)
from estadisticas.domain.exceptions.mes_mal_formado_exception import MesMalFormadoException
from tests.fakes.memoria import Memoria
from tests.fakes.movimiento_query_service_fake import MovimientoQueryServiceFake
from tests.fakes.progreso_query_service_fake import ProgresoQueryServiceFake
from tests.fakes.reloj_fake import RelojFake
from tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake

pytestmark = pytest.mark.anyio  # los use cases son async: anyio ejecuta cada test en un event loop


def caso(hoy: date, por_dia=None):
    movimientos = MovimientoQueryServiceFake(por_dia)
    return ObtenerDiasSemanaUseCase(
        uow=UnidadDeTrabajoFake(Memoria()),
        movimientos=movimientos,
        progreso=ProgresoQueryServiceFake(),
        reloj=RelojFake(hoy),
    ), movimientos


async def test_el_dia_3_el_mes_en_curso_cuenta_hasta_hoy():
    uc, movimientos = caso(
        date(2026, 10, 3), {6: Decimal("30")}
    )  # 30 € gastados el sábado 3 (el query service suma en positivo)
    r = await uc.ejecutar(ObtenerDiasSemanaInputDTO(hogar_id=1, meses=1))
    [consulta] = movimientos.consultas
    assert (consulta.hogar_id, consulta.periodo.desde, consulta.periodo.antes_de) == (
        1,
        date(2026, 10, 1),
        date(2026, 10, 4),
    )
    assert (r.desde, r.hasta) == (date(2026, 10, 1), date(2026, 10, 3))
    assert r.dias[5].gasto_medio == Decimal("30.00")  # un sábado en el periodo, no los cinco del mes


async def test_un_hasta_futuro_cuenta_como_el_mes_actual():
    uc, movimientos = caso(date(2026, 10, 15))
    r = await uc.ejecutar(ObtenerDiasSemanaInputDTO(hogar_id=1, meses=2, hasta="2027-03"))
    assert (r.desde, r.hasta) == (date(2026, 9, 1), date(2026, 10, 15))


async def test_un_hasta_mal_escrito_es_mes_mal_formado():
    uc, _ = caso(date(2026, 10, 15))
    with pytest.raises(MesMalFormadoException):
        await uc.ejecutar(ObtenerDiasSemanaInputDTO(hogar_id=1, meses=1, hasta="2026-1"))
```

Y `ProgresoQueryServiceFake`, que devuelve el `ultimo_evento` que le pasan:

```python
# estadisticas/tests/fakes/progreso_query_service_fake.py
"""IProgresoQueryService sin base de datos (módulo 89)."""

from estadisticas.domain.repositories.i_progreso_query_service import IProgresoQueryService


class ProgresoQueryServiceFake(IProgresoQueryService):
    def __init__(self, ultimo=None):
        self._ultimo = ultimo

    async def ultimo_evento(self):
        return self._ultimo
```

### 12.6 *Contract tests*

```python
# estadisticas/tests/infrastructure/database/repositories/test_command_repositories.py
"""Contract tests (módulo 89): los MISMOS tests contra los command repositories de SQLAlchemy y contra los fakes.

Los tests de los use cases se fían de los fakes. Si un fake se porta distinto que PostgreSQL (deja que una
versión vieja pise a una nueva, no deshace un savepoint, acepta un importe que no cabe…), esos tests mienten.
Aquí se comprueba que no.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from estadisticas.domain.bo.membresia import Membresia
from estadisticas.domain.bo.movimiento import Movimiento
from estadisticas.domain.exceptions.evento_invalido_exception import EventoInvalidoException
from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
from estadisticas.infrastructure.database.repositories.membresia_command_repository_sql import (
    MembresiaCommandRepositorySQL,
)
from estadisticas.infrastructure.database.repositories.movimiento_command_repository_sql import (
    MovimientoCommandRepositorySQL,
)
from estadisticas.infrastructure.database.repositories.progreso_command_repository_sql import (
    ProgresoCommandRepositorySQL,
)
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
from estadisticas.infrastructure.database.sql.unidad_de_trabajo_sql import UnidadDeTrabajoSQL
from tests.fakes.mundo import Mundo

MARCA = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


@dataclass
class Entorno:
    uow: object
    movimientos: object
    membresias: object
    progreso: object
    importes: Callable[[], dict[int, Decimal]]  # lo que hay guardado, leído por fuera del repositorio
    roles: Callable[[], dict[tuple[int, int], str]]
    progresos: Callable[[], dict[tuple[str, int], int]]


pytestmark = pytest.mark.anyio  # los repositories son async


@pytest.fixture(params=["memoria", "sql"])
def e(request) -> Entorno:
    if request.param == "memoria":
        m = Mundo()
        return Entorno(
            m.uow,
            m.movimientos,
            m.membresias,
            m.progreso,
            lambda: {pk: x.importe for pk, x in m.memoria.movimientos.items()},
            lambda: {k: x.rol for k, x in m.memoria.membresias.items()},
            lambda: {k: offset for k, (offset, _) in m.memoria.progreso.items()},
        )
    request.getfixturevalue("motor_asincrono")  # el de los repositories, iniciado como en el lifespan
    movimientos, membresias = MovimientoCommandRepositorySQL(), MembresiaCommandRepositorySQL()
    progreso = ProgresoCommandRepositorySQL()

    def leer(*columnas):
        with sesion() as otra:  # otra sesión: solo ve lo CONFIRMADO
            return otra.execute(select(*columnas)).all()

    return Entorno(
        UnidadDeTrabajoSQL(movimientos, membresias, progreso),
        movimientos,
        membresias,
        progreso,
        lambda: dict(leer(MovimientoModel.id, MovimientoModel.importe)),
        lambda: {(h, u): r for h, u, r in leer(MembresiaModel.hogar_id, MembresiaModel.usuario_id, MembresiaModel.rol)},
        lambda: {(t, p): o for t, p, o in leer(ProgresoModel.topic, ProgresoModel.particion, ProgresoModel.offset)},
    )


def mov(pk: int = 7, importe: str = "-10.00", version: int = 1) -> Movimiento:
    return Movimiento(pk, 1, 1, date(2026, 10, 1), Decimal(importe), None, None, "manual", True, version)


async def test_solo_gana_una_version_mas_nueva(e):
    async with e.uow:
        assert await e.movimientos.guardar(mov(importe="-10.00", version=5)) is True
        assert await e.movimientos.guardar(mov(importe="-12.50", version=6)) is True
        assert await e.movimientos.guardar(mov(importe="-12.50", version=6)) is False  # el mismo, otra vez
        assert await e.movimientos.guardar(mov(importe="-99.00", version=2)) is False  # uno viejo que llega tarde
    assert e.importes() == {7: Decimal("-12.50")}


async def test_borrar_solo_con_una_version_mas_nueva(e):
    async with e.uow:
        await e.movimientos.guardar(mov(version=5))
        assert await e.movimientos.eliminar(7, version=3) is False  # tombstone viejo: no borra lo nuevo
        assert await e.movimientos.eliminar(7, version=6) is True
        assert await e.movimientos.eliminar(7, version=6) is False  # repetido
        assert await e.movimientos.eliminar(8, version=1) is False  # no existía
    assert e.importes() == {}


async def test_un_mensaje_anterior_que_llega_despues_de_su_tombstone_no_resucita_nada(e):
    """El borrado recuerda su versión: v3 llega tarde (dos relays, una reconstrucción a medias) y se ignora."""
    async with e.uow:
        await e.movimientos.guardar(mov(version=1))
        assert await e.movimientos.eliminar(7, version=5) is True
        assert await e.movimientos.guardar(mov(importe="-99.00", version=3)) is False
        assert await e.movimientos.eliminar(8, version=4) is False  # el tombstone de algo que aún no ha llegado…
        assert await e.movimientos.guardar(mov(8, version=2)) is False  # …también cuenta
        assert await e.membresias.eliminar(1, 5, version=6) is False
        assert await e.membresias.guardar(Membresia(1, 5, "admin", 4)) is False
        assert await e.membresias.guardar(Membresia(1, 5, "lector", 7)) is True  # una versión posterior, sí
    assert e.importes() == {} and e.roles() == {(1, 5): "lector"}


async def test_membresias(e):
    async with e.uow:
        assert await e.membresias.guardar(Membresia(1, 5, "lector", 1)) is True
        assert await e.membresias.guardar(Membresia(1, 5, "admin", 2)) is True
        assert await e.membresias.guardar(Membresia(1, 5, "lector", 1)) is False
        await e.membresias.guardar(Membresia(1, 6, "lector", 3))
        assert await e.membresias.eliminar(1, 6, version=1) is False
    assert e.roles() == {(1, 5): "admin", (1, 6): "lector"}
    async with e.uow:
        assert await e.membresias.eliminar(1, 6, version=4) is True
    assert e.roles() == {(1, 5): "admin"}


async def test_progreso_por_particion(e):
    async with e.uow:
        await e.progreso.guardar("t", 0, 10, MARCA)
        await e.progreso.guardar("t", 1, 3, MARCA)
        await e.progreso.guardar("t", 0, 11, MARCA)
    assert e.progresos() == {("t", 0): 11, ("t", 1): 3}


async def test_lo_que_no_cabe_es_un_evento_invalido_y_el_savepoint_deshace_solo_eso(e):
    async with e.uow:
        await e.movimientos.guardar(mov(1))
        with pytest.raises(EventoInvalidoException):
            async with e.uow.savepoint():
                await e.movimientos.guardar(mov(2))  # dentro del savepoint: se deshace con él
                await e.movimientos.guardar(mov(3, importe="99999999999.00"))  # Numeric(12, 2): no cabe
        await e.movimientos.guardar(mov(4))  # la transacción sigue viva
    assert set(e.importes()) == {1, 4}


async def test_la_unidad_de_trabajo_deshace_todo(e):
    with pytest.raises(RuntimeError):
        async with e.uow:
            await e.movimientos.guardar(mov(1))
            await e.membresias.guardar(Membresia(1, 5, "lector", 1))
            await e.progreso.guardar("t", 0, 1, MARCA)
            raise RuntimeError("algo falla antes de confirmar")
    assert (e.importes(), e.roles(), e.progresos()) == ({}, {}, {})


async def test_una_unidad_de_trabajo_dentro_de_otra_se_une_a_ella(e):
    """La de dentro no confirma: confirma la de fuera. Si la de fuera falla, se deshace también lo de dentro."""
    with pytest.raises(RuntimeError):
        async with e.uow:
            async with e.uow:
                await e.movimientos.guardar(mov(1))
            raise RuntimeError("falla la de fuera, después de terminar la de dentro")
    assert e.importes() == {}


async def test_vaciar(e):
    async with e.uow:
        await e.movimientos.guardar(mov(1))
        await e.membresias.guardar(Membresia(1, 5, "lector", 1))
        await e.progreso.guardar("t", 0, 1, MARCA)
    async with e.uow:
        await e.movimientos.vaciar()
        await e.membresias.vaciar()
        await e.progreso.vaciar()
    assert (e.importes(), e.roles(), e.progresos()) == ({}, {}, {})
```

- **Un *fixture* con `params=["memoria", "sql"]`**: cada test corre dos veces, contra los *fakes* y contra SQLAlchemy con PostgreSQL. Si un *fake* se porta distinto, falla su versión `[memoria]` (el ejercicio 3 lo provoca).
- **Se lee por fuera del repositorio** (`importes()`, `roles()`, `progresos()`): en SQL, con **otra** `Session`, que solo ve lo confirmado. Así se prueba también la unidad de trabajo.
- **`test_una_unidad_de_trabajo_dentro_de_otra_se_une_a_ella`**: la de dentro termina sin confirmar, la de fuera falla, y no queda nada. En SQL demuestra que `session_manager()` reutiliza la sesión de la `ContextVar`: si abriera otra, lo de dentro ya estaría confirmado.
- **`test_lo_que_no_cabe_es_un_evento_invalido_y_el_savepoint_deshace_solo_eso`** fija tres cosas a la vez: el `DataError` se traduce, el *savepoint* deshace solo lo suyo y la transacción sigue viva.
- Estos tests sustituyen a los de `test_proyeccion.py` del 85: las mismas comprobaciones de versiones, *tombstones* y membresías, contra el contrato y no contra una función que mezclaba interpretar y escribir (la parte de interpretar está en §12.1).

### 12.7 El *use case* con PostgreSQL de verdad

```python
# estadisticas/tests/infrastructure/database/test_procesar_lote_sql.py
"""ProcesarLoteUseCase con PostgreSQL de verdad (módulo 89): lo que un fake no puede comprobar.

En PostgreSQL, un error dentro de una transacción la deja ROTA: todo lo que venga detrás falla hasta el ROLLBACK.
Por eso, al repetir un lote "con cuidado", cada mensaje va en su savepoint. Los fakes no tienen transacciones
rotas; este test sí. Sin Kafka: el topic de aparcados se cambia por el fake en el composition root.
"""

from decimal import Decimal

import pytest
from sqlalchemy import select

from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
from tests.fakes import mundo
from tests.fakes.aparcados_fake import AparcadosFake

pytestmark = pytest.mark.anyio


async def test_lo_que_postgresql_rechaza_se_aparca_y_el_resto_del_lote_se_aplica(monkeypatch, motor_asincrono):
    aparcados = AparcadosFake()
    monkeypatch.setattr(container, "AparcadosKafka", lambda *_: aparcados)
    mensajes = [
        mundo.movimiento(1, offset=0),
        mundo.movimiento(2, importe="99999999999.00", offset=1),  # Numeric(12, 2): PostgreSQL dice que no cabe
        mundo.movimiento(3, offset=2),
    ]
    await container.procesar_lote().ejecutar(mundo.lote(mensajes))
    with sesion() as s:
        assert dict(s.execute(select(MovimientoModel.id, MovimientoModel.importe)).all()) == {
            1: Decimal("-10.00"),
            3: Decimal("-10.00"),
        }
    assert [(m.offset, type(e).__name__) for m, e in aparcados.guardados] == [(1, "DataError")]
```

El test del 🔎 de §6.3: lo único que comprueba es una propiedad que los *fakes* no pueden tener (una transacción rota). Y muestra el *composition root* en un test: `monkeypatch.setattr(container, "AparcadosKafka", …)` cambia **una** pieza y el resto es lo de producción.

### 12.8 La API, el *consumer* y las trazas

`conftest.py` pasa a `tests/infrastructure` y lee dónde están PostgreSQL y Kafka de variables de entorno (en el 85, `localhost:5432` y `localhost:9092` fijos), para poder ejecutar los tests contra contenedores con otros puertos; y cada test empieza también con `versiones_borradas` vacía:

```diff
--- estadisticas/tests/conftest.py   (módulo 85)
+++ estadisticas/tests/infrastructure/conftest.py   (módulo 89)
@@ -1,3 +1,7 @@
-"""Tests del servicio de estadísticas: PostgreSQL de verdad (la proyección usa INSERT … ON CONFLICT)."""
+"""Tests de infraestructura: PostgreSQL de verdad (la proyección usa INSERT … ON CONFLICT) y, los de Kafka, Kafka.
+
+Dónde están: POSTGRES_TESTS (usuario:clave@host:puerto, por defecto el del compose de desarrollo) y
+KAFKA_BOOTSTRAP_SERVERS (la variable del propio servicio, por defecto localhost:9092).
+"""
 
 import os
@@ -12,5 +16,6 @@
 # Antes de importar el servicio: su configuración se lee una vez (lru_cache)
 BD_TEST = "estadisticas_test"
-os.environ["DATABASE_URL"] = f"postgresql+psycopg://gastos:gastos@localhost:5432/{BD_TEST}"
+SERVIDOR = os.environ.get("POSTGRES_TESTS", "gastos:gastos@localhost:5432")
+os.environ["DATABASE_URL"] = f"postgresql+psycopg://{SERVIDOR}/{BD_TEST}"
 
 
@@ -42,5 +47,5 @@ def clave_publica() -> str:
 def base_de_datos():
     """Crea la base de datos de los tests y le aplica las migraciones de Alembic (así también se prueban)."""
-    with psycopg.connect("postgresql://gastos:gastos@localhost:5432/postgres", autocommit=True) as c:
+    with psycopg.connect(f"postgresql://{SERVIDOR}/postgres", autocommit=True) as c:
         c.execute(f"DROP DATABASE IF EXISTS {BD_TEST} WITH (FORCE)")
         c.execute(f"CREATE DATABASE {BD_TEST}")
@@ -48,5 +53,5 @@ def base_de_datos():
     from alembic.config import Config
 
-    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")
+    command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini")), "head")
     yield
 
@@ -56,8 +61,8 @@ def tablas_vacias():
     from sqlalchemy import text
 
-    from estadisticas.bd import motor
+    from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor
 
     with motor().begin() as c:
-        c.execute(text("TRUNCATE movimientos, membresias, progreso"))
+        c.execute(text("TRUNCATE movimientos, membresias, progreso, versiones_borradas"))
     yield
 
@@ -85,2 +90,12 @@ def token():
 
     return _token
+
+
+@pytest.fixture
+async def motor_asincrono(anyio_backend):
+    """El motor de los use cases, iniciado en el event loop del test, como lo inicia el lifespan de la API."""
+    from estadisticas.infrastructure.database.sql import sqlalchemy_setup
+
+    sqlalchemy_setup.iniciar()
+    yield
+    await sqlalchemy_setup.cerrar()
```

`test_api.py` (en `infrastructure/api/v1/`, el espejo de la API) crea los datos con los repositorios (en el 85, con `aplicar()`) y gana un test: **el reloj es una dependencia** y se cambia con `app.dependency_overrides[container.reloj]`. Los dos tests que preguntaban el día a `api.hoy()` se lo preguntan a `container.reloj()`, el mismo reloj que usa la API (el `api.py` de este módulo solo configura los *logs* y crea la app, sin `hoy()`: §11.2). Y `test_hasta_mal_formado` prueba también los meses que `Mes` rechaza (§5.4). El resto, idéntico: los mismos 401, el `alg: none`, el 404 y los cálculos.

```diff
--- estadisticas/tests/test_api.py   (módulo 85)
+++ estadisticas/tests/infrastructure/api/v1/test_api.py   (módulo 89)
@@ -1,47 +1,48 @@
-"""La API: autenticación con el JWT de Django, permisos por hogar y los cálculos (módulo 85)."""
+"""La API de extremo a extremo: autenticación con el JWT de Django, permisos por hogar y los cálculos (módulos 85 y
+89)."""
 
-import json
 from datetime import date
+from decimal import Decimal
 
 import pytest
 from fastapi.testclient import TestClient
 
-from estadisticas import api
 from estadisticas.api import app
-from estadisticas.bd import sesion
-from estadisticas.proyeccion import aplicar
+from estadisticas.infrastructure import container
+from estadisticas.infrastructure.database.models.membresia_model import MembresiaModel
+from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
+from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
+from tests.fakes.reloj_fake import RelojFake
 
 cliente = TestClient(app)
+URL = "/estadisticas/v1/hogares/1"
 
 
 @pytest.fixture(scope="module", autouse=True)
 def _ciclo_de_vida():
-    """`with cliente`: arranca el lifespan (crea el motor asíncrono) y usa UN event loop para todas las peticiones del
-    módulo. Sin él, la API no tendría motor, y cada petición iría en un event loop distinto del de sus conexiones."""
+    """`with cliente`: arranca el lifespan (el motor asíncrono) y usa UN event loop para todas las peticiones."""
     with cliente:
         yield
 
 
-URL = "/estadisticas/v1/hogares/1"
-version = iter(range(1, 10_000))
+# Los datos, con la Session síncrona: la API y su motor asíncrono viven en el hilo del TestClient
+def miembro(usuario_id=5, hogar_id=1):
+    with sesion() as s, s.begin():
+        s.add(MembresiaModel(hogar_id=hogar_id, usuario_id=usuario_id, rol="lector", version=1))
 
 
-def evento(topic, clave, datos):
+def movimiento(pk, fecha, importe, hogar_id=1, revisado=True):
+    datos = {"categoria_id": None, "comercio_id": None, "origen": "manual", "revisado": revisado, "version": 1}
     with sesion() as s, s.begin():
-        aplicar(s, topic, clave, json.dumps(datos).encode(), {"version": str(next(version)), "esquema": "1"})
-
-
-def miembro(usuario_id=5, hogar_id=1):
-    evento(
-        "gastos.membresias",
-        f"{hogar_id}:{usuario_id}",
-        {"hogar_id": hogar_id, "usuario_id": usuario_id, "rol": "lector"},
-    )
-
-
-def movimiento(pk, fecha, importe, hogar_id=1):
-    evento("gastos.movimientos", str(pk), {"id": pk, "hogar_id": hogar_id, "cuenta_id": 1, "fecha": fecha,
-                                           "importe": importe, "categoria_id": None, "comercio_id": None,
-                                           "origen": "manual"})  # fmt: skip
+        s.add(
+            MovimientoModel(
+                id=pk,
+                hogar_id=hogar_id,
+                cuenta_id=1,
+                fecha=date.fromisoformat(fecha),
+                importe=Decimal(importe),
+                **datos,
+            )
+        )
 
 
@@ -140,5 +141,5 @@ def test_dias_semana(token):
 def test_el_mes_en_curso_solo_cuenta_hasta_hoy(token):
     miembro()
-    hoy = api.hoy()  # el mismo "hoy" que la API (en la zona del proyecto)
+    hoy = date.today()
     r = get(f"{URL}/dias-semana", token(5), meses=1).json()
     assert r["desde"] == f"{hoy:%Y-%m}-01" and r["hasta"] == hoy.isoformat()
@@ -147,5 +148,5 @@ def test_el_mes_en_curso_solo_cuenta_hasta_hoy(token):
 def test_un_mes_futuro_cuenta_como_el_actual(token):
     miembro()
-    hoy = api.hoy()  # el mismo "hoy" que la API (en la zona del proyecto)
+    hoy = date.today()
     r = get(f"{URL}/dias-semana", token(5), meses=1, hasta=f"{hoy.year + 1}-{hoy.month:02d}")
     assert r.status_code == 200
@@ -154,12 +155,41 @@ def test_un_mes_futuro_cuenta_como_el_actual(token):
 
 
+@pytest.fixture
+def el_15_de_octubre():
+    """El reloj sale del composition root: en un test se cambia sin tocar el código (módulo 89)."""
+    app.dependency_overrides[container.reloj] = lambda: RelojFake(date(2026, 10, 15))
+    yield
+    app.dependency_overrides.clear()
+
+
+def test_hoy_es_una_dependencia(token, el_15_de_octubre):
+    miembro()
+    movimiento(1, "2026-10-14", "-30.00")  # miércoles
+    movimiento(2, "2026-10-16", "-99.00")  # "mañana": no puede existir aún, pero si existiera no contaría
+    r = get(f"{URL}/dias-semana", token(5), meses=1).json()
+    assert (r["desde"], r["hasta"]) == ("2026-10-01", "2026-10-15")
+    assert r["dias"][2] == {"dia": 3, "nombre": "miércoles", "gasto_medio": "15.00"}  # 30 € ÷ 2 miércoles
+    assert get(f"{URL}/tendencia", token(5), meses=1).json()["meses"][0]["mes"] == "2026-10"
+
+
 def test_hasta_mal_formado(token):
     miembro()
-    for hasta in ("octubre", "2026-1", "2026-13", "9999-12"):  # 9999-12: el mes siguiente ya no cabe en date
-        assert get(f"{URL}/tendencia", token(5), hasta=hasta).status_code == 422, hasta
-    for ruta in ("tendencia", "dias-semana"):  # 0001-01 y 12 meses: el primero del periodo caería en el año 0
-        assert get(f"{URL}/{ruta}", token(5), hasta="0001-01", meses=12).status_code == 422, ruta
+    assert get(f"{URL}/tendencia", token(5), hasta="octubre").status_code == 422
 
 
 def test_salud():
     assert get("/estadisticas/v1/salud").json() == {"bd": "ok", "ultimo_evento": None}
+
+
+# ── Módulo 85, ejercicio 4 ──
+def test_sin_revisar(token):
+    miembro()
+    movimiento(1, "2026-09-03", "-30.00", revisado=False)
+    movimiento(2, "2026-09-04", "-20.00", revisado=False)
+    movimiento(3, "2026-09-05", "-99.00")  # revisado: no cuenta
+    movimiento(4, "2026-10-01", "1500.00", revisado=False)  # ingreso sin revisar: cuenta, pero no suma gasto
+    r = get(f"{URL}/sin-revisar", token(5), meses=2, hasta="2026-10").json()
+    assert r["meses"] == [
+        {"mes": "2026-09", "movimientos": 2, "gastos": "50.00"},
+        {"mes": "2026-10", "movimientos": 1, "gastos": "0"},
+    ]
```

`test_consumidor_kafka.py` (Kafka de verdad, *topics* de usar y tirar) mantiene sus siete tests y suma uno. Cambian los *imports*, la dirección de Kafka (de `ajustes()`) y la forma de simular "PostgreSQL caído": en el 85 se parcheaba una función del módulo del *consumer*; aquí se cambia el repositorio **en el *composition root***.

```diff
--- estadisticas/tests/test_consumidor.py   (módulo 85)
+++ estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py   (módulo 89)
@@ -1,4 +1,5 @@
-"""El consumidor contra un Kafka de verdad (módulo 85): orden, offsets, fallos y reconstrucción."""
-
+"""El consumidor contra un Kafka de verdad (módulos 85 y 89): orden, offsets, fallos y reconstrucción."""
+
+import asyncio
 import json
 import threading
@@ -9,7 +10,16 @@
 from sqlalchemy import func, select
 
-from estadisticas import consumidor
 from estadisticas.ajustes import ajustes
-from estadisticas.bd import Movimiento, Progreso, sesion
+from estadisticas.infrastructure import container
+from estadisticas.infrastructure.cli import reconstruir_cli
+from estadisticas.infrastructure.consumer import consumidor_kafka
+from estadisticas.infrastructure.database.models.movimiento_model import MovimientoModel
+from estadisticas.infrastructure.database.models.progreso_model import ProgresoModel
+from estadisticas.infrastructure.database.repositories.movimiento_command_repository_sql import (
+    MovimientoCommandRepositorySQL,
+)
+from estadisticas.infrastructure.database.sql.sqlalchemy_setup import sesion
+
+KAFKA = {"bootstrap.servers": ajustes().kafka_bootstrap_servers}
 
 
@@ -18,5 +28,5 @@ def kafka_disponible() -> bool:
 
     try:
-        AdminClient({"bootstrap.servers": "localhost:9092"}).list_topics(timeout=2)
+        AdminClient(KAFKA).list_topics(timeout=2)
         return True
     except Exception:  # noqa: BLE001
@@ -24,5 +34,5 @@ def kafka_disponible() -> bool:
 
 
-pytestmark = [pytest.mark.kafka, pytest.mark.skipif(not kafka_disponible(), reason="sin Kafka en localhost:9092")]
+pytestmark = [pytest.mark.kafka, pytest.mark.skipif(not kafka_disponible(), reason=f"sin Kafka en {KAFKA}")]
 
 
@@ -32,5 +42,5 @@ def topics(monkeypatch):
     from confluent_kafka.admin import AdminClient, NewTopic
 
-    admin = AdminClient({"bootstrap.servers": "localhost:9092"})
+    admin = AdminClient(KAFKA)
     sufijo = uuid.uuid4().hex[:8]
     movs, membs = f"test.movimientos.{sufijo}", f"test.membresias.{sufijo}"
@@ -54,5 +64,5 @@ def publicar(topic, eventos):
     from confluent_kafka import Producer
 
-    p = Producer({"bootstrap.servers": "localhost:9092"})
+    p = Producer(KAFKA)
     for pk, importe, version in eventos:
         valor = (
@@ -79,5 +89,5 @@ def en_marcha():
     """Arranca el consumidor en un hilo; devuelve la función para pararlo."""
     parar = threading.Event()
-    hilo = threading.Thread(target=consumidor.ejecutar, args=(parar,), daemon=True)
+    hilo = threading.Thread(target=consumidor_kafka.ejecutar, args=(parar,), daemon=True)
     hilo.start()
 
@@ -100,5 +110,5 @@ def esperar(condicion, segundos=30):
 def filas():
     with sesion() as s:
-        return dict(s.execute(select(Movimiento.id, Movimiento.importe)).all())
+        return dict(s.execute(select(MovimientoModel.id, MovimientoModel.importe)).all())
 
 
@@ -114,10 +124,10 @@ def test_aplica_en_orden_y_confirma_offsets(topics):
         parar()
     with sesion() as s:  # el progreso guardado cubre las 3 particiones
-        assert s.scalar(select(func.count()).select_from(Progreso).where(Progreso.topic == topics)) == 3
+        assert s.scalar(select(func.count()).select_from(ProgresoModel).where(ProgresoModel.topic == topics)) == 3
 
     # Los offsets confirmados: al volver a arrancar NO se relee nada (y si se releyera, daría igual)
     from confluent_kafka import Consumer
 
-    c = Consumer({"bootstrap.servers": "localhost:9092", "group.id": ajustes().kafka_grupo})
+    c = Consumer(KAFKA | {"group.id": ajustes().kafka_grupo})
     from confluent_kafka import TopicPartition
 
@@ -129,13 +139,15 @@ def test_aplica_en_orden_y_confirma_offsets(topics):
 def test_si_falla_la_bd_rebobina_y_no_pierde_nada(topics, monkeypatch):
     publicar(topics, [(pk, "-1.00", pk) for pk in range(1, 11)])
-    original, fallos = consumidor.aplicar, []
-
-    def a_veces_falla(*args):
-        if len(fallos) < 2:  # los dos primeros intentos de lote: "PostgreSQL caído"
-            fallos.append(1)
-            raise ConnectionError("PostgreSQL no responde")
-        return original(*args)
-
-    monkeypatch.setattr(consumidor, "aplicar", a_veces_falla)
+    fallos = []
+
+    class FallaDosVeces(MovimientoCommandRepositorySQL):
+        def guardar(self, movimiento):
+            if len(fallos) < 2:  # los dos primeros intentos de lote: "PostgreSQL caído"
+                fallos.append(1)
+                raise ConnectionError("PostgreSQL no responde")
+            return super().guardar(movimiento)
+
+    # Una pieza del composition root, cambiada para este test: el consumidor no se entera
+    monkeypatch.setattr(container, "MovimientoCommandRepositorySQL", FallaDosVeces)
     parar = en_marcha()
     try:
@@ -154,7 +166,5 @@ def test_reconstruir_desde_el_principio(topics, monkeypatch)
     finally:
         parar()
-    from estadisticas import reconstruir
-
-    reconstruir.reconstruir()  # vacía las tablas y borra el grupo: el próximo arranque lee desde el offset 0
+    asyncio.run(reconstruir_cli.reconstruir())  # borra el grupo y vacía las tablas: al arrancar, lee desde el 0
     assert filas() == {}
     parar = en_marcha()
@@ -165,7 +175,7 @@ def test_reconstruir_desde_el_principio(topics, monkeypatch)
 
 
-# ── Ejercicio 2: el retraso del consumidor ──
+# ── Módulo 85, ejercicio 2: el retraso del consumidor ──
 def test_retraso(topics):
-    from estadisticas.retraso import retraso
+    from estadisticas.infrastructure.metrics.retraso_consumidor import retraso
 
     publicar(topics, [(pk, "-1.00", pk) for pk in range(1, 8)])
@@ -180,9 +190,9 @@ def test_retraso(topics):
 
 
-# ── Ejercicio 3: mensajes venenosos ──
+# ── Módulo 85, ejercicio 3: mensajes venenosos ──
 def test_un_mensaje_venenoso_se_aparca_y_no_bloquea_la_particion(topics):
     from confluent_kafka import Consumer, Producer
 
-    p = Producer({"bootstrap.servers": "localhost:9092"})
+    p = Producer(KAFKA)
     cab = [("version", "1"), ("esquema", "1")]
     publicar(topics, [(1, "-1.00", 1)])
@@ -198,6 +208,5 @@ def test_un_mensaje_venenoso_se_aparca_y_no_bloquea_la_parti
         parar()
 
-    c = Consumer({"bootstrap.servers": "localhost:9092", "group.id": f"lector-{uuid.uuid4()}",
-                  "auto.offset.reset": "earliest"})  # fmt: skip
+    c = Consumer(KAFKA | {"group.id": f"lector-{uuid.uuid4()}", "auto.offset.reset": "earliest"})
     c.subscribe([ajustes().topic_dlq])
     aparcados = []
@@ -212,10 +221,9 @@ def test_un_mensaje_venenoso_se_aparca_y_no_bloquea_la_parti
 
 
-# ── Ejercicio 4: reconstruir para recuperar un dato que antes se ignoraba ──
+# ── Módulo 85, ejercicio 4: reconstruir para recuperar un dato que antes se ignoraba ──
 def test_reconstruir_recupera_revisado(topics):
     from sqlalchemy import text, update
 
-    from estadisticas import reconstruir
-    from estadisticas.bd import motor
+    from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor
 
     def evento(pk, revisado, version):
@@ -226,5 +234,5 @@ def test_reconstruir_recupera_revisado(topics):
     from confluent_kafka import Producer
 
-    p = Producer({"bootstrap.servers": "localhost:9092"})
+    p = Producer(KAFKA)
     for pk in range(1, 5):
         p.produce(
@@ -248,8 +256,8 @@ def test_reconstruir_recupera_revisado(topics):
     # Así quedaría una proyección que existía ANTES de la migración 0002: todo con el valor por defecto
     with sesion() as s, s.begin():
-        s.execute(update(Movimiento).values(revisado=True))
+        s.execute(update(MovimientoModel).values(revisado=True))
     assert sin_revisar() == 0  # mal: los mensajes decían otra cosa
 
-    reconstruir.reconstruir()
+    asyncio.run(reconstruir_cli.reconstruir())
     parar = en_marcha()
     try:
@@ -259,5 +267,5 @@ def test_reconstruir_recupera_revisado(topics):
 
 
-# ── Ejercicio 5: varios consumidores en el mismo grupo ──
+# ── Módulo 85, ejercicio 5: varios consumidores en el mismo grupo ──
 def test_dos_consumidores_se_reparten_las_particiones(topics):
     from confluent_kafka.admin import AdminClient
@@ -267,5 +275,5 @@ def test_dos_consumidores_se_reparten_las_particiones(topics
     try:
         assert esperar(lambda: len(filas()) == 60)
-        admin = AdminClient({"bootstrap.servers": "localhost:9092"})
+        admin = AdminClient(KAFKA)
 
         def reparto():
```

El test del ejercicio 5 del 85 arranca los dos consumidores. Desde este módulo, el segundo va **en otro proceso** y no en un hilo. El motor asíncrono de los *use cases* es uno por proceso, del *event loop* que lo inicia (`sqlalchemy_setup.iniciar()`, dentro de `bucle_con_base_de_datos()`), y dos consumidores en hilos del mismo proceso se lo pisarían: conexiones creadas en un *event loop* usadas desde otro. En producción no pasa, porque cada réplica del consumidor es un proceso. El test hace lo mismo, con `spawn`:

```python
# estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py (añade `import multiprocessing` arriba)
def _consumidor_con(campos, parar):
    """El proceso hijo de en_otro_proceso(): los ajustes del test (topics, grupo, usuario) y el consumidor."""
    for nombre, valor in campos.items():
        setattr(ajustes(), nombre, valor)
    consumidor_kafka.ejecutar(parar)


def en_otro_proceso():
    """Otro consumidor en OTRO proceso, como otra réplica. En un hilo de este no: el motor asíncrono es uno por
    proceso, del event loop que lo inicia (sqlalchemy_setup), y dos consumidores en hilos se lo pisarían."""
    contexto = multiprocessing.get_context("spawn")  # un proceso nuevo, sin copiar los hilos de este (fork)
    parar = contexto.Event()
    proceso = contexto.Process(target=_consumidor_con, args=(ajustes().model_dump(), parar), daemon=True)
    proceso.start()

    def _parar():
        parar.set()
        proceso.join(15)
        if proceso.is_alive():
            proceso.kill()

    return _parar
```

Y en `test_dos_consumidores_se_reparten_las_particiones`:

```python
    parar_a, parar_b = en_marcha(), en_otro_proceso()
```

Y un octavo, para lo ilegible (§8.1): una clave que no es UTF-8 y una cabecera que tampoco lo es, en la misma partición que un mensaje bueno que va detrás:

```python
def test_una_clave_o_una_cabecera_que_no_son_utf8_se_aparcan(topics):
    """Una clave o una cabecera que no son UTF-8 son un mensaje mal formado más: se aparcan y la partición sigue."""
    from confluent_kafka import Consumer, Producer

    p = Producer(KAFKA)
    bueno = json.dumps({"id": 1, "hogar_id": 1, "cuenta_id": 1, "fecha": "2026-10-01", "importe": "-3.00",
                        "categoria_id": None, "comercio_id": None, "origen": "manual"}).encode()  # fmt: skip
    p.produce(topics, partition=0, key=b"\xff\xfe", value=bueno, headers=[("version", "1"), ("esquema", "1")])
    p.produce(topics, partition=0, key=b"1", value=bueno, headers=[("version", b"\xff"), ("esquema", "1")])
    p.produce(topics, partition=0, key=b"1", value=bueno, headers=[("version", "2"), ("esquema", "1")])  # detrás
    p.flush(10)

    parar = en_marcha()
    try:
        assert esperar(lambda: str(filas().get(1)) == "-3.00")  # la partición sigue
    finally:
        parar()

    c = Consumer(KAFKA | {"group.id": f"lector-{uuid.uuid4()}", "auto.offset.reset": "earliest"})
    c.subscribe([ajustes().topic_dlq])
    aparcados, limite = [], time.monotonic() + 20
    while len(aparcados) < 2 and time.monotonic() < limite:
        m = c.poll(1)
        if m is not None and not m.error():
            aparcados.append(dict(m.headers()))
    c.close()
    assert len(aparcados) == 2 and all("UTF-8" in h["error"].decode() for h in aparcados)
```

Las contrapruebas: si `_texto()` lanzara (`msg.key().decode()` a secas), este test falla, porque el lote se repite sin fin; sin el `on_delivery`, falla `test_una_entrega_fallida_hace_que_confirmar_lance` (§8.2).

`test_trazas_otel.py` ya no necesita imitar `confluent_kafka.Message` (la clase `MensajeFalso` del 85): construye un `MensajeInputDTO` y prueba el *adapter* de OpenTelemetry con el *use case* de verdad y los demás *fakes*.

```python
# estadisticas/tests/infrastructure/telemetry/test_trazas_otel.py
"""La traza cruza de Django al servicio por la cabecera `traceparent` del mensaje (módulos 84, 85 y 89).

Se prueba el adapter de OpenTelemetry (TrazasOTel) con el use case de verdad y los demás ports en memoria:
para esto no hacen falta ni Kafka ni PostgreSQL.
"""

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from estadisticas.infrastructure.telemetry import telemetria
from estadisticas.infrastructure.telemetry.trazas_otel import TrazasOTel
from tests.fakes.mundo import Mundo, lote, movimiento


@pytest.fixture(scope="module")
def spans():
    exportador = InMemorySpanExporter()
    assert telemetria.configurar("estadisticas-test", exportador=exportador)
    return exportador


@pytest.mark.anyio
async def test_el_span_de_procesar_cuelga_del_de_publicar(spans):
    traza, padre = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
    mundo = Mundo()
    mensaje = movimiento(7, offset=41, traceparent=f"00-{traza}-{padre}-01")
    await mundo.procesar_lote(trazas=TrazasOTel()).ejecutar(lote([mensaje]))
    [span] = [s for s in spans.get_finished_spans() if s.name == "process gastos.movimientos"]
    assert f"{span.context.trace_id:032x}" == traza  # la misma traza que la petición a Django
    assert f"{span.parent.span_id:016x}" == padre  # hija del span de publicación del relay
    assert span.attributes["messaging.kafka.offset"] == 41
    assert span.attributes["messaging.kafka.message.key"] == "7"
    assert span.attributes["estadisticas.resultado"] == "guardado"


def test_la_api_da_un_span_por_consulta(spans):
    """El motor asíncrono también: el instrumentor envolvió create_async_engine, y el lifespan lo llama después."""
    from fastapi.testclient import TestClient

    from estadisticas.api import app

    with TestClient(app) as cliente:  # el lifespan crea el motor ahora, con la telemetría ya configurada
        assert cliente.get("/estadisticas/v1/salud").status_code == 200
    consultas = [s.attributes.get("db.statement", "") for s in spans.get_finished_spans()]
    assert any(c.startswith("SELECT max(progreso.marca)") for c in consultas)  # la de /salud, con la AsyncSession
```

### 12.9 Las migraciones al día

```python
# estadisticas/tests/infrastructure/database/models/test_migraciones.py
"""Las tablas de los modelos y las migraciones de Alembic dicen lo mismo (módulo 89): lo de `alembic check`."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from estadisticas.infrastructure.database.metadata import metadata
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import motor


def test_no_hay_cambios_sin_migracion():
    with motor().connect() as c:  # la base de datos de los tests, migrada con `alembic upgrade head` (conftest)
        assert compare_metadata(MigrationContext.configure(c), metadata) == []
```

`alembic check` hecho test: compara las tablas de `metadata.py` con la base de datos migrada por el `conftest.py`. Si alguien cambia una columna sin escribir la *migration* (o añade un modelo y olvida importarlo en `metadata.py`), falla con la lista de diferencias.

---

## 13. import-linter y el CI

Los contratos, en `estadisticas/pyproject.toml` (e `import-linter` en las dependencias de desarrollo):

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -22,4 +22,5 @@ dependencies = [
 dev = [
     "httpx>=0.28.1",
+    "import-linter>=2.15",
     "pytest>=9.1.1",
     "ruff>=0.17.1",
@@ -30,5 +31,5 @@ testpaths = ["tests"]
 pythonpath = ["."]
 addopts = "-ra -p no:cacheprovider"
-markers = ["kafka: necesita Kafka en localhost:9092 (docker compose ... up -d kafka)"]
+markers = ["kafka: necesita Kafka en KAFKA_BOOTSTRAP_SERVERS (localhost:9092: docker compose ... up -d kafka)"]
 
 [tool.ruff]
@@ -37,2 +38,59 @@ line-length = 120
 [tool.ruff.lint]
 select = ["E", "F", "I", "B", "UP"]
+
+# ── Arquitectura (módulo 89): las capas se comprueban en el CI con `uv run lint-imports` ──
+[tool.importlinter]
+root_packages = ["estadisticas"]
+include_external_packages = true # para poder prohibir fastapi, sqlalchemy, confluent_kafka…
+
+[[tool.importlinter.contracts]]
+id = "nucleo-sin-frameworks"
+name = "El dominio y la aplicación no conocen la infraestructura, FastAPI, SQLAlchemy, Kafka, OpenTelemetry ni la configuración"
+type = "forbidden"
+source_modules = ["estadisticas.domain", "estadisticas.application"]
+forbidden_modules = [
+    "estadisticas.infrastructure", # también lo dicen las capas; aquí, con nombre: la transacción llega por un port
+    "fastapi",
+    "starlette",
+    "sqlalchemy",
+    "psycopg",
+    "confluent_kafka",
+    "opentelemetry",
+    "jwt",
+    "pydantic_settings",
+    "estadisticas.ajustes",
+]
+
+[[tool.importlinter.contracts]]
+id = "dominio-puro"
+name = "El dominio es Python puro: ni siquiera Pydantic"
+type = "forbidden"
+source_modules = ["estadisticas.domain"]
+forbidden_modules = ["pydantic"]
+
+[[tool.importlinter.contracts]]
+id = "estadisticas-capas"
+name = "estadisticas: cada capa solo importa las de debajo"
+type = "layers"
+containers = ["estadisticas"]
+layers = [
+    "api | consumidor | reconstruir", # puntos de entrada del proceso (uvicorn, python -m)
+    "infrastructure.api | infrastructure.consumer | infrastructure.cli", # adapters de entrada (HTTP, Kafka, línea de comandos)
+    "infrastructure.container", # composition root: monta los use cases con los adapters de salida
+    "infrastructure.telemetry", # adapter de salida (trazas) que instrumenta la base de datos
+    "infrastructure.database | infrastructure.messaging | infrastructure.metrics | infrastructure.clock", # adapters de salida
+    "application", # use cases (con sus DTOs), ports y shared
+    "domain", # bo, vo, enums, exceptions, events, services, read_models, repositories (interfaces)
+]
+
+[[tool.importlinter.contracts]]
+id = "use-cases-independientes"
+name = "Un use case no importa otro: lo que comparten va en application/shared o en ports"
+type = "independence"
+modules = [
+    "estadisticas.application.procesar_lote_use_case",
+    "estadisticas.application.reconstruir_proyeccion_use_case",
+    "estadisticas.application.obtener_tendencia_use_case",
+    "estadisticas.application.obtener_dias_semana_use_case",
+    "estadisticas.application.obtener_sin_revisar_use_case",
+]
```

- **`nucleo-sin-frameworks`** (`forbidden`): `domain` y `application` no importan `estadisticas.infrastructure`, FastAPI, Starlette, SQLAlchemy, psycopg, confluent-kafka, OpenTelemetry, PyJWT, pydantic-settings ni la configuración del servicio. **Ni indirectamente**: si el dominio importara algo que a su vez importa SQLAlchemy, también falla. Es lo que mantiene `@with_transaction` honesto: vive en `application` y solo puede usar el *port*. La contraprueba: con `from estadisticas.infrastructure.database.sql.session_manager import session_manager` en `with_transaction.py`, `lint-imports` responde `Contracts: 2 kept, 2 broken.`
- **`dominio-puro`**: además, `domain` no importa Pydantic (§3.5).
- **`estadisticas-capas`** (`layers`): puntos de entrada → *adapters* de entrada (`infrastructure.api | consumer | cli`) → `infrastructure.container` → `telemetry` → *adapters* de salida (`database | messaging | metrics | clock`) → `application` → `domain`. `|` separa capas hermanas independientes: la API no importa el *consumer* ni al revés; `database` no importa los *adapters* de Kafka. Como en el monolito: si añades una carpeta en `infrastructure/`, métela en su capa o import-linter no la vigila.
- **`use-cases-independientes`** (`independence`): un *use case* no importa otro; lo que comparten va en `application/shared/` o en `ports/`.

El *job* `estadisticas` del CI gana dos *steps*, antes de esperar a Kafka (dan la señal en segundos):

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -142,4 +142,11 @@ jobs:
           uv run ruff check .
           uv run ruff format --check .
+      - name: Capas (import-linter, contratos en pyproject.toml)
+        run: uv run lint-imports
+      - name: Dominio y use cases, sin base de datos ni Kafka
+        env:
+          DATABASE_URL: postgresql+psycopg://nadie:nada@localhost:1/no_existe # si alguno la tocara, fallaría
+          KAFKA_BOOTSTRAP_SERVERS: localhost:1
+        run: uv run pytest tests/domain tests/application tests/fakes
       - name: Esperar a Kafka
         run: |
@@ -149,6 +156,6 @@ jobs:
           done
           exit 1
-      - name: Tests (también los de Kafka)
-        run: uv run pytest
+      - name: Tests de infraestructura (también los de Kafka)
+        run: uv run pytest tests/infrastructure
 
   frontend:
```

```text
$ uv run lint-imports
Analyzed 162 files, 361 dependencies.
-------------------------------------

El dominio y la aplicación no conocen FastAPI, SQLAlchemy, Kafka, OpenTelemetry 
ni la configuración KEPT
El dominio es Python puro: ni siquiera Pydantic KEPT
estadisticas: cada capa solo importa las de debajo KEPT
Un use case no importa otro: lo que comparten va en application/shared o en 
ports KEPT

Contracts: 4 kept, 0 broken.
```

`actionlint` 1.7.12 sobre `ci.yml`: sin avisos.

---

## 14. Verificación: lo que no cambia (y lo poco que cambia a propósito)

Con PostgreSQL 17 y Kafka 4.3.2 en contenedores:

| Comprobación | Resultado |
|---|---|
| Tests del servicio | Todos en verde: los mismos tests que en el 85 (adaptados a la nueva estructura), más los de dominio, *use cases*, *contract tests* y los de los *adapters* nuevos. Casi todo el tiempo es de los 8 de Kafka |
| Dominio y *use cases* sin PostgreSQL ni Kafka (`DATABASE_URL` y `KAFKA_BOOTSTRAP_SERVERS` apuntando a puertos cerrados) | **41 passed** en unas décimas de segundo (43 con los ejercicios) |
| `ruff check` y `ruff format --check` | Sin cambios |
| `lint-imports` | 4 contratos cumplidos; con un *import* de SQLAlchemy en el dominio, un repositorio en un *use case* y un DTO de otro *use case*, 3 rotos (sección 0) |
| Esquema OpenAPI (`app.openapi()`, JSON tal cual, sin ordenar) | **Byte a byte igual** al de antes |
| La proyección | Los mismos 322 eventos de Kafka (movimientos de tres hogares en 14 meses, cambios, borrados, membresías y un venenoso), consumidos por el *consumer* del 85 y por el de este módulo en dos bases de datos: **las tres tablas del 85 idénticas**, fila a fila, y el mismo mensaje aparcado (`KeyError('hogar_id')`). La cuarta, `versiones_borradas`, solo existe en la segunda |
| Las respuestas | Las dos versiones con `uvicorn` sobre la **misma** base de datos: **64/64 respuestas idénticas** (*status*, cabeceras y cuerpo) para 16 URLs (los tres *endpoints* con distintos `meses` y `hasta`, `hasta=octubre`, `meses=0`, `meses=37`, otros hogares, `salud`, `openapi.json` y `docs`) × 4 credenciales (miembro, no miembro, sin *token*, *token* basura) |
| `alembic check` | `No new upgrade operations detected.` (y `test_migraciones.py`); `alembic current`: `0003 (head)` |
| Los comandos | `python -m estadisticas.reconstruir --help` y sin `--si`: la misma salida y el mismo código de salida que en el 85 |
| Kafka | Los 7 tests de Kafka real del 85, sin cambiar lo que comprueban (orden por clave, *offsets* confirmados, rebobinar si falla la BD, reconstruir, retraso, venenosos aparcados con su cabecera `error`, `revisado` recuperado y dos *consumers* repartiéndose las particiones), y el de lo ilegible |
| *Frontend* y monolito | Ni un archivo tocado |
| **Lo que cambia a propósito** | Tres cosas, y ninguna la nota Angular: (1) la tabla `versiones_borradas`, para que un mensaje anterior que llegue tras su *tombstone* no resucite nada (§7.4); (2) `hasta` se valida con `Mes`: `?hasta=2026-1` (que el `strptime` del 85 acepta) y `?hasta=9999-12` (un 500 en el 85) son un 422 (§5.4); (3) un mensaje con una **cabecera** que no es UTF-8 se aparca siempre (en el 85, con `errors="replace"`, se aplica si `version` y `esquema` se pueden leer) (§8.1) |

Y las contrapruebas: `lint-imports` rompe con una dependencia prohibida (sección 0); el test con PostgreSQL de verdad falla sin el *savepoint* (§6.3); un *fake* que deja pasar una versión repetida lo caza su *contract test* (ejercicio 3).

---

## 15. `docs/arquitectura.md`: la sección del servicio

El documento de convenciones del 87 y el 88 gana la sección del servicio, para que quien lo toque no tenga que releer este módulo: el árbol, la tabla de equivalencias Django ↔ FastAPI, una petición capa por capa y los contratos.

````markdown
<!-- docs/arquitectura.md (extracto) -->
## 12. El servicio de estadísticas (FastAPI)

**El mismo árbol que una app de Django**, a propósito: quien sabe dónde está algo en `finanzas` sabe dónde está en
`estadisticas/estadisticas/`. Cambian los *adapters* (FastAPI, SQLAlchemy, Kafka) y nada más.

```
estadisticas/estadisticas/
├── domain/                                   Python puro: ni FastAPI, ni SQLAlchemy, ni Kafka, ni Pydantic
│   ├── bo/               movimiento.py → Movimiento, membresia.py → Membresia (fotos con versión, frozen)
│   ├── vo/               mes.py → Mes, periodo.py → Periodo
│   ├── enums/            topic.py → Topic, resultado.py → Resultado
│   ├── exceptions/       evento_invalido_exception.py → EventoInvalidoException (y EsquemaDesconocido…,
│   │                     ConsumidorActivo…, MesMalFormado…): cada una con su decisión (aparcar, parar, 422)
│   ├── events/           movimiento_guardado_event.py → MovimientoGuardadoEvent (y los otros tres); evento.py: la unión
│   ├── services/         interpretacion.py (interpretar: de un mensaje a un evento), medias_por_dia.py
│   ├── read_models/      mes_de_tendencia.py → MesDeTendencia, mes_sin_revisar.py → MesSinRevisar
│   └── repositories/
│       ├── i_movimiento_command_repository.py    IMovimientoCommandRepository (y membresía, progreso)
│       ├── i_movimiento_query_service.py         IMovimientoQueryService (y membresía, progreso)
│       └── queries/      periodo_del_hogar_query.py → PeriodoDelHogarQuery
├── application/
│   ├── procesar_lote_use_case/               i_…, procesar_lote_use_case.py, dtos/procesar_lote_input_dto.py
│   ├── reconstruir_proyeccion_use_case/      i_…, reconstruir_proyeccion_use_case.py
│   ├── obtener_tendencia_use_case/           i_…, obtener_tendencia_use_case.py, dtos/ (input y outputs, Pydantic)
│   ├── obtener_dias_semana_use_case/, obtener_sin_revisar_use_case/
│   ├── shared/           dtos/mensaje_input_dto.py → MensajeInputDTO (un mensaje de Kafka sin Kafka), mes_hasta.py
│   ├── decorators/       with_transaction.py → @with_transaction (async with self.uow)
│   └── ports/            i_unidad_de_trabajo.py, i_aparcados.py, i_trazas.py (+ i_traza.py),
│                         i_grupo_de_consumidores.py, i_reloj.py
├── infrastructure/
│   ├── api/
│   │   ├── app.py        crear_app(): el router principal (monta v1 con su prefijo y los exception handlers)
│   │   ├── dependencies/ usuario_actual.py (el JWT de Django), hogar_permitido.py (Hogar: 404 si no eres miembro)
│   │   ├── exceptions/   mes_mal_formado_handler.py (MesMalFormadoException → 422)
│   │   └── v1/
│   │       ├── routers/  tendencia_router.py → tendencia() (un endpoint por archivo; y salud, dias_semana…)
│   │       ├── schemas/  tendencia_schema.py → Tendencia (el contrato OpenAPI; un schema por archivo)
│   │       ├── router.py el APIRouter de la v1: reúne los de routers/ (el urls.py de Django)
│   │       └── parametros.py  Meses (query param con sus límites)
│   ├── database/
│   │   ├── models/       movimiento_model.py → MovimientoModel (SQLAlchemy 2)
│   │   ├── repositories/ movimiento_command_repository_sql.py → MovimientoCommandRepositorySQL
│   │   │                 movimiento_query_service_sql.py → MovimientoQueryServiceSQL
│   │   ├── metadata.py   puerta de entrada de los modelos (la leen Alembic y el test de migraciones)
│   │   ├── sql/          sqlalchemy_setup.py (los motores), session_context.py, session_manager.py,
│   │   │                 unidad_de_trabajo_sql.py, base.py → Base, repositories/i_database_repository_sql.py
│   │   └── guardado.py   (DataError → EventoInvalidoException), versiones_borradas.py
│   ├── consumer/         consumidor_kafka.py (adapter de entrada: el bucle de Kafka)
│   ├── cli/              reconstruir_cli.py (adapter de entrada: línea de comandos)
│   ├── messaging/        aparcados_kafka.py → AparcadosKafka, grupo_kafka.py → GrupoKafka (adapters de salida)
│   ├── metrics/          retraso_consumidor.py (el gauge del retraso, que publica la API)
│   ├── telemetry/        telemetria.py, trazas_otel.py → TrazasOTel, traza_otel.py → TrazaOTel
│   ├── clock/            reloj_sistema.py → RelojSistema
│   └── container.py      composition root: una función por use case (y las dependencias de FastAPI)
├── ajustes.py            configuración (pydantic-settings). Solo la leen el container y la infraestructura
└── api.py, consumidor.py, reconstruir.py     puntos de entrada (uvicorn, python -m): los comandos de siempre
```

`migraciones/` (Alembic) y `tests/` (en espejo: `domain/{services,vo}`, `application`, `fakes`,
`infrastructure/{api/v1,database/{models,repositories},consumer,telemetry}`) están en la raíz del proyecto.

| Pieza | Django (§1-§11) | FastAPI (este servicio) |
|---|---|---|
| Entrada HTTP | `views/` (una view por archivo) | `routers/` (un endpoint por archivo, con su `APIRouter`) |
| Contrato de la API | `serializers/` | `schemas/` (Pydantic): el nombre de la clase es el del esquema en OpenAPI, por eso no lleva sufijo (como el modelo de Django) |
| Rutas de la app | `infrastructure/api/v1/urls.py` (`DefaultRouter`) | `infrastructure/api/v1/router.py` (`APIRouter` que incluye los de `routers/`) |
| Router principal | `config/api_v1.py` (un `include` por app) | `infrastructure/api/app.py` (`app.include_router(v1, prefix="/estadisticas/v1")`) |
| Errores del dominio → HTTP | El *exception handler* de DRF (`core/infrastructure/api/exceptions/`) | `infrastructure/api/exceptions/` con `app.add_exception_handler` |
| Autorización por hogar | `HogarDesdeUrlMixin` / `RolEnHogar` (adapter de entrada) | La dependencia `hogar_permitido` (`Hogar`), que lee `IMembresiaQueryService` |
| DTOs | `@dataclass(frozen=True)` | Pydantic con `ConfigDict(frozen=True)`; Pydantic prohibido en `domain` |
| Modelos de la BD | Django ORM, `<app>/models.py` como puerta de entrada; la clase conserva su nombre | SQLAlchemy 2, `<x>_model.py` → `<X>Model`; puerta de entrada `database/metadata.py` (el nombre de la clase no está en las migraciones) |
| Implementaciones | `*_orm.py` → `…ORM` | `*_sql.py` → `…SQL` (SQLAlchemy + PostgreSQL) |
| Transacción | `UnidadDeTrabajoDjango` (`atomic`): la de la conexión | `UnidadDeTrabajoSQL(sesion)`: la de una `Session`, que el container comparte con los repositorios; `savepoint()` es `begin_nested()` |
| Migraciones | `makemigrations --check` | `alembic check` y `tests/infrastructure/database/models/test_migraciones.py` |
| Composition root | `container.py`, una función por use case que llaman las views | `container.py`, igual; los routers la piden con `Depends(container.obtener_tendencia)` y esas funciones piden a su vez `Depends(container.sesion)` y `Depends(container.reloj)` |
| Cambiar una pieza en un test | `monkeypatch.setattr(container, …)` | Lo mismo, y en la API `app.dependency_overrides[container.reloj]` |
| Procesos y comandos | `management/commands/`, `tasks/` | `consumer/`, `cli/` y los puntos de entrada de la raíz |

Una petición, capa por capa: `GET /estadisticas/v1/hogares/1/tendencia?meses=3`

1. `infrastructure/api/app.py` → `v1/router.py` → `v1/routers/tendencia_router.py` → `tendencia()`.
2. FastAPI resuelve las dependencias, en orden: `Hogar` (`usuario_actual` comprueba el JWT: 401; `hogar_permitido`
   pregunta a `IMembresiaQueryService`: 404), y después `container.obtener_tendencia`, que monta
   `ObtenerTendenciaUseCase` con la `Session` de la petición (`container.sesion`) y el reloj (`container.reloj`).
   Por último valida los *query params* (`meses`: 422).
3. El router traduce los parámetros a un `ObtenerTendenciaInputDTO` y llama a `caso.ejecutar(entrada)`.
4. `ObtenerTendenciaUseCase` decide el periodo con el dominio (`mes_hasta` → `Mes`, `Periodo.de_meses`) y pide los
   meses a `IMovimientoQueryService.tendencia(PeriodoDelHogarQuery)` y la hora del último evento a
   `IProgresoQueryService`; traduce los *read models* a `TendenciaOutputDTO`. Un `hasta` mal formado sale como
   `MesMalFormadoException` y el *handler* de `api/exceptions/` lo convierte en 422.
5. `MovimientoQueryServiceSQL` agrupa en PostgreSQL (`date_trunc`, `CASE`) y devuelve un `MesDeTendencia` por mes.
6. El router convierte el OutputDTO en el *schema* `Tendencia` (`model_validate(dto, from_attributes=True)`) y FastAPI
   lo serializa. Al terminar la petición, `container.sesion` cierra la `Session`.

Contratos de import-linter (`estadisticas/pyproject.toml`, *steps* del *job* `estadisticas` del CI):

1. `domain` y `application` no importan fastapi, starlette, sqlalchemy, psycopg, confluent_kafka, opentelemetry, jwt,
   pydantic_settings ni `estadisticas.ajustes`. `domain`, además, ni pydantic.
2. Capas, de arriba abajo: puntos de entrada → `infrastructure.api | consumer | cli` → `infrastructure.container` →
   `infrastructure.telemetry` → `infrastructure.database | messaging | metrics | clock` → `application` → `domain`.
3. Los paquetes de los *use cases* son independientes entre sí: lo que comparten va en `application/shared` o en
   `ports`.

El CI ejecuta `tests/domain`, `tests/application` y `tests/fakes` sin PostgreSQL ni Kafka (con `DATABASE_URL` y
`KAFKA_BOOTSTRAP_SERVERS` apuntando a puertos cerrados) y después `tests/infrastructure` con los dos.
````

---

## ✅ Resultado del módulo

El servicio de estadísticas tiene **el mismo árbol que las apps de Django**: `domain/` con sus *business objects* (las fotos con versión `Movimiento` y `Membresia`), *value objects* (`Mes`, `Periodo`), eventos, excepciones, *domain services* (`interpretar`, las medias), *read models* y las interfaces de sus repositorios; `application/` con un paquete por *use case* (interfaz, implementación y DTOs de Pydantic), sus *ports* y lo compartido; e `infrastructure/` con la API (`app.py`, `dependencies/`, `exceptions/`, `v1/{routers,schemas}`), la base de datos (`database/{models,repositories}` con SQLAlchemy), Kafka de entrada (`consumer/`) y de salida (`messaging/`), los comandos (`cli/`), la telemetría, el reloj y `container.py`, que FastAPI usa con `Depends`. 41 tests corren en unas décimas de segundo sin PostgreSQL ni Kafka, los *contract tests* impiden que los *fakes* mientan, un test con PostgreSQL de verdad cubre lo que un *fake* no puede, e import-linter vigila las capas en el CI. Para Angular, para Kafka y para quien opera el servicio no cambia nada: mismo esquema OpenAPI, mismas respuestas byte a byte, mismos comandos y las mismas tablas, más una (`versiones_borradas`) para que un borrado recuerde su versión. Y `docs/arquitectura.md` explica las equivalencias entre Django y FastAPI.

## ❌ Errores típicos

- **Una estructura distinta para el servicio "porque es FastAPI"**: el *framework* cambia los *adapters*, no las capas. Dos mapas para el mismo equipo es un coste que se paga cada día.
- **Importar FastAPI en un *use case*** "solo para `HTTPException`" o `Depends`: el *use case* deja de servir al *consumer* y a los comandos. Las excepciones del dominio se traducen a HTTP en `api/exceptions/`.
- **Devolver el *schema* de la API desde el *use case*** (o usar el mismo modelo de Pydantic para las dos cosas): cambiar el contrato con Angular obliga a tocar la aplicación, y una v2 ya no puede tener otra forma.
- **Una `*_factory.py` dentro de `application/`** para montar el *use case*: tendría que importar los repositorios de SQLAlchemy. La composición va en `infrastructure/container.py`.
- **Una sesión por repositorio**: cada uno en su transacción, y el lote deja de ser atómico. La unidad de trabajo reparte **una** sesión a todos los repositorios del *use case* (los que le pasa el *composition root*).
- **Un *router* `async def` que llama a un *use case* síncrono** (una `Session` normal debajo): cada *query* para el *event loop* entero. O todo asíncrono, como aquí, o *routers* `def` (módulo 85, §6).
- **Abrir la transacción en el *router* o en el repositorio**: en el *router*, la regla "esto va junto" sale de la aplicación; en el repositorio, cada escritura es su propia transacción. Va en el *use case*, con `@with_transaction`.
- **Usar los modelos de SQLAlchemy como *business objects***: el dominio arrastra el ORM (y su *lazy loading* fuera de la `Session`). Fotos con `dataclass` y *mapping* en el repositorio (aquí, un `asdict`).
- **Partir los modelos en archivos y olvidar la puerta de entrada**: Alembic solo ve las tablas de los módulos importados. `metadata.py` los importa todos, y el test de las migraciones avisa.
- **"Leer la versión y luego escribir"** en el *use case*: con dos *consumers* es una *race condition*. La regla se declara en el contrato y SQL la cumple en una sentencia.
- **Confirmar los *offsets* dentro del *use case***: el *use case* no sabe de Kafka, y el *offset* va **después** del `COMMIT`. Es trabajo del *adapter* de entrada.
- **Fiarlo todo a los *fakes***: lo que depende de PostgreSQL (transacciones rotas, *constraints*, tipos) necesita al menos un test con la base de datos de verdad.
- **Renombrar un *endpoint*, un *schema* o cambiar un *docstring*** al reorganizar: son el `operationId`, el nombre del esquema y la descripción en OpenAPI. Igual con un *docstring* en un *schema*.
- **Mover los puntos de entrada**: `estadisticas.api:app` y `python -m estadisticas.consumidor` están en el `Dockerfile` y en `compose.prod.yaml`. Se dejan como módulos de pocas líneas.
- **Leer `ajustes()` al importar `container.py`**: los tests ya no pueden cambiar la configuración. Se lee al montar cada *use case*.

## 🏋️ Ejercicio

Tres ejercicios que ponen a prueba la arquitectura: **reutilizar** un *use case* desde otro *adapter* de entrada, **versionar** la API sin tocar la v1 y **comprobar** que los *contract tests* hacen su trabajo.

1. **Reintentar los aparcados.** Escribe `python -m estadisticas.reintentar`: lee el *topic* de aparcados, devuelve cada mensaje a su forma original (el *topic*, la partición y el *offset* están en la cabecera `origen`) y lo aplica **como lo haría el *consumer***. Debe poder lanzarse varias veces (solo procesa lo nuevo), no releer en la misma pasada lo que vuelva a aparcar y no estropear nada de la proyección. ¿Qué parte de `ProcesarLoteUseCase` no debe hacer en este caso, y por qué?
2. **Una v2 de la tendencia.** `GET /estadisticas/v2/hogares/{hogar_id}/tendencia` devuelve lo mismo que la v1 y, por cada mes, `tasa_ahorro`: qué porcentaje de los ingresos se ahorra (con un decimal; `null` si no hubo ingresos). La v1 y su esquema no pueden cambiar. ¿Dónde va la regla y dónde va la forma de la respuesta?
3. **¿Mienten los *fakes*?** En `MovimientoCommandRepositoryFake.guardar`, cambia `actual.version >= movimiento.version` por `>` (un *fake* que deja pasar una versión repetida). Ejecuta `tests/application` y `tests/infrastructure/database/repositories/test_command_repositories.py`. ¿Qué falla, y qué te dice cada fallo? ¿Qué pasaría si no existieran los *contract tests*?

<details>
<summary>Solución</summary>

### 1. Reintentar los aparcados

Un *adapter* de entrada nuevo, junto al *consumer*:

```python
# estadisticas/infrastructure/consumer/reintentos_kafka.py — reintentar los mensajes aparcados (módulo 89,
# ejercicio 1): `python -m estadisticas.reintentar`
#
# Un segundo adapter de entrada para el MISMO use case que el consumidor (ProcesarLoteUseCase). Lee el topic de
# aparcados desde donde se quedó la última vez (su propio consumer group), devuelve cada mensaje a su forma original
# (topic, partición y offset de la cabecera "origen"; sin "error" ni "origen") y lo aplica. Para cuando se ha
# desplegado el arreglo de lo que hacía fallar esos mensajes.
#
# Se puede lanzar cuando se quiera: la proyección es idempotente por versión, así que un aparcado más viejo que lo
# que ya hay se ignora. Lo que vuelva a fallar se aparca otra vez, al final del topic, y no se relee en esta pasada:
# se lee hasta el final que había al empezar.
import logging
import time
from contextlib import closing
from datetime import UTC, datetime

from confluent_kafka import Consumer, Message, TopicPartition

from estadisticas.ajustes import ajustes
from estadisticas.application.procesar_lote_use_case.dtos.procesar_lote_input_dto import ProcesarLoteInputDTO
from estadisticas.application.shared.dtos.mensaje_input_dto import MensajeInputDTO
from estadisticas.infrastructure import container
from estadisticas.infrastructure.database.sql.sqlalchemy_setup import bucle_con_base_de_datos


def a_mensaje_original(msg: Message) -> MensajeInputDTO:
    cabeceras = {k: v.decode() for k, v in (msg.headers() or [])}
    topic, particion, offset = cabeceras.pop("origen").rsplit("/", 2)
    cabeceras.pop("error", None)
    _tipo, marca_ms = msg.timestamp()
    return MensajeInputDTO(
        topic=topic,
        particion=int(particion),
        offset=int(offset),
        clave=msg.key().decode(),
        valor=msg.value(),
        marca=datetime.fromtimestamp(marca_ms / 1000, UTC),
        cabeceras=cabeceras,
    )


def reintentar(espera_maxima: float = 30) -> int:
    """Reintenta los aparcados pendientes. Devuelve cuántos ha procesado (aplicados, ignorados o reaparcados)."""
    a = ajustes()
    consumidor = Consumer(
        {
            "bootstrap.servers": a.kafka_bootstrap_servers,
            "group.id": f"{a.kafka_grupo}-reintentos",
            "enable.auto.commit": False,
        }
    )
    with bucle_con_base_de_datos() as bucle, closing(consumidor):
        meta = consumidor.list_topics(a.topic_dlq, timeout=10).topics[a.topic_dlq]
        particiones = [TopicPartition(a.topic_dlq, p) for p in meta.partitions]
        # Hasta dónde leer: el final de AHORA (lo que se reaparque en esta pasada queda detrás)
        limites = {tp.partition: consumidor.get_watermark_offsets(tp, timeout=10) for tp in particiones}
        finales = {p: fin for p, (_inicio, fin) in limites.items()}
        asignar = []
        for tp in consumidor.committed(particiones, timeout=10):
            desde = tp.offset if tp.offset >= 0 else limites[tp.partition][0]  # sin nada confirmado: el principio
            if desde < finales[tp.partition]:
                asignar.append(TopicPartition(a.topic_dlq, tp.partition, desde))
        if not asignar:
            return 0
        consumidor.assign(asignar)  # sin subscribe: no hace falta esperar al reparto del grupo
        procesar, total = container.procesar_lote(), 0
        pendientes = {tp.partition for tp in asignar}
        limite = time.monotonic() + espera_maxima
        while pendientes and time.monotonic() < limite:
            lote = [
                m
                for m in consumidor.consume(num_messages=500, timeout=1.0)
                if not m.error() and m.partition() in pendientes and m.offset() < finales[m.partition()]
            ]
            if not lote:
                continue
            # Sin anotar progreso: estos mensajes no son la cabeza de su partición (haría retroceder la marca)
            entrada = ProcesarLoteInputDTO(mensajes=[a_mensaje_original(m) for m in lote], anotar_progreso=False)
            bucle.run(procesar.ejecutar(entrada))
            ultimos = {m.partition(): m.offset() for m in lote}
            consumidor.commit(
                offsets=[TopicPartition(a.topic_dlq, p, o + 1) for p, o in ultimos.items()], asynchronous=False
            )
            total += len(lote)
            pendientes -= {p for p, o in ultimos.items() if o + 1 >= finales[p]}
        return total


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    print(f"Reintentados {reintentar()} mensajes aparcados.")
```

- **El mismo *use case***: `container.procesar_lote()`. La política (transacción, versiones, aparcar lo que siga fallando) no se copia.
- **Su propio *consumer group*** (`estadisticas-reintentos`): Kafka recuerda hasta dónde ha reintentado, así que la siguiente vez solo procesa lo nuevo. Y `assign()` en lugar de `subscribe()`: no hace falta esperar al reparto del grupo.
- **Hasta el final que había al empezar** (`get_watermark_offsets`): lo que vuelva a fallar se aparca **al final del mismo *topic***, y sin este límite se releería en un bucle infinito.
- **Confirma *offsets* a mano** (`commit(offsets=…)`), solo hasta el último procesado de cada partición: si en el lote viene algo de después del límite, no se da por leído.
- **Es seguro lanzarlo cuando quieras**: la proyección es *idempotent* por versión. Si un aparcado es más viejo que lo que ya hay (Django mandó después una versión nueva), se ignora.

Lo que `ProcesarLoteUseCase` **no** debe hacer aquí es **anotar el progreso**: esos mensajes no son la cabeza de su partición, y guardar su *offset* y su marca haría retroceder el "datos de hace X segundos" de la API hasta el siguiente lote normal. Es un dato de la entrada, así que va en el InputDTO, y el *use case* lo respeta:

```diff
diff --git a/estadisticas/estadisticas/application/procesar_lote_use_case/dtos/procesar_lote_input_dto.py b/estadisticas/estadisticas/application/procesar_lote_use_case/dtos/procesar_lote_input_dto.py
--- a/estadisticas/estadisticas/application/procesar_lote_use_case/dtos/procesar_lote_input_dto.py
+++ b/estadisticas/estadisticas/application/procesar_lote_use_case/dtos/procesar_lote_input_dto.py
@@ -10,2 +10,5 @@ class ProcesarLoteInputDTO(BaseModel):
 
     mensajes: list[MensajeInputDTO]
+    # Ejercicio 1: False para mensajes que no vienen de la cabeza del topic (los aparcados que se reintentan);
+    # anotar su offset haría retroceder el progreso de su partición
+    anotar_progreso: bool = True
diff --git a/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py b/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
--- a/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
+++ b/estadisticas/estadisticas/application/procesar_lote_use_case/procesar_lote_use_case.py
@@ -63,11 +63,11 @@ class ProcesarLoteUseCase(IProcesarLoteUseCase):
         sea del mensaje, como una base de datos caída) sale de aquí sin haber confirmado nada."""
         try:
-            await self._aplicar(entrada.mensajes, con_cuidado=False)
-        except _HayVenenososException:
-            await self._aplicar(entrada.mensajes, con_cuidado=True)  # la transacción anterior se deshizo entera
+            await self._aplicar(entrada.mensajes, con_cuidado=False, anotar_progreso=entrada.anotar_progreso)
+        except _HayVenenososException:  # la transacción anterior se deshizo entera
+            await self._aplicar(entrada.mensajes, con_cuidado=True, anotar_progreso=entrada.anotar_progreso)
         return len(entrada.mensajes)
 
     @with_transaction
-    async def _aplicar(self, mensajes: list[MensajeInputDTO], *, con_cuidado: bool) -> None:
+    async def _aplicar(self, mensajes: list[MensajeInputDTO], *, con_cuidado: bool, anotar_progreso: bool) -> None:
         progreso: dict[tuple[str, int], tuple[int, datetime]] = {}
         aparcados = 0
@@ -88,5 +88,6 @@ class ProcesarLoteUseCase(IProcesarLoteUseCase):
                         resultado = Resultado.APARCADO
                 traza.resultado(resultado)
-            progreso[(m.topic, m.particion)] = (m.offset, m.marca)
+            if anotar_progreso:
+                progreso[(m.topic, m.particion)] = (m.offset, m.marca)
         for (topic, particion), (offset, marca) in progreso.items():
             await self.progreso.guardar(topic, particion, offset, marca)
```

El punto de entrada y su capa en import-linter (`infrastructure/consumer/` ya estaba en la capa de los *adapters* de entrada):

```python
# estadisticas/reintentar.py — punto de entrada para reintentar los mensajes aparcados: `python -m
# estadisticas.reintentar` (módulo 89, ejercicio 1)
#
# El código está en infrastructure/consumer/reintentos_kafka.py.
from estadisticas.infrastructure.consumer.reintentos_kafka import main

if __name__ == "__main__":
    main()
```

```diff
diff --git a/estadisticas/pyproject.toml b/estadisticas/pyproject.toml
--- a/estadisticas/pyproject.toml
+++ b/estadisticas/pyproject.toml
@@ -74,5 +74,5 @@ type = "layers"
 containers = ["estadisticas"]
 layers = [
-    "api | consumidor | reconstruir", # puntos de entrada del proceso (uvicorn, python -m)
+    "api | consumidor | reconstruir | reintentar", # puntos de entrada del proceso (uvicorn, python -m)
     "infrastructure.api | infrastructure.consumer | infrastructure.cli", # adapters de entrada (HTTP, Kafka, línea de comandos)
     "infrastructure.container", # composition root: monta los use cases con los adapters de salida
```

Los tests: uno sin infraestructura para el progreso (con `lote(..., anotar_progreso=False)` en `Mundo`), y uno con Kafka de verdad que aparca un mensaje por un "*bug*" del servicio, lo arregla y reintenta:

```diff
diff --git a/estadisticas/tests/application/test_procesar_lote_use_case.py b/estadisticas/tests/application/test_procesar_lote_use_case.py
--- a/estadisticas/tests/application/test_procesar_lote_use_case.py
+++ b/estadisticas/tests/application/test_procesar_lote_use_case.py
@@ -99,2 +99,13 @@ async def test_membresias():
     await caso.ejecutar(lote([mensaje(MEMB, "1:5", None, 3, offset=2)]))
     assert mundo.memoria.membresias == {}
+
+
+# ── Ejercicio 1: reintentar los aparcados ──
+async def test_un_reintento_no_hace_retroceder_el_progreso():
+    mundo = Mundo()
+    caso = mundo.procesar_lote()
+    await caso.ejecutar(lote([movimiento(1, offset=50)]))
+    await caso.ejecutar(
+        lote([movimiento(2, offset=7)], anotar_progreso=False)
+    )  # un aparcado de hace tiempo, reintentado
+    assert set(importes(mundo)) == {1, 2} and mundo.memoria.progreso == {(MOV, 0): (50, MARCA)}
diff --git a/estadisticas/tests/fakes/mundo.py b/estadisticas/tests/fakes/mundo.py
--- a/estadisticas/tests/fakes/mundo.py
+++ b/estadisticas/tests/fakes/mundo.py
@@ -63,6 +63,6 @@ MARCA = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)
 
 
-def lote(mensajes: list[MensajeInputDTO]) -> ProcesarLoteInputDTO:
-    return ProcesarLoteInputDTO(mensajes=mensajes)
+def lote(mensajes: list[MensajeInputDTO], *, anotar_progreso: bool = True) -> ProcesarLoteInputDTO:
+    return ProcesarLoteInputDTO(mensajes=mensajes, anotar_progreso=anotar_progreso)
 
 
diff --git a/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py b/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
--- a/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
+++ b/estadisticas/tests/infrastructure/consumer/test_consumidor_kafka.py
@@ -285,2 +285,47 @@ def test_dos_consumidores_se_reparten_las_particiones(topics):
         parar_a()
         parar_b()
+
+
+# ── Módulo 89, ejercicio 1: reintentar los aparcados ──
+def aparcados_en_kafka() -> int:
+    from confluent_kafka import Consumer, TopicPartition
+
+    c = Consumer(KAFKA | {"group.id": f"contar-{uuid.uuid4()}"})
+    _inicio, fin = c.get_watermark_offsets(TopicPartition(ajustes().topic_dlq, 0), timeout=10)
+    c.close()
+    return fin
+
+
+def test_reintentar_los_aparcados(topics, monkeypatch):
+    from confluent_kafka import Producer
+
+    from estadisticas.domain.bo.movimiento import Movimiento
+    from estadisticas.infrastructure.consumer.reintentos_kafka import reintentar
+
+    original, con_bug = Movimiento.desde_evento.__func__, {"activo": True}
+
+    def desde_evento(cls, pk, datos, version):  # un bug del servicio: el movimiento 2 "no se puede leer"
+        if con_bug["activo"] and pk == 2:
+            raise ValueError("bug en el servicio")
+        return original(cls, pk, datos, version)
+
+    monkeypatch.setattr(Movimiento, "desde_evento", classmethod(desde_evento))
+    publicar(topics, [(1, "-1.00", 1), (2, "-2.00", 2), (3, "-3.00", 3)])
+    p = Producer(KAFKA)
+    p.produce(topics, key=b"4", value=b"{roto", headers=[("version", "4"), ("esquema", "1")])  # este, sin arreglo
+    p.flush(10)
+    parar = en_marcha()
+    try:
+        assert esperar(lambda: set(filas()) == {1, 3} and aparcados_en_kafka() == 2)
+    finally:
+        parar()
+    with sesion() as s:
+        progreso = s.execute(select(ProgresoModel.particion, ProgresoModel.offset)).all()
+
+    con_bug["activo"] = False  # se despliega el arreglo
+    assert reintentar() == 2  # los dos aparcados: el 2 se aplica; el JSON roto se vuelve a aparcar
+    assert str(filas()[2]) == "-2.00" and set(filas()) == {1, 2, 3}
+    assert aparcados_en_kafka() == 3  # el roto, otra vez al final (y no se relee en la misma pasada)
+    with sesion() as s:  # el progreso de las particiones no ha retrocedido
+        assert s.execute(select(ProgresoModel.particion, ProgresoModel.offset)).all() == progreso
+    assert reintentar() == 1  # la siguiente vez, solo lo nuevo: el grupo de reintentos recuerda dónde se quedó
```

El "*bug*" se simula parcheando `Movimiento.desde_evento` con un *flag* que el test apaga (y no con `monkeypatch.undo()`, que desharía también los *topics* de usar y tirar del *fixture*). El mensaje con JSON roto se vuelve a aparcar, y la segunda pasada procesa solo ese.

### 2. Una v2 de la tendencia

**La regla es del dominio** (qué es la tasa de ahorro y qué pasa sin ingresos): un *domain service*, que se prueba sin base de datos:

```python
# estadisticas/domain/services/ahorro.py — la tasa de ahorro (módulo 89, ejercicio 2): qué parte de lo que entra se
# queda
from decimal import Decimal


def tasa_de_ahorro(ingresos: Decimal, ahorro: Decimal) -> Decimal | None:
    """% de los ingresos que se ahorra (negativo si se gasta más de lo que entra), con un decimal.
    None si no hubo ingresos: "cuánto ahorras de nada" no tiene respuesta (y no es 0 % ni -∞ %)."""
    if ingresos <= 0:
        return None
    return (ahorro * 100 / ingresos).quantize(Decimal("0.1"))
```

```python
# estadisticas/tests/domain/services/test_ahorro.py
"""Ejercicio 2: la tasa de ahorro. Sin base de datos."""

from decimal import Decimal

from estadisticas.domain.services.ahorro import tasa_de_ahorro


def test_tasa_de_ahorro():
    assert tasa_de_ahorro(Decimal("2000.00"), Decimal("500.00")) == Decimal("25.0")
    assert tasa_de_ahorro(Decimal("3"), Decimal("1")) == Decimal("33.3")
    assert tasa_de_ahorro(Decimal("1000"), Decimal("-250")) == Decimal("-25.0")  # se gasta más de lo que entra
    assert tasa_de_ahorro(Decimal("0"), Decimal("-50.50")) is None  # sin ingresos no hay tasa
```

**La forma de la respuesta es de la API v2**: sus propios *schemas* en `api/v2/schemas/` (con nombres distintos, porque OpenAPI tiene un solo espacio de nombres para los esquemas), su *router* y su `router.py`, como la v1:

```python
# estadisticas/infrastructure/api/v2/schemas/mes_con_tasa_schema.py (módulo 89, ejercicio 2)
#
# Los schemas de la v2 son suyos: la v1 sigue con los de api/v1/schemas sin enterarse. Nombres distintos de los de la
# v1, porque OpenAPI tiene un solo espacio de nombres para los esquemas.
from decimal import Decimal

from pydantic import BaseModel


class MesConTasa(BaseModel):
    mes: str
    gastos: Decimal
    ingresos: Decimal
    ahorro: Decimal
    tasa_ahorro: Decimal | None  # % de los ingresos; null si no hubo ingresos
```

```python
# estadisticas/infrastructure/api/v2/schemas/tendencia_con_tasa_schema.py (módulo 89, ejercicio 2)
from datetime import datetime

from pydantic import BaseModel

from estadisticas.infrastructure.api.v2.schemas.mes_con_tasa_schema import MesConTasa


class TendenciaConTasa(BaseModel):
    hogar_id: int
    ultimo_evento: datetime | None
    meses: list[MesConTasa]
```

```python
# estadisticas/infrastructure/api/v2/routers/tendencia_router.py — GET /hogares/{hogar_id}/tendencia de la v2
# (módulo 89, ejercicio 2)
#
# Reutiliza el use case y las dependencias de la v1 (mismo JWT, mismo 404) y añade la tasa de ahorro, una regla del
# dominio, con la forma de respuesta de la v2.
from typing import Annotated

from fastapi import APIRouter, Depends

from estadisticas.application.obtener_tendencia_use_case.dtos.obtener_tendencia_input_dto import (
    ObtenerTendenciaInputDTO,
)
from estadisticas.application.obtener_tendencia_use_case.i_obtener_tendencia_use_case import IObtenerTendenciaUseCase
from estadisticas.domain.services.ahorro import tasa_de_ahorro
from estadisticas.infrastructure import container
from estadisticas.infrastructure.api.dependencies.hogar_permitido import Hogar
from estadisticas.infrastructure.api.v1.parametros import Meses
from estadisticas.infrastructure.api.v2.schemas.mes_con_tasa_schema import MesConTasa
from estadisticas.infrastructure.api.v2.schemas.tendencia_con_tasa_schema import TendenciaConTasa

router = APIRouter()


@router.get("/hogares/{hogar_id}/tendencia", response_model=TendenciaConTasa)
async def tendencia(
    hogar_id: Hogar,
    caso: Annotated[IObtenerTendenciaUseCase, Depends(container.obtener_tendencia)],
    meses: Meses = 12,
    hasta: str | None = None,
) -> TendenciaConTasa:
    """Como la v1, y además la tasa de ahorro de cada mes: qué % de los ingresos se ahorra."""
    dto = await caso.ejecutar(ObtenerTendenciaInputDTO(hogar_id=hogar_id, meses=meses, hasta=hasta))
    return TendenciaConTasa(
        hogar_id=dto.hogar_id,
        ultimo_evento=dto.ultimo_evento,
        meses=[MesConTasa(**m.model_dump(), tasa_ahorro=tasa_de_ahorro(m.ingresos, m.ahorro)) for m in dto.meses],
    )
```

```python
# estadisticas/infrastructure/api/v2/router.py — la versión 2 de la API (módulo 89, ejercicio 2)
from fastapi import APIRouter

from estadisticas.infrastructure.api.v2.routers import tendencia_router

router = APIRouter()
router.include_router(tendencia_router.router)
```

```diff
diff --git a/estadisticas/estadisticas/infrastructure/api/app.py b/estadisticas/estadisticas/infrastructure/api/app.py
--- a/estadisticas/estadisticas/infrastructure/api/app.py
+++ b/estadisticas/estadisticas/infrastructure/api/app.py
@@ -12,4 +12,5 @@
 from estadisticas.infrastructure.api.exceptions.mes_mal_formado_handler import mes_mal_formado
 from estadisticas.infrastructure.api.v1.router import router as v1
+from estadisticas.infrastructure.api.v2.router import router as v2
 from estadisticas.infrastructure.database.sql import sqlalchemy_setup
 from estadisticas.infrastructure.metrics.retraso_consumidor import registrar_metrica
@@ -37,6 +38,7 @@ def crear_app() -> FastAPI:
         lifespan=ciclo_de_vida,
     )
-    # El mismo prefijo en desarrollo y detrás de Caddy: sin reescribir rutas. Una v2 sería otro router en api/v2
+    # El mismo prefijo en desarrollo y detrás de Caddy: sin reescribir rutas
     app.include_router(v1, prefix="/estadisticas/v1")
+    app.include_router(v2, prefix="/estadisticas/v2")  # ejercicio 2: la v2 convive con la v1, que no cambia
     app.add_exception_handler(MesMalFormadoException, mes_mal_formado)
     telemetria.instrumentar_api(app)
```

**El *use case* es el mismo** (`ObtenerTendenciaUseCase`, con el mismo OutputDTO), y también las dependencias (mismo JWT, mismo 404 si no eres del hogar): la v2 solo cambia la forma. Es la razón de tener DTOs y *schemas* separados (§3.5). El test comprueba la v2, que la v1 responde lo de siempre y el 404:

```diff
diff --git a/estadisticas/tests/infrastructure/api/v1/test_api.py b/estadisticas/tests/infrastructure/api/v1/test_api.py
--- a/estadisticas/tests/infrastructure/api/v1/test_api.py
+++ b/estadisticas/tests/infrastructure/api/v1/test_api.py
@@ -194,2 +194,16 @@ def test_sin_revisar(token):
         {"mes": "2026-10", "movimientos": 1, "gastos": "0"},
     ]
+
+
+# ── Ejercicio 2: una v2 que convive con la v1 ──
+def test_v2_tendencia_con_tasa_de_ahorro(token):
+    miembro()
+    movimiento(1, "2026-09-03", "-30.00")
+    movimiento(2, "2026-10-01", "2000.00")
+    movimiento(3, "2026-10-02", "-500.00")
+    params = {"meses": 2, "hasta": "2026-10"}
+    v2 = get("/estadisticas/v2/hogares/1/tendencia", token(5), **params).json()
+    assert [(m["mes"], m["tasa_ahorro"]) for m in v2["meses"]] == [("2026-09", None), ("2026-10", "75.0")]
+    v1 = get(f"{URL}/tendencia", token(5), **params).json()  # la v1, igual que siempre
+    assert v1["meses"][1] == {"mes": "2026-10", "gastos": "500.00", "ingresos": "2000.00", "ahorro": "1500.00"}
+    assert get("/estadisticas/v2/hogares/1/tendencia", token(6)).status_code == 404  # mismas dependencias
```

Y la comprobación de que la v1 no cambia, sobre el esquema:

```text
paths v1 iguales: True
esquemas de antes iguales: True
nuevos: ['/estadisticas/v2/hogares/{hogar_id}/tendencia'] ['MesConTasa', 'TendenciaConTasa']
```

`docs/arquitectura.md` recoge el nuevo punto de entrada, la v2 y la nueva capa:

````diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -312,5 +312,5 @@ estadisticas/estadisticas/
 │   │                     ConsumidorActivo…, MesMalFormado…): cada una con su decisión (aparcar, parar, 422)
 │   ├── events/           movimiento_guardado_event.py → MovimientoGuardadoEvent (y los otros tres); evento.py: la unión
-│   ├── services/         interpretacion.py (interpretar: de un mensaje a un evento), medias_por_dia.py
+│   ├── services/         interpretacion.py (interpretar: de un mensaje a un evento), medias_por_dia.py, ahorro.py
 │   ├── read_models/      mes_de_tendencia.py → MesDeTendencia, mes_sin_revisar.py → MesSinRevisar
 │   └── repositories/
@@ -328,12 +328,13 @@ estadisticas/estadisticas/
 ├── infrastructure/
 │   ├── api/
-│   │   ├── app.py        crear_app(): el router principal (monta v1 con su prefijo y los exception handlers)
+│   │   ├── app.py        crear_app(): el router principal (monta cada versión con su prefijo y los handlers)
 │   │   ├── dependencies/ usuario_actual.py (el JWT de Django), hogar_permitido.py (Hogar: 404 si no eres miembro)
 │   │   ├── exceptions/   mes_mal_formado_handler.py (MesMalFormadoException → 422)
-│   │   └── v1/
-│   │       ├── routers/  tendencia_router.py → tendencia() (un endpoint por archivo; y salud, dias_semana…)
-│   │       ├── schemas/  tendencia_schema.py → Tendencia (el contrato OpenAPI; un schema por archivo)
-│   │       ├── router.py el APIRouter de la v1: reúne los de routers/ (el urls.py de Django)
-│   │       └── parametros.py  Meses (query param con sus límites)
+│   │   ├── v1/
+│   │   │   ├── routers/  tendencia_router.py → tendencia() (un endpoint por archivo; y salud, dias_semana…)
+│   │   │   ├── schemas/  tendencia_schema.py → Tendencia (el contrato OpenAPI; un schema por archivo)
+│   │   │   ├── router.py el APIRouter de la v1: reúne los de routers/ (el urls.py de Django)
+│   │   │   └── parametros.py  Meses (query param con sus límites)
+│   │   └── v2/           router.py, routers/tendencia_router.py, schemas/ (TendenciaConTasa…): convive con la v1
 │   ├── database/
 │   │   ├── models/       movimiento_model.py → MovimientoModel (SQLAlchemy 2)
@@ -342,5 +343,5 @@ estadisticas/estadisticas/
 │   │   ├── metadata.py   puerta de entrada de los modelos (la leen Alembic y el test de migraciones)
 │   │   ├── sql/          sqlalchemy_setup.py (los motores), session_context.py, session_manager.py,
│   │   │                 unidad_de_trabajo_sql.py, base.py → Base, repositories/i_database_repository_sql.py
│   │   └── guardado.py   (DataError → EventoInvalidoException), versiones_borradas.py
-│   ├── consumer/         consumidor_kafka.py (adapter de entrada: el bucle de Kafka)
+│   ├── consumer/         consumidor_kafka.py (el bucle de Kafka) y reintentos_kafka.py (los aparcados): de entrada
 │   ├── cli/              reconstruir_cli.py (adapter de entrada: línea de comandos)
 │   ├── messaging/        aparcados_kafka.py → AparcadosKafka, grupo_kafka.py → GrupoKafka (adapters de salida)
@@ -350,5 +351,5 @@ estadisticas/estadisticas/
 │   └── container.py      composition root: una función por use case (y las dependencias de FastAPI)
 ├── ajustes.py            configuración (pydantic-settings). Solo la leen el container y la infraestructura
-└── api.py, consumidor.py, reconstruir.py     puntos de entrada (uvicorn, python -m): los comandos de siempre
+└── api.py, consumidor.py, reconstruir.py, reintentar.py   puntos de entrada (uvicorn, python -m)
 ```
 
@@ -393,6 +394,7 @@ Contratos de import-linter (`estadisticas/pyproject.toml`, *steps* del *job* `es
 1. `domain` y `application` no importan fastapi, starlette, sqlalchemy, psycopg, confluent_kafka, opentelemetry, jwt,
    pydantic_settings ni `estadisticas.ajustes`. `domain`, además, ni pydantic.
-2. Capas, de arriba abajo: puntos de entrada → `infrastructure.api | consumer | cli` → `infrastructure.container` →
-   `infrastructure.telemetry` → `infrastructure.database | messaging | metrics | clock` → `application` → `domain`.
+2. Capas, de arriba abajo: puntos de entrada (`api | consumidor | reconstruir | reintentar`) → `infrastructure.api |
+   consumer | cli` → `infrastructure.container` → `infrastructure.telemetry` → `infrastructure.database | messaging |
+   metrics | clock` → `application` → `domain`.
 3. Los paquetes de los *use cases* son independientes entre sí: lo que comparten va en `application/shared` o en
    `ports`.
````

### 3. ¿Mienten los *fakes*?

```text
FAILED tests/application/test_procesar_lote_use_case.py::test_idempotente_por_version
FAILED tests/infrastructure/database/repositories/test_command_repositories.py::test_solo_gana_una_version_mas_nueva[memoria]
```

Fallan esos dos; los demás pasan.

- **`test_solo_gana_una_version_mas_nueva[memoria]` falla y `[sql]` pasa**: el contrato dice que el *fake* está mal, no el *use case*. Es el diagnóstico que quieres: "tu doble de pruebas no se porta como PostgreSQL".
- **`test_idempotente_por_version` también falla**, porque da la casualidad de que manda el mismo mensaje dos veces. Pero sin el *contract test* verías un *use case* "roto" y lo "arreglarías" en el sitio equivocado; o, si ningún test de *use case* cubriera ese caso, el *fake* mentiría en silencio y todos los tests de *use cases* estarían en verde contra un mundo que no existe.
- **Sin *contract tests***, la única defensa sería que alguien leyera los *fakes* con lupa cada vez que cambia un repositorio. Con ellos, cada *fake* nuevo entra con su contrato.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>¿Haces síncrono o asíncrono el <i>consumer</i> de Kafka de un servicio FastAPI?</summary>

Síncrono en el bucle, con confluent-kafka: es la librería oficial, la más rápida y la que mejor soporta SASL, TLS y las *transactions*, y un *consumer* procesa cada *partition* en orden, así que un *event loop* no tendría nada que solapar; la concurrencia sale de más procesos, como mucho uno por *partition*. La API sí es asíncrona, porque solapa muchas peticiones que esperan a la base de datos. Para no escribir la lógica dos veces, el *consumer* ejecuta los mismos *use cases* asíncronos de la API con un `asyncio.Runner` por proceso. La alternativa todo asíncrona (aiokafka, FastStream) es coherente si el equipo vive en `asyncio`, a cambio de una librería con la seguridad y las *transactions* menos maduras.
</details>

<details>
<summary>¿Cómo aplicas arquitectura hexagonal en FastAPI?</summary>

Con las mismas capas y la misma estructura que en cualquier otro servicio del equipo (en mi caso, las mismas carpetas que las apps de Django): `domain` de Python puro con sus BOs, *value objects*, eventos e interfaces de repositorio (`ABC`); `application` con un paquete por *use case* (interfaz, implementación, DTOs de Pydantic) y sus *ports*; e `infrastructure` con los *adapters*. Los *routers* son *adapters* de entrada que traducen la *request* a un InputDTO, piden el *use case* con `Depends(container.x)` y devuelven un *schema*. El `container.py` es el *composition root*: decide qué implementación va detrás de cada interfaz, y el *consumer* de Kafka y los comandos lo usan igual. En los tests, `app.dependency_overrides` cambia una pieza. Y un import-linter en el CI impide que el dominio importe FastAPI o SQLAlchemy.
</details>

<details>
<summary>¿Dónde pones Pydantic en una arquitectura hexagonal?</summary>

En los bordes y en la aplicación, nunca en el dominio. Los DTOs de los *use cases* son modelos de Pydantic `frozen` (validación en la frontera, inmutables); los *schemas* de la API, otros modelos de Pydantic en `infrastructure/api/v1/schemas/`, porque el nombre de la clase es el del esquema en OpenAPI y cambia por motivos distintos (el contrato con el cliente). El *router* traduce uno en otro con `model_validate(dto, from_attributes=True)`. Así una v2 tiene su forma con el mismo *use case*. El dominio no lo importa (un contrato de import-linter lo prohíbe): BOs y *value objects* son *dataclasses*.
</details>

<details>
<summary>¿Cómo gestionas la transacción con SQLAlchemy si el <i>use case</i> no puede importar SQLAlchemy?</summary>

Con un *port* `IUnidadDeTrabajo` (un *context manager* asíncrono con `savepoint()`) y un *decorator* `@with_transaction` en `application`, que envuelve el método del *use case* en `async with self.uow`: leyendo el *use case* se ve qué es atómico, y la aplicación no conoce SQLAlchemy. La implementación (`UnidadDeTrabajoSQL`) guarda la `AsyncSession` en una `ContextVar`: si ya hay una transacción abierta se une a ella, y si no abre una nueva y hace `COMMIT` o `ROLLBACK` al salir. Le da la sesión a los repositorios que el *composition root* le ha pasado. En los tests, una unidad de trabajo *fake* que copia el estado al empezar y lo restaura si algo falla. La alternativa es envolver el *use case* al montarlo, en el *composition root*: igual de correcta, pero la regla de negocio queda fuera de la aplicación.
</details>

<details>
<summary>¿Cómo haces <i>idempotent</i> un <i>consumer</i> de Kafka?</summary>

Kafka garantiza "al menos una vez": tras un fallo o un *rebalance*, un mensaje puede llegar dos veces. Así que cada mensaje lleva una versión (en mi caso, el id del evento en el *outbox* del productor) y solo se aplica si es más nueva que lo guardado, en **una** sentencia (`INSERT … ON CONFLICT DO UPDATE … WHERE version < excluded.version`), sin "leer y luego escribir". Los *offsets* se confirman a mano **después** del `COMMIT` de la base de datos; si el proceso muere entre los dos, relee el lote y no pasa nada. Eso también permite reconstruir desde el principio de un *topic* compactado.
</details>

<details>
<summary>¿Qué es un <i>poison message</i> y cómo lo tratas?</summary>

Un mensaje que nunca se va a poder procesar (JSON roto, un campo que falta, un valor que no cabe en la columna). Si el *consumer* reintenta, bloquea su partición para siempre. Lo aparco en una *dead letter queue* con el error y su origen (*topic*, partición, *offset*) y sigo. Para no pagar un *savepoint* por mensaje siempre, aplico el lote entero y, solo si falla por un venenoso, lo repito con un *savepoint* por mensaje. Los aparcados se confirman en Kafka antes del `COMMIT`. Y distingo: un error pasajero (la base de datos caída) **no** es venenoso, se reintenta; un formato que no entiendo para el *consumer*. Cuando arreglo la causa, un comando reintenta los aparcados con el mismo *use case*.
</details>

<details>
<summary>¿Cómo pruebas un <i>consumer</i> de Kafka?</summary>

Por capas, y con los tests en espejo del código. La interpretación de los mensajes, con tests unitarios puros. La política del lote (transacción, idempotencia, venenosos, "sin aparcados a salvo no se confirma nada"), con el *use case* y *fakes* que heredan de las interfaces, en milisegundos. Que los *fakes* no mienten, con *contract tests* contra PostgreSQL. Lo que solo PostgreSQL puede demostrar (una transacción rota sin *savepoint*), con el *use case* y los repositorios de verdad. Y el bucle de Kafka (orden por clave, *offsets* confirmados, rebobinar, *rebalance* entre dos *consumers*), con un Kafka real en un contenedor y *topics* de usar y tirar, para no tocar los de desarrollo.
</details>

<details>
<summary>¿Cómo versionas una API en FastAPI?</summary>

Con un `APIRouter` por versión, cada uno con sus *routers* y sus *schemas* (`api/v1/`, `api/v2/`), montados por el router principal con su prefijo. La v2 reutiliza los *use cases* y las dependencias (autenticación, permisos) y cambia la forma de la respuesta; la v1 no se toca. Lo compruebo sobre el esquema OpenAPI: los *paths* y los esquemas de la v1 tienen que salir idénticos. Ojo con los nombres: OpenAPI tiene un solo espacio de nombres para los esquemas, así que los de la v2 necesitan nombres propios.
</details>

<details>
<summary>¿Qué cambia entre aplicar hexagonal a Django y a FastAPI?</summary>

La estructura, nada: las mismas carpetas, las mismas interfaces y los mismos tests en espejo. Cambian los *adapters*. Las *views* son *routers* y los *serializers*, *schemas* de Pydantic; el `urls.py` de la app es un `APIRouter`. En Django la transacción es de la conexión (`atomic`) y los repositorios no la ven; en SQLAlchemy es de una sesión (aquí, una `AsyncSession`), que hay que repartir: la unidad de trabajo se la da a los repositorios del *use case*. Django busca los modelos en `<app>/models.py` y su nombre está en las *migrations*; en SQLAlchemy el nombre da igual, pero Alembic solo ve las tablas de los módulos importados, así que hace falta una puerta de entrada. Y el *composition root*: en Django, funciones que llaman las *views*; en FastAPI, además, el destino de los `Depends`, con `dependency_overrides` para los tests.
</details>

<details>
<summary>¿Cómo demuestras que un cambio de estructura no cambia nada?</summary>

Fijando antes lo observable y comparándolo después. En este servicio: el esquema OpenAPI, byte a byte; la misma secuencia de eventos de Kafka consumida por las dos versiones en dos bases de datos, con las tablas idénticas; las respuestas de las dos versiones sobre la misma base de datos (64 combinaciones de URL y credenciales, idénticas en *status*, cabeceras y cuerpo); `alembic check` sin cambios; los mismos tests (con los mismos nombres); y que los comandos de despliegue dan la misma salida. Y contrapruebas: que import-linter rompe con un *import* prohibido y que los tests nuevos fallan si quito lo que protegen.
</details>
