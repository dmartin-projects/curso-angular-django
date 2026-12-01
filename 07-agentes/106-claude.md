# 106 · (Opcional) Claude: otro proveedor detrás del mismo *port*

> **Objetivo:** cumplir la promesa del *port* `ILLM` del módulo 93: cambiar de proveedor sin tocar el *agent loop*, las *tools*, los *prompts* ni las *evals*. Un *adapter* para la **Messages API de Anthropic** con el SDK oficial `anthropic`: *tool use* nativo, *structured outputs* junto a las *tools*, el **razonamiento firmado** que hay que devolver tal cual, **prompt caching** explícito con su uso y sus precios, y los errores traducidos a los del *port*. El *container* elige el *adapter* por el nombre del modelo, así que Claude y Groq se mezclan en la misma cadena de reserva.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 105, en `code_base/4.proyecto-final-ampliado/`: El código de referencia está en los *commits* `106` y `106 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunas piezas que el texto enseña en el módulo están en el repo en *commits* posteriores: lo que cuesta escribir en la caché (`cache_escrita` en `Uso` y `Precio`, con sus dos tests: «106: escribir en la caché se cobra a su precio desde el módulo»), la comprobación de la clave del auxiliar y del clasificador (§7, en «106: con Claude de principal, el auxiliar y el clasificador comprueban su clave de Groq») y `contar_tokens` en el *port* (ejercicio 2, en «LLM: contar_tokens en el port…»). Para comparar tu proyecto, lo que vale es el texto. **Opcional**: para hablar con Claude de verdad hace falta una cuenta de Anthropic (de pago). El código, los tests y los laboratorios funcionan sin ella; si tienes cuenta, el §9.2 dice paso a paso qué lanzar, qué observar y cómo interpretarlo.
>
> **Módulos que se aplican:** 93 (el *port* `ILLM`, `Uso`, `Precio`, los *cassettes*), 94 (la reserva de modelos y el *circuit breaker*), 96 (*structured outputs*, el esfuerzo de razonamiento), 98 (la telemetría y el libro de cuentas), 99 (el prefijo que se cachea) y 103 (las *evals*).
>
> **Documentación oficial:** [Claude: Messages API](https://platform.claude.com/docs/en/api/messages) · [Tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview) · [Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) · [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [Effort](https://platform.claude.com/docs/en/build-with-claude/effort) · [Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking) · [Token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting) · [Precios](https://platform.claude.com/docs/en/about-claude/pricing) · [SDK de Python](https://github.com/anthropics/anthropic-sdk-python)
>
> **Versiones (comprobadas el 30 de octubre de 2026):** SDK `anthropic` **2.3.0** (sobre `httpx2`, como `openai`); modelos `claude-haiku-5-5`, `claude-sonnet-5-5` y `claude-opus-5-5`.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 empieza por el código; aquí verás **qué cambia de verdad entre dos APIs de LLM** y por qué el *port* del 93 aguanta el cambio.

### El problema, con un ejemplo que ya conoces

Gastos habla con Groq desde el módulo 93, por Chat Completions. Hay tres razones para querer otro proveedor: **calidad** (un modelo que acierta más en el golden set del 103), **disponibilidad** (si Groq cae o te quedas sin cuota, que conteste otro) y **precio** (según lo que se pregunte). Si cada proveedor obligara a cambiar el *agent loop*, las *tools* o los *prompts*, nadie lo haría.

El módulo 93 lo previó: el agente habla con `ILLM` (una petición con instrucciones, historial, *tools*, *schema* y esfuerzo; una respuesta con texto, *tool calls*, motivo y uso), y el *adapter* traduce. Este módulo escribe el segundo *adapter* y comprueba que la promesa se cumple.

### La idea en una imagen

![El agent loop habla con el port ILLM; detrás, dos adapters: OpenAICompatibleLLM (Chat Completions: Groq, Ollama) y AnthropicLLM (Messages API: claude-…), elegidos por el nombre del modelo, cada uno con su clave](img/106-adapters.svg)

- **Lo mismo con otra forma**: instrucciones, mensajes, *tools*, resultados, uso. Cambia dónde va cada cosa y cómo se llama.
- **Tres cosas que Chat Completions no tiene**: el **razonamiento firmado** (Claude 5.5 razona por defecto y, en un turno con *tools*, hay que devolverle su razonamiento tal cual), el **prompt caching explícito** (se marca qué se cachea y se paga distinto escribir y leer) y ***structured outputs* junto a las *tools*** en la misma llamada.
- **Elegido por el nombre**: `claude-…` va a Anthropic; lo demás, a Chat Completions. Sin un ajuste de "proveedor" que se pueda olvidar, y con la reserva del 94 mezclando los dos.

La analogía: un **enchufe con adaptadores de viaje**. El aparato (el agente) es el mismo; en cada país cambia la forma de la clavija y algo del voltaje. El adaptador no cambia lo que hace el aparato, pero tiene que saber las rarezas de cada país (aquí, que Claude quiere que le devuelvas su razonamiento).

### Pruébalo: la Messages API, sin clave

El SDK oficial con un transporte que contesta como la API documentada: para ver la forma de la petición (el *system* aparte, `cache_control`, las *tools*) y lo que vuelve (bloques, `tool_use` con su `input` como objeto, el uso con caché).

Una palabra antes: un ***breakpoint*** es una marca `cache_control` en un bloque de la petición. Le dice a Anthropic "cachea todo lo de antes, hasta aquí", y se pueden poner hasta cuatro. El laboratorio pone dos: uno al final del `system` (el prefijo fijo: las *tools* y las instrucciones) y uno automático (`cache_control` en el nivel superior), que la API coloca en el último bloque y que avanza con la conversación:

```text
[tools][system]▲  [pregunta][tool_use][tool_result]▲
               └ el del system                     └ el automático, en el último bloque
```

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/106-claude/` (la crea el primer comando), fuera de Gastos. Crea ahí `claude_sin_clave.py` con el código de abajo.

```bash
mkdir -p ~/cursos/labs/106-claude && cd ~/cursos/labs/106-claude
# crea claude_sin_clave.py con el código de abajo
uv run --with "anthropic==2.3.0" python claude_sin_clave.py
```

```python
"""La Messages API de Claude, sin clave: el SDK oficial con un transporte que contesta como la API documentada.
Para ver la forma de una petición con tools y caché, y lo que vuelve (tool_use, uso con caché)."""

import json

import httpx2
from anthropic import Anthropic

RESPUESTA = {  # la forma de platform.claude.com/docs (Messages, tool use, prompt caching)
    "id": "msg_01", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
    "content": [
        {"type": "thinking", "thinking": "", "signature": "EqQBCgIYAhIM"},
        {"type": "tool_use", "id": "toolu_01", "name": "resumen_mes", "input": {"mes": "2026-09"}},
    ],
    "stop_reason": "tool_use", "stop_sequence": None,
    "usage": {"input_tokens": 42, "output_tokens": 61, "cache_creation_input_tokens": 0,
              "cache_read_input_tokens": 2810},
}


def servidor(peticion: httpx2.Request) -> httpx2.Response:
    cuerpo = json.loads(peticion.content)
    cuerpo["system"][0]["text"] = cuerpo["system"][0]["text"][:29] + "…"  # (para que quepa en pantalla)
    print("→ POST", peticion.url.path)
    print(json.dumps(cuerpo, ensure_ascii=False))
    return httpx2.Response(200, json=RESPUESTA)


cliente = Anthropic(api_key="sin-clave", http_client=httpx2.Client(transport=httpx2.MockTransport(servidor)))
m = cliente.messages.create(
    model="claude-haiku-5-5",
    max_tokens=1024,
    system=[{"type": "text", "text": "Eres el asistente de Gastos. " * 40, "cache_control": {"type": "ephemeral"}}],
    cache_control={"type": "ephemeral"},  # la caché automática: el último bloque, que avanza con la conversación
    tools=[{"name": "resumen_mes", "description": "El resumen de un mes.",
            "input_schema": {"type": "object", "properties": {"mes": {"type": "string"}}, "required": ["mes"]}}],
    messages=[{"role": "user", "content": "¿Cuánto gastamos en septiembre?"}],
)
print("←", m.stop_reason, [b.type for b in m.content])
llamada = next(b for b in m.content if b.type == "tool_use")
print("   tool_use:", llamada.name, llamada.input, "(input ya es un objeto: no hay que hacer json.loads)")
u = m.usage
print(f"   uso: {u.input_tokens} sin caché + {u.cache_read_input_tokens} leídos de la caché + "
      f"{u.cache_creation_input_tokens} escritos = "
      f"{u.input_tokens + u.cache_read_input_tokens + u.cache_creation_input_tokens} de entrada; "
      f"{u.output_tokens} de salida")
```

```text
→ POST /v1/messages
{"max_tokens": 1024, "messages": [{"role": "user", "content": "¿Cuánto gastamos en septiembre?"}], "model": "claude-haiku-5-5", "cache_control": {"type": "ephemeral"}, "system": [{"type": "text", "text": "Eres el asistente de Gastos. …", "cache_control": {"type": "ephemeral"}}], "tools": [{"name": "resumen_mes", "description": "El resumen de un mes.", "input_schema": {"type": "object", "properties": {"mes": {"type": "string"}}, "required": ["mes"]}}]}
← tool_use ['thinking', 'tool_use']
   tool_use: resumen_mes {'mes': '2026-09'} (input ya es un objeto: no hay que hacer json.loads)
   uso: 42 sin caché + 2810 leídos de la caché + 0 escritos = 2852 de entrada; 61 de salida
```

Lo que tienes que ver:

- **Dos *breakpoints***: el `cache_control` del bloque de `system` (el prefijo fijo) y el del nivel superior (la caché automática, que la API pone en el último bloque).
- **`system` va fuera de `messages`**, como una lista de bloques, y el bloque lleva su `cache_control`.
- **La respuesta es una lista de bloques**: un `thinking` (vacío: Claude 5.5 no enseña su razonamiento si no se pide, pero trae su firma) y un `tool_use` cuyo `input` ya es un objeto.
- **El uso separa la caché**: `input_tokens` es solo lo que va después del último *breakpoint*. La entrada de verdad es la suma de los tres: sin caché, leídos y escritos.

> 💡 **La respuesta del laboratorio está escrita a mano** con la forma de la documentación: sin clave no hay respuesta real. Lo que se ve de verdad es la petición que construye el SDK.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `system` aparte, con `cache_control` | El prefijo fijo (instrucciones y *tools*) se cachea | Cada vuelta paga los 3.000 *tokens* del prefijo enteros |
| `cache_control` en el nivel superior | El *breakpoint* avanza solo con la conversación | Cachear a mano cada vuelta, o no cachear el historial |
| Bloques `tool_result` en un mensaje `user`, primero | Es lo que exige la API | 400 `invalid_request_error` |
| `input` como objeto, no como texto | Lo que espera la API (Chat Completions usa texto) | 400 al mandar el historial con una *tool call* |
| `Mensaje.opaco` con el `thinking` firmado | Claude necesita su razonamiento para seguir el turno | Error o un turno sin razonamiento |
| `stop_reason` → `MotivoFin` | El bucle no sabe nada de Anthropic | Un `refusal` tratado como respuesta normal |
| `max_tokens` siempre | Anthropic lo exige (con el razonamiento dentro) | 400 en cada petición |
| `x-api-key` fuera de los *cassettes* | La clave va en esa cabecera, no en `Authorization` | La clave de Anthropic grabada en el repositorio |
| Elegir por el nombre del modelo | Mezclar proveedores en la reserva | Un ajuste "proveedor" que no casa con el modelo |
| Precios con la caché (leer y escribir) | El coste del libro de cuentas es el de verdad | Un coste que no cuadra con la factura |

### Dónde encaja en Gastos

- **Antes**: el *port* `ILLM` y `OpenAICompatibleLLM` (93), la reserva (94), los *structured outputs* y el esfuerzo (96), la telemetría y los precios (98), el prefijo estable que se cachea (99), las *evals* (103).
- **Ahora**: `infrastructure/llm/anthropic_llm.py` y `cliente_anthropic.py`, `Mensaje.opaco`, el *container* eligiendo por el nombre, `ANTHROPIC_API_KEY`, los precios de Claude, `x-api-key` fuera de los *cassettes*, y `test_evals_con_claude.py`, preparado para grabarse con tu clave.
- **Después**: el despliegue, con los límites y los costes de cada proveedor (107).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "How would you design an LLM integration so you can switch providers?"</summary>

Con un *port* propio en el lenguaje del dominio (una petición con instrucciones, historial, *tools* y opciones; una respuesta con texto, *tool calls*, motivo de parada y uso) y un *adapter* por API que traduce en los dos sentidos, incluidos los errores (transitorio o de la petición) y el uso (con la caché). El bucle, las *tools* y los *prompts* solo conocen el *port*. Lo que es propio de un proveedor y hay que conservar entre llamadas (el razonamiento firmado de Claude) viaja como dato opaco que solo lee su *adapter*. Y una *eval* compartida para comparar proveedores con las mismas preguntas.
</details>

<details>
<summary>2. ¿Por qué hay que devolverle a Claude su razonamiento en un turno con <i>tools</i>?</summary>

Porque cuando Claude pide una *tool*, su respuesta no ha terminado: al recibir el resultado, sigue la misma respuesta, y su razonamiento anterior tiene que estar. La API lo exige completo y sin tocar (lleva una firma), antes del `tool_use` que acompañaba. Con Claude 5.5 llega aunque no se vea (sin texto, solo la firma): un *adapter* que solo guarde texto y *tool calls* lo perdería.
</details>

<details>
<summary>3. Con la caché, ¿la primera pregunta cuesta más o menos?</summary>

Más: escribir en la caché de 5 minutos cuesta 1,25 veces la entrada. Las siguientes llamadas que repiten el prefijo lo leen a una fracción (0,1 veces en Haiku 5.5; 0,05 en Sonnet y Opus 5.5). En el *agent loop*, la segunda vuelta de la misma pregunta ya lee el prefijo: compensa casi siempre. Y por debajo de 512 *tokens* no se cachea nada (sin error: el uso dice cero).
</details>

> **Ahora sí, el detalle.** Las dos APIs, lado a lado (§1), la petición (§2), la respuesta y el uso (§3), el razonamiento firmado (§4), la caché (§5), errores y reintentos (§6), el *container* (§7), los tests sin clave (§8), comparar con Groq y los pasos con tu clave (§9), una revisión crítica (§10) y lo que se comprobó (§11).

---

## 1. Las dos APIs, lado a lado

| | Chat Completions (Groq) | Messages (Anthropic) |
|---|---|---|
| Instrucciones | Un mensaje `system` más | `system`, fuera de `messages`, como bloques |
| Lo que dice el modelo | `content` (texto) y `tool_calls` | Una lista de bloques: `text`, `thinking`, `tool_use` |
| Argumentos de una *tool call* | Texto JSON (hay que hacer `json.loads`) | `input`, ya un objeto |
| Resultados de *tools* | Un mensaje `tool` por resultado | Bloques `tool_result` en **un** mensaje `user`, primero |
| Por qué paró | `finish_reason` | `stop_reason` (`end_turn`, `tool_use`, `max_tokens`, `refusal`…) |
| JSON con *schema* | `response_format` (en Groq, sin *tools*: módulo 96) | `output_config.format`, también con *tools* |
| Razonamiento | `reasoning_effort` | `output_config.effort`; el razonamiento llega firmado |
| Caché del prefijo | Implícita (Groq la aplica sola) | Explícita: `cache_control`, y se paga distinto escribir y leer |
| `max_tokens` | Opcional | Obligatorio (y el razonamiento cuenta) |
| La clave | `Authorization: Bearer …` | `x-api-key: …` |

---

## 2. El *adapter*

```python
# asistente/infrastructure/llm/anthropic_llm.py — ILLM con Claude, el SDK oficial `anthropic` (módulo 106)
"""El mismo port que Groq (módulo 93), otra API: la Messages API de Anthropic. Lo que cambia, todo aquí dentro:

    Chat Completions (Groq)                  Messages (Anthropic)
    mensaje "system"                         `system`, fuera de los mensajes (con su cache_control)
    tool_calls con argumentos en TEXTO       bloques `tool_use` con `input` ya como objeto
    un mensaje "tool" por resultado          bloques `tool_result` en UN mensaje del usuario, primero
    finish_reason                            stop_reason (end_turn, tool_use, max_tokens, refusal…)
    response_format (sin tools en Groq)      output_config.format, y SÍ se puede junto a las tools
    reasoning_effort                         output_config.effort
    caché implícita del prefijo              cache_control: el prefijo cacheado se marca (y se paga distinto)

El agent loop, las tools, el prompt y las evals no se enteran: es lo que prometía el port.
"""

import json
import time
from collections.abc import Callable

import anthropic
from anthropic import Anthropic

from asistente.application.ports.i_llm import ILLM
from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.uso import Uso

MAX_TOKENS = 4096  # Anthropic lo exige en cada petición (Chat Completions, no)
MOTIVOS = {
    "end_turn": MotivoFin.FIN,
    "stop_sequence": MotivoFin.FIN,
    "pause_turn": MotivoFin.FIN,  # solo con tools de servidor de Anthropic (no las usamos)
    "tool_use": MotivoFin.TOOLS,
    "max_tokens": MotivoFin.LIMITE_TOKENS,
    "model_context_window_exceeded": MotivoFin.LIMITE_TOKENS,
    "refusal": MotivoFin.BLOQUEADA,
}
ESFUERZOS = {
    EsfuerzoDeRazonamiento.BAJO: "low",
    EsfuerzoDeRazonamiento.MEDIO: "medium",
    EsfuerzoDeRazonamiento.ALTO: "high",
}
EFIMERA = {"type": "ephemeral"}  # 5 minutos (el agent loop vuelve en segundos)


class AnthropicLLM(ILLM):
    def __init__(self, *, cliente: Anthropic, modelo: str, cache: bool = True):
        self.cliente, self._modelo, self.cache = cliente, modelo, cache

    @property
    def modelo(self) -> str:
        return self._modelo

    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        inicio = time.monotonic()
        with _errores(self._modelo):
            m = self.cliente.messages.create(**cuerpo(self._modelo, peticion, self.cache))
        return respuesta(m, self._modelo, int((time.monotonic() - inicio) * 1000))

    def generar_en_streaming(self, peticion: PeticionLLM, al_texto: Callable[[str], None]) -> RespuestaLLM:
        inicio = time.monotonic()
        with _errores(self._modelo), self.cliente.messages.stream(**cuerpo(self._modelo, peticion, self.cache)) as s:
            for trozo in s.text_stream:  # solo el texto visible: el tool_use llega entero al final
                al_texto(trozo)
            m = s.get_final_message()
        return respuesta(m, self._modelo, int((time.monotonic() - inicio) * 1000))


class _errores:
    """Los errores del SDK, traducidos a los del port (como en OpenAICompatibleLLM). Los reintentos los hace el SDK
    (max_retries del cliente, con su espera exponencial y el retry-after de Anthropic); lo que llega aquí ya ha
    agotado los suyos."""

    def __init__(self, modelo: str):
        self.modelo = modelo

    def __enter__(self):
        return self

    def __exit__(self, tipo, e, tb):
        if e is None:
            return False
        if isinstance(e, anthropic.RateLimitError):
            espera = e.response.headers.get("retry-after")
            raise LLMNoDisponibleException(f"{self.modelo}: 429", float(espera) if espera else None) from e
        if isinstance(e, anthropic.APIStatusError):
            if e.status_code >= 500:  # 529 (overloaded) incluido
                raise LLMNoDisponibleException(f"{self.modelo}: {e.status_code}") from e
            raise PeticionLLMException(f"{self.modelo}: {e.status_code}") from e
        if isinstance(e, anthropic.APIConnectionError):
            raise LLMNoDisponibleException(f"{self.modelo}: sin conexión") from e
        return False


# ── De nuestra petición a la Messages API ──
def cuerpo(modelo: str, p: PeticionLLM, cache: bool = True) -> dict:
    c: dict = {"model": modelo, "max_tokens": p.max_tokens or MAX_TOKENS, "messages": mensajes(p.mensajes)}
    if p.sistema:
        bloque = {"type": "text", "text": p.sistema}
        if cache:  # tools + system: el prefijo fijo de cada vuelta. Un breakpoint aquí lo cachea entero
            bloque["cache_control"] = EFIMERA
        c["system"] = [bloque]
    if cache:  # caché automática: el breakpoint en el último bloque, que avanza con la conversación (y el bucle)
        c["cache_control"] = EFIMERA
    if p.tools:
        c["tools"] = [{"name": t.nombre, "description": t.descripcion, "input_schema": t.parametros} for t in p.tools]
        c["tool_choice"] = {"type": "auto" if p.usar_tools else "none"}
    configuracion = {}
    if p.esquema:  # con Claude, JSON y tools en la MISMA llamada (con Groq, no: módulo 96)
        configuracion["format"] = {"type": "json_schema", "schema": p.esquema.esquema}
    if p.esfuerzo is not None:
        configuracion["effort"] = ESFUERZOS[p.esfuerzo]
    if configuracion:
        c["output_config"] = configuracion
    if p.temperatura is not None:
        c["temperature"] = min(p.temperatura, 1.0)  # Anthropic va de 0 a 1
    return c


def mensajes(historial: tuple[Mensaje, ...]) -> list[dict]:
    salida: list[dict] = []
    for m in historial:
        if m.rol == RolMensaje.USUARIO:
            salida.append({"role": "user", "content": m.texto})
        elif m.rol == RolMensaje.MODELO:
            # El razonamiento firmado, primero y sin tocar: en un turno con tools, Claude lo necesita para seguir
            bloques: list[dict] = [json.loads(b) for b in m.opaco]
            bloques += [{"type": "text", "text": m.texto}] if m.texto else []
            bloques += [{"type": "tool_use", "id": ll.id, "name": ll.nombre, "input": _input(ll.argumentos)}
                        for ll in m.llamadas]  # fmt: skip
            salida.append({"role": "assistant", "content": bloques or [{"type": "text", "text": "…"}]})
        else:  # TOOL: todos los resultados de una vuelta en UN mensaje del usuario, en el orden de las llamadas
            salida.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": r.llamada_id,
                            "content": r.contenido,
                            **({"is_error": True} if r.es_error else {}),
                        }
                        for r in m.resultados
                    ],  # fmt: skip
                }
            )
    return salida


def _input(argumentos: str) -> dict:
    """Nuestro historial guarda los argumentos como TEXTO (como los escribió el modelo, módulo 93); Anthropic quiere un
    objeto. Unos argumentos rotos (de un turno que ya falló) van vacíos: el resultado de error explica el resto."""
    try:
        valor = json.loads(argumentos or "{}")
    except ValueError:
        return {}
    return valor if isinstance(valor, dict) else {}


# ── De la respuesta de Anthropic a la nuestra ──
def respuesta(m, modelo: str, duracion_ms: int) -> RespuestaLLM:
    texto, razonamiento, llamadas, opaco = [], [], [], []
    for b in m.content:
        if b.type == "text":
            texto.append(b.text)
        elif b.type in ("thinking", "redacted_thinking"):
            # Con Claude 5.5 el razonamiento va activado y, por defecto, sin texto (display "omitted"): llega su firma,
            # y hay que devolverlo entero y en orden con el tool_use que lo acompaña
            razonamiento.append(getattr(b, "thinking", "") or "")
            opaco.append(json.dumps(b.model_dump(exclude_none=True), ensure_ascii=False))
        elif b.type == "tool_use":
            llamadas.append(LlamadaTool(id=b.id, nombre=b.name, argumentos=json.dumps(b.input, ensure_ascii=False)))
    motivo = MotivoFin.TOOLS if llamadas else MOTIVOS.get(m.stop_reason, MotivoFin.OTRO)
    return RespuestaLLM(
        mensaje=Mensaje.modelo(texto="".join(texto), llamadas=tuple(llamadas), opaco=tuple(opaco)),
        motivo=motivo,
        uso=uso(m.usage),
        modelo=m.model or modelo,
        duracion_ms=duracion_ms,
        razonamiento="\n".join(r for r in razonamiento if r),
    )


def uso(u) -> Uso:
    """En Anthropic, `input_tokens` es solo lo que va DESPUÉS del último breakpoint: la entrada total es la suma de lo
    leído de la caché, lo escrito en ella y eso. Nuestro Uso.entrada es el total (como en Chat Completions)."""
    leidos = u.cache_read_input_tokens or 0
    escritos = u.cache_creation_input_tokens or 0
    detalle = getattr(u, "output_tokens_details", None)
    return Uso(
        entrada=u.input_tokens + leidos + escritos,
        salida=u.output_tokens,
        razonamiento=(detalle.thinking_tokens or 0) if detalle else 0,
        cache=leidos,
        cache_escrita=escritos,  # a su precio: un 25 % más que la entrada
    )
```

### 2.1 La petición: `cuerpo()` y `mensajes()`

- **`system` como bloque con `cache_control`**: instrucciones y *tools* son el prefijo fijo de cada vuelta (módulo 99); un *breakpoint* al final del *system* lo cachea entero (las *tools* van antes en el orden de la caché).
- **`cache_control` en el nivel superior**: la caché automática pone otro *breakpoint* en el último bloque y lo mueve hacia delante con la conversación. La segunda vuelta de una pregunta lee de la caché todo lo de la primera.
- **`tool_choice: none` en la última vuelta**: como con Groq, ve las *tools* (el historial habla de ellas) y no puede pedirlas.
- **El esquema y las *tools*, en la misma llamada**. Con Groq, `estructurar.py` (módulo 96) hace una llamada más al final; con Claude podría ir en la misma. El *adapter* lo admite; el *agent loop* sigue igual, para que los dos proveedores hagan lo mismo y las *evals* los comparen en igualdad.
- **`temperature`, recortada a 1**: Anthropic va de 0 a 1 (Chat Completions, de 0 a 2).
- **Los argumentos rotos, vacíos**: el historial guarda los argumentos como texto (como los escribió el modelo, módulo 93). Si un turno anterior los escribió mal, su resultado de error ya lo explica; a Anthropic va un objeto vacío, que es lo único válido.

### 2.2 La respuesta: `respuesta()` y `uso()`

- **Bloque a bloque**: el texto se junta, cada `tool_use` es una `LlamadaTool` (con sus argumentos de vuelta a texto JSON, como los del resto del historial) y el `thinking` va a `opaco` (§4).
- **El motivo**: si hay `tool_use`, son *tools*, diga lo que diga `stop_reason`; si no, la tabla `MOTIVOS`. `refusal` es `BLOQUEADA`: el *agent loop* contesta lo que tenga el módulo 94 para eso.
- **El uso, en nuestros términos**: en Anthropic, `input_tokens` es solo lo que va **después** del último *breakpoint*. Nuestro `Uso.entrada` es el total (como en Chat Completions), así que se suman lo leído y lo escrito en la caché; `Uso.cache`, lo leído, y `Uso.cache_escrita`, lo escrito, que cada uno tiene su precio (§5). Así el libro de cuentas (98) y los precios funcionan igual con los dos.

---

## 3. El dominio, con tres campos más

El razonamiento firmado en el `Mensaje` (§4):

```diff
diff --git a/backend/asistente/domain/vo/mensaje.py b/backend/asistente/domain/vo/mensaje.py
--- a/backend/asistente/domain/vo/mensaje.py
+++ b/backend/asistente/domain/vo/mensaje.py
@@ -18,4 +18,7 @@ class Mensaje:
     llamadas: tuple[LlamadaTool, ...] = ()  # solo en mensajes del MODELO
     resultados: tuple[ResultadoTool, ...] = ()  # solo en mensajes TOOL: uno por llamada del turno anterior
+    # Módulo 106: lo que el proveedor pide que se le devuelva TAL CUAL en la siguiente llamada (el razonamiento firmado
+    # de Claude en un turno con tools), como texto JSON que solo entiende su adapter. Para el resto, invisible
+    opaco: tuple[str, ...] = ()
 
     def __post_init__(self):
@@ -35,6 +38,6 @@ class Mensaje:
 
     @classmethod
-    def modelo(cls, texto: str = "", llamadas: tuple[LlamadaTool, ...] = ()) -> "Mensaje":
-        return cls(RolMensaje.MODELO, texto=texto, llamadas=llamadas)
+    def modelo(cls, texto: str = "", llamadas: tuple[LlamadaTool, ...] = (), opaco: tuple[str, ...] = ()) -> "Mensaje":
+        return cls(RolMensaje.MODELO, texto=texto, llamadas=llamadas, opaco=opaco)
 
     @classmethod
```


Y lo escrito en la caché, en el uso y en el precio. Anthropic cobra **escribir** en la caché un 25 % más que la entrada normal (y leerla, un 90 % menos en Haiku 5.5 y un 95 % en Sonnet y Opus 5.5: los precios de `ASISTENTE_PRECIOS`); contarlo como entrada daría un coste que no cuadra con la factura:

```diff
diff --git a/backend/asistente/domain/vo/uso.py b/backend/asistente/domain/vo/uso.py
--- a/backend/asistente/domain/vo/uso.py
+++ b/backend/asistente/domain/vo/uso.py
@@ -9,4 +9,6 @@ class Uso:
     razonamiento: int = 0  # de la salida, los tokens de razonamiento (no se ven, se pagan)
     cache: int = 0  # de la entrada, los servidos desde la caché del proveedor (prompt caching: más baratos)
+    # Módulo 106: de la entrada, los ESCRITOS en la caché (Anthropic los cobra un 25 % más caros; Groq, no)
+    cache_escrita: int = 0
 
     def __add__(self, otro: "Uso") -> "Uso":
@@ -16,4 +18,5 @@ class Uso:
             self.razonamiento + otro.razonamiento,
             self.cache + otro.cache,
+            self.cache_escrita + otro.cache_escrita,
         )
 
diff --git a/backend/asistente/domain/vo/precio.py b/backend/asistente/domain/vo/precio.py
--- a/backend/asistente/domain/vo/precio.py
+++ b/backend/asistente/domain/vo/precio.py
@@ -15,7 +15,11 @@ class Precio:
     salida: Decimal  # el razonamiento se cobra como salida (ya está dentro de Uso.salida)
     cache: Decimal  # entrada servida desde la caché
+    cache_escrita: Decimal | None = None  # módulo 106: escribir en la caché (None: como la entrada)
 
     def coste(self, uso: Uso) -> Decimal:
-        sin_cache = uso.entrada - uso.cache
-        total = sin_cache * self.entrada + uso.cache * self.cache + uso.salida * self.salida
+        sin_cache = uso.entrada - uso.cache - uso.cache_escrita
+        escritura = self.entrada if self.cache_escrita is None else self.cache_escrita
+        total = (
+            sin_cache * self.entrada + uso.cache * self.cache + uso.cache_escrita * escritura + uso.salida * self.salida
+        )
         return (total / MILLON).quantize(Decimal("0.000001"))
```

`cache_escrita` del precio es opcional: Groq no cobra distinto la escritura, y sin ese cuarto precio se cobra como la entrada.

---

## 4. El razonamiento firmado

Claude 5.5 razona **por defecto** y, si no se pide, no enseña el texto (*display* `omitted`): llega un bloque `thinking` vacío con su `signature`. En un turno con *tools*, la documentación es explícita: al devolver el resultado, Claude sigue **la misma respuesta**, así que su razonamiento tiene que ir otra vez, completo, sin tocar y antes del `tool_use` que acompañaba.

Nuestro `Mensaje` no sabe nada de firmas, ni debe: es el idioma del asistente. `opaco` es una tupla de textos JSON que el *adapter* de Anthropic guarda al leer la respuesta y vuelve a poner, tal cual, al mandar el historial. El de Groq ni lo mira: si a mitad de pregunta contesta la reserva (ejercicio 3), Groq recibe el historial sin el razonamiento de Claude, que no es suyo.

> ⚠️ **Entre preguntas, no se guarda.** Las conversaciones (97) guardan texto, *tool calls* y resultados; el razonamiento firmado vive lo que dura una pregunta. La documentación lo permite: lo **exige** dentro de un turno con *tools* y lo **recomienda** entre turnos (la API filtra lo que no necesita), pero fuera de un turno con *tools* se puede omitir. Guardarlo sería guardar algo que no se puede leer, con su tamaño, en cada mensaje.

---

## 5. Prompt caching

![Tres vueltas del agent loop: en la primera se escribe en la caché todo (tools, system, pregunta); en la segunda se lee eso y se escribe lo nuevo (el tool_use y su resultado); en la tercera, lo mismo con la otra tool](img/106-cache.svg)

- **Dos *breakpoints* de los cuatro que se pueden poner**: el del *system* (fijo, el mismo para todas las preguntas del hogar ese día: módulo 99) y el automático, al final.
- **Mínimo, 512 *tokens*** en los modelos 5.5: por debajo no se cachea, sin error (el uso lo dice: cero leídos, cero escritos). El prefijo del chat de Gastos (las instrucciones y veintidós *tools*) pasa de sobra: una pregunta de una sola vuelta ronda los 3.000 *tokens* con el *tokenizer* de gpt-oss (§8 del 103).
- **5 minutos**: el *agent loop* vuelve en segundos y la conversación sigue en minutos. La caché de una hora cuesta el doble de la entrada al escribirla.
- **Lo que cuesta** (Haiku 5.5, dólares por millón): entrada 0,10, escribir en la caché 0,125, leer de ella 0,01, salida 0,50.

Los precios, en los ajustes:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -457,4 +457,7 @@ TICKETS_TAMANO_MAXIMO = 10 * 1024 * 1024  # 10 MB
 ASISTENTE_BASE_URL = env("ASISTENTE_BASE_URL", default="https://api.groq.com/openai/v1")
 GROQ_API_KEY = env("GROQ_API_KEY", default="")
+# Módulo 106: la clave de Anthropic, para los modelos "claude-…" (en ASISTENTE_MODELO, la reserva o el auxiliar). Aparte:
+# se puede usar Claude de principal y Groq de reserva
+ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
 ASISTENTE_MODELO = env("ASISTENTE_MODELO", default="openai/gpt-oss-120b")
 ASISTENTE_TIMEOUT = env.float("ASISTENTE_TIMEOUT", default=30.0)  # segundos por intento
@@ -478,3 +481,9 @@ ASISTENTE_NAGER_URL = env("ASISTENTE_NAGER_URL", default="https://date.nager.at/
 ASISTENTE_PRECIOS = {
     "openai/gpt-oss-120b": ("0.15", "0.60", "0.075"),
+    # Módulo 106: los de Anthropic (platform.claude.com/docs/en/about-claude/pricing, octubre de 2026). Haiku 5.5, el de
+    # las peticiones de hasta 100.000 tokens (más largas cuestan 5 veces más). El cuarto, escribir en la caché de 5
+    # minutos (1,25 veces la entrada): lo escrito no se cobra como entrada normal
+    "claude-opus-5-5": ("4", "20", "0.20", "5"),
+    "claude-sonnet-5-5": ("2", "10", "0.10", "2.50"),
+    "claude-haiku-5-5": ("0.10", "0.50", "0.01", "0.125"),
     "openai/gpt-oss-20b": ("0.075", "0.30", "0.037"),
```


Con números (Haiku 5.5, un prefijo de 2.800 *tokens* en una petición de 3.000, y 100 de salida; es aritmética con la tabla de precios, no una medición): la primera pregunta cuesta un 20 % más que sin caché (escribe el prefijo); las siguientes, un 72 % menos (lo leen). Compensa desde la segunda llamada, que en el *agent loop* es la segunda vuelta de la misma pregunta. Los tests de §8 lo dejan escrito (`test_escribir_en_la_cache_cuesta_mas_que_leerla_y_que_la_entrada`).

---

## 6. Errores y reintentos

`_errores` traduce las excepciones del SDK a las del *port*, como `OpenAICompatibleLLM`:

| Del SDK | Al *port* | Por qué |
|---|---|---|
| `RateLimitError` (429) | `LLMNoDisponibleException` con `retry-after` | La reserva (94) deja fuera ese modelo lo que diga el proveedor |
| `APIStatusError` ≥ 500 (529 incluido: sobrecargado) | `LLMNoDisponibleException` | Transitorio: otro modelo |
| Otro `APIStatusError` (400, 401, 413…) | `PeticionLLMException` | Culpa de la petición: no pasa a la reserva ni abre el circuito |
| `APIConnectionError` | `LLMNoDisponibleException` | Sin respuesta |

Y una diferencia: aquí **reintenta el SDK** (`max_retries=2`, con espera exponencial y el `retry-after`), y en el de Chat Completions, el *adapter* (con tenacity, sin reintentar los 429 porque en Groq pueden ser la cuota diaria). Con Anthropic, un 429 es casi siempre por minuto y un 529 se pasa en segundos:

```python
# asistente/infrastructure/llm/cliente_anthropic.py — el cliente del SDK de Anthropic, uno por proceso (módulo 106)
import functools

import httpx2
from anthropic import Anthropic


@functools.lru_cache(maxsize=4)
def cliente_anthropic(api_key: str, timeout: float) -> Anthropic:
    """Como cliente_del_proceso (módulo 93): uno por proceso, con su conexión abierta. Aquí SÍ reintenta el SDK
    (max_retries=2, con espera exponencial y el retry-after de Anthropic): con Claude no hay una cuota diaria que
    distinguir de la por minuto, y un 529 (sobrecargado) se pasa en segundos. Lo que llega al adapter ya los ha
    agotado, y lo decide la reserva (módulo 94)."""
    return Anthropic(api_key=api_key, timeout=httpx2.Timeout(timeout, connect=5.0), max_retries=2)
```

---

## 7. El *container*

```diff
diff --git a/backend/asistente/infrastructure/container.py b/backend/asistente/infrastructure/container.py
--- a/backend/asistente/infrastructure/container.py
+++ b/backend/asistente/infrastructure/container.py
@@ -208,4 +208,6 @@ from asistente.infrastructure.finanzas.ejecutor_de_propuestas_en_finanzas import
 from asistente.infrastructure.finanzas.exportador_en_finanzas import ExportadorEnFinanzas
 from asistente.infrastructure.hogares.membresias_en_hogares import MembresiasEnHogares
+from asistente.infrastructure.llm.anthropic_llm import AnthropicLLM
+from asistente.infrastructure.llm.cliente_anthropic import cliente_anthropic
 from asistente.infrastructure.llm.cliente_openai import cliente_del_proceso
 from asistente.infrastructure.llm.detector_con_politica import DetectorConPolitica
@@ -235,6 +237,8 @@ from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabaj
 def llm(modelo: str | None = None) -> ILLM:
     """El principal con su reserva (módulo 94); con `modelo`, solo ese (probar_llm --modelo)."""
-    if not settings.GROQ_API_KEY:  # mejor esto, al crear el agente, que un 401 en mitad de una conversación
-        raise ImproperlyConfigured("Falta GROQ_API_KEY: el asistente no puede hablar con ningún modelo.")
+    for m in [modelo] if modelo else [settings.ASISTENTE_MODELO, *settings.ASISTENTE_MODELOS_RESERVA]:
+        if not _clave(m):  # mejor esto, al crear el agente, que un 401 en mitad de una conversación
+            ajuste = "ANTHROPIC_API_KEY" if _proveedor(m) == "anthropic" else "GROQ_API_KEY"
+            raise ImproperlyConfigured(f"Falta {ajuste}: el asistente no puede hablar con {m}.")
     if modelo:
         return LLMSinConexion(_medido(modelo))
@@ -247,3 +251,9 @@ def llm_auxiliar() -> ILLM:
     principal (en Groq, cada modelo tiene su cuota: si el pequeño la agota, el grande suele tenerla)."""
     modelos = [settings.ASISTENTE_MODELO_AUXILIAR, settings.ASISTENTE_MODELO]
+    for m in modelos:  # con Claude de principal, el auxiliar sigue siendo de Groq si no se cambia: necesita su clave
+        if not _clave(m):
+            ajuste = "ANTHROPIC_API_KEY" if _proveedor(m) == "anthropic" else "GROQ_API_KEY"
+            raise ImproperlyConfigured(
+                f"Falta {ajuste}: el asistente no puede hablar con {m} (ASISTENTE_MODELO_AUXILIAR)."
+            )
     return LLMSinConexion(LLMConReserva([(_medido(m), _circuito(m)) for m in modelos]))
@@ -252,5 +262,18 @@ def _medido(modelo: str) -> ILLM:
 def _medido(modelo: str) -> ILLM:
     """Módulo 98: cada modelo, medido (span y métricas GenAI de OpenTelemetry). Sin OTEL_ENABLED no cuesta nada: la API
-    de OpenTelemetry sin SDK no hace nada."""
+    de OpenTelemetry sin SDK no hace nada.
+
+    Módulo 106: el adapter, por el nombre del modelo. Los de Anthropic empiezan por "claude-"; el resto, Chat
+    Completions (Groq u otro compatible). Así se mezclan en la misma cadena de reserva: Claude de principal y Groq de
+    reserva, o al revés, sin un ajuste de "proveedor" que se pueda olvidar."""
+    if _proveedor(modelo) == "anthropic":
+        return LLMMedido(
+            AnthropicLLM(
+                cliente=cliente_anthropic(settings.ANTHROPIC_API_KEY, settings.ASISTENTE_TIMEOUT), modelo=modelo
+            ),
+            proveedor="anthropic",
+            base_url="https://api.anthropic.com",
+            precio=precio,
+        )
     cliente = cliente_del_proceso(settings.ASISTENTE_BASE_URL, settings.GROQ_API_KEY, settings.ASISTENTE_TIMEOUT)
     return LLMMedido(
@@ -262,4 +285,12 @@ def _medido(modelo: str) -> ILLM:
 
 
+def _proveedor(modelo: str) -> str:
+    return "anthropic" if modelo.startswith("claude-") else settings.ASISTENTE_PROVEEDOR
+
+
+def _clave(modelo: str) -> str:
+    return settings.ANTHROPIC_API_KEY if _proveedor(modelo) == "anthropic" else settings.GROQ_API_KEY
+
+
 def _circuito(modelo: str) -> CircuitBreaker:
     """Tres fallos transitorios seguidos (tras los reintentos del adapter) y ese modelo descansa 2 minutos. El estado
@@ -569,4 +600,9 @@ def vigilante() -> Vigilante | None:
     if not settings.ASISTENTE_DETECTOR_INYECCION:
         return None
+    if not settings.GROQ_API_KEY:  # también con Claude de principal: el clasificador es de Groq
+        raise ImproperlyConfigured(
+            "Falta GROQ_API_KEY para el clasificador de inyecciones (ASISTENTE_DETECTOR_INYECCION). "
+            "Sin él, vacía ASISTENTE_DETECTOR_INYECCION: es una decisión, no un descuido."
+        )
     cliente = cliente_del_proceso(settings.ASISTENTE_BASE_URL, settings.GROQ_API_KEY, settings.ASISTENTE_TIMEOUT)
     detector = DetectorPromptGuard(cliente=cliente, modelo=settings.ASISTENTE_DETECTOR_INYECCION)
```

- **Por el nombre del modelo**: `claude-…` es Anthropic. Un ajuste `PROVEEDOR` aparte podría decir "anthropic" con un modelo de Groq; el nombre no se equivoca. `ASISTENTE_PROVEEDOR` (módulo 98) no elige el *adapter*: es la etiqueta de telemetría del servidor compatible con Chat Completions (`groq`, `ollama`…). Lo que decide Anthropic o no es el prefijo `claude-`.
- **Una clave por proveedor**, comprobada **al crear el agente** para **todos** los modelos de la cadena: mejor un `ImproperlyConfigured` con el nombre del ajuste que un 401 la primera vez que caiga el principal. (Que la pregunta ni llegue a empezar lo resuelve el estado del asistente, en el 107.)
- **La telemetría (98)** con `gen_ai.provider.name = "anthropic"`: en Grafana se separan los dos.

Por ejemplo, Claude de principal y Groq de reserva:

```bash
ASISTENTE_MODELO=claude-sonnet-5-5
ASISTENTE_MODELOS_RESERVA=openai/gpt-oss-120b
ANTHROPIC_API_KEY=sk-ant-…
GROQ_API_KEY=gsk_…
```

> ⚠️ **"Claude de principal" no quita Groq de en medio.** Cambiar `ASISTENTE_MODELO` cambia quién contesta, pero no las otras piezas que llaman a un modelo en cada pregunta:
>
> | Pieza | Ajuste | Por defecto | Clave |
> |---|---|---|---|
> | El que contesta | `ASISTENTE_MODELO` | `openai/gpt-oss-120b` | la de su proveedor |
> | La reserva | `ASISTENTE_MODELOS_RESERVA` | `openai/gpt-oss-20b` | la de su proveedor |
> | El auxiliar (títulos, resúmenes, la reescritura del RAG) | `ASISTENTE_MODELO_AUXILIAR` | `openai/gpt-oss-20b` | la de su proveedor |
> | El clasificador de inyecciones (102) | `ASISTENTE_DETECTOR_INYECCION` | Llama Prompt Guard 2 | **siempre `GROQ_API_KEY`**: no hay otro proveedor que lo sirva |
> | El juez de las *evals* (103) | en los tests | Qwen o `gpt-oss-20b` | `GROQ_API_KEY` |
>
> Sin la clave de Groq, el auxiliar fallaría al poner el título, y el clasificador recibiría un 401 en cada texto de terceros: el 102 lo trata como "no disponible" (*fail open*), así que todo lo de terceros pasaría sin revisar, con un aviso en el *log* en cada texto. Por eso `llm_auxiliar()` y `vigilante()` comprueban su clave igual que `llm()`, con los dos últimos cambios del *diff* de arriba: un `ImproperlyConfigured` claro al crear el agente, en lugar de un 401 a mitad de pregunta. El auxiliar comprueba también al principal, que es su reserva.
>
> Para prescindir de Groq del todo, tres ajustes: `ASISTENTE_MODELOS_RESERVA=claude-haiku-5-5` (o vacío, sin reserva), `ASISTENTE_MODELO_AUXILIAR=claude-haiku-5-5` y `ASISTENTE_DETECTOR_INYECCION=` vacío, sabiendo que el último quita una capa de seguridad. El juez de las *evals* (103) sigue en Groq. Con tu configuración más probable (Sonnet de principal, Haiku o `gpt-oss-20b` de auxiliar y la clave de Groq para el clasificador), las dos claves.

Y el SDK, solo en `infrastructure/llm` (import-linter):

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -6,4 +6,5 @@ readme = "README.md"
 requires-python = ">=3.13"
 dependencies = [
+    "anthropic>=2.3.0",  # módulo 106: el SDK oficial de Claude (la Messages API)
     "authlib>=1.9.1",
     "beautifulsoup4>=4.13",
@@ -115,5 +116,5 @@ name = "El dominio y la aplicación no conocen Django, DRF, Celery ni la base de
 type = "forbidden"
 source_modules = ["*.domain", "*.application"]
-forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc", "pyotp", "webauthn", "segno", "cryptography", "openai", "httpx2", "pdfplumber", "docx", "bs4"]
+forbidden_modules = ["django", "rest_framework", "drf_spectacular", "django_filters", "celery", "channels", "psycopg", "opentelemetry", "confluent_kafka", "weasyprint", "pytesseract", "httpx", "authlib", "joserfc", "pyotp", "webauthn", "segno", "cryptography", "openai", "anthropic", "httpx2", "pdfplumber", "docx", "bs4"]
 
 [[tool.importlinter.contracts]]
@@ -229,5 +230,5 @@ name = "El dominio del asistente es Python puro"
 type = "forbidden"
 source_modules = ["asistente.domain"]
-forbidden_modules = ["pydantic", "openai", "httpx2", "tenacity", "markdown_it"]
+forbidden_modules = ["pydantic", "openai", "anthropic", "httpx2", "tenacity", "markdown_it"]
 
 [[tool.importlinter.contracts]]
@@ -236,5 +237,5 @@ name = "Solo infrastructure/llm habla con el proveedor del LLM (y, desde el mód
 type = "forbidden"
 source_modules = ["asistente.application", "asistente.infrastructure.container", "asistente.infrastructure.finanzas", "asistente.infrastructure.hogares", "asistente.infrastructure.tickets", "asistente.infrastructure.api", "asistente.infrastructure.database", "asistente.infrastructure.storage", "asistente.infrastructure.documentos", "asistente.management"]
-forbidden_modules = ["openai", "httpx2", "httpx", "tenacity"]
+forbidden_modules = ["openai", "anthropic", "httpx2", "httpx", "tenacity"]
 allow_indirect_imports = true
 
```

---

## 8. Los tests, sin clave

> ⚠️ **Hasta el §9.2, el *adapter* está sin validar contra la API.** Todo lo de este apartado comprueba que traduce a la forma que **hemos leído** en la documentación, con respuestas escritas a mano: ninguna petición ha llegado a Anthropic. Tres puntos donde la API real puede contestar `400` (o callar) sin que un test lo vea, y que el paso 0 del §9.2 comprueba en cinco minutos: `temperature` junto al razonamiento (en versiones anteriores, con *thinking* no se podía cambiar), `MAX_TOKENS = 4096` con el razonamiento dentro (con esfuerzo alto, puede gastarlo y cortar la respuesta) y `output_tokens_details.thinking_tokens` (se lee con `getattr`: si no existe, `Uso.razonamiento` sería siempre 0, sin fallar).

Sin clave de Anthropic no se puede grabar un *cassette*. Los tests usan **el SDK de verdad** con un transporte de `httpx2` que contesta con la forma que documenta la API (la de las páginas de Messages, *tool use*, *prompt caching* y *streaming*) y apunta lo que recibe. Prueban la traducción en los dos sentidos y el *agent loop* entero encima:

```python
# asistente/tests/llm_claude/respuestas.py — respuestas de la Messages API, como las documenta Anthropic (módulo 106)
"""Los tests del adapter no necesitan clave: van contra respuestas construidas con la forma de la documentación oficial
(platform.claude.com/docs: Messages, tool use, prompt caching, streaming). Son ejemplos de la forma, no mediciones: lo
que contesta la API de verdad lo dice una llamada con clave (test_evals_con_claude.py, opcional)."""

import json


def mensaje(contenido: list[dict], stop_reason: str, *, entrada=1200, salida=80, leidos=0, escritos=0) -> dict:
    return {
        "id": "msg_01XFDUDYJgAACzvnptvVoYEL",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": contenido,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": entrada,
            "output_tokens": salida,
            "cache_creation_input_tokens": escritos,
            "cache_read_input_tokens": leidos,
        },
    }


def tool_use(nombre: str, entrada: dict, id_="toolu_01A09q90qw90lq917835lq9") -> dict:
    return {"type": "tool_use", "id": id_, "name": nombre, "input": entrada}


def texto(t: str) -> dict:
    return {"type": "text", "text": t}


def sse(eventos: list[tuple[str, dict]]) -> bytes:
    return "".join(f"event: {tipo}\ndata: {json.dumps(datos)}\n\n" for tipo, datos in eventos).encode()


def stream_de_texto(trozos: list[str]) -> bytes:
    """El streaming de una respuesta de texto: message_start, un bloque de texto en deltas, message_delta y stop."""
    inicio = mensaje([], None, salida=1)
    eventos = [
        ("message_start", {"type": "message_start", "message": inicio}),
        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": texto("")}),
    ]
    eventos += [
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}})
        for t in trozos
    ]
    eventos += [("content_block_stop", {"type": "content_block_stop", "index": 0}),
                ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                                   "usage": {"output_tokens": 15}}),
                ("message_stop", {"type": "message_stop"})]  # fmt: skip
    return sse(eventos)
```

```python
# backend/asistente/tests/llm_claude/test_anthropic_llm.py
"""Módulo 106: el adapter de Claude, con el SDK oficial y un transporte HTTP falso que contesta como la Messages API
documentada: la traducción de ida (cuerpo) y de vuelta (respuesta, uso, errores) y el agent loop de verdad encima."""

import json
from decimal import Decimal

import httpx2
import pytest
from anthropic import Anthropic

from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.enums.motivo_parada import MotivoParada
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.vo.declaracion_tool import DeclaracionTool
from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.precio import Precio
from asistente.domain.vo.resultado_tool import ResultadoTool
from asistente.domain.vo.uso import Uso
from asistente.infrastructure.llm.anthropic_llm import AnthropicLLM, cuerpo
from asistente.infrastructure.tarifas.tarifas_desde_ajustes import TarifasDesdeAjustes
from asistente.tests.fakes.consultas_de_finanzas_fake import resumen
from asistente.tests.fakes.mundo import HOGAR, SEPTIEMBRE, Mundo, contexto
from asistente.tests.llm_claude.respuestas import mensaje, stream_de_texto, texto, tool_use

TOOL = DeclaracionTool("resumen_mes", "El resumen de un mes.", {"type": "object", "properties": {}})


class Anthropic_:
    """Un cliente del SDK oficial con un transporte que contesta lo que el test quiere y apunta lo que recibe."""

    def __init__(self, *respuestas):
        self.respuestas, self.peticiones = list(respuestas), []
        transporte = httpx2.MockTransport(self._contestar)
        self.cliente = Anthropic(api_key="sin-clave", http_client=httpx2.Client(transport=transporte), max_retries=0)

    def _contestar(self, peticion: httpx2.Request) -> httpx2.Response:
        self.peticiones.append(json.loads(peticion.content))
        r = self.respuestas.pop(0)
        if isinstance(r, httpx2.Response):
            return r
        if isinstance(r, bytes):
            return httpx2.Response(200, content=r, headers={"content-type": "text/event-stream"})
        return httpx2.Response(200, json=r)

    def llm(self) -> AnthropicLLM:
        return AnthropicLLM(cliente=self.cliente, modelo="claude-haiku-5-5")


def test_el_cuerpo_de_la_messages_api():
    p = PeticionLLM(
        sistema="Eres el asistente de Gastos.",
        mensajes=(
            Mensaje.usuario("¿Cuánto en septiembre?"),
            Mensaje.modelo(llamadas=(LlamadaTool("toolu_1", "resumen_mes", '{"mes":"2026-09"}'),
                                     LlamadaTool("toolu_2", "resumen_mes", "{roto"))),
            Mensaje.de_tools((ResultadoTool("toolu_1", "resumen_mes", '{"gastos":"776.59"}'),
                              ResultadoTool("toolu_2", "resumen_mes", '{"error":"…"}', es_error=True))),
        ),
        tools=(TOOL,),
        usar_tools=False,
        esquema=EsquemaRespuesta("respuesta", {"type": "object"}),
        esfuerzo=EsfuerzoDeRazonamiento.BAJO,
        temperatura=1.5,
    )  # fmt: skip
    c = cuerpo("claude-haiku-5-5", p)
    assert c["system"] == [
        {"type": "text", "text": "Eres el asistente de Gastos.", "cache_control": {"type": "ephemeral"}}
    ]
    assert c["cache_control"] == {"type": "ephemeral"}  # la caché automática, que avanza con la conversación
    assert c["tools"] == [
        {"name": "resumen_mes", "description": "El resumen de un mes.", "input_schema": TOOL.parametros}
    ]
    assert c["tool_choice"] == {"type": "none"}  # la última vuelta: ve las tools, no las pide
    assert c["output_config"] == {"format": {"type": "json_schema", "schema": {"type": "object"}}, "effort": "low"}
    assert (c["temperature"], c["max_tokens"]) == (1.0, 4096)
    usuario, asistente, resultados = c["messages"]
    assert asistente["content"] == [
        {"type": "tool_use", "id": "toolu_1", "name": "resumen_mes", "input": {"mes": "2026-09"}},
        {"type": "tool_use", "id": "toolu_2", "name": "resumen_mes", "input": {}},  # el roto, vacío
    ]
    assert resultados == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"gastos":"776.59"}'},
        {"type": "tool_result", "tool_use_id": "toolu_2", "content": '{"error":"…"}', "is_error": True},
    ]}  # fmt: skip


def test_sin_cache_ni_un_cache_control():
    c = cuerpo("claude-haiku-5-5", PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("y"),)), cache=False)
    assert "cache_control" not in c and "cache_control" not in c["system"][0]


def test_la_respuesta_tool_use_y_el_uso_con_cache():
    api = Anthropic_(mensaje([texto("Voy a mirarlo."), tool_use("resumen_mes", {"mes": "2026-09"})], "tool_use",
                             entrada=40, salida=60, leidos=2800, escritos=0))  # fmt: skip
    r = api.llm().generar(PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("¿Septiembre?"),), tools=(TOOL,)))
    assert r.motivo == MotivoFin.TOOLS
    assert r.llamadas == (LlamadaTool("toolu_01A09q90qw90lq917835lq9", "resumen_mes", '{"mes": "2026-09"}'),)
    assert r.texto == "Voy a mirarlo."
    assert r.uso == Uso(entrada=2840, salida=60, cache=2800)  # entrada total = sin caché + leídos + escritos


@pytest.mark.parametrize(
    ("stop", "motivo"),
    [("end_turn", MotivoFin.FIN), ("max_tokens", MotivoFin.LIMITE_TOKENS), ("refusal", MotivoFin.BLOQUEADA),
     ("model_context_window_exceeded", MotivoFin.LIMITE_TOKENS)],
)  # fmt: skip
def test_los_stop_reason(stop, motivo):
    r = (
        Anthropic_(mensaje([texto("…")], stop))
        .llm()
        .generar(PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("y"),)))
    )
    assert r.motivo == motivo


def test_los_errores_del_sdk_traducidos():
    p = PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("y"),))
    error = {"type": "error", "error": {"type": "rate_limit_error", "message": "Number of request tokens has exceeded"}}
    con_espera = Anthropic_(httpx2.Response(429, json=error, headers={"retry-after": "7"})).llm()
    with pytest.raises(LLMNoDisponibleException) as e:
        con_espera.generar(p)
    assert e.value.reintentar_en == 7.0
    with pytest.raises(LLMNoDisponibleException):  # 529: overloaded
        Anthropic_(httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error"}})).llm().generar(p)
    with pytest.raises(PeticionLLMException):
        Anthropic_(
            httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error"}})
        ).llm().generar(p)


def test_en_streaming_el_texto_sale_a_trozos():
    trozos = []
    r = (
        Anthropic_(stream_de_texto(["En septiembre ", "gastasteis ", "776,59 €."]))
        .llm()
        .generar_en_streaming(PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("y"),)), trozos.append)
    )
    assert trozos == ["En septiembre ", "gastasteis ", "776,59 €."]
    assert (r.texto, r.motivo) == ("En septiembre gastasteis 776,59 €.", MotivoFin.FIN)


def test_el_agent_loop_con_claude_sin_cambiar_nada():
    mundo = Mundo()
    mundo.finanzas.resumenes[(HOGAR, SEPTIEMBRE)] = resumen(SEPTIEMBRE, gastos="776.59")
    api = Anthropic_(
        mensaje([tool_use("resumen_mes", {"mes": "2026-09"})], "tool_use"),
        mensaje([texto("En septiembre gastasteis 776,59 €.")], "end_turn"),
    )
    from asistente.application.agent.agente import Agente

    r = Agente(llm=api.llm(), tools=mundo.tools()).responder((Mensaje.usuario("¿Septiembre?"),), contexto())

    assert (r.texto, r.motivo, r.iteraciones) == ("En septiembre gastasteis 776,59 €.", MotivoParada.FIN, 2)
    segunda = api.peticiones[1]["messages"]
    assert segunda[1]["content"][0]["type"] == "tool_use"
    assert segunda[2]["content"][0]["tool_use_id"] == "toolu_01A09q90qw90lq917835lq9"
    assert json.loads(segunda[2]["content"][0]["content"])["gastos"] == "776.59"


def test_la_clave_de_anthropic_no_se_graba_en_los_cassettes():
    from asistente.tests.conftest import vcr_config

    assert "x-api-key" in vcr_config.__wrapped__()["filter_headers"]  # Anthropic no usa Authorization


def test_el_razonamiento_firmado_vuelve_entero_con_su_tool_use():
    """Claude 5.5 razona por defecto y, sin pedirlo, sin texto (display "omitted"): llega un bloque `thinking` vacío con
    su firma. En un turno con tools, hay que devolverlo tal cual, antes del tool_use."""
    mundo = Mundo()
    mundo.finanzas.resumenes[(HOGAR, SEPTIEMBRE)] = resumen(SEPTIEMBRE, gastos="776.59")
    pensado = {"type": "thinking", "thinking": "", "signature": "EqQBCgIYAhIM1gbcDa9GJwZA2b3hGgxBdjrkzLoky3dl1pk"}
    api = Anthropic_(
        mensaje([pensado, tool_use("resumen_mes", {"mes": "2026-09"})], "tool_use"),
        mensaje([texto("En septiembre gastasteis 776,59 €.")], "end_turn"),
    )
    from asistente.application.agent.agente import Agente

    r = Agente(llm=api.llm(), tools=mundo.tools()).responder((Mensaje.usuario("¿Septiembre?"),), contexto())

    assert r.motivo == MotivoParada.FIN
    asistente = api.peticiones[1]["messages"][1]
    assert asistente["content"][0] == pensado  # primero, y sin tocar una coma
    assert asistente["content"][1]["type"] == "tool_use"


def test_escribir_en_la_cache_cuesta_mas_que_leerla_y_que_la_entrada():
    """La primera pregunta escribe el prefijo (1,25×), las siguientes lo leen (0,1×)."""
    haiku = TarifasDesdeAjustes().precio("claude-haiku-5-5")
    assert haiku == Precio(Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125"))
    primera = Uso(entrada=3000, salida=100, cache_escrita=2800)
    siguiente = Uso(entrada=3000, salida=100, cache=2800)
    sin_cache = Uso(entrada=3000, salida=100)
    assert haiku.coste(primera) == Decimal("0.000420")  # 200 × 0,10 + 2.800 × 0,125 + 100 × 0,50, por millón
    assert haiku.coste(siguiente) == Decimal("0.000098")
    assert haiku.coste(sin_cache) == Decimal("0.000350")
    sin_precio_de_escritura = Precio(Decimal("0.15"), Decimal("0.60"), Decimal("0.075"))  # Groq: como la entrada
    assert sin_precio_de_escritura.coste(primera) == sin_precio_de_escritura.coste(sin_cache)


def test_el_uso_de_claude_separa_lo_escrito_en_la_cache():
    api = Anthropic_(mensaje([{"type": "text", "text": "Hola."}], "end_turn", entrada=50, salida=5, escritos=2900))
    r = api.llm().generar(PeticionLLM(sistema="x", mensajes=(Mensaje.usuario("y"),)))
    assert r.uso == Uso(entrada=2950, salida=5, cache_escrita=2900)
```

`test_la_clave_de_anthropic_no_se_graba_en_los_cassettes` comprueba la clave: Anthropic la manda en `x-api-key`, y el filtro de los *cassettes* del módulo 93 solo quitaba `Authorization`:

```diff
diff --git a/backend/asistente/tests/conftest.py b/backend/asistente/tests/conftest.py
--- a/backend/asistente/tests/conftest.py
+++ b/backend/asistente/tests/conftest.py
@@ -27,5 +27,6 @@ logging.getLogger("vcr").setLevel(logging.WARNING)  # en INFO, una línea (con e
 def vcr_config():
     return {
-        "filter_headers": ["authorization", "cookie"],
+        # Módulo 106: Anthropic manda la clave en x-api-key, no en Authorization. Sin esto, se grabaría en el cassette
+        "filter_headers": ["authorization", "x-api-key", "cookie"],
         "before_record_response": _limpiar_respuesta,
         "match_on": ["method", "scheme", "host", "path", "query", "body"],
@@ -52,4 +53,5 @@ def clave(settings):
     settings.ASISTENTE_BASE_URL = "https://api.groq.com/openai/v1"
     settings.ASISTENTE_MODELO = "openai/gpt-oss-120b"
+    settings.ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY") or "sin-clave-en-los-tests"  # módulo 106
```

Y el *container*:

```python
# backend/asistente/tests/infrastructure/test_container.py (extracto)
def test_claude_por_el_nombre_del_modelo_y_con_su_clave(settings):
    """Módulo 106: "claude-…" va a Anthropic con ANTHROPIC_API_KEY; el resto, a Chat Completions. Se mezclan en la
    misma cadena de reserva."""
    from asistente.infrastructure.llm.anthropic_llm import AnthropicLLM

    settings.ASISTENTE_MODELO, settings.ASISTENTE_MODELOS_RESERVA = "claude-sonnet-5-5", ["openai/gpt-oss-120b"]
    settings.GROQ_API_KEY, settings.ANTHROPIC_API_KEY = "clave-groq", ""
    with pytest.raises(ImproperlyConfigured, match="Falta ANTHROPIC_API_KEY: .* claude-sonnet-5-5"):
        container.llm()
    settings.ANTHROPIC_API_KEY = "clave-anthropic"
    principal, reserva = (m.dentro for m, _ in container.llm().dentro.modelos)
    assert (type(principal), principal.modelo) == (AnthropicLLM, "claude-sonnet-5-5")
    assert (type(reserva), reserva.modelo) == (OpenAICompatibleLLM, "openai/gpt-oss-120b")
    assert container.precio("claude-haiku-5-5").cache < container.precio("claude-haiku-5-5").entrada


def test_con_claude_de_principal_el_auxiliar_y_el_clasificador_piden_la_clave_de_groq(settings):
    """Módulo 106: cambiar ASISTENTE_MODELO no mueve el auxiliar ni el clasificador, que siguen en Groq."""
    settings.ASISTENTE_MODELO, settings.ASISTENTE_MODELOS_RESERVA = "claude-sonnet-5-5", []
    settings.GROQ_API_KEY, settings.ANTHROPIC_API_KEY = "", "clave-anthropic"
    settings.ASISTENTE_MODELO_AUXILIAR = "openai/gpt-oss-20b"
    settings.ASISTENTE_DETECTOR_INYECCION = "meta-llama/llama-prompt-guard-2-86m"
    container.llm()  # el principal tiene su clave
    with pytest.raises(ImproperlyConfigured, match="Falta GROQ_API_KEY: .* openai/gpt-oss-20b"):
        container.llm_auxiliar()
    with pytest.raises(ImproperlyConfigured, match="Falta GROQ_API_KEY para el clasificador"):
        container.vigilante()

    # Todo en Claude y sin clasificador (una decisión explícita): ya no hace falta la de Groq
    settings.ASISTENTE_MODELO_AUXILIAR, settings.ASISTENTE_DETECTOR_INYECCION = "claude-haiku-5-5", ""
    auxiliar, principal = (m.modelo for m, _ in container.llm_auxiliar().dentro.modelos)
    assert (auxiliar, principal) == ("claude-haiku-5-5", "claude-sonnet-5-5")
    assert container.vigilante() is None
```

Lo que imprimen:

```text
============================= test session starts ==============================
collecting ... collected 14 items
asistente/tests/llm_claude/test_anthropic_llm.py::test_el_cuerpo_de_la_messages_api PASSED [  7%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_sin_cache_ni_un_cache_control PASSED [ 14%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_la_respuesta_tool_use_y_el_uso_con_cache PASSED [ 21%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_los_stop_reason[end_turn-fin] PASSED [ 28%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_los_stop_reason[max_tokens-limite_tokens] PASSED [ 35%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_los_stop_reason[refusal-bloqueada] PASSED [ 42%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_los_stop_reason[model_context_window_exceeded-limite_tokens] PASSED [ 50%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_los_errores_del_sdk_traducidos PASSED [ 57%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_en_streaming_el_texto_sale_a_trozos PASSED [ 64%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_el_agent_loop_con_claude_sin_cambiar_nada PASSED [ 71%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_la_clave_de_anthropic_no_se_graba_en_los_cassettes PASSED [ 78%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_el_razonamiento_firmado_vuelve_entero_con_su_tool_use PASSED [ 85%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_escribir_en_la_cache_cuesta_mas_que_leerla_y_que_la_entrada PASSED [ 92%]
asistente/tests/llm_claude/test_anthropic_llm.py::test_el_uso_de_claude_separa_lo_escrito_en_la_cache PASSED [100%]
======================== 14 passed in 0.38s =========================
```

> ⚠️ **Lo que estos tests no prueban** es que la API conteste así hoy: las respuestas están escritas con la documentación, y los números de uso que llevan son ejemplos de la forma, no mediciones. Eso solo lo dice una llamada real con tu clave (§9) y, si Claude entra en la cadena de producción, las *evals* semanales (103).

---

## 9. Comparar con Groq

El golden set del 103, con Haiku 5.5 y Sonnet 5.5, juzgado por Qwen (otra familia que los dos), preparado para grabarse en *cassettes* como los de Groq:

```python
# backend/asistente/tests/evals/test_evals_con_claude.py
"""Módulo 106 (opcional, con cuenta de Anthropic): el mismo golden set del 103 con Claude (Haiku 5.5 y Sonnet 5.5),
juzgado por Qwen (otra familia), para compararlo con los de Groq (test_evals_con_groq.py, §8 del 103): aciertos por
categoría, tokens (con los leídos de la caché) y coste.

Con ANTHROPIC_API_KEY y GROQ_API_KEY (la de Groq, para el juez) en el entorno, la primera vez se graba:

    uv run pytest asistente/tests/evals/test_evals_con_claude.py --record-mode=once -s

Cada test imprime su informe; copiado en SALIDA_HAIKU y SALIDA_SONNET, desde ahí se reproduce sin red ni clave.
Sin cassette, los dos se saltan con su motivo (no fallan), salvo al grabar: el CI sigue verde.
"""

from pathlib import Path

import pytest

from asistente.tests.evals.test_evals_con_groq import golden

CASSETTES = Path(__file__).parent / "cassettes" / "test_evals_con_claude"


def grabado_o_grabando(nombre: str):
    """Se ejecuta con su cassette, o al grabarlo (--record-mode=once). Tener ANTHROPIC_API_KEY en el .env no basta."""
    return pytest.mark.skipif(
        f"not (CASSETTES / {nombre + '.yaml'!r}).exists() and config.getoption('--record-mode') in (None, 'none')",
        reason="Opcional (módulo 106): sin cassette grabado; con tu clave, --record-mode=once -s",
    )


pytestmark = [pytest.mark.vcr, pytest.mark.usefixtures("clave"), pytest.mark.django_db]


@grabado_o_grabando("test_claude_haiku")
def test_claude_haiku(casa):
    salida, _ = golden(casa, "claude-haiku-5-5")
    assert salida == SALIDA_HAIKU


@grabado_o_grabando("test_claude_sonnet")
def test_claude_sonnet(casa):
    salida, _ = golden(casa, "claude-sonnet-5-5")
    assert salida == SALIDA_SONNET


SALIDA_HAIKU = ""
SALIDA_SONNET = ""
```

Sin *cassette*, salvo al grabar, los dos tests **se saltan con su motivo** (no fallan), aunque tengas `ANTHROPIC_API_KEY` en el `.env`: el CI sigue verde, y quien no use Claude no tiene nada que hacer. Es lo que se ve sin clave:

```text
ss                                                                       [100%]
=========================== short test summary info ============================
SKIPPED [1] asistente/tests/evals/test_evals_con_claude.py:33: Opcional (módulo 106): sin cassette grabado; con tu clave, --record-mode=once -s
SKIPPED [1] asistente/tests/evals/test_evals_con_claude.py:39: Opcional (módulo 106): sin cassette grabado; con tu clave, --record-mode=once -s
2 skipped in 0.02s
```

### 9.1 Qué mirar en una respuesta: dos vueltas, con la forma documentada

Antes de gastar nada, el mismo transporte del §0 con **dos vueltas** del *agent loop*: la primera pide una *tool* (con su razonamiento firmado), la segunda contesta. Sirve para saber qué buscar cuando lo hagas con tu clave: qué lleva la segunda petición y cómo se leen los campos de la caché.

```python
"""Dos vueltas del agent loop contra la Messages API, sin clave: el SDK oficial con un transporte que contesta con la
forma documentada. Para saber qué mirar cuando lo hagas con tu clave: qué va en la segunda petición (el razonamiento
firmado y el tool_result) y cómo se leen los campos de la caché. Los números del uso están ESCRITOS A MANO."""

import json

import httpx2
from anthropic import Anthropic

PRECIO = {"entrada": 0.10, "escribir": 0.125, "leer": 0.01, "salida": 0.50}  # Haiku 5.5, $ por millón (≤ 100.000)
PENSADO = {"type": "thinking", "thinking": "", "signature": "EqQBCgIYAhIM"}
RESPUESTAS = [  # la forma de platform.claude.com/docs (Messages, tool use, prompt caching); el uso, inventado
    {"content": [PENSADO, {"type": "tool_use", "id": "toolu_01", "name": "resumen_mes", "input": {"mes": "2026-09"}}],
     "stop_reason": "tool_use",
     "usage": {"input_tokens": 0, "cache_creation_input_tokens": 2850, "cache_read_input_tokens": 0, "output_tokens": 60}},
    {"content": [{"type": "text", "text": "En septiembre gastasteis 776,59 €."}],
     "stop_reason": "end_turn",
     "usage": {"input_tokens": 0, "cache_creation_input_tokens": 160, "cache_read_input_tokens": 2850, "output_tokens": 40}},
]  # fmt: skip


def servidor(peticion: httpx2.Request) -> httpx2.Response:
    cuerpo = json.loads(peticion.content)
    bloques = [[b["type"] for b in m["content"]] if isinstance(m["content"], list) else "texto" for m in cuerpo["messages"]]
    print("→ messages:", bloques)
    r = RESPUESTAS.pop(0)
    return httpx2.Response(200, json={"id": "msg_01", "type": "message", "role": "assistant", "model": cuerpo["model"],
                                      "stop_sequence": None, **r})  # fmt: skip


def coste(u, con_cache=True) -> float:
    if not con_cache:  # lo mismo sin caché: todo a precio de entrada
        entrada = u.input_tokens + u.cache_creation_input_tokens + u.cache_read_input_tokens
        return (entrada * PRECIO["entrada"] + u.output_tokens * PRECIO["salida"]) / 1e6
    return (u.input_tokens * PRECIO["entrada"] + u.cache_creation_input_tokens * PRECIO["escribir"]
            + u.cache_read_input_tokens * PRECIO["leer"] + u.output_tokens * PRECIO["salida"]) / 1e6  # fmt: skip


cliente = Anthropic(api_key="sin-clave", http_client=httpx2.Client(transport=httpx2.MockTransport(servidor)))
tools = [{"name": "resumen_mes", "description": "El resumen de un mes.",
          "input_schema": {"type": "object", "properties": {"mes": {"type": "string"}}, "required": ["mes"]}}]  # fmt: skip
sistema = [{"type": "text", "text": "Eres el asistente de Gastos. " * 40, "cache_control": {"type": "ephemeral"}}]
mensajes = [{"role": "user", "content": "¿Cuánto gastamos en septiembre?"}]
for vuelta in (1, 2):
    m = cliente.messages.create(model="claude-haiku-5-5", max_tokens=4096, system=sistema, tools=tools,
                                messages=mensajes, cache_control={"type": "ephemeral"})  # fmt: skip
    u = m.usage
    print(f"← vuelta {vuelta}: {m.stop_reason}; escritos {u.cache_creation_input_tokens}, "
          f"leídos {u.cache_read_input_tokens}, sin caché {u.input_tokens}, salida {u.output_tokens}; "
          f"{coste(u):.6f} $ (sin caché, {coste(u, con_cache=False):.6f} $)")  # fmt: skip
    if m.stop_reason == "tool_use":  # el contenido entero (thinking incluido) y los resultados en un mensaje user
        mensajes += [{"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in m.content]},
                     {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_01",
                                                   "content": '{"gastos": "776.59"}'}]}]  # fmt: skip
```

```text
→ messages: ['texto']
← vuelta 1: tool_use; escritos 2850, leídos 0, sin caché 0, salida 60; 0.000386 $ (sin caché, 0.000315 $)
→ messages: ['texto', ['thinking', 'tool_use'], ['tool_result']]
← vuelta 2: end_turn; escritos 160, leídos 2850, sin caché 0, salida 40; 0.000068 $ (sin caché, 0.000321 $)
```

> 💡 **Los números de uso de este laboratorio están escritos a mano** (2.850 escritos, luego leídos): enseñan la forma y la cuenta, no lo que gasta Gastos con Claude. Lo que sí es de verdad es la petición que construye el SDK y la aritmética con los precios del §5.

Lo que tienes que ver:

- **La segunda petición lleva el `thinking` y el `tool_use`** de la primera, en ese orden, y el `tool_result` en un mensaje `user` (§4).
- **La primera vuelta escribe en la caché y la segunda lee**: con la caché automática, el *breakpoint* avanza y la segunda vuelta solo escribe lo nuevo (el `tool_use` y su resultado).
- **La primera vuelta cuesta más que sin caché** (escribir es 1,25 veces la entrada) **y la segunda, mucho menos**. La pregunta entera sale más barata en cuanto hay una segunda vuelta, y el libro de cuentas lo refleja: lo escrito, a su precio (§3).

### 9.2 Con tu clave (pasos guiados)

Si tienes cuenta de Anthropic (de pago), esto es lo que hay que hacer para ver a Claude de verdad en Gastos. Todo en `backend/`.

**1. La clave, sin que salga por pantalla.** Créala en la consola de Anthropic (*API keys*) y ponla en `backend/.env` (está en `.gitignore`) con el editor, no con `echo` (se quedaría en el historial de la terminal). Para comprobar que está sin enseñarla:

```bash
cd backend
grep -c '^ANTHROPIC_API_KEY=sk-ant-' .env        # 1: está (no imprime la clave)
set -a; . ./.env; set +a                         # al entorno de esta terminal, para pytest
```

Pon también un límite de gasto en la consola: el golden set son siete preguntas con varias vueltas cada una, por modelo.

**Paso 0, antes de gastar en el golden set: los tres puntos sin validar (§8).** Una pregunta cada uno, con el comando del módulo 94:

```bash
M=claude-haiku-5-5
uv run python manage.py probar_llm "¿Cuánto es 17 × 23?" --modelo $M --temperatura 0 --esfuerzo alto  # temperature + razonamiento
uv run python manage.py probar_llm "Ayer, 3,40 € en churros" --modelo $M --estructurado               # output_config con el schema
uv run python manage.py probar_llm "Explica qué es un presupuesto" --modelo $M --esfuerzo alto --max-tokens 4096  # ¿se corta?
uv run python manage.py preguntar "¿Cuánto gastamos en septiembre?" --email demo@example.com --hogar 1 --modelo $M  # tool_use
```

Si alguno da `400`, el mensaje dice qué campo sobra: se arregla en `cuerpo()` antes de seguir. Mira además la línea del uso: con razonamiento, `razonamiento` no debería ser 0 (si lo es, `thinking_tokens` no existe con ese nombre). Y si la tercera sale cortada (`max_tokens` como motivo de fin), `MAX_TOKENS` es poco con esfuerzo alto.

**2. Una pregunta del chat, para ver la caché en la segunda vuelta.** `preguntar` (módulo 94) ejecuta el agente entero (el *prompt*, las *tools* de consulta, el *agent loop*) contra los datos de un hogar, y enseña cada vuelta:

```bash
uv run python manage.py seed      # si tu base de datos no tiene datos: "Hogar N con … movimientos para demo@example.com"
uv run python manage.py preguntar "¿Cuánto gastamos en septiembre?" --email demo@example.com --hogar 1 --modelo claude-haiku-5-5
uv run python manage.py preguntar "¿Cuánto gastamos en septiembre?" --email demo@example.com --hogar 1 --modelo claude-haiku-5-5
```

Con el `--hogar` que dijo `seed` (aquí, 1). Qué deberías observar y cómo leerlo:

- **Dos vueltas o más** (`vuelta 1 · claude-haiku-5-5 · … · tools`, la *tool* que pide, y `vuelta 2 · … · fin`) y, en la línea final, `tokens: entrada N (M de caché)`. `M` son los leídos de la caché en toda la pregunta: si es mayor que cero, la segunda vuelta leyó el prefijo que escribió la primera.
- **La segunda ejecución, antes de 5 minutos**, lee también en la primera vuelta el prefijo fijo (instrucciones y *tools*): `M` sube.
- **Si no aparece el paréntesis `(… de caché)`**, no se leyó nada de la caché (`preguntar` solo lo imprime si es mayor que cero): el prefijo no llega a los 512 *tokens* (con el chat de Gastos, no debería pasar), algo variable va antes del *breakpoint* (el módulo 99: la fecha, el nombre) o han pasado más de 5 minutos.
- **El coste**: lo leído y lo escrito en la caché, cada uno a su precio. Compáralo con el uso de ese día en la consola de Anthropic: tienen que cuadrar.

**3. El golden set con Haiku 5.5 y Sonnet 5.5.** Necesita también la clave de Groq (`GROQ_API_KEY`), porque el juez es Qwen:

```bash
uv run pytest asistente/tests/evals/test_evals_con_claude.py --record-mode=once -s
grep -rlF "$ANTHROPIC_API_KEY" asistente/tests/evals/cassettes | wc -l     # 0: la clave no está en los cassettes
```

- **La primera vez, los dos tests imprimen su informe y fallan** en el `assert`: `SALIDA_HAIKU` y `SALIDA_SONNET` están vacías. Es lo esperado. Copia cada informe en su variable y vuelve a lanzarlo: ahora se reproduce desde el *cassette*, sin red. Con `unset ANTHROPIC_API_KEY`, sigue pasando (ya hay *cassette*, no se salta).
- **Si da 429** (de Anthropic por minuto, o de Qwen por *tokens* de salida en la capa gratuita de Groq), `PAUSA=45` antes del comando, como en el 103.

Cómo interpretarlo, junto a las tablas de `gpt-oss-120b`, `gpt-oss-20b` y Qwen del §8 del 103:

- **Aciertos por categoría**, no el total: dos modelos con la misma nota pueden fallar en cosas distintas (cifras, trayectoria, negarse a lo que no puede).
- **Los *tokens* y las vueltas** (por caso y la mediana): el *tokenizer* de Claude no es el de gpt-oss, así que la misma pregunta no da los mismos *tokens*. Compara costes, no *tokens*.
- **El coste por pregunta acertada**, no el precio por millón: el informe no lo calcula; sale del uso de esa ejecución en la consola de Anthropic (con la caché ya separada) dividido entre los aprobados. Un modelo más caro que acierta más, o que da menos vueltas, puede salir más barato por respuesta buena.
- **Una ejecución es una muestra**: para decidir, varias (pass@k y pass^k, ejercicios del 103). Y la puerta del CI sigue siendo la de Groq (`linea_base.yaml`): esto compara, no cambia el modelo de producción.

---

## 10. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| Que el *adapter* no traduzca bien | Tests con el SDK de verdad y la forma documentada | Una llamada real con tu clave (§9.2) |
| La clave en un *cassette* | `x-api-key` filtrada, con su test | — |
| El razonamiento firmado perdido | `Mensaje.opaco` y su test | — |
| Coste de la caché mal contado | Lo leído y lo escrito, cada uno a su precio | La caché de una hora, con su precio (ejercicio 1) |
| Peticiones que no caben | `max_tokens` siempre; `model_context_window_exceeded` → límite | Contar antes de enviar (ejercicio 2) |
| Claude cae a mitad de pregunta | La reserva (94) con modelos de los dos | Probarlo (ejercicio 3) |
| Haiku 5.5 con *prompts* de más de 100.000 *tokens* | — (Gastos no llega) | Cinco veces más caro: la tabla de precios tendría que saber la longitud |
| Proveedores con cuotas distintas | La reserva y el *circuit breaker* por modelo | Cuotas por proveedor en el plan (107) |
| Datos del hogar a otro proveedor | Los mismos que a Groq: solo lo que devuelven las *tools* | El aviso de privacidad, con los dos (107) |

Dos decisiones para defender:

- **¿Por qué no un *gateway* (LiteLLM, OpenRouter) o la API compatible con OpenAI de Anthropic?** Porque lo que hace distinto a cada proveedor es justo lo que se pierde al pasar por una API común: el razonamiento firmado, la caché explícita con su uso, `output_config`. Un *adapter* de doscientas líneas con el SDK oficial lo usa todo y se prueba solo. Un *gateway* compensa con muchos proveedores y muchos equipos, a cambio de una dependencia más en el camino de cada pregunta.
- **¿Por qué el mismo *agent loop* y no las herramientas de servidor de Anthropic (búsqueda web, ejecución de código)?** Porque nuestras *tools* son nuestras (los datos del hogar, con su `Actor`) y las barreras (102) están en el bucle. Las de servidor se ejecutan en Anthropic, fuera de esas barreras: para Gastos, nada que ganar.

---

## 11. Lo que se comprobó

Todo con el código de los *commits* `106` y `106 ejercicios` (y sus arreglos, que el texto incluye), el 30 y el 31 de octubre y el 1 de noviembre de 2026:

- `uv run pytest`: todos los tests de *backend* en verde. **4 se saltan**: 1 sin Kafka, el de Groq del 100b sin su *cassette* y los **2 de `test_evals_con_claude.py`, sin `ANTHROPIC_API_KEY` ni *cassette*** (la salida del §9). Los de `llm_claude/` (el *adapter* contra la forma documentada) y los del ejercicio 3 pasan. Vitest y Playwright: sin cambios en el *frontend* (94 y 33).
- Los dos laboratorios (§0 y §9.1), con `anthropic` 2.3.0: la petición, de verdad; la respuesta, con la forma documentada y el uso escrito a mano.
- Contra la documentación oficial de Anthropic, el 30 de octubre (platform.claude.com/docs/en/about-claude/models para los identificadores; …/about-claude/pricing para los precios y la caché; …/build-with-claude/prompt-caching para el mínimo y los *breakpoints*; …/build-with-claude/extended-thinking para el razonamiento y su firma). Son datos que caducan: `ASISTENTE_PRECIOS_REVISADOS = "2026-10"` en los ajustes, y un *system check* (`asistente.W001`) avisa al arrancar cuando han pasado más de seis meses: los identificadores `claude-haiku-5-5`, `claude-sonnet-5-5` y `claude-opus-5-5`; los precios (con el tramo de Haiku 5.5 por encima de 100.000 *tokens*) y los de la caché (escribir, 1,25 veces la entrada; leer, 0,1 en Haiku 5.5 y 0,05 en Sonnet y Opus 5.5); el mínimo de 512 *tokens* para cachear, los cuatro *breakpoints* y la caché automática; el razonamiento por defecto con `display` `omitted` y su firma; `output_config.effort` y `output_config.format` junto a las *tools*; los `stop_reason` y `count_tokens`.
- Lo que solo puede decir una llamada real a Claude (cómo puntúa en el golden set, cuánto lee de la caché el chat de Gastos) no sale en este documento como número: es el §9.2, con tu cuenta.
- `uv run lint-imports`: 30 contratos, ninguno roto (`anthropic`, prohibido fuera de `infrastructure/llm`). `makemigrations --check`: sin cambios.

---

## ✅ Resultado del módulo

El asistente puede hablar con **Claude** sin que el *agent loop*, las *tools*, los *prompts* ni las *evals* se enteren: `AnthropicLLM` traduce a la **Messages API** con el SDK oficial (*system* aparte, bloques `tool_use` y `tool_result`, `stop_reason`, `output_config` para el *schema* y el esfuerzo), devuelve tal cual el **razonamiento firmado** en los turnos con *tools* (`Mensaje.opaco`), **cachea** el prefijo y la conversación con `cache_control` y cuenta su uso y su precio, y traduce los errores a los del *port*. El *container* elige por el nombre del modelo, con una clave por proveedor, así que la reserva puede mezclar Claude y Groq. Los tests usan el SDK de verdad con la forma documentada de la API (**sin validar contra la API real** hasta el paso 0 del §9.2), la clave no se graba nunca en un *cassette*, y el golden set queda preparado: sin clave se salta, y con una cuenta de Anthropic se graba y se compara con Groq siguiendo los pasos del §9.2.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| El *system* como un mensaje más | 400: `system` no es un rol de `messages` | Parámetro `system` aparte |
| Los argumentos como texto | 400 al mandar el historial con un `tool_use` | `input` como objeto (`json.loads`) |
| Un mensaje por resultado de *tool* | 400 o Claude que no ve todos los resultados | Todos en un mensaje `user`, primero |
| Perder el bloque `thinking` | Error al devolver un `tool_result`, o un turno sin razonamiento | Guardarlo y devolverlo tal cual (`opaco`) |
| Sin `max_tokens`, o muy justo | 400; o una respuesta cortada por el razonamiento | Siempre, con sitio para razonar |
| Contar `input_tokens` como la entrada | Un coste mucho más bajo que la factura (lo leído de la caché no está ahí) | Sumar los leídos y los escritos en la caché |
| Un prefijo que cambia en cada pregunta | La caché nunca acierta | Lo variable al final (módulo 99) |
| Filtrar solo `Authorization` en los *cassettes* | La clave de Anthropic en el repositorio | `x-api-key` también |
| Reintentar en el SDK Y en el *adapter* | Nueve intentos por petición | Uno de los dos |
| Un ajuste "proveedor" para todo | Un modelo de Groq mandado a Anthropic | Elegir por el nombre del modelo |

## 🏋️ Ejercicios

Las soluciones están en el *commit* `106 ejercicios`; `contar_tokens` en el *port* (ejercicio 2), en el arreglo posterior «LLM: contar_tokens en el port…». Lo que vale es el texto.

### 1. ¿Compensa la caché de una hora?

**Enunciado.** La caché de 5 minutos se renueva cada vez que se lee. La de una hora (`"ttl": "1h"` en el `cache_control`) cuesta el doble de la entrada al escribirla, en vez de 1,25 veces. Con Haiku 5.5 y el prefijo del chat (2.800 *tokens*), ¿a partir de cuántas preguntas en una hora compensa, si cada una llega más de 5 minutos después de la anterior? ¿Y si llegan seguidas?

**Solución.** Es aritmética con los precios de §5 (dólares por millón: entrada 0,10, escribir 5 min 0,125, escribir 1 h 0,20, leer 0,01), solo del prefijo:

- **Con la de 5 minutos**, cada pregunta separada de la anterior más de 5 minutos encuentra la caché caducada y vuelve a escribir: 2.800 × 0,125 = 350 millonésimas de dólar por pregunta. `n` preguntas: 350·n.
- **Con la de una hora**, la primera escribe (2.800 × 0,20 = 560) y las demás leen (2.800 × 0,01 = 28): 560 + 28·(n − 1).
- **Se igualan** en 350·n = 532 + 28·n, es decir, n ≈ 1,65: **desde la segunda pregunta de la hora** compensa la de una hora (con dos: 700 frente a 588; con cinco: 1.750 frente a 672).
- **Si llegan seguidas** (menos de 5 minutos entre una y otra), la de 5 minutos ya se renueva sola al leerla, y la de una hora solo encarece la primera escritura: 560 frente a 350.

En Gastos, una persona suele hacer dos o tres preguntas seguidas y volver otro día: la de 5 minutos es la buena, y la de una hora encaja con el análisis del mes (105) o con una conversación de soporte que dura una tarde. Para decidirlo con datos, el libro de cuentas (98) ya separa `cache` y `cache_escrita` por pregunta.

### 2. Contar los *tokens* antes de enviar

**Enunciado.** `estimar_tokens` (módulo 96) cuenta caracteres. Anthropic tiene un *endpoint* (`count_tokens`) que cuenta los *tokens* de entrada de una petición con el *tokenizer* del modelo, sin generar nada, gratis (con su propio límite de peticiones por minuto). La documentación lo llama estimación: puede diferir un poco de lo que cuente la llamada. Úsalo desde el *adapter*.

**Solución.**

```diff
diff --git a/backend/asistente/infrastructure/llm/anthropic_llm.py b/backend/asistente/infrastructure/llm/anthropic_llm.py
--- a/backend/asistente/infrastructure/llm/anthropic_llm.py
+++ b/backend/asistente/infrastructure/llm/anthropic_llm.py
@@ -73,4 +73,15 @@ class AnthropicLLM(ILLM):
         return respuesta(m, self._modelo, int((time.monotonic() - inicio) * 1000))
 
+    def contar_tokens(self, peticion: PeticionLLM) -> int:
+        """Ejercicio 2: los tokens de entrada de una petición con el tokenizer del modelo, sin generar nada (gratis, con
+        su propio límite de peticiones por minuto). La documentación lo llama estimación: puede diferir un poco de lo que
+        cuente la llamada. `estimar_tokens` (módulo 96) cuenta caracteres, sin red; esto, el proveedor."""
+        c = cuerpo(self._modelo, peticion, cache=False)
+        aceptados = {
+            k: c[k] for k in ("model", "system", "messages", "tools", "tool_choice", "output_config") if k in c
+        }
+        with _errores(self._modelo):
+            return self.cliente.messages.count_tokens(**aceptados).input_tokens
+
 
 class _errores:
```

Sin la caché ni `max_tokens` (no cambian la cuenta) y con el *schema* (sí la cambia).

Para que un *use case* pueda usarlo, tiene que estar en el *port*, no solo en un *adapter*: `ILLM.contar_tokens` con una implementación por defecto (la estimación por caracteres del 96, sin red), que `AnthropicLLM` sobrescribe, y los tres *decorators* (`LLMSinConexion`, `LLMConReserva`, que cuenta con el principal, y `LLMMedido`) pasan al de dentro:

```python
# asistente/application/ports/i_llm.py (extracto)
    def contar_tokens(self, peticion: PeticionLLM) -> int:
        """Módulo 106, ejercicio 2: los tokens de ENTRADA de una petición, antes de enviarla (para algo caro y grande:
        un adjunto largo, un análisis del mes, el resumen de una conversación larga; no en cada vuelta).

        Por defecto, la estimación por caracteres (módulo 96: sin red). Un adapter cuyo proveedor los cuenta con su
        tokenizer lo sobrescribe (AnthropicLLM, con count_tokens); los decorators lo pasan al de dentro."""
        textos = [peticion.sistema, *(m.texto for m in peticion.mensajes)]
        return sum(estimar_tokens(t) for t in textos if t) + sum(estimar_tokens_de_tool(d) for d in peticion.tools)
```

¿Cuándo usarlo? Antes de algo caro y grande: un adjunto largo (97), un análisis del mes (105), un resumen de una conversación larga (99). En cada vuelta de cada pregunta, no: es una llamada de red más. Lo prueba `test_contar_tokens_por_defecto_estima_y_los_decorators_lo_pasan_al_de_dentro`.

### 3. Claude cae a mitad de una pregunta

**Enunciado.** Con Claude de principal y Groq de reserva, Claude pide una *tool* (con su razonamiento firmado) y en la vuelta siguiente devuelve 529. ¿Sigue la pregunta? ¿Qué recibe Groq?

**Solución.** Sigue, sin cambiar nada: la reserva (94) pasa al siguiente modelo con el mismo historial, y el *adapter* de Groq no lee `opaco`. El test lo deja escrito:

```python
# backend/asistente/tests/llm_claude/test_anthropic_ejercicios.py
"""Los ejercicios del 106: contar los tokens antes de enviar y Claude de principal con Groq de reserva a mitad de una
pregunta."""


import httpx2
import pytest
from django.core.cache import cache

from asistente.application.agent.agente import Agente
from asistente.domain.enums.motivo_parada import MotivoParada
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.infrastructure.llm.llm_con_reserva import LLMConReserva
from asistente.tests.fakes.consultas_de_finanzas_fake import resumen
from asistente.tests.fakes.mundo import HOGAR, SEPTIEMBRE, Mundo, contexto
from asistente.tests.infrastructure.llm.test_openai_compatible_llm import Servidor, adapter, completion
from asistente.tests.llm_claude.respuestas import mensaje, tool_use
from asistente.tests.llm_claude.test_anthropic_llm import TOOL, Anthropic_
from core.infrastructure.cache.circuit_breaker import CircuitBreaker


def test_contar_los_tokens_sin_generar_nada():
    """Ejercicio 2: /v1/messages/count_tokens, con lo que se mandaría (sin max_tokens ni la caché)."""
    api = Anthropic_({"input_tokens": 2817})
    p = PeticionLLM(sistema="Eres el asistente.", mensajes=(Mensaje.usuario("¿Septiembre?"),), tools=(TOOL,))
    assert api.llm().contar_tokens(p) == 2817
    (enviado,) = api.peticiones
    assert set(enviado) == {"model", "system", "messages", "tools", "tool_choice"}
    assert "cache_control" not in enviado["system"][0]


@pytest.fixture
def circuitos():
    cache.clear()  # el estado de los circuit breakers vive en la caché


@pytest.mark.usefixtures("circuitos")
def test_claude_cae_a_mitad_y_groq_sigue_la_misma_pregunta():
    """Ejercicio 3: Claude pide una tool (con su razonamiento firmado) y en la vuelta siguiente devuelve 529. La reserva
    (Groq) recibe el historial con la tool call y su resultado, sin el razonamiento de Claude (no es suyo), y contesta."""
    mundo = Mundo()
    mundo.finanzas.resumenes[(HOGAR, SEPTIEMBRE)] = resumen(SEPTIEMBRE, gastos="776.59")
    firmado = {"type": "thinking", "thinking": "", "signature": "EqQBCgIYAhIM"}
    claude = Anthropic_(
        mensaje([firmado, tool_use("resumen_mes", {"mes": "2026-09"})], "tool_use"),
        httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}),
    )
    groq = Servidor(completion({"content": "En septiembre gastasteis 776,59 €."}))
    llm = LLMConReserva(
        [
            (claude.llm(), CircuitBreaker("llm:claude", umbral=3, enfriamiento=120)),
            (adapter(groq), CircuitBreaker("llm:groq", umbral=3, enfriamiento=120)),
        ]
    )

    r = Agente(llm=llm, tools=mundo.tools()).responder((Mensaje.usuario("¿Septiembre?"),), contexto())

    assert (r.motivo, r.texto) == (MotivoParada.FIN, "En septiembre gastasteis 776,59 €.")
    assert r.modelos == ("claude-haiku-5-5", "openai/gpt-oss-120b")
    usuario, asistente, herramienta = groq.peticiones[0]["messages"][1:]
    assert asistente["tool_calls"][0]["function"]["name"] == "resumen_mes"
    assert "signature" not in str(asistente)
    assert herramienta["role"] == "tool" and "776.59" in herramienta["content"]
```

`r.modelos` dice quién contestó cada vuelta: en el libro de cuentas (98), cada uno con su precio.

## 🎤 Preguntas de entrevista

<details>
<summary>"What changes when you move from OpenAI-style Chat Completions to Anthropic's Messages API?" (¿Qué cambia entre Chat Completions y la Messages API?)</summary>

**In English:** The system prompt is a top-level parameter, responses are lists of typed content blocks, tool calls come as tool_use blocks with structured input instead of a JSON string, and tool results go back as tool_result blocks in a user message. max_tokens is required. Stop reasons differ, including refusal. Caching is explicit with cache_control and billed separately for reads and writes. And with thinking models, signed thinking blocks must be passed back unchanged within a tool-use turn. If your code talks to a port and not to the SDK, all of that stays in one adapter.

**En castellano:** la tabla del §1 y el §4.
</details>

<details>
<summary>"How does prompt caching work and how do you get good hit rates?" (¿Cómo funciona el <i>prompt caching</i> y cómo se aprovecha?)</summary>

**In English:** The provider caches the processed prefix of a prompt; a later request with an identical prefix reads it at a fraction of the input price. With Anthropic you mark breakpoints — up to four — and automatic caching moves one along the conversation. Writing costs a bit more than normal input, reading much less, and there's a minimum length and a TTL. Hit rates depend on keeping the prefix stable: tools and system prompt first and identical across requests, anything variable — the date, the user's name, retrieved context — as late as possible. I verify it with the usage fields, not by assuming.

**En castellano:** el §5 y el módulo 99.
</details>

<details>
<summary>"How do you compare two LLM providers fairly?" (¿Cómo comparas dos proveedores de forma justa?)</summary>

**In English:** Same golden set, same tools and prompts behind the same port, a judge from a third family, several runs each, and I report pass rate per category, tokens including cached ones, latency, and cost per correct answer — not just price per token, because a model that needs more turns or more output can cost more overall. Rate limits matter too: a free tier that returns 429s mid-run isn't measuring the model.

**En castellano:** el §9 y el §8 del 103.
</details>

<details>
<summary>"How do you avoid leaking API keys in recorded HTTP fixtures?" (¿Cómo evitas que las claves acaben en las grabaciones de los tests?)</summary>

**In English:** Filter every header a provider uses for credentials — Authorization for most, x-api-key for Anthropic — plus cookies, in the recorder's config, with a test that asserts the filter list, and scrub identifiers from response bodies, like organization IDs in error messages. Keys only come from the environment when recording, and CI greps the repository for anything key-shaped.

**En castellano:** el §8.
</details>
