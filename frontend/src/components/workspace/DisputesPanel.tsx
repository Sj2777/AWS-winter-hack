import { useState } from 'react';
import { Flag, Phone } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { Dispute } from '../../types/redesign';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/toastContext';

interface DisputesPanelProps {
  eventId: string;
  disputes: Dispute[];
  onUpdated: () => Promise<void> | void;
}

export function DisputesPanel({ eventId, disputes, onUpdated }: DisputesPanelProps) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [confirmReset, setConfirmReset] = useState<Dispute | null>(null);

  const resolve = async (disputeId: string, winner: 'incumbent' | 'claimant') => {
    setBusy(true);
    try {
      await redesignOrganiserApi.resolveDispute(eventId, disputeId, winner);
      setConfirmReset(null);
      await onUpdated();
      showToast({
        title:
          winner === 'claimant'
            ? 'Guest reset for the real attendee to claim'
            : 'Dispute closed; current claim kept',
        variant: 'success',
      });
    } catch (err) {
      showToast({
        title: 'Could not resolve dispute',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section
        aria-labelledby="disputes-heading"
        className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
      >
        <div className="flex items-center gap-2">
          <Flag className="h-5 w-5 text-amber-700" aria-hidden="true" />
          <h2 id="disputes-heading" className="text-base font-semibold text-stone-900">
            Identity disputes ({disputes.filter((d) => d.status === 'open').length} open)
          </h2>
        </div>

        {disputes.length === 0 ? (
          <p className="mt-3 rounded-xl bg-ivory p-4 text-sm text-stone-600">
            No identity disputes reported.
          </p>
        ) : (
          <ul className="mt-4 space-y-3">
            {disputes.map((d) => (
              <li key={d.id} className="rounded-2xl border border-stone-200 bg-ivory p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-bold text-stone-900">
                    {d.guestName ?? d.guestId}
                  </p>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                      d.status === 'open'
                        ? 'bg-amber-100 text-amber-900'
                        : 'bg-stone-200 text-stone-700'
                    }`}
                  >
                    {d.status}
                    {d.resolution ? ` (${d.resolution})` : ''}
                  </span>
                </div>

                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-stone-200 bg-white p-3 text-xs">
                    <p className="font-semibold text-stone-500">Current holder phone</p>
                    <p className="mt-1 flex items-center gap-1.5 font-mono text-sm text-stone-900">
                      <Phone className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
                      {d.incumbentPhone || 'Not recorded'}
                    </p>
                  </div>
                  <div className="rounded-xl border border-stone-200 bg-white p-3 text-xs">
                    <p className="font-semibold text-stone-500">Claimant phone</p>
                    <p className="mt-1 flex items-center gap-1.5 font-mono text-sm text-stone-900">
                      <Phone className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
                      {d.claimantPhone}
                    </p>
                  </div>
                </div>

                {d.note && <p className="mt-2 text-xs text-stone-600">Note: {d.note}</p>}

                {d.status === 'open' && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void resolve(d.id, 'incumbent')}
                      className="rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 hover:bg-stone-50"
                    >
                      Keep current
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => setConfirmReset(d)}
                      className="rounded-xl bg-burgundy-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-burgundy-800"
                    >
                      Give to claimant
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <Modal
        open={Boolean(confirmReset)}
        onClose={() => setConfirmReset(null)}
        title="Reset guest claim for claimant?"
        description="Giving the name to the claimant clears the current holder's PIN, phone, preferences, cluster membership, and pending invites so the real guest can open and claim the name again."
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setConfirmReset(null)}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => confirmReset && void resolve(confirmReset.id, 'claimant')}
            className="rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
          >
            Confirm reset
          </button>
        </div>
      </Modal>
    </>
  );
}
