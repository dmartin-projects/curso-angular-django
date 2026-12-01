import { HttpClient, HttpContext } from '@angular/common/http';
import { computed, DestroyRef, inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { QueryClient } from '@tanstack/angular-query-experimental';
import {
  catchError,
  throwError,
  TimeoutError,
  finalize,
  firstValueFrom,
  map,
  Observable,
  of,
  shareReplay,
  switchMap,
  tap,
} from 'rxjs';

import { Usuario } from '../api/tipos';
import { APP_CONFIG, RUTA_LOGIN } from '../config';
import { SIN_AUTH, SIN_AVISO_ERROR } from '../http/contexto';
import { ErrorApi } from '../http/errores';
import { conCerrojo } from './cerrojo';
import { FinDeSesion } from './fin-de-sesion';

const SIN_TOKEN = () => new HttpContext().set(SIN_AUTH, true).set(SIN_AVISO_ERROR, true);

/**
 * El servidor ha rechazado el refresh (401/403): la sesión ha terminado. Cualquier otro fallo (sin
 * red, un 502/503 durante un deploy, un 429, un timeout) es transitorio: la cookie puede seguir
 * valiendo en el servidor, y no se echa a nadie.
 */
export const esSesionRechazada = (e: unknown) =>
  e instanceof ErrorApi && (e.status === 401 || e.status === 403);

/** El cerrojo corta a los 15 s con un TimeoutError de RxJS: para quien llamó, como no tener red. */
const sinRespuesta = (e: unknown) =>
  e instanceof TimeoutError
    ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
    : e;

interface MensajeSesion {
  tipo: 'sesion-cerrada';
}

/**
 * Sesión: el access token vive SOLO en memoria (una signal); el refresh, en una cookie HttpOnly
 * que el navegador envía sola a /api/v1/auth/ (módulos 35 y 51). Nada en localStorage.
 *
 * La cookie es UNA por navegador, compartida por todas las pestañas, y cada refresh la rota (y
 * pone la anterior en la lista negra). Por eso el refresh se serializa entre pestañas (cerrojo) y
 * el cierre de sesión se avisa a las demás (BroadcastChannel).
 */
@Service()
export class AuthStore {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;
  private readonly router = inject(Router);
  private readonly queryClient = inject(QueryClient);
  private readonly finDeSesion = inject(FinDeSesion);

  private readonly _access = signal<string | null>(null);
  readonly access = this._access.asReadonly();
  readonly usuario = signal<Usuario | null>(null);
  readonly autenticado = computed(() => this._access() !== null);

  private refrescoEnCurso: Observable<string> | null = null;

  /** El mismo canal en todas las pestañas del origen: "he cerrado sesión, cerradla vosotras". */
  private readonly canal =
    typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('auth');

  constructor() {
    if (!this.canal) return;
    this.canal.onmessage = (e: MessageEvent<MensajeSesion>) => {
      if (e.data?.tipo !== 'sesion-cerrada' || !this.autenticado()) return;
      this.limpiar(); // sin llamar al servidor: la otra pestaña ya lo hizo (o el servidor la rechazó)
      void this.router.navigateByUrl(RUTA_LOGIN);
    };
    inject(DestroyRef).onDestroy(() => this.canal?.close());
  }

  login(email: string, password: string) {
    return this.http
      .post<{ access: string }>(
        `${this.api}/auth/login/`,
        { email, password },
        { context: SIN_TOKEN() },
      )
      .pipe(
        tap((r) => this._access.set(r.access)),
        switchMap(() => this.cargarUsuario()),
      );
  }

  /**
   * Un solo refresh aunque lo pidan varias peticiones a la vez (shareReplay), y uno detrás de otro
   * entre pestañas (cerrojo): la segunda pestaña espera y refresca con la cookie que acaba de dejar
   * la primera, en vez de enviar la que el servidor ya ha puesto en la lista negra.
   */
  refrescar(): Observable<string> {
    this.refrescoEnCurso ??= conCerrojo(
      'auth-refresh',
      this.http.post<{ access: string }>(`${this.api}/auth/refresh/`, null, {
        context: SIN_TOKEN(),
      }),
    ).pipe(
      catchError((e: unknown) => throwError(() => sinRespuesta(e))),
      map((r) => r.access),
      tap({
        next: (a) => this._access.set(a),
        error: (e) => {
          if (esSesionRechazada(e)) this.limpiar();
        },
      }),
      finalize(() => (this.refrescoEnCurso = null)),
      shareReplay({ bufferSize: 1, refCount: false }),
    );
    return this.refrescoEnCurso;
  }

  /** Al arrancar: si la cookie de refresh sigue siendo válida, se recupera la sesión sin pedir contraseña. */
  restaurarSesion(): Promise<unknown> {
    return firstValueFrom(
      this.refrescar().pipe(
        switchMap(() => this.cargarUsuario()),
        catchError(() => of(null)),
      ),
    );
  }

  /** El botón "Salir": invalida el refresh en el servidor y cierra la sesión en todas las pestañas. */
  logout() {
    this.http
      .post(`${this.api}/auth/logout/`, null, { context: SIN_TOKEN() })
      .subscribe({ error: () => undefined }); // si falla (sin red), la sesión local se cierra igual
    this.limpiar();
    this.avisarOtrasPestanas();
    this.router.navigateByUrl(RUTA_LOGIN);
  }

  /**
   * El servidor ha rechazado el refresh (esSesionRechazada): la sesión ha terminado, aquí y en las
   * demás pestañas. SIN POST /auth/logout/: no queda nada que invalidar, y esa petición enviaría la
   * cookie actual, que puede ser la nueva que otra pestaña acaba de recibir (y la mataría).
   */
  sesionCaducada(): void {
    this.limpiar();
    this.avisarOtrasPestanas();
    void this.router.navigateByUrl(RUTA_LOGIN);
  }

  private cargarUsuario() {
    return this.http.get<Usuario>(`${this.api}/auth/me/`).pipe(tap((u) => this.usuario.set(u)));
  }

  private limpiar() {
    this._access.set(null);
    this.usuario.set(null);
    this.queryClient.clear(); // los datos cacheados eran de otro usuario
    this.finDeSesion.avisar(); // los stores de estado de cliente se vacían (FinDeSesion)
  }

  private avisarOtrasPestanas(): void {
    this.canal?.postMessage({ tipo: 'sesion-cerrada' } satisfies MensajeSesion);
  }
}
