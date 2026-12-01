import { Component } from '@angular/core';
import { TamanoArchivoPipe, Tarjeta } from '@gastos/ui';

@Component({
  selector: 'app-root',
  imports: [Tarjeta, TamanoArchivoPipe],
  template: `<gui-tarjeta><h1 tarjeta-titulo>Otro repositorio</h1>{{ 3145728 | tamanoArchivo }}</gui-tarjeta>`,
})
export class App {}
