import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { ToastProvider } from '../components/ui/ToastProvider';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import { EventWorkspaceLayout } from '../pages/workspace/EventWorkspaceLayout';
import { GuestsPage } from '../pages/workspace/GuestsPage';

function renderWorkspaceGuests(eventId: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const router = createMemoryRouter(
    [
      {
        path: '/events/:id',
        element: <EventWorkspaceLayout />,
        children: [{ path: 'guests', element: <GuestsPage /> }],
      },
    ],
    { initialEntries: [`/events/${eventId}/guests`] },
  );

  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('RF-8 organiser guests page', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('imports Name+Age CSV with preview warnings, adds/edits/deletes guests, and manages constraints', async () => {
    const user = userEvent.setup();
    const events = Array.from(mockDb.events.values());
    const ev = events.find((e) => e.families.length === 0) ?? events[0]!;
    redesignMockDb.getOrCreate(ev.id);

    renderWorkspaceGuests(ev.id);
    expect(await screen.findByText(/guest list/i)).toBeInTheDocument();

    // 1. Upload Name+Age CSV with one missing age warning
    const csvFile = new File(['Full Name,Age\nAnanya Roy,29\nVikram Sen,\n'], 'guests.csv', {
      type: 'text/csv',
    });
    const fileInput = screen.getByLabelText(/upload csv or excel guest file/i);
    fireEvent.change(fileInput, { target: { files: [csvFile] } });

    expect(await screen.findByText(/2 guest\(s\) ready/i)).toBeInTheDocument();
    expect(screen.getByText(/age missing, defaulted to 35/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /confirm import \(2\)/i }));
    expect(await screen.findByRole('cell', { name: 'Ananya Roy' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Vikram Sen' })).toBeInTheDocument();

    // 2. Add guest manually & edit tags
    await user.type(screen.getByLabelText(/new guest name/i), 'Kavita Rao');
    await user.click(screen.getByRole('button', { name: /^add$/i }));
    expect(await screen.findByRole('cell', { name: 'Kavita Rao' })).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/family side for kavita rao/i), 'bride');
    await user.selectOptions(screen.getByLabelText(/vip tier for kavita rao/i), '3');
    await user.click(screen.getByLabelText(/toggle wheelchair for kavita rao/i));

    // 3. Add feud constraint
    await user.selectOptions(screen.getByLabelText(/constraint type/i), 'feud');
    const guestAOptions = screen.getByLabelText(/first guest/i).querySelectorAll('option');
    const guestBOptions = screen.getByLabelText(/second guest/i).querySelectorAll('option');
    await user.selectOptions(screen.getByLabelText(/first guest/i), guestAOptions[1]!.value);
    await user.selectOptions(screen.getByLabelText(/second guest/i), guestBOptions[2]!.value);
    await user.click(screen.getByRole('button', { name: /add pair/i }));
    expect(await screen.findByRole('button', { name: /remove constraint/i })).toBeInTheDocument();

    // 4. Delete guest
    await user.click(screen.getByRole('button', { name: /delete kavita rao/i }));
    await waitFor(() => {
      expect(screen.queryByRole('cell', { name: 'Kavita Rao' })).not.toBeInTheDocument();
    });
  });
});
