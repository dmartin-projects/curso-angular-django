# 88b · Ampliación: arquitectura hexagonal (II·b): hogares, usuarios, tickets e importaciones

> **El módulo 88 se lee en tres partes:** 88a (las decisiones, `core` y lo que ofrece finanzas) · **88b** (hogares, usuarios, tickets e importaciones) · 88c (eventos, informes, notificaciones, *backoffice*, la alarma, import-linter y los tests). Los apartados siguen la numeración del módulo entero (§0, §1…), así que una referencia como «88b §6» lleva a su parte.

> Viene de **88a**: lo que ya se ha hecho está allí. El código de referencia está en los *commits* `88` y `88 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.

> **Lo que verás de más en `main`.** `main` trae también los ejercicios del 88 y lo que añaden los módulos siguientes. En estos archivos, lo que sobra respecto al texto no es de este módulo:
>
> | Archivo (sección) | En `main` verás además | Lo añade |
> |---|---|---|
> | `hogar_viewset.py` (§5.4) | `AceptaOAuth`, `scopes_por_accion`, `actor_de` y *step-up* al borrar | 90 y 92 |
> | `membresia.py`, `expulsar_miembro_use_case.py` y el contenedor de hogares (§5) | `IAuditable`, la auditoría y `salir_del_hogar` | ejercicios 1 y 3 del 88 (88c) |
> | `estado_cuenta.py` y `cuenta_command_repository_orm.py` (§6) | `con_otro_acceso`, `crear_verificada`… | 91 |
> | `i_sesiones.py`, `cambiar_contrasena_use_case.py` y el contenedor de usuarios (§6) | diez métodos en `ISesiones`, con su tabla de sesiones, y sin `sesiones_simple_jwt.py` | 92 |
> | `procesar_ticket_use_case.py`, el repositorio, el publicador, la *task* y el contenedor de tickets (§7) | `AplicadorDeLectura`, `IColaDeTickets` y `url_del_archivo`; en el contenedor, también `lector_de_tickets()` | 86b; 97 |

> **Dos archivos parten de los ejercicios del 84.** El *diff* de `tickets/metricas.py` (§7.5: la métrica de tickets atascados, ejercicio 2 del 84) y las métricas de negocio del publicador de importaciones (§8.3, ejercicio 1 del 84). Si no hiciste esos ejercicios, no tienes ese archivo ni esas líneas: sáltate el *diff* de §7.5 y, en el publicador de §8.3, las líneas de `_medidor`, `importaciones` y `movimientos_creados` (con sus `.add()`) y el *import* de `metrics`. El resto del módulo no depende de ellos.

---

## 5. hogares

La app que usan todas: la base de las vistas anidadas (`/hogares/{h}/…`), los permisos por rol y `hogar_creado`. Tenía un `services.py` con `crear_hogar`, `cambiar_rol`, `invitar` y `aceptar_invitacion`; editar y borrar el hogar y expulsar a un miembro eran los `ModelViewSet`/`DestroyModelMixin` genéricos de DRF.

| En el 87 (Django idiomático) | En el 88 |
|---|---|
| `models.py` | `infrastructure/database/models/{hogar,membresia,invitacion}_model.py` (y `models.py` es la puerta de entrada) |
| `services.py` | `domain/bo/` y `domain/services/administradores.py` (reglas) + un paquete por *use case* en `application/` |
| `exceptions.py` | `domain/exceptions/` (una por archivo, con sufijo `Exception`) |
| `signals.py` | `infrastructure/signals/hogares_signals.py` |
| `tasks.py` | `infrastructure/tasks/enviar_invitacion_task.py` (+ `tasks.py` que la reexporta, 88a §3.5) |
| `permissions.py`, `api/base.py` | `infrastructure/api/base/{rol_en_hogar,hogar_desde_url_mixin,del_hogar_mixin,del_hogar_viewset}.py` |
| `api/{views,serializers,urls}.py` | `infrastructure/api/v1/{views,serializers,presenters}/` y `urls.py` |
| — | `domain/events/`, `domain/repositories/` (*command repositories*, *query services* y su `queries/`), `domain/read_models/`, `infrastructure/database/{mappers,repositories}/`, `infrastructure/messaging/`, `infrastructure/signals/receivers.py`, `infrastructure/container.py` |

El árbol completo, el mismo que el de finanzas en el 87:

```text
hogares/
├── application/
│   ├── aceptar_invitacion_use_case/
│   │   ├── dtos/
│   │   │   └── aceptar_invitacion_input_dto.py
│   │   ├── aceptar_invitacion_use_case.py
│   │   └── i_aceptar_invitacion_use_case.py
│   ├── cambiar_rol_use_case/
│   │   ├── dtos/
│   │   │   └── cambiar_rol_input_dto.py
│   │   ├── cambiar_rol_use_case.py
│   │   └── i_cambiar_rol_use_case.py
│   ├── crear_hogar_use_case/
│   │   ├── dtos/
│   │   │   └── crear_hogar_input_dto.py
│   │   ├── crear_hogar_use_case.py
│   │   └── i_crear_hogar_use_case.py
│   ├── eliminar_hogar_use_case/
│   │   ├── dtos/
│   │   │   └── eliminar_hogar_input_dto.py
│   │   ├── eliminar_hogar_use_case.py
│   │   └── i_eliminar_hogar_use_case.py
│   ├── expulsar_miembro_use_case/
│   │   ├── dtos/
│   │   │   └── expulsar_miembro_input_dto.py
│   │   ├── expulsar_miembro_use_case.py
│   │   └── i_expulsar_miembro_use_case.py
│   ├── invitar_use_case/
│   │   ├── dtos/
│   │   │   ├── invitacion_output_dto.py
│   │   │   └── invitar_input_dto.py
│   │   ├── i_invitar_use_case.py
│   │   └── invitar_use_case.py
│   ├── listar_hogares_use_case/
│   │   ├── dtos/
│   │   │   └── listar_hogares_input_dto.py
│   │   ├── i_listar_hogares_use_case.py
│   │   └── listar_hogares_use_case.py
│   ├── listar_miembros_use_case/
│   │   ├── dtos/
│   │   │   └── listar_miembros_input_dto.py
│   │   ├── i_listar_miembros_use_case.py
│   │   └── listar_miembros_use_case.py
│   ├── modificar_hogar_use_case/
│   │   ├── dtos/
│   │   │   └── modificar_hogar_input_dto.py
│   │   ├── i_modificar_hogar_use_case.py
│   │   └── modificar_hogar_use_case.py
│   ├── obtener_hogar_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_hogar_input_dto.py
│   │   ├── i_obtener_hogar_use_case.py
│   │   └── obtener_hogar_use_case.py
│   ├── obtener_invitacion_use_case/
│   │   ├── dtos/
│   │   │   ├── invitacion_listada_output_dto.py
│   │   │   └── obtener_invitacion_input_dto.py
│   │   ├── i_obtener_invitacion_use_case.py
│   │   └── obtener_invitacion_use_case.py
│   ├── obtener_miembro_use_case/
│   │   ├── dtos/
│   │   │   └── obtener_miembro_input_dto.py
│   │   ├── i_obtener_miembro_use_case.py
│   │   └── obtener_miembro_use_case.py
│   └── shared/
│       └── dtos/
│           ├── hogar_listado_output_dto.py
│           ├── hogar_output_dto.py
│           ├── membresia_output_dto.py
│           └── miembro_listado_output_dto.py
├── domain/
│   ├── bo/
│   │   ├── hogar.py
│   │   ├── invitacion.py
│   │   └── membresia.py
│   ├── events/
│   │   ├── hogar_creado_event.py
│   │   ├── invitacion_enviada_event.py
│   │   ├── miembro_anadido_event.py
│   │   ├── miembro_expulsado_event.py
│   │   └── rol_cambiado_event.py
│   ├── exceptions/
│   │   ├── hogar_no_encontrado_exception.py
│   │   ├── invitacion_no_valida_exception.py
│   │   ├── miembro_no_encontrado_exception.py
│   │   ├── nombre_vacio_exception.py
│   │   ├── ultimo_administrador_exception.py
│   │   ├── ya_es_miembro_exception.py
│   │   └── zona_horaria_no_valida_exception.py
│   ├── read_models/
│   │   ├── hogar_listado.py
│   │   ├── invitacion_listada.py
│   │   └── miembro_listado.py
│   ├── repositories/
│   │   ├── queries/
│   │   │   └── hogares_query.py
│   │   ├── i_hogar_command_repository.py
│   │   ├── i_hogar_query_service.py
│   │   ├── i_invitacion_command_repository.py
│   │   ├── i_invitacion_query_service.py
│   │   ├── i_membresia_command_repository.py
│   │   └── i_miembro_query_service.py
│   └── services/
│       └── administradores.py
├── infrastructure/
│   ├── api/
│   │   ├── base/
│   │   │   ├── del_hogar_mixin.py
│   │   │   ├── del_hogar_viewset.py
│   │   │   ├── hogar_desde_url_mixin.py
│   │   │   └── rol_en_hogar.py
│   │   └── v1/
│   │       ├── presenters/
│   │       │   ├── hogar_presenter.py
│   │       │   ├── invitacion_presenter.py
│   │       │   └── miembro_presenter.py
│   │       ├── serializers/
│   │       │   ├── hogar_serializer.py
│   │       │   ├── invitacion_serializer.py
│   │       │   ├── invitar_serializer.py
│   │       │   └── miembro_serializer.py
│   │       ├── views/
│   │       │   ├── aceptar_invitacion_view.py
│   │       │   ├── hogar_viewset.py
│   │       │   └── miembros_viewset.py
│   │       └── urls.py
│   ├── database/
│   │   ├── mappers/
│   │   │   ├── hogar_mapper.py
│   │   │   ├── invitacion_mapper.py
│   │   │   └── membresia_mapper.py
│   │   ├── models/
│   │   │   ├── hogar_model.py
│   │   │   ├── invitacion_model.py
│   │   │   └── membresia_model.py
│   │   └── repositories/
│   │       ├── hogar_command_repository_orm.py
│   │       ├── hogar_query_service_orm.py
│   │       ├── invitacion_command_repository_orm.py
│   │       ├── invitacion_query_service_orm.py
│   │       ├── membresia_command_repository_orm.py
│   │       └── miembro_query_service_orm.py
│   ├── messaging/
│   │   └── publicador_eventos_django.py
│   ├── signals/
│   │   ├── hogares_signals.py
│   │   └── receivers.py
│   ├── tasks/
│   │   └── enviar_invitacion_task.py
│   └── container.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
├── apps.py
├── models.py
└── tasks.py
```

### 5.1 El dominio

```python
# hogares/domain/bo/hogar.py — el hogar (módulos 36, 71 y 88)
from dataclasses import dataclass, fields, replace
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from hogares.domain.exceptions.nombre_vacio_exception import NombreVacioException
from hogares.domain.exceptions.zona_horaria_no_valida_exception import ZonaHorariaNoValidaException

EDITABLES = frozenset({"nombre", "moneda", "zona_horaria"})


# ── Regla suelta: la usa el BO y, para dar todos los errores del formulario a la vez, el serializer ──
def comprobar_zona_horaria(zona: str) -> str:
    """Una zona de la base de datos IANA: el dashboard calcula "el mes de hoy" con ZoneInfo(hogar.zona_horaria)."""
    try:
        ZoneInfo(zona)
    except (ZoneInfoNotFoundError, ValueError):  # ValueError: rutas raras ("../x"), cadena vacía
        raise ZonaHorariaNoValidaException() from None
    return zona


@dataclass(eq=False)
class Hogar:
    nombre: str
    moneda: str = "EUR"
    zona_horaria: str = "Europe/Madrid"
    id: int | None = None

    def __post_init__(self):
        self.nombre = self.nombre.strip()
        if not self.nombre:
            raise NombreVacioException()
        comprobar_zona_horaria(self.zona_horaria)

    def modificar(self, **cambios) -> None:
        if desconocidos := cambios.keys() - EDITABLES:
            raise TypeError(f"No se pueden modificar: {sorted(desconocidos)}")
        nuevo = replace(self, **cambios)  # valida antes de tocar nada
        for f in fields(self):
            setattr(self, f.name, getattr(nuevo, f.name))
```

```python
# hogares/domain/bo/membresia.py — quién pertenece a un hogar y con qué rol (módulos 36, 71 y 88)
from dataclasses import dataclass

from core.domain.enums.rol import Rol


@dataclass(eq=False)
class Membresia:
    hogar_id: int
    usuario_id: int
    rol: Rol = Rol.MIEMBRO
    id: int | None = None

    def __post_init__(self):
        self.rol = Rol(self.rol)

    @property
    def es_admin(self) -> bool:
        return self.rol == Rol.ADMIN
```

```python
# hogares/domain/services/administradores.py — LA regla de los miembros: un hogar necesita un administrador (módulo 88)
from hogares.domain.bo.membresia import Membresia
from hogares.domain.exceptions.ultimo_administrador_exception import UltimoAdministradorException


def exigir_otro_admin(membresia: Membresia, admins: int) -> None:
    """Un hogar necesita al menos un administrador: el último no puede dejar de serlo… ni irse (módulos 71 y 88).

    `admins`: cuántos tiene el hogar AHORA (contados con las filas bloqueadas: dos peticiones a la vez no pueden
    quitar cada una a uno de los dos últimos).
    """
    if membresia.es_admin and admins <= 1:
        raise UltimoAdministradorException()
```

```python
# hogares/domain/bo/invitacion.py — entrar en un hogar por invitación (módulos 71 y 88)
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import ClassVar

from core.domain.enums.rol import Rol
from hogares.domain.bo.membresia import Membresia
from hogares.domain.exceptions.invitacion_no_valida_exception import InvitacionNoValidaException

VIGENCIA_INVITACION = timedelta(days=7)


def normalizar_email(email: str) -> str:
    return email.strip().lower()


def token_de_invitacion() -> str:
    return secrets.token_urlsafe(32)


@dataclass(eq=False)
class Invitacion:
    hogar_id: int
    email: str
    rol: Rol
    caduca: datetime
    invitado_por_id: int | None = None
    token: str = ""
    aceptada: datetime | None = None
    id: int | None = None

    tipo: ClassVar[str] = "hogares.invitacion"

    def __post_init__(self):
        self.email = normalizar_email(self.email)
        self.rol = Rol(self.rol)
        self.token = self.token or token_de_invitacion()

    @classmethod
    def nueva(
        cls, *, hogar_id: int, email: str, rol: Rol, invitado_por_id: int | None, ahora: datetime
    ) -> "Invitacion":
        return cls(
            hogar_id=hogar_id, email=email, rol=rol, invitado_por_id=invitado_por_id, caduca=ahora + VIGENCIA_INVITACION
        )

    def renovar(self, *, rol: Rol, invitado_por_id: int | None, ahora: datetime) -> None:
        """Invitar otra vez al mismo email: la misma invitación, con el rol nuevo y otros siete días."""
        self.rol, self.invitado_por_id, self.caduca = Rol(rol), invitado_por_id, ahora + VIGENCIA_INVITACION

    def vigente(self, ahora: datetime) -> bool:
        return self.aceptada is None and self.caduca > ahora

    def aceptar(self, *, usuario_id: int, email: str, ahora: datetime) -> Membresia:
        """Solo la persona invitada (su email), una vez y antes de que caduque."""
        if not self.vigente(ahora) or self.email != normalizar_email(email):
            raise InvitacionNoValidaException()
        self.aceptada = ahora
        return Membresia(hogar_id=self.hogar_id, usuario_id=usuario_id, rol=self.rol)
```

- **`Hogar`** valida nombre y zona horaria al construirse y al modificarse (`replace` vuelve a pasar por `__post_init__`, como los BOs del 87). La zona se comprueba contra la base de datos IANA con `ZoneInfo`: el *dashboard* calcula "el mes de hoy" en la zona del hogar.
- **`exigir_otro_admin`** es **la** regla de los miembros, un *domain service*: un hogar necesita un administrador. La usan cambiar de rol y expulsar (o salir: ejercicio 1). El número de administradores llega contado con las filas bloqueadas (§5.3), para que dos peticiones simultáneas no quiten cada una a uno de los dos últimos.
- **`Invitacion`** sabe renovarse (invitar otra vez al mismo email: mismo enlace, rol nuevo, otros siete días), si está vigente y quién puede aceptarla (solo el email invitado, una vez, antes de que caduque). La hora se la da el *use case* (`IReloj.ahora()`): el BO no mira el reloj.

Las interfaces de escritura, una por BO, y las de lectura (88a §2.10):

```python
# hogares/domain/repositories/i_membresia_command_repository.py (módulo 88)
from abc import ABC, abstractmethod

from hogares.domain.bo.membresia import Membresia


class IMembresiaCommandRepository(ABC):
    @abstractmethod
    def obtener(self, hogar_id: int, membresia_id: int, *, bloquear: bool = False) -> Membresia:
        """De ESE hogar, o MiembroNoEncontradoException."""

    @abstractmethod
    def admins(self, hogar_id: int) -> int:
        """Cuántos administradores tiene, con sus filas BLOQUEADAS hasta el final de la transacción. Se llama ANTES de
        bloquear ninguna otra membresía del hogar: así todas las peticiones bloquean en el mismo orden."""

    @abstractmethod
    def es_miembro(self, hogar_id: int, *, usuario_id: int | None = None, email: str | None = None) -> bool: ...

    @abstractmethod
    def guardar(self, membresia: Membresia) -> None:
        """Inserta o actualiza. Ya era miembro (la UniqueConstraint membresia_unica): YaEsMiembroException."""

    @abstractmethod
    def eliminar(self, membresia: Membresia) -> None: ...
```

```python
# hogares/domain/repositories/i_hogar_query_service.py (módulo 88)
from abc import ABC, abstractmethod

from core.domain.read_models.pagina import Pagina
from hogares.domain.read_models.hogar_listado import HogarListado
from hogares.domain.repositories.queries.hogares_query import HogaresQuery


class IHogarQueryService(ABC):
    @abstractmethod
    def listar(self, query: HogaresQuery) -> Pagina[HogarListado]:
        """Los hogares de la persona con su rol en cada uno y cuántos miembros tiene (una consulta)."""

    @abstractmethod
    def detalle(self, usuario_id: int, hogar_id: int) -> HogarListado | None:
        """El hogar si la persona es miembro; si no, None (para ella no existe)."""
```

### 5.2 Los *use cases*

```python
# hogares/application/crear_hogar_use_case/crear_hogar_use_case.py (módulos 71 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from hogares.application.crear_hogar_use_case.dtos.crear_hogar_input_dto import CrearHogarInputDTO
from hogares.application.crear_hogar_use_case.i_crear_hogar_use_case import ICrearHogarUseCase
from hogares.application.shared.dtos.hogar_output_dto import HogarOutputDTO
from hogares.domain.bo.hogar import Hogar
from hogares.domain.bo.membresia import Membresia
from hogares.domain.events.hogar_creado_event import HogarCreadoEvent
from hogares.domain.events.miembro_anadido_event import MiembroAnadidoEvent
from hogares.domain.repositories.i_hogar_command_repository import IHogarCommandRepository
from hogares.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository


class CrearHogarUseCase(ICrearHogarUseCase):
    """Sin rol_minimo: quien crea un hogar aún no tiene rol en él. Será su administrador."""

    def __init__(
        self,
        *,
        hogares: IHogarCommandRepository,
        miembros: IMembresiaCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.hogares, self.miembros, self.eventos, self.uow = hogares, miembros, eventos, uow

    def ejecutar(self, entrada: CrearHogarInputDTO) -> HogarOutputDTO:
        hogar = Hogar(nombre=entrada.nombre, moneda=entrada.moneda, zona_horaria=entrada.zona_horaria)
        with self.uow:
            self.hogares.guardar(hogar)
            admin = Membresia(hogar_id=hogar.id, usuario_id=entrada.usuario_id, rol=Rol.ADMIN)
            self.miembros.guardar(admin)
            # finanzas crea las categorías por defecto (módulo 72) DENTRO de esta transacción: nunca hay un hogar
            # sin sus categorías
            self.eventos.publicar(
                HogarCreadoEvent(hogar.id), MiembroAnadidoEvent(hogar.id, entrada.usuario_id, Rol.ADMIN)
            )
        return HogarOutputDTO.desde_bo(hogar)
```

```python
# hogares/application/expulsar_miembro_use_case/expulsar_miembro_use_case.py (módulos 71 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from hogares.application.expulsar_miembro_use_case.dtos.expulsar_miembro_input_dto import ExpulsarMiembroInputDTO
from hogares.application.expulsar_miembro_use_case.i_expulsar_miembro_use_case import IExpulsarMiembroUseCase
from hogares.domain.events.miembro_expulsado_event import MiembroExpulsadoEvent
from hogares.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from hogares.domain.services.administradores import exigir_otro_admin


class ExpulsarMiembroUseCase(IExpulsarMiembroUseCase):
    """Sacar a alguien del hogar. El último administrador no puede irse: el hogar se quedaría sin nadie que pudiera
    gestionarlo (la misma regla que al cambiar de rol: exigir_otro_admin)."""

    rol_minimo = Rol.ADMIN

    def __init__(self, *, miembros: IMembresiaCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo):
        self.miembros, self.eventos, self.uow = miembros, eventos, uow

    def ejecutar(self, entrada: ExpulsarMiembroInputDTO) -> None:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            admins = self.miembros.admins(entrada.hogar_id)  # primero los administradores: el orden de bloqueo de todos
            membresia = self.miembros.obtener(entrada.hogar_id, entrada.membresia_id, bloquear=True)
            exigir_otro_admin(membresia, admins)
            self.miembros.eliminar(membresia)
            self.eventos.publicar(MiembroExpulsadoEvent(entrada.hogar_id, membresia.usuario_id))
```

**El orden de los bloqueos es parte de la regla.** Los administradores, primero y en orden de *pk*; la membresía afectada, después. Al revés (la membresía y luego todos), dos administradores que se echan a la vez se quedan esperándose: A bloquea a X y pide a todos (espera a Y); B bloquea a Y y pide a todos (espera a X). PostgreSQL detecta el *deadlock* y aborta una de las dos: la regla se cumple, pero esa petición recibe un 500 en vez del 409 `ultimo_administrador`. Con el mismo orden en todas, la segunda **espera** a la primera, cuenta un solo administrador y contesta 409. El test, con dos hilos, en el 88c §15.5.

```python
# hogares/application/aceptar_invitacion_use_case/aceptar_invitacion_use_case.py (módulos 71 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from hogares.application.aceptar_invitacion_use_case.dtos.aceptar_invitacion_input_dto import AceptarInvitacionInputDTO
from hogares.application.aceptar_invitacion_use_case.i_aceptar_invitacion_use_case import IAceptarInvitacionUseCase
from hogares.application.shared.dtos.membresia_output_dto import MembresiaOutputDTO
from hogares.domain.events.miembro_anadido_event import MiembroAnadidoEvent
from hogares.domain.exceptions.invitacion_no_valida_exception import InvitacionNoValidaException
from hogares.domain.exceptions.ya_es_miembro_exception import YaEsMiembroException
from hogares.domain.repositories.i_invitacion_command_repository import IInvitacionCommandRepository
from hogares.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository


class AceptarInvitacionUseCase(IAceptarInvitacionUseCase):
    """Sin rol_minimo: quien acepta aún no es miembro. La regla es de la invitación (vigente, de su email)."""

    def __init__(
        self,
        *,
        invitaciones: IInvitacionCommandRepository,
        miembros: IMembresiaCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.invitaciones, self.miembros, self.eventos, self.uow, self.reloj = (
            invitaciones,
            miembros,
            eventos,
            uow,
            reloj,
        )

    def ejecutar(self, entrada: AceptarInvitacionInputDTO) -> MembresiaOutputDTO:
        with self.uow:
            invitacion = self.invitaciones.por_token(entrada.token)
            if invitacion is None:
                raise InvitacionNoValidaException()
            membresia = invitacion.aceptar(usuario_id=entrada.usuario_id, email=entrada.email, ahora=self.reloj.ahora())
            if self.miembros.es_miembro(invitacion.hogar_id, usuario_id=entrada.usuario_id):
                raise YaEsMiembroException()
            self.miembros.guardar(membresia)
            self.invitaciones.guardar(invitacion)
            self.eventos.publicar(MiembroAnadidoEvent(membresia.hogar_id, membresia.usuario_id, membresia.rol))
        return MembresiaOutputDTO.desde_bo(membresia)
```

- **`CrearHogarUseCase` no tiene `rol_minimo`**: quien crea un hogar aún no tiene rol en él. Será su administrador.
- **`HogarCreadoEvent` se publica dentro de la transacción** y el publicador lo envía en el acto (no `on_commit`): finanzas crea las categorías por defecto en la misma transacción. Y con `send()`, no `send_robust()`: si el *receiver* de finanzas falla, la excepción tiene que salir y deshacer la transacción (nunca hay un hogar sin sus categorías). Los avisos que salen en `on_commit` (`miembros_cambiados`, §5.3) sí van con `send_robust()`: lo avisado ya está guardado, y un *receiver* que falla no debe convertirlo en un 500.
- **`EliminarHogarUseCase` borra y ya**: lo que se lleva la cascada lo publican los *receivers* de cascada (88a §2.7, 88c §9.4).
- **`AceptarInvitacionUseCase` comprueba "ya es miembro" después de `aceptar()`**: primero las reglas de la invitación (vigente, del email correcto), después el estado del hogar. Y si dos peticiones aceptan a la vez, la *constraint* `membresia_unica` decide (§5.3).
- **Cada *use case* recibe solo lo que usa**: `ExpulsarMiembroUseCase` no tiene el repositorio de hogares; `InvitarUseCase` sí tiene el reloj; `EliminarHogarUseCase`, solo `hogares` y la transacción (no publica nada: lo que se va en cascada lo avisan los *receivers*).

### 5.3 Persistencia, publicador y contenedor

```python
# hogares/infrastructure/database/repositories/membresia_command_repository_orm.py — IMembresiaCommandRepository con el ORM (módulo 88)
from core.domain.enums.rol import Rol
from core.infrastructure.database.guardado import guardar_fila
from core.infrastructure.signals.red_de_seguridad import publicados_por_caso_de_uso
from hogares.domain.bo.membresia import Membresia
from hogares.domain.exceptions.miembro_no_encontrado_exception import MiembroNoEncontradoException
from hogares.domain.exceptions.ya_es_miembro_exception import YaEsMiembroException
from hogares.domain.repositories.i_membresia_command_repository import IMembresiaCommandRepository
from hogares.infrastructure.database.mappers.membresia_mapper import membresia_a_bo, membresia_a_modelo
from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel

CAMPOS = ["rol"]  # en un UPDATE solo cambia el rol


class MembresiaCommandRepositoryORM(IMembresiaCommandRepository):
    errores = {"membresia_unica": YaEsMiembroException}

    def obtener(self, hogar_id, membresia_id, *, bloquear=False):
        consulta = MembresiaModel.objects.filter(hogar_id=hogar_id, pk=membresia_id)
        fila = (consulta.select_for_update() if bloquear else consulta).first()
        if fila is None:
            raise MiembroNoEncontradoException()
        return membresia_a_bo(fila)

    def admins(self, hogar_id: int) -> int:
        # FOR UPDATE de los administradores (como el módulo 71): dos peticiones a la vez no pueden quitar cada una a
        # uno de los dos últimos. En orden de pk, y ANTES que cualquier otra membresía (los use cases lo llaman
        # primero): si A bloqueara a X y luego pidiera a todos, y B a Y y luego a todos, cada una esperaría a la otra
        # (deadlock: PostgreSQL aborta una y es un 500). (list(): PostgreSQL no admite FOR UPDATE con COUNT)
        filas = MembresiaModel.objects.select_for_update().filter(hogar_id=hogar_id, rol=Rol.ADMIN).order_by("pk")
        return len(list(filas.values("pk")))

    def es_miembro(self, hogar_id, *, usuario_id=None, email=None):
        filtro = {"usuario_id": usuario_id} if usuario_id is not None else {"usuario__email__iexact": email}
        return MembresiaModel.objects.filter(hogar_id=hogar_id, **filtro).exists()

    def guardar(self, membresia: Membresia) -> None:
        # marcada: sus eventos los publica el use case (la alarma la deja pasar). membresia_unica: YaEsMiembro, con
        # un savepoint (guardar_fila), como los repositorios de finanzas
        fila = publicados_por_caso_de_uso(membresia_a_modelo(membresia))
        guardar_fila(fila, CAMPOS, self.errores)
        membresia.id = fila.pk

    def eliminar(self, membresia: Membresia) -> None:
        publicados_por_caso_de_uso(
            MembresiaModel(pk=membresia.id, hogar_id=membresia.hogar_id, usuario_id=membresia.usuario_id)
        ).delete()
```

- `admins()` cuenta con `SELECT … FOR UPDATE` (en Python: PostgreSQL no admite `FOR UPDATE` con `COUNT`).
- `guardar()` traduce `membresia_unica` a `YaEsMiembroException` con `guardar_fila` (un *savepoint*), como los repositorios de finanzas.
- `publicados_por_caso_de_uso` marca las membresías que guarda: la alarma las deja pasar.

El *query service* de la API (los hogares del usuario con su rol anotado, paginados):

```python
# hogares/infrastructure/database/repositories/hogar_query_service_orm.py — IHogarQueryService con el ORM (módulo 88)
from django.db.models import Count, OuterRef, Subquery

from core.infrastructure.database import paginacion
from hogares.domain.read_models.hogar_listado import HogarListado
from hogares.domain.repositories.i_hogar_query_service import IHogarQueryService
from hogares.domain.repositories.queries.hogares_query import HogaresQuery
from hogares.infrastructure.database.models.hogar_model import Hogar as HogarModel
from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel


def _a_read_model(h: HogarModel) -> HogarListado:
    return HogarListado(
        id=h.pk,
        nombre=h.nombre,
        moneda=h.moneda,
        zona_horaria=h.zona_horaria,
        mi_rol=h.mi_rol,
        num_miembros=h.num_miembros,
        creado=h.creado,
    )


class HogarQueryServiceORM(IHogarQueryService):
    @staticmethod
    def _mis_hogares(usuario_id: int):
        """Los hogares del usuario con su rol en cada uno y cuántos miembros tiene (una consulta)."""
        mi_rol = MembresiaModel.objects.filter(hogar=OuterRef("pk"), usuario_id=usuario_id).values("rol")[:1]
        # pk__in y no filter(membresias__usuario_id=…): filtrar por la relación que luego se cuenta
        # deja en el JOIN solo MI membresía, y num_miembros saldría siempre 1 (módulo 71)
        mios = MembresiaModel.objects.filter(usuario_id=usuario_id).values("hogar_id")
        return HogarModel.objects.filter(pk__in=mios).annotate(
            mi_rol=Subquery(mi_rol), num_miembros=Count("membresias")
        )

    def listar(self, query: HogaresQuery):
        qs = self._mis_hogares(query.usuario_id).order_by(*(query.orden or ("nombre",)))
        return paginacion.por_numero(qs, query.paginacion, _a_read_model)

    def detalle(self, usuario_id, hogar_id):
        fila = self._mis_hogares(usuario_id).filter(pk=hogar_id).first()
        return None if fila is None else _a_read_model(fila)
```

El publicador traduce cada evento: el *outbox* en la transacción (`membresia_guardada`/`membresia_borrada` deciden qué estadísticas ve cada persona), y al confirmar, el aviso a los WebSockets (`miembros_cambiados`) y el email de la invitación:

```python
# hogares/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de los hogares (módulos 72, 76, 85 y 88)
#
# Los cambios de membresía los publica el use case y aquí se traducen: el outbox (Kafka), en la misma transacción;
# el aviso a los sockets, al confirmar.
from django.db import transaction
from django.utils.module_loading import import_string

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from eventos.application.ports.i_outbox import IOutbox
from hogares.domain.events.hogar_creado_event import HogarCreadoEvent
from hogares.domain.events.invitacion_enviada_event import InvitacionEnviadaEvent
from hogares.domain.events.miembro_anadido_event import MiembroAnadidoEvent
from hogares.domain.events.miembro_expulsado_event import MiembroExpulsadoEvent
from hogares.domain.events.rol_cambiado_event import RolCambiadoEvent
from hogares.infrastructure.database.models.hogar_model import Hogar as HogarModel
from hogares.infrastructure.signals import hogares_signals

ENVIAR_INVITACION = "hogares.tasks.enviar_invitacion"  # su ruta estable (core/infrastructure/tasks/ruta_estable.py)


def _grupos_cambiados(usuario_id: int) -> None:
    transaction.on_commit(
        lambda: hogares_signals.miembros_cambiados.send_robust(sender=HogarModel, usuario_id=usuario_id)
    )


class PublicadorEventosDjango(IPublicadorEventos):
    def __init__(self, *, outbox: IOutbox):
        self.outbox = outbox

    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case HogarCreadoEvent(hogar_id=hogar_id):
                    hogares_signals.hogar_creado.send(sender=HogarModel, hogar_id=hogar_id)  # ya, en esta transacción
                case MiembroAnadidoEvent(hogar_id=h, usuario_id=u, rol=rol):
                    self.outbox.membresia_guardada(h, u, rol)
                    _grupos_cambiados(u)
                case RolCambiadoEvent(hogar_id=h, usuario_id=u, rol=rol):
                    self.outbox.membresia_guardada(h, u, rol)  # el rol decide qué estadísticas puede ver
                case MiembroExpulsadoEvent(hogar_id=h, usuario_id=u):
                    self.outbox.membresia_borrada(h, u)
                    _grupos_cambiados(u)
                case InvitacionEnviadaEvent(invitacion_id=pk):
                    # La tarea por su ruta, como la busca el worker: el publicador no importa tasks/, que está por
                    # encima en las capas (como las de Celery por su nombre)
                    transaction.on_commit(lambda pk=pk: import_string(ENVIAR_INVITACION).enqueue(pk))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

```python
# hogares/infrastructure/signals/hogares_signals.py — el contrato de los hogares con las demás apps (módulos 72, 76 y 88)
from django.dispatch import Signal

# Argumentos: hogar_id. Se envía DENTRO de la transacción que crea el hogar: finanzas crea sus categorías por
# defecto en ella (módulo 72). Solo el id: quien escucha no recibe modelos de otra app.
hogar_creado = Signal()

# Argumentos: usuario_id. Al confirmarse un alta o una baja: el WebSocket de esa persona cambia de grupos (módulo 76).
miembros_cambiados = Signal()
```

```python
# hogares/infrastructure/container.py — composition root de los hogares (módulo 88)
from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from eventos.infrastructure import container as eventos
from hogares.application.aceptar_invitacion_use_case.aceptar_invitacion_use_case import AceptarInvitacionUseCase
from hogares.application.aceptar_invitacion_use_case.i_aceptar_invitacion_use_case import IAceptarInvitacionUseCase
from hogares.application.cambiar_rol_use_case.cambiar_rol_use_case import CambiarRolUseCase
from hogares.application.cambiar_rol_use_case.i_cambiar_rol_use_case import ICambiarRolUseCase
from hogares.application.crear_hogar_use_case.crear_hogar_use_case import CrearHogarUseCase
from hogares.application.crear_hogar_use_case.i_crear_hogar_use_case import ICrearHogarUseCase
from hogares.application.eliminar_hogar_use_case.eliminar_hogar_use_case import EliminarHogarUseCase
from hogares.application.eliminar_hogar_use_case.i_eliminar_hogar_use_case import IEliminarHogarUseCase
from hogares.application.expulsar_miembro_use_case.expulsar_miembro_use_case import ExpulsarMiembroUseCase
from hogares.application.expulsar_miembro_use_case.i_expulsar_miembro_use_case import IExpulsarMiembroUseCase
from hogares.application.invitar_use_case.i_invitar_use_case import IInvitarUseCase
from hogares.application.invitar_use_case.invitar_use_case import InvitarUseCase
from hogares.application.listar_hogares_use_case.i_listar_hogares_use_case import IListarHogaresUseCase
from hogares.application.listar_hogares_use_case.listar_hogares_use_case import ListarHogaresUseCase
from hogares.application.listar_miembros_use_case.i_listar_miembros_use_case import IListarMiembrosUseCase
from hogares.application.listar_miembros_use_case.listar_miembros_use_case import ListarMiembrosUseCase
from hogares.application.modificar_hogar_use_case.i_modificar_hogar_use_case import IModificarHogarUseCase
from hogares.application.modificar_hogar_use_case.modificar_hogar_use_case import ModificarHogarUseCase
from hogares.application.obtener_hogar_use_case.i_obtener_hogar_use_case import IObtenerHogarUseCase
from hogares.application.obtener_hogar_use_case.obtener_hogar_use_case import ObtenerHogarUseCase
from hogares.application.obtener_invitacion_use_case.i_obtener_invitacion_use_case import IObtenerInvitacionUseCase
from hogares.application.obtener_invitacion_use_case.obtener_invitacion_use_case import ObtenerInvitacionUseCase
from hogares.application.obtener_miembro_use_case.i_obtener_miembro_use_case import IObtenerMiembroUseCase
from hogares.application.obtener_miembro_use_case.obtener_miembro_use_case import ObtenerMiembroUseCase
from hogares.infrastructure.database.repositories.hogar_command_repository_orm import HogarCommandRepositoryORM
from hogares.infrastructure.database.repositories.hogar_query_service_orm import HogarQueryServiceORM
from hogares.infrastructure.database.repositories.invitacion_command_repository_orm import (
    InvitacionCommandRepositoryORM,
)
from hogares.infrastructure.database.repositories.invitacion_query_service_orm import InvitacionQueryServiceORM
from hogares.infrastructure.database.repositories.membresia_command_repository_orm import (
    MembresiaCommandRepositoryORM,
)
from hogares.infrastructure.database.repositories.miembro_query_service_orm import MiembroQueryServiceORM
from hogares.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango


def _transaccion_y_eventos() -> dict:
    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango(outbox=eventos.outbox())}


# ── El hogar ──
def crear_hogar() -> ICrearHogarUseCase:
    return CrearHogarUseCase(
        hogares=HogarCommandRepositoryORM(), miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos()
    )


def modificar_hogar() -> IModificarHogarUseCase:
    return ModificarHogarUseCase(
        hogares=HogarCommandRepositoryORM(), miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos()
    )


def eliminar_hogar() -> IEliminarHogarUseCase:
    return EliminarHogarUseCase(hogares=HogarCommandRepositoryORM(), uow=UnidadDeTrabajoDjango())


# ── Los miembros ──
def cambiar_rol() -> ICambiarRolUseCase:
    return CambiarRolUseCase(miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos())


def expulsar_miembro() -> IExpulsarMiembroUseCase:
    return ExpulsarMiembroUseCase(miembros=MembresiaCommandRepositoryORM(), **_transaccion_y_eventos())


# ── Las invitaciones ──
def invitar() -> IInvitarUseCase:
    return InvitarUseCase(
        invitaciones=InvitacionCommandRepositoryORM(),
        miembros=MembresiaCommandRepositoryORM(),
        reloj=RelojDjango(),
        **_transaccion_y_eventos(),
    )


def aceptar_invitacion() -> IAceptarInvitacionUseCase:
    return AceptarInvitacionUseCase(
        invitaciones=InvitacionCommandRepositoryORM(),
        miembros=MembresiaCommandRepositoryORM(),
        reloj=RelojDjango(),
        **_transaccion_y_eventos(),
    )


# ── Lectura ──
def listar_hogares() -> IListarHogaresUseCase:
    return ListarHogaresUseCase(hogares=HogarQueryServiceORM())


def obtener_hogar() -> IObtenerHogarUseCase:
    return ObtenerHogarUseCase(hogares=HogarQueryServiceORM())


def listar_miembros() -> IListarMiembrosUseCase:
    return ListarMiembrosUseCase(miembros=MiembroQueryServiceORM())


def obtener_miembro() -> IObtenerMiembroUseCase:
    return ObtenerMiembroUseCase(miembros=MiembroQueryServiceORM())


def obtener_invitacion() -> IObtenerInvitacionUseCase:
    return ObtenerInvitacionUseCase(invitaciones=InvitacionQueryServiceORM())
```

```python
# hogares/infrastructure/signals/receivers.py — la alarma de las membresías (módulo 88)
#
# Las membresías tienen eventos (el outbox de Kafka: quién ve qué estadísticas; los grupos del WebSocket): solo se
# escriben con los use cases de hogares. Una escritura con el ORM fuera de ellos perdería esos eventos en silencio.
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from core.infrastructure.signals.red_de_seguridad import vigilar
from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel


@receiver([post_save, post_delete], sender=MembresiaModel, dispatch_uid="hogares_vigilar_membresias")
def vigilar_escrituras(sender, instance, origin=None, raw=False, **kwargs):
    vigilar(instance, origin=origin, raw=raw)
```

### 5.4 La API

Las *views* traducen y piden el *use case*, también para leer. `HogarViewSet` sigue siendo un `ModelViewSet` (rutas, esquema y permisos de DRF intactos); `get_object()` lee con `ObtenerHogarUseCase` y `list()` con `ListarHogaresUseCase`:

```python
# hogares/infrastructure/api/v1/views/hogar_viewset.py — adapter de entrada HTTP (módulos 36, 71 y 88)
#
# Escribir: serializer → InputDTO → use case de comando. Leer (el listado, el detalle y la response de un POST o un
# PATCH): use case de consulta → OutputDTO → presenter → el mismo serializer. Sigue siendo un ModelViewSet: rutas,
# esquema OpenAPI y permisos de DRF intactos.
from rest_framework import viewsets
from rest_framework.response import Response

from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.infrastructure.api.views import consultas
from hogares.application.crear_hogar_use_case.dtos.crear_hogar_input_dto import CrearHogarInputDTO
from hogares.application.eliminar_hogar_use_case.dtos.eliminar_hogar_input_dto import EliminarHogarInputDTO
from hogares.application.listar_hogares_use_case.dtos.listar_hogares_input_dto import ListarHogaresInputDTO
from hogares.application.modificar_hogar_use_case.dtos.modificar_hogar_input_dto import ModificarHogarInputDTO
from hogares.application.obtener_hogar_use_case.dtos.obtener_hogar_input_dto import ObtenerHogarInputDTO
from hogares.infrastructure import container
from hogares.infrastructure.api.v1.presenters.hogar_presenter import presentar
from hogares.infrastructure.api.v1.serializers.hogar_serializer import HogarSerializer
from hogares.infrastructure.database.models.hogar_model import Hogar as HogarModel
from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel


class HogarViewSet(viewsets.ModelViewSet):
    """Mis hogares. Crear lo puede cualquiera; editar y borrar, solo administradores."""

    serializer_class = HogarSerializer

    def get_queryset(self):
        return HogarModel.objects.none()  # solo para el esquema OpenAPI y los filtros: se lee con use cases

    def _leer(self, hogar_id: int):
        leido = container.obtener_hogar().ejecutar(ObtenerHogarInputDTO(self.request.user.pk, hogar_id))
        if leido is None:
            raise consultas.no_encontrado(HogarModel)  # no es uno de sus hogares: el mismo 404 que get_object()
        return presentar(leido)

    def get_object(self):
        hogar = self._leer(consultas.id_de_la_url(self))
        self.check_object_permissions(self.request, hogar)
        return hogar

    def _actor(self, hogar) -> Actor:
        return Actor(usuario_id=self.request.user.pk, rol=Rol(hogar.mi_rol))  # su rol, leído con el hogar

    def list(self, request, *args, **kwargs):
        entrada = ListarHogaresInputDTO(
            request.user.pk, consultas.orden(self, request, HogarModel), self.paginator.paginacion(request)
        )
        pagina = container.listar_hogares().ejecutar(entrada)
        datos = self.get_serializer([presentar(h) for h in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, datos)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(self.get_object()).data)

    def perform_create(self, serializer):
        entrada = CrearHogarInputDTO(usuario_id=self.request.user.pk, **serializer.validated_data)
        hogar = container.crear_hogar().ejecutar(entrada)
        serializer.instance = self._leer(hogar.id)  # con mi_rol y num_miembros

    def perform_update(self, serializer):
        entrada = ModificarHogarInputDTO(
            serializer.instance.pk, self._actor(serializer.instance), serializer.validated_data
        )
        container.modificar_hogar().ejecutar(entrada)
        serializer.instance = self._leer(serializer.instance.pk)

    def perform_destroy(self, instance):
        container.eliminar_hogar().ejecutar(EliminarHogarInputDTO(instance.pk, self._actor(instance)))

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        if request.method not in ("GET", "HEAD", "OPTIONS") and obj.mi_rol != MembresiaModel.Rol.ADMIN:
            self.permission_denied(request, message="Solo los administradores pueden modificar el hogar.")
```

- **`get_queryset()` devuelve `.none()`**: el `QuerySet` solo existe para que drf-spectacular sepa de qué modelo es el `{id}` de la URL y para validar los filtros. Los datos llegan por el *use case*.
- **`get_object()` es el detalle de lectura**: el *presenter* devuelve un objeto con la forma que lee `HogarSerializer` (`mi_rol`, `num_miembros`…), y los permisos por objeto de DRF siguen funcionando sobre él.
- `MiembrosViewSet` hace lo mismo con `ObtenerMiembroUseCase` y `ListarMiembrosUseCase`. `DELETE /miembros/{id}/` pasa por `ExpulsarMiembroUseCase`, con la regla del último administrador; `PATCH /hogares/{id}/` con una zona inexistente responde 400 en `errors.zona_horaria`. Los dos casos tienen su test de API (88c §15).

La base de las vistas anidadas y los permisos se reparten en `infrastructure/api/base/`, un archivo por clase:

```diff
--- backend/hogares/api/base.py   (módulo 87)
+++ backend/hogares/infrastructure/api/base/del_hogar_viewset.py   (módulo 88)
@@ -1,4 +1,5 @@
-# hogares/api/base.py — la base de los recursos anidados en /hogares/{h}/… (módulos 33, 36 y 87)
-# Vivía en finanzas/api: la usan también tickets, importaciones e informes, y es del hogar, no de las finanzas.
+# hogares/infrastructure/api/base/del_hogar_viewset.py — la base de los recursos anidados en /hogares/{h}/… (módulos 33, 36, 87 y 88)
+#
+# Es una de las piezas de hogares que las APIs de las demás apps SÍ pueden importar (contrato de import-linter).
 from rest_framework import viewsets
 from rest_framework.permissions import IsAuthenticated
@@ -6,17 +7,4 @@ from rest_framework.permissions import IsAuthenticated
 from core.domain.enums.rol import Rol
 from core.domain.vo.actor import Actor
-
-from ..permissions import HogarDesdeUrlMixin, RolEnHogar
-
-
-class DelHogarMixin:
-    """Limita los campos relacionados al hogar de la URL: no se puede apuntar a datos de otro hogar (módulo 33)."""
-
-    campos_del_hogar: dict[str, type] = {}
-
-    def __init__(self, *args, **kwargs):
-        super().__init__(*args, **kwargs)
-        hogar = self.context.get("hogar")
-        for campo, modelo in self.campos_del_hogar.items():
-            if campo in self.fields and hogar is not None:
-                self.fields[campo].queryset = modelo.objects.filter(hogar=hogar)
+from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
+from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
```

```diff
--- backend/hogares/permissions.py   (módulo 87)
+++ backend/hogares/infrastructure/api/base/rol_en_hogar.py   (módulo 88)
@@ -1,51 +1,20 @@
-from functools import cached_property
-
-from rest_framework.exceptions import NotFound
+# hogares/infrastructure/api/base/rol_en_hogar.py — el rol mínimo de cada acción, en el hogar de la URL (módulos 36 y 88)
 from rest_framework.permissions import BasePermission
 
-from .models import Membresia
+from hogares.infrastructure.database.models.membresia_model import Membresia as MembresiaModel
 
-NIVEL = {Membresia.Rol.LECTOR: 0, Membresia.Rol.MIEMBRO: 1, Membresia.Rol.ADMIN: 2}
+NIVEL = {MembresiaModel.Rol.LECTOR: 0, MembresiaModel.Rol.MIEMBRO: 1, MembresiaModel.Rol.ADMIN: 2}
 
 ROLES_POR_METODO = {
-    "GET": Membresia.Rol.LECTOR,
-    "HEAD": Membresia.Rol.LECTOR,
-    "OPTIONS": Membresia.Rol.LECTOR,
-    "POST": Membresia.Rol.MIEMBRO,
-    "PUT": Membresia.Rol.MIEMBRO,
-    "PATCH": Membresia.Rol.MIEMBRO,
-    "DELETE": Membresia.Rol.MIEMBRO,
+    "GET": MembresiaModel.Rol.LECTOR,
+    "HEAD": MembresiaModel.Rol.LECTOR,
+    "OPTIONS": MembresiaModel.Rol.LECTOR,
+    "POST": MembresiaModel.Rol.MIEMBRO,
+    "PUT": MembresiaModel.Rol.MIEMBRO,
+    "PATCH": MembresiaModel.Rol.MIEMBRO,
+    "DELETE": MembresiaModel.Rol.MIEMBRO,
 }
 
 
-class HogarDesdeUrlMixin:
-    """Vistas anidadas en /hogares/<hogar_pk>/…
-
-    Resuelve el hogar de la URL y la membresía del usuario. Si el usuario no pertenece
-    al hogar, responde 404 (ni siquiera revela que el hogar existe).
-    """
-
-    hogar_url_kwarg = "hogar_pk"
-
-    @cached_property
-    def membresia(self) -> Membresia:
-        m = (
-            Membresia.objects.select_related("hogar")
-            .filter(hogar_id=self.kwargs[self.hogar_url_kwarg], usuario=self.request.user)
-            .first()
-        )
-        if m is None:
-            raise NotFound()
-        return m
-
-    @property
-    def hogar(self):
-        return self.membresia.hogar
-
-    def es_esquema(self) -> bool:
-        """True mientras drf-spectacular genera el esquema (no hay usuario real)."""
-        return getattr(self, "swagger_fake_view", False)
-
-
 class RolEnHogar(BasePermission):
     """Exige un rol mínimo según el método HTTP (o según `roles_por_accion` de la vista)."""
@@ -58,4 +27,4 @@ class RolEnHogar(BasePermission):
         requerido = getattr(view, "roles_por_accion", {}).get(getattr(view, "action", None)) or getattr(
             view, "roles_por_metodo", ROLES_POR_METODO
-        ).get(request.method, Membresia.Rol.ADMIN)
+        ).get(request.method, MembresiaModel.Rol.ADMIN)
         return NIVEL[view.membresia.rol] >= NIVEL[requerido]
```

`hogares.infrastructure.api.base` es **la única pieza de la API de hogares que otras apps pueden importar** (el contrato `hogares-adapters` de 88c §14 lo dice explícitamente). finanzas, tickets, importaciones e informes cambian sus `import`:

```diff
diff --git a/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py b/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
--- a/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
+++ b/backend/finanzas/infrastructure/api/v1/views/movimiento_viewset.py
@@ -1,3 +1,3 @@
-# finanzas/infrastructure/api/v1/views/movimiento_viewset.py — adapter de entrada HTTP (módulos 33-38, 76 y 87)
+# finanzas/infrastructure/api/v1/views/movimiento_viewset.py — adapter de entrada HTTP (módulos 33-38, 76, 87 y 88)
 #
 # Escribir: serializer → InputDTO → use case de comando. Leer (listado, detalle, CSV y la response de un POST o un
@@ -10,7 +10,9 @@ from rest_framework.decorators import action
 from rest_framework.response import Response
 
-from core.hojas_de_calculo import texto_csv
 from core.infrastructure.api.pagination.paginacion_cursor import PaginacionCursor
 from core.infrastructure.api.pagination.paginacion_estandar import PaginacionEstandar
+from core.infrastructure.api.views import consultas
+from core.infrastructure.api.views.roles import roles_de
+from core.infrastructure.hojas_de_calculo.celdas_de_texto import texto_csv
 from finanzas.application.eliminar_movimiento_use_case.dtos.eliminar_movimiento_input_dto import (
     EliminarMovimientoInputDTO,
@@ -49,4 +51,4 @@ from finanzas.infrastructure.api.v1.presenters.movimiento_presenter import prese
 from finanzas.infrastructure.api.v1.serializers.movimiento_serializer import MovimientoSerializer
 from finanzas.infrastructure.api.v1.serializers.recategorizar_serializer import RecategorizarSerializer
 from finanzas.infrastructure.database.models.movimiento_model import Movimiento as MovimientoModel
-from hogares.api.base import DelHogarViewSet
+from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
```

### 5.5 Los modelos y sus *migrations*

`models.py` es la puerta de entrada, como en finanzas. Además de las clases, dos funciones: la *migration* `0001` las usa como `hogares.models._token` y `hogares.models._caducidad` (valores por defecto de dos campos), y una *migration* nunca se reescribe.

```python
# hogares/models.py — Django busca los modelos de cada app en <app>.models (AppConfig.import_models).
# Viven en infrastructure/database/models/, uno por archivo; este módulo es la puerta de entrada (módulos 87 y 88).
# _token y _caducidad también: la migración 0001 los usa como hogares.models._token y hogares.models._caducidad
# (valores por defecto de dos campos), y una migración nunca se reescribe.
from hogares.infrastructure.database.models.hogar_model import Hogar
from hogares.infrastructure.database.models.invitacion_model import Invitacion, _caducidad, _token
from hogares.infrastructure.database.models.membresia_model import Membresia

__all__ = ["Hogar", "Invitacion", "Membresia", "_caducidad", "_token"]
```

---

## 6. usuarios: un subdominio genérico detrás de interfaces

> Lo que se ve aquí es el estado del módulo 88. En `main`, `EstadoCuenta`, el repositorio de cuentas e `ISesiones` tienen más: lo añaden los módulos 91 y 92 (la tabla del principio del módulo).

Registro, recuperación y cambio de contraseña (módulo 35). Lo difícil ya lo hace Django: el *hash* (`set_password`, `set_unusable_password`), la política (`validate_password` con `AUTH_PASSWORD_VALIDATORS`) y los enlaces de un solo uso (`default_token_generator`, que depende del *hash* y del último *login*: al elegir o cambiar la contraseña, el enlace deja de valer). La decisión es **usarlo, detrás de interfaces**.

```text
usuarios/
├── application/
│   ├── cambiar_contrasena_use_case/
│   │   ├── dtos/
│   │   │   └── cambiar_contrasena_input_dto.py
│   │   ├── cambiar_contrasena_use_case.py
│   │   └── i_cambiar_contrasena_use_case.py
│   ├── completar_registro_use_case/
│   │   ├── dtos/
│   │   │   └── completar_registro_input_dto.py
│   │   ├── completar_registro_use_case.py
│   │   └── i_completar_registro_use_case.py
│   ├── confirmar_recuperacion_use_case/
│   │   ├── dtos/
│   │   │   └── confirmar_recuperacion_input_dto.py
│   │   ├── confirmar_recuperacion_use_case.py
│   │   └── i_confirmar_recuperacion_use_case.py
│   ├── ports/
│   │   ├── i_enlaces.py
│   │   ├── i_politica_de_contrasenas.py
│   │   └── i_sesiones.py
│   ├── shared/
│   │   └── contrasenas.py
│   ├── solicitar_recuperacion_use_case/
│   │   ├── dtos/
│   │   │   └── solicitar_recuperacion_input_dto.py
│   │   ├── i_solicitar_recuperacion_use_case.py
│   │   └── solicitar_recuperacion_use_case.py
│   └── solicitar_registro_use_case/
│       ├── dtos/
│       │   └── solicitar_registro_input_dto.py
│       ├── i_solicitar_registro_use_case.py
│       └── solicitar_registro_use_case.py
├── domain/
│   ├── enums/
│   │   └── estado_cuenta.py
│   ├── events/
│   │   ├── recuperacion_pedida_event.py
│   │   ├── registro_con_cuenta_activa_event.py
│   │   └── registro_por_completar_event.py
│   ├── exceptions/
│   │   ├── contrasena_actual_incorrecta_exception.py
│   │   ├── contrasena_no_valida_exception.py
│   │   ├── email_no_valido_exception.py
│   │   ├── email_ya_registrado_exception.py
│   │   └── enlace_no_valido_exception.py
│   ├── repositories/
│   │   └── i_cuenta_command_repository.py
│   └── services/
│       └── emails.py
├── infrastructure/
│   ├── api/
│   │   └── v1/
│   │       ├── serializers/
│   │       │   ├── cambiar_password_serializer.py
│   │       │   ├── enlace_serializer.py
│   │       │   ├── registro_serializer.py
│   │       │   └── usuario_serializer.py
│   │       ├── views/
│   │       │   ├── cambiar_password_view.py
│   │       │   ├── completar_registro_view.py
│   │       │   ├── confirmar_recuperacion_view.py
│   │       │   ├── cookie_refresh.py
│   │       │   ├── login_view.py
│   │       │   ├── logout_view.py
│   │       │   ├── refresh_view.py
│   │       │   ├── registro_view.py
│   │       │   ├── solicitar_recuperacion_view.py
│   │       │   ├── tokens_nuevos.py
│   │       │   ├── vista_publica_auth.py
│   │       │   └── yo_view.py
│   │       ├── esquema.py
│   │       └── urls.py
│   ├── auth/
│   │   ├── enlaces_django.py
│   │   ├── politica_de_contrasenas_django.py
│   │   └── sesiones_simple_jwt.py
│   ├── database/
│   │   ├── models/
│   │   │   └── usuario_model.py
│   │   └── repositories/
│   │       └── cuenta_command_repository_orm.py
│   ├── messaging/
│   │   └── publicador_eventos_django.py
│   ├── tasks/
│   │   ├── enviar_email_completar_registro_task.py
│   │   ├── enviar_email_cuenta_existente_task.py
│   │   └── enviar_email_recuperacion_task.py
│   └── container.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
├── apps.py
├── managers.py
├── models.py
└── tasks.py
```

### 6.1 Dominio y *use cases*

```python
# usuarios/domain/enums/estado_cuenta.py — el estado de una cuenta de usuario (módulos 35 y 88)
from enum import StrEnum


class EstadoCuenta(StrEnum):
    """En qué punto está una cuenta: decide qué correo recibe quien se registra o pide una contraseña nueva."""

    PENDIENTE = "pendiente"  # registrada, sin contraseña todavía: le falta completar el registro
    ACTIVA = "activa"
    DESACTIVADA = "desactivada"  # por soporte: ni el registro ni la recuperación la reactivan

    @classmethod
    def de(cls, *, activa: bool, con_contrasena: bool) -> "EstadoCuenta":
        if activa:
            return cls.ACTIVA
        return cls.DESACTIVADA if con_contrasena else cls.PENDIENTE
```

- **`EstadoCuenta`** es la regla que decide qué correo recibe quien se registra o pide una contraseña nueva: `PENDIENTE` (registrada y sin contraseña: le falta completar el registro), `ACTIVA` y `DESACTIVADA` (por soporte: inactiva y **con** contraseña). Se deduce de dos datos que Django ya guarda (`is_active` y si la contraseña es usable): no hace falta otra columna.

Qué correo recibe cada cuenta, y qué enlace acepta:

| `is_active` | Contraseña usable | `EstadoCuenta` | Al registrarse con ese email | Al pedir recuperación | Enlace que acepta |
|---|---|---|---|---|---|
| No | No | `PENDIENTE` | `RegistroPorCompletarEvent`: «completa tu registro» | El mismo correo de completar el registro | Completar el registro (`CompletarRegistroUseCase`) |
| Sí | cualquiera | `ACTIVA` | `RegistroConCuentaActivaEvent`: «ya tienes una cuenta» | `RecuperacionPedidaEvent`: el de elegir otra contraseña | Confirmar la recuperación (`ConfirmarRecuperacionUseCase`) |
| No | Sí | `DESACTIVADA` | Ninguno | Ninguno | Ninguno |

Por eso cada enlace exige su estado: completar un registro solo tiene sentido sin contraseña (`PENDIENTE`), y recuperar una, con cuenta activa (`ACTIVA`).

```python
# usuarios/domain/exceptions/contrasena_no_valida_exception.py (módulos 35 y 88)
from core.domain.exceptions.validacion_exception import ValidacionException


class ContrasenaNoValidaException(ValidacionException):
    """La política de contraseñas puede dar varios motivos a la vez: van todos en errors.<campo>."""

    campo = "password"
    mensaje = "La contraseña no es válida."

    def __init__(self, mensajes: list[str], *, campo: str | None = None):
        super().__init__(" ".join(mensajes), campo=campo)
        self.mensajes = mensajes
```

- `ContrasenaNoValidaException` lleva **todos** los motivos (`mensajes`) y el campo del formulario en el que se pintan (`password` al completar el registro o recuperar la contraseña; `nueva` al cambiarla).
- `EnlaceNoValidoException` es un error de dominio con su `type` (`enlace_no_valido`): el *frontend* lo enseña como cualquier otro error con formato *problem details* (módulo 38).
- `EmailYaRegistradoException` no llega a la API del registro: es lo que dice el repositorio si dos registros del mismo email llegan a la vez, y `SolicitarRegistroUseCase` lo trata como un email que ya estaba.

La cuenta no es un BO: el repositorio habla en ids y estados, y Django guarda el usuario. Lo que necesitan los *use cases*, en interfaces:

```python
# usuarios/domain/repositories/i_cuenta_command_repository.py — lo que las cuentas necesitan de Django auth (módulo 88)
from abc import ABC, abstractmethod

from usuarios.domain.enums.estado_cuenta import EstadoCuenta


class ICuentaCommandRepository(ABC):
    """Las cuentas de usuario, sobre el modelo de Django auth (AbstractBaseUser): el hash lo pone Django."""

    @abstractmethod
    def por_email(self, email: str) -> int | None:
        """La cuenta con ese email (sin distinguir mayúsculas), esté como esté."""

    @abstractmethod
    def estado(self, usuario_id: int) -> EstadoCuenta: ...

    @abstractmethod
    def crear_pendiente(self, *, email: str, nombre: str, apellidos: str) -> int:
        """Una cuenta INACTIVA y SIN contraseña: nadie entra hasta completar el registro. Email repetido a la vez:
        EmailYaRegistradoException."""

    @abstractmethod
    def completar_registro(self, usuario_id: int, password: str) -> None:
        """Pone la contraseña (con hash) y activa la cuenta, en una sola escritura. El hash nuevo invalida el enlace."""

    @abstractmethod
    def comprobar_contrasena(self, usuario_id: int, password: str) -> bool: ...

    @abstractmethod
    def cambiar_contrasena(self, usuario_id: int, password: str) -> None:
        """Con hash. Cambiarla invalida los enlaces de recuperación ya enviados (el token depende del hash)."""
```

```python
# usuarios/application/ports/i_politica_de_contrasenas.py (módulo 88)
from abc import ABC, abstractmethod


class IPoliticaDeContrasenas(ABC):
    @abstractmethod
    def incumplimientos(self, password: str, *, usuario_id: int) -> list[str]:
        """Los motivos por los que no vale para esa cuenta (longitud, demasiado común, parecida a su email…).
        Vacía: vale."""
```

```python
# usuarios/application/ports/i_enlaces.py (módulo 88)
from abc import ABC, abstractmethod


class IEnlaces(ABC):
    """Los enlaces de un solo uso de los emails de cuenta (completar el registro, elegir otra contraseña): de quién es
    uno que vuelve. Los crea la task que manda el email (infrastructure/auth/enlaces_django.py), nunca un use case:
    lo que publica un use case acaba en la tabla de la cola."""

    @abstractmethod
    def usuario_de(self, uid: str, token: str) -> int | None: ...
```

```python
# usuarios/application/ports/i_sesiones.py (módulo 88)
from abc import ABC, abstractmethod


class ISesiones(ABC):
    @abstractmethod
    def cerrar_todas(self, usuario_id: int) -> None:
        """Invalida todos sus refresh tokens: todas sus sesiones tendrán que volver a entrar."""
```

```python
# usuarios/application/solicitar_registro_use_case/solicitar_registro_use_case.py (módulos 35 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.solicitar_registro_use_case.dtos.solicitar_registro_input_dto import SolicitarRegistroInputDTO
from usuarios.application.solicitar_registro_use_case.i_solicitar_registro_use_case import ISolicitarRegistroUseCase
from usuarios.domain.enums.estado_cuenta import EstadoCuenta
from usuarios.domain.events.registro_con_cuenta_activa_event import RegistroConCuentaActivaEvent
from usuarios.domain.events.registro_por_completar_event import RegistroPorCompletarEvent
from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository
from usuarios.domain.services.emails import normalizar_email


class SolicitarRegistroUseCase(ISolicitarRegistroUseCase):
    """El registro solo pide el email: la contraseña la elige quien abre el enlace del correo (módulo 35). Quien
    rellena el formulario no sabe si el email ya tenía cuenta: eso se le dice a su dueño, por correo."""

    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.cuentas, self.eventos, self.uow = cuentas, eventos, uow

    def ejecutar(self, entrada: SolicitarRegistroInputDTO) -> None:
        email = normalizar_email(entrada.email)
        with self.uow:
            usuario_id = self.cuentas.por_email(email)
            if usuario_id is None:
                try:
                    usuario_id = self.cuentas.crear_pendiente(
                        email=email, nombre=entrada.nombre, apellidos=entrada.apellidos
                    )
                except EmailYaRegistradoException:  # otro registro del mismo email a la vez: como si ya estuviera
                    usuario_id = self.cuentas.por_email(email)
            match self.cuentas.estado(usuario_id):
                case EstadoCuenta.PENDIENTE:  # nueva, o registrada antes sin completar: el mismo correo
                    self.eventos.publicar(RegistroPorCompletarEvent(usuario_id))
                case EstadoCuenta.ACTIVA:  # ya tiene cuenta: se le avisa a ella, con un enlace para elegir otra
                    self.eventos.publicar(RegistroConCuentaActivaEvent(usuario_id))
                case EstadoCuenta.DESACTIVADA:  # por soporte: ningún correo
                    pass
```

```python
# usuarios/application/completar_registro_use_case/completar_registro_use_case.py (módulos 35 y 88)
from usuarios.application.completar_registro_use_case.dtos.completar_registro_input_dto import CompletarRegistroInputDTO
from usuarios.application.completar_registro_use_case.i_completar_registro_use_case import ICompletarRegistroUseCase
from usuarios.application.ports.i_enlaces import IEnlaces
from usuarios.application.ports.i_politica_de_contrasenas import IPoliticaDeContrasenas
from usuarios.application.shared.contrasenas import exigir_politica
from usuarios.domain.enums.estado_cuenta import EstadoCuenta
from usuarios.domain.exceptions.enlace_no_valido_exception import EnlaceNoValidoException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class CompletarRegistroUseCase(ICompletarRegistroUseCase):
    """Quien abre el enlace elige la contraseña: es quien controla el buzón. Contraseña y activación, juntas."""

    def __init__(self, *, cuentas: ICuentaCommandRepository, politica: IPoliticaDeContrasenas, enlaces: IEnlaces):
        self.cuentas, self.politica, self.enlaces = cuentas, politica, enlaces

    def ejecutar(self, entrada: CompletarRegistroInputDTO) -> None:
        usuario_id = self.enlaces.usuario_de(entrada.uid, entrada.token)
        if usuario_id is None or self.cuentas.estado(usuario_id) is not EstadoCuenta.PENDIENTE:
            raise EnlaceNoValidoException()  # el enlace solo completa registros pendientes
        exigir_politica(self.politica, entrada.password, "password", usuario_id=usuario_id)  # débil: sigue valiendo
        self.cuentas.completar_registro(usuario_id, entrada.password)  # cambia el hash: el enlace deja de valer
```

```python
# usuarios/application/cambiar_contrasena_use_case/cambiar_contrasena_use_case.py (módulos 35 y 88)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from usuarios.application.cambiar_contrasena_use_case.dtos.cambiar_contrasena_input_dto import CambiarContrasenaInputDTO
from usuarios.application.cambiar_contrasena_use_case.i_cambiar_contrasena_use_case import ICambiarContrasenaUseCase
from usuarios.application.ports.i_politica_de_contrasenas import IPoliticaDeContrasenas
from usuarios.application.ports.i_sesiones import ISesiones
from usuarios.application.shared.contrasenas import exigir_politica
from usuarios.domain.exceptions.contrasena_actual_incorrecta_exception import ContrasenaActualIncorrectaException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class CambiarContrasenaUseCase(ICambiarContrasenaUseCase):
    def __init__(
        self,
        *,
        cuentas: ICuentaCommandRepository,
        politica: IPoliticaDeContrasenas,
        sesiones: ISesiones,
        uow: IUnidadDeTrabajo,
    ):
        self.cuentas, self.politica, self.sesiones, self.uow = cuentas, politica, sesiones, uow

    def ejecutar(self, entrada: CambiarContrasenaInputDTO) -> None:
        if not self.cuentas.comprobar_contrasena(entrada.usuario_id, entrada.actual):
            raise ContrasenaActualIncorrectaException()
        exigir_politica(self.politica, entrada.nueva, "nueva", usuario_id=entrada.usuario_id)
        with self.uow:
            self.cuentas.cambiar_contrasena(entrada.usuario_id, entrada.nueva)
            self.sesiones.cerrar_todas(entrada.usuario_id)  # todas, también esta: la view le da un par nuevo
```

- **`SolicitarRegistroUseCase` no dice si el email tenía cuenta**: devuelve lo mismo en los tres casos, y lo que cambia es el correo (completar el registro, "ya tienes una cuenta" o ninguno). Es el diseño del módulo 35 contra el *account pre-hijacking* y la *user enumeration*, ahora en un *use case* que se prueba sin base de datos.
- **`CompletarRegistroUseCase` solo completa registros pendientes** y comprueba la política **antes** de guardar nada: una contraseña débil no gasta el enlace. Contraseña y activación van juntas (`completar_registro`, una sola escritura).
- **`SolicitarRecuperacionUseCase` tampoco revela si un email existe**: a una cuenta activa le llega el enlace de recuperar, a un registro pendiente el de completarlo (aún no tiene contraseña que recuperar) y a una desactivada, nada. Por eso `ConfirmarRecuperacionUseCase` solo vale para cuentas activas. Y cierra todas las sesiones de la cuenta en la misma unidad de trabajo que el cambio (`ISesiones`, `IUnidadDeTrabajo`), como al cambiarla: quien recupera la contraseña suele creer que alguien más la tiene.
- **Los eventos llevan el id, no el enlace.** `IEnlaces` solo dice de quién es un enlace que vuelve (`usuario_de`); el enlace lo crea la *task* que manda el email (`crear_enlace`, en `infrastructure/auth/enlaces_django.py`). Lo que publica un *use case* acaba como argumento de una *task*, y los argumentos de una *task* se quedan en la tabla de la cola (`django_tasks_db`): un enlace ahí valdría 3 días para completar un registro o cambiar una contraseña (módulo 35 §6). Lo mismo para cualquier secreto en un evento.
- **La política de contraseñas, fuera de la transacción**: no toca la base de datos más que para leer. Lo que comparten registro, recuperación y cambio está en `application/shared/contrasenas.py`.
- **`CambiarContrasenaUseCase` cierra todas las sesiones de la cuenta** (sus *refresh tokens*, a la lista negra de simplejwt) en la misma transacción que el cambio, también la de quien la cambia: la *view* le devuelve un par de *tokens* nuevo (§6.3), y las demás tienen que volver a entrar.

### 6.2 Los *adapters* de Django

```python
# usuarios/infrastructure/database/repositories/cuenta_command_repository_orm.py — ICuentaCommandRepository con el modelo de usuario de Django (módulo 88)
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from usuarios.domain.enums.estado_cuenta import EstadoCuenta
from usuarios.domain.exceptions.email_ya_registrado_exception import EmailYaRegistradoException
from usuarios.domain.repositories.i_cuenta_command_repository import ICuentaCommandRepository


class CuentaCommandRepositoryORM(ICuentaCommandRepository):
    def __init__(self):
        self.Usuario = get_user_model()

    def por_email(self, email):
        return self.Usuario.objects.filter(email__iexact=email).values_list("pk", flat=True).first()

    def estado(self, usuario_id):
        usuario = self.Usuario.objects.get(pk=usuario_id)
        return EstadoCuenta.de(activa=usuario.is_active, con_contrasena=usuario.has_usable_password())

    def crear_pendiente(self, *, email, nombre, apellidos):
        try:
            with transaction.atomic():
                # password=None → set_unusable_password(): nadie entra con contraseña hasta completar el registro
                return self.Usuario.objects.create_user(
                    email=email, nombre=nombre, apellidos=apellidos, password=None, is_active=False
                ).pk
        except IntegrityError as e:
            # Dos registros a la vez con el mismo email: el segundo choca con la constraint (unique o la de Lower).
            # Solo eso es "ya registrado": se pregunta si el email ya está, y cualquier otra constraint se relanza
            if self.por_email(email) is not None:
                raise EmailYaRegistradoException() from e
            raise

    def completar_registro(self, usuario_id, password):
        usuario = self.Usuario.objects.get(pk=usuario_id)
        usuario.set_password(password)  # ⚠️ nunca usuario.password = password
        usuario.is_active = True
        usuario.save(update_fields=["password", "is_active"])  # un solo UPDATE: las dos cosas o ninguna

    def comprobar_contrasena(self, usuario_id, password):
        return self.Usuario.objects.get(pk=usuario_id).check_password(password)

    def cambiar_contrasena(self, usuario_id, password):
        usuario = self.Usuario.objects.get(pk=usuario_id)
        usuario.set_password(password)  # ⚠️ nunca usuario.password = password
        usuario.save(update_fields=["password"])
```

```python
# usuarios/infrastructure/auth/enlaces_django.py — IEnlaces con el generador de tokens de Django (módulos 35 y 88)
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from usuarios.application.ports.i_enlaces import IEnlaces


def crear_enlace(usuario, ruta: str) -> str:
    """Lo llama la task que manda el email, no quien la encola: el token no sale del proceso que envía el correo."""
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)  # depende del hash y del último login: un solo uso
    return f"{settings.FRONTEND_URL}/{ruta}?uid={uid}&token={token}"  # una página de Angular


class EnlacesDjango(IEnlaces):
    def usuario_de(self, uid: str, token: str) -> int | None:
        Usuario = get_user_model()
        try:
            usuario = Usuario.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
        except (Usuario.DoesNotExist, ValueError, TypeError, OverflowError):
            return None
        return usuario.pk if default_token_generator.check_token(usuario, token) else None
```

```python
# usuarios/infrastructure/auth/sesiones_simple_jwt.py — ISesiones con la lista negra de simplejwt (módulo 88)
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from usuarios.application.ports.i_sesiones import ISesiones


class SesionesSimpleJWT(ISesiones):
    def cerrar_todas(self, usuario_id):
        # Solo los que aún valen (los caducados no abren nada y se acumulan hasta flushexpiredtokens), y en un INSERT:
        # va dentro de la transacción del cambio de contraseña
        vivos = OutstandingToken.objects.filter(user_id=usuario_id, expires_at__gt=timezone.now())
        BlacklistedToken.objects.bulk_create([BlacklistedToken(token=t) for t in vivos], ignore_conflicts=True)
```

En el módulo 92 esta pieza desaparece: las sesiones pasan a una tabla propia (`usuarios/infrastructure/database/services/sesiones_orm.py`) e `ISesiones` crece hasta diez métodos.

```python
# usuarios/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las cuentas (módulo 88)
from django.db import transaction
from django.utils.module_loading import import_string

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from usuarios.domain.events.recuperacion_pedida_event import RecuperacionPedidaEvent
from usuarios.domain.events.registro_con_cuenta_activa_event import RegistroConCuentaActivaEvent
from usuarios.domain.events.registro_por_completar_event import RegistroPorCompletarEvent

# Las tareas de django.tasks por su ruta estable (la que guarda la cola): el publicador no importa tasks/
COMPLETAR = "usuarios.tasks.enviar_email_completar_registro"
CUENTA_EXISTENTE = "usuarios.tasks.enviar_email_cuenta_existente"
RECUPERACION = "usuarios.tasks.enviar_email_recuperacion"


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                # Solo el id: la task genera el enlace (sus argumentos se quedan en la tabla de la cola)
                case RegistroPorCompletarEvent(usuario_id=u):
                    transaction.on_commit(lambda u=u: import_string(COMPLETAR).enqueue(u))
                case RegistroConCuentaActivaEvent(usuario_id=u):
                    transaction.on_commit(lambda u=u: import_string(CUENTA_EXISTENTE).enqueue(u))
                case RecuperacionPedidaEvent(usuario_id=u):
                    transaction.on_commit(lambda u=u: import_string(RECUPERACION).enqueue(u))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

```python
# usuarios/infrastructure/container.py — composition root de las cuentas (módulo 88)
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from usuarios.application.cambiar_contrasena_use_case.cambiar_contrasena_use_case import CambiarContrasenaUseCase
from usuarios.application.cambiar_contrasena_use_case.i_cambiar_contrasena_use_case import ICambiarContrasenaUseCase
from usuarios.application.completar_registro_use_case.completar_registro_use_case import CompletarRegistroUseCase
from usuarios.application.completar_registro_use_case.i_completar_registro_use_case import ICompletarRegistroUseCase
from usuarios.application.confirmar_recuperacion_use_case.confirmar_recuperacion_use_case import (
    ConfirmarRecuperacionUseCase,
)
from usuarios.application.confirmar_recuperacion_use_case.i_confirmar_recuperacion_use_case import (
    IConfirmarRecuperacionUseCase,
)
from usuarios.application.solicitar_recuperacion_use_case.i_solicitar_recuperacion_use_case import (
    ISolicitarRecuperacionUseCase,
)
from usuarios.application.solicitar_recuperacion_use_case.solicitar_recuperacion_use_case import (
    SolicitarRecuperacionUseCase,
)
from usuarios.application.solicitar_registro_use_case.i_solicitar_registro_use_case import ISolicitarRegistroUseCase
from usuarios.application.solicitar_registro_use_case.solicitar_registro_use_case import SolicitarRegistroUseCase
from usuarios.infrastructure.auth.enlaces_django import EnlacesDjango
from usuarios.infrastructure.auth.politica_de_contrasenas_django import PoliticaDeContrasenasDjango
from usuarios.infrastructure.auth.sesiones_simple_jwt import SesionesSimpleJWT
from usuarios.infrastructure.database.repositories.cuenta_command_repository_orm import CuentaCommandRepositoryORM
from usuarios.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango


def solicitar_registro() -> ISolicitarRegistroUseCase:
    return SolicitarRegistroUseCase(
        cuentas=CuentaCommandRepositoryORM(),
        eventos=PublicadorEventosDjango(),
        uow=UnidadDeTrabajoDjango(),
    )


def completar_registro() -> ICompletarRegistroUseCase:
    return CompletarRegistroUseCase(
        cuentas=CuentaCommandRepositoryORM(), politica=PoliticaDeContrasenasDjango(), enlaces=EnlacesDjango()
    )


def solicitar_recuperacion() -> ISolicitarRecuperacionUseCase:
    return SolicitarRecuperacionUseCase(
        cuentas=CuentaCommandRepositoryORM(),
        eventos=PublicadorEventosDjango(),
        uow=UnidadDeTrabajoDjango(),
    )


def confirmar_recuperacion() -> IConfirmarRecuperacionUseCase:
    return ConfirmarRecuperacionUseCase(
        cuentas=CuentaCommandRepositoryORM(),
        politica=PoliticaDeContrasenasDjango(),
        enlaces=EnlacesDjango(),
        sesiones=SesionesSimpleJWT(),
        uow=UnidadDeTrabajoDjango(),
    )


def cambiar_contrasena() -> ICambiarContrasenaUseCase:
    return CambiarContrasenaUseCase(
        cuentas=CuentaCommandRepositoryORM(),
        politica=PoliticaDeContrasenasDjango(),
        sesiones=SesionesSimpleJWT(),
        uow=UnidadDeTrabajoDjango(),
    )
```

### 6.3 La API

`auth.py` (el *login* con *cookie* del *refresh token*, módulo 35) se reparte en una *view* por archivo (`LoginView`, `RefreshView`, `LogoutView`), con lo que comparten (`cookie_refresh.py`, `vista_publica_auth.py`) al lado; `esquema.py` solo cambia de sitio. Las *views* de registro y contraseñas piden el *use case*:

```python
# usuarios/infrastructure/api/v1/views/registro_view.py — adapter de entrada HTTP de las cuentas (módulos 35 y 88)
from rest_framework import generics, permissions
from rest_framework.response import Response

from usuarios.application.solicitar_registro_use_case.dtos.solicitar_registro_input_dto import SolicitarRegistroInputDTO
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.serializers.registro_serializer import RegistroSerializer


class RegistroView(generics.GenericAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "registro"

    def post(self, request, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        container.solicitar_registro().ejecutar(SolicitarRegistroInputDTO(**s.validated_data))
        # 🔐 misma respuesta para un email nuevo, pendiente o con cuenta: no revela cuáles existen
        return Response({"detail": "Revisa tu email: te hemos enviado un enlace para continuar."}, status=202)
```

```python
# usuarios/infrastructure/api/v1/views/confirmar_recuperacion_view.py — adapter de entrada HTTP de las cuentas (módulos 35 y 88)
from rest_framework.response import Response

from usuarios.application.confirmar_recuperacion_use_case.dtos.confirmar_recuperacion_input_dto import (
    ConfirmarRecuperacionInputDTO,
)
from usuarios.infrastructure import container
from usuarios.infrastructure.api.v1.serializers.enlace_serializer import EnlaceSerializer
from usuarios.infrastructure.api.v1.views.vista_publica_auth import VistaPublicaAuth


class ConfirmarRecuperacionView(VistaPublicaAuth):  # base del módulo 35, §4: pública, y responde 401 (no 403)
    throttle_scope = "enlace"  # puerta pública: el límite es por IP (DEFAULT_THROTTLE_RATES)

    def post(self, request, **kwargs):
        # Por un serializer: tipos y longitudes comprobados (un 400), nunca request.data.get (un 500 con {"uid": 5})
        datos = EnlaceSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        entrada = ConfirmarRecuperacionInputDTO(**datos.validated_data)
        container.confirmar_recuperacion().ejecutar(entrada)
        return Response(status=204)
```

`CompletarRegistroView` es igual (también con `throttle_scope = "enlace"`, el límite por IP del módulo 71), y `SolicitarRecuperacionView` lee el email con `EmailSerializer`. Son vistas **públicas**: lo que llega en el cuerpo lo escribe cualquiera, y sin un *serializer* un JSON con un número o una lista (`{"uid": 5}`, `{"token": ["x"]}`) llegaba tal cual al *use case*, donde `urlsafe_base64_decode(5)` o `check_token(usuario, 5)` son un 500 sin autenticación (`test_lo_que_no_es_texto_en_las_vistas_publicas_no_es_un_500`):

```python
# usuarios/infrastructure/api/v1/serializers/enlace_serializer.py (módulos 35 y 88)
from rest_framework import serializers


class EnlaceSerializer(serializers.Serializer):
    """El enlace del email (uid y token) y la contraseña nueva. Vacíos valen (el enlace no será válido: 400
    enlace_no_valido); lo que no sea texto, no: con request.data.get, un número o una lista llegaban tal cual al use
    case (urlsafe_base64_decode(5), check_token(u, 5), validate_password(123)) y eran un 500 sin autenticación."""

    uid = serializers.CharField(max_length=64, allow_blank=True, default="")
    token = serializers.CharField(max_length=128, allow_blank=True, default="")
    password = serializers.CharField(max_length=256, allow_blank=True, default="", trim_whitespace=False)


class EmailSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254, allow_blank=True, default="")  # sin EmailField: la misma respuesta
```

`CambiarPasswordView` pide su *use case* igual y responde con `con_tokens_nuevos(request.user)` (`tokens_nuevos.py`, al lado de `cookie_refresh.py`): con `CHECK_REVOKE_TOKEN` (módulo 71) el *access* de antes deja de valer, también el de quien acaba de cambiarla, así que la respuesta trae un par nuevo (el *access* en el cuerpo, el *refresh* en su *cookie*). Antes de emitirlo, `con_tokens_nuevos` relee el usuario de la base de datos (`refresh_from_db(fields=["password"])`): `request.user` aún tiene en memoria el *hash* de antes, el *use case* lo cambió en la tabla, y el token lleva ese *hash* para que `CHECK_REVOKE_TOKEN` pueda comprobarlo; con el de memoria, el *access* nuevo nacería ya revocado.

`/auth/me/` (`YoView`) es CRUD sobre `request.user` (88a §2.9). `managers.py` (el `UsuarioManager` de `AbstractBaseUser`) se queda en `usuarios/managers.py`: la *migration* `0001` lo importa con esa ruta.

---
## 7. tickets: el OCR y la IA como *ports*

La app con más piezas externas: Tesseract (o la capa de texto de un PDF), un modelo de IA con su *circuit breaker* (módulo 84), una *task* de Celery con reintentos y un gasto en finanzas. En el 87, todo pasaba por `services.py`: funciones que recibían modelos, abrían `transaction.atomic`, llamaban a `ocr.leer` y a `ClienteIA` y creaban el movimiento.

| En el 87 (Django idiomático) | En el 88 |
|---|---|
| `services.py` (estados, reglas, proceso, gasto) | `domain/` (BO, *value objects*, `motivos_de_revision`) + un paquete por *use case* en `application/` |
| `ocr.py`, `ia.py` | `infrastructure/ocr/lector_tesseract.py`, `infrastructure/ia/` (cliente, extractor, validación, excepciones): *adapters* de `ILectorDeTickets` e `IExtractorDeDatos` |
| `Movimiento.objects.create`, `reconocer_o_crear_comercio`, `sugerir_categoria` | La interfaz `IGastos` y su *adapter* `infrastructure/finanzas/gastos_en_finanzas.py` |
| `models.py`, `signals.py`, `tasks.py`, `metricas.py`, `api/` | `infrastructure/{database/models,signals,tasks,metrics,api/v1}/` (`models.py` es la puerta de entrada) |
| `exceptions.py` | `domain/exceptions/` |

El árbol, a dos niveles (cada *use case*, en su paquete con `dtos/` y su interfaz, como en §5):

```text
tickets/
├── application/
│   ├── {subir,procesar,confirmar,reprocesar,borrar}_ticket_use_case/
│   ├── {terminar_sin_gasto,rescatar_tickets_atascados,desatascar_ticket}_use_case/
│   ├── {listar_tickets,obtener_ticket,contar_tickets_atascados}_use_case/
│   ├── ports/                i_lector_de_tickets.py, i_extractor_de_datos.py, i_gastos.py
│   └── shared/dtos/          ticket_output_dto.py, ticket_listado_output_dto.py…
├── domain/
│   ├── bo/                   ticket.py
│   ├── enums/                estado_ticket.py
│   ├── events/               ticket_{pendiente,terminado,borrado}_event.py
│   ├── exceptions/
│   ├── read_models/          ticket_listado.py, linea_listada.py, gasto_del_ticket.py
│   ├── repositories/         i_ticket_command_repository.py, i_ticket_query_service.py, queries/
│   ├── services/             motivos_de_revision.py
│   └── vo/                   datos_ticket.py, lectura.py, linea.py
├── infrastructure/
│   ├── api/v1/               views/, serializers/, presenters/, urls.py
│   ├── database/             models/, mappers/, repositories/
│   ├── finanzas/             gastos_en_finanzas.py
│   ├── ia/                   el cliente, el extractor, la validación y sus excepciones
│   ├── messaging/            publicador_eventos_django.py
│   ├── metrics/              metricas_tickets.py
│   ├── ocr/                  lector_tesseract.py
│   ├── signals/              tickets_signals.py
│   ├── tasks/                procesar_ticket_task.py, rescatar_tickets_atascados_task.py
│   └── container.py
├── apps.py
└── models.py
```

> El módulo 86b (se lee después del 88c y del 86) cambia dos piezas de esta sección, y `main` ya las trae así: el final de `ProcesarTicketUseCase` pasa a `AplicadorDeLectura`, y el publicador encola a través de `IColaDeTickets` (con lo que cambian también el contenedor y la *task*).

### 7.1 El dominio: el ciclo de vida de un ticket

```python
# tickets/domain/enums/estado_ticket.py — el ciclo de vida de un ticket (módulos 74 y 88)
#
#   pendiente ──▶ procesando ──▶ procesado
#       ▲             │   └────▶ revisar ──(confirmar)──▶ procesado
#       │             └────────▶ error
#       └──────── (reprocesar) ── revisar / error
from datetime import timedelta
from enum import StrEnum


class EstadoTicket(StrEnum):
    PENDIENTE = "pendiente"
    PROCESANDO = "procesando"
    REVISAR = "revisar"
    PROCESADO = "procesado"
    ERROR = "error"


SIN_TERMINAR = (EstadoTicket.PENDIENTE, EstadoTicket.PROCESANDO)
# pendiente o procesando sin moverse: algo va mal (soporte, módulo 79; métrica, 84). Entre dos reclamos de uno vivo pasan
# 15 min como máximo (retry_backoff_max=900): con 15, saldrían los que están esperando su reintento
ATASCADO = timedelta(minutes=30)
```

```python
# tickets/domain/bo/ticket.py — el ticket y sus reglas (módulos 74 y 88)
#
# Las transiciones son métodos del BO: no deja confirmar un ticket que no está en revisión ni reprocesar uno que se
# está procesando, lo llame quien lo llame (la API, la tarea, el backoffice).
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

from core.domain.bo.i_auditable import IAuditable
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.exceptions.estado_no_permitido_exception import EstadoNoPermitidoException
from tickets.domain.vo.datos_ticket import DatosTicket
from tickets.domain.vo.lectura import Lectura
from tickets.domain.vo.linea import Linea


@dataclass(eq=False)
class Ticket(IAuditable):
    tipo: ClassVar[str] = "tickets.ticket"  # para la auditoría (app.modelo)

    hogar_id: int
    cuenta_id: int
    nombre_original: str
    tipo_archivo: str  # image/jpeg, image/png, image/webp, application/pdf
    huella_archivo: str
    subido_por_id: int | None = None
    archivo: str = ""  # nombre en el almacén (lo pone el repositorio al guardar el archivo)
    estado: EstadoTicket = EstadoTicket.PENDIENTE
    intentos: int = 0
    texto_ocr: str = ""
    datos: DatosTicket | None = None
    confianza: Decimal | None = None
    error: str = ""
    procesado_en: datetime | None = None
    movimiento_id: int | None = None
    lineas: list[Linea] = field(default_factory=list)
    id: int | None = None

    def __post_init__(self):
        self.estado = EstadoTicket(self.estado)

    def _exigir(self, *estados: EstadoTicket) -> None:
        if self.estado not in estados:
            raise EstadoNoPermitidoException()

    def aplicar(self, datos: DatosTicket, motivos: list[str], movimiento_id: int | None, ahora: datetime) -> None:
        """El resultado del OCR y la IA. Con motivos, a revisión; sin ellos, procesado."""
        self._exigir(EstadoTicket.PROCESANDO)
        self.datos, self.lineas, self.movimiento_id = datos, list(datos.lineas), movimiento_id
        self.confianza = Decimal(str(round(datos.confianza, 2)))
        self.estado = EstadoTicket.REVISAR if motivos else EstadoTicket.PROCESADO
        self.error = "\n".join(motivos)
        self.procesado_en = ahora

    def confirmar(self) -> None:
        """La persona ha revisado (y corregido) lo que propuso la IA."""
        self._exigir(EstadoTicket.REVISAR)
        self.estado = EstadoTicket.PROCESADO

    def reprocesar(self, *, repetir_ocr: bool = False) -> int | None:
        """Vuelve a empezar. Devuelve el gasto que tenía, para que se descarte si nadie lo ha revisado."""
        self._exigir(EstadoTicket.REVISAR, EstadoTicket.ERROR)
        gasto = self.movimiento_id
        self.estado, self.intentos, self.error = EstadoTicket.PENDIENTE, 0, ""
        self.datos, self.confianza, self.procesado_en, self.movimiento_id, self.lineas = None, None, None, None, []
        if repetir_ocr:
            self.texto_ocr = ""
        return gasto

    @property
    def texto_reutilizable(self) -> bool:
        """Un reintento no repite el OCR (lo caro) si el anterior ya leyó algo útil."""
        return Lectura(self.texto_ocr).es_util

    def instantanea(self) -> "Ticket":
        return replace(self, lineas=list(self.lineas))

    def datos_auditables(self) -> dict:
        # Sin texto_ocr ni datos de la IA: la auditoría la lee el personal de soporte, y ahí hay datos personales
        return {
            "estado": str(self.estado),
            "intentos": self.intentos,
            "error": self.error,
            "confianza": self.confianza,
            "movimiento": self.movimiento_id,
        }

    def __str__(self) -> str:
        return f"Ticket {self.id} ({self.estado})"
```

```python
# tickets/domain/services/motivos_de_revision.py — por qué una persona tiene que mirar un ticket: lógica pura (módulos 74 y 88)
from datetime import date, timedelta
from decimal import Decimal

from tickets.domain.vo.datos_ticket import DatosTicket

TOLERANCIA_SUMA = Decimal("0.05")  # céntimos de redondeo entre la suma de las líneas y el total


def motivos_de_revision(datos: DatosTicket, *, hoy: date, umbral: float) -> list[str]:
    """Por qué una persona tiene que mirar el ticket antes de darlo por bueno. Vacío: el gasto se da por revisado."""
    motivos = []
    if datos.confianza < umbral:
        motivos.append(f"La IA no está segura ({datos.confianza:.2f}).")
    if datos.total is None:
        motivos.append("No se ha encontrado el total.")
    if datos.fecha is None:
        motivos.append("No se ha encontrado la fecha.")
    elif not hoy - timedelta(days=365) <= datos.fecha <= hoy:
        motivos.append("La fecha no es plausible.")
    if not datos.comercio:
        motivos.append("No se ha encontrado el comercio.")
    if datos.lineas and datos.total is not None:
        suma = sum(linea.importe for linea in datos.lineas)
        if abs(suma - datos.total) > TOLERANCIA_SUMA:
            motivos.append(f"Las líneas suman {suma:.2f} y el total es {datos.total}.")
    return motivos
```

- **Las transiciones son métodos del BO** (`aplicar`, `confirmar`, `reprocesar`) que exigen el estado de partida. Da igual quién las llame (la API, la *task*, el *backoffice*): no se puede confirmar un ticket que no está en revisión.
- **`motivos_de_revision` es lógica pura**, un *domain service*: confianza baja, sin total, sin fecha (o una que no es plausible), sin comercio, líneas que no suman el total. Se prueba con datos, sin IA.
- **`texto_reutilizable`**: si la IA falló en un intento anterior pero el OCR sí leyó, el reintento no repite el OCR (es lo lento). La regla de "texto útil" es del *value object* `Lectura` (`MIN_CARACTERES`).
- **`ATASCADO`** (30 minutos sin moverse) es una regla de tickets: la usan la pantalla de soporte (módulo 79) y la métrica de tickets atascados (módulo 84), las dos a través de `ITicketQueryService.contar_atascados()`.

Lo que lee la IA, como *value objects* del dominio (lo devuelve el *adapter* ya validado):

```python
# tickets/domain/vo/datos_ticket.py — lo que la IA ha leído de un ticket (módulos 74 y 88)
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from tickets.domain.vo.linea import Linea


@dataclass(frozen=True)
class DatosTicket:
    """Lo que la IA ha leído del ticket, ya validado por su adapter (es una entrada externa más)."""

    comercio: str
    fecha: date | None
    total: Decimal | None  # positivo: lo pagado
    confianza: float
    nif: str = ""
    moneda: str = "EUR"
    categoria: str = ""  # el NOMBRE de una categoría del hogar que propone la IA ("" si ninguna encaja)
    lineas: tuple[Linea, ...] = ()
```

Las interfaces: la de escritura en el dominio, y los tres servicios que necesita la aplicación como *ports*:

```python
# tickets/domain/repositories/i_ticket_command_repository.py — el lado de escritura de los tickets (módulo 88)
from abc import ABC, abstractmethod
from datetime import datetime

from tickets.domain.bo.ticket import Ticket
from tickets.domain.enums.estado_ticket import EstadoTicket


class ITicketCommandRepository(ABC):
    @abstractmethod
    def crear(self, ticket: Ticket, contenido: object) -> None:
        """Guarda el ticket y su archivo (`contenido`: el file-like que da el adapter de entrada). Le pone el id
        y el nombre del archivo. El mismo archivo dos veces en el hogar: TicketRepetidoException."""

    @abstractmethod
    def obtener(self, hogar_id: int, ticket_id: int, *, bloquear: bool = False) -> Ticket:
        """De ESE hogar, o TicketNoEncontradoException. `bloquear`: nadie más lo cambia hasta el final de la
        transacción."""

    @abstractmethod
    def bloquear(self, ticket_id: int) -> Ticket:
        """Para los procesos (no hay hogar que comprobar: el id viene de una tarea, no de fuera)."""

    @abstractmethod
    def reclamar(self, ticket_id: int) -> Ticket | None:
        """pendiente/procesando → procesando, un intento más, en una operación atómica. None si ya no hay nada
        que hacer (otra entrega de la misma tarea ya lo terminó)."""

    @abstractmethod
    def guardar(self, ticket: Ticket) -> None:
        """Actualiza el ticket y sus líneas."""

    @abstractmethod
    def guardar_texto(self, ticket_id: int, texto: str) -> None:
        """El texto del OCR, en cuanto se tiene: si la IA falla, el reintento no repite el OCR."""

    @abstractmethod
    def terminar_sin_gasto(self, ticket_id: int, estado: EstadoTicket, mensaje: str, ahora: datetime) -> bool:
        """Error o revisión a mano, SOLO si aún estaba sin terminar (UPDATE condicional). True si lo ha cambiado."""

    @abstractmethod
    def atascados(self, antes_de: datetime) -> list[tuple[int, int]]:
        """(id, intentos) de los pendientes o procesando que nadie toca desde `antes_de` (módulo 74)."""

    @abstractmethod
    def tocar(self, ticket_id: int, ahora: datetime) -> None:
        """Lo marca como visto: el siguiente barrido no lo vuelve a encolar mientras esta entrega no llegue."""

    @abstractmethod
    def reanudar(self, ticket_id: int, antes_de: datetime, ahora: datetime) -> bool:
        """Si sigue sin terminar y nadie lo toca desde `antes_de`: intentos a 0 y tocado (UPDATE condicional).
        True si lo ha hecho. Para que soporte lo vuelva a encolar sin esperar al barrido (módulo 79)."""

    @abstractmethod
    def leer_archivo(self, ticket: Ticket) -> bytes: ...

    @abstractmethod
    def eliminar(self, ticket: Ticket) -> None: ...
```

```python
# tickets/application/ports/i_lector_de_tickets.py (módulo 88)
from abc import ABC, abstractmethod

from tickets.domain.vo.lectura import Lectura


class ILectorDeTickets(ABC):
    """El OCR (Tesseract, o la capa de texto de un PDF)."""

    @abstractmethod
    def leer(self, contenido: bytes, tipo_archivo: str) -> Lectura: ...
```

```python
# tickets/application/ports/i_extractor_de_datos.py (módulo 88)
from abc import ABC, abstractmethod

from tickets.domain.vo.datos_ticket import DatosTicket


class IExtractorDeDatos(ABC):
    """La IA: del texto (y la imagen, si el OCR no ha servido) a datos. DatosIlegiblesException si responde algo
    inservible; los errores pasajeros (red, 429, 503, circuito abierto) se propagan tal cual: los reintenta la tarea."""

    @abstractmethod
    def extraer(self, texto: str, categorias: list[str], imagen_png: bytes | None = None) -> DatosTicket: ...
```

```python
# tickets/application/ports/i_gastos.py — lo que los tickets necesitan de finanzas (módulo 88)
from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal

from core.domain.vo.actor import Actor


class IGastos(ABC):
    """Lo que los tickets necesitan de finanzas, en SUS palabras. Un ticket es un GASTO: aquí se habla de su total
    (positivo); el adapter (infrastructure/finanzas/) lo convierte en el importe negativo de un movimiento."""

    @abstractmethod
    def nombres_de_categorias(self, hogar_id: int) -> list[str]: ...

    @abstractmethod
    def existe_cuenta(self, hogar_id: int, cuenta_id: int) -> bool: ...

    @abstractmethod
    def apuntar(
        self,
        *,
        hogar_id: int,
        actor: Actor,
        cuenta_id: int,
        fecha: date,
        total: Decimal,
        concepto: str,
        comercio: str,
        nif: str,
        categoria_sugerida: str,
        revisado: bool,
    ) -> int:
        """El gasto que propone el ticket (lo crea un proceso). Devuelve su id."""

    @abstractmethod
    def registrar(
        self,
        *,
        hogar_id: int,
        actor: Actor,
        cuenta_id: int,
        fecha: date,
        total: Decimal,
        concepto: str,
        categoria_id: int | None,
    ) -> int:
        """El gasto que una persona confirma a mano (el ticket no tenía total). Devuelve su id."""

    @abstractmethod
    def corregir(
        self,
        *,
        hogar_id: int,
        actor: Actor,
        movimiento_id: int,
        fecha: date,
        total: Decimal,
        concepto: str,
        categoria_id: int | None,
    ) -> None:
        """La persona revisa el gasto propuesto: queda corregido y revisado."""

    @abstractmethod
    def descartar(self, *, hogar_id: int, actor: Actor, movimiento_id: int) -> bool:
        """Borra el gasto propuesto si nadie lo ha revisado. True si lo ha borrado."""
        ...
```

- **`ITicketCommandRepository.reclamar`** es el `UPDATE … WHERE estado IN (pendiente, procesando)` del módulo 74 con nombre: el que hace idempotente la *task*. Ojo con lo que garantiza: admite `procesando` (para los reintentos), así que dos entregas **simultáneas** pueden hacer las dos el OCR y la llamada a la IA; lo que impide el segundo gasto es el bloqueo de la fila al crearlo (más abajo). Repite trabajo, no crea otro gasto.
- **`IExtractorDeDatos` distingue dos fallos**: `DatosIlegiblesException` (la IA respondió algo inservible: reintentar no ayuda, a revisión) y el resto (red, 429, 503, circuito abierto), que **no** se capturan: llegan a la *task* y Celery reintenta.
- **`IGastos` habla de tickets**: un **total positivo**, el comercio y la categoría que leyó la IA. Que en finanzas un gasto sea un importe negativo es cosa del *adapter*.

### 7.2 Los *use cases*

Quién mueve cada flecha del diagrama de `EstadoTicket` (§7.1) y qué evento publica:

| Transición | *Use case* | Quién lo llama | Evento → qué hace el publicador (en `on_commit`, §7.5) |
|---|---|---|---|
| (nuevo) → `pendiente` | `SubirTicketUseCase` | `POST …/tickets/` | `TicketPendienteEvent` → encola `procesar_ticket` |
| `pendiente`/`procesando` → `procesado` o `revisar` | `ProcesarTicketUseCase` | la *task* `procesar_ticket` | `TicketTerminadoEvent` → *signal* `ticket_terminado` (notificaciones) |
| `pendiente`/`procesando` → `error` | `TerminarSinGastoUseCase` | la *task* (`on_failure` y `ConfiguracionIAException`) | `TicketTerminadoEvent` |
| `revisar` → `procesado` | `ConfirmarTicketUseCase` | `POST …/confirmar/` | ninguno |
| `revisar`/`error` → `pendiente` | `ReprocesarTicketUseCase` | `POST …/reprocesar/` y el *backoffice* | `TicketPendienteEvent` |
| parado → reencolado (o `error`, con 8 entregas) | `RescatarTicketsAtascadosUseCase`, `DesatascarTicketUseCase` | Beat; el *backoffice* | `TicketPendienteEvent` (o `TicketTerminadoEvent`) |
| borrado | `BorrarTicketUseCase` | `DELETE …/tickets/{id}/` | `TicketBorradoEvent` → borra el archivo del almacén |

```python
# tickets/application/procesar_ticket_use_case/procesar_ticket_use_case.py (módulos 74 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.vo.actor import Actor
from tickets.application.ports.i_extractor_de_datos import IExtractorDeDatos
from tickets.application.ports.i_gastos import IGastos
from tickets.application.ports.i_lector_de_tickets import ILectorDeTickets
from tickets.application.procesar_ticket_use_case.dtos.procesar_ticket_input_dto import ProcesarTicketInputDTO
from tickets.application.procesar_ticket_use_case.i_procesar_ticket_use_case import IProcesarTicketUseCase
from tickets.domain.bo.ticket import Ticket
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
from tickets.domain.exceptions.datos_ilegibles_exception import DatosIlegiblesException
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository
from tickets.domain.services.motivos_de_revision import motivos_de_revision


class ProcesarTicketUseCase(IProcesarTicketUseCase):
    """OCR → IA → gasto. Idempotente: una entrega duplicada de la tarea no crea otro gasto.

    Las dos llamadas lentas (OCR e IA) van FUERA de la transacción: no se tiene una fila bloqueada durante segundos.
    La transacción empieza al aplicar el resultado, con el ticket bloqueado: si otro worker se adelantó, no se hace
    nada. Los errores pasajeros del extractor se propagan: la tarea reintenta (módulo 74). Lo pide una tarea, sin
    persona: no exige rol.
    """

    def __init__(
        self,
        *,
        tickets: ITicketCommandRepository,
        lector: ILectorDeTickets,
        extractor: IExtractorDeDatos,
        gastos: IGastos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
        umbral_confianza: float,
    ):
        self.tickets, self.lector, self.extractor, self.gastos = tickets, lector, extractor, gastos
        self.eventos, self.uow, self.reloj, self.umbral = eventos, uow, reloj, umbral_confianza

    def _leer(self, ticket: Ticket) -> tuple[str, bytes | None]:
        """El texto (el de un intento anterior, si sirvió) y la imagen solo si el OCR no ha leído nada útil."""
        if ticket.texto_reutilizable:
            return ticket.texto_ocr, None
        lectura = self.lector.leer(self.tickets.leer_archivo(ticket), ticket.tipo_archivo)
        self.tickets.guardar_texto(ticket.id, lectura.texto)
        return lectura.texto, None if lectura.es_util else lectura.imagen_png

    def ejecutar(self, entrada: ProcesarTicketInputDTO) -> EstadoTicket | None:
        """El estado en el que queda, o None si no había nada que hacer."""
        ticket_id = entrada.ticket_id
        ticket = self.tickets.reclamar(ticket_id)
        if ticket is None:
            return None
        texto, imagen = self._leer(ticket)
        try:
            datos = self.extractor.extraer(texto, self.gastos.nombres_de_categorias(ticket.hogar_id), imagen)
        except DatosIlegiblesException as e:  # reintentar no lo arreglará: que lo complete la persona
            with self.uow:
                if self.tickets.terminar_sin_gasto(
                    ticket_id, EstadoTicket.REVISAR, str(e.mensaje)[:1000], self.reloj.ahora()
                ):
                    self.eventos.publicar(TicketTerminadoEvent(ticket_id))
            return EstadoTicket.REVISAR
        with self.uow:
            ticket = self.tickets.bloquear(ticket_id)
            if ticket.estado != EstadoTicket.PROCESANDO:
                return ticket.estado  # otro worker ya lo terminó
            motivos = motivos_de_revision(datos, hoy=self.reloj.hoy(), umbral=self.umbral)
            gasto = None
            if datos.total is not None:  # sin total no hay gasto: lo completará la persona al confirmar
                gasto = self.gastos.apuntar(
                    hogar_id=ticket.hogar_id,
                    actor=Actor.sistema(en_nombre_de=ticket.subido_por_id),  # el gasto, a nombre de quien lo subió
                    cuenta_id=ticket.cuenta_id,
                    fecha=datos.fecha or self.reloj.hoy(),
                    total=datos.total,
                    concepto=datos.comercio or "Ticket",
                    comercio=datos.comercio,
                    nif=datos.nif,
                    categoria_sugerida=datos.categoria,
                    revisado=not motivos,
                )
            ticket.aplicar(datos, motivos, gasto, self.reloj.ahora())
            self.tickets.guardar(ticket)
            self.eventos.publicar(TicketTerminadoEvent(ticket.id))
        return ticket.estado
```

```python
# tickets/application/confirmar_ticket_use_case/confirmar_ticket_use_case.py (módulos 74 y 88)
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.rol import Rol
from tickets.application.confirmar_ticket_use_case.dtos.confirmar_ticket_input_dto import ConfirmarTicketInputDTO
from tickets.application.confirmar_ticket_use_case.i_confirmar_ticket_use_case import IConfirmarTicketUseCase
from tickets.application.ports.i_gastos import IGastos
from tickets.application.shared.dtos.ticket_output_dto import TicketOutputDTO
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository


class ConfirmarTicketUseCase(IConfirmarTicketUseCase):
    """La persona revisa (y corrige) lo que propuso la IA: el gasto queda corregido y revisado, o se crea si el
    ticket no tenía total. Lo audita finanzas: es un cambio de un movimiento hecho por una persona."""

    rol_minimo = Rol.MIEMBRO

    def __init__(self, *, tickets: ITicketCommandRepository, gastos: IGastos, uow: IUnidadDeTrabajo):
        self.tickets, self.gastos, self.uow = tickets, gastos, uow

    def ejecutar(self, entrada: ConfirmarTicketInputDTO) -> TicketOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            ticket = self.tickets.obtener(entrada.hogar_id, entrada.ticket_id, bloquear=True)
            ticket.confirmar()
            gasto = {
                "fecha": entrada.fecha,
                "total": entrada.total,
                "concepto": entrada.concepto,
                "categoria_id": entrada.categoria_id,
            }
            if ticket.movimiento_id is not None:
                self.gastos.corregir(
                    hogar_id=entrada.hogar_id, actor=entrada.actor, movimiento_id=ticket.movimiento_id, **gasto
                )
            else:
                ticket.movimiento_id = self.gastos.registrar(
                    hogar_id=entrada.hogar_id, actor=entrada.actor, cuenta_id=ticket.cuenta_id, **gasto
                )
            self.tickets.guardar(ticket)
        return TicketOutputDTO.desde_bo(ticket)
```

- **`ProcesarTicketUseCase` hace lo lento fuera de la transacción**: reclamar (un `UPDATE` atómico), OCR e IA. La transacción empieza al aplicar el resultado, con el ticket **bloqueado** y comprobando que sigue en `procesando` (otro *worker* pudo terminarlo mientras tanto).
- **El gasto, a nombre de quien subió el ticket**: `Actor.sistema(en_nombre_de=ticket.subido_por_id)`. La fecha y la hora, del `IReloj`.
- **`ConfirmarTicketUseCase` actúa como la persona** (`entrada.actor`), así que finanzas audita el cambio del movimiento como cualquier edición. Sin publicador: confirmar no avisa a nadie más.
- **`ReprocesarTicketUseCase` audita**, lo pida un miembro desde la app o el personal de soporte desde el *backoffice*.
- **Lo que devuelven es un `TicketOutputDTO`**, no el BO: la *view* lo usa para leer después la *response* con `ObtenerTicketUseCase`.

**Lo que se queda atascado.** Lo mismo que en el módulo 74 (§7.1 de aquel), como un *use case* más: el evento `TicketPendienteEvent` sale en `on_commit`, **después** del `COMMIT`, y si el *broker* no responde o el mensaje se pierde, el ticket se queda en `pendiente` sin salida. El repositorio aprende dos cosas (`atascados(antes_de)` y `tocar(id, ahora)`, §7.1), y `reclamar` actualiza la fecha (con `update()` hay que hacerlo a mano, §7.5). Cuatro tiempos deciden qué es «atascado» y qué se hace con él:

| Constante | Valor | Quién la usa | Qué decide |
|---|---|---|---|
| `retry_backoff_max` (la *task*, §7.5) | 15 min | Celery | El hueco máximo entre dos reclamos de un ticket vivo |
| `ATASCADO` (dominio, §7.1) | 30 min | La métrica (84), la pantalla de soporte y `DesatascarTicketUseCase` (79) | Desde cuándo se enseña como atascado y soporte puede reencolarlo |
| `QUIETO` (este *use case*) | 1 h | `RescatarTicketsAtascadosUseCase`, que Beat lanza cada 15 min | Desde cuándo se reencola solo |
| `MAX_INTENTOS` (este *use case*) | 8 entregas | El mismo | Cuándo deja de reencolar y lo pasa a `error` |


```python
# tickets/application/rescatar_tickets_atascados_use_case/rescatar_tickets_atascados_use_case.py (módulos 74 y 88)
from datetime import timedelta

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from tickets.application.rescatar_tickets_atascados_use_case.dtos.rescatar_tickets_atascados_input_dto import (
    RescatarTicketsAtascadosInputDTO,
)
from tickets.application.rescatar_tickets_atascados_use_case.i_rescatar_tickets_atascados_use_case import (
    IRescatarTicketsAtascadosUseCase,
)
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.domain.events.ticket_pendiente_event import TicketPendienteEvent
from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository

QUIETO = timedelta(hours=1)  # con los reintentos, entre dos reclamos de uno vivo pasan 15 min como máximo
MAX_INTENTOS = 8
MENSAJE = "No se ha podido procesar el ticket. Puedes volver a intentarlo."


class RescatarTicketsAtascadosUseCase(IRescatarTicketsAtascadosUseCase):
    """Los tickets en pendiente o procesando que nadie procesa. Pasa si el broker no responde al encolar (el evento se
    publica en on_commit, DESPUÉS del commit: la persona ve un 500, el ticket queda en pendiente y volver a subirlo da
    "ya se subió") o si se pierde el mensaje. Se vuelven a encolar, y es seguro: reclamar es idempotente. Con
    MAX_INTENTOS entregas, algo en él tumba al worker (un poison message): a error, para que no dé vueltas. Lo pide
    beat, sin persona: no exige rol."""

    def __init__(
        self, *, tickets: ITicketCommandRepository, eventos: IPublicadorEventos, uow: IUnidadDeTrabajo, reloj: IReloj
    ):
        self.tickets, self.eventos, self.uow, self.reloj = tickets, eventos, uow, reloj

    def ejecutar(self, entrada: RescatarTicketsAtascadosInputDTO) -> int:
        ahora = self.reloj.ahora()
        with self.uow:
            atascados = self.tickets.atascados(ahora - QUIETO)
            for ticket_id, intentos in atascados:
                if intentos >= MAX_INTENTOS:
                    if self.tickets.terminar_sin_gasto(ticket_id, EstadoTicket.ERROR, MENSAJE, ahora):
                        self.eventos.publicar(TicketTerminadoEvent(ticket_id))
                else:
                    self.tickets.tocar(ticket_id, ahora)  # que el siguiente barrido espere a esta entrega
                    self.eventos.publicar(TicketPendienteEvent(ticket_id))
        return len(atascados)
```

Lo lanza su *adapter* de entrada, una *task* de Beat:

```python
# tickets/infrastructure/tasks/rescatar_tickets_atascados_task.py — adapter de entrada de Celery Beat (módulos 74 y 88)
from celery import shared_task

from tickets.application.rescatar_tickets_atascados_use_case.dtos.rescatar_tickets_atascados_input_dto import (
    RescatarTicketsAtascadosInputDTO,
)
from tickets.infrastructure import container

RESCATAR = "tickets.tasks.rescatar_tickets_atascados"  # tickets.tasks.*: la cola ocr (es una consulta y unos encolados)


@shared_task(name=RESCATAR, ignore_result=True)
def rescatar_tickets_atascados() -> int:
    return container.rescatar_tickets_atascados().ejecutar(RescatarTicketsAtascadosInputDTO())
```

La entrada `rescatar-tickets-atascados` del `CELERY_BEAT_SCHEDULE` (módulo 74, cada 15 minutos) no cambia: la *task* conserva su nombre con `name=`.

El barrido solo recoge lo que lleva una hora quieto. Soporte no tiene por qué esperar tanto cuando un usuario escribe "mi ticket sigue en *procesando*" (módulo 79): para eso hay otro *use case*, que el *backoffice* llama cuando `ReprocesarTicketUseCase` responde que el ticket no está en revisión ni en error. La condición de "parado" va en el `UPDATE` del repositorio (`reanudar(id, antes_de, ahora)`), no en un `if` sobre el BO: si el *worker* lo reclama entre medias, no encuentra la fila y no se encola dos veces.

```python
# tickets/application/desatascar_ticket_use_case/desatascar_ticket_use_case.py (módulos 79 y 88)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion
from core.domain.enums.rol import Rol
from tickets.application.desatascar_ticket_use_case.dtos.desatascar_ticket_input_dto import DesatascarTicketInputDTO
from tickets.application.desatascar_ticket_use_case.i_desatascar_ticket_use_case import IDesatascarTicketUseCase
from tickets.domain.enums.estado_ticket import ATASCADO
from tickets.domain.events.ticket_pendiente_event import TicketPendienteEvent
from tickets.domain.exceptions.estado_no_permitido_exception import EstadoNoPermitidoException
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository


class DesatascarTicketUseCase(IDesatascarTicketUseCase):
    """Soporte vuelve a encolar un ticket parado en pendiente o procesando, sin esperar al barrido (Beat lo lanza
    cada 15 minutos, pero solo recoge lo que lleva una hora quieto).

    Solo si lleva ATASCADO sin moverse: encolar uno que se está procesando sería trabajo doble. Los intentos vuelven
    a 0 (lo pide una persona, no es otro reintento) y queda en la auditoría.
    """

    rol_minimo = Rol.ADMIN  # lo pide el backoffice, con Actor.soporte

    def __init__(
        self,
        *,
        tickets: ITicketCommandRepository,
        auditoria: IAuditoria,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.tickets, self.auditoria, self.eventos, self.uow, self.reloj = tickets, auditoria, eventos, uow, reloj

    def ejecutar(self, entrada: DesatascarTicketInputDTO) -> None:
        entrada.actor.exigir(self.rol_minimo)
        ahora = self.reloj.ahora()
        with self.uow:
            ticket = self.tickets.obtener(entrada.hogar_id, entrada.ticket_id, bloquear=True)
            antes = ticket.instantanea()
            if not self.tickets.reanudar(ticket.id, ahora - ATASCADO, ahora):
                raise EstadoNoPermitidoException()  # terminado, o vivo: no se toca
            ticket.intentos = 0
            self.auditoria.registrar(Accion.MODIFICAR, ticket, entrada.actor.usuario_id, antes=antes)
            self.eventos.publicar(TicketPendienteEvent(ticket.id))
```

Las importaciones tienen sus equivalentes, el barrido y la parada a mano de soporte (§8.2).

### 7.3 Los *adapters* externos: OCR e IA

El código de Tesseract y del cliente de la IA no cambia de comportamiento; cambia de sitio y de forma: implementan una interfaz y devuelven tipos del dominio (`Lectura`, `DatosTicket`) en vez de `dict`.

```diff
--- backend/tickets/ocr.py   (módulo 87)
+++ backend/tickets/infrastructure/ocr/lector_tesseract.py   (módulo 88)
@@ -1,26 +1,20 @@
-"""Lectura del ticket: texto con Tesseract (imágenes) o la capa de texto del PDF.
-
-Todo es local y gratis. Se ejecuta en el worker de la cola "ocr" (CPU), nunca en la petición.
-"""
+# tickets/infrastructure/ocr/lector_tesseract.py — ILectorDeTickets: texto con Tesseract (imágenes) o la capa de
+# texto del PDF (módulos 74 y 88)
+#
+# Todo es local y gratis. Se ejecuta en el worker de la cola "ocr" (CPU), nunca en la petición. `Lectura` y
+# MIN_CARACTERES son del dominio; LectorTesseract, al final, es el adapter.
 
 import io
-from dataclasses import dataclass
 
 import pypdfium2 as pdfium
 import pytesseract
+from opentelemetry import trace
 from PIL import Image, ImageOps
 
-MIN_CARACTERES = 40  # por debajo, el OCR no ha leído nada útil
-LADO_MINIMO = 1500  # Tesseract lee mal el texto pequeño: se amplía la imagen
-
-
-@dataclass
-class Lectura:
-    texto: str
-    imagen_png: bytes  # la imagen que se ha leído (por si hay que enviársela a la IA)
+from tickets.application.ports.i_lector_de_tickets import ILectorDeTickets
+from tickets.domain.vo.lectura import MIN_CARACTERES, Lectura
 
-    @property
-    def es_util(self) -> bool:
-        return len(self.texto.strip()) >= MIN_CARACTERES
+LADO_MINIMO = 1500  # Tesseract lee mal el texto pequeño: se amplía la imagen
+tracer = trace.get_tracer("gastos.tickets")  # módulo 84: sin OpenTelemetry activo, no hace nada
 
 
@@ -64,2 +58,15 @@ def leer_pdf(contenido: bytes) -> Lectura:
 def leer(contenido: bytes, tipo: str) -> Lectura:
     return leer_pdf(contenido) if tipo == "application/pdf" else leer_imagen(contenido)
+
+
+class LectorTesseract(ILectorDeTickets):
+    """El span "ticket.ocr" (módulo 84) es de este adapter: la telemetría es infraestructura."""
+
+    def leer(self, contenido: bytes, tipo_archivo: str) -> Lectura:
+        with tracer.start_as_current_span("ticket.ocr") as span:
+            lectura = leer(contenido, tipo_archivo)  # la función del módulo (los tests la sustituyen: es lenta)
+            # Atributos para filtrar en Tempo: cuántos caracteres y si sirvió. NUNCA el texto (datos personales)
+            span.set_attributes(
+                {"ticket.tipo": tipo_archivo, "ocr.caracteres": len(lectura.texto), "ocr.util": lectura.es_util}
+            )
+        return lectura
```

El cliente de la IA, sus excepciones (`IAException`, `TransitorioIAException`, `RespuestaIAException`, `ConfiguracionIAException`, cada una en su archivo junto al *adapter*) y la validación de la respuesta (dos *serializers* de DRF: lo que dice la IA es una entrada externa más):

```diff
--- backend/tickets/ia.py   (módulo 87)
+++ backend/tickets/infrastructure/ia/cliente_ia.py   (módulo 88)
@@ -1,8 +1,9 @@
-"""Cliente de IA: convierte el texto (y si hace falta la imagen) de un ticket en datos estructurados.
-
-Habla el formato *Chat Completions* de OpenAI, que hoy entienden casi todos los proveedores
-(Gemini, OpenAI, Mistral, Groq…) y también Ollama en local. Cambiar de proveedor = cambiar
-IA_BASE_URL, IA_MODELO e IA_API_KEY. El resto del proyecto solo conoce `extraer_ticket()`.
-"""
+# tickets/infrastructure/ia/cliente_ia.py — el cliente de la IA: convierte el texto (y si hace falta la imagen) de
+# un ticket en datos estructurados (módulos 74, 84 y 88)
+#
+# Habla el formato *Chat Completions* de OpenAI, que hoy entienden casi todos los proveedores
+# (Gemini, OpenAI, Mistral, Groq…) y también Ollama en local. Cambiar de proveedor = cambiar
+# IA_BASE_URL, IA_MODELO e IA_API_KEY. El resto del proyecto solo conoce la interfaz IExtractorDeDatos; su
+# adapter (extractor_ia.py) usa este cliente y el circuit breaker, y devuelve un DatosTicket del dominio.
 
 import base64
@@ -10,34 +11,18 @@ import functools
 import json
 import logging
 import time
-from decimal import ROUND_HALF_UP, Decimal
 
 import httpx
 from django.conf import settings
 from opentelemetry import metrics, trace
-from rest_framework import serializers
-
-from core.circuito import CircuitBreaker
-
-
-class ErrorIA(Exception):
-    pass
-
-
-class ErrorTransitorioIA(ErrorIA):
-    """Timeout, 429, 5xx, red: tiene sentido reintentar más tarde."""
-
-
-class ErrorRespuestaIA(ErrorIA):
-    """La IA respondió, pero algo no cuadra (JSON inválido, datos imposibles, 4xx): reintentar no ayuda."""
-
-
-class ErrorConfiguracionIA(ErrorIA):
-    """401/403/404: la clave, la URL o el modelo están mal configurados. No es cosa del ticket (todos fallarían):
-    el ticket va a `error` (se puede reprocesar cuando se arregle) y queda en el log como error, para la alerta."""
 
+from core.infrastructure.cache.circuit_breaker import CircuitBreaker
+from tickets.infrastructure.ia.configuracion_ia_exception import ConfiguracionIAException
+from tickets.infrastructure.ia.datos_ticket_serializer import validar
+from tickets.infrastructure.ia.respuesta_ia_exception import RespuestaIAException
+from tickets.infrastructure.ia.transitorio_ia_exception import TransitorioIAException
 
 logger = logging.getLogger(__name__)
 
 # Solo cuenta lo transitorio: un RespuestaIAException (un ticket que el modelo no entiende) es culpa del ticket
 breaker_ia = CircuitBreaker("ia", umbral=5, enfriamiento=120, cuentan=(TransitorioIAException,))
@@ -84,44 +73,4 @@ def esquema(categorias: list[str]) -> dict:
 
 
-# ── Validación: la salida de la IA es una entrada externa más; se valida igual que una petición ──
-class DecimalRedondeado(serializers.DecimalField):
-    """Redondea en vez de rechazar: un LLM devuelve 4.849999 donde el ticket dice 4,85.
-
-    El parámetro `rounding` de DecimalField no basta: DRF comprueba los decimales ANTES de redondear.
-    """
-
-    def validate_precision(self, valor):
-        return super().validate_precision(valor.quantize(Decimal(1).scaleb(-self.decimal_places), ROUND_HALF_UP))
-
-
-class LineaIASerializer(serializers.Serializer):
-    descripcion = serializers.CharField(max_length=200)
-    cantidad = DecimalRedondeado(max_digits=8, decimal_places=3, min_value=Decimal("0.001"))
-    precio_unitario = DecimalRedondeado(max_digits=10, decimal_places=2)
-
-
-class DatosTicketSerializer(serializers.Serializer):
-    comercio = serializers.CharField(max_length=120, allow_blank=True, trim_whitespace=True)
-    nif = serializers.CharField(max_length=15, allow_blank=True, required=False, default="")
-    fecha = serializers.DateField(allow_null=True)
-    total = DecimalRedondeado(max_digits=10, decimal_places=2, min_value=Decimal("0.01"), allow_null=True)
-    moneda = serializers.CharField(max_length=3, required=False, default="EUR")
-    categoria = serializers.CharField(max_length=60, allow_blank=True, required=False, default="")
-    lineas = LineaIASerializer(many=True, required=False, default=list)
-    confianza = serializers.FloatField(min_value=0, max_value=1)
-
-    def to_internal_value(self, datos):
-        if isinstance(datos, dict) and datos.get("fecha") == "":
-            datos = {**datos, "fecha": None}
-        return super().to_internal_value(datos)
-
-
-def validar(datos) -> dict:
-    s = DatosTicketSerializer(data=datos)
-    if not s.is_valid():
-        raise ErrorRespuestaIA(f"Datos de la IA no válidos: {s.errors}")
-    return s.validated_data
-
-
 class ClienteIA:
     def __init__(self, *, base_url: str, api_key: str, modelo: str, timeout: float = 30.0, compartido=False):
@@ -180,19 +129,19 @@ class ClienteIA:
         except httpx.TransportError as e:  # timeouts, conexión rechazada, DNS…
             duracion_ia.record(time.perf_counter() - inicio, modelo | {"error.type": e.__class__.__name__})
-            raise ErrorTransitorioIA(f"Error de red: {e.__class__.__name__}") from e
+            raise TransitorioIAException(f"Error de red: {e.__class__.__name__}") from e
         duracion_ia.record(time.perf_counter() - inicio, modelo)
         self._anotar_span(r)
         if r.status_code == 429 or r.status_code >= 500:
-            raise ErrorTransitorioIA(f"HTTP {r.status_code}")
+            raise TransitorioIAException(f"HTTP {r.status_code}")
         if r.status_code in (401, 403, 404):
             logger.error("IA mal configurada (HTTP %s): %s", r.status_code, r.text[:300])
-            raise ErrorConfiguracionIA(f"HTTP {r.status_code}")
+            raise ConfiguracionIAException()
         if r.is_error:  # un 400: la petición no le vale (un JSON Schema que no admite, por ejemplo)
             logger.warning("La IA rechaza la petición (HTTP %s): %s", r.status_code, r.text[:300])
-            raise ErrorRespuestaIA(f"HTTP {r.status_code}")
+            raise RespuestaIAException(f"HTTP {r.status_code}")
         try:
             return json.loads(r.json()["choices"][0]["message"]["content"])
         except (KeyError, IndexError, TypeError, ValueError) as e:
-            raise ErrorRespuestaIA("La respuesta no contiene un JSON válido") from e
+            raise RespuestaIAException("La respuesta no contiene un JSON válido") from e
 
     def _anotar_span(self, r: httpx.Response) -> None:
```

```python
# tickets/infrastructure/ia/extractor_ia.py — IExtractorDeDatos con el cliente de la IA y su circuit breaker (módulos 74, 84 y 88)
from opentelemetry import trace

from tickets.application.ports.i_extractor_de_datos import IExtractorDeDatos
from tickets.domain.exceptions.datos_ilegibles_exception import DatosIlegiblesException
from tickets.domain.vo.datos_ticket import DatosTicket
from tickets.domain.vo.linea import Linea
from tickets.infrastructure.ia.cliente_ia import ClienteIA, breaker_ia
from tickets.infrastructure.ia.respuesta_ia_exception import RespuestaIAException

tracer = trace.get_tracer("gastos.tickets")


def a_datos(validados: dict) -> DatosTicket:
    return DatosTicket(
        comercio=validados["comercio"],
        nif=validados["nif"],
        fecha=validados["fecha"],
        total=validados["total"],
        moneda=validados["moneda"],
        categoria=validados["categoria"],
        lineas=tuple(Linea(li["descripcion"], li["cantidad"], li["precio_unitario"]) for li in validados["lineas"]),
        confianza=validados["confianza"],
    )


class ExtractorIA(IExtractorDeDatos):
    """Lo que la IA responde mal (RespuestaIAException) es DatosIlegiblesException para el dominio; los errores
    pasajeros y CircuitoAbiertoException siguen su camino hasta la tarea, que reintenta (módulo 74)."""

    def extraer(self, texto: str, categorias: list[str], imagen_png: bytes | None = None) -> DatosTicket:
        with tracer.start_as_current_span("ticket.ia") as span:
            span.set_attribute("ia.con_imagen", imagen_png is not None)
            try:
                with ClienteIA.desde_settings() as cliente:
                    datos = breaker_ia.llamar(cliente.extraer_ticket, texto, categorias, imagen_png)
            except RespuestaIAException as e:
                raise DatosIlegiblesException(str(e)) from e
            span.set_attribute("ia.confianza", datos["confianza"])
        return a_datos(datos)
```

- Los *spans* `ticket.ocr` y `ticket.ia` del módulo 84 se quedan en los *adapters*: la telemetría es infraestructura.
- `ExtractorIA` convierte la respuesta en `DatosTicket` y traduce `RespuestaIAException` a `DatosIlegiblesException` (del dominio). La validación de lo que dice la IA está en un solo sitio.

### 7.4 El *adapter* hacia finanzas

```python
# tickets/infrastructure/finanzas/gastos_en_finanzas.py — IGastos con los use cases de finanzas (módulo 88)
#
# Un adapter hacia OTRA app: traduce lo que los tickets necesitan ("el gasto de este ticket") al idioma de finanzas
# (InputDTOs de sus use cases, pedidos a su contenedor; para leer, sus query services). Es la única pieza de tickets
# que conoce finanzas por dentro: si mañana finanzas cambia un use case, se toca este archivo y nada más
# (anti-corruption layer).
from core.domain.repositories.queries.listado_del_hogar_query import ListadoDelHogarQuery
from finanzas.application.apuntar_movimientos_use_case.dtos.apuntar_movimientos_input_dto import (
    ApuntarMovimientosInputDTO,
)
from finanzas.application.apuntar_movimientos_use_case.dtos.movimiento_apuntado_input_dto import (
    MovimientoApuntadoInputDTO,
)
from finanzas.application.descartar_propuestos_use_case.dtos.descartar_propuestos_input_dto import (
    DescartarPropuestosInputDTO,
)
from finanzas.application.modificar_movimiento_use_case.dtos.modificar_movimiento_input_dto import (
    ModificarMovimientoInputDTO,
)
from finanzas.application.registrar_movimiento_use_case.dtos.registrar_movimiento_input_dto import (
    RegistrarMovimientoInputDTO,
)
from finanzas.domain.enums.origen import Origen
from finanzas.infrastructure import container as finanzas
from finanzas.infrastructure.database.repositories.categoria_query_service_orm import CategoriaQueryServiceORM
from finanzas.infrastructure.database.repositories.cuenta_query_service_orm import CuentaQueryServiceORM
from tickets.application.ports.i_gastos import IGastos


class GastosEnFinanzas(IGastos):
    def nombres_de_categorias(self, hogar_id: int) -> list[str]:
        return [c.nombre for c in CategoriaQueryServiceORM().listar(ListadoDelHogarQuery(hogar_id))]

    def existe_cuenta(self, hogar_id: int, cuenta_id: int) -> bool:
        return CuentaQueryServiceORM().existe(hogar_id, cuenta_id)

    def apuntar(
        self, *, hogar_id, actor, cuenta_id, fecha, total, concepto, comercio, nif, categoria_sugerida, revisado
    ):
        apuntado = MovimientoApuntadoInputDTO(
            fecha=fecha,
            importe=-total,  # un ticket es un gasto
            concepto=concepto,
            comercio=comercio,
            nif=nif,
            categoria_sugerida=categoria_sugerida,
            revisado=revisado,
        )
        entrada = ApuntarMovimientosInputDTO(hogar_id, actor, cuenta_id, Origen.TICKET, (apuntado,))
        [movimiento_id] = finanzas.apuntar_movimientos().ejecutar(entrada)
        return movimiento_id

    def registrar(self, *, hogar_id, actor, cuenta_id, fecha, total, concepto, categoria_id):
        entrada = RegistrarMovimientoInputDTO(
            hogar_id=hogar_id,
            actor=actor,
            cuenta_id=cuenta_id,
            fecha=fecha,
            importe=-total,
            concepto=concepto,
            categoria_id=categoria_id,
            origen=Origen.TICKET,
        )
        return finanzas.registrar_movimiento().ejecutar(entrada).id

    def corregir(self, *, hogar_id, actor, movimiento_id, fecha, total, concepto, categoria_id):
        cambios = {
            "fecha": fecha,
            "importe": -total,
            "concepto": concepto,
            "categoria_id": categoria_id,
            "revisado": True,
        }
        finanzas.modificar_movimiento().ejecutar(ModificarMovimientoInputDTO(hogar_id, actor, movimiento_id, cambios))

    def descartar(self, *, hogar_id, actor, movimiento_id):
        entrada = DescartarPropuestosInputDTO(hogar_id, actor, (movimiento_id,))
        return bool(finanzas.descartar_propuestos().ejecutar(entrada))
```

Cuatro operaciones, cuatro *use cases* de finanzas: `apuntar` (el proceso: `ApuntarMovimientosUseCase` con `origen=TICKET`), `registrar` y `corregir` (la persona: `RegistrarMovimientoUseCase` y `ModificarMovimientoUseCase`, que auditan) y `descartar` (`DescartarPropuestosUseCase`: solo si nadie lo ha revisado). Leer los nombres de las categorías y si existe la cuenta, con los *query services* de finanzas.

### 7.5 Persistencia, publicador, *task* y contenedor

```python
# tickets/infrastructure/database/repositories/ticket_command_repository_orm.py — ITicketCommandRepository con el ORM (módulo 88)
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from core.infrastructure.database.guardado import nombre_constraint
from tickets.domain.bo.ticket import Ticket
from tickets.domain.enums.estado_ticket import SIN_TERMINAR, EstadoTicket
from tickets.domain.exceptions.ticket_no_encontrado_exception import TicketNoEncontradoException
from tickets.domain.exceptions.ticket_repetido_exception import TicketRepetidoException
from tickets.domain.repositories.i_ticket_command_repository import ITicketCommandRepository
from tickets.infrastructure.database.mappers.ticket_mapper import datos_a_json, ticket_a_bo
from tickets.infrastructure.database.models.linea_ticket_model import LineaTicket as LineaTicketModel
from tickets.infrastructure.database.models.ticket_model import Ticket as TicketModel

CAMPOS = ["estado", "intentos", "texto_ocr", "datos_ia", "confianza", "error", "procesado_en", "movimiento"]


class TicketCommandRepositoryORM(ITicketCommandRepository):
    def crear(self, ticket: Ticket, contenido) -> None:
        fila = TicketModel(
            hogar_id=ticket.hogar_id,
            cuenta_id=ticket.cuenta_id,
            subido_por_id=ticket.subido_por_id,
            archivo=contenido,  # FileField: al guardar, el storage le da su nombre (ruta_ticket)
            nombre_original=ticket.nombre_original,
            tipo=ticket.tipo_archivo,
            huella_archivo=ticket.huella_archivo,
        )
        try:
            with transaction.atomic():  # savepoint: el error del dominio no rompe la transacción del use case
                fila.save(force_insert=True)
        except IntegrityError as e:
            if nombre_constraint(e) == "ticket_archivo_unico_por_hogar":
                raise TicketRepetidoException() from e
            raise
        ticket.id, ticket.archivo = fila.pk, fila.archivo.name

    def _fila(self, consulta, bloquear: bool) -> TicketModel:
        if bloquear:
            consulta = consulta.select_for_update()
        fila = consulta.first()
        if fila is None:
            raise TicketNoEncontradoException()
        return fila

    def obtener(self, hogar_id: int, ticket_id: int, *, bloquear: bool = False) -> Ticket:
        fila = self._fila(TicketModel.objects.filter(hogar_id=hogar_id, pk=ticket_id), bloquear)
        return ticket_a_bo(fila, list(fila.lineas.all()))

    def bloquear(self, ticket_id: int) -> Ticket:
        fila = self._fila(TicketModel.objects.filter(pk=ticket_id), bloquear=True)
        return ticket_a_bo(fila, list(fila.lineas.all()))

    def reclamar(self, ticket_id: int) -> Ticket | None:
        # Se admite `procesando` para que los reintentos de la tarea puedan continuar (módulo 74)
        reclamado = TicketModel.objects.filter(pk=ticket_id, estado__in=SIN_TERMINAR).update(
            estado=EstadoTicket.PROCESANDO, intentos=F("intentos") + 1, error="", actualizado=timezone.now()
        )  # update() no toca auto_now: sin esto, un ticket que se reintenta parecería atascado
        return ticket_a_bo(TicketModel.objects.get(pk=ticket_id)) if reclamado else None

    def guardar(self, ticket: Ticket) -> None:
        fila = TicketModel.objects.get(pk=ticket.id)
        fila.estado, fila.intentos, fila.texto_ocr = ticket.estado, ticket.intentos, ticket.texto_ocr
        fila.datos_ia, fila.confianza, fila.error = datos_a_json(ticket.datos), ticket.confianza, ticket.error
        fila.procesado_en, fila.movimiento_id = ticket.procesado_en, ticket.movimiento_id
        fila.save(update_fields=[*CAMPOS, "actualizado"])
        actuales = [(li.descripcion, li.cantidad, li.precio_unitario) for li in fila.lineas.all()]
        if actuales != [(li.descripcion, li.cantidad, li.precio_unitario) for li in ticket.lineas]:
            fila.lineas.all().delete()
            LineaTicketModel.objects.bulk_create(
                LineaTicketModel(
                    ticket=fila,
                    orden=i,
                    descripcion=li.descripcion,
                    cantidad=li.cantidad,
                    precio_unitario=li.precio_unitario,
                )
                for i, li in enumerate(ticket.lineas, start=1)
            )

    def guardar_texto(self, ticket_id: int, texto: str) -> None:
        TicketModel.objects.filter(pk=ticket_id).update(texto_ocr=texto)

    def terminar_sin_gasto(self, ticket_id: int, estado: EstadoTicket, mensaje: str, ahora) -> bool:
        return bool(
            TicketModel.objects.filter(pk=ticket_id, estado__in=SIN_TERMINAR).update(
                estado=estado, error=mensaje, procesado_en=ahora
            )
        )

    def atascados(self, antes_de):
        filas = TicketModel.objects.filter(estado__in=SIN_TERMINAR, actualizado__lt=antes_de)
        return list(filas.values_list("pk", "intentos"))

    def tocar(self, ticket_id, ahora):
        TicketModel.objects.filter(pk=ticket_id).update(actualizado=ahora)

    def reanudar(self, ticket_id, antes_de, ahora):
        filas = TicketModel.objects.filter(pk=ticket_id, estado__in=SIN_TERMINAR, actualizado__lt=antes_de)
        return bool(filas.update(intentos=0, actualizado=ahora))

    def leer_archivo(self, ticket: Ticket) -> bytes:
        with TicketModel.objects.get(pk=ticket.id).archivo.open("rb") as f:
            return f.read()

    def eliminar(self, ticket: Ticket) -> None:
        TicketModel.objects.filter(pk=ticket.id).delete()
```

- `crear` guarda el archivo y la fila; `ticket_archivo_unico_por_hogar` se traduce a `TicketRepetidoException` (400 en `errors.archivo`), con un *savepoint*, como en finanzas.
- `reclamar` y `terminar_sin_gasto` son `UPDATE` condicionales: el estado de partida va en el `WHERE`.
- `reclamar` pone además `actualizado` a mano: `update()` no dispara `auto_now`, y de esa fecha viven `ATASCADO` y el barrido. Sin ella, un ticket que se reintenta parecería parado.
- `atascados`, `tocar` y `reanudar` son los del rescate (§7.2). `reanudar` lleva la condición de «parado» en el `WHERE`: si el *worker* lo reclama entre medias, no encuentra la fila y soporte no lo encola dos veces.

El lado de lectura: los tickets del hogar con sus líneas y su gasto (sin N+1), filtrados y paginados, y los atascados:

```python
# tickets/infrastructure/database/repositories/ticket_query_service_orm.py — ITicketQueryService con el ORM (módulo 88)
from functools import reduce
from operator import and_

from django.db.models import Q
from django.utils import timezone

from core.infrastructure.database import paginacion
from tickets.domain.enums.estado_ticket import ATASCADO, SIN_TERMINAR
from tickets.domain.read_models.gasto_del_ticket import GastoDelTicket
from tickets.domain.read_models.linea_listada import LineaListada
from tickets.domain.read_models.ticket_listado import TicketListado
from tickets.domain.repositories.i_ticket_query_service import ITicketQueryService
from tickets.domain.repositories.queries.tickets_query import TicketsQuery
from tickets.infrastructure.database.models.ticket_model import Ticket as TicketModel

CAMPOS_BUSQUEDA = ("nombre_original", "texto_ocr")


def _a_read_model(t: TicketModel) -> TicketListado:
    m = t.movimiento
    return TicketListado(
        id=t.pk,
        estado=t.estado,
        cuenta_id=t.cuenta_id,
        nombre_original=t.nombre_original,
        tipo=t.tipo,
        archivo=t.archivo.name,
        confianza=t.confianza,
        error=t.error,
        datos_ia=t.datos_ia,
        intentos=t.intentos,
        lineas=tuple(
            LineaListada(li.orden, li.descripcion, li.cantidad, li.precio_unitario, li.importe) for li in t.lineas.all()
        ),
        gasto=None if m is None else GastoDelTicket(m.pk, m.fecha, m.importe, m.concepto, m.categoria_id, m.revisado),
        creado=t.creado,
        procesado_en=t.procesado_en,
    )


def atascados():
    """Pendientes o procesando sin moverse desde hace ATASCADO, 30 minutos (soporte, módulo 79; métrica, módulo 84)."""
    return TicketModel.objects.filter(estado__in=SIN_TERMINAR, actualizado__lt=timezone.now() - ATASCADO)


class TicketQueryServiceORM(ITicketQueryService):
    @staticmethod
    def _del_hogar(hogar_id: int):
        return TicketModel.objects.filter(hogar_id=hogar_id).select_related("movimiento").prefetch_related("lineas")

    def listar(self, query: TicketsQuery):
        qs = self._del_hogar(query.hogar_id)
        if query.estado is not None:
            qs = qs.filter(estado=query.estado)
        if query.cuenta_id is not None:
            qs = qs.filter(cuenta_id=query.cuenta_id)
        if query.busqueda:  # cada término en alguno de los campos; todos los términos a la vez (SearchFilter)
            terminos = (
                reduce(Q.__or__, (Q(**{f"{c}__icontains": t}) for c in CAMPOS_BUSQUEDA)) for t in query.busqueda
            )
            qs = qs.filter(reduce(and_, terminos))
        return paginacion.por_numero(qs.order_by(*(query.orden or ("-creado",))), query.paginacion, _a_read_model)

    def detalle(self, hogar_id, ticket_id):
        fila = self._del_hogar(hogar_id).filter(pk=ticket_id).first()
        return None if fila is None else _a_read_model(fila)

    def contar_atascados(self) -> int:
        return atascados().count()
```

```python
# tickets/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de los tickets (módulos 74, 76 y 88)
#
# Cada use case publica un hecho y aquí se decide qué significa. Todo con on_commit: si la transacción se deshace,
# ni se encola la tarea ni se avisa; y el worker nunca lee un ticket que aún no está guardado.
from celery import current_app
from django.core.files.storage import default_storage
from django.db import transaction

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from tickets.domain.events.ticket_borrado_event import TicketBorradoEvent
from tickets.domain.events.ticket_pendiente_event import TicketPendienteEvent
from tickets.domain.events.ticket_terminado_event import TicketTerminadoEvent
from tickets.infrastructure.database.models.ticket_model import Ticket as TicketModel
from tickets.infrastructure.signals import tickets_signals

PROCESAR_TICKET = "tickets.tasks.procesar_ticket"


def _encolar(ticket_id: int) -> None:
    # La tarea, por su nombre (el de name=, módulo 87): el publicador no importa tasks/, que está por encima
    # (tasks → container → messaging)
    current_app.tasks[PROCESAR_TICKET].delay(ticket_id)


def _avisar_terminado(ticket_id: int) -> None:
    ticket = TicketModel.objects.select_related("hogar", "subido_por").get(pk=ticket_id)
    tickets_signals.ticket_terminado.send_robust(sender=TicketModel, ticket=ticket)  # las notificaciones (módulo 76)


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case TicketPendienteEvent(ticket_id=pk):
                    transaction.on_commit(lambda pk=pk: _encolar(pk))
                case TicketTerminadoEvent(ticket_id=pk):
                    transaction.on_commit(lambda pk=pk: _avisar_terminado(pk))
                case TicketBorradoEvent(archivo=nombre):
                    transaction.on_commit(lambda nombre=nombre: default_storage.delete(nombre))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

```python
# tickets/infrastructure/tasks/procesar_ticket_task.py — adapter de entrada de Celery (módulos 26, 74, 84 y 88)
import logging

from celery import Task, shared_task
from opentelemetry import metrics

from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException
from tickets.application.procesar_ticket_use_case.dtos.procesar_ticket_input_dto import ProcesarTicketInputDTO
from tickets.application.terminar_sin_gasto_use_case.dtos.terminar_sin_gasto_input_dto import TerminarSinGastoInputDTO
from tickets.domain.enums.estado_ticket import EstadoTicket
from tickets.infrastructure import container
from tickets.infrastructure.ia.configuracion_ia_exception import ConfiguracionIAException
from tickets.infrastructure.ia.transitorio_ia_exception import TransitorioIAException
from tickets.infrastructure.messaging.publicador_eventos_django import PROCESAR_TICKET

logger = logging.getLogger(__name__)

# Módulo 84: una métrica de NEGOCIO. Las automáticas dicen cuánto tarda la web; esta, cuántos tickets
# terminan bien, en revisión o con error. En Prometheus: gastos_tickets_procesados_total{estado="…"}
procesados = metrics.get_meter("gastos.tickets").create_counter(
    "gastos.tickets.procesados", unit="{ticket}", description="Tickets que terminan de procesarse, por estado"
)
# Las tres series a 0 desde el arranque del proceso: increase() no ve el salto "no existía → 1", y el PRIMER
# ticket de cada proceso no contaría (el panel marcaría uno menos por cada proceso arrancado)
for _estado in (EstadoTicket.PROCESADO, EstadoTicket.REVISAR, EstadoTicket.ERROR):
    procesados.add(0, {"estado": _estado})


class TareaTicket(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Fallo definitivo (sin más reintentos o error no previsto): el ticket queda en `error`."""
        logger.warning("Ticket %s fallido: %r", args[0], exc)
        container.terminar_sin_gasto().ejecutar(TerminarSinGastoInputDTO(args[0], f"{exc.__class__.__name__}: {exc}"))
        procesados.add(1, {"estado": EstadoTicket.ERROR})


# name= explícito (módulo 87): el nombre de siempre. Además de los mensajes ya encolados, de él depende la COLA:
# CELERY_TASK_ROUTES manda "tickets.tasks.*" a la cola "ocr", la de los workers con Tesseract.
@shared_task(
    name=PROCESAR_TICKET,
    base=TareaTicket,
    bind=True,
    acks_late=True,  # si el worker muere a mitad, RabbitMQ entrega el mensaje a otro (por eso es idempotente)
    autoretry_for=(TransitorioIAException, CircuitoAbiertoException),
    retry_backoff=30,  # topes de 30 s, 60 s, 120 s… hasta retry_backoff_max; con jitter, entre 0 y el tope
    retry_backoff_max=900,
    retry_jitter=True,
    max_retries=5,
    rate_limit="30/m",  # por worker: no saturar la cuota del proveedor de IA
)
def procesar_ticket(self, ticket_id: int) -> str:
    try:
        estado = container.procesar_ticket().ejecutar(ProcesarTicketInputDTO(ticket_id))
    except ConfiguracionIAException as e:  # todos los tickets fallarían: a `error`, reprocesable, con un mensaje neutro
        container.terminar_sin_gasto().ejecutar(TerminarSinGastoInputDTO(ticket_id, str(e)))
        estado = EstadoTicket.ERROR
    if estado is None:
        return "omitido"
    procesados.add(1, {"estado": estado})
    logger.info("Ticket %s terminado: %s", ticket_id, estado)  # dentro de la traza: Loki ↔ Tempo
    return estado
```

```python
# tickets/infrastructure/container.py — composition root de los tickets (módulo 88)
from django.conf import settings

from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.auditoria_django import AuditoriaDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from tickets.application.borrar_ticket_use_case.borrar_ticket_use_case import BorrarTicketUseCase
from tickets.application.borrar_ticket_use_case.i_borrar_ticket_use_case import IBorrarTicketUseCase
from tickets.application.confirmar_ticket_use_case.confirmar_ticket_use_case import ConfirmarTicketUseCase
from tickets.application.confirmar_ticket_use_case.i_confirmar_ticket_use_case import IConfirmarTicketUseCase
from tickets.application.contar_tickets_atascados_use_case.contar_tickets_atascados_use_case import (
    ContarTicketsAtascadosUseCase,
)
from tickets.application.contar_tickets_atascados_use_case.i_contar_tickets_atascados_use_case import (
    IContarTicketsAtascadosUseCase,
)
from tickets.application.desatascar_ticket_use_case.desatascar_ticket_use_case import DesatascarTicketUseCase
from tickets.application.desatascar_ticket_use_case.i_desatascar_ticket_use_case import IDesatascarTicketUseCase
from tickets.application.listar_tickets_use_case.i_listar_tickets_use_case import IListarTicketsUseCase
from tickets.application.listar_tickets_use_case.listar_tickets_use_case import ListarTicketsUseCase
from tickets.application.obtener_ticket_use_case.i_obtener_ticket_use_case import IObtenerTicketUseCase
from tickets.application.obtener_ticket_use_case.obtener_ticket_use_case import ObtenerTicketUseCase
from tickets.application.procesar_ticket_use_case.i_procesar_ticket_use_case import IProcesarTicketUseCase
from tickets.application.procesar_ticket_use_case.procesar_ticket_use_case import ProcesarTicketUseCase
from tickets.application.reprocesar_ticket_use_case.i_reprocesar_ticket_use_case import IReprocesarTicketUseCase
from tickets.application.reprocesar_ticket_use_case.reprocesar_ticket_use_case import ReprocesarTicketUseCase
from tickets.application.rescatar_tickets_atascados_use_case.i_rescatar_tickets_atascados_use_case import (
    IRescatarTicketsAtascadosUseCase,
)
from tickets.application.rescatar_tickets_atascados_use_case.rescatar_tickets_atascados_use_case import (
    RescatarTicketsAtascadosUseCase,
)
from tickets.application.subir_ticket_use_case.i_subir_ticket_use_case import ISubirTicketUseCase
from tickets.application.subir_ticket_use_case.subir_ticket_use_case import SubirTicketUseCase
from tickets.application.terminar_sin_gasto_use_case.i_terminar_sin_gasto_use_case import ITerminarSinGastoUseCase
from tickets.application.terminar_sin_gasto_use_case.terminar_sin_gasto_use_case import TerminarSinGastoUseCase
from tickets.infrastructure.database.repositories.ticket_command_repository_orm import TicketCommandRepositoryORM
from tickets.infrastructure.database.repositories.ticket_query_service_orm import TicketQueryServiceORM
from tickets.infrastructure.finanzas.gastos_en_finanzas import GastosEnFinanzas
from tickets.infrastructure.ia.extractor_ia import ExtractorIA
from tickets.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango
from tickets.infrastructure.ocr.lector_tesseract import LectorTesseract


def _transaccion_y_eventos() -> dict:
    return {"uow": UnidadDeTrabajoDjango(), "eventos": PublicadorEventosDjango()}


def subir_ticket() -> ISubirTicketUseCase:
    return SubirTicketUseCase(
        tickets=TicketCommandRepositoryORM(), gastos=GastosEnFinanzas(), **_transaccion_y_eventos()
    )


def procesar_ticket() -> IProcesarTicketUseCase:
    return ProcesarTicketUseCase(
        tickets=TicketCommandRepositoryORM(),
        lector=LectorTesseract(),
        extractor=ExtractorIA(),
        gastos=GastosEnFinanzas(),
        reloj=RelojDjango(),
        umbral_confianza=settings.TICKETS_UMBRAL_CONFIANZA,  # se lee en cada llamada: override_settings funciona
        **_transaccion_y_eventos(),
    )


def terminar_sin_gasto() -> ITerminarSinGastoUseCase:
    return TerminarSinGastoUseCase(
        tickets=TicketCommandRepositoryORM(), reloj=RelojDjango(), **_transaccion_y_eventos()
    )


def confirmar_ticket() -> IConfirmarTicketUseCase:
    return ConfirmarTicketUseCase(
        tickets=TicketCommandRepositoryORM(), gastos=GastosEnFinanzas(), uow=UnidadDeTrabajoDjango()
    )


def reprocesar_ticket() -> IReprocesarTicketUseCase:
    return ReprocesarTicketUseCase(
        tickets=TicketCommandRepositoryORM(),
        gastos=GastosEnFinanzas(),
        auditoria=AuditoriaDjango(),
        **_transaccion_y_eventos(),
    )


def borrar_ticket() -> IBorrarTicketUseCase:
    return BorrarTicketUseCase(tickets=TicketCommandRepositoryORM(), **_transaccion_y_eventos())


# ── Lectura ──
def listar_tickets() -> IListarTicketsUseCase:
    return ListarTicketsUseCase(tickets=TicketQueryServiceORM())


def obtener_ticket() -> IObtenerTicketUseCase:
    return ObtenerTicketUseCase(tickets=TicketQueryServiceORM())


def rescatar_tickets_atascados() -> IRescatarTicketsAtascadosUseCase:
    return RescatarTicketsAtascadosUseCase(
        tickets=TicketCommandRepositoryORM(), reloj=RelojDjango(), **_transaccion_y_eventos()
    )


def desatascar_ticket() -> IDesatascarTicketUseCase:
    return DesatascarTicketUseCase(
        tickets=TicketCommandRepositoryORM(),
        auditoria=AuditoriaDjango(),
        reloj=RelojDjango(),
        **_transaccion_y_eventos(),
    )


def contar_tickets_atascados() -> IContarTicketsAtascadosUseCase:
    return ContarTicketsAtascadosUseCase(tickets=TicketQueryServiceORM())
```

La métrica de tickets atascados (ejercicio 2 del módulo 84; si no lo hiciste, sáltate este *diff*) lee con el *use case* de consulta:

```diff
--- backend/tickets/metricas.py   (módulo 87)
+++ backend/tickets/infrastructure/metrics/metricas_tickets.py   (módulo 88)
@@ -1,25 +1,23 @@
-"""Módulo 84, ejercicio 2: los tickets atascados como métrica, para poder avisar de ellos.
-
-Hasta ahora solo se veían si alguien abría la pantalla de soporte (módulo 79). Como métrica, Grafana
-puede avisar cuando aparecen, aunque nadie esté mirando.
-"""
+# tickets/infrastructure/metrics/metricas_tickets.py — los tickets atascados como métrica (ejercicio 2 del
+# módulo 84; módulo 88)
+#
+# Hasta el módulo 84 solo se veían si alguien abría la pantalla de soporte (módulo 79). Como métrica, Grafana
+# puede avisar cuando aparecen, aunque nadie esté mirando.
 
 from django.db import connection
-from django.db.models import Q
-from django.utils import timezone
 from opentelemetry import metrics
 from opentelemetry.metrics import Observation
 
-from core import telemetria
-
-from .models import ATASCADO, Ticket  # el mismo criterio que la pantalla de soporte: 30 min
+from core.infrastructure.telemetry import telemetria
+from tickets.application.contar_tickets_atascados_use_case.dtos.contar_tickets_atascados_input_dto import (
+    ContarTicketsAtascadosInputDTO,
+)
+from tickets.infrastructure import container
 
 
 def contar_atascados() -> int:
-    limite = timezone.now() - ATASCADO
-    return Ticket.objects.filter(
-        Q(estado__in=[Ticket.Estado.PENDIENTE, Ticket.Estado.PROCESANDO]), actualizado__lt=limite
-    ).count()
+    # El mismo criterio que la pantalla de soporte (30 min, ATASCADO): la regla es de los tickets (domain)
+    return container.contar_tickets_atascados().ejecutar(ContarTicketsAtascadosInputDTO())
 
 
 def _observar(_opciones):
```

### 7.6 La API

```python
# tickets/infrastructure/api/v1/views/ticket_viewset.py — adapter de entrada HTTP (módulos 74 y 88)
#
# Escribir: serializer → InputDTO → use case de comando. Leer (listado, detalle, la response de cada acción):
# use case de consulta → OutputDTO → presenter → el mismo serializer de siempre.
from django.core.files.storage import default_storage
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.infrastructure.api.views import consultas
from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
from tickets.application.borrar_ticket_use_case.borrar_ticket_use_case import BorrarTicketUseCase
from tickets.application.borrar_ticket_use_case.dtos.borrar_ticket_input_dto import BorrarTicketInputDTO
from tickets.application.confirmar_ticket_use_case.confirmar_ticket_use_case import ConfirmarTicketUseCase
from tickets.application.confirmar_ticket_use_case.dtos.confirmar_ticket_input_dto import ConfirmarTicketInputDTO
from tickets.application.listar_tickets_use_case.dtos.listar_tickets_input_dto import ListarTicketsInputDTO
from tickets.application.obtener_ticket_use_case.dtos.obtener_ticket_input_dto import ObtenerTicketInputDTO
from tickets.application.reprocesar_ticket_use_case.dtos.reprocesar_ticket_input_dto import ReprocesarTicketInputDTO
from tickets.application.reprocesar_ticket_use_case.reprocesar_ticket_use_case import ReprocesarTicketUseCase
from tickets.application.subir_ticket_use_case.dtos.subir_ticket_input_dto import SubirTicketInputDTO
from tickets.application.subir_ticket_use_case.subir_ticket_use_case import SubirTicketUseCase
from tickets.infrastructure import container
from tickets.infrastructure.api.v1.presenters.ticket_presenter import presentar
from tickets.infrastructure.api.v1.serializers.confirmar_ticket_serializer import ConfirmarTicketSerializer
from tickets.infrastructure.api.v1.serializers.reprocesar_ticket_serializer import ReprocesarTicketSerializer
from tickets.infrastructure.api.v1.serializers.subir_ticket_serializer import SubirTicketSerializer
from tickets.infrastructure.api.v1.serializers.ticket_serializer import TicketSerializer
from tickets.infrastructure.api.v1.serializers.url_archivo_serializer import UrlArchivoSerializer
from tickets.infrastructure.database.models.ticket_model import Ticket as TicketModel


class TicketViewSet(DelHogarViewSet):
    """Tickets del hogar. Subir responde 202: el procesado (OCR + IA) ocurre en segundo plano."""

    # Estos atributos son los de siempre: de ellos salen el esquema OpenAPI y la validación de los query params. El
    # QuerySet de DelHogarViewSet solo lo usa get_object() al borrar.
    modelo = TicketModel
    serializer_class = TicketSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]  # un ticket no se edita: se confirma
    filterset_fields = ["estado", "cuenta"]
    search_fields = ["nombre_original", "texto_ocr"]
    ordering_fields = ["creado"]
    ordering = ["-creado"]
    roles_por_accion = {
        "create": SubirTicketUseCase.rol_minimo,
        "destroy": BorrarTicketUseCase.rol_minimo,
        "confirmar": ConfirmarTicketUseCase.rol_minimo,
        "reprocesar": ReprocesarTicketUseCase.rol_minimo,
    }

    def get_serializer_class(self):
        return {
            "create": SubirTicketSerializer,
            "confirmar": ConfirmarTicketSerializer,
            "reprocesar": ReprocesarTicketSerializer,
        }.get(self.action, TicketSerializer)

    def get_throttles(self):
        # límite "subidas" (60/h) solo en lo que dispara OCR + IA, que cuesta CPU y dinero
        self.throttle_scope = "subidas" if self.action in ("create", "reprocesar") else None
        return super().get_throttles()

    def _leer(self, ticket_id: int):
        leido = container.obtener_ticket().ejecutar(ObtenerTicketInputDTO(self.hogar.pk, self.actor, ticket_id))
        if leido is None:
            raise consultas.no_encontrado(TicketModel)  # el mismo 404 que get_object()
        return leido

    def _respuesta(self, ticket_id: int, codigo=status.HTTP_200_OK):
        ticket = presentar(self._leer(ticket_id))  # la response, del lado de lectura (módulo 87)
        return Response(TicketSerializer(ticket, context=self.get_serializer_context()).data, status=codigo)

    def list(self, request, *args, **kwargs):
        filtro = consultas.filtros(
            consultas.filterset_de_la_view(self, TicketModel), request, TicketModel
        ).form.cleaned_data
        entrada = ListarTicketsInputDTO(
            self.hogar.pk,
            self.actor,
            estado=filtro.get("estado") or None,
            cuenta_id=filtro["cuenta"].pk if filtro.get("cuenta") else None,
            busqueda=consultas.busqueda(request),
            orden=consultas.orden(self, request, TicketModel),
            paginacion=self.paginator.paginacion(request),
        )
        pagina = container.listar_tickets().ejecutar(entrada)
        datos = self.get_serializer([presentar(t) for t in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, datos)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(presentar(self._leer(consultas.id_de_la_url(self)))).data)

    @extend_schema(responses={202: TicketSerializer})
    def create(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        subida = SubirTicketInputDTO(
            hogar_id=self.hogar.pk,
            actor=self.actor,
            cuenta_id=datos["cuenta"].pk,
            contenido=datos["archivo"],
            nombre_original=datos["archivo"].name,
            tipo_archivo=datos["tipo"],
            huella_archivo=datos["huella_archivo"],
        )
        return self._respuesta(container.subir_ticket().ejecutar(subida).id, status.HTTP_202_ACCEPTED)

    def perform_destroy(self, instance):
        container.borrar_ticket().ejecutar(BorrarTicketInputDTO(self.hogar.pk, self.actor, instance.pk))

    @extend_schema(request=ConfirmarTicketSerializer, responses={200: TicketSerializer})
    @action(detail=True, methods=["post"])
    def confirmar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ticket_id = self._leer(consultas.id_de_la_url(self)).id
        confirmacion = ConfirmarTicketInputDTO(
            hogar_id=self.hogar.pk, actor=self.actor, ticket_id=ticket_id, **entrada.a_dominio()
        )
        return self._respuesta(container.confirmar_ticket().ejecutar(confirmacion).id)

    @extend_schema(request=ReprocesarTicketSerializer, responses={202: TicketSerializer})
    @action(detail=True, methods=["post"])
    def reprocesar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        ticket_id = self._leer(consultas.id_de_la_url(self)).id
        reproceso = ReprocesarTicketInputDTO(self.hogar.pk, self.actor, ticket_id, **entrada.validated_data)
        return self._respuesta(container.reprocesar_ticket().ejecutar(reproceso).id, status.HTTP_202_ACCEPTED)

    @extend_schema(responses={200: UrlArchivoSerializer})
    @action(detail=True, methods=["get"])
    def archivo(self, request, *args, **kwargs):
        """URL temporal del archivo (firmada en S3/R2: caduca sola). Un <img> no puede enviar el JWT."""
        nombre = self._leer(consultas.id_de_la_url(self)).archivo
        return Response({"url": request.build_absolute_uri(default_storage.url(nombre))})
```

- **Los atributos de siempre** (`filterset_fields`, `search_fields`, `ordering_fields`, `ordering`) se quedan: de ellos salen el esquema OpenAPI y la validación de los *query params* (`consultas.filtros`, `consultas.orden`, `consultas.busqueda`). Lo que hace la consulta es el *query service*.
- **Las acciones leen su ticket con `ObtenerTicketUseCase`** (404 si no es del hogar) y responden con el detalle recién leído.
- `archivo` devuelve la URL del almacenamiento (`default_storage.url`, firmada en S3/R2) a partir del nombre que trae el OutputDTO.

El *presenter* le da al OutputDTO la forma del modelo que espera `TicketSerializer` (un `ModelSerializer`: `cuenta.pk`, `lineas`, `movimiento.categoria.pk`):

```python
# tickets/infrastructure/api/v1/presenters/ticket_presenter.py — del OutputDTO a lo que lee el serializer (módulo 88)
#
# TicketSerializer es el de siempre (un ModelSerializer: el esquema OpenAPI sale de él) y lee atributos con la forma
# del modelo: cuenta.pk, lineas (una lista), movimiento.categoria.pk. El presenter le da esa forma.
from types import SimpleNamespace

from tickets.application.shared.dtos.ticket_listado_output_dto import TicketListadoOutputDTO


def presentar(t: TicketListadoOutputDTO) -> SimpleNamespace:
    g = t.gasto
    return SimpleNamespace(
        pk=t.id,
        id=t.id,
        estado=t.estado,
        cuenta=SimpleNamespace(pk=t.cuenta_id),
        nombre_original=t.nombre_original,
        tipo=t.tipo,
        confianza=t.confianza,
        error=t.error,
        datos_ia=t.datos_ia,
        intentos=t.intentos,
        lineas=[_linea(li) for li in t.lineas],
        movimiento=None
        if g is None
        else SimpleNamespace(
            pk=g.id,
            id=g.id,
            fecha=g.fecha,
            importe=g.importe,
            concepto=g.concepto,
            categoria=None if g.categoria_id is None else SimpleNamespace(pk=g.categoria_id),
            revisado=g.revisado,
        ),
        creado=t.creado,
        procesado_en=t.procesado_en,
    )


def _linea(li) -> SimpleNamespace:
    return SimpleNamespace(
        orden=li.orden,
        descripcion=li.descripcion,
        cantidad=li.cantidad,
        precio_unitario=li.precio_unitario,
        importe=li.importe,
    )
```

---

## 8. importaciones: los lectores como *adapters*, la deduplicación en el dominio

Un extracto del banco (CSV o PDF) pasa por cuatro fases (módulo 75): subir, analizar (leer y clasificar cada fila sin crear nada), confirmar (lotes en paralelo con un *chord* de Celery) y, si hace falta, deshacer. En el 87 la clasificación vivía en `services.py`, mezclada con consultas al ORM; los lotes escribían en la tabla de movimientos con `bulk_create` y `bulk_update`.

| En el 87 (Django idiomático) | En el 88 |
|---|---|
| `lectores.py` | `domain/vo/{fila_leida,lectura}.py` y `domain/services/saldos.py` (qué es una fila leída, la regla de los saldos) + `infrastructure/lectores/lector_de_archivos.py` (CSV y PDF) |
| `deduplicacion.py` (la huella) + la clasificación de `services.py` | `domain/services/deduplicacion.py`: huella, clasificar, repartir. Lógica pura |
| Los estados de `models.py` | `domain/bo/{importacion,fila}.py`, `domain/enums/{estado_importacion,formato,accion}.py` |
| `Movimiento.objects.bulk_create/bulk_update`, `eventos.registro` a mano | La interfaz `IMovimientos` y su *adapter* `infrastructure/finanzas/movimientos_en_finanzas.py` |
| `services.py` | Un paquete por *use case* en `application/` |

El árbol, a dos niveles:

```text
importaciones/
├── application/
│   ├── {subir_extracto,analizar_extracto,confirmar_importacion,importar_lote}_use_case/
│   ├── {finalizar,fallar,deshacer,detener}_importacion_use_case/
│   ├── rescatar_importaciones_atascadas_use_case/
│   ├── {listar_importaciones,obtener_importacion,listar_filas_importacion}_use_case/
│   ├── ports/                i_lector_de_extractos.py, i_movimientos.py
│   └── shared/dtos/          importacion_output_dto.py, importacion_listada_output_dto.py, fila_listada_output_dto.py
├── domain/
│   ├── bo/                   importacion.py, fila.py
│   ├── enums/                estado_importacion.py, formato.py, accion.py
│   ├── events/               extracto_subido, importacion_{analizada,confirmada,terminada}, lote_importado (_event.py)
│   ├── exceptions/
│   ├── read_models/          importacion_listada.py, fila_listada.py
│   ├── repositories/         i_importacion_command_repository.py, i_importacion_query_service.py, queries/
│   ├── services/             deduplicacion.py, saldos.py, resumen.py
│   └── vo/                   lectura.py, fila_leida.py, candidato.py
├── infrastructure/
│   ├── api/v1/               views/, serializers/, presenters/, urls.py
│   ├── database/             models/, mappers/, repositories/
│   ├── finanzas/             movimientos_en_finanzas.py
│   ├── lectores/             lector_de_archivos.py
│   ├── messaging/            publicador_eventos_django.py
│   ├── signals/              importaciones_signals.py
│   ├── tasks/                analizar_importacion, importar_lote, finalizar_importacion, rescatar_importaciones_atascadas (_task.py), tarea_importacion.py
│   └── container.py
├── apps.py
└── models.py
```

### 8.1 El dominio

Lo que devuelve un lector, y la única regla que no depende del formato:

```python
# importaciones/domain/vo/lectura.py — lo que se lee de un extracto (módulos 75 y 88)
#
# Los lectores (CSV de cualquier banco, PDF) son adapters: infrastructure/lectores/. Todos devuelven esto.
from dataclasses import dataclass, field

from importaciones.domain.vo.fila_leida import FilaLeida


@dataclass
class Lectura:
    filas: list[FilaLeida] = field(default_factory=list)
    avisos: list[dict] = field(default_factory=list)

    def aviso(self, linea: int, mensaje: str) -> None:
        self.avisos.append({"linea": linea, "mensaje": mensaje})
```

```python
# importaciones/domain/services/saldos.py — los saldos de un extracto deben cuadrar (módulos 75 y 88)
from importaciones.domain.vo.lectura import Lectura


def comprobar_saldos(lectura: Lectura) -> None:
    """Si hay saldo, cada fila debe cuadrar con la anterior: detecta filas mal leídas o que faltan.

    Una regla del extracto, no del formato: vale igual para un CSV que para un PDF.
    """
    anterior = None
    for fila in lectura.filas:
        if fila.saldo is None:
            anterior = None
            continue
        if anterior is not None:
            # el extracto puede venir en orden ascendente o descendente
            if fila.saldo != anterior.saldo + fila.importe and anterior.saldo != fila.saldo + anterior.importe:
                lectura.aviso(fila.numero, "El saldo no cuadra con la fila anterior: revisa que no falte ninguna.")
        anterior = fila
```

La deduplicación, entera, sin base de datos:

```python
# importaciones/domain/services/deduplicacion.py — qué se hace con cada fila del extracto (módulos 75 y 88)
#
# Lógica pura: el use case pide los datos a finanzas (las huellas que ya existen, los gastos sin conciliar) y la
# decisión (duplicada, conciliar, crear) se toma aquí, con datos en memoria: se prueba sin base de datos.
import hashlib
from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from core.domain.services.normalizacion import normalizar
from importaciones.domain.bo.fila import Fila
from importaciones.domain.enums.accion import Accion
from importaciones.domain.vo.candidato import Candidato
from importaciones.domain.vo.fila_leida import FilaLeida


def huellas(cuenta_id: int, filas: list[FilaLeida]) -> list[str]:
    """sha256(cuenta | fecha | importe | concepto normalizado | nº de ocurrencia).

    El nº de ocurrencia distingue dos movimientos idénticos legítimos (dos cafés de 1,50 € el mismo día
    en el mismo bar): el primero es #1 y el segundo #2, en este extracto y en cualquier otro que los incluya.
    """
    vistas: Counter = Counter()
    resultado = []
    for fila in filas:
        base = (cuenta_id, fila.fecha.isoformat(), f"{fila.importe:.2f}", normalizar(fila.concepto))
        vistas[base] += 1
        texto = "|".join(map(str, (*base, vistas[base])))
        resultado.append(hashlib.sha256(texto.encode()).hexdigest())
    return resultado


def _emparejar(candidatos: list[Candidato], fecha: date, margen: timedelta) -> Candidato | None:
    """El de fecha más cercana dentro del margen; se retira para no emparejarlo con dos filas."""
    cercanos = [c for c in candidatos if abs(c.fecha - fecha) <= margen]
    if not cercanos:
        return None
    mejor = min(cercanos, key=lambda c: abs(c.fecha - fecha))
    candidatos.remove(mejor)
    return mejor


def clasificar(
    leidas: list[FilaLeida],
    huellas_de_las_filas: list[str],
    existentes: set[str],
    candidatos: Iterable[Candidato],
    margen: timedelta,
) -> list[Fila]:
    """Cada fila: DUPLICADA (ya importada), CONCILIAR (coincide con un gasto que ya estaba) o CREAR."""
    por_importe: dict[Decimal, list[Candidato]] = {}
    for c in candidatos:
        por_importe.setdefault(c.importe, []).append(c)
    filas = []
    for leida, huella in zip(leidas, huellas_de_las_filas, strict=True):
        fila = Fila(leida.numero, leida.fecha, leida.concepto, leida.importe, huella, Accion.CREAR)
        if huella in existentes:
            fila.accion = Accion.DUPLICADA
        elif c := _emparejar(por_importe.get(leida.importe, []), leida.fecha, margen):
            fila.accion, fila.coincide_con_id = Accion.CONCILIAR, c.movimiento_id
        filas.append(fila)
    return filas


def repartir(filas: list[Fila], ya_importadas: set[str]) -> tuple[list[Fila], list[Fila], list[Fila]]:
    """Al importar un lote: (duplicadas, a conciliar, a crear). Entre el análisis y la importación, otro extracto
    solapado puede haber creado alguna fila: esas son duplicadas. Una fila a conciliar cuyo gasto ya no existe, se crea.
    """
    duplicadas, conciliar, crear = [], [], []
    for fila in filas:
        if fila.huella in ya_importadas:
            fila.accion = Accion.DUPLICADA
            duplicadas.append(fila)
        elif fila.accion == Accion.CONCILIAR and fila.coincide_con_id is not None:
            conciliar.append(fila)
        else:
            fila.accion = Accion.CREAR
            crear.append(fila)
    return duplicadas, conciliar, crear
```

- **`clasificar`** recibe lo que ya hay (las huellas existentes y los gastos sin conciliar de esas fechas, como `Candidato`) y decide fila a fila: `DUPLICADA`, `CONCILIAR` (con qué gasto) o `CREAR`. Los datos los pide el *use case* a finanzas; la decisión es de aquí.
- **`_emparejar` retira el candidato elegido**: un gasto apuntado a mano no se concilia con dos filas.
- **`repartir`** es la segunda pasada, al importar cada lote: entre el análisis y la importación, otro extracto solapado puede haber creado alguna fila.

La importación y sus filas (el área de preparación, *staging*):

```python
# importaciones/domain/bo/importacion.py — una importación de un extracto y sus reglas (módulos 75 y 88)
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import ClassVar

from core.domain.bo.i_auditable import IAuditable
from importaciones.domain.bo.fila import Fila
from importaciones.domain.enums.estado_importacion import E, EstadoImportacion
from importaciones.domain.enums.formato import Formato
from importaciones.domain.exceptions.estado_no_permitido_exception import EstadoNoPermitidoException
from importaciones.domain.services.resumen import resumen


@dataclass(eq=False)
class Importacion(IAuditable):
    tipo: ClassVar[str] = "importaciones.importacion"  # para la auditoría

    hogar_id: int
    cuenta_id: int
    nombre_original: str
    formato: Formato
    huella_archivo: str
    subido_por_id: int | None = None
    archivo: str = ""
    estado: EstadoImportacion = E.PENDIENTE
    total_filas: int = 0
    procesadas: int = 0
    creados: int = 0
    conciliados: int = 0
    duplicados: int = 0
    avisos: list = field(default_factory=list)
    resumen: dict = field(default_factory=dict)
    error: str = ""
    terminado_en: datetime | None = None
    id: int | None = None

    def __post_init__(self):
        self.estado, self.formato = EstadoImportacion(self.estado), Formato(self.formato)

    def _exigir(self, *estados: EstadoImportacion) -> None:
        if self.estado not in estados:
            raise EstadoNoPermitidoException()

    def analizada(self, filas: list[Fila], avisos: list[dict]) -> None:
        self._exigir(E.ANALIZANDO)
        self.total_filas, self.avisos, self.resumen = len(filas), avisos, resumen(filas)
        self.duplicados = self.resumen["duplicadas"]
        self.estado = E.VISTA_PREVIA

    def confirmar(self) -> None:
        self._exigir(E.VISTA_PREVIA)
        self.estado, self.procesadas = E.IMPORTANDO, 0

    def completar(self, ahora: datetime) -> None:
        self._exigir(E.IMPORTANDO)
        self.estado, self.terminado_en = E.COMPLETADA, ahora

    def deshacer(self) -> None:
        """También vale para una con error a medias (algunos lotes terminaron y otros no)."""
        self._exigir(E.COMPLETADA, E.ERROR)
        self.estado = E.DESHECHA

    @property
    def progreso(self) -> int:
        if self.estado == E.COMPLETADA:
            return 100
        a_importar = self.resumen.get("a_importar", 0)
        return min(100, self.procesadas * 100 // a_importar) if a_importar else 0

    def instantanea(self) -> "Importacion":
        return replace(self, avisos=list(self.avisos), resumen=dict(self.resumen))

    def datos_auditables(self) -> dict:
        return {
            "estado": str(self.estado),
            "creados": self.creados,
            "conciliados": self.conciliados,
            "duplicados": self.duplicados,
            "error": self.error,
        }

    def __str__(self) -> str:
        return f"{self.nombre_original} ({self.estado})"
```

```python
# importaciones/domain/bo/fila.py — una fila del extracto en el área de preparación (módulos 75 y 88)
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from importaciones.domain.enums.accion import Accion


@dataclass
class Fila:
    """Una fila del extracto en el área de preparación (staging): lo leído, antes de crear nada."""

    numero: int
    fecha: date
    concepto: str
    importe: Decimal
    huella: str
    accion: Accion
    coincide_con_id: int | None = None  # el gasto que ya estaba y con el que se concilia
    movimiento_id: int | None = None  # el movimiento que acaba representando la fila (creado o conciliado)
    id: int | None = None
```

Lo que importaciones necesita de finanzas: **leer** (cuenta del hogar, huellas existentes, candidatos) y **pedir cambios** (apuntar, conciliar, eliminar, desconciliar). Ninguno habla de modelos:

```python
# importaciones/application/ports/i_movimientos.py — lo que las importaciones necesitan de finanzas (módulo 88)
from abc import ABC, abstractmethod
from datetime import date

from core.domain.vo.actor import Actor
from importaciones.domain.bo.fila import Fila
from importaciones.domain.vo.candidato import Candidato


class IMovimientos(ABC):
    """Lo que las importaciones necesitan de finanzas, en SUS palabras: leer lo que ya hay y pedirle los cambios. El
    adapter (infrastructure/finanzas/) lo traduce a los query services y los use cases de finanzas."""

    @abstractmethod
    def cuenta_del_hogar(self, hogar_id: int, cuenta_id: int) -> bool: ...

    @abstractmethod
    def huellas_existentes(self, cuenta_id: int, huellas: list[str]) -> set[str]: ...

    @abstractmethod
    def candidatos(self, cuenta_id: int, desde: date, hasta: date) -> list[Candidato]:
        """Los gastos de la cuenta en esas fechas que aún no tienen fila del banco."""

    @abstractmethod
    def apuntar(self, *, hogar_id: int, actor: Actor, cuenta_id: int, filas: list[Fila]) -> list[int]:
        """Un movimiento por fila (con su huella), en el orden de las filas. Devuelve sus ids."""

    @abstractmethod
    def conciliar(self, *, hogar_id: int, actor: Actor, huellas: dict[int, str]) -> set[int]:
        """Vincula gastos con filas del banco. Devuelve los conciliados (no los que ya tenían otra fila)."""

    @abstractmethod
    def eliminar(self, *, hogar_id: int, actor: Actor, ids: list[int]) -> None: ...

    @abstractmethod
    def desconciliar(self, *, hogar_id: int, actor: Actor, ids: list[int]) -> None: ...
```

### 8.2 Los *use cases*

Quién mueve cada estado de una importación y qué evento publica:

| *Use case* | Quién lo llama | Evento → qué hace el publicador (en `on_commit`, §8.3) |
|---|---|---|
| `SubirExtractoUseCase` | `POST …/importaciones/` | `ExtractoSubidoEvent` → encola el análisis |
| `AnalizarExtractoUseCase` | la *task* `analizar_importacion` | `ImportacionAnalizadaEvent` → *signal* `importacion_analizada` |
| `ConfirmarImportacionUseCase` | `POST …/confirmar/` | `ImportacionConfirmadaEvent` → lanza el *chord* de lotes |
| `ImportarLoteUseCase` | la *task* `importar_lote` (un lote del *chord*) | `LoteImportadoEvent` → *signal* `importacion_progreso` |
| `FinalizarImportacionUseCase` | el cierre del *chord* | `ImportacionTerminadaEvent` → métricas y *signal* `importacion_terminada` |
| `FallarImportacionUseCase` | el `on_error` del *chord* y el análisis que falla | `ImportacionTerminadaEvent` |
| `DeshacerImportacionUseCase` | `POST …/deshacer/` y el *backoffice* | ninguno |
| `RescatarImportacionesAtascadasUseCase`, `DetenerImportacionUseCase` | Beat; el *backoffice* | `ExtractoSubidoEvent` o `ImportacionConfirmadaEvent` (relanzar); `ImportacionTerminadaEvent` (a `error`) |

```python
# importaciones/application/analizar_extracto_use_case/analizar_extracto_use_case.py (módulos 75 y 88)
from datetime import timedelta

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from importaciones.application.analizar_extracto_use_case.dtos.analizar_extracto_input_dto import (
    AnalizarExtractoInputDTO,
)
from importaciones.application.analizar_extracto_use_case.i_analizar_extracto_use_case import IAnalizarExtractoUseCase
from importaciones.application.fallar_importacion_use_case.dtos.fallar_importacion_input_dto import (
    FallarImportacionInputDTO,
)
from importaciones.application.fallar_importacion_use_case.i_fallar_importacion_use_case import (
    IFallarImportacionUseCase,
)
from importaciones.application.ports.i_lector_de_extractos import ILectorDeExtractos
from importaciones.application.ports.i_movimientos import IMovimientos
from importaciones.application.shared.dtos.importacion_output_dto import ImportacionOutputDTO
from importaciones.domain.enums.estado_importacion import E
from importaciones.domain.events.importacion_analizada_event import ImportacionAnalizadaEvent
from importaciones.domain.exceptions.extracto_no_valido_exception import ExtractoNoValidoException
from importaciones.domain.repositories.i_importacion_command_repository import IImportacionCommandRepository
from importaciones.domain.services.deduplicacion import clasificar, huellas
from importaciones.domain.services.saldos import comprobar_saldos


class AnalizarExtractoUseCase(IAnalizarExtractoUseCase):
    """Leer y clasificar cada fila, sin crear ningún movimiento. Lo pide una tarea. Si el archivo no se puede leer, la
    importación acaba en error (con IFallarImportacionUseCase: un use case puede usar otro, si se lo da el
    contenedor)."""

    def __init__(
        self,
        *,
        importaciones: IImportacionCommandRepository,
        lector: ILectorDeExtractos,
        movimientos: IMovimientos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        fallar: IFallarImportacionUseCase,
        margen: timedelta,
    ):
        self.importaciones, self.lector, self.movimientos = importaciones, lector, movimientos
        self.eventos, self.uow, self.fallar, self.margen = eventos, uow, fallar, margen

    def _fallar(self, importacion_id: int, mensaje: str) -> None:
        self.fallar.ejecutar(FallarImportacionInputDTO(importacion_id, mensaje))

    def ejecutar(self, entrada: AnalizarExtractoInputDTO) -> ImportacionOutputDTO | None:
        importacion_id = entrada.importacion_id
        if not self.importaciones.reclamar(importacion_id, de=E.PENDIENTE, a=E.ANALIZANDO):
            return None  # entrega duplicada: otro worker ya lo está analizando
        importacion = self.importaciones.por_id(importacion_id)
        try:
            lectura = self.lector.leer(self.importaciones.leer_archivo(importacion), importacion.formato)
        except ExtractoNoValidoException as e:
            self._fallar(importacion_id, str(e.mensaje))
            return None
        if not lectura.filas:
            self._fallar(importacion_id, "No se ha encontrado ningún movimiento en el archivo.")
            return None
        comprobar_saldos(lectura)

        cuenta = importacion.cuenta_id
        de_las_filas = huellas(cuenta, lectura.filas)
        fechas = [f.fecha for f in lectura.filas]
        filas = clasificar(
            lectura.filas,
            de_las_filas,
            existentes=self.movimientos.huellas_existentes(cuenta, de_las_filas),
            candidatos=self.movimientos.candidatos(cuenta, min(fechas) - self.margen, max(fechas) + self.margen),
            margen=self.margen,
        )
        with self.uow:
            self.importaciones.crear_filas(importacion_id, filas)
            importacion.analizada(filas, lectura.avisos)
            self.importaciones.guardar(importacion)
            self.eventos.publicar(ImportacionAnalizadaEvent(importacion_id))
        return ImportacionOutputDTO.desde_bo(importacion)
```

```python
# importaciones/application/importar_lote_use_case/importar_lote_use_case.py (módulos 75 y 88)
from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.vo.actor import Actor
from importaciones.application.importar_lote_use_case.dtos.importar_lote_input_dto import ImportarLoteInputDTO
from importaciones.application.importar_lote_use_case.i_importar_lote_use_case import IImportarLoteUseCase
from importaciones.application.ports.i_movimientos import IMovimientos
from importaciones.domain.enums.accion import Accion
from importaciones.domain.enums.estado_importacion import E
from importaciones.domain.events.lote_importado_event import LoteImportadoEvent
from importaciones.domain.repositories.i_importacion_command_repository import IImportacionCommandRepository
from importaciones.domain.services.deduplicacion import repartir


class ImportarLoteUseCase(IImportarLoteUseCase):
    """Un lote de filas (lo pide una tarea del chord; varios lotes corren a la vez en distintos workers)."""

    def __init__(
        self,
        *,
        importaciones: IImportacionCommandRepository,
        movimientos: IMovimientos,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
    ):
        self.importaciones, self.movimientos, self.eventos, self.uow = importaciones, movimientos, eventos, uow

    def ejecutar(self, entrada: ImportarLoteInputDTO) -> dict:
        importacion_id, fila_ids = entrada.importacion_id, entrada.fila_ids
        with self.uow:
            self.importaciones.retener(importacion_id)  # deshacer espera a este lote (módulo 75)
            importacion = self.importaciones.por_id(importacion_id)  # el estado, ya retenida
            if importacion.estado != E.IMPORTANDO:
                return {"omitido": True}
            filas = self.importaciones.filas_pendientes(importacion_id, fila_ids)
            ya = self.movimientos.huellas_existentes(importacion.cuenta_id, [f.huella for f in filas])
            duplicadas, a_conciliar, a_crear = repartir(filas, ya)
            # los movimientos, a nombre de quien subió el extracto; el proceso ya se autorizó al confirmar
            comun = {"hogar_id": importacion.hogar_id, "actor": Actor.sistema(en_nombre_de=importacion.subido_por_id)}

            conciliadas = self.movimientos.conciliar(
                **comun, huellas={f.coincide_con_id: f.huella for f in a_conciliar}
            )
            for fila in a_conciliar:
                if fila.coincide_con_id in conciliadas:  # el gasto apuntado a mano "absorbe" la fila del banco
                    fila.movimiento_id = fila.coincide_con_id
                else:  # ya tenía otra fila del banco, o ya no existe: la fila se importa como un movimiento nuevo
                    fila.accion = Accion.CREAR
                    a_crear.append(fila)
            a_crear.sort(key=lambda f: f.numero)
            ids = self.movimientos.apuntar(**comun, cuenta_id=importacion.cuenta_id, filas=a_crear)
            for fila, movimiento_id in zip(a_crear, ids, strict=True):
                fila.movimiento_id = movimiento_id

            self.importaciones.guardar_filas(filas)
            hechos = {"creados": len(a_crear), "conciliados": len(filas) - len(a_crear) - len(duplicadas)}
            # las filas de esta ejecución, no las pedidas: una entrega duplicada del lote no las cuenta otra vez
            self.importaciones.sumar(importacion_id, procesadas=len(filas), duplicados=len(duplicadas), **hechos)
            self.eventos.publicar(LoteImportadoEvent(importacion_id))
        return hechos | {"duplicados": len(duplicadas)}
```

```python
# importaciones/application/deshacer_importacion_use_case/deshacer_importacion_use_case.py (módulos 75 y 88)
from core.application.ports.i_auditoria import IAuditoria
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from core.domain.enums.accion import Accion as AccionAuditoria
from core.domain.enums.rol import Rol
from importaciones.application.deshacer_importacion_use_case.dtos.deshacer_importacion_input_dto import (
    DeshacerImportacionInputDTO,
)
from importaciones.application.deshacer_importacion_use_case.i_deshacer_importacion_use_case import (
    IDeshacerImportacionUseCase,
)
from importaciones.application.ports.i_movimientos import IMovimientos
from importaciones.application.shared.dtos.importacion_output_dto import ImportacionOutputDTO
from importaciones.domain.enums.accion import Accion
from importaciones.domain.repositories.i_importacion_command_repository import IImportacionCommandRepository


class DeshacerImportacionUseCase(IDeshacerImportacionUseCase):
    """Borra lo que creó la importación y devuelve los gastos conciliados a como estaban.

    Los movimientos los borra finanzas (con su auditoría y sus tombstones) y la importación se audita, la deshaga
    un admin del hogar o el personal de soporte: los dos llaman a este use case.
    """

    rol_minimo = Rol.ADMIN

    def __init__(
        self,
        *,
        importaciones: IImportacionCommandRepository,
        movimientos: IMovimientos,
        auditoria: IAuditoria,
        uow: IUnidadDeTrabajo,
    ):
        self.importaciones, self.movimientos, self.auditoria, self.uow = importaciones, movimientos, auditoria, uow

    def ejecutar(self, entrada: DeshacerImportacionInputDTO) -> ImportacionOutputDTO:
        entrada.actor.exigir(self.rol_minimo)
        with self.uow:
            importacion = self.importaciones.obtener(entrada.hogar_id, entrada.importacion_id, bloquear=True)
            antes = importacion.instantanea()
            importacion.deshacer()
            comun = {"hogar_id": entrada.hogar_id, "actor": entrada.actor}
            self.movimientos.eliminar(**comun, ids=self.importaciones.movimientos(importacion.id, Accion.CREAR))
            self.movimientos.desconciliar(**comun, ids=self.importaciones.movimientos(importacion.id, Accion.CONCILIAR))
            self.importaciones.guardar(importacion)
            self.auditoria.registrar(AccionAuditoria.MODIFICAR, importacion, entrada.actor.usuario_id, antes=antes)
        return ImportacionOutputDTO.desde_bo(importacion)
```

- **`AnalizarExtractoUseCase` lee fuera de la transacción** (un PDF puede tardar) y reclama con un `UPDATE` condicional (`pendiente → analizando`): una entrega duplicada de la *task* no hace nada. Al revés que en tickets, `analizando` no se puede reclamar otra vez: si el *worker* muere a mitad, la importación se queda en `analizando` hasta que `RescatarImportacionesAtascadasUseCase` (la tarea periódica del módulo 75) la devuelve a `pendiente`. Si el archivo no se puede leer, usa **otro *use case***, `IFallarImportacionUseCase`, que le da el contenedor.
- **`ImportarLoteUseCase` concilia primero y crea después**: si un gasto ya tenía otra fila del banco (otro extracto solapado), `ConciliarMovimientosUseCase` no lo toca y la fila pasa a crearse. Los contadores se suman con `UPDATE … SET x = x + n` (varios lotes a la vez). Antes de leer el estado, el lote **retiene** la importación con `retener()` (en el ORM, `SELECT … FOR KEY SHARE`, como `importar_lote` en el módulo 75): `deshacer`, que la lee con `bloquear=True`, espera a que el lote haga *commit* y borra también lo suyo, y los lotes no se esperan entre sí. `procesadas` suma `len(filas)`, las que este lote ha procesado: una entrega duplicada no suma nada.
- **`DeshacerImportacionUseCase` audita la importación**; los movimientos los borra finanzas, que audita cada uno y publica sus *tombstones*. Las dos `Accion` (la de la auditoría y la de una fila) conviven con un alias en el `import`.
- **`FallarImportacionUseCase`** es el `on_error` del *chord* y el fallo del análisis: un `UPDATE` condicional (solo si aún podía fallar).

Lo que se queda atascado, como en tickets (§7.2) y en el módulo 75 (§6.1 de aquel):

```python
# importaciones/application/rescatar_importaciones_atascadas_use_case/rescatar_importaciones_atascadas_use_case.py (módulos 75 y 88)
from datetime import timedelta

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo
from importaciones.application.rescatar_importaciones_atascadas_use_case.dtos.rescatar_importaciones_atascadas_input_dto import (  # noqa: E501
    RescatarImportacionesAtascadasInputDTO,
)
from importaciones.application.rescatar_importaciones_atascadas_use_case.i_rescatar_importaciones_atascadas_use_case import (  # noqa: E501
    IRescatarImportacionesAtascadasUseCase,
)
from importaciones.domain.enums.estado_importacion import EstadoImportacion as E
from importaciones.domain.events.extracto_subido_event import ExtractoSubidoEvent
from importaciones.domain.events.importacion_confirmada_event import ImportacionConfirmadaEvent
from importaciones.domain.events.importacion_terminada_event import ImportacionTerminadaEvent
from importaciones.domain.repositories.i_importacion_command_repository import IImportacionCommandRepository

QUIETO = timedelta(hours=1)
MAXIMO = timedelta(hours=6)  # desde que se subió: más que eso, a error (deshacer y repetir)
MENSAJE = "La importación se interrumpió. Puedes deshacer y repetir."


class RescatarImportacionesAtascadasUseCase(IRescatarImportacionesAtascadasUseCase):
    """Las importaciones en pendiente, analizando o importando que nadie procesa. Tres caminos llevan ahí: el broker no
    responde al encolar (los eventos salen en on_commit, después del commit); el worker muere analizando (la segunda
    entrega encontraba "analizando" y no hacía nada: el reclamo anulaba el acks_late), o se pierde el cierre del chord.
    Volver a lanzar es seguro: analizar crea las filas en la misma transacción que cambia el estado, e importar_lote
    solo toca filas sin movimiento. Lo pide beat, sin persona: no exige rol."""

    def __init__(
        self,
        *,
        importaciones: IImportacionCommandRepository,
        eventos: IPublicadorEventos,
        uow: IUnidadDeTrabajo,
        reloj: IReloj,
    ):
        self.importaciones, self.eventos, self.uow, self.reloj = importaciones, eventos, uow, reloj

    def ejecutar(self, entrada: RescatarImportacionesAtascadasInputDTO) -> int:
        ahora = self.reloj.ahora()
        with self.uow:
            atascadas = self.importaciones.atascadas(ahora - QUIETO)
            for importacion_id, estado, subida in atascadas:
                if subida < ahora - MAXIMO:
                    if formato := self.importaciones.fallar(importacion_id, MENSAJE, ahora):
                        self.eventos.publicar(ImportacionTerminadaEvent(importacion_id, str(formato), completada=False))
                    continue
                self.importaciones.tocar(importacion_id, ahora)  # que el siguiente barrido espere a esta entrega
                if estado == E.IMPORTANDO:
                    filas = tuple(self.importaciones.filas_sin_importar(importacion_id))  # solo lo que falta
                    self.eventos.publicar(ImportacionConfirmadaEvent(importacion_id, filas))
                else:
                    self.importaciones.reclamar(
                        importacion_id, de=E.ANALIZANDO, a=E.PENDIENTE
                    )  # para que analizar pueda
                    self.eventos.publicar(ExtractoSubidoEvent(importacion_id))
        return len(atascadas)
```

- **`RescatarImportacionesAtascadasUseCase` relanza desde donde se quedó** lo que lleva una hora quieto: `ExtractoSubidoEvent` para analizar otra vez (antes devuelve `analizando` a `pendiente`, para que `analizar` pueda reclamarla) o `ImportacionConfirmadaEvent` con `filas_sin_importar()`, las que aún no tienen movimiento. Con más de seis horas desde la subida, a `error`. El repositorio aprende `atascadas(antes_de)`, `tocar(id, ahora)` y `filas_sin_importar(id)` (§8.3). Lo lanza Beat con su *task* (§8.3), en la entrada `rescatar-importaciones-atascadas` del módulo 75.
- **`DetenerImportacionUseCase`** es lo que pide soporte para no esperar a las seis horas: pasa a `error` una importación parada, `fallar(…, quieta_desde=ahora - PARADA)`, el mismo `UPDATE` condicional con una condición más (`actualizado` anterior a esa fecha: una que avanza no se corta). `PARADA = timedelta(minutes=30)` vive junto a `PUEDEN_FALLAR` en `domain/enums/estado_importacion.py`. Publica `ImportacionTerminadaEvent` y audita; desde `error`, soporte o el usuario pueden deshacerla. El *backoffice* la expone como `POST …/importaciones/{id}/detener/` y lista las paradas con `?parada=true` (`solo_paradas` en el *query service*).

### 8.3 Los *adapters*

Los lectores de CSV y PDF no cambian de lógica: devuelven `Lectura` y `FilaLeida` del dominio, y `comprobar_saldos` está en el dominio.

```diff
--- backend/importaciones/lectores.py   (módulo 87)
+++ backend/importaciones/infrastructure/lectores/lector_de_archivos.py   (módulo 88)
@@ -1,8 +1,9 @@
-"""Lectura de extractos bancarios: CSV (cualquier banco) y PDF (formato de líneas habitual).
-
-Cada banco exporta a su manera: separador `;` o `,`, codificación UTF-8 o Windows-1252, líneas de
-cabecera antes de la tabla, importe en una columna o en dos (cargo/abono), "1.234,56" o "1,234.56"…
-Aquí se detecta todo eso y se devuelve siempre lo mismo: una lista de `FilaLeida`.
-"""
+# importaciones/infrastructure/lectores/lector_de_archivos.py — ILectorDeExtractos: CSV (cualquier banco) y PDF
+# (formato de líneas habitual) (módulos 75 y 88)
+#
+# Cada banco exporta a su manera: separador `;` o `,`, codificación UTF-8 o Windows-1252, líneas de
+# cabecera antes de la tabla, importe en una columna o en dos (cargo/abono), "1.234,56" o "1,234.56"…
+# Aquí se detecta todo eso y se devuelve siempre lo mismo: una `Lectura` del dominio. LectorDeArchivos, al final,
+# es el adapter; un banco nuevo es otro lector, sin tocar el núcleo.
 
 import csv
@@ -10,5 +11,4 @@ import io
 import re
 import unicodedata
-from dataclasses import dataclass, field
 from datetime import date, datetime
 from decimal import Decimal, InvalidOperation
@@ -16,26 +16,8 @@ from decimal import Decimal, InvalidOperation
 import pypdfium2 as pdfium
 
-
-class ExtractoNoValido(Exception):
-    pass
-
-
-@dataclass
-class FilaLeida:
-    numero: int
-    fecha: date
-    concepto: str
-    importe: Decimal
-    saldo: Decimal | None = None
-
-
-@dataclass
-class Lectura:
-    filas: list[FilaLeida] = field(default_factory=list)
-    avisos: list[dict] = field(default_factory=list)
-
-    def aviso(self, linea: int, mensaje: str) -> None:
-        self.avisos.append({"linea": linea, "mensaje": mensaje})
-
+from importaciones.application.ports.i_lector_de_extractos import ILectorDeExtractos
+from importaciones.domain.exceptions.extracto_no_valido_exception import ExtractoNoValidoException
+from importaciones.domain.vo.fila_leida import FilaLeida
+from importaciones.domain.vo.lectura import Lectura
 
 # ── Valores ──
@@ -115,5 +97,5 @@ def _decodificar(contenido: bytes) -> str:
         except UnicodeDecodeError:
             continue
-    raise ExtractoNoValido("No se reconoce la codificación del archivo.")
+    raise ExtractoNoValidoException("No se reconoce la codificación del archivo.")
 
 
@@ -129,5 +111,5 @@ def _localizar_cabecera(texto: str) -> tuple[list[list[str]], int, dict[str, int
             if columnas := _columnas(fila):
                 return filas, i, columnas
-    raise ExtractoNoValido("No se encuentran las columnas de fecha, concepto e importe.")
+    raise ExtractoNoValidoException("No se encuentran las columnas de fecha, concepto e importe.")
 
 
@@ -175,5 +157,5 @@ def leer_pdf(contenido: bytes) -> Lectura:
         pdf = pdfium.PdfDocument(contenido)
     except pdfium.PdfiumError as e:
-        raise ExtractoNoValido("El PDF está dañado o protegido con contraseña.") from e
+        raise ExtractoNoValidoException("El PDF está dañado o protegido con contraseña.") from e
     try:
         texto = "\n".join(pagina.get_textpage().get_text_range() for pagina in pdf)
@@ -181,5 +163,5 @@ def leer_pdf(contenido: bytes) -> Lectura:
         pdf.close()
     if not texto.strip():
-        raise ExtractoNoValido("El PDF no tiene texto (¿es un escaneo?). Descarga el extracto en CSV.")
+        raise ExtractoNoValidoException("El PDF no tiene texto (¿es un escaneo?). Descarga el extracto en CSV.")
 
     # Un movimiento empieza por una fecha y termina con su importe; un concepto largo ocupa varias líneas
@@ -208,20 +190,12 @@ def leer_pdf(contenido: bytes) -> Lectura:
 
 
-def comprobar_saldos(lectura: Lectura) -> None:
-    """Si hay saldo, cada fila debe cuadrar con la anterior: detecta filas mal leídas o que faltan."""
-    anterior = None
-    for fila in lectura.filas:
-        if fila.saldo is None:
-            anterior = None
-            continue
-        if anterior is not None:
-            # el extracto puede venir en orden ascendente o descendente
-            if fila.saldo != anterior.saldo + fila.importe and anterior.saldo != fila.saldo + anterior.importe:
-                lectura.aviso(fila.numero, "El saldo no cuadra con la fila anterior: revisa que no falte ninguna.")
-        anterior = fila
+def leer(contenido: bytes, formato: str) -> Lectura:
+    # comprobar_saldos es una regla del extracto, no del formato: importaciones/domain/services/saldos.py
+    return leer_pdf(contenido) if formato == "pdf" else leer_csv(contenido)
 
 
-def leer(contenido: bytes, formato: str) -> Lectura:
-    lectura = leer_pdf(contenido) if formato == "pdf" else leer_csv(contenido)
-    comprobar_saldos(lectura)
-    return lectura
+class LectorDeArchivos(ILectorDeExtractos):
+    """Elige el lector por el formato que detectó la subida."""
+
+    def leer(self, contenido: bytes, formato) -> Lectura:
+        return leer(contenido, str(formato))
```

El *adapter* hacia finanzas: leer con sus *query services*, escribir con sus *use cases*:

```python
# importaciones/infrastructure/finanzas/movimientos_en_finanzas.py — IMovimientos con finanzas (módulo 88)
#
# Leer, con los query services de finanzas (el lado de lectura se puede compartir); escribir, SOLO con sus use cases,
# pedidos a su contenedor. Es la única pieza de importaciones que conoce finanzas por dentro (anti-corruption layer).
from finanzas.application.apuntar_movimientos_use_case.dtos.apuntar_movimientos_input_dto import (
    ApuntarMovimientosInputDTO,
)
from finanzas.application.apuntar_movimientos_use_case.dtos.movimiento_apuntado_input_dto import (
    MovimientoApuntadoInputDTO,
)
from finanzas.application.conciliar_movimientos_use_case.dtos.conciliar_movimientos_input_dto import (
    ConciliarMovimientosInputDTO,
)
from finanzas.application.desconciliar_movimientos_use_case.dtos.desconciliar_movimientos_input_dto import (
    DesconciliarMovimientosInputDTO,
)
from finanzas.application.eliminar_movimientos_use_case.dtos.eliminar_movimientos_input_dto import (
    EliminarMovimientosInputDTO,
)
from finanzas.domain.enums.origen import Origen
from finanzas.infrastructure import container as finanzas
from finanzas.infrastructure.database.repositories.cuenta_query_service_orm import CuentaQueryServiceORM
from finanzas.infrastructure.database.repositories.movimiento_query_service_orm import MovimientoQueryServiceORM
from importaciones.application.ports.i_movimientos import IMovimientos
from importaciones.domain.vo.candidato import Candidato


class MovimientosEnFinanzas(IMovimientos):
    def cuenta_del_hogar(self, hogar_id, cuenta_id):
        return CuentaQueryServiceORM().existe(hogar_id, cuenta_id)

    def huellas_existentes(self, cuenta_id, huellas):
        return MovimientoQueryServiceORM().huellas_existentes(cuenta_id, huellas)

    def candidatos(self, cuenta_id, desde, hasta):
        sin_conciliar = MovimientoQueryServiceORM().sin_conciliar(cuenta_id, desde, hasta)
        return [Candidato(m.id, m.fecha, m.importe) for m in sin_conciliar]

    def apuntar(self, *, hogar_id, actor, cuenta_id, filas):
        apuntados = tuple(MovimientoApuntadoInputDTO(f.fecha, f.importe, f.concepto, huella=f.huella) for f in filas)
        if not apuntados:
            return []
        entrada = ApuntarMovimientosInputDTO(hogar_id, actor, cuenta_id, Origen.EXTRACTO, apuntados)
        return finanzas.apuntar_movimientos().ejecutar(entrada)

    def conciliar(self, *, hogar_id, actor, huellas):
        if not huellas:
            return set()
        return set(finanzas.conciliar_movimientos().ejecutar(ConciliarMovimientosInputDTO(hogar_id, actor, huellas)))

    def eliminar(self, *, hogar_id, actor, ids):
        finanzas.eliminar_movimientos().ejecutar(EliminarMovimientosInputDTO(hogar_id, actor, tuple(ids)))

    def desconciliar(self, *, hogar_id, actor, ids):
        finanzas.desconciliar_movimientos().ejecutar(DesconciliarMovimientosInputDTO(hogar_id, actor, tuple(ids)))
```

El publicador tiene ahora todo lo que en `services.py` estaba repartido: encolar el análisis, lanzar el *chord*, avisar del progreso y las métricas del módulo 84:

```python
# importaciones/infrastructure/messaging/publicador_eventos_django.py — IPublicadorEventos de las importaciones (módulos 75, 84 y 88)
#
# Los use cases publican hechos y aquí se decide qué significan: la tarea que se encola, el chord de los lotes, el
# aviso a las notificaciones, las métricas. Todo on_commit.
from celery import chord, current_app
from django.conf import settings
from django.db import transaction
from opentelemetry import metrics

from core.application.ports.i_publicador_eventos import IPublicadorEventos
from importaciones.domain.enums.estado_importacion import EstadoImportacion
from importaciones.domain.enums.formato import Formato
from importaciones.domain.events.extracto_subido_event import ExtractoSubidoEvent
from importaciones.domain.events.importacion_analizada_event import ImportacionAnalizadaEvent
from importaciones.domain.events.importacion_confirmada_event import ImportacionConfirmadaEvent
from importaciones.domain.events.importacion_terminada_event import ImportacionTerminadaEvent
from importaciones.domain.events.lote_importado_event import LoteImportadoEvent
from importaciones.infrastructure.database.models.importacion_model import Importacion as ImportacionModel
from importaciones.infrastructure.signals import importaciones_signals as signals

# Las tareas, por su nombre (el de name=): el publicador no importa tasks/, que está por encima en las capas
ANALIZAR, LOTE = "importaciones.tasks.analizar_importacion", "importaciones.tasks.importar_lote"
FINALIZAR, FALLIDA = "importaciones.tasks.finalizar_importacion", "importaciones.tasks.importacion_fallida"

# Módulo 84, ejercicio 1: métricas de negocio de las importaciones. En Prometheus:
#   gastos_importaciones_total{formato="csv",estado="completada"}  y  gastos_importaciones_movimientos_total
_medidor = metrics.get_meter("gastos.importaciones")
importaciones = _medidor.create_counter(
    "gastos.importaciones", unit="{importacion}", description="Importaciones terminadas, por formato y estado"
)
movimientos_creados = _medidor.create_counter(
    "gastos.importaciones.movimientos", unit="{movimiento}", description="Movimientos nuevos creados al importar"
)
# Todas las series, a 0 desde el arranque: increase() de Prometheus no puede contar el salto "no existía → 1",
# y sin esto la PRIMERA importación de cada proceso no aparecería en el panel (marcaría 0)
for _formato in Formato:
    movimientos_creados.add(0, {"formato": _formato})
    for _estado in (EstadoImportacion.COMPLETADA, EstadoImportacion.ERROR):
        importaciones.add(0, {"formato": _formato, "estado": _estado})


def _tarea(nombre: str):
    return current_app.tasks[nombre]


def _avisar(senal, importacion_id: int) -> None:
    senal.send_robust(
        sender=ImportacionModel,
        importacion=ImportacionModel.objects.select_related("hogar", "subido_por").get(pk=importacion_id),
    )


def _lanzar(importacion_id: int, filas: tuple[int, ...]) -> None:
    """Chord (módulo 26): los lotes en paralelo en todos los workers y, cuando terminan TODOS, el cierre."""
    tam = settings.IMPORTACION_TAMANO_LOTE
    lotes = [list(filas[i : i + tam]) for i in range(0, len(filas), tam)]
    if not lotes:
        _tarea(FINALIZAR).delay(importacion_id)
        return
    cierre = _tarea(FINALIZAR).si(importacion_id).on_error(_tarea(FALLIDA).si(importacion_id))
    chord(_tarea(LOTE).si(importacion_id, lote) for lote in lotes)(cierre)


def _terminada(e: ImportacionTerminadaEvent) -> None:
    estado = EstadoImportacion.COMPLETADA if e.completada else EstadoImportacion.ERROR
    importaciones.add(1, {"formato": e.formato, "estado": estado})
    if e.completada:
        movimientos_creados.add(e.creados, {"formato": e.formato})
    _avisar(signals.importacion_terminada, e.importacion_id)


class PublicadorEventosDjango(IPublicadorEventos):
    def publicar(self, *eventos: object) -> None:
        for evento in eventos:
            match evento:
                case ExtractoSubidoEvent(importacion_id=pk):
                    transaction.on_commit(lambda pk=pk: _tarea(ANALIZAR).delay(pk))
                case ImportacionAnalizadaEvent(importacion_id=pk):
                    transaction.on_commit(lambda pk=pk: _avisar(signals.importacion_analizada, pk))
                case ImportacionConfirmadaEvent(importacion_id=pk, filas=filas):
                    transaction.on_commit(lambda pk=pk, filas=filas: _lanzar(pk, filas))
                case LoteImportadoEvent(importacion_id=pk):
                    transaction.on_commit(lambda pk=pk: _avisar(signals.importacion_progreso, pk))
                case ImportacionTerminadaEvent():
                    transaction.on_commit(lambda e=evento: _terminada(e))
                case _:
                    raise TypeError(f"Evento sin traducción: {evento!r}")
```

Una *task* por archivo, con su `name=` de siempre; la base común (si una falla del todo, la importación acaba en error) en el suyo:

```python
# importaciones/infrastructure/tasks/tarea_importacion.py — la base de las tareas de una importación (módulos 75 y 88)
import logging

from celery import Task

from importaciones.application.fallar_importacion_use_case.dtos.fallar_importacion_input_dto import (
    FallarImportacionInputDTO,
)
from importaciones.infrastructure import container

logger = logging.getLogger(__name__)


class TareaImportacion(Task):
    """Si una tarea de la importación falla del todo, la importación acaba en error."""

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        logger.warning("Importación %s fallida en %s: %r", args[0], self.name, exc)
        entrada = FallarImportacionInputDTO(args[0], "Error inesperado al procesar el archivo.")
        container.fallar_importacion().ejecutar(entrada)
```

```python
# importaciones/infrastructure/tasks/importar_lote_task.py — adapter de entrada de Celery: un lote del chord (módulos 26, 75 y 88)
# name= explícito (módulo 87): los nombres de siempre. El chord los referencia por nombre (messaging/) y los
# mensajes que ya estén en RabbitMQ al desplegar los siguen encontrando.
from celery import shared_task
from django.db import IntegrityError, OperationalError

from importaciones.application.importar_lote_use_case.dtos.importar_lote_input_dto import ImportarLoteInputDTO
from importaciones.infrastructure import container
from importaciones.infrastructure.messaging.publicador_eventos_django import LOTE
from importaciones.infrastructure.tasks.tarea_importacion import TareaImportacion


@shared_task(
    name=LOTE,
    base=TareaImportacion,
    acks_late=True,
    # IntegrityError: un extracto solapado creó la misma huella a la vez → el reintento la verá como duplicada
    autoretry_for=(IntegrityError, OperationalError),
    retry_backoff=5,
    max_retries=3,
)
def importar_lote(importacion_id: int, ids: list[int]) -> dict:
    return container.importar_lote().ejecutar(ImportarLoteInputDTO(importacion_id, ids))
```

```python
# importaciones/infrastructure/tasks/rescatar_importaciones_atascadas_task.py — adapter de entrada de Celery Beat (módulos 75 y 88)
from celery import shared_task

from importaciones.application.rescatar_importaciones_atascadas_use_case.dtos.rescatar_importaciones_atascadas_input_dto import (  # noqa: E501
    RescatarImportacionesAtascadasInputDTO,
)
from importaciones.infrastructure import container

RESCATAR = "importaciones.tasks.rescatar_importaciones_atascadas"


@shared_task(name=RESCATAR, ignore_result=True)
def rescatar_importaciones_atascadas() -> int:
    return container.rescatar_importaciones_atascadas().ejecutar(RescatarImportacionesAtascadasInputDTO())
```

```python
# importaciones/infrastructure/container.py — composition root de las importaciones (módulo 88)
from datetime import timedelta

from django.conf import settings

from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.auditoria_django import AuditoriaDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango
from importaciones.application.analizar_extracto_use_case.analizar_extracto_use_case import AnalizarExtractoUseCase
from importaciones.application.analizar_extracto_use_case.i_analizar_extracto_use_case import IAnalizarExtractoUseCase
from importaciones.application.confirmar_importacion_use_case.confirmar_importacion_use_case import (
    ConfirmarImportacionUseCase,
)
from importaciones.application.confirmar_importacion_use_case.i_confirmar_importacion_use_case import (
    IConfirmarImportacionUseCase,
)
from importaciones.application.deshacer_importacion_use_case.deshacer_importacion_use_case import (
    DeshacerImportacionUseCase,
)
from importaciones.application.deshacer_importacion_use_case.i_deshacer_importacion_use_case import (
    IDeshacerImportacionUseCase,
)
from importaciones.application.detener_importacion_use_case.detener_importacion_use_case import (
    DetenerImportacionUseCase,
)
from importaciones.application.detener_importacion_use_case.i_detener_importacion_use_case import (
    IDetenerImportacionUseCase,
)
from importaciones.application.fallar_importacion_use_case.fallar_importacion_use_case import FallarImportacionUseCase
from importaciones.application.fallar_importacion_use_case.i_fallar_importacion_use_case import (
    IFallarImportacionUseCase,
)
from importaciones.application.finalizar_importacion_use_case.finalizar_importacion_use_case import (
    FinalizarImportacionUseCase,
)
from importaciones.application.finalizar_importacion_use_case.i_finalizar_importacion_use_case import (
    IFinalizarImportacionUseCase,
)
from importaciones.application.importar_lote_use_case.i_importar_lote_use_case import IImportarLoteUseCase
from importaciones.application.importar_lote_use_case.importar_lote_use_case import ImportarLoteUseCase
from importaciones.application.listar_filas_importacion_use_case.i_listar_filas_importacion_use_case import (
    IListarFilasImportacionUseCase,
)
from importaciones.application.listar_filas_importacion_use_case.listar_filas_importacion_use_case import (
    ListarFilasImportacionUseCase,
)
from importaciones.application.listar_importaciones_use_case.i_listar_importaciones_use_case import (
    IListarImportacionesUseCase,
)
from importaciones.application.listar_importaciones_use_case.listar_importaciones_use_case import (
    ListarImportacionesUseCase,
)
from importaciones.application.obtener_importacion_use_case.i_obtener_importacion_use_case import (
    IObtenerImportacionUseCase,
)
from importaciones.application.obtener_importacion_use_case.obtener_importacion_use_case import (
    ObtenerImportacionUseCase,
)
from importaciones.application.rescatar_importaciones_atascadas_use_case.i_rescatar_importaciones_atascadas_use_case import (  # noqa: E501
    IRescatarImportacionesAtascadasUseCase,
)
from importaciones.application.rescatar_importaciones_atascadas_use_case.rescatar_importaciones_atascadas_use_case import (  # noqa: E501
    RescatarImportacionesAtascadasUseCase,
)
from importaciones.application.subir_extracto_use_case.i_subir_extracto_use_case import ISubirExtractoUseCase
from importaciones.application.subir_extracto_use_case.subir_extracto_use_case import SubirExtractoUseCase
from importaciones.infrastructure.database.repositories.importacion_command_repository_orm import (
    ImportacionCommandRepositoryORM,
)
from importaciones.infrastructure.database.repositories.importacion_query_service_orm import ImportacionQueryServiceORM
from importaciones.infrastructure.finanzas.movimientos_en_finanzas import MovimientosEnFinanzas
from importaciones.infrastructure.lectores.lector_de_archivos import LectorDeArchivos
from importaciones.infrastructure.messaging.publicador_eventos_django import PublicadorEventosDjango


def _comun() -> dict:
    return {
        "importaciones": ImportacionCommandRepositoryORM(),
        "eventos": PublicadorEventosDjango(),
        "uow": UnidadDeTrabajoDjango(),
    }


def subir_extracto() -> ISubirExtractoUseCase:
    return SubirExtractoUseCase(movimientos=MovimientosEnFinanzas(), **_comun())


def rescatar_importaciones_atascadas() -> IRescatarImportacionesAtascadasUseCase:
    return RescatarImportacionesAtascadasUseCase(reloj=RelojDjango(), **_comun())


def detener_importacion() -> IDetenerImportacionUseCase:
    return DetenerImportacionUseCase(auditoria=AuditoriaDjango(), reloj=RelojDjango(), **_comun())


def fallar_importacion() -> IFallarImportacionUseCase:
    return FallarImportacionUseCase(reloj=RelojDjango(), **_comun())


def analizar_extracto() -> IAnalizarExtractoUseCase:
    return AnalizarExtractoUseCase(
        lector=LectorDeArchivos(),
        movimientos=MovimientosEnFinanzas(),
        fallar=fallar_importacion(),
        margen=timedelta(days=settings.IMPORTACION_DIAS_CONCILIACION),
        **_comun(),
    )


def confirmar_importacion() -> IConfirmarImportacionUseCase:
    return ConfirmarImportacionUseCase(**_comun())


def importar_lote() -> IImportarLoteUseCase:
    return ImportarLoteUseCase(movimientos=MovimientosEnFinanzas(), **_comun())


def finalizar_importacion() -> IFinalizarImportacionUseCase:
    return FinalizarImportacionUseCase(reloj=RelojDjango(), **_comun())


def deshacer_importacion() -> IDeshacerImportacionUseCase:
    return DeshacerImportacionUseCase(
        importaciones=ImportacionCommandRepositoryORM(),
        movimientos=MovimientosEnFinanzas(),
        auditoria=AuditoriaDjango(),
        uow=UnidadDeTrabajoDjango(),
    )


# ── Lectura ──
def listar_importaciones() -> IListarImportacionesUseCase:
    return ListarImportacionesUseCase(importaciones=ImportacionQueryServiceORM())


def obtener_importacion() -> IObtenerImportacionUseCase:
    return ObtenerImportacionUseCase(importaciones=ImportacionQueryServiceORM())


def listar_filas_importacion() -> IListarFilasImportacionUseCase:
    return ListarFilasImportacionUseCase(importaciones=ImportacionQueryServiceORM())
```

El repositorio, con las operaciones del área de preparación (las filas bloqueadas por lote, los contadores atómicos):

```python
# importaciones/infrastructure/database/repositories/importacion_command_repository_orm.py — IImportacionCommandRepository con el ORM (módulo 88)
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.utils import timezone

from core.infrastructure.database.guardado import nombre_constraint
from importaciones.domain.bo.importacion import Importacion
from importaciones.domain.enums.accion import Accion
from importaciones.domain.enums.estado_importacion import PUEDEN_FALLAR, EstadoImportacion
from importaciones.domain.enums.formato import Formato
from importaciones.domain.exceptions.extracto_repetido_exception import ExtractoRepetidoException
from importaciones.domain.exceptions.importacion_no_encontrada_exception import ImportacionNoEncontradaException
from importaciones.domain.repositories.i_importacion_command_repository import IImportacionCommandRepository
from importaciones.infrastructure.database.mappers.importacion_mapper import fila_a_bo, importacion_a_bo
from importaciones.infrastructure.database.models.fila_importacion_model import FilaImportacion as FilaImportacionModel
from importaciones.infrastructure.database.models.importacion_model import Importacion as ImportacionModel

CAMPOS = [
    "estado",
    "total_filas",
    "procesadas",
    "creados",
    "conciliados",
    "duplicados",
    "avisos",
    "resumen",
    "error",
    "terminado_en",
]


class ImportacionCommandRepositoryORM(IImportacionCommandRepository):
    def crear(self, importacion: Importacion, contenido) -> None:
        fila = ImportacionModel(
            hogar_id=importacion.hogar_id,
            cuenta_id=importacion.cuenta_id,
            subido_por_id=importacion.subido_por_id,
            archivo=contenido,
            nombre_original=importacion.nombre_original,
            formato=importacion.formato,
            huella_archivo=importacion.huella_archivo,
        )
        try:
            with transaction.atomic():
                fila.save(force_insert=True)
        except IntegrityError as e:
            if nombre_constraint(e) == "importacion_archivo_unico_activo":
                raise ExtractoRepetidoException() from e
            raise
        importacion.id, importacion.archivo = fila.pk, fila.archivo.name

    def _una(self, consulta, bloquear: bool) -> Importacion:
        if bloquear:
            consulta = consulta.select_for_update()
        fila = consulta.first()
        if fila is None:
            raise ImportacionNoEncontradaException()
        return importacion_a_bo(fila)

    def obtener(self, hogar_id, importacion_id, *, bloquear=False):
        return self._una(ImportacionModel.objects.filter(hogar_id=hogar_id, pk=importacion_id), bloquear)

    def por_id(self, importacion_id, *, bloquear=False):
        return self._una(ImportacionModel.objects.filter(pk=importacion_id), bloquear)

    def retener(self, importacion_id) -> None:
        # FOR KEY SHARE: choca con el FOR UPDATE de deshacer, pero no con el UPDATE de sumar() de otro lote (que
        # toma FOR NO KEY UPDATE): los lotes siguen corriendo a la vez
        with connection.cursor() as c:
            c.execute("SELECT 1 FROM importaciones_importacion WHERE id = %s FOR KEY SHARE", [importacion_id])

    def reclamar(self, importacion_id, de, a) -> bool:
        # actualizado a mano: update() no toca auto_now, y rescatar_atascadas mira esa fecha
        return bool(
            ImportacionModel.objects.filter(pk=importacion_id, estado=de).update(estado=a, actualizado=timezone.now())
        )

    def atascadas(self, antes_de):
        filas = ImportacionModel.objects.filter(estado__in=PUEDEN_FALLAR, actualizado__lt=antes_de)
        return [
            (pk, EstadoImportacion(estado), creado)
            for pk, estado, creado in filas.values_list("pk", "estado", "creado")
        ]

    def tocar(self, importacion_id, ahora):
        ImportacionModel.objects.filter(pk=importacion_id).update(actualizado=ahora)

    def filas_sin_importar(self, importacion_id):
        filas = FilaImportacionModel.objects.filter(importacion_id=importacion_id, movimiento__isnull=True)
        return list(filas.exclude(accion=Accion.DUPLICADA).order_by("pk").values_list("pk", flat=True))

    def fallar(self, importacion_id, mensaje, ahora, *, quieta_desde=None) -> Formato | None:
        filas = ImportacionModel.objects.filter(pk=importacion_id, estado__in=PUEDEN_FALLAR)
        if quieta_desde is not None:  # soporte (módulo 79): solo si nadie la toca desde entonces
            filas = filas.filter(actualizado__lt=quieta_desde)
        actualizadas = filas.update(estado="error", error=mensaje, terminado_en=ahora)
        if not actualizadas:
            return None
        return Formato(ImportacionModel.objects.filter(pk=importacion_id).values_list("formato", flat=True).get())

    def guardar(self, importacion: Importacion) -> None:
        # Mientras corren los lotes (que suman los contadores con sumar()), nadie llama a guardar(): el cierre del
        # chord llega cuando han terminado todos y lee la importación bloqueada, ya con sus sumas.
        ImportacionModel.objects.filter(pk=importacion.id).update(**{c: getattr(importacion, c) for c in CAMPOS})

    def leer_archivo(self, importacion: Importacion) -> bytes:
        with ImportacionModel.objects.get(pk=importacion.id).archivo.open("rb") as f:
            return f.read()

    # ── Las filas ──
    def crear_filas(self, importacion_id, filas):
        nuevas = FilaImportacionModel.objects.bulk_create(
            [
                FilaImportacionModel(
                    importacion_id=importacion_id,
                    numero=f.numero,
                    fecha=f.fecha,
                    concepto=f.concepto,
                    importe=f.importe,
                    huella=f.huella,
                    accion=f.accion,
                    coincide_con_id=f.coincide_con_id,
                )
                for f in filas
            ],
            batch_size=1000,
        )
        for fila, nueva in zip(filas, nuevas, strict=True):
            fila.id = nueva.pk

    def separar(self, importacion_id, fila_ids):
        FilaImportacionModel.objects.filter(
            importacion_id=importacion_id, pk__in=list(fila_ids), accion=Accion.CONCILIAR
        ).update(accion=Accion.CREAR, coincide_con=None)

    def filas_a_importar(self, importacion_id):
        return list(
            FilaImportacionModel.objects.filter(importacion_id=importacion_id)
            .exclude(accion=Accion.DUPLICADA)
            .values_list("pk", flat=True)
        )

    def filas_pendientes(self, importacion_id, fila_ids):
        filas = (
            FilaImportacionModel.objects.select_for_update()
            .filter(importacion_id=importacion_id, pk__in=list(fila_ids), movimiento__isnull=True)
            .exclude(accion=Accion.DUPLICADA)
            .order_by("numero")
        )
        return [fila_a_bo(f) for f in filas]

    def guardar_filas(self, filas):
        FilaImportacionModel.objects.bulk_update(
            [FilaImportacionModel(pk=f.id, accion=f.accion, movimiento_id=f.movimiento_id) for f in filas],
            ["accion", "movimiento"],
        )

    def sumar(self, importacion_id, *, procesadas, creados, conciliados, duplicados):
        ImportacionModel.objects.filter(pk=importacion_id).update(
            procesadas=F("procesadas") + procesadas,
            creados=F("creados") + creados,
            conciliados=F("conciliados") + conciliados,
            duplicados=F("duplicados") + duplicados,
            actualizado=timezone.now(),  # este lote está vivo: la importación no está atascada
        )

    def movimientos(self, importacion_id, accion):
        return list(
            FilaImportacionModel.objects.filter(
                importacion_id=importacion_id, accion=accion, movimiento__isnull=False
            ).values_list("movimiento_id", flat=True)
        )
```

- **`reclamar` y `sumar` ponen `actualizado` a mano** (`update()` no dispara `auto_now`): una importación larga cuyos lotes avanzan no parece parada, ni para el barrido ni para `DetenerImportacionUseCase`.
- **`atascadas`, `tocar` y `filas_sin_importar`** son los del rescate (§8.2); `fallar(…, quieta_desde=…)`, el de soporte.

### 8.4 La API

```python
# importaciones/infrastructure/api/v1/views/importacion_viewset.py — adapter de entrada HTTP (módulos 75 y 88)
#
# Escribir: serializer → InputDTO → use case de comando. Leer (listado, detalle, filas, la response de cada acción):
# use case de consulta → OutputDTO → presenter → el mismo serializer de siempre.
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from core.infrastructure.api.views import consultas
from hogares.infrastructure.api.base.del_hogar_viewset import DelHogarViewSet
from importaciones.application.confirmar_importacion_use_case.confirmar_importacion_use_case import (
    ConfirmarImportacionUseCase,
)
from importaciones.application.confirmar_importacion_use_case.dtos.confirmar_importacion_input_dto import (
    ConfirmarImportacionInputDTO,
)
from importaciones.application.deshacer_importacion_use_case.deshacer_importacion_use_case import (
    DeshacerImportacionUseCase,
)
from importaciones.application.deshacer_importacion_use_case.dtos.deshacer_importacion_input_dto import (
    DeshacerImportacionInputDTO,
)
from importaciones.application.listar_filas_importacion_use_case.dtos.listar_filas_importacion_input_dto import (
    ListarFilasImportacionInputDTO,
)
from importaciones.application.listar_importaciones_use_case.dtos.listar_importaciones_input_dto import (
    ListarImportacionesInputDTO,
)
from importaciones.application.obtener_importacion_use_case.dtos.obtener_importacion_input_dto import (
    ObtenerImportacionInputDTO,
)
from importaciones.application.subir_extracto_use_case.dtos.subir_extracto_input_dto import SubirExtractoInputDTO
from importaciones.application.subir_extracto_use_case.subir_extracto_use_case import SubirExtractoUseCase
from importaciones.infrastructure import container
from importaciones.infrastructure.api.v1.presenters.importacion_presenter import presentar, presentar_fila
from importaciones.infrastructure.api.v1.serializers.confirmar_importacion_serializer import (
    ConfirmarImportacionSerializer,
)
from importaciones.infrastructure.api.v1.serializers.fila_importacion_serializer import FilaImportacionSerializer
from importaciones.infrastructure.api.v1.serializers.importacion_serializer import ImportacionSerializer
from importaciones.infrastructure.api.v1.serializers.subir_importacion_serializer import SubirImportacionSerializer
from importaciones.infrastructure.database.models.fila_importacion_model import (
    FilaImportacion as FilaImportacionModel,
)
from importaciones.infrastructure.database.models.importacion_model import Importacion as ImportacionModel


class ImportacionViewSet(DelHogarViewSet):
    """Extractos bancarios: subir (202) → vista previa → confirmar (202) → progreso → completada."""

    modelo = ImportacionModel
    serializer_class = ImportacionSerializer
    http_method_names = ["get", "post", "head", "options"]
    filterset_fields = ["estado", "cuenta"]
    ordering = ["-creado"]
    roles_por_accion = {
        "create": SubirExtractoUseCase.rol_minimo,
        "confirmar": ConfirmarImportacionUseCase.rol_minimo,
        "deshacer": DeshacerImportacionUseCase.rol_minimo,
    }

    def get_serializer_class(self):
        return {
            "create": SubirImportacionSerializer,
            "confirmar": ConfirmarImportacionSerializer,
            "filas": FilaImportacionSerializer,
        }.get(self.action, ImportacionSerializer)

    def get_throttles(self):
        self.throttle_scope = "subidas" if self.action == "create" else None
        return super().get_throttles()

    def _leer(self, importacion_id: int):
        entrada = ObtenerImportacionInputDTO(self.hogar.pk, self.actor, importacion_id)
        leida = container.obtener_importacion().ejecutar(entrada)
        if leida is None:
            raise consultas.no_encontrado(ImportacionModel)  # el mismo 404 que get_object()
        return leida

    def _respuesta(self, importacion_id: int, codigo=status.HTTP_200_OK):
        return Response(ImportacionSerializer(presentar(self._leer(importacion_id))).data, status=codigo)

    def list(self, request, *args, **kwargs):
        filtro = consultas.filtros(consultas.filterset_de_la_view(self, ImportacionModel), request, ImportacionModel)
        datos = filtro.form.cleaned_data
        entrada = ListarImportacionesInputDTO(
            self.hogar.pk,
            self.actor,
            estado=datos.get("estado") or None,
            cuenta_id=datos["cuenta"].pk if datos.get("cuenta") else None,
            orden=consultas.orden(self, request, ImportacionModel),
            paginacion=self.paginator.paginacion(request),
        )
        pagina = container.listar_importaciones().ejecutar(entrada)
        serializados = self.get_serializer([presentar(i) for i in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, serializados)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(presentar(self._leer(consultas.id_de_la_url(self)))).data)

    @extend_schema(responses={202: ImportacionSerializer})
    def create(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        datos = entrada.validated_data
        subida = SubirExtractoInputDTO(
            hogar_id=self.hogar.pk,
            actor=self.actor,
            cuenta_id=datos["cuenta"].pk,
            contenido=datos["archivo"],
            nombre_original=datos["archivo"].name,
            formato=datos["formato"],
            huella_archivo=datos["huella_archivo"],
        )
        return self._respuesta(container.subir_extracto().ejecutar(subida).id, status.HTTP_202_ACCEPTED)

    @extend_schema(parameters=[OpenApiParameter("accion", enum=FilaImportacionModel.Accion.values)])
    @action(detail=True, methods=["get"])
    def filas(self, request, *args, **kwargs):
        """La vista previa: cada fila con lo que se hará con ella (?accion=crear|duplicada|conciliar)."""
        entrada = ListarFilasImportacionInputDTO(
            self.hogar.pk,
            self.actor,
            consultas.id_de_la_url(self),
            request.query_params.get("accion"),
            self.paginator.paginacion(request),
        )
        pagina = container.listar_filas_importacion().ejecutar(entrada)
        if pagina is None:
            raise consultas.no_encontrado(ImportacionModel)
        datos = self.get_serializer([presentar_fila(f) for f in pagina.results], many=True).data
        return self.paginator.respuesta(request, pagina, datos)

    @extend_schema(request=ConfirmarImportacionSerializer, responses={202: ImportacionSerializer})
    @action(detail=True, methods=["post"])
    def confirmar(self, request, *args, **kwargs):
        entrada = self.get_serializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        separar = tuple(entrada.validated_data["separar"])
        importacion_id = self._leer(consultas.id_de_la_url(self)).id
        confirmacion = ConfirmarImportacionInputDTO(self.hogar.pk, self.actor, importacion_id, separar)
        return self._respuesta(container.confirmar_importacion().ejecutar(confirmacion).id, status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses={200: ImportacionSerializer})
    @action(detail=True, methods=["post"])
    def deshacer(self, request, *args, **kwargs):
        importacion_id = self._leer(consultas.id_de_la_url(self)).id
        entrada = DeshacerImportacionInputDTO(self.hogar.pk, self.actor, importacion_id)
        return self._respuesta(container.deshacer_importacion().ejecutar(entrada).id)
```

`filas` (la vista previa) es otro *use case* de consulta, `ListarFilasImportacionUseCase`: devuelve `None` si la importación no es del hogar (404) y una página de `FilaListadaOutputDTO` si lo es, con el concepto del gasto con el que se conciliará cada fila.

---

**Sigue en 88c** (eventos, informes, notificaciones, *backoffice*, la alarma, import-linter y los tests).
