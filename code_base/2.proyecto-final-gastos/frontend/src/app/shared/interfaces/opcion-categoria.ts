/** Lo que el selector necesita de cada categoría. La `Categoria` de la API lo cumple, y shared/ no depende de ella. */
export interface OpcionCategoria {
  id: number;
  nombre: string;
  color?: string;
  padre?: number | null;
}
