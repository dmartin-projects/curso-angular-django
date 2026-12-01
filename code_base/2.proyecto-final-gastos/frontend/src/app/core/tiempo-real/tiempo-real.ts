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
