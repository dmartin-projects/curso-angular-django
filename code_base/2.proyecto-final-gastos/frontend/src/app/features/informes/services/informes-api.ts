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
