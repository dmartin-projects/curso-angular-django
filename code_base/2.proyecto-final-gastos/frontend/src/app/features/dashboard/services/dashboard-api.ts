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
