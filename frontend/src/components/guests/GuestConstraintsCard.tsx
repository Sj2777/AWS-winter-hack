import { useState, type FormEvent } from 'react';
import { Ban, Loader2, Plus, Trash2 } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import type { Guest, RedesignConstraint } from '../../types/redesign';
import { generateId } from '../../utils/ids';

interface GuestConstraintsCardProps {
  eventId: string;
  guests: Guest[];
  initialConstraints: RedesignConstraint[];
  onUpdated: () => Promise<void> | void;
}

export function GuestConstraintsCard({
  eventId,
  guests,
  initialConstraints,
  onUpdated,
}: GuestConstraintsCardProps) {
  const [constraints, setConstraints] = useState<RedesignConstraint[]>(initialConstraints);
  const [type, setType] = useState<'keep_apart' | 'feud'>('keep_apart');
  const [guestA, setGuestA] = useState('');
  const [guestB, setGuestB] = useState('');
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const guestName = (id: string) => guests.find((g) => g.id === id)?.name ?? id;

  const saveList = async (next: RedesignConstraint[]) => {
    setSaving(true);
    setErrorMsg(null);
    try {
      const saved = await redesignOrganiserApi.replaceConstraints(eventId, next);
      setConstraints(saved);
      await onUpdated();
    } catch (err) {
      setErrorMsg(getFriendlyErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleAdd = (e: FormEvent) => {
    e.preventDefault();
    if (!guestA || !guestB || guestA === guestB) {
      setErrorMsg('Select two different guests.');
      return;
    }
    const next: RedesignConstraint[] = [
      ...constraints,
      { id: generateId('c'), type, memberIds: [guestA, guestB] },
    ];
    setGuestA('');
    setGuestB('');
    void saveList(next);
  };

  return (
    <section
      aria-labelledby="constraints-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex items-center gap-2">
        <Ban className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
        <h2 id="constraints-heading" className="text-base font-semibold text-stone-900">
          Constraints (Keep apart / Feud)
        </h2>
      </div>
      <p className="mt-1 text-xs text-stone-600">
        <strong>Keep apart</strong> is a hard separation (never same table); <strong>Feud</strong>{' '}
        softly separates guests across the hall.
      </p>

      <form onSubmit={handleAdd} className="mt-4 grid gap-2.5 sm:grid-cols-4">
        <select
          aria-label="Constraint type"
          value={type}
          onChange={(e) => setType(e.target.value as 'keep_apart' | 'feud')}
          className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-medium text-stone-900"
        >
          <option value="keep_apart">Keep apart (hard)</option>
          <option value="feud">Feud (soft)</option>
        </select>

        <select
          aria-label="First guest"
          value={guestA}
          onChange={(e) => setGuestA(e.target.value)}
          className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs text-stone-900"
        >
          <option value="">Select guest A…</option>
          {guests.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>

        <select
          aria-label="Second guest"
          value={guestB}
          onChange={(e) => setGuestB(e.target.value)}
          className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs text-stone-900"
        >
          <option value="">Select guest B…</option>
          {guests.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>

        <button
          type="submit"
          disabled={saving || guests.length < 2}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-burgundy-700 px-3 py-2 text-xs font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
        >
          {saving ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          ) : (
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          <span>Add pair</span>
        </button>
      </form>

      {errorMsg && (
        <p role="alert" className="mt-2 text-xs text-red-700">
          {errorMsg}
        </p>
      )}

      {constraints.length > 0 && (
        <ul className="mt-4 space-y-2">
          {constraints.map((c) => (
            <li
              key={c.id}
              className="flex items-center justify-between gap-2 rounded-xl border border-stone-200 bg-ivory px-3.5 py-2 text-xs"
            >
              <span>
                <span className="mr-2 rounded-full bg-stone-200 px-2 py-0.5 text-[10px] font-bold uppercase text-stone-800">
                  {c.type === 'keep_apart' ? 'Keep apart' : 'Feud'}
                </span>
                <span className="font-semibold text-stone-900">{guestName(c.memberIds[0])}</span>
                {' ↔ '}
                <span className="font-semibold text-stone-900">{guestName(c.memberIds[1])}</span>
              </span>
              <button
                type="button"
                aria-label="Remove constraint"
                disabled={saving}
                onClick={() => void saveList(constraints.filter((x) => x.id !== c.id))}
                className="rounded-lg p-1 text-stone-400 hover:bg-red-50 hover:text-red-700"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
