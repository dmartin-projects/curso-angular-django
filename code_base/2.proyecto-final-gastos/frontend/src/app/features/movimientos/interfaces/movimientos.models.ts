import { Signal } from '@angular/core';
import { FieldTree, ValidationError } from '@angular/forms/signals';

import { Categoria, Cuenta, Movimiento, MovimientoNuevo } from '../../../core/api/tipos';

/** Los tipos de la API que usan los components de movimientos (que no ven core/: los reciben de aquí). */
export type { Categoria, Cuenta, Movimiento, MovimientoNuevo } from '../../../core/api/tipos';

/** Los filtros de la lista: viven en la URL (?q=…&categoria=…) y se traducen a parámetros de la API. */
export interface ConsultaMovimientos {
  q?: string;
  desde?: string; // AAAA-MM-DD
  hasta?: string;
  categoria?: number;
  tipo?: 'gasto' | 'ingreso';
  pendientes?: boolean;
}

/**
 * Lo que el diálogo recibe de su page (MAT_DIALOG_DATA hace de input()): el movimiento a editar, los catálogos y
 * CÓMO guardar. El diálogo es presentacional: valida y arma el cuerpo; guardar en la API es cosa de la page.
 */
export interface DatosFormularioMovimiento {
  movimiento?: Movimiento; // editar; sin él, crear
  cuentas: Signal<Cuenta[]>;
  categorias: Signal<Categoria[]>;
  /** null si se ha guardado; si no, los errores del servidor, cada uno en su campo (o en el formulario). */
  guardar: (
    cuerpo: MovimientoNuevo,
    formulario: FieldTree<unknown>,
  ) => Promise<ValidationError.WithOptionalFieldTree[] | null>;
}

/** El modelo del formulario de un movimiento (Signal Forms). */
export interface ModeloFormularioMovimiento {
  tipo: 'gasto' | 'ingreso';
  importe: number | null; // siempre positivo en el formulario; el signo lo pone `tipo`
  fecha: string;
  concepto: string;
  cuenta: number | null;
  categoria: number | null;
  notas: string;
}
