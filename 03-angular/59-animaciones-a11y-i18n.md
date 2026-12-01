# 59 · Animaciones (*animations*), accesibilidad (*a11y*) e internacionalización (*i18n*)

> **Objetivo:** tres temas que distinguen una aplicación cuidada: ***animations*** con la API actual (`animate.enter`/`animate.leave` y CSS; el paquete `@angular/animations` está *deprecated*), ***accessibility*** (semántica, teclado, *focus*, ARIA, `@angular/aria` y el CDK) e ***internationalization*** con la i18n oficial de Angular (`i18n`, `$localize`, ICU (*International Components for Unicode*), un *build* por idioma) y cuándo usar una librería *runtime*.
>
> **Documentación oficial:** [Animations (animate.enter/leave)](https://angular.dev/guide/animations) · [Accessibility](https://angular.dev/best-practices/a11y) · [Angular Aria](https://angular.dev/guide/aria/overview) · [CDK a11y](https://material.angular.dev/cdk/a11y/overview) · [Internationalization](https://angular.dev/guide/i18n) · [WAI-ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de *animations*, *accessibility* ni *internationalization*: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Tres personas usan Gastos y cada una choca con algo distinto:

1. **Tú.** Cierras el panel de filtros y **desaparece de golpe**. Has puesto una transición CSS para que se deslice, pero no se ve: el `@if` quita el elemento del DOM antes de que la transición empiece.
2. **Marta, que usa el teclado y un lector de pantalla.** El botón de borrar es un `<div (click)>` con un icono: con Tab **no llega**, y el lector no sabe que es un botón ni qué borra. Cuando filtra la lista, nada le dice que los resultados han cambiado.
3. **Tom, tu compañero de piso inglés.** Todo está en castellano, y donde escribiste `total + ' movimientos'` alguien acaba leyendo "1 movimientos".

Son tres temas distintos con la misma idea de fondo: **la app funciona, pero no para todo el mundo ni de forma agradable**. Las piezas: **`animate.enter` / `animate.leave`** para el 1; HTML semántico, ARIA, gestión del foco y `LiveAnnouncer` para el 2 (***accessibility***, abreviado ***a11y***); y la **i18n** de Angular (`i18n`, `$localize`, mensajes ICU) para el 3.

### La idea en tres imágenes

**1. *Animations*: hay que avisar a Angular de que espere.**

![animate.leave: Angular espera a que termine la transición antes de quitar el elemento](img/59-animate-leave.svg)

- Para **entrar**, `animate.enter="clase"` pone la clase al insertar el elemento (con `@starting-style` o `@keyframes`, el CSS anima desde fuera).
- Para **salir**, `animate.leave="clase"` pone la clase y **retrasa la eliminación** hasta el `transitionend`/`animationend`. Sin eso, no hay nada que animar: el elemento ya no existe.
- La animación la hace el CSS. El paquete `@angular/animations` (`trigger`, `state`…) está *deprecated*: lo verás en código existente, no lo uses en el nuevo.

**2. *Accessibility*: el lector de pantalla no ve píxeles, lee una ficha.**

![El accessibility tree de un div con click frente a un button con aria-label](img/59-a11y.svg)

- El navegador convierte el DOM en un ***accessibility tree***: para cada elemento, su ***role*** (qué es), su ***name*** (cómo se llama) y su *state*. El lector de pantalla y el teclado trabajan sobre ese árbol, no sobre lo que se ve.
- **`<button>` trae todo de serie**: *role*, foco con Tab, Enter y Espacio. Un `<div>` no trae nada, y reconstruirlo con ARIA es más trabajo y peor.
- **ARIA** (`aria-label`, `aria-live`, `role`…) es para lo que el HTML no sabe decir: el nombre de un botón que solo tiene icono, una región que cambia, unas pestañas.
- En una SPA, **el foco** es tu responsabilidad: al cambiar de página, al abrir un diálogo o al enviar un formulario con errores, alguien tiene que decidir dónde queda.

**3. i18n: Angular traduce en el *build*.**

![El flujo de la i18n de Angular: extract-i18n, traducción y un build por idioma](img/59-i18n.svg)

- Marcas los textos con `i18n` (en el *template*) o `$localize` (en TypeScript), y `ng extract-i18n` los saca a un archivo.
- Con `"localize": true`, `ng build` genera **una app por idioma** (`/es/`, `/en/`) con los textos ya dentro: rapidísimo, pero cambiar de idioma es cargar otra URL.
- Los plurales y las variantes van en **mensajes ICU** (`{n, plural, =1 {…} other {…}}`): cada idioma tiene sus reglas y el traductor ve la frase entera, no trozos.

Es como un libro: la i18n de Angular imprime **una edición por idioma**; una librería como Transloco es un libro con **subtítulos que cambias al vuelo** (un solo *bundle*, cambia en caliente, algo más de coste). El §10 los compara.

### Pruébalo: un plural en dos idiomas

> 📁 **Dónde:** en una copia de la app de laboratorio, para que `angular-lab` siga con un solo idioma: `cp -r ~/cursos/labs/angular-lab ~/cursos/labs/59-i18n && cd ~/cursos/labs/59-i18n`. El proyecto se sigue llamando `angular-lab` (de ahí `dist/angular-lab/`), y el `app.ts` de abajo sustituye a `src/app/app.ts` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

En la copia: `ng add @angular/localize`. Después, en `angular.json`, dentro del proyecto, añade `"i18n": { "sourceLocale": "es", "locales": { "en": { "translation": "src/locale/messages.en.json" } } }` y, en `build.options`, `"localize": true`.

```ts
// app.ts: textos marcados para traducir
import { Component, signal } from '@angular/core';

@Component({
  selector: 'app-root',
  template: `
    <h1 i18n="@@movimientos.titulo">Movimientos</h1>
    <p i18n="@@movimientos.total">{
      total(), plural, =0 {Sin movimientos} =1 {1 movimiento} other {{{ total() }} movimientos}
    }</p>
  `,
})
export class App {
  total = signal(1);
}
```

```bash
npx ng extract-i18n --output-path src/locale --format json
cat src/locale/messages.json
```

```json
{
  "locale": "es",
  "translations": {
    "movimientos.titulo": "Movimientos",
    "movimientos.total": "{VAR_PLURAL, plural, =0 {Sin movimientos} =1 {1 movimiento} other {{INTERPOLATION} movimientos}}"
  }
}
```

Copia ese archivo a `src/locale/messages.en.json`, cambia `"locale"` a `"en"` y traduce los valores (`"Transactions"`, `"{VAR_PLURAL, plural, =0 {No transactions} =1 {1 transaction} other {{INTERPOLATION} transactions}}"`). Luego:

```bash
npx ng build
ls dist/*/browser
grep -o '<html lang="[^"]*"' dist/*/browser/*/index.html
```

```text
en  es
dist/angular-lab/browser/en/index.html:<html lang="en"
dist/angular-lab/browser/es/index.html:<html lang="es"
```

Ahora borra la traducción de `movimientos.total` del archivo inglés y vuelve a compilar:

```text
▲ [WARNING] No translation found for "movimientos.total" ("{VAR_PLURAL, plural, =0 {Sin movimientos} =1 {1 movimiento} other {{INTERPOLATION} movimientos}}").
```

Lo que tienes que ver:

- **Un *build*, dos apps**: `es/` y `en/`, cada una con su `lang` y su `<base href>`. El JS de `en/` lleva "Transactions" escrito dentro; no hay diccionario que cargar.
- **El ICU viaja entero**: el traductor recibe la frase con sus casos, y cada idioma puede tener sus propios casos de plural.
- **Una traducción que falta es solo un *warning***, y la página inglesa sale con ese texto en castellano. En CI, `"i18nMissingTranslation": "error"` (§11).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `animate.leave` | Angular espera a la animación antes de quitar el elemento | Desaparece de golpe |
| `prefers-reduced-motion` | Respetar a quien pide menos movimiento (mareos, epilepsia) | Animaciones que a algunos usuarios les sientan mal |
| HTML semántico (`<button>`, `<label>`, `<main>`, `<h1>`) | *Role*, *name* y teclado gratis | Botones a los que no se llega con Tab; campos sin nombre |
| `aria-label`, `aria-describedby`, `aria-invalid` | Nombre y errores que el HTML no expresa | "Botón" a secas; errores que el lector no lee |
| Mover el foco al navegar | El lector se entera de que la página ha cambiado | El foco se queda en el enlace pulsado de una página que ya no existe |
| `LiveAnnouncer` / `aria-live` | Anunciar cambios que no se ven con el foco | "35 resultados" solo existe para quien lo ve |
| `@angular/aria` | Pestañas, menús, *combobox*… accesibles ya hechos | Reinventar las flechas, el *roving tabindex* (un solo Tab entra en el grupo; dentro se mueve uno con las flechas) y los *roles* |
| `i18n` / `$localize` + ICU | Textos traducibles, con plurales correctos | Textos concatenados: "1 movimientos", imposibles de traducir |
| `sourceLocale` y `LOCALE_ID` | Fechas, números y monedas de cada idioma | El *build* inglés con fechas "23 de octubre" |

### Dónde lo verás en Gastos

Gastos solo está en castellano, pero las piezas de *a11y* y de *locale* están por todas partes:

- **La tabla de movimientos** (`movimientos.ts`, módulo 80): la fila no es un botón con botones dentro (axe lo marca como `nested-interactive`); el concepto es un `<button>` que se estira sobre la fila y el menú de acciones es un botón hermano.
- **El progreso de una importación** (`importacion.ts`, módulo 81): una barra con `aria-label` y un `<p aria-live="polite">` que anuncia el porcentaje.
- **El *locale*** (`app.config.ts` y `core/http/cabeceras.ts`, módulo 80): `LOCALE_ID` fijado a `es` para fechas e importes, y un *interceptor* que manda `Accept-Language` para que Django responda los errores en el mismo idioma.
- **axe en los tests E2E** (módulo 82): el ejercicio de accesibilidad automática encontró filas con botones dentro, barras sin nombre y un verde sin contraste suficiente.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pones <code>animate.leave="saliendo"</code>, pero la clase <code>.saliendo</code> no tiene <code>transition</code> ni <code>animation</code>. ¿Qué pasa?</summary>

El elemento desaparece de golpe. Angular espera al `transitionend`/`animationend`, y si no hay ninguna animación definida no hay nada que esperar.
</details>

<details>
<summary>2. ¿Por qué <code>&lt;div role="button" tabindex="0" (click)&gt;</code> es peor que <code>&lt;button&gt;</code>, si el lector ya dice "botón"?</summary>

Porque `role` solo cambia lo que se anuncia, no el comportamiento: Enter y Espacio no harán nada hasta que los programes tú (y el estado deshabilitado, el envío de formularios…). `<button>` lo trae todo de serie.
</details>

<details>
<summary>3. El usuario escribe en el buscador y la lista pasa de 120 a 3 resultados. ¿Cómo se entera alguien que usa un lector de pantalla?</summary>

No se entera, porque su foco sigue en el campo. Hay que anunciarlo: `LiveAnnouncer.announce('3 resultados')` o un contador dentro de una región `aria-live="polite"` (no las dos cosas: se oiría dos veces).
</details>

<details>
<summary>4. La app tiene que cambiar de idioma con un selector, sin recargar. ¿Te sirve la i18n de Angular?</summary>

No directamente: la i18n de Angular traduce en el *build* y cambiar de idioma es cargar otra URL. Para cambiar en caliente, una librería en tiempo de ejecución como Transloco (§10).
</details>

> **Ahora sí, el detalle.** `animate.enter`/`animate.leave` (§1-3), las reglas básicas de *a11y* (§4), formularios accesibles (§5), `LiveAnnouncer` (§6), el foco en una SPA (§7), `@angular/aria` (§8), cómo probar la *accessibility* (§9), los dos enfoques de i18n (§10), la i18n de Angular paso a paso (§11) y cómo coordinarla con Django (§12).

---

## Parte A · *Animations*

### 1. El cambio: CSS nativo con `animate.enter` y `animate.leave`

Desde Angular 20.2, la forma recomendada de animar elementos que **entran** o **salen** del DOM (un `@if`, un elemento de un `@for`) es aplicarles clases CSS en esos momentos:

```html
@if (panelAbierto()) {
  <aside class="panel" animate.enter="entrando" animate.leave="saliendo">…</aside>
}

@for (n of notificaciones(); track n.id) {
  <div class="aviso" animate.enter="aparecer" animate.leave="desaparecer">{{ n.mensaje }}</div>
}
```

```scss
.panel { transition: transform 200ms ease, opacity 200ms ease; }
.entrando { @starting-style { transform: translateX(100%); opacity: 0; } }   /* desde dónde entra */
.saliendo { transform: translateX(100%); opacity: 0; }                        /* hacia dónde sale */

@keyframes aparecer { from { opacity: 0; transform: translateY(-8px); } }
.aparecer { animation: aparecer 180ms ease-out; }
.desaparecer { animation: aparecer 150ms ease-in reverse forwards; }
```

El panel y los avisos usan las dos técnicas posibles; son alternativas:

| | Con `transition` (el panel) | Con `@keyframes` (los avisos) |
|---|---|---|
| Entrar | `@starting-style { … }`: los valores **desde** los que parte la transición la primera vez que el elemento se pinta. Sin él, un elemento nuevo aparece ya en su estado final y no hay nada que transicionar | `animation: aparecer 180ms`: la animación parte de su `from` |
| Salir | La clase pone los valores finales (`opacity: 0`) y la `transition` hace el recorrido | La misma animación con `reverse`. `forwards` la deja en el último fotograma hasta que Angular quita el elemento; sin él, vuelve a verse un instante |
| Elige | Un estado A ↔ B sencillo | Varios pasos, o entrada y salida distintas |

- `animate.enter="clase"`: Angular añade la clase cuando el elemento se inserta y la quita al terminar la animación.
- `animate.leave="clase"`: Angular añade la clase y **espera** a que termine la animación/transición antes de quitar el elemento del DOM (sin esto, desaparecería de golpe).
- También aceptan *bindings* (`[animate.enter]="clase()"`) o funciones (`(animate.leave)="salir($event)"`) para usar librerías de animación (GSAP, Web Animations API): el evento trae el elemento (`$event.target`) y `$event.animationComplete()`, que tienes que llamar al terminar para que Angular lo quite del DOM.

> 📝 El paquete `@angular/animations` (`trigger`, `state`, `transition`, `animate`, `provideAnimationsAsync`) está ***deprecated*** (🔎 lo dice el propio paquete al instalarlo: "Use `animate.enter` and `animate.leave` instead"). Lo verás muchísimo en proyectos existentes y en Angular Material antiguo; para código nuevo, CSS + `animate.enter/leave`.

### 2. Animaciones entre páginas (*view transitions*)

`withViewTransitions()` del router (módulo 50) anima la navegación con la View Transitions API, solo con CSS.

### 3. Respeta a quien no quiere movimiento

```scss
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
}
```

`0.01ms` y no `none`: la animación tiene que existir y terminar para que se dispare `animationend`, que es lo que espera `animate.leave`.

Anima solo `transform` y `opacity` (no provocan recalcular el *layout*), con duraciones cortas (150-300 ms).

> 🔎 **Comprobado** con Playwright (`reduced_motion="reduce"`): con la regla de arriba, `animate.leave` sigue funcionando. La animación de 0,01 ms termina, Angular recibe el `animationend` y quita el elemento: el panel de filtros ya no está en el DOM 50 ms después de cerrarlo (sin la regla, sigue 200 ms con la clase `saliendo`).

---

## Parte B · *Accessibility* (a11y)

Una de cada cinco personas tiene algún tipo de discapacidad, y en muchos países (en la UE, la *European Accessibility Act* desde 2025) la accesibilidad es obligatoria para muchos servicios. Además, lo accesible suele ser más usable para todos.

### 4. Lo básico que resuelve el 80 %

| Regla | Ejemplo |
|---|---|
| **HTML semántico** | `<button>` para acciones, `<a>` para navegar, `<nav>`, `<main>`, `<header>`, listas, tablas de verdad |
| **Todo con teclado** | Tab llega a todo lo interactivo, en orden lógico; Enter/Espacio activan; `Escape` cierra |
| ***Focus* visible** | Nunca `outline: none` sin una alternativa (`:focus-visible`) |
| **Etiquetas (*labels*)** | Cada campo con `<label>`; botones de solo icono con `aria-label` |
| **Textos alternativos** | `alt` descriptivo; `alt=""` para imágenes decorativas |
| **Contraste** | 4,5:1 para texto normal (comprobar con DevTools). Ojo con `opacity` para "desactivar" algo: baja el contraste de todo el texto |
| **No solo color** | Un gasto negativo en rojo y con signo "−"; un error con texto, no solo borde rojo |
| **Títulos** | Un `<h1>` por página, jerarquía sin saltos; título de página único (módulo 50) |

```html
<!-- ❌ -->
<div class="boton" (click)="borrar()">🗑</div>
<!-- ✅ -->
<button type="button" (click)="borrar()" aria-label="Borrar el gasto de Mercadona del 3 de octubre">🗑</button>
```

Angular ayuda: el compilador avisa de algunos errores comunes y `ng lint` con `@angular-eslint` tiene reglas de *templates* accesibles (`template-accessibility-*`).

### 5. *Forms* accesibles

El formulario de libro y el *login* nacen así en el módulo 53. El patrón, en una pieza (cada campo dice que está mal y por qué, y el mensaje solo existe cuando se ve):

```html
<label for="importe">Importe</label>
@let conError = f.importe().touched() && f.importe().invalid();
<input id="importe" type="number" [formField]="f.importe"
       [attr.aria-invalid]="conError"
       [attr.aria-describedby]="conError ? 'importe-error' : null" />   <!-- solo apunta al mensaje cuando existe -->
@if (conError) {
  <p id="importe-error" class="error">{{ f.importe().errors()[0].message }}</p>
}
```

Y al enviar con errores, el *focus* va al primer campo inválido. Signal Forms lo deja en una línea:

```ts
form(modelo, esquema, {
  submission: {
    onInvalid: (campo) => campo().errorSummary()[0]?.fieldTree().focusBoundControl(),
    action: async () => { … },
  },
});
```

> 🔎 **Comprobado:** `[formField]` **no** pone `aria-invalid` ni `aria-describedby` por ti: hay que enlazarlos a mano como arriba (por eso van en el *template* desde el módulo 53). `errorSummary()` viene ordenado por posición en el DOM, y `focusBoundControl()` funciona con `<input>` y con controles propios si estos tienen un método `focus()`.

### 6. Anunciar cambios: `LiveAnnouncer`

Los lectores de pantalla (*screen readers*) no "ven" que ha aparecido un aviso o que la lista se ha filtrado. Para eso está la ***live region***: un elemento con `aria-live`. Cuando su texto cambia, el lector lo lee aunque el *focus* esté en otro sitio. `polite` espera a que termine de hablar; `assertive` interrumpe. En este módulo verás cuatro formas de hacerlo, todas live regions por debajo:

| Forma | Equivale a | Para |
|---|---|---|
| `aria-live="polite"` o `role="status"` | *polite* | Resultados, "guardado" |
| `aria-live="assertive"` o `role="alert"` | *assertive* | Errores |
| `LiveAnnouncer.announce(texto, 'polite')` | El CDK crea una live region invisible y escribe en ella | Cuando lo que se anuncia no es lo que se ve, o no hay elemento visible |

Un mensaje se anuncia por **una sola** vía: un `role="status"` con el número de resultados más un `announce()` del mismo número se oirían dos veces.

El CDK lo anuncia así:

```ts
private readonly anunciador = inject(LiveAnnouncer);

constructor() {
  let primeraCarga = true;
  effect(() => {
    if (!this.libros.hasValue()) return;
    if (primeraCarga) { primeraCarga = false; return; }    // al llegar, el lector ya está leyendo la página
    this.anunciador.announce(`${this.libros.value().count} libros encontrados`, 'polite');
  });
}
```

Se anuncian los **cambios**, no la primera carga: al llegar a la página, el *focus* va al `<main>` (§7) y el lector ya está leyendo el contenido nuevo. Un anuncio más se oiría encima.

### 7. *Focus* en SPAs

Al navegar en una SPA, el *focus* se queda donde estaba (en el enlace pulsado), y quien usa un lector de pantalla no se entera de que la página ha cambiado. Al cambiar de **página**, mueve el *focus* al `<h1>` o al `<main>`:

```ts
// en el layout
export class LayoutPrivado {
  private readonly principal = viewChild.required<ElementRef<HTMLElement>>('principal');   // viewChild solo se llama al declarar un campo
  private readonly injector = inject(Injector);

  constructor() {
    const ruta = (url: string) => url.split(/[?#]/)[0];
    inject(Router).events
      .pipe(
        filter((e): e is NavigationEnd => e instanceof NavigationEnd),
        map((e) => ruta(e.urlAfterRedirects)),
        startWith(ruta(inject(Router).url)),
        pairwise(),
        filter(([antes, ahora]) => antes !== ahora),   // ⚠️ solo si cambia la ruta, no los query params
        takeUntilDestroyed(),
      )
      .subscribe(() => afterNextRender(() => this.principal().nativeElement.focus(), { injector: this.injector }));
  }

  /** Con el router, href="#principal" cambiaría la URL; basta con mover el foco. */
  protected irAlContenido(evento: Event): void {
    evento.preventDefault();
    this.principal().nativeElement.focus();
  }
}
```

```html
<a class="saltar" href="#principal" (click)="irAlContenido($event)">Saltar al contenido</a>
<main id="principal" #principal tabindex="-1"><router-outlet /></main>
```

- `startWith(rutaActual)` + `pairwise()` emiten parejas `[antes, ahora]`: así se compara cada navegación con la anterior.
- `afterNextRender` espera a que la página nueva esté en el DOM. Como se llama dentro de un `subscribe` (fuera del *injection context*, módulo 57 §5), hay que pasarle el `injector`.
- `tabindex="-1"`: el `<main>` puede recibir el *focus* por código, pero Tab no se para en él.
- El enlace "Saltar al contenido" es el primer Tab de la página y solo se ve al recibir el *focus* (`.saltar` fuera de pantalla y `.saltar:focus` dentro; el CSS está en la solución).

> ⚠️ La versión "obvia" (enfocar el `<main>` en **cada** `NavigationEnd`) rompe el buscador del catálogo: los filtros viven en la URL (módulo 50), así que cada letra que escribes es una navegación… y el *focus* salta del campo al `<main>`. 🔎 Comprobado con el *script* de la solución: con el filtro de arriba, el *focus* sigue en el buscador mientras la URL pasa a `?search=dun`.

Diálogos: el CDK atrapa el *focus* (*focus trap*) y lo devuelve al cerrar (módulo 55). *Components* propios: `cdkTrapFocus`, `FocusMonitor`.

### 8. `@angular/aria`: *patterns* ARIA hechos bien

Las pestañas del módulo 42 ya cumplen el *pattern* "Tabs" de WAI-ARIA: ids enlazados, *roving tabindex*, flechas, Inicio y Fin, unas 25 líneas. Un menú, un *listbox*, un *combobox* o un *tree* piden mucho más (selección múltiple, *typeahead*, submenús, `aria-activedescendant`…), y ahí escribirlo a mano ya no compensa. `@angular/aria` (v21+) ofrece ***directives* sin estilos** (*headless*) que implementan los *patterns* WAI-ARIA; tú pones el HTML y el CSS (o Tailwind):

```bash
npm i @angular/aria
```

```ts
import { Tab, TabContent, TabList, TabPanel, Tabs } from '@angular/aria/tabs';

@Component({
  selector: 'app-detalle-libro-pestanas',
  imports: [Tabs, TabList, Tab, TabPanel, TabContent, Ejemplares],
  templateUrl: './detalle-libro-pestanas.html',
})
export class DetalleLibroPestanas {
  readonly libro = input.required<Libro>();
  protected readonly pestana = signal('datos');
}
```

```html
<!-- detalle-libro-pestanas.html -->
<div ngTabs>
  <ul ngTabList [(selectedTab)]="pestana" class="flex gap-2 border-b">
    <li ngTab value="datos" class="pestana">Datos</li>
    <li ngTab value="ejemplares" class="pestana">Ejemplares</li>
    <li ngTab value="historial" class="pestana">Historial</li>
  </ul>
  <div ngTabPanel value="datos"><ng-template ngTabContent>…</ng-template></div>
  <div ngTabPanel value="ejemplares"><ng-template ngTabContent><app-ejemplares [libro]="libro()" /></ng-template></div>
  <div ngTabPanel value="historial"><ng-template ngTabContent>…</ng-template></div>
</div>
```

> 🔎 **Comprobado** (v22.2): el ejemplo funciona tal cual. `[(selectedTab)]` va en `ngTabList`, cada pestaña recibe `role="tab"`, `aria-selected`, `aria-controls` y `tabindex` 0/-1 (un solo Tab para toda la lista), y con la flecha derecha cambia de pestaña. Con Tailwind v4, la pestaña activa se estiliza con la variante `aria-selected:` (`aria-selected:bg-primario`).

Incluye: `accordion`, `combobox`, `grid`, `listbox`, `menu`, `tabs`, `toolbar`, `tree`. El contenido de cada panel (`ngTabContent`) se crea solo cuando se abre. Es la base sobre la que construir tu propia librería de *components* con Tailwind.

### 9. Probar la accesibilidad

- **Teclado**: recorre cada pantalla sin ratón.
- **Lighthouse** → *Accessibility* y la extensión **axe DevTools**.
- Un lector de pantalla real: VoiceOver en Mac (`Cmd+F5`), NVDA en Windows.
- En tests: `axe-core` con Playwright (módulo 62) para detectar regresiones.

> 🔎 **Comprobado** con axe sobre pantallas como las de la biblioteca: lo que más salta es un `role="status"` puesto en un `<ul>` (no permitido), páginas sin `<main>` ni `<h1>`, saltos de nivel de encabezado, un `<select>` sin etiqueta, inputs con un `placeholder` como única etiqueta y fallos de contraste por un `opacity: 0.6` para "desactivar" algo (en un catálogo con tarjetas agotadas así, **24** textos). Ninguno se ve a simple vista, y todos se evitan desde el principio con HTML semántico: la solución del ejercicio 2 dice cómo lo hace cada pantalla de la biblioteca.

---

## Parte C · *Internationalization* (i18n)

### 10. Dos enfoques

| | i18n oficial de Angular | Librería *runtime* (Transloco, ngx-translate) |
|---|---|---|
| Cuándo se traduce | En el ***build***: un *bundle* por idioma | Al ejecutar (*runtime*): un *bundle*, se cargan JSON de traducciones |
| Cambiar de idioma | Recargando (otra URL: `/es/`, `/en/`) | Al instante, sin recargar |
| *Performance* | Máximo (textos ya incrustados) | Algo de coste en ejecución |
| Herramientas | Extracción automática a XLIFF/JSON | Ficheros JSON a mano o con plataformas |
| Ideal para | Webs públicas, SEO por idioma | Apps donde el usuario cambia de idioma en caliente |

### 11. i18n oficial

```bash
ng add @angular/localize
```

```html
<h1 i18n="@@catalogo.titulo">Catálogo</h1>
<p i18n="Saludo en la cabecera|Aparece arriba a la derecha@@cabecera.saludo">Hola, {{ usuario().nombre }}</p>
<img [src]="logo" i18n-alt alt="Logotipo de la biblioteca" />

<!-- Plurales y selección con ICU -->
<span i18n>{ prestamos().length, plural, =0 {Sin préstamos} =1 {1 préstamo} other {{{ prestamos().length }} préstamos} }</span>
<span i18n>{ estado(), select, activo {En curso} vencido {Vencido} other {Devuelto} }</span>
```

- La forma es `{ valor, plural, caso {texto} caso {texto} … }`. Un caso es `=0`, `=1` (ese número exacto) o una categoría del idioma (`one`, `few`, `many`, `other`); `other` es obligatorio.
- Dentro de un caso, una interpolación es `{{ x }}` como siempre: de ahí las tres llaves seguidas en `other {{{ prestamos().length }} préstamos}` (una del caso y dos de la interpolación).
- Por qué importa: en polaco se dice "2 książki" pero "5 książek". El traductor añade `few {…} many {…}` en **su** archivo sin que toques el *template*. Con `n + ' préstamos'` eso es imposible.
- `select` es lo mismo con valores de texto: cada caso es un valor posible, y `other` recoge el resto.

```ts
// En TypeScript
const mensaje = $localize`:@@avisos.guardado:Gasto guardado correctamente`;
```

El formato es `` $localize`:significado|descripción@@id:texto` ``: lo que va entre los dos primeros `:` son los metadatos. Una variable lleva su nombre detrás: `` $localize`:@@catalogo.anuncio:${n}:total: libros encontrados` `` sale en el JSON como `{$total} libros encontrados`.

```bash
ng extract-i18n --output-path src/locale --format json        # genera messages.json con todos los textos
# traduce a src/locale/messages.en.json
```

```json
// angular.json
"i18n": {
  "sourceLocale": "es",
  "locales": { "en": { "translation": "src/locale/messages.en.json" } }
},
// build.options
"localize": true
```

`ng build` genera `dist/frontend/browser/es/` y `dist/frontend/browser/en/` (cada `index.html` con su `<html lang>` y `<base href="/en/">`), cada uno con su `LOCALE_ID` (fechas, monedas y plurales del idioma, módulo 44). El servidor (nginx) sirve uno u otro según la URL o la *header* `Accept-Language` (módulo 65).

> 🔎 **Comprobado:** `ng extract-i18n` genera un JSON con claves por id (`"catalogo.titulo": "Catálogo"`, `"cabecera.saludo": "Hola, {$INTERPOLATION}"`) y, para los textos sin id, un número *hash* que cambia si cambias el texto. Solo extrae textos de *components* **alcanzables** desde la aplicación (un *component* que nadie usa no aparece). Sin `sourceLocale` en `angular.json`, el archivo se marca como `en-US`: configúralo a `es`.

- **Ids personalizados** (`@@catalogo.titulo`): si cambias el texto original, la traducción no se pierde.
- Significado y descripción (`significado|descripción@@id`) ayudan al traductor.
- Durante el desarrollo, `ng serve --configuration=en` (configurando un `en` en `serve`) para ver otra traducción.
- Fechas, números y plurales: un *pipe* dentro del ICU (`other {{{ total() | number }} libros}`) da "25.001 libros" en español y "25,001 books" en inglés.

> 🔎 **Comprobado** al traducir la biblioteca (en una rama `i18n` del *frontend* que creas tú: no está en `code_base/1.biblioteca-practica/`):
>
> - **`ng serve` a secas** con `"localize": true` avisa "*The development server only supports localizing a single locale per build*" y sirve los textos originales. Para ver otro idioma: una configuración de *build* `"en": { "localize": ["en"] }` y otra de `serve` con `"buildTarget": "frontend:build:development,en"`.
> - **Reinicia `ng serve` tras `ng add @angular/localize`**: añade un *polyfill* y el servidor ya arrancado no lo carga (`ReferenceError: $localize is not defined`).
> - **En un *build* localizado, no fijes `LOCALE_ID` a mano:** el CLI ya lo fija (y `$localize.locale`). Con `LOCALE_ID: 'es'` fijo, el *build* inglés saldría con textos en inglés y fechas "23 de octubre de 1990". Por eso el `provideLocaleEs()` del módulo 44 solo lo fija si no hay *build* localizado (mira `$localize.locale`), y los pipes propios (`tiempoRelativo`, `tamanoArchivo`) inyectan `LOCALE_ID` en vez de llevar `'es'` en `Intl`: en la rama `i18n` no hay que tocarlos.
> - Una traducción que falta solo da un *warning*, y el texto sale en español en medio de la página inglesa. `"i18nMissingTranslation": "error"` en `angular.json` hace que el *build* falle (lo que quieres en CI).
> - En el JSON, las interpolaciones de un ICU se llaman `{INTERPOLATION}` y las de `$localize` llevan el nombre que les des (`${n}:total:` → `{$total}`). El traductor no debe tocarlas.
> - El *bundle* inicial crece unos 13 kB (el *runtime* de `$localize`).

### 12. Coordinar con Django

- El navegador ya manda `Accept-Language`, pero con el idioma **del navegador**, que puede no ser el de la app (Tom tiene el navegador en inglés y está viendo `/es/`). Un *interceptor* (módulo 51) lo fija al `LOCALE_ID` del *build*, y Django responde los mensajes de error en el idioma de la pantalla (módulo 28).

  > 🔎 **Comprobado:** con el *frontend* en inglés, los mensajes de DRF llegan traducidos ("This field may not be blank."); los **propios**, solo si están marcados para traducir: el título de los errores (`"Los datos enviados no son válidos."`, módulo 38) con `gettext_lazy` en el diccionario de títulos (se traduce al responder) y los *validators* propios (`"El ISBN debe tener 13 dígitos."`, módulo 33) con `gettext`. Después, `makemessages -l en`, traducir y `compilemessages`.
- El usuario guarda su idioma preferido en su perfil; al iniciar sesión, si no coincide con el *build* actual, cambia de app con una carga completa: `location.assign('/en' + router.url)`. Cada idioma es un `index.html` distinto, y `router.navigate` no sale del actual.
- Fechas e importes: la API devuelve ISO y números; **Angular formatea** según su *locale*.

---

## ❌ Errores típicos

- `@angular/animations` en código nuevo.
- `animate.leave` sin una transición/animación definida en la clase (el elemento no espera y desaparece).
- `<div (click)>` en vez de `<button>`.
- `outline: none` sin alternativa.
- Diálogos y menús propios sin *focus management* ni teclado.
- Información solo por color.
- `opacity` para indicar "no disponible" (baja el contraste del texto por debajo de 4,5:1).
- Enfocar el contenido en cada `NavigationEnd`, también cuando solo cambian los *query params*.
- Repetir el mismo anuncio con `aria-live` y con `LiveAnnouncer` (se oye dos veces).
- `role="radio"` en botones sin implementar las flechas: mejor `<input type="radio">` nativos.
- Textos concatenados para traducir (`'Tienes ' + n + ' préstamos'`): usa ICU.
- Cambiar textos sin ids personalizados y perder traducciones.

---

## 🏋️ Ejercicio

1. Anima con `animate.enter/leave` la aparición de avisos y el panel de filtros; añade `prefers-reduced-motion`.
2. Escribe un *script* que pase axe por las pantallas principales (modo claro y oscuro) y recorra la app con el teclado: el primer Tab, el foco tras navegar y qué pasa al pulsar "Guardar" con el formulario de gasto vacío. Corrige lo que salga.
3. Mueve el *focus* al `<main>` tras cada navegación y añade el enlace "Saltar al contenido".
4. Usa `LiveAnnouncer` para anunciar el número de resultados del catálogo.
5. Haz las pestañas del detalle de libro con `@angular/aria/tabs` y estilos con Tailwind.
6. Añade `@angular/localize`, marca los textos del *layout* y del catálogo, extrae y traduce al inglés, y genera los dos *builds*.
<details>
<summary>Solución</summary>

Los ejercicios 1-5 están en `master` (`code_base/1.biblioteca-practica/`, commit del módulo 59). El 6 (i18n) hazlo en una rama `i18n` del *frontend* que creas tú (no está en el zip; el código de referencia es el de esta solución), porque `"localize": true` cambia la carpeta del *build* (`dist/frontend/browser/es/` y `…/en/`) y los *scripts* de módulos anteriores la esperan en `browser/`.

**1. Animaciones.** Los avisos pasan a ser *toasts* fijos abajo a la derecha que entran y salen. Angular pone `aviso-entra` al insertarlos y, al cerrarlos, `aviso-sale`, y espera al `animationend` para quitarlos:

```ts
// core/avisos/avisos-globales/avisos-globales.ts
import { Component, computed, inject } from '@angular/core';
import { Avisos } from '../avisos';

@Component({
  selector: 'app-avisos',
  templateUrl: './avisos-globales.html',
  styleUrl: './avisos-globales.scss',
})
export class AvisosGlobales {
  protected readonly avisos = inject(Avisos);
  /** Errores en un role="alert" (se anuncian al momento); el resto, en un role="status" (polite). */
  protected readonly errores = computed(() =>
    this.avisos.lista().filter((a) => a.tipo === 'error'),
  );
  protected readonly otros = computed(() => this.avisos.lista().filter((a) => a.tipo !== 'error'));
}
```

```html
<!-- core/avisos/avisos-globales/avisos-globales.html -->
<!-- los roles van en contenedores: en la <ul> no están permitidos (axe: aria-allowed-role) -->
<div class="avisos">
  <!-- role="alert" se anuncia al aparecer: el contenedor solo existe mientras hay errores -->
  @if (errores().length) {
    <div role="alert">
      <ul>
        @for (a of errores(); track a.id) {
          <!-- módulo 59: Angular pone la clase al entrar y, al salir, espera a que acabe su animación -->
          <li class="aviso aviso--error" animate.enter="aviso-entra" animate.leave="aviso-sale">
            <span>
              {{ a.texto }}
              @if (a.ref) {
                <small class="ref">Ref. {{ a.ref }}</small>
              }
            </span>
            <button type="button" aria-label="Cerrar aviso" (click)="avisos.cerrar(a.id)">×</button>
          </li>
        }
      </ul>
    </div>
  }
  <div role="status">
    <ul>
      @for (a of otros(); track a.id) {
        <li
          [class]="'aviso aviso--' + a.tipo"
          animate.enter="aviso-entra"
          animate.leave="aviso-sale"
        >
          {{ a.texto }}
          <button type="button" aria-label="Cerrar aviso" (click)="avisos.cerrar(a.id)">×</button>
        </li>
      }
    </ul>
  </div>
</div>
```

```scss
// core/avisos/avisos-globales/avisos-globales.scss
.avisos {
  position: fixed;
  inset-block-end: 1rem;
  inset-inline-end: 1rem;
  z-index: 1000;
  display: grid;
  gap: 0.5rem;
}
.avisos ul {
  display: grid;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}
.ref {
  display: block;
  opacity: 0.85;
}
.aviso {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1rem;
  border-radius: var(--radio);
  box-shadow: var(--sombra);
  background: var(--mat-sys-inverse-surface);
  color: var(--mat-sys-inverse-on-surface);
}
/* no solo color: el tipo también se distingue por el borde y por el texto del aviso */
.aviso--error {
  border-inline-start: 6px solid var(--mat-sys-error);
}
.aviso--exito {
  border-inline-start: 6px solid var(--color-ingreso);
}
.aviso button {
  all: unset;
  cursor: pointer;
  padding: 0 0.25rem;
  font-size: 1.25rem;
}
.aviso button:focus-visible {
  outline: 2px solid currentColor;
}
/* solo transform y opacity: no recalculan el layout */
@keyframes aviso-aparecer {
  from {
    opacity: 0;
    transform: translateY(12px);
  }
}
.aviso-entra {
  animation: aviso-aparecer 200ms ease-out;
}
.aviso-sale {
  animation: aviso-aparecer 150ms ease-in reverse forwards;
}
```

El panel de filtros avanzados, con transición y `@starting-style`. El botón pasa a abrir y cerrar el panel (`aria-expanded`), y el `@defer` del módulo 57 se queda igual por fuera:

```html
<!-- catalogo-page.html (fragmento) -->
<button
  #botonFiltros
  type="button"
  class="boton-filtros"
  [attr.aria-expanded]="filtrosAbiertos()"
  aria-controls="filtros-avanzados"
  (click)="filtrosAbiertos.set(!filtrosAbiertos())"
>
  Filtros avanzados
</button>
@defer (on interaction(botonFiltros); prefetch on idle) {
  <!-- módulo 59: el panel entra deslizándose y, al cerrarlo, Angular espera a que salga -->
  @if (filtrosAbiertos()) {
    <div
      id="filtros-avanzados"
      class="panel-filtros"
      animate.enter="entrando"
      animate.leave="saliendo"
    >
      <app-filtros-avanzados
        [rango]="{ desde: publicado_desde() ?? null, hasta: publicado_hasta() ?? null }"
        (cambio)="cambiarRango($event)"
      />
    </div>
  }
```

```scss
// catalogo-page.scss
.panel-filtros {
  transition:
    opacity 200ms ease,
    transform 200ms ease;
}
/* @starting-style: desde dónde entra (el estado "antes de existir") */
.entrando {
  @starting-style {
    opacity: 0;
    transform: translateY(-8px);
  }
}
.saliendo {
  opacity: 0;
  transform: translateY(-8px);
}
```

Y en `styles.scss`, la regla de `prefers-reduced-motion` del §3 (más `animation-iteration-count: 1` y `scroll-behavior: auto`).

```python
# scripts/comprobar-animaciones.py
"""Módulo 59: animate.enter / animate.leave y prefers-reduced-motion (Django :8000, ng serve :4200)."""
from playwright.sync_api import sync_playwright

BASE = "http://localhost:4200"

with sync_playwright() as p:
    b = p.chromium.launch()
    for movimiento in ("no-preference", "reduce"):
        pg = b.new_page(reduced_motion=movimiento)
        pg.goto(f"{BASE}/login"); pg.wait_for_selector("input[type=email]")
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")
        print(f"── prefers-reduced-motion: {movimiento}")

        # panel de filtros: entra con .entrando; al cerrarlo, .saliendo y Angular ESPERA para quitarlo
        pg.click(".boton-filtros"); pg.wait_for_selector(".panel-filtros")
        print("   filtros abiertos → clases:", pg.get_attribute(".panel-filtros", "class"))
        pg.wait_for_timeout(400)
        print("   400 ms después    → clases:", pg.get_attribute(".panel-filtros", "class"))
        pg.click(".boton-filtros"); pg.wait_for_timeout(50)
        print("   cerrar, +50 ms    → ¿sigue en el DOM?", pg.locator(".panel-filtros").count(), "| clases:",
              pg.get_attribute(".panel-filtros", "class") if pg.locator(".panel-filtros").count() else "—")
        pg.wait_for_timeout(400)
        print("   cerrar, +450 ms   → ¿sigue en el DOM?", pg.locator(".panel-filtros").count())

        # avisos (toasts)
        pg.goto(f"{BASE}/gastos/nuevo"); pg.wait_for_selector("form")
        pg.fill("label:has-text('Comercio') input", "Mercadona")
        pg.click("label:has-text('Súper')")
        pg.fill("label:has-text('Descripción') input", "Pan")
        pg.fill("label:has-text('Precio') input", "1.20")
        pg.click("button[type=submit]"); pg.wait_for_selector(".aviso")
        print("   aviso nuevo       →", pg.get_attribute(".aviso", "class"), "|", pg.inner_text(".aviso").split("\n")[0])
        pg.wait_for_timeout(300)
        pg.click(".aviso button"); pg.wait_for_timeout(40)
        print("   cerrar aviso +40ms → en el DOM:", pg.locator(".aviso").count(),
              "| clases:", pg.get_attribute(".aviso", "class") if pg.locator(".aviso").count() else "—")
        pg.wait_for_timeout(300)
        print("   cerrar aviso +340ms → en el DOM:", pg.locator(".aviso").count())
        pg.close()
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> ── prefers-reduced-motion: no-preference
>    filtros abiertos → clases: panel-filtros entrando
>    400 ms después    → clases: panel-filtros
>    cerrar, +50 ms    → ¿sigue en el DOM? 1 | clases: panel-filtros saliendo
>    cerrar, +450 ms   → ¿sigue en el DOM? 0
>    aviso nuevo       → aviso aviso--exito aviso-entra | Gasto de 1,20 € guardado
>    cerrar aviso +40ms → en el DOM: 1 | clases: aviso aviso--exito aviso-sale
>    cerrar aviso +340ms → en el DOM: 0
> ── prefers-reduced-motion: reduce
>    filtros abiertos → clases: panel-filtros entrando
>    400 ms después    → clases: panel-filtros
>    cerrar, +50 ms    → ¿sigue en el DOM? 0 | clases: —
>    cerrar, +450 ms   → ¿sigue en el DOM? 0
>    aviso nuevo       → aviso aviso--exito aviso-entra | Gasto de 1,20 € guardado
>    cerrar aviso +40ms → en el DOM: 1 | clases: aviso aviso--exito aviso-sale
>    cerrar aviso +340ms → en el DOM: 0
> ```
>
> Con "reducir movimiento", el panel desaparece en cuanto se cierra. El aviso, a +40 ms, todavía está: el `animationend` de 0,01 ms llega en el siguiente fotograma. El importe del aviso se formatea con `formatCurrency(total, inject(LOCALE_ID), '€', 'EUR')`, que da "1,20 €" (con `toFixed(2)` saldría "1.20 €").

**2. Teclado y axe.** Primero, un *script* que pasa `axe-core` (`npm i -D axe-core`) por las pantallas principales, en modo claro y oscuro, y recorre la página con Tab:

```python
# scripts/comprobar-a11y.py
"""Módulo 59: axe-core en las pantallas principales + recorrido con teclado (Django :8000, ng serve :4200)."""
import sys, time
from playwright.sync_api import sync_playwright

BASE = "http://localhost:4200"
AXE = "node_modules/axe-core/axe.min.js"
PAGINAS = ["/catalogo", "/catalogo/libros/9771", "/catalogo/tabla", "/gastos/nuevo", "/gastos", "/prestamos", "/admin"]


def axe(pg):
    pg.add_script_tag(path=AXE)
    r = pg.evaluate("axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa', 'best-practice'] })")
    return [(v["impact"], v["id"], len(v["nodes"]), v["nodes"][0]["target"][0]) for v in r["violations"]]


with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(f"{BASE}/login"); pg.wait_for_selector("input[type=email]")
    print("/login →", axe(pg) or "sin problemas")
    for intento in range(3):
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card, [role=alert]")
        if pg.locator("app-libro-card").count(): break
        time.sleep(61); pg.goto(f"{BASE}/login"); pg.wait_for_selector("input[type=email]")

    for ruta in PAGINAS:
        pg.goto(BASE + ruta); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(500)
        problemas = axe(pg)
        print(f"{ruta} →", "sin problemas" if not problemas else "")
        for impacto, regla, n, ejemplo in problemas:
            print(f"   {impacto:9} {regla:28} ×{n:<3} p. ej. {ejemplo}")

    pg.emulate_media(color_scheme="dark")
    for ruta in ("/catalogo", "/gastos/nuevo"):
        pg.goto(BASE + ruta); pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(500)
        print(f"{ruta} (modo oscuro) →", axe(pg) or "sin problemas")
    pg.emulate_media(color_scheme="light")

    activo = lambda: pg.evaluate("(e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : ''))(document.activeElement)")
    pg.goto(f"{BASE}/gastos"); pg.wait_for_selector("h1")
    pg.keyboard.press("Tab"); print("\nFoco:\n  1er Tab en /gastos →", activo(), "«" + pg.evaluate("document.activeElement.textContent.trim()") + "»")
    pg.keyboard.press("Enter"); print("  Enter en el enlace →", activo())
    pg.click("a[href='/catalogo']"); pg.wait_for_selector("app-libro-card"); pg.wait_for_timeout(300)
    print("  tras navegar con el menú →", activo())
    pg.fill("app-filtros-libros input[type=search]", "dun"); pg.wait_for_timeout(1200)
    print("  escribiendo en el buscador (cambia ?search=) →", activo(), "| URL:", pg.url.split("4200")[1])
    pg.goto(f"{BASE}/gastos/nuevo"); pg.wait_for_selector("form")
    pg.click("button[type=submit]"); pg.wait_for_timeout(300)
    print("  Guardar con el formulario vacío →", activo(), "| aria-invalid:", pg.get_attribute("input:focus", "aria-invalid"),
          "| descrito por:", pg.evaluate("document.getElementById(document.activeElement.getAttribute('aria-describedby'))?.textContent"))

    if "--teclado" in sys.argv:
        pg.goto(f"{BASE}/catalogo"); pg.wait_for_selector("app-libro-card")
        print("\nTab desde el principio de /catalogo:")
        for i in range(25):
            pg.keyboard.press("Tab")
            print(f"  {i + 1:2}.", pg.evaluate("""() => { const e = document.activeElement;
              const t = (e.getAttribute('aria-label') || e.textContent || e.value || '').trim().replace(/\\s+/g, ' ');
              return e.tagName.toLowerCase() + (e.getAttribute('role') ? '[' + e.getAttribute('role') + ']' : '') + ' «' + t.slice(0, 40) + '»'; }"""))
    b.close()
```

axe no encuentra **ningún** problema (la salida, tras el ejercicio 5). Las reglas que más saltan en pantallas como estas (el "Comprobado" del §9) y cómo las cumple la biblioteca desde que aparece cada pantalla:

| Regla de axe | Cómo la cumple la biblioteca |
|---|---|
| `aria-allowed-role` (`<ul role="status">`) | Los avisos: un `<div role="status">` envolviendo la `<ul>` (módulo 51) |
| `landmark-one-main`, `region` | Todo el contenido dentro de una región: cada página en un `<main>`, también el login (módulo 50); la barra superior dentro de `<header>` y el menú con `aria-label="Principal"` (módulo 56) |
| `page-has-heading-one` | Un `<h1>` por página: catálogo y detalle de libro, cuyo título es el `<h1>` (módulo 50); alta y edición (53); tabla (55) |
| `heading-order` | Un `<h2 class="sr-only">Resultados</h2>` entre el `<h1>` y los `<h3>` de las tarjetas (módulo 50) |
| `color-contrast` | La tarjeta agotada sin `opacity`: borde discontinuo y otro fondo, más la etiqueta "Agotado" (módulos 40 y 56). Con `opacity: 0.6`, axe marcaría 24 textos del catálogo |
| `label` | Cada línea del gasto en un `<fieldset>` con `<legend>Línea N</legend>` y un `<label>` en cada campo (módulo 53) |
| `select-name` | `<label for="estado-prestamo">` en el filtro de préstamos (módulo 47) |

Lo que axe **no** detecta lo encuentra el teclado, y por eso el *script* lo recorre. Un grupo de `<button role="radio">` pasaría axe, pero las flechas no harían nada y cada botón sería un Tab: el selector de categoría usa radios nativos. Y "Guardar" con el formulario vacío debe llevar el foco al primer error y anunciarlo; el formulario de gasto lo hace desde que nace en el módulo 53 (`aria-invalid`, `aria-describedby` y `onInvalid` → `focusBoundControl()`, con el `focus()` del selector de categoría); la última línea del recorrido lo comprueba (la salida completa, más abajo).

**3. *Focus* tras navegar y "Saltar al contenido".**

```ts
// core/layout/layout-privado/layout-privado.ts
import { BreakpointObserver } from '@angular/cdk/layout';
import { afterNextRender, Component, ElementRef, inject, Injector, viewChild } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map, pairwise, startWith } from 'rxjs';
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
  /** Con el router, href="#principal" navegaría; basta con mover el foco. */
  protected irAlContenido(evento: Event): void {
    evento.preventDefault();
    this.principal().nativeElement.focus();
  }

  protected readonly auth = inject(AuthStore);
  protected readonly esMovil = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 768px)')
      .pipe(map((r) => r.matches)),
    { initialValue: false },
  );

  private readonly principal = viewChild.required<ElementRef<HTMLElement>>('principal');
  private readonly injector = inject(Injector);

  constructor() {
    // módulo 59: al cambiar de PÁGINA, el foco va al <main> (el lector de pantalla empieza a leer
    // la página nueva). Solo si cambia la ruta, no los query params: filtrar el catálogo mientras
    // se escribe en el buscador también es una navegación, y robarle el foco sería un desastre.
    const ruta = (url: string) => url.split(/[?#]/)[0];
    inject(Router)
      .events.pipe(
        filter((e): e is NavigationEnd => e instanceof NavigationEnd),
        map((e) => ruta(e.urlAfterRedirects)),
        startWith(ruta(inject(Router).url)),
        pairwise(),
        filter(([antes, ahora]) => antes !== ahora),
        takeUntilDestroyed(),
      )
      .subscribe(() =>
        afterNextRender(() => this.principal().nativeElement.focus(), { injector: this.injector }),
      );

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
<!-- módulo 59: primer elemento con Tab; invisible hasta que recibe el foco -->
<a class="saltar" href="#principal" (click)="irAlContenido($event)">Saltar al contenido</a>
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
    <!-- tabindex="-1": se le puede dar el foco por código, pero Tab no se para en él -->
    <main id="principal" #principal tabindex="-1" class="mx-auto w-full max-w-6xl flex-1 p-4">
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
.saltar {
  position: absolute;
  inset-inline-start: 1rem;
  inset-block-start: -4rem;
  z-index: 100;
  padding: 0.5rem 1rem;
  background: var(--mat-sys-primary);
  color: var(--mat-sys-on-primary);
}
.saltar:focus {
  inset-block-start: 1rem;
}
main:focus {
  outline: none; /* el foco programático no necesita anillo; el de teclado sí lo tienen los controles */
}
```

**4. `LiveAnnouncer`.** El anuncio pasa del `aria-live` del contador (módulo 51) a `LiveAnnouncer`, que permite un texto propio ("5 libros encontrados") y avisar solo cuando la búsqueda ha terminado (y no al llegar a la página, §6). El contador deja de llevar `aria-live`: con los dos, se oiría dos veces:

```ts
// catalogo-page.ts
  constructor() {
    // módulo 59: un lector de pantalla no "ve" que la lista ha cambiado al filtrar: se lo decimos.
    // Al llegar a la página no: el lector ya está leyendo la página nueva
    const anunciador = inject(LiveAnnouncer);
    let primeraCarga = true;
    effect(() => {
      if (this.resultado.isLoading() || !this.resultado.hasValue()) return;
      const n = this.resultado.value().count;
      if (primeraCarga) {
        primeraCarga = false;
        return;
      }
      anunciador.announce(n === 1 ? '1 libro encontrado' : `${n} libros encontrados`, 'polite');
    });
  }
```

```ts
// catalogo-page.spec.ts
  it('anuncia el número de resultados al filtrar, no al llegar (módulo 59)', async () => {
    const anunciar = vi.spyOn(LiveAnnouncer.prototype, 'announce').mockResolvedValue();
    const { el, http, harness } = await abrir();
    expect(anunciar).not.toHaveBeenCalled(); // al llegar, el lector ya está leyendo la página
    escribir(el, 'dune');
    await harness.fixture.whenStable();
    await responder(http, '/api/v1/libros/', pagina([LIBROS_DE_PRUEBA[0], LIBROS_DE_PRUEBA[2]]));
    await harness.fixture.whenStable();
    expect(anunciar).toHaveBeenCalledWith('2 libros encontrados', 'polite');
  });
```

**5. Pestañas con `@angular/aria`** (`npm i @angular/aria`) en el detalle. Es la librería frente a lo propio: las `Pestanas` del módulo 42 cumplen el mismo *pattern*, pero `@angular/aria` lo mantiene el equipo de Angular, crea el contenido de cada panel solo al abrirlo (`ngTabContent`) y comparte modelo con el resto de *patterns* (menú, *listbox*, *tree*…) que la app vaya necesitando. La app se queda con una sola forma de hacer pestañas: el detalle pasa a `@angular/aria` y `shared/components/pestanas/` se borra, con su test de `ui.spec.ts`:

```ts
// features/catalogo/components/detalle-libro/detalle-libro.ts
import { DatePipe } from '@angular/common';
import { Component, computed, input, output, signal } from '@angular/core';
import { Tab, TabContent, TabList, TabPanel, Tabs } from '@angular/aria/tabs';
import { Tarjeta } from '../../../../shared/components/tarjeta/tarjeta';
import { LibroDetalle } from '../../interfaces/catalogo.models';

@Component({
  selector: 'app-detalle-libro',
  imports: [Tarjeta, Tabs, TabList, Tab, TabPanel, TabContent, DatePipe],
  templateUrl: './detalle-libro.html',
})
export class DetalleLibro {
  readonly libro = input.required<LibroDetalle>();
  readonly reservar = output<number>();
  protected readonly pestanas = [
    { valor: 'datos', titulo: 'Datos' },
    { valor: 'sinopsis', titulo: 'Sinopsis' },
  ];
  protected readonly pestana = signal('datos');
  protected readonly autores = computed(() =>
    this.libro()
      .autores.map((a) => `${a.nombre} ${a.apellidos ?? ''}`.trim())
      .join(', '),
  );
}
```

```html
<!-- features/catalogo/components/detalle-libro/detalle-libro.html -->
<app-tarjeta>
  <h1 tarjeta-titulo [style.view-transition-name]="'titulo-' + libro().id">
    {{ libro().titulo }}
  </h1>
  <!-- módulo 59: @angular/aria pone roles, aria-selected, aria-controls, flechas, Inicio/Fin y
       un solo Tab para la lista (roving tabindex). Nosotros, el HTML y el aspecto (Tailwind). -->
  <div ngTabs>
    <ul
      ngTabList
      [(selectedTab)]="pestana"
      aria-label="Información del libro"
      class="m-0 flex list-none gap-1 border-b border-borde p-0"
    >
      @for (p of pestanas; track p.valor) {
        <li
          ngTab
          [value]="p.valor"
          class="cursor-pointer rounded-t-lg px-4 py-2 aria-selected:bg-primario aria-selected:text-sobre-primario focus-visible:outline-2 focus-visible:outline-primario"
        >
          {{ p.titulo }}
        </li>
      }
    </ul>
    <div ngTabPanel value="datos" class="py-3">
      <ng-template ngTabContent>
        <p class="autores">{{ autores() }}</p>
        <p>ISBN {{ libro().isbn }} · {{ libro().publicado | date: 'yyyy' }}</p>
      </ng-template>
    </div>
    <div ngTabPanel value="sinopsis" class="py-3">
      <ng-template ngTabContent>
        <p>{{ libro().sinopsis || 'Sin sinopsis.' }}</p>
        @if (libro().paginas) {
          <p>{{ libro().paginas }} páginas</p>
        }
      </ng-template>
    </div>
  </div>
  <div tarjeta-acciones>
    <button type="button" (click)="reservar.emit(libro().id)">Reservar</button>
  </div>
</app-tarjeta>
```

```ts
// detalle-libro.spec.ts
  it('pestañas accesibles: roles, aria-selected y flechas del teclado (módulo 59)', async () => {
    const fixture = TestBed.createComponent(DetalleLibro);
    fixture.componentRef.setInput('libro', {
      id: 1,
      titulo: 'Dune',
      isbn: '9780441172719',
      publicado: '1965-08-01',
      sinopsis: 'Arrakis.',
      autores: [],
    });
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const pestanas = Array.from(el.querySelectorAll<HTMLElement>('[role=tab]'));
    expect(el.querySelector('[role=tablist]')).not.toBeNull();
    expect(pestanas.map((p) => p.getAttribute('aria-selected'))).toEqual(['true', 'false']);
    expect(pestanas.map((p) => p.tabIndex)).toEqual([0, -1]); // un solo Tab para toda la lista

    pestanas[0].focus();
    pestanas[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    await fixture.whenStable();
    expect(pestanas.map((p) => p.getAttribute('aria-selected'))).toEqual(['false', 'true']);
    const panel = el.querySelector(`#${pestanas[1].getAttribute('aria-controls')}`);
    expect(panel?.textContent).toContain('Arrakis.');
  });
```

> 🔎 **Salida real** de `comprobar-a11y.py` con todo lo anterior:
>
> ```
> /login → sin problemas
> /catalogo → sin problemas
> /catalogo/libros/9771 → sin problemas
> /catalogo/tabla → sin problemas
> /gastos/nuevo → sin problemas
> /gastos → sin problemas
> /prestamos → sin problemas
> /admin → sin problemas
> /catalogo (modo oscuro) → sin problemas
> /gastos/nuevo (modo oscuro) → sin problemas
> >
> Foco:
>   1er Tab en /gastos → a.saltar «Saltar al contenido»
>   Enter en el enlace → main#principal.mx-auto
>   tras navegar con el menú → main#principal.mx-auto
>   escribiendo en el buscador (cambia ?search=) → input | URL: /catalogo?search=dun
>   Guardar con el formulario vacío → input | aria-invalid: true | descrito por: El comercio es obligatorio
> ```

**6. i18n (en tu rama `i18n`).**

```bash
ng add @angular/localize          # polyfill + tipos; reinicia ng serve después
```

```json
// angular.json → projects.frontend
  "i18n": {
    "sourceLocale": "es",
    "locales": {
      "en": {
        "translation": "src/locale/messages.en.json"
      }
    }
  }
```

```jsonc
// angular.json → architect.build.options (además de lo que ya había)
"localize": true,                       // un build por idioma
"i18nMissingTranslation": "error",      // una traducción que falta rompe el build
"polyfills": ["@angular/localize/init"] // lo añade ng add

// angular.json → architect.build.configurations (junto a production y development)
"en": { "localize": ["en"] },
"es": { "localize": ["es"] }
```

```json
// angular.json → architect.serve.configurations
{
  "en": {
    "buildTarget": "frontend:build:development,en"
  }
}
```

Textos del *layout* con ids propios (`i18n="@@layout.catalogo"`, `i18n-aria-label` para los atributos):

```html
<!-- layout-privado.html (fragmento) -->
<mat-nav-list aria-label="Principal" i18n-aria-label="@@layout.navegacion">
  <a
    mat-list-item
    routerLink="/catalogo"
    routerLinkActive="activo"
    (click)="esMovil() && menu.close()"
    i18n="@@layout.catalogo"
    >Catálogo</a
  >
  <a
    mat-list-item
    routerLink="/prestamos"
    routerLinkActive="activo"
    [routerLinkActiveOptions]="{ exact: true }"
    (click)="esMovil() && menu.close()"
    i18n="@@layout.prestamos"
    >Mis préstamos</a
  >
  <a
    mat-list-item
    routerLink="/gastos"
    routerLinkActive="activo"
    [routerLinkActiveOptions]="{ exact: true }"
    (click)="esMovil() && menu.close()"
    i18n="@@layout.gastos"
    >Gastos</a
```

El contador, con plural ICU y un *pipe* dentro, y el anuncio con `$localize`:

```html
<!-- catalogo-page.html (fragmento) -->
<p class="contador">
  <!-- módulo 59: nada de concatenar "total + ' libros'": el plural va en un mensaje ICU -->
  @if (resultado.isLoading() && !resultado.hasValue()) {
    <ng-container i18n="@@comun.cargando">Cargando…</ng-container>
  } @else {
    <ng-container i18n="Contador de resultados@@catalogo.contador"
      >{total(), plural, =0 {Ningún libro} =1 {1 libro} other {{{ total() | number }} libros}}</ng-container
    >
  }
</p>
```

```ts
// catalogo-page.ts (constructor)
      // en TypeScript, $localize (con id) en vez de una cadena fija
      anunciador.announce(
        n === 1
          ? $localize`:@@catalogo.anuncioUno:1 libro encontrado`
          : $localize`:@@catalogo.anuncioVarios:${n}:total: libros encontrados`,
        'polite',
      );
```

```bash
ng extract-i18n --output-path src/locale --format json     # 29 mensajes → src/locale/messages.json
cp src/locale/messages.json src/locale/messages.en.json   # y se traduce
```

```json
// src/locale/messages.en.json
{
  "locale": "en",
  "translations": {
    "layout.saltar": "Skip to content",
    "layout.navegacion": "Main",
    "layout.catalogo": "Catalogue",
    "layout.prestamos": "My loans",
    "layout.gastos": "Expenses",
    "layout.admin": "Administration",
    "layout.abrirMenu": "Open menu",
    "app.nombre": "Library",
    "layout.salir": "Log out",
    "catalogo.titulo": "Catalogue",
    "catalogo.nuevo": "New book",
    "catalogo.sinPermiso": "Log in as a librarian to add books.",
    "catalogo.masOpciones": "More options",
    "catalogo.cambiarVista": " Change view ",
    "catalogo.vaciar": " Empty catalogue ",
    "catalogo.filtrosAvanzados": "Advanced filters",
    "catalogo.genero": "Genre",
    "catalogo.generoTodos": "All",
    "catalogo.error": "The catalogue could not be loaded.",
    "comun.reintentar": "Retry",
    "comun.cargando": "Loading…",
    "catalogo.contador": "{VAR_PLURAL, plural, =0 {No books} =1 {1 book} other {{INTERPOLATION} books}}",
    "catalogo.exportar": "Export CSV",
    "catalogo.verTarjetas": "Show cards",
    "catalogo.vistaCompacta": "Compact view",
    "catalogo.resultados": "Results",
    "catalogo.vacio": "No books match these filters.",
    "catalogo.anuncioUno": "1 book found",
    "catalogo.anuncioVarios": "{$total} books found"
  }
}
```

`core/locale.ts` no cambia en la rama: el `provideLocaleEs()` del módulo 44 ya deja el `LOCALE_ID` al CLI cuando hay *build* localizado (`$localize.locale`), y el formato `dd/MM/yyyy` solo para el español.

```bash
ng build                          # dist/frontend/browser/es/ y dist/frontend/browser/en/
ng serve --configuration=en       # para ver el inglés en desarrollo
```

> 🔎 **Salida real** (Playwright contra `ng serve` en :4200 y `ng serve --configuration=en` en :4300):
>
> ```
> http://localhost:4200 | lang: es | h1: Catálogo | contador: 25.001 libros | menú: Catálogo / Mis préstamos / Gastos / Administración | salir: Salir | fecha tarjeta: Publicado: 23 de octubre de 1990
>    sin resultados → Ningún libro
> http://localhost:4300 | lang: en | h1: Catalogue | contador: 25,001 books | menú: Catalogue / My loans / Expenses / Administration | salir: Log out | fecha tarjeta: Publicado: October 23, 1990
>    sin resultados → No books
> ```
>
> "Publicado:" sigue en español porque la tarjeta no estaba en el alcance del ejercicio: es exactamente lo que `"i18nMissingTranslation": "error"` **no** detecta (un texto sin `i18n` no es una traducción que falte, es un texto que nadie marcó). Con un `provideLocaleEs()` que fijara `LOCALE_ID: 'es'` siempre, la fecha inglesa saldría "23 de octubre de 1990". Y en el *backend*, los títulos de error y los *validators* propios van con `gettext` (§12): `prestamos/tests/test_i18n.py::test_errores_de_la_api_en_el_idioma_del_frontend` lo comprueba.

Tests: 151 en verde en el *frontend* (+1: entran el anuncio y las pestañas de `@angular/aria` por teclado, y sale el de las `Pestanas` del 42, que se borran) y 300 en el *backend*.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cómo se animan hoy en Angular los elementos que entran y salen del DOM? ¿Qué pasa con `@angular/animations`?
2. Nombra cinco reglas básicas de accesibilidad web.
3. ¿Qué problema de accesibilidad tienen las SPAs al navegar y cómo lo resuelves?
4. ¿Qué aporta `@angular/aria`?
5. ¿Diferencias entre la i18n oficial de Angular y una librería como Transloco?
6. ¿Cómo traducirías un texto con plural?
