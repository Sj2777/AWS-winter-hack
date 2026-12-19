import { useMemo, useState, type FormEvent } from 'react';
import { Accessibility, ArrowLeft, Check, Loader2, Search, X } from 'lucide-react';
import { LIMITS } from '../../config/env';
import type { ClaimRequest, DirectoryEntry } from '../../types/redesign';

interface GuestClaimFormProps {
  guest: DirectoryEntry;
  directory: DirectoryEntry[];
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onSubmit: (payload: ClaimRequest) => Promise<void> | void;
}

export function isValidGuestPhone(raw: string): boolean {
  const cleaned = raw.replace(/[\s()-]/g, '');
  // Indian 10-digit mobile (with optional +91/91/0) or E.164 (+ followed by 7-15 digits)
  return /^(?:(?:\+?91|0)?[6-9]\d{9}|\+[1-9]\d{6,14})$/.test(cleaned);
}

export function GuestClaimForm({
  guest,
  directory,
  submitting,
  error,
  onBack,
  onSubmit,
}: GuestClaimFormProps) {
  const [phone, setPhone] = useState('');
  const [wheelchair, setWheelchair] = useState(false);
  const [note, setNote] = useState('');
  const [sitQuery, setSitQuery] = useState('');
  const [wantsToSitWith, setWantsToSitWith] = useState<string[]>([]);
  const [validationError, setValidationError] = useState<string | null>(null);

  const selectedPeople = useMemo(
    () => directory.filter((d) => wantsToSitWith.includes(d.guestId)),
    [directory, wantsToSitWith],
  );

  const pickerMatches = useMemo(() => {
    const q = sitQuery.trim().toLowerCase();
    if (!q) return [];
    return directory
      .filter(
        (d) =>
          d.guestId !== guest.guestId &&
          !wantsToSitWith.includes(d.guestId) &&
          d.name.toLowerCase().includes(q),
      )
      .slice(0, 6);
  }, [directory, guest.guestId, sitQuery, wantsToSitWith]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    const trimmedPhone = phone.trim();
    if (!isValidGuestPhone(trimmedPhone)) {
      setValidationError(
        'Enter a valid 10-digit Indian mobile number or international E.164 number (e.g. +919876543210).',
      );
      return;
    }
    void onSubmit({
      phone: trimmedPhone,
      wheelchair,
      note: note.trim(),
      wantsToSitWith,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-burgundy-700">
            Confirm your details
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

      <div>
        <label htmlFor="claim-phone" className="block text-sm font-medium text-stone-800">
          Your mobile number <span className="text-red-600">*</span>
        </label>
        <input
          id="claim-phone"
          type="tel"
          inputMode="tel"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="+91 98765 43210"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-base text-stone-900 focus:border-burgundy-700"
          required
        />
        <p className="mt-1 text-xs text-stone-500">
          Used only by the organiser if someone else claims this name by mistake. Never shown
          publicly.
        </p>
      </div>

      <label className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl border border-stone-200 bg-ivory px-4 py-3.5 transition hover:border-burgundy-200">
        <span className="flex items-center gap-2.5 text-sm font-medium text-stone-900">
          <Accessibility className="h-4 w-4 text-sky-700" aria-hidden="true" />
          <span>I need wheelchair access</span>
        </span>
        <input
          type="checkbox"
          checked={wheelchair}
          onChange={(e) => setWheelchair(e.target.checked)}
          className="h-5 w-5 rounded border-stone-300 text-burgundy-700"
        />
      </label>

      <div>
        <label htmlFor="claim-note" className="block text-sm font-medium text-stone-800">
          Short note <span className="font-normal text-stone-500">(optional)</span>
        </label>
        <textarea
          id="claim-note"
          rows={2}
          maxLength={LIMITS.MAX_GUEST_NOTE_LENGTH}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g., Prefer sitting near the stage or family elders"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2 text-sm text-stone-900 focus:border-burgundy-700"
        />
        <p className="mt-1 text-right text-[11px] text-stone-400">
          {note.length}/{LIMITS.MAX_GUEST_NOTE_LENGTH}
        </p>
      </div>

      <div>
        <label htmlFor="claim-sit-with" className="block text-sm font-medium text-stone-800">
          I&apos;d like to sit with{' '}
          <span className="font-normal text-stone-500">
            (optional, up to {LIMITS.MAX_WANTS_TO_SIT_WITH})
          </span>
        </label>

        {selectedPeople.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {selectedPeople.map((p) => (
              <span
                key={p.guestId}
                className="inline-flex items-center gap-1 rounded-full bg-burgundy-50 px-2.5 py-1 text-xs font-medium text-burgundy-900"
              >
                {p.name}
                <button
                  type="button"
                  aria-label={`Remove ${p.name}`}
                  onClick={() =>
                    setWantsToSitWith((prev) => prev.filter((id) => id !== p.guestId))
                  }
                  className="rounded-full p-0.5 hover:bg-burgundy-100"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="relative mt-2">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
            aria-hidden="true"
          />
          <input
            id="claim-sit-with"
            type="search"
            value={sitQuery}
            disabled={wantsToSitWith.length >= LIMITS.MAX_WANTS_TO_SIT_WITH}
            onChange={(e) => setSitQuery(e.target.value)}
            placeholder="Search guests you want near your table…"
            className="w-full rounded-xl border border-stone-300 bg-white py-2 pl-9 pr-3 text-sm text-stone-900 focus:border-burgundy-700 disabled:bg-stone-100"
          />
        </div>

        {pickerMatches.length > 0 && (
          <ul className="mt-1.5 divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white shadow-sm">
            {pickerMatches.map((m) => (
              <li key={m.guestId}>
                <button
                  type="button"
                  onClick={() => {
                    setWantsToSitWith((prev) =>
                      prev.length < LIMITS.MAX_WANTS_TO_SIT_WITH ? [...prev, m.guestId] : prev,
                    );
                    setSitQuery('');
                  }}
                  className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-stone-50"
                >
                  <span className="font-medium text-stone-900">{m.name}</span>
                  <span className="text-stone-500">Age {m.age}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {(validationError || error) && (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">
          {validationError || error}
        </p>
      )}

      <button
        type="submit"
        disabled={submitting}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800 disabled:opacity-60"
      >
        {submitting ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <Check className="h-4 w-4" aria-hidden="true" />
        )}
        <span>Save &amp; lock my name</span>
      </button>
    </form>
  );
}
