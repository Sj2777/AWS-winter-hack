import { useState, type FormEvent } from 'react';
import { ArrowLeft, Delete, Loader2, Lock } from 'lucide-react';
import type { DirectoryEntry } from '../../types/redesign';

interface GuestPinLoginProps {
  guest: DirectoryEntry;
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onSubmitPin: (pin: string) => Promise<void> | void;
}

const PAD_DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

export function GuestPinLogin({
  guest,
  submitting,
  error,
  onBack,
  onSubmitPin,
}: GuestPinLoginProps) {
  const [pin, setPin] = useState('');

  const appendDigit = (digit: string) => {
    setPin((prev) => (prev.length < 4 ? prev + digit : prev));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (pin.length !== 4) return;
    void onSubmitPin(pin);
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <div className="flex items-center justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-burgundy-700">
            Log in with PIN
          </p>
          <h2 className="text-lg font-bold text-stone-900">{guest.name}</h2>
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
        <label htmlFor="guest-pin-input" className="block text-sm font-medium text-stone-800">
          Enter your 4-digit PIN
        </label>
        <input
          id="guest-pin-input"
          type="password"
          inputMode="numeric"
          pattern="\d{4}"
          maxLength={4}
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 4))}
          placeholder="••••"
          autoComplete="one-time-code"
          className="mt-1.5 w-full rounded-2xl border border-stone-300 px-4 py-3 text-center font-mono text-2xl font-bold tracking-[0.5em] text-stone-900 focus:border-burgundy-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-burgundy-700"
          required
        />
      </div>

      {/* Tap-friendly mobile PIN pad */}
      <div className="mx-auto grid max-w-[240px] grid-cols-3 gap-2">
        {PAD_DIGITS.map((d) => (
          <button
            key={d}
            type="button"
            onClick={() => appendDigit(d)}
            className="rounded-xl border border-stone-200 bg-ivory py-3 text-base font-semibold text-stone-900 transition hover:bg-stone-100 active:scale-95"
          >
            {d}
          </button>
        ))}
        <button
          type="button"
          onClick={() => setPin('')}
          className="rounded-xl border border-stone-200 bg-white py-3 text-xs font-medium text-stone-600 hover:bg-stone-50"
        >
          Clear
        </button>
        <button
          type="button"
          onClick={() => appendDigit('0')}
          className="rounded-xl border border-stone-200 bg-ivory py-3 text-base font-semibold text-stone-900 transition hover:bg-stone-100 active:scale-95"
        >
          0
        </button>
        <button
          type="button"
          aria-label="Backspace"
          onClick={() => setPin((prev) => prev.slice(0, -1))}
          className="flex items-center justify-center rounded-xl border border-stone-200 bg-white py-3 text-stone-600 hover:bg-stone-50"
        >
          <Delete className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {error && (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">
          {error}
        </p>
      )}

      <button
        type="submit"
        disabled={submitting || pin.length !== 4}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800 disabled:opacity-50"
      >
        {submitting ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        ) : (
          <Lock className="h-4 w-4" aria-hidden="true" />
        )}
        <span>Unlock my seating pass</span>
      </button>
    </form>
  );
}
