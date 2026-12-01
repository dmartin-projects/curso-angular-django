# 42 · Comunicación entre components y *content projection*

> **Objetivo:** saber cómo se pasan datos entre components (*parent* ↔ *child*, hermanos, lejanos) y cómo construir components **reutilizables y componibles** con *content projection* (`ng-content` con selectores), *templates* (`ng-template`, `ngTemplateOutlet`) y *dynamic components* (creados en *runtime*).
>
> **Documentación oficial:** [Inputs](https://angular.dev/guide/components/inputs) · [Outputs](https://angular.dev/guide/components/outputs) · [Content projection](https://angular.dev/guide/components/content-projection) · [ng-template](https://angular.dev/guide/templates/ng-template) · [Programmatically rendering components](https://angular.dev/guide/components/programmatic-rendering)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas los módulos 40 y 41: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla de movimientos de Gastos está hecha de piezas: unos filtros, la lista, un paginador. En la cabecera, lejos de todo eso, una campana con las notificaciones sin leer. Y para borrar, un diálogo de "¿Seguro?". Enseguida surgen tres preguntas:

1. **¿Cómo se entera la lista de que han cambiado los filtros?** Si cada pieza llama a la API por su cuenta, tienes tres *requests*, tres *states* que se desincronizan y components que no puedes reutilizar ni testear sin servidor.
2. **¿Cómo llega un dato a un component lejano?** Pasarlo de padre a hijo por cinco niveles (*prop drilling*) obliga a tocar cinco components que ni lo usan.
3. **¿Cómo haces una tarjeta o una lista reutilizable si cada pantalla quiere pintar algo distinto dentro?** Un `input()` por cada variante acaba en un component con veinte opciones.

Este módulo da una respuesta para cada una: **datos hacia abajo con `input()`, eventos hacia arriba con `output()`** y un *container* que manda (1); **un *service* con signals** para lo que comparten components lejanos (2); y ***content projection*** (`ng-content`, `ng-template`) para que el padre ponga el HTML dentro del hijo (3).

### La idea en una imagen: *data down, events up*

![Data down, events up: container, presentational components y un service compartido](img/42-arbol.svg)

- El ***container*** (o *smart component*; suele ser el component de una ruta) inyecta *services*, llama a la API y guarda el *state*. Tiene poco HTML.
- Los ***presentational components*** (o *dumb*) solo reciben datos por `input()`, pintan y avisan por `output()`. No saben de dónde vienen los datos, así que **se reutilizan y se testean con datos fijos**.
- `model()` es la combinación de los dos para un valor que el hijo también cambia: `[(pagina)]`.
- Lo que comparten components que no son padre e hijo vive en un ***service***: los dos hacen `inject()` y leen los mismos signals.

La analogía: una cocina de restaurante. El jefe de cocina (*container*) decide el menú y reparte los ingredientes (*inputs*); cada cocinero (*presentational*) prepara su plato y avisa "¡listo!" (*output*). La pizarra de pedidos de la pared (*service*) la ve todo el mundo, sin que nadie tenga que pasarla de mano en mano.

Para el tercer problema hay dos herramientas que se confunden mucho:

![ng-content frente a ng-template: quién crea el contenido](img/42-proyeccion.svg)

| | `ng-content` | `ng-template` + `ngTemplateOutlet` |
|---|---|---|
| Qué recibe el hijo | HTML ya creado por el padre | Un molde sin crear |
| Cuántas veces se pinta | Una | Cero, una o muchas |
| ¿Se crea si el hijo no lo muestra? | **Sí, siempre** | No |
| Recibe datos del hijo (*context*) | No | Sí: `let-libro` |
| Úsalo para… | Tarjetas, diálogos, *layouts*: "pon esto aquí" | Listas y tablas genéricas: "pinta cada fila así" |

### Pruébalo: un hijo que recibe, avisa… y una trampa

Un padre con un contador. El hijo recibe el número, avisa cuando pulsas "+1" y, si `mostrarExtra` es `true`, enseña lo que el padre le ha puesto dentro.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/comunicacion.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/comunicacion.spec.ts con el código de abajo
ng test --watch=false --include=src/app/comunicacion.spec.ts --reporters=verbose
```

```ts
// src/app/comunicacion.spec.ts
import { Component, input, output, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

@Component({ selector: 'app-aviso', template: `⚠️ aviso` })
class Aviso {
  constructor() { console.log('Aviso creado'); }
}

@Component({
  selector: 'app-contador',
  template: `
    <span>Recibo {{ valor() }}</span>
    <button (click)="sumar.emit(1)">+1</button>
    @if (mostrarExtra()) { <ng-content /> }
  `,
})
class Contador {
  readonly valor = input(0);            // data down: lo da el padre
  readonly mostrarExtra = input(false);
  readonly sumar = output<number>();    // events up: avisa al padre
}

@Component({
  imports: [Contador, Aviso],
  template: `
    <app-contador [valor]="total()" (sumar)="total.set(total() + $event)">
      <app-aviso />
    </app-contador>
  `,
})
class Padre {
  readonly total = signal(0);
}

it('data down, events up', async () => {
  const fixture = TestBed.createComponent(Padre);
  await fixture.whenStable();
  const el: HTMLElement = fixture.nativeElement;
  el.querySelector('button')!.click();
  el.querySelector('button')!.click();
  await fixture.whenStable();
  console.log('padre.total =', fixture.componentInstance.total(), '| hijo pinta:', el.querySelector('span')!.textContent);
  console.log('¿se ve el aviso?', el.textContent!.includes('aviso'));
});
```

```text
Aviso creado
padre.total = 2 | hijo pinta: Recibo 2
¿se ve el aviso? false
```

Lo que tienes que ver:

- **El hijo no cambia nada del padre.** Solo emite `sumar`; es el padre quien decide qué hacer (`total.set(...)`) y el nuevo valor baja otra vez por `[valor]`. Un único dueño del dato.
- **`Aviso creado` aparece aunque el aviso nunca se ve.** El contenido de `ng-content` lo crea el padre siempre; el `@if` del hijo solo decide si lo coloca. Si `Aviso` hiciera una *request* en su constructor, la haría igual.
- El arreglo: que el padre pase un `<ng-template>` y el hijo lo pinte con `ngTemplateOutlet` (§4). Cambian estas líneas:

  ```ts
  // Contador
  imports: [NgTemplateOutlet],                       // de '@angular/common'
  template: `… @if (mostrarExtra()) { <ng-container [ngTemplateOutlet]="extra() ?? null" /> }`,
  readonly extra = contentChild(TemplateRef);        // el <ng-template> que le pasa el padre
  // Padre, dentro de <app-contador>
  <ng-template><app-aviso /></ng-template>
  ```

  🔎 Comprobado: con `mostrarExtra` a `false`, `Aviso creado` ya no sale; al ponerlo a `true`, se crea y se ve.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `input()` | El padre da datos al hijo | El hijo los busca él mismo (otra *request*, otro *state*) |
| `output()` | El hijo avisa sin saber quién escucha | El hijo inyecta al padre o cambia un *state* ajeno: *coupling* |
| `model()` | Un valor que el hijo también cambia (`[(x)]`) | Un `input` + un `output` `xChange` escritos a mano |
| *Container* / *presentational* | Separar "de dónde salen los datos" de "cómo se pintan" | Components que llaman a la API: no se reutilizan ni se testean sin servidor |
| *Service* con signals | Compartir *state* entre components lejanos | *Prop drilling*: cinco niveles de `input`/`output` |
| `ng-content` (con `select`) | El padre pone HTML en huecos del hijo | Un `input` por cada variante de contenido |
| `ng-template` + `ngTemplateOutlet` | Contenido que el hijo crea cuando quiere, N veces y con *context* | Contenido creado aunque no se muestre; listas que no se pueden personalizar |
| `ngComponentOutlet` / `createComponent` | Pintar un component que no conoces hasta *runtime* | Un `@switch` gigante con todos los casos |

### Dónde lo verás en Gastos

- ***Container* y *presentational*** (`features/movimientos/pages/movimientos/movimientos.ts` y `features/movimientos/components/filtros-movimientos/filtros-movimientos.ts`, módulo 80): la página tiene los filtros en su *state* y pasa `[valor]="filtros()"`; los filtros solo emiten `(cambio)`. `FiltrosMovimientos` no sabe nada de HTTP.
- **Components lejanos** (`core/notificaciones/campana/campana.ts`, módulo 81): la campana vive en el `Shell` y no recibe ningún `input`; lee `noLeidas()` del `NotificacionesStore`, un *service* con signals.
- **Un component creado en *runtime*** (`shared/components/confirmar/confirmar.ts`, módulo 80): `MatDialog.open(DialogoConfirmar, { data })` crea el diálogo desde código, como `ViewContainerRef.createComponent` (§5).
- ***Content projection* de Material**: `<mat-card>` y `<mat-card-content>` en `features/hogares/pages/lista-hogares/lista-hogares.ts` (módulo 80) son `ng-content` con `select`, igual que la `Tarjeta` del §3.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "¿cómo comunicas dos components hermanos?"</summary>

A través de su padre común (uno emite un `output`, el padre actualiza su *state* y se lo pasa al otro por `input`) o, si están lejos o los comparten varias pantallas, con un *service* con signals que inyectan los dos. Nunca uno inyectando al otro.
</details>

<details>
<summary>2. Haces un <code>&lt;app-dialogo&gt;</code> que proyecta un formulario pesado con <code>ng-content</code> dentro de un <code>@if (abierto())</code>. ¿Cuándo se crea el formulario?</summary>

Al crear la página, aunque el diálogo esté cerrado: el contenido proyectado lo crea el padre siempre. Para crearlo solo al abrir, el padre debe pasar un `<ng-template>` y el diálogo instanciarlo con `ngTemplateOutlet` (o usar `@defer`, módulo 57).
</details>

<details>
<summary>3. Tu <code>ListaMovimientos</code> inyecta <code>HttpClient</code> y carga los datos ella misma. ¿Qué pierdes?</summary>

No puedes reutilizarla con otros datos (los del mes pasado, los de una búsqueda) y para testearla necesitas simular HTTP. Como *presentational*, recibiría `[movimientos]` y la probarías con un array fijo y un `setInput`.
</details>

<details>
<summary>4. Quieres una tabla genérica en la que cada pantalla decide cómo pintar su fila. ¿<code>ng-content</code> o <code>ng-template</code>?</summary>

`ng-template`: la tabla necesita pintar la fila **una vez por elemento** y pasarle **ese elemento** como *context* (`let-fila`). `ng-content` solo puede colocar una vez un contenido ya creado. Así funcionan `mat-table` y el *virtual scroll* del CDK (*Component Dev Kit*).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: el mapa de opciones (§1), *containers* y *presentational components* (§2), `ng-content` con `select` (§3), `ng-template` con *context* (§4), los *dynamic components* (§5) y los *compound components* (§6). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Mapa de opciones

| Relación | Mecanismo |
|---|---|
| Padre → hijo | `input()` |
| Hijo → padre | `output()` (o `model()` para *two-way binding*) |
| Padre llama a un método del hijo | `viewChild(Hijo)` → `this.hijo().metodo()` (con moderación) |
| Hermanos o components lejanos | ***Service* compartido con signals** (módulo 54) |
| Component padre ↔ hijos proyectados | `contentChildren`, o el hijo inyecta al padre (sección 6) |
| Entre *routes* | *Route params*, *query params*, *state* del *router* (módulo 50) |

> ⚠️ Evita encadenar `output`s por cinco niveles ("*prop drilling*" al revés). Si un dato lo necesitan components lejanos, es ***shared state***: un *service*.

## 2. *Presentational components* y *containers*

Un patrón que hace el código mucho más fácil de mantener y testear:

| Tipo | Hace | No hace |
|---|---|---|
| ***Presentational*** (*dumb*) | Recibe datos por `input`, emite *events* por `output`, pinta | Inyectar *services* de datos, llamar a la API |
| ***Container*** (*smart*) | Inyecta *services*, carga datos, decide qué hacer con los *events* | Mucho HTML |

```ts
// Contenedor (normalmente, el componente de una ruta)
@Component({
  selector: 'app-catalogo-page',
  imports: [FiltrosLibros, ListaLibros, Paginador],
  templateUrl: './catalogo-page.html',
})
export class CatalogoPage {
  readonly libros = signal<Libro[]>(LIBROS_DE_PRUEBA);           // en el módulo 51, un httpResource
  readonly filtros = signal<FiltrosLibro>({ texto: '', soloDisponibles: false });
  readonly pagina = linkedSignal({ source: this.filtros, computation: () => 1 });   // módulo 41
  readonly visibles = computed(() => filtrar(this.libros(), this.filtros()));   // el filtro, en la solución

  reservar(id: number) { ... }
}
```

```html
<!-- catalogo-page.html -->
<app-filtros-libros [filtros]="filtros()" (cambio)="filtros.set($event)" />
<app-lista-libros [libros]="visibles()" (reservar)="reservar($event)" />
<app-paginador [total]="visibles().length" [(pagina)]="pagina" />
```

`ListaLibros`, `FiltrosLibros` y `Paginador` no saben de dónde salen los datos: se reutilizan y se testean con datos fijos. En el módulo 51, `libros` pasa a ser un `httpResource` y **solo cambia la *page***: los tres *presentational components* no se enteran.

En la estructura del proyecto (módulo 40, §2 y §9) es la diferencia entre `pages/` y `components/`: el *container* de una pantalla es su *page*, y los *presentational* viven en `components/` de su *feature* (o en `shared/components/` si no saben nada del dominio). ESLint comprueba que un *component* no importe *services*, `core/` ni `HttpClient`: si necesita datos, se los da su *page*.

## 3. *Content projection*: `ng-content`

Un component puede recibir **HTML del padre** y colocarlo donde quiera, como un `<div>` recibe hijos.

```ts
@Component({
  selector: 'app-tarjeta',
  templateUrl: './tarjeta.html',
})
export class Tarjeta {}
```

```html
<!-- tarjeta.html -->
<div class="tarjeta">
  <header><ng-content select="[tarjeta-titulo]" /></header>
  <section><ng-content /></section>                                <!-- todo lo demás -->
  <footer><ng-content select="app-tarjeta-acciones, [tarjeta-acciones]" /></footer>
</div>
```

```html
<app-tarjeta>
  <h2 tarjeta-titulo>Dune</h2>
  <p>Frank Herbert, 1965</p>
  <p>412 páginas</p>
  <div tarjeta-acciones>
    <button type="button">Reservar</button>
  </div>
</app-tarjeta>
```

- `select` acepta *CSS selectors* (etiqueta, atributo, clase).
- El `<ng-content />` sin `select` recoge lo que no ha coincidido con ningún otro.
- Contenido por defecto (*fallback content*) si no proyectan nada: `<ng-content select="[icono]">📘</ng-content>` (desde v18).
- ⚠️ El contenido proyectado **se crea siempre**, aunque lo envuelvas en un `@if` dentro del hijo: `ng-content` no puede crear contenido condicionalmente ni varias veces. Para eso, *templates* (sección 4).
- `ngProjectAs="[tarjeta-titulo]"`: `select` solo mira los hijos directos de `<app-tarjeta>`, así que un `<h2 tarjeta-titulo>` dentro de un `@if` o de un `<ng-container>` no coincide. `ngProjectAs` hace que el envoltorio cuente como si llevara el atributo: `<ng-container ngProjectAs="[tarjeta-titulo]">@if (libro(); as l) { <h2>{{ l.titulo }}</h2> }</ng-container>`.

## 4. `ng-template`: contenido que se crea cuando yo quiera

Un `<ng-template>` **no se pinta**: es un "molde" que alguien instancia (cero, una o muchas veces) con un *context*. Dos piezas que salen en esta sección:

- `<ng-container>` es un agrupador que **no genera elemento** en el DOM: útil para aplicar una *directive* o un *outlet* sin añadir un `<div>`.
- `NgTemplateOutlet` es la *directive* que instancia un `<ng-template>` (va en los `imports` del component). Se escribe de dos formas equivalentes: `*ngTemplateOutlet="tpl; context: ctx"` (abreviada; el `*` es la sintaxis de las *structural directives*, módulo 43) o `[ngTemplateOutlet]="tpl" [ngTemplateOutletContext]="ctx"`.

```html
<ng-template #sinResultados>
  <p class="vacio">No hay resultados.</p>
</ng-template>

@if (libros().length) { ... } @else {
  <ng-container *ngTemplateOutlet="sinResultados" />
}
```

### *Templates* con *context*: el component "lista personalizable"

El caso estrella: una tabla o lista genérica que deja al **padre** decidir cómo pintar cada fila.

```ts
import { NgTemplateOutlet } from '@angular/common';

interface FilaContexto<T> {
  $implicit: T;           // la variable por defecto: let-item
  indice: number;
}

@Component({
  selector: 'app-lista',
  imports: [NgTemplateOutlet],
  templateUrl: './lista.html',
})
export class Lista<T> {
  readonly items = input.required<readonly T[]>();
  readonly trackBy = input<(item: T) => unknown>((item) => item);
  protected readonly plantillaFila = contentChild<TemplateRef<FilaContexto<T>>>('fila');
}
```

```html
<!-- lista.html -->
<ul>
  @for (item of items(); track trackBy()(item); let i = $index) {
    <li>
      <ng-container
        [ngTemplateOutlet]="plantillaFila() ?? porDefecto"
        [ngTemplateOutletContext]="{ $implicit: item, indice: i }" />
    </li>
  } @empty {
    <ng-content select="[vacio]">Sin elementos</ng-content>
  }
</ul>
<ng-template #porDefecto let-item>{{ item }}</ng-template>
```

```html
<app-lista [items]="libros()" [trackBy]="porId">
  <ng-template #fila let-libro let-i="indice">
    <strong>{{ i + 1 }}. {{ libro.titulo }}</strong> — {{ libro.autores.join(', ') }}
  </ng-template>
  <p vacio>No hay libros con esos filtros.</p>
</app-lista>
```

- `let-libro` recibe `$implicit`; `let-i="indice"` recibe la propiedad `indice` del *context*.
- `contentChild('fila')` encuentra el template que el padre ha proyectado.
- Así funcionan las tablas de Angular Material y el *virtual scroll* del CDK (módulo 55).

> 📝 Para tipar las variables `let-` en el template del padre, una *directive* con `static ngTemplateContextGuard` (módulo 43) le dice al compilador el tipo del *context*.

## 5. *Dynamic components*

Cuando **no sabes en tiempo de compilación** (*compile time*) qué component pintar (un *widget* de dashboard elegido por el usuario, un modal, un paso de un asistente):

```ts
import { NgComponentOutlet } from '@angular/common';
import { Component, input, Type } from '@angular/core';

const WIDGETS = {
  gastos_mes: GastosMesWidget,
  presupuesto: PresupuestoWidget,
  ultimos_tickets: UltimosTicketsWidget,
} as const;

@Component({
  selector: 'app-dashboard',
  imports: [NgComponentOutlet],
  templateUrl: './dashboard.html',
})
export class Dashboard {
  // ⚠️ Type<unknown>: con el tipo exacto (unión de clases) la plantilla no compila (TS2322)
  protected readonly tipos: Record<keyof typeof WIDGETS, Type<unknown>> = WIDGETS;
  readonly widgets = input.required<{ id: number; tipo: keyof typeof WIDGETS; config: unknown }[]>();
}
```

```html
<!-- dashboard.html -->
@for (w of widgets(); track w.id) {
  <ng-container *ngComponentOutlet="tipos[w.tipo]; inputs: { config: w.config }" />
}
```

Para control total (crear, pasar inputs, escuchar outputs y destruir desde código), `ViewContainerRef.createComponent()` con `bindings`:

Un `ViewContainerRef` es un punto del DOM donde Angular puede insertar *views*. Inyectado en un component o una *directive*, es el de su *host element*: lo que crees se inserta **a continuación** de él, como hermano.

```ts
import { Component, inject, inputBinding, outputBinding, Signal, Type, ViewContainerRef } from '@angular/core';

@Component({ selector: 'app-host-modal', template: '' })
export class HostModal {
  private readonly vcr = inject(ViewContainerRef);

  abrir<T>(componente: Type<T>, config: Signal<unknown>, alCerrar: () => void) {
    this.vcr.clear();
    return this.vcr.createComponent(componente, {
      bindings: [
        inputBinding('config', config),          // reactivo: el input sigue al signal
        outputBinding('cerrar', alCerrar),       // escucha el output, sin subscribe a mano
      ],
    });                                          // ref.destroy() para cerrar
  }
}
```

`inputBinding`, `outputBinding` y `twoWayBinding` (para un `model()`) conectan el component creado igual que lo haría un *template*: el input se actualiza solo cuando cambia el signal, sin llamar a `ref.setInput()` cada vez. `setInput` sigue siendo lo habitual en los tests (`fixture.componentRef.setInput`).

Combinado con `import()` dinámico, el component se descarga solo cuando se necesita (aunque normalmente `@defer` y el *lazy loading* del *router* son más sencillos, módulos 50 y 57). Para diálogos, el CDK y Material ya lo resuelven (`Dialog`, módulo 55).

## 6. *Compound components*

Un grupo de components que trabajan juntos: `<app-pestanas>` con varios `<app-pestana>`. El component padre (aquí no es un *container* de §2: es visual y vive en `shared/`) descubre a sus hijos con `contentChildren`, o los hijos se registran en el padre a través de la *dependency injection* (el hijo puede inyectar al padre). Aquí se usan las dos direcciones: el padre encuentra a sus hijos con `contentChildren(Pestana)` (para pintar los botones) y cada hijo inyecta a su padre (para saber si es la activa):

```ts
let siguiente = 0;

@Component({
  selector: 'app-pestanas',
  templateUrl: './pestanas.html',
})
export class Pestanas {
  readonly etiqueta = input.required<string>();
  readonly pestanas = contentChildren(Pestana);
  readonly activa = linkedSignal(() => this.pestanas()[0]);
  readonly id = `pestanas-${siguiente++}`;                      // prefijo único para los id
}

@Component({
  selector: 'app-pestana',
  templateUrl: './pestana.html',
})
export class Pestana {
  readonly titulo = input.required<string>();
  private readonly grupo = inject(Pestanas);                     // el padre está en el árbol de inyectores
  private readonly indice = computed(() => this.grupo.pestanas().indexOf(this));
  readonly idPestana = computed(() => `${this.grupo.id}-pestana-${this.indice()}`);
  readonly idPanel = computed(() => `${this.grupo.id}-panel-${this.indice()}`);
  protected readonly visible = computed(() => this.grupo.activa() === this);
}
```

```html
<!-- pestanas.html -->
<div role="tablist" [attr.aria-label]="etiqueta()">
  @for (p of pestanas(); track p; let i = $index) {
    <button role="tab" type="button" [id]="p.idPestana()" [attr.aria-controls]="p.idPanel()"
            [attr.aria-selected]="p === activa()" [tabIndex]="p === activa() ? 0 : -1"
            (click)="activa.set(p)" (keydown)="teclado($event, i)">
      {{ p.titulo() }}
    </button>
  }
</div>
<ng-content />
```

```html
<!-- pestana.html -->
<div role="tabpanel" [id]="idPanel()" [attr.aria-labelledby]="idPestana()" tabindex="0" [hidden]="!visible()">
  @if (visible()) { <ng-content /> }
</div>
```

Aquí el `@if` no pretende ahorrar la creación (el contenido de las dos pestañas se crea igual, §3): solo decide si se **coloca** en el DOM, para que el panel oculto esté vacío. Si el contenido de una pestaña fuera caro, se pasaría como `<ng-template>` (§4) o con `@defer` (módulo 57).

```html
<app-pestanas etiqueta="Información del libro">
  <app-pestana titulo="Datos">…</app-pestana>
  <app-pestana titulo="Ejemplares">…</app-pestana>
</app-pestanas>
```

Los roles solos no bastan: un `role="tab"` promete a quien usa lector de pantalla un comportamiento concreto, el del ***pattern* "Tabs" de WAI-ARIA** (*WAI-ARIA Authoring Practices*), y si no lo cumple le confunde más que unos botones normales. Lo que pide:

| Pieza | Para qué |
|---|---|
| `aria-label` en el `tablist` | El lector anuncia de qué son las pestañas. |
| `aria-selected` en cada `tab` | Cuál está activa. |
| `aria-controls` (tab → panel) y `aria-labelledby` (panel → tab) | Enlazan cada pestaña con su panel; por eso el panel existe siempre y solo se oculta (`hidden`). |
| ***Roving tabindex***: `tabIndex` 0 en la activa y -1 en las demás | Tab entra en la lista una sola vez y el siguiente Tab salta al panel. |
| Flechas izquierda/derecha (con vuelta), Inicio y Fin | Dentro de la lista se cambia de pestaña con el teclado; el foco va con ella. |

El teclado lo resuelve un método de `Pestanas` (`viewChildren` de los botones para mover el foco; está entero en la solución del ejercicio 4).

> Para otros *patterns* con mucha más lógica (menús, *listbox*, *combobox*, *tree*), **`@angular/aria`** (v21+) ofrece *directives* sin estilos que ya cumplen WAI-ARIA con teclado y foco. Lo veremos en el módulo 59, comparándolo con estas pestañas hechas a mano.

---

## ❌ Errores típicos

- Pasar datos por cinco niveles de `input`/`output` en vez de un *service* (*prop drilling*).
- *Presentational components* que inyectan `HttpClient`.
- `ng-content` dentro de un `@if` esperando que el contenido no se cree.
- Usar `viewChild` para "mandar" en el hijo lo que podría ser un `input`.
- `ViewContainerRef.createComponent` sin destruir los components creados.

---

## 🏋️ Ejercicio

1. Separa la página del catálogo en un *container* (`CatalogoPage`) y *presentational components* (`FiltrosLibros`, `ListaLibros`, `Paginador`).
2. Crea `Tarjeta` con tres huecos de *content projection* (título, cuerpo, acciones) y *fallback content*.
3. Crea `Lista<T>` genérica (*generic*) con template de fila personalizable y `@empty` proyectable; úsala para libros y para préstamos.
4. Crea `Pestanas`/`Pestana` como *compound components* para el detalle de un libro, accesibles según el *pattern* "Tabs" de WAI-ARIA (ids enlazados, *roving tabindex*, flechas, Inicio y Fin).
5. Pinta tres *widgets* distintos en un dashboard con `ngComponentOutlet` a partir de una configuración.

<details>
<summary>Solución</summary>

**1. *Container* y *presentational*.** En el módulo 41, `CatalogoPage` lo hacía todo: el filtro, `localStorage`, el carrito y pintar las tarjetas. La página se queda con el *state* y reparte la vista en *presentational components*, cada uno en su carpeta de `components/` (o de `shared/components/` si no sabe nada de libros):

| Component | Tipo | Sabe de… |
|---|---|---|
| `CatalogoPage` (`pages/`) | *container* | el *state* (libros, filtros, página), `localStorage` y el carrito |
| `FiltrosLibros` (`components/`) | *presentational* | recibe `filtros`, emite `cambio` (y el atajo `/`) |
| `ListaLibros` (`components/`) | *presentational* | recibe `libros`, emite `reservar` |
| `Paginador` (`shared/components/`) | *presentational* | `total`, `tamano` y `[(pagina)]` con `model()` |

Los filtros pasan a ser un objeto, así que el modelo crece:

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

export interface FiltrosLibro {
  texto: string;
  soloDisponibles: boolean;
}
```

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.ts
import { Component, computed, effect, inject, linkedSignal, signal } from '@angular/core';
import { Lista } from '../../../../shared/components/lista/lista';
import { Paginador } from '../../../../shared/components/paginador/paginador';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
import { FiltrosLibro, Libro } from '../../interfaces/catalogo.models';
import { LIBROS_DE_PRUEBA } from '../../services/datos-prueba';
import { FiltrosLibros } from '../../components/filtros-libros/filtros-libros';
import { ListaLibros } from '../../components/lista-libros/lista-libros';

const FILTROS_VACIOS: FiltrosLibro = { texto: '', soloDisponibles: false };

const CLAVE_FILTROS = 'catalogo.filtros';

function leerFiltros(): FiltrosLibro {
  try {
    return { ...FILTROS_VACIOS, ...JSON.parse(localStorage.getItem(CLAVE_FILTROS) ?? '{}') };
  } catch {
    return FILTROS_VACIOS; // modo privado, JSON corrupto…
  }
}

function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();
}

/** Contenedor: tiene el estado, decide qué hacer con los eventos. Casi sin HTML. */
@Component({
  selector: 'app-catalogo-page',
  imports: [FiltrosLibros, ListaLibros, Paginador, Lista],
  templateUrl: './catalogo-page.html',
})
export class CatalogoPage {
  private readonly carrito = inject(CarritoReservas);
  protected readonly tamano = 2; // pequeño para ver la paginación con 5 libros de prueba
  protected readonly porId = (libro: Libro) => libro.id;

  readonly libros = signal<Libro[]>(LIBROS_DE_PRUEBA); // en el módulo 51, un httpResource
  readonly filtros = signal<FiltrosLibro>(leerFiltros());
  readonly compacta = signal(false);
  /** Vuelve a 1 cada vez que cambian los filtros (módulo 41). */
  readonly pagina = linkedSignal({ source: this.filtros, computation: () => 1 });

  readonly visibles = computed(() => {
    const { texto, soloDisponibles } = this.filtros();
    const termino = normalizar(texto.trim());
    return this.libros().filter(
      (l) =>
        (!soloDisponibles || l.ejemplares_disponibles > 0) &&
        (!termino || normalizar(`${l.titulo} ${l.autores.join(' ')}`).includes(termino)),
    );
  });
  readonly total = computed(() => this.visibles().length);
  protected readonly pagina_ = computed(() => {
    const inicio = (this.pagina() - 1) * this.tamano;
    return this.visibles().slice(inicio, inicio + this.tamano);
  });

  constructor() {
    effect(() => {
      try {
        localStorage.setItem(CLAVE_FILTROS, JSON.stringify(this.filtros()));
      } catch {
        /* sin almacenamiento: no pasa nada */
      }
    });
  }

  protected reservar(id: number): void {
    const libro = this.libros().find((l) => l.id === id);
    if (libro) this.carrito.anadir(libro);
  }
}
```

```html
<!-- features/catalogo/pages/catalogo-page/catalogo-page.html -->
<h2>Catálogo</h2>
<app-filtros-libros [filtros]="filtros()" (cambio)="filtros.set($event)" />
<p class="contador">{{ total() }} libros</p>
<button type="button" (click)="compacta.set(!compacta())">
  {{ compacta() ? 'Ver tarjetas' : 'Vista compacta' }}
</button>

@if (compacta()) {
  <app-lista [items]="pagina_()" [trackBy]="porId">
    <ng-template #fila let-libro let-i="indice">
      <strong>{{ i + 1 }}. {{ libro.titulo }}</strong> — {{ libro.autores.join(', ') }}
    </ng-template>
    <p vacio>No hay libros con esos filtros.</p>
  </app-lista>
} @else {
  <app-lista-libros [libros]="pagina_()" (reservar)="reservar($event)" />
}
<app-paginador [total]="total()" [tamano]="tamano" [(pagina)]="pagina" />
```

```ts
// features/catalogo/components/filtros-libros/filtros-libros.ts
import { Component, ElementRef, input, output, viewChild } from '@angular/core';
import { FiltrosLibro } from '../../interfaces/catalogo.models';

/** Presentación: no guarda estado propio. Recibe los filtros y emite los nuevos. */
@Component({
  selector: 'app-filtros-libros',
  templateUrl: './filtros-libros.html',
  host: { '(document:keydown)': 'atajo($event)' },
})
export class FiltrosLibros {
  readonly filtros = input.required<FiltrosLibro>();
  readonly cambio = output<FiltrosLibro>();
  private readonly campo = viewChild.required<ElementRef<HTMLInputElement>>('campo');

  protected emitir(parcial: Partial<FiltrosLibro>): void {
    this.cambio.emit({ ...this.filtros(), ...parcial });
  }

  /** "/" enfoca el buscador (como en GitHub o YouTube), salvo si ya estás escribiendo. */
  protected atajo(evento: KeyboardEvent): void {
    const destino = evento.target; // puede ser el propio document, que no tiene closest()
    const escribiendo =
      destino instanceof Element && destino.closest('input, textarea, select, [contenteditable]');
    if (evento.key === '/' && !escribiendo) {
      evento.preventDefault();
      this.campo().nativeElement.focus();
    }
  }
}
```

```html
<!-- features/catalogo/components/filtros-libros/filtros-libros.html -->
<input
  #campo
  type="search"
  placeholder="Buscar (pulsa /)"
  aria-label="Buscar por título o autor"
  [value]="filtros().texto"
  (input)="emitir({ texto: campo.value })"
  (keydown.escape)="emitir({ texto: '' })"
/>
<label>
  <input
    #casillaDisponibles
    type="checkbox"
    [checked]="filtros().soloDisponibles"
    (change)="emitir({ soloDisponibles: casillaDisponibles.checked })"
  />
  Solo disponibles
</label>
```

```ts
// features/catalogo/components/lista-libros/lista-libros.ts
import { Component, input, output } from '@angular/core';
import { Libro } from '../../interfaces/catalogo.models';
import { LibroCard } from '../libro-card/libro-card';

/** Presentación: pinta los libros que le den y avisa de las reservas. Sin servicios. */
@Component({
  selector: 'app-lista-libros',
  imports: [LibroCard],
  templateUrl: './lista-libros.html',
  styleUrl: './lista-libros.scss',
})
export class ListaLibros {
  readonly libros = input.required<readonly Libro[]>();
  readonly reservar = output<number>();
}
```

```html
<!-- features/catalogo/components/lista-libros/lista-libros.html -->
<section class="rejilla">
  @for (libro of libros(); track libro.id) {
    <app-libro-card [libro]="libro" (reservar)="reservar.emit($event)" />
  } @empty {
    <p>No hay libros que coincidan.</p>
  }
</section>
```

```ts
// shared/components/paginador/paginador.ts
import { Component, computed, input, model } from '@angular/core';

@Component({
  selector: 'app-paginador',
  templateUrl: './paginador.html',
})
export class Paginador {
  readonly total = input.required<number>();
  readonly tamano = input(20);
  readonly pagina = model(1);
  protected readonly paginas = computed(() => Math.max(1, Math.ceil(this.total() / this.tamano())));
}
```

```html
<!-- shared/components/paginador/paginador.html -->
<nav aria-label="Paginación">
  <button type="button" (click)="pagina.set(pagina() - 1)" [disabled]="pagina() <= 1">
    Anterior
  </button>
  <span>Página {{ pagina() }} de {{ paginas() }}</span>
  <button type="button" (click)="pagina.set(pagina() + 1)" [disabled]="pagina() >= paginas()">
    Siguiente
  </button>
</nav>
```

`LIBROS_DE_PRUEBA` se mueve a `features/catalogo/services/datos-prueba.ts` (cinco libros, para que se vea la paginación) hasta que el módulo 51 traiga los datos de la API.

**2. Tarjeta con tres huecos y contenido por defecto:**

```ts
// shared/components/tarjeta/tarjeta.ts
import { Component } from '@angular/core';

/** Tarjeta con tres huecos: [tarjeta-titulo], cuerpo (lo demás) y [tarjeta-acciones]. */
@Component({
  selector: 'app-tarjeta',
  templateUrl: './tarjeta.html',
  styleUrl: './tarjeta.scss',
})
export class Tarjeta {}
```

```html
<!-- shared/components/tarjeta/tarjeta.html -->
<header><ng-content select="[tarjeta-titulo]">Sin título</ng-content></header>
<section><ng-content /></section>
<footer><ng-content select="[tarjeta-acciones]" /></footer>
```

```scss
// shared/components/tarjeta/tarjeta.scss
:host {
  display: block;
  border: 1px solid #ddd;
  border-radius: 8px;
  padding: 1rem;
}
footer:empty {
  display: none;
}
```

**3. `Lista<T>` genérica**, la del §4. La usa el catálogo en su "vista compacta" (arriba) y la lista de préstamos, con otro template. El tipo del *context* de cada fila lo usan la lista y quien escriba un *template* para ella, así que va en su propio archivo de `shared/interfaces/`:

```ts
// shared/interfaces/fila-contexto.ts
export interface FilaContexto<T> {
  $implicit: T; // let-item
  indice: number; // let-i="indice"
}
```

```ts
// shared/components/lista/lista.ts
import { NgTemplateOutlet } from '@angular/common';
import { Component, contentChild, input, TemplateRef } from '@angular/core';
import { FilaContexto } from '../../interfaces/fila-contexto';

/** Lista genérica: el padre decide cómo se pinta cada fila con <ng-template #fila>. */
@Component({
  selector: 'app-lista',
  imports: [NgTemplateOutlet],
  templateUrl: './lista.html',
})
export class Lista<T> {
  readonly items = input.required<readonly T[]>();
  readonly trackBy = input<(item: T) => unknown>((item) => item);
  protected readonly plantillaFila = contentChild<TemplateRef<FilaContexto<T>>>('fila');
}
```

```html
<!-- shared/components/lista/lista.html -->
<ul>
  @for (item of items(); track trackBy()(item); let i = $index) {
    <li>
      <ng-container
        [ngTemplateOutlet]="plantillaFila() ?? porDefecto"
        [ngTemplateOutletContext]="{ $implicit: item, indice: i }"
      />
    </li>
  } @empty {
    <li class="vacio"><ng-content select="[vacio]">Sin elementos</ng-content></li>
  }
</ul>
<ng-template #porDefecto let-item>{{ item }}</ng-template>
```

El modelo es de la *feature* de préstamos, así que va en su carpeta `interfaces/` (el *component* lo importa de ahí, igual que lo hará el *service* de préstamos del módulo 47):

```ts
// features/prestamos/interfaces/prestamos.models.ts
export interface PrestamoResumen {
  id: number;
  libro: { id: number; titulo: string };
  fecha_limite: string;
  estado: 'activo' | 'devuelto';
}
```

```ts
// features/prestamos/components/mis-prestamos/mis-prestamos.ts
import { DatePipe } from '@angular/common';
import { Component, input } from '@angular/core';
import { Lista } from '../../../../shared/components/lista/lista';
import { PrestamoResumen } from '../../interfaces/prestamos.models';

/** La misma Lista<T> que el catálogo, con otra plantilla de fila. */
@Component({
  selector: 'app-mis-prestamos',
  imports: [Lista, DatePipe],
  templateUrl: './mis-prestamos.html',
})
export class MisPrestamos {
  readonly prestamos = input.required<readonly PrestamoResumen[]>();
  protected readonly porId = (p: PrestamoResumen) => p.id;
}
```

```html
<!-- features/prestamos/components/mis-prestamos/mis-prestamos.html -->
<app-lista [items]="prestamos()" [trackBy]="porId">
  <ng-template #fila let-p>
    {{ p.libro.titulo }} — devolver antes del {{ p.fecha_limite | date: 'dd/MM/yyyy' }}
  </ng-template>
  <p vacio>No tienes préstamos.</p>
</app-lista>
```

**4. Pestañas compuestas.** `Pestana` inyecta a su `Pestanas` padre. Son un par inseparable (*compound components*): comparten carpeta, con un archivo por *class*. Se importan la una a la otra (`Pestanas` busca sus `Pestana` con `contentChildren` y cada `Pestana` inyecta su `Pestanas`), y no es problema: las dos referencias se usan al crear las instancias, no al cargar los módulos. Cada `Pestana` calcula sus dos id a partir de su posición en el grupo, y `Pestanas` atiende el teclado: la tabla de `destinos` dice a qué pestaña lleva cada tecla (`%` da la vuelta al llegar al final) y `preventDefault()` evita que Inicio y Fin desplacen la página.

```ts
// shared/components/pestanas/pestanas.ts
import {
  Component,
  contentChildren,
  ElementRef,
  input,
  linkedSignal,
  viewChildren,
} from '@angular/core';
import { Pestana } from './pestana';

let siguiente = 0;

/** Pestañas del patrón WAI-ARIA "Tabs": un solo Tab para la lista, flechas e Inicio/Fin dentro. */
@Component({
  selector: 'app-pestanas',
  templateUrl: './pestanas.html',
})
export class Pestanas {
  readonly etiqueta = input.required<string>(); // el nombre de la lista para el lector de pantalla
  readonly pestanas = contentChildren(Pestana);
  readonly activa = linkedSignal(() => this.pestanas()[0]); // la primera, hasta que el usuario elija
  readonly id = `pestanas-${siguiente++}`; // prefijo de los id: dos grupos en la página no chocan
  private readonly botones = viewChildren<ElementRef<HTMLButtonElement>>('boton');

  protected teclado(evento: KeyboardEvent, i: number): void {
    const n = this.pestanas().length;
    const destinos: Record<string, number> = {
      ArrowRight: (i + 1) % n,
      ArrowLeft: (i - 1 + n) % n,
      Home: 0,
      End: n - 1,
    };
    const destino = destinos[evento.key];
    if (destino === undefined) return;
    evento.preventDefault(); // Inicio y Fin no deben desplazar la página
    this.activa.set(this.pestanas()[destino]);
    this.botones()[destino].nativeElement.focus();
  }
}
```

```ts
// shared/components/pestanas/pestana.ts
import { Component, computed, inject, input } from '@angular/core';
import { Pestanas } from './pestanas';

@Component({
  selector: 'app-pestana',
  templateUrl: './pestana.html',
})
export class Pestana {
  readonly titulo = input.required<string>();
  private readonly grupo = inject(Pestanas); // el padre está en el árbol de inyectores
  private readonly indice = computed(() => this.grupo.pestanas().indexOf(this));
  readonly idPestana = computed(() => `${this.grupo.id}-pestana-${this.indice()}`);
  readonly idPanel = computed(() => `${this.grupo.id}-panel-${this.indice()}`);
  protected readonly visible = computed(() => this.grupo.activa() === this);
}
```

```html
<!-- shared/components/pestanas/pestana.html -->
<!-- el panel existe siempre (aria-controls apunta a él); solo el contenido de la activa se pinta -->
<div
  role="tabpanel"
  [id]="idPanel()"
  [attr.aria-labelledby]="idPestana()"
  tabindex="0"
  [hidden]="!visible()"
>
  @if (visible()) {
    <ng-content />
  }
</div>
```

```html
<!-- shared/components/pestanas/pestanas.html -->
<div role="tablist" [attr.aria-label]="etiqueta()">
  @for (p of pestanas(); track p; let i = $index) {
    <button
      #boton
      role="tab"
      type="button"
      [id]="p.idPestana()"
      [attr.aria-controls]="p.idPanel()"
      [attr.aria-selected]="p === activa()"
      [tabIndex]="p === activa() ? 0 : -1"
      (click)="activa.set(p)"
      (keydown)="teclado($event, i)"
    >
      {{ p.titulo() }}
    </button>
  }
</div>
<ng-content />
```

```ts
// features/catalogo/components/detalle-libro/detalle-libro.ts
import { DatePipe } from '@angular/common';
import { Component, input, output } from '@angular/core';
import { Pestana } from '../../../../shared/components/pestanas/pestana';
import { Pestanas } from '../../../../shared/components/pestanas/pestanas';
import { Tarjeta } from '../../../../shared/components/tarjeta/tarjeta';
import { Libro } from '../../interfaces/catalogo.models';

@Component({
  selector: 'app-detalle-libro',
  imports: [Tarjeta, Pestanas, Pestana, DatePipe],
  templateUrl: './detalle-libro.html',
})
export class DetalleLibro {
  readonly libro = input.required<Libro>();
  readonly reservar = output<number>();
}
```

```html
<!-- features/catalogo/components/detalle-libro/detalle-libro.html -->
<app-tarjeta>
  <h2 tarjeta-titulo>{{ libro().titulo }}</h2>
  <app-pestanas etiqueta="Información del libro">
    <app-pestana titulo="Datos">
      <p>{{ libro().autores.join(', ') }}</p>
      <p>ISBN {{ libro().isbn }} · {{ libro().publicado | date: 'yyyy' }}</p>
    </app-pestana>
    <app-pestana titulo="Ejemplares">
      <p>{{ libro().ejemplares_disponibles }} disponibles</p>
    </app-pestana>
  </app-pestanas>
  <div tarjeta-acciones>
    <button type="button" (click)="reservar.emit(libro().id)">Reservar</button>
  </div>
</app-tarjeta>
```

**5. Dashboard con `ngComponentOutlet`.** No sabe nada de libros ni de préstamos (pinta lo que diga la configuración), así que es UI genérica: vive en `shared/components/dashboard/`, con una carpeta por *widget* dentro y un registro (`widgets.ts`) que traduce el tipo de la configuración en el *component*. La usa `App` y, desde el módulo 50, la página de administración. La forma de la configuración la comparten el registro, el *dashboard* y quien lo usa: a `shared/interfaces/`:

```ts
// shared/interfaces/config-widget.ts
export type TipoWidget = 'total' | 'lista' | 'aviso';

export interface ConfigWidget {
  id: number;
  tipo: TipoWidget;
  config: unknown;
}
```

```ts
// shared/components/dashboard/widgets.ts
import { Type } from '@angular/core';
import { WidgetAviso } from './widget-aviso/widget-aviso';
import { WidgetLista } from './widget-lista/widget-lista';
import { WidgetTotal } from './widget-total/widget-total';
import { TipoWidget } from '../../interfaces/config-widget';

/** Registro de widgets: el tipo de la configuración → el component que lo pinta. */
export const WIDGETS = {
  total: WidgetTotal,
  lista: WidgetLista,
  aviso: WidgetAviso,
} satisfies Record<TipoWidget, Type<unknown>>;
```

```ts
// shared/components/dashboard/widget-total/widget-total.ts
import { Component, input } from '@angular/core';

@Component({
  selector: 'app-widget-total',
  templateUrl: './widget-total.html',
})
export class WidgetTotal {
  readonly config = input.required<{ total: number; etiqueta: string }>();
}
```

```html
<!-- shared/components/dashboard/widget-total/widget-total.html -->
<p class="widget">
  <strong>{{ config().total }}</strong> {{ config().etiqueta }}
</p>
```

```ts
// shared/components/dashboard/widget-lista/widget-lista.ts
import { Component, input } from '@angular/core';

@Component({
  selector: 'app-widget-lista',
  templateUrl: './widget-lista.html',
})
export class WidgetLista {
  readonly config = input.required<{ lineas: string[] }>();
}
```

```html
<!-- shared/components/dashboard/widget-lista/widget-lista.html -->
<ul class="widget">
  @for (linea of config().lineas; track $index) {
    <li>{{ linea }}</li>
  }
</ul>
```

```ts
// shared/components/dashboard/widget-aviso/widget-aviso.ts
import { Component, input } from '@angular/core';

@Component({
  selector: 'app-widget-aviso',
  templateUrl: './widget-aviso.html',
})
export class WidgetAviso {
  readonly config = input.required<{ texto: string }>();
}
```

```html
<!-- shared/components/dashboard/widget-aviso/widget-aviso.html -->
<p class="widget" role="status">⚠️ {{ config().texto }}</p>
```

```ts
// shared/components/dashboard/dashboard.ts
import { NgComponentOutlet } from '@angular/common';
import { Component, input, Type } from '@angular/core';
import { WIDGETS } from './widgets';
import { TipoWidget, ConfigWidget } from '../../interfaces/config-widget';

/** Qué widgets y en qué orden lo decide una configuración (del usuario, de la API…). */
@Component({
  selector: 'app-dashboard',
  imports: [NgComponentOutlet],
  templateUrl: './dashboard.html',
})
export class Dashboard {
  // Type<unknown>: con el tipo exacto (una unión de clases), la plantilla no compila (TS2322)
  protected readonly tipos: Record<TipoWidget, Type<unknown>> = WIDGETS;
  readonly widgets = input.required<readonly ConfigWidget[]>();
}
```

```html
<!-- shared/components/dashboard/dashboard.html -->
@for (w of widgets(); track w.id) {
  <ng-container *ngComponentOutlet="tipos[w.tipo]; inputs: { config: w.config }" />
}
```

> 🔎 **Comprobado:** por eso `tipos` se declara como `Record<…, Type<unknown>>`. Con `protected readonly tipos = WIDGETS` a secas, la compilación falla: `TS2322: Type 'typeof WidgetTotal | typeof WidgetLista | typeof WidgetAviso' is not assignable to type 'Type<WidgetTotal> | null'`. El compilador con *strict templates* deduce el tipo del primer component; con `Type<unknown>` acepta cualquiera de los tres.

**Tests.** Lo más valioso de separar *container* y *presentational* se ve aquí: los *presentational* se prueban con un `setInput` y una *subscription* al `output`, sin *services*. Para la UI compartida, un *host component* (anfitrión) por caso:

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.spec.ts
import { TestBed } from '@angular/core/testing';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
import { CatalogoPage } from './catalogo-page';

async function crear() {
  const fixture = TestBed.createComponent(CatalogoPage);
  await fixture.whenStable();
  return { fixture, cmp: fixture.componentInstance, el: fixture.nativeElement as HTMLElement };
}

function escribir(el: HTMLElement, texto: string) {
  const campo = el.querySelector<HTMLInputElement>('input[type=search]')!;
  campo.value = texto;
  campo.dispatchEvent(new Event('input'));
}

const titulos = (el: HTMLElement) =>
  Array.from(el.querySelectorAll('app-libro-card h3')).map((h) => h.textContent);

describe('CatalogoPage (contenedor)', () => {
  beforeEach(() => localStorage.clear());

  it('pagina de 2 en 2 y vuelve a la página 1 al filtrar (linkedSignal)', async () => {
    const { fixture, cmp, el } = await crear();
    expect(titulos(el)).toEqual(['Dune', 'Cien años de soledad']);
    el.querySelectorAll<HTMLButtonElement>('app-paginador button')[1].click(); // Siguiente
    await fixture.whenStable();
    expect(cmp.pagina()).toBe(2);
    expect(titulos(el)).toEqual(['Hijos de Dune', 'La mano izquierda de la oscuridad']);

    escribir(el, 'dune');
    await fixture.whenStable();
    expect(cmp.pagina()).toBe(1);
    expect(cmp.total()).toBe(2);
  });

  it('el check "solo disponibles" quita los agotados', async () => {
    const { fixture, cmp, el } = await crear();
    const check = el.querySelector<HTMLInputElement>('input[type=checkbox]')!;
    check.checked = true;
    check.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(cmp.total()).toBe(4);
  });

  it('guarda los filtros y los recupera', async () => {
    const primero = await crear();
    escribir(primero.el, 'garcia');
    await primero.fixture.whenStable();
    const segundo = await crear();
    expect(segundo.cmp.filtros().texto).toBe('garcia');
    expect(segundo.cmp.total()).toBe(1);
  });

  it('vista compacta con Lista<T> y plantilla de fila', async () => {
    const { fixture, el } = await crear();
    el.querySelector<HTMLButtonElement>('button')!.click(); // "Vista compacta"
    await fixture.whenStable();
    const filas = Array.from(el.querySelectorAll('app-lista li')).map((li) =>
      li.textContent?.trim(),
    );
    expect(filas).toEqual([
      '1. Dune — Frank Herbert',
      '2. Cien años de soledad — Gabriel García Márquez',
    ]);
  });

  it('la reserva de la lista llega al carrito', async () => {
    const { el } = await crear();
    el.querySelector<HTMLButtonElement>('app-libro-card button')!.click();
    expect(TestBed.inject(CarritoReservas).total()).toBe(1);
  });
});
```

```ts
// features/catalogo/components/filtros-libros/filtros-libros.spec.ts
import { TestBed } from '@angular/core/testing';
import { FiltrosLibro } from '../../interfaces/catalogo.models';
import { FiltrosLibros } from './filtros-libros';

describe('FiltrosLibros (presentación)', () => {
  async function crear() {
    const fixture = TestBed.createComponent(FiltrosLibros);
    fixture.componentRef.setInput('filtros', { texto: 'du', soloDisponibles: true });
    await fixture.whenStable();
    const emitidos: FiltrosLibro[] = [];
    fixture.componentInstance.cambio.subscribe((f) => emitidos.push(f));
    return { el: fixture.nativeElement as HTMLElement, emitidos };
  }

  it('emite los filtros completos al cambiar uno', async () => {
    const { el, emitidos } = await crear();
    const campo = el.querySelector<HTMLInputElement>('input[type=search]')!;
    expect(campo.value).toBe('du');
    campo.value = 'dune';
    campo.dispatchEvent(new Event('input'));
    campo.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(emitidos).toEqual([
      { texto: 'dune', soloDisponibles: true },
      { texto: '', soloDisponibles: true },
    ]);
  });

  it('"/" enfoca el buscador, salvo si ya estás escribiendo', async () => {
    const { el } = await crear();
    const campo = el.querySelector<HTMLInputElement>('input[type=search]')!;
    const evento = new KeyboardEvent('keydown', { key: '/', cancelable: true });
    document.dispatchEvent(evento);
    expect(document.activeElement).toBe(campo);
    expect(evento.defaultPrevented).toBe(true);
    const dentro = new KeyboardEvent('keydown', { key: '/', cancelable: true, bubbles: true });
    campo.dispatchEvent(dentro);
    expect(dentro.defaultPrevented).toBe(false);
  });
});
```

```ts
// shared/components/ui.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Lista } from './lista/lista';
import { Paginador } from './paginador/paginador';
import { Pestana } from './pestanas/pestana';
import { Pestanas } from './pestanas/pestanas';
import { Tarjeta } from './tarjeta/tarjeta';

async function pintar<T>(tipo: new () => T) {
  const fixture = TestBed.createComponent(tipo);
  await fixture.whenStable();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

@Component({
  imports: [Tarjeta],
  template: `
    <app-tarjeta id="llena"
      ><h2 tarjeta-titulo>Dune</h2>
      <p>cuerpo</p>
      <button tarjeta-acciones>Ok</button></app-tarjeta
    >
    <app-tarjeta id="vacia"><p>solo cuerpo</p></app-tarjeta>
  `,
})
class ConTarjetas {}

@Component({
  imports: [Lista],
  template: `
    <app-lista id="con" [items]="['a', 'b']" />
    <app-lista id="sin" [items]="[]"><span vacio>Nada que ver</span></app-lista>
  `,
})
class ConListas {}

@Component({
  imports: [Pestanas, Pestana],
  template: `
    <app-pestanas etiqueta="Libro">
      <app-pestana titulo="Datos"><p class="datos">datos</p></app-pestana>
      <app-pestana titulo="Ejemplares"><p class="ejemplares">ejemplares</p></app-pestana>
    </app-pestanas>
  `,
})
class ConPestanas {}

@Component({
  imports: [Paginador],
  template: `<app-paginador [total]="45" [tamano]="20" [(pagina)]="pagina" />`,
})
class ConPaginador {
  readonly pagina = signal(1);
}

describe('UI compartida', () => {
  it('Tarjeta reparte el contenido en sus huecos y pone el título por defecto', async () => {
    const { el } = await pintar(ConTarjetas);
    const llena = el.querySelector('#llena')!;
    expect(llena.querySelector('header')?.textContent).toBe('Dune');
    expect(llena.querySelector('section')?.textContent).toBe('cuerpo');
    expect(llena.querySelector('footer button')).not.toBeNull();
    expect(el.querySelector('#vacia header')?.textContent).toBe('Sin título');
  });

  it('Lista pinta con la plantilla por defecto y proyecta el vacío', async () => {
    const { el } = await pintar(ConListas);
    expect(Array.from(el.querySelectorAll('#con li')).map((li) => li.textContent)).toEqual([
      'a',
      'b',
    ]);
    expect(el.querySelector('#sin li')?.textContent).toBe('Nada que ver');
  });

  it('Pestanas muestra la primera, cambia al pulsar y sigue el patrón de teclado', async () => {
    const { fixture, el } = await pintar(ConPestanas);
    expect(el.querySelector('.datos')).not.toBeNull();
    expect(el.querySelector('.ejemplares')).toBeNull();
    const pestanas = Array.from(el.querySelectorAll<HTMLButtonElement>('[role=tab]'));
    expect(el.querySelector('[role=tablist]')?.getAttribute('aria-label')).toBe('Libro');
    expect(pestanas.map((p) => p.tabIndex)).toEqual([0, -1]); // un solo Tab para toda la lista
    const panel = el.querySelector(`#${pestanas[0].getAttribute('aria-controls')}`);
    expect(panel?.getAttribute('aria-labelledby')).toBe(pestanas[0].id);

    pestanas[1].click();
    await fixture.whenStable();
    expect(el.querySelector('.datos')).toBeNull();
    expect(el.querySelector('.ejemplares')).not.toBeNull();
    expect(pestanas[1].getAttribute('aria-selected')).toBe('true');

    pestanas[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    await fixture.whenStable();
    expect(pestanas[0].getAttribute('aria-selected')).toBe('true'); // da la vuelta
    expect(document.activeElement).toBe(pestanas[0]);
    pestanas[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true }));
    await fixture.whenStable();
    expect(pestanas.map((p) => p.tabIndex)).toEqual([-1, 0]);
  });

  it('Paginador calcula páginas y respeta los límites', async () => {
    const { fixture, el } = await pintar(ConPaginador);
    const [anterior, siguiente] = Array.from(el.querySelectorAll('button'));
    expect(el.querySelector('span')?.textContent).toBe('Página 1 de 3');
    expect(anterior.disabled).toBe(true);
    siguiente.click();
    siguiente.click();
    await fixture.whenStable();
    expect(fixture.componentInstance.pagina()).toBe(3);
    expect(siguiente.disabled).toBe(true);
  });
});
```

```ts
// shared/components/dashboard/dashboard.spec.ts
import { TestBed } from '@angular/core/testing';
import { Dashboard } from './dashboard';

describe('Dashboard (ngComponentOutlet)', () => {
  it('pinta cada widget según la configuración, en orden y con sus inputs', async () => {
    const fixture = TestBed.createComponent(Dashboard);
    fixture.componentRef.setInput('widgets', [
      { id: 1, tipo: 'aviso', config: { texto: 'Vence mañana' } },
      { id: 2, tipo: 'total', config: { total: 7, etiqueta: 'libros' } },
      { id: 3, tipo: 'lista', config: { lineas: ['Dune'] } },
    ]);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const etiquetas = Array.from(el.children).map((c) => c.tagName.toLowerCase());
    expect(etiquetas).toEqual(['app-widget-aviso', 'app-widget-total', 'app-widget-lista']);
    expect(el.textContent).toContain('7 libros');
    expect(el.textContent).toContain('Vence mañana');
  });
});
```

```bash
ng test --watch=false     # 12 archivos, 27 tests
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Cómo comunicarías dos components hermanos (*siblings*)?
2. ¿Qué diferencia hay entre *presentational components* y *containers*, y qué ganas separándolos?
3. ¿Qué diferencia hay entre `ng-content` y `ng-template` + `ngTemplateOutlet`?
4. ¿Cómo construirías una lista reutilizable cuyo padre decide cómo pintar cada fila?
5. ¿Cuándo crearías components dinámicamente (*dynamic components*)?
