import { beforeEach, describe, expect, it } from 'vitest';
import { redesignGuestApi } from '../api/attendeeApi';
import {
  getFriendlyErrorMessage,
  mapErrorCodeToMessage,
  parseRedesignErrorResponse,
  REDESIGN_ERROR_MESSAGES,
  RedesignApiError,
} from '../api/errorMapping';
import { mockDb } from '../mocks/db';
import { redesignMockDb } from '../mocks/redesignDb';
import type { RedesignErrorCode } from '../types/redesign';
import { computeEffectivePhase, getExtendedSettings } from '../utils/eventSettings';

describe('RF-11 error mapping, phase logic, and cluster add-member outcomes', () => {
  beforeEach(() => {
    mockDb.reset();
    redesignMockDb.reset();
  });

  it('maps every redesign error code to a friendly message and parses API envelopes', () => {
    const codes = Object.keys(REDESIGN_ERROR_MESSAGES) as RedesignErrorCode[];
    expect(codes.length).toBeGreaterThanOrEqual(20);
    for (const code of codes) {
      const msg = mapErrorCodeToMessage(code);
      expect(msg.length).toBeGreaterThan(5);
      // Guest-facing copy should not expose raw "cluster" jargon
      if (code !== 'already_in_cluster' && code !== 'member_of_other_cluster') {
        expect(msg.toLowerCase()).not.toContain('cluster');
      }
    }

    const parsed = parseRedesignErrorResponse(409, {
      error: {
        code: 'member_of_other_cluster',
        message: 'Raw server message',
        details: { guestId: 'g_1' },
      },
    });
    expect(parsed).toBeInstanceOf(RedesignApiError);
    expect(parsed.status).toBe(409);
    expect(parsed.code).toBe('member_of_other_cluster');
    expect(getFriendlyErrorMessage(parsed)).toBe(
      REDESIGN_ERROR_MESSAGES.member_of_other_cluster,
    );

    const unknown = parseRedesignErrorResponse(500, { unexpected: true });
    expect(unknown.code).toBe('unknown_error');
    expect(getFriendlyErrorMessage(new Error('Network down'))).toBe('Network down');
  });

  it('computes effective phase including lazy deadline rollover', () => {
    const defaults = getExtendedSettings({
      expectedGuests: null,
      defaultSeatsPerTable: 10,
    });
    expect(defaults.phase).toBe('draft');

    expect(
      computeEffectivePhase(
        { ...defaults, phase: 'collecting', deadline: '2030-01-01T00:00:00.000Z' },
        new Date('2026-12-19T10:00:00.000Z'),
      ),
    ).toBe('collecting');

    expect(
      computeEffectivePhase(
        { ...defaults, phase: 'collecting', deadline: '2026-01-01T00:00:00.000Z' },
        new Date('2026-12-19T10:00:00.000Z'),
      ),
    ).toBe('frozen');

    expect(computeEffectivePhase({ ...defaults, phase: 'planned' })).toBe('planned');
    expect(computeEffectivePhase({ ...defaults, phase: 'published' })).toBe('published');
  });

  it('handles all cluster add-member outcomes: added, invited, member_of_other_cluster, cluster_full, cluster_closed', async () => {
    const fullEv = Array.from(mockDb.events.values()).find(
      (e) => e.tables.length > 0 && e.families.length > 0,
    )!;
    const state = redesignMockDb.getOrCreate(fullEv.id)!;
    state.settings.phase = 'collecting';
    state.settings.maxClusterSize = 2;

    const guests = Array.from(state.guests.values());
    expect(guests.length).toBeGreaterThanOrEqual(5);
    const [
      owner,
      unclaimedGuest,
      claimedGuest,
      thirdGuest,
      otherClusterGuest,
      unclaimedInOtherCluster,
    ] = guests as [
      (typeof guests)[0],
      (typeof guests)[0],
      (typeof guests)[0],
      (typeof guests)[0],
      (typeof guests)[0],
      (typeof guests)[0],
    ];

    const ownerClaim = await redesignGuestApi.claimGuest(fullEv.id, owner.id, {
      phone: '+919876500101',
    });
    await redesignGuestApi.claimGuest(fullEv.id, claimedGuest.id, {
      phone: '+919876500102',
    });
    await redesignGuestApi.claimGuest(fullEv.id, otherClusterGuest.id, {
      phone: '+919876500103',
    });

    // Put thirdGuest + unclaimedInOtherCluster into their own cluster
    const otherToken = (
      await redesignGuestApi.claimGuest(fullEv.id, thirdGuest.id, {
        phone: '+919876500104',
      })
    ).guestToken;
    const otherCluster = await redesignGuestApi.createCluster(fullEv.id, otherToken, {
      name: 'Other Group',
    });
    await redesignGuestApi.addClusterMember(
      fullEv.id,
      otherToken,
      otherCluster.id,
      unclaimedInOtherCluster.id,
    );

    const created = await redesignGuestApi.createCluster(fullEv.id, ownerClaim.guestToken, {
      name: 'My Group',
    });

    // 1. added (unclaimed)
    const addUnclaimed = await redesignGuestApi.addClusterMember(
      fullEv.id,
      ownerClaim.guestToken,
      created.id,
      unclaimedGuest.id,
    );
    expect(addUnclaimed.result).toBe('added');

    // 2. cluster_full (maxClusterSize = 2, now has owner + unclaimedGuest)
    await expect(
      redesignGuestApi.addClusterMember(
        fullEv.id,
        ownerClaim.guestToken,
        created.id,
        claimedGuest.id,
      ),
    ).rejects.toMatchObject({ code: 'cluster_full' });

    // Increase maxClusterSize so we can test invited, member_of_other_cluster, and cluster_closed
    state.settings.maxClusterSize = 10;

    // 3. invited (claimed, unclustered)
    const inviteClaimed = await redesignGuestApi.addClusterMember(
      fullEv.id,
      ownerClaim.guestToken,
      created.id,
      claimedGuest.id,
    );
    expect(inviteClaimed.result).toBe('invited');
    expect(inviteClaimed.inviteId).toBeTruthy();

    // 4. member_of_other_cluster (unclaimed guest already in another group)
    await expect(
      redesignGuestApi.addClusterMember(
        fullEv.id,
        ownerClaim.guestToken,
        created.id,
        unclaimedInOtherCluster.id,
      ),
    ).rejects.toMatchObject({ code: 'member_of_other_cluster' });

    // 5. cluster_closed
    await redesignGuestApi.patchCluster(fullEv.id, ownerClaim.guestToken, created.id, {
      closed: true,
    });
    await expect(
      redesignGuestApi.addClusterMember(
        fullEv.id,
        ownerClaim.guestToken,
        created.id,
        otherClusterGuest.id,
      ),
    ).rejects.toMatchObject({ code: 'cluster_closed' });
  });
});
