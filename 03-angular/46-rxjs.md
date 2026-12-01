# 46 · RxJS a fondo

> **Objetivo:** dominar RxJS lo suficiente para trabajar con soltura en Angular: qué es un `Observable` y cómo funciona por dentro, *cold* frente a *hot*, **`Subject`, `BehaviorSubject`, `ReplaySubject` y `AsyncSubject` (y cuándo usar cada uno)**, los *operators* que de verdad se usan (con especial atención a `switchMap`/`mergeMap`/`concatMap`/`exhaustMap`), combinar *streams*, compartir resultados (*multicasting*) y el *error handling*.
>
> **Documentación oficial:** [RxJS](https://rxjs.dev/guide/overview) · [Observable](https://rxjs.dev/guide/observable) · [Subject](https://rxjs.dev/guide/subject) · [Operators](https://rxjs.dev/guide/operators) · [Operator decision tree](https://rxjs.dev/operator-decision-tree) · [RxJS en Angular](https://angular.dev/ecosystem/rxjs-interop)
>
> Versión: **RxJS 7.8** (la que instala Angular 22).

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos y no hace falta saber nada de RxJS: el resto del módulo es el detalle de lo que verás aquí.

### El problema, con un ejemplo que ya conoces

Un buscador. Escribes "dune" y, para que los resultados salgan mientras escribes, la app hace una *request* al servidor en cada tecla. Pasan tres cosas que no esperabas:

1. **Demasiadas *requests*.** Cuatro letras, cuatro *requests*. Solo te interesaba la última.
2. ***Responses* desordenadas.** Buscar "dun" (muchos resultados) tarda más que buscar "dune". La *response* de "dun" llega **la última** y pisa a la buena: escribes "dune" y ves los resultados de "dun". Es una *race condition*.
3. **Nadie cancela nada.** Si cambias de página a mitad de la búsqueda, la *response* llega igual y tu código intenta pintar en una página que ya no existe.

Con `fetch` y `Promise`, cada problema se arregla a mano: un *timer* para esperar a que dejes de escribir, una variable para saber cuál fue la última búsqueda, un `AbortController` para cancelar… y se repite en cada pantalla. **RxJS es una librería de *reactive programming*: trabaja con *streams*, cosas que pasan a lo largo del tiempo** (clics, teclas, *responses* del servidor, mensajes del WebSocket). Esos tres arreglos son tres palabras: `debounceTime`, `switchMap` y `unsubscribe`.

### La idea en una imagen: un *pipeline*

![Una búsqueda como pipeline de operators](img/46-tuberia.svg)

- Un **Observable** es un *stream*: un tubo por el que **van pasando valores con el tiempo** (las teclas).
- Cada **operator** (`map`, `filter`, `debounceTime`…) es un tramo que transforma, filtra o retiene lo que pasa. Se encadenan con **`pipe()`**, y el conjunto es el *pipeline*.
- **`subscribe()`** abre el grifo y te devuelve una **Subscription**. Hasta entonces **no pasa nada**: un Observable es ***lazy***.
- **`unsubscribe()`** lo cierra. Si no lo cierras, el agua sigue corriendo aunque te hayas ido de la página: un ***memory leak*** (módulo 48).

¿Y en qué se diferencia de una `Promise` o de un *signal*?

| | `Promise` | Observable | *Signal* |
|---|---|---|---|
| Es como… | Un pedido a domicilio: **llega una vez** | Una suscripción a una revista: **llegan muchos números**, hasta que te das de baja | El marcador de un partido: **siempre tiene un valor**, el de ahora |
| Cuántos valores | Uno | 0, 1 o infinitos | Siempre uno (el actual) |
| Cuándo empieza | *Eager*: nada más crearla | *Lazy*: al hacer `subscribe()` | Ya tiene valor |
| ¿Se puede cancelar? | No | **Sí** (`unsubscribe()`) | No hace falta |
| En Angular, para… | Poco (algún `await` suelto) | ***Events***: búsquedas, WebSocket, *retries* | ***State*** que pinta el *template* |

La regla práctica de Angular 22: ***signals* para el *state* que muestra la pantalla; RxJS para coordinar *events* asíncronos.** El módulo 47 une los dos (*RxJS interop*).

### Pruébalo: el problema y su solución en 25 líneas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/46-rxjs/` (la crea el primer comando), fuera de la biblioteca y sin Angular. `npm init -y` le da su propio `package.json`, así que `rxjs` y `tsx` se quedan en su `node_modules/`. Crea ahí `buscador.ts` con el código de abajo y ejecútalo con `npx tsx` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/46-rxjs && cd ~/cursos/labs/46-rxjs
npm init -y && npm i rxjs@7.8 tsx
# crea buscador.ts con el código de abajo
npx tsx buscador.ts
```

```ts
// buscador.ts
import { Observable, of, delay, mergeMap, switchMap } from 'rxjs';

// Una API falsa: buscar "dun" tarda 600 ms; buscar "dune", solo 200 ms
function buscar(texto: string): Observable<string> {
  const tarda = texto === 'dun' ? 600 : 200;
  return of(`resultados de "${texto}"`).pipe(delay(tarda));
}

// El usuario escribe "dun" y, 100 ms después, "dune"
function teclear(): Observable<string> {
  return new Observable<string>((s) => {
    s.next('dun');
    setTimeout(() => s.next('dune'), 100);
    setTimeout(() => s.complete(), 1000);
  });
}

// 1) mergeMap: lanza todas las búsquedas y pinta cada respuesta según llega
teclear()
  .pipe(mergeMap((texto) => buscar(texto)))
  .subscribe((r) => console.log('mergeMap  pinta', r));

// 2) switchMap: al llegar "dune", CANCELA la búsqueda de "dun"
setTimeout(() => {
  teclear()
    .pipe(switchMap((texto) => buscar(texto)))
    .subscribe((r) => console.log('switchMap pinta', r));
}, 1500);
```

```text
mergeMap  pinta resultados de "dune"
mergeMap  pinta resultados de "dun"      ← llega la última y se queda en pantalla: MAL
switchMap pinta resultados de "dune"     ← la de "dun" se canceló: BIEN
```

Lo que tienes que ver:

- `buscar()` **no busca nada** al llamarla: devuelve un Observable, una búsqueda *preparada*. Se ejecuta cuando alguien hace `subscribe()` (aquí, el operator).
- **La única diferencia entre los dos bloques es una palabra.** `mergeMap` deja correr todas las búsquedas a la vez; `switchMap` cancela la anterior cuando llega una nueva. Esa decisión es el 80 % de usar bien RxJS.
- Juega con ello: cambia `600` por `100` y verás que con `mergeMap` el *bug* **desaparece**. Por eso esta *race condition* pasa las pruebas en tu máquina (red rápida) y aparece en producción (red lenta).

### La pregunta del millón: ¿qué *flattening operator* uso?

Cuando cada valor lanza otra operación asíncrona (cada tecla, una *request*; cada clic, un guardado), tienes un Observable que produce Observables: un ***higher-order Observable***, que hay que "aplanar" (*flatten*). La decisión es **qué pasa si llega un valor nuevo y la operación anterior no ha terminado**. Hay cuatro respuestas, y cada una es un operator:

![switchMap, mergeMap, concatMap y exhaustMap con los mismos tres clics](img/46-aplanar.svg)

Piénsalo como un camarero al que le llegan pedidos:

| Si llega un pedido nuevo con otro en marcha… | Operator | En una app |
|---|---|---|
| "Olvida el anterior, haz este" | **`switchMap`** | Buscador, *autocomplete*, ver el detalle de lo seleccionado: **solo importa lo último** |
| "Hazlos todos a la vez" | **`mergeMap`** | Subir cinco fotos, borrar varios elementos: **son independientes** (*concurrency*) |
| "Ponlo en la cola" | **`concatMap`** | *Autosave* de un documento: **el orden importa** |
| "Estoy ocupado: no te oigo hasta que acabe" | **`exhaustMap`** | Botón "Guardar" con doble clic, *login*: **evitar repetir** |

Si dudas, hazte las preguntas en este orden: ¿solo importa la última? `switchMap`. ¿Hay que evitar repetirla? `exhaustMap`. ¿Importa el orden? `concatMap`. ¿Ninguna de las anteriores? `mergeMap`.

### Los `Subject`, sin lío

Un Observable normal **produce** sus valores (una *request*, un *timer*). Un `Subject` es un Observable en el que **tú empujas los valores desde fuera** con `.next(valor)`: el puente entre tu código ("el usuario ha escrito algo") y RxJS. Es ***hot*** (emite haya o no alguien escuchando, §3) y ***multicast*** (todos sus *subscribers* reciben lo mismo). Hay cuatro tipos, y solo se diferencian en **qué recibe el *subscriber* que llega tarde** (*late subscriber*):

![Qué recibe un late subscriber en cada tipo de Subject](img/46-subjects.svg)

- **`Subject`** es una radio en directo: si la enciendes tarde, te has perdido lo anterior.
- **`BehaviorSubject`** es el marcador del partido: al encender la tele ves el resultado actual al instante. Por eso necesita un *initial value*.
- **`ReplaySubject(n)`** es la radio con los últimos n minutos grabados: al llegar te ponen al día (*replay*).
- **`AsyncSubject`** es el resultado final en el periódico del día siguiente: solo el último valor, y solo cuando el partido ha terminado (`complete()`).

En código nuevo de Angular, el `BehaviorSubject` (para *state*) lo sustituye casi siempre un *signal*; lo seguirás viendo mucho en proyectos existentes. El `Subject` a secas sigue siendo el más útil: así recibe Gastos lo que escribes en el buscador.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `subscribe()` (o el `async` *pipe*, o `toSignal()`) | Arranca el *pipeline* | No pasa nada, y ningún error te avisa |
| `takeUntilDestroyed()` | Hace `unsubscribe()` al destruirse el *component* | La búsqueda sigue viva en una página cerrada: *memory leak* (módulo 48) |
| `debounceTime(300)` | Espera a que dejes de escribir | Una *request* por tecla |
| `distinctUntilChanged()` | Ignora un valor igual al anterior | Escribes "dune", borras la "e" y la vuelves a poner: se repite la misma búsqueda |
| `switchMap` | Solo la última búsqueda pinta | *Race condition*: resultados viejos que pisan a los nuevos |
| `catchError` **dentro** del `switchMap` | Un error de red no mata el buscador | Tras el primer error, el Observable termina y el buscador deja de funcionar para siempre (§10) |
| `shareReplay` | Varios *subscribers*, una sola *request* | Dos *components* piden lo mismo: dos *requests* (Observable *cold*, §3) |
| `asObservable()` | Fuera del *service* solo se puede escuchar | Cualquier *component* puede hacer `next()` en tu `Subject` |

### Dónde lo verás en Gastos

- **El buscador de movimientos** (`filtros-movimientos.ts`, módulo 80): un `Subject` recibe cada tecla y pasa por `debounceTime(300)`, `distinctUntilChanged()` y `takeUntilDestroyed()`. Es el *pipeline* de la imagen.
- **El *refresh* del token** (`auth-store.ts`, módulo 80): si cinco *requests* descubren a la vez que el *access token* ha caducado, `shareReplay` hace que se pida **un solo** token nuevo y las cinco esperen a ese.
- **El tiempo real** (`tiempo-real.ts`, módulo 81): `switchMap` sobre "¿hay sesión?" abre el WebSocket al entrar y lo cierra al salir; `retry` reconecta con *exponential backoff* (esperas cada vez más largas); `share` hace que todos los *components* usen **un solo** socket.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Escribes <code>http.get('/api/gastos')</code> y no haces <code>subscribe()</code>. ¿Cuántas <i>requests</i> salen?</summary>

Ninguna: un Observable es *lazy*. Y si haces `subscribe()` dos veces, salen **dos**: el de `HttpClient` es *cold* (§3).
</details>

<details>
<summary>2. Botón "Pagar". El usuario hace doble clic. ¿Qué operator?</summary>

`exhaustMap`: mientras el primer pago está en curso, ignora los demás clics. Con `switchMap` cancelarías el primero (¡y quizá ya se cobró en el servidor!); con `mergeMap`, pagaría dos veces.
</details>

<details>
<summary>3. El usuario sube 10 tickets. ¿Qué operator?</summary>

`mergeMap`, limitando la *concurrency*: `mergeMap(f => subir(f), 3)`. Son independientes; no tiene sentido esperar a uno para empezar el siguiente ni cancelar ninguno.
</details>

<details>
<summary>4. ¿Qué necesita un <code>BehaviorSubject</code> que no necesita un <code>Subject</code>? ¿Por qué?</summary>

Un *initial value*. Su promesa es "al hacer `subscribe()`, recibes el valor actual al momento", así que desde el principio tiene que haber uno.
</details>

> **Ahora sí, el detalle.** Las secciones siguientes son las mismas piezas con más precisión: el contrato de un Observable (§2), *cold* frente a *hot* (§3), los cuatro `Subject` con código (§4), los operators (§5-8), compartir con `share`/`shareReplay` (§9) y el *error handling* (§10). Si en algún momento te pierdes, vuelve a las tres imágenes de arriba.

---

## 1. Por qué RxJS si ya hay signals

| | Signals | RxJS |
|---|---|---|
| Modela | ***State***: un valor que existe ahora y cambia | ***Events* en el tiempo**: cosas que ocurren (clics, teclas, mensajes, *responses*) |
| Siempre tiene valor | Sí | No |
| Asíncrono | No (síncrono) | Sí |
| Cancelación, *retries*, *debounce*, *race conditions* | No | **Sí: es su punto fuerte** |

En Angular 22: **signals para el *state* y el template; RxJS para coordinar *events* asíncronos** (búsqueda con *debounce*, WebSockets, *retries*, cancelar *requests* anteriores). `HttpClient` devuelve Observables, el *router* expone *events* como Observables y muchas librerías también. El módulo 47 une ambos mundos.

## 2. `Observable` por dentro

Un `Observable` es una **función que, cuando alguien hace `subscribe()`, empieza a producir valores** y los entrega a un `Observer` (`next`, `error`, `complete`). Devuelve una forma de **cancelar**.

```ts
import { Observable } from 'rxjs';

const cadaSegundo$ = new Observable<number>((suscriptor) => {
  console.log('▶ alguien se suscribe');
  let n = 0;
  const id = setInterval(() => suscriptor.next(n++), 1000);
  return () => {                                   // lógica de cancelación (teardown)
    console.log('⏹ cancelado');
    clearInterval(id);
  };
});

const sub = cadaSegundo$.subscribe({
  next: (v) => console.log(v),
  error: (e) => console.error(e),
  complete: () => console.log('fin'),
});
setTimeout(() => sub.unsubscribe(), 3500);         // 0, 1, 2 y ⏹ cancelado
```

Reglas (el "contrato"):

- ***Lazy***: no hace nada hasta que alguien hace `subscribe()`.
- Emite **0..n** `next`, y como mucho **un** `error` **o** un `complete`; después, nada.
- Cada `subscribe` ejecuta la función **de nuevo** (sección 3).
- **Hay que cancelar** los que no terminan solos, o tendrás *memory leaks* (módulo 48).

Convención: el sufijo `$` indica que una variable es un Observable.

## 3. *Cold* y *hot*

| | *Cold* (frío) | *Hot* (caliente) |
|---|---|---|
| *Producer* | Se crea **por cada *subscriber*** | **Existe** independientemente de los *subscribers* |
| Cada *subscriber* recibe | Toda la secuencia desde el principio | Lo que se emita **a partir de** que hace `subscribe()` |
| Ejemplos | `HttpClient.get()`, `of()`, `interval()`, `timer()` | *DOM events* (`fromEvent`), un WebSocket compartido, un `Subject` |

```ts
const libros$ = this.http.get<Libro[]>('/api/v1/libros/');   // cold
libros$.subscribe(...);
libros$.subscribe(...);       // ⚠️ DOS peticiones HTTP
```

Para que varios *subscribers* compartan **una** ejecución: `share`/`shareReplay` (sección 9), o un `Subject`.

## 4. Los `Subject`: Observable + Observer a la vez

Un `Subject` es **hot** y **multicast**: tiene una lista de *subscribers* y, cuando llamas a `next(v)`, se lo envía a todos. Puedes emitir desde fuera (`subject.next(...)`) y hacer `subscribe()` (`subject.subscribe(...)`).

### `Subject`: solo lo que pase a partir de ahora

```ts
const eventos = new Subject<string>();

eventos.next('a');                                   // nadie escucha: se pierde
eventos.subscribe((v) => console.log('A recibe', v));
eventos.next('b');                                   // A recibe b
eventos.subscribe((v) => console.log('B recibe', v));
eventos.next('c');                                   // A recibe c, B recibe c
```

**Úsalo para *events*** (algo que *ocurre*): "se ha guardado un gasto", "el usuario ha cerrado sesión", "llegó un mensaje del WebSocket". No tiene valor actual.

### `BehaviorSubject`: tiene un valor actual (y lo da al hacer `subscribe()`)

```ts
const usuario = new BehaviorSubject<Usuario | null>(null);   // ⚠️ valor inicial obligatorio

usuario.subscribe((u) => console.log('A', u));     // A null   ← recibe el valor actual al instante
usuario.next({ nombre: 'Ana' });                   // A {nombre: 'Ana'}
usuario.subscribe((u) => console.log('B', u));     // B {nombre: 'Ana'}  ← el último, al instante
usuario.getValue();                                // {nombre: 'Ana'}  (lectura síncrona)
```

**Úsalo para *state*** (algo que *es*): el usuario autenticado, los filtros actuales, el carrito. Era la base de los *services* de *state* antes de los signals; hoy, en código nuevo, **un signal cubre este caso** de forma más simple (módulo 54). Lo seguirás viendo muchísimo en proyectos existentes.

### `ReplaySubject`: reenvía los últimos N valores

```ts
const ultimos = new ReplaySubject<Notificacion>(3);          // guarda los 3 últimos
// también: new ReplaySubject<T>(n, ventanaMs) → solo los de los últimos ventanaMs

ultimos.next(n1); ultimos.next(n2); ultimos.next(n3); ultimos.next(n4);
ultimos.subscribe((n) => console.log(n));                    // n2, n3, n4  ← el historial
```

Útil cuando un *late subscriber* (suscriptor tardío) necesita **historial**: las últimas notificaciones, un *log*. `ReplaySubject(1)` se parece a `BehaviorSubject` pero **sin *initial value*** (el primer *subscriber* no recibe nada hasta el primer `next`) y sin `getValue()`.

### `AsyncSubject`: solo el último valor, y solo al completar

```ts
const resultado = new AsyncSubject<number>();
resultado.subscribe((v) => console.log('A', v));
resultado.next(1); resultado.next(2); resultado.next(3);     // nada todavía
resultado.complete();                                         // A 3
resultado.subscribe((v) => console.log('B', v));             // B 3 (al instante, ya completado)
```

Se comporta como una `Promise` (un único resultado final). Raro en Angular: casi siempre un `Observable` que completa o una `Promise` lo resuelven.

### Resumen

| | *Initial value* | Al hacer `subscribe()` recibe | Lectura síncrona | Uso típico |
|---|---|---|---|---|
| `Subject` | No | Nada (solo lo futuro) | No | ***Events***: "algo ha pasado" |
| `BehaviorSubject` | **Sí** | El **valor actual** | `getValue()` | ***State*** actual (hoy, mejor un signal) |
| `ReplaySubject(n)` | No | Los **últimos n** | No | Historial para *late subscribers* |
| `AsyncSubject` | No | El **último**, solo cuando completa | No | Resultado único final (raro) |

> 🔎 Todos los ejemplos de esta sección (y el de `mergeMap` frente a `switchMap` con *responses* desordenadas, `retry` con espera y `shareReplay` con y sin `refCount`) se han ejecutado con RxJS 7.8 y dan exactamente las salidas indicadas.

### Buenas prácticas con Subjects

```ts
@Service()
export class EventosGastos {
  private readonly _guardado = new Subject<Gasto>();
  readonly guardado$ = this._guardado.asObservable();      // fuera solo se puede escuchar

  notificarGuardado(g: Gasto) {
    this._guardado.next(g);
  }
}
```

- **Privado + `asObservable()`**: nadie de fuera puede emitir ni completarlo.
- No conviertas todo en Subjects: si puedes expresar algo como transformación de otro Observable (con *operators*), hazlo; los Subjects son el "último recurso imperativo".
- Un Subject que nadie completa vive lo que viva su *service*; sus *subscribers* deben cancelar (módulo 48).

## 5. Crear Observables

```ts
of(1, 2, 3);                                  // emite y completa
from([1, 2, 3]); from(promesa);               // desde array, Promise, iterable
fromEvent<KeyboardEvent>(document, 'keydown');
interval(1000); timer(2000); timer(0, 5000);  // temporizadores
EMPTY; NEVER; throwError(() => new Error('x'));
defer(() => from(fetch(url)));                // crea el Observable en el momento de suscribirse
```

`from(fetch(url))` lanza la *request* **al escribir esa línea**, porque `fetch` es *eager* (devuelve una *promise* que ya está en marcha). `defer` la retrasa hasta el `subscribe()` y la repite en cada *subscription*: convierte algo *eager* en un Observable *cold*. Por eso las APIs falsas de la solución lo usan.

## 6. *Operators* esenciales

Los *operators* se encadenan con `pipe()` y devuelven **un Observable nuevo** (no modifican el original). Un *operator* es solo una función que recibe un Observable y devuelve otro, así que puedes escribir los tuyos agrupando varios: `const limpiar = (o$: Observable<string>) => o$.pipe(map((t) => t.trim()), distinctUntilChanged());` y usarlo como `pipe(limpiar)`.

```ts
this.busqueda$.pipe(
  map((t) => t.trim()),
  debounceTime(300),                  // espera 300 ms sin cambios
  distinctUntilChanged(),             // ignora si es igual al anterior
  switchMap((t) => (t.length < 2 ? of([]) : this.api.buscar(t))),   // con menos de 2 letras, lista vacía
);
```

Con menos de dos letras se emite una lista vacía en vez de filtrar: con `filter(t => t.length >= 2)`, al borrar hasta una letra se quedarían en pantalla los resultados anteriores. `filter` sirve para descartar valores que no deben provocar nada, por ejemplo `teclas$.pipe(filter((e) => e.key === 'Enter'))`.

| Categoría | *Operators* |
|---|---|
| Transformar | `map`, `scan` (acumular, como `reduce` en el tiempo), `pairwise` (el anterior y el actual), `startWith` (un valor inicial) |
| Filtrar | `filter`, `take(n)`, `first()`, `takeWhile` (mientras se cumpla), `skip(n)` (salta los n primeros), `distinctUntilChanged`, `debounceTime`, `throttleTime`, `auditTime` |
| *Side effects* | `tap` (depurar, *logging*; sin cambiar el valor), `finalize` (al terminar o cancelar: quitar un *spinner*) |
| Tiempo | `delay`, `timeout` (error si no llega nada a tiempo), `debounceTime` |
| Terminar | `takeUntil(notificador$)`, `takeUntilDestroyed()` (módulo 48) |

Los tres de tiempo se confunden en las entrevistas. Con la misma entrada, `a` a los 0 ms, `b` a los 100, `c` a los 200 y `d` a los 900, y 300 ms (🔎 comprobado con el `TestScheduler` de RxJS 7.8):

| *Operator* | Emite | Qué hace | Para |
|---|---|---|---|
| `debounceTime(300)` | `c` (500), `d` (1200) | Espera 300 ms de silencio y emite el último | Buscadores |
| `throttleTime(300)` | `a` (0), `d` (900) | Deja pasar el primero y se cierra 300 ms | Clics, *scroll* |
| `auditTime(300)` | `c` (300), `d` (1200) | El primer valor abre una ventana de 300 ms; al cerrarla, emite el último | La posición del ratón |

## 7. *Flattening operators*: el corazón del asunto

Cuando cada valor dispara **otra operación asíncrona** (un término de búsqueda → una *request*), tienes un "Observable de Observables" (*higher-order Observable*) que hay que aplanar (*flatten*). **La diferencia está en qué hacen cuando llega un valor nuevo y la operación anterior no ha terminado:**

| *Operator* | Si llega un valor nuevo mientras la anterior sigue en curso… | Úsalo para |
|---|---|---|
| **`switchMap`** | **Cancela** la anterior y empieza la nueva | Búsquedas, *autocomplete*, cargar el detalle del elemento seleccionado: **solo importa la última** |
| **`mergeMap`** | Las ejecuta **todas en paralelo** | Operaciones independientes: subir varios archivos, borrar varios elementos |
| **`concatMap`** | **Encola**: espera a que termine la anterior | Operaciones que **deben ir en orden**: guardados sucesivos del mismo documento |
| **`exhaustMap`** | **Ignora** los nuevos mientras hay una en curso | Evitar dobles envíos: botón "Guardar", login, *refresh* del token |

```ts
// Autocompletar: si escribes "dun" y luego "dune", la petición de "dun" se cancela
termino$.pipe(debounceTime(300), distinctUntilChanged(), switchMap((t) => this.api.buscar(t)));

// Subir 5 tickets a la vez (máximo 3 simultáneos)
from(archivos).pipe(mergeMap((f) => this.api.subirTicket(f), 3));

// Autoguardado: cada cambio se guarda después del anterior, nunca en desorden
cambios$.pipe(debounceTime(1000), concatMap((datos) => this.api.guardar(datos)));

// Doble clic en "Guardar": solo se envía una vez
this.clicGuardar$.pipe(exhaustMap(() => this.api.guardar(this.form.value)));
```

> ⚠️ El error más común: `mergeMap` (o anidar `subscribe` dentro de `subscribe`) en una búsqueda. Las *responses* llegan **en cualquier orden**; si "dun" tarda más que "dune", la lista acaba mostrando los resultados de "dun". `switchMap` lo evita cancelando.

> 🚫 **Nunca anides `subscribe`.** Si dentro de un `subscribe` haces otro `subscribe`, necesitas un *flattening operator*.

## 8. Combinar *streams*

```ts
// Cada vez que cambia CUALQUIERA, emite la combinación de los últimos valores (todos deben haber emitido una vez)
combineLatest([filtros$, pagina$, orden$]).pipe(
  switchMap(([filtros, pagina, orden]) => this.api.listar({ ...filtros, pagina, orden })),
);

// Espera a que TODOS completen y emite los últimos valores juntos (como Promise.all)
forkJoin({ categorias: this.api.categorias(), cuentas: this.api.cuentas() })
  .subscribe(({ categorias, cuentas }) => ...);

// Mezcla varios flujos en uno (el que emita)
merge(guardado$, borrado$, importado$).pipe(map(() => 'refrescar'));

// Toma el valor más reciente de otro flujo SOLO cuando emite el principal
clicExportar$.pipe(withLatestFrom(filtros$), switchMap(([, filtros]) => this.api.exportar(filtros)));
```

Con las mismas entradas: `A` emite `a1` (0 ms) y `a2` (200) y completa a los 300; `B` emite `b1` (100) y completa a los 300 (🔎 comprobado con el `TestScheduler`):

| Función | Emite |
|---|---|
| `combineLatest([A, B])` | `[a1, b1]` (100), `[a2, b1]` (200) |
| `forkJoin([A, B])` | `[a2, b1]` (300, cuando completan los dos) |
| `merge(A, B)` | `a1` (0), `b1` (100), `a2` (200) |
| `A.pipe(withLatestFrom(B))` | `[a2, b1]` (200); `a1` se pierde porque `B` aún no había emitido |

`forkJoin` no emite nunca si alguno no completa (un `Subject`, un WebSocket).

## 9. Compartir: `share` y `shareReplay`

```ts
// Una sola petición aunque haya varios suscriptores, y los nuevos reciben el último valor
readonly categorias$ = this.http.get<Categoria[]>('/api/v1/categorias/').pipe(
  shareReplay({ bufferSize: 1, refCount: true }),
);
```

`refCount` es contar *subscribers*: con `refCount: true`, cuando el último se va, se cancela la *subscription* a la fuente (*source*). Las tres opciones, con una *request* de 50 ms (🔎 comprobado con RxJS 7.8):

| Caso | `shareReplay(1)` | `shareReplay({ bufferSize: 1, refCount: true })` | `share()` |
|---|---|---|---|
| Un segundo *subscriber* mientras la *request* está en curso | Comparten | Comparten | Comparten |
| Uno que llega cuando ya respondió | Recibe el valor guardado | Recibe el valor guardado | No hay nada guardado: lanza otra *request* |
| Todos se van con un `interval` o un WebSocket vivo | Sigue vivo: *memory leak* | Se cancela | Se cancela |

Para HTTP que completa, las dos de `shareReplay` sirven: es la base de la *cache* simple del módulo 52. `share()` es para volver *multicast* una fuente sin guardar el último valor (los *events* de un WebSocket, que no tiene sentido repetir).

## 10. Errores (*error handling*)

Un error **termina** el Observable. Si no lo manejas en el *stream*, un error en una búsqueda mata la búsqueda para siempre.

`catchError` **sustituye** el *stream* que ha fallado por el que tú devuelves. Fuera del `switchMap`, el que ha fallado es el *pipeline* entero: se cambia por `of([])`, que emite una lista vacía y **completa**. El `Subject` sigue aceptando `next()`, pero ya nadie le escucha. Dentro del `switchMap`, el que falla es solo el Observable interno de esa búsqueda, y el exterior ni se entera:

```ts
// ❌ el primer error HTTP termina el pipeline → la búsqueda deja de funcionar
termino$.pipe(switchMap((t) => this.api.buscar(t)), catchError(() => of([])));

// ✅ manejar el error DENTRO del switchMap: el flujo exterior sigue vivo
termino$.pipe(
  switchMap((t) =>
    this.api.buscar(t).pipe(
      catchError((err) => {
        this.notificaciones.error('No se pudo buscar');
        return of([]);                                      // valor de sustitución
      }),
    ),
  ),
);
```

*Retries*:

```ts
this.http.get(url).pipe(
  // intentos 1, 2 y 3 → esperas de 1 s, 2 s y 4 s: exponential backoff
  retry({ count: 3, delay: (error, intento) => timer(2 ** intento * 500), resetOnSuccess: true }),
);
```

Así reintenta **todo**. Reintenta solo lo que tiene sentido (errores de red, 502/503), no un 400 ni un 403: si la función de `delay` devuelve un error, `retry` deja de reintentar y lo propaga.

```ts
retry({
  count: 3,
  delay: (error, intento) =>
    error.status === 0 || error.status >= 502 ? timer(2 ** intento * 500) : throwError(() => error),
});
```

`resetOnSuccess: true` pone el contador a 0 cuando llega un valor: útil en *streams* largos, como un WebSocket que se cae de vez en cuando. Lo centralizaremos en un *interceptor* (módulo 51).

## 11. Depurar (*debugging*)

```ts
.pipe(tap({ next: (v) => console.log('→', v), error: (e) => console.error('✗', e), complete: () => console.log('✓') }))
```

Y el diagrama de canicas (*marble diagram*) de cada *operator* en rxjs.dev es la mejor forma de entenderlos. Para tests, el `TestScheduler` con *marble testing* (módulo 62).

---

## ❌ Errores típicos

- `subscribe` dentro de `subscribe`.
- `mergeMap` donde hacía falta `switchMap` (resultados desordenados).
- No cancelar *subscriptions* a *streams* infinitos (*memory leaks*, módulo 48).
- `catchError` en el *stream* exterior (mata la búsqueda tras el primer error).
- Hacer `subscribe()` dos veces a un HTTP sin `shareReplay` (dos *requests*).
- `shareReplay(1)` sin `refCount` sobre fuentes infinitas.
- Subjects públicos que cualquiera puede `next()`.
- `BehaviorSubject` para *state* nuevo cuando un signal es más simple.

---

## 🏋️ Ejercicio

1. Reproduce en un archivo `rxjs-lab.ts` (o en StackBlitz) los cuatro tipos de Subject con dos *subscribers* cada uno, y anota qué recibe cada uno.
2. Implementa el *autocomplete* de autores: *debounce* 300 ms, mínimo 2 letras, `distinctUntilChanged`, `switchMap` y error controlado dentro.
3. Simula con `delay` aleatorio que las *responses* llegan desordenadas y comprueba la diferencia entre `mergeMap` y `switchMap`.
4. Haz un botón "Guardar" que con doble clic solo envíe una *request* (`exhaustMap`).
5. Combina filtros, página y orden con `combineLatest` + `switchMap`.
6. Crea `EventosGastos` con un `Subject` privado y `asObservable()`, y haz que el listado se refresque cuando se guarda un gasto.
<details>
<summary>Solución</summary>

Como todavía no hay `HttpClient` (módulo 51), las "APIs" son *services* falsos (*fakes*) que devuelven Observables con `delay`. Los *operators* van en funciones aparte, en `shared/utils/flujos.ts` (funciones puras, sin dominio: las usan piezas de carpetas distintas). Así se prueban con *fake timers* sin montar components, y los components solo los conectan.

**1. Los cuatro Subjects.** Cada función devuelve lo que recibió cada *subscriber*:

```ts
// labs/rxjs-lab.ts
import { AsyncSubject, BehaviorSubject, ReplaySubject, Subject } from 'rxjs';

/** Ejercicio 1: cada función devuelve lo que recibió cada suscriptor, para verlo en un test. */
type Log = string[];

export function labSubject(): Log {
  const log: Log = [];
  const s = new Subject<string>();
  s.next('a'); // nadie escucha: se pierde
  s.subscribe((v) => log.push(`A ${v}`));
  s.next('b');
  s.subscribe((v) => log.push(`B ${v}`));
  s.next('c');
  return log;
}

export function labBehaviorSubject(): Log {
  const log: Log = [];
  const s = new BehaviorSubject<string>('inicial');
  s.subscribe((v) => log.push(`A ${v}`)); // recibe el valor actual al instante
  s.next('b');
  s.subscribe((v) => log.push(`B ${v}`)); // recibe 'b' al instante
  s.next('c');
  log.push(`getValue ${s.getValue()}`);
  return log;
}

export function labReplaySubject(): Log {
  const log: Log = [];
  const s = new ReplaySubject<number>(2);
  s.next(1);
  s.subscribe((v) => log.push(`A ${v}`)); // A 1 (historial)
  s.next(2);
  s.next(3);
  s.subscribe((v) => log.push(`B ${v}`)); // B 2, B 3 (los 2 últimos)
  return log;
}

export function labAsyncSubject(): Log {
  const log: Log = [];
  const s = new AsyncSubject<number>();
  s.subscribe((v) => log.push(`A ${v}`));
  s.next(1);
  s.next(2);
  log.push('(sin completar: nada)');
  s.complete(); // A 2
  s.subscribe((v) => log.push(`B ${v}`)); // B 2 al instante
  return log;
}
```

**2, 4 y 5. Los *operators*.** Son utilidades sin dominio: van en `shared/utils/`, con su constante (`RETARDO_BUSQUEDA_MS`) al lado y con nombre, no un `300` suelto en cada buscador. El tipo de la consulta paginada, genérico también, en su archivo de `shared/interfaces/`:

```ts
// shared/interfaces/consulta.ts
export interface Consulta<F> {
  filtros: F;
  pagina: number;
  orden: string;
}
```

```ts
// shared/utils/flujos.ts
import {
  catchError,
  combineLatest,
  debounceTime,
  distinctUntilChanged,
  exhaustMap,
  map,
  Observable,
  of,
  switchMap,
} from 'rxjs';

/** Cuánto esperar a que el usuario deje de escribir antes de buscar. */
export const RETARDO_BUSQUEDA_MS = 300;
import { Consulta } from '../interfaces/consulta';

/** Ejercicio 2: el operador del autocompletado, independiente del componente (fácil de testear). */
export function autocompletar<T>(
  buscar: (termino: string) => Observable<T[]>,
  alFallar: (e: unknown) => void = () => {},
) {
  return (termino$: Observable<string>): Observable<T[]> =>
    termino$.pipe(
      map((t) => t.trim()),
      debounceTime(RETARDO_BUSQUEDA_MS),
      distinctUntilChanged(),
      switchMap((t) =>
        t.length < 2
          ? of([]) // por debajo de 2 letras, lista vacía (y cancela la búsqueda en curso)
          : buscar(t).pipe(
              catchError((e) => {
                alFallar(e);
                return of([]); // DENTRO del switchMap: el flujo exterior sigue vivo
              }),
            ),
      ),
    );
}

/** Ejercicio 4: los clics mientras hay un guardado en curso se ignoran. */
export function guardarSinDobles<R>(guardar: () => Observable<R>) {
  return (clics$: Observable<unknown>): Observable<R> => clics$.pipe(exhaustMap(() => guardar()));
}

/** Ejercicio 5: cualquier cambio en filtros, página u orden recarga; la petición anterior se cancela. */
export function listadoCombinado<F, R>(
  filtros$: Observable<F>,
  pagina$: Observable<number>,
  orden$: Observable<string>,
  listar: (c: Consulta<F>) => Observable<R>,
): Observable<R> {
  return combineLatest([filtros$, pagina$, orden$]).pipe(
    switchMap(([filtros, pagina, orden]) => listar({ filtros, pagina, orden })),
  );
}
```

Fíjate en el `t.length < 2 ? of([])`: si filtraras con `filter(t => t.length >= 2)`, al borrar hasta 1 letra se quedarían en pantalla los resultados anteriores. Con `of([])` dentro del `switchMap`, además, se cancela la búsqueda en curso.

El *autocomplete* de autores en un component. Es el buscador de la barra lateral, que se ve en toda la app, así que vive en `core/autores/` con su API falsa: lo pinta el *layout*, y `core/` no puede depender de una *feature* (§2 del módulo 40). El *pipe* `async` hace `subscribe()` y `unsubscribe()` solo:

```ts
// core/autores/autores-api-falsa.ts
import { Service } from '@angular/core';
import { defer, delay, Observable, of, throwError } from 'rxjs';

const AUTORES = [
  'Frank Herbert',
  'Gabriel García Márquez',
  'Ursula K. Le Guin',
  'Isaac Asimov',
  'Isabel Allende',
];

/** Hasta el módulo 51 (HttpClient), una API simulada con latencia. 'error' provoca un fallo. */
@Service()
export class AutoresApiFalsa {
  llamadas = 0;

  buscar(termino: string, latenciaMs = 200): Observable<string[]> {
    return defer(() => {   // defer: el contador sube al suscribirse, no al llamar al método
      this.llamadas++;
      if (termino === 'error') return throwError(() => new Error('500'));
      const t = termino.toLowerCase();
      return of(AUTORES.filter((a) => a.toLowerCase().includes(t))).pipe(delay(latenciaMs));
    });
  }
}
```

```ts
// core/autores/buscador-autores/buscador-autores.ts
import { AsyncPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { Subject } from 'rxjs';
import { autocompletar } from '../../../shared/utils/flujos';
import { AutoresApiFalsa } from '../autores-api-falsa';

@Component({
  selector: 'app-buscador-autores',
  imports: [AsyncPipe],
  templateUrl: './buscador-autores.html',
})
export class BuscadorAutores {
  private readonly api = inject(AutoresApiFalsa);
  protected readonly termino$ = new Subject<string>();
  protected readonly error = signal('');

  /** El pipe async se suscribe y se desuscribe solo al destruir el componente. */
  protected readonly resultados$ = this.termino$.pipe(
    autocompletar(
      (t) => {
        this.error.set('');
        return this.api.buscar(t);
      },
      () => this.error.set('No se pudo buscar'),
    ),
  );
}
```

```html
<!-- core/autores/buscador-autores/buscador-autores.html -->
<input #campoAutor type="search" placeholder="Autor…" (input)="termino$.next(campoAutor.value)" />
@if (error()) {
  <p role="alert">{{ error() }}</p>
}
<ul>
  @for (a of resultados$ | async; track a) {
    <li>{{ a }}</li>
  }
</ul>
```

**4 y 6. Guardar sin dobles envíos y refrescar el listado con `EventosGastos`.** El listado es una pantalla de la *feature* de gastos: una *page* (`features/gastos/pages/listado-gastos/`), con la API falsa y el bus de *events* en su `services/`, y el tipo nuevo, `GastoSimple`, con los demás de la *feature*:

```ts
// features/gastos/interfaces/gastos.models.ts (lo que añade este módulo)
export interface GastoSimple {
  id: number;
  concepto: string;
}
```

```ts
// features/gastos/services/eventos-gastos.ts
import { Service } from '@angular/core';
import { Subject } from 'rxjs';
import { GastoSimple } from '../interfaces/gastos.models';

/** Bus de eventos: privado + asObservable() → desde fuera solo se puede escuchar. */
@Service()
export class EventosGastos {
  private readonly _guardado = new Subject<GastoSimple>();
  readonly guardado$ = this._guardado.asObservable();

  notificarGuardado(g: GastoSimple): void {
    this._guardado.next(g);
  }
}
```

```ts
// features/gastos/services/gastos-api-falsa.ts
import { Service } from '@angular/core';
import { defer, delay, Observable, of } from 'rxjs';
import { GastoSimple } from '../interfaces/gastos.models';

/** API simulada (módulo 51 la cambia por HttpClient). Cuenta las llamadas para los tests. */
@Service()
export class GastosApiFalsa {
  private datos: GastoSimple[] = [{ id: 1, concepto: 'Mercadona' }];
  llamadasListar = 0;
  llamadasCrear = 0;

  listar(): Observable<GastoSimple[]> {
    return defer(() => {
      this.llamadasListar++;
      return of([...this.datos]).pipe(delay(50));
    });
  }

  crear(concepto: string): Observable<GastoSimple> {
    return defer(() => {
      this.llamadasCrear++;
      const g = { id: this.datos.length + 1, concepto };
      this.datos = [...this.datos, g];
      return of(g).pipe(delay(300)); // un guardado "lento" para poder hacer doble clic
    });
  }
}
```

```ts
// features/gastos/pages/listado-gastos/listado-gastos.ts
import { AsyncPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { merge, of, Subject, switchMap, tap } from 'rxjs';
import { guardarSinDobles } from '../../../../shared/utils/flujos';
import { EventosGastos } from '../../services/eventos-gastos';
import { GastosApiFalsa } from '../../services/gastos-api-falsa';

@Component({
  selector: 'app-listado-gastos',
  imports: [AsyncPipe],
  templateUrl: './listado-gastos.html',
})
export class ListadoGastos {
  private readonly api = inject(GastosApiFalsa);
  private readonly eventos = inject(EventosGastos);
  protected readonly clicGuardar$ = new Subject<void>();

  /** Carga al principio y cada vez que alguien (este u otro componente) guarda un gasto. */
  protected readonly gastos$ = merge(of(null), this.eventos.guardado$).pipe(
    switchMap(() => this.api.listar()),
  );

  constructor() {
    this.clicGuardar$
      .pipe(
        guardarSinDobles(() => this.api.crear('Nuevo gasto')),
        tap((g) => this.eventos.notificarGuardado(g)),
        takeUntilDestroyed(), // se cancela al destruir el componente (módulo 48)
      )
      .subscribe();
  }
}
```

```html
<!-- features/gastos/pages/listado-gastos/listado-gastos.html -->
<button type="button" (click)="clicGuardar$.next()">Guardar gasto</button>
<ul>
  @for (g of gastos$ | async; track g.id) {
    <li>{{ g.concepto }}</li>
  }
</ul>
```

`merge(of(null), guardado$)` significa "ahora y cada vez que se guarde". Como es un `switchMap`, si llegan dos *events* seguidos solo cuenta el último listado. Los dos components se añaden al `<aside>` de `app.html` para verlos funcionar con `ng serve`.

**Tests.** Con `vi.useFakeTimers()`, `vi.advanceTimersByTime(ms)` hace avanzar también los `delay`/`debounceTime` de RxJS, que usan `setTimeout`/`setInterval` por debajo. El ejercicio 3 está en `ejecutar(...)`: "dun" tarda 200 ms y "dune", escrito a los 100 ms, tarda 50 ms. Además hay una prueba con latencias **aleatorias** (20 rondas) que demuestra que `switchMap` siempre termina mostrando el último término:

```ts
// labs/rxjs.spec.ts
import {
  BehaviorSubject,
  concatMap,
  delay,
  map,
  mergeMap,
  of,
  Subject,
  switchMap,
  throwError,
  timer,
} from 'rxjs';
import { autocompletar, guardarSinDobles, listadoCombinado } from '../shared/utils/flujos';
import { labAsyncSubject, labBehaviorSubject, labReplaySubject, labSubject } from './rxjs-lab';

describe('1. Los cuatro Subjects', () => {
  it('Subject: solo lo futuro', () => {
    expect(labSubject()).toEqual(['A b', 'A c', 'B c']);
  });
  it('BehaviorSubject: el valor actual al suscribirse', () => {
    expect(labBehaviorSubject()).toEqual(['A inicial', 'A b', 'B b', 'A c', 'B c', 'getValue c']);
  });
  it('ReplaySubject(2): los 2 últimos', () => {
    expect(labReplaySubject()).toEqual(['A 1', 'A 2', 'A 3', 'B 2', 'B 3']);
  });
  it('AsyncSubject: el último, solo al completar', () => {
    expect(labAsyncSubject()).toEqual(['(sin completar: nada)', 'A 2', 'B 2']);
  });
});

describe('flujos con tiempo (fake timers)', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('2. autocompletar: debounce, mínimo 2 letras, distinct y error controlado', () => {
    const llamadas: string[] = [];
    const errores: unknown[] = [];
    const termino$ = new Subject<string>();
    const recibido: string[][] = [];
    termino$
      .pipe(
        autocompletar(
          (t) => {
            llamadas.push(t);
            return t === 'error'
              ? throwError(() => new Error('500'))
              : of([t.toUpperCase()]).pipe(delay(100));
          },
          (e) => errores.push(e),
        ),
      )
      .subscribe((r) => recibido.push(r));

    termino$.next('d');
    termino$.next('du');
    termino$.next('dun'); // solo este pasa el debounce
    vi.advanceTimersByTime(300);
    expect(llamadas).toEqual(['dun']);
    termino$.next('dun '); // trim → igual que el anterior: distinctUntilChanged lo descarta
    vi.advanceTimersByTime(400);
    expect(llamadas).toEqual(['dun']);
    expect(recibido).toEqual([['DUN']]);

    termino$.next('error');
    vi.advanceTimersByTime(400);
    expect(errores).toHaveLength(1);
    expect(recibido.at(-1)).toEqual([]); // valor de sustitución

    termino$.next('dune'); // el flujo SIGUE VIVO tras el error
    vi.advanceTimersByTime(400);
    expect(recibido.at(-1)).toEqual(['DUNE']);

    termino$.next('x'); // menos de 2 letras → lista vacía sin llamar a la API
    vi.advanceTimersByTime(300);
    expect(recibido.at(-1)).toEqual([]);
    expect(llamadas).toEqual(['dun', 'error', 'dune']);
  });

  // "dun" tarda 200 ms; "dune" se escribe a los 100 ms y tarda 50 ms
  const LATENCIA: Record<string, number> = { dun: 200, dune: 50 };
  const buscar = (t: string) => of(t).pipe(delay(LATENCIA[t]));
  const OPERADORES = { mergeMap, switchMap, concatMap };
  function ejecutar(nombre: keyof typeof OPERADORES) {
    const aplanar = OPERADORES[nombre] as typeof switchMap; // los tres tienen la misma firma
    const termino$ = new Subject<string>();
    const recibido: string[] = [];
    termino$.pipe(aplanar(buscar)).subscribe((r) => recibido.push(r));
    termino$.next('dun');
    vi.advanceTimersByTime(100);
    termino$.next('dune');
    vi.advanceTimersByTime(500);
    return recibido;
  }

  it('3. respuestas desordenadas: mergeMap acaba mostrando "dun"', () => {
    expect(ejecutar('mergeMap')).toEqual(['dune', 'dun']); // ❌ lo último pintado es lo viejo
  });
  it('3. switchMap cancela "dun"', () => {
    expect(ejecutar('switchMap')).toEqual(['dune']); // ✅
  });
  it('3. concatMap respeta el orden (pero espera a "dun")', () => {
    expect(ejecutar('concatMap')).toEqual(['dun', 'dune']);
  });

  it('3. con latencias aleatorias, switchMap siempre termina en el último término', () => {
    for (let ronda = 0; ronda < 20; ronda++) {
      const termino$ = new Subject<string>();
      const recibido: string[] = [];
      termino$
        .pipe(switchMap((t) => of(t).pipe(delay(Math.random() * 300))))
        .subscribe((r) => recibido.push(r));
      for (const t of ['d', 'du', 'dun', 'dune']) {
        termino$.next(t);
        vi.advanceTimersByTime(Math.random() * 100);
      }
      vi.advanceTimersByTime(1000);
      expect(recibido.at(-1)).toBe('dune');
    }
  });

  it('4. exhaustMap: tres clics seguidos = un guardado', () => {
    let guardados = 0;
    const clics$ = new Subject<void>();
    const resultados: number[] = [];
    clics$
      .pipe(guardarSinDobles(() => timer(300).pipe(map(() => ++guardados))))
      .subscribe((r) => resultados.push(r));
    clics$.next();
    clics$.next(); // ignorado: hay uno en curso
    vi.advanceTimersByTime(100);
    clics$.next(); // ignorado
    vi.advanceTimersByTime(300);
    expect(resultados).toEqual([1]);
    clics$.next(); // ya terminó: este sí
    vi.advanceTimersByTime(300);
    expect(resultados).toEqual([1, 2]);
  });

  it('5. combineLatest + switchMap: cualquier cambio recarga y cancela la anterior', () => {
    const filtros$ = new BehaviorSubject({ texto: '' });
    const pagina$ = new BehaviorSubject(1);
    const orden$ = new BehaviorSubject('-fecha');
    const peticiones: string[] = [];
    const recibido: string[] = [];
    listadoCombinado(filtros$, pagina$, orden$, (c) => {
      const clave = `${c.filtros.texto}|${c.pagina}|${c.orden}`;
      peticiones.push(clave);
      return of(clave).pipe(delay(100));
    }).subscribe((r) => recibido.push(r));

    vi.advanceTimersByTime(100);
    pagina$.next(2);
    orden$.next('importe'); // llega antes de que responda la de la página 2
    vi.advanceTimersByTime(100);
    expect(peticiones).toEqual(['|1|-fecha', '|2|-fecha', '|2|importe']);
    expect(recibido).toEqual(['|1|-fecha', '|2|importe']); // la de '|2|-fecha' se canceló
  });
});
```

Los components se prueban con tiempo real (son pocos milisegundos):

```ts
// core/autores/buscador-autores/buscador-autores.spec.ts
import { TestBed } from '@angular/core/testing';
import { BuscadorAutores } from './buscador-autores';
import { AutoresApiFalsa } from '../autores-api-falsa';

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe('BuscadorAutores', () => {
  it('busca con debounce, muestra resultados y sobrevive a un error', async () => {
    const fixture = TestBed.createComponent(BuscadorAutores);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const input = el.querySelector('input')!;
    const escribir = (v: string) => {
      input.value = v;
      input.dispatchEvent(new Event('input'));
    };

    escribir('is');
    escribir('isa');
    await esperar(550); // 300 de debounce + 200 de latencia
    await fixture.whenStable();
    expect([...el.querySelectorAll('li')].map((li) => li.textContent)).toEqual([
      'Isaac Asimov',
      'Isabel Allende',
    ]);
    expect(TestBed.inject(AutoresApiFalsa).llamadas).toBe(1); // 'is' no llegó a buscarse

    escribir('error');
    await esperar(350);
    await fixture.whenStable();
    expect(el.querySelector('[role=alert]')?.textContent).toBe('No se pudo buscar');

    escribir('herbert');
    await esperar(550);
    await fixture.whenStable();
    expect(el.querySelector('[role=alert]')).toBeNull();
    expect(el.querySelector('li')?.textContent).toBe('Frank Herbert');
  });
});
```

```ts
// features/gastos/pages/listado-gastos/listado-gastos.spec.ts
import { TestBed } from '@angular/core/testing';
import { EventosGastos } from '../../services/eventos-gastos';
import { GastosApiFalsa } from '../../services/gastos-api-falsa';
import { ListadoGastos } from './listado-gastos';

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe('ListadoGastos', () => {
  it('doble clic = un guardado, y el listado se refresca con el evento', async () => {
    const fixture = TestBed.createComponent(ListadoGastos);
    await esperar(60);
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const conceptos = () => [...el.querySelectorAll('li')].map((li) => li.textContent);
    expect(conceptos()).toEqual(['Mercadona']);

    const boton = el.querySelector('button')!;
    boton.click();
    boton.click(); // doble clic: exhaustMap lo ignora
    await esperar(400); // 300 del guardado + 50 del listado
    await fixture.whenStable();

    const api = TestBed.inject(GastosApiFalsa);
    expect(api.llamadasCrear).toBe(1);
    expect(api.llamadasListar).toBe(2); // la carga inicial + el refresco tras guardar
    expect(conceptos()).toEqual(['Mercadona', 'Nuevo gasto']);
  });

  it('se refresca aunque el gasto lo guarde OTRO componente', async () => {
    const fixture = TestBed.createComponent(ListadoGastos);
    await esperar(60);
    TestBed.inject(EventosGastos).notificarGuardado({ id: 99, concepto: 'x' });
    await esperar(60);
    await fixture.whenStable();
    expect(TestBed.inject(GastosApiFalsa).llamadasListar).toBe(2);
  });

  it('desde fuera no se puede emitir en guardado$', () => {
    const eventos = TestBed.inject(EventosGastos);
    expect('next' in eventos.guardado$).toBe(false);
  });
});
```

```bash
ng test --watch=false     # 20 archivos, 58 tests
```

> 🔎 **Comprobado:** con `mergeMap` el resultado final es `['dune', 'dun']`: la pantalla acaba mostrando la búsqueda **vieja**. Con `switchMap` es `['dune']` y con `concatMap`, `['dun', 'dune']` (en orden, pero esperando a la lenta). Tres clics rápidos con `exhaustMap` producen **un** guardado.
</details>


---

## 🎤 Preguntas de entrevista

1. ¿Qué diferencia hay entre un Observable *cold* y uno *hot*?
2. Explica `Subject`, `BehaviorSubject`, `ReplaySubject` y `AsyncSubject` y pon un ejemplo de uso de cada uno.
3. ¿Qué diferencia hay entre `switchMap`, `mergeMap`, `concatMap` y `exhaustMap`? ¿Cuál usarías para una búsqueda y cuál para un botón de guardar?
4. ¿Por qué un `catchError` mal colocado "rompe" una búsqueda?
5. ¿Qué hace `shareReplay` y qué riesgo tiene sin `refCount`?
6. ¿Cuándo usarías signals y cuándo RxJS?
