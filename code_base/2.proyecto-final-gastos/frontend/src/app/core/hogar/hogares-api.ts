import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { map } from 'rxjs';

import { Categoria, Cuenta, Hogar, HogarNuevo, Pagina } from '../api/tipos';
import { APP_CONFIG } from '../config';

/** Los hogares de la persona y los catálogos de cada uno (cuentas y categorías), que usan varias features. */
@Service()
export class HogaresApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(APP_CONFIG).apiUrl;

  listar() {
    return this.http
      .get<Pagina<Hogar>>(`${this.api}/hogares/`, { params: { page_size: 100 } })
      .pipe(map((p) => p.results));
  }

  crear(datos: HogarNuevo) {
    return this.http.post<Hogar>(`${this.api}/hogares/`, datos);
  }

  cuentas(hogarId: number) {
    return this.http.get<Cuenta[]>(`${this.api}/hogares/${hogarId}/cuentas/`);
  }

  categorias(hogarId: number) {
    return this.http.get<Categoria[]>(`${this.api}/hogares/${hogarId}/categorias/`);
  }
}
