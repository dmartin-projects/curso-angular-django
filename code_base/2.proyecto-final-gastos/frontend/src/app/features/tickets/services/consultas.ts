export const clavesTickets = {
  lista: (hogarId: number, estado: string | undefined, pagina: number) =>
    ['hogar', hogarId, 'tickets', 'lista', estado ?? 'todos', pagina] as const,
  detalle: (hogarId: number, id: number) => ['hogar', hogarId, 'tickets', id] as const,
};
