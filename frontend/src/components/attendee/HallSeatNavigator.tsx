import { Accessibility, Compass, Flame, Navigation, Users } from 'lucide-react';
import { TAG_LABELS } from '../../config/env';
import type { AttendeeSeatAssignment, VenueHall } from '../../types/attendee';
import { TableArtwork, WEDDING_HALL_IMAGE } from '../plan/VenueFloorPlan';

interface HallSeatNavigatorProps {
  hall: VenueHall;
  assignment: AttendeeSeatAssignment | null;
}

export function HallSeatNavigator({ hall, assignment }: HallSeatNavigatorProps) {
  const isGuestInThisHall = Boolean(assignment && assignment.hallId === hall.id);
  const assignedTable = isGuestInThisHall
    ? hall.tables.find((t) => t.id === assignment?.tableId)
    : undefined;
  const isWeddingLayout = hall.blueprintUrl === WEDDING_HALL_IMAGE;

  return (
    <section
      aria-labelledby="hall-navigator-heading"
      className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-burgundy-700">
            <Navigation className="h-3.5 w-3.5" aria-hidden="true" />
            Hall Map &amp; Seat Navigation
          </span>
          <h2 id="hall-navigator-heading" className="mt-1 text-lg font-bold text-stone-900">
            {hall.name} — {hall.purpose}
          </h2>
          <p className="text-xs text-stone-600">{hall.floor}</p>
        </div>

        {isGuestInThisHall && assignment && (
          <div className="rounded-2xl border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-right">
            <p className="text-xs font-medium text-emerald-800">Assigned seat for {assignment.memberName}</p>
            <p className="text-base font-bold text-emerald-950">
              {assignment.tableLabel} · Seat {assignment.seatNumber} of {assignment.tableSeats}
            </p>
          </div>
        )}
      </div>

      <div className="mt-5 grid gap-6 lg:grid-cols-12">
        {/* Interactive Hall Floorplan with Animated Walking Path */}
        <div className="lg:col-span-8">
          <div className="relative overflow-hidden rounded-2xl border border-stone-300 bg-stone-100 select-none">
            <img
              src={hall.blueprintUrl}
              alt={`${hall.name} floor plan`}
              className="block h-auto w-full object-contain"
              draggable={false}
            />

            {/* Walking Path SVG Overlay */}
            {assignedTable && (
              <svg
                viewBox="0 0 100 100"
                preserveAspectRatio="none"
                className="pointer-events-none absolute inset-0 h-full w-full"
                aria-hidden="true"
              >
                <polyline
                  points={`${hall.entrancePoint.x * 100},${hall.entrancePoint.y * 100} ${hall.entrancePoint.x * 100},${assignedTable.position.y * 100} ${assignedTable.position.x * 100},${assignedTable.position.y * 100}`}
                  fill="none"
                  stroke="#781931"
                  strokeWidth="0.9"
                  strokeDasharray="2 1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            )}

            {/* Hall Entrance Marker */}
            {!isWeddingLayout && <div
              style={{
                left: `${hall.entrancePoint.x * 100}%`,
                top: `${hall.entrancePoint.y * 100}%`,
              }}
              className="absolute -translate-x-1/2 -translate-y-1/2"
            >
              <span className="inline-flex items-center gap-1 rounded-full border border-stone-700 bg-stone-900 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white shadow-md">
                Entrance
              </span>
            </div>}

            {/* Table Markers */}
            {hall.tables.map((table, index) => {
              const isAssigned = assignedTable?.id === table.id;
              const isWarm = table.tags.includes('warm');
              const isAcc = table.tags.includes('accessible');

              if (isWeddingLayout) {
                return (
                  <div key={table.id} title={table.label}
                    aria-label={`${table.label}${isAssigned ? ' — Your assigned table' : ''}`}
                    style={{ left: `${table.position.x * 100}%`, top: `${table.position.y * 100}%`, width: `${Math.min(6, 24 / Math.max(4, Math.ceil(hall.tables.length / 6)))}%` }}
                    className="absolute aspect-square -translate-x-1/2 -translate-y-1/2">
                    <TableArtwork label={String(index + 1)} selected={isAssigned} tags={table.tags} />
                  </div>
                );
              }

              return (
                <div
                  key={table.id}
                  style={{
                    left: `${table.position.x * 100}%`,
                    top: `${table.position.y * 100}%`,
                  }}
                  className="absolute -translate-x-1/2 -translate-y-1/2"
                >
                  {isAssigned && (
                    <span
                      className="absolute inset-0 -m-2 animate-ping rounded-full bg-emerald-400/50"
                      aria-hidden="true"
                    />
                  )}
                  <div className="relative flex flex-col items-center">
                    <div
                      aria-label={`${table.label}${isAssigned ? ' — Your assigned table' : ''}`}
                      className={`flex h-9 w-9 items-center justify-center rounded-full border-2 text-xs font-bold shadow-md transition ${
                        isAssigned
                          ? 'scale-125 border-white bg-emerald-600 text-white ring-4 ring-emerald-200'
                          : isWarm
                            ? 'border-amber-200 bg-amber-600 text-white opacity-85'
                            : isAcc
                              ? 'border-sky-200 bg-sky-700 text-white opacity-85'
                              : 'border-white bg-stone-700 text-white opacity-80'
                      }`}
                    >
                      {index + 1}
                    </div>
                    {isAssigned && assignment && (
                      <span className="mt-1.5 whitespace-nowrap rounded-full border border-emerald-700 bg-emerald-900 px-2.5 py-0.5 text-[11px] font-bold text-white shadow-md">
                        {assignment.memberName} · Seat {assignment.seatNumber}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Step-by-Step Navigation + Table Details */}
        <div className="space-y-4 lg:col-span-4">
          <div className="rounded-2xl border border-stone-200 bg-ivory p-4">
            <h3 className="flex items-center gap-2 text-sm font-bold text-stone-900">
              <Compass className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
              <span>How to reach your seat</span>
            </h3>
            {isGuestInThisHall && assignment ? (
              <ol className="mt-3 space-y-2.5 text-xs text-stone-700">
                {assignment.navigationSteps.map((step, idx) => (
                  <li key={step} className="flex items-start gap-2.5">
                    <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-burgundy-700 text-[11px] font-bold text-white">
                      {idx + 1}
                    </span>
                    <span className="leading-relaxed">{step}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="mt-2 text-xs leading-relaxed text-stone-600">
                {hall.directionsFromEntrance}
              </p>
            )}
          </div>

          {isGuestInThisHall && assignment && (
            <>
              {assignment.tableTags.length > 0 && (
                <div className="rounded-2xl border border-stone-200 bg-white p-4">
                  <p className="text-xs font-semibold text-stone-700">Table comfort features</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {assignment.tableTags.includes('warm') && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-3 py-1 text-xs font-medium text-amber-950">
                        <Flame className="h-3.5 w-3.5" aria-hidden="true" />
                        {TAG_LABELS.warm}
                      </span>
                    )}
                    {assignment.tableTags.includes('accessible') && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-3 py-1 text-xs font-medium text-sky-950">
                        <Accessibility className="h-3.5 w-3.5" aria-hidden="true" />
                        {TAG_LABELS.accessible}
                      </span>
                    )}
                  </div>
                </div>
              )}

              <div className="rounded-2xl border border-stone-200 bg-white p-4">
                <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-stone-600">
                  <Users className="h-3.5 w-3.5 text-burgundy-700" aria-hidden="true" />
                  <span>Seated at {assignment.tableLabel}</span>
                </h3>
                <ul className="mt-2.5 space-y-1.5 text-xs">
                  {assignment.tablemates.map((mate) => {
                    const isSelf = mate.memberId === assignment.memberId;
                    return (
                      <li
                        key={mate.memberId}
                        className={`flex items-center justify-between rounded-lg px-2.5 py-1.5 ${
                          isSelf
                            ? 'bg-emerald-50 font-bold text-emerald-950 ring-1 ring-emerald-200'
                            : 'text-stone-700'
                        }`}
                      >
                        <span>
                          {mate.name}
                          {isSelf ? ' (You)' : ''}
                        </span>
                        <span className="tabular-nums text-stone-500">Seat {mate.seatNumber}</span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
