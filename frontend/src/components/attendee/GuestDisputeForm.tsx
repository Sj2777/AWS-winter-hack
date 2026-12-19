import { useState, type FormEvent } from 'react';
import { ArrowLeft, CheckCircle2, Flag, Loader2 } from 'lucide-react';
import { LIMITS } from '../../config/env';
import type { DirectoryEntry } from '../../types/redesign';
import { isValidGuestPhone } from './GuestClaimForm';

interface GuestDisputeFormProps {
  guest: DirectoryEntry;
  submitting: boolean;
  error: string | null;
  submittedPhone: string | null;
  onBack: () => void;
  onSubmit: (payload: { phone: string; note?: string }) => Promise<void> | void;
}

export function GuestDisputeForm({
  guest,
  submitting,
  error,
  submittedPhone,
  onBack,
  onSubmit,
}: GuestDisputeFormProps) {
  const [phone, setPhone] = useState('');
  const [note, setNote] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);

  if (submittedPhone) {
    return (
      <div className="space-y-4 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-100 text-amber-800">
          <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
        </div>
        <div>
          <span className="inline-flex items-center rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
            Dispute pending review
          </span>
          <h2 className="mt-2 text-lg font-bold text-stone-900">Report submitted</h2>
          <p role="status" className="mt-1 text-sm text-stone-600">
            The organiser will contact you on this number ({submittedPhone}) to verify{' '}
            <span className="font-semibold text-stone-900">{guest.name}</span>.
          </p>
        </div>
        <button
          type="button"
          onClick={onBack}
          className="w-full rounded-2xl border border-stone-300 px-4 py-2.5 text-sm font-medium text-stone-700 hover:bg-stone-50"
        >
          Back to guest list
        </button>
      </div>
    );
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    const trimmed = phone.trim();
    if (!isValidGuestPhone(trimmed)) {
      setValidationError(
        'Enter a valid 10-digit Indian mobile number or international E.164 number (e.g. +919876543210).',
      );
      return;
    }
    void onSubmit({
      phone: trimmed,
      note: note.trim() || undefined,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-amber-800">
            Report a name dispute
          </p>
          <h2 className="text-lg font-bold text-stone-900">
            {guest.name}{' '}
            <span className="text-sm font-normal text-stone-500">(Age {guest.age})</span>
          </h2>
        </div>
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1 rounded-xl border border-stone-300 px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Back
        </button>
      </div>

      <p className="text-xs text-stone-600">
        Someone else already filled this name. Share your own phone number so the organiser can
        contact you and reset the entry if needed.
      </p>

      <div>
        <label htmlFor="dispute-phone" className="block text-sm font-medium text-stone-800">
          Your mobile number <span className="text-red-600">*</span>
        </label>
        <input
          id="dispute-phone"
          type="tel"
          inputMode="tel"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="+91 98765 43210"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-base text-stone-900 focus:border-burgundy-700"
          required
        />
      </div>

      <div>
        <label htmlFor="dispute-note" className="block text-sm font-medium text-stone-800">
          Note for the organiser <span className="font-normal text-stone-500">(optional)</span>
        </label>
        <textarea
          id="dispute-note"
          rows={2}
          maxLength={LIMITS.MAX_GUEST_NOTE_LENGTH}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g., I am Aarav from Pune, groom's cousin"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2 text-sm text-stone-900 focus:border-burgundy-700"
        />
      </div>

      {(validationError || error) && (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">
          {validationError || error}
        </p>
      )}

      <button
        type="submit"
        disabled={submitting}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800 disabled:opacity-60"
      >
        {submitting ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <Flag className="h-4 w-4" aria-hidden="true" />
        )}
        <span>Submit dispute report</span>
      </button>
    </form>
  );
}
