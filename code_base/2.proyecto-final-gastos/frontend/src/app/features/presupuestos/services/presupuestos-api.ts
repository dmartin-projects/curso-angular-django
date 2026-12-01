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
