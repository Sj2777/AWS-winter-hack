import { CheckCircle2, Clock, MapPin, Radio } from 'lucide-react';
import type { EventScheduleItem, VenueHall } from '../../types/attendee';

interface EventTimetableProps {
  schedule: EventScheduleItem[];
  halls: VenueHall[];
  selectedScheduleId: string;
  liveScheduleId: string;
  onSelectScheduleItem: (item: EventScheduleItem) => void;
}

export function EventTimetable({
  schedule,
  halls,
  selectedScheduleId,
  liveScheduleId,
  onSelectScheduleItem,
}: EventTimetableProps) {
  const hallMap = new Map(halls.map((h) => [h.id, h]));

  return (
    <section
      aria-labelledby="timetable-heading"
      className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="timetable-heading" className="text-base font-semibold text-stone-900">
            Event Timetable
          </h2>
          <p className="mt-0.5 text-xs text-stone-600">
            The current celebration is highlighted. Tap any part to preview its hall.
          </p>
        </div>
      </div>

      <ol className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {schedule.map((item) => {
          const isLive = item.id === liveScheduleId;
          const isSelected = item.id === selectedScheduleId;
          const hall = hallMap.get(item.hallId);

          return (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onSelectScheduleItem(item)}
                aria-pressed={isSelected}
                className={`flex h-full w-full flex-col justify-between rounded-2xl border p-4 text-left transition ${
                  isLive
                    ? 'border-burgundy-600 bg-burgundy-50/70 ring-2 ring-burgundy-200'
                    : isSelected
                      ? 'border-amber-400 bg-amber-50/60'
                      : 'border-stone-200 bg-ivory/50 hover:border-stone-300 hover:bg-white'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    {isLive ? (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-burgundy-700 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                        <Radio className="h-3 w-3 animate-pulse" aria-hidden="true" />
                        Happening now
                      </span>
                    ) : item.status === 'completed' ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-stone-200 px-2 py-0.5 text-[11px] font-medium text-stone-700">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Completed
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-900">
                        <Clock className="h-3 w-3" aria-hidden="true" />
                        Upcoming
                      </span>
                    )}
                  </div>

                  <h3 className="mt-2.5 text-sm font-bold text-stone-900">{item.title}</h3>
                  <p className="mt-0.5 text-xs font-medium text-stone-600">{item.timeRange}</p>
                  <p className="mt-2 text-xs leading-relaxed text-stone-600">{item.description}</p>
                </div>

                {hall && (
                  <div className="mt-3 flex items-center gap-1.5 border-t border-stone-200/70 pt-2.5 text-xs font-semibold text-burgundy-800">
                    <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span className="truncate">{hall.name}</span>
                  </div>
                )}
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
