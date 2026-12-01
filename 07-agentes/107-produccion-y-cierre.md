# 107 · Producción y cierre: el asistente encendido, medido y con fecha de caducidad

> **Objetivo:** pasar el asistente de "funciona" a "se puede tener encendido". Un **interruptor** y la **degradación** cuando ningún modelo responde (503 antes de gastar nada, y la interfaz deja de ofrecer escribir), la **retención** de las conversaciones (RGPD) con una tarea nocturna, una **cola propia** en Celery, el despliegue en la VM del módulo 86 con lo que la Parte 7 añade (claves, ajustes, el modelo de *embeddings* dentro de la imagen), **límites y costes con números de verdad**, observabilidad, privacidad, la **lista de comprobación** para salir a producción y la **batería final de preguntas de entrevista** de la Parte 7.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 106, en `code_base/4.proyecto-final-ampliado/`: El código de referencia está en los *commits* `107` y `107 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Cierra la Parte 7. El texto incluye piezas del módulo que en el repo están en *commits* posteriores: el estado "sin configurar" y `_falta` (§1.1 y §1.4: «107: sin la clave de un modelo, el asistente contesta 503…»), el auxiliar y el clasificador en el estado (§1.1, en «106: con Claude de principal, el auxiliar y el clasificador comprueban su clave de Groq»), el barrido de archivos (§2.1: «asistente: el barrido de archivos que ya no señala ninguna fila»), el índice de la retención (§2: «Retención: la purga busca las conversaciones antiguas por su índice»), el *relay* con 512 MB y `worker-asistente` en la lista de servicios del despliegue (§3: «Módulo 107: el relay, con 512 MB» y «Despliegue: worker-asistente en la lista de servicios»), la cola del análisis en su *docstring* (§3) y la sección del asistente en el *runbook* (§4: «Runbook: qué hacer con el asistente…»). Para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 64-67 (Docker, *proxy*, CI/CD, almacenamiento), 78 (Celery Beat), 84 (OpenTelemetry y Grafana), 86 (la VM, Vercel, Caddy, los secretos con SOPS), 94 (la reserva y los *circuit breakers*), 97 (las conversaciones y sus archivos), 98 (el libro de cuentas, las cuotas, el panel y las alertas), 100 (el modelo de *embeddings* en la imagen) y todos los de la Parte 7 en la lista de comprobación.
>
> **Documentación oficial:** [Reglamento General de Protección de Datos (texto consolidado)](https://eur-lex.europa.eu/legal-content/ES/TXT/?uri=CELEX:32016R0679) · [AEPD: guías sobre inteligencia artificial](https://www.aepd.es/) · [Celery: *Routing*](https://docs.celeryq.dev/en/stable/userguide/routing.html) · [Celery Beat](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html) · [OpenTelemetry: convenciones GenAI](https://opentelemetry.io/docs/specs/semconv/gen-ai/) · [OWASP Top 10 for LLM Applications 2026](https://genai.owasp.org/)
>
> **Versiones (comprobadas el 30 de octubre de 2026):** las de los módulos anteriores.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 empieza por el código; aquí verás **qué cambia cuando el asistente lo usa gente de verdad** y por qué casi nada de eso es código del agente.

### El problema, con un ejemplo que ya conoces

Un lunes a las nueve, Groq tiene una incidencia. Con lo que hay hasta el 106, los *circuit breakers* del 94 ya evitan lo peor: tras tres fallos seguidos, cada modelo descansa dos minutos y las preguntas siguientes ni lo intentan (solo las primeras esperan sus reintentos y su *timeout*). Pero cada pregunta sigue **empezando**: el `200` ya se ha enviado, la pregunta se guarda en la conversación, y el error ("el asistente no está disponible") llega dentro del *stream*, con el cuadro de texto ahí, invitando a volver a intentarlo. Y el martes alguien descubre una *prompt injection* nueva en los extractos de un banco: ¿cómo se apaga el asistente sin apagar la app?

En marzo, otra persona pregunta qué se guarda de lo que le cuenta al asistente y durante cuánto tiempo. La respuesta honesta, hasta ahora: "todo, para siempre, y las fotos de los tickets también".

Y a final de mes, la factura de Groq: ¿cuadra con el libro de cuentas? ¿Cuánto cuesta un hogar?

Nada de esto es el *agent loop*. Es lo de cualquier servicio en producción, con dos particularidades: **cada petición cuesta dinero** y **lo que se guarda es lo que la gente escribe**.

### La idea en una imagen

![La VM del módulo 86 con lo que añade la Parte 7: web (el chat por SSE y el servidor MCP), worker-asistente (la cola del asistente), beat (la retención cada noche), Redis (los circuit breakers) y PostgreSQL; hacia fuera, Groq, Anthropic (opcional) y Grafana Cloud. El modelo de embeddings, dentro de la imagen. Con ASISTENTE_ACTIVO=false, 503 en el chat y el análisis](img/107-produccion.svg)

- **Apagar y degradar**: un interruptor en el entorno, y si ningún modelo de la cadena responde (los circuitos del 94, abiertos), lo mismo sin que nadie haga nada. En los dos casos, un **503 inmediato** y la interfaz lo dice. El resto de la app no depende del asistente.
- **Retener lo justo**: las conversaciones que nadie toca en un año se borran cada noche, con sus fotos y sus CSV. El libro de cuentas (sin contenido) se queda.
- **Aislar**: el asistente tiene su cola de Celery y su *worker*; un análisis de un minuto no espera detrás de una importación, ni al revés.
- **Medir**: lo que cuesta, lo que tarda y si está disponible, en el panel y las alertas del 98.

La analogía: un **restaurante que abre al público**. La cocina (el agente) ya funciona. Lo que falta es lo de la sala: un cartel de "cerrado hoy" que se pone en un minuto, saber qué hacer si falla el proveedor de pescado, tirar lo caducado cada noche, una cocina aparte para los encargos grandes y las cuentas del mes.

### Pruébalo: ¿cuánto cuesta una pregunta?

Con los números del golden set del 103 con `gpt-oss-120b` (siete preguntas reales, grabadas) y los precios de octubre de 2026:

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/107-produccion/` (la crea el primer comando), fuera de Gastos. Crea ahí `cuanto_cuesta.py` con el código de abajo.

```bash
mkdir -p ~/cursos/labs/107-produccion && cd ~/cursos/labs/107-produccion
# crea cuanto_cuesta.py con el código de abajo
python3 cuanto_cuesta.py
```

```python
"""¿Cuánto cuesta el asistente? Con números de verdad: el golden set del módulo 103 con gpt-oss-120b (7 preguntas,
grabadas otra vez en el módulo 105, el 1 de noviembre de 2026) y los precios de Groq y Anthropic de octubre de 2026 (dólares por millón)."""

PREGUNTAS = 7
ENTRADA, CACHE, SALIDA = 38_909, 9_728, 1_765  # tokens de las 13 llamadas al modelo (del cassette)

PRECIOS = {  # entrada, salida, entrada desde la caché
    "openai/gpt-oss-120b": (0.15, 0.60, 0.075),
    "openai/gpt-oss-20b": (0.075, 0.30, 0.037),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
}


def coste(modelo: str, entrada=ENTRADA, cache=CACHE, salida=SALIDA) -> float:
    e, s, c = PRECIOS[modelo]
    return ((entrada - cache) * e + cache * c + salida * s) / 1_000_000


print(f"Una pregunta: {ENTRADA // PREGUNTAS} tokens de entrada ({CACHE / ENTRADA:.0%} de la caché), "
      f"{SALIDA // PREGUNTAS} de salida\n")
print(f"{'modelo':<22} {'por pregunta':>14} {'1.000 preguntas':>16} {'hogar/mes (60)':>15}")
for modelo in PRECIOS:
    una = coste(modelo) / PREGUNTAS
    print(f"{modelo:<22} {una * 100:>11.3f} ¢ {una * 1000:>14.2f} $ {una * 60:>14.3f} $")
print("\n(Los mismos tokens con cada modelo: es una aproximación. Cada modelo tiene su tokenizer, su caché y sus "
      "vueltas;\n para comparar de verdad, el golden set con cada uno, como en el 103 y el 106.)")
```

```text
Una pregunta: 5558 tokens de entrada (25% de la caché), 252 de salida

modelo                   por pregunta  1.000 preguntas  hogar/mes (60)
openai/gpt-oss-120b          0.088 ¢           0.88 $          0.053 $
openai/gpt-oss-20b           0.044 ¢           0.44 $          0.026 $
claude-haiku-5-5             0.056 ¢           0.56 $          0.033 $
claude-sonnet-5-5            1.100 ¢          11.00 $          0.660 $

(Los mismos tokens con cada modelo: es una aproximación. Cada modelo tiene su tokenizer, su caché y sus vueltas;
 para comparar de verdad, el golden set con cada uno, como en el 103 y el 106.)
```

Lo que tienes que ver:

- **Una pregunta son unos 5.500 *tokens* de entrada y unos 250 de salida**: lo caro es lo que se manda (las instrucciones, veintidós *tools*, el historial), no lo que contesta. Por eso importan la caché y el contexto (99).
- **Una décima de céntimo por pregunta** con `gpt-oss-120b`. Un hogar que pregunta dos veces al día gasta unos 5 céntimos al mes: el plan básico (0,50 $ al mes por hogar, módulo 98) deja margen de sobra.
- **Con Claude falta lo escrito en la caché**: el laboratorio le aplica la proporción de caché de Groq (25 %) y no cuenta la escritura, que el 106 cobra a 1,25 veces la entrada. El coste real de la primera vuelta de cada pregunta es algo mayor.
- **Sonnet cuesta unas doce veces más** con los mismos *tokens*. Si acertara más, podría compensar en algunas preguntas: eso lo decide una *eval* (el golden set del 106, si tienes cuenta de Anthropic), no una tabla de precios.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `ASISTENTE_ACTIVO` | Apagarlo en un incidente sin tocar el resto | Apagar la app entera, o seguir expuesto |
| Estado "sin modelos" | Los circuitos abiertos: 503 antes de empezar | Preguntas que empiezan, se guardan y fallan dentro del *stream*, con el cuadro de texto invitando a repetirlas |
| `GET …/asistente/estado/` | La interfaz no ofrece lo que no funciona | Un cuadro de texto que siempre falla |
| Retención nocturna | Minimización del RGPD: nada guardado sin plazo | Fotos de tickets de hace años sin nadie que las mire |
| Borrar los archivos con la conversación | Los datos se van de verdad | Filas borradas y archivos huérfanos en S3 |
| Cola `asistente` | Un análisis no bloquea una importación | Colas mezcladas y tiempos imprevisibles |
| Las claves en SOPS (86) | Una por entorno, cifradas en el repositorio | Una clave en un `.env` copiado por chat |
| El modelo de *embeddings* en la imagen | Arranca sin descargar nada | Un arranque que depende de que Hugging Face responda |
| Cuotas por plan (98) | Un hogar no gasta lo de todos | Un bucle que vacía la cuenta del proveedor |
| La alerta de coste (98) | Te enteras en una hora, no a fin de mes | La factura como sistema de alertas |

### Dónde encaja en Gastos

- **Antes**: todo lo de la Parte 7, y el despliegue de la Parte 6 (86): la VM, Vercel, Caddy, SOPS, el panel de Grafana.
- **Ahora**: `EstadoDelAsistente` y su *adapter* (interruptor y circuitos), `GET …/asistente/estado/` y el aviso en el chat, `PurgarConversacionesUseCase` con su tarea de Beat, `IAlmacenDeArchivos.listar` y el barrido (`BarrerArchivosUseCase`), la cola `asistente` y su *worker*, los ajustes y secretos del asistente en `infra/`.
- **Después**: la Parte 7 termina aquí. La lista de comprobación (§8) y las preguntas de entrevista (al final) repasan todo.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "How do you degrade gracefully when the LLM provider is down?"</summary>

Primero, que no lo note el resto: el asistente es una función más, no una dependencia de la app. Segundo, reintentos acotados y una cadena de reserva con otro modelo o proveedor, cada uno con su *circuit breaker*. Tercero, cuando todos los circuitos están abiertos, no intentarlo: 503 inmediato, con un mensaje claro, y la interfaz deja de ofrecer escribir hasta que vuelva (consultando el estado cada minuto). Y un interruptor manual para los casos que no son una caída: un incidente de seguridad o de costes.
</details>

<details>
<summary>2. ¿Por qué la retención borra conversaciones pero no el libro de cuentas?</summary>

Porque son datos distintos. La conversación es **lo que la persona escribió** (y las fotos que adjuntó): datos personales sin más finalidad que la conversación, que el RGPD pide no guardar más de lo necesario. El libro de cuentas son **números** (*tokens*, coste, modelo, hogar, fecha), sin contenido, que hacen falta para la cuota, la facturación y las métricas. Los recuerdos (99) tampoco: los guarda la persona a propósito, los ve y los borra ella.
</details>

<details>
<summary>3. ¿Por qué una cola de Celery propia para el asistente?</summary>

Porque sus tareas son de otra naturaleza: duran un minuto, dependen de un servicio externo con cuota y cuestan dinero. En la misma cola que las importaciones, un análisis bloquea una importación (y al revés), y no se puede escalar uno sin el otro. Con su cola y su *worker*, se le da la concurrencia y la memoria que necesita, y se puede parar sin parar lo demás.
</details>

> **Ahora sí, el detalle.** El interruptor y la degradación (§1), la retención (§2), la cola (§3), el despliegue (§4), límites y costes (§5), observabilidad (§6), privacidad (§7), la lista de comprobación (§8), los tests (§9), una revisión crítica (§10) y lo que se comprobó (§11).

---

## 1. El interruptor y la degradación

### 1.1 El estado

```python
# asistente/domain/vo/estado_del_asistente.py — si el asistente puede contestar ahora, y por qué no (módulo 107)
from dataclasses import dataclass

APAGADO = "apagado"  # lo ha apagado quien opera la app (ASISTENTE_ACTIVO): un incidente, un gasto que se dispara
SIN_CONFIGURAR = "sin_configurar"  # a algún modelo de la cadena le falta su clave: configuración, no el proveedor
SIN_MODELOS = "sin_modelos"  # todos los modelos de la cadena, con el circuito abierto: el proveedor no responde


@dataclass(frozen=True, slots=True)
class EstadoDelAsistente:
    activo: bool
    motivo: str = ""  # "" si está activo; APAGADO, SIN_CONFIGURAR o SIN_MODELOS si no
```

```python
# asistente/application/ports/i_estado_del_asistente.py (módulo 107)
from abc import ABC, abstractmethod

from asistente.domain.vo.estado_del_asistente import EstadoDelAsistente


class IEstadoDelAsistente(ABC):
    """Lo implementa EstadoDesdeAjustesYCircuitos: el interruptor de los ajustes y los circuit breakers de los modelos."""

    @abstractmethod
    def estado(self) -> EstadoDelAsistente: ...
```

```python
# asistente/infrastructure/estado/estado_desde_ajustes_y_circuitos.py — IEstadoDelAsistente (módulo 107)
"""Tres cosas apagan el asistente:

- el interruptor, ASISTENTE_ACTIVO=false en el entorno: quien opera la app lo decide (un incidente de seguridad, un gasto
  que se dispara, el proveedor que cambia de condiciones). Se aplica al reiniciar los procesos, en segundos;
- todos los modelos de la cadena con el circuito abierto (módulo 94): Groq no responde. Mejor un 503 antes de empezar
  que una pregunta que se guarda y falla dentro del stream;
- un modelo de la cadena, el auxiliar o el clasificador sin su clave (GROQ_API_KEY, o ANTHROPIC_API_KEY para los
  "claude-…"): si no, la
  pregunta empezaría (el 200 ya enviado) y reventaría al crear el cliente. Quien usa la app ve "falta configuración";
  el log dice qué falta, para quien la opera."""

import logging
from collections.abc import Callable

from django.conf import settings
from django.core.cache import cache

from asistente.application.ports.i_estado_del_asistente import IEstadoDelAsistente
from asistente.domain.vo.estado_del_asistente import APAGADO, SIN_CONFIGURAR, SIN_MODELOS, EstadoDelAsistente
from core.infrastructure.cache.circuit_breaker import CircuitBreaker

logger = logging.getLogger(__name__)

AVISADO_SIN_CONFIGURAR = "asistente:avisado_sin_configurar"
AVISO_CADA = 300  # segundos: el estado se mira en cada pregunta y en cada lectura de las métricas; el aviso, no tanto


class EstadoDesdeAjustesYCircuitos(IEstadoDelAsistente):
    def __init__(self, circuito: Callable[[str], CircuitBreaker], falta: Callable[[str], str]):
        self.circuito = circuito  # el del container, para que el nombre del circuito sea el mismo
        self.falta = falta  # el ajuste que le falta a un modelo ("" si tiene su clave): la regla del container

    def estado(self):
        if not settings.ASISTENTE_ACTIVO:
            return EstadoDelAsistente(False, APAGADO)
        modelos = [settings.ASISTENTE_MODELO, *settings.ASISTENTE_MODELOS_RESERVA]
        # Y los que no contestan pero se usan en cada pregunta: el auxiliar (títulos, resúmenes) y el clasificador. Con
        # Claude de principal siguen en Groq si no se cambian, y sin su clave fallarían a mitad de la pregunta
        configurados = [*modelos, settings.ASISTENTE_MODELO_AUXILIAR]
        if settings.ASISTENTE_DETECTOR_INYECCION:
            configurados.append(settings.ASISTENTE_DETECTOR_INYECCION)
        if faltan := {m: ajuste for m in configurados if (ajuste := self.falta(m))}:
            # El detalle, aquí, y una vez cada 5 minutos (cache.add: solo el primero lo consigue, en todos los procesos):
            # mientras no se arregle se sigue viendo, sin llenar el log con cada pregunta ni cada lectura de métricas
            if cache.add(AVISADO_SIN_CONFIGURAR, True, timeout=AVISO_CADA):
                detalle = "; ".join(f"falta {a} para {m}" for m, a in faltan.items())
                logger.warning("Asistente sin configurar: %s", detalle)
            return EstadoDelAsistente(False, SIN_CONFIGURAR)
        if all(self.circuito(m).abierto for m in modelos):
            return EstadoDelAsistente(False, SIN_MODELOS)
        return EstadoDelAsistente(True)
```

- **El interruptor, en el entorno**: `ASISTENTE_ACTIVO=false` y `docker compose up -d` en la VM (o un despliegue, que escribe el `.env` desde `infra/entornos/`, módulo 86). Segundos, sin tocar el código, pero **no sin tocar el resto**: recrea los contenedores que leen ese `.env`, y se cortan las respuestas en *streaming*, los WebSockets y los análisis en curso de toda la app. Es el apagado que sobrevive a un reinicio. Para una emergencia, el del ejercicio 1 (`manage.py interruptor_asistente apagar`): sin reiniciar nada, y hasta que alguien lo encienda.
- **"Sin modelos", sin que nadie haga nada**: si el principal y todas las reservas tienen el circuito abierto (tres fallos seguidos, dos minutos de descanso: módulo 94), una pregunta empezaría igual (el `200` enviado, la pregunta guardada) para fallar al momento dentro del *stream*: mejor un 503 antes, y que la interfaz no ofrezca escribir. Con el mismo `_circuito` del *container*, el nombre de la clave en Redis es el mismo que usa la reserva.
- **"Sin configurar", antes de empezar**: si a algún modelo de la cadena le falta su clave, la pregunta empezaría (el `200` ya enviado) y reventaría al crear el cliente, con una traza que solo se ve en el log. Con el estado, un 503 antes de abrir el *stream*. Quien usa la app ve solo "falta configuración": qué variable falta no le sirve y no tiene por qué verlo. El log sí lo dice (`Asistente sin configurar: falta GROQ_API_KEY para openai/gpt-oss-120b`), una vez cada 5 minutos: el estado se mira en cada pregunta y en cada lectura de las métricas (§6), y `cache.add` solo lo consigue el primero, en todos los procesos. Qué clave necesita cada modelo lo decide el *container* (`_falta`, junto a `_clave`, §1.4), con la misma regla con la que `llm()` y `llm_auxiliar()` se niegan a crear el cliente (módulo 106). El auxiliar y el clasificador entran en la lista porque se usan en cada pregunta aunque no contesten: con Claude de principal siguen en Groq si no se cambian (106, §7).

### 1.2 Un 503, antes de gastar nada

```python
# asistente/domain/exceptions/asistente_no_disponible_exception.py (módulo 107)
from asistente.domain.vo.estado_del_asistente import APAGADO, SIN_CONFIGURAR
from core.domain.exceptions.dominio_exception import DominioException

MENSAJES = {
    APAGADO: "El asistente está desactivado por mantenimiento. El resto de la app funciona con normalidad.",
    # A quien usa la app no le sirve saber qué variable falta (ni debe verlo): eso va al log, para quien la opera
    SIN_CONFIGURAR: "El asistente no está disponible: falta configuración. El resto de la app funciona con normalidad.",
}


class AsistenteNoDisponibleException(DominioException):
    """Un 503: no es culpa de quien pregunta, y vuelve. La app sin el asistente sigue entera (módulo 107)."""

    codigo = "asistente_no_disponible"
    status = 503
    mensaje = "El asistente no está disponible ahora mismo. Inténtalo en unos minutos."

    def __init__(self, motivo: str):
        super().__init__(MENSAJES.get(motivo, self.mensaje), motivo=motivo)
```

**503 Service Unavailable**: no es culpa de quien pregunta (no es un 4xx) y vuelve. En el chat, antes de abrir el *stream* (después del `200` ya no se puede cambiar el código: módulo 97), como la cuota del 98:

```python
# backend/asistente/infrastructure/api/v1/views/preguntar_view.py (extracto)
        hogar_id, actor = self.hogar.pk, self.actor
        # Módulo 107: apagado, sin configurar o sin ningún modelo disponible: un 503 ahora, no una pregunta que falla
        # dentro del stream
        if not (estado := container.obtener_estado().ejecutar(ObtenerEstadoInputDTO(hogar_id, actor))).activo:
            raise AsistenteNoDisponibleException(estado.motivo)
```

Y en el análisis del mes (105), en el *use case*: ni se encola.

```diff
diff --git a/backend/asistente/application/pedir_analisis_use_case/pedir_analisis_use_case.py b/backend/asistente/application/pedir_analisis_use_case/pedir_analisis_use_case.py
--- a/backend/asistente/application/pedir_analisis_use_case/pedir_analisis_use_case.py
+++ b/backend/asistente/application/pedir_analisis_use_case/pedir_analisis_use_case.py
@@ -9,7 +9,9 @@ from asistente.application.cuotas.calcular_cuota import calcular_cuota
 from asistente.application.pedir_analisis_use_case.dtos.pedir_analisis_input_dto import PedirAnalisisInputDTO
 from asistente.application.pedir_analisis_use_case.i_pedir_analisis_use_case import IPedirAnalisisUseCase
+from asistente.application.ports.i_estado_del_asistente import IEstadoDelAsistente
 from asistente.application.ports.i_membresias import IMembresias
 from asistente.application.ports.i_programador_de_analisis import IProgramadorDeAnalisis
 from asistente.application.ports.i_tarifas import ITarifas
+from asistente.domain.exceptions.asistente_no_disponible_exception import AsistenteNoDisponibleException
 from asistente.domain.repositories.i_consumo_query_service import IConsumoQueryService
 from asistente.domain.repositories.i_plan_del_hogar_repository import IPlanDelHogarRepository
@@ -34,10 +36,14 @@ class PedirAnalisisUseCase(IPedirAnalisisUseCase):
         consumos: IConsumoQueryService,
         reloj: IReloj,
+        estado: IEstadoDelAsistente | None = None,  # módulo 107: apagado o sin modelos, ni se encola
     ):
         self.membresias, self.programador = membresias, programador
         self.planes, self.tarifas, self.consumos, self.reloj = planes, tarifas, consumos, reloj
+        self.estado = estado
 
     def ejecutar(self, entrada: PedirAnalisisInputDTO) -> str:
         entrada.actor.exigir(self.rol_minimo)
+        if self.estado is not None and not (estado := self.estado.estado()).activo:
+            raise AsistenteNoDisponibleException(estado.motivo)
         if not TAREA.match(entrada.tarea):
             raise ValidacionException("La tarea es un UUID en minúsculas.", campo="tarea")
```

Y en el servidor MCP (104), con el **interruptor**: es el apagado de emergencia del asistente (un incidente de seguridad, un fallo en una *tool*), y lo que el asistente ofrece a otros clientes son las mismas *tools*. Contesta 503 con `Retry-After` antes de autenticar nada; el Protected Resource Metadata sigue (no da datos). Con los circuitos abiertos, en cambio, no: sus *tools* no llaman al modelo (el cliente de fuera pone el suyo):

```diff
diff --git a/backend/asistente/infrastructure/api/mcp/aplicacion_mcp.py b/backend/asistente/infrastructure/api/mcp/aplicacion_mcp.py
--- a/backend/asistente/infrastructure/api/mcp/aplicacion_mcp.py
+++ b/backend/asistente/infrastructure/api/mcp/aplicacion_mcp.py
@@ -24,4 +24,7 @@ de error (no ha habido un token que esté mal); y el 401 y el 403 dicen qué sco
 """
 
+import json
+from collections.abc import Callable
+
 from asgiref.sync import ThreadSensitiveContext, sync_to_async
 from django.db import close_old_connections
@@ -38,8 +41,18 @@ METADATA = "/.well-known/oauth-protected-resource/api/mcp"
 
 class AplicacionMCP:
-    def __init__(self, servidor: ServidorMCP, *, recurso: str, emisor: str, hosts: list[str], origenes: list[str]):
+    def __init__(
+        self,
+        servidor: ServidorMCP,
+        *,
+        recurso: str,
+        emisor: str,
+        hosts: list[str],
+        origenes: list[str],
+        apagado: Callable[[], str | None] = lambda: None,
+    ):
         """`recurso`: la URI canónica del servidor (https://gastos.…/api/mcp), la que los clientes piden con `resource` y la
-        que tiene que llevar el token; `emisor`: el authorization server (OAUTH_ISSUER, módulo 90)."""
-        self.servidor = servidor
+        que tiene que llevar el token; `emisor`: el authorization server (OAUTH_ISSUER, módulo 90). Módulo 107:
+        `apagado()` → el mensaje si quien opera la app ha apagado el asistente (None si no)."""
+        self.servidor, self.apagado = servidor, apagado
         self.auth = AuthSettings(
             issuer_url=emisor,
@@ -67,6 +80,10 @@ class AplicacionMCP:
         async with ThreadSensitiveContext():
             await sync_to_async(close_old_connections)()
             try:
+                # Módulo 107: el interruptor apaga también lo que el asistente ofrece a otros clientes (las mismas
+                # tools). Aquí dentro, con la conexión ya revisada: el estado puede mirar la base de datos (el apagado sin
+                # reiniciar, ejercicio 1)
+                if scope["path"] != METADATA and (mensaje := await sync_to_async(self.apagado)()):
+                    return await _no_disponible(send, mensaje)
                 async with app.router.lifespan_context(app):
@@ -74,4 +90,11 @@ class AplicacionMCP:
 
 
+async def _no_disponible(send, mensaje: str) -> None:
+    cuerpo = json.dumps({"detail": mensaje}, ensure_ascii=False).encode()
+    cabeceras = [(b"content-type", b"application/json"), (b"retry-after", b"300")]
+    await send({"type": "http.response.start", "status": 503, "headers": cabeceras})
+    await send({"type": "http.response.body", "body": cuerpo})
+
+
 def _con_desafio(scope, send):
     """El `send` de la petición, con el WWW-Authenticate de los 401 y 403 corregido (ver arriba)."""
@@ -125,3 +148,16 @@ def crear_aplicacion_mcp() -> AplicacionMCP:
         hosts=hosts,
         origenes=[settings.FRONTEND_URL],
+        apagado=_apagado,
     )
+
+
+def _apagado() -> str | None:
+    """Módulo 107: solo el interruptor (ASISTENTE_ACTIVO). Sin modelos (Groq caído), las tools siguen sirviendo: no
+    llaman a ningún modelo."""
+    from asistente.domain.exceptions.asistente_no_disponible_exception import AsistenteNoDisponibleException
+    from asistente.domain.vo.estado_del_asistente import APAGADO
+    from asistente.infrastructure import container
+
+    if container.estado_del_asistente().estado().motivo == APAGADO:
+        return AsistenteNoDisponibleException(APAGADO).mensaje
+    return None
```

### 1.3 Lo que ve la interfaz

```python
# asistente/application/obtener_estado_use_case/obtener_estado_use_case.py (módulo 107)
"""Para la interfaz: si el asistente está, y si no, por qué. El chat lo pregunta al abrirse y deja de ofrecer lo que no
puede hacer (en vez de dejar escribir una pregunta que va a fallar)."""

from asistente.application.obtener_estado_use_case.dtos.obtener_estado_input_dto import ObtenerEstadoInputDTO
from asistente.application.obtener_estado_use_case.i_obtener_estado_use_case import IObtenerEstadoUseCase
from asistente.application.ports.i_estado_del_asistente import IEstadoDelAsistente
from core.domain.enums.rol import Rol


class ObtenerEstadoUseCase(IObtenerEstadoUseCase):
    rol_minimo = Rol.LECTOR

    def __init__(self, *, estado: IEstadoDelAsistente):
        self.estado = estado

    def ejecutar(self, entrada: ObtenerEstadoInputDTO):
        entrada.actor.exigir(self.rol_minimo)
        return self.estado.estado()
```

```python
# asistente/infrastructure/api/v1/views/estado_view.py — si el asistente está disponible (módulo 107)
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from asistente.application.obtener_estado_use_case.dtos.obtener_estado_input_dto import ObtenerEstadoInputDTO
from asistente.infrastructure import container
from asistente.infrastructure.api.v1.serializers.estado_serializer import EstadoDelAsistenteSerializer
from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
from hogares.models import Membresia


class EstadoView(HogarDesdeUrlMixin, APIView):
    permission_classes = [IsAuthenticated, RolEnHogar]
    roles_por_metodo = {"GET": Membresia.Rol.LECTOR}

    @extend_schema(responses=EstadoDelAsistenteSerializer)
    def get(self, request, hogar_pk: int, **kwargs):
        estado = container.obtener_estado().ejecutar(ObtenerEstadoInputDTO(self.hogar.pk, self.actor))
        return Response(EstadoDelAsistenteSerializer(estado).data)
```

```python
# asistente/infrastructure/api/v1/serializers/estado_serializer.py (módulo 107)
from rest_framework import serializers

from asistente.domain.exceptions.asistente_no_disponible_exception import AsistenteNoDisponibleException


class EstadoDelAsistenteSerializer(serializers.Serializer):
    activo = serializers.BooleanField()
    motivo = serializers.ChoiceField(choices=["", "apagado", "sin_configurar", "sin_modelos"])
    mensaje = serializers.SerializerMethodField(help_text="Para enseñarlo tal cual si no está activo")

    def get_mensaje(self, estado) -> str:
        return "" if estado.activo else AsistenteNoDisponibleException(estado.motivo).mensaje
```

En el chat, una consulta más de TanStack Query que se repite cada minuto; si no está, el aviso en lugar del cuadro de texto y sin el botón del análisis:

```diff
diff --git a/frontend/src/app/features/asistente/pages/chat/chat.html b/frontend/src/app/features/asistente/pages/chat/chat.html
--- a/frontend/src/app/features/asistente/pages/chat/chat.html
+++ b/frontend/src/app/features/asistente/pages/chat/chat.html
@@ -28,11 +28,13 @@
       (abrir)="abrirDocumento($event.id)"
     />
-    <app-analisis-del-mes
-      [pasos]="analisis.pasos()"
-      [enCurso]="analisis.enCurso()"
-      [error]="analisis.error()"
-      (analizar)="analizar()"
-      (cancelar)="analisis.cancelar()"
-    />
+    @if (disponible()) {
+      <app-analisis-del-mes
+        [pasos]="analisis.pasos()"
+        [enCurso]="analisis.enCurso()"
+        [error]="analisis.error()"
+        (analizar)="analizar()"
+        (cancelar)="analisis.cancelar()"
+      />
+    }
   </div>
 
@@ -83,4 +85,9 @@
               confirmas tú.
             </p>
+            <!-- Módulo 107: que se sepa que es una máquina, y que puede fallar -->
+            <p class="text-sm text-texto-suave">
+              Es un asistente automático y puede equivocarse: las cifras importantes, compruébalas
+              en Movimientos.
+            </p>
             <mat-chip-set aria-label="Preguntas de ejemplo">
               @for (s of sugerencias; track s) {
@@ -128,10 +135,14 @@
       <app-cuota [cuota]="c" />
     }
-    <app-entrada
-      class="sticky bottom-0 bg-superficie pt-2"
-      [ocupado]="chat.enCurso()"
-      (enviar)="enviar($event)"
-      (detener)="chat.detener()"
-    />
+    @if (disponible()) {
+      <app-entrada
+        class="sticky bottom-0 bg-superficie pt-2"
+        [ocupado]="chat.enCurso()"
+        (enviar)="enviar($event)"
+        (detener)="chat.detener()"
+      />
+    } @else {
+      <p class="m-0 rounded bg-superficie-alta p-3" role="alert">{{ estado.data()?.mensaje }}</p>
+    }
   </section>
 </div>
diff --git a/frontend/src/app/features/asistente/pages/chat/chat.ts b/frontend/src/app/features/asistente/pages/chat/chat.ts
--- a/frontend/src/app/features/asistente/pages/chat/chat.ts
+++ b/frontend/src/app/features/asistente/pages/chat/chat.ts
@@ -105,4 +105,11 @@ export default class Chat {
     queryFn: () => lastValueFrom(this.api.cuota(this.hogarId())),
   }));
+  // Módulo 107: si no está, se dice y no se ofrece escribir (una pregunta que va a fallar). Se vuelve a mirar cada minuto
+  protected readonly estado = injectQuery(() => ({
+    queryKey: clavesAsistente.estado(this.hogarId()),
+    queryFn: () => lastValueFrom(this.api.estado(this.hogarId())),
+    refetchInterval: 60_000,
+  }));
+  protected readonly disponible = computed(() => this.estado.data()?.activo ?? true);
   protected readonly recuerdos = injectQuery(() => ({
     queryKey: clavesAsistente.recuerdos(this.hogarId()),
```

### 1.4 Conectarlo

El *container* monta el estado con dos reglas suyas: el nombre del circuito de cada modelo (`_circuito`, módulo 94) y qué ajuste le falta a cada modelo (`_falta`, nueva, junto a `_clave` del 106). Y las fábricas que usan la vista, el chat, el análisis y el servidor MCP:

```diff
diff --git a/backend/asistente/infrastructure/container.py b/backend/asistente/infrastructure/container.py
--- a/backend/asistente/infrastructure/container.py
+++ b/backend/asistente/infrastructure/container.py
@@ -117,4 +117,6 @@ from asistente.application.obtener_conversacion_use_case.obtener_conversacion_us
 from asistente.application.obtener_documento_use_case.i_obtener_documento_use_case import IObtenerDocumentoUseCase
 from asistente.application.obtener_documento_use_case.obtener_documento_use_case import ObtenerDocumentoUseCase
+from asistente.application.obtener_estado_use_case.i_obtener_estado_use_case import IObtenerEstadoUseCase
+from asistente.application.obtener_estado_use_case.obtener_estado_use_case import ObtenerEstadoUseCase
 from asistente.application.olvidar_recuerdo_use_case.i_olvidar_recuerdo_use_case import IOlvidarRecuerdoUseCase
 from asistente.application.olvidar_recuerdo_use_case.olvidar_recuerdo_use_case import OlvidarRecuerdoUseCase
@@ -123,4 +125,5 @@ from asistente.application.pedir_analisis_use_case.pedir_analisis_use_case impor
 from asistente.application.ports.i_embeddings import IEmbeddings
+from asistente.application.ports.i_estado_del_asistente import IEstadoDelAsistente
 from asistente.application.ports.i_llm import ILLM
 from asistente.application.ports.i_observador_agente import IObservadorAgente
@@ -213,4 +216,5 @@ from asistente.infrastructure.documentos.extractor_de_texto import ExtractorDeTe
 from asistente.infrastructure.embeddings.embeddings_fastembed import EmbeddingsFastembed
+from asistente.infrastructure.estado.estado_desde_ajustes_y_circuitos import EstadoDesdeAjustesYCircuitos
 from asistente.infrastructure.externos.eurostat_indice_de_precios import IndiceDePreciosEurostat
@@ -300,4 +304,12 @@ def _clave(modelo: str) -> str:
     return settings.ANTHROPIC_API_KEY if _proveedor(modelo) == "anthropic" else settings.GROQ_API_KEY
 
 
+def _falta(modelo: str) -> str:
+    """Módulo 107: el ajuste que le falta a ese modelo para poder llamarlo, o "" si tiene su clave (para el estado: el
+    503 de "falta configuración" antes de empezar, y el detalle en el log)."""
+    if _clave(modelo):
+        return ""
+    return "ANTHROPIC_API_KEY" if _proveedor(modelo) == "anthropic" else "GROQ_API_KEY"
+
+
 def _circuito(modelo: str) -> CircuitBreaker:
@@ -789,4 +801,5 @@ def pedir_analisis() -> IPedirAnalisisUseCase:
         consumos=ConsumoQueryServiceORM(),
         reloj=RelojDjango(),
+        estado=estado_del_asistente(),  # módulo 107
     )
 
@@ -810,4 +823,13 @@ def analizar_mes() -> IAnalizarMesUseCase:
     )
 
 
+# ── Módulo 107: producción ──
+def estado_del_asistente() -> IEstadoDelAsistente:
+    return EstadoDesdeAjustesYCircuitos(circuito=_circuito, falta=_falta)
+
+
+def obtener_estado() -> IObtenerEstadoUseCase:
+    return ObtenerEstadoUseCase(estado=estado_del_asistente())
+
+
```

El *use case* de la vista, con su DTO y su interfaz, como los demás:

```python
# asistente/application/obtener_estado_use_case/dtos/obtener_estado_input_dto.py (módulo 107)
from dataclasses import dataclass

from core.domain.vo.actor import Actor


@dataclass(frozen=True)
class ObtenerEstadoInputDTO:
    hogar_id: int
    actor: Actor
```

```python
# asistente/application/obtener_estado_use_case/i_obtener_estado_use_case.py (módulo 107)
from abc import ABC, abstractmethod

from asistente.application.obtener_estado_use_case.dtos.obtener_estado_input_dto import ObtenerEstadoInputDTO
from asistente.domain.vo.estado_del_asistente import EstadoDelAsistente


class IObtenerEstadoUseCase(ABC):
    @abstractmethod
    def ejecutar(self, entrada: ObtenerEstadoInputDTO) -> EstadoDelAsistente: ...
```

La ruta, junto a la de la cuota (98):

```diff
diff --git a/backend/asistente/infrastructure/api/v1/urls.py b/backend/asistente/infrastructure/api/v1/urls.py
--- a/backend/asistente/infrastructure/api/v1/urls.py
+++ b/backend/asistente/infrastructure/api/v1/urls.py
@@ -10,4 +10,5 @@ from asistente.infrastructure.api.v1.views.cuota_view import CuotaView
 from asistente.infrastructure.api.v1.views.documento_viewset import DocumentoViewSet
+from asistente.infrastructure.api.v1.views.estado_view import EstadoView
 from asistente.infrastructure.api.v1.views.grafico_fijado_viewset import GraficoFijadoViewSet
 from asistente.infrastructure.api.v1.views.preguntar_view import PreguntarView
@@ -32,4 +33,5 @@ urlpatterns = [
     ),
     path("hogares/<int:hogar_pk>/asistente/cuota/", CuotaView.as_view(), name="asistente-cuota"),  # módulo 98
+    path("hogares/<int:hogar_pk>/asistente/estado/", EstadoView.as_view(), name="asistente-estado"),  # módulo 107
     path(  # módulo 103
```

La carpeta nueva de *adapters*, `infrastructure/estado`, en los contratos de `import-linter` (módulo 80): en la capa de los *adapters* de salida y entre los módulos protegidos del asistente. como cualquier carpeta nueva de *adapters*:

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -141,1 +141,1 @@ layers = [
-    "(infrastructure.database) | (infrastructure.storage) | … | (infrastructure.tarifas) | (infrastructure.embeddings) | …", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.storage) | … | (infrastructure.tarifas) | (infrastructure.estado) | (infrastructure.embeddings) | …", # …la base de datos, los servicios externos y las signals que la app ofrece
@@ -470,4 +470,5 @@ protected_modules = [
     "asistente.infrastructure.cache",
     "asistente.infrastructure.embeddings",
+    "asistente.infrastructure.estado",
     "asistente.infrastructure.externos",
```

En el *frontend*, el tipo (del esquema OpenAPI regenerado con `npm run api:tipos`), la llamada y la clave de TanStack Query que usa el chat del §1.3:

```diff
diff --git a/frontend/src/app/features/asistente/interfaces/asistente.models.ts b/frontend/src/app/features/asistente/interfaces/asistente.models.ts
--- a/frontend/src/app/features/asistente/interfaces/asistente.models.ts
+++ b/frontend/src/app/features/asistente/interfaces/asistente.models.ts
@@ -16,2 +16,3 @@ export type Valoracion = S['Valoracion'];
 export type AnalisisPedido = S['AnalisisPedido'];
+export type EstadoDelAsistente = S['EstadoDelAsistente'];
 
diff --git a/frontend/src/app/features/asistente/services/asistente-api.ts b/frontend/src/app/features/asistente/services/asistente-api.ts
--- a/frontend/src/app/features/asistente/services/asistente-api.ts
+++ b/frontend/src/app/features/asistente/services/asistente-api.ts
@@ -14,4 +14,5 @@ import {
   DocumentoDelHogar,
+  EstadoDelAsistente,
   EventoChat,
   GraficoDelChat,
@@ -79,4 +80,9 @@ export class AsistenteApi {
   }
 
+  /** Módulo 107: si el asistente está disponible (apagado, sin configurar o sin ningún modelo que responda). */
+  estado(hogarId: number) {
+    return this.http.get<EstadoDelAsistente>(`${this.base(hogarId)}/estado/`);
+  }
+
diff --git a/frontend/src/app/features/asistente/services/consultas.ts b/frontend/src/app/features/asistente/services/consultas.ts
--- a/frontend/src/app/features/asistente/services/consultas.ts
+++ b/frontend/src/app/features/asistente/services/consultas.ts
@@ -7,3 +7,4 @@ export const clavesAsistente = {
   cuota: (hogarId: number) => ['hogar', hogarId, 'asistente', 'cuota'] as const, // dentro de todo(): tras cada respuesta
   todo: (hogarId: number) => ['hogar', hogarId, 'asistente'] as const,
+  estado: (hogarId: number) => ['hogar', hogarId, 'asistente', 'estado'] as const, // módulo 107
 };
```

La clave del estado cuelga de `['hogar', id, 'asistente']`, como las demás: lo que invalida `todo()` tras cada respuesta lo refresca también.

---

## 2. La retención

```python
# asistente/application/purgar_conversaciones_use_case/purgar_conversaciones_use_case.py (módulo 107)
"""La retención (RGPD, minimización y limitación del plazo): una conversación que nadie ha tocado en
ASISTENTE_RETENCION_DIAS se borra, con sus mensajes, sus propuestas y sus archivos, como si la borrara la persona. La
lanza Celery Beat cada noche; por tandas, para no tener una transacción enorme ni un worker ocupado una hora.

Lo que NO borra: el libro de cuentas (módulo 98: tokens y coste, sin contenido, lo necesita la facturación) ni los
recuerdos (módulo 99: los guarda la persona a propósito y los ve y borra en su pantalla)."""

import logging
from datetime import timedelta

from asistente.application.ports.i_almacen_de_archivos import IAlmacenDeArchivos
from asistente.domain.repositories.i_conversacion_command_repository import IConversacionCommandRepository
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo

logger = logging.getLogger(__name__)
TANDA = 200


class PurgarConversacionesUseCase:
    def __init__(
        self,
        *,
        conversaciones: IConversacionCommandRepository,
        almacen: IAlmacenDeArchivos,
        reloj: IReloj,
        uow: IUnidadDeTrabajo,
        dias: int,
    ):
        self.conversaciones, self.almacen, self.reloj, self.uow, self.dias = conversaciones, almacen, reloj, uow, dias

    def ejecutar(self) -> int:
        """Cuántas ha borrado."""
        antes_de = self.reloj.ahora() - timedelta(days=self.dias)
        total = 0
        while viejas := self.conversaciones.antiguas(antes_de, TANDA):
            rutas: list[str] = []
            with self.uow:
                for c in viejas:
                    rutas += self.conversaciones.archivos(c.id)
                    self.conversaciones.eliminar(c)
            for ruta in rutas:  # después del commit, como al borrar una (módulo 97)
                try:
                    self.almacen.borrar(ruta)
                except Exception:
                    logger.exception("No se pudo borrar %s", ruta)
            total += len(viejas)
        if total:
            logger.info("Retención: %s conversaciones de hace más de %s días, borradas", total, self.dias)
        return total
```

- **Por tandas** de 200: una transacción por tanda, no una con cien mil filas.
- **Los archivos, después del *commit*** y con el mismo `archivos()` que usa borrar una conversación (módulo 97).
- **Por fecha de la última vez que se tocó** (`actualizado`), no de creación: una conversación que se sigue usando no caduca.
- **El plazo, en el aviso de privacidad**: no basta con borrar; la persona tiene que saber cuándo.

El repositorio, con un método más:

```diff
diff --git a/backend/asistente/domain/repositories/i_conversacion_command_repository.py b/backend/asistente/domain/repositories/i_conversacion_command_repository.py
--- a/backend/asistente/domain/repositories/i_conversacion_command_repository.py
+++ b/backend/asistente/domain/repositories/i_conversacion_command_repository.py
@@ -1,4 +1,5 @@
 # asistente/domain/repositories/i_conversacion_command_repository.py — escribir conversaciones (módulo 97)
 from abc import ABC, abstractmethod
+from datetime import datetime
 
 from asistente.domain.bo.conversacion import Conversacion
@@ -27,4 +28,8 @@ class IConversacionCommandRepository(ABC):
     def eliminar(self, conversacion: Conversacion) -> None: ...
 
+    @abstractmethod
+    def antiguas(self, antes_de: datetime, limite: int) -> tuple[Conversacion, ...]:
+        """Módulo 107: las que nadie ha tocado desde `antes_de`, las más viejas primero (la retención)."""
+
     @abstractmethod
     def archivos(self, conversacion_id: int) -> tuple[str, ...]:
diff --git a/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py b/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
--- a/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
+++ b/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
@@ -40,4 +40,8 @@ class ConversacionCommandRepositoryORM(IConversacionCommandRepository):
         ConversacionModel.objects.filter(pk=conversacion.id).delete()
 
+    def antiguas(self, antes_de, limite):  # módulo 107: con su índice (actualizado); el de la lista no sirve aquí
+        filas = ConversacionModel.objects.filter(actualizado__lt=antes_de).order_by("actualizado")[:limite]
+        return tuple(conversacion_a_bo(f) for f in filas)
+
     def archivos(self, conversacion_id):
         rutas = []
```

Y el repositorio en memoria de los tests (97), que también implementa el *port*: sin `antiguas`, no se podría instanciar (es un método abstracto).

```diff
diff --git a/backend/asistente/tests/fakes/conversacion_command_repository_fake.py b/backend/asistente/tests/fakes/conversacion_command_repository_fake.py
--- a/backend/asistente/tests/fakes/conversacion_command_repository_fake.py
+++ b/backend/asistente/tests/fakes/conversacion_command_repository_fake.py
@@ -12,6 +12,7 @@ class ConversacionCommandRepositoryFake(AlmacenEnMemoria, IConversacionCommandRe
             dict
         ] = []  # {"id", "conversacion_id", "mdc" (MensajeDeConversacion), "incompleto", "motivo"}
         self.guardadas = 0
+        self.actualizadas: dict = {}  # módulo 107: id → cuándo se tocó por última vez (para antiguas)
 
     def obtener(self, usuario_id, hogar_id, conversacion_id):
         c = self._datos.get(conversacion_id)
@@ -24,6 +25,10 @@ class ConversacionCommandRepositoryFake(AlmacenEnMemoria, IConversacionCommandRe
         self._datos[conversacion.id] = copia(conversacion)
         self.guardadas += 1
 
+    def antiguas(self, antes_de, limite):  # módulo 107: `actualizadas` lo rellena el test
+        viejas = sorted((t, i) for i, t in self.actualizadas.items() if t < antes_de and i in self._datos)
+        return tuple(copia(self._datos[i]) for _, i in viejas[:limite])
+
     def archivos(self, conversacion_id):
```

La purga busca las más antiguas **de todos**, por tandas de 200, y el índice de la lista de conversaciones empieza por la persona (`usuario, hogar, -actualizado`): sin otro, cada tanda sería un recorrido de la tabla entera, ordenado. Uno por `actualizado`, con la migración que genera `makemigrations` (en el repo, `0010_conversacion_antigua`, porque la `0009` es la del ejercicio 1), y un test que mira el `EXPLAIN`:

```python
# asistente/infrastructure/database/models/conversacion_model.py (extracto)
        indexes = [
            models.Index(fields=["usuario", "hogar", "-actualizado"], name="asistente_conv_reciente"),
            # Módulo 107: la purga busca las más antiguas de TODOS (antiguas()), y la de arriba empieza por la persona
            models.Index(fields=["actualizado"], name="asistente_conv_antigua"),
        ]
```

```python
# backend/asistente/tests/infrastructure/database/test_indice_de_la_purga.py
"""Módulo 107: la purga busca las conversaciones más antiguas de todos, por tandas: con su índice, no recorriendo la
tabla entera en cada tanda."""

from datetime import UTC, datetime

import pytest
from django.db import connection

from asistente.infrastructure.database.models.conversacion_model import Conversacion

pytestmark = pytest.mark.django_db


def test_las_antiguas_se_buscan_por_su_indice():
    consulta = Conversacion.objects.filter(actualizado__lt=datetime(2026, 1, 1, tzinfo=UTC)).order_by("actualizado")
    sql, params = consulta[:200].query.sql_with_params()
    with connection.cursor() as c:
        c.execute("set local enable_seqscan = off")  # con una tabla vacía, el planificador elegiría recorrerla
        c.execute(f"explain {sql}", params)
        plan = "\n".join(f[0] for f in c.fetchall())
    assert "asistente_conv_antigua" in plan, plan
```

`enable_seqscan = off` no prohíbe recorrer la tabla: la encarece tanto para el planificador que solo la elige si no hay índice que sirva. Es lo que el test quiere saber.

La tarea y su hora, con las demás de Beat (módulo 78):

```python
# asistente/infrastructure/tasks/purgar_conversaciones_task.py — adapter de entrada de Celery Beat (módulo 107)
from celery import shared_task

from asistente.infrastructure import container

PURGAR = "asistente.tasks.purgar_conversaciones"


@shared_task(name=PURGAR, ignore_result=True)
def purgar_conversaciones() -> None:
    container.purgar_conversaciones().ejecutar()
```

Su fábrica en el *container*, junto a las del §1.4, y la tarea registrada en `ready()` (sin el *import*, `autodiscover_tasks()` no la encuentra: busca `asistente/tasks.py`, módulo 99) y en la lista de tareas que vigila el test de arquitectura (`test_las_tareas_de_celery_conservan_su_nombre`, módulo 88c), que falla si aparece una tarea que no está en ella:

```diff
diff --git a/backend/asistente/infrastructure/container.py b/backend/asistente/infrastructure/container.py
--- a/backend/asistente/infrastructure/container.py
+++ b/backend/asistente/infrastructure/container.py
@@ -128,4 +128,7 @@ from asistente.application.ports.i_llm import ILLM
 from asistente.application.ports.i_observador_agente import IObservadorAgente
 from asistente.application.prompts.subagentes import ORQUESTADOR
+from asistente.application.purgar_conversaciones_use_case.purgar_conversaciones_use_case import (
+    PurgarConversacionesUseCase,
+)
 from asistente.application.quitar_grafico_use_case.i_quitar_grafico_use_case import IQuitarGraficoUseCase
@@ -832,2 +835,12 @@ def obtener_estado() -> IObtenerEstadoUseCase:
     return ObtenerEstadoUseCase(estado=estado_del_asistente())
 
+
+def purgar_conversaciones() -> PurgarConversacionesUseCase:
+    return PurgarConversacionesUseCase(
+        conversaciones=ConversacionCommandRepositoryORM(),
+        almacen=AlmacenDjango(),
+        reloj=RelojDjango(),
+        uow=UnidadDeTrabajoDjango(),
+        dias=settings.ASISTENTE_RETENCION_DIAS,
+    )
diff --git a/backend/asistente/apps.py b/backend/asistente/apps.py
--- a/backend/asistente/apps.py
+++ b/backend/asistente/apps.py
@@ -12,6 +12,7 @@ class AsistenteConfig(AppConfig):
             analizar_mes_task,  # noqa: F401 (módulo 105)
             compactar_conversacion_task,  # noqa: F401 (módulo 99)
             indexar_documento_task,  # noqa: F401 (módulo 100b)
+            purgar_conversaciones_task,  # noqa: F401 (módulo 107)
         )
 
diff --git a/backend/core/tests/test_arquitectura.py b/backend/core/tests/test_arquitectura.py
--- a/backend/core/tests/test_arquitectura.py
+++ b/backend/core/tests/test_arquitectura.py
@@ -17,6 +17,7 @@ from hogares.infrastructure import container as hogares
 CELERY = {
     "asistente.tasks.analizar_mes",  # módulo 105
     "asistente.tasks.compactar_conversacion",  # módulo 99
+    "asistente.tasks.purgar_conversaciones",  # módulo 107
     "asistente.tasks.indexar_documento",  # módulo 100b
```

### 2.1 El barrido: lo que la cascada no borra

Borrar una conversación, a mano o por la retención, borra sus archivos. Pero **borrar un hogar o darse de baja** no pasa por ese *use case*: la base de datos se lleva en cascada las conversaciones y los documentos, y las fotos, los PDF y los CSV se quedan en S3 sin ninguna fila que los enseñe ni los borre. Es justo la supresión que el §7 promete. Recorrer las conversaciones antes de borrar el hogar arreglaría ese caso, pero no el de la cuenta (la borra `usuarios`, que no sabe nada del asistente) ni el de un `almacen.borrar` que falló y quedó en el *log*. Un **barrido** los arregla todos: lo que hay en el almacenamiento, contra lo que señala la base de datos.

```python
# asistente/application/barrer_archivos_use_case/barrer_archivos_use_case.py (módulo 107)
"""El barrido: borra del almacenamiento lo que ya no señala ninguna fila. Borrar una conversación (o la retención)
borra sus archivos; pero la cascada de la base de datos no pasa por el almacenamiento: un hogar que se borra, o una
cuenta que se da de baja, se llevan sus conversaciones y sus documentos y dejan las fotos, los PDF y los CSV en S3,
sin nada que los enseñe ni los borre. Y un borrado que falló (queda en el log) tampoco se reintenta solo.

Recorre las carpetas del asistente (asistente/<hogar>/…, documentos/<hogar>/…) y borra lo que no está en uso. Solo lo
que tiene más de MARGEN: un archivo se guarda ANTES de que su fila exista (el adjunto se sube y luego se guarda el
mensaje; el CSV se exporta y luego se liga), y no hay que barrer lo que está a medio camino."""

import logging
from datetime import timedelta

from asistente.application.ports.i_almacen_de_archivos import IAlmacenDeArchivos
from asistente.application.ports.i_archivos_en_uso import IArchivosEnUso
from core.application.ports.i_reloj import IReloj

logger = logging.getLogger(__name__)
CARPETAS = ("asistente", "documentos")  # las de IAlmacenDeArchivos.guardar en el asistente, con el hogar detrás
MARGEN = timedelta(days=1)


class BarrerArchivosUseCase:
    def __init__(self, *, almacen: IAlmacenDeArchivos, en_uso: IArchivosEnUso, reloj: IReloj):
        self.almacen, self.en_uso, self.reloj = almacen, en_uso, reloj

    def ejecutar(self) -> int:
        """Cuántos ha borrado."""
        antes_de = self.reloj.ahora() - MARGEN
        en_uso: dict[str, set[str]] = {}  # una consulta por hogar, no por archivo
        borrados = 0
        for carpeta in CARPETAS:
            for ruta, modificado in self.almacen.listar(carpeta):
                hogar = ruta.split("/")[1]
                if not hogar.isdigit():  # algo que no ha guardado el asistente: no es suyo, no se toca
                    logger.warning("Barrido: %s no es de ningún hogar; se deja", ruta)
                    continue
                if modificado > antes_de:
                    continue
                if hogar not in en_uso:
                    en_uso[hogar] = self.en_uso.del_hogar(int(hogar))
                if ruta in en_uso[hogar]:
                    continue
                try:
                    self.almacen.borrar(ruta)
                    borrados += 1
                except Exception:
                    logger.exception("Barrido: no se pudo borrar %s", ruta)
        if borrados:
            logger.info("Barrido: %s archivos sin fila que los señale, borrados", borrados)
        return borrados
```

Lo que está en uso, por hogar, en un *port* propio: los tres sitios donde una fila guarda una ruta (el adjunto del mensaje, los archivos de la respuesta, los CSV ligados a la pregunta) y los documentos del hogar:

```python
# asistente/application/ports/i_archivos_en_uso.py — qué archivos del almacenamiento señala alguna fila (módulo 107)
from abc import ABC, abstractmethod


class IArchivosEnUso(ABC):
    @abstractmethod
    def del_hogar(self, hogar_id: int) -> set[str]:
        """Las rutas que guarda alguna fila de ese hogar: adjuntos y exportaciones de sus conversaciones (de todos sus
        miembros) y sus documentos. De un hogar borrado, ninguna: la cascada se llevó las filas, no los archivos."""
```

```python
# asistente/infrastructure/database/repositories/archivos_en_uso_orm.py — IArchivosEnUso con el ORM (módulo 107)
from asistente.application.ports.i_archivos_en_uso import IArchivosEnUso
from asistente.infrastructure.database.models.documento_del_hogar_model import DocumentoDelHogar
from asistente.infrastructure.database.models.mensaje_model import Mensaje as MensajeModel


class ArchivosEnUsoORM(IArchivosEnUso):
    def del_hogar(self, hogar_id):
        # Los mismos tres sitios que ConversacionCommandRepositoryORM.archivos, para todas las conversaciones del hogar
        rutas = set(DocumentoDelHogar.objects.filter(hogar_id=hogar_id).values_list("ruta", flat=True))
        for adjunto, datos in MensajeModel.objects.filter(conversacion__hogar_id=hogar_id).values_list(
            "adjunto", "datos"
        ):
            rutas |= {adjunto} if adjunto else set()
            rutas |= {a["ruta"] for a in (datos or {}).get("archivos", []) if a.get("ruta")}
            rutas |= set((datos or {}).get("exportados", []))
        return rutas
```

Y el almacenamiento aprende a listar: un método más en el *port* del 97 y en sus dos implementaciones. `listdir` de Django funciona igual en disco, en S3 (*django-storages*) y en el `InMemoryStorage` de los tests; da un nivel, así que se baja carpeta a carpeta:

```diff
diff --git a/backend/asistente/application/ports/i_almacen_de_archivos.py b/backend/asistente/application/ports/i_almacen_de_archivos.py
--- a/backend/asistente/application/ports/i_almacen_de_archivos.py
+++ b/backend/asistente/application/ports/i_almacen_de_archivos.py
@@ -1,5 +1,6 @@
 # asistente/application/ports/i_almacen_de_archivos.py — dónde se guardan adjuntos y exportaciones (módulo 97)
 from abc import ABC, abstractmethod
+from datetime import datetime
 
 
 class IAlmacenDeArchivos(ABC):
@@ -20,3 +21,8 @@ class IAlmacenDeArchivos(ABC):
     @abstractmethod
     def borrar(self, ruta: str) -> None:
         """Si no existe, nada: borrar dos veces no es un error."""
+
+    @abstractmethod
+    def listar(self, carpeta: str) -> list[tuple[str, datetime]]:
+        """Módulo 107: todos los archivos bajo `carpeta` (en sus subcarpetas también), con su última modificación. Para
+        el barrido de lo que ya no señala ninguna fila (BarrerArchivosUseCase)."""
diff --git a/backend/asistente/infrastructure/storage/almacen_django.py b/backend/asistente/infrastructure/storage/almacen_django.py
--- a/backend/asistente/infrastructure/storage/almacen_django.py
+++ b/backend/asistente/infrastructure/storage/almacen_django.py
@@ -23,3 +23,14 @@ class AlmacenDjango(IAlmacenDeArchivos):
 
     def borrar(self, ruta):
         default_storage.delete(ruta)  # en S3 y en disco, sin error si ya no está
+
+    def listar(self, carpeta):
+        # listdir de Django: (carpetas, archivos) de UN nivel, en disco, en S3 (django-storages) y en memoria (tests)
+        try:
+            carpetas, archivos = default_storage.listdir(carpeta)
+        except FileNotFoundError:  # en disco, si nunca se ha guardado nada ahí
+            return []
+        encontrados = [(f"{carpeta}/{a}", default_storage.get_modified_time(f"{carpeta}/{a}")) for a in archivos]
+        for sub in carpetas:
+            encontrados += self.listar(f"{carpeta}/{sub}")
+        return encontrados
diff --git a/backend/asistente/tests/fakes/almacen_de_archivos_fake.py b/backend/asistente/tests/fakes/almacen_de_archivos_fake.py
--- a/backend/asistente/tests/fakes/almacen_de_archivos_fake.py
+++ b/backend/asistente/tests/fakes/almacen_de_archivos_fake.py
@@ -1,10 +1,15 @@
 # asistente/tests/fakes/almacen_de_archivos_fake.py — IAlmacenDeArchivos en memoria (módulo 97)
+from datetime import UTC, datetime
+
 from asistente.application.ports.i_almacen_de_archivos import IAlmacenDeArchivos
 
+ANTIGUO = datetime(2026, 1, 1, tzinfo=UTC)
+
 
 class AlmacenDeArchivosFake(IAlmacenDeArchivos):
     def __init__(self):
         self.archivos: dict[str, bytes] = {}
+        self.modificados: dict[str, datetime] = {}  # módulo 107: sin fecha, uno antiguo (el barrido lo puede borrar)
 
     def guardar(self, carpeta, contenido):
         ruta = f"{carpeta}/archivo-{len(self.archivos) + 1}"
@@ -19,3 +24,6 @@ class AlmacenDeArchivosFake(IAlmacenDeArchivos):
 
     def borrar(self, ruta):
         self.archivos.pop(ruta, None)
+
+    def listar(self, carpeta):
+        return [(r, self.modificados.get(r, ANTIGUO)) for r in self.archivos if r.startswith(f"{carpeta}/")]
```

En el *fake*, lo que no tiene fecha es antiguo: así los tests solo marcan el archivo "recién subido" (`modificados[...] = ahora`), que es el caso que el margen protege.

La tarea de Beat, su fábrica y su registro, como los de la retención:

```python
# asistente/infrastructure/tasks/barrer_archivos_task.py — adapter de entrada de Celery Beat (módulo 107)
from celery import shared_task

from asistente.infrastructure import container

BARRER = "asistente.tasks.barrer_archivos"


@shared_task(name=BARRER, ignore_result=True)
def barrer_archivos() -> None:
    container.barrer_archivos().ejecutar()
```

```diff
diff --git a/backend/asistente/infrastructure/container.py b/backend/asistente/infrastructure/container.py
--- a/backend/asistente/infrastructure/container.py
+++ b/backend/asistente/infrastructure/container.py
@@ -19,4 +19,5 @@ from asistente.application.asignar_plan_use_case.i_asignar_plan_use_case import
 from asistente.application.ayuda.buscador_de_ayuda import BuscadorDeAyuda
+from asistente.application.barrer_archivos_use_case.barrer_archivos_use_case import BarrerArchivosUseCase
 from asistente.application.borrar_documento_use_case.borrar_documento_use_case import BorrarDocumentoUseCase
@@ -181,4 +182,5 @@ from asistente.domain.vo.precio import Precio
 from asistente.infrastructure.ayuda.fuente_de_ayuda_en_disco import FuenteDeAyudaEnDisco
+from asistente.infrastructure.database.repositories.archivos_en_uso_orm import ArchivosEnUsoORM
 from asistente.infrastructure.database.repositories.carpeta_command_repository_orm import CarpetaCommandRepositoryORM
@@ -847,2 +849,6 @@ def purgar_conversaciones() -> PurgarConversacionesUseCase:
         dias=settings.ASISTENTE_RETENCION_DIAS,
     )
+
+
+def barrer_archivos() -> BarrerArchivosUseCase:
+    return BarrerArchivosUseCase(almacen=AlmacenDjango(), en_uso=ArchivosEnUsoORM(), reloj=RelojDjango())
diff --git a/backend/asistente/apps.py b/backend/asistente/apps.py
--- a/backend/asistente/apps.py
+++ b/backend/asistente/apps.py
@@ -12,6 +12,7 @@ class AsistenteConfig(AppConfig):
         from .infrastructure.tarifas import comprobar_precios  # noqa: F401 (un system check: se registra al importarlo)
         from .infrastructure.tasks import (
             analizar_mes_task,  # noqa: F401 (módulo 105)
+            barrer_archivos_task,  # noqa: F401 (módulo 107)
             compactar_conversacion_task,  # noqa: F401 (módulo 99)
             indexar_documento_task,  # noqa: F401 (módulo 100b)
             purgar_conversaciones_task,  # noqa: F401 (módulo 107)
diff --git a/backend/core/tests/test_arquitectura.py b/backend/core/tests/test_arquitectura.py
--- a/backend/core/tests/test_arquitectura.py
+++ b/backend/core/tests/test_arquitectura.py
@@ -18,4 +18,5 @@ CELERY = {
     "asistente.tasks.compactar_conversacion",  # módulo 99
     "asistente.tasks.purgar_conversaciones",  # módulo 107
+    "asistente.tasks.barrer_archivos",  # módulo 107
     "asistente.tasks.indexar_documento",  # módulo 100b
```

Su hora, en el `CELERY_BEAT_SCHEDULE` del §3.

- **El margen de un día**: el adjunto se sube antes de guardar su mensaje, y el CSV se exporta antes de ligarlo a la pregunta. Sin margen, un barrido que coincidiera con una pregunta en curso borraría su foto.
- **Solo lo que es de un hogar**: una ruta cuyo segundo trozo no es un número no la ha guardado el asistente, y no se toca (se avisa en el *log*).
- **Una consulta por hogar**, no por archivo. Con muchos hogares, el coste está en listar S3 (una petición por carpeta y página de mil): de noche, a las 4:45, después de la retención.
- **Los límites de tiempo, los de todas las tareas** (`CELERY_TASK_SOFT_TIME_LIMIT = 270`, `CELERY_TASK_TIME_LIMIT = 300`). La purga los aguanta: va por tandas confirmadas, así que un corte no pierde lo ya borrado y la noche siguiente sigue. El barrido, con muchos hogares, podría pasar de 270 s; entonces tocaría darle límites propios en su `@shared_task(…, soft_time_limit=…, time_limit=…)` o partirlo por tramos de hogares.

> ⚠️ **El resto de la app tiene el mismo hueco.** Los tickets, las importaciones y los informes (`FileField` en `tickets/<hogar>/`, `importaciones/<hogar>/`, `informes/<hogar>/`) tampoco se borran del almacenamiento cuando la cascada se lleva sus filas: Django no borra el archivo de un `FileField` al borrar la fila. El mismo barrido, con su `IArchivosEnUso` en cada módulo, lo cerraría.

---

## 3. Una cola para el asistente

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -177,8 +177,12 @@ CELERY_TASK_TIME_LIMIT = 300
 CELERY_TASK_SOFT_TIME_LIMIT = 270
 CELERY_TASK_DEFAULT_QUEUE = "default"
+# Módulo 107: el asistente, en su cola: un análisis de un minuto no espera detrás de una importación (ni al revés)
 CELERY_TASK_ROUTES = {
     "tickets.tasks.*": {"queue": "ocr"},
     "asistente.tasks.indexar_documento": {"queue": "ocr"},  # módulo 100b: extraer el texto (y OCR) de un documento
-}  # el resto (importaciones…) va a "default"
+    # El resto del asistente; indexar_documento sigue en "ocr": el nombre exacto gana al comodín
+    "asistente.tasks.*": {"queue": "asistente"},
+}
+# el resto (importaciones…) va a "default"
 # Tareas periódicas (módulo 78). Con el DatabaseScheduler de django-celery-beat se copian a la BD al
 # arrancar Beat y se pueden pausar desde el backoffice (módulo 79). Horas en CELERY_TIMEZONE (Europe/Madrid).
@@ -200,4 +204,12 @@ CELERY_BEAT_SCHEDULE = {
         "schedule": crontab(minute=45, hour=3),
     },
+    "purgar-conversaciones": {  # módulo 107: la retención del asistente
+        "task": "asistente.tasks.purgar_conversaciones",
+        "schedule": crontab(minute=15, hour=4),
+    },
+    "barrer-archivos-del-asistente": {  # módulo 107: lo que dejan en S3 un hogar o una cuenta borrados
+        "task": "asistente.tasks.barrer_archivos",
+        "schedule": crontab(minute=45, hour=4),
+    },
 }
 
@@ -519,4 +531,10 @@ ASISTENTE_MCP_SERVIDORES = env.json("ASISTENTE_MCP_SERVIDORES", default=[])
 # Lo que pueden ocupar, JUNTAS, las tools de fuera en cada llamada al modelo (estimados: las ~20 del chat suman unos 3.500)
 ASISTENTE_MCP_TOKENS_REMOTAS = env.int("ASISTENTE_MCP_TOKENS_REMOTAS", default=1500)
+# Módulo 107: el interruptor. false: el chat y el análisis contestan 503 y la interfaz lo dice (el resto de la app,
+# igual). Para un incidente de seguridad, un gasto que se dispara o un proveedor que cambia sus condiciones
+ASISTENTE_ACTIVO = env.bool("ASISTENTE_ACTIVO", default=True)
+# Módulo 107: la retención (RGPD). Las conversaciones que nadie toca en estos días se borran, con sus archivos. El
+# aviso de privacidad lo dice; quien quiera guardarlas más, las descarga en Markdown (97, §8.1)
+ASISTENTE_RETENCION_DIAS = env.int("ASISTENTE_RETENCION_DIAS", default=365)
 # Módulo 98: el proveedor, como lo nombran las convenciones GenAI de OpenTelemetry (gen_ai.provider.name)
 ASISTENTE_PROVEEDOR = env("ASISTENTE_PROVEEDOR", default="groq")
```

El análisis del mes (105) y la compactación (99) se encolaban en la cola por defecto; con la ruta nueva van a `asistente`, sin tocar quién los encola. Lo único que cambia en el programador del análisis es lo que dice su *docstring*:

```diff
diff --git a/backend/asistente/infrastructure/messaging/programador_de_analisis_celery.py b/backend/asistente/infrastructure/messaging/programador_de_analisis_celery.py
--- a/backend/asistente/infrastructure/messaging/programador_de_analisis_celery.py
+++ b/backend/asistente/infrastructure/messaging/programador_de_analisis_celery.py
@@ -9,5 +9,6 @@ ANALIZAR = "asistente.tasks.analizar_mes"
 
 class ProgramadorDeAnalisisCelery(IProgramadorDeAnalisis):
-    """En la cola por defecto, con on_commit y por su nombre, como la compactación (módulo 99)."""
+    """En la cola "asistente" (módulo 107: CELERY_TASK_ROUTES), con on_commit y por su nombre, como la compactación
+    (99)."""
 
     def programar(self, usuario_id, hogar_id, mes, tarea):
```

Y su *worker* en la VM, con su memoria y su `healthcheck` como los demás:

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -103,4 +103,16 @@ services:
         limits: { memory: 2g }
 
+  worker-asistente: # módulo 107: el análisis del mes y los resúmenes (cola "asistente"), aparte de los demás
+    <<: *backend
+    environment: { OTEL_SERVICE_NAME: gastos-worker-asistente }
+    depends_on: *tras-migrar
+    command: ["celery", "-A", "config", "worker", "-l", "info", "-Q", "asistente", "-c", "2", "-n", "asistente@%h"]
+    healthcheck:
+      <<: *celery-ping
+      test: ["CMD-SHELL", "celery -A config inspect ping -d asistente@$$HOSTNAME --timeout 10 || exit 1"]
+    deploy:
+      resources:
+        limits: { memory: 1g } # el modelo de embeddings no se carga aquí: solo el bucle y las llamadas al LLM
+
   beat: # UNO solo: informes del día 1 y limpieza nocturna (módulo 78)
     <<: *backend
```

Y el *relay* del 85, con más memoria. Es un proceso de Django entero, y con las apps de la Parte 7 (el asistente, MCP, el RAG) solo cargar Django con `prod.py` ya son unos 260 MB de RSS (*Resident Set Size*), por encima de su tope de 256 MB: moriría al arrancar (`OOMKilled`) y Docker lo reiniciaría en bucle. El *outbox* no pierde nada, pero no se publica ningún evento. Para medirlo, el RSS de `manage.py` tras `django.setup()`, con los ajustes de producción:

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -146,7 +146,9 @@ services:
     stop_grace_period: 40s # termina el lote en curso (el flush espera hasta 30 s a Kafka)
     deploy:
       resources:
-        limits: { memory: 256m }
+        # Es Django entero: con todas sus apps (el asistente incluido), solo cargarlo ya son unos 260 MB de RSS
+        # (medido: manage.py con prod.py, tras django.setup()), y en marcha, algo más. 512 MB deja margen
+        limits: { memory: 512m }
 
   kafka:
     image: apache/kafka:4.3.2
```

Y el *worker* nuevo, en las listas de servicios del despliegue (módulo 86): `SERVICIOS` de `infra/desplegar.sh` (los que arranca y actualiza) y, si hiciste el ejercicio 2 del 86, `APP` de `infra/staging-desde-produccion.sh` (los que para mientras restaura la copia). Un servicio que está en el *compose* pero no en esa lista no se arranca ni se actualiza en cada `up -d --no-deps`: el análisis del mes y los resúmenes se quedarían en la cola, o con la versión anterior.

```diff
diff --git a/infra/desplegar.sh b/infra/desplegar.sh
--- a/infra/desplegar.sh
+++ b/infra/desplegar.sh
@@ -24,1 +24,1 @@ EDGE="docker compose --project-directory ../edge -p gastos-edge -f ../edge/compose.edge.yaml"
-SERVICIOS="web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor"
+SERVICIOS="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor"  # 107: worker-asistente
diff --git a/infra/staging-desde-produccion.sh b/infra/staging-desde-produccion.sh
--- a/infra/staging-desde-produccion.sh
+++ b/infra/staging-desde-produccion.sh
@@ -11,1 +11,1 @@ trap 'rm -f "$COPIA"' EXIT
-APP="web worker worker-ocr beat tasks-worker relay estadisticas-api estadisticas-consumidor"
+APP="web worker worker-ocr worker-asistente beat tasks-worker relay estadisticas-api estadisticas-consumidor"
```

Dos de concurrencia: el análisis es casi todo esperar al modelo (E/S), y con la capa gratuita de Groq, más análisis a la vez solo agotan antes la cuota por minuto. En desarrollo, el *worker* de siempre escucha también esta cola (el README lo dice así):

```bash
uv run celery -A config worker -l info -Q default,ocr,asistente
```

---

## 4. El despliegue

Todo lo del módulo 86 sigue igual (la imagen en GHCR, el `.env` de la VM escrito por el *workflow* desde `infra/entornos/` y los secretos de SOPS, Vercel delante de `/api`). Lo que añade la Parte 7:

| Qué | Dónde | Módulo |
|---|---|---|
| Ajustes del asistente (modelos, interruptor, retención) | `infra/entornos/produccion.env` y `staging.env` | 107 |
| Claves de Groq y Anthropic, contraseña del rol SQL, servidores MCP | `infra/secretos/<entorno>.env` (SOPS) | 107 |
| El modelo de *embeddings*, en la imagen | `backend/Dockerfile` | 100 |
| Indexar la ayuda y crear el rol SQL al migrar | el servicio `migrate` de `compose.prod.yaml` | 100 y 101 |
| `/.well-known/oauth-protected-resource` | `frontend/vercel.json` e `infra/Caddyfile` | 104 |
| El *worker* del asistente | `compose.prod.yaml` | 107 |
| El panel y las alertas | `infra/observabilidad/grafana/` | 98 |

```diff
diff --git a/infra/entornos/produccion.env b/infra/entornos/produccion.env
--- a/infra/entornos/produccion.env
+++ b/infra/entornos/produccion.env
@@ -66,2 +66,12 @@ GRAFANA_CLOUD_OTLP_ENDPOINT=https://otlp-gateway-prod-eu-west-2.grafana.net/otlp
 GRAFANA_CLOUD_INSTANCE_ID=
 GRAFANA_TRAZA_URL=
+
+# ── Asistente (Parte 7, módulo 107). Las claves, en infra/secretos/ ──
+# El interruptor: false y "docker compose up -d" (segundos); el chat dice que no está y el resto sigue igual
+ASISTENTE_ACTIVO=true
+ASISTENTE_MODELO=openai/gpt-oss-120b
+ASISTENTE_MODELOS_RESERVA=openai/gpt-oss-20b
+ASISTENTE_MODELO_AUXILIAR=openai/gpt-oss-20b
+# RGPD: los días sin tocarla tras los que se borra una conversación (con sus archivos). Lo dice el aviso de privacidad
+ASISTENTE_RETENCION_DIAS=365
+ASISTENTE_TEXT_TO_SQL=false
diff --git a/infra/secretos/plantilla.env b/infra/secretos/plantilla.env
--- a/infra/secretos/plantilla.env
+++ b/infra/secretos/plantilla.env
@@ -44,4 +44,14 @@ SENTRY_DSN=
 GRAFANA_CLOUD_TOKEN=
 
+# ── Asistente (Parte 7, módulo 107) ──
+# Groq (console.groq.com/keys). Una clave por entorno: si se filtra la de staging, producción sigue
+GROQ_API_KEY=
+# Módulo 106 (opcional): Anthropic, solo si algún modelo de la cadena es "claude-…"
+ANTHROPIC_API_KEY=
+# Módulo 101: la contraseña del rol de solo lectura del text-to-SQL (vacía: consultar_sql apagada)
+ASISTENTE_SQL_PASSWORD=
+# Módulo 104: los servidores MCP de otros, con SU token: [{"nombre", "url", "token", "aprobadas": {tool: huella}}]
+ASISTENTE_MCP_SERVIDORES=[]
+
 # Módulo 86b: lo comparten la API y la Lambda de los tickets (firma de sus peticiones). openssl rand -hex 32
 TICKETS_LAMBDA_SECRETO=
```

> 💡 **Una clave por entorno.** Si se filtra la de *staging* (que usa más gente, y con datos anonimizados), producción sigue. En Groq, cada clave es de una organización: con dos organizaciones, cada entorno tiene además su propia cuota.

La imagen de producción del `107 ejercicios`, construida (`docker build -t gastos-backend backend`) con el modelo de *embeddings* dentro y ejecutada sin red:

| Qué | Medido |
|---|---|
| Tamaño (capas sin comprimir) | 1,18 GB; el modelo, 252 MB |
| Lo que descarga la VM al desplegar (comprimido) | 470 MiB |
| Arrancar con `--network none` hasta que `/health/live/` contesta | unos 8 s (el modelo se carga en la primera búsqueda: 1,5 s) |
| `evaluar_ayuda --sin-llm` sin salida a internet (red `--internal`, solo la base de datos) | La misma salida que en el módulo 100 |

Los 470 MiB son el primer despliegue. Con las capas del módulo 100 (dependencias, modelo y código, en ese orden), una versión que solo cambia código descarga solo la capa del código.

> 💡 **Sin red al arrancar es la prueba buena.** Con red, un contenedor puede estar descargando el modelo sin que nadie lo vea. Sin red, si el modelo no estuviera dentro, la búsqueda se quedaría en texto y `evaluar_ayuda` no tendría fila `híbrida`. La misma prueba sirve para cualquier cosa que se supone "dentro de la imagen".

### El *runbook*, con el asistente

El *runbook* del despliegue (`docs/runbook.md`, módulos 67 y 86) dice qué hacer cuando algo falla a las tres de la mañana. El asistente añade cuatro casos, cada uno con sus comandos (`dc` es el alias de `docker compose -f compose.prod.yaml` del 67):

````markdown
## El asistente (módulos 93-107)

Lo primero, siempre: cómo está. El panel "Gastos · asistente" de Grafana, y desde el servidor:

```bash
curl -fsS -H "Authorization: Bearer …" https://api.gastos.tudominio.com/api/v1/hogares/1/asistente/estado/   # activo, motivo
```

### El proveedor cae (Groq o Anthropic)

Síntoma: el panel "Llamadas al modelo que fallan" en rojo, o la alerta de la reserva contestando (98). No hay que hacer nada para que la app siga: con los circuitos abiertos, el asistente contesta 503 y el resto de Gastos funciona igual (107). Los circuitos (94) vuelven a probar cada 2 minutos.

1. Mira la página de estado del proveedor (status.groq.com, status.anthropic.com) y los errores: `dc logs --since 15m worker-asistente web | grep -i "llm\|circuito"`.
2. Si va para largo y hay clave del otro proveedor: un modelo suyo de reserva (`ASISTENTE_MODELOS_RESERVA` en `infra/entornos/produccion.env`, por ejemplo `claude-haiku-5-5`), commit y desplegar. Ojo: el auxiliar y el clasificador de inyecciones siguen en Groq (106, §7).
3. Al volver, nada: los circuitos se cierran solos con la primera llamada que va bien.

### El coste se dispara

Síntoma: la alerta de coste por hora (98).

```bash
dc exec web python manage.py coste_asistente                    # el mes, por hogar: ¿un hogar en bucle? (por canal, con el ejercicio 1 del 98)
dc exec web python manage.py plan_asistente --hogar 42 basico   # ese hogar, a la cuota más baja, si abusa
```

Si no se sabe de dónde viene, apagarlo: `ASISTENTE_ACTIVO=false` en `infra/entornos/produccion.env`, commit y desplegar. Las cuotas (98) ya cortan a cada persona y a cada hogar; un gasto que se dispara con las cuotas en su sitio suele ser un modelo sin precio (el *system check* `asistente.E001` no deja arrancar) o un cambio de precios del proveedor: revisa `ASISTENTE_PRECIOS` contra su página.

### Una inyección nueva (un concepto o un ticket con instrucciones que pasan)

1. **Apagar**: `ASISTENTE_ACTIVO=false`, commit y desplegar. Apaga también el servidor MCP y el análisis del mes.
2. Buscar el texto: los 👎 de la cola (`dc exec web python manage.py valoraciones`) y los avisos del clasificador en el log (`"Posible prompt injection"`, sin el texto: el origen y la puntuación dicen qué *tool*).
3. Convertirlo en un caso del golden set (103, reescrito sobre la casa de los tests) y en un caso de `probar_detector` (102); arreglar (el *prompt*, la *tool*, el umbral); desplegar.
4. `ASISTENTE_ACTIVO=true`, commit y desplegar.

### Rotar la clave de Groq o de Anthropic

Si se ha filtrado o toca rotarla. Sin cortes: los dos proveedores admiten dos claves activas a la vez.

1. Crear la nueva en la consola del proveedor (con su límite de gasto). No borrar aún la vieja.
2. En tu máquina, `sops edit infra/secretos/produccion.env`: la nueva en `GROQ_API_KEY` (o `ANTHROPIC_API_KEY`). Commit y PR. Nunca en un *commit* en claro, en un *log* ni en un *cassette*.
3. Desplegar: el `.env` se regenera y `desplegar.sh` recrea `web`, `worker-asistente` y los demás con la nueva.
4. Comprobar que contesta (el estado, una pregunta en el chat) y **revocar la vieja** en la consola. Si se filtró, revócala ya en el paso 1: unos minutos de 503 son mejores que una clave ajena gastando a tu nombre.

Staging tiene su propia clave (`infra/secretos/staging.env`), con su límite de gasto: se rota igual y por separado.
````

Apagar con `ASISTENTE_ACTIVO` exige un despliegue (minutos). El ejercicio 1 añade un apagado sin reiniciar (`manage.py interruptor_asistente apagar`), que es el que querrás en una inyección de madrugada; con él, el paso 1 de esos dos casos es ese comando.

### Staging, sin las conversaciones de nadie

`anonimizar` (módulo 86, ejercicio 2) prepara staging a partir de una copia de producción. La Parte 7 añade datos muy personales: lo que cada persona habla con el asistente, lo que el asistente recuerda de ella y los documentos de su hogar (contratos, facturas). El comando los **borra** (conversaciones, mensajes, propuestas, valoraciones, recuerdos, gráficos fijados, documentos y sus trozos) y deja los consumos (tokens y coste), que no identifican a nadie y sirven para probar las cuotas. No hace falta acordarse: `test_cada_modelo_con_texto_esta_clasificado` (módulo 86) falla si un modelo nuevo con texto no está en `TRATADOS` ni en `SIN_DATOS_PERSONALES`. Así, el próximo modelo que alguien añada no llegará a staging sin que se decida qué hacer con él.

---

## 5. Límites y costes, con números

Los del laboratorio del §0, con `gpt-oss-120b`: **unos 5.500 *tokens* de entrada y 250 de salida por pregunta, un 25 % de la entrada desde la caché de Groq, una décima de céntimo**. Con eso:

| Límite | Dónde | Con estos números |
|---|---|---|
| Cuota por persona y día (plan básico) | `ASISTENTE_PLANES` (98) | 80.000 *tokens*: unas 14 preguntas |
| Cuota por hogar y mes (plan básico) | `ASISTENTE_PLANES` (98) | 0,50 $: unas 570 preguntas |
| *Tokens* por pregunta | `ASISTENTE_TOKENS_POR_PREGUNTA` (94) | 10.000: una pregunta de 3 vueltas cabe |
| Vueltas por pregunta | `Limites.max_iteraciones` (94) | 6 |
| Segundos por pregunta | `ASISTENTE_SEGUNDOS_POR_PREGUNTA` (94) | 60 |
| *Tokens* por análisis del mes | `ASISTENTE_ANALISIS_MAX_TOKENS` (105) | 60.000: unas 10 preguntas |
| Peticiones por minuto | *throttle* `asistente` (97) | 20 |
| Llamadas MCP por minuto | `ASISTENTE_MCP_LLAMADAS_POR_MINUTO` (104) | 60 |
| Coste por hora (alerta) | `reglas.yaml` (98) | 0,50 $/h: 570 preguntas en una hora |

En la práctica, con unos 3.000 *tokens* por vuelta, corta antes `ASISTENTE_TOKENS_POR_PREGUNTA` que las 6 vueltas: tras la cuarta ya se ha pasado de 10.000, y la quinta va sin *tools*. Las vueltas son la red para un modelo que encadena *tool calls* baratas.

Y lo que limita **el proveedor**, que manda sobre todo lo anterior. La capa gratuita de Groq limita *tokens* por minuto y por día **por modelo y por organización**: Qwen admite 8.000 *tokens* por minuto (y solo 1.000 de salida), y cada llamada de las *evals* del 103 le lleva unos 4.000 de entrada: para grabarlas hay que dejar una pausa entre llamada y llamada (`PAUSA`). En producción, una cuenta de pago (o varias organizaciones, una por entorno) y la reserva (94) con modelos que tengan cuotas distintas.

---

## 6. Observabilidad

Ya está del 98: trazas y métricas con las convenciones GenAI de OpenTelemetry, el libro de cuentas, el panel "Gastos · asistente" y cuatro alertas (coste por hora, la reserva contestando, el primer trozo que tarda, hogares sin cuota). Lo que añaden los módulos siguientes:

| Señal | Qué dice | Módulo |
|---|---|---|
| `gastos.asistente.inyecciones` | Textos retirados por el clasificador, por origen | 102 |
| Las *evals* semanales (`evals.yml`) | Si el proveedor ha cambiado algo | 103 |
| `gastos.asistente.mcp.llamadas` | Qué clientes usan el servidor MCP, qué *tools* y cómo acaban | 104 |
| `gen_ai.provider.name` | Groq o Anthropic, por separado | 106 |
| La disponibilidad (`activo`, `sin_modelos`) | Si se puede preguntar | Ejercicio 3 |

Y lo que **no** va a ninguna señal: el texto de las preguntas, las respuestas y los resultados de las *tools* (módulos 98 y 102). Para depurar una respuesta concreta, la conversación está en la base de datos, con los permisos de la app.

---

## 7. Privacidad

Lo que el asistente trata, dónde y cuánto tiempo:

| Dato | Dónde | Cuánto tiempo | Quién lo ve o lo borra |
|---|---|---|---|
| Preguntas, respuestas, resultados de *tools* | PostgreSQL (conversaciones) | `ASISTENTE_RETENCION_DIAS` sin tocarla | La persona: lo borra ella o la retención |
| Fotos y PDF adjuntos, CSV exportados | El almacenamiento (S3/R2) | Lo mismo que su conversación; si se borra el hogar o la cuenta, hasta el barrido de esa noche (§2.1) | Igual |
| Recuerdos (99) | PostgreSQL | Hasta que la persona los olvida | La persona, en su pantalla |
| Documentos del hogar (100b): el archivo (contratos, facturas, garantías), su texto por OCR, sus trozos y sus *embeddings* | PostgreSQL (trozos y vectores) y el almacenamiento (el archivo) | Hasta que quien lo subió (o un administrador, si es del hogar) lo borra: no caducan, porque guardarlos es para lo que sirven. Los trozos se borran con el documento; los privados, también al salir del hogar o borrar la cuenta (100b); el archivo, con el barrido (§2.1) si quedara suelto | Los del hogar, sus miembros; los privados, solo quien los subió (ni el administrador). Su texto llega al proveedor cuando una pregunta los cita |
| Valoraciones 👍/👎 y su comentario (103) | PostgreSQL | Lo mismo que su respuesta: se borran con la conversación | La persona; quien tiene acceso al servidor (`manage.py valoraciones`, que deja en los *logs* quién la ha mirado) lee la respuesta con 👎 y su pregunta, nada más, y en el golden set entra reescrita, sin datos suyos |
| Libro de cuentas (98) | PostgreSQL | Lo que la facturación necesite | Sin contenido: *tokens*, coste, modelo |
| Lo que se manda al modelo | Groq (y Anthropic, si se usa) | Lo que diga su contrato | El encargado del tratamiento |
| Trazas, métricas, *logs* | Grafana Cloud | Su retención | Sin contenido |

Lo que hay que hacer fuera del código, y que el código no puede sustituir:

- **El aviso de privacidad** dice que hay un asistente, qué datos le llegan (los del hogar que piden las *tools*, y lo que la persona escriba o adjunte), a qué proveedor y con qué plazo se borran.
- **Un contrato de encargado del tratamiento** (DPA, artículo 28 del RGPD) con cada proveedor de modelos, y comprobar en sus condiciones si guardan las peticiones y si las usan para entrenar.
- **Dónde se procesan**: una transferencia fuera del Espacio Económico Europeo necesita su base legal (cláusulas contractuales tipo, una decisión de adecuación).
- **Los derechos de la persona**: acceso y portabilidad (la descarga en Markdown del 97 y el ejercicio 2), supresión (borrar una conversación, olvidar un recuerdo, darse de baja), y saber que habla con una máquina.
- **Las copias de seguridad** (módulos 67 y 86): lo borrado sigue en los volcados de PostgreSQL hasta que caducan, 30 días (`rclone delete --min-age 30d` en `infra/backup.sh`). El aviso de privacidad lo dice, y restaurar una copia es volver a borrar lo que se suprimió después (la retención y el barrido lo hacen solos la noche siguiente; lo borrado a mano, no: hay que apuntarlo).

> ⚠️ **Esto no es asesoramiento legal.** Es la lista de lo que un equipo técnico tiene que tener preparado para la conversación con quien lleve la protección de datos.

---

## 8. La lista de comprobación

Antes de encender el asistente para gente de verdad. Cada línea, con el módulo donde se resolvió:

**Funciona**
- [ ] El golden set pasa la puerta con el modelo de producción, y la línea base está actualizada (103).
- [ ] Las *evals* semanales en vivo están programadas y alguien recibe el aviso si fallan (103).
- [ ] Alguien revisa la cola de 👎 cada semana, y cada fallo confirmado acaba en el golden set (103).
- [ ] Los *prompts* publicados tienen su versión y su huella (96).
- [ ] La reserva tiene modelos con cuotas distintas, y cada uno su *circuit breaker* (94).

**Es seguro**
- [ ] El agente solo lee; los cambios son propuestas que confirma la persona, con su rol (97).
- [ ] Lo de terceros pasa por el clasificador y la procedencia bloquea guardar tras leerlo (102).
- [ ] Las respuestas salen sin enlaces, imágenes ni URLs (102).
- [ ] El red team pasa con el modelo que obedece todo (102).
- [ ] El text-to-SQL, si se enciende, con su rol, RLS y límites (101).
- [ ] El servidor MCP solo acepta tokens para su recurso, con *scope* y rol (104); las *tools* de fuera, aprobadas con huella y dentro de su presupuesto (104); el contrato público, al día (104).
- [ ] Las claves, cifradas y una por entorno; ninguna en *cassettes*, *logs* ni trazas (86, 93, 106).

**Cuesta lo previsto**
- [ ] Cuotas por plan, por persona y por hogar (98).
- [ ] Límites por pregunta: vueltas, segundos, *tokens* (94).
- [ ] La alerta de coste por hora, probada (98).
- [ ] El libro de cuentas cuadra con la factura del proveedor del primer mes (98, 106).

**Se puede operar**
- [ ] El interruptor, probado en *staging* (107).
- [ ] La degradación sin modelos, probada abriendo los circuitos (107).
- [ ] El panel del asistente y las alertas, con alguien que las recibe (98).
- [ ] El *worker* del asistente con su cola, su memoria y su `healthcheck` (107).
- [ ] El *relay* con 512 MB (107): Django entero, con el asistente, ya ocupa unos 260 MB al cargarse.
- [ ] El modelo de *embeddings* dentro de la imagen; la ayuda, indexada al desplegar (100).
- [ ] El *runbook* (`docs/runbook.md`, "El asistente", §4) dice qué hacer si: el proveedor cae, el coste se dispara, aparece una inyección nueva, y cómo rotar la clave de Groq o de Anthropic. Cada entrada con sus comandos (`coste_asistente`, `plan_asistente`, `valoraciones`, y el interruptor), probados en *staging*.

**Respeta a la gente**
- [ ] El aviso de privacidad, con el proveedor, los datos y los plazos (107).
- [ ] Contrato de encargado del tratamiento con cada proveedor (107).
- [ ] La retención, programada y probada (107).
- [ ] Borrar una conversación borra sus archivos (97); borrar un hogar o una cuenta, el barrido de esa noche (107).
- [ ] La persona puede descargar y borrar lo suyo (97, 99, ejercicio 2).
- [ ] La interfaz dice que es un asistente automático y que puede equivocarse (107).

---

## 9. Los tests

Los tests del 107 comparten el modelo falso del chat (módulo 97) y una clave cualquiera: van de los otros motivos, y el de la clave que falta la vacía él mismo.

```python
# backend/asistente/tests/produccion/conftest.py
"""El modelo falso de la API del chat (módulo 97), para los tests del 107, y una clave cualquiera."""

import pytest

from asistente.tests.infrastructure.api.v1.conftest import llm  # noqa: F401


@pytest.fixture(autouse=True)
def con_clave(settings):
    """Ninguna llamada sale (no hay modelo real): estos tests van de los OTROS motivos (apagado, sin modelos). El de la
    clave que falta la vacía él mismo."""
    settings.GROQ_API_KEY = "clave"
```

```python
# backend/asistente/tests/produccion/test_produccion.py
"""Módulo 107: el interruptor y la degradación (503 y lo que ve la interfaz), y la retención de las conversaciones."""

import uuid
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from asistente.application.purgar_conversaciones_use_case.purgar_conversaciones_use_case import (
    PurgarConversacionesUseCase,
)
from asistente.domain.bo.conversacion import Conversacion
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.mensaje_de_conversacion import MensajeDeConversacion
from asistente.infrastructure import container
from asistente.infrastructure.database.models.conversacion_model import Conversacion as ConversacionModel
from asistente.infrastructure.database.repositories.conversacion_command_repository_orm import (
    ConversacionCommandRepositoryORM,
)
from asistente.tests.fakes.almacen_de_archivos_fake import AlmacenDeArchivosFake
from asistente.tests.infrastructure.api.v1.test_api_chat import url
from core.infrastructure.clock.reloj_django import RelojDjango
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def circuitos_cerrados():
    cache.clear()


def test_apagado_el_chat_y_el_analisis_contestan_503_y_la_interfaz_lo_sabe(casa, cliente, llm, settings):
    ana, hogar = casa
    assert cliente(ana).get(url(hogar, "estado")).json() == {"activo": True, "motivo": "", "mensaje": ""}
    settings.ASISTENTE_ACTIVO = False
    estado = cliente(ana).get(url(hogar, "estado")).json()
    assert (estado["activo"], estado["motivo"]) == (False, "apagado")
    assert "desactivado" in estado["mensaje"]
    conversacion = cliente(ana).post(url(hogar), {}, format="json").json()["conversacion"]["id"]
    r = cliente(ana).post(url(hogar, "conversaciones", conversacion, "preguntar"), {"texto": "¿Cuánto?"}, format="json")
    assert (r.status_code, r.json()["type"].rsplit("/", 1)[-1]) == (503, "asistente_no_disponible")
    assert cliente(ana).post(url(hogar, "analisis"), {"tarea": str(uuid.uuid4())}).status_code == 503
    assert llm.peticiones == []  # ni una llamada al modelo


def test_sin_ningun_modelo_disponible_tambien(casa, cliente, settings):
    ana, hogar = casa
    settings.ASISTENTE_MODELO, settings.ASISTENTE_MODELOS_RESERVA = "a", ["b"]
    container._circuito("a").abrir(60)
    r = cliente(ana).get(url(hogar, "estado"))
    assert r.json()["activo"] is True, r.json()  # queda la reserva
    container._circuito("b").abrir(60)
    assert cliente(ana).get(url(hogar, "estado")).json()["motivo"] == "sin_modelos"


def test_sin_clave_503_con_un_mensaje_corto_y_el_detalle_solo_en_el_log(casa, cliente, settings, caplog):
    """Sin el estado, la pregunta empezaría (el 200 ya enviado) y reventaría al crear el cliente del modelo."""
    ana, hogar = casa
    settings.GROQ_API_KEY = ""
    settings.ASISTENTE_MODELO, settings.ASISTENTE_MODELOS_RESERVA = "openai/gpt-oss-120b", ["openai/gpt-oss-20b"]
    estado = cliente(ana).get(url(hogar, "estado")).json()
    assert (estado["activo"], estado["motivo"]) == (False, "sin_configurar")
    assert "falta configuración" in estado["mensaje"]
    conversacion = cliente(ana).post(url(hogar), {}, format="json").json()["conversacion"]["id"]
    r = cliente(ana).post(url(hogar, "conversaciones", conversacion, "preguntar"), {"texto": "¿Cuánto?"}, format="json")
    assert (r.status_code, r.json()["type"].rsplit("/", 1)[-1]) == (503, "asistente_no_disponible")
    # Quien usa la app no ve qué falta; quien la opera, sí (en el log)
    assert "GROQ_API_KEY" not in estado["mensaje"] + r.content.decode()
    assert "falta GROQ_API_KEY para openai/gpt-oss-120b" in caplog.text
    assert caplog.text.count("Asistente sin configurar") == 1  # dos consultas del estado, un solo aviso (cada 5 min)


def test_claude_de_principal_sin_clave_de_groq_es_sin_configurar_si_el_auxiliar_o_el_clasificador_son_de_groq(
    casa, cliente, settings, caplog
):
    # Con Claude de principal (106) y sin reserva, el auxiliar y el clasificador siguen en Groq si no se cambian
    ana, hogar = casa
    settings.GROQ_API_KEY, settings.ANTHROPIC_API_KEY = "", "clave"
    settings.ASISTENTE_MODELO, settings.ASISTENTE_MODELOS_RESERVA = "claude-sonnet-5-5", []
    settings.ASISTENTE_MODELO_AUXILIAR = "openai/gpt-oss-20b"
    settings.ASISTENTE_DETECTOR_INYECCION = "meta-llama/llama-prompt-guard-2-86m"
    assert cliente(ana).get(url(hogar, "estado")).json()["motivo"] == "sin_configurar"
    assert "falta GROQ_API_KEY para openai/gpt-oss-20b" in caplog.text
    assert "falta GROQ_API_KEY para meta-llama/llama-prompt-guard-2-86m" in caplog.text

    # Todo en Claude y sin clasificador (una decisión explícita): ya no hace falta la de Groq
    settings.ASISTENTE_MODELO_AUXILIAR, settings.ASISTENTE_DETECTOR_INYECCION = "claude-haiku-5-5", ""
    assert cliente(ana).get(url(hogar, "estado")).json()["activo"] is True


def conversacion_de(usuario, hogar, hace_dias: int, almacen: AlmacenDeArchivosFake) -> int:
    repo = ConversacionCommandRepositoryORM()
    c = Conversacion(usuario.pk, hogar.pk)
    repo.guardar(c)
    foto = almacen.guardar(f"asistente/{hogar.pk}", b"jpg")
    repo.anadir(c.id, [MensajeDeConversacion(Mensaje.usuario("¿Y esto?"), visible=True, adjunto=foto)])
    ConversacionModel.objects.filter(pk=c.id).update(actualizado=timezone.now() - timedelta(days=hace_dias))
    return c.id


def test_la_retencion_borra_las_que_nadie_toca_con_sus_archivos(casa):
    ana, hogar = casa
    almacen = AlmacenDeArchivosFake()
    vieja = conversacion_de(ana, hogar, 400, almacen)
    reciente = conversacion_de(ana, hogar, 30, almacen)
    purgar = PurgarConversacionesUseCase(
        conversaciones=ConversacionCommandRepositoryORM(),
        almacen=almacen,
        reloj=RelojDjango(),
        uow=UnidadDeTrabajoDjango(),
        dias=365,
    )
    assert purgar.ejecutar() == 1
    assert list(ConversacionModel.objects.values_list("pk", flat=True)) == [reciente]
    assert len(almacen.archivos) == 1  # la foto de la reciente
    assert purgar.ejecutar() == 0
    assert vieja not in ConversacionModel.objects.values_list("pk", flat=True)


def test_el_barrido_borra_lo_que_dejan_un_hogar_y_una_cuenta_borrados(casa):
    """La cascada se lleva las filas, no los archivos. El barrido borra lo que ya no señala nada (y nada más)."""
    from asistente.application.barrer_archivos_use_case.barrer_archivos_use_case import BarrerArchivosUseCase
    from asistente.infrastructure.database.models.documento_del_hogar_model import DocumentoDelHogar
    from asistente.infrastructure.database.repositories.archivos_en_uso_orm import ArchivosEnUsoORM
    from conftest import MembresiaFactory, UsuarioFactory

    ana, hogar = casa
    almacen = AlmacenDeArchivosFake()
    conversacion_de(ana, hogar, 0, almacen)  # la foto de Ana: en uso
    contrato = almacen.guardar(f"documentos/{hogar.pk}", b"%PDF")  # un documento del hogar: en uso
    DocumentoDelHogar.objects.create(
        hogar=hogar,
        nombre="contrato.pdf",
        tipo="contrato",
        formato="pdf",
        visibilidad="hogar",
        ruta=contrato,
        huella="0" * 64,
        tamano=4,
        estado="indexado",
        creado=timezone.now(),
    )
    de_ana = set(almacen.archivos)
    luis = UsuarioFactory(email="luis@example.com")
    MembresiaFactory(hogar=hogar, usuario=luis, rol="miembro")
    conversacion_de(luis, hogar, 0, almacen)
    (foto_de_luis,) = set(almacen.archivos) - de_ana
    luis.delete()  # se da de baja: su conversación, en cascada; su foto se queda
    de_otro_hogar = almacen.guardar("asistente/999999/exportaciones", b"csv")  # un hogar ya borrado
    recien_subido = almacen.guardar(f"asistente/{hogar.pk}", b"jpg")  # aún sin su mensaje: no se toca
    almacen.modificados[recien_subido] = timezone.now()
    ajeno = almacen.guardar("asistente/plantillas", b"?")  # no es de un hogar: tampoco

    barrer = BarrerArchivosUseCase(almacen=almacen, en_uso=ArchivosEnUsoORM(), reloj=RelojDjango())

    assert barrer.ejecutar() == 2
    assert foto_de_luis not in almacen.archivos and de_otro_hogar not in almacen.archivos
    assert set(almacen.archivos) == de_ana | {recien_subido, ajeno}
    assert barrer.ejecutar() == 0


def test_el_almacen_lista_las_subcarpetas_con_su_fecha():
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    from asistente.infrastructure.storage.almacen_django import AlmacenDjango

    carpeta = f"asistente/{uuid.uuid4().int % 10**9}"
    foto = AlmacenDjango().guardar(carpeta, b"jpg")
    csv = AlmacenDjango().guardar(f"{carpeta}/exportaciones", b"csv")
    default_storage.save("tickets/1/otro.jpg", ContentFile(b"x"))  # otra carpeta: fuera
    listado = dict(AlmacenDjango().listar(carpeta))
    assert set(listado) == {foto, csv} and all(f <= timezone.now() for f in listado.values())
    assert AlmacenDjango().listar("asistente/no-existe") == []


def test_la_retencion_se_programa_cada_noche_en_la_cola_del_asistente(settings):
    tarea = settings.CELERY_BEAT_SCHEDULE["purgar-conversaciones"]["task"]
    assert tarea == "asistente.tasks.purgar_conversaciones"
    barrido = settings.CELERY_BEAT_SCHEDULE["barrer-archivos-del-asistente"]
    assert barrido["task"] == "asistente.tasks.barrer_archivos"
    assert settings.CELERY_TASK_ROUTES["asistente.tasks.*"] == {"queue": "asistente"}


@pytest.mark.django_db(transaction=True)  # el servidor MCP consulta en su propio hilo: tiene que ver los datos
def test_apagado_el_servidor_mcp_tambien_contesta_503(casa, settings):
    """El interruptor es para un incidente: lo que el asistente ofrece a otros clientes (sus tools por MCP), también
    fuera. El Protected Resource Metadata sigue (no da datos). Sin modelos, en cambio, las tools sí sirven."""
    from asistente.tests.mcp.conftest import mcp, token
    from oauth.tests.infrastructure.flujo import registrar

    registrar()  # gastos-cli
    ana, hogar = casa
    t = token(ana)
    llamada = {"name": "resumen_mes", "arguments": {"hogar": hogar.pk, "mes": "2026-09"}}
    settings.ASISTENTE_ACTIVO = False
    r = mcp("tools/call", llamada, token=t)
    assert r.status_code == 503 and "desactivado" in r.json()["detail"] and r.headers["Retry-After"] == "300"
    assert mcp("", ruta="/.well-known/oauth-protected-resource/api/mcp", get=True).status_code == 200
    settings.ASISTENTE_ACTIVO = True
    assert mcp("tools/call", llamada, token=t).status_code == 200
```

Y en E2E, el interruptor de verdad: una vista de E2E lo apaga en el proceso de `runserver` (en producción es una variable de entorno y un reinicio):

```python
# backend/config/urls_e2e.py (extracto)
def apagar_asistente(request):
    """Módulo 107: POST apaga el asistente (el interruptor, ASISTENTE_ACTIVO) en este proceso; DELETE lo enciende. En
    producción es una variable de entorno y un reinicio; aquí, un proceso de runserver."""
    settings.ASISTENTE_ACTIVO = request.method != "POST"
    return JsonResponse({"activo": settings.ASISTENTE_ACTIVO})
```

```typescript
// frontend/e2e/asistente.spec.ts (extracto)
test('apagado: el chat lo dice y no deja escribir; el resto de la app, igual', async ({
  page,
  request,
}) => {
  await request.post('http://localhost:8000/e2e/asistente/apagar');
  try {
    await abrirAsistente(page);
    await expect(page.getByRole('alert')).toContainText(
      'El asistente está desactivado por mantenimiento',
    );
    await expect(page.getByRole('textbox', { name: 'Pregunta' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Analizar el mes' })).toHaveCount(0);
    await page.getByRole('link', { name: 'Movimientos' }).click();
    await expect(page.getByRole('searchbox', { name: 'Buscar' })).toBeVisible();
  } finally {
    await request.delete('http://localhost:8000/e2e/asistente/apagar');
  }
});
```

---

## 10. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| Apagarlo exige reiniciar | Segundos con `docker compose up -d` | Sin reiniciar (ejercicio 1) |
| No saber que está caído | Las alertas de la reserva y el primer trozo (98) | Una métrica de disponibilidad y su alerta (ejercicio 3) |
| Derecho de acceso | La descarga en Markdown de una conversación (97) | Todo lo suyo de una vez (ejercicio 2) |
| La retención borra algo que se quería guardar | Cuenta desde la última vez que se tocó | Avisar unos días antes (por correo, módulo 76) |
| Archivos huérfanos (de antes, o de un borrado que falló) | El barrido de cada noche (§2.1) | — |
| Un hogar que se borra, o una cuenta | Sus conversaciones, en cascada; sus archivos, el barrido | Los tickets, importaciones e informes tienen el mismo hueco (§2.1) |
| Un proveedor que cambia precios o condiciones | Precios en ajustes, con fecha | Revisarlos al renovar el contrato |
| Las evals contra la capa gratuita | Pausas y casos que fallan por separado | Una cuenta de pago para las semanales |

Dos decisiones para defender:

- **¿Por qué un 503 y no una respuesta en el chat diciendo "no estoy"?** Porque un 503 es lo que es: la API no puede atender eso ahora. Lo entienden un balanceador, un cliente MCP, una alerta de errores y la interfaz (que lo pinta como quiera). Una respuesta "normal" con ese texto se guardaría en la conversación, contaría como pregunta y escondería el problema en las métricas.
- **¿Por qué la retención borra y no anonimiza?** Porque anonimizar texto libre no es fiable: una pregunta como "¿cuánto le pagamos a Lucía en septiembre?" lleva datos personales que ningún filtro detecta del todo. Lo que interesa conservar sin contenido (cuánto se usa, cuánto cuesta, qué *tools*) ya está en el libro de cuentas y en las métricas.

---

## 11. Lo que se comprobó

Todo con el código de los *commits* `107` y `107 ejercicios` (y sus arreglos, que el texto incluye), el 30 y el 31 de octubre y el 1 de noviembre de 2026:

- `uv run pytest`: todos los tests de *backend* en verde (4 se saltan: 1 sin Kafka, el de Groq del 100b sin su *cassette* y los 2 de Claude sin clave). `npx ng test` y Playwright, también en verde, con el E2E del interruptor.
- El interruptor de punta a punta en E2E, y la degradación con los circuitos abiertos en los tests.
- `docker compose -f compose.prod.yaml config` con el *worker* nuevo.
- La imagen de producción (§4): construida con el modelo de *embeddings* dentro, arrancada sin red y con la búsqueda de la ayuda funcionando sin salida a internet.
- El laboratorio del §0, con los números del *cassette* de `gpt-oss-120b` del 103.
- `uv run lint-imports`: 30 contratos, ninguno roto. `makemigrations --check`: sin cambios.

---

## ✅ Resultado del módulo

El asistente se puede tener encendido. Se **apaga** con una variable de entorno y se **degrada** solo cuando ningún modelo responde: 503 antes de gastar nada, y la interfaz deja de ofrecer escribir. Las conversaciones tienen **fecha de caducidad** y se van con sus archivos. Tiene **su cola** y su *worker*. El despliegue en la VM del 86 sabe de sus claves, ajustes y su modelo de *embeddings*. Los **costes** están medidos con datos reales (una décima de céntimo por pregunta con `gpt-oss-120b`), los límites están puestos con esos números, la observabilidad no guarda contenido y la **privacidad** tiene su lista. Y la Parte 7 termina con una **lista de comprobación** que recorre todos sus módulos.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| El asistente como dependencia de la app | Groq cae y la app no carga | El asistente, una función más; su estado aparte |
| Dejar empezar la pregunta con todos los circuitos abiertos | Un `200` que acaba en error dentro del *stream*, la pregunta guardada y el cuadro de texto invitando a repetirla | Circuitos abiertos → 503 antes de abrir el *stream* |
| Contestar "no estoy" con un 200 | Las métricas no ven la caída | 503 |
| Guardar conversaciones para siempre | Datos personales sin plazo | Retención, en el aviso de privacidad |
| Borrar filas y no archivos | Fotos de tickets huérfanas en S3 | `archivos()` y borrar tras el *commit* |
| Anonimizar texto libre | Datos personales que se escapan | Borrar; las cifras, sin contenido, aparte |
| La misma cola para todo | Un análisis bloquea una importación | Una cola por tipo de trabajo |
| La misma clave en todos los entornos | Una filtración lo expone todo | Una por entorno, en SOPS |
| La factura como alerta | El susto, a fin de mes | Alerta de coste por hora |
| El contenido en las trazas | Datos de los hogares en el proveedor de observabilidad | Solo números y nombres |

## 🏋️ Ejercicios

Las soluciones completas están en el *commit* `107 ejercicios`.

### 1. Apagarlo sin reiniciar

**Enunciado.** `ASISTENTE_ACTIVO` exige reiniciar los procesos. Para una emergencia de madrugada (una inyección nueva, un gasto que se dispara), quieres un comando que lo apague ya, en todos los procesos, y que siga apagado hasta que alguien decida encenderlo.

**Solución.** Una fila en la base de datos, que el *adapter* del estado mira además del ajuste. Tres decisiones, y las tres son de seguridad:

- **Sin caducidad por defecto.** Un apagado "por 30 minutos, por si nadie se acuerda" vuelve a exponer el asistente a los 30 minutos sin que nadie lo haya decidido, en mitad del incidente que lo apagó. Para no olvidarse está la alerta "El asistente no está disponible" (ejercicio 3: motivo `apagado`), que sigue avisando mientras dure. `--minutos`, solo para un mantenimiento con fin conocido.
- **En la base de datos, no en Redis.** En producción Redis tiene `allkeys-lru` (con la memoria llena, borra la clave que menos se usa: justo esta), y un reinicio o un vaciado lo encenderían.
- **Lo encolado también lo mira.** `PedirAnalisisUseCase` ya comprobaba el estado; un análisis pedido justo antes de apagar, que espera en la cola, lo comprueba al empezar (`AnalizarMesUseCase(estado=…)`) y avisa de que no está disponible sin llamar al modelo:

  ```python
  # asistente/application/analizar_mes_use_case/analizar_mes_use_case.py (extracto)
          estado: IEstadoDelAsistente | None = None,  # 107: apagado mientras esperaba en la cola, no se ejecuta
  # … y al principio de ejecutar():
          # Se pidió con el asistente encendido, pero pudo esperar en la cola: si lo han apagado (un incidente), ni empieza
          if self.estado is not None and not (estado := self.estado.estado()).activo:
              avisar({"estado": "fallido", "paso": f"El asistente no está disponible ({estado.motivo})."})
              return None
  ```

```python
# asistente/infrastructure/database/models/apagado_model.py — el apagado de emergencia (ejercicio 1 del 107)
from django.db import models


class Apagado(models.Model):
    """Una fila (pk=1) mientras el asistente está apagado con manage.py interruptor_asistente. En la base de datos y no
    en Redis: en producción Redis tiene `allkeys-lru` (con la memoria llena, borra la clave que menos se usa) y se puede
    vaciar o reiniciar; un apagado por un incidente de seguridad no puede deshacerse solo por eso."""

    desde = models.DateTimeField()
    hasta = models.DateTimeField(null=True, blank=True)  # None: hasta que alguien lo encienda (lo normal)
    motivo = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"Apagado desde {self.desde:%Y-%m-%d %H:%M}"
```

```python
# asistente/infrastructure/database/apagado.py — el apagado de emergencia en vigor (ejercicio 1 del 107)
from django.db.models import Q
from django.utils import timezone

from asistente.infrastructure.database.models.apagado_model import Apagado


def apagado_en_vigor() -> Apagado | None:
    """El de manage.py interruptor_asistente, si está en vigor (sin `hasta`, o con un `hasta` que no ha llegado). Una
    consulta por la clave primaria: se mira en cada pregunta."""
    return Apagado.objects.filter(Q(hasta__isnull=True) | Q(hasta__gt=timezone.now()), pk=1).first()
```

El estado lo recibe del *container* (`EstadoDesdeAjustesYCircuitos(…, apagado=apagado_en_vigor)`: dos *adapters* del mismo nivel no se importan entre sí, `import-linter`):

```diff
diff --git a/backend/asistente/infrastructure/estado/estado_desde_ajustes_y_circuitos.py b/backend/asistente/infrastructure/estado/estado_desde_ajustes_y_circuitos.py
--- a/backend/asistente/infrastructure/estado/estado_desde_ajustes_y_circuitos.py
+++ b/backend/asistente/infrastructure/estado/estado_desde_ajustes_y_circuitos.py
@@ -29,11 +29,17 @@ class EstadoDesdeAjustesYCircuitos(IEstadoDelAsistente):
-    def __init__(self, circuito: Callable[[str], CircuitBreaker], falta: Callable[[str], str]):
+    def __init__(
+        self,
+        circuito: Callable[[str], CircuitBreaker],
+        falta: Callable[[str], str],
+        apagado: Callable[[], object] = lambda: None,
+    ):
         self.circuito = circuito  # el del container, para que el nombre del circuito sea el mismo
         self.falta = falta  # el ajuste que le falta a un modelo ("" si tiene su clave): la regla del container
+        self.apagado = apagado  # ejercicio 1: el apagado de manage.py interruptor_asistente, si está en vigor
 
     def estado(self):
-        if not settings.ASISTENTE_ACTIVO:
+        if not settings.ASISTENTE_ACTIVO or self.apagado():
             return EstadoDelAsistente(False, APAGADO)
```

```python
# asistente/management/commands/interruptor_asistente.py — apagar el asistente sin reiniciar (ejercicio 1 del 107)
"""manage.py interruptor_asistente apagar [--motivo "…"] [--minutos 30] | encender | estado

Lo ven a la vez todos los procesos (web, workers) sin reiniciar nada. En la base de datos, no en Redis (con
`allkeys-lru`, Redis puede borrar la clave; y un reinicio o un vaciado lo encenderían).

SIN caducidad por defecto: el caso de uso es un incidente (una inyección nueva, un gasto que se dispara), y volver a
exponerse a los 30 minutos sin que nadie lo decida es peor que olvidarse de encenderlo. Para no olvidarse está la
alerta "El asistente no está disponible" (Grafana, motivo "apagado"), que sigue avisando mientras dure. `--minutos`,
para un mantenimiento con fin conocido. ASISTENTE_ACTIVO=false (el entorno) sigue mandando por encima de todo."""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from asistente.infrastructure.database.apagado import apagado_en_vigor
from asistente.infrastructure.database.models.apagado_model import Apagado


class Command(BaseCommand):
    help = "Apaga el asistente (sin reiniciar) hasta que se encienda, lo enciende o dice cómo está."

    def add_arguments(self, parser):
        parser.add_argument("accion", choices=["apagar", "encender", "estado"])
        parser.add_argument(
            "--minutos", type=int, help="Solo para un mantenimiento: se enciende solo pasado ese tiempo"
        )
        parser.add_argument("--motivo", default="", help="Para quien lo vea después (el estado lo enseña)")

    def handle(self, *args, accion, minutos, motivo, **options):
        if accion == "apagar":
            ahora = timezone.now()
            hasta = ahora + timedelta(minutes=minutos) if minutos else None
            Apagado.objects.update_or_create(pk=1, defaults={"desde": ahora, "hasta": hasta, "motivo": motivo})
            fin = f"hasta {hasta:%H:%M} UTC" if hasta else "hasta que alguien lo encienda"
            self.stdout.write(f"Asistente apagado {fin}. Encenderlo: manage.py interruptor_asistente encender")
        elif accion == "encender":
            Apagado.objects.filter(pk=1).delete()
            self.stdout.write("Asistente encendido (si ASISTENTE_ACTIVO lo permite).")
        elif a := apagado_en_vigor():
            fin = f"hasta {a.hasta:%Y-%m-%d %H:%M} UTC" if a.hasta else "sin fin"
            self.stdout.write(f"Apagado desde {a.desde:%Y-%m-%d %H:%M} UTC, {fin}. {a.motivo}".rstrip())
        else:
            self.stdout.write("Sin apagado.")
```

```bash
docker compose exec web python manage.py interruptor_asistente apagar --motivo "Inyección nueva en los extractos"
docker compose exec web python manage.py interruptor_asistente estado
docker compose exec web python manage.py interruptor_asistente encender
```

El ajuste del entorno sigue mandando por encima de todo. Los tests: `test_apagar_sin_reiniciar_hasta_que_alguien_lo_encienda` (con la caché vaciada y dos días después, sigue apagado), `test_apagar_unos_minutos_para_un_mantenimiento` y `test_apagado_mientras_esperaba_en_la_cola_ni_empieza`.

### 2. Todo lo suyo, en un JSON

**Enunciado.** El derecho de acceso y el de portabilidad (RGPD, artículos 15 y 20): una persona puede pedir todo lo que el asistente guarda de ella, en un formato que se lea y que otro programa pueda importar.

**Solución.** Con los *query services* que ya existen, lo que ella ve (no lo interno), y también cómo valoró cada respuesta (103), con su comentario, que lo escribió ella:

```python
# asistente/application/exportar_mis_datos_use_case/exportar_mis_datos_use_case.py (ejercicio 2 del 107)
"""Derecho de acceso y portabilidad (RGPD, artículos 15 y 20): todo lo que el asistente guarda de una persona en un
hogar, en un formato que se lee y que otro programa puede importar (JSON). Lo que ve la persona, no lo interno: las
preguntas y las respuestas como se ven en el chat (sin los resultados de las tools, que son datos del hogar que ya
tiene en la app), cómo las ha valorado (módulo 103), sus recuerdos y lo que ha gastado del plan."""

from asistente.application.exportar_mis_datos_use_case.dtos.exportar_mis_datos_input_dto import (
    ExportarMisDatosInputDTO,
)
from asistente.domain.read_models.mensaje_visible import MensajeVisible
from asistente.domain.repositories.i_conversacion_query_service import IConversacionQueryService
from asistente.domain.repositories.i_recuerdo_query_service import IRecuerdoQueryService
from asistente.domain.repositories.i_valoracion_query_service import IValoracionQueryService
from core.domain.enums.rol import Rol

MAX_CONVERSACIONES = 10_000


class ExportarMisDatosUseCase:
    rol_minimo = Rol.LECTOR

    def __init__(
        self,
        *,
        conversaciones: IConversacionQueryService,
        recuerdos: IRecuerdoQueryService,
        valoraciones: IValoracionQueryService,
    ):
        self.conversaciones, self.recuerdos, self.valoraciones = conversaciones, recuerdos, valoraciones

    def ejecutar(self, entrada: ExportarMisDatosInputDTO) -> dict:
        entrada.actor.exigir(self.rol_minimo)
        usuario, hogar = entrada.actor.usuario_id, entrada.hogar_id
        valoraciones = self.valoraciones.de_la_persona(usuario, hogar)
        conversaciones = []
        for c in self.conversaciones.listar(usuario, hogar, limite=MAX_CONVERSACIONES):
            detalle = self.conversaciones.detalle(usuario, hogar, c.id)
            if detalle is None:  # borrada mientras tanto
                continue
            conversaciones.append(
                {
                    "titulo": c.titulo,
                    "actualizada": c.actualizada.isoformat(),
                    "mensajes": [_mensaje(m, valoraciones.get(m.id)) for m in detalle.mensajes],
                }
            )
        recuerdos = [{"texto": r.texto, "creado": r.creado.isoformat()} for r in self.recuerdos.listar(usuario, hogar)]
        return {"conversaciones": conversaciones, "recuerdos": recuerdos}


def _mensaje(m: MensajeVisible, valoracion: tuple[str, str] | None) -> dict:
    mensaje = {"rol": m.rol, "texto": m.texto, "adjunto": m.nombre_adjunto, "creado": m.creado.isoformat()}
    if valoracion is not None:  # el comentario también es suyo: lo escribió ella
        mensaje["valoracion"] = {"valor": valoracion[0], "comentario": valoracion[1]}
    return mensaje
```

```python
# asistente/infrastructure/api/v1/views/mis_datos_view.py — todo lo suyo, en un JSON (ejercicio 2 del 107)
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from asistente.application.exportar_mis_datos_use_case.dtos.exportar_mis_datos_input_dto import (
    ExportarMisDatosInputDTO,
)
from asistente.infrastructure import container
from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
from hogares.models import Membresia


class MisDatosView(HogarDesdeUrlMixin, APIView):
    permission_classes = [IsAuthenticated, RolEnHogar]
    roles_por_metodo = {"GET": Membresia.Rol.LECTOR}

    @extend_schema(responses={200: OpenApiResponse(description="Conversaciones y recuerdos de quien pide, en JSON")})
    def get(self, request, hogar_pk: int, **kwargs):
        datos = container.exportar_mis_datos().ejecutar(ExportarMisDatosInputDTO(self.hogar.pk, self.actor))
        respuesta = Response(datos)
        respuesta["Content-Disposition"] = f'attachment; filename="asistente-hogar-{self.hogar.pk}.json"'
        return respuesta
```

Solo las de quien pide, en ese hogar: las de otro miembro son de otro (y su derecho, suyo).

### 3. La disponibilidad, como métrica y alerta

**Enunciado.** Las alertas del 98 avisan de síntomas (la reserva contestando, la primera palabra que tarda). Añade una señal directa: si se puede preguntar o no, y por qué.

**Solución.** Un *gauge* observable, como el de los hogares sin cuota (98), y su alerta:

```diff
diff --git a/backend/asistente/infrastructure/metrics/metricas_asistente.py b/backend/asistente/infrastructure/metrics/metricas_asistente.py
--- a/backend/asistente/infrastructure/metrics/metricas_asistente.py
+++ b/backend/asistente/infrastructure/metrics/metricas_asistente.py
@@ -43,5 +43,18 @@ def _valoraciones(_opciones):
 
 
+def _disponible(_opciones):
+    """Ejercicio 3 del 107: 1 si se puede preguntar; 0 si no, con el motivo (apagado, sin_configurar o sin_modelos). Los
+    ajustes, Redis (los circuitos) y una fila de la base de datos (el apagado): barato de leer cada vez que se exporta."""
+    try:
+        estado = container.estado_del_asistente().estado()
+    except Exception:  # sin Redis o sin base de datos no se sabe: un hueco
+        return
+    finally:
+        if not connection.in_atomic_block:  # el hilo del SDK no pasa por el ciclo de una petición
+            connection.close()
+    yield Observation(1 if estado.activo else 0, {"motivo": estado.motivo or "activo"})
+
+
 def registrar() -> None:
     if not telemetria.metricas_globales():  # un solo proceso las exporta (Beat, en producción; módulo 84)
         return
@@ -60,2 +74,8 @@ def registrar() -> None:
         description="Valoraciones de las respuestas en los últimos 7 días, por valor y versión del prompt (módulo 103)",
     )
+    metrics.get_meter("gastos.asistente").create_observable_gauge(
+        "gastos.asistente.disponible",
+        callbacks=[_disponible],
+        unit="1",
+        description="1 si el asistente contesta; 0 si está apagado, sin configurar o sin modelos (107, ejercicio 3)",
+    )
diff --git a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
--- a/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
+++ b/infra/observabilidad/grafana/provisioning/alerting/reglas.yaml
@@ -142,4 +142,24 @@ groups:
             datasourceUid: __expr__
             model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.5] } }] }
+      - uid: asistente-no-disponible # ejercicio 3 del 107
+        title: El asistente no está disponible
+        condition: C
+        for: 5m
+        annotations:
+          summary: "El asistente no contesta desde hace 5 minutos (motivo en el panel: apagado, sin_configurar o sin_modelos)"
+          description: "apagado: alguien lo ha apagado (ASISTENTE_ACTIVO o manage.py interruptor_asistente). sin_configurar: a un modelo le falta su clave (el log del backend dice cuál). sin_modelos: todos los circuitos abiertos; mira el panel 'Llamadas al modelo que fallan'"
+        labels: { severidad: critica }
+        noDataState: OK
+        execErrState: Error
+        data:
+          - refId: A
+            relativeTimeRange: { from: 300, to: 0 }
+            datasourceUid: prometheus
+            model:
+              expr: max(gastos_asistente_disponible)
+              instant: true
+          - refId: C
+            datasourceUid: __expr__
+            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: lt, params: [1] } }] }
       - uid: asistente-reserva
         title: El modelo principal falla (contesta la reserva)
```

Cinco minutos de margen: un circuito que se abre y se cierra en dos minutos no despierta a nadie. Y la conexión, cerrada a mano como en el `_observar` del 98: con el ejercicio 1, el estado consulta la base de datos, y el hilo del SDK que llama a `_disponible` no pasa por el ciclo de una *request*.

Los tests de los tres:

```python
# backend/asistente/tests/produccion/test_produccion_ejercicios.py
"""Los ejercicios del 107: apagar sin reiniciar, todo lo suyo en un JSON y la disponibilidad como métrica."""

import json
from datetime import timedelta

import pytest
import time_machine
from django.core.cache import cache
from django.core.management import call_command
from django.utils import timezone

from asistente.domain.bo.conversacion import Conversacion
from asistente.domain.bo.recuerdo import Recuerdo
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.mensaje_de_conversacion import MensajeDeConversacion
from asistente.infrastructure.database.models.valoracion_model import Valoracion as ValoracionModel
from asistente.infrastructure.database.repositories.conversacion_command_repository_orm import (
    ConversacionCommandRepositoryORM,
)
from asistente.infrastructure.database.repositories.recuerdo_command_repository_orm import (
    RecuerdoCommandRepositoryORM,
)
from asistente.infrastructure.metrics.metricas_asistente import _disponible
from asistente.tests.infrastructure.api.v1.test_api_chat import url
from conftest import MembresiaFactory, UsuarioFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sin_estado():
    cache.clear()


def test_apagar_sin_reiniciar_hasta_que_alguien_lo_encienda(casa, cliente, capsys):
    ana, hogar = casa
    call_command("interruptor_asistente", "apagar", "--motivo", "Inyección nueva en los extractos")
    cache.clear()  # Redis vaciado, o una clave que allkeys-lru se ha llevado: sigue apagado (está en la base de datos)
    assert cliente(ana).get(url(hogar, "estado")).json()["motivo"] == "apagado"
    with time_machine.travel(timezone.now() + timedelta(days=2)):  # ni pasado mucho tiempo: sin caducidad
        assert cliente(ana).get(url(hogar, "estado")).json()["motivo"] == "apagado"
    call_command("interruptor_asistente", "estado")
    assert "sin fin. Inyección nueva en los extractos" in capsys.readouterr().out
    call_command("interruptor_asistente", "encender")
    assert cliente(ana).get(url(hogar, "estado")).json()["activo"] is True


def test_apagar_unos_minutos_para_un_mantenimiento(casa, cliente):
    ana, hogar = casa
    call_command("interruptor_asistente", "apagar", "--minutos", "5")
    assert cliente(ana).get(url(hogar, "estado")).json()["motivo"] == "apagado"
    with time_machine.travel(timezone.now() + timedelta(minutes=6)):
        assert cliente(ana).get(url(hogar, "estado")).json()["activo"] is True


def test_mis_datos_solo_los_mios_y_como_los_veo(casa, cliente):
    ana, hogar = casa
    luis = UsuarioFactory()
    MembresiaFactory(hogar=hogar, usuario=luis, rol="editor")
    repo = ConversacionCommandRepositoryORM()
    for usuario, texto in ((ana, "¿Cuánto en septiembre?"), (luis, "Lo de Luis")):
        c = Conversacion(usuario.pk, hogar.pk)
        c.titular(texto)
        repo.guardar(c)
        ids = repo.anadir(
            c.id,
            [
                MensajeDeConversacion(Mensaje.usuario(texto), visible=True, texto=texto),
                MensajeDeConversacion(Mensaje.modelo("900 €."), visible=True, texto="900 €."),
            ],
        )
        ValoracionModel.objects.create(  # módulo 103: también cómo valoró cada respuesta
            mensaje_id=ids[1], usuario=usuario, hogar=hogar, valor="mal", comentario="No cuadra", creada=timezone.now()
        )
    RecuerdoCommandRepositoryORM().guardar(Recuerdo(ana.pk, hogar.pk, "Somos tres en casa.", timezone.now()))

    r = cliente(ana).get(url(hogar, "mis-datos"))

    assert r["Content-Disposition"] == f'attachment; filename="asistente-hogar-{hogar.pk}.json"'
    datos = json.loads(r.content)
    assert [c["titulo"] for c in datos["conversaciones"]] == ["¿Cuánto en septiembre?"]
    pregunta, respuesta = datos["conversaciones"][0]["mensajes"]
    assert (pregunta["texto"], "valoracion" in pregunta) == ("¿Cuánto en septiembre?", False)
    assert respuesta["valoracion"] == {"valor": "mal", "comentario": "No cuadra"}
    assert [x["texto"] for x in datos["recuerdos"]] == ["Somos tres en casa."]


def test_la_disponibilidad_como_metrica(settings):
    (activo,) = _disponible(None)
    assert (activo.value, activo.attributes) == (1, {"motivo": "activo"})
    settings.ASISTENTE_ACTIVO = False
    (apagado,) = _disponible(None)
    assert (apagado.value, apagado.attributes) == (0, {"motivo": "apagado"})
```

## 🎤 La batería final: la Parte 7 en una entrevista

Una pregunta por tema, como las haría alguien que contrata para un equipo que construye con LLMs. Contéstalas en voz alta antes de abrir la respuesta.

<details>
<summary>1. "Walk me through how an agent loop works." (El agent loop, 94)</summary>

**In English:** The model gets the instructions, the conversation and the tool declarations. If it answers, we're done. If it requests tool calls, my code validates the arguments, executes each tool with the user's permissions, appends the results to the conversation and calls the model again. The loop has hard limits — turns, time, tokens — and the last turn is forced to answer without tools. Errors in a tool go back to the model as results so it can correct itself; bugs go to the logs with a generic message.
</details>

<details>
<summary>2. "How do you design a good tool for an LLM?" (Las tools, 95)</summary>

**In English:** One clear job per tool, a name and description written for the model, a strict JSON Schema with enums and bounds, results that are small and already computed — totals, not raw rows — and errors that say how to fix the call. The tool gets its permissions from the server-side context, never from arguments the model writes, so the model can't ask for another household's data.
</details>

<details>
<summary>3. "What's context engineering?" (Prompt y contexto, 96 y 99)</summary>

**In English:** Deciding what goes into the context window on each call: a stable, versioned system prompt, the relevant slice of history, summaries of older turns, durable user memories, and tool results trimmed to what's needed — in an order that keeps the prefix stable so the provider can cache it. It's the main lever on quality, cost and latency, and it's code, so it gets versions and tests.
</details>

<details>
<summary>4. "How do you stream an agent's answer to a browser?" (El servicio y el chat, 97)</summary>

**In English:** Server-Sent Events: the agent runs in a worker thread and pushes events — tool progress, text deltas, artifacts, the final message — onto a queue that the HTTP response drains. Everything that can fail with a 4xx is checked before the 200. If the client disconnects, the observer notices and stops the loop so we stop paying. And what the user sees is persisted separately from what the model sees.
</details>

<details>
<summary>5. "How do you observe and bill an LLM feature?" (Medir, 98)</summary>

**In English:** OpenTelemetry spans and metrics with the GenAI semantic conventions — model, tokens in and out, cached tokens, latency, time to first token, tool durations — without prompt or response content. A ledger row per model call with tokens and cost, which feeds per-plan quotas and cost alerts. Dashboards per model and per outcome, and an hourly cost alert so the invoice isn't the alarm.
</details>

<details>
<summary>6. "RAG or tools? And when text-to-SQL?" (RAG y text-to-SQL, 100 y 101)</summary>

**In English:** RAG for unstructured knowledge — help docs — with hybrid search and citations. Tools for structured data with known questions: safer, cheaper, testable. Text-to-SQL when questions are open-ended over a schema too wide for tools, and only with database-level guardrails: a read-only role, row-level security, views designed for the model, timeouts and row limits. I'd compare both paths on the same questions before choosing.
</details>

<details>
<summary>7. "How do you defend an agent against prompt injection?" (Seguridad, 102)</summary>

**In English:** Assume the model can be manipulated by anything it reads. Least privilege — read-only tools, actions as proposals a human confirms — so a hijacked model can't do much. Mark third-party content and track provenance so side effects are blocked after reading it. Sanitize output so it can't exfiltrate via links or images. A classifier as one more layer, measured, failing open only when the classifier is unavailable and closed when the failure depends on the input. And red-team every barrier with a fake model that obeys everything.
</details>

<details>
<summary>8. "How do you know a prompt change didn't make things worse?" (Evals, 103)</summary>

**In English:** A golden set of real questions with deterministic graders — numbers, tool trajectory, termination — plus an LLM judge from another family for what code can't check, calibrated against human labels. Recorded responses replayed in CI as a regression gate against a baseline, and a scheduled live run to catch provider changes. And I look at pass^k, not one run. After release, thumbs-down rates per prompt version show what the golden set doesn't cover, and every confirmed failure becomes a new case, rewritten without user data.
</details>

<details>
<summary>9. "How would you expose your app to other AI agents?" (MCP, 104)</summary>

**In English:** An MCP server as another inbound adapter over the same use cases, stateless over Streamable HTTP, protected as an OAuth 2.1 resource server: protected resource metadata, tokens issued for that exact resource, scopes intersected with the user's role. And as a client, only pinned, approved tools from other servers, their outputs treated as untrusted, and never forwarding the user's token. The tool list is a public contract: snapshotted in the repo, and breaking changes ship as new tools.
</details>

<details>
<summary>10. "When do you use multiple agents, and how do you run long jobs?" (Subagentes, 105)</summary>

**In English:** Multiple agents when the work splits into independent, context-heavy parts and the synthesis is small; otherwise one agent with good tools. Long jobs go to a task queue with time limits and no automatic retries, progress over the app's existing push channel keyed by a client-generated id, cooperative cancellation, and usage recorded even on failure.
</details>

<details>
<summary>11. "How do you avoid lock-in to one LLM provider?" (Claude, 106)</summary>

**In English:** A domain-level port for "call a model" and one adapter per API that translates requests, responses, usage and errors — including provider-specific state like signed reasoning, carried as opaque data. Model selection by name, a fallback chain that can mix providers, and the same eval suite to compare them on quality, tokens and cost per correct answer.
</details>

<details>
<summary>12. "What do you need before putting an LLM feature in production?" (Producción, 107)</summary>

**In English:** A kill switch and graceful degradation that don't take the rest of the app down; quotas, per-request limits and cost alerts; observability without content; retention and deletion that include files; a privacy notice, a processor agreement with each provider and the user's rights covered; secrets per environment; and evals in CI. Then the boring part: a runbook for provider outages, cost spikes and new injection attacks.
</details>

<details>
<summary>13. "When would you not use an agent?" (Agente o <i>workflow</i>, 94)</summary>

**In English:** Whenever the steps are known in advance. A workflow — chained calls with checks in code, a router, an orchestrator with fixed workers — is cheaper, faster, predictable and easy to audit and test. In Gastos, reading a receipt is a workflow and the chat is an agent, because which data it needs depends on the question and on what each tool returns. Start with the simplest thing that works and add autonomy only when the problem requires it.
</details>

