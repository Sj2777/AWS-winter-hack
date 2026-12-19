import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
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

describe('RF-2 guest entry, claim, PIN, and login', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('shows "This event is not open yet." when phase is draft', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    state.settings.phase = 'draft';

    renderAttendeePage(eventId);
    expect(await screen.findByText(/this event is not open yet/i)).toBeInTheDocument();
  });

  it('claims an unclaimed guest, shows PIN once, persists session on reload, and supports PIN login', async () => {
    const user = userEvent.setup();
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    const unclaimed = Array.from(state.guests.values()).find((g) => !g.claimedAt)!;

    const firstRender = renderAttendeePage(eventId);
    await screen.findByLabelText(/search your name/i);

    await user.type(screen.getByLabelText(/search your name/i), unclaimed.name);
    await user.click(await screen.findByRole('button', { name: new RegExp(unclaimed.name, 'i') }));

    // Phone validation
    await user.type(screen.getByLabelText(/your mobile number/i), '123');
    await user.click(screen.getByRole('button', { name: /save & lock my name/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/valid 10-digit/i);

    // Valid claim
    await user.clear(screen.getByLabelText(/your mobile number/i));
    await user.type(screen.getByLabelText(/your mobile number/i), '+919876543210');
    await user.click(screen.getByLabelText(/i need wheelchair access/i));
    await user.click(screen.getByRole('button', { name: /save & lock my name/i }));

    // PIN screen shown once
    const pinRegion = await screen.findByLabelText(/your 4-digit pin/i);
    const pinMatch = pinRegion.textContent?.match(/\d{4}/);
    expect(pinMatch).toBeTruthy();
    const issuedPin = pinMatch![0];

    await user.click(screen.getByRole('button', { name: /continue/i }));
    expect(await screen.findByText(unclaimed.name)).toBeInTheDocument();

    // Simulate reload -> remains logged in
    firstRender.unmount();
    renderAttendeePage(eventId);
    expect(await screen.findByText(unclaimed.name)).toBeInTheDocument();

    // Log out -> tap claimed guest -> wrong PIN -> right PIN
    await user.click(screen.getByRole('button', { name: /switch guest/i }));
    await user.click(await screen.findByRole('button', { name: new RegExp(unclaimed.name, 'i') }));
    expect(await screen.findByText(/this name is already filled\. is it yours\?/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /log in with my pin/i }));
    const wrongPin = issuedPin === '0000' ? '1111' : '0000';
    await user.type(screen.getByLabelText(/enter your 4-digit pin/i), wrongPin);
    await user.click(screen.getByRole('button', { name: /unlock my seating pass/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/incorrect 4-digit pin/i);

    await user.clear(screen.getByLabelText(/enter your 4-digit pin/i));
    await user.type(screen.getByLabelText(/enter your 4-digit pin/i), issuedPin);
    await user.click(screen.getByRole('button', { name: /unlock my seating pass/i }));

    await waitFor(() => {
      expect(screen.getByText(unclaimed.name)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /switch guest/i })).toBeInTheDocument();
    });
  });

  it('shows "Choices are locked" in frozen phase while still allowing PIN login', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const state = redesignMockDb.getOrCreate(eventId)!;
    state.settings.phase = 'frozen';

    renderAttendeePage(eventId);
    expect(await screen.findByText(/choices are locked/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/search your name/i)).toBeInTheDocument();
  });
});
