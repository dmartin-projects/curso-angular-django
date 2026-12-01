import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { proveedoresDeTest } from '../../testing/proveedores';
import { HogarStore } from '../hogar/hogar-store';
import { NotificacionRecibida } from '../notificaciones/interfaces/notificaciones.models';
import { NotificacionesStore } from '../notificaciones/notificaciones-store';
import { AuthStore } from './auth-store';

describe('Cerrar la sesión vacía el estado de cliente', () => {
  it('quien entra después en la misma pestaña no ve hogares ni notificaciones del anterior', async () => {
    TestBed.configureTestingModule({ providers: proveedoresDeTest() });
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const ctrl = TestBed.inject(HttpTestingController);
    const auth = TestBed.inject(AuthStore);
    const hogares = TestBed.inject(HogarStore);
    const notificaciones = TestBed.inject(NotificacionesStore);

    auth.login('ana@example.com', 'x').subscribe();
    ctrl.expectOne('/api/v1/auth/login/').flush({ access: 'a' });
    ctrl
      .expectOne('/api/v1/auth/me/')
      .flush({ id: 1, email: 'ana@example.com', es_personal: false });
    const cargando = hogares.cargar();
    ctrl
      .expectOne((r) => r.url === '/api/v1/hogares/')
      .flush({
        count: 1,
        next: null,
        previous: null,
        results: [{ id: 7, nombre: 'Casa de Ana', mi_rol: 'admin' }],
      });
    await cargando;
    hogares.seleccionar(7);
    notificaciones.recibir({
      id: 1,
      titulo: 'Presupuesto superado',
    } as unknown as NotificacionRecibida);
    expect(hogares.hogares()).toHaveLength(1);

    auth.logout();
    ctrl.expectOne('/api/v1/auth/logout/').flush(null);

    expect(hogares.hogares()).toEqual([]);
    expect(hogares.activoId()).toBeNull();
    expect(hogares.cargado()).toBe(false); // hogarGuard volverá a pedirlos para el siguiente
    expect(notificaciones.noLeidas()).toBe(0);
    expect(notificaciones.recientes()).toEqual([]);
    ctrl.verify();
  });
});
