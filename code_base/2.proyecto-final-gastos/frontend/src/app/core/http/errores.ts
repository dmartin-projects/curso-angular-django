import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, from, map, Observable, of, switchMap, throwError } from 'rxjs';

import { Problema } from '../api/tipos';
import { Avisos } from './avisos';
import { SIN_AVISO_ERROR } from './contexto';

export class ErrorApi extends Error {
  constructor(
    readonly status: number,
    readonly tipo: string, // "validacion", "sin_permiso", "ticket_estado_no_permitido"…
    readonly titulo: string,
    readonly errores: Record<string, string[]> = {},
    readonly requestId?: string,
  ) {
    super(titulo);
  }

  /** El interceptor ya lo enseñó (0, 403, 429, 5xx). Si no, y nadie lo captura, lo enseña ErroresGlobales. */
  avisado = false;
}

/**
 * El cuerpo del error: un objeto, o en una descarga (`responseType: 'blob'`) un Blob que hay que leer. Un Blob tiene
 * `type` (su MIME): tomado tal cual, `tipo` sería "application/problem+json" y el mensaje de la API se perdería.
 */
function cuerpo(error: unknown): Observable<Partial<Problema> | null> {
  if (!(error instanceof Blob)) return of(error as Partial<Problema> | null);
  return from(error.text()).pipe(
    map((texto) => {
      try {
        return JSON.parse(texto) as Partial<Problema>;
      } catch {
        return null;
      }
    }),
  );
}

export const erroresInterceptor: HttpInterceptorFn = (req, next) => {
  const avisos = inject(Avisos);
  return next(req).pipe(
    catchError((e: unknown) => {
      if (!(e instanceof HttpErrorResponse)) return throwError(() => e);
      return cuerpo(e.error).pipe(
        switchMap((p) => {
          const error =
            e.status === 0
              ? new ErrorApi(0, 'sin_conexion', 'No se puede conectar con el servidor.')
              : new ErrorApi(
                  e.status,
                  p?.type ?? 'error',
                  p?.title ?? 'Error inesperado.',
                  p?.errors ?? {},
                  p?.request_id ?? undefined,
                );
          if (
            !req.context.get(SIN_AVISO_ERROR) &&
            [0, 403, 429, 500, 502, 503].includes(e.status)
          ) {
            avisos.error(error.titulo);
            error.avisado = true;
          }
          return throwError(() => error);
        }),
      );
    }),
  );
};
