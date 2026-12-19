import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { ToastProvider } from '../components/ui/ToastProvider';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import { EventWorkspaceLayout } from '../pages/workspace/EventWorkspaceLayout';
import { SetupPage } from '../pages/workspace/SetupPage';

function renderWorkspaceSetup(eventId: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const router = createMemoryRouter(
    [
      {
        path: '/events/:id',
        element: <EventWorkspaceLayout />,
        children: [{ path: 'setup', element: <SetupPage /> }],
      },
    ],
    { initialEntries: [`/events/${eventId}/setup`] },
  );

  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('RF-7 organiser setup and phase controls', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('shows extended setup fields and hides QR button until collecting, supporting Open -> Freeze -> Reopen', async () => {
    const user = userEvent.setup();
    const events = Array.from(mockDb.events.values());
    const fullEv = events.find((e) => e.tables.length > 0 && e.families.length > 0)!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    state.settings.phase = 'draft';
    (fullEv as { settings: unknown }).settings = { ...state.settings };

    renderWorkspaceSetup(fullEv.id);

    // Extended setup inputs present
    expect(await screen.findByLabelText(/buffer seats/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/plus-one limit/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/max group size/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/response deadline/i)).toBeInTheDocument();
    expect(screen.getByText(/timezone:/i)).toBeInTheDocument();

    // In draft: QR button is hidden, Open enabled, Freeze & Reopen disabled
    expect(screen.queryByRole('button', { name: /guest qr & live view/i })).not.toBeInTheDocument();
    const openBtn = screen.getByRole('button', { name: /^open$/i });
    const freezeBtn = screen.getByRole('button', { name: /^freeze$/i });
    const reopenBtn = screen.getByRole('button', { name: /^reopen$/i });
    expect(openBtn).toBeEnabled();
    expect(freezeBtn).toBeDisabled();
    expect(reopenBtn).toBeDisabled();

    // Open -> collecting -> QR button appears
    await user.click(openBtn);
    await user.click(await screen.findByRole('button', { name: /^confirm$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /guest qr & live view/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /^freeze$/i })).toBeEnabled();
    expect(screen.getByRole('button', { name: /^open$/i })).toBeDisabled();

    // Freeze -> frozen
    await user.click(screen.getByRole('button', { name: /^freeze$/i }));
    await user.click(await screen.findByRole('button', { name: /^confirm$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^reopen$/i })).toBeEnabled();
    });

    // Reopen -> collecting
    await user.click(screen.getByRole('button', { name: /^reopen$/i }));
    await user.click(await screen.findByRole('button', { name: /^confirm$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /^freeze$/i })).toBeEnabled();
    });
  });
});
