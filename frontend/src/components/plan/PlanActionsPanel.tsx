import { useState } from 'react';
import { AlertTriangle, ArrowRightLeft, Loader2, Lock, MessageCircle, Send, X } from 'lucide-react';
import { redesignOrganiserApi, type Plan, type Table } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { EventPhase, Guest } from '../../types/redesign';
import { useToast } from '../ui/toastContext';

interface PlanActionsPanelProps {
  eventId: string;
  phase: EventPhase;
  plan: Plan;
  guests: Guest[];
  tables: Table[];
  onPlanUpdated: (plan: Plan) => Promise<void> | void;
}

export function PlanActionsPanel({
  eventId,
  phase,
  plan,
  guests,
  tables,
  onPlanUpdated,
}: PlanActionsPanelProps) {
  const { showToast } = useToast();
  const [selectedGuestId, setSelectedGuestId] = useState<string>('');
  const [selectedTableId, setSelectedTableId] = useState<string>('');
  const [moveWarnings, setMoveWarnings] = useState<string[]>([]);
  const [sendPlanOpen, setSendPlanOpen] = useState(false);
  const [busyAction, setBusyAction] = useState<'move' | 'resolve' | 'publish' | 'send' | null>(null);

  const seatableGuests = guests.filter((g) => g.status !== 'rejected');
  const effectiveGuestId = selectedGuestId || seatableGuests[0]?.id || '';
  const effectiveTableId = selectedTableId || tables[0]?.id || '';

  const assignmentByGuest = new Map<string, string>();
  for (const a of plan.assignments) {
    assignmentByGuest.set(a.memberId, a.tableId);
  }
  const tableLabelById = new Map<string, string>(tables.map((t) => [t.id, t.label]));
  const assignedGuests = seatableGuests.filter((g) => assignmentByGuest.has(g.id));
  const seatLink = typeof window === 'undefined' ? `/attend/${eventId}` : `${window.location.origin}/attend/${eventId}`;

  const whatsappHref = (guest: Guest) => {
    const table = tableLabelById.get(assignmentByGuest.get(guest.id)!) ?? assignmentByGuest.get(guest.id)!;
    const text = `Hello ${guest.name}, your seating plan for the event is ready. Open ${seatLink}, select your name, and enter your PIN to view your table and tablemates. Your table: ${table}.`;
    const phone = (guest.phone ?? '').replace(/\D/g, '');
    return `https://wa.me/${phone}?text=${encodeURIComponent(text)}`;
  };

  const handleMove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!effectiveGuestId || !effectiveTableId) return;
    setBusyAction('move');
    setMoveWarnings([]);
    try {
      const res = await redesignOrganiserApi.movePlanGuest(eventId, {
        guestId: effectiveGuestId,
        tableId: effectiveTableId,
      });
      setMoveWarnings(res.warnings);
      await onPlanUpdated(res.plan as unknown as Plan);
      showToast({
        title: 'Guest moved',
        description:
          res.warnings.length > 0
            ? `${res.warnings.length} warning(s) noted below.`
            : 'Table assignment updated.',
        variant: res.warnings.length > 0 ? 'info' : 'success',
      });
    } catch (err) {
      showToast({
        title: 'Could not move guest',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleResolve = async () => {
    setBusyAction('resolve');
    setMoveWarnings([]);
    try {
      const updated = await redesignOrganiserApi.resolvePlan(eventId, { pinAll: true });
      await onPlanUpdated(updated);
      showToast({
        title: `Re-solved plan v${updated.version}`,
        description: 'Existing seats kept pinned while placing new or unseated guests.',
        variant: 'success',
      });
    } catch (err) {
      showToast({
        title: 'Re-solve failed',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handlePublish = async () => {
    setBusyAction('publish');
    try {
      const published = await redesignOrganiserApi.publishPlan(eventId);
      await onPlanUpdated(published);
      showToast({
        title: phase === 'published' ? 'Plan republished' : 'Plan published',
        description: 'Guests can now open their QR link to see their table.',
        variant: 'success',
      });
    } catch (err) {
      showToast({
        title: 'Publish failed',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSendPlan = async () => {
    setBusyAction('send');
    try {
      if (phase !== 'published') {
        const published = await redesignOrganiserApi.publishPlan(eventId);
        await onPlanUpdated(published);
      }
      setSendPlanOpen(true);
    } catch (err) {
      showToast({ title: 'Could not prepare seating plan', description: getFriendlyErrorMessage(err), variant: 'error' });
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <section
      aria-label="Plan adjustments and publishing"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs space-y-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-stone-900">
            Adjustments &amp; publishing
          </h3>
          <p className="mt-0.5 text-xs text-stone-600">
            Move individual guests, re-solve with existing seats pinned for late additions, or publish to guests.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busyAction !== null || assignedGuests.length === 0}
            onClick={() => void handleSendPlan()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-white px-4 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === 'send' ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <MessageCircle className="h-3.5 w-3.5" aria-hidden="true" />}
            Send seating plan
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => void handleResolve()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-4 py-2 text-xs font-semibold text-stone-800 hover:bg-stone-50 disabled:opacity-60"
          >
            {busyAction === 'resolve' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Lock className="h-3.5 w-3.5 text-burgundy-700" aria-hidden="true" />
            )}
            Re-solve with pins
          </button>

          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => void handlePublish()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-emerald-800 disabled:opacity-60"
          >
            {busyAction === 'publish' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {phase === 'published' ? 'Republish' : 'Publish'}
          </button>
        </div>
      </div>

      <form
        onSubmit={(e) => void handleMove(e)}
        className="grid gap-3 rounded-2xl border border-stone-200 bg-ivory p-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
      >
        <div>
          <label
            htmlFor="move-guest-select"
            className="block text-xs font-medium text-stone-700"
          >
            Guest to move
          </label>
          <select
            id="move-guest-select"
            value={effectiveGuestId}
            onChange={(e) => setSelectedGuestId(e.target.value)}
            className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900"
          >
            {seatableGuests.map((g) => {
              const currentTableId = assignmentByGuest.get(g.id);
              const currentLabel = currentTableId
                ? tableLabelById.get(currentTableId) ?? currentTableId
                : 'Unseated';
              return (
                <option key={g.id} value={g.id}>
                  {g.name} ({currentLabel})
                </option>
              );
            })}
          </select>
        </div>

        <div>
          <label
            htmlFor="move-table-select"
            className="block text-xs font-medium text-stone-700"
          >
            Destination table
          </label>
          <select
            id="move-table-select"
            value={effectiveTableId}
            onChange={(e) => setSelectedTableId(e.target.value)}
            className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900"
          >
            {tables.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label} ({t.seats} seats)
              </option>
            ))}
          </select>
        </div>

        <button
          type="submit"
          disabled={busyAction !== null || seatableGuests.length === 0 || tables.length === 0}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-60"
        >
          {busyAction === 'move' ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <ArrowRightLeft className="h-4 w-4" aria-hidden="true" />
          )}
          Move guest
        </button>
      </form>

      {sendPlanOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSendPlanOpen(false); }}>
          <section role="dialog" aria-modal="true" aria-labelledby="send-plan-title" className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 id="send-plan-title" className="text-lg font-bold text-stone-900">Send seating plan on WhatsApp</h2>
                <p className="mt-1 text-xs text-stone-600">Open each guest’s chat to send their table details. Guests must sign in with their PIN to view their seat and tablemates.</p>
              </div>
              <button type="button" aria-label="Close" onClick={() => setSendPlanOpen(false)} className="rounded-lg p-1 text-stone-500 hover:bg-stone-100"><X className="h-4 w-4" /></button>
            </div>
            <ul className="mt-4 space-y-2">
              {assignedGuests.map((guest) => (
                <li key={guest.id} className="flex items-center justify-between gap-3 rounded-xl border border-stone-200 px-3 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-stone-900">{guest.name}</p>
                    <p className="text-xs text-stone-500">{guest.phone || 'No phone number saved'} · {tableLabelById.get(assignmentByGuest.get(guest.id)!) ?? assignmentByGuest.get(guest.id)}</p>
                  </div>
                  {guest.phone ? <a href={whatsappHref(guest)} target="_blank" rel="noreferrer" className="shrink-0 rounded-lg bg-emerald-700 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-800">Open WhatsApp</a> : <span className="shrink-0 text-xs text-stone-400">Unavailable</span>}
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {moveWarnings.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-950"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <div>
            <p className="font-semibold">Move completed with warnings:</p>
            <ul className="mt-1 list-disc pl-4 space-y-0.5">
              {moveWarnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
