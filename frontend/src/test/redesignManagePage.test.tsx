import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { ToastProvider } from '../components/ui/ToastProvider';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import { EventWorkspaceLayout } from '../pages/workspace/EventWorkspaceLayout';
import { OrganiserManagePage } from '../pages/workspace/OrganiserManagePage';

function renderManagePage(eventId: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const router = createMemoryRouter(
    [
      {
        path: '/events/:id',
        element: <EventWorkspaceLayout />,
        children: [{ path: 'manage', element: <OrganiserManagePage /> }],
      },
    ],
    { initialEntries: [`/events/${eventId}/manage`] },
  );

  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('RF-9 organiser manage page (responses, queue, disputes, clusters)', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('shows responses counts and unclaimed guests list', async () => {
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    const guests = Array.from(state.guests.values());
    expect(guests.length).toBeGreaterThan(1);

    const first = guests[0]!;
    first.claimedAt = new Date().toISOString();
    first.phone = '+919876500001';

    renderManagePage(fullEv.id);

    expect(await screen.findByText('Responses overview')).toBeInTheDocument();
    expect(screen.getByText(new RegExp(`^1 / ${guests.length}`))).toBeInTheDocument();
    expect(
      screen.getByText(new RegExp(`Unclaimed guests \\(${guests.length - 1}\\)`, 'i')),
    ).toBeInTheDocument();

    const second = guests[1]!;
    expect(screen.getByText(second.name)).toBeInTheDocument();
    expect(
      screen.getAllByRole('button', { name: /copy whatsapp reminder/i }).length,
    ).toBeGreaterThan(0);
  });

  it('approves sponsor queue group into a cluster and rejects walk-in request', async () => {
    const user = userEvent.setup();
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    const sponsor = Array.from(state.guests.values())[0]!;
    sponsor.claimedAt = new Date().toISOString();
    sponsor.phone = '+919876500010';
    const now = new Date().toISOString();

    state.guests.set('g_plus1_a', {
      id: 'g_plus1_a',
      name: 'Plus One Alpha',
      age: 30,
      source: 'plusone',
      status: 'pending',
      familySide: sponsor.familySide,
      vipTier: 0,
      wheelchair: false,
      note: '',
      wantsToSitWith: [],
      phone: null,
      claimedAt: null,
      clusterId: null,
      clusterJoinedAt: null,
      sponsorId: sponsor.id,
      createdAt: now,
      updatedAt: now,
      pin: null,
      failedPinAttempts: 0,
      pinLockedUntil: null,
    });

    state.guests.set('g_walkin_b', {
      id: 'g_walkin_b',
      name: 'Walkin Beta',
      age: 28,
      source: 'walkin',
      status: 'pending',
      familySide: 'bride',
      vipTier: 0,
      wheelchair: false,
      note: '',
      wantsToSitWith: [],
      phone: '+919876500099',
      claimedAt: null,
      clusterId: null,
      clusterJoinedAt: null,
      sponsorId: null,
      createdAt: now,
      updatedAt: now,
      pin: null,
      failedPinAttempts: 0,
      pinLockedUntil: null,
    });

    renderManagePage(fullEv.id);

    expect(
      await screen.findByText(`${sponsor.name} is bringing 1 person`),
    ).toBeInTheDocument();
    expect(screen.getByText('Walk-in requests (1)')).toBeInTheDocument();

    const queueSection = screen.getByRole('region', {
      name: /walk-ins & plus-one queue/i,
    });
    const approveBtn = within(queueSection).getByRole('button', {
      name: /approve plus one alpha/i,
    });
    await user.click(approveBtn);

    await waitFor(() => {
      expect(
        screen.queryByText(`${sponsor.name} is bringing 1 person`),
      ).not.toBeInTheDocument();
    });

    const clustersSection = screen.getByRole('region', { name: /seating groups/i });
    expect(within(clustersSection).getByText(/Plus One Alpha/)).toBeInTheDocument();
    expect(
      within(clustersSection).getByText(new RegExp(sponsor.name)),
    ).toBeInTheDocument();

    await user.click(
      within(queueSection).getByRole('button', { name: /reject walkin beta/i }),
    );
    await waitFor(() => {
      expect(screen.getByText(/no pending walk-ins or plus-ones/i)).toBeInTheDocument();
    });
    expect(state.guests.get('g_walkin_b')?.status).toBe('rejected');
  });

  it('resolves dispute with Give to claimant and resets guest claim', async () => {
    const user = userEvent.setup();
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    const guest = Array.from(state.guests.values())[0]!;
    guest.claimedAt = new Date().toISOString();
    guest.phone = '+919800000001';
    guest.pin = '4321';

    state.disputes.set('dsp_test_1', {
      id: 'dsp_test_1',
      guestId: guest.id,
      guestName: guest.name,
      incumbentPhone: '+91••••••0001',
      claimantPhone: '+91••••••0002',
      note: 'This is my family name',
      status: 'open',
      resolution: null,
      createdAt: new Date().toISOString(),
      resolvedAt: null,
    });

    renderManagePage(fullEv.id);

    expect(await screen.findByText(/identity disputes \(1 open\)/i)).toBeInTheDocument();
    expect(screen.getByText('+91••••••0001')).toBeInTheDocument();
    expect(screen.getByText('+91••••••0002')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /give to claimant/i }));
    expect(
      await screen.findByRole('heading', { name: /reset guest claim for claimant/i }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /confirm reset/i }));

    await waitFor(() => {
      expect(screen.getByText(/identity disputes \(0 open\)/i)).toBeInTheDocument();
    });
    expect(state.guests.get(guest.id)?.claimedAt).toBeNull();
    expect(state.guests.get(guest.id)?.phone).toBeNull();
  });

  it('closes, reopens, and pins a cluster to a table', async () => {
    const user = userEvent.setup();
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    const guest = Array.from(state.guests.values())[0]!;
    const table = fullEv.tables[0]!;

    state.clusters.set('cl_manage_1', {
      id: 'cl_manage_1',
      name: 'Mehta Cousins',
      ownerId: guest.id,
      needs: { wheelchair: false, elders: false, kids: false },
      closed: false,
      pinnedTableId: null,
      version: 1,
      createdAt: new Date().toISOString(),
    });
    guest.clusterId = 'cl_manage_1';

    renderManagePage(fullEv.id);

    expect(await screen.findByText('Mehta Cousins')).toBeInTheDocument();
    const clustersSection = screen.getByRole('region', { name: /seating groups/i });

    await user.click(within(clustersSection).getByRole('button', { name: /^close$/i }));
    await waitFor(() => {
      expect(within(clustersSection).getByText('Closed')).toBeInTheDocument();
    });

    await user.click(within(clustersSection).getByRole('button', { name: /^reopen$/i }));
    await waitFor(() => {
      expect(within(clustersSection).queryByText('Closed')).not.toBeInTheDocument();
    });

    const select = screen.getByLabelText(/pin table for mehta cousins/i);
    await user.selectOptions(select, table.id);

    await waitFor(() => {
      expect(screen.getByText('Pinned')).toBeInTheDocument();
    });
  });
});
