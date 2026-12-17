import type { Event, Plan } from '../api/client';
import { generateId } from '../utils/ids';

interface SolverGuest {
  memberId: string;
  familyId: string;
  age: number;
  uncertain: boolean;
  wheelchair: boolean;
}

interface SolverTable {
  id: string;
  seats: number;
  tags: Set<'warm' | 'accessible'>;
  seated: SolverGuest[];
}

export function solveEventPlan(event: Event, version = 1): Plan {
  const started = performance.now();
  const seniorAge = 60;

  const familyGroups: SolverGuest[][] = event.families
    .map((fam) =>
      fam.members.map((m) => ({
        memberId: m.id,
        familyId: fam.id,
        age: m.age,
        uncertain: m.uncertain,
        wheelchair: m.wheelchair,
      })),
    )
    .filter((grp) => grp.length > 0);

  const tables: SolverTable[] = event.tables.map((t) => ({
    id: t.id,
    seats: t.seats,
    tags: new Set(t.tags),
    seated: [],
  }));

  const conflicts = new Map<string, Set<string>>();
  for (const c of event.constraints) {
    if (c.type === 'keep_apart' && c.memberIds.length === 2) {
      const [a, b] = c.memberIds as [string, string];
      if (!conflicts.has(a)) conflicts.set(a, new Set());
      if (!conflicts.has(b)) conflicts.set(b, new Set());
      conflicts.get(a)!.add(b);
      conflicts.get(b)!.add(a);
    }
  }

  familyGroups.sort((a, b) => {
    const wcDiff = b.filter((g) => g.wheelchair).length - a.filter((g) => g.wheelchair).length;
    if (wcDiff !== 0) return wcDiff;
    const srDiff =
      b.filter((g) => g.age >= seniorAge).length - a.filter((g) => g.age >= seniorAge).length;
    if (srDiff !== 0) return srDiff;
    return b.length - a.length;
  });

  const scoreTable = (table: SolverTable, guests: SolverGuest[]): number => {
    let score = 0;
    const seatedIds = new Set(table.seated.map((s) => s.memberId));
    for (const g of guests) {
      const conflictSet = conflicts.get(g.memberId);
      if (conflictSet) {
        for (const sid of seatedIds) {
          if (conflictSet.has(sid)) score -= 10_000;
        }
      }
      if (g.wheelchair) score += table.tags.has('accessible') ? 500 : -200;
      if (g.age >= seniorAge) score += table.tags.has('warm') ? 200 : -50;
    }
    const sameFam = table.seated.filter((s) => s.familyId === guests[0]!.familyId).length;
    score += sameFam * 100;
    return score - (table.seats - table.seated.length - guests.length);
  };

  const unseated: string[] = [];
  let penalty = 0;

  for (const grp of familyGroups) {
    const fitting = tables.filter((t) => t.seats - t.seated.length >= grp.length);
    if (fitting.length > 0) {
      let best = fitting[0]!;
      let bestScore = scoreTable(best, grp);
      for (let i = 1; i < fitting.length; i += 1) {
        const s = scoreTable(fitting[i]!, grp);
        if (s > bestScore) {
          best = fitting[i]!;
          bestScore = s;
        }
      }
      best.seated.push(...grp);
    } else {
      for (const g of grp) {
        const avail = tables.filter((t) => t.seats - t.seated.length >= 1);
        if (avail.length === 0) {
          unseated.push(g.memberId);
          penalty += 10_000;
          continue;
        }
        let best = avail[0]!;
        let bestScore = scoreTable(best, [g]);
        for (let i = 1; i < avail.length; i += 1) {
          const s = scoreTable(avail[i]!, [g]);
          if (s > bestScore) {
            best = avail[i]!;
            bestScore = s;
          }
        }
        best.seated.push(g);
      }
    }
  }

  const assignments: Plan['assignments'] = [];
  for (const table of tables) {
    for (const g of table.seated) {
      if (g.wheelchair && !table.tags.has('accessible')) penalty += 500;
      if (g.age >= seniorAge && !table.tags.has('warm')) penalty += 100;
      assignments.push({
        memberId: g.memberId,
        tableId: table.id,
        tentative: g.uncertain,
      });
    }
  }

  const solveMs = maxOneMs(performance.now() - started);
  const status: Plan['stats']['status'] =
    unseated.length === 0 && penalty === 0
      ? 'optimal'
      : unseated.length === 0
        ? 'feasible'
        : 'infeasible';

  return {
    id: generateId('p'),
    eventId: event.id,
    version,
    basedOnRevision: event.revision,
    stale: false,
    assignments,
    unseated,
    stats: {
      status,
      objective: Math.round(penalty * 100) / 100,
      solveMs,
      notes: `Seated ${assignments.length} guest(s) across ${tables.length} table(s).${
        unseated.length > 0 ? ` ${unseated.length} unseated.` : ''
      }`,
    },
  };
}

function maxOneMs(elapsed: number): number {
  return Math.max(1, Math.round(elapsed));
}
