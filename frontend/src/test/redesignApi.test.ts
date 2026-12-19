import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { redesignGuestApi } from '../api/attendeeApi';
import {
  getFriendlyErrorMessage,
  mapErrorCodeToMessage,
  parseRedesignErrorResponse,
  REDESIGN_ERROR_MESSAGES,
  RedesignApiError,
} from '../api/errorMapping';
import {
  clearStoredGuestToken,
  getGuestTokenStorageKey,
  readStoredGuestToken,
  useGuestSession,
  writeStoredGuestToken,
} from '../hooks/useGuestSession';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import type { RedesignErrorCode } from '../types/redesign';

describe('RF-1 error mapping', () => {
  it('maps every frozen Section 6 error code to a friendly message', () => {
    const codes: RedesignErrorCode[] = [
      'phase_closed',
      'phase_published',
      'already_claimed',
      'not_claimed',
      'invalid_pin',
      'pin_locked',
      'guest_token_required',
      'already_in_cluster',
      'member_of_other_cluster',
      'cluster_full',
      'cluster_closed',
      'not_cluster_owner',
      'not_cluster_member',
      'not_invitee',
      'name_on_list',
      'sponsor_limit_reached',
      'not_published',
    ];
    for (const code of codes) {
      expect(REDESIGN_ERROR_MESSAGES[code]).toBeTruthy();
      expect(mapErrorCodeToMessage(code)).toBe(REDESIGN_ERROR_MESSAGES[code]);
    }
  });

  it('parses API error envelopes and exposes userMessage', () => {
    const err = parseRedesignErrorResponse(409, {
      error: {
        code: 'name_on_list',
        message: 'Name already on list',
        details: { guestId: 'g_123456' },
      },
    });
    expect(err).toBeInstanceOf(RedesignApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe('name_on_list');
    expect(err.details.guestId).toBe('g_123456');
    expect(getFriendlyErrorMessage(err)).toBe(REDESIGN_ERROR_MESSAGES.name_on_list);
  });
});

describe('RF-1 guest token storage & useGuestSession', () => {
  beforeEach(() => {
    window.localStorage.clear();
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('stores and clears tokens under shaadi.guestToken.<eventId>', () => {
    expect(getGuestTokenStorageKey('e_abc')).toBe('shaadi.guestToken.e_abc');
    writeStoredGuestToken('e_abc', 'tok_123');
    expect(readStoredGuestToken('e_abc')).toBe('tok_123');
    clearStoredGuestToken('e_abc');
    expect(readStoredGuestToken('e_abc')).toBeNull();
  });

  it('handles localStorage exceptions without throwing', () => {
    const getSpy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    const setSpy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });

    expect(() => writeStoredGuestToken('e_abc', 'tok')).not.toThrow();
    expect(readStoredGuestToken('e_abc')).toBeNull();

    getSpy.mockRestore();
    setSpy.mockRestore();
  });

  it('clears token and triggers login redirect on 401 guest_token_required', async () => {
    const eventId = Array.from(mockDb.events.keys())[0]!;
    const ov = await redesignGuestApi.getOverview(eventId);
    const unclaimed = ov.directory.find((d) => !d.claimed)!;
    const claimed = await redesignGuestApi.claimGuest(eventId, unclaimed.guestId, {
      phone: '+919999911111',
    });

    const onRequireLogin = vi.fn();
    const { result } = renderHook(() => useGuestSession(eventId, onRequireLogin));

    await act(async () => {
      await result.current.login(unclaimed.guestId, claimed.pin);
    });
    expect(result.current.isAuthenticated).toBe(true);
    expect(readStoredGuestToken(eventId)).toBeTruthy();

    let caught: unknown;
    try {
      await redesignGuestApi.getMe(eventId, 'invalid_token');
    } catch (err) {
      caught = err;
    }
    expect(caught).toBeInstanceOf(RedesignApiError);

    act(() => {
      const handled = result.current.handleAuthError(caught);
      expect(handled).toBe(true);
    });

    expect(result.current.isAuthenticated).toBe(false);
    expect(readStoredGuestToken(eventId)).toBeNull();
    expect(onRequireLogin).toHaveBeenCalledTimes(1);
  });

  it('does not silently fall back on 404 when loading overview', async () => {
    await expect(redesignGuestApi.getOverview('e_missing_999')).rejects.toMatchObject({
      status: 404,
      code: 'not_found',
    });
  });
});
