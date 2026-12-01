# 56 · Estilos: Tailwind, *component styles* y diseño *responsive*

> **Objetivo:** organizar los estilos de una aplicación Angular: qué va en estilos globales y qué en cada *component*, *CSS custom properties* como *design system* (*design tokens*), **Tailwind CSS v4** integrado en Angular (y cómo convive con Angular Material), diseño *responsive* con CSS moderno (grid, `clamp`, *container queries*) y modo oscuro (*dark mode*).
>
> **Documentación oficial:** [Component styling](https://angular.dev/guide/components/styling) · [Tailwind con Angular](https://tailwindcss.com/docs/installation/framework-guides/angular) · [Tailwind v4](https://tailwindcss.com/docs) · [Material theming](https://material.angular.dev/guide/theming) · [MDN: container queries](https://developer.mozilla.org/es/docs/Web/CSS/CSS_containment/Container_queries)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de Tailwind: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Los estilos de Gastos empiezan siendo cuatro reglas en `styles.scss`. Seis meses después:

1. **El rojo de los gastos está escrito en 30 sitios** (`#b3261e`). Cambiarlo, o añadir el modo oscuro, es buscar y reemplazar a ciegas.
2. **Una regla global rompe otra pantalla.** Alguien pone `.importe { font-size: 2rem }` para el *dashboard* y crecen los importes de todas partes.
3. **La tarjeta de movimiento queda bien en la columna principal y se rompe en la barra lateral.** Las *media queries* miran el ancho de la **ventana**, que es el mismo en los dos sitios.
4. **Maquetar cuesta.** Para cada `div` inventas una clase (`.contenedor-fila-con-hueco`), y el CSS crece con reglas que ya nadie sabe si se usan.

Cada pieza de este módulo ataca uno: los ***design tokens*** (*CSS custom properties* como `--color-gasto`, con `light-dark()` para el modo oscuro) quitan los valores repetidos; los ***component styles*** de Angular están **encapsulados** (*view encapsulation*) y no se escapan; las ***container queries*** hacen que un *component* se adapte a **su sitio**; y **Tailwind** da clases de utilidad para maquetar sin inventar nombres, e incluye en el CSS final solo las que usas.

### La idea en una imagen: cuatro capas de estilos

![Las cuatro capas de estilos: tokens, globales, component styles y utilities](img/56-capas.svg)

- **Tokens.** Un único sitio donde se decide cada color, espacio y radio: `:root { --color-gasto: light-dark(#b3261e, #ffb4ab) }`. Angular Material ya trae los suyos (`--mat-sys-*`, módulo 55).
- **Globales.** Lo que afecta a toda la página: el *reset*, la tipografía base, el tema de Material. Poco y estable.
- ***Component styles*.** Lo propio de cada *component*, en su `styleUrl`. Angular añade un atributo (`_ngcontent-…`) a cada elemento del *template* y reescribe tus selectores para que **solo** encajen ahí.
- ***Utilities*.** Clases de Tailwind en el *template* para maquetar alrededor: `flex`, `gap-4`, `md:grid-cols-3`.

Y la pieza de *responsive* que más cambia la forma de pensar:

![La misma tarjeta con media query y con container query](img/56-container.svg)

| | `@media (min-width: …)` | `@container (min-width: …)` |
|---|---|---|
| Pregunta por… | El ancho de la **ventana** | El ancho de **su contenedor** |
| Necesita | Nada | `container-type: inline-size` en un ancestro (en Angular, `:host`) |
| Úsala para | El *layout* de la página (menú lateral sí o no) | *Components* reutilizables (una tarjeta, una fila) |
| Puede cambiar | Cualquier elemento | Solo los **descendientes** del contenedor, no el contenedor |

### Pruébalo: tokens, encapsulación y *container queries*, en 40 líneas

Sustituye `src/styles.css` y `src/app/app.ts` por esto y arranca la app con `ng serve`.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (módulo 40), fuera de la biblioteca. Sustituyes dos archivos que ya existen, `src/styles.css` y `src/app/app.ts`, y arrancas desde `angular-lab/` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```css
/* src/styles.css: tokens globales */
:root {
  color-scheme: light dark;
  --color-gasto: light-dark(#b3261e, #ffb4ab);
}
```

```ts
// src/app/app.ts
import { Component } from '@angular/core';

@Component({
  selector: 'app-tarjeta',
  template: `<div class="contenido"><span>Mercadona</span><strong class="importe">-42,10 €</strong></div>`,
  styles: `
    :host { display: block; container-type: inline-size; border: 1px solid #ccc; padding: 8px; }
    .contenido { display: flex; flex-direction: column; }      /* estrecha: uno debajo de otro */
    @container (min-width: 20rem) {
      .contenido { flex-direction: row; justify-content: space-between; }  /* ancha: en fila */
    }
    .importe { color: var(--color-gasto); }                    /* solo afecta a ESTE component */
  `,
})
class Tarjeta {}

@Component({
  selector: 'app-root',
  imports: [Tarjeta],
  template: `
    <main style="display: grid; grid-template-columns: 1fr 14rem; gap: 1rem">
      <app-tarjeta />                       <!-- columna principal, ancha -->
      <aside><app-tarjeta /></aside>        <!-- barra lateral, estrecha -->
    </main>
    <p class="importe">Un .importe fuera de la tarjeta</p>
  `,
})
export class App {}
```

Medido en Chromium con Playwright (ventana de 1024 px, `getComputedStyle`), primero en modo claro y luego emulando el oscuro. En tu navegador lo ves en DevTools → *Elements* → *Computed*, y el modo oscuro en DevTools → *Rendering* → `prefers-color-scheme`:

```text
tarjetas (ancho → flex-direction): ['768px → row', '224px → column']
color claro  (tarjeta, p de fuera): ['rgb(179, 38, 30)', 'rgb(0, 0, 0)']
color oscuro (tarjeta, p de fuera): ['rgb(255, 180, 171)', 'rgb(255, 255, 255)']
atributos del .importe de la tarjeta: ['_ngcontent-ng-c1549312896', 'class']
```

Lo que tienes que ver:

- **Las dos tarjetas son el mismo *component*** y la ventana es la misma, pero una se pone en fila (768 px) y la otra en columna (224 px): cada una mira **su** ancho.
- **El `<p class="importe">` de fuera no sale rojo**: la regla `.importe` de la tarjeta lleva detrás el atributo `_ngcontent-…`, que solo tienen los elementos de su *template*. Eso es la *view encapsulation*.
- **El modo oscuro no ha necesitado ni una regla nueva**: `light-dark()` en el token elige el color según el `color-scheme`.
- Juega con ello: cambia `@container` por `@media` y la tarjeta de la barra lateral también se pone en fila (`224px → row`), porque ahora pregunta por la ventana de 1024 px.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| *Tokens* en `:root` | Cada color o espacio se decide una vez | Valores literales repetidos; cambiar un color es una caza |
| `light-dark()` + `color-scheme` | Modo oscuro en el propio token | Un segundo juego de reglas para el modo oscuro |
| *Component styles* (*view encapsulation*) | El CSS de un *component* no afecta a otros | Reglas globales que rompen pantallas lejanas |
| `:host` | Dar estilo al propio elemento del *component* | El elemento `<app-tarjeta>` es `inline` y no respeta anchos ni márgenes |
| `container-type` + `@container` | El *component* se adapta a su sitio | Una tarjeta que solo funciona en un ancho concreto |
| Tailwind (`@import "tailwindcss"` en un `.css`) | Maquetar con utilidades; CSS final solo con lo usado | Clases inventadas y CSS que crece sin control |
| Clases de Tailwind escritas literalmente | Tailwind las encuentra al compilar | `'text-' + color` no se genera: no hay estilo |
| `@theme` con `var(--mat-sys-*)` | Tailwind y Material comparten colores | Dos paletas que no coinciden |
| Presupuesto `anyComponentStyle` | Aviso si un *component* arrastra demasiado CSS | *Bundles* de estilos que crecen sin que nadie lo note |

### Dónde lo verás en Gastos

- **Tailwind con los colores de Material** (`src/tailwind.css`, módulo 80): `@theme` con `--color-primario: var(--mat-sys-primary)`, `--color-superficie`… y los tokens `--color-gasto` y `--color-ingreso` con `light-dark()` y contraste comprobado (módulo 82).
- **El tema de Material y el orden de los estilos** (`src/styles.scss` y `angular.json`, módulo 80): `tailwind.css` se carga **antes** que `styles.scss`.
- **Maquetación con utilidades** en los *templates* (`core/layout/shell/shell.html`, `features/categorias/pages/categorias/categorias.html`, módulo 80): `flex`, `gap-3`, `bg-superficie`, `sticky top-0`…
- ***Responsive* del *layout*** (`core/layout/shell/shell.ts`, módulo 80): `mat-sidenav` en modo `over` o `side` según `BreakpointObserver` (módulo 55).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Escribes <code>[class]="'bg-' + color() + '-500'"</code> y el fondo no aparece. ¿Por qué?</summary>

Tailwind genera el CSS **al compilar**, buscando clases escritas literalmente en los *templates*. `'bg-' + color()` no aparece entero en ningún sitio, así que no se genera. Escribe las clases completas (`[class.bg-red-500]="esGasto()"`) o usa un mapa con los nombres enteros.
</details>

<details>
<summary>2. Pones <code>@container (min-width: 28rem) { :host { display: grid } }</code> y no pasa nada. ¿Qué falla?</summary>

Una *container query* no puede cambiar el propio contenedor, solo a sus descendientes. Con `container-type` en `:host`, envuelve el contenido en un elemento (`.contenido`) y aplica la regla a él. Y recuerda que el ancho que se compara es el del contenido, sin el *padding* (§3).
</details>

<details>
<summary>3. Un compañero usa <code>::ng-deep</code> para cambiar el color de un botón de Material. ¿Qué le propones?</summary>

`::ng-deep` rompe la encapsulación (la regla se vuelve global) y depende de clases internas que cambian entre versiones. Mejor los *overrides* de Material (`@include mat.button-overrides(...)`) o sus variables `--mat-sys-*` (módulo 55).
</details>

<details>
<summary>4. ¿Cómo harías el modo oscuro sin duplicar los estilos?</summary>

Con `color-scheme: light dark` en el `html` y los colores definidos una sola vez como tokens con `light-dark(claro, oscuro)`. Los *components* usan `var(--color-…)`, y el navegador elige el valor según la preferencia del sistema.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: las capas y los tokens (§1), Tailwind v4 en Angular y su convivencia con Material (§2), los *component styles* y las *container queries* (§3), el *responsive* moderno con `grid`, `clamp` y `dvh` (§4) y los iconos y las fuentes (§5). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Capas de estilos

| Capa | Dónde | Qué |
|---|---|---|
| ***Tokens*** (*design system*) | *CSS custom properties* en `:root` (o las de Material `--mat-sys-*`) | Colores, espaciados, radios, tipografía |
| **Globales** | `styles.scss` / `tailwind.css` | *Reset*, tipografía base, *utilities*, *themes* |
| **De *component*** | `componente.scss` (encapsulado, módulo 40) | Lo específico de ese *component* |
| ***Utilities*** | Clases de Tailwind en el *template* | Maquetación rápida y consistente |

```scss
// styles.scss: tokens propios que reutilizan los del tema de Material
:root {
  --espacio-1: 0.25rem;  --espacio-2: 0.5rem;  --espacio-4: 1rem;  --espacio-8: 2rem;
  --radio: 12px;
  --color-ingreso: light-dark(#1b7f3b, #6fdc8c);
  --color-gasto: light-dark(#b3261e, #ffb4ab);
  --sombra: 0 1px 3px rgb(0 0 0 / 0.12);
}
```

`light-dark(claro, oscuro)` elige el valor según el `color-scheme` activo (módulo 55): modo oscuro casi gratis.

## 2. Tailwind CSS v4 en Angular

Tailwind genera *utility classes* (`flex`, `p-4`, `md:grid-cols-3`…) y solo incluye en el CSS final las que usas.

```bash
ng add tailwindcss          # 🔎 Angular 22 lo soporta: instala los paquetes y crea .postcssrc.json
# (o, en un proyecto nuevo: ng new frontend --style=tailwind)
```

Lo que hace por debajo, por si lo configuras a mano:

```bash
npm i -D tailwindcss @tailwindcss/postcss postcss
```

```json
// .postcssrc.json (en la raíz del proyecto; el builder de Angular lo detecta solo)
{ "plugins": { "@tailwindcss/postcss": {} } }
```

```css
/* src/tailwind.css */
@import "tailwindcss";

@theme {
  --color-marca: oklch(0.55 0.15 250);           /* genera bg-marca, text-marca, border-marca… */
  --font-sans: "Inter", system-ui, sans-serif;
  --breakpoint-3xl: 120rem;
}
```

Lo que genera cada variable de `@theme`:

| Variable en `@theme` | Qué genera |
|---|---|
| `--color-marca` | `bg-marca`, `text-marca`, `border-marca`… |
| `--font-sans` | La fuente de `font-sans`, que es la de por defecto |
| `--breakpoint-3xl: 120rem` | El prefijo `3xl:` |

```json
// angular.json → build.options.styles
"styles": ["src/tailwind.css", "src/styles.scss"]
```

> 🔎 **Comprobado con Angular 22.2 y Tailwind 4.3:** con `.postcssrc.json` y `@import "tailwindcss"` en un **`.css`**, `ng build` genera solo las clases usadas en los *templates* (incluidas las de `@theme`, como `bg-marca`, y las *responsive*, como `md:grid-cols-3`). Tailwind v4 **no está pensado para usarse dentro de archivos Sass**: mantén Tailwind en un `.css` propio y, si usas Sass para otras cosas (el *theme* de Material), en un archivo aparte, como arriba.

```html
<section class="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-3">
  @for (g of gastos(); track g.id) {
    <article class="rounded-xl bg-white p-4 shadow-sm dark:bg-neutral-800">
      <h3 class="truncate text-lg font-semibold">{{ g.concepto }}</h3>
      <p class="text-sm text-neutral-500">{{ g.fecha | date }}</p>
      <p class="mt-2 text-right text-xl tabular-nums" [class.text-red-600]="g.importe < 0">{{ g.importe | currency }}</p>
    </article>
  }
</section>
```

Los prefijos del ejemplo, en Tailwind v4:

| Prefijo | Se aplica… |
|---|---|
| (ninguno) | A todos los anchos |
| `sm:` / `md:` / `lg:` / `xl:` | Desde 640 / 768 / 1024 / 1280 px hacia arriba (*mobile first*) |
| `dark:` | En modo oscuro |
| `hover:`, `focus-visible:` | En ese estado |

- Clases condicionales con `[class.x]="cond"` o `[class]="{ 'bg-red-50': error() }"`: Tailwind detecta las clases escritas **literalmente** en los *templates*. No construyas nombres de clase por concatenación (`'text-' + color`): no se generarían.
- Para no repetir largas listas de clases, crea ***components*** (`<app-tarjeta>`), no `@apply` por todas partes.
- Con tokens `light-dark()` (§1) casi nunca hace falta `dark:`: el `bg-white dark:bg-neutral-800` del ejemplo se resuelve con un solo `bg-superficie` (el token de la subsección siguiente, que ya cambia con el modo). Si usas `dark:`, sigue por defecto a `prefers-color-scheme`. Para un interruptor manual: una clase `.dark` en `<html>`, `@custom-variant dark (&:where(.dark, .dark *));` (le dice a Tailwind que `dark:` se active dentro de `.dark`) y `html.dark { color-scheme: dark }`, para que `light-dark()` y Material cambien también.

### Tailwind + Angular Material

Conviven bien si cada uno hace lo suyo: **Material** para *components* complejos (*forms*, tablas, *dialogs*) y **Tailwind** para maquetar alrededor. Para que los colores coincidan, usa las variables del *theme* de Material dentro de Tailwind:

```css
@theme {
  --color-primario: var(--mat-sys-primary);
  --color-superficie: var(--mat-sys-surface);
  --color-texto: var(--mat-sys-on-surface);
}
```

El *preflight* es el *reset* de Tailwind: quita los márgenes de `h1`-`h6`, los bordes de los botones, los estilos de las listas… Tailwind v4 mete todo su CSS en *cascade layers* (`@layer theme, base, components, utilities`), y el de Material no va en ninguna: el CSS sin capa gana siempre al que está en una capa, sea cual sea el orden. La consecuencia práctica: las utilidades sirven para maquetar **alrededor** de los *components* de Material y en tus propios elementos; un `class="bg-red-500"` en un `matButton` no hace nada. Para cambiar un *component* de Material, sus *overrides* o las variables `--mat-sys-*` (módulo 55). Cargar `tailwind.css` antes que el *theme*, como en el `angular.json` anterior, es una convención: por las capas, el orden no decide quién gana.

> Si no usas Material, la combinación habitual es Tailwind + el CDK (módulo 55) + `@angular/aria` (módulo 59) para el comportamiento accesible de los *components*, o una librería basada en ellos.

## 3. *Component styles*

```scss
// tarjeta-gasto.scss
:host {
  display: block;
  container-type: inline-size;                  /* el componente responde a SU ancho, no al de la ventana */
}

.importe { font-variant-numeric: tabular-nums; }
.importe.negativo { color: var(--color-gasto); }

@container (min-width: 28rem) {
  .contenido { display: grid; grid-template-columns: 1fr auto; }
}
```

- **Container queries**: una tarjeta que vive a veces en una columna estrecha y a veces en una ancha se adapta a **su contenedor**. Para *components* reutilizables, mejor que las *media queries*.
- `container-type: inline-size` declara el elemento como contenedor: los `@container (min-width: …)` de sus descendientes preguntan por **su** ancho (`inline-size` es el ancho, en escritura horizontal).
- ⚠️ **Comprobado:** una *container query* **no** puede cambiar el propio contenedor, solo a sus descendientes. Con `container-type` en `:host`, la regla `@container (…) { :host { display: grid } }` no hace nada: por eso el ejemplo envuelve el contenido en `.contenido`. Y el ancho que se compara es el del **contenido**, sin `padding` ni borde: una tarjeta de 488 px, menos 2 × 20 px de *padding* y 2 × 1 px de borde, mide 446 px para `@container`, por debajo de `28rem` (448 px).
- `:host` para el elemento del *component*; `:host-context(.compacto)` si depende de un ancestro (con moderación: acopla el *component* a quien lo contiene; mejor un `input` o una *custom property* como `--card-padding`).
- `styleUrl` con su archivo (`tarjeta.scss` junto a `tarjeta.ts`), solo si el *component* tiene *styles* propios; `styles` *inline* para los diminutos de un test o de un ejemplo de un archivo (módulo 40, §3).
- El *budget* `anyComponentStyle` de `angular.json` (4 kB de aviso por defecto) te avisa si un *component* arrastra demasiado CSS.

## 4. *Responsive* moderno

```scss
.layout {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(18rem, 100%), 1fr));   /* tantas columnas como quepan */
  gap: clamp(0.75rem, 2vw, 1.5rem);                                           /* espacio fluido */
}

h1 { font-size: clamp(1.5rem, 1rem + 2vw, 2.5rem); }                          /* tipografía fluida */

.panel { inline-size: min(100%, 60rem); margin-inline: auto; }
```

- `clamp(mín, ideal, máx)` usa el valor ideal, sin bajar del mínimo ni pasar del máximo. Con `clamp(0.75rem, 2vw, 1.5rem)`: en una ventana de 400 px, `2vw` son 8 px y se queda en 12 px (el mínimo); a 1000 px, 20 px; a 1600 px, 24 px (el máximo).
- `repeat(auto-fill, minmax(18rem, 1fr))`: tantas columnas de al menos 18rem como quepan, repartiendo lo que sobra. En 1000 px (sin contar el `gap`) caben 3 de 288 px, y cada una acaba midiendo 333 px. El `min(18rem, 100%)` hace que, en una pantalla más estrecha que 18rem, la columna mida el 100 % en vez de desbordar.
- `inline-size` y `margin-inline` son `width` y `margin-left` + `margin-right`, pero respetan la dirección de escritura.
- *Mobile first*: estilos base para móvil y `@media (min-width: …)` para ampliar.
- Unidades `dvh`/`svh` para alturas a pantalla completa en móviles: `100vh` es la altura con la barra del navegador escondida, y el contenido queda tapado. `100dvh` (*dynamic*) sigue a la altura real en cada momento; `100svh` (*small*) es siempre la altura con la barra visible. Para un *layout* a pantalla completa, `dvh`.
- `prefers-reduced-motion` y `prefers-contrast` para accesibilidad (módulo 59).
- En TypeScript, para lógica que depende del tamaño (mostrar un `MatSidenav` en modo `over` o `side`), `BreakpointObserver` del CDK (módulo 55).

## 5. Iconos y fuentes

- Iconos: **Material Symbols** (fuente variable) con `<mat-icon fontSet="material-symbols-outlined">`, o SVG (*Scalable Vector Graphics*) en línea/`<img>` para pocos iconos (más ligero).
- Fuentes: alójalas tú (`@fontsource/inter` desde npm) o Google Fonts con `preconnect`. Angular optimiza (*inlining*) las fuentes de Google en el *build* de producción, pero entonces el *build* necesita Internet (módulo 55): en una CI sin red falla. Alojarlas tú (*self-hosting*) evita ese problema y las *requests* a un tercero.

---

## ❌ Errores típicos

- Tailwind dentro de archivos `.scss`.
- Construir nombres de clases de Tailwind dinámicamente.
- `@apply` para todo (repites CSS en vez de crear *components*).
- `ViewEncapsulation.None` o `::ng-deep` para "arreglar" estilos: hacen global la regla. Para cambiar el aspecto de un hijo, pásale una *custom property*, que sí atraviesa la encapsulación.
- Colores literales repartidos por todos los *components* en vez de *tokens*.
- *Media queries* de ventana en *components* reutilizables (mejor *container queries*).
- Alturas `100vh` en móvil (usa `100dvh`).

---

## 🏋️ Ejercicio

1. Integra Tailwind v4 en el `frontend` con un `@theme` que use los colores del *theme* de Material.
2. Maqueta el catálogo con un grid fluido (`auto-fill` + `minmax`) y la tarjeta con *container queries*.
3. Define *tokens* de color para ingresos y gastos con `light-dark()` y comprueba el modo oscuro.
4. Haz un *layout* con cabecera, menú lateral (`MatSidenav`, `over` en móvil y `side` en escritorio) y contenido.
5. Revisa con `ng build` el tamaño del CSS final y el aviso de `anyComponentStyle`.
<details>
<summary>Solución</summary>

**1. Tailwind v4 con los colores de Material:**

```bash
ng add tailwindcss     # crea src/tailwind.css y .postcssrc.json, y lo pone ANTES de styles.scss en angular.json
```

```css
/* Tailwind v4 (módulo 56): en un .css propio, nunca dentro de Sass */
@import 'tailwindcss';

/* Los colores de Tailwind salen del tema de Material: bg-primario, text-texto… */
@theme {
  --color-primario: var(--mat-sys-primary);
  --color-sobre-primario: var(--mat-sys-on-primary);
  --color-superficie: var(--mat-sys-surface);
  --color-superficie-alta: var(--mat-sys-surface-container);
  --color-texto: var(--mat-sys-on-surface);
  --color-texto-suave: var(--mat-sys-on-surface-variant);
  --color-borde: var(--mat-sys-outline-variant);
  --color-ingreso: light-dark(#1b7f3b, #6fdc8c);
  --color-gasto: light-dark(#b3261e, #ffb4ab);
}
```

**2. Catálogo con *grid* fluido y tarjeta con *container queries*:**

```scss
// features/catalogo/components/lista-libros/lista-libros.scss
.rejilla {
  display: grid;
  /* tantas columnas como quepan; min() evita el desbordamiento en pantallas de menos de 16rem */
  grid-template-columns: repeat(auto-fill, minmax(min(16rem, 100%), 1fr));
  gap: clamp(0.75rem, 2vw, 1.5rem);
  --card-padding: 1.25rem; // personaliza LibroCard desde fuera
}
```

```html
<!-- features/catalogo/components/libro-card/libro-card.html -->
<div class="contenido">
  <div class="datos">
    <h3 [style.view-transition-name]="'titulo-' + libro().id">
      <a
        [routerLink]="['/catalogo/libros', libro().id]"
        [appResaltar]="libro().titulo"
        [termino]="termino()"
      ></a>
    </h3>
    <p class="autores">{{ libro().autores.join(', ') }}</p>
    @if (libro().publicado; as publicado) {
      <p>Publicado: {{ publicado | date: 'longDate' }}</p>
    }
  </div>
  <div class="acciones">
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
  </div>
</div>
```

```scss
// features/catalogo/components/libro-card/libro-card.scss
:host {
  display: block;
  container-type: inline-size; /* la tarjeta responde a SU ancho, no al de la ventana */
  padding: var(--card-padding, var(--espacio-4));
  border: 1px solid var(--mat-sys-outline-variant);
  border-radius: var(--radio);
  background: var(--mat-sys-surface-container-low);
  box-shadow: var(--sombra);
}
/* agotada: borde discontinuo y otro fondo. Con opacity, el texto bajaría de 4,5:1 de contraste;
   y la etiqueta "Agotado" lo dice también con palabras, no solo con color */
:host(.agotado) {
  border-style: dashed;
  background: var(--mat-sys-surface-container-highest);
  box-shadow: none;
}
h3 {
  margin: 0 0 var(--espacio-1);
}
.autores {
  color: var(--mat-sys-on-surface-variant);
}
.etiqueta {
  display: inline-block;
  padding: 0.1rem 0.5rem;
  border-radius: 999px;
  background: var(--mat-sys-secondary-container);
  color: var(--mat-sys-on-secondary-container);
  font-size: 0.85rem;
}
.etiqueta--agotado {
  background: var(--mat-sys-error-container);
  color: var(--mat-sys-on-error-container);
}
.etiqueta--ultimo {
  background: var(--mat-sys-tertiary-container);
  color: var(--mat-sys-on-tertiary-container);
}

/* En una columna ancha (≥ 24rem de contenido), datos a la izquierda y acciones a la derecha.
   ⚠️ Una container query NO puede cambiar el propio contenedor (:host): solo a sus descendientes */
.acciones {
  display: flex;
  gap: var(--espacio-2);
  align-items: center;
  flex-wrap: wrap;
}
@container (min-width: 24rem) {
  .contenido {
    display: grid;
    grid-template-columns: 1fr auto;
    column-gap: var(--espacio-4);
    align-items: center;
  }
  .acciones {
    flex-direction: column;
    align-items: flex-end;
  }
}
```

> 🔎 **Comprobado en el navegador** (la salida del final): la *container query* va sobre `.contenido` y no sobre `:host`, porque no puede cambiar el propio contenedor. Y el umbral es `24rem`, no `28rem`: a 520 px de ventana la tarjeta mide 488 px, pero su **contenido** (lo que compara `@container`) mide 446, por debajo de `28rem` (448 px).

**3. *Tokens* de ingresos y gastos** en `styles.scss`, usados en la lista de movimientos (`.importe { color: var(--color-ingreso) }` y `.importe.negativo { color: var(--color-gasto) }`):

```scss
// Tema de Angular Material 3 (módulo 55)
@use '@angular/material' as mat;
// Roboto servida desde nuestro dominio (no desde Google Fonts): sin peticiones a terceros
// (privacidad, RGPD) y sin depender de su red al compilar
@use '@fontsource/roboto/300' as roboto-300;
@use '@fontsource/roboto/400' as roboto-400;
@use '@fontsource/roboto/500' as roboto-500;

html {
  height: 100%;
  color-scheme: light dark; /* claro u oscuro según el sistema */
  @include mat.theme(
    (
      color: (
        primary: mat.$azure-palette,
        tertiary: mat.$orange-palette,
      ),
      typography: Roboto,
      density: 0,
    )
  );
}

:root {
  // tokens propios (módulo 56), fuera de Tailwind para usarlos también en el CSS de los componentes.
  // 🔎 Tailwind v4 solo emite en :root las variables de @theme que alguna clase usa: si ninguna clase usa
  // --color-gasto, el CSS de un component no la encontraría. Por eso se repite aquí. La alternativa con una
  // sola definición es @theme static en tailwind.css (las emite todas); comprobado con el compilador de Tailwind 4
  --espacio-1: 0.25rem;
  --espacio-2: 0.5rem;
  --espacio-4: 1rem;
  --espacio-8: 2rem;
  --radio: 12px;
  --color-ingreso: light-dark(#1b7f3b, #6fdc8c);
  --color-gasto: light-dark(#b3261e, #ffb4ab);
  --sombra: 0 1px 3px rgb(0 0 0 / 0.12);
}

body {
  margin: 0;
  height: 100%;
  background: var(--mat-sys-surface);
  color: var(--mat-sys-on-surface);
  font: var(--mat-sys-body-medium);
}
```

**4. Layout con `MatSidenav`** (`over` en móvil y `side` en escritorio) y Tailwind para maquetar alrededor. La barra superior va dentro de un `<header>` y el menú tiene nombre (`aria-label="Principal"`): así todo el contenido queda en una región (*landmark*) que un lector de pantalla puede saltar o recorrer:

```ts
// core/layout/layout-privado/layout-privado.ts
import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, inject } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';
import { BuscadorAutoresHttp } from '../../autores/buscador-autores-http/buscador-autores-http';
import { ResumenCarrito } from '../../carrito/resumen-carrito/resumen-carrito';
import { AuthStore } from '../../auth/auth-store';
import { Avisos } from '../../avisos/avisos';
import { NotificacionesWs } from '../../notificaciones/notificaciones-ws';

/**
 * Layout de la zona privada (módulo 56): barra superior, menú lateral (encima del contenido en
 * móvil, fijo al lado en escritorio) y el <router-outlet> de las páginas hijas.
 */
@Component({
  selector: 'app-layout-privado',
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    MatSidenavModule,
    MatToolbarModule,
    MatListModule,
    MatButtonModule,
    ResumenCarrito,
    BuscadorAutoresHttp,
  ],
  templateUrl: './layout-privado.html',
  styleUrl: './layout-privado.scss',
})
export default class LayoutPrivado {
  protected readonly auth = inject(AuthStore);
  protected readonly esMovil = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 768px)')
      .pipe(map((r) => r.matches)),
    { initialValue: false },
  );

  constructor() {
    // Notificaciones en tiempo real mientras se está en la zona privada (módulo 51)
    const avisos = inject(Avisos);
    inject(NotificacionesWs)
      .mensajes$.pipe(
        filter((m) => m.tipo === 'notificacion'),
        takeUntilDestroyed(),
      )
      .subscribe((m) => m.tipo === 'notificacion' && avisos.info(m.datos.mensaje));
  }
}
```

```html
<!-- core/layout/layout-privado/layout-privado.html -->
<mat-sidenav-container class="h-dvh">
  <mat-sidenav #menu [mode]="esMovil() ? 'over' : 'side'" [opened]="!esMovil()" class="w-64 p-2">
    <mat-nav-list aria-label="Principal">
      <a
        mat-list-item
        routerLink="/catalogo"
        routerLinkActive="activo"
        (click)="esMovil() && menu.close()"
        >Catálogo</a
      >
      <a
        mat-list-item
        routerLink="/prestamos"
        routerLinkActive="activo"
        [routerLinkActiveOptions]="{ exact: true }"
        (click)="esMovil() && menu.close()"
        >Mis préstamos</a
      >
      <a
        mat-list-item
        routerLink="/gastos"
        routerLinkActive="activo"
        [routerLinkActiveOptions]="{ exact: true }"
        (click)="esMovil() && menu.close()"
        >Gastos</a
      >
      @if (auth.tieneRol('bibliotecario')) {
        <a
          mat-list-item
          routerLink="/admin"
          routerLinkActive="activo"
          (click)="esMovil() && menu.close()"
          >Administración</a
        >
      }
    </mat-nav-list>
    <aside class="mt-4 flex flex-col gap-4 border-t border-borde pt-4 text-sm">
      <app-resumen-carrito />
      <app-buscador-autores-http />
    </aside>
  </mat-sidenav>

  <mat-sidenav-content class="flex flex-col">
    <header class="sticky top-0 z-10">
      <mat-toolbar class="gap-2">
        @if (esMovil()) {
          <button matIconButton type="button" aria-label="Abrir el menú" (click)="menu.toggle()">
            ☰
          </button>
        }
        <strong class="flex-1">Biblioteca</strong>
        <span class="usuario hidden text-sm sm:inline">{{
          auth.usuario()?.nombre || auth.usuario()?.email
        }}</span>
        <button matButton type="button" (click)="auth.logout()">Salir</button>
      </mat-toolbar>
    </header>
    <main class="mx-auto w-full max-w-6xl flex-1 p-4">
      <router-outlet />
    </main>
  </mat-sidenav-content>
</mat-sidenav-container>
```

```scss
// core/layout/layout-privado/layout-privado.scss
.activo {
  background: var(--mat-sys-secondary-container);
}
```

**5. Tamaño del CSS:**

```
styles-….css | styles | 30.26 kB | 4.77 kB      ← Material + Tailwind (solo las clases usadas) + Roboto
```

Ningún *component* supera el aviso de `anyComponentStyle` (4 kB). El *bundle* **inicial** lo vigila otro *budget*, que el módulo 57 trata a fondo (recuerda el `MatPaginatorIntl` del módulo 55: en `app.config.ts`, en vez de en los `providers` del *component*, lo dispararía con 858 kB).

**Comprobación en el navegador:**

```python
# scripts/comprobar-estilos.py
"""Módulo 56 en el navegador: Tailwind, layout con MatSidenav, container queries y modo oscuro."""
import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 800}); pg = ctx.new_page()
    for _ in range(3):
        pg.goto("http://localhost:4200/login"); pg.wait_for_selector("input[type=email]")
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]")
        try:
            pg.wait_for_selector("app-libro-card, [role=alert]", timeout=15000)
        except Exception:
            print("  (recarga de Vite al optimizar dependencias; otra vez)"); continue
        if pg.locator("app-libro-card").count(): break
        print("  (throttle, esperando)"); time.sleep(61)

    estilo = lambda sel, prop: pg.eval_on_selector(sel, f"e => getComputedStyle(e).{prop}")
    print("1. Tailwind en la plantilla: main max-width", estilo("main", "maxWidth"), "| cabecera position", estilo("header", "position"))
    print("2. Escritorio (1280 px): sidenav", pg.get_attribute("mat-sidenav", "class").split()[-1] if False else
          ("side, abierto" if pg.locator("mat-sidenav.mat-drawer-side.mat-drawer-opened").count() else "?"),
          "| botón ☰:", pg.locator("button[aria-label='Abrir el menú']").count())
    tarjetas = pg.locator("app-libro-card")
    print("3. Rejilla:", len(set(round(tarjetas.nth(i).bounding_box()["x"]) for i in range(min(6, tarjetas.count())))), "columnas |",
          "tarjeta", round(tarjetas.first.bounding_box()["width"]), "px → display", estilo("app-libro-card .contenido", "display"))

    pg.set_viewport_size({"width": 390, "height": 800}); pg.wait_for_timeout(500)
    print("4. Móvil (390 px): sidenav abierto:", pg.locator("mat-sidenav.mat-drawer-opened").count(), "| modo over:", pg.locator("mat-sidenav.mat-drawer-over").count(),
          "| botón ☰:", pg.locator("button[aria-label='Abrir el menú']").count())
    pg.click("button[aria-label='Abrir el menú']"); pg.wait_for_timeout(500)
    print("   ☰ → abierto:", pg.locator("mat-sidenav.mat-drawer-opened").count())
    pg.click("mat-nav-list a:has-text('Gastos')"); pg.wait_for_timeout(500)
    print("   elegir 'Gastos' → se cierra:", pg.locator("mat-sidenav.mat-drawer-opened").count() == 0, "|", pg.url.split("4200")[1])

    pg.set_viewport_size({"width": 520, "height": 800}); pg.goto("http://localhost:4200/catalogo"); pg.wait_for_selector("app-libro-card")
    pg.wait_for_timeout(300)
    print("5. 520 px (menú encima, 1 columna ancha): tarjeta", round(tarjetas.first.bounding_box()["width"]), "px → display", estilo("app-libro-card .contenido", "display"),
          "(container query: ≥ 24rem = 384 px de contenido)")

    pg.goto("http://localhost:4200/labs/movimientos"); pg.click("#modo-virtual"); pg.wait_for_selector(".importe.negativo")
    color = lambda: (estilo(".importe:not(.negativo)", "color"), estilo(".importe.negativo", "color"), estilo("body", "backgroundColor"))
    print("6. Tokens light-dark(): claro (ingreso, gasto, fondo) =", color())
    pg.emulate_media(color_scheme="dark"); pg.wait_for_timeout(100)
    print("                          oscuro =", color())
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Tailwind en la plantilla: main max-width 1152px | cabecera position sticky
> 2. Escritorio (1280 px): sidenav side, abierto | botón ☰: 0
> 3. Rejilla: 3 columnas | tarjeta 280 px → display block
> 4. Móvil (390 px): sidenav abierto: 0 | modo over: 1 | botón ☰: 1
>    ☰ → abierto: 1
>    elegir 'Gastos' → se cierra: True | /gastos
> 5. 520 px (menú encima, 1 columna ancha): tarjeta 488 px → display grid (container query: ≥ 24rem = 384 px de contenido)
> 6. Tokens light-dark(): claro (ingreso, gasto, fondo) = ('rgb(27, 127, 59)', 'rgb(179, 38, 30)', 'rgb(250, 249, 253)')
>                           oscuro = ('rgb(111, 220, 140)', 'rgb(255, 180, 171)', 'rgb(18, 19, 22)')
> ```

En los tests, `app.spec.ts` busca ahora el menú en `mat-nav-list` (el `<nav>` de la cabecera del módulo 50 pasa al menú lateral). Y como Tailwind ya trae la utilidad `sr-only`, el catálogo deja de definir la suya.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cómo integrarías Tailwind v4 en un proyecto Angular? ¿Qué limitación tiene con Sass?
2. ¿Por qué no se deben construir nombres de clases de Tailwind de forma dinámica?
3. ¿Qué son las *container queries* y cuándo son mejores que las *media queries*?
4. ¿Cómo harías que Tailwind y Angular Material compartan colores?
5. ¿Cómo implementarías el modo oscuro (*dark mode*) sin duplicar todos los estilos?
