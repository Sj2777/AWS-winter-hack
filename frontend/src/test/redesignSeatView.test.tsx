import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { writeStoredGuestToken } from '../hooks/useGuestSession';
import { mockDb } from '../mocks/db';
import { encodeMockGuestToken, redesignMockDb } from '../mocks/redesignDb';
import { AttendeeDashboardPage } from '../pages/AttendeeDashboardPage';

function renderLoggedInGuest(eventId: string, guestId: string) {
  writeStoredGuestToken(eventId, encodeMockGuestToken(eventId, guestId));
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

describe('RF-6 published seat view', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('shows not_published message before seating is published', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const claimed = Array.from(state.guests.values()).find((g) => g.claimedAt)!;
    state.settings.phase = 'frozen';

    renderLoggedInGuest(eventId, claimed.id);
    expect(await screen.findByText(/seating will be published soon/i)).toBeInTheDocument();
  });

  it('renders seated table, tablemates, and HallSeatNavigator when published', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const all = Array.from(state.guests.values());
    const claimed = all.find((g) => g.claimedAt)!;
    const mate = all.find((g) => g.id !== claimed.id)!;

    state.settings.phase = 'published';
    state.publishedPlan = {
      id: 'p_pub01',
      eventId,
      version: 1,
      basedOnRevision: 0,
      stale: false,
      assignments: [
        { memberId: claimed.id, tableId: 't_000001', tentative: false },
        { memberId: mate.id, tableId: 't_000001', tentative: false },
      ],
      unseated: [],
      stats: { status: 'optimal', objective: 0, solveMs: 10, notes: '' },
    };

    renderLoggedInGuest(eventId, claimed.id);
    expect(await screen.findByText(/your table/i)).toBeInTheDocument();
    expect(await screen.findByText(/hall map & seat navigation/i)).toBeInTheDocument();
    expect(screen.getAllByText(mate.name).length).toBeGreaterThan(0);
  });

  it('renders unseated and rejected states clearly', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const claimed = Array.from(state.guests.values()).find((g) => g.claimedAt)!;

    state.settings.phase = 'published';
    state.publishedPlan = {
      id: 'p_pub02',
      eventId,
      version: 1,
      basedOnRevision: 0,
      stale: false,
      assignments: [],
      unseated: [claimed.id],
      stats: { status: 'infeasible', objective: 1000, solveMs: 10, notes: '' },
    };

    const first = renderLoggedInGuest(eventId, claimed.id);
    expect(
      await screen.findByText(/no seat assigned yet, please contact the organiser/i),
    ).toBeInTheDocument();
    first.unmount();

    claimed.status = 'rejected';
    renderLoggedInGuest(eventId, claimed.id);
    expect(await screen.findByText(/your request was not approved/i)).toBeInTheDocument();
  });
});
