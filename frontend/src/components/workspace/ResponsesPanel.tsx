import { useState } from 'react';
import { Check, Copy, Users } from 'lucide-react';
import type { Guest, ResponsesSummary } from '../../types/redesign';

interface ResponsesPanelProps {
  eventId: string;
  eventName: string;
  summary: ResponsesSummary;
  unclaimedGuests: Guest[];
}

export function ResponsesPanel({
  eventId,
  eventName,
  summary,
  unclaimedGuests,
}: ResponsesPanelProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const pct = (part: number, total: number) =>
    total > 0 ? Math.round((part / total) * 100) : 0;

  const claimedPct = pct(summary.claimed, summary.total);
  const clusteredPct = pct(summary.inCluster, summary.total);

  const handleCopyReminder = async (guest: Guest) => {
    const link = `${window.location.origin}/attend/${eventId}`;
    const msg = `Hi ${guest.name}, please fill your seating preferences for ${eventName} using code ${eventId}: ${link}`;
    try {
      await navigator.clipboard.writeText(msg);
      setCopiedId(guest.id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      // Clipboard may be unavailable in headless browsers.
    }
  };

  return (
    <section
      aria-labelledby="responses-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex items-center gap-2">
        <Users className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
        <h2 id="responses-heading" className="text-base font-semibold text-stone-900">
          Responses overview
        </h2>
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div className="rounded-xl bg-ivory p-4">
          <div className="flex justify-between text-xs font-medium text-stone-700">
            <span>Claimed names</span>
            <span className="tabular-nums">
              {summary.claimed} / {summary.total} ({claimedPct}%)
            </span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-stone-200">
            <div
              className="h-full rounded-full bg-emerald-600 transition-all"
              style={{ width: `${claimedPct}%` }}
            />
          </div>
        </div>

        <div className="rounded-xl bg-ivory p-4">
          <div className="flex justify-between text-xs font-medium text-stone-700">
            <span>In seating groups</span>
            <span className="tabular-nums">
              {summary.inCluster} / {summary.total} ({clusteredPct}%)
            </span>
          </div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-stone-200">
            <div
              className="h-full rounded-full bg-burgundy-700 transition-all"
              style={{ width: `${clusteredPct}%` }}
            />
          </div>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 text-center text-xs sm:grid-cols-4">
        <div className="rounded-xl border border-stone-200 p-2.5">
          <p className="text-lg font-bold tabular-nums text-stone-900">{summary.unclaimed}</p>
          <p className="text-stone-500">Unclaimed</p>
        </div>
        <div className="rounded-xl border border-stone-200 p-2.5">
          <p className="text-lg font-bold tabular-nums text-stone-900">{summary.unclustered}</p>
          <p className="text-stone-500">Unclustered</p>
        </div>
        <div className="rounded-xl border border-stone-200 p-2.5">
          <p className="text-lg font-bold tabular-nums text-amber-800">{summary.pendingQueue}</p>
          <p className="text-stone-500">Pending queue</p>
        </div>
        <div className="rounded-xl border border-stone-200 p-2.5">
          <p className="text-lg font-bold tabular-nums text-red-700">{summary.openDisputes}</p>
          <p className="text-stone-500">Open disputes</p>
        </div>
      </div>

      {unclaimedGuests.length > 0 && (
        <div className="mt-5">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-stone-500">
            Unclaimed guests ({unclaimedGuests.length})
          </h3>
          <ul className="mt-2 max-h-52 space-y-1.5 overflow-y-auto">
            {unclaimedGuests.map((g) => (
              <li
                key={g.id}
                className="flex items-center justify-between gap-2 rounded-xl border border-stone-200 bg-ivory px-3 py-2 text-xs"
              >
                <span className="font-medium text-stone-900">
                  {g.name} <span className="text-stone-500">(Age {g.age})</span>
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopyReminder(g)}
                  className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-stone-700 hover:bg-stone-50"
                >
                  {copiedId === g.id ? (
                    <>
                      <Check className="h-3 w-3 text-emerald-700" aria-hidden="true" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" aria-hidden="true" />
                      Copy WhatsApp reminder
                    </>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
