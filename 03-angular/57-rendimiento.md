# 57 · Rendimiento (*performance*)

> **Objetivo:** que la aplicación cargue rápido y vaya fluida: medir (Core Web Vitals, *bundle*), reducir lo que se descarga al inicio (*lazy loading* y **`@defer`** con todos sus *triggers*), imágenes optimizadas con `NgOptimizedImage`, listas largas (*virtual scroll*, *infinite scroll*), trabajo pesado fuera del *main thread* (*web workers*) y las buenas prácticas de *runtime performance* (signals, `OnPush`, `track`).
>
> **Documentación oficial:** [Deferrable views (@defer)](https://angular.dev/guide/templates/defer) · [Image optimization](https://angular.dev/guide/image-optimization) · [Runtime performance](https://angular.dev/best-practices/runtime-performance) · [Bundle budgets](https://angular.dev/tools/cli/build#configuring-size-budgets) · [Web workers](https://angular.dev/ecosystem/web-workers) · [web.dev: Core Web Vitals](https://web.dev/articles/vitals)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *performance*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Abres Gastos en el móvil, con 4G regular. Pasan cuatro cosas:

1. **Pantalla en blanco tres segundos.** El navegador descarga **todo** el JavaScript de la app (el *bundle*) antes de pintar nada, incluido Chart.js para unos gráficos que están al final del *dashboard*.
2. **La página salta.** Aparece la lista, carga la foto de un ticket encima y lo empuja todo hacia abajo. Ibas a pulsar "Editar" y pulsas "Borrar".
3. **La pantalla se congela.** Importas un extracto de 20.000 líneas y, mientras se prepara la vista previa, ningún botón responde.
4. **El *scroll* va a tirones** con 5.000 movimientos en la tabla.

Arreglarlo "a ojo" no funciona: **primero se mide**. Los navegadores miden la experiencia con tres números, las ***Core Web Vitals***: **LCP** (*Largest Contentful Paint*, cuándo aparece lo principal: el problema 1), **CLS** (cuánto salta el contenido: el 2) e **INP** (*Interaction to Next Paint*, cuánto tarda la página en responder a un clic: el 3). El 4, la fluidez al desplazarse, no entra en ninguno de los tres: el *scroll* no cuenta como interacción para INP, y se mira con el *Performance panel*. Y cada problema tiene su pieza: *lazy loading* y **`@defer`** para el 1, **`NgOptimizedImage`** para el 2, un ***web worker*** para el 3 y *virtual scroll*, `track` y *signals* + `OnPush` para el 4.

### La idea en una imagen: descargar solo lo que se ve

![Con y sin @defer: tamaño del bundle inicial y ciclo de un bloque @defer](img/57-defer.svg)

- El ***initial bundle*** es lo que el navegador descarga **antes del primer *paint***. Cuanto más pesa, más tarda el LCP.
- **`@defer`** saca un trozo del *template* (y todo el código que solo usa ese trozo) a un ***lazy chunk*** aparte, que se descarga cuando ocurre un ***trigger***: entra en pantalla (`on viewport`), el usuario hace clic (`on interaction`), el navegador está libre (`on idle`)…
- Mientras tanto se ve el **`@placeholder`**; durante la descarga, **`@loading`**; si falla, **`@error`**.
- **`prefetch`** separa "descargar" de "mostrar": el *chunk* llega antes y, al pulsar, el panel aparece al instante.

Es como un restaurante: no te sirven toda la carta al sentarte. Te traen el primer plato (la pantalla inicial) y el postre cuando lo pides (el *trigger*). Con `prefetch`, la cocina lo tiene preparado antes de que lo pidas.

Tres formas de "cargar después" que se confunden:

| | *Lazy route* (`loadComponent`) | `@defer` | `import()` dinámico |
|---|---|---|---|
| Qué difiere | Una página entera | Un trozo de un *template* | Una librería o función |
| Cuándo se descarga | Al navegar a la ruta | Al ocurrir el *trigger* | Cuando tu código llama a `import()` |
| Ejemplo en Gastos | La página de informes | Los gráficos del *dashboard* | `await import('chart.js')` en `grafico.ts` |

### Pruébalo: un panel pesado, con y sin `@defer`

Crea `src/app/filtros.ts` y sustituye `src/app/app.ts`.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (módulo 40), fuera de la biblioteca. `filtros.ts` es nuevo y va en `src/app/`, al lado de `app.ts`; el *build* se lanza desde `angular-lab/` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// filtros.ts: un panel "pesado" (arrastra @angular/forms entero)
import { Component } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';

@Component({
  selector: 'app-filtros',
  imports: [ReactiveFormsModule],
  template: `<form [formGroup]="form"><input formControlName="texto" /></form>`,
})
export class Filtros {
  form = new FormGroup({ texto: new FormControl('') });
}
```

```ts
// app.ts: la pantalla principal; el panel de filtros va diferido
import { Component } from '@angular/core';
import { Filtros } from './filtros';

@Component({
  selector: 'app-root',
  imports: [Filtros],
  template: `
    <h1>Movimientos</h1>
    <button #boton type="button">Filtros avanzados</button>
    @defer (on interaction(boton)) {
      <app-filtros />
    }
  `,
})
export class App {}
```

```bash
npx ng build
```

```text
Initial chunk files | Names         |  Raw size | Estimated transfer size
chunk-PGNBRHPU.js   | -             | 139.07 kB |                41.28 kB
main-WAGVC5RB.js    | main          |  83.04 kB |                21.33 kB
                    | Initial total | 222.11 kB |                62.61 kB

Lazy chunk files    | Names         |  Raw size | Estimated transfer size
chunk-QUZRNSGJ.js   | filtros       |  35.84 kB |                 8.27 kB
```

Ahora quita el `@defer` (deja solo `<app-filtros />`) y vuelve a compilar:

```text
Initial chunk files | Names         |  Raw size | Estimated transfer size
main-GKUNFIKI.js    | main          | 245.27 kB |                65.00 kB
                    | Initial total | 245.27 kB |                65.00 kB
```

Lo que tienes que ver:

- **`ng build` te dice qué se descarga al inicio (*Initial*) y qué después (*Lazy*).** Es la primera medición, y es gratis.
- Con `@defer`, el *component* `Filtros` **y `@angular/forms`** salen del arranque a un *chunk* `filtros`. Sin él, todo va en `main`, aunque el usuario nunca abra el panel.
- `Filtros` sigue en `imports`, y aun así se separa: **Angular lo saca porque solo se usa dentro del `@defer`**. Si lo usaras también fuera (otro `<app-filtros />` sin `@defer`), volvería al *initial bundle*.

### Y lo que no se arregla descargando menos: el *main thread*

![Hilo principal frente a web worker al parsear un CSV grande](img/57-worker.svg)

JavaScript pinta la página y ejecuta tu código **en un solo hilo**, el ***main thread***. Si un cálculo tarda 500 ms, en esos 500 ms la página no pinta ni responde: mal INP. Un ***web worker*** es otro hilo, sin acceso al DOM ni a los *services* de Angular: le pasas datos con `postMessage`, calcula y te devuelve el resultado. **El cálculo no es más rápido (incluso tarda algo más en total); lo que mejora es que la página sigue respondiendo.**

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Medir (Lighthouse, `ng build`, `web-vitals`) | Saber qué es lento de verdad | Optimizas lo que no importa |
| *Budgets* en `angular.json` | El *build* falla si el *initial bundle* crece | Una librería enorme entra sin que nadie lo note |
| *Lazy routes* (`loadComponent`) | Cada página en su *chunk* | El *login* descarga el código de toda la app |
| `@defer` + `@placeholder` | Diferir trozos de una página | Chart.js en el arranque; sin *placeholder* del mismo alto, la página salta (CLS) |
| `NgOptimizedImage` (`width`/`height`, `priority`) | Imágenes que no saltan y la principal primero | CLS alto; la imagen principal llega tarde (LCP) |
| *Virtual scroll* / `track` por id | Pintar solo lo visible / no recrear filas | *Scroll* a tirones con miles de filas |
| *Web worker* | Cálculos largos fuera del *main thread* | La página se congela (INP alto) |
| *Signals* + `OnPush` | La *change detection* solo revisa lo que cambia | Cada clic revisa toda la app |

### Dónde lo verás en Gastos

- **Todo con *lazy loading*, hasta el armazón** (`app.routes.ts`, módulo 80): cada página es un `loadComponent`, así que el *login* descarga lo mínimo.
- **Los gráficos del *dashboard*** (`dashboard.ts`, módulo 81): cada uno va en un `@defer (on viewport)`, y Chart.js solo se descarga cuando la tarjeta entra en pantalla (además, `grafico.ts` lo carga con `await import('chart.js')`). El `@placeholder` tiene la misma altura que el gráfico para que nada salte.
- **La tabla de movimientos** (`movimientos.ts`, módulo 80): *virtual scroll* del CDK con `trackBy`.
- **Los *budgets*** (`angular.json`): aviso a 800 kB de *initial bundle*, error a 1 MB (más altos que los de la biblioteca: Gastos lleva Material en el armazón).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pones <code>@defer (on viewport)</code> en la imagen grande de la cabecera, lo primero que se ve. ¿Mejora el LCP?</summary>

Empeora. Lo que se ve al cargar es justo lo que no hay que diferir: el navegador tiene que pintar el *placeholder*, descubrir que está en pantalla y **luego** descargar. `@defer` es para lo que está "debajo del pliegue" o detrás de un clic.
</details>

<details>
<summary>2. Has puesto un gráfico en un <code>@defer</code>, pero <code>ng build</code> no muestra ningún <i>lazy chunk</i> nuevo. ¿Qué ha pasado?</summary>

El *component* se usa también fuera del `@defer` (en el mismo *template*, o lo referencias desde el código del *component*). Si algo lo necesita al inicio, Angular no puede sacarlo del *initial bundle*.
</details>

<details>
<summary>3. Mueves un cálculo de 2 s a un <i>web worker</i>. ¿Cuánto tarda ahora el resultado?</summary>

Lo mismo o algo más (copiar los datos con `postMessage` cuesta). Lo que mejora es el INP: mientras tanto, la página pinta y responde. Si el cálculo puede hacerse en el servidor, mejor aún.
</details>

<details>
<summary>4. ¿Qué aporta <code>prefetch on idle</code> a <code>@defer (on interaction)</code>?</summary>

Que el *chunk* se descargue antes, cuando el navegador está libre. Al hacer clic, el contenido aparece sin esperar a la red. El *trigger* principal decide **cuándo se muestra**; el `prefetch`, **cuándo se descarga**.
</details>

> **Ahora sí, el detalle.** Medir y analizar el *bundle* (§1), las formas de cargar menos (§2), `@defer` y todos sus *triggers* (§3), `NgOptimizedImage` (§4), listas largas (§5), *web workers* (§6), la lista de comprobación de ejecución (§7) y lo que ya hace el *build* de producción (§8).

---

## 1. Medir primero

| Métrica | Qué mide | Objetivo |
|---|---|---|
| **LCP** (*Largest Contentful Paint*) | Cuándo aparece el elemento principal | < 2,5 s |
| **INP** (*Interaction to Next Paint*) | Lo que tarda la página en responder a una interacción | < 200 ms |
| **CLS** (*Cumulative Layout Shift*) | Saltos de contenido mientras carga | < 0,1 |
| **TBT** (*Total Blocking Time*) | Tiempo en que el *main thread* estuvo bloqueado durante la carga. Es lo que da Lighthouse en lugar de INP, porque en un laboratorio nadie hace clic | < 200 ms |

Herramientas: **Lighthouse** (Chrome DevTools), la pestaña **Performance** (con los *tracks* de Angular), **Angular DevTools → Profiler** (*change detection*, módulo 49), y en producción la librería `web-vitals` enviando las métricas reales (o Sentry *performance*).

### Las métricas de los usuarios reales: `web-vitals` y `sendBeacon`

Lighthouse mide **tu** ordenador, con **tu** red, en **una** carga: es un laboratorio (*lab data*). Tus usuarios tienen móviles de gama baja, 4G con cobertura regular y la pestaña abierta durante una hora. Lo que viven ellos (*field data*, o RUM, *real user monitoring*) solo se sabe midiendo en su navegador y mandándolo al servidor. Google mira el **percentil 75**: una página "va bien" si 3 de cada 4 visitas cumplen el objetivo de la tabla.

La librería `web-vitals` (de Google, 2 KB) mide como Chrome. Cada `onLCP`, `onINP`… avisa cuando la métrica ya es **definitiva**, y LCP, CLS e INP lo son a menudo justo cuando la pestaña se oculta (el usuario cambia de app o la cierra). Por eso se acumulan y se mandan en ese momento, con **`navigator.sendBeacon`**: el navegador la entrega aunque la página se esté cerrando, cosa que un `HttpClient` no garantiza.

```typescript
// src/app/core/metricas/web-vitals.ts
import { onCLS, onFCP, onINP, onLCP, onTTFB, type Metric } from 'web-vitals';

/** Lo que recibe POST /api/v1/metricas-web/ (core/api/metricas_web.py). */
export interface MetricaWeb {
  nombre: Metric['name'];
  valor: number;
  valoracion: Metric['rating'];
  ruta: string;
  navegacion: string;
}

const POR_LOTE = 10; // el backend acepta lotes de 10 como mucho (max_length=10)

type Observador = (alMedir: (metrica: Metric) => void) => void;
const OBSERVADORES: Observador[] = [onLCP, onINP, onCLS, onFCP, onTTFB];

/** /catalogo/libros/7/editar → /catalogo/libros/:id/editar */
export function rutaSinIds(ruta: string): string {
  return ruta.replace(/\/\d+(?=\/|$)/g, '/:id') || '/';
}

export function medirWebVitals(
  url: string,
  {
    observadores = OBSERVADORES,
    enviar = (destino: string, datos: Blob) => navigator.sendBeacon(destino, datos),
    pagina = document as Pick<Document, 'visibilityState' | 'addEventListener'>,
    ruta = rutaSinIds(location.pathname),
  } = {},
): void {
  const pendientes: MetricaWeb[] = [];
  const anotar = (m: Metric): void => {
    pendientes.push({
      nombre: m.name,
      valor: m.value,
      valoracion: m.rating,
      ruta,
      navegacion: m.navigationType,
    });
  };
  for (const observar of observadores) observar(anotar);

  // web-vitals también escucha visibilitychange, y se registró antes (al llamar a onLCP…): cuando
  // corre este listener, ya ha llamado a anotar con los valores definitivos
  pagina.addEventListener('visibilitychange', () => {
    if (pagina.visibilityState !== 'hidden') return;
    while (pendientes.length > 0) {
      const lote = JSON.stringify(pendientes.splice(0, POR_LOTE));
      enviar(url, new Blob([lote], { type: 'application/json' }));
    }
  });
}
```

Los parámetros con valor por defecto son para los tests: permiten pasar observadores, una `pagina` y un `enviar` falsos. FCP (*First Contentful Paint*, el primer texto o imagen pintado) y TTFB (*Time To First Byte*, lo que tarda en llegar el primer byte del HTML) no son Core Web Vitals, pero ayudan a saber si un LCP malo es del servidor o del *frontend*.

```typescript
// src/app/app.config.ts
provideAppInitializer(() => {
  if (isPlatformBrowser(inject(PLATFORM_ID)) && !isDevMode()) {
    medirWebVitals(`${inject(APP_CONFIG).apiUrl}/metricas-web/`);
  }
}),
```

Y en Django, un *endpoint* que solo escribe en los logs (la agregación, por ruta y percentil, la hace Loki o el agregador de logs que uses, módulos 30 y 67):

```python
# core/api/metricas_web.py
class MetricaWebSerializer(serializers.Serializer):
    nombre = serializers.ChoiceField(["LCP", "INP", "CLS", "FCP", "TTFB"])
    valor = serializers.FloatField(min_value=0, max_value=600_000)  # ms (CLS: sin unidad)
    valoracion = serializers.ChoiceField(["good", "needs-improvement", "poor"])
    # La ruta con los ids cambiados por :id (lo hace Angular): agrupa y no guarda qué miró quién
    ruta = serializers.RegexField(r"^/[\w\-/:]*$", max_length=200)
    navegacion = serializers.CharField(max_length=30, required=False, allow_blank=True)


class MetricasWeb(APIView):
    # sendBeacon no puede poner Authorization y sí manda cookies: con SessionAuthentication, la
    # cookie de sesión del admin activaría el CSRF y daría 403. No hace falta saber quién es
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "metricas_web"

    @extend_schema(request=MetricaWebSerializer(many=True), responses={204: None})
    def post(self, request, version):
        entrada = MetricaWebSerializer(data=request.data, many=True, allow_empty=False, max_length=10)
        entrada.is_valid(raise_exception=True)
        for m in entrada.validated_data:
            logger.info(
                "%s %s en %s: %s",
                m["nombre"],
                m["valoracion"],
                m["ruta"],
                round(m["valor"], 3),
                extra={f"web_vital_{k}": v for k, v in m.items()},  # campos para agregar
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
```

- **Solo en producción.** En desarrollo el código va sin minificar y con las DevTools abiertas: las métricas no dicen nada de lo que vivirá el usuario.
- **Sin ids en la ruta.** `/catalogo/libros/7` agruparía cada libro por separado y diría qué miró cada visitante. `/catalogo/libros/:id` es lo que interesa: qué **pantalla** va lenta. El *serializer* rechaza cualquier cosa con `?` o `@`.
- **La ruta es la de la carga.** En una SPA, `web-vitals` mide la vida de la página desde la carga inicial (el LCP es el de esa primera pantalla; el INP, la peor interacción de toda la sesión). Medir cada navegación interna por separado (*soft navigations*) es todavía experimental en Chrome.
- **`sendBeacon` y la autenticación.** No puede poner cabeceras como `Authorization`, solo manda *cookies*. Por eso el *endpoint* no autentica (`authentication_classes = []`): una *cookie* de sesión del admin activaría la comprobación CSRF de `SessionAuthentication` y daría 403. El *throttle* propio (`60/min`) limita el abuso.
- **El mismo origen.** `sendBeacon` con `application/json` es una *request* que necesitaría *preflight* CORS a otro dominio. Con nginx (y el *proxy* de desarrollo) la API está en el mismo origen y la CSP (`connect-src 'self'`) ya la permite.

Lo comprueban `src/app/core/metricas/web-vitals.spec.ts` y `core/tests/test_metricas_web.py`. Sentry *performance* (módulo 51) da lo mismo con su SDK; esto, sin depender de nadie y sin que un bloqueador de anuncios lo corte.

### Qué pesa el *bundle*

```bash
ng build --stats-json
npx esbuild-visualizer --metadata dist/frontend/browser-stats.json --open   # mapa visual de qué ocupa qué
# o: npx source-map-explorer dist/frontend/browser/*.js (con sourceMap: true)
```

```json
// angular.json → configurations.production.budgets
"budgets": [
  { "type": "initial", "maximumWarning": "480kB", "maximumError": "500kB" },
  { "type": "anyComponentStyle", "maximumWarning": "4kB", "maximumError": "8kB" }
]
```

`maximumWarning` solo avisa; `maximumError` hace **fallar `ng build`**. Se mide el tamaño **sin comprimir** (*raw*, la columna `Raw size` de `ng build`) de los *chunks* iniciales. Así una dependencia enorme añadida sin querer se detecta en la CI, no en producción. Son los de la biblioteca: el aviso, un poco por encima de lo que pesa hoy (471 kB); el error, donde ya no es aceptable.

> 🔎 **Comprobado:** el archivo se llama `browser-stats.json` (no `stats.json`).

> 🔎 **Dos trampas, medidas en el *frontend* de la biblioteca** (hoy, 471 kB de *bundle* inicial):
> - **Importar algo "pequeño" de una librería en `app.config.ts`** arrastra su módulo entero al arranque. Un `MatPaginatorIntl` (para traducir el *paginator*) ahí mete el *paginator*, `mat-select`, `mat-form-field` y `@angular/forms`: de 471 a **858 kB**. Por eso va en los `providers` del *component* que lo usa (módulo 55).
> - **Una librería usada solo en una *lazy route* también puede inflar el *initial bundle*.** El *bundler* no parte por funciones, sino por **archivos**. Si el arranque usa unas funciones de un archivo de `@angular/core` y "Mis préstamos" (*lazy*) usa otras **del mismo archivo**, no puede dejar unas en un *chunk* y otras en otro: todas van al *chunk* compartido, que se descarga al inicio. Con TanStack Query (módulo 52) solo en "Mis préstamos", la parte de `@angular/core` que se descarga al arrancar pasa de 233 a 402 kB, y el *bundle* inicial, de 471 a **641 kB** (salida de `analizar-bundle.py`, en la solución). Por eso la biblioteca se queda con los *resources* de Angular (módulo 52: elige una de las dos).

Culpables típicos: librerías grandes importadas enteras (`moment`, `lodash` completo, librerías de gráficos, `xlsx`), iconos importados en bloque, *polyfills* innecesarios.

## 2. Cargar menos al inicio

1. ***Lazy routes*** (`loadComponent`/`loadChildren`, módulo 50): cada sección en su *chunk*.
2. **`@defer`** para partes de una pantalla que no hacen falta al principio (sección 3).
3. **`import()` dinámico** de librerías pesadas solo cuando se usan (`await import('xlsx')`), o `injectAsync` para *services* (módulo 45).
4. **Tree-shaking**: importa funciones concretas (`import { debounce } from 'lodash-es'`, no `import _ from 'lodash'`).
5. **Precargar con criterio.** `withPreloading(PreloadAllModules)` (módulo 50) descarga todas las *lazy routes* nada más arrancar: no retrasa el primer *paint*, pero compite por la red y la CPU del móvil. Una `PreloadingStrategy` propia precarga solo las rutas marcadas con `data: { precargar: true }` (solución del ejercicio 1).

## 3. `@defer`: *deferrable views*

```html
@defer (on viewport) {
  <app-grafico-gastos [datos]="datos()" />            <!-- su código (y el de Chart.js) se descarga al hacerse visible -->
} @placeholder (minimum 300ms) {
  <div class="esqueleto-grafico"></div>               <!-- se muestra hasta que se activa el trigger -->
} @loading (after 100ms; minimum 500ms) {
  <app-spinner />                                     <!-- mientras se descarga (solo si tarda más de 100 ms) -->
} @error {
  <p>No se pudo cargar el gráfico.</p>
}
```

Todo lo que está dentro del bloque `@defer` (*components*, *directives*, *pipes* **standalone** que solo se usan ahí) se separa en otro *chunk* y se descarga cuando se cumple el *trigger*.

### *Triggers*

| *Trigger* | Se activa | Uso típico |
|---|---|---|
| `on idle` (por defecto) | Cuando el navegador está ocioso, *idle* (`requestIdleCallback`) | Contenido secundario |
| `on idle(500ms)` *(v22)* | Ocioso, con un tiempo máximo de espera | Igual, con garantía de que llega |
| `on viewport` | Cuando el *placeholder* entra en pantalla | Contenido "debajo del pliegue" (*below the fold*): gráficos, comentarios, pie |
| `on interaction` | Al hacer clic o pulsar una tecla en el *placeholder* (o en `on interaction(ref)`) | Paneles que el usuario abre |
| `on hover` | Al pasar el ratón o enfocar | Menús, vistas previas |
| `on immediate` | Justo después de pintar lo no diferido | Separar código sin retrasarlo |
| `on timer(2s)` | Tras un tiempo | Banners, ayudas |
| `when condicion()` | Cuando la expresión es verdadera (una sola vez) | Lógica propia (permisos, datos cargados) |

```html
<!-- Descargar antes de mostrar: prefetch -->
@defer (on interaction(botonFiltros); prefetch on idle) {
  <app-filtros-avanzados />
}
<button #botonFiltros type="button">Filtros avanzados</button>

<!-- Varios triggers: el primero que ocurra -->
@defer (on viewport; on timer(5s)) { <app-ultimos-tickets /> }
```

- `on viewport`, `on interaction` y `on hover` **sin referencia** se enganchan al `@placeholder`, así que ahí es obligatorio (si falta: `NG8019: Trigger with no target can only be placed on an @defer that has a @placeholder block`). Con referencia (`on interaction(botonFiltros)`) el *trigger* es ese elemento y el `@placeholder` sobra si no tiene nada que enseñar.
- `minimum` evita parpadeos (que el *spinner* aparezca 20 ms); `after` evita mostrar el *loading* si la carga es casi instantánea.
- Lo que va dentro de `@defer` **no** debe estar referenciado fuera (si importas ese *component* en otra parte del mismo *component* sin `@defer`, no se separa).
- Con SSR, `@defer` se combina con la ***incremental hydration*** (`hydrate on viewport`, módulo 58).

> 🔎 **Comprobado al compilar:** todos los *triggers* anteriores, incluido `on idle(500ms)` de Angular 22, compilan sin avisos. Una combinación que el compilador sí avisa (NG8021) es `@defer (when x(); prefetch when y())`: el *prefetch* con `when` no aporta nada sobre un *trigger* principal `when`. Usa `prefetch on idle` o `on viewport`.

## 4. Imágenes: `NgOptimizedImage`

Las imágenes son la causa nº 1 de LCP lento y CLS.

```ts
imports: [NgOptimizedImage]
```

```html
<!-- Imagen principal de la página (LCP): prioridad alta, sin lazy loading -->
<img ngSrc="/media/portadas/dune.jpg" width="300" height="450" priority alt="Portada de Dune" />

<!-- Resto: lazy loading automático, tamaños fijos (evita CLS) -->
<img ngSrc="/media/tickets/{{ t.id }}.jpg" width="120" height="160" alt="Ticket de {{ t.comercio }}" />

<!-- Ocupa su contenedor (que debe tener position y tamaño) -->
<div class="relative h-48"><img ngSrc="/media/fondos/hogar.jpg" fill alt="" /></div>
```

- Exige `width`/`height` (o `fill`): reserva el espacio y evita saltos (CLS).
- `loading="lazy"` y `decoding="async"` por defecto; `priority` para la imagen principal (añade `fetchpriority="high"` y un aviso en desarrollo si la imagen LCP no la tiene).
- Un ***loader*** es una función que, dada la ruta y un ancho, devuelve la URL de un servicio que redimensiona (Cloudinary, imgix, ImageKit, Netlify o uno propio): `providers: [provideImageKitLoader('https://ik.imagekit.io/…')]`. Con él, Angular genera `srcset`, la lista de versiones de la imagen (`ngSrcset="200w, 400w, 800w"`), para que el móvil descargue la de 400 px y no la de 1600.
- `sizes="(max-width: 600px) 100vw, 300px"` le dice al navegador cuánto ocupará la imagen, para que elija bien del `srcset`. Sin *loader* (nuestro caso: Django sirve `/media/` tal cual) no hay `srcset`: guarda las imágenes ya a su tamaño.
- `placeholder` muestra una versión borrosa mientras carga: necesita un *loader* que la genere, o una imagen base64 que le pases (`placeholder="data:image/…"`).

## 5. Listas largas

| Situación | Solución |
|---|---|
| Hasta unos cientos de elementos | `@for` con `track` por id (módulo 40) y *pagination* |
| Miles de filas de altura fija | *Virtual scroll* del CDK (módulo 55) |
| *Feed* sin fin | *Infinite scroll* + *cursor pagination* (módulos 37 y 55) |

*Infinite scroll* sencillo con una *directive* centinela (*sentinel*):

```ts
@Directive({ selector: '[appAlVerse]' })
export class AlVerse {
  readonly appAlVerse = output<void>();
  readonly appAlVerseClave = input<unknown>();          // cámbiala cada vez que lleguen datos
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);
  private observer?: IntersectionObserver;

  constructor() {
    const destroyRef = inject(DestroyRef);                 // inject() aquí, en el constructor
    afterNextRender(() => {
      this.observer = new IntersectionObserver(([e]) => e.isIntersecting && this.appAlVerse.emit(), { rootMargin: '300px' });
      this.observer.observe(this.el.nativeElement);
      destroyRef.onDestroy(() => this.observer?.disconnect());
    });
    afterRenderEffect(() => {
      this.appAlVerseClave();                              // dependencia
      if (!this.observer) return;
      this.observer.unobserve(this.el.nativeElement);
      this.observer.observe(this.el.nativeElement);        // observar de nuevo = un aviso con el estado actual
    });
  }
}
```

```html
@for (g of gastos(); track g.id) { <app-fila-gasto [gasto]="g" /> }
<div (appAlVerse)="cargarMas()" [appAlVerseClave]="gastos().length"></div>
```

- `IntersectionObserver` avisa cuando un elemento entra o sale de la pantalla. `rootMargin: '300px'` agranda la "pantalla" 300 px: avisa **antes** de que el centinela se vea, y la página siguiente llega a tiempo.
- Se crea en `afterNextRender`: solo corre en el navegador (en el servidor no existe `IntersectionObserver`, módulo 58) y con el elemento ya en el DOM.
- `afterRenderEffect` vuelve a ejecutarse cada vez que cambia `appAlVerseClave`. La primera vez el *observer* aún no existe, y por eso el `if`.

> ⚠️ **Comprobado en el navegador: por qué hace falta `appAlVerseClave`.** Si la primera página no llena la pantalla, tras cargarla el centinela **sigue** visible, y un `IntersectionObserver` solo avisa de **cambios** de visibilidad: no volvería a llamar y la lista se quedaría en 20 filas. Volver a observarlo cada vez que llegan datos (`unobserve` + `observe`) provoca un aviso con el estado actual.

> ⚠️ Un error frecuente es escribir `inject(DestroyRef)` **dentro** del *callback* de `afterNextRender` (o de un `setTimeout`, o de un `subscribe`): ahí ya no hay *injection context* y Angular lanza `NG0203`. Inyecta en el constructor o en un campo y usa la referencia dentro.

## 6. Trabajo pesado: *web workers*

JavaScript tiene un solo hilo para la interfaz (el *main thread*): un cálculo de 500 ms congela la página (mal INP). Ejemplos en el proyecto: parsear en el cliente un CSV de 20.000 movimientos para la vista previa de una importación, o calcular estadísticas sobre muchos datos.

```bash
ng generate web-worker features/importacion/parsear-csv
```

```ts
// parsear-csv.worker.ts
/// <reference lib="webworker" />
addEventListener('message', ({ data }: MessageEvent<string>) => {
  const filas = data.split('\n').slice(1).filter(Boolean).map((l) => l.split(';'));
  postMessage({ total: filas.length, muestra: filas.slice(0, 50) });
});
```

```ts
// en el componente
private worker?: Worker;

constructor() {
  inject(DestroyRef).onDestroy(() => this.worker?.terminate());
}

previsualizar(texto: string) {
  this.worker ??= new Worker(new URL('./parsear-csv.worker', import.meta.url), { type: 'module' });
  this.worker.onmessage = ({ data }) => this.vistaPrevia.set(data);
  this.worker.postMessage(texto);
}
```

- `new Worker(new URL('./x.worker', import.meta.url))` es la forma que el *bundler* reconoce: compila ese archivo como un *chunk* aparte y pone aquí su URL final.
- `/// <reference lib="webworker" />` cambia los tipos globales del archivo: `postMessage` y `addEventListener` son los del *worker*, y `document` no existe.
- `??=` crea el *worker* la primera vez y lo reutiliza; `terminate()` lo para al destruir el *component*.

> 🔎 **Comprobado con Angular 22.2:** `ng generate web-worker` añade `"webWorkerTsConfig"` también a las opciones del *target* `test`. El *builder* de tests de Vitest (`@angular/build:unit-test`) no admite esa opción, y desde ese momento `ng test` falla con `Unknown option "webWorkerTsConfig"`. Bórrala del bloque `test` de `angular.json`.

> 🔎 `postMessage` **copia** los datos (*structured clone*). Pasar al *worker* una cadena de 15 MB cuesta tiempo en el *main thread*: en nuestras mediciones, el INP del botón "con *worker*" iba de 32 a 120 ms según la ejecución (frente a 520-590 ms sin *worker*). Para datos muy grandes, lee el archivo **dentro** del *worker* (pásale el `File`, que no se copia entero) o usa objetos transferibles (`ArrayBuffer`).

Un *worker* no tiene acceso al DOM ni a los *services* de Angular: recibe datos, calcula y devuelve. Si el procesamiento puede hacerse en el **servidor** (como la importación real del proyecto, en Celery), mejor allí.

## 7. Ejecución fluida: lista de comprobación

- **Signals + OnPush** (por defecto en v22): solo se revisa lo que cambia (módulo 49).
- `@for` con `track` por id estable.
- Nada de métodos caros en *templates*: `computed` o *pure pipes* (módulo 44).
- *Debounce* en búsquedas y filtros (módulos 46-47).
- Evita `effect` que escriben signals en cadena: cada escritura lanza otra ronda de *change detection*; usa `computed` o `linkedSignal` (módulo 41).
- Animaciones con `transform`/`opacity` (no `top`/`width`), que no recalculan el *layout*.
- Lee y escribe el DOM en fases separadas (`afterRenderEffect`, módulo 49): leer una medida (`offsetHeight`) justo después de escribir un estilo obliga al navegador a recalcular el *layout* en ese instante (*layout thrashing*).
- No dejes *subscriptions* vivas (módulo 48): además de memoria, consumen CPU.

## 8. Producción

`ng build` (configuración `production`) ya hace: *minification*, *tree-shaking*, eliminación de código de desarrollo, *hash* en los nombres de archivo (*cache* infinita en el navegador), *inlining* del CSS crítico y optimización de fuentes. En el servidor (módulo 65): compresión gzip/brotli, HTTP/2 o HTTP/3, `Cache-Control: immutable` para los archivos con *hash* y `no-cache` para `index.html`.

---

## ❌ Errores típicos

- Optimizar sin medir.
- Todo en el *initial bundle* (rutas sin *lazy loading*, librerías pesadas importadas en el arranque).
- Imágenes sin dimensiones (CLS) o la imagen principal con *lazy loading* (LCP lento).
- `@defer` para contenido que está en la primera vista (empeora el LCP).
- `inject()` dentro de *callbacks* (`afterNextRender`, `setTimeout`).
- Cálculos pesados en el *main thread*.
- Ignorar los avisos de *budgets*.

---

## 🏋️ Ejercicio

1. Pasa Lighthouse a la página del catálogo y anota LCP, TBT y CLS (el INP se mide con interacciones reales: ejercicio 6 y `web-vitals`).
2. Genera las estadísticas (`ng build --stats-json`), analiza el *bundle* y configura *budgets* que fallen si el inicial supera 500 kB.
3. Difiere con `@defer (on viewport)` el gráfico del *dashboard* y con `on interaction` + `prefetch on idle` el panel de filtros avanzados.
4. Convierte las imágenes de portadas a `NgOptimizedImage`, con `priority` en la del detalle.
5. Implementa la *directive* `AlVerse` y úsala para el *infinite scroll* del historial de préstamos.
6. Mueve el parseo de un CSV grande a un *web worker* y compara el INP.
<details>
<summary>Solución</summary>

Para medir como en producción hace falta el *build* de producción servido como lo servirá nginx: *static files*, *fallback* a `index.html`, compresión y `/api` reenviado a Django. Este servidor de prueba lo hace en 80 líneas:

```python
# scripts/servidor_spa.py
"""Sirve un build de Angular como lo hará nginx: archivos estáticos, fallback a index.html
y (opcional) /api y /media reenviados a Django. Uso:
    python3 scripts/servidor_spa.py dist/frontend/browser 8766 [http://localhost:8000]
"""
import gzip
import http.server
import os
import sys
import urllib.error
import urllib.request

raiz, puerto = sys.argv[1], int(sys.argv[2])
backend = sys.argv[3] if len(sys.argv) > 3 else None
SALTAR = {"connection", "keep-alive", "transfer-encoding", "content-encoding", "content-length"}


class Manejador(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=raiz, **k)

    def log_message(self, *a):
        pass

    def _proxy(self):
        cuerpo = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
        peticion = urllib.request.Request(backend + self.path, data=cuerpo, method=self.command)
        for k, v in self.headers.items():
            if k.lower() not in ("host", "connection"):
                peticion.add_header(k, v)
        peticion.add_header("Host", self.headers["Host"])
        try:
            respuesta = urllib.request.urlopen(peticion)
        except urllib.error.HTTPError as e:
            respuesta = e
        datos = respuesta.read()
        self.send_response(respuesta.status)
        for k, v in respuesta.headers.items():
            if k.lower() not in SALTAR:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def _es_api(self):
        return backend and self.path.startswith(("/api/", "/media/"))

    def do_GET(self):
        if self._es_api():
            return self._proxy()
        ruta = os.path.join(raiz, self.path.split("?")[0].lstrip("/"))
        if not os.path.isfile(ruta):
            self.path, ruta = "/index.html", os.path.join(raiz, "index.html")  # rutas de Angular
        if "gzip" in self.headers.get("Accept-Encoding", "") and ruta.endswith((".js", ".css", ".html")):
            datos = gzip.compress(open(ruta, "rb").read())  # como el gzip de nginx (módulo 65)
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(ruta))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)
            return None
        return super().do_GET()

    def end_headers(self):
        if not self._es_api():
            # como nginx (módulo 65): archivos con hash → caché larga; index.html → siempre validar
            nombre = self.path.split("?")[0]
            self.send_header("Cache-Control", "no-cache" if nombre.endswith((".html", "/")) else "public, max-age=31536000, immutable")
        super().end_headers()

    do_POST = do_PUT = do_PATCH = do_DELETE = _proxy


http.server.ThreadingHTTPServer(("", puerto), Manejador).serve_forever()
```

```bash
ng build && python3 scripts/servidor_spa.py dist/frontend/browser 8766 http://localhost:8000
```

**1. Lighthouse.** El catálogo necesita sesión, y como el *refresh* va en una cookie, basta con pasarla como *header* extra; la app restaura la sesión sola:

```bash
#!/usr/bin/env bash
# Lighthouse (rendimiento) de una página que necesita sesión: el refresh va en una cookie,
# así que basta con pasarla como cabecera extra; la app restaura la sesión sola al arrancar.
# Uso: scripts/lighthouse.sh http://localhost:8766/catalogo biblio@example.com clave-segura-123
set -euo pipefail
URL=$1; ORIGEN=$(echo "$URL" | cut -d/ -f1-3)
COOKIE=$(curl -s -i -X POST "$ORIGEN/api/v1/auth/login/" -H "Content-Type: application/json" \
  -d "{\"email\":\"$2\",\"password\":\"$3\"}" | grep -i '^set-cookie' | sed 's/^[Ss]et-[Cc]ookie: //' | cut -d';' -f1)
npx --yes lighthouse@12 "$URL" --quiet --chrome-flags="--headless=new --no-sandbox" \
  --only-categories=performance --extra-headers="{\"Cookie\":\"$COOKIE\"}" \
  --output=json --output=html --output-path=./lighthouse
python3 - <<'PY'
import json
d = json.load(open("lighthouse.report.json")); a = d["audits"]
print("Rendimiento:", round(d["categories"]["performance"]["score"] * 100))
for k in ["first-contentful-paint", "largest-contentful-paint", "total-blocking-time", "cumulative-layout-shift", "speed-index"]:
    print(f"  {a[k]['title']}: {a[k]['displayValue']}")
print("  Peso total:", a["total-byte-weight"]["displayValue"])
PY
```

> 🔎 **Medido** (Lighthouse 12, móvil simulado, catálogo con 25.000 libros), sin y con los tres ajustes que se explican debajo:
>
> | | Sin ellos | Con ellos |
> |---|---|---|
> | Rendimiento | 16 | **69** |
> | LCP | 8,9 s | 3,9 s |
> | TBT | 890 ms | 540 ms |
> | CLS | **0,794** | 0,022 |
> | Peso total | 1.307 KiB | 223 KiB |
>
> Tres ajustes explican la diferencia:
> 1. **Compresión.** El servidor de prueba de arriba comprime con gzip, como hará nginx en producción (módulo 65); sin compresión, el peso se multiplica.
> 2. ***Preloading* selectivo** en lugar de `PreloadAllModules`, que descarga Chart.js y los laboratorios nada más arrancar.
> 3. **El CLS.** Un `<p>Cargando…</p>` que aparece y desaparece encima de la rejilla la empuja entera. Por eso el catálogo tiene, desde el módulo 51, una sola línea de estado de altura fija, y la rejilla reserva su hueco (`min-height`).

```html
<!-- catalogo-page.html: UNA línea de estado, siempre presente (módulo 51) -->
<p class="contador" aria-live="polite" [attr.aria-busy]="resultado.isLoading()">
  {{ resultado.isLoading() && !resultado.hasValue() ? 'Cargando…' : total() + ' libros' }}
</p>
```

```ts
// core/precarga.ts
import { Service } from '@angular/core';
import { PreloadingStrategy, Route } from '@angular/router';
import { Observable, of } from 'rxjs';

/**
 * Módulo 57: precargar solo las rutas marcadas con data: { precargar: true }. PreloadAllModules
 * descarga TODAS las rutas diferidas al arrancar (Chart.js y laboratorios incluidos).
 */
@Service()
export class PrecargaSeleccionada implements PreloadingStrategy {
  preload(route: Route, cargar: () => Observable<unknown>): Observable<unknown> {
    return route.data?.['precargar'] ? cargar() : of(null);
  }
}
```

```ts
// app.config.ts: withPreloading(PrecargaSeleccionada)
// rutas: data: { precargar: true } en el layout, catálogo (y su página), detalle y préstamos
```

**2. *Bundle* y *budgets*:**

```json
"budgets": [
  { "type": "initial", "maximumWarning": "480kB", "maximumError": "500kB" },
  { "type": "anyComponentStyle", "maximumWarning": "4kB", "maximumError": "8kB" }
]
```

El aviso, un poco por encima de lo que pesa hoy (471 kB); el error, donde ya no es aceptable. Con TanStack Query en "Mis préstamos" (módulo 52), el *initial bundle* sería de 641 kB y el *build* **fallaría**. Para ver qué paquete pesa en el arranque (el mapa de `esbuild-visualizer` también vale), este script suma lo que hay en los *chunks* iniciales:

```python
# scripts/analizar-bundle.py
"""Qué paquetes van en el bundle INICIAL (lo que se descarga al arrancar). Uso:
    ng build --stats-json && python3 scripts/analizar-bundle.py
"""
import collections
import json
import sys

stats = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "dist/frontend/browser-stats.json"))
salidas = stats["outputs"]
main = next(k for k in salidas if k.split("/")[-1].startswith("main-") and k.endswith(".js"))

# los chunks iniciales: main y todo lo que importa de forma ESTÁTICA (no los import() diferidos)
iniciales, pendientes = set(), [main]
while pendientes:
    chunk = pendientes.pop()
    if chunk not in iniciales:
        iniciales.add(chunk)
        pendientes += [i["path"] for i in salidas[chunk].get("imports", []) if i["kind"] == "import-statement"]

por_paquete = collections.Counter()
for chunk in iniciales:
    for entrada, info in salidas[chunk]["inputs"].items():
        if "node_modules/" in entrada:
            partes = entrada.split("node_modules/")[-1].split("/")
            paquete = "/".join(partes[:2]) if partes[0].startswith("@") else partes[0]
        else:
            paquete = "(tu código)"
        por_paquete[paquete] += info["bytesInOutput"]

print(f"Módulos en los chunks iniciales: {sum(por_paquete.values()) / 1024:.0f} kB (la cifra exacta, la del ng build)")
for paquete, tam in por_paquete.most_common(12):
    print(f"{tam / 1024:8.1f} kB  {paquete}")
```

```
Con TanStack: 402 kB @angular/core · 101 router · 81 common · 40 @tanstack/query-core · 34 rxjs · 32 zod …  → 641 kB (falla)
Sin TanStack: 233 kB @angular/core · 101 router · 81 common · 35 rxjs · 32 zod …                              → 471 kB
```

Mover el `provideTanStackQuery` de `app.config.ts` a la ruta solo baja a 608 kB: lo que pesa es usar `injectQuery` en la *lazy route* (ver el aviso del §1). Por eso "Mis préstamos" usa un `rxResource`, con un `linkedSignal` que conserva la página anterior mientras carga la siguiente (lo que en TanStack hace `keepPreviousData`):

```ts
// features/prestamos/pages/listado-prestamos/listado-prestamos.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { firstValueFrom } from 'rxjs';
import { AuthStore } from '../../../../core/auth/auth-store';
import { cursorDe, PrestamosApi } from '../../../../core/prestamos/prestamos-api';
import { PaginaPrestamos, EstadoPrestamo } from '../../../../core/api/tipos';

/**
 * "Mis préstamos" con los resources de Angular: rxResource para cada página y linkedSignal para
 * seguir viendo la anterior mientras carga la siguiente.
 */
@Component({
  selector: 'app-listado-prestamos',
  imports: [DatePipe],
  templateUrl: './listado-prestamos.html',
})
export default class ListadoPrestamos {
  private readonly api = inject(PrestamosApi);
  private readonly auth = inject(AuthStore);
  protected readonly puedeDevolver = computed(() =>
    this.auth.tienePermiso('prestamos.change_prestamo'),
  );

  readonly estado = signal<EstadoPrestamo | ''>('');
  /** Las opciones del filtro: el value de cada <option> y su texto. */
  protected readonly opcionesEstado = [
    { valor: '', texto: 'Todos' },
    { valor: 'activo', texto: 'Activos' },
    { valor: 'devuelto', texto: 'Devueltos' },
  ] as const satisfies readonly { valor: EstadoPrestamo | ''; texto: string }[];

  /** El <select> da un string cualquiera: solo se acepta si es una de las opciones (sin cast). */
  protected elegirEstado(valor: string): void {
    const opcion = this.opcionesEstado.find((o) => o.valor === valor);
    if (opcion) this.estado.set(opcion.valor);
  }
  /** Al cambiar el filtro, vuelve a la primera página (sin cursor). */
  readonly cursor = linkedSignal<string, string | null>({
    source: this.estado,
    computation: () => null,
  });

  readonly prestamos = rxResource({
    params: () => ({ estado: this.estado(), cursor: this.cursor() }),
    stream: ({ params }) => this.api.listar(params),
  });

  /** Lo último que llegó: mientras carga la página siguiente, se sigue viendo la anterior
   * (lo que en TanStack era placeholderData: keepPreviousData). */
  protected readonly datos = linkedSignal<PaginaPrestamos | undefined, PaginaPrestamos | undefined>(
    {
      source: () => (this.prestamos.hasValue() ? this.prestamos.value() : undefined),
      computation: (nuevo, anterior) => nuevo ?? anterior?.value,
    },
  );

  protected readonly siguiente = computed(() => cursorDe(this.datos()?.next));
  protected readonly anterior = computed(() => cursorDe(this.datos()?.previous));
  protected readonly devolviendo = signal(false);

  async devolver(id: number): Promise<void> {
    this.devolviendo.set(true);
    try {
      await firstValueFrom(this.api.devolver(id));
      this.prestamos.reload(); // "invalidar" la lista
    } finally {
      this.devolviendo.set(false);
    }
  }
}
```

```html
<!-- features/prestamos/pages/listado-prestamos/listado-prestamos.html -->
<h1>Préstamos</h1>
<label for="estado-prestamo">Estado</label>
<select #selectorEstado id="estado-prestamo" (change)="elegirEstado(selectorEstado.value)">
  @for (opcion of opcionesEstado; track opcion.valor) {
    <option [value]="opcion.valor">{{ opcion.texto }}</option>
  }
</select>
@if (prestamos.error()) {
  <p role="alert">No se pudieron cargar los préstamos.</p>
} @else if (datos(); as datos) {
  <ul>
    @for (p of datos.results; track p.id) {
      <li>
        {{ p.libro.titulo }} · {{ p.estado }} · {{ p.fecha_limite | date }}
        @if (puedeDevolver() && p.estado === 'activo') {
          <button type="button" [disabled]="devolviendo()" (click)="devolver(p.id)">
            Devolver
          </button>
        }
      </li>
    } @empty {
      <li>No hay préstamos.</li>
    }
  </ul>
  @if (prestamos.isLoading()) {
    <small class="actualizando">Actualizando…</small>
  }
  <button type="button" [disabled]="!anterior()" (click)="cursor.set(anterior())">Anterior</button>
  <button type="button" [disabled]="!siguiente()" (click)="cursor.set(siguiente())">
    Siguiente
  </button>
} @else {
  <p class="spinner" aria-busy="true">Cargando…</p>
}
```

**3. `@defer`.** El gráfico de Chart.js del laboratorio de fugas (módulo 48, `on viewport`) y el panel de filtros avanzados del catálogo (`on interaction` + `prefetch on idle`). En el laboratorio, los dos gráficos van diferidos: si uno de ellos se importara fuera de un `@defer`, Angular no podría sacar `GraficoGastos` (ni Chart.js) a su propio *chunk*. La administración tendrá su gráfico real, también con `@defer`, en el módulo 61:

```html
<!-- labs/fugas/lab-fugas.html -->
<h2>Laboratorio de fugas</h2>
<button id="alternar-fuga" type="button" (click)="fuga.set(!fuga())">Lista con fuga</button>
<button id="alternar-tud" type="button" (click)="tud.set(!tud())">Lista arreglada</button>
<button id="alternar-grafico" type="button" (click)="grafico.set(!grafico())">Gráfico</button>
<button id="alternar-grafico-sin" type="button" (click)="graficoSin.set(!graficoSin())">
  Gráfico sin destroy()
</button>
<button id="guardar" type="button" (click)="guardar()">Simular gasto guardado</button>
@if (fuga()) {
  <app-lista-gastos-fuga />
}
@if (tud()) {
  <app-lista-gastos-tud />
}
<!-- módulo 57: el gráfico (y los ~60 kB de Chart.js) solo se descargan al llegar a él -->
@if (grafico()) {
  @defer (on viewport) {
    <app-grafico-gastos />
  } @placeholder (minimum 300ms) {
    <div class="esqueleto-grafico" style="height: 200px"></div>
  } @loading (after 100ms; minimum 500ms) {
    <p aria-busy="true">Cargando gráfico…</p>
  } @error {
    <p>No se pudo cargar el gráfico.</p>
  }
  <app-reloj />
}
@if (graficoSin()) {
  @defer (on viewport) {
    <app-grafico-gastos [destruir]="false" />
  } @placeholder {
    <div class="esqueleto-grafico" style="height: 200px"></div>
  }
}
```

```html
<!-- catalogo-page.html -->
<button #botonFiltros type="button" class="boton-filtros">Filtros avanzados</button>
@defer (on interaction(botonFiltros); prefetch on idle) {
  <app-filtros-avanzados [rango]="{ desde: publicado_desde() ?? null, hasta: publicado_hasta() ?? null }" (cambio)="cambiarRango($event)" />
}
```

El rango, con los demás tipos del catálogo (y la consulta gana sus dos filtros):

```ts
// features/catalogo/interfaces/catalogo.models.ts (lo que añade este módulo)
export interface ConsultaLibros {
  search?: string;
  disponible?: boolean;
  genero?: number[];
  ordering?: string;
  publicado_desde?: string;
  publicado_hasta?: string;
  page?: number;
  page_size?: number;
}

export interface RangoPublicacion {
  desde: string | null;
  hasta: string | null;
}
```

```ts
// features/catalogo/components/filtros-avanzados/filtros-avanzados.ts
import { Component, input, output } from '@angular/core';
import { RangoPublicacion } from '../../interfaces/catalogo.models';

/** Panel de filtros avanzados (se carga con @defer: muchos usuarios nunca lo abren). */
@Component({
  selector: 'app-filtros-avanzados',
  templateUrl: './filtros-avanzados.html',
})
export class FiltrosAvanzados {
  readonly rango = input<RangoPublicacion>({ desde: null, hasta: null });
  readonly cambio = output<RangoPublicacion>();
}
```

```html
<!-- features/catalogo/components/filtros-avanzados/filtros-avanzados.html -->
<fieldset class="filtros-avanzados">
  <legend>Publicado entre</legend>
  <input #desde type="date" [value]="rango().desde ?? ''" aria-label="Desde" />
  <input #hasta type="date" [value]="rango().hasta ?? ''" aria-label="Hasta" />
  <button
    type="button"
    (click)="cambio.emit({ desde: desde.value || null, hasta: hasta.value || null })"
  >
    Aplicar
  </button>
</fieldset>
```

`cambiarRango` navega con `?publicado_desde=…&publicado_hasta=…`, los filtros que ya tiene la API (módulo 37).

**4. `NgOptimizedImage`** para la portada del detalle (lo principal de la página, así que `priority`):

```html
<img class="portada" [ngSrc]="portada()!" width="240" height="360" priority alt="Portada" />
```

**5. `AlVerse` completa, que vuelve a observar el centinela cada vez que llegan datos** (ver el aviso del §5), y un historial de préstamos que la usa (`/prestamos/historial-simple`):

```ts
// shared/directives/al-verse.ts
import {
  afterNextRender,
  afterRenderEffect,
  DestroyRef,
  Directive,
  ElementRef,
  inject,
  input,
  output,
} from '@angular/core';

/** Emite cuando el elemento (un "centinela" al final de una lista) se acerca a la pantalla. */
@Directive({ selector: '[appAlVerse]' })
export class AlVerse {
  readonly appAlVerse = output<void>();
  /**
   * Cámbiala cada vez que lleguen datos (por ejemplo, el número de elementos). Si tras cargar una
   * página el centinela SIGUE visible (la página no llena la pantalla), el IntersectionObserver no
   * vuelve a avisar —solo avisa de CAMBIOS—: volver a observarlo fuerza una comprobación.
   */
  readonly appAlVerseClave = input<unknown>();
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);
  private observer?: IntersectionObserver;

  constructor() {
    const destroyRef = inject(DestroyRef); // inject() aquí, en el constructor (no en el callback)
    afterNextRender(() => {
      this.observer = new IntersectionObserver(
        ([e]) => e.isIntersecting && this.appAlVerse.emit(),
        { rootMargin: '300px' },
      );
      this.observer.observe(this.el.nativeElement);
      destroyRef.onDestroy(() => this.observer?.disconnect());
    });
    afterRenderEffect(() => {
      this.appAlVerseClave(); // dependencia
      if (!this.observer) return;
      this.observer.unobserve(this.el.nativeElement);
      this.observer.observe(this.el.nativeElement); // observar de nuevo = un aviso con el estado actual
    });
  }
}
```

```ts
// features/prestamos/pages/historial-simple/historial-simple.ts
import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { Prestamo } from '../../../../core/api/tipos';
import { AlVerse } from '../../../../shared/directives/al-verse';
import { PrestamosApi, relativa } from '../../../../core/prestamos/prestamos-api';

/** Módulo 57: scroll infinito SIN virtual scroll, con un centinela observado (AlVerse). */
@Component({
  selector: 'app-historial-simple',
  imports: [DatePipe, AlVerse],
  templateUrl: './historial-simple.html',
})
export default class HistorialSimple {
  private readonly api = inject(PrestamosApi);
  protected readonly items = signal<Prestamo[]>([]);
  protected readonly cargando = signal(false);
  protected readonly siguiente = signal<string | null>(this.api.primeraPagina); // signal: la plantilla lo lee

  cargarMas(): void {
    const url = this.siguiente();
    if (this.cargando() || !url) return;
    this.cargando.set(true);
    this.api.pagina(url).subscribe({
      next: (r) => {
        this.items.update((a) => [...a, ...r.results]);
        this.siguiente.set(relativa(r.next));
        this.cargando.set(false);
      },
      error: () => this.cargando.set(false),
    });
  }
}
```

```html
<!-- features/prestamos/pages/historial-simple/historial-simple.html -->
<h1>Historial (scroll infinito simple)</h1>
<ul>
  @for (p of items(); track p.id) {
    <li class="fila">{{ p.fecha_inicio | date }} · {{ p.libro.titulo }} · {{ p.estado }}</li>
  }
</ul>
@if (siguiente()) {
  <div class="centinela" (appAlVerse)="cargarMas()" [appAlVerseClave]="items().length">
    {{ cargando() ? 'Cargando…' : '' }}
  </div>
} @else {
  <p>No hay más.</p>
}
```

**6. *Web worker*** (`/labs/importacion`). Con `ng generate web-worker labs/importacion/parsear-csv` y la opción de `test` borrada de `angular.json` (aviso del §6):

```ts
// labs/importacion/parsear.ts
/** Lo que hace el worker, en una función normal: así se puede probar y comparar. */
export interface VistaPrevia {
  total: number;
  porConcepto: Record<string, number>;
  muestra: string[][];
  errores: number;
}

export function parsearCsv(texto: string): VistaPrevia {
  const lineas = texto.split('\n').slice(1).filter(Boolean);
  const porConcepto: Record<string, number> = {};
  let errores = 0;
  const muestra: string[][] = [];
  for (const linea of lineas) {
    const [fecha, concepto, importeTexto] = linea.split(';');
    const importe = Number(importeTexto?.replace('.', '').replace(',', '.'));
    if (!fecha || Number.isNaN(Date.parse(fecha)) || Number.isNaN(importe)) {
      errores++;
      continue;
    }
    const clave = concepto
      .trim()
      .toLowerCase()
      .normalize('NFD')
      .replace(/\p{Diacritic}/gu, '');
    porConcepto[clave] = (porConcepto[clave] ?? 0) + importe;
    if (muestra.length < 50) muestra.push([fecha, concepto, importeTexto]);
  }
  return { total: lineas.length, porConcepto, muestra, errores };
}

/** Un extracto de prueba: n líneas "fecha;concepto;importe". */
export function generarCsv(n: number): string {
  const conceptos = ['Mercadona', 'Nómina', 'Gasolinera', 'Luz', 'Amazon', 'Farmacia', 'Bizum'];
  const filas = ['fecha;concepto;importe'];
  for (let i = 0; i < n; i++) {
    const d = new Date(Date.UTC(2026, 0, 1) + i * 60_000).toISOString().slice(0, 10);
    filas.push(
      `${d};${conceptos[i % conceptos.length]} ${i % 97};${((i * 37) % 20000) / 100},${i % 100}`,
    );
  }
  return filas.join('\n');
}
```

```ts
/// <reference lib="webworker" />
import { parsearCsv } from './parsear';

// Sin DOM ni servicios de Angular: recibe el texto, calcula y devuelve el resultado
addEventListener('message', ({ data }: MessageEvent<string>) => {
  postMessage(parsearCsv(data));
});
```

```ts
// labs/importacion/importacion-lab.ts
import { Component, DestroyRef, inject, signal } from '@angular/core';
import { generarCsv, parsearCsv, VistaPrevia } from './parsear';

/** Módulo 57, ejercicio 6: el mismo parseo en el hilo principal y en un web worker. */
@Component({
  selector: 'app-importacion-lab',
  templateUrl: './importacion-lab.html',
})
export default class ImportacionLab {
  protected readonly lineas = 300_000;
  private readonly texto = generarCsv(this.lineas);
  protected readonly vista = signal<VistaPrevia | null>(null);
  protected readonly estado = signal('');
  private worker?: Worker;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.worker?.terminate());
  }

  protected conceptos(v: VistaPrevia): number {
    return Object.keys(v.porConcepto).length;
  }

  protected enHiloPrincipal(): void {
    this.estado.set('Procesando…'); // ni siquiera esto llega a pintarse: el hilo está ocupado
    this.vista.set(parsearCsv(this.texto));
    this.estado.set('Hecho (hilo principal)');
  }

  protected enWorker(): void {
    this.estado.set('Procesando en segundo plano…'); // esto sí se pinta al instante
    this.worker ??= new Worker(new URL('./parsear-csv.worker', import.meta.url), {
      type: 'module',
    });
    this.worker.onmessage = ({ data }: MessageEvent<VistaPrevia>) => {
      this.vista.set(data);
      this.estado.set('Hecho (web worker)');
    };
    this.worker.postMessage(this.texto);
  }
}
```

```html
<!-- labs/importacion/importacion-lab.html -->
<h1>Vista previa de un extracto ({{ lineas.toLocaleString('es') }} líneas)</h1>
<button id="en-hilo" type="button" (click)="enHiloPrincipal()">Parsear en el hilo principal</button>
<button id="en-worker" type="button" (click)="enWorker()">Parsear en un web worker</button>
<p class="estado">{{ estado() }}</p>
@if (vista(); as v) {
  <p class="resultado">
    {{ v.total }} filas · {{ v.errores }} errores · {{ conceptos(v) }} conceptos
  </p>
}
```

```ts
// labs/importacion/parsear.spec.ts
import { generarCsv, parsearCsv } from './parsear';

describe('parsearCsv (lo que ejecuta el web worker)', () => {
  it('cuenta filas, agrupa por concepto (sin acentos ni mayúsculas) y separa los errores', () => {
    const csv = [
      'fecha;concepto;importe',
      '2026-01-01;Nómina;1.850,00',
      '2026-01-02;nomina;10,5',
      'mal;x;y',
    ].join('\n');
    expect(parsearCsv(csv)).toEqual({
      total: 3,
      porConcepto: { nomina: 1860.5 },
      muestra: [
        ['2026-01-01', 'Nómina', '1.850,00'],
        ['2026-01-02', 'nomina', '10,5'],
      ],
      errores: 1,
    });
  });

  it('el extracto de prueba se parsea sin errores', () => {
    const v = parsearCsv(generarCsv(1000));
    expect([v.total, v.errores]).toEqual([1000, 0]);
  });
});
```

```bash
ng test --watch=false     # 43 archivos, 158 tests
```

**Comprobación en el navegador** (*build* de producción; INP con la librería `web-vitals`, `npm i -D web-vitals`):

```python
# scripts/comprobar-rendimiento.py
"""Módulo 57 en el navegador (build de producción): @defer, AlVerse y web worker con INP."""
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

WEB_VITALS = Path("node_modules/web-vitals/dist/web-vitals.iife.js").read_text()
BASE = "http://localhost:8766"

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 600})
    js = []
    pg.on("request", lambda r: r.url.endswith(".js") and js.append(r.url.rsplit("/", 1)[-1]))
    for _ in range(3):
        pg.goto(f"{BASE}/login"); pg.wait_for_selector("input[type=email]")
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card, [role=alert]")
        if pg.locator("app-libro-card").count(): break
        print("  (throttle)"); time.sleep(61)

    # @defer (on interaction; prefetch on idle): el chunk llega solo, ANTES del clic
    pg.wait_for_timeout(1500)
    antes = len(js)
    pg.click(".boton-filtros"); pg.wait_for_selector("app-filtros-avanzados")
    print("1. Filtros avanzados: chunks descargados al pulsar →", js[antes:] or "ninguno (ya estaban, prefetch on idle)")

    # @defer (on viewport): Chart.js solo cuando el gráfico aparece (laboratorio de fugas, /fugas)
    pg.goto(f"{BASE}/fugas"); pg.wait_for_selector("#alternar-grafico")
    antes = len(js); pg.wait_for_timeout(1000)
    print("2. Laboratorio cargado: ¿gráfico pintado?", pg.locator("app-grafico-gastos canvas").count(), "| JS nuevo sin mostrarlo:", len(js) - antes)
    pg.click("#alternar-grafico"); pg.wait_for_selector("app-grafico-gastos canvas")
    print("   al mostrarlo → canvas:", pg.locator("app-grafico-gastos canvas").count(), "| JS descargado:", js[antes:])

    # AlVerse: scroll infinito con centinela
    pg.goto(f"{BASE}/prestamos/historial-simple"); pg.wait_for_selector(".fila")
    n0 = pg.locator(".fila").count()
    for _ in range(3):
        pg.mouse.move(800, 400); pg.mouse.wheel(0, 20000); pg.wait_for_timeout(800)
    print("3. Historial simple:", n0, "→", pg.locator(".fila").count(), "filas tras bajar 3 veces")

    # Web worker: INP (con la librería web-vitals) del clic en cada botón, en páginas nuevas
    for boton in ("#en-hilo", "#en-worker"):
        pg.goto(f"{BASE}/labs/importacion"); pg.wait_for_selector(boton)
        pg.evaluate(WEB_VITALS)
        pg.evaluate("""() => { window.__inp = null;
            webVitals.onINP((m) => window.__inp = Math.round(m.value), { reportAllChanges: true, durationThreshold: 0 }); }""")
        t = time.perf_counter(); pg.click(boton)
        pg.wait_for_function("document.querySelector('.estado')?.textContent.startsWith('Hecho')", timeout=60000)
        total = (time.perf_counter() - t) * 1000
        pg.wait_for_timeout(300)
        print(f"4. {boton:11} → INP {pg.evaluate('window.__inp')} ms | resultado listo en {total:.0f} ms |", pg.inner_text(".resultado"))
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Filtros avanzados: chunks descargados al pulsar → ninguno (ya estaban, prefetch on idle)
> 2. Laboratorio cargado: ¿gráfico pintado? 0 | JS nuevo sin mostrarlo: 0
>    al mostrarlo → canvas: 1 | JS descargado: ['chunk-DkFt-1WZ.js']
> 3. Historial simple: 40 → 100 filas tras bajar 3 veces
> 4. #en-hilo    → INP None ms | resultado listo en 605 ms | 300000 filas · 0 errores · 679 conceptos
> 4. #en-worker  → INP 16 ms | resultado listo en 659 ms | 300000 filas · 0 errores · 679 conceptos
> ```
>
> El *chunk* `grafico-gastos` (Chart.js incluido, 61 kB comprimido) no se descarga al entrar en el laboratorio, sino al mostrar el gráfico. Con el *worker*, el resultado tarda **más** en total (copiar el texto al *worker* no es gratis), pero la página responde: INP de 16 ms ("bueno"). En el hilo principal la página se queda congelada ~0,5 s; según la ejecución, `onINP` lo informa como 520-550 ms ("pobre") o, como aquí, no llega a informarlo antes de que termine el script (`None`): el congelamiento está igual, y lo cuenta el "resultado listo". El historial empieza en 40 filas y no en 20 porque la primera página no llena la pantalla, y `AlVerse`, al volver a observar el centinela, pide la siguiente sola. Sin `appAlVerseClave`, se quedaría en 20.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué son LCP, INP y CLS y cómo los mejorarías en una SPA?
2. ¿Qué hace `@defer` y qué *triggers* tiene? ¿Para qué sirve `prefetch`?
3. ¿Qué aporta `NgOptimizedImage`?
4. ¿Para qué sirven los *budgets* del CLI?
5. ¿Cuándo usarías un *web worker*?
6. ¿Qué diferencia hay entre *virtual scroll* y *infinite scroll*?
