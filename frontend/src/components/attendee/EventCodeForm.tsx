import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, Hash } from 'lucide-react';

interface EventCodeFormProps {
  compact?: boolean;
}

function normalizeEventCode(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^e_[A-Za-z0-9]{6,32}$/.test(trimmed)) return trimmed;
  if (/^[A-Za-z0-9]{6,32}$/.test(trimmed)) return `e_${trimmed}`;
  return null;
}

export function EventCodeForm({ compact = false }: EventCodeFormProps) {
  const [code, setCode] = useState('');
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const normalized = normalizeEventCode(code);
    if (!normalized) {
      setError('Enter a valid event code (e.g., e_9f2c1a7b).');
      return;
    }
    setError(null);
    navigate(`/attend/${normalized}`);
  };

  return (
    <form onSubmit={handleSubmit} className={compact ? 'space-y-2' : 'space-y-3'}>
      <label
        htmlFor="event-code-input"
        className="block text-sm font-semibold text-stone-900"
      >
        Attending an event? Enter event code
      </label>
      <div className="flex flex-wrap gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Hash
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
            aria-hidden="true"
          />
          <input
            id="event-code-input"
            type="text"
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              setError(null);
            }}
            placeholder="e.g., e_9f2c1a7b"
            className="w-full rounded-xl border border-stone-300 bg-white py-2.5 pl-9 pr-3 font-mono text-sm text-stone-900 focus:border-burgundy-700"
          />
        </div>
        <button
          type="submit"
          className="inline-flex items-center gap-1.5 rounded-xl border border-burgundy-700 bg-burgundy-50 px-4 py-2.5 text-sm font-semibold text-burgundy-800 transition hover:bg-burgundy-100"
        >
          <span>Join with code</span>
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {error && (
        <p role="alert" className="text-xs font-medium text-red-700">
          {error}
        </p>
      )}
    </form>
  );
}
