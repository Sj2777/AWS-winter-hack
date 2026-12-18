import { useEffect, useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  Clock,
  Heart,
  Loader2,
  MapPin,
  Radio,
  RefreshCw,
} from 'lucide-react';
import { attendeeApi } from '../api/attendeeApi';
import { AttendeeConstraintsStep } from '../components/attendee/AttendeeConstraintsStep';
import { AttendeeNameGate } from '../components/attendee/AttendeeNameGate';
import { AttendeeRsvpForm } from '../components/attendee/AttendeeRsvpForm';
import { BuildingHallsDirectory } from '../components/attendee/BuildingHallsDirectory';
import { EventCodeForm } from '../components/attendee/EventCodeForm';
import { EventTimetable } from '../components/attendee/EventTimetable';
import { HallSeatNavigator } from '../components/attendee/HallSeatNavigator';
import type { AttendeeRsvpSubmission } from '../types/attendee';

export function AttendeeDashboardPage() {
  const { eventId = '' } = useParams<{ eventId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedMemberId = searchParams.get('guest') ?? '';

  const [entryMode, setEntryMode] = useState<'rsvp' | 'lookup'>('rsvp');
  const [rsvpDraft, setRsvpDraft] = useState<Omit<AttendeeRsvpSubmission, 'specialNote'> | null>(
    null,
  );
  const [rsvpSubmission, setRsvpSubmission] = useState<AttendeeRsvpSubmission | null>(null);
  const [savingRsvp, setSavingRsvp] = useState(false);
  const [rsvpError, setRsvpError] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const [liveScheduleOverrideId, setLiveScheduleOverrideId] = useState<string | null>(null);
  const [selectedScheduleId, setSelectedScheduleId] = useState<string | null>(null);
  const [selectedHallId, setSelectedHallId] = useState<string | null>(null);

  const overviewQuery = useQuery({
    queryKey: ['publicEventOverview', eventId],
    queryFn: () => attendeeApi.getPublicEventOverview(eventId),
    enabled: Boolean(eventId),
  });

  const overview = overviewQuery.data;

  const defaultLiveItem = useMemo(() => {
    if (!overview) return undefined;
    return overview.schedule.find((s) => s.status === 'live') ?? overview.schedule[0];
  }, [overview]);

  const effectiveLiveId = liveScheduleOverrideId ?? defaultLiveItem?.id ?? '';
  const liveItem = overview?.schedule.find((s) => s.id === effectiveLiveId) ?? defaultLiveItem;
  const effectiveSelectedScheduleId = selectedScheduleId ?? liveItem?.id ?? '';
  const activeHallId = selectedHallId ?? liveItem?.hallId ?? overview?.halls[0]?.id ?? '';

  useEffect(() => {
    if (liveItem && !selectedHallId) {
      setSelectedHallId(liveItem.hallId);
    }
  }, [liveItem, selectedHallId]);

  const seatQuery = useQuery({
    queryKey: ['publicGuestSeat', eventId, selectedMemberId, activeHallId],
    queryFn: () => attendeeApi.lookupGuestSeat(eventId, selectedMemberId, activeHallId),
    enabled: Boolean(eventId && selectedMemberId && activeHallId && !rsvpSubmission),
  });

  if (!eventId) {
    return (
      <div className="mx-auto max-w-lg px-4 py-14 sm:py-20">
        <div className="rounded-3xl border border-stone-200 bg-white p-8 shadow-sm">
          <h1 className="text-2xl font-bold text-stone-900">Guest Check-In</h1>
          <p className="mt-1.5 text-sm text-stone-600">
            Scan your wedding QR code or enter the event code shared by your host.
          </p>
          <div className="mt-6">
            <EventCodeForm />
          </div>
        </div>
      </div>
    );
  }

  if (overviewQuery.isLoading) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-stone-700">
        <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
        <p className="text-sm font-medium">Loading event guide…</p>
      </div>
    );
  }

  if (overviewQuery.isError || !overview) {
    return (
      <div className="mx-auto my-16 max-w-md rounded-2xl border border-red-200 bg-white p-8 text-center">
        <AlertCircle className="mx-auto h-9 w-9 text-red-600" aria-hidden="true" />
        <h1 className="mt-3 text-lg font-bold text-stone-900">Event not found</h1>
        <p className="mt-1 text-sm text-stone-600">
          This QR code may be expired or invalid. Please ask an organiser at the welcome desk.
        </p>
        <Link
          to="/"
          className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Home</span>
        </Link>
      </div>
    );
  }

  if (!selectedMemberId && !rsvpSubmission) {
    if (entryMode === 'lookup') {
      return (
        <div>
          <AttendeeNameGate
            overview={overview}
            onSelectGuest={(memberId) => {
              setSearchParams({ guest: memberId });
            }}
          />
          <div className="pb-10 text-center">
            <button
              type="button"
              onClick={() => setEntryMode('rsvp')}
              className="text-xs font-semibold text-burgundy-700 hover:underline"
            >
              New guest? Fill out the WhatsApp RSVP &amp; family form instead
            </button>
          </div>
        </div>
      );
    }

    if (rsvpDraft) {
      return (
        <AttendeeConstraintsStep
          eventName={overview.eventName}
          rsvpDraft={rsvpDraft}
          saving={savingRsvp}
          saveError={rsvpError}
          onBack={() => setRsvpDraft(null)}
          onSubmitRsvp={async (submission) => {
            if (savingRsvp) return;
            setSavingRsvp(true);
            setRsvpError(null);
            try {
              await attendeeApi.submitRsvp(eventId, submission);
              await queryClient.invalidateQueries({ queryKey: ['publicEventOverview', eventId] });
              setRsvpSubmission(submission);
              setRsvpDraft(null);
            } catch {
              setRsvpError('Your RSVP could not be saved. Please try again.');
            } finally {
              setSavingRsvp(false);
            }
          }}
        />
      );
    }

    return (
      <div>
        <AttendeeRsvpForm
          overview={overview}
          onContinueToConstraints={(draft) => setRsvpDraft(draft)}
        />
        <div className="pb-10 text-center">
          <button
            type="button"
            onClick={() => setEntryMode('lookup')}
            className="text-xs font-semibold text-burgundy-700 hover:underline"
          >
            Already registered? Find your seat by name
          </button>
        </div>
      </div>
    );
  }

  const activeHall =
    overview.halls.find((h) => h.id === activeHallId) ?? overview.halls[0];
  const assignment = rsvpSubmission ? null : (seatQuery.data ?? null);

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
      {/* Guest Welcome & Dynamic Phase Switcher */}
      <section className="rounded-3xl border border-stone-200 bg-white p-6 shadow-xs">
        {rsvpSubmission && (
          <p role="status" className="mb-4 rounded-xl bg-emerald-50 p-3 text-sm text-emerald-900">
            Your RSVP has been saved to the guest list. Your host can generate your seating plan.
          </p>
        )}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-burgundy-100 px-3 py-0.5 text-xs font-semibold text-burgundy-900">
                <Radio className="h-3.5 w-3.5 animate-pulse" aria-hidden="true" />
                Live: {liveItem?.title ?? 'Celebration'}
              </span>
              {rsvpSubmission && (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-3 py-0.5 text-xs font-semibold text-amber-900">
                  <Heart className="h-3 w-3" aria-hidden="true" />
                  {rsvpSubmission.side === 'bride' ? "Bride's side" : "Bridegroom's side"} ·{' '}
                  {rsvpSubmission.relation}
                </span>
              )}
              {overview.eventDate && (
                <span className="inline-flex items-center gap-1 text-xs text-stone-600">
                  <Calendar className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
                  {overview.eventDate}
                </span>
              )}
            </div>

            <h1 className="mt-2 text-2xl font-bold tracking-tight text-stone-900 sm:text-3xl">
              {assignment ? `Welcome, ${assignment.memberName}` : overview.eventName}
            </h1>
            <p className="mt-1 text-sm text-stone-600">
              {assignment ? (
                <>
                  {assignment.familyName} · {overview.eventName} at{' '}
                  <strong>{overview.venueName}</strong>
                </>
              ) : (
                overview.venueName
              )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 rounded-xl border border-stone-200 bg-ivory px-3 py-1.5 text-xs">
              <Clock className="h-3.5 w-3.5 text-amber-700" aria-hidden="true" />
              <label htmlFor="live-phase-select" className="font-medium text-stone-700">
                Live phase:
              </label>
              <select
                id="live-phase-select"
                value={effectiveLiveId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setLiveScheduleOverrideId(nextId);
                  setSelectedScheduleId(nextId);
                  const matched = overview.schedule.find((s) => s.id === nextId);
                  if (matched) setSelectedHallId(matched.hallId);
                }}
                className="bg-transparent font-semibold text-burgundy-800 focus:outline-none"
              >
                {overview.schedule.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.title}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={() => {
                setRsvpSubmission(null);
                setRsvpDraft(null);
                setSearchParams({});
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Switch guest</span>
            </button>
          </div>
        </div>

        {assignment && activeHall && (
          <div className="mt-4 flex flex-wrap items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-sm text-emerald-950">
            <MapPin className="h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />
            <span>
              You are seated in <strong>{activeHall.name}</strong> ({activeHall.floor}) at{' '}
              <strong>{assignment.tableLabel}</strong>, Seat <strong>{assignment.seatNumber}</strong>.
            </span>
          </div>
        )}
      </section>

      {/* Event Timetable */}
      <EventTimetable
        schedule={overview.schedule}
        halls={overview.halls}
        selectedScheduleId={effectiveSelectedScheduleId}
        liveScheduleId={effectiveLiveId}
        onSelectScheduleItem={(item) => {
          setSelectedScheduleId(item.id);
          setSelectedHallId(item.hallId);
        }}
      />

      {/* Venue Building & Halls Directory */}
      <BuildingHallsDirectory
        venueName={overview.venueName}
        halls={overview.halls}
        liveHallId={liveItem?.hallId ?? ''}
        selectedHallId={activeHallId}
        assignedHallId={assignment?.hallId}
        assignedTableLabel={assignment?.tableLabel}
        onSelectHall={(hallId) => setSelectedHallId(hallId)}
      />

      {/* Hall Map & Highlighted Seat Navigation */}
      {activeHall && <HallSeatNavigator hall={activeHall} assignment={assignment} />}
    </div>
  );
}
