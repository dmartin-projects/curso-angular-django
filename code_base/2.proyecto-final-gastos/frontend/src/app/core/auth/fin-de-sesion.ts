import { Service } from '@angular/core';
import { Subject } from 'rxjs';

/**
 * Avisa de que la sesión ha terminado (Salir, refresh rechazado u otra pestaña). AuthStore lo
 * emite; los stores de estado de cliente (hogares, notificaciones) lo escuchan y se vacían, para
 * que quien entre después en esta pestaña no vea nada del usuario anterior.
 *
 * En su propio service, sin dependencias: AuthStore no tiene que conocer esos stores, y ellos
 * no arrastran todo lo que necesita AuthStore (HttpClient, Router, QueryClient…).
 */
@Service()
export class FinDeSesion {
  private readonly aviso = new Subject<void>();
  readonly cerrada$ = this.aviso.asObservable();

  avisar(): void {
    this.aviso.next();
  }
}
