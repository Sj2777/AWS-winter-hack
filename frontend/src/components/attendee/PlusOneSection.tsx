import { useState, type FormEvent } from 'react';
import { Loader2, UserPlus } from 'lucide-react';
import { redesignGuestApi } from '../../api/attendeeApi';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import { LIMITS } from '../../config/env';
import type { Guest } from '../../types/redesign';

interface PlusOneSectionProps {
  eventId: string;
  token: string;
  plusOnes: Guest[];
  sponsorLimit: number;
  isLocked: boolean;
  onRefresh: () => Promise<void> | void;
  onAuthError: (err: unknown) => boolean;
}

const STATUS_STYLES: Record<Guest['status'], string> = {
  pending: 'bg-amber-100 text-amber-900',
  approved: 'bg-emerald-100 text-emerald-900',
  rejected: 'bg-red-100 text-red-800',
  invited: 'bg-stone-100 text-stone-800',
};

export function PlusOneSection({
  eventId,
  token,
  plusOnes,
  sponsorLimit,
  isLocked,
  onRefresh,
  onAuthError,
}: PlusOneSectionProps) {
  const [name, setName] = useState('');
  const [age, setAge] = useState('28');
  const [note, setNote] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const usedQuota = plusOnes.filter((p) => p.status !== 'rejected').length;
  const remaining = Math.max(0, sponsorLimit - usedQuota);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    const trimmedName = name.trim();
    const parsedAge = Number(age);
    if (!trimmedName) {
      setErrorMsg('Please enter your plus-one’s name.');
      return;
    }
    if (!Number.isInteger(parsedAge) || parsedAge < LIMITS.MIN_AGE || parsedAge > LIMITS.MAX_AGE) {
      setErrorMsg(`Age must be between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`);
      return;
    }

    setSubmitting(true);
    try {
      await redesignGuestApi.nominatePlusOne(eventId, token, {
        name: trimmedName,
        age: parsedAge,
        note: note.trim() || undefined,
      });
      setName('');
      setNote('');
      setStatusMsg(`Nominated ${trimmedName}. Waiting for organiser approval.`);
      await onRefresh();
    } catch (err) {
      if (!onAuthError(err)) {
        setErrorMsg(getFriendlyErrorMessage(err));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <UserPlus className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
          <h2 className="text-base font-bold text-stone-900">Bring a plus-one</h2>
        </div>
        <span className="rounded-full bg-ivory px-2.5 py-0.5 text-xs font-semibold text-stone-700">
          {remaining} of {sponsorLimit} left
        </span>
      </div>

      {plusOnes.length > 0 && (
        <ul className="mt-3 space-y-2" aria-label="Nominated plus-ones">
          {plusOnes.map((p) => (
            <li
              key={p.id}
              className="flex items-center justify-between gap-2 rounded-2xl border border-stone-200 bg-ivory px-3.5 py-2.5 text-sm"
            >
              <div>
                <p className="font-semibold text-stone-900">{p.name}</p>
                <p className="text-xs text-stone-500">Age {p.age}</p>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${STATUS_STYLES[p.status]}`}
              >
                {p.status}
              </span>
            </li>
          ))}
        </ul>
      )}

      {!isLocked && (
        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3">
          {remaining === 0 ? (
            <p className="rounded-xl bg-amber-50 p-3 text-xs font-medium text-amber-900">
              You have used your plus-one limit ({sponsorLimit}).
            </p>
          ) : (
            <>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label htmlFor="plusone-name" className="block text-xs font-medium text-stone-700">
                    Guest name
                  </label>
                  <input
                    id="plusone-name"
                    type="text"
                    maxLength={LIMITS.MAX_NAME_LENGTH}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Full name"
                    className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="plusone-age" className="block text-xs font-medium text-stone-700">
                    Age
                  </label>
                  <input
                    id="plusone-age"
                    type="number"
                    min={LIMITS.MIN_AGE}
                    max={LIMITS.MAX_AGE}
                    value={age}
                    onChange={(e) => setAge(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900"
                    required
                  />
                </div>
              </div>
              <div>
                <label htmlFor="plusone-note" className="block text-xs font-medium text-stone-700">
                  Note <span className="font-normal text-stone-400">(optional)</span>
                </label>
                <input
                  id="plusone-note"
                  type="text"
                  maxLength={LIMITS.MAX_GUEST_NOTE_LENGTH}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="e.g., Spouse or friend"
                  className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900"
                />
              </div>

              {statusMsg && (
                <p role="status" className="rounded-xl bg-emerald-50 p-2.5 text-xs text-emerald-900">
                  {statusMsg}
                </p>
              )}
              {errorMsg && (
                <p role="alert" className="rounded-xl bg-red-50 p-2.5 text-xs text-red-700">
                  {errorMsg}
                </p>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <UserPlus className="h-4 w-4" aria-hidden="true" />
                )}
                <span>Nominate plus-one</span>
              </button>
            </>
          )}
        </form>
      )}
    </div>
  );
}
