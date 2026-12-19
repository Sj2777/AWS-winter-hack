import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertCircle, Armchair, Loader2, Users } from 'lucide-react';
import { redesignGuestApi } from '../../api/attendeeApi';
import { getFriendlyErrorMessage, RedesignApiError } from '../../api/errorMapping';
import { WEDDING_HALL_IMAGE } from '../plan/VenueFloorPlan';
import type {
  AttendeeSeatAssignment,
  EventScheduleItem,
  VenueHall,
} from '../../types/attendee';
import type { EventPhase, Guest, RedesignPublicOverview } from '../../types/redesign';
import { BuildingHallsDirectory } from './BuildingHallsDirectory';
import { EventTimetable } from './EventTimetable';
import { HallSeatNavigator } from './HallSeatNavigator';

interface PublishedSeatViewProps {
  eventId: string;
  token: string;
  phase: EventPhase;
  guest: Guest;
  overview: RedesignPublicOverview;
  onAuthError: (err: unknown) => boolean;
}

function buildFallbackVenue(
  overview: RedesignPublicOverview,
  assignedTableId?: string,
  assignedTableLabel?: string,
): { venueName: string; halls: VenueHall[]; schedule: EventScheduleItem[] } {
  const tableId = assignedTableId || 't_000001';
  const tableLabel = assignedTableLabel || 'Table 1';
  const halls: VenueHall[] = [
    {
      id: 'hall_wedding',
      name: 'Main Wedding Hall',
      purpose: 'Pheras & Seating',
      floor: 'Ground Floor',
      directionsFromEntrance: 'Walk straight from the main entrance toward the Mandap.',
      entrancePoint: { x: 0.5, y: 0.92 },
      blueprintUrl: overview.blueprintUrl || WEDDING_HALL_IMAGE,
      tables: [
        {
          id: tableId,
          label: tableLabel,
          seats: overview.maxTableSeats ?? 10,
          tags: [],
          position: { x: 0.5, y: 0.5 },
        },
      ],
    },
  ];
  const schedule: EventScheduleItem[] = [
    {
      id: 'sched_main',
      title: overview.eventName,
      timeRange: 'Main Celebration',
      hallId: 'hall_wedding',
      description: 'Main wedding seating & celebration.',
      status: 'live',
    },
  ];
  return {
    venueName: `${overview.eventName} Venue`,
    halls,
    schedule,
  };
}

export function PublishedSeatView({
  eventId,
  token,
  phase,
  guest,
  overview,
  onAuthError,
}: PublishedSeatViewProps) {
  const [selectedHallId, setSelectedHallId] = useState<string>('hall_wedding');
  const [selectedScheduleId, setSelectedScheduleId] = useState<string>('sched_main');

  const seatQuery = useQuery({
    queryKey: ['redesignSeat', eventId, token, phase],
    queryFn: async () => {
      try {
        return await redesignGuestApi.getSeat(eventId, token);
      } catch (err) {
        onAuthError(err);
        throw err;
      }
    },
    enabled: phase === 'published',
    retry: false,
  });

  const fallbackVenue = useMemo(
    () =>
      buildFallbackVenue(
        overview,
        seatQuery.data?.tableId,
        seatQuery.data?.tableLabel,
      ),
    [overview, seatQuery.data?.tableId, seatQuery.data?.tableLabel],
  );

  if (phase !== 'published') {
    return (
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <Armchair className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
          <h2 className="text-base font-bold text-stone-900">Your seat</h2>
        </div>
        <p className="mt-2 text-sm text-stone-600">Seating will be published soon.</p>
      </div>
    );
  }

  if (seatQuery.isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
        <Loader2 className="h-5 w-5 animate-spin text-burgundy-700" aria-hidden="true" />
        <span className="text-sm text-stone-600">Loading your seat…</span>
      </div>
    );
  }

  if (seatQuery.isError) {
    if (
      seatQuery.error instanceof RedesignApiError &&
      seatQuery.error.code === 'not_published'
    ) {
      return (
        <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-bold text-stone-900">Your seat</h2>
          <p className="mt-2 text-sm text-stone-600">Seating will be published soon.</p>
        </div>
      );
    }
    return (
      <div className="rounded-3xl border border-red-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2 text-red-700">
          <AlertCircle className="h-5 w-5" aria-hidden="true" />
          <h2 className="text-base font-bold">Could not load seat</h2>
        </div>
        <p className="mt-1 text-sm text-stone-600">{getFriendlyErrorMessage(seatQuery.error)}</p>
      </div>
    );
  }

  const seat = seatQuery.data;
  if (!seat) return null;

  if (seat.status === 'rejected') {
    return (
      <div className="rounded-3xl border border-red-200 bg-red-50 p-6 shadow-sm">
        <h2 className="text-base font-bold text-red-900">Your seat</h2>
        <p className="mt-2 text-sm text-red-800">Your request was not approved.</p>
      </div>
    );
  }

  if (seat.status === 'unseated') {
    return (
      <div className="rounded-3xl border border-amber-200 bg-amber-50 p-6 shadow-sm">
        <h2 className="text-base font-bold text-amber-950">Your seat</h2>
        <p className="mt-2 text-sm text-amber-900">
          No seat assigned yet, please contact the organiser.
        </p>
      </div>
    );
  }

  const activeHall =
    fallbackVenue.halls.find((h) => h.id === selectedHallId) ?? fallbackVenue.halls[0]!;
  const mappedAssignment: AttendeeSeatAssignment = {
    memberId: guest.id,
    memberName: guest.name,
    familyId: guest.clusterId ?? guest.id,
    familyName: 'Your group',
    age: guest.age,
    uncertain: false,
    wheelchair: guest.wheelchair,
    hallId: activeHall.id,
    tableId: seat.tableId ?? activeHall.tables[0]?.id ?? 't_000001',
    tableLabel: seat.tableLabel ?? 'Table 1',
    seatNumber: 1,
    tableSeats: overview.maxTableSeats ?? 10,
    tableTags: [],
    tablemates: (seat.tablemates ?? []).map((tm, idx) => ({
      memberId: `tm_${idx}`,
      name: tm.name,
      familyName: '',
      seatNumber: idx + 2,
    })),
    navigationSteps: [activeHall.directionsFromEntrance],
  };

  return (
    <div className="space-y-4">
      <div className="rounded-3xl border border-emerald-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2 text-emerald-800">
          <Armchair className="h-5 w-5" aria-hidden="true" />
          <span className="text-xs font-semibold uppercase tracking-wide">Your table</span>
        </div>
        <h2 className="mt-1 text-2xl font-bold text-stone-900">
          {seat.tableLabel ?? seat.tableId}
        </h2>

        <div className="mt-4 rounded-2xl bg-ivory p-4">
          <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-stone-600">
            <Users className="h-3.5 w-3.5 text-burgundy-700" aria-hidden="true" />
            Tablemates ({seat.tablemates?.length ?? 0})
          </p>
          {seat.tablemates && seat.tablemates.length > 0 ? (
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {seat.tablemates.map((tm, idx) => (
                <li
                  key={`${tm.name}-${idx}`}
                  className="rounded-full border border-stone-200 bg-white px-3 py-1 text-xs font-medium text-stone-800"
                >
                  {tm.name}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1.5 text-xs text-stone-500">No other guests listed at this table yet.</p>
          )}
        </div>
      </div>

      <HallSeatNavigator hall={activeHall} assignment={mappedAssignment} />

      <BuildingHallsDirectory
        venueName={fallbackVenue.venueName}
        halls={fallbackVenue.halls}
        liveHallId={activeHall.id}
        selectedHallId={activeHall.id}
        assignedHallId={activeHall.id}
        assignedTableLabel={seat.tableLabel}
        onSelectHall={(id) => setSelectedHallId(id)}
      />

      <EventTimetable
        schedule={fallbackVenue.schedule}
        halls={fallbackVenue.halls}
        selectedScheduleId={selectedScheduleId}
        liveScheduleId={fallbackVenue.schedule[0]!.id}
        onSelectScheduleItem={(item) => {
          setSelectedScheduleId(item.id);
          setSelectedHallId(item.hallId);
        }}
      />
    </div>
  );
}
