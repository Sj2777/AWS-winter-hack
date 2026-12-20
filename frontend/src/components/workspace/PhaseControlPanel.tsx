import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Clock, Lock, Play, RotateCcw } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { EventPhase, ExtendedEventSettings, PhaseAction } from '../../types/redesign';
import { computeEffectivePhase, formatDeadlineCountdown } from '../../utils/eventSettings';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/toastContext';

interface PhaseControlPanelProps {
  eventId: string;
  settings: ExtendedEventSettings;
  hasTables: boolean;
  hasGuests: boolean;
  onPhaseChanged: () => Promise<void> | void;
}

const PHASE_BADGE: Record<EventPhase, { label: string; classes: string }> = {
  draft: { label: 'Draft', classes: 'bg-stone-100 text-stone-800 border-stone-300' },
  collecting: {
    label: 'Collecting responses',
    classes: 'bg-emerald-50 text-emerald-900 border-emerald-200',
  },
  frozen: { label: 'Frozen', classes: 'bg-amber-50 text-amber-900 border-amber-200' },
  planned: { label: 'Planned', classes: 'bg-sky-50 text-sky-900 border-sky-200' },
  published: {
    label: 'Published',
    classes: 'bg-burgundy-50 text-burgundy-900 border-burgundy-200',
  },
};

export function PhaseControlPanel({
  eventId,
  settings,
  hasTables,
  hasGuests,
  onPhaseChanged,
}: PhaseControlPanelProps) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [confirmAction, setConfirmAction] = useState<PhaseAction | null>(null);
  const [reopenDeadline, setReopenDeadline] = useState('');

  const effectivePhase = computeEffectivePhase(settings);
  const deadlinePassed = Boolean(settings.deadline && new Date(settings.deadline).getTime() <= Date.now());
  const countdown = formatDeadlineCountdown(settings.deadline);
  const badge = PHASE_BADGE[effectivePhase];

  const canOpen = effectivePhase === 'draft' && hasTables && hasGuests;
  const canFreeze = effectivePhase === 'collecting';
  const canReopen = effectivePhase === 'frozen';

  const mutation = useMutation({
    mutationFn: (payload: { action: PhaseAction; deadline?: string }) =>
      redesignOrganiserApi.transitionPhase(eventId, payload),
    onSuccess: async (res) => {
      setConfirmAction(null);
      setReopenDeadline('');
      await queryClient.invalidateQueries({ queryKey: ['event', eventId] });
      await onPhaseChanged();
      showToast({
        title: `Event is now ${PHASE_BADGE[res.settings.phase ?? effectivePhase].label.toLowerCase()}`,
        variant: 'success',
      });
    },
    onError: (err) => {
      showToast({
        title: 'Could not update phase',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    },
  });

  const handleConfirm = () => {
    if (!confirmAction) return;
    if (confirmAction === 'reopen' && deadlinePassed && !reopenDeadline) return;
    if (confirmAction === 'reopen' && reopenDeadline) {
      mutation.mutate({
        action: 'reopen',
        deadline: new Date(reopenDeadline).toISOString(),
      });
      return;
    }
    mutation.mutate({ action: confirmAction });
  };

  return (
    <>
      <section
        aria-label="Event phase controls"
        className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-stone-200 bg-white px-4 py-3 shadow-xs"
      >
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`inline-flex items-center rounded-full border px-3 py-1 text-xs font-semibold ${badge.classes}`}
          >
            {badge.label}
          </span>
          {countdown && (
            <span className="inline-flex items-center gap-1 text-xs text-stone-600">
              <Clock className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
              <span>{countdown}</span>
            </span>
          )}
          {effectivePhase === 'draft' && (!hasTables || !hasGuests) && (
            <span className="text-xs text-stone-500">
              Add at least 1 table and 1 guest to open responses.
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!canOpen || mutation.isPending}
            onClick={() => setConfirmAction('open')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Open</span>
          </button>

          <button
            type="button"
            disabled={!canFreeze || mutation.isPending}
            onClick={() => setConfirmAction('freeze')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 transition hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Freeze</span>
          </button>

          <button
            type="button"
            disabled={!canReopen || mutation.isPending}
            onClick={() => setConfirmAction('reopen')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-800 transition hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Reopen</span>
          </button>
        </div>
      </section>

      <Modal
        open={Boolean(confirmAction)}
        onClose={() => setConfirmAction(null)}
        title={
          confirmAction === 'open'
            ? 'Open event for guests?'
            : confirmAction === 'freeze'
              ? 'Freeze guest responses?'
              : 'Reopen event for guests?'
        }
        description={
          confirmAction === 'open'
            ? 'Guests with the event code will be able to claim names, form seating groups, and request walk-ins or plus-ones.'
            : confirmAction === 'freeze'
              ? 'Guest edits, group changes, and walk-in requests will be locked so you can generate a seating plan.'
              : 'Guests will be able to edit their responses and groups again.'
        }
      >
        <div className="space-y-4">
          {confirmAction === 'reopen' && (
            <div>
              <label htmlFor="reopen-deadline" className="block text-sm font-medium text-stone-800">
                New deadline <span className="font-normal text-stone-500">{deadlinePassed ? '(required because the previous deadline has passed)' : '(optional)'}</span>
              </label>
              <input
                id="reopen-deadline"
                type="datetime-local"
                value={reopenDeadline}
                required={deadlinePassed}
                onChange={(e) => setReopenDeadline(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900"
              />
            </div>
          )}

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirmAction(null)}
              className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={mutation.isPending || (confirmAction === 'reopen' && deadlinePassed && !reopenDeadline)}
              onClick={handleConfirm}
              className="rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
            >
              Confirm
            </button>
          </div>
        </div>
      </Modal>
    </>
  );
}
