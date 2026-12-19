import { useState } from 'react';
import { AlertTriangle, Check, UserCheck, X } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { QueueGroup } from '../../types/redesign';
import { useToast } from '../ui/toastContext';

interface QueuePanelProps {
  eventId: string;
  groups: QueueGroup[];
  onUpdated: () => Promise<void> | void;
}

export function QueuePanel({ eventId, groups, onUpdated }: QueuePanelProps) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [clusterFullIds, setClusterFullIds] = useState<string[]>([]);

  const decide = async (guestIds: string[], decision: 'approve' | 'reject') => {
    setBusy(true);
    setClusterFullIds([]);
    try {
      const res = await redesignOrganiserApi.decideQueue(eventId, guestIds, decision);
      if (res.clusterFull.length > 0) {
        setClusterFullIds(res.clusterFull);
      }
      await onUpdated();
      showToast({
        title: `${decision === 'approve' ? 'Approved' : 'Rejected'} ${res.updated.length} guest(s)`,
        variant: 'success',
      });
    } catch (err) {
      showToast({
        title: 'Queue update failed',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-labelledby="queue-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex items-center gap-2">
        <UserCheck className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
        <h2 id="queue-heading" className="text-base font-semibold text-stone-900">
          Walk-ins &amp; plus-one queue
        </h2>
      </div>

      {clusterFullIds.length > 0 && (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            Approved, but the sponsor&apos;s group was already full ({clusterFullIds.length}{' '}
            guest(s) kept unclustered).
          </span>
        </div>
      )}

      {groups.length === 0 ? (
        <p className="mt-3 rounded-xl bg-ivory p-4 text-sm text-stone-600">
          No pending walk-ins or plus-ones.
        </p>
      ) : (
        <div className="mt-4 space-y-4">
          {groups.map((grp) => {
            const ids = grp.guests.map((g) => g.id);
            const heading = grp.sponsorId
              ? `${grp.sponsorName} is bringing ${grp.guests.length} ${grp.guests.length === 1 ? 'person' : 'people'}`
              : `${grp.sponsorName} (${grp.guests.length})`;
            return (
              <div
                key={grp.sponsorId ?? 'walkins'}
                className="rounded-2xl border border-stone-200 bg-ivory p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-stone-900">{heading}</p>
                    {grp.clusterFull && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                        <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                        Group full / closed
                      </span>
                    )}
                  </div>
                  {grp.guests.length > 1 && (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void decide(ids, 'approve')}
                        className="rounded-lg bg-emerald-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        Approve all
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void decide(ids, 'reject')}
                        className="rounded-lg border border-red-200 bg-white px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-50"
                      >
                        Reject all
                      </button>
                    </div>
                  )}
                </div>

                <ul className="mt-3 space-y-2">
                  {grp.guests.map((g) => (
                    <li
                      key={g.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 bg-white px-3 py-2 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-stone-900">
                          {g.name} <span className="font-normal text-stone-500">(Age {g.age})</span>
                        </p>
                        {g.note && <p className="text-stone-500">{g.note}</p>}
                      </div>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          aria-label={`Approve ${g.name}`}
                          onClick={() => void decide([g.id], 'approve')}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-2.5 py-1 font-semibold text-white hover:bg-emerald-800"
                        >
                          <Check className="h-3 w-3" aria-hidden="true" />
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          aria-label={`Reject ${g.name}`}
                          onClick={() => void decide([g.id], 'reject')}
                          className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1 font-semibold text-stone-700 hover:bg-red-50 hover:text-red-700"
                        >
                          <X className="h-3 w-3" aria-hidden="true" />
                          Reject
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
