import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { AppAuthProvider } from '../auth/AuthProvider';
import { ToastProvider } from '../components/ui/ToastProvider';
import { appRoutes } from '../router';

export function renderApp(initialEntries: string[] = ['/events']) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
      mutations: {
        retry: false,
      },
    },
  });

  const router = createMemoryRouter(appRoutes, { initialEntries });

  const utils = render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AppAuthProvider>
          <RouterProvider router={router} />
        </AppAuthProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );

  return {
    ...utils,
    router,
    queryClient,
  };
}
