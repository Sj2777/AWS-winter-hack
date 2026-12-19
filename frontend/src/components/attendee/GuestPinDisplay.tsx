import { useState } from 'react';
import { ArrowRight, Check, Copy, KeyRound } from 'lucide-react';

interface GuestPinDisplayProps {
  guestName: string;
  pin: string;
  subtitle?: string;
  onContinue: () => void;
}

export function GuestPinDisplay({
  guestName,
  pin,
  subtitle,
  onContinue,
}: GuestPinDisplayProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(pin);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard may be unavailable; PIN is already visible on screen.
    }
  };

  return (
    <div className="space-y-5 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-800">
        <KeyRound className="h-6 w-6" aria-hidden="true" />
      </div>

      <div>
        <h2 className="text-xl font-bold text-stone-900">Your 4-digit PIN</h2>
        <p className="mt-1 text-sm text-stone-600">
          Hi <span className="font-semibold text-stone-900">{guestName}</span>, save this PIN—you
          will need it to edit from another device.
        </p>
        {subtitle && <p className="mt-1 text-xs text-amber-800">{subtitle}</p>}
      </div>

      <div
        aria-label="Your 4-digit PIN"
        className="mx-auto inline-flex items-center gap-3 rounded-2xl border-2 border-burgundy-200 bg-burgundy-50 px-6 py-4"
      >
        <span className="font-mono text-3xl font-bold tracking-[0.35em] text-burgundy-900 tabular-nums">
          {pin}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded-xl border border-burgundy-200 bg-white px-2.5 py-1.5 text-xs font-medium text-burgundy-800 hover:bg-burgundy-100"
        >
          {copied ? (
            <>
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
              Copied
            </>
          ) : (
            <>
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
              Copy
            </>
          )}
        </button>
      </div>

      <p className="text-xs text-stone-500">
        This PIN is shown only once. Take a screenshot or write it down before continuing.
      </p>

      <button
        type="button"
        onClick={onContinue}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800"
      >
        <span>Continue</span>
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
