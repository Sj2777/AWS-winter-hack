import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { createMemoryRouter, RouterProvider } from 'react-router-dom';
import { beforeEach, describe, expect, it } from 'vitest';
import { ToastProvider } from '../components/ui/ToastProvider';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import { EventWorkspaceLayout } from '../pages/workspace/EventWorkspaceLayout';
import { PlanPage } from '../pages/workspace/PlanPage';

function renderPlanPage(eventId: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const router = createMemoryRouter(
    [
      {
        path: '/events/:id',
        element: <EventWorkspaceLayout />,
        children: [{ path: 'plan', element: <PlanPage /> }],
      },
    ],
    { initialEntries: [`/events/${eventId}/plan`] },
  );

  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('RF-10 organiser plan page (readiness, generate, move, resolve, publish)', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('disables Generate plan while collecting, generates when frozen, and displays cluster badges & buffer seats', async () => {
    const user = userEvent.setup();
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    state.settings.phase = 'collecting';
    (fullEv as { settings: unknown }).settings = { ...state.settings };
    const guests = Array.from(state.guests.values());
    const owner = guests[0]!;
    const second = guests[1]!;

    state.clusters.set('cl_plan_1', {
      id: 'cl_plan_1',
      name: 'Kapoor Family',
      ownerId: owner.id,
      needs: { wheelchair: false, elders: false, kids: false },
      closed: false,
      pinnedTableId: fullEv.tables[0]!.id,
      version: 1,
      createdAt: new Date().toISOString(),
    });
    owner.clusterId = 'cl_plan_1';
    second.clusterId = 'cl_plan_1';

    renderPlanPage(fullEv.id);

    const generateBtn = await screen.findByRole('button', { name: /generate plan/i });
    expect(generateBtn).toBeDisabled();

    // Freeze via PhaseControlPanel
    await user.click(screen.getByRole('button', { name: /^freeze$/i }));
    await user.click(await screen.findByRole('button', { name: /^confirm$/i }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /generate plan/i })).toBeEnabled();
    });

    await user.click(screen.getByRole('button', { name: /generate plan/i }));

    expect(await screen.findByRole('region', { name: /seating map/i })).toBeInTheDocument();
    expect(screen.getByText(/v1 ·/i)).toBeInTheDocument();
    expect(screen.getAllByText('Kapoor Family').length).toBeGreaterThan(0);
    expect(screen.getByText(/buffer seat\(s\)/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^publish$/i })).toBeInTheDocument();
  });

  it('moves a wheelchair guest with warning, re-solves with pins for late add, and publishes', async () => {
    const user = userEvent.setup();
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 1 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    state.settings.phase = 'frozen';
    (fullEv as { settings: unknown }).settings = { ...state.settings };

    const guests = Array.from(state.guests.values());
    const wheelchairGuest = guests[0]!;
    wheelchairGuest.wheelchair = true;

    const nonAccessibleTable = fullEv.tables.find((t) => !t.tags.includes('accessible'))!;
    expect(nonAccessibleTable).toBeDefined();
    nonAccessibleTable.seats = 40; // Ensure spare capacity for manual move test

    renderPlanPage(fullEv.id);

    const generateBtn = await screen.findByRole('button', { name: /generate plan/i });
    await user.click(generateBtn);

    const actionsSection = await screen.findByRole('region', {
      name: /plan adjustments and publishing/i,
    });

    // Move wheelchair guest to non-accessible table -> triggers warning
    await user.selectOptions(
      within(actionsSection).getByLabelText(/guest to move/i),
      wheelchairGuest.id,
    );
    await user.selectOptions(
      within(actionsSection).getByLabelText(/destination table/i),
      nonAccessibleTable.id,
    );
    await user.click(within(actionsSection).getByRole('button', { name: /move guest/i }));

    expect(
      await within(actionsSection).findByText(/move completed with warnings/i),
    ).toBeInTheDocument();
    expect(
      within(actionsSection).getByText(new RegExp(`${wheelchairGuest.name} needs wheelchair access`, 'i')),
    ).toBeInTheDocument();

    // Add a late guest directly in store and run Re-solve with pins
    const now = new Date().toISOString();
    state.guests.set('g_late_add', {
      id: 'g_late_add',
      name: 'Late Guest Zara',
      age: 34,
      source: 'csv',
      status: 'invited',
      familySide: 'bride',
      vipTier: 0,
      wheelchair: false,
      note: '',
      wantsToSitWith: [],
      phone: null,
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

    await user.click(within(actionsSection).getByRole('button', { name: /re-solve with pins/i }));

    await waitFor(() => {
      const mapSection = screen.getByRole('region', { name: /seating map/i });
      expect(within(mapSection).getByText(new RegExp(`${guests.length + 1} seated`))).toBeInTheDocument();
    });

    // Publish -> transitions to published & button changes to Republish
    await user.click(within(actionsSection).getByRole('button', { name: /^publish$/i }));
    await waitFor(() => {
      expect(
        within(actionsSection).getByRole('button', { name: /^republish$/i }),
      ).toBeInTheDocument();
    });
  });
});
