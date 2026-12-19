import { getAppConfig } from '../config/env';
import type {
  AttendeeRsvpSubmission,
  AttendeeSeatAssignment,
  PublicEventOverview,
} from '../types/attendee';
import type {
  ClaimRequest,
  ClaimResponse,
  ClusterNeeds,
  ClusterWithMembers,
  Dispute,
  Guest,
  GuestLoginResponse,
  GuestMeResponse,
  GuestSeatResponse,
  PlusOneRequest,
  RedesignPublicOverview,
  WalkinRequest,
  WalkinResponse,
} from '../types/redesign';
import { parseRedesignErrorResponse, RedesignApiError } from './errorMapping';

async function guestRequest<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
    token?: string | null;
    body?: unknown;
  } = {},
): Promise<T> {
  const { method = 'GET', token, body } = options;
  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['X-Guest-Token'] = token;
  }

  let response: Response;
  try {
    response = await fetch(`${getAppConfig().apiBaseUrl}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new RedesignApiError(0, 'network_error', 'Network error. Please check your connection.');
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    throw parseRedesignErrorResponse(response.status, payload);
  }
  return payload as T;
}

export const redesignGuestApi = {
  getOverview(eventId: string): Promise<RedesignPublicOverview> {
    const path = getAppConfig().useMocks
      ? `/public/events/${encodeURIComponent(eventId)}/overview`
      : `/public/events/${encodeURIComponent(eventId)}`;
    return guestRequest<RedesignPublicOverview>(path);
  },

  claimGuest(eventId: string, guestId: string, body: ClaimRequest): Promise<ClaimResponse> {
    return guestRequest<ClaimResponse>(
      `/public/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestId)}/claim`,
      { method: 'POST', body },
    );
  },

  loginWithPin(eventId: string, guestId: string, pin: string): Promise<GuestLoginResponse> {
    return guestRequest<GuestLoginResponse>(
      `/public/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestId)}/login`,
      { method: 'POST', body: { pin } },
    );
  },

  raiseDispute(
    eventId: string,
    guestId: string,
    body: { phone: string; note?: string },
  ): Promise<Dispute> {
    return guestRequest<Dispute>(
      `/public/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestId)}/disputes`,
      { method: 'POST', body },
    );
  },

  getMe(eventId: string, token: string): Promise<GuestMeResponse> {
    return guestRequest<GuestMeResponse>(`/public/events/${encodeURIComponent(eventId)}/me`, {
      token,
    });
  },

  updateMe(
    eventId: string,
    token: string,
    body: { phone?: string; wheelchair?: boolean; note?: string; wantsToSitWith?: string[] },
  ): Promise<Guest> {
    return guestRequest<Guest>(`/public/events/${encodeURIComponent(eventId)}/me`, {
      method: 'PUT',
      token,
      body,
    });
  },

  createCluster(
    eventId: string,
    token: string,
    body: { name?: string; addGuestIds?: string[] },
  ): Promise<ClusterWithMembers> {
    return guestRequest<ClusterWithMembers>(
      `/public/events/${encodeURIComponent(eventId)}/clusters`,
      { method: 'POST', token, body },
    );
  },

  patchCluster(
    eventId: string,
    token: string,
    clusterId: string,
    body: { name?: string; closed?: boolean; needs?: Partial<ClusterNeeds> },
  ): Promise<ClusterWithMembers> {
    return guestRequest<ClusterWithMembers>(
      `/public/events/${encodeURIComponent(eventId)}/clusters/${encodeURIComponent(clusterId)}`,
      { method: 'PATCH', token, body },
    );
  },

  addClusterMember(
    eventId: string,
    token: string,
    clusterId: string,
    guestId: string,
  ): Promise<{ result: 'added' | 'invited'; inviteId?: string }> {
    return guestRequest<{ result: 'added' | 'invited'; inviteId?: string }>(
      `/public/events/${encodeURIComponent(eventId)}/clusters/${encodeURIComponent(clusterId)}/members`,
      { method: 'POST', token, body: { guestId } },
    );
  },

  removeClusterMember(
    eventId: string,
    token: string,
    clusterId: string,
    guestId: string,
  ): Promise<void> {
    return guestRequest<void>(
      `/public/events/${encodeURIComponent(eventId)}/clusters/${encodeURIComponent(clusterId)}/members/${encodeURIComponent(guestId)}`,
      { method: 'DELETE', token },
    );
  },

  leaveCluster(eventId: string, token: string, clusterId: string): Promise<void> {
    return guestRequest<void>(
      `/public/events/${encodeURIComponent(eventId)}/clusters/${encodeURIComponent(clusterId)}/leave`,
      { method: 'POST', token },
    );
  },

  acceptInvite(eventId: string, token: string, inviteId: string): Promise<ClusterWithMembers> {
    return guestRequest<ClusterWithMembers>(
      `/public/events/${encodeURIComponent(eventId)}/invites/${encodeURIComponent(inviteId)}/accept`,
      { method: 'POST', token },
    );
  },

  rejectInvite(eventId: string, token: string, inviteId: string): Promise<void> {
    return guestRequest<void>(
      `/public/events/${encodeURIComponent(eventId)}/invites/${encodeURIComponent(inviteId)}/reject`,
      { method: 'POST', token },
    );
  },

  cancelInvite(eventId: string, token: string, inviteId: string): Promise<void> {
    return guestRequest<void>(
      `/public/events/${encodeURIComponent(eventId)}/invites/${encodeURIComponent(inviteId)}`,
      { method: 'DELETE', token },
    );
  },

  submitWalkin(eventId: string, body: WalkinRequest): Promise<WalkinResponse> {
    return guestRequest<WalkinResponse>(
      `/public/events/${encodeURIComponent(eventId)}/walkins`,
      { method: 'POST', body },
    );
  },

  nominatePlusOne(eventId: string, token: string, body: PlusOneRequest): Promise<Guest> {
    return guestRequest<Guest>(`/public/events/${encodeURIComponent(eventId)}/plusones`, {
      method: 'POST',
      token,
      body,
    });
  },

  getSeat(eventId: string, token: string): Promise<GuestSeatResponse> {
    const path = getAppConfig().useMocks
      ? `/public/events/${encodeURIComponent(eventId)}/seat-view`
      : `/public/events/${encodeURIComponent(eventId)}/seat`;
    return guestRequest<GuestSeatResponse>(path, { token });
  },
};

/**
 * Legacy Phase 1 attendee API (kept without silent event-full.json fallback until RF-2 rewrites AttendeeDashboardPage).
 */
export const attendeeApi = {
  async submitRsvp(eventId: string, submission: AttendeeRsvpSubmission): Promise<string> {
    const res = await guestRequest<{ memberId: string }>(
      `/public/events/${encodeURIComponent(eventId)}/rsvp`,
      { method: 'POST', body: submission },
    );
    return res.memberId;
  },

  async getPublicEventOverview(eventId: string): Promise<PublicEventOverview> {
    return guestRequest<PublicEventOverview>(`/public/events/${encodeURIComponent(eventId)}`);
  },

  async lookupGuestSeat(
    eventId: string,
    memberId: string,
    hallId: string,
  ): Promise<AttendeeSeatAssignment | null> {
    const params = new URLSearchParams({ memberId, hallId });
    try {
      return await guestRequest<AttendeeSeatAssignment>(
        `/public/events/${encodeURIComponent(eventId)}/seat?${params.toString()}`,
      );
    } catch (err) {
      if (err instanceof RedesignApiError && err.status === 404) {
        return null;
      }
      throw err;
    }
  },
};
