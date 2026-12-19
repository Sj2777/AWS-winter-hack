import { useState } from 'react';
import { Lock, Pin, Unlock, Users } from 'lucide-react';
import { redesignOrganiserApi, type Table } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { ClusterWithMembers } from '../../types/redesign';
import { useToast } from '../ui/toastContext';

interface ClustersPanelProps {
  eventId: string;
  clusters: ClusterWithMembers[];
  tables: Table[];
  onUpdated: () => Promise<void> | void;
}

export function ClustersPanel({ eventId, clusters, tables, onUpdated }: ClustersPanelProps) {
  const { showToast } = useToast();
  const [busyId, setBusyId] = useState<string | null>(null);

  const patch = async (
    clusterId: string,
    body: { closed?: boolean; pinnedTableId?: string | null },
  ) => {
    setBusyId(clusterId);
    try {
      await redesignOrganiserApi.patchCluster(eventId, clusterId, body);
      await onUpdated();
    } catch (err) {
      showToast({
        title: 'Could not update group',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      aria-labelledby="clusters-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex items-center gap-2">
        <Users className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
        <h2 id="clusters-heading" className="text-base font-semibold text-stone-900">
          Seating groups ({clusters.length})
        </h2>
      </div>

      {clusters.length === 0 ? (
        <p className="mt-3 rounded-xl bg-ivory p-4 text-sm text-stone-600">
          No seating groups formed yet.
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {clusters.map((c) => {
            const activeNeeds = [
              c.needs.wheelchair ? 'Wheelchair' : null,
              c.needs.elders ? 'Elders' : null,
              c.needs.kids ? 'Kids' : null,
            ].filter(Boolean);
            return (
              <li
                key={c.id}
                className="rounded-2xl border border-stone-200 bg-ivory p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-bold text-stone-900">{c.name}</p>
                      {c.closed && (
                        <span className="rounded-full bg-stone-200 px-2 py-0.5 text-[10px] font-semibold text-stone-800">
                          Closed
                        </span>
                      )}
                      {c.pinnedTableId && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-burgundy-100 px-2 py-0.5 text-[10px] font-semibold text-burgundy-900">
                          <Pin className="h-2.5 w-2.5" aria-hidden="true" />
                          Pinned
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-xs text-stone-600">
                      {c.members.length} member(s): {c.members.map((m) => m.name).join(', ')}
                    </p>
                    {activeNeeds.length > 0 && (
                      <p className="mt-1 text-[11px] font-medium text-sky-900">
                        Needs: {activeNeeds.join(', ')}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label={`Pin table for ${c.name}`}
                      disabled={busyId === c.id}
                      value={c.pinnedTableId ?? ''}
                      onChange={(e) =>
                        void patch(c.id, { pinnedTableId: e.target.value || null })
                      }
                      className="rounded-xl border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-stone-900"
                    >
                      <option value="">No pinned table</option>
                      {tables.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.label} ({t.seats} seats)
                        </option>
                      ))}
                    </select>

                    <button
                      type="button"
                      disabled={busyId === c.id}
                      onClick={() => void patch(c.id, { closed: !c.closed })}
                      className="inline-flex items-center gap-1 rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 hover:bg-stone-50"
                    >
                      {c.closed ? (
                        <>
                          <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
                          Reopen
                        </>
                      ) : (
                        <>
                          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                          Close
                        </>
                      )}
                    </button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
