# 02 · JavaScript y TypeScript para Angular

> **Objetivo:** repasar el JavaScript moderno y el TypeScript que Angular usa en cada archivo: métodos de arrays, *destructuring*, *spread* e *immutability*, *dynamic imports*, *promises* frente a Observables, *types*, *interfaces*, *generics*, `enum`, *utility types*, clases, *decorators*, *modules* y el *strict mode*.
>
> **Documentación oficial:** [MDN: JavaScript](https://developer.mozilla.org/es/docs/Web/JavaScript) · [MDN: métodos de Array](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Array) · [TypeScript Handbook](https://www.typescriptlang.org/docs/handbook/intro.html) · [Opción `strict`](https://www.typescriptlang.org/tsconfig/#strict) · [Angular y TypeScript](https://angular.dev/reference/configs/angular-compiler-options)
>
> Angular 22 requiere **TypeScript 6** y activa `strict` y `strictTemplates` por defecto: el compilador comprueba los *types* también dentro de los *templates* HTML.

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está el porqué de las dos ideas que más *bugs* evitan en Angular. El resto del módulo es la sintaxis.

### El problema, con un ejemplo que ya conoces

Vienes de Python. Pintas en Angular la lista de movimientos que devuelve la API y te encuentras con tres sorpresas:

1. **`Cannot read properties of undefined (reading 'importe')`** en el navegador. Hiciste `movimientos.find(...)` y no había ninguno: `find` devuelve `undefined`. En JavaScript ese error solo aparece al ejecutar, delante del usuario.
2. **El total sale `"-42.101"`.** Declaraste `importe: number`, pero la API manda `"-42.10"` (un *string*: así serializa DRF los `Decimal`). Sumas 1 y JavaScript **concatena**. Tus *types* decían una cosa y los datos, otra.
3. **Añades un movimiento y la pantalla no cambia.** Hiciste `lista.push(nuevo)`: el array tiene el elemento, pero Angular no se entera.

Cada sorpresa tiene su pieza: el ***strict mode*** de TypeScript convierte la (1) en un error **al compilar**; entender el ***type erasure*** explica la (2) (los *types* no validan nada al ejecutar); y la ***immutability*** (copiar con *spread* en vez de mutar) arregla la (3).

### La idea en una imagen

![Lo que escribe tu .ts y lo que llega al navegador](img/02-borrado.svg)

- TypeScript es **JavaScript + *types***. El compilador (`tsc`, o el de Angular en `ng build` y `ng serve`) **comprueba los *types* y luego los borra**: al navegador llega JavaScript normal.
- Por eso un `interface` o un `type` **no cuestan nada** al ejecutar… y por eso **no protegen de nada** al ejecutar. `as Movimiento` es una promesa tuya al compilador, no una comprobación.
- Excepción: un `enum` sí genera un objeto real (§11). Y los *decorators* de Angular (`@Component`) los convierte el compilador de Angular en código.
- Con ***strict mode*** (activado por defecto en TypeScript 6), `null` y `undefined` no caben en cualquier sitio: el compilador te obliga a tratarlos (`nomina?.importe`). **Un error en rojo en el editor es un error que no verá el usuario.**

La segunda idea es de JavaScript puro, pero en Angular es clave. Antes, tres palabras que salen en ella. Un ***signal*** es una caja con un valor que avisa a quien lo ha leído cuando el valor cambia. Un ***computed*** es un valor calculado a partir de otros *signals* (los dos, en el módulo 41). Y **`OnPush`** es el modo de un *component* que solo se repinta cuando cambia una referencia de lo que recibe (módulo 49).

![Un signal compara referencias: mutar no avisa, copiar sí](img/02-referencias.svg)

Piénsalo como **una foto de una pizarra**. Un *signal* guarda una foto de qué pizarra tiene (su referencia), no de lo que hay escrito. Si escribes en la misma pizarra (`push`), la foto sigue siendo "la pizarra 1": para el *signal*, nada ha cambiado. Si traes una pizarra nueva (`[...l, x]`), la foto ya no coincide y avisa a quien dependa de él (*computed*, *template*).

| Método | ¿Muta el original? | ¿Avisa a un *signal* / `OnPush`? |
|---|---|---|
| `push`, `splice`, `sort`, `reverse`, `obj.x = …` | **Sí** | No (misma referencia) |
| `[...l, x]`, `filter`, `map`, `toSorted`, `{ ...obj, x }` | No: crean uno nuevo | **Sí** |

### Pruébalo: los tres problemas en 20 líneas

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/02-ts/` (la crea el primer comando), fuera de cualquier proyecto y sin Angular. `npm init -y` le da su propio `package.json`, así que `@angular/core` (solo por sus signals), `rxjs`, `tsx` y `typescript` se quedan en su `node_modules/`. Crea ahí `demo.ts` con el código de abajo. No necesitas un proyecto de Angular (ver [Los laboratorios](00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/02-ts && cd ~/cursos/labs/02-ts
npm init -y && npm i @angular/core@22 rxjs@7.8 tsx typescript@6
# crea demo.ts con el código de abajo
npx tsx demo.ts          # ejecuta (tsx NO comprueba types)
npx tsc --noEmit demo.ts # comprueba types (no genera nada)
```

```ts
// demo.ts
import { computed, signal } from '@angular/core';

interface Movimiento { concepto: string; importe: number }

// 1) Los tipos desaparecen al ejecutar: nadie comprueba lo que llega de la API
const deLaApi = JSON.parse('{"concepto": "MERCADONA", "importe": "-42.10"}') as Movimiento;
console.log('importe + 1 =', deLaApi.importe + 1);

// 2) strict: find() puede devolver undefined
const movimientos: Movimiento[] = [deLaApi];
const nomina = movimientos.find((m) => m.concepto === 'NOMINA');
console.log('nómina:', nomina?.importe);
// console.log(nomina.importe);   // ← quita el primer // y pasa npx tsc

// 3) Mutar frente a copiar, con un signal de Angular
const lista = signal<number[]>([1, 2]);
const total = computed(() => lista().reduce((a, b) => a + b, 0));
console.log('total      ', total());
lista.update((l) => { l.push(3); return l; });   // muta el MISMO array
console.log('tras push  ', total(), lista());
lista.update((l) => [...l, 4]);                  // array NUEVO
console.log('tras spread', total(), lista());
```

```text
$ npx tsx demo.ts
importe + 1 = -42.101
nómina: undefined
total       3
tras push   3 [ 1, 2, 3 ]
tras spread 10 [ 1, 2, 3, 4 ]

$ npx tsc --noEmit demo.ts        # tras quitar el primer // de la línea 14
demo.ts(14,13): error TS18048: 'nomina' is possibly 'undefined'.
```

Lo que tienes que ver:

- **`-42.101`**: `as Movimiento` no convirtió nada. TypeScript creyó que `importe` era un `number` y JavaScript sumó un *string*. Lo que llega de fuera (API, `localStorage`, `JSON.parse`) **hay que validarlo o convertirlo**, no solo tiparlo.
- **`tras push 3`**: el array ya tiene el 3, pero el *computed* sigue diciendo 3. El *signal* recibió la misma referencia y no avisó. Con *spread*, el total sí se recalcula (10).
- **`TS18048`**: el mismo `nomina.importe` que en el navegador sería un `Cannot read properties of undefined`, aquí es un error de compilación con línea y columna. Con `?.` (*optional chaining*) desaparece.

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| `interface` / `type` de la API | El editor autocompleta y el compilador avisa si usas un campo que no existe | `any` por todas partes: los *typos* llegan a producción |
| *Strict mode* (`strictNullChecks`) | Obliga a tratar `null` / `undefined` | `Cannot read properties of undefined` en el navegador |
| `unknown` en vez de `any` | Obliga a comprobar antes de usar | `any` desactiva el compilador justo donde más falta hace |
| *Spread* / métodos que no mutan | Una referencia nueva que *signals* y `OnPush` detectan | La pantalla no se actualiza y no hay ningún error |
| *Generics* (`Paginado<T>`, `signal<T>()`) | Un mismo código para cualquier *type* sin perderlo | Copiar la misma *interface* para cada *model*, o caer en `any` |
| Uniones de literales (`'admin' \| 'lector'`) | Solo esos valores; no generan código | Un *string* cualquiera pasa: `'amdin'` compila |
| `import()` dinámico | El código se descarga cuando hace falta (*lazy loading*) | Toda la app en un único *bundle* enorme |

### Dónde lo verás en Gastos

- **`frontend/src/app/core/api/tipos.ts`** (módulo 80): los *types* de la API, **generados** del esquema OpenAPI del *backend*. Uniones de literales (`Rol = 'admin' | 'miembro' | 'lector'`) y un *generic* (`PaginaCursor<T>`). Si el *backend* cambia un campo, `ng build` falla donde se use. Fíjate: ahí `importe` es `string`, porque es lo que manda DRF.
- **`core/notificaciones/notificaciones-store.ts`** (módulo 81): `recientes: [n, ...s.recientes].slice(0, 10)`: añadir una notificación es crear un array nuevo, nunca `push`.
- **`features/soporte/panel.ts`** (módulo 81): marcar y desmarcar filas con `[...s, id]` y `s.filter(...)`, el mismo patrón de *immutability*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Declaras <code>interface Movimiento { importe: number }</code> y haces <code>http.get&lt;Movimiento[]&gt;(url)</code>. ¿Comprueba Angular que <code>importe</code> sea un número?</summary>

No. El *generic* solo le dice al compilador qué esperar; al ejecutar los *types* ya no existen (*type erasure*). Si la API manda un *string*, te llega un *string*. Para comprobarlo hace falta validar o convertir (`Number(m.importe)`) o generar los *types* del esquema OpenAPI para que al menos coincidan con lo que el *backend* promete.
</details>

<details>
<summary>2. <code>this.lista.update(l => { l.push(x); return l; })</code> y la pantalla no cambia. ¿Por qué y cómo lo arreglas?</summary>

El *signal* compara la referencia anterior con la nueva (`Object.is`) y es la misma: para él, nada ha cambiado. Arreglo: devolver un array nuevo, `this.lista.update(l => [...l, x])`.
</details>

<details>
<summary>3. ¿Qué cambia entre <code>let x: any</code> y <code>let x: unknown</code> si después escribes <code>x.importe</code>?</summary>

Con `any` compila y puede romper al ejecutar. Con `unknown` **no compila** hasta que compruebes qué es (`typeof`, `in`, una función de validación): el compilador te obliga a hacer el *narrowing*.
</details>

<details>
<summary>4. Un compañero usa <code>tsx</code> para ejecutar sus scripts y dice: "si arranca, los <i>types</i> están bien". ¿Tiene razón?</summary>

No. `tsx` (y `node` ejecutando `.ts`) **borra los *types* sin comprobarlos**. La comprobación la hace `tsc --noEmit`, o `ng build` en Angular. En el ejemplo de arriba, `demo.ts` con el `nomina.importe` sin `?` arranca con `tsx` y no pasa `tsc`.
</details>

> **Ahora sí, el detalle.** Primero el JavaScript moderno que Angular usa sin parar: métodos de array, *spread*/*rest*, `import()` y *promises* frente a Observables. Después TypeScript: *types* e inferencia (§1), `interface` y `type` (§2), *discriminated unions* y *narrowing* (§3), *generics* (§4), *utility types* (§5), clases (§6), *decorators* (§7), operadores (§8), módulos (§9), `async`/`await` (§10), `enum` frente a uniones (§11) y el *strict mode* (§12).

---

## JavaScript moderno: lo que Angular usa sin parar

TypeScript es JavaScript con *types*: todo lo de esta sección es JavaScript estándar (ES2015 en adelante). Los ejemplos usan movimientos de la app de gastos.

```ts
// Escritos a mano, ya con number. Los que llegan de la API traen importe como string y hay que convertirlos (§0)
interface Movimiento { id: number; concepto: string; importe: number; categoria: string | null; fecha: string }

const movimientos: Movimiento[] = [
  { id: 1, concepto: 'MERCADONA', importe: -42.1, categoria: 'Supermercado', fecha: '2026-10-02' },
  { id: 2, concepto: 'NOMINA', importe: 2150, categoria: 'Nómina', fecha: '2026-10-01' },
  { id: 3, concepto: 'NETFLIX', importe: -13, categoria: null, fecha: '2026-10-05' },
];

// map: transformar cada elemento (devuelve un array NUEVO del mismo tamaño)
const conceptos = movimientos.map((m) => m.concepto);            // ['MERCADONA', 'NOMINA', 'NETFLIX']
// filter: quedarse con los que cumplen
const gastos = movimientos.filter((m) => m.importe < 0);
// find: el primero que cumple (o undefined)
const nomina = movimientos.find((m) => m.concepto === 'NOMINA');  // Movimiento | undefined
// some / every: ¿alguno? / ¿todos?
const haySinCategoria = movimientos.some((m) => m.categoria === null);   // true
const todosConFecha = movimientos.every((m) => !!m.fecha);               // true
// reduce: acumular en un solo valor
const balance = movimientos.reduce((total, m) => total + m.importe, 0);  // 2094.9
// reduce para agrupar: { Supermercado: 42.1, … }
const porCategoria = gastos.reduce<Record<string, number>>((acc, m) => {
  const clave = m.categoria ?? 'Sin categoría';
  acc[clave] = (acc[clave] ?? 0) + Math.abs(m.importe);
  return acc;
}, {});
// encadenar
const mayores = movimientos
  .filter((m) => m.importe < 0)
  .toSorted((a, b) => a.importe - b.importe)    // toSorted: copia ordenada (sort() muta el original)
  .slice(0, 2)
  .map(({ concepto, importe }) => `${concepto}: ${importe} €`);
```

- **`map`, `filter`, `toSorted`, `slice` devuelven arrays nuevos**; `sort`, `push`, `splice` y `reverse` **modifican el original**. En Angular eso importa: un *signal* o un *component* `OnPush` solo se entera del cambio si le das un array **nuevo** (módulos 41 y 49). `toSorted`, `toReversed` y `with` (ES2023) son las versiones que no mutan.
- **`find`** devuelve el elemento o `undefined`: TypeScript te obliga a contemplar el `undefined` (`nomina?.importe`).
- **`reduce`** es el más versátil (sumar, agrupar, construir un objeto) y el menos legible: si un `for…of` se entiende mejor, úsalo.

### *Destructuring*, *spread* y *rest*

```ts
// Desestructuración de objetos: renombrar, valores por defecto y "el resto"
const respuesta = { count: 3, next: null as string | null, results: movimientos };
const { count: total, next = null, results } = respuesta;
const { id, ...sinId } = movimientos[0];      // sinId: todo menos id (útil para formularios)
// en parámetros
function etiqueta({ concepto, importe }: Movimiento): string {
  return `${concepto} (${importe})`;
}
// Desestructuración de arrays (y de tuplas)
const [primero, segundo, ...otros] = movimientos;
const [clave, valor] = Object.entries(porCategoria)[0];
let a = 1, b = 2;
[a, b] = [b, a];                              // intercambio

// Spread: copiar y combinar SIN mutar (lo que necesitan signals y OnPush)
const editado = { ...movimientos[0], concepto: 'MERCADONA SA' };   // objeto nuevo
const conUnoMas = [...movimientos, { ...movimientos[0], id: 4 }];   // array nuevo
const sinElDos = movimientos.filter((m) => m.id !== 2);             // quitar = filtrar
const config = { ...{ pagina: 1, tamano: 20 }, ...{ tamano: 50 } }; // fusión: gana el último
// Rest en parámetros: cualquier número de argumentos como array
function sumar(...importes: number[]): number {
  return importes.reduce((t, i) => t + i, 0);
}
sumar(1, 2, 3);
```

- **Desestructurar** (*destructuring*) es sacar propiedades a variables: `const { id, nombre } = usuario`. Se puede renombrar (`count: total`), poner valores por defecto (`next = null`) y recoger "el resto" (`...sinId`). Con arrays, por posición.
- **`...` delante de un objeto o array que se lee** (*spread*) copia sus elementos en uno nuevo: es la forma de "modificar" sin mutar. Ojo: la copia es **superficial**; los objetos de dentro siguen siendo los mismos.
- **`...` en un parámetro o a la izquierda de una desestructuración** (*rest*) recoge "lo que queda" en un array u objeto.

### *Dynamic imports*

```ts
// Import dinámico: el módulo se descarga cuando se ejecuta esta línea (chunk aparte)
async function exportar() {
  const { exportarCsv } = await import('./exportar');
  exportarCsv(movimientos);
}
```

Un `import` normal (arriba del archivo) mete el módulo en el mismo *bundle* JavaScript. `import()` es una **función** que devuelve una *promise*: el *bundler* lo separa en un archivo aparte (un *chunk*) que el navegador solo descarga cuando se ejecuta. Es exactamente lo que hacen por debajo `loadComponent: () => import('./…')` del *router* (módulo 50) y los bloques `@defer` (módulo 57).

### *Promises* frente a Observables

```ts
// Promesa: UN valor (o un error), una vez. Se ejecuta al crearla, aunque nadie la espere.
interface MovimientoApi { id: number; concepto: string; importe: string; categoria: string | null; fecha: string }   // lo que manda DRF

async function cargarUnaVez(): Promise<Movimiento[]> {
  const r = await fetch('/api/v1/hogares/1/movimientos/');
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const datos: MovimientoApi[] = await r.json();
  return datos.map((m) => ({ ...m, importe: Number(m.importe) }));
}
```

```ts
import { interval, map, take, Observable } from 'rxjs';
// Observable: CERO, UNO o MUCHOS valores a lo largo del tiempo. No hace nada hasta que alguien se suscribe,
// y se puede cancelar (unsubscribe).
const o = new Observable<number>((s) => { console.log('observable ejecutándose'); s.next(1); s.complete(); });
const p = new Promise<number>((ok) => { console.log('promesa ejecutándose'); ok(42); });
console.log('nadie ha pedido nada todavía');
o.subscribe((v) => console.log('primera subscription', v));
o.subscribe((v) => console.log('segunda subscription', v));
p.then((v) => console.log('promesa', v));

// varios valores en el tiempo, y cancelar
const cada100ms = interval(100).pipe(take(3), map((n) => n * 10));
const sub = cada100ms.subscribe({ next: (v) => console.log('valor', v), complete: () => console.log('fin') });
setTimeout(() => sub.unsubscribe(), 1000);
```

```text
promesa ejecutándose              ← al crearla, aunque nadie la espere (eager)
nadie ha pedido nada todavía      ← el Observable aún no ha hecho nada (lazy)
observable ejecutándose
primera subscription 1
observable ejecutándose           ← cada subscription lo ejecuta de nuevo
segunda subscription 1
promesa 42                        ← el then llega después: corre cuando acaba el código síncrono
valor 0
valor 10
valor 20
fin
```

| | *Promise* | Observable (RxJS) |
|---|---|---|
| Valores | **Uno** (o un error) | Cero, uno o **muchos** a lo largo del tiempo |
| Cuándo empieza | Al crearla (*eager*) | Al hacer `subscribe` (*lazy*); cada *subscription*, de nuevo |
| Cancelar | No | Sí (`unsubscribe`, o `switchMap` cancela la anterior) |
| Combinar | `Promise.all`, `async/await` | Decenas de *operators* (`map`, `debounceTime`, `retry`…) |
| En Angular | `resource()`, `fetch`, algunas APIs del navegador | `HttpClient`, *events* del *router*, *forms*, WebSocket |

Una *request* HTTP es "un valor y fin", así que una *promise* bastaría; Angular usa Observables porque permiten **cancelar** (si el usuario escribe otra búsqueda, la anterior se aborta) y **componer** (reintentar, esperar a que deje de teclear). Y para el *state*, *signals* (módulo 41). La conversión entre los tres mundos está en el módulo 47.

---

## 1. *Types* básicos e inferencia (*type inference*)

```ts
let titulo = 'Dune';            // inferido: string
let paginas: number = 412;
let disponible = true;
let etiquetas: string[] = ['ciencia ficción', 'clásico'];
let par: [string, number] = ['ISBN', 9788497593793];   // tupla

let algo: unknown = JSON.parse('{}');   // unknown obliga a comprobar antes de usar
if (typeof algo === 'object' && algo !== null) { /* ... */ }
```

> ⚠️ Evita `any`: desactiva el tipado. Si no sabes el *type*, usa `unknown` y haz *narrowing* con comprobaciones.

## 2. `interface` y `type`

```ts
export interface Autor {
  id: number;
  nombre: string;
  nacimiento?: string;          // opcional
  readonly creadoEn: string;    // no se puede reasignar
}

export type EstadoPrestamo = 'activo' | 'devuelto' | 'vencido';   // unión de literales

export type Id = number | string;
```

- **`interface`** para formas de objetos (los *models* que llegan de la API). Se pueden extender (`interface Libro extends Base`).
- **`type`** para *unions*, *intersections*, alias y *types* calculados.

| | `interface` | `type` |
|---|---|---|
| Qué describe | Objetos y funciones | Cualquier cosa, también uniones y tuplas |
| Cómo se amplía | `extends` | `&` |
| Dos con el mismo nombre | Se funden (*declaration merging*) | Error |

## 3. *Discriminated unions* y *narrowing*

Muy útil para estados de carga:

```ts
type Estado<T> =
  | { tipo: 'cargando' }
  | { tipo: 'ok'; datos: T }
  | { tipo: 'error'; mensaje: string };

function describir(e: Estado<string[]>): string {
  switch (e.tipo) {
    case 'cargando': return 'Cargando…';
    case 'ok':       return `${e.datos.length} libros`;   // aquí TS sabe que existe datos
    case 'error':    return e.mensaje;
    default: {
      const _nunca: never = e;   // si sobra algún caso, aquí no compila
      return _nunca;
    }
  }
}
```

`never` es el *type* "aquí no puede llegar nada": tras los tres `case`, a `e` no le queda ningún valor posible. Si mañana añades `{ tipo: 'vacio' }` a `Estado`, la línea de `_nunca` deja de compilar (`Type '{ tipo: "vacio"; }' is not assignable to type 'never'`) hasta que escribas su `case`. Es la razón de ser de una *discriminated union*: el compilador te avisa de cada sitio que no trata el estado nuevo.

En un *template*, Angular 22 hace la misma comprobación en un `@switch` si terminas con `@default never;` (el `@switch` de los *templates* está en el módulo 40).

## 4. *Generics*

Permiten escribir código reutilizable sin perder el *type*.

```ts
export interface Paginado<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

function primero<T>(lista: T[]): T | undefined {
  return lista[0];
}

// Restricción: T debe tener id
function porId<T extends { id: number }>(lista: T[], id: number): T | undefined {
  return lista.find(x => x.id === id);
}

// keyof T: la unión de los nombres de las propiedades de T
function campo<T, K extends keyof T>(obj: T, clave: K): T[K] {
  return obj[clave];
}
campo({ id: 1, titulo: 'Dune' }, 'titulo');    // 'Dune', de type string
// campo({ id: 1, titulo: 'Dune' }, 'tituloo'); // no compila: 'tituloo' no es una clave
```

`HttpClient.get<Paginado<Libro>>(url)`, `signal<Libro[]>([])` o `input.required<Libro>()` son *generics*.

## 5. *Utility types*

Construyen un *type* nuevo a partir de otro. Partimos de este:

```ts
interface Libro { id: number; titulo: string; paginas: number; creadoEn: string }
type EstadoPrestamo = 'activo' | 'devuelto' | 'vencido';
declare function cargarLibros(): Promise<Libro[]>;   // solo su firma, para el último ejemplo

type LibroNuevo   = Omit<Libro, 'id' | 'creadoEn'>;   // { titulo: string; paginas: number }
type LibroParcial = Partial<Libro>;                    // { id?: number; titulo?: string; … } (PATCH)
type SoloTitulo   = Pick<Libro, 'id' | 'titulo'>;      // { id: number; titulo: string }
type Inmutable    = Readonly<Libro>;                   // los mismos campos, sin poder reasignarlos
type PorEstado    = Record<EstadoPrestamo, number>;    // { activo: number; devuelto: number; vencido: number }
type Respuesta    = Awaited<ReturnType<typeof cargarLibros>>;   // Libro[]
```

La última se lee de dentro afuera: `typeof cargarLibros` es el *type* de la función; `ReturnType` saca lo que devuelve (`Promise<Libro[]>`); `Awaited` quita la *promise* y deja `Libro[]`.

## 6. Clases y *access modifiers*

```ts
export class Carrito {
  private readonly items = new Map<number, number>();   // privado y no reasignable

  constructor(private readonly moneda = 'EUR') {}       // parameter property: declara this.moneda y le asigna el argumento

  añadir(id: number, cantidad = 1): void {
    this.items.set(id, (this.items.get(id) ?? 0) + cantidad);
  }

  get total(): number {                                  // getter
    return [...this.items.values()].reduce((a, b) => a + b, 0);
  }
}
```

- `private` es comprobado por TypeScript. `#campo` es privado real de JavaScript, en tiempo de ejecución.
- En Angular moderno casi no usarás constructores: las *dependencies* se obtienen con `inject()` (*dependency injection*, módulo 45).

## 7. *Decorators*

Angular declara sus piezas con *decorators*: `@Component`, `@Directive`, `@Pipe`, `@Service` (nuevo en Angular 22), `@Injectable`. Un *decorator* es una función que recibe la clase y le añade *metadata*. A diferencia de `@login_required` en Python, no envuelve nada: se parece a los de "registro" (`@admin.register`), que apuntan la clase y la devuelven igual.

```ts
@Component({
  selector: 'app-libro',
  template: `<h2>{{ titulo() }}</h2>`,
})
export class LibroComponent {
  titulo = input.required<string>();
}
```

No necesitas escribir *decorators* propios. Lo importante es saber que **el *decorator* no ejecuta nada al crear la instancia**: registra *metadata* que el compilador de Angular lee.

## 8. *Operators* modernos

```ts
const nombre = socio?.direccion?.ciudad;     // encadenamiento opcional: undefined si algo es nulo
const paginas = libro.paginas ?? 0;          // ?? solo sustituye null/undefined (|| también sustituye 0 y '')
cache[clave] ??= [];                         // ??= asigna solo si cache[clave] es null o undefined
const { titulo, autor: { nombre } } = libro; // desestructuración anidada
const copia = { ...libro, titulo: 'Nuevo' }; // spread para copias inmutables
const ultimo = lista.at(-1);
```

> 📝 En Angular 22, `a?.b` en un *template* devuelve `undefined` (antes devolvía `null`), igual que en TypeScript.

## 9. *ES modules* e *imports*

```ts
// libros.model.ts
export interface Libro { /* ... */ }
export const PAGINA_POR_DEFECTO = 20;

// otro archivo
import { Libro, PAGINA_POR_DEFECTO } from './libros.model';
import type { Autor } from './autores.model';   // import solo de tipo: desaparece al compilar
```

Puedes definir *path aliases* en `tsconfig.json` para evitar `../../../` (`ng new` no crea ninguno):

```jsonc
{
  "compilerOptions": {
    "paths": { "@app/*": ["src/app/*"], "@env/*": ["src/environments/*"] }
  }
}
```

Y se usa así: `import { Libro } from '@app/libros/libros.model';`.

## 10. `async`/`await` y *promises*

```ts
async function cargar(): Promise<Libro[]> {
  const res = await fetch('/api/libros/');
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<Libro[]>;
}
```

En Angular usarás más **Observables** (RxJS, módulo 46) y ***signals*** que *promises*, pero `resource()` y algunas APIs trabajan con *promises*.

## 11. `enum` o unión de literales (*literal union types*)

```ts
// enum frente a unión de literales
enum EstadoTicketEnum { Pendiente = 'pendiente', Procesando = 'procesando', Listo = 'procesado' }
type EstadoTicket = 'pendiente' | 'procesando' | 'procesado';
const ESTADOS = ['pendiente', 'procesando', 'procesado'] as const;
// as const: el array pasa a ser readonly ['pendiente', 'procesando', 'procesado'], no string[]
type EstadoTicket2 = (typeof ESTADOS)[number];
// [number]: "el type de cualquier posición" → 'pendiente' | 'procesando' | 'procesado'
function esFinal(e: EstadoTicket) { return e === 'procesado'; }
esFinal('procesado');
const e1: EstadoTicketEnum = EstadoTicketEnum.Listo;
```

Con el array `as const`, los valores se escriben una vez y sirven para dos cosas: recorrerlos (el array) y tipar (la unión).

| | `enum` | Unión de literales (`'a' \| 'b'`) |
|---|---|---|
| Qué es | Un objeto **real** en el JavaScript generado | Solo un *type*: desaparece al compilar |
| Valores de la API (`"procesado"`) | Hay que convertir o comparar con `Enum.Listo` | Se usan tal cual |
| Recorrer los valores | `Object.values(EstadoTicketEnum)` | Con el array `as const` y `(typeof ESTADOS)[number]` |
| Autocompletado y errores | Sí | Sí |

En Angular moderno se prefieren las **uniones de literales**: el JSON de la API ya trae cadenas, los *types* generados del esquema OpenAPI (módulo 51) son *unions*, y no añaden código. Un `enum` tiene sentido cuando el valor interno y el nombre deben ser distintos y el valor no viene de fuera (por ejemplo, códigos numéricos de un protocolo). Si usas `enum`, que sea **de cadenas** (`Listo = 'procesado'`), nunca numérico: un `enum` numérico acepta cualquier número sin quejarse.

> 📝 Con la opción `erasableSyntaxOnly` (que exige que todo el TypeScript se pueda "borrar" sin generar código, como hace Node al ejecutar `.ts` directamente), `enum` da error. Otra razón para las uniones.

## 12. El *strict mode*

Desde **TypeScript 6**, `strict` está **activado por defecto**: aunque el `tsconfig.json` de un proyecto nuevo de Angular 22 no lo escriba, se aplica. Comprobado con TypeScript 6.0:

```ts
function f(x) { return x; }   // error TS7006: Parameter 'x' implicitly has an 'any' type.
let s: string = null;         // error TS2322: Type 'null' is not assignable to type 'string'.
```

`strict` agrupa varias comprobaciones; las que más notarás:

| Opción | Qué exige |
|---|---|
| `noImplicitAny` | Tipar lo que TypeScript no puede deducir (parámetros, sobre todo) |
| `strictNullChecks` | `null` y `undefined` no caben en cualquier *type*: hay que declararlos (`string \| null`) y comprobarlos |
| `strictPropertyInitialization` | Las propiedades de una clase deben inicializarse (por eso en Angular se ve `readonly x = signal(…)` o `input.required()`) |
| `strictFunctionTypes`, `strictBindCallApply`, `useUnknownInCatchVariables` | *Types* de funciones más precisos; en un `catch (e)`, `e` es `unknown` |

El `tsconfig.json` que genera Angular añade otras (`noImplicitReturns`, `noFallthroughCasesInSwitch`, `noPropertyAccessFromIndexSignature`, `noImplicitOverride`) y, en `angularCompilerOptions`, Angular 22 activa `strictTemplates` por defecto: los *templates* también se comprueban. Probado: `<app-hijo [n]="texto" />` con `n = input<number>()` y `texto = 'hola'` no compila (`TS2322: Type 'string' is not assignable to type 'number'`).

No desactives nada de esto en un proyecto nuevo. En uno antiguo que no compila con `strict`, se puede ir activando opción a opción.

---

## ❌ Errores típicos

- Tipar con `any` lo que viene de la API en vez de crear su `interface`.
- Confundir `??` con `||` (`0 || 10` da `10`; `0 ?? 10` da `0`).
- Mutar objetos o arrays que están en un signal en vez de crear copias (Angular no detecta el cambio).
- Usar `!` (*non-null assertion*) para callar al compilador en vez de comprobar.
- `lista.sort()` o `lista.push()` sobre un array que está en un *signal*: lo modifica sin crear uno nuevo (usa `toSorted`, `[...lista, x]`).
- Creer que `{ ...obj }` copia también los objetos anidados (es una copia superficial).
- `enum` numéricos, o `enum` para valores que ya llegan como texto de la API.

---

## 🏋️ Ejercicio

1. Define las *interfaces* `Autor`, `Libro` (con `autor: Autor` y `estado: 'disponible' | 'prestado'`) y `Paginado<T>`.
2. Escribe `agruparPor<T, K extends keyof T>(lista: T[], clave: K): Record<string, T[]>`.
3. Crea el *type* `LibroFormulario` a partir de `Libro`, sin `id`, con `autor` sustituido por `autorId: number`.

<details>
<summary>Solución</summary>

```ts
export interface Autor { id: number; nombre: string; }

export interface Libro {
  id: number;
  titulo: string;
  autor: Autor;
  estado: 'disponible' | 'prestado';
}

export interface Paginado<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export function agruparPor<T, K extends keyof T>(lista: T[], clave: K): Record<string, T[]> {
  return lista.reduce<Record<string, T[]>>((acc, item) => {
    const k = String(item[clave]);
    (acc[k] ??= []).push(item);
    return acc;
  }, {});
}

export type LibroFormulario = Omit<Libro, 'id' | 'autor'> & { autorId: number };
```
</details>

---

## 🎤 Preguntas de entrevista

1. ¿Diferencia entre `interface` y `type`?
2. ¿Qué es un *generic* y por qué `HttpClient.get<T>()` lo usa?
3. ¿`unknown` o `any`? ¿Por qué?
4. ¿Qué hace un *decorator* en Angular?
5. ¿Diferencia entre `??` y `||`?
6. ¿Qué diferencia hay entre una *promise* y un Observable? ¿Por qué `HttpClient` devuelve Observables?
7. ¿Por qué en Angular se evita mutar arrays y objetos? ¿Qué métodos de array mutan?
8. ¿Qué hace `import()` y qué relación tiene con `loadComponent`?
9. ¿`enum` o unión de literales? ¿Por qué?
