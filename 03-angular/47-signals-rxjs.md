# 47 · Signals y RxJS juntos: `toSignal`, `toObservable` y `resource`

> **Objetivo:** usar cada modelo para lo que sirve y pasar de uno a otro sin fricción: `toSignal`/`toObservable`, y la API de ***resources*** (`resource`, `rxResource`, estables en Angular 22) para cargar datos asíncronos de forma reactiva, con *loading* y *error states*, recarga (*reload*), valores locales y encadenamiento (*chaining*). Incluye `debounced` (experimental en v22).
>
> **Documentación oficial:** [RxJS interop](https://angular.dev/ecosystem/rxjs-interop) · [Async reactivity with resources](https://angular.dev/guide/signals/resource) · [Debouncing signals](https://angular.dev/guide/signals/debounced)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y necesitas los módulos 41 (signals) y 46 (RxJS): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

La pantalla de detalle de un ticket en Gastos. Recibe el `id` del ticket (un signal, porque viene de la URL) y tiene que cargarlo del servidor. Con lo que sabes de los módulos 41 y 46, el primer intento suele ser este:

```ts
// ❌ el "antes": funciona, pero tiene tres problemas
effect(() => {
  this.cargando.set(true);
  this.api.ticket(this.id()).subscribe({
    next: (t) => { this.ticket.set(t); this.cargando.set(false); },
    error: (e) => { this.error.set(e); this.cargando.set(false); },
  });
});
```

1. **Tres signals que mantener a mano** (`ticket`, `cargando`, `error`) para algo que es siempre igual: cargar, esperar, terminar bien o mal.
2. ***Race condition*.** Si el `id` cambia dos veces seguidas, las dos *requests* corren a la vez y la lenta puede pisar a la buena. Nadie cancela la anterior.
3. **Dos mundos que no encajan.** Los *templates* leen signals; el router, el WebSocket o un `BreakpointObserver` (del CDK: avisa cuando la pantalla cruza un ancho) dan Observables. Y si quieres un `debounceTime` sobre un signal, no hay operator que lo acepte.

Este módulo da las piezas que faltan: **`resource`** (y sus primos `rxResource` y `httpResource`) convierte "cargar datos según unos signals" en un signal con `status()`, `value()` y `error()`, y cancela lo viejo (problemas 1 y 2). **`toSignal`** y **`toObservable`** son los puentes entre los dos mundos (3).

### La idea en una imagen

![Signals y RxJS: toSignal, toObservable y resource](img/47-puentes.svg)

- **`toSignal(obs$)`**: hace `subscribe()` al Observable y te da un signal con el último valor. Hace `unsubscribe()` solo al destruirse el component. Para **pintar** un *stream*.
- **`toObservable(signal)`**: un Observable que emite cada vez que cambia el signal. Para **aplicarle operators** (`debounceTime`, `switchMap`).
- **`resource({ params, loader })`**: `params()` lee signals; cuando cambian, llama al `loader` (devuelve una `Promise`; en `rxResource` se llama `stream` y devuelve un Observable) y publica el resultado en signals. Si los `params` cambian a mitad, **cancela** la carga anterior con su `abortSignal`: lo que hacía `switchMap`.
- **`httpResource`** es lo mismo con `HttpClient` ya puesto: solo le das la URL (módulo 51).

La analogía: dos países con idiomas distintos. Los signals hablan "el valor de ahora"; RxJS habla "lo que va pasando". `toSignal` y `toObservable` son los intérpretes. Y `resource` es una ventanilla: le dices qué quieres (los `params`) y te enseña en un panel si lo están buscando, si ya está o si ha fallado.

Esto es lo que se ve en ese panel a lo largo del tiempo:

![La vida de un resource: loading, resolved, cancelada y error](img/47-resource.svg)

| Para… | Usa | No uses |
|---|---|---|
| *State* que pinta el template | `signal`, `computed` | Un `BehaviorSubject` (en código nuevo) |
| Cargar datos según un id o unos filtros | `httpResource` / `resource` / `rxResource` | `effect` + `subscribe` |
| Pintar un *stream* (router, WebSocket, `BreakpointObserver`) | `toSignal(obs$)` | `subscribe()` a mano y copiar a un signal |
| *Debounce*, *retries*, combinar *events* sobre un signal | `toObservable(sig)` + operators | Un `effect` con `setTimeout` |
| Enviar (POST/PUT/DELETE) | Llamar al *service* al hacer clic | Un `resource`: es solo para **leer** |

### Pruébalo: un `resource` de principio a fin

Un `resource` que "carga" libros con un retraso de 50 ms. El 2 no existe. Cambiamos el `id` como lo haría un usuario impaciente.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/resource.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/resource.spec.ts con el código de abajo
ng test --watch=false --include=src/app/resource.spec.ts --reporters=verbose
```

```ts
// src/app/resource.spec.ts
import { ApplicationRef, resource, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

const LIBROS: Record<number, string> = { 1: 'Dune', 3: 'Ubik' }; // el 2 no existe: 404
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

it('un resource: estados, cancelación y error', async () => {
  const id = signal(1);
  const libro = TestBed.runInInjectionContext(() =>
    resource({
      params: () => ({ id: id() }),
      loader: async ({ params, abortSignal }) => {
        console.log(`   → pido el ${params.id}`);
        let terminada = false;
        abortSignal.addEventListener('abort', () => terminada || console.log(`   ✕ cancelada la del ${params.id}`));
        await esperar(50);
        terminada = true;
        if (!LIBROS[params.id]) throw new Error('404');
        return LIBROS[params.id];
      },
    }),
  );
  const estable = () => TestBed.inject(ApplicationRef).whenStable();
  const ver = (paso: string) =>
    console.log(paso.padEnd(22), libro.status().padEnd(9), libro.hasValue() ? libro.value() : '—');

  ver('1) al crear');
  await estable();
  ver('2) tras cargar');

  id.set(2);
  await esperar(10);    // la del 2 ya está en marcha…
  id.set(3);            // …y el usuario cambia otra vez
  await estable();
  ver('3) id 2 y luego 3');

  id.set(2);
  await estable();
  ver('4) id 2 (no existe)');

  id.set(1);
  ver('5) id 1, cargando');
  await estable();
  ver('6) tras cargar');
});
```

```text
1) al crear            loading   —
   → pido el 1
2) tras cargar         resolved  Dune
   → pido el 2
   ✕ cancelada la del 2
   → pido el 3
3) id 2 y luego 3      resolved  Ubik
   → pido el 2
4) id 2 (no existe)    error     —
5) id 1, cargando      loading   —
   → pido el 1
6) tras cargar         resolved  Dune
```

Lo que tienes que ver:

- **Ni un `cargando.set(true)` ni un `subscribe()`.** El `resource` publica solo su `status()`: `loading`, `resolved`, `error`. El template haría `@switch (libro.status())`.
- **`✕ cancelada la del 2`**: al llegar el 3 con el 2 a medias, el `resource` aborta la anterior (`abortSignal`) y solo cuenta la última. Es la *race condition* del problema 2, resuelta sin escribir nada.
- **Paso 4:** el error no rompe nada; `hasValue()` es `false` y el siguiente cambio de `id` (paso 5) vuelve a cargar con normalidad. Prueba a cambiar `libro.hasValue() ? libro.value() : '—'` por `libro.value()`: el paso 4 **lanza** `Resource is currently in an error state` y el test falla.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `toSignal(obs$, { initialValue })` | Pintar un Observable como signal, con `unsubscribe()` automático | `subscribe()` a mano: *memory leak* si no cancelas (módulo 48) |
| `initialValue` en `toSignal` | Tener valor antes de la primera emisión | El tipo incluye `undefined` y el template se llena de `?.` |
| `toObservable(sig)` | Usar operators de RxJS sobre un signal | Un `effect` con *timers* a mano |
| `resource` / `rxResource` | Cargar según unos signals, con `status()`, `error()` y cancelación | `effect` + `subscribe` + tres signals, y *race conditions* |
| `abortSignal` (en el `loader`) | Cancelar de verdad el `fetch` anterior | La *request* vieja sigue gastando red aunque se ignore su resultado |
| `hasValue()` | Leer el valor solo si existe | `value()` en `error` lanza una excepción en el template |
| `reload()` | Reintentar con los mismos `params` | Un botón "Reintentar" que no hace nada |
| `chain()` | Encadenar un recurso que depende de otro | Una *request* con datos a medias (`/hogares/undefined/…`) |

### Dónde lo verás en Gastos

- **`toSignal` en la cabecera** (`core/layout/shell/shell.ts`, módulo 80): `movil = toSignal(breakpoint.observe('(max-width: 768px)')…, { initialValue: false })` decide si el menú lateral se pliega, y otro `toSignal` sobre `router.events` da la URL actual a un `computed`.
- **`toObservable` en el tiempo real** (`core/tiempo-real/tiempo-real.ts`, módulo 81): `toObservable(this.auth.autenticado).pipe(switchMap(…))` abre el WebSocket al iniciar sesión y lo cierra al salir. Un signal convertido en *stream* para usar `switchMap`.
- **Cargar datos:** Gastos usa `injectQuery` de TanStack Query (`features/dashboard/pages/dashboard/dashboard.ts`, módulo 81) en vez de `resource`. Es la misma idea (`isPending()`, `isError()`, cancelación) más una *cache* compartida entre pantallas; el módulo 52 explica cuándo compensa.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "¿qué problema resuelve <code>resource</code> frente a <code>effect</code> + <code>subscribe</code>?"</summary>

Te da el estado de la carga como signals (`status()`, `value()`, `error()`, `isLoading()`) sin mantenerlos a mano, y **cancela la carga anterior** cuando cambian los `params`, así que no hay *race conditions*. Con `effect` + `subscribe` escribes todo eso tú y es fácil olvidar la cancelación.
</details>

<details>
<summary>2. Tienes <code>router.events</code> y quieres pintar la URL actual en el template. ¿<code>toSignal</code> o <code>toObservable</code>?</summary>

`toSignal`: partes de un Observable y quieres un signal para el template. Con `initialValue: router.url` para tener valor desde el principio. `toObservable` es el camino contrario.
</details>

<details>
<summary>3. El usuario pasa rápido por los tickets 7, 8 y 9. ¿Cuántas <i>responses</i> llegan a pintarse con un <code>resource</code>?</summary>

Una: la del 9. Las del 7 y el 8 se abortan al cambiar los `params` (si el `loader` respeta el `abortSignal`, ni siquiera llegan a terminar en el navegador).
</details>

<details>
<summary>4. ¿Por qué no se usa un <code>resource</code> para el botón "Guardar"?</summary>

Porque un `resource` **lee** y se vuelve a ejecutar solo cada vez que cambian sus `params`: un guardado se repetiría al cambiar cualquier signal que lea. Las mutaciones se lanzan cuando el usuario actúa (llamando al *service*) y, al terminar, haces `reload()` o `set()` del recurso afectado (§6).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué usar para qué (§1), `toSignal` (§2), `toObservable` (§3), los *resources* con su `ResourceRef`, `rxResource`, `chain` y las *optimistic updates* (§4), `debounced` (§5) y una guía rápida de decisión (§6).

---

## 1. Qué usar para qué

| Necesidad | Herramienta |
|---|---|
| *State* del component o de un *service* | `signal`, `computed`, `linkedSignal` |
| Pintar en el template | Signals (o el `async` *pipe*) |
| Cargar datos que dependen de otros signals (id, filtros, página) | **`httpResource`** (módulo 51) o **`resource`/`rxResource`** |
| Coordinar *events* en el tiempo (*debounce*, cancelar, *retry*, *race conditions*) | RxJS |
| Un *stream* de *events* externo (WebSocket, *router events*, `fromEvent`) | RxJS → `toSignal` para pintarlo |
| Reaccionar a un signal con *operators* de RxJS | `toObservable` |

## 2. `toSignal`: de Observable a signal

```ts
import { toSignal } from '@angular/core/rxjs-interop';

export class Cabecera {
  private readonly router = inject(Router);
  private readonly breakpoint = inject(BreakpointObserver);

  // Eventos del router → signal de la URL actual
  protected readonly url = toSignal(
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd), map((e) => e.urlAfterRedirects)),
    { initialValue: this.router.url },
  );

  // Pantalla pequeña (CDK, módulo 55)
  protected readonly esMovil = toSignal(
    this.breakpoint.observe('(max-width: 640px)').pipe(map((r) => r.matches)),
    { initialValue: false },
  );
}
```

- Hace **`subscribe()` al instante** (en la creación) y **`unsubscribe()` solo** al destruirse el contexto (component o *service*). Necesita un *injection context*.
- Sin `initialValue`, el tipo incluye `undefined` hasta el primer valor. Con un Observable que emite de forma síncrona (un `BehaviorSubject`), `{ requireSync: true }` evita el `undefined`.
- Si el Observable emite un **error**, leer el signal **lanza** ese error: maneja los errores en el `pipe` (`catchError`).

## 3. `toObservable`: de signal a Observable

Para aplicar *operators* de RxJS a un signal:

```ts
import { toObservable, toSignal } from '@angular/core/rxjs-interop';

export class BuscadorAutores {
  private readonly api = inject(CatalogoApi);
  readonly termino = signal('');

  protected readonly resultados = toSignal(
    toObservable(this.termino).pipe(
      map((t) => t.trim()),
      debounceTime(300),
      distinctUntilChanged(),
      switchMap((t) => (t.length < 2 ? of([]) : this.api.buscarAutores(t).pipe(catchError(() => of([]))))),
    ),
    { initialValue: [] as Autor[] },
  );
}
```

`toObservable` emite el valor del signal **de forma asíncrona** (en un `effect`): si lo cambias tres veces seguidas en el mismo código síncrono, el Observable solo ve el último valor. Es lo que se quiere para *state*.

## 4. *Resources*: datos asíncronos como signals

El patrón más habitual de una aplicación: "**cuando cambie el id (o los filtros), carga los datos**, y mientras tanto muestra un *spinner*; si falla, un error". Antes: `effect` o `switchMap` + 3 signals (`datos`, `cargando`, `error`) + gestionar la cancelación. Ahora, un ***resource***:

```ts
import { resource } from '@angular/core';

// en el service de la feature: el único sitio que habla HTTP (módulo 40)
export class CatalogoApi {
  libroResource(id: Signal<number>) {
    return resource({
      params: () => ({ id: id() }),                  // reactivo: si cambia, se recarga
      loader: async ({ params, abortSignal }) => {
        const r = await fetch(`/api/v1/libros/${params.id}/`, { signal: abortSignal });   // cancela la anterior
        if (!r.ok) throw new Error(`Error ${r.status}`);
        return (await r.json()) as Libro;
      },
    });
  }
}

// en la página: pide el resource y pinta
export class PaginaDetalleLibro {
  readonly id = input.required<number>();            // por ejemplo, desde el parámetro de ruta (módulo 50)
  protected readonly libro = inject(CatalogoApi).libroResource(this.id);
}
```

El `resource` se crea en el *service*, pero se llama desde un campo de la página: así nace en su *injection context* y muere con ella (y con ella se cancela la carga en curso). La página no sabe si detrás hay `fetch`, `HttpClient` o datos de prueba.

```html
@switch (libro.status()) {
  @case ('loading') { <app-spinner /> }
  @case ('error') { <app-error [error]="libro.error()" (reintentar)="libro.reload()" /> }
  @default {
    @if (libro.hasValue()) {
      <h1>{{ libro.value().titulo }}</h1>
    }
  }
}
```

Un `ResourceRef<T>` ofrece:

| Miembro | Qué es |
|---|---|
| `value()` | El dato (`undefined` mientras carga). ⚠️ **Lanza** si el *resource* está en `error`: comprueba antes con `hasValue()` o `status()` |
| `hasValue()` | `true` si hay un valor utilizable (además estrecha el tipo, *type narrowing*, en TypeScript y en el template) |
| `status()` | En qué punto está; los seis valores, en la tabla de abajo |
| `isLoading()` | `true` en `loading` y `reloading` |
| `error()` | El error, si lo hay |
| `reload()` | Vuelve a ejecutar el *loader* con los mismos parámetros (*status* `reloading`: conserva el valor anterior mientras tanto) |
| `set(v)` / `update(fn)` | Cambia el valor **localmente** (*status* `local`): *optimistic updates* |
| `snapshot()` | Todo el *state* en un objeto (útil para components de *loading state* reutilizables) |

Los seis *status*, y qué devuelve `value()` en cada uno (🔎 `loading` y `reloading`, comprobados con un test):

| `status()` | Cuándo | `value()` |
|---|---|---|
| `idle` | Los `params` devuelven `undefined` | `undefined` (o el `defaultValue`) |
| `loading` | Primera carga o cambio de `params` | **Se descarta el anterior**: `undefined` (o el `defaultValue`) |
| `reloading` | `reload()` | Conserva el anterior |
| `resolved` | Ha llegado el dato | El dato |
| `error` | Ha fallado | Lanza: usa `hasValue()` |
| `local` | Tras `set()` o `update()` | El que pusiste |

Si al cambiar de página la lista se vacía un momento, este es el motivo: un cambio de `params` es `loading`, no `reloading`.

Detalles importantes:

- Si `params` devuelve **`undefined`**, el *resource* queda en `idle` y no carga (por ejemplo, "aún no hay id").
- Cuando cambian los `params` mientras carga, se **aborta** la carga anterior (`abortSignal`) y solo cuenta la última: lo que hacía `switchMap`.
- `defaultValue` evita el `undefined` (`resource({ ..., defaultValue: [] })`).

> 🔎 **Comprobado en Angular 22:** `value()` en *status* `error` **lanza** la excepción ("throws an error if the resource is in an error state", según la propia declaración del tipo). En los *templates*, envuelve el acceso en `@if (recurso.hasValue())` o en el `@default` de un `@switch` sobre `status()`.

### `rxResource`: el *loader* es un Observable

Cuando ya tienes un *service* que devuelve Observables (`HttpClient`):

```ts
import { rxResource } from '@angular/core/rxjs-interop';

protected readonly prestamos = rxResource({
  params: () => ({ estado: this.estado(), pagina: this.pagina() }),
  stream: ({ params }) => this.api.listarPrestamos(params),     // Observable; se cancela al cambiar params
  defaultValue: { count: 0, results: [] } as Paginado<Prestamo>,
});
```

Para *requests* HTTP directas, **`httpResource`** es aún más corto.

### `httpResource` en cuatro líneas (el detalle, en el módulo 51)

```ts
import { httpResource } from '@angular/common/http';

protected readonly libro = httpResource<Libro>(() => `/api/v1/libros/${this.id()}/`);
```

- La función lee *signals* y devuelve la URL, un objeto `{ url, params }` o `undefined` (= `idle`: no sale ninguna *request*). Cuando cambia un *signal* que lee, pide otra vez.
- Devuelve lo mismo que `resource`: `value()`, `status()`, `error()`, `isLoading()`, `reload()`…
- Usa `HttpClient` por debajo: pasa por los *interceptors* y se prueba con `HttpTestingController`.

> 📝 En los ejemplos cortos de este módulo el `httpResource` está en el component para verlo de un vistazo. **En el proyecto lo crea el *service* de la *feature***: un método que recibe *signals* y devuelve el *resource* (`api.hogar(id)`), y el component lo llama al inicializar sus campos, que es un contexto de inyección. Así el HTTP sigue en `services/` (módulo 40, §9). Lo verás en los ejercicios 3 y 4.

### *Resources* encadenados con `chain` (Angular 22)

Un *resource* que depende del **valor** de otro (cargar el hogar activo y después sus categorías):

Sin `chain`, se mira a mano si el otro ya tiene valor:

```ts
protected readonly categorias = httpResource<Categoria[]>(() => {
  const h = this.hogar.hasValue() ? this.hogar.value() : undefined;
  return h ? `/api/v1/hogares/${h.id}/categorias/` : undefined;
});
```

Funciona, pero mientras el hogar carga, `categorias` queda en `idle` (no en `loading`), y si el hogar falla, también: la pantalla no sabe si esperar o enseñar un error. Con `chain`:

```ts
protected readonly hogar = httpResource<Hogar>(() => `/api/v1/hogares/${this.hogarId()}/`);

protected readonly categorias = httpResource<Categoria[]>(({ chain }) => {
  const hogar = chain(this.hogar);                 // si `hogar` no está resuelto, este recurso refleja su estado
  return hogar ? `/api/v1/hogares/${hogar.id}/categorias/` : undefined;
});
```

La función recibe un objeto con utilidades, y `chain` es una de ellas. `chain(otro)` devuelve el valor del otro *resource* cuando está `resolved` o `local`. Si está cargando o en error, **propaga ese *status*** a este *resource* y no hace ninguna *request*. 🔎 Su tipo incluye `undefined` si el otro no tiene `defaultValue`: de ahí el `hogar ? … : undefined`.

### *Optimistic updates* (actualizaciones optimistas)

Cambias el valor local ya (`update`, *status* `local`) y, si el servidor falla, `reload()` devuelve la verdad. `firstValueFrom(obs$)` convierte un Observable en una `Promise` con su primer valor: sirve para usar `await` con `HttpClient`.

```ts
readonly notificaciones = rxResource({ stream: () => this.api.listar(), defaultValue: [] as Notificacion[] });

async marcarLeida(n: Notificacion) {
  this.notificaciones.update((lista) => lista.map((x) => (x.id === n.id ? { ...x, leida: true } : x)));  // estado 'local'
  try {
    await firstValueFrom(this.api.marcarLeida(n.id));
  } catch {
    this.notificaciones.reload();                  // si falla, vuelve a la verdad del servidor
  }
}
```

## 5. `debounced` (experimental en Angular 22)

Para "esperar a que el usuario deje de escribir" sin RxJS:

```ts
import { debounced } from '@angular/core';

readonly termino = signal('');
private readonly terminoEstable = debounced(this.termino, 300);       // Resource<string>

protected readonly autores = httpResource<Autor[]>(() => {
  const t = this.terminoEstable.value();
  return t.length >= 2 ? { url: '/api/v1/autores/', params: { search: t } } : undefined;
});
```

`debounced` devuelve un ***resource*** cuyo valor sigue al signal de origen con retraso. Es experimental: la API puede cambiar. La versión con `toObservable` + `debounceTime` (sección 3) es estable y equivalente.

## 6. Guía rápida de decisión

```
¿Es estado que pinto? ─────────────────────────── signal / computed
¿Cargo datos según otras signals? ─────────────── httpResource (HTTP) / resource / rxResource
¿Es un flujo de eventos (WS, router, DOM)? ────── Observable → toSignal para pintarlo
¿Necesito debounce, reintentos, carreras? ─────── RxJS (toObservable si parte de una signal)
¿Envío una acción (guardar, borrar)? ──────────── Observable de HttpClient + subscribe/firstValueFrom,
                                                   o el submit de Signal Forms (módulo 53)
```

> 📝 Los *resources* son para **leer** datos. Las ***mutations*** (POST/PUT/DELETE) no van en un `resource`: llamas al *service* cuando el usuario actúa y, al terminar, `reload()` o `set()` el *resource* afectado.

---

## ❌ Errores típicos

- `effect` + `subscribe` para cargar datos en vez de un *resource*.
- Leer `recurso.value()` sin comprobar `hasValue()` (excepción en *status* `error`).
- `toSignal` fuera de un *injection context*, o sin `initialValue` y luego pelearse con `undefined`.
- Errores sin manejar en el Observable de un `toSignal` (el signal lanza al leerlo).
- Usar `resource` para enviar formularios.
- *Resources* encadenados con `computed` intermedios en lugar de `chain`.

---

## 🏋️ Ejercicio

1. Convierte el detalle del libro a `resource` con `fetch` y `abortSignal` (en `CatalogoApi`, el *service* del catálogo), con *spinner*, error y botón de reintentar.
2. Haz el listado de préstamos con `rxResource` y filtros/página como `params`.
3. Implementa el buscador de autores con `toObservable` + `debounceTime` + `switchMap` + `toSignal`; después, con `debounced` + `httpResource`, y compara.
4. Encadena hogar → categorías con `chain`.
5. Marca notificaciones como leídas con *optimistic update* y vuelta atrás (*rollback*) si falla.
<details>
<summary>Solución</summary>

**1. Detalle con `resource` + `fetch`.** `DetalleLibro` sigue siendo *presentational* (recibe un `Libro`); la carga va en un *container* nuevo que recibe el `id`, y la *request* en `CatalogoApi`, el *service* de la *feature* (HTTP solo en `services/`, módulo 40). En el módulo 50, `libroResource` pasa a ser un `httpResource` (para que la *request* lleve el token de los *interceptors*, módulo 51) sin que la página cambie:

```ts
// features/catalogo/services/catalogo-api.ts
import { resource, Service, Signal } from '@angular/core';
import { Libro } from '../interfaces/catalogo.models';

/** El acceso a la API del catálogo: el ÚNICO sitio de la feature que habla HTTP. */
@Service()
export class CatalogoApi {
  /** Se crea en un contexto de inyección (un campo de la página) y recarga cuando cambia el id. */
  libroResource(id: Signal<number>) {
    return resource({
      params: () => ({ id: id() }),
      loader: async ({ params, abortSignal }) => {
        const r = await fetch(`/api/v1/libros/${params.id}/`, { signal: abortSignal });
        if (!r.ok) throw new Error(`Error ${r.status}`);
        return (await r.json()) as Libro;
      },
    });
  }
}
```

```ts
// features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.ts
import { Component, inject, input, output } from '@angular/core';
import { DetalleLibro } from '../../components/detalle-libro/detalle-libro';
import { CatalogoApi } from '../../services/catalogo-api';

/** Contenedor: pide el libro a CatalogoApi (un resource); DetalleLibro solo pinta. */
@Component({
  selector: 'app-pagina-detalle-libro',
  imports: [DetalleLibro],
  templateUrl: './pagina-detalle-libro.html',
})
export class PaginaDetalleLibro {
  readonly id = input.required<number>();
  readonly reservar = output<number>();

  protected readonly libro = inject(CatalogoApi).libroResource(this.id);
}
```

```html
<!-- features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.html -->
@switch (libro.status()) {
  @case ('loading') {
    <p class="spinner" aria-busy="true">Cargando…</p>
  }
  @case ('error') {
    <div role="alert">
      <p>No se pudo cargar el libro ({{ libro.error()?.message }}).</p>
      <button type="button" (click)="libro.reload()">Reintentar</button>
    </div>
  }
  @default {
    @if (libro.hasValue()) {
      <app-detalle-libro [libro]="libro.value()" (reservar)="reservar.emit($event)" />
    }
  }
}
```

En el test se sustituye `fetch` con `vi.stubGlobal` (la página usa el `CatalogoApi` de verdad, que llama al `fetch` falso). `fixture.whenStable()` espera a que termine el *resource*, porque los *resources* cuentan como tarea pendiente (*pending task*):

```ts
// features/catalogo/pages/pagina-detalle-libro/pagina-detalle-libro.spec.ts
import { TestBed } from '@angular/core/testing';
import { LIBROS_DE_PRUEBA } from '../../services/datos-prueba';
import { PaginaDetalleLibro } from './pagina-detalle-libro';

const esperar = (ms = 0) => new Promise((r) => setTimeout(r, ms));
const json = (cuerpo: unknown, status = 200) =>
  new Response(JSON.stringify(cuerpo), { status, headers: { 'Content-Type': 'application/json' } });

describe('PaginaDetalleLibro (resource + fetch)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('spinner → detalle; error → reintentar', async () => {
    const fetchFalso = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(json(LIBROS_DE_PRUEBA[0]))
      .mockResolvedValueOnce(json({ detail: 'No encontrado.' }, 404))
      .mockResolvedValueOnce(json(LIBROS_DE_PRUEBA[1]));
    vi.stubGlobal('fetch', fetchFalso);

    const fixture = TestBed.createComponent(PaginaDetalleLibro);
    fixture.componentRef.setInput('id', 1);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.spinner')).not.toBeNull();

    await fixture.whenStable(); // los recursos cuentan como "tarea pendiente": whenStable los espera
    expect(el.querySelector('h2')?.textContent).toBe('Dune');
    expect(fetchFalso).toHaveBeenLastCalledWith(
      '/api/v1/libros/1/',
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );

    fixture.componentRef.setInput('id', 99);
    await fixture.whenStable();
    expect(el.querySelector('[role=alert]')?.textContent).toContain('Error 404');

    el.querySelector<HTMLButtonElement>('[role=alert] button')!.click(); // Reintentar
    await fixture.whenStable();
    expect(el.querySelector('h2')?.textContent).toBe('Cien años de soledad');
  });

  it('si cambia el id mientras carga, aborta la petición anterior', async () => {
    const señales: AbortSignal[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((_url: string, init: RequestInit) => {
        señales.push(init.signal!);
        return esperar(50).then(() => json(LIBROS_DE_PRUEBA[0]));
      }),
    );
    const fixture = TestBed.createComponent(PaginaDetalleLibro);
    fixture.componentRef.setInput('id', 1);
    fixture.detectChanges();
    await esperar(10);
    fixture.componentRef.setInput('id', 2);
    await fixture.whenStable();
    expect(señales).toHaveLength(2);
    expect(señales[0].aborted).toBe(true);
    expect(señales[1].aborted).toBe(false);
  });
});
```

**2. Préstamos con `rxResource`.** Los tipos nuevos (la página de resultados y la consulta), con los demás de la *feature*:

```ts
// features/prestamos/interfaces/prestamos.models.ts (lo que añade este módulo)
export interface PaginaPrestamos {
  count: number;
  results: PrestamoResumen[];
}

export interface ConsultaPrestamos {
  estado: 'activo' | 'devuelto' | '';
  pagina: number;
}
```

```ts
// features/prestamos/services/prestamos-api-falsa.ts
import { Service } from '@angular/core';
import { defer, delay, Observable, of } from 'rxjs';
import {
  PrestamoResumen,
  PaginaPrestamos,
  ConsultaPrestamos,
} from '../interfaces/prestamos.models';

const TODOS: PrestamoResumen[] = Array.from({ length: 5 }, (_, i) => ({
  id: i + 1,
  libro: { id: i + 1, titulo: `Libro ${i + 1}` },
  fecha_limite: '2026-11-15T10:00:00Z',
  estado: i < 3 ? 'activo' : 'devuelto',
}));

/** Simula GET /api/v1/prestamos/?estado=&page= (página de 2). Registra las consultas. */
@Service()
export class PrestamosApiFalsa {
  readonly consultas: ConsultaPrestamos[] = [];

  listar(c: ConsultaPrestamos): Observable<PaginaPrestamos> {
    return defer(() => {
      this.consultas.push(c);
      const filtrados = TODOS.filter((p) => !c.estado || p.estado === c.estado);
      const results = filtrados.slice((c.pagina - 1) * 2, c.pagina * 2);
      return of({ count: filtrados.length, results }).pipe(delay(20));
    });
  }
}
```

```ts
// features/prestamos/pages/listado-prestamos/listado-prestamos.ts
import { Component, inject, linkedSignal, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { PrestamosApiFalsa } from '../../services/prestamos-api-falsa';
import { PaginaPrestamos } from '../../interfaces/prestamos.models';

@Component({
  selector: 'app-listado-prestamos',
  templateUrl: './listado-prestamos.html',
})
export class ListadoPrestamos {
  private readonly api = inject(PrestamosApiFalsa);
  readonly estado = signal<'activo' | 'devuelto' | ''>('');
  /** Las opciones del filtro: el value de cada <option> y su texto. */
  protected readonly opcionesEstado = [
    { valor: '', texto: 'Todos' },
    { valor: 'activo', texto: 'Activos' },
    { valor: 'devuelto', texto: 'Devueltos' },
  ] as const satisfies readonly { valor: 'activo' | 'devuelto' | ''; texto: string }[];

  /** El <select> da un string cualquiera: solo se acepta si es una de las opciones (sin cast). */
  protected elegirEstado(valor: string): void {
    const opcion = this.opcionesEstado.find((o) => o.valor === valor);
    if (opcion) this.estado.set(opcion.valor);
  }
  /** Al cambiar el filtro, vuelve a la página 1 (módulo 41). */
  readonly pagina = linkedSignal({ source: this.estado, computation: () => 1 });

  protected readonly prestamos = rxResource({
    params: () => ({ estado: this.estado(), pagina: this.pagina() }),
    stream: ({ params }) => this.api.listar(params), // se cancela si cambian los params
    defaultValue: { count: 0, results: [] } as PaginaPrestamos,
  });
}
```

```html
<!-- features/prestamos/pages/listado-prestamos/listado-prestamos.html -->
<label for="estado-prestamo">Estado</label>
<select #selectorEstado id="estado-prestamo" (change)="elegirEstado(selectorEstado.value)">
  @for (opcion of opcionesEstado; track opcion.valor) {
    <option [value]="opcion.valor">{{ opcion.texto }}</option>
  }
</select>
@if (prestamos.isLoading()) {
  <small aria-busy="true">Cargando…</small>
}
<ul>
  @for (p of prestamos.value().results; track p.id) {
    <li>{{ p.libro.titulo }}</li>
  }
</ul>
<p class="total">{{ prestamos.value().count }} en total · página {{ pagina() }}</p>
<button type="button" (click)="pagina.set(pagina() + 1)">Siguiente</button>
```

```ts
// features/prestamos/pages/listado-prestamos/listado-prestamos.spec.ts
import { TestBed } from '@angular/core/testing';
import { PrestamosApiFalsa } from '../../services/prestamos-api-falsa';
import { ListadoPrestamos } from './listado-prestamos';

describe('ListadoPrestamos (rxResource)', () => {
  it('recarga al cambiar estado o página y vuelve a la 1 al filtrar', async () => {
    const fixture = TestBed.createComponent(ListadoPrestamos);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const titulos = () => [...el.querySelectorAll('li')].map((li) => li.textContent?.trim());
    expect(titulos()).toEqual(['Libro 1', 'Libro 2']);
    expect(el.querySelector('.total')?.textContent).toBe('5 en total · página 1');

    el.querySelector<HTMLButtonElement>('button')!.click(); // Siguiente
    await fixture.whenStable();
    expect(titulos()).toEqual(['Libro 3', 'Libro 4']);

    const select = el.querySelector('select')!;
    select.value = 'devuelto';
    select.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(titulos()).toEqual(['Libro 4', 'Libro 5']);
    expect(el.querySelector('.total')?.textContent).toBe('2 en total · página 1');

    expect(TestBed.inject(PrestamosApiFalsa).consultas).toEqual([
      { estado: '', pagina: 1 },
      { estado: '', pagina: 2 },
      { estado: 'devuelto', pagina: 1 }, // UNA consulta: estado y página cambian juntos
    ]);
  });
});
```

> 🔎 **Comprobado:** al cambiar el filtro, `estado` cambia y el `linkedSignal` devuelve `pagina` a 1. El *resource* hace **una** *request* (`{ estado: 'devuelto', pagina: 1 }`), no dos: los `params` se recalculan una vez con los dos valores nuevos.

**3. Buscador de autores, dos versiones.** La A usa la `AutoresApiFalsa` del módulo 46; la B, la API real de Django (`/api/v1/autores/?search=`, paginada; hasta el módulo 51, que monta el *proxy* de desarrollo, solo se puede probar con el test: en el navegador dará 404) a través de `AutoresApi`, el *data-access* de los autores, junto a la API falsa en `core/autores/`. El *service* crea el `httpResource` a partir de un *signal*; el component le pasa el término ya estabilizado. En las dos, el campo lleva su `<label>` (sin él, un lector de pantalla anuncia "campo de búsqueda" sin decir de qué) y el valor se lee con una *template reference variable* (`#campo`, módulo 40), no con `$any($event.target)`:

```ts
// core/autores/buscador-autores-signal/buscador-autores-signal.ts
import { Component, inject, signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { catchError, debounceTime, distinctUntilChanged, map, of, switchMap } from 'rxjs';
import { AutoresApiFalsa } from '../autores-api-falsa';
import { RETARDO_BUSQUEDA_MS } from '../../../shared/utils/flujos';

/** Versión A: signal → toObservable → operadores RxJS → toSignal. Estable. */
@Component({
  selector: 'app-buscador-autores-signal',
  templateUrl: './buscador-autores-signal.html',
})
export class BuscadorAutoresSignal {
  private readonly api = inject(AutoresApiFalsa);
  readonly termino = signal('');

  protected readonly resultados = toSignal(
    toObservable(this.termino).pipe(
      map((t) => t.trim()),
      debounceTime(RETARDO_BUSQUEDA_MS),
      distinctUntilChanged(),
      switchMap((t) =>
        t.length < 2 ? of([]) : this.api.buscar(t).pipe(catchError(() => of([] as string[]))),
      ),
    ),
    { initialValue: [] as string[] },
  );
}
```

```html
<!-- core/autores/buscador-autores-signal/buscador-autores-signal.html -->
<label class="buscador">
  Buscar autor
  <input #campo type="search" (input)="termino.set(campo.value)" />
</label>
<ul>
  @for (a of resultados(); track a) {
    <li>{{ a }}</li>
  }
</ul>
```

```ts
// core/autores/interfaces/autores.models.ts
export interface Autor {
  id: number;
  nombre: string;
  apellidos: string;
  slug: string;
}
```

```ts
// core/autores/autores-api.ts
import { httpResource } from '@angular/common/http';
import { inject, Service, Signal } from '@angular/core';
import { Autor } from './interfaces/autores.models';
import { APP_CONFIG } from '../config';

/** GET /api/v1/autores/?search= con httpResource. Se llama en un contexto de inyección. */
@Service()
export class AutoresApi {
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  /** Busca con 2 letras o más; con menos, el recurso se queda en reposo (sin petición). */
  buscar(termino: Signal<string>) {
    return httpResource<{ count: number; results: Autor[] }>(() => {
      const t = termino();
      return t.length >= 2 ? { url: `${this.base}/autores/`, params: { search: t } } : undefined;
    });
  }
}
```

```ts
// core/autores/buscador-autores-http/buscador-autores-http.ts
import { Component, debounced, inject, signal } from '@angular/core';
import { RETARDO_BUSQUEDA_MS } from '../../../shared/utils/flujos';
import { AutoresApi } from '../autores-api';

/** Versión B: debounced (experimental) + el httpResource de AutoresApi contra la API real. */
@Component({
  selector: 'app-buscador-autores-http',
  templateUrl: './buscador-autores-http.html',
})
export class BuscadorAutoresHttp {
  readonly termino = signal('');
  private readonly terminoEstable = debounced(() => this.termino().trim(), RETARDO_BUSQUEDA_MS);

  protected readonly autores = inject(AutoresApi).buscar(this.terminoEstable.value);
}
```

```html
<!-- core/autores/buscador-autores-http/buscador-autores-http.html -->
<label class="buscador">
  Buscar autor
  <input #campo type="search" (input)="termino.set(campo.value)" />
</label>
@if (autores.isLoading()) {
  <small aria-busy="true">Buscando…</small>
} @else if (autores.error()) {
  <p role="alert">No se pudo buscar</p>
}
<!-- hasValue(): value() lanza si el recurso está en error -->
@if (autores.hasValue()) {
  <ul>
    @for (a of autores.value().results; track a.id) {
      <li>{{ a.nombre }} {{ a.apellidos }}</li>
    }
  </ul>
}
```

Comparación:

| | A: `toObservable` + RxJS + `toSignal` | B: `debounced` + `httpResource` |
|---|---|---|
| Estabilidad | Estable | `debounced` es experimental |
| *Loading* y *error states* | Los escribes tú | `isLoading()`, `error()`, `status()` gratis |
| Mínimo de letras | `t.length < 2 ? of([])` | `undefined` → *resource* en `idle` |
| Cancelación | `switchMap` | Automática al cambiar la URL |
| Pasa por *interceptors* | Si el *service* usa `HttpClient` | Siempre |
| *Retries*, `retry` con espera | *Operators* de RxJS | En un *interceptor* (módulo 51) |

Para una búsqueda contra tu API, B es más corto. A sigue siendo la opción cuando necesitas *operators* que un *resource* no tiene.

```ts
// core/autores/buscador-autores-v2.spec.ts
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { AutoresApiFalsa } from './autores-api-falsa';
import { BuscadorAutoresHttp } from './buscador-autores-http/buscador-autores-http';
import { BuscadorAutoresSignal } from './buscador-autores-signal/buscador-autores-signal';

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

function escribir(el: HTMLElement, texto: string) {
  const input = el.querySelector('input')!;
  input.value = texto;
  input.dispatchEvent(new Event('input'));
}

describe('Buscador de autores con signals', () => {
  it('A: toObservable + debounceTime + switchMap + toSignal', async () => {
    const fixture = TestBed.createComponent(BuscadorAutoresSignal);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    escribir(el, 'i');
    escribir(el, 'isa');
    await esperar(550);
    await fixture.whenStable();
    expect([...el.querySelectorAll('li')].map((li) => li.textContent)).toEqual([
      'Isaac Asimov',
      'Isabel Allende',
    ]);
    expect(TestBed.inject(AutoresApiFalsa).llamadas).toBe(1);
  });

  it('B: debounced + httpResource (una sola petición tras dejar de escribir)', async () => {
    TestBed.configureTestingModule({
      // provideHttpClient() sobra en Angular 22 (ya viene provisto, módulo 50); aquí se deja explícito
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(BuscadorAutoresHttp);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;

    escribir(el, 'g');
    escribir(el, 'ga');
    escribir(el, 'garcia');
    await esperar(100);
    fixture.detectChanges();
    http.expectNone(() => true); // todavía dentro de los 300 ms
    await esperar(300);
    fixture.detectChanges();

    const req = http.expectOne((r) => r.url === '/api/v1/autores/');
    expect(req.request.params.get('search')).toBe('garcia');
    req.flush({
      count: 1,
      results: [{ id: 2, nombre: 'Gabriel', apellidos: 'García Márquez', slug: 'gabo' }],
    });
    await fixture.whenStable();
    expect(el.querySelector('li')?.textContent?.trim()).toBe('Gabriel García Márquez');
    http.verify();
  });
});
```

**4. Hogar → categorías con `chain`.** El hogar es del proyecto Gastos, así que aquí se prueba con `HttpTestingController`, como la versión B del ejercicio 3 (a fondo, en el módulo 51). Los dos *resources* los crea `HogaresApi`, en `services/` de la *feature*; la *page* solo los conecta. `Categoria` es de la *feature* y va en su `interfaces/`; `Hogar` lo usará más de una *feature*, así que va en `core/hogar/interfaces/`:

```ts
// core/hogar/interfaces/hogar.models.ts
export interface Hogar {
  id: number;
  nombre: string;
}
```

```ts
// features/gastos/interfaces/gastos.models.ts
export interface Categoria {
  id: number;
  nombre: string;
}

export interface LineaGasto {
  concepto: string;
  importe: number;
}

export interface GastoSimple {
  id: number;
  concepto: string;
}
```

```ts
// features/gastos/services/hogares-api.ts
import { httpResource } from '@angular/common/http';
import { inject, Resource, Service, Signal } from '@angular/core';
import { Categoria } from '../interfaces/gastos.models';
import { Hogar } from '../../../core/hogar/interfaces/hogar.models';
import { APP_CONFIG } from '../../../core/config';

/** Lectura de hogares con httpResource. Como todo recurso, se crea en un contexto de inyección. */
@Service()
export class HogaresApi {
  private readonly base = inject(APP_CONFIG).apiUrl; // '/api/v1' (módulo 45)

  hogar(id: Signal<number>) {
    return httpResource<Hogar>(() => `${this.base}/hogares/${id()}/`);
  }

  /** Hogar → categorías: este recurso depende del VALOR del primero (chain). */
  categorias(hogar: Resource<Hogar | undefined>) {
    return httpResource<Categoria[]>(({ chain }) => {
      const h = chain(hogar); // mientras el hogar carga o falla, este recurso refleja ese estado
      return h ? `${this.base}/hogares/${h.id}/categorias/` : undefined;
    });
  }
}
```

```ts
// features/gastos/pages/categorias-hogar/categorias-hogar.ts
import { Component, inject, input } from '@angular/core';
import { HogaresApi } from '../../services/hogares-api';

/** Un hogar y sus categorías: dos recursos encadenados (los crea HogaresApi). */
@Component({
  selector: 'app-categorias-hogar',
  templateUrl: './categorias-hogar.html',
})
export class CategoriasHogar {
  private readonly api = inject(HogaresApi);
  readonly hogarId = input.required<number>();

  readonly hogar = this.api.hogar(this.hogarId);
  readonly categorias = this.api.categorias(this.hogar);
}
```

```html
<!-- features/gastos/pages/categorias-hogar/categorias-hogar.html -->
<p class="estado">{{ hogar.status() }} / {{ categorias.status() }}</p>
@if (hogar.hasValue()) {
  <h3>{{ hogar.value().nombre }}</h3>
}
@if (categorias.hasValue()) {
  <ul>
    @for (c of categorias.value(); track c.id) {
      <li>{{ c.nombre }}</li>
    }
  </ul>
}
```

```ts
// features/gastos/pages/categorias-hogar/categorias-hogar.spec.ts
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { CategoriasHogar } from './categorias-hogar';

describe('CategoriasHogar (chain)', () => {
  beforeEach(() =>
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }),
  );

  it('no pide las categorías hasta tener el hogar; luego sí', async () => {
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(CategoriasHogar);
    fixture.componentRef.setInput('hogarId', 7);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;

    const hogar = http.expectOne('/api/v1/hogares/7/');
    http.expectNone('/api/v1/hogares/7/categorias/');
    expect(el.querySelector('.estado')?.textContent).toBe('loading / loading'); // estado propagado

    hogar.flush({ id: 7, nombre: 'Casa' });
    await new Promise((r) => setTimeout(r));
    fixture.detectChanges();
    http.expectOne('/api/v1/hogares/7/categorias/').flush([{ id: 1, nombre: 'Súper' }]);
    await fixture.whenStable();
    expect(el.querySelector('h3')?.textContent).toBe('Casa');
    expect(el.querySelector('li')?.textContent).toBe('Súper');
    expect(el.querySelector('.estado')?.textContent).toBe('resolved / resolved');
    http.verify();
  });

  it('si el hogar falla, las categorías quedan en error sin hacer petición', async () => {
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(CategoriasHogar);
    fixture.componentRef.setInput('hogarId', 8);
    fixture.detectChanges();
    http.expectOne('/api/v1/hogares/8/').flush('no', { status: 404, statusText: 'Not Found' });
    await fixture.whenStable();
    expect(fixture.componentInstance.categorias.status()).toBe('error');
    http.verify(); // ninguna petición de categorías
  });
});
```

> 🔎 **Comprobado:** mientras el hogar carga, `categorias.status()` es `loading` **sin** haber hecho ninguna *request*. Si el hogar responde 404, las categorías pasan a `error`, también sin *request*.

**5. Notificaciones con *optimistic update*.** La API falsa va en `services/` y el modelo en `interfaces/`; la *page* hace la actualización optimista:

```ts
// features/notificaciones/interfaces/notificaciones.models.ts
export interface Notificacion {
  id: number;
  texto: string;
  leida: boolean;
}
```

```ts
// features/notificaciones/services/notificaciones-api-falsa.ts
import { Service } from '@angular/core';
import { defer, delay, Observable, of, throwError } from 'rxjs';
import { Notificacion } from '../interfaces/notificaciones.models';

/** API simulada. `fallar = true` hace que marcarLeida devuelva un error. */
@Service()
export class NotificacionesApiFalsa {
  fallar = false;
  private datos: Notificacion[] = [
    { id: 1, texto: 'Dune vence mañana', leida: false },
    { id: 2, texto: 'Ya puedes recoger Fundación', leida: false },
  ];

  listar(): Observable<Notificacion[]> {
    return defer(() => of(this.datos.map((n) => ({ ...n }))).pipe(delay(20)));
  }

  marcarLeida(id: number): Observable<void> {
    return defer(() => {
      if (this.fallar) return throwError(() => new Error('503')).pipe(delay(20));
      this.datos = this.datos.map((n) => (n.id === id ? { ...n, leida: true } : n));
      return of(undefined).pipe(delay(20));
    });
  }
}
```

```ts
// features/notificaciones/pages/notificaciones/notificaciones.ts
import { Component, inject } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { firstValueFrom } from 'rxjs';
import { Notificacion } from '../../interfaces/notificaciones.models';
import { NotificacionesApiFalsa } from '../../services/notificaciones-api-falsa';

@Component({
  selector: 'app-notificaciones',
  templateUrl: './notificaciones.html',
})
export class Notificaciones {
  private readonly api = inject(NotificacionesApiFalsa);

  readonly notificaciones = rxResource({
    stream: () => this.api.listar(),
    defaultValue: [] as Notificacion[],
  });

  async marcarLeida(n: Notificacion): Promise<void> {
    // 1) optimista: la UI cambia YA (estado 'local')
    this.notificaciones.update((lista) =>
      lista.map((x) => (x.id === n.id ? { ...x, leida: true } : x)),
    );
    try {
      await firstValueFrom(this.api.marcarLeida(n.id));
    } catch {
      this.notificaciones.reload(); // 2) si falla, vuelve a la verdad del servidor
    }
  }
}
```

```html
<!-- features/notificaciones/pages/notificaciones/notificaciones.html -->
<ul>
  @for (n of notificaciones.value(); track n.id) {
    <li [class.leida]="n.leida">
      {{ n.texto }}
      @if (!n.leida) {
        <button type="button" (click)="marcarLeida(n)">Marcar leída</button>
      }
    </li>
  }
</ul>
```

```ts
// features/notificaciones/pages/notificaciones/notificaciones.spec.ts
import { TestBed } from '@angular/core/testing';
import { NotificacionesApiFalsa } from '../../services/notificaciones-api-falsa';
import { Notificaciones } from './notificaciones';

describe('Notificaciones (actualización optimista)', () => {
  async function crear() {
    const fixture = TestBed.createComponent(Notificaciones);
    await fixture.whenStable();
    const cmp = fixture.componentInstance;
    const leidas = () => cmp.notificaciones.value().map((n) => n.leida);
    return { fixture, cmp, leidas };
  }

  it('cambia al instante y se queda si el servidor confirma', async () => {
    const { fixture, cmp, leidas } = await crear();
    const promesa = cmp.marcarLeida(cmp.notificaciones.value()[0]);
    expect(leidas()).toEqual([true, false]); // antes de que responda el servidor
    expect(cmp.notificaciones.status()).toBe('local');
    await promesa;
    await fixture.whenStable();
    expect(leidas()).toEqual([true, false]);
  });

  it('si falla, vuelve a la verdad del servidor', async () => {
    const { fixture, cmp, leidas } = await crear();
    TestBed.inject(NotificacionesApiFalsa).fallar = true;
    const promesa = cmp.marcarLeida(cmp.notificaciones.value()[1]);
    expect(leidas()).toEqual([false, true]);
    await promesa;
    expect(cmp.notificaciones.status()).toBe('reloading'); // conserva el valor mientras recarga
    await fixture.whenStable();
    expect(leidas()).toEqual([false, false]);
  });
});
```

```bash
ng test --watch=false     # 25 archivos, 67 tests
```
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Cuándo usarías `toSignal` y cuándo `toObservable`?
2. ¿Qué problema resuelve `resource` frente a `effect` + `subscribe`?
3. ¿Qué estados (*status*) tiene un *resource* y qué diferencia hay entre `loading` y `reloading`?
4. ¿Qué pasa con la *request* en curso cuando cambian los `params` de un *resource*?
5. ¿Para qué sirve `chain` en un *resource*?
6. ¿Por qué no se usa un `resource` para enviar un formulario?
