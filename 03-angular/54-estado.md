# 54 · Gestión de estado (*state management*)

> **Objetivo:** decidir **dónde vive cada dato** y cómo se comparte: *local state* del *component*, *server state* (cacheado), *global state* de la aplicación; implementar *stores* con signals en *services* (lo recomendado para la mayoría de apps), reconocer el *pattern* clásico con `BehaviorSubject`, conocer **NgRx SignalStore** para cuando el *state* crece, y saber leer y mantener el **Store clásico** de NgRx (*actions*, *reducers*, *effects*, *selectors*) que llevan muchas aplicaciones grandes.
>
> **Documentación oficial:** [Signals: sharing state](https://angular.dev/guide/signals) · [NgRx SignalStore](https://ngrx.io/guide/signals) · [SignalStore: entities](https://ngrx.io/guide/signals/signal-store/entity-management) · [rxMethod](https://ngrx.io/guide/signals/rxjs-integration) · [NgRx Store](https://ngrx.io/guide/store) · [Effects](https://ngrx.io/guide/effects) · [Entity](https://ngrx.io/guide/entity)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de NgRx: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En Gastos, el **hogar activo** ("Casa" o "Piso de la playa") aparece en la cabecera, decide qué movimientos ves, qué categorías salen en el formulario y si eres administrador de ese hogar. Si cada pantalla lo guarda a su manera:

1. **Se desincroniza.** Cambias de hogar en el selector y la cabecera sigue diciendo "Casa", porque guardó su propia copia al abrirse.
2. ***Prop drilling*.** Para no copiarlo, lo pasas de padre a hijo por `input`s… a través de cinco *components* que no lo necesitan.
3. **Cualquiera lo cambia.** Si el valor es público y escribible, un *component* cualquiera hace `activo.set(...)` y nadie sabe de dónde vino el cambio cuando algo falla.
4. **Sobrevive a quien no debe.** Cierras sesión, entra otra persona en el mismo navegador y ve tus hogares.

Y el error contrario, igual de frecuente: **meterlo todo en un *store* global** "por si acaso", incluidos los movimientos que vienen del servidor. Ahora tienes dos copias (la del servidor y la tuya) y te toca sincronizarlas.

Este módulo va de decidir **dónde vive cada dato** y, para lo que de verdad es global, de construir un ***store***: un *service* con un *state* privado, *selectors* de solo lectura y *actions* con nombre de negocio. Lo verás sin librerías (*signals* en un *service*), con **NgRx SignalStore** y con el **NgRx Store clásico** (Redux), que encontrarás en muchas apps grandes.

### La idea en una imagen: cada dato en su sitio

![Árbol de decisión: dónde debe vivir cada dato](img/54-donde-vive.svg)

- **La mayoría de los datos no son "estado global"**: son de un *component*, de la URL, de un *form* o del servidor. Cada uno ya tiene su herramienta (módulos 41, 50, 53 y 51-52).
- El ***server state*** (libros, movimientos) no es tuyo: es una copia de lo que hay en Django. Va en un *resource* o en TanStack Query, que saben cuándo está viejo. No lo copies a un *store*.
- Al *store* global solo llega lo que **es de la app** y comparten varias pantallas: el usuario, el hogar activo, el carrito, las preferencias.

Dentro del *store*, los datos se mueven **en un solo sentido**:

![Unidirectional data flow en un service con signals y en NgRx Store clásico](img/54-flujo.svg)

- El *component* **no escribe** el *state*: llama a una *action* (`seleccionar(2)` o `dispatch(...)`).
- El *state* es **privado** y se reemplaza por uno nuevo (*immutable update*), nunca se muta.
- El *component* **lee** a través de un *selector* (`computed` o `selectSignal`) y se repinta solo cuando cambia lo que lee.
- Lo que toca el exterior (`localStorage`, la API) va en un *effect*, separado de la lógica que calcula el *state*.

Piénsalo como el marcador de un estadio: todo el mundo lo ve (*selectors*), pero solo lo cambia el árbitro cuando pasa algo con nombre: "gol", "fin del partido" (*actions*).

Tres formas de hacer lo mismo:

| | *Service* con *signals* | NgRx SignalStore | NgRx Store clásico |
|---|---|---|---|
| *State* | `signal` privada | `withState` | `createReducer` |
| *Selectors* | `computed` | `withComputed` | `createSelector` |
| *Actions* | Métodos | `withMethods` | `createActionGroup` + `dispatch` |
| Efectos (*side effects*) | Métodos `async`, `effect` | `rxMethod` | `createEffect` |
| Úsalo para | **Casi todo** | Muchos *stores* y un equipo que quiere convenciones | Mantener apps existentes |

### Pruébalo: un *store*, dos *components* y una copia que se queda vieja

Crea este test y ejecútalo con `ng test --watch=false --include src/app/store.spec.ts --reporters=verbose`.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/store.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```ts
// src/app/store.spec.ts
import { Component, computed, inject, Service, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

interface Hogar { id: number; nombre: string }

@Service()
class HogarStore {
  // 1. state privado y escribible
  private readonly estado = signal({ hogares: [{ id: 1, nombre: 'Casa' }, { id: 2, nombre: 'Playa' }] as Hogar[], activoId: 1 });
  // 2. selectores públicos, de solo lectura
  readonly activo = computed(() => this.estado().hogares.find((h) => h.id === this.estado().activoId)!);
  // 3. acciones con nombre de negocio: la única forma de cambiarlo
  seleccionar(id: number) {
    this.estado.update((s) => ({ ...s, activoId: id }));
  }
}

@Component({ selector: 'app-cabecera', template: 'cabecera: {{ store.activo().nombre }}' })
class Cabecera {
  protected readonly store = inject(HogarStore); // lee el selector: siempre al día
}

@Component({ selector: 'app-resumen', template: 'resumen: {{ nombre }}' })
class Resumen {
  protected readonly nombre = inject(HogarStore).activo().nombre; // ❌ copia el valor: una foto
}

@Component({ imports: [Cabecera, Resumen], template: '<app-cabecera /> · <app-resumen />' })
class Pantalla {}

it('un store, varios components', async () => {
  const fixture = TestBed.createComponent(Pantalla);
  await fixture.whenStable();
  console.log('al abrir         →', fixture.nativeElement.textContent);

  TestBed.inject(HogarStore).seleccionar(2); // p. ej., desde el selector de hogar
  await fixture.whenStable();
  console.log('tras seleccionar →', fixture.nativeElement.textContent);
});
```

Salida (sin las líneas `stdout | …` de Vitest):

```text
al abrir         → cabecera: Casa · resumen: Casa
tras seleccionar → cabecera: Playa · resumen: Casa
```

Lo que tienes que ver:

- **La cabecera lee el *selector* en el *template*** (`store.activo().nombre`): cuando el *state* cambia, se repinta sola. **El resumen copió el valor** al crearse: se queda en "Casa" para siempre. Es el *bug* de "se desincroniza", en una línea.
- El *store* no sabe quién lo usa ni cuántos *components* hay: solo expone *selectors* y *actions*. Por eso no hace falta pasar el hogar de padre a hijo.
- Juega con ello: cambia la llamada a `seleccionar(2)` por `TestBed.inject(HogarStore).estado.set(...)` y no compila: `TS2341: Property 'estado' is private`. Esa es la regla 1 del §2, comprobada por TypeScript.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Decidir el tipo de *state* (§1) | Cada dato en la herramienta que ya lo gestiona | Un *store* lleno de copias del servidor que hay que sincronizar |
| *State* privado | Solo el *store* lo cambia | Cualquier *component* lo modifica y no sabes quién fue |
| *Selectors* (`computed`) | Lectura derivada, de solo lectura, que se recalcula sola | Lógica repetida en cada *component*, o copias que se quedan viejas |
| *Actions* con nombre de negocio | Un único sitio por cada cambio (`seleccionar`, `crear`) | `update(...)` sueltos por toda la app |
| *Immutable update* (`{ ...s, activoId }`) | El *signal* detecta el cambio y los *selectors* se recalculan | Mutas el objeto: misma referencia, nadie se entera |
| *Effect* solo para el exterior | Persistir en `localStorage`, analítica | Lógica escondida que cambia *state* desde un `effect` (bucles, órdenes raros) |
| `reiniciar()` en el *logout* | Lo de un usuario no lo ve el siguiente | Fuga de datos entre usuarios del mismo navegador (§7) |
| `rxMethod` (SignalStore) | *Debounce* y cancelación con RxJS dentro del *store* | Carreras entre búsquedas (*race conditions*) |
| *Reducer* puro (Store clásico) | El *state* nuevo solo depende del anterior y de la *action* | Tests difíciles y *bugs* imposibles de reproducir |

### Dónde lo verás en Gastos

- **El hogar activo** (`core/hogar/hogar-store.ts`, módulo 80): un **NgRx SignalStore** con `withState`, `withComputed` (`activo`, `rol`, `puedeEditar`, `esAdmin`) y `withMethods` (`cargar`, `seleccionar`, `crear`, `reiniciar`). Su comentario lo dice claro: guarda **estado de cliente**; los movimientos y tickets son *server state* y viven en TanStack Query.
- **La URL manda** (`core/hogar/hogar.guard.ts`, módulo 80): el *guard* lee `/hogares/:hogarId/…` y llama a `seleccionar(id)`. El *state* global se deriva de la URL, no al revés.
- **La sesión** (`core/auth/auth-store.ts`, módulo 80): usuario y *access token* en *signals* privadas; al cerrar sesión limpia su *state* y hace `queryClient.clear()`.
- **Las notificaciones** (`core/notificaciones/notificaciones-store.ts`, módulo 81): otro *store* pequeño, por dominio.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. ¿Dónde guardarías: el texto del buscador del catálogo, la página actual del listado, los libros y el usuario con sesión iniciada?</summary>

El texto mientras escribes, en un *signal* del *component* (o en la URL si quieres compartir la búsqueda). La página, en la URL (*query param*). Los libros, en un *resource* o en TanStack Query (*server state*). El usuario, en un *store* global (`AuthStore`).
</details>

<details>
<summary>2. Un compañero expone <code>readonly estado = signal(...)</code> como público "para no escribir tantos métodos". ¿Qué problema tiene?</summary>

Que cualquier *component* puede hacer `estado.set(...)`: el *store* deja de controlar sus cambios, no hay un sitio único donde poner validaciones o *logs*, y no puedes saber quién cambió qué. Expón *selectors* (`computed` o `asReadonly()`) y *actions*.
</details>

<details>
<summary>3. Haces <code>this.estado().hogares.push(nuevo)</code> y la lista de la pantalla no cambia. ¿Por qué?</summary>

Porque has mutado el array: el *signal* sigue apuntando al mismo objeto y no avisa a nadie. Crea uno nuevo: `estado.update((s) => ({ ...s, hogares: [...s.hogares, nuevo] }))`.
</details>

<details>
<summary>4. En NgRx Store clásico, ¿qué es una <i>action</i>, un <i>reducer</i>, un <i>effect</i> y un <i>selector</i>?</summary>

Una *action* es un evento con nombre ("qué ha pasado"). El *reducer* es una función pura `(state, action) → state` nuevo. Un *effect* escucha *actions*, hace lo que el *reducer* no puede (HTTP) y despacha otra *action* con el resultado. Un *selector* lee (y deriva) del *state*, memorizado como un `computed`.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: los tipos de *state* (§1), el *store* con *signals* y sus cuatro reglas (§2), el patrón con `BehaviorSubject` (§3), NgRx SignalStore (§4), el Store clásico con *actions*, *reducers*, *effects* y *selectors* (§5), cuál elegir (§6) y la limpieza al cerrar sesión (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

## 1. Tipos de *state*

| Tipo | Ejemplos | Dónde |
|---|---|---|
| **Local de UI** | Un menú abierto, la pestaña activa, el texto de un buscador | `signal` en el *component* |
| **De la URL** | Filtros, página, id del elemento | *Query params* y *route params* (módulo 50) |
| **De *form*** | Lo que el usuario está escribiendo | El modelo del Signal Form (módulo 53) |
| **De servidor** | Libros, gastos, préstamos | *Resources* (`httpResource`) y *caches* (módulo 52) |
| **Global de la aplicación** | Usuario autenticado, hogar activo, preferencias, notificaciones, carrito | Un ***store*** (*service* con signals o SignalStore) |

> El error más común es **subir al *global state* lo que es local o de servidor**. La mayoría de los datos de una app son *server state*: no los copies en un *store* "por si acaso"; deja que los *resources*/*caches* los gestionen y guarda en el *store* solo lo que es de verdad de la aplicación.

## 2. Un *store* con signals en un *service*

El *pattern* de la biblioteca, sin librerías. (Gastos usa la versión con estructura, NgRx SignalStore, para su `HogarStore`: §4.)

```ts
// core/hogar/hogar-store.ts
interface EstadoHogar {
  hogares: Hogar[];
  activoId: number | null;
  cargando: boolean;
}

@Service()
export class HogarStore {
  private readonly api = inject(HogaresApi);
  private readonly almacen = inject(Almacenamiento);                     // módulo 45

  // 1. Estado privado y escribible
  private readonly estado = signal<EstadoHogar>({
    hogares: [],
    activoId: Number(this.almacen.leer('hogarActivo')) || null,
    cargando: false,
  });

  // 2. Selectores públicos (solo lectura)
  readonly hogares = computed(() => this.estado().hogares);
  readonly cargando = computed(() => this.estado().cargando);
  readonly activo = computed(() => {
    const { hogares, activoId } = this.estado();
    return hogares.find((h) => h.id === activoId) ?? hogares[0] ?? null;
  });
  readonly soyAdmin = computed(() => this.activo()?.mi_rol === 'admin');

  constructor() {
    // 3. Efectos de sincronización con el exterior
    effect(() => {
      const id = this.activo()?.id;
      if (id) this.almacen.guardar('hogarActivo', String(id));
    });
  }

  // 4. Acciones: la única forma de cambiar el estado
  async cargar() {
    this.estado.update((s) => ({ ...s, cargando: true }));
    try {
      const hogares = await firstValueFrom(this.api.listar());
      this.estado.update((s) => ({ ...s, hogares, cargando: false }));
    } catch (e) {
      this.estado.update((s) => ({ ...s, cargando: false }));
      throw e;
    }
  }

  seleccionar(id: number) {
    this.estado.update((s) => ({ ...s, activoId: id }));
  }

  async crear(nombre: string) {
    const hogar = await firstValueFrom(this.api.crear({ nombre }));
    this.estado.update((s) => ({ ...s, hogares: [...s.hogares, hogar], activoId: hogar.id }));
  }

  reiniciar() {                                      // al cerrar sesión
    this.estado.set({ hogares: [], activoId: null, cargando: false });
  }
}
```

Las cuatro reglas:

1. ***State* privado**, un único objeto (o varios signals privados).
2. ***Selectors*** con `computed`: los *components* leen, no escriben.
3. ***Actions*** con nombre de negocio (`seleccionar`, `crear`), inmutables (*immutable*: `update` con objetos nuevos).
4. ***Effects*** solo para sincronizar con el exterior (*storage*, analítica).

Cualquier *resource* que dependa del hogar activo (`/hogares/${activo().id}/gastos/`) se recarga solo al cambiarlo.

## 3. El *pattern* clásico con `BehaviorSubject`

Lo encontrarás en muchos proyectos (y en cursos anteriores a las signals):

```ts
const INICIAL: EstadoHogar = { hogares: [], activoId: null };

@Injectable({ providedIn: 'root' })
export class HogarStoreClasico {
  private readonly _estado = new BehaviorSubject<EstadoHogar>(INICIAL);
  readonly estado$ = this._estado.asObservable();

  // distinctUntilChanged() hace lo que computed con signals: no emite si cambia otra parte del state
  readonly hogares$ = this.estado$.pipe(map((s) => s.hogares), distinctUntilChanged());
  readonly activo$ = this.estado$.pipe(
    map((s) => s.hogares.find((h) => h.id === s.activoId) ?? null),
    distinctUntilChanged(),
  );

  seleccionar(id: number) {
    this._estado.next({ ...this._estado.getValue(), activoId: id });
  }
}
```

Mismas ideas (privado, *selectors*, *actions*), con Observables: en los *components* se lee con `async` pipe o `toSignal`, y hay que cuidar las *subscriptions*. Para código nuevo, la versión con signals es más simple; para migrar, `toSignal(store.activo$)` permite usarla desde *components* modernos sin reescribir el *store*.

## 4. NgRx SignalStore

Cuando hay **varios *stores*** con mucha lógica, quieres una estructura **común** para todo el equipo, *devtools*, *entities* normalizadas o *plugins* reutilizables, **NgRx SignalStore** da esa estructura sobre signals, con muy poco *boilerplate*:

> ⚠️ Este *store* guarda préstamos, que son *server state*: es la excepción a la regla del §1, y hay que saber cuándo compensa. Aquí, porque la pantalla trabaja **sobre lo cargado** (busca por título sin ir a la API, que no tiene `?search=`) y porque es el caso que encontrarás en las apps con NgRx. El precio es el del §1: tú respondes de que la copia no se quede vieja (se recarga al cambiar el filtro, se actualiza tras `devolver` y se vacía en el *logout*). En Gastos, los datos del servidor van en TanStack Query y los *stores* solo guardan lo de la app (el hogar activo, las notificaciones en vivo).

```bash
npm i @ngrx/signals
```

```ts
// features/admin/services/prestamos-store.ts
import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withHooks, withMethods, withState } from '@ngrx/signals';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { setAllEntities, updateEntity, withEntities } from '@ngrx/signals/entities';
import { tapResponse } from '@ngrx/operators';
import { firstValueFrom, pipe, switchMap, tap } from 'rxjs';
import { FiltroPrestamos, Prestamo } from '../interfaces/admin.models';

interface EstadoPrestamos {
  filtro: FiltroPrestamos;
  busqueda: string;                    // sobre los títulos ya cargados
  cargando: boolean;
  error: string | null;
}
/** Filtro de la pantalla → consulta a la API. */
const CONSULTA = { activos: { estado: 'activo' }, vencidos: { vencidos: true }, todos: {} } as const;
const vencido = (p: Prestamo) => p.estado === 'activo' && Date.parse(p.fecha_limite) < Date.now();

export const PrestamosStore = signalStore(
  { providedIn: 'root' },
  withState<EstadoPrestamos>({ filtro: 'activos', busqueda: '', cargando: false, error: null }),
  withEntities<Prestamo>(),                                         // ids + entityMap + entities()
  withComputed(({ entities, busqueda }) => ({
    visibles: computed(() => {
      const t = busqueda().trim().toLowerCase();
      return t ? entities().filter((p) => p.libro.titulo.toLowerCase().includes(t)) : entities();
    }),
    totalVencidos: computed(() => entities().filter(vencido).length),
  })),
  withMethods((store, api = inject(PrestamosApi)) => ({
    cambiarFiltro(filtro: FiltroPrestamos) {
      patchState(store, { filtro });                                 // cargar() escucha la signal: recarga sola
    },
    buscar(busqueda: string) {
      patchState(store, { busqueda });
    },
    // rxMethod: un método que acepta un valor, una signal o un Observable, con operadores de RxJS
    cargar: rxMethod<FiltroPrestamos>(
      pipe(
        tap(() => patchState(store, { cargando: true })),
        switchMap((filtro) =>                                         // cambiar de filtro cancela la anterior
          api.listar(CONSULTA[filtro]).pipe(
            tapResponse({
              next: (r) => patchState(store, setAllEntities(r.results), { cargando: false, error: null }),
              error: () => patchState(store, { cargando: false, error: 'No se pudieron cargar los préstamos' }),
            }),
          ),
        ),
      ),
    ),
    async devolver(id: number) {
      const p = await firstValueFrom(api.devolver(id));
      patchState(store, updateEntity({ id, changes: { estado: p.estado } }));
    },
  })),
  withHooks({
    onInit(store) {
      store.cargar(store.filtro);                // pasar una signal: se vuelve a ejecutar cada vez que cambia
    },
  }),
);
```

```ts
// la página (smart) inyecta el store…
export default class AdminPage {
  protected readonly prestamos = inject(PrestamosStore);
}
```

```html
<!-- …y se lo da al panel (presentational), que no sabe de dónde salen los datos -->
<app-panel-prestamos
  [prestamos]="prestamos.visibles()"
  [busqueda]="prestamos.busqueda()"
  [totalVencidos]="prestamos.totalVencidos()"
  (buscar)="prestamos.buscar($event)"
  (devolver)="prestamos.devolver($event)"
/>
```

> 📝 **Dos detalles de la API de préstamos que el *store* respeta** (y que los tipos generados del esquema, módulo 51, comprueban por ti): un préstamo solo puede estar `activo` o `devuelto` (vencido = activo con la fecha límite pasada; la API tiene `GET /prestamos/vencidos/`), así que una comparación con `'vencido'` ni siquiera compilaría; y la API no admite `?search=`. Por eso el filtro va a la API y la búsqueda se hace sobre lo ya cargado.

- `withState` crea un signal por propiedad (`store.filtro()`); `patchState` lo actualiza de forma inmutable.
- `withEntities` gestiona colecciones normalizadas (*entities* por id) con funciones `addEntity`, `setAllEntities`, `updateEntity`, `removeEntity`… *Normalizada* quiere decir que, en vez de un array, guarda `ids: [1, 2]` más `entityMap: { 1: {…}, 2: {…} }`. Cambiar un préstamo es tocar una clave (`updateEntity`), sin recorrer ni copiar la lista; `entities()` te devuelve el array para pintarlo.
- `tapResponse` (de `@ngrx/operators`) es un `tap` con `next` y `error` que **no deja pasar el error**: el *stream* de `rxMethod` sigue vivo tras un fallo. Es el "`catchError` dentro del `switchMap`" del módulo 46 (y de §5).
- `pipe(a, b)` suelto (de `rxjs`) crea un *operator* compuesto sin tener todavía un Observable: `rxMethod` se lo aplica a lo que le pases.
- `rxMethod` integra RxJS para *streams* con *debounce*/cancelación. Otras piezas útiles: `withProps` (añadir propiedades no reactivas, como *services* inyectados o *resources* de Angular), `withLinkedState` (*state* derivado escribible, como `linkedSignal`) y `withFeature`. 🔎 En `@ngrx/signals` 22.0 **no** hay un `withResource` oficial (aparece en artículos y en `@angular-architects/ngrx-toolkit`); un *resource* se añade con `withProps(() => ({ datos: httpResource(...) }))`.
- Proveer el *store* en un *component* (`providers: [PrestamosStore]`, sin `providedIn: 'root'`) le da vida local a esa pantalla.
- Se extiende con `signalStoreFeature` para reutilizar comportamientos (por ejemplo, un `withCargaYError()` común a todos los *stores*).

> 📝 NgRx también tiene el **Store clásico** (Redux: *actions*, *reducers*, *effects*, *selectors*). Es potente pero verboso; lo verás en proyectos grandes con años, así que la sección siguiente lo construye entero. Para proyectos nuevos, SignalStore (o *services* con signals) es la recomendación actual del propio equipo de NgRx para la mayoría de casos.

## 5. NgRx Store clásico (Redux): para leerlo y mantenerlo

Muchas ofertas de trabajo con Angular piden **NgRx**, y casi siempre se refieren al Store **clásico**: el que llevan las aplicaciones grandes escritas entre 2017 y 2024. Para código nuevo, la recomendación sigue siendo la de las secciones anteriores; pero tienes que saber **leerlo, depurarlo y ampliarlo**, porque te lo vas a encontrar. Es la misma pantalla de préstamos de la sección 4, ahora con el Store clásico, para comparar. Este código no está en `code_base/1.biblioteca-practica/` (el commit del módulo 54 tiene el SignalStore de la sección 4): si quieres probarlo, créate una rama (por ejemplo `ngrx-store`) y copia el código de esta sección, que es el de referencia. En la estructura del proyecto (módulo 40, §2), las *actions*, el *reducer* y los *effects* son el *data-access* de la *feature* (`features/prestamos/services/clasico/`) y la pantalla es una *page* (`pages/prestamos-clasico/`).

```bash
npm i @ngrx/store @ngrx/effects @ngrx/entity @ngrx/store-devtools
```

El flujo es siempre el mismo, en un solo sentido:

```text
componente ──dispatch(acción)──▶ reducer (función pura) ──▶ estado nuevo ──selector──▶ componente
                    │
                    └──▶ effect (HTTP…) ──dispatch(acción con el resultado)──▶ reducer
```

***Actions*: eventos, no órdenes.** Una *action* describe **qué ha pasado** (`[Préstamos · Página] Filtro cambiado`), no qué hay que hacer (`cargarPrestamos`). Así varios *reducers* y *effects* pueden reaccionar al mismo evento sin que el *component* lo sepa, y el historial de las *devtools* se lee como un relato de lo que hizo el usuario.

El filtro de la pantalla es un tipo de la *feature*: en su `interfaces/`, como todos.

```ts
// en tu rama ngrx-store: features/prestamos/interfaces/prestamos.models.ts (lo que añade)
export type Filtro = 'activos' | 'vencidos' | 'todos';
```

```ts
// en tu rama ngrx-store: features/prestamos/services/clasico/prestamos.actions.ts
import { createActionGroup, emptyProps, props } from '@ngrx/store';
import { Prestamo } from '../../../../core/api/tipos';
import { Filtro } from '../../interfaces/prestamos.models';

/**
 * Las acciones son EVENTOS ("qué ha pasado"), no órdenes: [Origen] Qué pasó.
 * createActionGroup genera un creador por evento: 'Filtro cambiado' → PrestamosPagina.filtroCambiado({ filtro }).
 * Sin tildes en los nombres de evento: 'Búsqueda cambiada' generaría PrestamosPagina.búsquedaCambiada.
 */
export const PrestamosPagina = createActionGroup({
  source: 'Préstamos · Página',
  events: {
    Abierta: emptyProps(),
    'Filtro cambiado': props<{ filtro: Filtro }>(),
    'Busqueda cambiada': props<{ busqueda: string }>(),
    'Devolver pulsado': props<{ id: number }>(),
  },
});

/** Lo que responde la API: lo despachan los effects, nunca los componentes. */
export const PrestamosApiActions = createActionGroup({
  source: 'Préstamos · API',
  events: {
    'Carga correcta': props<{ prestamos: Prestamo[] }>(),
    'Carga fallida': props<{ error: string }>(),
    'Devolucion correcta': props<{ prestamo: Prestamo }>(),
    'Devolucion fallida': props<{ id: number; error: string }>(),
  },
});
```

> 🔎 **Las tildes pasan al nombre del método.** `createActionGroup` convierte `'Búsqueda cambiada'` en `PrestamosPagina.búsquedaCambiada` (TypeScript lo acepta, pero nadie lo escribe bien a la primera: `busquedaCambiada` no compila). Nombres de evento sin tildes; el `source` sí puede llevarlas.

**El *state*: *reducer* + *selectors* con `createFeature`.** El *reducer* es una ***pure function***: recibe el *state* y una *action* y devuelve un *state* **nuevo**. Nada de HTTP, `Date.now()` ni *side effects*. `createFeature` genera además un *selector* por propiedad (`selectFiltro`, `selectCargando`…) y uno para todo el trozo de *state*, con el nombre de la *feature* (`name: 'prestamos'` → `selectPrestamosState`), y `extraSelectors` añade los derivados. `@ngrx/entity` normaliza la colección (`ids` + `entities`) como `withEntities` en SignalStore:

```ts
// en tu rama ngrx-store: features/prestamos/services/clasico/prestamos.feature.ts
import { createEntityAdapter, EntityState } from '@ngrx/entity';
import { createFeature, createReducer, createSelector, on } from '@ngrx/store';
import { Prestamo } from '../../../../core/api/tipos';
import { Filtro } from '../../interfaces/prestamos.models';
import { PrestamosApiActions, PrestamosPagina } from './prestamos.actions';

interface EstadoPrestamos extends EntityState<Prestamo> {
  filtro: Filtro;
  busqueda: string;
  cargando: boolean;
  error: string | null;
}

// El adaptador guarda la colección normalizada: { ids: [1, 2], entities: { 1: {...}, 2: {...} } }
const adaptador = createEntityAdapter<Prestamo>();

const inicial: EstadoPrestamos = adaptador.getInitialState({
  filtro: 'activos',
  busqueda: '',
  cargando: false,
  error: null,
});

const vencido = (p: Prestamo, ahora = Date.now()) =>
  p.estado === 'activo' && Date.parse(p.fecha_limite) < ahora;

/**
 * createFeature = reducer + un selector por propiedad (selectFiltro, selectCargando…) en un solo sitio.
 * El reducer es una función PURA: (estado, acción) → estado nuevo. Sin HTTP, sin fechas, sin efectos.
 */
export const prestamosFeature = createFeature({
  name: 'prestamos',
  reducer: createReducer(
    inicial,
    on(PrestamosPagina.abierta, (s) => ({ ...s, cargando: true, error: null })),
    on(PrestamosPagina.filtroCambiado, (s, { filtro }) => ({
      ...s,
      filtro,
      cargando: true,
      error: null,
    })),
    on(PrestamosPagina.busquedaCambiada, (s, { busqueda }) => ({ ...s, busqueda })),
    on(PrestamosApiActions.cargaCorrecta, (s, { prestamos }) =>
      adaptador.setAll(prestamos, { ...s, cargando: false }),
    ),
    on(PrestamosApiActions.cargaFallida, (s, { error }) => ({ ...s, cargando: false, error })),
    on(PrestamosApiActions.devolucionCorrecta, (s, { prestamo }) =>
      adaptador.updateOne({ id: prestamo.id, changes: { estado: prestamo.estado } }, s),
    ),
    on(PrestamosApiActions.devolucionFallida, (s, { error }) => ({ ...s, error })),
  ),
  // Selectores derivados: memorizados (solo se recalculan si cambia lo que leen), como computed()
  extraSelectors: ({ selectPrestamosState, selectBusqueda }) => {
    const { selectAll } = adaptador.getSelectors(selectPrestamosState);
    const selectVisibles = createSelector(selectAll, selectBusqueda, (todos, busqueda) => {
      const t = busqueda.trim().toLowerCase();
      return t ? todos.filter((p) => p.libro.titulo.toLowerCase().includes(t)) : todos;
    });
    const selectTotalVencidos = createSelector(
      selectAll,
      (todos) => todos.filter((p) => vencido(p)).length,
    );
    return { selectTodos: selectAll, selectVisibles, selectTotalVencidos };
  },
});
```

`vencido()` lee el reloj dentro de un *selector*: vale porque no cambia el *state*, pero como el *selector* está memorizado, el número solo se recalcula cuando cambia la lista (un préstamo que vence con la pantalla abierta no se cuenta hasta recargar). Aquí es aceptable; si no lo fuera, la hora iría en el *state* con una *action*.

Los *selectors* creados con `createSelector` están **memorizados** (*memoized*): si lo que leen no ha cambiado, devuelven **el mismo** array, y el *component* no se vuelve a pintar. Es lo que hace `computed()` con signals.

***Effects*: lo que el *reducer* no puede hacer.** Escuchan *actions* (`ofType`), llaman a la API y despachan (*dispatch*) otra *action* con el resultado. Aquí se aplica todo el módulo 46: el *flattening operator* es una **decisión de negocio** (`switchMap` para cargar, `exhaustMap` para un botón que no debe repetirse, `concatMap` si el orden importa, `mergeMap` si da igual), y el `catchError` va **dentro**:

Cada *action* pasa **primero** por los *reducers* y **después** llega a los *effects*: cuando `cargar` se ejecuta, el *store* ya tiene el filtro nuevo. Por eso lo lee del *store* con `concatLatestFrom` (el valor actual de un *selector*, leído en el momento de la *action*) en vez de sacarlo de la *action*: `abierta` no lleva filtro, y así las dos *actions* comparten el mismo código.

```ts
// en tu rama ngrx-store: features/prestamos/services/clasico/prestamos.effects.ts
import { inject } from '@angular/core';
import { Actions, createEffect, ofType } from '@ngrx/effects';
import { concatLatestFrom } from '@ngrx/operators';
import { Store } from '@ngrx/store';
import { catchError, exhaustMap, map, of, switchMap } from 'rxjs';
import { PrestamosApi } from '../../../../core/prestamos/prestamos-api';
import { PrestamosApiActions, PrestamosPagina } from './prestamos.actions';
import { prestamosFeature } from './prestamos.feature';

const CONSULTA = {
  activos: { estado: 'activo' },
  vencidos: { vencidos: true },
  todos: {},
} as const;

/**
 * Effects funcionales: escuchan acciones, hacen lo que el reducer no puede (HTTP) y despachan
 * otra acción con el resultado. El operador de aplanamiento es una DECISIÓN (módulo 46).
 */
export const cargar = createEffect(
  (acciones$ = inject(Actions), store = inject(Store), api = inject(PrestamosApi)) =>
    acciones$.pipe(
      ofType(PrestamosPagina.abierta, PrestamosPagina.filtroCambiado),
      concatLatestFrom(() => store.select(prestamosFeature.selectFiltro)),
      // switchMap: si el filtro cambia antes de que llegue la respuesta, la anterior se cancela
      switchMap(([, filtro]) =>
        api.listar(CONSULTA[filtro]).pipe(
          map((pagina) => PrestamosApiActions.cargaCorrecta({ prestamos: pagina.results })),
          // catchError DENTRO del switchMap: fuera, el primer error completaría el effect para siempre
          catchError(() =>
            of(PrestamosApiActions.cargaFallida({ error: 'No se pudieron cargar los préstamos' })),
          ),
        ),
      ),
    ),
  { functional: true },
);

export const devolver = createEffect(
  (acciones$ = inject(Actions), api = inject(PrestamosApi)) =>
    acciones$.pipe(
      ofType(PrestamosPagina.devolverPulsado),
      // exhaustMap: un doble clic en "Devolver" no lanza dos POST
      exhaustMap(({ id }) =>
        api.devolver(id).pipe(
          map((prestamo) => PrestamosApiActions.devolucionCorrecta({ prestamo })),
          catchError(() =>
            of(PrestamosApiActions.devolucionFallida({ id, error: 'No se pudo devolver' })),
          ),
        ),
      ),
    ),
  { functional: true },
);
```

**Registrarlo.** El *store* raíz va en `app.config.ts`; cada *feature* añade su trozo de *state* y sus *effects* **al entrar en su *route***:

```ts
// app.config.ts (extracto)
import { isDevMode } from '@angular/core';
import { provideEffects } from '@ngrx/effects';
import { provideStore } from '@ngrx/store';
import { provideStoreDevtools } from '@ngrx/store-devtools';

export const appConfig: ApplicationConfig = {
  providers: [
    // …
    provideStore(), // el store raíz, vacío: cada feature añade su state con provideState (abajo)
    provideEffects(),
    provideStoreDevtools({ maxAge: 25, logOnly: !isDevMode() }), // Redux DevTools del navegador
  ],
};
```

```ts
// en tu rama ngrx-store: features/prestamos/prestamos.routes.ts (extracto)
import { provideEffects } from '@ngrx/effects';
import { provideState } from '@ngrx/store';
// provideEffects acepta el módulo entero: registra cada createEffect exportado (cargar, devolver)
import * as prestamosEffects from './services/clasico/prestamos.effects';
import { prestamosFeature } from './services/clasico/prestamos.feature';

  {
    // Módulo 54 §5: la misma pantalla con el Store clásico. El estado y los effects se registran
    // al entrar en la ruta (lazy), no al arrancar la app
    path: 'clasico',
    title: 'Mis préstamos (NgRx Store)',
    providers: [provideState(prestamosFeature), provideEffects(prestamosEffects)],
    loadComponent: () => import('./pages/prestamos-clasico/prestamos-clasico').then((m) => m.PrestamosClasico),
  },
```

**El *component*** no sabe nada de HTTP ni de cómo se guarda el *state*: lee con `selectSignal` (un signal, sin `async` *pipe* ni *subscriptions*) y comunica lo que pasa con `dispatch`:

```ts
// en tu rama ngrx-store: features/prestamos/pages/prestamos-clasico/prestamos-clasico.ts
import { Component, inject } from '@angular/core';
import { Store } from '@ngrx/store';
import { Filtro } from '../../interfaces/prestamos.models';
import { PrestamosPagina } from '../../services/clasico/prestamos.actions';
import { prestamosFeature } from '../../services/clasico/prestamos.feature';

/** La misma pantalla que con SignalStore, sobre el Store clásico: lee con selectSignal, escribe con dispatch. */
@Component({
  selector: 'app-prestamos-clasico',
  templateUrl: './prestamos-clasico.html', // OnPush: el valor por defecto en v22 (en proyectos NgRx anteriores lo verás escrito)
})
export class PrestamosClasico {
  private readonly store = inject(Store);
  protected readonly visibles = this.store.selectSignal(prestamosFeature.selectVisibles);
  protected readonly cargando = this.store.selectSignal(prestamosFeature.selectCargando);
  protected readonly error = this.store.selectSignal(prestamosFeature.selectError);
  protected readonly totalVencidos = this.store.selectSignal(prestamosFeature.selectTotalVencidos);

  constructor() {
    this.store.dispatch(PrestamosPagina.abierta());
  }

  protected readonly opcionesFiltro = [
    { valor: 'activos', texto: 'Activos' },
    { valor: 'vencidos', texto: 'Vencidos' },
    { valor: 'todos', texto: 'Todos' },
  ] as const satisfies readonly { valor: Filtro; texto: string }[];

  /** El <select> da un string cualquiera: solo se acepta si es una de las opciones (sin cast). */
  protected filtrar(valor: string) {
    const opcion = this.opcionesFiltro.find((o) => o.valor === valor);
    if (opcion) this.store.dispatch(PrestamosPagina.filtroCambiado({ filtro: opcion.valor }));
  }
  protected buscar(busqueda: string) {
    this.store.dispatch(PrestamosPagina.busquedaCambiada({ busqueda }));
  }
  protected devolver(id: number) {
    this.store.dispatch(PrestamosPagina.devolverPulsado({ id }));
  }
}
```

```html
<!-- features/prestamos/pages/prestamos-clasico/prestamos-clasico.html -->
<select #selectorFiltro aria-label="Filtro" (change)="filtrar(selectorFiltro.value)">
  @for (opcion of opcionesFiltro; track opcion.valor) {
    <option [value]="opcion.valor">{{ opcion.texto }}</option>
  }
</select>
<input #campoBuscar aria-label="Buscar" (input)="buscar(campoBuscar.value)" />
@if (cargando()) {
  <p>Cargando…</p>
}
@if (error(); as e) {
  <p role="alert">{{ e }}</p>
}
<ul>
  @for (p of visibles(); track p.id) {
    <li>
      {{ p.libro.titulo }} ({{ p.estado }})
      @if (p.estado === 'activo') {
        <button type="button" (click)="devolver(p.id)">Devolver</button>
      }
    </li>
  }
</ul>
<p>Vencidos: {{ totalVencidos() }}</p>
```

**Tests.** Es donde el Store clásico brilla: el *reducer* y los *selectors* son *pure functions* (sin `TestBed`), los *effects* se prueban con un *stream* de *actions* de mentira, y el *component* con un `MockStore` cuyos *selectors* fijas a mano:

```ts
// en tu rama ngrx-store: features/prestamos/pages/prestamos-clasico/prestamos-clasico.spec.ts
import { TestBed } from '@angular/core/testing';
import { provideMockActions } from '@ngrx/effects/testing';
import { Action } from '@ngrx/store';
import { MockStore, provideMockStore } from '@ngrx/store/testing';
import { firstValueFrom, NEVER, Observable, of, Subject, throwError, toArray } from 'rxjs';
import { Prestamo } from '../../../../core/api/tipos';
import { PrestamosApi } from '../../../../core/prestamos/prestamos-api';
import { PrestamosApiActions, PrestamosPagina } from '../../services/clasico/prestamos.actions';
import * as efectos from '../../services/clasico/prestamos.effects';
import { prestamosFeature } from '../../services/clasico/prestamos.feature';
import { PrestamosClasico } from './prestamos-clasico';

const p = (
  id: number,
  titulo: string,
  estado: 'activo' | 'devuelto',
  limite = '2099-01-01T00:00:00Z',
) =>
  ({
    id,
    libro: { id, titulo, isbn: '9780441172719' },
    ejemplar: `E-${id}`,
    estado,
    fecha_inicio: '2026-10-01T00:00:00Z',
    fecha_limite: limite,
    multa: null,
  }) as Prestamo;

const { reducer } = prestamosFeature;
const inicial = reducer(undefined, { type: '@@init' });
const estadoRaiz = (s: ReturnType<typeof reducer>) => ({ [prestamosFeature.name]: s });

describe('NgRx Store clásico · reducer y selectores (funciones puras: sin TestBed)', () => {
  it('abrir la página marca cargando; la respuesta normaliza la colección', () => {
    const cargando = reducer(inicial, PrestamosPagina.abierta());
    expect(cargando.cargando).toBe(true);
    const s = reducer(
      cargando,
      PrestamosApiActions.cargaCorrecta({ prestamos: [p(1, 'Dune', 'activo')] }),
    );
    expect(s.ids).toEqual([1]);
    expect(s.entities[1]?.libro.titulo).toBe('Dune');
    expect(s.cargando).toBe(false);
  });

  it('el reducer no muta: devuelve un objeto nuevo y deja el anterior intacto', () => {
    const antes = reducer(
      inicial,
      PrestamosApiActions.cargaCorrecta({ prestamos: [p(1, 'Dune', 'activo')] }),
    );
    const despues = reducer(
      antes,
      PrestamosApiActions.devolucionCorrecta({ prestamo: p(1, 'Dune', 'devuelto') }),
    );
    expect(despues).not.toBe(antes);
    expect(antes.entities[1]?.estado).toBe('activo');
    expect(despues.entities[1]?.estado).toBe('devuelto');
  });

  it('selectores derivados: búsqueda sobre lo cargado y vencidos', () => {
    let s = reducer(
      inicial,
      PrestamosApiActions.cargaCorrecta({
        prestamos: [p(1, 'Dune', 'activo'), p(2, 'Fundación', 'activo', '2020-01-01T00:00:00Z')],
      }),
    );
    s = reducer(s, PrestamosPagina.busquedaCambiada({ busqueda: 'fund' }));
    expect(prestamosFeature.selectVisibles(estadoRaiz(s)).map((x) => x.id)).toEqual([2]);
    expect(prestamosFeature.selectTotalVencidos(estadoRaiz(s))).toBe(1);
  });

  it('los selectores están memorizados: mismo estado → mismo array (no se repinta)', () => {
    const s = reducer(
      inicial,
      PrestamosApiActions.cargaCorrecta({ prestamos: [p(1, 'Dune', 'activo')] }),
    );
    const raiz = estadoRaiz(s);
    expect(prestamosFeature.selectVisibles(raiz)).toBe(prestamosFeature.selectVisibles(raiz));
  });
});

describe('NgRx Store clásico · effects', () => {
  let acciones$: Subject<Action>;
  let api: { listar: ReturnType<typeof vi.fn>; devolver: ReturnType<typeof vi.fn> };

  beforeEach(() => {
    acciones$ = new Subject<Action>();
    api = { listar: vi.fn(), devolver: vi.fn() };
    TestBed.configureTestingModule({
      providers: [
        provideMockActions(() => acciones$ as Observable<Action>),
        provideMockStore({ initialState: estadoRaiz({ ...inicial, filtro: 'vencidos' }) }),
        { provide: PrestamosApi, useValue: api },
      ],
    });
  });

  it('cargar: pide a la API según el filtro del store y despacha cargaCorrecta', async () => {
    api.listar.mockReturnValue(
      of({ next: null, previous: null, results: [p(1, 'Dune', 'activo')] }),
    );
    const resultado = firstValueFrom(TestBed.runInInjectionContext(() => efectos.cargar()));
    acciones$.next(PrestamosPagina.abierta());
    expect(await resultado).toEqual(
      PrestamosApiActions.cargaCorrecta({ prestamos: [p(1, 'Dune', 'activo')] }),
    );
    expect(api.listar).toHaveBeenCalledWith({ vencidos: true });
  });

  it('cargar: un error se convierte en acción y el effect SIGUE vivo', async () => {
    api.listar
      .mockReturnValueOnce(throwError(() => new Error('500')))
      .mockReturnValueOnce(of({ next: null, previous: null, results: [] }));
    const dos = firstValueFrom(
      TestBed.runInInjectionContext(() => efectos.cargar()).pipe(toArray()),
    );
    acciones$.next(PrestamosPagina.abierta());
    acciones$.next(PrestamosPagina.abierta());
    acciones$.complete();
    expect((await dos).map((a) => a.type)).toEqual([
      PrestamosApiActions.cargaFallida.type,
      PrestamosApiActions.cargaCorrecta.type,
    ]);
  });

  it('devolver: exhaustMap ignora el segundo clic mientras el primero está en curso', () => {
    api.devolver.mockReturnValue(NEVER);
    TestBed.runInInjectionContext(() => efectos.devolver()).subscribe();
    acciones$.next(PrestamosPagina.devolverPulsado({ id: 1 }));
    acciones$.next(PrestamosPagina.devolverPulsado({ id: 1 }));
    expect(api.devolver).toHaveBeenCalledTimes(1);
  });
});

describe('NgRx Store clásico · componente con MockStore', () => {
  it('pinta lo que dicen los selectores y despacha eventos', async () => {
    TestBed.configureTestingModule({ providers: [provideMockStore()] });
    const store = TestBed.inject(MockStore);
    store.overrideSelector(prestamosFeature.selectVisibles, [p(1, 'Dune', 'activo')]);
    store.overrideSelector(prestamosFeature.selectCargando, false);
    store.overrideSelector(prestamosFeature.selectError, null);
    store.overrideSelector(prestamosFeature.selectTotalVencidos, 0);
    const despachadas: Action[] = [];
    store.scannedActions$.subscribe((a) => despachadas.push(a));

    const fixture = TestBed.createComponent(PrestamosClasico);
    await fixture.whenStable();
    const el: HTMLElement = fixture.nativeElement;
    expect(el.textContent).toContain('Dune (activo)');

    el.querySelector<HTMLButtonElement>('button')!.click();
    expect(despachadas.map((a) => a.type)).toContain(PrestamosPagina.devolverPulsado.type);
    expect(despachadas).toContainEqual(PrestamosPagina.abierta());
  });
});
```

Los 8 tests pasan, y el resto del proyecto (179 tests) sigue en verde.

> 🔎 **El coste, medido.** `provideStore()` + `provideEffects()` + `provideStoreDevtools()` en `app.config.ts` suben el *bundle* inicial de 471 a 501 kB (de 134 a 142 kB comprimido): pasa el aviso del *budget* (480 kB, módulo 57) y, por muy poco, el error (500 kB), así que `ng build` falla: el núcleo del Store se carga al arrancar aunque solo lo use una pantalla. Con `logOnly: true` las *devtools* siguen en el *bundle* de producción (registran pero no permiten "viajar en el tiempo"); para quitarlas del todo, provéelas solo en `environment.development.ts`.

Cómo se corresponden las piezas:

| NgRx Store clásico | NgRx SignalStore (§4) | *Service* con signals (§2) |
|---|---|---|
| `createActionGroup` + `dispatch` | Métodos (`withMethods`) | Métodos del *service* |
| `createReducer` + `on` | `patchState` | `estado.update(...)` |
| *Selectors* (`createSelector`) | `withComputed` | `computed` |
| `createEffect` | `rxMethod` | Métodos `async` / `rxResource` |
| `@ngrx/entity` | `withEntities` | A mano |
| `selectSignal` | Los signals del *store* | Los signals del *service* |
| Redux DevTools | `withDevtools` (`@angular-architects/ngrx-toolkit`) | — |

Lo que aporta frente a los otros dos: **trazabilidad** (cada cambio del *state* es una *action* con nombre que se ve en las *devtools*), **desacoplamiento** (*decoupling*: un evento, varios *reducers* y *effects* que reaccionan) y tests muy sencillos. Lo que cuesta: tres o cuatro archivos por *feature* para lo que en un *service* son veinte líneas. Por eso compensa en aplicaciones grandes con muchos equipos, y pesa en las pequeñas.

## 6. ¿Cuál elijo?

| Situación | Elección |
|---|---|
| App pequeña o mediana, equipo pequeño | *Services* con signals (sección 2) |
| Muchos *stores* con lógica, equipo grande, quieres convenciones y *devtools* | NgRx SignalStore |
| Proyecto existente con `BehaviorSubject` | Mantén el *pattern*; usa `toSignal` en *components* nuevos; migra poco a poco si aporta |
| Proyecto existente con NgRx Store clásico | Mantenlo; SignalStore puede convivir para *features* nuevas |
| *Server state* con *cache*/invalidación compleja | TanStack Query (módulo 52) y un *store* pequeño solo para lo de la app |
| Una pantalla que filtra u ordena en el cliente una lista ya cargada | Un *store* de esa *feature*, con recarga explícita (§4) |

## 7. Limpiar el *state* al cerrar sesión

Todo *store* raíz con datos de usuario debe poder **reiniciarse**: al hacer *logout*, otro usuario podría iniciar sesión en el mismo navegador.

```ts
// AuthStore (módulo 51)
private readonly hogarStore = inject(HogarStore);      // ⚠️ inject() en el campo, no dentro de logout() (NG0203)
private readonly cache = inject(CacheHttp);

logout() {
  ...
  this.hogarStore.reiniciar();
  this.cache.limpiar();
}
```

O, más desacoplado: un `Subject` `sesionCerrada$` en `AuthStore` al que cada *store* hace `subscribe` (así `AuthStore` no necesita conocer, ni crear, cada *store*: inyectar en `AuthStore` un `PrestamosStore` cuyo `onInit` carga datos lo instanciaría al arrancar la app, antes del login).

> 🔎 **Comprobado en el navegador:** no olvides la *cache* de **TanStack Query** (módulo 52). Sin vaciarla, al cerrar sesión como bibliotecario y entrar como socio, "Mis préstamos" muestra **al instante los préstamos del bibliotecario**, y con `staleTime` ni siquiera se refrescan. Por eso se llama a `queryClient.clear()` al cerrar sesión (en la solución, con un `provideEnvironmentInitializer` en `app.config.ts`).

O bien, recargar la página completa tras el *logout* (`location.assign('/login')`), que limpia toda la memoria de golpe y es perfectamente válido.

---

## ❌ Errores típicos

- Copiar datos de servidor a un *store* global y olvidar invalidarlos.
- Exponer signals escribibles del *store* (cualquier *component* cambia el *state* sin pasar por las *actions*).
- Mutar objetos del *state* en lugar de crear nuevos.
- *Stores* gigantes con todo; mejor uno por dominio (auth, hogar, notificaciones).
- No reiniciar el *state* al cerrar sesión.
- Introducir NgRx en una app de cinco pantallas "por si acaso".
- Store clásico: *actions* como órdenes (`cargarPrestamos`) en vez de eventos (`[Página] Abierta`); el `catchError` fuera del `switchMap` de un *effect* (el primer error lo mata para siempre); HTTP o `Date.now()` dentro de un *reducer*.

---

## 🏋️ Ejercicio

1. Implementa `HogarStore` con signals (hogares, activo, `soyAdmin`), persistiendo el hogar activo.
2. Haz que el listado de gastos dependa del hogar activo y compruébalo cambiando de hogar.
3. Implementa `PrestamosStore` con NgRx SignalStore: *state*, *entities*, `visibles` (con la búsqueda sobre lo cargado), `cargar` con `rxMethod` y `devolver`.
4. Escribe la versión con `BehaviorSubject` del `HogarStore` y úsala desde un *component* con `toSignal`.
5. Reinicia todos los *stores* y *caches* al cerrar sesión y compruébalo entrando con otro usuario.
<details>
<summary>Solución</summary>

La biblioteca no tiene hogares en su API (llegan con el proyecto final), así que `HogarStore` usa una API en memoria, como los gastos del módulo 46. Lo que se practica (el *store*, la persistencia, los datos que dependen del *global state* y el reinicio) es igual con la API de verdad.

**1. `HogarStore` con signals.** El `Hogar` del módulo 47 gana el rol del usuario en ese hogar, con el que el *store* calcula los permisos:

```ts
// core/hogar/interfaces/hogar.models.ts
export interface Hogar {
  id: number;
  nombre: string;
  mi_rol: 'admin' | 'miembro';
}
```

```ts
// core/hogar/hogares-api-falsa.ts
import { Service } from '@angular/core';
import { defer, delay, Observable, of } from 'rxjs';
import { Hogar } from './interfaces/hogar.models';

/** Hasta el proyecto final (módulo 72), los hogares viven en memoria. */
@Service()
export class HogaresApiFalsa {
  private datos: Hogar[] = [
    { id: 1, nombre: 'Casa', mi_rol: 'admin' },
    { id: 2, nombre: 'Piso de la playa', mi_rol: 'miembro' },
  ];

  listar(): Observable<Hogar[]> {
    return defer(() => of(this.datos.map((h) => ({ ...h }))).pipe(delay(30)));
  }

  crear(datos: { nombre: string }): Observable<Hogar> {
    return defer(() => {
      const h: Hogar = {
        id: Math.max(...this.datos.map((x) => x.id)) + 1,
        nombre: datos.nombre,
        mi_rol: 'admin',
      };
      this.datos = [...this.datos, h];
      return of(h).pipe(delay(30));
    });
  }
}
```

```ts
// core/hogar/hogar-store.ts
import { computed, effect, inject, Service, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { firstValueFrom } from 'rxjs';
import { Almacenamiento } from '../almacenamiento';
import { AuthStore } from '../auth/auth-store';
import { HogaresApiFalsa } from './hogares-api-falsa';
import { Hogar } from './interfaces/hogar.models';

interface EstadoHogar {
  hogares: Hogar[];
  activoId: number | null;
  cargando: boolean;
}

const CLAVE = 'hogarActivo';

@Service()
export class HogarStore {
  private readonly api = inject(HogaresApiFalsa);
  private readonly almacen = inject(Almacenamiento); // módulo 45

  // 1. Estado privado y escribible
  private readonly estado = signal<EstadoHogar>({
    hogares: [],
    activoId: Number(this.almacen.leer(CLAVE)) || null,
    cargando: false,
  });

  // 2. Selectores públicos (solo lectura)
  readonly hogares = computed(() => this.estado().hogares);
  readonly cargando = computed(() => this.estado().cargando);
  readonly activo = computed(() => {
    const { hogares, activoId } = this.estado();
    return hogares.find((h) => h.id === activoId) ?? hogares[0] ?? null;
  });
  readonly soyAdmin = computed(() => this.activo()?.mi_rol === 'admin');

  constructor() {
    // 3. Efectos de sincronización con el exterior
    effect(() => {
      const id = this.activo()?.id;
      if (id) this.almacen.guardar(CLAVE, String(id));
    });
    // al cerrar sesión, a cero (desacoplado: AuthStore no conoce a este store)
    inject(AuthStore)
      .sesionCerrada$.pipe(takeUntilDestroyed())
      .subscribe(() => this.reiniciar());
  }

  // 4. Acciones: la única forma de cambiar el estado
  async cargar(): Promise<void> {
    this.estado.update((s) => ({ ...s, cargando: true }));
    try {
      const hogares = await firstValueFrom(this.api.listar());
      this.estado.update((s) => ({ ...s, hogares, cargando: false }));
    } catch (e) {
      this.estado.update((s) => ({ ...s, cargando: false }));
      throw e;
    }
  }

  seleccionar(id: number): void {
    this.estado.update((s) => ({ ...s, activoId: id }));
  }

  async crear(nombre: string): Promise<void> {
    const hogar = await firstValueFrom(this.api.crear({ nombre }));
    this.estado.update((s) => ({ ...s, hogares: [...s.hogares, hogar], activoId: hogar.id }));
  }

  reiniciar(): void {
    this.estado.set({ hogares: [], activoId: null, cargando: false });
    this.almacen.guardar(CLAVE, ''); // el siguiente usuario no hereda el hogar activo
  }
}
```

`AuthStore` gana un evento de sesión cerrada, y cada *store* se reinicia solo al recibirlo:

```ts
// core/auth/auth-store.ts (lo que cambia)
private readonly _sesionCerrada = new Subject<void>();
readonly sesionCerrada$ = this._sesionCerrada.asObservable();

private limpiar(): void {
  this.cache.limpiar();
  const habiaSesion = this._usuario() !== null;
  this._access.set(null);
  this._usuario.set(null);
  if (habiaSesion) this._sesionCerrada.next();
}
```

**2. Los gastos dependen del hogar activo.** `GastosApiFalsa.listar(hogar)` filtra por hogar, y el listado combina el hogar activo (con `toObservable`) con los guardados:

```ts
// listado-gastos.ts
protected readonly gastos$ = combineLatest([
  toObservable(this.hogar.activo),
  merge(of(null), this.eventos.guardado$),
]).pipe(switchMap(([hogar]) => this.api.listar(hogar?.id)));
```

```ts
// features/gastos/pages/gastos-page/gastos-page.ts
import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { RouterLink, RouterOutlet } from '@angular/router';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogarStoreClasico } from '../../../../core/hogar/hogar-store-clasico';
import { SelectorHogar } from '../../../../shared/components/selector-hogar/selector-hogar';

/** Los gastos del hogar activo: elige el hogar; la lista es su ruta hija (ListadoGastos). */
@Component({
  selector: 'app-gastos-page',
  imports: [SelectorHogar, RouterOutlet, RouterLink],
  templateUrl: './gastos-page.html',
})
export default class GastosPage {
  protected readonly hogar = inject(HogarStore);
  private readonly clasico = inject(HogarStoreClasico);
  protected readonly activoClasico = toSignal(this.clasico.activo$, { initialValue: null });

  constructor() {
    void this.hogar.cargar();
    void this.clasico.cargar();
  }
}
```

```html
<!-- features/gastos/pages/gastos-page/gastos-page.html -->
<h1>Gastos</h1>
@if (hogar.cargando()) {
  <p aria-busy="true">Cargando hogares…</p>
}
<app-selector-hogar
  [hogares]="hogar.hogares()"
  [inicialId]="hogar.activo()?.id"
  (cambio)="hogar.seleccionar($event.id)"
/>
<p class="hogar-activo">
  {{ hogar.activo()?.nombre }}
  @if (hogar.soyAdmin()) {
    <span class="rol">(administras este hogar)</span>
  }
</p>
<!-- ejercicio 4: el store clásico leído con toSignal -->
<p class="clasico">Store clásico: {{ activoClasico()?.nombre ?? '—' }}</p>
<router-outlet />
<a routerLink="/gastos/nuevo">Nuevo gasto</a>
```

`SelectorHogar` (módulo 41) recibe un `inicialId` para arrancar con el hogar activo del *store* y no con el primero de la lista.

El listado es la *route* hija de `/gastos`: `GastosPage` tiene un `<router-outlet />` donde va `ListadoGastos`. Las dos son *pages* y una *page* no importa otra; así cada una sigue siendo la pantalla de su *route* y comparten la URL:

```ts
// app.routes.ts (la parte de gastos)
{
  path: 'gastos', // módulo 54: gastos del hogar activo
  title: 'Gastos',
  loadComponent: () => import('./features/gastos/pages/gastos-page/gastos-page'),
  children: [
    {
      path: '',
      loadComponent: () =>
        import('./features/gastos/pages/listado-gastos/listado-gastos').then(
          (m) => m.ListadoGastos,
        ),
    },
  ],
},
```

**3. `PrestamosStore` con NgRx SignalStore** (`npm i @ngrx/signals@22 @ngrx/operators@22`). Lo usa solo la administración (el panel del personal), así que va en `features/admin/services/`; la API es la de `core/prestamos/` (módulo 52). Los tipos que necesita el panel, en `features/admin/interfaces/`:

```ts
// features/admin/interfaces/admin.models.ts
import type { Prestamo } from '../../../core/api/tipos';

export type { Prestamo };

/** Los filtros del panel de préstamos del personal. */
export type FiltroPrestamos = 'activos' | 'vencidos' | 'todos';
```

```ts
// features/admin/services/prestamos-store.ts
import { computed, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { tapResponse } from '@ngrx/operators';
import {
  patchState,
  signalStore,
  withComputed,
  withHooks,
  withMethods,
  withState,
} from '@ngrx/signals';
import {
  removeAllEntities,
  setAllEntities,
  updateEntity,
  withEntities,
} from '@ngrx/signals/entities';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { firstValueFrom, pipe, switchMap, tap } from 'rxjs';
import { Prestamo } from '../../../core/api/tipos';
import { AuthStore } from '../../../core/auth/auth-store';
import { PrestamosApi } from '../../../core/prestamos/prestamos-api';
import { FiltroPrestamos } from '../interfaces/admin.models';

interface EstadoPrestamos {
  filtro: FiltroPrestamos;
  busqueda: string; // sobre los títulos ya cargados (la API de préstamos no tiene ?search=)
  cargando: boolean;
  error: string | null;
}
const INICIAL: EstadoPrestamos = { filtro: 'activos', busqueda: '', cargando: false, error: null };
/** Filtro de la pantalla → consulta a la API. */
const CONSULTA = {
  activos: { estado: 'activo' },
  vencidos: { vencidos: true },
  todos: {},
} as const;
const vencido = (p: Prestamo, ahora = Date.now()) =>
  p.estado === 'activo' && Date.parse(p.fecha_limite) < ahora;

export const PrestamosStore = signalStore(
  { providedIn: 'root' },
  withState<EstadoPrestamos>(INICIAL),
  withEntities<Prestamo>(), // ids + entityMap + entities()
  withComputed(({ entities, busqueda }) => ({
    visibles: computed(() => {
      const t = busqueda().trim().toLowerCase();
      return t ? entities().filter((p) => p.libro.titulo.toLowerCase().includes(t)) : entities();
    }),
    totalVencidos: computed(() => entities().filter((p) => vencido(p)).length),
  })),
  withMethods((store, api = inject(PrestamosApi)) => ({
    cambiarFiltro(filtro: FiltroPrestamos) {
      patchState(store, { filtro }); // cargar() escucha la signal filtro: recarga sola
    },
    buscar(busqueda: string) {
      patchState(store, { busqueda });
    },
    // rxMethod: acepta un valor, una signal o un Observable, con operadores de RxJS.
    // switchMap: si cambias de filtro antes de que responda, la petición anterior se cancela
    cargar: rxMethod<FiltroPrestamos>(
      pipe(
        tap(() => patchState(store, { cargando: true })),
        switchMap((filtro) =>
          api.listar(CONSULTA[filtro]).pipe(
            tapResponse({
              next: (r) =>
                patchState(store, setAllEntities(r.results), { cargando: false, error: null }),
              error: () =>
                patchState(store, {
                  cargando: false,
                  error: 'No se pudieron cargar los préstamos',
                }),
            }),
          ),
        ),
      ),
    ),
    async devolver(id: number) {
      const p = await firstValueFrom(api.devolver(id));
      patchState(store, updateEntity({ id, changes: { estado: p.estado } }));
    },
    reiniciar() {
      patchState(store, removeAllEntities(), INICIAL);
    },
  })),
  withHooks({
    onInit(store) {
      store.cargar(store.filtro); // con una signal: se vuelve a cargar cada vez que cambia el filtro
      inject(AuthStore)
        .sesionCerrada$.pipe(takeUntilDestroyed())
        .subscribe(() => store.reiniciar());
    },
  }),
);
```

```ts
// features/admin/components/panel-prestamos/panel-prestamos.ts
import { DatePipe } from '@angular/common';
import { Component, input, output } from '@angular/core';
import { FiltroPrestamos, Prestamo } from '../../interfaces/admin.models';

/**
 * Panel de préstamos para el personal. Presentational: pinta lo que le da la página (que lo saca
 * del PrestamosStore) y avisa de lo que hace el usuario.
 */
@Component({
  selector: 'app-panel-prestamos',
  imports: [DatePipe],
  templateUrl: './panel-prestamos.html',
})
export class PanelPrestamos {
  readonly prestamos = input.required<readonly Prestamo[]>();
  readonly filtro = input.required<FiltroPrestamos>();
  readonly busqueda = input('');
  readonly cargando = input(false);
  readonly error = input<string | null>(null);
  readonly totalVencidos = input(0);

  readonly cambiarFiltro = output<FiltroPrestamos>();
  readonly buscar = output<string>();
  readonly devolver = output<number>();

  protected readonly filtros: readonly FiltroPrestamos[] = ['activos', 'vencidos', 'todos'];
}
```

```html
<!-- features/admin/components/panel-prestamos/panel-prestamos.html -->
<h2>
  Préstamos <small>({{ totalVencidos() }} vencidos en esta lista)</small>
</h2>
<div role="group" aria-label="Filtro">
  @for (f of filtros; track f) {
    <button type="button" [attr.aria-pressed]="filtro() === f" (click)="cambiarFiltro.emit(f)">
      {{ f }}
    </button>
  }
</div>
<input
  #campoBusqueda
  type="search"
  class="buscar-prestamo"
  placeholder="Filtrar por título…"
  [value]="busqueda()"
  (input)="buscar.emit(campoBusqueda.value)"
/>
@if (cargando()) {
  <p aria-busy="true">Cargando…</p>
}
@if (error()) {
  <p role="alert">{{ error() }}</p>
}
<ul>
  @for (p of prestamos(); track p.id) {
    <li>
      {{ p.libro.titulo }} · {{ p.estado }} · {{ p.fecha_limite | date }}
      @if (p.estado !== 'devuelto') {
        <button type="button" (click)="devolver.emit(p.id)">Devolver</button>
      }
    </li>
  }
</ul>
```

El panel es *presentational*: recibe lo que pinta y avisa de lo que hace el usuario. La página de administración inyecta el *store* y conecta las dos cosas:

```ts
// features/admin/pages/admin-page/admin-page.ts
import { Component, inject, signal } from '@angular/core';
import { Descargas } from '../../../../core/http/descargas';
import { GenerosStore } from '../../../../core/generos/generos';
import { Dashboard } from '../../../../shared/components/dashboard/dashboard';
import { PanelPrestamos } from '../../components/panel-prestamos/panel-prestamos';
import { PrestamosStore } from '../../services/prestamos-store';
import { ConfigWidget } from '../../../../shared/interfaces/config-widget';
import { APP_CONFIG } from '../../../../core/config';

@Component({
  selector: 'app-admin-page',
  imports: [Dashboard, PanelPrestamos],
  templateUrl: './admin-page.html',
})
export default class AdminPage {
  private readonly descargas = inject(Descargas);
  private readonly apiUrl = inject(APP_CONFIG).apiUrl;
  /** El mismo store que el filtro del catálogo: una sola petición para las dos pantallas. */
  protected readonly generos = inject(GenerosStore);
  /** Préstamos de toda la biblioteca para el panel del personal (NgRx SignalStore). */
  protected readonly prestamos = inject(PrestamosStore);
  protected readonly descargando = signal(false);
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
```

El `PrestamosApi` del módulo 52 gana `vencidos: true` → `GET /prestamos/vencidos/`, en su consulta:

```ts
// core/prestamos/interfaces/prestamos.models.ts
import type { EstadoPrestamo } from '../../api/tipos';

export interface ConsultaPrestamos {
  estado?: EstadoPrestamo | ''; // 'activo' | 'devuelto': "vencido" NO es un estado (módulo 14)
  vencidos?: boolean; // activos con la fecha límite pasada: GET /prestamos/vencidos/
  cursor?: string | null;
}
```

Fíjate en `cambiarFiltro`: solo cambia la *signal*, y `cargar(store.filtro)` (con la *signal*, en `onInit`) recarga. Si `cargar` también escribiera el filtro, cada cambio haría **dos** *requests*.

**4.** `HogarStoreClasico`, leído con `toSignal` en `GastosPage` y en el test:

```ts
// core/hogar/hogar-store-clasico.ts
import { inject, Injectable } from '@angular/core';
import { BehaviorSubject, distinctUntilChanged, firstValueFrom, map } from 'rxjs';
import { HogaresApiFalsa } from './hogares-api-falsa';
import { Hogar } from './interfaces/hogar.models';

interface EstadoHogar {
  hogares: Hogar[];
  activoId: number | null;
}
const INICIAL: EstadoHogar = { hogares: [], activoId: null };

/** Ejercicio 4: el mismo store con el patrón clásico (lo verás en proyectos anteriores a las signals). */
@Injectable({ providedIn: 'root' })
export class HogarStoreClasico {
  private readonly api = inject(HogaresApiFalsa);
  private readonly _estado = new BehaviorSubject<EstadoHogar>(INICIAL);
  readonly estado$ = this._estado.asObservable();

  readonly hogares$ = this.estado$.pipe(
    map((s) => s.hogares),
    distinctUntilChanged(),
  );
  readonly activo$ = this.estado$.pipe(
    map((s) => s.hogares.find((h) => h.id === s.activoId) ?? s.hogares[0] ?? null),
    distinctUntilChanged(),
  );

  async cargar(): Promise<void> {
    const hogares = await firstValueFrom(this.api.listar());
    this._estado.next({ ...this._estado.getValue(), hogares });
  }

  seleccionar(id: number): void {
    this._estado.next({ ...this._estado.getValue(), activoId: id });
  }
}
```

**5. Reinicio al cerrar sesión.** `CacheHttp` (lo limpia `AuthStore`), `HogarStore` y `PrestamosStore` (hacen `subscribe` a `sesionCerrada$`), y la *cache* de TanStack:

```ts
// app.config.ts
provideEnvironmentInitializer(() => {
  const queryClient = inject(QueryClient);
  inject(AuthStore).sesionCerrada$.subscribe(() => queryClient.clear());
}),
```

(En el módulo 57 TanStack sale del proyecto y, con él, este `provideEnvironmentInitializer`. Si lo usas en tu app, el vaciado de su *cache* al cerrar sesión es imprescindible.)

**Tests:**

```ts
// core/hogar/hogar-store.spec.ts
import { Component, inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { toSignal } from '@angular/core/rxjs-interop';
import { provideRouter, Router } from '@angular/router';
import { iniciarSesionDePrueba } from '../../testing/sesion';
import { Almacenamiento, AlmacenamientoMemoria } from '../almacenamiento';
import { AuthStore } from '../auth/auth-store';
import { HogarStore } from './hogar-store';
import { HogarStoreClasico } from './hogar-store-clasico';

describe('HogarStore (signals)', () => {
  beforeEach(() =>
    TestBed.configureTestingModule({
      providers: [{ provide: Almacenamiento, useClass: AlmacenamientoMemoria }, provideRouter([])],
    }),
  );

  it('carga, selectores, selección persistida y alta', async () => {
    const store = TestBed.inject(HogarStore);
    const almacen = TestBed.inject(Almacenamiento);
    const carga = store.cargar();
    expect(store.cargando()).toBe(true);
    await carga;
    expect(store.hogares().map((h) => h.nombre)).toEqual(['Casa', 'Piso de la playa']);
    expect(store.activo()?.nombre).toBe('Casa'); // sin elección: el primero
    expect(store.soyAdmin()).toBe(true);

    store.seleccionar(2);
    TestBed.tick(); // el effect que persiste
    expect(store.soyAdmin()).toBe(false);
    expect(almacen.leer('hogarActivo')).toBe('2');

    await store.crear('Casa del pueblo');
    expect(store.activo()?.nombre).toBe('Casa del pueblo');
  });

  it('arranca con el hogar guardado', async () => {
    TestBed.inject(Almacenamiento).guardar('hogarActivo', '2');
    const store = TestBed.inject(HogarStore);
    await store.cargar();
    expect(store.activo()?.id).toBe(2);
  });

  it('se reinicia al cerrar sesión (sin que AuthStore lo conozca)', async () => {
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const store = TestBed.inject(HogarStore);
    await store.cargar();
    store.seleccionar(2);
    TestBed.tick();
    iniciarSesionDePrueba();
    TestBed.inject(AuthStore).logout();
    expect(store.hogares()).toEqual([]);
    expect(store.activo()).toBeNull();
    expect(TestBed.inject(Almacenamiento).leer('hogarActivo')).toBe('');
  });
});

describe('HogarStoreClasico (BehaviorSubject) desde un componente con toSignal', () => {
  @Component({ template: `{{ activo()?.nombre ?? '—' }}` })
  class Cabecera {
    private readonly store = inject(HogarStoreClasico);
    protected readonly activo = toSignal(this.store.activo$, { initialValue: null });
  }

  it('el componente moderno lee el store antiguo sin reescribirlo', async () => {
    const fixture = TestBed.createComponent(Cabecera);
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toBe('—');
    const store = TestBed.inject(HogarStoreClasico);
    await store.cargar();
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toBe('Casa');
    store.seleccionar(2);
    await fixture.whenStable();
    expect(fixture.nativeElement.textContent).toBe('Piso de la playa');
  });
});
```

```ts
// features/admin/services/prestamos-store.spec.ts
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { AuthStore } from '../../../core/auth/auth-store';
import { responder } from '../../../testing/responder';
import { iniciarSesionDePrueba } from '../../../testing/sesion';
import { PrestamosStore } from './prestamos-store';

const p = (
  id: number,
  titulo: string,
  estado: 'activo' | 'devuelto',
  limite = '2099-01-01T00:00:00Z',
) => ({
  id,
  libro: { id, titulo, isbn: '9780441172719' },
  ejemplar: `E-${id}`,
  estado,
  fecha_inicio: '2026-10-01T00:00:00Z',
  fecha_limite: limite,
  multa: null,
});

describe('PrestamosStore (NgRx SignalStore)', () => {
  let http: HttpTestingController;
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClientTesting(), provideRouter([])] });
    http = TestBed.inject(HttpTestingController);
  });

  it('carga los activos al crearse y calcula los vencidos', async () => {
    const store = TestBed.inject(PrestamosStore);
    TestBed.tick();
    const req = await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [p(1, 'Dune', 'activo'), p(2, 'Fundación', 'activo', '2020-01-01T00:00:00Z')],
    });
    expect(req.params.toString()).toBe('estado=activo');
    expect(store.entities()).toHaveLength(2);
    expect(store.totalVencidos()).toBe(1);
    expect(store.cargando()).toBe(false);
  });

  it('cambiar el filtro recarga (y cancela la petición anterior)', async () => {
    const store = TestBed.inject(PrestamosStore);
    TestBed.tick();
    store.cambiarFiltro('vencidos');
    TestBed.tick();
    const [primera] = http.match('/api/v1/prestamos/?estado=activo');
    expect(primera.cancelled).toBe(true); // switchMap
    await responder(http, '/api/v1/prestamos/vencidos/', {
      next: null,
      previous: null,
      results: [p(2, 'Fundación', 'activo', '2020-01-01T00:00:00Z')],
    });
    expect(store.visibles().map((x) => x.libro.titulo)).toEqual(['Fundación']);
  });

  it('buscar filtra lo cargado; devolver actualiza la entidad', async () => {
    const store = TestBed.inject(PrestamosStore);
    TestBed.tick();
    await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [p(1, 'Dune', 'activo'), p(2, 'Fundación', 'activo')],
    });
    store.buscar('fund');
    expect(store.visibles().map((x) => x.id)).toEqual([2]);

    const devolucion = store.devolver(2);
    await responder(http, '/api/v1/prestamos/2/devolver/', p(2, 'Fundación', 'devuelto'));
    await devolucion;
    expect(store.entityMap()[2].estado).toBe('devuelto');
    expect(store.entityMap()[1].estado).toBe('activo');
  });

  it('error de la API → mensaje y sin "cargando"', async () => {
    const store = TestBed.inject(PrestamosStore);
    TestBed.tick();
    await responder(http, '/api/v1/prestamos/', null, { status: 500, statusText: 'Error' });
    expect(store.error()).toBe('No se pudieron cargar los préstamos');
    expect(store.cargando()).toBe(false);
  });

  it('logout → todo a cero', async () => {
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const store = TestBed.inject(PrestamosStore);
    TestBed.tick();
    await responder(http, '/api/v1/prestamos/', {
      next: null,
      previous: null,
      results: [p(1, 'Dune', 'activo')],
    });
    store.buscar('dune');
    iniciarSesionDePrueba();
    TestBed.inject(AuthStore).logout();
    expect(store.entities()).toEqual([]);
    expect(store.busqueda()).toBe('');
  });
});
```

En `listado-gastos.spec.ts` se añade el de "cambiar de hogar → los gastos del otro hogar".

```bash
ng test --watch=false     # 38 archivos, 147 tests
```

**Cambio de usuario en el mismo navegador**, contra Django:

```python
# scripts/comprobar-cambio-usuario.py
"""Módulo 54: cambiar de usuario en el mismo navegador no debe dejar ver datos del anterior."""
from playwright.sync_api import sync_playwright

def entrar(pg, email, clave):
    pg.goto("http://localhost:4200/login"); pg.wait_for_selector("input[type=email]")
    pg.fill("input[type=email]", email); pg.fill("input[type=password]", clave)
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")

with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page()
    entrar(pg, "biblio@example.com", "clave-segura-123")
    pg.click("a:has-text('Gastos')"); pg.wait_for_selector("app-listado-gastos li")
    pg.select_option("app-selector-hogar select", "2"); pg.wait_for_timeout(300)
    print("1. Biblio, hogar →", pg.inner_text(".hogar-activo"), "| gastos:", pg.locator("app-listado-gastos li").all_inner_texts(),
          "| localStorage:", pg.evaluate("localStorage.getItem('hogarActivo')"))
    pg.click("a:has-text('Administración')"); pg.wait_for_selector("app-panel-prestamos li")
    print("2. Panel préstamos (NgRx) →", pg.locator("app-panel-prestamos li").count(), "filas |", pg.inner_text("app-panel-prestamos h2"))
    pg.click("a:has-text('Mis préstamos')"); pg.wait_for_selector("app-listado-prestamos li")
    biblio = pg.locator("app-listado-prestamos li").all_inner_texts()[:3]
    print("3. Mis préstamos (TanStack) de biblio →", len(pg.locator("app-listado-prestamos li").all_inner_texts()), "filas")

    pg.click("button:has-text('Salir')"); pg.wait_for_selector("input[type=email]")
    print("4. Tras salir, localStorage:", repr(pg.evaluate("localStorage.getItem('hogarActivo')")))
    pg.fill("input[type=email]", "socio1@example.com"); pg.fill("input[type=password]", "demo1234")
    pg.click("button[type=submit]"); pg.wait_for_selector("app-libro-card")
    print("5. Socio: ¿enlace de administración?", pg.locator("a:has-text('Administración')").count())
    pg.click("a:has-text('Mis préstamos')"); pg.wait_for_timeout(150)
    al_entrar = pg.locator("app-listado-prestamos li").all_inner_texts()[:3]
    print("6. Mis préstamos del socio, al instante →", "¡LOS DE BIBLIO!" if al_entrar[:3] == biblio and biblio else al_entrar)
    pg.wait_for_timeout(1500)
    print("   un momento después →", pg.locator("app-listado-prestamos li").all_inner_texts()[:2])
    pg.click("a:has-text('Gastos')"); pg.wait_for_selector(".hogar-activo")
    pg.wait_for_timeout(300)
    print("7. Socio, hogar →", pg.inner_text(".hogar-activo"))
    b.close()
```

> 🔎 **Salida real.** Si quitas el `queryClient.clear()` del cierre de sesión (pruébalo), la línea 6 pasa a ser:
>
> ```
> 6. Mis préstamos del socio, al instante → ¡LOS DE BIBLIO!
> ```
>
> **Con él:**
>
> ```
> 1. Biblio, hogar → Piso de la playa | gastos: ['Chiringuito'] | localStorage: 2
> 2. Panel préstamos (NgRx) → 20 filas | Préstamos (0 vencidos en esta lista)
> 3. Mis préstamos (TanStack) de biblio → 20 filas
> 4. Tras salir, localStorage: ''
> 5. Socio: ¿enlace de administración? 0
> 6. Mis préstamos del socio, al instante → []
>    un momento después → ['Materia suelo vino · devuelto · 10/11/2026', 'Animales entrada · activo · 10/11/2026']
> 7. Socio, hogar → Casa (administras este hogar)
> ```
>
> Es exactamente el fallo que describe el §7: el *state* vive mientras viva la pestaña, y la pestaña no se entera de que ha cambiado la persona.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué tipos de *state* hay en una aplicación y dónde debería vivir cada uno?
2. ¿Cómo diseñarías un *store* con signals? ¿Qué expones y qué no?
3. ¿Qué aporta NgRx SignalStore frente a un *service* con signals?
4. ¿Para qué sirve `rxMethod`?
5. ¿Qué tienes que hacer con el *state* al cerrar sesión y por qué?
6. En NgRx Store clásico, ¿qué es una *action*, un *reducer*, un *effect* y un *selector*? ¿Por qué el *reducer* debe ser puro?
7. ¿Qué *flattening operator* usarías en un *effect* que carga una lista con filtros? ¿Y en uno que guarda al pulsar un botón? ¿Por qué el `catchError` va dentro?
