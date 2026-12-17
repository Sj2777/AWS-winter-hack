import React, { useMemo, useState } from 'react';
import { ArrowRight, Calendar, MapPin, Search, Sparkles, UserCheck } from 'lucide-react';
import type { PublicEventOverview } from '../../types/attendee';

interface AttendeeNameGateProps {
  overview: PublicEventOverview;
  onSelectGuest: (memberId: string) => void;
}

export function AttendeeNameGate({ overview, onSelectGuest }: AttendeeNameGateProps) {
  const [nameInput, setNameInput] = useState('');
  const [error, setError] = useState<string | null>(null);

  const normalized = nameInput.trim().toLowerCase();

  const matches = useMemo(() => {
    if (!normalized) return [];
    return overview.guestDirectory
      .filter(
        (g) =>
          g.name.toLowerCase().includes(normalized) ||
          g.familyName.toLowerCase().includes(normalized),
      )
      .slice(0, 8);
  }, [overview.guestDirectory, normalized]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!normalized) {
      setError('Please enter your name to find your table and hall.');
      return;
    }

    const exact = overview.guestDirectory.filter(
      (g) => g.name.toLowerCase() === normalized,
    );
    if (exact.length === 1 && exact[0]) {
      setError(null);
      onSelectGuest(exact[0].memberId);
      return;
    }

    if (matches.length === 1 && matches[0]) {
      setError(null);
      onSelectGuest(matches[0].memberId);
      return;
    }

    if (matches.length > 1) {
      setError('Multiple guests match — tap your name from the list below.');
      return;
    }

    setError('We could not find that name on the guest list. Try your first or last name.');
  };

  return (
    <div className="mx-auto max-w-xl px-4 py-10 sm:py-16">
      <div className="overflow-hidden rounded-3xl border border-stone-200 bg-white shadow-lg">
        <div className="bg-gradient-to-r from-burgundy-800 via-burgundy-700 to-marigold-600 px-6 py-7 text-white sm:px-8">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold">
            <Sparkles className="h-3.5 w-3.5 text-marigold-200" aria-hidden="true" />
            QR Guest Check-In · No login needed
          </span>
          <h1 className="mt-3 text-2xl font-bold tracking-tight sm:text-3xl">
            {overview.eventName}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-burgundy-100">
            {overview.eventDate && (
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {overview.eventDate}
              </span>
            )}
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              {overview.venueName}
            </span>
          </div>
        </div>

        <div className="p-6 sm:p-8">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label
                htmlFor="attendee-name-input"
                className="block text-sm font-semibold text-stone-900"
              >
                Enter your name to view the live schedule &amp; find your seat
              </label>
              <div className="relative mt-2">
                <Search
                  className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
                  aria-hidden="true"
                />
                <input
                  id="attendee-name-input"
                  type="text"
                  value={nameInput}
                  onChange={(e) => {
                    setNameInput(e.target.value);
                    setError(null);
                  }}
                  placeholder="e.g., Ramesh Sharma"
                  autoComplete="name"
                  className="w-full rounded-xl border border-stone-300 py-3 pl-10 pr-4 text-sm text-stone-900 focus:border-burgundy-700"
                />
              </div>
            </div>

            {error && (
              <p role="alert" className="text-xs font-medium text-red-700">
                {error}
              </p>
            )}

            {matches.length > 0 && (
              <div
                aria-label="Matching guests"
                className="divide-y divide-stone-100 overflow-hidden rounded-xl border border-stone-200 bg-ivory/60"
              >
                {matches.map((guest) => (
                  <button
                    key={guest.memberId}
                    type="button"
                    onClick={() => onSelectGuest(guest.memberId)}
                    className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left text-sm transition hover:bg-burgundy-50"
                  >
                    <div>
                      <p className="font-semibold text-stone-900">{guest.name}</p>
                      <p className="text-xs text-stone-600">{guest.familyName} family</p>
                    </div>
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-burgundy-700">
                      <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      Select
                    </span>
                  </button>
                ))}
              </div>
            )}

            <button
              type="submit"
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800"
            >
              <span>Find my hall &amp; seat</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </form>

          {overview.guestDirectory.length > 0 && (
            <div className="mt-6 border-t border-stone-100 pt-4">
              <p className="text-xs text-stone-500">
                Quick demo tap:{' '}
                {overview.guestDirectory.slice(0, 3).map((g, idx) => (
                  <React.Fragment key={g.memberId}>
                    {idx > 0 && ' · '}
                    <button
                      type="button"
                      onClick={() => onSelectGuest(g.memberId)}
                      className="font-medium text-burgundy-700 hover:underline"
                    >
                      {g.name}
                    </button>
                  </React.Fragment>
                ))}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
