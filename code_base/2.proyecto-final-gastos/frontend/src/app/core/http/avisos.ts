import { inject, Service } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';

/** Cuánto se ve un aviso: uno que confirma algo, y uno que hay que leer (un error, una notificación). */
const DURACION_CORTA_MS = 3000;
const DURACION_LARGA_MS = 6000;

@Service()
export class Avisos {
  private readonly snack = inject(MatSnackBar);

  exito(mensaje: string) {
    this.snack.open(mensaje, 'Cerrar', { duration: DURACION_CORTA_MS });
  }

  error(mensaje: string) {
    this.snack.open(mensaje, 'Cerrar', { duration: DURACION_LARGA_MS, politeness: 'assertive' });
  }

  /** Un aviso con un botón ("Ver"); sin `accion`, solo el texto. Emite si se pulsa el botón. */
  conAccion(mensaje: string, accion?: string) {
    return this.snack.open(mensaje, accion, { duration: DURACION_LARGA_MS }).onAction();
  }
}
