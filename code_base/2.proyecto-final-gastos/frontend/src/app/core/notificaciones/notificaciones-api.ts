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
