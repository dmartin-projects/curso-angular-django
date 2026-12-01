# 81 · Proyecto: el *frontend* (II) — *real-time*, tickets, importaciones, *dashboard*, soporte y PWA

> **Objetivo:** completar la app: un **WebSocket** único con reconexión que alimenta la campana de notificaciones e **invalida la *cache*** de TanStack Query cuando algo cambia en el hogar; subir tickets desde la **cámara del móvil** con progreso real (*upload progress*) y revisarlos; importar extractos con **vista previa (*preview*) por pestañas** y progreso en directo; el ***dashboard*** con Chart.js cargado solo cuando se ve (`@defer`, *lazy loading*); presupuestos e informes con descarga autenticada; la sección de **Soporte** para el personal (el *backoffice* del módulo 79); y la **PWA** instalable.
>
> **Módulos que se aplican:** 46 (RxJS: `webSocket`, `retry`, `repeat`), 47 (signals y RxJS), 48 (*memory leaks*: `takeUntilDestroyed`), 51 (*uploads* y *downloads*), 52 (*invalidation*), 55 (Material), 57 (`@defer`), 61 (PWA y Chart.js), 74-79.

![El *dashboard*: tarjetas, gráficos con @defer y presupuestos](img/81-dashboard.png)

---

## 0. Entiéndelo primero

> Lee esta sección antes que el resto. Son diez minutos: aquí está la idea que une todas las pantallas de este módulo, y el resto es su detalle.

### El problema, con un ejemplo que ya conoces

En Gastos pasan cosas **mientras miras la pantalla**, y casi nunca las provocas tú:

- Subes un ticket. El OCR y la IA tardan unos segundos en un *worker* de Celery. ¿Cuándo pasa el ticket de "Procesando" a "Listo"?
- Tu pareja apunta un gasto desde su móvil. Tu *dashboard* sigue enseñando el total de antes.
- Importas un extracto de 500 filas. La barra de progreso debería avanzar.
- Soporte reprocesa tu ticket desde el *backoffice*.

Sin *real-time*, las opciones son malas: que el usuario pulse F5, o ***polling*** (preguntar cada 5 s desde cada pantalla abierta, aunque no haya cambiado nada). Y si usas un WebSocket, aparecen problemas nuevos: la conexión **se cae** (el metro entra en un túnel, el servidor se reinicia), el servidor la **cierra a propósito** (han cambiado tus hogares), el JWT **no debe ir en la URL**, cinco *components* no deben abrir cinco *sockets*, y el *socket* no debe seguir abierto tras el *logout*.

La respuesta de este módulo: **un solo WebSocket para toda la app que solo avisa de qué ha cambiado**, y TanStack Query, que ya tenía la *cache* montada en el módulo 80, vuelve a pedir lo que la pantalla esté enseñando.

### La idea en una imagen: el *socket* avisa, la API manda los datos

![Del worker a la pantalla: event por WebSocket, invalidation y GET a la API](img/81-sincronizacion.svg)

- **El *socket* no lleva los datos, lleva *events*** ("han cambiado los tickets del hogar 3"). Los datos siguen viniendo de la API REST, con sus *permissions*, sus *serializers* y su formato. No hay dos caminos por los que llegue el mismo dato.
- **`Sincronizacion` traduce cada *event* a una *invalidation***: `tickets_cambiados` → `['hogar', h, 'tickets']`; `movimientos_cambiados` → movimientos, *dashboard* y presupuestos; `categorias_cambiadas` → categorías, y lo que enseña sus nombres (movimientos, *dashboard*, presupuestos). Es el árbol de *query keys* del módulo 80.
- **Invalidar no es recargar a ciegas**: solo se vuelven a pedir las *queries* que alguna pantalla está usando.
- **Al (re)conectar se invalida todo `['hogar']`**: durante la desconexión pudiste perder *events*.
- **La excepción**: el progreso de una importación se escribe directamente en la *cache* (`setQueryData`). Pedir la importación entera en cada 1 % sería absurdo.

Es como el **timbre de casa**: no te trae el paquete, solo te dice que hay algo en la puerta, y vas tú a buscarlo. Si el timbre estuvo estropeado un rato (desconexión), al arreglarlo vas a mirar el buzón por si acaso.

### Una conexión que se cae y vuelve

`TiempoReal` es un Observable que **no termina nunca mientras hay *session***. Para eso distingue dos formas de terminar una conexión:

![repeat tras un cierre limpio, retry con exponential backoff tras una caída](img/81-reconexion.svg)

| El *socket* termina con… | Significa | Operator | Qué hace |
|---|---|---|---|
| `complete` | El servidor cerró a propósito: 4000 (cambiaron tus hogares), 4401 (ticket no válido o caducado) | `repeat` | Reconecta tras 1 s; si vuelve a cerrar sin llegar a `conectado`, 2, 4… hasta 30 s |
| `error` | Algo se rompió: red, servidor reiniciado | `retry` | Reconecta con ***exponential backoff*** (1, 2, 4… hasta 30 s) y vuelve a 1 s cuando funciona (`resetOnSuccess`) |

Quién decide entre los dos: el navegador marca cada cierre con `wasClean`. Si el servidor cerró con un código (`close(4000)`), `wasClean` es `true` y el `webSocket` de RxJS **completa**; si la conexión se cortó sin despedirse (código 1006), es `false` y **da error**. Por eso el *consumer* del módulo 76 hace `accept()` y luego `close(4401)`: rechazar antes del `accept()` sería un *handshake* fallido, que el navegador no distingue de una caída.

### Pruébalo: `repeat` frente a `retry` en 35 líneas

Un WebSocket falso: la primera conexión la cierra el servidor, las dos siguientes se caen y la cuarta funciona. Los tiempos van en milisegundos para que no tengas que esperar.

> 📁 **Dónde:** carpeta nueva `~/cursos/labs/81-socket/` (la crea el primer comando), fuera de Gastos y sin Angular. `npm init -y` le da su propio `package.json`, así que `rxjs` y `tsx` se quedan en su `node_modules/`. Crea ahí `socket.ts` con el código de abajo y ejecútalo con `npx tsx` (ver [Los laboratorios](../00-preparacion/00-entorno.md#los-laboratorios-pruébalo), en el módulo 00).

```bash
mkdir -p ~/cursos/labs/81-socket && cd ~/cursos/labs/81-socket
npm init -y && npm i rxjs@7.8 tsx
# crea socket.ts con el código de abajo
npx tsx socket.ts
```

```ts
// socket.ts — repeat (cierre limpio) frente a retry (caída), como TiempoReal en Gastos
import { defer, ignoreElements, interval, merge, Observable, repeat, retry, Subject, take, takeUntil, tap, timer } from 'rxjs';

const t0 = Date.now();
const log = (m: string) => console.log(`${String(Date.now() - t0).padStart(4)} ms  ${m}`);

// Un WebSocket falso: la 1.ª conexión la cierra el servidor (4000), la 2.ª y la 3.ª se caen, la 4.ª funciona
let intento = 0;
function abrirSocket(): Observable<string> {
  const n = ++intento;
  return new Observable<string>((s) => {
    log(`conexión ${n} abierta (con un ticket nuevo)`);
    const t = setTimeout(() => {
      if (n === 1) { log('  el servidor cierra limpio (4000) → complete'); s.complete(); }
      else if (n <= 3) { log('  se cae la red → error'); s.error(new Error('caída')); }
      else s.next('{"tipo": "conectado"}');
    }, 100);
    return () => clearTimeout(t);
  });
}

const conexion$ = defer(() => {
  const cerrado = new Subject<void>();
  const socket = abrirSocket().pipe(tap({ complete: () => cerrado.next(), error: () => cerrado.next() }));
  const latido = interval(30).pipe(ignoreElements(), takeUntil(cerrado)); // el "ping"; muere con el socket
  return merge(socket, latido);
}).pipe(
  repeat({ delay: () => (log('  repeat: reconecto en 100 ms'), timer(100)) }),
  retry({ delay: (_e, i) => (log(`  retry ${i}: espero ${100 * 2 ** (i - 1)} ms`), timer(100 * 2 ** (i - 1))), resetOnSuccess: true }),
);

conexion$.pipe(take(1)).subscribe((m) => log(`recibido ${m}`));
```

```text
   1 ms  conexión 1 abierta (con un ticket nuevo)
 102 ms    el servidor cierra limpio (4000) → complete
 102 ms    repeat: reconecto en 100 ms
 203 ms  conexión 2 abierta (con un ticket nuevo)
 304 ms    se cae la red → error
 305 ms    retry 1: espero 100 ms
 405 ms  conexión 3 abierta (con un ticket nuevo)
 505 ms    se cae la red → error
 506 ms    retry 2: espero 200 ms
 706 ms  conexión 4 abierta (con un ticket nuevo)
 808 ms  recibido {"tipo": "conectado"}
```

Lo que tienes que ver:

- **`repeat` atiende el `complete` y `retry` el `error`.** Con solo uno de los dos, la app se queda sin *real-time* en el otro caso.
- **Cada intento vuelve a pasar por `defer()`**, así que cada conexión pide su propio ticket. Con el ticket fuera del `defer`, reintentarías con uno ya usado.
- **Rompe algo**: quita `takeUntil(cerrado)` del latido. La salida se queda en "el servidor cierra limpio" y el programa no termina nunca (`Ctrl+C`). `merge` solo completa cuando completan **todos** sus Observables, `interval` no termina nunca, así que `repeat` no llega a enterarse. Por eso el latido de `TiempoReal` lleva `takeUntil(cerrado)` (§1).

### Para qué sirve cada pieza (y qué pasa si falta)

| Pieza | Problema que resuelve | Si la olvidas… |
|---|---|---|
| Ticket de un solo uso (`POST /ws-ticket/`) | El JWT no viaja en la URL del WebSocket | El *access token* acaba en los *logs* de Caddy y en el historial |
| `share()` en `mensajes$` | Un *socket* para toda la app | Un *socket* por cada *component* que haga `subscribe()` |
| `switchMap` sobre `auth.autenticado` | El *socket* vive solo mientras hay *session* | Tras el *logout* el *socket* sigue abierto, con los *events* del usuario anterior |
| `repeat` + `retry` con *backoff* | Reconectar tras un cierre limpio y tras una caída | Sin *real-time* para siempre; o, sin espera, miles de reconexiones contra un servidor caído |
| `invalidateQueries` en `Sincronizacion` | La pantalla se actualiza sola | El usuario pulsa F5, o cada pantalla hace *polling* |
| `setQueryData` para el progreso | La barra avanza sin *requests* | Una *request* por cada mensaje de progreso |
| `@defer (on viewport)` | Chart.js (~200 kB, ~60 kB transferidos) no está en la carga inicial: se descarga al ver el gráfico | Todo el peso del gráfico en la carga inicial, aunque no hagas *scroll* |
| URL firmada para la imagen; `HttpClient` + `blob` para el PDF | `<img src>` y `<a href>` no pueden enviar `Authorization` | Un 401, o una URL pública sin protección |
| *Service worker* que solo cachea la app, no la API | Funciona sin conexión sin enseñar datos viejos | Saldos de hace una semana sin ningún aviso |

### Dónde encaja en Gastos

- **Antes**: el *backend* ya emite todo. El *consumer* de Channels, el `POST /notificaciones/ws-ticket/` y los *events* `*_cambiados` al grupo `hogar_{id}` son del módulo 76. La URL firmada del ticket es del 74, el progreso de la importación del 75, el ETag del *dashboard* del 77, el `202` de los informes del 78 y la API de soporte del 79.
- **Del módulo 80** se apoya en el árbol de *query keys*, el `AuthStore` (`autenticado`) y el `Shell`, que arranca `Sincronizacion` en su constructor.
- **Este módulo** añade `core/tiempo-real/tiempo-real.ts` y `sincronizacion.ts`, la campana (`core/notificaciones/`) y las *features* `tickets/`, `importaciones/`, `dashboard/`, `presupuestos/`, `informes/` y `soporte/`.
- **Después**, el 82 prueba el *real-time* de punta a punta con Playwright (`page.routeWebSocket` corta el *socket*). El 83 hace que Caddy reenvíe `/ws/*` a Django (Channels) y sirve el *build* de producción, el único con *service worker*.

### Compruébalo (sin mirar arriba)

<details>
<summary>1. Pregunta de entrevista: "¿Por qué tu WebSocket manda 'algo ha cambiado' y no los datos nuevos?"</summary>

Porque así hay **una sola *source of truth*** (la API REST, con sus *permissions* y *serializers*) y un solo camino para los datos. Si el *socket* mandara datos, tendrías que mantener dos formatos y fusionar a mano lo que llega con la *cache*. Además, el *event* es pequeño y vale para cualquier pantalla: cada una pide solo lo que enseña.
</details>

<details>
<summary>2. Tu app solo tiene <code>retry</code>. El servidor cierra la conexión con 4000. ¿Qué pasa?</summary>

Nada: el cierre limpio es un `complete`, no un `error`, y `retry` solo reacciona a errores. El Observable termina y la app se queda sin *real-time* hasta que recargues. Hace falta `repeat`.
</details>

<details>
<summary>3. Tres <i>components</i> hacen <code>subscribe()</code> a <code>mensajes$</code>. ¿Cuántos WebSocket se abren? ¿Y si quitas <code>share()</code>?</summary>

Con `share()`, uno. Sin él, tres: el Observable es *cold* y cada `subscribe()` ejecuta su propio `defer()` (tres tickets, tres conexiones).
</details>

<details>
<summary>4. Has perdido la conexión 2 minutos y vuelve. ¿Cómo sabes qué te has perdido?</summary>

No lo sabes, y no hace falta: el mensaje `conectado` invalida todo `['hogar']`, y las pantallas abiertas vuelven a pedir sus datos. Es más simple y más seguro que intentar recuperar los *events* perdidos.
</details>

> **Ahora sí, el detalle.** El WebSocket, `Sincronizacion` y la campana están en §1. Después vienen los tickets con subida con progreso y URL firmada (§2), las importaciones con progreso en directo (§3), el *dashboard* con `@defer` (§4), los presupuestos y la descarga autenticada de informes (§5), la sección de soporte (§6) y la PWA (§7). Si te pierdes, vuelve a las dos imágenes de arriba.

---

> 💡 **Si construiste el módulo 80 paso a paso**, ve recuperando lo que dejaste comentado según llegues a cada pantalla: las *routes* de `app.routes.ts` (y `redirectTo: 'dashboard'` cuando exista el *dashboard*, §4), `Campana` y `Sincronizacion` en el *shell* (§1) y `provideServiceWorker` en `app.config.ts` (§7).

## 1. *Real-time*

### Una conexión para toda la app

`TiempoReal` es el *service* que abre el WebSocket. Primero sus tipos, en `core/tiempo-real/interfaces/` (en `core`, cada área guarda sus tipos en su propia carpeta `interfaces/`):

```typescript
// src/app/core/tiempo-real/interfaces/tiempo-real.models.ts
import { Notificacion } from '../../api/tipos';

/** Mensajes que envía el consumer de Channels (módulo 76). */
export type MensajeWs =
  | { tipo: 'conectado'; no_leidas: number }
  | { tipo: 'pong' }
  | {
      tipo: 'notificacion';
      datos: Pick<
        Notificacion,
        'id' | 'tipo' | 'titulo' | 'mensaje' | 'enlace' | 'hogar' | 'creado'
      >;
    }
  | { tipo: 'evento'; evento: string; hogar: number; datos: Record<string, unknown> };

/** El estado del WebSocket, para enseñarlo en la interfaz. */
export type EstadoConexion = 'desconectado' | 'conectando' | 'conectado';
```

```ts
// src/app/core/tiempo-real/tiempo-real.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service, signal } from '@angular/core';
import { toObservable } from '@angular/core/rxjs-interop';
import {
  defer,
  EMPTY,
  filter,
  finalize,
  ignoreElements,
  interval,
  merge,
  Observable,
  repeat,
  retry,
  share,
  Subject,
  switchMap,
  takeUntil,
  tap,
  timer,
} from 'rxjs';
import { webSocket } from 'rxjs/webSocket';

import { AuthStore } from '../auth/auth-store';
import { APP_CONFIG } from '../config';
import { EstadoConexion, MensajeWs } from './interfaces/tiempo-real.models';

/**
 * La espera antes de reconectar tras un cierre LIMPIO (4000, 4401): 1 s, 2 s, 4 s… hasta 30 s. La cuenta vuelve
 * a cero con cada "conectado". Sin ella, un servidor que cierra siempre con 4401 (la caché de tickets caída)
 * recibiría de cada pestaña un ticket y un socket por segundo, sin fin.
 */
export const esperaTrasCierre = (cierresSeguidos: number) =>
  Math.min(30_000, 1_000 * 2 ** cierresSeguidos);

const urlBase = () => `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

/**
 * Una única conexión WebSocket para toda la app, solo mientras hay sesión:
 * - se autentica con un ticket de un solo uso (el JWT nunca va en la URL, módulo 76);
 * - si el servidor la cierra limpiamente (4000: cambiaron mis hogares; 4401: ticket caducado) reconecta con otro
 *   ticket, con espera creciente si vuelve a pasar sin llegar a conectar (`esperaTrasCierre`);
 * - si se cae, reintenta con espera creciente (1 s, 2 s, 4 s… hasta 30 s);
 * - manda un "ping" cada 25 s para que ningún proxy la cierre por inactividad.
 */
@Service()
export class TiempoReal {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly auth = inject(AuthStore);

  private readonly _estado = signal<EstadoConexion>('desconectado');
  readonly estado = this._estado.asReadonly();
  private cierresSeguidos = 0;

  private readonly conexion$: Observable<MensajeWs> = defer(() => {
    this._estado.set('conectando');
    return this.http.post<{ ticket: string }>(`${this.api}/notificaciones/ws-ticket/`, null);
  }).pipe(
    switchMap(({ ticket }) => {
      const cerrado = new Subject<void>();
      const socket = webSocket<MensajeWs | { accion: 'ping' }>({
        url: `${urlBase()}/notificaciones/?ticket=${ticket}`,
        openObserver: { next: () => this._estado.set('conectado') },
        closeObserver: {
          next: () => {
            this._estado.set('desconectado');
            cerrado.next();
          },
        },
      });
      // ⚠️ El latido muere con el socket (takeUntil). Si no, merge() nunca completaría — interval no
      // termina — y tras un cierre limpio del servidor (4000, 4401) repeat() no llegaría a reconectar.
      const latido = interval(25_000).pipe(
        tap(() => socket.next({ accion: 'ping' })),
        ignoreElements(),
        takeUntil(cerrado),
      );
      return merge(socket, latido) as Observable<MensajeWs>;
    }),
    tap((m) => {
      if (m.tipo === 'conectado') this.cierresSeguidos = 0; // el servidor la aceptó: la siguiente, en 1 s
    }),
    repeat({ delay: () => timer(esperaTrasCierre(this.cierresSeguidos++)) }),
    retry({
      delay: (_e, intento) => timer(Math.min(30_000, 1_000 * 2 ** (intento - 1))),
      resetOnSuccess: true,
    }),
    finalize(() => this._estado.set('desconectado')),
  );

  /** Compartido (`share`): da igual cuántos componentes se suscriban, hay un solo socket. */
  readonly mensajes$: Observable<MensajeWs> = toObservable(this.auth.autenticado).pipe(
    switchMap((conSesion) => (conSesion ? this.conexion$ : EMPTY)),
    share(),
  );

  /** Atajo: solo los eventos de un tipo. */
  eventos(nombre: string) {
    return this.mensajes$.pipe(
      filter(
        (m): m is Extract<MensajeWs, { tipo: 'evento' }> =>
          m.tipo === 'evento' && m.evento === nombre,
      ),
    );
  }
}
```

- **Primero, un ticket** (`POST /notificaciones/ws-ticket/`, módulo 76): el JWT nunca va en la URL. Como cada reconexión empieza por `defer`, cada intento pide **un ticket nuevo** (son de un solo uso y caducan en 30 s).
- **`repeat` y `retry` hacen cosas distintas**: un cierre **limpio** del servidor (`4000`: han cambiado mis hogares; `4401`: ticket no válido) **completa** el Observable y `repeat` reconecta al segundo (y, si el servidor vuelve a cerrar sin llegar a mandar `conectado`, cada vez más tarde, hasta 30 s: `esperaTrasCierre`; sin eso, un 4401 en bucle serían un ticket y un socket por segundo y pestaña); una **caída** (red, servidor reiniciado) es un **error** y `retry` espera cada vez más (*exponential backoff*: 1, 2, 4… hasta 30 s), y vuelve a empezar desde 1 s cuando la conexión funciona (`resetOnSuccess`).
- **Solo con *session***: `toObservable(auth.autenticado)` + `switchMap`: al hacer *logout*, `switchMap` hace *unsubscribe* y el *socket* se cierra; al entrar, se abre.
- **`share()`**: varios *subscribers*, una sola conexión (módulo 46).
- **Latido (*heartbeat*)**: un `ping` cada 25 s evita que un *proxy* intermedio corte una conexión "inactiva".

### De los mensajes a la *cache*

```ts
// src/app/core/tiempo-real/sincronizacion.ts
import { DestroyRef, inject, Service } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router } from '@angular/router';
import { QueryClient } from '@tanstack/angular-query-experimental';

import { Importacion } from '../api/tipos';
import { Avisos } from '../http/avisos';
import { NotificacionesStore } from '../notificaciones/notificaciones-store';
import { TiempoReal } from './tiempo-real';

/**
 * Traduce los mensajes del socket en cambios de estado de la app:
 * - las notificaciones van a la campana y a un aviso con botón "Ver";
 * - los eventos de hogar INVALIDAN la caché de TanStack Query: el socket solo dice "algo ha cambiado"
 *   y las pantallas abiertas vuelven a pedir sus datos a la API (la única fuente de verdad, módulo 25);
 * - el progreso de una importación se escribe directamente en la caché, sin petición.
 */
@Service()
export class Sincronizacion {
  private readonly tiempoReal = inject(TiempoReal);
  private readonly queryClient = inject(QueryClient);
  private readonly notificaciones = inject(NotificacionesStore);
  private readonly avisos = inject(Avisos);
  private readonly router = inject(Router);

  /** Se llama desde el Shell: vive mientras haya sesión y se corta al destruirse. */
  iniciar(destroyRef: DestroyRef) {
    this.tiempoReal.mensajes$.pipe(takeUntilDestroyed(destroyRef)).subscribe((m) => {
      switch (m.tipo) {
        case 'conectado':
          this.notificaciones.fijarNoLeidas(m.no_leidas);
          // al reconectar pudimos perdernos eventos: todo lo visible se revalida
          this.queryClient.invalidateQueries({ queryKey: ['hogar'] });
          break;
        case 'notificacion':
          this.notificaciones.recibir(m.datos);
          this.queryClient.invalidateQueries({ queryKey: ['notificaciones'] }); // la página, si está abierta
          this.avisos
            .conAccion(m.datos.titulo, m.datos.enlace ? 'Ver' : undefined)
            .subscribe(() => this.router.navigateByUrl(m.datos.enlace));
          break;
        case 'evento':
          this.alEvento(m.hogar, m.evento, m.datos);
          break;
      }
    });
  }

  private alEvento(hogar: number, evento: string, datos: Record<string, unknown>) {
    const invalidar = (...recursos: string[]) =>
      recursos.forEach((r) =>
        this.queryClient.invalidateQueries({ queryKey: ['hogar', hogar, r] }),
      );
    switch (evento) {
      case 'movimientos_cambiados':
        invalidar('movimientos', 'dashboard', 'presupuestos');
        break;
      case 'categorias_cambiadas': // una creada, cambiada o borrada por otro miembro: su nombre sale en las tres
        invalidar('categorias', 'movimientos', 'dashboard', 'presupuestos');
        break;
      case 'tickets_cambiados':
        invalidar('tickets');
        break;
      case 'importaciones_cambiadas':
        invalidar('importaciones');
        break;
      case 'informes_cambiados': // uno nuevo o regenerado: la lista de "Informes" se refresca sola
        invalidar('informes');
        break;
      case 'importacion_progreso':
        this.queryClient.setQueryData<Importacion>(
          ['hogar', hogar, 'importaciones', datos['id']],
          (actual) => (actual ? { ...actual, progreso: datos['progreso'] as number } : actual),
        );
        break;
    }
  }
}
```

Es la pieza que hace que **la app entera esté al día sin recargar**:

| Mensaje | Efecto |
|---|---|
| `conectado` | Contador de la campana; y como mientras estábamos desconectados pudimos perder *events*, se **revalida todo** lo del hogar |
| `notificacion` | A la campana y un aviso con botón "Ver" que navega al `enlace`; e invalida `['notificaciones']`, por si la página de notificaciones está abierta |
| `evento: movimientos_cambiados` | Invalida movimientos, *dashboard* y presupuestos del hogar: las pantallas abiertas vuelven a pedir sus datos |
| `evento: categorias_cambiadas` | Una categoría creada, cambiada o borrada por otro miembro (el *backend* lo emite desde `post_save`/`post_delete` de `Categoria`, módulo 76): invalida categorías, movimientos, *dashboard* y presupuestos. Sin él, una categoría nueva no aparecería en el selector hasta el `staleTime` del catálogo (5 minutos) |
| `evento: tickets_cambiados` / `importaciones_cambiadas` / `informes_cambiados` | Invalida tickets / importaciones / informes |
| `evento: importacion_progreso` | Escribe el progreso **directamente en la *cache*** (`setQueryData`): la barra avanza sin una sola *request* |

Invalidar no es recargar a ciegas: TanStack Query solo vuelve a pedir las *queries* **que alguna pantalla esté usando**; el resto queda marcado como antiguo (*stale*) y se pedirá cuando se necesite.

### La campana

```ts
// src/app/core/notificaciones/notificaciones-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Notificacion, PaginaCursor } from '../api/tipos';
import { rutaRelativa } from '../api/url';
import { APP_CONFIG } from '../config';

@Service()
export class NotificacionesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  pagina(siguiente: string | null, soloNoLeidas = false) {
    if (siguiente) return this.http.get<PaginaCursor<Notificacion>>(rutaRelativa(siguiente));
    return this.http.get<PaginaCursor<Notificacion>>(`${this.api}/notificaciones/`, {
      params: soloNoLeidas ? { leida: false } : {},
    });
  }

  noLeidas() {
    return this.http.get<{ no_leidas: number }>(`${this.api}/notificaciones/no-leidas/`);
  }

  leer(id: number) {
    return this.http.post<void>(`${this.api}/notificaciones/${id}/leer/`, null);
  }

  leerTodas() {
    return this.http.post<{ actualizadas: number }>(`${this.api}/notificaciones/leer-todas/`, {});
  }
}
```

Lo que llega por el socket, con su tipo en `interfaces/`:

```typescript
// src/app/core/notificaciones/interfaces/notificaciones.models.ts
import { MensajeWs } from '../../tiempo-real/interfaces/tiempo-real.models';

/** Una notificación tal como llega por el WebSocket (módulo 76). */
export type NotificacionRecibida = Extract<MensajeWs, { tipo: 'notificacion' }>['datos'];
```

```ts
// src/app/core/notificaciones/notificaciones-store.ts
import { inject } from '@angular/core';
import { patchState, signalStore, withHooks, withMethods, withState } from '@ngrx/signals';
import { firstValueFrom } from 'rxjs';

import { FinDeSesion } from '../auth/fin-de-sesion';
import { NotificacionRecibida } from './interfaces/notificaciones.models';
import { NotificacionesApi } from './notificaciones-api';

/** La campana: contador de no leídas y las últimas recibidas por el socket. */
export const NotificacionesStore = signalStore(
  { providedIn: 'root' },
  withState({ noLeidas: 0, recientes: [] as NotificacionRecibida[] }),
  withMethods((store, api = inject(NotificacionesApi)) => ({
    /** Al cerrar la sesión: ni el contador ni los títulos del usuario anterior. */
    vaciar() {
      patchState(store, { noLeidas: 0, recientes: [] });
    },
    fijarNoLeidas(noLeidas: number) {
      patchState(store, { noLeidas });
    },
    recibir(n: NotificacionRecibida) {
      patchState(store, (s) => ({
        noLeidas: s.noLeidas + 1,
        recientes: [n, ...s.recientes].slice(0, 10),
      }));
    },
    async leer(id: number) {
      patchState(store, (s) => ({
        noLeidas: Math.max(0, s.noLeidas - 1),
        recientes: s.recientes.filter((n) => n.id !== id),
      }));
      await firstValueFrom(api.leer(id));
    },
    async leerTodas() {
      patchState(store, { noLeidas: 0, recientes: [] });
      await firstValueFrom(api.leerTodas());
    },
  })),
  withHooks({
    onInit(store, finDeSesion = inject(FinDeSesion)) {
      finDeSesion.cerrada$.subscribe(() => store.vaciar());
    },
  }),
);
```

```ts
// src/app/core/notificaciones/campana/campana.ts
import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatBadgeModule } from '@angular/material/badge';
import { MatButtonModule } from '@angular/material/button';
import { MatDividerModule } from '@angular/material/divider';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Router, RouterLink } from '@angular/router';

import { TiempoReal } from '../../tiempo-real/tiempo-real';
import { NotificacionesStore } from '../notificaciones-store';

@Component({
  selector: 'app-campana',
  imports: [
    DatePipe,
    RouterLink,
    MatBadgeModule,
    MatButtonModule,
    MatIconModule,
    MatMenuModule,
    MatDividerModule,
    MatTooltipModule,
  ],
  templateUrl: './campana.html',
})
export class Campana {
  protected readonly store = inject(NotificacionesStore);
  protected readonly tiempoReal = inject(TiempoReal);
  private readonly router = inject(Router);

  protected abrir(id: number, enlace: string) {
    this.store.leer(id);
    if (enlace) this.router.navigateByUrl(enlace);
  }
}
```

```html
<!-- src/app/core/notificaciones/campana/campana.html -->
<button
  mat-icon-button
  [matMenuTriggerFor]="menu"
  [matBadge]="store.noLeidas() || null"
  matBadgeColor="warn"
  [matTooltip]="
    tiempoReal.estado() === 'conectado'
      ? 'Notificaciones'
      : 'Notificaciones (sin conexión en tiempo real)'
  "
  [attr.aria-label]="'Notificaciones: ' + store.noLeidas() + ' sin leer'"
>
  <mat-icon>{{
    tiempoReal.estado() === 'conectado' ? 'notifications' : 'notifications_off'
  }}</mat-icon>
</button>
<mat-menu #menu="matMenu" xPosition="before" class="!max-w-sm">
  @for (n of store.recientes(); track n.id) {
    <button mat-menu-item (click)="abrir(n.id, n.enlace)">
      <span class="block font-medium">{{ n.titulo }}</span>
      <span class="block text-xs text-texto-suave">{{ n.creado | date: 'short' }}</span>
    </button>
  } @empty {
    <p class="px-4 py-2 text-sm text-texto-suave">No hay avisos nuevos.</p>
  }
  <mat-divider />
  <a mat-menu-item routerLink="/notificaciones"><mat-icon>list</mat-icon> Ver todas</a>
  @if (store.noLeidas()) {
    <button mat-menu-item (click)="store.leerTodas()">
      <mat-icon>done_all</mat-icon> Marcar todas como leídas
    </button>
  }
</mat-menu>
```

```ts
// src/app/features/notificaciones/pages/notificaciones/notificaciones.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { Router } from '@angular/router';
import { injectInfiniteQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Notificacion } from '../../../../core/api/tipos';
import { NotificacionesApi } from '../../../../core/notificaciones/notificaciones-api';
import { NotificacionesStore } from '../../../../core/notificaciones/notificaciones-store';

@Component({
  selector: 'app-notificaciones',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  templateUrl: './notificaciones.html',
})
export default class Notificaciones {
  private readonly api = inject(NotificacionesApi);
  private readonly store = inject(NotificacionesStore);
  private readonly router = inject(Router);
  private readonly queryClient = inject(QueryClient);

  protected readonly consulta = injectInfiniteQuery(() => ({
    queryKey: ['notificaciones'],
    queryFn: ({ pageParam }) => lastValueFrom(this.api.pagina(pageParam)),
    initialPageParam: null as string | null,
    getNextPageParam: (p) => p.next,
  }));
  protected readonly lista = computed(
    () => this.consulta.data()?.pages.flatMap((p) => p.results) ?? [],
  );

  protected async abrir(n: Notificacion) {
    if (!n.leida) await this.store.leer(n.id);
    await this.queryClient.invalidateQueries({ queryKey: ['notificaciones'] });
    if (n.enlace) this.router.navigateByUrl(n.enlace);
  }

  protected async leerTodas() {
    await this.store.leerTodas();
    await this.queryClient.invalidateQueries({ queryKey: ['notificaciones'] });
  }
}
```

```html
<!-- src/app/features/notificaciones/pages/notificaciones/notificaciones.html -->
<div class="mb-4 flex items-center justify-between">
  <h1 class="text-2xl font-medium">Notificaciones</h1>
  <button mat-button (click)="leerTodas()">
    <mat-icon>done_all</mat-icon> Marcar todas como leídas
  </button>
</div>
<ul class="divide-y">
  @for (n of lista(); track n.id) {
    <li>
      <button
        class="flex w-full items-start gap-3 p-3 text-left hover:bg-superficie-alta"
        (click)="abrir(n)"
      >
        <span
          class="mt-2 inline-block size-2 shrink-0 rounded-full"
          [class.bg-primario]="!n.leida"
        ></span>
        <span class="flex-1">
          <span class="block" [class.font-medium]="!n.leida">{{ n.titulo }}</span>
          @if (n.mensaje) {
            <span class="block text-sm text-texto-suave">{{ n.mensaje }}</span>
          }
          <span class="block text-xs text-texto-suave">{{ n.creado | date: 'short' }}</span>
        </span>
      </button>
    </li>
  }
</ul>
@if (consulta.hasNextPage()) {
  <button
    mat-button
    class="mt-2"
    (click)="consulta.fetchNextPage()"
    [disabled]="consulta.isFetchingNextPage()"
  >
    Ver más
  </button>
}
```

- **Dos fuentes, dos herramientas**: el contador y las 10 últimas son *state* de cliente que escribe el *socket* (`NotificacionesStore`, un SignalStore); la página "Ver todas" son datos del servidor (TanStack Query, `injectInfiniteQuery`).
- **`leer` es optimista**: baja el contador antes de la *request*. Si falla, el siguiente `conectado` lo corrige, porque trae `no_leidas` del servidor.
- ***Cursor pagination***: la API devuelve en `next` la URL absoluta de la página siguiente; `rutaRelativa` le quita el origen para que la *request* pase por el *proxy* y los *interceptors*.
- **Al cerrar la sesión, `vaciar()`**: el *store* escucha `FinDeSesion` (módulo 80) y olvida el contador y los títulos del usuario anterior.

En el *shell* (módulo 80) ya estaban `<app-campana />` en la barra y, en el *constructor*, `inject(Sincronizacion).iniciar(inject(DestroyRef))`: la *subscription* vive lo que vive el *shell* y `takeUntilDestroyed` la corta al hacer *logout* (módulo 48).

## 2. Tickets

Dos pantallas: la lista con la subida (`tickets`) y la revisión de un ticket (`revisar-ticket`). Lo que ve y puede hacer el usuario depende del estado (los textos son los de `shared/components/estado-ticket`):

| Estado | Texto | Qué puede hacer el usuario |
|---|---|---|
| `pendiente` | En cola | esperar |
| `procesando` | Leyendo… | esperar |
| `revisar` | Revisar | corregir lo que propuso la IA y confirmar, o volver a procesar |
| `procesado` | Listo | ver el gasto creado |
| `error` | Error | volver a procesar |

```ts
// src/app/features/tickets/tickets.routes.ts
import { Routes } from '@angular/router';

/** /hogares/:hogarId/tickets/… */
export default [
  { path: '', loadComponent: () => import('./pages/tickets/tickets') },
  { path: ':ticketId', loadComponent: () => import('./pages/revisar-ticket/revisar-ticket') },
] satisfies Routes;
```

```ts
// src/app/features/tickets/interfaces/tickets.models.ts
import { Ticket } from '../../../core/api/tipos';

/** Los tipos de la API que usan los components de tickets (que no ven core/: los reciben de aquí). */
export type { Cuenta, Ticket } from '../../../core/api/tipos';

/** Lo que pide SubirTicket a su page: subir este archivo a esta cuenta. */
export interface TicketParaSubir {
  cuenta: number;
  archivo: File;
}

/** Cómo va una subida: el porcentaje enviado y, al final, el ticket creado. */
export type EventoSubida =
  { tipo: 'progreso'; porcentaje: number } | { tipo: 'subido'; ticket: Ticket };

/** Lo que la IA leyó del ticket (`ticket.datos_ia`, un JSON libre en la API, módulo 74). */
export interface DatosIa {
  comercio?: string;
  fecha?: string | null;
  total?: string | null;
  lineas?: { descripcion: string; cantidad: string; precio_unitario: string }[];
}
```

```ts
// src/app/features/tickets/services/tickets-api.ts
import { HttpClient, HttpEventType } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { filter, map, Observable } from 'rxjs';

import { ConfirmarTicket, Pagina, Ticket } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { EventoSubida } from '../interfaces/tickets.models';

@Service()
export class TicketsApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly base = (h: number) => `${this.api}/hogares/${h}/tickets`;

  listar(hogarId: number, estado: string | undefined, pagina: number) {
    return this.http.get<Pagina<Ticket>>(`${this.base(hogarId)}/`, {
      params: { ...(estado ? { estado } : {}), page: pagina },
    });
  }

  detalle(hogarId: number, id: number) {
    return this.http.get<Ticket>(`${this.base(hogarId)}/${id}/`);
  }

  /**
   * Multipart con eventos de progreso (necesita withXhr en provideHttpClient, módulo 51). Los HttpEvent se quedan
   * aquí: quien sube recibe el porcentaje y, al final, el ticket.
   */
  subir(hogarId: number, cuenta: number, archivo: File): Observable<EventoSubida> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    datos.append('cuenta', String(cuenta));
    // sin Content-Type a mano: con FormData lo pone el navegador, con su "boundary"
    return this.http
      .post<Ticket>(`${this.base(hogarId)}/`, datos, { reportProgress: true, observe: 'events' })
      .pipe(
        map((ev): EventoSubida | null => {
          if (ev.type === HttpEventType.UploadProgress && ev.total)
            return { tipo: 'progreso', porcentaje: Math.round((100 * ev.loaded) / ev.total) };
          if (ev.type === HttpEventType.Response) return { tipo: 'subido', ticket: ev.body! };
          return null;
        }),
        filter((ev): ev is EventoSubida => ev !== null),
      );
  }

  urlArchivo(hogarId: number, id: number) {
    return this.http.get<{ url: string }>(`${this.base(hogarId)}/${id}/archivo/`);
  }

  confirmar(hogarId: number, id: number, datos: ConfirmarTicket) {
    return this.http.post<Ticket>(`${this.base(hogarId)}/${id}/confirmar/`, datos);
  }

  reprocesar(hogarId: number, id: number, repetirOcr = false) {
    return this.http.post<Ticket>(`${this.base(hogarId)}/${id}/reprocesar/`, {
      repetir_ocr: repetirOcr,
    });
  }

  borrar(hogarId: number, id: number) {
    return this.http.delete<void>(`${this.base(hogarId)}/${id}/`);
  }
}
```

```ts
// src/app/features/tickets/services/consultas.ts
export const clavesTickets = {
  lista: (hogarId: number, estado: string | undefined, pagina: number) =>
    ['hogar', hogarId, 'tickets', 'lista', estado ?? 'todos', pagina] as const,
  detalle: (hogarId: number, id: number) => ['hogar', hogarId, 'tickets', id] as const,
};
```

```ts
// src/app/shared/components/estado-ticket/estado-ticket.ts
import { Component, computed, input } from '@angular/core';

const ESTADOS: Record<string, { texto: string; clase: string }> = {
  pendiente: { texto: 'En cola', clase: 'bg-neutral-200 text-neutral-800' },
  procesando: { texto: 'Leyendo…', clase: 'bg-sky-100 text-sky-900 animate-pulse' },
  revisar: { texto: 'Revisar', clase: 'bg-amber-100 text-amber-900' },
  procesado: { texto: 'Listo', clase: 'bg-emerald-100 text-emerald-900' },
  error: { texto: 'Error', clase: 'bg-red-100 text-red-900' },
};

@Component({
  selector: 'app-estado-ticket',
  templateUrl: './estado-ticket.html',
})
export class EstadoTicket {
  readonly estado = input.required<string>();
  protected readonly info = computed(
    () => ESTADOS[this.estado()] ?? { texto: this.estado(), clase: '' },
  );
}
```

```html
<!-- src/app/shared/components/estado-ticket/estado-ticket.html -->
<span class="rounded-full px-2 py-0.5 text-xs font-medium" [class]="info().clase">{{
  info().texto
}}</span>
```

```ts
// src/app/features/tickets/components/subir-ticket/subir-ticket.ts
import { Component, computed, input, linkedSignal, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';

import { Cuenta, TicketParaSubir } from '../../interfaces/tickets.models';

const TIPOS = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'];
const MAXIMO = 10 * 1024 * 1024;

/**
 * Foto desde la cámara del móvil o archivo arrastrado, con barra de progreso real de la subida. Presentacional:
 * comprueba el archivo y pide a su page que lo suba (`subir`); la page le pasa el progreso y el error del servidor.
 */
@Component({
  selector: 'app-subir-ticket',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MatSelectModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  templateUrl: './subir-ticket.html',
})
export class SubirTicket {
  readonly cuentas = input.required<Cuenta[]>();
  readonly progreso = input<number | null>(null); // null: no hay subida en marcha
  readonly errorSubida = input<string | null>(null); // lo que contestó la API
  readonly subir = output<TicketParaSubir>();

  /** linkedSignal: por defecto la primera cuenta; el usuario puede cambiarla; si cambian las cuentas, se recalcula. */
  protected readonly cuenta = linkedSignal<number | null>(() => this.cuentas()[0]?.id ?? null);
  protected readonly subiendo = computed(() => this.progreso() !== null);
  private readonly errorArchivo = signal<string | null>(null);
  protected readonly error = computed(() => this.errorArchivo() ?? this.errorSubida());
  protected readonly arrastrando = signal(false);

  protected soltar(e: DragEvent) {
    e.preventDefault();
    this.arrastrando.set(false);
    this.elegir(e.dataTransfer?.files ?? null);
  }

  protected elegir(archivos: FileList | null) {
    const archivo = archivos?.[0];
    if (!archivo) return;
    if (!this.cuenta()) return this.errorArchivo.set('Elige primero la cuenta.');
    // validación en el cliente = mejor experiencia; la de verdad es la del servidor (firmas, módulo 74)
    if (!TIPOS.includes(archivo.type)) return this.errorArchivo.set('Sube una foto o un PDF.');
    if (archivo.size > MAXIMO)
      return this.errorArchivo.set('El archivo no puede superar los 10 MB.');
    this.errorArchivo.set(null);
    this.subir.emit({ cuenta: this.cuenta()!, archivo });
  }
}
```

```html
<!-- src/app/features/tickets/components/subir-ticket/subir-ticket.html -->
<div
  class="flex flex-wrap items-center gap-3 rounded-xl border-2 border-dashed p-4"
  [class.border-primario]="arrastrando()"
  (dragover)="$event.preventDefault(); arrastrando.set(true)"
  (dragleave)="arrastrando.set(false)"
  (drop)="soltar($event)"
>
  <mat-form-field subscriptSizing="dynamic" class="w-48">
    <mat-label>Cuenta</mat-label>
    <select
      #selectorCuenta
      matNativeControl
      [value]="cuenta() ?? ''"
      (change)="cuenta.set(+selectorCuenta.value)"
    >
      @for (c of cuentas(); track c.id) {
        <option [value]="c.id">{{ c.nombre }}</option>
      }
    </select>
  </mat-form-field>
  <!-- capture="environment": en el móvil abre directamente la cámara trasera -->
  <input
    #selector
    type="file"
    accept="image/*,application/pdf"
    capture="environment"
    hidden
    (change)="elegir(selector.files); selector.value = ''"
  />
  <button
    mat-flat-button
    type="button"
    [disabled]="subiendo() || !cuenta()"
    (click)="selector.click()"
  >
    <mat-icon>photo_camera</mat-icon> Hacer foto o elegir archivo
  </button>
  <span class="text-sm text-texto-suave"
    >…o arrastra aquí el ticket (JPEG, PNG, WebP o PDF, hasta 10 MB)</span
  >
  @if (progreso() !== null) {
    <mat-progress-bar
      class="w-full"
      [mode]="progreso()! < 100 ? 'determinate' : 'indeterminate'"
      [value]="progreso()"
      aria-label="Subida del ticket"
    />
    <span class="text-sm" aria-live="polite">{{
      progreso()! < 100 ? 'Subiendo ' + progreso() + ' %' : 'Guardando…'
    }}</span>
  }
  @if (error()) {
    <p role="alert" class="w-full text-sm text-error">{{ error() }}</p>
  }
</div>
```

- **`capture="environment"`**: en el móvil, el botón abre directamente la **cámara trasera**; en el escritorio, el selector de archivos. Y además se puede **arrastrar** el archivo a la zona.
- **Progreso real de subida (*upload progress*)** con `reportProgress` y `observe: 'events'`, gracias a `withXhr()` (módulo 80). `TicketsApi.subir` traduce los `HttpEvent` a un `EventoSubida` de la *feature* (el porcentaje y, al final, el ticket): nadie fuera del *service* sabe de `HttpEventType`. Al llegar al 100 % la barra pasa a indeterminada ("Guardando…"): el archivo ya subió, pero el servidor aún responde.
- **`SubirTicket` es *presentational***: comprueba el archivo (tipo y tamaño, para la experiencia; la verdad la tiene el servidor) y emite `subir` con la cuenta y el archivo. La *page* sube con su *service* y le devuelve `progreso` y `errorSubida` por `input()`.
- **`linkedSignal`** para la cuenta: por defecto la primera, el usuario puede cambiarla y, si cambia la lista de cuentas, vuelve a calcularse (módulo 41).

```ts
// src/app/features/tickets/pages/tickets/tickets.ts
import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  DestroyRef,
  inject,
  input,
  linkedSignal,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorModule } from '@angular/material/paginator';
import { Router, RouterLink } from '@angular/router';
import { injectQuery, keepPreviousData, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Ticket } from '../../../../core/api/tipos';
import { opcionesCuentas } from '../../../../core/hogar/consultas';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { ErrorApi } from '../../../../core/http/errores';
import { EstadoTicket } from '../../../../shared/components/estado-ticket/estado-ticket';
import { Importe } from '../../../../shared/components/importe/importe';
import { SubirTicket } from '../../components/subir-ticket/subir-ticket';
import { TicketParaSubir } from '../../interfaces/tickets.models';
import { clavesTickets } from '../../services/consultas';
import { TicketsApi } from '../../services/tickets-api';

@Component({
  selector: 'app-tickets',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatChipsModule,
    MatIconModule,
    MatPaginatorModule,
    EstadoTicket,
    Importe,
    SubirTicket,
  ],
  templateUrl: './tickets.html',
})
export default class Tickets {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(TicketsApi);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly queryClient = inject(QueryClient);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  readonly estado = input<string>(); // ?estado=revisar
  protected readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly cuentas = injectQuery(() => opcionesCuentas(this.hogaresApi, this.hogarId()));
  /** La API pagina de 20 en 20 (PaginacionEstandar): cambiar de filtro vuelve a la primera. */
  protected readonly POR_PAGINA = 20;
  protected readonly pagina = linkedSignal({ source: this.estado, computation: () => 1 });
  /** Se actualiza sola: el evento "tickets_cambiados" del socket invalida ['hogar', h, 'tickets'] (Sincronizacion). */
  protected readonly tickets = injectQuery(() => ({
    queryKey: clavesTickets.lista(this.hogarId(), this.estado(), this.pagina()),
    queryFn: () => lastValueFrom(this.api.listar(this.hogarId(), this.estado(), this.pagina())),
    placeholderData: keepPreviousData, // al cambiar de página, la anterior sigue a la vista hasta que llega
  }));

  protected comercio(t: Ticket) {
    const datos = t.datos_ia as { comercio?: string } | null;
    return (
      datos?.comercio ||
      (t.estado === 'pendiente' || t.estado === 'procesando' ? 'Procesando ticket…' : 'Ticket')
    );
  }

  protected filtrar(estado: string) {
    this.router.navigate([], { queryParams: { estado: estado || null } }); // "atrás" vuelve al filtro anterior
  }

  // ── Subir un ticket: SubirTicket pide, la page sube con su service y le pasa el progreso y el error
  protected readonly progreso = signal<number | null>(null);
  protected readonly errorSubida = signal<string | null>(null);

  protected subir({ cuenta, archivo }: TicketParaSubir) {
    this.errorSubida.set(null);
    this.progreso.set(0);
    this.api
      .subir(this.hogarId(), cuenta, archivo)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (ev) => {
          if (ev.tipo === 'progreso') return this.progreso.set(ev.porcentaje);
          this.progreso.set(null);
          this.queryClient.invalidateQueries({ queryKey: ['hogar', this.hogarId(), 'tickets'] });
        },
        error: (e: unknown) => {
          this.progreso.set(null);
          this.errorSubida.set(
            e instanceof ErrorApi
              ? (Object.values(e.errores)[0]?.[0] ?? e.titulo)
              : 'No se pudo subir.',
          );
        },
      });
  }
}
```

```html
<!-- src/app/features/tickets/pages/tickets/tickets.html -->
<h1 class="mb-4 text-2xl font-medium">Tickets</h1>
@if (store.puedeEditar()) {
  <app-subir-ticket
    [cuentas]="cuentas.data() ?? []"
    [progreso]="progreso()"
    [errorSubida]="errorSubida()"
    (subir)="subir($event)"
  />
}

<mat-chip-listbox
  class="my-4"
  aria-label="Filtrar por estado"
  [value]="estado() ?? ''"
  (change)="filtrar($event.value)"
>
  <mat-chip-option value="">Todos</mat-chip-option>
  <mat-chip-option value="revisar">Por revisar</mat-chip-option>
  <mat-chip-option value="error">Con error</mat-chip-option>
</mat-chip-listbox>

<ul class="grid gap-2">
  @for (t of tickets.data()?.results ?? []; track t.id) {
    <li>
      <a
        [routerLink]="[t.id]"
        class="flex items-center gap-3 rounded-lg border p-3 hover:bg-superficie-alta"
      >
        <mat-icon class="text-texto-suave">{{
          t.tipo === 'application/pdf' ? 'picture_as_pdf' : 'receipt'
        }}</mat-icon>
        <span class="min-w-0 flex-1">
          <span class="block truncate">{{ comercio(t) }}</span>
          <span class="block text-xs text-texto-suave"
            >{{ t.creado | date: 'short' }} · {{ t.nombre_original }}</span
          >
        </span>
        @if (t.movimiento) {
          <app-importe [valor]="t.movimiento.importe" />
        }
        <app-estado-ticket [estado]="t.estado" />
      </a>
    </li>
  } @empty {
    @if (tickets.isSuccess()) {
      <p class="text-texto-suave">No hay tickets.</p>
    }
  }
</ul>
@if ((tickets.data()?.count ?? 0) > POR_PAGINA) {
  <mat-paginator
    [length]="tickets.data()?.count ?? 0"
    [pageSize]="POR_PAGINA"
    [pageIndex]="pagina() - 1"
    (page)="pagina.set($event.pageIndex + 1)"
    hidePageSize
  />
}
```

- **La *page* sube**: `subir()` llama a `TicketsApi`, va pasando el porcentaje a `SubirTicket` y, al terminar, invalida `['hogar', h, 'tickets']`. `takeUntilDestroyed` corta la subida si se sale de la pantalla.
- **Dos *routes*, un archivo**: `tickets.routes.ts` monta la lista (`''`) y el detalle (`':ticketId'`), y `app.routes.ts` carga la *feature* con `loadChildren`.
- **La lista pagina.** La API devuelve 20 por página (`PaginacionEstandar`): sin paginador, el ticket número 21 no se vería nunca. `mat-paginator` sale solo cuando hay más de 20, la página entra en la clave de la *query* (la invalidación por prefijo `['hogar', h, 'tickets']` la sigue cubriendo) y `keepPreviousData` deja la página anterior a la vista mientras llega la nueva. `pagina` es un `linkedSignal` del filtro: cambiar a "Por revisar" vuelve a la primera. Las importaciones, igual. Lo prueba `tickets.spec.ts`.

![Subida de tickets y lista con estados](img/81-tickets.png)

```ts
// src/app/features/tickets/pages/revisar-ticket/revisar-ticket.ts
import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, numberAttribute, signal } from '@angular/core';
import { form, FormField, FormRoot, min, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { RouterLink } from '@angular/router';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { Ticket } from '../../../../core/api/tipos';
import { opcionesCategorias } from '../../../../core/hogar/consultas';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { Avisos } from '../../../../core/http/avisos';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { EstadoTicket } from '../../../../shared/components/estado-ticket/estado-ticket';
import { Importe } from '../../../../shared/components/importe/importe';
import { SelectorCategoria } from '../../../../shared/components/selector-categoria/selector-categoria';
import { DatosIa } from '../../interfaces/tickets.models';
import { clavesTickets } from '../../services/consultas';
import { TicketsApi } from '../../services/tickets-api';

@Component({
  selector: 'app-revisar-ticket',
  imports: [
    DatePipe,
    DecimalPipe,
    RouterLink,
    FormField,
    FormRoot,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
    EstadoTicket,
    Importe,
    SelectorCategoria,
  ],
  templateUrl: './revisar-ticket.html',
})
export default class RevisarTicket {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(TicketsApi);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  readonly ticketId = input.required({ transform: numberAttribute }); // :ticketId de la ruta
  private readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly ticket = injectQuery(() => ({
    queryKey: clavesTickets.detalle(this.hogarId(), this.ticketId()),
    queryFn: () => lastValueFrom(this.api.detalle(this.hogarId(), this.ticketId())),
  }));
  /**
   * URL firmada y temporal (S3/R2): se pide aparte, y se renueva cada 4 minutos (caduca en 5) aunque la pantalla
   * siga abierta: staleTime solo la marcaría como antigua, y el enlace "Abrir el PDF" pulsado a los 6 minutos
   * llevaría a una URL caducada (un 403 del S3).
   */
  protected readonly imagen = injectQuery(() => ({
    queryKey: ['hogar', this.hogarId(), 'tickets', this.ticketId(), 'archivo'],
    queryFn: () => lastValueFrom(this.api.urlArchivo(this.hogarId(), this.ticketId())),
    staleTime: 4 * 60_000,
    refetchInterval: 4 * 60_000,
  }));
  private readonly categorias = injectQuery(() =>
    opcionesCategorias(this.hogaresApi, this.hogarId()),
  );
  protected readonly gastos = computed(() =>
    (this.categorias.data() ?? []).filter((c) => !c.es_ingreso),
  );

  private readonly datosIa = computed(() => (this.ticket.data()?.datos_ia ?? {}) as DatosIa);
  protected readonly lineas = computed(() => this.datosIa().lineas ?? []);

  protected readonly modelo = signal({
    concepto: '',
    fecha: '',
    total: null as number | null,
    categoria: null as number | null,
  });

  constructor() {
    // Rellena el formulario con lo que propuso la IA (o con el gasto ya creado) cuando llega el ticket
    effect(() => {
      const t = this.ticket.data();
      if (!t) return;
      const ia = this.datosIa();
      this.modelo.set({
        concepto: t.movimiento?.concepto ?? ia.comercio ?? '',
        fecha: t.movimiento?.fecha ?? ia.fecha ?? '',
        total: t.movimiento
          ? Math.abs(Number(t.movimiento.importe))
          : ia.total
            ? Number(ia.total)
            : null,
        categoria: t.movimiento?.categoria ?? null,
      });
    });
  }

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.concepto);
      required(r.fecha);
      required(r.total, { message: 'Indica el total' });
      min(r.total, 0.01);
    },
    {
      submission: {
        action: async (f) => {
          const m = this.modelo();
          try {
            await firstValueFrom(
              this.api.confirmar(this.hogarId(), this.ticketId(), {
                concepto: m.concepto,
                fecha: m.fecha,
                total: m.total!.toFixed(2),
                categoria: m.categoria,
              }),
            );
            this.avisos.exito('Gasto confirmado');
            await this.queryClient.invalidateQueries({
              queryKey: ['hogar', this.hogarId(), 'tickets'],
            });
            return null;
          } catch (e) {
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );

  protected readonly reprocesar = injectMutation(() => ({
    mutationFn: () => lastValueFrom(this.api.reprocesar(this.hogarId(), this.ticketId())),
    onSuccess: (t: Ticket) => {
      this.queryClient.setQueryData(clavesTickets.detalle(this.hogarId(), t.id), t);
      this.avisos.exito('Procesando de nuevo; te avisaremos al terminar');
    },
  }));
}
```

```html
<!-- src/app/features/tickets/pages/revisar-ticket/revisar-ticket.html -->
<a mat-button routerLink=".." class="mb-2"><mat-icon>arrow_back</mat-icon> Tickets</a>
@if (ticket.data(); as t) {
  <div class="grid gap-4 md:grid-cols-2">
    <mat-card>
      @if (imagen.data(); as img) {
        @if (t.tipo === 'application/pdf') {
          <a mat-stroked-button [href]="img.url" target="_blank" class="m-4"
            ><mat-icon>picture_as_pdf</mat-icon> Abrir el PDF</a
          >
        } @else {
          <img
            [src]="img.url"
            alt="Foto del ticket"
            class="max-h-[70vh] w-full rounded-t-xl object-contain"
          />
        }
      }
      <mat-card-content class="mt-3">
        <p class="flex items-center gap-2">
          <app-estado-ticket [estado]="t.estado" /> subido el {{ t.creado | date: 'short' }}
        </p>
        @if (t.error) {
          <p class="mt-2 whitespace-pre-line text-sm text-error">{{ t.error }}</p>
        }
        @if (lineas().length) {
          <table class="mt-3 w-full text-sm">
            @for (l of lineas(); track $index) {
              <tr class="border-b">
                <td class="py-1">{{ +l.cantidad | number: '1.0-3' }} × {{ l.descripcion }}</td>
                <td class="text-right"><app-importe [valor]="l.precio_unitario" /></td>
              </tr>
            }
          </table>
        }
      </mat-card-content>
    </mat-card>

    <mat-card>
      <mat-card-header
        ><mat-card-title>{{
          t.estado === 'revisar' ? 'Revisa y confirma' : 'Datos del gasto'
        }}</mat-card-title></mat-card-header
      >
      <mat-card-content>
        @if (t.estado === 'revisar' && store.puedeEditar()) {
          <form [formRoot]="f" class="mt-3 flex flex-col">
            <mat-form-field
              ><mat-label>Comercio o concepto</mat-label><input matInput [formField]="f.concepto"
            /></mat-form-field>
            <div class="grid grid-cols-2 gap-2">
              <mat-form-field
                ><mat-label>Fecha</mat-label><input matInput type="date" [formField]="f.fecha"
              /></mat-form-field>
              <mat-form-field>
                <mat-label>Total (€)</mat-label
                ><input matInput type="number" step="0.01" [formField]="f.total" />
                @for (e of f.total().errors(); track e.kind) {
                  <mat-error>{{ e.message }}</mat-error>
                }
              </mat-form-field>
            </div>
            <app-selector-categoria [formField]="f.categoria" [categorias]="gastos()" />
            @for (e of f().errors(); track $index) {
              <p role="alert" class="text-sm text-error">{{ e.message }}</p>
            }
            <button
              mat-flat-button
              type="submit"
              class="mt-4 self-end"
              [disabled]="f().submitting()"
            >
              Confirmar gasto
            </button>
          </form>
        } @else if (t.movimiento) {
          <p class="mt-3 text-lg">
            {{ t.movimiento.concepto }} · <app-importe [valor]="t.movimiento.importe" />
          </p>
          <p class="text-texto-suave">{{ t.movimiento.fecha | date: 'longDate' }}</p>
        }
        @if ((t.estado === 'error' || t.estado === 'revisar') && store.puedeEditar()) {
          <button
            mat-button
            class="mt-2"
            (click)="reprocesar.mutate()"
            [disabled]="reprocesar.isPending()"
          >
            <mat-icon>refresh</mat-icon> Volver a procesar
          </button>
        }
      </mat-card-content>
    </mat-card>
  </div>
}
```

- **La imagen se pide como URL firmada (*signed URL*)** (`/archivo/`, módulo 74) con su propia *query*, `staleTime` y `refetchInterval` de 4 minutos: la URL caduca a los 5. Solo con `staleTime` se marcaría como antigua, pero con la pantalla abierta y el foco nadie la volvería a pedir, y el enlace "Abrir el PDF" pulsado a los 6 minutos daría un 403 del S3. Un `<img src>` no puede enviar el JWT; una URL firmada no lo necesita.
- **El *form* se rellena con lo que propuso la IA** (o con el gasto ya creado) cuando llega el ticket, con un `effect` que escribe en el *model* del *form*: es un caso legítimo de `effect` (sincronizar un *state* con datos que llegan de fuera, módulo 41). Una invalidación que trae el mismo ticket no pisa lo que el usuario está escribiendo: TanStack Query conserva la referencia si los datos no cambian (*structural sharing*), y el `effect` no se vuelve a ejecutar. Si el ticket sí cambió (soporte lo reprocesó), el *form* se rellena con lo nuevo.
- **Se actualiza solo**: el *event* `tickets_cambiados` del *socket* invalida el detalle; si soporte reprocesa el ticket desde el *backoffice*, el estado cambia en la pantalla del usuario sin recargar.

## 3. Importaciones

También dos pantallas: la lista con la subida (`importaciones`) y el detalle de una importación (`importacion`). El recorrido: subir (202) → `pendiente` → `analizando` → `vista_previa`, donde el usuario revisa las filas (crear, conciliar, duplicada) → confirmar (202) → `importando`, con la barra de progreso que llega por el *socket* → `completada`. Desde `completada` o `error`, un administrador puede deshacer (`deshecha`).

```ts
// src/app/features/importaciones/importaciones.routes.ts
import { Routes } from '@angular/router';

/** /hogares/:hogarId/importaciones/… */
export default [
  { path: '', loadComponent: () => import('./pages/importaciones/importaciones') },
  { path: ':importacionId', loadComponent: () => import('./pages/importacion/importacion') },
] satisfies Routes;
```

```ts
// src/app/features/importaciones/interfaces/importaciones.models.ts
/** Cada estado de una importación, en palabras (la lista y el detalle). */
export const ESTADOS_IMPORTACION: Record<string, string> = {
  pendiente: 'En cola',
  analizando: 'Analizando…',
  vista_previa: 'Lista para revisar',
  importando: 'Importando…',
  completada: 'Completada',
  error: 'Error',
  deshecha: 'Deshecha',
};
```

```ts
// src/app/features/importaciones/services/importaciones-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { FilaImportacion, Importacion, Pagina } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

@Service()
export class ImportacionesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly base = (h: number) => `${this.api}/hogares/${h}/importaciones`;

  listar(hogarId: number, pagina: number) {
    return this.http.get<Pagina<Importacion>>(`${this.base(hogarId)}/`, {
      params: { page: pagina },
    });
  }

  detalle(hogarId: number, id: number) {
    return this.http.get<Importacion>(`${this.base(hogarId)}/${id}/`);
  }

  filas(hogarId: number, id: number, accion: string, pagina: number) {
    return this.http.get<Pagina<FilaImportacion>>(`${this.base(hogarId)}/${id}/filas/`, {
      params: { accion, page: pagina, page_size: 50 },
    });
  }

  subir(hogarId: number, cuenta: number, archivo: File) {
    const datos = new FormData();
    datos.append('archivo', archivo);
    datos.append('cuenta', String(cuenta));
    return this.http.post<Importacion>(`${this.base(hogarId)}/`, datos);
  }

  confirmar(hogarId: number, id: number, separar: number[]) {
    return this.http.post<Importacion>(`${this.base(hogarId)}/${id}/confirmar/`, { separar });
  }

  deshacer(hogarId: number, id: number) {
    return this.http.post<Importacion>(`${this.base(hogarId)}/${id}/deshacer/`, null);
  }
}
```

```ts
// src/app/features/importaciones/pages/importaciones/importaciones.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, linkedSignal, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Router, RouterLink } from '@angular/router';
import {
  injectMutation,
  injectQuery,
  keepPreviousData,
} from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { RUTA_HOGARES } from '../../../../core/config';
import { opcionesCuentas } from '../../../../core/hogar/consultas';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { ErrorApi } from '../../../../core/http/errores';
import { ESTADOS_IMPORTACION } from '../../interfaces/importaciones.models';
import { ImportacionesApi } from '../../services/importaciones-api';

@Component({
  selector: 'app-importaciones',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatPaginatorModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
  ],
  templateUrl: './importaciones.html',
})
export default class Importaciones {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(ImportacionesApi);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly router = inject(Router);
  protected readonly estados = ESTADOS_IMPORTACION;
  private readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly cuentas = injectQuery(() => opcionesCuentas(this.hogaresApi, this.hogarId()));
  protected readonly cuenta = linkedSignal<number | null>(
    () => this.cuentas.data()?.[0]?.id ?? null,
  );
  /** La API pagina de 20 en 20 (PaginacionEstandar). */
  protected readonly POR_PAGINA = 20;
  protected readonly pagina = signal(1);
  protected readonly importaciones = injectQuery(() => ({
    queryKey: ['hogar', this.hogarId(), 'importaciones', 'lista', this.pagina()],
    queryFn: () => lastValueFrom(this.api.listar(this.hogarId(), this.pagina())),
    placeholderData: keepPreviousData,
  }));
  protected readonly error = signal<string | null>(null);

  protected elegir(input: HTMLInputElement) {
    const archivo = input.files?.[0];
    input.value = ''; // permite volver a elegir el mismo archivo
    if (!archivo) return;
    // las cuentas llegan de la API: si el archivo se elige antes, aún no hay cuenta y no se puede subir
    if (!this.cuenta()) return this.error.set('Elige primero la cuenta.');
    this.subir.mutate(archivo);
  }

  protected readonly subir = injectMutation(() => ({
    mutationFn: (archivo: File) =>
      lastValueFrom(this.api.subir(this.hogarId(), this.cuenta()!, archivo)),
    onMutate: () => this.error.set(null),
    // 202: el análisis sigue en el servidor; vamos a la pantalla de la importación, que se irá actualizando
    onSuccess: (imp) =>
      this.router.navigate([RUTA_HOGARES, this.hogarId(), 'importaciones', imp.id]),
    onError: (e) =>
      this.error.set(
        e instanceof ErrorApi
          ? (Object.values(e.errores)[0]?.[0] ?? e.titulo)
          : 'No se pudo subir.',
      ),
  }));
}
```

```html
<!-- src/app/features/importaciones/pages/importaciones/importaciones.html -->
<h1 class="mb-1 text-2xl font-medium">Importar extracto</h1>
<p class="mb-4 text-sm text-texto-suave">
  Descarga el extracto de tu banco en CSV (o PDF) y súbelo: verás qué se va a crear antes de
  confirmar.
</p>

@if (store.puedeEditar()) {
  <div class="flex flex-wrap items-center gap-3 rounded-xl border p-4">
    <mat-form-field subscriptSizing="dynamic" class="w-48">
      <mat-label>Cuenta</mat-label>
      <select
        #selectorCuenta
        matNativeControl
        [value]="cuenta() ?? ''"
        (change)="cuenta.set(+selectorCuenta.value)"
      >
        @for (c of cuentas.data() ?? []; track c.id) {
          <option [value]="c.id">{{ c.nombre }}</option>
        }
      </select>
    </mat-form-field>
    <input
      #selector
      type="file"
      accept=".csv,text/csv,application/pdf"
      hidden
      (change)="elegir(selector)"
    />
    <button mat-flat-button [disabled]="subir.isPending() || !cuenta()" (click)="selector.click()">
      <mat-icon>upload_file</mat-icon> Elegir archivo
    </button>
    @if (subir.isPending()) {
      <mat-progress-bar mode="indeterminate" class="w-full" aria-label="Subiendo el extracto" />
    }
    @if (error()) {
      <p role="alert" class="w-full text-sm text-error">{{ error() }}</p>
    }
  </div>
}

<ul class="mt-6 grid gap-2">
  @for (i of importaciones.data()?.results ?? []; track i.id) {
    <li>
      <a
        [routerLink]="[i.id]"
        class="flex items-center gap-3 rounded-lg border p-3 hover:bg-superficie-alta"
      >
        <mat-icon class="text-texto-suave">{{
          i.formato === 'pdf' ? 'picture_as_pdf' : 'table_view'
        }}</mat-icon>
        <span class="min-w-0 flex-1">
          <span class="block truncate">{{ i.nombre_original }}</span>
          <span class="block text-xs text-texto-suave"
            >{{ i.creado | date: 'short' }} · {{ estados[i.estado] }}
            @if (i.estado === 'completada') {
              · {{ i.creados }} nuevos, {{ i.conciliados }} conciliados
            }
          </span>
        </span>
        @if (i.estado === 'importando') {
          <mat-progress-bar
            class="!w-24"
            mode="determinate"
            [value]="i.progreso"
            [attr.aria-label]="'Progreso de ' + i.nombre_original"
          />
        }
      </a>
    </li>
  }
</ul>
@if ((importaciones.data()?.count ?? 0) > POR_PAGINA) {
  <mat-paginator
    [length]="importaciones.data()?.count ?? 0"
    [pageSize]="POR_PAGINA"
    [pageIndex]="pagina() - 1"
    (page)="pagina.set($event.pageIndex + 1)"
    hidePageSize
  />
}
```

```ts
// src/app/features/importaciones/pages/importacion/importacion.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, numberAttribute, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { RouterLink } from '@angular/router';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Importacion } from '../../../../core/api/tipos';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { Importe } from '../../../../shared/components/importe/importe';
import { ESTADOS_IMPORTACION } from '../../interfaces/importaciones.models';
import { ImportacionesApi } from '../../services/importaciones-api';

const PESTANAS = [
  { accion: 'crear', texto: 'Nuevos' },
  { accion: 'conciliar', texto: 'Ya apuntados' },
  { accion: 'duplicada', texto: 'Duplicados' },
];

@Component({
  selector: 'app-importacion',
  imports: [
    DatePipe,
    RouterLink,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatTabsModule,
    MatCheckboxModule,
    MatPaginatorModule,
    MatProgressBarModule,
    Importe,
  ],
  templateUrl: './importacion.html',
})
export default class ImportacionDetalle {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(ImportacionesApi);
  private readonly queryClient = inject(QueryClient);
  private readonly confirmaciones = inject(Confirmaciones);
  readonly importacionId = input.required({ transform: numberAttribute });
  protected readonly estados = ESTADOS_IMPORTACION;
  protected readonly pestanas = PESTANAS;
  private readonly hogarId = computed(() => this.store.activoId()!);
  private readonly clave = computed(() => [
    'hogar',
    this.hogarId(),
    'importaciones',
    this.importacionId(),
  ]);

  /** Mientras está en marcha, además del socket, se consulta cada 5 s por si el socket no está disponible. */
  protected readonly importacion = injectQuery(() => ({
    queryKey: this.clave(),
    queryFn: () => lastValueFrom(this.api.detalle(this.hogarId(), this.importacionId())),
    refetchInterval: (q: { state: { data?: Importacion } }) =>
      ['pendiente', 'analizando', 'importando'].includes(q.state.data?.estado ?? '')
        ? 5_000
        : false,
  }));
  protected readonly resumen = computed(
    () =>
      this.importacion.data()?.resumen as
        | { desde: string; hasta: string; gastos: string; ingresos: string; a_importar: number }
        | undefined,
  );

  protected readonly avisos = computed(
    () => (this.importacion.data()?.avisos ?? []) as { linea: number; mensaje: string }[],
  );

  protected readonly pestana = signal('crear');
  protected readonly pagina = signal(1);
  protected readonly filas = injectQuery(() => ({
    queryKey: [...this.clave(), 'filas', this.pestana(), this.pagina()],
    queryFn: () =>
      lastValueFrom(
        this.api.filas(this.hogarId(), this.importacionId(), this.pestana(), this.pagina()),
      ),
    enabled: ['vista_previa', 'completada'].includes(this.importacion.data()?.estado ?? ''),
  }));

  protected readonly separar = signal(new Set<number>());

  protected cambiarPestana(i: number) {
    this.pestana.set(PESTANAS[i].accion);
    this.pagina.set(1);
  }

  protected paginar(e: PageEvent) {
    this.pagina.set(e.pageIndex + 1);
  }

  protected alternar(id: number) {
    this.separar.update((s) => {
      const nuevo = new Set(s); // un Set nuevo: la signal solo avisa si cambia la referencia
      if (nuevo.has(id)) nuevo.delete(id);
      else nuevo.add(id);
      return nuevo;
    });
  }

  protected readonly confirmar = injectMutation(() => ({
    mutationFn: () =>
      lastValueFrom(this.api.confirmar(this.hogarId(), this.importacionId(), [...this.separar()])),
    onSuccess: (imp) => this.queryClient.setQueryData(this.clave(), imp),
  }));

  protected async deshacer() {
    const ok = await this.confirmaciones.preguntar(
      'Deshacer importación',
      'Se borrarán los movimientos que creó esta importación. Los gastos conciliados vuelven a como estaban.',
      'Deshacer',
    );
    if (!ok) return;
    const imp = await lastValueFrom(this.api.deshacer(this.hogarId(), this.importacionId()));
    this.queryClient.setQueryData(this.clave(), imp);
    this.queryClient.invalidateQueries({ queryKey: ['hogar', this.hogarId(), 'movimientos'] });
  }
}
```

```html
<!-- src/app/features/importaciones/pages/importacion/importacion.html -->
<a mat-button routerLink=".." class="mb-2"><mat-icon>arrow_back</mat-icon> Importaciones</a>
@if (importacion.data(); as imp) {
  <h1 class="text-2xl font-medium">{{ imp.nombre_original }}</h1>
  <p class="mb-4 text-texto-suave">
    {{ estados[imp.estado] }} · subido el {{ imp.creado | date: 'short' }}
  </p>

  @switch (imp.estado) {
    @case ('pendiente') {
      <mat-progress-bar mode="indeterminate" aria-label="En cola" />
    }
    @case ('analizando') {
      <mat-progress-bar mode="indeterminate" aria-label="Analizando el extracto" />
    }
    @case ('importando') {
      <!-- el progreso llega por WebSocket (importacion_progreso) y se escribe en la caché: sin peticiones -->
      <mat-progress-bar mode="determinate" [value]="imp.progreso" aria-label="Importando" />
      <p class="mt-1 text-sm" aria-live="polite">{{ imp.progreso }} %</p>
    }
    @case ('error') {
      <p role="alert" class="text-error">{{ imp.error }}</p>
    }
  }

  @if (resumen(); as r) {
    <div class="my-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      <mat-card class="p-3"
        ><span class="text-xs text-texto-suave">Periodo</span
        ><span class="block"
          >{{ r.desde | date: 'shortDate' }} – {{ r.hasta | date: 'shortDate' }}</span
        ></mat-card
      >
      <mat-card class="p-3"
        ><span class="text-xs text-texto-suave">Gastos</span
        ><app-importe class="block" [valor]="r.gastos"
      /></mat-card>
      <mat-card class="p-3"
        ><span class="text-xs text-texto-suave">Ingresos</span
        ><app-importe class="block" [valor]="r.ingresos"
      /></mat-card>
      <mat-card class="p-3"
        ><span class="text-xs text-texto-suave">A importar</span
        ><span class="block">{{ r.a_importar }} de {{ imp.total_filas }}</span></mat-card
      >
    </div>
  }
  @for (a of avisos(); track $index) {
    <p class="text-sm text-amber-700">
      <mat-icon class="!size-4 !text-base align-middle">warning</mat-icon> Línea {{ a.linea }}:
      {{ a.mensaje }}
    </p>
  }

  @if (['vista_previa', 'completada'].includes(imp.estado)) {
    <mat-tab-group
      class="mt-4"
      (selectedIndexChange)="cambiarPestana($event)"
      mat-stretch-tabs="false"
    >
      @for (p of pestanas; track p.accion) {
        <mat-tab [label]="p.texto" />
      }
    </mat-tab-group>
    @if (pestana() === 'conciliar' && imp.estado === 'vista_previa') {
      <p class="mt-2 text-sm text-texto-suave">
        Estas filas coinciden con gastos que ya tenías (de un ticket o apuntados a mano) y no se
        duplicarán. Marca las que en realidad sean gastos distintos.
      </p>
    }
    <ul class="mt-2 divide-y">
      @for (f of filas.data()?.results ?? []; track f.id) {
        <li class="flex items-center gap-3 py-2">
          @if (pestana() === 'conciliar' && imp.estado === 'vista_previa') {
            <mat-checkbox
              [checked]="separar().has(f.id)"
              (change)="alternar(f.id)"
              aria-label="Importar como gasto nuevo"
            />
          }
          <span class="w-20 text-sm text-texto-suave">{{ f.fecha | date: 'd MMM' }}</span>
          <span class="min-w-0 flex-1 truncate"
            >{{ f.concepto }}
            @if (f.coincide_con_concepto) {
              <span class="block text-xs text-texto-suave">= {{ f.coincide_con_concepto }}</span>
            }
          </span>
          <app-importe [valor]="f.importe" />
        </li>
      }
    </ul>
    <mat-paginator
      [length]="filas.data()?.count ?? 0"
      [pageSize]="50"
      [pageIndex]="pagina() - 1"
      (page)="paginar($event)"
      hidePageSize
    />
  }

  <div class="mt-4 flex gap-2">
    @if (imp.estado === 'vista_previa' && store.puedeEditar()) {
      <button mat-flat-button (click)="confirmar.mutate()" [disabled]="confirmar.isPending()">
        <mat-icon>done</mat-icon> Importar {{ resumen()?.a_importar }} movimientos
      </button>
    }
    @if (['completada', 'error'].includes(imp.estado) && store.esAdmin()) {
      <button mat-stroked-button (click)="deshacer()">
        <mat-icon>undo</mat-icon> Deshacer importación
      </button>
    }
  </div>
}
```

![Importación completada](img/81-importacion.png)

- **`ESTADOS_IMPORTACION` en `interfaces/`**: la lista y el detalle lo comparten, y una *page* no importa de otra.
- **Tres pestañas, tres *queries***: "Nuevos", "Ya apuntados" (conciliados con gastos de tickets o manuales, módulo 75) y "Duplicados", paginadas con `mat-paginator` sobre la *page number pagination* de la API.
- **Separar conciliaciones**: en "Ya apuntados", el usuario marca las filas que en realidad son gastos distintos; se envían en `confirmar` como `separar`. El `Set` se **reemplaza** en cada cambio (un *signal* solo avisa si cambia la referencia).
- **Doble vía para el progreso**: el WebSocket escribe el progreso en la *cache* y, por si el *socket* no está disponible, `refetchInterval` hace *polling* cada 5 s **solo mientras** la importación está en marcha (la función recibe el *state* de la *query* y devuelve `false` al terminar).

> 🔎 **Comprobado:** con `refetchInterval: (q) => …` TypeScript no consigue inferir el tipo de `q` a partir de `queryFn` y el *build* falla con un `TS2769: No overload matches this call` de varias pantallas. Basta con tipar el parámetro: `(q: { state: { data?: Importacion } })`.

## 4. El *dashboard*

```ts
// src/app/shared/components/grafico/grafico.ts
import {
  afterNextRender,
  Component,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  input,
  LOCALE_ID,
  viewChild,
} from '@angular/core';
import type { Chart, ChartConfiguration, ChartData, ChartOptions, ChartType } from 'chart.js';

/** Envoltorio mínimo de Chart.js (módulo 61). Chart.js se descarga solo cuando se pinta el primer gráfico. */
@Component({
  selector: 'app-grafico',
  templateUrl: './grafico.html',
  host: { class: 'block relative' },
})
export class Grafico {
  readonly tipo = input<ChartType>('bar');
  readonly datos = input.required<ChartData<ChartType>>();
  readonly opciones = input<ChartOptions<ChartType>>({});
  readonly etiqueta = input('Gráfico');

  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private grafico?: Chart;
  private readonly locale = inject(LOCALE_ID);
  private destruido = false;

  constructor() {
    afterNextRender(async () => {
      const { Chart, registerables } = await import('chart.js');
      if (this.destruido) return; // el usuario se fue mientras se descargaba (módulo 61 §7)
      Chart.register(...registerables);
      Chart.defaults.locale = this.locale; // 2.500 y no 2,500 en los ejes
      const config: ChartConfiguration = {
        type: this.tipo(),
        data: this.datos(),
        options: { responsive: true, maintainAspectRatio: false, ...this.opciones() },
      };
      this.grafico = new Chart(this.lienzo().nativeElement, config);
    });
    effect(() => {
      const datos = this.datos();
      if (this.grafico) {
        this.grafico.data = datos;
        this.grafico.update();
      }
    });
    inject(DestroyRef).onDestroy(() => {
      this.destruido = true;
      this.grafico?.destroy();
    });
  }
}
```

```html
<!-- src/app/shared/components/grafico/grafico.html -->
<canvas #lienzo role="img" [attr.aria-label]="etiqueta()"></canvas>
```

```ts
// src/app/features/dashboard/services/dashboard-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Dashboard } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

@Service()
export class DashboardApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  /** Todo el resumen del mes (AAAA-MM) en una petición (módulo 77). */
  resumen(hogarId: number, mes: string) {
    return this.http.get<Dashboard>(`${this.api}/hogares/${hogarId}/dashboard/`, {
      params: { mes },
    });
  }
}
```

```ts
// src/app/features/dashboard/pages/dashboard/dashboard.ts
import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Router, RouterLink } from '@angular/router';
import { injectQuery, keepPreviousData } from '@tanstack/angular-query-experimental';
import type { ChartData } from 'chart.js';
import { lastValueFrom } from 'rxjs';

import { HogarStore } from '../../../../core/hogar/hogar-store';
import { Grafico } from '../../../../shared/components/grafico/grafico';
import { Importe } from '../../../../shared/components/importe/importe';
import { DashboardApi } from '../../services/dashboard-api';

const mesDe = (fecha: Date) => fecha.toLocaleDateString('sv-SE').slice(0, 7); // AAAA-MM

@Component({
  selector: 'app-dashboard',
  imports: [
    DatePipe,
    DecimalPipe,
    RouterLink,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    Grafico,
    Importe,
  ],
  templateUrl: './dashboard.html',
  styleUrl: './dashboard.css',
})
export default class Dashboard {
  private readonly api = inject(DashboardApi);
  private readonly router = inject(Router);
  private readonly store = inject(HogarStore);
  readonly mes = input<string>(); // ?mes=2026-10
  protected readonly mesActual = computed(() => this.mes() ?? mesDe(new Date()));

  /**
   * Una petición con todo (módulo 77). La caché del navegador + el ETag de la API hacen que volver a esta
   * pantalla cueste un 304 sin cuerpo; keepPreviousData evita el "parpadeo" al cambiar de mes.
   */
  protected readonly resumen = injectQuery(() => ({
    queryKey: ['hogar', this.store.activoId(), 'dashboard', this.mesActual()],
    queryFn: () => lastValueFrom(this.api.resumen(this.store.activoId()!, this.mesActual())),
    placeholderData: keepPreviousData,
  }));

  protected readonly porCategoria = computed<ChartData<'doughnut'>>(() => {
    const filas = this.resumen.data()?.por_categoria ?? [];
    return {
      labels: filas.map((f) => f.nombre),
      datasets: [
        { data: filas.map((f) => Number(f.total)), backgroundColor: filas.map((f) => f.color) },
      ],
    };
  });

  protected readonly acumulado = computed<ChartData<'line'>>(() => {
    const dias = this.resumen.data()?.acumulado ?? [];
    return {
      labels: dias.map((d) => Number(d.fecha.slice(8))),
      datasets: [
        {
          label: 'Acumulado (€)',
          data: dias.map((d) => Number(d.acumulado)),
          fill: true,
          tension: 0.2,
        },
      ],
    };
  });

  protected readonly evolucion = computed<ChartData<'bar'>>(() => {
    const meses = this.resumen.data()?.evolucion ?? [];
    return {
      labels: meses.map((m) => m.mes),
      datasets: [
        { label: 'Gastos', data: meses.map((m) => Number(m.gastos)), backgroundColor: '#e57373' },
        {
          label: 'Ingresos',
          data: meses.map((m) => Number(m.ingresos)),
          backgroundColor: '#81c784',
        },
      ],
    };
  });

  protected moverMes(delta: number) {
    const [a, m] = this.mesActual().split('-').map(Number);
    // sin replaceUrl: "atrás" vuelve al mes que se estaba viendo
    this.router.navigate([], { queryParams: { mes: mesDe(new Date(a, m - 1 + delta, 1)) } });
  }
}
```

```html
<!-- src/app/features/dashboard/pages/dashboard/dashboard.html -->
<div class="mb-4 flex items-center gap-2">
  <button mat-icon-button (click)="moverMes(-1)" aria-label="Mes anterior">
    <mat-icon>chevron_left</mat-icon>
  </button>
  <h1 class="min-w-40 text-center text-2xl font-medium capitalize">
    {{ mesActual() + '-01' | date: 'MMMM y' }}
  </h1>
  <button mat-icon-button (click)="moverMes(1)" aria-label="Mes siguiente">
    <mat-icon>chevron_right</mat-icon>
  </button>
  @if (resumen.isFetching()) {
    <mat-progress-bar mode="indeterminate" class="!w-24" aria-label="Actualizando" />
  }
</div>

@if (resumen.data(); as d) {
  <section class="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="Resumen">
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Gastos</span
      ><app-importe class="block text-2xl" [valor]="'-' + d.gastos"
    /></mat-card>
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Ingresos</span
      ><app-importe class="block text-2xl" [valor]="d.ingresos"
    /></mat-card>
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Balance</span
      ><app-importe class="block text-2xl" [valor]="d.balance"
    /></mat-card>
    <mat-card class="p-4">
      <span class="text-sm text-texto-suave">Frente al mes anterior</span>
      <span
        class="block text-2xl tabular-nums"
        [class.text-gasto]="+(d.variacion ?? 0) > 0"
        [class.text-ingreso]="+(d.variacion ?? 0) < 0"
      >
        {{
          d.variacion === null
            ? '—'
            : (+d.variacion > 0 ? '+' : '') + (d.variacion | number: '1.1-1') + ' %'
        }}
      </span>
    </mat-card>
  </section>

  @if (d.pendientes_revision) {
    <a
      mat-stroked-button
      class="mt-3"
      [routerLink]="['..', 'movimientos']"
      [queryParams]="{ pendientes: true }"
    >
      <mat-icon>error</mat-icon> {{ d.pendientes_revision }} movimientos por revisar
    </a>
  }

  <section class="mt-6 grid gap-4 lg:grid-cols-2">
    <mat-card class="p-4">
      <h2 class="mb-2 font-medium">Por categoría</h2>
      <!-- @defer: el gráfico (y Chart.js, ~200 kB; ~60 kB comprimido) solo se descargan cuando la tarjeta entra en pantalla -->
      @defer (on viewport) {
        <app-grafico
          tipo="doughnut"
          [datos]="porCategoria()"
          etiqueta="Gasto del mes por categoría"
          class="h-64"
        />
      } @placeholder {
        <div class="h-64 animate-pulse rounded-lg bg-superficie-alta"></div>
      }
    </mat-card>
    <mat-card class="p-4">
      <h2 class="mb-2 font-medium">Gasto acumulado del mes</h2>
      @defer (on viewport) {
        <app-grafico
          tipo="line"
          [datos]="acumulado()"
          etiqueta="Gasto acumulado día a día"
          class="h-64"
        />
      } @placeholder {
        <div class="h-64 animate-pulse rounded-lg bg-superficie-alta"></div>
      }
    </mat-card>
    <mat-card class="p-4 lg:col-span-2">
      <h2 class="mb-2 font-medium">Últimos 12 meses</h2>
      @defer (on viewport) {
        <app-grafico
          tipo="bar"
          [datos]="evolucion()"
          etiqueta="Gastos e ingresos de los últimos 12 meses"
          class="h-72"
        />
      } @placeholder {
        <div class="h-72 animate-pulse rounded-lg bg-superficie-alta"></div>
      }
    </mat-card>
  </section>

  <section class="mt-6 grid gap-4 md:grid-cols-2">
    <mat-card class="p-4">
      <h2 class="mb-2 font-medium">Presupuestos</h2>
      @for (p of d.presupuestos; track p.categoria) {
        <div class="mb-3">
          <div class="flex justify-between text-sm">
            <span>{{ p.categoria }}</span
            ><span>{{ p.gastado | number: '1.2-2' }} / {{ p.importe | number: '1.2-2' }} €</span>
          </div>
          <mat-progress-bar
            mode="determinate"
            [value]="p.porcentaje"
            [class.excedido]="p.porcentaje >= 100"
            [attr.aria-label]="'Gastado de ' + p.categoria"
          />
        </div>
      } @empty {
        <p class="text-sm text-texto-suave">
          Sin presupuestos este mes.
          <a [routerLink]="['..', 'presupuestos']" class="underline">Crear uno</a>
        </p>
      }
    </mat-card>
    <mat-card class="p-4">
      <h2 class="mb-2 font-medium">Dónde más gastas</h2>
      @for (c of d.top_comercios; track c.comercio) {
        <div class="flex justify-between border-b py-1 text-sm">
          <span
            >{{ c.nombre }} <span class="text-texto-suave">×{{ c.veces }}</span></span
          ><span>{{ c.total | number: '1.2-2' }} €</span>
        </div>
      }
    </mat-card>
  </section>
}
```

```css
/* src/app/features/dashboard/pages/dashboard/dashboard.css */
.excedido {
  --mat-progress-bar-active-indicator-color: var(--mat-sys-error);
}
```

- **`@defer (on viewport)`** en cada gráfico retrasa el *chunk* de `Grafico` hasta que la tarjeta entra en pantalla (módulo 57). Mientras, un `@placeholder` del mismo alto evita que la página "salte".
- **Chart.js se carga con `import()` dinámico** dentro de `afterNextRender`, cuando el `<canvas>` ya existe (un *chunk* de ~200 kB, ~60 kB transferidos); arriba solo hay `import type`, que no genera código. Juntas, las dos piezas hacen que nada del gráfico se descargue hasta verlo. Como la descarga es asíncrona, `destruido` evita crear el gráfico si el usuario ya se fue, y el `effect` lo actualiza cuando cambian los `datos` (al cambiar de mes).
- **Una *query* para todo** (el *endpoint* del módulo 77) con `keepPreviousData`: al cambiar de mes se sigue viendo el anterior hasta que llega el nuevo, sin parpadeo.
- **El ETag del módulo 77 trabaja solo**: el navegador guarda la *response* en su *HTTP cache* y, al volver a pedirla, envía `If-None-Match`; si nada cambió, la API responde `304` sin *body* y `fetch`/XHR entregan a Angular la *response* guardada como un `200` normal.

> 🔎 **Comprobado:** Chart.js formatea los ejes con su *locale*, que por defecto es el del navegador (en el Chromium de los tests, `en-US`: `2,500`). `Chart.defaults.locale = LOCALE_ID` hace que diga `2.500`, como el resto de la app.

## 5. Presupuestos e informes

```ts
// src/app/features/presupuestos/services/presupuestos-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Presupuesto } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

@Service()
export class PresupuestosApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly base = (hogarId: number) => `${this.api}/hogares/${hogarId}/presupuestos/`;

  /** Los del mes (AAAA-MM), con lo gastado en cada uno. */
  delMes(hogarId: number, mes: string) {
    return this.http.get<Presupuesto[]>(this.base(hogarId), { params: { mes } });
  }

  crear(hogarId: number, datos: { categoria: number | null; importe: string; mes: string }) {
    return this.http.post<Presupuesto>(this.base(hogarId), datos);
  }
}
```

```ts
// src/app/features/presupuestos/pages/presupuestos/presupuestos.ts
import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, input, signal } from '@angular/core';
import { disabled, form, FormField, FormRoot, min, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { opcionesCategorias } from '../../../../core/hogar/consultas';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { HogaresApi } from '../../../../core/hogar/hogares-api';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';
import { PresupuestosApi } from '../../services/presupuestos-api';

@Component({
  selector: 'app-presupuestos',
  imports: [
    DatePipe,
    DecimalPipe,
    FormField,
    FormRoot,
    MatCardModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatProgressBarModule,
  ],
  templateUrl: './presupuestos.html',
})
export default class Presupuestos {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(PresupuestosApi);
  private readonly hogaresApi = inject(HogaresApi);
  private readonly queryClient = inject(QueryClient);
  readonly mes = input<string>(); // los enlaces de las notificaciones traen ?mes=2026-10
  protected readonly mesActual = computed(
    () => this.mes() ?? new Date().toLocaleDateString('sv-SE').slice(0, 7),
  );
  private readonly hogarId = computed(() => this.store.activoId()!);

  protected readonly presupuestos = injectQuery(() => ({
    queryKey: ['hogar', this.hogarId(), 'presupuestos', this.mesActual()],
    queryFn: () => lastValueFrom(this.api.delMes(this.hogarId(), this.mesActual())),
  }));
  private readonly categorias = injectQuery(() =>
    opcionesCategorias(this.hogaresApi, this.hogarId()),
  );
  protected readonly categoriasGasto = computed(() =>
    (this.categorias.data() ?? []).filter((c) => !c.es_ingreso && !c.padre),
  );
  protected nombre(id: number) {
    return this.categorias.data()?.find((c) => c.id === id)?.nombre ?? '…';
  }

  protected readonly modelo = signal({
    categoria: null as number | null,
    importe: null as number | null,
  });
  protected readonly f = form(
    this.modelo,
    (r) => {
      // Sin categorías todavía, mat-select ni se abre (no tiene opciones) y un clic se pierde: desactivado hasta
      // que lleguen, para que se vea que aún no está listo
      disabled(r.categoria, { when: () => !this.categorias.isSuccess() });
      required(r.categoria);
      required(r.importe);
      min(r.importe, 1);
    },
    {
      submission: {
        action: async (f) => {
          try {
            const { categoria, importe } = this.modelo();
            await firstValueFrom(
              this.api.crear(this.hogarId(), {
                categoria,
                importe: importe!.toFixed(2),
                mes: `${this.mesActual()}-01`,
              }),
            );
            this.modelo.set({ categoria: null, importe: null });
            await this.queryClient.invalidateQueries({
              queryKey: ['hogar', this.hogarId(), 'presupuestos'],
            });
            return null;
          } catch (e) {
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );
}
```

```html
<!-- src/app/features/presupuestos/pages/presupuestos/presupuestos.html -->
<h1 class="mb-4 text-2xl font-medium">
  Presupuestos de {{ mesActual() + '-01' | date: 'MMMM y' }}
</h1>
@for (p of presupuestos.data() ?? []; track p.id) {
  <div class="mb-4">
    <div class="flex justify-between">
      <span>{{ nombre(p.categoria) }}</span>
      <span class="tabular-nums"
        >{{ -p.gastado | number: '1.2-2' }} / {{ +p.importe | number: '1.2-2' }} € ({{
          p.porcentaje
        }}
        %)</span
      >
    </div>
    <mat-progress-bar
      mode="determinate"
      [value]="p.porcentaje"
      [attr.aria-label]="'Gastado de ' + nombre(p.categoria)"
    />
  </div>
} @empty {
  <p class="text-texto-suave">No hay presupuestos para este mes.</p>
}

@if (store.esAdmin()) {
  <mat-card class="mt-6 max-w-lg p-4">
    <form [formRoot]="f" class="flex flex-wrap items-start gap-2">
      <mat-form-field class="flex-1">
        <mat-label>Categoría</mat-label>
        <mat-select [formField]="f.categoria">
          @for (c of categoriasGasto(); track c.id) {
            <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
      <mat-form-field class="w-32">
        <mat-label>Límite (€)</mat-label>
        <input matInput type="number" [formField]="f.importe" />
      </mat-form-field>
      <button mat-flat-button type="submit" class="mt-2" [disabled]="f().submitting()">
        Añadir
      </button>
      @for (e of f().errors(); track $index) {
        <p role="alert" class="w-full text-sm text-error">{{ e.message }}</p>
      }
    </form>
  </mat-card>
}
```

```ts
// src/app/shared/interfaces/archivo.ts
/** Un archivo que se descarga (un PDF, un CSV…): el contenido y con qué nombre guardarlo. */
export interface Archivo {
  blob: Blob;
  nombre: string;
}
```

```ts
// src/app/core/http/archivos.ts
import { HttpResponse } from '@angular/common/http';

import { Archivo } from '../../shared/interfaces/archivo';

/** La respuesta de una petición con responseType: 'blob' → el archivo, con el nombre de Content-Disposition. */
export function archivoDe(r: HttpResponse<Blob>, porDefecto: string): Archivo {
  const cabecera = r.headers.get('Content-Disposition');
  const m = cabecera?.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
  return { blob: r.body!, nombre: m ? decodeURIComponent(m[1]) : porDefecto };
}
```

```ts
// src/app/shared/utils/descargar.ts
import { Archivo } from '../interfaces/archivo';

/** Guarda en disco un archivo descargado por la API (módulo 51): un enlace temporal y un clic. */
export function guardarArchivo({ blob, nombre }: Archivo) {
  const enlace = document.createElement('a');
  enlace.href = URL.createObjectURL(blob);
  enlace.download = nombre;
  enlace.click();
  setTimeout(() => URL.revokeObjectURL(enlace.href)); // libera la memoria del blob
}
```

```ts
// src/app/features/informes/services/informes-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { map } from 'rxjs';

import { Informe } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { archivoDe } from '../../../core/http/archivos';

@Service()
export class InformesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly base = (hogarId: number) => `${this.api}/hogares/${hogarId}/informes/`;

  listar(hogarId: number) {
    return this.http.get<Informe[]>(this.base(hogarId));
  }

  generar(hogarId: number, datos: { mes: string; enviar: boolean }) {
    return this.http.post(this.base(hogarId), datos);
  }

  /** Por la API (con el JWT y sus permisos), no con un enlace <a href>, que no puede llevar la cabecera Authorization. */
  pdf(hogarId: number, mes: string) {
    return this.http
      .get(`${this.base(hogarId)}${mes}/pdf/`, { responseType: 'blob', observe: 'response' })
      .pipe(map((r) => archivoDe(r, `gastos-${mes}.pdf`)));
  }
}
```

```ts
// src/app/features/informes/pages/informes/informes.ts
import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { injectQuery } from '@tanstack/angular-query-experimental';
import { firstValueFrom, lastValueFrom } from 'rxjs';

import { Informe } from '../../../../core/api/tipos';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { Avisos } from '../../../../core/http/avisos';
import { guardarArchivo } from '../../../../shared/utils/descargar';
import { InformesApi } from '../../services/informes-api';

@Component({
  selector: 'app-informes',
  imports: [DatePipe, MatButtonModule, MatIconModule, MatInputModule, MatCheckboxModule],
  templateUrl: './informes.html',
})
export default class Informes {
  protected readonly store = inject(HogarStore);
  private readonly api = inject(InformesApi);
  private readonly avisos = inject(Avisos);
  private readonly hogarId = computed(() => this.store.activoId()!);
  protected readonly mes = signal('');
  protected readonly enviar = signal(false);

  /** Se refresca sola con el evento "informes_cambiados" del WebSocket (Sincronizacion invalida esta clave). */
  protected readonly informes = injectQuery(() => ({
    queryKey: ['hogar', this.hogarId(), 'informes'],
    queryFn: () => lastValueFrom(this.api.listar(this.hogarId())),
  }));

  protected async generar() {
    await firstValueFrom(
      this.api.generar(this.hogarId(), { mes: this.mes(), enviar: this.enviar() }),
    );
    this.avisos.exito('Generando el informe; te avisaremos cuando esté listo');
  }

  protected async descargar(i: Informe) {
    guardarArchivo(await firstValueFrom(this.api.pdf(this.hogarId(), i.mes)));
  }
}
```

```html
<!-- src/app/features/informes/pages/informes/informes.html -->
<h1 class="mb-1 text-2xl font-medium">Informes mensuales</h1>
<p class="mb-4 text-sm text-texto-suave">
  Se generan solos el día 1 de cada mes y os llegan por email. También puedes generarlos cuando
  quieras.
</p>
<ul class="divide-y rounded-lg border">
  @for (i of informes.data() ?? []; track i.id) {
    <li class="flex items-center gap-3 p-3">
      <mat-icon>picture_as_pdf</mat-icon>
      <span class="flex-1 capitalize"
        >{{ i.mes + '-01' | date: 'MMMM y' }}
        <span class="block text-xs normal-case text-texto-suave"
          >{{ i.automatico ? 'Automático' : 'Bajo demanda' }} ·
          {{ i.actualizado | date: 'short' }}</span
        >
      </span>
      <button mat-stroked-button (click)="descargar(i)">
        <mat-icon>download</mat-icon> Descargar
      </button>
    </li>
  } @empty {
    <li class="p-3 text-texto-suave">Todavía no hay informes.</li>
  }
</ul>
@if (store.puedeEditar()) {
  <div class="mt-6 flex flex-wrap items-center gap-3">
    <input
      #selectorMes
      type="month"
      class="rounded border px-2 py-1"
      [value]="mes()"
      (change)="mes.set(selectorMes.value)"
      aria-label="Mes"
    />
    <!-- enviarlo a todos los miembros es cosa de quien administra el hogar (la API responde 403 a los demás) -->
    @if (store.esAdmin()) {
      <mat-checkbox [checked]="enviar()" (change)="enviar.set($event.checked)"
        >Enviar también por email</mat-checkbox
      >
    }
    <button mat-flat-button (click)="generar()" [disabled]="!mes()">Generar</button>
  </div>
}
```

- **El desplegable de categoría nace desactivado** hasta que llegan las categorías (`disabled(r.categoria, { when: … })`): `mat-select` sin opciones no se abre, y el clic se perdería sin que se viera por qué.
- **Solo categorías de gasto de primer nivel** (`!c.es_ingreso && !c.padre`): un presupuesto ya suma sus subcategorías (módulo 76). El mes viaja como `AAAA-MM-01`, que es lo que espera la API, y el `?mes=` lo traen los enlaces de las notificaciones.
- **La descarga del PDF va por `HttpClient`** (con el JWT y sus *permissions*) como `blob`. Un `<a href>` directo a la API no podría llevar el *header* `Authorization`.
- **Cada pieza en su capa**: `InformesApi.pdf()` pide el `blob` y lo convierte en un `Archivo` con `archivoDe` (`core/http/`, que sí conoce `HttpResponse`), con el nombre de `Content-Disposition` (módulo 78); `guardarArchivo` (`shared/utils/`) solo sabe guardar un `Archivo`, y la *page* une las dos sin tocar HTTP.
- **Generar responde `202`**: el aviso "te avisaremos" se cumple de verdad: cuando el informe está listo llegan por el *socket* la notificación `informe_listo` (la campana y el aviso) y el *event* `informes_cambiados`, que refresca la lista.

## 6. Soporte: el *backoffice* dentro de la app

El personal (`es_personal`, módulo 79) ve "Soporte" en el menú de su cuenta. La sección entera es una *route* con `canMatch: [esPersonal]` y `loadChildren` (*lazy loading*): para el resto de usuarios su código no está en la carga inicial ni se pide al navegar. Eso es comodidad, no seguridad: quien protege es la API, que responde 404 a quien no es personal y 403 a quien no tiene la *permission* concreta (módulo 79). Con la PWA, además, ese código sí llega a todos los navegadores (§7).

```ts
// src/app/features/soporte/soporte.routes.ts
import { Routes } from '@angular/router';

export default [
  {
    path: '',
    loadComponent: () => import('./pages/soporte/soporte'),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'panel' },
      { path: 'panel', loadComponent: () => import('./pages/panel/panel') },
      { path: 'hogares', loadComponent: () => import('./pages/hogares-soporte/hogares-soporte') },
      {
        path: 'hogares/:hogarId',
        loadComponent: () => import('./pages/hogar-soporte/hogar-soporte'),
      },
      {
        path: 'usuarios',
        loadComponent: () => import('./pages/usuarios-soporte/usuarios-soporte'),
      },
      { path: 'auditoria', loadComponent: () => import('./pages/auditoria/auditoria') },
      { path: 'tareas', loadComponent: () => import('./pages/tareas/tareas') },
    ],
  },
] satisfies Routes;
```

Los tipos de la *feature*, en `interfaces/` (los usan el *service* y la *page*):

```typescript
// src/app/features/soporte/interfaces/soporte.models.ts
/** Los filtros rápidos del panel de soporte. */
export type FiltroPanel = 'atascado' | 'error' | 'revisar';

/** Los filtros de un listado del backoffice, tal cual van en la query string. */
export type ParamsListado = Record<string, string | number | boolean>;
```

```ts
// src/app/features/soporte/services/soporte-api.ts
import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import {
  HogarDetalleSoporte,
  HogarSoporte,
  ImportacionSoporte,
  Pagina,
  RegistroAuditoria,
  ResultadoLote,
  ResumenSoporte,
  TareaProgramada,
  TicketSoporte,
  UsuarioSoporte,
} from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { ParamsListado } from '../interfaces/soporte.models';

/** El backoffice (módulo 79). Toda la seguridad está en la API: esto solo la consume. */
@Service()
export class SoporteApi {
  private readonly http = inject(HttpClient);
  private readonly backoffice = `${inject(APP_CONFIG).apiUrl}/backoffice`;

  resumen() {
    return this.http.get<ResumenSoporte>(`${this.backoffice}/resumen/`);
  }
  tickets(params: ParamsListado) {
    return this.http.get<Pagina<TicketSoporte>>(`${this.backoffice}/tickets/`, { params });
  }
  reprocesar(ids: number[]) {
    return this.http.post<ResultadoLote>(`${this.backoffice}/tickets/reprocesar/`, { ids });
  }
  importaciones(params: ParamsListado) {
    return this.http.get<Pagina<ImportacionSoporte>>(`${this.backoffice}/importaciones/`, {
      params,
    });
  }
  deshacer(id: number) {
    return this.http.post<ImportacionSoporte>(
      `${this.backoffice}/importaciones/${id}/deshacer/`,
      null,
    );
  }
  detener(id: number) {
    return this.http.post<ImportacionSoporte>(
      `${this.backoffice}/importaciones/${id}/detener/`,
      null,
    );
  }
  hogares(params: ParamsListado) {
    return this.http.get<Pagina<HogarSoporte>>(`${this.backoffice}/hogares/`, { params });
  }
  hogar(id: number) {
    return this.http.get<HogarDetalleSoporte>(`${this.backoffice}/hogares/${id}/`);
  }
  usuarios(params: ParamsListado) {
    return this.http.get<Pagina<UsuarioSoporte>>(`${this.backoffice}/usuarios/`, { params });
  }
  activar(id: number, activo: boolean) {
    return this.http.patch<UsuarioSoporte>(`${this.backoffice}/usuarios/${id}/`, {
      is_active: activo,
    });
  }
  auditoria(params: ParamsListado) {
    return this.http.get<Pagina<RegistroAuditoria>>(`${this.backoffice}/auditoria/`, { params });
  }
  tareas() {
    return this.http.get<TareaProgramada[]>(`${this.backoffice}/tareas/`);
  }
  pausar(id: number, activa: boolean) {
    return this.http.patch<TareaProgramada>(`${this.backoffice}/tareas/${id}/`, {
      enabled: activa,
    });
  }
}
```

```ts
// src/app/features/soporte/pages/soporte/soporte.ts
import { Component } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

const PESTANAS = [
  { ruta: 'panel', texto: 'Panel' },
  { ruta: 'hogares', texto: 'Hogares' },
  { ruta: 'usuarios', texto: 'Usuarios' },
  { ruta: 'auditoria', texto: 'Auditoría' },
  { ruta: 'tareas', texto: 'Tareas programadas' },
];

/** Armazón de la sección de soporte: pestañas que son rutas (cada una se carga al visitarla). */
@Component({
  selector: 'app-soporte',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, MatTabsModule],
  templateUrl: './soporte.html',
})
export default class Soporte {
  protected readonly pestanas = PESTANAS;
}
```

```html
<!-- src/app/features/soporte/pages/soporte/soporte.html -->
<h1 class="mb-2 text-2xl font-medium">Soporte</h1>
<nav mat-tab-nav-bar [tabPanel]="panel" mat-stretch-tabs="false">
  @for (p of pestanas; track p.ruta) {
    <a
      mat-tab-link
      [routerLink]="p.ruta"
      routerLinkActive
      #rla="routerLinkActive"
      [active]="rla.isActive"
      >{{ p.texto }}</a
    >
  }
</nav>
<mat-tab-nav-panel #panel class="block pt-4"><router-outlet /></mat-tab-nav-panel>
```

```ts
// src/app/features/soporte/pages/panel/panel.ts
import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatChipsModule } from '@angular/material/chips';
import { MatIconModule } from '@angular/material/icon';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Avisos } from '../../../../core/http/avisos';
import { Confirmaciones } from '../../../../shared/components/confirmar/confirmaciones';
import { EstadoTicket } from '../../../../shared/components/estado-ticket/estado-ticket';
import { FiltroPanel } from '../../interfaces/soporte.models';
import { SoporteApi } from '../../services/soporte-api';

@Component({
  selector: 'app-panel-soporte',
  imports: [
    DatePipe,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatCheckboxModule,
    MatChipsModule,
    EstadoTicket,
  ],
  templateUrl: './panel.html',
})
export default class Panel {
  private readonly api = inject(SoporteApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  private readonly confirmaciones = inject(Confirmaciones);
  protected readonly filtro = signal<FiltroPanel>('atascado');
  protected readonly seleccion = signal<number[]>([]);

  protected readonly resumen = injectQuery(() => ({
    queryKey: ['soporte', 'resumen'],
    queryFn: () => lastValueFrom(this.api.resumen()),
    refetchInterval: 30_000, // un panel de guardia se refresca solo
  }));
  protected readonly tickets = injectQuery(() => ({
    queryKey: ['soporte', 'tickets', this.filtro()],
    queryFn: () =>
      lastValueFrom(
        this.api.tickets(
          this.filtro() === 'atascado' ? { atascado: true } : { estado: this.filtro() },
        ),
      ),
  }));
  protected readonly importaciones = injectQuery(() => ({
    queryKey: ['soporte', 'importaciones', 'error'],
    queryFn: () => lastValueFrom(this.api.importaciones({ estado: 'error' })),
  }));

  protected readonly paradas = injectQuery(() => ({
    queryKey: ['soporte', 'importaciones', 'parada'],
    queryFn: () => lastValueFrom(this.api.importaciones({ parada: true })),
  }));

  protected alternar(id: number) {
    this.seleccion.update((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  }

  protected readonly reprocesar = injectMutation(() => ({
    mutationFn: (ids: number[]) => lastValueFrom(this.api.reprocesar(ids)),
    onSuccess: (r) => {
      this.avisos.exito(`${r.hechos} reprocesados${r.omitidos ? `, ${r.omitidos} omitidos` : ''}`);
      this.seleccion.set([]);
      return this.queryClient.invalidateQueries({ queryKey: ['soporte'] });
    },
  }));

  protected async detener(id: number) {
    if (
      !(await this.confirmaciones.preguntar(
        'Detener importación',
        'Pasará a error y podrás deshacer lo que llegó a importar.',
        'Detener',
      ))
    )
      return;
    await lastValueFrom(this.api.detener(id));
    await this.queryClient.invalidateQueries({ queryKey: ['soporte'] });
  }

  protected async deshacer(id: number) {
    if (
      !(await this.confirmaciones.preguntar(
        'Deshacer importación',
        'Se borrará lo que llegó a importar.',
        'Deshacer',
      ))
    )
      return;
    await lastValueFrom(this.api.deshacer(id));
    await this.queryClient.invalidateQueries({ queryKey: ['soporte'] });
  }
}
```

```html
<!-- src/app/features/soporte/pages/panel/panel.html -->
@if (resumen.data(); as r) {
  <section class="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="Salud del sistema">
    <mat-card class="p-4" [class.!bg-red-50]="r.tickets_atascados > 0">
      <span class="text-sm text-texto-suave">Tickets atascados</span
      ><span class="block text-3xl">{{ r.tickets_atascados }}</span>
    </mat-card>
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Importaciones en curso</span
      ><span class="block text-3xl">{{ r.importaciones_en_curso }}</span></mat-card
    >
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Importaciones con error (7 d)</span
      ><span class="block text-3xl">{{ r.importaciones_con_error_7d }}</span></mat-card
    >
    <mat-card class="p-4"
      ><span class="text-sm text-texto-suave">Hogares · usuarios activos</span
      ><span class="block text-3xl">{{ r.hogares }} · {{ r.usuarios_activos }}</span></mat-card
    >
  </section>
  <p class="mt-2 text-sm text-texto-suave">
    Tickets 24 h:
    @for (e of r.tickets_24h; track e.clave) {
      {{ e.clave }} {{ e.total }}{{ $last ? '' : ' · ' }}
    }
  </p>
}

<h2 class="mt-6 mb-2 text-lg font-medium">Tickets</h2>
<div class="flex flex-wrap items-center gap-2">
  <mat-chip-listbox
    [value]="filtro()"
    (change)="filtro.set($event.value ?? 'atascado'); seleccion.set([])"
    aria-label="Filtro"
  >
    <mat-chip-option value="atascado">Atascados</mat-chip-option>
    <mat-chip-option value="error">Con error</mat-chip-option>
    <mat-chip-option value="revisar">En revisión</mat-chip-option>
  </mat-chip-listbox>
  <span class="flex-1"></span>
  <button
    mat-flat-button
    [disabled]="!seleccion().length || reprocesar.isPending()"
    (click)="reprocesar.mutate(seleccion())"
  >
    <mat-icon>refresh</mat-icon> Reprocesar ({{ seleccion().length }})
  </button>
</div>
<ul class="mt-2 divide-y">
  @for (t of tickets.data()?.results ?? []; track t.id) {
    <li class="flex items-center gap-3 py-2">
      <mat-checkbox
        [checked]="seleccion().includes(t.id)"
        (change)="alternar(t.id)"
        [aria-label]="'Seleccionar ticket ' + t.id"
      />
      <span class="w-16 text-sm text-texto-suave">#{{ t.id }}</span>
      <span class="min-w-0 flex-1">
        <span class="block truncate">{{ t.hogar_nombre }} · {{ t.subido_por ?? '—' }}</span>
        <span class="block truncate text-xs text-texto-suave"
          >{{ t.actualizado | date: 'short' }} · {{ t.intentos }} intentos · {{ t.error }}</span
        >
      </span>
      <app-estado-ticket [estado]="t.estado" />
    </li>
  } @empty {
    <li class="py-4 text-texto-suave">Nada por aquí. 🎉</li>
  }
</ul>

<h2 class="mt-6 mb-2 text-lg font-medium">Importaciones paradas</h2>
<ul class="divide-y">
  @for (i of paradas.data()?.results ?? []; track i.id) {
    <li class="flex items-center gap-3 py-2">
      <span class="min-w-0 flex-1 truncate"
        >{{ i.hogar_nombre }} · {{ i.nombre_original }}
        <span class="block text-xs text-texto-suave"
          >{{ i.estado }} · {{ i.progreso }} % · subida {{ i.creado | date: 'short' }}</span
        ></span
      >
      <button mat-stroked-button (click)="detener(i.id)">Detener</button>
    </li>
  } @empty {
    <li class="py-4 text-texto-suave">Ninguna.</li>
  }
</ul>

<h2 class="mt-6 mb-2 text-lg font-medium">Importaciones con error</h2>
<ul class="divide-y">
  @for (i of importaciones.data()?.results ?? []; track i.id) {
    <li class="flex items-center gap-3 py-2">
      <span class="min-w-0 flex-1 truncate"
        >{{ i.hogar_nombre }} · {{ i.nombre_original }}
        <span class="block text-xs text-error">{{ i.error }}</span></span
      >
      <button mat-stroked-button (click)="deshacer(i.id)">Deshacer</button>
    </li>
  } @empty {
    <li class="py-4 text-texto-suave">Ninguna.</li>
  }
</ul>
```

Las importaciones **paradas** (`?parada=true`: más de 30 minutos sin moverse) tienen su botón *Detener* (módulo 79): pasan a `error`, la lista se refresca y aparecen abajo, entre las que tienen error, con *Deshacer*. Los tickets atascados no necesitan botón propio: *Reprocesar* ya los vuelve a encolar.

![Panel de soporte](img/81-soporte.png)

```ts
// src/app/features/soporte/components/buscador/buscador.ts
import { Component, DestroyRef, inject, input, output } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { debounceTime, distinctUntilChanged, Subject } from 'rxjs';

import { RETARDO_BUSQUEDA_MS } from '../../../../shared/utils/flujos';

@Component({
  selector: 'app-buscador',
  imports: [MatFormFieldModule, MatInputModule, MatIconModule],
  templateUrl: './buscador.html',
})
export class Buscador {
  readonly placeholder = input('Buscar');
  readonly buscar = output<string>();
  protected readonly texto = new Subject<string>();

  constructor() {
    this.texto
      .pipe(
        debounceTime(RETARDO_BUSQUEDA_MS),
        distinctUntilChanged(),
        takeUntilDestroyed(inject(DestroyRef)),
      )
      .subscribe((t) => this.buscar.emit(t));
  }
}
```

```html
<!-- src/app/features/soporte/components/buscador/buscador.html -->
<mat-form-field class="w-full max-w-md" subscriptSizing="dynamic">
  <mat-icon matPrefix>search</mat-icon>
  <input
    #campoBusqueda
    matInput
    type="search"
    [placeholder]="placeholder()"
    [attr.aria-label]="placeholder()"
    (input)="texto.next(campoBusqueda.value)"
  />
</mat-form-field>
```

```ts
// src/app/features/soporte/pages/hogares-soporte/hogares-soporte.ts
import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';
import { injectQuery, keepPreviousData } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Buscador } from '../../components/buscador/buscador';
import { SoporteApi } from '../../services/soporte-api';

@Component({
  selector: 'app-hogares-soporte',
  imports: [DatePipe, RouterLink, MatTableModule, MatPaginatorModule, Buscador],
  templateUrl: './hogares-soporte.html',
})
export default class HogaresSoporte {
  private readonly api = inject(SoporteApi);
  protected readonly columnas = ['nombre', 'miembros', 'movimientos', 'creado'];
  protected readonly busqueda = signal('');
  protected readonly pagina = signal(1);
  protected readonly hogares = injectQuery(() => ({
    queryKey: ['soporte', 'hogares', this.busqueda(), this.pagina()],
    queryFn: () =>
      lastValueFrom(this.api.hogares({ search: this.busqueda(), page: this.pagina() })),
    placeholderData: keepPreviousData,
  }));

  protected paginar(e: PageEvent) {
    this.pagina.set(e.pageIndex + 1);
  }
}
```

```html
<!-- src/app/features/soporte/pages/hogares-soporte/hogares-soporte.html -->
<app-buscador
  placeholder="Nombre, id o email de un miembro"
  (buscar)="busqueda.set($event); pagina.set(1)"
/>
<table mat-table [dataSource]="hogares.data()?.results ?? []" class="mt-2">
  <ng-container matColumnDef="nombre">
    <th mat-header-cell *matHeaderCellDef>Hogar</th>
    <td mat-cell *matCellDef="let h">
      <a [routerLink]="[h.id]" class="underline">{{ h.nombre }}</a>
      <span class="text-xs text-texto-suave">#{{ h.id }}</span>
    </td>
  </ng-container>
  <ng-container matColumnDef="miembros">
    <th mat-header-cell *matHeaderCellDef>Miembros</th>
    <td mat-cell *matCellDef="let h">{{ h.num_miembros }}</td>
  </ng-container>
  <ng-container matColumnDef="movimientos">
    <th mat-header-cell *matHeaderCellDef>Movimientos</th>
    <td mat-cell *matCellDef="let h">{{ h.num_movimientos }}</td>
  </ng-container>
  <ng-container matColumnDef="creado">
    <th mat-header-cell *matHeaderCellDef>Alta</th>
    <td mat-cell *matCellDef="let h">{{ h.creado | date: 'shortDate' }}</td>
  </ng-container>
  <tr mat-header-row *matHeaderRowDef="columnas"></tr>
  <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
</table>
<mat-paginator
  [length]="hogares.data()?.count ?? 0"
  [pageSize]="20"
  [pageIndex]="pagina() - 1"
  (page)="paginar($event)"
  hidePageSize
/>
```

```ts
// src/app/features/soporte/pages/hogar-soporte/hogar-soporte.ts
import { DatePipe } from '@angular/common';
import { Component, inject, input, numberAttribute } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { injectQuery } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { SoporteApi } from '../../services/soporte-api';

@Component({
  selector: 'app-hogar-soporte',
  imports: [DatePipe, RouterLink, MatButtonModule, MatIconModule],
  templateUrl: './hogar-soporte.html',
})
export default class HogarSoporte {
  private readonly api = inject(SoporteApi);
  readonly hogarId = input.required({ transform: numberAttribute });
  protected readonly hogar = injectQuery(() => ({
    queryKey: ['soporte', 'hogar', this.hogarId()],
    queryFn: () => lastValueFrom(this.api.hogar(this.hogarId())),
  }));
}
```

```html
<!-- src/app/features/soporte/pages/hogar-soporte/hogar-soporte.html -->
<a mat-button routerLink=".."><mat-icon>arrow_back</mat-icon> Hogares</a>
@if (hogar.data(); as h) {
  <h2 class="mt-2 text-xl font-medium">
    {{ h.nombre }} <span class="text-sm text-texto-suave">#{{ h.id }}</span>
  </h2>
  <p class="text-texto-suave">
    {{ h.num_movimientos }} movimientos · alta {{ h.creado | date: 'longDate' }} ·
    {{ h.zona_horaria }}
  </p>
  <h3 class="mt-4 font-medium">Miembros</h3>
  <ul class="divide-y">
    @for (m of h.miembros; track m.usuario) {
      <li class="flex justify-between py-2">
        <span>{{ m.email }}</span
        ><span class="text-texto-suave">{{ m.rol }}</span>
      </li>
    }
  </ul>
  <a mat-stroked-button class="mt-4" routerLink="../../auditoria" [queryParams]="{ q: h.nombre }"
    ><mat-icon>history</mat-icon> Ver su actividad en la auditoría</a
  >
}
```

```ts
// src/app/features/soporte/pages/usuarios-soporte/usuarios-soporte.ts
import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatSlideToggle, MatSlideToggleModule } from '@angular/material/slide-toggle';
import {
  injectMutation,
  injectQuery,
  keepPreviousData,
  QueryClient,
} from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { UsuarioSoporte } from '../../../../core/api/tipos';
import { Avisos } from '../../../../core/http/avisos';
import { ErrorApi } from '../../../../core/http/errores';
import { Buscador } from '../../components/buscador/buscador';
import { SoporteApi } from '../../services/soporte-api';

@Component({
  selector: 'app-usuarios-soporte',
  imports: [DatePipe, MatSlideToggleModule, MatPaginatorModule, Buscador],
  templateUrl: './usuarios-soporte.html',
})
export default class UsuariosSoporte {
  private readonly api = inject(SoporteApi);
  private readonly queryClient = inject(QueryClient);
  private readonly avisos = inject(Avisos);
  protected readonly busqueda = signal('');
  protected readonly pagina = signal(1);
  protected readonly usuarios = injectQuery(() => ({
    queryKey: ['soporte', 'usuarios', this.busqueda(), this.pagina()],
    queryFn: () =>
      lastValueFrom(this.api.usuarios({ search: this.busqueda(), page: this.pagina() })),
    placeholderData: keepPreviousData,
  }));

  protected readonly activar = injectMutation(() => ({
    mutationFn: ({
      usuario,
      activo,
    }: {
      usuario: UsuarioSoporte;
      activo: boolean;
      interruptor: MatSlideToggle;
    }) => lastValueFrom(this.api.activar(usuario.id, activo)),
    onSuccess: (u) => this.avisos.exito(`${u.email} ${u.is_active ? 'activado' : 'desactivado'}`),
    onError: (e, { activo, interruptor }) => {
      // El interruptor ya cambió al pulsarlo. La lista que vuelve a pedir onSettled trae lo mismo que había (y
      // TanStack Query conserva la referencia): [checked] no cambia y Angular no lo reescribiría. Se devuelve aquí.
      interruptor.checked = !activo;
      if (e instanceof ErrorApi && e.tipo === 'validacion')
        this.avisos.error(Object.values(e.errores)[0]?.[0] ?? e.titulo);
    },
    onSettled: () => this.queryClient.invalidateQueries({ queryKey: ['soporte', 'usuarios'] }),
  }));

  protected paginar(e: PageEvent) {
    this.pagina.set(e.pageIndex + 1);
  }
}
```

```html
<!-- src/app/features/soporte/pages/usuarios-soporte/usuarios-soporte.html -->
<app-buscador placeholder="Email o nombre" (buscar)="busqueda.set($event); pagina.set(1)" />
<ul class="mt-2 divide-y">
  @for (u of usuarios.data()?.results ?? []; track u.id) {
    <li class="flex items-center gap-3 py-2">
      <span class="min-w-0 flex-1">
        <span class="block truncate"
          >{{ u.email }}
          @if (u.is_staff) {
            <span class="text-xs text-primario">personal</span>
          }
        </span>
        <span class="block text-xs text-texto-suave"
          >{{ u.nombre }} {{ u.apellidos }} · alta {{ u.fecha_alta | date: 'shortDate' }} · último
          acceso {{ (u.last_login | date: 'short') ?? 'nunca' }}</span
        >
      </span>
      <!-- la API decide si puedes: el grupo Soporte recibe 403 y el interruptor vuelve a su sitio (onError) -->
      <mat-slide-toggle
        [checked]="u.is_active"
        (change)="
          activar.mutate({ usuario: u, activo: $event.checked, interruptor: $event.source })
        "
        >Activo</mat-slide-toggle
      >
    </li>
  }
</ul>
<mat-paginator
  [length]="usuarios.data()?.count ?? 0"
  [pageSize]="20"
  [pageIndex]="pagina() - 1"
  (page)="paginar($event)"
  hidePageSize
/>
```

```ts
// src/app/features/soporte/pages/auditoria/auditoria.ts
import { DatePipe, JsonPipe, KeyValuePipe } from '@angular/common';
import { Component, inject, input, linkedSignal } from '@angular/core';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatSelectModule } from '@angular/material/select';
import { injectQuery, keepPreviousData } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { Buscador } from '../../components/buscador/buscador';
import { SoporteApi } from '../../services/soporte-api';

const MODELOS = [
  { valor: '', texto: 'Todo' },
  { valor: 'finanzas.movimiento', texto: 'Movimientos' },
  { valor: 'tickets.ticket', texto: 'Tickets' },
  { valor: 'importaciones.importacion', texto: 'Importaciones' },
  { valor: 'usuarios.usuario', texto: 'Usuarios' },
];

@Component({
  selector: 'app-auditoria',
  imports: [
    DatePipe,
    JsonPipe,
    KeyValuePipe,
    MatExpansionModule,
    MatFormFieldModule,
    MatSelectModule,
    MatPaginatorModule,
    Buscador,
  ],
  templateUrl: './auditoria.html',
})
export default class Auditoria {
  private readonly api = inject(SoporteApi);
  protected readonly modelos = MODELOS;
  readonly busquedaInicial = input<string>(undefined, { alias: 'q' }); // ?q= desde la ficha de un hogar
  protected readonly q = linkedSignal(() => this.busquedaInicial() ?? '');
  protected readonly modelo = linkedSignal(() => '');
  protected readonly pagina = linkedSignal(() => 1);

  protected readonly registros = injectQuery(() => ({
    queryKey: ['soporte', 'auditoria', this.q(), this.modelo(), this.pagina()],
    queryFn: () =>
      lastValueFrom(
        this.api.auditoria({ search: this.q(), modelo: this.modelo(), page: this.pagina() }),
      ),
    placeholderData: keepPreviousData,
  }));

  protected paginar(e: PageEvent) {
    this.pagina.set(e.pageIndex + 1);
  }
}
```

```html
<!-- src/app/features/soporte/pages/auditoria/auditoria.html -->
<div class="flex flex-wrap items-center gap-2">
  <app-buscador
    class="flex-1"
    placeholder="Objeto o email de quien lo hizo"
    (buscar)="q.set($event); pagina.set(1)"
  />
  <mat-form-field subscriptSizing="dynamic" class="w-48">
    <mat-label>Tipo</mat-label>
    <mat-select [value]="modelo()" (selectionChange)="modelo.set($event.value); pagina.set(1)">
      @for (m of modelos; track m.valor) {
        <mat-option [value]="m.valor">{{ m.texto }}</mat-option>
      }
    </mat-select>
  </mat-form-field>
</div>
<mat-accordion class="mt-3 block">
  @for (r of registros.data()?.results ?? []; track r.id) {
    <mat-expansion-panel>
      <mat-expansion-panel-header>
        <mat-panel-title>{{ r.accion }} · {{ r.representacion }}</mat-panel-title>
        <mat-panel-description
          >{{ r.fecha | date: 'short' }} · {{ r.usuario ?? 'sistema' }}</mat-panel-description
        >
      </mat-expansion-panel-header>
      <p class="text-xs text-texto-suave">{{ r.modelo }} #{{ r.object_id }}</p>
      <table class="mt-2 text-sm">
        @for (c of r.cambios | keyvalue; track c.key) {
          <tr>
            <td class="pr-4 font-medium">{{ c.key }}</td>
            <td class="text-texto-suave">{{ c.value | json }}</td>
          </tr>
        }
      </table>
    </mat-expansion-panel>
  }
</mat-accordion>
<mat-paginator
  [length]="registros.data()?.count ?? 0"
  [pageSize]="20"
  [pageIndex]="pagina() - 1"
  (page)="paginar($event)"
  hidePageSize
/>
```

```ts
// src/app/features/soporte/pages/tareas/tareas.ts
import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatSlideToggle, MatSlideToggleModule } from '@angular/material/slide-toggle';
import { injectMutation, injectQuery, QueryClient } from '@tanstack/angular-query-experimental';
import { lastValueFrom } from 'rxjs';

import { SoporteApi } from '../../services/soporte-api';

@Component({
  selector: 'app-tareas',
  imports: [DatePipe, MatSlideToggleModule],
  templateUrl: './tareas.html',
})
export default class Tareas {
  private readonly api = inject(SoporteApi);
  private readonly queryClient = inject(QueryClient);
  protected readonly tareas = injectQuery(() => ({
    queryKey: ['soporte', 'tareas'],
    queryFn: () => lastValueFrom(this.api.tareas()),
  }));
  protected readonly cambiar = injectMutation(() => ({
    mutationFn: ({ id, activa }: { id: number; activa: boolean; interruptor: MatSlideToggle }) =>
      lastValueFrom(this.api.pausar(id, activa)),
    // si falla, el interruptor vuelve a su sitio: la lista recargada trae lo mismo y [checked] no lo reescribiría
    onError: (_e, { activa, interruptor }) => (interruptor.checked = !activa),
    onSettled: () => this.queryClient.invalidateQueries({ queryKey: ['soporte', 'tareas'] }),
  }));
}
```

```html
<!-- src/app/features/soporte/pages/tareas/tareas.html -->
<p class="mb-2 text-sm text-texto-suave">
  Tareas de Celery Beat (módulo 78). Pausar una no la borra: Beat deja de lanzarla hasta que la
  reactives.
</p>
<ul class="divide-y">
  @for (t of tareas.data() ?? []; track t.id) {
    <li class="flex items-center gap-3 py-2">
      <span class="min-w-0 flex-1">
        <span class="block">{{ t.name }}</span>
        <span class="block text-xs text-texto-suave"
          >{{ t.horario }} · {{ t.task }} · última:
          {{ (t.last_run_at | date: 'short') ?? 'nunca' }} ({{ t.total_run_count }})</span
        >
      </span>
      <mat-slide-toggle
        [checked]="t.enabled"
        (change)="cambiar.mutate({ id: t.id, activa: $event.checked, interruptor: $event.source })"
        >Activa</mat-slide-toggle
      >
    </li>
  }
</ul>
```

- **Pestañas que son *routes*** (`mat-tab-nav-bar` + `routerLink`): cada pestaña tiene su URL, se puede enlazar y se carga al visitarla.
- **El panel se refresca solo cada 30 s** (`refetchInterval`): es una pantalla "de guardia".
- **Las acciones prohibidas fallan con elegancia**: el interruptor "Activo" de un usuario lo ve también el grupo Soporte; si lo pulsa, la API responde 403 y el *interceptor* muestra el aviso. Lo que **no** basta es que `onSettled` vuelva a pedir la lista: `mat-slide-toggle` cambió su estado al pulsarlo, la lista trae lo mismo que había (y TanStack Query conserva la referencia, *structural sharing*), así que `[checked]="u.is_active"` no cambia y Angular no reescribe el *input*. El interruptor se quedaría en "desactivado" con el usuario activo. Por eso la *mutation* recibe el propio interruptor (`$event.source`) y `onError` lo devuelve (`interruptor.checked = !activo`); lo mismo en `Tareas`. Lo prueba `usuarios-soporte.spec.ts`: sin esa línea, falla con `aria-checked` en `false`.
- **Búsquedas con `debounceTime`** en un *component* reutilizable, y `keepPreviousData` en las tablas paginadas.

## 7. PWA

```bash
npx ng add @angular/pwa
```

Añade `provideServiceWorker(...)` a `app.config.ts`, el `manifest.webmanifest`, los iconos y `ngsw-config.json`. Lo ajustamos. Primero, `public/manifest.webmanifest`, con el nombre, la descripción, el idioma y los colores de Gastos:

```json
{
  "name": "Gastos del hogar",
  "short_name": "Gastos",
  "display": "standalone",
  "scope": "/",
  "start_url": "/",
  "icons": [
    {
      "src": "icons/icon-72x72.png",
      "sizes": "72x72",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-96x96.png",
      "sizes": "96x96",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-128x128.png",
      "sizes": "128x128",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-144x144.png",
      "sizes": "144x144",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-152x152.png",
      "sizes": "152x152",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-192x192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-384x384.png",
      "sizes": "384x384",
      "type": "image/png",
      "purpose": "maskable any"
    },
    {
      "src": "icons/icon-512x512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "maskable any"
    }
  ],
  "description": "Control de gastos compartidos: tickets, extractos y presupuestos.",
  "lang": "es",
  "theme_color": "#005cbb",
  "background_color": "#fdfbff"
}
```

Y `ngsw-config.json`, con las exclusiones de `navigationUrls` para la API, el *socket*, los archivos y las sondas (`!/api/**`, `!/ws/**`, `!/media/**`, `!/health/**`):

```json
{
  "$schema": "./node_modules/@angular/service-worker/config/schema.json",
  "index": "/index.html",
  "assetGroups": [
    {
      "name": "app",
      "installMode": "prefetch",
      "resources": {
        "files": [
          "/favicon.ico",
          "/index.html",
          "/manifest.webmanifest",
          "/*.css",
          "/*.js"
        ]
      }
    },
    {
      "name": "assets",
      "installMode": "lazy",
      "updateMode": "prefetch",
      "resources": {
        "files": [
          "/**/*.(svg|cur|jpg|jpeg|png|apng|webp|avif|gif|otf|ttf|woff|woff2)"
        ]
      }
    }
  ],
  "navigationUrls": [
    "/**",
    "!/**/*.*",
    "!/**/*__*",
    "!/**/*__*/**",
    "!/api/**",
    "!/ws/**",
    "!/media/**",
    "!/health/**"
  ]
}
```

- **Solo se cachea la aplicación** (el *app shell*), no los datos: la API devuelve datos privados que cambian (y el *dashboard* ya se revalida con ETag). Una PWA que enseña saldos de hace una semana sin avisar hace más daño que bien.
- **`navigationUrls`**: el *service worker* responde con `index.html` a cualquier **navegación** (para que `/hogares/3/tickets` funcione sin conexión). Pero `/api/docs/` (Swagger), `/media/…` o `/health/…` no son *routes* de la SPA: si no se excluyen, el *service worker* las "secuestra" y en lugar de Swagger se ve la app.
- **`prefetch` descarga todos los *chunks***: `"/*.js"` en el grupo `app`, con `installMode: "prefetch"`, incluye también los *lazy* de Soporte y Chart.js. Con la PWA instalada, el código de Soporte acaba en el navegador de cualquiera, aunque nunca lo ejecute. Por eso nada se apoya en que el código "no llegue". Si se quisiera evitar, los *chunks* *lazy* irían a un grupo con `installMode: "lazy"`.
- **Las actualizaciones**: Gastos no añade el aviso con `SwUpdate` del módulo 61. El *service worker* descarga la versión nueva en segundo plano y la sirve en la siguiente carga; si una pestaña antigua pide un *chunk* que ya no existe, `recargarUnaVez` (módulo 80) recarga. Añadir el aviso "Hay una versión nueva" es copiar `core/pwa/pwa.ts` de la biblioteca.

---

## ✅ Resultado de la fase

La app completa: *real-time* de verdad (la pantalla se actualiza sola cuando otro miembro del hogar, el *worker* de OCR o el equipo de soporte cambia algo), tickets desde el móvil, importaciones con *preview*, *dashboard* con gráficos que no pesan en la carga inicial, informes, *backoffice* para el personal e instalable como app. Todo sobre la misma API y con los tipos generados de su *schema*.

> 🔎 **Comprobado *end-to-end* con Playwright** (módulo 82) contra el *backend* en modo E2E: subir una foto de ticket → OCR con Tesseract → IA (simulada, un *fake*) → gasto creado y estado "Listo" sin recargar; importar un CSV → *preview* → confirmar → "Completada", con las tres notificaciones llegando por el WebSocket a la campana; y el personal de soporte navegando el panel, los hogares, los usuarios, la auditoría y las tareas. Sin errores en la consola.

## 🏋️ Ejercicio

1. **Compartir desde la galería**: añade `share_target` al *manifest* para que, en el móvil, se pueda "compartir" una foto con la app y se abra la subida de tickets con ella.
2. **Indicador de conexión**: muestra un aviso discreto cuando la app lleve más de 10 s **sin estar** `conectado` (ojo: mientras reintenta, `estado()` alterna entre `desconectado` y `conectando`), y quítalo al reconectar.
3. **Recategorizar desde Soporte**: en la ficha de un hogar, lista los movimientos sin categoría (añade un filtro `sin_categoria` a `/backoffice/movimientos/`) y permite recategorizarlos en bloque con el *endpoint* del módulo 79.
4. **Modo oscuro manual**: un botón que alterne `color-scheme` entre `light`, `dark` y "del sistema", recordado en `localStorage`.

<details>
<summary>Solución</summary>

> 💡 **El ejercicio 2 se apoya en un detalle de `TiempoReal`.** Cuando el servidor cierra el *socket* limpiamente (4000 "cambiaron tus hogares", 4401 "ticket caducado"), la app reconecta gracias a `takeUntil(cerrado)` en el latido: `merge(socket, latido)` solo completa cuando completan **los dos**, y `latido` es un `interval` que no termina, así que sin ese `takeUntil` `repeat()` no se dispararía nunca y la app **no volvería a conectarse**. Hay un test E2E que lo comprueba: tras un cierre 4000 hay 2 conexiones (sin el `takeUntil`, se quedaría en 1).

**1. Compartir desde la galería.** Tres piezas. La primera, el *manifest*:

```json
"share_target": {
  "action": "/compartir",
  "method": "POST",
  "enctype": "multipart/form-data",
  "params": {
    "files": [
      {
        "name": "ticket",
        "accept": ["image/jpeg", "image/png", "image/webp", "application/pdf"]
      }
    ]
  }
}
```

Al compartir, el sistema hace un **`POST` multipart** a `/compartir`. Ni Angular ni el servidor estático saben atenderlo, y el *service worker* de Angular tampoco. Por eso la segunda pieza es un *service worker* propio que **envuelve** (*wraps*) al de Angular, como recomienda su documentación:

```javascript
// public/sw-gastos.js
/*
 * Service worker de la app = el de Angular (ngsw-worker.js) + "compartir con Gastos" (módulo 81).
 *
 * El manifest declara un share_target: al compartir una foto desde la galería del móvil, el sistema
 * hace un POST multipart a /compartir. ngsw no sabe qué hacer con eso, así que lo atendemos aquí:
 * guardamos el archivo en la Cache Storage y redirigimos (303) a la página /compartir de Angular,
 * que lo recoge. Este listener se registra ANTES de importar ngsw: es el primero en verlo.
 */
// Los mismos valores que en src/app/core/compartir/archivo-compartido.ts (este archivo no puede importarlos):
// son el contrato entre los dos.
const CACHE = 'gastos-compartido';
const CLAVE = '/compartido/ticket';

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'POST' || url.pathname !== '/compartir') return;
  event.respondWith(
    (async () => {
      const datos = await event.request.formData();
      const archivo = datos.get('ticket');
      if (archivo instanceof File) {
        const cache = await caches.open(CACHE);
        await cache.put(
          CLAVE,
          new Response(archivo, {
            headers: { 'Content-Type': archivo.type, 'X-Nombre': encodeURIComponent(archivo.name) },
          }),
        );
      }
      return Response.redirect('/compartir', 303); // 303: el navegador sigue con un GET
    })(),
  );
  event.stopImmediatePropagation(); // ngsw también respondería a la petición: que no la vea
});

importScripts('./ngsw-worker.js');
```

```typescript
// app.config.ts
    provideServiceWorker('sw-gastos.js', { enabled: !isDevMode(), registrationStrategy: 'registerWhenStable:30000' }),
```

Dos detalles importan aquí. El *listener* se registra **antes** del `importScripts` y llama a `stopImmediatePropagation()`: ngsw responde a **todas** las *requests*, también a los `POST`, y un segundo `respondWith` fallaría. Y la *response* es un ***redirect* 303**, para que el navegador siga con un `GET` normal a `/compartir`.

La tercera pieza es la página de Angular, que recoge el archivo una sola vez y lo lleva a la pantalla de tickets:

```ts
// core/compartir/archivo-compartido.ts
import { Service, signal } from '@angular/core';

// Los mismos valores que en public/sw-gastos.js, que es JavaScript suelto y no puede importarlos: son el
// contrato entre los dos (el service worker guarda el archivo ahí y esta clase lo recoge).
const CACHE = 'gastos-compartido';
const CLAVE = '/compartido/ticket';

/**
 * El archivo que llega por "compartir" (share_target, módulo 81). Lo deja el service worker en la
 * Cache Storage; aquí se recoge UNA vez y se guarda en memoria hasta que la pantalla de tickets lo toma.
 */
@Service()
export class ArchivoCompartido {
  private readonly pendiente = signal<File | null>(null);

  /** Saca el archivo de la caché (y lo borra de allí): un segundo intento devuelve null. */
  async recoger(): Promise<File | null> {
    if (!('caches' in globalThis)) return null;
    const cache = await caches.open(CACHE);
    const respuesta = await cache.match(CLAVE);
    if (!respuesta) return null;
    await cache.delete(CLAVE);
    const nombre = decodeURIComponent(respuesta.headers.get('X-Nombre') ?? 'ticket');
    // Los bytes, no el Blob: un Blob de otro "realm" (el de la Response) dentro de File no siempre se copia como
    // tal (en jsdom acaba siendo el texto "[object Blob]"); un ArrayBuffer vale en todos
    const archivo = new File([await respuesta.arrayBuffer()], nombre, {
      type: respuesta.headers.get('Content-Type') ?? '',
    });
    this.pendiente.set(archivo);
    return archivo;
  }

  /** Para la pantalla de tickets: lo entrega y lo olvida. */
  tomar(): File | null {
    const archivo = this.pendiente();
    this.pendiente.set(null);
    return archivo;
  }
}
```

```ts
// features/tickets/pages/compartir/compartir.ts
import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { Router } from '@angular/router';

import { RUTA_HOGARES } from '../../../../core/config';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { ArchivoCompartido } from '../../../../core/compartir/archivo-compartido';

/** /compartir: a dónde llega el share_target tras pasar por el service worker. Elige hogar y sigue. */
@Component({
  selector: 'app-compartir',
  imports: [MatButtonModule],
  templateUrl: './compartir.html',
})
export default class Compartir implements OnInit {
  protected readonly store = inject(HogarStore);
  private readonly compartido = inject(ArchivoCompartido);
  private readonly router = inject(Router);
  protected readonly sinArchivo = signal(false);
  protected readonly elegir = signal(false);

  async ngOnInit() {
    const [archivo] = await Promise.all([this.compartido.recoger(), this.store.cargar()]);
    if (!archivo) return this.sinArchivo.set(true);
    const hogares = this.store.hogares();
    const destino = this.store.ultimo() ?? (hogares.length === 1 ? hogares[0].id : null);
    if (destino) this.ir(destino);
    else this.elegir.set(true);
  }

  protected ir(hogarId: number) {
    this.router.navigate([RUTA_HOGARES, hogarId, 'tickets'], { replaceUrl: true });
  }
}
```

```html
<!-- features/tickets/pages/compartir/compartir.html -->
@if (sinArchivo()) {
  <p class="mt-8 text-center text-texto-suave">
    No ha llegado ningún archivo. Compártelo de nuevo desde la galería.
  </p>
} @else if (elegir()) {
  <h1 class="mb-4 text-2xl font-medium">¿A qué hogar subes el ticket?</h1>
  <div class="grid gap-3 sm:grid-cols-2">
    @for (h of store.hogares(); track h.id) {
      <button mat-stroked-button class="!h-auto !p-4" (click)="ir(h.id)">{{ h.nombre }}</button>
    }
  </div>
}
```

La *page* `/compartir` es de la *feature* de tickets (su destino es la subida de un ticket); `ArchivoCompartido` va a `core/`, porque es un *singleton* con *state* que el *service worker* llena y que leen dos *pages*. En la *route*: `{ path: 'compartir', loadComponent: () => import('./features/tickets/pages/compartir/compartir') }`, dentro de las *routes* con *session*. Si no la hay, el *login* devuelve a `/compartir` y el archivo sigue en la *cache*. En `Tickets`, `protected readonly compartido = inject(ArchivoCompartido).tomar();` se pasa a `<app-subir-ticket [compartido]="compartido">`. Allí, un `linkedSignal` lo deja **pendiente de confirmar**, con la cuenta elegida, en vez de subirlo solo:

```typescript
  /** Foto llegada por "compartir" (módulo 81): no se sube sola; el usuario elige la cuenta y confirma. */
  readonly compartido = input<File | null>(null);
  // …
  protected readonly pendiente = linkedSignal(() => this.compartido());
  // …
  protected subirPendiente() {
    const archivo = this.pendiente();
    this.pendiente.set(null);
    if (archivo) this.pedirSubida(archivo);
  }
```

```html
@if (pendiente(); as p) {
  <div class="flex w-full items-center gap-2 rounded bg-superficie-alta p-2" role="status">
    <mat-icon>share</mat-icon>
    <span class="min-w-0 flex-1 truncate">Compartido: {{ p.name }}</span>
    <button mat-flat-button type="button" [disabled]="!cuenta()" (click)="subirPendiente()">Subir</button>
    <button mat-button type="button" (click)="pendiente.set(null)">Descartar</button>
  </div>
}
```

"Subir" pasa el archivo por las mismas comprobaciones que uno elegido a mano (`pedirSubida`) y lo pide a la *page* con el mismo `output`: el *component* sigue sin saber cómo se sube.

El *service worker* solo existe en producción, así que no basta con `ng serve`. La comprobación es un *spec* de Playwright que hace lo mismo que el sistema operativo (una navegación `POST` multipart a `/compartir`) y va con los de producción del módulo 83, que levantan el *build* detrás de Caddy (`compose.prod.yaml` + `compose.ci.yaml`, módulo 83, ejercicio 4). Con ese *stack* arriba:

```bash
cd frontend && npx playwright test -c playwright.produccion.config.ts compartir
```

```ts
// e2e-produccion/compartir.spec.ts
import { expect, test } from '@playwright/test';

/**
 * Módulo 81, ejercicio 1: compartir una foto con la PWA (share_target). El service worker solo existe en el
 * build de producción, así que va con los de e2e-produccion (playwright.produccion.config.ts, módulo 83).
 */
const DEMO = { email: 'demo@example.com', password: 'demo12345-demo' };

test('compartir una foto: el SW la guarda, la pantalla la ofrece y se sube una sola vez', async ({
  page,
  request,
}) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill(DEMO.email);
  await page.getByLabel('Contraseña').fill(DEMO.password);
  await page.getByRole('button', { name: 'Entrar' }).click();
  await expect(page).not.toHaveURL(/login/);

  // registerWhenStable:30000: el SW tarda en registrarse. La primera vez no controla la página que lo registró
  // (hasta recargar): y sin control, el POST de compartir iría al servidor
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
  if (!(await page.evaluate(() => navigator.serviceWorker.controller !== null)))
    await page.reload();
  await expect
    .poll(() => page.evaluate(() => navigator.serviceWorker.controller?.scriptURL ?? ''), {
      timeout: 45_000,
    })
    .toMatch(/sw-gastos\.js$/);

  const manifest = await (await request.get('/manifest.webmanifest')).json();
  expect(manifest.share_target.action).toBe('/compartir');
  expect(manifest.share_target.params.files[0].name).toBe('ticket');

  // Lo que hace el sistema operativo al compartir: una navegación POST multipart a /compartir.
  // La foto se dibuja en un canvas: un JPEG de verdad, que el backend acepta
  await page.evaluate(async () => {
    const canvas = Object.assign(document.createElement('canvas'), { width: 60, height: 80 });
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = '#eee';
    ctx.fillRect(0, 0, 60, 80);
    const blob = await new Promise<Blob>((r) => canvas.toBlob((b) => r(b!), 'image/jpeg'));
    const form = Object.assign(document.createElement('form'), {
      method: 'POST',
      action: '/compartir',
      enctype: 'multipart/form-data',
    });
    const input = Object.assign(document.createElement('input'), { type: 'file', name: 'ticket' });
    const dt = new DataTransfer();
    dt.items.add(new File([blob], 'foto galería.jpg', { type: 'image/jpeg' }));
    input.files = dt.files;
    form.append(input);
    document.body.append(form);
    form.submit();
  });

  await page.waitForURL('**/hogares/1/tickets', { timeout: 20_000 });
  const aviso = page.getByRole('status').filter({ hasText: 'Compartido' });
  await expect(aviso).toContainText('foto galería.jpg');
  const subida = page.waitForResponse(
    (r) => r.url().endsWith('/tickets/') && r.request().method() === 'POST',
  );
  await aviso.getByRole('button', { name: 'Subir' }).click();
  expect((await subida).status()).toBe(202);
  await expect(aviso).toHaveCount(0);

  // La caché del SW ya no lo tiene: volver a /compartir no lo sube otra vez
  await page.goto('/compartir');
  await expect(page.getByText('No ha llegado ningún archivo')).toBeVisible();
});
```

> 💡 En un móvil real, el destino "Gastos" aparece en el menú Compartir **después de instalar la PWA** (Android/Chrome; iOS no admite `share_target`). Si el SW aún no controla la página, el `POST` llegaría al servidor y daría error: por eso el destino solo se ofrece a quien ya instaló la app.

**2. Indicador de conexión.**

```ts
// core/tiempo-real/aviso-conexion/aviso-conexion.ts
import { Component, inject, Signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { distinctUntilChanged, map, of, startWith, switchMap, timer } from 'rxjs';

import { EstadoConexion } from '../interfaces/tiempo-real.models';
import { TiempoReal } from '../tiempo-real';

/**
 * true cuando lleva más de `ms` SIN estar conectado. No vale "más de 10 s en desconectado": mientras
 * reintenta, el estado alterna desconectado → conectando → desconectado… y el reloj nunca llegaría a 10 s.
 * Debe llamarse en un contexto de inyección (toObservable/toSignal).
 */
export function sinConexionDurante(estado: Signal<EstadoConexion>, ms = 10_000): Signal<boolean> {
  return toSignal(
    toObservable(estado).pipe(
      map((e) => e === 'conectado'),
      distinctUntilChanged(), // conectando ↔ desconectado no reinicia la cuenta
      switchMap((conectado) =>
        conectado
          ? of(false)
          : timer(ms).pipe(
              map(() => true),
              startWith(false),
            ),
      ),
    ),
    { initialValue: false },
  );
}

/** Aviso discreto: abajo, sin tapar nada, y anunciado a los lectores de pantalla (role="status"). */
@Component({
  selector: 'app-aviso-conexion',
  imports: [MatIconModule],
  templateUrl: './aviso-conexion.html',
})
export class AvisoConexion {
  protected readonly sinConexion = sinConexionDurante(inject(TiempoReal).estado);
}
```

```html
<!-- core/tiempo-real/aviso-conexion/aviso-conexion.html -->
@if (sinConexion()) {
  <div
    role="status"
    class="fixed bottom-3 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full bg-superficie-alta px-4 py-2 text-sm shadow"
  >
    <mat-icon class="!size-4 !text-base">cloud_off</mat-icon>
    Sin conexión en tiempo real. Reintentando…
  </div>
}
```

Va una vez en el *shell* (`<app-aviso-conexion />` tras el `<main>`). El matiz importante es **qué** se mide. "Más de 10 s en `desconectado`" no funciona: mientras reintenta, el estado pasa por `conectando` y vuelve a `desconectado`, y ese tramo nunca dura 10 s seguidos. Hay un *unit test* con tiempos simulados (*fake timers*: `vi.useFakeTimers` y `TestBed.tick()` para que `toObservable` emita) que lo comprueba. El E2E corta el WebSocket con `page.routeWebSocket`, ve aparecer el aviso y desaparecer al dejar pasar la conexión.

**3. Recategorizar desde Soporte.** En el *backend*, un `FilterSet` con el filtro nuevo y las categorías del hogar en su ficha:

```python
# backoffice/api/views.py
class MovimientoSoporteFilter(django_filters.FilterSet):
    sin_categoria = django_filters.BooleanFilter(field_name="categoria", lookup_expr="isnull")  # módulo 81

    class Meta:
        model = Movimiento
        fields = ["hogar", "revisado", "origen", "categoria"]

# MovimientoSoporteViewSet: filterset_class = MovimientoSoporteFilter
# HogarSoporteViewSet: retrieve exige además finanzas.view_categoria y hace prefetch_related("categorias")
```

```python
# backoffice/api/serializers.py
class CategoriaSoporteSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    padre = serializers.IntegerField(source="padre_id", allow_null=True)

class HogarDetalleSoporteSerializer(HogarSoporteSerializer):
    miembros = MiembroSoporteSerializer(source="membresias", many=True, read_only=True)
    categorias = CategoriaSoporteSerializer(many=True, read_only=True)  # para recategorizar desde la ficha
```

En la ficha (`features/soporte/pages/hogar-soporte/hogar-soporte.ts` y su `hogar-soporte.html`), `SoporteApi` gana `movimientos(params)` y `recategorizar(ids, categoria)`:

```html
  <h3 class="mt-6 font-medium">
    Movimientos sin categoría ({{ sinCategoria.data()?.count ?? '…' }})
  </h3>
  @if (sinCategoria.data()?.results?.length) {
    <div class="my-2 flex flex-wrap items-center gap-2">
      <select
        #selectorDestino
        class="rounded border px-2 py-1"
        aria-label="Categoría destino"
        [value]="destino() ?? ''"
        (change)="destino.set(+selectorDestino.value || null)"
      >
        <option value="">Elige categoría…</option>
        @for (c of h.categorias; track c.id) {
          <option [value]="c.id">{{ c.padre ? '· ' : '' }}{{ c.nombre }}</option>
        }
      </select>
      <button
        mat-flat-button
        [disabled]="!destino() || !seleccion().length || recategorizar.isPending()"
        (click)="recategorizar.mutate()"
      >
        Recategorizar ({{ seleccion().length }})
      </button>
    </div>
    <ul class="divide-y">
      @for (m of sinCategoria.data()!.results; track m.id) {
        <li class="flex items-center gap-3 py-1">
          <mat-checkbox
            [checked]="seleccion().includes(m.id)"
            (change)="alternar(m.id)"
            [aria-label]="'Seleccionar ' + m.concepto"
          />
          <span class="w-24 text-sm text-texto-suave">{{ m.fecha | date: 'shortDate' }}</span>
          <span class="min-w-0 flex-1 truncate">{{ m.concepto }}</span>
          <app-importe [valor]="m.importe" />
        </li>
      }
    </ul>
  } @else if (sinCategoria.isSuccess()) {
    <p class="text-sm text-texto-suave">Todos sus movimientos tienen categoría.</p>
  }
```

```typescript
  /** Módulo 81: los movimientos sin categoría de ESTE hogar (filtro sin_categoria del backoffice). */
  protected readonly sinCategoria = injectQuery(() => ({
    queryKey: ['soporte', 'hogar', this.hogarId(), 'sin-categoria'],
    queryFn: () =>
      lastValueFrom(
        this.api.movimientos({ hogar: this.hogarId(), sin_categoria: true, page_size: 100 }),
      ),
  }));

  protected readonly recategorizar = injectMutation(() => ({
    mutationFn: () => lastValueFrom(this.api.recategorizar(this.seleccion(), this.destino()!)),
    onSuccess: (r) => {
      this.avisos.exito(
        `${r.hechos} recategorizados${r.omitidos ? `, ${r.omitidos} omitidos` : ''}`,
      );
      this.seleccion.set([]);
      return this.queryClient.invalidateQueries({ queryKey: ['soporte', 'hogar', this.hogarId()] });
    },
  }));
```

La categoría de destino sale de **las del hogar** (las de la ficha), y el *endpoint* del módulo 79 vuelve a comprobar que los movimientos son de ese hogar y lo audita.

**4. Modo oscuro manual.**

```typescript
// core/tema/interfaces/tema.models.ts
/** El tema de la app: el del sistema, claro u oscuro. */
export type ModoTema = 'sistema' | 'claro' | 'oscuro';
```

```ts
// core/tema/tema.ts
import { DOCUMENT, effect, inject, Service, signal } from '@angular/core';

import { ModoTema } from './interfaces/tema.models';

const CLAVE = 'gastos.tema';
const ORDEN: ModoTema[] = ['sistema', 'claro', 'oscuro'];
const COLOR_SCHEME: Record<ModoTema, string> = { sistema: '', claro: 'light', oscuro: 'dark' };

function leer(): ModoTema {
  try {
    const v = localStorage.getItem(CLAVE) as ModoTema | null;
    return v && ORDEN.includes(v) ? v : 'sistema';
  } catch {
    return 'sistema';
  }
}

/**
 * Modo claro/oscuro manual (módulo 81). El tema de Material usa light-dark(): basta con fijar
 * `color-scheme` en <html>. "sistema" quita el estilo en línea y manda el `light dark` de styles.scss.
 */
@Service()
export class Tema {
  private readonly html = inject(DOCUMENT).documentElement;
  readonly modo = signal<ModoTema>(leer());

  constructor() {
    effect(() => {
      const modo = this.modo();
      this.html.style.colorScheme = COLOR_SCHEME[modo];
      try {
        if (modo === 'sistema') localStorage.removeItem(CLAVE);
        else localStorage.setItem(CLAVE, modo);
      } catch {
        /* sin almacenamiento: dura lo que la pestaña */
      }
    });
  }

  siguiente() {
    this.modo.update((m) => ORDEN[(ORDEN.indexOf(m) + 1) % ORDEN.length]);
  }
}
```

```typescript
// app.config.ts: aplicar el modo guardado antes de pintar, también en el login
    provideAppInitializer(() => void inject(Tema)),
```

```html
<!-- shell: un botón que rota sistema → claro → oscuro -->
<button mat-icon-button (click)="tema.siguiente()" [attr.aria-label]="'Tema: ' + nombresTema[tema.modo()] + '. Cambiar'">
  <mat-icon>{{ iconosTema[tema.modo()] }}</mat-icon>
</button>
```

No hace falta ninguna clase `.dark`. El *theme* de Material 3 genera sus colores con `light-dark()`, y basta con fijar `color-scheme` en `<html>`. "Del sistema" **quita** el *inline style* y vuelve el `color-scheme: light dark` de `styles.scss`. El E2E fuerza el sistema en claro (`emulateMedia`), elige oscuro, comprueba que el fondo **cambia de verdad**, recarga y sigue oscuro.

*Unit tests* (`core/ejercicios-81.spec.ts`):

```ts
// core/ejercicios-81.spec.ts
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { ArchivoCompartido } from './compartir/archivo-compartido';
import { Tema } from './tema/tema';
import { sinConexionDurante } from './tiempo-real/aviso-conexion/aviso-conexion';
import { EstadoConexion } from './tiempo-real/interfaces/tiempo-real.models';

describe('Ejercicio 2: aviso de conexión', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  function preparar() {
    const estado = signal<EstadoConexion>('conectado');
    const aviso = TestBed.runInInjectionContext(() => sinConexionDurante(estado, 10_000));
    const pasar = (ms: number) => {
      TestBed.tick(); // propaga el cambio de la señal al observable (toObservable usa un effect)
      vi.advanceTimersByTime(ms);
    };
    return { estado, aviso, pasar };
  }

  it('aparece a los 10 s sin conexión y se va al reconectar', () => {
    const { estado, aviso, pasar } = preparar();
    estado.set('desconectado');
    pasar(9_999);
    expect(aviso()).toBe(false);
    pasar(1);
    expect(aviso()).toBe(true);
    estado.set('conectado');
    pasar(0);
    expect(aviso()).toBe(false);
  });

  it('los reintentos (conectando ↔ desconectado) no reinician la cuenta', () => {
    const { estado, aviso, pasar } = preparar();
    for (const e of ['desconectado', 'conectando', 'desconectado', 'conectando'] as const) {
      estado.set(e);
      pasar(3_000);
    }
    expect(aviso()).toBe(true); // 12 s sin estar conectado, aunque nunca 10 s seguidos "desconectado"
  });

  it('un corte breve no avisa', () => {
    const { estado, aviso, pasar } = preparar();
    estado.set('desconectado');
    pasar(4_000);
    estado.set('conectado');
    pasar(20_000);
    expect(aviso()).toBe(false);
  });
});

describe('Ejercicio 4: tema manual', () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.style.colorScheme = '';
  });

  it('sistema → claro → oscuro → sistema, aplicado a <html> y recordado', () => {
    const tema = TestBed.inject(Tema);
    TestBed.tick();
    expect(tema.modo()).toBe('sistema');
    expect(document.documentElement.style.colorScheme).toBe('');
    tema.siguiente();
    TestBed.tick();
    expect(document.documentElement.style.colorScheme).toBe('light');
    tema.siguiente();
    TestBed.tick();
    expect(document.documentElement.style.colorScheme).toBe('dark');
    expect(localStorage.getItem('gastos.tema')).toBe('oscuro');
    tema.siguiente();
    TestBed.tick();
    expect(document.documentElement.style.colorScheme).toBe('');
    expect(localStorage.getItem('gastos.tema')).toBeNull();
  });

  it('arranca con lo guardado e ignora valores raros', () => {
    localStorage.setItem('gastos.tema', 'oscuro');
    expect(TestBed.inject(Tema).modo()).toBe('oscuro');
    TestBed.resetTestingModule();
    localStorage.setItem('gastos.tema', '<script>');
    expect(TestBed.inject(Tema).modo()).toBe('sistema');
  });
});

describe('Ejercicio 1: el archivo compartido se recoge una sola vez', () => {
  it('lo saca de la Cache Storage con su nombre y tipo, y la segunda vez ya no está', async () => {
    const guardado = new Map<string, Response>();
    const cache = {
      match: async (k: string) => guardado.get(k)?.clone(),
      delete: async (k: string) => guardado.delete(k),
    };
    vi.stubGlobal('caches', { open: async () => cache });
    guardado.set(
      '/compartido/ticket',
      // (texto, no Blob: en jsdom un Blob dentro de Response se convierte en "[object Blob]"; el servicio lee los
      // bytes con arrayBuffer(), así que el tamaño es el de verdad)
      new Response('%PDF-1.7', {
        headers: {
          'Content-Type': 'application/pdf',
          'X-Nombre': encodeURIComponent('factura ñ.pdf'),
        },
      }),
    );
    try {
      const servicio = TestBed.inject(ArchivoCompartido);
      const archivo = await servicio.recoger();
      expect([archivo?.name, archivo?.type, archivo?.size]).toEqual([
        'factura ñ.pdf',
        'application/pdf',
        8,
      ]);
      expect(await servicio.recoger()).toBeNull();
      expect(servicio.tomar()).toBe(archivo); // la pantalla de tickets lo toma…
      expect(servicio.tomar()).toBeNull(); // …una vez
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
```

Y E2E (`e2e/ejercicios-81.spec.ts`):

```ts
// e2e/ejercicios-81.spec.ts
import { expect, test } from '@playwright/test';

import { DEMO, entrar, SOPORTE } from './ayuda';

test.describe('Módulo 81: ejercicios', () => {
  test('aviso de conexión: a los 10 s sin WebSocket aparece, y se va al reconectar', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    let cortado = true;
    // el servidor "no responde": cada intento de WebSocket se cierra en cuanto se abre
    await page.routeWebSocket(/\/ws\//, (ws) => {
      if (cortado) ws.close({ code: 1011 });
      else ws.connectToServer();
    });
    await entrar(page);
    const aviso = page.getByRole('status').filter({ hasText: 'Sin conexión en tiempo real' });
    await expect(aviso).toBeHidden();
    await expect(aviso).toBeVisible({ timeout: 15_000 });
    cortado = false; // vuelve el servidor: el siguiente reintento (≤ 30 s) conecta
    await expect(aviso).toBeHidden({ timeout: 45_000 });
  });

  test('si el servidor cierra limpiamente (4000: cambiaron mis hogares) se reconecta con otro ticket', async ({
    page,
  }) => {
    let conexiones = 0;
    await page.routeWebSocket(/\/ws\//, (ws) => {
      conexiones++;
      ws.connectToServer();
      if (conexiones === 1) setTimeout(() => ws.close({ code: 4000, reason: 'grupos' }), 1_000);
    });
    const tickets: string[] = [];
    page.on('request', (r) => r.url().includes('/ws-ticket/') && tickets.push(r.url()));
    await entrar(page);
    await expect.poll(() => conexiones, { timeout: 10_000 }).toBe(2); // repeat(): 1 s después
    expect(tickets).toHaveLength(2); // cada conexión, su ticket de un solo uso
  });

  test('modo oscuro manual, recordado al recargar', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'light' });
    await entrar(page);
    const esquema = () =>
      page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
    const fondo = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const boton = page.getByRole('button', { name: /^Tema:/ });

    await expect(boton).toHaveAccessibleName('Tema: del sistema. Cambiar');
    const claro = await fondo();
    await boton.click(); // claro
    await boton.click(); // oscuro
    await expect(boton).toHaveAccessibleName('Tema: oscuro. Cambiar');
    await expect.poll(esquema).toBe('dark');
    expect(await fondo()).not.toBe(claro); // Material cambia de verdad (light-dark())

    await page.reload();
    await expect(page.getByRole('button', { name: /^Tema:/ })).toHaveAccessibleName(
      'Tema: oscuro. Cambiar',
    );
    await expect.poll(esquema).toBe('dark');
    await page.getByRole('button', { name: /^Tema:/ }).click(); // vuelta a "sistema"
    // el estilo lo pone un effect, después del clic: se espera a que se vea, no se lee al instante
    await expect(page.getByRole('button', { name: /^Tema:/ })).toHaveAccessibleName(
      'Tema: del sistema. Cambiar',
    );
    await expect.poll(esquema).toBe('light dark');
  });

  test('soporte recategoriza en bloque los movimientos sin categoría de un hogar', async ({
    page,
    request,
  }) => {
    // dos gastos sin categoría, creados por la usuaria demo por la API
    const { access } = await (await request.post('/api/v1/auth/login/', { data: DEMO })).json();
    const auth = { Authorization: `Bearer ${access}` };
    const cuentas = await (
      await request.get('/api/v1/hogares/1/cuentas/', { headers: auth })
    ).json();
    for (const concepto of ['Sin cat A', 'Sin cat B']) {
      const r = await request.post('/api/v1/hogares/1/movimientos/', {
        headers: auth,
        data: { fecha: '2026-10-02', importe: '-3.00', concepto, cuenta: cuentas[0].id },
      });
      expect(r.status()).toBe(201);
    }

    await entrar(page, SOPORTE);
    await page.goto('/soporte/hogares/1');
    await expect(page.getByRole('heading', { name: /Movimientos sin categoría/ })).toBeVisible();
    await page.getByRole('checkbox', { name: 'Seleccionar Sin cat A' }).check();
    await page.getByRole('checkbox', { name: 'Seleccionar Sin cat B' }).check();
    await page.getByRole('combobox', { name: 'Categoría destino' }).selectOption({ label: 'Ocio' });
    await page.getByRole('button', { name: 'Recategorizar (2)' }).click();
    await expect(page.getByText('2 recategorizados')).toBeVisible();
    await expect(page.getByRole('checkbox', { name: 'Seleccionar Sin cat A' })).toHaveCount(0);

    // y queda en la auditoría, a nombre del personal
    await page.goto('/soporte/auditoria');
    await expect(page.getByText(/Sin cat A/).first()).toBeVisible();
  });
});
```

Con el código del *commit* `81 ejercicios` (el 82 añade más):

```console
$ npx ng test --watch=false
Tests  50 passed (50)
$ npx playwright test
16 passed
```

</details>

## 🎤 Preguntas de entrevista

1. ¿Por qué el WebSocket envía "algo ha cambiado" en lugar de los datos? ¿Cómo encaja con TanStack Query?
2. ¿Qué diferencia hay entre `retry` y `repeat` en RxJS, y por qué necesitas los dos para un WebSocket?
3. ¿Qué gana `@defer (on viewport)` en un *dashboard*?
4. ¿Por qué no cachear las *responses* de la API en el *service worker* de esta app?
5. ¿Cómo descargarías un PDF protegido con JWT desde Angular?
