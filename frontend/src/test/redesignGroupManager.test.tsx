import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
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

describe('RF-3 seating group manager', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('creates a group, adds unclaimed vs claimed guests, cancels invite, toggles needs, and leaves', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const allGuests = Array.from(state.guests.values());
    const aarav = allGuests.find((g) => g.claimedAt)!;
    const otherClaimed = allGuests.find((g) => g.claimedAt && g.id !== aarav.id)!;
    const unclaimed = allGuests.find((g) => !g.claimedAt)!;

    renderLoggedInGuest(eventId, aarav.id);

    // Create group
    await user.type(await screen.findByLabelText(/group name/i), 'Sharma Squad');
    await user.click(screen.getByRole('button', { name: /create a group/i }));
    expect(await screen.findByText('Sharma Squad')).toBeInTheDocument();

    // Add unclaimed -> "Added <name>"
    await user.type(screen.getByLabelText(/add people to your group/i), unclaimed.name);
    await user.click(await screen.findByRole('button', { name: /^add$/i }));
    expect(await screen.findByRole('status')).toHaveTextContent(`Added ${unclaimed.name}`);

    // Add claimed -> "Invite sent to <name>" + Cancel invite
    await user.type(screen.getByLabelText(/add people to your group/i), otherClaimed.name);
    await user.click(await screen.findByRole('button', { name: /^invite$/i }));
    expect(await screen.findByRole('status')).toHaveTextContent(`Invite sent to ${otherClaimed.name}`);
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(await screen.findByRole('status')).toHaveTextContent(/cancelled invite/i);

    // Toggle elders need
    await user.click(screen.getByRole('button', { name: /elders/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /elders/i })).toHaveAttribute('aria-pressed', 'true');
    });

    // Close & reopen group (owner control)
    await user.click(screen.getByRole('button', { name: /close group/i }));
    expect(await screen.findByRole('status')).toHaveTextContent(/group closed/i);
    await user.click(screen.getByRole('button', { name: /reopen/i }));
    expect(await screen.findByRole('status')).toHaveTextContent(/group reopened/i);

    // Leave group
    await user.click(screen.getByRole('button', { name: /leave group/i }));
    expect(await screen.findByRole('button', { name: /create a group/i })).toBeInTheDocument();
  });

  it('shows member_of_other_cluster error and handles incoming invite accept with leave warning', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const allGuests = Array.from(state.guests.values());
    const aarav = allGuests[0]!;
    const rohan = allGuests[2]!;
    const nani = allGuests.find((g) => !g.claimedAt)!;

    // Put nani in rohan's cluster, and create a cluster for aarav + send incoming invite
    const rohanClusterId = 'c_rohan01';
    state.clusters.set(rohanClusterId, {
      id: rohanClusterId,
      name: "Rohan's Table",
      ownerId: rohan.id,
      needs: { wheelchair: false, elders: false, kids: false },
      closed: false,
      pinnedTableId: null,
      version: 1,
      createdAt: new Date().toISOString(),
    });
    rohan.clusterId = rohanClusterId;
    nani.clusterId = rohanClusterId;

    const aaravClusterId = 'c_aarav01';
    state.clusters.set(aaravClusterId, {
      id: aaravClusterId,
      name: "Aarav's Old Group",
      ownerId: aarav.id,
      needs: { wheelchair: false, elders: false, kids: false },
      closed: false,
      pinnedTableId: null,
      version: 1,
      createdAt: new Date().toISOString(),
    });
    aarav.clusterId = aaravClusterId;

    state.invites.set('i_in01', {
      id: 'i_in01',
      clusterId: rohanClusterId,
      clusterName: "Rohan's Table",
      inviterId: rohan.id,
      inviterName: rohan.name,
      inviteeId: aarav.id,
      inviteeName: aarav.name,
      status: 'pending',
      createdAt: new Date().toISOString(),
      respondedAt: null,
    });

    renderLoggedInGuest(eventId, aarav.id);

    // Incoming invite warns "You will leave Aarav's Old Group"
    expect(await screen.findByText(/you will leave aarav's old group/i)).toBeInTheDocument();

    // Try adding nani (already in Rohan's Table) -> member_of_other_cluster
    await user.type(screen.getByLabelText(/add people to your group/i), nani.name);
    await user.click(await screen.findByRole('button', { name: /^add$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/already added to another group/i);

    // Accept Rohan's invite -> switches to Rohan's Table and shows Leave button
    await user.click(screen.getByRole('button', { name: /^accept$/i }));
    expect(await screen.findByText("Rohan's Table")).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /leave group/i })).toBeInTheDocument();
  });
});
