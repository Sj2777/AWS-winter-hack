import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import { AttendeeDashboardPage } from '../pages/AttendeeDashboardPage';

function renderAttendeePage(eventId: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/attend/${eventId}`]}>
        <Routes>
          <Route path="/attend/:eventId" element={<AttendeeDashboardPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('RF-4 guest identity dispute screen', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('raises a dispute without revealing incumbent phone and shows pending confirmation', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const claimed = Array.from(state.guests.values()).find((g) => g.claimedAt)!;
    const incumbentPhone = claimed.phone!;

    renderAttendeePage(eventId);
    await user.click(await screen.findByRole('button', { name: new RegExp(claimed.name, 'i') }));
    await user.click(screen.getByRole('button', { name: /this is my name, report it/i }));

    // Incumbent phone must never appear on the dispute screen
    expect(screen.queryByText(incumbentPhone)).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/your mobile number/i), '+919988776655');
    await user.type(screen.getByLabelText(/note for the organiser/i), 'Real guest from Delhi');
    await user.click(screen.getByRole('button', { name: /submit dispute report/i }));

    expect(await screen.findByRole('status')).toHaveTextContent(
      /the organiser will contact you on this number/i,
    );
    expect(screen.getByText(/dispute pending review/i)).toBeInTheDocument();
    expect(state.disputes.size).toBe(1);
  });
});
