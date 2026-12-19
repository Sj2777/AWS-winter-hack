import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { writeStoredGuestToken } from '../hooks/useGuestSession';
import { mockDb } from '../mocks/db';
import { encodeMockGuestToken, redesignMockDb } from '../mocks/redesignDb';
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

describe('RF-5 walk-in and plus-one flows', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('handles 409 name_on_list jump to claim and submits a new walk-in to pending state', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const unclaimed = Array.from(state.guests.values()).find((g) => !g.claimedAt)!;

    renderAttendeePage(eventId);
    await user.click(
      await screen.findByRole('button', { name: /request a walk-in seat/i }),
    );

    // 1. Existing listed name -> 409 name_on_list -> jump to claim
    await user.type(screen.getByLabelText(/full name/i), unclaimed.name);
    await user.type(screen.getByLabelText(/mobile number/i), '+919876500001');
    await user.click(screen.getByRole('button', { name: /submit walk-in request/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/already on the guest list/i);
    await user.click(screen.getByRole('button', { name: /claim this name instead/i }));
    expect(await screen.findByText(/confirm your details/i)).toBeInTheDocument();

    // 2. Back -> new walk-in -> PIN -> Waiting for the organiser
    await user.click(screen.getByRole('button', { name: /^back$/i }));
    await user.click(await screen.findByRole('button', { name: /request a walk-in seat/i }));

    await user.type(screen.getByLabelText(/full name/i), 'Priya Walkin');
    await user.type(screen.getByLabelText(/mobile number/i), '+919876500002');
    await user.click(screen.getByRole('button', { name: /submit walk-in request/i }));

    expect(await screen.findByLabelText(/your 4-digit pin/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /continue/i }));
    expect(await screen.findByText(/waiting for the organiser/i)).toBeInTheDocument();
  });

  it('nominates plus-ones up to sponsorLimit and shows pending status', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const claimed = Array.from(state.guests.values()).find((g) => g.claimedAt)!;
    writeStoredGuestToken(eventId, encodeMockGuestToken(eventId, claimed.id));

    renderAttendeePage(eventId);
    expect(await screen.findByText(/2 of 2 left/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/guest name/i), 'Plus One A');
    await user.click(screen.getByRole('button', { name: /nominate plus-one/i }));
    expect(await screen.findByText(/1 of 2 left/i)).toBeInTheDocument();
    expect(screen.getByText('Plus One A')).toBeInTheDocument();

    await user.type(screen.getByLabelText(/guest name/i), 'Plus One B');
    await user.click(screen.getByRole('button', { name: /nominate plus-one/i }));
    expect(await screen.findByText(/0 of 2 left/i)).toBeInTheDocument();
    expect(screen.getByText(/used your plus-one limit/i)).toBeInTheDocument();
  });
});
