import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Accessibility,
  AlertCircle,
  Calendar,
  Flag,
  KeyRound,
  Loader2,
  Lock,
  LogOut,
  RotateCcw,
} from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { redesignGuestApi } from '../api/attendeeApi';
import { getFriendlyErrorMessage, RedesignApiError } from '../api/errorMapping';
import { EventCodeForm } from '../components/attendee/EventCodeForm';
import { GuestClaimForm } from '../components/attendee/GuestClaimForm';
import { GuestDirectorySearch } from '../components/attendee/GuestDirectorySearch';
import { GuestDisputeForm } from '../components/attendee/GuestDisputeForm';
import { GuestPinDisplay } from '../components/attendee/GuestPinDisplay';
import { GuestPinLogin } from '../components/attendee/GuestPinLogin';
import { PlusOneSection } from '../components/attendee/PlusOneSection';
import { SeatingGroupManager } from '../components/attendee/SeatingGroupManager';
import { WalkinRequestForm } from '../components/attendee/WalkinRequestForm';
import { useGuestSession } from '../hooks/useGuestSession';
import type { DirectoryEntry, EventPhase } from '../types/redesign';

type UnauthView =
  | { kind: 'directory' }
  | { kind: 'claim'; guest: DirectoryEntry }
  | { kind: 'claimedPrompt'; guest: DirectoryEntry }
  | { kind: 'login'; guest: DirectoryEntry }
  | { kind: 'dispute'; guest: DirectoryEntry; submittedPhone: string | null }
  | { kind: 'walkin'; duplicateGuestId: string | null };

const PHASE_LABELS: Record<EventPhase, string> = {
  draft: 'Draft',
  collecting: 'Open for responses',
  frozen: 'Responses locked',
  planned: 'Planning in progress',
  published: 'Seating published',
};

export function AttendeeDashboardPage() {
  const { eventId = '' } = useParams<{ eventId: string }>();
  const queryClient = useQueryClient();

  const [unauthView, setUnauthView] = useState<UnauthView>({ kind: 'directory' });
  const [issuedPin, setIssuedPin] = useState<{
    guestName: string;
    pin: string;
    subtitle?: string;
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const session = useGuestSession(eventId, () => {
    setIssuedPin(null);
    setUnauthView({ kind: 'directory' });
  });

  const overviewQuery = useQuery({
    queryKey: ['redesignOverview', eventId],
    queryFn: () => redesignGuestApi.getOverview(eventId),
    enabled: Boolean(eventId),
    retry: false,
  });

  const meQuery = useQuery({
    queryKey: ['redesignMe', eventId, session.token],
    queryFn: () => redesignGuestApi.getMe(eventId, session.token!),
    enabled: Boolean(eventId && session.token && !issuedPin),
    retry: false,
  });

  useEffect(() => {
    if (meQuery.error) {
      session.handleAuthError(meQuery.error);
    }
  }, [meQuery.error, session]);

  if (!eventId) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12">
        <EventCodeForm />
      </div>
    );
  }

  if (overviewQuery.isLoading) {
    return (
      <div className="mx-auto flex max-w-lg flex-col items-center gap-3 px-4 py-16 text-center">
        <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
        <p className="text-sm text-stone-600">Loading event details…</p>
      </div>
    );
  }

  if (overviewQuery.isError || !overviewQuery.data) {
    return (
      <div className="mx-auto max-w-lg px-4 py-12">
        <div className="rounded-3xl border border-red-200 bg-white p-6 text-center shadow-sm">
          <AlertCircle className="mx-auto h-8 w-8 text-red-600" aria-hidden="true" />
          <h1 className="mt-3 text-lg font-bold text-stone-900">Could not load event</h1>
          <p className="mt-1 text-sm text-stone-600">
            {getFriendlyErrorMessage(overviewQuery.error, 'Event not found.')}
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => void overviewQuery.refetch()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
            >
              <RotateCcw className="h-4 w-4" aria-hidden="true" />
              Retry
            </button>
            <Link
              to="/"
              className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              Enter another code
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const overview = overviewQuery.data;

  // Phase 1: Draft -> not open yet
  if (overview.phase === 'draft') {
    return (
      <div className="mx-auto max-w-lg px-4 py-12">
        <div className="rounded-3xl border border-stone-200 bg-white p-8 text-center shadow-sm">
          <Calendar className="mx-auto h-8 w-8 text-burgundy-700" aria-hidden="true" />
          <h1 className="mt-3 text-xl font-bold text-stone-900">{overview.eventName}</h1>
          <p className="mt-2 text-sm text-stone-600">This event is not open yet.</p>
          <p className="mt-1 text-xs text-stone-500">
            Check back once the organiser opens guest responses.
          </p>
        </div>
      </div>
    );
  }

  // PIN screen shown once immediately after claiming
  if (issuedPin) {
    return (
      <div className="mx-auto max-w-lg px-4 py-8">
        <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
          <GuestPinDisplay
            guestName={issuedPin.guestName}
            pin={issuedPin.pin}
            subtitle={issuedPin.subtitle}
            onContinue={() => {
              setIssuedPin(null);
              void queryClient.invalidateQueries({ queryKey: ['redesignOverview', eventId] });
            }}
          />
        </div>
      </div>
    );
  }

  // Logged-in guest view
  if (session.isAuthenticated) {
    if (meQuery.isLoading) {
      return (
        <div className="mx-auto flex max-w-lg flex-col items-center gap-3 px-4 py-16 text-center">
          <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
          <p className="text-sm text-stone-600">Loading your seating pass…</p>
        </div>
      );
    }

    if (meQuery.isError || !meQuery.data) {
      return (
        <div className="mx-auto max-w-lg px-4 py-12">
          <div className="rounded-3xl border border-red-200 bg-white p-6 text-center shadow-sm">
            <AlertCircle className="mx-auto h-8 w-8 text-red-600" aria-hidden="true" />
            <h1 className="mt-3 text-lg font-bold text-stone-900">Could not load your pass</h1>
            <p className="mt-1 text-sm text-stone-600">
              {getFriendlyErrorMessage(meQuery.error)}
            </p>
            <div className="mt-4 flex justify-center gap-2">
              <button
                type="button"
                onClick={() => void meQuery.refetch()}
                className="rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white"
              >
                Retry
              </button>
              <button
                type="button"
                onClick={() => {
                  session.logout();
                  setUnauthView({ kind: 'directory' });
                }}
                className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700"
              >
                Log out
              </button>
            </div>
          </div>
        </div>
      );
    }

    const { guest, cluster, incomingInvites, outgoingInvites, plusOnes = [] } = meQuery.data;
    const isLocked = overview.phase !== 'collecting';
    const isPendingWalkin = guest.source === 'walkin' && guest.status === 'pending';

    const refreshGuestData = async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['redesignMe', eventId] }),
        queryClient.invalidateQueries({ queryKey: ['redesignOverview', eventId] }),
      ]);
    };

    return (
      <div className="mx-auto max-w-lg space-y-4 px-4 py-6 sm:py-8">
        <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <span className="inline-flex items-center rounded-full bg-burgundy-50 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-burgundy-800">
                {PHASE_LABELS[overview.phase]}
              </span>
              <h1 className="mt-2 text-xl font-bold text-stone-900">{overview.eventName}</h1>
              <p className="mt-0.5 text-sm text-stone-600">
                Welcome, <span className="font-semibold text-stone-900">{guest.name}</span>
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                session.logout();
                setUnauthView({ kind: 'directory' });
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Switch guest
            </button>
          </div>

          {isLocked && (
            <div className="mt-4 flex items-center gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-900">
              <Lock className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Choices are locked. You can still view your group and seating status.</span>
            </div>
          )}

          <div className="mt-4 space-y-2 rounded-2xl bg-ivory p-4 text-sm">
            <div className="flex items-center justify-between">
              <span className="text-stone-600">Wheelchair access</span>
              <span className="inline-flex items-center gap-1 font-medium text-stone-900">
                <Accessibility className="h-4 w-4 text-sky-700" aria-hidden="true" />
                {guest.wheelchair ? 'Requested' : 'Not needed'}
              </span>
            </div>
            {guest.note && (
              <div className="border-t border-stone-200 pt-2 text-xs text-stone-600">
                Note: {guest.note}
              </div>
            )}
          </div>
        </div>

        {isPendingWalkin ? (
          <div className="rounded-3xl border border-amber-200 bg-amber-50 p-6 shadow-sm">
            <h2 className="text-base font-bold text-amber-950">Waiting for the organiser</h2>
            <p className="mt-1 text-sm text-amber-900">
              Your walk-in request is pending review. Once approved, you can join or create a
              seating group.
            </p>
          </div>
        ) : (
          <>
            <SeatingGroupManager
              eventId={eventId}
              token={session.token!}
              guest={guest}
              cluster={cluster}
              directory={overview.directory}
              incomingInvites={incomingInvites}
              outgoingInvites={outgoingInvites}
              maxClusterSize={overview.maxClusterSize}
              maxTableSeats={overview.maxTableSeats}
              isLocked={isLocked}
              onRefresh={refreshGuestData}
              onAuthError={session.handleAuthError}
            />

            <PlusOneSection
              eventId={eventId}
              token={session.token!}
              plusOnes={plusOnes}
              sponsorLimit={overview.sponsorLimit}
              isLocked={isLocked}
              onRefresh={refreshGuestData}
              onAuthError={session.handleAuthError}
            />
          </>
        )}

        {/* Seat status teaser (full seat view in RF-6) */}
        <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-bold text-stone-900">Your seat</h2>
          <p className="mt-1 text-sm text-stone-600">
            {overview.phase === 'published'
              ? 'Seating is published.'
              : 'Seating will be published soon.'}
          </p>
        </div>
      </div>
    );
  }

  // Unauthenticated guest entry flow
  const allowClaim = overview.phase === 'collecting';

  return (
    <div className="mx-auto max-w-lg px-4 py-6 sm:py-8">
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="mb-5 border-b border-stone-200 pb-4">
          <span className="inline-flex items-center rounded-full bg-burgundy-50 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-burgundy-800">
            {PHASE_LABELS[overview.phase]}
          </span>
          <h1 className="mt-2 text-2xl font-bold text-stone-900">{overview.eventName}</h1>
          {!allowClaim && (
            <div className="mt-3 flex items-center gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-900">
              <Lock className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                Choices are locked. Select your name below to log in with your PIN and view your
                group or seat.
              </span>
            </div>
          )}
        </div>

        {unauthView.kind === 'directory' && (
          <GuestDirectorySearch
            directory={overview.directory}
            allowClaim={allowClaim}
            onSelectUnclaimed={(guest) => {
              setActionError(null);
              setUnauthView({ kind: 'claim', guest });
            }}
            onSelectClaimed={(guest) => {
              setActionError(null);
              if (allowClaim) {
                setUnauthView({ kind: 'claimedPrompt', guest });
              } else {
                setUnauthView({ kind: 'login', guest });
              }
            }}
            onRequestWalkin={() => {
              setActionError(null);
              setUnauthView({ kind: 'walkin', duplicateGuestId: null });
            }}
          />
        )}

        {unauthView.kind === 'claim' && (
          <GuestClaimForm
            guest={unauthView.guest}
            directory={overview.directory}
            submitting={submitting}
            error={actionError}
            onBack={() => {
              setActionError(null);
              setUnauthView({ kind: 'directory' });
            }}
            onSubmit={async (payload) => {
              setSubmitting(true);
              setActionError(null);
              try {
                const res = await redesignGuestApi.claimGuest(
                  eventId,
                  unauthView.guest.guestId,
                  payload,
                );
                session.saveToken(res.guestToken);
                setIssuedPin({ guestName: unauthView.guest.name, pin: res.pin });
                setUnauthView({ kind: 'directory' });
              } catch (err) {
                setActionError(getFriendlyErrorMessage(err));
              } finally {
                setSubmitting(false);
              }
            }}
          />
        )}

        {unauthView.kind === 'claimedPrompt' && (
          <div className="space-y-4">
            <h2 className="text-lg font-bold text-stone-900">
              This name is already filled. Is it yours?
            </h2>
            <p className="text-sm text-stone-600">
              <span className="font-semibold text-stone-900">{unauthView.guest.name}</span> (Age{' '}
              {unauthView.guest.age}) has already been claimed.
            </p>
            <div className="space-y-2.5 pt-2">
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setUnauthView({ kind: 'login', guest: unauthView.guest });
                }}
                className="flex w-full items-center justify-center gap-2 rounded-2xl bg-burgundy-700 px-4 py-3 text-sm font-semibold text-white hover:bg-burgundy-800"
              >
                <KeyRound className="h-4 w-4" aria-hidden="true" />
                <span>Log in with my PIN</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setUnauthView({
                    kind: 'dispute',
                    guest: unauthView.guest,
                    submittedPhone: null,
                  });
                }}
                className="flex w-full items-center justify-center gap-2 rounded-2xl border border-stone-300 bg-white px-4 py-3 text-sm font-semibold text-stone-800 hover:bg-stone-50"
              >
                <Flag className="h-4 w-4 text-amber-700" aria-hidden="true" />
                <span>This is my name, report it</span>
              </button>
              <button
                type="button"
                onClick={() => setUnauthView({ kind: 'directory' })}
                className="w-full py-2 text-xs font-medium text-stone-500 hover:text-stone-800"
              >
                Back to guest list
              </button>
            </div>
          </div>
        )}

        {unauthView.kind === 'login' && (
          <GuestPinLogin
            guest={unauthView.guest}
            submitting={submitting}
            error={actionError}
            onBack={() => {
              setActionError(null);
              setUnauthView({ kind: 'directory' });
            }}
            onSubmitPin={async (pin) => {
              setSubmitting(true);
              setActionError(null);
              try {
                await session.login(unauthView.guest.guestId, pin);
                setUnauthView({ kind: 'directory' });
              } catch (err) {
                setActionError(getFriendlyErrorMessage(err));
              } finally {
                setSubmitting(false);
              }
            }}
          />
        )}

        {unauthView.kind === 'dispute' && (
          <GuestDisputeForm
            guest={unauthView.guest}
            submitting={submitting}
            error={actionError}
            submittedPhone={unauthView.submittedPhone}
            onBack={() => {
              setActionError(null);
              setUnauthView({ kind: 'directory' });
            }}
            onSubmit={async (payload) => {
              setSubmitting(true);
              setActionError(null);
              try {
                await redesignGuestApi.raiseDispute(
                  eventId,
                  unauthView.guest.guestId,
                  payload,
                );
                setUnauthView({
                  kind: 'dispute',
                  guest: unauthView.guest,
                  submittedPhone: payload.phone,
                });
              } catch (err) {
                setActionError(getFriendlyErrorMessage(err));
              } finally {
                setSubmitting(false);
              }
            }}
          />
        )}

        {unauthView.kind === 'walkin' && (
          <WalkinRequestForm
            directory={overview.directory}
            submitting={submitting}
            error={actionError}
            duplicateGuestId={unauthView.duplicateGuestId}
            onJumpToGuest={(guestId) => {
              const found = overview.directory.find((d) => d.guestId === guestId);
              setActionError(null);
              if (!found) {
                setUnauthView({ kind: 'directory' });
                return;
              }
              setUnauthView(
                found.claimed
                  ? { kind: 'claimedPrompt', guest: found }
                  : { kind: 'claim', guest: found },
              );
            }}
            onBack={() => {
              setActionError(null);
              setUnauthView({ kind: 'directory' });
            }}
            onSubmit={async (payload) => {
              setSubmitting(true);
              setActionError(null);
              try {
                const res = await redesignGuestApi.submitWalkin(eventId, payload);
                session.saveToken(res.guestToken);
                setIssuedPin({
                  guestName: payload.name,
                  pin: res.pin,
                  subtitle: 'Your walk-in request has been sent for the organiser to review.',
                });
                setUnauthView({ kind: 'directory' });
              } catch (err) {
                const dupId =
                  err instanceof RedesignApiError &&
                  err.code === 'name_on_list' &&
                  typeof err.details.guestId === 'string'
                    ? err.details.guestId
                    : null;
                setActionError(getFriendlyErrorMessage(err));
                setUnauthView({ kind: 'walkin', duplicateGuestId: dupId });
              } finally {
                setSubmitting(false);
              }
            }}
          />
        )}
      </div>
    </div>
  );
}
