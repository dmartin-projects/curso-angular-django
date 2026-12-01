# 93 · LLMs para developers: el *port* `ILLM`, Groq y un *fake* para los tests

> **Objetivo:** entender un LLM como lo que es para un *developer*, **una API más** con sus reglas: cobra por *tokens*, no recuerda nada entre llamadas (*stateless*), contesta distinto cada vez (*sampling*), puede razonar antes de contestar (*reasoning*), se equivoca con total seguridad (*hallucination*), tiene cuotas por minuto y por día (*rate limits*) y puede devolver JSON con un *schema* garantizado (*structured output*). Y construir la base del asistente de Gastos con la misma arquitectura hexagonal que el resto del *backend*: una app `asistente` cuyo núcleo habla **su propio idioma** (`PeticionLLM`, `Mensaje`, `RespuestaLLM`, `Uso`), un ***port*** `ILLM` que es lo único que el resto del código sabe de un modelo, un ***adapter*** `OpenAICompatibleLLM` sobre la API **Chat Completions** con el SDK `openai` (**Groq** como proveedor; cualquier otro compatible cambiando la URL), reintentos solo de lo que tiene arreglo, un **`LLMFake`** con guion para los tests y ***cassettes*** de llamadas reales para que ningún test necesite red ni clave. Al final, `manage.py probar_llm` hace llamadas reales y enseña *tokens*, latencia y coste.
>
> **Parte 7 · Agentes de IA.** El objetivo de la parte es un agente de nivel profesional, **con tests y con *evals***, sin *frameworks* de orquestación (ni LangChain, ni LangGraph, ni LlamaIndex): el *agent loop* se escribe a mano en el módulo 94. Parte del Gastos del módulo 92. El código de referencia está en los *commits* `93` y `93 ejercicios` del repo `code_base/4.proyecto-final-ampliado/` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 23 (*cache*), 27 (APIs externas: *timeouts*, *retries*, *circuit breaker*), 31 (tests), 74 (la IA de los tickets: el primer LLM de Gastos), 84 (observabilidad) y 87-89 (arquitectura hexagonal: *ports*, *adapters*, `container.py`, *fakes*, import-linter).
>
> **Documentación oficial:** [Groq: modelos](https://console.groq.com/docs/models) · [Groq: *rate limits*](https://console.groq.com/docs/rate-limits) · [Groq: compatibilidad con OpenAI](https://console.groq.com/docs/openai) · [Groq: *tool use*](https://console.groq.com/docs/tool-use) · [Groq: *structured outputs*](https://console.groq.com/docs/structured-outputs) · [Groq: *reasoning*](https://console.groq.com/docs/reasoning) · [Groq: *prompt caching*](https://console.groq.com/docs/prompt-caching) · [Groq: errores](https://console.groq.com/docs/errors) · [OpenAI: Chat Completions](https://platform.openai.com/docs/api-reference/chat) · [SDK `openai` para Python](https://github.com/openai/openai-python) · [tenacity](https://tenacity.readthedocs.io/) · [pytest-recording](https://github.com/kiwicom/pytest-recording) · [vcrpy](https://vcrpy.readthedocs.io/) · [pydantic: JSON Schema](https://docs.pydantic.dev/latest/concepts/json_schema/)
>
> **Versiones (comprobadas el 29 de octubre de 2026):** openai 3.41.0 (con httpx2 2.16, el cliente HTTP que usa desde la versión 3), tenacity 9.2.1, pydantic 2.14.1, pytest-recording 0.14.0, vcrpy 9.2.0, Django 6.1. Modelos de Groq: `openai/gpt-oss-120b` (principal), `openai/gpt-oss-20b` y `qwen/qwen3.8-27b`.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 explica **qué** es un LLM visto desde el código; aquí verás **por qué el asistente se construye con un *port* y un *fake*** desde el primer día.

### El problema, con un ejemplo que ya conoces

En el módulo 74 ya llamaste a un LLM: el texto del OCR de un ticket entra, un JSON con comercio, fecha y total sale. Una llamada, un resultado. Ahora quieres algo más ambicioso: un asistente que conteste "¿cuánto gastamos en septiembre y qué categoría subió más?". Antes de escribir una línea aparecen seis preguntas que el módulo 74 no se hacía:

1. **"¿Se acuerda de lo que le dije antes?"** No. Un LLM no guarda nada entre llamadas. Si quieres una conversación, **le reenvías la conversación entera cada vez**, y pagas esos *tokens* cada vez.
2. **"¿Cuánto cuesta y cuánto tarda?"** Depende de los *tokens* de entrada y de salida, y de cuánto "piense" el modelo antes de contestar (esos *tokens* no se ven y se pagan). Sin medirlo, la primera factura es una sorpresa.
3. **"¿Cuántas preguntas puedo hacer?"** Las que dejen sus cuotas: en la capa gratuita de Groq, 30 peticiones y **8.000 *tokens* por minuto**, y 1.000 peticiones y 200.000 *tokens* al día por modelo. Una sola pregunta de un agente puede gastar 8.000 *tokens*.
4. **"¿Y si el proveedor tiene un mal día?"** Lo tiene: `503`, *timeouts*, `429`. Hay errores que se arreglan solos reintentando, otros que piden esperar y otros que no se arreglan nunca.
5. **"¿Cómo lo pruebo?"** Un test que llama a un LLM real tarda, cuesta, necesita red y clave, y **no contesta dos veces lo mismo**. No es un test: es una lotería.
6. **"¿Y si mañana quiero otro proveedor?"** Si el SDK está repartido por el bucle, las *tools* y las *views*, cambiar es reescribirlo todo.

Las piezas de este módulo: el historial completo en cada `PeticionLLM` (1), `Uso` y `Precio` (2), los *rate limits* medidos y el `reintentar_en` de un `429` (3), el *adapter* que decide qué se reintenta (4), el **`LLMFake`** y los ***cassettes*** (5) y el ***port*** `ILLM` (6).

### La idea en una imagen: qué viaja en una llamada

![Request con system, messages (todo el historial), tools, response_format y opciones; el LLM; response con content o tool_calls, reasoning, usage y finish_reason](img/93-llamada.svg)

- **Todo entra en cada llamada**: las instrucciones (el *system prompt*), el historial completo, las *tools* que puede pedir (módulo 94), el formato de la respuesta y las opciones. El proveedor no guarda nada por ti.
- **Sale un solo turno**: texto para el usuario **o** *tool calls* ("ejecuta `resumen_mes` con `mes=2026-09`"), más el `usage` (los *tokens* que has pagado) y el motivo por el que paró (`finish_reason`).
- **El modelo predice *tokens* uno a uno**: elige el siguiente entre los más probables (*sampling*). La *temperature* decide cuánto se arriesga. Por eso la misma pregunta puede dar respuestas distintas.
- **Los modelos de razonamiento "piensan" antes**: generan *tokens* que no son la respuesta (en Groq, los `gpt-oss` los devuelven en `reasoning`) y se cobran como salida.

Es como **llamar a un centro de atención al cliente donde cada vez te coge una persona distinta**: si no le lees el historial de la incidencia desde el principio, no sabe de qué le hablas. Y la llamada se cobra por minutos, también los que pasas leyendo el historial.

### La idea en otra imagen: el *port* y sus *adapters*

![El núcleo (domain y application) define el port ILLM con sus propios tipos; OpenAICompatibleLLM, LLMFake, los cassettes y ClaudeLLM (módulo 106) lo implementan](img/93-hexagonal.svg)

Es lo mismo que haces con un repositorio desde el módulo 87: el núcleo declara "necesito algo que me dé un turno del modelo a partir de una petición" (`ILLM.generar()`), y los *adapters* lo implementan. El dominio no importa `openai` nunca (import-linter lo comprueba).

| | Llamar al SDK desde todas partes | *Port* + *adapters* |
|---|---|---|
| Tests | Lentos, de pago, no deterministas | `LLMFake` con guion: milisegundos, gratis, siempre igual |
| Cambiar de proveedor | Tocar el bucle, las *tools*, las *views* | Otra URL (si habla Chat Completions) u otro *adapter* (módulo 106: Claude) |
| Errores | `openai.RateLimitError` en tu dominio | `LLMNoDisponibleException` / `PeticionLLMException`, tuyas |
| Rarezas del proveedor | Por todo el código | Encerradas en un archivo (`infrastructure/llm/`) |

### Pruébalo: un LLM no tiene memoria

Una llamada para presentarte, otra para preguntar tu nombre **sin** historial, y otra **con** el historial.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/93-llm/` (la crea el primer comando), fuera de Gastos. Crea ahí `sin_memoria.py` con el código de abajo. Necesitas una clave de Groq (gratis: [console.groq.com/keys](https://console.groq.com/keys)); `uv run --with` instala el SDK solo para esa ejecución (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/93-llm && cd ~/cursos/labs/93-llm
# crea sin_memoria.py con el código de abajo
export GROQ_API_KEY=gsk_…        # la tuya
uv run --with openai==3.41.0 python sin_memoria.py
```

```python
# sin_memoria.py — un LLM no recuerda nada: la "memoria" de un chat es el historial que le reenvías
import os

from openai import OpenAI

cliente = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=os.environ["GROQ_API_KEY"])
MODELO = "openai/gpt-oss-20b"


def preguntar(mensajes: list[dict]) -> str:
    r = cliente.chat.completions.create(model=MODELO, messages=mensajes, reasoning_effort="low")
    texto = r.choices[0].message.content.strip()
    print(f"  → {texto}   [entrada: {r.usage.prompt_tokens} tokens]")
    return texto


hola = {"role": "user", "content": "Hola, me llamo David. Responde en una frase."}
nombre = {"role": "user", "content": "¿Cómo me llamo? Responde en una frase."}

print("1) Me presento:")
respuesta = preguntar([hola])
print("2) Pregunto en OTRA llamada, sin historial:")
preguntar([nombre])
print("3) Pregunto reenviando la conversación entera:")
preguntar([hola, {"role": "assistant", "content": respuesta}, nombre])
```

```text
1) Me presento:
  → ¡Hola David! ¿En qué puedo ayudarte hoy?   [entrada: 84 tokens]
2) Pregunto en OTRA llamada, sin historial:
  → No dispongo de tu nombre, pero puedes decirme cómo quieres que te llame.   [entrada: 82 tokens]
3) Pregunto reenviando la conversación entera:
  → Te llamas David.   [entrada: 116 tokens]
```

Lo que tienes que ver:

- **La llamada 2 no sabe tu nombre**: para el modelo es una conversación nueva. La 3 sí, porque **le has mandado la conversación**. Esa es toda la "memoria" de un chat.
- **La entrada de la llamada 3 son 116 *tokens***: el historial (tu primera frase y la respuesta del modelo) se paga **otra vez**. En una conversación de 20 turnos, el turno 21 paga los 20 anteriores.
- **Una frase de diez palabras "cuesta" 84 *tokens***: los `gpt-oss` reciben, además de tus mensajes, un preámbulo fijo del formato con el que se entrenaron (*harmony*: la fecha de corte, el nivel de razonamiento, los canales). Unos 70 *tokens* por llamada que pagas siempre.
- Rompe algo: en la llamada 3 quita el mensaje con `"role": "assistant"`. El modelo verá dos mensajes seguidos del usuario y quizá adivine el nombre, o no. **No te fíes de lo que "parece funcionar"**: el historial correcto es usuario → modelo → usuario.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `PeticionLLM`, `Mensaje`, `RespuestaLLM`, `Uso` (`domain/vo/`) | Un idioma propio para hablar con cualquier modelo | El núcleo depende de los tipos de un SDK concreto |
| *Port* `ILLM` (`application/ports/i_llm.py`) | Una interfaz que el bucle y los tests entienden | Cambiar de proveedor = reescribir el bucle |
| `OpenAICompatibleLLM` | La API que hablan casi todos (Groq, Ollama, OpenRouter…) detrás del *port* | Un *adapter* por proveedor, aunque todos hablen lo mismo |
| Reintentos con *backoff* y *jitter* (tenacity) | `503`, *timeouts* y la *tool call* mal escrita de un `400 tool_use_failed`, que se arreglan solos | Un `503` suelto llega al usuario como "el asistente no funciona" |
| No reintentar el `429` y devolver `reintentar_en` | Que decida quien sabe esperar o cambiar de modelo (módulo 94) | Reintentar cada 2 s una cuota que vuelve mañana |
| `LLMNoDisponibleException` / `PeticionLLMException` | Distinguir "más tarde" de "la petición está mal" | Reintentar un `401` para siempre, o rendirse ante un `503` |
| `LLMFake` | Tests deterministas, gratis y en milisegundos | Tests que fallan "a veces" y cuestan dinero |
| *Cassettes* (pytest-recording) | El *adapter* probado contra respuestas **reales**, sin red ni clave | Tests contra un formato que tú te imaginas |
| `ASISTENTE_PRECIOS` + `Precio.coste()` | Saber lo que cuesta cada pregunta | La factura llega a final de mes |
| Validar el *structured output* (ejercicio 1) | El JSON tiene la forma, pero ¿tiene sentido? | Un importe de 0 € o una fecha del futuro en tu base de datos |

### Dónde encaja en Gastos

- **Antes**: el Gastos del módulo 92. La IA ya estaba en los tickets (`tickets/infrastructure/ia/cliente_ia.py`, módulo 74), con un cliente HTTP propio que habla Chat Completions para **una** extracción. El asistente es otra cosa: conversaciones, *tools*, razonamiento, cuotas.
- **Ahora**: una app nueva, `backend/asistente/`, con el árbol de todas (módulo 87): `domain/` (*value objects*, *enums* y excepciones del asistente), `application/ports/i_llm.py`, `infrastructure/llm/` (el *adapter* y su cliente HTTP), `infrastructure/container.py` y el comando `probar_llm`. Cuatro contratos nuevos de import-linter: los dos que tiene cada app (`asistente-nucleo`, `asistente-adapters`) y dos propios (`asistente-dominio-puro`, `asistente-proveedores`).
- **Después**: el *agent loop* con sus guardas y la reserva de modelos (*model fallback*, 94), las *tools* (95), el *prompt* (96), el servicio con chat (97), y así hasta producción (107). Todo encima de este *port*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "How does a chatbot remember the conversation?"</summary>

No la recuerda: el modelo es *stateless*. La aplicación guarda el historial y lo **reenvía entero** en cada llamada. Por eso el coste de entrada crece con cada turno, y por eso las conversaciones largas necesitan estrategias: compactar los turnos viejos (módulo 99) y *prompt caching* (el principio del *prompt* que se repite se cobra más barato; en Groq, a mitad de precio y automático en los `gpt-oss`).
</details>

<details>
<summary>2. Con <code>temperature=0</code>, ¿la respuesta es siempre la misma?</summary>

Casi, pero no está garantizado: el lote en el que va tu petición, la precisión numérica o una versión nueva del modelo pueden cambiar algún *token* (Groq, además, convierte `0` en `1e-8`). Para tests deterministas no se usa un modelo real con `temperature=0`: se usa un ***fake***, o una respuesta real **grabada** (*cassette*). Y la calidad del modelo de verdad se mide con ***evals*** de muchos casos (módulo 103), no con un test que espera un texto exacto.
</details>

<details>
<summary>3. ¿Por qué un <i>port</i> y no llamar directamente al SDK, que es más corto?</summary>

Porque así el núcleo (el bucle, las *tools*) no sabe qué proveedor hay detrás: se prueba con un `LLMFake` en milisegundos, se cambia de proveedor escribiendo otro *adapter* y los errores y rarezas del SDK (`RateLimitError`, el `reasoning` que no es del estándar, el `400 tool_use_failed` de Groq) quedan en un archivo. Es la misma razón por la que un *use case* depende de un `I…CommandRepository` y no del ORM.
</details>

<details>
<summary>4. El proveedor devuelve <code>429 Too Many Requests</code>. ¿Reintentas?</summary>

Depende de **qué** cuota: la cabecera `retry-after` lo dice. Si es la de *tokens* por minuto, son segundos; si es la diaria, horas, y reintentar es perder tiempo. Por eso el *adapter* no lo reintenta: lanza `LLMNoDisponibleException` con `reintentar_en`, y quien llama decide. En el módulo 94, la reserva abre el *circuit breaker* de ese modelo ese tiempo y prueba otro (en Groq cada modelo tiene su propia cuota).
</details>

> **Ahora sí, el detalle.** Qué es un LLM visto desde el código (§1), Groq: modelos, precios y cuotas (§2), el diseño de la app y por qué el SDK `openai` (§3), dependencias y ajustes (§4), el dominio (§5), el *port* (§6), el *adapter* (§7), el `LLMFake` (§8), el *composition root* (§9), las primeras llamadas reales (§10), los tests y los *cassettes* (§11), import-linter (§12) y lo que se comprobó (§13). Si te pierdes, vuelve a las dos imágenes.

---

## 1. Un LLM, visto desde el código

Un LLM (*large language model*) es una función que recibe texto y devuelve el texto más probable a continuación. Todo lo demás (chat, *tools*, JSON) se construye encima. Para un *developer*, lo que importa son ocho conceptos:

| Concepto | Qué es | Lo que significa para tu código |
|---|---|---|
| ***Token*** | El trozo mínimo que el modelo lee y escribe (unos 3-4 caracteres de media; el castellano y los números con formato gastan algo más que el inglés) | Es la unidad de **precio**, de **límite** (por minuto y por día) y de **latencia** |
| ***Context window*** | Cuántos *tokens* caben en una llamada, entrada + salida. Los `gpt-oss` de Groq: 131.072, con hasta 65.536 de salida | Caber no es gratis: cada *token* de entrada se paga en **cada** llamada |
| ***Sampling* y *temperature*** | El modelo elige el siguiente *token* entre los probables; la *temperature* (de 0 a 2) aplana o afila esa elección | Respuestas distintas a la misma pregunta: los tests no pueden esperar un texto exacto |
| ***Reasoning*** | El modelo genera *tokens* de razonamiento antes de contestar. En los `gpt-oss`, `reasoning_effort`: `low`, `medium`, `high` | Mejores respuestas en lo difícil, con **más coste y más latencia**: esos *tokens* se cobran como salida |
| **Coste y latencia** | Precio por millón de *tokens* de entrada y de salida (distintos); la latencia crece con los de **salida** | Respuestas cortas = rápidas y baratas. El *prompt* largo encarece; la respuesta larga, además, ralentiza |
| ***Rate limits*** | Cuotas por modelo: peticiones y *tokens* por minuto y por día | Un agente hace varias llamadas por pregunta: la cuota se acaba antes de lo que crees |
| ***Hallucination*** | El modelo inventa con total seguridad: un importe, un comercio, una fecha | **El LLM nunca es la *source of truth***: los datos salen de las *tools* (módulo 95) y se validan |
| ***Structured output*** | Pedir JSON que cumpla un JSON Schema, y que el proveedor lo **garantice** (*constrained decoding*) | El JSON tiene la forma; **el contenido se valida igual** (ejercicio 1) |

Y tres que llegan en los módulos siguientes: ***tool calling*** (el modelo pide que ejecutes una función: módulo 94), ***prompt caching*** (el principio del *prompt* que se repite se cobra más barato: módulo 99) y ***embeddings*** (texto convertido en vectores de números para buscar por significado, con un modelo pequeño que se ejecuta en tu propio servidor y no en Groq: módulo 100).

**El *tool calling*, en cuatro pasos** (el bucle que lo usa, en el 94):

1. La petición declara una función: `tools: [{name: "resumen_mes", parameters: {mes: …}}]`.
2. El modelo no contesta con texto, sino con una petición: `tool_calls: [{id: "c1", name: "resumen_mes", arguments: "{\"mes\":\"2026-09\"}"}]` y `finish_reason: "tool_calls"`.
3. Tu código la ejecuta y reenvía el historial **más** el resultado: `{"role": "tool", "tool_call_id": "c1", "content": "{\"gastos\":\"812.40\"}"}`.
4. El modelo contesta con texto, ya con el dato.

Este módulo solo define los tipos que viajan en esa ida y vuelta (§5.2); quien la recorre es el agente del 94.

**Chat Completions, la *lingua franca*.** La API de OpenAI (`POST /v1/chat/completions`: `messages` con `role` `system`/`user`/`assistant`/`tool`, `tools`, `response_format`) se ha convertido en el estándar de hecho: la hablan Groq, OpenRouter, Together, Cerebras, Mistral, la capa de compatibilidad de Gemini y, en local, Ollama, vLLM o LM Studio. Por eso el *adapter* de este módulo se llama `OpenAICompatibleLLM` y no `GroqLLM`. Claude habla su propia API (Messages), con otras ideas (bloques de contenido, *prompt caching* explícito): tendrá su *adapter* en el módulo 106.

---

## 2. El proveedor: Groq

**Por qué Groq.** Su capa gratuita es la más generosa para aprender (1.000 peticiones al día por modelo frente a las decenas de otras), sirve modelos abiertos muy rápido (hardware propio: cientos de *tokens* por segundo) y habla Chat Completions. Para un proyecto real, el criterio es otro: calidad medida con *evals* (módulo 103), precio, latencia, privacidad y que la empresa firme lo que necesites (un contrato de encargo de tratamiento, RGPD, módulo 107).

Los modelos de la cuenta se listan con la propia API (`GET https://api.groq.com/openai/v1/models`). Los que usa el curso, con lo publicado en [console.groq.com/docs/models](https://console.groq.com/docs/models) y en la página de cada modelo, consultados el 29 de octubre de 2026:

| Modelo | *Context window* / salida máx. | $ por millón: entrada / caché / salida | *Tool use* | *Tool calls* en paralelo | *Structured output* estricto | Para qué en Gastos |
|---|---|---|---|---|---|---|
| `openai/gpt-oss-120b` | 131.072 / 65.536 | 0,15 / 0,075 / 0,60 | Sí | **No** | Sí | El principal del asistente |
| `openai/gpt-oss-20b` | 131.072 / 65.536 | 0,075 / 0,037 / 0,30 | Sí | **No** | Sí | La reserva (módulo 94) |
| `qwen/qwen3.8-27b` | 131.072 / 16.384 | 0,80 / — / 4,00 | Sí | Sí | Sí | Comparar (ejercicio 2) |
| `openai/gpt-oss-safeguard-20b` | 131.072 / 65.536 | — | Sí | No | No (*best effort*) | Clasificar contenido según una política (módulo 102) |
| `meta-llama/llama-prompt-guard-2-86m` | 512 | — | — | — | — | Detectar *prompt injection*, textos que intentan darle órdenes al modelo (módulo 102) |

Y las cuotas de la capa gratuita, de [console.groq.com/docs/rate-limits](https://console.groq.com/docs/rate-limits) (consultada el 29 de octubre de 2026; la página avisa de que los límites exactos de tu cuenta están en su panel):

| Modelo | Peticiones por minuto | Peticiones por día | *Tokens* por minuto | *Tokens* por día |
|---|---|---|---|---|
| `openai/gpt-oss-120b` | 30 | 1.000 | 8.000 | 200.000 |
| `openai/gpt-oss-20b` | 30 | 1.000 | 8.000 | 200.000 |
| `qwen/qwen3.8-27b` | 30 | 1.000 | 8.000 | 200.000 |
| `openai/gpt-oss-safeguard-20b` | 3 | 1.000 | 2.000 | 200.000 |
| `meta-llama/llama-prompt-guard-2-86m` | 30 | 14.400 | 15.000 | 500.000 |

Cada respuesta lleva el estado de tu cuota en cabeceras. Las de una llamada real de este módulo:

```text
x-ratelimit-limit-requests: 1000        (peticiones por DÍA)
x-ratelimit-remaining-requests: 999
x-ratelimit-reset-requests: 1m26.4s
x-ratelimit-limit-tokens: 8000          (tokens por MINUTO)
x-ratelimit-remaining-tokens: 7697
x-ratelimit-reset-tokens: 2.272s
```

`reset-requests` no es cuándo empieza el día siguiente: según la documentación de Groq, es cuánto falta para que la cuota vuelva a estar entera. Se repone poco a poco (1.000 peticiones en 86.400 s, una cada 86,4 s), así que con una petición gastada faltan 1 min 26,4 s. Igual con los *tokens*: 303 gastados de 8.000 por minuto se reponen en unos 2,3 s.

Lo que significa para el asistente:

- **El cuello de botella son los *tokens*, no las peticiones.** Una pregunta de un agente son 2-4 llamadas y cada una lleva las instrucciones, las *tools* declaradas y el historial: 2.000-3.000 *tokens* por llamada es normal. Con 8.000 por minuto, **dos preguntas seguidas pueden agotar el minuto**, y con 200.000 al día caben unas pocas decenas de preguntas. La capa gratuita es para desarrollar; producción es la de pago (módulo 107).
- **Un `429` lleva `retry-after`** (segundos). Por eso el *adapter* no lo reintenta a ciegas (§7) y por eso la reserva del módulo 94 cambia de modelo: **cada modelo tiene su propia cuota**.
- **Los `gpt-oss` no piden *tool calls* en paralelo** (la tabla de [*tool use*](https://console.groq.com/docs/tool-use)): una por turno. El bucle del módulo 94 las admite igual (otros modelos sí lo hacen), pero con estos cada *tool* es una vuelta más.
- ***Structured output* y *tools* no se combinan** en Groq ("*Streaming and tool use are not currently supported with Structured Outputs*"): o el modelo puede pedir *tools*, o su respuesta tiene un *schema*. El módulo 96 lo resuelve con una última llamada sin *tools*.
- **Los *tokens* de la caché no cuentan para las cuotas** y cuestan la mitad (*prompt caching* automático en los `gpt-oss`, con un prefijo mínimo de 128 a 1.024 *tokens*): un *system prompt* y unas *tools* que no cambian entre llamadas salen más baratos. Módulo 99.

> 🔎 **Lo que hace Groq con el `reasoning`.** Los `gpt-oss` devuelven su razonamiento en `message.reasoning`, un campo que **no es** del estándar de OpenAI (el SDK lo deja en `model_extra`), y `usage.completion_tokens_details.reasoning_tokens` cuenta esos *tokens*, que ya van **dentro** de `completion_tokens`. El *adapter* lo guarda para depurar; nunca se enseña al usuario ni se reenvía.

---

## 3. El diseño

La app, al terminar este módulo:

```text
asistente/
├── application/
│   └── ports/
│       └── i_llm.py
├── domain/
│   ├── enums/
│   │   ├── esfuerzo_de_razonamiento.py
│   │   ├── motivo_fin.py
│   │   └── rol_mensaje.py
│   ├── exceptions/
│   │   ├── llm_exception.py
│   │   ├── llm_no_disponible_exception.py
│   │   └── peticion_llm_exception.py
│   └── vo/
│       ├── declaracion_tool.py
│       ├── esquema_respuesta.py
│       ├── llamada_tool.py
│       ├── mensaje.py
│       ├── peticion_llm.py
│       ├── precio.py
│       ├── respuesta_llm.py
│       ├── resultado_tool.py
│       └── uso.py
├── infrastructure/
│   ├── llm/
│   │   ├── cliente_openai.py
│   │   └── openai_compatible_llm.py
│   └── container.py
├── management/
│   └── commands/
│       └── probar_llm.py
├── tests/                    el espejo del código: domain/, application/, fakes/, infrastructure/
└── apps.py
```

- **¿Por qué `asistente` y no `agente` o `ia`?** Las apps de Gastos se llaman por lo que son para el negocio (`tickets`, `importaciones`, `informes`), no por la técnica. "Agente" es el *pattern* con el que se construye; "IA" ya la usan los tickets.
- **El mismo árbol que todas** (módulo 87): `domain/` (Python puro), `application/` (los *ports*; los *use cases* llegan en el 97), `infrastructure/` (los *adapters* y `container.py`), `tests/` en espejo. Sin `models.py` todavía: las conversaciones se guardan en el módulo 97.
- **Los tipos del LLM son *value objects* del dominio.** Un `Mensaje`, una `PeticionLLM` o un `Uso` no tienen identidad ni ciclo de vida: son valores inmutables (`frozen=True`) que se comparan por contenido. La conversación, que sí tendrá identidad, será un *business object* (módulo 97).
- **El *port* en `application/ports/`**, como `IReconocedorComercios` o `IReloj`: es un servicio externo que usa la aplicación. Recibe y devuelve tipos del dominio.
- **Sin *frameworks* de orquestación.** LangChain o LangGraph te dan un bucle hecho, pero en una entrevista te preguntarán cómo funciona por dentro (¿qué pasa si el modelo pide una *tool* que no existe? ¿y si entra en un bucle?) y en producción vas a tener que depurarlo. El bucle cabe en un archivo (módulo 94).

**Qué SDK.** Tres opciones para hablar con Groq:

| Opción | A favor | En contra |
|---|---|---|
| `httpx` a mano (como `ClienteIA`, módulo 74) | Sin dependencias; ves cada byte | Escribes tú los tipos de la respuesta, los errores y los reintentos |
| SDK `groq` (el que recomienda Groq) | Tipos de sus extras (`reasoning`, `x_groq`) | Solo sirve para Groq: otro proveedor, otro SDK y otro *adapter* |
| **SDK `openai` con `base_url` de Groq** | Un *adapter* para **todos** los proveedores compatibles; el SDK más usado (lo conocen tu equipo y los entrevistadores); tipos de Chat Completions completos | Los extras de Groq llegan sin tipo (`model_extra`) |

Se elige **el SDK `openai`**: el *adapter* se llama `OpenAICompatibleLLM` porque sirve para Groq, para Ollama en tu portátil o para OpenRouter cambiando tres ajustes. El SDK `groq` es, de hecho, la misma API generada con la misma herramienta (Stainless): lo que se gana con él son unos tipos que el *adapter* lee en dos líneas.

> 🔎 **El SDK `openai` 3.x no usa `httpx`, sino `httpx2`** (un sucesor de httpx mantenido por el equipo de pydantic, con la misma API). Se nota en tres sitios: los tipos del *adapter* (`httpx2.Timeout`, `httpx2.Response`), los tests (`httpx2.MockTransport` en vez de respx, que solo intercepta `httpx`) y el *logger* (`httpx2`, que en `INFO` escribe una línea por petición). vcrpy 9.2, la librería de los *cassettes*, ya lo soporta.

---

## 4. Dependencias y ajustes

```bash
cd backend
uv add "openai>=3.41"
uv add --dev "pytest-recording>=0.14" "vcrpy>=9.2"
```

`uv` añade `"openai>=3.41"` a `dependencies` y los otros dos a `[dependency-groups] dev` (lo que cambia más abajo en `pyproject.toml`, los contratos de import-linter, está en el §12). pydantic llega con `openai`; el dominio no lo usa (y un contrato lo prohíbe), pero los modelos de argumentos de las *tools* sí (módulo 94). tenacity ya era una dependencia del proyecto, sin usar hasta ahora.

Los ajustes, con la clave en `.env` (nunca en el repositorio):

```diff
diff --git a/backend/.env.example b/backend/.env.example
--- a/backend/.env.example
+++ b/backend/.env.example
@@ -13,2 +13,4 @@ IA_API_KEY=
 # GOOGLE_CLIENT_SECRET=gastos-local
 # GOOGLE_EMISOR=http://localhost:8089/google
+# Parte 7 (el asistente): tu clave de Groq (console.groq.com/keys). Sin ella, el asistente no puede llamar al modelo; los tests no la necesitan
+GROQ_API_KEY=
```

```python
# backend/config/settings/base.py (extracto)
# ── Asistente: el agente de IA (Parte 7) ──
# Cualquier API compatible con Chat Completions. Por defecto, Groq (capa gratuita; la clave: console.groq.com/keys).
# En local, sin clave ni límites: ASISTENTE_BASE_URL=http://localhost:11434/v1 (Ollama) y un modelo con tools.
ASISTENTE_BASE_URL = env("ASISTENTE_BASE_URL", default="https://api.groq.com/openai/v1")
GROQ_API_KEY = env("GROQ_API_KEY", default="")  # con otro proveedor compatible (ASISTENTE_BASE_URL), su clave
ASISTENTE_MODELO = env("ASISTENTE_MODELO", default="openai/gpt-oss-120b")
ASISTENTE_TIMEOUT = env.float("ASISTENTE_TIMEOUT", default=30.0)  # segundos por intento
# Dólares por millón de tokens: entrada, salida (con el razonamiento) y entrada desde la caché. Los publicados en
# console.groq.com/docs/models en octubre de 2026. Un modelo que no esté aquí sale con "coste desconocido".
ASISTENTE_PRECIOS = {
    "openai/gpt-oss-120b": ("0.15", "0.60", "0.075"),
    "openai/gpt-oss-20b": ("0.075", "0.30", "0.037"),
}
```

Y la app, en `PROPIAS` (en `LOGGING`, además, el *logger* `httpx2` pasa a `WARNING`, como el de `httpx`):

```python
# backend/config/settings/base.py (extracto)
PROPIAS = [
    "core",
    "usuarios",
    "hogares",
    "finanzas",
    "tickets",
    "importaciones",
    "notificaciones",
    "informes",
    "backoffice",
    "eventos",  # módulo 85: outbox → Kafka
    "oauth",  # módulo 90: clientes, scopes, login y consentimiento del authorization server
    "asistente",  # Parte 7: el agente de IA
]
```

```python
# backend/asistente/apps.py
from django.apps import AppConfig


class AsistenteConfig(AppConfig):
    name = "asistente"
    verbose_name = "Asistente (agente de IA)"
```

- **Cualquier API compatible**: `ASISTENTE_BASE_URL`, `GROQ_API_KEY` y `ASISTENTE_MODELO` son todo lo que cambia entre Groq, OpenRouter u Ollama. La clave se llama como el proveedor por defecto, Groq, porque es el que usarás; con otro, su clave va en la misma variable. Y con el módulo 106 llega `ANTHROPIC_API_KEY`, aparte: cada clave con el nombre de quien la emite, para saber cuál rotar cuando una se filtra. El *timeout* es por intento, y cuenta **sin recibir nada** (entre bytes), no la respuesta entera: como el servidor no manda nada hasta acabar, viene a ser el tope de la respuesta.
- **Los precios en ajustes y con fecha**: cambian, y cada modelo tiene los suyos. Tres por modelo, en dólares por millón de *tokens*: entrada, salida (con el razonamiento) y entrada servida desde la caché.
- **Sin precio, "coste desconocido"**: un modelo nuevo que no esté en la tabla no se inventa un coste.

---

## 5. El dominio: el idioma propio del asistente

### 5.1 Quién habla y por qué paró

```python
# asistente/domain/enums/rol_mensaje.py — quién habla en cada mensaje de una conversación (módulo 93)
from enum import StrEnum


class RolMensaje(StrEnum):
    """Los roles del asistente, no los de ningún proveedor: cada adapter los traduce a los suyos.

    OpenAI y Groq dicen user, assistant y tool; Gemini, user y model (y los resultados van en un turno user);
    Anthropic, user y assistant con bloques tool_result. Las instrucciones (el system prompt) no son un mensaje del
    historial: van aparte, en la petición (PeticionLLM.sistema).
    """

    USUARIO = "usuario"  # lo que escribe la persona
    MODELO = "modelo"  # lo que contesta el LLM: texto y/o tool calls
    TOOL = "tool"  # los resultados de las tool calls del turno anterior (módulo 94)
```

```python
# asistente/domain/enums/motivo_fin.py — por qué ha dejado de generar el modelo (módulo 93)
from enum import StrEnum


class MotivoFin(StrEnum):
    """El finish_reason de cada proveedor, en un idioma propio: es lo que el agent loop (módulo 94) mira."""

    FIN = "fin"  # ha terminado de hablar
    TOOLS = "tools"  # pide tool calls y espera sus resultados
    LIMITE_TOKENS = "limite_tokens"  # cortado por max_tokens: la respuesta está incompleta (un JSON, roto)
    BLOQUEADA = "bloqueada"  # los filtros de contenido del proveedor
    OTRO = "otro"
```

```python
# asistente/domain/enums/esfuerzo_de_razonamiento.py — cuánto "piensa" el modelo antes de contestar (módulo 93)
from enum import StrEnum


class EsfuerzoDeRazonamiento(StrEnum):
    """Los modelos de razonamiento generan tokens ocultos antes de la respuesta. Se pagan como salida y tardan.

    Nombres propios: el adapter los traduce (reasoning_effort low/medium/high en Groq y OpenAI; thinking_level en
    Gemini; output_config.effort low/medium/high en Claude). Un modelo que no razona los ignora o devuelve un error de petición.
    """

    BAJO = "bajo"
    MEDIO = "medio"
    ALTO = "alto"
```

- **Tres roles, no los de ningún proveedor.** Chat Completions dice `user`, `assistant` y `tool`; Gemini, `user` y `model`; Anthropic mete los resultados de las *tools* en un mensaje `user`. El dominio usa los suyos y cada *adapter* traduce.
- **`MotivoFin`** es lo que el bucle necesita saber: si el modelo ha terminado, si pide *tools*, si se ha cortado (`LIMITE_TOKENS`: un JSON a medias) o si lo ha bloqueado un filtro.
- **`EsfuerzoDeRazonamiento`** con nombres propios: `bajo` se traduce a `low` aquí y a otra cosa en Claude.

### 5.2 Mensajes, *tool calls* y sus resultados

```python
# asistente/domain/vo/llamada_tool.py — el modelo PIDE ejecutar una función (módulo 93)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LlamadaTool:
    """Un tool call. El modelo no ejecuta nada: devuelve el nombre y los argumentos, y la ejecuta nuestro código.

    `argumentos` es el JSON TAL CUAL lo escribió el modelo: puede no ser JSON válido, o no cumplir el schema. Se
    valida al ejecutar la tool (módulo 94), igual que el body de una request.
    """

    id: str  # para emparejar la llamada con su resultado
    nombre: str
    argumentos: str = "{}"
```

```python
# asistente/domain/vo/resultado_tool.py — lo que se devuelve al modelo por cada LlamadaTool (módulo 93)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ResultadoTool:
    llamada_id: str  # el id de la LlamadaTool que responde
    nombre: str
    contenido: str  # texto (normalmente JSON): el modelo lo lee como lee cualquier otro mensaje
    es_error: bool = False  # un error también es un resultado: el modelo lo lee y se corrige (módulo 94)
```

```python
# asistente/domain/vo/declaracion_tool.py — lo que el modelo VE de una tool (módulo 93)
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class DeclaracionTool:
    """Nombre, para qué sirve y el JSON Schema de sus argumentos. El modelo no ve el código: solo esto."""

    nombre: str
    descripcion: str
    parametros: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
```

```python
# asistente/domain/vo/mensaje.py — un mensaje de la conversación, en el idioma del asistente (módulo 93)
from dataclasses import dataclass

from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.resultado_tool import ResultadoTool


@dataclass(frozen=True, slots=True)
class Mensaje:
    """Inmutable: un mensaje del historial no cambia nunca; el agent loop construye listas nuevas.

    Un LLM no recuerda nada entre llamadas: la conversación entera (una tupla de Mensaje) viaja en cada petición.
    """

    rol: RolMensaje
    texto: str = ""
    llamadas: tuple[LlamadaTool, ...] = ()  # solo en mensajes del MODELO
    resultados: tuple[ResultadoTool, ...] = ()  # solo en mensajes TOOL: uno por llamada del turno anterior

    def __post_init__(self):
        if self.rol != RolMensaje.MODELO and self.llamadas:
            raise ValueError("Solo el modelo pide tool calls.")
        if self.rol == RolMensaje.TOOL:
            if not self.resultados or self.texto:
                raise ValueError("Un mensaje TOOL lleva resultados de tools, y solo eso.")
        elif self.resultados:
            raise ValueError("Los resultados de las tools van en un mensaje TOOL.")
        if self.rol == RolMensaje.USUARIO and not self.texto.strip():
            raise ValueError("Un mensaje del usuario no puede estar vacío.")

    @classmethod
    def usuario(cls, texto: str) -> "Mensaje":
        return cls(RolMensaje.USUARIO, texto=texto)

    @classmethod
    def modelo(cls, texto: str = "", llamadas: tuple[LlamadaTool, ...] = ()) -> "Mensaje":
        return cls(RolMensaje.MODELO, texto=texto, llamadas=llamadas)

    @classmethod
    def de_tools(cls, resultados: tuple[ResultadoTool, ...]) -> "Mensaje":
        return cls(RolMensaje.TOOL, resultados=resultados)
```

- **`LlamadaTool.argumentos` es texto**, el JSON tal cual lo escribió el modelo, no un `dict`. Un modelo puede escribir `{"mes": 2026-09}` (no es JSON) o argumentos que no cumplen el *schema*; eso no es un error del proveedor, es una entrada mal formada, y se valida al ejecutar la *tool* (módulo 94), con un mensaje que el modelo pueda leer para corregirse.
- **`LlamadaTool.id`**: cuando el modelo pide varias *tools* en el mismo turno, cada resultado vuelve con el id de su llamada.
- **Las reglas en `__post_init__`**, como en cualquier *value object* (módulo 87): solo el modelo pide *tool calls*; un mensaje `TOOL` lleva resultados y nada más. Un historial que las incumple lo rechazaría el proveedor con un `400` en mitad de una conversación; aquí falla al construirse.
- **`frozen=True, slots=True`**: un mensaje del historial no se modifica nunca. El bucle construye tuplas nuevas.

### 5.3 La petición y la respuesta

```python
# asistente/domain/vo/esquema_respuesta.py — structured output: la respuesta, un JSON con este schema (módulo 93)
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class EsquemaRespuesta:
    """Pedir JSON que cumpla un JSON Schema, y que el proveedor lo GARANTICE (estricto) o lo intente.

    La forma está garantizada; el contenido, no: un importe de 0 € o una fecha del futuro cumplen el schema. La
    salida de un LLM se valida como cualquier entrada externa (ejercicio 1).
    """

    nombre: str  # lo exige la API (response_format.json_schema.name): letras, números, _ y -
    esquema: dict[str, Any]
    estricto: bool = True  # constrained decoding: el modelo no PUEDE generar algo que no cumpla el schema
```

```python
# asistente/domain/vo/peticion_llm.py — todo lo que viaja en UNA llamada al LLM (módulo 93)
from dataclasses import dataclass

from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.vo.declaracion_tool import DeclaracionTool
from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
from asistente.domain.vo.mensaje import Mensaje


@dataclass(frozen=True, slots=True)
class PeticionLLM:
    """Un LLM es stateless: las instrucciones, el historial COMPLETO y las tools viajan en cada petición."""

    sistema: str  # las instrucciones (system prompt)
    mensajes: tuple[Mensaje, ...]
    tools: tuple[DeclaracionTool, ...] = ()
    usar_tools: bool = True  # False: el modelo VE las tools pero no puede llamarlas (la última vuelta, módulo 94)
    esquema: EsquemaRespuesta | None = None  # structured output
    temperatura: float | None = None  # None: la del proveedor
    esfuerzo: EsfuerzoDeRazonamiento | None = None  # None: lo que decida el proveedor
    max_tokens: int | None = None  # tope de la SALIDA (razonamiento incluido)

    def __post_init__(self):
        if not self.mensajes:
            raise ValueError("Una petición necesita al menos un mensaje.")
        if self.temperatura is not None and not 0 <= self.temperatura <= 2:
            raise ValueError("La temperatura va de 0 a 2.")
        if self.max_tokens is not None and self.max_tokens < 1:
            raise ValueError("max_tokens tiene que ser positivo.")
```

```python
# asistente/domain/vo/uso.py — los tokens de una llamada (o de varias): lo que se paga (módulo 93)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Uso:
    entrada: int = 0  # prompt: instrucciones + historial + declaraciones de tools + resultados
    salida: int = 0  # todo lo generado: la respuesta visible, las tool calls Y el razonamiento
    razonamiento: int = 0  # de la salida, los tokens de razonamiento (no se ven, se pagan)
    cache: int = 0  # de la entrada, los servidos desde la caché del proveedor (prompt caching: más baratos)

    def __add__(self, otro: "Uso") -> "Uso":
        return Uso(
            self.entrada + otro.entrada,
            self.salida + otro.salida,
            self.razonamiento + otro.razonamiento,
            self.cache + otro.cache,
        )

    @property
    def total(self) -> int:
        return self.entrada + self.salida
```

```python
# asistente/domain/vo/respuesta_llm.py — un turno del modelo, con lo que ha costado (módulo 93)
from dataclasses import dataclass, field

from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.uso import Uso


@dataclass(frozen=True, slots=True)
class RespuestaLLM:
    mensaje: Mensaje  # rol MODELO: se añade tal cual al historial
    motivo: MotivoFin
    uso: Uso = field(default_factory=Uso)
    modelo: str = ""  # el que ha respondido de verdad (con reserva, módulo 94, puede no ser el principal)
    duracion_ms: int = 0
    # El razonamiento del modelo, si el proveedor lo devuelve. Para depurar: no es para el usuario (puede contener
    # datos de las tools tal cual, o ideas descartadas) y no se reenvía en el siguiente turno.
    razonamiento: str = ""

    @property
    def texto(self) -> str:
        return self.mensaje.texto

    @property
    def llamadas(self) -> tuple[LlamadaTool, ...]:
        return self.mensaje.llamadas
```

```python
# asistente/domain/vo/precio.py — lo que cobra el proveedor por un modelo, y cuánto cuesta un Uso (módulo 93)
from dataclasses import dataclass
from decimal import Decimal

from asistente.domain.vo.uso import Uso

MILLON = Decimal(1_000_000)


@dataclass(frozen=True, slots=True)
class Precio:
    """Dólares por millón de tokens, como los publica el proveedor (cambian: van en los ajustes, con fecha)."""

    entrada: Decimal
    salida: Decimal  # el razonamiento se cobra como salida (ya está dentro de Uso.salida)
    cache: Decimal  # entrada servida desde la caché

    def coste(self, uso: Uso) -> Decimal:
        sin_cache = uso.entrada - uso.cache
        total = sin_cache * self.entrada + uso.cache * self.cache + uso.salida * self.salida
        return (total / MILLON).quantize(Decimal("0.000001"))
```

- **`PeticionLLM` lleva todo lo que viaja**, y `mensajes` es la conversación **entera**. Un objeto y no ocho argumentos: el `LLMFake` lo guarda tal cual y los tests comparan peticiones completas.
- **`usar_tools=False`** con las *tools* declaradas: en la última vuelta del bucle (módulo 94) el modelo tiene que contestar con lo que tiene. Las sigue viendo (el historial habla de ellas), pero no puede pedirlas.
- **`Uso.salida` incluye el razonamiento**, como lo cuentan OpenAI y Groq (`completion_tokens`). `razonamiento` es la parte de la salida que no se ve: sirve para saber **por qué** una respuesta ha costado lo que ha costado. Y `cache` es la parte de la entrada servida desde la caché del proveedor (más barata).
- **`Precio.coste()` con `Decimal`**, nunca `float`: son dólares y se suman (el módulo 98 los acumula por hogar).
- **`entrada − cache`** supone la convención de OpenAI: `cached_tokens` es una **parte** de `prompt_tokens`. El coste que calcula la app es una **estimación** a partir de la `usage`; la cifra que vale es la del panel del proveedor, y Groq no siempre devuelve una `usage` que cuadre con lo que ocupa la petición.
- **`RespuestaLLM.modelo`** es el que ha respondido de verdad: con la reserva del módulo 94 puede no ser el principal.

### 5.4 Los errores

```python
# asistente/domain/exceptions/llm_exception.py — el LLM no ha podido responder (módulo 93)
class LLMException(Exception):
    """Base de los errores del LLM. El resto del asistente solo conoce estas, nunca las de un SDK."""
```

```python
# asistente/domain/exceptions/llm_no_disponible_exception.py — 429, 5xx, timeout, red (módulo 93)
from asistente.domain.exceptions.llm_exception import LLMException


class LLMNoDisponibleException(LLMException):
    """Transitorio: más tarde, o con otro modelo (módulo 94), puede funcionar.

    `reintentar_en`: los segundos que pide el proveedor (cabecera retry-after de un 429), si los dice. Con una cuota
    por minuto son segundos; con la diaria, horas: reintentar sin mirarlo es perder el tiempo.
    """

    def __init__(self, mensaje: str, reintentar_en: float | None = None):
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en
```

```python
# asistente/domain/exceptions/peticion_llm_exception.py — 400, 401, 403, 404, 413, 422 (módulo 93)
from asistente.domain.exceptions.llm_exception import LLMException


class PeticionLLMException(LLMException):
    """La petición está mal (la clave, el modelo, un schema que el proveedor no admite): reintentar no sirve."""
```

**Dos errores, no uno**: `LLMNoDisponibleException` (reintenta más tarde, cambia de modelo o dile al usuario "inténtalo en un momento") y `PeticionLLMException` (algo está mal configurado: la clave, el modelo, un *schema* que el proveedor no admite; reintentar no sirve y hay que avisar a quien opera la aplicación). No heredan de `DominioException` de `core`: esas son reglas de negocio que la API traduce a un `4xx` para el usuario; estas son fallos de un servicio externo.

---

## 6. El *port*

```python
# asistente/application/ports/i_llm.py — el port LLM: lo ÚNICO que el asistente sabe de un modelo (módulo 93)
from abc import ABC, abstractmethod

from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM


class ILLM(ABC):
    """Un turno del modelo a partir de una petición. Lo implementan OpenAICompatibleLLM (Groq, o cualquier API
    compatible con Chat Completions), LLMFake en los tests y, en el módulo 106, el adapter de Claude.

    Cambiar de proveedor es escribir otro adapter: ni el agent loop ni las tools se enteran.
    """

    @property
    @abstractmethod
    def modelo(self) -> str:
        """El modelo principal (para los logs y el coste)."""

    @abstractmethod
    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        """Una llamada: la petición entera dentro, un turno del modelo fuera.

        Lanza LLMNoDisponibleException (transitorio) o PeticionLLMException (la petición está mal), nunca los
        errores de un SDK.
        """
```

- **Un solo método, con lo que el asistente necesita y nada más.** Ni *streaming* (módulo 97), ni *embeddings* (módulo 100): se añaden cuando hagan falta, como métodos o como otro *port*.
- **`modelo` como propiedad abstracta**: el bucle la usa para los *logs* y el coste antes de saber quién ha respondido.
- **El contrato de errores es parte del *port***: "nunca los errores de un SDK". Un *adapter* que deja escapar un `openai.RateLimitError` incumple la interfaz igual que uno al que le falta un método.

---

## 7. El *adapter*: `OpenAICompatibleLLM`

Primero, el cliente HTTP del SDK, uno por proceso:

```python
# asistente/infrastructure/llm/cliente_openai.py — el cliente HTTP del SDK, uno por proceso (módulo 93)
import functools

import httpx2
from openai import OpenAI


@functools.lru_cache(maxsize=4)  # uno por configuración (en los tests cambian los ajustes)
def cliente_del_proceso(base_url: str, api_key: str, timeout: float) -> OpenAI:
    """Crear un cliente no es gratis (certificados, contexto TLS) y reutilizarlo mantiene la conexión abierta
    (keep-alive): cada llamada se ahorra el saludo TLS. Se crea en el primer uso, ya dentro del proceso (un worker de
    Celery, tras el fork).

    max_retries=0: los reintentos los decide el adapter (no todos los errores se reintentan igual: el 429).
    """
    return OpenAI(
        base_url=base_url,
        api_key=api_key,
        # por intento: conectar, 5 s; después, `timeout` sin recibir nada (entre bytes), no la respuesta entera
        timeout=httpx2.Timeout(timeout, connect=5.0),
        max_retries=0,
    )
```

Y el *adapter*:

```python
# asistente/infrastructure/llm/openai_compatible_llm.py — el port ILLM sobre la API Chat Completions (módulo 93)
#
# Chat Completions es el formato de OpenAI, y lo hablan casi todos: Groq (el proveedor del curso), OpenRouter,
# Together, Cerebras, Mistral, Gemini (su capa de compatibilidad) y, en local, Ollama, vLLM o LM Studio. Por eso el
# adapter no se llama "GroqLLM": cambiar de proveedor es cambiar base_url, la clave y el modelo.
#
# Es el ÚNICO archivo del proyecto que importa el SDK `openai`. Traduce en los dos sentidos (PeticionLLM → el JSON de
# Chat Completions; la respuesta → RespuestaLLM) y convierte los errores del SDK en los del dominio.
import json
import logging
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx2
import openai
from openai import OpenAI
from openai.types.chat import ChatCompletion
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from asistente.application.ports.i_llm import ILLM
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.uso import Uso

logger = logging.getLogger(__name__)

# Se reintentan los errores del servidor y de la red. El 429 NO: puede ser la cuota por minuto (vuelve en 2 s) o la
# diaria (vuelve mañana), y lo dice la cabecera retry-after. Lo decide quien sabe qué hacer: otro modelo (módulo 94).
REINTENTABLES = {408, 409, 498, 500, 502, 503, 504}  # 498: la capa flex de Groq, sin capacidad
# Un 400 que no es culpa de la petición: el modelo ha escrito una tool call que no se puede interpretar (Groq lo
# devuelve con este código y el texto en failed_generation). El muestreo es aleatorio: repetir suele funcionar.
CODIGOS_REINTENTABLES = {"tool_use_failed"}
ESFUERZOS = {"bajo": "low", "medio": "medium", "alto": "high"}
MOTIVOS = {
    "stop": MotivoFin.FIN,
    "tool_calls": MotivoFin.TOOLS,
    "function_call": MotivoFin.TOOLS,
    "length": MotivoFin.LIMITE_TOKENS,
    "content_filter": MotivoFin.BLOQUEADA,
}


class OpenAICompatibleLLM(ILLM):
    def __init__(self, *, cliente: OpenAI, modelo: str, intentos: int = 2, pausa: float = 0.5):
        self._cliente = cliente  # uno por proceso (container.py): reutiliza la conexión HTTPS
        self._modelo = modelo
        self._intentos = intentos  # por petición, el primero incluido
        self._pausa = pausa  # la primera espera antes de reintentar (en los tests, 0)

    @property
    def modelo(self) -> str:
        return self._modelo

    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        cuerpo = _cuerpo(self._modelo, peticion)
        inicio = time.perf_counter()
        try:
            for intento in Retrying(
                stop=stop_after_attempt(self._intentos),
                # 0,5 s, 1 s, 2 s… más un azar (jitter): mil clientes que fallan a la vez no reintentan a la vez
                wait=wait_exponential_jitter(multiplier=self._pausa, max=4, jitter=self._pausa),
                retry=retry_if_exception(_reintentable),
                before_sleep=lambda estado: logger.warning(
                    "LLM %s: %s; reintento", self._modelo, _describir(estado.outcome.exception())
                ),
                reraise=True,
            ):
                with intento:
                    completion = self._cliente.chat.completions.create(**cuerpo)
        except openai.RateLimitError as e:
            raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}", _retry_after(e.response)) from e
        except openai.APIStatusError as e:
            if _reintentable(e):
                raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}") from e
            raise PeticionLLMException(f"{self._modelo}: {_describir(e)}") from e
        except openai.APIConnectionError as e:  # también APITimeoutError: sin respuesta del servidor
            raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}") from e
        except openai.APIError as e:  # el resto (una respuesta que el SDK no valida…): tampoco sale del port
            raise _traducir_otro(e, self._modelo) from e
        except ValueError as e:  # un 200 que no es JSON (un proxy que contesta HTML): el JSONDecodeError del SDK
            raise LLMNoDisponibleException(f"{self._modelo}: respuesta que no es JSON") from e
        if not isinstance(completion, ChatCompletion):  # con otro content-type, el SDK devuelve el texto tal cual
            raise LLMNoDisponibleException(f"{self._modelo}: respuesta que no es JSON")
        return _respuesta(completion, self._modelo, int((time.perf_counter() - inicio) * 1000))


def _traducir_otro(e: openai.APIError, modelo: str) -> Exception:
    """Un APIError que no es de HTTP ni de red: una respuesta que el SDK no puede validar, o un APIError sin código
    HTTP. Sin código o con uno transitorio, el modelo no está disponible; con otro código, la petición no vale."""
    if not e.code or e.code in CODIGOS_REINTENTABLES:
        return LLMNoDisponibleException(f"{modelo}: {_describir(e)}")
    return PeticionLLMException(f"{modelo}: {_describir(e)}")


def _reintentable(e: BaseException) -> bool:
    if isinstance(e, openai.APIConnectionError):
        return True
    if not isinstance(e, openai.APIStatusError):
        return False
    return e.status_code in REINTENTABLES or e.status_code >= 500 or _error(e).get("code") in CODIGOS_REINTENTABLES


def _error(e: openai.APIStatusError) -> dict:
    """El objeto error del proveedor ({"message", "type", "code"}). El SDK lo deja en e.body."""
    cuerpo = e.body if isinstance(e.body, dict) else {}
    error = cuerpo.get("error", cuerpo)
    return error if isinstance(error, dict) else {}


def _describir(e: BaseException | None) -> str:
    """Una línea para el log y la excepción: el status y el código y el mensaje del proveedor, recortados."""
    if isinstance(e, openai.APIStatusError):
        error = _error(e)
        codigo = error.get("code") or error.get("type") or ""
        return f"{e.status_code} {codigo} {str(error.get('message', ''))[:200]}".strip()
    if isinstance(e, openai.APIError):
        return f"{type(e).__name__} {e.code or ''} {str(e.message)[:200]}".strip()
    return type(e).__name__


def _retry_after(respuesta: httpx2.Response) -> float | None:
    """Los segundos que pide esperar el proveedor, para quien decida esperar o cambiar de modelo. En las tres formas
    que lee el propio SDK: `retry-after-ms`, `retry-after` en segundos y `retry-after` como fecha HTTP (Groq manda
    segundos; otro proveedor, quizá no)."""
    cabeceras = respuesta.headers
    try:
        if "retry-after-ms" in cabeceras:
            return float(cabeceras["retry-after-ms"]) / 1000
        valor = cabeceras["retry-after"]
    except (KeyError, ValueError):
        return None
    try:
        return float(valor)
    except ValueError:
        pass
    try:
        cuando = parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        return None
    return max(0.0, (cuando - datetime.now(UTC)).total_seconds())


# ── De nuestros tipos a los de Chat Completions ──
def _cuerpo(modelo: str, p: PeticionLLM) -> dict:
    mensajes = [{"role": "system", "content": p.sistema}] if p.sistema else []
    for m in p.mensajes:
        mensajes.extend(_mensajes(m))
    cuerpo: dict = {"model": modelo, "messages": mensajes}
    if p.tools:
        cuerpo["tools"] = [
            {
                "type": "function",
                "function": {"name": t.nombre, "description": t.descripcion, "parameters": t.parametros},
            }
            for t in p.tools
        ]
        cuerpo["tool_choice"] = "auto" if p.usar_tools else "none"
    if p.esquema:
        cuerpo["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": p.esquema.nombre, "schema": p.esquema.esquema, "strict": p.esquema.estricto},
        }
    if p.temperatura is not None:
        cuerpo["temperature"] = p.temperatura
    if p.esfuerzo is not None:
        cuerpo["reasoning_effort"] = ESFUERZOS[p.esfuerzo]
    if p.max_tokens is not None:
        cuerpo["max_completion_tokens"] = p.max_tokens
    return cuerpo


def _mensajes(m: Mensaje) -> list[dict]:
    if m.rol == RolMensaje.USUARIO:
        return [{"role": "user", "content": m.texto}]
    if m.rol == RolMensaje.MODELO:
        mensaje: dict = {"role": "assistant", "content": m.texto or None}
        if m.llamadas:
            mensaje["tool_calls"] = [
                {"id": ll.id, "type": "function", "function": {"name": ll.nombre, "arguments": ll.argumentos}}
                for ll in m.llamadas
            ]
        return [mensaje]
    # RolMensaje.TOOL: en Chat Completions, un mensaje "tool" por resultado, con el id de su llamada
    return [{"role": "tool", "tool_call_id": r.llamada_id, "content": r.contenido} for r in m.resultados]


# ── De la respuesta de Chat Completions a la nuestra ──
def _respuesta(c: ChatCompletion, modelo: str, duracion_ms: int) -> RespuestaLLM:
    if not c.choices:  # algunos proveedores compatibles responden así cuando filtran el contenido
        raise LLMNoDisponibleException(f"{modelo}: respuesta sin choices")
    eleccion = c.choices[0]
    m = eleccion.message
    llamadas = tuple(
        LlamadaTool(id=tc.id, nombre=tc.function.name, argumentos=tc.function.arguments or "{}")
        for tc in m.tool_calls or ()
        if tc.type == "function"
    )
    motivo = MotivoFin.TOOLS if llamadas else MOTIVOS.get(eleccion.finish_reason, MotivoFin.OTRO)
    # Groq devuelve el razonamiento de los gpt-oss en message.reasoning: un campo que no es del estándar (el SDK lo
    # guarda en model_extra). Otros proveedores no lo mandan: queda vacío.
    razonamiento = (m.model_extra or {}).get("reasoning") or ""
    return RespuestaLLM(
        mensaje=Mensaje.modelo(texto=m.content or "", llamadas=llamadas),
        motivo=motivo,
        uso=_uso(c),
        modelo=c.model or modelo,
        duracion_ms=duracion_ms,
        razonamiento=razonamiento,
    )


def _uso(c: ChatCompletion) -> Uso:
    u = c.usage
    if u is None:  # algún proveedor compatible no lo manda: mejor 0 que inventarlo
        return Uso()
    detalle_salida, detalle_entrada = u.completion_tokens_details, u.prompt_tokens_details
    return Uso(
        entrada=u.prompt_tokens,
        salida=u.completion_tokens,
        razonamiento=(detalle_salida.reasoning_tokens or 0) if detalle_salida else 0,
        cache=(detalle_entrada.cached_tokens or 0) if detalle_entrada else 0,
    )


def a_json(peticion: PeticionLLM, modelo: str) -> str:
    """El cuerpo que se mandaría, legible (manage.py probar_llm --ver-peticion). La clave no: va en una cabecera."""
    return json.dumps(_cuerpo(modelo, peticion), ensure_ascii=False, indent=2)
```

Lo que hace cada parte, y por qué:

- **Traduce en los dos sentidos** con funciones puras (`_cuerpo`, `_mensajes`, `_respuesta`, `_uso`): un mensaje `TOOL` del dominio con dos resultados son **dos** mensajes `"role": "tool"` en Chat Completions, cada uno con su `tool_call_id`; el turno del modelo con *tool calls* vuelve con `"content": null` y sus `tool_calls` tal cual llegaron.
- **`max_retries=0` en el SDK y reintentos propios con tenacity.** El SDK de OpenAI reintenta por su cuenta (2 veces por defecto) **también los `429`**, y espera lo que diga `retry-after` si no pasa de 2 minutos (`MAX_RETRY_AFTER_DELAY`, leído en `openai/_base_client.py`): una pregunta podía quedarse colgada minutos esperando una cuota. Para un agente con cuotas por minuto y por día es mejor decidir aquí: se reintentan los `5xx`, `408` y `409` (los dos que el propio SDK reintenta: *request timeout* y, en su código, *lock timeout*, un conflicto pasajero del servidor), `498` (la capa *flex* de Groq sin capacidad), los fallos de red y los *timeouts*, con *exponential backoff* y *jitter*. Con `intentos=2` (el valor por defecto, el primero incluido) es **un solo reintento**, tras 0,5 s más un azar de hasta otro 0,5 s; la serie 0,5 s, 1 s, 2 s… (con tope de 4 s) es la que seguiría con más intentos. El azar está para que mil clientes que fallan a la vez no reintenten a la vez.
- **El `429` no se reintenta**: sale como `LLMNoDisponibleException` con `reintentar_en` (la cabecera `retry-after`). Puede ser el minuto o el día; quien llama decide (módulo 94: abrir el *circuit breaker* de ese modelo ese tiempo y probar la reserva).
- **El `400 tool_use_failed` sí se reintenta.** Groq lo devuelve cuando el modelo ha escrito una *tool call* que no puede interpretar (con el texto en `failed_generation`). No es culpa de la petición: es una muestra mala, y la siguiente suele salir bien. Tras los intentos, es transitorio (otro modelo puede hacerlo mejor).
- **Los demás `4xx` son `PeticionLLMException`** al primer intento: una clave mal puesta (`401`), un modelo que no existe (`404`), un cuerpo demasiado grande (`413`), un *schema* que no admite el modo estricto (`400`). Repetir da lo mismo.
- **`retry-after` en tres formas** (`retry-after-ms`, segundos o fecha HTTP), las mismas que lee el SDK: Groq manda segundos; otros proveedores, no siempre. Si no se entiende ninguna, `reintentar_en` es `None`: no se inventa una espera.
- **Ningún error del SDK sale del *port***: `APIStatusError` (HTTP) y `APIConnectionError` (red) no lo cubren todo. El SDK también lanza `APIError` a secas, por ejemplo si no puede validar la respuesta. El último `except` lo traduce (`_traducir_otro`): sin código, no disponible; con código, la petición.
- **Un `200` que no es JSON, tampoco**: un *proxy* entre medias (una página de mantenimiento) puede contestar `200` con HTML. Lo que hace el SDK depende del *content-type*: con `application/json` lanza el `json.JSONDecodeError` de la librería estándar, que es un `ValueError` y no un error del SDK; con otro tipo (`text/html`), devuelve el texto tal cual, y `_respuesta()` fallaría con un `AttributeError` al buscar `choices` en una cadena. El `except ValueError` y el `isinstance(completion, ChatCompletion)` convierten los dos casos en `LLMNoDisponibleException` ("respuesta que no es JSON"): no es culpa de la petición, y otro modelo (o el mismo, más tarde) puede contestar.
- **Sin `choices`, no disponible**: algunos proveedores compatibles contestan un `200` sin `choices` cuando filtran el contenido (o con un `{"error": …}` en el cuerpo, que el SDK deja sin `choices`). No es culpa de la petición, y leer `choices[0]` daría un `IndexError` o un `TypeError` que saldría del *port*.
- **El mensaje de la excepción**: el *status*, el código del proveedor y su mensaje, recortado a 200 caracteres. Nunca la clave (va en una cabecera que no se registra) ni el cuerpo de la petición (lleva datos del usuario).
- **Con *tool calls*, el motivo es `TOOLS`**, diga lo que diga `finish_reason`: lo que el bucle necesita saber es si hay algo que ejecutar.
- **`reasoning` en `model_extra`**: el SDK es de OpenAI y no conoce el campo de Groq; pydantic lo guarda aparte. Otro proveedor no lo manda y queda vacío.
- **`tool_choice`: `"auto"` o `"none"`** según `usar_tools`. `"none"` es la forma estándar de decir "ves las *tools*, pero ahora contesta".
- **`max_completion_tokens`** y no `max_tokens` (obsoleto en Chat Completions): limita la salida **con** el razonamiento. Un tope bajo con un modelo que razona mucho puede dejar la respuesta vacía (`length`).

> 🔎 **Un cliente por proceso.** Crear un `OpenAI(...)` carga los certificados y prepara el contexto TLS; reutilizarlo mantiene la conexión abierta (*keep-alive*) y cada llamada se ahorra el saludo TLS. Es lo mismo que hace `ClienteIA` en los tickets (módulo 74, «Un cliente HTTP por proceso»), con `functools.lru_cache` por configuración para que los tests que cambian los ajustes tengan el suyo.

---

## 8. El `LLMFake`

```python
# asistente/tests/fakes/llm_fake.py — ILLM con guion: un LLM de mentira para tests deterministas (módulo 93)
"""Un LLM real no sirve para un test unitario: tarda, cuesta, necesita red y clave, y no contesta dos veces lo mismo.

LLMFake implementa el MISMO port y devuelve, en orden, los pasos del guion. Además apunta cada petición (es un spy),
para comprobar QUÉ le llegó al modelo: el historial, las tools, si podía llamarlas…

    llm = LLMFake([LLMFake.llamar("resumen_mes", mes="2026-09"), LLMFake.responder("Gastasteis 812 €.")])
"""

import json
from collections.abc import Callable

from asistente.application.ports.i_llm import ILLM
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.uso import Uso

# Un paso: una respuesta fija, una excepción que lanzar o una función que decide a partir de la petición
Paso = RespuestaLLM | Exception | Callable[[PeticionLLM], RespuestaLLM]


class GuionAgotadoError(AssertionError):
    """El código llamó al LLM más veces de las que el test esperaba."""


class LLMFake(ILLM):
    def __init__(self, guion: list[Paso], modelo: str = "fake"):
        self.guion = list(guion)
        self._modelo = modelo
        self.peticiones: list[PeticionLLM] = []

    @property
    def modelo(self) -> str:
        return self._modelo

    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        self.peticiones.append(peticion)
        if not self.guion:
            raise GuionAgotadoError(f"Llamada nº {len(self.peticiones)} al LLM y el guion ya se ha acabado")
        paso = self.guion.pop(0)
        if isinstance(paso, Exception):
            raise paso
        return paso(peticion) if callable(paso) else paso

    # ── Atajos para escribir guiones ──
    @staticmethod
    def responder(texto: str, uso: Uso | None = None, modelo: str = "fake") -> RespuestaLLM:
        return RespuestaLLM(Mensaje.modelo(texto=texto), MotivoFin.FIN, uso or Uso(100, 20), modelo)

    @staticmethod
    def llamar(nombre: str, **argumentos) -> RespuestaLLM:
        """Un turno con UNA tool call."""
        return LLMFake.llamadas((nombre, argumentos))

    @staticmethod
    def llamadas(*llamadas: tuple[str, dict | str]) -> RespuestaLLM:
        """Un turno con varias tool calls: llamadas(("a", {...}), ("b", '{"roto"')). Un str va tal cual: así se
        prueban los argumentos que no son JSON."""
        lista = tuple(
            LlamadaTool(f"fake-{i}", nombre, args if isinstance(args, str) else json.dumps(args))
            for i, (nombre, args) in enumerate(llamadas)
        )
        return RespuestaLLM(Mensaje.modelo(llamadas=lista), MotivoFin.TOOLS, Uso(100, 10), "fake")
```

- **Un guion, en orden**: cada `generar()` devuelve el siguiente paso. Un paso puede ser una respuesta fija, una excepción (para probar un `503` o un `429`) o una función que mira la petición y decide.
- **`peticiones`**: lo que el código mandó al modelo en cada llamada. Los tests del bucle (módulo 94) comprueban con esto que los resultados vuelven con su id, que la última vuelta va sin *tools*… Es un *spy*, además de un *fake*.
- **`GuionAgotadoError`** hereda de `AssertionError`: si el código llama al modelo más veces de las que el test esperaba, el test falla con un mensaje claro en vez de colgarse.
- **Hereda de `ILLM`**, como todos los *fakes* del proyecto (módulo 87): si al *port* le sale un método, el *fake* deja de instanciarse y te enteras.
- **Es un *fake*, no un *mock***: implementa el *port* de verdad, con comportamiento, y se reutiliza en todos los tests. Con `mocker.patch("…create")` en cada test acabarías probando cómo está escrito el código, no lo que hace.

---

## 9. El *composition root*

```python
# asistente/infrastructure/container.py — composition root del asistente (módulo 93)
#
# El único sitio que decide QUÉ adapter del LLM se usa y con qué ajustes. El resto recibe un ILLM ya montado; los
# tests pasan un LLMFake y no llegan nunca aquí.
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from asistente.application.ports.i_llm import ILLM
from asistente.domain.vo.precio import Precio
from asistente.infrastructure.llm.cliente_openai import cliente_del_proceso
from asistente.infrastructure.llm.openai_compatible_llm import OpenAICompatibleLLM


def llm(modelo: str | None = None) -> ILLM:
    if not settings.GROQ_API_KEY:  # mejor esto, al montar el LLM, que un 401 en mitad de una conversación
        raise ImproperlyConfigured("Falta GROQ_API_KEY: el asistente no puede hablar con ningún modelo.")
    cliente = cliente_del_proceso(settings.ASISTENTE_BASE_URL, settings.GROQ_API_KEY, settings.ASISTENTE_TIMEOUT)
    return OpenAICompatibleLLM(cliente=cliente, modelo=modelo or settings.ASISTENTE_MODELO)


def precio(modelo: str) -> Precio | None:
    """None si el modelo no está en la tabla: mejor "coste desconocido" que un coste inventado."""
    p = settings.ASISTENTE_PRECIOS.get(modelo)
    return Precio(*(Decimal(x) for x in p)) if p else None
```

- **El único sitio que elige el *adapter*.** El comando `probar_llm` (y en los siguientes módulos el bucle, la API y las tareas) recibe un `ILLM` ya montado; los tests pasan un `LLMFake` y nunca llegan aquí.
- **Sin clave, `ImproperlyConfigured`** al pedir el LLM al *container* (aquí, en `probar_llm`): mejor un error claro antes de llamar que un `401` en mitad de una conversación. Django arranca igual, sin clave: los tests y el resto de la app no la necesitan.
- **`precio()` devuelve `None`** para un modelo que no está en la tabla: "coste desconocido" es honesto; un precio inventado, no.
- **No importa `openai`**: solo los dos módulos de `infrastructure/llm/` (un contrato de import-linter lo vigila, §12).

---

## 10. Las primeras llamadas reales

```python
# asistente/management/commands/probar_llm.py — una llamada al LLM a través del port, para verla con tus ojos (módulo 93)
"""manage.py probar_llm "pregunta" — una llamada al LLM configurado, con sus tokens, su latencia y su coste.

Antes de construir nada encima: la temperature, el razonamiento y el structured output, de verdad. No usa la base de
datos ni tools.

    uv run python manage.py probar_llm "Explica qué es un presupuesto doméstico en una frase"
    uv run python manage.py probar_llm "Inventa un nombre para una app de gastos" --veces 3 --temperatura 1.5
    uv run python manage.py probar_llm "ayer 23,40 en el Mercadona con la tarjeta" --estructurado
"""

import json

from django.core.management.base import BaseCommand, CommandError

from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.exceptions.llm_exception import LLMException
from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.infrastructure import container
from asistente.infrastructure.llm.openai_compatible_llm import a_json
from core.infrastructure.clock.reloj_django import RelojDjango

# Structured output: el modelo DEBE devolver un JSON con esta forma (no "por favor, contesta en JSON"). En modo
# estricto, todos los campos van en required y los objetos con additionalProperties: false.
MOVIMIENTO = EsquemaRespuesta(
    nombre="movimiento",
    esquema={
        "type": "object",
        "properties": {
            "concepto": {"type": "string", "description": "Comercio o descripción corta"},
            "importe": {"type": "number", "description": "Negativo si es un gasto; positivo si es un ingreso"},
            "fecha": {"type": "string", "description": "AAAA-MM-DD, o vacío si no se sabe"},
            "cuenta": {"type": "string", "enum": ["Cuenta común", "Tarjeta", "Efectivo", ""]},
        },
        "required": ["concepto", "importe", "fecha", "cuenta"],
        "additionalProperties": False,
    },
)


class Command(BaseCommand):
    help = "Hace una llamada al LLM configurado y muestra la respuesta, los tokens, la latencia y el coste."

    def add_arguments(self, parser):
        parser.add_argument("pregunta")
        parser.add_argument("--sistema", default="Responde en español, breve.")
        parser.add_argument("--modelo", help="Otro modelo en vez de ASISTENTE_MODELO")
        parser.add_argument("--temperatura", type=float)
        parser.add_argument("--esfuerzo", choices=[e.value for e in EsfuerzoDeRazonamiento])
        parser.add_argument("--max-tokens", type=int)
        parser.add_argument("--estructurado", action="store_true", help="Extraer un movimiento como JSON")
        parser.add_argument("--veces", type=int, default=1, help="Repetir la MISMA petición")
        parser.add_argument("--ver-razonamiento", action="store_true", help="Enseñar el razonamiento del modelo")
        parser.add_argument("--ver-peticion", action="store_true", help="Enseñar el JSON que se envía")

    def handle(self, *args, **o):
        llm = container.llm(o["modelo"])
        sistema = o["sistema"]
        if o["estructurado"]:  # sin la fecha de hoy, "ayer" no significa nada: el modelo no tiene reloj
            sistema = f"Extrae el movimiento bancario que describe el usuario. Hoy es {RelojDjango().hoy()}."
        peticion = PeticionLLM(
            sistema=sistema,
            mensajes=(Mensaje.usuario(o["pregunta"]),),
            esquema=MOVIMIENTO if o["estructurado"] else None,
            temperatura=o["temperatura"],
            esfuerzo=EsfuerzoDeRazonamiento(o["esfuerzo"]) if o["esfuerzo"] else None,
            max_tokens=o["max_tokens"],
        )
        if o["ver_peticion"]:
            self.stdout.write(a_json(peticion, llm.modelo))
        for _ in range(o["veces"]):
            try:
                r = llm.generar(peticion)
            except LLMException as e:
                raise CommandError(f"El LLM no responde: {e}") from e
            if o["ver_razonamiento"] and r.razonamiento:
                self.stdout.write(self.style.WARNING(f"(razonamiento) {r.razonamiento.strip()}"))
            texto = r.texto.strip()
            if o["estructurado"]:  # la salida de un LLM es una entrada externa: como mínimo, se parsea
                texto = _json(r)
            self.stdout.write(texto)
            self.stdout.write(self.style.HTTP_INFO(_resumen(r)))


def _json(r: RespuestaLLM) -> str:
    try:
        return json.dumps(json.loads(r.texto), ensure_ascii=False)
    except json.JSONDecodeError as e:  # p. ej. cortado por max_tokens (motivo=limite_tokens)
        raise CommandError(f"El modelo no ha devuelto JSON válido ({r.motivo}): {e}") from e


def _resumen(r: RespuestaLLM) -> str:
    p = container.precio(r.modelo)
    coste = f"{p.coste(r.uso)} $" if p else "coste desconocido"
    u = r.uso
    return (
        f"  [{r.modelo} · {r.duracion_ms} ms · {r.motivo} · tokens: entrada {u.entrada}"
        f"{f' ({u.cache} de caché)' if u.cache else ''}, salida {u.salida} (razonamiento {u.razonamiento}) · {coste}]"
    )
```

- **Un comando, no un *script* suelto**: es un *adapter* de entrada como cualquier otro (pide el *port* al `container`), y lo vas a usar durante toda la Parte 7 para probar un modelo o una idea antes de meterla en el agente.
- **`--ver-peticion`** imprime el JSON exacto que viaja (la clave no: va en la cabecera `Authorization`).
- **Para extraer un movimiento, la fecha de hoy va en las instrucciones**: un LLM **no tiene reloj**, y sin ella "ayer" es una lotería (el módulo 96 lo hace bien: con `IReloj` y la zona horaria del hogar).
- **El *schema* en modo estricto**: todos los campos en `required` y `additionalProperties: false`, que es lo que exige Groq. Un campo que no se sabe se pide como texto vacío (o como `null`: ejercicio 1).

Con la clave en `.env` (`GROQ_API_KEY`):

```bash
uv run python manage.py probar_llm "Explica qué es un presupuesto doméstico en una frase" --ver-peticion
```

```text
{
  "model": "openai/gpt-oss-120b",
  "messages": [
    {
      "role": "system",
      "content": "Responde en español, breve."
    },
    {
      "role": "user",
      "content": "Explica qué es un presupuesto doméstico en una frase"
    }
  ]
}
Un presupuesto doméstico es un plan que registra y controla los ingresos y gastos de un hogar para gestionar sus finanzas de manera equilibrada.
  [openai/gpt-oss-120b · 923 ms · fin · tokens: entrada 92, salida 71 (razonamiento 34) · 0.000056 $]
```

Primero el JSON que viaja: el *system prompt* y la pregunta, nada más (sin `temperature` ni `reasoning_effort`: los del proveedor). Después la respuesta: 92 *tokens* de entrada (las dos frases y el preámbulo de `gpt-oss`) y 71 de salida, de los que 34 son razonamiento que no ves: **0,000056 $**. Menos de un segundo.

**La *temperature*.** La misma petición tres veces, con `--temperatura 1.5`:

```bash
uv run python manage.py probar_llm "Inventa un nombre para una app de gastos del hogar. Solo el nombre." --veces 3 --temperatura 1.5
```

```text
**CasaBalance**
  [openai/gpt-oss-120b · 347 ms · fin · tokens: entrada 97, salida 80 (razonamiento 67) · 0.000063 $]
¡HogarBudget!
  [openai/gpt-oss-120b · 306 ms · fin · tokens: entrada 97, salida 53 (razonamiento 39) · 0.000046 $]
GastoHogar.
  [openai/gpt-oss-120b · 398 ms · fin · tokens: entrada 97, salida 80 (razonamiento 66) · 0.000063 $]
```

Tres nombres distintos y hasta tres formatos (negritas, exclamaciones, un punto) para la misma petición. Para una *tool call* o para extraer un importe quieres lo contrario: lo más probable siempre (una *temperature* baja). En el asistente se deja la del proveedor y la variabilidad se controla con el *prompt* (módulo 96) y con *tools* que devuelven datos exactos.

**El razonamiento.** La misma cuenta con `--esfuerzo bajo` y `--esfuerzo alto`, enseñando lo que "piensa":

```bash
uv run python manage.py probar_llm "Un hogar gasta 1.240 € en agosto y 1.116 € en septiembre. ¿Qué variación porcentual hay? Solo el número." --esfuerzo bajo --ver-razonamiento
uv run python manage.py probar_llm "Un hogar gasta 1.240 € en agosto y 1.116 € en septiembre. ¿Qué variación porcentual hay? Solo el número." --esfuerzo alto --ver-razonamiento
```

```text
(razonamiento) Need compute ((1126? wait) September 1116 vs August 1240. Variation = (1116-1240)/1240*100 = -124/1240*100 = -10%. Actually 124/1240=0.1 so -10%. Output only number. Probably -10.
-10%
  [openai/gpt-oss-120b · 456 ms · fin · tokens: entrada 113, salida 78 (razonamiento 66) · 0.000064 $]
```

```text
(razonamiento) The user asks: "Un hogar gasta 1.240 € en agosto y 1.116 € en septiembre. ¿Qué variación porcentual hay? Solo el número." They want the percentage variation between the two amounts, presumably the change from August to September, expressed as a percent. They say "Solo el número." So we should give just the numeric result (maybe with sign? maybe just the absolute? Probably they want percent change: (new - old) / old * 100. So (1,116 - 1,240) / 1,240 * 100 = (-124) / 1240 * 100 = -10%. Actually compute: 1240 - 1116 = 124. So difference is -124 (decrease). Divided by 1240 = -0.1 => -10%. So the variation is -10%. If they want just the number, perhaps "-10". They might want "10%"? The phrasing "¿Qué variación porcentual hay? Solo el número." Usually they might want the percentage change magnitude: -10% (decrease). Since they ask "variación porcentual", it's typical to include sign. They say "Solo el número." Possibly just "-10". But might need to include the percent sign? They said "solo el número". So I think we should output "-10%"? However that includes the percent sign, not just number. But the percent sign might be considered part of the answer. Usually they'd want the number value. I'd respond with "-10". Could also say "-10%". But they explicitly say "Solo el número." So I'd give "-10". In Spanish: I'd say "-10". The answer: -10. Also could be "–10". Let's give -10.
-10
  [openai/gpt-oss-120b · 1139 ms · fin · tokens: entrada 113, salida 380 (razonamiento 369) · 0.000245 $]
```

La misma respuesta (correcta: −124 / 1.240 = −10 %), pero con `alto` el modelo generó **369 *tokens* de razonamiento**: casi 4 veces el coste y 2,5 veces el tiempo, para dar vueltas a si poner o no el símbolo `%`. Para preguntas simples, razonamiento bajo; para planificar varias *tools* o razonar sobre datos, más. Se decide con *evals* (módulo 103), no a ojo. Y fíjate en el idioma: el razonamiento de los `gpt-oss` va en inglés aunque la conversación sea en castellano; por eso, entre otras cosas, no es para el usuario.

**El *structured output*.** Un movimiento a partir de una frase:

```bash
uv run python manage.py probar_llm "ayer pagué 23,40 en el Mercadona con la tarjeta" --estructurado
```

```text
{"concepto": "Mercadona", "importe": -23.4, "fecha": "2026-10-28", "cuenta": "Tarjeta"}
  [openai/gpt-oss-120b · 830 ms · fin · tokens: entrada 277, salida 226 (razonamiento 184) · 0.000177 $]
```

El JSON cumple el *schema*: `cuenta` es una de las del `enum`, el gasto es negativo y "ayer" es el 28 porque las instrucciones llevan la fecha de hoy. Pero que cumpla el *schema* no significa que sea correcto: un `importe` de `0` o una fecha del año que viene también lo cumplen. Eso es el ejercicio 1.

- **`json_schema` con `strict: true`** (*constrained decoding*): el proveedor solo deja generar *tokens* que mantengan el JSON válido según el *schema*. Sin `strict`, es una petición amable ("*best effort*") que puede fallar.
- **`json.loads()` y aun así puede fallar**: si la respuesta se corta por `max_tokens` (`motivo=limite_tokens`), el JSON llega incompleto. El comando lo convierte en un `CommandError` claro.
- **277 *tokens* de entrada para una frase**: el *schema* también viaja (y se paga) en cada llamada.

> 🔎 **`max_completion_tokens` incluye el razonamiento.** `probar_llm "Cuenta del 1 al 50" --max-tokens 40` devolvió una respuesta **vacía** con `motivo=limite_tokens`: `salida 40 (razonamiento 38)`. El modelo gastó el presupuesto pensando y no le quedó para contestar. Con modelos de razonamiento, un tope de salida bajo no "acorta" la respuesta: la puede dejar en nada.

---

## 11. Los tests: un *fake*, un servidor de mentira y *cassettes*

![Cuatro niveles: LLMFake para el bucle y las tools, MockTransport para la traducción y los errores del adapter, cassettes para el adapter contra el proveedor real, y las evals del módulo 103 para la calidad](img/93-pruebas.svg)

### 11.1 El dominio y el `LLMFake`, sin Django

```python
# backend/asistente/tests/domain/vo/test_mensaje.py
"""Módulo 93: Mensaje, el idioma propio de la conversación, con sus reglas (sin Django ni SDK)."""

import pytest

from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.resultado_tool import ResultadoTool

LLAMADA = LlamadaTool("c1", "resumen_mes", '{"mes": "2026-09"}')
RESULTADO = ResultadoTool("c1", "resumen_mes", '{"gastos": "812.40"}')


def test_los_atajos_construyen_cada_rol():
    assert Mensaje.usuario("hola").rol == RolMensaje.USUARIO
    assert Mensaje.modelo(llamadas=(LLAMADA,)).llamadas == (LLAMADA,)
    assert Mensaje.de_tools((RESULTADO,)).resultados == (RESULTADO,)


def test_es_inmutable():
    with pytest.raises(AttributeError):
        Mensaje.usuario("hola").texto = "adiós"


@pytest.mark.parametrize(
    "construir, error",
    [
        (lambda: Mensaje(RolMensaje.USUARIO, "hola", llamadas=(LLAMADA,)), "Solo el modelo"),
        (lambda: Mensaje(RolMensaje.TOOL, llamadas=(LLAMADA,)), "Solo el modelo"),
        (lambda: Mensaje(RolMensaje.TOOL), "resultados de tools, y solo eso"),
        (lambda: Mensaje(RolMensaje.TOOL, "texto", resultados=(RESULTADO,)), "resultados de tools, y solo eso"),
        (lambda: Mensaje(RolMensaje.MODELO, resultados=(RESULTADO,)), "van en un mensaje TOOL"),
        (lambda: Mensaje.usuario("   "), "no puede estar vacío"),
    ],
)
def test_reglas(construir, error):
    with pytest.raises(ValueError, match=error):
        construir()
```

```python
# backend/asistente/tests/domain/vo/test_peticion_llm.py
"""Módulo 93: PeticionLLM, lo que viaja en una llamada, comprobado al construirse."""

import pytest

from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM

HOLA = (Mensaje.usuario("hola"),)


def test_por_defecto_sin_tools_ni_opciones():
    p = PeticionLLM(sistema="Responde breve.", mensajes=HOLA)
    assert (p.tools, p.usar_tools, p.esquema, p.temperatura, p.esfuerzo, p.max_tokens) == (
        (),
        True,
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    "cambios, error",
    [
        ({"mensajes": ()}, "al menos un mensaje"),
        ({"temperatura": 2.5}, "de 0 a 2"),
        ({"temperatura": -0.1}, "de 0 a 2"),
        ({"max_tokens": 0}, "positivo"),
    ],
)
def test_reglas(cambios, error):
    with pytest.raises(ValueError, match=error):
        PeticionLLM(**{"sistema": "", "mensajes": HOLA} | cambios)
```

```python
# backend/asistente/tests/domain/vo/test_precio.py
"""Módulo 93: cuánto cuesta una llamada (Uso y Precio). Decimal, nunca float: son dólares y se suman."""

from decimal import Decimal

from asistente.domain.vo.precio import Precio
from asistente.domain.vo.uso import Uso

GPT_OSS_120B = Precio(Decimal("0.15"), Decimal("0.60"), Decimal("0.075"))


def test_los_usos_se_suman():
    total = Uso(100, 20, 5, 0) + Uso(300, 40, 10, 128)
    assert total == Uso(400, 60, 15, 128)
    assert total.total == 460


def test_coste_de_una_llamada():
    # 92 de entrada a 0,15 $ y 76 de salida (razonamiento incluido) a 0,60 $ por millón
    assert GPT_OSS_120B.coste(Uso(entrada=92, salida=76, razonamiento=44)) == Decimal("0.000059")


def test_la_entrada_desde_la_cache_es_mas_barata():
    sin_cache = GPT_OSS_120B.coste(Uso(entrada=2000, salida=100))
    con_cache = GPT_OSS_120B.coste(Uso(entrada=2000, salida=100, cache=1536))
    assert (sin_cache, con_cache) == (Decimal("0.000360"), Decimal("0.000245"))
```

```python
# backend/asistente/tests/fakes/test_llm_fake.py
"""Módulo 93: el LLMFake cumple el port, sigue su guion y apunta lo que recibe."""

import pytest

from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.tests.fakes.llm_fake import GuionAgotadoError, LLMFake

PETICION = PeticionLLM(sistema="Responde breve.", mensajes=(Mensaje.usuario("¿Cuánto gastamos?"),))


def test_sigue_el_guion_en_orden_y_apunta_las_peticiones():
    llm = LLMFake([LLMFake.llamar("resumen_mes", mes="2026-09"), LLMFake.responder("812,40 €.")])

    primera, segunda = llm.generar(PETICION), llm.generar(PETICION)

    assert primera.motivo == MotivoFin.TOOLS
    assert (primera.llamadas[0].nombre, primera.llamadas[0].argumentos) == ("resumen_mes", '{"mes": "2026-09"}')
    assert (segunda.motivo, segunda.texto) == (MotivoFin.FIN, "812,40 €.")
    assert llm.peticiones == [PETICION, PETICION]


def test_un_paso_puede_ser_una_excepcion_o_una_funcion():
    llm = LLMFake([LLMNoDisponibleException("503"), lambda p: LLMFake.responder(p.mensajes[-1].texto.upper())])

    with pytest.raises(LLMNoDisponibleException):
        llm.generar(PETICION)
    assert llm.generar(PETICION).texto == "¿CUÁNTO GASTAMOS?"


def test_si_se_le_llama_de_mas_el_test_falla_con_un_mensaje_claro():
    llm = LLMFake([LLMFake.responder("hola")])
    llm.generar(PETICION)
    with pytest.raises(GuionAgotadoError, match="Llamada nº 2"):
        llm.generar(PETICION)


def test_argumentos_que_no_son_json_van_tal_cual():
    r = LLMFake.llamadas(("buscar", '{"texto": "Merca'), ("resumen_mes", {}))
    assert [ll.argumentos for ll in r.llamadas] == ['{"texto": "Merca', "{}"]
    assert [ll.id for ll in r.llamadas] == ["fake-0", "fake-1"]
```

### 11.2 El *adapter*, sin red: `httpx2.MockTransport`

El SDK acepta un cliente HTTP propio (`http_client=`), y un `httpx2.MockTransport` contesta en memoria con el formato real de Groq. Así se prueba la traducción en los dos sentidos y, sobre todo, **qué se reintenta y qué no**, contando las peticiones que llegan:

![Qué hace el adapter con cada error: 5xx, 408, 498, red y timeout se reintentan; 400 tool_use_failed se reintenta; 429 no, con retry-after; los demás 4xx son PeticionLLMException](img/93-reintentos.svg)

```python
# backend/asistente/tests/infrastructure/llm/test_openai_compatible_llm.py
"""Módulo 93: el adapter de Chat Completions sin red. Un MockTransport de httpx2 (el cliente HTTP del SDK de OpenAI)
contesta con el formato real de Groq; se comprueba la traducción en los dos sentidos y qué se reintenta."""

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx2
import pytest
from openai import OpenAI

from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.vo.declaracion_tool import DeclaracionTool
from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.resultado_tool import ResultadoTool
from asistente.domain.vo.uso import Uso
from asistente.infrastructure.llm.openai_compatible_llm import OpenAICompatibleLLM

MODELO = "openai/gpt-oss-120b"
RESUMEN = DeclaracionTool(
    "resumen_mes", "Totales de un mes", {"type": "object", "properties": {"mes": {"type": "string"}}}
)


def completion(mensaje: dict, finish_reason="stop", usage=None) -> dict:
    """Una respuesta de Chat Completions con la forma que devuelve Groq (recortada)."""
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1793290819,
        "model": MODELO,
        "choices": [{"index": 0, "message": {"role": "assistant", **mensaje}, "finish_reason": finish_reason}],
        "usage": usage
        or {
            "prompt_tokens": 91,
            "completion_tokens": 39,
            "total_tokens": 130,
            "completion_tokens_details": {"reasoning_tokens": 9},
        },
    }


class Servidor:
    """Contesta, en orden, las respuestas que le den (un dict es un 200; una tupla, (status, cuerpo, cabeceras);
    una excepción de httpx2, un fallo de red) y guarda lo que le llega."""

    def __init__(self, *respuestas):
        self.respuestas, self.peticiones = list(respuestas), []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.peticiones.append(json.loads(request.content))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        status, cuerpo, cabeceras = r if isinstance(r, tuple) else (200, r, {})
        return httpx2.Response(status, json=cuerpo, headers=cabeceras)


def adapter(servidor: Servidor, intentos=2) -> OpenAICompatibleLLM:
    cliente = OpenAI(
        base_url="https://groq.test/openai/v1",
        api_key="clave-de-test",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(servidor)),
    )
    return OpenAICompatibleLLM(cliente=cliente, modelo=MODELO, intentos=intentos, pausa=0)


def peticion(**cambios) -> PeticionLLM:
    return PeticionLLM(**{"sistema": "Responde breve.", "mensajes": (Mensaje.usuario("¿Cuánto gastamos?"),)} | cambios)


def test_una_respuesta_de_texto():
    servidor = Servidor(completion({"content": "812,40 €.", "reasoning": "Need total."}))

    r = adapter(servidor).generar(peticion())

    assert (r.texto, r.motivo, r.modelo, r.razonamiento) == ("812,40 €.", MotivoFin.FIN, MODELO, "Need total.")
    assert r.uso == Uso(entrada=91, salida=39, razonamiento=9, cache=0)
    assert servidor.peticiones == [
        {
            "model": MODELO,
            "messages": [
                {"role": "system", "content": "Responde breve."},
                {"role": "user", "content": "¿Cuánto gastamos?"},
            ],
        }
    ]


def test_tool_calls_y_su_ida_y_vuelta():
    llamada = {"id": "fc_1", "type": "function", "function": {"name": "resumen_mes", "arguments": '{"mes":"2026-08"}'}}
    servidor = Servidor(completion({"content": None, "tool_calls": [llamada]}, finish_reason="tool_calls"))

    r = adapter(servidor).generar(peticion(tools=(RESUMEN,)))

    assert r.motivo == MotivoFin.TOOLS
    assert r.llamadas == (LlamadaTool("fc_1", "resumen_mes", '{"mes":"2026-08"}'),)
    enviado = servidor.peticiones[0]
    assert enviado["tools"] == [
        {
            "type": "function",
            "function": {"name": "resumen_mes", "description": "Totales de un mes", "parameters": RESUMEN.parametros},
        }
    ]
    assert enviado["tool_choice"] == "auto"

    # El siguiente turno: el del modelo, tal cual, y un mensaje "tool" por resultado, con el id de su llamada
    historial = (
        Mensaje.usuario("¿Cuánto gastamos?"),
        r.mensaje,
        Mensaje.de_tools((ResultadoTool("fc_1", "resumen_mes", '{"gastos": "812.40"}'),)),
    )
    servidor.respuestas.append(completion({"content": "812,40 €."}))
    adapter(servidor).generar(peticion(mensajes=historial, tools=(RESUMEN,), usar_tools=False))

    assert servidor.peticiones[1]["messages"][2:] == [
        {"role": "assistant", "content": None, "tool_calls": [llamada]},
        {"role": "tool", "tool_call_id": "fc_1", "content": '{"gastos": "812.40"}'},
    ]
    assert servidor.peticiones[1]["tool_choice"] == "none"  # la última vuelta: ve las tools, no puede llamarlas


def test_opciones_structured_output_y_cache():
    esquema = EsquemaRespuesta("movimiento", {"type": "object", "properties": {}, "additionalProperties": False})
    uso = {"prompt_tokens": 2000, "completion_tokens": 100, "prompt_tokens_details": {"cached_tokens": 1536}}
    servidor = Servidor(completion({"content": "{}"}, usage=uso))

    r = adapter(servidor).generar(
        peticion(esquema=esquema, temperatura=0.2, esfuerzo=EsfuerzoDeRazonamiento.ALTO, max_tokens=300)
    )

    enviado = servidor.peticiones[0]
    assert enviado["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "movimiento", "schema": esquema.esquema, "strict": True},
    }
    assert (enviado["temperature"], enviado["reasoning_effort"], enviado["max_completion_tokens"]) == (0.2, "high", 300)
    assert r.uso == Uso(entrada=2000, salida=100, razonamiento=0, cache=1536)


@pytest.mark.parametrize(
    "finish_reason, motivo",
    [("length", MotivoFin.LIMITE_TOKENS), ("content_filter", MotivoFin.BLOQUEADA), ("raro", MotivoFin.OTRO)],
)
def test_motivos(finish_reason, motivo):
    servidor = Servidor(completion({"content": '{"conc'}, finish_reason=finish_reason))
    assert adapter(servidor).generar(peticion()).motivo == motivo


def test_un_5xx_se_reintenta():
    servidor = Servidor((503, {"error": {"message": "over capacity"}}, {}), completion({"content": "ok"}))

    assert adapter(servidor).generar(peticion()).texto == "ok"
    assert len(servidor.peticiones) == 2


def test_tras_los_intentos_un_5xx_es_transitorio():
    servidor = Servidor((503, {"error": {"message": "over capacity"}}, {}), (502, {}, {}))

    with pytest.raises(LLMNoDisponibleException, match="openai/gpt-oss-120b: 502"):
        adapter(servidor).generar(peticion())
    assert len(servidor.peticiones) == 2


def test_un_429_no_se_reintenta_y_dice_cuanto_esperar():
    error = {
        "error": {
            "message": "Rate limit reached for model `openai/gpt-oss-120b`",
            "type": "tokens",
            "code": "rate_limit_exceeded",
        }
    }
    servidor = Servidor((429, error, {"retry-after": "7"}))

    with pytest.raises(LLMNoDisponibleException, match="429 rate_limit_exceeded Rate limit reached") as e:
        adapter(servidor).generar(peticion())
    assert e.value.reintentar_en == 7.0
    assert len(servidor.peticiones) == 1


def test_retry_after_en_milisegundos_gana_a_los_segundos():
    """retry-after-ms es más preciso: si vienen las dos, como en el SDK, vale esa."""
    error = {"error": {"message": "Rate limit reached", "type": "tokens", "code": "rate_limit_exceeded"}}
    servidor = Servidor((429, error, {"retry-after-ms": "1500", "retry-after": "9"}))

    with pytest.raises(LLMNoDisponibleException) as e:
        adapter(servidor).generar(peticion())
    assert e.value.reintentar_en == 1.5


def test_retry_after_como_fecha_http():
    error = {"error": {"message": "Rate limit reached", "type": "tokens", "code": "rate_limit_exceeded"}}
    dentro_de_un_minuto = format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True)
    servidor = Servidor((429, error, {"retry-after": dentro_de_un_minuto}))

    with pytest.raises(LLMNoDisponibleException) as e:
        adapter(servidor).generar(peticion())
    assert 55 < e.value.reintentar_en <= 60


def test_una_respuesta_sin_choices_es_un_modelo_no_disponible():
    servidor = Servidor({"id": "c1", "object": "chat.completion", "created": 1, "model": MODELO, "choices": []})

    with pytest.raises(LLMNoDisponibleException, match="sin choices"):
        adapter(servidor).generar(peticion())


@pytest.mark.parametrize("tipo", ["application/json", "text/html"])
def test_un_200_que_no_es_json_es_un_modelo_no_disponible(tipo):
    """Un proxy entre medias que contesta una página de error con un 200. Con application/json, el SDK lanza el
    JSONDecodeError de la librería estándar; con otro tipo, devuelve el texto tal cual. Ninguno de los dos sale."""

    def servidor(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>Mantenimiento</html>", headers={"content-type": tipo})

    with pytest.raises(LLMNoDisponibleException, match="no es JSON"):
        adapter(servidor).generar(peticion())


def test_un_fallo_de_red_se_reintenta_y_acaba_siendo_transitorio():
    servidor = Servidor(httpx2.ConnectError("sin red"), httpx2.ReadTimeout("lento"))

    with pytest.raises(LLMNoDisponibleException, match="APITimeoutError"):
        adapter(servidor).generar(peticion())
    assert len(servidor.peticiones) == 2


def test_una_tool_call_mal_formada_se_reintenta_aunque_sea_un_400():
    error = {
        "error": {
            "message": "Failed to call a function. Please adjust your prompt. See 'failed_generation' for more details.",
            "type": "invalid_request_error",
            "code": "tool_use_failed",
            "failed_generation": '{"name": "resumen_mes", "arguments": {"mes": 2026-09}}',
        }
    }
    servidor = Servidor((400, error, {}), (400, error, {}))

    with pytest.raises(LLMNoDisponibleException, match="400 tool_use_failed Failed to call a function"):
        adapter(servidor).generar(peticion(tools=(RESUMEN,)))
    assert len(servidor.peticiones) == 2


@pytest.mark.parametrize("status", [400, 401, 404, 413])
def test_un_4xx_es_culpa_de_la_peticion_y_no_se_reintenta(status):
    error = {
        "error": {
            "message": "The model `gpt-9` does not exist",
            "type": "invalid_request_error",
            "code": "model_not_found",
        }
    }
    servidor = Servidor((status, error, {}))

    with pytest.raises(PeticionLLMException, match=f"{status} model_not_found The model `gpt-9` does not exist"):
        adapter(servidor).generar(peticion())
    assert len(servidor.peticiones) == 1
```

```python
# backend/asistente/tests/infrastructure/test_container.py
"""Módulo 93: el composition root del asistente."""

from decimal import Decimal

import pytest
from django.core.exceptions import ImproperlyConfigured

from asistente.infrastructure import container
from asistente.infrastructure.llm.openai_compatible_llm import OpenAICompatibleLLM


def test_sin_clave_no_se_monta_el_llm(settings):
    settings.GROQ_API_KEY = ""
    with pytest.raises(ImproperlyConfigured, match="Falta GROQ_API_KEY"):
        container.llm()


def test_monta_el_adapter_con_el_modelo_de_los_ajustes_o_el_pedido(settings):
    settings.GROQ_API_KEY, settings.ASISTENTE_MODELO = "clave", "openai/gpt-oss-120b"

    assert isinstance(container.llm(), OpenAICompatibleLLM)
    assert container.llm().modelo == "openai/gpt-oss-120b"
    assert container.llm("openai/gpt-oss-20b").modelo == "openai/gpt-oss-20b"


def test_el_cliente_http_es_uno_por_configuracion(settings):
    settings.GROQ_API_KEY = "clave"
    assert container.llm()._cliente is container.llm("openai/gpt-oss-20b")._cliente  # la conexión se reutiliza


def test_precio_de_un_modelo_y_coste_desconocido(settings):
    settings.ASISTENTE_PRECIOS = {"openai/gpt-oss-120b": ("0.15", "0.60", "0.075")}

    assert container.precio("openai/gpt-oss-120b").salida == Decimal("0.60")
    assert container.precio("modelo-nuevo") is None
```

### 11.3 Contra Groq de verdad, grabado: los *cassettes*

Un *mock* prueba tu código contra el formato que **tú crees** que devuelve el proveedor. Un ***cassette*** es la respuesta **real**, grabada una vez y reproducida en cada ejecución: el primer `pytest --record-mode=once` llama a Groq y guarda la petición y la respuesta en un YAML; los siguientes no tocan la red. Es la técnica de VCR (Ruby) llevada a Python por vcrpy, con pytest-recording para usarla como un *marker*.

```python
# backend/asistente/tests/conftest.py
"""Módulo 93: los cassettes. Una llamada real a Groq se graba UNA vez (con la clave) y los tests la reproducen sin red.

    uv run pytest asistente                                          # sin red ni clave: reproduce los cassettes
    GROQ_API_KEY=… uv run pytest asistente -k groq --record-mode=once   # graba los que falten

pytest-recording (vcrpy) intercepta el cliente HTTP del SDK. La cabecera Authorization NUNCA se graba, y la petición
tiene que coincidir byte a byte con la grabada (match_on con "body"): si cambia la traducción del adapter, el test
lo dice en vez de reproducir una respuesta a otra pregunta.
"""

import logging
import os

import pytest

logging.getLogger("vcr").setLevel(logging.WARNING)  # en INFO, una línea (con el cuerpo entero) por petición


@pytest.fixture(scope="module")
def vcr_config():
    return {
        "filter_headers": ["authorization", "cookie"],
        "before_record_response": _sin_cookies,
        "match_on": ["method", "scheme", "host", "path", "query", "body"],
        "decode_compressed_response": True,
    }


def _sin_cookies(respuesta: dict) -> dict:
    respuesta["headers"].pop("set-cookie", None)  # la cookie de Cloudflare: ni sirve ni tiene que estar en el repo
    respuesta["headers"].pop("Set-Cookie", None)
    return respuesta


@pytest.fixture
def clave(settings):
    """La clave real solo al grabar; al reproducir, cualquiera (no viaja: el cassette contesta)."""
    settings.GROQ_API_KEY = os.environ.get("GROQ_API_KEY") or "sin-clave-en-los-tests"
    settings.ASISTENTE_BASE_URL = "https://api.groq.com/openai/v1"
    settings.ASISTENTE_MODELO = "openai/gpt-oss-120b"
```

```python
# backend/asistente/tests/management/commands/test_probar_llm.py
"""Módulo 93: manage.py probar_llm con llamadas REALES a Groq, grabadas en cassettes (las salidas del módulo).

Sin red ni clave: cada test reproduce su cassette (tests/management/commands/cassettes/). La duración (ms) es la
única parte que cambia al reproducir: se compara sin ella.
"""

import re
from datetime import date
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command

pytestmark = [pytest.mark.vcr, pytest.mark.usefixtures("clave")]


def probar(*argumentos, **opciones) -> str:
    salida = StringIO()
    call_command("probar_llm", *argumentos, stdout=salida, no_color=True, **opciones)
    print(salida.getvalue())  # con -s, al grabar: la salida real que enseña el módulo
    return re.sub(r" · \d+ ms · ", " · N ms · ", salida.getvalue())


def test_groq_una_pregunta():
    assert probar("Explica qué es un presupuesto doméstico en una frase", ver_peticion=True) == SALIDAS["una"]


def test_groq_temperatura_alta():
    salida = probar("Inventa un nombre para una app de gastos del hogar. Solo el nombre.", veces=3, temperatura=1.5)
    assert salida == SALIDAS["temperatura"]


@pytest.mark.parametrize("esfuerzo", ["bajo", "alto"])
def test_groq_razonamiento(esfuerzo):
    pregunta = (
        "Un hogar gasta 1.240 € en agosto y 1.116 € en septiembre. ¿Qué variación porcentual hay? Solo el número."
    )
    assert probar(pregunta, esfuerzo=esfuerzo, ver_razonamiento=True) == SALIDAS[esfuerzo]


@time_machine.travel(date(2026, 10, 29))
def test_groq_structured_output():
    assert probar("ayer pagué 23,40 en el Mercadona con la tarjeta", estructurado=True) == SALIDAS["estructurado"]


SALIDAS = {
    "una": (
        "{\n"
        '  "model": "openai/gpt-oss-120b",\n'
        '  "messages": [\n'
        "    {\n"
        '      "role": "system",\n'
        '      "content": "Responde en español, breve."\n'
        "    },\n"
        "    {\n"
        '      "role": "user",\n'
        '      "content": "Explica qué es un presupuesto doméstico en una frase"\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Un presupuesto doméstico es un plan que registra y controla los ingresos y gastos de un hogar para gestionar sus finanzas de manera equilibrada.\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 92, salida 71 (razonamiento 34) · 0.000056 $]\n"
    ),
    "temperatura": (
        "**CasaBalance**\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 97, salida 80 (razonamiento 67) · 0.000063 $]\n"
        "¡HogarBudget!\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 97, salida 53 (razonamiento 39) · 0.000046 $]\n"
        "GastoHogar.\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 97, salida 80 (razonamiento 66) · 0.000063 $]\n"
    ),
    "bajo": (
        "(razonamiento) Need compute ((1126? wait) September 1116 vs August 1240. Variation = (1116-1240)/1240*100 = -124/1240*100 = -10%. Actually 124/1240=0.1 so -10%. Output only number. Probably -10.\n"
        "-10%\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 113, salida 78 (razonamiento 66) · 0.000064 $]\n"
    ),
    "alto": (
        '(razonamiento) The user asks: "Un hogar gasta 1.240 € en agosto y 1.116 € en septiembre. ¿Qué variación porcentual hay? Solo el número." They want the percentage variation between the two amounts, presumably the change from August to September, expressed as a percent. They say "Solo el número." So we should give just the numeric result (maybe with sign? maybe just the absolute? Probably they want percent change: (new - old) / old * 100. So (1,116 - 1,240) / 1,240 * 100 = (-124) / 1240 * 100 = -10%. Actually compute: 1240 - 1116 = 124. So difference is -124 (decrease). Divided by 1240 = -0.1 => -10%. So the variation is -10%. If they want just the number, perhaps "-10". They might want "10%"? The phrasing "¿Qué variación porcentual hay? Solo el número." Usually they might want the percentage change magnitude: -10% (decrease). Since they ask "variación porcentual", it\'s typical to include sign. They say "Solo el número." Possibly just "-10". But might need to include the percent sign? They said "solo el número". So I think we should output "-10%"? However that includes the percent sign, not just number. But the percent sign might be considered part of the answer. Usually they\'d want the number value. I\'d respond with "-10". Could also say "-10%". But they explicitly say "Solo el número." So I\'d give "-10". In Spanish: I\'d say "-10". The answer: -10. Also could be "–10". Let\'s give -10.\n'
        "-10\n"
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 113, salida 380 (razonamiento 369) · 0.000245 $]\n"
    ),
    "estructurado": (
        '{"concepto": "Mercadona", "importe": -23.4, "fecha": "2026-10-28", "cuenta": "Tarjeta"}\n'
        "  [openai/gpt-oss-120b · N ms · fin · tokens: entrada 277, salida 226 (razonamiento 184) · 0.000177 $]\n"
    ),
}
```

Así queda un *cassette* (recortado; el original guarda también las cabeceras de la respuesta, con las de las cuotas):

```yaml
interactions:
- request:
    body: '{"model":"openai/gpt-oss-120b","messages":[{"role":"system","content":"Responde en español, breve."},{"role":"user","content":"Explica qué es un presupuesto doméstico en una frase"}]}'
    headers:
      user-agent:
      - OpenAI/Python 3.41.0
    method: POST
    uri: https://api.groq.com/openai/v1/chat/completions
  response:
    body:
      string: '{"id":"chatcmpl-…","model":"openai/gpt-oss-120b","choices":[{"index":0,"message":{"role":"assistant","content":"Un presupuesto doméstico es un plan que registra y controla los ingresos y gastos de un hogar…","reasoning":"…"},"finish_reason":"stop"}],"usage":{"prompt_tokens":92,"completion_tokens":71,"completion_tokens_details":{"reasoning_tokens":34},…}}'
    status:
      code: 200
      message: OK
```

- **La clave no se graba**: `filter_headers` quita `Authorization` (y las *cookies*) antes de escribir el YAML. Compruébalo siempre con un `grep` de tu clave en `cassettes/` antes de hacer *commit*: un secreto en un repositorio se considera filtrado aunque lo borres después.
- **`match_on` con `body`**: el *cassette* solo contesta si la petición es **idéntica** a la grabada. Si mañana cambias cómo el *adapter* traduce un mensaje, el test falla ("*Can't find a match*") en vez de devolver la respuesta a otra pregunta. El *cassette* prueba el *adapter* en los dos sentidos.
- **Reproducir no necesita clave ni red**: el CI (sin secretos) los pasa igual. La duración es lo único que cambia al reproducir: el test la cambia por `N ms`.
- **Regrabar es una decisión**: `--record-mode=rewrite` con la clave cuando cambies la petición a propósito (otro *prompt*, otro modelo). Las salidas del módulo **son** las de los *cassettes*: lo que lees en el §10 es lo que reproducen los tests.

```bash
uv run pytest asistente -q          # sin red ni clave
```

```text
49 passed
```

> 🔎 **Un *cassette* no es una *eval*.** Prueba que tu código entiende **esa** respuesta del modelo; no que el modelo conteste bien. Si Groq cambia el modelo por detrás, los *cassettes* siguen en verde. La calidad se mide con muchos casos y métricas, contra el modelo vivo y con presupuesto: módulo 103.

---

## 12. Las fronteras, con import-linter

La app entra en los contratos de siempre (`root_packages`, `capas` con `infrastructure.llm` entre los *adapters* de salida, `nucleo-sin-frameworks` con `openai` y `httpx2` prohibidos, `nucleo-compartido`, un `asistente-nucleo` y un `asistente-adapters`, como cada app) y en dos nuevos:

```toml
# backend/pyproject.toml (extracto)
# ── Parte 7: el asistente. El dominio es Python puro (sus value objects son dataclasses, ni siquiera pydantic) y solo
# infrastructure/llm habla con el proveedor: el SDK de OpenAI (y su cliente HTTP) no aparece en nada más. Cambiar de
# proveedor es escribir otro adapter en esa carpeta.
[[tool.importlinter.contracts]]
id = "asistente-dominio-puro"
name = "El dominio del asistente es Python puro"
type = "forbidden"
source_modules = ["asistente.domain"]
forbidden_modules = ["pydantic", "openai", "httpx2", "tenacity"]

[[tool.importlinter.contracts]]
id = "asistente-proveedores"
name = "Solo infrastructure/llm habla con el proveedor del LLM"
type = "forbidden"
source_modules = ["asistente.application", "asistente.infrastructure.container", "asistente.management"]
forbidden_modules = ["openai", "httpx2", "tenacity"]
allow_indirect_imports = true
```

La contraprueba: un `import openai` en `domain/vo/uso.py`, un `from django.conf import settings` en el *port* y un `import openai` en `container.py`:

```text
El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos BROKEN
El dominio del asistente es Python puro BROKEN
Solo infrastructure/llm habla con el proveedor del LLM BROKEN
Contracts: 27 kept, 3 broken.
----------------
Broken contracts
----------------
El dominio y la aplicación no conocen Django, DRF, Celery ni la base de datos
-----------------------------------------------------------------------------
asistente.application is not allowed to import django:
-   asistente.application.ports.i_llm -> django (l.2)
asistente.application is not allowed to import openai:
-   asistente.application.ports.i_llm -> asistente.domain.vo.respuesta_llm (l.6)
    asistente.domain.vo.respuesta_llm -> asistente.domain.vo.uso (l.7)
    asistente.domain.vo.uso -> openai (l.2)
asistente.domain is not allowed to import openai:
-   asistente.domain.vo.uso -> openai (l.2)
El dominio del asistente es Python puro
---------------------------------------
asistente.domain is not allowed to import openai:
-   asistente.domain.vo.uso -> openai (l.2)
Solo infrastructure/llm habla con el proveedor del LLM
------------------------------------------------------
asistente.infrastructure.container is not allowed to import openai:
-   asistente.infrastructure.container -> openai (l.2)
```

Tres contratos rotos, y fíjate en el segundo error del primero: **el *port* no importa `openai`, pero lo arrastra** a través de `RespuestaLLM` → `Uso`. Por eso los contratos del núcleo miran también las dependencias indirectas, y por eso el de `container` las permite (`allow_indirect_imports`): el *container* importa el *adapter*, que sí usa el SDK, y eso es justo lo que queremos.

`docs/arquitectura.md` recoge la carpeta nueva y la regla:

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -79,4 +79,5 @@ Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que fi
 | `infrastructure/server/`, `crypto/` | Lo que se enchufa en los ajustes de django-oauth-toolkit (`ValidadorGastos`, `ScopesPorCliente`, los generadores de tokens) y la clave que firma los ID tokens | oauth |
 | `infrastructure/api/{authentication,permissions,views}/` | La API como *resource server*: `AutenticacionOAuth`, `ScopeRequerido`, `EsServicio` y el *mixin* `AceptaOAuth`, que usan las views de las demás apps | oauth |
+| `infrastructure/llm/` | El LLM del asistente (módulo 93): `OpenAICompatibleLLM(ILLM)` sobre la API Chat Completions con el SDK `openai` (Groq por defecto; cualquier proveedor compatible cambiando la URL, la clave y el modelo), los reintentos con tenacity y el cliente HTTP del proceso (`cliente_openai.py`). En los tests, `LLMFake` (`tests/fakes/llm_fake.py`) y cassettes de llamadas reales | asistente |
 
 `core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
@@ -137,5 +138,5 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
 1. `*.domain` y `*.application` (de todas las apps y de core) no importan django, rest_framework,
    drf_spectacular, django_filters, celery, channels, psycopg, opentelemetry, confluent_kafka, weasyprint,
-   pytesseract ni httpx (ni directa ni indirectamente).
+   pytesseract, httpx ni el SDK de un LLM (`openai`, `httpx2`) (ni directa ni indirectamente).
 2. Dentro de cada app, de arriba abajo (un solo contrato `layers` con todas las apps como `containers`; las capas
    que una app no tiene van entre paréntesis, opcionales): `infrastructure.api | infrastructure.signals.receivers |
@@ -163,4 +164,7 @@ Lo comprueba `uv run lint-imports` (contratos en `backend/pyproject.toml`, *job*
    las passkeys y los códigos TOTP se comprueban detrás de sus ports (`IWebAuthn`, `ITotp`), en un solo sitio. Esas
    librerías y `cryptography`, además, prohibidas en todos los núcleos (regla 1).
+8. (Módulo 93) En `asistente`, solo `infrastructure/llm` importa el SDK `openai`, su cliente HTTP (`httpx2`) o
+   tenacity: el resto del asistente habla con el modelo a través del port `ILLM`, con los tipos de su dominio
+   (`PeticionLLM`, `Mensaje`, `RespuestaLLM`). Su dominio es Python puro: ni siquiera pydantic.
 
 Una app nueva se añade a `root_packages`, a `containers` del contrato de capas y con sus contratos 4 y 5.
@@ -312,4 +316,5 @@ apps) sin PostgreSQL.
 | backoffice | nada propio | los use cases de tickets, importaciones y finanzas, con `Actor.soporte` | — |
 | oauth | clientes registrados (el *authorization server* del módulo 90, sobre django-oauth-toolkit) | — | la autenticación OAuth de la API y `AceptaOAuth` (las views de finanzas y hogares la usan) |
+| asistente | — (Parte 7: el agente de IA; módulo 93, el port `ILLM` y su adapter) | — | — |
 
 - Los procesos crean y borran movimientos con los use cases de finanzas, así que cada cambio tiene sus eventos
```

---

## 13. Lo que se comprobó

| Qué | Cómo | Resultado |
|---|---|---|
| Modelos de la cuenta | `GET /openai/v1/models` con la clave | 11 modelos; `gpt-oss-120b` y `20b` con 131.072 de *context window* y 65.536 de salida |
| Cuotas | Cabeceras `x-ratelimit-*` de una llamada real | 1.000 peticiones al día y 8.000 *tokens* por minuto, como dice la documentación |
| Memoria de un LLM | `sin_memoria.py` | Sin historial no sabe tu nombre; con él, sí (116 *tokens* de entrada) |
| *Temperature*, razonamiento, JSON | `probar_llm` (cassettes en `tests/management/commands/cassettes/`) | Salidas reales arriba |
| Reintentos del SDK | Lectura de `openai/_base_client.py` | Reintenta `408`, `409`, `429` y `5xx`, y espera `retry-after` hasta 2 minutos: por eso `max_retries=0` |
| `max_completion_tokens` | `--max-tokens 40` con un modelo de razonamiento | Respuesta vacía: 38 de los 40 *tokens*, razonando |
| *Adapter* sin red | `httpx2.MockTransport`, 20 tests | Traducción, motivos, qué se reintenta y cuántas veces |
| Claves fuera del repositorio | `grep` de la clave en el repositorio y los *cassettes* | Ni rastro |
| Fronteras | `lint-imports` (30 contratos) y la contraprueba | En verde; 3 rotos con la contraprueba |
| El proyecto | ruff, `makemigrations --check`, `spectacular` (esquema idéntico), `pytest -n 2` | Todos en verde (1 saltado sin Kafka), también sin `GROQ_API_KEY`; los del asistente, 49 |

---

## ✅ Resultado del módulo

Gastos tiene la base de su asistente, con la misma arquitectura que el resto del *backend*: un núcleo que habla su propio idioma (`PeticionLLM`, `Mensaje`, `RespuestaLLM`, `Uso`, `Precio`), un *port* `ILLM` que es lo único que el resto del código sabe de un modelo, un *adapter* sobre Chat Completions que encierra las rarezas del proveedor (el `reasoning` fuera del estándar, el `400 tool_use_failed`, los reintentos que el SDK haría mal para un agente) y que sirve igual para Groq, Ollama u OpenRouter, y tres niveles de tests que no necesitan red: el `LLMFake`, el `MockTransport` y los *cassettes* de llamadas reales. Sabes lo que cuesta cada llamada, cuántas caben en las cuotas, y has visto con tus ojos la *temperature*, el razonamiento y el *structured output*.

## ❌ Errores típicos

- **Creer que el modelo recuerda la conversación**: hay que reenviar el historial, y se paga cada vez.
- **Dejar que el SDK reintente los `429`**: con una cuota diaria agotada, cada pregunta espera minutos para nada; y con la de *tokens* por minuto, reintentar sin cambiar de modelo vuelve a chocar.
- **Reintentar un `400` o un `401` para siempre**, o tratar el `400 tool_use_failed` de Groq como un error de configuración.
- **El SDK repartido por el código**: `from openai import OpenAI` en las *views* y en las *tools*. Cambiar de proveedor (o probar) se vuelve imposible.
- **Tests contra el LLM real**: lentos, de pago, y "a veces fallan". O ***mocks*** en cada test en vez de un *fake* que cumple el *port*.
- **Un *cassette* con la clave dentro**: sin `filter_headers`, la cabecera `Authorization` se graba en el YAML y acaba en el repositorio.
- **Un *cassette* que contesta a otra pregunta**: sin `body` en `match_on`, un cambio en la petición sigue "pasando".
- **Confiar en el *structured output***: el JSON tiene la forma, no necesariamente sentido.
- **Olvidar que el modelo no tiene reloj**: sin la fecha en el *prompt*, "ayer" y "este mes" son una lotería.
- **Medir el coste solo con la respuesta visible**: el razonamiento se cobra como salida, y un `max_completion_tokens` bajo puede dejar la respuesta vacía.
- **Planificar con las peticiones por día y no con los *tokens* por minuto**: con 8.000 por minuto, un agente con veinte *tools* declaradas no hace ni una pregunta por minuto.
- **Nombres de modelo y precios en el código**: cambian cada pocos meses; van en los ajustes, con fecha.
- **La clave en el repositorio**, en un *log* o en el mensaje de una excepción.

## 🏋️ Ejercicios

1. **Valida el *structured output*.** `probar_llm --estructurado` acepta cualquier JSON que cumpla el *schema*. Haz que lo valide como cualquier entrada externa: importe distinto de 0 (y redondeado a céntimos: un modelo puede escribir `-23.399999`), fecha que no esté en el futuro (o desconocida: `null`), cuenta de la lista y JSON que de verdad sea JSON. Con **una sola definición** que dé a la vez el JSON Schema que se pide al modelo y la validación (pista: pydantic), y tests con el `LLMFake`.
2. **Elige modelo con datos.** Ejecuta la misma extracción ("anteayer cené con Marta en el Bar Manolo, 46,80 € en efectivo, a medias") con `openai/gpt-oss-120b`, `openai/gpt-oss-20b` y `qwen/qwen3.8-27b` (`--modelo`) y compara: ¿aciertan el importe (es a medias), el signo, la fecha y la cuenta? ¿Cuánto tarda y cuánto cuesta cada uno? Grábalo en *cassettes*.
3. **¿Cuánto costaría el asistente, y cuánto da de sí la capa gratuita?** Supón que una pregunta del agente son 3 llamadas de unos 2.500 *tokens* de entrada (instrucciones, *tools* e historial) y 250 de salida (con el razonamiento), y que 1.800 de esos 2.500 son un prefijo que no cambia (*prompt caching*). Calcula el coste mensual de un hogar que hace 10 preguntas al día con `gpt-oss-120b` y con `gpt-oss-20b`, y cuántas preguntas caben al día y por minuto en la capa gratuita.

<details>
<summary>Solución</summary>

### 1. Validar el *structured output*

El *schema* dice **qué forma** tiene el JSON; las reglas de negocio se comprueban aparte, como con cualquier entrada externa (un *serializer* en una API, un *field validator* aquí). Con pydantic, **una clase da las dos cosas**: `model_json_schema()` es lo que se pide al modelo y `model_validate_json()` lo que se le exige. Y como no hay valores por defecto, todos los campos salen en `required`, y `extra="forbid"` pone el `additionalProperties: false` del modo estricto. Lo que no se sabe es `null` (un `X | None`), no un texto vacío.

```diff
diff --git a/backend/asistente/management/commands/probar_llm.py b/backend/asistente/management/commands/probar_llm.py
--- a/backend/asistente/management/commands/probar_llm.py
+++ b/backend/asistente/management/commands/probar_llm.py
@@ -11,6 +11,10 @@ datos ni tools.
 
 import json
+from datetime import date
+from decimal import Decimal
+from typing import Annotated, Literal
 
 from django.core.management.base import BaseCommand, CommandError
+from pydantic import BaseModel, ConfigDict, Field, ValidationError, WithJsonSchema, field_validator
 
 from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
@@ -24,20 +28,39 @@ from asistente.infrastructure.llm.openai_compatible_llm import a_json
 from core.infrastructure.clock.reloj_django import RelojDjango
 
+
+# Ejercicio 1: UNA definición para las dos cosas. Su JSON Schema es lo que se pide al modelo (structured output) y su
+# validación, lo que se le exige a la respuesta: el schema garantiza la forma; las reglas, el sentido. (Sin docstring:
+# pydantic lo pondría en el schema como "description", y el modelo lo leería en cada llamada.)
+class MovimientoExtraido(BaseModel):
+    model_config = ConfigDict(extra="forbid")  # additionalProperties: false, lo que exige el modo estricto
+
+    concepto: str = Field(min_length=1, max_length=255, description="Comercio o descripción corta")
+    # Decimal (dinero), pero en el schema un number: es lo que escribe el modelo
+    importe: Annotated[Decimal, WithJsonSchema({"type": "number"})] = Field(
+        description="Negativo si es un gasto; positivo si es un ingreso"
+    )
+    fecha: date | None = Field(description="AAAA-MM-DD, o null si no se sabe")
+    cuenta: Literal["Cuenta común", "Tarjeta", "Efectivo"] | None = Field(description="null si no se dice")
+
+    @field_validator("importe")
+    @classmethod
+    def no_cero(cls, valor: Decimal) -> Decimal:
+        valor = valor.quantize(Decimal("0.01"))  # el modelo puede escribir -23.399999
+        if valor == 0:
+            raise ValueError("un movimiento no puede ser de 0 €")
+        return valor
+
+    @field_validator("fecha")
+    @classmethod
+    def no_futura(cls, valor: date | None) -> date | None:
+        if valor and valor > RelojDjango().hoy():
+            raise ValueError("la fecha está en el futuro")
+        return valor
+
+
 # Structured output: el modelo DEBE devolver un JSON con esta forma (no "por favor, contesta en JSON"). En modo
-# estricto, todos los campos van en required y los objetos con additionalProperties: false.
-MOVIMIENTO = EsquemaRespuesta(
-    nombre="movimiento",
-    esquema={
-        "type": "object",
-        "properties": {
-            "concepto": {"type": "string", "description": "Comercio o descripción corta"},
-            "importe": {"type": "number", "description": "Negativo si es un gasto; positivo si es un ingreso"},
-            "fecha": {"type": "string", "description": "AAAA-MM-DD, o vacío si no se sabe"},
-            "cuenta": {"type": "string", "enum": ["Cuenta común", "Tarjeta", "Efectivo", ""]},
-        },
-        "required": ["concepto", "importe", "fecha", "cuenta"],
-        "additionalProperties": False,
-    },
-)
+# estricto, todos los campos van en required y los objetos con additionalProperties: false; pydantic ya lo escribe así
+# (sin valores por defecto, todos son obligatorios; los opcionales son "X o null").
+MOVIMIENTO = EsquemaRespuesta(nombre="movimiento", esquema=MovimientoExtraido.model_json_schema())
 
 
@@ -80,5 +103,5 @@ class Command(BaseCommand):
                 self.stdout.write(self.style.WARNING(f"(razonamiento) {r.razonamiento.strip()}"))
             texto = r.texto.strip()
-            if o["estructurado"]:  # la salida de un LLM es una entrada externa: como mínimo, se parsea
+            if o["estructurado"]:
                 texto = _json(r)
             self.stdout.write(texto)
@@ -87,8 +110,11 @@ class Command(BaseCommand):
 
 def _json(r: RespuestaLLM) -> str:
+    """Ejercicio 1: la salida de un LLM es una entrada externa y se valida, como el body de una request."""
     try:
-        return json.dumps(json.loads(r.texto), ensure_ascii=False)
-    except json.JSONDecodeError as e:  # p. ej. cortado por max_tokens (motivo=limite_tokens)
-        raise CommandError(f"El modelo no ha devuelto JSON válido ({r.motivo}): {e}") from e
+        movimiento = MovimientoExtraido.model_validate_json(r.texto)
+    except ValidationError as e:  # también un JSON roto: p. ej. cortado por max_tokens (motivo=limite_tokens)
+        errores = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'json'}: {x['msg']}" for x in e.errors())
+        raise CommandError(f"El modelo no ha devuelto un movimiento válido ({r.motivo}): {errores}") from e
+    return json.dumps(movimiento.model_dump(mode="json"), ensure_ascii=False)
```

- **Sin *docstring* en la clase**: pydantic lo pondría en el *schema* como `description`, y el modelo lo leería (y lo pagarías) en cada llamada. Los comentarios de Python no viajan.
- **`Decimal` con `WithJsonSchema({"type": "number"})`**: el dinero es `Decimal` en Python, pero en el JSON Schema de pydantic un `Decimal` es "número **o** texto con un patrón", y el modelo podría escribir cualquiera de los dos. Al modelo se le pide un `number`; pydantic lo convierte.
- **`model_validate_json()`** valida el texto directamente: un JSON roto (cortado por `max_tokens`) es un error de validación más, con su `loc` (`json`).

```python
# backend/asistente/tests/management/commands/test_probar_llm_estructurado.py
"""Módulo 93, ejercicio 1: el structured output se valida como cualquier entrada externa (con LLMFake, sin red)."""

from datetime import date
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command
from django.core.management.base import CommandError

from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.infrastructure import container
from asistente.tests.fakes.llm_fake import LLMFake


@pytest.fixture(autouse=True)
def hoy():
    with time_machine.travel(date(2026, 10, 29)):
        yield


def extraer(monkeypatch, respuesta: str | RespuestaLLM) -> tuple[str, LLMFake]:
    llm = LLMFake([LLMFake.responder(respuesta) if isinstance(respuesta, str) else respuesta])
    monkeypatch.setattr(container, "llm", lambda modelo=None: llm)
    salida = StringIO()
    call_command("probar_llm", "ayer pagué 23,40 en el Mercadona con la tarjeta", estructurado=True, stdout=salida)
    return salida.getvalue(), llm


def test_un_movimiento_valido_sale_normalizado(monkeypatch):
    salida, llm = extraer(
        monkeypatch, '{"concepto": "Mercadona", "importe": -23.399999, "fecha": "2026-10-28", "cuenta": "Tarjeta"}'
    )

    assert '{"concepto": "Mercadona", "importe": "-23.40", "fecha": "2026-10-28", "cuenta": "Tarjeta"}' in salida
    peticion = llm.peticiones[0]
    assert "Hoy es 2026-10-29" in peticion.sistema
    assert peticion.esquema.estricto
    assert peticion.esquema.esquema["required"] == ["concepto", "importe", "fecha", "cuenta"]
    assert peticion.esquema.esquema["additionalProperties"] is False
    assert "Ejercicio" not in str(peticion.esquema.esquema)  # nada de comentarios nuestros en lo que lee el modelo


def test_lo_que_no_se_sabe_es_null(monkeypatch):
    salida, _ = extraer(monkeypatch, '{"concepto": "Bar", "importe": -5, "fecha": null, "cuenta": null}')
    assert '"fecha": null, "cuenta": null' in salida


@pytest.mark.parametrize(
    "respuesta, error",
    [
        (
            '{"concepto": "Mercadona", "importe": 0, "fecha": null, "cuenta": null}',
            "importe: Value error, un movimiento no puede ser de 0 €",
        ),
        (
            '{"concepto": "Mercadona", "importe": -5, "fecha": "2026-11-02", "cuenta": null}',
            "fecha: Value error, la fecha está en el futuro",
        ),
        (
            '{"concepto": "Mercadona", "importe": -5, "fecha": null, "cuenta": "Visa Oro"}',
            "cuenta: Input should be 'Cuenta común', 'Tarjeta' or 'Efectivo'",
        ),
        (
            '{"concepto": "Mercadona", "importe": -5, "fecha": null, "cuenta": null, "nota": "x"}',
            "nota: Extra inputs are not permitted",
        ),
        (
            '{"concepto": "", "importe": -5, "fecha": null, "cuenta": null}',
            "concepto: String should have at least 1 character",
        ),
    ],
)
def test_lo_que_cumple_la_forma_pero_no_tiene_sentido_se_rechaza(monkeypatch, respuesta, error):
    with pytest.raises(CommandError, match=f"no ha devuelto un movimiento válido \\(fin\\): {error}"):
        extraer(monkeypatch, respuesta)


def test_un_json_cortado_por_max_tokens(monkeypatch):
    cortada = RespuestaLLM(Mensaje.modelo(texto='{"concepto": "Merca'), MotivoFin.LIMITE_TOKENS)
    with pytest.raises(CommandError, match=r"\(limite_tokens\): json: Invalid JSON"):
        extraer(monkeypatch, cortada)
```

Con el modelo real, la extracción sale validada (el importe como `Decimal` con dos decimales):

```text
{"concepto": "Mercadona", "importe": "-23.40", "fecha": "2026-10-28", "cuenta": "Tarjeta"}
  [openai/gpt-oss-120b · 1244 ms · fin · tokens: entrada 340, salida 251 (razonamiento 209) · 0.000202 $]
```

El *schema* generado por pydantic es más largo (los `title`, `minLength`, `format: date`): 340 *tokens* de entrada frente a 277. Groq lo acepta en modo estricto tal cual.

### 2. Tres modelos, la misma extracción

```bash
for m in openai/gpt-oss-120b openai/gpt-oss-20b qwen/qwen3.8-27b; do
  echo "== $m"
  uv run python manage.py probar_llm "anteayer cené con Marta en el Bar Manolo, 46,80 € en efectivo, a medias" --estructurado --modelo $m
done
```

```text
== openai/gpt-oss-120b
{"concepto": "Bar Manolo", "importe": "-23.40", "fecha": "2026-10-27", "cuenta": "Efectivo"}
  [openai/gpt-oss-120b · 1425 ms · fin · tokens: entrada 348, salida 414 (razonamiento 370) · 0.000301 $]
== openai/gpt-oss-20b
{"concepto": "Bar Manolo", "importe": "-46.80", "fecha": "2026-10-27", "cuenta": "Efectivo"}
  [openai/gpt-oss-20b · 811 ms · fin · tokens: entrada 348, salida 466 (razonamiento 422) · 0.000166 $]
== qwen/qwen3.8-27b
{"concepto": "Cena Bar Manolo con Marta", "importe": "23.40", "fecha": "2026-10-27", "cuenta": "Efectivo"}
  [qwen/qwen3.8-27b · 292 ms · fin · tokens: entrada 65, salida 49 (razonamiento 0) · 0.000248 $]
```

Los *cassettes*, en `test_probar_llm.py` (`test_groq_tres_modelos_la_misma_extraccion`, uno por modelo); el precio de Qwen, en los ajustes:

```diff
diff --git a/backend/config/settings/base.py b/backend/config/settings/base.py
--- a/backend/config/settings/base.py
+++ b/backend/config/settings/base.py
@@ -447,4 +447,5 @@ ASISTENTE_PRECIOS = {
     "openai/gpt-oss-120b": ("0.15", "0.60", "0.075"),
     "openai/gpt-oss-20b": ("0.075", "0.30", "0.037"),
+    "qwen/qwen3.8-27b": ("0.80", "4.00", "0.80"),  # ejercicio 2 (sin precio de caché publicado: el de entrada)
 }
 
```

| | `gpt-oss-120b` | `gpt-oss-20b` | `qwen3.8-27b` |
|---|---|---|---|
| Importe (a medias: −23,40) | ✓ | ✗ −46,80 | ✗ **+23,40**: un ingreso |
| Fecha (anteayer: 27) | ✓ | ✓ | ✓ |
| Cuenta | ✓ | ✓ | ✓ |
| Latencia | 1.425 ms | 811 ms | 292 ms |
| Coste | 0,000301 $ | 0,000166 $ | 0,000248 $ |

- **Solo el grande acierta todo**, y razonando 370 *tokens* (el 89 % de su salida). El de 20B razona aún más (422) y se olvida de "a medias". Qwen, sin razonar (en Groq, su modo por defecto no devuelve razonamiento), es el más rápido y se equivoca en lo que más importa: el **signo**.
- **La validación del ejercicio 1 no lo caza**: `+23,40` es un importe válido. Hay errores que solo se ven comparando con la respuesta esperada. Eso es una ***eval***: 30-50 frases con su respuesta correcta y un *script* que cuente aciertos, coste y latencia por modelo (módulo 103). Una frase no es una evaluación: es una anécdota.
- **Qwen dice 65 *tokens* de entrada** para una petición que lleva el *schema* entero: es lo que informa Groq en su `usage` (el *cassette* lo guarda tal cual), y no puede incluir todo el *schema* (el §5.3 ya avisaba de que la `usage` no siempre cuadra con lo que ocupa la petición). No compares modelos por los *tokens* que dicen gastar: compara el coste por **tarea**. Aun así, Qwen sale más caro, porque su precio por *token* es cinco veces el de `gpt-oss-120b` en entrada y casi siete en salida.

### 3. El coste mensual y la capa gratuita

Con las suposiciones del enunciado (que el módulo 94 medirá de verdad), una pregunta son 3 × 2.500 = **7.500 *tokens* de entrada** y 3 × 250 = **750 de salida**.

- **`gpt-oss-120b`**: 7.500 × 0,15 + 750 × 0,60 = 1.125 + 450 = 1.575 millonésimas de dólar → **0,0016 $ por pregunta**. Con el prefijo en caché en la segunda y la tercera llamada (2 × 1.800 = 3.600 *tokens* a 0,075 en vez de 0,15): −270 → **0,0013 $**.
- **Un hogar, 10 preguntas al día**: 300 al mes → **0,47 $ al mes** (0,39 $ con la caché). Mil hogares, unos 400-470 $ al mes.
- **`gpt-oss-20b`**: 7.500 × 0,075 + 750 × 0,30 = 787,5 → 0,0008 $ por pregunta, **0,24 $ al mes** por hogar: la mitad. Si las *evals* dicen que basta para una parte de las preguntas, enrutar por dificultad es dinero.
- **La capa gratuita, por día**: 200.000 *tokens* / 8.250 por pregunta = **24 preguntas al día** por modelo, para toda la aplicación. Los *tokens* servidos desde la caché no cuentan para las cuotas: con 3.600 cacheados, 4.650 por pregunta → 43 al día. Las 1.000 peticiones diarias (333 preguntas) no son el límite.
- **Y por minuto**: 8.000 *tokens* / 4.650 = **una pregunta por minuto**. Dos personas preguntando a la vez ya chocan con el `429`.

Conclusiones que guían los siguientes módulos: la reserva de modelos (94) duplica la cuota (cada modelo tiene la suya); las declaraciones de *tools* son la mayor parte de la entrada y hay que mantenerlas cortas (95); el prefijo estable que se cachea es dinero y cuota (96 y 99); y la capa gratuita es para desarrollar: producción, con la de pago y una cuota por hogar (98).
</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"What is a token, and why should a developer care?" (¿Qué es un token y por qué importa?)</summary>

**In English:** A token is the smallest unit of text the model reads and writes, roughly three or four characters on average, more for numbers and non-English text. It's the unit of price, input and output priced separately, the unit of rate limits, tokens per minute and per day, and the unit of latency, because the answer is generated token by token. Reasoning models also produce hidden reasoning tokens that you pay as output. So prompt size, tool declarations and conversation length are cost and capacity decisions, not just style.

**En castellano:** en Gastos, una frase de diez palabras son 84 *tokens* de entrada con `gpt-oss` (el preámbulo de su formato), y un *schema* de cuatro campos, unos 200 más.
</details>

<details>
<summary>"How would you integrate an LLM into a hexagonal architecture?" (¿Cómo integrarías un LLM en una arquitectura hexagonal?)</summary>

**In English:** Like any external dependency. The core defines a port with its own types: a request with instructions, the full message history, tool declarations and options, and a response with the model's turn, token usage and finish reason. Adapters translate to each provider's SDK, convert its errors into the domain's own exceptions and hide its quirks. The composition root picks the adapter, and tests use a fake that follows a script. The agent loop and the tools never import an SDK, and an import-linter contract enforces it, so switching providers or testing in milliseconds is cheap.

**En castellano:** `ILLM` en `application/ports/`, los tipos en `domain/vo/`, `OpenAICompatibleLLM` en `infrastructure/llm/`, `LLMFake` en `tests/fakes/` y cuatro contratos de import-linter (los dos de cada app y dos propios: el dominio puro y quién habla con el proveedor).
</details>

<details>
<summary>"How do you make an LLM integration resilient? What do you retry?" (¿Cómo la haces resiliente? ¿Qué reintentas?)</summary>

**In English:** I separate errors by what fixes them. Server errors, 408, network failures and timeouts are transient: I retry a couple of times with exponential backoff and jitter. A 429 is different: the retry-after header tells me whether it's a per-minute or a daily quota, so I don't retry blindly; I surface the wait time and let the caller decide, which in my project means opening a circuit breaker for that model and falling back to another one with its own quota. Other 4xx errors, a bad key or an unknown model, are my fault and are never retried. I disable the SDK's built-in retries because it would also retry 429s and wait up to two minutes. There's one provider-specific case: Groq returns a 400 `tool_use_failed` when the model writes a malformed tool call, which is really a bad sample, so I retry that one.

**En castellano:** cada intento con su *timeout* (y uno para conectar), y el número de intentos pequeño: la latencia de una pregunta es la suma de todo.
</details>

<details>
<summary>"How do you test code that calls an LLM?" (¿Cómo pruebas código que llama a un LLM?)</summary>

**In English:** At several levels. Unit tests use a fake that implements the port and returns a scripted sequence of responses; it's deterministic, free and fast, and it records every request so I can assert what was sent. The adapter is tested against an in-memory HTTP transport with the provider's real response format, to check translation and which errors are retried. Then I record real interactions once with VCR-style cassettes and replay them in CI with no network and no key, matching the request body exactly, so a change in translation fails the test. None of that measures quality: for that I run evals, many cases with expected answers and metrics, against the live model and with a budget.

**En castellano:** lo que **no** hago es un test que llame al modelo real y espere un texto exacto: con *sampling*, eso es una lotería.
</details>

<details>
<summary>"What are VCR cassettes, and what are the risks?" (¿Qué son los cassettes y qué riesgos tienen?)</summary>

**In English:** A cassette is a recorded HTTP interaction: the first run hits the real API and stores the request and response in a file; later runs replay it without the network. The risks are leaking secrets, so I filter authorization headers and cookies before writing and grep the cassettes before committing; replaying a response to a different request, so I match on the body too; and false confidence, because a cassette proves my code understands that response, not that the model still behaves that way. Re-recording is a deliberate action when the request changes.

**En castellano:** pytest-recording + vcrpy, con `filter_headers=["authorization", "cookie"]` y `match_on` con `"body"`.
</details>

<details>
<summary>"What is structured output? Is it enough to trust the response?" (¿Qué es el structured output? ¿Basta para fiarte?)</summary>

**In English:** You give the provider a JSON Schema and, in strict mode, it constrains decoding so the model can only produce JSON that matches it. That guarantees shape, not meaning: an amount of zero, a date in the future or the wrong sign all match the schema. I treat the model's output as untrusted external input and validate business rules, ideally with one definition that generates the schema and validates the result, like a pydantic model. And some errors, like a sign or a misread amount, can only be caught by comparing with expected answers in evals.

**En castellano:** en el ejercicio 2, Qwen devolvió una cena como ingreso (`+23,40`): un JSON perfecto que ninguna validación de forma detecta.
</details>

<details>
<summary>"What are reasoning models, and when would you raise the reasoning effort?" (¿Qué son los modelos de razonamiento y cuándo subirías el esfuerzo?)</summary>

**In English:** They generate hidden reasoning tokens before the answer. That improves multi-step tasks, like planning which tools to call or chaining calculations, but you pay those tokens as output and they add latency. I'd keep the effort low by default and raise it only where evals show a real gain. I measured the same percentage question at low and high effort: same answer, but 66 versus 369 reasoning tokens, almost four times the cost, and the high-effort model spent most of it debating whether to print the percent sign. Also, a low max output token limit can leave the answer empty, because the reasoning consumes it.

**En castellano:** el razonamiento es para depurar, no para el usuario: puede contener datos de las *tools* tal cual, ideas descartadas, y en los `gpt-oss` va en inglés.
</details>

<details>
<summary>"How do you plan capacity with rate limits?" (¿Cómo planificas la capacidad con los rate limits?)</summary>

**In English:** I look at tokens, not just requests. An agent makes several calls per question, and each call resends instructions, tool declarations and history, so a question can cost thousands of tokens. With a free tier of 8,000 tokens per minute and 200,000 per day, that's about one question per minute and a few dozen per day. The levers are keeping tool declarations and history short, using a stable prefix that the provider caches, since cached tokens don't count towards the limits on Groq, falling back to another model with its own quota, and per-user quotas so one user can't exhaust everybody's capacity. And for production, a paid tier.

**En castellano:** las cabeceras `x-ratelimit-*` de cada respuesta dicen lo que queda; el módulo 98 las convierte en métricas.
</details>

<details>
<summary>"Why use the OpenAI SDK to call a different provider?" (¿Por qué el SDK de OpenAI para otro proveedor?)</summary>

**In English:** The Chat Completions API has become a de facto standard: Groq, OpenRouter, Together, Mistral, Gemini's compatibility layer and local servers like Ollama or vLLM all speak it. With the OpenAI SDK and a base URL, one adapter covers all of them, and it's the SDK most developers already know. The trade-off is that provider-specific extras, like Groq's reasoning field, arrive untyped and I read them from the model's extra fields. For a provider with a different API, like Anthropic's Messages API, I'd write a separate adapter behind the same port.

**En castellano:** el *adapter* se llama `OpenAICompatibleLLM`, no `GroqLLM`: Groq es una configuración.
</details>

<details>
<summary>"Does temperature zero make the model deterministic?" (¿Con temperature 0 es determinista?)</summary>

**In English:** Not reliably. Batching on the provider's side, floating-point non-determinism and silent model updates can change tokens, and some providers don't even accept exactly zero; Groq converts it to a tiny positive value. Low temperature is right for extraction and tool calls, where you want the most likely output, but tests shouldn't depend on it: use a fake or a recorded response, and measure the model with evals across many runs.

**En castellano:** en Gastos se deja la del proveedor y la variabilidad se controla con el *prompt* y con *tools* que devuelven datos exactos.
</details>
