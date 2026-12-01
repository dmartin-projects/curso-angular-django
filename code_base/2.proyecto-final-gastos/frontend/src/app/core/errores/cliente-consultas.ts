import { ErrorHandler, inject, InjectionToken } from '@angular/core';
import { MutationCache, QueryClient } from '@tanstack/angular-query-experimental';

/**
 * El QueryClient de la app. TanStack Query captura los errores de las mutations (no llegan a ErrorHandler): una
 * mutation sin onError propio fallaría en silencio. Su MutationCache se los pasa a ErroresGlobales, que los trata
 * como cualquier error sin capturar (un ErrorApi que el interceptor no avisó, con su título).
 */
export const CLIENTE_CONSULTAS = new InjectionToken<QueryClient>('QueryClient', {
  factory: () => {
    const errores = inject(ErrorHandler);
    return new QueryClient({
      defaultOptions: {
        queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: true },
      },
      mutationCache: new MutationCache({
        onError: (error, _variables, _contexto, mutation) => {
          if (!mutation.options.onError) errores.handleError(error);
        },
      }),
    });
  },
});
