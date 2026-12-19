import { LIMITS } from '../config/env';
import type {
  Cluster,
  ClusterWithMembers,
  Dispute,
  EventPhase,
  ExtendedEventSettings,
  Guest,
  Invite,
  RedesignConstraint,
  RedesignPublicOverview,
} from '../types/redesign';
import { mockDb } from './db';

export interface RedesignGuestRecord extends Guest {
  pin: string | null;
  failedPinAttempts: number;
  pinLockedUntil: string | null;
}

export interface RedesignEventState {
  settings: ExtendedEventSettings;
  guests: Map<string, RedesignGuestRecord>;
  clusters: Map<string, Cluster>;
  invites: Map<string, Invite>;
  disputes: Map<string, Dispute>;
  constraints: RedesignConstraint[];
  latestPlan: {
    id: string;
    eventId: string;
    version: number;
    basedOnRevision: number;
    stale: boolean;
    assignments: Array<{ memberId: string; tableId: string; tentative: boolean }>;
    unseated: string[];
    unseatedReasons?: Record<string, string>;
    stats: {
      status: 'optimal' | 'feasible' | 'infeasible';
      objective: number;
      solveMs: number;
      notes: string;
      clusterSplits?: string[];
    };
  } | null;
  publishedPlan: {
    id: string;
    eventId: string;
    version: number;
    basedOnRevision: number;
    stale: boolean;
    assignments: Array<{ memberId: string; tableId: string; tentative: boolean }>;
    unseated: string[];
    unseatedReasons?: Record<string, string>;
    stats: {
      status: 'optimal' | 'feasible' | 'infeasible';
      objective: number;
      solveMs: number;
      notes: string;
      clusterSplits?: string[];
    };
  } | null;
}

const TOKEN_PREFIX = 'mock_gt_';

function nowIso(): string {
  return new Date().toISOString();
}

function makeHexId(prefix: string): string {
  const hex = Math.random().toString(16).slice(2, 10).padEnd(8, '0');
  return `${prefix}_${hex}`;
}

function makePin(): string {
  return String(1000 + Math.floor(Math.random() * 9000));
}

export function encodeMockGuestToken(eventId: string, guestId: string): string {
  return `${TOKEN_PREFIX}${eventId}:${guestId}`;
}

export function decodeMockGuestToken(
  token: string | null,
): { eventId: string; guestId: string } | null {
  if (!token || !token.startsWith(TOKEN_PREFIX)) return null;
  const rest = token.slice(TOKEN_PREFIX.length);
  const idx = rest.indexOf(':');
  if (idx <= 0) return null;
  return { eventId: rest.slice(0, idx), guestId: rest.slice(idx + 1) };
}

class RedesignMockStore {
  private states = new Map<string, RedesignEventState>();

  getOrCreate(eventId: string): RedesignEventState | null {
    const existing = this.states.get(eventId);
    if (existing) return existing;

    const baseEvent = mockDb.events.get(eventId);
    if (!baseEvent) return null;

    const now = nowIso();
    const guests = new Map<string, RedesignGuestRecord>();
    const clusters = new Map<string, Cluster>();

    // Seed from existing families if present so sample events work immediately
    for (const fam of baseEvent.families) {
      for (const m of fam.members) {
        const gid = m.id.startsWith('g_') ? m.id : `g_${m.id.replace(/^m_/, '')}`;
        guests.set(gid, {
          id: gid,
          name: m.name,
          age: m.age,
          source: 'csv',
          status: 'invited',
          familySide: null,
          vipTier: 0,
          wheelchair: m.wheelchair,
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
    }

    // Ensure at least a small directory exists for empty demo events
    if (guests.size === 0) {
      const sampleGuests: Array<{ name: string; age: number; claimed?: boolean }> = [
        { name: 'Aarav Sharma', age: 32, claimed: true },
        { name: 'Nani Devi', age: 76 },
        { name: 'Rohan Verma', age: 29, claimed: true },
        { name: 'Meera Kapoor', age: 28 },
        { name: 'Kabir Malhotra', age: 35 },
      ];
      for (const s of sampleGuests) {
        const gid = makeHexId('g');
        guests.set(gid, {
          id: gid,
          name: s.name,
          age: s.age,
          source: 'csv',
          status: 'invited',
          familySide: null,
          vipTier: 0,
          wheelchair: false,
          note: '',
          wantsToSitWith: [],
          phone: s.claimed ? '+919876543210' : null,
          pin: s.claimed ? '1234' : null,
          failedPinAttempts: 0,
          pinLockedUntil: null,
          claimedAt: s.claimed ? now : null,
          clusterId: null,
          clusterJoinedAt: null,
          sponsorId: null,
          createdAt: now,
          updatedAt: now,
        });
      }
    }

    const futureDeadline = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString();
    const state: RedesignEventState = {
      settings: {
        expectedGuests: baseEvent.settings.expectedGuests ?? null,
        defaultSeatsPerTable: baseEvent.settings.defaultSeatsPerTable,
        bufferSeats: LIMITS.DEFAULT_BUFFER_SEATS,
        sponsorLimit: LIMITS.DEFAULT_SPONSOR_LIMIT,
        maxClusterSize: LIMITS.DEFAULT_MAX_CLUSTER_SIZE,
        deadline: futureDeadline,
        phase: 'collecting',
      },
      guests,
      clusters,
      invites: new Map(),
      disputes: new Map(),
      constraints: baseEvent.constraints
        .filter((c) => c.memberIds.length === 2)
        .map((c) => ({
          id: c.id,
          type: 'keep_apart' as const,
          memberIds: [c.memberIds[0]!, c.memberIds[1]!] as [string, string],
        })),
      latestPlan: null,
      publishedPlan: null,
    };
    this.states.set(eventId, state);
    return state;
  }

  effectivePhase(state: RedesignEventState, now = new Date()): EventPhase {
    if (
      state.settings.phase === 'collecting' &&
      state.settings.deadline &&
      now >= new Date(state.settings.deadline)
    ) {
      return 'frozen';
    }
    return state.settings.phase;
  }

  buildOverview(eventId: string, state: RedesignEventState): RedesignPublicOverview {
    const base = mockDb.events.get(eventId)!;
    const directory = Array.from(state.guests.values())
      .filter((g) => g.status === 'invited' || g.status === 'approved')
      .map((g) => ({
        guestId: g.id,
        name: g.name,
        age: g.age,
        claimed: Boolean(g.claimedAt),
        inCluster: Boolean(g.clusterId),
      }));

    const maxTableSeats = base.tables.length
      ? Math.max(...base.tables.map((t) => t.seats))
      : state.settings.defaultSeatsPerTable;

    return {
      eventId,
      eventName: base.name,
      eventDate: base.date ?? null,
      phase: this.effectivePhase(state),
      deadline: state.settings.deadline,
      sponsorLimit: state.settings.sponsorLimit,
      maxClusterSize: state.settings.maxClusterSize,
      maxTableSeats,
      blueprintUrl: null,
      directory,
    };
  }

  buildClusterWithMembers(state: RedesignEventState, clusterId: string): ClusterWithMembers | null {
    const cluster = state.clusters.get(clusterId);
    if (!cluster) return null;
    const members = Array.from(state.guests.values())
      .filter((g) => g.clusterId === clusterId)
      .map((g) => ({
        id: g.id,
        name: g.name,
        age: g.age,
        wheelchair: g.wheelchair,
        claimed: Boolean(g.claimedAt),
      }));
    return { ...cluster, members };
  }

  buildMockPlan(
    eventId: string,
    state: RedesignEventState,
    options?: {
      pinnedAssignments?: Map<string, string>;
      version?: number;
    },
  ): NonNullable<RedesignEventState['latestPlan']> {
    const ev = mockDb.events.get(eventId)!;
    const tables = ev.tables;
    const remainingSeats = new Map<string, number>();
    for (const t of tables) {
      remainingSeats.set(t.id, t.seats);
    }

    const assignments: Array<{ memberId: string; tableId: string; tentative: boolean }> = [];
    const assignedGuests = new Set<string>();
    const unseated: string[] = [];
    const unseatedReasons: Record<string, string> = {};

    const seatable = Array.from(state.guests.values()).filter((g) => g.status !== 'rejected');

    // 1. Respect pinnedAssignments (for constrained re-solve)
    if (options?.pinnedAssignments) {
      for (const g of seatable) {
        const pinnedTable = options.pinnedAssignments.get(g.id);
        if (pinnedTable && (remainingSeats.get(pinnedTable) ?? 0) > 0) {
          assignments.push({
            memberId: g.id,
            tableId: pinnedTable,
            tentative: g.status === 'pending',
          });
          assignedGuests.add(g.id);
          remainingSeats.set(pinnedTable, (remainingSeats.get(pinnedTable) ?? 0) - 1);
        }
      }
    }

    // 2. Group remaining guests by cluster (normal priority before pending)
    const normalGuests = seatable.filter((g) => !assignedGuests.has(g.id) && g.status !== 'pending');
    const pendingGuests = seatable.filter((g) => !assignedGuests.has(g.id) && g.status === 'pending');

    const groupIntoUnits = (list: RedesignGuestRecord[]) => {
      const units: Array<{ clusterId: string | null; members: RedesignGuestRecord[] }> = [];
      const byCluster = new Map<string, RedesignGuestRecord[]>();
      for (const g of list) {
        if (g.clusterId) {
          const arr = byCluster.get(g.clusterId) ?? [];
          arr.push(g);
          byCluster.set(g.clusterId, arr);
        } else {
          units.push({ clusterId: null, members: [g] });
        }
      }
      for (const [cid, members] of byCluster.entries()) {
        units.unshift({ clusterId: cid, members });
      }
      return units;
    };

    const assignUnit = (unit: { clusterId: string | null; members: RedesignGuestRecord[] }) => {
      const cluster = unit.clusterId ? state.clusters.get(unit.clusterId) : undefined;
      const needsWheelchair =
        Boolean(cluster?.needs.wheelchair) || unit.members.some((m) => m.wheelchair);
      const needsElders =
        Boolean(cluster?.needs.elders) || unit.members.some((m) => m.age >= 60);

      const candidateTables = [...tables].sort((a, b) => {
        if (cluster?.pinnedTableId === a.id) return -1;
        if (cluster?.pinnedTableId === b.id) return 1;
        const score = (t: typeof a) =>
          (needsWheelchair && t.tags.includes('accessible') ? 10 : 0) +
          (needsElders && t.tags.includes('warm') ? 5 : 0) +
          ((remainingSeats.get(t.id) ?? 0) >= unit.members.length ? 3 : 0);
        return score(b) - score(a);
      });

      const wholeFit = candidateTables.find(
        (t) => (remainingSeats.get(t.id) ?? 0) >= unit.members.length,
      );
      if (wholeFit) {
        for (const m of unit.members) {
          assignments.push({
            memberId: m.id,
            tableId: wholeFit.id,
            tentative: m.status === 'pending',
          });
          assignedGuests.add(m.id);
        }
        remainingSeats.set(wholeFit.id, (remainingSeats.get(wholeFit.id) ?? 0) - unit.members.length);
        return;
      }

      // Split across tables if no single table fits
      for (const m of unit.members) {
        const spot = candidateTables.find((t) => (remainingSeats.get(t.id) ?? 0) > 0);
        if (spot) {
          assignments.push({
            memberId: m.id,
            tableId: spot.id,
            tentative: m.status === 'pending',
          });
          assignedGuests.add(m.id);
          remainingSeats.set(spot.id, (remainingSeats.get(spot.id) ?? 0) - 1);
        } else {
          unseated.push(m.id);
          unseatedReasons[m.id] =
            m.status === 'pending'
              ? 'No buffer or spare seats remaining for pending request'
              : 'No remaining table capacity';
        }
      }
    };

    for (const unit of groupIntoUnits(normalGuests)) {
      assignUnit(unit);
    }
    for (const unit of groupIntoUnits(pendingGuests)) {
      assignUnit(unit);
    }

    // Detect split clusters
    const clusterTables = new Map<string, Set<string>>();
    for (const a of assignments) {
      const g = state.guests.get(a.memberId);
      if (g?.clusterId) {
        const set = clusterTables.get(g.clusterId) ?? new Set<string>();
        set.add(a.tableId);
        clusterTables.set(g.clusterId, set);
      }
    }
    const clusterSplits = Array.from(clusterTables.entries())
      .filter(([, tbls]) => tbls.size > 1)
      .map(([cid]) => cid);

    return {
      id: this.createId('p'),
      eventId,
      version: options?.version ?? (state.latestPlan?.version ?? 0) + 1,
      basedOnRevision: ev.revision,
      stale: false,
      assignments,
      unseated,
      unseatedReasons,
      stats: {
        status: unseated.length > 0 ? 'infeasible' : 'optimal',
        objective: 0,
        solveMs: 38,
        notes:
          unseated.length > 0
            ? `Seated ${assignments.length} guest(s); ${unseated.length} unseated.`
            : `Seated all ${assignments.length} guest(s) across ${tables.length} table(s).`,
        clusterSplits,
      },
    };
  }

  sanitizeGuest(g: RedesignGuestRecord, includePhone = false): Guest {
    const {
      pin: _pin,
      failedPinAttempts: _f,
      pinLockedUntil: _l,
      phone,
      ...rest
    } = g;
    return includePhone ? { ...rest, phone } : rest;
  }

  createId(prefix: string): string {
    return makeHexId(prefix);
  }

  createPin(): string {
    return makePin();
  }

  reset(): void {
    this.states.clear();
  }
}

export const redesignMockDb = new RedesignMockStore();
