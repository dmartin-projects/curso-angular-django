import { Component, DestroyRef, inject, input, output } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { debounceTime, distinctUntilChanged, Subject } from 'rxjs';

import { RETARDO_BUSQUEDA_MS } from '../../../../shared/utils/flujos';
import { Categoria, ConsultaMovimientos } from '../../interfaces/movimientos.models';

/** Presentacional: recibe los filtros (de la URL) y emite los cambios. No sabe nada del router. */
@Component({
  selector: 'app-filtros-movimientos',
  imports: [
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    MatButtonToggleModule,
    MatChipsModule,
    MatIconModule,
  ],
  templateUrl: './filtros-movimientos.html',
})
export class FiltrosMovimientos {
  readonly valor = input.required<ConsultaMovimientos>();
  readonly categorias = input<Categoria[]>([]);
  readonly cambio = output<Partial<ConsultaMovimientos>>();

  /** Teclear no lanza una petición por letra: se espera a que el usuario pare 300 ms (RxJS, módulo 46). */
  protected readonly busqueda = new Subject<string>();

  constructor() {
    this.busqueda
      .pipe(
        debounceTime(RETARDO_BUSQUEDA_MS),
        distinctUntilChanged(),
        takeUntilDestroyed(inject(DestroyRef)),
      )
      .subscribe((q) => this.cambiar({ q: q || undefined }));
  }

  protected cambiar(cambio: Partial<ConsultaMovimientos>) {
    this.cambio.emit(cambio);
  }
}
