import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { TableArtwork, VenueFloorPlan, weddingTablePosition, WEDDING_HALL_IMAGE } from './VenueFloorPlan';
import {
  AlertTriangle,
  CheckCircle2,
  HeartHandshake,
  MapPin,
  Search,
  User,
  Users,
  X,
} from 'lucide-react';
import { api, type Event, type Family, type Member, type Plan } from '../../api/client';
import type { ClusterWithMembers, Guest } from '../../types/redesign';

const CLUSTER_COLORS = [
  'bg-rose-100 text-rose-900 border-rose-200',
  'bg-sky-100 text-sky-900 border-sky-200',
  'bg-emerald-100 text-emerald-900 border-emerald-200',
  'bg-amber-100 text-amber-900 border-amber-200',
  'bg-violet-100 text-violet-900 border-violet-200',
  'bg-teal-100 text-teal-900 border-teal-200',
];

interface SeatingMapProps {
  event: Event;
  plan: Plan;
  guests?: Guest[];
  clusters?: ClusterWithMembers[];
  bufferSeats?: number;
}

interface SeatedGuestInfo {
  member: Member;
  familyName: string;
  tentative: boolean;
  clusterId?: string | null;
  clusterName?: string | null;
}

function inferBrideGroomRelation(name: string, familyName: string): string {
  const lowerName = name.toLowerCase();
  const lowerFam = familyName.toLowerCase();
  if (lowerName.includes('(bride)')) return 'Bride';
  if (lowerName.includes('(groom)')) return 'Groom';
  if (lowerName.includes('bride mom')) return "Bride's Mother";
  if (lowerName.includes('bride dad')) return "Bride's Father";
  if (lowerName.includes('groom mom')) return "Groom's Mother";
  if (lowerName.includes('groom dad')) return "Groom's Father";
  if (lowerName.includes('chacha')) return "Groom's Paternal Uncle";
  if (lowerName.includes('mama')) return "Bride's Maternal Uncle / Family";
  if (lowerName.includes('dadi')) return "Groom's Paternal Grandmother";
  if (lowerName.includes('nana')) return "Bride's Maternal Grandfather";
  if (lowerName.includes('cousin')) return 'Cousin / Extended Family';
  if (lowerFam.startsWith('bride')) return `Bride's Side (${familyName.replace(/^bride\s*·\s*/i, '')})`;
  if (lowerFam.startsWith('groom')) return `Groom's Side (${familyName.replace(/^groom\s*·\s*/i, '')})`;
  return `Wedding Guest (${familyName})`;
}

function inferSide(familyName: string): 'bride' | 'groom' | null {
  const lower = familyName.toLowerCase();
  if (lower.startsWith('bride')) return 'bride';
  if (lower.startsWith('groom')) return 'groom';
  return null;
}

function inferPeerRelationship(
  selfMember: Member,
  selfFamily: string,
  peerMember: Member,
  peerFamily: string,
): string {
  if (selfFamily === peerFamily) {
    const s = selfMember.name.toLowerCase();
    const p = peerMember.name.toLowerCase();
    if ((s.includes('(bride)') && p.includes('(groom)')) || (s.includes('(groom)') && p.includes('(bride)'))) {
      return 'Bride & Groom';
    }
    if (p.includes('mom') || p.includes('dad')) return 'Immediate family (Parent)';
    if (p.includes('dadi') || p.includes('nana')) return 'Elder / Grandparent';
    if (p.includes('toddler')) return 'Child in family';
    return 'Same family';
  }
  const sideA = inferSide(selfFamily);
  const sideB = inferSide(peerFamily);
  if (sideA && sideB) {
    return sideA === sideB ? `Same side (${sideA === 'bride' ? "Bride's" : "Groom's"})` : 'Bride & Groom sides';
  }
  return `Other family (${peerFamily})`;
}

export function SeatingMap({
  event,
  plan,
  guests,
  clusters,
  bufferSeats = 0,
}: SeatingMapProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedTableId, setSelectedTableId] = useState<string>(
    () => event.tables[0]?.id ?? '',
  );
  const [selectedMemberId, setSelectedMemberId] = useState<string | null>(null);

  const clusterLookup = useMemo(() => {
    const map = new Map<string, { name: string; colorClass: string }>();
    (clusters ?? []).forEach((c, idx) => {
      map.set(c.id, {
        name: c.name,
        colorClass: CLUSTER_COLORS[idx % CLUSTER_COLORS.length]!,
      });
    });
    return map;
  }, [clusters]);

  const memberLookup = useMemo(() => {
    const map = new Map<
      string,
      {
        member: Member;
        family: Family;
        familyName: string;
        clusterId?: string | null;
        clusterName?: string | null;
      }
    >();
    if (guests) {
      for (const g of guests) {
        const cl = g.clusterId ? clusterLookup.get(g.clusterId) : undefined;
        const syntheticMember: Member = {
          id: g.id,
          name: g.name,
          age: g.age,
          gender: 'other',
          wheelchair: g.wheelchair,
          uncertain: g.status === 'pending',
        };
        const syntheticFamily: Family = {
          id: g.clusterId ?? g.id,
          name: cl?.name ?? (g.familySide ? `${g.familySide} side` : 'Individual'),
          members: [syntheticMember],
        };
        map.set(g.id, {
          member: syntheticMember,
          family: syntheticFamily,
          familyName: cl?.name ?? 'Individual',
          clusterId: g.clusterId,
          clusterName: cl?.name ?? null,
        });
      }
    }
    for (const fam of event.families) {
      for (const m of fam.members) {
        if (!map.has(m.id)) {
          map.set(m.id, { member: m, family: fam, familyName: fam.name });
        }
      }
    }
    return map;
  }, [event.families, guests, clusterLookup]);

  const guestsByTable = useMemo(() => {
    const map = new Map<string, SeatedGuestInfo[]>();
    for (const t of event.tables) {
      map.set(t.id, []);
    }
    for (const a of plan.assignments) {
      const info = memberLookup.get(a.memberId);
      const bucket = map.get(a.tableId);
      if (info && bucket) {
        bucket.push({
          member: info.member,
          familyName: info.familyName,
          tentative: a.tentative,
          clusterId: info.clusterId,
          clusterName: info.clusterName,
        });
      }
    }
    return map;
  }, [event.tables, plan.assignments, memberLookup]);

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const matchingTableIds = useMemo(() => {
    if (!normalizedQuery) return new Set<string>();
    const matches = new Set<string>();
    for (const t of event.tables) {
      if (t.label.toLowerCase().includes(normalizedQuery)) {
        matches.add(t.id);
        continue;
      }
      const seated = guestsByTable.get(t.id) ?? [];
      if (
        seated.some(
          (g) =>
            g.member.name.toLowerCase().includes(normalizedQuery) ||
            g.familyName.toLowerCase().includes(normalizedQuery),
        )
      ) {
        matches.add(t.id);
      }
    }
    return matches;
  }, [event.tables, guestsByTable, normalizedQuery]);

  const activeTableId = useMemo(() => {
    if (normalizedQuery && matchingTableIds.size > 0 && !matchingTableIds.has(selectedTableId)) {
      return Array.from(matchingTableIds)[0]!;
    }
    if (event.tables.some((t) => t.id === selectedTableId)) {
      return selectedTableId;
    }
    return event.tables[0]?.id ?? '';
  }, [event.tables, selectedTableId, normalizedQuery, matchingTableIds]);

  const keepApartMap = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const c of event.constraints) {
      if (c.type === 'keep_apart' && c.memberIds.length === 2) {
        const [a, b] = c.memberIds as [string, string];
        const nameA = memberLookup.get(a)?.member.name ?? a;
        const nameB = memberLookup.get(b)?.member.name ?? b;
        map.set(a, [...(map.get(a) ?? []), nameB]);
        map.set(b, [...(map.get(b) ?? []), nameA]);
      }
    }
    return map;
  }, [event.constraints, memberLookup]);

  const blueprint = useQuery({
    queryKey: ['blueprintUrl', event.id, event.blueprint?.key],
    queryFn: () => api.getBlueprintUrl(event.id),
    enabled: Boolean(event.blueprint),
  });

  const activeTable = event.tables.find((t) => t.id === activeTableId);
  const activeGuests = activeTable ? guestsByTable.get(activeTable.id) ?? [] : [];
  const clusterSplits =
    (plan.stats as { clusterSplits?: string[] }).clusterSplits ?? [];
  const bufferPerTable =
    bufferSeats > 0 && event.tables.length > 0
      ? Math.max(1, Math.round(bufferSeats / event.tables.length))
      : 0;

  return (
    <section
      aria-label="Seating map"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs space-y-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-burgundy-700">
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              Seating Map
            </span>
            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
              v{plan.version} · {plan.stats.status}
            </span>
            <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-medium tabular-nums text-stone-700">
              {plan.assignments.length} seated · {plan.stats.solveMs} ms
            </span>
          </div>
          <p className="mt-1 text-xs text-stone-600">{plan.stats.notes}</p>
        </div>

        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
            aria-hidden="true"
          />
          <input
            type="search"
            aria-label="Search guest, family, or table on map"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search guest, family, or table…"
            className="w-full rounded-xl border border-stone-300 bg-white py-2 pl-9 pr-3 text-sm text-stone-900 focus:border-burgundy-700"
          />
        </div>
      </div>

      {clusterSplits.length > 0 && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <p className="font-semibold">
              {clusterSplits.length} group(s) split across neighbouring tables
            </p>
            <p className="mt-0.5 text-amber-900">
              {clusterSplits
                .map((cid) => clusterLookup.get(cid)?.name ?? cid)
                .join(', ')}
            </p>
          </div>
        </div>
      )}

      {plan.unseated.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <p className="font-semibold">
              {plan.unseated.length} guest(s) could not be seated under the current seating rules
            </p>
            <ul className="mt-1 list-disc pl-4 text-amber-900">
              {plan.unseated.map((id) => (
                <li key={id}>
                  {memberLookup.get(id)?.member.name ?? id} —{' '}
                  {plan.unseatedReasons?.[id] ?? 'Reason unavailable for this older plan. Regenerate to review.'}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-9">
          <div className="rounded-2xl border border-stone-200 bg-ivory p-3 sm:p-4">
            {event.blueprint ? (
              <div className="relative overflow-hidden rounded-xl">
                <img src={blueprint.data?.url ?? WEDDING_HALL_IMAGE} alt="Hall floor plan" className="block h-auto w-full" />
                {event.tables.map((table, index) => {
                  const pos = table.position ?? weddingTablePosition(index, event.tables.length);
                  return (
                    <button key={table.id} type="button" onClick={() => setSelectedTableId(table.id)}
                      aria-label={table.label} title={table.label}
                      style={{ left: `${pos.x * 100}%`, top: `${pos.y * 100}%` }}
                      className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full px-2 py-1 text-xs font-bold text-white shadow ${table.id === activeTableId ? 'bg-rose-700 ring-2 ring-rose-200' : 'bg-emerald-800'}`}>
                      {index + 1}
                    </button>
                  );
                })}
              </div>
            ) : (
              <VenueFloorPlan>
                {event.tables.map((table, index) => {
                  const pos = table.position ?? weddingTablePosition(index, event.tables.length);
                  const selected = table.id === activeTableId;
                  const match = matchingTableIds.has(table.id);
                  const seated = guestsByTable.get(table.id) ?? [];
                  return (
                    <button key={table.id} type="button" onClick={() => setSelectedTableId(table.id)}
                      aria-label={`${table.label} (${seated.length}/${table.seats})`}
                      title={`${table.label} (${seated.length}/${table.seats} seated)`}
                      style={{ left: `${pos.x * 100}%`, top: `${pos.y * 100}%`, width: `${Math.min(6, 24 / Math.max(4, Math.ceil(event.tables.length / 6)))}%` }}
                      className={`absolute aspect-square -translate-x-1/2 -translate-y-1/2 rounded-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-burgundy-700 ${match && !selected ? 'ring-2 ring-emerald-600' : ''}`}>
                      <TableArtwork label={String(index + 1)} selected={selected} tags={table.tags} />
                    </button>
                  );
                })}
              </VenueFloorPlan>
            )}
            <div className="mt-3 flex flex-wrap gap-3 text-[11px] text-stone-600">
              <span>● <span className="text-rose-700">Selected</span></span>
              <span>● Table</span>
              <span className="text-amber-700">● Warm</span>
              <span className="text-sky-700">● Accessible</span>
              <span>Select a table to view its guests</span>
            </div>
          </div>
        </div>

        <div className="lg:col-span-3">
          {activeTable ? (
            <div className="rounded-2xl border border-stone-200 bg-ivory p-4 space-y-3">
              <div className="flex items-center justify-between gap-2 border-b border-stone-200 pb-3">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <h3 className="text-base font-bold text-stone-900">{activeTable.label}</h3>
                    {activeTable.tags.includes('accessible') && (
                      <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-semibold text-sky-900">
                        Accessible
                      </span>
                    )}
                    {activeTable.tags.includes('warm') && (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                        Warm
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-stone-600">
                    {activeGuests.length} of {activeTable.seats} seats filled
                    {bufferPerTable > 0 ? ` · ~${bufferPerTable} buffer seat(s)` : ''}
                  </p>
                </div>
                <Users className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
              </div>

              {activeGuests.length === 0 ? (
                <p className="py-4 text-center text-xs text-stone-500">
                  No guests assigned to this table.
                </p>
              ) : (
                <ul className="space-y-2 max-h-96 overflow-y-auto pr-1">
                  {activeGuests.map(({ member, familyName, tentative, clusterId, clusterName }) => {
                    const clusterMeta = clusterId ? clusterLookup.get(clusterId) : undefined;
                    const isSearchMatch =
                      normalizedQuery.length > 0 &&
                      (member.name.toLowerCase().includes(normalizedQuery) ||
                        familyName.toLowerCase().includes(normalizedQuery));

                    const sameFamilyPeers = activeGuests.filter(
                      (g) => g.familyName === familyName && g.member.id !== member.id,
                    );
                    const otherPeersCount = activeGuests.length - 1 - sameFamilyPeers.length;
                    const keptApartFrom = keepApartMap.get(member.id) ?? [];

                    const reasons: string[] = [];
                    if (member.age < 10) {
                      const familyId = memberLookup.get(member.id)?.family.id;
                      const accompanying = activeGuests.find((g) =>
                        g.member.gender === 'female' && g.member.age > 20 &&
                        memberLookup.get(g.member.id)?.family.id === familyId,
                      );
                      reasons.push(accompanying ? `With ${accompanying.member.name} from the same family` : 'Child accompaniment needs review');
                    }
                    if (member.wheelchair) {
                      reasons.push(
                        activeTable.tags.includes('accessible')
                          ? 'Wheelchair → Accessible table'
                          : 'Wheelchair · accessible table required',
                      );
                    }
                    if (member.age >= 60) {
                      reasons.push(
                        activeTable.tags.includes('warm')
                          ? 'Senior (60+) → Warm table'
                          : member.wheelchair && activeTable.tags.includes('accessible')
                            ? 'Senior (60+) · accessible table, warmth unavailable'
                            : 'Senior (60+) · warm table required',
                      );
                    }
                    if (sameFamilyPeers.length > 0) {
                      reasons.push(
                        `Grouped with ${sameFamilyPeers.length} from ${familyName}`,
                      );
                    }
                    if (keptApartFrom.length > 0) {
                      reasons.push(`Kept apart from ${keptApartFrom.join(', ')}`);
                    }
                    if (reasons.length === 0) {
                      reasons.push('Optimal capacity fit');
                    }

                    const relationshipText =
                      sameFamilyPeers.length > 0 && otherPeersCount > 0
                        ? `Shares table with ${sameFamilyPeers.length} family member(s) & ${otherPeersCount} other guest(s)`
                        : sameFamilyPeers.length > 0
                          ? `Shares table with ${sameFamilyPeers.length} family member(s) (${sameFamilyPeers
                              .slice(0, 2)
                              .map((p) => p.member.name)
                              .join(', ')}${sameFamilyPeers.length > 2 ? ', …' : ''})`
                          : otherPeersCount > 0
                            ? `Shares table with ${otherPeersCount} guest(s) from other families`
                            : 'Seated alone at this table';

                    return (
                      <li
                        key={member.id}
                        className={`rounded-xl border px-3 py-2.5 text-xs space-y-1.5 ${
                          isSearchMatch
                            ? 'border-emerald-400 bg-emerald-50'
                            : 'border-stone-200 bg-white'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <button
                              type="button"
                              onClick={() =>
                                setSelectedMemberId((prev) =>
                                  prev === member.id ? null : member.id,
                                )
                              }
                              className="text-left font-semibold text-stone-900 truncate hover:text-burgundy-700 hover:underline"
                            >
                              {member.name}
                              {isSearchMatch && (
                                <CheckCircle2
                                  className="ml-1.5 inline h-3.5 w-3.5 text-emerald-700"
                                  aria-hidden="true"
                                />
                              )}
                            </button>
                            <p className="text-[11px] text-stone-500 truncate">
                              {familyName} · Age {member.age}
                            </p>
                          </div>

                          <div className="flex flex-wrap justify-end gap-1">
                            {clusterName && (
                              <span
                                className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                                  clusterMeta?.colorClass ?? 'bg-stone-100 text-stone-800 border-stone-200'
                                }`}
                              >
                                {clusterName}
                              </span>
                            )}
                            {member.wheelchair && (
                              <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-medium text-sky-900">
                                Wheelchair
                              </span>
                            )}
                            {tentative && (
                              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-900">
                                Uncertain
                              </span>
                            )}
                          </div>
                        </div>

                        <p className="text-[11px] text-stone-600">{relationshipText}</p>
                        <p className="text-[11px] font-medium text-burgundy-800">
                          Why here: {reasons.join(' · ')}
                        </p>

                        {selectedMemberId === member.id && (() => {
                          const lookup = memberLookup.get(member.id);
                          const famMembers = lookup?.family.members ?? [];
                          const tablemates = activeGuests.filter(
                            (g) => g.member.id !== member.id,
                          );
                          const relation = inferBrideGroomRelation(member.name, familyName);

                          return (
                            <div
                              role="region"
                              aria-label={`Mini profile for ${member.name}`}
                              className="mt-2 rounded-lg border border-burgundy-200 bg-ivory/70 p-2.5 text-[11px] space-y-1.5"
                            >
                              <div className="flex items-center justify-between gap-2 border-b border-stone-200/80 pb-1.5">
                                <span className="inline-flex items-center gap-1.5 font-semibold text-stone-900">
                                  <User className="h-3 w-3 text-burgundy-700" aria-hidden="true" />
                                  Mini Profile
                                </span>
                                <button
                                  type="button"
                                  onClick={() => setSelectedMemberId(null)}
                                  aria-label="Close mini profile"
                                  className="rounded p-0.5 text-stone-400 hover:bg-stone-200/60 hover:text-stone-700"
                                >
                                  <X className="h-3 w-3" aria-hidden="true" />
                                </button>
                              </div>

                              <p className="flex items-center gap-1.5 text-stone-700">
                                <HeartHandshake className="h-3 w-3 shrink-0 text-burgundy-700" aria-hidden="true" />
                                <span>
                                  <strong className="text-stone-900">Bride/Groom:</strong> {relation}
                                </span>
                              </p>

                              <p className="text-stone-700">
                                <strong className="text-stone-900">Family ({famMembers.length}):</strong>{' '}
                                {famMembers.slice(0, 6).map((fm) => fm.name).join(', ')}
                                {famMembers.length > 6 ? ` +${famMembers.length - 6} more` : ''}
                              </p>

                              <div className="text-stone-700">
                                <strong className="text-stone-900">
                                  Relationships at {activeTable.label} ({tablemates.length}):
                                </strong>
                                {tablemates.length > 0 ? (
                                  <ul className="mt-1 space-y-1 max-h-24 overflow-y-auto pr-1">
                                    {tablemates.map((tm) => (
                                      <li
                                        key={tm.member.id}
                                        className="flex items-center justify-between gap-2 rounded bg-white px-2 py-0.5 text-[10px]"
                                      >
                                        <span className="font-medium text-stone-800 truncate">
                                          {tm.member.name}
                                        </span>
                                        <span className="shrink-0 rounded-full bg-burgundy-50 px-1.5 py-0.5 font-medium text-burgundy-800">
                                          {inferPeerRelationship(
                                            member,
                                            familyName,
                                            tm.member,
                                            tm.familyName,
                                          )}
                                        </span>
                                      </li>
                                    ))}
                                  </ul>
                                ) : (
                                  <span> Seated alone</span>
                                )}
                              </div>

                              <div className="flex flex-wrap gap-1 pt-0.5">
                                <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-medium text-stone-700 border border-stone-200">
                                  RSVP: {tentative ? 'Uncertain' : 'Confirmed'}
                                </span>
                                {member.wheelchair && (
                                  <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[10px] font-medium text-sky-900">
                                    Wheelchair / Step-free
                                  </span>
                                )}
                                {member.age >= 60 && (
                                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-900">
                                    Senior (60+) · Warmth preferred
                                  </span>
                                )}
                                {keptApartFrom.length > 0 && (
                                  <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-medium text-rose-900">
                                    Kept apart: {keptApartFrom.join(', ')}
                                  </span>
                                )}
                              </div>
                            </div>
                          );
                        })()}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}
