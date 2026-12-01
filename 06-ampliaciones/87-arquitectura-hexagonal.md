# 87 · Ampliación: arquitectura hexagonal (I): las convenciones y la app de finanzas

> **Viene del 85; el 86 se lee después del 88c.** El despliegue en AWS (86, 86b y 86c) usa la estructura que construyen este módulo y el 88.
>
> **Objetivo:** reorganizar el *backend* de *Gastos* en **arquitectura hexagonal** (*ports and adapters*) sin que el *frontend* note nada: mismas rutas, mismo esquema OpenAPI, mismas *migrations*. En este módulo fijamos **la arquitectura, la estructura de carpetas y las convenciones** (que seguirán los módulos 88 y 89) y refactorizamos la app **`finanzas`** y lo que hace falta de `core`: ***business objects*** y ***value objects*** con sus reglas, ***use cases*** con su interfaz y sus **DTOs** (*data transfer objects*) de entrada y salida, ***command repositories*** y ***query services*** con *read models* (CQRS, *Command Query Responsibility Segregation*), una **API por app** con un *router* principal que solo monta, un ***composition root*** explícito, **tests de dominio y de *use cases* sin base de datos** e **import-linter** en el CI para que el dominio no pueda importar Django. Cada pieza tiene **su carpeta y su archivo**: al abrir la app se ve qué hay sin leer código. Todo **sin cambiar el comportamiento**: cada regla que hoy validan el *serializer* o la base de datos pasa al dominio y la API responde exactamente lo mismo.
>
> **Parte 6 · Ampliaciones.** Parte del Gastos del módulo 85 y no toca el proyecto base: el resultado está en `code_base/4.proyecto-final-ampliado/`. El código de referencia está en los *commits* `87` (el cuerpo del módulo) y `87 ejercicios` de ese repo (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto. Es el primero de tres: el **88** aplica esta estructura al resto de apps de Django y el **89**, al servicio de estadísticas (FastAPI).
>
> **Módulos que se aplican:** 07 y 11 (consultas, agregaciones, ventanas), 09 (transacciones), 15 (*signals*), 26 (Celery), 31 (tests), 33-38 (DRF: *serializers*, permisos, paginación, versiones, errores), 66 (CI), 72-77 (el modelo, comercios, presupuestos y *dashboard* de Gastos), 79 (auditoría), 80 (OpenAPI), 82 (E2E) y 85 (*outbox* y Kafka).
>
> **Documentación oficial:** [Alistair Cockburn: *Hexagonal Architecture*](https://alistair.cockburn.us/hexagonal-architecture/) · [*Architecture Patterns with Python* (Cosmic Python)](https://www.cosmicpython.com/book/preface.html) · [Martin Fowler: CQRS](https://martinfowler.com/bliki/CQRS.html) · [Martin Fowler: *Anemic Domain Model*](https://martinfowler.com/bliki/AnemicDomainModel.html) · [`abc`: *Abstract Base Classes*](https://docs.python.org/3/library/abc.html) · [PEP 544: *Protocols*](https://peps.python.org/pep-0544/) · [`dataclasses`](https://docs.python.org/3/library/dataclasses.html) · [import-linter](https://import-linter.readthedocs.io/en/stable/) · [Django: *Applications* y `AppConfig.ready()`](https://docs.djangoproject.com/en/6.1/ref/applications/) · [Django: `transaction.on_commit`](https://docs.djangoproject.com/en/6.1/topics/db/transactions/#performing-actions-after-commit) · [Django: `Model.save(update_fields=…)`](https://docs.djangoproject.com/en/6.1/ref/models/instances/#specifying-which-fields-to-save) · [DRF: *versioning*](https://www.django-rest-framework.org/api-guide/versioning/) · [Celery: nombres de las *tasks*](https://docs.celeryq.dev/en/stable/userguide/tasks.html#names) · [drf-spectacular: de dónde salen las descripciones](https://drf-spectacular.readthedocs.io/en/latest/faq.html)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El resto del módulo es mucho código; aquí verás **qué problema resuelve cada carpeta**.

### El problema, con un ejemplo que ya conoces

Pregunta sencilla sobre el Gastos del módulo 85: **¿dónde está la regla "un presupuesto tiene que ser mayor que cero"?** En dos sitios: un `validate_importe` del *serializer* (para que la API responda 400 con el error en su campo) y un `CheckConstraint` del modelo (la última defensa). Lo mismo con un presupuesto o una categoría repetidos, una cuenta con un nombre que ya existe o un color que no es un color: cada regla, **escrita dos veces**, en el *serializer* y en la base de datos. Funciona… mientras todo entre por la API. Un comando de `manage.py`, una *task* o el agente de la Parte 7 que creen un presupuesto **no pasan por el *serializer***: con importe cero, lo que les llega es un `IntegrityError` de PostgreSQL, no un error con su campo. Y la regla de "dos niveles de categorías" (ni madre de sí misma, ni tres niveles, ni una categoría con hijas colgando de otra) solo existe en el `validate()` del *serializer*: fuera de la API, **nadie** la comprueba.

Segunda pregunta: **¿qué pasa al crear un gasto?** Abre `finanzas/api/views.py` y verás `perform_create` con un `@transaction.atomic`, `reconocer_comercio` (de `finanzas/services/comercios.py`) y `registrar` (la auditoría, de `core/auditoria.py`). Lo que no verás: un `post_save` en `eventos/receptores.py` escribe el evento en el *outbox* (módulo 85), otro en `finanzas/signals.py` programa con `on_commit` la invalidación del *dashboard*, la comprobación de presupuestos y el aviso por WebSocket. **Cinco archivos de tres apps** para entender un `POST`.

Tercera: **¿cómo pruebas que un lector no puede crear gastos?** Con base de datos, *fixtures*, un cliente HTTP y JWT. Los 68 tests de finanzas necesitan PostgreSQL. Y el día que el agente de IA de la Parte 7 quiera "recategorizar estos gastos", ¿copias `perform_create`? El *backoffice* ya tiene su propia copia de `recategorizar`: las dos auditan cada movimiento, pero son dos copias que hay que mantener iguales a mano.

El patrón de fondo es siempre el mismo: **la lógica de negocio está mezclada con el *framework***, repartida entre *views*, *serializers*, modelos y *signals*. La **arquitectura hexagonal** la pone en el centro, sin Django, y deja a Django en el borde:

- Las **reglas** van en el ***domain***: ***business objects*** (BOs: `Movimiento`, `Categoria`, `Presupuesto`) y *value objects* (`Dinero`, `Mes`) que no pueden existir en un estado inválido.
- **Lo que pasa** en una operación (quién puede, qué se guarda, qué se audita, qué se avisa, en qué transacción) va en un ***use case***, que recibe un **DTO** de entrada (*data transfer object*: un objeto solo con datos, sin comportamiento) y devuelve uno de salida.
- Lo que el núcleo necesita del exterior se declara como una **interfaz** (una clase `ABC`): eso es un ***port***. Django la cumple con un ***adapter***. De ahí el otro nombre del patrón: *ports and adapters*.
- **Quién monta qué** se decide en un solo sitio: el ***composition root*** (`infrastructure/container.py`).
- **Que nadie se salte las capas** lo vigila el CI con **import-linter**.

Y una cosa más, que se nota el primer día en un proyecto grande: **encontrar cada pieza**. Tres carpetas (`domain`, `application`, `infrastructure`) con todos los archivos juntos no dicen dónde están los BOs, los DTOs o los modelos de la base de datos. Por eso en *Gastos* cada capa tiene **una carpeta por tipo de pieza** y cada clase **su archivo**, con nombres que dicen lo que son: `bo/movimiento.py`, `i_movimiento_command_repository.py`, `registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py`, `database/models/movimiento_model.py`.

### La idea en una imagen

![Ports and adapters en finanzas: adapters de entrada a la izquierda, use cases y dominio en el centro, adapters de salida a la derecha, container.py abajo](img/87-hexagono.svg)

- **El centro no conoce a nadie.** `domain` y `application` son Python puro: ni `django`, ni `rest_framework`, ni `celery`. Por eso se prueban en milisegundos.
- **A la izquierda, quien pide** (*driving adapters*): la API REST, los *receivers*, las *tasks* de Celery, un comando de `manage.py` y, en la Parte 7, las *tools* del agente. Todos llaman **al mismo *use case***.
- **A la derecha, lo que el núcleo usa** (*driven adapters*): repositorios del ORM, el reconocimiento de comercios con trigramas, el publicador de eventos, la auditoría, la transacción. Cada uno **hereda de una interfaz** que el núcleo declara.
- **La lectura tiene su propio camino** (**CQRS**: un camino para escribir y otro para leer): *use cases* de consulta y ***query services*** con su interfaz, que usan todo el ORM por dentro, no cargan BOs y devuelven *read models* (también los listados paginados).

Es como **un portátil y los cargadores de viaje**. El portátil (el dominio y los *use cases*) tiene un conector USB-C (la interfaz): no sabe en qué país está. En cada país usas un cargador distinto (el *adapter*: el del ORM, el *fake* de los tests). Y quien elige el cargador al llegar al hotel eres tú, una vez (el *composition root*), no el portátil.

| | Django "gordo" (hasta el 85) | Hexagonal (desde el 87) |
|---|---|---|
| Regla de negocio | *Serializer* **y** `CheckConstraint` (solo protege la entrada por la API) | BO o *value object* (y la *constraint* como última defensa) |
| Una operación | `perform_create` + *signals* ocultos | Un *use case* que se lee de arriba abajo |
| Transacción | `@transaction.atomic` en la *view* (cuando alguien se acuerda) | `with self.uow:` en el *use case*, siempre (`uow`: *unit of work*, la transacción) |
| Eventos y avisos | `post_save` en otra app | El *use case* los publica; un *adapter* los traduce |
| Probar "un lector no puede" | BD + HTTP + JWT | `actor(Rol.LECTOR)` y un *fake*: 1 ms |
| Reutilizar desde Celery o el agente | Copiar código de la *view* | `container.registrar_movimiento().ejecutar(entrada)` |

### La estructura, de un vistazo

![Una app por dentro: domain con bo, vo, enums, exceptions, events, services, read_models y repositories; application con un paquete por use case y sus dtos, shared y ports; infrastructure con api/v1, database, messaging, cache, signals, tasks y container.py](img/87-estructura.svg)

- **Una carpeta por tipo de pieza, un archivo por clase.** El nombre del archivo es el de la clase en `snake_case`: `importe_cero_exception.py` → `ImporteCeroException`.
- **Las interfaces llevan el prefijo `i_`** y son clases `ABC`. Todas las que declara el núcleo para hablar con el exterior son ***ports***; dónde va cada una depende de lo que hace. Las que guardan y leen datos del dominio (*command repositories* y *query services*), en `domain/repositories/`, junto a los BOs y *read models* que reciben y devuelven. Las de servicios técnicos que usan los *use cases* (transacción, reloj, auditoría, publicador de eventos, reconocer comercios), en `application/ports/`: la carpeta se llama `ports` por costumbre, no porque las otras no lo sean. La interfaz de cada *use case* va junto a su implementación.
- **Un paquete por *use case***, con su interfaz, su implementación y sus **DTOs** (`dtos/*_input_dto.py`). Un DTO de salida que comparten varios va en `application/shared/dtos/`.
- **La base de datos, separada**: `infrastructure/database/models/` (un modelo de Django por archivo) y `infrastructure/database/repositories/` (las implementaciones `*_orm.py`). `finanzas/models.py` sigue existiendo como **puerta de entrada**: Django busca ahí los modelos.
- **Estructura en inglés, dominio en castellano**: `registrar_movimiento_use_case`, `i_movimiento_command_repository`, `MovimientoOutputDTO`.

### El recorrido de una petición

![POST /api/v1/hogares/3/movimientos/: config/urls.py y config/api_v1.py montan; la app enruta a MovimientoViewSet; el serializer produce el InputDTO; el container monta el use case; el use case orquesta; el BO decide; el command repository guarda; la response sale de un query service](img/87-peticion.svg)

- **El *router* principal solo monta**: `config/api_v1.py` tiene un `include` por app y nada más. **Cada app es dueña de sus *endpoints*** (`finanzas/infrastructure/api/v1/urls.py`).
- **La *view* solo traduce**: *serializer* → `RegistrarMovimientoInputDTO` → `ejecutar()` → *response* leída con un *use case* de consulta (`ObtenerMovimientoUseCase`).
- **El BO decide** (`Movimiento.registrar` comprueba importe, concepto y fecha) **antes** de abrir la transacción; el *use case* orquesta; el *command repository* traduce el BO a su fila con un *mapper*.
- **Movimiento, auditoría y evento del *outbox***, en la misma transacción del *use case*. Los avisos internos, cuando se confirma.

### Si vienes de otro proyecto: los mismos conceptos con otros nombres

Cada equipo bautiza estas piezas a su manera. Estas son las equivalencias más habituales:

| En otros proyectos | En *Gastos* |
|---|---|
| *Command model* de entrada y de salida (`*_command_model_input.py`, `*_command_model_output.py`), a veces en una carpeta `serializers/` del *use case* | **DTOs** del *use case*: `dtos/*_input_dto.py` (`…InputDTO`) y `*_output_dto.py` (`…OutputDTO`). No se llaman *serializers* para no confundirlos con los de DRF, que son el *adapter* HTTP |
| `interface/`, `interfaces/` | Archivos `i_*.py` (clases `ABC` con prefijo `I`) en `domain/repositories/` y `application/ports/` |
| `write_models/` y `read_models/` (en infraestructura) | ***Command repository*** (`*_command_repository_orm.py`) y ***query service*** (`*_query_service_orm.py`), en `infrastructure/database/repositories/`. En *Gastos*, *read model* es lo que **devuelve** un *query service* (`domain/read_models/`) |
| `database/sql/models/` | `infrastructure/database/models/` |
| `*_factory.py` junto al *use case* | Una función de `infrastructure/container.py` (`registrar_movimiento()`) |
| `entities/`, `models/` del dominio | `domain/bo/` (*business objects*) |

### Pruébalo: un *use case* con su interfaz, su DTO y su *fake*, sin Django

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/87-hexagono/`, fuera de Gastos. Crea ahí `hexagono.py` con el código de abajo y ejecútalo con el comando. Es Python estándar: no necesitas instalar nada, ni proyecto, ni *virtual environment* (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
time python3 hexagono.py   # Python 3.13, nada más
```

```python
# hexagono.py — un use case con su interfaz, su DTO y un fake, sin Django ni base de datos
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


class ImporteCeroException(Exception):
    pass


@dataclass(eq=False)
class Movimiento:  # BO: la regla viaja con él, venga de donde venga
    concepto: str
    importe: Decimal
    id: int | None = None

    def __post_init__(self):
        if self.importe == 0:
            raise ImporteCeroException("El importe no puede ser cero.")


class IMovimientoCommandRepository(ABC):  # interfaz: lo que el use case necesita, no cómo se hace
    @abstractmethod
    def guardar(self, m: Movimiento) -> None: ...


@dataclass(frozen=True)
class RegistrarMovimientoInputDTO:  # lo que entra al use case: datos planos, sin request ni modelos
    concepto: str
    importe: str


class RegistrarMovimientoUseCase:  # orquesta; no sabe de HTTP, de SQL ni de Django
    def __init__(self, movimientos: IMovimientoCommandRepository):
        self.movimientos = movimientos

    def ejecutar(self, entrada: RegistrarMovimientoInputDTO) -> int:
        m = Movimiento(entrada.concepto, Decimal(entrada.importe))
        self.movimientos.guardar(m)
        return m.id


class MovimientoCommandRepositoryFake(IMovimientoCommandRepository):  # un adapter: el fake de los tests
    def __init__(self):
        self.filas: dict[int, Movimiento] = {}

    def guardar(self, m: Movimiento) -> None:
        m.id = len(self.filas) + 1
        self.filas[m.id] = m


class RepositorioAMedias(IMovimientoCommandRepository):  # se le ha olvidado guardar()
    pass


repo = MovimientoCommandRepositoryFake()
caso = RegistrarMovimientoUseCase(repo)  # esto es lo que hace container.py, con el repositorio del ORM
print("id:", caso.ejecutar(RegistrarMovimientoInputDTO("Pan", "-1.20")))
try:
    caso.ejecutar(RegistrarMovimientoInputDTO("Nada", "0"))
except ImporteCeroException as e:
    print("rechazado:", e)
try:
    RepositorioAMedias()
except TypeError as e:
    print("TypeError:", e)
print("guardados:", len(repo.filas), "| ¿Django cargado?", "django" in __import__("sys").modules)
```

```text
id: 1
rechazado: El importe no puede ser cero.
TypeError: Can't instantiate abstract class RepositorioAMedias without an implementation for abstract method 'guardar'
guardados: 1 | ¿Django cargado? False

real	0m0.030s
```

Lo que tienes que ver:

- **La regla vive en el BO**: no hay forma de construir un `Movimiento` con importe cero, lo pida la API, un ticket o un test.
- **El *use case* no sabe dónde se guarda.** Cambia el *fake* por un repositorio que haga `Movimiento.objects.create(...)` y `RegistrarMovimientoUseCase` no cambia ni una línea. Eso es lo que hace `container.py` en Gastos.
- **La interfaz es un contrato que se comprueba**: `RepositorioAMedias` hereda de `IMovimientoCommandRepository` sin implementar `guardar` y Python no deja ni crearlo. Con `typing.Protocol` ese fallo solo lo vería un *type checker*.

¿Y si mañana alguien, con prisa, importa Django en el dominio? En el repositorio de Gastos, con un `from django.utils import timezone` en `finanzas/domain/bo/movimiento.py` y un import del modelo en un *use case*, `uv run lint-imports` (y el CI) dice exactamente dónde (salida recortada):

```text
El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos BROKEN
finanzas: cada capa solo importa las de debajo BROKEN
El shared kernel no depende de ninguna app KEPT

finanzas.domain is not allowed to import django:

-   finanzas.domain.bo.movimiento -> django (l.6)

finanzas.application is not allowed to import finanzas.infrastructure.database:

- 
finanzas.application.registrar_movimiento_use_case.registrar_movimiento_use_case
-> finanzas.infrastructure.database.models.movimiento_model (l.13)
```

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| ***Business object*** (`domain/bo/movimiento.py`) | Las reglas viajan con el dato: no existe un objeto inválido | Reglas repartidas entre *serializer* y BD; cada nuevo punto de entrada tiene que repetirlas (§1) |
| ***Value object*** (`Dinero`, `Mes`) | Céntimos exactos con su redondeo; "un mes" en vez de "una fecha que debe ser día 1" | `float` que pierde céntimos, `replace(day=1)` copiado en cinco sitios |
| ***Use case*** con su interfaz (`RegistrarMovimientoUseCase`) | Una operación completa, legible y reutilizable: rol, transacción, auditoría, eventos | La lógica vive en la *view*; Celery, el *backoffice* o el agente la copian (y la copian mal) |
| **DTOs** (`RegistrarMovimientoInputDTO`, `MovimientoOutputDTO`) | Entrada y salida explícitas y tipadas del *use case*, sin `request` ni modelos | El *use case* recibe un `request.data` (y depende de DRF) o devuelve modelos de Django |
| **Interfaz** (`IMovimientoCommandRepository`, una `ABC`) | El núcleo dice QUÉ necesita sin depender de CÓMO, y el contrato se comprueba | El *use case* importa el ORM: adiós a probarlo sin BD |
| ***Command repository*** + *mapper* (`MovimientoCommandRepositoryORM`) | Traduce BO ↔ fila y *constraint* ↔ error del dominio | `IntegrityError` → 500; *mapping* repetido en cada *view* |
| ***Query service*** + *read model* (`IMovimientoQueryService` → `Pagina[MovimientoListado]`) | Leer con todo el ORM (anotaciones, ventanas, paginación) sin cargar BOs, detrás de una interfaz que vale para la API, un comando o el agente | Repositorios con 30 métodos de lectura, cargar 10.000 BOs para un listado, o un listado que solo sabe pedir la API |
| ***Composition root*** (`infrastructure/container.py`) | Un solo sitio decide qué *adapter* va detrás de cada interfaz | Cada *view* hace `UseCase(Repo(), Auditoria(), …)`: DI repetida e imposible de cambiar en un test |
| **API por app** + *router* principal (`config/api_v1.py`) | Cada app es dueña de sus *endpoints*; el principal solo monta | Un `urls.py` central que todos tocan y que hay que desmontar para mover una app |
| ***Fakes*** + ***contract tests*** | Tests de *use cases* en milisegundos que no mienten | Sin *fakes*, todo con BD (lento); sin *contract tests*, *fakes* que se portan distinto que el ORM |
| **import-linter** en el CI | Las capas no se degradan con el tiempo | A los tres meses, alguien importa el modelo en el dominio "solo esta vez" |

### Dónde encaja en Gastos

- **Antes**: el Gastos del módulo 85, organizado como una app de Django típica (*fat models / fat views*). Código en `code_base/4.proyecto-final-ampliado/`: lo que cambia este módulo, en `87` y `87 ejercicios` (en el repo, el 86 va antes y su *commit* `86 ejercicios` es el padre del `87`; nada de lo que este módulo toca viene del 86).
- **En este módulo**: `backend/finanzas/` entero, el *shared kernel* en `backend/core/{domain,application,infrastructure}`, `hogares/api/base.py` (la base de los recursos por hogar), el *router* principal `config/api_v1.py`, los *imports* de las demás apps, `docs/arquitectura.md`, los contratos de `pyproject.toml` y el *job* `arquitectura` de `.github/workflows/ci.yml`.
- **Después**: el **88** aplica la misma estructura a hogares, usuarios, tickets, importaciones, informes, notificaciones, *backoffice* y eventos; el **89**, al servicio de estadísticas en FastAPI. La **Parte 7** (agentes) se apoya en esto: sus *tools* serán *driving adapters* que llaman a los mismos *use cases*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "¿En qué se diferencia un <i>use case</i> de un <code>services.py</code> de Django de los de siempre?"</summary>

En lo que **no** sabe. Un `services.py` típico recibe modelos, hace `transaction.atomic`, consulta el ORM y lanza *signals*: es lógica de negocio pegada a Django. Un *use case* recibe un DTO con datos planos y un `Actor`, y habla con el exterior solo a través de interfaces; por eso se prueba con *fakes* sin base de datos y se puede llamar igual desde una *view*, una *task* o un comando. Y en lo que **sí** hace: orquesta (rol, transacción, auditoría, eventos). Un *use case* que solo reenvía a otra función es ceremonia: sobra.
</details>

<details>
<summary>2. ¿Por qué el listado de movimientos no pasa por un <i>command repository</i> ni crea BOs?</summary>

Porque leer no cambia nada: no hay reglas que proteger. El listado necesita lo mejor del ORM (`select_related`, `annotate(Count(...))`, paginación por cursor, filtros) y cargar 10.000 BOs para enseñar 50 sería absurdo. Es **CQRS**: escritura por BOs y *command repositories*; lectura por un *use case* de consulta (`ListarMovimientosUseCase`) que pide a `IMovimientoQueryService` una `Pagina[MovimientoListado]`: el ORM filtra y pagina por dentro, y fuera solo salen *read models* planos.
</details>

<details>
<summary>3. Si los <i>use cases</i> se prueban con <i>fakes</i>, ¿cómo sabes que el <i>fake</i> se porta como el ORM?</summary>

Con ***contract tests***: los **mismos** tests se ejecutan contra el *fake* y contra el *command repository* del ORM (un `pytest` *fixture* parametrizado). Si el *fake* no detecta un nombre de categoría repetido o devuelve un movimiento de otro hogar, el test del *fake* falla. Sin eso, los tests de los *use cases* pueden estar en verde contra un mundo que no existe.
</details>

<details>
<summary>4. Si el <i>use case</i> ya exige el rol, ¿por qué la <i>view</i> lo sigue comprobando?</summary>

Por dos motivos. **Comportamiento**: DRF comprueba permisos **antes** de validar, así que un lector que manda datos inválidos recibe 403, no 400, como siempre; sin la comprobación en la *view*, el orden cambiaría. **Rapidez**: no se valida nada para alguien que no puede. Pero la **autoridad** es el *use case*: otros *adapters* (Celery, un comando, el agente) no pasan por la *view*. Para no tener dos fuentes de verdad, la *view* lee los roles **del propio *use case*** (`roles_de(RegistrarMovimientoUseCase, …)`).
</details>

<details>
<summary>5. ¿Por qué la <i>factory</i> de un <i>use case</i> no vive en <code>application/</code>, junto a él?</summary>

Porque para montarlo hay que nombrar los *adapters* concretos (`MovimientoCommandRepositoryORM`, `AuditoriaDjango`…), y `application` no puede importar `infrastructure`: la regla de dependencias (y import-linter) lo impide. El papel de la *factory* lo hace una función de `infrastructure/container.py`, la única pieza que conoce a la vez los *use cases* y los *adapters*.
</details>

> **Ahora sí, el detalle.** Por qué refactorizar, con el código real (§1); hexagonal de verdad frente a hexagonal de carpetas, y cuándo no merece la pena (§2); las decisiones, la estructura y sus alternativas (§3); el mapa antes/después (§4); el *shared kernel* (§5); el dominio (§6); los *use cases* y sus DTOs (§7, con el `If-Match` repartido por capas en §7.8); la base de datos y la lectura (§8); eventos, *receivers* y *tasks* (§9); el *composition root* (§10); la API y el *router* principal (§11); las demás apps (§12); los tests en espejo (§13); import-linter y CI (§14); la verificación (§15) y lo que viene en el 88 y el 89 (§16).

---

## 1. Por qué: el Django "gordo" de *Gastos*, con su código

Antes de mover un archivo, conviene tener claro **qué duele**. No es "porque hexagonal es mejor": son problemas concretos del código del módulo 85 que cualquier persona nueva en el proyecto acabaría pisando.

### 1.1 Una operación repartida en cinco archivos

Así se creaba un movimiento:

```python
# backend/finanzas/api/views.py (extracto)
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
```

Parece completo, pero falta la mitad. Al hacer `serializer.save()`, Django emite `post_save` y se ejecutan dos *receivers* de dos apps:

```python
# backend/eventos/receptores.py (extracto)
@receiver(post_save, sender=Movimiento, dispatch_uid="eventos_movimiento_guardado")
def al_guardar_movimiento(sender, instance, created, raw=False, **kwargs):
    if raw:  # loaddata: no es un cambio de la aplicación
        return
    registro.movimiento_guardado(instance, creado=created)
```

```python
# backend/finanzas/signals.py (extracto)
@receiver([post_save, post_delete], sender=Movimiento, dispatch_uid="finanzas_movimiento_cambiado")
def al_cambiar_movimiento(sender, instance, **kwargs):
    """Cambios de uno en uno (API, backoffice, tickets) → la misma señal que los cambios en bloque."""
    hogar_id, meses = instance.hogar_id, instance.meses_afectados()
    instance._fecha_cargada = instance.fecha  # el siguiente save() de esta misma instancia parte de aquí
    transaction.on_commit(lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=hogar_id, meses=meses))
```

Y de `movimientos_cambiados` cuelgan otros tres *receivers* (presupuestos, *dashboard* y WebSocket) en `finanzas/signals.py` y `notificaciones/receivers.py`. **La transacción es de la *view***: un `@transaction.atomic` en cada `perform_*` (módulo 73), porque sin él el movimiento, su auditoría y su evento del *outbox* irían cada uno por su lado. Funciona, pero cualquier punto de entrada nuevo (una *task*, un comando, el agente de la Parte 7) tendría que acordarse del `atomic`, del comercio y de la auditoría.

### 1.2 Cada regla, en dos sitios… o en uno que no basta

| Regla | Dónde está | Qué cuesta |
|---|---|---|
| El importe de un movimiento no es cero | `validate_importe` del *serializer* **y** `CheckConstraint` | Dos copias; fuera de la API, un `IntegrityError` en vez de un error con su campo |
| Un presupuesto es mayor que cero | `validate_importe` **y** `CheckConstraint` | Igual |
| Un presupuesto por categoría y mes | `validate()` con `repetido()` **y** `UniqueConstraint` | Igual; y con dos peticiones a la vez, la comprobación previa pasa en las dos (decide la *constraint*) |
| Nombre de cuenta único en el hogar | `validate_nombre` **y** `UniqueConstraint` | Igual (DRF no la ve sola: `hogar` no es un campo del *serializer*) |
| Nombre de categoría único en su nivel | `validate()` con `repetido()` **y** `UniqueConstraint` | Igual |
| El color es `#rrggbb` | `validate_color` **y** `CheckConstraint` | Igual |
| Dos niveles de categorías | Solo `validate()` del *serializer* | Fuera de la API, **nadie** la comprueba |

La regla de los niveles, entera:

```python
# backend/finanzas/api/serializers.py (extracto)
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
```

Tres comprobaciones bien hechas… en un *serializer*. Un `PATCH` de `padre` que llegue por otro camino (el *backoffice*, una *task*, un comando, el agente) no pasa por aquí, y la base de datos no tiene ninguna *constraint* que lo impida.

Y hay efectos que dependen de piezas sueltas que hay que conocer: que **borrar un presupuesto** invalide el *dashboard* depende de que el *receiver* escuche también `post_delete`; que **cambiar la fecha de un gasto a otro mes** rearme la alerta del mes de antes depende de que el modelo recuerde con qué fecha se cargó (`from_db`, módulo 76); que **crear un presupuesto** responda con `gastado` depende de que la *view* relea la instancia con su anotación. Todo funciona, pero nada de eso se ve leyendo la operación.

> 🔎 **Antes de mover nada, fija el comportamiento.** `test_reglas_api.py` (§13) prueba esas reglas y esos efectos **desde la API**, sin saber nada de capas: un error 400 con su campo para cada regla, la jerarquía intacta, `gastado` en la *response*, el *dashboard* y la alerta al día, y la auditoría con los mismos cambios de siempre. Copiado al código del módulo 85, pasa entero salvo el que comprueba el nombre de la *task* (importa el módulo nuevo):
>
> ```text
> FAILED finanzas/tests/test_reglas_api.py::test_la_tarea_conserva_su_nombre - ...
> 1 failed, 6 passed, 1 warning in 1.22s
> ```
>
> En el 87 pasa entero: es la prueba de que el refactor **no cambia nada** de lo que se ve desde fuera.

### 1.3 Todo se prueba con base de datos

Los 68 tests de `finanzas/tests` usaban PostgreSQL, incluso `test_normalizar` (una función pura de texto). Para comprobar "un lector no puede recategorizar" había que crear usuario, hogar, membresía, cuenta, categoría y movimientos, y hacer un `POST` con un cliente autenticado. No es grave con 68 tests; lo es con 300, y sobre todo **condiciona lo que se prueba**: lo caro de preparar no se prueba.

### 1.4 Lógica copiada

El *backoffice* (módulo 79) tiene su propio `recategorizar`:

```python
# backend/backoffice/api/views.py (extracto)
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
            eventos.movimientos_cambiados(antes)  # update() no emite post_save: eventos a mano (módulo 85)
            for mov in Movimiento.objects.filter(pk__in=antes):
                registrar(mov, M, request.user, antes=antes[mov.pk])
            transaction.on_commit(
                lambda: movimientos_cambiados.send_robust(sender=Movimiento, hogar_id=categoria.hogar_id, meses=meses)
            )
        return Response({"hechos": n, "omitidos": len(set(ids)) - n})
```

Hace lo mismo que el de la API, auditoría incluida: **dos copias de una operación** que hay que mantener iguales a mano (cambiar la regla, o qué se audita, son dos cambios). En este módulo el de la API pasa a `RecategorizarMovimientosUseCase`; el del *backoffice* es del 88, y ya está apuntado en `docs/arquitectura.md`: allí llamará al mismo *use case* y la operación existirá **una vez**.

### 1.5 Lo que funcionaba (y se queda)

**El lado de lectura está bien**: `MovimientoQuerySet` (`del_mes`, `con_detalle`), la `Subquery` correlacionada de `con_gastado` (módulo 76), el *dashboard* con agregación condicional, ventanas y *cache* versionada (módulo 77). Eso no se convierte en BOs ni en *command repositories*: se mueve a `infrastructure/database/` y se llama ***query service***. Tampoco cambia el modelo de datos: **ni una *migration***.

---

## 2. Hexagonal de verdad frente a hexagonal de carpetas

Es fácil "hacer hexagonal" creando carpetas `domain/`, `application/` e `infrastructure/` y moviendo archivos. El resultado tiene la ceremonia y ninguna de las ventajas. Estos son los síntomas que he visto en proyectos reales de Django que se llamaban hexagonales, y lo que hace *Gastos* en su lugar:

| Síntoma de "hexagonal de carpetas" | Por qué no sirve | En *Gastos* |
|---|---|---|
| **Dominio anémico**: `domain/` son DTOs y unos *domain services* que lo hacen todo | Las reglas siguen sueltas; un objeto inválido existe hasta que alguien llama al *service* correcto | BOs con invariantes (`Movimiento` no puede tener importe cero; `Categoria.colgar_de` protege los dos niveles) y *value objects* (`Dinero` con su redondeo, `Mes`). *Domain services* (`domain/services/`) solo para lo que no es de un BO (`reordenar`, `por_defecto`) |
| ***Use cases* que solo reenvían**: `execute()` llama a un *service* y ya | Una capa más que leer, cero valor | El *use case* orquesta y es dueño de la **transacción**, la **autorización por hogar** y la **publicación de eventos** (*outbox*). Si no orquesta nada, no se escribe (las cuentas, §3.12) |
| **Sin *composition root***: cada *view* hace `UseCase(Service(DjangoReadModel(), DjangoWriteModel()))` | DI repetida en cada *view*, imposible de cambiar en un test | `finanzas/infrastructure/container.py`: una función por *use case*. Las *views*, *tasks*, *receivers* y comandos piden el *use case* montado |
| **`try/except` en cada *view*** para traducir excepciones a HTTP | Formatos de error distintos por endpoint; se olvida uno y es un 500 | Un único *exception handler* de DRF (`core/infrastructure/api/exceptions/manejador_errores.py`, módulo 38) traduce `DominioException`; con `campo`, en el formato de validación de siempre |
| **Parsear la *request* a mano** (`request.GET.get("mes")`) | Sin validación, sin OpenAPI | Los *serializers* de DRF son el *adapter* de entrada: validan formato y producen los datos del InputDTO (`a_dominio()`) |
| **Nombres confusos o todo junto** (un `helpers.py` compartido sin fronteras, `domain/` con veinte archivos sueltos) | Nadie sabe qué es qué ni dónde poner lo nuevo | Una carpeta por tipo de pieza y un archivo por clase (§3.1), sufijos que dicen lo que es cada cosa (`_command_repository_orm`, `_input_dto`) y un *shared kernel* pequeño y explícito (`core/domain`) |
| **Casi sin tests por capa** | Se paga la ceremonia y no se cobra la ventaja principal | `tests/domain` y `tests/application` sin BD (*fakes* en memoria), `tests/infrastructure` con BD, *contract tests* y import-linter en el CI |

### Cuándo NO merece la pena

Hexagonal tiene un coste: más archivos (y con una estructura explícita, muchos más), *mapping* entre BO y modelo, y una curva para quien llega. No lo pagaría en:

- **Un CRUD sin reglas** (un panel de administración, un catálogo): DRF + `ModelViewSet` es imbatible. En *Gastos*, las **cuentas** se quedan así (§3.12).
- **Un prototipo** o algo que vive semanas: la arquitectura protege el cambio a largo plazo; si no hay largo plazo, sobra.
- **Un equipo que no la va a mantener**: unas capas que nadie vigila se degradan en "carpetas" en meses. Sin import-linter (o equivalente) en el CI, no la haría.
- **Lógica que es sobre todo de lectura** (*reporting*, *dashboards*): un buen *query service* basta. No hay invariantes que proteger.

En *Gastos* sí compensa: hay **reglas** repartidas entre *serializers* y base de datos (§1.2), **varios puntos de entrada** para las mismas operaciones (API, *backoffice*, *tasks*, comandos y, en la Parte 7, las *tools* de un agente de IA que **no** debe poder saltarse los permisos), **efectos** que tienen que ir juntos (auditoría, *outbox*, avisos) y un proyecto que va a seguir creciendo.

---

## 3. Las decisiones (y sus alternativas)

En una primera lectura bastan §3.1-§3.7 y §3.13: se entienden con lo visto en la sección 0. Las demás (§3.8-§3.12) son conclusiones de código que llega después; se entienden mejor al lado de ese código, así que vuelve a ellas desde la sección que lo enseña:

| Decisión | Su código |
|---|---|
| §3.2 Los modelos, en la base de datos | §8.1 y §8.2 |
| §3.3 Interfaces con `abc.ABC` | §5.5 y §6.6 |
| §3.4 BOs | §6.2 |
| §3.5 DTOs | §7.1 |
| §3.6 Autorización | §5.3 y §7.2 |
| §3.7 *Composition root* | §10 |
| §3.8 Eventos y red de seguridad | §5.6, §8.3 y §9 |
| §3.9 CQRS | §6.7, §7.6 y §8.4 |
| §3.10 Errores | §5.1 y §5.7 |
| §3.11 Las *constraints* | §5.6 y §8.3 |
| §3.12 Las cuentas | §11 y ejercicio 1 |
| §3.13 Una API por app | §11.1 |

### 3.1 La estructura de una app: una carpeta por tipo de pieza

El árbol completo está en `docs/arquitectura.md` (entero en la §16 de este módulo), que es la referencia para los módulos 88 y 89. El «1.» del extracto es la sección de ese documento:

````markdown
<!-- docs/arquitectura.md (extracto) -->
## 1. El árbol de una app

```
finanzas/
├── domain/                                   Python puro: SIN Django, DRF, Celery ni base de datos
│   ├── bo/                                   business objects (entidades), uno por archivo
│   │   └── movimiento.py                     Movimiento (y las reglas sueltas que usa: comprobar_importe…)
│   ├── vo/                                   value objects inmutables (los de todas las apps, en core/domain/vo)
│   ├── enums/            origen.py           Origen
│   ├── exceptions/       importe_cero_exception.py → ImporteCeroException (una por archivo)
│   ├── events/           movimiento_registrado_event.py → MovimientoRegistradoEvent (uno por archivo)
│   ├── services/         categorias_por_defecto.py (domain services: lógica que no es de un BO)
│   ├── read_models/      movimiento_listado.py → MovimientoListado, dashboard.py → Dashboard (lo que devuelve un
│   │                     query service; frozen dataclasses; la página genérica, Pagina[T], en core)
│   └── repositories/
│       ├── i_movimiento_command_repository.py    IMovimientoCommandRepository (escritura, ABC)
│       ├── i_movimiento_query_service.py         IMovimientoQueryService (lectura, ABC: listar, detalle, exportar)
│       └── queries/      movimientos_query.py → MovimientosQuery (filtros, orden y paginación)
├── application/                              use cases; tampoco conoce Django
│   ├── registrar_movimiento_use_case/        un paquete por use case
│   │   ├── i_registrar_movimiento_use_case.py    IRegistrarMovimientoUseCase (ABC)
│   │   ├── registrar_movimiento_use_case.py      RegistrarMovimientoUseCase
│   │   └── dtos/registrar_movimiento_input_dto.py RegistrarMovimientoInputDTO
│   ├── listar_movimientos_use_case/          un use case de consulta por listado (y obtener_…, exportar_…)
│   ├── shared/
│   │   ├── dtos/movimiento_output_dto.py     MovimientoOutputDTO (el que devuelven varios use cases)
│   │   └── autorizacion_por_hogar.py         exigir_cuenta, exigir_categoria
│   └── ports/            i_reconocedor_comercios.py → IReconocedorComercios (servicios que usa la aplicación)
├── infrastructure/                           Django, DRF, Celery, Redis: los adapters
│   ├── api/v1/
│   │   ├── views/        movimiento_viewset.py → MovimientoViewSet (una view por archivo)
│   │   ├── serializers/  movimiento_serializer.py → MovimientoSerializer
│   │   ├── filters/      movimiento_filter.py → MovimientoFilter (valida los query params y da la query)
│   │   ├── presenters/   movimiento_presenter.py → presentar(OutputDTO) con la forma que lee el serializer
│   │   └── urls.py       el router de DRF de la app (sus endpoints)
│   ├── database/
│   │   ├── models/       movimiento_model.py → Movimiento (el modelo de Django; un archivo por modelo)
│   │   ├── querysets/    movimiento_queryset.py → MovimientoQuerySet
│   │   ├── mappers/      movimiento_mapper.py → movimiento_a_bo / movimiento_a_modelo
│   │   ├── repositories/ movimiento_command_repository_orm.py → MovimientoCommandRepositoryORM
│   │   │                 movimiento_query_service_orm.py → MovimientoQueryServiceORM (lectura: filtra y pagina)
│   │   └── services/     reconocedor_comercios_orm.py → ReconocedorComerciosORM (adapters de BD que no son repos)
│   ├── cache/            dashboard_cache.py → DashboardQueryServiceCache (envuelve al query service)
│   ├── messaging/        publicador_eventos_django.py → PublicadorEventosDjango (outbox + avisos internos)
│   ├── signals/          finanzas_signals.py (las Signal de la app) y receivers.py (adapter de entrada)
│   ├── tasks/            comprobar_presupuestos_task.py (Celery, con name= explícito)
│   └── container.py      composition root: una función por use case
├── models.py             puerta de entrada de los modelos: Django los busca en <app>.models
├── migrations/           en la raíz de la app, como siempre
├── management/commands/  donde Django los busca (son adapters de entrada)
└── tests/                en espejo: domain/bo, domain/services, application, infrastructure/api/v1,
                          infrastructure/database/{models,repositories}, fakes/
```

`core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
repositories/queries}` (`Dinero`, `Mes`, `Actor`, `Rol`, `Accion`, `DominioException` y sus subclases, `diferencias`,
`IAuditable`, `Pagina[T]`, `Paginacion`, `PaginacionCursor`), `core/application/dtos/` (`PaginaOutputDTO[T]`),
`core/application/ports/` (`IUnidadDeTrabajo`, `IPublicadorEventos`, `IAuditoria`, `IReloj`) y
`core/infrastructure/` (sus adapters de Django, el *exception handler*, la paginación y las piezas de los
*serializers* que llaman al dominio). Lo que no sea de todas las apps, no va en core.
````

Tres ideas lo explican todo:

- **El tipo de pieza manda.** Un BO va en `domain/bo/`, una excepción en `domain/exceptions/`, un modelo de Django en `infrastructure/database/models/`. Quien llega al proyecto sabe dónde buscar y dónde poner lo nuevo sin preguntar.
- **Un archivo por clase**, con el nombre de la clase y un sufijo que dice qué es (`_exception`, `_event`, `_input_dto`, `_command_repository_orm`). Los *diffs* son pequeños, los conflictos de *merge* raros, y el árbol se lee como un índice.
- **Las interfaces se ven en el árbol**: `i_movimiento_command_repository.py` al lado de los demás contratos del dominio; `i_registrar_movimiento_use_case.py` al lado de su implementación.

Es la estructura habitual de los proyectos FastAPI y Django hexagonales de equipos grandes, y es **la misma** en las apps de Django (87 y 88) y en el servicio FastAPI (89): cambian los *adapters* (DRF frente a `APIRouter`, el ORM de Django frente a SQLAlchemy), no el árbol.

| Alternativa | Cuándo encaja | Por qué aquí no |
|---|---|---|
| Un archivo por ***aggregate*** (un BO y lo que se guarda con él: los movimientos, las categorías o los presupuestos; `application/movimientos.py` con sus cuatro *use cases* y sus *commands*) | Equipos pequeños, pocos *use cases*: menos archivos, todo a la vista | Con decenas de *use cases* por app, un archivo de 400 líneas no se navega; y el árbol deja de decir qué operaciones existen |
| Interfaces con `typing.Protocol` | Cuando se prefiere que los *adapters* no dependan de nada (*structural typing*) | §3.3: el contrato explícito y comprobado se valora más que ahorrar la herencia |
| *Factories* junto al *use case* | Cuando `application` puede importar infraestructura (sin regla de dependencias) | §3.7: aquí la regla la comprueba el CI |
| Una carpeta `api_v1/` central para todo el proyecto | Proyectos pequeños: todas las rutas en un sitio | §3.13: con muchas apps, todos tocan la misma carpeta |

El coste es real: **mucho *boilerplate***. `finanzas` pasa de 16 archivos de Python (sin contar tests ni *migrations*) a 204 (sin contar los `__init__.py`; 208 con los ejercicios), y crear un *use case* son tres archivos (interfaz, implementación, DTO) más su función en el contenedor. A cambio, ninguna pieza se esconde.

### 3.2 ¿Y Django? Los modelos son de la base de datos

Los modelos de Django pasan a `infrastructure/database/models/`, uno por archivo (`movimiento_model.py`). Django busca los modelos de cada app importando `<app>.models` (`AppConfig.import_models`), así que **`finanzas/models.py` se queda como puerta de entrada**: importa los cinco modelos y es de donde los importa el resto del proyecto. Funciona porque Django asigna cada modelo a la app cuyo paquete lo contiene (`finanzas.infrastructure.database.models.movimiento_model` está dentro de `finanzas`): mismo `app_label`, mismas tablas, mismos permisos (`finanzas.view_movimiento`), mismo `ContentType`. Las *migrations* se quedan en `finanzas/migrations/` (el `MIGRATION_MODULES` por defecto) y `makemigrations --check` no detecta nada (§15).

**El sufijo `_model` va en el archivo, no en la clase.** El nombre de la clase es el nombre del modelo para Django: la tabla `finanzas_movimiento`, el `ContentType` `finanzas.movimiento`, los permisos, las *migrations*. Llamarla `MovimientoModel` sería un `RenameModel` y una *migration* nueva. Dentro de `infrastructure/`, donde el BO y el modelo conviven, el modelo se importa con alias: `from …movimiento_model import Movimiento as MovimientoModel`.

**¿Por qué no usar el modelo de Django como BO?** Es la alternativa más barata y la que mucha gente elige ("Django es mi dominio"). El problema: un modelo **es** Django (no se importa sin configurar Django), arrastra el ORM (`movimiento.categoria` lanza una consulta), y sus reglas viven en `save()`, `clean()` y *signals* que no siempre se ejecutan (`bulk_create`, `update()`). Un BO separado cuesta un *mapper* (`movimiento_a_bo` y `movimiento_a_modelo`, unas 30 líneas por *aggregate*) y a cambio es Python puro con sus reglas siempre activas.

### 3.3 Interfaces con `abc.ABC`

Toda interfaz es una clase `ABC` con `@abstractmethod`, y sus implementaciones **heredan** de ella: `class MovimientoCommandRepositoryORM(IMovimientoCommandRepository)`, y también el *fake* de los tests. Hay interfaz para los *command repositories*, los *query services* que usa la aplicación, los demás *ports*, los de `application/ports/` (*unit of work*, publicador de eventos, auditoría, reloj, reconocimiento de comercios), y cada *use case*.

- **Contrato explícito**: la implementación dice qué cumple, y el IDE (*Integrated Development Environment*) salta de la interfaz a sus dos implementaciones (la del ORM y el *fake*).
- **Falla pronto**: si a una implementación le falta un método, Python no deja instanciarla (`TypeError`, como en la sección 0). Con `typing.Protocol` (*structural typing*, PEP 544) basta con tener los métodos y el olvido solo lo detecta un *type checker*, si alguien lo ejecuta.
- **Descubribilidad**: el prefijo `i_` en el árbol dice dónde están los contratos; en equipos grandes es la convención que se espera encontrar.

El coste: los *adapters* dependen de la interfaz (acoplamiento nominal) y hay más líneas. `Protocol` es igual de válido cuando se prefiere que nada herede de nada; aquí se elige `ABC` por ser explícito.

### 3.4 BOs: `@dataclass(eq=False)`, invariantes en `__post_init__`, cambios todo o nada

- `eq=False`: sin la igualdad por valor que pondría `@dataclass` (dos gastos de 1,20 € en "Pan" el mismo día son dos gastos, no uno). Ojo con la palabra: en DDD (*domain-driven design*) una entidad es la misma por su **identificador** (dos cargas del movimiento 5 son el mismo movimiento), y con `eq=False` Python compara el **objeto en memoria** (`repo.obtener(1, 5) == repo.obtener(1, 5)` es `False`). Aquí no hace falta comparar BOs; si hiciera falta, `__eq__` compararía `id`.
- Las invariantes se comprueban al construirlo. Para modificar, se construye **otro** con `dataclasses.replace` (que vuelve a pasar por `__post_init__`) y solo si es válido se copian sus campos: un `PATCH` con un concepto bueno y un importe cero no deja el concepto cambiado.
- Los *value objects* (`Dinero`, `Mes`) son `frozen=True`: inmutables e iguales por valor.
- Los BOs que se auditan heredan de `IAuditable` (`tipo` y `datos_auditables()`): es lo único que la auditoría sabe de ellos.

### 3.5 DTOs: lo que entra y lo que sale de un *use case*

- **InputDTO** (`RegistrarMovimientoInputDTO`): `@dataclass(frozen=True)` con `hogar_id`, `actor` y los datos de la operación. Ids, no modelos; en un `PATCH`, `cambios: dict` con los nombres del dominio.
- **OutputDTO** (`MovimientoOutputDTO`): lo que devuelve el *use case*, con tipos de Python (`Decimal`, `date`, `str`), no *value objects* ni BOs: quien lo recibe (una *view*, una *task*, una *tool* del agente) no necesita conocer el dominio. Se construye con `MovimientoOutputDTO.desde_bo(movimiento)`.
- **Dónde**: en `dtos/` del paquete del *use case*. Si varios *use cases* devuelven el mismo (registrar y modificar un movimiento), en `application/shared/dtos/`, sin duplicarlo.
- **No son *serializers***: el *serializer* de DRF es el *adapter* HTTP (valida JSON, documenta OpenAPI) y produce los datos del InputDTO; el DTO es el contrato del *use case*, sin *framework*. En FastAPI (89) los DTOs serán modelos de Pydantic, pero tampoco serán los *schemas* de la API.

### 3.6 La autorización es del *use case*

El *use case* recibe un `Actor(usuario_id, rol)`, el rol **en ese hogar**, y hace `entrada.actor.exigir(self.rol_minimo)`. Quién construye el `Actor` es el *adapter* de entrada: la *view*, desde la membresía que `HogarDesdeUrlMixin` ya resolvió (404 si no eres del hogar); una *task*, con `Actor.sistema()`. Además, **todo id que llega de fuera se busca "en este hogar"**: `repo.obtener(hogar_id, id)`, `exigir_cuenta`, `exigir_categoria`. La *view* sigue comprobando el rol antes de validar (pregunta 4 de la sección 0), con los roles leídos del *use case*.

### 3.7 *Composition root*: `infrastructure/container.py`, no *factories* en `application`

`container.py` tiene una función por *use case* que lo devuelve montado con los *adapters* de Django, con la interfaz como tipo de retorno (`def registrar_movimiento() -> IRegistrarMovimientoUseCase`). Hace el papel de la *factory* (`registrar_movimiento_factory.py`) que muchos proyectos ponen junto al *use case*, con una diferencia que importa: **vive en infraestructura**. Una *factory* dentro de `application/` tendría que importar `MovimientoCommandRepositoryORM`, y `application` no puede importar `infrastructure` (lo comprueba import-linter, §14).

Nada de `dependency-injector` ni *singletons*: montar un *use case* cuesta microsegundos (los *adapters* no guardan estado entre llamadas) y el archivo se lee de un vistazo. En un test con BD, una pieza se cambia con `monkeypatch.setattr(container, "PublicadorEventosDjango", ...)` (ejercicio 3). Si un día hay *adapters* caros de crear (un cliente HTTP con *pool*), se guardan en el módulo, como el cliente de la IA (uno por proceso, módulo 74).

### 3.8 Eventos explícitos… y una red de seguridad mientras dura la migración

El *use case* publica sus eventos de dominio (`MovimientoRegistradoEvent`, `PresupuestosCambiadosEvent`…) **dentro de su transacción**, a través de `IPublicadorEventos`. El *adapter* de Django (`infrastructure/messaging/publicador_eventos_django.py`) los traduce a lo que significan aquí: una fila en el *outbox* (módulo 85) y, al confirmar, el aviso interno `movimientos_cambiados`.

Pero tickets, importaciones, el *backoffice*, el admin y los borrados en cascada **siguen guardando movimientos con el ORM** hasta el módulo 88. Para ellos, los *receivers* de `post_save`/`post_delete` del módulo 76 siguen ahí, con los dos meses de cada cambio (`meses_afectados()`): son la **red de seguridad**, un paso intermedio de la migración. Para no publicar dos veces, el repositorio **marca** las instancias que guarda un *use case* (`publicados_por_caso_de_uso`) y los *receivers* las saltan. Está documentado como tal; en el 88, cuando todo escriba por *use cases*, deja de publicar y se convierte en una **alarma** que avisa de cualquier escritura que se salte un *use case*.

### 3.9 CQRS: *command repositories*, *query services* y *read models*

| | Escritura (*command*) | Lectura (*query*) |
|---|---|---|
| *Use case* | `RegistrarMovimientoUseCase`, `ComprobarPresupuestosUseCase`… | `ListarMovimientosUseCase`, `ObtenerMovimientoUseCase`, `ExportarMovimientosUseCase`, `ObtenerDashboardUseCase`… |
| Interfaz (en `domain/repositories/`) | `IMovimientoCommandRepository` | `IMovimientoQueryService`, `IDashboardQueryService`… |
| Recibe | Ids y BOs | *Queries* (`domain/repositories/queries/`): filtros, orden y paginación |
| Trabaja con | BOs: `obtener` → cambiar → `guardar` | *Read models* planos (`MovimientoListado`, `Dashboard`) y la página genérica `Pagina[T]` |
| Implementación (en `infrastructure/database/repositories/`) | `MovimientoCommandRepositoryORM` | `MovimientoQueryServiceORM`, `DashboardQueryServiceORM` (`select_related`, `annotate`, ventanas, `values`) |
| Transacción y eventos | `with self.uow:` y `publicar(...)` | Ninguno |

- **Un *use case* de comando usa *command repositories*; uno de consulta, *query services*.** No se mezclan: un *command repository* tiene lo que la escritura necesita (`obtener`, `guardar`, `eliminar`, una operación en bloque), sin `listar` ni `filtrar_por_fecha`.
- **La interfaz de lectura va en el dominio**, al lado de la de escritura. Y como el dominio no puede importar `application`, lo que devuelve no puede ser un OutputDTO: devuelve un ***read model*** del dominio (una *dataclass* inmutable, sin comportamiento), y el *use case* de consulta lo traduce a su `DashboardOutputDTO`. Son los mismos campos en dos clases, a propósito: el *read model* es lo que promete el dominio; el OutputDTO, lo que promete el *use case* a sus *adapters*.
- **¿Por qué no un *port* de `application/ports/` que devuelva ya el OutputDTO?** Ahorraría una clase por lectura (el *read model*), pero ataría el *query service* a un *use case*: el OutputDTO vive en el paquete del *use case* que lo devuelve (`obtener_dashboard_use_case/dtos/`), y el *adapter* del ORM tendría que importarlo. Con el *read model* en el dominio, el *query service* no sabe quién lo lee, y todas las interfaces de persistencia de un *aggregate* (escritura y lectura) están juntas en `domain/repositories/`. El coste, sin rodeos: dos clases con los mismos campos por cada lectura.
- **¿No es ceremonia un *use case* de consulta que casi solo reenvía?** Lo que añade es la **autorización** (`rol_minimo`: un lector puede leer; alguien de fuera del hogar, no) y una **frontera única**: una *tool* del agente o un comando que lean movimientos pasan por `ListarMovimientosUseCase`, no por el *query service* a pelo, y no pueden saltarse el rol. Por eso las cuentas, que se quedan sin *use cases* de comando (§3.12), sí tienen los de consulta (`ListarCuentasUseCase` exige `LECTOR`).
- **Los listados también pasan por la interfaz**, sin excepciones en el lado de lectura. `IMovimientoQueryService.listar` recibe una `MovimientosQuery` (filtros, búsqueda, orden y una `Paginacion` por número o una `PaginacionCursor`) y devuelve una `Pagina[MovimientoListado]`: los *read models* de la página y cómo seguir (`count`, `siguiente`, `anterior`…). El `QuerySet` existe, con todas sus optimizaciones (`select_related`, `annotate(Count("adjuntos"))`, el *keyset* del cursor, `values_list` e `iterator` para el CSV), pero **dentro** de `MovimientoQueryServiceORM`.
- **¿Por qué no dejar que la *view* pagine un `QuerySet`, como hace DRF por defecto?** Porque la frontera de lectura tiene que ser la misma para cualquier *adapter* de entrada: la API, un comando de `manage.py`, un informe o una *tool* del agente de la Parte 7. Ninguno de los tres últimos tiene un paginador de DRF ni `django-filter`; los cuatro saben construir una `MovimientosQuery` y leer una `Pagina`. Si el listado solo existiera como `get_queryset()` de una *view*, la primera *tool* del agente que quisiera "los gastos de octubre en restaurantes" copiaría los filtros (y la regla "una categoría incluye a sus subcategorías").
- **La API sigue siendo la de siempre**: los query params se validan con las mismas piezas de DRF (`MovimientoFilter`, `OrderingFilter`, `SearchFilter`), que siguen en la *view* porque de ellas sale el esquema OpenAPI y dan los mismos errores; solo que, en lugar de filtrar, producen el InputDTO. Y la `Pagina` vuelve a ser el JSON de siempre (`count`, `total_pages`, `page`, `page_size`, `next`, `previous`, `results`; o `next`, `previous`, `results` con el cursor).
- **No se castra el ORM**: las operaciones en bloque (recategorizar 1.000 movimientos) son un `UPDATE`, no 1.000 BOs. La regla ("elegir la categoría a mano es revisarlo") sigue en el dominio: `Movimiento.cambios_al_recategorizar()` devuelve los cambios y el repositorio los aplica en bloque.

### 3.10 Errores: un `campo` y un solo *handler*

`ErrorDeDominio` (que existía desde el módulo 38 en `core/exceptions.py`) pasa a `core/domain/exceptions/dominio_exception.py` como `DominioException`, con un atributo nuevo, `campo`. Si un error lo tiene, el *handler* central lo devuelve como un error de validación (400 con `errors.<campo>`), que es lo que el *frontend* ya sabe pintar junto al campo del formulario. Las reglas que el *serializer* tenía (`importe` no cero, `fecha` no futura) se quedan en el *serializer*, pero **llamando a la regla del dominio** (`regla(comprobar_importe, …)`): así la API sigue devolviendo **todos** los errores del formulario a la vez y la regla vive en un solo sitio.

### 3.11 El repositorio traduce las *constraints*

El *use case* **no** pregunta "¿existe ya una categoría con ese nombre?" antes de guardar: dos peticiones a la vez pasarían las dos la comprobación (*race condition*). Guarda, y si PostgreSQL dice que no, el repositorio traduce **por el nombre de la *constraint*** (`error.__cause__.diag.constraint_name`, sin leer mensajes) a `CategoriaDuplicadaException`. Lo hace dentro de un *savepoint*: sin él, PostgreSQL daría por rota la transacción del *use case* tras el error. La pieza es la misma para todas las apps: `guardar_fila()` en `core/infrastructure/database/guardado.py`.

### 3.12 Las cuentas se quedan como CRUD

Crear, editar y borrar una cuenta casi no tiene reglas ni efectos: ni auditoría ni eventos. Las dos que hay se resuelven en el borde: el nombre único, en el *serializer*; y que una cuenta con movimientos no se borre (se desactiva), en la base de datos (`on_delete=RESTRICT`), con la *view* traduciendo el `RestrictedError` a un 409. Un *use case* que solo hiciera `repo.guardar(cuenta)` sería exactamente la ceremonia de §2. Así que `CuentaViewSet` sigue siendo un `ModelViewSet` sobre el ORM. **Se extrae a *use case* cuando la regla pasa al núcleo**: el ejercicio 1 lo hace con el borrado.

### 3.13 Una API por app y un *router* principal que solo monta

Cada app es dueña de sus *endpoints*: `finanzas/infrastructure/api/v1/` tiene sus `views/`, sus `serializers/`, sus `filters/` y un `urls.py` con su `DefaultRouter`. El *router* principal, `config/api_v1.py`, tiene **un `include` por app y nada más**; `config/urls.py` lo monta en `api/<str:version>/`, que es de donde DRF (`URLPathVersioning`, módulo 37) lee la versión, y `ALLOWED_VERSIONS` dice cuáles existen.

- **`config/api_v1.py` y no los `include` en `config/urls.py`**: `config/urls.py` también tiene la salud, el esquema y Swagger, que no son de ninguna versión. Un archivo por versión deja escrito qué apps forman la v1, y una v2 tendría el suyo al lado, conviviendo con la v1 (y cada app, su `infrastructure/api/v2/`).
- **API por app y no una carpeta `api_v1/` central** con todas las *views*: la central es más simple al principio, pero con muchas apps todo el mundo toca la misma carpeta, y mover una app a otro servicio obliga a desmontarla. Con la API dentro de la app (*vertical slice*), la app se lleva sus *endpoints* y en el principal se borra una línea.

---

## 4. El mapa: antes y después

![finanzas antes y después: once archivos de Django repartidos en domain, application, infrastructure/database, infrastructure y models.py](img/87-antes-despues.svg)

| Antes (módulo 85) | Después (módulo 87) | Qué cambia |
|---|---|---|
| `models.py` | `infrastructure/database/models/*_model.py` (uno por modelo) + `models.py` (puerta de entrada) | Nada en el esquema |
| `querysets.py` | `infrastructure/database/querysets/{movimiento,presupuesto}_queryset.py` | `rango_mes` → `Mes` |
| `normalizacion.py` | `core/domain/services/normalizacion.py` | Nada: ya era lógica pura (y la usan también tickets e importaciones: va al *shared kernel*) |
| `services/categorias.py` | `domain/services/categorias_por_defecto.py` + `application/crear_categorias_por_defecto_use_case/` | Los mismos dos `INSERT` (módulo 72): la lista y sus BOs, en el dominio; los dos `crear_varias` (raíces e hijas), en el *use case* |
| `services/comercios.py` | `infrastructure/database/services/reconocimiento_comercios.py` (+ `ReconocedorComerciosORM`, el *adapter*) | Las funciones siguen para tickets e importaciones |
| `services/presupuestos.py` | `domain/bo/presupuesto.py` (`nueva_alerta`) + `application/comprobar_presupuestos_use_case/` + `infrastructure/signals/finanzas_signals.py` | La decisión, en el dominio; la concurrencia, en el repositorio |
| `signals.py` | `infrastructure/signals/{finanzas_signals,receivers}.py` | *Receivers* de red de seguridad que saltan lo marcado |
| `tasks.py` | `infrastructure/tasks/comprobar_presupuestos_task.py` | Con `name=` explícito (§9) |
| `dashboard.py` | `infrastructure/database/repositories/dashboard_query_service_orm.py` + `infrastructure/cache/dashboard_cache.py` + `domain/read_models/` + `application/obtener_dashboard_use_case/` | Devuelve un *read model*, no un `dict`; la *cache* es un *adapter* aparte |
| `api/views.py` | `infrastructure/api/v1/views/*.py` (una *view* por archivo) | Traduce y llama; sin `atomic`, auditoría ni eventos |
| `api/views.py` (`get_queryset()` de los listados y el CSV) | `domain/repositories/i_*_query_service.py` + `application/{listar,obtener,exportar}_*_use_case/` + `infrastructure/database/repositories/*_query_service_orm.py` | Leer, también por un *use case* de consulta |
| `api/serializers.py`, `filters.py`, `urls.py` | `infrastructure/api/v1/{serializers,filters}/` y `urls.py` | Las reglas, llamadas al dominio; `a_dominio()` |
| `api/views.py` (`DelHogarViewSet`) y `serializers.py` (`DelHogarMixin`) | `hogares/api/base.py` | Los usan tickets, importaciones e informes: son del hogar |
| `config/api_urls.py` | `config/api_v1.py` | El *router* principal: un `include` por app |
| — | `domain/{bo,enums,exceptions,events,read_models,repositories}/`, `application/*_use_case/`, `infrastructure/database/{mappers,repositories}/`, `messaging/`, `container.py` | Nuevos |

---

## 5. El *shared kernel*: `core`

Lo que comparten **todas** las apps, y nada más. Las mismas tres capas y las mismas carpetas que cualquier app: `core/domain` y `core/application` sin Django; `core/infrastructure` con sus *adapters*.

### 5.1 Los errores de negocio

`core/exceptions.py` (módulo 38) pasa a `core/domain/exceptions/`, una excepción por archivo. La base gana `campo`:

```python
# core/domain/exceptions/dominio_exception.py — la base de los errores de negocio (módulos 38 y 87)
#
# Sin Django: los lanza el dominio y los traduce a HTTP un único exception handler
# (core/infrastructure/api/exceptions/manejador_errores.py), nunca un try/except por view.
class DominioException(Exception):
    """Base de los errores de negocio. Cada subclase dice cómo se ve en la API.

    `campo`: si el error es de un dato concreto ("nombre", "padre"), la API lo devuelve con el formato de los
    errores de validación (400 y `errors: {campo: [mensaje]}`), igual que si lo hubiera detectado un serializer.
    """

    codigo = "error_de_dominio"
    status = 409
    mensaje = "La operación no es posible en el estado actual."
    campo: str | None = None

    def __init__(self, mensaje: str | None = None, *, campo: str | None = None, **contexto):
        super().__init__(mensaje or self.mensaje)
        self.mensaje = mensaje or self.mensaje
        if campo is not None:
            self.campo = campo
        self.contexto = contexto
```

Y tres subclases genéricas, que son de las que heredan las de cada app:

```python
# core/domain/exceptions/validacion_exception.py (módulo 87)
from core.domain.exceptions.dominio_exception import DominioException


class ValidacionException(DominioException):
    """Un dato no cumple una regla del dominio (importe cero, color que no es un color…)."""

    codigo = "validacion"
    status = 400
    mensaje = "Los datos enviados no son válidos."
```

```python
# core/domain/exceptions/no_encontrado_exception.py (módulo 87)
from core.domain.exceptions.dominio_exception import DominioException


class NoEncontradoException(DominioException):
    """No existe… o no es de tu hogar: para quien pregunta, es lo mismo (módulo 36)."""

    codigo = "no_encontrado"
    status = 404
    mensaje = "El recurso no existe."
```

```python
# core/domain/exceptions/sin_permiso_exception.py (módulo 87)
from core.domain.exceptions.dominio_exception import DominioException


class SinPermisoException(DominioException):
    codigo = "sin_permiso"
    status = 403
    mensaje = "Tu rol en este hogar no permite esta acción."
```

- `campo` es atributo de clase (`ImporteCeroException.campo = "importe"`) y se puede fijar al lanzarla (`CategoriaNoEncontradaException(campo="padre")`): la misma excepción puede ser del campo `categoria` o del campo `padre` según quién la use.
- `NoEncontradoException` sirve para "no existe" y para "es de otro hogar": para quien pregunta, es lo mismo (módulo 36).
- `codigo` es el `type` de la respuesta de error (`"cuenta_con_movimientos"`): el nombre de la clase no sale de la API.
- hogares, tickets, importaciones y usuarios solo cambian el `import` y la base (§12).

El *exception handler* central se muda a `core/infrastructure/api/exceptions/` y aprende una cosa: un error con `campo` se pinta como uno de validación.

```diff
--- backend/core/api/exceptions.py   (módulo 85)
+++ backend/core/infrastructure/api/exceptions/manejador_errores.py   (módulo 87)
@@ -1,15 +1,25 @@
-# core/api/exceptions.py
+# core/infrastructure/api/exceptions/manejador_errores.py — los errores, en el formato de la API (módulos 38 y 87)
 import logging
 
 from django.core.exceptions import ValidationError as DjangoValidationError
 from rest_framework import exceptions
+from rest_framework.pagination import CursorPagination, PageNumberPagination
 from rest_framework.response import Response
 from rest_framework.views import exception_handler as handler_drf
 
-from core.exceptions import ErrorDeDominio
+from core.domain.exceptions.cursor_no_valido_exception import CursorNoValidoException
+from core.domain.exceptions.dominio_exception import DominioException
+from core.domain.exceptions.pagina_no_valida_exception import PaginaNoValidaException
 from core.logging import request_id_var
 
 logger = logging.getLogger(__name__)
 
+# Errores de dominio que la API siempre ha dado con el formato de DRF: la paginación la hacen los query services,
+# pero una página o un cursor que no existen responden lo mismo que respondían los paginadores de DRF
+COMO_DRF = {
+    PaginaNoValidaException: lambda: exceptions.NotFound(PageNumberPagination.invalid_page_message),
+    CursorNoValidoException: lambda: exceptions.NotFound(CursorPagination.invalid_cursor_message),
+}
+
 TITULOS = {
     400: ("validacion", "Los datos enviados no son válidos."),
@@ -56,5 +66,12 @@ def _problema(status_code, tipo, titulo, detail=None, errors=None, headers=None)
 
 def manejador_errores(exc, context):
-    # 1. Errores de dominio → su status y código
-    if isinstance(exc, ErrorDeDominio):
+    if type(exc) in COMO_DRF:
+        exc = COMO_DRF[type(exc)]()
+
+    # 1. Errores de dominio → su status y código. Si son de un campo (módulo 87), con el formato de los errores
+    #    de validación: para el frontend, "ya existe una categoría con ese nombre" es un error del formulario
+    if isinstance(exc, DominioException):
+        if exc.campo:
+            tipo, titulo = TITULOS[400]
+            return _problema(400, tipo, titulo, errors={exc.campo: [str(exc.mensaje)]})
         return _problema(exc.status, exc.codigo, exc.mensaje, detail=exc.contexto or None)
```

### 5.2 Los *value objects*: `Dinero` y `Mes`

```python
# core/domain/vo/dinero.py — value object (módulo 87)
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from core.domain.exceptions.validacion_exception import ValidacionException

CENTIMO = Decimal("0.01")
MAXIMO = Decimal("9999999999.99")  # el de las columnas (max_digits=12, decimal_places=2): más, un DataError (500)


@dataclass(frozen=True, slots=True, order=True)
class Dinero:
    """Un importe en la moneda del hogar, siempre en céntimos exactos.

    Inmutable y comparable por valor: dos Dinero("10") son el mismo dinero. Se redondea al céntimo
    "como en la tienda" (ROUND_HALF_UP: 0,005 → 0,01), no al par (el redondeo por defecto de Decimal).
    Nunca float: 0.1 + 0.2 no es 0.3 y un céntimo perdido en una suma de 2.000 gastos se nota.
    """

    cantidad: Decimal

    def __post_init__(self):
        if isinstance(self.cantidad, float):
            raise TypeError("Dinero no acepta float: usa Decimal o str")
        # La regla vale para cualquier punto de entrada, no solo para el DecimalField de DRF: ni "abc", ni NaN (que
        # PostgreSQL guarda en un numeric y convierte en NaN cualquier SUM), ni Infinity, ni más de lo que cabe
        try:
            cantidad = Decimal(self.cantidad)
            valido = cantidad.is_finite() and abs(cantidad) <= MAXIMO
        except (InvalidOperation, TypeError, ValueError):
            valido = False
        if not valido:
            raise ValidacionException(f"El importe tiene que ser un número de hasta {MAXIMO}.", campo="importe")
        object.__setattr__(self, "cantidad", cantidad.quantize(CENTIMO, rounding=ROUND_HALF_UP))

    @classmethod
    def cero(cls) -> "Dinero":
        return cls(Decimal(0))

    @property
    def es_cero(self) -> bool:
        return self.cantidad == 0

    @property
    def es_gasto(self) -> bool:
        """En Gastos, un importe negativo es un gasto y uno positivo, un ingreso."""
        return self.cantidad < 0

    def __add__(self, otro: "Dinero") -> "Dinero":
        return Dinero(self.cantidad + otro.cantidad)

    def __sub__(self, otro: "Dinero") -> "Dinero":
        return Dinero(self.cantidad - otro.cantidad)

    def __neg__(self) -> "Dinero":
        return Dinero(-self.cantidad)

    def __abs__(self) -> "Dinero":
        return Dinero(abs(self.cantidad))

    def __str__(self) -> str:
        return str(self.cantidad)  # "-12.50": el mismo texto que el Decimal de la base de datos
```

- `quantize(CENTIMO, rounding=ROUND_HALF_UP)` en `__post_init__`: **siempre** céntimos exactos. El redondeo por defecto de `Decimal` es al par (`ROUND_HALF_EVEN`: 10,005 → 10,00), que es lo correcto para estadística pero no lo que espera un usuario. `object.__setattr__` porque la *dataclass* es `frozen`.
- `float` prohibido con un `TypeError`: `Dinero(0.1)` sería `0.1000000000000000055511151231257827…`.
- **Solo importes de verdad**, con una `ValidacionException` del dominio (`campo="importe"`, la API la pinta como un error de validación): ni `"abc"`, ni `NaN`, ni `Infinity`, ni más de lo que cabe en la columna (`max_digits=12`: diez cifras enteras). La regla vale para cualquier punto de entrada, no solo para el `DecimalField` de DRF: un comando o una *tool* del asistente crean `Dinero` sin pasar por la API. `NaN` es el peligroso: `Decimal("NaN")` no es cero, PostgreSQL lo guarda en un `numeric` sin quejarse, y a partir de ahí cualquier `SUM` del *dashboard* es `NaN`.
- `order=True` da `<`, `>=`… comparando la cantidad: `abs(gastado) >= presupuesto.importe` se lee como en el negocio.
- `__str__` devuelve `"-12.50"`, el mismo texto que el `Decimal` de PostgreSQL: así la auditoría y el *outbox* no notan el cambio.
- Sin moneda: un hogar tiene una sola (`Hogar.moneda`) y los movimientos no la guardan. Si algún día hay varias, `Dinero` gana `moneda` y sumar EUR + USD lanza un error: el sitio para esa regla ya existe.

```python
# core/domain/vo/mes.py — value object (módulo 87)
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True, order=True)
class Mes:
    """Un mes del calendario: el periodo de los presupuestos, el dashboard y los informes.

    Sustituye a las fechas "siempre día 1" y a las funciones sueltas rango_mes / mes_anterior: un
    Mes no puede ser el día 15, y "el mes siguiente a diciembre" se calcula en un solo sitio.
    """

    anio: int
    numero: int

    def __post_init__(self):
        if not 1 <= self.numero <= 12:
            raise ValueError(f"Mes no válido: {self.numero}")

    @classmethod
    def de(cls, fecha: date) -> "Mes":
        return cls(fecha.year, fecha.month)

    @classmethod
    def desde_texto(cls, texto: str) -> "Mes":
        """'2026-10' → Mes(2026, 10)"""
        anio, numero = texto.split("-")[:2]
        return cls(int(anio), int(numero))

    @property
    def inicio(self) -> date:
        return date(self.anio, self.numero, 1)

    @property
    def fin(self) -> date:
        """El primer día del mes siguiente: los rangos son [inicio, fin), sin pelearse con días 28, 30 o 31."""
        return self.siguiente().inicio

    def siguiente(self) -> "Mes":
        return Mes(self.anio + (self.numero == 12), self.numero % 12 + 1)

    def anterior(self) -> "Mes":
        return Mes(self.anio - (self.numero == 1), (self.numero - 2) % 12 + 1)

    def ultimos(self, n: int) -> list["Mes"]:
        """Los n meses que terminan en este, del más antiguo al más reciente."""
        meses = [self]
        for _ in range(n - 1):
            meses.insert(0, meses[0].anterior())
        return meses

    def contiene(self, fecha: date) -> bool:
        return self.inicio <= fecha < self.fin

    def __str__(self) -> str:
        return f"{self.anio:04d}-{self.numero:02d}"
```

`Mes` sustituye a tres cosas sueltas: las fechas "siempre día 1" de los presupuestos, `rango_mes()` de `querysets.py` y `mes_anterior()` del *dashboard*. `fin` es el primer día del mes siguiente (rango `[inicio, fin)`, como `del_mes` del módulo 72: sin pelearse con días 28, 30 o 31).

### 5.3 Quién actúa: `Rol` y `Actor`

```python
# core/domain/enums/rol.py — los roles de una membresía (módulos 36 y 87)
from enum import StrEnum


class Rol(StrEnum):
    """Los roles de una membresía (módulo 36). Mismos valores que Membresia.Rol: se convierten sin tabla."""

    LECTOR = "lector"
    MIEMBRO = "miembro"
    ADMIN = "admin"

    @property
    def nivel(self) -> int:
        return {"lector": 0, "miembro": 1, "admin": 2}[self.value]
```

```python
# core/domain/vo/actor.py — quién pide un use case y con qué rol (módulo 87)
from dataclasses import dataclass

from core.domain.enums.rol import Rol
from core.domain.exceptions.sin_permiso_exception import SinPermisoException


@dataclass(frozen=True, slots=True)
class Actor:
    """Quien pide un use case: el usuario y su rol EN EL HOGAR de la operación.

    Lo construye el adaptador de entrada (la view, desde la membresía que ya ha resuelto; una tarea o un
    comando, como el sistema). El use case no sabe de requests ni de JWT: solo de actores.
    """

    usuario_id: int | None
    rol: Rol

    @classmethod
    def sistema(cls) -> "Actor":
        """Procesos internos (crear las categorías de un hogar nuevo, tareas programadas): sin usuario."""
        return cls(usuario_id=None, rol=Rol.ADMIN)

    def exigir(self, minimo: Rol) -> None:
        if Rol(self.rol).nivel < minimo.nivel:
            raise SinPermisoException()
```

`Rol` es un `StrEnum` con los mismos valores que `Membresia.Rol` (un `TextChoices` de Django): `Rol(membresia.rol)` convierte sin tabla, y como un `StrEnum` es un `str`, sirve también como clave del `NIVEL` de `hogares/permissions.py`. `Actor` es un *value object*: inmutable, sin identidad propia.

### 5.4 La regla de la auditoría

```python
# core/domain/services/diferencias.py — la regla de qué se apunta en la auditoría (módulos 15, 17 y 87)
NUNCA = {"password"}  # ni siquiera el hash: la auditoría la lee el personal de soporte


def diferencias(antes: dict, despues: dict) -> dict[str, list[str]]:
    """{campo: [antes, después]} de los campos de `antes` que han cambiado, como texto."""
    return {
        campo: [str(valor), str(despues[campo])]
        for campo, valor in antes.items()
        if campo in despues and campo not in NUNCA and valor != despues[campo]
    }


def foto(datos: dict) -> dict[str, list[str | None]]:
    """Lo que había al borrar, con la misma forma {campo: [antes, después]}: después, nada (None)."""
    return {campo: [str(valor), None] for campo, valor in datos.items() if campo not in NUNCA}
```

La comparación "qué campos han cambiado, sin la contraseña" estaba dentro de `core/auditoria.py`, pegada a `model_to_dict`. Ahora es un *domain service*, una función pura que usan las dos versiones: la de siempre (con modelos de Django, para las apps del 88) y el *adapter* de los BOs. Su pareja, `foto()`, es lo que se apunta al **borrar**: lo borrado ya no se puede volver a mirar, así que queda lo que había, con la misma forma `{campo: [antes, después]}` y `None` como después (`{"nombre": ["Ocio", None], …}`).

```diff
diff --git a/backend/core/auditoria.py b/backend/core/auditoria.py
--- a/backend/core/auditoria.py
+++ b/backend/core/auditoria.py
@@ -2,7 +2,7 @@ from django.contrib.contenttypes.models import ContentType
 from django.forms.models import model_to_dict
 
-from .models import RegistroAuditoria
+from core.domain.services.diferencias import diferencias
 
-NUNCA = {"password"}  # ni siquiera el hash: la auditoría la lee el personal de soporte
+from .models import RegistroAuditoria
 
 
@@ -11,6 +11,5 @@ def registrar(objeto, accion: str, usuario=None, antes: dict | None = None) -> R
     cambios = {}
     if antes and accion != RegistroAuditoria.Accion.BORRAR:
-        despues = model_to_dict(objeto, fields=list(antes))
-        cambios = {k: [str(antes[k]), str(v)] for k, v in despues.items() if k not in NUNCA and antes[k] != v}
+        cambios = diferencias(antes, model_to_dict(objeto, fields=list(antes)))  # la misma regla que las entidades
     return RegistroAuditoria.objects.create(
         usuario=usuario if usuario and usuario.is_authenticated else None,
```

Lo que la auditoría necesita de un BO, como interfaz del dominio:

```python
# core/domain/bo/i_auditable.py — lo que la auditoría necesita de un business object (módulo 87)
from abc import ABC, abstractmethod
from typing import ClassVar


class IAuditable(ABC):
    """La implementan los BOs que se auditan (Movimiento, Categoria). El port IAuditoria solo conoce esto."""

    tipo: ClassVar[str]  # "finanzas.movimiento": app y modelo, como los ContentType
    id: int | None

    @abstractmethod
    def datos_auditables(self) -> dict:
        """Los campos que compara la auditoría, con los nombres de siempre (los de model_to_dict)."""
```

`datos_auditables()` sirve para las dos cosas: al modificar, la auditoría compara los de `antes` con los de después (`diferencias`); al borrar, guarda los del objeto tal como estaba (`foto`).

Y qué se apunta: `Accion` (`core/domain/enums/accion.py`) es un `StrEnum` con tres valores, `CREAR`, `MODIFICAR` y `BORRAR`, los mismos textos que guarda la tabla de siempre.

### 5.5 Los *ports* compartidos

Uno por archivo, en `core/application/ports/`:

```python
# core/application/ports/i_unidad_de_trabajo.py — la transacción del use case (módulo 87)
from abc import ABC, abstractmethod


class IUnidadDeTrabajo(ABC):
    """`with self.uow:` todo lo que pasa dentro se confirma junto o no se confirma."""

    @abstractmethod
    def __enter__(self) -> None: ...

    @abstractmethod
    def __exit__(self, *excepcion) -> bool | None: ...
```

```python
# core/application/ports/i_publicador_eventos.py (módulo 87)
from abc import ABC, abstractmethod


class IPublicadorEventos(ABC):
    @abstractmethod
    def publicar(self, *eventos: object) -> None:
        """Publica los eventos de dominio DENTRO de la transacción del use case (outbox, módulo 85)."""
```

```python
# core/application/ports/i_auditoria.py (módulos 17 y 87)
from abc import ABC, abstractmethod

from core.domain.bo.i_auditable import IAuditable
from core.domain.enums.accion import Accion


class IAuditoria(ABC):
    @abstractmethod
    def registrar(
        self, accion: Accion, objeto: IAuditable, usuario_id: int | None, antes: IAuditable | None = None
    ) -> None:
        """MODIFICAR: lo que cambia de `antes` a `objeto`. BORRAR: la foto de `objeto` (sus datos_auditables())."""

    @abstractmethod
    def registrar_varios(
        self, accion: Accion, objetos: list[IAuditable], usuario_id: int | None, antes: list[IAuditable] | None = None
    ) -> None:
        """Lo mismo para muchos a la vez (recategorizar 1.000 movimientos): `antes[i]` es el de `objetos[i]`."""
```

```python
# core/application/ports/i_reloj.py (módulo 87)
from abc import ABC, abstractmethod
from datetime import date


class IReloj(ABC):
    """Qué día es hoy. En Django, el de verdad; en los tests, una fecha fija."""

    @abstractmethod
    def hoy(self, zona: str | None = None) -> date:
        """El día de hoy en `zona` (la del hogar: "Pacific/Auckland"); sin zona, en la del proyecto.

        "Hoy" depende de dónde: a las 23:30 en Madrid ya es mañana en Auckland. Las reglas de un hogar (no apuntar
        gastos futuros) usan la zona del hogar, como el dashboard; sin ella, un hogar lejano no podría apuntar el
        gasto de "hoy" durante unas horas.
        """
```

- `IUnidadDeTrabajo` es el patrón ***unit of work*** (de ahí `uow`) escrito como *context manager*: `with self.uow:` abre la transacción y la confirma al salir (o la deshace si sale una excepción).
- `IAuditoria.registrar_varios` es lo mismo que `registrar` para muchos BOs a la vez (recategorizar mil movimientos): un solo `INSERT` para todos sus registros.
- `IReloj`: el *use case* pregunta la fecha cuando la necesita, **en la zona del hogar** (`hoy(entrada.zona_horaria)`): es la que usa el *dashboard* para saber qué mes es, y la regla "no se apuntan gastos futuros" tiene que estar de acuerdo con él. Sin zona, la del proyecto. En los tests, una fija (`RelojFake(date(2026, 10, 15))`, que apunta en `zonas` con qué zona le han preguntado).

### 5.6 Sus *adapters* de Django

```python
# core/infrastructure/database/unidad_de_trabajo_django.py — IUnidadDeTrabajo con Django (módulo 87)
from django.db import transaction

from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo


class UnidadDeTrabajoDjango(IUnidadDeTrabajo):
    """`with uow:` es `with transaction.atomic():`. Anidada, un savepoint (como atomic)."""

    def __init__(self):
        # Una pila: el objeto es reentrante. Si la MISMA instancia abre un `with` dentro de otro (el mismo use case,
        # ejecutado anidado), cada salida cierra el suyo. Use cases distintos no la comparten: el contenedor da a cada
        # uno su propia unidad de trabajo
        self._abiertas = []

    def __enter__(self) -> None:
        atomic = transaction.atomic()
        atomic.__enter__()
        self._abiertas.append(atomic)

    def __exit__(self, *excepcion) -> bool | None:
        return self._abiertas.pop().__exit__(*excepcion)
```

Una pila y no un único `atomic`: el objeto es reentrante. Si la **misma instancia** entra en dos `with` anidados (un `with self.uow:` dentro de otro en el mismo *use case*, o el mismo *use case* que se ejecuta dentro de sí mismo), cada salida cierra el suyo. Entre *use cases* distintos no hace falta: el contenedor da a cada uno su propia unidad de trabajo (`_transaccion_y_eventos()`, §10). Y dentro de otra transacción (`CrearCategoriasPorDefectoUseCase` corre dentro de la de `crear_hogar`), el `atomic` es un *savepoint*, como siempre en Django.

```python
# core/infrastructure/database/auditoria_django.py — IAuditoria con el modelo RegistroAuditoria (módulos 17 y 87)
from django.contrib.contenttypes.models import ContentType

from core.application.ports.i_auditoria import IAuditoria
from core.domain.enums.accion import Accion
from core.domain.services.diferencias import diferencias, foto
from core.models import RegistroAuditoria


def _registro(accion: Accion, objeto, usuario_id: int | None, antes) -> RegistroAuditoria:
    app_label, modelo = objeto.tipo.split(".")
    cambios = {}
    if accion == Accion.BORRAR:  # lo borrado ya no se puede mirar: queda la foto de lo que había
        cambios = foto(objeto.datos_auditables())
    elif antes is not None:
        cambios = diferencias(antes.datos_auditables(), objeto.datos_auditables())
    return RegistroAuditoria(
        usuario_id=usuario_id,
        accion=accion,
        content_type=ContentType.objects.get_by_natural_key(app_label, modelo),  # en caché tras la primera
        object_id=str(objeto.id),
        representacion=str(objeto)[:200],
        cambios=cambios,
    )


class AuditoriaDjango(IAuditoria):
    """Apunta un cambio de un BO (no de un modelo de Django) en la misma tabla de siempre."""

    def registrar(self, accion: Accion, objeto, usuario_id: int | None, antes=None) -> None:
        _registro(accion, objeto, usuario_id, antes).save()

    def registrar_varios(self, accion: Accion, objetos, usuario_id: int | None, antes=None) -> None:
        # Recategorizar toca cientos de movimientos de una vez: un INSERT para todos sus registros
        antes = antes or [None] * len(objetos)
        registros = [_registro(accion, o, usuario_id, a) for o, a in zip(objetos, antes, strict=True)]
        RegistroAuditoria.objects.bulk_create(registros, batch_size=1000)
```

`ContentType.objects.get_by_natural_key` usa la *cache* de `ContentType`: no añade una consulta por petición (lo comprueba `test_listado_consultas_constantes`).

```python
# core/infrastructure/clock/reloj_django.py — IReloj con Django (módulo 87)
from datetime import date
from zoneinfo import ZoneInfo

from django.utils import timezone

from core.application.ports.i_reloj import IReloj


class RelojDjango(IReloj):
    def hoy(self, zona: str | None = None) -> date:
        # Sin zona, la del proyecto (TIME_ZONE). La del hogar ya está validada (comprobar_zona_horaria)
        return timezone.localdate(timezone=ZoneInfo(zona)) if zona else timezone.localdate()
```

```python
# core/infrastructure/database/guardado.py — lo que comparten los command repositories del ORM (módulo 87)
#
# El use case no comprueba "¿existe ya?" antes de guardar (dos peticiones a la vez pasarían las dos la
# comprobación); guarda, y si PostgreSQL dice que no, el repositorio traduce la constraint a un error del dominio.
from django.db import IntegrityError, transaction


def nombre_constraint(error: IntegrityError) -> str | None:
    """El nombre de la constraint que ha saltado, sin leer el mensaje (psycopg lo da en `diag`)."""
    return getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)


def guardar_fila(
    fila,
    campos: list[str],
    errores: dict[str, type[Exception]],
    *,
    no_encontrado: type[Exception] | None = None,
) -> None:
    """INSERT si no tiene id; UPDATE de `campos` si lo tiene. En un savepoint: si salta una constraint conocida,
    error del dominio y la transacción del use case sigue viva (sin savepoint, PostgreSQL la daría por rota).

    `no_encontrado`: si otra petición ha borrado la fila entre `obtener()` y `guardar()`, el UPDATE no toca ninguna
    fila y Django lanza `Model.NotUpdated` (Django 6.0). Con esto es el "no encontrado" del dominio (un 404, no un
    500). Cualquier otro error de la base de datos sigue siendo lo que es.
    """
    try:
        with transaction.atomic():
            if fila.pk is None:
                fila.save(force_insert=True)
            else:
                fila.save(update_fields=[*campos, "actualizado"])  # "actualizado": auto_now solo si se incluye
    except IntegrityError as e:
        if (error := errores.get(nombre_constraint(e))) is not None:
            raise error() from e
        raise
    except type(fila).NotUpdated:
        if no_encontrado is not None:
            raise no_encontrado() from None
        raise
```

La pieza de §3.11, para los *command repositories* de todas las apps. Si otra petición ha borrado la fila, el `UPDATE` no toca ninguna y Django (desde la 6.0) lanza `Model.NotUpdated`, una excepción de cada modelo, como `DoesNotExist`. `guardar_fila` la traduce al "no encontrado" del dominio sin otra consulta; cualquier otro error de la base de datos sigue siendo lo que es.

```python
# core/infrastructure/signals/red_de_seguridad.py — receivers de "red de seguridad" mientras dura la migración
# (módulos 87 y 88)
#
# Los use cases publican sus eventos EXPLÍCITAMENTE (outbox y avisos internos). Pero hasta el módulo 88 aún hay
# código que guarda movimientos sin pasar por ellos (tickets, importaciones, backoffice, el admin, los borrados
# en cascada), y para ese código siguen los receivers de post_save / post_delete. Para no publicar dos veces,
# el repositorio marca las instancias que guarda un use case y los receivers las saltan.
_ATRIBUTO = "_eventos_del_caso_de_uso"


def publicados_por_caso_de_uso(instancia):
    """Marca la instancia de Django: sus eventos los publica el use case, no los receivers."""
    setattr(instancia, _ATRIBUTO, True)
    return instancia


def lo_publica_un_caso_de_uso(instancia) -> bool:
    return getattr(instancia, _ATRIBUTO, False)
```

La marca de §3.8. Es un atributo en la **instancia de Django** que construye el repositorio, nunca en el BO.

### 5.7 Los *serializers* como *adapters* de entrada

```python
# core/infrastructure/api/serializers/regla.py — los serializers llaman a las reglas del dominio (módulo 87)
from rest_framework import serializers

from core.domain.exceptions.dominio_exception import DominioException


def regla(funcion, *args):
    """Ejecuta una regla del dominio en un `validate_<campo>` de DRF: DominioException → ValidationError.

    La regla vive en el dominio (una sola vez); el serializer solo la llama para que la API pueda devolver
    TODOS los errores del formulario a la vez. El use case la vuelve a exigir: otros adaptadores de entrada
    (Celery, un comando, las tools del agente de la Parte 7) no pasan por este serializer.
    """
    try:
        return funcion(*args)
    except DominioException as e:
        raise serializers.ValidationError(str(e.mensaje)) from e
```

```python
# core/infrastructure/api/serializers/a_dominio_mixin.py — del serializer al InputDTO del use case (módulo 87)


class ADominioMixin:
    """`a_dominio()`: los datos validados con los nombres y tipos del InputDTO (sin el hogar ni el actor, que los
    pone la view). Las relaciones viajan como ids: el dominio no conoce los modelos de Django."""

    relaciones: dict[str, str] = {}  # campo del serializer → campo del InputDTO: {"cuenta": "cuenta_id"}

    def a_dominio(self) -> dict:
        return {
            self.relaciones.get(campo, campo): getattr(valor, "pk", valor) if campo in self.relaciones else valor
            for campo, valor in self.validated_data.items()
        }
```

- `regla()`: el *serializer* llama a la regla del dominio y traduce su error a un `ValidationError` de DRF. La regla no se duplica; solo se llama dos veces (aquí, para dar todos los errores del formulario a la vez; en el BO, siempre).
- `ADominioMixin.a_dominio()`: los datos validados con los nombres del InputDTO. Los campos relacionados (`PrimaryKeyRelatedField`) llegan como objetos del ORM y salen como ids: `{"cuenta": <Cuenta: Común>}` → `{"cuenta_id": 3}`.

La paginación (`core/api/paginacion.py`, módulo 37) se muda con el resto de piezas de la API a `core/infrastructure/api/pagination/`, una clase por archivo, sin cambios; `settings.py` apunta a las rutas nuevas. Igual las del módulo 39 y el 51: `core/idempotencia.py` y `core/api/condiciones.py` pasan a `core/infrastructure/api/` (`idempotencia.py` y `condiciones.py`), y la *view* de los errores de Angular, a `core/infrastructure/api/views/errores_cliente.py`.

---

## 6. El dominio de finanzas

### 6.1 Las excepciones

Una por regla y por archivo (`domain/exceptions/`), con el mensaje que verá el usuario. Los mensajes son **los mismos** que daban los *serializers* del módulo 85 (importe, fecha, color, nombres repetidos, niveles): para el *frontend*, nada cambia. Dos ejemplos, uno de un campo y otro que no lo es:

```python
# finanzas/domain/exceptions/importe_cero_exception.py (módulo 87)
from core.domain.exceptions.validacion_exception import ValidacionException


class ImporteCeroException(ValidacionException):
    campo = "importe"
    mensaje = "El importe no puede ser cero."
```

```python
# finanzas/domain/exceptions/cuenta_con_movimientos_exception.py (módulo 87)
from core.domain.exceptions.dominio_exception import DominioException


class CuentaConMovimientosException(DominioException):  # 409: no es un error de un campo
    codigo = "cuenta_con_movimientos"
    mensaje = "La cuenta tiene movimientos: desactívala en lugar de borrarla."
```

Las demás siguen el mismo patrón: `FechaFuturaException`, `ConceptoVacioException`, `MovimientoNoEncontradoException`, `CuentaNoEncontradaException`, `CategoriaNoEncontradaException`, `NombreVacioException`, `ColorNoValidoException`, `DemasiadosNivelesException`, `DemasiadosMovimientosException`, `CategoriaDuplicadaException`, `PresupuestoNoEncontradoException`, `ImporteNoPositivoException` y `PresupuestoDuplicadoException`.

### 6.2 `Movimiento`

```python
# finanzas/domain/bo/movimiento.py — el business object Movimiento y sus reglas (módulo 87)
from dataclasses import dataclass, field, fields, replace
from datetime import date
from typing import ClassVar

from core.domain.bo.i_auditable import IAuditable
from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.enums.origen import Origen
from finanzas.domain.exceptions.concepto_vacio_exception import ConceptoVacioException
from finanzas.domain.exceptions.fecha_futura_exception import FechaFuturaException
from finanzas.domain.exceptions.importe_cero_exception import ImporteCeroException


# ── Reglas sueltas: las usa el BO y, para dar todos los errores a la vez, el serializer ──
def comprobar_importe(importe: Dinero) -> Dinero:
    if importe.es_cero:
        raise ImporteCeroException()
    return importe


def comprobar_fecha(fecha: date, hoy: date) -> date:
    """Una persona no puede apuntar un gasto de mañana (un extracto o un ticket sí traen la fecha que traen)."""
    if fecha > hoy:
        raise FechaFuturaException()
    return fecha


def normalizar_etiquetas(etiquetas) -> list[str]:
    """[' Casa', 'casa', 'Mes'] → ['casa', 'mes']: sin espacios, en minúsculas, sin repetir y ordenadas."""
    return sorted({e.strip().lower() for e in etiquetas if e.strip()})


EDITABLES = frozenset({"cuenta_id", "fecha", "importe", "concepto", "categoria_id", "etiquetas", "notas", "revisado"})


@dataclass(eq=False)
class Movimiento(IAuditable):
    """Un gasto (importe negativo) o un ingreso (positivo) de un hogar.

    Las invariantes se comprueban al construirlo y al modificarlo: no existe un Movimiento con importe cero
    o sin concepto, venga de la API, de un ticket o de un test. eq=False: sin igualdad por valor (dos gastos
    iguales son dos gastos); si hiciera falta comparar BOs, sería por id.
    """

    tipo: ClassVar[str] = "finanzas.movimiento"  # para la auditoría (app.modelo)

    hogar_id: int
    cuenta_id: int
    fecha: date
    importe: Dinero
    concepto: str
    categoria_id: int | None = None
    comercio_id: int | None = None
    etiquetas: list[str] = field(default_factory=list)
    notas: str = ""
    origen: Origen = Origen.MANUAL
    revisado: bool = True
    creado_por_id: int | None = None
    # La que se leyó: el repositorio solo guarda sobre ella y la sube (bloqueo optimista, If-Match, módulo 39)
    version: int = 1
    id: int | None = None

    def __post_init__(self):
        comprobar_importe(self.importe)
        if not self.concepto.strip():
            raise ConceptoVacioException()
        self.etiquetas = normalizar_etiquetas(self.etiquetas)
        self.origen = Origen(self.origen)

    @classmethod
    def registrar(cls, *, hoy: date, **datos) -> "Movimiento":
        """Un movimiento que apunta una persona: además de las invariantes, la fecha no puede ser futura."""
        movimiento = cls(**datos)
        comprobar_fecha(movimiento.fecha, hoy)
        return movimiento

    def modificar(self, *, hoy: date, **cambios) -> set[Mes]:
        """Aplica los cambios (todos o ninguno) y devuelve los meses afectados: el de antes y el de después."""
        if desconocidos := cambios.keys() - EDITABLES:
            raise TypeError(f"No se pueden modificar: {sorted(desconocidos)}")
        if "fecha" in cambios:
            comprobar_fecha(cambios["fecha"], hoy)
        meses = {self.mes}
        nuevo = replace(self, **cambios)  # construye otro BO: si algo no es válido, este no cambia
        for f in fields(self):
            setattr(self, f.name, getattr(nuevo, f.name))
        return meses | {self.mes}

    @staticmethod
    def cambios_al_recategorizar(categoria_id: int) -> dict:
        """Elegir la categoría a mano es revisarlo. Una regla, para uno (modificar) o para mil (en bloque)."""
        return {"categoria_id": categoria_id, "revisado": True}

    @property
    def mes(self) -> Mes:
        return Mes.de(self.fecha)

    @property
    def es_gasto(self) -> bool:
        return self.importe.es_gasto

    def instantanea(self) -> "Movimiento":
        """Una copia, para el "antes" de la auditoría y para los eventos (que no deben cambiar después)."""
        return replace(self)

    def datos_auditables(self) -> dict:
        """Los campos que compara la auditoría, con los nombres de siempre (los de model_to_dict)."""
        return {
            "hogar": self.hogar_id,
            "cuenta": self.cuenta_id,
            "fecha": self.fecha,
            "importe": self.importe,
            "concepto": self.concepto,
            "comercio": self.comercio_id,
            "categoria": self.categoria_id,
            "etiquetas": list(self.etiquetas),
            "notas": self.notas,
            "origen": str(self.origen),
            "revisado": self.revisado,
            "creado_por": self.creado_por_id,
        }

    def __str__(self) -> str:
        return f"{self.fecha} {self.concepto} {self.importe}"
```

```python
# finanzas/domain/enums/origen.py — de dónde viene un movimiento (módulos 72 y 87)
from enum import StrEnum


class Origen(StrEnum):
    MANUAL = "manual"
    TICKET = "ticket"
    EXTRACTO = "extracto"
```

Paso a paso:

1. **Reglas sueltas al principio** (`comprobar_importe`, `comprobar_fecha`, `normalizar_etiquetas`): las usa el BO y, para dar todos los errores a la vez, el *serializer*. Son del BO, así que viven en su archivo.
2. **`comprobar_fecha` no es una invariante**: un extracto del banco o un ticket pueden traer una fecha posterior a "hoy" (zonas horarias, fechas valor). La regla es de **"una persona apunta un gasto"**: por eso está en `registrar()` (el constructor con nombre de negocio) y en `modificar()`, y no en `__post_init__`. El test `test_registrar_no_admite_fechas_futuras_pero_un_extracto_si` lo deja escrito.
3. **`__post_init__`**: importe no cero, concepto no vacío, etiquetas normalizadas (lo que antes hacía `validate_etiquetas` del *serializer*, ahora para cualquier punto de entrada) y `origen` convertido a `Origen` (la fila de la BD trae `"ticket"`, un `str`).
4. **`modificar()`**: rechaza campos que no se pueden cambiar (el hogar, quién lo creó), construye otro BO con `replace` y, si es válido, copia sus campos. Devuelve **los meses afectados**: el de antes y el de después. Ese `set` es lo que en el módulo 85 resolvían `from_db` y el *receiver* de `post_save` (§1.2): aquí es parte de la regla, a la vista.
5. **`cambios_al_recategorizar()`** es la regla de la recategorización expresada como datos, para poder aplicarla a un BO o a mil filas con un `UPDATE`.
6. **`instantanea()`**: una copia. El "antes" de la auditoría y lo que viaja en un evento no deben cambiar si el BO cambia después.
7. **`datos_auditables()`** (de `IAuditable`) usa las claves de siempre (`"cuenta"`, no `"cuenta_id"`): la tabla de auditoría del *backoffice* (módulo 79) sigue enseñando los mismos nombres.

El BO aún no lleva `huella` (la de las importaciones, módulo 75): en este módulo nadie concilia desde finanzas, y la escribe importaciones directamente en la tabla. Llega en el 88, cuando importaciones pase a crear los movimientos por el *use case* de finanzas y la regla "una fila del banco, un movimiento" se vuelva de este BO. Mientras, el repositorio no la toca al actualizar (§8.3).

### 6.3 `Categoria` y sus *domain services*

```python
# finanzas/domain/bo/categoria.py — el business object Categoria y su jerarquía de dos niveles (módulo 87)
import re
from dataclasses import dataclass, fields, replace
from typing import ClassVar

from core.domain.bo.i_auditable import IAuditable
from finanzas.domain.exceptions.color_no_valido_exception import ColorNoValidoException
from finanzas.domain.exceptions.demasiados_niveles_exception import DemasiadosNivelesException
from finanzas.domain.exceptions.nombre_vacio_exception import NombreVacioException

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")  # la misma regla que el CheckConstraint categoria_color_hex
EDITABLES = frozenset({"nombre", "color", "icono", "orden", "es_ingreso"})


@dataclass(eq=False)
class Categoria(IAuditable):
    """Una categoría de un hogar. Dos niveles como mucho: "Hogar › Luz", nunca "Hogar › Luz › Factura"."""

    tipo: ClassVar[str] = "finanzas.categoria"

    hogar_id: int
    nombre: str
    padre_id: int | None = None
    color: str = "#607d8b"
    icono: str = ""
    orden: int = 0
    es_ingreso: bool = False
    id: int | None = None

    def __post_init__(self):
        self.nombre = self.nombre.strip()
        if not self.nombre:
            raise NombreVacioException()
        if not COLOR.match(self.color):
            raise ColorNoValidoException()

    @property
    def es_raiz(self) -> bool:
        return self.padre_id is None

    def modificar(self, **cambios) -> None:
        if desconocidos := cambios.keys() - EDITABLES:
            raise TypeError(f"No se pueden modificar: {sorted(desconocidos)}")
        nuevo = replace(self, **cambios)  # valida antes de tocar nada
        for f in fields(self):
            setattr(self, f.name, getattr(nuevo, f.name))

    def colgar_de(self, padre: "Categoria | None", *, tiene_hijas: bool) -> None:
        """Mueve la categoría bajo `padre` (o a la raíz con None) sin romper los dos niveles.

        Tres casos lo romperían: ser su propia madre (un ciclo), colgar de una subcategoría y colgar una
        categoría que ya tiene hijas (tres niveles). Mirar solo si el padre tiene padre no basta.
        """
        if padre is None:
            self.padre_id = None
            return
        if self.id is not None and padre.id == self.id:
            raise DemasiadosNivelesException("Una categoría no puede ser su propia madre.")
        if not padre.es_raiz:
            raise DemasiadosNivelesException()
        if tiene_hijas:
            raise DemasiadosNivelesException("Una categoría con subcategorías no puede colgar de otra.")
        self.padre_id = padre.id

    def datos_auditables(self) -> dict:
        return {
            "nombre": self.nombre,
            "padre": self.padre_id,
            "color": self.color,
            "icono": self.icono,
            "orden": self.orden,
            "es_ingreso": self.es_ingreso,
        }

    def __str__(self) -> str:
        return self.nombre
```

`colgar_de(padre, tiene_hijas=…)` es la regla completa de los dos niveles: ni madre de sí misma, ni hija de una subcategoría, ni subcategoría si ya tiene hijas. Necesita un dato que el BO no tiene (¿tengo hijas?) y lo **recibe**: el BO no consulta repositorios, el *use case* se lo pregunta al repositorio y se lo pasa.

Lo que no es de **una** categoría va en `domain/services/`, un archivo por *domain service*:

```python
# finanzas/domain/services/reordenar_categorias.py — domain service: no es de UNA categoría (módulo 87)
from finanzas.domain.bo.categoria import Categoria


def reordenar(categorias: list[Categoria], ids: list[int]) -> list[Categoria]:
    """El orden de la lista `ids` pasa a ser el de las categorías. Los ids que no están (de otro hogar), fuera."""
    por_id = {c.id: c for c in categorias}
    for orden, categoria_id in enumerate(ids):
        if categoria_id in por_id:
            por_id[categoria_id].orden = orden
    return [por_id[i] for i in ids if i in por_id]
```

```python
# finanzas/domain/services/categorias_por_defecto.py — las categorías con las que nace cada hogar (módulos 72 y 87)
from finanzas.domain.bo.categoria import Categoria

# (nombre, color, icono, [subcategorías])
CATEGORIAS_POR_DEFECTO = [
    ("Supermercado", "#2e7d32", "shopping_cart", []),
    ("Hogar", "#6d4c41", "home", ["Alquiler / hipoteca", "Luz", "Agua", "Gas", "Internet y móvil"]),
    ("Transporte", "#1565c0", "directions_car", ["Combustible", "Transporte público", "Parking"]),
    ("Restaurantes", "#ef6c00", "restaurant", []),
    ("Salud", "#c62828", "medical_services", ["Farmacia"]),
    ("Ocio", "#8e24aa", "theaters", ["Suscripciones", "Viajes"]),
    ("Ropa", "#ad1457", "checkroom", []),
    ("Educación", "#00838f", "school", []),
    ("Otros", "#607d8b", "category", []),
]
INGRESOS_POR_DEFECTO = [("Nómina", "#1b5e20", "payments"), ("Otros ingresos", "#33691e", "savings")]


def por_defecto(hogar_id: int) -> tuple[list[Categoria], dict[str, list[Categoria]]]:
    """(raíces, {nombre de la raíz: sus hijas}). Las hijas aún no tienen padre_id: lo pone el use case
    cuando las raíces ya tienen id."""
    raices = [
        Categoria(hogar_id=hogar_id, nombre=nombre, color=color, icono=icono, orden=orden)
        for orden, (nombre, color, icono, _) in enumerate(CATEGORIAS_POR_DEFECTO)
    ]
    base = len(CATEGORIAS_POR_DEFECTO)
    raices += [
        Categoria(hogar_id=hogar_id, nombre=nombre, color=color, icono=icono, orden=base + k, es_ingreso=True)
        for k, (nombre, color, icono) in enumerate(INGRESOS_POR_DEFECTO)
    ]
    hijas = {
        nombre: [Categoria(hogar_id=hogar_id, nombre=h, color=color, icono=icono, orden=i) for i, h in enumerate(hs)]
        for nombre, color, icono, hs in CATEGORIAS_POR_DEFECTO
    }
    return raices, hijas
```

`por_defecto` devuelve las raíces y, aparte, las hijas sin `padre_id`, porque el `id` de la madre no existe hasta que se inserta. `normalizacion.py` (módulo 72) también es un *domain service*: estaba junto a los modelos sin necesitar Django, y se mueve tal cual. Pero no a finanzas: la usan también tickets (el comercio de un ticket) e importaciones (la huella de cada fila), así que va al *shared kernel*, `core/domain/services/normalizacion.py`. Si se quedara en finanzas, el dominio de importaciones dependería del de finanzas.

### 6.4 `Presupuesto`

```python
# finanzas/domain/bo/presupuesto.py — el business object Presupuesto y su alerta (módulos 76 y 87)
from dataclasses import dataclass, fields, replace
from datetime import date

from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.exceptions.importe_no_positivo_exception import ImporteNoPositivoException

EDITABLES = frozenset({"categoria_id", "mes", "importe"})


@dataclass(eq=False)
class Presupuesto:
    """Lo que un hogar quiere gastar como mucho en una categoría (y sus subcategorías) en un mes."""

    hogar_id: int
    categoria_id: int
    mes: Mes
    importe: Dinero
    alerta_enviada: bool = False
    id: int | None = None

    def __post_init__(self):
        if isinstance(self.mes, date):  # comodidad: date(2026, 10, 15) → Mes(2026, 10)
            self.mes = Mes.de(self.mes)
        if self.importe.cantidad <= 0:
            raise ImporteNoPositivoException()

    def modificar(self, **cambios) -> set[Mes]:
        if desconocidos := cambios.keys() - EDITABLES:
            raise TypeError(f"No se pueden modificar: {sorted(desconocidos)}")
        meses = {self.mes}
        nuevo = replace(self, **cambios)
        for f in fields(self):
            setattr(self, f.name, getattr(nuevo, f.name))
        return meses | {self.mes}

    def superado(self, gastado: Dinero) -> bool:
        """`gastado` es negativo (son gastos): 110 € gastados de 100 € es superado; 100 de 100, también."""
        return abs(gastado) >= self.importe

    def nueva_alerta(self, gastado: Dinero) -> bool | None:
        """¿Cambia el estado de la alerta? True: hay que avisar. False: vuelve a estar por debajo, se rearma
        (si se supera otra vez, se volverá a avisar). None: nada que hacer, ya está como debe."""
        superado = self.superado(gastado)
        return None if superado == self.alerta_enviada else superado
```

La decisión de la alerta (módulo 76) se vuelve una función que se lee como la regla: `nueva_alerta(gastado)` devuelve `True` (hay que avisar), `False` (se rearma) o `None` (nada). El "solo uno avisa si dos procesos comprueban a la vez" no es del dominio: es de la base de datos, y lo resuelve el repositorio con un `UPDATE` condicional (§8.3).

### 6.5 Los eventos de dominio

Uno por archivo en `domain/events/`, en pasado y con el sufijo `Event`:

```python
# finanzas/domain/events/movimiento_modificado_event.py (módulos 85 y 87)
from dataclasses import dataclass

from core.domain.vo.mes import Mes
from finanzas.domain.bo.movimiento import Movimiento


@dataclass(frozen=True)
class MovimientoModificadoEvent:
    movimiento: Movimiento
    meses: frozenset[Mes]  # el de antes y el de después, si ha cambiado la fecha
```

```python
# finanzas/domain/events/presupuesto_superado_event.py (módulos 85 y 87)
from dataclasses import dataclass

from core.domain.vo.dinero import Dinero


@dataclass(frozen=True)
class PresupuestoSuperadoEvent:
    presupuesto_id: int
    gastado: Dinero
```

Hechos en pasado, inmutables (`frozen=True`). No dicen **qué hacer** ("invalida el *dashboard*", "escribe en el *outbox*"): eso lo decide el *adapter*. `MovimientoModificadoEvent.meses` es un `frozenset` porque un evento no debe poder cambiar. Los demás: `MovimientoRegistradoEvent`, `MovimientoEliminadoEvent`, `MovimientosRecategorizadosEvent`, `CategoriasCambiadasEvent` y `PresupuestosCambiadosEvent`.

### 6.6 Las interfaces del lado de escritura

```python
# finanzas/domain/repositories/i_movimiento_command_repository.py — el lado de ESCRITURA (CQRS, módulo 87)
#
# SOLO lo que necesita la escritura: cargar el BO, guardarlo, borrarlo y una operación en bloque. Los listados,
# los filtros y el CSV no están aquí: son lectura (query services). Dos implementaciones: la del ORM
# (infrastructure/database/repositories) y la de memoria (tests/fakes).
from abc import ABC, abstractmethod
from collections.abc import Iterable

from core.domain.vo.mes import Mes
from finanzas.domain.bo.movimiento import Movimiento


class IMovimientoCommandRepository(ABC):
    @abstractmethod
    def obtener(self, hogar_id: int, movimiento_id: int) -> Movimiento:
        """El movimiento de ESE hogar. Si no existe o es de otro: MovimientoNoEncontradoException."""

    @abstractmethod
    def obtener_varios(self, hogar_id: int, ids: Iterable[int]) -> list[Movimiento]:
        """Los de `ids` que sean de ESE hogar, ordenados por id. Los demás no existen para quien pregunta."""

    @abstractmethod
    def guardar(self, movimiento: Movimiento) -> None:
        """Inserta o actualiza. Si es nuevo, le pone el id. Si no, lo guarda solo sobre la versión que se leyó
        (si otro lo ha cambiado entretanto, VersionCambiadaException) y le pone la nueva."""

    @abstractmethod
    def eliminar(self, movimiento: Movimiento) -> None: ...

    @abstractmethod
    def actualizar_en_bloque(self, hogar_id: int, ids: Iterable[int], cambios: dict) -> tuple[list[int], set[Mes]]:
        """Aplica `cambios` a los movimientos de `ids` que sean del hogar, en una sola operación.
        Devuelve los ids afectados y sus meses."""
```

```python
# finanzas/domain/repositories/i_categoria_command_repository.py (módulo 87)
from abc import ABC, abstractmethod

from finanzas.domain.bo.categoria import Categoria


class ICategoriaCommandRepository(ABC):
    @abstractmethod
    def obtener(self, hogar_id: int, categoria_id: int) -> Categoria:
        """De ESE hogar, o CategoriaNoEncontradaException."""

    @abstractmethod
    def del_hogar(self, hogar_id: int) -> list[Categoria]: ...

    @abstractmethod
    def tiene_hijas(self, categoria_id: int) -> bool: ...

    @abstractmethod
    def bloquear_arbol(self, hogar_id: int) -> None:
        """Dentro de una transacción: hasta el commit, nadie más cambia el árbol de categorías de ese hogar. La regla de
        los dos niveles se comprueba LEYENDO (el padre es raíz, la que se cuelga no tiene hijas), y dos peticiones a la
        vez podrían cumplirla cada una con lo que leyó y dejar tres niveles entre las dos."""

    @abstractmethod
    def guardar(self, categoria: Categoria) -> None:
        """Inserta o actualiza. Un nombre repetido en el mismo nivel: CategoriaDuplicadaException."""

    @abstractmethod
    def crear_varias(self, categorias: list[Categoria]) -> None:
        """Inserta todas de una vez y les pone el id."""

    @abstractmethod
    def guardar_orden(self, categorias: list[Categoria]) -> None: ...

    @abstractmethod
    def eliminar(self, categoria: Categoria) -> None: ...
```

```python
# finanzas/domain/repositories/i_presupuesto_command_repository.py (módulos 76 y 87)
from abc import ABC, abstractmethod
from collections.abc import Iterable

from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.bo.presupuesto import Presupuesto


class IPresupuestoCommandRepository(ABC):
    @abstractmethod
    def obtener(self, hogar_id: int, presupuesto_id: int) -> Presupuesto: ...

    @abstractmethod
    def guardar(self, presupuesto: Presupuesto) -> None:
        """Inserta o actualiza. Uno por categoría y mes: PresupuestoDuplicadoException."""

    @abstractmethod
    def eliminar(self, presupuesto: Presupuesto) -> None: ...

    @abstractmethod
    def con_gastado(self, hogar_id: int, meses: Iterable[Mes]) -> list[tuple[Presupuesto, Dinero]]:
        """Los presupuestos de esos meses con lo gastado (negativo) en su categoría y subcategorías."""

    @abstractmethod
    def cambiar_alerta(self, presupuesto_id: int, *, de: bool, a: bool) -> bool:
        """Cambia alerta_enviada SOLO si sigue valiendo `de` (un UPDATE condicional). True si la ha cambiado:
        si dos procesos comprueban a la vez, solo uno gana y solo uno avisa."""
```

```python
# finanzas/domain/repositories/i_cuenta_command_repository.py (módulo 87)
from abc import ABC, abstractmethod


class ICuentaCommandRepository(ABC):
    @abstractmethod
    def existe(self, hogar_id: int, cuenta_id: int) -> bool: ...
```

Fíjate en lo que **no** está: ni `listar`, ni `filtrar_por_fecha`, ni `buscar`. Un *command repository* tiene lo que la escritura necesita; la lectura va por *query services* (§6.7 y §8.4). Los *docstrings* son el contrato que los *contract tests* (§13.4) comprueban en las dos implementaciones.

### 6.7 El lado de lectura, también en el dominio

Cada lectura tiene su interfaz: la de los movimientos (el listado paginado, el detalle y el CSV), lo que recibe (una *query*) y lo que devuelve (*read models*):

```python
# finanzas/domain/repositories/i_movimiento_query_service.py — el lado de LECTURA de los movimientos (CQRS, módulo 87)
from abc import ABC, abstractmethod
from collections.abc import Iterator

from core.domain.read_models.pagina import Pagina
from finanzas.domain.read_models.movimiento_exportado import MovimientoExportado
from finanzas.domain.read_models.movimiento_listado import MovimientoListado
from finanzas.domain.repositories.queries.movimientos_query import MovimientosQuery


class IMovimientoQueryService(ABC):
    """Lee sin cargar BOs: la misma frontera para la API, un comando o una tool del agente (Parte 7)."""

    @abstractmethod
    def listar(self, query: MovimientosQuery) -> Pagina[MovimientoListado]:
        """Una página de los movimientos del hogar que cumplen los filtros. Por cursor (los más recientes primero)
        o, si se pide un orden, por número de página."""

    @abstractmethod
    def detalle(self, hogar_id: int, movimiento_id: int) -> MovimientoListado | None:
        """El movimiento de ESE hogar, o None. Sin contar sus adjuntos (num_adjuntos=None): eso es del listado."""

    @abstractmethod
    def exportar(self, query: MovimientosQuery) -> Iterator[MovimientoExportado]:
        """Todos los que cumplen los filtros, en el orden pedido, sin cargarlos de golpe en memoria."""
```

```python
# finanzas/domain/repositories/queries/movimientos_query.py (módulo 87)
from dataclasses import dataclass, field

from core.domain.repositories.queries.paginacion import Paginacion
from core.domain.repositories.queries.paginacion_cursor import PaginacionCursor
from finanzas.domain.repositories.queries.filtros_movimientos_query import FiltrosMovimientosQuery


@dataclass(frozen=True, slots=True)
class MovimientosQuery:
    hogar_id: int
    filtros: FiltrosMovimientosQuery = field(default_factory=FiltrosMovimientosQuery)
    orden: tuple[str, ...] = ()  # vacío: los más recientes primero; con orden, la paginación es por número
    paginacion: Paginacion | PaginacionCursor | None = None  # None: todos (el CSV)
```

```python
# finanzas/domain/repositories/queries/filtros_movimientos_query.py — qué movimientos se piden (módulos 34 y 87)
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class FiltrosMovimientosQuery:
    """Los filtros del listado y del CSV. Vacío (None, ()) = sin ese filtro."""

    fecha_desde: date | None = None
    fecha_hasta: date | None = None
    importe_min: Decimal | None = None
    importe_max: Decimal | None = None
    cuentas: tuple[int, ...] = ()
    categorias: tuple[int, ...] = ()  # una categoría principal incluye a sus subcategorías
    sin_categoria: bool | None = None
    tipo: str | None = None  # "gasto" | "ingreso"
    etiqueta: str | None = None
    origen: str | None = None
    revisado: bool | None = None
    busqueda: tuple[str, ...] = ()  # cada término, en el concepto, el comercio o las notas; todos a la vez
```

```python
# finanzas/domain/read_models/movimiento_listado.py — un movimiento, tal como se lee (módulo 87)
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class MovimientoListado:
    """Plano: con los nombres de su cuenta, su categoría y su comercio ya resueltos (una consulta, no N)."""

    id: int
    fecha: date
    importe: Decimal
    concepto: str
    cuenta_id: int
    cuenta_nombre: str
    categoria_id: int | None
    categoria_nombre: str | None
    categoria_color: str | None
    comercio_id: int | None
    comercio_nombre: str | None
    etiquetas: tuple[str, ...]
    notas: str
    origen: str
    revisado: bool
    num_adjuntos: int | None  # None: no se ha contado (el detalle no los cuenta; el listado, sí)
    creado: datetime
    version: int = 1  # la ETag del detalle (módulo 39)
```

`MovimientoListado` es **plano**: ids y nombres (`cuenta_id`, `cuenta_nombre`), sin objetos anidados ni nada del ORM. La paginación es del *shared kernel*, porque es la misma para todas las apps:

```python
# core/domain/repositories/queries/paginacion.py — paginación por número de página (módulo 87)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Paginacion:
    numero: str = "1"  # como llega ("2"); si no es un número válido, PaginaNoValidaException
    tamano: int = 20
    ultima: bool = False  # la última página, sea cual sea
```

```python
# core/domain/repositories/queries/paginacion_cursor.py — paginación por cursor (módulo 87)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PaginacionCursor:
    """Listados largos con scroll infinito: rendimiento constante, sin contar la tabla. El cursor es opaco: lo
    genera el query service en `Pagina.siguiente`/`anterior` y solo él sabe leerlo (None: la primera página)."""

    cursor: str | None = None
    tamano: int = 50
```

```python
# core/domain/read_models/pagina.py — una página de resultados, la devuelva quien la devuelva (módulo 87)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Pagina[T]:
    """Lo que devuelve un query service paginado: los read models de la página y cómo seguir.

    Dos formas de paginar, los mismos campos. Por número (`Paginacion`): `count`, `numero`, `total_paginas` y
    `siguiente`/`anterior` con el número de la página ("3"). Por cursor (`PaginacionCursor`): sin `count` (contar
    toda la tabla es justo lo que el cursor evita) y `siguiente`/`anterior` con un cursor opaco. None: no hay más.
    """

    results: list[T]
    tamano: int
    siguiente: str | None = None
    anterior: str | None = None
    count: int | None = None
    numero: int | None = None
    total_paginas: int | None = None
```

Una `Pagina` por número trae `count`, `numero` y `total_paginas`; una por cursor no cuenta la tabla (es justo lo que el cursor evita), y su `siguiente`/`anterior` es un cursor **opaco**: lo genera el *query service* y solo él sabe leerlo. Las demás interfaces de lectura son más cortas: `ICategoriaQueryService` y `ICuentaQueryService` (`listar` con una `ListadoDelHogarQuery` y `detalle`) e `IPresupuestoQueryService` (con `PresupuestosQuery`, que lleva el mes). Y la del *dashboard*:

```python
# finanzas/domain/repositories/i_dashboard_query_service.py — el lado de LECTURA del dashboard (CQRS, módulo 87)
from abc import ABC, abstractmethod

from finanzas.domain.read_models.dashboard import Dashboard
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery


class IDashboardQueryService(ABC):
    """Lee sin pasar por los BOs: agregaciones en la base de datos que devuelven un read model."""

    @abstractmethod
    def resumen(self, query: DashboardQuery) -> Dashboard:
        """Totales del mes y del anterior, gasto por categoría principal, acumulado diario, los últimos 12 meses,
        los comercios donde más se gasta, los presupuestos con lo gastado y los movimientos sin revisar."""
```

```python
# finanzas/domain/repositories/queries/dashboard_query.py — qué dashboard se pide (módulo 87)
from dataclasses import dataclass

from core.domain.vo.mes import Mes


@dataclass(frozen=True, slots=True)
class DashboardQuery:
    hogar_id: int
    mes: Mes
```

```python
# finanzas/domain/read_models/dashboard.py — el resumen de un mes, tal como se lee (módulos 77 y 87)
#
# Un read model: datos planos, sin comportamiento ni ORM. Lo devuelve el query service del dashboard
# (IDashboardQueryService) y lo traduce a su OutputDTO el use case de consulta. Vive en el dominio porque la
# interfaz que lo devuelve vive en el dominio, y el dominio no puede importar application.
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finanzas.domain.read_models.categoria_del_mes import CategoriaDelMes
from finanzas.domain.read_models.comercio_del_mes import ComercioDelMes
from finanzas.domain.read_models.dia_del_mes import DiaDelMes
from finanzas.domain.read_models.mes_en_resumen import MesEnResumen
from finanzas.domain.read_models.presupuesto_del_mes import PresupuestoDelMes


@dataclass(frozen=True, slots=True)
class Dashboard:
    mes: date  # día 1: es lo que esperan el serializer (formato AAAA-MM) y el filtro |date de las plantillas
    gastos: Decimal
    ingresos: Decimal
    balance: Decimal
    num_movimientos: int
    gastos_mes_anterior: Decimal
    variacion: Decimal | None
    por_categoria: list[CategoriaDelMes]
    acumulado: list[DiaDelMes]
    evolucion: list[MesEnResumen]
    top_comercios: list[ComercioDelMes]
    presupuestos: list[PresupuestoDelMes]
    pendientes_revision: int
```

El *read model* es datos planos (`frozen=True`, `slots=True`), sin comportamiento ni ORM, y sus piezas (`CategoriaDelMes`, `DiaDelMes`, `MesEnResumen`, `ComercioDelMes`, `PresupuestoDelMes`) tienen un archivo cada una en `domain/read_models/`. `mes` es un `date` (día 1), no un `Mes`: es lo que esperan `DashboardSerializer` (`format="%Y-%m"`) y el filtro `|date` de las plantillas de los informes.

---

## 7. Los *use cases*

### 7.1 La forma de un *use case*: interfaz, DTOs e implementación

Un paquete por *use case*. La interfaz:

```python
# finanzas/application/registrar_movimiento_use_case/i_registrar_movimiento_use_case.py (módulo 87)
from abc import ABC, abstractmethod

from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.application.shared.dtos.movimiento_output_dto import MovimientoOutputDTO


class IRegistrarMovimientoUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: RegistrarMovimientoInputDTO) -> MovimientoOutputDTO: ...
```

Lo que entra:

```python
# finanzas/application/registrar_movimiento_use_case/dtos/registrar_movimiento_input_dto.py (módulo 87)
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class RegistrarMovimientoInputDTO:
    hogar_id: int
    actor: Actor
    cuenta_id: int
    fecha: date
    importe: Decimal
    concepto: str
    categoria_id: int | None = None
    etiquetas: list[str] = field(default_factory=list)
    notas: str = ""
    revisado: bool = True
    zona_horaria: str | None = None  # la del hogar, para saber qué día es "hoy" allí; None: la del proyecto
```

Lo que sale, compartido con `ModificarMovimientoUseCase` (por eso está en `shared/`):

```python
# finanzas/application/shared/dtos/movimiento_output_dto.py — lo que devuelven los use cases de un movimiento
# (módulo 87)
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finanzas.domain.bo.movimiento import Movimiento


@dataclass(frozen=True, slots=True)
class MovimientoOutputDTO:
    """Datos planos (tipos de Python, no value objects): quien lo recibe no necesita conocer el dominio."""

    id: int
    hogar_id: int
    cuenta_id: int
    fecha: date
    importe: Decimal
    concepto: str
    categoria_id: int | None
    comercio_id: int | None
    etiquetas: tuple[str, ...]
    notas: str
    origen: str
    revisado: bool
    version: int = 1

    @classmethod
    def desde_bo(cls, m: Movimiento) -> "MovimientoOutputDTO":
        return cls(
            id=m.id,
            hogar_id=m.hogar_id,
            cuenta_id=m.cuenta_id,
            fecha=m.fecha,
            importe=m.importe.cantidad,
            concepto=m.concepto,
            categoria_id=m.categoria_id,
            comercio_id=m.comercio_id,
            etiquetas=tuple(m.etiquetas),
            notas=m.notas,
            origen=str(m.origen),
            revisado=m.revisado,
            version=m.version,
        )
```

Y la implementación:

```python
# finanzas/application/registrar_movimiento_use_case/registrar_movimiento_use_case.py (módulo 87)
#
# Un use case ORQUESTA: comprueba quién lo pide (autorización por hogar), abre la transacción, construye o carga
# los BOs, les pide que cambien (las reglas son suyas), guarda, audita y publica los eventos, todo dentro de la
# misma transacción. No sabe de HTTP, de serializers, de Celery ni del ORM: solo de interfaces.
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from core.domain.vo.dinero import Dinero
from finanzas.application.ports.i_reconocedor_comercios import IReconocedorComercios
from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.application.registrar_movimiento_use_case.i_registrar_movimiento_use_case import (
    IRegistrarMovimientoUseCase,
)
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria, exigir_cuenta
from finanzas.application.shared.dtos.movimiento_output_dto import MovimientoOutputDTO
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.enums.origen import Origen
from finanzas.domain.events.movimiento_registrado_event import MovimientoRegistradoEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class RegistrarMovimientoUseCase(IRegistrarMovimientoUseCase):
    rol_minimo = Rol.MIEMBRO

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        cuentas: ICuentaCommandRepository,
        categorias: ICategoriaCommandRepository,
        comercios: IReconocedorComercios,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.movimientos, self.cuentas, self.categorias, self.comercios = movimientos, cuentas, categorias, comercios
        self.auditoria, self.eventos, self.uow, self.reloj = auditoria, eventos, uow, reloj

    def ejecutar(self, entrada: RegistrarMovimientoInputDTO) -> MovimientoOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        movimiento = Movimiento.registrar(  # las reglas, antes de tocar la base de datos
            hoy=self.reloj.hoy(entrada.zona_horaria),
            hogar_id=entrada.hogar_id,
            cuenta_id=entrada.cuenta_id,
            fecha=entrada.fecha,
            importe=Dinero(entrada.importe),
            concepto=entrada.concepto,
            categoria_id=entrada.categoria_id,
            etiquetas=entrada.etiquetas,
            notas=entrada.notas,
            revisado=entrada.revisado,
            origen=Origen.MANUAL,
            creado_por_id=entrada.actor.usuario_id,
        )
        with self.uow:  # el movimiento, su auditoría y su evento: todo o nada (módulo 85)
            exigir_cuenta(self.cuentas, entrada.hogar_id, entrada.cuenta_id)
            if entrada.categoria_id is not None:
                exigir_categoria(self.categorias, entrada.hogar_id, entrada.categoria_id, "categoria")
            movimiento.comercio_id = self.comercios.reconocer(entrada.hogar_id, movimiento.concepto)
            self.movimientos.guardar(movimiento)
            self.auditoria.registrar(Accion.CREAR, movimiento, entrada.actor.usuario_id)
            self.eventos.publicar(MovimientoRegistradoEvent(movimiento.instantanea()))
        return MovimientoOutputDTO.desde_bo(movimiento)
```

![POST /movimientos/: la view traduce, el use case orquesta, el BO decide y los adapters escriben movimiento, auditoría y evento en una transacción](img/87-flujo.svg)

Lee `ejecutar()` de arriba abajo: es la operación entera.

1. `entrada.actor.exigir(self.rol_minimo)`: autorización, **antes** de abrir nada (un lector no abre ni una transacción: lo comprueba un test).
2. `Movimiento.registrar(...)`: las reglas, también antes de la transacción. `Dinero(entrada.importe)` convierte en el borde del dominio.
3. `with self.uow:` abre la transacción. Dentro: comprobar que cuenta y categoría son **de este hogar**, reconocer el comercio, guardar, auditar y publicar.
4. Al salir del `with`, `COMMIT`. Si cualquier paso falla (la auditoría, el *outbox*), `ROLLBACK` de todo: el ejercicio 3 lo demuestra con un publicador roto.
5. Devuelve un `MovimientoOutputDTO`, no el BO: la *view* solo necesita el `id` para leer la *response*.

Las dependencias van **por *keyword*** y con su interfaz como tipo: el constructor es la lista de lo que el *use case* necesita del mundo. `ModificarMovimientoUseCase` necesita 7 piezas; `EliminarMovimientoUseCase`, 4. Esa lista larga es información, no un problema: si un día un *use case* pide 12, está haciendo demasiado.

### 7.2 Lo común

```python
# finanzas/application/shared/autorizacion_por_hogar.py — lo que comparten los use cases de finanzas (módulo 87)
from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.exceptions.categoria_no_encontrada_exception import CategoriaNoEncontradaException
from finanzas.domain.exceptions.cuenta_no_encontrada_exception import CuentaNoEncontradaException
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


def exigir_cuenta(cuentas: ICuentaCommandRepository, hogar_id: int, cuenta_id: int) -> None:
    """Autorización por hogar: un id que llega del exterior tiene que ser de ESTE hogar."""
    if not cuentas.existe(hogar_id, cuenta_id):
        raise CuentaNoEncontradaException()


def exigir_categoria(
    categorias: ICategoriaCommandRepository, hogar_id: int, categoria_id: int, campo: str
) -> Categoria:
    try:
        return categorias.obtener(hogar_id, categoria_id)
    except CategoriaNoEncontradaException:
        # como error del formulario: 400 en errors.<campo>
        raise CategoriaNoEncontradaException(campo=campo) from None
```

`exigir_categoria` convierte un "no existe" en un error **del campo** que lo trajo (`categoria` en un movimiento, `padre` en una categoría). Y el único *port* propio de finanzas, el reconocimiento de comercios (los demás son de `core`):

```python
# finanzas/application/ports/i_reconocedor_comercios.py — un servicio que usa la aplicación (módulos 70, 74 y 87)
from abc import ABC, abstractmethod


class IReconocedorComercios(ABC):
    @abstractmethod
    def reconocer(self, hogar_id: int, texto: str) -> int | None:
        """El id del comercio de ESTE hogar que más se parece al texto ("MERCADONA SA 0042" → Mercadona), o None."""
```

### 7.3 Modificar, eliminar y recategorizar movimientos

Lo que recibe el de modificar, un `PATCH`:

```python
# finanzas/application/modificar_movimiento_use_case/dtos/modificar_movimiento_input_dto.py (módulo 87)
from dataclasses import dataclass

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class ModificarMovimientoInputDTO:
    hogar_id: int
    actor: Actor
    movimiento_id: int
    cambios: dict  # solo lo que cambia (PATCH): {"importe": Decimal("-11"), "categoria_id": 4…}
    version_esperada: int | None = None  # la que editó el cliente (If-Match); None: la que haya (If-Match: *)
    zona_horaria: str | None = None  # la del hogar, para saber qué día es "hoy" allí; None: la del proyecto
```

```python
# finanzas/application/modificar_movimiento_use_case/modificar_movimiento_use_case.py (módulo 87)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from core.domain.exceptions.version_cambiada_exception import VersionCambiadaException
from core.domain.vo.dinero import Dinero
from finanzas.application.modificar_movimiento_use_case.dtos.modificar_movimiento_input_dto import (
    ModificarMovimientoInputDTO,
)
from finanzas.application.modificar_movimiento_use_case.i_modificar_movimiento_use_case import (
    IModificarMovimientoUseCase,
)
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria, exigir_cuenta
from finanzas.application.shared.dtos.movimiento_output_dto import MovimientoOutputDTO
from finanzas.domain.events.movimiento_modificado_event import MovimientoModificadoEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class ModificarMovimientoUseCase(IModificarMovimientoUseCase):
    rol_minimo = Rol.MIEMBRO

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        cuentas: ICuentaCommandRepository,
        categorias: ICategoriaCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.movimientos, self.cuentas, self.categorias = movimientos, cuentas, categorias
        self.auditoria, self.eventos, self.uow, self.reloj = auditoria, eventos, uow, reloj

    def ejecutar(self, entrada: ModificarMovimientoInputDTO) -> MovimientoOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        cambios = dict(entrada.cambios)
        if "importe" in cambios:
            cambios["importe"] = Dinero(cambios["importe"])
        with self.uow:
            movimiento = self.movimientos.obtener(entrada.hogar_id, entrada.movimiento_id)
            if entrada.version_esperada not in (None, movimiento.version):
                raise VersionCambiadaException()  # el cliente editó una versión anterior: no se pisa la de otro
            if "cuenta_id" in cambios:
                exigir_cuenta(self.cuentas, entrada.hogar_id, cambios["cuenta_id"])
            if cambios.get("categoria_id") is not None:
                exigir_categoria(self.categorias, entrada.hogar_id, cambios["categoria_id"], "categoria")
            antes = movimiento.instantanea()
            meses = movimiento.modificar(hoy=self.reloj.hoy(entrada.zona_horaria), **cambios)
            self.movimientos.guardar(movimiento)
            self.auditoria.registrar(Accion.MODIFICAR, movimiento, entrada.actor.usuario_id, antes=antes)
            self.eventos.publicar(MovimientoModificadoEvent(movimiento.instantanea(), frozenset(meses)))
        return MovimientoOutputDTO.desde_bo(movimiento)
```

```python
# finanzas/application/eliminar_movimiento_use_case/eliminar_movimiento_use_case.py (módulo 87)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from finanzas.application.eliminar_movimiento_use_case.dtos.eliminar_movimiento_input_dto import (
    EliminarMovimientoInputDTO,
)
from finanzas.application.eliminar_movimiento_use_case.i_eliminar_movimiento_use_case import (
    IEliminarMovimientoUseCase,
)
from finanzas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class EliminarMovimientoUseCase(IEliminarMovimientoUseCase):
    rol_minimo = Rol.ADMIN  # borrar es más grave que corregir

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.movimientos, self.auditoria, self.eventos, self.uow = movimientos, auditoria, eventos, uow

    def ejecutar(self, entrada: EliminarMovimientoInputDTO) -> None:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            movimiento = self.movimientos.obtener(entrada.hogar_id, entrada.movimiento_id)
            self.auditoria.registrar(Accion.BORRAR, movimiento, entrada.actor.usuario_id)
            self.movimientos.eliminar(movimiento)
            self.eventos.publicar(MovimientoEliminadoEvent(entrada.movimiento_id, movimiento.hogar_id, movimiento.mes))
```

Lo que hay que ver en `ModificarMovimientoUseCase`:

- **`cambios` llega con tipos de Python y los nombres del dominio** (`categoria_id`, no `categoria`): lo prepara el *serializer* con `a_dominio()` (§5.7). Lo único que se convierte en *value object* antes de llamar al BO es `importe` (`Dinero`); la fecha ya es un `date`, y la comprueba `modificar()` con el `hoy` del reloj en la zona del hogar.
- **`version_esperada`** es la del `If-Match` (módulo 39), o `None` con `If-Match: *`. Si no coincide con la del BO recién cargado, `VersionCambiadaException` (un `DominioException` con `status = 412`): no se pisa lo que otro acaba de guardar. Cómo se reparte el `If-Match` entre *view*, *use case* y repositorio, en §7.8.
- **`antes = movimiento.instantanea()` va antes de `modificar()`**: el BO cambia en el sitio, y la auditoría necesita la foto de cómo estaba (§6.2).
- **`Accion.MODIFICAR`** es uno de los tres valores de `Accion` (§5.4).
- **Al eliminar, la auditoría no lleva `antes`**: `Accion.BORRAR` no compara nada; guarda `str(movimiento)` en `representacion` y la foto de sus `datos_auditables()` en `cambios` (§5.4), en la misma transacción que el borrado.

```python
# finanzas/application/recategorizar_movimientos_use_case/recategorizar_movimientos_use_case.py (módulo 87)
from dataclasses import replace

from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from finanzas.application.recategorizar_movimientos_use_case.dtos.recategorizar_movimientos_input_dto import (
    RecategorizarMovimientosInputDTO,
)
from finanzas.application.recategorizar_movimientos_use_case.i_recategorizar_movimientos_use_case import (
    IRecategorizarMovimientosUseCase,
)
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria
from finanzas.domain.bo.movimiento import Movimiento, comprobar_en_bloque
from finanzas.domain.events.movimientos_recategorizados_event import MovimientosRecategorizadosEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class RecategorizarMovimientosUseCase(IRecategorizarMovimientosUseCase):
    """Hasta 1.000 movimientos de una vez (comprobar_en_bloque, aquí y no solo en el serializer):
    un UPDATE, no 1.000 BOs guardados (no castrar el ORM).
    La regla ("elegir la categoría es revisarlo") sigue siendo del dominio: cambios_al_recategorizar.

    Se audita uno a uno (en un solo INSERT), como cualquier modificación de un movimiento.
    """

    rol_minimo = Rol.MIEMBRO

    def __init__(
        self,
        *,
        movimientos: IMovimientoCommandRepository,
        categorias: ICategoriaCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.movimientos, self.categorias, self.auditoria = movimientos, categorias, auditoria
        self.eventos, self.uow = eventos, uow

    def ejecutar(self, entrada: RecategorizarMovimientosInputDTO) -> int:
        entrada.actor.exigir(self.rol_minimo)
        pedidos = comprobar_en_bloque(entrada.ids)
        cambios = Movimiento.cambios_al_recategorizar(entrada.categoria_id)
        with self.uow:
            exigir_categoria(self.categorias, entrada.hogar_id, entrada.categoria_id, "categoria")
            antes = self.movimientos.obtener_varios(entrada.hogar_id, pedidos)  # para la auditoría: un SELECT
            ids, meses = self.movimientos.actualizar_en_bloque(entrada.hogar_id, [m.id for m in antes], cambios)
            hechos = set(ids)  # un conjunto, no uno por movimiento dentro de la comprensión
            antes = [m for m in antes if m.id in hechos]  # por si otro lo ha borrado entre medias
            despues = [replace(m, **cambios) for m in antes]  # replace() vuelve a pasar por __post_init__
            self.auditoria.registrar_varios(Accion.MODIFICAR, despues, entrada.actor.usuario_id, antes=antes)
            if ids:
                self.eventos.publicar(MovimientosRecategorizadosEvent(entrada.hogar_id, tuple(ids), frozenset(meses)))
        return len(ids)
```

`RecategorizarMovimientosUseCase` es la excepción a "cargar, cambiar, guardar": hasta mil movimientos con un `UPDATE` (§3.9). Su auditoría, como la de cualquier modificación, uno a uno: el "antes" con un `SELECT` (`obtener_varios`), el "después" aplicando a cada BO los mismos cambios (`replace`, que vuelve a pasar por las invariantes) y un solo `INSERT` (`registrar_varios`). Devuelve un número, los actualizados: un escalar no necesita DTO.

El tope de mil es una regla, y como todas, del dominio: `comprobar_en_bloque()` (en `movimiento.py`, junto a `comprobar_importe`) quita los repetidos y lanza `DemasiadosMovimientosException` si pasan de `MAXIMO_EN_BLOQUE`. El *use case* la exige, porque el comando del ejercicio 2 o una *tool* del agente no pasan por el *serializer*; si no, podrían mandar 50.000 ids, con su `IN (…)`, 50.000 BOs y 50.000 registros de auditoría. `RecategorizarSerializer` la llama con `regla()` en `validate_ids` (en lugar de `max_length=1000`), para que la API dé el error junto a los demás:

```python
# finanzas/domain/bo/movimiento.py (fragmento)
MAXIMO_EN_BLOQUE = 1000  # un IN (…), sus BOs y sus registros de auditoría: más, mejor por partes


def comprobar_en_bloque(ids) -> list[int]:
    """Los ids de una operación en bloque, sin repetir. Vale para la API, el backoffice, un comando o una tool."""
    unicos = list(dict.fromkeys(ids))
    if len(unicos) > MAXIMO_EN_BLOQUE:
        raise DemasiadosMovimientosException()
    return unicos
```

### 7.4 Categorías

```python
# finanzas/application/crear_categoria_use_case/crear_categoria_use_case.py (módulo 87)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from finanzas.application.crear_categoria_use_case.dtos.crear_categoria_input_dto import CrearCategoriaInputDTO
from finanzas.application.crear_categoria_use_case.i_crear_categoria_use_case import ICrearCategoriaUseCase
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria
from finanzas.application.shared.dtos.categoria_output_dto import CategoriaOutputDTO
from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.events.categorias_cambiadas_event import CategoriasCambiadasEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository


class CrearCategoriaUseCase(ICrearCategoriaUseCase):
    rol_minimo = Rol.MIEMBRO  # quien apunta gastos puede organizar sus categorías

    def __init__(self, *, categorias: ICategoriaCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
        self.categorias, self.eventos, self.uow = categorias, eventos, uow

    def ejecutar(self, entrada: CrearCategoriaInputDTO) -> CategoriaOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        categoria = Categoria(
            hogar_id=entrada.hogar_id,
            nombre=entrada.nombre,
            color=entrada.color,
            icono=entrada.icono,
            orden=entrada.orden,
            es_ingreso=entrada.es_ingreso,
        )
        with self.uow:
            padre = None
            if entrada.padre_id is not None:
                self.categorias.bloquear_arbol(entrada.hogar_id)  # que el padre no deje de ser raíz antes del commit
                padre = exigir_categoria(self.categorias, entrada.hogar_id, entrada.padre_id, "padre")
            categoria.colgar_de(padre, tiene_hijas=False)  # nueva: sin hijas
            self.categorias.guardar(categoria)
            self.eventos.publicar(CategoriasCambiadasEvent(entrada.hogar_id))
        return CategoriaOutputDTO.desde_bo(categoria)
```

```python
# finanzas/application/modificar_categoria_use_case/modificar_categoria_use_case.py (módulo 87)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from finanzas.application.modificar_categoria_use_case.dtos.modificar_categoria_input_dto import (
    ModificarCategoriaInputDTO,
)
from finanzas.application.modificar_categoria_use_case.i_modificar_categoria_use_case import (
    IModificarCategoriaUseCase,
)
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria
from finanzas.application.shared.dtos.categoria_output_dto import CategoriaOutputDTO
from finanzas.domain.events.categorias_cambiadas_event import CategoriasCambiadasEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository


class ModificarCategoriaUseCase(IModificarCategoriaUseCase):
    rol_minimo = Rol.MIEMBRO

    def __init__(self, *, categorias: ICategoriaCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
        self.categorias, self.eventos, self.uow = categorias, eventos, uow

    def ejecutar(self, entrada: ModificarCategoriaInputDTO) -> CategoriaOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        cambios = dict(entrada.cambios)
        with self.uow:
            if "padre_id" in cambios:  # la regla de los dos niveles se lee: que nadie mueva el árbol hasta el commit
                self.categorias.bloquear_arbol(entrada.hogar_id)
            categoria = self.categorias.obtener(entrada.hogar_id, entrada.categoria_id)
            if "padre_id" in cambios:
                padre_id = cambios.pop("padre_id")
                padre = None
                if padre_id is not None:
                    padre = exigir_categoria(self.categorias, entrada.hogar_id, padre_id, "padre")
                # tiene_hijas solo hace falta si va a colgar de otra: una consulta menos al renombrar
                categoria.colgar_de(padre, tiene_hijas=padre is not None and self.categorias.tiene_hijas(categoria.id))
            categoria.modificar(**cambios)
            self.categorias.guardar(categoria)
            self.eventos.publicar(CategoriasCambiadasEvent(entrada.hogar_id))
        return CategoriaOutputDTO.desde_bo(categoria)
```

**La regla es del BO; que dos peticiones a la vez no la rompan, del repositorio.** `colgar_de` decide con lo que se ha **leído**: que el padre es raíz y que la que se cuelga no tiene hijas. Dos peticiones a la vez: A cuelga X de Y (Y es raíz, X no tiene hijas: vale); B cuelga Y de Z (Z es raíz, Y aún no tiene hijas *confirmadas*: vale). Las dos hacen *commit* y queda Z › Y › X, tres niveles, y ninguna *constraint* lo impide (§1.2). Es el mismo error que "comprobar con un `SELECT` antes de guardar" (§3.11), y la misma respuesta: apoyarse en la base de datos. Aquí no hay *constraint* posible, así que `bloquear_arbol` hace `SELECT … FOR UPDATE` de las categorías del hogar, en orden de *pk*, **antes** de leer nada: la segunda petición espera al *commit* de la primera y lee lo que ya hay. Es el `cambiar_alerta` de los presupuestos con otra forma: un `UPDATE` condicional allí, un bloqueo aquí. Las categorías de un hogar se editan poco: bloquearlas todas no estorba a nadie. El test, con dos hilos, en el §13.6.

```python
# finanzas/application/crear_categorias_por_defecto_use_case/crear_categorias_por_defecto_use_case.py (módulo 87)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from finanzas.application.crear_categorias_por_defecto_use_case.dtos.crear_categorias_por_defecto_input_dto import (
    CrearCategoriasPorDefectoInputDTO,
)
from finanzas.application.crear_categorias_por_defecto_use_case.i_crear_categorias_por_defecto_use_case import (
    ICrearCategoriasPorDefectoUseCase,
)
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.services.categorias_por_defecto import por_defecto


class CrearCategoriasPorDefectoUseCase(ICrearCategoriasPorDefectoUseCase):
    """Las categorías con las que nace un hogar (lo dispara hogar_creado). Lo pide el sistema, no una persona:
    no exige ningún rol."""

    def __init__(self, *, categorias: ICategoriaCommandRepository, uow: IUnidadDeTrabajo):
        self.categorias, self.uow = categorias, uow

    def ejecutar(self, entrada: CrearCategoriasPorDefectoInputDTO) -> int:
        with self.uow:
            raices, hijas_de = por_defecto(entrada.hogar_id)
            self.categorias.crear_varias(raices)  # un INSERT para todas: así ya tienen id
            hijas = []
            for raiz in raices:
                for hija in hijas_de.get(raiz.nombre, []) if not raiz.es_ingreso else []:
                    hija.padre_id = raiz.id
                    hijas.append(hija)
            self.categorias.crear_varias(hijas)
        return len(raices) + len(hijas)
```

- `ModificarCategoriaUseCase` solo pregunta `tiene_hijas` si va a colgar la categoría de otra: una consulta menos en el caso normal (renombrar).
- `ReordenarCategoriasUseCase` no publica nada, a propósito: el orden no cambia ningún número del *dashboard*. `EliminarCategoriaUseCase` es del administrador (con la categoría se van sus hijas y sus presupuestos, en `CASCADE`), deja una fila en la auditoría (`Accion.BORRAR`, con `datos_auditables()` como foto de lo que había), borra y publica `CategoriasCambiadasEvent`. Por eso `Categoria` hereda de `IAuditable`: crear, renombrar o reordenar no se auditan (no se pierde nada), borrar sí.
- `CrearCategoriasPorDefectoUseCase` no comprueba roles ni publica eventos: lo pide el sistema (el *receiver* de `hogar_creado`), así que tampoco recibe un publicador.

### 7.5 Presupuestos

```python
# finanzas/application/crear_presupuesto_use_case/crear_presupuesto_use_case.py (módulos 76 y 87)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.application.crear_presupuesto_use_case.dtos.crear_presupuesto_input_dto import CrearPresupuestoInputDTO
from finanzas.application.crear_presupuesto_use_case.i_crear_presupuesto_use_case import ICrearPresupuestoUseCase
from finanzas.application.shared.autorizacion_por_hogar import exigir_categoria
from finanzas.application.shared.dtos.presupuesto_output_dto import PresupuestoOutputDTO
from finanzas.domain.bo.presupuesto import Presupuesto
from finanzas.domain.events.presupuestos_cambiados_event import PresupuestosCambiadosEvent
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.domain.repositories.i_presupuesto_command_repository import IPresupuestoCommandRepository


class CrearPresupuestoUseCase(ICrearPresupuestoUseCase):
    rol_minimo = Rol.ADMIN  # el dinero del hogar lo reparte quien lo administra

    def __init__(
        self,
        *,
        presupuestos: IPresupuestoCommandRepository,
        categorias: ICategoriaCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.presupuestos, self.categorias, self.eventos, self.uow = presupuestos, categorias, eventos, uow

    def ejecutar(self, entrada: CrearPresupuestoInputDTO) -> PresupuestoOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        presupuesto = Presupuesto(entrada.hogar_id, entrada.categoria_id, Mes.de(entrada.mes), Dinero(entrada.importe))
        with self.uow:
            exigir_categoria(self.categorias, entrada.hogar_id, entrada.categoria_id, "categoria")
            self.presupuestos.guardar(presupuesto)
            # comprobar ese mes (¿ya está superado?) e invalidar el dashboard
            self.eventos.publicar(PresupuestosCambiadosEvent(entrada.hogar_id, frozenset({presupuesto.mes})))
        return PresupuestoOutputDTO.desde_bo(presupuesto)
```

```python
# finanzas/application/comprobar_presupuestos_use_case/comprobar_presupuestos_use_case.py (módulos 76 y 87)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from finanzas.application.comprobar_presupuestos_use_case.dtos.comprobar_presupuestos_input_dto import (
    ComprobarPresupuestosInputDTO,
)
from finanzas.application.comprobar_presupuestos_use_case.i_comprobar_presupuestos_use_case import (
    IComprobarPresupuestosUseCase,
)
from finanzas.application.shared.dtos.presupuesto_output_dto import PresupuestoOutputDTO
from finanzas.domain.events.presupuesto_superado_event import PresupuestoSuperadoEvent
from finanzas.domain.repositories.i_presupuesto_command_repository import IPresupuestoCommandRepository


class ComprobarPresupuestosUseCase(IComprobarPresupuestosUseCase):
    """Detecta los presupuestos que acaban de superarse (y rearma los que han vuelto a estar por debajo).

    Lo pide el sistema (una tarea de Celery tras cada cambio de movimientos). La decisión es del dominio
    (Presupuesto.nueva_alerta); la concurrencia, del repositorio (cambiar_alerta es un UPDATE condicional).
    """

    def __init__(
        self, *, presupuestos: IPresupuestoCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo
    ):
        self.presupuestos, self.eventos, self.uow = presupuestos, eventos, uow

    def ejecutar(self, entrada: ComprobarPresupuestosInputDTO) -> list[PresupuestoOutputDTO]:
        superados = []
        with self.uow:
            for presupuesto, gastado in self.presupuestos.con_gastado(entrada.hogar_id, entrada.meses):
                alerta = presupuesto.nueva_alerta(gastado)
                if alerta is None:
                    continue
                if not self.presupuestos.cambiar_alerta(presupuesto.id, de=presupuesto.alerta_enviada, a=alerta):
                    continue  # otro proceso se ha adelantado: él avisa
                presupuesto.alerta_enviada = alerta
                if alerta:
                    superados.append(PresupuestoOutputDTO.desde_bo(presupuesto))
                    self.eventos.publicar(PresupuestoSuperadoEvent(presupuesto.id, gastado))
        return superados
```

`ComprobarPresupuestosUseCase` es `comprobar_presupuestos()` del módulo 76, con las responsabilidades separadas: la **decisión** es del dominio (`nueva_alerta`), la **concurrencia** del repositorio (`cambiar_alerta` devuelve `False` si otro proceso se adelantó: entonces avisa el otro) y el **aviso** es un evento (`PresupuestoSuperadoEvent`) que se envía cuando la transacción se confirma. En el módulo 76, la función hace las dos cosas en el mismo bucle (marca la fila y envía la *signal* `presupuesto_superado`); aquí el aviso es un hecho que el *adapter* entrega al confirmar. `ModificarPresupuestoUseCase` y `EliminarPresupuestoUseCase` siguen la forma de los de movimientos.

### 7.6 Los *use cases* de consulta: listados y detalle

Un *use case* por lectura, con la misma forma que los de comando (interfaz, InputDTO, OutputDTO), pero sin transacción ni eventos y con *query services* en lugar de *command repositories*:

```python
# finanzas/application/listar_movimientos_use_case/dtos/listar_movimientos_input_dto.py (módulo 87)
from dataclasses import dataclass, field

from core.domain.repositories.queries.paginacion import Paginacion
from core.domain.repositories.queries.paginacion_cursor import PaginacionCursor
from core.domain.vo.actor import Actor
from finanzas.domain.repositories.queries.filtros_movimientos_query import FiltrosMovimientosQuery


@dataclass(frozen=True)
class ListarMovimientosInputDTO:
    hogar_id: int
    actor: Actor
    filtros: FiltrosMovimientosQuery = field(default_factory=FiltrosMovimientosQuery)
    orden: tuple[str, ...] = ()
    paginacion: Paginacion | PaginacionCursor = field(default_factory=PaginacionCursor)
```

```python
# finanzas/application/listar_movimientos_use_case/listar_movimientos_use_case.py (módulo 87)
from core.application.dtos.pagina_output_dto import PaginaOutputDTO
from core.domain.enums.rol import Rol
from finanzas.application.listar_movimientos_use_case.dtos.listar_movimientos_input_dto import ListarMovimientosInputDTO
from finanzas.application.listar_movimientos_use_case.i_listar_movimientos_use_case import IListarMovimientosUseCase
from finanzas.application.shared.dtos.movimiento_listado_output_dto import MovimientoListadoOutputDTO
from finanzas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from finanzas.domain.repositories.queries.movimientos_query import MovimientosQuery


class ListarMovimientosUseCase(IListarMovimientosUseCase):
    """Un use case de CONSULTA: sin transacción ni eventos; pide al query service y traduce a OutputDTOs."""

    rol_minimo = Rol.LECTOR

    def __init__(self, *, movimientos: IMovimientoQueryService):
        self.movimientos = movimientos

    def ejecutar(self, entrada: ListarMovimientosInputDTO) -> PaginaOutputDTO[MovimientoListadoOutputDTO]:
        entrada.actor.exigir(self.rol_minimo)
        query = MovimientosQuery(entrada.hogar_id, entrada.filtros, entrada.orden, entrada.paginacion)
        return PaginaOutputDTO.desde_pagina(self.movimientos.listar(query), MovimientoListadoOutputDTO.desde_read_model)
```

La página que devuelve es del *shared kernel*, genérica, y su `desde_pagina` traduce cada *read model* a su OutputDTO:

```python
# core/application/dtos/pagina_output_dto.py — la página que devuelve un use case de consulta (módulo 87)
from collections.abc import Callable
from dataclasses import dataclass

from core.domain.read_models.pagina import Pagina


@dataclass(frozen=True, slots=True)
class PaginaOutputDTO[T]:
    """Los mismos campos que el read model `Pagina`, con OutputDTOs en `results`."""

    results: list[T]
    tamano: int
    siguiente: str | None = None
    anterior: str | None = None
    count: int | None = None
    numero: int | None = None
    total_paginas: int | None = None

    @classmethod
    def desde_pagina[R](cls, pagina: Pagina[R], convertir: Callable[[R], T]) -> "PaginaOutputDTO[T]":
        return cls(
            results=[convertir(r) for r in pagina.results],
            tamano=pagina.tamano,
            siguiente=pagina.siguiente,
            anterior=pagina.anterior,
            count=pagina.count,
            numero=pagina.numero,
            total_paginas=pagina.total_paginas,
        )
```

```python
# finanzas/application/shared/dtos/movimiento_listado_output_dto.py (módulo 87)
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal

from finanzas.domain.read_models.movimiento_listado import MovimientoListado


@dataclass(frozen=True, slots=True)
class MovimientoListadoOutputDTO:
    id: int
    fecha: date
    importe: Decimal
    concepto: str
    cuenta_id: int
    cuenta_nombre: str
    categoria_id: int | None
    categoria_nombre: str | None
    categoria_color: str | None
    comercio_id: int | None
    comercio_nombre: str | None
    etiquetas: tuple[str, ...]
    notas: str
    origen: str
    revisado: bool
    num_adjuntos: int | None
    creado: datetime
    version: int = 1  # la ETag del detalle (módulo 39)

    @classmethod
    def desde_read_model(cls, rm: MovimientoListado) -> "MovimientoListadoOutputDTO":
        return cls(**asdict(rm))  # los mismos campos: el read model es del dominio; el OutputDTO, del use case
```

```python
# finanzas/application/obtener_movimiento_use_case/obtener_movimiento_use_case.py (módulo 87)
from core.domain.enums.rol import Rol
from finanzas.application.obtener_movimiento_use_case.dtos.obtener_movimiento_input_dto import ObtenerMovimientoInputDTO
from finanzas.application.obtener_movimiento_use_case.i_obtener_movimiento_use_case import IObtenerMovimientoUseCase
from finanzas.application.shared.dtos.movimiento_listado_output_dto import MovimientoListadoOutputDTO
from finanzas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService


class ObtenerMovimientoUseCase(IObtenerMovimientoUseCase):
    rol_minimo = Rol.LECTOR

    def __init__(self, *, movimientos: IMovimientoQueryService):
        self.movimientos = movimientos

    def ejecutar(self, entrada: ObtenerMovimientoInputDTO) -> MovimientoListadoOutputDTO | None:
        entrada.actor.exigir(self.rol_minimo)
        leido = self.movimientos.detalle(entrada.hogar_id, entrada.movimiento_id)
        return None if leido is None else MovimientoListadoOutputDTO.desde_read_model(leido)
```

- `ObtenerMovimientoUseCase` devuelve `None` si el movimiento no es de ese hogar: decidir que eso es un 404 (y con qué cuerpo) es de la *view*. Lo usan el `GET /movimientos/{id}/` y la *response* de un `POST` o un `PATCH`.
- `ExportarMovimientosUseCase` devuelve un **generador** de `MovimientoExportadoOutputDTO`: el CSV se sigue escribiendo en *streaming*, fila a fila, sin cargar la tabla en memoria.
- Igual para el resto: `ListarCategoriasUseCase` y `ObtenerCategoriaUseCase`, `ListarCuentasUseCase` y `ObtenerCuentaUseCase` (con el saldo) y `ListarPresupuestosUseCase` y `ObtenerPresupuestoUseCase` (con lo gastado).

### 7.7 Un *use case* de consulta con *read model* propio: el *dashboard*

```python
# finanzas/application/obtener_dashboard_use_case/obtener_dashboard_use_case.py — un use case de CONSULTA (módulo 87)
#
# Lado de lectura de CQRS: usa un query service (nunca un command repository), no abre transacción y no publica
# nada. Su trabajo es exigir el rol y traducir el read model del dominio a su OutputDTO.
from dataclasses import asdict

from core.domain.enums.rol import Rol
from finanzas.application.obtener_dashboard_use_case.dtos.categoria_del_mes_output_dto import CategoriaDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.comercio_del_mes_output_dto import ComercioDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.dashboard_output_dto import DashboardOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.dia_del_mes_output_dto import DiaDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.mes_en_resumen_output_dto import MesEnResumenOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.obtener_dashboard_input_dto import ObtenerDashboardInputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.presupuesto_del_mes_output_dto import (
    PresupuestoDelMesOutputDTO,
)
from finanzas.application.obtener_dashboard_use_case.i_obtener_dashboard_use_case import IObtenerDashboardUseCase
from finanzas.domain.read_models.dashboard import Dashboard
from finanzas.domain.repositories.i_dashboard_query_service import IDashboardQueryService
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery


class ObtenerDashboardUseCase(IObtenerDashboardUseCase):
    rol_minimo = Rol.LECTOR

    def __init__(self, *, dashboard: IDashboardQueryService):
        self.dashboard = dashboard

    def ejecutar(self, entrada: ObtenerDashboardInputDTO) -> DashboardOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        return _a_output(self.dashboard.resumen(DashboardQuery(entrada.hogar_id, entrada.mes)))


def _a_output(d: Dashboard) -> DashboardOutputDTO:
    """Read model (dominio) → OutputDTO (application). Los mismos campos: se copian, sin lógica."""
    return DashboardOutputDTO(
        mes=d.mes,
        gastos=d.gastos,
        ingresos=d.ingresos,
        balance=d.balance,
        num_movimientos=d.num_movimientos,
        gastos_mes_anterior=d.gastos_mes_anterior,
        variacion=d.variacion,
        por_categoria=[CategoriaDelMesOutputDTO(**asdict(c)) for c in d.por_categoria],
        acumulado=[DiaDelMesOutputDTO(**asdict(x)) for x in d.acumulado],
        evolucion=[MesEnResumenOutputDTO(**asdict(m)) for m in d.evolucion],
        top_comercios=[ComercioDelMesOutputDTO(**asdict(c)) for c in d.top_comercios],
        presupuestos=[PresupuestoDelMesOutputDTO(**asdict(p)) for p in d.presupuestos],
        pendientes_revision=d.pendientes_revision,
    )
```

```python
# finanzas/application/obtener_dashboard_use_case/dtos/dashboard_output_dto.py (módulos 77 y 87)
#
# El contrato de application con quien lee el dashboard: la API (DashboardSerializer) y, en la Parte 7, las tools
# del agente. Tiene los mismos campos que el read model del dominio, y aun así es otra clase: el read model es lo
# que el dominio promete (IDashboardQueryService); el OutputDTO, lo que promete el use case a sus adapters.
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finanzas.application.obtener_dashboard_use_case.dtos.categoria_del_mes_output_dto import CategoriaDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.comercio_del_mes_output_dto import ComercioDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.dia_del_mes_output_dto import DiaDelMesOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.mes_en_resumen_output_dto import MesEnResumenOutputDTO
from finanzas.application.obtener_dashboard_use_case.dtos.presupuesto_del_mes_output_dto import (
    PresupuestoDelMesOutputDTO,
)


@dataclass(frozen=True, slots=True)
class DashboardOutputDTO:
    mes: date  # día 1: es lo que espera DashboardSerializer (formato AAAA-MM)
    gastos: Decimal
    ingresos: Decimal
    balance: Decimal
    num_movimientos: int
    gastos_mes_anterior: Decimal
    variacion: Decimal | None
    por_categoria: list[CategoriaDelMesOutputDTO]
    acumulado: list[DiaDelMesOutputDTO]
    evolucion: list[MesEnResumenOutputDTO]
    top_comercios: list[ComercioDelMesOutputDTO]
    presupuestos: list[PresupuestoDelMesOutputDTO]
    pendientes_revision: int
```

Sin transacción, sin eventos, sin *command repositories*: exige el rol (`LECTOR`) y traduce el *read model* a su OutputDTO. `asdict` copia campo a campo cada pieza, porque son los mismos campos. No sabe que hay una *cache* delante del *query service*: eso lo decide el contenedor (§8.5). Es el contrato del *dashboard* para la API y, en la Parte 7, para la *tool* `resumen_mes` del agente.

### 7.8 Ediciones a la vez: el `If-Match` del módulo 39, repartido por capas

En el Django "gordo" (§1.1), `perform_update` hacía tres cosas en la *view*: leer `If-Match`, comparar con la versión de la fila bloqueada y guardar. Son de tres capas distintas, y en hexagonal cada una va a la suya:

| Qué | Dónde | Por qué ahí |
|---|---|---|
| Leer `If-Match` (y el 428 si falta, y las ETag débiles) | La *view*: `version_esperada(self.request)` → `ModificarMovimientoInputDTO.version_esperada` | Es HTTP. El *use case* recibe un `int` (o `None` con `If-Match: *`), no una cabecera |
| "No se modifica una versión que ya no es la actual" | `ModificarMovimientoUseCase`: si `version_esperada` no es la del BO que ha cargado, `VersionCambiadaException` | Es la regla: un comando o un test con *fakes* la cumplen igual que la API |
| Que nadie se cuele entre leer y guardar | `MovimientoCommandRepositoryORM.guardar`: `select_for_update` de la versión, comparación con la del BO y `F("version") + 1` | Es la base de datos. El *fake* hace lo mismo en memoria (un `dict`, sin carreras) |
| El 412 | `VersionCambiadaException` (`core/domain/exceptions/`, `status = 412`) por el *exception handler* de siempre | Como cualquier error de dominio: ni un `try/except` en la *view* |

El BO lleva `version: int`, la que se leyó: no la sube él (no es una regla del negocio) sino el repositorio al guardar, que después se la pone nueva. Y la ETag sale del lado de lectura: `MovimientoListado.version` → el *presenter* → el campo `version` del *serializer*, que `retrieve` y `update` copian en la cabecera `ETag`. El test del *use case* con *fakes* (`test_modificar_una_version_anterior_es_version_cambiada_y_no_pisa_nada`) prueba la regla sin base de datos; `test_escrituras_seguras.py`, la API entera, como en el 73.

---

## 8. La base de datos y la lectura

### 8.1 `finanzas/models.py`: la puerta de entrada

```python
# finanzas/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models).
# Viven en infrastructure/database/models/, uno por archivo; este módulo es la puerta de entrada (módulo 87).
# Mismo app_label, mismas tablas, mismas migraciones: Django asigna la app por el paquete (finanzas), no por el
# archivo. Desde fuera de la app (factorías de los tests, otras apps), los modelos se importan de aquí.
from finanzas.infrastructure.database.models.categoria_model import Categoria
from finanzas.infrastructure.database.models.comercio_model import Comercio
from finanzas.infrastructure.database.models.cuenta_model import Cuenta
from finanzas.infrastructure.database.models.movimiento_model import Movimiento
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto

__all__ = ["Categoria", "Comercio", "Cuenta", "Movimiento", "Presupuesto"]
```

`from finanzas.models import Movimiento` sigue funcionando en todo el proyecto (factorías de los tests, tickets, importaciones…): el 88 no tiene que tocar esos `import` para empezar.

### 8.2 Los modelos y los `QuerySet`, uno por archivo

Cada modelo sale de `models.py` a su archivo **tal cual**: los mismos campos, los mismos `Meta`, las mismas *constraints*. Solo cambian los `import` (cada archivo importa los modelos a los que apunta y su `QuerySet`):

```python
# finanzas/infrastructure/database/models/movimiento_model.py (módulos 72, 76 y 87)
from decimal import Decimal

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from core.models import ModeloConFechas
from finanzas.infrastructure.database.models.categoria_model import Categoria
from finanzas.infrastructure.database.models.comercio_model import Comercio
from finanzas.infrastructure.database.models.cuenta_model import Cuenta
from finanzas.infrastructure.database.querysets.movimiento_queryset import MovimientoQuerySet
from hogares.models import Hogar


class Movimiento(ModeloConFechas):
    class Origen(models.TextChoices):
        MANUAL = "manual", _("Manual")
        TICKET = "ticket", _("Ticket")
        EXTRACTO = "extracto", _("Extracto bancario")

    hogar = models.ForeignKey(Hogar, on_delete=models.CASCADE, related_name="movimientos")
    cuenta = models.ForeignKey(Cuenta, on_delete=models.RESTRICT, related_name="movimientos")
    fecha = models.DateField(_("fecha"))
    importe = models.DecimalField(_("importe"), max_digits=12, decimal_places=2)  # < 0 gasto, > 0 ingreso
    concepto = models.CharField(_("concepto"), max_length=255)
    comercio = models.ForeignKey(Comercio, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")
    categoria = models.ForeignKey(
        Categoria, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos"
    )
    etiquetas = ArrayField(models.CharField(max_length=30), default=list, blank=True)
    notas = models.TextField(blank=True)
    origen = models.CharField(max_length=10, choices=Origen, default=Origen.MANUAL)
    huella = models.CharField(max_length=64, blank=True, editable=False)  # importaciones (módulo 75)
    revisado = models.BooleanField(_("revisado"), default=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    adjuntos = GenericRelation("core.Adjunto", related_query_name="movimiento")  # módulo 17
    version = models.PositiveIntegerField(default=1, editable=False)  # su ETag: If-Match al editar (módulo 39)

    objects = MovimientoQuerySet.as_manager()

    class Meta:
        verbose_name = _("movimiento")
        ordering = ["-fecha", "-id"]
        indexes = [
            models.Index(fields=["hogar", "-fecha", "-id"], name="mov_hogar_fecha"),  # listado + cursor
            models.Index(fields=["hogar", "categoria", "fecha"], name="mov_hogar_cat_fecha"),  # sin categoría (77)
            models.Index(fields=["hogar"], condition=Q(revisado=False), name="mov_pendientes_revision"),
            GinIndex(fields=["etiquetas"], name="mov_etiquetas"),
        ]
        constraints = [
            models.CheckConstraint(condition=~Q(importe=Decimal("0")), name="movimiento_importe_no_cero"),
            models.UniqueConstraint(
                fields=["cuenta", "huella"], condition=~Q(huella=""), name="movimiento_huella_unica"
            ),
        ]

    def __str__(self):
        return f"{self.fecha} {self.concepto} {self.importe}"

    @property
    def es_gasto(self) -> bool:
        return self.importe < 0

    @classmethod
    def from_db(cls, db, field_names, values, **kwargs):
        """Recuerda la fecha con la que se cargó: si se edita, el mes ANTERIOR también cambia (módulo 76)."""
        # **kwargs: Django 6.1 añadió fetch_mode=…; reenviar lo que llegue evita romperse con la próxima
        instancia = super().from_db(db, field_names, values, **kwargs)
        instancia._fecha_cargada = instancia.__dict__.get("fecha")  # None si se cargó con only()/defer() sin fecha
        return instancia

    def meses_afectados(self) -> set:
        meses = {self.fecha.replace(day=1)}
        if (antes := getattr(self, "_fecha_cargada", None)) is not None:
            meses.add(antes.replace(day=1))
        return meses
```

Los otros cuatro (`cuenta_model.py`, `categoria_model.py`, `comercio_model.py`, `presupuesto_model.py`) son igual de literales. Dentro de `database/models/` no hay BOs con los que confundirse, así que los modelos se importan entre sí sin alias.

```python
# finanzas/infrastructure/database/querysets/movimiento_queryset.py — las consultas reutilizables del ORM
# (módulos 07, 72 y 87)
from datetime import date

from django.db import models
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce

from core.domain.vo.mes import Mes


class MovimientoQuerySet(models.QuerySet):
    def del_hogar(self, hogar):
        return self.filter(hogar=hogar)

    def visibles_para(self, usuario):
        return self.filter(hogar__membresias__usuario=usuario)

    def gastos(self):
        return self.filter(importe__lt=0)

    def ingresos(self):
        return self.filter(importe__gt=0)

    def del_mes(self, mes: Mes | date):
        mes = mes if isinstance(mes, Mes) else Mes.de(mes)
        return self.filter(fecha__gte=mes.inicio, fecha__lt=mes.fin)  # rango: usa el índice (no __month)

    def pendientes_revision(self):
        return self.filter(revisado=False)

    def total(self):
        return self.aggregate(t=Coalesce(Sum("importe"), models.Value(0), output_field=models.DecimalField()))["t"]

    def con_detalle(self):
        return self.select_related("cuenta", "categoria", "categoria__padre", "comercio")

    def buscar(self, texto: str):
        return self.filter(
            Q(concepto__icontains=texto) | Q(comercio__nombre__icontains=texto) | Q(notas__icontains=texto)
        )
```

El único cambio de los `QuerySet`: `del_mes` usa `Mes` (y sigue aceptando un `date`: informes y tests le pasan fechas), en lugar de la función suelta `rango_mes`. `PresupuestoQuerySet` (con `con_gastado` y su `MesSiguiente`) va a `querysets/presupuesto_queryset.py` sin cambios.

### 8.3 Los *mappers* y los *command repositories*

```python
# finanzas/infrastructure/database/mappers/movimiento_mapper.py — BO ↔ fila (módulo 87)
#
# Explícito y aburrido, a propósito: se lee en diez segundos y es el único sitio donde Django y el dominio se tocan.
# En infraestructura, el modelo se importa como MovimientoModel: así no se confunde con el BO Movimiento.
from core.domain.vo.dinero import Dinero
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel


def movimiento_a_bo(fila: MovimientoModel) -> Movimiento:
    return Movimiento(
        id=fila.pk,
        hogar_id=fila.hogar_id,
        cuenta_id=fila.cuenta_id,
        fecha=fila.fecha,
        importe=Dinero(fila.importe),
        concepto=fila.concepto,
        categoria_id=fila.categoria_id,
        comercio_id=fila.comercio_id,
        etiquetas=list(fila.etiquetas),
        notas=fila.notas,
        origen=fila.origen,
        revisado=fila.revisado,
        creado_por_id=fila.creado_por_id,
        version=fila.version,
    )


def movimiento_a_modelo(m: Movimiento) -> MovimientoModel:
    return MovimientoModel(
        pk=m.id,
        hogar_id=m.hogar_id,
        cuenta_id=m.cuenta_id,
        fecha=m.fecha,
        importe=m.importe.cantidad,
        concepto=m.concepto,
        categoria_id=m.categoria_id,
        comercio_id=m.comercio_id,
        etiquetas=list(m.etiquetas),
        notas=m.notas,
        origen=str(m.origen),
        revisado=m.revisado,
        creado_por_id=m.creado_por_id,
        version=m.version,
    )
```

```python
# finanzas/infrastructure/database/repositories/movimiento_command_repository_orm.py (módulo 87)
#
# El lado de escritura con el ORM: traduce entre el BO y su fila (mappers/) y marca lo que guarda para que los
# receivers de red de seguridad no publiquen otra vez lo que ya publica el use case.
from django.db.models import F

from core.domain.exceptions.version_cambiada_exception import VersionCambiadaException
from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from core.infrastructure.database.guardado import guardar_fila
from core.infrastructure.signals.red_de_seguridad import publicados_por_caso_de_uso
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.exceptions.movimiento_no_encontrado_exception import MovimientoNoEncontradoException
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository
from finanzas.infrastructure.database.mappers.movimiento_mapper import movimiento_a_bo, movimiento_a_modelo
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel

CAMPOS = [
    "cuenta",
    "fecha",
    "importe",
    "concepto",
    "categoria",
    "comercio",
    "etiquetas",
    "notas",
    "origen",
    "revisado",
]  # en un UPDATE nunca cambian hogar, creado_por ni huella (la de las importaciones, módulo 75)


def _columnas(cambios: dict) -> dict:
    return {campo: v.cantidad if isinstance(v, Dinero) else v for campo, v in cambios.items()}


class MovimientoCommandRepositoryORM(IMovimientoCommandRepository):
    def obtener(self, hogar_id: int, movimiento_id: int) -> Movimiento:
        fila = MovimientoModel.objects.filter(hogar_id=hogar_id, pk=movimiento_id).first()
        if fila is None:
            raise MovimientoNoEncontradoException()
        return movimiento_a_bo(fila)

    def obtener_varios(self, hogar_id, ids):
        filas = MovimientoModel.objects.filter(hogar_id=hogar_id, pk__in=list(ids)).order_by("pk")
        return [movimiento_a_bo(f) for f in filas]

    def guardar(self, movimiento: Movimiento) -> None:
        fila = publicados_por_caso_de_uso(movimiento_a_modelo(movimiento))  # los receivers no publican: el use case sí
        if fila.pk is not None:
            # Bloqueo optimista (módulo 39): solo sobre la versión que se leyó. FOR UPDATE: entre comparar y guardar
            # no se cuela nadie; el bloqueo dura lo que la transacción del use case, no lo que tarda el usuario
            filas = MovimientoModel.objects.select_for_update().values_list("version", flat=True)
            version = filas.filter(pk=fila.pk).first()  # .get() sería un 500 si otra petición lo acaba de borrar
            if version is None:
                raise MovimientoNoEncontradoException()
            if version != movimiento.version:
                raise VersionCambiadaException()
            fila.version = F("version") + 1  # save() relee el número nuevo con RETURNING (Django 6.0)
        guardar_fila(fila, [*CAMPOS, "version"], {}, no_encontrado=MovimientoNoEncontradoException)
        movimiento.id, movimiento.version = fila.pk, fila.version

    def eliminar(self, movimiento: Movimiento) -> None:
        # delete() de una instancia: Django borra en cascada sus adjuntos (GenericRelation) como siempre
        publicados_por_caso_de_uso(MovimientoModel(pk=movimiento.id, hogar_id=movimiento.hogar_id)).delete()

    def actualizar_en_bloque(self, hogar_id, ids, cambios):
        filas = list(MovimientoModel.objects.filter(hogar_id=hogar_id, pk__in=list(ids)).values_list("pk", "fecha"))
        afectados = sorted(pk for pk, _ in filas)
        if afectados:
            # un UPDATE, sin señales; la versión también sube: un If-Match de antes ya no vale (módulo 39)
            filas_afectadas = MovimientoModel.objects.filter(pk__in=afectados)
            filas_afectadas.update(**_columnas(cambios), version=F("version") + 1)
        return afectados, {Mes.de(fecha) for _, fecha in filas}
```

```python
# finanzas/infrastructure/database/repositories/categoria_command_repository_orm.py (módulo 87)
#
# El use case no pregunta "¿existe ya una categoría con ese nombre?" antes de guardar: guarda, y si PostgreSQL
# dice que no, este repositorio traduce la constraint (por su nombre) a CategoriaDuplicadaException.
from django.db import IntegrityError, transaction

from core.infrastructure.database.guardado import guardar_fila, nombre_constraint
from core.infrastructure.signals.red_de_seguridad import publicados_por_caso_de_uso
from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.exceptions.categoria_duplicada_exception import CategoriaDuplicadaException
from finanzas.domain.exceptions.categoria_no_encontrada_exception import CategoriaNoEncontradaException
from finanzas.domain.repositories.i_categoria_command_repository import ICategoriaCommandRepository
from finanzas.infrastructure.database.mappers.categoria_mapper import categoria_a_bo, categoria_a_modelo
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel

CAMPOS = ["nombre", "padre", "color", "icono", "orden", "es_ingreso"]


class CategoriaCommandRepositoryORM(ICategoriaCommandRepository):
    errores = {"categoria_unica_por_nivel": CategoriaDuplicadaException}

    def obtener(self, hogar_id: int, categoria_id: int) -> Categoria:
        fila = CategoriaModel.objects.filter(hogar_id=hogar_id, pk=categoria_id).first()
        if fila is None:
            raise CategoriaNoEncontradaException()
        return categoria_a_bo(fila)

    def del_hogar(self, hogar_id: int) -> list[Categoria]:
        return [categoria_a_bo(f) for f in CategoriaModel.objects.filter(hogar_id=hogar_id)]

    def tiene_hijas(self, categoria_id: int) -> bool:
        return CategoriaModel.objects.filter(padre_id=categoria_id).exists()

    def bloquear_arbol(self, hogar_id: int) -> None:
        # Todas las del hogar, en orden de pk (dos transacciones que bloquean lo mismo en el mismo orden no se esperan en
        # círculo: sin deadlock). Si hay un padre, hay filas que bloquear: nunca es el SELECT FOR UPDATE vacío
        list(CategoriaModel.objects.select_for_update().filter(hogar_id=hogar_id).order_by("pk").values_list("pk"))

    def guardar(self, categoria: Categoria) -> None:
        fila = publicados_por_caso_de_uso(categoria_a_modelo(categoria))
        guardar_fila(fila, CAMPOS, self.errores, no_encontrado=CategoriaNoEncontradaException)
        categoria.id = fila.pk

    def crear_varias(self, categorias: list[Categoria]) -> None:
        try:
            with transaction.atomic():
                filas = CategoriaModel.objects.bulk_create([categoria_a_modelo(c) for c in categorias])
        except IntegrityError as e:
            if nombre_constraint(e) in self.errores:
                raise CategoriaDuplicadaException() from e
            raise
        for categoria, fila in zip(categorias, filas, strict=True):
            categoria.id = fila.pk  # PostgreSQL devuelve los ids del INSERT (RETURNING)

    def guardar_orden(self, categorias: list[Categoria]) -> None:
        filas = [CategoriaModel(pk=c.id, orden=c.orden) for c in categorias]
        CategoriaModel.objects.bulk_update(filas, ["orden"])  # una consulta (módulo 09)

    def eliminar(self, categoria: Categoria) -> None:
        # CASCADE a las subcategorías y SET_NULL a sus movimientos: lo hace la BD, y los avisos y eventos de esos
        # movimientos los publican los receivers de pre_delete / post_delete de Categoria
        publicados_por_caso_de_uso(CategoriaModel(pk=categoria.id, hogar_id=categoria.hogar_id)).delete()
```

```python
# finanzas/infrastructure/database/repositories/presupuesto_command_repository_orm.py (módulos 76 y 87)
from core.domain.vo.dinero import Dinero
from core.infrastructure.database.guardado import guardar_fila
from core.infrastructure.signals.red_de_seguridad import publicados_por_caso_de_uso
from finanzas.domain.bo.presupuesto import Presupuesto
from finanzas.domain.exceptions.presupuesto_duplicado_exception import PresupuestoDuplicadoException
from finanzas.domain.exceptions.presupuesto_no_encontrado_exception import PresupuestoNoEncontradoException
from finanzas.domain.repositories.i_presupuesto_command_repository import IPresupuestoCommandRepository
from finanzas.infrastructure.database.mappers.presupuesto_mapper import presupuesto_a_bo, presupuesto_a_modelo
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel

CAMPOS = ["categoria", "mes", "importe"]  # alerta_enviada, NUNCA aquí: solo con cambiar_alerta()


class PresupuestoCommandRepositoryORM(IPresupuestoCommandRepository):
    errores = {"presupuesto_unico": PresupuestoDuplicadoException}

    def obtener(self, hogar_id: int, presupuesto_id: int) -> Presupuesto:
        fila = PresupuestoModel.objects.filter(hogar_id=hogar_id, pk=presupuesto_id).first()
        if fila is None:
            raise PresupuestoNoEncontradoException()
        return presupuesto_a_bo(fila)

    def guardar(self, presupuesto: Presupuesto) -> None:
        fila = publicados_por_caso_de_uso(presupuesto_a_modelo(presupuesto))
        guardar_fila(fila, CAMPOS, self.errores, no_encontrado=PresupuestoNoEncontradoException)
        presupuesto.id = fila.pk

    def eliminar(self, presupuesto: Presupuesto) -> None:
        # una instancia marcada, no QuerySet.delete(): las que carga un QuerySet llegan SIN marcar al receiver de
        # red de seguridad, y movimientos_cambiados saldría dos veces (la del receiver y la del use case)
        fila = PresupuestoModel(pk=presupuesto.id, hogar_id=presupuesto.hogar_id, mes=presupuesto.mes.inicio)
        publicados_por_caso_de_uso(fila).delete()

    def con_gastado(self, hogar_id, meses):
        filas = PresupuestoModel.objects.filter(
            hogar_id=hogar_id, mes__in=[m.inicio for m in meses]
        ).con_gastado()  # una Subquery correlacionada para todos (módulo 76)
        return [(presupuesto_a_bo(f), Dinero(f.gastado)) for f in filas]

    def cambiar_alerta(self, presupuesto_id: int, *, de: bool, a: bool) -> bool:
        return bool(PresupuestoModel.objects.filter(pk=presupuesto_id, alerta_enviada=de).update(alerta_enviada=a))
```

La marca de `publicados_por_caso_de_uso` (§3.8) se entiende con los dos caminos por los que se guarda un movimiento en este módulo:

| Quién guarda | ¿Instancia marcada? | Quién escribe el *outbox* y envía `movimientos_cambiados` |
|---|---|---|
| `RegistrarMovimientoUseCase` → `MovimientoCommandRepositoryORM.guardar` | Sí | El *use case* (`self.eventos.publicar`, §9.2); los *receivers* de `post_save` ven la marca y no hacen nada |
| Tickets, importaciones, el admin: `Movimiento.objects.create(...)` (hasta el 88) | No | Los *receivers* de `post_save`: `eventos/receptores.py` y la red de seguridad de `finanzas` (§9.3), como en el módulo 76 |

El mapa completo (con el borrado de categorías y lo que pasa después del *commit*), al principio del §9. Las decisiones de esta sección, en §3.8 y §3.11.

Paso a paso:

1. **`guardar_fila()`** (§3.11, en `core`) hace `INSERT` si la fila no tiene `pk` y `UPDATE` **solo de los campos del dominio** si la tiene (`save(update_fields=…)`). Así un `UPDATE` nunca pisa lo que el BO no conoce (la `huella` de las importaciones, `creado`) y no hace falta leer la fila antes. `"actualizado"` va en la lista porque `auto_now` solo se aplica a los campos que se guardan. Todo dentro de un *savepoint*; `nombre_constraint()` saca el nombre de la *constraint* del error de psycopg (`diag.constraint_name`), sin buscar `"presupuesto_unico"` en un mensaje que cambia con el idioma del servidor.
2. **El *mapping*** (`movimiento_a_bo`, `movimiento_a_modelo`, en `mappers/`) es explícito y aburrido, a propósito: se lee en diez segundos y es el único sitio donde Django y el dominio se tocan.
3. **`publicados_por_caso_de_uso()`** marca la instancia antes de `save()`/`delete()`: los *receivers* de red de seguridad la saltarán (§9.3).
4. **`eliminar`** borra con `Model.delete()` sobre una instancia marcada con solo el `pk` (y lo que lee el *receiver*): Django sigue borrando en cascada los adjuntos (`GenericRelation`, módulo 17) como antes. Los presupuestos, igual: `PresupuestoModel.objects.filter(pk=…).delete()` cargaría instancias **sin marcar**, el *receiver* no las saltaría y `movimientos_cambiados` se enviaría dos veces. En el módulo 88, un *context manager* de `red_de_seguridad.py` (`en_un_caso_de_uso()`) marca todo lo que se escribe dentro de su bloque, y entonces un repositorio también puede borrar en bloque con `QuerySet.delete()`.
5. **`actualizar_en_bloque`**: una consulta para saber qué ids son del hogar (y sus fechas, para los meses) y un `UPDATE`. Y **`obtener_varios`**, el "antes" de la auditoría de recategorizar: un `SELECT` para todos.
6. **Leído y borrado por otra petición antes de guardar**: el `UPDATE` no toca ninguna fila. Para movimientos, `.filter().first()` en la comprobación de la versión; para categorías y presupuestos, `guardar_fila(..., no_encontrado=...)` traduce el `Model.NotUpdated` que lanza Django cuando el `UPDATE` no encuentra la fila. Las dos cosas acaban en el "no encontrado" del dominio (un 404), no en un 500. Los *fakes* se portan igual, y el *contract test* `test_guardar_lo_que_otra_peticion_acaba_de_borrar_es_no_encontrado` lo comprueba contra los dos.
7. **`cambiar_alerta`** es el `UPDATE … WHERE alerta_enviada = de` del módulo 76: si devuelve 0 filas, otro proceso se adelantó.
8. **`CAMPOS` de presupuestos no incluye `alerta_enviada`**: si un admin cambia el importe mientras una *task* marca la alerta, el `UPDATE` del admin no debe deshacer lo que hizo la *task*.

`CuentaCommandRepositoryORM` (`existe`) completa los cuatro; los otros dos *mappers* (`categoria_mapper.py`, `presupuesto_mapper.py`) son iguales que el de movimientos.

### 8.4 Los *query services*: el ORM entero, por dentro

```python
# finanzas/infrastructure/database/repositories/movimiento_query_service_orm.py — IMovimientoQueryService con el ORM
# (módulos 34, 37, 73 y 87)
#
# Todo el ORM dentro: select_related para los nombres (una consulta, no N), Count de los adjuntos, values_list e
# iterator para el CSV, keyset para el cursor. Fuera solo salen read models.
from collections.abc import Iterator
from functools import reduce
from operator import and_

from django.db.models import Count, Q

from core.domain.read_models.pagina import Pagina
from core.domain.repositories.queries.paginacion_cursor import PaginacionCursor
from core.infrastructure.database import paginacion
from finanzas.domain.read_models.movimiento_exportado import MovimientoExportado
from finanzas.domain.read_models.movimiento_listado import MovimientoListado
from finanzas.domain.repositories.i_movimiento_query_service import IMovimientoQueryService
from finanzas.domain.repositories.queries.filtros_movimientos_query import FiltrosMovimientosQuery
from finanzas.domain.repositories.queries.movimientos_query import MovimientosQuery
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel

RECIENTES_PRIMERO = ("-fecha", "-id")  # el orden por defecto y el del cursor (índice mov_hogar_fecha)
CAMPOS_BUSQUEDA = ("concepto", "comercio__nombre", "notas")


def _filtrar(qs, f: FiltrosMovimientosQuery):
    if f.fecha_desde is not None:
        qs = qs.filter(fecha__gte=f.fecha_desde)
    if f.fecha_hasta is not None:
        qs = qs.filter(fecha__lte=f.fecha_hasta)
    if f.importe_min is not None:
        qs = qs.filter(importe__gte=f.importe_min)
    if f.importe_max is not None:
        qs = qs.filter(importe__lte=f.importe_max)
    if f.cuentas:
        qs = qs.filter(cuenta_id__in=f.cuentas)
    if f.categorias:  # una categoría principal incluye a sus hijas
        qs = qs.filter(Q(categoria_id__in=f.categorias) | Q(categoria__padre_id__in=f.categorias))
    if f.sin_categoria is not None:
        qs = qs.filter(categoria__isnull=f.sin_categoria)
    if f.tipo == "gasto":
        qs = qs.gastos()
    elif f.tipo == "ingreso":
        qs = qs.ingresos()
    if f.etiqueta:
        qs = qs.filter(etiquetas__contains=[f.etiqueta.lower()])
    if f.origen:
        qs = qs.filter(origen=f.origen)
    if f.revisado is not None:
        qs = qs.filter(revisado=f.revisado)
    if f.busqueda:  # cada término en alguno de los campos; todos los términos a la vez
        terminos = (reduce(Q.__or__, (Q(**{f"{c}__icontains": t}) for c in CAMPOS_BUSQUEDA)) for t in f.busqueda)
        qs = qs.filter(reduce(and_, terminos))
    return qs


def _a_listado(fila: MovimientoModel) -> MovimientoListado:
    return MovimientoListado(
        id=fila.pk,
        fecha=fila.fecha,
        importe=fila.importe,
        concepto=fila.concepto,
        cuenta_id=fila.cuenta_id,
        cuenta_nombre=fila.cuenta.nombre,
        categoria_id=fila.categoria_id,
        categoria_nombre=fila.categoria.nombre if fila.categoria_id else None,
        categoria_color=fila.categoria.color if fila.categoria_id else None,
        comercio_id=fila.comercio_id,
        comercio_nombre=fila.comercio.nombre if fila.comercio_id else None,
        etiquetas=tuple(fila.etiquetas),
        notas=fila.notas,
        origen=fila.origen,
        revisado=fila.revisado,
        num_adjuntos=getattr(fila, "num_adjuntos", None),
        creado=fila.creado,
        version=fila.version,
    )


class MovimientoQueryServiceORM(IMovimientoQueryService):
    @staticmethod
    def _del_hogar(hogar_id: int):
        return MovimientoModel.objects.filter(hogar_id=hogar_id).con_detalle()

    def listar(self, query: MovimientosQuery) -> Pagina[MovimientoListado]:
        qs = _filtrar(self._del_hogar(query.hogar_id), query.filtros).annotate(num_adjuntos=Count("adjuntos"))
        if isinstance(query.paginacion, PaginacionCursor):
            return paginacion.por_cursor(qs, query.paginacion, RECIENTES_PRIMERO, _a_listado)
        return paginacion.por_numero(qs.order_by(*(query.orden or RECIENTES_PRIMERO)), query.paginacion, _a_listado)

    def detalle(self, hogar_id: int, movimiento_id: int) -> MovimientoListado | None:
        fila = self._del_hogar(hogar_id).filter(pk=movimiento_id).first()
        return None if fila is None else _a_listado(fila)

    def exportar(self, query: MovimientosQuery) -> Iterator[MovimientoExportado]:
        qs = _filtrar(MovimientoModel.objects.filter(hogar_id=query.hogar_id), query.filtros)
        filas = qs.order_by(*(query.orden or RECIENTES_PRIMERO)).values_list(
            "fecha", "concepto", "importe", "cuenta__nombre", "categoria__nombre", "etiquetas"
        )
        for fecha, concepto, importe, cuenta, categoria, etiquetas in filas.iterator(chunk_size=2000):
            yield MovimientoExportado(fecha, concepto, importe, cuenta, categoria, tuple(etiquetas))
```

- **Las mismas consultas** que estaban en los `get_queryset()` y en los filtros de las *views*: `con_detalle()` (un `select_related`: los nombres de cuenta, categoría y comercio en la misma consulta), `Count("adjuntos")` solo en el listado, la búsqueda término a término en tres campos y "una categoría incluye a sus subcategorías".
- **Los filtros son datos del dominio** (`FiltrosMovimientosQuery`), no un `FilterSet`: `_filtrar` los aplica uno a uno. django-filter se queda en la API, validando.
- **`detalle` no cuenta los adjuntos** (`num_adjuntos=None`): nunca lo ha hecho, y el *serializer* pone su valor por defecto, como siempre.
- **`exportar` es un generador** sobre `values_list(...).iterator(chunk_size=2000)`: el CSV de 50.000 movimientos no se carga en memoria.

La paginación, común a todos los *query services*:

```python
# core/infrastructure/database/paginacion.py — paginar un QuerySet dentro de un query service (módulo 87)
#
# Los query services del ORM devuelven `Pagina[T]` (core/domain/read_models): el QuerySet, con todas sus
# optimizaciones, no sale de aquí. Por número, con el Paginator de Django (como PageNumberPagination de DRF);
# por cursor, keyset sobre los campos de orden (como CursorPagination, sin COUNT y con rendimiento constante).
import base64
import json
from collections.abc import Callable

from django.core.exceptions import ValidationError
from django.core.paginator import InvalidPage, Paginator
from django.db.models import Q

from core.domain.exceptions.cursor_no_valido_exception import CursorNoValidoException
from core.domain.exceptions.pagina_no_valida_exception import PaginaNoValidaException
from core.domain.read_models.pagina import Pagina
from core.domain.repositories.queries.paginacion import Paginacion
from core.domain.repositories.queries.paginacion_cursor import PaginacionCursor


def por_numero(qs, paginacion: Paginacion, a_read_model: Callable) -> Pagina:
    paginator = Paginator(qs, paginacion.tamano)
    try:
        pagina = paginator.page(paginator.num_pages if paginacion.ultima else paginacion.numero)
    except InvalidPage:
        raise PaginaNoValidaException() from None
    return Pagina(
        results=[a_read_model(fila) for fila in pagina],
        tamano=paginacion.tamano,
        siguiente=str(pagina.next_page_number()) if pagina.has_next() else None,
        anterior=str(pagina.previous_page_number()) if pagina.has_previous() else None,
        count=paginator.count,
        numero=pagina.number,
        total_paginas=paginator.num_pages,
    )


# ── Por cursor: keyset sobre campos descendentes ("-fecha", "-id"). El cursor guarda la posición de una fila ──
def _codificar(fila, campos: tuple[str, ...], hacia_atras: bool) -> str:
    posicion = [str(getattr(fila, c.lstrip("-"))) for c in campos]
    return base64.urlsafe_b64encode(json.dumps({"p": posicion, "r": hacia_atras}).encode()).decode()


def _decodificar(cursor: str) -> tuple[list[str], bool]:
    try:
        datos = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return [str(v) for v in datos["p"]], bool(datos["r"])
    except (ValueError, KeyError, TypeError):
        raise CursorNoValidoException() from None


def _despues_de(campos: tuple[str, ...], posicion: list[str], hacia_atras: bool) -> Q:
    """Las filas que van después de `posicion` en el orden de `campos` (o antes, si `hacia_atras`)."""
    condicion, iguales = Q(), Q()
    for campo, valor in zip(campos, posicion, strict=True):
        nombre = campo.lstrip("-")
        descendente = campo.startswith("-") != hacia_atras
        condicion |= iguales & Q(**{f"{nombre}__{'lt' if descendente else 'gt'}": valor})
        iguales &= Q(**{nombre: valor})
    return condicion


def por_cursor(qs, paginacion: PaginacionCursor, campos: tuple[str, ...], a_read_model: Callable) -> Pagina:
    n = paginacion.tamano
    if not paginacion.cursor:
        filas = list(qs.order_by(*campos)[: n + 1])
        hay_mas, hacia_atras, desde_cursor = len(filas) > n, False, False
    else:
        posicion, hacia_atras = _decodificar(paginacion.cursor)
        if len(posicion) != len(campos):
            raise CursorNoValidoException()
        orden = campos if not hacia_atras else tuple(c[1:] if c.startswith("-") else f"-{c}" for c in campos)
        try:
            filas = list(qs.filter(_despues_de(campos, posicion, hacia_atras)).order_by(*orden)[: n + 1])
        except (ValidationError, ValueError, TypeError) as e:  # un valor que no encaja ("fecha": "patata")
            raise CursorNoValidoException() from e
        hay_mas, desde_cursor = len(filas) > n, True
    filas = filas[:n]
    if hacia_atras:
        filas.reverse()
    siguiente = anterior = None
    if filas:
        if hacia_atras:
            anterior = _codificar(filas[0], campos, True) if hay_mas else None
            siguiente = _codificar(filas[-1], campos, False)
        else:
            siguiente = _codificar(filas[-1], campos, False) if hay_mas else None
            anterior = _codificar(filas[0], campos, True) if desde_cursor else None
    return Pagina(results=[a_read_model(f) for f in filas], tamano=n, siguiente=siguiente, anterior=anterior)
```

- **Por número**, con el `Paginator` de Django, el mismo que usa `PageNumberPagination` de DRF: mismos `count` y `total_pages`, y la misma página "no válida" (que el *handler* de core responde exactamente como lo hacía DRF, §11.4).
- **Por cursor**, con ***keyset pagination***: el cursor guarda la posición (`fecha` e `id`) de la última fila, y la página siguiente es `WHERE fecha < F OR (fecha = F AND id < I) ORDER BY fecha DESC, id DESC LIMIT 51` (lo mismo que comparar las tuplas, `(fecha, id) < (F, I)`). Una consulta, sin `COUNT` y sin `OFFSET`: igual de rápida en la página 1 que en la 200 (el índice `mov_hogar_fecha`, módulo 72). El 51 es para saber si hay más.
- **El cursor es opaco** (`base64` de un JSON): la API lo pega en la URL de `next` y lo recibe de vuelta, sin saber qué lleva.

Con datos se ve mejor. Cinco movimientos y páginas de 2 (`tamano=2`), en el orden del listado (`-fecha`, `-id`):

| `id` | `fecha` |
|---|---|
| 45 | 2026-10-15 |
| 44 | 2026-10-14 |
| 41 | 2026-10-14 |
| 40 | 2026-10-12 |
| 38 | 2026-10-10 |

1. **Primera página, sin cursor**: `ORDER BY fecha DESC, id DESC LIMIT 3`. Llegan 45, 44 y 41: sobra una, así que **hay más** (para eso es el `n + 1`). Se devuelven 45 y 44; `siguiente` es la posición de la última, `{"p": ["2026-10-14", "44"], "r": false}` (en *base64*, `eyJwIjogWyIyMDI2LTEwLTE0IiwgIjQ0Il0sICJyIjogZmFsc2V9`), y `anterior` es `None`.
2. **Con ese cursor**: `_despues_de` construye `fecha < '2026-10-14' OR (fecha = '2026-10-14' AND id < 44)`. La segunda parte es la que importa: 44 y 41 tienen la misma fecha, y sin el `id` el 41 se perdería o saldría dos veces. Llegan 41, 40 y 38 (hay más): se devuelven 41 y 40, con `siguiente = {"p": ["2026-10-12", "40"], "r": false}` y, como se ha llegado desde un cursor, `anterior = {"p": ["2026-10-14", "41"], "r": true}`.
3. **Volver atrás** con ese `anterior`: `"r": true` da la vuelta a la comparación y al orden, `fecha > '2026-10-14' OR (fecha = '2026-10-14' AND id > 41) ORDER BY fecha ASC, id ASC LIMIT 3`. Llegan 44 y 45 (no sobra ninguna: no hay más hacia atrás, `anterior = None`), y `reverse()` las deja como 45, 44: la primera página otra vez, con el mismo `siguiente` que en el paso 1.

El `descendente = campo.startswith("-") != hacia_atras` de `_despues_de` es ese «dar la vuelta»: un campo descendente se compara con `lt`, salvo hacia atrás. Las decisiones de esta sección, en §3.9.

Los demás *query services* son más cortos: `CuentaQueryServiceORM` (con el saldo), `CategoriaQueryServiceORM` (con `values_list`: sin instancias) y este, con la `Subquery` de lo gastado:

```python
# finanzas/infrastructure/database/repositories/presupuesto_query_service_orm.py — IPresupuestoQueryService con el ORM
# (módulos 07, 76 y 87)
from finanzas.domain.read_models.presupuesto_con_gastado import PresupuestoConGastado
from finanzas.domain.repositories.i_presupuesto_query_service import IPresupuestoQueryService
from finanzas.domain.repositories.queries.presupuestos_query import PresupuestosQuery
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel


def _a_read_model(p: PresupuestoModel) -> PresupuestoConGastado:
    return PresupuestoConGastado(id=p.pk, categoria_id=p.categoria_id, mes=p.mes, importe=p.importe, gastado=p.gastado)


class PresupuestoQueryServiceORM(IPresupuestoQueryService):
    @staticmethod
    def _con_gastado(hogar_id: int):
        # Subquery correlacionada (módulos 07 y 76): lo gastado de todos los presupuestos en una consulta
        return PresupuestoModel.objects.filter(hogar_id=hogar_id).select_related("categoria").con_gastado()

    def listar(self, query: PresupuestosQuery) -> list[PresupuestoConGastado]:
        qs = self._con_gastado(query.hogar_id)
        if query.mes is not None:
            qs = qs.filter(mes=query.mes.inicio)
        return [_a_read_model(p) for p in qs.order_by(*(query.orden or ("categoria__orden",)))]

    def detalle(self, hogar_id: int, presupuesto_id: int) -> PresupuestoConGastado | None:
        fila = self._con_gastado(hogar_id).filter(pk=presupuesto_id).first()
        return None if fila is None else _a_read_model(fila)
```

### 8.5 El *dashboard*: un *query service* con su interfaz… y una *cache* delante

```python
# finanzas/infrastructure/database/repositories/dashboard_query_service_orm.py — IDashboardQueryService con el ORM
# (módulos 77 y 87)
"""Datos del dashboard de un mes: agregaciones en la base de datos (nunca bucles en Python sobre movimientos).

El lado de LECTURA de CQRS: sin BOs ni command repositories, con todo el ORM (agregación condicional, ventanas,
subconsultas). Devuelve el read model del dominio (finanzas/domain/read_models/dashboard.py).
"""

from decimal import Decimal

from django.db.models import Count, F, Q, Sum, Window
from django.db.models.functions import Coalesce, TruncMonth

from core.domain.vo.mes import Mes
from finanzas.domain.read_models.categoria_del_mes import CategoriaDelMes
from finanzas.domain.read_models.comercio_del_mes import ComercioDelMes
from finanzas.domain.read_models.dashboard import Dashboard
from finanzas.domain.read_models.dia_del_mes import DiaDelMes
from finanzas.domain.read_models.mes_en_resumen import MesEnResumen
from finanzas.domain.read_models.presupuesto_del_mes import PresupuestoDelMes
from finanzas.domain.repositories.i_dashboard_query_service import IDashboardQueryService
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel

CERO = Decimal("0")


class DashboardQueryServiceORM(IDashboardQueryService):
    def resumen(self, query: DashboardQuery) -> Dashboard:
        hogar_id, mes = query.hogar_id, query.mes
        del_mes = MovimientoModel.objects.filter(hogar_id=hogar_id).del_mes(mes)
        t = self._totales(hogar_id, mes)
        gastos, gastos_antes = -t["gastos"], -t["gastos_antes"]
        return Dashboard(
            mes=mes.inicio,
            gastos=gastos,
            ingresos=t["ingresos"],
            balance=t["ingresos"] - gastos,
            num_movimientos=t["num"],
            gastos_mes_anterior=gastos_antes,
            variacion=round((gastos - gastos_antes) * 100 / gastos_antes, 1) if gastos_antes else None,
            por_categoria=self._por_categoria(del_mes),
            acumulado=self._acumulado_diario(del_mes),
            evolucion=self._evolucion(hogar_id, mes),
            top_comercios=[
                ComercioDelMes(**fila)
                for fila in del_mes.gastos()
                .filter(comercio__isnull=False)
                .values("comercio", nombre=F("comercio__nombre"))
                .annotate(total=-Sum("importe"), veces=Count("id"))
                .order_by("-total")[:5]
            ],
            presupuestos=[
                PresupuestoDelMes(
                    categoria=p.categoria.nombre,
                    importe=p.importe,
                    gastado=-p.gastado,
                    porcentaje=int(-p.gastado * 100 / p.importe),
                )
                for p in PresupuestoModel.objects.filter(hogar_id=hogar_id, mes=mes.inicio)
                .con_gastado()
                .select_related("categoria")
            ],
            pendientes_revision=MovimientoModel.objects.filter(hogar_id=hogar_id).pendientes_revision().count(),
        )

    @staticmethod
    def _totales(hogar_id: int, mes: Mes) -> dict:
        """Totales del mes y del anterior en UNA consulta: agregación condicional (Sum(..., filter=Q(...)), módulo 07)."""
        este_mes, mes_previo = Q(fecha__gte=mes.inicio), Q(fecha__lt=mes.inicio)
        return (
            MovimientoModel.objects.filter(hogar_id=hogar_id)
            .filter(fecha__gte=mes.anterior().inicio, fecha__lt=mes.fin)  # el índice (hogar, -fecha) acota a dos meses
            .aggregate(
                gastos=Coalesce(Sum("importe", filter=este_mes & Q(importe__lt=0)), CERO),
                ingresos=Coalesce(Sum("importe", filter=este_mes & Q(importe__gt=0)), CERO),
                num=Count("id", filter=este_mes),
                gastos_antes=Coalesce(Sum("importe", filter=mes_previo & Q(importe__lt=0)), CERO),
            )
        )

    @staticmethod
    def _por_categoria(movimientos) -> list[CategoriaDelMes]:
        """Gasto por categoría PRINCIPAL: las subcategorías suman en su padre (Coalesce(padre, categoría))."""
        filas = (
            movimientos.gastos()
            .annotate(principal=Coalesce("categoria__padre", "categoria"))
            .values("principal")
            .annotate(total=Sum("importe"))
            .order_by("total")  # negativos: el mayor gasto primero
        )
        principales = [f["principal"] for f in filas if f["principal"]]
        nombres = {c.pk: c for c in CategoriaModel.objects.filter(pk__in=principales)}
        total = sum(f["total"] for f in filas) or Decimal("1")
        return [
            CategoriaDelMes(
                categoria=f["principal"],
                nombre=nombres[f["principal"]].nombre if f["principal"] else "Sin categoría",
                color=nombres[f["principal"]].color if f["principal"] else "#9e9e9e",
                total=-f["total"],
                porcentaje=round(f["total"] * 100 / total, 1),
            )
            for f in filas
        ]

    @staticmethod
    def _acumulado_diario(movimientos) -> list[DiaDelMes]:
        """Gasto de cada día y acumulado del mes con funciones de ventana (módulo 11).

        Ventana con marco RANGE (el de por defecto con ORDER BY): las filas del mismo día son "pares" y
        comparten el acumulado del final del día. Por eso basta un DISTINCT sobre (fecha, dia, acumulado).
        """
        filas = (
            movimientos.gastos()
            .annotate(
                dia=Window(Sum("importe"), partition_by=[F("fecha")]),
                acumulado=Window(Sum("importe"), order_by=F("fecha").asc()),
            )
            .values("fecha", "dia", "acumulado")
            .order_by("fecha")
            .distinct()
        )
        return [DiaDelMes(fecha=f["fecha"], gasto=-f["dia"], acumulado=-f["acumulado"]) for f in filas]

    @staticmethod
    def _evolucion(hogar_id: int, hasta: Mes, meses: int = 12) -> list[MesEnResumen]:
        periodo = hasta.ultimos(meses)
        filas = (
            MovimientoModel.objects.filter(hogar_id=hogar_id)
            .filter(fecha__gte=periodo[0].inicio, fecha__lt=hasta.fin)
            .annotate(mes=TruncMonth("fecha"))
            .values("mes")
            .annotate(
                gastos=Coalesce(Sum("importe", filter=Q(importe__lt=0)), CERO),
                ingresos=Coalesce(Sum("importe", filter=Q(importe__gt=0)), CERO),
            )
            .order_by("mes")
        )
        por_mes = {f["mes"]: f for f in filas}
        vacio = {"gastos": CERO, "ingresos": CERO}  # los meses sin movimientos, a cero: el gráfico necesita los 12
        return [
            MesEnResumen(
                mes=m.inicio,
                gastos=-por_mes.get(m.inicio, vacio)["gastos"],
                ingresos=por_mes.get(m.inicio, vacio)["ingresos"],
            )
            for m in periodo
        ]
```

Las consultas son las del módulo 77, sin cambios. Lo que cambia:

- **Implementa `IDashboardQueryService`** y devuelve el *read model* `Dashboard` (§6.7) en lugar de un `dict`. `DashboardSerializer` lee atributos igual que claves, y las plantillas de los informes (`{{ resumen.gastos }}`) también: ni el *serializer* ni las plantillas cambian.
- **`Mes`** en lugar de fechas día 1: `mes.anterior()`, `hasta.ultimos(12)`. Y `hogar_id` en lugar del modelo `Hogar`: la consulta SQL es la misma (`WHERE hogar_id = …`).

La *cache* versionada del módulo 77 es otro *adapter*, con la misma interfaz:

```python
# finanzas/infrastructure/cache/dashboard_cache.py — la caché del dashboard, versionada por hogar (módulos 77 y 87)
#
# Un adapter que envuelve a otro (patrón decorator): DashboardQueryServiceCache cumple la misma interfaz que
# DashboardQueryServiceORM y solo calcula si en Redis no está la versión actual. El use case no sabe que hay caché;
# lo decide container.py al montarlo.
import time

from django.core.cache import cache

from finanzas.domain.read_models.dashboard import Dashboard
from finanzas.domain.repositories.i_dashboard_query_service import IDashboardQueryService
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery

DURACION = 60 * 60  # 1 h: de todos modos se invalida en cuanto cambia algo
FORMATO = 2  # sube si cambia la FORMA del read model: lo que haya en la caché con la forma vieja deja de leerse


def _clave_version(hogar_id: int) -> str:
    return f"dashboard:version:{hogar_id}"


def _inicial() -> int:
    # Empieza en "ahora" (ms), no en 1: si Redis expulsa la clave por falta de memoria, la versión nueva
    # nunca coincide con una antigua cuyos datos sigan en la caché.
    return time.time_ns() // 1_000_000


def version(hogar_id: int) -> int:
    clave = _clave_version(hogar_id)
    cache.add(clave, _inicial(), timeout=None)  # no caduca: es solo un contador
    return cache.get(clave) or _inicial()


def invalidar(hogar_id: int) -> None:
    """O(1): no hay que buscar ni borrar claves; las de versiones anteriores caducan solas."""
    clave = _clave_version(hogar_id)
    cache.add(clave, _inicial(), timeout=None)
    cache.incr(clave)  # atómico en Redis


class DashboardQueryServiceCache(IDashboardQueryService):
    def __init__(self, calculo: IDashboardQueryService):
        self.calculo = calculo

    def resumen(self, query: DashboardQuery) -> Dashboard:
        clave = f"dashboard:{query.hogar_id}:v{version(query.hogar_id)}:{query.mes}:f{FORMATO}"
        return cache.get_or_set(clave, lambda: self.calculo.resumen(query), DURACION)
```

- **Patrón *decorator***: `DashboardQueryServiceCache(DashboardQueryServiceORM())` cumple `IDashboardQueryService` y solo calcula si en Redis no está la versión actual. El contenedor los encadena; el *use case* no sabe que hay *cache*.
- **`FORMATO` en la clave**. La *cache* guarda el objeto con `pickle`, que apunta a la clase por su ruta (`finanzas.domain.read_models.dashboard.Dashboard`). Si mañana el *read model* gana un campo, lo que hubiera en Redis con la forma vieja se leería sin ese campo; subir `FORMATO` lo deja inalcanzable (y caduca solo). Y entra también en el ETag de la *view*, como en el módulo 77: si no, el navegador seguiría recibiendo `304` con el cuerpo de la forma vieja. La clave (`…:2026-10:f2`) tampoco choca con las del módulo 77, que guardaban `dict`.
- **`version()` e `invalidar()`** siguen siendo funciones del módulo: las usan la *view* (para el ETag), el publicador y los *receivers*. El **ETag** no cambia: `"dashboard-{hogar}-v{versión}-{AAAA-MM}"` (`str(Mes)` es `"2026-10"`), así que los navegadores que ya lo tenían siguen recibiendo 304.

### 8.6 Los comercios: funciones para los demás, un *adapter* para el núcleo

```diff
--- backend/finanzas/services/comercios.py   (módulo 85)
+++ backend/finanzas/infrastructure/database/services/reconocimiento_comercios.py   (módulo 87)
@@ -1,8 +1,15 @@
+# finanzas/infrastructure/database/services/reconocimiento_comercios.py — reconocer comercios con pg_trgm
+# (módulos 70, 72, 74 y 87)
+#
+# Funciones de base de datos que usan tickets e importaciones tal cual (hasta el módulo 88); los use cases de
+# finanzas no las llaman: usan el port IReconocedorComercios (reconocedor_comercios_orm.py).
 from django.contrib.postgres.search import TrigramSimilarity
 from django.db import IntegrityError, transaction
 from django.db.models import Count
 
-from .models import Categoria, Comercio, Movimiento
-from .normalizacion import normalizar
+from core.domain.services.normalizacion import normalizar
+from finanzas.infrastructure.database.models.categoria_model import Categoria
+from finanzas.infrastructure.database.models.comercio_model import Comercio
+from finanzas.infrastructure.database.models.movimiento_model import Movimiento
 
 SIMILITUD_MINIMA = 0.4
```

```python
# finanzas/infrastructure/database/services/reconocedor_comercios_orm.py — el port IReconocedorComercios
# (módulos 74 y 87)
from finanzas.application.ports.i_reconocedor_comercios import IReconocedorComercios
from finanzas.infrastructure.database.services.reconocimiento_comercios import reconocer_comercio


class ReconocedorComerciosORM(IReconocedorComercios):
    """El use case solo quiere un id; cómo se encuentra (trigram, índice GIN) es cosa de la infraestructura."""

    def reconocer(self, hogar_id: int, texto: str) -> int | None:
        comercio = reconocer_comercio(hogar_id, texto)
        return comercio.pk if comercio else None
```

`ReconocedorComerciosORM` implementa `IReconocedorComercios`: el *use case* solo quiere un id. Tickets e importaciones siguen usando las funciones (devuelven el modelo `Comercio`, que es lo que su código espera) hasta el 88. Van en `database/services/` porque son *adapters* de base de datos que no son repositorios.

---

## 9. Eventos, *receivers* y *tasks*

Antes del código, el mapa. Un cambio en los movimientos llega por tres caminos, y para cada uno hay **un solo** responsable de la fila del *outbox* y de `movimientos_cambiados` (si no, saldrían dos veces, o ninguna):

| Quién escribe | Fila del *outbox* (Kafka) | `movimientos_cambiados` | *Receivers* de `post_save`/`post_delete` |
|---|---|---|---|
| Un *use case* de finanzas | `PublicadorEventosDjango`, dentro de la transacción (§9.2) | `PublicadorEventosDjango`, en `on_commit` | Se saltan: la instancia viene marcada (`lo_publica_un_caso_de_uso`) |
| El ORM sin *use case*, fila a fila (tickets, importaciones, el admin, los borrados en cascada) | `eventos/receptores.py` | La red de seguridad de `finanzas/infrastructure/signals/receivers.py`, en `on_commit` (§9.3) | Publican ellos |
| El `SET_NULL` de los movimientos al borrar una categoría (con *use case* o sin él) | `eventos/receptores.py` (`pre_delete` y `post_delete` de la categoría) | `antes_de_borrar_categoria` y `al_borrar_categoria` (§9.3) | No miran la marca: el `UPDATE` lo hace la base de datos y ningún *use case* lo publica |

Los cambios en bloque sin *use case* (un `QuerySet.update()`, como el `recategorizar` del *backoffice*, §1.4) no emiten *signals*: llaman a mano a `registro.movimientos_cambiados()` y envían `movimientos_cambiados` ellos mismos.

Y lo que pasa después del *commit*, venga de donde venga: `movimientos_cambiados` → `invalidar_dashboard` (sube la versión de la *cache*, módulo 77), el aviso por WebSocket (`notificaciones/receivers.py`, módulo 76) y `revisar_presupuestos` → `agrupar` (10 s) → la *task* `comprobar_presupuestos_tarea` → `ComprobarPresupuestosUseCase` → `PresupuestoSuperadoEvent` → *signal* `presupuesto_superado` → la notificación (módulo 76).

### 9.1 Las *signals* de finanzas

```python
# finanzas/infrastructure/signals/finanzas_signals.py — los avisos internos de finanzas para el resto del monolito
# (módulos 15 y 87)
#
# Solo las definiciones. Las envía el publicador (messaging/publicador_eventos_django.py) cuando se confirma la
# transacción, y las escuchan finanzas (signals/receivers.py), notificaciones, importaciones y el backoffice.
from django.dispatch import Signal

# Argumentos: hogar_id, meses (set de date, día 1). Lo escuchan el dashboard (77), las alertas (76) y el WebSocket.
# Se envía con send_robust() y en on_commit: el movimiento ya está guardado, así que un receiver que falla (Redis o
# RabbitMQ caídos) no puede convertir la respuesta en un 500 (el usuario reintentaría y lo duplicaría) ni dejar sin
# ejecutar a los demás, como haría send(). Django registra el error de cada receiver que falla (send_robust lo loguea).
movimientos_cambiados = Signal()

# Argumentos: presupuesto (el modelo de Django, con `gastado` y su categoría). Lo escuchan las notificaciones (76).
presupuesto_superado = Signal()

# Argumentos: hogar_id. Una categoría creada, cambiada o borrada (módulo 76): el WebSocket avisa a los demás
# miembros para que sus pantallas no sigan con la lista de antes hasta el staleTime. send_robust, en on_commit
categorias_cambiadas = Signal()
```

Hasta el módulo 85, `movimientos_cambiados` vivía en `finanzas/signals.py` y `presupuesto_superado` en `services/presupuestos.py`. Ahora, juntas: son el **contrato** de finanzas con el resto del monolito (notificaciones, importaciones, *backoffice*).

### 9.2 El publicador: de eventos de dominio a lo que significan aquí

```python
# finanzas/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos con Django
# (módulos 76, 77, 85 y 87)
#
# Traduce cada evento de dominio a lo que significa en ESTE sistema:
#   - un evento en el outbox (EventoPendiente), en la misma transacción que el cambio → Kafka (módulo 85);
#   - un aviso interno (finanzas_signals.py) cuando la transacción se confirme → dashboard, presupuestos y WebSocket.
from django.db import transaction

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from eventos import registro
from finanzas.domain.events.categorias_cambiadas_event import CategoriasCambiadasEvent
from finanzas.domain.events.movimiento_eliminado_event import MovimientoEliminadoEvent
from finanzas.domain.events.movimiento_modificado_event import MovimientoModificadoEvent
from finanzas.domain.events.movimiento_registrado_event import MovimientoRegistradoEvent
from finanzas.domain.events.movimientos_recategorizados_event import MovimientosRecategorizadosEvent
from finanzas.domain.events.presupuesto_superado_event import PresupuestoSuperadoEvent
from finanzas.domain.events.presupuestos_cambiados_event import PresupuestosCambiadosEvent
from finanzas.infrastructure.cache import dashboard_cache
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel
from finanzas.infrastructure.signals import finanzas_signals


def _al_confirmar_movimientos_cambiados(sender, hogar_id: int, meses) -> None:
    fechas = {mes.inicio for mes in meses}  # los receptores esperan date (día 1), como siempre
    transaction.on_commit(
        lambda: finanzas_signals.movimientos_cambiados.send_robust(sender=sender, hogar_id=hogar_id, meses=fechas)
    )


def _avisar_presupuesto_superado(presupuesto_id: int, gastado) -> None:
    presupuesto = PresupuestoModel.objects.select_related("categoria", "hogar").filter(pk=presupuesto_id).first()
    if presupuesto is None:  # lo han borrado entre el commit y este aviso: no hay a quién avisar
        return
    presupuesto.gastado = gastado.cantidad
    # send_robust, como los demás avisos en on_commit (módulo 76): la alerta ya está marcada y confirmada, así que
    # un receiver que lanzara no la deshace; solo haría fallar la tarea (cuyo reintento ya no avisa) y dejaría sin
    # aviso a los demás receivers. Django registra el error de cada uno
    finanzas_signals.presupuesto_superado.send_robust(sender=PresupuestoModel, presupuesto=presupuesto)


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case MovimientoRegistradoEvent(movimiento=m):
                    registro.movimiento_guardado(m, creado=True)
                    _al_confirmar_movimientos_cambiados(MovimientoModel, m.hogar_id, {m.mes})
                case MovimientoModificadoEvent(movimiento=m, meses=meses):
                    registro.movimiento_guardado(m, creado=False)
                    _al_confirmar_movimientos_cambiados(MovimientoModel, m.hogar_id, meses)
                case MovimientoEliminadoEvent(movimiento_id=pk, hogar_id=hogar_id, mes=mes):
                    registro.movimiento_borrado(pk)
                    _al_confirmar_movimientos_cambiados(MovimientoModel, hogar_id, {mes})
                case MovimientosRecategorizadosEvent(hogar_id=hogar_id, ids=ids, meses=meses):
                    registro.movimientos_cambiados(ids)  # lee su estado ya actualizado, en esta transacción
                    _al_confirmar_movimientos_cambiados(MovimientoModel, hogar_id, meses)
                case CategoriasCambiadasEvent(hogar_id=hogar_id):
                    transaction.on_commit(lambda hogar_id=hogar_id: dashboard_cache.invalidar(hogar_id))
                    transaction.on_commit(
                        lambda hogar_id=hogar_id: finanzas_signals.categorias_cambiadas.send_robust(
                            sender=CategoriasCambiadasEvent, hogar_id=hogar_id
                        )
                    )
                case PresupuestosCambiadosEvent(hogar_id=hogar_id, meses=meses):
                    _al_confirmar_movimientos_cambiados(PresupuestoModel, hogar_id, meses)  # comprobar esos meses
                case PresupuestoSuperadoEvent(presupuesto_id=pk, gastado=gastado):
                    transaction.on_commit(lambda pk=pk, gastado=gastado: _avisar_presupuesto_superado(pk, gastado))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")  # mejor que perderlo en silencio
```

- **`match`** sobre el tipo del evento (*structural pattern matching*): un `case` por evento, con sus campos extraídos. Un evento sin traducción lanza `TypeError`: si alguien añade `MovimientoArchivadoEvent` y olvida el publicador, el primer test con BD que pase por ese *use case* lo descubre, en lugar de perder el evento en silencio.
- **El *outbox* se escribe ya** (dentro de la transacción del *use case*: todo o nada, módulo 85). **Los avisos internos, `on_commit`**: el *dashboard* no se invalida por un cambio que luego se deshace.
- **`lambda hogar_id=hogar_id: …`**: el valor por defecto congela el valor de esa vuelta del bucle. Con `lambda: dashboard_cache.invalidar(hogar_id)` en un bucle, todas las *lambdas* usarían el último `hogar_id` (*late binding* de los *closures*).
- `PresupuestoSuperadoEvent` carga el modelo de Django con su categoría y su hogar al confirmar: el *receiver* de notificaciones (módulo 76) espera eso, y no cambia.
- **`presupuesto_superado`, con `send_robust()`**. En el módulo 76 se envía con `send()` porque va **dentro** de la transacción que marca la alerta: un *receiver* que falla la deshace y el reintento de la tarea vuelve a avisar. Aquí se envía en `on_commit`, con la marca ya confirmada: un fallo ya no se deshace ni se reintenta (el reintento ve la alerta marcada y no avisa), así que solo dejaría sin aviso a los demás *receivers*. Es la otra mitad de la regla del 76: si avisa de algo que ya ha pasado, `send_robust()`.

### 9.3 Los *receivers*

```python
# finanzas/infrastructure/signals/receivers.py — adapters de entrada que reaccionan a signals (módulos 15, 76, 77 y 87)
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

from core.agrupar import agrupar
from core.infrastructure.signals.red_de_seguridad import lo_publica_un_caso_de_uso
from finanzas.application.crear_categorias_por_defecto_use_case.dtos.crear_categorias_por_defecto_input_dto import (
    CrearCategoriasPorDefectoInputDTO,
)
from finanzas.infrastructure import container
from finanzas.infrastructure.cache import dashboard_cache
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel
from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
from finanzas.infrastructure.tasks.comprobar_presupuestos_task import comprobar_presupuestos_tarea
from hogares.signals import hogar_creado


@receiver(hogar_creado, dispatch_uid="finanzas_categorias_por_defecto")
def al_crear_hogar(sender, hogar, **kwargs):
    container.crear_categorias_por_defecto().ejecutar(CrearCategoriasPorDefectoInputDTO(hogar.pk))


@receiver(movimientos_cambiados, dispatch_uid="finanzas_comprobar_presupuestos")
def revisar_presupuestos(sender, hogar_id, meses, **kwargs):
    for mes in meses:
        agrupar(f"presupuestos:{hogar_id}:{mes:%Y-%m}", 10, comprobar_presupuestos_tarea, hogar_id, [mes.isoformat()])


@receiver(movimientos_cambiados, dispatch_uid="finanzas_invalidar_dashboard")
def invalidar_dashboard(sender, hogar_id, **kwargs):
    dashboard_cache.invalidar(hogar_id)  # O(1): sube la versión del hogar (módulo 77)


# Borrar una categoría deja sus movimientos sin categoría (on_delete=SET_NULL) con un UPDATE en bloque, sin
# post_save: pre_delete apunta sus meses (después del UPDATE ya no se sabe qué movimientos eran suyos) y
# post_delete avisa. Las subcategorías, borradas en cascada, pasan también por aquí. No es la red de seguridad
# de abajo: el SET_NULL lo hace la base de datos también cuando borra un use case (EliminarCategoriaUseCase), igual
# que los eventos de Kafka de esos movimientos (eventos/receptores.py).
@receiver(pre_delete, sender=CategoriaModel, dispatch_uid="finanzas_categoria_va_a_borrarse")
def antes_de_borrar_categoria(sender, instance, **kwargs):
    instance._meses_afectados = set(instance.movimientos.dates("fecha", "month"))


@receiver(post_delete, sender=CategoriaModel, dispatch_uid="finanzas_categoria_borrada")
def al_borrar_categoria(sender, instance, **kwargs):
    if meses := getattr(instance, "_meses_afectados", None):
        hogar_id = instance.hogar_id
        transaction.on_commit(
            lambda: movimientos_cambiados.send_robust(sender=CategoriaModel, hogar_id=hogar_id, meses=meses)
        )


# ── Red de seguridad hasta el módulo 88 ──
# Tickets, importaciones, el backoffice, el admin y los borrados en cascada aún guardan con el ORM, sin use
# case. Para ellos, los mismos avisos de siempre. Lo que guarda un use case viene marcado y se salta: sus
# avisos ya los ha publicado él (core/infrastructure/signals/red_de_seguridad.py).
@receiver([post_save, post_delete], sender=MovimientoModel, dispatch_uid="finanzas_movimiento_cambiado")
def al_cambiar_movimiento(sender, instance, **kwargs):
    if lo_publica_un_caso_de_uso(instance):
        return
    hogar_id, meses = instance.hogar_id, instance.meses_afectados()  # el mes de antes y el de ahora (módulo 76)
    instance._fecha_cargada = instance.fecha  # el siguiente save() de esta misma instancia parte de aquí
    transaction.on_commit(
        lambda: movimientos_cambiados.send_robust(sender=MovimientoModel, hogar_id=hogar_id, meses=meses)
    )


@receiver([post_save, post_delete], sender=PresupuestoModel, dispatch_uid="finanzas_presupuesto_cambiado")
def al_cambiar_presupuesto(sender, instance, **kwargs):
    if lo_publica_un_caso_de_uso(instance):
        return
    hogar_id, meses = instance.hogar_id, {instance.mes}
    transaction.on_commit(
        lambda: movimientos_cambiados.send_robust(sender=PresupuestoModel, hogar_id=hogar_id, meses=meses)
    )


@receiver([post_save, post_delete], sender=CategoriaModel, dispatch_uid="finanzas_categoria_cambiada")
def al_cambiar_categoria(sender, instance, **kwargs):
    if lo_publica_un_caso_de_uso(instance):
        return
    hogar_id = instance.hogar_id  # nombre, color o jerarquía cambian el dashboard
    transaction.on_commit(lambda: dashboard_cache.invalidar(hogar_id))
```

Arriba, los que son ***adapters* de entrada de verdad**: `hogar_creado` → `CrearCategoriasPorDefectoUseCase`, y las reacciones a `movimientos_cambiados`. En medio, los avisos del borrado de una categoría (módulo 76): el `SET_NULL` de sus movimientos lo hace la base de datos también cuando borra `EliminarCategoriaUseCase`, así que estos dos *receivers* no miran la marca: se ejecutan siempre. Abajo, la **red de seguridad** de §3.8: los mismos avisos de siempre para quien guarda sin *use case* (con los dos meses de `meses_afectados()`), saltando lo que viene marcado. Todos envían con `send_robust()` dentro de `on_commit`, la regla del módulo 76 para avisar de algo que ya ha pasado: el cambio está confirmado, y un *receiver* que falla (Redis caído) no debe dejar sin aviso a los demás.

`eventos` hace lo mismo con el *outbox*, y `registro.py` acepta BOs además de modelos:

```diff
diff --git a/backend/eventos/receptores.py b/backend/eventos/receptores.py
--- a/backend/eventos/receptores.py
+++ b/backend/eventos/receptores.py
@@ -4,4 +4,8 @@ post_save y post_delete se ejecutan DENTRO de la operación que los dispara, as
 misma transacción que el cambio… siempre que haya una transacción (ver registro._exigir_transaccion).
 Los cambios en bloque no emiten señales: esos llaman a registro.movimientos_cambiados() a mano.
+
+Módulo 87: los use cases de finanzas publican sus eventos ellos mismos
+(finanzas/infrastructure/messaging/publicador_eventos_django.py) y sus instancias vienen marcadas; estos receivers
+quedan para quien aún guarda sin use case (hasta el módulo 88).
 """
 
@@ -9,4 +13,5 @@ from django.db.models.signals import post_delete, post_save, pre_delete
 from django.dispatch import receiver
 
+from core.infrastructure.signals.red_de_seguridad import lo_publica_un_caso_de_uso
 from finanzas.models import Categoria, Movimiento
 from hogares.models import Membresia
@@ -17,5 +22,5 @@ from . import registro
 @receiver(post_save, sender=Movimiento, dispatch_uid="eventos_movimiento_guardado")
 def al_guardar_movimiento(sender, instance, created, raw=False, **kwargs):
-    if raw:  # loaddata: no es un cambio de la aplicación
+    if raw or lo_publica_un_caso_de_uso(instance):  # loaddata, o ya lo ha publicado el use case
         return
     registro.movimiento_guardado(instance, creado=created)
@@ -25,5 +30,6 @@ def al_guardar_movimiento(sender, instance, created, raw=False, **kwargs):
 def al_borrar_movimiento(sender, instance, **kwargs):
     # También al borrar un hogar o una cuenta: el borrado en cascada emite post_delete por cada movimiento
-    registro.movimiento_borrado(instance.pk)
+    if not lo_publica_un_caso_de_uso(instance):
+        registro.movimiento_borrado(instance.pk)
 
 
diff --git a/backend/eventos/registro.py b/backend/eventos/registro.py
--- a/backend/eventos/registro.py
+++ b/backend/eventos/registro.py
@@ -11,5 +11,4 @@ reconstruir cualquier proyección desde cero.
 import logging
 from collections.abc import Iterable
-from decimal import Decimal
 
 from django.conf import settings
@@ -62,14 +61,17 @@ def _evento(topic: str, clave: str, tipo: str, valor: dict | None, traceparent:
 # ── Movimientos ──
 def datos_movimiento(m) -> dict:
-    """Lo que viaja de un movimiento: lo justo para las estadísticas. Ni concepto ni notas (privacidad)."""
+    """Lo que viaja de un movimiento: lo justo para las estadísticas. Ni concepto ni notas (privacidad).
+
+    `m` puede ser el modelo de Django o la entidad del dominio (módulo 87): los dos tienen estos atributos.
+    """
     return {
-        "id": m.pk,
+        "id": m.id,
         "hogar_id": m.hogar_id,
         "cuenta_id": m.cuenta_id,
         "fecha": str(m.fecha),  # date o "2026-10-21"
-        "importe": str(Decimal(m.importe)),  # como texto: un float perdería céntimos
+        "importe": str(m.importe),  # Decimal o Dinero, como texto ("-12.50"): un float perdería céntimos
         "categoria_id": m.categoria_id,
         "comercio_id": m.comercio_id,
-        "origen": m.origen,
+        "origen": str(m.origen),
         "revisado": m.revisado,
     }
@@ -79,3 +81,3 @@ def movimiento_guardado(m, *, creado: bool) -> None:
     tipo = "movimiento.creado" if creado else "movimiento.actualizado"
     _exigir_transaccion(tipo)
-    _evento(MOVIMIENTOS, str(m.pk), tipo, datos_movimiento(m), _traceparent()).save()
+    _evento(MOVIMIENTOS, str(m.id), tipo, datos_movimiento(m), _traceparent()).save()
```

`datos_movimiento` usa `m.id` (los modelos de Django también lo tienen) y `str(m.importe)` (un `Decimal` o un `Dinero`, los dos dan `"-12.50"`): el mensaje que llega a Kafka es **byte a byte el mismo** (lo comprueba `test_crear_por_api_deja_el_estado_completo_sin_datos_personales`, del módulo 85, sin tocarlo).

### 9.4 La *task* de Celery y su nombre

```python
# finanzas/infrastructure/tasks/comprobar_presupuestos_task.py — adapter de entrada de Celery (módulos 26, 76 y 87)
from celery import shared_task

from core.domain.vo.mes import Mes
from finanzas.application.comprobar_presupuestos_use_case.dtos.comprobar_presupuestos_input_dto import (
    ComprobarPresupuestosInputDTO,
)
from finanzas.infrastructure import container


# name= explícito: el nombre de una tarea sale de su módulo, y este módulo no es <app>/tasks.py. Sin él, los
# mensajes que ya estuvieran en la cola de RabbitMQ al desplegar llegarían a un worker que no conoce
# "finanzas.tasks.comprobar_presupuestos_tarea" (Received unregistered task) y se perderían.
@shared_task(name="finanzas.tasks.comprobar_presupuestos_tarea", acks_late=True, ignore_result=True)
def comprobar_presupuestos_tarea(hogar_id: int, meses: list[str]) -> None:
    entrada = ComprobarPresupuestosInputDTO(hogar_id, tuple(Mes.desde_texto(m) for m in meses))  # "2026-10-01"
    container.comprobar_presupuestos().ejecutar(entrada)
```

> 🔎 **Mover una *task* de módulo le cambia el nombre.** Celery nombra cada *task* con `módulo.función`, y el nombre es lo que viaja en el mensaje de RabbitMQ. Comprobado en el proyecto:
>
> ```text
> sin name=: finanzas.infrastructure.tasks.comprobar_presupuestos_task.comprobar_presupuestos_tarea
> con name=: finanzas.tasks.comprobar_presupuestos_tarea
> registrada: True
> ```
>
> Sin `name=`, los mensajes que estuvieran en la cola al desplegar (y los que encole una web vieja mientras los *workers* nuevos arrancan) llegarían a *workers* que no conocen `finanzas.tasks.comprobar_presupuestos_tarea`: `Received unregistered task` y el mensaje se descarta. Un test lo fija (`test_la_tarea_conserva_su_nombre`).

`ComprobarPresupuestosInputDTO` no lleva `actor`, y tampoco el `CrearCategoriasPorDefectoInputDTO` del *receiver* `al_crear_hogar` (§9.3): esas dos operaciones no las pide un usuario, las dispara el sistema, y sus *use cases* no tienen rol que exigir. `Actor.sistema()` (§5.3) es para una *task* que llama a un *use case* que **sí** exige rol: en el 88, la que procesa un ticket registra el gasto con él.

### 9.5 `apps.py`: conectar lo que Django y Celery no descubren solos

```python
# backend/finanzas/apps.py
from django.apps import AppConfig


class FinanzasConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "finanzas"

    def ready(self):
        # Los adapters de entrada que Django y Celery no descubren solos (módulo 87): los receivers (se conectan
        # al importarse) y las tareas (Celery solo busca <app>.tasks y las nuestras están en infrastructure/tasks/)
        from .infrastructure.signals import receivers  # noqa: F401
        from .infrastructure.tasks import comprobar_presupuestos_task  # noqa: F401
```

`autodiscover_tasks()` de Celery solo importa `<app>.tasks`, y las nuestras están en `infrastructure/tasks/`. Importarlas en `ready()` las registra en todos los procesos (web, *workers*, Beat). Alternativa: dejar un `finanzas/tasks.py` que las reexporte, como `models.py`; se prefiere un sitio explícito para los *adapters* de entrada.

---

## 10. El *composition root*

```python
# finanzas/infrastructure/container.py — composition root de finanzas (módulo 87)
#
# El ÚNICO sitio que sabe qué implementación va detrás de cada interfaz. Las views, las tareas, los receivers y los
# comandos piden aquí su use case ya montado; nadie más escribe `RegistrarMovimientoUseCase(MovimientoCommand…)`.
# Una función por use case: es el papel de una factory, pero aquí, en infraestructura, y no en application
# (una factory en application tendría que importar los adapters y rompería la regla de dependencias).
# Funciones y no un framework de DI: montar un use case cuesta microsegundos (los adapters no guardan estado) y se
# lee de un vistazo. En un test con base de datos, una pieza se cambia con monkeypatch (ejercicio 3).
from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.auditoria_django import AuditoriaDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from finanzas.application.comprobar_presupuestos_use_case.comprobar_presupuestos_use_case import (
    ComprobarPresupuestosUseCase,
)
from finanzas.application.comprobar_presupuestos_use_case.i_comprobar_presupuestos_use_case import (
    IComprobarPresupuestosUseCase,
)
from finanzas.application.crear_categoria_use_case.crear_categoria_use_case import CrearCategoriaUseCase
from finanzas.application.crear_categoria_use_case.i_crear_categoria_use_case import ICrearCategoriaUseCase
from finanzas.application.crear_categorias_por_defecto_use_case.crear_categorias_por_defecto_use_case import (
    CrearCategoriasPorDefectoUseCase,
)
from finanzas.application.crear_categorias_por_defecto_use_case.i_crear_categorias_por_defecto_use_case import (
    ICrearCategoriasPorDefectoUseCase,
)
from finanzas.application.crear_presupuesto_use_case.crear_presupuesto_use_case import CrearPresupuestoUseCase
from finanzas.application.crear_presupuesto_use_case.i_crear_presupuesto_use_case import ICrearPresupuestoUseCase
from finanzas.application.eliminar_categoria_use_case.eliminar_categoria_use_case import EliminarCategoriaUseCase
from finanzas.application.eliminar_categoria_use_case.i_eliminar_categoria_use_case import IEliminarCategoriaUseCase
from finanzas.application.eliminar_movimiento_use_case.eliminar_movimiento_use_case import EliminarMovimientoUseCase
from finanzas.application.eliminar_movimiento_use_case.i_eliminar_movimiento_use_case import (
    IEliminarMovimientoUseCase,
)
from finanzas.application.eliminar_presupuesto_use_case.eliminar_presupuesto_use_case import (
    EliminarPresupuestoUseCase,
)
from finanzas.application.eliminar_presupuesto_use_case.i_eliminar_presupuesto_use_case import (
    IEliminarPresupuestoUseCase,
)
from finanzas.application.exportar_movimientos_use_case.exportar_movimientos_use_case import ExportarMovimientosUseCase
from finanzas.application.exportar_movimientos_use_case.i_exportar_movimientos_use_case import (
    IExportarMovimientosUseCase,
)
from finanzas.application.listar_categorias_use_case.i_listar_categorias_use_case import IListarCategoriasUseCase
from finanzas.application.listar_categorias_use_case.listar_categorias_use_case import ListarCategoriasUseCase
from finanzas.application.listar_cuentas_use_case.i_listar_cuentas_use_case import IListarCuentasUseCase
from finanzas.application.listar_cuentas_use_case.listar_cuentas_use_case import ListarCuentasUseCase
from finanzas.application.listar_movimientos_use_case.i_listar_movimientos_use_case import IListarMovimientosUseCase
from finanzas.application.listar_movimientos_use_case.listar_movimientos_use_case import ListarMovimientosUseCase
from finanzas.application.listar_presupuestos_use_case.i_listar_presupuestos_use_case import IListarPresupuestosUseCase
from finanzas.application.listar_presupuestos_use_case.listar_presupuestos_use_case import ListarPresupuestosUseCase
from finanzas.application.modificar_categoria_use_case.i_modificar_categoria_use_case import (
    IModificarCategoriaUseCase,
)
from finanzas.application.modificar_categoria_use_case.modificar_categoria_use_case import ModificarCategoriaUseCase
from finanzas.application.modificar_movimiento_use_case.i_modificar_movimiento_use_case import (
    IModificarMovimientoUseCase,
)
from finanzas.application.modificar_movimiento_use_case.modificar_movimiento_use_case import (
    ModificarMovimientoUseCase,
)
from finanzas.application.modificar_presupuesto_use_case.i_modificar_presupuesto_use_case import (
    IModificarPresupuestoUseCase,
)
from finanzas.application.modificar_presupuesto_use_case.modificar_presupuesto_use_case import (
    ModificarPresupuestoUseCase,
)
from finanzas.application.obtener_categoria_use_case.i_obtener_categoria_use_case import IObtenerCategoriaUseCase
from finanzas.application.obtener_categoria_use_case.obtener_categoria_use_case import ObtenerCategoriaUseCase
from finanzas.application.obtener_cuenta_use_case.i_obtener_cuenta_use_case import IObtenerCuentaUseCase
from finanzas.application.obtener_cuenta_use_case.obtener_cuenta_use_case import ObtenerCuentaUseCase
from finanzas.application.obtener_dashboard_use_case.i_obtener_dashboard_use_case import IObtenerDashboardUseCase
from finanzas.application.obtener_dashboard_use_case.obtener_dashboard_use_case import ObtenerDashboardUseCase
from finanzas.application.obtener_movimiento_use_case.i_obtener_movimiento_use_case import IObtenerMovimientoUseCase
from finanzas.application.obtener_movimiento_use_case.obtener_movimiento_use_case import ObtenerMovimientoUseCase
from finanzas.application.obtener_presupuesto_use_case.i_obtener_presupuesto_use_case import IObtenerPresupuestoUseCase
from finanzas.application.obtener_presupuesto_use_case.obtener_presupuesto_use_case import ObtenerPresupuestoUseCase
from finanzas.application.recategorizar_movimientos_use_case.i_recategorizar_movimientos_use_case import (
    IRecategorizarMovimientosUseCase,
)
from finanzas.application.recategorizar_movimientos_use_case.recategorizar_movimientos_use_case import (
    RecategorizarMovimientosUseCase,
)
from finanzas.application.registrar_movimiento_use_case.i_registrar_movimiento_use_case import (
    IRegistrarMovimientoUseCase,
)
from finanzas.application.registrar_movimiento_use_case.registrar_movimiento_use_case import (
    RegistrarMovimientoUseCase,
)
from finanzas.application.reordenar_categorias_use_case.i_reordenar_categorias_use_case import (
    IReordenarCategoriasUseCase,
)
from finanzas.application.reordenar_categorias_use_case.reordenar_categorias_use_case import (
    ReordenarCategoriasUseCase,
)
from finanzas.infrastructure.cache.dashboard_cache import DashboardQueryServiceCache
from finanzas.infrastructure.database.repositories.categoria_command_repository_orm import (
    CategoriaCommandRepositoryORM,
)
from finanzas.infrastructure.database.repositories.categoria_query_service_orm import CategoriaQueryServiceORM
from finanzas.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM
from finanzas.infrastructure.database.repositories.cuenta_query_service_orm import CuentaQueryServiceORM
from finanzas.infrastructure.database.repositories.dashboard_query_service_orm import DashboardQueryServiceORM
from finanzas.infrastructure.database.repositories.movimiento_command_repository_orm import (
    MovimientoCommandRepositoryORM,
)
from finanzas.infrastructure.database.repositories.movimiento_query_service_orm import MovimientoQueryServiceORM
from finanzas.infrastructure.database.repositories.presupuesto_command_repository_orm import (
    PresupuestoCommandRepositoryORM,
)
from finanzas.infrastructure.database.repositories.presupuesto_query_service_orm import PresupuestoQueryServiceORM
from finanzas.infrastructure.database.services.reconocedor_comercios_orm import ReconocedorComerciosORM
from finanzas.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango


def _transaccion_y_eventos() -> dict:
    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango()}


# ── Movimientos ──
def registrar_movimiento() -> IRegistrarMovimientoUseCase:
    return RegistrarMovimientoUseCase(
        movimientos=MovimientoCommandRepositoryORM(),
        cuentas=CuentaCommandRepositoryORM(),
        categorias=CategoriaCommandRepositoryORM(),
        comercios=ReconocedorComerciosORM(),
        auditoria=AuditoriaDjango(),
        reloj=RelojDjango(),
        **_transaccion_y_eventos(),
    )


def modificar_movimiento() -> IModificarMovimientoUseCase:
    return ModificarMovimientoUseCase(
        movimientos=MovimientoCommandRepositoryORM(),
        cuentas=CuentaCommandRepositoryORM(),
        categorias=CategoriaCommandRepositoryORM(),
        auditoria=AuditoriaDjango(),
        reloj=RelojDjango(),
        **_transaccion_y_eventos(),
    )


def eliminar_movimiento() -> IEliminarMovimientoUseCase:
    return EliminarMovimientoUseCase(
        movimientos=MovimientoCommandRepositoryORM(), auditoria=AuditoriaDjango(), **_transaccion_y_eventos()
    )


def recategorizar_movimientos() -> IRecategorizarMovimientosUseCase:
    return RecategorizarMovimientosUseCase(
        movimientos=MovimientoCommandRepositoryORM(),
        categorias=CategoriaCommandRepositoryORM(),
        auditoria=AuditoriaDjango(),
        **_transaccion_y_eventos(),
    )


# ── Categorías ──
def crear_categoria() -> ICrearCategoriaUseCase:
    return CrearCategoriaUseCase(categorias=CategoriaCommandRepositoryORM(), **_transaccion_y_eventos())


def modificar_categoria() -> IModificarCategoriaUseCase:
    return ModificarCategoriaUseCase(categorias=CategoriaCommandRepositoryORM(), **_transaccion_y_eventos())


def eliminar_categoria() -> IEliminarCategoriaUseCase:
    return EliminarCategoriaUseCase(
        categorias=CategoriaCommandRepositoryORM(), auditoria=AuditoriaDjango(), **_transaccion_y_eventos()
    )


def reordenar_categorias() -> IReordenarCategoriasUseCase:
    return ReordenarCategoriasUseCase(categorias=CategoriaCommandRepositoryORM(), **_transaccion_y_eventos())


def crear_categorias_por_defecto() -> ICrearCategoriasPorDefectoUseCase:
    return CrearCategoriasPorDefectoUseCase(categorias=CategoriaCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())


# ── Presupuestos ──
def crear_presupuesto() -> ICrearPresupuestoUseCase:
    return CrearPresupuestoUseCase(
        presupuestos=PresupuestoCommandRepositoryORM(),
        categorias=CategoriaCommandRepositoryORM(),
        **_transaccion_y_eventos(),
    )


def modificar_presupuesto() -> IModificarPresupuestoUseCase:
    return ModificarPresupuestoUseCase(
        presupuestos=PresupuestoCommandRepositoryORM(),
        categorias=CategoriaCommandRepositoryORM(),
        **_transaccion_y_eventos(),
    )


def eliminar_presupuesto() -> IEliminarPresupuestoUseCase:
    return EliminarPresupuestoUseCase(presupuestos=PresupuestoCommandRepositoryORM(), **_transaccion_y_eventos())


def comprobar_presupuestos() -> IComprobarPresupuestosUseCase:
    return ComprobarPresupuestosUseCase(presupuestos=PresupuestoCommandRepositoryORM(), **_transaccion_y_eventos())


# ── Lectura: un use case de consulta por listado y por detalle, cada uno con su query service ──
def listar_movimientos() -> IListarMovimientosUseCase:
    return ListarMovimientosUseCase(movimientos=MovimientoQueryServiceORM())


def obtener_movimiento() -> IObtenerMovimientoUseCase:
    return ObtenerMovimientoUseCase(movimientos=MovimientoQueryServiceORM())


def exportar_movimientos() -> IExportarMovimientosUseCase:
    return ExportarMovimientosUseCase(movimientos=MovimientoQueryServiceORM())


def listar_categorias() -> IListarCategoriasUseCase:
    return ListarCategoriasUseCase(categorias=CategoriaQueryServiceORM())


def obtener_categoria() -> IObtenerCategoriaUseCase:
    return ObtenerCategoriaUseCase(categorias=CategoriaQueryServiceORM())


def listar_cuentas() -> IListarCuentasUseCase:
    return ListarCuentasUseCase(cuentas=CuentaQueryServiceORM())


def obtener_cuenta() -> IObtenerCuentaUseCase:
    return ObtenerCuentaUseCase(cuentas=CuentaQueryServiceORM())


def listar_presupuestos() -> IListarPresupuestosUseCase:
    return ListarPresupuestosUseCase(presupuestos=PresupuestoQueryServiceORM())


def obtener_presupuesto() -> IObtenerPresupuestoUseCase:
    return ObtenerPresupuestoUseCase(presupuestos=PresupuestoQueryServiceORM())


# ── Dashboard (lectura) ──
def obtener_dashboard() -> IObtenerDashboardUseCase:
    # el query service del ORM, envuelto en la caché: el use case no sabe que la hay
    return ObtenerDashboardUseCase(dashboard=DashboardQueryServiceCache(DashboardQueryServiceORM()))
```

Es el único archivo de finanzas que conoce a la vez los *use cases* y los *adapters* concretos. Fíjate en lo que **no** hay: ni *singletons*, ni configuración, ni magia. Cada llamada devuelve un *use case* recién montado, con su interfaz como tipo de retorno: quien lo pide (una *view*, una *task*) solo depende del contrato. `RelojDjango()` da la fecha cuando el *use case* la pregunta (en la zona del hogar que le pasa la *view* en el InputDTO; sin ella, en la del proyecto), y `obtener_dashboard()` encadena la *cache* delante del *query service* (§8.5).

---

## 11. La API: el *adapter* de entrada HTTP

### 11.1 El *router* principal y el de la app

```diff
diff --git a/backend/config/api_urls.py b/backend/config/api_urls.py
--- a/backend/config/api_urls.py
+++ /dev/null
@@ -1,12 +0,0 @@
-from django.urls import include, path
-
-urlpatterns = [
-    path("auth/", include("usuarios.api.urls")),
-    path("", include("hogares.api.urls")),
-    path("", include("finanzas.api.urls")),
-    path("", include("tickets.api.urls")),
-    path("", include("importaciones.api.urls")),
-    path("", include("notificaciones.api.urls")),
-    path("", include("informes.api.urls")),
-    path("backoffice/", include("backoffice.api.urls")),
-]
diff --git a/backend/config/api_v1.py b/backend/config/api_v1.py
--- /dev/null
+++ b/backend/config/api_v1.py
@@ -0,0 +1,16 @@
+# config/api_v1.py — el router principal de la API v1: SOLO monta, una línea por app (módulo 87)
+#
+# Cada app es dueña de sus endpoints (su infrastructure/api/v1/urls.py, o api/urls.py en las apps que aún no siguen
+# la estructura hexagonal). Aquí no hay views ni lógica: si mañana una app se va a otro servicio, se borra su línea.
+from django.urls import include, path
+
+urlpatterns = [
+    path("auth/", include("usuarios.api.urls")),
+    path("", include("hogares.api.urls")),
+    path("", include("finanzas.infrastructure.api.v1.urls")),
+    path("", include("tickets.api.urls")),
+    path("", include("importaciones.api.urls")),
+    path("", include("notificaciones.api.urls")),
+    path("", include("informes.api.urls")),
+    path("backoffice/", include("backoffice.api.urls")),
+]
diff --git a/backend/config/urls.py b/backend/config/urls.py
--- a/backend/config/urls.py
+++ b/backend/config/urls.py
@@ -9,4 +9,4 @@ urlpatterns = [
     path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
     path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
-    path("api/<str:version>/", include("config.api_urls")),
+    path("api/<str:version>/", include("config.api_v1")),  # DRF lee la versión de la URL (ALLOWED_VERSIONS: v1)
 ]
```

```python
# finanzas/infrastructure/api/v1/urls.py — las rutas de finanzas: la app es dueña de sus endpoints (módulo 87)
#
# El router principal (config/api_v1.py) solo monta este módulo; aquí está el router de DRF de la app.
from django.urls import path
from rest_framework.routers import DefaultRouter

from finanzas.infrastructure.api.v1.views.categoria_viewset import CategoriaViewSet
from finanzas.infrastructure.api.v1.views.cuenta_viewset import CuentaViewSet
from finanzas.infrastructure.api.v1.views.dashboard_view import DashboardView
from finanzas.infrastructure.api.v1.views.movimiento_viewset import MovimientoViewSet
from finanzas.infrastructure.api.v1.views.presupuesto_viewset import PresupuestoViewSet

router = DefaultRouter()
H = r"hogares/(?P<hogar_pk>\d+)"
router.register(f"{H}/cuentas", CuentaViewSet, basename="cuenta")
router.register(f"{H}/categorias", CategoriaViewSet, basename="categoria")
router.register(f"{H}/movimientos", MovimientoViewSet, basename="movimiento")
router.register(f"{H}/presupuestos", PresupuestoViewSet, basename="presupuesto")

urlpatterns = router.urls + [
    path("hogares/<int:hogar_pk>/dashboard/", DashboardView.as_view(), name="dashboard"),
]
```

Mismas rutas; cambia quién las declara. `config/api_v1.py` monta una línea por app (§3.13) y el `DefaultRouter` vive en la app. Las apps que aún no tienen esta estructura (las del 88) se montan desde su `api/urls.py` de siempre.

### 11.2 La base de los recursos por hogar

`DelHogarViewSet` y `DelHogarMixin` vivían en `finanzas/api/` y los usan tickets, importaciones e informes. Son del **hogar**, no de las finanzas:

```python
# hogares/api/base.py — la base de los recursos anidados en /hogares/{h}/… (módulos 33, 36 y 87)
# Vivía en finanzas/api: la usan también tickets, importaciones e informes, y es del hogar, no de las finanzas.
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor

from ..permissions import HogarDesdeUrlMixin, RolEnHogar


class DelHogarMixin:
    """Limita los campos relacionados al hogar de la URL: no se puede apuntar a datos de otro hogar (módulo 33)."""

    campos_del_hogar: dict[str, type] = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hogar = self.context.get("hogar")
        for campo, modelo in self.campos_del_hogar.items():
            if campo in self.fields and hogar is not None:
                self.fields[campo].queryset = modelo.objects.filter(hogar=hogar)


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

    @property
    def actor(self) -> Actor:
        """Quién pide el use case (módulo 87): el usuario y su rol en ESTE hogar (la membresía ya resuelta)."""
        return Actor(usuario_id=self.request.user.pk, rol=Rol(self.membresia.rol))
```

La única novedad es `actor`: el `Actor` del *use case*, construido con la membresía que `HogarDesdeUrlMixin` ya resolvió (sin otra consulta).

### 11.3 Los *serializers*

Uno por archivo en `infrastructure/api/v1/serializers/`:

```python
# finanzas/infrastructure/api/v1/serializers/movimiento_serializer.py (módulos 33 y 87)
from decimal import Decimal

from rest_framework import serializers

from core.domain.vo.dinero import Dinero
from core.infrastructure.api.serializers.a_dominio_mixin import ADominioMixin
from core.infrastructure.api.serializers.regla import regla
from core.infrastructure.clock.reloj_django import RelojDjango
from finanzas.domain.bo.movimiento import comprobar_fecha, comprobar_importe
from finanzas.infrastructure.api.v1.serializers.comercio_serializer import ComercioSerializer
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.models.cuenta_model import Cuenta as CuentaModel
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
from hogares.api.base import DelHogarMixin


class MovimientoSerializer(DelHogarMixin, ADominioMixin, serializers.ModelSerializer):
    campos_del_hogar = {"cuenta": CuentaModel, "categoria": CategoriaModel}
    relaciones = {"cuenta": "cuenta_id", "categoria": "categoria_id"}
    cuenta_nombre = serializers.CharField(source="cuenta.nombre", read_only=True)
    categoria_nombre = serializers.CharField(source="categoria.nombre", read_only=True, default=None, allow_null=True)
    categoria_color = serializers.CharField(source="categoria.color", read_only=True, default=None, allow_null=True)
    comercio = ComercioSerializer(read_only=True)
    num_adjuntos = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = MovimientoModel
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

    # Las reglas son del dominio; aquí solo se llaman, para que la API dé TODOS los errores a la vez. Las etiquetas
    # las normaliza el BO (Movimiento.__post_init__)
    def validate_importe(self, valor: Decimal) -> Decimal:
        regla(comprobar_importe, Dinero(valor))
        return valor

    def validate_fecha(self, valor):
        # "hoy" en la zona del hogar de la URL (la del use case y la del dashboard), no en la del proyecto
        hogar = self.context.get("hogar")
        return regla(comprobar_fecha, valor, RelojDjango().hoy(hogar.zona_horaria if hogar else None))
```

```python
# finanzas/infrastructure/api/v1/serializers/categoria_serializer.py (módulos 33 y 87)
#
# Entrada: valida el FORMATO (tipos, obligatorios, que el id sea de tu hogar) y entrega los datos al use case con
# a_dominio(). Las REGLAS son del dominio: la jerarquía (dos niveles, sin ciclos) es Categoria.colgar_de() y el
# nombre repetido lo traduce el command repository desde la constraint. Salida: la forma de la response.
from rest_framework import serializers

from core.infrastructure.api.serializers.a_dominio_mixin import ADominioMixin
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from hogares.api.base import DelHogarMixin


class CategoriaSerializer(DelHogarMixin, ADominioMixin, serializers.ModelSerializer):
    campos_del_hogar = {"padre": CategoriaModel}
    relaciones = {"padre": "padre_id"}

    class Meta:
        model = CategoriaModel
        fields = ["id", "nombre", "padre", "color", "icono", "orden", "es_ingreso"]
```

```python
# finanzas/infrastructure/api/v1/serializers/presupuesto_serializer.py (módulos 76 y 87)
#
# Sin validate_mes, validate_importe ni el duplicado: un Presupuesto del dominio es de un Mes, su importe lo comprueba
# el BO y el duplicado lo traduce el command repository desde la constraint.
from rest_framework import serializers

from core.infrastructure.api.serializers.a_dominio_mixin import ADominioMixin
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel
from hogares.api.base import DelHogarMixin


class PresupuestoSerializer(DelHogarMixin, ADominioMixin, serializers.ModelSerializer):
    campos_del_hogar = {"categoria": CategoriaModel}
    relaciones = {"categoria": "categoria_id"}
    gastado = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    porcentaje = serializers.SerializerMethodField()

    class Meta:
        model = PresupuestoModel
        fields = ["id", "categoria", "mes", "importe", "gastado", "porcentaje"]

    def get_porcentaje(self, p) -> int | None:
        gastado = getattr(p, "gastado", None)
        return None if gastado is None else int(abs(gastado) / p.importe * 100)
```

```python
# finanzas/infrastructure/api/v1/serializers/cuenta_serializer.py (módulos 33 y 87)
from rest_framework import serializers

from finanzas.infrastructure.database.models.cuenta_model import Cuenta as CuentaModel


# Cuentas: CRUD sin reglas de negocio, sin use cases (módulo 87, "cuándo NO merece la pena")
class CuentaSerializer(serializers.ModelSerializer):
    saldo = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = CuentaModel
        fields = ["id", "nombre", "tipo", "iban", "activa", "saldo"]

    def validate_nombre(self, nombre: str) -> str:
        # La UniqueConstraint (hogar, nombre) no la ve DRF (el hogar no es un campo del serializer): sin esto, un
        # nombre repetido llegaría a la base de datos y sería un IntegrityError (500), no un error del campo
        otras = CuentaModel.objects.filter(hogar=self.context.get("hogar"), nombre=nombre)
        if self.instance is not None:
            otras = otras.exclude(pk=self.instance.pk)
        if otras.exists():
            raise serializers.ValidationError("Ya hay una cuenta con ese nombre.")
        return nombre
```

- **`MovimientoSerializer`**: `validate_importe` y `validate_fecha` llaman a las reglas del dominio; `validate_etiquetas` desaparece (lo hace el BO).
- **`CategoriaSerializer`**: desaparecen `validate_color` y el `validate()` de los niveles y el nombre repetido: los niveles y el color son del BO (`Categoria.colgar_de`, `__post_init__`) y el nombre repetido lo traduce el *command repository* desde la *constraint*.
- **`PresupuestoSerializer`**: desaparecen `validate_mes` (un `Presupuesto` es de un `Mes`), `validate_importe` (lo comprueba el BO) y el `validate()` del duplicado (el repositorio, desde la *constraint*).
- **`CuentaSerializer.validate_nombre`**: las cuentas son CRUD, así que su regla del nombre único se sigue resolviendo aquí, en el *serializer*. Queda una *race condition*: dos `POST` iguales a la vez pasan los dos `validate_nombre`, y el segundo choca con la `UniqueConstraint`. Sin más, un 500. No hace falta un *use case* para evitarlo: `CuentaViewSet` guarda en un *savepoint* y traduce esa *constraint* (con `nombre_constraint()`, la de `guardar_fila`) al mismo error del campo:

```python
# finanzas/infrastructure/api/v1/views/cuenta_viewset.py (fragmento)
    def _guardar(self, serializer, **extra):
        # validate_nombre mira antes, pero dos POST iguales a la vez pasan los dos esa comprobación: el segundo choca
        # con la UniqueConstraint. El mismo error de campo que da validate_nombre, no un 500. En un savepoint: la
        # transacción de la petición sigue viva
        try:
            with transaction.atomic():
                serializer.save(**extra)
        except IntegrityError as e:
            if nombre_constraint(e) == "cuenta_nombre_unico_por_hogar":
                raise serializers.ValidationError({"nombre": ["Ya hay una cuenta con ese nombre."]}) from e
            raise

    def perform_create(self, serializer):
        self._guardar(serializer, hogar=self.hogar)

    def perform_update(self, serializer):
        self._guardar(serializer)
        serializer.instance = self._leer(serializer.instance.pk)  # la response, con su saldo
```

El test (`test_cuentas_api.py`) salta `validate_nombre` con `monkeypatch`, como si la otra petición ya hubiera pasado la comprobación, y espera un 400 en `POST` y en `PATCH`.
- **Salida**: ni un campo cambia. Los del *dashboard* (`DashboardSerializer` y sus cinco piezas), `ComercioSerializer`, `ReordenarSerializer`, `RecategorizarSerializer` (con su `validate_ids` de §7.3) y `MesQuerySerializer` se mueven sin cambios. El esquema OpenAPI es idéntico (§15).

### 11.4 Las *views*

Una por archivo en `infrastructure/api/v1/views/`. Los roles que exigen antes de validar salen de los *use cases*:

```python
# core/infrastructure/api/views/roles.py — los roles que la view exige antes de validar (módulo 87)


def roles_de(crear, modificar, eliminar) -> dict:
    """Los roles que la view exige ANTES de validar (403 rápido, como siempre) salen de los use cases: una sola
    fuente de verdad. El use case lo vuelve a exigir, porque no todos sus adaptadores pasan por aquí."""
    return {
        "create": crear.rol_minimo,
        "update": modificar.rol_minimo,
        "partial_update": modificar.rol_minimo,
        "destroy": eliminar.rol_minimo,
    }
```

```python
# finanzas/infrastructure/api/v1/views/movimiento_viewset.py — adapter de entrada HTTP (módulos 33-38, 76 y 87)
#
# Escribir: serializer → InputDTO → use case de comando. Leer (listado, detalle, CSV y la response de un POST o un
# PATCH): query params → InputDTO → use case de consulta → OutputDTO → presenter → el mismo serializer de siempre.
import csv

from django.http import StreamingHttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import action
from rest_framework.response import Response

from core.hojas_de_calculo import texto_csv
from core.infrastructure.api.condiciones import CABECERA_IF_MATCH, etag_de, version_esperada
from core.infrastructure.api.idempotencia import CABECERA_IDEMPOTENCIA, idempotente
from core.infrastructure.api.pagination.paginacion_cursor import PaginacionCursor
from core.infrastructure.api.pagination.paginacion_estandar import PaginacionEstandar
from core.infrastructure.api.streaming import en_asincrono
from core.infrastructure.api.views import consultas
from core.infrastructure.api.views.roles import roles_de
from finanzas.application.eliminar_movimiento_use_case.dtos.eliminar_movimiento_input_dto import (
    EliminarMovimientoInputDTO,
)
from finanzas.application.eliminar_movimiento_use_case.eliminar_movimiento_use_case import EliminarMovimientoUseCase
from finanzas.application.exportar_movimientos_use_case.dtos.exportar_movimientos_input_dto import (
    ExportarMovimientosInputDTO,
)
from finanzas.application.listar_movimientos_use_case.dtos.listar_movimientos_input_dto import (
    ListarMovimientosInputDTO,
)
from finanzas.application.modificar_movimiento_use_case.dtos.modificar_movimiento_input_dto import (
    ModificarMovimientoInputDTO,
)
from finanzas.application.modificar_movimiento_use_case.modificar_movimiento_use_case import (
    ModificarMovimientoUseCase,
)
from finanzas.application.obtener_movimiento_use_case.dtos.obtener_movimiento_input_dto import (
    ObtenerMovimientoInputDTO,
)
from finanzas.application.recategorizar_movimientos_use_case.dtos.recategorizar_movimientos_input_dto import (
    RecategorizarMovimientosInputDTO,
)
from finanzas.application.recategorizar_movimientos_use_case.recategorizar_movimientos_use_case import (
    RecategorizarMovimientosUseCase,
)
from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.application.registrar_movimiento_use_case.registrar_movimiento_use_case import (
    RegistrarMovimientoUseCase,
)
from finanzas.infrastructure import container
from finanzas.infrastructure.api.v1.filters.movimiento_filter import MovimientoFilter
from finanzas.infrastructure.api.v1.presenters.movimiento_presenter import presentar
from finanzas.infrastructure.api.v1.serializers.movimiento_serializer import MovimientoSerializer
from finanzas.infrastructure.api.v1.serializers.recategorizar_serializer import RecategorizarSerializer
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
from hogares.api.base import DelHogarViewSet

# PUT y PATCH: la versión leída en If-Match (módulo 39)
EDITAR = {
    200: MovimientoSerializer,
    412: OpenApiResponse(description="Otra persona lo ha modificado desde que se leyó (version_cambiada)."),
    428: OpenApiResponse(description="Falta If-Match (falta_if_match)."),
}


class MovimientoViewSet(DelHogarViewSet):
    # Estos atributos son los de siempre: de ellos salen el esquema OpenAPI (filtros, búsqueda, orden, paginación)
    # y la validación de los query params. El QuerySet de DelHogarViewSet solo lo usa get_object() al modificar.
    modelo = MovimientoModel
    serializer_class = MovimientoSerializer
    filterset_class = MovimientoFilter
    search_fields = ["concepto", "comercio__nombre", "notas"]
    ordering_fields = ["fecha", "importe", "concepto"]
    ordering = ["-fecha", "-id"]
    pagination_class = PaginacionCursor
    roles_por_accion = roles_de(RegistrarMovimientoUseCase, ModificarMovimientoUseCase, EliminarMovimientoUseCase) | {
        "recategorizar": RecategorizarMovimientosUseCase.rol_minimo
    }

    @property
    def paginator(self):
        # El cursor necesita un orden fijo: si el usuario ordena por importe, paginación normal (módulo 37)
        if not hasattr(self, "_paginator"):
            ordenado = self.request.query_params.get("ordering") if hasattr(self, "request") else None
            self._paginator = PaginacionEstandar() if ordenado else PaginacionCursor()
        return self._paginator

    def _filtros_y_orden(self, request):
        filtros = consultas.filtros(MovimientoFilter, request, MovimientoModel).a_dominio(consultas.busqueda(request))
        return filtros, consultas.orden(self, request, MovimientoModel)

    def _leer(self, movimiento_id: int):
        leido = container.obtener_movimiento().ejecutar(
            ObtenerMovimientoInputDTO(self.hogar.pk, self.actor, movimiento_id)
        )
        if leido is None:
            raise consultas.no_encontrado(MovimientoModel)
        return presentar(leido)

    def list(self, request, *args, **kwargs):
        filtros, orden = self._filtros_y_orden(request)
        entrada = ListarMovimientosInputDTO(
            self.hogar.pk, self.actor, filtros, orden, self.paginator.paginacion(request)
        )
        pagina = container.listar_movimientos().ejecutar(entrada)
        datos = self.get_serializer([presentar(m) for m in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, datos)

    @extend_schema(parameters=[CABECERA_IDEMPOTENCIA])
    @idempotente  # módulo 39
    def create(self, request, *args, **kwargs):
        """Con Idempotency-Key, repetir el alta (un reintento tras un corte) no crea otro movimiento: devuelve el
        de la primera vez."""
        return super().create(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        datos = self.get_serializer(self._leer(consultas.id_de_la_url(self))).data
        return Response(datos, headers={"ETag": etag_de(datos["version"])})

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

    def perform_create(self, serializer):
        entrada = RegistrarMovimientoInputDTO(
            hogar_id=self.hogar.pk,
            actor=self.actor,
            zona_horaria=self.hogar.zona_horaria,
            **serializer.a_dominio(),
        )
        movimiento = container.registrar_movimiento().ejecutar(entrada)
        serializer.instance = self._leer(movimiento.id)  # la response: el lado de lectura

    def perform_update(self, serializer):
        # la versión que editó el cliente (If-Match; sin él, 428): el use case no pisa la de otro
        entrada = ModificarMovimientoInputDTO(
            self.hogar.pk,
            self.actor,
            serializer.instance.pk,
            serializer.a_dominio(),
            version_esperada(self.request),
            zona_horaria=self.hogar.zona_horaria,
        )
        container.modificar_movimiento().ejecutar(entrada)
        serializer.instance = self._leer(serializer.instance.pk)

    def perform_destroy(self, instance):
        container.eliminar_movimiento().ejecutar(EliminarMovimientoInputDTO(self.hogar.pk, self.actor, instance.pk))

    @extend_schema(
        request=RecategorizarSerializer,
        responses={200: {"type": "object", "properties": {"actualizados": {"type": "integer"}}}},
    )
    @action(detail=False, methods=["post"])
    def recategorizar(self, request, *args, **kwargs):
        datos = RecategorizarSerializer(data=request.data, context=self.get_serializer_context())
        datos.is_valid(raise_exception=True)
        entrada = RecategorizarMovimientosInputDTO(
            self.hogar.pk, self.actor, tuple(datos.validated_data["ids"]), datos.validated_data["categoria"].pk
        )
        return Response({"actualizados": container.recategorizar_movimientos().ejecutar(entrada)})

    @extend_schema(responses={(200, "text/csv"): str})
    @action(detail=False, methods=["get"])
    def exportar(self, request, *args, **kwargs):
        filtros, orden = self._filtros_y_orden(request)
        filas = container.exportar_movimientos().ejecutar(
            ExportarMovimientosInputDTO(self.hogar.pk, self.actor, filtros, orden)
        )

        class Eco:
            def write(self, valor):
                return valor

        escritor = csv.writer(Eco(), delimiter=";")
        cabecera = escritor.writerow(["fecha", "concepto", "importe", "cuenta", "categoría", "etiquetas"])
        lineas = (
            escritor.writerow(
                [
                    f.fecha,
                    texto_csv(f.concepto),  # el texto (de terceros) sin fórmulas
                    str(f.importe).replace(".", ","),  # el importe, tal cual: "-12,50" es un número
                    texto_csv(f.cuenta),
                    texto_csv(f.categoria or ""),
                    texto_csv(",".join(f.etiquetas)),
                ]
            )
            for f in filas
        )
        # Asíncrono: con ASGI, un generador síncrono se consumiría entero antes de enviar nada (módulo 73)
        respuesta = StreamingHttpResponse(
            en_asincrono(x for bloque in ([cabecera], lineas) for x in bloque), content_type="text/csv; charset=utf-8"
        )
        respuesta["Content-Disposition"] = f'attachment; filename="movimientos-{self.hogar.pk}.csv"'
        respuesta["X-Accel-Buffering"] = "no"  # y que el proxy no lo acumule tampoco (módulo 65)
        return respuesta
```

```python
# finanzas/infrastructure/api/v1/views/presupuesto_viewset.py — adapter de entrada HTTP (módulos 33-39, 76 y 87)
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from core.domain.vo.mes import Mes
from core.infrastructure.api.views import consultas
from core.infrastructure.api.views.roles import roles_de
from finanzas.application.crear_presupuesto_use_case.crear_presupuesto_use_case import CrearPresupuestoUseCase
from finanzas.application.crear_presupuesto_use_case.dtos.crear_presupuesto_input_dto import CrearPresupuestoInputDTO
from finanzas.application.eliminar_presupuesto_use_case.dtos.eliminar_presupuesto_input_dto import (
    EliminarPresupuestoInputDTO,
)
from finanzas.application.eliminar_presupuesto_use_case.eliminar_presupuesto_use_case import (
    EliminarPresupuestoUseCase,
)
from finanzas.application.listar_presupuestos_use_case.dtos.listar_presupuestos_input_dto import (
    ListarPresupuestosInputDTO,
)
from finanzas.application.modificar_presupuesto_use_case.dtos.modificar_presupuesto_input_dto import (
    ModificarPresupuestoInputDTO,
)
from finanzas.application.modificar_presupuesto_use_case.modificar_presupuesto_use_case import (
    ModificarPresupuestoUseCase,
)
from finanzas.application.obtener_presupuesto_use_case.dtos.obtener_presupuesto_input_dto import (
    ObtenerPresupuestoInputDTO,
)
from finanzas.infrastructure import container
from finanzas.infrastructure.api.v1.presenters.presupuesto_presenter import presentar
from finanzas.infrastructure.api.v1.serializers.mes_query_serializer import MesQuerySerializer
from finanzas.infrastructure.api.v1.serializers.presupuesto_serializer import PresupuestoSerializer
from finanzas.infrastructure.database.models.presupuesto_model import Presupuesto as PresupuestoModel
from hogares.api.base import DelHogarViewSet
from hogares.models import Membresia


class PresupuestoViewSet(DelHogarViewSet):
    modelo = PresupuestoModel
    serializer_class = PresupuestoSerializer
    pagination_class = None
    roles_por_metodo = {"GET": Membresia.Rol.LECTOR}  # lo demás, el de los use cases:
    roles_por_accion = roles_de(CrearPresupuestoUseCase, ModificarPresupuestoUseCase, EliminarPresupuestoUseCase)

    def _leer(self, presupuesto_id: int):
        entrada = ObtenerPresupuestoInputDTO(self.hogar.pk, self.actor, presupuesto_id)
        leido = container.obtener_presupuesto().ejecutar(entrada)
        if leido is None:
            raise consultas.no_encontrado(PresupuestoModel)
        return presentar(leido)  # con `gastado`, como en el listado

    @extend_schema(parameters=[MesQuerySerializer])
    def list(self, request, *args, **kwargs):
        consulta = MesQuerySerializer(data=request.query_params)  # ?mes=octubre → 400 (módulo 39)
        consulta.is_valid(raise_exception=True)
        fecha = consulta.validated_data.get("mes")
        mes = Mes.de(fecha) if fecha else None
        orden = consultas.orden(self, request, PresupuestoModel)
        presupuestos = container.listar_presupuestos().ejecutar(
            ListarPresupuestosInputDTO(self.hogar.pk, self.actor, mes, orden)
        )
        return Response(self.get_serializer([presentar(p) for p in presupuestos], many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(self._leer(consultas.id_de_la_url(self))).data)

    def perform_create(self, serializer):
        entrada = CrearPresupuestoInputDTO(hogar_id=self.hogar.pk, actor=self.actor, **serializer.a_dominio())
        presupuesto = container.crear_presupuesto().ejecutar(entrada)
        serializer.instance = self._leer(presupuesto.id)

    def perform_update(self, serializer):
        entrada = ModificarPresupuestoInputDTO(
            self.hogar.pk, self.actor, serializer.instance.pk, serializer.a_dominio()
        )
        container.modificar_presupuesto().ejecutar(entrada)
        serializer.instance = self._leer(serializer.instance.pk)

    def perform_destroy(self, instance):
        container.eliminar_presupuesto().ejecutar(EliminarPresupuestoInputDTO(self.hogar.pk, self.actor, instance.pk))
```

```python
# finanzas/infrastructure/api/v1/views/dashboard_view.py — adapter de entrada HTTP (módulos 23, 77 y 87)
from zoneinfo import ZoneInfo

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.domain.vo.mes import Mes
from finanzas.application.obtener_dashboard_use_case.dtos.obtener_dashboard_input_dto import ObtenerDashboardInputDTO
from finanzas.infrastructure import container
from finanzas.infrastructure.api.v1.serializers.dashboard_serializer import DashboardSerializer
from finanzas.infrastructure.api.v1.serializers.mes_query_serializer import MesQuerySerializer
from finanzas.infrastructure.cache import dashboard_cache
from hogares.permissions import HogarDesdeUrlMixin, RolEnHogar


def mes_actual(hogar) -> Mes:
    """El mes "de hoy" en la zona horaria del hogar: a las 00:30 del día 1 en Madrid aún es el mes anterior en UTC."""
    return Mes.de(timezone.localdate(timezone=ZoneInfo(hogar.zona_horaria)))


class DashboardView(HogarDesdeUrlMixin, APIView):
    """Resumen del mes. Cacheado por hogar y versión; responde 304 si el cliente ya tiene la versión actual."""

    permission_classes = [IsAuthenticated, RolEnHogar]  # GET → lector

    @extend_schema(parameters=[MesQuerySerializer], responses={200: DashboardSerializer, 304: None})
    def get(self, request, *args, **kwargs):
        consulta = MesQuerySerializer(data=request.query_params)
        consulta.is_valid(raise_exception=True)
        fecha = consulta.validated_data.get("mes")
        mes = Mes.de(fecha) if fecha else mes_actual(self.hogar)

        # ETag barato: no hace falta calcular nada para saber si el cliente ya lo tiene (módulo 23). Con FORMATO, como
        # la clave de la caché: tras un despliegue que cambia la forma, el navegador no recibe un 304 con la vieja
        # La caché, detrás del use case, la vuelve a leer: si se invalida entre las dos lecturas, el cuerpo es más nuevo
        # que el ETag y la siguiente visita lo pide entero (inofensivo; el módulo 77 la lee una vez y la pasa)
        v = dashboard_cache.version(self.hogar.pk)
        etag = f'"dashboard-f{dashboard_cache.FORMATO}-{self.hogar.pk}-v{v}-{mes}"'
        cabeceras = {"ETag": etag, "Cache-Control": "private, no-cache"}  # el navegador guarda, pero pregunta
        if etag in request.headers.get("If-None-Match", ""):
            return Response(status=status.HTTP_304_NOT_MODIFIED, headers=cabeceras)

        actor = Actor(usuario_id=request.user.pk, rol=Rol(self.membresia.rol))
        datos = container.obtener_dashboard().ejecutar(ObtenerDashboardInputDTO(self.hogar.pk, actor, mes))
        return Response(DashboardSerializer(datos).data, headers=cabeceras)
```

- **Escribir**: cada `perform_*` hace *serializer* → InputDTO → `container.xxx().ejecutar(entrada)` y, para la *response*, `serializer.instance = self._leer(id)`: el *use case* de consulta `ObtenerMovimientoUseCase` y el *presenter*. Asignar `serializer.instance` funciona porque DRF construye `serializer.data` **después** de `perform_create`/`perform_update`, a partir de `instance`. Las *views* no tienen `transaction.atomic`, `registrar`, `reconocer_comercio` ni `movimientos_cambiados.send`.
- **Leer**: `list()`, `retrieve()` y `exportar()` traducen los query params a su InputDTO, llaman a su *use case* de consulta y traducen el OutputDTO a la *response*. Si el *use case* devuelve `None`, la *view* responde el 404 que daba `get_object()`, con el mismo cuerpo.
- **Lo que DRF sigue haciendo**: `filterset_class`, `search_fields`, `ordering_fields` y `pagination_class` siguen en la *view* porque de ellos sale el esquema OpenAPI, y validan los query params; el `QuerySet` de `DelHogarViewSet` solo lo usa `get_object()` antes de modificar o borrar (un 404 si el id no es del hogar, como siempre).

Las piezas de la traducción. Los query params, con las mismas clases de DRF que filtraban antes (mismos errores):

```python
# core/infrastructure/api/views/consultas.py — los query params de un listado, traducidos (módulo 87)
#
# Las mismas piezas de DRF que filtraban el QuerySet (OrderingFilter, SearchFilter, django-filter) se usan aquí solo
# para LEER y VALIDAR los parámetros, con los mismos errores de siempre; filtrar es cosa del query service.
from django.http import Http404
from django.utils.translation import gettext as _
from django_filters.utils import translate_validation
from rest_framework.filters import OrderingFilter, SearchFilter


def orden(view, request, modelo) -> tuple[str, ...]:
    """?ordering=… con los campos que la view permite; sin él (o si ninguno vale), el `ordering` de la view."""
    return tuple(OrderingFilter().get_ordering(request, modelo.objects.none(), view) or ())


def busqueda(request) -> tuple[str, ...]:
    """?search=… partido en términos, como SearchFilter."""
    return tuple(SearchFilter().get_search_terms(request))


def filtros(clase_filterset, request, modelo):
    """El FilterSet validado (400 con los errores de siempre si algo no vale)."""
    filtro = clase_filterset(data=request.query_params, queryset=modelo.objects.none(), request=request)
    if not filtro.is_valid():
        raise translate_validation(filtro.errors)
    return filtro


def id_de_la_url(view) -> int:
    """El id de /…/{id}/. Si no es un número, 404, como get_object()."""
    try:
        return int(view.kwargs[view.lookup_url_kwarg or view.lookup_field])
    except (TypeError, ValueError):
        raise Http404 from None


def no_encontrado(modelo) -> Http404:
    """El mismo 404 que get_object() cuando no hay fila: un use case de consulta devuelve None, la view traduce."""
    return Http404(_("No %s matches the given query.") % modelo._meta.object_name)
```

`MovimientoFilter` gana un `a_dominio()`, como los *serializers*: django-filter valida y documenta; el *query service* filtra (§11.5). La página, de vuelta a su JSON, con los mismos paginadores de siempre:

```python
# backend/core/infrastructure/api/pagination/paginacion_estandar.py (extracto)
    # ── La misma respuesta, a partir de la Pagina que devuelve un use case de consulta (módulo 87) ──
    def paginacion(self, request) -> Paginacion:
        """?page=…&page_size=… → la Paginacion del dominio (el tamaño, con el máximo de siempre)."""
        numero = request.query_params.get(self.page_query_param) or "1"
        return Paginacion(numero=numero, tamano=self.get_page_size(request), ultima=numero in self.last_page_strings)

    def respuesta(self, request, pagina: Pagina, datos) -> Response:
        url = request.build_absolute_uri()
        siguiente = replace_query_param(url, self.page_query_param, pagina.siguiente) if pagina.siguiente else None
        anterior = None
        if pagina.anterior == "1":
            anterior = remove_query_param(url, self.page_query_param)
        elif pagina.anterior:
            anterior = replace_query_param(url, self.page_query_param, pagina.anterior)
        return Response(
            {
                "count": pagina.count,
                "total_pages": pagina.total_paginas,
                "page": pagina.numero,
                "page_size": pagina.tamano,
                "next": siguiente,
                "previous": anterior,
                "results": datos,
            }
        )
```

```python
# backend/core/infrastructure/api/pagination/paginacion_cursor.py (extracto)
    # ── La misma respuesta, a partir de la Pagina que devuelve un use case de consulta (módulo 87) ──
    def paginacion(self, request) -> PaginacionCursorQuery:
        return PaginacionCursorQuery(cursor=request.query_params.get(self.cursor_query_param), tamano=self.page_size)

    def respuesta(self, request, pagina: Pagina, datos) -> Response:
        url = request.build_absolute_uri()
        return Response(
            {
                "next": replace_query_param(url, self.cursor_query_param, pagina.siguiente)
                if pagina.siguiente
                else None,
                "previous": replace_query_param(url, self.cursor_query_param, pagina.anterior)
                if pagina.anterior
                else None,
                "results": datos,
            }
        )
```

Ojo con el nombre: esta `PaginacionCursor` es el paginador de DRF (`core/infrastructure/api/pagination/`), con `paginacion()` y `respuesta()`. La *query* del dominio que viaja en el InputDTO se llama igual (`core/domain/repositories/queries/paginacion_cursor.py`), y por eso aquí se importa `as PaginacionCursorQuery`.

Y cada OutputDTO, con la forma que lee el *serializer* de siempre (`cuenta.pk`, `categoria.nombre`): un ***presenter***.

```python
# finanzas/infrastructure/api/v1/presenters/movimiento_presenter.py — del OutputDTO a lo que lee el serializer
# (módulo 87)
#
# MovimientoSerializer es el de siempre (la entrada y el esquema OpenAPI salen de él) y, para escribir la response,
# lee atributos con la forma del modelo: `cuenta.pk`, `categoria.nombre`, `comercio.id`. El presenter le da esa forma a
# partir del OutputDTO plano del use case de consulta. Mismo serializer, mismo JSON.
from types import SimpleNamespace

from finanzas.application.shared.dtos.movimiento_listado_output_dto import MovimientoListadoOutputDTO


def presentar(m: MovimientoListadoOutputDTO) -> SimpleNamespace:
    presentado = SimpleNamespace(
        id=m.id,
        fecha=m.fecha,
        importe=m.importe,
        concepto=m.concepto,
        cuenta=SimpleNamespace(pk=m.cuenta_id, nombre=m.cuenta_nombre),
        categoria=SimpleNamespace(pk=m.categoria_id, nombre=m.categoria_nombre, color=m.categoria_color)
        if m.categoria_id is not None
        else None,
        comercio=SimpleNamespace(pk=m.comercio_id, id=m.comercio_id, nombre=m.comercio_nombre)
        if m.comercio_id is not None
        else None,
        etiquetas=list(m.etiquetas),
        notas=m.notas,
        origen=m.origen,
        revisado=m.revisado,
        creado=m.creado,
        version=m.version,
    )
    if m.num_adjuntos is not None:  # sin contar, el serializer pone su valor por defecto, como siempre
        presentado.num_adjuntos = m.num_adjuntos
    return presentado
```

Una página o un cursor que no existen son errores del dominio (`PaginaNoValidaException`, `CursorNoValidoException`), y el *handler* de core los responde **igual que los paginadores de DRF** (404 con "Página inválida." o "Cursor inválido"):

```python
# backend/core/infrastructure/api/exceptions/manejador_errores.py (extracto)
# Errores de dominio que la API siempre ha dado con el formato de DRF: la paginación la hacen los query services,
# pero una página o un cursor que no existen responden lo mismo que respondían los paginadores de DRF
COMO_DRF = {
    PaginaNoValidaException: lambda: exceptions.NotFound(PageNumberPagination.invalid_page_message),
    CursorNoValidoException: lambda: exceptions.NotFound(CursorPagination.invalid_cursor_message),
}
```

> 🔎 **Comprobado**: 58 peticiones (listados con cursor y por número, `next` y `previous`, cada filtro, búsqueda, orden, páginas y cursores no válidos, detalles, 404, el CSV, las *responses* de `POST` y `PATCH`, y los listados de cuentas, categorías, presupuestos y comercios) dan **la misma respuesta**, *status* y cuerpo, contra este código y contra uno con las *views* leyendo el `QuerySet` directamente. Lo único distinto es el valor del cursor, que es opaco.

En `PresupuestoViewSet`, el `?mes=` mal escrito sigue siendo un 400 (en el 85 lo daba el `DateField` de Django; aquí lo valida `MesQuerySerializer`, el mismo del *dashboard*). `DashboardView` calcula el ETag con la versión de la *cache* **antes** de pedir nada al *use case*: si el cliente ya lo tiene, 304 sin calcular. `CategoriaViewSet` sigue el patrón de movimientos. `CuentaViewSet` escribe con el ORM (CRUD, §3.12) y lee con sus *use cases* de consulta.

> 🔎 **Un *docstring* en una *view* o en un *serializer* es documentación pública.** drf-spectacular usa el *docstring* de una *view* como descripción de sus operaciones en OpenAPI, y el de un *serializer* como la de su esquema; y de ahí pasa a los tipos del *frontend* (`esquema.ts`, que el CI regenera y compara). Una nota interna como "CRUD puro: sin reglas…" escrita como *docstring* de `CuentaViewSet` se convertiría en la descripción de las seis operaciones de `/cuentas/` (y la de `CuentaSerializer`, en la de tres esquemas): el esquema ya no sería idéntico. Y un detalle que enseña el *diff* de `spectacular`: sin *docstring* propio, esos *endpoints* **heredan** el de `DelHogarViewSet` ("Base de los recursos anidados en /hogares/{h}/…"). Por eso las notas internas de *views* y *serializers* son comentarios `#`.

### 11.5 Los filtros

```python
# finanzas/infrastructure/api/v1/filters/movimiento_filter.py — filtros del listado de movimientos (módulos 34 y 87)
#
# Valida los query params y documenta los filtros en OpenAPI; no filtra: a_dominio() los entrega como una
# FiltrosMovimientosQuery y el query service los aplica (con sus reglas: una categoría incluye a sus hijas).
import django_filters

from finanzas.domain.repositories.queries.filtros_movimientos_query import FiltrosMovimientosQuery
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.models.cuenta_model import Cuenta as CuentaModel
from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel


def _del_hogar(modelo):
    def queryset(request):
        vista = request.parser_context["view"] if request else None
        return modelo.objects.filter(hogar=vista.hogar) if vista and not vista.es_esquema() else modelo.objects.none()

    return queryset


class MovimientoFilter(django_filters.FilterSet):
    fecha = django_filters.DateFromToRangeFilter()  # ?fecha_after=&fecha_before=
    importe_min = django_filters.NumberFilter(field_name="importe", lookup_expr="gte")
    importe_max = django_filters.NumberFilter(field_name="importe", lookup_expr="lte")
    cuenta = django_filters.ModelMultipleChoiceFilter(queryset=_del_hogar(CuentaModel))
    categoria = django_filters.ModelMultipleChoiceFilter(queryset=_del_hogar(CategoriaModel))
    sin_categoria = django_filters.BooleanFilter(field_name="categoria", lookup_expr="isnull")
    tipo = django_filters.ChoiceFilter(choices=[("gasto", "Gastos"), ("ingreso", "Ingresos")])
    etiqueta = django_filters.CharFilter(field_name="etiquetas", lookup_expr="contains")

    class Meta:
        model = MovimientoModel
        fields = ["fecha", "cuenta", "categoria", "origen", "revisado"]

    # ── De los query params validados a la query del dominio (módulo 87) ──
    def a_dominio(self, busqueda: tuple[str, ...] = ()) -> FiltrosMovimientosQuery:
        """Como `serializer.a_dominio()`: django-filter valida y documenta en OpenAPI; el query service filtra."""
        d = self.form.cleaned_data
        fecha = d.get("fecha")  # un slice de datetimes (inicio y fin del día) o None
        return FiltrosMovimientosQuery(
            fecha_desde=fecha.start.date() if fecha and fecha.start else None,
            fecha_hasta=fecha.stop.date() if fecha and fecha.stop else None,
            importe_min=d.get("importe_min"),
            importe_max=d.get("importe_max"),
            cuentas=tuple(c.pk for c in d.get("cuenta") or ()),
            categorias=tuple(c.pk for c in d.get("categoria") or ()),
            sin_categoria=d.get("sin_categoria"),
            tipo=d.get("tipo") or None,
            etiqueta=d.get("etiqueta") or None,
            origen=d.get("origen") or None,
            revisado=d.get("revisado"),
            busqueda=busqueda,
        )
```

Los mismos filtros (y el mismo esquema OpenAPI), pero **sin filtrar**: valida los query params y `a_dominio()` entrega lo validado como una `FiltrosMovimientosQuery`. Las reglas de los filtros (una categoría incluye a sus subcategorías, el tipo, la etiqueta en minúsculas) viven en un solo sitio: `_filtrar` del *query service*.

---

## 12. Las demás apps: solo los `import`

Tickets, importaciones, informes, notificaciones, el *backoffice* y las excepciones de hogares, tickets, importaciones y usuarios **no se refactorizan** en este módulo (es el 88). Solo cambian sus `import` a los sitios nuevos (y la base de sus excepciones, `DominioException`); `informes` usa el *query service* del *dashboard* y `Mes`:

```diff
diff --git a/backend/backoffice/api/views.py b/backend/backoffice/api/views.py
--- a/backend/backoffice/api/views.py
+++ b/backend/backoffice/api/views.py
@@ -26,6 +26,6 @@ from core.consultas import contar
 from core.models import RegistroAuditoria
 from eventos import registro as eventos
+from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
 from finanzas.models import Categoria, Movimiento
-from finanzas.signals import movimientos_cambiados
 from hogares.models import Hogar, Membresia
 from importaciones import services as importaciones
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -185,9 +185,9 @@ REST_FRAMEWORK = {
         "rest_framework.filters.OrderingFilter",
     ],
-    "DEFAULT_PAGINATION_CLASS": "core.api.paginacion.PaginacionEstandar",
+    "DEFAULT_PAGINATION_CLASS": "core.infrastructure.api.pagination.paginacion_estandar.PaginacionEstandar",
     "PAGE_SIZE": 20,
     "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
     "DEFAULT_THROTTLE_RATES": {"login": "5/min", "registro": "5/hour", "recuperar": "3/hour", "subidas": "60/hour"},
-    "EXCEPTION_HANDLER": "core.api.exceptions.manejador_errores",
+    "EXCEPTION_HANDLER": "core.infrastructure.api.exceptions.manejador_errores.manejador_errores",
     "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
     "TEST_REQUEST_DEFAULT_FORMAT": "json",
diff --git a/backend/hogares/exceptions.py b/backend/hogares/exceptions.py
--- a/backend/hogares/exceptions.py
+++ b/backend/hogares/exceptions.py
@@ -1,8 +1,8 @@
 from django.utils.translation import gettext_lazy as _
 
-from core.exceptions import ErrorDeDominio
+from core.domain.exceptions.dominio_exception import DominioException
 
 
-class InvitacionNoValida(ErrorDeDominio):
+class InvitacionNoValida(DominioException):
     codigo = "invitacion_no_valida"
     status = 400
@@ -10,10 +10,10 @@ class InvitacionNoValida(ErrorDeDominio):
 
 
-class YaEsMiembro(ErrorDeDominio):
+class YaEsMiembro(DominioException):
     codigo = "ya_es_miembro"
     mensaje = _("Ya perteneces a este hogar.")
 
 
-class UltimoAdministrador(ErrorDeDominio):
+class UltimoAdministrador(DominioException):
     codigo = "ultimo_administrador"
     mensaje = _("Un hogar necesita al menos un administrador.")
diff --git a/backend/importaciones/api/serializers.py b/backend/importaciones/api/serializers.py
--- a/backend/importaciones/api/serializers.py
+++ b/backend/importaciones/api/serializers.py
@@ -3,6 +3,6 @@ from rest_framework import serializers
 
 from core.archivos import huella_archivo
-from finanzas.api.serializers import DelHogarMixin
 from finanzas.models import Cuenta
+from hogares.api.base import DelHogarMixin
 from importaciones.models import FilaImportacion, Importacion
 
diff --git a/backend/importaciones/api/views.py b/backend/importaciones/api/views.py
--- a/backend/importaciones/api/views.py
+++ b/backend/importaciones/api/views.py
@@ -8,5 +8,5 @@ from rest_framework.response import Response
 from core.auditoria import registrar
 from core.models import RegistroAuditoria
-from finanzas.api.views import DelHogarViewSet
+from hogares.api.base import DelHogarViewSet
 from hogares.models import Membresia
 from importaciones import services
diff --git a/backend/importaciones/deduplicacion.py b/backend/importaciones/deduplicacion.py
--- a/backend/importaciones/deduplicacion.py
+++ b/backend/importaciones/deduplicacion.py
@@ -4,5 +4,5 @@ import hashlib
 from collections import Counter
 
-from finanzas.normalizacion import normalizar
+from core.domain.services.normalizacion import normalizar
 
 from .lectores import FilaLeida
diff --git a/backend/importaciones/exceptions.py b/backend/importaciones/exceptions.py
--- a/backend/importaciones/exceptions.py
+++ b/backend/importaciones/exceptions.py
@@ -1,8 +1,8 @@
 from django.utils.translation import gettext_lazy as _
 
-from core.exceptions import ErrorDeDominio
+from core.domain.exceptions.dominio_exception import DominioException
 
 
-class EstadoNoPermitido(ErrorDeDominio):
+class EstadoNoPermitido(DominioException):
     codigo = "importacion_estado_no_permitido"
     mensaje = _("La importación no está en un estado que permita esta operación.")
diff --git a/backend/importaciones/services.py b/backend/importaciones/services.py
--- a/backend/importaciones/services.py
+++ b/backend/importaciones/services.py
@@ -15,8 +15,8 @@ from opentelemetry import metrics
 
+from core.domain.services.normalizacion import normalizar
 from eventos import registro as eventos
+from finanzas.infrastructure.database.services.reconocimiento_comercios import reconocer_comercio, sugerir_categoria
+from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
 from finanzas.models import Movimiento
-from finanzas.normalizacion import normalizar
-from finanzas.services.comercios import reconocer_comercio, sugerir_categoria
-from finanzas.signals import movimientos_cambiados
 
 from . import lectores
diff --git a/backend/informes/api/views.py b/backend/informes/api/views.py
--- a/backend/informes/api/views.py
+++ b/backend/informes/api/views.py
@@ -7,5 +7,5 @@ from rest_framework.decorators import action
 from rest_framework.response import Response
 
-from finanzas.api.views import DelHogarViewSet
+from hogares.api.base import DelHogarViewSet
 from informes.models import InformeMensual
 from informes.tasks import generar_informe
diff --git a/backend/informes/services.py b/backend/informes/services.py
--- a/backend/informes/services.py
+++ b/backend/informes/services.py
@@ -8,5 +8,7 @@ from django.utils import timezone, translation
 from weasyprint import HTML
 
-from finanzas import dashboard
+from core.domain.vo.mes import Mes
+from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery
+from finanzas.infrastructure.database.repositories.dashboard_query_service_orm import DashboardQueryServiceORM
 from finanzas.models import Movimiento
 from hogares.models import Hogar
@@ -19,5 +21,5 @@ def contexto(hogar: Hogar, mes: date) -> dict:
     return {
         "hogar": hogar,
-        "resumen": dashboard.calcular(hogar, mes),  # los mismos números que el dashboard (módulo 77)
+        "resumen": DashboardQueryServiceORM().resumen(DashboardQuery(hogar.pk, Mes.de(mes))),  # los del dashboard (77)
         "movimientos": (
             Movimiento.objects.del_hogar(hogar)
diff --git a/backend/informes/tasks.py b/backend/informes/tasks.py
--- a/backend/informes/tasks.py
+++ b/backend/informes/tasks.py
@@ -12,5 +12,7 @@ from django.utils import timezone, translation
 from django.utils.translation import gettext as _
 
-from finanzas import dashboard
+from core.domain.vo.mes import Mes
+from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery
+from finanzas.infrastructure.database.repositories.dashboard_query_service_orm import DashboardQueryServiceORM
 from finanzas.models import Movimiento
 from hogares.models import Hogar
@@ -25,5 +27,5 @@ logger = logging.getLogger(__name__)
 def generar_informes_mensuales() -> int:
     """Coordinadora (Celery Beat, día 1 a las 7:00): encola UNA tarea por hogar, no un bucle de horas (módulo 26)."""
-    mes = dashboard.mes_anterior(timezone.localdate().replace(day=1))  # TIME_ZONE del proyecto (Madrid)
+    mes = Mes.de(timezone.localdate()).anterior().inicio  # TIME_ZONE del proyecto (Madrid)
     con_movimientos = Movimiento.objects.del_mes(mes).values("hogar_id").distinct()
     pendientes = (
@@ -52,5 +54,5 @@ def enviar_informe(informe_id: int, usuario_id: int) -> None:
             "usuario": usuario,
             "informe": informe,
-            "resumen": dashboard.calcular(informe.hogar, informe.mes),
+            "resumen": DashboardQueryServiceORM().resumen(DashboardQuery(informe.hogar_id, Mes.de(informe.mes))),
             "enlace": f"/hogares/{informe.hogar_id}/informes",
             "frontend_url": settings.FRONTEND_URL,
diff --git a/backend/notificaciones/api/views.py b/backend/notificaciones/api/views.py
--- a/backend/notificaciones/api/views.py
+++ b/backend/notificaciones/api/views.py
@@ -5,5 +5,5 @@ from rest_framework.response import Response
 from rest_framework.views import APIView
 
-from core.api.paginacion import PaginacionCursor
+from core.infrastructure.api.pagination.paginacion_cursor import PaginacionCursor
 from notificaciones import services
 from notificaciones.middleware import DURACION_TICKET, crear_ticket
diff --git a/backend/notificaciones/receivers.py b/backend/notificaciones/receivers.py
--- a/backend/notificaciones/receivers.py
+++ b/backend/notificaciones/receivers.py
@@ -11,6 +11,5 @@ from django.utils.translation import gettext_lazy as _
 
 from core.agrupar import agrupar
-from finanzas.services.presupuestos import presupuesto_superado
-from finanzas.signals import movimientos_cambiados
+from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados, presupuesto_superado
 from hogares.models import Membresia
 from importaciones.models import Importacion
diff --git a/backend/tickets/api/serializers.py b/backend/tickets/api/serializers.py
--- a/backend/tickets/api/serializers.py
+++ b/backend/tickets/api/serializers.py
@@ -7,6 +7,6 @@ from rest_framework import serializers
 
 from core.archivos import huella_archivo
-from finanzas.api.serializers import DelHogarMixin
 from finanzas.models import Categoria, Cuenta, Movimiento
+from hogares.api.base import DelHogarMixin
 from tickets.models import LineaTicket, Ticket
 
diff --git a/backend/tickets/api/views.py b/backend/tickets/api/views.py
--- a/backend/tickets/api/views.py
+++ b/backend/tickets/api/views.py
@@ -8,5 +8,5 @@ from rest_framework.response import Response
 from core.auditoria import registrar
 from core.models import RegistroAuditoria
-from finanzas.api.views import DelHogarViewSet
+from hogares.api.base import DelHogarViewSet
 from tickets import services
 from tickets.models import Ticket
diff --git a/backend/tickets/exceptions.py b/backend/tickets/exceptions.py
--- a/backend/tickets/exceptions.py
+++ b/backend/tickets/exceptions.py
@@ -1,8 +1,8 @@
 from django.utils.translation import gettext_lazy as _
 
-from core.exceptions import ErrorDeDominio
+from core.domain.exceptions.dominio_exception import DominioException
 
 
-class EstadoNoPermitido(ErrorDeDominio):
+class EstadoNoPermitido(DominioException):
     codigo = "ticket_estado_no_permitido"
     mensaje = _("El ticket no está en un estado que permita esta operación.")
diff --git a/backend/tickets/services.py b/backend/tickets/services.py
--- a/backend/tickets/services.py
+++ b/backend/tickets/services.py
@@ -19,6 +19,10 @@ from opentelemetry import trace
 from core.auditoria import registrar
 from core.models import RegistroAuditoria
+from finanzas.infrastructure.database.services.reconocimiento_comercios import (
+    reconocer_comercio,
+    reconocer_o_crear_comercio,
+    sugerir_categoria,
+)
 from finanzas.models import Movimiento
-from finanzas.services.comercios import reconocer_comercio, reconocer_o_crear_comercio, sugerir_categoria
 
 from . import ocr
diff --git a/backend/usuarios/exceptions.py b/backend/usuarios/exceptions.py
--- a/backend/usuarios/exceptions.py
+++ b/backend/usuarios/exceptions.py
@@ -1,8 +1,8 @@
 from django.utils.translation import gettext_lazy as _
 
-from core.exceptions import ErrorDeDominio
+from core.domain.exceptions.dominio_exception import DominioException
 
 
-class EnlaceNoValido(ErrorDeDominio):
+class EnlaceNoValido(DominioException):
     codigo = "enlace_no_valido"
     status = 400
```

Y los tests de otras apps se adaptan a la API nueva (ninguno se borra):

```diff
diff --git a/backend/importaciones/tests/test_api.py b/backend/importaciones/tests/test_api.py
--- a/backend/importaciones/tests/test_api.py
+++ b/backend/importaciones/tests/test_api.py
@@ -6,6 +6,6 @@ import pytest
 from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
 from core.models import RegistroAuditoria
+from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
 from finanzas.models import Comercio, Movimiento
-from finanzas.signals import movimientos_cambiados
 from importaciones import services
 from importaciones.models import FilaImportacion, Importacion
diff --git a/backend/notificaciones/tests/test_avisos.py b/backend/notificaciones/tests/test_avisos.py
--- a/backend/notificaciones/tests/test_avisos.py
+++ b/backend/notificaciones/tests/test_avisos.py
@@ -8,7 +8,11 @@ from django.db import transaction
 
 from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory, UsuarioFactory
+from core.domain.vo.mes import Mes
+from finanzas.application.comprobar_presupuestos_use_case.dtos.comprobar_presupuestos_input_dto import (
+    ComprobarPresupuestosInputDTO,
+)
+from finanzas.infrastructure import container
+from finanzas.infrastructure.signals.finanzas_signals import movimientos_cambiados
 from finanzas.models import Movimiento, Presupuesto
-from finanzas.services.presupuestos import comprobar_presupuestos
-from finanzas.signals import movimientos_cambiados
 from notificaciones.models import Notificacion
 
@@ -18,4 +22,11 @@ HOY = date(2026, 10, 15)
 
 
+def comprobar_presupuestos(hogar_id, meses) -> list[int]:
+    """El use case del módulo 87 (antes, finanzas.services.presupuestos): devuelve OutputDTOs, aquí sus ids."""
+    return [
+        p.id for p in container.comprobar_presupuestos().ejecutar(ComprobarPresupuestosInputDTO(hogar_id, tuple(meses)))
+    ]
+
+
 @pytest.fixture
 def escenario(hogar_con_roles):
@@ -64,7 +75,7 @@ def test_al_volver_por_debajo_la_alerta_se_rearma(escenario):
     p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
     gasto = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
-    meses = [date(2026, 10, 1)]
+    meses = [Mes(2026, 10)]
 
-    assert comprobar_presupuestos(hogar.pk, meses) == [p]
+    assert comprobar_presupuestos(hogar.pk, meses) == [p.pk]
     assert comprobar_presupuestos(hogar.pk, meses) == []  # una segunda comprobación no vuelve a avisar
     gasto.delete()
@@ -96,5 +107,5 @@ def test_cambiar_la_fecha_a_otro_mes_rearma_la_alerta_del_mes_de_antes(
     p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
     gasto = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
-    comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)])  # octubre: superado y avisado
+    comprobar_presupuestos(hogar.pk, [Mes(2026, 10)])  # octubre: superado y avisado
     with django_capture_on_commit_callbacks(execute=True):
         r = cliente(roles["miembro"]).patch(
@@ -110,5 +121,5 @@ def test_cualquier_save_avisa_tambien_del_mes_de_antes(escenario, django_capture
     p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
     m = MovimientoFactory(cuenta=cuenta, categoria=super_, fecha=HOY, importe=Decimal("-150"))
-    comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)])
+    comprobar_presupuestos(hogar.pk, [Mes(2026, 10)])
     m = Movimiento.objects.get(pk=m.pk)  # cargado desde la BD: from_db guarda la fecha
     m.fecha = date(2026, 9, 28)
@@ -153,5 +164,5 @@ def test_borrar_una_subcategoria_rearma_la_alerta_de_la_madre(escenario, cliente
     p = Presupuesto.objects.create(hogar=hogar, categoria=super_, mes=date(2026, 10, 1), importe=Decimal("100"))
     MovimientoFactory(cuenta=cuenta, categoria=fruta, fecha=HOY, importe=Decimal("-150"))
-    assert comprobar_presupuestos(hogar.pk, [date(2026, 10, 1)]) == [p]  # Súper, superado por su subcategoría
+    assert comprobar_presupuestos(hogar.pk, [Mes(2026, 10)]) == [p.pk]  # Súper, superado por su subcategoría
     with django_capture_on_commit_callbacks(execute=True):
         r = cliente(roles["admin"]).delete(f"/api/v1/hogares/{hogar.pk}/categorias/{fruta.pk}/")
diff --git a/backend/tickets/tests/test_api.py b/backend/tickets/tests/test_api.py
--- a/backend/tickets/tests/test_api.py
+++ b/backend/tickets/tests/test_api.py
@@ -75,5 +75,5 @@ def test_la_categoria_habitual_del_hogar_gana_a_la_de_la_ia(escenario, subir, re
 
 def test_a_igualdad_de_veces_la_categoria_sugerida_es_siempre_la_misma(escenario):
-    from finanzas.services.comercios import sugerir_categoria
+    from finanzas.infrastructure.database.services.reconocimiento_comercios import sugerir_categoria
 
     hogar, _, cuenta, _ = escenario
```

`comprobar_presupuestos()` devolvía modelos de Django y recibía fechas; el *use case* recibe un InputDTO con `Mes` y devuelve OutputDTOs, así que el test compara ids. Lo que comprueba es lo mismo.

---

## 13. Los tests, en espejo

![Cómo se prueba cada capa: domain y application sin base de datos en milisegundos, infrastructure con PostgreSQL; contract tests entre fakes y repositorios](img/87-tests.svg)

```text
backend/finanzas/tests/
├── domain/bo/              test_movimiento.py, test_categoria.py, test_presupuesto.py           (sin BD)
├── domain/services/        test_reordenar_categorias.py, test_categorias_por_defecto.py          (sin BD)
├── application/            test_<use_case>.py: uno por use case, con conftest.py (el fixture mundo) (sin BD)
├── fakes/                  un fake por interfaz (…_fake.py), mundo.py y test_unidad_de_trabajo_fake.py (sin BD)
└── infrastructure/
    ├── api/v1/             test_api.py, test_reglas_api.py, test_dashboard_view.py, test_consultas_trazas.py
    ├── database/models/    test_models.py
    └── database/repositories/  test_command_repositories.py (contract tests), test_dashboard_query_service_orm.py
backend/core/tests/domain/  vo/test_dinero.py, vo/test_mes.py, vo/test_actor.py, services/test_diferencias.py,
                            services/test_normalizacion.py (sin BD)
backend/core/tests/fakes/   los fakes de los ports de core: unidad de trabajo, auditoría, eventos, reloj, AlmacenEnMemoria
```

La regla: **los tests unitarios, en espejo del módulo que prueban** (`domain/bo/movimiento.py` → `tests/domain/bo/test_movimiento.py`; `application/registrar_movimiento_use_case/` → `tests/application/test_registrar_movimiento_use_case.py`); **los de la API, por lo que prueban**, en `tests/infrastructure/api/v1/`. Los 68 tests del módulo 85 **siguen todos**: los de la API, el *dashboard* y la persistencia pasan a `infrastructure/` (con los cambios mínimos: en el del *dashboard*, el cálculo se pide al *query service* y se leen atributos, `d.gastos` en lugar de `d["gastos"]`; en el de la API, el test de la auditoría caída rompe `AuditoriaDjango.registrar` en lugar de una función de la *view*) y `test_normalizar` pasa a `core/tests/domain/services/` (`test_normalizacion.py`, junto a `normalizacion.py` en el *shared kernel*), porque nunca necesitó la base de datos.

### 13.1 Dominio

```python
# backend/core/tests/domain/vo/test_dinero.py
"""El value object Dinero (módulo 87): sin base de datos, sin Django, en milisegundos."""

from decimal import Decimal

import pytest

from core.domain.exceptions.validacion_exception import ValidacionException
from core.domain.vo.dinero import Dinero


def test_dinero_redondea_al_centimo_como_en_la_tienda():
    assert Dinero("10.005").cantidad == Decimal("10.01")  # ROUND_HALF_UP; con el de Decimal (al par): 10.00
    assert Dinero("-2.5") == Dinero(Decimal("-2.50"))  # value object: iguales por valor
    assert str(Dinero("-12.5")) == "-12.50"  # el mismo texto que el Decimal de la base de datos


def test_dinero_opera_y_no_acepta_float():
    assert Dinero("0.10") + Dinero("0.20") == Dinero("0.30")
    assert abs(Dinero("-110")) >= Dinero("100") and -Dinero("5") == Dinero("-5")
    assert Dinero("-1").es_gasto and Dinero.cero().es_cero
    with pytest.raises(TypeError):
        Dinero(0.1)


@pytest.mark.parametrize("valor", ["NaN", "Infinity", "-Infinity", "abc", "1e30", "10000000000"])
def test_dinero_no_admite_lo_que_no_es_un_importe(valor):
    # La regla vale para cualquier punto de entrada (un comando, una tool del asistente), no solo para la API.
    # NaN, además, PostgreSQL lo guarda en un numeric, y cualquier SUM del dashboard pasaría a ser NaN
    with pytest.raises(ValidacionException) as e:
        Dinero(valor)
    assert e.value.campo == "importe"
```

```python
# backend/finanzas/tests/domain/bo/test_movimiento.py
"""El BO Movimiento (módulo 87): sus reglas se cumplen siempre, sin base de datos."""

from datetime import date

import pytest

from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.enums.origen import Origen
from finanzas.domain.exceptions.concepto_vacio_exception import ConceptoVacioException
from finanzas.domain.exceptions.fecha_futura_exception import FechaFuturaException
from finanzas.domain.exceptions.importe_cero_exception import ImporteCeroException

HOY = date(2026, 10, 15)


def mov(**cambios) -> Movimiento:
    datos = {"hogar_id": 1, "cuenta_id": 10, "fecha": HOY, "importe": Dinero("-12.5"), "concepto": "Pan"}
    return Movimiento(**datos | cambios)


def test_invariantes():
    with pytest.raises(ImporteCeroException) as error:
        mov(importe=Dinero("0.001"))  # se redondea a 0,00: también es cero
    assert error.value.campo == "importe"  # la API lo enseñará en errors.importe
    with pytest.raises(ConceptoVacioException):
        mov(concepto="   ")


def test_etiquetas_normalizadas_y_origen():
    m = mov(etiquetas=[" Casa", "casa", "Mes", ""], origen="ticket")
    assert m.etiquetas == ["casa", "mes"] and m.origen is Origen.TICKET
    assert m.es_gasto and m.mes == Mes(2026, 10)


def test_registrar_no_admite_fechas_futuras_pero_un_extracto_si():
    with pytest.raises(FechaFuturaException):
        Movimiento.registrar(
            hoy=HOY, hogar_id=1, cuenta_id=1, fecha=date(2026, 10, 16), importe=Dinero(-1), concepto="x"
        )
    assert mov(fecha=date(2026, 10, 16), origen=Origen.EXTRACTO).fecha == date(2026, 10, 16)  # el banco manda


def test_modificar_es_todo_o_nada_y_devuelve_los_meses():
    m = mov()
    assert m.modificar(hoy=HOY, fecha=date(2026, 9, 30), concepto="Pan y leche") == {Mes(2026, 10), Mes(2026, 9)}
    assert (m.fecha, m.concepto) == (date(2026, 9, 30), "Pan y leche")
    with pytest.raises(ImporteCeroException):
        m.modificar(hoy=HOY, concepto="Otro", importe=Dinero(0))
    assert m.concepto == "Pan y leche"  # el concepto válido NO se ha aplicado: ni uno ni otro
    with pytest.raises(TypeError):
        m.modificar(hoy=HOY, hogar_id=2)  # el hogar no se cambia


def test_recategorizar_es_revisar():
    m = mov(revisado=False)
    m.modificar(hoy=HOY, **Movimiento.cambios_al_recategorizar(4))
    assert (m.categoria_id, m.revisado) == (4, True)


def test_auditoria_con_los_nombres_de_siempre():
    m = mov(id=3)
    assert str(m) == "2026-10-15 Pan -12.50"  # como el __str__ del modelo de Django
    assert m.datos_auditables()["importe"] == Dinero("-12.50") and "cuenta" in m.datos_auditables()
```

```python
# backend/finanzas/tests/domain/bo/test_categoria.py
"""El BO Categoria: dos niveles como mucho, sin base de datos (módulo 87)."""

import pytest

from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.exceptions.color_no_valido_exception import ColorNoValidoException
from finanzas.domain.exceptions.demasiados_niveles_exception import DemasiadosNivelesException


def cat(nombre, id, padre_id=None):
    return Categoria(hogar_id=1, nombre=nombre, id=id, padre_id=padre_id)


def test_color_y_nombre():
    with pytest.raises(ColorNoValidoException):
        Categoria(hogar_id=1, nombre="X", color="rojo")
    assert Categoria(hogar_id=1, nombre="  Ocio ").nombre == "Ocio"


def test_dos_niveles_como_mucho():
    comida, fruta, ocio = cat("Comida", 1), cat("Fruta", 2, padre_id=1), cat("Ocio", 3)
    ocio.colgar_de(comida, tiene_hijas=False)
    assert ocio.padre_id == 1
    with pytest.raises(DemasiadosNivelesException):
        cat("Manzanas", 4).colgar_de(fruta, tiene_hijas=False)  # el padre ya es subcategoría
    with pytest.raises(DemasiadosNivelesException):
        comida.colgar_de(cat("Casa", 5), tiene_hijas=True)  # Comida tiene hijas: serían tres niveles
    with pytest.raises(DemasiadosNivelesException):
        comida.colgar_de(comida, tiene_hijas=False)  # un ciclo
    ocio.colgar_de(None, tiene_hijas=False)
    assert ocio.es_raiz
```

```python
# backend/finanzas/tests/domain/bo/test_presupuesto.py
"""El BO Presupuesto: la alerta, sin base de datos (módulo 87)."""

from datetime import date

import pytest

from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.bo.presupuesto import Presupuesto
from finanzas.domain.exceptions.importe_no_positivo_exception import ImporteNoPositivoException


def test_presupuesto_alerta():
    p = Presupuesto(hogar_id=1, categoria_id=1, mes=date(2026, 10, 15), importe=Dinero("100"))
    assert p.mes == Mes(2026, 10)  # un presupuesto es de un MES, no de un día
    assert p.nueva_alerta(Dinero("-99.99")) is None  # por debajo y sin avisar: nada
    assert p.nueva_alerta(Dinero("-100")) is True  # justo el importe: superado
    p.alerta_enviada = True
    assert p.nueva_alerta(Dinero("-150")) is None  # ya avisado: no se repite
    assert p.nueva_alerta(Dinero("-20")) is False  # ha vuelto a estar por debajo: se rearma
    with pytest.raises(ImporteNoPositivoException):
        Presupuesto(1, 1, Mes(2026, 10), Dinero("0"))
```

`test_mes.py`, `test_actor.py`, `test_diferencias.py` y los de los *domain services* (`test_normalizacion.py`, `test_reordenar_categorias.py`, `test_categorias_por_defecto.py`) siguen la misma forma.

### 13.2 Los *fakes*: uno por interfaz

Lo que comparten los *fakes* de los *command repositories*: un diccionario por id, el id que pondría la base de datos y copias al entrar y al salir.

```python
# core/tests/fakes/almacen_en_memoria.py — lo que comparten los fakes de los command repositories (módulos 87 y 88)
import copy


def copia(bo):
    """Los fakes guardan y devuelven COPIAS: un test no puede cambiar el "almacén" por accidente."""
    return copy.deepcopy(bo)


class AlmacenEnMemoria:
    def __init__(self):
        self._datos: dict[int, object] = {}
        self._siguiente = 1

    def _asignar_id(self, bo) -> None:
        if bo.id is None:
            bo.id = self._siguiente
            self._siguiente += 1

    def todos(self) -> list:
        return [copia(b) for b in self._datos.values()]
```

Por eso un test puede recorrer `mundo.movimientos.todos()` y borrar cada uno con `eliminar(m)`: recibe copias, y el *fake* borra por id. Cada *fake* hereda de esta base y de su interfaz, como el *adapter* del ORM:

```python
# finanzas/tests/fakes/movimiento_command_repository_fake.py — IMovimientoCommandRepository en memoria (módulo 87)
from core.domain.exceptions.version_cambiada_exception import VersionCambiadaException
from core.tests.fakes.almacen_en_memoria import AlmacenEnMemoria, copia
from finanzas.domain.exceptions.movimiento_no_encontrado_exception import MovimientoNoEncontradoException
from finanzas.domain.repositories.i_movimiento_command_repository import IMovimientoCommandRepository


class MovimientoCommandRepositoryFake(AlmacenEnMemoria, IMovimientoCommandRepository):
    def obtener(self, hogar_id, movimiento_id):
        m = self._datos.get(movimiento_id)
        if m is None or m.hogar_id != hogar_id:
            raise MovimientoNoEncontradoException()
        return copia(m)

    def obtener_varios(self, hogar_id, ids):
        return [
            copia(self._datos[i]) for i in sorted(set(ids)) if i in self._datos and self._datos[i].hogar_id == hogar_id
        ]

    def guardar(self, movimiento):
        if movimiento.id is not None and movimiento.id not in self._datos:  # borrado entre obtener y guardar
            raise MovimientoNoEncontradoException()
        if (actual := self._datos.get(movimiento.id)) is not None:  # como el del ORM: sobre la versión leída
            if actual.version != movimiento.version:
                raise VersionCambiadaException()
            movimiento.version += 1
        self._asignar_id(movimiento)
        self._datos[movimiento.id] = copia(movimiento)

    def eliminar(self, movimiento):
        self._datos.pop(movimiento.id, None)

    def actualizar_en_bloque(self, hogar_id, ids, cambios):
        afectados = sorted(i for i in set(ids) if i in self._datos and self._datos[i].hogar_id == hogar_id)
        for i in afectados:
            for campo, valor in cambios.items():
                setattr(self._datos[i], campo, valor)
            self._datos[i].version += 1
        return afectados, {self._datos[i].mes for i in afectados}
```

```python
# finanzas/tests/fakes/presupuesto_command_repository_fake.py — IPresupuestoCommandRepository en memoria (módulo 87)
from core.domain.vo.dinero import Dinero
from core.tests.fakes.almacen_en_memoria import AlmacenEnMemoria, copia
from finanzas.domain.exceptions.presupuesto_duplicado_exception import PresupuestoDuplicadoException
from finanzas.domain.exceptions.presupuesto_no_encontrado_exception import PresupuestoNoEncontradoException
from finanzas.domain.repositories.i_presupuesto_command_repository import IPresupuestoCommandRepository
from finanzas.tests.fakes.categoria_command_repository_fake import CategoriaCommandRepositoryFake
from finanzas.tests.fakes.movimiento_command_repository_fake import MovimientoCommandRepositoryFake


class PresupuestoCommandRepositoryFake(AlmacenEnMemoria, IPresupuestoCommandRepository):
    def __init__(self, movimientos: MovimientoCommandRepositoryFake, categorias: CategoriaCommandRepositoryFake):
        super().__init__()
        self._movimientos, self._categorias = movimientos, categorias
        self.carrera_perdida = False  # simula que otro proceso cambia la alerta justo antes

    def obtener(self, hogar_id, presupuesto_id):
        p = self._datos.get(presupuesto_id)
        if p is None or p.hogar_id != hogar_id:
            raise PresupuestoNoEncontradoException()
        return copia(p)

    def guardar(self, presupuesto):
        if presupuesto.id is not None and presupuesto.id not in self._datos:  # borrado entre obtener y guardar, como el ORM
            raise PresupuestoNoEncontradoException()
        clave = (presupuesto.hogar_id, presupuesto.categoria_id, presupuesto.mes)
        if any((p.hogar_id, p.categoria_id, p.mes) == clave and p.id != presupuesto.id for p in self._datos.values()):
            raise PresupuestoDuplicadoException()
        self._asignar_id(presupuesto)
        self._datos[presupuesto.id] = copia(presupuesto)

    def eliminar(self, presupuesto):
        self._datos.pop(presupuesto.id, None)

    def con_gastado(self, hogar_id, meses):
        meses = set(meses)
        resultado = []
        for p in self._datos.values():
            if p.hogar_id != hogar_id or p.mes not in meses:
                continue
            categorias = {p.categoria_id} | {c.id for c in self._categorias.todos() if c.padre_id == p.categoria_id}
            gastado = sum(
                (
                    m.importe
                    for m in self._movimientos.todos()
                    if m.hogar_id == hogar_id and m.es_gasto and m.categoria_id in categorias and m.mes == p.mes
                ),
                Dinero.cero(),
            )
            resultado.append((copia(p), gastado))
        return resultado

    def cambiar_alerta(self, presupuesto_id, *, de, a):
        p = self._datos[presupuesto_id]
        if self.carrera_perdida:
            p.alerta_enviada = a  # el otro proceso ya lo ha hecho
        if p.alerta_enviada != de:
            return False
        p.alerta_enviada = a
        return True
```

```python
# core/tests/fakes/unidad_de_trabajo_fake.py — IUnidadDeTrabajo en memoria que deshace de verdad (módulo 87)
import copy

from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo


class UnidadDeTrabajoFake(IUnidadDeTrabajo):
    """Una transacción de verdad para los fakes: si el bloque falla, todo vuelve a como estaba."""

    def __init__(self, *participantes):
        self._participantes = participantes
        self._copias: list = []
        self.confirmadas = self.deshechas = 0

    def __enter__(self):
        # memo: los participantes que se apuntan entre sí (presupuestos → movimientos) siguen apuntándose al
        # MISMO objeto tras deshacer, no a una copia
        memo = {id(p): p for p in self._participantes}
        self._copias.append([copy.deepcopy(p.__dict__, memo.copy()) for p in self._participantes])

    def __exit__(self, tipo, *_):
        copias = self._copias.pop()
        if tipo is None:
            self.confirmadas += 1
            return None
        self.deshechas += 1
        for participante, copia in zip(self._participantes, copias, strict=True):
            participante.__dict__.update(copia)
        return None  # la excepción sigue su camino
```

- **Se portan como los de verdad en lo que importa a los *use cases***: devuelven copias (`almacen_en_memoria.py`: un test no puede cambiar el "almacén" por accidente), respetan "de este hogar", detectan duplicados como las *constraints*, borran en cascada las subcategorías y simulan el `UPDATE` condicional (`carrera_perdida`).
- **`UnidadDeTrabajoFake` deshace de verdad**: copia el estado de los participantes al entrar y lo restaura si sale una excepción. Sin eso, el test "si falla la auditoría no queda nada" no probaría nada.

> 🔎 **Al deshacer, la `UnidadDeTrabajoFake` no debe romper las referencias entre *fakes*.** El *fake* de presupuestos guarda una referencia al de movimientos (para calcular lo gastado), y el de cuentas del ejercicio 1, otra. Un `copy.deepcopy(p.__dict__)` copiaría también **esos** objetos y, al restaurar, el de presupuestos apuntaría a una copia congelada: los movimientos creados después del *rollback* no contarían. El `memo` de `deepcopy` le dice "estos objetos no se copian". Sin él, `test_tras_deshacer_los_fakes_siguen_conectados` (en `tests/fakes/test_unidad_de_trabajo_fake.py`) falla con `Dinero('0.00') == Dinero('-500.00')`. Moraleja: **un *fake* es código, y también tiene tests**.

`mundo.py` monta todos los *fakes* y todos los *use cases*, como `container.py` en memoria:

```python
# backend/finanzas/tests/fakes/mundo.py
"""Todos los fakes y todos los use cases montados con ellos: lo que hace infrastructure/container.py, en memoria
(módulo 87).

Los fakes son la segunda implementación de cada interfaz. Se portan como los de verdad en lo que importa a los use
cases (ids, "de este hogar", duplicados, UPDATE condicional, transacción que se deshace). Que lo hagan igual lo
comprueban los contract tests de tests/infrastructure/database/repositories/, con los dos repositorios y los
mismos tests.
"""

from datetime import date

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from core.tests.fakes.auditoria_fake import AuditoriaFake
from core.tests.fakes.publicador_eventos_fake import PublicadorEventosFake
from core.tests.fakes.reloj_fake import RelojFake
from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake
from finanzas.application.comprobar_presupuestos_use_case.comprobar_presupuestos_use_case import (
    ComprobarPresupuestosUseCase,
)
from finanzas.application.crear_categoria_use_case.crear_categoria_use_case import CrearCategoriaUseCase
from finanzas.application.crear_categorias_por_defecto_use_case.crear_categorias_por_defecto_use_case import (
    CrearCategoriasPorDefectoUseCase,
)
from finanzas.application.crear_presupuesto_use_case.crear_presupuesto_use_case import CrearPresupuestoUseCase
from finanzas.application.eliminar_categoria_use_case.eliminar_categoria_use_case import EliminarCategoriaUseCase
from finanzas.application.eliminar_movimiento_use_case.eliminar_movimiento_use_case import EliminarMovimientoUseCase
from finanzas.application.eliminar_presupuesto_use_case.eliminar_presupuesto_use_case import (
    EliminarPresupuestoUseCase,
)
from finanzas.application.modificar_categoria_use_case.modificar_categoria_use_case import ModificarCategoriaUseCase
from finanzas.application.modificar_movimiento_use_case.modificar_movimiento_use_case import (
    ModificarMovimientoUseCase,
)
from finanzas.application.modificar_presupuesto_use_case.modificar_presupuesto_use_case import (
    ModificarPresupuestoUseCase,
)
from finanzas.application.recategorizar_movimientos_use_case.recategorizar_movimientos_use_case import (
    RecategorizarMovimientosUseCase,
)
from finanzas.application.registrar_movimiento_use_case.registrar_movimiento_use_case import (
    RegistrarMovimientoUseCase,
)
from finanzas.application.reordenar_categorias_use_case.reordenar_categorias_use_case import (
    ReordenarCategoriasUseCase,
)
from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.bo.presupuesto import Presupuesto
from finanzas.tests.fakes.categoria_command_repository_fake import CategoriaCommandRepositoryFake
from finanzas.tests.fakes.cuenta_command_repository_fake import CuentaCommandRepositoryFake
from finanzas.tests.fakes.movimiento_command_repository_fake import MovimientoCommandRepositoryFake
from finanzas.tests.fakes.presupuesto_command_repository_fake import PresupuestoCommandRepositoryFake
from finanzas.tests.fakes.reconocedor_comercios_fake import ReconocedorComerciosFake

HOY = date(2026, 10, 15)
OCTUBRE = Mes(2026, 10)
HOGAR, OTRO_HOGAR = 1, 2


def actor(rol: Rol = Rol.MIEMBRO, usuario_id: int = 7) -> Actor:
    return Actor(usuario_id=usuario_id, rol=rol)


class Mundo:
    def __init__(self):
        self.movimientos = MovimientoCommandRepositoryFake()
        self.cuentas = CuentaCommandRepositoryFake((HOGAR, 10), (OTRO_HOGAR, 20))
        self.categorias = CategoriaCommandRepositoryFake()
        self.presupuestos = PresupuestoCommandRepositoryFake(self.movimientos, self.categorias)
        self.comercios = ReconocedorComerciosFake(hogar_id=HOGAR, mercadona=100)
        self.auditoria = AuditoriaFake()
        self.eventos = PublicadorEventosFake()
        self.uow = UnidadDeTrabajoFake(
            self.movimientos, self.categorias, self.presupuestos, self.auditoria, self.eventos
        )
        comun = {"eventos": self.eventos, "uow": self.uow}
        repos = {"movimientos": self.movimientos, "categorias": self.categorias}
        reloj = {"reloj": RelojFake(HOY)}
        self.registrar = RegistrarMovimientoUseCase(
            **repos, cuentas=self.cuentas, comercios=self.comercios, auditoria=self.auditoria, **comun, **reloj
        )
        self.modificar = ModificarMovimientoUseCase(
            **repos, cuentas=self.cuentas, auditoria=self.auditoria, **comun, **reloj
        )
        self.eliminar = EliminarMovimientoUseCase(movimientos=self.movimientos, auditoria=self.auditoria, **comun)
        self.recategorizar = RecategorizarMovimientosUseCase(**repos, auditoria=self.auditoria, **comun)
        cats = {"categorias": self.categorias, **comun}
        self.crear_categoria = CrearCategoriaUseCase(**cats)
        self.modificar_categoria = ModificarCategoriaUseCase(**cats)
        self.eliminar_categoria = EliminarCategoriaUseCase(**cats, auditoria=self.auditoria)
        self.reordenar = ReordenarCategoriasUseCase(**cats)
        self.por_defecto = CrearCategoriasPorDefectoUseCase(categorias=self.categorias, uow=self.uow)
        pres = {"presupuestos": self.presupuestos, "categorias": self.categorias, **comun}
        self.crear_presupuesto = CrearPresupuestoUseCase(**pres)
        self.modificar_presupuesto = ModificarPresupuestoUseCase(**pres)
        self.eliminar_presupuesto = EliminarPresupuestoUseCase(presupuestos=self.presupuestos, **comun)
        self.comprobar = ComprobarPresupuestosUseCase(presupuestos=self.presupuestos, **comun)

    # ── Datos de partida (sin pasar por los use cases: así un test prueba UN use case) ──
    def categoria(self, nombre="Súper", hogar_id=HOGAR, padre: Categoria | None = None) -> Categoria:
        c = Categoria(hogar_id=hogar_id, nombre=nombre, padre_id=padre.id if padre else None)
        self.categorias.guardar(c)
        return c

    def movimiento(self, importe="-10", fecha=HOY, hogar_id=HOGAR, categoria: Categoria | None = None, **extra):
        m = Movimiento(
            hogar_id=hogar_id,
            cuenta_id=10 if hogar_id == HOGAR else 20,
            fecha=fecha,
            importe=Dinero(importe),
            concepto=extra.pop("concepto", "Compra"),
            categoria_id=categoria.id if categoria else None,
            **extra,
        )
        self.movimientos.guardar(m)
        return m

    def presupuesto(self, categoria: Categoria, importe="100", mes=OCTUBRE) -> Presupuesto:
        p = Presupuesto(HOGAR, categoria.id, mes, Dinero(importe))
        self.presupuestos.guardar(p)
        return p

    def limpiar_registros(self):
        self.eventos.publicados.clear()
        self.auditoria.registros.clear()
```

Sus métodos (`categoria()`, `movimiento()`, `presupuesto()`) preparan datos **sin** pasar por los *use cases*: así cada test prueba uno solo. El resto de *fakes* (`cuenta_…`, `categoria_…`, `reconocedor_comercios_fake.py`, `auditoria_fake.py`, `publicador_eventos_fake.py`, `reloj_fake.py`) tienen la misma forma.

### 13.3 *Use cases*: un archivo por *use case*

```python
# backend/finanzas/tests/application/conftest.py
import pytest

from finanzas.tests.fakes.mundo import Mundo


@pytest.fixture
def mundo():
    """Los use cases montados con fakes: sin base de datos, sin HTTP, en milisegundos (módulo 87)."""
    return Mundo()
```

```python
# backend/finanzas/tests/application/test_registrar_movimiento_use_case.py
"""RegistrarMovimientoUseCase con los fakes (módulo 87).

Lo que se prueba aquí es la ORQUESTACIÓN: quién puede, qué se guarda, qué se audita, qué se publica y que todo
vaya en una transacción. Que el ORM, la API o el outbox funcionen es cosa de tests/infrastructure.
"""

from datetime import date
from decimal import Decimal

import pytest

from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.domain.events.movimiento_registrado_event import MovimientoRegistradoEvent
from finanzas.domain.exceptions.categoria_no_encontrada_exception import CategoriaNoEncontradaException
from finanzas.domain.exceptions.cuenta_no_encontrada_exception import CuentaNoEncontradaException
from finanzas.domain.exceptions.fecha_futura_exception import FechaFuturaException
from finanzas.tests.fakes.mundo import HOGAR, HOY, actor


def registrar(mundo, rol=Rol.MIEMBRO, **cambios):
    datos = {"cuenta_id": 10, "fecha": HOY, "importe": Decimal("-30"), "concepto": "MERCADONA SA 0042"}
    return mundo.registrar.ejecutar(RegistrarMovimientoInputDTO(hogar_id=HOGAR, actor=actor(rol), **datos | cambios))


def test_registrar_guarda_audita_y_publica_en_una_transaccion(mundo):
    m = registrar(mundo, etiquetas=["Casa ", "casa"])

    [guardado] = mundo.movimientos.todos()
    assert (guardado.id, guardado.comercio_id, guardado.etiquetas) == (m.id, 100, ["casa"])  # Mercadona reconocido
    assert guardado.creado_por_id == 7
    assert mundo.auditoria.registros == [(Accion.CREAR, "finanzas.movimiento", m.id, 7, {})]
    assert [type(e) for e in mundo.eventos.publicados] == [MovimientoRegistradoEvent]
    assert mundo.uow.confirmadas == 1


@pytest.mark.parametrize(
    "cambios, error",
    [
        ({"cuenta_id": 20}, CuentaNoEncontradaException),  # la cuenta 20 es de OTRO hogar
        ({"categoria_id": 999}, CategoriaNoEncontradaException),
        ({"fecha": date(2026, 10, 16)}, FechaFuturaException),
    ],
)
def test_registrar_rechaza_y_no_deja_nada(mundo, cambios, error):
    with pytest.raises(error) as e:
        registrar(mundo, **cambios)
    assert e.value.campo  # todos son errores de un campo del formulario (400 en la API)
    assert mundo.movimientos.todos() == [] and mundo.eventos.publicados == [] and mundo.auditoria.registros == []


def test_un_lector_no_puede_registrar(mundo):
    with pytest.raises(SinPermisoException):
        registrar(mundo, rol=Rol.LECTOR)
    assert mundo.uow.confirmadas == mundo.uow.deshechas == 0  # ni siquiera abre la transacción


def test_si_falla_la_auditoria_no_queda_ni_movimiento_ni_evento(mundo):
    mundo.auditoria.fallar = True
    with pytest.raises(RuntimeError):
        registrar(mundo)
    assert mundo.uow.deshechas == 1
    assert mundo.movimientos.todos() == [] and mundo.eventos.publicados == []  # todo o nada (módulo 85)
```

```python
# backend/finanzas/tests/application/test_comprobar_presupuestos_use_case.py
"""ComprobarPresupuestosUseCase con los fakes (módulos 76 y 87)."""

from core.domain.vo.dinero import Dinero
from finanzas.application.comprobar_presupuestos_use_case.dtos.comprobar_presupuestos_input_dto import (
    ComprobarPresupuestosInputDTO,
)
from finanzas.domain.events.presupuesto_superado_event import PresupuestoSuperadoEvent
from finanzas.tests.fakes.mundo import HOGAR, OCTUBRE

OCTUBRE_DEL_HOGAR = ComprobarPresupuestosInputDTO(HOGAR, (OCTUBRE,))


def test_comprobar_avisa_una_vez_cuenta_subcategorias_y_se_rearma(mundo):
    super_ = mundo.categoria("Súper")
    fruta = mundo.categoria("Fruta", padre=super_)
    p = mundo.presupuesto(super_, importe="100")
    mundo.movimiento(importe="-70", categoria=super_)
    assert mundo.comprobar.ejecutar(OCTUBRE_DEL_HOGAR) == []

    mundo.movimiento(importe="-40", categoria=fruta)  # la subcategoría cuenta
    [superado] = mundo.comprobar.ejecutar(OCTUBRE_DEL_HOGAR)
    assert superado.id == p.id
    assert mundo.eventos.publicados == [PresupuestoSuperadoEvent(p.id, Dinero("-110"))]
    assert mundo.comprobar.ejecutar(OCTUBRE_DEL_HOGAR) == []  # ya avisado

    for m in mundo.movimientos.todos():
        mundo.movimientos.eliminar(m)
    mundo.comprobar.ejecutar(OCTUBRE_DEL_HOGAR)
    assert mundo.presupuestos.obtener(HOGAR, p.id).alerta_enviada is False  # rearmado


def test_si_otro_proceso_se_adelanta_solo_avisa_el(mundo):
    super_ = mundo.categoria("Súper")
    mundo.presupuesto(super_, importe="10")
    mundo.movimiento(importe="-50", categoria=super_)
    mundo.presupuestos.carrera_perdida = True  # el UPDATE condicional no encuentra la fila "sin avisar"
    assert mundo.comprobar.ejecutar(OCTUBRE_DEL_HOGAR) == [] and mundo.eventos.publicados == []
```

Lo que prueban es la **orquestación**: quién puede, qué se guarda, qué se audita (con los cambios exactos), qué eventos salen, que todo vaya en una transacción y que un fallo no deje nada. Sin HTTP, sin JWT, sin PostgreSQL:
```text
core/tests/domain/services/test_diferencias.py .                                                       [  1%]
core/tests/domain/services/test_normalizacion.py ...                                                   [  7%]
core/tests/domain/vo/test_actor.py .                                                                   [  9%]
core/tests/domain/vo/test_dinero.py ........                                                           [ 23%]
core/tests/domain/vo/test_mes.py ...                                                                   [ 29%]
finanzas/tests/domain/bo/test_categoria.py ..                                                          [ 32%]
finanzas/tests/domain/bo/test_movimiento.py ......                                                     [ 43%]
finanzas/tests/domain/bo/test_presupuesto.py .                                                         [ 45%]
finanzas/tests/domain/services/test_categorias_por_defecto.py .                                        [ 47%]
finanzas/tests/domain/services/test_reordenar_categorias.py .                                          [ 49%]
finanzas/tests/application/test_comprobar_presupuestos_use_case.py ..                                  [ 52%]
finanzas/tests/application/test_crear_categoria_use_case.py ..                                         [ 56%]
finanzas/tests/application/test_crear_categorias_por_defecto_use_case.py .                             [ 58%]
finanzas/tests/application/test_crear_presupuesto_use_case.py .                                        [ 60%]
finanzas/tests/application/test_eliminar_categoria_use_case.py .                                       [ 61%]
finanzas/tests/application/test_eliminar_movimiento_use_case.py .                                      [ 63%]
finanzas/tests/application/test_eliminar_presupuesto_use_case.py .                                     [ 65%]
finanzas/tests/application/test_modificar_categoria_use_case.py .                                      [ 67%]
finanzas/tests/application/test_modificar_movimiento_use_case.py ....                                  [ 74%]
finanzas/tests/application/test_modificar_presupuesto_use_case.py .                                    [ 76%]
finanzas/tests/application/test_recategorizar_movimientos_use_case.py .....                            [ 85%]
finanzas/tests/application/test_registrar_movimiento_use_case.py .......                               [ 98%]
finanzas/tests/fakes/test_unidad_de_trabajo_fake.py .                                                  [100%]

============================================= 55 passed in 0.54s =============================================
```

Ejecutados con `DATABASE_URL=postgres://nadie:nada@localhost:1/no_existe`: pytest-django ni siquiera intenta conectar, porque ningún test pide la base de datos (y si uno la tocara sin pedirla, pytest-django lo pararía con *"Database access not allowed"*). Para comparar: en el módulo 85, los 68 tests de finanzas necesitaban PostgreSQL, incluido `test_normalizar`; estos 55 (39 de finanzas y 16 del *shared kernel*) no la necesitan y corren en medio segundo.

Un test cuenta una historia, y a veces la historia cruza dos *use cases*: reordenar tras eliminar una categoría se prueba en `test_eliminar_categoria_use_case.py`, y la jerarquía al modificar, junto a la de crear, en `test_crear_categoria_use_case.py`. Los *use cases* de consulta (§7.6) no tienen test aquí: solo exigen el rol y traducen un *read model*; lo que importa de ellos (filtros, paginación, la forma del JSON) se prueba con PostgreSQL desde la API, en `tests/infrastructure/` (§13.5).

### 13.4 *Contract tests*

```python
# backend/finanzas/tests/infrastructure/database/repositories/test_command_repositories.py
"""Contract tests (módulo 87): los MISMOS tests contra el command repository del ORM y contra el fake de memoria.

Los tests de los use cases se fían de los fakes. Si un fake se porta distinto que el de verdad (no detecta un
duplicado, devuelve movimientos de otro hogar…), esos tests mienten. Aquí se comprueba que no.
"""

from dataclasses import dataclass
from datetime import date

import pytest

from conftest import CuentaFactory
from core.domain.vo.dinero import Dinero
from core.domain.vo.mes import Mes
from finanzas.domain.bo.categoria import Categoria
from finanzas.domain.bo.movimiento import Movimiento
from finanzas.domain.bo.presupuesto import Presupuesto
from finanzas.domain.exceptions.categoria_duplicada_exception import CategoriaDuplicadaException
from finanzas.domain.exceptions.categoria_no_encontrada_exception import CategoriaNoEncontradaException
from finanzas.domain.exceptions.movimiento_no_encontrado_exception import MovimientoNoEncontradoException
from finanzas.domain.exceptions.presupuesto_duplicado_exception import PresupuestoDuplicadoException
from finanzas.infrastructure.database.repositories.categoria_command_repository_orm import (
    CategoriaCommandRepositoryORM,
)
from finanzas.infrastructure.database.repositories.movimiento_command_repository_orm import (
    MovimientoCommandRepositoryORM,
)
from finanzas.infrastructure.database.repositories.presupuesto_command_repository_orm import (
    PresupuestoCommandRepositoryORM,
)
from finanzas.tests.fakes.categoria_command_repository_fake import CategoriaCommandRepositoryFake
from finanzas.tests.fakes.movimiento_command_repository_fake import MovimientoCommandRepositoryFake
from finanzas.tests.fakes.mundo import HOGAR, OTRO_HOGAR
from finanzas.tests.fakes.presupuesto_command_repository_fake import PresupuestoCommandRepositoryFake

OCTUBRE = Mes(2026, 10)


@dataclass
class Entorno:
    movimientos: object
    categorias: object
    presupuestos: object
    hogar: int
    otro_hogar: int
    cuenta: int
    cuenta_ajena: int


@pytest.fixture(params=["memoria", "orm"])
def entorno(request) -> Entorno:
    if request.param == "memoria":
        movimientos, categorias = MovimientoCommandRepositoryFake(), CategoriaCommandRepositoryFake()
        presupuestos = PresupuestoCommandRepositoryFake(movimientos, categorias)
        return Entorno(movimientos, categorias, presupuestos, HOGAR, OTRO_HOGAR, 10, 20)
    request.getfixturevalue("db")
    cuenta, ajena = CuentaFactory(), CuentaFactory()
    return Entorno(
        MovimientoCommandRepositoryORM(),
        CategoriaCommandRepositoryORM(),
        PresupuestoCommandRepositoryORM(),
        cuenta.hogar_id,
        ajena.hogar_id,
        cuenta.pk,
        ajena.pk,
    )


def movimiento(e: Entorno, *, ajeno=False, **extra) -> Movimiento:
    m = Movimiento(
        hogar_id=e.otro_hogar if ajeno else e.hogar,
        cuenta_id=e.cuenta_ajena if ajeno else e.cuenta,
        fecha=extra.pop("fecha", date(2026, 10, 5)),
        importe=Dinero(extra.pop("importe", "-12.5")),
        concepto="Pan",
        **extra,
    )
    e.movimientos.guardar(m)
    return m


def categoria(e: Entorno, nombre: str, padre: Categoria | None = None) -> Categoria:
    c = Categoria(hogar_id=e.hogar, nombre=nombre, padre_id=padre.id if padre else None)
    e.categorias.guardar(c)
    return c


def test_movimiento_ida_y_vuelta(entorno):
    m = movimiento(entorno, etiquetas=["Casa"])
    assert m.id is not None
    leido = entorno.movimientos.obtener(entorno.hogar, m.id)
    assert (leido.importe, leido.etiquetas, leido.fecha) == (Dinero("-12.50"), ["casa"], date(2026, 10, 5))
    leido.modificar(hoy=date(2026, 10, 31), concepto="Pan y leche")
    entorno.movimientos.guardar(leido)
    assert entorno.movimientos.obtener(entorno.hogar, m.id).concepto == "Pan y leche"


def test_movimiento_de_otro_hogar_o_borrado(entorno):
    ajeno = movimiento(entorno, ajeno=True)
    with pytest.raises(MovimientoNoEncontradoException):
        entorno.movimientos.obtener(entorno.hogar, ajeno.id)
    m = movimiento(entorno)
    entorno.movimientos.eliminar(m)
    with pytest.raises(MovimientoNoEncontradoException):
        entorno.movimientos.obtener(entorno.hogar, m.id)


def test_actualizar_en_bloque_solo_del_hogar(entorno):
    mios = [movimiento(entorno, fecha=date(2026, 9, 1)), movimiento(entorno, fecha=date(2026, 10, 1))]
    ajeno = movimiento(entorno, ajeno=True)
    c = categoria(entorno, "Súper")
    ids, meses = entorno.movimientos.actualizar_en_bloque(
        entorno.hogar, [m.id for m in mios] + [ajeno.id], {"categoria_id": c.id, "revisado": True}
    )
    assert ids == sorted(m.id for m in mios) and meses == {Mes(2026, 9), Mes(2026, 10)}
    assert entorno.movimientos.obtener(entorno.otro_hogar, ajeno.id).categoria_id is None


def test_categorias_duplicadas_y_jerarquia(entorno):
    hogar = categoria(entorno, "Hogar")
    categoria(entorno, "Luz", padre=hogar)
    with pytest.raises(CategoriaDuplicadaException):
        categoria(entorno, "Luz", padre=hogar)
    with pytest.raises(CategoriaDuplicadaException):  # en la raíz también (nulls_distinct=False en la BD)
        categoria(entorno, "Hogar")
    categoria(entorno, "Luz")  # mismo nombre en otro nivel: sí
    assert entorno.categorias.tiene_hijas(hogar.id) is True
    with pytest.raises(CategoriaNoEncontradaException):
        entorno.categorias.obtener(entorno.otro_hogar, hogar.id)


def test_crear_varias_les_pone_id(entorno):
    nuevas = [Categoria(hogar_id=entorno.hogar, nombre=n) for n in ("A", "B")]
    entorno.categorias.crear_varias(nuevas)
    assert all(c.id for c in nuevas) and {c.nombre for c in entorno.categorias.del_hogar(entorno.hogar)} == {"A", "B"}


def test_presupuestos_gastado_duplicado_y_alerta_condicional(entorno):
    super_ = categoria(entorno, "Súper")
    fruta = categoria(entorno, "Fruta", padre=super_)
    movimiento(entorno, importe="-30", categoria_id=super_.id)
    movimiento(entorno, importe="-20", categoria_id=fruta.id, fecha=date(2026, 10, 31))
    movimiento(entorno, importe="-99", categoria_id=fruta.id, fecha=date(2026, 11, 1))  # otro mes
    movimiento(entorno, importe="500", categoria_id=super_.id)  # un ingreso no es gasto
    p = Presupuesto(entorno.hogar, super_.id, OCTUBRE, Dinero("100"))
    entorno.presupuestos.guardar(p)
    with pytest.raises(PresupuestoDuplicadoException):
        entorno.presupuestos.guardar(Presupuesto(entorno.hogar, super_.id, OCTUBRE, Dinero("5")))

    [(leido, gastado)] = entorno.presupuestos.con_gastado(entorno.hogar, [OCTUBRE])
    assert (leido.id, gastado) == (p.id, Dinero("-50"))
    assert entorno.presupuestos.cambiar_alerta(p.id, de=False, a=True) is True
    assert entorno.presupuestos.cambiar_alerta(p.id, de=False, a=True) is False  # ya no está "sin avisar"


def test_un_duplicado_no_rompe_la_transaccion(entorno):
    # Con el ORM, guardar dentro de un savepoint: tras el IntegrityError se puede seguir usando la conexión
    categoria(entorno, "Ocio")
    with pytest.raises(CategoriaDuplicadaException):
        categoria(entorno, "Ocio")
    assert categoria(entorno, "Viajes").id is not None
```

Un *fixture* con `params=["memoria", "orm"]`: cada test corre **dos veces**, contra el *fake* y contra el *command repository* del ORM con PostgreSQL. `test_un_duplicado_no_rompe_la_transaccion` solo tiene sentido con el ORM (el *savepoint* de `guardar_fila`), pero pasa en los dos: el contrato es "tras un duplicado, se puede seguir guardando". La variante `memoria` no debe tocar PostgreSQL, así que el *fixture* no declara `db` como parámetro: lo pide solo en la rama `orm`, con `request.getfixturevalue("db")` (pedir un *fixture* por su nombre en tiempo de ejecución).

### 13.5 La API: las reglas, y que todo sigue igual

```python
# backend/finanzas/tests/infrastructure/api/v1/test_reglas_api.py
"""Las reglas del dominio, vistas desde la API (módulo 87): el refactor conserva lo que la API ya hacía.

Cada regla responde con su error del formulario (400 con su campo), nunca con un 500; la jerarquía de
categorías no se rompe; y los efectos de un cambio (el dashboard, la alerta del mes de antes) llegan igual.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.cache import cache

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
from core.models import RegistroAuditoria
from finanzas.models import Presupuesto

pytestmark = pytest.mark.django_db


def url(hogar, recurso):
    return f"/api/v1/hogares/{hogar.pk}/{recurso}/"


@pytest.fixture
def admin(hogar_con_roles, cliente):
    hogar, roles = hogar_con_roles
    return hogar, cliente(roles["admin"])


def errores(respuesta) -> dict:
    assert respuesta.status_code == 400, respuesta.content
    return respuesta.json()["errors"]


def test_las_constraints_llegan_como_errores_del_formulario(admin):
    hogar, c = admin
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    CuentaFactory(hogar=hogar, nombre="Común")
    Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=10)

    pres = url(hogar, "presupuestos")
    assert "importe" in errores(c.post(pres, {"categoria": comida.pk, "mes": "2026-11-01", "importe": "0"}))
    assert "categoria" in errores(c.post(pres, {"categoria": comida.pk, "mes": "2026-10-15", "importe": "20"}))
    assert "nombre" in errores(c.post(url(hogar, "cuentas"), {"nombre": "Común"}))
    assert "nombre" in errores(c.post(url(hogar, "categorias"), {"nombre": "Comida"}))
    assert errores(c.post(url(hogar, "categorias"), {"nombre": "X", "color": "rojo"})) == {
        "color": ["El color debe tener el formato #rrggbb."]
    }


def test_la_jerarquia_de_categorias_no_se_rompe(admin):
    hogar, c = admin
    comida = CategoriaFactory(hogar=hogar, nombre="Comida")
    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
    CategoriaFactory(hogar=hogar, nombre="Cine", padre=ocio)
    cats = url(hogar, "categorias")

    assert "padre" in errores(c.patch(f"{cats}{comida.pk}/", {"padre": comida.pk}))  # madre de sí misma
    assert "padre" in errores(c.patch(f"{cats}{ocio.pk}/", {"padre": comida.pk}))  # Comida › Ocio › Cine
    fruta = c.post(cats, {"nombre": "Fruta", "padre": comida.pk}).json()
    assert errores(c.post(cats, {"nombre": "Manzanas", "padre": fruta["id"]})) == {
        "padre": ["Solo se permiten dos niveles de categorías."]  # el mensaje de siempre
    }


def test_crear_un_presupuesto_devuelve_lo_gastado(admin):
    hogar, c = admin
    comida = CategoriaFactory(hogar=hogar)
    MovimientoFactory(cuenta=CuentaFactory(hogar=hogar), categoria=comida, fecha=date(2026, 10, 3), importe=-25)
    r = c.post(url(hogar, "presupuestos"), {"categoria": comida.pk, "mes": "2026-10-20", "importe": "100"})
    assert r.status_code == 201
    assert (r.json()["mes"], r.json()["gastado"], r.json()["porcentaje"]) == ("2026-10-01", "-25.00", 25)


def test_borrar_un_presupuesto_invalida_el_dashboard(admin, django_capture_on_commit_callbacks):
    hogar, c = admin
    comida = CategoriaFactory(hogar=hogar)
    p = Presupuesto.objects.create(hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=10)
    dashboard = url(hogar, "dashboard")
    assert len(c.get(dashboard, {"mes": "2026-10"}).json()["presupuestos"]) == 1
    with django_capture_on_commit_callbacks(execute=True):
        assert c.delete(f"{url(hogar, 'presupuestos')}{p.pk}/").status_code == 204
    assert c.get(dashboard, {"mes": "2026-10"}).json()["presupuestos"] == []


def test_cambiar_la_fecha_de_mes_rearma_la_alerta_del_mes_viejo(admin, django_capture_on_commit_callbacks):
    hogar, c = admin
    comida = CategoriaFactory(hogar=hogar)
    p = Presupuesto.objects.create(
        hogar=hogar, categoria=comida, mes=date(2026, 10, 1), importe=100, alerta_enviada=True
    )
    gasto = MovimientoFactory(
        cuenta=CuentaFactory(hogar=hogar), categoria=comida, fecha=date(2026, 10, 5), importe=-150
    )
    cache.clear()  # las comprobaciones se agrupan 10 s (core/agrupar.py)
    with django_capture_on_commit_callbacks(execute=True):
        # era de septiembre
        r = c.patch(
            f"{url(hogar, 'movimientos')}{gasto.pk}/",
            {"fecha": "2026-09-28"},
            headers={"If-Match": f'"{gasto.version}"'},
        )
    assert r.status_code == 200
    p.refresh_from_db()
    assert p.alerta_enviada is False  # octubre ya no está superado: si se vuelve a superar, se volverá a avisar


def test_la_auditoria_de_una_modificacion_es_la_de_siempre(admin):
    hogar, c = admin
    m = MovimientoFactory(cuenta=CuentaFactory(hogar=hogar), importe=Decimal("-10.00"), concepto="Cena")
    c.patch(
        f"{url(hogar, 'movimientos')}{m.pk}/",
        {"importe": "-11", "concepto": "Cena de cumpleaños"},
        headers={"If-Match": f'"{m.version}"'},
    )
    registro = RegistroAuditoria.objects.get(accion="modificar")
    assert registro.cambios == {"importe": ["-10.00", "-11.00"], "concepto": ["Cena", "Cena de cumpleaños"]}
    assert registro.representacion == f"{m.fecha} Cena de cumpleaños -11.00" and registro.objeto == m


def test_la_tarea_conserva_su_nombre():
    from finanzas.infrastructure.tasks.comprobar_presupuestos_task import comprobar_presupuestos_tarea

    # el nombre que tenía en finanzas/tasks.py (módulo 76): los mensajes ya encolados lo siguen encontrando
    assert comprobar_presupuestos_tarea.name == "finanzas.tasks.comprobar_presupuestos_tarea"
```

Es el archivo de §1.2: son ***characterization tests***. Copiado al código del módulo 85, pasa entero salvo el del nombre de la *task* (que importa el módulo nuevo); en el 87, entero. Fijan que el refactor no cambia lo que ven el *frontend* (errores con su campo, `gastado`, el *dashboard*, las alertas) ni el personal de soporte (`test_la_auditoria_de_una_modificacion_es_la_de_siempre`).

El *query service* del *dashboard* se prueba solo, con PostgreSQL (los datos de partida, en `tests/infrastructure/conftest.py`, los comparten este test y los de la *view*):

```python
# backend/finanzas/tests/infrastructure/database/repositories/test_dashboard_query_service_orm.py
"""El query service del dashboard con PostgreSQL (módulos 77 y 87): los números de un mes."""

from datetime import date
from decimal import Decimal

import pytest

from core.domain.vo.mes import Mes
from finanzas.domain.repositories.queries.dashboard_query import DashboardQuery
from finanzas.infrastructure.database.repositories.dashboard_query_service_orm import DashboardQueryServiceORM

pytestmark = pytest.mark.django_db
OCT = date(2026, 10, 1)


def test_calculo_del_mes(datos):
    hogar, _, comida, ocio = datos

    d = DashboardQueryServiceORM().resumen(DashboardQuery(hogar.pk, Mes.de(OCT)))  # un read model: atributos

    assert (d.gastos, d.ingresos, d.balance) == (Decimal("37.50"), Decimal("1000.00"), Decimal("962.50"))
    assert d.gastos_mes_anterior == Decimal("30.00") and d.variacion == Decimal("25.0")
    # la subcategoría Fruta suma en Comida
    assert [(c.nombre, c.total) for c in d.por_categoria] == [
        ("Ocio", Decimal("20")),
        ("Comida", Decimal("17.50")),
    ]
    assert [(f.fecha.day, f.gasto, f.acumulado) for f in d.acumulado] == [
        (1, Decimal("15.00"), Decimal("15.00")),
        (3, Decimal("20.00"), Decimal("35.00")),
        (7, Decimal("2.50"), Decimal("37.50")),
    ]
    assert len(d.evolucion) == 12 and d.evolucion[0].mes == date(2025, 11, 1)
    assert d.evolucion[0].gastos == 0 and d.evolucion[-2].gastos == Decimal("30.00")
    top = d.top_comercios[0]
    assert (top.nombre, top.total, top.veces) == ("Mercadona", Decimal("15.00"), 2)
    assert [(p.categoria, p.importe, p.gastado, p.porcentaje) for p in d.presupuestos] == [
        ("Comida", Decimal("10.00"), Decimal("17.50"), 175)
    ]
    assert d.pendientes_revision == 1
```

### 13.6 Dos peticiones a la vez

Las carreras no se ven con *fakes* (en memoria no hay otra petición) ni con un test normal (una sola conexión). Hace falta PostgreSQL de verdad, `transaction=True` (cada hilo, su conexión y sus *commits*) y un retraso en el hueco entre leer y escribir para que la carrera salga **siempre**, no una vez de cada cien:

```python
# backend/finanzas/tests/infrastructure/test_concurrencia.py
"""Lo que se decide LEYENDO y se escribe después, con dos peticiones a la vez (módulos 87 y 88). Con PostgreSQL de verdad
y dos hilos, cada uno con su conexión; un retraso en el hueco entre leer y escribir hace que la carrera salga siempre.

La regla de los dos niveles de categorías (el padre es raíz, la que se cuelga no tiene hijas): dos peticiones a la vez
la cumplirían cada una con lo que leyó y dejarían tres niveles entre las dos. El repositorio bloquea el árbol del
hogar hasta el commit (bloquear_arbol)."""

import threading
import time

import pytest
from django.db import connection

from conftest import CategoriaFactory, HogarFactory
from finanzas.application.modificar_categoria_use_case.dtos.modificar_categoria_input_dto import (
    ModificarCategoriaInputDTO,
)
from finanzas.domain.exceptions.demasiados_niveles_exception import DemasiadosNivelesException
from finanzas.infrastructure import container
from finanzas.infrastructure.database.models.categoria_model import Categoria as CategoriaModel
from finanzas.infrastructure.database.repositories.categoria_command_repository_orm import (
    CategoriaCommandRepositoryORM,
)
from finanzas.tests.fakes.mundo import actor


@pytest.mark.django_db(transaction=True)
def test_dos_cambios_de_padre_a_la_vez_no_dejan_tres_niveles(mocker):
    hogar = HogarFactory()
    x, y, z = (CategoriaFactory(hogar=hogar, nombre=n) for n in ("X", "Y", "Z"))  # las tres, raíces
    dentro, resultados = threading.Event(), {}
    guardar = CategoriaCommandRepositoryORM.guardar

    def guardar_y_esperar(self, categoria):
        guardar(self, categoria)
        if categoria.id == x.pk:  # A ya ha comprobado y guardado, pero aún no ha hecho commit
            dentro.set()
            time.sleep(0.5)  # el hueco en el que B, sin bloqueo, leería "Y no tiene hijas"

    mocker.patch.object(CategoriaCommandRepositoryORM, "guardar", guardar_y_esperar)

    def mover(nombre, categoria, padre):
        try:
            container.modificar_categoria().ejecutar(
                ModificarCategoriaInputDTO(hogar.pk, actor(), categoria.pk, {"padre_id": padre.pk})
            )
            resultados[nombre] = "ok"
        except DemasiadosNivelesException:
            resultados[nombre] = "tres niveles"
        finally:
            connection.close()

    a = threading.Thread(target=mover, args=("A", x, y))  # X bajo Y
    b = threading.Thread(target=mover, args=("B", y, z))  # Y bajo Z
    a.start()
    assert dentro.wait(5)
    b.start()
    a.join(10)
    b.join(10)

    assert resultados == {"A": "ok", "B": "tres niveles"}  # B esperó al commit de A, y ya vio a X debajo de Y
    padres = dict(CategoriaModel.objects.filter(hogar=hogar).values_list("nombre", "padre__nombre"))
    assert padres == {"X": "Y", "Y": None, "Z": None}

```

Sin `bloquear_arbol` el test falla con `{"A": "ok", "B": "ok"}`: las dos peticiones pasan la regla y quedan tres niveles. Así se comprobó que el test vigila lo que dice (una contraprueba).

---

## 14. import-linter y el CI

Los contratos, en `pyproject.toml` (y `import-linter` en las dependencias de desarrollo):

```toml
# backend/pyproject.toml (extracto)
# ── Arquitectura (módulo 87): las capas se comprueban en el CI con `uv run lint-imports` ──
[tool.importlinter]
root_packages = ["core", "finanzas", "hogares", "eventos"]
include_external_packages = true # para poder prohibir django, rest_framework, celery…

[[tool.importlinter.contracts]]
id = "nucleo-sin-frameworks"
name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos"
type = "forbidden"
source_modules = ["core.domain", "core.application", "finanzas.domain", "finanzas.application"]
forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "psycopg", "opentelemetry"]

[[tool.importlinter.contracts]]
id = "finanzas-capas"
name = "finanzas: cada capa solo importa las de debajo"
type = "layers"
containers = ["finanzas"]
layers = [
    "infrastructure.api | infrastructure.signals.receivers", # adapters de entrada (HTTP, signals)
    "infrastructure.tasks", # adapter de entrada (Celery); los receivers encolan tareas
    "infrastructure.container", # composition root: monta los use cases con los adapters de salida
    "infrastructure.messaging", # adapters de salida: el publicador de eventos…
    "infrastructure.cache", # …la caché del dashboard (envuelve al query service)…
    "infrastructure.database | infrastructure.signals.finanzas_signals", # …y la base de datos
    "application", # use cases, sus DTOs y los ports de la aplicación
    "domain", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
]

[[tool.importlinter.contracts]]
id = "nucleo-compartido"
name = "El shared kernel no depende de ninguna app"
type = "forbidden"
source_modules = ["core.domain", "core.application"]
# TODAS las apps, no solo las de root_packages: las demás, con include_external_packages, se pueden nombrar igual
forbidden_modules = ["finanzas", "hogares", "eventos", "tickets", "importaciones", "informes", "notificaciones", "usuarios", "backoffice"]
```

- **`root_packages`**: los paquetes cuyo código analiza import-linter. Están `core` y `finanzas` (los que tienen contratos) y también `hogares` y `eventos`, porque finanzas los importa (`hogares.signals`, `hogares/api/base.py`, `eventos.registro`). De un paquete que no está en la lista, import-linter solo conoce el nombre, no lo que importa por dentro: una cadena `finanzas.domain → hogares.models → django` la detecta porque `hogares` está en `root_packages`; la misma cadena a través de `tickets` pasaría sin aviso (comprobado: `import hogares.models` en `finanzas/domain/` rompe `nucleo-sin-frameworks` con las dos líneas de la cadena; `import tickets.models`, no). El resto de apps se pueden nombrar en `forbidden_modules` gracias a `include_external_packages`. En el 88, al migrarlas, entran todas.
- **`nucleo-sin-frameworks`** (`forbidden`): `domain` y `application`, de `core` y de `finanzas`, no pueden importar Django, DRF, drf-spectacular, django-filter, Celery, psycopg ni OpenTelemetry. **Ni indirectamente**: si el dominio importara `core.models`, que importa Django, también rompe. En la contraprueba de la sección 0, la salida completa lo decía así: `finanzas.application.recategorizar_movimientos_use_case.recategorizar_movimientos_use_case -> finanzas.domain.bo.movimiento (l.16)` y `finanzas.domain.bo.movimiento -> django (l.6)`, es decir, los *use cases* que usan el BO también incumplían el contrato, a través del dominio. `include_external_packages = true` es lo que permite nombrar paquetes de terceros.
- **`finanzas-capas`** (`layers`): de arriba abajo, cada capa solo importa las de debajo. `|` separa capas hermanas **independientes** (la API no importa los *receivers* ni al revés; `database` no importa las *signals*). Las capas son carpetas de la estructura: los *adapters* de entrada arriba, luego el *composition root*, luego los *adapters* de salida (`messaging` usa la *cache*, la *cache* envuelve al *query service* de `database`), luego `application` y `domain`.
- **`nucleo-compartido`**: `core.domain` y `core.application` no importan ninguna app. Ninguna quiere decir **todas**, también las que aún no están en `root_packages` (`tickets`, `importaciones`…): `include_external_packages = true` deja nombrarlas como si fueran de fuera. Si solo se prohibieran las apps de `root_packages`, `core.domain` podría importar `tickets` sin que el CI avisara (comprobado: con `import tickets.models` en `core/domain/vo/`, el contrato sale `BROKEN` con `core.domain.vo -> tickets`). Cada app nueva (las que se creen a partir del módulo 90, como `oauth`) se añade a esta lista.

En el 88, cada app añade su contrato de capas copiando el de finanzas.

El *job* nuevo del CI:

```diff
diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -92,4 +92,25 @@ jobs:
         continue-on-error: true                 # informa sin bloquear (decide tu política)
 
+  arquitectura: # módulo 87: las capas de la arquitectura hexagonal. Sin PostgreSQL, sin Redis: no los necesita
+    runs-on: ubuntu-latest
+    defaults:
+      run:
+        working-directory: backend
+    env:
+      DJANGO_SETTINGS_MODULE: config.settings.test
+      DJANGO_SECRET_KEY: ci-no-es-secreto
+      DATABASE_URL: postgres://nadie:nada@localhost:1/no_existe # si un test de dominio tocara la BD, fallaría
+    steps:
+      - uses: actions/checkout@v4
+      - uses: astral-sh/setup-uv@v6
+        with:
+          enable-cache: true
+          cache-dependency-glob: backend/uv.lock
+      - run: uv sync --locked
+      - name: Capas (import-linter, contratos en pyproject.toml)
+        run: uv run lint-imports
+      - name: Dominio y use cases, sin base de datos
+        run: uv run pytest core/tests/domain finanzas/tests/domain finanzas/tests/application finanzas/tests/fakes
+
   estadisticas: # módulo 85: el microservicio, con PostgreSQL y Kafka de verdad
     runs-on: ubuntu-latest
```

No tiene PostgreSQL ni Redis: si un test de dominio, de *use case* o de un *fake* necesitara la base de datos, este *job* fallaría. Y es rápido (no instala Tesseract ni WeasyPrint), así que da la señal en segundos.

```text
$ uv run lint-imports
Analyzed 520 files, 1466 dependencies.
--------------------------------------

El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos KEPT
finanzas: cada capa solo importa las de debajo KEPT
El shared kernel no depende de ninguna app KEPT

Contracts: 3 kept, 0 broken.
```

`actionlint` 1.7.12 sobre `ci.yml`: sin avisos.

---

## 15. Verificación: el *frontend* no se entera

Un refactor no es correcto porque los tests pasen; es correcto porque **nada observable cambia** salvo lo que querías cambiar. Lo comprobado, en el *commit* `87`:

| Comprobación | Resultado |
|---|---|
| Tests del *backend* (`pytest -n 2`) | **308 passed, 1 skipped** (en el 85: 246 + 1; el *skip* es el de Kafka del módulo 85). Con los ejercicios, 314 + 1. Cobertura 93 % (el CI pide 85) |
| `ruff check` y `ruff format --check` | Sin cambios |
| `manage.py makemigrations --check --dry-run` | `No changes detected`: ni una *migration*. Mismas tablas (`finanzas_movimiento`…), mismo `app_label` |
| Esquema OpenAPI | `spectacular --validate --fail-on-warn` **byte a byte igual** al del módulo 85 (`git diff schema.yml` vacío) |
| Respuestas de la API | 58 peticiones de lectura y escritura (listados con cursor y por número, filtros, errores, detalles, CSV): mismo *status* y mismo cuerpo que leyendo el `QuerySet` en la *view* (§11.4) |
| Tipos del *frontend* | `esquema.ts` sale del esquema, que no cambia: sin diferencias |
| `lint-imports` | 3 contratos cumplidos; con un import de Django en el dominio y del modelo en un *use case*, 2 rotos (sección 0) |
| *Frontend* | `git diff` entre el *commit* anterior (`86 ejercicios`, que en el repo va antes) y `87` en `frontend/`: vacío. Ni un archivo de Angular cambia |
| `manage.py seed --movimientos 50` | Hogar con sus 22 categorías por defecto (vía `hogar_creado` → *use case*), 68 movimientos y 69 eventos en el *outbox* |
| `outbox` del 85 | `eventos/tests/test_outbox.py` sin tocar: mismos mensajes, misma transacción |

Y las contrapruebas: los *characterization tests* de la API pasan también contra el código del 85 (§1.2: nada cambia); `lint-imports` rompe con una dependencia prohibida (sección 0); el test de los *fakes* falla sin el `memo` (§13.2); el del ejercicio 3 falla si la unidad de trabajo no hace nada.

---

## 16. Lo que viene: las convenciones para el 88 y el 89

Todo lo decidido aquí está en `docs/arquitectura.md`, en el repositorio, para que el 88 y el 89 (y tú, dentro de seis meses) no tengan que releer este módulo:

````markdown
<!-- docs/arquitectura.md -->
# Arquitectura del backend: hexagonal, con una estructura explícita

Módulo 87 (convenciones y `finanzas`), 88 (resto de apps de Django) y 89 (el servicio de estadísticas en FastAPI).
Si vas a tocar una app, sigue esto; si algo no encaja, cámbialo **aquí** primero.

La idea en una frase: **cada cosa tiene una carpeta y cada clase, un archivo**. Al abrir una app se ve qué *business
objects* tiene, qué *use cases* ofrece, qué interfaces necesita y qué *adapters* las cumplen, sin leer código.

## 1. El árbol de una app

```
finanzas/
├── domain/                                   Python puro: SIN Django, DRF, Celery ni base de datos
│   ├── bo/                                   business objects (entidades), uno por archivo
│   │   └── movimiento.py                     Movimiento (y las reglas sueltas que usa: comprobar_importe…)
│   ├── vo/                                   value objects inmutables (los de todas las apps, en core/domain/vo)
│   ├── enums/            origen.py           Origen
│   ├── exceptions/       importe_cero_exception.py → ImporteCeroException (una por archivo)
│   ├── events/           movimiento_registrado_event.py → MovimientoRegistradoEvent (uno por archivo)
│   ├── services/         categorias_por_defecto.py (domain services: lógica que no es de un BO)
│   ├── read_models/      movimiento_listado.py → MovimientoListado, dashboard.py → Dashboard (lo que devuelve un
│   │                     query service; frozen dataclasses; la página genérica, Pagina[T], en core)
│   └── repositories/
│       ├── i_movimiento_command_repository.py    IMovimientoCommandRepository (escritura, ABC)
│       ├── i_movimiento_query_service.py         IMovimientoQueryService (lectura, ABC: listar, detalle, exportar)
│       └── queries/      movimientos_query.py → MovimientosQuery (filtros, orden y paginación)
├── application/                              use cases; tampoco conoce Django
│   ├── registrar_movimiento_use_case/        un paquete por use case
│   │   ├── i_registrar_movimiento_use_case.py    IRegistrarMovimientoUseCase (ABC)
│   │   ├── registrar_movimiento_use_case.py      RegistrarMovimientoUseCase
│   │   └── dtos/registrar_movimiento_input_dto.py RegistrarMovimientoInputDTO
│   ├── listar_movimientos_use_case/          un use case de consulta por listado (y obtener_…, exportar_…)
│   ├── shared/
│   │   ├── dtos/movimiento_output_dto.py     MovimientoOutputDTO (el que devuelven varios use cases)
│   │   └── autorizacion_por_hogar.py         exigir_cuenta, exigir_categoria
│   └── ports/            i_reconocedor_comercios.py → IReconocedorComercios (servicios que usa la aplicación)
├── infrastructure/                           Django, DRF, Celery, Redis: los adapters
│   ├── api/v1/
│   │   ├── views/        movimiento_viewset.py → MovimientoViewSet (una view por archivo)
│   │   ├── serializers/  movimiento_serializer.py → MovimientoSerializer
│   │   ├── filters/      movimiento_filter.py → MovimientoFilter (valida los query params y da la query)
│   │   ├── presenters/   movimiento_presenter.py → presentar(OutputDTO) con la forma que lee el serializer
│   │   └── urls.py       el router de DRF de la app (sus endpoints)
│   ├── database/
│   │   ├── models/       movimiento_model.py → Movimiento (el modelo de Django; un archivo por modelo)
│   │   ├── querysets/    movimiento_queryset.py → MovimientoQuerySet
│   │   ├── mappers/      movimiento_mapper.py → movimiento_a_bo / movimiento_a_modelo
│   │   ├── repositories/ movimiento_command_repository_orm.py → MovimientoCommandRepositoryORM
│   │   │                 movimiento_query_service_orm.py → MovimientoQueryServiceORM (lectura: filtra y pagina)
│   │   └── services/     reconocedor_comercios_orm.py → ReconocedorComerciosORM (adapters de BD que no son repos)
│   ├── cache/            dashboard_cache.py → DashboardQueryServiceCache (envuelve al query service)
│   ├── messaging/        publicador_eventos_django.py → PublicadorEventosDjango (outbox + avisos internos)
│   ├── signals/          finanzas_signals.py (las Signal de la app) y receivers.py (adapter de entrada)
│   ├── tasks/            comprobar_presupuestos_task.py (Celery, con name= explícito)
│   └── container.py      composition root: una función por use case
├── models.py             puerta de entrada de los modelos: Django los busca en <app>.models
├── migrations/           en la raíz de la app, como siempre
├── management/commands/  donde Django los busca (son adapters de entrada)
└── tests/                en espejo: domain/bo, domain/services, application, infrastructure/api/v1,
                          infrastructure/database/{models,repositories}, fakes/
```

`core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
repositories/queries}` (`Dinero`, `Mes`, `Actor`, `Rol`, `Accion`, `DominioException` y sus subclases, `diferencias`,
`IAuditable`, `Pagina[T]`, `Paginacion`, `PaginacionCursor`), `core/application/dtos/` (`PaginaOutputDTO[T]`),
`core/application/ports/` (`IUnidadDeTrabajo`, `IPublicadorEventos`, `IAuditoria`, `IReloj`) y
`core/infrastructure/` (sus adapters de Django, el *exception handler*, la paginación y las piezas de los
*serializers* que llaman al dominio). Lo que no sea de todas las apps, no va en core.

## 2. Nombres

| Pieza | Archivo | Clase |
|---|---|---|
| Business object | `domain/bo/movimiento.py` | `Movimiento` |
| Value object | `core/domain/vo/dinero.py` | `Dinero` |
| Enum | `domain/enums/origen.py` | `Origen` |
| Excepción | `domain/exceptions/importe_cero_exception.py` | `ImporteCeroException` |
| Evento | `domain/events/movimiento_registrado_event.py` | `MovimientoRegistradoEvent` |
| Read model | `domain/read_models/movimiento_listado.py` | `MovimientoListado` (la página: `core/domain/read_models/pagina.py` → `Pagina[T]`) |
| Query (filtros) | `domain/repositories/queries/movimientos_query.py` | `MovimientosQuery` (paginación: `core/domain/repositories/queries/paginacion.py` → `Paginacion`, `PaginacionCursor`) |
| Interfaz de escritura | `domain/repositories/i_movimiento_command_repository.py` | `IMovimientoCommandRepository` |
| Interfaz de lectura | `domain/repositories/i_movimiento_query_service.py` | `IMovimientoQueryService` |
| Interfaz del use case | `application/registrar_movimiento_use_case/i_registrar_movimiento_use_case.py` | `IRegistrarMovimientoUseCase` |
| Use case | `application/registrar_movimiento_use_case/registrar_movimiento_use_case.py` | `RegistrarMovimientoUseCase` |
| DTO de entrada | `…/dtos/registrar_movimiento_input_dto.py` | `RegistrarMovimientoInputDTO` |
| DTO de salida | `application/shared/dtos/movimiento_output_dto.py` | `MovimientoOutputDTO` |
| Port | `application/ports/i_reconocedor_comercios.py` | `IReconocedorComercios` |
| Modelo de Django | `infrastructure/database/models/movimiento_model.py` | `Movimiento` (en infraestructura se importa `as MovimientoModel`) |
| Command repository | `infrastructure/database/repositories/movimiento_command_repository_orm.py` | `MovimientoCommandRepositoryORM` |
| Query service | `infrastructure/database/repositories/movimiento_query_service_orm.py` | `MovimientoQueryServiceORM` |
| Use case de consulta | `application/listar_movimientos_use_case/listar_movimientos_use_case.py` | `ListarMovimientosUseCase` (devuelve `PaginaOutputDTO[MovimientoListadoOutputDTO]`) |
| Presenter | `infrastructure/api/v1/presenters/movimiento_presenter.py` | `presentar(dto)` |
| Mapper | `infrastructure/database/mappers/movimiento_mapper.py` | `movimiento_a_bo`, `movimiento_a_modelo` |
| View | `infrastructure/api/v1/views/movimiento_viewset.py` | `MovimientoViewSet` |
| Serializer | `infrastructure/api/v1/serializers/movimiento_serializer.py` | `MovimientoSerializer` |
| Fake de los tests | `tests/fakes/movimiento_command_repository_fake.py` | `MovimientoCommandRepositoryFake` |

- La **estructura y los sufijos, en inglés** (`bo`, `use_case`, `command_repository`, `query_service`, `InputDTO`,
  `OutputDTO`, `_model`, `_orm`, `i_`); **el dominio, en castellano** (movimiento, hogar, categoría, registrar…).
- Una clase por archivo, y el archivo se llama como la clase en `snake_case`. Las funciones que solo existen para
  esa clase (las reglas sueltas de `Movimiento`, `MesSiguiente` junto a `PresupuestoQuerySet`) se quedan con ella.
- **El modelo de Django conserva su nombre** (`Movimiento`, no `MovimientoModel`): es el nombre de la tabla
  (`finanzas_movimiento`), del `ContentType`, de los permisos y de las *migrations*. Cambiarlo sería un
  `RenameModel`. El sufijo va en el archivo y, dentro de `infrastructure/`, en el alias del `import`.
- Imports **absolutos** siempre (`from finanzas.domain.bo.movimiento import Movimiento`), sin `__init__.py` que
  reexporten: el `import` dice dónde vive cada cosa. La única puerta de entrada es `<app>/models.py`.

## 3. Quién puede importar a quién

Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job* `arquitectura` del CI):

1. `*.domain` y `*.application` no importan django, rest_framework, drf_spectacular, django_filters, celery,
   psycopg ni opentelemetry (ni directa ni indirectamente).
2. Dentro de la app, de arriba abajo: `infrastructure.api | infrastructure.signals.receivers` →
   `infrastructure.tasks` → `infrastructure.container` → `infrastructure.messaging` → `infrastructure.cache` →
   `infrastructure.database | infrastructure.signals.finanzas_signals` → `application` → `domain`. Nunca hacia arriba.
3. `core.domain` y `core.application` no importan ninguna app.

Cada app que se reorganiza añade su contrato de capas (copia el de finanzas con sus carpetas).

## 4. Interfaces con `abc.ABC`, no con `typing.Protocol`

Toda interfaz (repositorios, query services, ports y use cases) es una clase `ABC` con `@abstractmethod`, y las
implementaciones **heredan** de ella: `class MovimientoCommandRepositoryORM(IMovimientoCommandRepository)`.

- **El contrato es explícito**: quien lee la implementación ve qué cumple, y el IDE salta de la interfaz a sus
  implementaciones (la del ORM y el *fake*).
- **Falla pronto**: si a una implementación le falta un método, instanciarla lanza `TypeError`; con `Protocol` solo
  lo dice un *type checker*, si alguien lo ejecuta.
- **Es la convención habitual** en proyectos FastAPI y Django hexagonales de equipos grandes: el prefijo `i_` en el
  árbol dice dónde están los contratos.

El coste: más *boilerplate* (cada *fake* hereda de su interfaz) y acoplamiento nominal. `Protocol` (*structural
typing*) es igual de válido cuando se prefiere que los *adapters* no dependan de nada; aquí se elige `ABC` por
descubribilidad.

## 5. El *composition root*: `infrastructure/container.py`

Una función por *use case* que lo devuelve montado con sus *adapters* (`registrar_movimiento()`), con la interfaz
como tipo de retorno. Es el papel de una *factory*, pero vive en **infraestructura**: una `*_factory.py` dentro de
`application/` tendría que importar los repositorios del ORM, y `application` no puede importar `infrastructure`
(regla 2 de §3). Nada de *singletons* ni de un *framework* de DI: los *adapters* no guardan estado y montar un use
case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
`monkeypatch.setattr(container, "PublicadorEventosDjango", ...)`.

## 6. CQRS: escribir con BOs, leer con *query services*

| | Escritura (*command*) | Lectura (*query*) |
|---|---|---|
| *Use case* | `RegistrarMovimientoUseCase`, `ComprobarPresupuestosUseCase`… | `ListarMovimientosUseCase`, `ObtenerMovimientoUseCase`, `ObtenerDashboardUseCase`… |
| Interfaz | `domain/repositories/i_<x>_command_repository.py` | `domain/repositories/i_<x>_query_service.py` |
| Trabaja con | BOs (`obtener` → cambiar → `guardar`) | *Read models* de `domain/read_models/` |
| Implementación | `<x>_command_repository_orm.py` | `<x>_query_service_orm.py` (agregaciones, `values`, ventanas) |
| Transacción y eventos | `with self.uow:` y `self.eventos.publicar(...)` | Ninguno |

- Un *use case* de comando usa *command repositories*; uno de consulta, *query services*. No se mezclan.
- **La interfaz de lectura va en el dominio**, junto a la de escritura, y por eso devuelve *read models* del
  dominio: el dominio no puede importar `application`, así que no puede devolver un OutputDTO. El *use case* de
  consulta traduce el *read model* a su OutputDTO.
- **Todo lo que se lee pasa por esa frontera**, también los listados paginados: `IMovimientoQueryService.listar`
  recibe una `MovimientosQuery` (filtros, búsqueda, orden y una `Paginacion` por número o una `PaginacionCursor`) y
  devuelve una `Pagina[MovimientoListado]`; `detalle` y `exportar` (el CSV, un iterador) hacen lo mismo. La frontera de
  lectura es la misma para la API, un comando o una *tool* del agente (Parte 7), que no tiene paginador de DRF.
- **El ORM optimiza dentro** del *query service*: `select_related`, `annotate`, `values_list`, `iterator`, el
  `Paginator` de Django o un *keyset* para el cursor (`core/infrastructure/database/paginacion.py`). El `QuerySet` no
  sale de la infraestructura.
- **La API traduce en los dos sentidos**: los query params se validan con las piezas de siempre (django-filter,
  `OrderingFilter`, `SearchFilter`: mismos errores, mismo esquema OpenAPI) y se convierten en el InputDTO; la
  `PaginaOutputDTO` vuelve a ser el JSON de siempre con los paginadores de DRF de `core/infrastructure/api/pagination/`,
  `PaginacionEstandar.respuesta()` / `PaginacionCursor.respuesta()` (mismos `count`, `next`, `previous`…; este
  último se llama igual que la *query* del dominio, que allí se importa `as PaginacionCursorQuery`), y cada OutputDTO pasa por su *presenter* para
  que el *serializer* de siempre lo escriba.
- La *cache* es otro *adapter* que cumple la misma interfaz: `DashboardQueryServiceCache(DashboardQueryServiceORM())`
  (patrón *decorator*), montado en `container.py`. El *use case* no sabe que existe.

## 7. La API: una por app, y un router principal que solo monta

- Cada app es dueña de sus *endpoints*: `infrastructure/api/v1/urls.py` con su `DefaultRouter`, sus `views/` y sus
  `serializers/`. Una v2 sería `infrastructure/api/v2/`, al lado.
- `config/api_v1.py` es el router principal: un `include` por app y nada más. `config/urls.py` lo monta en
  `api/<str:version>/`, porque DRF (`URLPathVersioning`) lee la versión de ahí y `ALLOWED_VERSIONS` limita cuáles
  existen.
- Frente a una carpeta `api_v1/` central para todo el proyecto (más simple al principio), la API por app escala
  mejor: cada equipo toca su app, la app se lee entera (*vertical slice*) y se puede mover a otro servicio llevándose
  sus *endpoints*.

| Pieza | Convención |
|---|---|
| View | Traduce: serializer → InputDTO (`serializer.a_dominio()`), `container.xxx().ejecutar(entrada)`, *response* desde un use case de consulta (`serializer.instance = self._leer(id)`: `container.obtener_movimiento()` + *presenter*). Los listados y el detalle, igual: `list()` y `retrieve()` llaman a su use case de consulta. Sin reglas, sin `transaction.atomic`, sin `try/except`. Los roles que exige antes de validar los lee de los use cases (`roles_de(...)`). |
| Serializer | Valida formato e ids del hogar (`DelHogarMixin`); las reglas de negocio solo las llama con `regla()` para dar todos los errores a la vez. Nada de *docstrings* que no quieras en OpenAPI. |
| Errores | Un único *exception handler* (`core/infrastructure/api/exceptions/manejador_errores.py`). Una `DominioException` con `campo` sale como error de validación (400, `errors.<campo>`). `infrastructure/api/exceptions/` en una app solo si tiene traducciones propias. |

## 8. Una petición, capa por capa: `POST /api/v1/hogares/3/movimientos/`

1. `config/urls.py` → `config/api_v1.py` → `finanzas/infrastructure/api/v1/urls.py` → `MovimientoViewSet.create`.
2. `RolEnHogar` comprueba el rol (403 antes de validar) con el `rol_minimo` de `RegistrarMovimientoUseCase`.
3. `MovimientoSerializer` valida el formato y que la cuenta y la categoría sean del hogar; llama a
   `comprobar_importe` y `comprobar_fecha` (reglas del dominio) para devolver todos los errores a la vez.
4. `perform_create` construye un `RegistrarMovimientoInputDTO` (hogar, `Actor` y `a_dominio()`) y llama a
   `container.registrar_movimiento().ejecutar(entrada)`.
5. `RegistrarMovimientoUseCase`: `actor.exigir(rol)`; `Movimiento.registrar(...)` (el BO comprueba importe, concepto
   y fecha); `with self.uow:` comprueba que cuenta y categoría son del hogar, reconoce el comercio
   (`IReconocedorComercios`), guarda (`IMovimientoCommandRepository`), audita (`IAuditoria`) y publica
   `MovimientoRegistradoEvent` (`IPublicadorEventos`); devuelve un `MovimientoOutputDTO`.
6. Detrás de cada interfaz, su *adapter*: `MovimientoCommandRepositoryORM` (*mapper* → `INSERT` en un *savepoint*),
   `AuditoriaDjango`, `PublicadorEventosDjango` (fila del *outbox* ya; `movimientos_cambiados` al confirmar),
   `UnidadDeTrabajoDjango` (`transaction.atomic`).
7. La view lee la *response* del lado de lectura: `container.obtener_movimiento()` (`ObtenerMovimientoUseCase` →
   `IMovimientoQueryService.detalle` → `MovimientoListadoOutputDTO`), el *presenter* le da la forma que lee
   `MovimientoSerializer`, y DRF la serializa. Si algo falla en el paso 5, el *handler* de core lo traduce y la transacción no deja nada.

## 9. Más convenciones

| Pieza | Convención |
|---|---|
| BO | `@dataclass(eq=False)`; invariantes en `__post_init__`; cambios con métodos (`modificar`, `colgar_de`) que validan sobre una copia (`replace`) y aplican todo o nada. Si se audita, hereda de `IAuditable` (`tipo` y `datos_auditables()`). |
| Value object | `@dataclass(frozen=True, slots=True)`; se valida al construirse; igualdad por valor. Nunca `float` para dinero. |
| Excepción | Subclase de `ValidacionException`, `NoEncontradoException`, `SinPermisoException` o `DominioException`. Con `campo = "x"` sale como error de formulario. Mensaje en castellano. |
| DTO | `@dataclass(frozen=True)`. InputDTO con `hogar_id`, `actor` (si la operación la pide un usuario, o una tarea en su nombre; los que dispara el sistema sin rol que exigir, como `ComprobarPresupuestosUseCase`, no lo llevan) y los datos (ids, no modelos; los PATCH, `cambios: dict`). OutputDTO con tipos de Python (`Decimal`, `date`), no value objects, y `desde_bo()`. Un OutputDTO que usan varios use cases, en `application/shared/dtos/`. |
| Use case | Hereda de su interfaz; `rol_minimo`, dependencias por *keyword* en `__init__` (sus interfaces) y `ejecutar(entrada)`. Devuelve un OutputDTO, una lista de OutputDTOs, un número o `None`. Orquesta; si no orquesta nada, no hace falta. |
| Command repository | Solo lo que necesita la escritura: `obtener(hogar_id, id)` (de ESE hogar o `XNoEncontradoException`), `guardar` (pone el id), `eliminar`, operaciones en bloque. Traduce constraints con `guardar_fila` (savepoint + `diag.constraint_name`). Marca las instancias con `publicados_por_caso_de_uso`. |
| Mapper | Funciones `x_a_bo(fila)` y `x_a_modelo(bo)` en `infrastructure/database/mappers/`. |
| Transacción | Solo `with self.uow` en el use case. Nada de `transaction.atomic` en views ni serializers. |
| Eventos | Dataclasses frozen en `domain/events/`, en pasado. Los publica el use case dentro de la transacción; `PublicadorEventosDjango` los traduce (outbox + `on_commit`). Un evento sin traducción lanza `TypeError`. |
| Autorización | `Actor(usuario_id, rol)` lo construye el adapter de entrada (`DelHogarViewSet.actor`; `Actor.sistema()` en tareas). Todo id externo se busca "en este hogar". |
| Tarea de Celery | Un archivo por tarea en `infrastructure/tasks/`, con `name="<app>.tasks.<función>"`. `apps.ready()` importa los receivers y las tareas. |
| CRUD puro | Si un recurso no tiene reglas ni efectos (las cuentas), se queda como `ModelViewSet` sobre el ORM. Se extrae a use case con la primera regla. |

## 10. Tests en espejo

| Carpeta | Qué prueba | Base de datos |
|---|---|---|
| `tests/domain/{bo,services}/test_<módulo>.py` | Invariantes y reglas de BOs y domain services | No (pytest-django la bloquea) |
| `tests/application/test_<use_case>.py` | Orquestación de cada use case con `tests/fakes/` (`Mundo`): permisos, qué se guarda, audita y publica, rollback | No |
| `tests/fakes/` | Un fake por interfaz (`<x>_fake.py`, hereda de ella), `mundo.py` y los tests de los propios fakes | No |
| `tests/infrastructure/database/repositories/` | *Contract tests* (fake y ORM, los mismos tests) y query services | Sí |
| `tests/infrastructure/api/v1/` | La API de extremo a extremo (`test_api.py`, `test_reglas_api.py`, `test_dashboard_view.py`…) | Sí |

El *job* `arquitectura` del CI ejecuta `domain`, `application` y `fakes` sin PostgreSQL.

## 11. Mientras dure la migración (hasta el 88)

- Las apps aún sin esta estructura (tickets, importaciones, backoffice, informes, notificaciones…) siguen escribiendo
  movimientos con el ORM. Para ellas siguen los receivers de `post_save`/`post_delete` (finanzas y eventos): la
  **red de seguridad** (`core/infrastructure/signals/red_de_seguridad.py`). Lo que guarda un use case viene marcado y
  los receivers lo saltan.
- Desde fuera de finanzas se importa, de momento: `finanzas.models`, `finanzas.infrastructure.signals.finanzas_signals`,
  `finanzas.infrastructure.database.services.reconocimiento_comercios` y el `DashboardQueryServiceORM` (informes, sin use
  case hasta el 88). En el 88, las escrituras de otras apps pasan a los use cases de finanzas
  (por el contenedor) y desaparece la red de seguridad.

## 12. Lo que viene

- **88**: hogares, usuarios, tickets, importaciones, informes, notificaciones, backoffice y eventos con esta misma
  estructura; tickets e importaciones crean movimientos con use cases de finanzas; el backoffice recategoriza con
  `RecategorizarMovimientosUseCase` (hoy duplica la lógica); un contrato de independencia entre apps.
- **89**: estadisticas (FastAPI) con el mismo árbol: `domain`, `application/<use_case>/` con DTOs de Pydantic,
  `infrastructure/{api/v1/{routers,schemas}, database/{models,repositories}, messaging}`, un `APIRouter` por módulo
  montado en `infrastructure/api/app.py`, y el contenedor como composition root.
````

- **Módulo 88**: hogares, usuarios, tickets, importaciones, informes, notificaciones, *backoffice* y eventos, con esta estructura. Tickets e importaciones crearán movimientos con *use cases* de finanzas (pidiéndolos al contenedor), el *backoffice* recategorizará con `RecategorizarMovimientosUseCase` (una sola operación, con su auditoría) y, cuando nadie escriba con el ORM fuera de los repositorios, la red de seguridad de §3.8 dejará de publicar y se convertirá en una alarma. Además, un contrato de import-linter de **independencia entre apps**.
- **Módulo 89**: el servicio de estadísticas (FastAPI, módulo 85) con **el mismo árbol**: `domain/{bo,…,repositories}`, un paquete por *use case* con sus DTOs (modelos de Pydantic), `infrastructure/{api/v1/{routers,schemas}, database/{models,repositories}, messaging}` con SQLAlchemy solo en `database/`, un `APIRouter` por módulo montado en el `app.py` principal, el contenedor como *composition root* e import-linter en su CI.

---

## ✅ Resultado del módulo

La app de finanzas de *Gastos* tiene un núcleo de Python puro (BOs `Movimiento`, `Categoria` y `Presupuesto` con sus reglas, *value objects* `Dinero` y `Mes`, eventos de dominio, *read models* e interfaces) y *use cases* que orquestan cada operación: comprueban quién la pide, abren la transacción, guardan, auditan y publican sus eventos (el *outbox* del 85 incluido) todo junto o nada. Cada pieza tiene su carpeta y su archivo: una interfaz `ABC` por contrato, un paquete por *use case* con sus DTOs, los modelos en `infrastructure/database/models/` y sus repositorios al lado. Django está en el borde: la API (dueña de sus *endpoints*, montada por un *router* principal que solo monta), los *receivers* y las *tasks* entran por la izquierda; *command repositories*, *query services*, publicador y auditoría salen por la derecha; `infrastructure/container.py` lo monta. La lectura, también por *use cases* de consulta e interfaces: el ORM entero dentro de los *query services* (filtros, *keyset*, agregaciones) y *read models* planos fuera, los mismos para la API que para un comando o un agente. Hay 55 tests que corren en medio segundo sin base de datos, *contract tests* que impiden que los *fakes* mientan, e import-linter en el CI para que las capas no se degraden. Para el *frontend* no ha cambiado nada (mismo esquema, mismas rutas, mismos errores, ni una *migration*), y las reglas que antes vivían en *serializers* y *constraints* valen para cualquier punto de entrada. Y las convenciones, escritas en `docs/arquitectura.md` para los módulos 88 y 89.

## ❌ Errores típicos

- **Crear carpetas y llamarlo hexagonal**: si el dominio son DTOs y los *use cases* solo reenvían, tienes la ceremonia sin la ventaja (§2).
- **Importar el modelo de Django "solo para el tipo"** en el dominio o en un *use case*: arrastra Django entero. import-linter lo caza también por importación indirecta.
- **Una *factory* del *use case* dentro de `application/`**: para montarlo tiene que importar los *adapters*, y `application` deja de ser independiente. La composición, en `infrastructure/container.py`.
- **Renombrar el modelo de Django para que acabe en `Model`**: es un `RenameModel` (tabla, `ContentType`, permisos). El sufijo, en el archivo y en el alias del `import`.
- **Devolver el BO (o el *read model*) desde el *use case***: cada *adapter* de entrada (la *view*, una *task*, una *tool*) tendría que saber leer un `Dinero`, podría llamar a `movimiento.modificar()` fuera de la transacción, y un cambio en el BO cambiaría la respuesta de la API. El *use case* devuelve su OutputDTO, con tipos de Python (§3.5). Los *adapters* de entrada sí pueden usar *value objects* del dominio para construir la entrada (`Mes`, `Actor`, `FiltrosMovimientosQuery`): la dependencia va hacia dentro.
- **Paginar un `QuerySet` en la *view*** "porque DRF lo hace solo": el listado deja de existir fuera de la API, y un comando o una *tool* del agente acaban copiando los filtros. La lectura también va por su interfaz (§3.9).
- **Convertir los listados en BOs**: cargar 10.000 filas para paginar 50. La lectura va por *query services* que paginan en la base de datos y devuelven *read models*.
- **Comprobar duplicados con un `SELECT` antes del `INSERT`**: dos peticiones a la vez pasan las dos. Guarda y traduce la *constraint* (con un *savepoint*).
- **Una regla que se comprueba leyendo, sin bloquear**: la de los dos niveles de categorías la cumplen dos peticiones a la vez y entre las dos la rompen. Sin *constraint* posible, `SELECT … FOR UPDATE` antes de leer (§7.4).
- **`transaction.atomic` en la *view*** "porque siempre se ha hecho así": la transacción es del *use case*; si la pones fuera, los demás *adapters* no la tienen.
- **Mover una *task* de Celery sin `name=`**: cambia su nombre y los mensajes en cola se pierden al desplegar.
- **Mover un modelo y esperar que Django lo encuentre**: Django importa `<app>.models`; deja la puerta de entrada (y comprueba `makemigrations --check`).
- **Notas internas como *docstrings* en *views* y *serializers***: acaban en el esquema OpenAPI y en los tipos del *frontend*.
- **Publicar los avisos internos dentro de la transacción** (sin `on_commit`): el *dashboard* se invalida por un cambio que luego se deshace (o, peor, otro proceso lee el dato viejo y lo vuelve a cachear).
- **Un *fake* que no deshace** (o que se porta distinto que el ORM): los tests de los *use cases* pasan contra un mundo que no existe. *Contract tests*.
- **Quitar la red de seguridad antes de tiempo**: mientras alguna app escriba con el ORM, sus *receivers* son lo único que mantiene el *outbox* y el *dashboard* al día. Se quita (o se convierte en alarma, como en el 88) cuando todas escriben por *use cases*.

## 🏋️ Ejercicio

Tres ejercicios que ponen a prueba la arquitectura: **extraer** un *use case* cuando aparece la primera regla, **reutilizar** uno desde otro *adapter* y **demostrar** quién es dueño de la transacción.

1. **La primera regla de las cuentas, en el núcleo.** Borrar una cuenta que tiene movimientos responde **409** (`type: "cuenta_con_movimientos"`): lo impide la base de datos (`on_delete=RESTRICT` en `Movimiento.cuenta`) y `CuentaViewSet` traduce el `RestrictedError`. Es una regla de negocio ("una cuenta con historial no se borra: se desactiva") que hoy solo existe en la base de datos y en una *view*. Llévala al núcleo (dominio y *use case*, con su paquete, su interfaz y su DTO), con la misma respuesta. Pero **solo** saca a un *use case* lo que tiene la regla: crear y editar cuentas siguen siendo CRUD. ¿Qué pasa si otra petición crea un movimiento en esa cuenta justo entre tu comprobación y el `DELETE`?
2. **Un comando que reutiliza un *use case*.** `manage.py recategorizar --hogar 3 --usuario ana@example.com --concepto MERCADONA --categoria Supermercado`: pone esa categoría a los movimientos del hogar cuyo concepto contiene el texto. Debe respetar el rol de ese usuario en el hogar, escribir los eventos del *outbox* y avisar al *dashboard*… sin escribir nada de eso en el comando.
3. **¿De quién es la transacción?** Escribe un test **con base de datos** que demuestre que, si la publicación del evento falla, no queda ni el movimiento ni su auditoría. Sin tocar el código de la aplicación: cambia una pieza del contenedor. Y comprueba que tu test detectaría el error (¿qué pasa si la unidad de trabajo no hiciera nada?).

<details>
<summary>Solución</summary>

### 1. La primera regla de las cuentas

`CuentaConMovimientosException` ya existe (es la que lanzaba la *view*): un error de dominio que **no** es de un campo (no hay nada mal en un formulario: es el estado de la cuenta), así que 409. Lo que necesita el *use case* del repositorio, en su interfaz:

```diff
diff --git a/backend/finanzas/domain/repositories/i_cuenta_command_repository.py b/backend/finanzas/domain/repositories/i_cuenta_command_repository.py
--- a/backend/finanzas/domain/repositories/i_cuenta_command_repository.py
+++ b/backend/finanzas/domain/repositories/i_cuenta_command_repository.py
@@ -6,2 +6,10 @@ class ICuentaCommandRepository(ABC):
     @abstractmethod
     def existe(self, hogar_id: int, cuenta_id: int) -> bool: ...
+
+    # ── Ejercicio 1: la primera regla de las cuentas ──
+    @abstractmethod
+    def tiene_movimientos(self, cuenta_id: int) -> bool: ...
+
+    @abstractmethod
+    def eliminar(self, hogar_id: int, cuenta_id: int) -> None:
+        """Si aún tiene movimientos (otra petición los ha creado entretanto): CuentaConMovimientosException."""
```

El *use case*, con su paquete:

```python
# finanzas/application/eliminar_cuenta_use_case/i_eliminar_cuenta_use_case.py (ejercicio 1 del módulo 87)
from abc import ABC, abstractmethod

from finanzas.application.eliminar_cuenta_use_case.dtos.eliminar_cuenta_input_dto import EliminarCuentaInputDTO


class IEliminarCuentaUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: EliminarCuentaInputDTO) -> None: ...
```

```python
# finanzas/application/eliminar_cuenta_use_case/dtos/eliminar_cuenta_input_dto.py (ejercicio 1 del módulo 87)
from dataclasses import dataclass

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class EliminarCuentaInputDTO:
    hogar_id: int
    actor: Actor
    cuenta_id: int
```

```python
# finanzas/application/eliminar_cuenta_use_case/eliminar_cuenta_use_case.py — ejercicio 1 del módulo 87
#
# Las cuentas son CRUD puro y no tienen use cases. Su primera regla (una cuenta con movimientos no se borra: se
# desactiva) vivía solo en la base de datos (on_delete=RESTRICT) y en la view, que traducía el error. Pasa al
# dominio, y SOLO esa operación sale a un use case; crear y editar siguen siendo CRUD en el ModelViewSet hasta
# que tengan reglas propias.
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from core.domain.exceptions.no_encontrado_exception import NoEncontradoException
from finanzas.application.eliminar_cuenta_use_case.dtos.eliminar_cuenta_input_dto import EliminarCuentaInputDTO
from finanzas.application.eliminar_cuenta_use_case.i_eliminar_cuenta_use_case import IEliminarCuentaUseCase
from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class EliminarCuentaUseCase(IEliminarCuentaUseCase):
    rol_minimo = Rol.ADMIN

    def __init__(self, *, cuentas: ICuentaCommandRepository, uow: IUnidadDeTrabajo):
        self.cuentas, self.uow = cuentas, uow

    def ejecutar(self, entrada: EliminarCuentaInputDTO) -> None:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            if not self.cuentas.existe(entrada.hogar_id, entrada.cuenta_id):
                raise NoEncontradoException("La cuenta no existe.")  # el id viene en la URL: 404, no un error de campo
            if self.cuentas.tiene_movimientos(entrada.cuenta_id):
                raise CuentaConMovimientosException()  # el historial no se pierde: se desactiva la cuenta
            self.cuentas.eliminar(entrada.hogar_id, entrada.cuenta_id)
```

La regla necesita un dato que no está en ningún BO (si la cuenta tiene movimientos), así que no puede ser un método de un BO: la aplica el *use case* preguntando al repositorio, y lo que queda en el dominio es su nombre (`CuentaConMovimientosException`) y la pregunta (`tiene_movimientos`, en la interfaz). Es el mismo caso que `tiene_hijas` en `Categoria.colgar_de` (§6.3), donde el *use case* le pasa el dato al BO; aquí no hay BO `Cuenta` porque las cuentas no tienen más reglas. El `NoEncontradoException` genérico, sin `campo`: el id viene en la URL, y un "no existe" de la URL es un 404, no un error de formulario.

La carrera que preguntaba el enunciado: entre `tiene_movimientos()` y el `DELETE`, otra petición puede crear un movimiento. La base de datos no lo permitirá (`RESTRICT`), y el repositorio traduce ese `RestrictedError` al mismo error del dominio. Por eso la regla vive en el núcleo **y** en la *constraint*: el *use case* da el error claro en el caso normal; la base de datos cierra la carrera. El *fake* se porta igual (y como hereda de la interfaz, sin sus dos métodos nuevos ni se podría instanciar):

```diff
diff --git a/backend/finanzas/infrastructure/database/repositories/cuenta_command_repository_orm.py b/backend/finanzas/infrastructure/database/repositories/cuenta_command_repository_orm.py
--- a/backend/finanzas/infrastructure/database/repositories/cuenta_command_repository_orm.py
+++ b/backend/finanzas/infrastructure/database/repositories/cuenta_command_repository_orm.py
@@ -1,5 +1,10 @@
 # finanzas/infrastructure/database/repositories/cuenta_command_repository_orm.py (módulo 87)
+from django.db import transaction
+from django.db.models import RestrictedError
+
+from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
 from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
 from finanzas.infrastructure.database.models.cuenta_model import Cuenta as CuentaModel
+from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
 
 
@@ -7,2 +12,13 @@ class CuentaCommandRepositoryORM(ICuentaCommandRepository):
     def existe(self, hogar_id: int, cuenta_id: int) -> bool:
         return CuentaModel.objects.filter(hogar_id=hogar_id, pk=cuenta_id).exists()
+
+    # ── Ejercicio 1 ──
+    def tiene_movimientos(self, cuenta_id: int) -> bool:
+        return MovimientoModel.objects.filter(cuenta_id=cuenta_id).exists()
+
+    def eliminar(self, hogar_id: int, cuenta_id: int) -> None:
+        try:
+            with transaction.atomic():
+                CuentaModel.objects.filter(hogar_id=hogar_id, pk=cuenta_id).delete()
+        except RestrictedError as e:  # on_delete=RESTRICT: un movimiento creado entre la comprobación y el DELETE
+            raise CuentaConMovimientosException() from e
diff --git a/backend/finanzas/tests/fakes/cuenta_command_repository_fake.py b/backend/finanzas/tests/fakes/cuenta_command_repository_fake.py
--- a/backend/finanzas/tests/fakes/cuenta_command_repository_fake.py
+++ b/backend/finanzas/tests/fakes/cuenta_command_repository_fake.py
@@ -1,10 +1,22 @@
 # finanzas/tests/fakes/cuenta_command_repository_fake.py — ICuentaCommandRepository en memoria (módulo 87)
+from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
 from finanzas.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
+from finanzas.tests.fakes.movimiento_command_repository_fake import MovimientoCommandRepositoryFake
 
 
 class CuentaCommandRepositoryFake(ICuentaCommandRepository):
-    def __init__(self, *cuentas: tuple[int, int]):
+    def __init__(self, *cuentas: tuple[int, int], movimientos: MovimientoCommandRepositoryFake | None = None):
         self._cuentas = set(cuentas)  # (hogar_id, cuenta_id)
+        self._movimientos = movimientos
 
     def existe(self, hogar_id, cuenta_id):
         return (hogar_id, cuenta_id) in self._cuentas
+
+    # ── Ejercicio 1 ──
+    def tiene_movimientos(self, cuenta_id):
+        return any(m.cuenta_id == cuenta_id for m in self._movimientos.todos())
+
+    def eliminar(self, hogar_id, cuenta_id):
+        if self.tiene_movimientos(cuenta_id):
+            raise CuentaConMovimientosException()  # como el RESTRICT de la base de datos
+        self._cuentas.discard((hogar_id, cuenta_id))
diff --git a/backend/finanzas/tests/fakes/mundo.py b/backend/finanzas/tests/fakes/mundo.py
--- a/backend/finanzas/tests/fakes/mundo.py
+++ b/backend/finanzas/tests/fakes/mundo.py
@@ -23,4 +23,5 @@ from finanzas.application.crear_categorias_por_defecto_use_case.crear_categorias
 from finanzas.application.crear_presupuesto_use_case.crear_presupuesto_use_case import CrearPresupuestoUseCase
 from finanzas.application.eliminar_categoria_use_case.eliminar_categoria_use_case import EliminarCategoriaUseCase
+from finanzas.application.eliminar_cuenta_use_case.eliminar_cuenta_use_case import EliminarCuentaUseCase
 from finanzas.application.eliminar_movimiento_use_case.eliminar_movimiento_use_case import EliminarMovimientoUseCase
 from finanzas.application.eliminar_presupuesto_use_case.eliminar_presupuesto_use_case import (
@@ -68,5 +69,7 @@ class Mundo:
     def __init__(self):
         self.movimientos = MovimientoCommandRepositoryFake()
-        self.cuentas = CuentaCommandRepositoryFake((HOGAR, 10), (OTRO_HOGAR, 20))
+        self.cuentas = CuentaCommandRepositoryFake(
+            (HOGAR, 10), (HOGAR, 11), (OTRO_HOGAR, 20), movimientos=self.movimientos
+        )
         self.categorias = CategoriaCommandRepositoryFake()
         self.presupuestos = PresupuestoCommandRepositoryFake(self.movimientos, self.categorias)
@@ -75,5 +78,5 @@ class Mundo:
         self.eventos = PublicadorEventosFake()
         self.uow = UnidadDeTrabajoFake(
-            self.movimientos, self.categorias, self.presupuestos, self.auditoria, self.eventos
+            self.movimientos, self.cuentas, self.categorias, self.presupuestos, self.auditoria, self.eventos
         )
         comun = {"eventos": self.eventos, "uow": self.uow}
@@ -99,4 +102,5 @@ class Mundo:
         self.eliminar_presupuesto = EliminarPresupuestoUseCase(presupuestos=self.presupuestos, **comun)
         self.comprobar = ComprobarPresupuestosUseCase(presupuestos=self.presupuestos, **comun)
+        self.eliminar_cuenta = EliminarCuentaUseCase(cuentas=self.cuentas, uow=self.uow)  # ejercicio 1
 
     # ── Datos de partida (sin pasar por los use cases: así un test prueba UN use case) ──
```

El contenedor y la *view* (solo `perform_destroy`, que ya no traduce nada: lo demás sigue siendo CRUD):

```diff
diff --git a/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py b/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
--- a/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
+++ b/backend/finanzas/infrastructure/api/v1/views/cuenta_viewset.py
@@ -1,9 +1,8 @@
 # finanzas/infrastructure/api/v1/views/cuenta_viewset.py — adapter de entrada HTTP (módulos 33-38 y 87)
-from django.db.models import RestrictedError
 from rest_framework.response import Response
 
+from finanzas.application.eliminar_cuenta_use_case.dtos.eliminar_cuenta_input_dto import EliminarCuentaInputDTO
 from finanzas.application.listar_cuentas_use_case.dtos.listar_cuentas_input_dto import ListarCuentasInputDTO
 from finanzas.application.obtener_cuenta_use_case.dtos.obtener_cuenta_input_dto import ObtenerCuentaInputDTO
-from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
 from finanzas.infrastructure import container
 from finanzas.infrastructure.api.v1.presenters.cuenta_presenter import presentar
@@ -16,6 +15,6 @@ from hogares.models import Membresia
 
 # CRUD puro al escribir: sin reglas ni efectos, no hay use case de comando que escribir (módulo 87); crea y edita con
-# el ORM. Lo único que no se permite, borrar una cuenta con movimientos, lo impide la base de datos (RESTRICT) y aquí
-# se traduce. Leer (con el saldo), como cualquier otro recurso: use cases de consulta.
+# el ORM… salvo el borrado, que tiene la primera regla del dominio y su use case (ejercicio 1). Leer (con el saldo),
+# como cualquier otro recurso: use cases de consulta.
 # (Un comentario y no un docstring: el docstring de una view es la descripción del endpoint en OpenAPI.)
 class CuentaViewSet(DelHogarViewSet):
@@ -49,7 +48,4 @@ class CuentaViewSet(DelHogarViewSet):
         serializer.instance = self._leer(serializer.instance.pk)  # la response, con su saldo
 
-    def perform_destroy(self, instance):
-        try:
-            instance.delete()
-        except RestrictedError:  # Movimiento.cuenta es RESTRICT: el historial no se borra con la cuenta
-            raise CuentaConMovimientosException() from None
+    def perform_destroy(self, instance):  # ejercicio 1: la regla del borrado, en un use case
+        container.eliminar_cuenta().ejecutar(EliminarCuentaInputDTO(self.hogar.pk, self.actor, instance.pk))
diff --git a/backend/finanzas/infrastructure/container.py b/backend/finanzas/infrastructure/container.py
--- a/backend/finanzas/infrastructure/container.py
+++ b/backend/finanzas/infrastructure/container.py
@@ -28,4 +28,6 @@ from finanzas.application.crear_presupuesto_use_case.i_crear_presupuesto_use_cas
 from finanzas.application.eliminar_categoria_use_case.eliminar_categoria_use_case import EliminarCategoriaUseCase
 from finanzas.application.eliminar_categoria_use_case.i_eliminar_categoria_use_case import IEliminarCategoriaUseCase
+from finanzas.application.eliminar_cuenta_use_case.eliminar_cuenta_use_case import EliminarCuentaUseCase
+from finanzas.application.eliminar_cuenta_use_case.i_eliminar_cuenta_use_case import IEliminarCuentaUseCase
 from finanzas.application.eliminar_movimiento_use_case.eliminar_movimiento_use_case import EliminarMovimientoUseCase
 from finanzas.application.eliminar_movimiento_use_case.i_eliminar_movimiento_use_case import (
@@ -251,2 +253,7 @@ def obtener_dashboard() -> IObtenerDashboardUseCase:
     # el query service del ORM, envuelto en la caché: el use case no sabe que la hay
     return ObtenerDashboardUseCase(dashboard=DashboardQueryServiceCache(DashboardQueryServiceORM()))
+
+
+# ── Cuentas (ejercicio 1) ──
+def eliminar_cuenta() -> IEliminarCuentaUseCase:
+    return EliminarCuentaUseCase(cuentas=CuentaCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())
```

Los tests, sin y con base de datos, cada uno en su espejo:

```python
# backend/finanzas/tests/application/test_eliminar_cuenta_use_case.py
"""Ejercicio 1 del módulo 87: una cuenta con movimientos no se borra (sin base de datos)."""

import pytest

from core.domain.enums.rol import Rol
from core.domain.exceptions.no_encontrado_exception import NoEncontradoException
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from finanzas.application.eliminar_cuenta_use_case.dtos.eliminar_cuenta_input_dto import EliminarCuentaInputDTO
from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
from finanzas.tests.fakes.mundo import HOGAR, OTRO_HOGAR, actor


def test_una_cuenta_con_movimientos_no_se_borra(mundo):
    mundo.movimiento()  # en la cuenta 10
    with pytest.raises(CuentaConMovimientosException) as e:
        mundo.eliminar_cuenta.ejecutar(EliminarCuentaInputDTO(HOGAR, actor(Rol.ADMIN), 10))
    assert e.value.status == 409 and e.value.campo is None
    mundo.eliminar_cuenta.ejecutar(EliminarCuentaInputDTO(HOGAR, actor(Rol.ADMIN), 11))  # vacía: sí
    assert not mundo.cuentas.existe(HOGAR, 11)


def test_permisos_y_hogar(mundo):
    with pytest.raises(SinPermisoException):
        mundo.eliminar_cuenta.ejecutar(EliminarCuentaInputDTO(HOGAR, actor(Rol.MIEMBRO), 11))
    with pytest.raises(NoEncontradoException):  # la 20 es de otro hogar
        mundo.eliminar_cuenta.ejecutar(EliminarCuentaInputDTO(HOGAR, actor(Rol.ADMIN), 20))
    assert mundo.cuentas.existe(OTRO_HOGAR, 20)
```

```python
# backend/finanzas/tests/infrastructure/api/v1/test_cuentas_api.py
"""Ejercicio 1 del módulo 87, desde la API: la regla del borrado de cuentas, en su use case."""

import pytest

from conftest import CuentaFactory, MovimientoFactory
from finanzas.models import Cuenta

pytestmark = pytest.mark.django_db


def test_borrar_una_cuenta_con_movimientos_es_409(cliente, hogar_con_roles):
    hogar, roles = hogar_con_roles
    con, sin = CuentaFactory(hogar=hogar), CuentaFactory(hogar=hogar)
    MovimientoFactory(cuenta=con)
    c = cliente(roles["admin"])
    r = c.delete(f"/api/v1/hogares/{hogar.pk}/cuentas/{con.pk}/")
    assert r.status_code == 409 and r.json()["type"] == "cuenta_con_movimientos"
    assert c.delete(f"/api/v1/hogares/{hogar.pk}/cuentas/{sin.pk}/").status_code == 204
    assert list(Cuenta.objects.filter(hogar=hogar)) == [con]
```

```python
# backend/finanzas/tests/infrastructure/database/repositories/test_cuenta_command_repository_orm.py
"""Ejercicio 1 del módulo 87: la carrera entre la comprobación del use case y el DELETE."""

import pytest

from conftest import CuentaFactory, MovimientoFactory
from finanzas.domain.exceptions.cuenta_con_movimientos_exception import CuentaConMovimientosException
from finanzas.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM

pytestmark = pytest.mark.django_db


def test_si_aparece_un_movimiento_entre_la_comprobacion_y_el_delete():
    cuenta = CuentaFactory()
    MovimientoFactory(cuenta=cuenta)
    with pytest.raises(CuentaConMovimientosException):  # el RESTRICT de la BD, traducido por el repositorio
        CuentaCommandRepositoryORM().eliminar(cuenta.hogar_id, cuenta.pk)
```

`test_si_aparece_un_movimiento_entre_la_comprobacion_y_el_delete` llama al repositorio directamente con una cuenta que tiene movimientos: es la situación de la carrera (el *use case* ya habría comprobado que no tenía).

### 2. Un comando que reutiliza un *use case*

```python
# finanzas/management/commands/recategorizar.py — ejercicio 2 del módulo 87: otro adapter de entrada
#
# manage.py recategorizar --hogar 3 --usuario ana@example.com --concepto MERCADONA --categoria Supermercado
#
# El MISMO use case que POST /movimientos/recategorizar/, sin DRF: la autorización (rol en el hogar), la
# transacción, los eventos del outbox y el aviso al dashboard llegan solos, porque son del use case.
from django.core.management.base import BaseCommand, CommandError

from core.domain.enums.rol import Rol
from core.domain.exceptions.dominio_exception import DominioException
from core.domain.vo.actor import Actor
from finanzas.application.recategorizar_movimientos_use_case.dtos.recategorizar_movimientos_input_dto import (
    RecategorizarMovimientosInputDTO,
)
from finanzas.infrastructure import container
from finanzas.models import Categoria, Movimiento
from hogares.models import Membresia


class Command(BaseCommand):
    help = "Pone una categoría a los movimientos de un hogar cuyo concepto contiene un texto."

    def add_arguments(self, parser):
        parser.add_argument("--hogar", type=int, required=True)
        parser.add_argument("--usuario", required=True, help="email de quien lo hace (con su rol en el hogar)")
        parser.add_argument("--concepto", required=True)
        parser.add_argument("--categoria", required=True, help="nombre de la categoría")

    def handle(self, *args, hogar, usuario, concepto, categoria, **opciones):
        membresia = Membresia.objects.filter(hogar_id=hogar, usuario__email__iexact=usuario).first()
        if membresia is None:
            raise CommandError(f"{usuario} no es miembro del hogar {hogar}")
        destino = Categoria.objects.filter(hogar_id=hogar, nombre__iexact=categoria).first()
        if destino is None:
            raise CommandError(f"No hay ninguna categoría «{categoria}» en el hogar {hogar}")
        ids = Movimiento.objects.filter(hogar_id=hogar, concepto__icontains=concepto).values_list("pk", flat=True)
        entrada = RecategorizarMovimientosInputDTO(
            hogar_id=hogar,
            actor=Actor(usuario_id=membresia.usuario_id, rol=Rol(membresia.rol)),
            ids=tuple(ids),
            categoria_id=destino.pk,
        )
        try:
            n = container.recategorizar_movimientos().ejecutar(entrada)
        except DominioException as e:  # el adapter traduce los errores a SU idioma: aquí, un CommandError
            raise CommandError(str(e.mensaje)) from e
        self.stdout.write(self.style.SUCCESS(f"{n} movimientos pasan a «{destino.nombre}»"))
```

El comando es un ***driving adapter*** como la *view*: traduce su entrada (argumentos) a un InputDTO, construye el `Actor` (con el rol del usuario en ese hogar) y traduce los errores del dominio a **su** idioma (`CommandError`). Lo demás (rol mínimo, transacción, que la categoría sea del hogar, `revisado=True`, los eventos del *outbox*, el aviso al *dashboard*) llega solo, porque es del *use case*. Sin el *use case*, este comando habría copiado las quince líneas de la *view* (como el *backoffice*: una copia más que mantener igual a mano). Una excepción, y conviene verla: los ids los lee **con el ORM** (`concepto__icontains`), no pidiéndolos a `IMovimientoQueryService` como defiende §3.9. Es el atajo de un ejercicio, y tiene el coste que §3.9 avisa: su búsqueda no es la de la API (`_filtrar` busca también en comercio y notas). Lo correcto sería pedir los ids con `FiltrosMovimientosQuery(busqueda=(concepto,))`.

```python
# backend/finanzas/tests/management/commands/test_recategorizar.py
"""Ejercicio 2 del módulo 87: el mismo use case desde otro adapter de entrada, un comando de consola."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from conftest import CategoriaFactory, CuentaFactory, MovimientoFactory
from eventos.models import EventoPendiente
from finanzas.models import Movimiento

pytestmark = pytest.mark.django_db


def test_recategorizar_desde_la_consola(hogar_con_roles):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    super_ = CategoriaFactory(hogar=hogar, nombre="Supermercado")
    MovimientoFactory.create_batch(2, cuenta=cuenta, concepto="MERCADONA 0042", revisado=False)
    MovimientoFactory(cuenta=cuenta, concepto="Cine")
    EventoPendiente.objects.all().delete()
    salida = StringIO()
    argumentos = ["--hogar", hogar.pk, "--concepto", "mercadona", "--categoria", "supermercado"]

    call_command("recategorizar", "--usuario", roles["miembro"].email, *argumentos, stdout=salida)

    assert "2 movimientos pasan a «Supermercado»" in salida.getvalue()
    assert Movimiento.objects.filter(categoria=super_, revisado=True).count() == 2
    assert EventoPendiente.objects.count() == 2  # el outbox, gratis: lo publica el use case
    with pytest.raises(CommandError, match="Tu rol en este hogar no permite esta acción"):
        call_command("recategorizar", "--usuario", roles["lector"].email, *argumentos)
```

### 3. ¿De quién es la transacción?

```python
# backend/finanzas/tests/infrastructure/test_container.py
"""Ejercicio 3 del módulo 87: si publicar el evento falla, no queda nada. El use case es dueño de la transacción."""

import pytest

from conftest import CuentaFactory
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.models import RegistroAuditoria
from finanzas.infrastructure import container
from finanzas.models import Movimiento

pytestmark = pytest.mark.django_db


class PublicadorRoto(IPublicadorEventos):
    def publicar(self, *eventos):
        raise ConnectionError("el outbox no responde")


def test_el_use_case_es_dueno_de_la_transaccion(hogar_con_roles, cliente, monkeypatch):
    hogar, roles = hogar_con_roles
    cuenta = CuentaFactory(hogar=hogar)
    monkeypatch.setattr(container, "PublicadorEventosDjango", PublicadorRoto)  # una pieza, sin tocar código
    c = cliente(roles["miembro"])
    c.raise_request_exception = False

    r = c.post(
        f"/api/v1/hogares/{hogar.pk}/movimientos/",
        {"fecha": "2026-10-01", "importe": "-12.50", "concepto": "Pan", "cuenta": cuenta.pk},
    )

    assert r.status_code == 500
    # el INSERT del movimiento y el de la auditoría ya se habían hecho: se deshacen con la transacción
    assert not Movimiento.objects.exists() and not RegistroAuditoria.objects.exists()
```

`monkeypatch.setattr(container, "PublicadorEventosDjango", PublicadorRoto)` cambia **una** pieza para toda la petición: la *view* pide el *use case* al contenedor y lo recibe con el publicador roto (que hereda de `IPublicadorEventos`, como cualquier *adapter*). El `POST` da 500 (un `ConnectionError` no es un error de dominio) y, como el *use case* abrió la transacción **antes** de guardar, el `INSERT` del movimiento y el de la auditoría se deshacen.

La contraprueba: con una unidad de trabajo que no hace nada en el contenedor (`monkeypatch.setattr(container, "UnidadDeTrabajoDjango", SinTransaccion)`), el mismo test falla. `SinTransaccion` se escribe en el propio test, para la prueba, y se quita después:

```python
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo


class SinTransaccion(IUnidadDeTrabajo):  # entra y sale sin abrir nada
    def __enter__(self):
        return None

    def __exit__(self, *excepcion):
        return None
```

Hereda de la interfaz, como `PublicadorRoto`: sin sus dos métodos no se podría instanciar. Con ella, el test dice:

```text
E       assert (not True)
E        +  where True = exists()
E        +    where exists = <django.db.models.manager.ManagerFromMovimientoQuerySet object at 0x7f6d177fc7d0>.exists
```

El movimiento se queda guardado sin su evento: lo que el `@transaction.atomic` de la *view* evitaba desde el módulo 73, ahora fijado por un test en el sitio donde vive la transacción.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>¿Qué es la arquitectura hexagonal y qué problema resuelve?</summary>

Es separar la lógica de negocio (dominio y *use cases*) de todo lo que es tecnología (HTTP, base de datos, colas), de forma que **las dependencias apunten hacia dentro**: el núcleo declara lo que necesita como interfaces (*ports*) y la tecnología las implementa como *adapters*. Resuelve tres problemas: la lógica deja de estar repartida entre *views*, modelos y *signals*; se puede probar sin infraestructura (en milisegundos); y la misma operación se reutiliza desde cualquier entrada (API, cola, CLI, un agente de IA) con sus reglas, permisos y transacción. En mi proyecto lo apliqué a un *backend* Django sin cambiar lo que ve el *frontend*: mismo esquema OpenAPI, mismos errores, y las reglas que estaban en *serializers* y *constraints* pasaron a valer para cualquier punto de entrada.
</details>

<details>
<summary>¿En qué se diferencia de una arquitectura en capas clásica?</summary>

En la dirección de las dependencias. En capas clásicas, la lógica de negocio depende de la capa de datos (importa el ORM). En hexagonal, la capa de datos depende del dominio: implementa una interfaz que el dominio define. Por eso el núcleo no conoce el ORM y se puede probar con *fakes*. *Clean Architecture* y *Onion* son la misma idea con otros dibujos; lo que importa es la regla de dependencias, y que algo (import-linter, en mi caso) la haga cumplir.
</details>

<details>
<summary>¿Cómo organizas las carpetas de una app hexagonal?</summary>

Por tipo de pieza dentro de cada capa, y un archivo por clase. `domain/` con `bo/`, `vo/`, `enums/`, `exceptions/`, `events/`, `services/`, `read_models/` y `repositories/` (las interfaces, con prefijo `i_`); `application/` con un paquete por *use case* (su interfaz, su implementación y sus DTOs) más `shared/dtos/` y `ports/`; `infrastructure/` con `api/v1/` (*views*, *serializers*, el `urls.py` de la app), `database/` (`models/`, `repositories/`, `mappers/`) y el `container.py`. Los tests, en espejo. Cuesta *boilerplate*, pero al abrir la app se ve qué hace sin leer código, y la misma estructura vale para Django y para FastAPI.
</details>

<details>
<summary>¿En qué se diferencia un DTO de un <i>serializer</i> de DRF (o de un <i>schema</i> de FastAPI)?</summary>

El *serializer* (o el *schema* de Pydantic de la API) es el ***adapter* HTTP**: parsea y valida el JSON, documenta OpenAPI, sabe de `request`, de códigos de estado y de qué campos son de solo lectura. El DTO es el **contrato del *use case***: una *dataclass* inmutable con lo que entra (`RegistrarMovimientoInputDTO`: hogar, actor, ids y valores) o lo que sale (`MovimientoOutputDTO`, con tipos de Python, sin BOs). El *use case* no sabe si sus datos vienen de un *serializer*, de un comando de consola o de una *tool* de un agente; por eso no recibe el *serializer*. En mi proyecto el *serializer* produce los datos del InputDTO (`a_dominio()`) y la *view* construye el DTO con el actor y el hogar. Y en otros equipos los mismos DTOs se llaman *command model input/output*.
</details>

<details>
<summary>¿Dónde va la interfaz del lado de lectura (el <i>query service</i>) y por qué?</summary>

En el dominio, junto a la de escritura (`domain/repositories/i_movimiento_query_service.py`): es un contrato que el núcleo necesita y que la infraestructura cumple. Consecuencia: como el dominio no puede importar `application`, el *query service* no puede devolver un OutputDTO; devuelve ***read models*** definidos en el dominio (*dataclasses* inmutables y planas) y, si pagina, una `Pagina[T]` genérica; el *use case* de consulta los traduce a sus OutputDTOs. Y va por la interfaz **todo** lo que se lee, también los listados paginados: el `QuerySet` (con sus `select_related`, filtros y paginación por cursor) se queda dentro del *query service*. Así la frontera de lectura es la misma para la API, un comando o una *tool* de un agente, que no tienen el paginador de DRF; la API traduce los query params a la *query* y la `Pagina` al JSON de siempre.
</details>

<details>
<summary>¿Qué diferencia hay entre un <i>command</i> y una <i>query</i> en tu arquitectura?</summary>

Un *command* cambia el estado: su *use case* exige el rol, abre la transacción (`with self.uow:`), carga BOs con un *command repository*, les pide que cambien (las reglas son suyas), guarda, audita y publica eventos. Una *query* no cambia nada: su *use case* exige el rol y pide a un *query service* un *read model*, sin transacción ni eventos, con todo el ORM (agregaciones, ventanas, `values`) y sin cargar BOs. No se mezclan: un *command repository* no tiene `listar`, y un *use case* de consulta no tiene repositorios de escritura. Es CQRS sin dos bases de datos: el mismo PostgreSQL, dos modelos (BOs para escribir, *read models* para leer). Donde sí compensa separar el almacenamiento (la proyección de estadísticas, alimentada por Kafka), es CQRS completo.
</details>

<details>
<summary>¿Cómo encajas Django en una arquitectura hexagonal sin pelearte con él?</summary>

Django se queda en el borde. Los modelos son de la base de datos (`infrastructure/database/models/`, uno por archivo, con un `models.py` que es la puerta de entrada porque Django los busca ahí); las *migrations* no cambian, y los modelos conservan su nombre de clase para no generar un `RenameModel`. Los BOs son *dataclasses* y un *mapper* los traduce. DRF es el *adapter* de entrada: los *serializers* validan formato y producen el InputDTO; un *exception handler* central traduce los errores del dominio. Y la lectura no pasa por BOs: *query services* con `QuerySet`, para no perder `select_related`, anotaciones, paginación por cursor ni `django-filter`. Detalles que muerden: las *tasks* de Celery cambian de nombre al moverlas (`name=` explícito) y los *docstrings* de las *views* acaban en OpenAPI.
</details>

<details>
<summary>¿Dónde pones la transacción y por qué ahí?</summary>

En el *use case*, con un *port* `IUnidadDeTrabajo` (en Django, `transaction.atomic`). Es el único que sabe qué forma una operación completa: el movimiento, su auditoría y su evento del *outbox* van juntos o no van. Si la transacción está en la *view*, cualquier otra entrada (una *task*, un comando) tiene que acordarse de abrirla; sin ella, el movimiento y su evento irían en dos transacciones. Los avisos internos (invalidar *cache*, encolar tareas) se programan con `on_commit`, para no reaccionar a algo que luego se deshace. Y lo pruebo: un test cambia el publicador del contenedor por uno que falla y comprueba que no queda nada.
</details>

<details>
<summary>¿Cómo pruebas cada capa? ¿Usas <i>mocks</i>?</summary>

Dominio: tests unitarios puros, sin nada. *Use cases*: con *fakes* en memoria (un *fake* por interfaz, que hereda de ella: repositorios, auditoría, publicador, reloj y una unidad de trabajo que deshace de verdad), no con *mocks*: compruebo el **estado** final (qué se guardó, qué se publicó), no qué métodos se llamaron, así los tests no se rompen al refactorizar. Infraestructura: con PostgreSQL real. Y *contract tests*: los mismos tests contra el *fake* y contra el repositorio del ORM, para que el *fake* no mienta. Los de dominio y *use cases* (55) corren en medio segundo sin base de datos, en un *job* del CI que no tiene PostgreSQL.
</details>

<details>
<summary>¿Cómo evitas que la arquitectura se degrade con el tiempo?</summary>

Con reglas ejecutables en el CI. Uso import-linter con tres contratos: el dominio y los *use cases* no pueden importar Django, DRF ni Celery (ni indirectamente); dentro de cada app, cada capa (cada carpeta de la estructura) solo importa las de debajo; y el *shared kernel* no depende de ninguna app. Si alguien importa el modelo en el dominio "solo esta vez", el *pull request* no pasa y el mensaje dice la línea exacta. Además, un `docs/arquitectura.md` con el árbol y las convenciones, para que lo nuevo se haga igual.
</details>

<details>
<summary>¿Qué es un <i>anemic domain model</i>?</summary>

Un dominio de objetos sin comportamiento (solo datos, como DTOs) y unos *services* que lo hacen todo. Las reglas quedan sueltas y un objeto puede existir en un estado inválido hasta que alguien llama al *service* correcto. Martin Fowler lo llama antipatrón porque pagas el coste de un modelo de dominio sin su beneficio. Lo evito con BOs que validan sus invariantes al construirse y al cambiar (un movimiento con importe cero no puede existir; una categoría no puede ser madre de sí misma) y *value objects* (`Dinero` con su redondeo). Los *domain services* quedan para lo que no es de un BO.
</details>

<details>
<summary>¿Cuándo NO usarías arquitectura hexagonal?</summary>

En un CRUD sin reglas (DRF con `ModelViewSet` es imbatible), en un prototipo, en algo sobre todo de lectura o *reporting*, o en un equipo que no va a vigilar las capas. En mi proyecto, las cuentas se quedaron como CRUD: un *use case* que solo hace `repo.guardar()` es ceremonia. La regla que sigo: se extrae a *use case* cuando aparece la primera regla o el primer efecto (auditoría, eventos). Así pasó con el borrado de cuentas: cuando su regla (una cuenta con movimientos no se borra) pasó al núcleo (la excepción y la pregunta, en el dominio; la comprobación, en el *use case*), solo esa operación salió a un *use case*.
</details>

<details>
<summary>¿Cómo refactorizaste sin romper nada?</summary>

En pasos pequeños con la suite completa en verde en cada uno, empezando por lo que no depende de nada (el *shared kernel*, el dominio con sus tests) y terminando por mover modelos y *views*. Antes, fijé el comportamiento observable: el esquema OpenAPI generado (después tenía que ser byte a byte igual), `makemigrations --check`, *characterization tests* (la auditoría da los mismos cambios que antes) y que el mensaje del *outbox* no cambiara. Y detalles de despliegue: el nombre de la *task* de Celery, la clave de la *cache* con versión de formato, y una red de seguridad para el código que todavía no pasa por los *use cases*.
</details>

<details>
<summary><code>ABC</code> o <code>Protocol</code> para las interfaces?</summary>

En mi proyecto, `ABC`: cada interfaz es una clase abstracta con `@abstractmethod` y las implementaciones (la del ORM y el *fake*) heredan de ella. El contrato es explícito, el IDE salta de la interfaz a sus implementaciones, y si falta un método Python no deja instanciar la clase (`TypeError`), sin esperar a un *type checker*. `Protocol` (PEP 544, *structural typing*) también vale: basta con tener los métodos, sin heredar, y los *adapters* no dependen de nada; el precio es que el olvido de un método solo lo ve mypy o pyright. En equipos grandes prefiero lo explícito, y es la convención que más se encuentra en proyectos FastAPI y Django hexagonales.
</details>

<details>
<summary>¿Por qué la <i>factory</i> de un <i>use case</i> no vive junto a él, en <code>application/</code>?</summary>

Porque montar un *use case* exige nombrar los *adapters* concretos (el repositorio del ORM, la auditoría de Django), y `application` no puede importar `infrastructure`: rompería la regla de dependencias, y import-linter lo pararía. Esa *factory* es una función en `infrastructure/container.py`, el *composition root*: el único sitio que conoce a la vez los *use cases* y los *adapters*. Devuelve la interfaz del *use case*, así quien lo pide (una *view*, una *task*) solo depende del contrato, y en un test se cambia una pieza con `monkeypatch`.
</details>
