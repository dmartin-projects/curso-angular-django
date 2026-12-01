# 61 · PWA y librerías de terceros (*third-party libraries*)

> **Objetivo:** convertir la app en una **PWA** (*Progressive Web App*) instalable y resistente a mala conexión con el *service worker* de Angular (*cache* de recursos y de datos, avisos de nueva versión), y saber **integrar librerías que no son de Angular** (gráficos, mapas, editores) respetando el ciclo de vida (*lifecycle*), la *performance* (*lazy loading*) y la *change detection*.
>
> **Documentación oficial:** [Service workers & PWA](https://angular.dev/ecosystem/service-workers) · [Configuración ngsw](https://angular.dev/ecosystem/service-workers/config) · [SwUpdate](https://angular.dev/ecosystem/service-workers/communications) · [Push notifications](https://angular.dev/ecosystem/service-workers/push-notifications) · [Chart.js](https://www.chartjs.org/docs/latest/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *service workers*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Dos situaciones con Gastos en el móvil:

1. **En el metro, sin cobertura**, abres la app desde el navegador: el dinosaurio de "Sin conexión". Y cada vez que entras, aunque nada haya cambiado, el navegador vuelve a preguntar por el JS. Además, para abrirla tienes que buscar la pestaña: no hay icono en la pantalla de inicio.
2. **Quieres un gráfico** de gastos por categoría. Chart.js es una librería que **no sabe nada de Angular**: necesita un `<canvas>` que exista, no se entera de que han cambiado los datos y no se destruye sola cuando sales de la página.

Para lo primero, una ***Progressive Web App* (PWA)**: una web que se **instala** (icono, ventana propia) y **funciona con mala conexión** gracias a un ***service worker***, un *script* que el navegador ejecuta aparte y que **intercepta las *requests*** de tu app. Angular trae uno ya hecho, configurable con `ngsw-config.json`. Para lo segundo, un *component* que **envuelve** (*wrapper*) la librería y se ocupa de su ciclo de vida: crearla en `afterNextRender`, actualizarla en un `effect`, destruirla en `onDestroy` y cargarla con `import()`.

Ojo al alcance: con la sesión del curso (*access token* en memoria), **abrir** la app sin red te deja en el *login*. Lo que la PWA te da es arranque instantáneo y seguir viendo datos si la cobertura se va **con la app abierta** (§2).

### La idea en una imagen: el *service worker* es un *proxy*

![El service worker entre la app y la red, con Cache Storage y las reglas de ngsw-config.json](img/61-service-worker.svg)

- **Se coloca entre tu app y la red.** Cada *request* pasa por él, y según `ngsw-config.json` responde desde su *cache* (**Cache Storage**) o la deja pasar.
- **`assetGroups`**: el código de la app (JS, CSS, iconos). Como los nombres llevan *hash*, se puede servir siempre desde la *cache*: por eso la app arranca al instante y sin red.
- **`dataGroups`**: *responses* de la API, con dos estrategias: **`performance`** (*cache* primero; para datos que cambian poco) y **`freshness`** (red primero; *cache* solo si la red falla o tarda).
- **Las versiones**: al desplegar cambia `ngsw.json`. El *service worker* descarga la versión nueva, pero **la pestaña abierta sigue con la vieja** hasta que recarga. Con `SwUpdate` le avisas.

Es como el buzón de tu portal: el cartero (la red) no siempre está, pero lo que ya te llegó sigue en el buzón (la *cache*), y la propaganda que no quieres (`/api/auth/`) ni entra.

| | `performance` | `freshness` |
|---|---|---|
| Primero mira… | La *cache* | La red |
| Usa la red cuando… | No hay copia o caducó (`maxAge`) | Siempre; la *cache*, solo si falla o pasa el `timeout` |
| Para… | Datos que cambian poco (categorías) | Datos que deben estar al día (movimientos) |
| Riesgo | Enseñar datos viejos | Esperar el `timeout` con mala red |

### Y la otra mitad: envolver una librería

![El ciclo de vida de un component que envuelve una instancia de Chart.js](img/61-envolver.svg)

**La instancia de la librería tiene que vivir dentro de la vida del *component***: nacer cuando el `<canvas>` ya existe y morir con él.

### Pruébalo: el ciclo de vida de un *wrapper* (y su trampa)

Una "librería" falsa que apunta lo que le pasa y un test con el *wrapper*.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (módulo 40), fuera de la biblioteca. Los dos archivos van en `src/app/` (`mini-chart.ts` y `grafico.spec.ts`) y el comando se lanza desde `angular-lab/` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// mini-chart.ts: una "librería de gráficos" que no sabe nada de Angular
export const registro: string[] = [];

export class MiniChart {
  constructor(canvas: HTMLCanvasElement, public datos: number[]) {
    registro.push(`new MiniChart(<${canvas.tagName.toLowerCase()}>, [${datos}])`);
  }
  update() { registro.push(`update([${this.datos}])`); }
  destroy() { registro.push('destroy()'); }
}
```

```ts
// grafico.spec.ts: el component que envuelve la librería, y su ciclo de vida
import { afterNextRender, Component, DestroyRef, effect, ElementRef, inject, input, viewChild } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { registro, type MiniChart } from './mini-chart';

@Component({ selector: 'app-grafico', template: `<canvas #lienzo></canvas>` })
class Grafico {
  readonly datos = input.required<number[]>();
  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private grafico?: MiniChart;

  constructor() {
    afterNextRender(async () => {                        // 1. crear después del render
      const { MiniChart } = await import('./mini-chart'); // 4. código diferido
      this.grafico = new MiniChart(this.lienzo().nativeElement, this.datos());
    });
    effect(() => {                                       // 2. actualizar, no recrear
      const datos = this.datos();
      if (this.grafico) { this.grafico.datos = datos; this.grafico.update(); }
    });
    inject(DestroyRef).onDestroy(() => this.grafico?.destroy()); // 3. destruir
  }
}

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

it('crear, actualizar, destruir', async () => {
  const f = TestBed.createComponent(Grafico);
  f.componentRef.setInput('datos', [10, 20]);
  await f.whenStable();
  await esperar(50);                                     // a que llegue el import()
  f.componentRef.setInput('datos', [10, 20, 30]);
  await f.whenStable();
  f.destroy();
  console.log(registro.splice(0).join('\n'));
});

it('salir de la página antes de que llegue el import()', async () => {
  const f = TestBed.createComponent(Grafico);
  f.componentRef.setInput('datos', [1]);
  await f.whenStable();
  f.destroy();                                           // el usuario se va enseguida…
  await esperar(50);
  console.log('después de destroy():', registro.splice(0));
});
```

```bash
npx ng test --watch=false --include=src/app/grafico.spec.ts --reporters=verbose
```

```text
new MiniChart(<canvas>, [10,20])
update([10,20,30])
destroy()
 ✓ src/app/grafico.spec.ts > crear, actualizar, destruir
después de destroy(): [ 'new MiniChart(<canvas>, [1])' ]
 ✓ src/app/grafico.spec.ts > salir de la página antes de que llegue el import()
```

Lo que tienes que ver:

- **El primer test es el ciclo bueno**: se crea una vez (con el `<canvas>` ya en el DOM), al cambiar los datos se **actualiza** en vez de recrearse, y al destruir el *component* se destruye la instancia.
- **El segundo es una *race condition* real**: el usuario sale antes de que termine el `import()`, el `onDestroy` ya ha pasado (`this.grafico` aún no existía) y **la instancia se crea después**. Nadie la destruirá: *memory leak*.
- La solución son tres líneas: `let destruido = false;` al principio del constructor, `destruido = true` en el `onDestroy` y `if (destruido) return;` justo después del `await import(...)`. Con ellas, la salida del segundo test es `después de destroy(): []`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `manifest.webmanifest` | Nombre, iconos y colores para instalarla | No se puede instalar, o sale como "frontend" |
| `provideServiceWorker` + `ngsw-config.json` | La app arranca sin red y al instante | Dinosaurio sin conexión; cada visita depende de la red |
| `navigationUrls` | Qué URLs son de la SPA (responden `index.html`) | El *service worker* "secuestra" `/api/docs/` o `/media/` |
| `dataGroups` (con cuidado) | Ver datos sin cobertura | Sin ellos, nada que ver; mal puestos, datos de otro usuario o muy viejos |
| `SwUpdate` | Avisar de una versión nueva | Usuarios días con la versión vieja |
| Limpiar *caches* en el *logout* | Que el siguiente usuario no vea tus datos | Datos privados en un navegador compartido |
| `afterNextRender` | Crear la instancia cuando el DOM existe (y nunca en SSR) | `Cannot read properties of undefined` |
| `effect` + `update()` | Reflejar los datos nuevos sin recrear | Gráfico congelado, o recreado (parpadeo) en cada cambio |
| `onDestroy` + `destroy()` (y la bandera) | Liberar la instancia | *Memory leak* al entrar y salir |
| `import()` / `@defer` | La librería fuera del *initial bundle* | Chart.js en el arranque: ~205 kB sin comprimir (~60 kB transferidos) |

### Dónde lo verás en Gastos

- **La PWA** (`ngsw-config.json` y `app.config.ts`, módulo 81): cachea **solo la app** (el *app shell*), no la API, porque unos saldos de hace una semana sin aviso hacen más daño que bien. `navigationUrls` excluye `/api`, `/ws`, `/media` y `/health`.
- **Un *service worker* propio que envuelve al de Angular** (`public/sw-gastos.js`, ejercicio del módulo 81 en `code_base/3.proyecto-final-gastos-soluciones-ejercicios/`): para "compartir con Gastos" una foto de un ticket desde otra app del móvil.
- **`shared/components/grafico/grafico.ts`** (módulo 81): el *wrapper* de Chart.js con `afterNextRender` + `await import('chart.js')`, `effect`, `destroy()` y la bandera `destruido` del §7 (sin ella tendría la *race condition* del Pruébalo).
- **Los gráficos del *dashboard*** (`dashboard.ts`, módulo 81): cada `<app-grafico>` dentro de un `@defer (on viewport)` (módulo 57).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pruebas la PWA con <code>ng serve</code> y DevTools en modo "Offline", y no funciona sin conexión. ¿Por qué?</summary>

Con `ng serve` no hay *service worker* (`enabled: !isDevMode()`, y además no se genera). Hay que hacer `ng build` y servir `dist/` con un servidor estático. Y ojo: la emulación "Offline" puede no cortar las *requests* del propio *service worker*; para probar de verdad, apaga el servidor.
</details>

<details>
<summary>2. Despliegas una versión nueva y un usuario con la app abierta sigue viendo la vieja. ¿Es un error?</summary>

No, es el diseño: la pestaña abierta sigue en la versión con la que arrancó. El *service worker* ya ha descargado la nueva; con `SwUpdate.versionUpdates` (`VERSION_READY`) le ofreces "Actualizar" y recargas.
</details>

<details>
<summary>3. ¿<code>performance</code> o <code>freshness</code> para la lista de movimientos de un hogar?</summary>

`freshness`: deben estar al día (otros miembros del hogar los cambian); la *cache* solo como plan B sin red. `performance` encaja con datos que casi no cambian, como las categorías.
</details>

<details>
<summary>4. Creas el gráfico de Chart.js en el constructor del <i>component</i>. ¿Qué falla?</summary>

El `<canvas>` aún no existe (el *template* no se ha pintado) y `viewChild` no tiene valor; en SSR, además, no hay DOM. Por eso se crea en `afterNextRender`, que corre después del primer *render* y solo en el navegador.
</details>

> **Ahora sí, el detalle.** Qué es una PWA y cómo se añade (§1), `ngsw-config.json` y los riesgos de cachear la API (§2), el aviso de nueva versión (§3), sin conexión (§4) y *push notifications* (§5); después, las reglas para integrar librerías (§6), el gráfico con Chart.js (§7) y otras integraciones típicas (§8).

---

## Parte A · PWA

> Los ejemplos de este módulo son los de Gastos (categorías, movimientos, *dashboard*; módulo 81). En la biblioteca, el ejercicio aplica lo mismo a géneros y préstamos.

### 1. Qué es y qué aporta

Una *Progressive Web App* es una web que se puede **instalar** (icono en el escritorio o el móvil, ventana propia), **arranca al instante** (recursos en *cache*) y **funciona con mala o ninguna conexión** (al menos parcialmente). Para la app de gastos: hacer una foto a un ticket desde el móvil y subirla, seguir viendo los últimos gastos si se va la cobertura con la app abierta.

```bash
ng add @angular/pwa
```

Crea `public/manifest.webmanifest` (nombre, iconos, colores), iconos, `ngsw-config.json` y registra el *service worker*:

```ts
// app.config.ts
provideServiceWorker('ngsw-worker.js', {
  enabled: !isDevMode(),                          // solo en producción: en desarrollo serviría archivos viejos de su cache
  registrationStrategy: 'registerWhenStable:30000', // cuando la app esté estable o, como muy tarde, a los 30 s
}),
```

Tres archivos con nombres casi iguales:

| Archivo | Quién lo escribe | Qué es |
|---|---|---|
| `ngsw-config.json` | Tú | Las reglas: qué grupos de archivos, qué estrategia de *cache* |
| `ngsw.json` | `ng build`, en `dist/` | La lista concreta de archivos con el *hash* de cada uno. **Eso es "una versión"**: si cambia, hay versión nueva (y por eso no debe cachearse, módulos 65 y 83) |
| `ngsw-worker.js` | Viene en `@angular/service-worker`; el *build* lo copia | El *service worker* en sí: siempre el mismo código, que lee `ngsw.json` |

Para probarlo: `ng build` y servir `dist/` con un servidor estático (`npx http-server dist/frontend/browser -p 8080`, o el `servidor_spa.py` del módulo 57, que además reenvía `/api`), no con `ng serve`.

> 🔎 **Comprobado** (Angular 22.2): `ng add @angular/pwa` crea el `manifest` con `"name": "frontend"` (cámbialo), mete `<noscript>` y el `<link rel="manifest">` en `index.html` (añade tú `<meta name="theme-color">`) y deja en `ngsw-config.json` un `/index.csr.html` que solo existe con SSR (sobra, pero no molesta). El *service worker* se registra sin problemas con la CSP de `autoCsp` (módulo 60). El *bundle* inicial crece unos 6 kB.

### 2. `ngsw-config.json`: qué se cachea y cómo

```json
{
  "$schema": "./node_modules/@angular/service-worker/config/schema.json",
  "index": "/index.html",
  "assetGroups": [
    {
      "name": "app",
      "installMode": "prefetch",
      "resources": { "files": ["/favicon.ico", "/index.html", "/manifest.webmanifest", "/*.css", "/*.js"] }
    },
    {
      "name": "assets",
      "installMode": "lazy",
      "updateMode": "prefetch",
      "resources": { "files": ["/**/*.(svg|png|jpg|webp|woff2)"] }
    }
  ],
  "dataGroups": [
    {
      "name": "referencia",
      "urls": ["/api/v1/categorias/**", "/api/v1/cuentas/**"],
      "cacheConfig": { "strategy": "performance", "maxSize": 50, "maxAge": "1d" }
    },
    {
      "name": "gastos-recientes",
      "urls": ["/api/v1/gastos/**"],
      "cacheConfig": { "strategy": "freshness", "maxSize": 100, "maxAge": "3d", "timeout": "4s" }
    }
  ],
  "navigationUrls": ["/**", "!/api/**", "!/admin/**", "!/media/**"]
}
```

| | Estrategia | Comportamiento |
|---|---|---|
| `assetGroups` | `prefetch` / `lazy` | El código de la app (versionado por *hash*): descargado en la instalación o al usarse |
| `dataGroups` | **`performance`** | *Cache* primero (rápido); red si no hay o ha caducado. Para datos que cambian poco |
| `dataGroups` | **`freshness`** | Red primero; si no responde en `timeout` o no hay red, *cache*. Para datos que deben estar al día |
| `installMode` | `prefetch` / `lazy` | Descargar todo el grupo al instalar / cada archivo la primera vez que se pide |
| `updateMode` | `prefetch` | Cuando hay versión nueva, vuelve a descargar ya los archivos de la *cache* que han cambiado |
| `maxSize` | | Número máximo de *responses* guardadas (no kB); al llenarse se borran las más antiguas |
| `maxAge` | | Cuánto vale una copia. En `performance`, pasado ese tiempo se va a la red; en `freshness`, es lo vieja que puede ser la copia que se enseña cuando la red falla |

> ⚠️ **`timeout` también salta con red lenta.** Con `"timeout": "4s"`, si la API tarda más de 4 s el *service worker* sirve la copia de la *cache* **aunque haya conexión**, y la app no se entera: `navigator.onLine` sigue a `true` y el aviso "sin conexión" no aparece. Un movimiento borrado hace dos minutos puede seguir viéndose. Para datos que cambian a menudo, sube el `timeout` o acepta que, con red lenta, se vea la última copia.

> ⚠️ **Cuidado con cachear la API**: las *responses* dependen del usuario. El *service worker* cachea por URL; si dos usuarios comparten navegador, el segundo podría ver datos del primero sin conexión. Cachea solo lo necesario, con `maxAge` corto, y en el *logout* limpia las *caches* (`caches.keys()` + `caches.delete()`). **Nunca** cachees `/api/v1/auth/**`.

`navigationUrls` indica qué URLs son navegaciones de la SPA (devuelven `index.html`); excluye la API, el admin de Django y los archivos de *media*.

> 🔎 **Comprobado**, y es la parte que más sorprende: con nuestro esquema de sesión (*access token* en memoria, *refresh* por cookie, módulo 51), **recargar la página sin conexión te saca de la sesión**. El *service worker* sirve la app, pero el `POST /auth/refresh/` no llega (el SW responde 504), el usuario queda sin sesión y el *guard* lo manda al login. Los datos cacheados **solo sirven mientras la app sigue abierta** (el caso "se va la cobertura en el metro"). Si necesitas abrir la app ya sin conexión y ver datos, hace falta otro diseño: guardar los datos en IndexedDB y decidir qué se puede ver sin sesión. Es una decisión de producto, no un ajuste de configuración.
>
> Y una trampa al probarlo: `context.set_offline(True)` de Playwright (igual que "Offline" en algunas versiones de DevTools) **no corta las *requests* que hace el propio *service worker***: la app parece funcionar perfectamente sin red. Para una prueba de verdad, apaga el servidor.

### 3. Actualizaciones: avisar de una nueva versión

Con el *service worker*, el usuario sigue usando la versión antigua (en *cache*) hasta que recarga. El *service worker* vuelve a pedir `ngsw.json` cada vez que se carga la app (al abrirla o recargarla). Si ha cambiado, descarga la versión nueva en segundo plano y emite `VERSION_READY`. Una pestaña que lleva días abierta no carga nada, así que no se entera: para eso es el `checkForUpdate()` periódico.

Una vez detectada la versión nueva, la pestaña abierta **sigue** con la vieja (también los *chunks* que cargue después), pero cualquier carga completa nueva (otra pestaña, F5) ya recibe la nueva. Por eso, con el *service worker*, el "chunk que ya no existe tras un despliegue" del módulo 50 (§11) casi no aparece: la versión vieja se sirve entera desde su caché mientras quede una pestaña que la use. `recargarUnaVez()` sigue haciendo falta para quien no lo tiene: la primera visita, o un navegador que no lo admite.

Avisa al usuario cuando haya una versión nueva:

```ts
@Service()
export class Actualizaciones {
  private readonly sw = inject(SwUpdate);
  // el snack bar se descarga solo si de verdad hay una versión nueva (ver la nota de abajo)
  private readonly snackBar = injectAsync(() => import('@angular/material/snack-bar').then((m) => m.MatSnackBar));

  iniciar() {
    if (!this.sw.isEnabled) return;

    this.sw.versionUpdates
      .pipe(filter((e): e is VersionReadyEvent => e.type === 'VERSION_READY'))
      .subscribe(async () => {
        const snackBar = await this.snackBar();
        snackBar.open('Hay una nueva versión disponible', 'Actualizar')
          .onAction().subscribe(() => document.location.reload());
      });

    this.sw.unrecoverable.subscribe(() => document.location.reload());   // caché corrupta: recargar
    interval(6 * 60 * 60 * 1000).subscribe(() => this.sw.checkForUpdate()); // comprobar cada 6 h
  }
}
```

`App` lo arranca en su constructor: `inject(Actualizaciones).iniciar();`.

> ⚠️ **Medido: por qué `injectAsync`.** Este *service* se arranca con la app, así que un `inject(MatSnackBar)` directo metería el *snack bar* y todo lo que arrastra (*overlay*, *portal*…) en el *bundle* inicial: **+180 kB**, de 471 a 651 kB, por encima del *budget* de 500 kB del módulo 57 (lo mismo que con `MatPaginatorIntl` en el módulo 55). Con `injectAsync`, el *chunk* del *snack bar* solo se descarga la primera vez que se usa.

### 4. Sin conexión

```ts
readonly enLinea = toSignal(
  merge(fromEvent(window, 'online'), fromEvent(window, 'offline')).pipe(map(() => navigator.onLine)),
  { initialValue: navigator.onLine },
);
```

```html
@if (!enLinea()) { <div class="banner">Sin conexión: verás los últimos datos guardados.</div> }
```

`navigator.onLine` solo dice si hay red, no si llega tu servidor: si el servidor está caído, sigue en `true`. Tómalo como una pista para el *banner*, no como la verdad.

Para **escribir** sin conexión (guardar el ticket y subirlo al recuperar la red) hace falta guardar en `IndexedDB` y reintentar después (o la *Background Sync API*, aún con soporte limitado). Es complejo: en el proyecto lo dejamos como mejora opcional.

### 5. Notificaciones *push* (mención)

`SwPush` permite suscribirse (*subscribe*) a las *push notifications* del navegador (incluso con la app cerrada). Requiere claves VAPID (un par de claves pública/privada con el que tu servidor se identifica ante el servicio de *push* del navegador) y que el servidor (Django, con `pywebpush`) envíe los mensajes. Para avisos mientras la app está abierta, el WebSocket (módulo 51) es suficiente.

---

## Parte B · Librerías que no son de Angular

### 6. Reglas para integrarlas

Muchas librerías útiles (Chart.js, ECharts, Leaflet, Mapbox, editores como TipTap, PDF.js) manipulan el DOM directamente y no saben nada de Angular. Envuélvelas en un ***component*** (un *wrapper*) que:

1. **Cree** la instancia **después del render** (`afterNextRender`): necesita el elemento en el DOM, y en SSR no debe ejecutarse.
2. **Actualice** la instancia cuando cambian los *inputs* (`effect`) en vez de recrearla.
3. **Destruya** la instancia al destruir el *component* (`DestroyRef`): si no, *memory leaks* (módulo 48).
4. **Cargue el código de forma diferida** (*lazy loading*): son librerías pesadas. `import()` saca la librería del *bundle* inicial; `@defer`, en quien usa el *wrapper*, decide cuándo se crea (abajo se usan los dos).

### 7. Ejemplo: gráfico de gastos con Chart.js

```bash
npm i chart.js
```

```ts
// shared/components/grafico/grafico.ts
import type { Chart, ChartConfiguration, ChartData, ChartOptions, ChartType } from 'chart.js';

@Component({
  selector: 'app-grafico',
  templateUrl: './grafico.html',
  host: { class: 'block relative' },
})
export class Grafico {
  readonly tipo = input<ChartType>('bar');
  readonly datos = input.required<ChartData<ChartType>>();
  readonly opciones = input<ChartOptions<ChartType>>({});
  readonly etiqueta = input('Gráfico');

  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private grafico?: Chart;
  private destruido = false;

  constructor() {
    const destroyRef = inject(DestroyRef);

    afterNextRender(async () => {
      const { Chart, registerables } = await import('chart.js');       // carga diferida (fuera del bundle inicial)
      if (this.destruido) return;                                       // se fue mientras se descargaba (abajo)
      Chart.register(...registerables);
      const config: ChartConfiguration = {
        type: this.tipo(),
        data: this.datos(),
        options: { responsive: true, maintainAspectRatio: false, ...this.opciones() },
      };
      this.grafico = new Chart(this.lienzo().nativeElement, config);
    });

    effect(() => {                                                        // actualizar al cambiar los datos
      const datos = this.datos();
      if (this.grafico) {
        this.grafico.data = datos;
        this.grafico.update();
      }
    });

    destroyRef.onDestroy(() => {
      this.destruido = true;
      this.grafico?.destroy();
    });
  }
}
```

El `effect` lee `this.datos()` **antes** del `if`: un `effect` solo vuelve a ejecutarse si en su última ejecución leyó alguna *signal*, y la primera vez `this.grafico` todavía no existe. Si la lectura estuviera dentro del `if`, no dependería de nada y el gráfico se quedaría congelado.

```html
<!-- shared/components/grafico/grafico.html -->
<canvas #lienzo [attr.aria-label]="etiqueta()" role="img"></canvas>
```

```html
<!-- dashboard: el gráfico (y Chart.js) solo se descarga cuando se ve -->
@defer (on viewport) {
  <app-grafico tipo="doughnut" [datos]="gastosPorCategoria()" etiqueta="Gastos del mes por categoría" class="h-72" />
} @placeholder {
  <div class="h-72 animate-pulse rounded-xl bg-neutral-200"></div>
}
```

Son dos cosas distintas: el `import()` saca Chart.js del *bundle* inicial (el *component* solo importa sus tipos); el `@defer (on viewport)` decide **cuándo** se crea el *component*, y con él cuándo se dispara ese `import()`. Sin `@defer`, Chart.js se descargaría al entrar en la página aunque el gráfico quede fuera de la pantalla.

`resumen` es la *query* del *dashboard* de Gastos (módulo 81, con TanStack Query), con las filas `por_categoria`:

```ts
protected readonly gastosPorCategoria = computed<ChartData<'doughnut'>>(() => {
  const filas = this.resumen.data()?.por_categoria ?? [];
  return {
    labels: filas.map((f) => f.nombre),
    datasets: [{ data: filas.map((f) => Number(f.total)), backgroundColor: filas.map((f) => f.color) }],
  };
});
```

- Pasa los datos ya transformados (de la API al formato de Chart.js) con un `computed`.
- Ojo a la *race condition* del *lazy loading*: si el usuario se va de la página mientras se descarga Chart.js, `afterNextRender` sigue y crea el gráfico sobre un `<canvas>` ya destruido, cuyo `onDestroy` ya se ejecutó. La bandera `destruido` del código (a `true` en `onDestroy` y comprobada tras el `await import`) lo evita. Solo puede pasar en la primera descarga: después, `import()` resuelve al instante.
- La *accessibility* de un `<canvas>` es nula por defecto: `role="img"` + `aria-label`, y ofrece los mismos datos en una tabla (oculta visualmente o en una pestaña "Ver datos").
- Hay *wrappers* ya hechos (`ng2-charts`, `ngx-echarts`): úsalos si te ahorran trabajo y están mantenidos para tu versión de Angular; envolver tú la librería, como arriba, son 40 líneas y no dependes de nadie.

### 8. Otras integraciones típicas

- **Librerías que emiten *events*** (clic en un punto del mapa): conviértelos en `output()` del *component wrapper*. En zoneless, el *event* de la librería no programa una *change detection* por sí solo: actualiza **signals** dentro del *callback* para que la *view* se entere (módulo 49).
- **Librerías con estilos globales**: impórtalas en `angular.json` → `styles`, o en `styles.scss`, no en el *component* (la *view encapsulation* las rompería).
- **Scripts externos** (Google Maps, Stripe.js): cárgalos dinámicamente creando un `<script>` solo cuando se necesitan, y tenlos en cuenta en la CSP (módulo 60).
- **Librerías CommonJS**: el *builder* avisa ("CommonJS or AMD dependencies can cause optimization bailouts"); busca la versión ESM o añade la librería a `allowedCommonJsDependencies` si no hay alternativa.

---

## ❌ Errores típicos

- Probar el *service worker* con `ng serve` (no está activo).
- Cachear *responses* de la API con datos de usuario sin caducidad ni limpieza al cerrar sesión.
- No avisar de nuevas versiones (usuarios con la versión vieja durante días).
- Crear la instancia de la librería en el constructor (el elemento no existe) o en SSR.
- No destruir gráficos/mapas (*memory leaks*).
- Recrear el gráfico entero en cada cambio de datos en vez de `update()`.
- `inject()` de algo pesado (el *snack bar* de Material) en un *service* que arranca con la app.
- Probar el modo sin conexión con la emulación del navegador y creérselo: el *service worker* puede seguir teniendo red.
- Borrar las *caches* de datos cuando falla la red (justo cuando más falta hacen): bórralas en el *logout* y ante un 401, no ante un 0/504.
- Importar librerías pesadas en el *bundle* inicial.

---

## 🏋️ Ejercicio

1. Añade `@angular/pwa`, personaliza el `manifest` (nombre "Gastos", colores del tema) e instala la app en el móvil desde un *build* servido por HTTPS (o `localhost`).
2. Configura `dataGroups` con `performance` para categorías y `freshness` para los gastos recientes; comprueba en DevTools → *Application* qué se cachea y prueba en modo sin conexión.
3. Implementa el aviso de nueva versión con `SwUpdate` y la limpieza de *caches* en el *logout*.
4. Crea el *component* `Grafico` con Chart.js cargado de forma diferida y úsalo en el *dashboard* con `@defer (on viewport)`.
5. Comprueba con *Performance monitor* que entrar y salir del dashboard 10 veces no deja instancias de Chart.js vivas.

> En la biblioteca no hay API de gastos: los `dataGroups` se aplican a géneros (`performance`) y préstamos (`freshness`), y el gráfico del panel de administración muestra libros por género.
<details>
<summary>Solución</summary>

**1. `ng add @angular/pwa` y el *manifest*:**

```json
{
  "name": "Biblioteca municipal",
  "short_name": "Biblioteca",
  "description": "Catálogo, reservas y préstamos de la biblioteca",
  "lang": "es",
  "display": "standalone",
  "scope": "./",
  "start_url": "./catalogo",
  "theme_color": "#005cbb",
  "background_color": "#faf9fd",
  "icons": [
    {
      "src": "icons/icon-72x72.png",
      "sizes": "72x72",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-96x96.png",
      "sizes": "96x96",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-128x128.png",
      "sizes": "128x128",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-144x144.png",
      "sizes": "144x144",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-152x152.png",
      "sizes": "152x152",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-192x192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-384x384.png",
      "sizes": "384x384",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-512x512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "maskable any"
    }
  ]
}
```

En `index.html`, junto al `<link rel="manifest">`: `<meta name="theme-color" content="#005cbb" />` (el primario del tema *azure* del módulo 55). Para instalarla: Chrome muestra el icono de instalar en la barra de direcciones con el *build* servido en `localhost` o por HTTPS. En el móvil hace falta HTTPS de verdad (en la red local, un túnel como `cloudflared` o el despliegue del módulo 68).

**2. `dataGroups`:**

```json
{
  "$schema": "./node_modules/@angular/service-worker/config/schema.json",
  "index": "/index.html",
  "assetGroups": [
    {
      "name": "app",
      "installMode": "prefetch",
      "resources": {
        "files": [
          "/favicon.ico",
          "/index.csr.html",
          "/index.html",
          "/manifest.webmanifest",
          "/*.css",
          "/*.js"
        ]
      }
    },
    {
      "name": "assets",
      "installMode": "lazy",
      "updateMode": "prefetch",
      "resources": {
        "files": ["/**/*.(svg|cur|jpg|jpeg|png|apng|webp|avif|gif|otf|ttf|woff|woff2)"]
      }
    }
  ],
  "dataGroups": [
    {
      "name": "referencia",
      "urls": ["/api/v1/generos/**", "/api/v1/generos"],
      "cacheConfig": {
        "strategy": "performance",
        "maxSize": 20,
        "maxAge": "1d"
      }
    },
    {
      "name": "prestamos-recientes",
      "urls": ["/api/v1/prestamos/**"],
      "cacheConfig": {
        "strategy": "freshness",
        "maxSize": 50,
        "maxAge": "3d",
        "timeout": "4s"
      }
    }
  ],
  "navigationUrls": [
    "/**",
    "!/**/*.*",
    "!/**/*__*",
    "!/**/*__*/**",
    "!/api/**",
    "!/admin/**",
    "!/media/**"
  ]
}
```

**3. Aviso de versión, banner sin conexión y limpieza en el *logout*:**

```ts
// core/pwa/pwa.ts
import { DOCUMENT } from '@angular/common';
import { DestroyRef, inject, injectAsync, Service } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { SwUpdate, VersionReadyEvent } from '@angular/service-worker';
import { filter, fromEvent, interval, map, merge } from 'rxjs';

/** Módulo 61: avisar de que hay una versión nueva (el service worker sirve la vieja hasta recargar). */
@Service()
export class Actualizaciones {
  private readonly sw = inject(SwUpdate);
  // injectAsync, no inject(MatSnackBar): este servicio arranca con la app, y el snack bar (con su
  // overlay y su portal, ~180 kB) iría al bundle inicial. Se descarga solo si hay versión nueva.
  private readonly snackBar = injectAsync(() =>
    import('@angular/material/snack-bar').then((m) => m.MatSnackBar),
  );
  private readonly documento = inject(DOCUMENT);
  private readonly destroyRef = inject(DestroyRef);

  iniciar(): void {
    if (!this.sw.isEnabled) return; // ng serve, tests, navegadores sin service worker

    this.sw.versionUpdates
      .pipe(
        filter((e): e is VersionReadyEvent => e.type === 'VERSION_READY'),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe(async () => {
        const snackBar = await this.snackBar();
        snackBar
          .open('Hay una nueva versión de la aplicación', 'Actualizar')
          .onAction()
          .subscribe(() => this.documento.location.reload());
      });

    // la caché del service worker se ha corrompido: lo único sensato es recargar
    this.sw.unrecoverable
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.documento.location.reload());

    // una pestaña abierta días enteros también debe enterarse
    interval(6 * 60 * 60 * 1000)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.sw.checkForUpdate());
  }
}

/** ¿Hay red? (navigator.onLine dice "hay interfaz de red", no "llega el servidor": es una pista). */
@Service()
export class Conexion {
  readonly enLinea = toSignal(
    merge(fromEvent(window, 'online'), fromEvent(window, 'offline')).pipe(
      map(() => navigator.onLine),
    ),
    { initialValue: navigator.onLine },
  );
}

/**
 * Al cerrar sesión: borra las respuestas de la API que guardó el service worker (dataGroups).
 * Se cachean por URL, sin mirar el usuario: sin esto, el siguiente usuario del navegador vería sin
 * conexión los préstamos del anterior. El código de la app (assetGroups) se queda.
 */
export async function borrarDatosCacheados(): Promise<void> {
  if (!globalThis.caches) return;
  const nombres = await caches.keys();
  await Promise.all(nombres.filter((n) => n.includes(':data:')).map((n) => caches.delete(n)));
}
```

`App` llama a `inject(Actualizaciones).iniciar()` en su constructor. El *banner*, en el *layout*:

```html
<!-- core/layout/layout-privado/layout-privado.html (fragmento) -->
@if (!conexion.enLinea()) {
  <!-- módulo 61 -->
  <p class="sin-conexion" role="status">
    Sin conexión: estás viendo los últimos datos guardados.
  </p>
}
```

Y en el `AuthStore`, `limpiar()` borra también los datos que guardó el *service worker*:

```ts
// core/auth/auth-store.ts
  private limpiar(): void {
    this.cache.limpiar(); // los datos de un usuario no deben verlos otro en el mismo navegador
    // …ni los que guardó el service worker (módulo 61). Solo se llega aquí si la sesión ha terminado
    // de verdad: si el refresh falla por la red (0, o el 504 del service worker), no se borra nada,
    // y esos datos siguen ahí para verlos sin conexión
    void borrarDatosCacheados();
    const habiaSesion = this._usuario() !== null;
    this._access.set(null);
    this._usuario.set(null);
    if (habiaSesion) this._sesionCerrada.next();
  }
```

No hace falta distinguir "no hay red" de "no hay sesión" aquí: desde el módulo 51, `limpiar()` solo se llama en el *logout* o cuando el servidor rechaza el *refresh* (`esSesionRechazada`, 401/403). Sin red, el *service worker* responde 504 al `POST /auth/refresh/`, eso es un fallo transitorio y no se borra nada.

**Verificación** (dos *builds* distintos para simular un despliegue):

```python
# scripts/comprobar-pwa.py
"""Módulo 61: service worker, dataGroups sin conexión, limpieza en el logout y aviso de versión nueva.

Necesita Django en :8000 y dos builds de producción distintos (cualquier cambio de código):
    ng build && cp -r dist/frontend/browser /tmp/pwa-v1
    (cambia algo) && ng build && cp -r dist/frontend/browser /tmp/pwa-v2
    python3 scripts/comprobar-pwa.py /tmp/pwa-v1 /tmp/pwa-v2
"""
import os, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright

v1, v2 = sys.argv[1:3]
actual = os.path.join(tempfile.mkdtemp(), "actual")
os.symlink(v1, actual)
PUERTO, B = "8767", "http://localhost:8767"
servidor = lambda: subprocess.Popen([sys.executable, "scripts/servidor_spa.py", actual, PUERTO, "http://localhost:8000"], stderr=subprocess.DEVNULL)
srv = servidor(); time.sleep(1.5)
cuantas = lambda pg: pg.evaluate("caches.keys().then(k => k.filter(n => n.includes(':data:') && n.endsWith(':cache')))")


def entrar(pg):
    pg.goto(B + "/login"); pg.wait_for_selector("input[type=email]")
    pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")


try:
    with sync_playwright() as p:
        b = p.chromium.launch(); ctx = b.new_context(); pg = ctx.new_page()
        entrar(pg)
        pg.wait_for_function("navigator.serviceWorker.getRegistration().then(r => r?.active?.state === 'activated')", timeout=40000)
        pg.reload(); pg.wait_for_selector("app-libro-card")
        print("1. Service worker activo y controlando la página:", pg.evaluate("!!navigator.serviceWorker.controller"))
        pg.click("a[href='/prestamos']"); pg.wait_for_selector("app-listado-prestamos li")
        n_online = pg.locator("app-listado-prestamos li").count()
        pg.click("a[href='/admin']"); pg.wait_for_selector(".generos li")
        print("2. Cachés de datos tras visitar préstamos y admin:", cuantas(pg))

        # se va la red CON la app abierta (el caso "metro"): token en memoria, el SW tiene los datos
        srv.terminate(); srv.wait(); ctx.set_offline(True)
        pg.wait_for_selector(".sin-conexion")
        print("3. Sin conexión, app abierta → banner:", pg.inner_text(".sin-conexion"))
        pg.click("a[href='/prestamos']"); pg.wait_for_timeout(5000)
        print("   /prestamos (freshness: red → 4 s → caché):", pg.locator("app-listado-prestamos li").count(), "de", n_online, "filas")
        pg.click("a[href='/catalogo']"); pg.wait_for_timeout(5000)
        print("   /catalogo (no cacheado):", pg.locator("[role=alert]").all_inner_texts() or pg.locator("app-libro-card").count())
        pg.reload(); pg.wait_for_timeout(5000)
        print("   recargar sin conexión → la app arranca (SW) pero:", pg.url.replace(B, ""), "| h1:", pg.inner_text("h1"))
        print("   ¿siguen los datos guardados? (el refresh falló por la red, no por la sesión):", cuantas(pg))

        srv = servidor(); time.sleep(1.5); ctx.set_offline(False)
        entrar(pg); pg.click("a[href='/prestamos']"); pg.wait_for_selector("app-listado-prestamos li"); pg.wait_for_timeout(500)
        print("4. Antes del logout:", cuantas(pg))
        pg.click("text=Salir"); pg.wait_for_selector("input[type=email]"); pg.wait_for_timeout(500)
        print("   Después del logout:", cuantas(pg) or "ninguna")

        os.remove(actual); os.symlink(v2, actual)  # se "despliega" la versión 2
        pg.goto(B + "/login"); pg.wait_for_selector("input[type=email]")
        pg.wait_for_selector("mat-snack-bar-container", timeout=30000)
        print("5. Versión nueva →", pg.inner_text("mat-snack-bar-container").replace("\n", " | "))
        # navegación DENTRO de la pestaña abierta (popstate, como el botón Atrás): sigue en la v1
        pg.evaluate("history.pushState({}, '', '/no-existe'); dispatchEvent(new PopStateEvent('popstate', { state: {} }))")
        pg.wait_for_selector("h1:has-text('Página no encontrada')")
        print("   la pestaña abierta sigue en la versión vieja → 404:", pg.inner_text("h1"))
        pg.click("mat-snack-bar-container button"); pg.wait_for_timeout(2000)
        print("   tras pulsar Actualizar (recarga) →", pg.inner_text("h1"))
        b.close()
finally:
    srv.terminate()
```

> 🔎 **Salida real:**
>
> ```
> 1. Service worker activo y controlando la página: True
> 2. Cachés de datos tras visitar préstamos y admin: ['ngsw:/:1:data:referencia:cache', 'ngsw:/:1:data:prestamos-recientes:cache']
> 3. Sin conexión, app abierta → banner: Sin conexión: estás viendo los últimos datos guardados.
>    /prestamos (freshness: red → 4 s → caché): 20 de 20 filas
>    /catalogo (no cacheado): ['No se pudo cargar el catálogo. Reintentar']
>    recargar sin conexión → la app arranca (SW) pero: /login?next=%2Fcatalogo | h1: Iniciar sesión
>    ¿siguen los datos guardados? (el refresh falló por la red, no por la sesión): ['ngsw:/:1:data:referencia:cache', 'ngsw:/:1:data:prestamos-recientes:cache']
> 4. Antes del logout: ['ngsw:/:1:data:referencia:cache', 'ngsw:/:1:data:prestamos-recientes:cache']
>    Después del logout: ninguna
> 5. Versión nueva → Hay una nueva versión de la aplicación | Actualizar
>    la pestaña abierta sigue en la versión vieja → 404: Página no encontrada
>    tras pulsar Actualizar (recarga) → Página no encontrada (v2)
> ```
>
> Línea 3: con la app abierta, los préstamos salen de la *cache* del *service worker*, tras los 4 s de `timeout` de `freshness`, y el catálogo, que no está en ningún `dataGroup`, falla con su mensaje de error. Al recargar sin red, el *service worker* sirve la app, pero la sesión no se puede restaurar (§2). Los datos guardados **siguen ahí** porque el *refresh* falló por la red y no por la sesión. Si `limpiar()` los borrara también en ese caso, justo cuando no hay red no quedaría nada que ver. Línea 5: la pestaña abierta sigue en la versión vieja hasta que el usuario pulsa "Actualizar".

**4. `Grafico` genérico** con Chart.js diferido, y su uso con datos reales en el panel de administración (libros por género):

```ts
// shared/components/grafico/grafico.ts
import {
  afterNextRender,
  Component,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  input,
  viewChild,
} from '@angular/core';
import type { Chart, ChartData, ChartOptions, ChartType } from 'chart.js';

/**
 * Módulo 61: envoltorio genérico de Chart.js. Las cuatro reglas: crear tras el render, actualizar
 * con un effect (sin recrear), destruir con DestroyRef y cargar la librería de forma diferida.
 */
@Component({
  selector: 'app-grafico',
  templateUrl: './grafico.html',
  host: { class: 'block relative' },
})
export class Grafico {
  readonly tipo = input<ChartType>('bar');
  readonly datos = input.required<ChartData>();
  readonly opciones = input<ChartOptions>({});
  readonly etiqueta = input('Gráfico');

  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private grafico?: Chart;
  private destruido = false;

  constructor() {
    afterNextRender(async () => {
      const { Chart, registerables } = await import('chart.js'); // fuera del bundle inicial
      // ⚠️ mientras se descargaba Chart.js, el usuario pudo irse de la página: sin esta comprobación
      // se crearía un gráfico sobre un <canvas> ya destruido… y nadie lo destruiría nunca
      if (this.destruido) return;
      Chart.register(...registerables);
      this.grafico = new Chart(this.lienzo().nativeElement, {
        type: this.tipo(),
        data: this.datos(),
        options: { responsive: true, maintainAspectRatio: false, ...this.opciones() },
      });
    });

    effect(() => {
      const datos = this.datos(); // se lee SIEMPRE: así el effect depende de los datos
      if (!this.grafico) return; // aún no creado: lo creará afterNextRender con los últimos datos
      this.grafico.data = datos;
      this.grafico.update(); // actualizar, no recrear
    });

    inject(DestroyRef).onDestroy(() => {
      this.destruido = true;
      this.grafico?.destroy();
    });
  }
}
```

```html
<!-- shared/components/grafico/grafico.html -->
<canvas #lienzo role="img" [attr.aria-label]="etiqueta()"></canvas>
```

Los datos: cuántos libros tiene cada género. Una *request* por género con `page_size=1` (solo interesa `count`), en el *data-access* de la administración:

```ts
// features/admin/interfaces/admin.models.ts
import type { Prestamo } from '../../../core/api/tipos';

export type { Prestamo };

/** Los filtros del panel de préstamos del personal. */
export type FiltroPrestamos = 'activos' | 'vencidos' | 'todos';

/** Una fila del gráfico de la administración: cuántos libros tiene un género. */
export interface LibrosPorGenero {
  genero: string;
  libros: number;
}
```

```ts
// features/admin/services/admin-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { forkJoin, map, Observable, of } from 'rxjs';
import { Paginado, Genero } from '../../../core/api/tipos';
import { LibrosPorGenero } from '../interfaces/admin.models';
import { APP_CONFIG } from '../../../core/config';

/** Consultas de la administración. */
@Service()
export class AdminApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  /** Libros por género: una petición con page_size=1 por género (solo nos interesa count). */
  librosPorGenero(generos: readonly Genero[]): Observable<LibrosPorGenero[]> {
    if (generos.length === 0) return of([]);
    return forkJoin(
      generos.map((g) =>
        this.http
          .get<Paginado<unknown>>(`${this.base}/libros/`, {
            params: { genero: g.id, page_size: 1 },
          })
          .pipe(map((r) => ({ genero: g.nombre, libros: r.count }))),
      ),
    );
  }
}
```

`GraficoGeneros` es *presentational*: recibe las filas y las pasa al formato de Chart.js en un `computed`; debajo, la misma información en una tabla:

```ts
// features/admin/components/grafico-generos/grafico-generos.ts
import { Component, computed, input } from '@angular/core';
import type { ChartData } from 'chart.js';
import { Grafico } from '../../../../shared/components/grafico/grafico';
import { LibrosPorGenero } from '../../interfaces/admin.models';

/** Módulo 61: libros por género. Presentational: recibe las filas y las pasa al formato de Chart.js. */
@Component({
  selector: 'app-grafico-generos',
  imports: [Grafico],
  templateUrl: './grafico-generos.html',
})
export class GraficoGeneros {
  readonly filas = input.required<readonly LibrosPorGenero[]>();

  /** De la API al formato de Chart.js, en un computed: el gráfico solo recibe datos ya listos. */
  protected readonly datos = computed<ChartData | null>(() => {
    const filas = this.filas();
    if (filas.length === 0) return null;
    return {
      labels: filas.map((f) => f.genero),
      datasets: [{ label: 'Libros', data: filas.map((f) => f.libros) }],
    };
  });
}
```

```html
<!-- features/admin/components/grafico-generos/grafico-generos.html -->
<h2>Libros por género</h2>
@if (datos(); as datos) {
  <app-grafico
    tipo="doughnut"
    [datos]="datos"
    etiqueta="Libros del catálogo por género"
    class="h-72"
  />
  <!-- un <canvas> no dice nada a un lector de pantalla: los mismos datos, en tabla -->
  <details>
    <summary>Ver los datos</summary>
    <table>
      <thead>
        <tr>
          <th scope="col">Género</th>
          <th scope="col">Libros</th>
        </tr>
      </thead>
      <tbody>
        @for (f of filas(); track f.genero) {
          <tr>
            <td>{{ f.genero }}</td>
            <td>{{ f.libros }}</td>
          </tr>
        }
      </tbody>
    </table>
  </details>
}
```

La página de administración pide los datos (un `rxResource` que se recalcula cuando cambian los géneros) y pone el gráfico dentro de un `@defer (on viewport)`, como el del laboratorio de fugas en el módulo 57: el código del gráfico y Chart.js solo se descargan al llegar a él. Las *requests* de los recuentos, en cambio, salen al abrir la página, porque las hace la *page*:

```ts
// features/admin/pages/admin-page/admin-page.ts
import { Component, computed, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { Descargas } from '../../../../core/http/descargas';
import { GenerosStore } from '../../../../core/generos/generos';
import { Dashboard } from '../../../../shared/components/dashboard/dashboard';
import { GraficoGeneros } from '../../components/grafico-generos/grafico-generos';
import { PanelPrestamos } from '../../components/panel-prestamos/panel-prestamos';
import { AdminApi } from '../../services/admin-api';
import { PrestamosStore } from '../../services/prestamos-store';
import { ConfigWidget } from '../../../../shared/interfaces/config-widget';
import { APP_CONFIG } from '../../../../core/config';

@Component({
  selector: 'app-admin-page',
  imports: [Dashboard, PanelPrestamos, GraficoGeneros],
  templateUrl: './admin-page.html',
})
export default class AdminPage {
  private readonly descargas = inject(Descargas);
  private readonly apiUrl = inject(APP_CONFIG).apiUrl;
  private readonly api = inject(AdminApi);
  /** El mismo store que el filtro del catálogo: una sola petición para las dos pantallas. */
  protected readonly generos = inject(GenerosStore);
  /** Préstamos de toda la biblioteca para el panel del personal (NgRx SignalStore). */
  protected readonly prestamos = inject(PrestamosStore);
  protected readonly descargando = signal(false);

  /** Libros por género para el gráfico: se recalcula cuando cambia la lista de géneros. */
  private readonly cuentas = rxResource({
    params: () => this.generos.lista(),
    stream: ({ params: generos }) => this.api.librosPorGenero(generos),
  });
  protected readonly librosPorGenero = computed(() =>
    this.cuentas.hasValue() ? this.cuentas.value() : [],
  );
  protected readonly widgets: ConfigWidget[] = [
    { id: 1, tipo: 'total', config: { total: 5, etiqueta: 'libros en el catálogo' } },
    { id: 2, tipo: 'aviso', config: { texto: '1 préstamo vence mañana' } },
    { id: 3, tipo: 'lista', config: { lineas: ['Dune', 'Fundación'] } },
  ];

  constructor() {
    this.generos.asegurarFrescos();
  }

  protected exportar(): void {
    this.descargando.set(true);
    this.descargas.descargar(`${this.apiUrl}/prestamos/exportar/`, 'prestamos.csv').subscribe({
      complete: () => this.descargando.set(false),
      error: () => this.descargando.set(false), // el aviso lo da el interceptor de errores
    });
  }
}
```

```html
<!-- features/admin/pages/admin-page/admin-page.html -->
<h1>Administración</h1>
<button id="exportar-prestamos" type="button" [disabled]="descargando()" (click)="exportar()">
  Descargar préstamos (CSV)
</button>
<app-panel-prestamos
  [prestamos]="prestamos.visibles()"
  [filtro]="prestamos.filtro()"
  [busqueda]="prestamos.busqueda()"
  [cargando]="prestamos.cargando()"
  [error]="prestamos.error()"
  [totalVencidos]="prestamos.totalVencidos()"
  (cambiarFiltro)="prestamos.cambiarFiltro($event)"
  (buscar)="prestamos.buscar($event)"
  (devolver)="prestamos.devolver($event)"
/>
<app-dashboard [widgets]="widgets" />
<h2>Géneros ({{ generos.lista().length }})</h2>
<ul class="generos">
  @for (g of generos.lista(); track g.id) {
    <li>{{ g.nombre }}</li>
  }
</ul>
<!-- el gráfico (y los ~205 kB de Chart.js, ~60 kB transferidos) solo se descargan al llegar a él (@defer, módulo 57) -->
@defer (on viewport) {
  <app-grafico-generos [filas]="librosPorGenero()" />
} @placeholder (minimum 300ms) {
  <div class="esqueleto-grafico" style="height: 18rem"></div>
} @loading (after 100ms; minimum 500ms) {
  <p aria-busy="true">Cargando gráfico…</p>
} @error {
  <p>No se pudo cargar el gráfico.</p>
}
```

**5. Instancias vivas tras entrar y salir 10 veces:**

```python
# scripts/comprobar-grafico.py
"""Módulo 61: el gráfico de /admin no deja instancias de Chart.js vivas al entrar y salir.
Necesita ng serve en :4200 (en desarrollo existe `ng.getComponent`) y Django en :8000.

⚠️ Las idas y venidas se hacen DENTRO de la página (un solo evaluate). Si se hacen con
pg.click()/wait_for_selector(), Playwright guarda referencias a los elementos que encuentra
("DevTools console" en el heap snapshot) y parece que la app pierde nodos aunque no sea así.
"""
import time
from playwright.sync_api import sync_playwright

B = "http://localhost:4200"
CICLOS = """async ([n, esperarGrafico]) => {
  const hasta = (cond) => new Promise(ok => { const t = setInterval(() => { if (cond()) { clearInterval(t); ok(); } }, 30); });
  const ir = (r) => { history.pushState({}, '', r); dispatchEvent(new PopStateEvent('popstate', { state: {} })); };
  for (let i = 0; i < n; i++) {
    ir('/admin'); await hasta(() => document.querySelector('mat-sidenav-content h1')?.textContent.includes('Administración'));
    // bajar hasta el gráfico (el scroll está en <mat-sidenav-content>): dispara el @defer (on viewport)
    await hasta(() => { document.querySelector('mat-sidenav-content').scrollTop = 1e6; return !!document.querySelector('app-grafico canvas'); });
    // la mitad de las veces se sale enseguida, mientras Chart.js aún se está cargando/creando
    if (esperarGrafico || i % 2 === 0) await new Promise(r => setTimeout(r, 600));
    ir('/catalogo'); await hasta(() => document.querySelector('app-libro-card'));
  }
}"""

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 800})
    cdp = pg.context.new_cdp_session(pg); cdp.send("Performance.enable")

    def vivos(var):
        cdp.send("HeapProfiler.collectGarbage")
        proto = cdp.send("Runtime.evaluate", {"expression": f"window.{var}"})["result"]["objectId"]
        arr = cdp.send("Runtime.queryObjects", {"prototypeObjectId": proto})["objects"]["objectId"]
        n = cdp.send("Runtime.callFunctionOn", {"objectId": arr, "functionDeclaration": "function(){return this.length}", "returnByValue": True})["result"]["value"]
        cdp.send("Runtime.releaseObject", {"objectId": arr}); cdp.send("Runtime.releaseObject", {"objectId": proto})
        return n

    def metricas():
        cdp.send("HeapProfiler.collectGarbage"); cdp.send("HeapProfiler.collectGarbage")
        m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
        return int(m["JSEventListeners"]), int(m["Nodes"])

    for _ in range(3):  # el login admite 5 intentos por minuto (módulo 36)
        pg.goto(f"{B}/login"); pg.locator("input[type=email]").wait_for()
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]"); pg.wait_for_timeout(3000)
        if "/catalogo" in pg.url: break
        time.sleep(61)

    pg.evaluate(CICLOS, [1, True]); pg.evaluate(CICLOS, [0, True])
    # una vez, para sacar los prototipos de Chart y de Grafico (y poder contar instancias vivas)
    pg.evaluate("""async () => {
      history.pushState({}, '', '/admin'); dispatchEvent(new PopStateEvent('popstate', { state: {} }));
      while (!document.querySelector('app-grafico canvas')) { document.querySelector('mat-sidenav-content').scrollTop = 1e6; await new Promise(r => setTimeout(r, 50)); }
      await new Promise(r => setTimeout(r, 600));
      const g = ng.getComponent(document.querySelector('app-grafico'));
      window.__pGraf = Object.getPrototypeOf(g); window.__pChart = Object.getPrototypeOf(g.grafico);
      window.__etiqueta = document.querySelector('app-grafico canvas').getAttribute('aria-label');
      window.__tabla = document.querySelector('app-grafico-generos details').textContent.replace(/\\s+/g, ' ');
      history.pushState({}, '', '/catalogo'); dispatchEvent(new PopStateEvent('popstate', { state: {} }));
      while (!document.querySelector('app-libro-card')) await new Promise(r => setTimeout(r, 50));
    }""")
    print("Gráfico:", pg.evaluate("window.__etiqueta"), "|", pg.evaluate("window.__tabla")[:100])
    antes = metricas()
    print("Antes: objetos Chart vivos =", vivos("__pChart"), "| componentes Grafico vivos =", vivos("__pGraf"))
    pg.evaluate(CICLOS, [10, False])
    despues = metricas()
    print(f"Tras 10 entradas y salidas: objetos Chart vivos = {vivos('__pChart')}, componentes Grafico vivos = {vivos('__pGraf')}")
    print(f"listeners {antes[0]} → {despues[0]} | nodos DOM {antes[1]} → {despues[1]}")
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> Gráfico: Libros del catálogo por género | Ver los datosGéneroLibrosCiencia ficción5160Ensayo4845Infantil4931Novela4991Poesía5073
> Antes: objetos Chart vivos = 0 | componentes Grafico vivos = 0
> Tras 10 entradas y salidas: objetos Chart vivos = 0, componentes Grafico vivos = 0
> listeners 135 → 135 | nodos DOM 854 → 854
> ```
>
> Por qué el *script* navega dentro de la página: si las idas y venidas se hacen con `pg.click()` y `wait_for_selector()`, los nodos suben unos 180 por ciclo, en **todas** las páginas, también sin gráfico, y parece un *memory leak* gravísimo. Un *heap snapshot* muestra que los nodos "perdidos" los retiene `(Global handles) / DevTools console`: son las referencias que Playwright guarda de los elementos que espera o pulsa. Con las navegaciones hechas dentro de la página (un solo `evaluate`), los nodos se quedan en 854 → 854. Lección: antes de culpar a la app, comprueba que no es el instrumento de medida (el mismo aviso vale para las extensiones de DevTools abiertas).

Tests: 171 en verde; *bundle* inicial 430 kB (+6 kB del *service worker*; el *snack bar* va aparte).
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué aporta una PWA y qué hace el *service worker* de Angular?
2. Diferencia entre las estrategias `performance` y `freshness`.
3. ¿Qué riesgos tiene cachear *responses* de la API en el *service worker*?
4. ¿Cómo avisarías al usuario de que hay una nueva versión?
5. ¿Qué cuatro cosas debe hacer un *component* que envuelve una librería de gráficos?
6. ¿Por qué en zoneless los *events* de una librería externa pueden no actualizar la *view*?
