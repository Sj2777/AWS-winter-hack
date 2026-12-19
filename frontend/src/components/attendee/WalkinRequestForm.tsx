import { useMemo, useState, type FormEvent } from 'react';
import { Accessibility, ArrowLeft, Loader2, Search, UserPlus, X } from 'lucide-react';
import { LIMITS } from '../../config/env';
import type { DirectoryEntry, WalkinRequest } from '../../types/redesign';
import { isValidGuestPhone } from './GuestClaimForm';

interface WalkinRequestFormProps {
  directory: DirectoryEntry[];
  submitting: boolean;
  error: string | null;
  duplicateGuestId: string | null;
  onJumpToGuest: (guestId: string) => void;
  onBack: () => void;
  onSubmit: (payload: WalkinRequest) => Promise<void> | void;
}

export function WalkinRequestForm({
  directory,
  submitting,
  error,
  duplicateGuestId,
  onJumpToGuest,
  onBack,
  onSubmit,
}: WalkinRequestFormProps) {
  const [name, setName] = useState('');
  const [age, setAge] = useState('30');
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
      .filter((d) => !wantsToSitWith.includes(d.guestId) && d.name.toLowerCase().includes(q))
      .slice(0, 6);
  }, [directory, sitQuery, wantsToSitWith]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    const trimmedName = name.trim();
    const parsedAge = Number(age);
    const trimmedPhone = phone.trim();

    if (!trimmedName) {
      setValidationError('Please enter your full name.');
      return;
    }
    if (!Number.isInteger(parsedAge) || parsedAge < LIMITS.MIN_AGE || parsedAge > LIMITS.MAX_AGE) {
      setValidationError(`Age must be between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`);
      return;
    }
    if (!isValidGuestPhone(trimmedPhone)) {
      setValidationError(
        'Enter a valid 10-digit Indian mobile number or international E.164 number (e.g. +919876543210).',
      );
      return;
    }

    void onSubmit({
      name: trimmedName,
      age: parsedAge,
      phone: trimmedPhone,
      wheelchair,
      note: note.trim(),
      wantsToSitWith,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-burgundy-700">
            Walk-in request
          </p>
          <h2 className="text-lg font-bold text-stone-900">Request a seat</h2>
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
        <label htmlFor="walkin-name" className="block text-sm font-medium text-stone-800">
          Full name <span className="text-red-600">*</span>
        </label>
        <input
          id="walkin-name"
          type="text"
          maxLength={LIMITS.MAX_NAME_LENGTH}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g., Priya Nair"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-base text-stone-900 focus:border-burgundy-700"
          required
        />
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="walkin-age" className="block text-sm font-medium text-stone-800">
            Age <span className="text-red-600">*</span>
          </label>
          <input
            id="walkin-age"
            type="number"
            min={LIMITS.MIN_AGE}
            max={LIMITS.MAX_AGE}
            value={age}
            onChange={(e) => setAge(e.target.value)}
            className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-base text-stone-900 focus:border-burgundy-700"
            required
          />
        </div>
        <div>
          <label htmlFor="walkin-phone" className="block text-sm font-medium text-stone-800">
            Mobile number <span className="text-red-600">*</span>
          </label>
          <input
            id="walkin-phone"
            type="tel"
            inputMode="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+91 98765 43210"
            className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-base text-stone-900 focus:border-burgundy-700"
            required
          />
        </div>
      </div>

      <label className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl border border-stone-200 bg-ivory px-4 py-3">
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
        <label htmlFor="walkin-note" className="block text-sm font-medium text-stone-800">
          Note <span className="font-normal text-stone-500">(optional)</span>
        </label>
        <textarea
          id="walkin-note"
          rows={2}
          maxLength={LIMITS.MAX_GUEST_NOTE_LENGTH}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="How do you know the bride or groom?"
          className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2 text-sm text-stone-900 focus:border-burgundy-700"
        />
      </div>

      <div>
        <label htmlFor="walkin-sit-with" className="block text-sm font-medium text-stone-800">
          I&apos;d like to sit with <span className="font-normal text-stone-500">(optional)</span>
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
            id="walkin-sit-with"
            type="search"
            value={sitQuery}
            onChange={(e) => setSitQuery(e.target.value)}
            placeholder="Search invited guests…"
            className="w-full rounded-xl border border-stone-300 bg-white py-2 pl-9 pr-3 text-sm text-stone-900 focus:border-burgundy-700"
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
        <div role="alert" className="space-y-2 rounded-xl bg-red-50 p-3 text-sm text-red-700">
          <p>{validationError || error}</p>
          {duplicateGuestId && (
            <button
              type="button"
              onClick={() => onJumpToGuest(duplicateGuestId)}
              className="rounded-lg bg-burgundy-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-burgundy-800"
            >
              Claim this name instead
            </button>
          )}
        </div>
      )}

      <button
        type="submit"
        disabled={submitting}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800 disabled:opacity-60"
      >
        {submitting ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <UserPlus className="h-4 w-4" aria-hidden="true" />
        )}
        <span>Submit walk-in request</span>
      </button>
    </form>
  );
}
