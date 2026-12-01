import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';

import { Categoria, CategoriaNueva } from '../../../core/api/tipos';
import { APP_CONFIG } from '../../../core/config';

/** Crear y ordenar categorías. La lista (un catálogo que usan varias features) la da HogaresApi. */
@Service()
export class CategoriasApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  crear(hogarId: number, datos: CategoriaNueva) {
    return this.http.post<Categoria>(`${this.api}/hogares/${hogarId}/categorias/`, datos);
  }

  reordenar(hogarId: number, ids: number[]) {
    return this.http.post<void>(`${this.api}/hogares/${hogarId}/categorias/reordenar/`, { ids });
  }
}
