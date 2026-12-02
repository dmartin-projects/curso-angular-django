# 108 · Diseño, responsive y gráficos: Gastos con cara nueva

> **Objetivo:** pasar la interfaz de Gastos de "Material por defecto" a un **sistema de diseño** propio, oscuro y claro, que contesta lo primero que alguien quiere saber al abrir la app: **cuánto le queda para acabar el mes y si va bien**. Tokens de color en un solo sitio que leen Material, Tailwind y los gráficos; un **tema** que la persona elige y se recuerda; **navegación responsive** (lateral en escritorio, barra inferior en el móvil); un **resumen** calculado con una función pura en céntimos; **TradingView Lightweight Charts** para las series en el tiempo junto a Chart.js para lo demás; y **accesibilidad** comprobada: estado siempre con texto, contraste AA en los dos temas, foco visible y un enlace para saltar al contenido.
>
> **Parte 8 · Diseño.** Sobre el módulo 107. El código de referencia está en los *commits* `Módulo 108 (fase 1)` a `(fase 3)` y `Módulo 108 (ejercicios)` del repo `4.proyecto-final-ampliado` (`git show --stat <commit>` para ver qué añaden). Algunas piezas que el texto enseña en el cuerpo están en el repo en *commits* posteriores a la fase 3: la previsión de fin de mes (§3.2), "Saltar al contenido" (§6.4) y el contraste de los tokens (ejercicio 1) están en `Módulo 108 (ejercicios)`, y los campos con `appearance="outline"` sin `MAT_FORM_FIELD_DEFAULT_OPTIONS`, con su E2E (§1.2 y §8), en `Módulo 108: el bundle inicial vuelve por debajo de su presupuesto`, que va después de los ejercicios (en la fase 3, `app.config.ts` aún llevaba el token). Para comparar tu proyecto, lo que vale es el texto. Es un módulo **al final**: los módulos 70-107 siguen con la interfaz de antes, y aquí se cambia de una vez.
>
> **Módulos que se aplican:** 41 y 47 (*signals*, `toSignal`), 55 (Angular Material, su *theming* y el *virtual scroll*), 56 (Tailwind y diseño *responsive*), 57 (`@defer` y los *bundle budgets*), 59 (accesibilidad), 61 (Chart.js), 70 y 72 (el importe con signo, en `Decimal`), 80 (la arquitectura del *frontend* y sus fronteras), 81 (el *dashboard* y la PWA), 82 (Vitest, Playwright con axe y `light-dark()`) y 97 (los gráficos del asistente, que heredan el tema).
>
> **Documentación oficial:** [Angular Material: *theming*](https://material.angular.dev/guide/theming) · [CSS `light-dark()`](https://developer.mozilla.org/en-US/docs/Web/CSS/color_value/light-dark) · [Tailwind CSS 4: `@theme`](https://tailwindcss.com/docs/theme) · [TradingView Lightweight Charts](https://tradingview.github.io/lightweight-charts/) · [Chart.js](https://www.chartjs.org/docs/latest/) · [WCAG 2.2](https://www.w3.org/TR/WCAG22/) · [WAI-ARIA: `meter`](https://www.w3.org/TR/wai-aria-1.2/#meter)
>
> **Versiones (comprobadas el 15 de noviembre de 2026):** Angular 22.2 y Angular Material 22.2, Tailwind CSS 4.3, `lightweight-charts` 5.2.1 (fijada con `~`), Chart.js 4.5.1, `@fontsource-variable/plus-jakarta-sans` 5.3.0, Playwright 1.64, Vitest 5.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos. El §1 empieza por el código; aquí verás **qué problema resuelve un sistema de diseño** y por qué casi todo el trabajo está en decidir qué se enseña, no en los colores.

### El problema, con un ejemplo que ya conoces

Abre el resumen de Gastos tal como quedó en el 107:

![El resumen antes del módulo 108, en escritorio: cuatro tarjetas de cifras (gastos, ingresos, balance, frente al mes anterior), una tarta por categoría, el gasto acumulado del mes, los últimos 12 meses, una lista de presupuestos con una barra fina y "¿Qué días gastáis más?". Todo con el tema claro por defecto de Material](img/108-resumen-antes-escritorio.png)

Todo es correcto, y nada contesta la pregunta. Para saber "¿voy bien este mes?" hay que mirar el gasto acumulado, buscar los presupuestos más abajo, sumarlos de cabeza y calcular qué parte del mes ha pasado. Y en un móvil de 390 px, el menú lateral se esconde tras un botón de hamburguesa y las tarjetas se apilan sin orden: lo importante queda donde caiga.

![El resumen antes del módulo 108, en un móvil de 390 px: el menú tras el botón de hamburguesa y, una debajo de otra, las cuatro tarjetas de cifras, la tarta por categoría, el gasto acumulado, los últimos 12 meses y, muy abajo, los presupuestos](img/108-resumen-antes-movil.png)

Hay un segundo problema, menos visible: **los colores viven en muchos sitios**. Material tiene su paleta, Tailwind la suya, Chart.js pinta en un `<canvas>` que no lee CSS, y cada pantalla añadió algún `text-red-600` suelto. Cambiar el color de "te has pasado" exige buscarlo en veinte archivos, y un modo oscuro es imposible sin tocarlos todos.

### La idea en una imagen

![El resumen después del módulo 108, en escritorio y con el tema oscuro: arriba, la tarjeta "Te quedan 227,53 €" con el estado "Vas bien", el gasto diario que queda, la diferencia con lo previsto, la previsión de fin de mes y la barra con la raya de hoy; a su lado, los presupuestos con su estado; debajo, "Cómo va el mes" con Lightweight Charts y, después, los gráficos de Chart.js](img/108-resumen-despues-escritorio.png)

La captura es la casa de demostración el día 15: 172,47 € gastados en Supermercado, de 400 €.

Cuatro piezas:

- **Tokens.** Unas veinte variables CSS (`--c-fondo`, `--c-texto`, `--c-bien`…) definidas **una vez**, cada una con su valor claro y oscuro (`light-dark()`). Material, Tailwind y los gráficos leen de ellas. Cambiar un color es cambiar una línea.
- **Lo primero, la respuesta.** "Te quedan X €", "unos Y € al día", "hoy llevas Z € más o menos de lo previsto", con el **estado en palabras** (Vas bien, Va algo rápido, Te has pasado) y una barra con la raya de **hoy**. Lo calcula una función pura, en céntimos, con tests.
- **El móvil no es el escritorio estrecho.** Por debajo de 768 px la navegación baja al pulgar (cuatro secciones y "Más"), los filtros secundarios se pliegan y el orden de las tarjetas se piensa para una columna.
- **Dos librerías de gráficos, cada una para lo suyo.** Lightweight Charts para series en el tiempo (ejes de fechas, cruceta, escalas separadas); Chart.js para tartas y barras por categoría.

La analogía: un **cuadro de mandos de coche**. El velocímetro está delante y es grande, porque es lo que miras cada pocos segundos; el cuentakilómetros parcial, pequeño y a un lado. El testigo de la reserva no es solo una luz naranja: tiene un dibujo, para quien no distingue el naranja. Y el salpicadero de noche usa los mismos indicadores con otra iluminación, no otro salpicadero.

### Pruébalo: la fórmula que parece obvia

La fórmula que parece obvia: "tope del mes = suma de los presupuestos; te quedan = tope − gasto del mes". Calcúlala con un caso pensado para que falle: mitad de noviembre, un solo presupuesto (Supermercado, 400 €), 339,13 € gastados en él y 177,77 € en otras categorías:

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/108-diseno/` (la crea el primer comando), fuera de Gastos. Crea ahí `ritmo.mjs` con el código de abajo.

```bash
mkdir -p ~/cursos/labs/108-diseno && cd ~/cursos/labs/108-diseno
# crea ritmo.mjs con el código de abajo
node ritmo.mjs
```

```javascript
// Mitad de noviembre (día 15 de 30). Un solo presupuesto: Supermercado, 400 €.
const gastoDelMes = 516.90;            // todo lo gastado: súper, ropa, farmacia, restaurantes…
const presupuestos = [{ categoria: 'Supermercado', importe: 400, gastado: 339.13 }];

const tope = presupuestos.reduce((s, p) => s + p.importe, 0);
const previstoHoy = (tope * 15) / 30;

// La que parece obvia: el gasto TOTAL contra la suma de los presupuestos
console.log('Con el total:      te quedan', (tope - gastoDelMes).toFixed(2));

// La buena: solo lo gastado en las categorías CON presupuesto
const enPresupuestos = presupuestos.reduce((s, p) => s + p.gastado, 0);
console.log('Solo presupuestos: te quedan', (tope - enPresupuestos).toFixed(2));
console.log('Fuera de presupuesto:', (gastoDelMes - enPresupuestos).toFixed(2));
console.log('Diferencia con lo previsto:', (enPresupuestos - previstoHoy).toFixed(2));

// Y la coma flotante, por si alguien suma euros con decimales
console.log(1.10 + 2.20);
console.log((Math.round(1.10 * 100) + Math.round(2.20 * 100)) / 100);
```

```text
Con el total:      te quedan -116.90
Solo presupuestos: te quedan 60.87
Fuera de presupuesto: 177.77
Diferencia con lo previsto: 139.13
3.3000000000000003
3.3
```

Lo que tienes que ver:

- **Con el total sale negativo** (−116,90: "te has pasado") aunque el único presupuesto va por 339 de 400.
- **Solo con lo presupuestado quedan 60,87 €**, y los 177,77 € de fuera se enseñan aparte. Pero a mitad de mes ya se llevan 139,13 € más de lo previsto (200): va rápido, que es lo que hay que decir.
- **`1.10 + 2.20` no es `3.3`** en coma flotante. En céntimos enteros, sí.

Esa fórmula le diría "**te has pasado en 116,90 €**" a alguien cuyo único presupuesto iba por 339 de 400. El error: comparar **todo** el gasto con la suma de **algunos** presupuestos. Bastaba comprarse una chaqueta (Ropa, sin presupuesto) para "pasarse" en el súper. La fórmula buena mide el ritmo solo con lo gastado en categorías con presupuesto y enseña lo de fuera aparte: "Además, 177,77 € en categorías sin presupuesto (no cuentan para el ritmo)".

Es el tipo de error que no encuentra ningún revisor de diseño, porque la pantalla queda preciosa. Lo encuentra un test con números reales (§8).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Tokens `--c-*` con `light-dark()` | Un color, un sitio, dos temas | Colores sueltos en veinte archivos; el modo oscuro, imposible |
| `mat.theme-overrides` | Material pinta con nuestros tokens | Botones y campos con el azul de Material encima de nuestro fondo |
| `@theme` de Tailwind | `bg-elevada`, `text-bien`… con los mismos tokens | Dos paletas que se separan con el tiempo |
| Servicio `Tema` | La persona elige oscuro, claro o el del sistema | Un tema impuesto, o un salto de oscuro a claro al aparecer la primera pantalla |
| `ritmoDelMes()`, pura y en céntimos | El cálculo del resumen, probado sin navegador | Fórmulas en la plantilla, sin tests, con 3,3000000000000003 |
| Estado con texto | WCAG 1.4.1: el color no es el único indicador | "Va algo rápido" invisible para quien no distingue el naranja |
| `role="meter"` en la barra | Un lector de pantalla oye "172,47 € de 400,00 €" | Un `div` de colores mudo |
| Barra inferior en el móvil | La navegación al alcance del pulgar | Hamburguesa: dos toques para cada sección |
| Lightweight Charts | Ejes de fechas, cruceta y dos escalas en un gráfico | Chart.js forzado a hacer de gráfico financiero |
| `colorDeToken()` | El `<canvas>` no entiende `var()` | Gráficos negros sobre fondo negro al cambiar de tema |
| `import()` dinámico en `serie-temporal.ts` | La librería va en su propio *chunk* | 55 kB comprimidos más en la carga inicial |
| `@defer (on viewport)` en el resumen | Ese *chunk* (y el componente) solo se descargan si la tarjeta llega a verse | Se descarga siempre al abrir el resumen, aunque nadie llegue al gráfico |
| Contraste comprobado (ejercicio 1) | Los tokens cumplen AA aunque ninguna pantalla los use todavía | Un token nuevo que nadie mide hasta que alguien no lo lee |

### Dónde encaja en Gastos

- **Antes**: la interfaz de las Partes 3 a 7 con Angular Material y Tailwind (55-56), los gráficos de Chart.js (61), el *dashboard* (81), la arquitectura por *features* con sus fronteras (80) y los E2E con axe y `light-dark()` para los importes (82). El *endpoint* `GET /hogares/{id}/dashboard/` ya da todo lo necesario: el **backend no cambia**.
- **Ahora**: `styles.scss` con los tokens, `core/tema/`, el armazón responsive, `shared/utils/ritmo.ts` y `tokens.ts`, `shared/components/barra-presupuesto` y `serie-temporal`, la función `ritmoDelMes()` y el resumen nuevo, Presupuestos y Movimientos adaptados.
- **Después**: cualquier pantalla nueva usa los tokens y las piezas compartidas. Las que no se tocaron (tickets, importaciones, categorías, informes, asistente, cuenta) heredan el tema sin cambios porque usan Material y las utilidades de Tailwind.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Por qué el ritmo no se mide con el gasto total del mes?</summary>

Porque el tope es la suma de los presupuestos, y los presupuestos solo cubren algunas categorías. Comparar el total con ese tope mezcla dos cosas distintas: cualquier gasto en una categoría sin presupuesto empuja hacia "te has pasado" aunque todos los presupuestos vayan bien. Se mide lo gastado **en categorías con presupuesto** contra su suma, y lo de fuera se enseña aparte.
</details>

<details>
<summary>2. Pregunta de entrevista: "How do you implement dark mode in a component library you don't own?"</summary>

**In English:** I don't fight the library's styles one by one. I define semantic design tokens as CSS custom properties — background, surface, text, accent, status colors — each with a light and a dark value via `light-dark()`, and switch `color-scheme` on the root. Then I map the library's own system tokens to mine (in Angular Material, `theme-overrides`), and the utility framework's theme too. Canvas-based charts can't read CSS variables, so I resolve the tokens to real colors at paint time and repaint when the theme changes.
</details>

<details>
<summary>3. ¿Por qué dos librerías de gráficos y no una?</summary>

Porque hacen cosas distintas bien. Lightweight Charts está hecha para series en el tiempo: eje de fechas real, cruceta, varias escalas en el mismo gráfico (el histograma diario abajo, el acumulado arriba) y un rendimiento muy bueno en `<canvas>`. No tiene tartas. Chart.js sí, y ya estaba en el proyecto (61) para categorías y meses. Las dos se cargan diferidas, así que no suman a la carga inicial.
</details>

> **Ahora sí, el detalle.** Los tokens (§1), el tema (§2), el resumen (§3), los gráficos (§4), el *layout* responsive (§5), la accesibilidad (§6), las demás pantallas (§7), los tests (§8), una revisión crítica (§9) y lo que se comprobó (§10).

---

## 1. Los tokens: un color, un sitio

### 1.1 Por qué variables CSS y no variables de Sass

Sass compila: `$fondo: #0f1421` desaparece en el CSS final, y cambiar de tema exige compilar otro CSS. Las **variables CSS** viven en el navegador: se pueden cambiar en tiempo de ejecución, se heredan por el árbol y las lee cualquiera que pinte, incluido JavaScript. Por eso los tokens son `--c-*` en `:root`.

Y para no definir cada token dos veces (uno por tema), `light-dark(claro, oscuro)`: el navegador elige el valor según el `color-scheme` del elemento. Ya lo usaste en el 82 para los importes; aquí es la base de todo.

```scss
// frontend/src/styles.scss (extracto)
:root {
  color-scheme: dark;

  --c-fondo: light-dark(#f4f6fa, #0f1421);
  --c-superficie: light-dark(#ffffff, #161c2c);
  --c-elevada: light-dark(#edf0f6, #1c2335);
  --c-borde: light-dark(#dce1ea, #222a3d); /* separadores: decorativos, sin mínimo de contraste */
  --c-contorno: light-dark(#767f93, #6b7794); /* bordes de controles: ≥ 3:1 */
  --c-texto: light-dark(#141a29, #e6e9f0);
  --c-secundario: light-dark(#535c70, #9aa3b5);

  --c-acento: light-dark(#2f5be6, #3461f0); /* relleno de botones: blanco encima ≥ 5:1 */
  --c-acento-texto: light-dark(#2f5be6, #8aa6ff); /* enlaces y texto en acento */
  --c-acento-suave: light-dark(#e3e9fd, #1f2a4d);

  --c-bien: light-dark(#0b7564, #5fd3bf); /* vas bien */
  --c-rapido: light-dark(#9a5300, #ffb877); /* vas rápido */
  --c-pasado: light-dark(#b93a2a, #ff8a7a); /* te has pasado */

  --radio-tarjeta: 20px;
  --radio-control: 12px;
}

:root[data-tema='claro'] {
  color-scheme: light;
}
:root[data-tema='sistema'] {
  color-scheme: light dark;
}
```

Tres decisiones que no se ven a simple vista:

- **Los nombres dicen para qué, no qué color.** `--c-pasado`, no `--c-rojo`. En el tema claro es un rojo oscuro (`#b93a2a`) y en el oscuro un salmón (`#ff8a7a`): el mismo rojo no se lee en los dos fondos.
- **Dos acentos.** El azul de relleno de los botones (`--c-acento`) y el azul para texto (`--c-acento-texto`). En oscuro, un texto `#3461f0` sobre `#161c2c` no llega a 4,5:1; un relleno con texto blanco encima, sí. Cada uso tiene su token.
- **Borde y contorno no son lo mismo.** El separador entre filas es decorativo y puede ser casi invisible. El borde de un campo de formulario indica dónde se escribe: WCAG 1.4.11 le pide 3:1 con el fondo. Por eso `--c-borde` y `--c-contorno`.

> 💡 **Por qué `#3461f0` y no un azul más vivo como `#3b6cff`:** con texto blanco encima, `#3b6cff` da 4,4:1, por debajo de AA; `#3461f0` pasa de 5:1. La diferencia a la vista es mínima; para alguien con baja visión, no.

### 1.2 Material lee nuestros tokens

Angular Material 22 genera sus colores con *system tokens* (`--mat-sys-primary`, `--mat-sys-surface`…). En vez de pelearse con cada componente, se apuntan esos tokens a los nuestros con `mat.theme-overrides`:

```scss
html {
  @include mat.theme(
    (
      color: (primary: mat.$blue-palette, tertiary: mat.$orange-palette),
      typography: 'Plus Jakarta Sans Variable',
      density: 0,
    )
  );

  @include mat.theme-overrides(
    (
      primary: var(--c-acento),
      on-primary: #ffffff,
      primary-container: var(--c-acento-suave),
      on-primary-container: var(--c-texto),
      surface: var(--c-fondo),
      on-surface: var(--c-texto),
      on-surface-variant: var(--c-secundario),
      surface-container: var(--c-superficie),
      surface-container-high: var(--c-elevada),
      outline: var(--c-contorno),
      outline-variant: var(--c-borde),
      error: var(--c-pasado),
      corner-large: var(--radio-tarjeta),
      corner-medium: var(--radio-control),
      // … (surface-container-lowest/low/highest, secondary-container: ver el archivo)
    )
  );

  @include mat.card-overrides((elevated-container-elevation: none, title-text-weight: 600 /* … */));
  @include mat.form-field-overrides((outlined-outline-color: var(--c-contorno) /* … */));
}
```

`mat.theme()` sigue haciendo falta: genera la tipografía, la densidad y los tokens que no sobrescribimos. Los `*-overrides` de cada componente afinan lo que el tema global no cubre (las tarjetas sin sombra, los campos con contorno).

Los campos con contorno (más ligeros sobre el fondo oscuro que el relleno gris) se piden en cada plantilla: `<mat-form-field appearance="outline">`. La documentación de Material sugiere un valor por defecto global, `MAT_FORM_FIELD_DEFAULT_OPTIONS` en `app.config.ts`, y aquí no se usa: con él, el *bundle* inicial pasa de **793,75 kB a 935,24 kB**, por encima del presupuesto de 800 kB de `angular.json` (57). Importar ese token en la configuración arrastra `@angular/material/form-field` y, con él, `@angular/forms` a la carga inicial, aunque la primera pantalla no tenga ni un campo. Es el mismo problema que `core/auth/reautenticacion.ts` ya evitaba con el diálogo. Con el atributo en los 34 campos y sin el token: 790,49 kB. Un E2E vigila que ningún campo se quede sin contorno (`e2e/contraste.spec.ts`, §8).

> 💡 **Cómo averiguar qué ha entrado en el *bundle* inicial.** `ng build --stats-json` deja `dist/gastos/browser-stats.json`, el *metafile* de esbuild: qué módulos acaban en cada *chunk*. Comparando los *chunks* iniciales con y sin el token, salen `@angular/forms` (+94,7 kB) y `@angular/material` (+68 kB). Un aviso de presupuesto se investiga, no se sube el presupuesto.

### 1.3 Tailwind lee los mismos tokens

```css
/* frontend/src/tailwind.css */
@theme {
  /* … los del módulo 56 (primario, superficie, texto…) siguen leyendo de Material … */
  --color-fondo: var(--c-fondo);
  --color-elevada: var(--c-elevada);
  --color-borde: var(--c-borde);
  --color-acento: var(--c-acento);
  --color-acento-texto: var(--c-acento-texto);
  --color-acento-suave: var(--c-acento-suave);
  --color-bien: var(--c-bien);
  --color-rapido: var(--c-rapido);
  --color-pasado: var(--c-pasado);
  --radius-tarjeta: var(--radio-tarjeta);
  --radius-control: var(--radio-control);
  --font-sans: 'Plus Jakarta Sans Variable', system-ui, sans-serif;
}
```

Así `bg-elevada`, `text-pasado` o `rounded-tarjeta` existen como utilidades y cambian con el tema. Las de antes (`text-texto-suave`, `bg-superficie-alta`) siguen funcionando porque leen de Material, que ahora lee de nuestros tokens: **una sola fuente de verdad**, con dos caminos para llegar.

### 1.4 La fuente, en tu servidor

Plus Jakarta Sans se instala con `@fontsource-variable/plus-jakarta-sans` y se declara en `angular.json` (`styles`), en lugar de Roboto. Variable: un archivo para todos los pesos. **Autoalojada, no Google Fonts por CDN**: no hay una petición a un tercero con la IP de cada visitante (el RGPD y una sentencia de 2022 en Alemania lo pusieron sobre la mesa), funciona sin red en la PWA del 81 y no depende de que el CDN responda.

Y una clase para las cifras: `tabular-nums` (`font-variant-numeric: tabular-nums`). Con cifras proporcionales, "111,09 €" y "18,39 €" no alinean los decimales en una columna.

---

## 2. El tema: oscuro, claro o el del sistema

```typescript
// frontend/src/app/core/tema/tema.ts
import { DOCUMENT } from '@angular/common';
import { effect, inject, Injectable, signal } from '@angular/core';

export type ModoTema = 'oscuro' | 'claro' | 'sistema';

const CLAVE = 'gastos.tema';
const MODOS: readonly ModoTema[] = ['oscuro', 'claro', 'sistema'];

/**
 * Módulo 108: oscuro por defecto, claro o "como el sistema" si la persona lo elige.
 *
 * Solo pone data-tema en <html>; los colores salen de light-dark() en styles.scss. La elección se
 * guarda en localStorage, que es una comodidad de este navegador (no un dato de la cuenta): si el
 * almacenamiento no está disponible (modo privado, bloqueado), se usa el oscuro y no falla nada.
 */
@Injectable({ providedIn: 'root' })
export class Tema {
  private readonly html = inject(DOCUMENT).documentElement;
  readonly modo = signal<ModoTema>(leer());

  constructor() {
    effect(() => {
      const modo = this.modo();
      if (modo === 'oscuro') delete this.html.dataset['tema'];
      else this.html.dataset['tema'] = modo;
      try {
        localStorage.setItem(CLAVE, modo);
      } catch {
        // sin almacenamiento: el tema dura lo que la pestaña
      }
    });
  }

  elegir(modo: ModoTema) {
    this.modo.set(modo);
  }
}

function leer(): ModoTema {
  try {
    const guardado = localStorage.getItem(CLAVE);
    // nunca confiar en lo guardado: solo uno de los tres valores conocidos llega al DOM
    return MODOS.find((m) => m === guardado) ?? 'oscuro';
  } catch {
    return 'oscuro';
  }
}
```

- **El servicio solo pone un atributo.** Los colores los decide el CSS (`data-tema` → `color-scheme` → `light-dark()`). No hay una lista de colores en TypeScript que mantener a la par.
- **`localStorage`, con `try`.** En una ventana privada de algunos navegadores, o con el almacenamiento bloqueado, `localStorage` lanza. Sin el `try`, la app no arrancaría. Es una comodidad de este navegador, no un dato de la cuenta: el tema de tu portátil no tiene por qué ser el de tu móvil.
- **Lo guardado se valida.** `localStorage` lo puede escribir cualquier *script* del mismo origen o la propia persona desde las herramientas del navegador. Solo uno de los tres valores conocidos llega al DOM. Hay un test con un valor inventado (§8).
- **Se instancia al arrancar** (`inject(Tema)` en el `provideAppInitializer` de `app.config.ts`), antes de pintar nada: así no hay salto **una vez arrancada** la app. Antes del arranque, el navegador ya pinta el fondo con el CSS, todavía en oscuro: quien eligió claro ve un instante de fondo oscuro. La solución habitual es un *script* mínimo en `index.html` que ponga `data-tema` antes de cargar nada. Aquí no se añade: con la CSP del 86, un *script* en línea necesita su *hash* en la cabecera, y habría que mantenerlo a la par en Caddy y en Vercel cada vez que cambie una coma, a cambio de un instante de fondo oscuro solo para quien eligió claro.

La persona lo elige en **Mi cuenta → Apariencia**, un submenú con `role="menuitemradio"` y `aria-checked`: un lector de pantalla anuncia "Claro, opción de menú, marcada".

---

## 3. El resumen: "te quedan X € para acabar el mes"

### 3.1 Qué se enseña y en qué orden

La tarjeta principal contesta, en este orden:

1. **Te quedan 227,53 €** (o "Te has pasado en…"), grande.
2. **El estado en palabras**: Vas bien, Va algo rápido, Te has pasado.
3. **Unos 14,22 € al día** hasta el último día del mes.
4. **Hoy llevas 27,53 € menos de lo previsto.**
5. **A este ritmo acabarás el mes en 344,94 €** de los 400 presupuestados (a partir del día 7, §3.2).
6. La **barra** con lo gastado y la **raya de hoy**: dónde deberías ir si gastaras lo mismo cada día.
7. Lo gastado **fuera de presupuesto**, aparte y en pequeño.

Sin presupuestos no se inventa un tope: "Llevas gastado X; el mes anterior, entero, Y", y un enlace para crear el primero. Un mes pasado habla en pasado ("Os sobraron…", "Gastasteis X de Y"); uno futuro dice que aún no ha empezado.

### 3.2 La función pura

Todo ese cálculo vive en una función **sin Angular y sin reloj**: recibe la respuesta del *endpoint* y la fecha de hoy, y devuelve un objeto con todo lo que la plantilla necesita. Se prueba con Vitest sin `TestBed` ni relojes falsos.

```typescript
// frontend/src/app/features/dashboard/services/ritmo-del-mes.ts, resumido
const centimos = (importe: string | number) => Math.round(Number(importe) * 100);
const euros = (c: number) => c / 100;

/**
 * Con menos de una semana de datos, un solo gasto grande (la compra del mes el día 2) dispara la previsión de fin
 * de mes. Antes de ese día no se enseña.
 */
export const DIAS_PARA_PREVER = 7;

export function ritmoDelMes(d: Dashboard, hoy: string): RitmoDelMes {
  const mes = d.mes.slice(0, 7);
  const diasDelMes = diasDe(mes);
  const mesDeHoy = hoy.slice(0, 7);
  // Comparar AAAA-MM como texto funciona: el orden alfabético coincide con el cronológico
  const momento: MomentoDelMes = mes < mesDeHoy ? 'pasado' : mes > mesDeHoy ? 'futuro' : 'actual';
  const dia =
    momento === 'pasado' ? diasDelMes : momento === 'futuro' ? 0 : Number(hoy.slice(8, 10));

  const gastadoC = centimos(d.gastos);
  // … comun: momento, dia, gastado, acumulado (para el gráfico), porDia …

  const topeC = d.presupuestos.reduce((suma, p) => suma + centimos(p.importe), 0);
  if (topeC === 0) {
    return { ...comun, tipo: 'sin-tope', mesAnterior: euros(centimos(d.gastos_mes_anterior)) };
  }

  const fraccion = dia / diasDelMes;
  const previstoHoyC = Math.round(topeC * fraccion);
  const enPresupuestosC = d.presupuestos.reduce((suma, p) => suma + centimos(p.gastado), 0);
  const quedanC = topeC - enPresupuestosC;
  const diasQueFaltan = diasDelMes - dia + 1; // hoy cuenta: aún se puede gastar hoy
  const alDia =
    momento === 'pasado' || quedanC <= 0 ? null : euros(Math.floor(quedanC / diasQueFaltan));

  // Si se sigue gastando como hasta hoy, ¿dónde acaba el mes? Solo tiene sentido en el mes en curso
  const alFinal =
    momento === 'actual' && dia >= DIAS_PARA_PREVER
      ? euros(Math.round((enPresupuestosC * diasDelMes) / dia))
      : null;

  return {
    ...comun,
    tipo: 'con-tope',
    tope: euros(topeC),
    gastadoEnPresupuestos: euros(enPresupuestosC),
    fueraDePresupuesto: euros(Math.max(0, gastadoC - enPresupuestosC)),
    quedan: euros(quedanC),
    alDia,
    previstoHoy: euros(previstoHoyC),
    alFinal,
    diferencia: euros(enPresupuestosC - previstoHoyC),
    estado: estadoDe(enPresupuestosC, previstoHoyC, topeC),
    // … previsto (la línea del gráfico), presupuestos (cada uno con su estado, de peor a mejor) …
  };
}
```

- **Céntimos enteros.** La API manda importes como texto (`"339.13"`, el `Decimal` del 72). Se convierten a céntimos una vez, se opera con enteros y se vuelve a euros al final. En coma flotante, `1.10 + 2.20` da `3.3000000000000003`, y un "te quedan 0,00 €" que en realidad es `-0.0000000001` pinta "Te has pasado".
- **"Al día" redondea hacia abajo** (`Math.floor`): si dices "unos 14,23 € al día" y son 14,2266…, quien lo siga al pie de la letra se pasa por un céntimo.
- **Hoy cuenta** en los días que faltan: a las nueve de la mañana del día 30, aún queda un día para gastar. Lo previsto, en cambio, se mide **al final** de hoy (`dia / diasDelMes`): cuenta el día de hoy como si ya se pudiera haber gastado entero, igual que "al día". Es la lectura indulgente: medido al principio del día (`(dia − 1) / diasDelMes`), lo previsto sería menor y "rápido" saltaría un día antes. Se elige esta porque las dos frases se leen bien juntas: "hasta esta noche deberías llevar X; desde ahora, unos Y al día".
- **`hoy` entra por parámetro.** Quien llama lo calcula **en la zona horaria del hogar** (`hoyEn(zona)` de `shared/utils/ritmo.ts`): a las 00:30 en Madrid ya es mañana aunque el portátil esté en UTC. El mismo cuidado que en el 96 con las fechas del *prompt*.
- **El tipo distingue los dos casos.** `RitmoConTope | RitmoSinTope` con `tipo` como discriminante: en la plantilla, dentro de `@if (r.tipo === 'con-tope')`, TypeScript sabe que existe `r.tope`; fuera, no compila.

**La previsión de fin de mes.** "Te quedan 227 €" a día 15 no dice si vas a llegar. `alFinal` contesta "si sigues gastando como hasta hoy, ¿cuánto habrás gastado en los presupuestos el último día?": una regla de tres, lo gastado en presupuestos por los días del mes entre el día de hoy.

```typescript
// ritmo-del-mes.models.ts, en RitmoConTope
  /**
   * Dónde acabará el mes si se sigue al ritmo de hoy (lo gastado en presupuestos × días del mes / día).
   * null en meses pasados o futuros y en la primera semana (DIAS_PARA_PREVER).
   */
  alFinal: number | null;
```

```html
<!-- ritmo-del-mes.html, tras "Hoy llevas…" -->
@if (r.alFinal !== null) {
  <!-- La previsión, solo a partir de la primera semana -->
  <p class="frase">
    A este ritmo acabarás el mes en
    <strong class="tabular-nums">{{ r.alFinal | currency }}</strong>
    de los <span class="tabular-nums">{{ r.tope | currency }}</span> presupuestados.
  </p>
}
```

- **Solo en el mes en curso**: en uno pasado ya se sabe cómo acabó; en uno futuro no hay datos.
- **No la primera semana**: la compra grande del día 2 la dispararía. El umbral es una constante exportada, y el test la usa en su nombre: si alguien la cambia a 5, el test sigue diciendo la verdad.
- **Multiplicar antes de dividir**, y en céntimos: `100 € × 30 / 7` en euros da `428.57142857…`; en céntimos y con `Math.round`, `42857` → 428,57.
- **Con lo de presupuestos**, no con el total: la misma regla del §0. La previsión se compara con el tope, y el tope solo cubre esas categorías.

Sus tests, con los demás de `ritmo-del-mes.spec.ts` (§8):

```typescript
// ritmo-del-mes.spec.ts (extracto: dentro del describe('ritmoDelMes'))
describe('a este ritmo, ¿dónde acaba el mes?', () => {
  const conGasto = (gastado: string) =>
    dashboard({ gastos: gastado, presupuestos: [presupuesto('Todo', '600.00', gastado)] });

  it('extrapola lo gastado en presupuestos a los días del mes', () => {
    // 240 en 10 días de 30 → 720 a final de mes
    expect((ritmoDelMes(conGasto('240.00'), '2026-11-10') as RitmoConTope).alFinal).toBe(720);
  });

  it('redondea a céntimos: 100 en 7 días de 30 son 428,57', () => {
    expect((ritmoDelMes(conGasto('100.00'), '2026-11-07') as RitmoConTope).alFinal).toBe(428.57);
  });

  it(`no se atreve antes del día ${DIAS_PARA_PREVER}`, () => {
    expect((ritmoDelMes(conGasto('300.00'), '2026-11-06') as RitmoConTope).alFinal).toBeNull();
  });

  it('un mes pasado no se prevé: ya se sabe cómo acabó', () => {
    const r = ritmoDelMes(
      dashboard({
        mes: '2026-10-01',
        gastos: '500.00',
        presupuestos: [presupuesto('Todo', '600.00', '500.00')],
      }),
      '2026-11-14',
    ) as RitmoConTope;
    expect(r.alFinal).toBeNull();
  });
});
```

**Contraprueba.** Cambia la condición por `momento !== 'futuro'` (sin umbral y también en meses pasados) y quita el `Math.round`: fallan tres tests, "no se atreve antes del día 7" (el umbral), "un mes pasado no se prevé" (el mes pasado) y "redondea a céntimos" (sale 428,5714…).

> 💡 **Para ir más allá:** la extrapolación lineal trata igual el alquiler del día 1 que la compra del sábado. Detectando los cargos que se repiten cada mes (mismo comercio, importe parecido), se podría sumar lo fijo que falta por llegar y extrapolar solo lo variable.

### 3.3 El estado, con holgura

```typescript
// frontend/src/app/shared/utils/ritmo.ts (extracto)
export const TEXTO_ESTADO: Record<Estado, string> = {
  bien: 'Vas bien',
  rapido: 'Va algo rápido',
  pasado: 'Te has pasado',
};

/** Holgura antes de avisar de "rápido": ir un 5 % por encima de lo previsto aún es ir bien. */
export const HOLGURA = 1.05;

export function estadoDe(gastado: number, previsto: number, tope: number): Estado {
  if (gastado > tope) return 'pasado';
  if (gastado > previsto * HOLGURA) return 'rapido';
  return 'bien';
}
```

Sin holgura, gastar 301 € cuando lo previsto eran 300 diría "Va algo rápido". Una alarma que salta por un euro deja de mirarse. Está en `shared/utils/` porque la usan el resumen y la pantalla de Presupuestos: el mismo presupuesto no puede ir "bien" en una pantalla y "rápido" en otra.

`Estado` (el tipo) está en `shared/interfaces/estado-presupuesto.ts`, no en `ritmo.ts`: las reglas de fronteras del 80 no dejan que una interfaz importe de una utilidad, y el *linter* lo marcaría.

### 3.4 La barra, compartida

```typescript
// barra-presupuesto.ts, la plantilla
<div
  class="barra"
  [class.gruesa]="gruesa()"
  role="meter"
  [attr.aria-label]="etiqueta()"
  aria-valuemin="0"
  [attr.aria-valuemax]="importe()"
  [attr.aria-valuenow]="gastado()"
  [attr.aria-valuetext]="(gastado() | currency) + ' de ' + (importe() | currency)"
>
  <span class="relleno" [attr.data-estado]="estado()" [style.width.%]="llenado()"></span>
  @if (hoy() !== null) {
    <span class="hoy" [style.left.%]="hoy()" aria-hidden="true">…</span>
  }
</div>
```

- **`role="meter"`, no `progressbar`.** Una barra de progreso dice "cuánto falta para terminar algo"; un medidor, "cuánto hay de un máximo" (la batería, el disco, un presupuesto). Con `aria-valuetext`, el lector de pantalla dice "172,47 € de 400,00 €" y no "43".
- **El relleno no se sale** (`Math.min(100, …)`): pasarse se dice con el estado y con "te has pasado en…", no con una barra que rompe la tarjeta.
- **La raya de hoy, `aria-hidden`.** Es la misma información que "llevas X más o menos de lo previsto", que ya está en texto. Y desaparece (`hoy = null`) en meses que no son el actual.
- **El estado en palabras lo pone quien la usa**, al lado. La barra solo lleva el color.

---

## 4. Los gráficos

### 4.1 Lightweight Charts para "Cómo va el mes"

El gráfico del mes tiene tres series: el **gasto acumulado** (área), el **ritmo de los presupuestos** (el tope repartido por igual, discontinua) y el **gasto de cada día** (histograma, abajo, con su propia escala para no aplastar el acumulado). Es exactamente lo que hace un gráfico de bolsa: precio, una media y el volumen abajo. Por eso **TradingView Lightweight Charts**: hecha para eso, en `<canvas>`, de código abierto (Apache 2.0).

Una sola pieza compartida, `app-serie-temporal`, que recibe series ya preparadas:

```typescript
// frontend/src/app/shared/interfaces/serie-temporal.ts
/** Un punto de una serie diaria (módulo 108). */
export interface PuntoDeSerie {
  /** AAAA-MM-DD */
  fecha: string;
  valor: number;
}

/** Los colores salen de los tokens del tema (--c-*), nunca de un hexadecimal suelto. */
export type ColorDeSerie = 'acento' | 'secundario' | 'bien' | 'rapido' | 'pasado';

/** Una serie para app-serie-temporal. */
export interface SerieTemporal {
  tipo: 'area' | 'linea' | 'histograma';
  nombre: string;
  datos: PuntoDeSerie[];
  color: ColorDeSerie;
  /** Línea discontinua (p. ej. "lo previsto") */
  discontinua?: boolean;
}
```

```typescript
// serie-temporal.ts, resumido
@Component({
  selector: 'app-serie-temporal',
  template: `<div #lienzo class="size-full" role="img" [attr.aria-label]="etiqueta()"></div>`,
  host: { class: 'block relative' },
})
export class SerieTemporalChart {
  readonly series = input.required<SerieTemporal[]>();
  /** Descripción para lectores de pantalla: el canvas por sí solo no dice nada */
  readonly etiqueta = input.required<string>();

  constructor() {
    afterNextRender(async () => {
      const lw = await import('lightweight-charts');   // su propio chunk, ~55 kB comprimidos
      if (this.destruido) return;
      this.grafico = lw.createChart(this.lienzo().nativeElement, {
        autoSize: true,
        localization: { locale: this.locale, priceFormatter: (v: number) => moneda.format(v) },
        handleScroll: false, // en el móvil, deslizar el dedo mueve la página, no el gráfico
        handleScale: false,
        crosshair: { mode: lw.CrosshairMode.Magnet },
        // …
      });
      this.aplicarColores();
      this.pintar(this.series());
      this.dejarDeVigilar = vigilarTema(() => {
        this.aplicarColores();
        this.pintar(this.series());
      });
    });
    // … effect() que repinta si cambian las series; onDestroy que quita el gráfico …
  }
}
```

Y en el histograma, la escala aparte:

```typescript
serie = grafico.addSeries(lw.HistogramSeries, { color, priceScaleId: 'dia' });
serie.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
```

- **`import()` dinámico + `@defer (on viewport)`** en el resumen: la librería no está en la carga inicial y solo se descarga cuando la tarjeta entra en pantalla, con un *placeholder* del mismo alto (sin saltos de *layout*). Lo mismo que se hace con Chart.js (61 y 57). `import()` saca la librería del *bundle* inicial; `@defer` decide **cuándo** se descarga.
- **`afterNextRender`**: el gráfico necesita un elemento con tamaño en el DOM. Y la comprobación de `destruido` tras el `await`: si la persona cambia de pantalla mientras se descarga la librería, no se crea un gráfico en un elemento que ya no existe.
- **`handleScroll` y `handleScale` desactivados.** En un móvil, el gráfico ocupa el ancho: si captura el deslizamiento, la página deja de hacer *scroll* justo ahí.
- **La atribución se queda.** La licencia de Lightweight Charts pide atribuir a TradingView; el logo enlazado que el gráfico pinta por defecto (`attributionLogo`) lo cumple. No se quita.
- **El área y la línea no se comparan entre sí.** El área es **todo** el gasto (para ver cuándo se gasta); la línea discontinua, el ritmo de **los presupuestos**. En la captura, el área va por encima de la línea y la tarjeta de al lado dice "Vas bien": no se contradicen, porque si vas bien lo dice la tarjeta (con lo gastado en presupuestos, la regla del §0), no el gráfico. El pie y la descripción del gráfico lo dicen ("el acumulado es todo el gasto; el ritmo, solo el de las categorías con presupuesto"). Si se quisiera comparar a la vista, la serie del área sería el acumulado de las categorías con presupuesto.
- **`role="img"` con una descripción calculada**: "Gasto acumulado del mes día a día: 335,97 € en total; en las categorías con presupuesto, 172,47 € frente a 200,00 € previstos hasta hoy (tope 400,00 €)". Un `<canvas>` no tiene texto que leer.

La serie del acumulado se completa en `ritmoDelMes()`: la API solo trae los días con gasto, así que se añade el día 1 a 0 y se alarga hasta hoy con el último valor. Sin eso, la línea empieza "en el aire" el día del primer gasto y se corta antes de hoy, y parece que no has gastado nada desde el martes.

> ⚠️ **La versión se fija con `~5.2.1`, no `^`.** Al instalarla, la última (5.3.0) llevaba días publicada. La regla del curso: una versión con semanas de antigüedad, y `~` para recibir solo parches. Una librería de gráficos que se rompe en una *minor* se nota en producción, no en los tests.

### 4.2 El `<canvas>` no entiende `var()`

Los dos tipos de gráfico pintan en `<canvas>`, y `ctx.fillStyle = 'var(--c-acento)'` no hace nada. Hay que darles un color de verdad. Y `getPropertyValue('--c-acento')` tampoco sirve: una variable CSS se guarda como texto, y devolvería `light-dark(#2f5be6, #3461f0)` sin resolver. El valor se resuelve cuando la variable se usa en una propiedad de color: la solución es una **sonda** invisible y leer su color calculado.

```typescript
// tokens.ts, dos de sus funciones
export function colorDeToken(variable: string, dentroDe: HTMLElement = document.body): string {
  const sonda = document.createElement('span');
  sonda.style.color = `var(${variable})`;
  sonda.style.display = 'none';
  dentroDe.appendChild(sonda);
  const color = getComputedStyle(sonda).color;   // "rgb(52, 97, 240)" para un hex; un token en oklch() vuelve como oklch(…)
  sonda.remove();
  return color;
}

export function vigilarTema(alCambiar: () => void): () => void {
  const observador = new MutationObserver(alCambiar);
  observador.observe(document.documentElement, { attributeFilter: ['data-tema'] });
  const sistema = matchMedia('(prefers-color-scheme: dark)');
  sistema.addEventListener('change', alCambiar);
  return () => {
    observador.disconnect();
    sistema.removeEventListener('change', alCambiar);
  };
}
```

Las otras dos de `tokens.ts`, en una línea cada una: `resolverColor<T>(valor: T): T` resuelve lo que llegue a un gráfico (un `'var(--…)'` con `colorDeToken`; un *array*, elemento a elemento; lo demás, como un hex, tal cual), y `transparente(rgb, alfa)` convierte el `rgb(…)` de la sonda en un `rgba(…)` (el degradado del área de Lightweight Charts, del 35 % al 2 %).

`vigilarTema` repinta en los dos casos en que cambian los colores: la persona elige otro tema (cambia `data-tema`) o, en "como el sistema", el sistema pasa de claro a oscuro al atardecer (cambia `prefers-color-scheme`). Devuelve la función que deja de vigilar, que el componente llama al destruirse.

### 4.3 Chart.js, con el tema

Las tartas y las barras siguen con Chart.js (61). Dos cambios en `shared/components/grafico/`:

- **`aplicarTema(Chart)`**: los `Chart.defaults` de color del texto, de las líneas de la cuadrícula, de la fuente y del borde de los sectores de la tarta salen de los tokens (antes, el gris por defecto de Chart.js, ilegible sobre fondo oscuro, y un borde blanco entre sectores que en oscuro parecía un corte).
- **`conColores()`**: los *datasets* pueden traer `'var(--c-acento)'` o `'var(--color-gasto)'` como color, y se resuelven con `resolverColor()` justo antes de pintar. Los colores de las categorías, que son hex elegidos por la persona, pasan tal cual.

Los gráficos de Chart.js fijados desde el asistente (97) heredan todo esto sin tocarlos.

### 4.4 ¿Cuándo cada una?

| Pregunta | Gráfico | Librería |
|---|---|---|
| ¿Cómo va el mes, día a día? | Área + línea + histograma, eje de fechas | Lightweight Charts |
| ¿En qué se va el dinero? | Tarta (*doughnut*) por categoría | Chart.js |
| ¿Cómo han ido los últimos 12 meses? | Barras agrupadas gastos/ingresos | Chart.js |
| ¿Qué días gastáis más? | Barras por día de la semana | Chart.js |

La regla: **eje de tiempo continuo y varias series que se leen juntas → Lightweight Charts; categorías → Chart.js.** Los 12 meses son tiempo, pero doce barras agrupadas por mes se leen como categorías, y Lightweight Charts no agrupa barras.

---

## 5. El *layout* responsive

### 5.1 Lateral en escritorio, barra inferior en el móvil

```html
<!-- shell.html, resumido -->
<a class="saltar" href="#contenido" (click)="saltarAlContenido($event)">Saltar al contenido</a> <!-- §6.4 -->
<mat-sidenav-container class="h-full !bg-fondo">
  <mat-sidenav mode="side" [opened]="!movil() && !!hogar()" class="lateral">
    <span class="marca mb-6 px-3">Gastos</span>
    <nav aria-label="Secciones"> … las nueve secciones … </nav>
  </mat-sidenav>

  <mat-sidenav-content class="flex flex-col">
    <mat-toolbar class="barra sticky top-0 z-10 gap-1"> … hogar, campana, Mi cuenta … </mat-toolbar>
    <main id="contenido" tabindex="-1" class="… outline-none …" [class.con-barra]="movil()"> <!-- §6.4 -->
      <router-outlet />
    </main>

    @if (movil() && hogar(); as h) {
      <nav class="inferior" aria-label="Secciones">
        @for (s of principales; track s.ruta) {
          <a class="pestana" [routerLink]="['/hogares', h.id, s.ruta]"
             routerLinkActive="activo" ariaCurrentWhenActive="page">
            <mat-icon aria-hidden="true">{{ s.icono }}</mat-icon>
            <span>{{ s.corto ?? s.texto }}</span>
          </a>
        }
        <button class="pestana" [matMenuTriggerFor]="mas" [class.activo]="enMas()">
          <mat-icon aria-hidden="true">more_horiz</mat-icon><span>Más</span>
        </button>
        <mat-menu #mas="matMenu" yPosition="above"> … el resto de secciones … </mat-menu>
      </nav>
    }
  </mat-sidenav-content>
</mat-sidenav-container>
```

```typescript
protected readonly movil = toSignal(
  inject(BreakpointObserver).observe('(max-width: 767.98px)').pipe(map((r) => r.matches)),
  { initialValue: false },
);
```

- **Una sola navegación activa a la vez.** En el móvil, la barra inferior solo existe dentro del `@if`, y el lateral se cierra con `[opened]` (Material oculta un *drawer* cerrado con `visibility: hidden`, así que tampoco se anuncia). Esconder con `display: none` (`hidden md:block`) también lo quitaría del *accessibility tree*. Lo que nunca vale es esconderlo solo a la vista (`opacity: 0`, fuera de pantalla): entonces sí se oirían dos menús "Secciones".
- **767,98 px, no 767.** Con zoom o pantallas de densidad fraccionaria, el ancho puede ser 767,5: entre `max-width: 767px` y `min-width: 768px` quedaría un hueco sin ninguna de las dos. Es el mismo truco que usa Bootstrap.
- **Cuatro secciones y "Más".** Las de diario (Resumen, Movimientos, Presupuestos, Tickets); con nueve, cada pestaña tendría 40 px y textos ilegibles. "Más" se marca activo si la sección actual es una de las suyas (`enMas`), para que la barra siempre diga dónde estás.
- **Objetivos táctiles de 48 px** de alto (WCAG 2.5.8 pide 24; las guías de Android y Apple, 44-48).
- **`env(safe-area-inset-bottom)`**: en un iPhone sin botón, la barra no queda debajo de la línea de inicio del sistema. Y `main.con-barra` deja ese mismo hueco abajo para que el último elemento no quede tapado.
- **La marca "Gastos"** va en la barra superior cuando no hay menú lateral (móvil, o las pantallas de la cuenta sin hogar elegido).

### 5.2 El móvil no es el escritorio estrecho

![El resumen en el móvil, tema oscuro: arriba "Te quedan 227,53 €" con "Vas bien" y las frases; ingresos, balance y la comparación con el mes anterior; los presupuestos; el gráfico del mes; las categorías y los meses; abajo, la barra con Resumen, Movimientos, Presupuestos, Tickets y Más](img/108-resumen-despues-movil.png)

En una columna, el orden lo es todo. En el resumen: la tarjeta de "te quedan" primero, después las cifras pequeñas, después los presupuestos (**los tres que peor van** y un botón "Ver los N": por eso `ritmoDelMes()` los devuelve ordenados), y los gráficos al final.

En Movimientos, los filtros secundarios (categoría y fechas) ocupaban tres filas antes de ver el primer movimiento. Ahora se pliegan tras un botón "Filtros (2)" que dice cuántos hay activos:

![Movimientos en el móvil: buscador, el botón "Filtros", "+ Nuevo" y la lista de movimientos ocupando la pantalla](img/108-movimientos-movil.png)

```css
/* filtros-movimientos.css */
.extras {
  display: contents; /* en escritorio sus campos se colocan como si no hubiera envoltorio */
}
@media (max-width: 767.98px) {
  .extras { display: none; }
  .extras.abiertos { display: grid; grid-template-columns: 1fr 1fr; gap: 0.5rem; width: 100%; }
}
```

`display: contents` hace que el envoltorio no exista para el *layout*: en escritorio, sus campos son hijos directos de la fila de filtros y se colocan con los demás. En el móvil, el mismo envoltorio se pliega. Un solo HTML, sin duplicar campos. El botón lleva `aria-expanded` y `aria-controls="filtros-extra"`.

Y la altura de la lista virtual (el *virtual scroll* del 55) descuenta la barra inferior en el móvil: `h-[calc(100dvh-20rem)] md:h-[calc(100dvh-15rem)]`. `dvh` y no `vh`: en el móvil, `100vh` incluye la barra de direcciones del navegador, que aparece y desaparece; `100dvh` es la altura visible de verdad.

---

## 6. Accesibilidad

### 6.1 El estado nunca va solo en el color

WCAG 1.4.1 (*Use of Color*): el color no puede ser el único medio de transmitir información. Un 8 % de los hombres tiene alguna forma de daltonismo, y "verde = bien, naranja = cuidado" es justo el par que más se confunde.

En cada sitio donde hay un estado, hay **texto**: la etiqueta "Vas bien" con un punto de color, la palabra junto a cada presupuesto, "Te has pasado en…" en vez de "Te quedan". El color se aplica con `data-estado`, y el texto se pone al lado:

```scss
[data-estado='bien']   { --color-estado: var(--c-bien); }
[data-estado='rapido'] { --color-estado: var(--c-rapido); }
[data-estado='pasado'] { --color-estado: var(--c-pasado); }
.estado-texto { color: var(--color-estado); font-size: 0.875rem; font-weight: 600; }
```

### 6.2 Contraste en los dos temas

Cada pareja texto/fondo se comprobó con la fórmula de WCAG: **4,5:1** para texto (1.4.3), **3:1** para bordes de controles (1.4.11). Los colores de estado son texto (las palabras "Vas bien") y cumplen 4,5:1 sobre las tres superficies, en los dos temas. Por eso el naranja del tema claro es casi marrón (`#9a5300`): un naranja vivo sobre blanco no llega a 3:1.

axe (que ya corre en cada E2E desde el 82) comprueba lo que hay pintado en cada pantalla. El ejercicio 1 añade un test que comprueba **todas las parejas del sistema** aunque ninguna pantalla las use todavía.

### 6.3 Foco y movimiento

```scss
:focus-visible {
  outline: 2px solid var(--c-acento-texto);
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  *, ::before, ::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}
```

- **`:focus-visible`, no `:focus`**: el anillo aparece al navegar con teclado y no al hacer clic con el ratón. Con el acento para texto, que cumple 3:1 con los fondos.
- **`prefers-reduced-motion`**: quien lo tiene activado en el sistema (por mareos o trastornos vestibulares) no ve animaciones. `0.01ms` y no `0`: algunos componentes esperan el evento `transitionend`, que con `0` no llega.

### 6.4 Saltar al contenido

Con teclado, cada página empezaría por atravesar las nueve secciones del menú lateral, el selector de hogar, la campana y Mi cuenta. Un enlace **"Saltar al contenido"** (WCAG 2.4.1, *Bypass Blocks*) es lo primero que alcanza el tabulador: invisible hasta que recibe el foco, y al pulsarlo **mueve el foco** al contenido principal, no solo hace *scroll*.

```html
<!-- shell.html, lo primero de la plantilla -->
<!--
  Lo primero que alcanza el tabulador. Sin él, quien navega con teclado atraviesa el menú lateral
  y la barra entera en cada página antes de llegar al contenido (WCAG 2.4.1, "Bypass Blocks").
-->
<a class="saltar" href="#contenido" (click)="saltarAlContenido($event)">Saltar al contenido</a>

<!-- … y el destino, el <main> del §5.1: -->
<main
  id="contenido"
  tabindex="-1"
  class="mx-auto w-full max-w-6xl flex-1 px-4 py-5 outline-none md:px-8"
  [class.con-barra]="movil()"
>
```

```typescript
// shell.ts
/**
 * Mover el foco, no solo hacer scroll. Con <base href="/">, un href="#contenido" se resuelve a
 * /#contenido: el navegador saldría de la ruta actual y recargaría la app. Por eso se evita la navegación y el
 * foco se mueve a mano.
 */
protected saltarAlContenido(evento: Event) {
  evento.preventDefault();
  document.getElementById('contenido')?.focus();
}
```

```css
/* shell.css. Fuera de la vista hasta que recibe el foco (no display:none, que lo sacaría del tabulador) */
.saltar {
  position: fixed;
  top: 0.5rem;
  left: 0.5rem;
  z-index: 100;
  padding: 0.75rem 1rem;
  border-radius: var(--radio-control);
  background: var(--c-acento);
  color: #ffffff;
  font-weight: 600;
  text-decoration: none;
  transform: translateY(-200%);
}
.saltar:focus {
  transform: none;
}
```

- **Un `href="#contenido"` a secas no basta** en una SPA con `<base href="/">`: el ancla se resuelve contra la base, no contra la ruta actual. De ahí el `(click)` que evita la navegación.
- **`tabindex="-1"` en `<main>`**: un `<main>` no recibe el foco por sí solo. Con `-1` se puede enfocar desde código pero no entra en el orden del tabulador (con `0`, cada Tab pasaría por él).
- **`outline-none` en `<main>`**: el foco llega a un contenedor enorme; un anillo alrededor de toda la página no ayuda. El siguiente Tab ya cae en el primer control, que sí lleva su anillo.
- **`transform` y no `display: none`** ni `visibility: hidden`: los dos sacan el enlace del orden del tabulador y del árbol de accesibilidad.
- **Sigue siendo un `<a href>`**: un lector de pantalla lo anuncia como enlace, que es lo que espera.

Su E2E:

```typescript
// frontend/e2e/teclado.spec.ts
import { expect, test } from '@playwright/test';

import { entrar } from './ayuda';

// Módulo 108: con teclado, lo primero es poder saltarse la navegación (WCAG 2.4.1)
test('el primer Tab ofrece saltar al contenido y el foco llega a la página', async ({ page }) => {
  await entrar(page);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

  await page.keyboard.press('Tab');
  const saltar = page.getByRole('link', { name: 'Saltar al contenido' });
  await expect(saltar).toBeFocused();
  await expect(saltar).toBeInViewport(); // visible al recibir el foco, no solo presente

  await page.keyboard.press('Enter');
  await expect(page.locator('main')).toBeFocused();
  await expect(page).not.toHaveURL(/#contenido/); // lo resolvió el enlace, no el router

  // el siguiente Tab ya cae dentro del contenido, no en el menú lateral
  await page.keyboard.press('Tab');
  await expect(page.locator('main :focus')).toHaveCount(1);
});
```

**Contraprueba.** Quita `(click)="saltarAlContenido($event)"`: el test falla en `expect(page.locator('main')).toBeFocused()` (*Received: inactive*): el navegador navega a `/#contenido`, la app se recarga y el foco no llega a `main`.

---

## 7. Las demás pantallas

**Presupuestos** usa la misma barra y los mismos estados que el resumen, con la raya de hoy solo en el mes actual, y el formulario de "Nuevo presupuesto" en su tarjeta:

![Presupuestos en escritorio, tema oscuro: la lista del mes con Supermercado, su estado y la barra con la raya de hoy, y la tarjeta "Nuevo presupuesto"](img/108-presupuestos-escritorio.png)

`GET presupuestos` devuelve `gastado` con el signo con que se guarda (negativo, módulo 70); el *dashboard* ya lo da en positivo. La página lo pasa a positivo con `Math.abs` en su `computed`, no en la barra, que siempre recibe positivos.

En el **tema claro**, los mismos tokens con la otra mitad de cada `light-dark()`:

![El resumen en escritorio con el tema claro: fondo gris muy claro, tarjetas blancas, el mismo orden y los estados en verde oscuro, marrón y rojo oscuro](img/108-resumen-claro-escritorio.png)

![Presupuestos en el móvil con el tema claro: Supermercado con "Vas bien" y su barra, la tarjeta "Nuevo presupuesto" y, abajo, la barra de navegación con Presupuestos marcado](img/108-presupuestos-claro-movil.png)

Tickets, importaciones, categorías, informes, el asistente, el *login* y las pantallas de la cuenta **no cambiaron de estructura**: usan componentes de Material y utilidades de Tailwind, y los dos leen de los tokens. Se revisaron en 390 px y 1366 px, en oscuro y en claro. Los únicos cambios comunes fueron los títulos (`font-semibold tracking-tight` en cada `h1`) y `appearance="outline"` en cada campo (§1.2).

---

## 8. Los tests

| Qué | Dónde | Tipo |
|---|---|---|
| `ritmoDelMes()`: tope, "al día", céntimos, estados con holgura, sin dinero, mes pasado y futuro, línea prevista, orden, sin presupuestos, **solo lo de presupuestos**, acumulado desde el día 1, la previsión de fin de mes | `ritmo-del-mes.spec.ts` (19) | Vitest |
| `estadoDe`, `diasDelMes`, `fraccionDelMes`, `hoyEn` en otra zona | `shared/utils/ritmo.spec.ts` | Vitest |
| `colorDeToken`, `resolverColor` con *arrays*, `transparente` | `shared/utils/tokens.spec.ts` | Vitest |
| La barra: `meter`, `aria-valuetext`, relleno limitado al 100 % | `barra-presupuesto.spec.ts` | Vitest |
| Tema: por defecto oscuro, elegir, recordar, **un valor inventado no llega al DOM** | `core/tema/tema.spec.ts` (4) | Vitest |
| Filtros: el contador de activos | `filtros-movimientos.spec.ts` | Vitest |
| Barra inferior, `aria-current`, "Más", filtros plegables | `e2e/movil.spec.ts` | Playwright (390 px) |
| El tema se elige en Apariencia y se recuerda al recargar | `e2e/movil.spec.ts` | Playwright |
| El resumen: frases, `meter`, nombre del gráfico; mes anterior en pasado | `e2e/resumen.spec.ts` | Playwright |
| Crear un presupuesto: barra, estado, "quedan" | `e2e/presupuestos.spec.ts` | Playwright |
| Saltar al contenido | `e2e/teclado.spec.ts` | Playwright |
| Ningún campo sin contorno (login y tres secciones) | `e2e/contraste.spec.ts` | Playwright |

Los ejercicios añaden los suyos: el contraste de todas las parejas en los dos temas (ejercicio 1, en `e2e/contraste.spec.ts`), el día en que se acaba el presupuesto (ejercicio 2, en `ritmo-del-mes.spec.ts`) y el foco al cambiar de página (ejercicio 3, `core/layout/shell/foco.spec.ts`).

El test que más importa es el de la fórmula, con un caso construido para que la fórmula obvia falle:

```typescript
it('el ritmo se mide solo con lo gastado en categorías con presupuesto', () => {
  // 516,90 de gasto total, pero solo 339,13 en Supermercado (la única con presupuesto, de 400)
  const r = ritmoDelMes(
    dashboard({
      gastos: '516.90',
      presupuestos: [presupuesto('Supermercado', '400.00', '339.13')],
    }),
    '2026-11-15',
  ) as RitmoConTope;
  expect(r.gastadoEnPresupuestos).toBe(339.13);
  expect(r.quedan).toBe(60.87); // y no "te has pasado en 116,90"
  expect(r.fueraDePresupuesto).toBe(177.77);
  expect(r.diferencia).toBe(139.13); // 339,13 − 200 previstos a mitad de mes
  expect(r.estado).toBe('rapido');
});
```

Y cada uno con su **contraprueba**: romper el código a propósito y ver fallar el test. Volver a la fórmula del gasto total hace fallar este; quitar la holgura hace fallar "bien con 314 €"; sumar en coma flotante hace fallar el de `1.10 + 2.20` (con `0.10 + 0.20` no falla: `Math.round` lo arregla por casualidad, por eso el test usa esos números); quitar la validación del tema deja pasar `'<img onerror>'` al DOM.

El E2E del contorno (§1.2) abre `e2e/contraste.spec.ts`, el archivo de lo que protege el sistema de diseño:

```typescript
// frontend/e2e/contraste.spec.ts
import { expect, test } from '@playwright/test';

import { entrar } from './ayuda';

/**
 * Los campos con contorno van en cada plantilla (appearance="outline"), no con MAT_FORM_FIELD_DEFAULT_OPTIONS en
 * app.config.ts, que metería @angular/forms en el bundle inicial. Esto vigila que no se olvide en ninguno.
 */
test('todos los campos de formulario llevan contorno', async ({ page }) => {
  await page.goto('/login');
  const sinContorno = page.locator('mat-form-field:not(.mat-form-field-appearance-outline)');
  await expect(page.locator('mat-form-field').first()).toBeVisible();
  await expect(sinContorno).toHaveCount(0);

  await entrar(page);
  for (const seccion of ['movimientos', 'presupuestos', 'categorias']) {
    await page.goto(page.url().replace(/(hogares\/\d+)\/.*/, `$1/${seccion}`));
    await expect(page.locator('mat-form-field').first()).toBeVisible();
    await expect(sinContorno).toHaveCount(0);
  }
});
```

- **`toBeVisible()` antes de contar**: sin él, `toHaveCount(0)` pasaría en una pantalla que aún no ha pintado ningún campo.
- **Por la clase que pone Material** (`mat-form-field-appearance-outline`), no por el atributo: es lo que de verdad se pinta.

> 💡 **jsdom no resuelve `var()` ni `light-dark()`.** `getComputedStyle` en los tests de Vitest devuelve el texto tal cual. `tokens.spec.ts` simula `getComputedStyle` para probar la lógica; que el navegador de verdad resuelve los tokens lo comprueban los E2E (el del contraste del ejercicio 1 lee los colores calculados en Chromium).

---

## 9. Revisión crítica

| Riesgo | Cómo está cubierto | Qué falta (y dónde) |
|---|---|---|
| Un token nuevo sin contraste suficiente | axe en cada E2E | Todas las parejas, en los dos temas (ejercicio 1) |
| "Te quedan" engañoso a principio de mes | "Al día", la diferencia con lo previsto y la previsión de fin de mes (desde el día 7) | Decirlo con fecha: el día en que se acaba el presupuesto (ejercicio 2) |
| Navegar con teclado es lento | Foco visible, menús de Material accesibles, saltar al contenido | Llevar el foco al contenido al cambiar de página (ejercicio 3) |
| Repartir el presupuesto por igual cada día | Es lo más simple y se entiende | Gastos fijos que caen el día 1 (alquiler): la línea prevista debería saltar ese día. Con los cargos fijos de meses anteriores, se podría |
| "Hoy" en la zona del hogar en el resumen | `hoyEn(zona)` | Tickets, el asistente y las estadísticas aún usan la del navegador en algún punto |
| La carga inicial | Gráficos diferidos; el *bundle* inicial, por debajo de su presupuesto (§1.2) | Queda poco margen (790 de 800 kB): la próxima librería en la configuración lo pasará |
| El tema guardado por navegador | Una comodidad, a propósito | Guardarlo en la cuenta, si se pide (un campo en el perfil y el `Tema` leyendo de ahí) |
| Capturas que se quedan viejas | — | Tests de regresión visual (`toHaveScreenshot`): se descartaron porque las fuentes y el *antialiasing* cambian entre máquinas y el CI |

Dos decisiones para defender:

- **¿Por qué el cálculo en el navegador y no un *endpoint* nuevo?** Porque el *endpoint* ya daba todos los datos, el cálculo es barato y depende de "hoy" en la zona del hogar, que el navegador conoce. Una función pura en TypeScript se prueba igual de bien que en Python. Si mañana una app móvil necesitara las mismas frases, entonces sí: se movería al *backend* (un caso de uso con sus tests) para no tener la fórmula dos veces.
- **¿Por qué oscuro por defecto?** Porque es la propuesta elegida (la estética de las webs de bolsa, que es lo que se busca con los gráficos) y porque los gráficos de series se leen mejor sobre fondo oscuro. Pero no impuesto: claro y "como el sistema" a dos clics, y recordado.

---

## 10. Lo que se comprobó

Todo con el código de los *commits* `Módulo 108 (fase 1)` a `(fase 3)`, `Módulo 108 (ejercicios)` y el del presupuesto del *bundle*, entre el 14 y el 15 de noviembre de 2026; las soluciones de los ejercicios 2 y 3, el 27 de noviembre:

- `npx ng test`: todos los tests unitarios en verde, también los de las soluciones de los ejercicios 2 y 3.
- Playwright (con axe en cada pantalla): todos los E2E en verde, con el del contorno, el de saltar al contenido y el del contraste (ejercicio 1). Las soluciones de los ejercicios 2 y 3 no tienen E2E propio.
- `npx ng lint` (con las fronteras del 80): sin errores. `npx ng build` de producción: sin avisos; *bundle* inicial de 790,49 kB (209 kB comprimidos), y Lightweight Charts en su propio *chunk* diferido (196 kB, unos 55 kB comprimidos).
- Capturas antes/después de este documento: el resumen, Movimientos y Presupuestos en 390 px y 1366 px, en oscuro y en claro, con Chromium. Las de "antes" salen de un `git worktree` en el *commit* anterior a la fase 1, servido aparte.
- El laboratorio del §0, con `node`.
- El *backend* no cambió: ni migraciones ni *endpoints*.

---

## ✅ Resultado del módulo

Gastos tiene un **sistema de diseño**: unos veinte tokens con su valor claro y oscuro, que leen Material, Tailwind y los dos tipos de gráfico. La persona elige **oscuro, claro o el del sistema**, y se recuerda. El resumen contesta lo primero: **cuánto te queda, cuánto puedes gastar al día y si vas bien**, con una función pura en céntimos que mide el ritmo solo con lo presupuestado. "Cómo va el mes" usa **Lightweight Charts**; las categorías y los meses, **Chart.js**, los dos diferidos y con el tema. En el móvil, la navegación baja al pulgar y los filtros se pliegan. Y la accesibilidad está comprobada: **estado siempre con texto**, contraste AA en los dos temas, `meter` en las barras, foco visible y un enlace para saltar al contenido.

## ❌ Errores típicos

| Error | Síntoma | Solución |
|---|---|---|
| Comparar el gasto total con la suma de los presupuestos | "Te has pasado" por una compra en una categoría sin presupuesto | Medir solo lo gastado en categorías con presupuesto; lo demás, aparte |
| Sumar euros en coma flotante | "Te quedan -0,00 €", o "Te has pasado" con todo justo | Céntimos enteros; a euros solo para pintar |
| Nombres de color por su color (`--rojo`) | El "rojo" del tema oscuro es salmón y el nombre miente | Nombres por su uso (`--c-pasado`) |
| Un solo azul para botones y enlaces | Enlaces ilegibles en oscuro, o botones con poco contraste | Un token para relleno y otro para texto |
| Pasar `var(--c-…)` a un gráfico de `<canvas>` | Series negras o invisibles | Resolver el token a `rgb()` con una sonda, y repintar al cambiar de tema |
| No repintar los gráficos al cambiar de tema | Gráfico con el tema anterior hasta recargar | `vigilarTema`: `data-tema` y `prefers-color-scheme` |
| Estado solo con color | Quien no distingue verde y naranja no sabe cómo va | El estado en palabras, siempre al lado |
| Esconder la navegación solo a la vista (`opacity: 0`, fuera de pantalla) | El lector de pantalla oye dos menús iguales | Una sola activa: `@if`, `[opened]` o `display: none` |
| `max-width: 767px` y `min-width: 768px` | Un hueco a 767,5 px sin ninguna navegación | `767.98px` |
| `100vh` en el móvil | La lista queda cortada bajo la barra del navegador | `100dvh` |
| Fuente desde un CDN | Petición a un tercero con la IP de cada visitante; la PWA sin red, sin fuente | `@fontsource`, autoalojada |
| `^` en una librería de gráficos recién publicada | Una *minor* que rompe en producción | Una versión con semanas, y `~` |
| Quitar el logo de TradingView | Incumplir la licencia | Dejar `attributionLogo` |
| Confiar en lo guardado en `localStorage` | Un valor manipulado llega al DOM | Validar contra la lista de valores conocidos |
| `MAT_FORM_FIELD_DEFAULT_OPTIONS` en `app.config.ts` | `@angular/forms` en el *bundle* inicial; aviso de presupuesto | `appearance="outline"` en cada campo, y un test que lo vigile |
| Subir el presupuesto del *bundle* cuando avisa | El aviso deja de avisar | `--stats-json` y ver qué entró |

## 🏋️ Ejercicios

La solución del ejercicio 1 está en el *commit* `Módulo 108 (ejercicios)`. Las de los ejercicios 2 y 3 no están en el repo: son las de aquí, probadas con Vitest.

### 1. El contraste, en un test

**Enunciado.** axe comprueba lo que hay en pantalla, pero un token que ninguna pantalla usa todavía (o que solo aparece con datos concretos, como "Te has pasado") no lo mide nadie. Escribe un test que compruebe **todas las parejas** del sistema de diseño en los dos temas: texto, secundario, acento para texto y los tres estados sobre fondo, superficie y elevada (4,5:1); el contorno de los controles (3:1); y el blanco de los botones sobre el acento (4,5:1). Que, si falla, diga qué parejas y con cuánto.

**Pista.** No leas `styles.scss`: con `light-dark()`, el valor que importa es el que el navegador **pinta**. Usa la misma idea que `colorDeToken()`, dentro de `page.evaluate`.

**Solución.** Un E2E que no necesita sesión (los tokens están en `:root`, también en el *login*), en el archivo del test del contorno (§8), delante de él:

```typescript
// frontend/e2e/contraste.spec.ts: lo que añade el ejercicio, tras los imports
/**
 * Módulo 108, ejercicio 1: el contraste de los tokens, comprobado en el navegador y en los dos temas.
 * axe (en cada E2E) mira lo que hay pintado en esa pantalla; esto mira las parejas del sistema de diseño aunque
 * ninguna pantalla las use todavía. El navegador resuelve light-dark(): se lee el color que pinta de verdad.
 */

/** [texto, fondo, mínimo]: 4,5:1 para texto (WCAG 1.4.3), 3:1 para bordes de controles (WCAG 1.4.11) */
const PAREJAS: [string, string, number][] = [
  ...['--c-fondo', '--c-superficie', '--c-elevada'].flatMap((fondo): [string, string, number][] => [
    ['--c-texto', fondo, 4.5],
    ['--c-secundario', fondo, 4.5],
    ['--c-acento-texto', fondo, 4.5],
    ['--c-bien', fondo, 4.5],
    ['--c-rapido', fondo, 4.5],
    ['--c-pasado', fondo, 4.5],
    ['--c-contorno', fondo, 3],
  ]),
  ['--c-texto', '--c-acento-suave', 4.5], // el elemento activo del menú
  ['--c-acento-texto', '--c-acento-suave', 4.5],
  ['#ffffff', '--c-acento', 4.5], // el texto de los botones principales, sobre su relleno
];

for (const tema of ['oscuro', 'claro']) {
  test(`los tokens cumplen WCAG AA en el tema ${tema}`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem('gastos.tema', t), tema);
    await page.goto('/login');

    const ratios = await page.evaluate((parejas) => {
      const rgb = (variable: string) => {
        const sonda = document.createElement('span');
        sonda.style.color = variable.startsWith('--') ? `var(${variable})` : variable;
        document.body.appendChild(sonda);
        const [r, g, b] = getComputedStyle(sonda)
          .color.match(/\d+(\.\d+)?/g)!
          .map(Number);
        sonda.remove();
        return [r, g, b];
      };
      // Luminancia relativa (WCAG 2.2, definición 1.4.3)
      const lum = ([r, g, b]: number[]) => {
        const [R, G, B] = [r, g, b].map((c) => {
          const s = c / 255;
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * R + 0.7152 * G + 0.0722 * B;
      };
      return parejas.map(([texto, fondo, minimo]) => {
        const [a, b] = [lum(rgb(texto)), lum(rgb(fondo))].sort((x, y) => y - x);
        return { pareja: `${texto} sobre ${fondo}`, ratio: (a + 0.05) / (b + 0.05), minimo };
      });
    }, PAREJAS);

    // Todas a la vez: si falla, el mensaje dice cuáles y con cuánto
    const malas = ratios
      .filter((r) => r.ratio < r.minimo)
      .map((r) => `${r.pareja}: ${r.ratio.toFixed(2)}:1 (mínimo ${r.minimo}:1)`);
    expect(malas).toEqual([]);
  });
}
```

- **`page.evaluate` recibe datos, no cierres.** La función se serializa y corre en el navegador: no ve las variables del test, por eso `PAREJAS` entra como argumento y `rgb` y `lum` se definen dentro.
- **`addInitScript`** pone el tema en `localStorage` antes de que arranque Angular, como lo encontraría el servicio `Tema` al cargar.
- **`expect(malas).toEqual([])`** en vez de un `expect` por pareja: el primer fallo no esconde los demás, y el mensaje es la lista.

**Contraprueba.** Cambia el secundario oscuro a `#6b7794` (el valor del contorno) y el test falla con:

```
+   "--c-secundario sobre --c-fondo: 4.11:1 (mínimo 4.5:1)",
+   "--c-secundario sobre --c-superficie: 3.79:1 (mínimo 4.5:1)",
+   "--c-secundario sobre --c-elevada: 3.50:1 (mínimo 4.5:1)",
```

Fíjate en que sobre el fondo casi pasa y sobre la superficie elevada falla de lejos: por eso se comprueban las tres superficies, no solo el fondo de la página.

### 2. ¿Qué día se acaba el presupuesto?

**Enunciado.** "A este ritmo acabarás el mes en 678,26 € de los 400 presupuestados" es exacto, pero obliga a hacer la cuenta para saber cuándo te quedas sin. Añade a `ritmoDelMes()` **el día del mes** en que, a este ritmo, lo gastado en presupuestos llega al tope, y que el resumen lo diga en una frase. Solo cuando hay previsión (`alFinal`, §3.2), solo si el tope se alcanza **antes** de fin de mes y no si ya te has pasado (eso ya lo dice el estado). Con sus tests y su contraprueba.

**Pista.** Al ritmo de hoy se gastan `gastado / dia` al día, así que el tope se alcanza el día `tope × dia / gastado`. Compara en céntimos enteros, sin dividir, para decidir si llega antes de fin de mes.

**Solución.**

```typescript
// ritmo-del-mes.ts, dentro de ritmoDelMes(), tras alFinal
  // Ejercicio 2: el día en que, a este ritmo, lo gastado en presupuestos llega al tope (null si no llega este mes)
  const seAcabaEl =
    alFinal !== null && enPresupuestosC <= topeC && enPresupuestosC * diasDelMes > topeC * dia
      ? Math.ceil((topeC * dia) / enPresupuestosC)
      : null;
// … y seAcabaEl en el objeto que devuelve, tras alFinal
```

```typescript
// ritmo-del-mes.models.ts, en RitmoConTope
  /**
   * Ejercicio 2: el día del mes en que, a este ritmo, lo gastado en presupuestos llega al tope. null si no llega
   * antes de fin de mes, si ya se ha pasado (lo dice el estado) o cuando no hay previsión (alFinal null).
   */
  seAcabaEl: number | null;
```

```html
<!-- ritmo-del-mes.html, tras la previsión -->
@if (r.seAcabaEl !== null) {
  <!-- Ejercicio 2: el aviso con fecha, que se entiende mejor que una cifra -->
  <p class="frase">A este ritmo, el presupuesto se acaba el día {{ r.seAcabaEl }}.</p>
}
```

```typescript
// ritmo-del-mes.spec.ts (extracto: dentro del describe('ritmoDelMes'))
describe('ejercicio 2: ¿qué día se acaba el presupuesto?', () => {
  const conGasto = (gastado: string, hoy: string) =>
    ritmoDelMes(
      dashboard({ gastos: gastado, presupuestos: [presupuesto('Súper', '400.00', gastado)] }),
      hoy,
    ) as RitmoConTope;

  it('el día en que, a este ritmo, se llega al tope', () => {
    // 339,13 en 15 días: 22,61 al día; los 400 se alcanzan el día 17,69 → el 18
    expect(conGasto('339.13', '2026-11-15').seAcabaEl).toBe(18);
  });

  it('si se llega justo a fin de mes, o después, no se acaba: null', () => {
    expect(conGasto('200.00', '2026-11-15').seAcabaEl).toBeNull(); // 400 el día 30: justo
    expect(conGasto('100.00', '2026-11-15').seAcabaEl).toBeNull(); // 200 a fin de mes
  });

  it('si ya se ha pasado, tampoco: lo dice el estado', () => {
    expect(conGasto('420.00', '2026-11-15').seAcabaEl).toBeNull();
  });

  it(`sin previsión (antes del día ${DIAS_PARA_PREVER}), sin día`, () => {
    expect(conGasto('300.00', '2026-11-06').seAcabaEl).toBeNull();
  });
});
```

- **La condición, sin dividir**: "llega antes de fin de mes" es `gastado × días del mes > tope × día`, todo enteros. Con la división, `400 × 15 / 200` da 30 exacto aquí, pero con otros importes la coma flotante podría dejar 29,999… y avisar de un día que no toca.
- **`Math.ceil`**: si el tope se alcanza el día 17,69, el día 17 aún queda algo; se acaba el 18.
- **Se apoya en `alFinal`**: las mismas reglas (mes en curso, desde el día 7) sin repetirlas. Si cambia `DIAS_PARA_PREVER`, cambian las dos.

**Contraprueba.** Cambia `>` por `>=` en la comparación: falla "si se llega justo a fin de mes…" (diría que se acaba el día 30 a quien llega justo).

### 3. El foco, al contenido al cambiar de página

**Enunciado.** "Saltar al contenido" (§6.4) resuelve la primera página. Pero al pulsar "Movimientos" en el menú, el foco se queda en ese enlace: quien usa lector de pantalla no oye que ha cambiado la página, y quien navega con teclado vuelve a empezar desde el menú. Haz que, **al cambiar de página**, el foco vaya al contenido (`#contenido`, el mismo destino). Dos condiciones: ni en la primera navegación (al cargar, el primer Tab tiene que seguir llegando a "Saltar al contenido") ni cuando solo cambia la *query* (los filtros de Movimientos la cambian mientras se escribe en el buscador). Con un test de Vitest.

**Pista.** Escúchalo en `router.events` (`NavigationEnd`) y compara la ruta sin la *query*. Para poder probarlo sin montar el armazón entero, sácalo a una función que reciba el `Router` y un `DestroyRef`.

**Solución.**

```typescript
// frontend/src/app/core/layout/shell/foco.ts
import { DestroyRef } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';

/** La ruta sin query ni fragmento: /hogares/3/movimientos?q=pan → /hogares/3/movimientos */
const ruta = (url: string) => url.split(/[?#]/)[0];

/**
 * Ejercicio 3 del módulo 108: al cambiar de página, el foco va al contenido (#contenido), como con "Saltar al
 * contenido". Si no, se queda en el enlace del menú que se pulsó, y un lector de pantalla no anuncia nada nuevo.
 * Solo si cambia la ruta: los filtros de Movimientos cambian la query mientras se escribe, y robar el foco del
 * buscador en cada letra lo dejaría inservible. Tampoco en la primera navegación: al cargar, el primer Tab tiene
 * que seguir llegando a "Saltar al contenido". Ni en una navegación con replaceUrl: es una redirección (con un solo
 * hogar, Mis hogares lleva directo a él), no una página que el usuario haya pedido.
 */
export function enfocarContenidoAlNavegar(router: Router, destroyRef: DestroyRef): void {
  let anterior: string | null = null;
  router.events
    .pipe(
      filter((e) => e instanceof NavigationEnd),
      takeUntilDestroyed(destroyRef),
    )
    .subscribe((e) => {
      const actual = ruta(e.urlAfterRedirects);
      const redireccion = router.currentNavigation()?.extras.replaceUrl; // aún es la de este NavigationEnd
      if (anterior !== null && actual !== anterior && !redireccion)
        document.getElementById('contenido')?.focus();
      anterior = actual;
    });
}
```

```diff
diff --git a/frontend/src/app/core/layout/shell/shell.ts b/frontend/src/app/core/layout/shell/shell.ts
--- a/frontend/src/app/core/layout/shell/shell.ts
+++ b/frontend/src/app/core/layout/shell/shell.ts
@@ -16,2 +16,3 @@ import { HogarStore } from '../../hogar/hogar-store';
 import { ModoTema, Tema } from '../../tema/tema';
+import { enfocarContenidoAlNavegar } from './foco';
 
@@ -82,3 +83,5 @@ export default class Shell {
   constructor() {
-    inject(Sincronizacion).iniciar(inject(DestroyRef)); // el WebSocket vive mientras el armazón (la sesión) existe
+    const destroyRef = inject(DestroyRef);
+    inject(Sincronizacion).iniciar(destroyRef); // el WebSocket vive mientras el armazón (la sesión) existe
+    enfocarContenidoAlNavegar(this.router, destroyRef); // ejercicio 3
   }
```

```typescript
// frontend/src/app/core/layout/shell/foco.spec.ts
import { Component, DestroyRef, inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, RouterOutlet } from '@angular/router';

import { enfocarContenidoAlNavegar } from './foco';

@Component({ template: '<a href="/b">enlace</a><input aria-label="Buscar" />' })
class Pagina {}

@Component({
  imports: [RouterOutlet],
  template: '<main id="contenido" tabindex="-1"><router-outlet /></main>',
})
class Armazon {
  constructor() {
    enfocarContenidoAlNavegar(inject(Router), inject(DestroyRef));
  }
}

describe('enfocarContenidoAlNavegar (ejercicio 3)', () => {
  async function montar() {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'a', component: Pagina },
          { path: 'b', component: Pagina },
        ]),
      ],
    });
    const fixture = TestBed.createComponent(Armazon);
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/a');
    fixture.detectChanges();
    return { router, main: fixture.nativeElement.querySelector('main') as HTMLElement };
  }

  it('la primera navegación no mueve el foco', async () => {
    const { main } = await montar();
    expect(document.activeElement).not.toBe(main);
  });

  it('al cambiar de página, el foco va al contenido', async () => {
    const { router, main } = await montar();
    await router.navigateByUrl('/b');
    expect(document.activeElement).toBe(main);
  });

  it('una redirección (replaceUrl) no mueve el foco', async () => {
    const { router, main } = await montar();
    await router.navigateByUrl('/b', { replaceUrl: true });
    expect(document.activeElement).not.toBe(main);
  });

  it('si solo cambia la query (un filtro), el foco se queda donde está', async () => {
    const { router, main } = await montar();
    const buscador = main.querySelector('input')!;
    buscador.focus();
    await router.navigateByUrl('/a?q=pan');
    expect(document.activeElement).toBe(buscador);
  });
});
```

- **Una función, no un método del armazón**: el `Shell` inyecta el WebSocket, los *stores* y el `BreakpointObserver`. El test monta un armazón mínimo con el mismo `<main id="contenido">` y prueba solo esto.
- **`takeUntilDestroyed(destroyRef)`**: la suscripción vive lo que el armazón, como el WebSocket. Fuera de un contexto de inyección, `takeUntilDestroyed()` necesita que se le pase el `DestroyRef`.
- **`urlAfterRedirects`**, no `url`: `/hogares/3` redirige a `/hogares/3/dashboard`, y lo que importa es la página a la que se llega.
- **`replaceUrl`, una redirección**: con un solo hogar, Mis hogares lleva directo a él con `router.navigate(…, { replaceUrl: true })` justo después del login. Esa ya no es la primera navegación del armazón, pero tampoco una página que el usuario haya pedido: si moviera el foco a `<main>`, el primer Tab tras entrar ya no caería en "Saltar al contenido". `router.currentNavigation()` sigue siendo la de ese `NavigationEnd` mientras se emite, y sus `extras` dicen cómo se pidió.
- **El mismo destino que el salto**: `tabindex="-1"` y `outline-none` ya están en `<main>` (§6.4).

**Contraprueba.** Quita la comparación sin *query* (`const ruta = (url: string) => url`): falla "si solo cambia la query…" (cada letra del buscador le robaría el foco). Quita `anterior !== null`: falla "la primera navegación no mueve el foco". Quita `!redireccion`: falla "una redirección (replaceUrl) no mueve el foco".

## 🎤 Preguntas de entrevista

<details>
<summary>1. "What's a design token, and why bother?"</summary>

**In English:** A named design decision — a color, a radius, a font — with a semantic name like `surface` or `status-danger` instead of `gray-900` or `red`. Components use tokens, never raw values. That gives one place to change the look, themes for free (each token has a value per theme) and consistency between the component library, the utility CSS and custom code such as charts. Naming by purpose matters: the "danger" color in dark mode isn't the same red as in light mode, and the name has to stay true in both.
</details>

<details>
<summary>2. "How would you make a dashboard accessible?"</summary>

**In English:** Lead with the answer in text, not just in a chart. Never encode status with color alone — pair it with words. Check contrast for every text/background pair in every theme, including status colors and control borders. Give progress bars the right ARIA role (`meter` for "how much of a maximum") and a human `aria-valuetext`. Give canvas charts a text description. Visible focus, a skip link, respect reduced motion, and automated checks (axe) in end-to-end tests, plus a test for the design tokens themselves.
</details>

<details>
<summary>3. "Why did you compute the summary on the client?"</summary>

**In English:** The API already returned every number it needed; the logic is cheap and depends on "today" in the household's timezone. I wrote it as a pure function — no framework, no clock, the date is a parameter — working in integer cents, so it's fully unit-tested. If a second client needed the same output, I'd move it to a backend use case so the formula lives in one place.
</details>

<details>
<summary>4. "How do you handle a responsive navigation?"</summary>

**In English:** Different patterns, not the same one squeezed: a side nav on desktop, a bottom tab bar on mobile with the four daily sections and a "More" menu. Only one is exposed to assistive technology at a time, so screen readers don't hear two identical menus. Breakpoints use fractional values to avoid gaps, touch targets are at least 44–48 px, and the bar respects the device's safe area.
</details>

<details>
<summary>5. "Why two chart libraries?"</summary>

**In English:** Each does one thing well. Lightweight Charts is built for time series — a real time axis, crosshair, multiple price scales, great canvas performance — but has no pie charts. Chart.js covers categories. Both are lazy-loaded, so they don't touch the initial bundle, and both read the same design tokens, resolved to real colors because canvas can't read CSS variables.
</details>
