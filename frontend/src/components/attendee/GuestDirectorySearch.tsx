import { useMemo, useState } from 'react';
import { CheckCircle2, Search, UserCheck, UserPlus } from 'lucide-react';
import type { DirectoryEntry } from '../../types/redesign';

interface GuestDirectorySearchProps {
  directory: DirectoryEntry[];
  allowClaim: boolean;
  onSelectUnclaimed: (entry: DirectoryEntry) => void;
  onSelectClaimed: (entry: DirectoryEntry) => void;
  onRequestWalkin?: () => void;
}

export function GuestDirectorySearch({
  directory,
  allowClaim,
  onSelectUnclaimed,
  onSelectClaimed,
  onRequestWalkin,
}: GuestDirectorySearchProps) {
  const [query, setQuery] = useState('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = allowClaim ? directory : directory.filter((d) => d.claimed);
    if (!q) return list;
    return list.filter((d) => d.name.toLowerCase().includes(q));
  }, [directory, query, allowClaim]);

  return (
    <div className="space-y-4">
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
          aria-hidden="true"
        />
        <input
          type="search"
          aria-label="Search your name"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Type your name to find yourself…"
          className="w-full rounded-2xl border border-stone-300 bg-white py-3 pl-10 pr-4 text-base text-stone-900 shadow-xs focus:border-burgundy-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-burgundy-700"
        />
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-stone-300 bg-ivory/70 p-6 text-center">
          <p className="text-sm font-medium text-stone-800">
            {allowClaim
              ? 'No matching name found on the guest list.'
              : 'No matching filled guest found.'}
          </p>
          {allowClaim && onRequestWalkin && (
            <button
              type="button"
              onClick={onRequestWalkin}
              className="mt-3 inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-burgundy-800"
            >
              <UserPlus className="h-4 w-4" aria-hidden="true" />
              <span>Not on the list? Request a walk-in seat</span>
            </button>
          )}
        </div>
      ) : (
        <ul className="max-h-80 space-y-2 overflow-y-auto pr-1" aria-label="Guest directory">
          {filtered.map((entry) => (
            <li key={entry.guestId}>
              <button
                type="button"
                onClick={() =>
                  entry.claimed ? onSelectClaimed(entry) : onSelectUnclaimed(entry)
                }
                className="flex w-full items-center justify-between gap-3 rounded-2xl border border-stone-200 bg-white px-4 py-3.5 text-left transition hover:border-burgundy-300 hover:bg-burgundy-50/40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-burgundy-700 active:scale-[0.99]"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold text-stone-900">{entry.name}</p>
                  <p className="text-xs text-stone-500">Age {entry.age}</p>
                </div>
                {entry.claimed ? (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-900">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Filled
                  </span>
                ) : (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-burgundy-50 px-2.5 py-1 text-xs font-semibold text-burgundy-800">
                    <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    Tap to fill
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}

      {allowClaim && onRequestWalkin && filtered.length > 0 && (
        <div className="border-t border-stone-200 pt-3 text-center">
          <button
            type="button"
            onClick={onRequestWalkin}
            className="text-xs font-semibold text-burgundy-700 hover:underline"
          >
            Name not on the list? Request a walk-in seat
          </button>
        </div>
      )}
    </div>
  );
}
