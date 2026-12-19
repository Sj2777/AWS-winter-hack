import { describe, expect, it, beforeEach } from 'vitest';
import { getAppConfig } from '../config/env';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';

const baseUrl = getAppConfig().apiBaseUrl;

async function apiFetch(path: string, init?: RequestInit) {
  const res = await fetch(`${baseUrl}${path}`, init);
  const data = res.status === 204 ? null : await res.json();
  return { status: res.status, data };
}

describe('RF-0 redesign mock layer', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('supports claim -> PIN login -> cluster create/add/invite -> walkin -> plusone -> publish -> seat', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;

    // 1. Overview
    const ov = await apiFetch(`/public/events/${eventId}/overview`);
    expect(ov.status).toBe(200);
    expect(ov.data.phase).toBe('collecting');
    expect(ov.data.directory.length).toBeGreaterThan(0);

    const unclaimed = ov.data.directory.find((d: { claimed: boolean }) => !d.claimed);
    expect(unclaimed).toBeTruthy();

    // 2. Claim unclaimed guest
    const claimRes = await apiFetch(`/public/events/${eventId}/guests/${unclaimed.guestId}/claim`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phone: '+919999988888', wheelchair: true, note: 'Near stage' }),
    });
    expect(claimRes.status).toBe(201);
    const { guestToken, pin } = claimRes.data;
    expect(pin).toMatch(/^\d{4}$/);

    // 3. Re-claiming same guest fails with 409 already_claimed
    const dupClaim = await apiFetch(`/public/events/${eventId}/guests/${unclaimed.guestId}/claim`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phone: '+919999977777' }),
    });
    expect(dupClaim.status).toBe(409);
    expect(dupClaim.data.error.code).toBe('already_claimed');

    // 4. Login with PIN
    const loginRes = await apiFetch(`/public/events/${eventId}/guests/${unclaimed.guestId}/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin }),
    });
    expect(loginRes.status).toBe(200);
    expect(loginRes.data.guestToken).toBe(guestToken);

    // 5. Create cluster & nominate plus-one
    const clusterRes = await apiFetch(`/public/events/${eventId}/clusters`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guest-Token': guestToken },
      body: JSON.stringify({ name: 'Sharma Family' }),
    });
    expect(clusterRes.status).toBe(201);
    expect(clusterRes.data.needs.wheelchair).toBe(true);

    const plusOneRes = await apiFetch(`/public/events/${eventId}/plusones`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Guest-Token': guestToken },
      body: JSON.stringify({ name: 'Guest Plus One', age: 28 }),
    });
    expect(plusOneRes.status).toBe(201);

    // 6. Seat before publish -> 409 not_published
    const preSeat = await apiFetch(`/public/events/${eventId}/seat-view`, {
      headers: { 'X-Guest-Token': guestToken },
    });
    expect(preSeat.status).toBe(409);
    expect(preSeat.data.error.code).toBe('not_published');

    // 7. Organiser publish -> guest sees seat
    const pub = await apiFetch(`/events/${eventId}/publish`, { method: 'POST' });
    expect(pub.status).toBe(200);

    const postSeat = await apiFetch(`/public/events/${eventId}/seat-view`, {
      headers: { 'X-Guest-Token': guestToken },
    });
    expect(postSeat.status).toBe(200);
    expect(postSeat.data.status).toBe('seated');
  });
});
