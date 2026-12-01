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
