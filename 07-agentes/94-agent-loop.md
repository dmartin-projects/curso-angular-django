# 94 · El *agent loop*: *tool calling* escrito a mano, con sus guardas

> **Objetivo:** convertir el LLM del módulo 93 en un **agente**: un programa en el que el modelo **decide** qué datos necesita, **pide** que ejecutes funciones tuyas (*tools*) y **contesta** con los resultados. Se escribe a mano, sin *frameworks*, el ***agent loop*** completo: declarar las *tools* con un JSON Schema generado por pydantic, ejecutar las *tool calls* de cada turno, **devolver los errores al modelo** para que se corrija y las guardas que separan un agente de producción de uno de blog: un tope de vueltas (*max iterations*; en el código, `Limites.max_iteraciones`, 6 por defecto) con una última vuelta sin *tools*, un tiempo y un presupuesto de *tokens* por pregunta, cuota por *tool*, llamadas repetidas y resultados recortados. Detrás del *port*, la **reserva de modelos** (*model fallback*: si el principal no está disponible, contesta otro) con un ***circuit breaker*** por modelo (un `429` real de Groq lo abre lo que dice `retry-after` y contesta el de reserva). Con un `ContextoPregunta` que sale **siempre** de la sesión (el `Actor` limitado a LECTOR, el día de hoy en la zona del hogar), las dos primeras *tools* de Gastos sobre los *use cases* de consulta de finanzas y `manage.py preguntar` para hablar con tus datos desde la terminal.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 93. El código de referencia está en los *commits* `94` y `94 ejercicios` del repo `code_base/4.proyecto-final-ampliado/` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 19 (comandos), 27 (*circuit breaker*), 31 (tests), 36 (*permissions* por hogar), 77 (*dashboard*), 87-88 (*use cases* de consulta, *anti-corruption layer*, `Actor`), 90 (el techo de un `Actor`: `limitado_a`) y 93 (el *port* `ILLM`, el `LLMFake`, los *cassettes*).
>
> **Documentación oficial:** [Groq: *tool use*](https://console.groq.com/docs/tool-use) · [OpenAI: *function calling*](https://platform.openai.com/docs/guides/function-calling) · [Anthropic: *Building effective agents*](https://www.anthropic.com/engineering/building-effective-agents) · [ReAct (Yao et al., 2022)](https://arxiv.org/abs/2210.03629) · [pydantic: JSON Schema](https://docs.pydantic.dev/latest/concepts/json_schema/) · [pydantic: *validators*](https://docs.pydantic.dev/latest/concepts/validators/) · [`concurrent.futures`](https://docs.python.org/3/library/concurrent.futures.html)
>
> **Versiones (comprobadas el 29 de octubre de 2026):** las del módulo 93 (openai 3.41.0, pydantic 2.14.1, vcrpy 9.2.0). Modelos: `openai/gpt-oss-120b` con `openai/gpt-oss-20b` de reserva; `qwen/qwen3.8-27b` en el ejercicio 2.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 explica **cómo** funciona el *tool calling*; aquí verás **por qué el bucle necesita guardas** y por qué los errores se devuelven en vez de lanzarse.

### El problema, con un ejemplo que ya conoces

Quieres preguntar "¿En qué categoría gastamos más en septiembre que en agosto?". El LLM del módulo 93 no puede contestar: **no tiene tus datos**. Hay dos formas de dárselos:

- **Meterlo todo en el *prompt***: los movimientos del hogar, cada vez. Son miles de *tokens* por pregunta (con 8.000 por minuto en la capa gratuita, ni caben), el modelo suma mal y, si el hogar crece, deja de caber del todo.
- **Que el modelo pida lo que necesita**: le dices qué funciones existen ("`gasto_por_categoria(mes)`: el gasto de un mes por categoría") y él contesta "ejecuta `gasto_por_categoria("2026-09")`". Tu código la ejecuta, le devuelve el resultado y él decide si necesita más o redacta la respuesta. Eso es el ***tool calling***, y repetirlo hasta que el modelo termina es el ***agent loop***.

Y en cuanto lo escribes aparecen los problemas de verdad:

1. **El modelo se equivoca al llamar**: pide una *tool* que no existe, manda `"septiembre"` donde iba `"2026-09"`, o un argumento que la *tool* no tiene. Si eso lanza una excepción, la pregunta muere.
2. **El modelo da vueltas**: llama a la misma *tool* con los mismos argumentos una y otra vez, o no termina nunca. Cada vuelta se paga y gasta cuota.
3. **Un resultado enorme** llena la *context window* y la factura (en esta vuelta y en todas las siguientes).
4. **El proveedor falla a mitad** de una pregunta: un `429` por la cuota de *tokens* por minuto, un `503`.
5. **¿De quién son los datos?** El modelo escribe los argumentos; si escribe "el hogar 2", ¿se lo das?

Las piezas de este módulo: los errores se devuelven **como resultado** (1), las guardas `Limites` y `Tool.max_llamadas` (2 y 3), `LLMConReserva` con su *circuit breaker* (4) y el `ContextoPregunta`, que sale de la sesión (5).

### La idea en una imagen: el bucle y sus guardas

![El agent loop: historial, llm.generar, ¿tool calls?, comprobar y ejecutar la tool, el resultado vuelve al historial; debajo, las ocho guardas](img/94-bucle.svg)

- **El modelo no ejecuta nada.** Solo devuelve "quiero que ejecutes esto". La *tool* es **tu código**, con tus permisos y tus límites.
- **Cada vuelta es una llamada al LLM** con el historial completo, que ya incluye los resultados anteriores. El bucle acaba cuando el modelo contesta **sin** *tool calls*.
- **Las guardas** cortan lo que se tuerce: un máximo de vueltas (la última, sin *tools*: el modelo tiene que contestar con lo que tiene), un tiempo y un presupuesto de *tokens* por pregunta, un tope de lo que escribe el modelo en cada vuelta, una cuota por *tool* y nada de repetir la misma llamada.
- **Un error es un resultado más**, con un mensaje que dice qué hacer. El modelo lo lee y se corrige.

Es un **jefe de cocina con un pinche**: el jefe (el modelo) no toca los fogones; pide "pásame el caldo de ayer" y el pinche (tu código) lo trae, o le dice "de ayer no hay; ¿te vale el de hoy?". El jefe decide el siguiente paso. Y el restaurante pone reglas: si a la sexta petición el plato no sale, se sirve lo que haya; y el pinche solo abre **la nevera de esa casa**, la diga quien la diga.

### Una pregunta real, vuelta a vuelta

![Secuencia real: preguntar llama al Agente; tres vueltas con Groq, dos tool calls que llaman a ObtenerDashboardUseCase de finanzas como LECTOR, y la respuesta final](img/94-secuencia.svg)

| | Una llamada (módulos 74 y 93) | Un agente (este módulo) |
|---|---|---|
| Quién decide qué datos hacen falta | Tu código, antes de llamar | **El modelo**, en cada vuelta |
| Llamadas al LLM | Una | Las que hagan falta (con un máximo) |
| Qué devuelve el LLM | El resultado final | *Tool calls* o el texto final |
| Errores de los datos | Excepción → *retry* | Resultado de error → el modelo se corrige |
| Lo difícil | Validar la salida | Los límites, los permisos y que no dé vueltas |

### ¿Agente o *workflow*? Los cinco patrones

No todo lo que lleva un LLM tiene que ser un agente. Anthropic lo separa en *Building effective agents* (enlazado arriba), y la distinción sale en casi cualquier entrevista:

- **Un *workflow*** encadena LLMs y código **por caminos que escribes tú**. Los pasos se conocen de antemano y el grafo es tuyo.
- **Un agente** deja que **el modelo decida** los pasos: qué *tool* llama, cuántas veces y cuándo ha terminado. El grafo lo dibuja el modelo en cada pregunta.

Entre los dos hay cinco patrones de *workflow* que se combinan, y Gastos usa casi todos:

| Patrón | Qué es | En Gastos |
|---|---|---|
| ***Prompt chaining*** | La salida de una llamada es la entrada de la siguiente, con comprobaciones en código entre medias | Los tickets (74): OCR, IA, validación. La respuesta del chat y, en una llamada más, su versión en JSON (96) |
| ***Routing*** | Algo decide qué modelo o qué camino toca, según la entrada | El título y el resumen, al modelo pequeño (97, 99) |
| ***Parallelization*** | Varias llamadas a la vez: trozos distintos (*sectioning*) o la misma varias veces y se vota (*voting*) | Varias *tool calls* pedidas en una sola vuelta (ejercicio 2, que explica por qué aquí se ejecutan en serie); la misma pregunta varias veces, para medir con qué frecuencia acierta (*pass@k*, módulo 103) |
| ***Orchestrator-workers*** | Un LLM reparte encargos a otros y junta sus resultados | El análisis del mes: un orquestador y tres especialistas (105) |
| ***Evaluator-optimizer*** | Un LLM propone, otro critica, y se repite hasta aprobar | El juez del 103 evalúa, pero no se cierra en bucle: en producción doblaría el coste de cada pregunta |

La reserva de modelos (*fallback*) no es *routing*: no elige por la entrada, reacciona a un fallo del proveedor (§9).

¿Cuándo cada cosa? Si sabes los pasos, **un *workflow***: es más barato, tarda siempre lo mismo y se puede auditar (un auditor lee el grafo; no tiene que deducirlo de mil trayectorias). Un ticket siempre es OCR, extracción y validación: no hay nada que decidir. Si el siguiente paso depende de lo que devolvió el anterior, **un agente**. "¿En qué categoría gastamos más en septiembre que en agosto?" puede necesitar una *tool* o tres, según lo que salga. El chat de Gastos es un agente; casi todo lo demás que hace la IA en Gastos son *workflows*. La regla de Anthropic: empieza por lo más simple que funcione, y añade autonomía solo cuando la necesites.

### Pruébalo: el bucle en 30 líneas

Sin red ni Django: un "modelo" con reglas fijas que pide dos *tools*, una por turno (como los `gpt-oss`), y luego contesta.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/94-bucle/` (la crea el primer comando), fuera de Gastos. Crea ahí `bucle.py` con el código de abajo. Solo Python, sin dependencias.

```bash
mkdir -p ~/cursos/labs/94-bucle && cd ~/cursos/labs/94-bucle
# crea bucle.py con el código de abajo
python3 bucle.py
```

```python
# bucle.py — el agent loop en 30 líneas, con un "modelo" de mentira que decide qué tool pedir
GASTOS = {"2026-08": 671.35, "2026-09": 776.59}


def resumen_mes(mes):  # la tool: código NUESTRO que el modelo solo puede PEDIR
    return {"mes": mes, "gastos": GASTOS.get(mes)}


def modelo(historial):  # un LLM de verdad decide esto leyendo el historial; aquí, reglas fijas
    resultados = [m["contenido"] for m in historial if m["rol"] == "tool"]
    pendientes = [mes for mes in ("2026-08", "2026-09") if mes not in [r["mes"] for r in resultados]]
    if pendientes:  # aún le faltan datos: pide una tool (como los gpt-oss: una por turno)
        return {"llamada": ("resumen_mes", pendientes[0])}
    a, b = (r["gastos"] for r in resultados)
    return {"texto": f"Agosto {a} €, septiembre {b} €: {b - a:+.2f} €."}


MAX_ITERACIONES = 5
historial = [{"rol": "usuario", "texto": "¿Gastamos más en septiembre que en agosto?"}]
for vuelta in range(1, MAX_ITERACIONES + 1):
    respuesta = modelo(historial)
    if "texto" in respuesta:  # sin tool calls: ha terminado
        print(f"vuelta {vuelta}: respuesta final → {respuesta['texto']}")
        break
    nombre, argumento = respuesta["llamada"]
    resultado = {"resumen_mes": resumen_mes}[nombre](argumento)
    print(f"vuelta {vuelta}: el modelo pide {nombre}({argumento!r}) → {resultado}")
    historial += [{"rol": "modelo", "llamada": respuesta["llamada"]}, {"rol": "tool", "contenido": resultado}]
else:
    print("límite de vueltas: el modelo no ha terminado")
```

```text
vuelta 1: el modelo pide resumen_mes('2026-08') → {'mes': '2026-08', 'gastos': 671.35}
vuelta 2: el modelo pide resumen_mes('2026-09') → {'mes': '2026-09', 'gastos': 776.59}
vuelta 3: respuesta final → Agosto 671.35 €, septiembre 776.59 €: +105.24 €.
```

Lo que tienes que ver:

- **Tres vueltas, dos *tools***: en cada una el modelo pide un mes; en la tercera ya tiene los datos y contesta. Las *tools* no son vueltas: son tu código, rápido y gratis. Las vueltas son llamadas al modelo: lentas, de pago y con cuota.
- **El modelo nunca toca `GASTOS`**: solo ve lo que la *tool* devuelve. Ahí está todo el control: qué datos, de quién y cuántos.
- Rompe algo: cambia la línea de `pendientes` por `pendientes = ["2026-09"]` (un modelo que nunca se da por satisfecho). Sin `MAX_ITERACIONES` el bucle no acabaría nunca; con él:

```text
vuelta 5: el modelo pide resumen_mes('2026-09') → {'mes': '2026-09', 'gastos': 776.59}
límite de vueltas: el modelo no ha terminado
```

Y fíjate en la llamada repetida: pide `resumen_mes('2026-09')` cinco veces. Con la guarda de llamadas repetidas (§6) solo se ejecutaría la primera.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `Tool` con un modelo de pydantic | El JSON Schema que ve el modelo y la validación de lo que manda, en una sola definición | Dos definiciones que se desincronizan, o argumentos sin validar |
| `ToolException` | Errores escritos para el modelo ("usa AAAA-MM, por ejemplo 2026-09") | Un *traceback* que el modelo no entiende, o la pregunta entera rota |
| `except Exception` en el bucle | Un *bug* de una *tool* no tumba la pregunta (y su detalle no sale del servidor) | Un `ZeroDivisionError` llega al usuario como un 500 |
| *Max iterations* (`max_iteraciones`) | Un tope de vueltas; la última, sin *tools* | Bucles infinitos que se pagan |
| No ejecutar *tool calls* en la última vuelta | El historial no queda con llamadas sin resultado | El siguiente turno de la conversación es un `400` del proveedor |
| Tiempo por pregunta | Una pregunta no se queda minutos dando vueltas | El usuario espera sin fin; el *worker* también |
| Presupuesto de *tokens* por pregunta (`max_tokens_por_pregunta`) | Una pregunta que se alarga no se come la cuota del minuto | Con 8.000 *tokens* por minuto, una sola pregunta deja sin respuesta a las demás |
| Cuota por *tool* (`max_llamadas`) | Un modelo que pide 40 meses para "el último año" | Coste, latencia y cuota de *tokens* disparados |
| Llamadas repetidas | La misma *tool* con los mismos argumentos | El modelo da vueltas pidiendo lo que ya tiene |
| Resultados recortados | Un resultado de 50.000 caracteres | *Context window* llena y factura, en cada vuelta siguiente |
| `ContextoPregunta` (de la sesión) | El hogar y el usuario no los escribe el modelo | El modelo lee el hogar de otro con un `hogar_id` (*confused deputy*: tu código actúa con más autoridad que quien le pide la acción) |
| `Actor` limitado a LECTOR | El agente solo lee, aunque preguntes como administrador | Un *bug* en una *tool* llama a un comando con tus permisos |
| `LLMConReserva` + *circuit breaker* | Un `429` o un `503` del principal no deja al usuario sin respuesta | El asistente cae cada vez que se agota un minuto de cuota |
| El observador (`IObservadorAgente`) | Ver cada paso (terminal; en el módulo 97, *streaming*) | Un agente que es una caja negra |
| Una línea de *log* por pregunta | Saber qué *tools* se usan, cuántas vueltas y cuántos *tokens*, sin guardar la pregunta | Sin datos para ajustar los límites, o datos del hogar en los *logs* |

### Dónde encaja en Gastos

- **Antes**: el módulo 93 (el *port* `ILLM`, `OpenAICompatibleLLM`, `LLMFake`, los *cassettes*). El bucle solo conoce el *port*: con el `LLMFake`, sus tests no tocan ni la red ni la base de datos.
- **Ahora**: `asistente/application/agent/` (el bucle, sus límites, el contexto), `application/tools/` (qué es una *tool* y las dos primeras), dos *ports* nuevos con su *anti-corruption layer* (`infrastructure/finanzas/`, `infrastructure/hogares/`), `LLMConReserva` en `infrastructure/llm/`, un método nuevo en el *circuit breaker* de `core` (`abrir()`) y `manage.py preguntar`.
- **Después**: el catálogo completo de *tools* y las que salen a Internet (95), el *prompt* en serio (96), el bucle detrás de una API con *streaming* y un chat en Angular (97), métricas y coste por hogar (98).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "Does the LLM execute the functions?"</summary>

No. El modelo devuelve una *tool call* (nombre y argumentos en JSON) y **tu código** decide si la ejecuta, con qué permisos y con qué límites. Luego le mandas el resultado en la siguiente llamada. Por eso las *tools* son el sitio de la autorización, la validación y los límites: el modelo solo propone.
</details>

<details>
<summary>2. Una <i>tool</i> lanza una excepción. ¿Qué debe ver el modelo?</summary>

Un resultado de error, no un *crash*. Si es un error previsto (`ToolException`: "El mes 2026-12 todavía no ha empezado. Pide un mes hasta 2026-10"), el mensaje tal cual, escrito para que se corrija; si es una regla de la app (`DominioException`), su mensaje público. Si es un *bug*, un mensaje genérico ("Error interno; no la reintentes") y el *traceback* al *log*: los detalles internos no se le dan al modelo (ni, a través de él, al usuario).
</details>

<details>
<summary>3. Has llegado a <code>MAX_ITERATIONS</code>. ¿Por qué no basta con cortar el bucle?</summary>

Porque el usuario se queda sin respuesta y el historial puede quedar con *tool calls* sin resultado, que el proveedor rechazará en el siguiente turno de la conversación. La última vuelta se hace **sin *tools*** (`tool_choice: "none"`: el modelo las ve, pero no puede llamarlas) para que conteste con lo que ya tiene; y si aun así pide alguna, no se ejecuta y se guarda un texto de "no he podido terminar".
</details>

<details>
<summary>4. El modelo pide <code>resumen_mes(hogar_id=2)</code> y el usuario solo es miembro del hogar 1. ¿Qué hace la <i>tool</i>?</summary>

Nada que el modelo pueda forzar: **las *tools* de Gastos no tienen argumento `hogar_id`**. El hogar sale del `ContextoPregunta`, que construye el *adapter* de entrada con la sesión (y comprueba la membresía). Un `hogar_id` que el modelo se invente es un argumento que no existe (`extra="forbid"`): un error que lee y nada más. Lo que el modelo no puede escribir, no lo puede falsificar, ni por error ni convencido por un texto malicioso (módulo 102).
</details>

<details>
<summary>5. Pregunta de entrevista: "When would you not use an agent?"</summary>

Cuando los pasos se conocen de antemano. Un *workflow* (llamadas encadenadas con comprobaciones en código, un *router*, un orquestador con un número fijo de encargos) es más barato, más rápido, más predecible y más fácil de auditar y de probar. En Gastos, leer un ticket es un *workflow* (OCR, extracción, validación). El chat es un agente porque los datos que hacen falta dependen de la pregunta y de lo que devuelve cada *tool*. Se añade autonomía solo cuando el problema la pide.
</details>

> **Ahora sí, el detalle.** El protocolo del *tool calling* (§1), el diseño (§2), el dominio y los *ports* nuevos, con las excepciones que el *adapter* aprende (§3), el contexto (§4), qué es una *tool* (§5), el bucle (§6), las dos primeras *tools* (§7), el *anti-corruption layer* hacia finanzas y hogares (§8), la reserva y el *circuit breaker* (§9), el *composition root* (§10), `manage.py preguntar` con salidas reales (§11), los tests (§12), import-linter (§13), una revisión crítica de las guardas (§14) y lo que se comprobó (§15). Si te pierdes, vuelve a las dos imágenes y a la tabla de los cinco patrones.

---

## 1. El protocolo del *tool calling*

Lo mismo en todos los proveedores (Groq y OpenAI, Gemini, Claude), con distintos nombres:

1. **Declaras las *tools*** en la petición: nombre, descripción y un JSON Schema de los argumentos. No mandas código: el modelo solo sabe lo que dice la declaración.
2. **El modelo contesta con *tool calls***: `{"id": "fc_…", "function": {"name": "gasto_por_categoria", "arguments": "{\"mes\":\"2026-09\"}"}}`, con `finish_reason: "tool_calls"`. Algunos modelos piden **varias en el mismo turno** (*parallel tool calls*); los `gpt-oss`, una (ejercicio 2).
3. **Ejecutas** y mandas en la siguiente petición el historial con su turno (tal cual) y **un mensaje `tool` por llamada**, con el `tool_call_id` de su llamada.
4. **Repites** hasta que conteste con texto.

Así viaja la declaración de una *tool* de Gastos (de un *cassette* de este módulo):

```json
{
  "type": "function",
  "function": {
    "name": "resumen_mes",
    "description": "Totales de un mes del hogar: gastos, ingresos, balance, número de movimientos y variación del gasto frente al mes anterior. Para '¿cuánto gastamos en septiembre?' o '¿cómo vamos este mes?'. El desglose por categoría está en gasto_por_categoria.",
    "parameters": {
      "additionalProperties": false,
      "properties": {
        "mes": {"description": "AAAA-MM, por ejemplo 2026-09. Si no lo envías: el mes en curso del hogar.", "type": "string"}
      },
      "type": "object"
    }
  }
}
```

La respuesta de Groq cuando el modelo pide una *tool* (recortada):

```json
{
  "message": {
    "role": "assistant",
    "reasoning": "… We need data via tools: gasto_por_categoria for each month. Then compare. … First, call gasto_por_categoria for September.",
    "tool_calls": [
      {"id": "fc_0d97dd41-1b6a-4de0-a331-557865bd9841", "type": "function",
       "function": {"name": "gasto_por_categoria", "arguments": "{\"mes\":\"2026-09\"}"}}
    ]
  },
  "finish_reason": "tool_calls"
}
```

Y lo que se añade a los `messages` de la siguiente petición: el turno del modelo tal cual (sin el razonamiento) y el resultado, con el mismo id:

```json
[
  {"role": "assistant", "content": null,
   "tool_calls": [{"id": "fc_0d97dd41-1b6a-4de0-a331-557865bd9841", "type": "function",
                   "function": {"name": "gasto_por_categoria", "arguments": "{\"mes\":\"2026-09\"}"}}]},
  {"role": "tool", "tool_call_id": "fc_0d97dd41-1b6a-4de0-a331-557865bd9841",
   "content": "{\"mes\":\"2026-09\",\"gastos\":\"776.59\",\"categorias\":[{\"categoria\":\"Supermercado\",\"total\":\"461.35\",\"porcentaje\":59.4},…]}"}
]
```

- **`arguments` es un texto con JSON**, no un objeto: el modelo lo escribe *token* a *token* y puede escribirlo mal. Se parsea y se valida como el *body* de una *request*.
- **El razonamiento planifica**: "llamar para septiembre, luego para agosto, y comparar". Es el *pattern* **ReAct** (*Reason + Act*): pensar, actuar con una *tool*, observar el resultado, y repetir. Los modelos de razonamiento lo hacen dentro de su `reasoning`; el bucle solo ejecuta.

**¿Por qué no un *framework*?** LangChain, LangGraph, el Agents SDK de OpenAI o Pydantic AI hacen este bucle por ti. Lo que no hacen por ti es decidir **tus** límites, **tus** permisos y qué ve el modelo cuando algo falla; y cuando falla en producción, depurar un bucle tuyo de 150 líneas es mucho más fácil que uno ajeno de miles. Un *framework* tiene sentido cuando el problema es otro (grafos de agentes con estado persistente y reanudable, por ejemplo); el bucle de un agente con *tools*, no. Y en una entrevista te preguntarán cómo funciona por dentro.

---

## 2. El diseño

Lo nuevo en la app, al terminar este módulo (cambian además `infrastructure/container.py` y `infrastructure/llm/openai_compatible_llm.py`, y en `core`, el *circuit breaker*):

```text
asistente/
├── application/
│   ├── agent/
│   │   ├── agente.py
│   │   ├── contexto_pregunta.py
│   │   ├── instrucciones.py
│   │   ├── limites.py
│   │   ├── observador_mudo.py
│   │   └── resultado_agente.py
│   ├── ports/
│   │   ├── i_consultas_de_finanzas.py
│   │   ├── i_membresias.py
│   │   └── i_observador_agente.py
│   └── tools/
│       ├── esquema_json.py
│       ├── formato.py
│       ├── gasto_por_categoria_tool.py
│       ├── mes_del_contexto.py
│       ├── resumen_mes_tool.py
│       ├── sin_argumentos.py
│       └── tool.py
├── domain/
│   ├── enums/
│   │   └── motivo_parada.py
│   ├── exceptions/
│   │   ├── respuesta_mal_formada_exception.py
│   │   ├── tool_exception.py
│   │   └── tool_no_permitida_exception.py
│   └── read_models/
│       ├── gasto_de_categoria.py
│       ├── hogar_del_usuario.py
│       └── resumen_del_mes.py
├── infrastructure/
│   ├── finanzas/
│   │   └── consultas_en_finanzas.py
│   ├── hogares/
│   │   └── membresias_en_hogares.py
│   └── llm/
│       └── llm_con_reserva.py
├── management/
│   └── commands/
│       └── preguntar.py
└── tests/
    ├── application/
    │   ├── conftest.py       la fixture `mundo`
    │   ├── agent/            test_agente.py, test_contexto_pregunta.py
    │   └── tools/            test_tool.py, test_resumen_mes_tool.py, test_gasto_por_categoria_tool.py
    ├── fakes/
    │   ├── consultas_de_finanzas_fake.py
    │   ├── membresias_fake.py
    │   └── mundo.py
    ├── infrastructure/       finanzas/, hogares/ y llm/ (test_llm_con_reserva.py, test_reserva_groq.py)
    └── management/commands/  test_preguntar.py, con sus cassettes
```

- **El bucle y las *tools* en `application/`**: no conocen Django ni el SDK; solo *ports* (`ILLM`, `IConsultasDeFinanzas`, `IMembresias`, `IObservadorAgente`) y tipos del dominio. Se prueban con *fakes* en milisegundos.
- **Una *tool* es una clase** (un archivo por clase, como todo): sus dependencias (*ports*) llegan por el constructor, como en un *use case*, y las monta `container.py`.
- **Las *tools* nunca tocan el ORM**: piden los datos a un *port* del asistente, y su *adapter* (`infrastructure/finanzas/`) llama a los ***use cases* de consulta** de finanzas con el `Actor` de quien pregunta. Los permisos por hogar y los *scopes* que ya existen se aplican solos.
- **El agente solo lee**: el `Actor` se limita a LECTOR aunque preguntes como administrador (*least privilege*). Proponer cambios llega en el módulo 97, con confirmación del usuario (*human in the loop*).
- **Sin `hogar_id` en ninguna *tool***: el hogar es el de la pregunta, y lo pone el *adapter* de entrada con la sesión.
- **La reserva de modelos va detrás del *port***: el bucle recibe un `ILLM` y no sabe que hay dos.

---

## 3. El dominio y los *ports* nuevos

```python
# asistente/domain/enums/motivo_parada.py — por qué ha terminado el agente una pregunta (módulo 94)
from enum import StrEnum


class MotivoParada(StrEnum):
    FIN = "fin"  # el modelo ha contestado
    LIMITE_ITERACIONES = "limite_iteraciones"  # MAX_ITERATIONS: ni en la última vuelta (sin tools) ha contestado
    RESPUESTA_CORTADA = "respuesta_cortada"  # el texto llega a medias (max_tokens)
    BLOQUEADA = "bloqueada"  # los filtros del proveedor
```

```python
# asistente/domain/exceptions/tool_exception.py — un error que el MODELO tiene que leer (módulo 94)
class ToolException(Exception):
    """Lo lanza una tool cuando algo no se puede hacer así. No llega al usuario como un error: el agent loop lo
    devuelve al modelo como resultado de la tool, y el modelo se corrige. Por eso el mensaje dice QUÉ HACER, no solo
    qué falló: "El mes 2026-13 no existe: usa AAAA-MM", no "ValueError"."""
```

Lo que el asistente lee de otras apps, en sus palabras (*read models*):

```python
# asistente/domain/read_models/hogar_del_usuario.py — el hogar sobre el que se pregunta, visto por quien pregunta (módulo 94)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HogarDelUsuario:
    id: int
    nombre: str
    moneda: str
    zona_horaria: str  # "hoy" y "este mes" son los del hogar, no los del servidor
    rol: str  # el rol de quien pregunta en el hogar
```

```python
# asistente/domain/read_models/gasto_de_categoria.py (módulo 94)
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class GastoDeCategoria:
    categoria: str  # la categoría principal (las subcategorías suman en ella), o "Sin categoría"
    total: Decimal
    porcentaje: Decimal  # del gasto del mes
```

```python
# asistente/domain/read_models/resumen_del_mes.py — lo que el asistente lee del dashboard de un mes (módulo 94)
#
# Un read model del asistente, en sus palabras: el adapter hacia finanzas (infrastructure/finanzas/) traduce el
# DashboardOutputDTO de finanzas a esto. Si mañana finanzas cambia su DTO, cambia el adapter; las tools, no.
from dataclasses import dataclass
from decimal import Decimal

from asistente.domain.read_models.gasto_de_categoria import GastoDeCategoria
from core.domain.vo.mes import Mes


@dataclass(frozen=True, slots=True)
class ResumenDelMes:
    mes: Mes
    gastos: Decimal  # en positivo
    ingresos: Decimal
    balance: Decimal
    num_movimientos: int
    gastos_mes_anterior: Decimal
    variacion: Decimal | None  # % frente al mes anterior; None si el anterior no tuvo gastos
    por_categoria: tuple[GastoDeCategoria, ...]
    pendientes_revision: int
```

Y los *ports*:

```python
# asistente/application/ports/i_membresias.py — de qué hogares es miembro quien pregunta (módulo 94)
from abc import ABC, abstractmethod

from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario


class IMembresias(ABC):
    """hogares, vista desde el asistente (anti-corruption layer: infrastructure/hogares/)."""

    @abstractmethod
    def hogar_de(self, usuario_id: int, hogar_id: int) -> HogarDelUsuario | None:
        """El hogar con el rol de esa persona, o None si no es miembro (para ella no existe)."""
```

```python
# asistente/application/ports/i_consultas_de_finanzas.py — lo que el asistente lee de finanzas (módulos 94 y 95)
from abc import ABC, abstractmethod

from asistente.domain.read_models.resumen_del_mes import ResumenDelMes
from core.domain.vo.actor import Actor
from core.domain.vo.mes import Mes


class IConsultasDeFinanzas(ABC):
    """finanzas, vista desde el asistente. Cada método va con el Actor de quien pregunta: el adapter llama a los use
    cases de CONSULTA de finanzas con él, y los permisos por hogar se aplican solos (las tools nunca tocan el ORM)."""

    @abstractmethod
    def resumen_del_mes(self, actor: Actor, hogar_id: int, mes: Mes) -> ResumenDelMes: ...
```

```python
# asistente/application/ports/i_observador_agente.py — quien quiere ver cada paso del agente (módulo 94)
from abc import ABC, abstractmethod

from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.resultado_tool import ResultadoTool


class IObservadorAgente(ABC):
    """El comando `preguntar` imprime cada paso; el chat (módulo 97) los manda al navegador por streaming; las
    métricas (módulo 98) los cuentan. El bucle no sabe quién escucha."""

    @abstractmethod
    def respuesta(self, respuesta: RespuestaLLM) -> None:
        """Un turno del modelo."""

    @abstractmethod
    def llamada(self, llamada: LlamadaTool) -> None:
        """Se va a ejecutar una tool."""

    @abstractmethod
    def resultado(self, resultado: ResultadoTool, duracion_ms: int) -> None:
        """Lo que la tool devuelve al modelo (o el error), y lo que ha tardado."""
```

- **`ResumenDelMes` no es el `DashboardOutputDTO` de finanzas**: es lo que el asistente necesita, con sus nombres. Si mañana finanzas cambia su DTO, cambia el *adapter*; las *tools*, no. Es el mismo *anti-corruption layer* que tickets e importaciones tienen hacia finanzas (módulo 88).
- **`IConsultasDeFinanzas` recibe el `Actor`** en cada método: la autorización no es del asistente, es de finanzas, y el *adapter* se la pasa.
- **El observador es un *port* de salida**: el bucle avisa de cada paso a quien escuche (la terminal ahora; el navegador por *streaming* en el 97; las métricas en el 98), sin saber quién es.

### 3.1 El *adapter* del 93 aprende los tres casos del `tool_use_failed`

Groq devuelve el mismo `400 tool_use_failed` en tres situaciones que el bucle (§6) y la reserva (§9) tienen que tratar distinto. Dos de ellas son excepciones nuevas del dominio, cada una con su sitio en la jerarquía:

```python
# asistente/domain/exceptions/tool_no_permitida_exception.py — el modelo pide una tool en la última vuelta (módulo 94)
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException


class ToolNoPermitidaException(PeticionLLMException):
    """La petición no dejaba llamar a tools (la última vuelta del agente: tool_choice "none") y el modelo lo ha
    intentado. Groq lo devuelve como un 400 tool_use_failed. No es que el proveedor esté caído ni culpa del modelo de
    reserva: es lo mismo que "pidió tools aunque no podía", y el agente lo trata igual (SIN_TERMINAR)."""
```

```python
# asistente/domain/exceptions/respuesta_mal_formada_exception.py — el modelo no escribe algo válido (módulo 94)
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException


class RespuestaMalFormadaException(LLMNoDisponibleException):
    """El modelo ha escrito, reintento incluido, una tool call o un JSON que el proveedor no acepta (el 400
    tool_use_failed de Groq). Para quien pregunta, el modelo "no está disponible" (por eso hereda de ahí), y otro
    modelo puede hacerlo bien. Pero el proveedor no está caído: no cuenta para su circuit breaker (LLMConReserva), que
    comparten todos los hogares, y tres preguntas así no lo dejan fuera para todo el mundo."""
```

`ToolNoPermitidaException` hereda de `PeticionLLMException`: si algún día llega a `LLMConReserva` fuera del agente, no pasa a la reserva ni abre nada. `RespuestaMalFormadaException` hereda de `LLMNoDisponibleException`: quien no la distinga (un comando, el título de la conversación) la trata como "no disponible", que es lo que es para quien pregunta.

El *adapter* del 93 las distingue, y la de la última vuelta no la reintenta:

```diff
diff --git a/backend/asistente/infrastructure/llm/openai_compatible_llm.py b/backend/asistente/infrastructure/llm/openai_compatible_llm.py
--- a/backend/asistente/infrastructure/llm/openai_compatible_llm.py
+++ b/backend/asistente/infrastructure/llm/openai_compatible_llm.py
@@ -24,4 +24,6 @@ from asistente.domain.enums.rol_mensaje import RolMensaje
 from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
 from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
+from asistente.domain.exceptions.respuesta_mal_formada_exception import RespuestaMalFormadaException
+from asistente.domain.exceptions.tool_no_permitida_exception import ToolNoPermitidaException
 from asistente.domain.vo.llamada_tool import LlamadaTool
 from asistente.domain.vo.mensaje import Mensaje
@@ -67,5 +69,5 @@ class OpenAICompatibleLLM(ILLM):
                 # 0,5 s, 1 s, 2 s… más un azar (jitter): mil clientes que fallan a la vez no reintentan a la vez
                 wait=wait_exponential_jitter(multiplier=self._pausa, max=4, jitter=self._pausa),
-                retry=retry_if_exception(_reintentable),
+                retry=retry_if_exception(lambda e: _reintentable(e) and not _tool_no_permitida(e, peticion)),
                 before_sleep=lambda estado: logger.warning(
                     "LLM %s: %s; reintento", self._modelo, _describir(estado.outcome.exception())
@@ -78,7 +80,5 @@ class OpenAICompatibleLLM(ILLM):
             raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}", _retry_after(e.response)) from e
         except openai.APIStatusError as e:
-            if _reintentable(e):
-                raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}") from e
-            raise PeticionLLMException(f"{self._modelo}: {_describir(e)}") from e
+            raise _traducir(e, peticion, self._modelo) from e
         except openai.APIConnectionError as e:  # también APITimeoutError: sin respuesta del servidor
             raise LLMNoDisponibleException(f"{self._modelo}: {_describir(e)}") from e
@@ -88,4 +88,15 @@ class OpenAICompatibleLLM(ILLM):
 
 
+def _traducir(e: openai.APIStatusError, peticion: PeticionLLM, modelo: str) -> Exception:
+    """Un error HTTP del proveedor, en el idioma del dominio."""
+    if _tool_no_permitida(e, peticion):  # la última vuelta: lo mismo que pedir tools sin poder (el agente lo sabe)
+        return ToolNoPermitidaException(f"{modelo}: {_describir(e)}")
+    if _error(e).get("code") in CODIGOS_REINTENTABLES:  # reintentado y otra vez mal: culpa del texto, no del servicio
+        return RespuestaMalFormadaException(f"{modelo}: {_describir(e)}")
+    if _reintentable(e):
+        return LLMNoDisponibleException(f"{modelo}: {_describir(e)}")
+    return PeticionLLMException(f"{modelo}: {_describir(e)}")
+
+
 def _traducir_otro(e: openai.APIError, modelo: str) -> Exception:
     """Un APIError que no es de HTTP ni de red: una respuesta que el SDK no puede validar, o un APIError sin código
@@ -96,4 +107,15 @@ def _traducir_otro(e: openai.APIError, modelo: str) -> Exception:
 
 
+def _tool_no_permitida(e: BaseException, peticion: PeticionLLM) -> bool:
+    """Groq, con tool_choice "none": si el modelo intenta una tool igual, 400 tool_use_failed. Reintentarlo no sirve
+    de nada (el modelo quiere seguir buscando) y lo dejaría "no disponible" tras gastar dos llamadas."""
+    return (
+        isinstance(e, openai.APIStatusError)
+        and _error(e).get("code") == "tool_use_failed"
+        and bool(peticion.tools)
+        and not peticion.usar_tools
+    )
+
+
 def _reintentable(e: BaseException) -> bool:
     if isinstance(e, openai.APIConnectionError):
```

- **La última vuelta** (`tool_choice: "none"`, §6): si el modelo intenta una *tool* igual, Groq responde `400 tool_use_failed` "*attempted to call tool … but request.tool_choice is 'none'*". Reintentarlo no sirve (el modelo quiere seguir buscando: saldría igual), así que `_tool_no_permitida()` lo deja fuera de los reintentos y `_traducir()` lo convierte en `ToolNoPermitidaException`, que el bucle trata como "pidió *tools* sin poder". Si se reintentara y acabara como "no disponible", sumaría un fallo al *circuit breaker* y probaría la reserva (§9), que suele hacer lo mismo: la pregunta terminaría en "El asistente no está disponible".
- **Un `tool_use_failed` que se repite tras el reintento**: el modelo ha escrito dos veces una *tool call* que el proveedor no acepta (un *schema* que no acierta, como el `pattern` del §5). Es `RespuestaMalFormadaException`: para quien pregunta, "no disponible", y otro modelo puede hacerlo bien; pero el proveedor no está caído, y la reserva no lo cuenta para su *circuit breaker* (§9).
- **El resto, como en el 93**: lo transitorio es `LLMNoDisponibleException`; los demás `4xx`, `PeticionLLMException`.

Y sus tests: el `tool_use_failed` repetido ya es `RespuestaMalFormadaException`, y en la última vuelta no se reintenta:

```diff
diff --git a/backend/asistente/tests/infrastructure/llm/test_openai_compatible_llm.py b/backend/asistente/tests/infrastructure/llm/test_openai_compatible_llm.py
--- a/backend/asistente/tests/infrastructure/llm/test_openai_compatible_llm.py
+++ b/backend/asistente/tests/infrastructure/llm/test_openai_compatible_llm.py
@@ -14,4 +14,6 @@ from asistente.domain.enums.motivo_fin import MotivoFin
 from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
 from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
+from asistente.domain.exceptions.respuesta_mal_formada_exception import RespuestaMalFormadaException
+from asistente.domain.exceptions.tool_no_permitida_exception import ToolNoPermitidaException
 from asistente.domain.vo.declaracion_tool import DeclaracionTool
 from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
@@ -232,7 +234,18 @@ def test_una_tool_call_mal_formada_se_reintenta_aunque_sea_un_400():
     servidor = Servidor((400, error, {}), (400, error, {}))
 
-    with pytest.raises(LLMNoDisponibleException, match="400 tool_use_failed Failed to call a function"):
+    with pytest.raises(RespuestaMalFormadaException, match="400 tool_use_failed Failed to call a function"):
         adapter(servidor).generar(peticion(tools=(RESUMEN,)))
-    assert len(servidor.peticiones) == 2
+    assert len(servidor.peticiones) == 2  # y no cuenta para el circuit breaker (LLMConReserva)
+
+
+def test_en_la_ultima_vuelta_una_tool_call_no_se_reintenta():
+    """Con tool_choice "none" el modelo insiste en una tool y Groq responde 400 tool_use_failed: el agente lo trata
+    como "pidió tools sin poder". Reintentarlo gastaría otra llamada y acabaría en "no disponible"."""
+    error = {"error": {"message": "Tool choice is none, but model called a tool", "code": "tool_use_failed"}}
+    servidor = Servidor((400, error, {}), (400, error, {}))
+
+    with pytest.raises(ToolNoPermitidaException):
+        adapter(servidor).generar(peticion(tools=(RESUMEN,), usar_tools=False))
+    assert len(servidor.peticiones) == 1
 
 
```

---

## 4. El contexto: quién pregunta, sobre qué hogar y qué día es allí

```python
# asistente/application/agent/contexto_pregunta.py — quién pregunta, sobre qué hogar y qué día es allí (módulo 94)
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from asistente.application.ports.i_membresias import IMembresias
from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario
from core.application.ports.i_reloj import IReloj
from core.domain.enums.rol import Rol
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from core.domain.vo.actor import Actor


@dataclass(frozen=True, slots=True)
class ContextoPregunta:
    """Lo reciben TODAS las tools. Lo construye el adapter de entrada con la identidad de la SESIÓN, nunca con algo
    que diga el modelo: las tools no tienen un argumento hogar_id, así que el modelo no puede pedir otro hogar (ni
    equivocándose ni convencido por un texto malicioso, módulo 102)."""

    usuario_id: int
    hogar: HogarDelUsuario
    actor: Actor  # limitado a LECTOR: el agente solo lee (los cambios, con confirmación: módulo 97)
    hoy: date  # en la zona horaria del HOGAR: "este mes" es el suyo

    @classmethod
    def abrir(cls, *, usuario_id: int, hogar_id: int, membresias: IMembresias, reloj: IReloj) -> "ContextoPregunta":
        hogar = membresias.hogar_de(usuario_id, hogar_id)
        if hogar is None:  # el mismo error exista o no: no se revela qué hogares hay (como el 404 de la API)
            raise SinPermisoException("El hogar no existe o no eres miembro.")
        # Privilegios mínimos: aunque seas administrador, el agente pide los use cases como LECTOR. Si una tool tuviera
        # un fallo y llamara a un comando, el propio use case lo rechazaría.
        actor = Actor(usuario_id=usuario_id, rol=Rol(hogar.rol)).limitado_a(Rol.LECTOR)
        hoy = reloj.ahora().astimezone(ZoneInfo(hogar.zona_horaria)).date()
        return cls(usuario_id=usuario_id, hogar=hogar, actor=actor, hoy=hoy)
```

- **Lo reciben todas las *tools*** (§5), y lo construye el *adapter* de entrada (el comando, la API del 97) con la identidad **de la sesión**: el usuario autenticado y el hogar elegido en la interfaz. El modelo no participa.
- **Quien no es miembro, para el agente ese hogar no existe**: el mismo error exista o no, como el `404` de la API.
- **`limitado_a(Rol.LECTOR)`**, el mismo método que limita un *token* OAuth a sus *scopes* (módulo 90): si un día una *tool* llamara por error a un *use case* de comando, el propio *use case* lo rechazaría con `SinPermisoException`.
- **"Hoy" en la zona horaria del hogar**: a las 23:30 UTC del 31 de octubre, en Madrid ya es 1 de noviembre, y "este mes" es noviembre. `IReloj.ahora()` da el instante; `ZoneInfo(hogar.zona_horaria)`, el día de allí.

---

## 5. Qué es una *tool*, en código

Todas reciben el `ContextoPregunta` del §4: quién pregunta, sobre qué hogar y qué día es allí.

```python
# asistente/application/tools/sin_argumentos.py — la base de los argumentos de una tool (módulo 94)
from pydantic import BaseModel, ConfigDict


class SinArgumentos(BaseModel):
    """Lo que hereda cada modelo de argumentos. extra="forbid": un argumento que la tool no tiene (un hogar_id que
    el modelo se inventa) es un error que el modelo lee, no algo que se ignora en silencio."""

    model_config = ConfigDict(extra="forbid")
```

```python
# asistente/application/tools/esquema_json.py — el JSON Schema de unos argumentos, limpio para un LLM (módulo 94)
from typing import Any

from pydantic import BaseModel


def esquema_json(modelo: type[BaseModel]) -> dict[str, Any]:
    """El JSON Schema de pydantic, en la forma más simple que entienden todos los modelos:

    - sin los "title" (repiten el nombre del campo) ni la descripción de la clase: se pagan en cada llamada;
    - un opcional (`X | None = None`) como `X` fuera de `required`, no como anyOf [X, null] con default null. Es lo
      mismo para el validador, pero no para un modelo: con el anyOf, qwen3.8-27b mandó mes=null en 1 de 5 llamadas
      sueltas y en todas las de dos preguntas seguidas del agente; con el string, en ninguna. Si un modelo manda null
      igual, pydantic lo acepta: el opcional sigue siéndolo.
    """
    esquema = _limpiar(modelo.model_json_schema())
    esquema.pop("description", None)
    return esquema


def _limpiar(nodo: Any) -> Any:
    if isinstance(nodo, list):
        return [_limpiar(x) for x in nodo]
    if not isinstance(nodo, dict):
        return nodo
    nodo = {k: _limpiar(v) for k, v in nodo.items() if k != "title"}
    opciones = nodo.get("anyOf")
    if opciones and len(opciones) == 2 and {"type": "null"} in opciones:
        (tipo,) = [o for o in opciones if o != {"type": "null"}]
        nodo = {**{k: v for k, v in nodo.items() if k != "anyOf"}, **tipo}
        if "default" in nodo and nodo["default"] is None:
            del nodo["default"]
    return nodo
```

```python
# asistente/application/tools/tool.py — qué es una tool para el asistente (módulo 94)
from abc import ABC, abstractmethod
from typing import Any, ClassVar

from pydantic import ValidationError

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.tools.esquema_json import esquema_json
from asistente.application.tools.sin_argumentos import SinArgumentos
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.domain.vo.declaracion_tool import DeclaracionTool


class Tool(ABC):
    """Una función NUESTRA que el modelo puede pedir que ejecutemos. Tres partes, en una clase:

    - lo que el modelo VE: `nombre`, `descripcion` y el JSON Schema de `Argumentos` (una DeclaracionTool);
    - cómo se VALIDA lo que manda: el mismo modelo de pydantic (el modelo se equivoca, como cualquier cliente);
    - `ejecutar`: el trabajo, con el contexto de la pregunta (quién y en qué hogar) y los argumentos ya validados.

    Las dependencias (los ports) llegan por el constructor, como en un use case; las monta container.py.
    """

    nombre: ClassVar[str]
    descripcion: ClassVar[str]
    Argumentos: ClassVar[type[SinArgumentos]] = SinArgumentos
    max_llamadas: ClassVar[int] = 4  # por pregunta: más es casi siempre un modelo dando vueltas

    def declaracion(self) -> DeclaracionTool:
        return DeclaracionTool(self.nombre, self.descripcion, esquema_json(self.Argumentos))

    def validar(self, argumentos: str) -> SinArgumentos:
        """El JSON que escribió el modelo → los argumentos, o un ToolException que le dice qué corregir."""
        try:
            return self.Argumentos.model_validate_json(argumentos or "{}")
        except ValidationError as e:
            raise ToolException(f"Argumentos no válidos para {self.nombre}: {_explicar(e)}") from e

    @abstractmethod
    def ejecutar(self, contexto: ContextoPregunta, args: Any) -> dict:
        """Un dict pequeño, en JSON puro (textos, números, listas): lo que lee el modelo y se paga en cada vuelta."""


def _explicar(e: ValidationError) -> str:
    """Los errores de pydantic en una línea: "mes: Value error, «septiembre» no es un mes: usa AAAA-MM…; tipo: …"."""
    return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'argumentos'}: {x['msg']}" for x in e.errors())
```

```python
# asistente/application/tools/formato.py — cómo escriben las tools los números que lee el modelo (módulo 94)
from decimal import Decimal


def euros(valor: Decimal | int | None) -> str | None:
    """Importes como texto con dos decimales ("812.40"): ni floats (0.1 + 0.2) ni Decimals con 6 decimales."""
    return None if valor is None else f"{Decimal(valor):.2f}"


def pct(valor: Decimal | None) -> float | None:
    """Porcentajes con un decimal (63.6): un número, que el modelo compara y redondea mejor que un texto."""
    return None if valor is None else round(float(valor), 1)
```

```python
# asistente/application/tools/mes_del_contexto.py — el argumento "mes" de las tools, con su valor por defecto (módulo 94)
import re
from typing import Annotated

from pydantic import AfterValidator, Field

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.domain.exceptions.tool_exception import ToolException
from core.domain.vo.mes import Mes


def _formato_mes(texto: str | None) -> str | None:
    if texto is not None and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", texto):
        raise ValueError(f"«{texto}» no es un mes: usa AAAA-MM, por ejemplo 2026-09")
    return texto


# El mismo argumento, con la misma descripción, en todas las tools que miran un mes: el modelo aprende el patrón una vez.
# El formato va en la descripción (con un ejemplo) y lo comprueba NUESTRA validación, no un "pattern" en el schema:
# Groq valida las tool calls contra el schema en su servidor y, si no cumplen, devuelve un 400 sin la llamada; el
# modelo nunca ve el error y no puede corregirse. El nuestro, sí lo ve (el agent loop se lo devuelve como resultado).
MesOpcional = Annotated[
    str | None,
    AfterValidator(_formato_mes),
    Field(description="AAAA-MM, por ejemplo 2026-09. Si no lo envías: el mes en curso del hogar."),
]


def mes_pedido(contexto: ContextoPregunta, texto: str | None) -> Mes:
    """Sin mes, el del hogar (su zona horaria). Un mes futuro no tiene datos: se dice, con qué hacer."""
    actual = Mes.de(contexto.hoy)
    mes = Mes.desde_texto(texto) if texto else actual
    if mes > actual:
        raise ToolException(f"El mes {mes} todavía no ha empezado (hoy es {contexto.hoy}). Pide un mes hasta {actual}.")
    return mes
```

- **pydantic hace dos trabajos con una sola definición**: genera el JSON Schema que ve el modelo (`model_json_schema()`) y valida lo que manda (`model_validate_json()`). Con dos definiciones (un *schema* escrito a mano y una validación aparte) acabarían diciendo cosas distintas.
- **`extra="forbid"`**: un argumento que no existe (un `hogar_id` inventado) es un error que el modelo lee, no algo que se ignora en silencio. Y en el *schema* sale como `additionalProperties: false`.
- **Los errores de validación en una línea**: `Argumentos no válidos para resumen_mes: mes: Value error, «septiembre» no es un mes: usa AAAA-MM, por ejemplo 2026-09`. El modelo lo lee y lo arregla.
- **Los números, como los lee mejor un modelo**: importes como texto con dos decimales (`"812.40"`; ni `0.1 + 0.2` ni seis decimales), porcentajes como número con uno.
- **Valores por defecto que el modelo entiende**: sin mes, el mes en curso **del hogar**. Las preguntas simples se resuelven con `{}` y el modelo no tiene que inventar fechas, que es donde más se equivoca. Y un mes futuro es un error que dice hasta qué mes hay datos.

Dos decisiones del *schema* que se ven en la declaración del §1, con su porqué medido:

**🔎 El formato del mes no va en un `pattern` del *schema*.** Groq **valida en su servidor** cada *tool call* contra el JSON Schema declarado, y si no cumple no te la devuelve: responde `400 tool_use_failed`. Con `pattern: "^\d{4}-(0[1-9]|1[0-2])$"` en `mes`, la pregunta de comparar meses acabó así (el modelo escribió `"septiembre"` y `"agosto"` en cada intento, con los dos modelos; las líneas del *adapter*):

```text
WARNING asistente.infrastructure.llm.openai_compatible_llm LLM openai/gpt-oss-120b: 400 tool_use_failed Tool call validation failed: tool call validation failed: parameters for tool gasto_por_categoria did not match schema: errors: [`/mes`: 'septiembre' does not match pattern '^\\d{4}-(0[1-9]|1[0-2])$',; reintento
WARNING asistente.infrastructure.llm.openai_compatible_llm LLM openai/gpt-oss-20b: 400 tool_use_failed Tool call validation failed: tool call validation failed: parameters for tool gasto_por_categoria did not match schema: errors: [`/mes`: 'septiembre' does not match pattern '^\\d{4}-(0[1-9]|1[0-2])$',; reintento
CommandError: El asistente no está disponible: openai/gpt-oss-20b: 400 tool_use_failed Tool call validation failed: …
```

Los dos modelos fallan igual, porque el proveedor rechaza la llamada antes de que nadie la vea (en el §9 verás qué hace la reserva con esto). El modelo nunca vio por qué fallaba, así que no pudo corregirse. Con el formato en la descripción (con un ejemplo) y la comprobación en **nuestra** validación, el error le llega como resultado de la *tool* y en la siguiente vuelta lo arregla. Regla: el *schema* **describe**; la validación estricta es tuya, porque tú sí puedes contestarle al modelo.

**🔎 Un opcional, como `string` fuera de `required`, no como `anyOf [string, null]`.** Es lo que pydantic escribe para `str | None = None`, y es JSON Schema correcto, pero no todos los modelos lo usan igual. La misma petición a `qwen/qwen3.8-27b` con las dos formas:

```python
# qwen_anyof.py — la misma petición, 5 veces, con un opcional como anyOf [string, null] y como string (módulo 94)
import os
from collections import Counter

from openai import OpenAI

cliente = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=os.environ["GROQ_API_KEY"], max_retries=0)
DESCRIPCION = "AAAA-MM, por ejemplo 2026-09. Si no lo envías: el mes en curso del hogar."
FORMAS = {
    "anyOf": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None, "description": DESCRIPCION},
    "simple": {"type": "string", "description": DESCRIPCION},
}

for nombre, mes in FORMAS.items():
    parametros = {"type": "object", "properties": {"mes": mes}, "additionalProperties": False}
    tool = {"type": "function", "function": {"name": "gasto_por_categoria", "description": "Gasto de un mes por categoría.", "parameters": parametros}}
    vistas = Counter()
    for _ in range(5):
        r = cliente.chat.completions.create(
            model="qwen/qwen3.8-27b",
            messages=[
                {"role": "system", "content": "Hoy es 2026-10-29."},
                {"role": "user", "content": "Compara el gasto por categoría de agosto y septiembre de 2026"},
            ],
            tools=[tool],
        )
        vistas[" + ".join(tc.function.arguments for tc in r.choices[0].message.tool_calls or [])] += 1
    print(f"{nombre:6}", dict(vistas))
```

```text
anyOf  {'{"mes":"2026-08"} + {"mes":"2026-09"}': 4, '{"mes":null} + {"mes":null}': 1}
simple {'{"mes":"2026-08"} + {"mes":"2026-09"}': 5}
```

Con el `anyOf`, una de cada cinco veces pidió las dos *tools* con `mes: null` (dentro del agente, con el historial y las dos *tools* declaradas, lo hizo en todas las llamadas de dos preguntas seguidas); con el `string`, cinco de cinco bien. Es JSON Schema equivalente para un validador, no para un modelo. `esquema_json()` deja el *schema* en la forma más simple, y pydantic sigue aceptando un `null` si algún modelo lo manda.

---

## 6. El *agent loop*

Primero, las piezas que lo rodean: sus límites, lo que devuelve, el observador por defecto y unas instrucciones mínimas (el *prompt* en serio llega en el módulo 96):

```python
# asistente/application/agent/limites.py — las guardas del agent loop (módulo 94)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Limites:
    """Lo que separa un agente de producción de uno de blog: cada pregunta tiene un techo de vueltas, de tiempo y de
    tamaño de lo que lee. Un buen agente no llega casi nunca; uno que se tuerce, sí, y se paga por vuelta."""

    max_iteraciones: int = 6  # llamadas al LLM por pregunta; la última, sin tools
    segundos: float = (
        60.0  # pasado este tiempo, la siguiente vuelta es la última (sin tools): contesta con lo que tiene
    )
    max_caracteres_resultado: int = 6000  # ~1.500 tokens por resultado de tool: una red de seguridad
    # Entrada + salida de TODAS las vueltas (no solo la salida, como max_tokens_por_vuelta): pasados, la siguiente
    # vuelta es la última. None: sin tope
    max_tokens_por_pregunta: int | None = None
    # Lo que puede ESCRIBIR el modelo en cada vuelta (razonamiento incluido). Sin él, el tope es el del proveedor
    # (65.536 en los gpt-oss): las demás guardas se miran entre vueltas, y una sola vuelta podría costar y durar sin
    # límite. Si se alcanza, la respuesta llega cortada (RESPUESTA_CORTADA). None: el del proveedor
    max_tokens_por_vuelta: int | None = None

    def __post_init__(self):
        if self.max_iteraciones < 2:  # una para pedir tools y otra para contestar con sus resultados
            raise ValueError("Hacen falta al menos 2 iteraciones.")
```

```python
# asistente/application/agent/resultado_agente.py — lo que devuelve el agente al contestar una pregunta (módulo 94)
from dataclasses import dataclass

from asistente.domain.enums.motivo_parada import MotivoParada
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.uso import Uso


@dataclass(frozen=True, slots=True)
class ResultadoAgente:
    texto: str  # lo que se enseña al usuario
    nuevos: tuple[Mensaje, ...]  # lo que se AÑADE a la conversación: turnos del modelo y resultados de tools
    motivo: MotivoParada
    uso: Uso  # la suma de todas las vueltas
    iteraciones: int  # llamadas al LLM
    llamadas: tuple[LlamadaTool, ...]  # todas las tool calls que pidió (ejecutadas o rechazadas)
    modelos: tuple[str, ...]  # el que respondió en cada vuelta (con reserva, puede cambiar a mitad)
    duracion_ms: int
```

```python
# asistente/application/agent/observador_mudo.py — el observador por defecto: no hace nada (módulo 94)
from asistente.application.ports.i_observador_agente import IObservadorAgente


class ObservadorMudo(IObservadorAgente):
    """Null object: el bucle siempre tiene a quién avisar, sin `if observador:` en cada paso."""

    def respuesta(self, respuesta):
        pass

    def llamada(self, llamada):
        pass

    def resultado(self, resultado, duracion_ms):
        pass
```

```python
# asistente/application/agent/instrucciones.py — el system prompt del asistente (módulo 94; en serio, en el 96)
from asistente.application.agent.contexto_pregunta import ContextoPregunta


def instrucciones(contexto: ContextoPregunta) -> str:
    """Lo mínimo para que el bucle funcione: quién es, de qué hogar habla, qué día es y que no invente. El módulo 96
    lo convierte en un prompt versionado y probado."""
    return (
        f"Eres el asistente de Gastos, una app de gastos del hogar. Contestas sobre el hogar «{contexto.hogar.nombre}» "
        f"(importes en {contexto.hogar.moneda}). Hoy es {contexto.hoy.isoformat()}.\n"
        "Usa las tools para obtener los datos: no inventes cifras. Si una tool devuelve un error, léelo y corrige la "
        "llamada. Responde en español, breve y con los importes que te den las tools."
    )
```

Y el bucle:

```python
# asistente/application/agent/agente.py — el agent loop, escrito a mano (módulo 94)
"""Preguntar al modelo, ejecutar las tools que pide, devolverle los resultados y repetir hasta que conteste con texto.

    agente = Agente(llm=llm, tools=[ResumenMesTool(finanzas=…), …])
    resultado = agente.responder((Mensaje.usuario("¿Cuánto gastamos en septiembre?"),), contexto)

Lo que lo hace apto para producción, y no un ejemplo de blog (Limites):
- MAX_ITERATIONS: un tope de vueltas; la última se hace SIN tools, para que el modelo conteste con lo que tiene.
- Un tiempo y un presupuesto de tokens por pregunta: si se acaban, la siguiente vuelta es la última.
- Cuota por tool (Tool.max_llamadas) y nada de repetir la misma llamada con los mismos argumentos.
- Los errores se DEVUELVEN al modelo como resultado, para que se corrija; nunca revientan el bucle.
- Resultados recortados: uno enorme llenaría la context window y dispararía el coste en cada vuelta siguiente.
La reserva de modelos y el circuit breaker no están aquí: van detrás del port (LLMConReserva), y el bucle no se entera.
"""

import json
import logging
import time
from collections import Counter
from collections.abc import Callable
from traceback import format_tb

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.agent.instrucciones import instrucciones
from asistente.application.agent.limites import Limites
from asistente.application.agent.observador_mudo import ObservadorMudo
from asistente.application.agent.resultado_agente import ResultadoAgente
from asistente.application.ports.i_llm import ILLM
from asistente.application.ports.i_observador_agente import IObservadorAgente
from asistente.application.tools.tool import Tool
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.enums.motivo_parada import MotivoParada
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.domain.exceptions.tool_no_permitida_exception import ToolNoPermitidaException
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.resultado_tool import ResultadoTool
from asistente.domain.vo.uso import Uso
from core.domain.exceptions.dominio_exception import DominioException

logger = logging.getLogger(__name__)

SIN_TERMINAR = "No he podido terminar de responder (demasiados pasos). Prueba a preguntarlo de forma más concreta."
BLOQUEADA = "No puedo responder a eso."


class Agente:
    def __init__(
        self,
        *,
        llm: ILLM,
        tools: list[Tool],
        limites: Limites | None = None,
        observador: IObservadorAgente | None = None,
        cronometro: Callable[[], float] = time.monotonic,  # segundos; en los tests, uno que avanza a mano
    ):
        self.llm = llm
        self.tools = {t.nombre: t for t in tools}
        self.declaraciones = tuple(t.declaracion() for t in tools)
        self.limites = limites or Limites()
        self.observador = observador or ObservadorMudo()
        self.cronometro = cronometro

    def responder(self, historial: tuple[Mensaje, ...], contexto: ContextoPregunta) -> ResultadoAgente:
        """`historial` es la conversación ENTERA (el modelo es stateless) y acaba con la pregunta del usuario. Lo
        que hay que añadirle está en ResultadoAgente.nuevos; quien llama decide dónde guardarlo."""
        inicio = self.cronometro()
        mensajes, nuevos, llamadas, modelos = list(historial), [], [], []
        uso = Uso()
        usos_por_tool: Counter[str] = Counter()
        ya_llamadas: set[tuple[str, str]] = set()

        def terminar(texto: str, motivo: MotivoParada) -> ResultadoAgente:
            resultado = ResultadoAgente(
                texto=texto,
                nuevos=tuple(nuevos),
                motivo=motivo,
                uso=uso,
                iteraciones=len(modelos),
                llamadas=tuple(llamadas),
                modelos=tuple(modelos),
                duracion_ms=int((self.cronometro() - inicio) * 1000),
            )
            _registrar(resultado, contexto)
            return resultado

        for iteracion in range(1, self.limites.max_iteraciones + 1):
            sin_tiempo = self.cronometro() - inicio >= self.limites.segundos
            tope = self.limites.max_tokens_por_pregunta
            sin_tokens = tope is not None and uso.total >= tope
            ultima = iteracion == self.limites.max_iteraciones or sin_tiempo or sin_tokens
            if sin_tiempo:
                logger.warning("Agente: %.0f s y sin terminar; última vuelta, sin tools", self.limites.segundos)
            if sin_tokens:
                logger.warning("Agente: %s tokens y sin terminar; última vuelta, sin tools", uso.total)
            peticion = PeticionLLM(
                sistema=instrucciones(contexto),
                mensajes=tuple(mensajes),
                tools=self.declaraciones,
                usar_tools=not ultima,  # la última: ve las tools (el historial habla de ellas), no puede pedirlas
                max_tokens=self.limites.max_tokens_por_vuelta,
            )
            try:
                r = self.llm.generar(peticion)
            except ToolNoPermitidaException:  # Groq: la última vuelta, y el modelo intenta otra tool igual
                logger.warning("Agente: sin respuesta tras %s iteraciones (pidió una tool sin poder)", iteracion)
                modelos.append(self.llm.modelo)  # la vuelta cuenta: se hizo la llamada (y el proveedor la rechazó)
                nuevos.append(Mensaje.modelo(texto=SIN_TERMINAR))
                return terminar(SIN_TERMINAR, MotivoParada.LIMITE_ITERACIONES)
            self.observador.respuesta(r)
            uso += r.uso
            modelos.append(r.modelo)

            if not r.llamadas:  # ha contestado (o no puede seguir): fin
                return self._final(r, nuevos, terminar)
            llamadas.extend(r.llamadas)
            if ultima:  # pidió tools aunque no podía: no se ejecutan (quedarían llamadas sin resultado)
                logger.warning("Agente: sin respuesta tras %s iteraciones", iteracion)
                nuevos.append(Mensaje.modelo(texto=SIN_TERMINAR))
                return terminar(SIN_TERMINAR, MotivoParada.LIMITE_ITERACIONES)

            mensajes.append(r.mensaje)
            nuevos.append(r.mensaje)
            # Todas las tool calls del turno, en orden; sus resultados vuelven JUNTOS, cada uno con el id de su llamada
            resultados = []
            for llamada in r.llamadas:
                self.observador.llamada(llamada)
                antes = self.cronometro()
                resultado = self._ejecutar(llamada, contexto, usos_por_tool, ya_llamadas)
                self.observador.resultado(resultado, int((self.cronometro() - antes) * 1000))
                resultados.append(resultado)
            mensaje_tools = Mensaje.de_tools(tuple(resultados))
            mensajes.append(mensaje_tools)
            nuevos.append(mensaje_tools)
        raise AssertionError("inalcanzable: la última iteración siempre termina")  # pragma: no cover

    @staticmethod
    def _final(r, nuevos: list[Mensaje], terminar) -> ResultadoAgente:
        if r.motivo == MotivoFin.BLOQUEADA:
            texto = r.texto or BLOQUEADA
            nuevos.append(Mensaje.modelo(texto=texto))
            return terminar(texto, MotivoParada.BLOQUEADA)
        nuevos.append(r.mensaje)
        if r.motivo == MotivoFin.LIMITE_TOKENS:  # el texto llega a medias: quien llama decide qué enseñar
            return terminar(r.texto, MotivoParada.RESPUESTA_CORTADA)
        return terminar(r.texto, MotivoParada.FIN)

    def _ejecutar(self, llamada: LlamadaTool, contexto, usos: Counter, ya_llamadas: set) -> ResultadoTool:
        def error(texto: str) -> ResultadoTool:
            contenido = json.dumps({"error": texto}, ensure_ascii=False)
            return ResultadoTool(llamada.id, llamada.nombre, contenido, es_error=True)

        tool = self.tools.get(llamada.nombre)
        if tool is None:  # pasa: los modelos inventan nombres parecidos. Se le dice cuáles hay
            return error(f"La tool '{llamada.nombre}' no existe. Las que hay: {', '.join(self.tools)}.")
        # La misma tool con los mismos argumentos da el mismo resultado: ya lo tiene en el historial
        firma = (llamada.nombre, _normalizado(llamada.argumentos))
        if firma in ya_llamadas:
            return error(
                f"Ya has llamado a {llamada.nombre} con estos mismos argumentos y el resultado está más arriba. "
                "No repitas la llamada: usa ese resultado o cambia los argumentos."
            )
        if usos[llamada.nombre] >= tool.max_llamadas:
            return error(
                f"Ya has llamado a {llamada.nombre} {tool.max_llamadas} veces en esta pregunta, el máximo. "
                "Contesta con los datos que tienes o usa otra tool."
            )
        try:
            args = tool.validar(llamada.argumentos)
            ya_llamadas.add(firma)
            usos[llamada.nombre] += 1
            contenido = tool.ejecutar(contexto, args)
        except ToolException as e:  # error previsto: el mensaje está escrito para el modelo
            return error(str(e))
        except DominioException as e:  # una regla de la app (un permiso, un dato que no existe): su mensaje es público
            return error(e.mensaje)
        except Exception as e:  # un bug nuestro: al modelo, un mensaje sin detalles internos
            # Al log, la tool, el tipo de error y DÓNDE (las líneas del traceback); ni los argumentos ni el mensaje de
            # la excepción: llevan datos del hogar (un concepto, un importe), y el log lo lee más gente que el chat
            logger.error(
                "Error en la tool %s: %s\n%s", llamada.nombre, type(e).__name__, "".join(format_tb(e.__traceback__))
            )
            return error(f"Error interno en {llamada.nombre}. No la reintentes: explica al usuario que ha fallado.")
        return ResultadoTool(llamada.id, llamada.nombre, self._preparar(contenido))

    def _preparar(self, contenido: dict) -> str:
        """A JSON compacto (sin espacios: son tokens) y recortado si se pasa: lo que lee el modelo no pasa nunca de
        max_caracteres_resultado (más el aviso). Es una red de seguridad: las tools ya devuelven poco (módulo 95)."""
        texto = json.dumps(contenido, ensure_ascii=False, separators=(",", ":"), default=str)
        maximo = self.limites.max_caracteres_resultado
        if len(texto) <= maximo:
            return texto
        logger.warning("Resultado de tool recortado: %s caracteres", len(texto))
        aviso = (
            f"Resultado demasiado largo ({len(texto)} caracteres): solo ves el principio. "
            "Si necesitas más, vuelve a llamar con filtros más concretos."
        )
        # El principio va como TEXTO dentro de otro JSON, donde cada " y cada \ se escapan (ocupan dos): se recorta
        # hasta que, ya escapado, cabe. Si no, un resultado lleno de comillas casi doblaría el tamaño
        inicio = texto[:maximo]
        while (sobra := len(json.dumps(inicio, ensure_ascii=False)) - 2 - maximo) > 0:
            inicio = inicio[:-sobra]
        return json.dumps({"recortado": True, "aviso": aviso, "inicio": inicio}, ensure_ascii=False)


def _registrar(r: ResultadoAgente, contexto: ContextoPregunta) -> None:
    """UNA línea de log por pregunta, con lo que hace falta para buscarla y para sumar (coste, cuotas, tools más
    usadas). Sin la pregunta ni la respuesta: son datos del hogar, y el log lo lee más gente que el chat."""
    logger.info(
        "Pregunta respondida: %s en %s vueltas y %s ms",
        r.motivo,
        r.iteraciones,
        r.duracion_ms,
        extra={
            "asistente": {
                "usuario_id": contexto.usuario_id,
                "hogar_id": contexto.hogar.id,
                "motivo": str(r.motivo),
                "iteraciones": r.iteraciones,
                "tools": [ll.nombre for ll in r.llamadas],
                "modelos": list(dict.fromkeys(r.modelos)),
                "tokens_entrada": r.uso.entrada,
                "tokens_salida": r.uso.salida,
                "tokens_razonamiento": r.uso.razonamiento,
                "tokens_cache": r.uso.cache,
                "duracion_ms": r.duracion_ms,
            }
        },
    )


def _normalizado(argumentos: str) -> str:
    """{"a":1,"b":2} y {"b": 2, "a": 1} son la misma llamada."""
    try:
        return json.dumps(json.loads(argumentos), sort_keys=True)
    except ValueError:
        return argumentos
```

Cada decisión, y por qué:

- **`responder(historial, contexto)`** recibe la conversación entera (el modelo es *stateless*) y devuelve `nuevos`: los mensajes que hay que **añadir** al historial (turnos del modelo y resultados de *tools*). Quien llama decide dónde guardarlos: nada en el comando, PostgreSQL en el módulo 97. No modifica lo que recibe.
- **La última vuelta, sin *tools*** (`usar_tools=not ultima` → `tool_choice: "none"`). Con 6 vueltas de máximo, la sexta llamada no puede pedir *tools*: contesta con lo que tiene. Un buen agente casi nunca llega: las preguntas de Gastos se resuelven en 2-4.
- **Si aun así pide *tools* en la última vuelta**, no se ejecutan y su turno **no se guarda**: se guarda un texto (`SIN_TERMINAR`). Un turno con *tool calls* sin resultados rompería el siguiente turno de la conversación con un `400` del proveedor. Groq, de hecho, ni lo deja pasar: responde `400 tool_use_failed`, que el *adapter* traduce a `ToolNoPermitidaException` sin reintentarlo (§3.1), y el bucle termina igual: `SIN_TERMINAR`.
- **Un tope de salida por vuelta** (`max_tokens_por_vuelta`, `ASISTENTE_TOKENS_POR_VUELTA`: 4.096, con el razonamiento dentro). Las demás guardas se miran **entre** vueltas; esta acota lo que escribe el modelo **en** una. Sin ella, el tope es el del proveedor: 65.536 *tokens* en los `gpt-oss`. Si se alcanza, la respuesta llega cortada (`RESPUESTA_CORTADA`).
- **El tiempo por pregunta** se mira antes de cada vuelta: pasados `segundos`, la siguiente es la última. No se interrumpe una llamada a medias (no se puede, de forma segura, desde dentro de un hilo): el tope de cada llamada es el *timeout* del *adapter* (sin recibir nada).
- **Un presupuesto de *tokens* por pregunta** (`max_tokens_por_pregunta`, `ASISTENTE_TOKENS_POR_PREGUNTA`: 10.000), con la misma regla que el tiempo: no se corta una llamada, se hace que la siguiente sea la última. Cuenta **entrada + salida de todas las vueltas** (lo que cobra el proveedor y lo que cuenta la cuota), y la entrada de cada vuelta lleva el historial, así que crece rápido. Con 8.000 *tokens* por minuto en la capa gratuita, una pregunta que se alarga deja sin cuota a las demás del minuto. Las preguntas del §11 gastan entre 1.100 y 2.300: más de 10.000 es un modelo que se está liando. No confundas los dos topes: `max_tokens_por_vuelta` es solo la **salida** de **una** llamada (lo que viaja como `max_completion_tokens`); `max_tokens_por_pregunta`, la entrada y la salida de **todas**.
- **Todas las *tool calls* del turno, en orden, y sus resultados juntos**, cada uno con el id de su llamada. En serie, no en hilos: el ejercicio 2 explica por qué en Gastos no compensa.
- **Los errores no salen del bucle**:
  - *Tool* inexistente (pasa: los modelos inventan nombres parecidos): se le dice cuáles hay.
  - Argumentos que no son JSON o no cumplen el modelo de pydantic, o un `ToolException`: el mensaje, tal cual.
  - Una `DominioException` de un *use case* (un permiso, algo que no existe): su mensaje, que ya es público (es el que daría la API).
  - Cualquier otra excepción es un *bug* nuestro: al modelo, un mensaje sin detalles; al *log*, la *tool*, el tipo de error y las líneas del *traceback* (`format_tb`), pero **ni los argumentos ni el mensaje de la excepción**: los argumentos son datos del hogar (un concepto, un importe) y el mensaje los puede citar (`KeyError: 'Consulta psiquiatra…'`), y el *log* lo lee más gente que el chat. Por eso no `logger.exception`, que añade el mensaje.
- **Llamadas repetidas.** La misma *tool* con los mismos argumentos (comparados como JSON normalizado: `{"a":1,"b":2}` = `{ "b": 2, "a": 1 }`) no se ejecuta otra vez: el resultado ya está en el historial, y se le dice. Es lo que saca a un modelo de un bucle.
- **Cuota por *tool*** (`Tool.max_llamadas`, 4): un modelo que pide un mes tras otro para "el último año" está haciendo mal su trabajo (en el 95 hay una *tool* para eso); mejor cortarlo y que conteste. Los intentos repetidos o con argumentos inválidos no gastan cuota.
- **Una línea de *log* por pregunta** (`_registrar()`, al terminar): motivo, vueltas, *tools*, modelos, *tokens* y duración, en `extra`. Con `LOG_FORMAT=json` (el de producción, módulo 84) salen como campos JSON que se pueden sumar en Loki: qué *tools* se usan, cuántas vueltas de media, cuántos *tokens* por hogar. **Sin la pregunta ni la respuesta**: son datos del hogar, y los *logs* se guardan más tiempo y los lee más gente que la base de datos. Con `manage.py preguntar` también la verás en la terminal, junto a los avisos: los *logs* van a la salida de errores.
- **`_preparar()`**: el resultado, a JSON **compacto** (sin espacios: también son *tokens*) y, si pasa de 6.000 caracteres, recortado con un aviso que dice qué hacer. El principio va como **texto** dentro de otro JSON, donde cada comilla se escapa (`"` → `\"`): se recorta hasta que, ya escapado, cabe, para que lo que lee el modelo no pase nunca de 6.000 caracteres más el aviso (un resultado lleno de comillas casi doblaría el tamaño, y el módulo 102 clasifica exactamente ese texto). Es una red de seguridad: las *tools* bien diseñadas (módulo 95) nunca llegan.
- **Lo que no está aquí**: la reserva de modelos y el *circuit breaker* (detrás del *port*, §9) y el *prompt* (módulo 96).

> 🔎 **Las vueltas se cuentan en llamadas al LLM, no en *tools*.** Dos *tools* en paralelo en un turno son una vuelta. Pero cada resultado entra en el historial y se paga como entrada en todas las vueltas siguientes: un modelo que pide veinte meses en una sola vuelta no choca con `max_iteraciones`, y sí con `max_llamadas`. Por eso hacen falta los dos límites. Y por eso pedir *tools* en paralelo es bueno: menos vueltas, menos historial reenviado (ejercicio 2).

---

## 7. Las dos primeras *tools*

```python
# asistente/application/tools/resumen_mes_tool.py — los totales de un mes (módulo 94)
from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.ports.i_consultas_de_finanzas import IConsultasDeFinanzas
from asistente.application.tools.formato import euros, pct
from asistente.application.tools.mes_del_contexto import MesOpcional, mes_pedido
from asistente.application.tools.sin_argumentos import SinArgumentos
from asistente.application.tools.tool import Tool


class ResumenMesArgumentos(SinArgumentos):
    mes: MesOpcional = None


class ResumenMesTool(Tool):
    nombre = "resumen_mes"
    descripcion = (
        "Totales de un mes del hogar: gastos, ingresos, balance, número de movimientos y variación del gasto frente al "
        "mes anterior. Para '¿cuánto gastamos en septiembre?' o '¿cómo vamos este mes?'. El desglose por categoría "
        "está en gasto_por_categoria."
    )
    Argumentos = ResumenMesArgumentos

    def __init__(self, *, finanzas: IConsultasDeFinanzas):
        self.finanzas = finanzas

    def ejecutar(self, contexto: ContextoPregunta, args: ResumenMesArgumentos) -> dict:
        mes = mes_pedido(contexto, args.mes)
        r = self.finanzas.resumen_del_mes(contexto.actor, contexto.hogar.id, mes)
        resultado = {
            "mes": str(r.mes),
            "gastos": euros(r.gastos),
            "ingresos": euros(r.ingresos),
            "balance": euros(r.balance),
            "movimientos": r.num_movimientos,
            "gastos_mes_anterior": euros(r.gastos_mes_anterior),
            "variacion_gastos_pct": pct(r.variacion),
        }
        if mes.contiene(contexto.hoy):  # el modelo tiene que saber que el mes no ha terminado: no es un mes "bajo"
            resultado["mes_en_curso"] = f"hasta el día {contexto.hoy.day}"
        if r.pendientes_revision:
            resultado["movimientos_sin_revisar"] = r.pendientes_revision
        return resultado
```

```python
# asistente/application/tools/gasto_por_categoria_tool.py — en qué se fue el dinero de un mes (módulo 94)
from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.ports.i_consultas_de_finanzas import IConsultasDeFinanzas
from asistente.application.tools.formato import euros, pct
from asistente.application.tools.mes_del_contexto import MesOpcional, mes_pedido
from asistente.application.tools.sin_argumentos import SinArgumentos
from asistente.application.tools.tool import Tool


class GastoPorCategoriaArgumentos(SinArgumentos):
    mes: MesOpcional = None


class GastoPorCategoriaTool(Tool):
    nombre = "gasto_por_categoria"
    descripcion = (
        "Gasto de un mes del hogar por categoría principal (las subcategorías suman en su principal), de mayor a menor, "
        "con su porcentaje. Para '¿en qué gastamos más en agosto?' o '¿cuánto se fue en supermercado?'. Para comparar "
        "dos meses, llámala una vez por mes."
    )
    Argumentos = GastoPorCategoriaArgumentos

    def __init__(self, *, finanzas: IConsultasDeFinanzas):
        self.finanzas = finanzas

    def ejecutar(self, contexto: ContextoPregunta, args: GastoPorCategoriaArgumentos) -> dict:
        mes = mes_pedido(contexto, args.mes)
        r = self.finanzas.resumen_del_mes(contexto.actor, contexto.hogar.id, mes)
        return {
            "mes": str(mes),
            "gastos": euros(r.gastos),
            "categorias": [
                {"categoria": c.categoria, "total": euros(c.total), "porcentaje": pct(c.porcentaje)}
                for c in r.por_categoria
            ],
        }
```

- **La descripción dice cuándo usarla, con ejemplos de preguntas, y cuándo usar la otra.** El modelo elige leyendo descripciones: es la parte más importante de una *tool* (módulo 95).
- **`mes_en_curso`**: si el mes no ha terminado, el modelo tiene que saberlo, o dirá que octubre fue "un mes muy barato" el día 3.
- **Solo lo que hace falta**, con números ya calculados: la variación la calcula finanzas, no el modelo.
- **Las dos usan el mismo `resumen_del_mes`** (el *dashboard* del módulo 77, con su caché): dos *tools* distintas para el modelo, una consulta para Gastos.

---

## 8. Hacia finanzas y hogares: el *anti-corruption layer*

```python
# asistente/infrastructure/finanzas/consultas_en_finanzas.py — IConsultasDeFinanzas con los use cases de finanzas (módulo 94)
#
# Anti-corruption layer: llama a los use cases de CONSULTA de finanzas, por su container y con el Actor de quien
# pregunta (sus permisos por hogar se aplican solos), y traduce sus OutputDTOs a los read models del asistente.
from asistente.application.ports.i_consultas_de_finanzas import IConsultasDeFinanzas
from asistente.domain.read_models.gasto_de_categoria import GastoDeCategoria
from asistente.domain.read_models.resumen_del_mes import ResumenDelMes
from finanzas.application.obtener_dashboard_use_case.dtos.obtener_dashboard_input_dto import ObtenerDashboardInputDTO
from finanzas.infrastructure import container as finanzas


class ConsultasEnFinanzas(IConsultasDeFinanzas):
    def resumen_del_mes(self, actor, hogar_id, mes):
        d = finanzas.obtener_dashboard().ejecutar(ObtenerDashboardInputDTO(hogar_id=hogar_id, actor=actor, mes=mes))
        return ResumenDelMes(
            mes=mes,
            gastos=d.gastos,
            ingresos=d.ingresos,
            balance=d.balance,
            num_movimientos=d.num_movimientos,
            gastos_mes_anterior=d.gastos_mes_anterior,
            variacion=d.variacion,
            por_categoria=tuple(GastoDeCategoria(c.nombre, c.total, c.porcentaje) for c in d.por_categoria),
            pendientes_revision=d.pendientes_revision,
        )
```

```python
# asistente/infrastructure/hogares/membresias_en_hogares.py — IMembresias con la app hogares (módulo 94)
#
# Anti-corruption layer: el asistente pregunta en sus palabras ("¿de qué hogar es miembro y con qué rol?") y este
# adapter lo traduce al query service de hogares, que ya resuelve la membresía en una consulta.
from asistente.application.ports.i_membresias import IMembresias
from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario
from hogares.infrastructure.database.repositories.hogar_query_service_orm import HogarQueryServiceORM


class MembresiasEnHogares(IMembresias):
    def hogar_de(self, usuario_id, hogar_id):
        h = HogarQueryServiceORM().detalle(usuario_id, hogar_id)
        if h is None:
            return None
        return HogarDelUsuario(id=h.id, nombre=h.nombre, moneda=h.moneda, zona_horaria=h.zona_horaria, rol=h.mi_rol)
```

- **Finanzas, por su `container` y sus *use cases* de consulta**, con el `Actor` del asistente: `ObtenerDashboardUseCase` exige LECTOR y lee con su *query service* (y su caché). El asistente no conoce el ORM de nadie.
- **Hogares, por su *query service***: `HogarQueryServiceORM.detalle(usuario, hogar)` ya devuelve el hogar con el rol de esa persona en una consulta, o `None`. Leer con el *query service* de otra app está permitido (lo que una app ofrece: módulo 88, `docs/arquitectura.md` §3).
- **Un archivo por *adapter*, en una carpeta con el nombre de la otra app**, como `tickets/infrastructure/finanzas/`: se ve en el árbol a qué otras apps habla el asistente.

---

## 9. La reserva de modelos y el *circuit breaker*

El *circuit breaker* del módulo 27 (en `core`, con el estado en Redis) gana un método para abrirlo **ya**, el tiempo que diga el otro lado:

```diff
diff --git a/backend/core/infrastructure/cache/circuit_breaker.py b/backend/core/infrastructure/cache/circuit_breaker.py
--- a/backend/core/infrastructure/cache/circuit_breaker.py
+++ b/backend/core/infrastructure/cache/circuit_breaker.py
@@ -1,3 +1,3 @@
-# core/infrastructure/cache/circuit_breaker.py — circuit breaker compartido entre procesos, con el estado en la caché (Redis) (módulos 27 y 88)
+# core/infrastructure/cache/circuit_breaker.py — circuit breaker compartido entre procesos, con el estado en la caché (Redis) (módulos 27, 88 y 94)
 from django.core.cache import cache
 
@@ -45,4 +45,9 @@ class CircuitBreaker:
         return resultado
 
+    def abrir(self, segundos: float) -> None:
+        """Abre el circuito YA, sin esperar al umbral: cuando el otro lado dice "vuelve dentro de N s" (un 429 con
+        retry-after, módulo 94). Cuando pasan, semiabierto: la llamada siguiente hace de prueba."""
+        self._abrir(segundos)
+
     def _abrir(self, segundos: float) -> None:
         cache.set(self.clave_abierto, True, timeout=max(1, round(segundos)))
```

![LLMConReserva: el agente llama al port; dentro, gpt-oss-120b con su circuito y, si no está disponible, gpt-oss-20b con el suyo; un 429 abre el circuito el tiempo de retry-after; un error de la petición se lanza ya](img/94-reserva.svg)

```python
# asistente/infrastructure/llm/llm_con_reserva.py — varios modelos detrás del mismo port, con circuit breaker (módulo 94)
"""ILLM que prueba los modelos en orden: si el principal no está disponible, contesta el de reserva.

Es un decorator del port (como la caché del dashboard, módulo 87): el agent loop recibe un ILLM y no sabe que hay dos.

    LLMConReserva([(principal, CircuitBreaker("llm:…120b")), (reserva, CircuitBreaker("llm:…20b"))])

- Un circuit breaker por modelo (el de core, con el estado en Redis: lo comparten todos los procesos). Tres fallos
  transitorios seguidos y ese modelo descansa dos minutos: las preguntas siguientes ni lo intentan.
- Un 429 lo abre YA, el tiempo que pida el proveedor (retry-after; entre 1 s y 1 h): en Groq cada modelo tiene su propia
  cuota, así que el de reserva suele estar libre.
- Una PeticionLLMException no pasa al siguiente ni abre nada: si la petición está mal, está mal para todos, y no es
  culpa del modelo.
- Una RespuestaMalFormadaException (el modelo escribe una tool call que el proveedor no acepta, reintento incluido)
  pasa al siguiente, pero no cuenta para el circuito: el proveedor no está caído, y su circuito lo comparten todos.
"""

import logging

from asistente.application.ports.i_llm import ILLM
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.exceptions.respuesta_mal_formada_exception import RespuestaMalFormadaException
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.cache.circuito_abierto_exception import CircuitoAbiertoException

logger = logging.getLogger(__name__)

MAXIMA_ESPERA = 3600  # un retry-after de un día no deja un modelo "abierto" un día: se vuelve a mirar en una hora


class LLMConReserva(ILLM):
    def __init__(self, modelos: list[tuple[ILLM, CircuitBreaker]]):
        if not modelos:
            raise ValueError("Hace falta al menos un modelo.")
        self.modelos = modelos

    @property
    def modelo(self) -> str:
        return self.modelos[0][0].modelo

    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        ultimo: LLMNoDisponibleException | None = None
        for i, (llm, circuito) in enumerate(self.modelos):
            siguiente = "pruebo el siguiente" if i < len(self.modelos) - 1 else "no queda ninguno"
            try:
                respuesta = circuito.llamar(_sin_culpa, llm, peticion)
            except CircuitoAbiertoException:  # falló hace poco: ni se intenta (ahorra sus reintentos y su timeout)
                ultimo = LLMNoDisponibleException(f"{llm.modelo}: circuito abierto")
                logger.info("LLM %s con el circuito abierto; %s", llm.modelo, siguiente)
                continue
            except LLMNoDisponibleException as e:
                ultimo = e
                if e.reintentar_en is not None:  # un 429: ese modelo, fuera el tiempo que diga el proveedor
                    circuito.abrir(min(max(e.reintentar_en, 1), MAXIMA_ESPERA))
                logger.warning("LLM no disponible (%s); %s", e, siguiente)
                continue
            if isinstance(respuesta, RespuestaMalFormadaException):  # el modelo, no el servicio: otro, sin abrir nada
                ultimo = respuesta
                logger.warning("LLM %s: respuesta mal formada; %s", llm.modelo, siguiente)
                continue
            if isinstance(respuesta, PeticionLLMException):
                raise respuesta
            return respuesta
        raise ultimo


def _sin_culpa(llm: ILLM, peticion: PeticionLLM) -> RespuestaLLM | PeticionLLMException | RespuestaMalFormadaException:
    """Solo los fallos TRANSITORIOS del servicio salen como excepción, y cuentan para el circuit breaker. Un error de la
    petición, o un texto mal formado del modelo, se devuelven como valor: no deben dejar fuera al modelo para todos.

    Con el circuito semiabierto, el circuit breaker toma cualquier valor como una prueba buena y lo cierra. Aquí es
    correcto: un 400 del proveedor o un texto mal formado prueban que el modelo contesta."""
    try:
        return llm.generar(peticion)
    except (PeticionLLMException, RespuestaMalFormadaException) as e:
        return e
```

- **Un *decorator* del *port***, como `DashboardQueryServiceCache` envuelve al *query service* (módulo 87): cumple `ILLM`, así que el bucle no cambia.
- **Un *circuit breaker* por modelo**, con la clave `cb:llm:<modelo>`: si el principal ha fallado tres veces seguidas (tras los reintentos del *adapter*), las preguntas de los próximos dos minutos ni lo intentan y se ahorran sus reintentos y su *timeout*.
- **Un `429` lo abre ya**, el tiempo de `retry-after` (con un máximo de una hora). En Groq **cada modelo tiene su propia cuota**, así que el de reserva suele estar libre.
- **Un error de la petición no pasa al siguiente ni cuenta como fallo**: si la clave o el *schema* están mal, están mal para todos, y no es culpa del modelo. `_sin_culpa()` lo devuelve como valor para que el *circuit breaker* no lo vea.
- **Una respuesta mal formada pasa al siguiente, pero tampoco cuenta**: es el `400 tool_use_failed` que se repite tras el reintento (el `pattern` del §5, un *schema* que el modelo no acierta; los tres casos del `tool_use_failed`, en el §3.1). Otro modelo puede hacerlo bien; pero el proveedor no está caído, y el circuito vive en Redis y lo comparten **todos los hogares**: tres preguntas así seguidas dejarían el modelo principal dos minutos fuera para todo el mundo.

Un `429` real: dos preguntas de ~4.900 *tokens* seguidas agotan los 8.000 por minuto de `gpt-oss-120b`; la segunda la contesta `gpt-oss-20b`, y la tercera ya ni intenta el principal (`test_reserva_groq.py`, grabado en un *cassette*):

```text
WARNING asistente.infrastructure.llm.llm_con_reserva LLM no disponible (openai/gpt-oss-120b: 429 rate_limit_exceeded Rate limit reached for model `openai/gpt-oss-120b` in organization `org_...` service tier `on_demand` on tokens per minute (TPM): Limit 8000, Used 4836, Requested 4940. Please try again in 13.32s. Nee); pruebo el siguiente
INFO asistente.infrastructure.llm.llm_con_reserva LLM openai/gpt-oss-120b con el circuito abierto; pruebo el siguiente
```

> 🔎 **El mensaje del `429` de Groq dice qué cuota y cuánto falta**: "*on tokens per minute (TPM): Limit 8000, Used 4836, Requested 4940. Please try again in 13.32s*". `Requested` es lo que Groq estima que va a gastar esta petición, y se compara con lo ya gastado en el último minuto: una petición grande puede recibir un `429` aunque el minuto no esté agotado. Y el id de tu organización también va en el mensaje: el *cassette* lo cambia por `org_...` al grabar.

---

## 10. El *composition root*

```python
# asistente/infrastructure/container.py — composition root del asistente (módulos 93 y 94)
#
# El único sitio que decide QUÉ adapters se usan y con qué ajustes: el LLM (con su reserva), las tools con sus ports y
# el contexto de una pregunta. El resto recibe las piezas ya montadas; los tests pasan fakes y no llegan nunca aquí.
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from asistente.application.agent.agente import Agente
from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.agent.limites import Limites
from asistente.application.ports.i_llm import ILLM
from asistente.application.ports.i_observador_agente import IObservadorAgente
from asistente.application.tools.gasto_por_categoria_tool import GastoPorCategoriaTool
from asistente.application.tools.resumen_mes_tool import ResumenMesTool
from asistente.application.tools.tool import Tool
from asistente.domain.vo.precio import Precio
from asistente.infrastructure.finanzas.consultas_en_finanzas import ConsultasEnFinanzas
from asistente.infrastructure.hogares.membresias_en_hogares import MembresiasEnHogares
from asistente.infrastructure.llm.cliente_openai import cliente_del_proceso
from asistente.infrastructure.llm.llm_con_reserva import LLMConReserva
from asistente.infrastructure.llm.openai_compatible_llm import OpenAICompatibleLLM
from core.infrastructure.cache.circuit_breaker import CircuitBreaker
from core.infrastructure.clock.reloj_django import RelojDjango


def llm(modelo: str | None = None) -> ILLM:
    """El principal con su reserva (módulo 94); con `modelo`, solo ese (probar_llm --modelo)."""
    if not settings.GROQ_API_KEY:  # mejor esto, al montar el LLM, que un 401 en mitad de una conversación
        raise ImproperlyConfigured("Falta GROQ_API_KEY: el asistente no puede hablar con ningún modelo.")
    cliente = cliente_del_proceso(settings.ASISTENTE_BASE_URL, settings.GROQ_API_KEY, settings.ASISTENTE_TIMEOUT)
    if modelo:
        return OpenAICompatibleLLM(cliente=cliente, modelo=modelo)
    modelos = [settings.ASISTENTE_MODELO, *settings.ASISTENTE_MODELOS_RESERVA]
    return LLMConReserva([(OpenAICompatibleLLM(cliente=cliente, modelo=m), _circuito(m)) for m in modelos])


def _circuito(modelo: str) -> CircuitBreaker:
    """Tres fallos transitorios seguidos (tras los reintentos del adapter) y ese modelo descansa 2 minutos. El estado
    vive en Redis: lo comparten todos los procesos, como el de la IA de los tickets."""
    return CircuitBreaker(f"llm:{modelo}", umbral=3, enfriamiento=120)


def precio(modelo: str) -> Precio | None:
    """None si el modelo no está en la tabla: mejor "coste desconocido" que un coste inventado."""
    p = settings.ASISTENTE_PRECIOS.get(modelo)
    return Precio(*(Decimal(x) for x in p)) if p else None


def tools() -> list[Tool]:
    finanzas = ConsultasEnFinanzas()
    return [ResumenMesTool(finanzas=finanzas), GastoPorCategoriaTool(finanzas=finanzas)]


def agente(observador: IObservadorAgente | None = None, modelo: str | None = None) -> Agente:
    limites = Limites(
        segundos=settings.ASISTENTE_SEGUNDOS_POR_PREGUNTA,
        max_tokens_por_pregunta=settings.ASISTENTE_TOKENS_POR_PREGUNTA,
        max_tokens_por_vuelta=settings.ASISTENTE_TOKENS_POR_VUELTA,
    )
    return Agente(llm=llm(modelo), tools=tools(), limites=limites, observador=observador)


def contexto(usuario_id: int, hogar_id: int) -> ContextoPregunta:
    return ContextoPregunta.abrir(
        usuario_id=usuario_id, hogar_id=hogar_id, membresias=MembresiasEnHogares(), reloj=RelojDjango()
    )
```

Y los ajustes nuevos:

```python
# backend/config/settings/base.py (extracto)
# Módulo 94: si el principal no está disponible (o se ha quedado sin cuota), estos, en orden. En Groq, cada modelo
# tiene su propia cuota: el de reserva suele estar libre cuando el principal devuelve 429.
ASISTENTE_MODELOS_RESERVA = env.list("ASISTENTE_MODELOS_RESERVA", default=["openai/gpt-oss-20b"])
ASISTENTE_SEGUNDOS_POR_PREGUNTA = env.float("ASISTENTE_SEGUNDOS_POR_PREGUNTA", default=60.0)
# Tokens (entrada + salida) por pregunta; pasados, la siguiente vuelta es la última (Limites.max_tokens_por_pregunta).
# Con la capa gratuita de Groq (8.000 por minuto), una pregunta que pasa de aquí deja sin cuota a las demás del minuto
ASISTENTE_TOKENS_POR_PREGUNTA = env.int("ASISTENTE_TOKENS_POR_PREGUNTA", default=10000)
# Lo que puede escribir el modelo en cada vuelta, razonamiento incluido (Limites.max_tokens_por_vuelta)
ASISTENTE_TOKENS_POR_VUELTA = env.int("ASISTENTE_TOKENS_POR_VUELTA", default=4096)
```

- **`llm()` monta la reserva** con todos los modelos de los ajustes; con un modelo concreto (`--modelo`), solo ese. Los dos comparten el cliente HTTP del proceso.
- **`agente()`** junta el LLM, las *tools* con sus *ports* y los límites; **`contexto()`**, el *adapter* de hogares y el reloj.

---

## 11. `manage.py preguntar`

```python
# asistente/management/commands/preguntar.py — hablar con los datos de un hogar desde la terminal (módulo 94)
"""manage.py preguntar "pregunta" --email … --hogar … — el agente completo: el modelo, sus tools y tus datos.

Enseña cada paso: lo que pide el modelo, lo que devuelve cada tool, y al final las vueltas, los tokens y el coste.

    uv run python manage.py preguntar "¿Cuánto gastamos en septiembre?" --email demo@example.com --hogar 1
"""

from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from asistente.application.ports.i_observador_agente import IObservadorAgente
from asistente.domain.exceptions.llm_exception import LLMException
from asistente.domain.vo.mensaje import Mensaje
from asistente.infrastructure import container
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Pregunta al asistente por los datos de un hogar y enseña cada paso del agente."

    def add_arguments(self, parser):
        parser.add_argument("pregunta")
        parser.add_argument("--email", required=True, help="Quién pregunta (sus permisos son los del agente)")
        parser.add_argument("--hogar", type=int, required=True, help="El id del hogar")
        parser.add_argument("--modelo", help="Un modelo concreto, sin reserva")
        parser.add_argument("--resultados", action="store_true", help="Enseñar lo que devuelve cada tool")

    def handle(self, *args, **o):
        usuario = Usuario.objects.filter(email__iexact=o["email"]).first()
        if usuario is None:
            raise CommandError(f"No hay ningún usuario con el email {o['email']}.")
        try:
            contexto = container.contexto(usuario.pk, o["hogar"])
        except SinPermisoException as e:
            raise CommandError(str(e)) from e
        pasos = Pasos(self, o["resultados"])
        agente = container.agente(pasos, modelo=o["modelo"])
        try:
            r = agente.responder((Mensaje.usuario(o["pregunta"]),), contexto)
        except LLMException as e:
            raise CommandError(f"El asistente no está disponible: {e}") from e
        self.stdout.write(r.texto)
        u = r.uso
        self.stdout.write(
            self.style.HTTP_INFO(
                f"  [{r.motivo} · {r.iteraciones} vueltas · {len(r.llamadas)} tool calls · {r.duracion_ms} ms · "
                f"tokens: entrada {u.entrada}{f' ({u.cache} de caché)' if u.cache else ''}, salida {u.salida} "
                f"(razonamiento {u.razonamiento}) · {f'{pasos.coste} $' if pasos.coste is not None else 'coste desconocido'}]"
            )
        )


class Pasos(IObservadorAgente):
    """Cada paso del agente, en la terminal."""

    def __init__(self, comando: BaseCommand, resultados: bool):
        self.out, self.estilo, self.resultados = comando.stdout, comando.style, resultados
        self.vuelta = 0
        self.coste = Decimal(0)  # cada vuelta, con el precio del modelo que la contestó (con reserva, pueden ser dos)

    def respuesta(self, r):
        self.vuelta += 1
        precio = container.precio(r.modelo)
        self.coste = self.coste + precio.coste(r.uso) if precio and self.coste is not None else None
        self.out.write(
            self.estilo.HTTP_INFO(
                f"vuelta {self.vuelta} · {r.modelo} · {r.duracion_ms} ms · {r.motivo} · "
                f"entrada {r.uso.entrada}, salida {r.uso.salida}"
            )
        )

    def llamada(self, llamada):
        self.out.write(f"  → {llamada.nombre} {llamada.argumentos}")

    def resultado(self, resultado, duracion_ms):
        if resultado.es_error:
            self.out.write(self.estilo.WARNING(f"  ← {resultado.nombre} ({duracion_ms} ms): {resultado.contenido}"))
        elif self.resultados:
            self.out.write(f"  ← {resultado.nombre} ({duracion_ms} ms): {resultado.contenido}")
        else:
            self.out.write(f"  ← {resultado.nombre} ({duracion_ms} ms): {len(resultado.contenido)} caracteres")
```

- **El observador de la terminal** (`Pasos`) imprime cada vuelta (modelo, duración, *tokens*) y cada *tool* (lo que pide y lo que devuelve: con `--resultados`, entero), y suma el coste de cada vuelta con el precio **del modelo que la contestó**: con la reserva, una pregunta puede tener vueltas de dos modelos.
- **Quién pregunta**: el email de un usuario y un hogar. El comando es un *adapter* de entrada como la API: el `ContextoPregunta` sale de ahí.

Las salidas de este apartado son las de los *cassettes* (`tests/management/commands/cassettes/test_preguntar/`), grabadas el 29 de octubre de 2026 con el hogar de la *fixture* `casa` de los tests (agosto, septiembre y octubre de 2026). Con tus datos, las cifras serán otras:

| Quieres | Comando |
|---|---|
| Ver exactamente estas salidas (los *cassettes*, sin red) | `uv run pytest asistente/tests/management/commands/test_preguntar.py -s` |
| Preguntar por tus datos (`manage.py seed`, con red y clave) | `uv run python manage.py preguntar "…" --email demo@example.com --hogar <id>` (el id, en `/api/v1/hogares/` o en el *admin*) |

```bash
uv run python manage.py preguntar "¿Cuánto gastamos en septiembre y en qué categoría se fue más dinero?" --email demo@example.com --hogar <id>
```

Salida del *cassette* (hogar de la *fixture* `casa`):

```text
vuelta 1 · openai/gpt-oss-120b · 1059 ms · tools · entrada 421, salida 82
  → resumen_mes {"mes":"2026-09"}
  ← resumen_mes (43 ms): 152 caracteres
vuelta 2 · openai/gpt-oss-120b · 518 ms · tools · entrada 506, salida 40
  → gasto_por_categoria {"mes":"2026-09"}
  ← gasto_por_categoria (0 ms): 348 caracteres
vuelta 3 · openai/gpt-oss-120b · 358 ms · fin · entrada 648, salida 92
En septiembre gastamos **776,59 €**. La categoría con mayor gasto fue **Supermercado**, con **461,35 €** (≈ 59 % del total).
  [fin · 3 vueltas · 2 tool calls · 1981 ms · tokens: entrada 1575, salida 214 (razonamiento 108) · 0.000364 $]
```

Tres vueltas: el modelo pidió el resumen y después el desglose, una *tool* por turno. La suma (776,59 €) y el reparto los calcula finanzas; el modelo los redacta.

```bash
uv run python manage.py preguntar "¿En qué categoría gastamos más en septiembre que en agosto?" --email demo@example.com --hogar <id> --resultados
```

Salida del *cassette* (hogar de la *fixture* `casa`):

```text
vuelta 1 · openai/gpt-oss-120b · 976 ms · tools · entrada 419, salida 176
  → gasto_por_categoria {"mes":"2026-09"}
  ← gasto_por_categoria (33 ms): {"mes":"2026-09","gastos":"776.59","categorias":[{"categoria":"Supermercado","total":"461.35","porcentaje":59.4},{"categoria":"Restaurantes","total":"102.00","porcentaje":13.1},{"categoria":"Casa","total":"92.75","porcentaje":11.9},{"categoria":"Ocio","total":"82.99","porcentaje":10.7},{"categoria":"Transporte","total":"37.50","porcentaje":4.8}]}
vuelta 2 · openai/gpt-oss-120b · 460 ms · tools · entrada 561, salida 112
  → gasto_por_categoria {"mes":"2026-08"}
  ← gasto_por_categoria (84 ms): {"mes":"2026-08","gastos":"671.35","categorias":[{"categoria":"Supermercado","total":"474.75","porcentaje":70.7},{"categoria":"Casa","total":"88.30","porcentaje":13.2},{"categoria":"Restaurantes","total":"46.80","porcentaje":7.0},{"categoria":"Transporte","total":"37.50","porcentaje":5.6},{"categoria":"Ocio","total":"24.00","porcentaje":3.6}]}
vuelta 3 · openai/gpt-oss-120b · 1073 ms · fin · entrada 703, salida 327
En septiembre gastamos **más** que en agosto en:
- **Restaurantes**: 102,00 € (vs 46,80 € en agosto)  
- **Casa**: 92,75 € (vs 88,30 € en agosto)  
- **Ocio**: 82,99 € (vs 24,00 € en agosto)  
En las demás categorías (Supermercado y Transporte) el gasto fue menor o igual.
  [fin · 3 vueltas · 2 tool calls · 2629 ms · tokens: entrada 1683, salida 615 (razonamiento 446) · 0.000621 $]
```

Aquí sí hay que comparar, y lo hace el modelo con los dos resultados delante (correcto: Restaurantes +55,20 €, Ocio +58,99 €, Casa +4,45 €; Supermercado bajó). 446 *tokens* de razonamiento para esa comparación: casi tres cuartas partes de la salida.

```bash
uv run python manage.py preguntar "Dame el resumen de diciembre de 2026" --email demo@example.com --hogar <id>
```

Salida del *cassette* (hogar de la *fixture* `casa`):

```text
vuelta 1 · openai/gpt-oss-120b · 728 ms · tools · entrada 416, salida 65
  → resumen_mes {"mes":"2026-12"}
  ← resumen_mes (0 ms): {"error": "El mes 2026-12 todavía no ha empezado (hoy es 2026-10-29). Pide un mes hasta 2026-10."}
vuelta 2 · openai/gpt-oss-120b · 738 ms · fin · entrada 485, salida 125
Lo siento, todavía no hay datos para diciembre de 2026 (aún no ha empezado el mes). ¿Te gustaría el resumen de octubre de 2026 o de algún mes anterior?
  [fin · 2 vueltas · 1 tool calls · 1467 ms · tokens: entrada 901, salida 190 (razonamiento 110) · 0.000249 $]
```

El error de la *tool* (escrito para el modelo) vuelve como resultado y el modelo se lo explica al usuario con sus palabras, y le ofrece lo que sí hay.

---

## 12. Los tests

### 12.1 El bucle, sin red ni base de datos

Un `Mundo` con los *fakes* (como en finanzas o usuarios, módulo 88) y un cronómetro que avanza cuando el test lo dice:

```python
# asistente/tests/fakes/mundo.py — un hogar, quien pregunta y el agente con fakes (módulo 94)
from datetime import UTC, date, datetime

from asistente.application.agent.agente import Agente
from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.agent.limites import Limites
from asistente.application.tools.gasto_por_categoria_tool import GastoPorCategoriaTool
from asistente.application.tools.resumen_mes_tool import ResumenMesTool
from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario
from asistente.tests.fakes.consultas_de_finanzas_fake import ConsultasDeFinanzasFake
from asistente.tests.fakes.llm_fake import LLMFake
from asistente.tests.fakes.membresias_fake import MembresiasFake
from core.domain.vo.mes import Mes
from core.tests.fakes.reloj_fake import RelojFake

HOY = date(2026, 10, 29)
ANA, HOGAR = 7, 3
CASA = HogarDelUsuario(id=HOGAR, nombre="Casa de Ana y Luis", moneda="EUR", zona_horaria="Europe/Madrid", rol="admin")
SEPTIEMBRE, OCTUBRE = Mes(2026, 9), Mes(2026, 10)


class Cronometro:
    """Un reloj de segundos que avanza solo cuando el test lo dice (o un tanto por cada lectura)."""

    def __init__(self, paso: float = 0.0):
        self.segundos, self.paso = 0.0, paso

    def __call__(self) -> float:
        self.segundos += self.paso
        return self.segundos


def contexto(hogar: HogarDelUsuario = CASA, ahora: datetime | None = None) -> ContextoPregunta:
    reloj = RelojFake(HOY, ahora or datetime(2026, 10, 29, 10, 0, tzinfo=UTC))
    return ContextoPregunta.abrir(
        usuario_id=ANA, hogar_id=hogar.id, membresias=MembresiasFake({(ANA, hogar.id): hogar}), reloj=reloj
    )


class Mundo:
    def __init__(self):
        self.finanzas = ConsultasDeFinanzasFake()
        self.cronometro = Cronometro()

    def tools(self):
        return [ResumenMesTool(finanzas=self.finanzas), GastoPorCategoriaTool(finanzas=self.finanzas)]

    def agente(self, guion: list, limites: Limites | None = None, tools=None) -> tuple[Agente, LLMFake]:
        llm = LLMFake(guion)
        agente = Agente(llm=llm, tools=tools or self.tools(), limites=limites, cronometro=self.cronometro)
        return agente, llm
```

Los tests del bucle lo reciben como *fixture*:

```python
# backend/asistente/tests/application/conftest.py
import pytest

from asistente.tests.fakes.mundo import Mundo


@pytest.fixture
def mundo():
    return Mundo()
```

Una *fixture* por test: cada uno empieza con un `Mundo` limpio (un *fake* de finanzas vacío y el cronómetro a cero). Va en `tests/application/conftest.py` porque es de los tests sin base de datos (los del bucle y de las *tools*).

```python
# asistente/tests/fakes/consultas_de_finanzas_fake.py — IConsultasDeFinanzas en memoria (módulos 94 y 95)
from decimal import Decimal

from asistente.application.ports.i_consultas_de_finanzas import IConsultasDeFinanzas
from asistente.domain.read_models.gasto_de_categoria import GastoDeCategoria
from asistente.domain.read_models.resumen_del_mes import ResumenDelMes
from core.domain.enums.rol import Rol
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from core.domain.vo.mes import Mes


def resumen(mes: Mes, gastos="0", ingresos="0", categorias=(), num=0, anterior="0", pendientes=0) -> ResumenDelMes:
    gastos, ingresos, anterior = Decimal(gastos), Decimal(ingresos), Decimal(anterior)
    total = gastos or Decimal(1)
    return ResumenDelMes(
        mes=mes,
        gastos=gastos,
        ingresos=ingresos,
        balance=ingresos - gastos,
        num_movimientos=num,
        gastos_mes_anterior=anterior,
        variacion=round((gastos - anterior) * 100 / anterior, 1) if anterior else None,
        por_categoria=tuple(
            GastoDeCategoria(nombre, Decimal(t), round(Decimal(t) * 100 / total, 1)) for nombre, t in categorias
        ),
        pendientes_revision=pendientes,
    )


class ConsultasDeFinanzasFake(IConsultasDeFinanzas):
    """Los resúmenes de cada (hogar, mes); un mes sin datos, a cero. Como los use cases de verdad, exige LECTOR y
    apunta cada consulta (con su actor) para que los tests vean qué se pidió y en nombre de quién."""

    def __init__(self, resumenes: dict[tuple[int, Mes], ResumenDelMes] | None = None):
        self.resumenes = dict(resumenes or {})
        self.consultas: list[tuple] = []

    def resumen_del_mes(self, actor, hogar_id, mes):
        actor.exigir(Rol.LECTOR)
        self.consultas.append(("resumen_del_mes", actor, hogar_id, mes))
        if actor.usuario_id is None:
            raise SinPermisoException()
        return self.resumenes.get((hogar_id, mes)) or resumen(mes)
```

```python
# asistente/tests/fakes/membresias_fake.py — IMembresias en memoria (módulo 94)
from asistente.application.ports.i_membresias import IMembresias
from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario


class MembresiasFake(IMembresias):
    """{(usuario_id, hogar_id): HogarDelUsuario}: si la pareja no está, no es miembro."""

    def __init__(self, hogares: dict[tuple[int, int], HogarDelUsuario] | None = None):
        self.hogares = dict(hogares or {})

    def hogar_de(self, usuario_id, hogar_id):
        return self.hogares.get((usuario_id, hogar_id))
```

```python
# backend/asistente/tests/application/agent/test_agente.py
"""Módulo 94: el agent loop con un LLMFake y tools de verdad sobre fakes (sin red ni base de datos)."""

import json
import logging

import pytest

from asistente.application.agent.agente import BLOQUEADA, SIN_TERMINAR, Agente
from asistente.application.agent.limites import Limites
from asistente.application.ports.i_observador_agente import IObservadorAgente
from asistente.application.tools.sin_argumentos import SinArgumentos
from asistente.application.tools.tool import Tool
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.enums.motivo_parada import MotivoParada
from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.uso import Uso
from asistente.tests.fakes.consultas_de_finanzas_fake import resumen
from asistente.tests.fakes.llm_fake import LLMFake
from asistente.tests.fakes.mundo import HOGAR, SEPTIEMBRE, contexto
from core.domain.exceptions.sin_permiso_exception import SinPermisoException

PREGUNTA = (Mensaje.usuario("¿Cuánto gastamos en septiembre?"),)


def contenido(resultado) -> dict:
    return json.loads(resultado.contenido)


def test_pide_una_tool_la_ejecuta_y_contesta(mundo):
    mundo.finanzas.resumenes[(HOGAR, SEPTIEMBRE)] = resumen(SEPTIEMBRE, gastos="812.40", ingresos="2100", num=31)
    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes", mes="2026-09"), LLMFake.responder("Gastasteis 812,40 €.")]
    )

    r = agente.responder(PREGUNTA, contexto())

    assert (r.texto, r.motivo, r.iteraciones) == ("Gastasteis 812,40 €.", MotivoParada.FIN, 2)
    assert [ll.nombre for ll in r.llamadas] == ["resumen_mes"]
    assert r.uso == Uso(200, 30)  # la suma de las dos vueltas
    # Lo que se añade a la conversación: el turno con la tool call, su resultado y la respuesta
    pedir, resultados, respuesta = r.nuevos
    assert pedir.llamadas[0].nombre == "resumen_mes"
    assert contenido(resultados.resultados[0]) == {
        "mes": "2026-09",
        "gastos": "812.40",
        "ingresos": "2100.00",
        "balance": "1287.60",
        "movimientos": 31,
        "gastos_mes_anterior": "0.00",
        "variacion_gastos_pct": None,
    }
    assert resultados.resultados[0].llamada_id == "fake-0"
    assert respuesta.texto == "Gastasteis 812,40 €."
    # La segunda vuelta lleva la pregunta, el turno del modelo y el resultado: el historial COMPLETO
    assert [m.rol for m in llm.peticiones[1].mensajes] == [RolMensaje.USUARIO, RolMensaje.MODELO, RolMensaje.TOOL]
    assert "Hoy es 2026-10-29" in llm.peticiones[0].sistema
    assert {t.nombre for t in llm.peticiones[0].tools} == {"resumen_mes", "gasto_por_categoria"}


def test_no_toca_el_historial_que_recibe(mundo):
    agente, _ = mundo.agente([LLMFake.llamar("resumen_mes"), LLMFake.responder("ok")])
    historial = list(PREGUNTA)
    agente.responder(tuple(historial), contexto())
    assert historial == list(PREGUNTA)


def test_las_tools_reciben_el_actor_de_la_sesion_limitado_a_lector(mundo):
    agente, _ = mundo.agente([LLMFake.llamar("resumen_mes"), LLMFake.responder("ok")])
    agente.responder(PREGUNTA, contexto())
    _, actor, hogar_id, mes = mundo.finanzas.consultas[0]
    assert (actor.usuario_id, actor.rol, hogar_id, str(mes)) == (7, "lector", HOGAR, "2026-10")


def test_varias_tool_calls_en_un_turno_vuelven_juntas_y_con_su_id(mundo):
    agente, llm = mundo.agente(
        [
            LLMFake.llamadas(("gasto_por_categoria", {"mes": "2026-08"}), ("gasto_por_categoria", {"mes": "2026-09"})),
            LLMFake.responder("Subió el ocio."),
        ]
    )
    r = agente.responder(PREGUNTA, contexto())
    (resultados,) = [m for m in r.nuevos if m.rol == RolMensaje.TOOL]
    assert [x.llamada_id for x in resultados.resultados] == ["fake-0", "fake-1"]
    assert [contenido(x)["mes"] for x in resultados.resultados] == ["2026-08", "2026-09"]
    assert len(llm.peticiones) == 2


# ── Los errores se devuelven al modelo, para que se corrija ──
@pytest.mark.parametrize(
    "llamada, error",
    [
        (
            ("resumen_del_mes", {}),
            "La tool 'resumen_del_mes' no existe. Las que hay: resumen_mes, gasto_por_categoria.",
        ),
        (
            ("resumen_mes", {"mes": "septiembre"}),
            "Argumentos no válidos para resumen_mes: mes: Value error, «septiembre» no es un mes: usa AAAA-MM, por ejemplo 2026-09",
        ),
        (("resumen_mes", '{"mes": 2026-09}'), "Argumentos no válidos para resumen_mes: argumentos: Invalid JSON"),
        (
            ("resumen_mes", {"hogar_id": 2}),
            "Argumentos no válidos para resumen_mes: hogar_id: Extra inputs are not permitted",
        ),
        (
            ("resumen_mes", {"mes": "2026-11"}),
            "El mes 2026-11 todavía no ha empezado (hoy es 2026-10-29). Pide un mes hasta 2026-10.",
        ),
    ],
)
def test_un_error_es_un_resultado_y_el_modelo_sigue(mundo, llamada, error):
    agente, llm = mundo.agente([LLMFake.llamadas(llamada), LLMFake.responder("Perdona, ¿qué mes?")])

    r = agente.responder(PREGUNTA, contexto())

    resultado = r.nuevos[1].resultados[0]
    assert resultado.es_error
    assert contenido(resultado)["error"].startswith(error)
    assert (r.motivo, r.texto) == (MotivoParada.FIN, "Perdona, ¿qué mes?")
    assert llm.peticiones[1].mensajes[-1].resultados[0].es_error  # el modelo lo lee


class Rota(Tool):
    nombre, descripcion = "rota", "Una tool con un bug."

    def ejecutar(self, contexto, args):
        return {"media": 1 / 0}


def test_una_regla_de_la_app_llega_al_modelo_con_su_mensaje(mundo):
    class Prohibida(Tool):
        nombre, descripcion = "prohibida", "Choca con un permiso."

        def ejecutar(self, contexto, args):
            raise SinPermisoException()

    agente, _ = mundo.agente([LLMFake.llamar("prohibida"), LLMFake.responder("No puedo.")], tools=[Prohibida()])
    r = agente.responder(PREGUNTA, contexto())
    assert contenido(r.nuevos[1].resultados[0]) == {"error": "Tu rol en este hogar no permite esta acción."}


def test_un_bug_en_una_tool_va_al_log_y_al_modelo_sin_detalles(mundo, caplog):
    agente, _ = mundo.agente([LLMFake.llamar("rota"), LLMFake.responder("Ha fallado.")], tools=[Rota()])

    with caplog.at_level(logging.ERROR):
        r = agente.responder(PREGUNTA, contexto())

    error = contenido(r.nuevos[1].resultados[0])["error"]
    assert error == "Error interno en rota. No la reintentes: explica al usuario que ha fallado."
    assert "ZeroDivisionError" not in error
    assert "Error en la tool rota: ZeroDivisionError" in caplog.text  # al log, la tool y el tipo de error
    assert 'return {"media": 1 / 0}' in caplog.text  # y dónde: las líneas del traceback


def test_al_log_no_van_los_argumentos_ni_el_mensaje_del_error(mundo, caplog):
    """Los argumentos son datos del hogar (un concepto, un importe), y el mensaje de una excepción los puede citar."""

    class Indiscreta(Tool):
        nombre, descripcion = "indiscreta", "Un bug que cita sus argumentos."

        class Argumentos(SinArgumentos):
            concepto: str

        def ejecutar(self, contexto, args):
            raise KeyError(f"no encuentro {args.concepto}")

    agente, _ = mundo.agente(
        [LLMFake.llamar("indiscreta", concepto="Consulta psiquiatra 120 €"), LLMFake.responder("Ha fallado.")],
        tools=[Indiscreta()],
    )
    with caplog.at_level(logging.ERROR):
        agente.responder(PREGUNTA, contexto())

    assert "Error en la tool indiscreta: KeyError" in caplog.text
    assert "psiquiatra" not in caplog.text


# ── Las guardas ──
def test_la_misma_llamada_con_los_mismos_argumentos_no_se_repite(mundo):
    agente, _ = mundo.agente(
        [
            LLMFake.llamar("resumen_mes", mes="2026-09"),
            LLMFake.llamadas(("resumen_mes", '{ "mes" : "2026-09" }')),  # el mismo JSON, escrito de otra forma
            LLMFake.responder("812,40 €."),
        ]
    )
    r = agente.responder(PREGUNTA, contexto())
    repetida = r.nuevos[3].resultados[0]
    assert repetida.es_error and "Ya has llamado a resumen_mes con estos mismos argumentos" in repetida.contenido
    assert len(mundo.finanzas.consultas) == 1  # la segunda no llegó a finanzas


def test_cuota_por_tool(mundo):
    meses = [f"2026-0{m}" for m in range(1, 7)]
    guion = [LLMFake.llamadas(*(("resumen_mes", {"mes": m}) for m in meses)), LLMFake.responder("Ya está.")]
    agente, _ = mundo.agente(guion)

    r = agente.responder(PREGUNTA, contexto())

    errores = [x for x in r.nuevos[1].resultados if x.es_error]
    assert len(errores) == 2  # max_llamadas = 4
    assert "Ya has llamado a resumen_mes 4 veces en esta pregunta, el máximo" in errores[0].contenido
    assert len(mundo.finanzas.consultas) == 4


def test_la_ultima_vuelta_va_sin_tools_y_si_aun_asi_las_pide_no_se_ejecutan(mundo):
    meses = ["2026-05", "2026-06", "2026-07"]
    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes", mes=m) for m in meses], limites=Limites(max_iteraciones=3)
    )

    r = agente.responder(PREGUNTA, contexto())

    assert [p.usar_tools for p in llm.peticiones] == [True, True, False]
    assert (r.motivo, r.texto, r.iteraciones) == (MotivoParada.LIMITE_ITERACIONES, SIN_TERMINAR, 3)
    assert len(mundo.finanzas.consultas) == 2  # la tercera no se ejecutó
    # Sin turnos con tool calls sin resultado al final: el siguiente turno de la conversación sería un 400
    assert r.nuevos[-1] == Mensaje.modelo(texto=SIN_TERMINAR)
    assert len(r.llamadas) == 3  # pero quedan apuntadas (métricas)


def test_cada_vuelta_lleva_su_tope_de_salida(mundo):
    """Las demás guardas se miran ENTRE vueltas: lo que escribe el modelo en una la acota max_tokens."""
    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes"), LLMFake.responder("0 €.")], limites=Limites(max_tokens_por_vuelta=4096)
    )
    agente.responder(PREGUNTA, contexto())
    assert [p.max_tokens for p in llm.peticiones] == [4096, 4096]


def test_si_en_la_ultima_vuelta_el_proveedor_rechaza_la_tool_es_sin_terminar(mundo):
    """Groq no deja escribir una tool call con tool_choice "none": responde un 400 (ToolNoPermitidaException). Es la
    misma situación que la de arriba, y termina igual."""
    from asistente.domain.exceptions.tool_no_permitida_exception import ToolNoPermitidaException

    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes", mes="2026-05"), ToolNoPermitidaException("400 tool_use_failed")],
        limites=Limites(max_iteraciones=2),
    )
    r = agente.responder(PREGUNTA, contexto())
    assert (r.motivo, r.texto, r.iteraciones) == (MotivoParada.LIMITE_ITERACIONES, SIN_TERMINAR, 2)
    assert r.nuevos[-1] == Mensaje.modelo(texto=SIN_TERMINAR)


def test_si_se_acaba_el_tiempo_la_siguiente_vuelta_es_la_ultima(mundo):
    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes"), LLMFake.responder("Con lo que tengo: 0 €.")], limites=Limites(segundos=60)
    )
    original = mundo.finanzas.resumen_del_mes

    def lenta(*args):  # la primera tool tarda 61 s
        mundo.cronometro.segundos += 61
        return original(*args)

    mundo.finanzas.resumen_del_mes = lenta
    r = agente.responder(PREGUNTA, contexto())

    assert [p.usar_tools for p in llm.peticiones] == [True, False]
    assert (r.motivo, r.texto, r.duracion_ms) == (MotivoParada.FIN, "Con lo que tengo: 0 €.", 61000)


def caro(nombre, **args):
    """Una vuelta que pide una tool y gasta 2.800 tokens (2.500 de entrada y 300 de salida)."""
    r = LLMFake.llamar(nombre, **args)
    return RespuestaLLM(r.mensaje, r.motivo, Uso(2500, 300), r.modelo)


def test_pasado_el_presupuesto_de_tokens_la_siguiente_vuelta_es_la_ultima(mundo):
    guion = [
        caro("resumen_mes", mes="2026-08"),
        caro("resumen_mes", mes="2026-09"),
        LLMFake.responder("Con lo que tengo…"),
    ]
    agente, llm = mundo.agente(guion, limites=Limites(max_tokens_por_pregunta=5000))

    r = agente.responder(PREGUNTA, contexto())

    # 2.800 tras la primera vuelta (sigue), 5.600 tras la segunda (se pasa): la tercera, sin tools
    assert [p.usar_tools for p in llm.peticiones] == [True, True, False]
    assert (r.motivo, r.uso.total) == (MotivoParada.FIN, 5720)


def test_sin_presupuesto_no_hay_limite_de_tokens(mundo):
    agente, llm = mundo.agente([caro("resumen_mes"), LLMFake.responder("ok")])
    agente.responder(PREGUNTA, contexto())
    assert [p.usar_tools for p in llm.peticiones] == [True, True]


def test_un_resultado_enorme_se_recorta_con_un_aviso(mundo):
    class Enorme(Tool):
        nombre, descripcion = "enorme", "Devuelve mucho."

        def ejecutar(self, contexto, args):
            return {"filas": ["x" * 100] * 100}

    agente, _ = mundo.agente([LLMFake.llamar("enorme"), LLMFake.responder("ok")], tools=[Enorme()])
    r = agente.responder(PREGUNTA, contexto())
    texto = r.nuevos[1].resultados[0].contenido
    recortado = json.loads(texto)
    assert recortado["recortado"] is True
    assert "solo ves el principio" in recortado["aviso"]
    assert recortado["inicio"].startswith('{"filas":["xxx')
    # Las comillas del principio se escapan dentro del JSON del aviso: lo que lee el modelo sigue cabiendo
    assert len(json.dumps(recortado["inicio"], ensure_ascii=False)) - 2 <= 6000 < len(recortado["inicio"]) + 300
    assert len(texto) <= 6000 + 200


# ── Cómo termina ──
def test_respuesta_bloqueada(mundo):
    bloqueada = RespuestaLLM(Mensaje.modelo(), MotivoFin.BLOQUEADA)
    agente, _ = mundo.agente([bloqueada])
    r = agente.responder(PREGUNTA, contexto())
    assert (r.motivo, r.texto, r.nuevos) == (MotivoParada.BLOQUEADA, BLOQUEADA, (Mensaje.modelo(texto=BLOQUEADA),))


def test_respuesta_cortada(mundo):
    cortada = RespuestaLLM(Mensaje.modelo(texto="Gastasteis 81"), MotivoFin.LIMITE_TOKENS)
    agente, _ = mundo.agente([cortada])
    r = agente.responder(PREGUNTA, contexto())
    assert (r.motivo, r.texto) == (MotivoParada.RESPUESTA_CORTADA, "Gastasteis 81")


def test_el_observador_ve_cada_paso(mundo):
    pasos = []

    class Apuntador(IObservadorAgente):
        def respuesta(self, respuesta):
            pasos.append(("respuesta", respuesta.motivo))

        def llamada(self, llamada):
            pasos.append(("llamada", llamada.nombre))

        def resultado(self, resultado, duracion_ms):
            pasos.append(("resultado", resultado.es_error))

    llm = LLMFake([LLMFake.llamar("resumen_mes"), LLMFake.responder("ok")])
    Agente(llm=llm, tools=mundo.tools(), observador=Apuntador()).responder(PREGUNTA, contexto())

    assert pasos == [("respuesta", "tools"), ("llamada", "resumen_mes"), ("resultado", False), ("respuesta", "fin")]


def test_una_linea_de_log_por_pregunta_sin_la_pregunta(mundo, caplog):
    agente, _ = mundo.agente([LLMFake.llamar("resumen_mes"), LLMFake.responder("812 €")])

    with caplog.at_level(logging.INFO, logger="asistente.application.agent.agente"):
        agente.responder(PREGUNTA, contexto())

    (registro,) = caplog.records
    assert registro.getMessage() == "Pregunta respondida: fin en 2 vueltas y 0 ms"
    assert registro.asistente == {
        "usuario_id": 7,
        "hogar_id": 3,
        "motivo": "fin",
        "iteraciones": 2,
        "tools": ["resumen_mes"],
        "modelos": ["fake"],
        "tokens_entrada": 200,
        "tokens_salida": 30,
        "tokens_razonamiento": 0,
        "tokens_cache": 0,
        "duracion_ms": 0,
    }
    assert "Cuánto" not in str(registro.__dict__)  # ni la pregunta ni la respuesta


def test_los_limites_tienen_sentido():
    with pytest.raises(ValueError, match="al menos 2 iteraciones"):
        Limites(max_iteraciones=1)


def test_el_modelo_de_cada_vuelta_queda_apuntado(mundo):
    agente, _ = mundo.agente([LLMFake.llamar("resumen_mes"), LLMFake.responder("ok", modelo="openai/gpt-oss-20b")])
    r = agente.responder(PREGUNTA, contexto())
    assert r.modelos == ("fake", "openai/gpt-oss-20b")


def test_la_declaracion_de_las_tools_que_ve_el_modelo(mundo):
    _, llm = mundo.agente([LLMFake.responder("hola")])
    agente = Agente(llm=llm, tools=mundo.tools())
    agente.responder(PREGUNTA, contexto())
    (resumen_mes, _) = llm.peticiones[0].tools
    assert resumen_mes.parametros == {
        "additionalProperties": False,
        "properties": {
            "mes": {
                "description": "AAAA-MM, por ejemplo 2026-09. Si no lo envías: el mes en curso del hogar.",
                "type": "string",
            }
        },
        "type": "object",
    }
```

```python
# backend/asistente/tests/application/agent/test_contexto_pregunta.py
"""Módulo 94: el contexto de una pregunta sale de la sesión, nunca del modelo."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.tests.fakes.membresias_fake import MembresiasFake
from asistente.tests.fakes.mundo import ANA, CASA, HOY, contexto
from core.domain.exceptions.sin_permiso_exception import SinPermisoException
from core.tests.fakes.reloj_fake import RelojFake


def test_quien_no_es_miembro_no_pregunta_por_ese_hogar():
    with pytest.raises(SinPermisoException, match="El hogar no existe o no eres miembro"):
        ContextoPregunta.abrir(usuario_id=99, hogar_id=CASA.id, membresias=MembresiasFake(), reloj=RelojFake(HOY))


@pytest.mark.parametrize("rol", ["admin", "miembro", "lector"])
def test_el_agente_solo_lee_aunque_seas_administrador(rol):
    c = contexto(replace(CASA, rol=rol))
    assert (c.actor.usuario_id, c.actor.rol) == (ANA, "lector")


def test_hoy_es_el_del_hogar_no_el_del_servidor():
    # 31 de octubre, 23:30 UTC: en Madrid ya es 1 de noviembre; en Nueva York, todavía 31
    tarde = datetime(2026, 10, 31, 23, 30, tzinfo=UTC)
    assert str(contexto(ahora=tarde).hoy) == "2026-11-01"
    assert str(contexto(replace(CASA, zona_horaria="America/New_York"), ahora=tarde).hoy) == "2026-10-31"
```

```python
# backend/asistente/tests/application/tools/test_tool.py
"""Módulo 94: qué ve el modelo de una tool y cómo se valida lo que manda."""

import pytest
from pydantic import Field

from asistente.application.tools.sin_argumentos import SinArgumentos
from asistente.application.tools.tool import Tool
from asistente.domain.exceptions.tool_exception import ToolException


class Args(SinArgumentos):
    """Esta descripción no viaja: es para quien lee el código."""

    texto: str = Field(max_length=10, description="Lo que se busca")
    limite: int = Field(5, ge=1, le=20)
    categoria: str | None = Field(None, description="Opcional")


class Buscar(Tool):
    nombre, descripcion, Argumentos = "buscar", "Busca.", Args

    def ejecutar(self, contexto, args):
        return {}


def test_la_declaracion_sin_titulos_ni_docstring():
    d = Buscar().declaracion()
    assert (d.nombre, d.descripcion) == ("buscar", "Busca.")
    assert d.parametros == {
        "additionalProperties": False,
        "properties": {
            "texto": {"description": "Lo que se busca", "maxLength": 10, "type": "string"},
            "limite": {"default": 5, "maximum": 20, "minimum": 1, "type": "integer"},
            "categoria": {"description": "Opcional", "type": "string"},  # sin anyOf [string, null] ni default null
        },
        "required": ["texto"],
        "type": "object",
    }


def test_valida_y_aplica_los_valores_por_defecto():
    assert Buscar().validar('{"texto": "luz"}') == Args(texto="luz", limite=5)
    assert Buscar().validar('{"texto": "luz", "categoria": null}').categoria is None  # un null sigue valiendo


def test_sin_argumentos_es_un_objeto_vacio():
    class Hoy(Tool):
        nombre, descripcion = "hoy", "Sin argumentos."

        def ejecutar(self, contexto, args):
            return {}

    assert Hoy().validar("") == SinArgumentos()  # algunos modelos mandan "" en vez de "{}"
    assert Hoy().declaracion().parametros == {"additionalProperties": False, "properties": {}, "type": "object"}


@pytest.mark.parametrize(
    "argumentos, error",
    [
        ("{}", "texto: Field required"),
        ('{"texto": "luz", "limite": 50}', "limite: Input should be less than or equal to 20"),
        ('{"texto": "muy largo de verdad"}', "texto: String should have at most 10 characters"),
        ('{"texto": "luz", "hogar_id": 2}', "hogar_id: Extra inputs are not permitted"),
        ("[1, 2]", "argumentos: Input should be an object"),
    ],
)
def test_los_errores_en_una_linea_para_el_modelo(argumentos, error):
    with pytest.raises(ToolException, match=f"^Argumentos no válidos para buscar: {error}"):
        Buscar().validar(argumentos)
```

```python
# backend/asistente/tests/application/tools/test_resumen_mes_tool.py
"""Módulo 94: resumen_mes, sobre el fake de finanzas."""

import pytest

from asistente.application.tools.resumen_mes_tool import ResumenMesArgumentos, ResumenMesTool
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.tests.fakes.consultas_de_finanzas_fake import ConsultasDeFinanzasFake, resumen
from asistente.tests.fakes.mundo import HOGAR, OCTUBRE, SEPTIEMBRE, contexto


@pytest.fixture
def finanzas():
    return ConsultasDeFinanzasFake(
        {
            (HOGAR, SEPTIEMBRE): resumen(SEPTIEMBRE, gastos="1116", ingresos="2100", num=40, anterior="1240"),
            (HOGAR, OCTUBRE): resumen(OCTUBRE, gastos="642.15", num=22, anterior="1116", pendientes=3),
        }
    )


def test_un_mes_cerrado(finanzas):
    r = ResumenMesTool(finanzas=finanzas).ejecutar(contexto(), ResumenMesArgumentos(mes="2026-09"))
    assert r == {
        "mes": "2026-09",
        "gastos": "1116.00",
        "ingresos": "2100.00",
        "balance": "984.00",
        "movimientos": 40,
        "gastos_mes_anterior": "1240.00",
        "variacion_gastos_pct": -10.0,
    }


def test_sin_mes_el_mes_en_curso_del_hogar_y_avisa_de_que_no_ha_terminado(finanzas):
    r = ResumenMesTool(finanzas=finanzas).ejecutar(contexto(), ResumenMesArgumentos())
    assert (r["mes"], r["mes_en_curso"], r["movimientos_sin_revisar"]) == ("2026-10", "hasta el día 29", 3)


def test_un_mes_futuro_es_un_error_que_dice_que_hacer(finanzas):
    with pytest.raises(ToolException, match="El mes 2027-01 todavía no ha empezado"):
        ResumenMesTool(finanzas=finanzas).ejecutar(contexto(), ResumenMesArgumentos(mes="2027-01"))
    assert finanzas.consultas == []
```

```python
# backend/asistente/tests/application/tools/test_gasto_por_categoria_tool.py
"""Módulo 94: gasto_por_categoria, sobre el fake de finanzas."""

from asistente.application.tools.gasto_por_categoria_tool import GastoPorCategoriaArgumentos, GastoPorCategoriaTool
from asistente.tests.fakes.consultas_de_finanzas_fake import ConsultasDeFinanzasFake, resumen
from asistente.tests.fakes.mundo import HOGAR, SEPTIEMBRE, contexto


def test_las_categorias_de_mayor_a_menor_con_su_porcentaje():
    finanzas = ConsultasDeFinanzasFake(
        {(HOGAR, SEPTIEMBRE): resumen(SEPTIEMBRE, gastos="1000", categorias=[("Supermercado", "600"), ("Ocio", "400")])}
    )
    r = GastoPorCategoriaTool(finanzas=finanzas).ejecutar(contexto(), GastoPorCategoriaArgumentos(mes="2026-09"))
    assert r == {
        "mes": "2026-09",
        "gastos": "1000.00",
        "categorias": [
            {"categoria": "Supermercado", "total": "600.00", "porcentaje": 60.0},
            {"categoria": "Ocio", "total": "400.00", "porcentaje": 40.0},
        ],
    }
```

- **Cada guarda tiene su test**, y cada test mira **lo que le llegó al modelo** (`llm.peticiones`): que la última vuelta va sin *tools*, que el error vuelve como resultado con su id, que el historial lleva la pregunta, el turno y el resultado.
- **El tiempo sin dormir**: el `Cronometro` del `Mundo` se adelanta 61 s dentro de una *tool*; el test tarda milisegundos.

### 12.2 Los *anti-corruption layers*: el *adapter* y su *fake*, los mismos tests

Con la *fixture* `casa` (en `asistente/tests/conftest.py`): un hogar con tres meses de datos **fijos**, que es también lo que hace que las peticiones al modelo sean idénticas a las de los *cassettes*. Lo que el módulo añade a ese `conftest.py` (la *fixture* y, para el `429` del §12.3, un filtro que quita el id de la organización de las respuestas grabadas):

```diff
diff --git a/backend/asistente/tests/conftest.py b/backend/asistente/tests/conftest.py
--- a/backend/asistente/tests/conftest.py
+++ b/backend/asistente/tests/conftest.py
@@ -11,7 +11,13 @@ lo dice en vez de reproducir una respuesta a otra pregunta.
 import logging
 import os
+import re
+from datetime import date
+from decimal import Decimal
 
 import pytest
 
+from conftest import CategoriaFactory, CuentaFactory, HogarFactory, MembresiaFactory, MovimientoFactory, UsuarioFactory
+from finanzas.models import Comercio
+
 logging.getLogger("vcr").setLevel(logging.WARNING)  # en INFO, una línea (con el cuerpo entero) por petición
 
@@ -21,5 +27,5 @@ def vcr_config():
     return {
         "filter_headers": ["authorization", "cookie"],
-        "before_record_response": _sin_cookies,
+        "before_record_response": _limpiar_respuesta,
         "match_on": ["method", "scheme", "host", "path", "query", "body"],
         "decode_compressed_response": True,
@@ -27,7 +33,12 @@ def vcr_config():
 
 
-def _sin_cookies(respuesta: dict) -> dict:
+def _limpiar_respuesta(respuesta: dict) -> dict:
     respuesta["headers"].pop("set-cookie", None)  # la cookie de Cloudflare: ni sirve ni tiene que estar en el repo
     respuesta["headers"].pop("Set-Cookie", None)
+    cuerpo = respuesta["body"].get("string")
+    if isinstance(cuerpo, bytes):  # el id de la organización de Groq (sale en los 429): no es de nadie más
+        respuesta["body"]["string"] = re.sub(rb"org_[0-9a-z]+", b"org_...", cuerpo)
+    elif isinstance(cuerpo, str):
+        respuesta["body"]["string"] = re.sub(r"org_[0-9a-z]+", "org_...", cuerpo)
     return respuesta
 
@@ -39,2 +50,57 @@ def clave(settings):
     settings.ASISTENTE_BASE_URL = "https://api.groq.com/openai/v1"
     settings.ASISTENTE_MODELO = "openai/gpt-oss-120b"
+
+
+@pytest.fixture
+def casa(db):
+    """Un hogar con tres meses de datos FIJOS (agosto, septiembre y octubre de 2026, hasta el 29): los resultados de
+    las tools salen siempre iguales, y por eso la petición al LLM coincide byte a byte con la del cassette."""
+    ana = UsuarioFactory(email="ana@example.com", nombre="Ana")
+    hogar = HogarFactory(nombre="Casa de Ana y Luis")
+    MembresiaFactory(hogar=hogar, usuario=ana, rol="admin")
+    cuenta = CuentaFactory(hogar=hogar, nombre="Cuenta común")
+    super_ = CategoriaFactory(hogar=hogar, nombre="Supermercado")
+    restaurantes = CategoriaFactory(hogar=hogar, nombre="Restaurantes")
+    ocio = CategoriaFactory(hogar=hogar, nombre="Ocio")
+    casa_ = CategoriaFactory(hogar=hogar, nombre="Casa")
+    luz = CategoriaFactory(hogar=hogar, nombre="Luz", padre=casa_)
+    transporte = CategoriaFactory(hogar=hogar, nombre="Transporte")
+    nomina = CategoriaFactory(hogar=hogar, nombre="Nómina")
+    nombres = ("Mercadona", "Lidl", "Bar Manolo", "Netflix", "Renfe")
+    comercios = {n: Comercio.objects.create(hogar=hogar, nombre=n) for n in nombres}
+
+    def mov(fecha, importe, concepto, categoria, comercio=None):
+        MovimientoFactory(
+            cuenta=cuenta,
+            fecha=date.fromisoformat(fecha),
+            importe=Decimal(importe),
+            concepto=concepto,
+            categoria=categoria,
+            comercio=comercios.get(comercio),
+        )
+
+    for mes in ("08", "09", "10"):
+        mov(f"2026-{mes}-01", "2100.00", "Nómina", nomina)
+        mov(f"2026-{mes}-02", "-37.50", "Abono transporte", transporte, "Renfe")
+    for fecha, importe, concepto, categoria, comercio in [
+        ("2026-08-03", "-312.40", "Compra semanal", super_, "Mercadona"),
+        ("2026-08-17", "-98.15", "Compra", super_, "Mercadona"),
+        ("2026-08-10", "-64.20", "Compra", super_, "Lidl"),
+        ("2026-08-14", "-46.80", "Cena", restaurantes, "Bar Manolo"),
+        ("2026-08-22", "-24.00", "Cine", ocio, None),
+        ("2026-08-28", "-88.30", "Factura de la luz", luz, None),
+        ("2026-09-05", "-287.90", "Compra semanal", super_, "Mercadona"),
+        ("2026-09-19", "-121.35", "Compra", super_, "Mercadona"),
+        ("2026-09-12", "-52.10", "Compra", super_, "Lidl"),
+        ("2026-09-13", "-23.40", "Cena (a medias)", restaurantes, "Bar Manolo"),
+        ("2026-09-20", "-78.60", "Cumpleaños de Luis", restaurantes, None),
+        ("2026-09-15", "-17.99", "Suscripción", ocio, "Netflix"),
+        ("2026-09-26", "-65.00", "Concierto", ocio, None),
+        ("2026-09-28", "-92.75", "Factura de la luz", luz, None),
+        ("2026-10-03", "-301.25", "Compra semanal", super_, "Mercadona"),
+        ("2026-10-11", "-45.80", "Compra", super_, "Lidl"),
+        ("2026-10-18", "-31.20", "Cena", restaurantes, "Bar Manolo"),
+        ("2026-10-15", "-17.99", "Suscripción", ocio, "Netflix"),
+        ("2026-10-27", "-71.40", "Factura de la luz", luz, None),
+    ]:
+        mov(fecha, importe, concepto, categoria, comercio)
+    return ana, hogar
```

```python
# backend/asistente/tests/infrastructure/finanzas/test_consultas_en_finanzas.py
"""Módulo 94: el anti-corruption layer hacia finanzas y su fake cumplen el mismo contrato (contract tests)."""

from decimal import Decimal

import pytest

from asistente.domain.read_models.gasto_de_categoria import GastoDeCategoria
from asistente.infrastructure.finanzas.consultas_en_finanzas import ConsultasEnFinanzas
from asistente.tests.fakes.consultas_de_finanzas_fake import ConsultasDeFinanzasFake, resumen
from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from core.domain.vo.mes import Mes

SEPTIEMBRE = Mes(2026, 9)


@pytest.fixture(params=["fake", "orm"])
def finanzas(request, casa):
    ana, hogar = casa
    if request.param == "orm":
        return ConsultasEnFinanzas(), ana, hogar
    datos = resumen(
        SEPTIEMBRE,
        gastos="776.59",
        ingresos="2100.00",
        num=10,
        anterior="671.35",
        categorias=[
            ("Supermercado", "461.35"),
            ("Restaurantes", "102.00"),
            ("Casa", "92.75"),
            ("Ocio", "82.99"),
            ("Transporte", "37.50"),
        ],
    )
    return ConsultasDeFinanzasFake({(hogar.pk, SEPTIEMBRE): datos}), ana, hogar


def test_resumen_del_mes(finanzas):
    consultas, ana, hogar = finanzas
    r = consultas.resumen_del_mes(Actor(ana.pk, Rol.LECTOR), hogar.pk, SEPTIEMBRE)

    assert (r.mes, r.gastos, r.ingresos, r.balance) == (
        SEPTIEMBRE,
        Decimal("776.59"),
        Decimal("2100.00"),
        Decimal("1323.41"),
    )
    assert (r.num_movimientos, r.gastos_mes_anterior, r.variacion) == (10, Decimal("671.35"), Decimal("15.7"))
    assert r.por_categoria[:2] == (
        GastoDeCategoria("Supermercado", Decimal("461.35"), Decimal("59.4")),
        GastoDeCategoria("Restaurantes", Decimal("102.00"), Decimal("13.1")),
    )
    assert [c.categoria for c in r.por_categoria] == ["Supermercado", "Restaurantes", "Casa", "Ocio", "Transporte"]


def test_un_mes_sin_movimientos_a_cero(finanzas):
    consultas, ana, hogar = finanzas
    r = consultas.resumen_del_mes(Actor(ana.pk, Rol.LECTOR), hogar.pk, Mes(2025, 1))
    assert (r.gastos, r.num_movimientos, r.por_categoria) == (Decimal("0"), 0, ())
```

```python
# backend/asistente/tests/infrastructure/hogares/test_membresias_en_hogares.py
"""Módulo 94: el anti-corruption layer hacia hogares y su fake cumplen el mismo contrato."""

import pytest

from asistente.domain.read_models.hogar_del_usuario import HogarDelUsuario
from asistente.infrastructure.hogares.membresias_en_hogares import MembresiasEnHogares
from asistente.tests.fakes.membresias_fake import MembresiasFake


@pytest.fixture(params=["fake", "orm"])
def membresias(request, casa):
    ana, hogar = casa
    if request.param == "orm":
        return MembresiasEnHogares(), ana, hogar
    datos = HogarDelUsuario(hogar.pk, "Casa de Ana y Luis", "EUR", "Europe/Madrid", "admin")
    return MembresiasFake({(ana.pk, hogar.pk): datos}), ana, hogar


def test_el_hogar_de_un_miembro_con_su_rol(membresias):
    m, ana, hogar = membresias
    assert m.hogar_de(ana.pk, hogar.pk) == HogarDelUsuario(
        hogar.pk, "Casa de Ana y Luis", "EUR", "Europe/Madrid", "admin"
    )


def test_quien_no_es_miembro_no_lo_ve(membresias):
    m, ana, hogar = membresias
    assert m.hogar_de(ana.pk + 1000, hogar.pk) is None
    assert m.hogar_de(ana.pk, hogar.pk + 1000) is None
```

Son *contract tests* (`params=["fake", "orm"]`): el `ConsultasDeFinanzasFake` que usan los tests del bucle se comporta como el *adapter* de verdad sobre PostgreSQL. Si uno cambia y el otro no, falla.

### 12.3 La reserva

```python
# backend/asistente/tests/infrastructure/llm/test_llm_con_reserva.py
"""Módulo 94: la reserva de modelos y el circuit breaker por modelo, con LLMFake y la caché de los tests."""

import pytest

from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.domain.exceptions.peticion_llm_exception import PeticionLLMException
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.infrastructure.llm.llm_con_reserva import LLMConReserva
from asistente.tests.fakes.llm_fake import LLMFake
from core.infrastructure.cache.circuit_breaker import CircuitBreaker

PETICION = PeticionLLM(sistema="", mensajes=(Mensaje.usuario("hola"),))


def reserva(principal: list, segundo: list) -> tuple[LLMConReserva, LLMFake, LLMFake, CircuitBreaker]:
    a, b = LLMFake(principal, modelo="grande"), LLMFake(segundo, modelo="pequeño")
    circuito = CircuitBreaker("llm:grande", umbral=3, enfriamiento=120)
    return (
        LLMConReserva([(a, circuito), (b, CircuitBreaker("llm:pequeño", umbral=3, enfriamiento=120))]),
        a,
        b,
        circuito,
    )


def test_contesta_el_principal_si_puede():
    llm, _, segundo, _ = reserva([LLMFake.responder("hola", modelo="grande")], [])
    assert (llm.modelo, llm.generar(PETICION).modelo, segundo.peticiones) == ("grande", "grande", [])


def test_si_el_principal_no_esta_disponible_contesta_la_reserva():
    llm, _, _, circuito = reserva(
        [LLMNoDisponibleException("grande: 503")], [LLMFake.responder("hola", modelo="pequeño")]
    )
    assert llm.generar(PETICION).modelo == "pequeño"
    assert not circuito.abierto  # un fallo no basta para abrirlo (umbral 3)


def test_un_429_deja_fuera_al_principal_lo_que_pida_el_proveedor(monkeypatch):
    abiertos = []
    monkeypatch.setattr(CircuitBreaker, "abrir", lambda self, segundos: abiertos.append((self.clave_abierto, segundos)))
    llm, principal, _, _ = reserva(
        [LLMNoDisponibleException("grande: 429", reintentar_en=7.0)], [LLMFake.responder("hola", modelo="pequeño")]
    )
    assert llm.generar(PETICION).modelo == "pequeño"
    assert abiertos == [("cb:llm:grande:abierto", 7.0)]


def test_con_el_circuito_abierto_ni_se_intenta():
    llm, principal, _, circuito = reserva([], [LLMFake.responder("1"), LLMFake.responder("2")])
    circuito.abrir(60)
    llm.generar(PETICION)
    llm.generar(PETICION)
    assert principal.peticiones == []  # ni una: se ahorra sus reintentos y su timeout en cada pregunta


def test_tres_fallos_seguidos_abren_el_circuito():
    llm, principal, _, circuito = reserva(
        [LLMNoDisponibleException("503")] * 3, [LLMFake.responder(str(i)) for i in range(4)]
    )
    for _ in range(4):
        llm.generar(PETICION)
    assert circuito.abierto
    assert len(principal.peticiones) == 3  # la cuarta pregunta ya no lo intentó


def test_un_error_de_la_peticion_no_pasa_al_siguiente_ni_abre_el_circuito():
    llm, _, segundo, circuito = reserva([PeticionLLMException("400 schema")] * 3, [])
    for _ in range(3):
        with pytest.raises(PeticionLLMException, match="400 schema"):
            llm.generar(PETICION)
    assert segundo.peticiones == [] and not circuito.abierto


def test_una_respuesta_mal_formada_prueba_el_siguiente_sin_abrir_el_circuito():
    """El modelo escribe una tool call que el proveedor no acepta: otro modelo puede hacerlo bien, pero el servicio
    no está caído. Su circuito lo comparten todos los hogares: tres preguntas así no lo dejan fuera para todos."""
    from asistente.domain.exceptions.respuesta_mal_formada_exception import RespuestaMalFormadaException

    llm, principal, _, circuito = reserva(
        [RespuestaMalFormadaException("grande: 400 tool_use_failed")] * 3,
        [LLMFake.responder(str(i), modelo="pequeño") for i in range(3)],
    )
    for _ in range(3):
        assert llm.generar(PETICION).modelo == "pequeño"
    assert not circuito.abierto and len(principal.peticiones) == 3  # se sigue intentando: no estaba caído


def test_si_ninguno_esta_disponible_el_ultimo_error():
    llm, *_ = reserva([LLMNoDisponibleException("grande: 503")], [LLMNoDisponibleException("pequeño: 429", 30)])
    with pytest.raises(LLMNoDisponibleException, match="pequeño: 429"):
        llm.generar(PETICION)


def test_hace_falta_un_modelo():
    with pytest.raises(ValueError, match="al menos un modelo"):
        LLMConReserva([])
```

```python
# backend/asistente/tests/infrastructure/llm/test_reserva_groq.py
"""Módulo 94: la reserva de verdad. Dos preguntas grandes seguidas agotan los 8.000 tokens por minuto de gpt-oss-120b en
la capa gratuita de Groq: la segunda recibe un 429 con retry-after y la contesta gpt-oss-20b (otra cuota). La tercera
ya no intenta el principal: su circuito está abierto. Grabado en un cassette."""

import logging

import pytest

from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.infrastructure import container

pytestmark = [pytest.mark.vcr, pytest.mark.usefixtures("clave")]

MOVIMIENTOS = "Movimiento: 12,30 € en Mercadona el 3 de septiembre. " * 300  # unos 4.900 tokens


def pregunta(texto: str) -> PeticionLLM:
    return PeticionLLM(
        sistema="", mensajes=(Mensaje.usuario(texto),), esfuerzo=EsfuerzoDeRazonamiento.BAJO, max_tokens=300
    )


def test_groq_un_429_y_contesta_la_reserva(settings, caplog):
    settings.ASISTENTE_MODELOS_RESERVA = ["openai/gpt-oss-20b"]
    llm = container.llm()
    grande = pregunta(MOVIMIENTOS + "\n¿Cuántos movimientos hay? Solo el número.")

    with caplog.at_level(logging.INFO, logger="asistente.infrastructure.llm.llm_con_reserva"):
        modelos = [llm.generar(grande).modelo, llm.generar(grande).modelo]
        modelos.append(llm.generar(pregunta("¿Cuánto son 12,30 € por 300? Solo el número.")).modelo)

    print("\n".join(caplog.messages))
    assert modelos == ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"]
    assert caplog.messages[0].startswith(
        "LLM no disponible (openai/gpt-oss-120b: 429 rate_limit_exceeded Rate limit reached for model "
        "`openai/gpt-oss-120b` in organization `org_...`"
    )
    assert caplog.messages[1] == "LLM openai/gpt-oss-120b con el circuito abierto; pruebo el siguiente"
```

El segundo es el `429` real del §9. Para grabarlo hay que esperar un minuto sin usar la cuota (si no, el primero ya recibe el `429`).

Y el *composition root* del §10, con la reserva, el modelo pedido y los límites de los ajustes:

```python
# backend/asistente/tests/infrastructure/test_container.py
"""Módulos 93 y 94: el composition root del asistente."""

from decimal import Decimal

import pytest
from django.core.exceptions import ImproperlyConfigured

from asistente.infrastructure import container
from asistente.infrastructure.llm.llm_con_reserva import LLMConReserva
from asistente.infrastructure.llm.openai_compatible_llm import OpenAICompatibleLLM


def test_sin_clave_no_se_monta_el_llm(settings):
    settings.GROQ_API_KEY = ""
    with pytest.raises(ImproperlyConfigured, match="Falta GROQ_API_KEY"):
        container.llm()


def test_el_principal_con_su_reserva_o_solo_el_modelo_pedido(settings):
    settings.GROQ_API_KEY, settings.ASISTENTE_MODELO = "clave", "openai/gpt-oss-120b"
    settings.ASISTENTE_MODELOS_RESERVA = ["openai/gpt-oss-20b"]

    llm = container.llm()
    assert isinstance(llm, LLMConReserva)
    assert [(m.modelo, c.clave_abierto) for m, c in llm.modelos] == [
        ("openai/gpt-oss-120b", "cb:llm:openai/gpt-oss-120b:abierto"),
        ("openai/gpt-oss-20b", "cb:llm:openai/gpt-oss-20b:abierto"),
    ]
    solo = container.llm("qwen/qwen3.8-27b")
    assert isinstance(solo, OpenAICompatibleLLM) and solo.modelo == "qwen/qwen3.8-27b"


def test_el_cliente_http_es_uno_por_configuracion(settings):
    settings.GROQ_API_KEY = "clave"
    assert container.llm("a")._cliente is container.llm("b")._cliente  # la conexión se reutiliza


def test_precio_de_un_modelo_y_coste_desconocido(settings):
    settings.ASISTENTE_PRECIOS = {"openai/gpt-oss-120b": ("0.15", "0.60", "0.075")}

    assert container.precio("openai/gpt-oss-120b").salida == Decimal("0.60")
    assert container.precio("modelo-nuevo") is None


def test_el_agente_con_sus_tools_y_los_limites_de_los_ajustes(settings):
    settings.GROQ_API_KEY, settings.ASISTENTE_SEGUNDOS_POR_PREGUNTA = "clave", 45
    agente = container.agente()
    assert list(agente.tools) == ["resumen_mes", "gasto_por_categoria"]
    assert (agente.limites.segundos, agente.limites.max_tokens_por_pregunta) == (45, 10000)
```

### 12.4 El agente entero, con Groq grabado

```python
# backend/asistente/tests/management/commands/test_preguntar.py
"""Módulo 94: manage.py preguntar, el agente completo con Groq de verdad (grabado en cassettes) y la base de datos.

Los datos del hogar son fijos (fixture `casa`) y el día también: la petición al modelo sale idéntica a la grabada.
"""

import re
from datetime import UTC, datetime
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command
from django.core.management.base import CommandError

pytestmark = [pytest.mark.vcr, pytest.mark.usefixtures("clave")]


@pytest.fixture(autouse=True)
def hoy():
    with time_machine.travel(datetime(2026, 10, 29, 10, 0, tzinfo=UTC), tick=False):
        yield


def preguntar(casa, pregunta, **opciones) -> str:
    ana, hogar = casa
    salida = StringIO()
    call_command("preguntar", pregunta, email=ana.email, hogar=hogar.pk, stdout=salida, no_color=True, **opciones)
    print(salida.getvalue())  # con -s, al grabar: la salida real que enseña el módulo
    return re.sub(r"\b\d+ ms\b", "N ms", salida.getvalue())


def test_groq_cuanto_y_en_que(casa):
    salida = preguntar(casa, "¿Cuánto gastamos en septiembre y en qué categoría se fue más dinero?")
    assert salida == SALIDAS["cuanto_y_en_que"]


def test_groq_comparar_dos_meses(casa):
    salida = preguntar(casa, "¿En qué categoría gastamos más en septiembre que en agosto?", resultados=True)
    assert salida == SALIDAS["comparar"]


def test_groq_un_mes_que_no_ha_empezado(casa):
    salida = preguntar(casa, "Dame el resumen de diciembre de 2026")
    assert salida == SALIDAS["futuro"]


def test_quien_no_es_miembro_no_pregunta(casa, db):
    from conftest import UsuarioFactory

    ajeno = UsuarioFactory(email="ajeno@example.com")
    with pytest.raises(CommandError, match="El hogar no existe o no eres miembro"):
        call_command("preguntar", "¿Cuánto gastamos?", email=ajeno.email, hogar=casa[1].pk)


def test_un_email_que_no_existe(db):
    with pytest.raises(CommandError, match="No hay ningún usuario con el email nadie@example.com"):
        call_command("preguntar", "¿Cuánto gastamos?", email="nadie@example.com", hogar=1)


SALIDAS = {
    "cuanto_y_en_que": (
        "vuelta 1 · openai/gpt-oss-120b · N ms · tools · entrada 421, salida 82\n"
        '  → resumen_mes {"mes":"2026-09"}\n'
        "  ← resumen_mes (N ms): 152 caracteres\n"
        "vuelta 2 · openai/gpt-oss-120b · N ms · tools · entrada 506, salida 40\n"
        '  → gasto_por_categoria {"mes":"2026-09"}\n'
        "  ← gasto_por_categoria (N ms): 348 caracteres\n"
        "vuelta 3 · openai/gpt-oss-120b · N ms · fin · entrada 648, salida 92\n"
        "En septiembre gastamos **776,59\u202f€**. La categoría con mayor gasto fue **Supermercado**, con **461,35\u202f€** (≈\u202f59\u202f% del total).\n"
        "  [fin · 3 vueltas · 2 tool calls · N ms · tokens: entrada 1575, salida 214 (razonamiento 108) · 0.000364 $]\n"
    ),
    "comparar": (
        "vuelta 1 · openai/gpt-oss-120b · N ms · tools · entrada 419, salida 176\n"
        '  → gasto_por_categoria {"mes":"2026-09"}\n'
        '  ← gasto_por_categoria (N ms): {"mes":"2026-09","gastos":"776.59","categorias":[{"categoria":"Supermercado","total":"461.35","porcentaje":59.4},{"categoria":"Restaurantes","total":"102.00","porcentaje":13.1},{"categoria":"Casa","total":"92.75","porcentaje":11.9},{"categoria":"Ocio","total":"82.99","porcentaje":10.7},{"categoria":"Transporte","total":"37.50","porcentaje":4.8}]}\n'
        "vuelta 2 · openai/gpt-oss-120b · N ms · tools · entrada 561, salida 112\n"
        '  → gasto_por_categoria {"mes":"2026-08"}\n'
        '  ← gasto_por_categoria (N ms): {"mes":"2026-08","gastos":"671.35","categorias":[{"categoria":"Supermercado","total":"474.75","porcentaje":70.7},{"categoria":"Casa","total":"88.30","porcentaje":13.2},{"categoria":"Restaurantes","total":"46.80","porcentaje":7.0},{"categoria":"Transporte","total":"37.50","porcentaje":5.6},{"categoria":"Ocio","total":"24.00","porcentaje":3.6}]}\n'
        "vuelta 3 · openai/gpt-oss-120b · N ms · fin · entrada 703, salida 327\n"
        "En septiembre gastamos **más** que en agosto en:\n"
        "\n"
        "- **Restaurantes**: 102,00\u202f€ (vs 46,80\u202f€ en agosto)  \n"
        "- **Casa**: 92,75\u202f€ (vs 88,30\u202f€ en agosto)  \n"
        "- **Ocio**: 82,99\u202f€ (vs 24,00\u202f€ en agosto)  \n"
        "\n"
        "En las demás categorías (Supermercado y Transporte) el gasto fue menor o igual.\n"
        "  [fin · 3 vueltas · 2 tool calls · N ms · tokens: entrada 1683, salida 615 (razonamiento 446) · 0.000621 $]\n"
    ),
    "futuro": (
        "vuelta 1 · openai/gpt-oss-120b · N ms · tools · entrada 416, salida 65\n"
        '  → resumen_mes {"mes":"2026-12"}\n'
        '  ← resumen_mes (N ms): {"error": "El mes 2026-12 todavía no ha empezado (hoy es 2026-10-29). Pide un mes hasta 2026-10."}\n'
        "vuelta 2 · openai/gpt-oss-120b · N ms · fin · entrada 485, salida 125\n"
        "Lo siento, todavía no hay datos para diciembre de 2026 (aún no ha empezado el mes). ¿Te gustaría el resumen de octubre de 2026 o de algún mes anterior?\n"
        "  [fin · 2 vueltas · 1 tool calls · N ms · tokens: entrada 901, salida 190 (razonamiento 110) · 0.000249 $]\n"
    ),
}
```

Los *cassettes* de este módulo se grabaron sin tope de salida por vuelta, y `match_on` incluye el `body` (módulo 93, §11.3): con `ASISTENTE_TOKENS_POR_VUELTA` a 4.096, cada petición del agente lleva `"max_completion_tokens": 4096` y no coincide con la grabada ("*Can't find a match*"). En los tests, el tope se quita; que viaja ya lo comprueba `test_cada_vuelta_lleva_su_tope_de_salida`, con el *fake*. Ninguna vuelta grabada se acerca al tope (la que más escribe, 327 *tokens*):

```diff
diff --git a/backend/config/settings/test.py b/backend/config/settings/test.py
--- a/backend/config/settings/test.py
+++ b/backend/config/settings/test.py
@@ -23,4 +23,8 @@ EXIGIR_CASOS_DE_USO = True  # módulo 88: una escritura sin use case (sin sus ev
 # Módulo 90: una clave de firma nueva en cada ejecución (cada worker de xdist, la suya); nada que configurar
 OAUTH2_PROVIDER["OIDC_RSA_PRIVATE_KEY"] = nueva_clave_pem()
+# Módulo 94: los cassettes del agente se grabaron sin tope de salida por vuelta, y el body de la petición tiene que
+# coincidir byte a byte. Al volver a grabarlos con Groq, esta línea sobra: test_cada_vuelta_lleva_su_tope_de_salida
+# ya comprueba con el fake que el tope viaja
+ASISTENTE_TOKENS_POR_VUELTA = None
 # Módulo 92: una clave nueva para cifrar los secretos TOTP; las de los tests nunca han cifrado nada fuera de ellos
 MFA_CLAVES = [Fernet.generate_key().decode()]
```

```bash
uv run pytest asistente -q          # sin red ni clave
```

```text
128 passed
```

---

## 13. Las fronteras

La capa nueva (`infrastructure/hogares`) entra en el contrato de capas, junto a la de finanzas, y las dos en lo que es solo del asistente y en el contrato que les prohíbe hablar con el proveedor del LLM:

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -127,5 +127,5 @@ layers = [
     "(infrastructure.relay)", # adapter de entrada del relay (eventos): el comando y la tarea lo llaman
     "(infrastructure.container)", # composition root: monta los use cases con los adapters de salida
-    "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
+    "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
     "(infrastructure.database) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
@@ -226,4 +226,4 @@ id = "asistente-proveedores"
 name = "Solo infrastructure/llm habla con el proveedor del LLM"
 type = "forbidden"
-source_modules = ["asistente.application", "asistente.infrastructure.container", "asistente.management"]
+source_modules = ["asistente.application", "asistente.infrastructure.container", "asistente.infrastructure.finanzas", "asistente.infrastructure.hogares", "asistente.management"]
 forbidden_modules = ["openai", "httpx2", "tenacity"]
@@ -440,4 +440,6 @@ name = "Los adapters del asistente son suyos"
 type = "protected"
 protected_modules = [
+    "asistente.infrastructure.finanzas",
+    "asistente.infrastructure.hogares",
     "asistente.infrastructure.llm",
 ]
```

Y `docs/arquitectura.md` recoge el *anti-corruption layer* y la convención del agente:

```diff
diff --git a/docs/arquitectura.md b/docs/arquitectura.md
--- a/docs/arquitectura.md
+++ b/docs/arquitectura.md
@@ -79,5 +79,6 @@ Las demás apps tienen el mismo árbol; las carpetas de `infrastructure/` que fi
 | `infrastructure/server/`, `crypto/` | Lo que se enchufa en los ajustes de django-oauth-toolkit (`ValidadorGastos`, `ScopesPorCliente`, los generadores de tokens) y la clave que firma los ID tokens | oauth |
 | `infrastructure/api/{authentication,permissions,views}/` | La API como *resource server*: `AutenticacionOAuth`, `ScopeRequerido`, `EsServicio` y el *mixin* `AceptaOAuth`, que usan las views de las demás apps | oauth |
-| `infrastructure/llm/` | El LLM del asistente (módulo 93): `OpenAICompatibleLLM(ILLM)` sobre la API Chat Completions con el SDK `openai` (Groq por defecto; cualquier proveedor compatible cambiando la URL, la clave y el modelo), los reintentos con tenacity y el cliente HTTP del proceso (`cliente_openai.py`). En los tests, `LLMFake` (`tests/fakes/llm_fake.py`) y cassettes de llamadas reales | asistente |
+| `infrastructure/llm/` | El LLM del asistente (módulos 93 y 94): `OpenAICompatibleLLM(ILLM)` sobre la API Chat Completions con el SDK `openai` (Groq por defecto; cualquier proveedor compatible cambiando la URL, la clave y el modelo), los reintentos con tenacity, el cliente HTTP del proceso (`cliente_openai.py`) y `LLMConReserva(ILLM)`, que prueba los modelos en orden con un *circuit breaker* por modelo (un 429 lo abre el tiempo que pide el proveedor). En los tests, `LLMFake` (`tests/fakes/llm_fake.py`) y cassettes de llamadas reales | asistente |
+| `infrastructure/finanzas/`, `hogares/` (en asistente) | El *anti-corruption layer* del agente (módulo 94): `ConsultasEnFinanzas(IConsultasDeFinanzas)` llama a los *use cases* de **consulta** de finanzas con el `Actor` de quien pregunta y traduce sus OutputDTOs a los *read models* del asistente; `MembresiasEnHogares(IMembresias)` lee el hogar y el rol con el *query service* de hogares | asistente |
 
 `core` es el **shared kernel**, con las mismas carpetas: `core/domain/{vo,enums,exceptions,services,bo,read_models,
@@ -284,4 +285,5 @@ case cuesta microsegundos. En un test con base de datos, una pieza se cambia con
 | Escrituras sin use case | Movimientos, presupuestos, categorías y membresías tienen eventos que solo publica el use case. Sus receivers de `post_save`/`post_delete` son una alarma (`vigilar`, en `core/infrastructure/signals/red_de_seguridad.py`): lanzan `EscrituraSinCasoDeUsoException` con `EXIGIR_CASOS_DE_USO=True` (dev, tests, E2E) y en producción dejan un error en el log. El repositorio marca lo que guarda (`publicados_por_caso_de_uso`) y lo que escribe en bloque va dentro de `en_un_caso_de_uso()`; los datos de partida de un test (factories), dentro de `escrituras_directas()`. |
 | Cascadas | Lo que borra la base de datos por cascada (borrar un hogar) no pasa por los use cases de los hijos: los receivers lo detectan con el argumento `origin` de `post_delete` (`es_cascada`) y publican solo lo imprescindible (tombstones). |
+| Agente (Parte 7) | El *agent loop* (`asistente/application/agent/agente.py`) solo conoce `ILLM` y sus *tools*; cada *tool* (`application/tools/`, una clase por archivo con su modelo de argumentos de pydantic) recibe sus *ports* por el constructor y el `ContextoPregunta` (usuario, hogar, `Actor` limitado a LECTOR, el día de hoy en la zona del hogar), que construye el *adapter* de entrada con la sesión: ninguna *tool* tiene un argumento `hogar_id`. Los errores previstos (`ToolException`, `DominioException`) vuelven al modelo como resultado; los demás, al *log* |
 | Backoffice | Un adapter de entrada más, sin dominio propio: lee de TODOS los hogares con sus use cases de consulta (`backoffice/domain/repositories/i_<x>_soporte_query_service.py`) y, para cambiar algo, llama a los use cases de la app dueña con `Actor.soporte`. Los permisos son los de Django (`PermisosPorAccion`), no un `rol_minimo`. |
 | CRUD puro | Si un recurso no tiene reglas ni efectos (crear y editar cuentas, `/auth/me/`, marcar notificaciones como leídas, activar un usuario o pausar una tarea desde el backoffice), se queda sobre el ORM. Se extrae a use case con la primera regla. |
@@ -316,5 +318,5 @@ apps) sin PostgreSQL.
 | backoffice | nada propio | los use cases de tickets, importaciones y finanzas, con `Actor.soporte` | — |
 | oauth | clientes registrados (el *authorization server* del módulo 90, sobre django-oauth-toolkit) | — | la autenticación OAuth de la API y `AceptaOAuth` (las views de finanzas y hogares la usan) |
-| asistente | — (Parte 7: el agente de IA; módulo 93, el port `ILLM` y su adapter) | — | — |
+| asistente | — (Parte 7: el agente de IA). Solo lee: sus *tools* llaman a *use cases* de consulta con un `Actor` limitado a LECTOR | `IConsultasDeFinanzas` → finanzas, `IMembresias` → hogares | — |
 
 - Los procesos crean y borran movimientos con los use cases de finanzas, así que cada cambio tiene sus eventos
```

---

## 14. Revisión crítica de las guardas

Un agente en producción falla de formas que un ejemplo no enseña. Lo que cubre este bucle, lo que se probó, y lo que **no** cubre todavía:

| Riesgo | Guarda | Comprobado en | Lo que queda fuera (y dónde se resuelve) |
|---|---|---|---|
| El modelo no termina | `MAX_ITERATIONS` (6), última vuelta sin *tools* | `test_la_ultima_vuelta_va_sin_tools_…` | — |
| Una pregunta que se eterniza | Tiempo por pregunta (60 s) | `test_si_se_acaba_el_tiempo_…` | Se mira **entre** vueltas: una llamada en curso no se corta. Peor caso: 60 s + una llamada con su reintento y la reserva (2 × 30 s por modelo sin recibir nada, más las esperas) ≈ 3 min. Producción: *timeout* por intento más bajo (módulo 107), y cancelación desde el cliente y un tope por respuesta con *streaming* (módulo 97) |
| El modelo repite lo que ya tiene | Llamadas repetidas | `test_la_misma_llamada_…` | Llamadas **casi** iguales (el mismo mes con otro formato): las para la cuota |
| Abuso de una *tool* | `max_llamadas` (4) | `test_cuota_por_tool` | Una cuota por usuario y por día (módulo 98) |
| Resultados enormes | Recorte a 6.000 caracteres con aviso | `test_un_resultado_enorme_…` | El diseño de cada *tool* (módulo 95) |
| Lo que escribe el modelo en **una** vuelta | `max_tokens_por_vuelta` (4.096, razonamiento incluido) | `test_cada_vuelta_lleva_su_tope_de_salida` | Si se alcanza, la respuesta llega cortada (`RESPUESTA_CORTADA`): mejor que una vuelta de 65.536 *tokens* |
| *Tokens* por pregunta | `max_tokens_por_pregunta` (10.000, entrada + salida de todas las vueltas) | `test_pasado_el_presupuesto_de_tokens_…` | Se mira entre vueltas: la que lo cruza ya está pagada (ejercicio 1) |
| Una *tool call* mal formada que se repite | `RespuestaMalFormadaException`: pasa a la reserva sin abrir el circuito | `test_una_respuesta_mal_formada_…` | — |
| Un *bug* en una *tool* | `except Exception` → mensaje genérico; al *log*, la *tool*, el tipo y las líneas, sin argumentos | `test_un_bug_en_una_tool_…`, `test_al_log_no_van_…` | — |
| Una *tool* lenta | Ninguna dentro del bucle | — | Las de base de datos tardan milisegundos (medido: 0-84 ms); las que salen a Internet llevan su *timeout* (módulo 95); un `statement_timeout` para las consultas del agente (módulo 101) |
| El proveedor caído o sin cuota | Reintentos del *adapter* + `LLMConReserva` + *circuit breaker* | `test_llm_con_reserva.py`, `429` real grabado | Todos los modelos sin cuota: el error llega al usuario ("inténtalo en un momento", módulo 97) |
| El modelo pide otro hogar | Sin `hogar_id` en las *tools*; `ContextoPregunta` de la sesión | `test_un_error_es_un_resultado_…` (`hogar_id: Extra inputs are not permitted`) | *Prompt injection* indirecta en los datos (módulo 102) |
| El agente escribe | `Actor` limitado a LECTOR | `test_el_agente_solo_lee_…` | Las propuestas que el usuario confirma (módulo 97) |
| *Tool calls* en paralelo que se pisan | Se ejecutan en serie | — | Ejercicio 2 |

---

## 15. Lo que se comprobó

| Qué | Cómo | Resultado |
|---|---|---|
| *Tool calling* con Groq | `preguntar` y los *cassettes* del §11 | `gpt-oss-120b`: una *tool* por turno, 2-3 vueltas por pregunta, respuestas correctas con las cifras de finanzas |
| Validación de Groq en su servidor | `pattern` en el *schema* | `400 tool_use_failed` sin la *tool call*: el modelo no puede corregirse. Formato en la descripción y validación nuestra |
| `anyOf [string, null]` | `qwen_anyof.py`, 5 + 5 llamadas | 1 de 5 con `mes: null`; con `string`, 5 de 5 |
| Reserva y *circuit breaker* | Dos preguntas de ~4.900 *tokens* seguidas | `429` real con `retry-after: 14`; contesta `gpt-oss-20b`; la tercera ni intenta el principal |
| `tool_choice: "none"` | Un modelo que pide *tools* en la última vuelta | Groq lo rechaza con `400 tool_use_failed`: el *adapter* lo traduce a `ToolNoPermitidaException`, sin reintento, y el bucle termina con `SIN_TERMINAR` (`test_si_en_la_ultima_vuelta_el_proveedor_rechaza_…`) |
| Permisos | Tests de contexto y *contract tests* | Quien no es miembro no pregunta; el agente pide como LECTOR |
| Fronteras | `lint-imports` | 30 contratos, en verde |
| El proyecto | ruff, `makemigrations --check`, `spectacular` (esquema idéntico), `pytest -n 2` | Todos en verde (1 saltado sin Kafka), sin `GROQ_API_KEY`; los del asistente, 128 |

---

## ✅ Resultado del módulo

Gastos tiene un agente de verdad: el modelo decide qué datos necesita, los pide a *tools* que son clases de la capa de aplicación (con su JSON Schema y su validación en un solo modelo de pydantic) y contesta con las cifras de finanzas, no con las suyas. El bucle está escrito a mano, sin *frameworks*, con todas las guardas probadas (vueltas, tiempo, cuota por *tool*, llamadas repetidas, resultados recortados, errores que vuelven al modelo), el contexto sale de la sesión (sin `hogar_id` que falsificar, con un `Actor` que solo puede leer) y la reserva de modelos aguanta un `429` real de Groq sin que el usuario lo note. Y lo has visto funcionar con tus datos desde la terminal.

## ❌ Errores típicos

- **Creer que el modelo ejecuta las *tools***: las ejecuta tu código, con tus permisos. Ahí van la autorización y los límites, no en el *prompt*.
- **Lanzar las excepciones de una *tool***: la pregunta muere en vez de dejar que el modelo se corrija. O, al revés, darle al modelo el *traceback* de un *bug*.
- **Los argumentos de una *tool* en el *log* de un error** (`logger.exception("… con %s", argumentos)`): conceptos e importes del hogar en un sitio que lee más gente. Al *log*, la *tool*, el tipo de error y sus líneas.
- **Cortar el bucle en `MAX_ITERATIONS` sin una última vuelta sin *tools***: el usuario se queda sin respuesta y el historial con *tool calls* sin resultado.
- **Guardar en el historial el turno de la última vuelta con *tool calls* sin ejecutar**: el siguiente turno de la conversación es un `400`.
- **Poner el `hogar_id` (o el usuario) como argumento de una *tool*** y fiarse de él: *confused deputy*.
- **Validar los formatos solo con el *schema*** (`pattern`, `format`) en un proveedor que valida en su servidor: el modelo no ve el error y no se corrige.
- **Recibir el `Actor` con todo el rol del usuario** en un agente que solo debería leer.
- **No emparejar cada resultado con el id de su llamada** cuando hay varias en un turno.
- **Reintentar el `429` con el mismo modelo** en vez de cambiar de modelo (o esperar lo que dice `retry-after`).
- **Que un error de la petición abra el *circuit breaker***: deja fuera a un modelo que estaba bien.
- **Un *framework* para "no escribir el bucle"** y descubrir en producción que no sabes por qué da vueltas.

## 🏋️ Ejercicios

1. **El presupuesto, mirando la vuelta que viene.** El presupuesto de *tokens* del §6 mira lo ya gastado: la vuelta que lo cruza ya está pagada, y la siguiente (la última) suele ser la más cara, porque reenvía todo el historial. Haz que la guarda cuente también lo que costará, como mínimo, la vuelta siguiente. ¿Qué parte de la última respuesta **no** vuelve a viajar? Con tests.
2. ***Tool calls* en paralelo, y por qué no en Gastos.** Repite la pregunta de comparar meses con `--modelo qwen/qwen3.8-27b`, que sí pide varias *tools* en el mismo turno. ¿Cuántas vueltas y cuánto cuesta frente a `gpt-oss-120b`? El bucle ejecuta las *tool calls* de un turno **en serie**: ¿ganarías algo ejecutándolas en hilos (`ThreadPoolExecutor`)? ¿Qué problemas traería con Django?
3. **Que lo que no acaba bien avise.** La línea de *log* por pregunta del §6 sale siempre en `INFO`. Haz que una pregunta que no termina en `fin` (límite de vueltas, respuesta cortada, bloqueada) salga en `WARNING`, para poder alertar por el nivel del *log* sin leer sus campos. Con tests.

<details>
<summary>Solución</summary>

### 1. El presupuesto, mirando la vuelta que viene

La siguiente petición reenvía todo lo que llevaba la última (su entrada) más lo que el modelo escribió (su salida), salvo el razonamiento, que no vuelve a viajar (§1: el turno del modelo va "sin el razonamiento"). Eso es lo **mínimo** que costará la vuelta siguiente: los resultados de las *tools* y lo que escriba el modelo van encima. La guarda suma esa previsión a lo gastado:

```diff
diff --git a/backend/asistente/application/agent/agente.py b/backend/asistente/application/agent/agente.py
--- a/backend/asistente/application/agent/agente.py
+++ b/backend/asistente/application/agent/agente.py
@@ -69,4 +69,5 @@ class Agente:
         mensajes, nuevos, llamadas, modelos = list(historial), [], [], []
         uso = Uso()
+        prevista = 0  # ejercicio 1: lo que costará, como mínimo, la vuelta siguiente
         usos_por_tool: Counter[str] = Counter()
         ya_llamadas: set[tuple[str, str]] = set()
@@ -89,5 +90,5 @@ class Agente:
             sin_tiempo = self.cronometro() - inicio >= self.limites.segundos
             tope = self.limites.max_tokens_por_pregunta
-            sin_tokens = tope is not None and uso.total >= tope
+            sin_tokens = tope is not None and uso.total + prevista >= tope
             ultima = iteracion == self.limites.max_iteraciones or sin_tiempo or sin_tokens
             if sin_tiempo:
@@ -112,4 +113,6 @@ class Agente:
             uso += r.uso
             modelos.append(r.modelo)
+            # La siguiente petición reenvía todo lo de esta y lo que el modelo ha escrito (sin su razonamiento)
+            prevista = r.uso.entrada + r.uso.salida - r.uso.razonamiento
 
             if not r.llamadas:  # ha contestado (o no puede seguir): fin
```

El test del §12.1 cambia: con un presupuesto de 5.000, tras una vuelta de 2.800 la siguiente costará al menos otros 2.800, así que **la segunda** ya es la última (antes de pasarse, no después):

```diff
diff --git a/backend/asistente/tests/application/agent/test_agente.py b/backend/asistente/tests/application/agent/test_agente.py
--- a/backend/asistente/tests/application/agent/test_agente.py
+++ b/backend/asistente/tests/application/agent/test_agente.py
@@ -269,16 +269,12 @@ def caro(nombre, **args):
 
 def test_pasado_el_presupuesto_de_tokens_la_siguiente_vuelta_es_la_ultima(mundo):
-    guion = [
-        caro("resumen_mes", mes="2026-08"),
-        caro("resumen_mes", mes="2026-09"),
-        LLMFake.responder("Con lo que tengo…"),
-    ]
+    guion = [caro("resumen_mes", mes="2026-08"), LLMFake.responder("Con lo que tengo…")]
     agente, llm = mundo.agente(guion, limites=Limites(max_tokens_por_pregunta=5000))
 
     r = agente.responder(PREGUNTA, contexto())
 
-    # 2.800 tras la primera vuelta (sigue), 5.600 tras la segunda (se pasa): la tercera, sin tools
-    assert [p.usar_tools for p in llm.peticiones] == [True, True, False]
-    assert (r.motivo, r.uso.total) == (MotivoParada.FIN, 5720)
+    # 2.800 gastados y, como mínimo, otros 2.800 en la siguiente: 5.600 no caben, así que la segunda ya es la última
+    assert [p.usar_tools for p in llm.peticiones] == [True, False]
+    assert (r.motivo, r.uso.total) == (MotivoParada.FIN, 2920)
 
 
```

```python
# backend/asistente/tests/application/agent/test_agente_ejercicios.py
"""Módulo 94, ejercicios 1 y 3: el presupuesto de tokens mira la vuelta que viene, y lo que no acaba bien avisa."""

import logging

from asistente.application.agent.limites import Limites
from asistente.domain.vo.mensaje import Mensaje
from asistente.tests.application.agent.test_agente import caro
from asistente.tests.fakes.llm_fake import LLMFake
from asistente.tests.fakes.mundo import contexto

PREGUNTA = (Mensaje.usuario("¿Cuánto gastamos?"),)


def test_con_margen_sigue_como_siempre(mundo):
    agente, llm = mundo.agente(
        [caro("resumen_mes"), LLMFake.responder("ok")], limites=Limites(max_tokens_por_pregunta=10000)
    )
    agente.responder(PREGUNTA, contexto())
    assert [p.usar_tools for p in llm.peticiones] == [True, True]


def test_una_pregunta_que_no_acaba_bien_se_registra_como_warning(mundo, caplog):
    agente, _ = mundo.agente(
        [LLMFake.llamar("resumen_mes", mes="2026-08"), LLMFake.llamar("resumen_mes", mes="2026-09")],
        limites=Limites(max_iteraciones=2),
    )

    with caplog.at_level(logging.INFO, logger="asistente.application.agent.agente"):
        agente.responder(PREGUNTA, contexto())

    (registro,) = [x for x in caplog.records if x.getMessage().startswith("Pregunta respondida")]
    assert (registro.levelname, registro.asistente["motivo"]) == ("WARNING", "limite_iteraciones")


def test_una_pregunta_que_acaba_bien_sigue_siendo_info(mundo, caplog):
    agente, _ = mundo.agente([LLMFake.responder("812 €")])

    with caplog.at_level(logging.INFO, logger="asistente.application.agent.agente"):
        agente.responder(PREGUNTA, contexto())

    assert [x.levelname for x in caplog.records] == ["INFO"]
```

- **Una previsión por lo bajo, no un cálculo exacto**: no sabes cuánto escribirá el modelo ni cuánto devolverán las *tools*. Lo seguro es lo que ya viaja seguro: la entrada y la salida de la vuelta anterior.
- **El razonamiento se resta**: se cobra como salida, pero el turno vuelve al historial sin él. Con los `gpt-oss`, que en las preguntas del §11 razonan la mitad de su salida o más, contarlo haría que la guarda saltara demasiado pronto.
- **El precio de anticipar**: alguna pregunta que habría cabido termina una vuelta antes. Con la cuota por minuto de la capa gratuita, es mejor contestar con lo que hay que dejar sin cuota a los demás.

### 2. *Tool calls* en paralelo con Qwen

```bash
uv run python manage.py preguntar "¿En qué categoría gastamos más en septiembre que en agosto?" --email demo@example.com --hogar <id> --modelo qwen/qwen3.8-27b
```

```text
vuelta 1 · qwen/qwen3.8-27b · 853 ms · tools · entrada 613, salida 68
  → gasto_por_categoria {"mes":"2026-09"}
  ← gasto_por_categoria (43 ms): 348 caracteres
  → gasto_por_categoria {"mes":"2026-08"}
  ← gasto_por_categoria (18 ms): 345 caracteres
vuelta 2 · qwen/qwen3.8-27b · 657 ms · fin · entrada 960, salida 165
En septiembre gastaste más que en agosto sobre todo en:
- **Ocio**: 82,99 € vs 24,00 € (+58,99 €)
- **Restaurantes**: 102,00 € vs 46,80 € (+55,20 €)
- **Casa**: 92,75 € vs 88,30 € (+4,45 €)
- **Transporte**: igual (37,50 €)
Y menos en **Supermercado**: 461,35 € vs 474,75 € (−13,40 €).
¿Quieres el desglose por subcategorías de alguna de ellas?
  [fin · 2 vueltas · 2 tool calls · 1573 ms · tokens: entrada 1573, salida 233 (razonamiento 0) · 0.002190 $]
```

(Grabado en `test_groq_tools_en_paralelo_con_qwen`.)

| | `gpt-oss-120b` | `qwen3.8-27b` |
|---|---|---|
| *Tool calls* por turno | 1 | 2 |
| Vueltas | 3 | **2** |
| *Tokens* de entrada | 1.683 | 1.573 |
| Tiempo total | 2.629 ms | 1.573 ms |
| Coste | 0,000621 $ | **0,002190 $** |

- **Menos vueltas, menos historial reenviado y menos tiempo**: es lo bueno de pedir *tools* en paralelo. Pero Qwen cuesta cinco veces más por *token* de entrada y casi siete por *token* de salida: la pregunta sale 3,5 veces más cara. Y su comparación es más completa (incluye lo que bajó), pero eso se mide con *evals* (módulo 103), no con una pregunta.
- **Ejecutarlas en hilos no compensa en Gastos**: las *tools* de este módulo tardan 0-84 ms (medido, `← … (N ms)` en las salidas) y una vuelta del modelo, 500-2.800 ms. Lo máximo que ganarías son unas decenas de milisegundos por pregunta.
- **Y con Django tiene coste**: cada hilo abre **su propia conexión** a PostgreSQL (las conexiones son por hilo) y hay que cerrarla al terminar (`connection.close()`), o se acumulan; una *tool* que dependa de una transacción o de la caché por petición deja de verla; y el orden de los resultados y el manejo de errores se complican. En el módulo 95 aparecen *tools* que salen a Internet (cientos de milisegundos): ahí sí podría compensar, y lo natural sería concurrencia de **E/S** dentro de la *tool* o un `ThreadPoolExecutor` solo para las *tools* que no tocan la base de datos, midiendo antes.

### 3. Que lo que no acaba bien avise

El nivel sale del motivo: `INFO` si es `fin`; si no, `WARNING`.

```diff
diff --git a/backend/asistente/application/agent/agente.py b/backend/asistente/application/agent/agente.py
--- a/backend/asistente/application/agent/agente.py
+++ b/backend/asistente/application/agent/agente.py
@@ -208,5 +208,6 @@ def _registrar(r: ResultadoAgente, contexto: ContextoPregunta) -> None:
     """UNA línea de log por pregunta, con lo que hace falta para buscarla y para sumar (coste, cuotas, tools más
     usadas). Sin la pregunta ni la respuesta: son datos del hogar, y el log lo lee más gente que el chat."""
-    logger.info(
+    logger.log(
+        logging.INFO if r.motivo == MotivoParada.FIN else logging.WARNING,  # ejercicio 3: lo que no acaba bien, avisa
         "Pregunta respondida: %s en %s vueltas y %s ms",
         r.motivo,
```

Los dos tests (el del `WARNING` y el de que una pregunta normal sigue en `INFO`) están en `test_agente_ejercicios.py`, en la solución del ejercicio 1.

- **Alertar por nivel es lo más barato**: casi cualquier herramienta de *logs* filtra por nivel sin configurar nada; filtrar por un campo de `extra` hay que prepararlo en cada una.
- **Es un aviso, no un error**: una pregunta que llega al límite de vueltas recibe una respuesta (`SIN_TERMINAR`); no ha fallado el servidor. `ERROR` queda para los *bugs* de una *tool*, que ya lo usan.
- **El módulo 98** convierte estos datos en métricas de OpenTelemetry: ahí la alerta será "más de un N % de preguntas sin `fin`", no una línea suelta.

</details>

## 🎤 Preguntas de entrevista

<details>
<summary>"How does tool calling work?" (¿Cómo funciona el tool calling?)</summary>

**In English:** You declare your tools in the request, each with a name, a description and a JSON Schema for its arguments. The model never sees or runs your code: when it needs data, it returns a tool call, a name and a JSON string of arguments, with finish reason `tool_calls`. Your code validates and executes it, appends the model's turn and a tool message with the result, matched by the call ID, and calls the model again with the whole history. You repeat until the model answers with text. That loop is the agent.

**En castellano:** en Gastos, `Agente.responder()`; las *tools* son clases de `application/tools/` con un modelo de pydantic que da a la vez el *schema* y la validación.
</details>

<details>
<summary>"Why did you write the agent loop yourself instead of using LangChain?" (¿Por qué escribir el bucle a mano?)</summary>

**In English:** The loop itself is small, and the hard parts are product decisions a framework can't make for me: my limits, my permissions, what the model sees when something fails, how I store the history. Writing it by hand means I can test every guard with a fake model in milliseconds, debug it in production by reading 150 lines, and swap providers behind a port. I'd consider a framework for a different problem, like long-running graphs of agents with persistent, resumable state, but not for a single agent with tools.

**En castellano:** y en una entrevista te preguntarán qué pasa si el modelo pide una *tool* que no existe o entra en un bucle: conviene haberlo escrito.
</details>

<details>
<summary>"What guardrails does a production agent loop need?" (¿Qué guardas necesita un agent loop en producción?)</summary>

**In English:** A maximum number of iterations, where the last one disables tools so the model must answer with what it has. A time budget per question, and a token budget, checked between iterations. A per-tool call quota and duplicate detection, so the model can't loop on the same call. Results capped in size with a note on how to narrow them. Every tool error returned to the model as a result, not raised, and unexpected exceptions logged with a generic message to the model. On the provider side, retries for transient errors, a fallback model and a circuit breaker per model. And authorization in the tools, with the session's identity, never from the model's arguments.

**En castellano:** cada una con su test, y cada test mira lo que le llegó al modelo (`LLMFake.peticiones`).
</details>

<details>
<summary>"A tool raises an exception. What should the model see?" (¿Qué ve el modelo si una tool falla?)</summary>

**In English:** A tool result marked as an error, with a message written for the model: what was wrong and what to do instead, like "that month hasn't started yet, ask for a month up to October". Then it can correct itself on the next turn. For expected business errors I pass the domain exception's public message. For bugs, the model gets a generic message telling it not to retry and to tell the user, and the traceback goes to the logs only: internal details shouldn't reach the model or, through it, the user.

**En castellano:** `ToolException` (escrita para el modelo), `DominioException` (su mensaje público) y cualquier otra (un mensaje genérico al modelo; al *log*, la *tool*, el tipo de error y las líneas del *traceback*, sin el mensaje de la excepción).
</details>

<details>
<summary>"Where do you enforce authorization in an agent?" (¿Dónde va la autorización en un agente?)</summary>

**In English:** In the tools and in the use cases they call, using the identity of the session, never anything the model writes. The prompt isn't a security control, since it can be overridden by injection. In my project the household comes from a context object the entry adapter builds from the authenticated user and the chosen household, and tools don't even have a household argument, so the model can't ask for another one. The actor passed to the use cases is capped to read-only, so even a buggy tool couldn't write. That avoids the confused deputy problem: the tool acting with more authority than the person asking.

**En castellano:** `ContextoPregunta.abrir()` con `limitado_a(Rol.LECTOR)`, el mismo mecanismo que limita un *token* OAuth a sus *scopes* (módulo 90).
</details>

<details>
<summary>"How do you handle a 429 from the LLM provider in an agent?" (¿Qué haces con un 429?)</summary>

**In English:** I don't retry it blindly. The adapter raises an "unavailable" error with the retry-after value. A fallback wrapper, which implements the same port, opens a circuit breaker for that model for that long, so the next questions don't even try it, and goes to the next model, which on my provider has its own quota. Three consecutive transient failures also open the breaker for two minutes. Request errors, like a bad key or schema, are raised immediately and never open the breaker, because they'd fail on every model and aren't the model's fault. The breaker state lives in Redis, shared by all processes.

**En castellano:** lo probé con un `429` real de Groq (8.000 *tokens* por minuto) grabado en un *cassette*: contestó `gpt-oss-20b` y la siguiente pregunta ni intentó el principal.
</details>

<details>
<summary>"Should tools validate their arguments if the provider supports strict schemas?" (¿Valido los argumentos si el proveedor ya valida el schema?)</summary>

**In English:** Yes, always, the same way an API validates a request body. And I keep the schema descriptive, not restrictive: on Groq, a tool call that doesn't match the schema, say a pattern, fails server-side with a 400 and the call never reaches me, so the model never learns why. I put the format and an example in the description and validate it myself with pydantic, returning a precise error as the tool result, which the model reads and fixes on the next turn. I also keep the schema simple, like a plain string for optional fields instead of a union with null, because smaller models handle it better.

**En castellano:** lo medí: con un `pattern`, la pregunta murió con dos modelos; con la validación nuestra, el modelo se corrige en una vuelta.
</details>

<details>
<summary>"Parallel tool calls: would you execute them concurrently?" (¿Ejecutarías las tool calls en paralelo?)</summary>

**In English:** Parallel calls from the model are good, because they save round trips: fewer iterations and less history resent. Executing them concurrently is a separate decision. If tools are fast database queries, a few milliseconds against seconds of model latency, concurrency gains little and in Django adds a database connection per thread, connection cleanup and harder error handling. For slow I/O tools, like external APIs, I'd consider it, with async I/O or a thread pool limited to tools that don't touch the database, and I'd measure first.

**En castellano:** medido en Gastos: *tools* de 0-84 ms frente a vueltas del modelo de 500-2.800 ms.
</details>

<details>
<summary>"How do you test an agent?" (¿Cómo pruebas un agente?)</summary>

**In English:** The loop with a scripted fake model and fake ports: each guard has a test, and the tests assert what was sent to the model on each turn. The adapters to other modules with contract tests, the same tests against the fake and the real implementation on the database. End-to-end runs with the real model recorded once as cassettes with fixed data and a fixed date, so the requests match byte for byte and CI needs no network. And the quality of answers and tool choices with evals, which is a separate, budgeted process.

**En castellano:** 117 tests del asistente en menos de tres segundos, ninguno con red.
</details>

<details>
<summary>"What's the difference between an agent and a workflow?" (¿Diferencia entre un agente y un <i>workflow</i>?)</summary>

**In English:** In a workflow, LLM calls are orchestrated through code paths I define: prompt chaining with checks in between, routing, parallel calls, an orchestrator with workers, or an evaluator-optimizer loop. In an agent, the model decides the steps itself — which tools to call, how many times, and when it's done. Workflows are cheaper, faster, predictable and auditable, so I use them whenever the steps are known; I reach for an agent only when the next step depends on what the previous one returned. In my project, receipt extraction is a workflow and the chat assistant is an agent.

**En castellano:** "¿Agente o *workflow*? Los cinco patrones", en el §0.
</details>

