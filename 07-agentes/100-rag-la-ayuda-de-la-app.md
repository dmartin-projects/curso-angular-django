# 100 · RAG: la ayuda de la app

> **Objetivo:** que el asistente conteste "¿cómo se hace…?" sobre la propia app con lo que dice **su ayuda**, y no con lo que el modelo cree que hace una app de gastos. La ayuda son archivos Markdown **versionados** en el repositorio, troceados por secciones e **indexados en PostgreSQL** de dos formas: por **significado** (*embeddings* de un modelo local detrás de un *port*, `IEmbeddings`, y pgvector con un índice HNSW, *Hierarchical Navigable Small World*) y por **palabras** (la búsqueda de texto de PostgreSQL en castellano, con su índice GIN). La búsqueda es **híbrida**: la pregunta se **reescribe** con el modelo pequeño, se busca de las dos formas, las listas se **fusionan** con RRF (*Reciprocal Rank Fusion*) y los candidatos se **reordenan** (*reranking*) con el modelo pequeño. Si el modelo de *embeddings* no está, se busca solo por texto (*fallback*). El índice es **incremental** y **reconstruible**, y cada paso se **mide** con un conjunto de preguntas escritas con otras palabras: si un paso no mejora los números, no se queda.
>
> **Parte 7 · Agentes de IA.** Sobre el módulo 99. El código de referencia está en los *commits* `100` y `100 ejercicios` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunos archivos tienen arreglos que en el repo están en *commits* posteriores; el texto ya los incluye, así que para comparar tu proyecto, lo que vale es el texto.
>
> **Módulos que se aplican:** 11 y 73 (PostgreSQL y la búsqueda sin tildes), 64 y 86 (la imagen de Docker y el despliegue), 82 (E2E), 87 (*ports* y *adapters*), 93 (*structured output*), 95 (las *tools*), 96 (los *prompts* versionados) y 98 (el libro de cuentas y las cuotas: lo que gasta la búsqueda, en su propio canal, §6).
>
> **Documentación oficial:** [pgvector](https://github.com/pgvector/pgvector) · [pgvector-python (Django)](https://github.com/pgvector/pgvector-python#django) · [PostgreSQL: *full text search*](https://www.postgresql.org/docs/17/textsearch.html) · [Django: `django.contrib.postgres.search`](https://docs.djangoproject.com/en/6.1/ref/contrib/postgres/search/) · [fastembed](https://qdrant.github.io/fastembed/) · [Sentence Transformers: `paraphrase-multilingual-MiniLM-L12-v2`](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) · [Cormack, Clarke y Büttcher: *Reciprocal Rank Fusion*](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf) · [Anthropic: *Contextual Retrieval*](https://www.anthropic.com/news/contextual-retrieval)
>
> **Versiones (comprobadas el 30 de octubre de 2026):** PostgreSQL 17 con pgvector (la imagen `pgvector/pgvector:pg17`), pgvector-python 0.5.1 o superior, fastembed 0.9.1 o superior; los de los módulos anteriores. Modelos: `openai/gpt-oss-20b` (reescribir y reordenar) y `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (*embeddings*, 384 dimensiones).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y te dan el vocabulario y el porqué de cada pieza. El §1 empieza por la ayuda; aquí verás **por qué no basta con buscar palabras ni con buscar vectores**, y por qué cada paso se mide.

### El problema, con un ejemplo que ya conoces

"¿Cómo meto los movimientos de mi banco sin teclearlos uno a uno?" El agente tiene *tools* para los **datos** del hogar, no para la **app**. Sin nada más, el modelo contesta lo que haría una app de gastos cualquiera ("ve a Ajustes > Sincronizar banco"): una respuesta segura, bien escrita y falsa. Y meter toda la ayuda en el *system prompt* son miles de *tokens* en cada llamada, para la pregunta de cada cien que va de eso.

***Retrieval-augmented generation*** (RAG): buscar los trozos de la ayuda que contestan la pregunta y dárselos al modelo para que conteste **con ellos**. La G (generar) ya la hace el agente; lo difícil es la R (encontrar). Y la gente no pregunta con las palabras de la ayuda: "meter los movimientos del banco" es "importar el extracto"; "mi hijo solo debería mirar" es "el rol de lector".

### Qué es un *embedding*, y por qué textos parecidos quedan cerca

Para buscar por significado, el significado tiene que convertirse en algo que un ordenador sepa comparar: números. Un ***embedding*** es eso, una lista de números (un **vector**) que un modelo calcula a partir de un texto. Entra "la gasolina" y salen 384 números: `[-0.147, 0.310, -0.005, 0.299, …]`. Siempre 384, tanto si el texto es una palabra como si es un párrafo.

Un número suelto no significa nada: no hay una posición para "coche" y otra para "dinero". Lo que cuenta es **hacia dónde apunta** el vector entero. El modelo se ha entrenado con muchísimos pares de frases que dicen lo mismo (preguntas duplicadas de foros, dos pies de foto de la misma imagen…) y ha aprendido a colocar cada texto de forma que los que significan lo mismo **apunten hacia el mismo sitio**. Es como un mapa: dos direcciones cercanas tienen coordenadas GPS parecidas, y dos frases con el mismo significado tienen vectores parecidos. Solo que este mapa tiene 384 ejes en vez de dos.

![Un embedding: «la gasolina» entra en el modelo de embeddings (fastembed, en la CPU) y salen 384 números. A la derecha, flechas con el ángulo real respecto a «la gasolina»: combustible 0,94, repostar en la gasolinera 0,77 y el diésel del coche 0,68, casi juntas; la compra en Mercadona 0,20 y el alquiler del piso 0,17, casi perpendiculares](img/100-embedding.svg)

Lo cerca que están dos vectores se mide con la **similitud del coseno** (*cosine similarity*): el coseno del ángulo que forman. Vale 1 si apuntan igual, 0 si son perpendiculares (nada que ver) y es negativa si apuntan en sentidos opuestos. Para tu código es un número más: se calcula en una línea (`a @ b / (norm(a) * norm(b))`) o se le pide a PostgreSQL (con pgvector, §4), y se ordena por él como en un `ORDER BY`.

Con el modelo de Gastos, medido (lo repetirás en el segundo *Pruébalo*): "la gasolina" y "combustible" dan **0,94** sin compartir una sola palabra; "repostar en la gasolinera", 0,77; "la compra en Mercadona", 0,20; "el alquiler del piso", 0,17. Para una búsqueda por palabras, "gasolina" y "combustible" no tienen nada que ver. Para la de vectores son casi lo mismo.

Así funciona la **búsqueda por significado** (*semantic search*): al indexar, se calcula el vector de cada trozo de la ayuda y se guarda junto a su texto; al preguntar, se calcula el de la pregunta y se piden los trozos con el coseno más alto. Con el **mismo modelo** a los dos lados: cada modelo coloca los textos a su manera, y un vector de un modelo no se compara con uno de otro.

### La idea en una imagen: cuatro pasos para encontrar

![RAG en Gastos: la pregunta se reescribe con el modelo pequeño; se busca por palabras (PostgreSQL) y por significado (pgvector) con la pregunta y con la reescrita; las listas se fusionan con RRF; los ocho candidatos se reordenan con el modelo pequeño; tres pasajes con su fuente llegan al agente, que contesta citándolos](img/100-buscar.svg)

- **Reescribir**: el modelo pequeño convierte la pregunta en una búsqueda con las palabras de la ayuda ("importar extracto banco").
- **Buscar de dos formas**: por **palabras** (exacto: "passkey", "CSV") y por **significado** (*embeddings*: "meter los movimientos" ≈ "importar"). Con la pregunta y con la reescrita: cuatro listas.
- **Fusionar** con RRF: no compara puntuaciones (el coseno y el `ts_rank` no se pueden comparar), solo posiciones.
- **Reordenar**: de los ocho mejores, el modelo pequeño dice cuáles contestan de verdad, en orden. Los tres primeros (o ninguno) llegan al agente con su fuente, y la respuesta la cita.

Es el **mostrador de una biblioteca**: preguntas "algo para que mi hijo aprenda a programar"; la bibliotecaria lo traduce a materias del catálogo (reescribir), busca por título y por tema (las dos búsquedas), junta lo que sale en las dos (fusionar) y de lo que trae, te da los tres que de verdad sirven (reordenar). Si el catálogo por temas está caído, busca por título: peor, pero algo encuentra.

### Palabras o significado

| | Por palabras (*full-text search*: FTS, BM25 —*Best Matching 25*—) | Por significado (*semantic search*, con *embeddings*) |
|---|---|---|
| Encuentra | Lo que comparte palabras (con su raíz: "importé" → "importar") | Lo que significa lo mismo con otras palabras |
| Falla con | Sinónimos, paráfrasis, otro idioma | Términos exactos y raros ("gastos-cli", "TOTP"), negaciones, números |
| Necesita | PostgreSQL (ya está) | Un modelo (y su memoria) y pgvector |
| Se explica | Sí: estas palabras coinciden | Poco: "estos vectores están cerca" |

Por eso **las dos**: cada una tapa los fallos de la otra. Es lo que se llama búsqueda **híbrida** (*hybrid search*): se busca de las dos formas y las dos listas se fusionan en una (con RRF, en la imagen de arriba).

### Pruébalo: buscar solo por palabras

Seis secciones de la ayuda y cinco preguntas, con la búsqueda por palabras de SQLite (FTS5 y BM25, la misma idea que la de PostgreSQL): dos con las palabras de la ayuda y tres con otras.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/100-palabras/` (la crea el primer comando), fuera de Gastos. Crea ahí `palabras.py` con el código de abajo. Solo la biblioteca estándar de Python (`sqlite3`, con FTS5).

```bash
mkdir -p ~/cursos/labs/100-palabras && cd ~/cursos/labs/100-palabras
# crea palabras.py con el código de abajo
python3 palabras.py
```

```python
# palabras.py — buscar en la ayuda por palabras (BM25, con SQLite FTS5): qué encuentra y qué no
import sqlite3

AYUDA = {
    "importar-extractos#Qué archivos sirven": "Importar extracto: sube el extracto del banco en CSV o PDF.",
    "importar-extractos#Sin duplicados": "Puedes subir el mismo extracto dos veces: las filas ya importadas no se repiten.",
    "miembros-y-roles#Invitaciones": "Invita a alguien al hogar con su correo; la invitación caduca en siete días.",
    "miembros-y-roles#Los tres roles": "Administrador, miembro y lector: el lector ve los datos pero no cambia nada.",
    "presupuestos#Avisos": "Un presupuesto por categoría y mes; te avisamos al llegar al 80 % y al pasarte.",
    "seguridad#Verificación en dos pasos": "Activa la verificación en dos pasos con una app de códigos o una passkey.",
}
PREGUNTAS = [
    "¿se puede subir el extracto en PDF?",  # con las palabras de la ayuda
    "¿qué es una passkey?",
    "¿cómo meto los movimientos de mi banco sin teclearlos?",  # con otras palabras
    "mi hijo solo debería mirar, no tocar nada",
    "no me fío solo de la contraseña",
]

bd = sqlite3.connect(":memory:")
bd.execute("CREATE VIRTUAL TABLE ayuda USING fts5(fuente UNINDEXED, texto, tokenize='unicode61 remove_diacritics 2')")
bd.executemany("INSERT INTO ayuda VALUES (?, ?)", AYUDA.items())
for pregunta in PREGUNTAS:
    palabras = [p for p in pregunta.replace("¿", " ").replace("?", " ").replace(",", " ").split() if len(p) > 2]
    consulta = " OR ".join(f'"{p}"' for p in palabras)  # cualquiera de las palabras (con AND no saldría casi nada)
    filas = bd.execute("SELECT fuente FROM ayuda WHERE ayuda MATCH ? ORDER BY bm25(ayuda) LIMIT 2", (consulta,))
    print(f"{pregunta}\n    → {[f for (f,) in filas] or 'nada'}")
```

```text
¿se puede subir el extracto en PDF?
    → ['importar-extractos#Qué archivos sirven', 'importar-extractos#Sin duplicados']
¿qué es una passkey?
    → ['seguridad#Verificación en dos pasos']
¿cómo meto los movimientos de mi banco sin teclearlos?
    → ['importar-extractos#Qué archivos sirven', 'miembros-y-roles#Los tres roles']
mi hijo solo debería mirar, no tocar nada
    → ['miembros-y-roles#Los tres roles']
no me fío solo de la contraseña
    → nada
```

Lo que tienes que ver:

- **Con las palabras de la ayuda, perfecto**: "extracto" y "PDF", "passkey". Ningún *embedding* encuentra "passkey" con más seguridad que esto.
- **Con otras palabras, suerte**: "mi banco" encuentra el extracto porque la ayuda dice "del banco"; "mi hijo solo debería mirar" encuentra los roles porque los dos dicen "nada" ("no cambia **nada**" y "no tocar **nada**"). Una coincidencia, no una búsqueda.
- **Y a veces, nada**: "no me fío solo de la contraseña" no comparte ni una palabra con "verificación en dos pasos". Es lo que tienen que arreglar la reescritura y los vectores.

### Pruébalo: lo mismo, por significado

Las mismas seis secciones y las mismas cinco preguntas, ahora con *embeddings*: el modelo de Gastos, con fastembed, en tu CPU. Antes, el vector de "la gasolina" y su coseno con otras cinco frases.

> 📁 **Dónde:** la misma carpeta, `~/cursos/labs/100-palabras/`. Crea ahí `significado.py` con el código de abajo. La primera vez descarga el modelo de Hugging Face (el "GitHub de los modelos", §3): unos 240 MB, en la carpeta `./modelo`. Las siguientes lo leen de ahí.

```bash
cd ~/cursos/labs/100-palabras
# crea significado.py con el código de abajo
uv run --with fastembed==0.9.1 --with onnxruntime==1.31.1 python significado.py
```

```python
# significado.py — embeddings con fastembed: el texto como vector, la similitud del coseno y buscar por significado
import numpy as np
from fastembed import TextEmbedding

# La primera vez descarga el modelo de Hugging Face (unos 240 MB) a la carpeta ./modelo; después, sin red
modelo = TextEmbedding("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", cache_dir="modelo")


def vector(texto: str) -> np.ndarray:
    return next(iter(modelo.embed([texto])))


def coseno(a: np.ndarray, b: np.ndarray) -> float:
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


# 1. Un texto entra, un vector sale: siempre la misma longitud, sea una palabra o un párrafo
v = vector("la gasolina")
print(f"'la gasolina' → {len(v)} números: [{', '.join(f'{x:.3f}' for x in v[:5])}, …]")

# 2. Textos que significan lo mismo dan vectores que apuntan hacia el mismo sitio
print("\nSimilitud del coseno con 'la gasolina':")
for otro in ["combustible", "repostar en la gasolinera", "el diésel del coche", "la compra en Mercadona", "el alquiler del piso"]:
    print(f"    {coseno(v, vector(otro)):5.2f}  {otro}")

# 3. Las mismas seis secciones y cinco preguntas que palabras.py, ahora por significado
AYUDA = {
    "importar-extractos#Qué archivos sirven": "Importar extracto: sube el extracto del banco en CSV o PDF.",
    "importar-extractos#Sin duplicados": "Puedes subir el mismo extracto dos veces: las filas ya importadas no se repiten.",
    "miembros-y-roles#Invitaciones": "Invita a alguien al hogar con su correo; la invitación caduca en siete días.",
    "miembros-y-roles#Los tres roles": "Administrador, miembro y lector: el lector ve los datos pero no cambia nada.",
    "presupuestos#Avisos": "Un presupuesto por categoría y mes; te avisamos al llegar al 80 % y al pasarte.",
    "seguridad#Verificación en dos pasos": "Activa la verificación en dos pasos con una app de códigos o una passkey.",
}
PREGUNTAS = [
    "¿se puede subir el extracto en PDF?",
    "¿qué es una passkey?",
    "¿cómo meto los movimientos de mi banco sin teclearlos?",
    "mi hijo solo debería mirar, no tocar nada",
    "no me fío solo de la contraseña",
]
secciones = {fuente: vector(texto) for fuente, texto in AYUDA.items()}
print()
for pregunta in PREGUNTAS:
    q = vector(pregunta)
    mejores = sorted(secciones, key=lambda f: coseno(q, secciones[f]), reverse=True)[:2]
    print(f"{pregunta}\n    → {[f'{f} ({coseno(q, secciones[f]):.2f})' for f in mejores]}")
```

```text
'la gasolina' → 384 números: [-0.147, 0.310, -0.005, 0.299, 0.055, …]

Similitud del coseno con 'la gasolina':
     0.94  combustible
     0.77  repostar en la gasolinera
     0.68  el diésel del coche
     0.20  la compra en Mercadona
     0.17  el alquiler del piso

¿se puede subir el extracto en PDF?
    → ['importar-extractos#Qué archivos sirven (0.62)', 'importar-extractos#Sin duplicados (0.18)']
¿qué es una passkey?
    → ['seguridad#Verificación en dos pasos (0.41)', 'miembros-y-roles#Invitaciones (0.17)']
¿cómo meto los movimientos de mi banco sin teclearlos?
    → ['seguridad#Verificación en dos pasos (0.17)', 'importar-extractos#Sin duplicados (0.15)']
mi hijo solo debería mirar, no tocar nada
    → ['miembros-y-roles#Los tres roles (0.28)', 'miembros-y-roles#Invitaciones (0.04)']
no me fío solo de la contraseña
    → ['seguridad#Verificación en dos pasos (0.28)', 'miembros-y-roles#Los tres roles (0.23)']
```

Lo que tienes que ver:

- **"combustible", a 0,94 de "la gasolina"**, sin una palabra en común; "el diésel del coche", a 0,68. Mercadona y el alquiler se quedan por debajo de 0,2: también son gastos, pero de otra cosa.
- **"no me fío solo de la contraseña" encuentra la verificación en dos pasos**, que por palabras no encontraba nada.
- **Y "¿cómo meto los movimientos de mi banco…?" falla**: la sección buena (importar el extracto) ni siquiera sale entre las dos primeras. Por palabras sí salía, gracias a "banco". Cada búsqueda falla en preguntas distintas, y por eso Gastos usa **las dos**.
- **El coseno sirve para ordenar, no como nota**: 0,28 es la mejor sección para "no me fío…" (y acierta) y 0,17 la mejor para "los movimientos de mi banco" (y falla). No hay un umbral que separe "contesta" de "no contesta". Eso lo decide la reordenación (§5).
- **Mira la carpeta `./modelo`**: dentro hay `models--Qdrant--paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`, de 241 MB. Es la caché de Hugging Face (§3).
- Si repites la ejecución con otras versiones de fastembed u onnxruntime, el tercer decimal de algún número puede cambiar. Por eso el comando fija las dos versiones, las mismas de Gastos.

### Un modelo en tu servidor y otro por API

Hasta aquí, todos los modelos de la Parte 7 eran una API: mandas texto a Groq y Groq te devuelve texto. El de *embeddings* no. Se descarga una vez, se ejecuta **dentro del proceso de Django**, en la CPU, y en producción va **dentro de la imagen de Docker** (§9). Hay un motivo: son dos tipos de modelo muy distintos.

| | El modelo de chat (un LLM) | El modelo de *embeddings* |
|---|---|---|
| Qué hace | Genera texto *token* a *token*, razona y pide *tools* | Convierte un texto en 384 números; no escribe nada |
| En Gastos | `openai/gpt-oss-120b` | `paraphrase-multilingual-MiniLM-L12-v2` |
| Tamaño | 117.000 millones de parámetros; necesita una GPU de 80 GB | Unos 100 millones de parámetros ("0.1B" en su ficha); unos 240 MB en disco |
| Dónde se ejecuta | En el *hardware* de Groq, detrás de su API | En tu CPU, en el proceso de Django: unos 10 ms por pregunta |
| Coste y cuota | Por *token*, con cuotas por minuto y por día | Gratis y sin cuota: es tu CPU |
| Qué sale de tu servidor | La conversación entera, en cada llamada | Nada |
| Si no hay red | No hay asistente | Funciona igual |

Las razones, una a una:

- **Groq no ofrece *embeddings***: su catálogo son modelos de chat, de voz y clasificadores. Por API habría que dar de alta otro proveedor, con otra clave, otra cuota y otra factura.
- **Tiene unas mil veces menos parámetros** que el de chat. Por eso cabe en la CPU de la VM y contesta en milisegundos. Con el de chat no te lo plantearías.
- **Cada búsqueda sería una llamada de red más** (y al indexar, una por trozo). En local son 10 ms y no hay cuota que se acabe.
- **Un proveedor menos que recibe las preguntas**: para buscar en la ayuda, la pregunta no sale del servidor.
- **Dentro de la imagen, el contenedor arranca sin red**: el modelo se descarga al construir la imagen, no al arrancar (§9). Un despliegue no depende de que Hugging Face responda.

El precio: memoria (cargar el modelo suma unos 600 MB a cada proceso que lo usa, medido) y una imagen 252 MB más grande (§9). Y no es una regla fija. El clasificador de *prompt injection* del módulo 102 también es un modelo pequeño que no escribe, y se usa por la API de Groq (allí verás por qué). Cada caso se decide igual: quién ofrece el modelo, cuánto pesa, cuántas veces se llama y qué pasa si no está.

Ojo con un nombre que se repite: el **modelo pequeño** de la imagen de arriba, el que reescribe y reordena, es `openai/gpt-oss-20b` (módulo 97). Es pequeño al lado del principal, pero sigue siendo un LLM que escribe texto, y va por la API de Groq. El de *embeddings* es otra cosa.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| La ayuda en `.md` versionados | Una fuente de verdad que se revisa en el *pull request* | El índice dice lo que nadie sabe de dónde salió |
| `trocear()` por secciones (*chunking*) | Cada trozo contesta una pregunta y se entiende solo | Trozos de N caracteres que parten una explicación |
| El título delante del trozo al indexar | "Puedes subir el mismo dos veces" sabe de qué habla | Un trozo que no dice de qué va, y no se encuentra |
| `IEmbeddings` y un modelo local | Sin otra API de pago ni su clave; cambiar de modelo es otro *adapter* | Depender de un servicio más para contestar "¿cómo se hace?" |
| El modelo guardado con cada vector | Un vector de un modelo no se compara con uno de otro | Resultados sin sentido tras cambiar de modelo |
| pgvector (HNSW) y FTS (GIN) en PostgreSQL | Las dos búsquedas, en la base de datos que ya hay | Otro servicio que desplegar, copiar y vigilar |
| RRF | Juntar listas con puntuaciones que no se comparan | Sumar cosenos con `ts_rank` |
| Reescribir y reordenar (modelo pequeño) | Las palabras de la persona no son las de la ayuda; ocho candidatos no son tres respuestas | Los números del §0 (y los del §5) |
| El *fallback* por texto | Si el modelo de *embeddings* no carga, se sigue buscando | Un error en vez de una respuesta peor |
| La huella de cada trozo | Indexar solo lo que cambia | Recalcular cien vectores por una coma |
| El conjunto de evaluación | Saber si un paso mejora algo | Añadir pasos que cuestan y no ayudan |

### Dónde encaja en Gastos

- **Antes**: PostgreSQL y la búsqueda sin tildes (73), el agente y sus *tools* (94 y 95), los *prompts* versionados (96), el modelo pequeño (97), el contexto (99).
- **Ahora**: `asistente/ayuda/*.md` (la ayuda), `domain/services/trocear.py` y `fusion_rrf.py`, `application/ayuda/buscador_de_ayuda.py`, la *tool* `buscar_ayuda`, el índice (`TrozoDeAyuda`, `IndiceDeAyudaPG`) y los *embeddings* (`EmbeddingsFastembed`), `manage.py indexar_ayuda` y `evaluar_ayuda`, y PostgreSQL con pgvector en todos los entornos.
- **Después**: las *evals* de las respuestas enteras, no solo de la búsqueda (103), y lo que pasa si alguien escribe instrucciones en la ayuda o en lo que se indexa (102).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "Why hybrid search instead of only vector search?"</summary>

Porque fallan en cosas distintas. Los *embeddings* encuentran paráfrasis y sinónimos, pero difuminan lo exacto: un nombre propio, un código, una sigla, una negación. La búsqueda por palabras es exacta y explicable, pero no ve los sinónimos. Con las dos y una fusión por posiciones (RRF), lo que sale arriba en las dos gana, y cada una tapa los huecos de la otra. Además, la de palabras sirve de *fallback* si el modelo de *embeddings* no está.
</details>

<details>
<summary>2. ¿Por qué RRF y no sumar las puntuaciones?</summary>

Porque no están en la misma escala: una similitud del coseno va de -1 a 1 y se concentra en una franja estrecha; `ts_rank` depende de la frecuencia de las palabras y de la longitud del documento. Sumarlas premia a la búsqueda con números más grandes, no al mejor resultado. RRF solo usa las posiciones: cada resultado suma 1/(60 + posición) por cada lista en la que sale.
</details>

<details>
<summary>3. Has cambiado el modelo de <i>embeddings</i>. ¿Qué pasa con el índice?</summary>

Que los vectores viejos no sirven: cada modelo tiene su espacio, y un vector de uno no se compara con uno de otro. Por eso cada vector se guarda con el nombre de su modelo, la búsqueda solo compara con los del modelo actual, y al indexar, los calculados con otro modelo cuentan como cambiados y se recalculan. Si cambia la dimensión, además, una migración (la columna es `vector(384)`).
</details>

<details>
<summary>4. ¿Cómo sabes si reordenar con un LLM merece lo que cuesta?</summary>

Midiéndolo con un conjunto de preguntas y el trozo que debería contestar cada una: recall@1, recall@3 y MRR (*Mean Reciprocal Rank*) con y sin el paso (recall@k: en qué parte de las preguntas sale el trozo bueno entre los k primeros; MRR: la media de 1/posición; §8.1). Aquí, reescribir y reordenar juntos suben recall@1 de 0,50 a 0,88 (sin vectores) a cambio de unos 1.270 *tokens* del modelo pequeño por pregunta; la reordenación sola no está medida (§8.2). Y el número de "en los 8 candidatos" dice el techo: lo que no está entre los candidatos, el reordenador no lo puede subir.
</details>

> **Ahora sí, el detalle.** La ayuda (§1), trocear (§2), los *embeddings* (§3), el índice en PostgreSQL (§4), la búsqueda en cuatro pasos (§5), la *tool* (§6), indexar (§7), evaluar (§8), el despliegue (§9), los tests (§10), las fronteras (§11), una revisión crítica (§12) y lo que se comprobó (§13). Si te pierdes, vuelve a la imagen.

---

## 1. La ayuda: Markdown versionado

La ayuda es **documentación**, no código: la escribe quien sabe cómo funciona la app, en castellano, en `backend/asistente/ayuda/`, y se revisa en el *pull request* como cualquier cambio. Un archivo por tema, con una cabecera y secciones `##`:

````markdown
<!-- backend/asistente/ayuda/README.md -->
# La ayuda de Gastos (módulo 100)

Lo que el asistente consulta con la *tool* `buscar_ayuda` para contestar "¿cómo se hace…?" sobre la app. Es
documentación, no código: la escribe quien sabe cómo funciona la app, en castellano, y se revisa en el *pull request*
como cualquier cambio.

- Un archivo por tema, con su cabecera (`titulo`, `actualizado`) y secciones `##`: cada sección es un trozo que se
  indexa por separado (un trozo, una respuesta). Mejor secciones cortas con un título que diga de qué van.
- Al cambiar un archivo, `manage.py indexar_ayuda` vuelve a calcular solo lo que ha cambiado (la huella de cada trozo).
- Lo que no esté aquí, el asistente no lo sabe: dirá que no lo sabe (y eso es mejor que inventarlo).
````

````markdown
<!-- backend/asistente/ayuda/importar-extractos.md -->
---
titulo: Importar el extracto del banco
actualizado: 2026-10-30
---

## Qué archivos sirven

En **Importar extracto**, elige la cuenta y sube el extracto que descargas de tu banco, en **CSV** o en **PDF**
(hasta 5 MB). Gastos detecta solo el separador, la codificación, las líneas de cabecera, el formato de las fechas y
de los importes ("1.234,56" o "1,234.56", una columna de importe o dos de cargo y abono).

## Qué pasa al subirlo

El extracto se analiza en segundo plano. Verás el periodo, los gastos y los ingresos que contiene y cuántas filas se
van a importar. Revisa y confirma: entonces se crean los movimientos.

## Sin duplicados

Puedes subir el mismo extracto dos veces, o dos extractos que se solapan: las filas que ya se importaron no se
vuelven a crear.

## Gastos que ya habías apuntado

Si ya apuntaste un gasto a mano o con un ticket, y el banco trae ese mismo cargo (mismo importe, con hasta 3 días
de diferencia), Gastos los empareja (concilia) en lugar de duplicarlo. Si el emparejamiento no es correcto, puedes
deshacerlo e importar la fila como gasto nuevo.
````

Dos decisiones:

- **Es la fuente de verdad.** El índice (§4) es una copia preparada para buscar, que se puede borrar y reconstruir. Si la ayuda está mal, se arregla el `.md`, no el índice.
- **Lo que no está aquí, el asistente no lo sabe**, y la *tool* le dice que lo diga (§6). Es mejor "la ayuda no dice nada de eso" que una respuesta inventada con el tono de la app.

> 💡 **Escribir para que te encuentren.** Una sección corta con un título que diga de qué va ("Sin duplicados", "Gastos que ya habías apuntado") contesta una pregunta y se encuentra sola. Una sección "Notas" con cinco cosas no contesta ninguna bien. La forma de la ayuda decide la calidad de la búsqueda más que cualquier ajuste de los vectores.

---

## 2. Trocear (*chunking*)

La unidad natural de la ayuda es la **sección**: tiene un título que dice de qué va y contesta una pregunta. Por eso se corta por secciones, no cada N caracteres (un corte a ciegas parte una explicación por la mitad). Solo si una sección pasa de 1.200 caracteres (~300 *tokens*) se parte, por párrafos:

```python
# asistente/domain/services/trocear.py — un Markdown de la ayuda, en trozos (módulo 100)
"""El chunking. La unidad natural de la ayuda es la SECCIÓN (`##`): tiene un título que dice de qué va y contesta una
pregunta. Por eso se corta por secciones y no cada N caracteres (un corte a ciegas parte una explicación por la mitad
y deja trozos que no se entienden solos). Solo si una sección es muy larga se parte, por párrafos, y cada parte lleva
el título delante (para_indexar).

La cabecera del archivo (entre `---`) da el título del documento."""

import re

from asistente.domain.vo.trozo_de_ayuda import TrozoDeAyuda

MAX_CARACTERES = 1200  # ~300 tokens: un trozo cabe holgado en lo que se le da al modelo, y dice una sola cosa


def trocear(documento: str, markdown: str) -> list[TrozoDeAyuda]:
    cabecera, cuerpo = _cabecera(markdown)
    titulo = cabecera.get("titulo") or documento
    trozos = []
    for seccion in re.split(r"^## ", cuerpo, flags=re.M)[1:]:
        nombre, _, texto = seccion.partition("\n")
        for parte, trozo in enumerate(_partir(texto.strip()), start=1):
            trozos.append(TrozoDeAyuda(documento, nombre.strip(), titulo, trozo, parte))
    return trozos


def _cabecera(markdown: str) -> tuple[dict[str, str], str]:
    m = re.match(r"^---\n(.*?)\n---\n", markdown, re.S)
    if not m:
        return {}, markdown
    campos = dict(linea.split(":", 1) for linea in m.group(1).splitlines() if ":" in linea)
    return {k.strip(): v.strip() for k, v in campos.items()}, markdown[m.end() :]


def _partir(texto: str) -> list[str]:
    """Por párrafos, juntando los que quepan. Un párrafo más largo que el máximo va solo: no se corta una frase."""
    partes, actual = [], ""
    for parrafo in texto.split("\n\n"):
        if actual and len(actual) + len(parrafo) + 2 > MAX_CARACTERES:
            partes.append(actual)
            actual = parrafo
        else:
            actual = f"{actual}\n\n{parrafo}" if actual else parrafo
    return [*partes, actual] if actual else partes
```

El trozo también tiene que caber en lo que **lee** el modelo de *embeddings*, que es menos que lo que lee el de chat: se mide en el §3, cuando ya se conocen el modelo y su *tokenizer*.

Cada trozo es un *value object* con lo que se busca, lo que se cita y su huella:

```python
# asistente/domain/vo/trozo_de_ayuda.py — un trozo de la ayuda: lo que se indexa y se devuelve (módulo 100)
import hashlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TrozoDeAyuda:
    documento: str  # "importar-extractos"
    seccion: str  # "Sin duplicados"
    titulo: str  # el del documento: "Importar el extracto del banco"
    texto: str
    parte: int = 1  # una sección larga se parte en varios trozos

    @property
    def clave(self) -> str:
        """Única y estable: si el texto cambia, la clave es la misma (se actualiza); si cambia el título, es otra."""
        return f"{self.documento}#{self.seccion}#{self.parte}"

    @property
    def fuente(self) -> str:
        """Lo que se cita: «importar-extractos#Sin duplicados»."""
        return f"{self.documento}#{self.seccion}"

    @property
    def para_indexar(self) -> str:
        """Lo que se embebe y se busca: con el título del documento y de la sección delante, que dicen de qué va un trozo
        que por sí solo podría no decirlo ("Puedes subir el mismo dos veces…": ¿el mismo qué?)."""
        return f"{self.titulo}. {self.seccion}. {self.texto}"

    @property
    def huella(self) -> str:
        """Si no cambia, no se vuelve a embeber (indexar es incremental)."""
        return hashlib.sha256(self.para_indexar.encode()).hexdigest()[:16]
```

`para_indexar` es la idea de *contextual retrieval* en su forma más simple: lo que se embebe y se busca lleva **delante** el título del documento y el de la sección. "Puedes subir el mismo extracto dos veces…" por sí solo podría no decir de qué va; "Importar el extracto del banco. Sin duplicados. Puedes subir…", sí.

---

## 3. Los *embeddings*: un modelo local detrás de un *port*

El *embedding* de cada texto (§0) lo calcula un modelo pequeño que se ejecuta en el propio *backend*: Groq no tiene modelo de *embeddings*, y la búsqueda no debería depender de otra API de pago con su clave, su cuota y su latencia (la tabla del §0). El núcleo solo conoce un *port*:

```python
# asistente/application/ports/i_embeddings.py — un texto, como un vector de números (módulo 100)
from abc import ABC, abstractmethod
from collections.abc import Sequence


class IEmbeddings(ABC):
    """Groq no tiene modelo de embeddings: el adapter es un modelo LOCAL (fastembed, en el proceso). Si mañana se usa
    una API de embeddings, es otro adapter, y el índice se reconstruye (un vector de un modelo no se compara con el de
    otro: por eso cada vector se guarda con el nombre de su modelo).

    Lanza EmbeddingsNoDisponiblesException si el modelo no se puede usar: quien busca sigue por texto."""

    @property
    @abstractmethod
    def modelo(self) -> str: ...

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @abstractmethod
    def documentos(self, textos: Sequence[str]) -> list[list[float]]:
        """Para indexar: varios de una vez (en lotes, es mucho más rápido). Normalizados (norma 1)."""

    @abstractmethod
    def consulta(self, texto: str) -> list[float]:
        """Para buscar. Algunos modelos tratan distinto la pregunta y el documento (los e5: "query:"/"passage:")."""
```

El *adapter*, con [fastembed](https://qdrant.github.io/fastembed/): ejecuta el modelo **en el proceso**, con ONNX (*Open Neural Network Exchange*) Runtime en la CPU, sin PyTorch.

```python
# asistente/infrastructure/embeddings/embeddings_fastembed.py — embeddings locales, en el proceso (módulo 100)
"""Groq no tiene embeddings, y la búsqueda no debería depender de otra API de pago con su clave, su cuota y su
latencia. fastembed ejecuta el modelo EN el proceso, con ONNX Runtime en la CPU (sin PyTorch: unos 60 MB en vez de
2 GB), y el modelo es:

    sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2   384 dimensiones, 50+ idiomas, Apache 2.0,
                                                                  cuantizado (≈ 240 MB), ~10 ms por frase en una CPU

multilingüe (la ayuda está en castellano y alguien preguntará en inglés), entrenado para PARÁFRASIS (justo lo que es
una pregunta frente a la ayuda que la contesta) y sin prefijos de "query:"/"passage:" (los e5 los necesitan).

Se descarga del Hub de Hugging Face a ASISTENTE_EMBEDDINGS_CACHE solo con `descargar` (manage.py indexar_ayuda; en
producción, al construir la imagen de Docker). Una pregunta del chat NUNCA descarga: si el modelo no está en la caché,
falla al momento (medido: medio segundo) y la búsqueda sigue por texto. Descargando, sin red, fastembed reintenta
durante unos 40 s: una pregunta que los esperara pasaría del límite de tiempo del agente (60 s, módulo 94).
"""

import functools
import logging
import threading

from asistente.application.ports.i_embeddings import IEmbeddings
from asistente.domain.exceptions.embeddings_no_disponibles_exception import EmbeddingsNoDisponiblesException

logger = logging.getLogger(__name__)
_cargando = threading.Lock()


class EmbeddingsFastembed(IEmbeddings):
    def __init__(self, *, modelo: str, cache: str | None = None, dimension: int = 384, descargar: bool = False):
        self._modelo, self._cache, self._dimension, self._descargar = modelo, cache, dimension, descargar

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def dimension(self) -> int:
        return self._dimension

    def documentos(self, textos):
        return [list(map(float, v)) for v in self._cargado().embed(list(textos), batch_size=32)]

    def consulta(self, texto):
        return list(map(float, next(iter(self._cargado().query_embed(texto)))))

    def _cargado(self):
        try:
            return _modelo_del_proceso(self._modelo, self._cache, self._descargar)
        except Exception as e:  # sin red la primera vez, sin disco, un modelo que no existe…
            raise EmbeddingsNoDisponiblesException(f"{self._modelo}: {type(e).__name__}: {e}"[:300]) from e


@functools.lru_cache(maxsize=2)
def _modelo_del_proceso(modelo: str, cache: str | None, descargar: bool):
    """Uno por proceso (cargarlo cuesta ~1,5 s y ~600 MB de memoria), y con un candado: dos peticiones a la vez no lo
    cargan dos veces. Si falla, lru_cache no guarda el error: se volverá a intentar."""
    from fastembed import TextEmbedding  # aquí: importar fastembed carga onnxruntime, y no siempre hace falta

    with _cargando:
        logger.info("Cargando el modelo de embeddings %s", modelo)
        return TextEmbedding(model_name=modelo, cache_dir=cache, local_files_only=not descargar)
```

Por qué este modelo (`paraphrase-multilingual-MiniLM-L12-v2`):

| Criterio | Este modelo | Por qué importa |
|---|---|---|
| Gratis y local | Licencia Apache 2.0, ~240 MB, en la CPU | Sin clave, sin cuota, sin otra dependencia en cada pregunta |
| Multilingüe | Más de 50 idiomas | La ayuda está en castellano; alguien preguntará en inglés |
| Entrenado para paráfrasis | Pares de frases que dicen lo mismo | Es exactamente una pregunta frente a la ayuda que la contesta |
| Sin prefijos | No necesita `query:`/`passage:` | Menos formas de usarlo mal (los e5 sí los necesitan) |
| 384 dimensiones | Vectores pequeños | Un índice pequeño y rápido para unos cientos de trozos |

**De dónde sale: Hugging Face.** [Hugging Face](https://huggingface.co/) es para los modelos lo que GitHub es para el código, o Docker Hub para las imágenes: un repositorio público donde empresas, universidades y particulares publican **modelos** (más de dos millones, según su documentación) y ***datasets*** (los datos con los que se entrenan y se evalúan). Cada modelo es un **repositorio git** con un nombre `organización/modelo`: sus archivos (los pesos, el *tokenizer*, la configuración) y su historial de *commits*. `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` es el modelo original, publicado por el equipo de Sentence Transformers.

El `README.md` de ese repositorio es la ***model card***, la ficha del modelo. Arriba lleva metadatos en YAML (licencia, idiomas, librería) y debajo explica para qué sirve, cómo se usa, con qué datos se entrenó, cómo se evaluó y sus limitaciones. Es lo primero que se lee antes de elegir un modelo, y de la de este sale la tabla de arriba: 384 dimensiones, 50 idiomas, Apache 2.0, pensado para agrupar textos (*clustering*) y para *semantic search*.

**ONNX: el modelo sin PyTorch.** Un modelo son dos cosas: muchísimos números (los **pesos**, lo que aprendió al entrenarse) y la receta de operaciones que se hacen con ellos para pasar del texto al vector. Casi todos se entrenan con PyTorch, y el archivo que sale de ahí necesita PyTorch para ejecutarse. **ONNX** (*Open Neural Network Exchange*) es un formato abierto para guardar la receta y los pesos sin depender del *framework* con el que se entrenó el modelo: algo así como exportar un documento a PDF para que lo abra cualquiera sin tener Word. **ONNX Runtime** (`onnxruntime`) es el motor que ejecuta esos archivos.

Para calcular *embeddings* no hay que entrenar nada, solo ejecutar, y eso es lo que aprovecha fastembed: ONNX Runtime ocupa unos 60 MB instalado (medido en el `.venv` de Gastos, que no tiene `torch`), mientras que PyTorch y sus dependencias se miden en gigas ("*don't download GBs of PyTorch dependencies*", dice el README de fastembed). Así hay menos que instalar, la imagen es más pequeña y no hace falta GPU.

**Lo que se descarga, y dónde se guarda.** fastembed no descarga el original, que trae los pesos para PyTorch, sino `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`: el mismo modelo **convertido a ONNX** y **cuantizado** (sus números, guardados con menos precisión para que ocupe menos y vaya más rápido), publicado por Qdrant, la empresa que mantiene fastembed. Lo baja por HTTPS con la librería de Hugging Face (`huggingface_hub`), que siempre lo guarda con la misma estructura de **caché**:

```text
backend/.cache/embeddings/                           ASISTENTE_EMBEDDINGS_CACHE
└── models--Qdrant--paraphrase-multilingual-MiniLM-L12-v2-onnx-Q/
    ├── blobs/                los archivos, con su hash como nombre (241 MB en total)
    ├── refs/main             el commit que se ha descargado
    └── snapshots/faf4aa4…/   esa versión: enlaces a blobs/ con su nombre de verdad
        ├── model_optimized.onnx      los pesos (casi todo el tamaño)
        ├── tokenizer.json            cómo se parte el texto en tokens
        └── config.json, tokenizer_config.json, special_tokens_map.json
```

La carpeta dice qué versión exacta hay (`refs/main`), y si ya está, no se vuelve a descargar. Sin decirle dónde, fastembed la deja en una carpeta temporal del sistema (`fastembed_cache`, dentro de `/tmp` en Linux), que se puede borrar en cualquier momento. Por eso Gastos le da la suya, `ASISTENTE_EMBEDDINGS_CACHE`: se sabe qué hay, qué se copia a la imagen (§9) y qué no debe viajar en el contexto del `docker build` (el `.dockerignore`).

> ⚠️ **El tamaño del trozo y lo que admite el modelo de *embeddings*.** 1.200 caracteres es lo que se le da al modelo de chat, no lo que lee el de *embeddings*. `paraphrase-multilingual-MiniLM-L12-v2` se entrenó con **frases**, y su configuración original corta la entrada a 128 *tokens* (`max_seq_length` en sentence-transformers); lo que pasa del límite que aplique fastembed **se trunca en silencio**: el final de un trozo largo no se busca por significado (por texto, sí: el índice GIN lo tiene entero). Antes de fijar el tamaño, mide los *tokens* del trozo más largo con el *tokenizer* del modelo de *embeddings* y compáralos con su límite de entrada.
>
> En Gastos: fastembed trunca al **menor** de `model_max_length` (512) y `max_length` (128) del `tokenizer_config.json` del modelo, así que a **128 *tokens***. Los 42 trozos de la ayuda van de 34 a 120 *tokens* (mediana, 74; el más largo, 428 caracteres): **ninguno se trunca**, porque las secciones son cortas y el tope de 1.200 caracteres no llega a actuar. Un trozo que sí llegara (unos 340 *tokens*, a los 3,5 caracteres por *token* de esta ayuda) perdería en el vector más de la mitad final. Si la ayuda crece así, toca bajar `MAX_CARACTERES` a unos 400 o cambiar de modelo. La medida, con el `tokenizer.json` del modelo, en la caché de arriba, y `para_indexar` (§2), que es lo que se embebe:
>
> ```python
> # en backend/, con uv run python manage.py shell
> from pathlib import Path
>
> from tokenizers import Tokenizer
>
> from asistente.domain.services.trocear import trocear
>
> tok = Tokenizer.from_file(".cache/embeddings/…/tokenizer.json")  # snapshots/<commit>/ del árbol de arriba
> ayuda = [p for p in sorted(Path("asistente/ayuda").glob("*.md")) if p.stem != "README"]
> trozos = [t for p in ayuda for t in trocear(p.stem, p.read_text(encoding="utf-8"))]
> print(max(len(tok.encode(t.para_indexar).ids) for t in trozos))  # 120: por debajo de 128
> ```
>
> Es la pregunta de entrevista "*how did you pick the chunk size?*": por la unidad de sentido (la sección), por lo que cabe en el contexto del modelo de chat y por lo que lee entero el de *embeddings*.

Y una regla de producción: **una pregunta del chat nunca descarga el modelo**. Lo descarga `manage.py indexar_ayuda` (en desarrollo, la primera vez) o la construcción de la imagen de Docker (§9). Si no está en la caché, falla al momento y la búsqueda sigue por texto. Medido sin red: descargando, fastembed reintenta durante unos 40 s antes de rendirse; sin descargar, falla en medio segundo.

Con el modelo descargado (241 MB en `ASISTENTE_EMBEDDINGS_CACHE`), medido en una CPU de dos núcleos: cargarlo y calcular el primer vector, 1,4 s; cada pregunta después, unos 10 ms. Por eso se carga una vez por proceso y no en cada pregunta.

---

## 4. El índice, en PostgreSQL

Los dos índices en la base de datos que ya tiene Gastos: sin otro servicio que desplegar, copiar en las copias de seguridad ni vigilar. Para unos cientos de trozos sobra; para millones, se mira un servicio de búsqueda dedicado.

```python
# asistente/infrastructure/database/models/trozo_de_ayuda_model.py — el índice de la ayuda (módulo 100)
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from pgvector.django import HnswIndex, VectorField

DIMENSION = 384  # la del modelo de embeddings (paraphrase-multilingual-MiniLM-L12-v2): otro modelo, otra migración


class TrozoDeAyuda(models.Model):
    """Una copia de un trozo de los .md de la ayuda, preparada para buscar de dos formas:

    - `embedding`: su vector (pgvector), con el índice HNSW para buscar los más cercanos por coseno sin recorrer todos;
    - `busqueda`: su tsvector (la búsqueda de texto de PostgreSQL, con las raíces del castellano), generado por la base
      de datos a partir de `normalizado` (sin tildes: "comun" encuentra "común"), con su índice GIN.
    """

    clave = models.CharField(max_length=300, unique=True)  # documento#sección#parte
    documento = models.CharField(max_length=100)
    seccion = models.CharField(max_length=200)
    titulo = models.CharField(max_length=200)
    texto = models.TextField()
    normalizado = models.TextField()  # título, sección y texto, sin tildes ni mayúsculas (lo calcula el repositorio)
    huella = models.CharField(max_length=16)
    modelo = models.CharField(max_length=200, blank=True)  # el de su vector ("" si no tiene)
    embedding = VectorField(dimensions=DIMENSION, null=True, blank=True)
    busqueda = models.GeneratedField(
        expression=SearchVector("normalizado", config="spanish"), output_field=SearchVectorField(), db_persist=True
    )

    class Meta:
        indexes = [
            HnswIndex(
                name="asistente_ayuda_vector",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
            GinIndex(fields=["busqueda"], name="asistente_ayuda_texto"),
        ]

    def __str__(self):
        return self.clave
```

- **`embedding`**: una columna `vector(384)` de pgvector, con un índice **HNSW** (un grafo que encuentra los más cercanos sin recorrer todos) para la distancia del coseno.

  > 🔎 **Con 42 trozos, el índice no se usa.** `EXPLAIN` de `buscar_por_vector` en la base de datos de desarrollo: `Seq Scan` con el `Filter` del modelo, y un `Sort` por la distancia. Para PostgreSQL recorrer unas decenas de filas y ordenarlas es más barato que el grafo, y "en milisegundos" lo es por eso, no por el índice. Además, el `order_by("distancia", "clave")` (la segunda clave, para que el orden sea estable en los tests) y el filtro `modelo = …` le quitan opciones: un índice HNSW solo sirve para `ORDER BY embedding <=> … LIMIT n`, a secas. Con la tabla obligada a usar índices (`enable_seqscan = off`) y sin filtro ni segunda clave, sí: `Index Scan using asistente_ayuda_vector … Order By: (embedding <=> …)`. El HNSW es lo que haría falta con decenas de miles de trozos; y con un filtro, un índice **aproximado** puede devolver de menos (filtra después de buscar), que es lo que el 100b §5 explica con los documentos de cada hogar.
- **`busqueda`**: el `tsvector` de la búsqueda de texto de PostgreSQL, con el diccionario `spanish` (las raíces: "importé" y "importar" son `import`). Lo **genera la base de datos** (`GeneratedField`) a partir de `normalizado`, el texto sin tildes: "comun" encuentra "común".
- **`modelo`**: con qué modelo se calculó el vector. Un vector de un modelo no se compara con el de otro.

La migración crea la extensión antes que la tabla:

```python
# backend/asistente/migrations/0004_ayuda.py (extracto)
    operations = [
        VectorExtension(),  # CREATE EXTENSION IF NOT EXISTS vector (en PostgreSQL con pgvector instalado)
        migrations.CreateModel(
```

El *port*, en el dominio (es un repositorio):

```python
# asistente/domain/repositories/i_indice_de_ayuda.py — los trozos de la ayuda, indexados (módulo 100)
from abc import ABC, abstractmethod
from collections.abc import Sequence

from asistente.domain.read_models.pasaje_encontrado import PasajeEncontrado
from asistente.domain.vo.trozo_de_ayuda import TrozoDeAyuda


class IIndiceDeAyuda(ABC):
    """Un índice que se puede RECONSTRUIR desde los .md en cualquier momento: no es la fuente de verdad (lo son los
    archivos), es una copia preparada para buscar. Por eso se puede borrar sin miedo."""

    @abstractmethod
    def huellas(self) -> dict[str, tuple[str, str]]:
        """{clave: (huella del texto, modelo de embeddings con que se calculó su vector, o "")}."""

    @abstractmethod
    def guardar(self, trozos: Sequence[TrozoDeAyuda], vectores: Sequence[list[float]] | None, modelo: str) -> None:
        """Crea o actualiza (por clave). Sin vectores: solo la búsqueda por texto."""

    @abstractmethod
    def borrar(self, claves: Sequence[str]) -> None: ...

    @abstractmethod
    def buscar_por_texto(self, consulta: str, limite: int) -> list[PasajeEncontrado]:
        """Búsqueda léxica (palabras, con su raíz: «importé» encuentra «importar»)."""

    @abstractmethod
    def buscar_por_vector(self, vector: list[float], modelo: str, limite: int) -> list[PasajeEncontrado]:
        """Los más cercanos por similitud del coseno, solo entre los trozos embebidos con ese modelo."""
```

El repositorio, con las dos búsquedas:

```python
# asistente/infrastructure/database/repositories/indice_de_ayuda_pg.py — la ayuda en PostgreSQL (módulo 100)
"""pgvector para los vectores y la búsqueda de texto de PostgreSQL para las palabras: los dos índices en la misma base
de datos que el resto de Gastos (sin otro servicio que desplegar, copiar en las copias de seguridad ni vigilar). Para
unos cientos de trozos, sobra; para millones, se mira un servicio de búsqueda dedicado."""

import re

from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F
from pgvector.django import CosineDistance

from asistente.domain.read_models.pasaje_encontrado import PasajeEncontrado
from asistente.domain.repositories.i_indice_de_ayuda import IIndiceDeAyuda
from asistente.domain.services.normalizar import sin_tildes
from asistente.infrastructure.database.models.trozo_de_ayuda_model import TrozoDeAyuda as TrozoModel

# Palabras que no buscan nada (y que el diccionario de PostgreSQL ya quita, pero no las de la pregunta: "cómo", "puedo")
VACIAS = frozenset("como cual cuales donde cuando que quien puedo puede quiero hay hacer hago tengo me mi mis".split())


class IndiceDeAyudaPG(IIndiceDeAyuda):
    def huellas(self):
        return {c: (h, m) for c, h, m in TrozoModel.objects.values_list("clave", "huella", "modelo")}

    def guardar(self, trozos, vectores, modelo):
        for n, t in enumerate(trozos):
            TrozoModel.objects.update_or_create(
                clave=t.clave,
                defaults={
                    "documento": t.documento,
                    "seccion": t.seccion,
                    "titulo": t.titulo,
                    "texto": t.texto,
                    "normalizado": sin_tildes(t.para_indexar),
                    "huella": t.huella,
                    "modelo": modelo if vectores is not None else "",
                    "embedding": vectores[n] if vectores is not None else None,
                },
            )

    def borrar(self, claves):
        TrozoModel.objects.filter(clave__in=claves).delete()

    def buscar_por_texto(self, consulta, limite):
        palabras = [p for p in re.findall(r"\w+", sin_tildes(consulta)) if p not in VACIAS and len(p) > 1]
        if not palabras:
            return []
        # OR y no AND (lo de websearch): una pregunta tiene palabras que la ayuda no usa, y con AND no saldría nada.
        # Ordena ts_rank: los que tienen más palabras, y más raras, primero
        query = SearchQuery(" | ".join(palabras), search_type="raw", config="spanish")
        filas = (
            TrozoModel.objects.filter(busqueda=query)
            .annotate(puntos=SearchRank(F("busqueda"), query))
            .order_by("-puntos", "clave")[:limite]
        )
        return [_pasaje(f, f.puntos) for f in filas]

    def buscar_por_vector(self, vector, modelo, limite):
        filas = (
            TrozoModel.objects.filter(modelo=modelo, embedding__isnull=False)
            .annotate(distancia=CosineDistance("embedding", vector))
            .order_by("distancia", "clave")[:limite]
        )
        return [_pasaje(f, 1 - f.distancia) for f in filas]


def _pasaje(f: TrozoModel, puntuacion: float) -> PasajeEncontrado:
    return PasajeEncontrado(f.clave, f"{f.documento}#{f.seccion}", f.titulo, f.texto, float(puntuacion))
```

> 💡 **OR y no AND en la búsqueda de texto.** `websearch_to_tsquery` exige todas las palabras: una pregunta tiene palabras que la ayuda no usa ("quiero", "pareja", "banco") y con AND no saldría nada. Con OR, cualquiera vale, y `ts_rank` pone arriba lo que tiene más palabras, y más raras. Las palabras vacías de la pregunta ("cómo", "puedo") se quitan antes: el diccionario de PostgreSQL quita las de los documentos, no las de una consulta escrita a mano. Un límite de `ts_rank` sin normalizar: con OR, un trozo **largo** tiene más apariciones y sale arriba por serlo. En la ayuda los trozos son de tamaño parecido (secciones de como mucho 1.200 caracteres) e importa poco; con páginas y tablas de tamaños muy distintos (los documentos del 100b) importa más. `SearchRank(…, normalization=Value(1))` divide por la longitud, y `cover_density=True` premia que las palabras estén juntas: cualquiera de los dos, **medido** con `evaluar_ayuda` antes de quedarse.

---

## 5. La búsqueda, en cuatro pasos

### 5.1 El buscador

Lo que devuelve, dos *read models* del dominio: cada pasaje encontrado, y la búsqueda entera, con lo que hace falta para evaluar cada paso por separado (§8) y para apuntar lo que costó (§6):

```python
# asistente/domain/read_models/pasaje_encontrado.py — un trozo de la ayuda que encaja con una pregunta (módulo 100)
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PasajeEncontrado:
    clave: str
    fuente: str  # documento#sección: lo que se cita
    titulo: str
    texto: str
    puntuacion: float  # de su búsqueda (similitud del coseno o ts_rank): solo sirve para ordenar dentro de ella
```

```python
# asistente/domain/read_models/busqueda_de_ayuda.py — lo que devuelve una búsqueda en la ayuda (módulo 100)
from dataclasses import dataclass

from asistente.domain.read_models.pasaje_encontrado import PasajeEncontrado
from asistente.domain.vo.respuesta_llm import RespuestaLLM


@dataclass(frozen=True, slots=True)
class BusquedaDeAyuda:
    pasajes: tuple[PasajeEncontrado, ...]  # los que contestan, del mejor al peor (puede no haber ninguno)
    consulta: str  # la búsqueda reescrita ("" si no se reescribió)
    modo: str  # "híbrida" (vectores y texto) o "texto" (sin embeddings: el fallback)
    candidatos: tuple[PasajeEncontrado, ...] = ()  # antes de reordenar: para evaluar cada paso por separado
    llamadas: tuple[RespuestaLLM, ...] = ()  # las del modelo auxiliar (reescribir y ordenar): para su coste
```

`pasajes` es lo que llega al agente; `candidatos`, los ocho de RRF antes de reordenar (el techo: lo que no está ahí, el reordenador no lo sube); `llamadas`, las respuestas del modelo pequeño, con su `Uso`.

```python
# asistente/application/ayuda/buscador_de_ayuda.py — la R de RAG: encontrar en la ayuda lo que contesta (módulo 100)
"""Cuatro pasos, cada uno porque el anterior falla de una forma concreta (medido con el conjunto de evaluación):

1. Reescribir la pregunta (modelo auxiliar): "¿y eso cómo lo quito?" no comparte palabras con la ayuda.
2. Buscar por SIGNIFICADO (vectores, pgvector) y por PALABRAS (texto, PostgreSQL), con la pregunta y con la búsqueda
   reescrita: cuatro listas. Los vectores encuentran "meter los movimientos del banco" → "importar el extracto"; el
   texto, lo exacto que los vectores difuminan ("passkey", "CSV", "gastos-cli").
3. Fusionarlas con RRF (solo las posiciones: las puntuaciones de cada búsqueda no se comparan).
4. Reordenar los mejores candidatos con el modelo auxiliar (reranking): de ocho, cuáles contestan de verdad, en orden.

Si los embeddings no están (el modelo no carga), el paso 2 es solo por texto: peor, pero funciona (el fallback). Si el
modelo auxiliar no está, se busca con la pregunta tal cual y se devuelve el orden de RRF.
"""

import logging

from pydantic import BaseModel, ConfigDict, ValidationError

from asistente.application.ports.i_embeddings import IEmbeddings
from asistente.application.ports.i_llm import ILLM
from asistente.application.prompts.ayuda import ORDENAR, REESCRIBIR
from asistente.application.tools.esquema_json import esquema_json
from asistente.domain.enums.esfuerzo_de_razonamiento import EsfuerzoDeRazonamiento
from asistente.domain.enums.motivo_fin import MotivoFin
from asistente.domain.exceptions.embeddings_no_disponibles_exception import EmbeddingsNoDisponiblesException
from asistente.domain.exceptions.llm_exception import LLMException
from asistente.domain.read_models.busqueda_de_ayuda import BusquedaDeAyuda
from asistente.domain.read_models.pasaje_encontrado import PasajeEncontrado
from asistente.domain.repositories.i_indice_de_ayuda import IIndiceDeAyuda
from asistente.domain.services.fusion_rrf import fusionar
from asistente.domain.vo.esquema_respuesta import EsquemaRespuesta
from asistente.domain.vo.mensaje import Mensaje
from asistente.domain.vo.peticion_llm import PeticionLLM

logger = logging.getLogger(__name__)
MAX_PASAJE = 700  # caracteres de cada candidato que lee el reordenador: lo justo para juzgar


class _Orden(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relevantes: list[int]


ESQUEMA_ORDEN = EsquemaRespuesta("pasajes_relevantes", esquema_json(_Orden))


class BuscadorDeAyuda:
    def __init__(
        self,
        *,
        indice: IIndiceDeAyuda,
        embeddings: IEmbeddings | None,  # None: sin vectores (solo texto)
        llm: ILLM | None,  # el auxiliar; None: ni reescribir ni reordenar
        candidatos: int = 8,  # por búsqueda, y los que se reordenan
        devolver: int = 3,
    ):
        self.indice, self.embeddings, self.llm = indice, embeddings, llm
        self.candidatos, self.devolver = candidatos, devolver

    def buscar(self, pregunta: str, *, reescribir: bool = True, ordenar: bool = True) -> BusquedaDeAyuda:
        llamadas = []
        consulta = ""
        if reescribir and self.llm is not None:
            consulta, r = self._reescribir(pregunta)
            llamadas += [r] if r else []
        textos = [t for t in dict.fromkeys([pregunta, consulta]) if t]
        listas, modo = [], "híbrida"
        for texto in textos:
            listas.append(self.indice.buscar_por_texto(texto, self.candidatos))
        if self.embeddings is None:  # configurado así (los tests, el E2E): no es un fallo
            modo = "texto"
        else:
            try:
                for texto in textos:
                    vector = self.embeddings.consulta(texto)
                    listas.append(self.indice.buscar_por_vector(vector, self.embeddings.modelo, self.candidatos))
            except EmbeddingsNoDisponiblesException as e:  # el modelo no carga: se avisa, y se sigue por texto
                logger.warning("Búsqueda en la ayuda solo por texto: %s", e)
                modo = "texto"
        candidatos = fusionar(listas, clave=lambda p: p.clave)[: self.candidatos]
        pasajes = candidatos[: self.devolver]
        if ordenar and self.llm is not None and candidatos:
            ordenados, r = self._ordenar(pregunta, candidatos)
            if r is not None:
                llamadas.append(r)
            if ordenados is not None:
                pasajes = ordenados
        return BusquedaDeAyuda(tuple(pasajes), consulta, modo, tuple(candidatos), tuple(llamadas))

    def _reescribir(self, pregunta: str):
        peticion = PeticionLLM(
            sistema="",
            mensajes=(Mensaje.usuario(REESCRIBIR.rellenar(pregunta=pregunta[:500])),),
            esfuerzo=EsfuerzoDeRazonamiento.BAJO,
            max_tokens=300,
        )
        try:
            r = self.llm.generar(peticion)
        except LLMException:
            logger.warning("Sin reescritura de la búsqueda: el LLM no está disponible", exc_info=True)
            return "", None
        consulta = " ".join(r.texto.split())[:200] if r.motivo == MotivoFin.FIN else ""
        return consulta, r

    def _ordenar(self, pregunta: str, candidatos: list[PasajeEncontrado]):
        lista = "\n\n".join(
            f"[{n}] {p.titulo} · {p.fuente.split('#', 1)[1]}\n{p.texto[:MAX_PASAJE]}"
            for n, p in enumerate(candidatos, start=1)
        )
        peticion = PeticionLLM(
            sistema="",
            mensajes=(Mensaje.usuario(ORDENAR.rellenar(pregunta=pregunta[:500], pasajes=lista, maximo=self.devolver)),),
            esquema=ESQUEMA_ORDEN,
            esfuerzo=EsfuerzoDeRazonamiento.BAJO,
            max_tokens=400,
        )
        try:
            r = self.llm.generar(peticion)
            numeros = _Orden.model_validate_json(r.texto).relevantes
        except LLMException:
            logger.warning("Sin reordenar: el LLM no está disponible", exc_info=True)
            return None, None
        except ValidationError:  # strict lo garantiza; si aun así llega otra cosa, mejor el orden de RRF
            # Sin el texto: puede repetir la pregunta o los pasajes, y la pregunta puede llevar datos del hogar
            logger.warning("Reordenación no válida (%s caracteres): sigue el orden de RRF", len(r.texto))
            return None, r
        validos = [n for n in dict.fromkeys(numeros) if 1 <= n <= len(candidatos)]  # sin inventados ni repetidos
        return [candidatos[n - 1] for n in validos][: self.devolver], r
```

Cada paso está ahí porque el anterior falla de una forma concreta, y cada uno tiene su plan B:

| Paso | Si falla… |
|---|---|
| Reescribir (modelo pequeño) | Sin modelo: se busca con la pregunta tal cual |
| Buscar por palabras y por vectores | Sin *embeddings*: solo por palabras (`modo = "texto"`) |
| Fusionar (RRF) | — |
| Reordenar (modelo pequeño, JSON estricto) | Sin modelo o con una respuesta rara: el orden de RRF (al *log*, su longitud, no su texto: puede repetir la pregunta); los números inventados o repetidos, fuera |

### 5.2 Los *prompts*

Versionados como todos (módulo 96). El de reescribir le da al modelo **el vocabulario de la ayuda**; el de reordenar le pide los números de los pasajes que contestan, como mucho tres, o una lista vacía:

```python
# asistente/application/prompts/ayuda.py — los prompts de la búsqueda en la ayuda (módulo 100)
from asistente.domain.vo.plantilla_de_prompt import PlantillaDePrompt

# La pregunta del chat no es una buena búsqueda: "¿y eso cómo lo quito?" no tiene ni una palabra de la ayuda. El
# modelo pequeño la reescribe con las palabras con que la ayuda habla de la app
REESCRIBIR = PlantillaDePrompt(
    nombre="reescribir_busqueda",
    version="2026-10-30.1",
    texto="""\
Convierte la pregunta de una persona sobre la app de gastos domésticos Gastos en una búsqueda para su ayuda.
- Usa las palabras con que la ayuda habla de la app: movimiento, gasto, ingreso, cuenta, categoría, ticket, extracto, \
importar, presupuesto, informe, hogar, miembro, rol, invitación, verificación en dos pasos, passkey, sesión, asistente.
- Entre 3 y 10 palabras, sin signos ni explicaciones. Solo la búsqueda, en una línea.
Pregunta: {pregunta}""",
)

# El reranking: de los candidatos que dan las búsquedas, cuáles contestan de verdad la pregunta, en orden
ORDENAR = PlantillaDePrompt(
    nombre="ordenar_pasajes",
    version="2026-10-30.1",
    texto="""\
Pregunta de una persona sobre la app Gastos: {pregunta}

Pasajes de la ayuda de la app:
{pasajes}

¿Qué pasajes ayudan a contestar la pregunta? Devuelve sus números, del que mejor la contesta al que menos, como mucho \
{maximo}. Si ninguno la contesta, una lista vacía.""",
)
```

### 5.3 RRF

*Reciprocal Rank Fusion*: cada resultado suma 1/(k + posición) por cada lista en la que aparece. No mira las puntuaciones, solo las posiciones; k = 60, el del artículo original, suaviza la ventaja del primer puesto. Una docena de líneas, en el dominio, con su test:

```python
# asistente/domain/services/fusion_rrf.py — juntar varias búsquedas en un orden (módulo 100)
"""Reciprocal Rank Fusion (Cormack, Clarke y Büttcher, 2009). Cada búsqueda da un orden; cada resultado suma 1/(k +
posición) por cada búsqueda en la que aparece. No mira las puntuaciones (la similitud del coseno y ts_rank no son
comparables: escalas distintas), solo las posiciones: lo que aparece arriba en las dos, gana. k = 60 es el del
artículo: suaviza la ventaja del primer puesto."""

from collections.abc import Iterable, Sequence


def fusionar[T](ordenes: Iterable[Sequence[T]], clave=lambda x: x, k: int = 60) -> list[T]:
    puntos: dict = {}
    primero: dict = {}
    for orden in ordenes:
        for posicion, elemento in enumerate(orden, start=1):
            c = clave(elemento)
            puntos[c] = puntos.get(c, 0.0) + 1 / (k + posicion)
            primero.setdefault(c, elemento)
    return [primero[c] for c in sorted(puntos, key=lambda c: -puntos[c])]
```

Y la normalización sin tildes que comparten el índice y la consulta. La ñ se queda: "año" no es "ano".

```python
# asistente/domain/services/normalizar.py — un texto sin tildes ni mayúsculas, para buscar (módulo 100)
import unicodedata


def sin_tildes(texto: str) -> str:
    """«Común» y «comun» son la misma búsqueda; la ñ se queda (no es una tilde: «año» no es «ano»)."""
    texto = texto.lower().replace("ñ", "\0")
    sin = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return sin.replace("\0", "ñ")
```

---

## 6. La *tool* `buscar_ayuda`

La G de RAG la hace el agente de siempre: la *tool* solo trae los pasajes con su fuente, y la nota le dice al modelo que conteste **solo** con ellos y que cite la sección. Si no hay pasajes, que lo diga:

```python
# asistente/application/tools/buscar_ayuda_tool.py — "¿cómo se hace…?": la ayuda de la app (módulo 100)
from pydantic import BaseModel, ConfigDict, Field

from asistente.application.agent.contexto_pregunta import ContextoPregunta
from asistente.application.ayuda.buscador_de_ayuda import BuscadorDeAyuda
from asistente.application.tools.con_artefacto import ConArtefacto
from asistente.application.tools.tool import Tool
from asistente.domain.vo.ayuda_consultada import AyudaConsultada


class BuscarAyudaArgumentos(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pregunta: str = Field(
        min_length=3, max_length=300, description="La duda sobre la app, con las palabras de la persona."
    )


class BuscarAyudaTool(Tool):
    """La G de RAG la hace el agente de siempre: esta tool solo trae los pasajes, y el modelo contesta con ellos (y los
    cita). Solo en el chat: es ayuda de la INTERFAZ ("pulsa Generar en Informes"), que en la terminal no tiene sentido."""

    nombre = "buscar_ayuda"
    descripcion = (
        "Busca en la ayuda de la app cómo se hace algo en Gastos (importar un extracto, invitar a alguien, la "
        "verificación en dos pasos…). Para dudas sobre la app, no sobre los datos del hogar. Contesta con lo que diga "
        "y cita la sección."
    )
    Argumentos = BuscarAyudaArgumentos
    max_llamadas = 2

    def __init__(self, *, buscador: BuscadorDeAyuda):
        self.buscador = buscador

    def ejecutar(self, contexto: ContextoPregunta, args: BuscarAyudaArgumentos) -> ConArtefacto:
        r = self.buscador.buscar(args.pregunta)
        # Para fuera del modelo: las secciones encontradas y las llamadas al modelo auxiliar, que se pagan
        artefacto = AyudaConsultada(tuple(dict.fromkeys((p.fuente, p.titulo) for p in r.pasajes)), r.llamadas)
        if not r.pasajes:
            return ConArtefacto(
                {"pasajes": [], "nota": "La ayuda no dice nada de esto: dilo así, no lo inventes."}, artefacto
            )
        return ConArtefacto(
            {
                "pasajes": [{"fuente": p.fuente, "titulo": p.titulo, "texto": p.texto} for p in r.pasajes],
                "nota": "Contesta solo con lo que dicen estos pasajes y cita la sección (p. ej. «según la ayuda, Tickets»).",
            },
            artefacto,
        )
```

Solo en el chat: es ayuda de la **interfaz** ("pulsa Generar en Informes"), que en la terminal de `manage.py preguntar` no tiene sentido. Y una regla del catálogo (módulo 95) se mantiene: la descripción dice cuándo **no** usarla ("para dudas sobre la app, no sobre los datos del hogar").

### Lo que gasta, en el libro de cuentas

Cada búsqueda son dos llamadas al modelo pequeño (reescribir y reordenar), unos 1.270 *tokens*, que **no pasan por el agente**: `ContadorDeUso` (módulo 98) suma las respuestas del agente, y estas no lo son. Sin más, no estarían en el libro de cuentas ni en la cuota del hogar: el asistente tendría un camino gratis. Por eso la *tool* devuelve, además de lo que lee el modelo, un artefacto (`ConArtefacto`, módulo 97) con esas llamadas (y las secciones encontradas, que la interfaz puede enseñar: ejercicio 2):

```python
# asistente/domain/vo/ayuda_consultada.py — lo que deja buscar_ayuda fuera del modelo (módulo 100)
from dataclasses import dataclass

from asistente.domain.vo.respuesta_llm import RespuestaLLM


@dataclass(frozen=True, slots=True)
class AyudaConsultada:
    fuentes: tuple[tuple[str, str], ...]  # (documento#sección, título del documento): las secciones citadas
    llamadas: tuple[RespuestaLLM, ...] = ()  # las del modelo auxiliar (reescribir y ordenar): se pagan
```

Un tipo más de artefacto:

```diff
diff --git a/backend/asistente/domain/vo/artefacto.py b/backend/asistente/domain/vo/artefacto.py
--- a/backend/asistente/domain/vo/artefacto.py
+++ b/backend/asistente/domain/vo/artefacto.py
@@ -1,7 +1,9 @@
 # asistente/domain/vo/artefacto.py — lo que una tool produce para la interfaz, no para el modelo (módulo 97)
 from asistente.domain.vo.archivo_exportado import ArchivoExportado
+from asistente.domain.vo.ayuda_consultada import AyudaConsultada
 from asistente.domain.vo.grafico import Grafico
 from asistente.domain.vo.propuesta_preparada import PropuestaPreparada
 from asistente.domain.vo.recuerdo_guardado import RecuerdoGuardado
 
-Artefacto = Grafico | ArchivoExportado | PropuestaPreparada | RecuerdoGuardado  # el recuerdo: módulo 99
+# el recuerdo: módulo 99; la ayuda consultada: módulo 100
+Artefacto = Grafico | ArchivoExportado | PropuestaPreparada | RecuerdoGuardado | AyudaConsultada
```

El observador del chat no hace nada con él (no es ninguno de los que pinta); el contador sí. Lo suma aparte, en un sub-contador, para apuntarlo con su propio canal:

```diff
diff --git a/backend/asistente/application/chat/contador_de_uso.py b/backend/asistente/application/chat/contador_de_uso.py
--- a/backend/asistente/application/chat/contador_de_uso.py
+++ b/backend/asistente/application/chat/contador_de_uso.py
@@ -6,4 +6,5 @@ from asistente.application.ports.i_observador_agente import IObservadorAgente
 from asistente.application.ports.i_tarifas import ITarifas
 from asistente.domain.enums.canal_de_consumo import CanalDeConsumo
+from asistente.domain.vo.ayuda_consultada import AyudaConsultada
 from asistente.domain.vo.consumo import Consumo
 from asistente.domain.vo.respuesta_llm import RespuestaLLM
@@ -18,7 +19,9 @@ class ContadorDeUso(IObservadorAgente):
     Por modelo, porque con la reserva una pregunta puede pasar por dos y no cuestan lo mismo."""
 
-    def __init__(self, dentro: IObservadorAgente):
+    def __init__(self, dentro: IObservadorAgente, con_ayuda: bool = True):
         self.dentro = dentro
         self.usos: dict[str, Uso] = defaultdict(Uso)
+        # Módulo 100: lo que gasta buscar_ayuda con el modelo auxiliar, aparte (otro canal)
+        self.ayuda = ContadorDeUso(dentro, con_ayuda=False) if con_ayuda else None
 
     def sumar(self, respuesta: RespuestaLLM | None) -> None:
@@ -38,4 +41,7 @@ class ContadorDeUso(IObservadorAgente):
 
     def artefacto(self, artefacto):
+        if isinstance(artefacto, AyudaConsultada) and self.ayuda is not None:
+            for r in artefacto.llamadas:
+                self.ayuda.sumar(r)
         self.dentro.artefacto(artefacto)
 
```

`con_ayuda=False` en el de dentro: el sub-contador no necesita otro sub-contador. Y el canal, un valor nuevo del *enum* del 98, que el *use case* del chat apunta en el mismo `finally` que el del chat: también si la pregunta se cancela o falla, porque esas llamadas ya se han pagado:

```diff
diff --git a/backend/asistente/domain/enums/canal_de_consumo.py b/backend/asistente/domain/enums/canal_de_consumo.py
--- a/backend/asistente/domain/enums/canal_de_consumo.py
+++ b/backend/asistente/domain/enums/canal_de_consumo.py
@@ -9,2 +9,3 @@ class CanalDeConsumo(StrEnum):
     TITULO = "titulo"  # el título de una conversación nueva, con el modelo auxiliar
     RESUMEN = "resumen"  # módulo 99: resumir lo antiguo de una conversación larga, con el modelo auxiliar
+    AYUDA = "ayuda"  # módulo 100: reescribir y reordenar la búsqueda en la ayuda, con el modelo auxiliar
diff --git a/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py b/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
--- a/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
+++ b/backend/asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py
@@ -156,2 +156,3 @@ class ResponderPreguntaUseCase(IResponderPreguntaUseCase):
         finally:
             self._apuntar(contador, contexto, CanalDeConsumo.CHAT)
+            self._apuntar(contador.ayuda, contexto, CanalDeConsumo.AYUDA)  # módulo 100
```

Al ser un canal más, cuenta para las dos cuotas (los *tokens* de la persona y los dólares del hogar) y, si hiciste el ejercicio 1 del 98, sale aparte en `coste_asistente --por-canal`. `canal` es un `CharField` en el modelo (§5.1 del 98): sin migración.

El test, con el chat de los tests del 97 (`Chat`, con su `LLMFake`) y el índice en memoria: el modelo pide `buscar_ayuda`, el auxiliar reescribe (300 + 20 *tokens*) y reordena (1.500 + 30), y eso queda en su propia fila:

```python
# backend/asistente/tests/rag/test_ayuda_en_el_chat.py
"""Módulo 100: lo que gasta buscar_ayuda, en el libro de cuentas (canal «ayuda»)."""

import json

from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
from asistente.application.indexar_ayuda_use_case.indexar_ayuda_use_case import IndexarAyudaUseCase
from asistente.domain.vo.uso import Uso
from asistente.infrastructure.ayuda.fuente_de_ayuda_en_disco import FuenteDeAyudaEnDisco
from asistente.tests.application.use_cases.test_responder_pregunta import Chat, estructurada
from asistente.tests.fakes.llm_fake import LLMFake
from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake


def test_la_ayuda_se_paga_aparte():
    chat = Chat(
        [
            LLMFake.llamar("buscar_ayuda", pregunta="¿cómo subo un ticket?"),
            LLMFake.responder("Según la ayuda, en Tickets."),
            estructurada("Según la ayuda, en Tickets."),
        ]
    )
    IndexarAyudaUseCase(
        fuente=FuenteDeAyudaEnDisco(), indice=chat.mundo.indice_de_ayuda, embeddings=None, uow=UnidadDeTrabajoFake()
    ).ejecutar(IndexarAyudaInputDTO())
    chat.mundo.llm_de_ayuda = LLMFake(
        [
            LLMFake.responder("Sube la foto de un ticket", Uso(300, 20), modelo="openai/gpt-oss-20b"),
            LLMFake.responder(json.dumps({"relevantes": [1, 2]}), Uso(1500, 30), modelo="openai/gpt-oss-20b"),
        ]
    )
    chat.preguntar("¿Cómo subo un ticket?")

    ayuda = [c for c in chat.consumos.consumos if str(c.canal) == "ayuda"]
    assert [(c.modelo, c.uso) for c in ayuda] == [("openai/gpt-oss-20b", Uso(1800, 50))]  # aparte del chat
```

Para que el test pueda preparar el índice y el modelo auxiliar, el mundo de *fakes* (módulo 94) guarda los dos en atributos (`indice_de_ayuda`, vacío, y `llm_de_ayuda`, `None`) y la *tool* los usa:

```diff
diff --git a/backend/asistente/tests/fakes/mundo.py b/backend/asistente/tests/fakes/mundo.py
--- a/backend/asistente/tests/fakes/mundo.py
+++ b/backend/asistente/tests/fakes/mundo.py
@@ -86,2 +86,3 @@ class Mundo:
         self.recuerdos = RecuerdoRepositorioFake()
+        self.indice_de_ayuda, self.llm_de_ayuda = IndiceDeAyudaFake(), None
 
@@ -118,3 +119,5 @@ class Mundo:
             RecordarTool(recuerdos=self.recuerdos, reloj=reloj()),  # módulo 99
-            BuscarAyudaTool(buscador=BuscadorDeAyuda(indice=IndiceDeAyudaFake(), embeddings=None, llm=None)),  # 100
+            BuscarAyudaTool(  # módulo 100: el índice vacío y sin modelo, salvo que el test los prepare
+                buscador=BuscadorDeAyuda(indice=self.indice_de_ayuda, embeddings=None, llm=self.llm_de_ayuda)
+            ),
         ]
```

Y como la *tool* devuelve un `ConArtefacto`, el test de la *tool* (§10.2) lee lo que va al modelo en `para_el_modelo`.

---

## 7. Indexar

![Indexar: los .md de la ayuda se trocean por secciones; si la huella de un trozo (o su modelo) es nueva, se embebe con fastembed; todo va a la tabla del índice en PostgreSQL, con el vector (HNSW) y el tsvector generado (GIN)](img/100-indexar.svg)

Incremental y reconstruible. Cada trozo lleva la huella de su texto y el modelo de su vector: solo se vuelve a embeber lo que ha cambiado, o lo calculado con otro modelo. Con `reconstruir`, todo de cero (al cambiar de modelo). Y sin *embeddings*, se indexa igual, sin vectores: la búsqueda por texto funciona, y la próxima vez que estén, esos trozos se completan.

Primero, de dónde salen los documentos: otro *port*, con un *adapter* que lee los `.md` del repositorio:

```python
# asistente/application/ports/i_fuente_de_ayuda.py — de dónde sale la ayuda (módulo 100)
from abc import ABC, abstractmethod


class IFuenteDeAyuda(ABC):
    @abstractmethod
    def documentos(self) -> dict[str, str]:
        """{nombre: Markdown}: en Gastos, los .md de asistente/ayuda/ (versionados con el código)."""
```

```python
# asistente/infrastructure/ayuda/fuente_de_ayuda_en_disco.py — los .md de la ayuda, del repositorio (módulo 100)
from pathlib import Path

from asistente.application.ports.i_fuente_de_ayuda import IFuenteDeAyuda

CARPETA = Path(__file__).resolve().parents[2] / "ayuda"


class FuenteDeAyudaEnDisco(IFuenteDeAyuda):
    def __init__(self, carpeta: Path = CARPETA):
        self.carpeta = carpeta

    def documentos(self):
        return {f.stem: f.read_text(encoding="utf-8") for f in sorted(self.carpeta.glob("*.md")) if f.stem != "README"}
```

Y el *use case*:

```python
# asistente/application/indexar_ayuda_use_case/indexar_ayuda_use_case.py — el índice, al día (módulo 100)
"""Incremental: cada trozo lleva la huella de su texto y el modelo con que se calculó su vector. Solo se vuelve a
embeber lo que ha cambiado (o lo que se calculó con otro modelo): cambiar una coma de la ayuda no recalcula cien trozos.

Y reconstruible: con `reconstruir`, se borra todo y se calcula de cero. El índice es una copia: la verdad son los .md.

Si los embeddings no están, se indexa igual, sin vectores (para buscar por texto); la próxima vez que estén, esos
trozos cuentan como "calculados con otro modelo" y se completan."""

from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_output_dto import IndexarAyudaOutputDTO
from asistente.application.indexar_ayuda_use_case.i_indexar_ayuda_use_case import IIndexarAyudaUseCase
from asistente.application.ports.i_embeddings import IEmbeddings
from asistente.application.ports.i_fuente_de_ayuda import IFuenteDeAyuda
from asistente.domain.exceptions.embeddings_no_disponibles_exception import EmbeddingsNoDisponiblesException
from asistente.domain.repositories.i_indice_de_ayuda import IIndiceDeAyuda
from asistente.domain.services.trocear import trocear
from core.application.ports.i_unidad_de_trabajo import IUnidadDeTrabajo


class IndexarAyudaUseCase(IIndexarAyudaUseCase):
    def __init__(
        self, *, fuente: IFuenteDeAyuda, indice: IIndiceDeAyuda, embeddings: IEmbeddings | None, uow: IUnidadDeTrabajo
    ):
        self.fuente, self.indice, self.embeddings, self.uow = fuente, indice, embeddings, uow

    def ejecutar(self, entrada: IndexarAyudaInputDTO) -> IndexarAyudaOutputDTO:
        trozos = [t for nombre, md in sorted(self.fuente.documentos().items()) for t in trocear(nombre, md)]
        if len({t.clave for t in trozos}) != len(trozos):
            raise ValueError("Dos secciones con el mismo título en un documento: la clave de un trozo es su sección.")
        with self.uow:
            if entrada.reconstruir:
                self.indice.borrar(list(self.indice.huellas()))
            guardadas = self.indice.huellas()
            modelo = self._modelo()
            cambiados = [t for t in trozos if guardadas.get(t.clave) != (t.huella, modelo)]
            vectores = None
            if cambiados and modelo:
                try:
                    vectores = self.embeddings.documentos([t.para_indexar for t in cambiados])
                except EmbeddingsNoDisponiblesException:
                    modelo = ""  # se guardan sin vector: la búsqueda por texto funciona igual
            self.indice.guardar(cambiados, vectores, modelo)
            sobran = sorted(set(guardadas) - {t.clave for t in trozos})
            self.indice.borrar(sobran)
        return IndexarAyudaOutputDTO(len(trozos), len(cambiados), len(sobran), modelo)

    def _modelo(self) -> str:
        if self.embeddings is None:
            return ""
        try:
            return self.embeddings.modelo
        except EmbeddingsNoDisponiblesException:
            return ""
```

```python
# asistente/management/commands/indexar_ayuda.py — el índice de la ayuda, al día (módulo 100)
"""manage.py indexar_ayuda [--reconstruir] — después de cambiar un .md de asistente/ayuda/ (en el despliegue, tras
migrate). Incremental: solo recalcula lo que ha cambiado; --reconstruir, todo (al cambiar de modelo de embeddings)."""

from django.core.management.base import BaseCommand

from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
from asistente.infrastructure import container


class Command(BaseCommand):
    help = "Pone al día el índice de la ayuda del asistente (pgvector y búsqueda de texto)."

    def add_arguments(self, parser):
        parser.add_argument("--reconstruir", action="store_true", help="Borrar el índice y calcularlo de cero")

    def handle(self, *args, **o):
        r = container.indexar_ayuda().ejecutar(IndexarAyudaInputDTO(reconstruir=o["reconstruir"]))
        modelo = f"con {r.modelo}" if r.modelo else "SIN vectores (sin modelo de embeddings): solo búsqueda por texto"
        self.stdout.write(
            f"{r.trozos} trozos: {r.nuevos_o_cambiados} nuevos o cambiados, {r.borrados} borrados; {modelo}."
        )
```

Con la base de datos de desarrollo y sin modelo de *embeddings* (`ASISTENTE_EMBEDDINGS=` en tu `.env`, vacío: por defecto vale el nombre del modelo, y el comando lo descarga), dos veces:

```text
$ uv run python manage.py indexar_ayuda
42 trozos: 42 nuevos o cambiados, 0 borrados; SIN vectores (sin modelo de embeddings): solo búsqueda por texto.
$ uv run python manage.py indexar_ayuda      # otra vez: nada ha cambiado
42 trozos: 0 nuevos o cambiados, 0 borrados; SIN vectores (sin modelo de embeddings): solo búsqueda por texto.
```

42 trozos de 10 documentos; la segunda vez, ninguno cambiado. Con el modelo y sin red, la misma salida tras los ~40 s de reintentos de la descarga: el *fallback* también al indexar.

### Dónde se monta

Los ajustes, con el modelo por defecto y la carpeta donde se guarda:

```python
# backend/config/settings/base.py (extracto)
# Módulo 100: el modelo de embeddings de la búsqueda en la ayuda (fastembed, local). Vacío: sin vectores (solo
# búsqueda por texto). Se descarga la primera vez a la caché; en producción, al construir la imagen
ASISTENTE_EMBEDDINGS = env(
    "ASISTENTE_EMBEDDINGS", default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
ASISTENTE_EMBEDDINGS_CACHE = env("ASISTENTE_EMBEDDINGS_CACHE", default=str(BASE_DIR / ".cache" / "embeddings"))
```

En `config/settings/test.py` y `e2e.py`, `ASISTENTE_EMBEDDINGS = ""`: los tests prueban la aplicación, no un modelo de 240 MB.

El *container*: los *embeddings* solo si hay modelo; el chat usa el que haya en la caché, y solo el comando lo descarga:

```python
# backend/asistente/infrastructure/container.py (extracto)
# ── Módulo 100: la ayuda (RAG) ──
def embeddings(descargar: bool = False) -> IEmbeddings | None:
    """None si no hay modelo configurado (los tests, el E2E): la búsqueda va solo por texto. Solo los comandos
    descargan el modelo (`descargar`); el chat usa el que haya en la caché, o busca por texto."""
    if not settings.ASISTENTE_EMBEDDINGS:
        return None
    return EmbeddingsFastembed(
        modelo=settings.ASISTENTE_EMBEDDINGS, cache=settings.ASISTENTE_EMBEDDINGS_CACHE, descargar=descargar
    )


def buscador_de_ayuda(llm: ILLM | None = None) -> BuscadorDeAyuda:
    return BuscadorDeAyuda(indice=IndiceDeAyudaPG(), embeddings=embeddings(), llm=llm or llm_auxiliar())


def indexar_ayuda() -> IIndexarAyudaUseCase:
    return IndexarAyudaUseCase(
        fuente=FuenteDeAyudaEnDisco(),
        indice=IndiceDeAyudaPG(),
        embeddings=embeddings(descargar=True),  # el comando del despliegue: puede (y debe) traer el modelo
        uow=UnidadDeTrabajoDjango(),
    )
```

Y la *tool*, en el catálogo del chat (`tools(chat=True)`), no en el de consulta, por lo que dice el §6:

```python
# backend/asistente/infrastructure/container.py (extracto de tools())
        BuscarAyudaTool(buscador=buscador_de_ayuda()),  # módulo 100
```

---

## 8. Evaluar: cada paso, con números

### 8.1 Un conjunto de preguntas escritas con otras palabras

34 preguntas, cada una con la sección que la contesta. Escritas como las escribe la gente, **con otras palabras** que las de la ayuda: si solo valieran las mismas, bastaría con buscar texto. Al cambiar la ayuda, este archivo se revisa en el mismo *pull request*:

```yaml
# backend/asistente/tests/rag/preguntas_de_ayuda.yaml (extracto)
# Módulo 100: el conjunto de evaluación de la búsqueda en la ayuda. Cada pregunta, con el trozo que la contesta
# (archivo#sección). Escritas como las escribe la gente, con OTRAS palabras que las de la ayuda: si solo valieran las
# mismas palabras, bastaría con buscar texto. Al cambiar la ayuda, se revisa esto en el mismo pull request.
- pregunta: ¿cómo meto los movimientos de mi banco sin teclearlos uno a uno?
  esperado: importar-extractos#Qué archivos sirven
- pregunta: si subo dos veces el mismo extracto, ¿se me duplica todo?
  esperado: importar-extractos#Sin duplicados
- pregunta: ya había apuntado la compra a mano y luego me viene en el fichero del banco, ¿sale repetida?
  esperado: importar-extractos#Gastos que ya habías apuntado
- pregunta: ¿se puede subir el PDF que me da el banco?
  esperado: importar-extractos#Qué archivos sirven
```

Tres medidas, todas sobre **la posición** de la sección que contesta:

- **recall@k**: en cuántas preguntas sale entre las k primeras. recall@3 es lo que importa aquí: la *tool* devuelve tres.
- **MRR** (*mean reciprocal rank*): la media de 1/posición. 1 si siempre sale la primera; 0,5 si siempre sale la segunda.
- **"En los 8 candidatos"**: el techo de la reordenación. Lo que no está entre los candidatos, el reordenador no lo puede subir.

```python
# asistente/management/commands/evaluar_ayuda.py — ¿encuentra la búsqueda lo que contesta? (módulo 100)
"""manage.py evaluar_ayuda [--sin-llm] — con el conjunto de evaluación (tests/rag/preguntas_de_ayuda.yaml): para cada
configuración, en qué posición sale el trozo que contesta cada pregunta. recall@k: en cuántas está entre los k
primeros; MRR: la media de 1/posición (1 si siempre sale el primero).

Cada paso se mide por separado: texto solo, con vectores, con la búsqueda reescrita, con la reordenación. Un paso que
no mejora los números no se queda (cuesta: latencia y, los del modelo, tokens)."""

from pathlib import Path

import yaml
from django.core.management.base import BaseCommand

from asistente.application.ayuda.buscador_de_ayuda import BuscadorDeAyuda
from asistente.infrastructure import container
from asistente.infrastructure.database.repositories.indice_de_ayuda_pg import IndiceDeAyudaPG

PREGUNTAS = Path(__file__).resolve().parents[2] / "tests" / "rag" / "preguntas_de_ayuda.yaml"


def posicion(fuentes: list[str], esperado: str) -> int | None:
    fuentes = list(dict.fromkeys(fuentes))  # una sección partida en dos trozos cuenta una vez
    return fuentes.index(esperado) + 1 if esperado in fuentes else None


def metricas(posiciones: list[int | None], preguntas: list[dict]) -> dict:
    n = len(posiciones)
    return {
        "recall@1": sum(x == 1 for x in posiciones) / n,
        "recall@3": sum(x is not None and x <= 3 for x in posiciones) / n,
        "MRR": sum(1 / x for x in posiciones if x) / n,
        "recall@8": sum(x is not None for x in posiciones)
        / n,  # entre los candidatos: lo que la reordenación puede ver
        "fallos": [p["pregunta"] for p, x in zip(preguntas, posiciones, strict=True) if x is None or x > 3],
    }


def evaluar(buscador: BuscadorDeAyuda, preguntas: list[dict], con_llm: bool) -> list[tuple[str, dict]]:
    """Una búsqueda por pregunta. Con el modelo, de la MISMA búsqueda salen dos medidas: los candidatos (con la búsqueda
    reescrita, antes de reordenar) y el resultado final (reordenado). Así cada pregunta cuesta dos llamadas, no cuatro."""
    antes, despues, tokens, modo = [], [], 0, ""
    for p in preguntas:
        r = buscador.buscar(p["pregunta"], reescribir=con_llm, ordenar=con_llm)
        antes.append(posicion([x.fuente for x in r.candidatos], p["esperado"]))
        despues.append(posicion([x.fuente for x in r.pasajes], p["esperado"]))
        tokens += sum(ll.uso.total for ll in r.llamadas)
        modo = r.modo
    if not con_llm:
        return [(modo, {**metricas(antes, preguntas), "candidatos": True, "tokens": 0})]
    return [
        (f"{modo} + reescrita", {**metricas(antes, preguntas), "candidatos": True, "tokens": None}),
        (f"{modo} + reescrita + reordenada", {**metricas(despues, preguntas), "candidatos": False, "tokens": tokens}),
    ]


def tabla(filas: list[tuple[str, dict]]) -> str:
    lineas = []
    for nombre, m in filas:
        linea = f"{nombre:<34} recall@1 {m['recall@1']:.2f} · recall@3 {m['recall@3']:.2f} · MRR {m['MRR']:.2f}"
        if m["candidatos"]:  # lo que la reordenación tendría delante: si no está entre los 8, no lo puede subir
            linea += f" · en los 8 candidatos {m['recall@8']:.2f}"
        if m["tokens"] is not None:
            linea += f" · {m['tokens']} tokens"
        lineas += [linea, *(f"    fuera de los 3 primeros: {f}" for f in m["fallos"])]
    return "\n".join(lineas)


class Command(BaseCommand):
    help = "Mide la búsqueda en la ayuda con el conjunto de evaluación."

    def add_arguments(self, parser):
        parser.add_argument("--sin-llm", action="store_true", help="Sin reescribir ni reordenar (no gasta tokens)")

    def handle(self, *args, **o):
        preguntas = yaml.safe_load(PREGUNTAS.read_text())
        filas = evaluar(BuscadorDeAyuda(indice=IndiceDeAyudaPG(), embeddings=None, llm=None), preguntas, False)
        embeddings = container.embeddings(descargar=True)
        if embeddings is not None:
            filas += evaluar(
                BuscadorDeAyuda(indice=IndiceDeAyudaPG(), embeddings=embeddings, llm=None), preguntas, False
            )
        if not o["sin_llm"]:
            filas += evaluar(container.buscador_de_ayuda(), preguntas, True)
        self.stdout.write(
            f"{len(preguntas)} preguntas, {len(set(p['esperado'] for p in preguntas))} secciones distintas"
        )
        self.stdout.write(tabla(filas))
```

### 8.2 Los números

Con Groq de verdad (`gpt-oss-20b` para reescribir y reordenar), grabado en un *cassette* (`tests/rag/test_evaluar_ayuda_con_groq.py`), sin vectores (en los tests no hay modelo de *embeddings*, §10):

```text
texto                              recall@1 0.50 · recall@3 0.71 · MRR 0.62 · en los 8 candidatos 0.85 · 0 tokens
    fuera de los 3 primeros: ¿cómo meto los movimientos de mi banco sin teclearlos uno a uno?
    fuera de los 3 primeros: quiero que mi pareja pueda ver nuestras cuentas, ¿cómo la meto?
    fuera de los 3 primeros: mi hijo solo debería mirar, no tocar nada
    fuera de los 3 primeros: ¿pueden mis compañeros de piso leer lo que hablo con el asistente?
    fuera de los 3 primeros: quiero ponerme un tope de gasto para comer fuera
    fuera de los 3 primeros: ¿me avisáis cuando me paso de lo que quería gastar?
    fuera de los 3 primeros: no me fío solo de la contraseña, ¿hay algo más seguro?
    fuera de los 3 primeros: ¿cómo apunto lo que me ha costado la gasolina?
    fuera de los 3 primeros: ¿dónde busco un pago de Amazon de hace meses?
    fuera de los 3 primeros: quiero que el asistente se acuerde de que no cuento el alquiler
texto + reescrita                  recall@1 0.44 · recall@3 0.68 · MRR 0.60 · en los 8 candidatos 0.91
    fuera de los 3 primeros: ¿cómo meto los movimientos de mi banco sin teclearlos uno a uno?
    fuera de los 3 primeros: mi hijo solo debería mirar, no tocar nada
    fuera de los 3 primeros: ¿pueden mis compañeros de piso leer lo que hablo con el asistente?
    fuera de los 3 primeros: quiero ponerme un tope de gasto para comer fuera
    fuera de los 3 primeros: ¿me avisáis cuando me paso de lo que quería gastar?
    fuera de los 3 primeros: necesito sacar los gastos a una hoja de cálculo
    fuera de los 3 primeros: ¿dónde busco un pago de Amazon de hace meses?
    fuera de los 3 primeros: ¿por qué un gasto del día 31 por la noche me sale en ese mes?
    fuera de los 3 primeros: ¿el asistente me apunta cosas sin preguntarme?
    fuera de los 3 primeros: quiero que el asistente se acuerde de que no cuento el alquiler
    fuera de los 3 primeros: me dice que no puedo hacer más preguntas hoy
texto + reescrita + reordenada     recall@1 0.88 · recall@3 0.91 · MRR 0.90 · 43059 tokens
    fuera de los 3 primeros: ¿pueden mis compañeros de piso leer lo que hablo con el asistente?
    fuera de los 3 primeros: ¿me avisáis cuando me paso de lo que quería gastar?
    fuera de los 3 primeros: quiero que el asistente se acuerde de que no cuento el alquiler
```

Lo que dicen:

- **Solo texto**: la mitad de las veces, la primera es la buena; recall@3 0,71. Falla justo en lo que se esperaba: "meto los movimientos de mi banco", "mi pareja", "mi hijo solo debería mirar", "no me fío solo de la contraseña".
- **Con la búsqueda reescrita**, el orden **empeora** un poco (recall@3 0,68), pero la sección buena entra en los ocho candidatos más a menudo: de 0,85 a 0,91. La reescritura no sirve para ordenar; sirve para **traer** candidatos.
- **Reordenada**: recall@1 0,88, recall@3 0,91, MRR 0,90. Es el paso que más mejora, y el que más cuesta: 43.059 *tokens* del modelo pequeño para 34 preguntas (unos 1.270 por pregunta, las dos llamadas).
- **Lo que queda** (3 de 34): "¿pueden mis compañeros de piso leer lo que hablo con el asistente?", "¿me avisáis cuando me paso…?", "quiero que el asistente se acuerde de que no cuento el alquiler". Las tres preguntan por algo que la ayuda dice con palabras muy distintas, o en una sección que no lo tiene como tema principal: material para mejorar **la ayuda**, no la búsqueda.

Y los vectores, con el modelo de verdad (`paraphrase-multilingual-MiniLM-L12-v2`, en local) y sin el modelo de Groq (`--sin-llm`: no gasta ni un *token*). La fila `híbrida` es la búsqueda de texto y la de vectores fusionadas con RRF:

```text
$ uv run python manage.py evaluar_ayuda --sin-llm      # con el modelo de embeddings; sin Groq
34 preguntas, 30 secciones distintas
texto                              recall@1 0.50 · recall@3 0.71 · MRR 0.62 · en los 8 candidatos 0.85 · 0 tokens
    fuera de los 3 primeros: ¿cómo meto los movimientos de mi banco sin teclearlos uno a uno?
    fuera de los 3 primeros: quiero que mi pareja pueda ver nuestras cuentas, ¿cómo la meto?
    fuera de los 3 primeros: mi hijo solo debería mirar, no tocar nada
    fuera de los 3 primeros: ¿pueden mis compañeros de piso leer lo que hablo con el asistente?
    fuera de los 3 primeros: quiero ponerme un tope de gasto para comer fuera
    fuera de los 3 primeros: ¿me avisáis cuando me paso de lo que quería gastar?
    fuera de los 3 primeros: no me fío solo de la contraseña, ¿hay algo más seguro?
    fuera de los 3 primeros: ¿cómo apunto lo que me ha costado la gasolina?
    fuera de los 3 primeros: ¿dónde busco un pago de Amazon de hace meses?
    fuera de los 3 primeros: quiero que el asistente se acuerde de que no cuento el alquiler
híbrida                            recall@1 0.62 · recall@3 0.76 · MRR 0.69 · en los 8 candidatos 0.85 · 0 tokens
    fuera de los 3 primeros: ¿cómo meto los movimientos de mi banco sin teclearlos uno a uno?
    fuera de los 3 primeros: quiero que mi pareja pueda ver nuestras cuentas, ¿cómo la meto?
    fuera de los 3 primeros: mi hijo solo debería mirar, no tocar nada
    fuera de los 3 primeros: ¿pueden mis compañeros de piso leer lo que hablo con el asistente?
    fuera de los 3 primeros: quiero ponerme un tope de gasto para comer fuera
    fuera de los 3 primeros: ¿me avisáis cuando me paso de lo que quería gastar?
    fuera de los 3 primeros: ¿dónde busco un pago de Amazon de hace meses?
    fuera de los 3 primeros: quiero que el asistente se acuerde de que no cuento el alquiler
```

Lo que dicen:

- **La híbrida gana a la de texto, poco y gratis**: recall@1 de 0,50 a 0,62 (de 17 a 21 preguntas con la sección buena la primera), recall@3 de 0,71 a 0,76, MRR de 0,62 a 0,69. Sin *tokens* y en unos 10 ms por pregunta.
- **Arregla justo lo que se esperaba** del significado: "no me fío solo de la contraseña" (ni una palabra en común con "verificación en dos pasos") y "lo que me ha costado la gasolina" entran en los tres primeros. Y no pierde ninguna: las 8 que quedan fuera ya lo estaban con texto.
- **"En los 8 candidatos" no se mueve (0,85)**, y no porque traiga lo mismo: los vectores meten dos secciones que el texto no encontraba ("mis compañeros de piso", "no cuento el alquiler") y sacan dos que el texto tenía abajo ("los movimientos de mi banco", séptima; "un pago de Amazon", quinta). Para el modelo, ninguna de las dos está cerca de su sección (no salen entre sus ocho primeras), y RRF solo mira posiciones. Con números inventados para verlo (`k = 60`, posiciones desde 1): una sección que sale 7.ª por texto y no sale por vectores suma 1/(60+7) = 0,0149; otra que sale 9.ª por texto y 6.ª por vectores suma 1/69 + 1/66 = 0,0296, el doble, y la adelanta. Con unas cuantas así, la primera se queda fuera de los ocho. Es el precio de RRF: lo que encuentra una sola búsqueda, y abajo, lo adelanta lo que encuentran las dos. Es el "falla con nombres exactos" de los vectores (ver *Errores típicos*), y la razón de no quitar la búsqueda de texto.
- **Frente a la reordenación (recall@3 0,91 con unos 43.000 *tokens*)**, la híbrida se queda lejos: los vectores no sustituyen al modelo pequeño, le dan mejores candidatos sin coste. `manage.py evaluar_ayuda` sin `--sin-llm` mide las dos cosas juntas (dos llamadas a Groq por pregunta, como arriba). Esa fila, la de producción (híbrida, reescrita y reordenada), **no está medida** en este módulo: necesita el modelo de *embeddings* y Groq a la vez, y los tests no tienen el primero. Ejecútalo tú con tu clave para tenerla.

> 💡 **Un paso que no mejora los números, no se queda.** Es la regla que justifica cada pieza del buscador. La reescritura sola no lo cumpliría (empeora el orden); se queda porque alimenta a la reordenación (más candidatos buenos en los ocho: de 0,85 a 0,91). Reordenar **sin** reescribir no está medido: es la fila que diría si la reescritura paga sus *tokens*, y `BuscadorDeAyuda.buscar()` ya acepta `reescribir=False, ordenar=True`. Los vectores sí la cumplen por sí solos (+0,12 de recall@1), y no cuestan *tokens*.

---

## 9. El despliegue

PostgreSQL con pgvector en **todos** los entornos: la imagen `pgvector/pgvector:pg17` es `postgres:17` con la extensión, así que el volumen de datos sirve tal cual. En desarrollo (`compose.yaml`), en producción y en los dos *jobs* del CI con PostgreSQL:

```diff
diff --git a/compose.prod.yaml b/compose.prod.yaml
--- a/compose.prod.yaml
+++ b/compose.prod.yaml
@@ -53,5 +53,6 @@ services:
     <<: *backend
     environment: { OTEL_SERVICE_NAME: gastos-migrate }
-    command: ["python", "manage.py", "migrate", "--noinput"]
+    # módulo 100: y el índice de la ayuda al día (incremental: solo lo que ha cambiado en asistente/ayuda/)
+    command: ["sh", "-c", "python manage.py migrate --noinput && python manage.py indexar_ayuda"]
     restart: "no"
 
@@ -245,5 +246,5 @@ services:
 
   db:
-    image: postgres:17
+    image: pgvector/pgvector:pg17 # postgres:17 con pgvector (módulo 100); el volumen de datos sirve tal cual
     restart: unless-stopped
     environment:
```

El servicio `migrate` de producción, además de migrar, pone el índice al día (incremental: solo lo que ha cambiado en `asistente/ayuda/`). Y el modelo de *embeddings* va **dentro de la imagen**, descargado al construirla: el contenedor no depende de Hugging Face al arrancar, y una pregunta nunca lo descarga (§3). Por qué este modelo va en tu imagen y el de chat por API, en el §0:

```diff
diff --git a/backend/.dockerignore b/backend/.dockerignore
--- a/backend/.dockerignore
+++ b/backend/.dockerignore
@@ -13,2 +13,5 @@ staticfiles/
 htmlcov/
 .git
+# módulo 100: el modelo de embeddings de quien ha indexado en local (ASISTENTE_EMBEDDINGS_CACHE): la imagen
+# descarga el suyo al construirse
+.cache/
diff --git a/backend/Dockerfile b/backend/Dockerfile
--- a/backend/Dockerfile
+++ b/backend/Dockerfile
@@ -33,6 +33,17 @@ ENV PATH="/app/.venv/bin:$PATH" \
-# Por capas, de lo que menos cambia a lo que más: primero las dependencias (cientos de MB), al final el código
-# (unos MB). Una versión nueva solo construye y sube la última
+# Por capas, de lo que menos cambia a lo que más: las dependencias, el modelo y, al final, el código. Una versión
+# nueva solo construye y sube la capa del código (unos MB); las otras dos ya están en el registro y en la máquina.
 COPY --from=builder --chown=app:app /app/.venv /app/.venv
+
+# Módulo 100: el modelo de embeddings, DENTRO de la imagen (≈ 240 MB): el contenedor no lo descarga al arrancar ni
+# depende de Hugging Face en producción. Sin modelo (ASISTENTE_EMBEDDINGS vacío), la búsqueda en la ayuda va por texto
+# /tmp en tmpfs durante el paso: Hugging Face y onnxruntime escriben como root en XDG_CACHE_HOME (/tmp/.cache), y si
+# eso quedara en la imagen, el usuario app no podría crear ahí la caché de fontconfig (WeasyPrint)
+# El nombre del modelo, aquí y no en settings, porque esta capa va antes que el código: es el mismo que el valor
+# por defecto de ASISTENTE_EMBEDDINGS en settings, y en la imagen manda esta variable.
+ENV ASISTENTE_EMBEDDINGS=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
+    ASISTENTE_EMBEDDINGS_CACHE=/app/.cache/embeddings
+RUN --mount=type=tmpfs,target=/tmp python -c "import os; from fastembed import TextEmbedding; \
+TextEmbedding(model_name=os.environ['ASISTENTE_EMBEDDINGS'], cache_dir=os.environ['ASISTENTE_EMBEDDINGS_CACHE'])" \
+    && chown -R app:app /app/.cache
+
 COPY --chown=app:app . /app
```

El `.cache/` del `.dockerignore` no sobra: sin él, el modelo que `indexar_ayuda` descargó en tu máquina (241 MB) viaja en el contexto del `docker build` y acaba en la imagen, y la imagen lleva el modelo que tuvieras tú, no el que descarga al construirse.

Ni el `--mount=type=tmpfs,target=/tmp` del paso: al descargar el modelo, Hugging Face y onnxruntime escriben como `root` en `XDG_CACHE_HOME`, que en la imagen es `/tmp/.cache` (módulo 64). Si esa carpeta quedara en la imagen, sería de `root` y el usuario `app` no podría crear dentro la *cache* de fontconfig: cada `manage.py` y cada PDF de WeasyPrint sacarían `Fontconfig error: No writable cache directories`. Con `/tmp` en un tmpfs solo durante ese `RUN`, nada de eso llega a la imagen. Generar la *cache* de fuentes en el *build* (`fc-cache`) no lo arregla: Docker guarda las fechas de las carpetas sin los nanosegundos, fontconfig da esa *cache* por caducada y vuelve a escribir la suya.

Y el orden de las capas, de lo que menos cambia a lo que más: las dependencias, el modelo y, al final, el código. Una versión que solo cambia código construye y sube solo la última capa; las de las dependencias y el modelo ya están en el *registry* y en la VM. Por eso el nombre del modelo va en un `ENV` de la `Dockerfile` y no se lee de `settings`: esa capa va antes que el código, y si dependiera de él, cada cambio de código volvería a descargar y a subir el modelo.

La imagen, construida (`docker build -t gastos-backend backend`) y medida:

| Qué | Medido |
|---|---|
| Tamaño (capas sin comprimir) | 1,13 GB, de los que el modelo son 252 MB (su capa) |
| Lo que se sube al *registry* y se descarga al desplegar (comprimido) | 463 MiB |
| Descargar el modelo al construirla | 16 s |
| Arrancar sin red (`--network none`) hasta que `/health/live/` contesta | unos 5,5 s (el modelo no se carga al arrancar) |
| Cargar el modelo y el primer vector, sin red | 1,5 s |

Y sin salida a internet (una red de Docker `--internal`, con solo la base de datos), `manage.py evaluar_ayuda --sin-llm` dentro del contenedor da **la misma salida** que el §8.2: el modelo sale de la imagen y nada se descarga al ejecutar.

En los tests y los E2E no hay modelo (`ASISTENTE_EMBEDDINGS` vacío): se prueba la aplicación con un *fake* de *embeddings* y con la búsqueda por texto, no un modelo de 240 MB.

---

## 10. Los tests

### 10.1 Trocear, indexar y fusionar, sin base de datos

Con la ayuda de verdad (los `.md` del repositorio) y *fakes* del índice y de los *embeddings*:

```python
# backend/asistente/tests/rag/test_trocear_e_indexar.py (extracto)
def test_un_trozo_por_seccion_con_el_titulo_delante():
    trozos = trocear("tickets", MD)
    assert [t.clave for t in trozos] == ["tickets#Subir un ticket#1", "tickets#Cuándo hay que revisarlo#1"]
    assert trozos[0].para_indexar == "Tickets. Subir un ticket. Sube la foto."
    assert trozos[1].fuente == "tickets#Cuándo hay que revisarlo"


def test_una_seccion_larga_se_parte_por_parrafos():
    parrafos = "\n\n".join(f"Párrafo {n}. " + "x" * 500 for n in range(4))
    trozos = trocear("largo", f"## Sección\n\n{parrafos}\n")
    assert [t.parte for t in trozos] == [1, 2]
    assert all(len(t.texto) <= MAX_CARACTERES for t in trozos) and trozos[1].texto.startswith("Párrafo 2.")


def test_la_ayuda_de_verdad_se_trocea_sin_claves_repetidas():
    trozos = [t for nombre, md in FuenteDeAyudaEnDisco().documentos().items() for t in trocear(nombre, md)]
    assert len(trozos) >= 30 and len({t.clave for t in trozos}) == len(trozos)
    assert all(t.titulo != t.documento for t in trozos), "un .md sin cabecera"


def caso(docs, embeddings=None):
    indice = IndiceDeAyudaFake()
    uso = IndexarAyudaUseCase(fuente=Fuente(docs), indice=indice, embeddings=embeddings, uow=UnidadDeTrabajoFake())
    return uso, indice


def test_indexar_es_incremental():
    embeddings = EmbeddingsFake()
    docs = {"tickets": MD}
    uso, indice = caso(docs, embeddings)
    assert uso.ejecutar(IndexarAyudaInputDTO()).nuevos_o_cambiados == 2
    antes = embeddings.llamadas
    docs["tickets"] = MD.replace("Sube la foto.", "Sube la foto o el PDF.")
    r = uso.ejecutar(IndexarAyudaInputDTO())
    assert (r.nuevos_o_cambiados, r.borrados, embeddings.llamadas - antes) == (1, 0, 1)  # solo el que cambió
    docs["tickets"] = MD.split("## Cuándo")[0]
    assert uso.ejecutar(IndexarAyudaInputDTO()).borrados == 1


def test_otro_modelo_lo_recalcula_todo_y_sin_modelo_se_indexa_igual():
    docs = {"tickets": MD}
    sin, indice = caso(docs, EmbeddingsFake(caido=True))
    r = sin.ejecutar(IndexarAyudaInputDTO())
    assert (r.trozos, r.modelo) == (2, "") and all(m == "" for _, m in indice.huellas().values())
    con = IndexarAyudaUseCase(
        fuente=Fuente(docs), indice=indice, embeddings=EmbeddingsFake("otro"), uow=UnidadDeTrabajoFake()
    )
    assert con.ejecutar(IndexarAyudaInputDTO()).nuevos_o_cambiados == 2  # ahora sí tienen vector
    assert con.ejecutar(IndexarAyudaInputDTO(reconstruir=True)).nuevos_o_cambiados == 2
```

### 10.2 El buscador

Híbrido, el *fallback* por texto, la reescritura y la reordenación (con números inventados y repetidos que se descartan), una lista vacía cuando nada contesta y el orden de RRF si el modelo pequeño no está:

```python
# backend/asistente/tests/rag/test_buscador_de_ayuda.py
"""Módulo 100: el buscador con fakes: híbrido, el fallback por texto, la reescritura y la reordenación."""

import json
import logging

from asistente.application.ayuda.buscador_de_ayuda import BuscadorDeAyuda
from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
from asistente.application.indexar_ayuda_use_case.indexar_ayuda_use_case import IndexarAyudaUseCase
from asistente.application.tools.buscar_ayuda_tool import BuscarAyudaTool
from asistente.domain.exceptions.llm_no_disponible_exception import LLMNoDisponibleException
from asistente.infrastructure.ayuda.fuente_de_ayuda_en_disco import FuenteDeAyudaEnDisco
from asistente.tests.fakes.embeddings_fake import EmbeddingsFake
from asistente.tests.fakes.indice_de_ayuda_fake import IndiceDeAyudaFake
from asistente.tests.fakes.llm_fake import LLMFake
from asistente.tests.fakes.mundo import contexto
from core.tests.fakes.unidad_de_trabajo_fake import UnidadDeTrabajoFake


def indice(embeddings=None) -> IndiceDeAyudaFake:
    i = IndiceDeAyudaFake()
    uso = IndexarAyudaUseCase(fuente=FuenteDeAyudaEnDisco(), indice=i, embeddings=embeddings, uow=UnidadDeTrabajoFake())
    uso.ejecutar(IndexarAyudaInputDTO())
    return i


def test_los_vectores_encuentran_lo_que_no_comparte_palabras():
    embeddings = EmbeddingsFake()
    b = BuscadorDeAyuda(indice=indice(embeddings), embeddings=embeddings, llm=None)
    r = b.buscar("quiero meter lo del banco")  # "banco" ≈ "extracto" para el fake
    assert r.modo == "híbrida" and "importar-extractos" in {p.fuente.split("#")[0] for p in r.pasajes}


def test_sin_embeddings_sigue_por_texto():
    b = BuscadorDeAyuda(indice=indice(EmbeddingsFake()), embeddings=EmbeddingsFake(caido=True), llm=None)
    r = b.buscar("passkey huella")
    assert r.modo == "texto" and r.pasajes[0].fuente == "seguridad-de-la-cuenta#Passkeys"


def test_la_reescritura_busca_con_las_palabras_de_la_ayuda():
    llm = LLMFake([LLMFake.responder("invitaciones enlace correo"), LLMFake.responder('{"relevantes": [1]}')])
    b = BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm)
    r = b.buscar("quiero que mi pareja vea las cuentas")
    assert r.consulta == "invitaciones enlace correo"
    assert "miembros-y-roles#Invitaciones" in [c.fuente for c in r.candidatos]  # con "pareja" sola, no salía
    assert r.pasajes == r.candidatos[:1] and len(r.llamadas) == 2  # el reordenador dijo [1]
    assert "pareja" in llm.peticiones[0].mensajes[0].texto and llm.peticiones[1].esquema.nombre == "pasajes_relevantes"


def test_la_reordenacion_manda_y_descarta_numeros_inventados():
    llm = LLMFake([LLMFake.responder("x"), LLMFake.responder('{"relevantes": [3, 99, 3, 1]}')])
    b = BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm, devolver=3)
    r = b.buscar("informe pdf mes")
    assert [p.clave for p in r.pasajes] == [r.candidatos[2].clave, r.candidatos[0].clave]


def test_si_ninguno_contesta_no_devuelve_nada():
    llm = LLMFake([LLMFake.responder("x"), LLMFake.responder('{"relevantes": []}')])
    assert BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm).buscar("informe pdf").pasajes == ()


def test_una_reordenacion_que_no_es_json_sigue_con_rrf_y_no_va_al_log(caplog):
    llm = LLMFake([LLMFake.responder("x"), LLMFake.responder("Los pasajes sobre la psiquiatra de Ana: 1 y 2")])
    with caplog.at_level(logging.WARNING):
        r = BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm).buscar("informe pdf mes")
    assert r.pasajes == r.candidatos[:3]
    assert "Reordenación no válida (45 caracteres)" in caplog.text and "psiquiatra" not in caplog.text


def test_sin_modelo_auxiliar_el_orden_de_rrf():
    llm = LLMFake([LLMNoDisponibleException("429"), LLMNoDisponibleException("429")])
    r = BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm).buscar("informe pdf mes")
    assert r.consulta == "" and r.pasajes == r.candidatos[:3] and r.llamadas == ()


def test_la_tool_cita_la_fuente_o_dice_que_no_hay_nada():
    llm = LLMFake([LLMFake.responder("ticket foto"), LLMFake.responder('{"relevantes": [1]}')])
    tool = BuscarAyudaTool(buscador=BuscadorDeAyuda(indice=indice(), embeddings=None, llm=llm))
    r = tool.ejecutar(contexto(), tool.validar(json.dumps({"pregunta": "¿cómo subo una foto del ticket?"})))
    assert r.para_el_modelo["pasajes"][0]["fuente"].startswith("tickets#") and "cita" in r.para_el_modelo["nota"]
    vacio = BuscarAyudaTool(buscador=BuscadorDeAyuda(indice=IndiceDeAyudaFake(), embeddings=None, llm=None))
    assert vacio.ejecutar(contexto(), vacio.validar('{"pregunta": "¿y esto?"}')).para_el_modelo["pasajes"] == []
```

El `EmbeddingsFake` no es un modelo: cada palabra (sin tildes, con sus cinco primeras letras como raíz) suma en una posición del vector, y tres palabras "saben" un sinónimo escrito a mano ("banco" → "extracto", "pareja" → "invitacion", "huella" → "passkey"). Basta para probar que la búsqueda por vectores **se usa** y se fusiona; lo que no prueba es que un modelo de verdad entienda castellano (eso es el §8).

### 10.3 El índice, en PostgreSQL de verdad

pgvector con el coseno (y solo entre los vectores del mismo modelo), la búsqueda en castellano con raíces y sin tildes, y que los índices HNSW y GIN existen:

```python
# backend/asistente/tests/rag/test_indice_en_postgres.py
"""Módulo 100: el índice en PostgreSQL de verdad: pgvector (coseno, con el índice HNSW) y la búsqueda de texto en
castellano (raíces y sin tildes)."""

import pytest
from django.db import connection

from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
from asistente.application.indexar_ayuda_use_case.indexar_ayuda_use_case import IndexarAyudaUseCase
from asistente.infrastructure.ayuda.fuente_de_ayuda_en_disco import FuenteDeAyudaEnDisco
from asistente.infrastructure.database.repositories.indice_de_ayuda_pg import IndiceDeAyudaPG
from asistente.tests.fakes.embeddings_fake import EmbeddingsFake
from core.infrastructure.database.unidad_de_trabajo_django import UnidadDeTrabajoDjango

pytestmark = pytest.mark.django_db


@pytest.fixture
def indice():
    embeddings = EmbeddingsFake()
    IndexarAyudaUseCase(
        fuente=FuenteDeAyudaEnDisco(), indice=IndiceDeAyudaPG(), embeddings=embeddings, uow=UnidadDeTrabajoDjango()
    ).ejecutar(IndexarAyudaInputDTO())
    return IndiceDeAyudaPG(), embeddings


def test_texto_con_raices_y_sin_tildes(indice):
    pg, _ = indice
    fuentes = [p.fuente for p in pg.buscar_por_texto("IMPORTÉ el extracto dos veces", 3)]
    assert "importar-extractos#Sin duplicados" in fuentes  # "importé" → "import", y "veces" → "vec"
    assert pg.buscar_por_texto("¿cómo puedo?", 3) == []  # solo palabras vacías: nada que buscar


def test_vector_con_coseno_solo_del_mismo_modelo(indice):
    pg, embeddings = indice
    [primero, *_] = pg.buscar_por_vector(embeddings.consulta("passkey huella"), "fake-384", 3)
    assert primero.fuente == "seguridad-de-la-cuenta#Passkeys" and 0 < primero.puntuacion <= 1
    assert pg.buscar_por_vector(embeddings.consulta("passkey"), "otro-modelo", 3) == []


def test_los_indices_existen():
    with connection.cursor() as c:
        c.execute("select indexname, indexdef from pg_indexes where tablename = 'asistente_trozodeayuda'")
        indices = dict(c.fetchall())
    assert "USING hnsw (embedding vector_cosine_ops)" in indices["asistente_ayuda_vector"]
    assert "USING gin (busqueda)" in indices["asistente_ayuda_texto"]
```

### 10.4 El *adapter* de *embeddings*, sin red

Sin el modelo en la caché, falla al momento y no descarga nada:

```python
# backend/asistente/tests/rag/test_embeddings_fastembed.py
"""Módulo 100: el adapter de embeddings sin el modelo en la caché. El chat no lo descarga: falla al momento, y la
búsqueda sigue por texto (el fallback). Sin red: es justo lo que se prueba."""

import time

import pytest

from asistente.domain.exceptions.embeddings_no_disponibles_exception import EmbeddingsNoDisponiblesException
from asistente.infrastructure.embeddings.embeddings_fastembed import EmbeddingsFastembed

MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def test_sin_el_modelo_en_la_cache_falla_al_momento_sin_descargar(tmp_path):
    embeddings = EmbeddingsFastembed(modelo=MODELO, cache=str(tmp_path))  # descargar=False: lo del chat
    inicio = time.perf_counter()
    with pytest.raises(EmbeddingsNoDisponiblesException, match=MODELO):
        embeddings.consulta("¿cómo importo un extracto?")
    assert time.perf_counter() - inicio < 5  # descargando, sin red, serían ~40 s de reintentos
    assert not any(tmp_path.iterdir())  # y no ha bajado nada
```

### 10.5 E2E

El LLM falso de los E2E reconoce "ayuda:" y llama a `buscar_ayuda`; el índice lo crea `preparar_e2e` (por texto):

```typescript
// frontend/e2e/asistente.spec.ts (extracto)
test('una duda sobre la app: contesta con la ayuda (RAG) y la cita', async ({ page }) => {
  await abrirAsistente(page);
  await preguntar(page, 'ayuda: ¿cómo meto el extracto del banco?');
  const respuesta = page.getByRole('article', { name: 'Respuesta del asistente' }).last();
  await expect(respuesta).toContainText('Según la ayuda (Importar el extracto del banco)');
});
```

---

## 11. Las fronteras

Dos carpetas nuevas (`embeddings` y `ayuda`, la fuente en disco) y el repositorio del índice, como los demás: *adapters* de salida, protegidos. pydantic y fastembed no entran en el dominio: `trocear`, `fusionar` y `sin_tildes` son Python puro.

```diff
diff --git a/backend/pyproject.toml b/backend/pyproject.toml
--- a/backend/pyproject.toml
+++ b/backend/pyproject.toml
@@ -22,4 +22,5 @@ dependencies = [
     "djangorestframework-simplejwt>=5.5.1",
     "drf-spectacular>=0.30.0",
+    "fastembed>=0.9.1",
     "gunicorn>=26.2.0",
     "httpx>=0.28.1",
@@ -35,4 +36,5 @@ dependencies = [
     "opentelemetry-instrumentation-redis>=0.66b1",
     "opentelemetry-sdk>=1.45.1",
+    "pgvector>=0.5.1",
     "pillow>=13.0.0",
     "psycopg[binary,pool]>=3.3.6",
@@ -129,5 +131,5 @@ layers = [
     "(infrastructure.messaging) | (infrastructure.finanzas) | (infrastructure.hogares) | (infrastructure.tickets) | (infrastructure.externos) | (infrastructure.server) | (infrastructure.providers)", # adapters de salida: el publicador de eventos, el ACL hacia finanzas, lo que se enchufa en django-oauth-toolkit…
     "(infrastructure.cache) | (infrastructure.realtime)", # …la caché del dashboard, el aviso por WebSocket…
-    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
+    "(infrastructure.database) | (infrastructure.storage) | (infrastructure.auth) | (infrastructure.crypto) | (infrastructure.mfa) | (infrastructure.ocr) | (infrastructure.ia) | (infrastructure.lectores) | (infrastructure.pdf) | (infrastructure.i18n) | (infrastructure.llm) | (infrastructure.telemetria) | (infrastructure.tarifas) | (infrastructure.embeddings) | (infrastructure.ayuda) | (infrastructure.signals.finanzas_signals) | (infrastructure.signals.hogares_signals) | (infrastructure.signals.tickets_signals) | (infrastructure.signals.importaciones_signals) | (infrastructure.signals.informes_signals)", # …la base de datos, los servicios externos y las signals que la app ofrece
     "(application)", # use cases, sus DTOs y los ports de la aplicación
     "(domain)", # BOs, value objects, eventos, excepciones, read models e interfaces de los repositorios
@@ -447,7 +449,10 @@ protected_modules = [
     "asistente.infrastructure.database.repositories.conversacion_command_repository_orm",
     "asistente.infrastructure.database.repositories.grafico_fijado_command_repository_orm",
+    "asistente.infrastructure.database.repositories.indice_de_ayuda_pg",
     "asistente.infrastructure.database.repositories.plan_del_hogar_repository_orm",
     "asistente.infrastructure.database.repositories.propuesta_command_repository_orm",
     "asistente.infrastructure.database.repositories.recuerdo_command_repository_orm",
+    "asistente.infrastructure.ayuda",
+    "asistente.infrastructure.embeddings",
     "asistente.infrastructure.externos",
     "asistente.infrastructure.finanzas",
```

```text
Contracts: 30 kept, 0 broken.
```

---

## 12. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| El modelo contesta de memoria en vez de con la ayuda | La nota de la *tool*: "solo con lo que dicen estos pasajes" y citarlos | Medir la fidelidad de las respuestas, no solo la búsqueda (*evals*, 103) |
| Sin el modelo pequeño (caído o sin cuota) | El orden de RRF, siempre hasta tres pasajes: se pierde la abstención | La nota de la *tool* podría avisar "estos pasajes no están comprobados: si no contestan, dilo" |
| La ayuda no dice nada | Una lista vacía y "dilo así" | Las preguntas sin respuesta, medidas (ejercicio 3) |
| La búsqueda empeora sin que nadie lo note | El conjunto de evaluación y `evaluar_ayuda` | Ejecutarlo en el CI cuando cambie la ayuda |
| Los vectores no ayudan con nombres exactos | La búsqueda híbrida: el texto sigue ahí (medido en el §8.2) | Que la reordenación vea esas secciones: más candidatos, o un peso por búsqueda en RRF |
| El coste de reescribir y reordenar | El modelo pequeño; ~1.270 *tokens* por búsqueda, en el libro de cuentas con su canal (`ayuda`) y en las cuotas (§6) | — |
| Instrucciones dentro de la ayuda o de lo que se indexe | La ayuda la escribe el equipo y se revisa en el PR | Si un día se indexa contenido de terceros: *prompt injection* indirecta (102) |
| Cambiar de modelo de *embeddings* | El modelo en cada vector; `--reconstruir`; una migración si cambia la dimensión | — |
| El modelo no está | *Fallback* por texto, al momento | Que alguien se entere: un *warning* en el *log*; al indexar, `--exigir-vectores` (ejercicio 1); una métrica (98) |
| Muchos más documentos | HNSW y GIN | Con millones, un servicio de búsqueda dedicado; trocear con más cuidado |

Dos decisiones para defender en una revisión:

- **¿Por qué pgvector y no un *vector database* (Qdrant, Pinecone, Weaviate)?** Porque Gastos ya tiene PostgreSQL, con sus copias de seguridad, su despliegue y su monitorización, y la ayuda son unos cientos de trozos. pgvector con HNSW los busca en milisegundos, en la misma transacción que todo lo demás, y la búsqueda de texto ya estaba ahí. Un servicio aparte se justifica con muchos millones de vectores o necesidades que PostgreSQL no cubre.
- **¿Por qué un modelo de *embeddings* local y no una API?** Por las mismas razones que en el §3: sin clave, sin cuota, sin latencia de red ni coste por búsqueda, y sin mandar el texto de las preguntas a otro proveedor. El precio es memoria (el modelo, cargado en cada proceso) y una imagen más grande; con el *port*, cambiar a una API es otro *adapter* y un `--reconstruir`.

---

## 13. Lo que se comprobó

Todo con el código de los *commits* `100` y `100 ejercicios`, el 30 y el 31 de octubre de 2026:

- `uv run pytest`: los tests de *backend* en verde en el `100` y en `100 ejercicios` (1 se salta sin Kafka). `npx ng test`: **77** y **78**. Playwright: **29**.
- El ejercicio 1 (`indexar_ayuda --exigir-vectores`), con sus dos tests, sobre una copia del *commit* `100 ejercicios`.
- pgvector 0.8 en PostgreSQL 17: la extensión, la columna `vector(384)`, el índice HNSW con `vector_cosine_ops` y el GIN del `tsvector` generado, creados por la migración y comprobados por los tests.
- La evaluación con `gpt-oss-20b` en Groq (§8.2), grabada en su *cassette*.
- `indexar_ayuda` dos veces (42 trozos y después 0 cambiados), sin modelo y con el modelo sin poder descargarse (los ~40 s de reintentos de fastembed, y el *fallback*).
- `evaluar_ayuda --sin-llm` con `paraphrase-multilingual-MiniLM-L12-v2` (§8.2), la misma salida en el `100` y en el `107 ejercicios`.
- La imagen de Docker (§9): construida con el modelo dentro y ejecutada sin red; la evaluación dentro del contenedor, idéntica.
- `uv run lint-imports`: 30 contratos, ninguno roto. `makemigrations --check`: sin cambios (`0004_ayuda`).

---

## ✅ Resultado del módulo

El asistente contesta las dudas sobre la app con su ayuda: archivos Markdown versionados, troceados por secciones (con su título delante) e indexados en PostgreSQL por significado (pgvector, HNSW, un modelo de *embeddings* local detrás de `IEmbeddings`) y por palabras (la búsqueda de texto en castellano, sin tildes, con GIN). La búsqueda reescribe la pregunta con el modelo pequeño, busca de las dos formas, fusiona con RRF y reordena los candidatos con el modelo pequeño; sin *embeddings*, busca por texto, y una pregunta nunca descarga el modelo. El índice es incremental y se reconstruye desde los `.md`, y cada paso está medido con 34 preguntas escritas con otras palabras: recall@3 de 0,71 a 0,91 con la reescritura y la reordenación, y de 0,71 a 0,76 con la búsqueda híbrida, sin *tokens*.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| Trocear cada N caracteres | Trozos que parten una explicación y no se entienden solos | Por secciones; las largas, por párrafos |
| Embeber el trozo sin su contexto | "Puedes subir el mismo dos veces…" no se encuentra al buscar extractos | El título del documento y de la sección delante |
| Solo vectores | Falla con nombres exactos, siglas, códigos | Híbrida: vectores y texto |
| Solo texto | Falla con sinónimos y paráfrasis ("meter lo del banco") | Híbrida, y reescribir la pregunta |
| Sumar puntuaciones de búsquedas distintas | Gana la que tiene números más grandes, no la mejor | RRF: solo posiciones |
| AND entre las palabras de la pregunta | Casi nunca sale nada | OR, y `ts_rank` para ordenar |
| Comparar vectores de modelos distintos | Resultados sin sentido tras cambiar de modelo | El modelo en cada vector, y `--reconstruir` |
| Descargar el modelo al primer uso en producción | La primera pregunta tarda 40 s, o falla sin red | En la imagen; en la *request*, solo lo que está en la caché |
| Que la búsqueda falle si falla el modelo | Un error en vez de una respuesta peor | El *fallback* por texto |
| Devolver siempre algo | Un pasaje que "se parece" acaba citado como respuesta | Reordenar con "si ninguno contesta, lista vacía"; medirlo (ejercicio 3) |
| No medir | Añadir pasos que cuestan y no ayudan (o empeoran) | Un conjunto de evaluación y recall@k/MRR por paso |
| Evaluar con preguntas que copian la ayuda | Números perfectos que no se parecen a la realidad | Preguntas escritas con otras palabras |
| Un servicio de vectores para unos cientos de trozos | Otro despliegue, otras copias, otra cosa que vigilar | pgvector en el PostgreSQL de siempre |

## 🏋️ Ejercicios

Las soluciones de los ejercicios 2 y 3 están en el *commit* `100 ejercicios`; la del 1 es la de este texto.

### 1. Un índice sin vectores, como error

**Enunciado.** `indexar_ayuda` sin modelo de *embeddings* indexa igual, solo para buscar por texto (§7): es lo correcto en desarrollo y en los tests. En el despliegue, en cambio, el modelo va dentro de la imagen (§9), y si no está es que la imagen está mal: la ayuda iría peor sin que nadie se entere. Añade `--exigir-vectores`: indexa igual, pero acaba con error si lo ha hecho sin modelo.

**Solución.** El *use case* ya lo dice: `IndexarAyudaOutputDTO.modelo` vale `""` si se ha indexado sin vectores. Basta con mirarlo en el comando, **después** de indexar (el índice queda al día y la búsqueda por texto funciona; el error es para quien despliega):

```diff
diff --git a/backend/asistente/management/commands/indexar_ayuda.py b/backend/asistente/management/commands/indexar_ayuda.py
--- a/backend/asistente/management/commands/indexar_ayuda.py
+++ b/backend/asistente/management/commands/indexar_ayuda.py
@@ -1,8 +1,9 @@
 # asistente/management/commands/indexar_ayuda.py — el índice de la ayuda, al día (módulo 100)
-"""manage.py indexar_ayuda [--reconstruir] — después de cambiar un .md de asistente/ayuda/ (en el despliegue, tras
-migrate). Incremental: solo recalcula lo que ha cambiado; --reconstruir, todo (al cambiar de modelo de embeddings)."""
+"""manage.py indexar_ayuda [--reconstruir] [--exigir-vectores] — después de cambiar un .md de asistente/ayuda/ (en el
+despliegue, tras migrate). Incremental: solo recalcula lo que ha cambiado; --reconstruir, todo (al cambiar de modelo de
+embeddings); --exigir-vectores, un error si se ha indexado sin modelo (ejercicio 1)."""
 
-from django.core.management.base import BaseCommand
+from django.core.management.base import BaseCommand, CommandError
 
 from asistente.application.indexar_ayuda_use_case.dtos.indexar_ayuda_input_dto import IndexarAyudaInputDTO
 from asistente.infrastructure import container
@@ -13,6 +14,9 @@ class Command(BaseCommand):
 
     def add_arguments(self, parser):
         parser.add_argument("--reconstruir", action="store_true", help="Borrar el índice y calcularlo de cero")
+        parser.add_argument(
+            "--exigir-vectores", action="store_true", help="Error si no hay modelo de embeddings (ejercicio 1)"
+        )
 
     def handle(self, *args, **o):
         r = container.indexar_ayuda().ejecutar(IndexarAyudaInputDTO(reconstruir=o["reconstruir"]))
@@ -20,3 +24,5 @@ class Command(BaseCommand):
         self.stdout.write(
             f"{r.trozos} trozos: {r.nuevos_o_cambiados} nuevos o cambiados, {r.borrados} borrados; {modelo}."
         )
+        if o["exigir_vectores"] and not r.modelo:  # indexado igual (la búsqueda por texto funciona), pero se avisa
+            raise CommandError("Indexado sin vectores: el modelo de embeddings no está (¿ASISTENTE_EMBEDDINGS_CACHE?).")
```

Sin modelo, con la base de datos de desarrollo:

```text
$ ASISTENTE_EMBEDDINGS= uv run python manage.py indexar_ayuda --exigir-vectores; echo "código $?"
42 trozos: 42 nuevos o cambiados, 0 borrados; SIN vectores (sin modelo de embeddings): solo búsqueda por texto.
CommandError: Indexado sin vectores: el modelo de embeddings no está (¿ASISTENTE_EMBEDDINGS_CACHE?).
código 1
```

Dónde usarlo: donde un índice sin vectores es un fallo, no un modo. Por ejemplo, en el servicio `migrate` de `compose.prod.yaml` (§9): como los demás servicios esperan a que termine bien (`condition: service_completed_successfully`), una imagen sin el modelo no llega a arrancar. Es una decisión, no una regla: prefiere el despliegue parado a la ayuda peor. Si prefieres lo contrario, déjalo como está y vigila el *warning* del *log*.

Los tests, uno sin modelo (falla, pero el índice está al día) y otro con el *fake* de *embeddings* del §10:

```python
# backend/asistente/tests/rag/test_indexar_ayuda_ejercicio.py
"""Módulo 100, ejercicio 1: indexar_ayuda --exigir-vectores, un error si se ha indexado sin modelo de embeddings."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from asistente.infrastructure import container
from asistente.infrastructure.database.repositories.indice_de_ayuda_pg import IndiceDeAyudaPG
from asistente.tests.fakes.embeddings_fake import EmbeddingsFake

pytestmark = pytest.mark.django_db


def test_sin_modelo_indexa_igual_pero_falla():
    with pytest.raises(CommandError, match="sin vectores"):
        call_command("indexar_ayuda", "--exigir-vectores", stdout=StringIO())
    assert IndiceDeAyudaPG().huellas()  # el índice está al día: la búsqueda por texto funciona


def test_con_modelo_no_falla(monkeypatch):
    monkeypatch.setattr(container, "embeddings", lambda descargar=False: EmbeddingsFake())
    salida = StringIO()
    call_command("indexar_ayuda", "--exigir-vectores", stdout=salida)
    assert "con fake-384" in salida.getvalue()
```

### 2. Las fuentes, en el chat

**Enunciado.** La respuesta cita la ayuda en su texto, si el modelo hace caso. Enseña debajo de la respuesta, siempre, qué secciones se consultaron: "Según la ayuda: Importar el extracto del banco › Qué archivos sirven".

**Solución.** Un evento más en el *stream* (`fuentes`), sin repetir las ya enviadas, y en el mensaje:

```diff
diff --git a/backend/asistente/application/chat/observador_del_chat.py b/backend/asistente/application/chat/observador_del_chat.py
--- a/backend/asistente/application/chat/observador_del_chat.py
+++ b/backend/asistente/application/chat/observador_del_chat.py
@@ -10,4 +10,5 @@ from asistente.application.ports.i_observador_agente import IObservadorAgente
 from asistente.domain.exceptions.pregunta_cancelada_exception import PreguntaCanceladaException
 from asistente.domain.vo.archivo_exportado import ArchivoExportado
+from asistente.domain.vo.ayuda_consultada import AyudaConsultada
 from asistente.domain.vo.grafico import Grafico
 from asistente.domain.vo.propuesta_preparada import PropuestaPreparada
@@ -35,4 +36,5 @@ class ObservadorDelChat(IObservadorAgente):
         self.propuestas: list[dict] = []
         self.recuerdos: list[dict] = []  # módulo 99
+        self.fuentes: list[dict] = []  # ejercicio 2 del 100
 
     def comprobar(self) -> None:
@@ -65,4 +67,11 @@ class ObservadorDelChat(IObservadorAgente):
             self.archivos.append(datos)
             self.emisor.emitir("archivo", {**datos, "url": self.almacen.url(artefacto.ruta)})
+        elif isinstance(artefacto, AyudaConsultada):  # ejercicio 2 del 100: las secciones de la ayuda, citadas
+            nuevas = [
+                {"fuente": f, "titulo": t} for f, t in artefacto.fuentes if f not in {x["fuente"] for x in self.fuentes}
+            ]
+            if nuevas:
+                self.fuentes.extend(nuevas)
+                self.emisor.emitir("fuentes", {"fuentes": nuevas})
         elif isinstance(artefacto, RecuerdoGuardado):  # módulo 99: "lo recordaré", con su botón de olvidar
             datos = {"id": artefacto.id, "texto": artefacto.texto}
diff --git a/frontend/src/app/features/asistente/components/mensaje/mensaje.html b/frontend/src/app/features/asistente/components/mensaje/mensaje.html
--- a/frontend/src/app/features/asistente/components/mensaje/mensaje.html
+++ b/frontend/src/app/features/asistente/components/mensaje/mensaje.html
@@ -46,4 +46,13 @@
     />
   }
+  @if (m.datos.fuentes?.length) {
+    <p class="m-0 flex flex-wrap items-center gap-1 text-sm text-texto-suave" aria-label="Fuentes">
+      <mat-icon class="!h-4 !w-4 !text-base" aria-hidden="true">menu_book</mat-icon>
+      Según la ayuda:
+      @for (f of m.datos.fuentes; track f.fuente; let ultima = $last) {
+        <span>{{ f.titulo }} › {{ seccion(f.fuente) }}{{ ultima ? '' : ';' }}</span>
+      }
+    </p>
+  }
   @for (r of m.datos.recuerdos ?? []; track r.id) {
     <p class="m-0 flex items-center gap-1 text-sm text-texto-suave" role="note">
```

El artefacto ya lleva las secciones (`AyudaConsultada.fuentes`, §6); faltaba que el observador las emitiera. Para que se guarden con la respuesta (y se vuelvan a ver al abrir la conversación), van en sus datos, como los recuerdos del 99:

```python
# asistente/application/responder_pregunta_use_case/responder_pregunta_use_case.py (extracto de _datos)
            "recuerdos": observador.recuerdos,
            "fuentes": observador.fuentes,  # ejercicio 2 del 100
```

En la interfaz, el tipo, el evento y el *store*, que las va sumando a la respuesta que está llegando:

```diff
diff --git a/frontend/src/app/features/asistente/interfaces/asistente.models.ts b/frontend/src/app/features/asistente/interfaces/asistente.models.ts
--- a/frontend/src/app/features/asistente/interfaces/asistente.models.ts
+++ b/frontend/src/app/features/asistente/interfaces/asistente.models.ts
@@ -30,2 +30,8 @@ export interface RecuerdoDelChat {
 
+/** Ejercicio 2 del 100: una sección de la ayuda que el asistente ha usado para contestar. */
+export interface FuenteDeAyuda {
+  fuente: string; // documento#sección
+  titulo: string; // el del documento
+}
+
 export interface PropuestaDelChat {
@@ -42,4 +48,5 @@ export interface DatosDelMensaje {
   propuestas?: PropuestaDelChat[];
   recuerdos?: RecuerdoDelChat[];
+  fuentes?: FuenteDeAyuda[];
   seguimiento?: string[];
 }
@@ -66,4 +73,5 @@ export type EventoChat =
   | ({ evento: 'propuesta' } & PropuestaDelChat)
   | ({ evento: 'recuerdo' } & RecuerdoDelChat)
+  | { evento: 'fuentes'; fuentes: FuenteDeAyuda[] }
   | { evento: 'titulo'; titulo: string }
   | ({ evento: 'fin'; mensaje: number; texto: string } & DatosDelMensaje)
diff --git a/frontend/src/app/features/asistente/services/chat-store.ts b/frontend/src/app/features/asistente/services/chat-store.ts
--- a/frontend/src/app/features/asistente/services/chat-store.ts
+++ b/frontend/src/app/features/asistente/services/chat-store.ts
@@ -112,4 +112,8 @@ export const ChatStore = signalStore(
           }));
         }
+        case 'fuentes':
+          return patchState(store, (s) => ({
+            datos: { ...s.datos, fuentes: [...(s.datos.fuentes ?? []), ...ev.fuentes] },
+          }));
         case 'titulo':
           return patchState(store, { titulo: ev.titulo });
```

Y el test del §6 comprueba también el evento y lo guardado:

```diff
diff --git a/backend/asistente/tests/rag/test_ayuda_en_el_chat.py b/backend/asistente/tests/rag/test_ayuda_en_el_chat.py
--- a/backend/asistente/tests/rag/test_ayuda_en_el_chat.py
+++ b/backend/asistente/tests/rag/test_ayuda_en_el_chat.py
@@ -31,4 +31,7 @@ def test_la_ayuda_se_paga_aparte():
     chat.preguntar("¿Cómo subo un ticket?")
 
+    [datos] = [d for t, d in chat.emisor.eventos if t == "fuentes"]  # ejercicio 2
+    assert len(datos["fuentes"]) == 2 and all(f["titulo"] for f in datos["fuentes"])
+    assert chat.conversaciones.visibles(chat.conversacion.id)[-1].datos["fuentes"] == datos["fuentes"]
     ayuda = [c for c in chat.consumos.consumos if str(c.canal) == "ayuda"]
     assert [(c.modelo, c.uso) for c in ayuda] == [("openai/gpt-oss-20b", Uso(1800, 50))]  # aparte del chat
```

`seccion()` está en el componente:

```typescript
// frontend/src/app/features/asistente/components/mensaje/mensaje.ts (extracto)
  /** «tickets#Subir un ticket» → «Subir un ticket» (ejercicio 2 del 100). */
  protected seccion(fuente: string): string {
    return fuente.split('#')[1] ?? fuente;
  }
```

### 3. Las preguntas que la ayuda no contesta

**Enunciado.** Medir lo que se encuentra no basta: también hay que medir que **no** se devuelve nada cuando la ayuda no dice nada. Un pasaje que "se parece" lleva a una respuesta inventada con apariencia de cita. Escribe cinco preguntas razonables que la ayuda no contesta y mide en cuántas no sale ningún pasaje.

**Solución.** Un segundo conjunto, y una función en `evaluar_ayuda`:

```yaml
# backend/asistente/tests/rag/preguntas_sin_respuesta.yaml
# Módulo 100, ejercicio 3: preguntas que la ayuda NO contesta. Lo correcto es no devolver nada (y que el asistente
# diga "la ayuda no dice nada de eso"): un pasaje que "se parece" lleva a una respuesta inventada con apariencia de cita.
- ¿hay una app de Gastos para el Apple Watch?
- ¿cuánto cuesta el plan plus al mes?
- ¿puedo pagar los recibos de la luz desde Gastos?
- quiero repartir la cena entre cuatro y saber quién le debe a quién
- ¿cómo pido la factura de mi suscripción?
```

```diff
diff --git a/backend/asistente/management/commands/evaluar_ayuda.py b/backend/asistente/management/commands/evaluar_ayuda.py
--- a/backend/asistente/management/commands/evaluar_ayuda.py
+++ b/backend/asistente/management/commands/evaluar_ayuda.py
@@ -17,4 +17,5 @@ from asistente.infrastructure.database.repositories.indice_de_ayuda_pg import In
 
 PREGUNTAS = Path(__file__).resolve().parents[2] / "tests" / "rag" / "preguntas_de_ayuda.yaml"
+SIN_RESPUESTA = PREGUNTAS.with_name("preguntas_sin_respuesta.yaml")  # ejercicio 3
 
 
@@ -66,4 +67,15 @@ def tabla(filas: list[tuple[str, dict]]) -> str:
 
 
+def abstenciones(buscador: BuscadorDeAyuda, preguntas: list[str]) -> str:
+    """Ejercicio 3: de las preguntas que la ayuda no contesta, en cuántas no devuelve nada (lo correcto)."""
+    lineas, vacias = [], 0
+    for pregunta in preguntas:
+        r = buscador.buscar(pregunta)
+        vacias += not r.pasajes
+        devuelto = ", ".join(p.fuente for p in r.pasajes) or "nada"
+        lineas.append(f"    {pregunta} → {devuelto}")
+    return "\n".join([f"sin respuesta en la ayuda: {vacias} de {len(preguntas)} sin pasajes", *lineas])
+
+
 class Command(BaseCommand):
     help = "Mide la búsqueda en la ayuda con el conjunto de evaluación."
@@ -94,3 +106,5 @@ class Command(BaseCommand):
             f"{len(preguntas)} preguntas, {len(set(p['esperado'] for p in preguntas))} secciones distintas"
         )
         self.stdout.write(tabla(filas))
+        if not o["sin_llm"]:  # ejercicio 3: las que la ayuda no contesta, con la misma búsqueda que el chat
+            self.stdout.write(abstenciones(container.buscador_de_ayuda(), yaml.safe_load(SIN_RESPUESTA.read_text())))
```

Con `gpt-oss-20b` en Groq, grabado en su *cassette*:

```text
sin respuesta en la ayuda: 5 de 5 sin pasajes
    ¿hay una app de Gastos para el Apple Watch? → nada
    ¿cuánto cuesta el plan plus al mes? → nada
    ¿puedo pagar los recibos de la luz desde Gastos? → nada
    quiero repartir la cena entre cuatro y saber quién le debe a quién → nada
    ¿cómo pido la factura de mi suscripción? → nada
```

Cinco de cinco sin pasajes. La búsqueda por texto **sí** trae candidatos para todas (entre dos y ocho: "Gastos", "mes", "plan" o "cena" aparecen en algún sitio de la ayuda), pero la reordenación devuelve la lista vacía: es el "si ninguno la contesta, una lista vacía" del *prompt*, medido. Sin reordenar, la *tool* habría devuelto los tres primeros candidatos de RRF: para "¿cuánto cuesta el plan plus?", la sección "Límites" del asistente, que habla de cuotas pero no de precios. Justo el pasaje que "se parece".

## 🎤 Preguntas de entrevista

<details>
<summary>"Walk me through a RAG pipeline you've built." (Explica un pipeline de RAG que hayas construido.)</summary>

**In English:** Help docs as versioned Markdown, chunked by section with the document and section titles prepended so each chunk stands alone, indexed incrementally in Postgres: pgvector with an HNSW index for embeddings from a small local multilingual model behind a port, and Postgres full-text search for keywords. At query time a small model rewrites the question into the docs' vocabulary, I run keyword and vector search with both the original and the rewritten query, fuse the lists with reciprocal rank fusion, and a small model reranks the top eight and can return none. The agent gets up to three passages with their source, answers only from them and cites them. Each step is justified by an evaluation set of paraphrased questions with recall@k and MRR, plus a set of unanswerable questions.

**En castellano:** el buscador de cuatro pasos y los números del §8.
</details>

<details>
<summary>"How do you evaluate retrieval?" (¿Cómo evalúas la recuperación?)</summary>

**In English:** With a labelled set: realistic questions written in users' words, not copied from the docs, each with the chunk that answers it. I measure recall@k for the k I actually pass to the model, MRR for ranking quality, and the recall of the candidate pool, which is the ceiling for any reranker. I measure every step separately and drop steps that don't improve the numbers for what they cost. And I measure abstention: questions the docs don't answer should return nothing.

**En castellano:** `evaluar_ayuda`, `preguntas_de_ayuda.yaml` y `preguntas_sin_respuesta.yaml`.
</details>

<details>
<summary>"pgvector or a dedicated vector database?" (¿pgvector o una base de datos vectorial?)</summary>

**In English:** If you already run Postgres and you have up to a few million vectors, pgvector with HNSW is usually enough: one system to back up, secure and monitor, transactional consistency with the rest of your data, and full-text search in the same query engine for hybrid search. A dedicated vector database earns its place at much larger scale, with very high query rates, or when you need features like advanced filtering at that scale or multi-tenancy at the index level.

**En castellano:** la primera decisión del §12.
</details>

<details>
<summary>"What is reranking and when is it worth it?" (¿Qué es el reranking y cuándo compensa?)</summary>

**In English:** A second, more expensive pass over the top candidates from a cheap first-stage retrieval: a cross-encoder or an LLM looks at the question and each passage together and reorders them, and can discard the irrelevant ones. It's worth it when the first stage gets the right answer into the candidate pool but not to the top. That's measurable: compare recall@k before and after, and look at the candidate-pool recall. Here, query rewriting plus reranking moved recall@1 from 0.5 to 0.88 (without vectors) for roughly 1,300 small-model tokens per query; reranking alone wasn't measured.

**En castellano:** el paso 4 del buscador y su fila en el §8.2.
</details>

<details>
<summary>"Why not put the whole documentation in the prompt?" (¿Por qué no meter toda la documentación en el prompt?)</summary>

**In English:** Because it's paid on every call, counts against rate limits and grows with the docs, while only a small fraction of questions need it. Models also attend worse to information buried in a long context. Retrieval sends a few relevant passages only when the question is about the app, and the sources make the answer checkable. With a tiny, stable doc set, prompt caching can make the "everything in context" approach viable; measure both.

**En castellano:** el problema del §0.
</details>
