# 43 · Directives

> **Objetivo:** crear *directives* propias para **reutilizar comportamiento** sin repetir código: *attribute directives* (añaden comportamiento a un elemento), *structural directives* (deciden qué se crea) y *host directives* (componer comportamiento en components).
>
> **Documentación oficial:** [Directives](https://angular.dev/guide/directives) · [Attribute directives](https://angular.dev/guide/directives/attribute-directives) · [Structural directives](https://angular.dev/guide/directives/structural-directives) · [Directive composition API](https://angular.dev/guide/directives/directive-composition-api)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 40: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En Gastos hay comportamientos que se repiten por todas partes, **pegados a elementos que ya existen**:

1. El primer campo de cada formulario (login, nuevo movimiento, nueva categoría) debe tener el foco al abrirse.
2. Los menús se cierran al hacer clic fuera de ellos.
3. El botón "Borrar" solo existe si eres administrador del hogar.

Con lo que sabes del módulo 40, tienes dos malas opciones. **Copiar** el mismo `afterNextRender(() => input.focus())` en cada component, o **envolver** cada `<input>` en un component propio (`<app-input-con-foco>`), que te obliga a reenviar a mano `type`, `placeholder`, `required`, `(input)`… para algo que el `<input>` ya sabía hacer.

La salida es la ***directive***: **comportamiento reutilizable que se engancha a un elemento existente, sin template propio**. `<input appAutofocus>` sigue siendo el `<input>` de siempre, ahora con autofocus. Y para el caso 3, una *structural directive* decide si el botón se crea o no.

### La idea en una imagen

![Component, attribute directive y structural directive](img/43-tipos.svg)

- Un **component** es una directive **con template**: crea su propio DOM dentro de su *host element*.
- Una ***attribute directive*** no crea nada: **modifica el elemento** donde la pones (attributes, clases, *events*, llamar a `focus()`). Se escribe como un atributo: `<input appAutofocus>`.
- Una ***structural directive*** decide **si el elemento existe, y cuántas veces**. Se escribe con asterisco: `*appSiPermiso`. `@if` y `@for` hacen hoy lo mismo para los casos comunes; antes eran `*ngIf` y `*ngFor`.
- Las ***host directives*** son la cuarta pieza: un component que **compone** directives (las lleva puestas siempre) en lugar de heredar de una clase base (*composition over inheritance*).

La analogía: un component es un electrodoméstico nuevo. Una directive es un **accesorio** que acoplas a uno que ya tienes: la batidora sigue siendo la batidora, ahora con varillas.

¿Y qué significa el asterisco? Es azúcar sintáctico:

![Qué hay detrás del asterisco: ng-template, TemplateRef y ViewContainerRef](img/43-asterisco.svg)

Es la misma idea del `ng-template` del módulo 42: la directive recibe el **molde** (`TemplateRef`) y el **sitio** (`ViewContainerRef`), y decide cuándo estamparlo (`createEmbeddedView`) o quitarlo (`clear`).

| | Component | *Attribute directive* | *Structural directive* |
|---|---|---|---|
| Decorator | `@Component` | `@Directive` | `@Directive` |
| ¿Template propio? | Sí | No | No: recibe el del elemento |
| Selector típico | `app-importe` (etiqueta) | `[appAutofocus]` (atributo) | `[appSiPermiso]`, usado con `*` |
| Qué inyecta para trabajar | Lo que necesite | `ElementRef` (el elemento) | `TemplateRef` + `ViewContainerRef` |
| Ejemplos ya hechos | `<mat-card>` (Material) | `RouterLinkActive`, `NgOptimizedImage` | `NgTemplateOutlet`, `*cdkVirtualFor` |

### Pruébalo: una de cada

Una *attribute directive* que marca los importes negativos y una *structural directive* que repite su elemento N veces.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/directivas.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/directivas.spec.ts con el código de abajo
ng test --watch=false --include=src/app/directivas.spec.ts --reporters=verbose
```

```ts
// src/app/directivas.spec.ts
import { Component, Directive, effect, inject, input, signal, TemplateRef, ViewContainerRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';

// Attribute directive: se engancha a un elemento que ya existe y le pone una clase
@Directive({ selector: '[appNegativo]', host: { '[class.negativo]': 'importe() < 0' } })
class Negativo {
  readonly importe = input.required<number>({ alias: 'appNegativo' });
}

// Structural directive: recibe un molde (TemplateRef) y un sitio (ViewContainerRef)
@Directive({ selector: '[appRepetir]' })
class Repetir {
  readonly veces = input.required<number>({ alias: 'appRepetir' });
  private readonly molde = inject(TemplateRef);
  private readonly sitio = inject(ViewContainerRef);

  constructor() {
    effect(() => {
      this.sitio.clear();
      for (let i = 0; i < this.veces(); i++) this.sitio.createEmbeddedView(this.molde);
    });
  }
}

@Component({
  imports: [Negativo, Repetir],
  template: `
    <span [appNegativo]="-45">Luz</span>
    <span [appNegativo]="1800">Nómina</span>
    <i *appRepetir="estrellas()">⭐</i>
  `,
})
class Demo {
  readonly estrellas = signal(2);
}

it('attribute y structural directives', async () => {
  const fixture = TestBed.createComponent(Demo);
  await fixture.whenStable();
  const el: HTMLElement = fixture.nativeElement;
  for (const s of el.querySelectorAll('span')) console.log(s.textContent, '→ class:', `"${s.className}"`);
  console.log('estrellas:', el.querySelectorAll('i').length);

  fixture.componentInstance.estrellas.set(4);
  await fixture.whenStable();
  console.log('estrellas:', el.querySelectorAll('i').length);
});
```

```text
Luz → class: "negativo"
Nómina → class: ""
estrellas: 2
estrellas: 4
```

Lo que tienes que ver:

- `Negativo` **no añade ningún nodo**: el `<span>` es el mismo, con una clase más. Eso es una *attribute directive*.
- `Repetir` crea el `<i>` tantas veces como diga su input, y **reacciona** al cambiar el signal (de 2 a 4): el `effect` vuelve a estampar el molde. Eso es una *structural directive*: casi un `@for` hecho a mano.
- Quita `Negativo` de `imports`: **no compila** (`NG8002: Can't bind to 'appNegativo'`). Quita `Repetir`: **compila**, pero sale `estrellas: 0` y solo un aviso `NG0303` en consola, porque el `<ng-template>` del asterisco se queda sin nadie que lo use. Revisa siempre los `imports`.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `@Directive` con selector de atributo | Reutilizar comportamiento sin envolver el elemento | Copias el mismo código en cada component, o un *wrapper component* que tapa el elemento nativo |
| `inject(ElementRef)` | Acceder al elemento donde está la directive | `document.querySelector`: frágil y encuentra el elemento equivocado si hay dos |
| `host: { … }` | Clases, attributes y *listeners* sobre ese elemento | `addEventListener` sin quitar: *memory leak* (módulo 48) |
| `input()` con `alias` igual al selector | Escribir `[appAutofocus]="expr"` | Necesitas un segundo atributo para pasarle el valor |
| `TemplateRef` + `ViewContainerRef` | Que una *structural directive* cree o quite el contenido | No puede decidir nada: solo tiene un molde sin sitio |
| `ngTemplateContextGuard` | Tipar las variables `let-` del template | `let-x` es `any`: errores que el compilador no ve |
| `hostDirectives` | Componer comportamiento en un component | Herencia de una clase base: rígida y solo de una |

### Dónde lo verás en Gastos

Gastos no define directives propias: le bastan las de Angular, el CDK y Material. Las verás constantemente:

- ***Attribute directives*** en el menú lateral (`core/layout/shell/shell.ts`, módulo 80): `routerLinkActive` añade una clase al enlace de la página en la que estás. En la campana (`core/notificaciones/campana/campana.ts`, módulo 81), `matTooltip` muestra la ayuda al pasar el ratón.
- **Foco al abrir un diálogo** (`shared/components/confirmar/confirmar.ts`, módulo 80): `cdkFocusInitial` pone el foco en el botón de confirmar; es un `appAutofocus` ya hecho.
- **Una *structural directive*** en la lista de movimientos (`features/movimientos/pages/movimientos/movimientos.ts`, módulo 80): `*cdkVirtualFor` crea solo las filas visibles (*virtual scroll*, módulo 55).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "¿qué diferencia hay entre un component, una attribute directive y una structural directive?"</summary>

El component es una directive con template: crea su propio DOM. La *attribute directive* modifica el elemento al que se aplica (clases, attributes, *events*). La *structural directive* decide si su elemento se crea y cuántas veces, a partir de un `TemplateRef` y un `ViewContainerRef`; se usa con `*`.
</details>

<details>
<summary>2. Quieres que todos los botones "Guardar" muestren un spinner mientras se guarda. ¿Component <code>&lt;app-boton-guardar&gt;</code> o directive <code>button[appCargando]</code>?</summary>

Directive. El `<button>` nativo ya hace casi todo (foco, teclado, `type="submit"`, `disabled`, accesibilidad). Una directive le añade el spinner y el `disabled` sin taparlo; un component te obligaría a reenviar todos sus attributes y *events*.
</details>

<details>
<summary>3. ¿Qué escribe Angular de verdad cuando pones <code>&lt;li *appRepetir="3"&gt;</code>?</summary>

`<ng-template [appRepetir]="3"><li>…</li></ng-template>`. El `<li>` pasa a ser un molde que no se pinta; la directive lo recibe como `TemplateRef` y lo estampa en su `ViewContainerRef` las veces que quiera.
</details>

<details>
<summary>4. Ocultas el botón "Borrar" con <code>*appSiPermiso</code>. ¿Ya está protegido el borrado?</summary>

No. Es **experiencia de usuario**: cualquiera puede llamar a la API con `curl`. La protección real está en los *permissions* del backend (módulo 36). La directive solo evita enseñar un botón que daría error.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: los tipos (§1), cuatro *attribute directives* útiles (§2), las *structural directives* y su *context* tipado (§3), las *host directives* (§4) y las *built-in directives* que siguen valiendo la pena (§5).

---

## 1. Qué es una directive

Un component es una directive **con template**. Una directive sin template **se engancha a un elemento existente** y le añade comportamiento: *attributes*, clases, *events*, o decide si se crea.

| Tipo | Ejemplo *built-in* | Ejemplo propio |
|---|---|---|
| *Attribute* | `RouterLinkActive`, `NgOptimizedImage` | `appAutofocus`, `appClickFuera`, `appResaltar`, `appRequierePermiso` (deshabilitar) |
| *Structural* | `*ngTemplateOutlet`, `*cdkVirtualFor` | `*appSiPermiso`, `*appRepetir` |

## 2. *Attribute directives*

### Autofocus

```bash
ng g d shared/directives/autofocus
```

```ts
import { afterNextRender, Directive, ElementRef, inject, input } from '@angular/core';

@Directive({
  selector: '[appAutofocus]',
})
export class Autofocus {
  readonly activo = input(true, { alias: 'appAutofocus', transform: (v: boolean | '') => v !== false });
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);

  constructor() {
    afterNextRender(() => {
      if (this.activo()) this.el.nativeElement.focus();
    });
  }
}
```

```html
<input appAutofocus />
<input [appAutofocus]="esNuevo()" />
```

- El `selector` entre corchetes (`[appAutofocus]`) es un selector de **atributo** (*attribute selector*).
- Un input con el mismo nombre que el selector (vía `alias`) permite `[appAutofocus]="expr"`.
- El `transform`: `<input appAutofocus />` (el atributo sin valor) le pasa al input la cadena vacía `''`, no `true`. El `transform` convierte `''` en `true`, para que el atributo a secas active el foco y solo `[appAutofocus]="false"` lo desactive.
- `afterNextRender`: el elemento ya está en el DOM (y no se ejecuta en SSR, *Server-Side Rendering*).

### Clic fuera (para cerrar menús)

```ts
@Directive({
  selector: '[appClickFuera]',
  host: { '(document:click)': 'alHacerClic($event)' },
})
export class ClickFuera {
  readonly appClickFuera = output<void>();
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);

  protected alHacerClic(evento: MouseEvent) {
    if (!this.el.nativeElement.contains(evento.target as Node)) {
      this.appClickFuera.emit();
    }
  }
}
```

```html
<div class="menu" (appClickFuera)="abierto.set(false)">…</div>
```

- `(document:click)` escucha el *event* en `document`, no en el elemento; también existen `window:` y `body:`.
- El output se llama como el selector: `(appClickFuera)` aplica la *directive* y escucha su *event* a la vez.

El *listener* en `document` declarado en `host` se elimina solo al destruir el elemento (sin *memory leaks*, módulo 48).

### Resaltar coincidencias de búsqueda

El catálogo filtra **sin acentos ni mayúsculas** (módulo 41), así que la marca tiene que hacer lo mismo: buscar "garcia" debe marcar "García". `coincidencias()` busca en el texto normalizado y traduce las posiciones al texto original; después, cada trozo se escapa por separado y el único HTML nuestro es `<mark>`:

```ts
// shared/directives/resaltar.ts
import { computed, Directive, input } from '@angular/core';

const DIACRITICOS = /\p{Diacritic}/gu;

function escaparHtml(s: string): string {
  return s.replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!,
  );
}

/** Rangos [inicio, fin) del texto ORIGINAL donde aparece el término, sin mirar acentos ni
 * mayúsculas: "garcia" marca "García" (igual que filtra el catálogo). */
export function coincidencias(texto: string, termino: string): [number, number][] {
  const buscar = termino.normalize('NFD').replace(DIACRITICOS, '').toLowerCase();
  if (!buscar) return [];
  let normalizado = '';
  const origen: number[] = []; // posición en `texto` de cada carácter de `normalizado`
  for (let i = 0; i < texto.length; i++) {
    for (const c of texto[i].normalize('NFD').replace(DIACRITICOS, '').toLowerCase()) {
      normalizado += c;
      origen.push(i);
    }
  }
  const rangos: [number, number][] = [];
  for (let i = normalizado.indexOf(buscar); i !== -1; i = normalizado.indexOf(buscar, i + 1)) {
    rangos.push([origen[i], origen[i + buscar.length - 1] + 1]);
    i += buscar.length - 1; // sin solapes
  }
  return rangos;
}

@Directive({
  selector: '[appResaltar]',
  host: { '[innerHTML]': 'html()' },
})
export class Resaltar {
  readonly texto = input.required<string>({ alias: 'appResaltar' });
  readonly termino = input('');

  protected readonly html = computed(() => {
    const texto = this.texto();
    let html = '';
    let desde = 0;
    for (const [inicio, fin] of coincidencias(texto, this.termino().trim())) {
      // 🔐 todo lo que viene del usuario se escapa; solo <mark> es nuestro
      html +=
        escaparHtml(texto.slice(desde, inicio)) +
        `<mark>${escaparHtml(texto.slice(inicio, fin))}</mark>`;
      desde = fin;
    }
    return html + escaparHtml(texto.slice(desde));
  });
}
```

```html
<span [appResaltar]="libro.titulo" [termino]="busqueda()"></span>
```

> 🔐 Al usar `innerHTML` con texto del usuario, **escapa** todo lo que no es tu marcado. Por eso se busca en el texto original y se escapa trozo a trozo: buscar sobre el texto ya escapado parece más corto, pero el término puede caer dentro de una entidad (buscar "amp" en `&amp;`) y romper el HTML. Angular además sanea (*sanitization*) `innerHTML` (quita `<script>`, `onerror`…), pero no confíes solo en eso (módulo 60).

### Deshabilitar según *permissions*

```ts
@Directive({
  selector: 'button[appRequierePermiso]',   // en un <a>, disabled no hace nada: se puede seguir pulsando
  host: {
    '[attr.disabled]': 'permitido() ? null : ""',   // null quita el atributo; "" lo pone vacío (disabled=""), activo para HTML
    '[attr.aria-disabled]': '!permitido()',
    '[attr.title]': 'permitido() ? null : "No tienes permiso para esta acción"',
  },
})
export class RequierePermiso {
  readonly permiso = input.required<string>({ alias: 'appRequierePermiso' });
  private readonly auth = inject(AuthStore);
  protected readonly permitido = computed(() => this.auth.tienePermiso(this.permiso()));
}
```

```html
<button type="button" appRequierePermiso="catalogo.add_libro" (click)="nuevo()">Nuevo libro</button>
```

Solo para `<button>`: un enlace no tiene `disabled` (con el atributo puesto se sigue pudiendo pulsar y navegar). Un enlace que el usuario no puede usar se oculta con `*appSiPermiso` (§3).

> Recuerda: esto es **experiencia de usuario**. La seguridad real está en la API (módulo 36).

## 3. *Structural directives*

Una *structural directive* recibe un `TemplateRef` (el contenido) y un `ViewContainerRef` (dónde ponerlo) y decide **si y cuántas veces** lo crea. El asterisco es azúcar sintáctico (*syntactic sugar*):

```html
<div *appSiPermiso="'catalogo.delete_libro'">…</div>
<!-- equivale a -->
<ng-template [appSiPermiso]="'catalogo.delete_libro'"><div>…</div></ng-template>
```

```ts
@Directive({
  selector: '[appSiPermiso]',
})
export class SiPermiso {
  readonly permiso = input.required<string>({ alias: 'appSiPermiso' });
  readonly sino = input<TemplateRef<unknown> | null>(null, { alias: 'appSiPermisoElse' });

  private readonly plantilla = inject(TemplateRef);
  private readonly vcr = inject(ViewContainerRef);
  private readonly auth = inject(AuthStore);

  constructor() {
    effect(() => {
      const permitido = this.auth.tienePermiso(this.permiso());
      this.vcr.clear();
      if (permitido) {
        this.vcr.createEmbeddedView(this.plantilla);
      } else if (this.sino()) {
        this.vcr.createEmbeddedView(this.sino()!);
      }
    });
  }
}
```

```html
<button *appSiPermiso="'catalogo.delete_libro'; else sinPermiso" type="button">Borrar</button>
<ng-template #sinPermiso><small>Solo los administradores del hogar pueden borrar.</small></ng-template>
```

- `; else x` se traduce al input `appSiPermisoElse`: cada `clave valor` tras el `;` se convierte en un input llamado selector + Clave. Sin azúcar, lo de arriba es:

  ```html
  <ng-template [appSiPermiso]="'catalogo.delete_libro'" [appSiPermisoElse]="sinPermiso">
    <button type="button">Borrar</button>
  </ng-template>
  ```
- Aquí `effect` está bien usado: **sincroniza el DOM** con el *state* (es exactamente para lo que sirve).
- Con el *built-in control flow* (`@if`) ya no necesitas *structural directives* para casi nada: `@if (auth.tienePermiso('…'))` hace lo mismo. Las *structural directives* propias tienen sentido cuando encapsulan una lógica que repites mucho, o cuando necesitas un *context* tipado.

### *Context* tipado

Una *directive* que pinta su plantilla solo cuando hay valor, y le pasa ese valor ya sin `null`:

```ts
interface ContextoCarga<T> {
  $implicit: T;        // lo que recibe un `let-x` sin "="
  appCargado: T;       // lo que recibe `as x` (la clave con el nombre del selector)
}

@Directive({ selector: '[appCargado]' })
export class Cargado<T> {
  readonly valor = input.required<T | null | undefined>({ alias: 'appCargado' });
  private readonly plantilla = inject<TemplateRef<ContextoCarga<T>>>(TemplateRef);
  private readonly vcr = inject(ViewContainerRef);

  constructor() {
    effect(() => {
      this.vcr.clear();
      const v = this.valor();
      if (v != null) {
        this.vcr.createEmbeddedView(this.plantilla, { $implicit: v, appCargado: v });   // 2.º argumento: el context
      }
    });
  }

  static ngTemplateContextGuard<T>(_dir: Cargado<T>, ctx: unknown): ctx is ContextoCarga<T> {
    return true;                       // le dice al compilador el tipo de `let-x` en la plantilla
  }
}
```

```html
<p *appCargado="libro(); let l">{{ l.titulo }}</p>
<!-- sin el azúcar del asterisco, es lo mismo que: -->
<ng-template [appCargado]="libro()" let-l><p>{{ l.titulo }}</p></ng-template>
```

- El segundo argumento de `createEmbeddedView` es el ***context***: las variables que la plantilla puede declarar. `$implicit` es el valor que recibe un `let-x` sin `="…"`; la clave `appCargado` (la del selector) es la que recibiría `*appCargado="libro() as l"`.
- Sin `ngTemplateContextGuard`, `l` es `any` y `{{ l.tituloo }}` compila. Con él, el compilador sabe que `l` es un `Libro` y lo rechaza: `Property 'tituloo' does not exist on type 'Libro'` (comprobado).
- En el módulo 47 le pasarás el valor de un *resource* (`libroResource.value()`).

## 4. *Host directives*: componer comportamiento

En vez de *inheritance* (herencia), Angular permite **aplicar *directives* a un component desde su definición** (*directive composition API*):

```ts
@Component({
  selector: 'app-boton-menu',
  hostDirectives: [
    { directive: ClickFuera, outputs: ['appClickFuera: clickFuera'] },
    { directive: Tooltip, inputs: ['appTooltip: ayuda'] },   // Tooltip: la escribirás en el ejercicio 5
  ],
  templateUrl: './boton-menu.html',
})
export class BotonMenu {}
```

```html
<app-boton-menu ayuda="Más opciones" (clickFuera)="cerrar()" />
```

Cada entrada es `'nombre en la directive: nombre que expone el component'`. Angular crea una instancia de `ClickFuera` sobre el *host element* de `<app-boton-menu>`, como si hubieras escrito `<app-boton-menu appClickFuera>`, pero sin que quien usa el component tenga que acordarse.

- Los inputs/outputs de la directive **no se exponen** salvo que los declares en `inputs`/`outputs`.

  > 🔎 **Comprobado:** si olvidas declarar el output y escribes `(appClickFuera)="…"` en el component, **compila sin error**: Angular lo trata como un *DOM event* normal que nunca llega. Los inputs no declarados sí dan error de compilación; los outputs no. Revisa siempre `outputs` en `hostDirectives`.
- El component puede inyectar la directive (`inject(Tooltip)`) para coordinarse con ella.
- Ideal para comportamientos transversales (*cross-cutting*: foco, tooltips, accesibilidad, arrastre) sin *inheritance*. `@angular/aria` y el CDK usan este *pattern*.

## 5. *Built-in directives* que siguen siendo útiles

| Directive | Para qué |
|---|---|
| `RouterLink`, `RouterLinkActive` | Navegación (módulo 50) |
| `NgOptimizedImage` (`ngSrc`) | Imágenes optimizadas (módulo 57) |
| `NgTemplateOutlet`, `NgComponentOutlet` | *Templates* y *dynamic components* (módulo 42) |
| `FormField`, `FormControl`, `NgModel` | *Forms* (módulo 53) |
| `NgClass`, `NgStyle` | Ya innecesarias: `[class]` y `[style]` aceptan objetos |
| `NgIf`, `NgFor`, `NgSwitch` | *Deprecated*: `@if`, `@for`, `@switch` |

---

## ❌ Errores típicos

- Manipular el DOM con `document.querySelector` en vez de `ElementRef` dentro de la directive.
- `innerHTML` con contenido del usuario sin escapar.
- Usar una directive para ocultar algo "por seguridad".
- *Structural directives* para lo que hace `@if`.
- *Inheritance* de components para compartir comportamiento en vez de *host directives*.
- *Listeners* globales con `addEventListener` sin eliminarlos (usa `host`).

---

## 🏋️ Ejercicio

1. Crea `Autofocus` y úsala en el campo de búsqueda y en el primer campo del formulario de alta.
2. Crea `ClickFuera` y úsala en un menú desplegable.
3. Crea `Resaltar` y aplícala a los títulos del catálogo según la búsqueda.
4. Crea `SiPermiso` con `else` y `RequierePermiso` (deshabilitar) usando un `AuthStore` simulado.
5. Crea un component `BotonMenu` que componga `ClickFuera` y un `Tooltip` propio con `hostDirectives`.

<details>
<summary>Solución</summary>

Las *directives* genéricas van en `shared/directives/`. Las de permisos dependen del `AuthStore`, así que van con él, en `core/auth/permisos/`: `shared/` no puede importar `core/` (§2 del módulo 40). El `AuthStore` simulado, en `core/auth/` (el de verdad llega en el módulo 51):

```ts
// core/auth/auth-store.ts
import { computed, Service, signal } from '@angular/core';

/** Simulado hasta el módulo 51: guarda los permisos del usuario en una signal. */
@Service()
export class AuthStore {
  private readonly _permisos = signal<ReadonlySet<string>>(new Set());
  readonly permisos = this._permisos.asReadonly();
  readonly autenticado = computed(() => this._permisos().size > 0);

  iniciarSesion(permisos: string[]): void {
    this._permisos.set(new Set(permisos));
  }

  cerrarSesion(): void {
    this._permisos.set(new Set());
  }

  tienePermiso(permiso: string): boolean {
    return this._permisos().has(permiso); // lee una signal: quien lo llame en un computed reacciona
  }
}
```

**1. `Autofocus`**, la del §2. Se usa en el buscador de `FiltrosLibros` (`<input #campo appAutofocus type="search" …>`) y en el primer campo de un alta provisional, que el módulo 53 convertirá en un formulario de verdad. El alta es un *presentational component*: la página solo lo enseña a quien puede dar de alta libros (con `*appSiPermiso`, ejercicio 4) y él avisa al cancelar:

```ts
// features/catalogo/components/alta-libro/alta-libro.ts
import { Component, output } from '@angular/core';
import { Autofocus } from '../../../../shared/directives/autofocus';

/**
 * Esqueleto del alta: el formulario de verdad (Signal Forms) llega en el módulo 53.
 * Presentational: la página solo lo muestra a quien puede dar de alta libros.
 */
@Component({
  selector: 'app-alta-libro',
  imports: [Autofocus],
  templateUrl: './alta-libro.html',
})
export class AltaLibro {
  readonly cerrar = output<void>();
}
```

```html
<!-- features/catalogo/components/alta-libro/alta-libro.html -->
<form (submit)="$event.preventDefault()">
  <label>Título <input name="titulo" appAutofocus /></label>
  <label>ISBN <input name="isbn" /></label>
  <button type="submit">Guardar</button>
  <button type="button" (click)="cerrar.emit()">Cancelar</button>
</form>
```

**2. `ClickFuera`**, la del §2, sin cambios.

**3. `Resaltar`**: es la del §2, en `shared/directives/resaltar.ts`. Para usarla, `LibroCard` gana un input `termino` (`<h3 [appResaltar]="libro().titulo" [termino]="termino()"></h3>`). `ListaLibros` lo pasa, y `CatalogoPage` le da `filtros().texto`.

**4. Permisos.** `RequierePermiso` y `SiPermiso` son las del §2 y §3 con el `AuthStore` de arriba, en `core/auth/permisos/`. En `CatalogoPage`:

```html
<button *appSiPermiso="'catalogo.add_libro'; else sinPermiso" type="button" (click)="alta.set(true)">
  Nuevo libro
</button>
<ng-template #sinPermiso>
  <small>Inicia sesión como bibliotecario para dar de alta libros.</small>
</ng-template>
```

En `App`, un botón "Entrar como bibliotecario" llama a `auth.iniciarSesion([...])` para probarlo en el navegador.

**5. `BotonMenu` con `hostDirectives`.** El `Tooltip` propio funciona con ratón **y** teclado y no deja la burbuja huérfana en el `<body>` al destruirse:

```ts
// shared/directives/tooltip.ts
import { DestroyRef, Directive, ElementRef, inject, input } from '@angular/core';

let siguienteId = 0;

/** Tooltip accesible: aparece con el ratón Y con el teclado (foco), y lo anuncia aria-describedby. */
@Directive({
  selector: '[appTooltip]',
  host: {
    '(mouseenter)': 'mostrar()',
    '(focusin)': 'mostrar()',
    '(mouseleave)': 'ocultar()',
    '(focusout)': 'ocultar()',
    '(keydown.escape)': 'ocultar()',
    // la burbuja va en position: fixed con la posición del momento: al hacer scroll se quedaría atrás
    '(window:scroll)': 'ocultar()',
  },
})
export class Tooltip {
  readonly texto = input.required<string>({ alias: 'appTooltip' });
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly id = `tooltip-${++siguienteId}`;
  private burbuja: HTMLElement | null = null;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.ocultar()); // que no quede huérfano en el body
  }

  protected mostrar(): void {
    if (this.burbuja || !this.texto()) return;
    const burbuja = document.createElement('div');
    burbuja.id = this.id;
    burbuja.setAttribute('role', 'tooltip'); // el atributo: burbuja.role no existe en todos los navegadores
    burbuja.className = 'tooltip';
    burbuja.textContent = this.texto(); // textContent: nunca HTML del usuario
    const caja = this.el.nativeElement.getBoundingClientRect();
    burbuja.style.cssText = `position:fixed;top:${caja.bottom + 4}px;left:${caja.left}px`;
    document.body.appendChild(burbuja);
    this.el.nativeElement.setAttribute('aria-describedby', this.id);
    this.burbuja = burbuja;
  }

  protected ocultar(): void {
    this.burbuja?.remove();
    this.burbuja = null;
    this.el.nativeElement.removeAttribute('aria-describedby');
  }
}
```

```ts
// shared/components/boton-menu/boton-menu.ts
import { Component, inject, signal } from '@angular/core';
import { ClickFuera } from '../../directives/click-fuera';
import { Tooltip } from '../../directives/tooltip';

/** Botón con menú desplegable que COMPONE dos directivas en vez de heredar de ellas. */
@Component({
  selector: 'app-boton-menu',
  hostDirectives: [
    { directive: ClickFuera, outputs: ['appClickFuera: clickFuera'] },
    { directive: Tooltip, inputs: ['appTooltip: ayuda'] },
  ],
  host: { '(keydown.escape)': 'abierto.set(false)' },
  templateUrl: './boton-menu.html',
})
export class BotonMenu {
  readonly abierto = signal(false);

  constructor() {
    // El componente inyecta la directiva que compone y se coordina con ella. subscribe() de un
    // output() se cancela solo al destruir el componente.
    inject(ClickFuera).appClickFuera.subscribe(() => this.abierto.set(false));
  }
}
```

```html
<!-- shared/components/boton-menu/boton-menu.html -->
<button type="button" [attr.aria-expanded]="abierto()" (click)="abierto.set(!abierto())">⋯</button>
@if (abierto()) {
  <!-- el clic llega de los botones del menú (event delegation): con teclado ya funcionan -->
  <!-- eslint-disable-next-line @angular-eslint/template/click-events-have-key-events, @angular-eslint/template/interactive-supports-focus -->
  <div (click)="abierto.set(false)"><ng-content /></div>
}
```

El component **inyecta** la directive que compone (`inject(ClickFuera)`) y hace `subscribe()` a su output para cerrarse. Hacia fuera sigue exponiendo `(clickFuera)`.

Es un ***disclosure*** (un botón que muestra y oculta otros botones), no un menú: por eso lleva `aria-expanded` y **no** `role="menu"`/`role="menuitem"`. Esos *roles* le prometen al lector de pantalla flechas para moverse, `Escape` que devuelve el foco y *roving tabindex*; sin ellos, unos botones normales son más accesibles. Para un menú de verdad, `CdkMenu` (módulo 55) o `@angular/aria/menu` (módulo 59).

**Tests.** El *fixture* se añade al `document.body`, porque el foco y el "clic fuera" solo funcionan con el elemento dentro del documento:

```ts
// shared/directives/directivas.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { BotonMenu } from '../components/boton-menu/boton-menu';
import { Autofocus } from './autofocus';
import { ClickFuera } from './click-fuera';
import { coincidencias, Resaltar } from './resaltar';

async function pintar<T>(tipo: new () => T) {
  const fixture = TestBed.createComponent(tipo);
  document.body.appendChild(fixture.nativeElement); // foco y clics "fuera" necesitan estar en el DOM
  await fixture.whenStable();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

@Component({
  imports: [Autofocus],
  template: `<input id="a" [appAutofocus]="false" /><input id="b" appAutofocus />`,
})
class ConAutofocus {}

@Component({
  imports: [ClickFuera],
  template: `<div id="menu" (appClickFuera)="fuera.set(fuera() + 1)">
    <button id="dentro">x</button>
  </div>`,
})
class ConClickFuera {
  readonly fuera = signal(0);
}

@Component({
  imports: [Resaltar],
  template: `<h3 [appResaltar]="titulo()" [termino]="termino()"></h3>`,
})
class ConResaltar {
  readonly titulo = signal('García <b>Márquez</b>');
  readonly termino = signal('garcia');
}

@Component({
  imports: [BotonMenu],
  template: `<app-boton-menu ayuda="Más opciones"
    ><button id="opcion">Opción</button></app-boton-menu
  >`,
})
class ConBotonMenu {}

describe('Directivas', () => {
  it('Autofocus enfoca solo si está activa', async () => {
    const { el } = await pintar(ConAutofocus);
    expect(document.activeElement).toBe(el.querySelector('#b'));
  });

  it('ClickFuera avisa solo de los clics fuera', async () => {
    const { fixture, el } = await pintar(ConClickFuera);
    el.querySelector<HTMLButtonElement>('#dentro')!.click();
    expect(fixture.componentInstance.fuera()).toBe(0);
    document.body.click();
    expect(fixture.componentInstance.fuera()).toBe(1);
  });

  it('Resaltar marca sin acentos ni mayúsculas y ESCAPA el texto', async () => {
    const { fixture, el } = await pintar(ConResaltar);
    const h3 = el.querySelector('h3')!;
    expect(h3.innerHTML).toBe('<mark>García</mark> &lt;b&gt;Márquez&lt;/b&gt;');
    expect(h3.querySelector('b')).toBeNull(); // el <b> del título es texto, no HTML
    fixture.componentInstance.termino.set('MARQ');
    await fixture.whenStable();
    expect(h3.querySelector('mark')?.textContent).toBe('Márq');
  });

  it('coincidencias(): varias, sin solaparse, con caracteres compuestos', () => {
    expect(coincidencias('Dune, Hijos de Dune', 'dune')).toEqual([
      [0, 4],
      [15, 19],
    ]);
    expect(coincidencias('aaaa', 'aa')).toEqual([
      [0, 2],
      [2, 4],
    ]);
    expect(coincidencias('Ñandú', 'nandu')).toEqual([[0, 5]]);
    expect(coincidencias('Dune', '')).toEqual([]);
  });

  it('BotonMenu compone ClickFuera y Tooltip con hostDirectives', async () => {
    const { fixture, el } = await pintar(ConBotonMenu);
    const host = el.querySelector('app-boton-menu')!;
    const boton = host.querySelector('button')!;
    boton.click();
    await fixture.whenStable();
    expect(el.querySelector('#opcion')).not.toBeNull();
    document.body.click(); // ClickFuera → se cierra
    await fixture.whenStable();
    expect(el.querySelector('#opcion')).toBeNull();

    host.dispatchEvent(new FocusEvent('focusin')); // Tooltip, también con teclado
    const id = host.getAttribute('aria-describedby')!;
    expect(document.getElementById(id)?.textContent).toBe('Más opciones');
    expect(document.getElementById(id)?.getAttribute('role')).toBe('tooltip');
    window.dispatchEvent(new Event('scroll')); // la burbuja no se queda flotando al hacer scroll
    expect(document.getElementById(id)).toBeNull();
    host.dispatchEvent(new FocusEvent('focusin'));
    fixture.destroy();
    expect(document.getElementById(id)).toBeNull(); // DestroyRef lo quita del body
  });
});
```

Las de permisos se prueban en su carpeta:

```ts
// core/auth/permisos/permisos.spec.ts
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { AuthStore } from '../auth-store';
import { RequierePermiso } from './requiere-permiso';
import { SiPermiso } from './si-permiso';

@Component({
  imports: [SiPermiso, RequierePermiso],
  template: `
    <button id="borrar" *appSiPermiso="'catalogo.delete_libro'; else sinPermiso">Borrar</button>
    <ng-template #sinPermiso><small id="aviso">Sin permiso</small></ng-template>
    <button id="nuevo" appRequierePermiso="catalogo.add_libro">Nuevo</button>
  `,
})
class ConPermisos {}

describe('Directivas de permisos', () => {
  it('SiPermiso y RequierePermiso reaccionan al AuthStore', async () => {
    const fixture = TestBed.createComponent(ConPermisos);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('#borrar')).toBeNull();
    expect(el.querySelector('#aviso')).not.toBeNull();
    expect(el.querySelector<HTMLButtonElement>('#nuevo')!.disabled).toBe(true);

    TestBed.inject(AuthStore).iniciarSesion(['catalogo.delete_libro', 'catalogo.add_libro']);
    await fixture.whenStable();
    expect(el.querySelector('#borrar')).not.toBeNull();
    expect(el.querySelector('#aviso')).toBeNull();
    const nuevo = el.querySelector<HTMLButtonElement>('#nuevo')!;
    expect(nuevo.disabled).toBe(false);
    expect(nuevo.getAttribute('aria-disabled')).toBe('false');
  });
});
```

**`npm run lint`.** Las reglas de `angular-eslint` (módulo 40) revisan también los *templates*, y este módulo les da trabajo:

- `<h3 [appResaltar]="…"></h3>` está vacío para la regla `template/elements-content` (un encabezado sin texto es un problema de accesibilidad), pero el texto lo pone la *directive*. Se le dice en `eslint.config.js`, en el bloque de los `**/*.html`:

  ```js
  rules: {
    // un <h3>/<a> vacío está bien si su texto lo pone la directive appResaltar (módulo 43)
    '@angular-eslint/template/elements-content': ['error', { allowList: ['appResaltar'] }],
  },
  ```

- El `(click)` del `<div>` de `BotonMenu` lo marcan `click-events-have-key-events` e `interactive-supports-focus`. Aquí es *event delegation*: el clic llega de los `<button>` del menú, que ya funcionan con teclado. Se desactiva solo esa línea, con el motivo al lado (arriba, en `boton-menu.html`).
- `alias: 'appSiPermisoElse'` lo marca `no-input-rename`. Es la convención de la *microsyntax* (`; else x`), así que también se desactiva en esa línea:

  ```ts
  // eslint-disable-next-line @angular-eslint/no-input-rename -- el "else" de la microsyntax
  readonly sino = input<TemplateRef<unknown> | null>(null, { alias: 'appSiPermisoElse' });
  ```

```bash
ng test --watch=false     # 14 archivos, 33 tests
npm run lint              # All files pass linting.
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre component, *attribute directive* y *structural directive*?
2. ¿Qué significa el asterisco en `*appSiPermiso`?
3. ¿Cómo tiparías el *context* de una *structural directive*?
4. ¿Qué son las *host directives* y qué problema resuelven?
5. ¿Por qué ocultar un botón en el cliente no es una medida de seguridad?
