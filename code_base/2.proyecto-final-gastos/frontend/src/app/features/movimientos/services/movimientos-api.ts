import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { rutaRelativa } from '../../../core/api/url';
import { Movimiento, MovimientoNuevo, PaginaCursor } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';
import { ConsultaMovimientos } from '../interfaces/movimientos.models';

/** If-Match: la versión que se ha leído (la ETag es ese número entre comillas). Si ya no es la actual, 412. */
const siVersion = (version: number) => ({ 'If-Match': `"${version}"` });

@Service()
export class MovimientosApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  private base(hogarId: number) {
    return `${this.api}/hogares/${hogarId}`;
  }

  /** Primera página (con filtros) o la siguiente (la URL `next` ya lleva el cursor y los filtros). */
  pagina(hogarId: number, filtros: ConsultaMovimientos, siguiente: string | null) {
    if (siguiente) return this.http.get<PaginaCursor<Movimiento>>(rutaRelativa(siguiente));
    let params = new HttpParams();
    if (filtros.q) params = params.set('search', filtros.q);
    if (filtros.desde) params = params.set('fecha_after', filtros.desde);
    if (filtros.hasta) params = params.set('fecha_before', filtros.hasta);
    if (filtros.categoria) params = params.set('categoria', filtros.categoria);
    if (filtros.tipo) params = params.set('tipo', filtros.tipo);
    if (filtros.pendientes) params = params.set('revisado', false);
    return this.http.get<PaginaCursor<Movimiento>>(`${this.base(hogarId)}/movimientos/`, {
      params,
    });
  }

  /** Con Idempotency-Key: repetir el alta con la misma clave (un reintento tras un corte) no crea otro. */
  crear(hogarId: number, datos: MovimientoNuevo, clave: string = crypto.randomUUID()) {
    return this.http.post<Movimiento>(`${this.base(hogarId)}/movimientos/`, datos, {
      headers: { 'Idempotency-Key': clave },
    });
  }

  actualizar(hogarId: number, id: number, datos: MovimientoNuevo, version: number) {
    return this.http.put<Movimiento>(`${this.base(hogarId)}/movimientos/${id}/`, datos, {
      headers: siVersion(version),
    });
  }

  borrar(hogarId: number, id: number) {
    return this.http.delete<void>(`${this.base(hogarId)}/movimientos/${id}/`);
  }
}
