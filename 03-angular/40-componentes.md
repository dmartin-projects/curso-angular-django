# 40 · Proyecto y components

> **Objetivo:** entender cómo está hecho un proyecto Angular 22 y dominar la pieza básica: el ***standalone component***. *Templates* y *data binding*, el *control flow* (`@if`, `@for` con `track`, `@switch`, `@let`), *styles* y *view encapsulation*, el *host element*, *events* y el *lifecycle*, con las convenciones actuales de la *style guide*.
>
> **Documentación oficial:** [Angular: Essentials](https://angular.dev/essentials) · [Components](https://angular.dev/guide/components) · [Template syntax](https://angular.dev/guide/templates) · [Control flow](https://angular.dev/guide/templates/control-flow) · [Host elements](https://angular.dev/guide/components/host-elements) · [Lifecycle](https://angular.dev/guide/components/lifecycle) · [Style guide](https://angular.dev/style-guide) · [CLI](https://angular.dev/tools/cli)
>
> Versión usada: **Angular 22.2** (TypeScript 6, Vitest, Node 24).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de Angular: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La lista de movimientos de Gastos. Cada movimiento es una fila: concepto, importe en rojo o verde y un botón "Borrar". Hazla con JavaScript a mano (`document.createElement`, `innerHTML`, `addEventListener`) y aparecen tres problemas:

1. **Mantener la pantalla al día es cosa tuya.** Borras un movimiento: hay que quitarlo del array, quitar su `<div>`, recalcular el total de arriba y el contador. Si olvidas un paso, la pantalla miente.
2. **Nada se reutiliza.** El importe con color sale en la lista, en el dashboard y en el detalle de un ticket. Copias el HTML tres veces y, el día que cambia, lo cambias en tres sitios.
3. **Todo se pisa con todo.** Un `h3 { color: red }` pensado para las filas pinta de rojo todos los `h3` de la página. Un *listener* que no quitas sigue vivo cuando la fila ya no existe.

Angular lo resuelve con una sola idea: el ***component***. **Un trozo de pantalla con su HTML (el *template*), su lógica (una *class*) y su CSS (los *styles*), que se usa como una etiqueta más: `<app-importe [valor]="m.importe" />`.** Tú describes qué se ve según el *state* y Angular crea y actualiza el DOM (*Document Object Model*, problema 1). Cada component se reutiliza donde haga falta (2). Y sus *styles* y *listeners* son suyos y desaparecen con él (3).

### La idea en una imagen

![Un component: class, template y styles unidos por @Component](img/40-anatomia.svg)

- La **class** guarda el *state* (`libro`, `agotado`) y la lógica (`onReservar()`). Es TypeScript normal.
- El ***template*** dice qué se pinta. Se conecta con la class mediante *data binding*: `{{ }}` y `[prop]` llevan datos de la class al DOM; `(event)` trae de vuelta lo que hace el usuario.
- Los ***styles*** solo afectan a su template: es la ***view encapsulation***.
- **`@Component()`** une las tres piezas y les da un **`selector`**. En el DOM, la etiqueta `<app-libro-card>` es el ***host element***: la caja que envuelve todo lo que pinta el component.
- Una app Angular es un **árbol de components**: `App` contiene `CatalogoPage` (la página del catálogo), que contiene un `LibroCard` por libro. Cómo se pasan datos entre ellos es el módulo 42.

La diferencia de fondo es pasar de ***imperative*** (tú das las órdenes al DOM, paso a paso) a ***declarative*** (tú dices cómo debe verse; Angular calcula los cambios):

| | JavaScript a mano | Component de Angular |
|---|---|---|
| Pintar una lista | Recorres el array y creas nodos | `@for` en el template |
| Cambia un dato | Buscas el nodo y lo modificas | Cambias el *state*; Angular hace el *render* |
| Reutilizar una pieza | Copias el HTML | `<app-libro-card />` donde haga falta |
| CSS | Global: todo afecta a todo | Encapsulado en su component |
| *Listeners* | Los quitas tú (o tienes un *memory leak*) | Se eliminan al destruirse el component |

### Pruébalo: cambias el *state*, Angular pinta

Un component mínimo dentro de un test.

> 📁 **Dónde:** en una app de laboratorio, `~/cursos/labs/angular-lab/`, fuera de la biblioteca. Es la que usan todos los labs de Angular del curso; créala una vez: `mkdir -p ~/cursos/labs && cd ~/cursos/labs && ng new angular-lab --style=css --ssr=false --ai-config=none`. Después, dentro de `angular-lab/`, crea `src/app/lista.spec.ts` con el código de abajo y lánzalo con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/lista.spec.ts con el código de abajo
ng test --watch=false --include=src/app/lista.spec.ts --reporters=verbose   # verbose: para ver los console.log
```

```ts
// src/app/lista.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

interface Libro { id: number; titulo: string }

@Component({
  selector: 'app-lista',
  template: `
    <p>{{ libros().length }} libros</p>
    <ul>
      @for (l of libros(); track l.id) {
        <li>{{ l.titulo }}</li>
      }
    </ul>
  `,
})
class Lista {
  readonly libros = signal<Libro[]>([{ id: 1, titulo: 'Dune' }, { id: 2, titulo: 'Solaris' }]);
}

it('Angular pinta el DOM a partir del state', async () => {
  const fixture = TestBed.createComponent(Lista);
  await fixture.whenStable();
  const el: HTMLElement = fixture.nativeElement;
  const antes = [...el.querySelectorAll('li')];
  console.log('1.er render:', el.querySelector('p')!.textContent, antes.map((li) => li.textContent));

  // Llega otra response del servidor: objetos NUEVOS, los mismos id y uno más
  fixture.componentInstance.libros.set([
    { id: 1, titulo: 'Dune' }, { id: 2, titulo: 'Solaris' }, { id: 3, titulo: 'Ubik' },
  ]);
  await fixture.whenStable();
  const despues = [...el.querySelectorAll('li')];
  console.log('2.º render:', el.querySelector('p')!.textContent, despues.map((li) => li.textContent));
  console.log('<li> reutilizados:', despues.filter((li) => antes.includes(li)).length, 'de', despues.length);
});
```

```text
1.er render: 2 libros [ 'Dune', 'Solaris' ]
2.º render: 3 libros [ 'Dune', 'Solaris', 'Ubik' ]
<li> reutilizados: 2 de 3
```

Lo que tienes que ver:

- **No tocas el DOM en ningún momento**: solo haces `libros.set(...)`. El `<p>` y los `<li>` se actualizan solos porque el template lee el *signal* `libros()` (módulo 41).
- **`reutilizados: 2 de 3`**: gracias a `track l.id`, Angular reconoce que Dune y Solaris ya estaban, aunque sean objetos nuevos, y solo crea el `<li>` de Ubik.
- Cambia `track l.id` por `track l` y vuelve a lanzarlo: **`reutilizados: 0 de 3`**. Con `track l` compara por referencia, y cada *response* HTTP trae objetos nuevos: destruye y recrea toda la lista.

![Qué <li> se reutilizan con track l.id y con track l](img/40-track.svg)

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `selector` con prefijo (`app-…`) | Usar el component como una etiqueta | Sin prefijo, puede chocar con una etiqueta HTML o de una librería |
| `imports: [...]` | Declarar qué components, *directives* y *pipes* usa el template | Error de compilación: *"'app-x' is not a known element"* |
| `{{ }}` y `[prop]` | Llevar datos de la class al DOM | Actualizar el DOM a mano cada vez que cambia un dato |
| `(event)` | Reaccionar a lo que hace el usuario | `addEventListener` a mano, y quitarlo a mano |
| `@if` / `@for` (*control flow*) | Pintar según el *state* | Crear y borrar nodos a mano |
| `track` en `@for` | Reutilizar el DOM de cada elemento | No compila: es obligatorio. Y con `track item` sobre datos de HTTP, se recrea toda la lista |
| *View encapsulation* | Que el CSS no se escape | El estilo de una tarjeta rompe otra pantalla |
| `host: {…}` | Clases, atributos y *listeners* en la propia etiqueta | Un `<div>` envoltorio de más, o `@HostBinding`/`@HostListener` antiguos |
| `afterNextRender()` | Código que necesita el DOM ya pintado (un gráfico) | El `<canvas>` aún no existe, o mide 0 px |

### Dónde lo verás en Gastos

- **El importe con color** (`shared/components/importe/importe.ts`, módulo 80): el component más pequeño de Gastos. Un `input` con el importe, el *pipe* `currency` y un `host` que pone la clase `text-gasto` o `text-ingreso`. Lo reutilizan la lista de movimientos, el dashboard, los tickets y las importaciones.
- **La lista de hogares** (`features/hogares/pages/lista-hogares/lista-hogares.ts`, módulo 80): `@for (h of store.hogares(); track h.id)` pinta un enlace por hogar, y `@empty` invita a crear el primero.
- **Los gráficos** (`shared/components/grafico/grafico.ts`, módulo 81): `afterNextRender` crea el gráfico de Chart.js cuando el `<canvas>` ya existe, y `DestroyRef.onDestroy` lo destruye al salir.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Cambias el título de un libro en el <i>state</i> del component. ¿Quién actualiza el <code>&lt;h3&gt;</code>?</summary>

Angular. El template lo lee con `{{ }}` y, como el dato es un *signal*, Angular sabe que ha cambiado y vuelve a pintar ese component (*change detection*, módulo 49). Tú nunca tocas el DOM.
</details>

<details>
<summary>2. Usas <code>&lt;app-libro-card&gt;</code> en un template y el compilador dice <i>"is not a known element"</i>. ¿Qué falta?</summary>

Añadir `LibroCard` a los `imports` del component que lo usa. Un *standalone component* declara él mismo todo lo que usa su template; no hay un `NgModule` que lo haga por él.
</details>

<details>
<summary>3. La lista de movimientos se refresca desde la API cada 30 segundos. ¿<code>track m</code>, <code>track $index</code> o <code>track m.id</code>?</summary>

`track m.id`. Con `track m` cada *refresh* recrea toda la lista (son objetos nuevos). Con `track $index` reutiliza por posición: si entra un movimiento nuevo arriba, cada `<li>` pasa a mostrar otro movimiento, y un menú abierto o el foco se quedan en la fila equivocada.
</details>

<details>
<summary>4. Pones <code>h3 { color: red }</code> en <code>libro-card.scss</code>. ¿Se ponen rojos todos los <code>h3</code> de la página?</summary>

No. Con la *view encapsulation* por defecto (`Emulated`), Angular marca los nodos del component con un atributo único (`_ngcontent-xyz`) y reescribe el selector como `h3[_ngcontent-xyz]`. Si el padre quiere personalizar al hijo, la forma limpia son las *CSS variables* (§6).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué ha cambiado en el Angular moderno (§1), cómo es un proyecto y cómo se organiza por *features* (§2), la anatomía de un component (§3), el *data binding* (§4), el *control flow* con `track` (§5), los *styles* y la *encapsulation* (§6), el *host element* (§7), el *lifecycle* (§8) y las fronteras entre capas, comprobadas por ESLint (§9). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Qué es Angular hoy

Angular ha cambiado mucho desde la época de los `NgModule`, Zone.js y `*ngIf`. Si estás "oxidado", estos son los cambios que más te afectan:

| Antes (≤ v15) | Ahora (v22) |
|---|---|
| `NgModule` obligatorio | **Standalone components** (por defecto; `NgModule` sigue existiendo pero ya no se usa en proyectos nuevos) |
| Zone.js detecta cambios "mágicamente" | **Zoneless**: los cambios se notifican con **signals** (por defecto desde v21) |
| *Change detection* `Default` | **`OnPush` por defecto** (v22). `Default` se llama ahora `Eager` |
| `*ngIf`, `*ngFor`, `[ngSwitch]` | **`@if`, `@for`, `@switch`** (*built-in control flow*) |
| `@Input()`, `@Output()`, `@ViewChild()` | **`input()`, `output()`, `model()`, `viewChild()`** basados en signals |
| *Constructor injection* | **`inject()`** |
| `@Injectable({providedIn: 'root'})` | También **`@Service()`** (v22) |
| *Reactive forms* | Siguen, y además **Signal Forms** (estables en v22) |
| Karma + Jasmine | **Vitest** |
| `ng build` con webpack | **esbuild + Vite** (`@angular/build`) |

Todo el curso usa el Angular actual. Cuando veas código antiguo (en Stack Overflow, en proyectos heredados), sabrás traducirlo.

## 2. Crear y recorrer el proyecto

```bash
ng new frontend --style=scss --ssr=false     # SSR lo veremos en el módulo 58
cd frontend
ng serve --host 0.0.0.0                      # http://localhost:4200, recarga en caliente
```

> 💡 La primera vez que usas `ng` en una máquina, pregunta si quieres compartir datos de uso con Google. Si respondes dentro de un proyecto, `ng` guarda la respuesta en `angular.json` (`"analytics": false`) y, de paso, lo reescribe con su propio formato: el `prettier --check` del CI fallará en ese archivo. Pasa `npx prettier --write angular.json`, o evita la pregunta: `ng analytics disable --global` una vez en tu máquina, o la variable de entorno `NG_CLI_ANALYTICS=false` (el Dev Container de Gastos, módulo 71, ya la trae).

```
frontend/
├── angular.json            # configuración del CLI (build, serve, test, budgets…)
├── package.json
├── tsconfig.json           # TypeScript estricto + opciones del compilador de Angular
├── public/                 # archivos estáticos que se copian tal cual (favicon, imágenes)
└── src/
    ├── index.html          # la única página HTML
    ├── main.ts             # arranque: bootstrapApplication(App, appConfig)
    ├── styles.scss         # estilos globales
    └── app/
        ├── app.ts          # componente raíz
        ├── app.html
        ├── app.scss
        ├── app.config.ts   # providers de la aplicación (router, http, …)
        └── app.routes.ts   # rutas
```

```ts
// src/main.ts
import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';

bootstrapApplication(App, appConfig).catch((err) => console.error(err));
```

```ts
// src/app/app.config.ts
import { ApplicationConfig, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter } from '@angular/router';
import { routes } from './app.routes';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),   // errores no capturados → ErrorHandler
    provideRouter(routes),
    // provideHttpClient(...) en el módulo 51
  ],
};
```

No hay `provideZonelessChangeDetection()` ni `zone.js` en `polyfills`: **zoneless es lo predeterminado**. Zone.js era la librería con la que Angular se enteraba de que "algo había pasado" (un clic, un *timer*, una respuesta) para revisar la pantalla. Ya no se usa: los *signals* avisan de qué ha cambiado (módulos 41 y 49).

### La arquitectura del proyecto: por *features*

Antes del primer component, **dónde va cada archivo**. La *style guide* recomienda organizar **por *feature*** (funcionalidad), no por tipo de archivo. La biblioteca lo hace así desde el principio: una carpeta por *feature* (catálogo, préstamos, gastos, administración…) y, dentro de cada una, **las mismas cuatro capas**. Lo que existe una sola vez en la app va a `core/`; lo reutilizable sin dominio, a `shared/`.

![El árbol de src/app: core, shared y una carpeta por feature](img/40-arbol.svg)

```text
src/app/
├── app.ts · app.html · app.config.ts · app.routes.ts    la composición: providers y rutas de primer nivel
├── core/                   una vez en toda la app: auth/, http/ (interceptors), api/ (tipos), layout/,
│                           y los services globales (carrito/, generos/, avisos/…), cada uno con
│                           sus tipos en su interfaces/ (core/carrito/interfaces/carrito.models.ts)
├── shared/                 reutilizable SIN dominio: no conoce features ni core
│   ├── components/         tarjeta/, lista/, paginador/, confirmar/…
│   ├── directives/         autofocus, resaltar, tooltip…
│   ├── pipes/              iban, tamano-archivo, tiempo-relativo…
│   ├── interfaces/         tipos genéricos, un archivo por tipo (opcion.ts, datos-confirmar.ts…)
│   └── utils/              funciones puras (operators de RxJS, descargas…)
├── features/
│   └── catalogo/
│       ├── pages/catalogo-page/            la pantalla del catálogo
│       │   ├── catalogo-page.ts
│       │   ├── catalogo-page.html
│       │   ├── catalogo-page.scss
│       │   └── catalogo-page.spec.ts
│       ├── components/libro-card/          una tarjeta: recibe un libro y avisa al reservar
│       ├── components/panel-filtros/
│       ├── services/                       catalogo-api.ts: el HTTP de la feature (módulo 50)
│       ├── interfaces/catalogo.models.ts   Libro y el resto de modelos
│       └── catalogo.routes.ts              sus rutas (módulo 50)
├── labs/                   los laboratorios de los módulos (fugas, detección…): no son producto
└── testing/                utilidades de los tests (solo las importan los *.spec.ts)
```

| Capa | Qué contiene | Ejemplo en la biblioteca |
|---|---|---|
| `pages/<pagina>/` | ***Smart components***: la pantalla (normalmente, una por *route*). Tiene el *state*, inyecta *services* y *stores*, coordina y pasa datos a sus *components* | `CatalogoPage`: los libros, los filtros y la página; decide qué hacer al reservar |
| `components/<componente>/` | ***Presentational components***: solo `input()`, `output()` y `model()`. No inyectan *services* de datos ni `HttpClient` | `LibroCard`: recibe un `libro` y emite `reservar` |
| `services/` | ***Data-access***: el único sitio con HTTP de la *feature* (`<feature>-api.ts`), sus *resources* y sus *stores* | `CatalogoApi` (módulo 50): libros, detalle, alta, portada |
| `interfaces/` | Los modelos y tipos de la *feature* (y los tipos de la API que necesitan sus *components*) | `Libro`, `FiltrosLibro` |
| `<feature>.routes.ts` | Las *routes* de la *feature*, si tiene varias bajo un prefijo | `catalogo.routes.ts`: lista, detalle, alta (módulo 50) |

Una carpeta por *component*: `nombre.ts`, `nombre.html`, `nombre.scss` solo si tiene *styles*, y `nombre.spec.ts` al lado.

**Por *features*, no por tipo.** La alternativa clásica es agrupar por tipo: `components/`, `services/`, `models/`. Funciona con diez archivos; con cien, **cambiar una pantalla toca cinco carpetas** y nada impide que el *service* de préstamos acabe usando el del catálogo "porque estaba a mano". Por *features*:

- **Todo lo de una funcionalidad está junto.** Para entender o borrar "préstamos" basta con una carpeta.
- **Las dependencias se ven en las rutas de los `import`.** `'../../../prestamos/…'` desde el catálogo salta a la vista (y ESLint lo rechaza, §9).
- **Cada *feature* se carga con *lazy loading*** (módulo 50): `app.routes.ts` solo conoce sus *pages* y sus `*.routes.ts`.

La división en capas tiene reglas (qué puede importar cada una) y una comprobación automática con ESLint: las verás en el §9, cuando ya sepas qué es un *component*.

> 📝 **Nombres (*style guide* desde v20):** los archivos ya no llevan el sufijo `.component.ts` ni la class el sufijo `Component`: `libro-card.ts` con `export class LibroCard`. Para *services*, `catalogo-api.ts` con `CatalogoApi`. El CLI (`ng g c`) ya genera así. En proyectos antiguos verás `libro-card.component.ts`/`LibroCardComponent`; ambos funcionan.

## 3. Anatomía de un component

```bash
ng g c features/catalogo/components/libro-card
```

```ts
// libro-card.ts
import { Component, input, output } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Libro } from '../../interfaces/catalogo.models';

@Component({
  selector: 'app-libro-card',
  imports: [DatePipe],                   // lo que usa la plantilla: componentes, directivas, pipes
  templateUrl: './libro-card.html',
  styleUrl: './libro-card.scss',
})
export class LibroCard {
  readonly libro = input.required<Libro>();
  readonly reservar = output<number>();

  protected onReservar(): void {
    this.reservar.emit(this.libro().id);
  }
}
```

```html
<!-- libro-card.html -->
<article class="card">
  <h3>{{ libro().titulo }}</h3>
  <p class="autores">{{ libro().autores.join(', ') }}</p>
  <p>Publicado: {{ libro().publicado | date: 'longDate' }}</p>
  <button type="button" (click)="onReservar()" [disabled]="libro().ejemplares_disponibles === 0">
    Reservar
  </button>
</article>
```

```html
<!-- uso desde el padre -->
<app-libro-card [libro]="libro" (reservar)="reservar($event)" />
```

- **Standalone** por defecto: el component declara sus dependencias en `imports`.
- El `selector` usa un prefijo (`app-`) para no chocar con elementos HTML.
- `input.required<Libro>()` declara un dato que **debe** dar el padre (`[libro]="…"`). Lo que devuelve es un *signal*: se lee llamándolo, `libro()`. `output<number>()` declara un evento; `reservar.emit(id)` lo lanza y el padre lo escucha con `(reservar)="…"`. El detalle, en el módulo 41.
- `protected` para lo que solo usa el template: el template puede acceder a miembros `protected`, y así queda claro que no es API pública del component.
- *Self-closing tags* (`<app-libro-card />`) para components sin contenido.

> 🔎 En Angular 22 este component ya es **`OnPush`** sin escribir `changeDetection`: solo se vuelve a pintar cuando cambia un `input`, ocurre un *event* dentro de él o cambia un signal que lee su template. Es lo que queremos (módulo 49).

### Template y *styles*: en su archivo (`templateUrl`) o *inline* (`template`)

El template y los *styles* pueden ir en archivos aparte o dentro del propio `.ts`:

```ts
// en su archivo: lo que genera ng g c
templateUrl: './libro-card.html',
styleUrl: './libro-card.scss',

// inline, dentro del .ts
template: `<h3>{{ libro().titulo }}</h3>`,
styles: `h3 { margin: 0; }`,
```

Las dos formas funcionan igual: el compilador de Angular convierte el template en código en los dos casos, y la documentación deja elegir una forma para todo el proyecto o para cada component. **En los proyectos del curso (la biblioteca y Gastos), cada component lleva su template en un `.html` y, si tiene *styles* propios, un `.scss`:**

- Es lo que genera `ng generate component`: `libro-card.ts`, `libro-card.html`, `libro-card.scss` y `libro-card.spec.ts`. Lo *inline* hay que pedirlo (`--inline-template`, `--inline-style`).
- ***Separation of concerns***: la lógica en el `.ts` y lo que se ve en el `.html`. Sesenta líneas de HTML dentro de una *template string* se leen mal.
- El editor y prettier tratan el `.html` como HTML: resaltado, autocompletado y formato con el *parser* `angular` (el `overrides` del `.prettierrc` que crea `ng new`).
- *Diffs* más limpios: un cambio de maquetación toca el `.html`; uno de lógica, el `.ts`.
- **Sin *styles* propios, sin archivo:** ni `.scss` vacío ni `styleUrl` (`ng g c … --style=none`).

*Inline* se queda para lo diminuto: el component de usar y tirar de un test (un *test host*, módulo 62) o un ejemplo de un solo archivo, como los "Pruébalo" de las secciones 0.

Los archivos de un component se llaman igual, cambia la extensión, y viven en la misma carpeta: es la regla de la *style guide* (`user-profile.ts`, `user-profile.html`, `user-profile.css`). Las rutas de `templateUrl` y `styleUrl` son relativas a esa carpeta. `styleUrl` (un archivo) y `styles` como *string* existen desde Angular 17; `styleUrls: [...]` sigue funcionando para varios archivos.

## 4. *Data binding*

| Sintaxis | Dirección | Ejemplo |
|---|---|---|
| `{{ expr }}` | component → *view* (texto) | `{{ libro().titulo }}` |
| `[propiedad]="expr"` | component → *DOM property* o input | `[disabled]="cargando()"`, `[libro]="l"` |
| `[attr.nombre]` | → *HTML attribute* | `[attr.aria-label]="etiqueta()"` |
| `[class.nombre]` / `[class]` | → clases | `[class.agotado]="sinStock()"` |
| `[style.prop]` | → *styles* | `[style.width.%]="progreso()"` |
| `(evento)="sentencia"` | *view* → component | `(click)="guardar()"`, `(keyup.enter)="buscar()"` |
| `[(prop)]` | *Two-way binding* | `[(valor)]="cantidad"` (con `model()`, módulo 41) |
| `#ref` | *Template reference variable* | `<input #q (keyup.enter)="buscar(q.value)">` |
| `$event` | Lo que trae el evento | En un `output`, el valor emitido (`reservar.emit(7)` → `$event` es `7`); en un evento del DOM, el objeto `Event` |

`[disabled]` escribe la **propiedad** del nodo. Algunos atributos no tienen propiedad equivalente (`aria-*`, `colspan`, `data-*`): para esos, `[attr.nombre]`; con `null`, el atributo se quita.

```html
<input
  #busqueda
  type="search"
  [value]="termino()"
  (input)="termino.set(busqueda.value)"
  (keydown.escape)="termino.set('')"
  [attr.aria-describedby]="'ayuda-busqueda'"
/>
<p [class.vacio]="resultados().length === 0" [style.opacity]="cargando() ? 0.5 : 1">
  {{ resultados().length }} resultados
</p>
```

- Para leer el valor de un elemento, una *template reference variable* (`#busqueda` → `busqueda.value`), tipada como `HTMLInputElement`. Evita `$any($event.target).value`: `$event.target` es de tipo `EventTarget`, que no tiene `.value`, y de ahí la tentación de `$any(...)`, que apaga el *type checking* del template justo donde más ayuda (*strict templates*).
- Las *template expressions* deben ser **simples y sin *side effects***. La lógica, en el component (con `computed`, módulo 41).
- `[class]="{ activo: esActivo(), deshabilitado: !habilitado() }"` acepta objetos, igual que `[style]`. `ngClass`/`ngStyle` ya no hacen falta.
- Los templates admiten cada vez más JavaScript: *template literals* (`` `Hola ${nombre()}` ``, desde v19.2), `typeof`, `**` e `in` (v20) y, desde v21/22, *spread* (`[...lista(), x]`) y *arrow functions* sencillas (`reduce((s, l) => s + l.importe, 0)`; 🔎 comprobado en 22.2). Úsalos con moderación.

## 5. *Control flow*

### `@if`

```html
@if (prestamo(); as p) {
  <p>Devuélvelo antes del {{ p.fecha_limite | date }}</p>
} @else if (cargando()) {
  <app-spinner />
} @else {
  <p>No tienes préstamos.</p>
}
```

`as` guarda el valor (ya comprobado como *truthy*) en una variable local.

### `@for` con `track` (obligatorio)

```html
<ul>
  @for (libro of libros(); track libro.id; let i = $index, ultimo = $last) {
    <li [class.ultimo]="ultimo">{{ i + 1 }}. {{ libro.titulo }}</li>
  } @empty {
    <li>No hay libros que coincidan.</li>
  }
</ul>
```

- `track` dice a Angular **cómo identificar cada elemento** para reutilizar el DOM cuando la lista cambia. Usa un id estable (`libro.id`). `track $index` solo para listas que nunca se reordenan; `track libro` (por referencia) hace que cada nueva *response* HTTP **recree todo el DOM** de la lista, porque son objetos nuevos.
- Variables: `$index`, `$first`, `$last`, `$even`, `$odd`, `$count`.
- `@empty` para la lista vacía.

### `@switch`

```html
@switch (prestamo().estado) {
  @case ('activo') { <span class="badge verde">Activo</span> }
  @case ('vencido') { <span class="badge rojo">Vencido</span> }
  @default { <span class="badge">Devuelto</span> }
}
```

### `@let`: variables en el template

```html
@let usuario = auth.usuario();
<!-- admisible: una suma de una línea; si crece, a un computed -->
@let total = carrito().reduce((s, l) => s + l.importe, 0);

@if (usuario) {
  <p>Hola, {{ usuario.nombre }}. Total: {{ total | currency: 'EUR' }}</p>
}
```

Evita repetir la misma expresión (y leer varias veces el mismo signal). Las variables `@let` son *read-only* y su *scope* es el bloque donde se declaran.

> 📝 `*ngIf`, `*ngFor` y `*ngSwitch` están ***deprecated*** desde v20. `ng generate @angular/core:control-flow` migra un proyecto antiguo automáticamente.

## 6. *Styles* y *view encapsulation*

```scss
// libro-card.scss
:host {                              // el propio elemento <app-libro-card>
  display: block;                    // un elemento que el navegador no conoce es inline: sin esto, ni width ni margin
  container-type: inline-size;       // la tarjeta responde a SU ancho, no al de la ventana (container queries, módulo 56)
}
:host(.destacado) { border: 2px solid gold; }    // cuando el host tiene la clase
.card { padding: 1rem; border-radius: 8px; }
h3 { margin: 0; }                    // solo afecta a los h3 de ESTE componente
```

Por defecto (`ViewEncapsulation.Emulated`), Angular añade atributos únicos (`_ngcontent-xyz`) para que los *styles* de un component **no se escapen** ni afecten a otros.

| `encapsulation` | Efecto |
|---|---|
| `Emulated` (por defecto) | *Styles* aislados mediante atributos |
| `None` | *Styles* **globales** (se aplican a toda la app). Útil para *themes* de librerías externas; con cuidado |
| `ShadowDom` | Shadow DOM real del navegador. Aislamiento total (los *global styles* tampoco entran) |
| `ExperimentalIsolatedShadowDom` | Variante más estricta para *web components* |

- Los *styles* que afectan a toda la app (tipografía, *CSS variables*, *reset*) van en `styles.scss`.
- Para personalizar un *child component* desde fuera, usa **CSS variables** (`--card-padding`) que el hijo lee: es la forma limpia de "atravesar" la *encapsulation*, porque las *custom properties* se heredan por el DOM y la *encapsulation* no las para. `::ng-deep` existe pero está *deprecated* desde hace años; evítalo.

  ```scss
  // libro-card.scss (el hijo)
  :host { padding: var(--card-padding, 1rem); }      // 1rem si nadie la define
  // catalogo-page.scss (el padre)
  .rejilla { --card-padding: 1.25rem; }
  ```
- Tailwind se integra en el módulo 56.

## 7. El *host element*: `host` en lugar de `@HostBinding`/`@HostListener`

El component puede poner *attributes*, clases y escuchar *events* **en su propio elemento**:

```ts
@Component({
  selector: 'app-libro-card',
  host: {
    class: 'libro-card',                          // clase estática
    role: 'article',
    '[class.agotado]': 'agotado()',               // binding
    '[attr.aria-busy]': 'cargando()',
    '(click)': 'seleccionar()',                   // evento del host
    '(document:keydown.escape)': 'cerrar()',      // evento global (window:, document:, body:)
  },
  ...
})
export class LibroCard {
  readonly libro = input.required<Libro>();
  protected readonly agotado = computed(() => this.libro().ejemplares_disponibles === 0);
  ...
}
```

> 📝 La *style guide* recomienda la propiedad `host` frente a los *decorators* `@HostBinding` y `@HostListener`, que siguen funcionando y verás en código existente:
> ```ts
> @HostBinding('class.agotado') get agotado() { ... }
> @HostListener('document:keydown.escape') cerrar() { ... }
> ```
> Los *listeners* globales de `host` se eliminan solos al destruir el component: no hay *memory leak* (módulo 48).

## 8. *Lifecycle*

Con signals se usan mucho menos *hooks* que antes, pero conviene conocerlos:

| Hook | Cuándo | Uso típico hoy |
|---|---|---|
| `constructor` | Al crear la class | `inject()`, crear signals, `effect()` |
| `ngOnInit` | Tras recibir los inputs iniciales | Poco necesario: los inputs son signals y `computed`/`resource` reaccionan solos |
| `ngOnChanges` | Cambia un input | Casi nunca con `input()` (usa `computed`/`effect`) |
| `ngAfterViewInit` | La *view* y los hijos están creados | Integrar librerías de DOM (mejor `afterNextRender`) |
| `ngOnDestroy` | Antes de destruir | *Cleanup* (mejor `DestroyRef.onDestroy`, módulo 48) |
| `afterNextRender(fn)` | Tras el **siguiente** *render* | Medir el DOM, inicializar un gráfico, enfocar un elemento |
| `afterEveryRender(fn)` | Tras **cada** *render* | Sincronizar con el DOM (raro) |

```ts
@Component({
  selector: 'app-grafico',
  template: '<canvas #lienzo></canvas>',
})
export class Grafico {
  // viewChild('lienzo'): el elemento marcado con #lienzo en el template (módulo 41)
  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private chart?: Chart;

  constructor() {
    afterNextRender(() => {
      // aquí el <canvas> ya existe y tiene tamaño; solo se ejecuta en el navegador (no en SSR)
      this.chart = new Chart(this.lienzo().nativeElement, { ... });
    });
    inject(DestroyRef).onDestroy(() => this.chart?.destroy());
  }
}
```

## 9. Arquitectura: fronteras comprobadas por ESLint

En el §2 viste las carpetas y sus capas. Ahora que sabes qué es un *component*, las reglas que hay detrás y cómo se comprueban.

### *Smart* (*pages*) y *presentational* (*components*)

La *page* es la única que sabe de dónde salen los datos. Sus *components* reciben lo que pintan por `input()` y avisan por `output()`: se prueban sin HTTP, se reutilizan y no tienen sorpresas. En este módulo, `CatalogoPage` tiene la lista de libros (de momento, de prueba) y `LibroCard` solo pinta uno; en el 42 la página reparte su vista en más *presentational components* (`ListaLibros`, `FiltrosLibros`, `Paginador`).

Si un *component* necesita datos, se los da su *page*. Si dos *features* necesitan lo mismo: si es genérico, va a `shared/`; si es un *singleton* con *state* o con API, a `core/`. Así nacen, por ejemplo, `core/carrito/` (el carrito de reservas lo usan el catálogo y la barra lateral, módulo 41) y `core/generos/` (los géneros los usan el catálogo y la administración, módulo 52).

**El *state*, cada uno en su sitio:** el de una pantalla, en *signals* de su *page* (módulo 41); el compartido por varias pantallas, en un *service* con *signals* o un SignalStore de `core/` o de la *feature* (módulo 54); el que debe sobrevivir a un F5 o compartirse por enlace, en la URL (módulo 50). NgRx Store clásico (módulo 54) tiene sentido con mucho *client state* compartido entre *features* y la necesidad de DevTools o *time travel*.

### *Data-access*: el HTTP, solo en los *services*

`HttpClient`, `httpResource` y los `HttpContext` viven en `features/<feature>/services/` y en `core/` (interceptors, *session*, datos de toda la app). Las *pages* piden al *service* de su *feature* (`inject(CatalogoApi).libroResource(id)`, módulo 50). Cambiar un *endpoint* toca un archivo; probar una *page* es responder con `HttpTestingController` o dar un *service* falso.

### Cada tipo, en su sitio

Las capas dicen dónde va el código; los tipos y las constantes también tienen sitio fijo, para que nadie busque "¿dónde estaba `Libro`?" ni se encuentre el mismo `300` en cuatro archivos:

| Qué | Dónde | Ejemplo en la biblioteca |
|---|---|---|
| Un tipo de una *feature* | `features/<f>/interfaces/<f>.models.ts`; nunca en su *service*, *page* o *component* | `Libro`, `FiltrosLibro` (catálogo) |
| Un tipo genérico, sin dominio | `shared/interfaces/`, un archivo por tipo | `Opcion` (módulo 41), `DatosConfirmar` (55) |
| Un tipo de la API | `core/api/tipos.ts`, alias del esquema generado (módulo 51) | `LibroLista`, `Prestamo` |
| Un tipo de `core` | `core/<área>/interfaces/` | `LineaReserva` (`core/carrito/`), `AppConfig` (`core/interfaces/`) |
| El *state* privado de un *store* o un *service* | Junto a él: no lo usa nadie más | `EstadoHogar` en `hogar-store.ts` (módulo 54) |
| La URL de la API | `inject(APP_CONFIG).apiUrl` (módulo 45), nunca `'/api/v1'` escrito a mano | `private readonly base = inject(APP_CONFIG).apiUrl` |
| Una constante de toda la app | `core/config.ts`, con nombre | `RUTA_LOGIN` (módulo 50) |
| Una constante genérica | Junto a su utilidad, en `shared/utils/` | `RETARDO_BUSQUEDA_MS` (módulo 46) |

La excepción son `labs/`: cada laboratorio es un archivo suelto que se lee de arriba abajo en su módulo, con sus tipos dentro, y no es producto: ESLint solo deja que los importe `app` (sus rutas), ninguna *feature* ni `core`.

Los ejemplos cortos de la teoría (un `httpResource(() => '/api/v1/generos/')` para enseñar una API) van al grano; el código del proyecto, el de cada "Solución", sigue la tabla.

### Las reglas, comprobadas por ESLint

![Quién puede importar a quién: las dependencias permitidas y las prohibidas](img/40-fronteras.svg)

| Desde | Puede importar | No puede |
|---|---|---|
| `features/<f>/pages` | sus *components*, *services* e *interfaces*; `shared`; `core` | otras *features* |
| `features/<f>/components` | sus *interfaces* y otros *components* de su *feature*; `shared` | *services*, `HttpClient`, `core`, *pages*, otras *features* |
| `features/<f>/services` | sus *interfaces*; `core`; `shared/utils` y `shared/interfaces` | *pages*, *components*, otras *features* |
| `features/<f>/interfaces` | `core/api` (tipos), `shared/interfaces` | todo lo demás |
| `features/<f>/<f>.routes.ts` | sus *pages* y *services*; `core` (*guards*) | otras *features* |
| `shared/**` | `shared/**` | `features/**`, `core/**` |
| `core/**` | `core/**`, `shared/**` | `features/**` |
| `labs/**` | `core`, `shared`, y los *services* e *interfaces* de las *features* (sus APIs falsas) | *pages* y *components* de las *features* |
| `app.*` | `core`, `shared`, `labs`, las *pages* y los `*.routes.ts` de las *features* | — |
| `testing/**` | `core`, `shared` | — (y solo lo importan los `*.spec.ts`) |

Un documento de reglas que nadie comprueba dura dos *sprints*. Por eso las reglas son **configuración de ESLint**: `angular-eslint` (las reglas de Angular para TypeScript y para los *templates*, también las de accesibilidad) más **`eslint-plugin-boundaries`**, que clasifica cada archivo en un *element* (`page`, `component`, `service`…) según su carpeta y comprueba cada `import` contra la lista de dependencias permitidas. `HttpClient` fuera de su sitio lo frena `no-restricted-imports`, y `fetch()` (que además se salta los *interceptors*), `no-restricted-globals`. Se instala con el proyecto (ejercicio 2), se ejecuta con `npm run lint` y, en un proyecto de equipo, la CI lo pasa en cada *pull request* (en Gastos, el paso "fronteras" de los módulos 66 y 82).

```bash
ng add angular-eslint                    # ESLint + las reglas de Angular; crea eslint.config.js y "ng lint"
npm i -D eslint-plugin-boundaries        # las fronteras entre capas
npm run lint                             # = ng lint
```

Las claves de `eslint.config.js`, con un extracto (el archivo completo, en la solución del ejercicio 2):

```js
const ELEMENTOS = [
  { type: 'page', pattern: 'src/app/features/*/pages/*', capture: ['feature', 'page'] },
  { type: 'component', pattern: 'src/app/features/*/components', capture: ['feature'] },
  // …
];
const MISMA = { feature: '{{from.element.captured.feature}}' };   // la misma feature que quien importa

/** Quién puede importar a quién. Lo que no está aquí, está prohibido (default: 'disallow'). */
const REGLAS = [
  {
    from: 'component',
    to: [{ type: ['component', 'interfaces'], captured: MISMA }, { type: SHARED }],
  },
  // …
];
```

- **`default: 'disallow'`**: lo que no está en `REGLAS`, está prohibido. Una dependencia nueva entre capas es una decisión que se escribe ahí, no un accidente.
- **`captured`** hace el "de SU *feature*": el *element* `page` captura `feature` de la ruta (`src/app/features/*/pages/*`), y la regla exige el mismo valor (`{{from.element.captured.feature}}`) en el destino.
- **`boundaries/no-unknown-files`**: un archivo fuera de las carpetas previstas (`features/catalogo/utilidades.ts`) es un error, no una excepción silenciosa.
- **Sin `any`, en ningún sitio.** `tseslint.configs.recommended` ya trae `@typescript-eslint/no-explicit-any` como error para el TypeScript; en los *templates*, `@angular-eslint/template/no-any` prohíbe `$any()`, que apaga la comprobación de tipos igual. El valor de un elemento se lee con una *template reference variable* (arriba).
- **Los `*.spec.ts` quedan fuera de las fronteras**: un test monta lo que necesite (*providers* reales, `HttpTestingController`…). Y son los únicos que pueden importar `testing/`.

> 🔎 **Comprobado:** sin `'import/resolver': { node: { extensions: ['.ts', '.js'] } }`, `eslint-plugin-boundaries` no sabe a qué archivo apunta `'../../pages/catalogo-page/catalogo-page'` (sin extensión) y **no marca nada**: la configuración parece correcta y deja pasar todas las violaciones. Por eso la contraprueba de abajo es parte del montaje, no un extra.

**Contraprueba.** Una regla que nunca has visto fallar no sabes si funciona. Dos *imports* prohibidos a propósito en `LibroCard`, un *presentational component*: `HttpClient` y su propia *page*:

```diff
diff --git a/src/app/features/catalogo/components/libro-card/libro-card.ts b/src/app/features/catalogo/components/libro-card/libro-card.ts
index 6735203..acab12c 100644
--- a/src/app/features/catalogo/components/libro-card/libro-card.ts
+++ b/src/app/features/catalogo/components/libro-card/libro-card.ts
@@ -1,6 +1,8 @@
 import { DatePipe } from '@angular/common';
-import { Component, computed, input, output } from '@angular/core';
+import { HttpClient } from '@angular/common/http';
+import { Component, computed, inject, input, output } from '@angular/core';
 import { Libro } from '../../interfaces/catalogo.models';
+import { CatalogoPage } from '../../pages/catalogo-page/catalogo-page';
 
 @Component({
   selector: 'app-libro-card',
@@ -16,6 +18,8 @@ import { Libro } from '../../interfaces/catalogo.models';
 export class LibroCard {
   readonly libro = input.required<Libro>();
   readonly reservar = output<number>();
+  private readonly http = inject(HttpClient);
+  private readonly pagina = inject(CatalogoPage);
 
   protected readonly agotado = computed(() => this.libro().ejemplares_disponibles === 0);
 
```

```console
$ npm run lint

Linting "frontend"...

…/frontend/src/app/features/catalogo/components/libro-card/libro-card.ts
  2:1   error  '@angular/common/http' import is restricted from being used. HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature  @typescript-eslint/no-restricted-imports
  5:30  error  component «catalogo» no puede importar page «catalogo» (reglas de dependencia del módulo 40)                                                                boundaries/dependencies

✖ 2 problems (2 errors, 0 warnings)

Lint errors found in the listed files.
$ echo $?
1
```

Cada error dice qué capa ha importado qué (`component «catalogo»` → `page «catalogo»`) y la regla que lo prohíbe. Con un `1` de salida, la CI pararía el *pull request*. Deshaz el cambio (`git checkout -- src/app/features`) y vuelve a estar en verde.

### Alternativas: Nx y *micro-frontends*

| Opción | Qué es | Cuándo |
|---|---|---|
| **Carpetas por *feature* + ESLint** (la biblioteca y Gastos) | Una app, fronteras dentro de ella comprobadas por el *linter* | Un equipo o pocos, una app desplegable. Lo más común en empresas con Angular |
| **Nx** | Un *monorepo* con librerías por dominio y por tipo (`feature`, `ui`, `data-access`, `util`), etiquetadas, y `@nx/enforce-module-boundaries` | Varias apps que comparten código (el *workspace* del módulo 63, a lo grande), equipos grandes, *builds* y tests solo de lo afectado |
| ***Micro-frontends*** (Module Federation, Native Federation) | Cada parte de la interfaz es una app que se despliega por separado y se compone en el navegador | Muchos equipos autónomos con ritmos de despliegue distintos. Cuesta: versiones compartidas, coherencia visual, rendimiento |

Las tres aplican la misma idea a escalas distintas: **la dirección de las dependencias es una decisión explícita y alguien la comprueba**. Las capas de Nx (`feature`, `ui`, `data-access`, `util`) son las de esta carpeta (`pages`, `components`, `services`, `interfaces`) convertidas en librerías.

#### Si alguien propone *micro-frontends*

Es la pregunta de arquitectura *frontend* que más sale en entrevistas para puestos *senior*, y la respuesta buena casi nunca es "sí, directamente". Primero, las formas de juntar varias partes de una interfaz, de menos a más independencia:

| Cómo se juntan | Qué es | Lo que ganas | Lo que pagas |
|---|---|---|---|
| **Librerías** (*build time*) | Cada equipo publica una librería (módulo 63) y una app las instala | Un solo *bundle*, optimizado; versiones claras | Para publicar un cambio hay que redesplegar la app que lo usa |
| **Nx con varias apps** | Un *monorepo*; `nx affected` construye y prueba solo lo que cambió; `@nx/enforce-module-boundaries` hace lo que aquí `eslint-plugin-boundaries` | Fronteras comprobadas y CI rápida con muchos equipos | Una herramienta más que aprender; sigue siendo un despliegue por app |
| **Module Federation** | La app principal (*host*) carga en el navegador, en tiempo de ejecución, código de otras apps (*remotes*) desplegadas por separado | Cada equipo despliega cuando quiere | Nació en webpack: con el CLI de Angular (esbuild) necesita otro *builder* (lo ponen Nx o `@angular-architects/module-federation`) |
| **Native Federation** | La misma idea con estándares del navegador (*import maps* y módulos ES), sobre esbuild (`@angular-architects/native-federation`) | Funciona con el *builder* de serie de Angular | Menos maduro que Module Federation; las dependencias compartidas se configuran a mano |
| **Web Components** (Angular Elements) o **iframes** | Cada parte es un elemento HTML independiente | Puedes mezclar *frameworks* | Dos copias de Angular, estilos y estado que no se comparten, accesibilidad y rendimiento peores |

Lo que pregunta un entrevistador, y lo que espera oír:

- **"¿Cuándo los usarías?"** Cuando el problema es **organizativo**, no técnico: varios equipos autónomos que necesitan desplegar a su ritmo sin coordinarse. Con un equipo, o con varios que despliegan juntos, cuestan más de lo que dan.
- **"¿Qué se rompe?"** Las dependencias compartidas (Angular y RxJS deben ser **la misma versión** en el *host* y en los *remotes*, o tendrás dos copias o errores de inyección), la coherencia visual (hace falta un *design system* común, módulo 63), el rendimiento (más JavaScript y más peticiones) y los tests de extremo a extremo, que ahora cruzan despliegues.
- **"¿Qué harías primero?"** Fronteras dentro de una app (las carpetas y el *linter* de esta sección), luego Nx si hay varias apps. Solo si eso no basta, federación. Cada paso es reversible; el último, mucho menos.

En inglés, la frase que resume todo: *"Micro-frontends solve a team-scaling problem, not a code problem; I'd start with enforced boundaries in one app and only federate when independent deployment is a real requirement."*

## 10. Comandos del CLI que usarás a diario

```bash
ng g c features/catalogo/components/lista-libros        # componente (ng generate component)
ng g s features/catalogo/services/catalogo-api   # servicio
ng g d shared/directives/autofocus           # directiva
ng g p shared/pipes/euros                    # pipe
ng g guard core/auth/auth --functional
ng g interceptor core/http/auth
ng build                                     # producción (dist/)
ng test                                      # Vitest
ng update                                    # actualizar Angular con migraciones automáticas
ng add @angular/material                     # añadir librerías con su configuración
```

`ng g c` crea el `.ts`, el `.html`, el archivo de *styles* y el `.spec.ts`. Acepta `--style=none` (sin archivo de *styles*), `--inline-template` y `--inline-style` (template y *styles* dentro del `.ts`, §3) y `--skip-tests`. Configura los valores por defecto en `angular.json` (`schematics`).

---

## ❌ Errores típicos

- Lógica compleja en las *template expressions* (o llamadas a métodos que calculan algo caro).
- `@for` con `track $index` en listas que cambian, o `track item` con datos que vienen de HTTP.
- Usar `ViewEncapsulation.None` para "arreglar" un estilo y romper otros components.
- `::ng-deep` en vez de *CSS variables*.
- Olvidar añadir a `imports` el component, *pipe* o *directive* que usa el template (error de compilación "is not a known element").
- Organizar por tipo (`components/`, `services/`) en vez de por *feature*.
- Un *presentational component* que inyecta un *service* o `HttpClient` "porque es más rápido": deja de ser reutilizable y de probarse sin HTTP. Los datos se los da su *page* (`npm run lint` lo para).
- Importar algo de otra *feature* (`features/prestamos/…` desde el catálogo). Lo que comparten dos *features* sube a `shared/` (si es genérico) o a `core/` (si es un *singleton* con *state* o API).
- Dar por buenas unas reglas de ESLint que nunca has visto fallar: haz la contraprueba.
- Escribir Angular "de 2018" (módulos, `*ngIf`, constructor con 6 parámetros) en un proyecto nuevo.

---

## 🏋️ Ejercicio

1. Crea el proyecto `frontend`, revisa los archivos y arráncalo.
2. Crea la estructura `core/`, `shared/` y `features/catalogo/` (con sus capas) y añade ESLint con las fronteras del §9: `npm run lint` en verde y la contraprueba en rojo.
3. Define la *interface* `Libro` (`id`, `titulo`, `isbn`, `autores: string[]`, `publicado`, `ejemplares_disponibles`) y crea `LibroCard` con `input.required`, un `output` y la clase `agotado` en el host.
4. Crea la página `CatalogoPage` (en `pages/`) con un array de libros de prueba y pinta las tarjetas con `@for` y `track`, `@empty` y un contador con `@let`.
5. Añade un `@switch` que pinte una etiqueta según el número de ejemplares disponibles (0, 1, más de 1).
6. Cierra un panel con `Escape` usando `host`.

<details>
<summary>Solución</summary>

**1 y 2. Proyecto y estructura** (comprobado con Angular 22.2.3 y Node 24):

```bash
ng new frontend --style=scss --ssr=false
cd frontend
mkdir -p src/app/core src/app/shared
ng g c features/catalogo/pages/catalogo-page
ng g c features/catalogo/components/libro-card
ng g c features/catalogo/components/panel-filtros --style=none   # sin styles propios: ni .scss ni styleUrl
```

El *root component* que genera el CLI trae una página de bienvenida enorme en `app.html`. Bórrala entera.

**ESLint y las fronteras del §9.** `ng add angular-eslint` instala ESLint con las reglas de Angular, crea `eslint.config.js`, el *target* `lint` de `angular.json` y el *script* `"lint": "ng lint"` de `package.json`; `eslint-plugin-boundaries` añade las fronteras entre capas:

```bash
ng add angular-eslint            # eslint 10 + angular-eslint 22 + typescript-eslint
npm i -D eslint-plugin-boundaries
```

```js
// eslint.config.js
// @ts-check
const eslint = require('@eslint/js');
const { defineConfig, globalIgnores } = require('eslint/config');
const tseslint = require('typescript-eslint');
const angular = require('angular-eslint');
const boundaries = require('eslint-plugin-boundaries');

/**
 * Las capas del frontend (módulo 40). Cada carpeta es un "element" de eslint-plugin-boundaries; el
 * primero cuyo patrón encaja gana. `feature` se captura de la ruta para poder decir "de SU feature".
 */
const ELEMENTOS = [
  { type: 'page', pattern: 'src/app/features/*/pages/*', capture: ['feature', 'page'] },
  { type: 'component', pattern: 'src/app/features/*/components', capture: ['feature'] },
  { type: 'service', pattern: 'src/app/features/*/services', capture: ['feature'] },
  { type: 'interfaces', pattern: 'src/app/features/*/interfaces', capture: ['feature'] },
  { type: 'feature', pattern: 'src/app/features/*', capture: ['feature'] }, // *.routes.ts, *.config.ts
  { type: 'core-api', pattern: 'src/app/core/api' },
  { type: 'core', pattern: 'src/app/core' },
  { type: 'shared-utils', pattern: 'src/app/shared/utils' },
  { type: 'shared-interfaces', pattern: 'src/app/shared/interfaces' },
  { type: 'shared', pattern: 'src/app/shared' },
  { type: 'labs', pattern: 'src/app/labs' },
  { type: 'testing', pattern: 'src/app/testing' },
  { type: 'environments', pattern: 'src/environments' },
  { type: 'app', pattern: 'src/app' }, // app.ts, app.config.ts, app.routes.ts
  { type: 'main', pattern: 'src' }, // main.ts
];

const MISMA = { feature: '{{from.element.captured.feature}}' };
const SHARED = ['shared', 'shared-utils', 'shared-interfaces'];
const CORE = ['core', 'core-api'];

/** Quién puede importar a quién. Lo que no está aquí, está prohibido (default: 'disallow'). */
const REGLAS = [
  {
    from: 'page',
    to: [
      { type: ['component', 'service', 'interfaces', 'feature'], captured: MISMA },
      { type: [...CORE, ...SHARED] },
    ],
  },
  {
    from: 'component',
    to: [{ type: ['component', 'interfaces'], captured: MISMA }, { type: SHARED }],
  },
  {
    from: 'service',
    to: [
      { type: ['service', 'interfaces', 'feature'], captured: MISMA },
      { type: [...CORE, 'shared-utils', 'shared-interfaces'] },
    ],
  },
  {
    from: 'interfaces',
    to: [{ type: 'interfaces', captured: MISMA }, { type: ['core-api', 'shared-interfaces'] }],
  },
  {
    from: 'feature',
    to: [{ type: ['page', 'service', 'interfaces', 'feature'], captured: MISMA }, { type: CORE }],
  },
  { from: 'core', to: [{ type: [...CORE, ...SHARED, 'environments'] }] },
  { from: 'core-api', to: [{ type: 'core-api' }] },
  { from: 'shared', to: [{ type: SHARED }] },
  { from: 'shared-utils', to: [{ type: ['shared-utils', 'shared-interfaces'] }] },
  { from: 'shared-interfaces', to: [{ type: 'shared-interfaces' }] },
  // los laboratorios de los módulos reutilizan las APIs falsas y los modelos de las features
  { from: 'labs', to: [{ type: ['labs', ...CORE, ...SHARED, 'service', 'interfaces'] }] },
  {
    from: 'app',
    to: [{ type: ['app', ...CORE, ...SHARED, 'labs', 'environments', 'page', 'feature'] }],
  },
  { from: 'main', to: [{ type: 'app' }] },
  { from: 'testing', to: [{ type: ['testing', ...CORE, ...SHARED] }] },
];

module.exports = defineConfig([
  globalIgnores(['src/app/core/api/schema.d.ts']), // lo genera openapi-typescript (módulo 51)
  {
    files: ['**/*.ts'],
    extends: [
      eslint.configs.recommended,
      tseslint.configs.recommended,
      tseslint.configs.stylistic,
      angular.configs.tsRecommended,
    ],
    processor: angular.processInlineTemplates,
    rules: {
      '@angular-eslint/directive-selector': [
        'error',
        { type: 'attribute', prefix: 'app', style: 'camelCase' },
      ],
      '@angular-eslint/component-selector': [
        'error',
        { type: 'element', prefix: 'app', style: 'kebab-case' },
      ],
      // los no-op son intencionados: callbacks por defecto de un ControlValueAccessor, stubs de tests
      '@typescript-eslint/no-empty-function': 'off',
    },
  },
  {
    files: ['**/*.html'],
    extends: [angular.configs.templateRecommended, angular.configs.templateAccessibility],
    rules: {
      // $any() apaga la comprobación de tipos: se lee el elemento con una template reference variable
      '@angular-eslint/template/no-any': 'error',
    },
  },
  // ── Fronteras entre features, core y shared ──
  {
    files: ['src/**/*.ts'],
    ignores: ['**/*.spec.ts'], // un test monta lo que necesite (y solo él puede importar testing/)
    plugins: { boundaries },
    settings: {
      'import/resolver': { node: { extensions: ['.ts', '.js'] } },
      'boundaries/elements': ELEMENTOS,
    },
    rules: {
      'boundaries/no-unknown-files': 'error', // cada archivo, en una capa conocida
      'boundaries/dependencies': [
        'error',
        {
          default: 'disallow',
          message:
            '{{from.element.types}}{{#if from.element.captured.feature}} «{{from.element.captured.feature}}»{{/if}} ' +
            'no puede importar {{to.element.types}}{{#if to.element.captured.feature}} «{{to.element.captured.feature}}»{{/if}} ' +
            '(reglas de dependencia del módulo 40)',
          policies: REGLAS.map(({ from, to }) => ({
            from: { element: { type: from } },
            allow: { to: to.map((elemento) => ({ element: elemento })) },
          })),
        },
      ],
    },
  },
  // ── HTTP solo en los services de cada feature y en core ──
  {
    files: ['src/**/*.ts'],
    ignores: [
      'src/app/features/*/services/**',
      'src/app/core/**',
      'src/app/testing/**',
      'src/app/app.config.ts', // provideHttpClient y los interceptores: la composición de la app
      '**/*.spec.ts',
    ],
    rules: {
      // fetch() también es HTTP, y además se salta los interceptors (sin token ni ErrorApi)
      'no-restricted-globals': [
        'error',
        {
          name: 'fetch',
          message:
            'HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature.',
        },
      ],
      '@typescript-eslint/no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: '@angular/common/http',
              message:
                'HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature.',
              allowTypeImports: true,
            },
          ],
        },
      ],
    },
  },
]);
```

```console
$ npm run lint

Linting "frontend"...

All files pass linting.
```

La contraprueba es la del §9: un *import* prohibido, `npm run lint` en rojo con el mensaje de la regla, y en verde otra vez al deshacerlo. Con un `fetch` fuera de `services/` (por ejemplo, `export const prueba = () => fetch('/api/v1/libros/1/');` al final de `libro-card.ts`; salida con el proyecto completo):

```console
$ npm run lint

Linting "frontend"...

…/src/app/features/catalogo/components/libro-card/libro-card.ts
  30:29  error  Unexpected use of 'fetch'. HTTP solo en features/<feature>/services/ y en core/: pide los datos al service de tu feature  no-restricted-globals

✖ 1 problem (1 error, 0 warnings)

Lint errors found in the listed files.
```

**3. Modelo y tarjeta.** La *interface* copia lo que devuelve `GET /api/v1/libros/` del módulo 33. `publicado` es un *string* ISO o `null`, porque así llega en JSON; el formato lo pone el *pipe* `date`:

```ts
// features/catalogo/interfaces/catalogo.models.ts — la forma que devuelve GET /api/v1/libros/ (módulo 33)
export interface Libro {
  id: number;
  titulo: string;
  isbn: string;
  autores: string[];
  publicado: string | null; // ISO 8601 ("1965-08-01"): el formato lo pone el pipe date
  ejemplares_disponibles: number;
}
```

```ts
// features/catalogo/components/libro-card/libro-card.ts
import { DatePipe } from '@angular/common';
import { Component, computed, input, output } from '@angular/core';
import { Libro } from '../../interfaces/catalogo.models';

@Component({
  selector: 'app-libro-card',
  imports: [DatePipe],
  templateUrl: './libro-card.html',
  styleUrl: './libro-card.scss',
  host: {
    class: 'libro-card',
    role: 'article',
    '[class.agotado]': 'agotado()',
  },
})
export class LibroCard {
  readonly libro = input.required<Libro>();
  readonly reservar = output<number>();

  protected readonly agotado = computed(() => this.libro().ejemplares_disponibles === 0);

  protected onReservar(): void {
    this.reservar.emit(this.libro().id);
  }
}
```

El template incluye el `@switch` del ejercicio 5 y un `@if … as` para no pintar "Publicado:" vacío:

```html
<!-- features/catalogo/components/libro-card/libro-card.html -->
<h3>{{ libro().titulo }}</h3>
<p class="autores">{{ libro().autores.join(', ') }}</p>
@if (libro().publicado; as publicado) {
  <p>Publicado: {{ publicado | date: 'longDate' }}</p>
}
@switch (libro().ejemplares_disponibles) {
  @case (0) {
    <span class="etiqueta etiqueta--agotado">Agotado</span>
  }
  @case (1) {
    <span class="etiqueta etiqueta--ultimo">¡Último ejemplar!</span>
  }
  @default {
    <span class="etiqueta">{{ libro().ejemplares_disponibles }} disponibles</span>
  }
}
<button type="button" (click)="onReservar()" [disabled]="agotado()">Reservar</button>
```

```scss
// features/catalogo/components/libro-card/libro-card.scss
:host {
  display: block;
  padding: var(--card-padding, 1rem); // el padre lo personaliza sin ::ng-deep
  border: 1px solid #ddd;
  border-radius: 8px;
}
/* agotada: borde discontinuo y otro fondo. Con opacity, el texto bajaría de 4,5:1 de contraste;
   y la etiqueta "Agotado" lo dice también con palabras, no solo con color */
:host(.agotado) {
  border-style: dashed;
  background: #f3f3f3;
}
h3 {
  margin: 0 0 0.25rem;
}
.autores {
  color: #555;
}
.etiqueta {
  display: inline-block;
  padding: 0.1rem 0.5rem;
  border-radius: 999px;
  background: #e8f0fe;
  font-size: 0.85rem;
}
.etiqueta--agotado {
  background: #fde8e8;
}
.etiqueta--ultimo {
  background: #fff4d6;
}
```

**4. La página del catálogo.** `CatalogoPage` es una *page*: tiene los libros (de momento, de prueba) y decide qué hacer al reservar; cada `LibroCard` solo pinta el suyo. El contador usa un `@let` que suma los ejemplares (una *arrow function* dentro del template, admitida desde v21):

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.ts
import { Component, signal } from '@angular/core';
import { Libro } from '../../interfaces/catalogo.models';
import { LibroCard } from '../../components/libro-card/libro-card';
import { PanelFiltros } from '../../components/panel-filtros/panel-filtros';

const LIBROS_DE_PRUEBA: Libro[] = [
  {
    id: 1,
    titulo: 'Dune',
    isbn: '9780441172719',
    autores: ['Frank Herbert'],
    publicado: '1965-08-01',
    ejemplares_disponibles: 2,
  },
  {
    id: 2,
    titulo: 'Cien años de soledad',
    isbn: '9788497592208',
    autores: ['Gabriel García Márquez'],
    publicado: '1967-05-30',
    ejemplares_disponibles: 0,
  },
  {
    id: 3,
    titulo: 'Hijos de Dune',
    isbn: '9788497593793',
    autores: ['Frank Herbert'],
    publicado: '1976-01-01',
    ejemplares_disponibles: 1,
  },
];

@Component({
  selector: 'app-catalogo-page',
  imports: [LibroCard, PanelFiltros],
  templateUrl: './catalogo-page.html',
  styleUrl: './catalogo-page.scss',
})
export class CatalogoPage {
  protected readonly libros = signal<Libro[]>(LIBROS_DE_PRUEBA);
  protected readonly reservado = signal<number | null>(null);

  protected reservar(id: number): void {
    this.reservado.set(id);
  }
}
```

```html
<!-- features/catalogo/pages/catalogo-page/catalogo-page.html -->
@let disponibles = libros().reduce((total, l) => total + l.ejemplares_disponibles, 0);

<header>
  <h2>Catálogo</h2>
  <p class="contador">{{ libros().length }} libros · {{ disponibles }} ejemplares disponibles</p>
  <app-panel-filtros>
    <p>Aquí irán los filtros (módulo 53).</p>
  </app-panel-filtros>
</header>

@if (reservado(); as id) {
  <p class="aviso" role="status">Has reservado el libro {{ id }}.</p>
}

<section class="rejilla">
  @for (libro of libros(); track libro.id) {
    <app-libro-card [libro]="libro" (reservar)="reservar($event)" />
  } @empty {
    <p>No hay libros que coincidan.</p>
  }
</section>
```

```scss
// features/catalogo/pages/catalogo-page/catalogo-page.scss
.rejilla {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(16rem, 1fr));
  gap: 1rem;
  --card-padding: 1.25rem; // personaliza LibroCard desde fuera
}
```

**6. Panel que se cierra con Escape**, con `host` y `<ng-content />` para recibir el contenido desde el padre (*content projection*, módulo 42):

```ts
// features/catalogo/components/panel-filtros/panel-filtros.ts
import { Component, signal } from '@angular/core';

/** Panel desplegable que se cierra con Escape desde cualquier parte de la página. */
@Component({
  selector: 'app-panel-filtros',
  templateUrl: './panel-filtros.html',
  host: {
    '[class.abierto]': 'abierto()',
    '(document:keydown.escape)': 'cerrar()', // se elimina solo al destruir el componente
  },
})
export class PanelFiltros {
  readonly abierto = signal(false);

  protected cerrar(): void {
    this.abierto.set(false);
  }
}
```

```html
<!-- features/catalogo/components/panel-filtros/panel-filtros.html -->
<button type="button" (click)="abierto.set(!abierto())" [attr.aria-expanded]="abierto()">
  Filtros
</button>
@if (abierto()) {
  <div class="panel" role="dialog" aria-label="Filtros">
    <ng-content />
  </div>
}
```

Y en el *root component*:

```ts
// app.ts
import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { CatalogoPage } from './features/catalogo/pages/catalogo-page/catalogo-page';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, CatalogoPage],
  templateUrl: './app.html',
})
export class App {}
```

```html
<!-- app.html -->
<main>
  <h1>Biblioteca</h1>
  <app-catalogo-page />
</main>
<router-outlet />
```

**Tests** (`ng test`, Vitest). Dos detalles de Angular 22 en los tests:
- Un `input.required` se da con `fixture.componentRef.setInput(...)` **antes** del primer `whenStable()`. Si no, salta `NG0950: Input is required but no value is available yet`.
- Sin Zone.js no hay `fixture.detectChanges()` automático: después de cada cambio, `await fixture.whenStable()`.

```ts
// features/catalogo/components/libro-card/libro-card.spec.ts
import { TestBed } from '@angular/core/testing';
import { Libro } from '../../interfaces/catalogo.models';
import { LibroCard } from './libro-card';

const DUNE: Libro = {
  id: 1,
  titulo: 'Dune',
  isbn: '9780441172719',
  autores: ['Frank Herbert', 'Brian Herbert'],
  publicado: '1965-08-01',
  ejemplares_disponibles: 2,
};

async function crear(libro: Libro) {
  const fixture = TestBed.createComponent(LibroCard);
  fixture.componentRef.setInput('libro', libro); // input.required: hay que darlo antes de pintar
  await fixture.whenStable();
  return fixture;
}

describe('LibroCard', () => {
  it('pinta título, autores y fecha', async () => {
    const el = (await crear(DUNE)).nativeElement as HTMLElement;
    expect(el.querySelector('h3')?.textContent).toBe('Dune');
    expect(el.querySelector('.autores')?.textContent).toBe('Frank Herbert, Brian Herbert');
    expect(el.textContent).toContain('August 1, 1965'); // locale por defecto: en-US
  });

  it('emite el id al reservar', async () => {
    const fixture = await crear(DUNE);
    const emitidos: number[] = [];
    fixture.componentInstance.reservar.subscribe((id) => emitidos.push(id));
    (fixture.nativeElement as HTMLElement).querySelector('button')!.click();
    expect(emitidos).toEqual([1]);
  });

  it.each([
    [0, 'Agotado', true],
    [1, '¡Último ejemplar!', false],
    [5, '5 disponibles', false],
  ])('con %i ejemplares: "%s" y agotado=%s', async (n, etiqueta, agotado) => {
    const fixture = await crear({ ...DUNE, ejemplares_disponibles: n });
    const host = fixture.nativeElement as HTMLElement;
    expect(host.querySelector('.etiqueta')?.textContent?.trim()).toBe(etiqueta);
    expect(host.classList.contains('agotado')).toBe(agotado); // clase en el HOST
    expect(host.querySelector('button')!.disabled).toBe(agotado);
    expect(host.getAttribute('role')).toBe('article');
  });

  it('se repinta al cambiar el input (OnPush + signals)', async () => {
    const fixture = await crear(DUNE);
    fixture.componentRef.setInput('libro', { ...DUNE, titulo: 'Dune Mesías' });
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).querySelector('h3')?.textContent).toBe(
      'Dune Mesías',
    );
  });
});
```

```ts
// features/catalogo/components/panel-filtros/panel-filtros.spec.ts
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { PanelFiltros } from './panel-filtros';

@Component({
  imports: [PanelFiltros],
  template: `<app-panel-filtros><p class="contenido">Hola</p></app-panel-filtros>`,
})
class Anfitrion {}

describe('PanelFiltros', () => {
  it('abre con el botón, proyecta el contenido y se cierra con Escape', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.contenido')).toBeNull();

    el.querySelector('button')!.click();
    await fixture.whenStable();
    expect(el.querySelector('.contenido')?.textContent).toBe('Hola');
    expect(el.querySelector('button')!.getAttribute('aria-expanded')).toBe('true');

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    await fixture.whenStable();
    expect(el.querySelector('.contenido')).toBeNull();
  });
});
```

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.spec.ts
import { TestBed } from '@angular/core/testing';
import { CatalogoPage } from './catalogo-page';

describe('CatalogoPage', () => {
  it('pinta una tarjeta por libro y el contador con @let', async () => {
    const fixture = TestBed.createComponent(CatalogoPage);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('app-libro-card').length).toBe(3);
    expect(el.querySelector('.contador')?.textContent).toContain(
      '3 libros · 3 ejemplares disponibles',
    );
  });

  it('muestra @empty sin libros y avisa al reservar', async () => {
    const fixture = TestBed.createComponent(CatalogoPage);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('app-libro-card button')!.click(); // Dune
    await fixture.whenStable();
    expect(el.querySelector('.aviso')?.textContent).toContain('libro 1');

    // acceso a un miembro protected solo para preparar el escenario
    (fixture.componentInstance as unknown as { libros: { set(v: unknown[]): void } }).libros.set(
      [],
    );
    await fixture.whenStable();
    expect(el.textContent).toContain('No hay libros que coincidan.');
  });
});
```

Sustituye también `app.spec.ts`, que buscaba el "Hello, frontend" de la página de bienvenida:

```ts
// app.spec.ts
import { TestBed } from '@angular/core/testing';
import { App } from './app';

describe('App', () => {
  it('pinta el título y el catálogo', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('h1')?.textContent).toContain('Biblioteca');
    expect(el.querySelector('app-catalogo-page')).not.toBeNull();
  });
});
```

```bash
ng test --watch=false
#  Test Files  4 passed (4)
#       Tests  10 passed (10)
ng build        # Initial total 225 kB (63 kB comprimido)
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué es un *standalone component* y qué sustituye?
2. ¿Para qué sirve `track` en `@for` y qué pasa si usas la referencia del objeto?
3. ¿Qué hace la *view encapsulation* `Emulated` y cómo personalizas un *child component* sin `::ng-deep`?
4. ¿Por qué usar la propiedad `host` en vez de `@HostListener`?
5. ¿Qué *lifecycle hooks* sigues usando con signals y cuál usarías para inicializar un gráfico?
6. Nombra cinco diferencias entre Angular 22 y un Angular de hace 5 años.
7. ¿`templateUrl`/`styleUrl` o `template`/`styles` *inline*? ¿Qué genera `ng generate component` y cuándo dejarías el template dentro del `.ts`?

Y tres sobre la arquitectura del *frontend*, con una respuesta para decirla en inglés:

<details>
<summary>8. "How do you organize a large Angular application?"</summary>

> *By feature, not by type. Each feature folder has the same layers: pages (the smart components, usually one per route), presentational components, services for data access, and interfaces for its models. Things that exist once in the app, like authentication, interceptors or the layout, live in core; reusable pieces with no domain knowledge live in shared. Features are lazy loaded, and the allowed dependencies between those folders are enforced by ESLint.*

Lo que buscan: que sepas justificar la estructura (cambios locales, *lazy loading*, dependencias visibles) y que no se quede en un dibujo: alguien la comprueba (§9). Si el proyecto crece a varias apps, el siguiente paso es Nx con librerías `feature`/`ui`/`data-access`/`util`.
</details>

<details>
<summary>9. "What is the difference between smart and presentational components?"</summary>

> *A smart component, usually the page, knows where data comes from: it owns the state, injects services and stores, and coordinates. A presentational component only receives data through inputs and emits events through outputs; it doesn't inject data services or HttpClient. That makes it easy to test, reuse and reason about.*

En la biblioteca: `CatalogoPage` (*smart*: los libros, los filtros, el carrito) y `LibroCard` (*presentational*: recibe un `libro`, emite `reservar`). El módulo 42 lo lleva más lejos.
</details>

<details>
<summary>10. "How do you prevent one feature from importing another feature's internals?"</summary>

> *I make the rule executable. With eslint-plugin-boundaries every folder is an element type (page, component, service…) and the config lists the only allowed dependencies, with "disallow" as the default; a cross-feature import or HttpClient in a component fails `npm run lint`, which runs in CI on every pull request. If two features need the same thing, it moves to shared if it's generic, or to core if it's a singleton with state or an API. In an Nx monorepo I'd use tags and enforce-module-boundaries for the same purpose.*

La clave es la última frase de la regla: lo que se comparte **sube** (a `shared/` o `core/`), nunca se importa de lado. Y la contraprueba: has visto fallar la regla (§9).
</details>
