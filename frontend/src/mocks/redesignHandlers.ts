import { http, HttpResponse } from 'msw';
import { LIMITS } from '../config/env';
import type {
  Cluster,
  Dispute,
  FamilySide,
  Invite,
  PhaseAction,
  QueueGroup,
  RedesignConstraint,
  RedesignErrorCode,
} from '../types/redesign';
import { AGE_GROUP_TO_AGE, normalizeHeaderName } from '../utils/excelGuests';
import { mockDb } from './db';
import {
  decodeMockGuestToken,
  encodeMockGuestToken,
  redesignMockDb,
  type RedesignEventState,
  type RedesignGuestRecord,
} from './redesignDb';

function err(
  status: number,
  code: RedesignErrorCode,
  message: string,
  details: Record<string, unknown> = {},
) {
  return HttpResponse.json({ error: { code, message, details } }, { status });
}

function nowIso(): string {
  return new Date().toISOString();
}

function requireGuestSession(
  request: Request,
  eventId: string,
): { state: RedesignEventState; guest: RedesignGuestRecord } | Response {
  const state = redesignMockDb.getOrCreate(eventId);
  if (!state) return err(404, 'not_found', 'Event not found.');

  const decoded = decodeMockGuestToken(request.headers.get('X-Guest-Token'));
  if (!decoded || decoded.eventId !== eventId) {
    return err(401, 'guest_token_required', 'A valid guest session token is required.');
  }
  const guest = state.guests.get(decoded.guestId);
  if (!guest || !guest.claimedAt) {
    return err(401, 'guest_token_required', 'Guest session is no longer valid.');
  }
  return { state, guest };
}

function leaveClusterInState(state: RedesignEventState, guest: RedesignGuestRecord): void {
  const cid = guest.clusterId;
  if (!cid) return;
  guest.clusterId = null;
  guest.clusterJoinedAt = null;
  guest.updatedAt = nowIso();

  const cluster = state.clusters.get(cid);
  if (!cluster) return;

  const remaining = Array.from(state.guests.values())
    .filter((m) => m.clusterId === cid)
    .sort((a, b) => (a.clusterJoinedAt ?? '').localeCompare(b.clusterJoinedAt ?? ''));

  if (remaining.length === 0) {
    state.clusters.delete(cid);
    return;
  }
  const nextOwner = remaining[0];
  if (cluster.ownerId === guest.id && nextOwner) {
    cluster.ownerId = nextOwner.id;
    cluster.version += 1;
  }
}

export function createRedesignHandlers(baseUrl: string) {
  const api = (path: string) => `${baseUrl}${path}`;

  return [
    // Guest: directory & overview (v2 redesign path + legacy-compatible params)
    http.get(api('/public/events/:eventId/overview'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      return HttpResponse.json(redesignMockDb.buildOverview(String(params.eventId), state));
    }),

    // Guest: claim name
    http.post(api('/public/events/:eventId/guests/:guestId/claim'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const guestId = String(params.guestId);
      const state = redesignMockDb.getOrCreate(eventId);
      if (!state) return err(404, 'not_found', 'Event not found.');
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Guest responses are currently closed.');
      }

      const guest = state.guests.get(guestId);
      if (!guest) return err(404, 'not_found', 'Guest not found.');
      if (guest.claimedAt) {
        return err(409, 'already_claimed', 'This name has already been claimed.');
      }

      const body = (await request.json()) as {
        phone?: string;
        familySide?: 'bride' | 'groom';
        wheelchair?: boolean;
        note?: string;
        wantsToSitWith?: string[];
        children?: Array<{ guestId?: string; name?: string }>;
      };
      const pin = redesignMockDb.createPin();
      const now = nowIso();
      guest.phone = body.phone?.trim() || null;
      guest.familySide = body.familySide ?? 'bride';
      guest.wheelchair = Boolean(body.wheelchair);
      guest.note = body.note?.trim() ?? '';
      guest.wantsToSitWith = Array.isArray(body.wantsToSitWith) ? body.wantsToSitWith.slice(0, 10) : [];
      for (const child of body.children ?? []) {
        if (child.guestId) {
          const listed = state.guests.get(child.guestId);
          if (listed?.age !== undefined && listed.age < 10) guest.wantsToSitWith.push(child.guestId);
        } else if (child.name?.trim()) {
          const childId = redesignMockDb.createId('g');
          state.guests.set(childId, {
            id: childId,
            name: child.name.trim(),
            age: 5,
            source: 'plusone',
            status: 'approved',
            familySide: guest.familySide,
            vipTier: 0,
            wheelchair: false,
            note: '',
            wantsToSitWith: [],
            phone: null,
            claimedAt: null,
            clusterId: null,
            clusterJoinedAt: null,
            sponsorId: guest.id,
            createdAt: now,
            updatedAt: now,
            pin: null,
            failedPinAttempts: 0,
            pinLockedUntil: null,
          });
          guest.wantsToSitWith.push(childId);
        }
      }
      guest.pin = pin;
      guest.claimedAt = now;
      guest.updatedAt = now;

      return HttpResponse.json(
        { guestToken: encodeMockGuestToken(eventId, guestId), pin },
        { status: 201 },
      );
    }),

    // Guest: login with PIN
    http.post(api('/public/events/:eventId/guests/:guestId/login'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const guestId = String(params.guestId);
      const state = redesignMockDb.getOrCreate(eventId);
      if (!state) return err(404, 'not_found', 'Event not found.');

      const guest = state.guests.get(guestId);
      if (!guest || !guest.claimedAt) {
        return err(409, 'not_claimed', 'This name has not been claimed yet.');
      }
      if (guest.pinLockedUntil && new Date() < new Date(guest.pinLockedUntil)) {
        return err(429, 'pin_locked', 'Too many wrong PIN attempts. Try again in 15 minutes.');
      }

      const body = (await request.json()) as { pin?: string };
      if (!body.pin || body.pin !== guest.pin) {
        guest.failedPinAttempts += 1;
        if (guest.failedPinAttempts >= 5) {
          guest.pinLockedUntil = new Date(Date.now() + 15 * 60 * 1000).toISOString();
          return err(429, 'pin_locked', 'Too many wrong PIN attempts. Try again in 15 minutes.');
        }
        return err(401, 'invalid_pin', 'Incorrect 4-digit PIN.');
      }

      guest.failedPinAttempts = 0;
      guest.pinLockedUntil = null;
      return HttpResponse.json({ guestToken: encodeMockGuestToken(eventId, guestId) });
    }),

    // Guest: raise identity dispute
    http.post(
      api('/public/events/:eventId/guests/:guestId/disputes'),
      async ({ params, request }) => {
        const eventId = String(params.eventId);
        const guestId = String(params.guestId);
        const state = redesignMockDb.getOrCreate(eventId);
        if (!state) return err(404, 'not_found', 'Event not found.');
        if (redesignMockDb.effectivePhase(state) !== 'collecting') {
          return err(409, 'phase_closed', 'Disputes can only be raised while collecting.');
        }
        const guest = state.guests.get(guestId);
        if (!guest) return err(404, 'not_found', 'Guest not found.');
        if (!guest.claimedAt) {
          return err(409, 'not_claimed', 'Only claimed names can be disputed.');
        }

        const body = (await request.json()) as { phone?: string; note?: string };
        const dispute: Dispute = {
          id: redesignMockDb.createId('d'),
          guestId,
          guestName: guest.name,
          incumbentPhone: guest.phone ?? null,
          claimantPhone: body.phone?.trim() ?? '',
          note: body.note?.trim() ?? '',
          status: 'open',
          resolution: null,
          createdAt: nowIso(),
          resolvedAt: null,
        };
        state.disputes.set(dispute.id, dispute);
        return HttpResponse.json(dispute, { status: 201 });
      },
    ),

    // Guest: GET /me & PUT /me
    http.get(api('/public/events/:eventId/me'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;

      const cluster = guest.clusterId
        ? redesignMockDb.buildClusterWithMembers(state, guest.clusterId)
        : null;
      const incomingInvites = Array.from(state.invites.values()).filter(
        (i) => i.inviteeId === guest.id && i.status === 'pending',
      );
      const outgoingInvites = Array.from(state.invites.values()).filter(
        (i) => i.inviterId === guest.id && i.status === 'pending',
      );
      const plusOnes = Array.from(state.guests.values())
        .filter((g) => g.sponsorId === guest.id)
        .map((g) => redesignMockDb.sanitizeGuest(g));

      return HttpResponse.json({
        guest: redesignMockDb.sanitizeGuest(guest, true),
        cluster,
        incomingInvites,
        outgoingInvites,
        plusOnes,
      });
    }),

    http.put(api('/public/events/:eventId/me'), async ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Guest edits are locked.');
      }

      const body = (await request.json()) as {
        phone?: string;
        wheelchair?: boolean;
        note?: string;
        wantsToSitWith?: string[];
      };
      if (body.phone !== undefined) guest.phone = body.phone.trim();
      if (body.wheelchair !== undefined) guest.wheelchair = body.wheelchair;
      if (body.note !== undefined) guest.note = body.note.trim();
      if (body.wantsToSitWith !== undefined) guest.wantsToSitWith = body.wantsToSitWith.slice(0, 10);
      guest.updatedAt = nowIso();
      return HttpResponse.json(redesignMockDb.sanitizeGuest(guest, true));
    }),

    // Guest: clusters
    http.post(api('/public/events/:eventId/clusters'), async ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Groups cannot be created after the deadline.');
      }
      if (guest.clusterId) {
        return err(409, 'already_in_cluster', 'Leave your current group before creating a new one.');
      }

      const body = (await request.json()) as { name?: string; addGuestIds?: string[] };
      const now = nowIso();
      const cluster: Cluster = {
        id: redesignMockDb.createId('c'),
        name: body.name?.trim() || `${guest.name.split(' ')[0]}'s Group`,
        ownerId: guest.id,
        needs: { wheelchair: guest.wheelchair, elders: guest.age >= 60, kids: guest.age < 10 },
        closed: false,
        pinnedTableId: null,
        version: 1,
        createdAt: now,
      };
      state.clusters.set(cluster.id, cluster);
      guest.clusterId = cluster.id;
      guest.clusterJoinedAt = now;

      return HttpResponse.json(redesignMockDb.buildClusterWithMembers(state, cluster.id), {
        status: 201,
      });
    }),

    http.patch(api('/public/events/:eventId/clusters/:cid'), async ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Group settings are locked.');
      }
      const cluster = state.clusters.get(String(params.cid));
      if (!cluster) return err(404, 'not_found', 'Group not found.');
      if (guest.clusterId !== cluster.id) {
        return err(403, 'not_cluster_member', 'You are not a member of this group.');
      }

      const body = (await request.json()) as {
        name?: string;
        closed?: boolean;
        needs?: Partial<Cluster['needs']>;
      };
      if ((body.name !== undefined || body.closed !== undefined) && cluster.ownerId !== guest.id) {
        return err(403, 'not_cluster_owner', 'Only the group creator can rename or close the group.');
      }
      if (body.name !== undefined) cluster.name = body.name.trim() || cluster.name;
      if (body.closed !== undefined) cluster.closed = body.closed;
      if (body.needs) cluster.needs = { ...cluster.needs, ...body.needs };
      cluster.version += 1;

      return HttpResponse.json(redesignMockDb.buildClusterWithMembers(state, cluster.id));
    }),

    http.post(api('/public/events/:eventId/clusters/:cid/members'), async ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Group membership is locked.');
      }
      const cluster = state.clusters.get(String(params.cid));
      if (!cluster) return err(404, 'not_found', 'Group not found.');
      if (guest.clusterId !== cluster.id) {
        return err(403, 'not_cluster_member', 'Only group members can add people.');
      }
      if (cluster.closed) {
        return err(409, 'cluster_closed', 'This group is closed to new members.');
      }

      const memberCount = Array.from(state.guests.values()).filter(
        (m) => m.clusterId === cluster.id,
      ).length;
      if (memberCount >= state.settings.maxClusterSize) {
        return err(409, 'cluster_full', `Group is at the maximum of ${state.settings.maxClusterSize} people.`);
      }

      const body = (await request.json()) as { guestId?: string };
      const target = body.guestId ? state.guests.get(body.guestId) : undefined;
      if (!target || target.status === 'pending' || target.status === 'rejected') {
        return err(404, 'not_found', 'Guest not found in directory.');
      }

      if (!target.claimedAt) {
        if (target.clusterId && target.clusterId !== cluster.id) {
          return err(
            409,
            'member_of_other_cluster',
            'This person was already added to another group. Ask that group owner to remove them first.',
          );
        }
        target.clusterId = cluster.id;
        target.clusterJoinedAt = nowIso();
        cluster.version += 1;
        return HttpResponse.json({ result: 'added' });
      }

      const invite: Invite = {
        id: redesignMockDb.createId('i'),
        clusterId: cluster.id,
        clusterName: cluster.name,
        inviterId: guest.id,
        inviterName: guest.name,
        inviteeId: target.id,
        inviteeName: target.name,
        status: 'pending',
        createdAt: nowIso(),
        respondedAt: null,
      };
      state.invites.set(invite.id, invite);
      return HttpResponse.json({ result: 'invited', inviteId: invite.id });
    }),

    http.delete(api('/public/events/:eventId/clusters/:cid/members/:gid'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Group membership is locked.');
      }
      const cluster = state.clusters.get(String(params.cid));
      if (!cluster) return err(404, 'not_found', 'Group not found.');
      if (cluster.ownerId !== guest.id) {
        return err(403, 'not_cluster_owner', 'Only the group creator can remove members.');
      }
      const target = state.guests.get(String(params.gid));
      if (!target || target.clusterId !== cluster.id) {
        return err(404, 'not_found', 'Member not in this group.');
      }
      leaveClusterInState(state, target);
      return new HttpResponse(null, { status: 204 });
    }),

    http.post(api('/public/events/:eventId/clusters/:cid/leave'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Group membership is locked.');
      }
      if (guest.clusterId !== String(params.cid)) {
        return err(403, 'not_cluster_member', 'You are not in this group.');
      }
      leaveClusterInState(state, guest);
      return new HttpResponse(null, { status: 204 });
    }),

    // Guest: invites
    http.post(api('/public/events/:eventId/invites/:iid/accept'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Invites are closed.');
      }
      const invite = state.invites.get(String(params.iid));
      if (!invite) return err(404, 'not_found', 'Invite not found.');
      if (invite.inviteeId !== guest.id) {
        return err(403, 'not_invitee', 'Only the invited guest can accept.');
      }
      const cluster = state.clusters.get(invite.clusterId);
      if (!cluster) return err(404, 'not_found', 'Group no longer exists.');
      if (cluster.closed) return err(409, 'cluster_closed', 'This group is closed.');

      leaveClusterInState(state, guest);
      guest.clusterId = cluster.id;
      guest.clusterJoinedAt = nowIso();
      invite.status = 'accepted';
      invite.respondedAt = nowIso();
      cluster.version += 1;
      return HttpResponse.json(redesignMockDb.buildClusterWithMembers(state, cluster.id));
    }),

    http.post(api('/public/events/:eventId/invites/:iid/reject'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      const invite = state.invites.get(String(params.iid));
      if (!invite) return err(404, 'not_found', 'Invite not found.');
      if (invite.inviteeId !== guest.id) {
        return err(403, 'not_invitee', 'Only the invited guest can reject.');
      }
      invite.status = 'rejected';
      invite.respondedAt = nowIso();
      return new HttpResponse(null, { status: 204 });
    }),

    http.delete(api('/public/events/:eventId/invites/:iid'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      const invite = state.invites.get(String(params.iid));
      if (!invite) return err(404, 'not_found', 'Invite not found.');
      if (invite.inviterId !== guest.id) {
        return err(403, 'forbidden', 'Only the sender can cancel an invite.');
      }
      invite.status = 'cancelled';
      invite.respondedAt = nowIso();
      return new HttpResponse(null, { status: 204 });
    }),

    // Guest: walk-in & plus-one
    http.post(api('/public/events/:eventId/walkins'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      if (!state) return err(404, 'not_found', 'Event not found.');
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Walk-in requests are closed.');
      }
      const body = (await request.json()) as {
        name?: string;
        age?: number;
        phone?: string;
        wheelchair?: boolean;
        note?: string;
        wantsToSitWith?: string[];
      };
      const cleanName = body.name?.trim() ?? '';
      const match = Array.from(state.guests.values()).find(
        (g) =>
          (g.status === 'invited' || g.status === 'approved') &&
          g.name.trim().toLowerCase() === cleanName.toLowerCase(),
      );
      if (match) {
        return err(409, 'name_on_list', 'This name is already on the guest list.', {
          guestId: match.id,
        });
      }

      const now = nowIso();
      const guestId = redesignMockDb.createId('g');
      const pin = redesignMockDb.createPin();
      state.guests.set(guestId, {
        id: guestId,
        name: cleanName,
        age: Number(body.age ?? 30),
        source: 'walkin',
        status: 'pending',
        familySide: null,
        vipTier: 0,
        wheelchair: Boolean(body.wheelchair),
        note: body.note?.trim() ?? '',
        wantsToSitWith: Array.isArray(body.wantsToSitWith) ? body.wantsToSitWith.slice(0, 10) : [],
        phone: body.phone?.trim() ?? null,
        pin,
        failedPinAttempts: 0,
        pinLockedUntil: null,
        claimedAt: now,
        clusterId: null,
        clusterJoinedAt: null,
        sponsorId: null,
        createdAt: now,
        updatedAt: now,
      });

      return HttpResponse.json(
        { guestId, guestToken: encodeMockGuestToken(eventId, guestId), pin },
        { status: 201 },
      );
    }),

    http.post(api('/public/events/:eventId/plusones'), async ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'collecting') {
        return err(409, 'phase_closed', 'Plus-one requests are closed.');
      }

      const currentCount = Array.from(state.guests.values()).filter(
        (g) => g.sponsorId === guest.id && g.status !== 'rejected',
      ).length;
      if (currentCount >= state.settings.sponsorLimit) {
        return err(
          409,
          'sponsor_limit_reached',
          `You can nominate at most ${state.settings.sponsorLimit} plus-one(s).`,
        );
      }

      const body = (await request.json()) as { name?: string; age?: number; note?: string };
      const now = nowIso();
      const plusOneId = redesignMockDb.createId('g');
      const created: RedesignGuestRecord = {
        id: plusOneId,
        name: body.name?.trim() || 'Plus One',
        age: Number(body.age ?? 30),
        source: 'plusone',
        status: 'pending',
        familySide: null,
        vipTier: 0,
        wheelchair: false,
        note: body.note?.trim() ?? '',
        wantsToSitWith: [],
        phone: null,
        pin: null,
        failedPinAttempts: 0,
        pinLockedUntil: null,
        claimedAt: null,
        clusterId: null,
        clusterJoinedAt: null,
        sponsorId: guest.id,
        createdAt: now,
        updatedAt: now,
      };
      state.guests.set(plusOneId, created);
      return HttpResponse.json(redesignMockDb.sanitizeGuest(created), { status: 201 });
    }),

    // Guest: published seat lookup (token-based)
    http.get(api('/public/events/:eventId/seat-view'), ({ params, request }) => {
      const auth = requireGuestSession(request, String(params.eventId));
      if (auth instanceof Response) return auth;
      const { state, guest } = auth;
      if (redesignMockDb.effectivePhase(state) !== 'published' || !state.publishedPlan) {
        return err(409, 'not_published', 'Seating has not been published yet.');
      }
      if (guest.status === 'rejected') {
        return HttpResponse.json({ status: 'rejected' });
      }
      const assignment = state.publishedPlan.assignments.find((a) => a.memberId === guest.id);
      if (!assignment) {
        return HttpResponse.json({ status: 'unseated' });
      }
      const ev = mockDb.events.get(String(params.eventId));
      const table = ev?.tables.find((t) => t.id === assignment.tableId);
      const tablemates = state.publishedPlan.assignments
        .filter((a) => a.tableId === assignment.tableId && a.memberId !== guest.id)
        .map((a) => ({ name: state.guests.get(a.memberId)?.name ?? 'Guest' }));

      return HttpResponse.json({
        status: 'seated',
        tableId: assignment.tableId,
        tableLabel: table?.label ?? assignment.tableId,
        tablemates,
      });
    }),

    // Organiser: phase transition
    http.post(api('/events/:eventId/phase'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');

      const body = (await request.json()) as { action: PhaseAction; deadline?: string };
      const current = redesignMockDb.effectivePhase(state);
      if (body.action === 'open') {
        if (current !== 'draft') {
          return err(409, 'phase_closed', 'Event can only be opened from draft.');
        }
        state.settings.phase = 'collecting';
      } else if (body.action === 'freeze') {
        if (current !== 'collecting') {
          return err(409, 'phase_closed', 'Event must be collecting to freeze.');
        }
        state.settings.phase = 'frozen';
      } else if (body.action === 'reopen') {
        if (current !== 'frozen') {
          return err(409, 'phase_closed', 'Only a frozen event can be reopened.');
        }
        if (body.deadline) state.settings.deadline = body.deadline;
        state.settings.phase = 'collecting';
      }
      ev.revision += 1;
      (ev as { settings: unknown }).settings = { ...state.settings };
      return HttpResponse.json({ phase: redesignMockDb.effectivePhase(state), settings: state.settings });
    }),

    // Organiser: responses, queue, disputes, clusters, publish
    http.get(api('/events/:eventId/responses'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const all = Array.from(state.guests.values());
      const active = all.filter((g) => g.status === 'invited' || g.status === 'approved');
      return HttpResponse.json({
        total: active.length,
        claimed: active.filter((g) => Boolean(g.claimedAt)).length,
        unclaimed: active.filter((g) => !g.claimedAt).length,
        inCluster: active.filter((g) => Boolean(g.clusterId)).length,
        unclustered: active.filter((g) => !g.clusterId).length,
        pendingQueue: all.filter((g) => g.status === 'pending').length,
        openDisputes: Array.from(state.disputes.values()).filter((d) => d.status === 'open').length,
      });
    }),

    http.get(api('/events/:eventId/queue'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const pending = Array.from(state.guests.values()).filter((g) => g.status === 'pending');
      const grouped = new Map<string, QueueGroup>();
      for (const g of pending) {
        const key = g.sponsorId ?? '__walkin__';
        const sponsor = g.sponsorId ? state.guests.get(g.sponsorId) : undefined;
        const sponsorCluster = sponsor?.clusterId ? state.clusters.get(sponsor.clusterId) : undefined;
        const clusterMemberCount = sponsorCluster
          ? Array.from(state.guests.values()).filter((m) => m.clusterId === sponsorCluster.id).length
          : 0;
        const existing = grouped.get(key) ?? {
          sponsorId: g.sponsorId,
          sponsorName: sponsor?.name ?? (g.sponsorId ? 'Sponsor' : 'Walk-in requests'),
          guests: [],
          plusOneCount: 0,
          clusterFull: Boolean(
            sponsorCluster &&
              (sponsorCluster.closed || clusterMemberCount >= state.settings.maxClusterSize),
          ),
        };
        existing.guests.push(redesignMockDb.sanitizeGuest(g, true));
        existing.plusOneCount = existing.guests.length;
        grouped.set(key, existing);
      }
      return HttpResponse.json(Array.from(grouped.values()));
    }),

    http.post(api('/events/:eventId/queue/decide'), async ({ params, request }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as {
        guestIds: string[];
        decision: 'approve' | 'reject';
      };
      const updated = [];
      const clusterFull: string[] = [];
      for (const gid of body.guestIds) {
        const g = state.guests.get(gid);
        if (!g) continue;
        g.status = body.decision === 'approve' ? 'approved' : 'rejected';
        if (body.decision === 'approve' && g.sponsorId) {
          const sponsor = state.guests.get(g.sponsorId);
          if (sponsor) {
            let cid = sponsor.clusterId;
            if (!cid) {
              const now = nowIso();
              cid = redesignMockDb.createId('c');
              state.clusters.set(cid, {
                id: cid,
                name: `${sponsor.name.split(' ')[0]}'s Group`,
                ownerId: sponsor.id,
                needs: {
                  wheelchair: sponsor.wheelchair,
                  elders: sponsor.age >= 60,
                  kids: sponsor.age < 10,
                },
                closed: false,
                pinnedTableId: null,
                version: 1,
                createdAt: now,
              });
              sponsor.clusterId = cid;
              sponsor.clusterJoinedAt = now;
            }
            const count = Array.from(state.guests.values()).filter(
              (m) => m.clusterId === cid,
            ).length;
            if (count < state.settings.maxClusterSize) {
              g.clusterId = cid;
              g.clusterJoinedAt = nowIso();
            } else {
              clusterFull.push(g.id);
            }
          }
        }
        updated.push(redesignMockDb.sanitizeGuest(g, true));
      }
      return HttpResponse.json({ updated, clusterFull });
    }),

    http.get(api('/events/:eventId/disputes'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      return HttpResponse.json(Array.from(state.disputes.values()));
    }),

    http.post(api('/events/:eventId/disputes/:did/resolve'), async ({ params, request }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const dispute = state.disputes.get(String(params.did));
      if (!dispute) return err(404, 'not_found', 'Dispute not found.');
      const body = (await request.json()) as { winner: 'incumbent' | 'claimant' };
      dispute.status = 'resolved';
      dispute.resolution = body.winner;
      dispute.resolvedAt = nowIso();

      if (body.winner === 'claimant') {
        const guest = state.guests.get(dispute.guestId);
        if (guest) {
          leaveClusterInState(state, guest);
          guest.claimedAt = null;
          guest.pin = null;
          guest.phone = null;
          guest.note = '';
          guest.wantsToSitWith = [];
        }
      }
      return HttpResponse.json(dispute);
    }),

    http.get(api('/events/:eventId/clusters'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const list = Array.from(state.clusters.keys())
        .map((cid) => redesignMockDb.buildClusterWithMembers(state, cid))
        .filter(Boolean);
      return HttpResponse.json(list);
    }),

    http.patch(api('/events/:eventId/clusters/:cid'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const cluster = state.clusters.get(String(params.cid));
      if (!cluster) return err(404, 'not_found', 'Cluster not found.');
      const body = (await request.json()) as { closed?: boolean; pinnedTableId?: string | null };
      if (body.closed !== undefined) cluster.closed = body.closed;
      if (body.pinnedTableId !== undefined) cluster.pinnedTableId = body.pinnedTableId;
      cluster.version += 1;
      ev.revision += 1;
      return HttpResponse.json(redesignMockDb.buildClusterWithMembers(state, cluster.id));
    }),

    http.get(api('/events/:eventId/readiness'), ({ params }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');

      const activeGuests = Array.from(state.guests.values()).filter(
        (g) => g.status !== 'rejected',
      );
      const normalGuests = activeGuests.filter((g) => g.status !== 'pending');
      const pendingGuests = activeGuests.filter((g) => g.status === 'pending');
      const seniors = activeGuests.filter((g) => g.age >= 60).length;
      const wheelchair = activeGuests.filter((g) => g.wheelchair).length;

      const totalSeats = ev.tables.reduce((sum, t) => sum + t.seats, 0);
      const warmTables = ev.tables.filter((t) => t.tags.includes('warm'));
      const accessibleTables = ev.tables.filter((t) => t.tags.includes('accessible'));
      const warmSeats = warmTables.reduce((sum, t) => sum + t.seats, 0);
      const accessibleSeats = accessibleTables.reduce((sum, t) => sum + t.seats, 0);

      const issues: Array<{
        code: string;
        severity: 'error' | 'warning' | 'info';
        message: string;
      }> = [];

      if (ev.tables.length === 0) {
        issues.push({
          code: 'no_tables',
          severity: 'error',
          message: 'Add at least one table before generating a plan.',
        });
      }
      if (activeGuests.length === 0) {
        issues.push({
          code: 'no_guests',
          severity: 'error',
          message: 'Import or add guests before generating a plan.',
        });
      }
      if (normalGuests.length > Math.max(0, totalSeats - state.settings.bufferSeats)) {
        issues.push({
          code: 'over_capacity',
          severity: 'error',
          message: `Confirmed/invited guests (${normalGuests.length}) exceed non-buffer seats (${Math.max(0, totalSeats - state.settings.bufferSeats)}).`,
        });
      }
      if (wheelchair > accessibleSeats) {
        issues.push({
          code: 'accessible_short',
          severity: 'warning',
          message: `${wheelchair} wheelchair guest(s) need accessible seats, but only ${accessibleSeats} accessible seats exist.`,
        });
      }
      if (seniors > warmSeats) {
        issues.push({
          code: 'warm_short',
          severity: 'warning',
          message: `${seniors} senior guest(s) prefer warm tables, but only ${warmSeats} warm seats exist.`,
        });
      }
      if (pendingGuests.length > 0) {
        issues.push({
          code: 'pending_queue',
          severity: 'info',
          message: `${pendingGuests.length} pending walk-in/plus-one guest(s) will use buffer seats if space allows.`,
        });
      }
      const openDisputes = Array.from(state.disputes.values()).filter(
        (d) => d.status === 'open',
      ).length;
      if (openDisputes > 0) {
        issues.push({
          code: 'open_disputes',
          severity: 'warning',
          message: `${openDisputes} open identity dispute(s) in Manage.`,
        });
      }

      return HttpResponse.json({
        revision: ev.revision,
        counts: {
          families: state.clusters.size,
          members: activeGuests.length,
          confirmed: normalGuests.length,
          uncertain: pendingGuests.length,
          seniors,
          wheelchair,
        },
        capacity: {
          tables: ev.tables.length,
          seats: totalSeats,
          warmTables: warmTables.length,
          warmSeats,
          accessibleTables: accessibleTables.length,
          accessibleSeats,
        },
        issues,
        ready: !issues.some((i) => i.severity === 'error'),
      });
    }),

    http.get(api('/events/:eventId/plans/latest'), ({ params }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      if (!state.latestPlan) {
        return HttpResponse.json({ plan: null });
      }
      return HttpResponse.json({
        plan: {
          ...state.latestPlan,
          stale: state.latestPlan.basedOnRevision !== ev.revision,
        },
      });
    }),

    http.post(api('/events/:eventId/plans'), ({ params }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const phase = redesignMockDb.effectivePhase(state);
      if (phase === 'published') {
        return err(
          409,
          'phase_published',
          'Full re-plan is disabled after publishing. Use Re-solve with pins or Move guest.',
        );
      }
      if (phase === 'draft' || phase === 'collecting') {
        return err(
          409,
          'phase_closed',
          'Freeze guest responses before generating a seating plan.',
        );
      }

      const plan = redesignMockDb.buildMockPlan(eventId, state);
      state.latestPlan = plan;
      state.settings.phase = 'planned';
      (ev as { settings: unknown }).settings = { ...state.settings };
      return HttpResponse.json(plan, { status: 201 });
    }),

    http.post(api('/events/:eventId/plans/resolve'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as { release?: string[]; pinAll?: boolean };
      const releaseSet = new Set(body.release ?? []);
      const basePlan = state.publishedPlan ?? state.latestPlan;
      const pinnedAssignments = new Map<string, string>();
      if (basePlan) {
        for (const a of basePlan.assignments) {
          if (!releaseSet.has(a.memberId)) {
            pinnedAssignments.set(a.memberId, a.tableId);
          }
        }
      }
      const plan = redesignMockDb.buildMockPlan(eventId, state, { pinnedAssignments });
      state.latestPlan = plan;
      return HttpResponse.json(plan);
    }),

    http.post(api('/events/:eventId/plan/move'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev || !state.latestPlan) {
        return err(404, 'not_found', 'Plan or event not found.');
      }
      const body = (await request.json()) as { guestId: string; tableId: string };
      const guest = state.guests.get(body.guestId);
      const targetTable = ev.tables.find((t) => t.id === body.tableId);
      if (!guest || !targetTable) {
        return err(404, 'not_found', 'Guest or table not found.');
      }

      const currentAtTarget = state.latestPlan.assignments.filter(
        (a) => a.tableId === targetTable.id && a.memberId !== guest.id,
      ).length;
      if (currentAtTarget >= targetTable.seats) {
        return err(
          409,
          'over_capacity',
          `${targetTable.label} is already full (${targetTable.seats} seats).`,
        );
      }

      const warnings: string[] = [];
      if (guest.wheelchair && !targetTable.tags.includes('accessible')) {
        warnings.push(`${guest.name} needs wheelchair access, but ${targetTable.label} is not tagged accessible.`);
      }
      if (guest.age >= 60 && !targetTable.tags.includes('warm')) {
        warnings.push(`${guest.name} is a senior (60+), and ${targetTable.label} is not tagged warm.`);
      }

      const updatedAssignments = state.latestPlan.assignments.filter(
        (a) => a.memberId !== guest.id,
      );
      updatedAssignments.push({
        memberId: guest.id,
        tableId: targetTable.id,
        tentative: guest.status === 'pending',
      });

      const updatedPlan = {
        ...state.latestPlan,
        version: state.latestPlan.version + 1,
        assignments: updatedAssignments,
        unseated: state.latestPlan.unseated.filter((id) => id !== guest.id),
      };
      state.latestPlan = updatedPlan;
      return HttpResponse.json({ plan: updatedPlan, warnings });
    }),

    http.post(api('/events/:eventId/publish'), ({ params }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');

      const sourcePlan =
        state.latestPlan ??
        (ev.tables.length > 0
          ? redesignMockDb.buildMockPlan(eventId, state)
          : {
              id: redesignMockDb.createId('p'),
              eventId,
              version: 1,
              basedOnRevision: ev.revision,
              stale: false,
              assignments: Array.from(state.guests.values())
                .filter((g) => g.status === 'invited' || g.status === 'approved')
                .map((g) => ({
                  memberId: g.id,
                  tableId: 't_000001',
                  tentative: false,
                })),
              unseated: [],
              stats: {
                status: 'optimal' as const,
                objective: 0,
                solveMs: 42,
                notes: 'Published mock seating plan.',
                clusterSplits: [],
              },
            });
      const published = {
        ...sourcePlan,
        id: redesignMockDb.createId('p'),
        version: (state.publishedPlan?.version ?? 0) + 1,
        basedOnRevision: ev.revision,
        stale: false,
      };
      state.latestPlan = published;
      state.publishedPlan = published;
      state.settings.phase = 'published';
      (ev as { settings: unknown }).settings = { ...state.settings };
      return HttpResponse.json(published);
    }),

    // Organiser: Name+Age import preview & commit
    http.post(api('/events/:eventId/guests/import-preview'), async ({ params, request }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as { csv?: string };
      const lines = (body.csv ?? '')
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean);
      if (lines.length === 0) {
        return HttpResponse.json({ rows: [], warnings: ['No rows found in file.'] });
      }

      const splitCsvLine = (line: string) =>
        line.split(',').map((c) => c.trim().replace(/^"|"$/g, ''));

      let headerIdx = 0;
      let nameCol = 0;
      let ageCol = 1;
      for (let i = 0; i < Math.min(lines.length, 10); i++) {
        const cols = splitCsvLine(lines[i]!).map(normalizeHeaderName);
        const nIdx = cols.findIndex((c) => c === 'full name' || c === 'name');
        if (nIdx !== -1) {
          headerIdx = i;
          nameCol = nIdx;
          ageCol = cols.findIndex((c) => c === 'age' || c === 'age group');
          break;
        }
      }

      const rows: Array<{ name: string; age: number }> = [];
      const warnings: string[] = [];
      for (let i = headerIdx + 1; i < lines.length; i++) {
        const cols = splitCsvLine(lines[i]!);
        const rawName = (cols[nameCol] ?? '').trim();
        if (!rawName) continue;
        const rawAge = ageCol >= 0 ? (cols[ageCol] ?? '').trim() : '';
        let age = Number(rawAge);
        if (!rawAge || Number.isNaN(age)) {
          const mapped = AGE_GROUP_TO_AGE[rawAge.toLowerCase().replace(/\s+/g, '_')];
          if (mapped !== undefined) {
            age = mapped;
          } else {
            age = 35;
            warnings.push(`Row ${i + 1} (${rawName}): age missing, defaulted to 35.`);
          }
        }
        rows.push({
          name: rawName.slice(0, LIMITS.MAX_NAME_LENGTH),
          age: Math.max(LIMITS.MIN_AGE, Math.min(LIMITS.MAX_AGE, Math.round(age))),
        });
      }
      return HttpResponse.json({ rows, warnings });
    }),

    http.post(api('/events/:eventId/guests/import'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as {
        csv?: string;
        replace?: boolean;
        rows?: Array<{ name: string; age: number }>;
      };
      let incoming: Array<{ name: string; age: number }> = body.rows ?? [];
      if (incoming.length === 0 && typeof body.csv === 'string') {
        const lines = body.csv
          .split(/\r?\n/)
          .map((l) => l.trim())
          .filter(Boolean);
        const splitCsvLine = (line: string) =>
          line.split(',').map((c) => c.trim().replace(/^"|"$/g, ''));
        let headerIdx = 0;
        let nameCol = 0;
        let ageCol = 1;
        for (let i = 0; i < Math.min(lines.length, 10); i++) {
          const cols = splitCsvLine(lines[i]!).map(normalizeHeaderName);
          const nIdx = cols.findIndex((c) => c === 'full name' || c === 'name');
          if (nIdx !== -1) {
            headerIdx = i;
            nameCol = nIdx;
            ageCol = cols.findIndex((c) => c === 'age' || c === 'age group');
            break;
          }
        }
        incoming = [];
        for (let i = headerIdx + 1; i < lines.length; i++) {
          const cols = splitCsvLine(lines[i]!);
          const rawName = (cols[nameCol] ?? '').trim();
          if (!rawName) continue;
          const rawAge = ageCol >= 0 ? (cols[ageCol] ?? '').trim() : '';
          let age = Number(rawAge);
          if (!rawAge || Number.isNaN(age)) {
            const mapped = AGE_GROUP_TO_AGE[rawAge.toLowerCase().replace(/\s+/g, '_')];
            age = mapped !== undefined ? mapped : 35;
          }
          incoming.push({
            name: rawName.slice(0, LIMITS.MAX_NAME_LENGTH),
            age: Math.max(LIMITS.MIN_AGE, Math.min(LIMITS.MAX_AGE, Math.round(age))),
          });
        }
      }
      if (body.replace) {
        state.guests.clear();
      }
      if (state.guests.size + incoming.length > LIMITS.MEMBERS_PER_EVENT) {
        return err(
          409,
          'limit_exceeded',
          `Cannot exceed ${LIMITS.MEMBERS_PER_EVENT} guests per event.`,
        );
      }
      const now = nowIso();
      for (const r of incoming) {
        const gid = redesignMockDb.createId('g');
        state.guests.set(gid, {
          id: gid,
          name: r.name.trim(),
          age: r.age,
          source: 'csv',
          status: 'invited',
          familySide: null,
          vipTier: 0,
          wheelchair: false,
          note: '',
          wantsToSitWith: [],
          phone: null,
          pin: null,
          failedPinAttempts: 0,
          pinLockedUntil: null,
          claimedAt: null,
          clusterId: null,
          clusterJoinedAt: null,
          sponsorId: null,
          createdAt: now,
          updatedAt: now,
        });
      }
      ev.revision += 1;
      return HttpResponse.json({ imported: incoming.length });
    }),

    // Organiser: guest CRUD + tags
    http.get(api('/events/:eventId/guests'), ({ params }) => {
      const state = redesignMockDb.getOrCreate(String(params.eventId));
      if (!state) return err(404, 'not_found', 'Event not found.');
      return HttpResponse.json(
        Array.from(state.guests.values()).map((g) => redesignMockDb.sanitizeGuest(g, true)),
      );
    }),

    http.post(api('/events/:eventId/guests'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as {
        name: string;
        age: number;
        familySide?: FamilySide | null;
        vipTier?: number;
        wheelchair?: boolean;
      };
      const now = nowIso();
      const gid = redesignMockDb.createId('g');
      const created: RedesignGuestRecord = {
        id: gid,
        name: body.name.trim(),
        age: Number(body.age),
        source: 'csv',
        status: 'invited',
        familySide: body.familySide ?? null,
        vipTier: body.vipTier ?? 0,
        wheelchair: Boolean(body.wheelchair),
        note: '',
        wantsToSitWith: [],
        phone: null,
        pin: null,
        failedPinAttempts: 0,
        pinLockedUntil: null,
        claimedAt: null,
        clusterId: null,
        clusterJoinedAt: null,
        sponsorId: null,
        createdAt: now,
        updatedAt: now,
      };
      state.guests.set(gid, created);
      ev.revision += 1;
      return HttpResponse.json(redesignMockDb.sanitizeGuest(created, true), { status: 201 });
    }),

    http.patch(api('/events/:eventId/guests/:guestId'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const guest = state.guests.get(String(params.guestId));
      if (!guest) return err(404, 'not_found', 'Guest not found.');
      const body = (await request.json()) as Partial<{
        name: string;
        age: number;
        familySide: FamilySide | null;
        vipTier: number;
        wheelchair: boolean;
      }>;
      if (body.name !== undefined) guest.name = body.name.trim();
      if (body.age !== undefined) guest.age = Number(body.age);
      if (body.familySide !== undefined) guest.familySide = body.familySide;
      if (body.vipTier !== undefined) guest.vipTier = body.vipTier;
      if (body.wheelchair !== undefined) guest.wheelchair = body.wheelchair;
      guest.updatedAt = nowIso();
      ev.revision += 1;
      return HttpResponse.json(redesignMockDb.sanitizeGuest(guest, true));
    }),

    http.delete(api('/events/:eventId/guests/:guestId'), ({ params }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const guest = state.guests.get(String(params.guestId));
      if (!guest) return err(404, 'not_found', 'Guest not found.');
      leaveClusterInState(state, guest);
      state.guests.delete(guest.id);
      ev.revision += 1;
      return new HttpResponse(null, { status: 204 });
    }),

    // Organiser: replace constraints (keep_apart | feud)
    http.put(api('/events/:eventId/constraints'), async ({ params, request }) => {
      const eventId = String(params.eventId);
      const state = redesignMockDb.getOrCreate(eventId);
      const ev = mockDb.events.get(eventId);
      if (!state || !ev) return err(404, 'not_found', 'Event not found.');
      const body = (await request.json()) as { constraints?: RedesignConstraint[] };
      state.constraints = body.constraints ?? [];
      ev.revision += 1;
      return HttpResponse.json(state.constraints);
    }),
  ];
}
