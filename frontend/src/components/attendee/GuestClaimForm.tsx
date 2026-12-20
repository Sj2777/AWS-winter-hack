import { useMemo, useState, type FormEvent } from 'react';
import { Accessibility, ArrowLeft, Check, Loader2, Search, X } from 'lucide-react';
import type { ClaimRequest, DirectoryEntry, FamilySide } from '../../types/redesign';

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
  const [familySide, setFamilySide] = useState<FamilySide>('bride');
  const [wheelchair, setWheelchair] = useState(false);
  const [preferences, setPreferences] = useState<string[]>([]);
  const [sitQuery, setSitQuery] = useState('');
  const [wantsToSitWith, setWantsToSitWith] = useState<string[]>([]);
  const [childQuery, setChildQuery] = useState('');
  const [children, setChildren] = useState<Array<{ guestId?: string; name?: string; label: string }>>([]);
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

  const childMatches = useMemo(() => {
    const q = childQuery.trim().toLowerCase();
    return directory.filter((entry) => entry.age < 10 && entry.guestId !== guest.guestId &&
      !children.some((child) => child.guestId === entry.guestId) && (!q || entry.name.toLowerCase().includes(q))).slice(0, 6);
  }, [childQuery, children, directory, guest.guestId]);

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
      familySide,
      wheelchair,
      note: preferences.join(', '),
      wantsToSitWith,
      children: children.map(({ guestId, name }) => ({ guestId, name })),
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

      <fieldset className="space-y-2">
        <legend className="text-sm font-medium text-stone-800">Which side are you attending from?</legend>
        <div className="grid grid-cols-2 gap-2">
          {([{ id: 'bride', label: "Bride's side" }, { id: 'groom', label: "Groom's side" }] as const).map((option) => (
            <label key={option.id} className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2.5 text-sm ${familySide === option.id ? 'border-burgundy-500 bg-burgundy-50 text-burgundy-900' : 'border-stone-200 text-stone-700'}`}>
              <input type="radio" name="claim-family-side" value={option.id} checked={familySide === option.id} onChange={() => setFamilySide(option.id)} />
              {option.label}
            </label>
          ))}
        </div>
      </fieldset>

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
        <label htmlFor="claim-children" className="block text-sm font-medium text-stone-800">Kids travelling with you <span className="font-normal text-stone-500">(under 10)</span></label>
        <p className="mt-1 text-xs text-stone-500">Search for a child on the guest list or add their name if they are not listed. Selected children will be seated with you.</p>
        {children.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{children.map((child, index) => <span key={child.guestId ?? `${child.name}-${index}`} className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-1 text-xs text-sky-900">{child.label}<button type="button" aria-label={`Remove ${child.label}`} onClick={() => setChildren((prev) => prev.filter((_, i) => i !== index))}><X className="h-3 w-3" /></button></span>)}</div>}
        <input id="claim-children" type="search" value={childQuery} onChange={(e) => setChildQuery(e.target.value)} placeholder="Type a child’s name…" className="mt-2 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900" />
        {childMatches.length > 0 && <ul className="mt-1 divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white">{childMatches.map((child) => <li key={child.guestId}><button type="button" onClick={() => { setChildren((prev) => [...prev, { guestId: child.guestId, label: child.name }]); setChildQuery(''); }} className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-stone-50"><span>{child.name}</span><span className="text-xs text-stone-500">Age {child.age}</span></button></li>)}</ul>}
        {childQuery.trim() && !directory.some((entry) => entry.name.toLowerCase() === childQuery.trim().toLowerCase()) && <button type="button" onClick={() => { const name = childQuery.trim(); setChildren((prev) => [...prev, { name, label: `${name} (new guest)` }]); setChildQuery(''); }} className="mt-1 w-full rounded-xl border border-dashed border-burgundy-300 px-3 py-2 text-left text-sm font-medium text-burgundy-800 hover:bg-burgundy-50">Add “{childQuery.trim()}” to your guests</button>}
      </div>

      <details className="rounded-xl border border-stone-200 px-3 py-2">
        <summary className="cursor-pointer text-sm font-medium text-stone-800">Seating preferences <span className="font-normal text-stone-500">(optional, choose any)</span></summary>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {['Sofa seating', 'In front of stage', 'Near washroom', 'Near food counter', 'Spacious table'].map((option) => <label key={option} className="flex cursor-pointer items-center gap-2 rounded-lg border border-stone-200 px-2.5 py-2 text-xs text-stone-800"><input type="checkbox" checked={preferences.includes(option)} onChange={(e) => setPreferences((prev) => e.target.checked ? [...prev, option] : prev.filter((item) => item !== option))} />{option}</label>)}
        </div>
      </details>

      <div>
        <label htmlFor="claim-sit-with" className="block text-sm font-medium text-stone-800">
          I&apos;d like to sit with{' '}
          <span className="font-normal text-stone-500">
            (optional, up to 2)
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
            disabled={wantsToSitWith.length >= 2}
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
                      prev.length < 2 ? [...prev, m.guestId] : prev,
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
