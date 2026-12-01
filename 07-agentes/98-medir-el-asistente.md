# 98 · Medir el asistente: trazas, métricas, coste y cuotas

> **Objetivo:** saber qué hace el asistente en producción y cuánto cuesta, y ponerle límites. Cada pregunta, en una **traza** con las convenciones **GenAI de OpenTelemetry** (`invoke_agent`, `chat {modelo}`, `execute_tool {tool}`, con modelo, *tokens* de entrada, salida, caché y razonamiento, motivo de fin, primer trozo y coste); las **métricas** `gen_ai.*` por modelo (nunca por hogar: cardinalidad), con un panel de Grafana, tres alertas y un aviso de negocio (los hogares que ya han gastado la cuota del mes); un **libro de cuentas** en PostgreSQL con lo gastado por pregunta, persona, hogar y modelo (también si la pregunta se cancela: se pagó), el coste por hogar y por modelo, y **cuotas** por plan: *tokens* al día por persona y dólares al mes por hogar, comprobadas en el día y el mes **del hogar**, con un `429` y `Retry-After` antes de abrir el *stream*.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 97. El código de referencia está en los *commits* `98` y `98 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 30 (*logging*), 35 (*throttling*), 84 (OpenTelemetry: el SDK, el *collector*, Tempo, Prometheus, Grafana y sus alertas), 86 (el despliegue con el *collector*), 87 y 88 (hexagonal: *ports*, *decorators*, *use cases*), 93 (`Uso`, `Precio`), 94 (el observador del agente y la reserva de modelos), 96 (la versión del *prompt*) y 97 (el chat).
>
> **Documentación oficial:** [OpenTelemetry: *GenAI semantic conventions*](https://github.com/open-telemetry/semantic-conventions-genai) (ahora en su propio repositorio, comprobado en noviembre de 2026: [`docs/`](https://github.com/open-telemetry/semantic-conventions-genai/tree/main/docs) con los *spans*, los *agent spans* y las métricas; las páginas antiguas de opentelemetry.io solo dicen *Moved*) · [Prometheus: OTLP y la traducción de nombres](https://prometheus.io/docs/guides/opentelemetry/) · [Prometheus: *cardinality*](https://prometheus.io/docs/practices/naming/#labels) · [Grafana: *alerting provisioning*](https://grafana.com/docs/grafana/latest/alerting/set-up/provision-alerting-resources/file-provisioning/) · [Groq: *rate limits*](https://console.groq.com/docs/rate-limits) · [Groq: precios](https://groq.com/pricing)
>
> **Versiones (comprobadas el 30 de octubre de 2026):** opentelemetry-api y -sdk 1.45.1, el *collector* `otel/opentelemetry-collector-contrib:0.163.1`, Prometheus 3.5.0, Tempo 3.1.0, Grafana 13.2.4 (las del módulo 84). Las convenciones GenAI están en estado ***Development***: los nombres pueden cambiar.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 empieza por las convenciones; aquí verás **por qué hacen falta tres sitios distintos para medir lo mismo** y por qué el hogar no puede ir en una métrica.

### El problema, con un ejemplo que ya conoces

El chat del módulo 97 funciona. Lo usan cuarenta hogares y el lunes llega la factura de Groq. Las preguntas que nadie puede contestar todavía:

1. **"¿Por qué ha costado esto?"** ¿Un hogar con un *script* que pregunta cada minuto? ¿Las preguntas largas? ¿El modelo de reserva, que se llevó medio día porque el principal daba `429`?
2. **"Ana dice que el asistente tardó veinte segundos."** ¿En qué? ¿El modelo pensando, Eurostat, una vuelta de más?
3. **"¿Cambiar el *prompt* lo ha mejorado?"** El módulo 96 puso la versión en el *log*. Pero comparar dos versiones con un `grep` no escala.
4. **"¿Cómo evito que un hogar se gaste en un día lo de todo el mes?"** El *throttle* del 97 (20 por minuto) frena ráfagas, no un gasto sostenido.

Las cuatro se contestan midiendo, pero no con **una** herramienta: cada pregunta pide un sitio distinto.

### La idea en una imagen: tres sitios para tres preguntas

![Una pregunta medida en tres sitios: las trazas (Tempo) con un span por paso y el hogar; las métricas (Prometheus) por modelo y sin hogar; el libro de cuentas (PostgreSQL) con una fila por pregunta y modelo, por hogar, para las cuotas](img/98-medir.svg)

- **Una traza** cuenta **una** pregunta paso a paso: qué llamada al modelo tardó, qué *tool*, cuántos *tokens*, qué versión del *prompt*. Se busca una a una, así que puede llevar el hogar y la conversación.
- **Las métricas** cuentan **todo** el tráfico en pocas series: *tokens* por minuto por modelo, el p95 de lo que tarda la primera palabra, el coste por hora. Sirven para paneles y alertas, y **no** pueden llevar el hogar.
- **El libro de cuentas** es una tabla de PostgreSQL con una fila por pregunta y modelo: exacto, por hogar y por persona, y se puede sumar. Es lo que decide si a Ana le queda cuota, y lo que contesta "¿cuánto costó la Casa demo en octubre?".

Es la diferencia entre **el ticket de cada compra** (la traza: qué, cuándo, cuánto), **el resumen del banco** (las métricas: cuánto se gasta al mes, sin el detalle) y **el presupuesto de casa** (el libro: lo que lleva cada uno, para decidir si puede gastar más).

### Pruébalo: ¿por qué no el coste por hogar en una métrica?

Cada combinación distinta de etiquetas de una métrica es una **serie temporal** en Prometheus, con su memoria y su disco. Un contador del coste con el modelo como etiqueta, y otro con el modelo y el hogar, en un día de 20.000 preguntas de 3.000 hogares:

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/98-cardinalidad/` (la crea el primer comando), fuera de Gastos. Crea ahí `cardinalidad.py` con el código de abajo. Sin red ni claves: solo el SDK de OpenTelemetry, con un lector en memoria.

```bash
mkdir -p ~/cursos/labs/98-cardinalidad && cd ~/cursos/labs/98-cardinalidad
# crea cardinalidad.py con el código de abajo
uv run --with opentelemetry-sdk==1.45.1 python cardinalidad.py
```

```python
# cardinalidad.py — el coste por hogar, ¿en una métrica? Cuenta las series temporales que saldrían
import random

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

lector = InMemoryMetricReader()
medidor = MeterProvider(metric_readers=[lector]).get_meter("lab")
por_modelo = medidor.create_counter("coste_por_modelo", unit="{USD}")
por_hogar = medidor.create_counter("coste_por_hogar_y_modelo", unit="{USD}")
duracion = medidor.create_histogram("duracion_por_hogar", unit="s")

random.seed(98)
for _ in range(20_000):  # un día de preguntas en 3.000 hogares
    modelo = random.choice(["openai/gpt-oss-120b", "openai/gpt-oss-20b"])
    hogar = random.randint(1, 3000)
    coste = random.uniform(0.0003, 0.002)
    por_modelo.add(coste, {"gen_ai.response.model": modelo})
    por_hogar.add(coste, {"gen_ai.response.model": modelo, "gastos.hogar.id": hogar})
    duracion.record(random.uniform(0.5, 8), {"gastos.hogar.id": hogar})

for m in lector.get_metrics_data().resource_metrics[0].scope_metrics[0].metrics:
    puntos = list(m.data.data_points)
    cubos = len(puntos[0].bucket_counts) + 2 if hasattr(puntos[0], "bucket_counts") else 1  # _bucket + _sum + _count
    print(f"{m.name:26} {len(puntos):>5} combinaciones de etiquetas → {len(puntos) * cubos:>6} series en Prometheus")
```

```text
coste_por_modelo               2 combinaciones de etiquetas →      2 series en Prometheus
coste_por_hogar_y_modelo    5800 combinaciones de etiquetas →   5800 series en Prometheus
duracion_por_hogar          2996 combinaciones de etiquetas →  53928 series en Prometheus
```

Lo que tienes que ver:

- **Por modelo, dos series.** Por hogar y modelo, 5.800: casi dos por hogar. Con 30.000 hogares serían 60.000, y crecen con cada hogar nuevo: es lo que en Prometheus se llama **cardinalidad**, y es lo que lo tumba.
- **Un histograma multiplica.** Cada combinación son 16 *buckets* más la suma y la cuenta: la duración por hogar son **53.928 series** para un solo dato.
- **El hogar sí cabe en una traza** (se guarda una por pregunta y se busca por id) y en una tabla (una fila más). Por eso el coste por hogar sale del libro de cuentas, y las métricas van por modelo.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Las convenciones `gen_ai.*` | Los nombres que entienden Grafana, Tempo y cualquier herramienta de LLMs | Un panel y unas alertas que solo entiende quien los escribió |
| `LLMMedido`, **dentro** de la reserva | Un *span* por llamada, con el modelo que contestó de verdad | Una llamada "lenta" que en realidad fueron un `429` y otra al de reserva |
| `TelemetriaOTel` (la pregunta y las *tools*) | El árbol de la traza: qué parte tardó | Spans de modelo sueltos, sin saber de qué pregunta |
| El primer trozo (`time_to_first_chunk`) | Lo que la persona espera mirando la pantalla | Medir solo la duración total, que con *streaming* no es lo que se nota |
| Sin el texto en los *spans* | Las trazas no guardan datos del hogar | Semanas de preguntas y respuestas en un sistema que no se diseñó para eso |
| Métricas sin hogar | Pocas series, consultas rápidas | Prometheus con decenas de miles de series |
| `ContadorDeUso` y el libro de cuentas | Lo gastado por pregunta, persona, hogar y modelo, aunque se cancele | Cuotas que no cuentan lo cancelado; un coste por hogar que nadie sabe |
| El coste guardado en cada fila | Lo de ayer costó lo que costó, aunque cambien los precios | Informes que cambian cuando el proveedor sube los precios |
| Cuotas en dos unidades | *Tokens* por persona y día (reparto y ritmo) y dólares por hogar y mes (el presupuesto) | Una persona agota lo de todos; o un modelo caro agota el mes en tokens "baratos" |
| El `429` antes del *stream* | La interfaz dice "vuelve el jueves" en vez de una respuesta que se corta | Un `200` que acaba en un evento de error |
| El panel y las alertas | Ver y enterarse antes que la factura | Mirar Groq una vez al mes |

### Dónde encaja en Gastos

- **Antes**: OpenTelemetry en todo el monolito (84: trazas de Django y PostgreSQL, el *collector*, Tempo, Prometheus, Grafana y sus alertas), el observador del agente (94), la versión del *prompt* (96) y el chat (97).
- **Ahora**: `asistente/infrastructure/telemetria/` (los *spans*, las métricas y sus nombres), `application/ports/i_telemetria_del_agente.py`, `application/chat/contador_de_uso.py` y `application/cuotas/`, el libro de cuentas y el plan de cada hogar (`migrations/0002_consumo_y_planes.py`), `GET …/asistente/cuota/`, `manage.py coste_asistente` y `plan_asistente`, los hogares sin cuota como métrica (`infrastructure/metrics/metricas_asistente.py`), y en `infra/observabilidad/grafana/` el panel "Gastos · asistente" y sus alertas.
- **Después**: la caché del *prompt* medida y aprovechada (99), lo que gasta el RAG (100), las *evals* que comparan versiones con estas métricas (103) y lo que se guarda y lo que no (107).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué el hogar va en el <i>span</i> y no en la métrica?</summary>

Porque cada valor distinto de una etiqueta de una métrica es una serie temporal más, para siempre: con miles de hogares, miles de series por métrica (y un histograma multiplica por sus *buckets*). Una traza se guarda una vez por pregunta y se busca por sus atributos: un id más no cuesta nada. El coste por hogar sale de una tabla (el libro de cuentas), que es donde se puede sumar exacto.
</details>

<details>
<summary>2. La persona cancela en la tercera vuelta. ¿Cuenta para su cuota?</summary>

Sí: las dos primeras llamadas al modelo se hicieron y se pagaron. Por eso el uso se suma turno a turno (`ContadorDeUso`, un *decorator* del observador) y se apunta en un `finally`, también si la pregunta se cancela o falla. `ResultadoAgente`, que solo existe si el agente termina, no serviría.
</details>

<details>
<summary>3. Pregunta de entrevista: "How would you monitor an LLM feature in production?"</summary>

Con trazas por petición (cada llamada al modelo y cada *tool* como *span*, con modelo, *tokens*, motivo de fin, latencia del primer *token* y coste), métricas agregadas por modelo para paneles y alertas (coste por hora, *tokens* por minuto, p95 de la primera palabra, tasa de errores y de *fallback*), y un registro de consumo por cliente para facturar y aplicar cuotas. Usando las convenciones GenAI de OpenTelemetry, sin guardar los *prompts* en la telemetría, y con alertas sobre el coste, no solo sobre los errores.
</details>

<details>
<summary>4. ¿Por qué dos cuotas, una en <i>tokens</i> y otra en dólares?</summary>

Porque protegen cosas distintas. Los *tokens* al día por persona reparten el uso dentro del hogar y cortan un bucle en horas, en la unidad que limita el proveedor. Los dólares al mes por hogar son el presupuesto: con varios modelos, mil *tokens* no cuestan lo mismo, y lo que importa al negocio es el dinero. El día y el mes son los del hogar, para que "vuelve mañana" signifique mañana para quien lo lee.
</details>

> **Ahora sí, el detalle.** Las convenciones (§1), medir el modelo (§2), la pregunta y las *tools* (§3), las métricas (§4), el libro de cuentas (§5), las cuotas (§6), el coste por hogar (§7), el panel y las alertas (§8), los tests (§9), las fronteras (§10), una revisión crítica (§11) y lo que se comprobó (§12). Si te pierdes, vuelve a la imagen.

---

## 1. Las convenciones GenAI de OpenTelemetry

OpenTelemetry tiene **convenciones semánticas**: los nombres de *spans*, atributos y métricas para cada tipo de cosa (una *request* HTTP, una consulta SQL…). Las de **IA generativa** (`gen_ai.*`) dicen cómo se llama una llamada a un modelo, una *tool* o un agente, para que cualquier herramienta que las conozca (Grafana, Tempo, los productos de observabilidad de LLMs) las entienda sin traducir. Están en estado ***Development***: pueden cambiar de nombre. Por eso en Gastos están **todos en un archivo** (§4): si cambian, se cambia un sitio.

Lo que usa el asistente:

| *Span* | `kind` | Atributos principales |
|---|---|---|
| `invoke_agent asistente` | `INTERNAL` | `gen_ai.agent.name`, `gen_ai.conversation.id`, `gen_ai.prompt.version`, `gen_ai.usage.*`; nuestros: `gastos.hogar.id`, `gastos.asistente.motivo`, `gastos.asistente.vueltas` |
| `chat {modelo}` | `CLIENT` (el modelo está en otro proceso) | `gen_ai.provider.name` (`groq`), `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.response.finish_reasons`, `gen_ai.usage.input_tokens`, `…output_tokens`, `…cache_read.input_tokens`, `…reasoning.output_tokens`, `gen_ai.response.time_to_first_chunk`, `gen_ai.request.stream`, `server.address`; nuestro: `gastos.asistente.coste_usd` |
| `execute_tool {tool}` | `INTERNAL` | `gen_ai.tool.name`, `gen_ai.tool.call.id`, `gen_ai.tool.type`; si la *tool* devuelve un error al modelo, `error.type = tool_error` |

| Métrica | Tipo | Etiquetas |
|---|---|---|
| `gen_ai.client.inference.duration` | histograma (s) | proveedor, modelo pedido y modelo que respondió, `error.type` |
| `gen_ai.client.inference.time_to_first_chunk` | histograma (s) | ídem |
| `gen_ai.client.inference.usage.input_tokens` (y `output`, `cache_read.input`, `reasoning.output`) | contador | ídem + `gen_ai.token.modality` |
| `gen_ai.invoke_agent.duration`, `gen_ai.execute_tool.duration` | histograma (s) | el agente o la *tool*, `error.type` |
| `gastos.asistente.coste_usd`, `…preguntas`, `…cuota_agotada` | contador | modelo; motivo y versión del *prompt*; plan y cuota |
| `gastos.asistente.hogares_sin_cuota` | *gauge* observable | ninguna: es un recuento (§8.3) |

Lo que **no** se usa, a propósito: `gen_ai.input.messages` y `gen_ai.output.messages` (el *prompt* y la respuesta enteros dentro del *span*). La especificación los deja como *opt-in* porque son datos sensibles; aquí siguen apagados (§2).

> ⚠️ **La especificación va por delante del paquete.** Los nombres de la tabla son los de las convenciones GenAI actuales. El paquete de Python instalado, `opentelemetry-semantic-conventions 0.66b1`, todavía trae los anteriores: `gen_ai.client.operation.duration`, `gen_ai.client.operation.time_to_first_chunk` y `gen_ai.client.token.usage` (un histograma con `gen_ai.token.type`); ni `gen_ai.client.inference.*` ni `gen_ai.token.modality` están ahí. Por eso aquí van como cadenas en `instrumentos.py` y no como constantes del paquete. Y `gen_ai.prompt.version`: el código la usa como cadena en el *span* de la pregunta y en la métrica de preguntas (los dos, en `telemetria_otel.py`), aunque el paquete instalado solo trae `gen_ai.prompt.name`. Si al actualizar el SDK la especificación la define con otro nombre, se cambia en esos sitios y en el panel.

> 💡 **"Development" no es "no lo uses".** Es "el nombre puede cambiar". La forma de protegerse es la de cualquier dependencia inestable: aislarla. Todos los nombres viven en `instrumentos.py` y en dos *adapters*; el día que cambien, cambia ese archivo y las consultas del panel, no el agente.

---

## 2. Medir el modelo: `LLMMedido`

Un *decorator* del *port* `ILLM`, como `LLMConReserva` (módulo 94): envuelve **un** modelo, y abre un *span* y registra las métricas de cada llamada.

```python
# asistente/infrastructure/telemetria/llm_medido.py — cada llamada al modelo, con su span y sus métricas (módulo 98)
"""Un decorator del port ILLM (como LLMConReserva): envuelve UN modelo y mide cada llamada con las convenciones GenAI.

    LLMConReserva([(LLMMedido(OpenAICompatibleLLM(…120b…)), …), (LLMMedido(OpenAICompatibleLLM(…20b…)), …)])

Dentro de la reserva y no fuera: si el principal da un 429 y contesta el de reserva, son DOS spans (uno con el error,
otro con la respuesta), cada uno con su modelo. Por fuera se vería una sola llamada lenta.

Lo que nunca va al span: el prompt y la respuesta (los atributos gen_ai.input.messages y gen_ai.output.messages son
opt-in en la especificación, y aquí siguen apagados). Son datos del hogar: las trazas los guardarían semanas en un
sistema que no se diseñó para guardarlos (módulo 107).
"""

import time
from collections.abc import Callable
from urllib.parse import urlparse

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from asistente.application.ports.i_llm import ILLM
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.vo.peticion_llm import PeticionLLM
from asistente.domain.vo.precio import Precio
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.infrastructure.telemetria import instrumentos

_trazador = trace.get_tracer("gastos.asistente")

# gen_ai.response.finish_reasons: los valores del proveedor (los de Chat Completions), no los nuestros
FINISH_REASONS = {
    MotivoFin.FIN: "stop",
    MotivoFin.TOOLS: "tool_calls",
    MotivoFin.LIMITE_TOKENS: "length",
    MotivoFin.BLOQUEADA: "content_filter",
    MotivoFin.OTRO: "other",
}


class LLMMedido(ILLM):
    def __init__(self, dentro: ILLM, *, proveedor: str, base_url: str, precio: Callable[[str], Precio | None]):
        self.dentro = dentro
        self.proveedor = proveedor  # gen_ai.provider.name: "groq" (un valor conocido de la especificación)
        self.servidor = urlparse(base_url).hostname or ""
        self.precio = precio

    @property
    def modelo(self) -> str:
        return self.dentro.modelo

    def generar(self, peticion: PeticionLLM) -> RespuestaLLM:
        return self._medir(peticion, False, lambda _: self.dentro.generar(peticion))

    def generar_en_streaming(self, peticion: PeticionLLM, al_texto: Callable[[str], None]) -> RespuestaLLM:
        return self._medir(peticion, True, lambda medir: self.dentro.generar_en_streaming(peticion, medir(al_texto)))

    def _medir(self, peticion: PeticionLLM, stream: bool, llamar) -> RespuestaLLM:
        base = {
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": self.proveedor,
            "gen_ai.request.model": self.modelo,
            "server.address": self.servidor,
        }
        atributos = {
            **base,
            "gen_ai.request.stream": stream,
            "gen_ai.output.type": "json" if peticion.esquema else "text",
        }
        if peticion.max_tokens is not None:
            atributos["gen_ai.request.max_tokens"] = peticion.max_tokens
        if peticion.temperatura is not None:
            atributos["gen_ai.request.temperature"] = peticion.temperatura
        # El nombre, como dice la especificación: "{operación} {modelo}". Kind CLIENT: el modelo está en otro proceso
        with _trazador.start_as_current_span(
            f"chat {self.modelo}",
            kind=SpanKind.CLIENT,
            attributes=atributos,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            inicio = time.perf_counter()
            estado = {"primer": None, "interrumpido": False}

            def medir(al_texto: Callable[[str], None]) -> Callable[[str], None]:
                def envuelto(trozo: str) -> None:
                    if estado["primer"] is None:
                        estado["primer"] = time.perf_counter()
                    try:
                        al_texto(trozo)
                    except BaseException:
                        estado["interrumpido"] = True  # lo ha cortado quien escucha (una cancelación): no es un fallo
                        raise

                return envuelto

            try:
                r = llamar(medir)
            except Exception as e:
                tipo = "cancelada" if estado["interrumpido"] else type(e).__name__
                span.set_attribute("error.type", tipo)
                if not estado["interrumpido"]:
                    span.record_exception(e)
                    span.set_status(Status(StatusCode.ERROR, str(e)[:200]))
                instrumentos.duracion_inferencia.record(time.perf_counter() - inicio, base | {"error.type": tipo})
                raise
            duracion = time.perf_counter() - inicio
            con_respuesta = base | {"gen_ai.response.model": r.modelo}
            span.set_attributes(
                {
                    "gen_ai.response.model": r.modelo,
                    "gen_ai.response.finish_reasons": [FINISH_REASONS[r.motivo]],
                    "gen_ai.usage.input_tokens": r.uso.entrada,
                    "gen_ai.usage.output_tokens": r.uso.salida,
                    "gen_ai.usage.cache_read.input_tokens": r.uso.cache,
                    "gen_ai.usage.reasoning.output_tokens": r.uso.razonamiento,
                }
            )
            instrumentos.duracion_inferencia.record(duracion, con_respuesta)
            if estado["primer"] is not None:
                ttft = estado["primer"] - inicio
                span.set_attribute("gen_ai.response.time_to_first_chunk", ttft)
                instrumentos.primer_trozo.record(ttft, con_respuesta)
            texto = con_respuesta | {"gen_ai.token.modality": "text"}  # Groq no lo desglosa: todo es texto aquí
            instrumentos.tokens_entrada.add(r.uso.entrada, texto)
            instrumentos.tokens_salida.add(r.uso.salida, texto)
            instrumentos.tokens_cache.add(r.uso.cache, texto)
            instrumentos.tokens_razonamiento.add(r.uso.razonamiento, texto)
            if (precio := self.precio(r.modelo)) is not None:
                coste = float(precio.coste(r.uso))
                span.set_attribute("gastos.asistente.coste_usd", coste)
                instrumentos.coste.add(
                    coste, {"gen_ai.provider.name": self.proveedor, "gen_ai.response.model": r.modelo}
                )
            return r
```

Tres decisiones:

- **Dentro de la reserva, no fuera.** Si el principal da un `429` y contesta el de reserva, son **dos** *spans*, uno rojo con el error y otro con la respuesta, cada uno con su modelo. Por fuera se vería una sola llamada lenta del "principal".
- **El primer trozo, medido donde se ve.** Con *streaming*, la duración total no es lo que nota la persona: lo que nota es cuánto tarda en aparecer la primera palabra. `LLMMedido` envuelve el `al_texto` y apunta cuándo llega el primer trozo.
- **Una cancelación no es un error.** Si quien escucha corta (la persona se ha ido, módulo 97), el *span* lleva `error.type = cancelada` pero no queda en rojo ni registra una excepción: no es un fallo del modelo, y una alerta por "errores" no debe saltar porque la gente pulse "Detener".

En el *composition root*, cada modelo de la reserva se mide (y el auxiliar de los títulos también):

```python
# backend/asistente/infrastructure/container.py (extracto)
def llm(modelo: str | None = None) -> ILLM:
    """El principal con su reserva (módulo 94); con `modelo`, solo ese (probar_llm --modelo)."""
    if not settings.GROQ_API_KEY:  # mejor esto, al crear el agente, que un 401 en mitad de una conversación
        raise ImproperlyConfigured("Falta GROQ_API_KEY: el asistente no puede hablar con ningún modelo.")
    if modelo:
        return LLMSinConexion(_medido(modelo))
    modelos = [settings.ASISTENTE_MODELO, *settings.ASISTENTE_MODELOS_RESERVA]
    # LLMSinConexion por fuera: la conexión se suelta una vez por llamada, antes de la reserva y sus reintentos
    return LLMSinConexion(LLMConReserva([(_medido(m), _circuito(m)) for m in modelos]))


def llm_auxiliar() -> ILLM:
    """Módulo 97: el modelo pequeño, para las tareas fáciles (el título de una conversación). Con su reserva: el
    principal (en Groq, cada modelo tiene su cuota: si el pequeño la agota, el grande suele tenerla)."""
    modelos = [settings.ASISTENTE_MODELO_AUXILIAR, settings.ASISTENTE_MODELO]
    return LLMSinConexion(LLMConReserva([(_medido(m), _circuito(m)) for m in modelos]))


def _medido(modelo: str) -> ILLM:
    """Módulo 98: cada modelo, medido (span y métricas GenAI de OpenTelemetry). Sin OTEL_ENABLED no cuesta nada: la API
    de OpenTelemetry sin SDK no hace nada."""
    cliente = cliente_del_proceso(settings.ASISTENTE_BASE_URL, settings.GROQ_API_KEY, settings.ASISTENTE_TIMEOUT)
    return LLMMedido(
        OpenAICompatibleLLM(cliente=cliente, modelo=modelo),
        proveedor=settings.ASISTENTE_PROVEEDOR,
        base_url=settings.ASISTENTE_BASE_URL,
        precio=precio,
    )
```

> ⚠️ **Sin el SDK, OpenTelemetry no hace nada.** La API (`opentelemetry.trace`, `opentelemetry.metrics`) sin un proveedor configurado devuelve objetos que no hacen nada. Con `OTEL_ENABLED` apagado (módulo 84), `LLMMedido` cuesta unas llamadas a funciones vacías: no hace falta un "si está activado" en cada sitio.

---

## 3. Medir la pregunta y las *tools*

### 3.1 Un *port* con *context managers*

Las llamadas al modelo las mide `LLMMedido`. La pregunta entera y cada *tool* las tiene que medir el bucle, que es el único que sabe dónde empiezan y acaban. Pero el bucle está en `application` y no puede importar OpenTelemetry (módulo 87). Un *port* más:

```python
# asistente/application/ports/i_telemetria_del_agente.py — medir el agente sin que el agente sepa con qué (módulo 98)
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import AbstractContextManager

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.agent.resultado_agente import ResultadoAgente
from asistente.domain.vo.llamada_tool import LlamadaTool
from asistente.domain.vo.resultado_tool import ResultadoTool


class ITelemetriaDelAgente(ABC):
    """Trazas y métricas de una pregunta y de cada tool. El bucle abre un `with` y, al terminar, dice cómo ha ido
    (llamando a lo que devuelve el `with`); el adapter de OpenTelemetry (infrastructure/telemetria) los convierte en
    spans y métricas con las convenciones GenAI. Las llamadas al modelo NO pasan por aquí: las mide un decorator del
    port ILLM (LLMMedido), que sabe del modelo lo que el bucle no sabe (el primer trozo, el que respondió de verdad).

    Context managers y no un par empezar/terminar: si algo lanza una excepción a mitad, el span se cierra igual (con
    el error), y el siguiente no queda colgando del anterior."""

    @abstractmethod
    def pregunta(self, contexto: ContextoPregunta) -> AbstractContextManager[Callable[[ResultadoAgente], None]]:
        """Una pregunta entera (todas sus vueltas)."""

    @abstractmethod
    def tool(self, llamada: LlamadaTool) -> AbstractContextManager[Callable[[ResultadoTool], None]]:
        """Una tool, desde que el modelo la pide hasta que su resultado está listo (también si se rechaza)."""
```

Con su *null object*, como el `ObservadorMudo` del módulo 94, para los tests y para lo que no necesita medirse:

```python
# asistente/application/agent/telemetria_muda.py — la telemetría por defecto: no mide nada (módulo 98)
from contextlib import contextmanager

from asistente.application.ports.i_telemetria_del_agente import ITelemetriaDelAgente


def _nada(_resultado) -> None:
    pass


class TelemetriaMuda(ITelemetriaDelAgente):
    """Null object, como ObservadorMudo: en los tests y en lo que no necesita medirse, el bucle no cambia."""

    @contextmanager
    def pregunta(self, contexto):
        yield _nada

    @contextmanager
    def tool(self, llamada):
        yield _nada
```

Y el bucle, con dos `with`:

```diff
diff --git a/backend/asistente/application/agent/agente.py b/backend/asistente/application/agent/agente.py
--- a/backend/asistente/application/agent/agente.py
+++ b/backend/asistente/application/agent/agente.py
@@ -1,3 +1,3 @@
-# asistente/application/agent/agente.py — el agent loop, escrito a mano (módulos 94, 96 y 97)
+# asistente/application/agent/agente.py — el agent loop, escrito a mano (módulos 94, 96, 97 y 98)
 """Preguntar al modelo, ejecutar las tools que pide, devolverle los resultados y repetir hasta que conteste con texto.
 
@@ -16,4 +16,6 @@ Módulo 97, para el chat: con `al_texto`, cada vuelta pide la respuesta en strea
 que las tools producen para la interfaz (gráficos, archivos, propuestas: ConArtefacto) se aparta del resultado que lee
 el modelo y se devuelve en ResultadoAgente.artefactos.
+
+Módulo 98: la pregunta y cada tool, dentro de un `with` de la telemetría (spans y métricas; por defecto, ninguna).
 """
 
@@ -31,7 +33,9 @@ from asistente.application.agent.limites import Limites
 from asistente.application.agent.observador_mudo import ObservadorMudo
 from asistente.application.agent.resultado_agente import ResultadoAgente
+from asistente.application.agent.telemetria_muda import TelemetriaMuda
 from asistente.application.agent.ventana import ventana
 from asistente.application.ports.i_llm import ILLM
 from asistente.application.ports.i_observador_agente import IObservadorAgente
+from asistente.application.ports.i_telemetria_del_agente import ITelemetriaDelAgente
 from asistente.application.tools.con_artefacto import ConArtefacto
 from asistente.application.tools.tool import Tool
@@ -61,4 +65,5 @@ class Agente:
         limites: Limites | None = None,
         observador: IObservadorAgente | None = None,
+        telemetria: ITelemetriaDelAgente | None = None,  # módulo 98: trazas y métricas (por defecto, ninguna)
         cronometro: Callable[[], float] = time.monotonic,  # segundos; en los tests, uno que avanza a mano
     ):
@@ -68,4 +73,5 @@ class Agente:
         self.limites = limites or Limites()
         self.observador = observador or ObservadorMudo()
+        self.telemetria = telemetria or TelemetriaMuda()
         self.cronometro = cronometro
 
@@ -81,4 +87,10 @@ class Agente:
         en el presupuesto de contexto (ventana.py). Con `estructurada`, una llamada más da la respuesta en JSON.
         Con `al_texto` (módulo 97), el texto de cada vuelta va saliendo por ahí mientras el modelo lo escribe."""
+        with self.telemetria.pregunta(contexto) as medir:  # módulo 98: el span de la pregunta, que envuelve los demás
+            resultado = self._responder(historial, contexto, estructurada, al_texto)
+            medir(resultado)
+            return resultado
+
+    def _responder(self, historial, contexto, estructurada, al_texto) -> ResultadoAgente:
         inicio = self.cronometro()
         sistema = instrucciones(contexto)  # el mismo en todas las vueltas: el prefijo que el proveedor cachea
@@ -146,5 +158,7 @@ class Agente:
                 self.observador.llamada(llamada)
                 antes = self.cronometro()
-                resultado, artefacto = self._ejecutar(llamada, contexto, usos_por_tool, ya_llamadas)
+                with self.telemetria.tool(llamada) as medir:
+                    resultado, artefacto = self._ejecutar(llamada, contexto, usos_por_tool, ya_llamadas)
+                    medir(resultado)
                 self.observador.resultado(resultado, int((self.cronometro() - antes) * 1000))
                 if artefacto is not None:  # módulo 97: para la interfaz, no para el modelo
```

> 💡 **Por qué *context managers* y no un par `empezar()`/`terminar()`.** Si algo lanza una excepción a mitad (un *bug* en una *tool*, una cancelación), el `with` cierra el *span* igual, con su error. Con un par de llamadas, un `terminar()` que no se ejecuta deja el *span* abierto y el siguiente colgando de él.

### 3.2 El *adapter* de OpenTelemetry

```python
# asistente/infrastructure/telemetria/telemetria_otel.py — la pregunta y las tools, en spans y métricas (módulo 98)
"""El adapter de ITelemetriaDelAgente para OpenTelemetry. Una pregunta del chat se ve así en Tempo:

    POST …/preguntar/                              (Django, módulo 84)
    └── invoke_agent asistente                     gen_ai.agent.name, gen_ai.conversation.id, gastos.hogar.id
        ├── chat openai/gpt-oss-120b               (LLMMedido) modelo, tokens, finish_reasons, primer trozo, coste
        ├── execute_tool gasto_por_categoria       gen_ai.tool.name, gen_ai.tool.call.id
        │   └── SELECT …                           (psycopg, módulo 84)
        ├── chat openai/gpt-oss-120b
        └── chat openai/gpt-oss-120b               (la llamada que estructura la respuesta, módulo 96)

El hogar va en el span (las trazas se buscan una a una: un id más no cuesta) y NO en las métricas (cada valor de una
etiqueta es una serie temporal más en Prometheus: con miles de hogares, miles de series).
"""

import time
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from asistente.application.agent.instrucciones import VERSION
from asistente.application.ports.i_telemetria_del_agente import ITelemetriaDelAgente
from asistente.domain.exceptions.pregunta_cancelada_exception import PreguntaCanceladaException
from asistente.infrastructure.telemetria import instrumentos

_trazador = trace.get_tracer("gastos.asistente")
AGENTE = "asistente"


class TelemetriaOTel(ITelemetriaDelAgente):
    @contextmanager
    def pregunta(self, contexto):
        atributos = {
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": AGENTE,
            "gen_ai.prompt.name": "sistema",
            "gen_ai.prompt.version": VERSION,  # módulo 96: qué versión del prompt contestó
            "gastos.hogar.id": contexto.hogar.id,
        }
        if contexto.conversacion_id is not None:
            atributos["gen_ai.conversation.id"] = str(contexto.conversacion_id)
        with _trazador.start_as_current_span(
            f"invoke_agent {AGENTE}",
            kind=SpanKind.INTERNAL,
            attributes=atributos,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            inicio = time.perf_counter()
            final = {"motivo": "error", "error": None}

            def medir(r) -> None:
                final["motivo"] = str(r.motivo)
                span.set_attributes(
                    {
                        "gen_ai.usage.input_tokens": r.uso.entrada,
                        "gen_ai.usage.output_tokens": r.uso.salida,
                        "gastos.asistente.motivo": str(r.motivo),
                        "gastos.asistente.vueltas": r.iteraciones,
                    }
                )

            try:
                yield medir
            except PreguntaCanceladaException:  # la persona se ha ido: no es un error (ni rojo en Tempo ni alerta)
                final["motivo"] = "cancelada"
                span.set_attribute("gastos.asistente.motivo", "cancelada")
                raise
            except Exception as e:
                final["error"] = type(e).__name__
                span.set_attribute("error.type", final["error"])
                span.record_exception(e)
                span.set_status(Status(StatusCode.ERROR, str(e)[:200]))
                raise
            finally:
                duracion = {"gen_ai.agent.name": AGENTE}
                if final["error"]:
                    duracion["error.type"] = final["error"]
                instrumentos.duracion_agente.record(time.perf_counter() - inicio, duracion)
                instrumentos.preguntas.add(
                    1, {"gastos.asistente.motivo": final["motivo"], "gen_ai.prompt.version": VERSION}
                )

    @contextmanager
    def tool(self, llamada):
        atributos = {
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": llamada.nombre,
            "gen_ai.tool.call.id": llamada.id,
            "gen_ai.tool.type": "function",
        }
        with _trazador.start_as_current_span(
            f"execute_tool {llamada.nombre}", kind=SpanKind.INTERNAL, attributes=atributos
        ) as span:
            inicio = time.perf_counter()
            final = {"error": None}

            def medir(resultado) -> None:
                if resultado.es_error:  # el modelo recibe el error y se corrige; para quien opera, cuenta como error
                    final["error"] = "tool_error"
                    span.set_attribute("error.type", "tool_error")
                    span.set_status(Status(StatusCode.ERROR, "la tool ha devuelto un error al modelo"))

            try:
                yield medir
            finally:
                duracion = {"gen_ai.tool.name": llamada.nombre}
                if final["error"]:
                    duracion["error.type"] = final["error"]
                instrumentos.duracion_tool.record(time.perf_counter() - inicio, duracion)
```

Lo que hay que mirar:

- **El hogar va en el *span*, no en las métricas.** El *span* se busca uno a uno; la métrica es una serie por combinación de etiquetas (§0).
- **`gen_ai.prompt.version`** en el *span* de la pregunta y en la métrica de preguntas: es lo que permite comparar dos versiones del *prompt* con datos (el módulo 96 lo dejó en el *log*; el ejercicio 3 lo pinta).
- **`gen_ai.conversation.id`**: el chat lo pone en el `ContextoPregunta`, que gana un campo, `conversacion_id: int | None = None` (vacío fuera del chat, en `manage.py preguntar`); el *use case* del chat lo rellena con `replace()` (§5.2), y en Tempo se encuentran todas las trazas de una conversación.
- **Una *tool* que devuelve un error al modelo es un error para quien opera.** El modelo lo lee y se corrige (módulo 94), pero una *tool* que falla mucho es un problema: `error.type = tool_error` en el *span* y en su métrica.

### 3.3 La forma de una traza

Una pregunta con el agente de verdad, `LLMMedido` y `TelemetriaOTel`, con un `LLMFake` que devuelve los `Uso` de una pregunta grabada con Groq y tarda medio segundo en dar el primer trozo (sin gastar *tokens*), y los *spans* impresos en árbol (es lo que Tempo dibuja como una cascada):

```text
invoke_agent asistente  [INTERNAL]
    gastos.asistente.motivo = 'fin'
    gastos.asistente.vueltas = 2
    gastos.hogar.id = 3
    gen_ai.agent.name = 'asistente'
    gen_ai.conversation.id = '12'
    gen_ai.operation.name = 'invoke_agent'
    gen_ai.prompt.name = 'sistema'
    gen_ai.prompt.version = '2026-10-30.1'
    gen_ai.usage.input_tokens = 3762
    gen_ai.usage.output_tokens = 101
  chat openai/gpt-oss-120b  [CLIENT]
      gastos.asistente.coste_usd = 0.000303
      gen_ai.operation.name = 'chat'
      gen_ai.output.type = 'text'
      gen_ai.provider.name = 'groq'
      gen_ai.request.model = 'openai/gpt-oss-120b'
      gen_ai.request.stream = True
      gen_ai.response.finish_reasons = ('tool_calls',)
      gen_ai.response.model = 'openai/gpt-oss-120b'
      gen_ai.usage.cache_read.input_tokens = 0
      gen_ai.usage.input_tokens = 1802
      gen_ai.usage.output_tokens = 55
      gen_ai.usage.reasoning.output_tokens = 31
      server.address = 'api.groq.com'
  execute_tool gasto_por_categoria  [INTERNAL]
      gen_ai.operation.name = 'execute_tool'
      gen_ai.tool.call.id = 'fake-0'
      gen_ai.tool.name = 'gasto_por_categoria'
      gen_ai.tool.type = 'function'
  chat openai/gpt-oss-120b  [CLIENT]
      gastos.asistente.coste_usd = 0.000206
      gen_ai.operation.name = 'chat'
      gen_ai.output.type = 'text'
      gen_ai.provider.name = 'groq'
      gen_ai.request.model = 'openai/gpt-oss-120b'
      gen_ai.request.stream = True
      gen_ai.response.finish_reasons = ('stop',)
      gen_ai.response.model = 'openai/gpt-oss-120b'
      gen_ai.response.time_to_first_chunk = 0.5
      gen_ai.usage.cache_read.input_tokens = 1536
      gen_ai.usage.input_tokens = 1960
      gen_ai.usage.output_tokens = 46
      gen_ai.usage.reasoning.output_tokens = 20
      server.address = 'api.groq.com'
```

Dos llamadas al modelo y una *tool* entre ellas, colgando de la pregunta. La segunda llamada lleva 1.536 *tokens* de caché: el prefijo (instrucciones y declaraciones) es el mismo que en la primera, y Groq lo cobra a mitad de precio. Eso se ve en el coste, con los precios de `gpt-oss-120b` (0,15 USD por millón de entrada, 0,075 de caché y 0,60 de salida): la primera, 1.802 × 0,15 + 55 × 0,60 = 0,000303 USD; la segunda, (1.960 − 1.536) × 0,15 + 1.536 × 0,075 + 46 × 0,60 = 0,000206, con más entrada. Las salidas no son iguales (55 y 46), pero la mayor parte de la diferencia es la caché: sin ella, la segunda costaría 0,000322. La primera llamada no lleva `time_to_first_chunk`: solo pidió una *tool* y no escribió texto, así que no hubo primer trozo que medir. La métrica del primer trozo solo cuenta las vueltas que escriben.

---

## 4. Las métricas

Todos los instrumentos, en un archivo, con sus nombres en Prometheus en el *docstring*. El receptor OTLP de Prometheus traduce: los puntos pasan a guiones bajos, los contadores ganan `_total`, la unidad `s` se convierte en `_seconds` y las unidades entre llaves (`{token}`) desaparecen. Comprobado con Prometheus 3.5.0 recibiendo estas métricas por OTLP:

```python
# asistente/infrastructure/telemetria/instrumentos.py — las métricas del asistente (módulo 98)
"""Con los nombres de las convenciones semánticas GenAI de OpenTelemetry (gen_ai.*), para que cualquier panel, alerta
o herramienta que las conozca las entienda sin traducir. Son de estado "Development": pueden cambiar de nombre, y por
eso están TODAS aquí, en un archivo: si cambian, se cambia un sitio (y el panel de Grafana).

Lo nuestro, con nuestro prefijo (gastos.asistente.*): el coste y las preguntas por motivo.

En Prometheus (el receptor OTLP traduce: puntos → guiones bajos, `_total` en los contadores, la unidad `s` → `_seconds`,
las unidades entre llaves desaparecen):
    gen_ai_client_inference_duration_seconds_bucket        gen_ai_client_inference_usage_input_tokens_total
    gen_ai_client_inference_time_to_first_chunk_seconds_*  gen_ai_client_inference_usage_output_tokens_total
    gen_ai_invoke_agent_duration_seconds_*                 gen_ai_client_inference_usage_cache_read_input_tokens_total
    gen_ai_execute_tool_duration_seconds_*                 gen_ai_client_inference_usage_reasoning_output_tokens_total
    gastos_asistente_coste_usd_total                       gastos_asistente_preguntas_total
    gastos_asistente_cuota_agotada_total
"""

from opentelemetry import metrics

# Los de la especificación para la duración de una inferencia: de 10 ms a 82 s, doblando
CUBOS = [0.01, 0.02, 0.04, 0.08, 0.16, 0.32, 0.64, 1.28, 2.56, 5.12, 10.24, 20.48, 40.96, 81.92]

_medidor = metrics.get_meter("gastos.asistente")

duracion_inferencia = _medidor.create_histogram(
    "gen_ai.client.inference.duration",
    unit="s",
    description="Lo que tarda una llamada al modelo (entera: con streaming, hasta el último trozo)",
    explicit_bucket_boundaries_advisory=CUBOS,
)
primer_trozo = _medidor.create_histogram(
    "gen_ai.client.inference.time_to_first_chunk",
    unit="s",
    description="Lo que tarda en llegar el primer trozo de texto: lo que la persona espera mirando la pantalla",
    explicit_bucket_boundaries_advisory=CUBOS,
)
tokens_entrada = _medidor.create_counter(
    "gen_ai.client.inference.usage.input_tokens", unit="{token}", description="Tokens de entrada (con los de caché)"
)
tokens_salida = _medidor.create_counter(
    "gen_ai.client.inference.usage.output_tokens", unit="{token}", description="Tokens de salida (con el razonamiento)"
)
tokens_cache = _medidor.create_counter(
    "gen_ai.client.inference.usage.cache_read.input_tokens",
    unit="{token}",
    description="De la entrada, los servidos desde la caché del proveedor",
)
tokens_razonamiento = _medidor.create_counter(
    "gen_ai.client.inference.usage.reasoning.output_tokens",
    unit="{token}",
    description="De la salida, los de razonamiento",
)
duracion_agente = _medidor.create_histogram(
    "gen_ai.invoke_agent.duration",
    unit="s",
    description="Lo que tarda una pregunta entera (todas sus vueltas)",
    explicit_bucket_boundaries_advisory=CUBOS,
)
duracion_tool = _medidor.create_histogram(
    "gen_ai.execute_tool.duration",
    unit="s",
    description="Lo que tarda una tool",
    explicit_bucket_boundaries_advisory=[0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
)
coste = _medidor.create_counter(
    "gastos.asistente.coste_usd",
    unit="{USD}",
    description="Coste estimado con la tabla de precios (ASISTENTE_PRECIOS), por modelo",
)
preguntas = _medidor.create_counter(
    "gastos.asistente.preguntas", unit="{pregunta}", description="Preguntas terminadas, por cómo terminaron"
)
cuota_agotada = _medidor.create_counter(
    "gastos.asistente.cuota_agotada",
    unit="{pregunta}",
    description="Preguntas rechazadas por la cuota, por cuál (persona u hogar)",
)
```

Tres reglas para que las métricas sigan siendo baratas:

- **Etiquetas con pocos valores posibles**: el modelo (dos o tres), la *tool* (dieciocho), el motivo de fin, el tipo de error, la versión del *prompt*. Nunca el hogar, la persona ni la conversación.
- **Los *buckets* de la especificación** para la duración de una inferencia: de 10 ms a 82 s, doblando. Las *tools*, con los suyos (son mucho más rápidas).
- **El coste como contador en dólares**, calculado con la tabla de precios en el momento de la llamada. Es una **estimación** para paneles y alertas; lo exacto, por hogar, está en el libro de cuentas (§5).

---

## 5. El libro de cuentas

### 5.1 Una fila por pregunta y modelo

Las métricas dicen cuánto se gasta **en total**; para saber cuánto ha gastado **un hogar** (y si puede seguir), hace falta una tabla. Cada fila es lo que ha gastado una persona con un modelo en una pregunta (o en un título):

```python
# asistente/domain/vo/consumo.py — lo que ha gastado UNA persona con UN modelo en una pregunta (módulo 98)
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
from asistente.domain.vo.uso import Uso


@dataclass(frozen=True, slots=True)
class Consumo:
    """Una fila del libro de cuentas del asistente. Por modelo, porque con la reserva (módulo 94) una pregunta puede
    pasar por dos, y no cuestan lo mismo. El coste se calcula y se GUARDA al apuntarlo: si el proveedor cambia los
    precios, lo de ayer costó lo que costó. None si el modelo no tiene precio (mejor "desconocido" que inventado)."""

    usuario_id: int
    hogar_id: int
    canal: CanalDeConsumo
    modelo: str
    uso: Uso
    coste: Decimal | None
    momento: datetime
    conversacion_id: int | None = None
```

```python
# asistente/domain/enums/canal_de_consumo.py — para qué se llamó al modelo (módulo 98)
from enum import StrEnum


class CanalDeConsumo(StrEnum):
    """Lo que se paga no es solo la respuesta: también lo que el usuario no ve. Separado, se ve qué cuesta cada cosa."""

    CHAT = "chat"  # la respuesta: el agent loop y la llamada que la estructura
    TITULO = "titulo"  # el título de una conversación nueva, con el modelo auxiliar
```

```python
# asistente/infrastructure/database/models/consumo_model.py — el libro de cuentas del asistente (módulo 98)
from django.conf import settings
from django.db import models

from hogares.models import Hogar


class Consumo(models.Model):
    """Una fila por pregunta y modelo (y una por título). Solo se añaden. Sin el texto de la pregunta ni de la respuesta:
    es contabilidad, no un registro de conversaciones (privacidad, módulo 107).

    Si se borra la persona o el hogar, la fila se queda sin ellos (SET_NULL): el dinero se gastó, y el total del mes no
    puede cambiar porque alguien se dé de baja."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    hogar = models.ForeignKey(Hogar, on_delete=models.SET_NULL, null=True, related_name="+")
    conversacion_id = models.BigIntegerField(null=True, blank=True)  # sin FK: borrar la conversación no borra el gasto
    canal = models.CharField(max_length=20)
    modelo = models.CharField(max_length=100)
    tokens_entrada = models.PositiveIntegerField()  # incluye los de la caché
    tokens_cache = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField()  # incluye el razonamiento
    tokens_razonamiento = models.PositiveIntegerField(default=0)
    coste = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)  # USD; null: sin precio
    momento = models.DateTimeField()

    class Meta:
        indexes = [
            # la cuota de una persona (hoy) y la de un hogar (este mes): por hogar y momento, y la persona dentro
            models.Index(fields=["hogar", "momento"], name="asistente_consumo_hogar"),
            models.Index(fields=["usuario", "hogar", "momento"], name="asistente_consumo_persona"),
            models.Index(fields=["momento"], name="asistente_consumo_momento"),  # el informe de costes de un mes
        ]

    def __str__(self):
        return f"{self.modelo}: {self.tokens_entrada}+{self.tokens_salida}"
```

Las decisiones del modelo de datos:

- **Por modelo**: con la reserva, una pregunta puede pasar por dos, y no cuestan lo mismo.
- **El coste se guarda al apuntarlo**: si el proveedor cambia los precios, lo de ayer costó lo que costó. `None` si el modelo no tiene precio en la tabla: mejor "desconocido" que inventado.
- **`SET_NULL` y sin FK a la conversación**: si se borra la persona, el hogar o la conversación, el gasto sigue ahí. El dinero se gastó, y el total del mes no puede cambiar porque alguien se dé de baja.
- **Sin texto**: ni la pregunta ni la respuesta. Es contabilidad, no un registro de conversaciones.
- **Tres índices**, uno por consulta: la cuota de una persona hoy, la de un hogar este mes, el informe de un mes entero.

### 5.2 Contar también lo que se cancela

¿De dónde sale el uso? `ResultadoAgente.uso` (módulo 94) solo existe si el agente **termina**. Si la persona cancela en la tercera vuelta, las dos primeras se pagaron y no hay resultado que las cuente. Por eso el uso se suma **turno a turno**, con un *decorator* del observador que deja pasar cada paso al del chat:

```python
# asistente/application/chat/contador_de_uso.py — lo que gasta una pregunta, modelo a modelo (módulo 98)
from collections import defaultdict
from datetime import datetime

from asistente.application.ports.i_observador_agente import IObservadorAgente
from asistente.application.ports.i_tarifas import ITarifas
from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
from asistente.domain.vo.consumo import Consumo
from asistente.domain.vo.respuesta_llm import RespuestaLLM
from asistente.domain.vo.uso import Uso


class ContadorDeUso(IObservadorAgente):
    """Un decorator del observador: deja pasar cada paso al de dentro (el del chat) y, de paso, suma el uso de cada
    turno del modelo, por modelo. Así lo gastado se sabe AUNQUE la pregunta no termine: si la persona cancela en la
    tercera vuelta, las dos primeras se pagaron, y ResultadoAgente (que no llega a existir) no lo diría.

    Por modelo, porque con la reserva una pregunta puede pasar por dos y no cuestan lo mismo."""

    def __init__(self, dentro: IObservadorAgente):
        self.dentro = dentro
        self.usos: dict[str, Uso] = defaultdict(Uso)

    def sumar(self, respuesta: RespuestaLLM | None) -> None:
        """También para lo que no pasa por el agente (el título)."""
        if respuesta is not None:
            self.usos[respuesta.modelo] += respuesta.uso

    def respuesta(self, respuesta):
        self.sumar(respuesta)  # antes que el de dentro: si este corta (cancelada), el turno ya se ha pagado
        self.dentro.respuesta(respuesta)

    def llamada(self, llamada):
        self.dentro.llamada(llamada)

    def resultado(self, resultado, duracion_ms):
        self.dentro.resultado(resultado, duracion_ms)

    def artefacto(self, artefacto):
        self.dentro.artefacto(artefacto)

    def consumos(
        self,
        *,
        usuario_id: int,
        hogar_id: int,
        conversacion_id: int | None,
        canal: CanalDeConsumo,
        tarifas: ITarifas,
        momento: datetime,
    ) -> list[Consumo]:
        consumos = []
        for modelo, uso in self.usos.items():
            if uso.total == 0:  # un modelo que no contestó (o un proveedor que no manda el uso): nada que apuntar
                continue
            precio = tarifas.precio(modelo)
            coste = precio.coste(uso) if precio else None
            consumos.append(Consumo(usuario_id, hogar_id, canal, modelo, uso, coste, momento, conversacion_id))
        return consumos
```

Y el *use case* del chat lo apunta en un `finally`, también si la pregunta se cancela o falla, y el título aparte, en su canal:

```diff
diff --git a/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py b/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
--- a/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
+++ b/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
@@ -1,6 +1,7 @@
-# asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py — el chat, de punta a punta (módulo 97)
+# asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py — el chat, de punta a punta (módulos 97 y 98)
 """Una pregunta en una conversación guardada:
 
-1. la conversación es de quien pregunta (si no, 404) y el contexto sale de la sesión (hogar, Actor LECTOR, "hoy");
+1. la conversación es de quien pregunta (si no, 404) y el contexto sale de la sesión (hogar, Actor LECTOR, "hoy"); si
+   ha agotado su cuota (módulo 98), CuotaAgotadaException;
 2. si hay adjunto, se guarda y su texto (OCR) entra en la pregunta, marcado como no fiable;
 3. la pregunta se guarda ANTES de llamar al modelo: si algo falla, se ve qué se preguntó;
@@ -8,5 +9,6 @@
    exportado queda ligado a la pregunta en cuanto se guarda (si la pregunta no termina, se borra con la conversación);
 5. la respuesta se guarda con sus turnos intermedios (ocultos), los artefactos y las preguntas de seguimiento;
-6. tras la primera respuesta, el título, con el modelo auxiliar.
+6. tras la primera respuesta, el título, con el modelo auxiliar;
+7. lo gastado, por modelo, se apunta SIEMPRE (también si se cancela o falla a mitad): se ha pagado (módulo 98).
 
 Cancelada o sin modelo disponible, la pregunta queda "incompleta": se ve en el chat, pero ya no viaja al modelo.
@@ -15,12 +17,16 @@ Cancelada o sin modelo disponible, la pregunta queda "incompleta": se ve en el c
 import logging
 from collections.abc import Callable
+from dataclasses import replace
 from typing import Any
 
 from asistente.application.agent.agente import Agente
 from asistente.application.agent.contexto_pregunta import ContextoPregunta
+from asistente.application.agent.observador_mudo import ObservadorMudo
 from asistente.application.agent.resultado_agente import ResultadoAgente
 from asistente.application.chat.adjunto import MAX_BYTES, TIPOS, con_adjunto
+from asistente.application.chat.contador_de_uso import ContadorDeUso
 from asistente.application.chat.observador_del_chat import ObservadorDelChat
 from asistente.application.chat.titular import titular
+from asistente.application.cuotas.calcular_cuota import calcular_cuota
 from asistente.application.ports.i_almacen_de_archivos import IAlmacenDeArchivos
 from asistente.application.ports.i_lector_de_adjuntos import ILectorDeAdjuntos
@@ -28,4 +34,5 @@ from asistente.application.ports.i_llm import ILLM
 from asistente.application.ports.i_membresias import IMembresias
 from asistente.application.ports.i_observador_agente import IObservadorAgente
+from asistente.application.ports.i_tarifas import ITarifas
 from asistente.application.responder_pregunta_use_case.dtos.responder_pregunta_input_dto import (
     ResponderPreguntaInputDTO,
@@ -36,9 +43,13 @@ from asistente.application.responder_pregunta_use_case.i_responder_pregunta_use_
 from asistente.domain.bo.conversacion import Conversacion
 from asistente.domain.bo.propuesta import Propuesta
+from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
 from asistente.domain.enums.rol_mensaje import RolMensaje
 from asistente.domain.exceptions.adjunto_no_valido_exception import AdjuntoNoValidoException
 from asistente.domain.exceptions.llm_exception import LLMException
 from asistente.domain.exceptions.pregunta_cancelada_exception import PreguntaCanceladaException
+from asistente.domain.repositories.i_consumo_query_service import IConsumoQueryService
+from asistente.domain.repositories.i_consumo_repository import IConsumoRepository
 from asistente.domain.repositories.i_conversacion_command_repository import IConversacionCommandRepository
+from asistente.domain.repositories.i_plan_del_hogar_repository import IPlanDelHogarRepository
 from asistente.domain.repositories.i_propuesta_command_repository import IPropuestaCommandRepository
 from asistente.domain.vo.mensaje import Mensaje
@@ -68,8 +79,19 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
         reloj: IReloj,
         uow: IUnidadDeTrabajo,
+        # Módulo 98: las cuotas y el libro de cuentas
+        planes: IPlanDelHogarRepository,
+        tarifas: ITarifas,
+        consumos: IConsumoRepository,
+        consultas_de_consumo: IConsumoQueryService,
     ):
         self.conversaciones, self.propuestas, self.crear_agente = conversaciones, propuestas, crear_agente
         self.llm_auxiliar, self.membresias, self.lector, self.almacen = llm_auxiliar, membresias, lector, almacen
         self.reloj, self.uow = reloj, uow
+        self.planes, self.tarifas, self.consumos, self.consultas_de_consumo = (
+            planes,
+            tarifas,
+            consumos,
+            consultas_de_consumo,
+        )
 
     def ejecutar(self, entrada: ResponderPreguntaInputDTO) -> int | None:
@@ -80,4 +102,12 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
             usuario_id=usuario_id, hogar_id=entrada.hogar_id, membresias=self.membresias, reloj=self.reloj
         )
+        contexto = replace(contexto, conversacion_id=conversacion.id)
+        calcular_cuota(
+            contexto,
+            self.reloj.ahora(),
+            planes=self.planes,
+            tarifas=self.tarifas,
+            consumos=self.consultas_de_consumo,
+        ).exigir(self.reloj.ahora())
         historial = self.conversaciones.historial(conversacion.id)
         pregunta = self._pregunta(entrada)
@@ -93,6 +123,7 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
             lambda ruta: self._ligar_archivo(pregunta_id, ruta),
         )
+        contador = ContadorDeUso(observador)
         try:
-            r = self.crear_agente(observador).responder(
+            r = self.crear_agente(contador).responder(
                 (*historial, pregunta.mensaje), contexto, estructurada=True, al_texto=observador.texto
             )
@@ -109,8 +140,13 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
             self.conversaciones.marcar_incompleto(pregunta_id, "error")  # un bug nuestro: no queda sin respuesta
             raise
+        finally:
+            self._apuntar(contador, contexto, CanalDeConsumo.CHAT)
 
         titulo = None
         if not any(m.rol == RolMensaje.USUARIO for m in historial):  # la primera pregunta: el título
-            titulo, _ = titular(self.llm_auxiliar, entrada.texto)
+            titulo, respuesta_titulo = titular(self.llm_auxiliar, entrada.texto)
+            del_titulo = ContadorDeUso(ObservadorMudo())
+            del_titulo.sumar(respuesta_titulo)
+            self._apuntar(del_titulo, contexto, CanalDeConsumo.TITULO)
         datos = self._datos(r, observador)
         with self.uow:
@@ -125,4 +161,17 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
         return ids[-1]
 
+    def _apuntar(self, contador: ContadorDeUso, contexto: ContextoPregunta, canal: CanalDeConsumo) -> None:
+        consumos = contador.consumos(
+            usuario_id=contexto.usuario_id,
+            hogar_id=contexto.hogar.id,
+            conversacion_id=contexto.conversacion_id,
+            canal=canal,
+            tarifas=self.tarifas,
+            momento=self.reloj.ahora(),
+        )
+        if consumos:
+            with self.uow:
+                self.consumos.anotar(consumos)
+
     def _pregunta(self, entrada: ResponderPreguntaInputDTO) -> MensajeDeConversacion:
         """La pregunta que viaja al modelo y la que se ve: distintas si hay adjunto (el modelo lee también su texto)."""
```

> ⚠️ **El orden dentro del *decorator* importa.** `respuesta()` suma **antes** de pasar el turno al observador del chat. Si el de dentro corta (la persona se ha ido), lanza la excepción después de que el turno, que ya se ha pagado, esté sumado. Al revés, se perdería justo el último.

---

## 6. Las cuotas

![Dos cuotas, dos unidades: tokens por persona y día, y dólares por hogar y mes; cualquiera de las dos agotada da un 429 con Retry-After antes del stream; el día y el mes son los del hogar](img/98-cuotas.svg)

### 6.1 Dos límites, dos unidades

```python
# asistente/domain/vo/cuota.py — lo que un plan permite gastar (módulo 98)
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Cuota:
    """Dos límites, con dos unidades, porque protegen dos cosas distintas:

    - tokens al DÍA por PERSONA: el reparto justo dentro del hogar (que una persona no agote lo de todos) y el ritmo
      (un script o un bucle se para en horas, no a fin de mes). En tokens, porque es lo que limita el proveedor;
    - dólares al MES por HOGAR: el presupuesto del negocio. En dinero, porque los modelos no cuestan lo mismo.
    """

    tokens_dia_persona: int
    coste_mes_hogar: Decimal

    def __post_init__(self):
        if self.tokens_dia_persona <= 0 or self.coste_mes_hogar <= 0:
            raise ValueError("Una cuota sin margen no es una cuota: es un plan sin asistente.")
```

```python
# asistente/domain/vo/estado_de_cuota.py — cuánto lleva gastado quien pregunta, y si puede seguir (módulo 98)
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from asistente.domain.enums.plan import Plan
from asistente.domain.exceptions.cuota_agotada_exception import CuotaAgotadaException
from asistente.domain.vo.cuota import Cuota

# Lo que lee quien pregunta cuando se acaba cada cuota: lo usan exigir() y la vista de la pregunta (su 429)
MENSAJES_AGOTADA = {
    "hogar": "El hogar ha llegado al límite del asistente de este mes.",
    "persona": "Has llegado al límite de preguntas de hoy. Mañana vuelves a tenerlo.",
}


@dataclass(frozen=True, slots=True)
class EstadoDeCuota:
    plan: Plan
    cuota: Cuota
    tokens_hoy: int  # de esta persona en este hogar, desde las 00:00 del hogar
    coste_mes: Decimal  # de todo el hogar, desde el día 1 del mes del hogar
    manana: datetime  # cuándo vuelve a empezar el día (y la cuota de la persona)
    mes_siguiente: datetime  # cuándo vuelve a empezar el mes (y la del hogar)

    @property
    def tokens_restantes(self) -> int:
        return max(0, self.cuota.tokens_dia_persona - self.tokens_hoy)

    @property
    def agotada_persona(self) -> bool:
        return self.tokens_hoy >= self.cuota.tokens_dia_persona

    @property
    def agotada_hogar(self) -> bool:
        return self.coste_mes >= self.cuota.coste_mes_hogar

    def exigir(self, ahora: datetime) -> None:
        """Se comprueba ANTES de preguntar, con lo gastado hasta ahora: una pregunta empezada termina aunque se pase
        (cortarla a medias sería pagar por nada). Por eso la última del día puede pasarse un poco; el límite por
        pregunta (Limites.max_tokens_por_pregunta, módulo 94) acota cuánto."""
        if self.agotada_hogar:
            raise CuotaAgotadaException(
                MENSAJES_AGOTADA["hogar"],
                segundos=_segundos(ahora, self.mes_siguiente),
                renueva=self.mes_siguiente.isoformat(),
            )
        if self.agotada_persona:
            raise CuotaAgotadaException(
                MENSAJES_AGOTADA["persona"],
                segundos=_segundos(ahora, self.manana),
                renueva=self.manana.isoformat(),
            )


def _segundos(ahora: datetime, hasta: datetime) -> int:
    return max(1, int((hasta - ahora).total_seconds()))
```

`exigir()` mira lo gastado **hasta ahora**: una pregunta empezada termina aunque se pase, porque cortarla a medias sería pagar por nada. La última del día puede pasarse un poco; cuánto, lo acota `Limites.max_tokens_por_pregunta` (módulo 94, `ASISTENTE_TOKENS_POR_PREGUNTA`: 10.000, entrada + salida de todas las vueltas). No es un corte: al pasarlo, la vuelta siguiente es la última, así que una pregunta puede pasarse, como mucho, en lo que gaste esa vuelta. Y si están agotadas las dos, manda la del hogar: su `Retry-After` es el más largo, y es el que de verdad decide cuándo se vuelve a poder.

### 6.2 El día y el mes del hogar

```python
# asistente/application/cuotas/calcular_cuota.py — cuánto lleva gastado alguien, según su plan (módulo 98)
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.ports.i_tarifas import ITarifas
from asistente.domain.repositories.i_consumo_query_service import IConsumoQueryService
from asistente.domain.repositories.i_plan_del_hogar_repository import IPlanDelHogarRepository
from asistente.domain.vo.estado_de_cuota import EstadoDeCuota


def calcular_cuota(
    contexto: ContextoPregunta,
    ahora: datetime,
    *,
    planes: IPlanDelHogarRepository,
    tarifas: ITarifas,
    consumos: IConsumoQueryService,
) -> EstadoDeCuota:
    """El día y el mes son los del HOGAR (su zona horaria, como "este mes" en las tools): "vuelve mañana" significa
    mañana para quien lo lee, no a la una de la madrugada porque el servidor está en UTC."""
    zona = ZoneInfo(contexto.hogar.zona_horaria)
    hoy = ahora.astimezone(zona).date()
    plan = planes.plan_de(contexto.hogar.id)
    return EstadoDeCuota(
        plan=plan,
        cuota=tarifas.cuota(plan),
        tokens_hoy=consumos.tokens(contexto.usuario_id, contexto.hogar.id, _medianoche(hoy, zona)),
        coste_mes=consumos.coste(contexto.hogar.id, _medianoche(hoy.replace(day=1), zona)),
        manana=_medianoche(hoy + timedelta(days=1), zona),
        mes_siguiente=_medianoche((hoy.replace(day=1) + timedelta(days=32)).replace(day=1), zona),
    )


def _medianoche(dia: date, zona: ZoneInfo) -> datetime:
    """Las 00:00 de ese día allí (con su cambio de hora, si lo hay: no se suma 24 h a la de hoy)."""
    return datetime(dia.year, dia.month, dia.day, tzinfo=zona)
```

El "hoy" del hogar, como el de las *tools* (módulo 94): "vuelve mañana" es mañana para quien lo lee, no la una de la madrugada porque el servidor esté en UTC. Y la medianoche se construye en la zona del hogar, no sumando 24 horas, porque el día del cambio de hora tiene 23 o 25.

### 6.3 Los planes: el de cada hogar, y lo que permite cada uno

Son dos cosas distintas: **qué plan tiene cada hogar** es un dato, y va en la base de datos; **qué permite cada plan** es configuración comercial, y va en los ajustes.

El plan es un *enum* con dos valores, y la tabla tiene una fila solo por cada hogar que **no** está en el básico: sin fila, básico. Un hogar nuevo tiene asistente sin hacer nada, y volver al básico es borrar su fila:

```python
# asistente/domain/enums/plan.py — los planes del asistente: cada uno con su cuota (módulo 98)
from enum import StrEnum


class Plan(StrEnum):
    BASICO = "basico"  # el de todos los hogares, sin hacer nada
    PLUS = "plus"  # más preguntas al día y más gasto al mes (lo asigna el personal: manage.py plan_asistente)
```

```python
# asistente/infrastructure/database/models/plan_del_hogar_model.py — el plan de cada hogar (módulo 98)
from django.db import models

from hogares.models import Hogar


class PlanDelHogar(models.Model):
    """Solo los hogares con un plan distinto del básico tienen fila: sin fila, básico."""

    hogar = models.OneToOneField(Hogar, on_delete=models.CASCADE, primary_key=True, related_name="+")
    plan = models.CharField(max_length=20)
    actualizado = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.hogar_id}: {self.plan}"
```

```python
# asistente/infrastructure/database/repositories/plan_del_hogar_repository_orm.py (módulo 98)
from asistente.domain.enums.plan import Plan
from asistente.domain.repositories.i_plan_del_hogar_repository import IPlanDelHogarRepository
from asistente.infrastructure.database.models.plan_del_hogar_model import PlanDelHogar as PlanDelHogarModel


class PlanDelHogarRepositoryORM(IPlanDelHogarRepository):
    def plan_de(self, hogar_id):
        fila = PlanDelHogarModel.objects.filter(hogar_id=hogar_id).values_list("plan", flat=True).first()
        return Plan(fila) if fila else Plan.BASICO

    def asignar(self, hogar_id, plan):
        if plan == Plan.BASICO:  # el de por defecto no necesita fila
            PlanDelHogarModel.objects.filter(hogar_id=hogar_id).delete()
        else:
            PlanDelHogarModel.objects.update_or_create(hogar_id=hogar_id, defaults={"plan": str(plan)})
```

Su *port*, `IPlanDelHogarRepository` (en el dominio), son esos dos métodos: `plan_de(hogar_id) -> Plan` y `asignar(hogar_id, plan)`. `calcular_cuota()` (§6.2) lee con el primero; el segundo lo usa un *use case*, `AsignarPlanUseCase`, que solo llama a `asignar` dentro de la unidad de trabajo (módulo 88). Lo lanza el personal con un comando; con pagos, lo lanzaría el *webhook* del proveedor de pagos (Stripe…), con el mismo *use case*:

```python
# asistente/management/commands/plan_asistente.py — cambiar el plan de un hogar (módulo 98)
"""manage.py plan_asistente --hogar 1 plus — con pagos, lo haría el webhook del proveedor de pagos (Stripe…) con el
mismo use case."""

from django.core.management.base import BaseCommand, CommandError

from asistente.application.asignar_plan_use_case.dtos.asignar_plan_input_dto import AsignarPlanInputDTO
from asistente.domain.enums.plan import Plan
from asistente.infrastructure import container
from hogares.models import Hogar


class Command(BaseCommand):
    help = "Asigna un plan del asistente a un hogar."

    def add_arguments(self, parser):
        parser.add_argument("--hogar", type=int, required=True)
        parser.add_argument("plan", choices=[str(p) for p in Plan])

    def handle(self, *args, **o):
        if not Hogar.objects.filter(pk=o["hogar"]).exists():
            raise CommandError(f"No existe el hogar {o['hogar']}.")
        container.asignar_plan().ejecutar(AsignarPlanInputDTO(o["hogar"], Plan(o["plan"])))
        cuota = container.TarifasDesdeAjustes().cuota(Plan(o["plan"]))
        self.stdout.write(
            f"Hogar {o['hogar']}: plan {o['plan']} ({cuota.tokens_dia_persona} tokens al día por persona, "
            f"{cuota.coste_mes_hogar} USD al mes por hogar)."
        )
```

```text
$ uv run python manage.py plan_asistente --hogar 1 plus
Hogar 1: plan plus (400000 tokens al día por persona, 5.00 USD al mes por hogar).
$ uv run python manage.py plan_asistente --hogar 1 basico
Hogar 1: plan basico (80000 tokens al día por persona, 0.50 USD al mes por hogar).
$ uv run python manage.py plan_asistente --hogar 99 plus
CommandError: No existe el hogar 99.
```

Lo que permite cada plan, y lo que cuesta cada modelo, va detrás de otro *port*, `ITarifas` (`precio(modelo) -> Precio | None` y `cuota(plan) -> Cuota`), leído de los ajustes: es configuración comercial, y cambia sin tocar el dominio:

```python
# backend/config/settings/base.py (extracto)
# Módulo 98: el proveedor, como lo nombran las convenciones GenAI de OpenTelemetry (gen_ai.provider.name)
ASISTENTE_PROVEEDOR = env("ASISTENTE_PROVEEDOR", default="groq")
# Las cuotas de cada plan: tokens al día por persona (entrada + salida) y dólares al mes por hogar. Una pregunta del chat
# gasta entre 3.000 y 15.000 tokens (módulo 96), unos 6.000 una normal: el básico da para unas 13 al día por persona.
ASISTENTE_PLANES = {
    "basico": {"tokens_dia_persona": 80_000, "coste_mes_hogar": "0.50"},
    "plus": {"tokens_dia_persona": 400_000, "coste_mes_hogar": "5.00"},
}
```

```python
# asistente/infrastructure/tarifas/tarifas_desde_ajustes.py — precios y cuotas, de los ajustes de Django (módulo 98)
import logging
from decimal import Decimal

from django.conf import settings

from asistente.application.ports.i_tarifas import ITarifas
from asistente.domain.vo.cuota import Cuota
from asistente.domain.vo.precio import Precio

logger = logging.getLogger(__name__)


class TarifasDesdeAjustes(ITarifas):
    def precio(self, modelo):
        p = settings.ASISTENTE_PRECIOS.get(modelo)
        if not p:  # el system check lo impide para los modelos de los ajustes; uno pedido a mano (--modelo), no
            logger.warning("Modelo sin precio: su consumo no cuenta para la cuota del hogar", extra={"modelo": modelo})
            return None
        return Precio(*(Decimal(x) for x in p))

    def cuota(
        self, plan
    ):  # un plan sin cuota en los ajustes es un KeyError al arrancar la primera pregunta (y un test)
        c = settings.ASISTENTE_PLANES[str(plan)]
        return Cuota(tokens_dia_persona=int(c["tokens_dia_persona"]), coste_mes_hogar=Decimal(c["coste_mes_hogar"]))
```

> ⚠️ **Un modelo sin precio no cuenta para la cuota del hogar.** `precio()` devuelve `None`, el apunte se guarda con `coste = NULL` y la cuota mensual es `SUM(coste)`: lo gastado con ese modelo es cero para el límite en dólares (la diaria por persona, en *tokens*, sí lo cuenta). Pasa en cuanto se añade un modelo de reserva o se cambia el principal sin tocar la tabla (el 106 añade Claude). Por eso un *system check* de Django (`asistente/infrastructure/tarifas/comprobar_precios.py`, `asistente.E001`) no deja arrancar (`check`, `migrate`, `runserver`) si `ASISTENTE_MODELO`, el auxiliar o alguno de la reserva no está en `ASISTENTE_PRECIOS`. Un modelo pedido a mano (`probar_llm --modelo …`) puede no tenerlo: para ese, un `logger.warning` al buscar su precio.
>
> ```python
> @checks.register()
> def modelos_con_precio(app_configs=None, **kwargs):
>     modelos = [settings.ASISTENTE_MODELO, *settings.ASISTENTE_MODELOS_RESERVA, settings.ASISTENTE_MODELO_AUXILIAR]
>     return [
>         checks.Error(f"El modelo {m} no tiene precio en ASISTENTE_PRECIOS.", hint="…", id="asistente.E001")
>         for m in dict.fromkeys(modelos)  # sin repetir, en su orden
>         if m and m not in settings.ASISTENTE_PRECIOS
>     ]
> ```

`@checks.register()` registra la función **al importar el módulo**, y nadie importa `tarifas/comprobar_precios.py` por su cuenta: sin un `import` en `AsistenteConfig.ready()`, el *check* no se ejecuta nunca, y la configuración parece protegida sin estarlo. Va ahí con el otro módulo que Django no descubre solo, la métrica de los hogares sin cuota (§8.3):

```diff
diff --git a/backend/asistente/apps.py b/backend/asistente/apps.py
--- a/backend/asistente/apps.py
+++ b/backend/asistente/apps.py
@@ -5,2 +5,9 @@ class AsistenteConfig(AppConfig):
     name = "asistente"
     verbose_name = "Asistente (agente de IA)"
+
+    def ready(self):
+        # Lo que Django no descubre solo (módulo 98)
+        from .infrastructure.metrics import metricas_asistente
+        from .infrastructure.tarifas import comprobar_precios  # noqa: F401 (un system check: se registra al importarlo)
+
+        metricas_asistente.registrar()  # sin OpenTelemetry activo, el SDK nunca llama a la función
```

Con un modelo de reserva que no está en la tabla:

```text
$ ASISTENTE_MODELOS_RESERVA=modelo-nuevo uv run python manage.py check
SystemCheckError: System check identified some issues:

ERRORS:
?: (asistente.E001) El modelo modelo-nuevo no tiene precio en ASISTENTE_PRECIOS.
	HINT: Añade sus dólares por millón de tokens (entrada, salida, caché): sin ellos, lo que gasta no cuenta para la cuota mensual del hogar.

System check identified 1 issue (0 silenced).
```

Sale con código 1, así que tampoco arrancan `migrate` ni `runserver`. Quita la línea de `comprobar_precios` de `ready()` y la misma orden dice `System check identified no issues`.

### 6.4 El `429`, antes del *stream*

Como el `404` del módulo 97: lo que se puede comprobar antes de empezar, se comprueba antes, porque después del `200` ya no se puede cambiar el código. La vista consulta la cuota y, si está agotada, responde `429` con `Retry-After`; el manejador de errores de la API ya sabe ponerlo a partir de `segundos` (módulo 92):

```diff
diff --git a/backend/asistente/infrastructure/api/v1/views/preguntar_view.py b/backend/asistente/infrastructure/api/v1/views/preguntar_view.py
--- a/backend/asistente/infrastructure/api/v1/views/preguntar_view.py
+++ b/backend/asistente/infrastructure/api/v1/views/preguntar_view.py
@@ -11,4 +11,5 @@
 
 from django.http import StreamingHttpResponse
+from django.utils import timezone
 from drf_spectacular.utils import OpenApiResponse, extend_schema
 from rest_framework.exceptions import ValidationError
@@ -18,4 +19,5 @@ from rest_framework.views import APIView
 
 from asistente.application.chat.adjunto import MAX_BYTES, TIPOS, Adjunto
+from asistente.application.consultar_cuota_use_case.dtos.consultar_cuota_input_dto import ConsultarCuotaInputDTO
 from asistente.application.obtener_conversacion_use_case.dtos.obtener_conversacion_input_dto import (
     ObtenerConversacionInputDTO,
@@ -25,4 +27,5 @@ from asistente.application.responder_pregunta_use_case.dtos.responder_pregunta_i
 )
 from asistente.domain.exceptions.adjunto_no_valido_exception import AdjuntoNoValidoException
+from asistente.domain.exceptions.cuota_agotada_exception import CuotaAgotadaException
+from asistente.domain.vo.estado_de_cuota import MENSAJES_AGOTADA
 from asistente.infrastructure import container
 from asistente.infrastructure.api.v1.serializers.pregunta_serializer import PreguntaSerializer
@@ -30,4 +33,5 @@ from asistente.infrastructure.api.v1.streaming.transmitir import transmitir
 from asistente.infrastructure.api.v1.views.sin_negociacion import SinNegociacion
 from asistente.infrastructure.database.models.conversacion_model import Conversacion as ConversacionModel
+from asistente.infrastructure.telemetria import instrumentos
 from core.infrastructure.api.views import consultas
 from hogares.infrastructure.api.base.hogar_desde_url_mixin import HogarDesdeUrlMixin
@@ -35,4 +40,4 @@ from hogares.infrastructure.api.base.rol_en_hogar import RolEnHogar
 from hogares.models import Membresia
 
 
 class PreguntarView(HogarDesdeUrlMixin, APIView):
@@ -44,5 +53,7 @@ class PreguntarView(HogarDesdeUrlMixin, APIView):
     parser_classes = [JSONParser, MultiPartParser]
     content_negotiation_class = SinNegociacion
-    throttle_scope = "asistente"  # cada pregunta cuesta tokens: un límite por persona (las cuotas, módulo 98)
+    # Dos frenos distintos: el throttle (20 por minuto) para las ráfagas (un doble clic, un script); la cuota del plan
+    # (módulo 98) para el gasto del día y del mes
+    throttle_scope = "asistente"
 
     @extend_schema(
@@ -57,4 +68,14 @@ class PreguntarView(HogarDesdeUrlMixin, APIView):
         if container.obtener_conversacion().ejecutar(ObtenerConversacionInputDTO(hogar_id, actor, pk)) is None:
             raise consultas.no_encontrado(ConversacionModel)
+        # Módulo 98: la cuota, también ahora (un 429 con Retry-After). El use case la vuelve a mirar al empezar
+        cuota = container.consultar_cuota().ejecutar(ConsultarCuotaInputDTO(hogar_id, actor))
+        if cuota.agotada:
+            instrumentos.cuota_agotada.add(
+                1, {"gastos.asistente.plan": cuota.plan, "gastos.asistente.cuota": cuota.agotada_por}
+            )
+            segundos = max(1, int((cuota.renueva - timezone.now()).total_seconds()))
+            raise CuotaAgotadaException(
+                MENSAJES_AGOTADA[cuota.agotada_por], segundos=segundos, renueva=cuota.renueva.isoformat()
+            )
         adjunto = self._adjunto(datos.validated_data.get("archivo"))
         texto = datos.validated_data["texto"]
```

La vista no tiene un `ContextoPregunta`: usa el DTO de `ConsultarCuotaUseCase`, el mismo que contesta `GET …/cuota/`, con `agotada`, `agotada_por` (`"persona"`, `"hogar"` o vacío) y `renueva`. Los textos son los de `MENSAJES_AGOTADA`, los mismos de `exigir()`.

Y el *use case* la vuelve a mirar al empezar. Entre una cosa y otra puede haber terminado otra pregunta de la misma persona (dos pestañas): si ahora está agotada, la regla del dominio llega como un evento `error` con su mensaje, no como "error inesperado":

```diff
diff --git a/backend/asistente/infrastructure/api/v1/streaming/transmitir.py b/backend/asistente/infrastructure/api/v1/streaming/transmitir.py
--- a/backend/asistente/infrastructure/api/v1/streaming/transmitir.py
+++ b/backend/asistente/infrastructure/api/v1/streaming/transmitir.py
@@ -23,4 +23,5 @@ from asgiref.sync import sync_to_async
 
 from asistente.infrastructure.api.v1.streaming.emisor_sse import EmisorSSE
+from core.domain.exceptions.dominio_exception import DominioException
 from core.infrastructure.logging.request_id import request_id_var
 
@@ -61,4 +62,6 @@ def transmitir(trabajo: Callable[[EmisorSSE], object], *, latido: float = LATIDO
                 # uno en ASGI): una sola conexión a la base de datos, que Django cierra al terminar
                 await sync_to_async(trabajo, thread_sensitive=True)(emisor)
+            except DominioException as e:  # módulo 98: una regla (la cuota se ha agotado desde que se comprobó)
+                emisor.emitir("error", {"detalle": e.mensaje, "codigo": e.codigo})
             except Exception:
                 logger.exception("Error en la respuesta en streaming")
```

Con el *backend* de los E2E y su LLM falso (100 *tokens* de entrada y 20 de salida por llamada), tras tres preguntas, y después con la cuota del día gastada:

```text
$ curl -s localhost:8000/api/v1/hogares/1/asistente/cuota/ -H "Authorization: Bearer $ACCESS"
{
    "plan": "basico",
    "tokens_hoy": 1200,
    "tokens_dia": 80000,
    "coste_mes": "0.000257",
    "coste_mes_maximo": "0.500000",
    "agotada": false,
    "agotada_por": "",
    "renueva": "2026-10-31T00:00:00+01:00"
}

$ curl -s -i -X POST localhost:8000/api/v1/hogares/1/asistente/conversaciones/1/preguntar/ … (con la cuota del día gastada)
HTTP/1.1 429 Unknown Status
Content-Type: application/json
Retry-After: 84842
Content-Length: 246

{"type":"cuota_agotada","title":"Has llegado al límite de preguntas de hoy. Mañana vuelves a tenerlo.","status":429,"detail":{"segundos":84842,"renueva":"2026-10-31T00:00:00+01:00"},"errors":null,"request_id":"f4f6138b5a294a24a0b1d9f4ffbeb775"}
```

`Retry-After: 84842`: los segundos hasta la medianoche **de Madrid**, que es lo que dice `renueva`.

### 6.5 En la interfaz

`GET …/asistente/cuota/` alimenta un aviso en el chat: nada por debajo de la mitad; a partir de ahí, una barra y "hoy te quedan unas N preguntas" (en *tokens* para el *backend*, en preguntas para quien lo lee, a unos 6.000 por pregunta, la misma cifra que el comentario de `ASISTENTE_PLANES`: con el básico, unas 13 al día); agotada, cuándo vuelve a haber:

```html
<!-- frontend/src/app/features/asistente/components/cuota/cuota.html -->
@let c = cuota();
@if (c.agotada) {
  <p class="m-0 text-sm text-error" role="status">
    @if (c.agotada_por === 'hogar') {
      El hogar ha llegado al límite del asistente de este mes.
    } @else {
      Has llegado al límite de preguntas de hoy.
    }
    Vuelve a haber a partir del {{ c.renueva | date: 'd/M, HH:mm' }}.
  </p>
} @else if (usado() >= 50) {
  <div class="flex items-center gap-2 text-sm text-texto-suave" role="status">
    <mat-progress-bar
      class="max-w-40"
      mode="determinate"
      [value]="usado()"
      aria-label="Cuota de hoy usada"
    />
    <span>Hoy te quedan unas {{ preguntas() | number }} preguntas</span>
  </div>
}
```

---

## 7. El coste por hogar y por modelo

Del libro de cuentas, no de Prometheus: en las métricas no hay hogares. Un *use case* de consulta para el personal y un comando:

```python
# asistente/management/commands/coste_asistente.py — lo que ha costado el asistente, por hogar y modelo (módulo 98)
"""manage.py coste_asistente [--mes 2026-10] — del libro de cuentas (asistente_consumo), no de Prometheus: en las
métricas no hay hogares (serían miles de series). Por defecto, el mes en curso (en UTC, como factura el proveedor)."""

from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from asistente.application.informe_de_costes_use_case.dtos.informe_de_costes_input_dto import InformeDeCostesInputDTO
from asistente.infrastructure import container


def _mes(texto: str) -> date:
    try:
        return date.fromisoformat(f"{texto}-01")
    except ValueError as e:
        raise CommandError(f"--mes es AAAA-MM: {texto!r}") from e


class Command(BaseCommand):
    help = "Coste del asistente en un mes, por hogar y modelo."

    def add_arguments(self, parser):
        parser.add_argument("--mes", type=_mes, help="AAAA-MM (por defecto, el mes en curso)")

    def handle(self, *args, **o):
        desde = o["mes"] or timezone.now().date().replace(day=1)
        hasta = (desde.replace(day=28) + timedelta(days=4)).replace(day=1)  # el día 1 del mes siguiente
        filas = container.informe_de_costes().ejecutar(InformeDeCostesInputDTO(desde, hasta))
        self.stdout.write(f"Coste del asistente, {desde:%Y-%m} (USD, con los precios de cada momento)\n")
        self.stdout.write(f"{'hogar':<28} {'modelo':<24} {'apuntes':>8} {'entrada':>10} {'caché':>8} "
                          f"{'salida':>8} {'coste':>10}")  # fmt: skip
        total = Decimal(0)
        for f in filas:
            hogar = f"{f.hogar[:22]} ({f.hogar_id})" if f.hogar_id else f.hogar
            coste = f"{f.coste:.4f}" + ("*" if f.sin_precio else "")
            self.stdout.write(
                f"{hogar:<28} {f.modelo:<24} {f.llamadas:>8} {f.tokens_entrada:>10} {f.tokens_cache:>8} "
                f"{f.tokens_salida:>8} {coste:>10}"
            )
            total += f.coste
        self.stdout.write(f"{'total':<28} {'':<24} {sum(f.llamadas for f in filas):>8} "
                          f"{sum(f.tokens_entrada for f in filas):>10} {sum(f.tokens_cache for f in filas):>8} "
                          f"{sum(f.tokens_salida for f in filas):>8} {total:>10.4f}")  # fmt: skip
        if any(f.sin_precio for f in filas):
            self.stdout.write("* hay apuntes de modelos sin precio en ASISTENTE_PRECIOS: no suman")
```

Con la misma base de datos del §6.4, antes de gastar la cuota:

```bash
uv run python manage.py coste_asistente
```

```text
Coste del asistente, 2026-10 (USD, con los precios de cada momento)
hogar                        modelo                    apuntes    entrada    caché   salida      coste
Casa demo (1)                openai/gpt-oss-120b             3        900        0      180     0.0002
Casa demo (1)                openai/gpt-oss-20b              1        100        0       20     0.0000
total                                                        4       1000        0      200     0.0003
```

Tres "apuntes" con el modelo grande (las tres preguntas, con sus tres llamadas cada una: 300 *tokens* de entrada por pregunta) y uno con el pequeño (el título de la conversación). Por eso la columna se llama así y no "llamadas": es una fila por pregunta y modelo.

> 💡 **El mes del informe es el de UTC**, no el de cada hogar: es el mes en que factura el proveedor. Las cuotas, en cambio, usan el del hogar. Son dos preguntas distintas ("¿cuánto nos ha costado octubre?" frente a "¿le queda a Ana?"), y cada una con su calendario.

> 📦 **Lo que se toma del *commit* `98`** (archivos que el texto usa y no enseña enteros; siguen el molde del módulo 88, un archivo por pieza). Con esto se reconstruye el camino "hogar → plan → cuota → `429`":
>
> | Archivo | Qué hace | Firma |
> |---|---|---|
> | `application/consultar_cuota_use_case/consultar_cuota_use_case.py` (con su DTO de entrada y su interfaz) | Abre el `ContextoPregunta` de quien pide (`rol_minimo = LECTOR`), llama a `calcular_cuota()` (§6.2) y lo convierte en DTO. Lo usan `GET …/cuota/` y la vista de la pregunta (§6.4) | `ejecutar(ConsultarCuotaInputDTO(hogar_id, actor)) -> CuotaOutputDTO` |
> | `application/shared/dtos/cuota_output_dto.py` | Lo que lee la interfaz: `plan`, `tokens_hoy`, `tokens_dia`, `coste_mes`, `coste_mes_maximo`, `agotada`, `agotada_por` (`"persona"`, `"hogar"` o `""`) y `renueva` (cuándo se vuelve a poder; sin agotar, el día siguiente) | `CuotaOutputDTO.desde_estado(EstadoDeCuota)`; si están agotadas las dos, manda la del hogar |
> | `domain/exceptions/cuota_agotada_exception.py` | Una `DominioException` con `codigo = "cuota_agotada"` y `status = 429`; el manejador de errores de la API pone `Retry-After` con sus `segundos` (módulo 92) | `CuotaAgotadaException(mensaje, segundos=…, renueva=…)` |
> | `domain/repositories/i_consumo_query_service.py` e `infrastructure/database/repositories/consumo_query_service_orm.py` | Las sumas del libro de cuentas, con `Sum` y `Coalesce` | `tokens(usuario_id, hogar_id, desde) -> int` (entrada + salida), `coste(hogar_id, desde) -> Decimal`, `por_hogar(desde, hasta) -> tuple[CostePorHogar, ...]` (por hogar y modelo, los que más cuestan primero) |
> | `domain/repositories/i_consumo_repository.py` y `consumo_repository_orm.py` | Apuntar en el libro de cuentas: solo se añade | `anotar(Sequence[Consumo]) -> None` |
> | `domain/read_models/coste_por_hogar.py` | Una fila del informe del §7 | `hogar_id`, `hogar`, `modelo`, `llamadas`, `tokens_entrada`, `tokens_cache`, `tokens_salida`, `coste`, `sin_precio` |
> | `application/informe_de_costes_use_case/` (con su DTO y su interfaz) | Pasa las fechas del mes a UTC y llama a `por_hogar()` | `ejecutar(InformeDeCostesInputDTO(desde, hasta)) -> tuple[CostePorHogar, ...]` |
> | `application/asignar_plan_use_case/` (con su DTO y su interfaz) | `asignar()` dentro de la unidad de trabajo (§6.3) | `ejecutar(AsignarPlanInputDTO(hogar_id, plan)) -> None` |
> | `application/ports/i_tarifas.py` | El *port* de precios y cuotas (§6.3) | `precio(modelo) -> Precio \| None`, `cuota(plan) -> Cuota` |
> | `infrastructure/container.py` | `consultar_cuota()`, `informe_de_costes()`, `asignar_plan()` y `contar_hogares_sin_cuota()` (§8.3); `responder_pregunta()` recibe `planes`, `tarifas`, `consumos` y `consultas_de_consumo` (§5.2), y el agente, `telemetria=TelemetriaOTel()` | — |
> | `infrastructure/api/v1/views/cuota_view.py`, `serializers/cuota_serializer.py` y `urls.py` | `GET hogares/<id>/asistente/cuota/` (rol `LECTOR`): el DTO, serializado | `CuotaView.get` |
> | `models.py` y `migrations/0002_consumo_y_planes.py` | `Consumo` y `PlanDelHogar` en la puerta de entrada de los modelos; la migración crea las dos tablas | — |
> | `tests/fakes/`: `consumo_repositorio_fake.py`, `plan_del_hogar_repositorio_fake.py`, `tarifas_fake.py` | Los *fakes* de los tests del §9.2 (el del libro de cuentas hace de repositorio y de *query service*) | — |
> | `config/urls_e2e.py` | `POST` y `DELETE /e2e/asistente/cuota`: gasta y devuelve la cuota del día de todos (§9.4) | — |
> | `frontend/…/components/cuota/cuota.ts` | El componente del §6.5. `usado()` = `100 × tokens_hoy / tokens_dia` (como mucho 100); `preguntas()` = lo que queda entre `TOKENS_POR_PREGUNTA` (6.000), hacia abajo | `input.required<Cuota>()` |
> | `frontend/…/services/asistente-api.ts`, `consultas.ts`, `pages/chat/chat.ts` y `chat.html` | `cuota(hogarId)` en la API; su clave de TanStack Query, `clavesAsistente.cuota()`, cuelga de `todo()`, que el chat invalida al acabar cada respuesta: la cuota se vuelve a pedir sola. La página la pinta con `<app-cuota>` encima de la entrada | — |

---

## 8. El panel y las alertas

### 8.1 "Gastos · asistente"

Un panel más en el Grafana del módulo 84, provisionado desde `infra/observabilidad/grafana/dashboards/asistente.json`: el coste de las últimas 24 horas, las preguntas por cómo terminaron, el p95 del primer trozo de texto y las cuotas agotadas arriba; debajo, los *tokens* por minuto y el coste por hora por modelo, la duración p95 de la pregunta entera y de cada llamada, la parte de la entrada que sirve la caché del proveedor, las *tools* (y las que fallan) y las llamadas al modelo que fallan, por tipo.

![El panel "Gastos · asistente" de Grafana con datos SINTÉTICOS: coste, preguntas, primer trozo, cuotas agotadas, tokens por minuto, coste por hora, duraciones, caché, tools y errores](img/98-panel.png)

> ⚠️ **Los datos de esta captura son sintéticos.** El agente de verdad (`Agente`, `LLMMedido` y `TelemetriaOTel`, con las *tools* del mundo de *fakes*), con un LLM falso que tarda lo que tardaría uno real, 90 preguntas en cinco minutos, alguna con un `429` del principal y alguna con un argumento mal escrito, empujadas por OTLP a Prometheus 3.5.0 y dibujadas por Grafana 13.2.4 con el panel del *commit*. Las cifras no son de Gastos; los nombres de las series, las consultas y la forma del panel, sí.

### 8.2 Tres alertas

Sobre el coste, no solo sobre los errores. Cada una dice qué mirar en el panel:

```yaml
# infra/observabilidad/grafana/provisioning/alerting/reglas.yaml (extracto)
  # Módulo 98: el asistente. Lo que cuesta y lo que se nota; cada una dice qué mirar en el panel "Gastos · asistente"
  - orgId: 1
    name: gastos-asistente
    folder: Gastos
    interval: 1m
    rules:
      - uid: asistente-coste
        title: El asistente gasta más de lo previsto
        condition: C
        for: 0m # el dinero no espera: una hora cara ya es el aviso
        annotations:
          summary: "{{ $values.A }} USD en la última hora (el presupuesto es 0,50 USD/h)"
          description: "Panel 'Coste por hora, por modelo'. ¿Un hogar con un bucle? manage.py coste_asistente lo dice por hogar"
        labels: { severidad: critica }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 3600, to: 0 }
            datasourceUid: prometheus
            model:
              expr: sum(increase(gastos_asistente_coste_usd_total[1h]))
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.5] } }] }
      - uid: asistente-reserva
        title: El modelo principal falla (contesta la reserva)
        condition: C
        for: 10m
        annotations:
          summary: "El {{ humanizePercentage $values.A.Value }} de las llamadas al modelo fallan con LLMNoDisponibleException desde hace 10 minutos"
          description: "Un 429 (¿la cuota diaria de Groq?) o el proveedor caído. Panel 'Llamadas al modelo que fallan, por tipo'"
        labels: { severidad: aviso }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 600, to: 0 }
            datasourceUid: prometheus
            model:
              expr: (sum(rate(gen_ai_client_inference_duration_seconds_count{error_type="LLMNoDisponibleException"}[10m])) or vector(0)) / sum(rate(gen_ai_client_inference_duration_seconds_count[10m]))
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0.2] } }] }
      - uid: asistente-lento
        title: El asistente tarda en empezar a contestar (p95 del primer trozo > 5 s)
        condition: C
        for: 10m
        annotations:
          summary: "El 95 % de las respuestas tarda más de {{ $values.A }} s en enseñar la primera palabra"
          description: "¿Razonamiento alto? ¿El proveedor va lento? Panel 'Duración p95' y una traza lenta en Tempo"
        labels: { severidad: aviso }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 600, to: 0 }
            datasourceUid: prometheus
            model:
              expr: histogram_quantile(0.95, sum by (le) (rate(gen_ai_client_inference_time_to_first_chunk_seconds_bucket[10m])))
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [5] } }] }
```

| Alerta | Por qué ese umbral |
|---|---|
| Más de 0,50 USD en una hora, sin esperar (`for: 0m`) | El dinero no espera: una hora cara ya es el aviso. Con el plan básico, eso es el mes entero de un hogar |
| Más del 20 % de las llamadas fallan con `LLMNoDisponibleException` durante 10 minutos | La reserva contesta, pero algo pasa: la cuota diaria de Groq agotada, o el proveedor caído |
| El p95 del primer trozo pasa de 5 s durante 10 minutos | Es lo que nota la persona; el total de la respuesta no lo es |

### 8.3 Los hogares sin cuota, como métrica

Las tres alertas son de operación. Falta una de **negocio**: cuántos hogares han gastado ya la cuota del mes (¿un plan que se queda corto?, ¿un uso raro?), sin abrir la base de datos. Y sin el hogar en una etiqueta (§0): no se etiqueta, **se cuenta**. Un número que resume miles de hogares, en un *gauge* observable como el de los tickets atascados del módulo 84: el SDK lo lee cuando exporta.

El recuento, en un *use case*; el detalle (cuáles) sigue en la base de datos. Su DTO de entrada va vacío, porque lo pide la métrica para todos los hogares, no una persona:

```python
# asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py (módulo 98)
from dataclasses import dataclass


@dataclass(frozen=True)
class ContarHogaresSinCuotaInputDTO:
    pass  # para todos los hogares: lo pide la métrica, no una persona
```

```python
# asistente/application/contar_hogares_sin_cuota_use_case/contar_hogares_sin_cuota_use_case.py (módulo 98)
from datetime import datetime

from asistente.application.contar_hogares_sin_cuota_use_case.dtos.contar_hogares_sin_cuota_input_dto import (
    ContarHogaresSinCuotaInputDTO,
)
from asistente.application.contar_hogares_sin_cuota_use_case.i_contar_hogares_sin_cuota_use_case import (
    IContarHogaresSinCuotaUseCase,
)
from asistente.application.ports.i_tarifas import ITarifas
from asistente.domain.enums.plan import Plan
from asistente.domain.repositories.i_consumo_query_service import IConsumoQueryService
from asistente.domain.repositories.i_plan_del_hogar_repository import IPlanDelHogarRepository
from core.application.ports.i_reloj import IReloj


class ContarHogaresSinCuotaUseCase(IContarHogaresSinCuotaUseCase):
    """Un número para Prometheus que resume miles de hogares: el detalle (cuáles) está en la base de datos. Es la
    forma de llevar a las métricas algo que es POR HOGAR sin poner el hogar en una etiqueta.

    El mes es el de UTC (uno para todos): para un aviso basta; la cuota de cada hogar usa el suyo."""

    def __init__(
        self, *, consumos: IConsumoQueryService, planes: IPlanDelHogarRepository, tarifas: ITarifas, reloj: IReloj
    ):
        self.consumos, self.planes, self.tarifas, self.reloj = consumos, planes, tarifas, reloj

    def ejecutar(self, entrada: ContarHogaresSinCuotaInputDTO) -> int:
        ahora = self.reloj.ahora()
        inicio = datetime(ahora.year, ahora.month, 1, tzinfo=ahora.tzinfo)
        minimo = min(self.tarifas.cuota(p).coste_mes_hogar for p in Plan)
        # solo se mira el plan de los que han gastado al menos la cuota más pequeña: los demás no pueden haberla agotado
        return sum(
            1
            for hogar_id, coste in self.consumos.coste_por_hogar(inicio).items()
            if coste >= minimo and coste >= self.tarifas.cuota(self.planes.plan_de(hogar_id)).coste_mes_hogar
        )
```

Su interfaz, `IContarHogaresSinCuotaUseCase`, es ese `ejecutar(entrada) -> int`. El libro de cuentas gana una consulta: lo gastado por cada hogar desde un momento, en una sola agrupación (y no un `coste()` por hogar):

```diff
diff --git a/backend/asistente/domain/repositories/i_consumo_query_service.py b/backend/asistente/domain/repositories/i_consumo_query_service.py
--- a/backend/asistente/domain/repositories/i_consumo_query_service.py
+++ b/backend/asistente/domain/repositories/i_consumo_query_service.py
@@ -18,3 +18,7 @@ class IConsumoQueryService(ABC):
     @abstractmethod
     def por_hogar(self, desde: datetime, hasta: datetime) -> tuple[CostePorHogar, ...]:
         """Por hogar y modelo, los que más cuestan primero."""
+
+    @abstractmethod
+    def coste_por_hogar(self, desde: datetime) -> dict[int, Decimal]:
+        """El coste conocido de cada hogar con gasto desde ese momento."""
diff --git a/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py b/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
--- a/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
+++ b/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
@@ -48,3 +48,11 @@ class ConsumoQueryServiceORM(IConsumoQueryService):
             )
             for f in filas
         )
+
+    def coste_por_hogar(self, desde):
+        filas = (
+            ConsumoModel.objects.filter(momento__gte=desde, hogar__isnull=False)
+            .values("hogar_id")
+            .annotate(c=Coalesce(Sum("coste"), CERO))
+        )
+        return {f["hogar_id"]: f["c"] for f in filas}
```

`hogar__isnull=False`: las filas de un hogar borrado (`SET_NULL`, §5.1) siguen contando en el informe de costes, pero un hogar que no existe no se queda sin cuota. El *fake* del libro de cuentas de los tests (`tests/fakes/consumo_repositorio_fake.py`) gana el mismo método, sumando en un diccionario.

En el *container*, como los demás *use cases* de cuotas:

```python
# backend/asistente/infrastructure/container.py (extracto)
def contar_hogares_sin_cuota() -> IContarHogaresSinCuotaUseCase:
    return ContarHogaresSinCuotaUseCase(
        consumos=ConsumoQueryServiceORM(),
        planes=PlanDelHogarRepositoryORM(),
        tarifas=TarifasDesdeAjustes(),
        reloj=RelojDjango(),
    )
```

Y el *adapter* de entrada, que lee el número cuando el SDK exporta:

```python
# asistente/infrastructure/metrics/metricas_asistente.py — los hogares sin cuota, como métrica (módulo 98)
#
# Como los tickets atascados (módulo 84): un gauge observable que se LEE al exportar. Lo exporta un solo proceso
# (metricas_globales(), módulo 84); en Grafana, max(), por si un despliegue deja dos a la vez.

from django.db import connection
from opentelemetry import metrics
from opentelemetry.metrics import Observation

from asistente.application.contar_hogares_sin_cuota_use_case.dtos.contar_hogares_sin_cuota_input_dto import (
    ContarHogaresSinCuotaInputDTO,
)
from asistente.infrastructure import container
from core.infrastructure.telemetry import telemetria


def _observar(_opciones):
    try:
        yield Observation(container.contar_hogares_sin_cuota().ejecutar(ContarHogaresSinCuotaInputDTO()))
    except Exception:  # sin base de datos no hay dato: un hueco, no un cero falso
        return
    finally:
        if not connection.in_atomic_block:  # el hilo del SDK no pasa por el ciclo de una petición
            connection.close()


def registrar() -> None:
    if not telemetria.metricas_globales():  # un solo proceso las exporta (Beat, en producción; módulo 84)
        return
    metrics.get_meter("gastos.asistente").create_observable_gauge(
        "gastos.asistente.hogares_sin_cuota",
        callbacks=[_observar],
        unit="{hogar}",
        description="Hogares que ya han gastado la cuota del mes de su plan",
    )
```

Tres detalles:

- **Un hueco, no un cero.** Si la consulta falla (la base de datos no está), no se exporta nada: un `0` diría "ningún hogar sin cuota", y sería mentira.
- **La conexión, cerrada a mano.** El SDK llama a `_observar` desde su propio hilo, que no pasa por el ciclo de una *request*: nadie cierra la conexión que abre la consulta si no lo hace él.
- **Registrado en `ready()`.** Es el `registrar()` del *diff* de `apps.py` del §6.3: un *adapter* de entrada que Django no descubre solo.

Su alerta, de severidad `info`: nadie está roto, hay hogares que quieren más. Es la cuarta regla del grupo `gastos-asistente`:

```yaml
# infra/observabilidad/grafana/provisioning/alerting/reglas.yaml (extracto)
      # Módulo 98: una alerta de NEGOCIO (nadie está roto: hay hogares que quieren más)
      - uid: asistente-hogares-sin-cuota
        title: Hay hogares sin cuota del asistente este mes
        condition: C
        for: 1h
        annotations:
          summary: "{{ $values.A }} hogar(es) han gastado ya la cuota del mes de su plan"
          description: "manage.py coste_asistente dice cuáles. ¿Un plan que se queda corto? ¿Un uso raro?"
        labels: { severidad: info }
        noDataState: OK
        execErrState: Error
        data:
          - refId: A
            relativeTimeRange: { from: 300, to: 0 }
            datasourceUid: prometheus
            model:
              expr: max(gastos_asistente_hogares_sin_cuota)
              instant: true
          - refId: C
            datasourceUid: __expr__
            model: { type: threshold, expression: A, conditions: [{ evaluator: { type: gt, params: [0] } }] }
```

Y su test, con el *fixture* `telemetria` del §9.1 y la base de datos: un hogar justo en su cuota, uno en el plus que se pasaría del básico, uno con margen y uno que gastó mucho, pero el mes anterior:

```python
# backend/asistente/tests/infrastructure/metrics/test_metricas_asistente.py
"""Módulo 98: los hogares sin cuota, como métrica. Sin el hogar en una etiqueta: se cuentan."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
import time_machine

from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
from asistente.domain.enums.plan import Plan
from asistente.domain.vo.consumo import Consumo
from asistente.domain.vo.uso import Uso
from asistente.infrastructure.database.repositories.consumo_repository_orm import ConsumoRepositoryORM
from asistente.infrastructure.database.repositories.plan_del_hogar_repository_orm import PlanDelHogarRepositoryORM
from conftest import HogarFactory, UsuarioFactory

pytestmark = pytest.mark.django_db
OCT = datetime(2026, 10, 15, tzinfo=UTC)


def apuntar(hogar, coste: str, momento=OCT):
    consumo = Consumo(UsuarioFactory().pk, hogar.pk, CanalDeConsumo.CHAT, "m", Uso(100, 10), Decimal(coste), momento)
    ConsumoRepositoryORM().anotar([consumo])


def test_los_hogares_sin_cuota_como_metrica(telemetria, settings):
    settings.ASISTENTE_PLANES = {
        "basico": {"tokens_dia_persona": 1000, "coste_mes_hogar": "0.50"},
        "plus": {"tokens_dia_persona": 1000, "coste_mes_hogar": "5"},
    }
    agotado, plus, con_margen, de_septiembre = HogarFactory(), HogarFactory(), HogarFactory(), HogarFactory()
    apuntar(agotado, "0.30")
    apuntar(agotado, "0.20")  # 0,50: justo la cuota del básico
    PlanDelHogarRepositoryORM().asignar(plus.pk, Plan.PLUS)
    apuntar(plus, "1.00")  # se pasaría del básico, pero es plus
    apuntar(con_margen, "0.10")
    apuntar(de_septiembre, "9", momento=datetime(2026, 9, 30, tzinfo=UTC))  # otro mes
    with time_machine.travel(datetime(2026, 10, 29, 10, tzinfo=UTC), tick=False):
        assert telemetria.metrica("gastos.asistente.hogares_sin_cuota") == {(): 1}
```

> 💡 **Cómo llevar algo "por hogar" a una métrica sin el hogar.** No se pone el hogar en una etiqueta: se cuenta (cuántos hogares cumplen X). La cardinalidad es 1, y la pregunta "¿cuáles?" la contesta la base de datos.

---

## 9. Los tests

### 9.1 La telemetría, en memoria

El *fixture* `telemetria` del módulo 84 configura el SDK con exportadores en memoria: los tests leen los *spans* y las métricas que ha generado el código. El agente de verdad, con un `LLMFake` detrás de `LLMMedido`:

```python
# backend/asistente/tests/infrastructure/telemetria/test_telemetria_del_asistente.py (extracto)
def test_una_pregunta_es_un_arbol_de_spans(telemetria):
    a = agente(
        [
            LLMFake.llamar("gasto_por_categoria", mes="2026-09"),
            LLMFake.responder("776,59 €", Uso(1200, 80, razonamiento=30, cache=1024), modelo=M),
        ]
    )
    a.responder((Mensaje.usuario("¿Septiembre?"),), replace(contexto(), conversacion_id=12))

    [pregunta] = telemetria.spans("invoke_agent asistente")
    chats = telemetria.spans(f"chat {M}")
    [tool] = telemetria.spans("execute_tool gasto_por_categoria")
    assert len(chats) == 2
    assert all(s.parent.span_id == pregunta.context.span_id for s in [*chats, tool])  # todo cuelga de la pregunta
    assert pregunta.attributes["gen_ai.conversation.id"] == "12" and pregunta.attributes["gastos.hogar.id"] == 3
    assert (
        pregunta.attributes["gastos.asistente.motivo"] == "fin" and pregunta.attributes["gastos.asistente.vueltas"] == 2
    )
    assert pregunta.attributes["gen_ai.usage.input_tokens"] == 1300  # 100 de la vuelta de la tool + 1200

    ultimo = chats[1]
    assert ultimo.kind == SpanKind.CLIENT
    assert {k: ultimo.attributes[k] for k in ultimo.attributes if k.startswith(("gen_ai.", "server."))} == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "groq",
        "gen_ai.request.model": M,
        "gen_ai.request.stream": False,
        "gen_ai.output.type": "text",
        "server.address": "api.groq.com",
        "gen_ai.response.model": M,
        "gen_ai.response.finish_reasons": ("stop",),
        "gen_ai.usage.input_tokens": 1200,
        "gen_ai.usage.output_tokens": 80,
        "gen_ai.usage.cache_read.input_tokens": 1024,
        "gen_ai.usage.reasoning.output_tokens": 30,
    }
    # (1200 − 1024) × 0,15 + 1024 × 0,075 + 80 × 0,60, por millón
    assert ultimo.attributes["gastos.asistente.coste_usd"] == pytest.approx(0.000151)
    assert (tool.attributes["gen_ai.tool.call.id"], tool.attributes["gen_ai.tool.type"]) == ("fake-0", "function")


def test_nada_del_texto_viaja_en_los_spans(telemetria):
    agente([LLMFake.responder("Un secreto del hogar")]).responder((Mensaje.usuario("mi nómina"),), contexto())
    for s in telemetria.spans():
        assert not any("secreto" in str(v) or "nómina" in str(v) for v in s.attributes.values())


def test_tokens_y_coste_en_las_metricas_por_modelo_sin_hogar(telemetria):
    clave = (("gen_ai.operation.name", "chat"), ("gen_ai.provider.name", "groq"), ("gen_ai.request.model", M),
             ("gen_ai.response.model", M), ("gen_ai.token.modality", "text"), ("server.address", "api.groq.com"))  # fmt: skip
    antes = telemetria.metrica("gen_ai.client.inference.usage.input_tokens").get(clave, 0)
    coste_antes = sum(telemetria.metrica("gastos.asistente.coste_usd").values())
    agente([LLMFake.responder("Hola", Uso(2000, 100), modelo=M)]).responder((Mensaje.usuario("Hola"),), contexto())

    assert telemetria.metrica("gen_ai.client.inference.usage.input_tokens")[clave] == antes + 2000
    assert sum(telemetria.metrica("gastos.asistente.coste_usd").values()) == pytest.approx(coste_antes + 0.00036)
    for nombre in ("gen_ai.client.inference.usage.input_tokens", "gastos.asistente.coste_usd"):
        assert all("gastos.hogar.id" not in dict(k) for k in telemetria.metrica(nombre))  # cardinalidad
```

Y los casos que deciden si una alerta salta o no: un `429` queda en rojo con su tipo; una cancelación, no:

```python
# backend/asistente/tests/infrastructure/telemetria/test_telemetria_del_asistente.py (extracto)
def test_un_error_del_modelo_queda_en_rojo_con_su_tipo(telemetria):
    llm, _ = medido([LLMNoDisponibleException("429 rate_limit_exceeded", 30.0)])
    with pytest.raises(LLMNoDisponibleException):
        Agente(llm=llm, tools=[], telemetria=TelemetriaOTel()).responder((Mensaje.usuario("Hola"),), contexto())
    [chat] = telemetria.spans(f"chat {M}")
    [pregunta] = telemetria.spans("invoke_agent asistente")
    assert chat.status.status_code == StatusCode.ERROR and chat.attributes["error.type"] == "LLMNoDisponibleException"
    assert pregunta.status.status_code == StatusCode.ERROR


def test_cancelar_no_es_un_error(telemetria):
    def se_va(_trozo):
        raise PreguntaCanceladaException()

    llm, _ = medido([LLMFake.responder("Esto no lo lee nadie")])
    with pytest.raises(PreguntaCanceladaException):
        Agente(llm=llm, tools=[], telemetria=TelemetriaOTel()).responder(
            (Mensaje.usuario("Hola"),), contexto(), al_texto=se_va
        )
    [chat] = telemetria.spans(f"chat {M}")
    [pregunta] = telemetria.spans("invoke_agent asistente")
    assert chat.status.status_code == StatusCode.UNSET and chat.attributes["error.type"] == "cancelada"
    assert pregunta.status.status_code == StatusCode.UNSET
    assert pregunta.attributes["gastos.asistente.motivo"] == "cancelada"
```

> 💡 **Los contadores de OpenTelemetry son acumulativos en todo el proceso.** El SDK solo se puede configurar una vez, así que los tests comparten las métricas: cada test mira **cuánto ha subido** (`antes + 2000`), nunca el valor absoluto.

### 9.2 Las cuotas, sin base de datos

El contador que suma aunque quien escucha corte, y el día y el mes del hogar en los bordes: las 22:59 y las 23:00 UTC del 28 de octubre (en Madrid, el 28 y el 29), y el 30 de septiembre a las 21:59 UTC (en Madrid, con el horario de verano, todavía septiembre):

```python
# backend/asistente/tests/application/chat/test_cuotas_y_consumo.py (extracto)
def test_el_turno_se_apunta_aunque_quien_escucha_corte():
    """El de dentro lanza (la persona se ha ido) DESPUÉS de que el contador haya sumado: ese turno se pagó."""

    class Corta(ObservadorMudo):
        def respuesta(self, respuesta):
            raise RuntimeError("cancelada")

    contador = ContadorDeUso(Corta())
    try:
        contador.respuesta(LLMFake.responder("a", Uso(100, 10), modelo="m"))
    except RuntimeError:
        pass
    assert contador.usos["m"] == Uso(100, 10)


def consumo(tokens: int, momento: datetime, coste="0.001", usuario=ANA) -> Consumo:
    return Consumo(usuario, HOGAR, CanalDeConsumo.CHAT, "m", Uso(tokens, 0), Decimal(coste), momento)


def test_el_dia_y_el_mes_son_los_del_hogar():
    """En Madrid, el 29 de octubre de 2026 empieza a las 23:00 UTC del 28 (UTC+1: el domingo 25 cambió la hora)."""
    consumos = ConsumoRepositorioFake()
    consumos.anotar(
        [
            consumo(100, datetime(2026, 10, 28, 22, 59, tzinfo=UTC)),  # el 28 en Madrid: no cuenta hoy, sí en el mes
            consumo(200, datetime(2026, 10, 28, 23, 0, tzinfo=UTC)),  # las 00:00 del 29 en Madrid
            consumo(
                400, datetime(2026, 10, 29, 9, 0, tzinfo=UTC), usuario=8
            ),  # Luis: el mes del hogar, no el día de Ana
            consumo(800, datetime(2026, 9, 30, 21, 59, tzinfo=UTC)),  # el 30 de septiembre en Madrid (UTC+2)
        ]
    )
    e = calcular_cuota(
        contexto(ahora=AHORA), AHORA, planes=PlanDelHogarRepositorioFake(), tarifas=TarifasFake(), consumos=consumos
    )
    assert (e.plan, e.tokens_hoy, e.coste_mes) == (Plan.BASICO, 200, Decimal("0.003"))
    assert e.manana == datetime(2026, 10, 29, 23, 0, tzinfo=UTC)
    assert e.mes_siguiente == datetime(2026, 10, 31, 23, 0, tzinfo=UTC)
```

### 9.3 La API

El `429` con `Retry-After` antes del *stream*, y una pregunta que deja su fila en el libro de cuentas:

```python
# backend/asistente/tests/infrastructure/api/v1/test_api_cuotas.py (extracto)
def test_sin_cuota_un_429_con_retry_after_antes_del_stream(casa, cliente, planes, llm):
    ana, hogar = casa
    c = cliente(ana)
    cid = c.post(url(hogar), {}, format="json").json()["conversacion"]["id"]
    gastar(ana, hogar, 1000)

    r = c.post(url(hogar, "conversaciones", cid, "preguntar"), {"texto": "¿Una más?"}, format="json")
    assert r.status_code == 429
    assert (r.json()["type"], r.json()["title"]) == (
        "cuota_agotada",
        "Has llegado al límite de preguntas de hoy. Mañana vuelves a tenerlo.",
    )
    assert 0 < int(r["Retry-After"]) <= 24 * 3600
    assert llm.peticiones == []


def test_una_pregunta_apunta_lo_gastado(casa, cliente, planes, llm):
    ana, hogar = casa
    c = cliente(ana)
    cid = c.post(url(hogar), {}, format="json").json()["conversacion"]["id"]
    llm.guion += [LLMFake.responder("Hola."), estructurada("Hola.")]
    eventos(c.post(url(hogar, "conversaciones", cid, "preguntar"), {"texto": "Hola"}, format="json"))
    assert sorted(ConsumoModel.objects.values_list("canal", "tokens_entrada", "tokens_salida")) == [
        ("chat", 200, 40),
        ("titulo", 100, 20),
    ]
    assert cliente(ana).get(url(hogar, "cuota")).json()["tokens_hoy"] == 360
```

### 9.4 E2E

Gastar la cuota de verdad serían decenas de preguntas: el *backend* de los E2E tiene un *endpoint* que apunta una fila con los *tokens* del día (`POST /e2e/asistente/cuota`) y otro que la borra. El test comprueba el aviso y que la pregunta no sale:

```typescript
// frontend/e2e/asistente.spec.ts (extracto)
test('sin cuota: el aviso, y la pregunta no sale (un 429 antes del stream)', async ({
  page,
  request,
}) => {
  await abrirAsistente(page);
  await request.post('http://localhost:8000/e2e/asistente/cuota');
  try {
    await page.reload();
    await expect(
      page.getByRole('status').filter({ hasText: 'límite de preguntas de hoy' }),
    ).toBeVisible();
    await preguntar(page, '¿Cuánto llevamos gastado este mes?');
    await expect(page.getByRole('alert')).toContainText(
      'Has llegado al límite de preguntas de hoy. Mañana vuelves a tenerlo.',
    );
  } finally {
    await request.delete('http://localhost:8000/e2e/asistente/cuota');
  }
});
```

---

## 10. Las fronteras

Tres carpetas nuevas en la infraestructura del asistente: `telemetria` y `tarifas`, en la capa de los *adapters* de salida, y `metrics` (el *gauge* del §8.3), en la de los de entrada, que ya existía para las demás apps. Las tres, protegidas como las demás. Y la regla de siempre, que el contrato de capas comprueba: `application` (el agente, el contador, las cuotas) no importa OpenTelemetry; habla con un *port*.

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -129,5 +129,5 @@ layers = [
     "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.externos) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
-    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
     "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
@@ -444,6 +444,8 @@ protected_modules = [
     "asistente.infrastructure.database.models",
     "asistente.infrastructure.database.repositories.carpeta_command_repository_orm",
+    "asistente.infrastructure.database.repositories.consumo_repository_orm",
     "asistente.infrastructure.database.repositories.conversacion_command_repository_orm",
     "asistente.infrastructure.database.repositories.grafico_fijado_command_repository_orm",
+    "asistente.infrastructure.database.repositories.plan_del_hogar_repository_orm",
     "asistente.infrastructure.database.repositories.propuesta_command_repository_orm",
     "asistente.infrastructure.externos",
@@ -452,4 +454,7 @@ protected_modules = [
     "asistente.infrastructure.llm",
+    "asistente.infrastructure.metrics",
     "asistente.infrastructure.storage",
+    "asistente.infrastructure.tarifas",
+    "asistente.infrastructure.telemetria",
     "asistente.infrastructure.tickets",
 ]
```

```text
Contracts: 30 kept, 0 broken.
```

---

## 11. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| Nombres de las convenciones que cambian | Todos en `instrumentos.py` y en dos *adapters* | Revisar al actualizar el SDK; el panel, con ellos |
| Datos del hogar en la telemetría | Sin `gen_ai.input/output.messages`; un test que lo comprueba | Lo que se guarda y cuánto tiempo, en todo el sistema (módulo 107) |
| Cardinalidad | Sin hogar ni persona en las métricas; un test que lo comprueba | Vigilar las etiquetas nuevas en cada revisión de código |
| El coste estimado se aparta de la factura | Precios por modelo, con caché; el coste guardado en cada fila | Conciliar con la factura del proveedor una vez al mes |
| Un modelo sin precio en la tabla | Un *system check* que no deja arrancar (§6.3); un *warning* si se pide a mano | — |
| Un gasto que se escapa entre la comprobación y la pregunta | La cuota se mira en la vista y otra vez en el *use case* | Dos preguntas a la vez de la misma persona pueden pasar las dos (por diseño: una pregunta empezada termina) |
| Una pregunta muy cara dentro de la cuota | `Limites.max_tokens_por_pregunta` (94) | Que la ventana de contexto no crezca sin control (99) |
| Las cuotas, en los ajustes | Un *port* (`ITarifas`) | Un modelo de planes en la base de datos, con pagos, cuando haya negocio |
| Alertas que nadie mira | Cuatro (tres de operación y una de negocio), con lo que hay que mirar en cada una | Que lleguen a alguien: el canal de alertas del módulo 84 |
| ¿Qué versión del *prompt* es mejor? | La versión en los *spans* y en las preguntas | Vueltas y *tokens* por versión (ejercicio 3); con calidad, las *evals* (103) |

Dos decisiones para defender en una revisión:

- **¿Por qué un libro de cuentas en PostgreSQL si ya hay métricas?** Porque contestan preguntas distintas. Las métricas son aproximadas a propósito (se exportan cada minuto, agregadas y sin hogares) y caducan; una cuota necesita un número exacto por persona y por hogar, ahora, y un informe de costes necesita poder sumar un mes entero agrupado por hogar. Eso es una tabla.
- **¿Por qué no usar un producto de observabilidad de LLMs (Langfuse, LangSmith, Helicone)?** Se puede, y con las convenciones GenAI muchos leen estas mismas trazas sin cambiar el código: basta con mandarles el OTLP. Lo que no se delega son las cuotas y el libro de cuentas, que son lógica del negocio y viven con los datos del hogar.

---

## 12. Lo que se comprobó

Todo con el código de los *commits* `98` y `98 ejercicios`, el 30 y el 31 de octubre de 2026:

- `uv run pytest`: los tests de *backend* en verde (1 se salta sin Kafka), con los del §9 y los de los hogares sin cuota (§8.3). `npx ng test`: **76** de *frontend*. Playwright: **27** pruebas de punta a punta.
- El *system check* de precios: `manage.py check` con `ASISTENTE_MODELOS_RESERVA=modelo-nuevo` sale con `asistente.E001` (§6.3); sin el `import` de `ready()`, no sale.
- Los nombres de las series con un Prometheus 3.5.0 de verdad, recibiendo por OTLP las métricas del agente: `gen_ai_client_inference_usage_input_tokens_total`, `gen_ai_client_inference_duration_seconds_bucket`, `gastos_asistente_coste_usd_total`, con las etiquetas `gen_ai_response_model`, `error_type`… Las consultas del panel y de las alertas, contra esas series.
- El panel, provisionado en Grafana 13.2.4 desde el JSON del *commit* y con la carga sintética del §8.1.
- La traza del §3.3, la cuota y el `429` del §6.4 y el informe del §7, salidas reales del código (con el LLM falso de los E2E: sin gastar *tokens*).
- El laboratorio del §0: 2 series por modelo, 5.800 por hogar y modelo, 53.928 para un histograma por hogar.
- `uv run lint-imports`: 30 contratos, ninguno roto. `makemigrations --check`: sin cambios (`0002_consumo_y_planes`). El *schema* OpenAPI, con `GET …/asistente/cuota/`.

---

## ✅ Resultado del módulo

Cada pregunta del asistente es una traza con las convenciones GenAI de OpenTelemetry: la pregunta, cada llamada al modelo (medida dentro de la reserva, con el modelo que contestó de verdad, sus *tokens*, el primer trozo y el coste) y cada *tool*, sin el texto de nada. Las métricas `gen_ai.*`, por modelo y nunca por hogar, alimentan un panel de Grafana y tres alertas (coste, reserva, primer trozo), y los hogares que ya han gastado su cuota del mes llegan a una métrica sin el hogar en una etiqueta, con su aviso de negocio. Lo gastado se apunta en un libro de cuentas por pregunta, persona, hogar y modelo, también si la pregunta se cancela, y de ahí salen el coste por hogar y las cuotas de cada plan: *tokens* al día por persona y dólares al mes por hogar, en el calendario del hogar, con un `429` y `Retry-After` antes de abrir el *stream* y un aviso en la interfaz.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| El hogar (o el usuario) como etiqueta de una métrica | Prometheus con decenas de miles de series, consultas lentas | En el *span* y en una tabla; en la métrica, solo etiquetas con pocos valores |
| El *prompt* y la respuesta en el *span* | Datos del hogar guardados semanas en el sistema de trazas | Los atributos de mensajes, apagados; un test que lo comprueba |
| Medir por fuera de la reserva | Una llamada "lenta" del principal que en realidad fue un `429` y la reserva | El *decorator* de medida, dentro: un *span* por modelo |
| Solo la duración total con *streaming* | Un p95 que no se parece a lo que nota la persona | El primer trozo, medido aparte (`time_to_first_chunk`) |
| Una cancelación como error | Alertas de errores cada vez que alguien pulsa "Detener" | `error.type = cancelada`, sin estado de error |
| Sumar el uso con el resultado final | Lo cancelado no cuenta para la cuota ni para el coste | Sumar turno a turno y apuntar en un `finally` |
| Recalcular el coste con los precios de hoy | Informes de meses pasados que cambian | El coste, guardado en cada fila |
| El día de la cuota en UTC | "Vuelve mañana" a la una de la madrugada | La medianoche en la zona del hogar |
| La medianoche de mañana como hoy + 24 h | Un día de 23 o 25 horas en el cambio de hora | Construir la fecha en la zona y ponerle las 00:00 |
| Comprobar la cuota dentro del *stream* | Un `200` que termina en error, sin `Retry-After` | Antes de la `StreamingHttpResponse`, y otra vez en el *use case* |
| Cortar una pregunta a mitad porque se pasa | Se paga y no se recibe nada | Se comprueba al empezar; el límite por pregunta acota cuánto se pasa |
| Comparar el valor absoluto de un contador en un test | Tests que dependen del orden | Comparar cuánto sube |
| Un panel `stat` con los umbrales por defecto | Un número normal pintado en rojo al pasar de 80 | Un color fijo: un recuento no es bueno ni malo |

## 🏋️ Ejercicios

Las soluciones de los ejercicios 1 y 3 están en el *commit* `98 ejercicios`; la del 2 es la de este texto.

### 1. El coste por canal

**Enunciado.** El informe junta lo que la persona ve (las respuestas del chat) y lo que no (los títulos). Añade `coste_asistente --por-canal` para separarlos.

**Solución.** Una agrupación más en la consulta, si se pide:

```diff
diff --git a/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py b/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
--- a/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
+++ b/backend/asistente/infrastructure/database/repositories/consumo_query_service_orm.py
@@ -21,8 +21,9 @@ class ConsumoQueryServiceORM(IConsumoQueryService):
         return filas.aggregate(c=Coalesce(Sum("coste"), CERO))["c"]
 
-    def por_hogar(self, desde, hasta):
+    def por_hogar(self, desde, hasta, por_canal=False):
+        campos = ["hogar_id", "hogar__nombre", "modelo", *(["canal"] if por_canal else [])]
         filas = (
             ConsumoModel.objects.filter(momento__gte=desde, momento__lt=hasta)
-            .values("hogar_id", "hogar__nombre", "modelo")
+            .values(*campos)
             .annotate(
                 llamadas=Count("id"),
@@ -33,5 +34,5 @@ class ConsumoQueryServiceORM(IConsumoQueryService):
                 sin_precio=Count("id", filter=Q(coste__isnull=True)),
             )
-            .order_by("-coste_total", "hogar_id", "modelo")
+            .order_by("-coste_total", "hogar_id", *campos[2:])
         )
         return tuple(
@@ -46,5 +47,6 @@ class ConsumoQueryServiceORM(IConsumoQueryService):
                 coste=f["coste_total"],
                 sin_precio=f["sin_precio"],
+                canal=f.get("canal", ""),
             )
             for f in filas
         )
```

```diff
diff --git a/backend/asistente/management/commands/coste_asistente.py b/backend/asistente/management/commands/coste_asistente.py
--- a/backend/asistente/management/commands/coste_asistente.py
+++ b/backend/asistente/management/commands/coste_asistente.py
@@ -25,11 +25,13 @@ class Command(BaseCommand):
     def add_arguments(self, parser):
         parser.add_argument("--mes", type=_mes, help="AAAA-MM (por defecto, el mes en curso)")
+        parser.add_argument("--por-canal", action="store_true", help="Separar chat y títulos (ejercicio 1)")
 
     def handle(self, *args, **o):
         desde = o["mes"] or timezone.now().date().replace(day=1)
         hasta = (desde.replace(day=28) + timedelta(days=4)).replace(day=1)  # el día 1 del mes siguiente
-        filas = container.informe_de_costes().ejecutar(InformeDeCostesInputDTO(desde, hasta))
+        filas = container.informe_de_costes().ejecutar(InformeDeCostesInputDTO(desde, hasta, o["por_canal"]))
+        ancho = 34 if o["por_canal"] else 24  # con el canal, "openai/gpt-oss-120b (titulo)" no cabe en 24
         self.stdout.write(f"Coste del asistente, {desde:%Y-%m} (USD, con los precios de cada momento)\n")
-        self.stdout.write(f"{'hogar':<28} {'modelo':<24} {'apuntes':>8} {'entrada':>10} {'caché':>8} "
+        self.stdout.write(f"{'hogar':<28} {'modelo':<{ancho}} {'apuntes':>8} {'entrada':>10} {'caché':>8} "
                           f"{'salida':>8} {'coste':>10}")  # fmt: skip
         total = Decimal(0)
@@ -37,10 +39,11 @@ class Command(BaseCommand):
             hogar = f"{f.hogar[:22]} ({f.hogar_id})" if f.hogar_id else f.hogar
             coste = f"{f.coste:.4f}" + ("*" if f.sin_precio else "")
+            modelo = f"{f.modelo} ({f.canal})" if f.canal else f.modelo
             self.stdout.write(
-                f"{hogar:<28} {f.modelo:<24} {f.llamadas:>8} {f.tokens_entrada:>10} {f.tokens_cache:>8} "
+                f"{hogar:<28} {modelo:<{ancho}} {f.llamadas:>8} {f.tokens_entrada:>10} {f.tokens_cache:>8} "
                 f"{f.tokens_salida:>8} {coste:>10}"
             )
             total += f.coste
-        self.stdout.write(f"{'total':<28} {'':<24} {sum(f.llamadas for f in filas):>8} "
+        self.stdout.write(f"{'total':<28} {'':<{ancho}} {sum(f.llamadas for f in filas):>8} "
                           f"{sum(f.tokens_entrada for f in filas):>10} {sum(f.tokens_cache for f in filas):>8} "
                           f"{sum(f.tokens_salida for f in filas):>8} {total:>10.4f}")  # fmt: skip
```

Con la base de datos del §7:

```text
Coste del asistente, 2026-10 (USD, con los precios de cada momento)
hogar                        modelo                              apuntes    entrada    caché   salida      coste
Casa demo (1)                openai/gpt-oss-120b (chat)                3        900        0      180     0.0002
Casa demo (1)                openai/gpt-oss-20b (titulo)               1        100        0       20     0.0000
total                                                                  4       1000        0      200     0.0003
```

Con el LLM falso de los E2E las cifras son de juguete (100 *tokens* de entrada por llamada); con tráfico de verdad, el canal dice cuánto cuesta lo que la persona no ve, y si el modelo pequeño compensa.

### 2. Los hogares cerca de la cuota

**Enunciado.** La alerta del §8.3 avisa cuando un hogar ya se ha quedado sin asistente: tarde para hacer nada. Añade el aviso de antes, otra métrica con los hogares que ya han gastado el **80 %** de la cuota del mes de su plan, sin escribir otro recuento.

**Solución.** El recuento del §8.3 compara lo gastado con la cuota; basta con compararlo con una fracción de ella. Un campo en el DTO, con el valor de siempre por defecto (la métrica del §8.3 no cambia):

```diff
diff --git a/backend/asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py b/backend/asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py
--- a/backend/asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py
+++ b/backend/asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py
@@ -1,7 +1,9 @@
 # asistente/application/contar_hogares_sin_cuota_use_case/dtos/contar_hogares_sin_cuota_input_dto.py (módulo 98)
 from dataclasses import dataclass
+from decimal import Decimal
 
 
 @dataclass(frozen=True)
 class ContarHogaresSinCuotaInputDTO:
-    pass  # para todos los hogares: lo pide la métrica, no una persona
+    # Para todos los hogares: lo pide la métrica, no una persona. Con 0.8, los que ya han gastado el 80 % (ejercicio 2)
+    fraccion: Decimal = Decimal(1)
diff --git a/backend/asistente/application/contar_hogares_sin_cuota_use_case/contar_hogares_sin_cuota_use_case.py b/backend/asistente/application/contar_hogares_sin_cuota_use_case/contar_hogares_sin_cuota_use_case.py
--- a/backend/asistente/application/contar_hogares_sin_cuota_use_case/contar_hogares_sin_cuota_use_case.py
+++ b/backend/asistente/application/contar_hogares_sin_cuota_use_case/contar_hogares_sin_cuota_use_case.py
@@ -29,9 +29,10 @@ class ContarHogaresSinCuotaUseCase(IContarHogaresSinCuotaUseCase):
         ahora = self.reloj.ahora()
         inicio = datetime(ahora.year, ahora.month, 1, tzinfo=ahora.tzinfo)
-        minimo = min(self.tarifas.cuota(p).coste_mes_hogar for p in Plan)
+        f = entrada.fraccion
+        minimo = f * min(self.tarifas.cuota(p).coste_mes_hogar for p in Plan)
         # solo se mira el plan de los que han gastado al menos la cuota más pequeña: los demás no pueden haberla agotado
         return sum(
             1
             for hogar_id, coste in self.consumos.coste_por_hogar(inicio).items()
-            if coste >= minimo and coste >= self.tarifas.cuota(self.planes.plan_de(hogar_id)).coste_mes_hogar
+            if coste >= minimo and coste >= f * self.tarifas.cuota(self.planes.plan_de(hogar_id)).coste_mes_hogar
         )
```

`Decimal` y no `float`: los costes y las cuotas son `Decimal`, y multiplicar un `Decimal` por un `float` es un `TypeError`. Y el filtro de `minimo` sigue valiendo con la fracción: quien no ha gastado el 80 % de la cuota más pequeña no puede haber gastado el 80 % de la suya.

Otro *gauge* en el mismo *adapter*, con su nombre (no una etiqueta `umbral` en el de antes: la alerta del §8.3 hace `max()` de esa métrica, y con dos series, una del 100 % y otra del 80 %, el máximo sería siempre el del 80 %):

```diff
diff --git a/backend/asistente/infrastructure/metrics/metricas_asistente.py b/backend/asistente/infrastructure/metrics/metricas_asistente.py
--- a/backend/asistente/infrastructure/metrics/metricas_asistente.py
+++ b/backend/asistente/infrastructure/metrics/metricas_asistente.py
@@ -4,4 +4,6 @@
 # (metricas_globales(), módulo 84); en Grafana, max(), por si un despliegue deja dos a la vez.
 
+from decimal import Decimal
+
 from django.db import connection
 from opentelemetry import metrics
@@ -25,4 +27,15 @@ def _observar(_opciones):
 
 
+def _cerca(_opciones):
+    """Ejercicio 2: los que ya han gastado el 80 % de la cuota del mes. Un aviso antes de que nadie se quede sin."""
+    try:
+        yield Observation(container.contar_hogares_sin_cuota().ejecutar(ContarHogaresSinCuotaInputDTO(Decimal("0.8"))))
+    except Exception:
+        return
+    finally:
+        if not connection.in_atomic_block:
+            connection.close()
+
+
 def registrar() -> None:
     if not telemetria.metricas_globales():  # un solo proceso las exporta (Beat, en producción; módulo 84)
@@ -34,2 +47,8 @@ def registrar() -> None:
         description="Hogares que ya han gastado la cuota del mes de su plan",
     )
+    metrics.get_meter("gastos.asistente").create_observable_gauge(
+        "gastos.asistente.hogares_cerca_de_cuota",
+        callbacks=[_cerca],
+        unit="{hogar}",
+        description="Hogares que ya han gastado el 80 % de la cuota del mes de su plan (98, ejercicio 2)",
+    )
```

En Prometheus, `gastos_asistente_hogares_cerca_de_cuota`; en un panel, `max(gastos_asistente_hogares_cerca_de_cuota)` junto a la de los que ya no tienen. Si la primera crece mes a mes y la segunda no, el plan se queda justo; si crecen las dos, se queda corto.

### 3. Las versiones del *prompt*, comparadas

**Enunciado.** La versión del *prompt* está en los *spans* desde el §3. Para comparar dos versiones en un panel hacen falta métricas: vueltas y *tokens* por pregunta, por versión.

**Solución.** Dos histogramas con la versión como etiqueta (pocos valores: las publicadas):

```diff
diff --git a/backend/asistente/infrastructure/telemetria/instrumentos.py b/backend/asistente/infrastructure/telemetria/instrumentos.py
--- a/backend/asistente/infrastructure/telemetria/instrumentos.py
+++ b/backend/asistente/infrastructure/telemetria/instrumentos.py
@@ -13,5 +13,6 @@ las unidades entre llaves desaparecen):
     gen_ai_execute_tool_duration_seconds_*                 gen_ai_client_inference_usage_reasoning_output_tokens_total
     gastos_asistente_coste_usd_total                       gastos_asistente_preguntas_total
-    gastos_asistente_cuota_agotada_total
+    gastos_asistente_cuota_agotada_total                   gastos_asistente_vueltas_bucket (ejercicio 3)
+    gastos_asistente_tokens_por_pregunta_bucket (ejercicio 3)
 """
 
@@ -76,2 +77,17 @@ cuota_agotada = _medidor.create_counter(
     description="Preguntas rechazadas por la cuota, por cuál (persona u hogar)",
 )
+
+# Ejercicio 3: comparar versiones del prompt con datos. Por pregunta y con la versión como etiqueta (pocos valores: las
+# publicadas). Un cambio de prompt que ahorra una vuelta se ve aquí en un día, sin esperar a las evals del módulo 103
+vueltas = _medidor.create_histogram(
+    "gastos.asistente.vueltas",
+    unit="{vuelta}",
+    description="Llamadas al modelo por pregunta, por versión del prompt",
+    explicit_bucket_boundaries_advisory=[1, 2, 3, 4, 5, 6, 7],
+)
+tokens_por_pregunta = _medidor.create_histogram(
+    "gastos.asistente.tokens_por_pregunta",
+    unit="{token}",
+    description="Tokens (entrada + salida) de una pregunta entera, por versión del prompt",
+    explicit_bucket_boundaries_advisory=[1000, 2000, 4000, 6000, 8000, 12000, 16000, 24000, 32000],
+)
diff --git a/backend/asistente/infrastructure/telemetria/telemetria_otel.py b/backend/asistente/infrastructure/telemetria/telemetria_otel.py
--- a/backend/asistente/infrastructure/telemetria/telemetria_otel.py
+++ b/backend/asistente/infrastructure/telemetria/telemetria_otel.py
@@ -61,4 +61,7 @@ class TelemetriaOTel(ITelemetriaDelAgente):
                     }
                 )
+                version = {"gen_ai.prompt.version": VERSION}  # ejercicio 3
+                instrumentos.vueltas.record(r.iteraciones, version)
+                instrumentos.tokens_por_pregunta.record(r.uso.total, version)
 
             try:
```

Un cambio de *prompt* que ahorra una vuelta se ve en un día, sin esperar a las *evals* del módulo 103. Pero no dice si las respuestas son **mejores**: para eso, las *evals*.

Los tests de los tres:

```python
# backend/asistente/tests/infrastructure/test_medir_ejercicios.py
"""Módulo 98, ejercicios: el coste por canal, los hogares cerca de la cuota y las versiones del prompt."""

from datetime import UTC, datetime
from decimal import Decimal
from io import StringIO

import pytest
import time_machine
from django.core.management import call_command

from asistente.application.agent.agente import Agente
from asistente.application.agent.instrucciones import VERSION
from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
from asistente.domain.enums.plan import Plan
from asistente.domain.vo.consumo import Consumo
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.uso import Uso
from asistente.infrastructure.database.repositories.consumo_repository_orm import ConsumoRepositoryORM
from asistente.infrastructure.database.repositories.plan_del_hogar_repository_orm import PlanDelHogarRepositoryORM
from asistente.infrastructure.telemetria.telemetria_otel import TelemetriaOTel
from asistente.tests.fakes.llm_fake import LLMFake
from asistente.tests.fakes.mundo import Mundo, contexto
from conftest import HogarFactory, UsuarioFactory

pytestmark = pytest.mark.django_db
OCT = datetime(2026, 10, 15, tzinfo=UTC)


def apuntar(hogar, coste: str, canal=CanalDeConsumo.CHAT, momento=OCT):
    usuario = UsuarioFactory()
    ConsumoRepositoryORM().anotar([Consumo(usuario.pk, hogar.pk, canal, "m", Uso(100, 10), Decimal(coste), momento)])


def test_ejercicio_1_el_coste_por_canal():
    casa = HogarFactory(nombre="Casa")
    apuntar(casa, "0.002")
    apuntar(casa, "0.0001", CanalDeConsumo.TITULO)
    salida = StringIO()
    call_command("coste_asistente", "--mes", "2026-10", "--por-canal", stdout=salida)
    filas = [linea.split() for linea in salida.getvalue().splitlines()[2:4]]
    assert [(f[2], f[3], f[-1]) for f in filas] == [("m", "(chat)", "0.0020"), ("m", "(titulo)", "0.0001")]


def test_ejercicio_2_los_hogares_cerca_de_la_cuota(telemetria, settings):
    settings.ASISTENTE_PLANES = {
        "basico": {"tokens_dia_persona": 1000, "coste_mes_hogar": "0.50"},
        "plus": {"tokens_dia_persona": 1000, "coste_mes_hogar": "5"},
    }
    agotado, cerca, plus, con_margen = HogarFactory(), HogarFactory(), HogarFactory(), HogarFactory()
    apuntar(agotado, "0.50")  # el 100 % del básico: también cuenta como cerca
    apuntar(cerca, "0.40")  # el 80 % del básico
    PlanDelHogarRepositoryORM().asignar(plus.pk, Plan.PLUS)
    apuntar(plus, "3.99")  # menos del 80 % del plus (4,00)
    apuntar(con_margen, "0.39")
    with time_machine.travel(datetime(2026, 10, 29, 10, tzinfo=UTC), tick=False):
        assert telemetria.metrica("gastos.asistente.hogares_cerca_de_cuota") == {(): 2}
        assert telemetria.metrica("gastos.asistente.hogares_sin_cuota") == {(): 1}


def test_ejercicio_3_vueltas_y_tokens_por_version_del_prompt(telemetria):
    clave = (("gen_ai.prompt.version", VERSION),)
    antes = telemetria.metrica("gastos.asistente.vueltas").get(clave, (0, 0))
    agente = Agente(
        llm=LLMFake([LLMFake.llamar("listar_categorias"), LLMFake.responder("Hay cuatro.", Uso(900, 50))]),
        tools=Mundo().tools(),
        telemetria=TelemetriaOTel(),
    )
    agente.responder((Mensaje.usuario("¿Qué categorías hay?"),), contexto())
    veces, suma = telemetria.metrica("gastos.asistente.vueltas")[clave]
    assert (veces - antes[0], suma - antes[1]) == (1, 2)  # una pregunta, dos vueltas
    veces, suma = telemetria.metrica("gastos.asistente.tokens_por_pregunta")[clave]
    assert suma >= 1060  # 110 de la vuelta de la tool + 950 de la respuesta (más las de los tests anteriores)
```

## 🎤 Preguntas de entrevista

<details>
<summary>"How do you track and control LLM costs?" (¿Cómo controlas el coste de un LLM?)</summary>

**In English:** Measure every call at the provider boundary with input, output, cached and reasoning tokens and the model that actually answered, and price it with a per-model table, storing the cost at the time of the call. Aggregate by model in metrics for dashboards and an hourly cost alert; keep a ledger table per request, user, customer and model for exact per-customer reports and quotas. Count usage turn by turn so cancelled requests are billed too. Enforce quotas before starting the work (a 429 with Retry-After), in two units: tokens per user per day for fairness and pacing, money per customer per month for the budget. And reduce cost with caching, smaller models for easy tasks and fewer turns.

**En castellano:** `LLMMedido`, el libro de cuentas, `ContadorDeUso`, las cuotas y el panel.
</details>

<details>
<summary>"What are the OpenTelemetry GenAI semantic conventions?" (¿Qué son las convenciones GenAI de OpenTelemetry?)</summary>

**In English:** The standard names for telemetry of generative AI: spans like `chat {model}`, `execute_tool {tool}` and `invoke_agent {agent}`, attributes like `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens` and `gen_ai.response.finish_reasons`, and metrics like `gen_ai.client.inference.duration` and the token usage counters. Following them means any backend that understands them can display and analyze your traces without custom mapping. They're still in Development status, so I keep all the names in one module, and I leave the opt-in message content attributes off for privacy.

**En castellano:** el §1 y `instrumentos.py`.
</details>

<details>
<summary>"What is metric cardinality and why does it matter?" (¿Qué es la cardinalidad de una métrica?)</summary>

**In English:** The number of distinct label combinations, each one a separate time series with its own memory and storage. Labels must have a small, bounded set of values: model, endpoint, status. A user or customer ID makes the series grow with your user base and can take down the metrics backend; a histogram multiplies that by its buckets. Per-entity data goes into traces, which are looked up individually, or into a database; if you need it in metrics, count entities instead of labelling by them.

**En castellano:** el laboratorio del §0 y los hogares sin cuota del §8.3.
</details>

<details>
<summary>"How do you implement per-user rate limits for an AI feature?" (¿Cómo limitas el uso por usuario?)</summary>

**In English:** Two layers. A request rate limit against bursts (a throttle per user per minute). And a usage quota against sustained spend, based on a ledger of real token usage and cost, checked before starting each request in the user's own calendar, returning 429 with Retry-After so the client can tell the user when they can try again. A request already started finishes even if it crosses the limit, and a per-request token cap bounds how far it can go.

**En castellano:** el *throttle* del 97 y las cuotas del §6.
</details>

<details>
<summary>"Which latency metric matters for a streaming chat?" (¿Qué latencia importa en un chat con streaming?)</summary>

**In English:** Time to first token, or first chunk: that's how long the user stares at an empty answer. Total duration matters for capacity, but with streaming the user is already reading. I alert on the p95 of time to first chunk, and in traces I look at what happened before it: tool calls, a slow external service, a fallback after a 429, or a lot of reasoning.

**En castellano:** `gen_ai.client.inference.time_to_first_chunk` y la alerta "el asistente tarda en empezar a contestar".
</details>
