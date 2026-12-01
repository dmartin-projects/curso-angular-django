# 41 · Signals

> **Objetivo:** dominar la *reactivity* (el modelo reactivo) de Angular moderno: `signal`, `computed`, `effect`, `linkedSignal` y `untracked`; cómo funciona el *dependency graph* por dentro; y las APIs de component basadas en signals: `input`, `output`, `model`, `viewChild`/`viewChildren`/`contentChild`/`contentChildren`.
>
> **Documentación oficial:** [Signals](https://angular.dev/guide/signals) · [linkedSignal](https://angular.dev/guide/signals/linked-signal) · [Effects](https://angular.dev/guide/signals/effect) · [Inputs](https://angular.dev/guide/components/inputs) · [Outputs](https://angular.dev/guide/components/outputs) · [Model inputs](https://angular.dev/guide/components/inputs#model-inputs) · [Queries](https://angular.dev/guide/components/queries)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y solo necesitas el módulo 40: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla de movimientos de Gastos. Arriba, "12 movimientos · −340 €". Debajo, un buscador y la lista filtrada. Tres datos dependen de otros dos: la lista visible depende de los movimientos y del filtro; el contador y el total, de la lista visible.

Con variables normales, cada vez que algo cambia **tienes que acordarte de recalcular todo lo que depende de ello**:

1. **Se te olvida un sitio.** Añades un movimiento y actualizas la lista, pero no el total. La pantalla miente y nadie te avisa.
2. **Recalculas de más.** Para no olvidarte, recalculas todo en cada cambio, aunque no haya cambiado nada que importe.
3. **Angular no sabe qué ha cambiado.** El Angular clásico lo resolvía con Zone.js: tras cada clic, *timer* o *response*, revisaba **todo el árbol de components** por si acaso.

Un ***signal*** es **un valor que avisa cuando cambia**. Quien lo lee (un template, un `computed`, un `effect`) queda apuntado como dependiente. Con eso: lo derivado se recalcula solo (`computed`, problema 1), solo cuando hace falta (2), y Angular sabe exactamente qué components volver a pintar (3).

### La idea en una imagen: una hoja de cálculo

![Signals como una hoja de cálculo: signal, computed y effect](img/41-grafo.svg)

La analogía es **Excel**. Un ***signal*** es una celda con un valor (`A1 = 5`). Un ***computed*** es una celda con fórmula (`=A1*2`): no la escribes, se calcula sola. Un ***effect*** es una macro que hace algo **fuera** de la hoja cuando cambia una celda (enviar un email). Cambias `A1` y Excel actualiza solo lo que depende de `A1`.

- `signal(valor)` crea la celda; la lees llamándola (`filtro()`) y la cambias con `set()` o `update()`.
- `computed(() => …)` es ***lazy***: no se calcula hasta que alguien lo lee. Y es ***memoized***: si sus dependencias no cambiaron, devuelve el valor guardado.
- `effect(() => …)` es para hablar con el mundo exterior: `localStorage`, un gráfico de una librería, el título de la página. **No es para calcular *state*.**
- Un signal avisa si el valor nuevo es **otro** (`Object.is`). Con objetos y arrays, eso significa **otra referencia**: si mutas el array, nadie se entera.

¿Y cómo consigue no calcular de más? Separando avisar de calcular:

![Push y pull: set marca como dirty; el cálculo ocurre al leer](img/41-push-pull.svg)

Qué pieza usar en cada caso:

| Necesito… | Pieza | Ejemplo |
|---|---|---|
| Un valor que cambian el usuario o el código | `signal` | El texto del buscador |
| Un valor que sale de otros | `computed` | El total del mes |
| Hacer algo fuera de Angular cuando algo cambia | `effect` | Guardar el filtro en `localStorage` |
| Un valor editable que se reinicia cuando cambia otro | `linkedSignal` | La cuenta elegida: vuelve a la primera si cambia la lista de cuentas |
| Recibir un dato del *parent component* | `input()` | El importe que pinta `<app-importe>` |
| Recibirlo y poder cambiarlo (*two-way binding*) | `model()` | Un selector de cantidad `[(valor)]` |
| Avisar al *parent* de algo | `output()` (no es un signal) | "Se ha subido el ticket" |

### Pruébalo: *lazy*, *memoized* y el *bug* de mutar

Los signals no necesitan un component: funcionan en un archivo TypeScript suelto.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), que ya trae `@angular/core`. Crea `signals.ts` en su raíz (al lado de `package.json`, no en `src/`) y ejecútalo con los comandos: el primero instala `tsx` en esa app (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
npm i -D tsx           # si no lo tienes
# crea signals.ts en la raíz del proyecto con el código de abajo
npx tsx signals.ts
```

```ts
// signals.ts
import { computed, signal } from '@angular/core';

const movimientos = signal([
  { concepto: 'Luz', importe: -60 },
  { concepto: 'Nómina', importe: 1800 },
  { concepto: 'Agua', importe: -25 },
]);
const filtro = signal('');

let calculos = 0;
const visibles = computed(() => {
  calculos++;
  return movimientos().filter((m) => m.concepto.toLowerCase().includes(filtro()));
});
const total = computed(() => visibles().reduce((suma, m) => suma + m.importe, 0));

console.log('1) total', total(), '| cálculos:', calculos);
console.log('2) total', total(), '| cálculos:', calculos);

filtro.set('a');
console.log('3) tras set, sin leer | cálculos:', calculos);
console.log('4) total', total(), '| cálculos:', calculos);

movimientos()[2].importe = -40; // ❌ mutar: nadie se entera
console.log('5) total', total(), '| cálculos:', calculos);

movimientos.update((l) => l.map((m) => (m.concepto === 'Agua' ? { ...m, importe: -40 } : m))); // ✅
console.log('6) total', total(), '| cálculos:', calculos);
```

```text
1) total 1715 | cálculos: 1
2) total 1715 | cálculos: 1
3) tras set, sin leer | cálculos: 1
4) total 1775 | cálculos: 2
5) total 1775 | cálculos: 2
6) total 1760 | cálculos: 3
```

Lo que tienes que ver:

- **2)** Leer `total()` otra vez no recalcula nada: el computed es *memoized*.
- **3)** `filtro.set('a')` tampoco calcula nada: solo marca `visibles` y `total` como *dirty* (*push*). El cálculo llega en **4)**, al leer (*pull*). Es el diagrama de arriba.
- **5)** Mutar el objeto deja el total **viejo** (1775 en lugar de 1760) y no da ningún error. Con `update()` y un array nuevo, **6)** sale bien. Es el *bug* más frecuente con signals.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `signal` | Un valor del que Angular sabe cuándo cambia | Con una propiedad normal y sin Zone.js, si cambia fuera de un *event* del template (una *response*, un *timer*), la pantalla no se entera |
| `computed` | Derivar sin acordarte de recalcular | Copias valores a mano (o con un `effect`) y tarde o temprano se desincronizan |
| `update()` con objeto o array nuevo | Que el signal detecte el cambio | `lista().push(x)`: no avisa a nadie, la pantalla no cambia |
| `effect` | Sincronizar con algo de fuera de Angular | El gráfico o `localStorage` se quedan con el valor viejo |
| `asReadonly()` | Que fuera del *service* solo se pueda leer | Cualquier component cambia el *state* compartido por su cuenta |
| `untracked()` | Leer un signal sin crear dependencia | El `effect` se repite cada vez que cambia algo que solo querías consultar |
| `linkedSignal` | Un valor editable que se reinicia cuando cambia su origen | Un `signal` + `effect` frágil, o una selección que apunta a algo que ya no existe |
| `input()` / `output()` / `model()` | Hablar con el *parent component* con signals | `@Input()` + `ngOnChanges` para reaccionar a cada cambio |
| `viewChild()` | Acceder a un elemento del template | `document.querySelector` desde el component (frágil y fuera de Angular) |

### Dónde lo verás en Gastos

- **La sesión** (`core/auth/auth-store.ts`, módulo 80): un signal privado `_access` con el *access token*, su versión pública `asReadonly()` y `autenticado = computed(() => this._access() !== null)`. Es el patrón de §11.
- **El hogar activo y los permisos** (`core/hogar/hogar-store.ts`, módulo 80): `activo`, `rol`, `puedeEditar` y `esAdmin` son `computed` encadenados, como la hoja de cálculo de arriba (con NgRx SignalStore, módulo 54).
- **La cuenta al subir un ticket** (`features/tickets/components/subir-ticket/subir-ticket.ts`, módulo 81): `linkedSignal(() => this.cuentas()[0]?.id ?? null)`. Por defecto la primera cuenta; el usuario elige otra; si cambian las cuentas, se recalcula.
- **Los gráficos** (`shared/components/grafico/grafico.ts`, módulo 81): un `effect` que pasa los datos nuevos a Chart.js. Es justo para lo que sirve: sincronizar con una librería de fuera.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Haces <code>movimientos().push(nuevo)</code> y la lista de la pantalla no cambia. ¿Por qué? ¿Cómo lo arreglas?</summary>

El signal sigue teniendo **el mismo array** (la misma referencia), así que para `Object.is` no ha cambiado nada y no avisa a nadie. Arreglo: `movimientos.update((l) => [...l, nuevo])`, que crea un array nuevo.
</details>

<details>
<summary>2. Necesitas <code>totalMes</code> a partir de <code>movimientos</code>. ¿<code>computed</code>, o un <code>effect</code> que hace <code>totalMes.set(...)</code>?</summary>

`computed`. Con el `effect` tienes un signal escribible que cualquiera puede romper, un ciclo extra (primero se pinta el valor viejo y luego el nuevo) y riesgo de bucles. Regla: **si se puede calcular, es un `computed`**; el `effect` es para salir de Angular.
</details>

<details>
<summary>3. Un <code>computed</code> caro aparece tres veces en el template y no cambia nada. ¿Cuántas veces se calcula? ¿Y si ninguna pantalla lo lee?</summary>

Una vez: es *memoized* y las otras dos lecturas devuelven el valor guardado. Si nadie lo lee, cero: es *lazy*.
</details>

<details>
<summary>4. En una entrevista: "¿por qué los signals permiten quitar Zone.js?"</summary>

Porque el signal **avisa él mismo** cuando cambia, y sabe quién lo lee: Angular marca solo los components afectados y programa un *render*. Zone.js, en cambio, intercepta todos los eventos asíncronos del navegador y, tras cada uno, revisa todo el árbol por si algo cambió (*change detection*, módulo 49).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: `signal` (§1), `computed` y la igualdad (§2), el grafo por dentro (§3), `effect` y cuándo no usarlo (§4), `untracked` (§5), `linkedSignal` (§6), las APIs de component `input`, `output` y `model` (§7-9), las *view queries* (§10) y los signals en un *service* (§11).

---

## 1. Qué es un signal

Un **signal** es un valor que **avisa cuando cambia**. Quien lo lee (un template, un `computed`, un `effect`) queda **registrado automáticamente como *consumer*** y se actualiza cuando cambia.

```ts
import { signal } from '@angular/core';

const contador = signal(0);       // WritableSignal<number>

contador();                       // leer: 0  (es una función)
contador.set(5);                  // escribir
contador.update((n) => n + 1);    // escribir a partir del valor anterior → 6
const soloLectura = contador.asReadonly();   // Signal<number> sin set/update
```

¿Por qué importan tanto? Porque con signals Angular **sabe exactamente qué ha cambiado y qué depende de ello**, y puede repintar solo esos components, **sin Zone.js** (módulo 49).

## 2. `computed`: valores derivados (*derived state*)

```ts
const libros = signal<Libro[]>([]);
const filtro = signal('');

const visibles = computed(() => {
  const f = filtro().toLowerCase();
  return libros().filter((l) => l.titulo.toLowerCase().includes(f));
});
const total = computed(() => visibles().length);
```

- ***Lazy***: no se calcula hasta que alguien lo lee.
- ***Memoized***: si sus dependencias no han cambiado, devuelve el valor guardado sin recalcular.
- ***Dynamic dependencies***: solo depende de los signals que **realmente leyó** en la última ejecución:

```ts
const mostrarDetalle = signal(false);
const texto = computed(() => (mostrarDetalle() ? detalle() : resumen()));
// si mostrarDetalle es false, cambiar `detalle` NO recalcula `texto`
```

- *Read-only*: no tiene `set`.
- ⚠️ Sin *side effects* dentro (nada de *requests* HTTP, escribir otros signals ni tocar el DOM).

### Igualdad (*equality*)

Un signal solo notifica si el valor nuevo es **distinto** del anterior según `Object.is`. Con objetos y arrays, eso significa **otra referencia**:

```ts
const usuario = signal({ nombre: 'Ana', edad: 30 });

usuario().edad = 31;                                   // ❌ muta el objeto: NADIE se entera
usuario.update((u) => ({ ...u, edad: 31 }));           // ✅ objeto nuevo: notifica
lista.update((l) => [...l, nuevo]);                    // ✅ array nuevo
```

Trata el valor de un signal como ***immutable***. Puedes cambiar el criterio de igualdad (la *equality function*). Es útil cuando llegan objetos nuevos con el mismo contenido (los mismos filtros tras cada pulsación) y no quieres que se recalcule todo lo que depende de ellos:

```ts
const filtros = signal<Filtros>(inicial, { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) });
```

## 3. Cómo funciona por dentro (el *dependency graph*)

```
signal libros ──┐
                ├──▶ computed visibles ──▶ computed total ──▶ plantilla de CatalogoPage
signal filtro ──┘                                  └───────▶ effect (guardar en localStorage)
```

1. Al ejecutar un `computed`/`effect`/template, Angular registra qué signals **lee** (*reactive context*).
2. Al cambiar un signal, marca como ***dirty*** ("sucios") a sus *consumers* (sin recalcular todavía): fase *push*.
3. Cuando alguien lee un `computed` *dirty*, este comprueba si sus dependencias han cambiado de verdad y solo entonces recalcula: fase *pull*.
4. Los `effect` y los templates *dirty* se programan (*scheduled*) para ejecutarse en la siguiente *change detection* (módulo 49), no en el instante del `set()`.

Esto evita cálculos innecesarios y los "*glitches*" (valores intermedios inconsistentes): si cambias `libros` y `filtro` seguidos, el template se pinta **una vez** con los dos cambios.

## 4. `effect`: *side effects*

```ts
import { effect } from '@angular/core';

export class Preferencias {
  readonly tema = signal<'claro' | 'oscuro'>(leerTemaGuardado());

  constructor() {
    effect(() => {
      localStorage.setItem('tema', this.tema());               // se re-ejecuta cuando cambia tema
      document.documentElement.dataset['tema'] = this.tema();
    });
  }
}
```

- Se ejecuta **al menos una vez** y luego cada vez que cambian los signals que leyó. **No se ejecuta al momento del `set()`**: Angular lo programa y lo lanza en la siguiente *change detection* (varios `set()` seguidos dan una sola ejecución). En un test, `await fixture.whenStable()` antes de comprobar su efecto.
- Necesita un ***injection context*** (constructor, *field initializer* o `{ injector }`): mientras Angular está creando el component o el *service* (módulo 45). Llamado desde un método o un `setTimeout`, lanza `NG0203`. Se destruye solo con el component o *service* (sin *memory leaks*).
- *Cleanup* entre ejecuciones:

```ts
effect((onCleanup) => {
  const id = setInterval(() => this.refrescar(), this.intervalo());
  onCleanup(() => clearInterval(id));                          // antes de la siguiente ejecución y al destruir
});
```

### Cuándo **no** usar `effect`

La guía oficial insiste: los *effects* son para **sincronizar con el mundo exterior** (localStorage, un gráfico de una librería, *logging*, el título de la página), **no** para propagar *state*.

```ts
// ❌ copiar una signal en otra con un effect
effect(() => this.total.set(this.items().length));
// ✅ derivar
readonly total = computed(() => this.items().length);

// ❌ cargar datos con un effect + subscribe
effect(() => this.http.get(`/libros/${this.id()}`).subscribe((l) => this.libro.set(l)));
// ✅ resource / httpResource (módulos 47 y 51)
readonly libro = httpResource<Libro>(() => `/api/v1/libros/${this.id()}/`);
```

`afterRenderEffect` (para leer/escribir el DOM después del *render*) se ve en el módulo 49.

## 5. `untracked`: leer sin crear dependencia (sin *tracking*)

```ts
effect(() => {
  const termino = this.busqueda();                 // dependencia: se re-ejecuta al cambiar
  const usuario = untracked(() => this.usuario()); // se lee, pero NO crea dependencia
  this.analitica.registrar('busqueda', { termino, usuario: usuario?.id });
});
```

También para llamar a código que internamente lee signals y no quieres que el *effect* dependa de ellos.

## 6. `linkedSignal`: *state* que se reinicia cuando cambia otro

Un caso muy frecuente: "la opción seleccionada", que el usuario puede cambiar, pero que debe **reiniciarse** cuando cambia la lista de opciones. Con `computed` no puedes escribirla; con `signal` + `effect` es frágil. `linkedSignal` es exactamente eso: un signal ***writable*** que se **recalcula** cuando cambia su *source*.

```ts
readonly hogares = input.required<Hogar[]>();

// Por defecto, el primero; el usuario puede elegir otro; si cambia la lista, vuelve a calcularse
readonly hogarSeleccionado = linkedSignal(() => this.hogares()[0]);

// Versión con acceso al valor anterior: conserva la selección si sigue existiendo
readonly hogarSeleccionado2 = linkedSignal<Hogar[], Hogar | undefined>({
  source: this.hogares,
  computation: (hogares, anterior) =>
    hogares.find((h) => h.id === anterior?.value?.id) ?? hogares[0],
});

seleccionar(h: Hogar) {
  this.hogarSeleccionado.set(h);      // ✅ se puede escribir
}
```

En la forma larga, `computation(valorDelSource, anterior)` recibe en `anterior` el `{ source, value }` de la vez anterior (`undefined` la primera, por eso `anterior?.value`). Los genéricos son `<tipo del source, tipo del valor>`. La diferencia entre las dos, con datos:

| Pasa esto | `hogarSeleccionado` (forma corta) | `hogarSeleccionado2` (con `anterior`) |
|---|---|---|
| Llega `[Casa, Playa]` | Casa | Casa |
| El usuario elige Playa (`set`) | Playa | Playa |
| Llega `[Padres, Playa]` | Padres (se reinicia) | Playa (sigue en la lista) |
| Llega `[Padres]` | Padres | Padres (Playa ya no está: la primera) |

Otro ejemplo: la página actual vuelve a 1 cuando cambian los filtros:

```ts
readonly filtros = signal<FiltrosLibro>({});
readonly pagina = linkedSignal({ source: this.filtros, computation: () => 1 });
```

## 7. Inputs basados en signals

```ts
export class LibroCard {
  readonly libro = input.required<Libro>();                     // obligatorio
  readonly compacto = input(false);                             // con valor por defecto
  readonly tamano = input<'s' | 'm' | 'l'>('m');
  readonly destacado = input(false, { transform: booleanAttribute }); // <app-libro-card destacado />
  readonly maxAutores = input(3, { transform: numberAttribute });
  readonly etiqueta = input('', { alias: 'aria-label' });

  protected readonly autores = computed(() => this.libro().autores.slice(0, this.maxAutores()));
}
```

```html
<app-libro-card [libro]="l" destacado maxAutores="2" aria-label="Dune" />
```

Sin `[]`, el valor llega como texto: `booleanAttribute` convierte `""` en `true`, y `numberAttribute`, `"2"` en `2`. Con `alias`, fuera se llama `aria-label`; dentro, `etiqueta()`.

- Un input es un **signal *read-only***: `this.libro()`. Para derivar, `computed`. Adiós a `ngOnChanges`.
- `transform` convierte el valor recibido (los *HTML attributes* llegan como texto: `booleanAttribute` convierte `""` en `true`).
- No se pueden escribir desde dentro (para eso, `model` o `linkedSignal`).

## 8. Outputs

```ts
export class Paginador {
  readonly paginaCambiada = output<number>();
  readonly cerrar = output<void>();

  irA(n: number) {
    this.paginaCambiada.emit(n);
  }
}
```

```html
<app-paginador (paginaCambiada)="pagina.set($event)" (cerrar)="ocultar()" />
```

`output()` no es un signal (es un *event emitter*), pero sustituye a `@Output() x = new EventEmitter()` con menos código y sin RxJS. Si necesitas convertir un Observable en un output: `outputFromObservable(obs$)` (y al revés, `outputToObservable`) de `@angular/core/rxjs-interop`.

## 9. `model`: *two-way binding*

Para components que **reciben y modifican** un valor (un selector, un *slider*, un *toggle*):

```ts
@Component({
  selector: 'app-selector-cantidad',
  templateUrl: './selector-cantidad.html',
})
export class SelectorCantidad {
  readonly valor = model(1);          // input + output "valorChange"
  readonly min = input(0);
}
```

```html
<!-- selector-cantidad.html -->
<button type="button" (click)="valor.update(v => v - 1)" [disabled]="valor() <= min()">−</button>
<span>{{ valor() }}</span>
<button type="button" (click)="valor.update(v => v + 1)">+</button>
```

```html
<app-selector-cantidad [(valor)]="cantidad" />          <!-- cantidad es una signal del padre -->
```

`[(valor)]="cantidad"` recibe **el signal**, sin paréntesis: Angular lo lee y lo escribe, y mantiene ambos sincronizados. Equivale a `[valor]="cantidad()" (valorChange)="cantidad.set($event)"`. Usa la forma desdoblada cuando el valor no es un signal tuyo (viene de un *service*) o quieres hacer algo más al cambiar. Para *forms* complejos, el component debería integrarse con los *forms* (módulo 53).

## 10. *View queries*: `viewChild`, `viewChildren`, `contentChild`, `contentChildren`

```ts
export class Buscador {
  private readonly campo = viewChild.required<ElementRef<HTMLInputElement>>('campo');   // #campo en la plantilla
  private readonly tarjetas = viewChildren(LibroCard);                                  // Signal<readonly LibroCard[]>
  private readonly cabecera = contentChild(CabeceraPersonalizada);                      // proyectado con ng-content
  private readonly pestanas = contentChildren(Pestana, { descendants: true });

  protected readonly hayTarjetas = computed(() => this.tarjetas().length > 0);

  enfocar() {
    this.campo().nativeElement.focus();
  }
}
```

- Son signals: se actualizan solos si los elementos aparecen o desaparecen (por un `@if`), sin `QueryList.changes`.
- `read:` para obtener otra cosa del elemento: `viewChild('ref', { read: ViewContainerRef })`.
- Disponibles **después** de crear la *view*: léelas en `afterNextRender`, *event handlers* o `computed`, no en el constructor.

> 📝 Los *decorators* `@Input`, `@Output`, `@ViewChild`, `@ContentChildren` siguen funcionando. Migración automática: `ng generate @angular/core:signal-input-migration`, `output-migration` y `signal-queries-migration`.

## 11. Signals fuera de components

Los signals no dependen de components: puedes usarlos en *services* para el *shared state* (módulo 54).

```ts
@Service()                                   // Angular 22: equivalente a @Injectable({providedIn: 'root'}) (módulo 45)
export class CarritoReservas {
  private readonly _items = signal<Libro[]>([]);
  readonly items = this._items.asReadonly();              // fuera solo se lee
  readonly total = computed(() => this._items().length);

  anadir(libro: Libro) {
    this._items.update((items) => (items.some((i) => i.id === libro.id) ? items : [...items, libro]));
  }
  quitar(id: number) {
    this._items.update((items) => items.filter((i) => i.id !== id));
  }
}
```

Patrón: **signal privado *writable* + versión pública *read-only* + métodos que lo modifican**. Así solo el *service* decide cómo cambia el *state*. Un *service* así, que comparten varias pantallas, es un *singleton* de la app y vive en `core/` (§2 del módulo 40): en la biblioteca, `core/carrito/carrito-reservas.ts` (ejercicio 5).

---

## ❌ Errores típicos

- Mutar el objeto o array de un signal (`lista().push(x)`): no notifica.
- Usar `effect` para copiar o derivar *state* (usa `computed` o `linkedSignal`).
- Cargar datos con `effect` + `subscribe` (usa `resource`/`httpResource`).
- *Requests* HTTP, escrituras o DOM dentro de `computed`.
- Leer `viewChild` en el constructor.
- Olvidar los paréntesis: `{{ libro.titulo }}` en vez de `{{ libro().titulo }}` (error de compilación con *strict templates*).
- Exponer `WritableSignal` públicos en *services* (cualquiera puede cambiar el *state*).

---

## 🏋️ Ejercicio

1. En `CatalogoPage`, crea `libros` (signal), `filtro` (signal) y `visibles`/`total` (computed); un `<input>` actualiza el filtro.
2. Guarda el último filtro en `localStorage` con un `effect` y recupéralo al iniciar.
3. Crea `SelectorHogar` en `shared/components/`: recibe una lista de opciones (`interface Opcion { id: number; nombre: string }`, en `shared/interfaces/opcion.ts`) por `input.required<Opcion[]>()` y guarda la elegida en un `linkedSignal` que conserve la selección si sigue en la lista.
4. Crea `SelectorCantidad` con `model()` y úsalo con `[(valor)]`.
5. Crea `CarritoReservas` como *service* con signals y úsalo desde dos components distintos.
6. Usa `viewChild` para enfocar el campo de búsqueda al pulsar `/`.

<details>
<summary>Solución</summary>

**1 y 2. Filtro con `computed` y guardado con `effect`.** `CatalogoPage` crece desde el módulo 40. El filtro ignora acentos (`"garcia"` encuentra "García") y el `effect` solo **sincroniza con fuera** (localStorage), que es lo único que le corresponde. `libros`, `filtro`, `visibles` y `total` son públicos (`readonly`) para poder comprobarlos en los tests:

```ts
// features/catalogo/pages/catalogo-page/catalogo-page.ts
import { Component, computed, effect, ElementRef, inject, signal, viewChild } from '@angular/core';
import { CarritoReservas } from '../../../../core/carrito/carrito-reservas';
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

const CLAVE_FILTRO = 'catalogo.filtro';

function leerFiltroGuardado(): string {
  try {
    return localStorage.getItem(CLAVE_FILTRO) ?? '';
  } catch {
    return ''; // modo privado, cookies bloqueadas…
  }
}

/** Sin acentos y en minúsculas: "garcia" encuentra "García". */
function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();
}

@Component({
  selector: 'app-catalogo-page',
  imports: [LibroCard, PanelFiltros],
  templateUrl: './catalogo-page.html',
  styleUrl: './catalogo-page.scss',
  host: { '(document:keydown)': 'atajo($event)' },
})
export class CatalogoPage {
  private readonly carrito = inject(CarritoReservas);
  private readonly campo = viewChild.required<ElementRef<HTMLInputElement>>('campo');

  readonly libros = signal<Libro[]>(LIBROS_DE_PRUEBA);
  readonly filtro = signal(leerFiltroGuardado());

  readonly visibles = computed(() => {
    const termino = normalizar(this.filtro().trim());
    if (!termino) return this.libros();
    return this.libros().filter((l) =>
      normalizar(`${l.titulo} ${l.autores.join(' ')}`).includes(termino),
    );
  });
  readonly total = computed(() => this.visibles().length);

  constructor() {
    // Sincronizar con el mundo exterior: eso SÍ es trabajo de un effect
    effect(() => {
      try {
        localStorage.setItem(CLAVE_FILTRO, this.filtro());
      } catch {
        /* sin almacenamiento: no pasa nada */
      }
    });
  }

  protected reservar(id: number): void {
    const libro = this.libros().find((l) => l.id === id);
    if (libro) this.carrito.anadir(libro);
  }

  /** "/" enfoca el buscador (como en GitHub o YouTube), salvo si ya estás escribiendo. */
  protected atajo(evento: KeyboardEvent): void {
    const destino = evento.target; // puede ser el propio document, que no tiene closest()
    const escribiendo =
      destino instanceof Element && destino.closest('input, textarea, select, [contenteditable]');
    if (evento.key === '/' && !escribiendo) {
      evento.preventDefault(); // que la "/" no se escriba en el campo
      this.campo().nativeElement.focus();
    }
  }
}
```

```html
<!-- features/catalogo/pages/catalogo-page/catalogo-page.html -->
@let disponibles = visibles().reduce((suma, l) => suma + l.ejemplares_disponibles, 0);

<header>
  <h2>Catálogo</h2>
  <input
    #campo
    type="search"
    placeholder="Buscar (pulsa /)"
    aria-label="Buscar por título o autor"
    [value]="filtro()"
    (input)="filtro.set(campo.value)"
    (keydown.escape)="filtro.set('')"
  />
  <p class="contador">{{ total() }} libros · {{ disponibles }} ejemplares disponibles</p>
  <app-panel-filtros>
    <p>Aquí irán los filtros (módulo 53).</p>
  </app-panel-filtros>
</header>

<section class="rejilla">
  @for (libro of visibles(); track libro.id) {
    <app-libro-card [libro]="libro" (reservar)="reservar($event)" />
  } @empty {
    <p>No hay libros que coincidan.</p>
  }
</section>
```

- `localStorage` entre `try/catch`: en modo privado o con las *cookies* bloqueadas lanza una excepción, y un buscador no debe romper la página por eso.
- El atajo comprueba `destino instanceof Element` antes de llamar a `closest()`. 🔎 Comprobado: un `keydown` lanzado sobre `document` tiene como `target` el propio `document`, que no tiene `closest`, y sin esa comprobación el atajo fallaría con `TypeError`. El test lo cubre lanzando el *event* sobre `document`.

**3. `SelectorHogar` con `linkedSignal`.** Su tipo, `Opcion`, no es de ningún dominio (cualquier objeto con `id` y `nombre`), así que va en `shared/interfaces/`, un archivo por tipo, y no dentro del *component*:

```ts
// shared/interfaces/opcion.ts
/** Una opción de una lista de elección: cualquier objeto con id y nombre. */
export interface Opcion {
  id: number;
  nombre: string;
}
```

```ts
// shared/components/selector-hogar/selector-hogar.ts
import { Component, input, linkedSignal, output } from '@angular/core';
import { Opcion } from '../../interfaces/opcion';

@Component({
  selector: 'app-selector-hogar',
  templateUrl: './selector-hogar.html',
})
export class SelectorHogar {
  readonly hogares = input.required<Opcion[]>();
  readonly cambio = output<Opcion>();

  /** Escribible por el usuario, pero se recalcula cuando cambia la lista: conserva la selección
   * si el hogar sigue existiendo; si no, el primero. */
  readonly seleccionado = linkedSignal<Opcion[], Opcion | undefined>({
    source: this.hogares,
    computation: (hogares, anterior) =>
      hogares.find((h) => h.id === anterior?.value?.id) ?? hogares[0],
  });

  elegir(id: string): void {
    const hogar = this.hogares().find((h) => h.id === Number(id));
    if (hogar) {
      this.seleccionado.set(hogar);
      this.cambio.emit(hogar);
    }
  }
}
```

```html
<!-- shared/components/selector-hogar/selector-hogar.html -->
<label>
  Hogar
  <select #selectorHogar (change)="elegir(selectorHogar.value)">
    @for (hogar of hogares(); track hogar.id) {
      <option [value]="hogar.id" [selected]="hogar.id === seleccionado()?.id">
        {{ hogar.nombre }}
      </option>
    }
  </select>
</label>
```

**4. `SelectorCantidad` con `model()`:**

```ts
// shared/components/selector-cantidad/selector-cantidad.ts
import { Component, input, model } from '@angular/core';

@Component({
  selector: 'app-selector-cantidad',
  templateUrl: './selector-cantidad.html',
})
export class SelectorCantidad {
  readonly valor = model(1); // input "valor" + output "valorChange" → [(valor)]
  readonly min = input(0);
  readonly max = input(Infinity);
}
```

```html
<!-- shared/components/selector-cantidad/selector-cantidad.html -->
<button
  type="button"
  (click)="valor.update((v) => v - 1)"
  [disabled]="valor() <= min()"
  aria-label="Menos"
>
  −
</button>
<span aria-live="polite">{{ valor() }}</span>
<button
  type="button"
  (click)="valor.update((v) => v + 1)"
  [disabled]="valor() >= max()"
  aria-label="Más"
>
  +
</button>
```

**5. Carrito compartido.** El *service*, con el patrón "signal privado + versión *read-only* + métodos". Vive en `core/carrito/`: lo usan la página del catálogo y un resumen de otra parte de la pantalla, y lo que comparten varias pantallas es un *singleton* de la app (§2 del módulo 40). Por eso no importa el `Libro` del catálogo (`core/` no conoce las *features*): declara lo que necesita de un libro, `LibroReservable`, y cualquier `Libro` lo cumple, porque TypeScript compara la forma de los tipos, no su nombre. Los dos tipos, en el `interfaces/` de su área, no en el *service*:

```ts
// core/carrito/interfaces/carrito.models.ts
/** Lo que el carrito necesita de un libro: cualquier libro del catálogo lo cumple. */
export interface LibroReservable {
  id: number;
  titulo: string;
  ejemplares_disponibles: number;
}

export interface LineaReserva {
  libro: LibroReservable;
  cantidad: number;
}
```

```ts
// core/carrito/carrito-reservas.ts
import { computed, Service, signal } from '@angular/core';
import { LibroReservable, LineaReserva } from './interfaces/carrito.models';

@Service() // Angular 22: equivalente a @Injectable({ providedIn: 'root' })
export class CarritoReservas {
  private readonly _lineas = signal<LineaReserva[]>([]);
  readonly lineas = this._lineas.asReadonly(); // fuera solo se lee
  readonly total = computed(() => this._lineas().reduce((s, l) => s + l.cantidad, 0));

  anadir(libro: LibroReservable): void {
    this._lineas.update((lineas) =>
      lineas.some((l) => l.libro.id === libro.id) ? lineas : [...lineas, { libro, cantidad: 1 }],
    );
  }

  cambiarCantidad(id: number, cantidad: number): void {
    this._lineas.update(
      (lineas) => lineas.map((l) => (l.libro.id === id ? { ...l, cantidad } : l)), // nuevo array, no mutar
    );
  }

  quitar(id: number): void {
    this._lineas.update((lineas) => lineas.filter((l) => l.libro.id !== id));
  }
}
```

Lo usan dos components: `CatalogoPage` (añade al reservar) y `ResumenCarrito`, un resumen que vive en otra parte de la página (en `core/carrito/resumen-carrito/`, junto a su *service*). El resumen usa `SelectorCantidad` con `[valor]` + `(valorChange)` en vez de `[(valor)]`, porque el *state* no es un signal suyo sino del *service*:

```ts
// core/carrito/resumen-carrito/resumen-carrito.ts
import { Component, inject } from '@angular/core';
import { SelectorCantidad } from '../../../shared/components/selector-cantidad/selector-cantidad';
import { CarritoReservas } from '../carrito-reservas';

@Component({
  selector: 'app-resumen-carrito',
  imports: [SelectorCantidad],
  templateUrl: './resumen-carrito.html',
})
export class ResumenCarrito {
  protected readonly carrito = inject(CarritoReservas);
}
```

```html
<!-- core/carrito/resumen-carrito/resumen-carrito.html -->
<h2>Reservas ({{ carrito.total() }})</h2>
<ul>
  @for (linea of carrito.lineas(); track linea.libro.id) {
    <li>
      {{ linea.libro.titulo }}
      <app-selector-cantidad
        [valor]="linea.cantidad"
        (valorChange)="carrito.cambiarCantidad(linea.libro.id, $event)"
        [min]="1"
        [max]="linea.libro.ejemplares_disponibles"
      />
      <button type="button" (click)="carrito.quitar(linea.libro.id)">Quitar</button>
    </li>
  } @empty {
    <li>Aún no has reservado nada.</li>
  }
</ul>
```

```html
<!-- app.html -->
<main>
  <h1>Biblioteca</h1>
  <app-catalogo-page />
  <aside><app-resumen-carrito /></aside>
</main>
<router-outlet />
```

**6.** El `viewChild.required('campo')` y el atajo con `host: { '(document:keydown)': 'atajo($event)' }` están en `CatalogoPage`, arriba.

**Tests.** Los `effect` se ejecutan durante la *change detection*: después de cambiar el filtro hay que `await fixture.whenStable()` antes de mirar `localStorage`. El `linkedSignal` se prueba cambiando el input con `setInput`, sin pintar nada:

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

describe('CatalogoPage', () => {
  beforeEach(() => localStorage.clear());

  it('pinta una tarjeta por libro y el contador con @let', async () => {
    const { el } = await crear();
    expect(el.querySelectorAll('app-libro-card').length).toBe(3);
    expect(el.querySelector('.contador')?.textContent).toContain('3 libros · 3 ejemplares');
  });

  it('filtra por título o autor, sin acentos, y recalcula el total', async () => {
    const { fixture, cmp, el } = await crear();
    escribir(el, 'garcia');
    await fixture.whenStable();
    expect(cmp.total()).toBe(1);
    expect(el.querySelector('app-libro-card h3')?.textContent).toBe('Cien años de soledad');

    escribir(el, 'zzz');
    await fixture.whenStable();
    expect(el.textContent).toContain('No hay libros que coincidan.');
  });

  it('guarda el filtro con un effect y lo recupera al iniciar', async () => {
    const primero = await crear();
    escribir(primero.el, 'dune');
    await primero.fixture.whenStable(); // los effects se ejecutan en la detección de cambios
    expect(localStorage.getItem('catalogo.filtro')).toBe('dune');

    const segundo = await crear();
    expect(segundo.cmp.filtro()).toBe('dune');
    expect(segundo.cmp.total()).toBe(2);
  });

  it('"/" enfoca el buscador, salvo si ya estás escribiendo', async () => {
    const { el } = await crear();
    const campo = el.querySelector<HTMLInputElement>('input[type=search]')!;
    const evento = new KeyboardEvent('keydown', { key: '/', cancelable: true });
    document.dispatchEvent(evento);
    expect(document.activeElement).toBe(campo);
    expect(evento.defaultPrevented).toBe(true);

    const dentro = new KeyboardEvent('keydown', { key: '/', cancelable: true, bubbles: true });
    campo.dispatchEvent(dentro); // escribiendo en el propio campo: la "/" se escribe
    expect(dentro.defaultPrevented).toBe(false);
  });

  it('reservar añade al carrito compartido', async () => {
    const { el } = await crear();
    el.querySelector<HTMLButtonElement>('app-libro-card button')!.click();
    expect(
      TestBed.inject(CarritoReservas)
        .lineas()
        .map((l) => l.libro.titulo),
    ).toEqual(['Dune']);
  });
});
```

```ts
// shared/components/selector-hogar/selector-hogar.spec.ts
import { TestBed } from '@angular/core/testing';
import { SelectorHogar } from './selector-hogar';
import { Opcion } from '../../interfaces/opcion';

const CASA: Opcion = { id: 1, nombre: 'Casa' };
const PLAYA: Opcion = { id: 2, nombre: 'Apartamento playa' };
const PADRES: Opcion = { id: 3, nombre: 'Casa de mis padres' };

describe('SelectorHogar (linkedSignal)', () => {
  it('conserva la selección si sigue en la lista; si no, vuelve al primero', async () => {
    const fixture = TestBed.createComponent(SelectorHogar);
    fixture.componentRef.setInput('hogares', [CASA, PLAYA]);
    await fixture.whenStable();
    const cmp = fixture.componentInstance;
    expect(cmp.seleccionado()).toEqual(CASA); // por defecto, el primero

    const select = (fixture.nativeElement as HTMLElement).querySelector('select')!;
    select.value = '2';
    select.dispatchEvent(new Event('change'));
    expect(cmp.seleccionado()).toEqual(PLAYA); // escribible por el usuario

    fixture.componentRef.setInput('hogares', [PADRES, PLAYA]); // llega una lista nueva…
    expect(cmp.seleccionado()).toEqual(PLAYA); // …y PLAYA sigue: se conserva

    fixture.componentRef.setInput('hogares', [PADRES]);
    expect(cmp.seleccionado()).toEqual(PADRES); // ya no está: el primero
  });

  it('emite el hogar elegido', async () => {
    const fixture = TestBed.createComponent(SelectorHogar);
    fixture.componentRef.setInput('hogares', [CASA, PLAYA]);
    await fixture.whenStable();
    const elegidos: Opcion[] = [];
    fixture.componentInstance.cambio.subscribe((h) => elegidos.push(h));
    fixture.componentInstance.elegir('2');
    expect(elegidos).toEqual([PLAYA]);
  });
});
```

```ts
// shared/components/selector-cantidad/selector-cantidad.spec.ts
import { Component, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { SelectorCantidad } from './selector-cantidad';

@Component({
  imports: [SelectorCantidad],
  template: `<app-selector-cantidad [(valor)]="cantidad" [min]="1" [max]="3" />`,
})
class Padre {
  readonly cantidad = signal(1);
}

describe('SelectorCantidad (model)', () => {
  it('sincroniza en los dos sentidos con la signal del padre y respeta los límites', async () => {
    const fixture = TestBed.createComponent(Padre);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const [menos, mas] = Array.from(el.querySelectorAll('button'));
    expect(menos.disabled).toBe(true); // ya está en el mínimo

    mas.click();
    mas.click();
    await fixture.whenStable();
    expect(fixture.componentInstance.cantidad()).toBe(3); // hijo → padre
    expect(mas.disabled).toBe(true);

    fixture.componentInstance.cantidad.set(2); // padre → hijo
    await fixture.whenStable();
    expect(el.querySelector('span')?.textContent).toBe('2');
  });
});
```

```ts
// core/carrito/carrito.spec.ts
import { TestBed } from '@angular/core/testing';
import { CarritoReservas } from './carrito-reservas';
import { ResumenCarrito } from './resumen-carrito/resumen-carrito';
import { LibroReservable } from './interfaces/carrito.models';

const DUNE: LibroReservable = { id: 1, titulo: 'Dune', ejemplares_disponibles: 2 };

describe('CarritoReservas', () => {
  it('no duplica, cambia cantidades sin mutar y quita', () => {
    const carrito = TestBed.inject(CarritoReservas);
    carrito.anadir(DUNE);
    carrito.anadir(DUNE);
    expect(carrito.total()).toBe(1);
    const antes = carrito.lineas();
    carrito.cambiarCantidad(1, 2);
    expect(carrito.lineas()).not.toBe(antes); // array nuevo: por eso notifica
    expect(carrito.total()).toBe(2);
    carrito.quitar(1);
    expect(carrito.lineas()).toEqual([]);
  });

  it('dos componentes ven el mismo estado (un único servicio en la app)', async () => {
    const carrito = TestBed.inject(CarritoReservas);
    const fixture = TestBed.createComponent(ResumenCarrito);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('Aún no has reservado nada.');

    carrito.anadir(DUNE); // como si lo hiciera CatalogoPage
    await fixture.whenStable();
    expect(el.querySelector('h2')?.textContent).toBe('Reservas (1)');

    el.querySelector<HTMLButtonElement>('button[aria-label="Más"]')!.click();
    await fixture.whenStable();
    expect(carrito.total()).toBe(2);
    expect(el.querySelector<HTMLButtonElement>('button[aria-label="Más"]')!.disabled).toBe(true);
  });
});
```

```bash
ng test --watch=false     # 7 archivos, 18 tests
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Qué ventajas tienen los signals frente a propiedades normales con Zone.js?
2. ¿Por qué `computed` es *lazy* y *memoized*? ¿Qué son las *dynamic dependencies*?
3. ¿Cuándo usar `effect` y cuándo no?
4. ¿Qué problema resuelve `linkedSignal`?
5. ¿Qué diferencia hay entre `input`, `model` y `output`?
6. ¿Por qué mutar un array dentro de un signal no actualiza la *view*?
