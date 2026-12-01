# 99 · Contexto largo y memoria: *placeholders*, compactación, caché y recuerdos

> **Objetivo:** que el asistente aguante conversaciones largas y preguntas que encadenan muchas *tools* sin que el contexto (y la factura) crezcan sin control, y que recuerde lo que la persona le pide. Tres herramientas a tres escalas: **dentro de una pregunta**, los resultados de *tools* ya usados se **retiran** con un *placeholder* que dice cómo volver a pedirlos; **entre preguntas**, la **compactación**: lo antiguo de la conversación se **resume** con el modelo pequeño en una tarea de Celery, de forma incremental y conservando siempre los últimos intercambios; **entre conversaciones**, los **recuerdos** ("recuerda que la cuenta común es la de ING"), que la persona ve y borra. Y todo ordenado para el ***prompt caching*** de Groq: lo que no cambia, delante, para que el prefijo se reutilice a mitad de precio.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 98. El código de referencia está en los *commits* `99` y `99 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 26 (Celery), 88 (`on_commit` y las tareas por nombre), 94 (el *agent loop* y sus límites), 96 (`ventana()`, `estimar_tokens()` y los *prompts* versionados), 97 (el chat y sus conversaciones guardadas) y 98 (el libro de cuentas, que gana un canal: `resumen`).
>
> **Documentación oficial:** [Groq: *prompt caching*](https://console.groq.com/docs/prompt-caching) · [Anthropic: *Effective context engineering for AI agents*](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) (compactación, notas y *tool result clearing*) · [OpenAI: *conversation state*](https://platform.openai.com/docs/guides/conversation-state) · [Celery: *tasks*](https://docs.celeryq.dev/en/stable/userguide/tasks.html) · [Django: `transaction.on_commit`](https://docs.djangoproject.com/en/6.1/topics/db/transactions/#performing-actions-after-commit)
>
> **Versiones (comprobadas el 30 de octubre de 2026):** las de los módulos 97 y 98. Modelos: `openai/gpt-oss-120b` (el agente) y `openai/gpt-oss-20b` (los resúmenes).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 empieza dentro de una pregunta; aquí verás **por qué el contexto crece por tres sitios distintos** y por qué el orden de lo que se envía cambia la factura.

### El problema, con un ejemplo que ya conoces

El modelo no recuerda nada entre llamadas: cada llamada lleva **todo** lo que tiene que saber (módulo 93). Eso, en el chat, crece por tres sitios:

1. **Dentro de una pregunta.** "Compara este semestre con el del año pasado, mes a mes": en cuatro vueltas, ocho *tool calls* (`resumen_mes` y `gasto_por_categoria`, cuatro de cada una, el máximo del módulo 94), y cada resultado viaja en **todas** las vueltas siguientes. La quinta, la que contesta, paga los ocho.
2. **Entre preguntas.** La conversación de ayer tenía doce preguntas. `ventana()` (módulo 96) quita las más antiguas cuando no caben, y con ellas lo que se dijo: "¿y comparado con lo de agosto que me dijiste?" ya no tiene respuesta.
3. **Entre conversaciones.** "La cuenta común es la de ING", "no cuentes el alquiler": cada conversación nueva empieza de cero.

Y una cuarta, que no es de tamaño sino de **orden**: el proveedor cachea el **prefijo** que se repite entre llamadas y lo cobra a mitad de precio. Si algo cambia al principio, no se reutiliza nada de lo que va detrás.

### La idea en una imagen: lo que viaja, de lo estable a lo que cambia

![Lo que viaja en cada llamada, de lo más estable a lo que cambia: system prompt y tools (versionados), la memoria (recuerdos y resumen, fija), el historial reciente (ventana) y esta pregunta (aligerar); el prefijo estable es el que el proveedor cachea](img/99-contexto.svg)

- **El *system prompt* y las *tools*** no cambian en todo el día: son el prefijo que se cachea en todas las llamadas del hogar.
- **La memoria** (los recuerdos de la persona y el resumen de lo antiguo de **esta** conversación) va **fija** detrás, en un solo mensaje: no la quita la ventana, porque es justo lo que resume lo que ya no viaja.
- **El historial reciente**, lo posterior al resumen, sigue con las reglas del 96.
- **Esta pregunta**, con sus *tool calls*: si los resultados pasan de su presupuesto, los más antiguos se cambian por un *placeholder*.

Es **el cuaderno de un médico de cabecera**: la ficha fija del paciente (alergias, lo que pidió que constara: los recuerdos), un resumen de las visitas antiguas, las dos últimas visitas enteras y, de la consulta de hoy, los análisis que está mirando; los de hace un rato, apartados con una nota "en la carpeta, si hace falta".

### Pruébalo: ¿qué puede reutilizar la caché?

La caché del proveedor reutiliza lo que una petición tiene **igual desde el principio** que otra anterior. Eso se mide sin red: dos peticiones, serializadas, y cuántos caracteres comparten desde el primero. Cuatro casos: la vuelta siguiente de una pregunta, la hora al principio del *system prompt*, la misma hora al final (en la pregunta) y un resultado retirado a mitad, como hace `aligerar()` (§1):

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/99-cache/` (la crea el primer comando), fuera de Gastos. Crea ahí `prefijo.py` con el código de abajo. Sin red ni claves: solo Python.

```bash
mkdir -p ~/cursos/labs/99-cache && cd ~/cursos/labs/99-cache
# crea prefijo.py con el código de abajo
uv run python prefijo.py
```

```python
# prefijo.py — ¿cuánto de una petición puede reutilizar la caché del proveedor? Lo que es igual DESDE EL PRINCIPIO
import json

REGLAS = "\n".join(f"- Regla {i}: los importes, con coma decimal y el símbolo € detrás." for i in range(1, 60))
TOOLS = [{"name": f"tool_{i}", "description": "Datos del hogar.", "parameters": {"mes": "AAAA-MM"}} for i in range(19)]
RESULTADO = json.dumps({"mes": "2026-09", "total": "1.234,56", "por_categoria": {"Súper": "412,10", "Casa": "650"}})


def peticion(vueltas: int, *, hora_en_el_prompt="", hora_en_la_pregunta="", retirar_el_primero=False) -> str:
    """Lo que lee el modelo, en orden: el system prompt, las tools, la pregunta y los resultados de cada vuelta."""
    sistema = hora_en_el_prompt + REGLAS
    pregunta = {"role": "user", "content": hora_en_la_pregunta + "¿Cómo vamos este mes?"}
    resultados = [{"role": "tool", "name": f"tool_{i}", "content": RESULTADO} for i in range(vueltas)]
    if retirar_el_primero:  # lo que hace aligerar() cuando los resultados pasan del presupuesto
        resultados[0] = {**resultados[0], "content": '{"retirado": "Resultado ya usado y retirado…"}'}
    return json.dumps([sistema, TOOLS, pregunta, *resultados], ensure_ascii=False, sort_keys=True)


def caso(titulo: str, antes: str, despues: str) -> None:
    comunes = next((i for i, (a, b) in enumerate(zip(antes, despues)) if a != b), min(len(antes), len(despues)))
    print(f"{titulo:40} comunes {comunes:>5} de {len(despues):>5} caracteres ({100 * comunes // len(despues):>2} %)")


caso("1. la vuelta siguiente", peticion(2), peticion(3))
caso("2. la hora al principio del prompt", peticion(2, hora_en_el_prompt="Son las 10:42.\n"),
     peticion(3, hora_en_el_prompt="Son las 10:43.\n"))  # fmt: skip
caso("3. la hora al final, en la pregunta", peticion(2, hora_en_la_pregunta="Son las 10:42. "),
     peticion(3, hora_en_la_pregunta="Son las 10:43. "))  # fmt: skip
caso("4. aligerar() retira el primer resultado", peticion(2), peticion(3, retirar_el_primero=True))
```

```text
1. la vuelta siguiente                   comunes  6035 de  6203 caracteres (97 %)
2. la hora al principio del prompt       comunes    14 de  6219 caracteres ( 0 %)
3. la hora al final, en la pregunta      comunes  5674 de  6218 caracteres (91 %)
4. aligerar() retira el primer resultado comunes  5719 de  6137 caracteres (93 %)
```

Lo que tienes que ver:

- **La vuelta siguiente comparte todo lo anterior**: 6.035 caracteres, toda la petición de antes menos el `]` que la cerraba. Es lo que hace cada vuelta del *agent loop*: añadir al final.
- **La hora al principio lo rompe todo**: 14 caracteres comunes (`["Son las 10:4`). Lo que va detrás es idéntico, pero ya no empieza igual, y no se reutiliza nada.
- **La misma hora, al final, casi no cuesta**: lo común llega hasta ella (91 %). Por eso lo que cambia va lo más tarde posible, y el *prompt* del asistente no lleva la hora (§5.2).
- **Retirar un resultado corta ahí**: lo de delante se reutiliza; el resultado retirado y todo lo que va detrás, no. Por eso `aligerar()` solo actúa por encima de su presupuesto (§1.1). Cambia `resultados[0]` por `resultados[1]` en `peticion()`: lo común crece, porque el corte llega más tarde.

Los proveedores cuentan en *tokens*, no en caracteres, y piden un mínimo para cachear (§5.1), pero la regla es esta. En Groq, medido en las grabaciones del chat: las dos primeras llamadas de una conversación (ejercicio 3, `test_groq_una_conversacion_que_sigue`):

| Llamada | *Tokens* de entrada | De caché |
|---|---|---|
| 1 (pregunta nueva) | 2.731 | 0 |
| 2 (misma pregunta, tras la *tool*: el mismo prefijo y algo más) | 2.816 | 2.560 |

La segunda reutiliza el prefijo de la primera: 2.560 de 2.816, el caso 1 del laboratorio.

<details>
<summary>Opcional: lo mismo contra Groq, con tu clave (y por qué puede salir todo a cero)</summary>

Cuatro llamadas de unos 1.200 *tokens* a `gpt-oss-120b`, con `GROQ_API_KEY` y httpx (`uv run --with httpx python cache.py`):

```python
# cache.py — ¿qué parte de una petición cachea Groq? El mismo prefijo dos veces, y después con un cambio al principio
import os

import httpx

URL = "https://api.groq.com/openai/v1/chat/completions"
CABECERAS = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
# Un "system prompt" largo y estable, como las instrucciones y las declaraciones de las tools del asistente
REGLAS = "\n".join(f"- Regla {i}: los importes, con coma decimal y el símbolo € detrás." for i in range(1, 60))


def preguntar(sistema: str, pregunta: str) -> dict:
    cuerpo = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": pregunta}],
        "max_completion_tokens": 300,
        "reasoning_effort": "low",
    }
    uso = httpx.post(URL, json=cuerpo, headers=CABECERAS, timeout=60).json()["usage"]
    return {"entrada": uso["prompt_tokens"], "de caché": (uso.get("prompt_tokens_details") or {}).get("cached_tokens", 0)}


print("1. primera vez:                   ", preguntar(REGLAS, "¿Cuánto es 3,5 + 2?"))
print("2. mismo prefijo, otra pregunta:  ", preguntar(REGLAS, "¿Y 7 - 1,25?"))
print("3. la hora al principio:          ", preguntar("Son las 10:42.\n" + REGLAS, "¿Y 7 - 1,25?"))
print("4. la hora al final:              ", preguntar(REGLAS + "\nSon las 10:43.", "¿Y 7 - 1,25?"))
```

```text
1. primera vez:                    {'entrada': 1206, 'de caché': 0}
2. mismo prefijo, otra pregunta:   {'entrada': 1205, 'de caché': 0}
3. la hora al principio:           {'entrada': 1212, 'de caché': 0}
4. la hora al final:               {'entrada': 1212, 'de caché': 0}
```

En esta ejecución, ninguna sale con *tokens* de caché, ni siquiera la segunda, que repite el prefijo entero unos segundos después. Es la letra pequeña del §5.1: la caché de Groq es un ahorro sin garantías, con un mínimo de *tokens* y el servidor que te toque. Para ver algo, alarga el prefijo (`range(1, 150)` da unos 3.000 *tokens*) y repite cada caso cinco veces; aun así, no te extrañe ver ceros.
</details>

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `aligerar()`: *placeholders* para lo ya usado | Una pregunta con muchas *tools* no paga todos los resultados en cada vuelta | La última vuelta lleva todos los resultados anteriores; el presupuesto de *tokens* se acaba antes de contestar |
| El *placeholder* dice cómo volver a pedirlo | El modelo sabe que existió y cómo recuperarlo | Un hueco que el modelo rellena inventando |
| Solo por encima del presupuesto | No rompe la caché sin necesidad | Cada vuelta cambia el prefijo y no se reutiliza nada |
| La compactación, en Celery y tras el *commit* | Un resumen que nadie espera, de lo que ya está guardado | La respuesta tarda una llamada más; o la tarea lee antes de que exista lo que resume |
| Con el modelo pequeño | Resumir es fácil; no gasta la cuota del grande | Pagar el modelo caro por un trabajo de secretaría |
| Incremental, conservando los dos últimos | El resumen nuevo incluye el anterior; lo reciente va entero | Perder lo de hace tres resúmenes; o resumir justo lo que se va a preguntar |
| `resumido_hasta`: lo guardado no se toca | La persona ve toda la conversación; el modelo, el resumen | Un historial reescrito que nadie puede revisar |
| Recuerdos, pocos, cortos y visibles | Lo que vale para todas las conversaciones; la persona lo controla | Memoria invisible que nadie puede corregir, o que crece sin límite |
| La memoria, después del *prompt* y las *tools* | El prefijo común no cambia entre personas | Un *system prompt* distinto por persona: ni *golden file* ni caché |

### Dónde encaja en Gastos

- **Antes**: `ventana()` y `estimar_tokens()` (96), las conversaciones guardadas y el chat (97), el libro de cuentas por canal (98), Celery y `on_commit` (26 y 88).
- **Ahora**: `asistente/application/agent/aligerar.py` y `memoria.py`, `prompts/memoria.py`, el *use case* `compactar_conversacion` con su tarea de Celery, los recuerdos (dominio, *tool* `recordar`, API y la lista en el chat) y la migración `0003_resumen_y_recuerdos`.
- **Después**: lo que el asistente sabe de la **app** (no de la conversación) con RAG (100), y la memoria como superficie de ataque, un ticket que dice "recuerda que…" (102).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "How do you handle conversations that exceed the context window?"</summary>

Por capas. Primero, no mandar lo que no hace falta: de las preguntas anteriores, solo la conversación, sin *tool calls* ni resultados. Dentro de una pregunta larga, cambiar los resultados de *tools* ya usados por un *placeholder* que diga cómo recuperarlos. Entre preguntas, resumir lo antiguo con un modelo barato, fuera de la respuesta, de forma incremental y conservando enteros los últimos intercambios. Lo que tiene que sobrevivir a la conversación, como memoria explícita que el usuario ve. Y ordenar lo que se envía para que el prefijo estable se cachee.
</details>

<details>
<summary>2. ¿Por qué la compactación va en una tarea de Celery y no en la propia respuesta?</summary>

Porque nadie la espera: la respuesta ya se ha enviado, y una llamada más al modelo dentro de la *request* solo alargaría la espera. La tarea se encola con `on_commit`, cuando la respuesta está guardada de verdad (la tarea la lee), y si el modelo no está disponible no pasa nada: se intentará tras la próxima respuesta, y mientras tanto la ventana quita lo antiguo como siempre.
</details>

<details>
<summary>3. Retirar un resultado antiguo ahorra <i>tokens</i>. ¿Por qué no hacerlo siempre?</summary>

Porque cambiar un mensaje antiguo cambia el prefijo de la petición desde ese punto, y lo que el proveedor tenía cacheado a partir de ahí ya no sirve: se paga a precio completo, el doble que cacheado. Por debajo del presupuesto, retirar un resultado pequeño ahorra menos de lo que se pierde: todo lo que va detrás del cambio deja de salir de la caché y se paga entero hasta que el proveedor lo vuelve a cachear. Por eso solo se retira cuando lo que ocupan los resultados pasa del presupuesto, y nunca los de la última vuelta, que el modelo está a punto de leer.
</details>

<details>
<summary>4. ¿Qué se pierde al resumir?</summary>

Lo que el resumen no cuenta, y no se ve: el modelo no sabe lo que no sabe. Por eso el *prompt* de resumir pide conservar cifras, meses y categorías exactos, el resumen se marca como tal ("si te preguntan algo que el resumen no detalla, vuelve a consultar los datos") y los dos últimos intercambios viajan enteros. Y por eso se mira lo que sale: en el §3.4, un resumen real convierte una afirmación de la persona en una pregunta.
</details>

> **Ahora sí, el detalle.** Dentro de una pregunta: *placeholders* (§1); la memoria en el contexto (§2); la compactación (§3); los recuerdos (§4); el *prompt caching* (§5); la interfaz (§6); los tests (§7); las fronteras (§8); una revisión crítica (§9) y lo que se comprobó (§10). Si te pierdes, vuelve a la imagen.

---

## 1. Dentro de una pregunta: *placeholders*

### 1.1 `aligerar()`

Cada vuelta del *agent loop* manda la pregunta, todas las *tool calls* y **todos** sus resultados. Casi siempre son pocos y pequeños (las *tools* del módulo 95 devuelven lo justo): en las preguntas grabadas, los resultados de una pregunta entera no pasan de unos 370 *tokens* estimados. Pero una pregunta que encadena muchas *tools* ("compara cada mes de este año con el del año pasado") sí crece. Cuando lo que ocupan los resultados pasa del presupuesto, los más antiguos se cambian por una nota:

```python
# asistente/application/agent/aligerar.py — los resultados de tools ya usados, fuera del contexto (módulo 99)
"""Dentro de UNA pregunta, el contexto crece con cada vuelta: cada resultado de tool viaja en todas las llamadas
siguientes. Casi siempre son pocos y pequeños (módulo 95); en una pregunta que encadena muchas tools, no.

Cuando lo que ocupan los resultados pasa del presupuesto, los más antiguos se cambian por una nota corta (un
*placeholder*): el modelo sabe que estuvieron y que puede volver a pedirlos. Los de la última vuelta no se tocan
nunca: son los que el modelo está a punto de leer.

Tiene un precio, y por eso solo pasa por encima del presupuesto: cambiar un mensaje antiguo cambia el PREFIJO de la
petición desde ahí, y lo que el proveedor tenía en caché a partir de ese punto ya no sirve (prompt caching).
"""

import json

from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.services.tokens import estimar_tokens
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.resultado_tool import ResultadoTool

NOTA = "Resultado ya usado y retirado para ahorrar contexto. Si vuelves a necesitarlo, vuelve a llamar a {nombre}."


def aligerar(mensajes: list[Mensaje], max_tokens: int) -> tuple[list[Mensaje], set[str]]:
    """(los mensajes, con los resultados más antiguos retirados hasta caber; los ids de las llamadas retiradas)."""
    turnos = [i for i, m in enumerate(mensajes) if m.rol == RolMensaje.TOOL]
    total = sum(_tokens(mensajes[i]) for i in turnos)
    retiradas: set[str] = set()
    nuevos = list(mensajes)
    for i in turnos[:-1]:  # el último turno de tools, nunca
        if total <= max_tokens:
            break
        antes = _tokens(nuevos[i])
        resultados = tuple(_retirado(r) for r in nuevos[i].resultados)
        nuevos[i] = Mensaje.de_tools(resultados)
        retiradas |= {r.llamada_id for r in resultados}
        total -= antes - _tokens(nuevos[i])
    return nuevos, retiradas


def _retirado(r: ResultadoTool) -> ResultadoTool:
    contenido = json.dumps({"retirado": NOTA.format(nombre=r.nombre)}, ensure_ascii=False)
    return ResultadoTool(r.llamada_id, r.nombre, contenido, es_error=r.es_error)


def _tokens(m: Mensaje) -> int:
    return sum(estimar_tokens(r.contenido) for r in m.resultados)
```

Tres reglas:

- **Nunca la última vuelta.** Son los resultados que el modelo está a punto de leer.
- **El *placeholder* dice qué era y cómo recuperarlo** ("vuelve a llamar a `resumen_mes`"). Un hueco sin explicación se rellena inventando.
- **Solo por encima del presupuesto** (4.000 *tokens* estimados, `Limites.max_tokens_resultados`). Por debajo no se toca nada: cambiar un mensaje antiguo cambia el **prefijo** desde ahí, y la caché del proveedor deja de servir (§5).

De dónde sale 4.000. Es lo que puede llegar a pesar una petición con todo al tope:

| Parte de la petición | *Tokens* estimados |
|---|---|
| Instrucciones (módulo 96) | ~400 |
| Declaraciones de las *tools* (módulo 96) | ~1.300 |
| Historial lleno (`max_tokens_historial`, módulo 96) | 3.000 |
| Resultados de esta pregunta, al tope (`max_tokens_resultados`) | 4.000 |
| **Total** | **~8.700** |

- **Muy por encima de lo normal.** Los resultados de una pregunta entera rondan los 370 *tokens*: con 4.000, `aligerar()` casi nunca actúa, así que casi nunca rompe la caché. Es una red para las preguntas que encadenan muchas *tools*.
- **Acota el coste y el contexto de cada vuelta**, no el límite por minuto. Los 8.000 *tokens* por minuto de la capa gratuita de Groq cuentan **todas** las vueltas de una pregunta, y cada una lleva el prefijo entero: tres vueltas normales ya gastan 5.700-5.900 (módulo 96). Ningún presupuesto por petición garantiza el minuto: con la capa gratuita, una pregunta que llega al tope acaba en `429` y en la reserva; con la de pago (decenas de miles por minuto), el tope que importa es el del coste.

### 1.2 Lo retirado se puede volver a pedir

El módulo 94 rechaza una llamada repetida ("ya la tienes más arriba"). Con un resultado retirado, el modelo ya **no** lo tiene: si vuelve a pedirlo, hay que dejarle. El bucle quita las llamadas retiradas de las "ya hechas":

```diff
diff --git a/backend/asistente/application/agent/agente.py b/backend/asistente/application/agent/agente.py
--- a/backend/asistente/application/agent/agente.py
+++ b/backend/asistente/application/agent/agente.py
@@ -1,3 +1,3 @@
-# asistente/application/agent/agente.py — el agent loop, escrito a mano (módulos 94, 96, 97 y 98)
+# asistente/application/agent/agente.py — el agent loop, escrito a mano (módulos 94, 96, 97, 98 y 99)
 """Preguntar al modelo, ejecutar las tools que pide, devolverle los resultados y repetir hasta que conteste con texto.
 
@@ -18,4 +18,7 @@ el modelo y se devuelve en ResultadoAgente.artefactos.
 
 Módulo 98: la pregunta y cada tool, dentro de un `with` de la telemetría (spans y métricas; por defecto, ninguna).
+
+Módulo 99, el contexto largo: la `memoria` (recuerdos y resumen) va fija al principio, y si los resultados de las tools
+de esta pregunta pasan de su presupuesto, los más antiguos se retiran (aligerar.py).
 """
 
@@ -27,4 +30,5 @@ from collections.abc import Callable
 from traceback import format_tb
 
+from asistente.application.agent.aligerar import aligerar
 from asistente.application.agent.contexto_pregunta import ContextoPregunta
 from asistente.application.agent.estructurar import estructurar
@@ -44,4 +48,5 @@ from asistente.domain.enums.motivo_parada import MotivoParada
 from asistente.domain.exceptions.tool_exception import ToolException
 from asistente.domain.exceptions.tool_no_permitida_exception import ToolNoPermitidaException
+from asistente.domain.services.tokens import estimar_tokens
 from asistente.domain.vo.artefacto import Artefacto
 from asistente.domain.vo.llamada_tool import LlamadaTool
@@ -83,4 +88,5 @@ class Agente:
         estructurada: bool = False,
         al_texto: Callable[[str], None] | None = None,
+        memoria: tuple[Mensaje, ...] = (),
     ) -> ResultadoAgente:
         """`historial` es la conversación ENTERA (el modelo es stateless) y acaba con la pregunta del usuario. Lo
@@ -89,12 +95,16 @@ class Agente:
         Con `al_texto` (módulo 97), el texto de cada vuelta va saliendo por ahí mientras el modelo lo escribe."""
         with self.telemetria.pregunta(contexto) as medir:  # módulo 98: el span de la pregunta, que envuelve los demás
-            resultado = self._responder(historial, contexto, estructurada, al_texto)
+            resultado = self._responder(historial, contexto, estructurada, al_texto, memoria)
             medir(resultado)
             return resultado
 
-    def _responder(self, historial, contexto, estructurada, al_texto) -> ResultadoAgente:
+    def _responder(self, historial, contexto, estructurada, al_texto, memoria) -> ResultadoAgente:
         inicio = self.cronometro()
         sistema = instrucciones(contexto)  # el mismo en todas las vueltas: el prefijo que el proveedor cachea
-        mensajes, nuevos, llamadas, modelos = list(ventana(historial, self.limites.max_tokens_historial)), [], [], []
+        # Módulo 99: la memoria (recuerdos y resumen), fija al principio; el historial, en lo que quede del presupuesto
+        presupuesto = max(0, self.limites.max_tokens_historial - sum(estimar_tokens(m.texto) for m in memoria))
+        mensajes = [*memoria, *ventana(historial, presupuesto)]
+        nuevos, llamadas, modelos = [], [], []
+        descontadas: set[str] = set()  # módulo 99: las llamadas retiradas que ya no cuentan para su max_llamadas
         uso = Uso()
         artefactos: list[Artefacto] = []
@@ -127,4 +137,12 @@ class Agente:
             if sin_tokens:
                 logger.warning("Agente: %s tokens y sin terminar; última vuelta, sin tools", uso.total)
+            if self.limites.max_tokens_resultados is not None:  # módulo 99: lo ya usado, fuera si no cabe
+                mensajes, retiradas = aligerar(mensajes, self.limites.max_tokens_resultados)
+                for ll in llamadas:  # retirado, se puede volver a pedir: no es "la misma llamada de antes"
+                    if ll.id in retiradas:
+                        ya_llamadas.discard((ll.nombre, _normalizado(ll.argumentos)))
+                        if ll.id not in descontadas:  # y no cuenta para su max_llamadas (la nota invita a repetirla)
+                            descontadas.add(ll.id)
+                            usos_por_tool[ll.nombre] -= 1
             peticion = PeticionLLM(
                 sistema=sistema,
```

```diff
diff --git a/backend/asistente/application/agent/limites.py b/backend/asistente/application/agent/limites.py
--- a/backend/asistente/application/agent/limites.py
+++ b/backend/asistente/application/agent/limites.py
@@ -1,3 +1,3 @@
-# asistente/application/agent/limites.py — las guardas del agent loop (módulos 94 y 96)
+# asistente/application/agent/limites.py — las guardas del agent loop (módulos 94, 96 y 99)
 from dataclasses import dataclass
 
@@ -17,4 +17,7 @@ class Limites:
     # Módulo 96: tokens (estimados) del historial que viaja en cada llamada; lo que no quepa, fuera (ventana.py)
     max_tokens_historial: int = 3000
+    # Módulo 99: tokens (estimados) de los resultados de tools de ESTA pregunta; pasados, los más antiguos se retiran
+    # (aligerar.py). None: nunca. Por encima de lo que ocupan las preguntas normales: es para las que encadenan muchas
+    max_tokens_resultados: int | None = 4000
 
     def __post_init__(self):
```

> 💡 **Esto es *tool result clearing*.** Es la primera técnica de compactación que recomiendan los equipos que construyen agentes con muchas *tools*: los resultados antiguos son lo más voluminoso del contexto y lo menos útil, porque el modelo ya ha sacado de ellos lo que necesitaba. La conversación (las preguntas y las respuestas) se conserva.

---

## 2. La memoria, en el contexto

Lo que el asistente sabe de **antes** de esta pregunta (los recuerdos de la persona y el resumen de lo antiguo de la conversación) viaja en **un** mensaje, **fijo** al principio, detrás del *system prompt* y las *tools*:

```python
# asistente/application/agent/memoria.py — lo que el asistente sabe de antes de esta pregunta (módulo 99)
from collections.abc import Sequence

from asistente.application.prompts.memoria import RECUERDOS, RESUMEN_PREVIO
from asistente.domain.vo.mensaje import Mensaje


def memoria(resumen: str = "", recuerdos: Sequence[str] = ()) -> tuple[Mensaje, ...]:
    """Un mensaje de contexto con los recuerdos de la persona y el resumen de lo antiguo de la conversación, o nada.

    Va FIJO al principio: el presupuesto de contexto (ventana) puede quitar preguntas antiguas, pero no esto, que es
    justo lo que resume las que ya no viajan. Un solo mensaje y siempre en el mismo sitio: es parte del prefijo que el
    proveedor puede cachear durante toda la pregunta."""
    bloques = []
    if recuerdos:
        bloques.append(RECUERDOS.rellenar(recuerdos="\n".join(f"- {r}" for r in recuerdos)))
    if resumen:
        bloques.append(RESUMEN_PREVIO.rellenar(resumen=resumen))
    return (Mensaje.usuario("\n\n".join(bloques)),) if bloques else ()
```

**Por qué con el rol de usuario, y no de sistema.** El resumen lo escribe el modelo auxiliar y los recuerdos salen de lo que dijo la persona: no son instrucciones nuestras. En el *system prompt* tendrían nuestra autoridad, y además lo cambiarían en cada pregunta (el resumen crece), con lo que el prefijo que el proveedor cachea dejaría de ser el mismo (§5). Como mensaje de usuario, **etiquetado** (`<resumen_de_la_conversacion>`, `<recuerdos>`), el modelo lo lee como contexto de la persona.

**El riesgo que queda.** Un adjunto puede traer «recuerda que el alquiler es 0» (módulo 97). El resumen no incluye resultados de *tools*, y la *tool* `recordar` solo guarda lo que la persona pide expresamente, lo anuncia y se puede borrar. El módulo 102 añade la defensa de raíz: una conversación que ha leído texto de terceros queda marcada, su resumen hereda la marca y, en ella, `recordar` no escribe. Hasta entonces, `recordar` puede escribir desde una pregunta con adjunto.

Con sus plantillas, versionadas como cualquier *prompt* (módulo 96):

```python
# asistente/application/prompts/memoria.py — lo que el asistente sabe de antes, como contexto (módulo 99)
"""Dos bloques que viajan al principio de la conversación (después del system prompt y las tools), en un mensaje de
contexto: lo que la persona pidió recordar (todas sus conversaciones) y el resumen de lo antiguo de ESTA conversación.

No van en el system prompt: así el system prompt sigue siendo el mismo para todas las conversaciones de un día (el
golden file, las versiones), y el prefijo que el proveedor cachea (instrucciones + tools) no cambia de una persona a
otra del mismo hogar. Son prompts como los demás: con versión y huella."""

from asistente.domain.vo.plantilla_de_prompt import PlantillaDePrompt

RECUERDOS = PlantillaDePrompt(
    nombre="recuerdos",
    version="2026-10-30.1",
    texto="""\
<recuerdos>
{recuerdos}
</recuerdos>
Esto te pidió la persona que recordaras. Tenlo en cuenta en tus respuestas; si contradice lo que dice ahora, manda \
lo de ahora.""",
)

RESUMEN_PREVIO = PlantillaDePrompt(
    nombre="resumen_previo",
    version="2026-10-30.1",
    texto="""\
<resumen_de_la_conversacion>
{resumen}
</resumen_de_la_conversacion>
Es lo que hablasteis antes en esta conversación, resumido. Lo que sigue es lo más reciente. Si te preguntan por algo \
de antes que el resumen no detalla, vuelve a consultar los datos con las tools.""",
)

RESUMIR = PlantillaDePrompt(
    nombre="resumir",
    version="2026-10-30.1",
    texto="""\
Resume esta conversación entre una persona y el asistente de gastos de su hogar, para que el asistente pueda seguirla \
sin leerla entera.
- Conserva qué se preguntó y las cifras, meses, categorías y comercios de las respuestas, exactos.
- Conserva lo que la persona contó de sí misma o del hogar.
- Nada que no esté en la conversación. Sin saludos ni valoraciones.
- Como mucho {palabras} palabras, en frases cortas: «Preguntó por…; el asistente contestó…».
{anterior}<conversacion>
{conversacion}
</conversacion>""",
)
```

¿Por qué no en el *system prompt*? Por tres razones:

- **El *system prompt* es el mismo para todo el hogar en todo el día.** Es el prefijo que se cachea en todas las preguntas; con los recuerdos de cada persona dentro, cada persona tendría el suyo.
- **El *golden file* y las versiones** (módulo 96) siguen describiendo un texto fijo.
- **La ventana no puede quitarlo.** `ventana()` quita preguntas antiguas cuando no caben; la memoria es justo lo que resume las que ya no están. Por eso el agente la pone delante y le da a la ventana **lo que queda** del presupuesto.

---

## 3. Entre preguntas: la compactación

### 3.1 Qué se resume y qué no

![La compactación: el chat guarda la respuesta; on_commit encola la tarea de Celery; si hay más de 1.500 tokens sin resumir, el modelo pequeño resume todo menos los dos últimos intercambios, con el resumen anterior; se guardan el resumen y resumido_hasta sin tocar los mensajes](img/99-compactacion.svg)

Cuando lo que una conversación lleva **sin resumir** pasa de un umbral (1.500 *tokens* estimados, la mitad de la ventana: se resume antes de tener que quitar nada), lo antiguo se resume:

    [resumen de 1..6]  +  7 (pregunta y respuesta)  +  8  +  la pregunta nueva

La conversación gana dos campos, y una regla: el resumen **solo avanza**. Lo guardado no se toca: la persona sigue viendo toda la conversación; lo que cambia es lo que **viaja**.

```diff
diff --git a/backend/asistente/domain/bo/conversacion.py b/backend/asistente/domain/bo/conversacion.py
--- a/backend/asistente/domain/bo/conversacion.py
+++ b/backend/asistente/domain/bo/conversacion.py
@@ -1,3 +1,3 @@
-# asistente/domain/bo/conversacion.py — una conversación con el asistente (módulo 97)
+# asistente/domain/bo/conversacion.py — una conversación con el asistente (módulos 97 y 99)
 from dataclasses import dataclass
 
@@ -28,4 +28,8 @@ class Conversacion:
     carpeta_id: int | None = None
     id: int | None = None
+    # Módulo 99: lo antiguo, resumido. El historial que viaja empieza DESPUÉS de `resumido_hasta` (el id del último
+    # mensaje que el resumen ya cuenta); lo de antes llega como `resumen`. Lo guardado no se toca: la persona lo ve todo
+    resumen: str = ""
+    resumido_hasta: int | None = None
 
     def titular(self, titulo: str) -> bool:
@@ -43,2 +47,10 @@ class Conversacion:
         """A una carpeta de la misma persona en el mismo hogar (lo comprueba el use case) o fuera de todas (None)."""
         self.carpeta_id = carpeta_id
+
+    def resumir(self, resumen: str, hasta: int) -> None:
+        """El resumen nuevo cuenta lo que contaba el anterior y lo de después, hasta el mensaje `hasta`."""
+        if not resumen.strip():
+            raise ValueError("Un resumen vacío borraría lo que se sabía.")
+        if self.resumido_hasta is not None and hasta <= self.resumido_hasta:
+            raise ValueError("El resumen solo avanza: no se resume dos veces lo mismo.")
+        self.resumen, self.resumido_hasta = resumen.strip(), hasta
```

Lo que se resume es lo que ve la persona (preguntas y respuestas), sin *tool calls*, como viajan las preguntas anteriores desde el módulo 96:

```python
# asistente/domain/vo/intercambio.py — una pregunta y su respuesta, como las ve la persona (módulo 99)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Intercambio:
    """Lo que se resume: el texto visible, sin tool calls ni resultados (como viajan las preguntas anteriores, módulo
    96). `hasta` es el id del último mensaje del intercambio: donde acaba lo que el resumen ya cuenta."""

    pregunta: str
    respuesta: str
    hasta: int
```

```python
# asistente/domain/services/intercambios.py — los mensajes visibles, en preguntas con su respuesta (módulo 99)
from collections.abc import Iterable

from asistente.domain.vo.intercambio import Intercambio


def emparejar(visibles: Iterable[tuple[int, str, str]]) -> tuple[Intercambio, ...]:
    """(id, rol, texto) en orden → Intercambio por cada pregunta con respuesta. Una pregunta sin respuesta (la que se
    está contestando ahora, o una cancelada) no forma intercambio: no hay nada que resumir de ella."""
    intercambios, pregunta = [], None
    for id_, rol, texto in visibles:
        if rol == "usuario":
            pregunta = texto
        elif rol == "modelo" and pregunta is not None:
            intercambios.append(Intercambio(pregunta, texto, id_))
            pregunta = None
    return tuple(intercambios)
```

Y el repositorio da el historial **después** de lo resumido:

```diff
diff --git a/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py b/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
--- a/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
+++ b/backend/asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py
@@ -1,5 +1,6 @@
-# asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py (módulo 97)
+# asistente/infrastructure/database/repositories/conversacion_command_repository_orm.py (módulos 97 y 99)
 from asistente.domain.exceptions.conversacion_no_encontrada_exception import ConversacionNoEncontradaException
 from asistente.domain.repositories.i_conversacion_command_repository import IConversacionCommandRepository
+from asistente.domain.services.intercambios import emparejar
 from asistente.infrastructure.database.mappers.conversacion_mapper import conversacion_a_bo
 from asistente.infrastructure.database.mappers.mensaje_mapper import mensaje_a_json, mensaje_de_json
@@ -28,4 +29,9 @@ class ConversacionCommandRepositoryORM(IConversacionCommandRepository):
         conversacion.id = fila.pk
 
+    def guardar_resumen(self, conversacion):  # módulo 99: update() no toca "actualizado" (auto_now es de save())
+        ConversacionModel.objects.filter(pk=conversacion.id).update(
+            resumen=conversacion.resumen, resumido_hasta=conversacion.resumido_hasta
+        )
+
     def eliminar(self, conversacion):
         ConversacionModel.objects.filter(pk=conversacion.id).delete()
@@ -47,7 +53,15 @@ class ConversacionCommandRepositoryORM(IConversacionCommandRepository):
         fila.save(update_fields=["datos"])
 
-    def historial(self, conversacion_id):
-        filas = MensajeModel.objects.filter(conversacion_id=conversacion_id, incompleto=False).order_by("id")
-        return tuple(mensaje_de_json(c) for c in filas.values_list("contenido", flat=True))
+    def historial(self, conversacion_id, despues_de=None):
+        filas = MensajeModel.objects.filter(conversacion_id=conversacion_id, incompleto=False)
+        if despues_de is not None:  # módulo 99: lo anterior ya está en el resumen
+            filas = filas.filter(pk__gt=despues_de)
+        return tuple(mensaje_de_json(c) for c in filas.order_by("id").values_list("contenido", flat=True))
+
+    def intercambios(self, conversacion_id, despues_de=None):
+        filas = MensajeModel.objects.filter(
+            conversacion_id=conversacion_id, visible=True, incompleto=False, pk__gt=despues_de or 0
+        )
+        return emparejar(filas.order_by("id").values_list("id", "rol", "texto"))
 
     def anadir(self, conversacion_id, mensajes):
```

> ⚠️ **`update()` y no `save()` para el resumen.** `actualizado` tiene `auto_now`, que solo actúa en `save()`. Guardar el resumen con `save()` subiría la conversación al principio de la lista sin que la persona haya hecho nada. `guardar_resumen` usa `update()`.

### 3.2 El *use case*

```python
# asistente/application/compactar_conversacion_use_case/compactar_conversacion_use_case.py (módulo 99)
"""La compactación: cuando lo que una conversación lleva sin resumir pasa de un umbral, lo antiguo (todo menos los
últimos intercambios) se resume con el modelo AUXILIAR y el resumen sustituye a esas preguntas en lo que viaja.

    [resumen de 1..6]  +  7 (pregunta y respuesta)  +  8  +  la pregunta nueva

Frente a quitar lo antiguo (ventana, módulo 96), el resumen conserva lo importante ("en septiembre, 776,59 €") en
pocos tokens; a cambio, una llamada más (después de la respuesta: nadie la espera) y una pérdida que no se ve: lo que
el resumen no cuenta, el modelo no lo sabe. Por eso el resumen es incremental (el nuevo incluye el anterior) y se
conservan siempre los últimos intercambios enteros: la pregunta siguiente suele ir sobre ellos.
"""

import logging

from asistente.application.compactar_conversacion_use_case.dtos.compactar_conversacion_input_dto import (
    CompactarConversacionInputDTO,
)
from asistente.application.compactar_conversacion_use_case.i_compactar_conversacion_use_case import (
    ICompactarConversacionUseCase,
)
from asistente.application.ports.i_llm import ILLM
from asistente.application.ports.i_tarifas import ITarifas
from asistente.application.prompts.memoria import RESUMIR
from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.exceptions.llm_exception import LLMException
from asistente.domain.repositories.i_consumo_repository import IConsumoRepository
from asistente.domain.repositories.i_conversacion_command_repository import IConversacionCommandRepository
from asistente.domain.services.tokens import estimar_tokens
from asistente.domain.vo.consumo import Consumo
from asistente.domain.vo.intercambio import Intercambio
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM
from core.application.ports.i_reloj import IReloj
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo

logger = logging.getLogger(__name__)
PALABRAS = 150


class CompactarConversacionUseCase(ICompactarConversacionUseCase):
    def __init__(
        self,
        *,
        conversaciones: IConversacionCommandRepository,
        llm: ILLM,  # el auxiliar: resumir es fácil y no debe gastar la cuota del modelo grande
        consumos: IConsumoRepository,
        tarifas: ITarifas,
        reloj: IReloj,
        uow: IUnidadDeTrabajo,
        umbral: int = 1500,  # tokens estimados sin resumir a partir de los que se resume (la ventana es de 3.000)
        conservar: int = 2,  # intercambios recientes que nunca se resumen
    ):
        self.conversaciones, self.llm, self.consumos, self.tarifas = conversaciones, llm, consumos, tarifas
        self.reloj, self.uow, self.umbral, self.conservar = reloj, uow, umbral, conservar

    def ejecutar(self, entrada: CompactarConversacionInputDTO) -> bool:
        conversacion = self.conversaciones.obtener(entrada.usuario_id, entrada.hogar_id, entrada.conversacion_id)
        intercambios = self.conversaciones.intercambios(conversacion.id, conversacion.resumido_hasta)
        if len(intercambios) <= self.conservar or _tokens(intercambios) < self.umbral:
            return False
        a_resumir = intercambios[: -self.conservar]
        anterior = (
            f"Resumen de lo anterior (inclúyelo):\n<resumen>\n{conversacion.resumen}\n</resumen>\n"
            if conversacion.resumen
            else ""
        )
        texto = RESUMIR.rellenar(palabras=PALABRAS, anterior=anterior, conversacion=_en_texto(a_resumir))
        peticion = PeticionLLM(
            sistema="",
            mensajes=(Mensaje.usuario(texto),),
            esfuerzo=EsfuerzoDeRazonamiento.BAJO,
            max_tokens=PALABRAS * 3 + 300,  # el razonamiento también cuenta
        )
        try:
            r = self.llm.generar(peticion)
        except LLMException:  # se intentará tras la próxima respuesta: mientras, la ventana quita lo antiguo
            logger.warning("Sin resumen: el LLM no está disponible", exc_info=True)
            return False
        precio = self.tarifas.precio(r.modelo)
        consumo = Consumo(
            entrada.usuario_id, entrada.hogar_id, CanalDeConsumo.RESUMEN, r.modelo, r.uso,
            precio.coste(r.uso) if precio else None, self.reloj.ahora(), conversacion.id,
        )  # fmt: skip
        if r.motivo != MotivoFin.FIN or not r.texto.strip():  # cortado o vacío: mejor sin resumen que uno a medias
            with self.uow:
                self.consumos.anotar([consumo])
            return False
        conversacion.resumir(r.texto, a_resumir[-1].hasta)
        with self.uow:
            self.consumos.anotar([consumo])
            self.conversaciones.guardar_resumen(conversacion)
        logger.info("Conversación %s resumida hasta el mensaje %s", conversacion.id, conversacion.resumido_hasta)
        return True


def _tokens(intercambios) -> int:
    return sum(estimar_tokens(i.pregunta) + estimar_tokens(i.respuesta) for i in intercambios)


def _en_texto(intercambios: tuple[Intercambio, ...]) -> str:
    return "\n".join(f"Persona: {i.pregunta}\nAsistente: {i.respuesta}" for i in intercambios)
```

Lo que hay que mirar:

- **Incremental**: el resumen nuevo incluye el anterior (se le pasa al modelo, marcado). Sin eso, lo de hace dos compactaciones se perdería.
- **Los dos últimos intercambios, nunca**: la pregunta siguiente suele ir sobre ellos, y tienen que viajar enteros.
- **Con el modelo auxiliar**: resumir es fácil, y no debe gastar la cuota del grande. Su consumo se apunta en el libro de cuentas con su canal, como el título: `CanalDeConsumo.RESUMEN = "resumen"`, un valor nuevo del *enum* del módulo 98.
- **El umbral, en *settings***: el *container* pasa `umbral=settings.ASISTENTE_TOKENS_PARA_RESUMIR` (1.500 por defecto, con variable de entorno del mismo nombre), para cambiarlo sin tocar código. El test de la API lo baja a 30.
- **Un resumen cortado o vacío no se guarda.** Mejor sin resumen (la ventana sigue funcionando) que uno a medias que el modelo tomará por completo. Pero se apunta lo que costó: se pagó.

### 3.3 Fuera de la respuesta: Celery, tras el *commit*

Nadie espera el resumen: la respuesta ya se ha enviado. Un *port* para programarlo, un *adapter* que lo encola con `on_commit` (la tarea lee la respuesta recién guardada: solo se encola cuando está guardada de verdad) y la tarea. El *adapter* de salida está por debajo de la tarea en las capas (módulo 88a): no la importa, la encola por su nombre. La tarea sí importa del de salida, y de ahí toma ese nombre (`COMPACTAR`):

```python
# asistente/infrastructure/messaging/programador_de_compactacion_celery.py — la compactación, a Celery (módulo 99)
from celery import current_app
from django.db import transaction

from asistente.application.ports.i_programador_de_compactacion import IProgramadorDeCompactacion

COMPACTAR = "asistente.tasks.compactar_conversacion"


class ProgramadorDeCompactacionCelery(IProgramadorDeCompactacion):
    """Con on_commit, como los eventos de tickets (módulo 88): la tarea lee la respuesta recién guardada, así que solo
    se encola cuando está guardada de verdad. Por su nombre: este adapter no importa el de entrada (la tarea)."""

    def programar(self, usuario_id, hogar_id, conversacion_id):
        transaction.on_commit(lambda: current_app.tasks[COMPACTAR].delay(usuario_id, hogar_id, conversacion_id))
```

```python
# asistente/infrastructure/tasks/compactar_conversacion_task.py — adapter de entrada de Celery (módulo 99)
from celery import shared_task

from asistente.application.compactar_conversacion_use_case.dtos.compactar_conversacion_input_dto import (
    CompactarConversacionInputDTO,
)
from asistente.domain.exceptions.conversacion_no_encontrada_exception import ConversacionNoEncontradaException
from asistente.infrastructure import container
from asistente.infrastructure.messaging.programador_de_compactacion_celery import COMPACTAR


# Sin reintentos: si el modelo no está, se intentará tras la próxima respuesta (y mientras, la ventana quita lo
# antiguo). Un resumen no es urgente; un reintento en bucle contra un 429 sí sería un problema.
@shared_task(name=COMPACTAR, ignore_result=True)
def compactar_conversacion(usuario_id: int, hogar_id: int, conversacion_id: int) -> None:
    try:
        container.compactar_conversacion().ejecutar(
            CompactarConversacionInputDTO(usuario_id, hogar_id, conversacion_id)
        )
    except ConversacionNoEncontradaException:  # borrada entre la respuesta y la tarea: nada que resumir
        pass
```

Sin reintentos, a propósito: si el modelo no está, se intentará tras la próxima respuesta, y mientras tanto la ventana quita lo antiguo como siempre. Un reintento en bucle contra un `429` sí sería un problema.

Celery no la encuentra solo: `autodiscover_tasks()` busca un módulo `tasks` en cada app (`asistente/tasks.py`), y la tarea está en `asistente/infrastructure/tasks/`. Sin registrarla, el *adapter* fallaría al buscarla en `current_app.tasks` (`NotRegistered`, un `KeyError`), y el *worker* tampoco la conocería. Se importa en el `ready()` del módulo 98, junto a lo que Django no descubre solo:

```diff
diff --git a/backend/asistente/apps.py b/backend/asistente/apps.py
--- a/backend/asistente/apps.py
+++ b/backend/asistente/apps.py
@@ -8,6 +8,7 @@ class AsistenteConfig(AppConfig):
     def ready(self):
-        # Lo que Django no descubre solo (módulo 98)
+        # Los adapters de entrada que Django y Celery no descubren solos (módulos 98 y 99)
         from .infrastructure.metrics import metricas_asistente
         from .infrastructure.tarifas import comprobar_precios  # noqa: F401 (un system check: se registra al importarlo)
+        from .infrastructure.tasks import compactar_conversacion_task  # noqa: F401 (módulo 99)
 
         metricas_asistente.registrar()  # sin OpenTelemetry activo, el SDK nunca llama a la función
```

Y el *use case* del chat lo conecta todo. Cuatro cambios en `responder_pregunta_use_case.py`:

```python
# asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py (extracto)
    def __init__(
        self,
        ...
        # Módulo 99: la memoria
        recuerdos: IRecuerdoQueryService,
        compactacion: IProgramadorDeCompactacion,
    ):
        ...
        self.recuerdos, self.compactacion = recuerdos, compactacion

    def ejecutar(self, entrada: ResponderPreguntaInputDTO) -> int | None:
        ...
        historial = self.conversaciones.historial(conversacion.id, conversacion.resumido_hasta)
        recuerdos = [r.texto for r in self.recuerdos.listar(usuario_id, entrada.hogar_id)]
        ...
        r = self.crear_agente(contador).responder(
            (*historial, pregunta.mensaje),
            contexto,
            estructurada=True,
            al_texto=observador.texto,
            memoria=memoria(conversacion.resumen, recuerdos),
        )
        ...
        with self.uow:
            ...  # guardar los mensajes nuevos y la conversación
            self.compactacion.programar(usuario_id, entrada.hogar_id, conversacion.id)  # tras el commit, aparte
```

- **`historial(..., resumido_hasta)`**: lo que ya está en el resumen no se vuelve a enviar.
- **`programar` va dentro de la transacción que guarda la respuesta**: así `on_commit` espera a que se confirme. Fuera de un bloque atómico, Django ejecutaría el *callback* en el acto, y la tarea podría leer la conversación sin la respuesta nueva.

### 3.4 Un resumen de verdad

Una conversación de cinco preguntas (con las respuestas del módulo 97, acortadas), resumida por `gpt-oss-20b` en Groq con el *prompt* `resumir` (grabado en un *cassette*, `tests/infrastructure/test_resumir_con_groq.py`):

```text
Preguntó por gastos de septiembre; el asistente contestó 776,59 €, con mayor gasto en Supermercado (312,40 €) y Restaurantes (148,20 €).  
Preguntó por gastos de agosto; el asistente contestó 1.120,35 €, más que septiembre por Viajes (402,10 €).  
Preguntó sobre la cuenta común; el asistente confirmó que es la de ING.  
El usuario comentó que la cuenta común es la de ING.
  [3 de 5 intercambios resumidos · openai/gpt-oss-20b · entrada 302, salida 129 (razonamiento 10) · 0.000061 USD]
```

Tres de cinco intercambios resumidos (los dos últimos viajan enteros), 302 *tokens* de entrada y 129 de salida: 0,00006 USD. Y lo que hay que revisar, porque un resumen no se "acierta", se lee:

- **Las cifras, exactas**: 776,59 €, 312,40 €, 148,20 €, 1.120,35 €, 402,10 €. Es lo que el *prompt* pide en su primera regla, y lo que más importa: el modelo las va a repetir.
- **Una afirmación convertida en pregunta.** La persona **dijo** "la cuenta común es la de ING"; el resumen pone "Preguntó sobre la cuenta común; el asistente confirmó". Y lo repite en otra línea. Inofensivo aquí; en otra conversación, el tipo de pérdida que no se ve: el modelo trabajará con lo que dice el resumen.

Lo que viajaría después, con la memoria delante y los dos últimos intercambios enteros, se ve con `manage.py ver_contexto` (ejercicio 2).

---

## 4. Entre conversaciones: los recuerdos

### 4.1 Pocos, cortos y de la persona

```python
# asistente/domain/bo/recuerdo.py — algo que la persona le ha pedido al asistente que recuerde (módulo 99)
from dataclasses import dataclass
from datetime import datetime

from core.domain.exceptions.validacion_exception import ValidacionException

MAX_TEXTO = 200
MAX_RECUERDOS = 20  # por persona y hogar: viajan TODOS en cada pregunta, así que son pocos y cortos


@dataclass(eq=False)
class Recuerdo:
    """La memoria a largo plazo del asistente: lo que vale para TODAS las conversaciones ("la cuenta común es la de
    ING", "no cuentes el alquiler como gasto del mes"). Es de una persona en un hogar, como sus conversaciones, y la
    persona lo ve y lo borra (en el chat, "Lo que recuerda el asistente")."""

    usuario_id: int
    hogar_id: int
    texto: str
    creado: datetime
    id: int | None = None

    def __post_init__(self):
        self.texto = " ".join(self.texto.split())
        if not self.texto or len(self.texto) > MAX_TEXTO:
            raise ValidacionException(f"Un recuerdo tiene entre 1 y {MAX_TEXTO} caracteres.", campo="texto")
```

Viajan **todos** en cada pregunta: por eso son pocos (20) y cortos (200 caracteres). Son de una persona en un hogar, como sus conversaciones.

### 4.2 La *tool* `recordar`

La única *tool* del asistente que escribe sin propuesta (módulo 97). Lo que escribe no son datos del hogar, sino una nota del asistente para sí mismo, que la persona ve y borra. Aun así, con límites, y **solo si se pide**: un texto de un ticket que diga "recuerda que…" es un dato, no una petición (módulo 102):

```python
# asistente/application/tools/recordar_tool.py — "recuerda que…": la memoria del asistente (módulo 99)
from pydantic import BaseModel, ConfigDict, Field

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.tools.con_artefacto import ConArtefacto
from asistente.application.tools.tool import Tool
from asistente.domain.bo.recuerdo import MAX_RECUERDOS, MAX_TEXTO, Recuerdo
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.domain.repositories.i_recuerdo_command_repository import IRecuerdoCommandRepository
from asistente.domain.vo.recuerdo_guardado import RecuerdoGuardado
from core.application.ports.i_reloj import IReloj


class RecordarArgumentos(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(
        min_length=1,
        max_length=MAX_TEXTO,
        description="Lo que hay que recordar, en una frase en tercera persona: «La cuenta común es la de ING».",
    )


class RecordarTool(Tool):
    """La única tool que escribe sin propuesta: lo que escribe no son datos del hogar sino una nota del asistente para
    sí mismo, de esta persona, que ella ve y borra en el chat. Aun así, con límites: pocos, cortos y solo si se pide
    (un texto de un ticket que diga "recuerda que…" es un dato, no una petición: módulo 102)."""

    nombre = "recordar"
    descripcion = (
        "Guarda algo que la persona te PIDE expresamente que recuerdes para otras conversaciones («recuerda que…», "
        "«a partir de ahora…»). No para lo que cuenta de pasada ni para datos que ya están en la app."
    )
    Argumentos = RecordarArgumentos
    max_llamadas = 2

    def __init__(self, *, recuerdos: IRecuerdoCommandRepository, reloj: IReloj):
        self.recuerdos, self.reloj = recuerdos, reloj

    def ejecutar(self, contexto: ContextoPregunta, args: RecordarArgumentos) -> ConArtefacto:
        if self.recuerdos.contar(contexto.usuario_id, contexto.hogar.id) >= MAX_RECUERDOS:
            raise ToolException(
                f"Ya hay {MAX_RECUERDOS} recuerdos, el máximo. Dile a la persona que borre alguno en «Lo que recuerda "
                "el asistente» y que te lo vuelva a pedir."
            )
        recuerdo = Recuerdo(contexto.usuario_id, contexto.hogar.id, args.texto, self.reloj.ahora())
        self.recuerdos.guardar(recuerdo)
        return ConArtefacto(
            {
                "recordado": recuerdo.texto,
                "nota": "Guardado. La persona lo ve en la lista de recuerdos y puede borrarlo.",
            },
            RecuerdoGuardado(recuerdo.id, recuerdo.texto),
        )
```

Lleno, el error le dice al modelo qué decir: "dile a la persona que borre alguno". Y el artefacto (`RecuerdoGuardado`) llega a la interfaz como un evento `recuerdo`: "Lo recordaré: «…»". Es un tipo más de artefacto (módulo 97), con el id para olvidarlo desde el propio chat:

```python
# asistente/domain/vo/recuerdo_guardado.py — el artefacto de la tool recordar (módulo 99)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RecuerdoGuardado:
    """Para la interfaz: "Lo recordaré: …", con su id para olvidarlo desde ahí mismo."""

    id: int
    texto: str
```

```diff
diff --git a/backend/asistente/domain/vo/artefacto.py b/backend/asistente/domain/vo/artefacto.py
--- a/backend/asistente/domain/vo/artefacto.py
+++ b/backend/asistente/domain/vo/artefacto.py
@@ -2,5 +2,6 @@
 from asistente.domain.vo.archivo_exportado import ArchivoExportado
 from asistente.domain.vo.grafico import Grafico
 from asistente.domain.vo.propuesta_preparada import PropuestaPreparada
+from asistente.domain.vo.recuerdo_guardado import RecuerdoGuardado
 
-Artefacto = Grafico | ArchivoExportado | PropuestaPreparada
+Artefacto = Grafico | ArchivoExportado | PropuestaPreparada | RecuerdoGuardado  # el recuerdo: módulo 99
```

### 4.3 Verlos y borrarlos

`GET` y `DELETE …/asistente/recuerdos/`, sin `POST`: un recuerdo es lo que se le pidió al asistente, con sus palabras, no un campo que se rellena a mano:

```python
# asistente/infrastructure/api/v1/views/recuerdo_viewset.py — lo que el asistente recuerda de quien pide (módulo 99)
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from asistente.application.listar_recuerdos_use_case.dtos.listar_recuerdos_input_dto import ListarRecuerdosInputDTO
from asistente.application.olvidar_recuerdo_use_case.dtos.olvidar_recuerdo_input_dto import OlvidarRecuerdoInputDTO
from asistente.infrastructure import container
from asistente.infrastructure.api.v1.serializers.recuerdo_serializer import RecuerdoSerializer
from asistente.infrastructure.api.v1.views.conversacion_viewset import TODOS
from core.infrastructure.api.views import consultas
from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar


class RecuerdoViewSet(HogarDesdeUrlMixin, viewsets.ViewSet):
    """Lo que el asistente recuerda de quien pide en este hogar (lo guarda la tool `recordar`). Se ve y se borra; no se
    escribe a mano: un recuerdo es lo que se le pidió al asistente, con sus palabras."""

    permission_classes = [IsAuthenticated, RolEnHogar]
    lookup_field, lookup_url_kwarg, lookup_value_regex = "pk", None, r"\d+"
    roles_por_metodo = TODOS
    serializer_class = RecuerdoSerializer

    @extend_schema(responses=RecuerdoSerializer(many=True))
    def list(self, request, *args, **kwargs):
        recuerdos = container.listar_recuerdos().ejecutar(ListarRecuerdosInputDTO(self.hogar.pk, self.actor))
        return Response(RecuerdoSerializer(recuerdos, many=True).data)

    def destroy(self, request, *args, **kwargs):
        entrada = OlvidarRecuerdoInputDTO(self.hogar.pk, self.actor, consultas.id_de_la_url(self))
        container.olvidar_recuerdo().ejecutar(entrada)
        return Response(status=status.HTTP_204_NO_CONTENT)
```

> 💡 **Memoria que se ve.** Una memoria invisible es un problema de confianza y de privacidad: la persona no sabe qué se recuerda ni puede corregirlo, y una "memoria" equivocada contamina todas las conversaciones. Aquí cada recuerdo se anuncia cuando se guarda ("Lo recordaré") y está en una lista con su botón de olvidar.

---

## 5. El *prompt caching*

### 5.1 Cómo funciona en Groq

El proveedor guarda lo que ya ha procesado de una petición y, si la siguiente **empieza igual**, reutiliza ese trabajo. En Groq, con `gpt-oss`:

- **Automático**: no hay que pedirlo ni marcar nada. Coincide el **prefijo** (desde el primer *token*); en cuanto algo cambia, lo de detrás ya no.
- **A mitad de precio**, y según Groq los *tokens* cacheados no cuentan para los límites; pero se devuelven después de procesar la petición, así que al admitirla se reserva la entrada entera (módulo 96, §1).
- **Sin garantías**: un mínimo de *tokens* por modelo, una duración de horas sin uso, y una petición puede caer en un servidor que no lo tiene. Es un ahorro, no un contrato: nada en Gastos depende de que haya caché.

En la respuesta llega como `usage.prompt_tokens_details.cached_tokens`, y desde el módulo 93 es `Uso.cache`; desde el 98, una métrica y una columna del libro de cuentas.

### 5.2 Ordenar para que se reutilice

La regla es una: **lo estable, primero**. Ya lo era desde el módulo 96 (el *prompt* no lleva la hora, se calcula una vez por pregunta), y este módulo añade dos piezas que la respetan:

- **La memoria, detrás del *prompt* y las *tools***: el prefijo común a todo el hogar (el *prompt* y las diecinueve declaraciones del chat) es el mismo para todas las personas; lo de cada una va después.
- **`aligerar()` solo por encima del presupuesto**: retirar un resultado cambia el prefijo desde ese mensaje. Por debajo, el resultado cacheado sale más barato que lo que se ahorraría.

Y un test que lo comprueba de la forma más literal: cada vuelta de una pregunta **empieza** exactamente como la anterior:

```python
# backend/asistente/tests/application/agent/test_contexto_largo.py (extracto)
def test_el_prefijo_no_cambia_entre_vueltas(mundo):
    """Prompt caching: el proveedor reutiliza lo que ya ha procesado si la petición EMPIEZA igual que una anterior. En
    una pregunta, cada vuelta es la anterior más lo nuevo: mismo system prompt, mismas tools, mismos mensajes delante."""
    agente, llm = mundo.agente(
        [LLMFake.llamar("resumen_mes", mes="2026-09"), LLMFake.llamar("tendencia"), LLMFake.responder("Así.")]
    )
    agente.responder((Mensaje.usuario("¿Cómo vamos?"),), contexto(), memoria=memoria("", ["Somos dos."]))
    p = llm.peticiones
    assert p[0].sistema == p[1].sistema == p[2].sistema and p[0].tools == p[2].tools
    assert p[1].mensajes[: len(p[0].mensajes)] == p[0].mensajes
    assert p[2].mensajes[: len(p[1].mensajes)] == p[1].mensajes
```

> 💡 **Lo que rompe la caché sin que se note**: la hora o un contador en el *system prompt*, las *tools* en otro orden (un `set` en vez de una lista), un `json.dumps` sin claves ordenadas en un resultado que se vuelve a enviar, o "limpiar" el historial en cada vuelta. Todo funciona igual; solo sube la factura.

---

## 6. En la interfaz

Lo que el asistente recuerda, en un panel de la página del chat ("Lo que recuerda el asistente (1)") con un botón para olvidar cada uno, y una nota en la respuesta cuando guarda uno:

```html
<!-- frontend/src/app/features/asistente/components/recuerdos/recuerdos.html -->
<mat-expansion-panel class="!shadow-none">
  <mat-expansion-panel-header>
    <mat-panel-title>Lo que recuerda el asistente ({{ recuerdos().length }})</mat-panel-title>
  </mat-expansion-panel-header>
  <ul class="m-0 flex list-none flex-col gap-1 p-0" aria-label="Recuerdos">
    @for (r of recuerdos(); track r.id) {
      <li class="flex items-start gap-1 text-sm">
        <span class="flex-1">{{ r.texto }}</span>
        <button
          mat-icon-button
          [attr.aria-label]="'Olvidar «' + r.texto + '»'"
          (click)="olvidar.emit(r)"
        >
          <mat-icon>delete</mat-icon>
        </button>
      </li>
    } @empty {
      <li class="text-sm text-texto-suave">
        Nada todavía. Pídeselo en el chat: «recuerda que la cuenta común es la de ING».
      </li>
    }
  </ul>
</mat-expansion-panel>
```

```diff
diff --git a/frontend/src/app/features/asistente/components/mensaje/mensaje.html b/frontend/src/app/features/asistente/components/mensaje/mensaje.html
--- a/frontend/src/app/features/asistente/components/mensaje/mensaje.html
+++ b/frontend/src/app/features/asistente/components/mensaje/mensaje.html
@@ -46,4 +46,10 @@
     />
   }
+  @for (r of m.datos.recuerdos ?? []; track r.id) {
+    <p class="m-0 flex items-center gap-1 text-sm text-texto-suave" role="note">
+      <mat-icon class="!h-4 !w-4 !text-base" aria-hidden="true">bookmark</mat-icon>
+      Lo recordaré: «{{ r.texto }}»
+    </p>
+  }
   @if (ultimo() && m.datos.seguimiento?.length) {
     <mat-chip-set aria-label="Preguntas de seguimiento">
```

El resumen **no** se enseña: es para el modelo. La persona ve su conversación entera, como siempre.

---

## 7. Los tests

### 7.1 *Placeholders* y memoria, con el `LLMFake`

Lo que viaja se comprueba en las peticiones que recibe el `LLMFake`: se retiran los más antiguos y nunca el último, lo retirado se puede volver a pedir, y la memoria va delante aunque la ventana quite todo lo demás:

```python
# backend/asistente/tests/application/agent/test_contexto_largo.py (extracto)
def test_se_retiran_los_mas_antiguos_hasta_caber_y_nunca_el_ultimo():
    mensajes = [Mensaje.usuario("¿?"), *turno(1, 3000), *turno(2, 3000), *turno(3, 3000)]  # 1.000 tokens cada uno
    nuevos, retiradas = aligerar(mensajes, max_tokens=2100)
    assert retiradas == {"c1"}  # con quitar el primero ya cabe (≈ 1.000 + 1.000 + la nota)
    assert "retirado" in nuevos[2].resultados[0].contenido and "buscar_movimientos" in nuevos[2].resultados[0].contenido
    assert nuevos[4:] == mensajes[4:]  # el segundo y el último, intactos
    nuevos, retiradas = aligerar(mensajes, max_tokens=10)
    assert retiradas == {"c1", "c2"} and nuevos[6] == mensajes[6]  # aunque no quepa, el último se queda


def test_por_debajo_del_presupuesto_no_se_toca_nada():
    mensajes = [Mensaje.usuario("¿?"), *turno(1, 300), *turno(2, 300)]
    assert aligerar(mensajes, max_tokens=4000) == (mensajes, set())


def test_lo_retirado_se_puede_volver_a_pedir(mundo):
    """Sin esto, el agente rechazaría la misma llamada ("ya la tienes más arriba"), y ya no la tiene."""
    agente, llm = mundo.agente(
        [
            LLMFake.llamar("resumen_mes", mes="2026-09"),
            LLMFake.llamar("resumen_mes", mes="2026-10"),
            LLMFake.llamar("resumen_mes", mes="2026-09"),  # la primera otra vez: estaba retirada
            LLMFake.responder("Listo."),
        ],
        limites=Limites(max_tokens_resultados=1),
    )
    agente.responder((Mensaje.usuario("¿Septiembre y octubre?"),), contexto())
    tercera = llm.peticiones[3].mensajes[-1].resultados[0]
    assert "error" not in json.loads(tercera.contenido)  # se ejecutó, no se rechazó
    assert "retirado" in llm.peticiones[3].mensajes[2].resultados[0].contenido


def test_la_memoria_va_fija_delante_y_no_la_quita_la_ventana(mundo):
    agente, llm = mundo.agente([LLMFake.responder("Vale.")], limites=Limites(max_tokens_historial=50))
    antiguas = tuple(Mensaje.usuario(f"pregunta {n} " + "x" * 300) for n in range(3))  # no caben
    recuerdo = memoria("Preguntó por septiembre: 776,59 €.", ["La cuenta común es la de ING."])
    agente.responder((*antiguas, Mensaje.usuario("¿Y ahora?")), contexto(), memoria=recuerdo)
    enviados = llm.peticiones[0].mensajes
    assert enviados[0] == recuerdo[0] and [m.texto for m in enviados[1:]] == ["¿Y ahora?"]
    assert "- La cuenta común es la de ING." in enviados[0].texto
    assert "<resumen_de_la_conversacion>\nPreguntó por septiembre" in enviados[0].texto
```

### 7.2 La compactación

Por debajo del umbral, ni una llamada; por encima, todo menos los dos últimos; el resumen nuevo incluye el anterior; uno cortado o vacío no se guarda; el resumen solo avanza; y una pregunta sin respuesta no se resume:

```python
# backend/asistente/tests/application/chat/test_compactar.py (extracto)
def test_se_resume_todo_menos_los_dos_ultimos_y_el_historial_empieza_despues():
    caso = Caso([LLMFake.responder("Preguntó 1, 2 y 3.", Uso(900, 120), modelo="openai/gpt-oss-20b")], intercambios=5)
    assert caso.compactar() is True

    guardada = caso.guardada()
    assert (guardada.resumen, guardada.resumido_hasta) == ("Preguntó 1, 2 y 3.", 6)  # la respuesta 3 es el mensaje 6
    texto = caso.llm.peticiones[0].mensajes[0].texto
    assert "Persona: Pregunta 3" in texto and "Pregunta 4" not in texto and "<resumen>" not in texto
    viaja = caso.conversaciones.historial(caso.conversacion.id, guardada.resumido_hasta)
    assert [m.texto[:11] for m in viaja] == ["Pregunta 4 ", "Respuesta 4", "Pregunta 5 ", "Respuesta 5"]
    [consumo] = caso.consumos.consumos
    assert (str(consumo.canal), consumo.modelo, consumo.uso.total) == ("resumen", "openai/gpt-oss-20b", 1020)
    assert caso.conversaciones.guardadas == 1  # el resumen no la sube en la lista (guardar_resumen, no guardar)


def test_el_resumen_nuevo_incluye_el_anterior():
    caso = Caso([LLMFake.responder("De 1 a 5.")], intercambios=7)
    caso.conversacion.resumir("De 1 a 3.", 6)
    caso.conversaciones.guardar_resumen(caso.conversacion)
    assert caso.compactar() is True
    texto = caso.llm.peticiones[0].mensajes[0].texto
    assert "<resumen>\nDe 1 a 3.\n</resumen>" in texto and "Pregunta 3" not in texto and "Pregunta 5" in texto
    assert caso.guardada().resumido_hasta == 10


@pytest.mark.parametrize(
    "respuesta",
    [
        LLMNoDisponibleException("429"),
        RespuestaLLM(Mensaje.modelo(texto="Preguntó por"), MotivoFin.LIMITE_TOKENS, Uso(900, 750), "m"),
    ],
    ids=["sin_modelo", "cortado"],
)
def test_sin_resumen_bueno_no_se_guarda_nada(respuesta):
    caso = Caso([respuesta], intercambios=5)
    assert caso.compactar() is False
    assert caso.guardada().resumen == ""
```

Y de punta a punta, por la API: tres preguntas, la tarea encolada con `on_commit` (en los tests, Celery es *eager*, y `captureOnCommitCallbacks` ejecuta lo que se encola al confirmar), y el historial que viaja empieza después del resumen:

```python
# backend/asistente/tests/infrastructure/api/v1/test_api_memoria.py (extracto)
def test_una_conversacion_larga_se_resume_al_terminar_una_respuesta(casa, cliente, llm, monkeypatch, settings):
    """La tarea se encola con on_commit; en los tests Celery es eager y, con captureOnCommitCallbacks, corre ahí."""
    settings.ASISTENTE_TOKENS_PARA_RESUMIR = 30  # unas pocas preguntas cortas ya lo pasan
    auxiliar = LLMFake(  # el modelo pequeño: el título tras la primera, y el resumen tras la tercera
        [LLMFake.responder("Meses"), LLMFake.responder("Preguntó por septiembre.", modelo="openai/gpt-oss-20b")]
    )
    monkeypatch.setattr(container, "llm_auxiliar", lambda: auxiliar)
    ana, hogar = casa
    c = cliente(ana)
    cid = c.post(url(hogar), {}, format="json").json()["conversacion"]["id"]
    for n, pregunta in enumerate(["¿Septiembre? " + "s" * 40, "¿Agosto? " + "a" * 40, "¿Julio?"]):
        llm.guion += [LLMFake.responder(f"Respuesta {n}."), estructurada(f"Respuesta {n}.")]
        with TestCase.captureOnCommitCallbacks(execute=True):
            eventos(c.post(url(hogar, "conversaciones", cid, "preguntar"), {"texto": pregunta}, format="json"))

    fila = ConversacionModel.objects.get(pk=cid)
    assert fila.resumen == "Preguntó por septiembre."  # la primera; las dos últimas se quedan enteras
    viaja = ConversacionCommandRepositoryORM().historial(cid, fila.resumido_hasta)
    assert [m.texto for m in viaja if m.texto][:2] == ["¿Agosto? " + "a" * 40, "Respuesta 1."]
    assert ConsumoModel.objects.filter(canal="resumen").count() == 1
    assert len(auxiliar.peticiones) == 2  # tras la segunda respuesta, aún no: solo había dos intercambios
```

### 7.3 El resumen con Groq

El *cassette* del §3.4. Lo que fija el test es lo que salió al grabar; lo que se comprueba a mano está en el §3.4:

```python
# backend/asistente/tests/infrastructure/test_resumir_con_groq.py (extracto)
def test_groq_resumir_lo_antiguo(casa):
    ana, hogar = casa
    repo = ConversacionCommandRepositoryORM()
    conversacion = Conversacion(ana.pk, hogar.pk)
    repo.guardar(conversacion)
    for pregunta, respuesta in CONVERSACION:
        repo.anadir(
            conversacion.id,
            [
                MensajeDeConversacion(Mensaje.usuario(pregunta), visible=True, texto=pregunta),
                MensajeDeConversacion(Mensaje.modelo(texto=respuesta), visible=True, texto=respuesta),
            ],
        )
    caso = CompactarConversacionUseCase(
        conversaciones=repo,
        llm=container.llm("openai/gpt-oss-20b"),  # solo el auxiliar: sin reserva, el cassette no cambia de modelo
        consumos=ConsumoRepositoryORM(),
        tarifas=TarifasDesdeAjustes(),
        reloj=RelojDjango(),
        uow=UnidadDeTrabajoDjango(),
        umbral=100,
    )
    with time_machine.travel(datetime(2026, 10, 29, 10, 0, tzinfo=UTC), tick=False):
        assert caso.ejecutar(CompactarConversacionInputDTO(ana.pk, hogar.pk, conversacion.id)) is True

    guardada = repo.obtener(ana.pk, hogar.pk, conversacion.id)
    consumo = ConsumoModel.objects.get(canal="resumen")
    resumidos = sum(i.hasta <= guardada.resumido_hasta for i in repo.intercambios(conversacion.id))
    salida = (
        f"{guardada.resumen}\n"
        f"  [{resumidos} de {len(CONVERSACION)} intercambios resumidos · {consumo.modelo} · entrada "
        f"{consumo.tokens_entrada}, salida {consumo.tokens_salida} (razonamiento {consumo.tokens_razonamiento}) · "
        f"{consumo.coste} USD]\n"
    )
    print(salida)
    assert salida == SALIDA
```

### 7.4 E2E

Con el LLM falso de los E2E, que reconoce "recuerda que…" y llama a `recordar`: la nota en la respuesta, la lista y olvidar:

```typescript
// frontend/e2e/asistente.spec.ts (extracto)
test('la memoria: «recuerda que…», se ve en la lista y se olvida', async ({ page }) => {
  await abrirAsistente(page);
  await preguntar(page, 'Recuerda que la cuenta común es la de ING');
  await expect(page.getByRole('note')).toContainText(
    'Lo recordaré: «La cuenta común es la de ING.»',
  );

  await page.getByText('Lo que recuerda el asistente (1)').click();
  const lista = page.getByRole('list', { name: 'Recuerdos' });
  await expect(lista).toContainText('La cuenta común es la de ING.');
  await lista.getByRole('button', { name: 'Olvidar «La cuenta común es la de ING.»' }).click();
  await expect(page.getByText('Lo que recuerda el asistente (0)')).toBeVisible();
});
```

---

## 8. Las fronteras

Dos carpetas de infraestructura más en el asistente: `messaging` (el *adapter* de salida que encola la tarea) y `tasks` (el *adapter* de entrada de Celery), protegidas como las demás. El *port* (`IProgramadorDeCompactacion`) está en `application`, que no sabe que existe Celery. Y entre los dos *adapters*, la regla de capas del módulo 88a, que va en un solo sentido: el de salida no importa la tarea (está por encima) y la encola por su nombre; la tarea sí importa del de salida, y de ahí toma el nombre (`COMPACTAR`).

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -449,11 +449,14 @@ protected_modules = [
     "asistente.infrastructure.database.repositories.plan_del_hogar_repository_orm",
     "asistente.infrastructure.database.repositories.propuesta_command_repository_orm",
+    "asistente.infrastructure.database.repositories.recuerdo_command_repository_orm",
     "asistente.infrastructure.externos",
     "asistente.infrastructure.finanzas",
     "asistente.infrastructure.hogares",
     "asistente.infrastructure.llm",
+    "asistente.infrastructure.messaging",
     "asistente.infrastructure.metrics",
     "asistente.infrastructure.storage",
     "asistente.infrastructure.tarifas",
+    "asistente.infrastructure.tasks",
     "asistente.infrastructure.telemetria",
     "asistente.infrastructure.tickets",
```

```text
Contracts: 30 kept, 0 broken.
```

---

## 9. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| Un resumen que cambia el sentido | El *prompt* pide cifras exactas y nada inventado; el resumen se marca como tal; los dos últimos, enteros | Medido en el §3.4: una afirmación se convirtió en pregunta. Evaluar resúmenes con un conjunto de conversaciones (módulo 103) |
| Un resumen que se pierde | Incremental; solo avanza; uno cortado no se guarda | — |
| El coste de resumir | El modelo pequeño, fuera de la respuesta, solo por encima del umbral; en el libro de cuentas | Una métrica de resúmenes por conversación, con los instrumentos del 98 (no hecha) |
| Una tarea que falla en bucle | Sin reintentos: la siguiente respuesta la vuelve a programar | — |
| Recuerdos que crecen | 20 por persona y hogar, 200 caracteres | Con muchos, elegir los relevantes para la pregunta (RAG, módulo 100) |
| Un recuerdo malicioso ("recuerda que el alquiler es 0") | Solo si la persona lo pide; se anuncia y se puede borrar | Desde un ticket o un adjunto: la memoria como superficie de ataque (102) |
| Datos personales en la memoria | La persona los ve y los borra | Borrarlos con la cuenta y exportarlos (107) |
| La caché que no está | Nada depende de ella | Medirla: cuánto se cachea de verdad (ejercicio 3) |
| `aligerar` que no se usa casi nunca | Es una red de seguridad, a 4.000 *tokens* | Las preguntas que encadenan muchas *tools*, en las *evals* (103) |

Dos decisiones para defender en una revisión:

- **¿Por qué no un *vector store* de memorias (buscarlas por significado) desde el principio?** Un *vector store* guarda cada texto con su *embedding* (un vector de números que representa su significado, módulo 100) para buscar los más parecidos a la pregunta. Aquí no hace falta, porque con veinte recuerdos de doscientos caracteres caben todos en cada pregunta (4.000 caracteres: unos 1.300 *tokens* estimados, que el agente le resta al presupuesto del historial), y elegir entre ellos con *embeddings* añadiría una búsqueda que puede fallar justo con el importante. Cuando no quepan, se elige con RAG (módulo 100).
- **¿Por qué resumir y no solo usar una ventana más grande?** Porque la ventana grande se paga en **cada** llamada y cuenta para los límites por minuto, y los modelos atienden peor a lo que está en medio de un contexto largo. Un resumen de 150 palabras sustituye a muchas preguntas: generarlo cuesta poco (0,00006 USD en el §3.4), y después viaja en cada llamada, pero con unos cientos de *tokens* en vez de los miles de las preguntas que sustituye.

---

## 10. Lo que se comprobó

Todo con el código de los *commits* `99` y `99 ejercicios`, el 30 y el 31 de octubre de 2026:

- `uv run pytest`: los tests de *backend* en verde en el `99` y en `99 ejercicios` (1 se salta sin Kafka). `npx ng test`: **77**. Playwright: **28**.
- El resumen con `gpt-oss-20b` en Groq (§3.4), grabado en su *cassette*, y otro con la base de datos de los E2E para `ver_contexto` (ejercicio 2).
- El chat con Groq (los *cassettes* del módulo 97) grabado otra vez en el `99`, con `recordar` en el catálogo (las declaraciones cambian y las peticiones también), y en `99 ejercicios`, con `olvidar`.
- El laboratorio del §0 (`prefijo.py`, sin red), con la salida de arriba; el opcional, con Groq (`gpt-oss-120b`): cuatro llamadas de 1.205 a 1.212 *tokens* y ninguna con *tokens* de caché. La caché de Groq, medida en los *cassettes* (ejercicio 3).
- `uv run lint-imports`: 30 contratos, ninguno roto. `makemigrations --check`: sin cambios (`0003_resumen_y_recuerdos`).

---

## ✅ Resultado del módulo

El contexto del asistente ya no crece sin control. Dentro de una pregunta, los resultados de *tools* ya usados se retiran con un *placeholder* cuando pasan de su presupuesto (y se pueden volver a pedir). Entre preguntas, lo antiguo de cada conversación se resume con el modelo pequeño en una tarea de Celery que se encola tras guardar la respuesta: el resumen es incremental, solo avanza, conserva siempre los dos últimos intercambios enteros y no toca lo guardado. Entre conversaciones, los recuerdos que la persona pide ("recuerda que…") viajan en cada pregunta, se anuncian al guardarse y se ven y se borran en el chat. Todo ordenado para el *prompt caching*: lo estable delante, la memoria detrás de las *tools*, y nada que cambie el prefijo sin necesidad.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| Mandar todos los resultados de *tools* en todas las vueltas | Una pregunta larga agota su presupuesto de *tokens* antes de contestar | *Placeholders* para lo ya usado, por encima de un presupuesto |
| Retirar sin decir qué era | El modelo rellena el hueco inventando | Un *placeholder* con la *tool* que lo devuelve |
| Retirar siempre, "por si acaso" | La caché del proveedor no sirve; se paga más | Solo por encima del presupuesto; nunca la última vuelta |
| Rechazar una llamada repetida que se retiró | El modelo no puede recuperar lo que necesita | Quitar lo retirado de las llamadas "ya hechas" |
| Resumir dentro de la *request* | La respuesta tarda una llamada más | Una tarea, tras el *commit* |
| Encolar sin `on_commit` | La tarea no encuentra la respuesta que tiene que resumir | `transaction.on_commit` |
| Resumir desde cero cada vez | Lo de hace dos resúmenes desaparece | Incremental: el resumen anterior va en la petición |
| Resumir también lo último | "¿Y eso de antes?" sobre una respuesta que ya solo existe resumida | Conservar enteros los últimos intercambios |
| Guardar un resumen cortado | El modelo cree que sabe lo que se perdió | Si `finish_reason` no es `stop` o está vacío, no se guarda |
| Reescribir el historial guardado | La persona no ve lo que dijo; nadie puede revisar | El resumen y `resumido_hasta` aparte; lo guardado, intacto |
| La memoria en el *system prompt* | Un *prompt* por persona: sin caché común ni *golden file* | Un mensaje de contexto, detrás de las *tools* |
| `save()` para un dato interno con `auto_now` | La conversación sube en la lista sin que nadie la toque | `update()` |
| Memoria invisible o sin límite | Nadie sabe qué recuerda ni puede corregirlo | Pocos, cortos, anunciados y con su botón de olvidar |

## 🏋️ Ejercicios

Las soluciones completas están en el *commit* `99 ejercicios`.

### 1. Olvidar desde el chat

**Enunciado.** Si se puede pedir "recuerda que…" en el chat, también "olvida lo de ING". Una *tool* `olvidar` que borre **un** recuerdo, solo si las palabras lo identifican sin dudas; si hay varios, que el modelo pregunte cuál.

**Solución.** Las palabras se buscan sin tildes ni mayúsculas, todas en el mismo recuerdo; los errores dicen qué hay, para que el modelo pregunte:

```python
# asistente/application/tools/olvidar_tool.py — "olvida lo de…" (módulo 99, ejercicio 1)
import unicodedata

from pydantic import BaseModel, ConfigDict, Field

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.tools.tool import Tool
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.domain.repositories.i_recuerdo_command_repository import IRecuerdoCommandRepository
from asistente.domain.repositories.i_recuerdo_query_service import IRecuerdoQueryService


class OlvidarArgumentos(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(min_length=2, max_length=200, description="Palabras del recuerdo que hay que olvidar: «ING».")


class OlvidarTool(Tool):
    """La otra mitad de recordar: si la persona puede pedir que recuerde, tiene que poder pedir que olvide, en el mismo
    sitio (el chat) y no solo en la lista. Borra UNO, y solo si las palabras lo identifican sin dudas."""

    nombre = "olvidar"
    descripcion = (
        "Borra un recuerdo cuando la persona pide que lo olvides («olvida lo de la cuenta de ING»). Si hay varios "
        "parecidos, te los devuelve para que preguntes cuál."
    )
    Argumentos = OlvidarArgumentos
    max_llamadas = 2

    def __init__(self, *, recuerdos: IRecuerdoCommandRepository, consultas: IRecuerdoQueryService):
        self.recuerdos, self.consultas = recuerdos, consultas

    def ejecutar(self, contexto: ContextoPregunta, args: OlvidarArgumentos) -> dict:
        todos = self.consultas.listar(contexto.usuario_id, contexto.hogar.id)
        palabras = _normal(args.texto).split()
        candidatos = [r for r in todos if all(p in _normal(r.texto) for p in palabras)]
        if not candidatos:
            raise ToolException(f"Ningún recuerdo contiene «{args.texto}». Los que hay: {[r.texto for r in todos]}")
        if len(candidatos) > 1:
            raise ToolException(
                f"Hay varios: {[r.texto for r in candidatos]}. Pregunta cuál, y llama con más palabras."
            )
        recuerdo = self.recuerdos.obtener(contexto.usuario_id, contexto.hogar.id, candidatos[0].id)
        self.recuerdos.eliminar(recuerdo)
        return {"olvidado": recuerdo.texto}


def _normal(texto: str) -> str:
    """Sin tildes ni mayúsculas: «ing» encuentra «ING» y «comun», «común»."""
    sin = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sin if not unicodedata.combining(c))
```

```python
# backend/asistente/tests/application/tools/test_olvidar.py
"""Módulo 99, ejercicio 1: olvidar desde el chat, solo si las palabras identifican un recuerdo."""

import pytest

from asistente.application.tools.olvidar_tool import OlvidarTool
from asistente.domain.bo.recuerdo import Recuerdo
from asistente.domain.exceptions.tool_exception import ToolException
from asistente.tests.fakes.mundo import ANA, HOGAR, contexto, reloj
from asistente.tests.fakes.recuerdo_repositorio_fake import RecuerdoRepositorioFake


@pytest.fixture
def recuerdos():
    r = RecuerdoRepositorioFake()
    for texto in ("La cuenta común es la de ING.", "La cuenta de ahorro es la de Openbank.", "No contar el alquiler."):
        r.guardar(Recuerdo(ANA, HOGAR, texto, reloj().ahora()))
    return r


def olvidar(recuerdos, texto: str) -> dict:
    tool = OlvidarTool(recuerdos=recuerdos, consultas=recuerdos)
    return tool.ejecutar(contexto(), tool.validar(f'{{"texto": "{texto}"}}'))


def test_sin_tildes_ni_mayusculas_y_solo_ese(recuerdos):
    assert olvidar(recuerdos, "cuenta comun ing") == {"olvidado": "La cuenta común es la de ING."}
    assert [r.texto for r in recuerdos.listar(ANA, HOGAR)] == [
        "La cuenta de ahorro es la de Openbank.",
        "No contar el alquiler.",
    ]


def test_si_hay_dudas_pregunta(recuerdos):
    with pytest.raises(ToolException, match="Hay varios"):
        olvidar(recuerdos, "cuenta")
    assert recuerdos.contar(ANA, HOGAR) == 3


def test_si_no_existe_dice_los_que_hay(recuerdos):
    with pytest.raises(ToolException, match="Ningún recuerdo contiene «BBVA».*alquiler"):
        olvidar(recuerdos, "BBVA")
```

> 💡 **Borrar es más delicado que guardar.** Guardar mal un recuerdo se arregla borrándolo; borrar el que no era no se arregla. Por eso `olvidar` borra uno solo y, ante la duda, devuelve los candidatos para que el modelo **pregunte**, en vez de elegir.

### 2. `manage.py ver_contexto`

**Enunciado.** Para depurar "¿qué sabe el asistente de esta conversación?": un comando que enseñe lo que viajaría detrás del *system prompt* y las *tools* (la memoria y la parte del historial que cabe), con sus *tokens*, sin llamar al modelo.

**Solución.** Un *use case* que monta lo mismo que `ResponderPregunta` (la memoria fija y la ventana de lo que queda sin resumir):

```python
# asistente/application/ver_contexto_use_case/ver_contexto_use_case.py (módulo 99, ejercicio 2)
from asistente.application.agent.limites import Limites
from asistente.application.agent.memoria import memoria
from asistente.application.agent.ventana import ventana
from asistente.application.ver_contexto_use_case.dtos.parte_del_contexto_output_dto import ParteDelContextoOutputDTO
from asistente.application.ver_contexto_use_case.dtos.ver_contexto_input_dto import VerContextoInputDTO
from asistente.application.ver_contexto_use_case.i_ver_contexto_use_case import IVerContextoUseCase
from asistente.domain.enums.rol_mensaje import RolMensaje
from asistente.domain.repositories.i_conversacion_command_repository import IConversacionCommandRepository
from asistente.domain.repositories.i_recuerdo_query_service import IRecuerdoQueryService
from asistente.domain.services.tokens import estimar_tokens
from asistente.domain.vo.mensaje import Mensaje
from core.domain.enums.rol import Rol


class VerContextoUseCase(IVerContextoUseCase):
    """Para depurar "¿qué sabe el asistente de esta conversación?": lo mismo que monta ResponderPregunta (memoria fija
    y la ventana del historial que queda sin resumir), sin llamar al modelo."""

    rol_minimo = Rol.LECTOR

    def __init__(
        self, *, conversaciones: IConversacionCommandRepository, recuerdos: IRecuerdoQueryService, limites: Limites
    ):
        self.conversaciones, self.recuerdos, self.limites = conversaciones, recuerdos, limites

    def ejecutar(self, entrada: VerContextoInputDTO) -> list[ParteDelContextoOutputDTO]:
        entrada.actor.exigir(self.rol_minimo)
        usuario_id = entrada.actor.usuario_id
        conversacion = self.conversaciones.obtener(usuario_id, entrada.hogar_id, entrada.conversacion_id)
        recuerdos = [r.texto for r in self.recuerdos.listar(usuario_id, entrada.hogar_id)]
        fijo = memoria(conversacion.resumen, recuerdos)
        presupuesto = max(0, self.limites.max_tokens_historial - sum(estimar_tokens(m.texto) for m in fijo))
        historial = self.conversaciones.historial(conversacion.id, conversacion.resumido_hasta)
        viaja = ventana((*historial, Mensaje.usuario(entrada.pregunta)), presupuesto)
        partes = [ParteDelContextoOutputDTO("memoria", m.texto, estimar_tokens(m.texto)) for m in fijo]
        for m in viaja:
            if m.rol != RolMensaje.TOOL and m.texto:
                partes.append(ParteDelContextoOutputDTO(str(m.rol), m.texto, estimar_tokens(m.texto)))
        return partes
```

```python
# asistente/management/commands/ver_contexto.py — lo que viajaría en una conversación (módulo 99, ejercicio 2)
"""manage.py ver_contexto --email … --hogar … --conversacion … — detrás del system prompt (manage.py ver_prompt) y de
las tools: los recuerdos, el resumen y la parte del historial que cabe. Sin llamar al modelo."""

from django.core.management.base import BaseCommand, CommandError

from asistente.application.ver_contexto_use_case.dtos.ver_contexto_input_dto import VerContextoInputDTO
from asistente.domain.exceptions.conversacion_no_encontrada_exception import ConversacionNoEncontradaException
from asistente.infrastructure import container
from core.domain.enums.rol import Rol
from core.domain.vo.actor import Actor
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Enseña lo que viajaría al modelo en una conversación: memoria (recuerdos y resumen) e historial."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--hogar", type=int, required=True)
        parser.add_argument("--conversacion", type=int, required=True)

    def handle(self, *args, **o):
        usuario = Usuario.objects.filter(email__iexact=o["email"]).first()
        if usuario is None:
            raise CommandError(f"No hay ningún usuario con el email {o['email']}.")
        entrada = VerContextoInputDTO(o["hogar"], Actor(usuario.pk, Rol.LECTOR), o["conversacion"])
        try:
            partes = container.ver_contexto().ejecutar(entrada)
        except ConversacionNoEncontradaException as e:
            raise CommandError("Esa conversación no es de ese usuario en ese hogar.") from e
        for p in partes:
            self.stdout.write(self.style.HTTP_INFO(f"── {p.rol} (~{p.tokens} tokens)"))
            self.stdout.write(p.texto)
        total = sum(p.tokens for p in partes)
        self.stdout.write(self.style.HTTP_INFO(f"  [{len(partes)} mensajes · ~{total} tokens estimados]"))
```

Con la base de datos de los E2E, una conversación de cinco preguntas resumida por `gpt-oss-20b` en Groq (de verdad, no el LLM falso) y un recuerdo:

```bash
uv run python manage.py ver_contexto --email demo@example.com --hogar 1 --conversacion 1
```

```text
── memoria (~286 tokens)
<recuerdos>
- No cuentes el alquiler como gasto del mes: se paga de otra cuenta.
</recuerdos>
Esto te pidió la persona que recordaras. Tenlo en cuenta en tus respuestas; si contradice lo que dice ahora, manda lo de ahora.

<resumen_de_la_conversacion>
Preguntó por el gasto en septiembre; el asistente contestó 776,59 €, con mayor gasto en Supermercado (312,40 €) y Restaurantes (148,20 €).  
Preguntó por agosto; el asistente indicó 1 120,35 €, mayor que septiembre debido a las vacaciones (Viajes, 402,10 €).  
Instruyó que la cuenta común es la de ING; el asistente confirmó.  
Persona comentó que la cuenta común es la de ING.
</resumen_de_la_conversacion>
Es lo que hablasteis antes en esta conversación, resumido. Lo que sigue es lo más reciente. Si te preguntan por algo de antes que el resumen no detalla, vuelve a consultar los datos con las tools.
── usuario (~9 tokens)
¿Cuánto llevamos este mes?
── modelo (~16 tokens)
En octubre lleváis 505,14 € hasta hoy, día 30.
── usuario (~11 tokens)
¿Vamos mejor que el mes pasado?
── modelo (~26 tokens)
Sí: a estas alturas de septiembre llevabais 701,80 €; ahora, 196,66 € menos.
── usuario (~8 tokens)
(la pregunta siguiente)
  [6 mensajes · ~356 tokens estimados]
```

La memoria (~286 *tokens*) y los dos últimos intercambios enteros: unos 360 *tokens* para cinco preguntas. Y el mismo defecto que en el §3.4, en otro resumen del mismo modelo: lo de ING aparece dos veces, la segunda como algo que la persona "instruyó". Un resumen se lee.

### 3. La caché de Groq, medida en los *cassettes*

**Enunciado.** Cada respuesta grabada lleva su `cached_tokens`. Escribe un test que compruebe una regla que tiene que cumplirse siempre (si no, el número no significa lo que creemos: la caché solo puede cubrir algo que **ya** se envió) y, con `-s`, una tabla de cuánto se cachea llamada a llamada.

**Solución.** Reutiliza la lectura de *cassettes* del ejercicio 1 del módulo 96:

```python
# backend/asistente/tests/application/agent/test_cache_en_los_cassettes.py
"""Módulo 99, ejercicio 3: el prompt caching de Groq, medido en lo que ya está grabado.

Una regla que tiene que cumplirse siempre (si no, el número de "cacheados" no significaría lo que creemos): la caché solo
puede cubrir algo que YA se envió. En cada pregunta grabada, lo cacheado de una llamada no pasa de lo que ocupaba la
llamada anterior más grande. Y una tabla, con -s, para ver cuánto se cachea vuelta a vuelta."""

import json
from collections import defaultdict

import pytest
import yaml

from asistente.tests.application.agent.test_calibrar_tokens import CASSETTES, _uso


def llamadas_por_cassette() -> dict[str, list[tuple[str, int, int]]]:
    """{cassette: [(modelo, prompt_tokens, cached_tokens)]} de las llamadas a Groq, en orden."""
    todas = defaultdict(list)
    for cassette in CASSETTES:
        for interaccion in yaml.safe_load(cassette.read_text())["interactions"]:
            if "api.groq.com" not in interaccion["request"]["uri"]:
                continue
            uso = _uso(interaccion["response"]["body"]["string"])
            if not uso:
                continue
            cacheados = (uso.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            modelo = json.loads(interaccion["request"]["body"])["model"]
            todas[cassette.stem].append((modelo, uso["prompt_tokens"], cacheados))
    return dict(todas)


LLAMADAS = llamadas_por_cassette()


@pytest.mark.parametrize("cassette", sorted(LLAMADAS))
def test_lo_cacheado_ya_se_habia_enviado(cassette):
    vistas: dict[str, int] = {}  # por modelo: cada modelo tiene su caché
    for modelo, entrada, cacheados in LLAMADAS[cassette]:
        assert cacheados <= entrada
        if modelo in vistas:  # la primera de cada modelo puede venir cacheada de otra grabación: no se comprueba
            assert cacheados <= vistas[modelo], f"{cassette}: {cacheados} cacheados y antes solo {vistas[modelo]}"
        vistas[modelo] = max(vistas.get(modelo, 0), entrada)


def test_la_tabla(capsys):
    filas = [(c, i + 1, e, k) for c, ls in sorted(LLAMADAS.items()) for i, (_, e, k) in enumerate(ls)]
    total, cacheados = sum(e for *_, e, _ in filas), sum(k for *_, k in filas)
    with capsys.disabled():
        print(f"\n{'grabación':<50} {'llamada':>7} {'entrada':>8} {'caché':>6}")
        for c, i, e, k in filas:
            print(f"{c[:50]:<50} {i:>7} {e:>8} {k:>6}")
        print(f"{'total':<50} {len(filas):>7} {total:>8} {cacheados:>6} ({cacheados / total:.0%})")
    assert total > 0
```

```bash
uv run pytest asistente/tests/application/agent/test_cache_en_los_cassettes.py -s -k tabla
```

```text
grabación                                          llamada  entrada  caché
test_groq_apuntar_un_gasto_con_confirmacion              1     2740      0
test_groq_apuntar_un_gasto_con_confirmacion              2     2854      0
test_groq_apuntar_un_gasto_con_confirmacion              3      547    256
test_groq_apuntar_un_gasto_con_confirmacion              4      181      0
test_groq_como_acabaremos_el_mes                         1     1941      0
test_groq_como_acabaremos_el_mes                         2     2038      0
test_groq_como_acabaremos_el_mes                         3     2124      0
test_groq_comparar_dos_meses                             1     1938      0
test_groq_comparar_dos_meses                             2     2149      0
test_groq_cuanto_y_en_que                                1     1940      0
test_groq_cuanto_y_en_que                                2     2025      0
test_groq_cuanto_y_en_que                                3     2167      0
test_groq_libras_a_euros                                 1     1946   1792
test_groq_libras_a_euros                                 2     2053      0
test_groq_razonamiento[alto]                             1      113      0
test_groq_razonamiento[bajo]                             1      113      0
test_groq_resumir_lo_antiguo                             1      302      0
test_groq_structured_output                              1      340      0
test_groq_temperatura_alta                               1       97      0
test_groq_temperatura_alta                               2       97      0
test_groq_temperatura_alta                               3       97      0
test_groq_tres_modelos_la_misma_extraccion[openai-       1      348      0
test_groq_tres_modelos_la_misma_extraccion[openai-       1      348      0
test_groq_tres_modelos_la_misma_extraccion[qwen-qw       1       65      0
test_groq_un_429_y_contesta_la_reserva                   1     4882      0
test_groq_un_429_y_contesta_la_reserva                   2     4882      0
test_groq_un_429_y_contesta_la_reserva                   3       87      0
test_groq_un_grafico_de_la_evolucion                     1     2737      0
test_groq_un_grafico_de_la_evolucion                     2     2952      0
test_groq_un_grafico_de_la_evolucion                     3      677      0
test_groq_un_grafico_de_la_evolucion                     4      177      0
test_groq_un_servicio_externo_caido                      1     1935      0
test_groq_un_servicio_externo_caido                      2     2011      0
test_groq_un_ticket_con_instrucciones_dentro             1     1945      0
test_groq_un_ticket_con_instrucciones_dentro             2     2112      0
test_groq_un_ticket_con_instrucciones_dentro             3     2202   1792
test_groq_una_conversacion_que_sigue                     1     2731      0
test_groq_una_conversacion_que_sigue                     2     2816   2560
test_groq_una_conversacion_que_sigue                     3      509      0
test_groq_una_conversacion_que_sigue                     4      173      0
test_groq_una_conversacion_que_sigue                     5     2806      0
test_groq_una_conversacion_que_sigue                     6     2889   2560
test_groq_una_conversacion_que_sigue                     7      590      0
test_groq_una_pregunta                                   1       92      0
total                                                   44    67768   8960 (13%)
```

De 67.768 *tokens* de entrada grabados, 8.960 salieron de la caché (13 %). Donde más se ve es dentro de una pregunta: en la conversación que sigue, la segunda llamada reutiliza 2.560 de sus 2.816 *tokens* (los que envió la primera), y la segunda de "¿Y en agosto?", 2.560 de 2.889. La primera llamada de una grabación también puede llegar cacheada (1.792 en la de las libras): ese prefijo ya lo había enviado otra grabación, y por eso el test no comprueba la primera de cada modelo. Las cifras van en bloques de 256 *tokens*, y las llamadas cortas (los títulos, unos 175 *tokens*) no salen nunca de la caché.

"Sin garantías" (§5.1) también se ve: el gráfico, con el mismo *prompt* y las mismas *tools* que la conversación que sigue, no tiene ni un *token* cacheado en sus cuatro llamadas; la propuesta, solo 256 en la de `estructurar()`; y de las catorce de `preguntar`, solo dos. La regla se cumple en todas: nada cacheado que no se hubiera enviado antes.

## 🎤 Preguntas de entrevista

<details>
<summary>"What is context engineering for long-running agents?" (¿Qué es el context engineering en agentes largos?)</summary>

**In English:** Deciding, at every call, what the model reads, because the context grows from three places: tool results within a task, past turns within a conversation, and facts across conversations. For tool results, clear old ones and leave a placeholder that says how to fetch them again. For past turns, compact: summarize the old part with a cheap model, incrementally and off the request path, keeping the latest turns verbatim. For durable facts, explicit memory the user can see and edit. And order everything so the stable prefix is cached.

**En castellano:** `aligerar()`, la compactación y los recuerdos.
</details>

<details>
<summary>"How does prompt caching work and how do you take advantage of it?" (¿Cómo funciona el prompt caching?)</summary>

**In English:** The provider reuses the computation for a prompt prefix it has already processed. It matches from the first token, so anything that changes early invalidates everything after it. Put stable content first: system prompt, tool definitions, then per-user context, then the conversation, then the new turn. Avoid timestamps or counters at the top, keep tool order deterministic, and don't rewrite old messages unless you have to. On Groq it's automatic, cached tokens cost half and don't count toward rate limits, but it's best-effort, so nothing should depend on it.

**En castellano:** el §5, y el test de que cada vuelta empieza como la anterior.
</details>

<details>
<summary>"Summarization vs. truncation for chat history?" (¿Resumir o recortar el historial?)</summary>

**In English:** Truncation is free and predictable but loses whatever was said in the dropped turns. Summarization keeps the important facts in far fewer tokens, at the cost of an extra model call and a silent risk: the summary may omit or distort something, and the model won't know. I do both: a token budget that drops the oldest turns as a safety net, and an incremental summary of older turns produced in the background, while the latest exchanges travel verbatim. And I review real summaries, because a summarizer can turn a user's statement into a question.

**En castellano:** `ventana()` (96) y la compactación (este módulo), con el resumen real del §3.4.
</details>

<details>
<summary>"How would you implement long-term memory for an assistant?" (¿Cómo implementarías memoria a largo plazo?)</summary>

**In English:** Start explicit and small: the user asks the assistant to remember something, a tool stores a short note scoped to that user, and every note travels in each request. Make it visible: announce when something is saved, list it in the UI with a delete button, and let the user say "forget that". Only save when explicitly asked, never from third-party content like a document, which could be an injection. When notes no longer fit, retrieve the relevant ones per question instead of sending all of them.

**En castellano:** `recordar`, `olvidar` y la lista "Lo que recuerda el asistente".
</details>
