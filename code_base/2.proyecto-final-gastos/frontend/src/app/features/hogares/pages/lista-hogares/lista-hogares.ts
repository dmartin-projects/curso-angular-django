import { booleanAttribute, Component, inject, input, OnInit, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';

import { RUTA_HOGARES } from '../../../../core/config';
import { HogarStore } from '../../../../core/hogar/hogar-store';
import { erroresDelServidor } from '../../../../core/http/errores-formulario';

@Component({
  selector: 'app-lista-hogares',
  imports: [
    RouterLink,
    FormField,
    FormRoot,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  templateUrl: './lista-hogares.html',
})
export default class ListaHogares implements OnInit {
  protected readonly store = inject(HogarStore);
  private readonly router = inject(Router);
  protected readonly modelo = signal({ nombre: '' });

  protected readonly f = form(
    this.modelo,
    (r) => {
      required(r.nombre, { message: 'Ponle un nombre' });
      maxLength(r.nombre, 100);
    },
    {
      submission: {
        action: async (f) => {
          try {
            const hogar = await this.store.crear({ nombre: this.modelo().nombre });
            await this.router.navigate([RUTA_HOGARES, hogar.id]);
            return null;
          } catch (e) {
            return erroresDelServidor(e, f);
          }
        },
      },
    },
  );

  /** ?elegir=1 (enlace "Mis hogares" del menú): mostrar la lista, aunque solo haya un hogar. */
  readonly elegir = input(false, { transform: booleanAttribute });

  async ngOnInit() {
    await this.store.cargar();
    // atajo: con un solo hogar, directo a él… salvo que se haya pedido la lista (para crear otro)
    if (!this.elegir() && this.store.hogares().length === 1)
      this.router.navigate([RUTA_HOGARES, this.store.hogares()[0].id], { replaceUrl: true });
  }
}
