import { ArrowRight, Building2, Compass, Sparkles } from 'lucide-react';
import type { VenueHall } from '../../types/attendee';

interface BuildingHallsDirectoryProps {
  venueName: string;
  halls: VenueHall[];
  liveHallId: string;
  selectedHallId: string;
  assignedHallId?: string;
  assignedTableLabel?: string;
  onSelectHall: (hallId: string) => void;
}

export function BuildingHallsDirectory({
  venueName,
  halls,
  liveHallId,
  selectedHallId,
  assignedHallId,
  assignedTableLabel,
  onSelectHall,
}: BuildingHallsDirectoryProps) {
  return (
    <section
      aria-labelledby="halls-directory-heading"
      className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2
            id="halls-directory-heading"
            className="flex items-center gap-2 text-base font-semibold text-stone-900"
          >
            <Building2 className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
            <span>{venueName} — Venue Halls ({halls.length})</span>
          </h2>
          <p className="mt-0.5 text-xs text-stone-600">
            The hall hosting the current celebration is highlighted. Select a hall to inspect its
            floor map and walking directions.
          </p>
        </div>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-3">
        {halls.map((hall) => {
          const isLiveHall = hall.id === liveHallId;
          const isSelected = hall.id === selectedHallId;
          const hasGuestSeat = hall.id === assignedHallId;

          return (
            <button
              key={hall.id}
              type="button"
              onClick={() => onSelectHall(hall.id)}
              aria-pressed={isSelected}
              className={`flex flex-col justify-between rounded-2xl border p-4 text-left transition ${
                isSelected
                  ? 'border-burgundy-700 bg-burgundy-50/50 ring-2 ring-burgundy-200 shadow-sm'
                  : isLiveHall
                    ? 'border-amber-400 bg-amber-50/50'
                    : 'border-stone-200 bg-ivory/40 hover:border-stone-300 hover:bg-white'
              }`}
            >
              <div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {isLiveHall && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-burgundy-700 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                      <Sparkles className="h-3 w-3" aria-hidden="true" />
                      Current event here
                    </span>
                  )}
                  {hasGuestSeat && assignedTableLabel && (
                    <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-900">
                      Your seat: {assignedTableLabel}
                    </span>
                  )}
                </div>

                <h3 className="mt-2.5 text-base font-bold text-stone-900">{hall.name}</h3>
                <p className="text-xs font-semibold text-burgundy-700">{hall.purpose}</p>
                <p className="mt-1 text-xs text-stone-500">{hall.floor}</p>

                <div className="mt-3 flex items-start gap-2 rounded-xl bg-white/80 p-2.5 text-xs text-stone-700 ring-1 ring-stone-200/70">
                  <Compass className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden="true" />
                  <span>{hall.directionsFromEntrance}</span>
                </div>
              </div>

              <div className="mt-3 flex items-center justify-between text-xs font-semibold text-burgundy-800">
                <span>{hall.tables.length} tables</span>
                <span className="inline-flex items-center gap-1">
                  {isSelected ? 'Viewing hall map' : 'View hall & seat'}
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
