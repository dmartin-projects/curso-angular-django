# 48 · *Memory leaks*: cómo se producen y cómo evitarlas

> **Objetivo:** entender por qué una SPA que funciona bien al principio se vuelve lenta tras un rato de uso, reconocer las causas típicas de *memory leaks* (fugas de memoria) en Angular (*subscriptions*, *listeners*, *timers*, referencias globales, librerías externas), aplicar las soluciones modernas (`takeUntilDestroyed`, `DestroyRef`, `toSignal`, el `async` *pipe*, `host`) y **detectarlas** con las herramientas del navegador.
>
> **Documentación oficial:** [takeUntilDestroyed y DestroyRef](https://angular.dev/ecosystem/rxjs-interop/take-until-destroyed) · [Lifecycle: DestroyRef](https://angular.dev/guide/components/lifecycle#destroyref) · [Chrome DevTools: Memory](https://developer.chrome.com/docs/devtools/memory-problems) · [Angular DevTools](https://angular.dev/tools/devtools)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y necesitas haber visto `subscribe()` (módulo 46): el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

En Gastos, cuando alguien guarda un movimiento, la lista se recarga. Para enterarse, la lista hace `subscribe()` a un `Subject` de un *service* (`guardado$`). Funciona. Pero un día ves esto en la pestaña *Network*:

1. **Requests duplicadas.** Entras y sales diez veces de la pantalla de movimientos, guardas un gasto… y salen **diez** *requests* de recarga.
2. **Errores fantasma.** Un *callback* intenta pintar en un component que ya no está en pantalla.
3. **La pestaña engorda.** Tras una hora de uso, la app va lenta y Chrome dice que la pestaña usa 600 MB.

Es un ***memory leak*** (fuga de memoria). En una web clásica, cada clic recarga la página y el navegador lo tira todo. Una SPA **no se recarga nunca**: si al destruir un component queda algo vivo que lo apunta (una *subscription*, un *listener*, un `setInterval`), el ***garbage collector*** (el recolector de basura) no puede liberarlo. Este módulo te enseña a **no dejar nada colgado** al destruir un component (`takeUntilDestroyed`, `DestroyRef`, `toSignal`) y a **encontrar** lo que se te escape (DevTools).

### La idea en una imagen

![Un Subject de un service raíz retiene components destruidos](img/48-retencion.svg)

- El *service* vive **toda la sesión**, y su `Subject` guarda una lista de todos los *subscribers*.
- Cada *subscriber* es una función que usa `this`, es decir, **apunta al component**. Mientras el `Subject` la tenga, el component, su DOM y sus datos no se pueden liberar, aunque ya no se vean.
- La regla: **lo que vive más que el component no debe quedarse con una referencia a él.** Al destruirse, el component tiene que hacer `unsubscribe()`, quitar sus *listeners* y parar sus *timers*.
- `takeUntilDestroyed()` lo hace solo: completa el *stream* cuando Angular destruye el component. `DestroyRef.onDestroy(fn)` es lo mismo para lo que no es RxJS.

La analogía: **una lista de correo**. Cada vez que entras en la pantalla te apuntas a "avísame cuando se guarde un gasto". Si al salir no te das de baja, sigues recibiendo los correos… en una casa en la que ya no vive nadie. Y la lista crece cada vez que entras.

¿Qué limpia Angular solo y qué tienes que limpiar tú?

| Angular lo limpia solo | Lo limpias tú (o hay *leak*) |
|---|---|
| `(click)`, `output()` y *listeners* en el template o en `host` | `subscribe()` a algo que no completa (`Subject` de un *service*, `interval`, `fromEvent`, WebSocket) |
| `toSignal`, el `async` *pipe*, `resource`, `httpResource` | `addEventListener` sobre `window` o `document` |
| `effect` y `computed` | `setInterval`, `setTimeout` largos, `requestAnimationFrame` |
| Una *request* de `HttpClient` que ya ha terminado | Objetos de librerías externas (gráficos, mapas): su `destroy()` |

Y un detalle que cae en entrevistas: **el orden en el `pipe` importa**.

![takeUntilDestroyed debe ir al final del pipe](img/48-orden.svg)

### Pruébalo: entrar y salir cinco veces

Dos versiones de la lista: una se olvida de cancelar y la otra usa `takeUntilDestroyed()`. Creamos y destruimos cada una cinco veces (como si entraras y salieras de la pantalla), dejamos una abierta y guardamos **un** gasto.

> 📁 **Dónde:** en la app de laboratorio `~/cursos/labs/angular-lab/` (se crea una vez, en el módulo 40), fuera de la biblioteca. Crea `src/app/fugas.spec.ts` con el código de abajo y lánzalo desde `angular-lab/` con el comando (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
# crea src/app/fugas.spec.ts con el código de abajo
ng test --watch=false --include=src/app/fugas.spec.ts --reporters=verbose
```

```ts
// src/app/fugas.spec.ts
import { Component, inject, Service } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';

@Service() // vive toda la app
class EventosGastos {
  private readonly guardado = new Subject<void>();
  readonly guardado$ = this.guardado.asObservable();
  notificarGuardado() { this.guardado.next(); }
}

let recargasFuga = 0;
let recargasBien = 0;

@Component({ selector: 'app-lista-fuga', template: '' })
class ListaConFuga {
  constructor() {
    inject(EventosGastos).guardado$.subscribe(() => recargasFuga++); // ❌ nadie cancela
  }
}

@Component({ selector: 'app-lista-bien', template: '' })
class ListaBien {
  constructor() {
    inject(EventosGastos).guardado$.pipe(takeUntilDestroyed()).subscribe(() => recargasBien++); // ✅
  }
}

it('entrar y salir 5 veces de la pantalla', () => {
  for (let i = 0; i < 5; i++) {
    TestBed.createComponent(ListaConFuga).destroy();
    TestBed.createComponent(ListaBien).destroy();
  }
  TestBed.createComponent(ListaConFuga); // la pantalla que está abierta ahora
  TestBed.createComponent(ListaBien);

  TestBed.inject(EventosGastos).notificarGuardado(); // se guarda UN gasto
  console.log('sin cancelar       :', recargasFuga, 'recargas');
  console.log('takeUntilDestroyed :', recargasBien, 'recarga');
});
```

```text
sin cancelar       : 6 recargas
takeUntilDestroyed : 1 recarga
```

Lo que tienes que ver:

- **6 recargas por un solo gasto**: la pantalla abierta y las **cinco destruidas**, que siguen suscritas. En una app real, cada una sería una *request*.
- **Ningún error, ningún aviso.** Los *memory leaks* no rompen nada al principio; se notan cuando la app lleva un rato abierta. Por eso hay que buscarlos a propósito (§9).
- La única diferencia es `.pipe(takeUntilDestroyed())`. Si lo cambias a `.pipe(takeUntilDestroyed(), switchMap(() => interval(1000)))`, vuelves a tener un *leak*: el `interval` interno no se corta (el diagrama de arriba).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `toSignal` / `async` *pipe* / `resource` | No escribir `subscribe()`: se cancelan solos | Un `subscribe()` más que acordarte de cancelar |
| `takeUntilDestroyed()` | Cortar un *stream* al destruirse el component | *Callbacks* duplicados sobre components muertos |
| `takeUntilDestroyed(this.destroyRef)` | Lo mismo fuera del *injection context* (en un método) | Error `NG0203` al llamarlo sin `DestroyRef` |
| `takeUntilDestroyed()` **al final** del `pipe` | Cortar también lo que crean `switchMap` y compañía | Los Observables internos siguen vivos |
| `DestroyRef.onDestroy(fn)` | Limpiar lo que no es RxJS: `clearInterval`, `observer.disconnect()`, `chart.destroy()` | *Timers* y librerías externas siguen funcionando para nadie |
| `host: { '(window:resize)': … }` | *Listeners* globales que Angular quita solo | `addEventListener` que retiene el component para siempre |
| DevTools → *Memory* y *Performance monitor* | Encontrar el *leak* que se te escapó | Te enteras por un usuario que dice "va lento tras un rato" |

### Dónde lo verás en Gastos

- **El buscador de movimientos** (`features/movimientos/components/filtros-movimientos/filtros-movimientos.ts`, módulo 80): `debounceTime(300)`, `distinctUntilChanged()` y, **al final**, `takeUntilDestroyed(inject(DestroyRef))`.
- **El tiempo real** (`core/tiempo-real/sincronizacion.ts`, módulo 81): `mensajes$.pipe(takeUntilDestroyed(destroyRef))` con el `DestroyRef` del `Shell`, que se lo pasa al llamar a `iniciar()`: el *service* escucha mientras el `Shell` exista.
- **Los gráficos** (`shared/components/grafico/grafico.ts`, módulo 81): `inject(DestroyRef).onDestroy(() => this.grafico?.destroy())`. Sin eso, cada visita al dashboard deja un objeto `Chart` vivo con sus *listeners*.
- **La subida de tickets** (`features/tickets/components/subir-ticket/subir-ticket.ts`, módulo 81): guarda `inject(DestroyRef)` en un campo y usa `takeUntilDestroyed(this.destroyRef)` dentro de un método, fuera del constructor.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. En una entrevista: "¿por qué los memory leaks son más graves en una SPA?"</summary>

Porque la página no se recarga nunca: el usuario abre y cierra pantallas durante horas y cada *leak* se **acumula**. En una web clásica, cada navegación tira toda la memoria y empieza de cero.
</details>

<details>
<summary>2. Haces <code>http.get('/api/gastos').subscribe(...)</code> en un component sin cancelar. ¿Es un <i>leak</i>?</summary>

Normalmente no: la *request* emite una vez y **completa**, y al completar suelta al *subscriber*. Solo hay problema si el component se destruye antes de que llegue la *response* y el *callback* toca algo que ya no existe (o si quieres cancelar la *request*). Lo que hay que cancelar siempre son los *streams* que no terminan: `Subject`, `interval`, `fromEvent`, WebSocket.
</details>

<details>
<summary>3. Escribes <code>pipe(takeUntilDestroyed(), switchMap(() => socket$))</code>. ¿Qué pasa al destruir el component?</summary>

El `socket$` interno **sigue vivo** y entregando mensajes: `takeUntilDestroyed` solo corta lo que tiene antes. Va al final: `pipe(switchMap(() => socket$), takeUntilDestroyed())`.
</details>

<details>
<summary>4. Sospechas que la pantalla de detalle tiene un <i>leak</i>. ¿Cómo lo confirmas?</summary>

DevTools → *Memory*: un *heap snapshot*, entrar y salir diez veces, *Collect garbage* y otro *snapshot*. En la vista *Comparison*, busca tu class (`DetalleGasto`): si quedan instancias de un component que no está en pantalla, hay *leak*, y la vista *Retainers* te dice quién lo retiene (§9).
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: qué es un *leak* en una SPA (§1), las *subscriptions* (§2) y sus soluciones de mejor a peor (§3), los *listeners* del DOM (§4), los *timers* (§5), las referencias que sobreviven (§6), las librerías externas (§7), lo que Angular limpia solo (§8) y cómo detectarlos (§9).

---

## 1. Qué es un *memory leak* en una SPA

En una web tradicional, cada navegación recarga la página y el navegador libera toda la memoria. En una SPA **la página nunca se recarga**: el usuario abre y cierra pantallas durante horas. Si al destruir un component queda **algo vivo que lo referencia**, el *garbage collector* (recolector de basura) no puede liberarlo… ni a él, ni a su *view*, ni a sus datos.

Síntomas: la app va cada vez más lenta, *requests* o *logs* duplicados ("cada vez que entro en la pantalla se hace una *request* más"), *callbacks* que se ejecutan sobre components ya cerrados (errores raros), la pestaña acaba usando cientos de MB.

```
setInterval / document.addEventListener / Subject de un servicio raíz (vive siempre)
        │  referencia a la función callback
        ▼
 callback ──referencia──▶ this (el componente destruido) ──▶ su vista, sus datos, sus hijos…
```

## 2. Causa nº 1: *subscriptions* que no se cancelan

```ts
// ❌ FUGA: el servicio vive siempre; cada vez que se crea el componente se añade un suscriptor que nunca se quita
export class ListaGastos {
  private readonly eventos = inject(EventosGastos);      // servicio raíz con un Subject
  constructor() {
    this.eventos.guardado$.subscribe(() => this.recargar());
  }
}
```

Entra y sal 10 veces de la pantalla: al guardar un gasto, `recargar()` se ejecuta **10 veces** (sobre 9 components muertos).

¿Qué Observables hay que cancelar?

| Observable | ¿Termina solo? | ¿Hay que cancelar? |
|---|---|---|
| `HttpClient.get/post…` | Sí (una *response* y completa) | Normalmente no, pero sí si la *request* puede seguir en curso al salir y su *callback* toca el component (o quieres cancelarla) |
| `of`, `from(array)` | Sí | No |
| `interval`, `timer(0, n)`, `fromEvent` | **No** | **Sí** |
| `Subject`/`BehaviorSubject` de un *service* | **No** | **Sí** |
| `router.events`, `valueChanges` de los *forms*, `ActivatedRoute.params` | Depende (los de la ruta se completan al destruirse; los demás no) | Sí, por norma |
| WebSocket | **No** | **Sí** |

> **Regla práctica: cancela siempre** que hagas `subscribe` en un component, salvo que uses una herramienta que lo haga sola. Es más fácil que recordar qué Observable completa.

## 3. Soluciones modernas (de mejor a peor)

### a) No hacer `subscribe()` tú: `toSignal`, `async` *pipe*, *resources*

```ts
// ✅ toSignal se desuscribe al destruirse el componente
protected readonly usuario = toSignal(this.auth.usuario$, { initialValue: null });
```

```html
<!-- ✅ async se desuscribe al destruirse la vista -->
@if (usuario$ | async; as usuario) { … }
```

```ts
// ✅ un recurso cancela la petición en curso y se destruye con el componente
protected readonly gastos = httpResource<Paginado<Gasto>>(() => `/api/v1/gastos/?page=${this.pagina()}`);
```

La mejor *subscription* es la que no escribes.

### b) `takeUntilDestroyed()`

Cuando necesitas `subscribe` (para ejecutar una acción):

```ts
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

export class ListaGastos {
  private readonly eventos = inject(EventosGastos);

  constructor() {
    this.eventos.guardado$
      .pipe(takeUntilDestroyed())                 // en contexto de inyección: usa el DestroyRef actual
      .subscribe(() => this.gastos.reload());
  }
}
```

Fuera del constructor (en un método), pásale el `DestroyRef`:

```ts
private readonly destroyRef = inject(DestroyRef);

iniciarAutoguardado() {
  this.cambios$.pipe(debounceTime(1000), takeUntilDestroyed(this.destroyRef)).subscribe(...);
}
```

> ⚠️ `takeUntilDestroyed` debe ir **el último** del `pipe` (o al menos después de los *operators* que crean *subscriptions* internas como `switchMap`). Si va antes, los Observables internos siguen vivos si no completan solos. El mecanismo: `takeUntilDestroyed` **completa** lo que le llega de arriba. Un `switchMap` al que se le completa la fuente no termina: espera a que acabe su Observable interno, y si el interno no acaba nunca (`interval`, un WebSocket), sigue entregando valores al `subscribe`. Puesto al final, `takeUntilDestroyed` hace `unsubscribe()` de todo lo que tiene encima, interno incluido.
>
> 🔎 **Comprobado con un test (Vitest):** con `pipe(takeUntilDestroyed(), switchMap(() => interno$))`, tras destruir el component el `interno$` **sigue entregando valores** al `subscribe`. Y el ejemplo de la sección 2, creando y destruyendo el component 5 veces, ejecuta el *callback* 5 veces con la versión con fuga y 0 con `takeUntilDestroyed`.

### c) `DestroyRef.onDestroy` para todo lo que no es RxJS

```ts
export class GraficoGastos {
  constructor() {
    const destroyRef = inject(DestroyRef);

    const id = setInterval(() => this.refrescar(), 60_000);
    destroyRef.onDestroy(() => clearInterval(id));

    const observer = new ResizeObserver(() => this.redimensionar());
    afterNextRender(() => observer.observe(this.contenedor().nativeElement));
    destroyRef.onDestroy(() => observer.disconnect());
  }
}
```

`DestroyRef` también funciona en *services* (se ejecuta cuando se destruye su *injector*) y en *directives*.

### d) Lo clásico: `ngOnDestroy` + `takeUntil`/`unsubscribe`

Lo verás en código existente:

```ts
export class Antiguo implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private sub?: Subscription;

  ngOnInit() {
    this.servicio.datos$.pipe(takeUntil(this.destroy$)).subscribe(...);
    this.sub = interval(1000).subscribe(...);
  }
  ngOnDestroy() {
    this.destroy$.next();
    this.destroy$.complete();
    this.sub?.unsubscribe();
  }
}
```

Funciona, pero es más código y es fácil olvidar una línea. En código nuevo, `takeUntilDestroyed`/`DestroyRef`.

## 4. Causa nº 2: *listeners* del DOM

```ts
// ❌ FUGA: el listener en window referencia al componente para siempre
ngOnInit() {
  window.addEventListener('resize', () => this.ancho.set(window.innerWidth));
}
```

Soluciones:

```ts
// ✅ host listener: Angular lo quita al destruir
@Component({ host: { '(window:resize)': 'medir()' } })   // medir() lee window.innerWidth

// ✅ Renderer2.listen devuelve la función para quitarlo
const quitar = inject(Renderer2).listen('window', 'resize', () => ...);
inject(DestroyRef).onDestroy(quitar);

// ✅ fromEvent + takeUntilDestroyed (si quieres operadores: throttleTime…)
fromEvent(window, 'resize').pipe(throttleTime(100), takeUntilDestroyed()).subscribe(...);
```

Ojo especial con `document:keydown`, `window:scroll`, `visibilitychange`, `message` (de *iframes*/*workers*), `storage`.

## 5. Causa nº 3: *timers*

`setInterval`, `setTimeout` largos y `requestAnimationFrame` en bucle siguen ejecutándose tras destruir el component. Siempre: guardar el id y limpiarlo en `onDestroy` (o `effect(onCleanup)`, módulo 41), o usar `interval()`/`timer()` de RxJS con `takeUntilDestroyed`.

## 6. Causa nº 4: referencias que sobreviven

- ***Root services* que guardan referencias a components** (un "registro" de components, un `Map` de *callbacks*) y nunca las quitan.
- ***Caches* sin límite** en *services* (módulo 52): cada búsqueda distinta añade una entrada. Pon un máximo (LRU, *least recently used*: al llenarse, se tira la entrada que lleva más tiempo sin usarse) o caducidad.
- **Variables globales** (`window.debug = this`).
- ***Closures*** que capturan el component y se guardan en algo global: `window.onbeforeunload = () => this.guardar();`.
- **`console.log` de objetos grandes** con DevTools abiertas (el panel retiene la referencia): no es un *leak* en producción, pero confunde al medir.

## 7. Causa nº 5: librerías externas

Gráficos (Chart.js, ECharts), mapas (Leaflet), editores, *date pickers* de terceros… crean objetos, *listeners* y *canvas* que **no conocen** el *lifecycle* de Angular:

```ts
constructor() {
  afterNextRender(() => {
    this.chart = new Chart(this.lienzo().nativeElement, config);
  });
  inject(DestroyRef).onDestroy(() => this.chart?.destroy());          // ✅ siempre su destroy()/dispose()/remove()
}
```

## 8. Lo que **no** es un *leak* (Angular lo limpia solo)

- `@Output`/`output()` y `(evento)` en los templates.
- *Listeners* declarados en `host` o en los templates.
- `effect`, `computed`, `toSignal`, `resource`, `httpResource` creados en un *injection context*.
- `ActivatedRoute.params`/`queryParams` (completan al destruirse la ruta).
- *Requests* HTTP que **completan**, si su *callback* no hace nada problemático tras destruir.

## 9. Detectar *memory leaks*

### Chrome DevTools: *Memory*

1. Abre la app, ve a una pantalla neutra (inicio). DevTools → **Memory** → *Heap snapshot* (*snapshot* 1).
2. Entra y sal **10 veces** de la pantalla sospechosa (por ejemplo, el detalle de un gasto).
3. Pulsa el icono de la papelera (*Collect garbage*) y haz otro *snapshot* (2).
4. En el *snapshot* 2, vista **Comparison** con el 1, y busca el nombre de tu clase (`DetalleGasto`). Si hay instancias (`# New` > 0) de un component que **no está en pantalla**, hay *leak*.
5. Selecciona una instancia y mira **Retainers**: la cadena de referencias que la mantiene viva te lleva al culpable (un `Subscriber` de un `Subject`, un `setInterval`, un *listener*). La primera vez es una lista de nombres internos de RxJS y Angular (`SafeSubscriber`, `ConsumerObserver`, `LView`…). La regla para leerla: sube por la cadena hasta el primer nombre que sea **tuyo** y que viva más que el component (un *service*, `window`, un *timer*). Ese es el culpable. En el laboratorio `/fugas`, `ListaGastosFuga` sigue viva porque, varios niveles más arriba, aparece el `Subject` `_guardado` de `EventosGastos`, un *service* de la raíz que nunca muere.

> 💡 Compila en modo desarrollo para ver nombres de clase legibles (en producción están minificados). El *Allocation instrumentation on timeline* muestra en tiempo real qué se crea y no se libera.

### *Performance monitor*

DevTools → menú ⋮ → *More tools* → **Performance monitor**: *JS heap size*, número de *DOM nodes* y de *JS event listeners*. Si al entrar y salir de una pantalla los *listeners* o nodos **solo suben**, hay *leak*.

### Angular DevTools

La pestaña *Components* muestra el árbol de components vivos; si un component que debería haberse destruido sigue ahí, algo lo retiene. El *Profiler* muestra qué se ejecuta en cada *change detection* (*callbacks* que no deberían existir).

### En tests

Un test de "entrar y salir" que cuenta cuántas veces se ejecuta el *callback*. El truco es espiar el **prototipo** (`ListaGastos.prototype.recargar`): así cuenta las llamadas de **todas** las instancias, también las de components ya destruidos:

```ts
it('no deja suscripciones vivas al destruirse', () => {
  const recargar = vi.spyOn(ListaGastos.prototype, 'recargar').mockImplementation(() => {});
  for (let i = 0; i < 5; i++) TestBed.createComponent(ListaGastos).destroy();
  TestBed.createComponent(ListaGastos);
  TestBed.inject(EventosGastos).notificarGuardado({ id: 1 } as Gasto);
  expect(recargar).toHaveBeenCalledTimes(1);           // con la fuga: 6
});
```

> ⚠️ **Comprobado:** si en lugar del prototipo espías la instancia nueva (`f.componentInstance.gastos.reload = vi.fn()`), el test **pasa también con el *leak***. Los components muertos llaman a *su* `reload`, no al espía, así que el test no detecta nada.

---

## ❌ Errores típicos

- `subscribe` en un component sin `takeUntilDestroyed`/`toSignal`/`async`.
- `takeUntilDestroyed` antes de `switchMap` en el `pipe`.
- `addEventListener` sobre `window`/`document` sin quitarlo.
- `setInterval` sin `clearInterval`.
- Gráficos o mapas sin `destroy()`.
- *Caches* sin límite en *root services*.
- `shareReplay(1)` sin `refCount` sobre fuentes infinitas (módulo 46).

---

## 🏋️ Ejercicio

1. Provoca el *leak* del ejemplo de la sección 2 y demuéstralo con un `console.log` y con dos *heap snapshots*.
2. Arréglalo de tres formas: `takeUntilDestroyed`, `toSignal` (si aplica) y `DestroyRef` + `unsubscribe`.
3. Crea un component con `setInterval` y un *listener* de `window:resize` y límpialos correctamente.
4. Integra un gráfico de Chart.js en una pantalla y comprueba con *Performance monitor* que, tras entrar y salir 10 veces, los *listeners* vuelven a su nivel.
5. Escribe el test de "entrar y salir" de la sección 9.
<details>
<summary>Solución</summary>

Todo va en `labs/fugas/`, con una pantalla de laboratorio en la ruta `/fugas` que monta y desmonta cada component.

**1 y 2. El *leak* y sus tres arreglos.** Las cuatro variantes comparten el *resource* y un `recargar()` con el `console.log` delator:

```ts
// labs/fugas/listas-gastos.ts
import { Component, DestroyRef, inject } from '@angular/core';
import { rxResource, takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { scan } from 'rxjs';
import { EventosGastos } from '../../features/gastos/services/eventos-gastos';
import { GastosApiFalsa } from '../../features/gastos/services/gastos-api-falsa';

/** Base común: el recurso de gastos y un método recargar() que los tests espían. */
abstract class ListaGastosBase {
  protected readonly eventos = inject(EventosGastos);
  private readonly api = inject(GastosApiFalsa);
  readonly gastos = rxResource({ stream: () => this.api.listar(), defaultValue: [] });

  recargar(): void {
    console.log(`[${this.constructor.name}] recargar`); // ejercicio 1: el console.log delator
    this.gastos.reload();
  }
}

/** ❌ FUGA: cada instancia deja un suscriptor vivo en el Subject del servicio raíz. */
@Component({ selector: 'app-lista-gastos-fuga', templateUrl: './lista-gastos.html' })
export class ListaGastosFuga extends ListaGastosBase {
  constructor() {
    super();
    this.eventos.guardado$.subscribe(() => this.recargar());
  }
}

/** ✅ Arreglo 1: takeUntilDestroyed (el último del pipe). */
@Component({ selector: 'app-lista-gastos-tud', templateUrl: './lista-gastos.html' })
export class ListaGastosTud extends ListaGastosBase {
  constructor() {
    super();
    this.eventos.guardado$.pipe(takeUntilDestroyed()).subscribe(() => this.recargar());
  }
}

/** ✅ Arreglo 2: DestroyRef + unsubscribe (útil fuera del constructor). */
@Component({ selector: 'app-lista-gastos-destroyref', templateUrl: './lista-gastos.html' })
export class ListaGastosDestroyRef extends ListaGastosBase {
  constructor() {
    super();
    const sub = this.eventos.guardado$.subscribe(() => this.recargar());
    inject(DestroyRef).onDestroy(() => sub.unsubscribe());
  }
}

/**
 * ✅ Arreglo 3: toSignal. Aplica cuando lo que quieres es PINTAR algo derivado del flujo
 * (aquí, cuántos gastos se han guardado desde que abriste la pantalla). Para EJECUTAR una
 * acción (recargar) no aplica: eso es un subscribe con takeUntilDestroyed.
 */
@Component({
  selector: 'app-contador-guardados',
  templateUrl: './contador-guardados.html',
})
export class ContadorGuardados {
  protected readonly guardados = toSignal(
    inject(EventosGastos).guardado$.pipe(scan((n) => n + 1, 0)),
    { initialValue: 0 },
  );
}
```

```html
<!-- labs/fugas/lista-gastos.html -->
<ul>
  @for (g of gastos.value(); track g.id) {
    <li>{{ g.concepto }}</li>
  }
</ul>
```

```html
<!-- labs/fugas/contador-guardados.html -->
<p>{{ guardados() }} gastos guardados</p>
```

**3. *Timer* y `window:resize`:**

```ts
// labs/fugas/reloj.ts
import { Component, DestroyRef, inject, signal } from '@angular/core';

/** Ejercicio 3: setInterval + resize de window, ambos limpiados. */
@Component({
  selector: 'app-reloj',
  host: { '(window:resize)': 'medir()' }, // Angular lo quita solo
  templateUrl: './reloj.html',
})
export class Reloj {
  readonly segundos = signal(0);
  readonly ancho = signal(window.innerWidth);

  constructor() {
    const id = setInterval(() => this.segundos.update((s) => s + 1), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(id));
  }

  /** Lee window directamente: $event.target es un EventTarget, sin innerWidth. */
  protected medir(): void {
    this.ancho.set(window.innerWidth);
  }
}
```

```html
<!-- labs/fugas/reloj.html -->
<p>{{ segundos() }} s · {{ ancho() }} px</p>
```

**4. Chart.js** (`npm i chart.js`):

```ts
// labs/fugas/grafico-gastos.ts
import {
  afterNextRender,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  input,
  viewChild,
} from '@angular/core';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

/** Ejercicio 4: Chart.js no conoce el ciclo de vida de Angular → destroy() a mano. */
@Component({
  selector: 'app-grafico-gastos',
  templateUrl: './grafico-gastos.html',
})
export class GraficoGastos {
  /** Solo para el laboratorio: con false se "olvida" el destroy() y se ve la fuga. */
  readonly destruir = input(true);
  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private grafico?: Chart;

  constructor() {
    afterNextRender(() => {
      this.grafico = new Chart(this.lienzo().nativeElement, {
        type: 'bar',
        data: {
          labels: ['Súper', 'Ocio', 'Casa'],
          datasets: [{ label: 'Gastos (€)', data: [320, 85, 640] }],
        },
        options: { responsive: true, maintainAspectRatio: false },
      });
    });
    inject(DestroyRef).onDestroy(() => {
      if (this.destruir()) this.grafico?.destroy();
    });
  }
}
```

```html
<!-- labs/fugas/grafico-gastos.html -->
<div style="height: 200px"><canvas #lienzo></canvas></div>
```

```ts
// labs/fugas/lab-fugas.ts
import { Component, inject, signal } from '@angular/core';
import { EventosGastos } from '../../features/gastos/services/eventos-gastos';
import { GraficoGastos } from './grafico-gastos';
import { ListaGastosFuga, ListaGastosTud } from './listas-gastos';
import { Reloj } from './reloj';

/** Pantalla de laboratorio (/fugas): monta y desmonta componentes para medir con DevTools. */
@Component({
  selector: 'app-lab-fugas',
  imports: [ListaGastosFuga, ListaGastosTud, GraficoGastos, Reloj],
  templateUrl: './lab-fugas.html',
})
export class LabFugas {
  private readonly eventos = inject(EventosGastos);
  readonly fuga = signal(false);
  readonly tud = signal(false);
  readonly grafico = signal(false);
  readonly graficoSin = signal(false);

  guardar(): void {
    this.eventos.notificarGuardado({ id: Date.now(), concepto: 'demo' });
  }
}
```

```html
<!-- labs/fugas/lab-fugas.html -->
<h2>Laboratorio de fugas</h2>
<button id="alternar-fuga" type="button" (click)="fuga.set(!fuga())">Lista con fuga</button>
<button id="alternar-tud" type="button" (click)="tud.set(!tud())">Lista arreglada</button>
<button id="alternar-grafico" type="button" (click)="grafico.set(!grafico())">Gráfico</button>
<button id="alternar-grafico-sin" type="button" (click)="graficoSin.set(!graficoSin())">
  Gráfico sin destroy()
</button>
<button id="guardar" type="button" (click)="guardar()">Simular gasto guardado</button>
@if (fuga()) {
  <app-lista-gastos-fuga />
}
@if (tud()) {
  <app-lista-gastos-tud />
}
@if (grafico()) {
  <app-grafico-gastos />
  <app-reloj />
}
@if (graficoSin()) {
  <app-grafico-gastos [destruir]="false" />
}
```

```ts
// app.routes.ts
{ path: 'fugas', loadComponent: () => import('./labs/fugas/lab-fugas').then((m) => m.LabFugas) },
```

**5. Los tests**, incluido el de "entrar y salir", el del orden de `takeUntilDestroyed` y el del reloj con *fake timers*:

```ts
// labs/fugas/fugas.spec.ts
import { Component, Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { interval, Subject, switchMap } from 'rxjs';
import { EventosGastos } from '../../features/gastos/services/eventos-gastos';
import {
  ContadorGuardados,
  ListaGastosDestroyRef,
  ListaGastosFuga,
  ListaGastosTud,
} from './listas-gastos';
import { Reloj } from './reloj';

/** Ejercicio 5: entrar y salir N veces y contar cuántas veces se ejecuta recargar(). */
function entrarYSalir(clase: Type<{ recargar(): void }>, veces: number) {
  // espiamos el PROTOTIPO: cuenta las llamadas de TODAS las instancias, vivas o muertas
  const recargar = vi.spyOn(clase.prototype, 'recargar').mockImplementation(() => {});
  for (let i = 0; i < veces; i++) TestBed.createComponent(clase).destroy();
  const viva = TestBed.createComponent(clase);
  TestBed.inject(EventosGastos).notificarGuardado({ id: 1, concepto: 'x' });
  viva.destroy();
  return recargar.mock.calls.length;
}

describe('Fugas: entrar y salir 5 veces y guardar un gasto', () => {
  it('❌ con fuga: recargar() se ejecuta 6 veces (5 en componentes muertos)', () => {
    expect(entrarYSalir(ListaGastosFuga, 5)).toBe(6);
  });
  it('✅ takeUntilDestroyed: 1', () => {
    expect(entrarYSalir(ListaGastosTud, 5)).toBe(1);
  });
  it('✅ DestroyRef + unsubscribe: 1', () => {
    expect(entrarYSalir(ListaGastosDestroyRef, 5)).toBe(1);
  });
  it('✅ toSignal para pintar lo derivado del flujo', async () => {
    const f = TestBed.createComponent(ContadorGuardados);
    const eventos = TestBed.inject(EventosGastos);
    eventos.notificarGuardado({ id: 1, concepto: 'a' });
    eventos.notificarGuardado({ id: 2, concepto: 'b' });
    await f.whenStable();
    expect((f.nativeElement as HTMLElement).textContent).toBe('2 gastos guardados');
  });
});

describe('takeUntilDestroyed debe ir el último', () => {
  @Component({ template: '' })
  class MalOrden {
    readonly fuente = new Subject<void>();
    readonly recibidos: number[] = [];
    constructor() {
      this.fuente
        .pipe(
          takeUntilDestroyed(), // ❌ antes del switchMap
          switchMap(() => interval(10)),
        )
        .subscribe((n) => this.recibidos.push(n));
    }
  }

  it('si va antes de switchMap, el interno sigue vivo tras destruir', async () => {
    const f = TestBed.createComponent(MalOrden);
    f.componentInstance.fuente.next();
    f.destroy();
    await new Promise((r) => setTimeout(r, 55));
    expect(f.componentInstance.recibidos.length).toBeGreaterThan(2); // ¡sigue recibiendo!
  });
});

describe('Ejercicio 3: Reloj', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('limpia el setInterval y el listener de resize al destruirse', async () => {
    const f = TestBed.createComponent(Reloj);
    vi.advanceTimersByTime(3000);
    expect(f.componentInstance.segundos()).toBe(3);
    Object.defineProperty(window, 'innerWidth', { value: 456, configurable: true });
    window.dispatchEvent(new Event('resize'));
    expect(f.componentInstance.ancho()).toBe(456); // el listener funciona mientras vive

    f.destroy();
    const ancho = f.componentInstance.ancho();
    Object.defineProperty(window, 'innerWidth', { value: 123, configurable: true });
    window.dispatchEvent(new Event('resize'));
    vi.advanceTimersByTime(5000);
    expect(f.componentInstance.segundos()).toBe(3); // el intervalo ya no corre
    expect(f.componentInstance.ancho()).toBe(ancho); // el listener ya no está
    expect(vi.getTimerCount()).toBe(0); // ningún temporizador pendiente
  });
});
```

```bash
ng test --watch=false     # 26 archivos, 73 tests
```

**Medición en el navegador.** Con `ng serve` (modo desarrollo, nombres de clase legibles) abre `/fugas`. Entra y sal 10 veces de cada component, pulsa "Simular gasto guardado" y mira la consola: con la lista con *leak* salen **11** `[ListaGastosFuga] recargar` y con la arreglada, **0**. En *Memory*, la comparación de *snapshots* muestra 11 `ListaGastosFuga` vivas. En *Performance monitor*, con el gráfico sin `destroy()` los *JS event listeners* suben con cada entrada y salida, y con `destroy()` vuelven a su nivel.

Para no depender de clics a mano, este script hace lo mismo con Playwright y el protocolo de DevTools. `Runtime.queryObjects` cuenta las instancias vivas de una clase y `Performance.getMetrics` da los mismos números que el *Performance monitor*:

```python
# scripts/medir-fugas.py
"""Mide fugas en /fugas con Chrome DevTools Protocol. Requiere `ng serve --port 4248` y `pip install playwright`."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    logs = []
    pg.on("console", lambda m: logs.append(m.text))
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("Performance.enable")

    def metricas():
        cdp.send("HeapProfiler.collectGarbage")
        m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
        return int(m["JSEventListeners"]), int(m["Nodes"])

    def vivos(var):
        cdp.send("HeapProfiler.collectGarbage")
        proto = cdp.send("Runtime.evaluate", {"expression": f"window.{var}"})["result"]["objectId"]
        arr = cdp.send("Runtime.queryObjects", {"prototypeObjectId": proto})["objects"]["objectId"]
        return cdp.send("Runtime.callFunctionOn", {"objectId": arr, "functionDeclaration": "function(){return this.length}", "returnByValue": True})["result"]["value"]

    pg.goto("http://localhost:4248/fugas")
    pg.wait_for_selector("#alternar-fuga")

    for boton, sel, var in [("#alternar-fuga", "app-lista-gastos-fuga", "__pFuga"),
                            ("#alternar-tud", "app-lista-gastos-tud", "__pTud"),
                            ("#alternar-grafico", "app-grafico-gastos", "__pGraf")]:
        pg.click(boton); pg.wait_for_selector(sel)
        pg.evaluate(f"window.{var} = Object.getPrototypeOf(ng.getComponent(document.querySelector('{sel}')))")
        if var == "__pGraf":
            pg.wait_for_timeout(100)
            pg.evaluate("window.__pChart = Object.getPrototypeOf(ng.getComponent(document.querySelector('app-grafico-gastos')).grafico)")
        pg.click(boton); pg.wait_for_selector(sel, state="detached")

    for boton, var, nombre in [("#alternar-fuga", "__pFuga", "ListaGastosFuga"), ("#alternar-tud", "__pTud", "ListaGastosTud")]:
        for _ in range(10):
            pg.click(boton); pg.wait_for_timeout(30); pg.click(boton); pg.wait_for_timeout(30)
        logs.clear()
        pg.click("#guardar"); pg.wait_for_timeout(200)
        print(f"{nombre}: instancias vivas tras 11 entradas/salidas = {vivos(var)}; logs al guardar = {sum(nombre in l for l in logs)}")

    for boton, nombre in [("#alternar-grafico", "con destroy()"), ("#alternar-grafico-sin", "SIN destroy()")]:
        antes = metricas()
        for _ in range(10):
            pg.click(boton); pg.wait_for_timeout(80); pg.click(boton); pg.wait_for_timeout(30)
        pg.wait_for_timeout(300)
        despues = metricas()
        print(f"  objetos Chart vivos: {vivos('__pChart')}")
        print(f"Gráfico {nombre}: listeners {antes[0]} → {despues[0]}, nodos DOM {antes[1]} → {despues[1]}")
    print("Instancias de GraficoGastos vivas:", vivos("__pGraf"))
    b.close()
```

> 🔎 **Salida real** (Chromium, Angular 22.2, Chart.js 4.5):
>
> ```
> ListaGastosFuga: instancias vivas tras 11 entradas/salidas = 11; logs al guardar = 11
> ListaGastosTud: instancias vivas tras 11 entradas/salidas = 1; logs al guardar = 0
>   objetos Chart vivos: 1
> Gráfico con destroy(): listeners 44 → 44, nodos DOM 172 → 172
>   objetos Chart vivos: 11
> Gráfico SIN destroy(): listeners 44 → 94, nodos DOM 172 → 204
> ```
>
> Fíjate en que el arreglado deja **1** instancia, no 0. Algo (muy probablemente las referencias de depuración del modo desarrollo) retiene la última. Lo que delata un *leak* no es que quede una, sino que el número **crezca** con cada entrada y salida.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Por qué los *memory leaks* son más graves en una SPA que en una web tradicional?
2. ¿Qué Observables hay que cancelar y cuáles completan solos?
3. ¿Qué hace `takeUntilDestroyed` y por qué debe ir al final del `pipe`?
4. Nombra cuatro causas de *memory leaks* que no son *subscriptions* de RxJS.
5. ¿Cómo localizarías un *memory leak* con Chrome DevTools?
6. ¿Qué limpia Angular automáticamente al destruir un component?
