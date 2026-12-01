# 55 · Angular CDK y Angular Material

> **Objetivo:** usar las dos librerías oficiales de UI: el **CDK** (*Component Dev Kit*, comportamiento sin estilos: ***virtual scroll***, *drag and drop*, *overlay*, *dialogs*, *breakpoints*, accesibilidad o *a11y*) y **Angular Material** (*components* con Material Design 3: *forms*, tablas con *sorting* y *pagination* en el servidor, *dialogs*, *snackbars*) con un tema propio (*theming*).
>
> **Documentación oficial:** [Angular CDK](https://material.angular.dev/cdk/categories) · [Scrolling (virtual scroll)](https://material.angular.dev/cdk/scrolling/overview) · [Drag and drop](https://material.angular.dev/cdk/drag-drop/overview) · [Overlay](https://material.angular.dev/cdk/overlay/overview) · [Dialog](https://material.angular.dev/cdk/dialog/overview) · [Layout](https://material.angular.dev/cdk/layout/overview) · [Angular Material](https://material.angular.dev/components/categories) · [Theming](https://material.angular.dev/guide/theming)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada del CDK ni de Material: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla de movimientos de Gastos. Parece HTML normal, pero cada pieza esconde un trabajo enorme si la haces tú:

1. **Una lista de 10.000 movimientos.** Con `@for`, 10.000 filas en el DOM: la página tarda en pintar y el *scroll* se arrastra.
2. **"¿Seguro que quieres borrar?"** Un `<div>` encima de la página no es un diálogo: el foco tiene que quedarse **dentro** (Tab no debe ir a la página de detrás), `Escape` lo cierra, al cerrar el foco vuelve al botón que lo abrió, y el lector de pantalla no debe leer lo de detrás.
3. **Reordenar categorías arrastrando**, con un hueco que se mueve, animaciones… y una alternativa con teclado.
4. **Un menú o un desplegable** que se coloque bien junto a su botón, aunque estés al borde de la pantalla.
5. **Una tabla con orden y paginación**, y que todo (botones, campos, tabla) tenga el mismo aspecto, con modo oscuro.

Los puntos 1-4 son **comportamiento** (y accesibilidad, *a11y*): lo resuelve el **CDK** (*Component Dev Kit*), sin imponer ningún estilo. El punto 5 es **diseño**: lo resuelve **Angular Material**, un catálogo de *components* con Material Design construidos **sobre** el CDK.

### La idea en una imagen: *virtual scroll*

![Virtual scroll: solo las filas visibles existen en el DOM](img/55-virtual-scroll.svg)

- El **array** tiene 10.000 elementos, pero **en el DOM solo hay los que caben en el *viewport*** más un pequeño *buffer* arriba y abajo.
- Al desplazarte, las filas que salen por arriba **se reciclan**: el CDK les cambia los datos y las pone abajo. Un espaciador invisible del alto total (10.000 × 40 px) hace que la barra de *scroll* parezca real.
- Para calcular qué filas tocan, necesita **dos datos**: la altura del *viewport* (fija) y la de cada fila (`itemSize`, **todas iguales**). Si falla cualquiera de las dos, falla el *virtual scroll*.

Y cómo encajan las dos librerías:

![El CDK aporta el comportamiento y Material el diseño](img/55-cdk-material.svg)

Piensa en una cocina: el CDK son los electrodomésticos y la fontanería (lo que funciona y es difícil de hacer bien); Material es una cocina de catálogo ya montada y pintada. Si quieres tu propio diseño, te quedas con la fontanería y eliges tú los muebles (Tailwind, módulo 56).

| | Angular CDK | Angular Material |
|---|---|---|
| Qué te da | **Comportamiento**: *overlay*, *focus trap*, teclado, *virtual scroll*, *drag and drop* | **Components con diseño**: `mat-form-field`, `mat-table`, `MatDialog`… |
| Estilos | Ninguno (pones los tuyos) | Material Design 3, con *theming* y modo oscuro |
| Diálogo | `Dialog` (tú decides el aspecto) | `MatDialog` (usa el `Dialog` del CDK por dentro) |
| Úsalo si… | Tienes tu propio diseño (o Tailwind) | Quieres algo profesional sin diseñar cada *component* |

### Pruébalo: 10.000 filas, con `@for` y con *virtual scroll*

`npm i @angular/cdk`, sustituye `src/app/app.ts` por este *component*, arranca con `ng serve` y abre la consola de DevTools.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Ahí instalas `@angular/cdk` y sustituyes el `src/app/app.ts` que generó `ng new` (los labs de los módulos 56 y 57 lo vuelven a sustituir) (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// src/app/app.ts
import { ScrollingModule } from '@angular/cdk/scrolling';
import { Component, signal } from '@angular/core';

@Component({
  selector: 'app-root',
  imports: [ScrollingModule],
  template: `
    <button type="button" (click)="virtual.set(!virtual())">
      Ahora: {{ virtual() ? 'virtual scroll' : 'todas las filas' }}
    </button>
    @if (virtual()) {
      <cdk-virtual-scroll-viewport itemSize="40" class="caja">
        <div *cdkVirtualFor="let m of movimientos" class="fila">{{ m }}</div>
      </cdk-virtual-scroll-viewport>
    } @else {
      <div class="caja">
        @for (m of movimientos; track $index) {
          <div class="fila">{{ m }}</div>
        }
      </div>
    }
  `,
  styles: `
    .caja { display: block; height: 400px; overflow: auto; }  /* el viewport necesita altura */
    .fila { height: 40px; }                                    /* todas iguales: itemSize="40" */
  `,
})
export class App {
  protected readonly virtual = signal(false);
  protected readonly movimientos = Array.from({ length: 10_000 }, (_, i) => `Movimiento #${i + 1}`);
}
```

En la consola, cuenta las filas antes y después de pulsar el botón, y otra vez tras bajar hasta el final del *viewport*:

```js
document.querySelectorAll('.fila').length
```

Resultado, medido en Chromium con Playwright sobre el *build* de esta misma app (`[filas .fila, elementos totales del DOM]`; con `ng serve` el total lleva un elemento más, el `<script>` de Vite):

```text
todas las filas : [10000, 10014]
virtual scroll  : [15, 32]
tras ir al final: [13, 30] Movimiento #10000
```

Lo que tienes que ver:

- El *array* es el mismo; lo que cambia es **cuántos elementos crea Angular en el DOM**. Con 10.000 filas, cada repintado, cada `querySelector` y cada recálculo de estilos va sobre 10.000 nodos.
- **Al final de la lista siguen siendo unas 13 filas**: no se van acumulando, se reciclan.
- Juega con ello: quita `height: 400px` de `.caja`. El *viewport* mide 0 px, no ves ninguna fila (en el DOM quedan 5, las del *buffer*) y parece que "el CDK no funciona". Es el error típico n.º 2 del módulo.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `cdk-virtual-scroll-viewport` + `*cdkVirtualFor` | Listas enormes con un DOM pequeño | Miles de nodos: carga lenta y *scroll* a trompicones |
| Altura fija del *viewport* e `itemSize` | El CDK sabe qué filas tocan | No se ve nada, o filas que saltan |
| `scrolledIndexChange` + cursor de DRF | *Infinite scroll*: pedir la página siguiente al acercarse al final | Cargar todo de golpe, o un botón "Cargar más" |
| `cdkDropList` / `cdkDrag` | Arrastrar y soltar con animación y *placeholder* | Cientos de líneas de eventos de ratón |
| Botones subir/bajar junto al *drag and drop* | Alternativa con teclado | Quien no usa ratón no puede reordenar |
| `Dialog` / `MatDialog` | *Focus trap*, `Escape`, foco de vuelta, `aria-hidden` en el resto | Un `<div>` que no es accesible y del que se escapa el foco |
| `Overlay` | Menús y *tooltips* bien posicionados | Desplegables cortados en el borde de la pantalla |
| `mat.theme(...)` y las variables `--mat-sys-*` | Un tema coherente, con modo oscuro | Colores sueltos que no cambian con el modo oscuro |
| Orden y paginación en el servidor (`mat-sort`, `mat-paginator`) | La tabla pide a DRF la página y el orden | Ordenas solo la página que ves (y está mal) |

### Dónde lo verás en Gastos

- ***Virtual scroll* con *infinite scroll*** (`features/movimientos/pages/movimientos/movimientos.ts`, módulo 80): `cdk-virtual-scroll-viewport` sobre los movimientos, con la página siguiente pedida a TanStack Query (`isFetchingNextPage`).
- ***Drag and drop*** (`features/categorias/pages/categorias/categorias.ts`, módulo 80): `cdkDrag` + `cdkDragHandle` + `cdkDragPlaceholder` para reordenar categorías, con *optimistic update* (módulo 52).
- **Confirmaciones** (`shared/components/confirmar/confirmar.ts`, módulo 80): el *service* `Confirmaciones` con `MatDialog` y `cdkFocusInitial`.
- **Tema y tablas** (`styles.scss`, módulo 80, con `mat.theme`; `features/soporte/pages/hogares-soporte/hogares-soporte.ts`, módulo 81, con `mat-table`).

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pones un <code>cdk-virtual-scroll-viewport</code> y no aparece ninguna fila. No hay errores en la consola. ¿Qué miras primero?</summary>

La altura del *viewport*. Sin una altura fija (o `flex: 1` dentro de un contenedor con altura), mide 0 px y no cabe ninguna fila. Después, que la altura real de cada fila coincida con `itemSize`.
</details>

<details>
<summary>2. Tus filas tienen alturas distintas (un concepto largo ocupa dos líneas). ¿Qué haces?</summary>

Mejor forzar una altura fija (texto truncado con `text-overflow: ellipsis`). Si no es posible, existe `autosize` en `@angular/cdk-experimental/scrolling`, experimental y menos eficiente. Con `itemSize` y alturas distintas, las filas saltan.
</details>

<details>
<summary>3. ¿Qué te da el <code>Dialog</code> del CDK que no tendrías con un <code>div</code> con <code>position: fixed</code>?</summary>

El foco atrapado dentro (*focus trap*), cerrar con `Escape` y con clic en el fondo, devolver el foco al elemento que lo abrió, `aria-hidden` en el resto de la página para los lectores de pantalla y un `DialogRef` con el resultado (`closed`). Todo eso es accesibilidad que nadie hace bien a la primera.
</details>

<details>
<summary>4. Una tabla de Material con 25.000 libros paginados en la API. El usuario pulsa "ordenar por fecha". ¿Ordenas en el cliente?</summary>

No: solo tienes la página actual, así que ordenarías 20 libros de 25.000. El orden y la página se piden a DRF (`?ordering=-publicado&page=2`) y, mejor aún, se guardan en la URL (módulo 50). Ojo: `mat-paginator` empieza en 0 y DRF en 1.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: la instalación y las fuentes (§1); del CDK, el *virtual scroll* (§2), el *infinite scroll* con cursor (§3), *drag and drop* (§4), *overlay* y diálogos (§5) y *breakpoints* (§6); de Material, el tema M3 (§7), los *components* de *form* (§8), la tabla con orden y paginación en el servidor (§9), los *snackbars* (§10) y el resto del catálogo (§11). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Instalación

```bash
ng add @angular/material        # instala @angular/cdk y @angular/material (v22), configura el tema y la tipografía
```

> 🔎 **Comprobado:** `ng add` añade a `index.html` dos `<link>` a **Google Fonts** (Roboto y Material Symbols). Con ellos, `ng build` descarga e incrusta las fuentes **durante la compilación**: en un entorno sin acceso a Internet (una CI cerrada, un Docker sin red) falla con `Inlining of fonts failed … returned status code: 403`. Además, cada visita pide las fuentes a Google, un tercero (*third party*); en la UE eso tiene implicaciones de privacidad (RGPD). Alternativa recomendada: sirve las fuentes tú mismo.
>
> ```bash
> npm i @fontsource/roboto        # y quita los <link> de fonts.googleapis.com de index.html
> ```
>
> ```scss
> // styles.scss
> @use '@fontsource/roboto/400' as roboto-400;   // con "as": "400" no es un nombre válido para Sass
> @use '@fontsource/roboto/500' as roboto-500;
> ```
>
> Y un detalle que muerde más tarde: Angular copia las fuentes que referencia el CSS a una carpeta **`media/`** del resultado, la misma ruta que `MEDIA_URL` de Django. En cuanto un *proxy* o nginx mande `/media/…` al *backend* (módulos 57, 58 y 65), las fuentes dan 404. Cámbiale el nombre desde ya en `angular.json` (`projects.frontend.architect.build.options`):
>
> ```json
> "outputPath": { "base": "dist/frontend", "media": "fuentes" },
> ```

Puedes usar **solo el CDK** (con tus propios estilos o Tailwind, módulo 56) o el CDK + Material. En el proyecto final usaremos Material para *forms*, tablas y *dialogs*, y el CDK para el *virtual scroll* y el *drag and drop*.

---

## Parte A · CDK

### 2. *Virtual scroll*: listas enormes sin congelar la página

Pintar 10.000 movimientos bancarios crea 10.000 filas en el DOM: la página se arrastra. El *virtual scroll* pinta **solo las filas visibles** (más un pequeño margen) y las recicla al desplazarse: con 10.000 elementos, en el DOM hay unas 20.

```ts
import { ScrollingModule } from '@angular/cdk/scrolling';

@Component({
  selector: 'app-lista-movimientos',
  imports: [ScrollingModule, CurrencyPipe, DatePipe],
  templateUrl: './lista-movimientos.html',
  styleUrl: './lista-movimientos.scss',
})
export class ListaMovimientos {
  readonly movimientos = input.required<Movimiento[]>();
  protected readonly porId = (_: number, m: Movimiento) => m.id;
}
```

```html
<!-- lista-movimientos.html -->
<cdk-virtual-scroll-viewport itemSize="56" class="viewport">
  <div *cdkVirtualFor="let m of movimientos(); trackBy: porId" class="fila">
    <span>{{ m.fecha | date }}</span>
    <span>{{ m.concepto }}</span>
    <span [class.negativo]="m.importe < 0">{{ m.importe | currency }}</span>
  </div>
</cdk-virtual-scroll-viewport>
```

```scss
// lista-movimientos.scss
.viewport { height: 70vh; }                 /* ⚠️ el viewport necesita una altura */
.fila { height: 56px; display: grid; grid-template-columns: 8rem 1fr 7rem; align-items: center; }
```

- `itemSize` en píxeles: **todas las filas deben medir lo mismo**. Para alturas variables existe el `autosize` experimental (`@angular/cdk-experimental/scrolling`), menos eficiente.
- El *viewport* necesita **altura fija** (o `flex: 1` dentro de un contenedor con altura).
- `minBufferPx`/`maxBufferPx` ajustan cuántas filas extra se pintan fuera de la vista (más = menos parpadeo al hacer *scroll* rápido).
- `*cdkVirtualFor` acepta un array, un Observable o un `DataSource`.

### 3. *Infinite scroll* con *virtual scroll* y *cursor pagination*

Combinado con la *cursor pagination* de DRF (módulo 37): cargar la siguiente página cuando el usuario se acerca al final.

```ts
@Component({
  selector: 'app-movimientos-infinitos',
  imports: [ScrollingModule, CurrencyPipe],
  templateUrl: './movimientos-infinitos.html',
})
export class MovimientosInfinitos {
  private readonly api = inject(MovimientosApi);
  private readonly viewport = viewChild.required(CdkVirtualScrollViewport);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly items = signal<Movimiento[]>([]);
  protected readonly cargando = signal(false);
  private siguiente: string | null = '/api/v1/movimientos/';        // URL con cursor que devuelve DRF
  protected readonly porId = (_: number, m: Movimiento) => m.id;

  constructor() {
    this.cargarMas();
  }

  protected alDesplazar() {
    const restantes = this.items().length - this.viewport().getRenderedRange().end;
    if (restantes < 20) this.cargarMas();                           // a 20 filas del final, pide más
  }

  private cargarMas() {
    if (this.cargando() || !this.siguiente) return;
    this.cargando.set(true);
    this.api.pagina(this.siguiente).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({   // se cancela al salir
      next: (r) => {
        this.items.update((actuales) => [...actuales, ...r.results]);
        this.siguiente = relativa(r.next);                            // ruta + query, sin dominio
        this.cargando.set(false);
      },
      error: () => this.cargando.set(false),
    });
  }
}

const relativa = (url: string | null) => (url ? new URL(url).pathname + new URL(url).search : null);
```

```html
<!-- movimientos-infinitos.html -->
<cdk-virtual-scroll-viewport itemSize="56" class="viewport" (scrolledIndexChange)="alDesplazar()">
  <div *cdkVirtualFor="let m of items(); trackBy: porId" class="fila">{{ m.concepto }} · {{ m.importe | currency }}</div>
  @if (cargando()) { <div class="fila">Cargando…</div> }
</cdk-virtual-scroll-viewport>
```

- `(scrolledIndexChange)` se emite cada vez que cambia la primera fila visible (y trae su índice).
- `getRenderedRange()` devuelve `{ start, end }`: los índices de las filas que están ahora en el DOM. `items().length - end` son las filas cargadas que quedan por debajo; con menos de 20, pedimos la página siguiente. Se usa `end` y no el índice del evento porque el evento da la primera fila visible, no la última.

> ⚠️ **Por qué `relativa(r.next)`:** DRF devuelve `next` **absoluto** (`http://localhost:4200/api/v1/movimientos/?cursor=…`). Los *interceptors* del módulo 51 solo tratan las URL que empiezan por `/api/`: con la absoluta, la segunda página saldría **sin token** y la API respondería 401.

> Con un 503, el `reintentosInterceptor` (módulo 51) repite la *request* antes de dar el error: mientras tanto, la fila "Cargando…" sigue ahí. Es lo esperado.

> Si no necesitas *virtual scroll* (pocas decenas de elementos por página), el *infinite scroll* más simple es un elemento "centinela" al final de la lista observado con `IntersectionObserver`, o `@defer (on viewport)` (módulo 57).

### 4. *Drag and drop*

Reordenar las categorías del hogar, o asignar un movimiento a una categoría arrastrándolo:

```ts
import { CdkDrag, CdkDragDrop, CdkDragHandle, CdkDragPlaceholder, CdkDropList, moveItemInArray } from '@angular/cdk/drag-drop';

@Component({
  selector: 'app-orden-categorias',
  imports: [CdkDropList, CdkDrag, CdkDragHandle, CdkDragPlaceholder],
  templateUrl: './orden-categorias.html',
})
export class OrdenCategorias {
  readonly categorias = model.required<Categoria[]>();
  readonly reordenado = output<number[]>();

  protected soltar(e: CdkDragDrop<Categoria[]>) {
    const copia = [...this.categorias()];
    moveItemInArray(copia, e.previousIndex, e.currentIndex);
    this.categorias.set(copia);
    this.reordenado.emit(copia.map((c) => c.id));                    // el padre guarda el nuevo orden en la API
  }
}
```

```html
<!-- orden-categorias.html -->
<ul cdkDropList (cdkDropListDropped)="soltar($event)" class="lista">
  @for (c of categorias(); track c.id) {
    <li cdkDrag [cdkDragData]="c">
      <span cdkDragHandle aria-label="Arrastrar para reordenar">⠿</span> {{ c.nombre }}
      <div *cdkDragPlaceholder class="hueco"></div>
    </li>
  }
</ul>
```

- Entre listas: `cdkDropListConnectedTo` (o `cdkDropListGroup`) y `transferArrayItem`.
- `cdkDragHandle` (asa), `cdkDragPlaceholder`/`cdkDragPreview` (aspecto al arrastrar), `cdkDragLockAxis="y"`, `cdkDragBoundary`.
- ⚠️ El *drag and drop* **no es accesible por teclado** de serie: ofrece siempre una alternativa (botones "subir/bajar" o un menú "mover a…").

### 5. *Overlay* y *dialogs*

El CDK `Overlay` coloca contenido flotante (menús, *popovers*, *tooltips*) por encima de la página, posicionado respecto a un elemento y con gestión de *scroll*. Un desplegable junto a un botón, con las directivas (`imports: [OverlayModule]`):

```html
<button type="button" cdkOverlayOrigin #origen="cdkOverlayOrigin" (click)="abierto.set(!abierto())">Filtros</button>
<ng-template cdkConnectedOverlay [cdkConnectedOverlayOrigin]="origen" [cdkConnectedOverlayOpen]="abierto()"
             (overlayOutsideClick)="abierto.set(false)">
  <div class="panel-filtros">…</div>
</ng-template>
```

El CDK lo pinta fuera de tu *component*, en un contenedor al final del `<body>`, y lo recoloca si no cabe (por eso no se corta en el borde). `Dialog`, `mat-select` y `MatSnackBar` están hechos sobre esto. Para *modals*, `Dialog` (CDK) o `MatDialog` (Material):

```ts
import { Dialog, DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';

@Component({
  selector: 'app-confirmar',
  templateUrl: './confirmar.html',
})
export class Confirmar {
  protected readonly datos = inject<DatosConfirmar>(DIALOG_DATA);   // titulo, mensaje e ids únicos
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
}

// el service que lo abre (confirmaciones.ts)
let siguiente = 0;

@Service()
export class Confirmaciones {
  private readonly dialog = inject(Dialog);
  preguntar(titulo: string, mensaje: string): Promise<boolean> {
    const n = ++siguiente;                                          // dos diálogos apilados, ids distintos
    const ids = { titulo: `confirmar-titulo-${n}`, mensaje: `confirmar-mensaje-${n}` };
    const ref = this.dialog.open<boolean, DatosConfirmar>(Confirmar, {
      data: { titulo, mensaje, ids },
      role: 'alertdialog',
      ariaLabelledBy: ids.titulo,
      ariaDescribedBy: ids.mensaje,
    });
    return firstValueFrom(ref.closed).then((r) => r === true);
  }
}
```

```html
<!-- confirmar.html -->
<h2 [id]="datos.ids.titulo">{{ datos.titulo }}</h2>
<p [id]="datos.ids.mensaje">{{ datos.mensaje }}</p>
<button type="button" (click)="ref.close(false)">Cancelar</button>
<button type="button" (click)="ref.close(true)" cdkFocusInitial>Confirmar</button>
```

El *role* y los `aria-*` van en la **configuración** de `open()`, no en el *host* de `Confirmar`: el contenedor que crea el CDK (`cdk-dialog-container`) ya es el elemento con `role="dialog"` y lo enlaza con `aria-labelledby`. Si `Confirmar` pusiera su propio `role="alertdialog"`, el lector de pantalla encontraría un diálogo dentro de otro. `alertdialog` es el *role* de una confirmación que interrumpe ("¿Borrar?"), y `ariaDescribedBy` hace que se lea también el mensaje. Los ids llevan un contador porque dos confirmaciones apiladas no pueden compartir `id`.

El CDK se encarga de lo difícil: **atrapar el foco** (*focus trap*) dentro del *dialog*, devolverlo al elemento que lo abrió al cerrar, cerrar con `Escape` y con clic en el fondo, y ocultar el resto de la página a los lectores de pantalla (*screen readers*) (`aria-hidden="true"` en lo que hay fuera). 🔎 `aria-modal` está **desactivado por defecto** en el `Dialog` del CDK, porque interfiere con otros *overlays* como `mat-select` y es redundante con el `aria-hidden`; si lo quieres, `open(…, { ariaModal: true })`.

### 6. *Breakpoints* y otras utilidades

`observe()` recibe *media queries*: las constantes `Breakpoints.XSmall` (menos de 600 px) o `Small` (de 600 a 959 px), o una cadena propia como `'(max-width: 768px)'`. Emite `{ matches }` cada vez que cambia, y `toSignal` lo convierte en un *signal* para el *template*. Úsalo solo cuando el TypeScript necesita saberlo (el modo de un `mat-sidenav`); para cambiar estilos, CSS (módulo 56).

```ts
import { BreakpointObserver, Breakpoints } from '@angular/cdk/layout';

protected readonly esMovil = toSignal(
  inject(BreakpointObserver).observe([Breakpoints.XSmall, Breakpoints.Small]).pipe(map((r) => r.matches)),
  { initialValue: false },
);
```

Más piezas del CDK: `A11yModule` (`cdkTrapFocus`, `LiveAnnouncer` para anunciar cambios a lectores de pantalla, `FocusMonitor`), `ClipboardModule` (`cdkCopyToClipboard`), `TextFieldModule` (`cdkTextareaAutosize`), `Platform`, `CdkTable` (tabla sin estilos), `CdkStepper`, `CdkMenu`, `CdkListbox`. Y `@angular/aria` (módulo 59) para patrones ARIA (*Accessible Rich Internet Applications*) completos.

---

## Parte B · Angular Material

### 7. *Theme* (Material 3)

```scss
// src/styles.scss
@use '@angular/material' as mat;

html {
  color-scheme: light dark;                    /* claro u oscuro según el sistema */
  @include mat.theme((
    color: (primary: mat.$azure-palette, tertiary: mat.$orange-palette),
    typography: Roboto,
    density: 0,
  ));
}

body { margin: 0; font-family: var(--mat-sys-body-large-font); background: var(--mat-sys-surface); color: var(--mat-sys-on-surface); }
```

- `mat.theme` genera ***CSS custom properties*** del sistema (`--mat-sys-primary`, `--mat-sys-surface`, `--mat-sys-body-large-font`…). Úsalas también en tus *components* para que todo sea coherente y cambie con el modo oscuro.
- `color-scheme: light dark` hace que el *theme* siga la preferencia del sistema; con `color-scheme: dark` lo fuerzas.
- Personalizar un *component* concreto: `@include mat.button-overrides((filled-container-color: …))` en vez de pelearse con sus clases internas.

Los nombres de Material 3, que salen después en los módulos 56 y 59:

| Nombre | Qué es |
|---|---|
| `primary` | El color de marca: botones principales |
| `tertiary` | El color de acento |
| `surface` / `surface-container` | Los fondos: de la página y de las tarjetas |
| `on-X` (`on-primary`, `on-surface`) | El color del texto que va **encima** de X, con el contraste garantizado |
| `outline` / `outline-variant` | Los bordes |

`density: 0` es el tamaño normal; los valores negativos (`-1`, `-2`) compactan los *components*.

### 8. *Components* de *form*

```ts
imports: [MatFormFieldModule, MatInputModule, MatSelectModule, MatDatepickerModule, MatButtonModule, FormField]
providers: [provideNativeDateAdapter()]
```

El *datepicker* necesita saber cómo crear y formatear fechas: `provideNativeDateAdapter()` usa `Date` e `Intl`.

```html
<mat-form-field appearance="outline">
  <mat-label>Comercio</mat-label>
  <input matInput [formField]="f.comercio" autocomplete="off" />
  @if (f.comercio().touched() && f.comercio().invalid()) {
    <mat-error>{{ f.comercio().errors()[0].message }}</mat-error>
  }
</mat-form-field>

<mat-form-field>
  <mat-label>Categoría</mat-label>
  <mat-select [formField]="f.categoria">
    @for (c of categorias(); track c.id) { <mat-option [value]="c.id">{{ c.nombre }}</mat-option> }
  </mat-select>
</mat-form-field>

<mat-form-field>
  <mat-label>Fecha</mat-label>
  <input matInput [matDatepicker]="dp" [formField]="f.fecha" />
  <mat-datepicker-toggle matIconSuffix [for]="dp" />
  <mat-datepicker #dp />
</mat-form-field>

<button matButton="filled" type="submit" [disabled]="f().submitting()">Guardar</button>
```

> 📝 Los textos de los *components* vienen en inglés. Para el *paginator*, sustituye `MatPaginatorIntl` (en los `providers` del *component* o de su *route*, **no** en `app.config.ts`: importar algo de `@angular/material/paginator` desde el arranque mete el *paginator* entero en el *bundle* inicial, unos 385 kB más, medido en la solución): `{ provide: MatPaginatorIntl, useClass: PaginadorEnEspanol }`, con `itemsPerPageLabel`, `nextPageLabel` y `getRangeLabel` en español (en la solución del ejercicio).

> 📝 Desde v20 los botones se declaran con `matButton="filled" | "outlined" | "text" | "elevated" | "tonal"` (antes `mat-flat-button`, `mat-stroked-button`…, que siguen funcionando).

### 9. Tabla con *sorting* y *pagination* **en el servidor**

Lo habitual con una API: la tabla no ordena ni pagina en memoria, sino que **pide** a DRF la página y el orden (módulo 37).

```ts
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatSortModule, Sort } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'app-tabla-gastos',
  imports: [MatTableModule, MatSortModule, MatPaginatorModule, MatProgressBarModule, RouterLink, CurrencyPipe, DatePipe],
  templateUrl: './tabla-gastos.html',
})
export class TablaGastos {
  protected readonly columnas = ['fecha', 'concepto', 'importe'];
  protected readonly pagina = signal(1);
  protected readonly tamano = signal(20);
  protected readonly ordering = signal('-fecha');
  protected readonly campoOrden = computed(() => this.ordering().replace('-', ''));
  protected readonly direccion = computed(() => (this.ordering().startsWith('-') ? 'desc' : 'asc'));

  protected readonly gastos = httpResource<Paginado<Gasto>>(() => ({
    url: '/api/v1/gastos/',
    params: { page: this.pagina(), page_size: this.tamano(), ordering: this.ordering() },
  }));
  protected readonly filas = computed(() => (this.gastos.hasValue() ? this.gastos.value().results : []));
  protected readonly total = computed(() => (this.gastos.hasValue() ? this.gastos.value().count : 0));

  protected ordenar(s: Sort) {
    this.ordering.set(s.direction ? (s.direction === 'desc' ? '-' : '') + s.active : '-fecha');
    this.pagina.set(1);
  }
  protected paginar(e: PageEvent) {
    this.pagina.set(e.pageIndex + 1);          // mat-paginator empieza en 0; DRF en 1
    this.tamano.set(e.pageSize);
  }
}
```

```html
<!-- tabla-gastos.html -->
@if (gastos.isLoading()) { <mat-progress-bar mode="indeterminate" /> }
<table mat-table [dataSource]="filas()" matSort (matSortChange)="ordenar($event)" [matSortActive]="campoOrden()" [matSortDirection]="direccion()">
  <ng-container matColumnDef="fecha">
    <th mat-header-cell *matHeaderCellDef mat-sort-header>Fecha</th>
    <td mat-cell *matCellDef="let g">{{ g.fecha | date }}</td>
  </ng-container>
  <ng-container matColumnDef="concepto">
    <th mat-header-cell *matHeaderCellDef>Concepto</th>
    <!-- la fila se abre con un enlace en la celda: alcanzable con Tab y Enter, no solo con el ratón -->
    <td mat-cell *matCellDef="let g"><a [routerLink]="['/gastos', g.id]">{{ g.concepto }}</a></td>
  </ng-container>
  <ng-container matColumnDef="importe">
    <th mat-header-cell *matHeaderCellDef mat-sort-header arrowPosition="before">Importe</th>
    <td mat-cell *matCellDef="let g" class="num">{{ g.importe | currency }}</td>
  </ng-container>
  <tr mat-header-row *matHeaderRowDef="columnas"></tr>
  <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
  <tr class="mat-mdc-no-data-row" *matNoDataRow><td [attr.colspan]="columnas.length">Sin gastos</td></tr>
</table>
<mat-paginator [length]="total()" [pageIndex]="pagina() - 1" [pageSize]="tamano()" [pageSizeOptions]="[20, 50, 100]"
               (page)="paginar($event)" showFirstLastButtons />
```

- Cada `<ng-container matColumnDef="x">` define **una** columna: su cabecera (`*matHeaderCellDef`) y su celda (`*matCellDef="let g"`, donde `g` es la fila).
- `columnas` dice cuáles se pintan y en qué orden; `*matHeaderRowDef` y `*matRowDef` las aplican.
- `mat-sort-header` hace la cabecera clicable y emite `matSortChange` con `{ active: 'fecha', direction: 'asc' | 'desc' | '' }`. `active` es el nombre de `matColumnDef`, y por eso se llama igual que el campo de `?ordering=` de DRF. El tercer clic da `''` (sin orden), y `ordenar()` vuelve al orden por defecto, `'-fecha'`.
- `*matNoDataRow` es la fila que se ve cuando no hay datos.

En el proyecto real, `pagina`/`tamano`/`ordering` vendrán de los *query params* (módulo 50). Para tablas muy largas sin *paginator*, `MatTable` puede combinarse con *virtual scroll* (`cdk-virtual-scroll-viewport` + `CdkVirtualForOf` sobre las filas) o usar directamente el *virtual scroll* con un diseño de filas en `grid`.

### 10. Avisos (*snackbar*)

Dos opciones válidas. La biblioteca conserva sus avisos propios (módulo 51); con Material, el mismo *service* podría ser un *wrapper* de `MatSnackBar` con la misma interfaz:

```ts
@Service()
export class Avisos {
  private readonly snack = inject(MatSnackBar);
  exito(m: string) { this.snack.open(m, 'Cerrar', { duration: 3000, panelClass: 'aviso-exito' }); }
  error(m: string) { this.snack.open(m, 'Cerrar', { panelClass: 'aviso-error', politeness: 'assertive' }); }   // sin duration: se cierra a mano
  info(m: string) { this.snack.open(m, undefined, { duration: 3000 }); }
}
```

Son las mismas decisiones que los avisos propios: los errores, *assertive* (como `role="alert"`) y sin cierre automático; el resto, *polite* y temporales. Las diferencias:

| | Avisos propios | `MatSnackBar` |
|---|---|---|
| Cuántos a la vez | Se apilan | Uno: el siguiente sustituye al anterior |
| Peso en el *bundle* inicial | Ninguno | Arrastra el `Overlay` del CDK, porque `Avisos` lo usa el *interceptor* de errores, que se carga al arrancar |
| Dónde se usa en el curso | Toda la biblioteca | El aviso de versión nueva (módulo 61), cargado con `injectAsync` |

### 11. Otros *components* útiles

`MatSidenav` (menú lateral del *layout*), `MatToolbar`, `MatMenu`, `MatTabs`, `MatChips` (etiquetas), `MatAutocomplete` (buscador de comercios), `MatDatepicker` con rango (filtro de fechas), `MatStepper` (asistente de importación de extractos), `MatProgressBar`, `MatTooltip`, `MatBadge` (notificaciones sin leer), `MatTimepicker` (v19+).

---

## ❌ Errores típicos

- `*ngFor` con 5.000 filas en vez de *virtual scroll*.
- `cdk-virtual-scroll-viewport` sin altura (no pinta nada) o con filas de alturas distintas a `itemSize`.
- Ordenar/paginar en el cliente datos que vienen paginados del servidor (solo ordenas la página actual).
- Olvidar que `mat-paginator` empieza en 0 y DRF en 1.
- *Drag and drop* sin alternativa de teclado.
- *Dialogs* hechos a mano sin gestión de foco ni `Escape`.
- Sobrescribir clases internas `.mdc-…` de Material en vez de usar los *overrides* y las variables del *theme*.

---

## 🏋️ Ejercicio

1. Instala Material con un *theme* propio (azul + naranja) y modo oscuro automático.
2. Genera 10.000 movimientos de prueba y píntalos primero con `@for` (mide con *Performance*) y luego con *virtual scroll*; compara el número de nodos del DOM.
3. Implementa el *infinite scroll* con la *cursor pagination* del módulo 37.
4. Haz la tabla de préstamos con `MatTable`, *sorting* y *pagination* en el servidor y *state* en la URL. (En la biblioteca, los préstamos usan *cursor pagination* y no admiten `?ordering=`: hazla con los **libros**.)
5. Reordena las categorías con *drag and drop* (y botones subir/bajar para teclado) y guarda el orden en la API.
6. Crea el *service* `Confirmaciones` con el `Dialog` del CDK y úsalo antes de borrar un gasto.
<details>
<summary>Solución</summary>

**1. Material con *theme* azul + naranja y modo oscuro automático:**

```bash
ng add @angular/material --skip-confirmation --defaults
npm i @fontsource/roboto       # Roboto desde nuestro dominio (ver el aviso del §1)
```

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

body {
  margin: 0;
  height: 100%;
  background: var(--mat-sys-surface);
  color: var(--mat-sys-on-surface);
  font: var(--mat-sys-body-medium);
}
```

`index.html` queda sin los `<link>` a Google Fonts (y con `lang="es"`).

**2. 10.000 movimientos: `@for` frente a *virtual scroll*** (`/labs/movimientos`):

```ts
// labs/movimientos/movimientos-lab.ts
import { ScrollingModule } from '@angular/cdk/scrolling';
import { CurrencyPipe, DatePipe } from '@angular/common';
import { Component, signal } from '@angular/core';

export interface Movimiento {
  id: number;
  fecha: string;
  concepto: string;
  importe: number;
}

const CONCEPTOS = ['Mercadona', 'Nómina', 'Gasolinera', 'Luz', 'Amazon', 'Farmacia', 'Bizum'];
export function generarMovimientos(n: number): Movimiento[] {
  return Array.from({ length: n }, (_, i) => ({
    id: i + 1,
    fecha: new Date(Date.UTC(2026, 0, 1) + i * 3_600_000).toISOString(),
    concepto: `${CONCEPTOS[i % CONCEPTOS.length]} #${i + 1}`,
    importe: i % 7 === 1 ? 1850 : -((i * 37) % 200) - 1.5,
  }));
}

/** Ejercicio 2: 10.000 filas con @for frente a virtual scroll. */
@Component({
  selector: 'app-movimientos-lab',
  imports: [ScrollingModule, CurrencyPipe, DatePipe],
  templateUrl: './movimientos-lab.html',
  styleUrl: './movimientos-lab.scss',
})
export default class MovimientosLab {
  protected readonly movimientos = generarMovimientos(10_000);
  protected readonly modo = signal<'nada' | 'for' | 'virtual'>('nada');
  protected readonly porId = (_: number, m: Movimiento) => m.id;
}
```

```html
<!-- labs/movimientos/movimientos-lab.html -->
<h1>10.000 movimientos</h1>
<button id="modo-for" type="button" (click)="modo.set('for')">Pintar con &#64;for</button>
<button id="modo-virtual" type="button" (click)="modo.set('virtual')">Virtual scroll</button>
@switch (modo()) {
  @case ('for') {
    <div class="viewport lista-for">
      @for (m of movimientos; track m.id) {
        <div class="fila">
          <span>{{ m.fecha | date }}</span
          ><span>{{ m.concepto }}</span>
          <span [class.negativo]="m.importe < 0">{{ m.importe | currency }}</span>
        </div>
      }
    </div>
  }
  @case ('virtual') {
    <cdk-virtual-scroll-viewport itemSize="56" class="viewport">
      <div *cdkVirtualFor="let m of movimientos; trackBy: porId" class="fila">
        <span>{{ m.fecha | date }}</span
        ><span>{{ m.concepto }}</span>
        <span [class.negativo]="m.importe < 0">{{ m.importe | currency }}</span>
      </div>
    </cdk-virtual-scroll-viewport>
  }
}
```

```scss
// labs/movimientos/movimientos-lab.scss
.viewport {
  height: 70vh;
  overflow: auto;
  display: block;
} /* ⚠️ el viewport necesita una altura */
.fila {
  height: 56px;
  display: grid;
  grid-template-columns: 8rem 1fr 7rem;
  align-items: center;
}
.negativo {
  color: var(--mat-sys-error);
}
```

**3. *Infinite scroll* con cursor** (`/prestamos/historial`), con la URL `next` convertida en relativa para que lleve el token. La página pide cada página a `PrestamosApi.pagina(url)` (sin `HttpClient`), y `relativa()` vive junto a `cursorDe()` en `core/prestamos/prestamos-api.ts`:

```ts
// core/prestamos/prestamos-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';
import { Prestamo, PaginaPrestamos } from '../api/tipos';
import { ConsultaPrestamos } from './interfaces/prestamos.models';
import { APP_CONFIG } from '../config';

/** Los préstamos usan paginación por CURSOR (módulo 37): next/previous, sin números de página. */
@Service()
export class PrestamosApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)
  /** El principio del historial: las páginas siguientes llegan en "next". */
  readonly primeraPagina = `${this.base}/prestamos/`;

  listar(c: ConsultaPrestamos): Observable<PaginaPrestamos> {
    const params: Record<string, string> = {};
    if (c.estado) params['estado'] = c.estado;
    if (c.cursor) params['cursor'] = c.cursor;
    const url = c.vencidos ? `${this.base}/prestamos/vencidos/` : `${this.base}/prestamos/`;
    return this.http.get<PaginaPrestamos>(url, { params });
  }

  /** Una página a partir de la URL "next" de la anterior (paginación por cursor). */
  pagina(url: string): Observable<PaginaPrestamos> {
    return this.http.get<PaginaPrestamos>(url);
  }

  devolver(id: number): Observable<Prestamo> {
    return this.http.post<Prestamo>(`${this.base}/prestamos/${id}/devolver/`, null);
  }
}

/** Saca el cursor de la URL "next"/"previous" que devuelve DRF. */
export function cursorDe(url: string | null | undefined): string | null {
  return url ? new URL(url, 'http://x').searchParams.get('cursor') : null;
}

/**
 * DRF devuelve "next" ABSOLUTA (http://localhost:4200/api/v1/prestamos/?cursor=…). Los interceptores
 * solo tratan las URL que empiezan por /api/: con la absoluta, la petición saldría SIN token.
 */
export function relativa(url: string | null | undefined): string | null {
  if (!url) return null;
  const u = new URL(url, location.origin);
  return u.pathname + u.search;
}
```

```ts
// features/prestamos/pages/historial-prestamos/historial-prestamos.ts
import { CdkVirtualScrollViewport, ScrollingModule } from '@angular/cdk/scrolling';
import { DatePipe } from '@angular/common';
import { Component, DestroyRef, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Prestamo } from '../../../../core/api/tipos';
import { PrestamosApi, relativa } from '../../../../core/prestamos/prestamos-api';

/** Ejercicio 3: scroll infinito + virtual scroll sobre la paginación por cursor de DRF. */
@Component({
  selector: 'app-historial-prestamos',
  imports: [ScrollingModule, DatePipe],
  templateUrl: './historial-prestamos.html',
  styleUrl: './historial-prestamos.scss',
})
export default class HistorialPrestamos {
  private readonly api = inject(PrestamosApi);
  private readonly viewport = viewChild.required(CdkVirtualScrollViewport);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly items = signal<Prestamo[]>([]);
  protected readonly cargando = signal(false);
  protected siguiente: string | null = this.api.primeraPagina;
  protected readonly porId = (_: number, p: Prestamo) => p.id;

  constructor() {
    this.cargarMas();
  }

  protected alDesplazar(): void {
    const restantes = this.items().length - this.viewport().getRenderedRange().end;
    if (restantes < 20) this.cargarMas(); // a 20 filas del final, pide más
  }

  private cargarMas(): void {
    if (this.cargando() || !this.siguiente) return;
    this.cargando.set(true);
    // si el usuario se va a mitad de carga, la request se cancela (módulo 48). Un 503 se reintenta
    // (reintentosInterceptor, módulo 51): mientras tanto, la fila "Cargando…" sigue ahí
    this.api
      .pagina(this.siguiente)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (r) => {
          this.items.update((actuales) => [...actuales, ...r.results]);
          this.siguiente = relativa(r.next);
          this.cargando.set(false);
        },
        error: () => this.cargando.set(false),
      });
  }
}
```

```html
<!-- features/prestamos/pages/historial-prestamos/historial-prestamos.html -->
<h1>Historial de préstamos</h1>
<p class="contador">{{ items().length }} cargados{{ siguiente ? '' : ' (todos)' }}</p>
<cdk-virtual-scroll-viewport itemSize="48" class="viewport" (scrolledIndexChange)="alDesplazar()">
  <div *cdkVirtualFor="let p of items(); trackBy: porId" class="fila">
    {{ p.fecha_inicio | date }} · {{ p.libro.titulo }} · {{ p.estado }}
  </div>
  @if (cargando()) {
    <div class="fila" aria-busy="true">Cargando…</div>
  }
</cdk-virtual-scroll-viewport>
```

```scss
// features/prestamos/pages/historial-prestamos/historial-prestamos.scss
.viewport {
  height: 60vh;
}
.fila {
  height: 48px;
  display: flex;
  align-items: center;
}
```

**4. Tabla con `MatTable`** (`/catalogo/tabla`), con el *state* en la URL y el *paginator* en español:

```ts
// features/catalogo/pages/tabla-libros/tabla-libros.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, numberAttribute } from '@angular/core';
import { MatPaginatorIntl, MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { PaginadorEnEspanol } from '../../../../core/paginador-es';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSortModule, Sort, SortDirection } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { Router, RouterLink } from '@angular/router';
import { CatalogoApi } from '../../services/catalogo-api';
import { CONFIG_CATALOGO } from '../../catalogo.config';

/**
 * Ejercicio 4: tabla con orden y paginación EN EL SERVIDOR y el estado en la URL.
 * (Con los libros: los préstamos usan paginación por cursor, sin números de página ni ?ordering=.)
 */
@Component({
  selector: 'app-tabla-libros',
  // aquí y no en app.config: importar algo de @angular/material/paginator en app.config
  // mete todo el paginador (y mat-select, mat-form-field, @angular/forms…) en el bundle inicial
  providers: [{ provide: MatPaginatorIntl, useClass: PaginadorEnEspanol }],
  imports: [
    MatTableModule,
    MatSortModule,
    MatPaginatorModule,
    MatProgressBarModule,
    DatePipe,
    RouterLink,
  ],
  templateUrl: './tabla-libros.html',
})
export default class TablaLibros {
  private readonly router = inject(Router);
  protected readonly columnas = ['titulo', 'autores', 'publicado', 'ejemplares_disponibles'];

  // estado en la URL: ?page=2&page_size=50&ordering=-publicado
  readonly page = input(1, { transform: (v: unknown) => numberAttribute(v, 1) });
  private readonly tamanoPagina = inject(CONFIG_CATALOGO).tamanoPagina;
  readonly page_size = input(this.tamanoPagina, {
    transform: (v: unknown) => numberAttribute(v, this.tamanoPagina),
  });
  readonly ordering = input('titulo', { transform: (v: string | undefined) => v || 'titulo' });

  protected readonly campoOrden = computed(() => this.ordering().replace('-', ''));
  protected readonly direccion = computed<SortDirection>(() =>
    this.ordering().startsWith('-') ? 'desc' : 'asc',
  );

  protected readonly libros = inject(CatalogoApi).librosResource(
    computed(() => ({ page: this.page(), page_size: this.page_size(), ordering: this.ordering() })),
  );
  protected readonly filas = computed(() =>
    this.libros.hasValue() ? this.libros.value().results : [],
  );
  protected readonly total = computed(() =>
    this.libros.hasValue() ? this.libros.value().count : 0,
  );

  protected ordenar(s: Sort): void {
    const ordering = s.direction ? (s.direction === 'desc' ? '-' : '') + s.active : null;
    this.navegar({ ordering, page: null }); // al cambiar el orden, vuelta a la página 1
  }

  protected paginar(e: PageEvent): void {
    // mat-paginator empieza en 0; DRF, en 1
    this.navegar({ page: e.pageIndex + 1, page_size: e.pageSize });
  }

  private navegar(queryParams: Record<string, string | number | null>): void {
    this.router.navigate([], { queryParams, queryParamsHandling: 'merge' });
  }
}
```

```html
<!-- features/catalogo/pages/tabla-libros/tabla-libros.html -->
<h1>Catálogo (tabla)</h1>
@if (libros.isLoading()) {
  <mat-progress-bar mode="indeterminate" />
}
<table
  mat-table
  [dataSource]="filas()"
  matSort
  (matSortChange)="ordenar($event)"
  [matSortActive]="campoOrden()"
  [matSortDirection]="direccion()"
>
  <ng-container matColumnDef="titulo">
    <th mat-header-cell *matHeaderCellDef mat-sort-header>Título</th>
    <td mat-cell *matCellDef="let l">
      <a [routerLink]="['/catalogo/libros', l.id]">{{ l.titulo }}</a>
    </td>
  </ng-container>
  <ng-container matColumnDef="autores">
    <th mat-header-cell *matHeaderCellDef>Autores</th>
    <td mat-cell *matCellDef="let l">{{ l.autores.join(', ') }}</td>
  </ng-container>
  <ng-container matColumnDef="publicado">
    <th mat-header-cell *matHeaderCellDef mat-sort-header>Publicado</th>
    <td mat-cell *matCellDef="let l">{{ l.publicado | date: 'yyyy' }}</td>
  </ng-container>
  <ng-container matColumnDef="ejemplares_disponibles">
    <th mat-header-cell *matHeaderCellDef mat-sort-header arrowPosition="before">Disponibles</th>
    <td mat-cell *matCellDef="let l" class="num">{{ l.ejemplares_disponibles }}</td>
  </ng-container>
  <tr mat-header-row *matHeaderRowDef="columnas"></tr>
  <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
  <tr class="mat-mdc-no-data-row" *matNoDataRow>
    <td [attr.colspan]="columnas.length">Sin libros</td>
  </tr>
</table>
<mat-paginator
  [length]="total()"
  [pageIndex]="page() - 1"
  [pageSize]="page_size()"
  [pageSizeOptions]="[20, 50, 100]"
  (page)="paginar($event)"
  showFirstLastButtons
/>
```

```ts
// core/paginador-es.ts
import { Injectable } from '@angular/core';
import { MatPaginatorIntl } from '@angular/material/paginator';

/** Los textos de mat-paginator vienen en inglés ("1 – 20 of 45"): se traducen sustituyendo su servicio. */
@Injectable()
export class PaginadorEnEspanol extends MatPaginatorIntl {
  override itemsPerPageLabel = 'Por página';
  override nextPageLabel = 'Página siguiente';
  override previousPageLabel = 'Página anterior';
  override firstPageLabel = 'Primera página';
  override lastPageLabel = 'Última página';
  override getRangeLabel = (pagina: number, tamano: number, total: number): string => {
    if (total === 0) return `0 de ${total}`;
    const inicio = pagina * tamano;
    return `${inicio + 1} – ${Math.min(inicio + tamano, total)} de ${total.toLocaleString('es')}`;
  };
}
```

> 🔎 **Comprobado:** por eso el *provider* va en el *component*. Con `{ provide: MatPaginatorIntl, … }` en `app.config.ts`, el *bundle* inicial pasa de 471 kB a **858 kB**. Importar *cualquier cosa* de `@angular/material/paginator` desde el arranque arrastra el módulo entero (el *paginator*, `mat-select`, `mat-form-field`, `@angular/forms`…) a un *chunk* que se carga al inicio, aunque la tabla sea una *lazy route*. En los `providers` del propio *component* (o de su *route*), todo eso vuelve al *lazy loading*.

**5. Orden de las categorías con *drag and drop* y con teclado.** El orden se guarda en la API de gastos simulada (`guardarOrden(ids)`), desde la página de gastos:

```ts
// features/gastos/components/orden-categorias/orden-categorias.ts
import {
  CdkDrag,
  CdkDragDrop,
  CdkDragHandle,
  CdkDragPlaceholder,
  CdkDropList,
  moveItemInArray,
} from '@angular/cdk/drag-drop';
import { Component, model, output } from '@angular/core';
import { Categoria } from '../../interfaces/gastos.models';

/** Ejercicio 5: reordenar con drag and drop… y con botones (el arrastre no es accesible por teclado). */
@Component({
  selector: 'app-orden-categorias',
  imports: [CdkDropList, CdkDrag, CdkDragHandle, CdkDragPlaceholder],
  templateUrl: './orden-categorias.html',
  styleUrl: './orden-categorias.scss',
})
export class OrdenCategorias {
  readonly categorias = model.required<Categoria[]>();
  readonly reordenado = output<number[]>();

  protected soltar(e: CdkDragDrop<Categoria[]>): void {
    this.mover(e.previousIndex, e.currentIndex);
  }

  protected mover(desde: number, hasta: number): void {
    if (desde === hasta) return;
    const copia = [...this.categorias()];
    moveItemInArray(copia, desde, hasta);
    this.categorias.set(copia);
    this.reordenado.emit(copia.map((c) => c.id)); // el padre guarda el nuevo orden en la API
  }
}
```

```html
<!-- features/gastos/components/orden-categorias/orden-categorias.html -->
<ul cdkDropList cdkDropListLockAxis="y" (cdkDropListDropped)="soltar($event)" class="lista">
  @for (c of categorias(); track c.id; let i = $index, primero = $first, ultimo = $last) {
    <li cdkDrag [cdkDragData]="c">
      <span cdkDragHandle aria-hidden="true">⠿</span>
      <span class="nombre">{{ c.nombre }}</span>
      <button
        type="button"
        [disabled]="primero"
        (click)="mover(i, i - 1)"
        [attr.aria-label]="'Subir ' + c.nombre"
      >
        ↑
      </button>
      <button
        type="button"
        [disabled]="ultimo"
        (click)="mover(i, i + 1)"
        [attr.aria-label]="'Bajar ' + c.nombre"
      >
        ↓
      </button>
      <div *cdkDragPlaceholder class="hueco"></div>
    </li>
  }
</ul>
```

```scss
// features/gastos/components/orden-categorias/orden-categorias.scss
.lista {
  list-style: none;
  padding: 0;
  max-width: 20rem;
}
li {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  padding: 0.5rem;
  background: var(--mat-sys-surface-container);
  margin-bottom: 4px;
}
.nombre {
  flex: 1;
}
[cdkDragHandle] {
  cursor: grab;
}
.hueco {
  height: 2.5rem;
  border: 2px dashed var(--mat-sys-outline);
}
```

```html
<!-- gastos-page.html -->
<app-orden-categorias [(categorias)]="categorias" (reordenado)="guardarOrden($event)" />
```

**6. `Confirmaciones` con el `Dialog` del CDK**, usado antes de borrar un gasto. El *service* del módulo 50 (`confirm()` del navegador) pasa a abrir un diálogo; quien pregunta no cambia. Lo que recibe el diálogo lo comparten él y el *service*, sin dominio: a `shared/interfaces/`:

```ts
// shared/interfaces/datos-confirmar.ts
export interface DatosConfirmar {
  titulo: string;
  mensaje: string;
  /** Ids únicos del título y del mensaje: el contenedor del CDK los enlaza con aria-labelledby/-describedby. */
  ids: { titulo: string; mensaje: string };
}
```

```ts
// shared/components/confirmar/confirmar.ts
import { DIALOG_DATA, DialogRef } from '@angular/cdk/dialog';
import { Component, inject } from '@angular/core';
import { DatosConfirmar } from '../../interfaces/datos-confirmar';

/** El contenido del diálogo. El role (alertdialog) y los aria-* los pone el contenedor del CDK. */
@Component({
  selector: 'app-confirmar',
  templateUrl: './confirmar.html',
  styleUrl: './confirmar.scss',
})
export class Confirmar {
  protected readonly datos = inject<DatosConfirmar>(DIALOG_DATA);
  protected readonly ref = inject<DialogRef<boolean>>(DialogRef);
}
```

```html
<!-- shared/components/confirmar/confirmar.html -->
<h2 [id]="datos.ids.titulo">{{ datos.titulo }}</h2>
<p [id]="datos.ids.mensaje">{{ datos.mensaje }}</p>
<button type="button" (click)="ref.close(false)">Cancelar</button>
<button type="button" class="confirmar" (click)="ref.close(true)" cdkFocusInitial>Confirmar</button>
```

```scss
// shared/components/confirmar/confirmar.scss
:host {
  display: block;
  padding: 1.5rem;
  background: var(--mat-sys-surface-container-high);
  border-radius: 12px;
}
```

El *service* que abre el diálogo va en su propio archivo, en la misma carpeta: `Confirmar` es el *component* del diálogo y `Confirmaciones`, el *service* que usa cualquiera:

```ts
// shared/components/confirmar/confirmaciones.ts
import { Dialog } from '@angular/cdk/dialog';
import { inject, Service } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { Confirmar } from './confirmar';
import { DatosConfirmar } from '../../interfaces/datos-confirmar';

let siguiente = 0;

/** Ejercicio 6: confirmaciones con el Dialog del CDK (foco atrapado, Escape, el resto oculto a los lectores…). */
@Service()
export class Confirmaciones {
  private readonly dialog = inject(Dialog);

  preguntar(titulo: string, mensaje: string): Promise<boolean> {
    const n = ++siguiente; // dos diálogos apilados no pueden compartir id
    const ids = { titulo: `confirmar-titulo-${n}`, mensaje: `confirmar-mensaje-${n}` };
    const ref = this.dialog.open<boolean, DatosConfirmar>(Confirmar, {
      data: { titulo, mensaje, ids },
      // en la config, no en el host de Confirmar: el contenedor del CDK ya es el role="dialog";
      // otro role dentro sería un diálogo dentro de otro para el lector de pantalla
      role: 'alertdialog',
      ariaLabelledBy: ids.titulo,
      ariaDescribedBy: ids.mensaje,
    });
    return firstValueFrom(ref.closed).then((r) => r === true); // Escape o clic fuera → undefined → false
  }
}
```

El *guard* `cambiosSinGuardarGuard` (módulo 50) sigue preguntando a `Confirmaciones`, pero ahora la pide con `injectAsync`: el *guard* está en la carga inicial (lo importan las *routes*) y el `Dialog` del CDK añadiría unos 115 kB al *bundle* inicial (de 432 a 547 kB, y `ng build` falla por el presupuesto de 500 kB). Así solo se descarga cuando hay algo que preguntar:

```ts
// core/auth/guards.ts
export interface ConCambios {
  tieneCambios: () => boolean;
}

/**
 * Un CanDeactivateFn puede devolver una Promise: la navegación espera a que el usuario conteste.
 * injectAsync: el guard está en la carga inicial y el Dialog del CDK (~115 kB) no hace falta hasta
 * que hay algo que preguntar.
 */
export const cambiosSinGuardarGuard: CanDeactivateFn<ConCambios> = async (componente) => {
  if (!componente.tieneCambios()) return true;
  const confirmaciones = await injectAsync(() =>
    import('../../shared/components/confirmar/confirmaciones').then((m) => m.Confirmaciones),
  )();
  return confirmaciones.preguntar(
    'Cambios sin guardar',
    'Tienes cambios sin guardar. ¿Salir igualmente?',
  );
};
```

Los tests del formulario y de las *routes* sustituyen `Confirmaciones` por una respuesta preparada (`{ provide: Confirmaciones, useValue: { preguntar } }` o `vi.spyOn(TestBed.inject(Confirmaciones), 'preguntar')`): `injectAsync` resuelve la *class* y se la pide al *injector*, que devuelve el sustituto.

```ts
// listado-gastos.ts
async borrar(g: GastoSimple): Promise<void> {
  const ok = await this.confirmaciones.preguntar('Borrar gasto', `¿Borrar «${g.concepto}»?`);
  if (!ok) return;
  await firstValueFrom(this.api.borrar(g.id));
  this.eventos.notificarGuardado(g); // "algo ha cambiado": el listado se recarga
}
```

**Tests:**

```ts
// features/catalogo/pages/tabla-libros/tabla-libros.spec.ts
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { MatPaginatorIntl } from '@angular/material/paginator';
import { PaginadorEnEspanol } from '../../../../core/paginador-es';
import { hastaQue, responder } from '../../../../testing/responder';
import { LIBROS_DE_PRUEBA } from '../../services/datos-prueba';
import TablaLibros from './tabla-libros';

const pagina = {
  count: 45,
  total_pages: 3,
  page: 1,
  page_size: 20,
  next: null,
  previous: null,
  results: LIBROS_DE_PRUEBA,
};

describe('TablaLibros (MatTable, orden y paginación en el servidor, estado en la URL)', () => {
  let http: HttpTestingController;
  let harness: RouterTestingHarness;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'tabla', component: TablaLibros }], withComponentInputBinding()),
        provideHttpClientTesting(),
        { provide: MatPaginatorIntl, useClass: PaginadorEnEspanol },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    harness = await RouterTestingHarness.create();
  });

  async function abrir(url: string) {
    const nav = harness.navigateByUrl(url);
    const req = await responder(http, '/api/v1/libros/', pagina);
    await nav;
    await harness.fixture.whenStable();
    return req;
  }

  it('pinta las filas y pide orden por título por defecto', async () => {
    const req = await abrir('/tabla');
    expect(req.params.toString()).toBe('page=1&page_size=20&ordering=titulo');
    const el = harness.routeNativeElement!;
    expect(el.querySelectorAll('tr.mat-mdc-row')).toHaveLength(5);
    expect(el.querySelector('.mat-mdc-paginator-range-label')?.textContent?.trim()).toBe(
      '1 – 20 de 45',
    );
  });

  it('clic en "Publicado" → ?ordering=publicado (y otra vez → -publicado)', async () => {
    await abrir('/tabla?page=2');
    const cabecera = () =>
      [...harness.routeNativeElement!.querySelectorAll<HTMLElement>('th')].find((t) =>
        t.textContent?.includes('Publicado'),
      )!;
    cabecera().querySelector<HTMLElement>('.mat-sort-header-container')!.click();
    const req = await responder(http, '/api/v1/libros/', pagina);
    expect(TestBed.inject(Router).url).toBe('/tabla?ordering=publicado'); // y vuelta a la página 1
    expect(req.params.get('ordering')).toBe('publicado');
    await harness.fixture.whenStable();
    cabecera().querySelector<HTMLElement>('.mat-sort-header-container')!.click();
    await responder(http, '/api/v1/libros/', pagina);
    await hastaQue(
      harness.fixture,
      () => TestBed.inject(Router).url === '/tabla?ordering=-publicado',
    );
  });

  it('el paginador empieza en 0 y DRF en 1', async () => {
    await abrir('/tabla?ordering=-publicado');
    harness
      .routeNativeElement!.querySelector<HTMLButtonElement>('.mat-mdc-paginator-navigation-next')!
      .click();
    const req = await responder(http, '/api/v1/libros/', pagina);
    expect(req.params.get('page')).toBe('2');
    expect(TestBed.inject(Router).url).toBe('/tabla?ordering=-publicado&page=2&page_size=20');
  });
});
```

```ts
// features/prestamos/pages/historial-prestamos/historial-prestamos.spec.ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { authInterceptor } from '../../../../core/auth/auth.interceptor';
import { iniciarSesionDePrueba } from '../../../../testing/sesion';
import { relativa } from '../../../../core/prestamos/prestamos-api';
import HistorialPrestamos from './historial-prestamos';

describe('HistorialPrestamos (cursor + virtual scroll)', () => {
  it('relativa(): la URL "next" de DRF, sin el origen', () => {
    expect(relativa('http://localhost:4200/api/v1/prestamos/?cursor=bz0yMA%3D%3D')).toBe(
      '/api/v1/prestamos/?cursor=bz0yMA%3D%3D',
    );
    expect(relativa(null)).toBeNull();
  });

  it('pide la siguiente página con el token (URL relativa → pasa por el interceptor)', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        provideRouter([]),
      ],
    });
    iniciarSesionDePrueba();
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(HistorialPrestamos);
    const primera = http.expectOne('/api/v1/prestamos/');
    expect(primera.request.headers.get('Authorization')).toBe('Bearer token-de-prueba');
    primera.flush({
      next: 'http://localhost:4200/api/v1/prestamos/?cursor=abc',
      previous: null,
      results: [],
    });
    await fixture.whenStable();
    // con 0 elementos ya estamos "a menos de 20 del final": pide la siguiente
    (fixture.componentInstance as unknown as { alDesplazar(): void }).alDesplazar();
    const segunda = http.expectOne('/api/v1/prestamos/?cursor=abc');
    expect(segunda.request.headers.get('Authorization')).toBe('Bearer token-de-prueba');
  });
});
```

```ts
// features/gastos/components/orden-categorias/orden-categorias.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { OrdenCategorias } from './orden-categorias';
import { Categoria } from '../../interfaces/gastos.models';

@Component({
  imports: [OrdenCategorias],
  template: `<app-orden-categorias
    [(categorias)]="categorias"
    (reordenado)="ordenes.push($event)"
  />`,
})
class Anfitrion {
  readonly categorias = signal<Categoria[]>([
    { id: 1, nombre: 'Súper', color: '' },
    { id: 2, nombre: 'Ocio', color: '' },
    { id: 3, nombre: 'Casa', color: '' },
  ]);
  readonly ordenes: number[][] = [];
}

describe('OrdenCategorias', () => {
  it('botones subir/bajar (alternativa de teclado al arrastre) y two-way binding', async () => {
    const fixture = TestBed.createComponent(Anfitrion);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const nombres = () => [...el.querySelectorAll('.nombre')].map((n) => n.textContent);
    expect(el.querySelector<HTMLButtonElement>('[aria-label="Subir Súper"]')!.disabled).toBe(true);

    el.querySelector<HTMLButtonElement>('[aria-label="Bajar Súper"]')!.click();
    await fixture.whenStable();
    expect(nombres()).toEqual(['Ocio', 'Súper', 'Casa']);
    el.querySelector<HTMLButtonElement>('[aria-label="Subir Casa"]')!.click();
    await fixture.whenStable();
    expect(nombres()).toEqual(['Ocio', 'Casa', 'Súper']);
    expect(fixture.componentInstance.categorias().map((c) => c.id)).toEqual([2, 3, 1]); // el padre lo ve
    expect(fixture.componentInstance.ordenes).toEqual([
      [2, 1, 3],
      [2, 3, 1],
    ]);
  });
});
```

```ts
// shared/components/confirmar/confirmar.spec.ts
import { TestBed } from '@angular/core/testing';
import { Confirmaciones } from './confirmaciones';

describe('Confirmaciones (Dialog del CDK)', () => {
  const dialogo = () => document.querySelector<HTMLElement>('app-confirmar');
  const esperar = () => new Promise((r) => setTimeout(r, 20));

  it('abre un alertdialog y devuelve true al confirmar', async () => {
    const respuesta = TestBed.inject(Confirmaciones).preguntar('Borrar gasto', '¿Seguro?');
    await esperar();
    // UN solo role, el del contenedor del CDK, enlazado con el título y el mensaje
    const roles = document.querySelectorAll('[role=dialog], [role=alertdialog]');
    expect([...roles].map((r) => r.getAttribute('role'))).toEqual(['alertdialog']);
    const contenedor = roles[0];
    const titulo = document.getElementById(contenedor.getAttribute('aria-labelledby')!);
    const mensaje = document.getElementById(contenedor.getAttribute('aria-describedby')!);
    expect([titulo?.textContent, mensaje?.textContent]).toEqual(['Borrar gasto', '¿Seguro?']);
    expect(dialogo()?.hasAttribute('role')).toBe(false);
    // (el foco en "Confirmar" se comprueba en el navegador: jsdom no calcula visibilidad y el
    //  CDK avisa "Element matching '[cdkFocusInitial]' is not focusable")
    dialogo()!.querySelector<HTMLButtonElement>('.confirmar')!.click();
    expect(await respuesta).toBe(true);
    expect(dialogo()).toBeNull();
  });

  it('Escape cierra y cuenta como "no"', async () => {
    const respuesta = TestBed.inject(Confirmaciones).preguntar('Borrar', '¿Seguro?');
    await esperar();
    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true });
    // el CDK mira keyCode (27), y jsdom no lo rellena a partir de `key`
    Object.defineProperty(escape, 'keyCode', { value: 27 });
    document.body.dispatchEvent(escape);
    expect(await respuesta).toBe(false);
  });
});
```

```bash
ng test --watch=false     # 42 archivos, 156 tests
```

> 🔎 Dos límites de jsdom con el CDK. No calcula visibilidad, así que el CDK avisa `Element matching '[cdkFocusInitial]' is not focusable` y no mueve el foco. Y no rellena `keyCode` a partir de `key`, que es lo que mira el CDK para `Escape`. El foco se comprueba en el navegador, abajo.

**En el navegador** (medición del ejercicio 2, *infinite scroll*, tabla, arrastre real con el ratón y *dialog*):

```python
# scripts/comprobar-cdk-material.py
"""Módulo 55 en el navegador: tema, virtual scroll, scroll infinito, tabla, drag and drop y diálogo."""
import time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(color_scheme="light"); pg = ctx.new_page()
    cabeceras = {}
    pg.on("request", lambda r: "/api/v1/prestamos/" in r.url and cabeceras.setdefault(r.url.split("/api/v1")[1], r.headers.get("authorization", "SIN TOKEN")[:12]))
    for intento in range(3):
        pg.goto("http://localhost:4200/login"); pg.wait_for_selector("input[type=email]")
        pg.fill("input[type=email]", "biblio@example.com"); pg.fill("input[type=password]", "clave-segura-123")
        pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card, [role=alert]")
        if pg.locator("app-libro-card").count(): break
        print("   (login:", pg.inner_text("[role=alert]"), "→ esperando al throttle)"); time.sleep(61)

    fondo = lambda: pg.evaluate("getComputedStyle(document.body).backgroundColor")
    claro = fondo(); pg.emulate_media(color_scheme="dark"); oscuro = fondo(); pg.emulate_media(color_scheme="light")
    print("1. Tema: fondo claro", claro, "| oscuro", oscuro, "| primario", pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--mat-sys-primary')"))

    cdp = ctx.new_cdp_session(pg); cdp.send("Performance.enable")
    nodos = lambda: int({m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}["Nodes"])
    for modo in ("for", "virtual"):
        pg.goto("http://localhost:4200/labs/movimientos"); pg.wait_for_selector("#modo-for")
        cdp.send("HeapProfiler.collectGarbage"); base = nodos()
        t = time.perf_counter(); pg.click(f"#modo-{modo}"); pg.wait_for_selector(".fila"); pg.wait_for_timeout(50)
        ms = (time.perf_counter() - t) * 1000
        cdp.send("HeapProfiler.collectGarbage")
        print(f"2. {modo:7}: {pg.locator('.fila').count():5} filas en el DOM | nodos DOM +{nodos() - base:6} | {ms:5.0f} ms hasta pintar")
    pg.evaluate("document.querySelector('cdk-virtual-scroll-viewport').scrollTop = 1e7"); pg.wait_for_timeout(300)
    print("   tras desplazarse al final:", pg.locator(".fila").first.inner_text().split("\n")[1], "… (siguen", pg.locator(".fila").count(), "filas)")

    pg.goto("http://localhost:4200/prestamos/historial")
    pg.wait_for_function("/^[1-9]/.test(document.querySelector('.contador')?.textContent ?? '')")
    print("3. Historial:", pg.inner_text(".contador"))
    for _ in range(3):
        pg.evaluate("document.querySelector('cdk-virtual-scroll-viewport').scrollTop = 1e7"); pg.wait_for_timeout(700)
    print("   tras bajar 3 veces:", pg.inner_text(".contador"), "| peticiones y su Authorization:", list(cabeceras.items())[:4])

    pg.goto("http://localhost:4200/catalogo/tabla"); pg.wait_for_selector("tr.mat-mdc-row")
    pg.click("th:has-text('Publicado') .mat-sort-header-container"); pg.wait_for_timeout(800)
    pg.click("th:has-text('Publicado') .mat-sort-header-container"); pg.wait_for_timeout(800)
    pg.click(".mat-mdc-paginator-navigation-next"); pg.wait_for_timeout(800)
    print("4. Tabla →", pg.url.replace("http://localhost:4200", ""), "|", pg.inner_text(".mat-mdc-paginator-range-label"),
          "| primera fila:", pg.inner_text("tr.mat-mdc-row td:nth-child(3)"))

    pg.goto("http://localhost:4200/gastos"); pg.wait_for_selector("app-orden-categorias li")
    origen = pg.locator("app-orden-categorias li [cdkDragHandle]").nth(0).bounding_box()
    destino = pg.locator("app-orden-categorias li").nth(2).bounding_box()
    pg.mouse.move(origen["x"] + 5, origen["y"] + 5); pg.mouse.down()
    for i in range(1, 16):
        pg.mouse.move(origen["x"] + 5, origen["y"] + 5 + (destino["y"] + destino["height"] - origen["y"]) * i / 15); pg.wait_for_timeout(20)
    pg.mouse.up(); pg.wait_for_timeout(300)
    print("5. Arrastrar 'Súper' al final →", pg.locator("app-orden-categorias .nombre").all_inner_texts())
    pg.focus("[aria-label='Subir Súper']"); pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
    print("   y con teclado (Subir Súper + Enter) →", pg.locator("app-orden-categorias .nombre").all_inner_texts())

    pg.wait_for_selector("app-listado-gastos li")
    antes = pg.locator("app-listado-gastos li").count()
    pg.click("app-listado-gastos .borrar"); pg.wait_for_selector("app-confirmar")
    print("6. Diálogo:", pg.get_attribute("cdk-dialog-container", "role"), "| foco en:", pg.evaluate("document.activeElement.textContent.trim()"),
          "| <app-root aria-hidden>:", pg.get_attribute("app-root", "aria-hidden"))
    pg.keyboard.press("Tab"); foco2 = pg.evaluate("document.activeElement.textContent.trim()")
    pg.keyboard.press("Tab"); foco3 = pg.evaluate("document.activeElement.textContent.trim()")
    print("   Tab, Tab → el foco no sale del diálogo:", foco2, "→", foco3)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    print("   Escape → cerrado:", pg.locator("app-confirmar").count() == 0, "| foco vuelve a:", pg.evaluate("document.activeElement.textContent.trim()"), "| filas:", pg.locator("app-listado-gastos li").count(), "de", antes)
    pg.click("app-listado-gastos .borrar"); pg.click("app-confirmar .confirmar"); pg.wait_for_timeout(500)
    print("   Confirmar → filas:", pg.locator("app-listado-gastos li").count())
    b.close()
```

> 🔎 **Salida real:**
>
> ```
> 1. Tema: fondo claro rgb(250, 249, 253) | oscuro rgb(18, 19, 22) | primario light-dark(#005cbb, #abc7ff)
> 2. for    : 10000 filas en el DOM | nodos DOM + 70001 |  1468 ms hasta pintar
> 2. virtual:    13 filas en el DOM | nodos DOM +    97 |   241 ms hasta pintar
>    tras desplazarse al final: Mercadona #9990 … (siguen 11 filas)
> 3. Historial: 20 cargados
>    tras bajar 3 veces: 80 cargados | peticiones y su Authorization: [('/prestamos/', 'Bearer eyJhb'), ('/prestamos/?cursor=bz0yMA%3D%3D', 'Bearer eyJhb'), …]
> 4. Tabla → /catalogo/tabla?ordering=-publicado&page=2&page_size=20 | 21 – 40 de 25.001 | primera fila: 2026
> 5. Arrastrar 'Súper' al final → ['Ocio', 'Casa', 'Súper']
>    y con teclado (Subir Súper + Enter) → ['Ocio', 'Súper', 'Casa']
> 6. Diálogo: alertdialog | foco en: Confirmar | <app-root aria-hidden>: true
>    Tab, Tab → el foco no sale del diálogo: Cancelar → Confirmar
>    Escape → cerrado: True | foco vuelve a: Borrar | filas: 1 de 1
>    Confirmar → filas: 0
> ```
>
> **70.000 nodos y 1,5 s frente a 97 nodos y 0,24 s.** Y el *virtual scroll* sigue teniendo ~13 filas en el DOM aunque te vayas al final de la lista.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cómo funciona el *virtual scroll* y qué limitaciones tiene?
2. ¿Cómo combinarías *virtual scroll* con la *pagination* de la API?
3. ¿Qué te da el `Dialog` del CDK que no tendrías con un `div` posicionado?
4. ¿Por qué ordenar y paginar (*sorting*, *pagination*) en el servidor y no en la tabla?
5. ¿Cómo personalizas el *theme* de Angular Material 3?
6. ¿Qué diferencia hay entre el CDK y Angular Material?
