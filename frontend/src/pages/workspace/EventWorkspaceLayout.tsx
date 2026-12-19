import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, NavLink, Outlet, useBlocker, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Inbox,
  Loader2,
  QrCode,
  RotateCcw,
  Save,
  SlidersHorizontal,
  Users,
} from 'lucide-react';
import { api, ApiError, redesignOrganiserApi } from '../../api/client';
import { EventQrModal } from '../../components/plan/EventQrModal';
import { ErrorBoundary } from '../../components/ui/ErrorBoundary';
import { Modal } from '../../components/ui/Modal';
import { useToast } from '../../components/ui/toastContext';
import { PhaseControlPanel } from '../../components/workspace/PhaseControlPanel';
import { computeEffectivePhase, getExtendedSettings } from '../../utils/eventSettings';
import { WorkspaceContext, type SaveBarConfig } from './WorkspaceContext';

export function EventWorkspaceLayout() {
  const { id } = useParams<{ id: string }>();
  const eventId = id ?? '';
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [saveBar, setSaveBar] = useState<SaveBarConfig | null>(null);
  const [qrOpen, setQrOpen] = useState(false);
  const [conflictState, setConflictState] = useState<{
    open: boolean;
    currentRevision?: number;
  }>({ open: false });

  const eventQuery = useQuery({
    queryKey: ['event', eventId],
    queryFn: () => api.getEvent(eventId),
    enabled: Boolean(eventId),
    refetchOnWindowFocus: !saveBar?.isDirty,
    retry: (failureCount, err) => {
      if (err instanceof ApiError && err.status === 404) return false;
      return failureCount < 2;
    },
  });

  const redesignGuestsQuery = useQuery({
    queryKey: ['redesign-guests', eventId],
    queryFn: () => redesignOrganiserApi.listGuests(eventId),
    enabled: Boolean(eventId),
  });

  const isDirty = Boolean(saveBar?.isDirty);

  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [isDirty]);

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      isDirty && currentLocation.pathname !== nextLocation.pathname,
  );

  const notifyRevisionConflict = useCallback((currentRevision?: number) => {
    setConflictState({ open: true, currentRevision });
  }, []);

  const refreshEvent = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ['event', eventId] });
    await queryClient.invalidateQueries({ queryKey: ['readiness', eventId] });
    await queryClient.invalidateQueries({ queryKey: ['events'] });
  }, [queryClient, eventId]);

  const handleReloadLatest = async () => {
    await eventQuery.refetch();
    saveBar?.onDiscard();
    setConflictState({ open: false });
    showToast({ title: 'Reloaded latest event version', variant: 'info' });
  };

  const contextValue = useMemo(
    () =>
      eventQuery.data
        ? {
            event: eventQuery.data,
            setSaveBar,
            notifyRevisionConflict,
            refreshEvent,
          }
        : null,
    [eventQuery.data, notifyRevisionConflict, refreshEvent],
  );

  if (eventQuery.isLoading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6" aria-busy="true">
        <div className="h-8 w-64 animate-pulse rounded bg-stone-200" />
        <div className="mt-6 h-12 w-full animate-pulse rounded-2xl bg-stone-200" />
        <div className="mt-6 h-80 w-full animate-pulse rounded-2xl bg-white" />
      </div>
    );
  }

  if (eventQuery.isError) {
    const isNotFound =
      eventQuery.error instanceof ApiError && eventQuery.error.status === 404;

    if (isNotFound) {
      return (
        <div className="mx-auto my-16 max-w-lg rounded-3xl border border-stone-200 bg-white p-10 text-center shadow-xs">
          <AlertCircle className="mx-auto h-10 w-10 text-stone-400" aria-hidden="true" />
          <h1 className="mt-4 text-xl font-semibold text-stone-900">Event not found</h1>
          <p className="mt-2 text-sm text-stone-600">
            This event may have been deleted or you may not have access to it.
          </p>
          <Link
            to="/events"
            className="mt-6 inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-burgundy-800"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Back to events</span>
          </Link>
        </div>
      );
    }

    return (
      <div className="mx-auto my-16 max-w-lg rounded-3xl border border-red-200 bg-white p-10 text-center shadow-xs">
        <AlertCircle className="mx-auto h-10 w-10 text-red-600" aria-hidden="true" />
        <h1 className="mt-4 text-xl font-semibold text-stone-900">Could not load event</h1>
        <p className="mt-2 text-sm text-stone-600">
          {eventQuery.error instanceof Error
            ? eventQuery.error.message
            : 'Unexpected error loading event.'}
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link
            to="/events"
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Back to events
          </Link>
          <button
            type="button"
            onClick={() => void eventQuery.refetch()}
            className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      </div>
    );
  }

  if (!eventQuery.data || !contextValue) {
    return null;
  }

  const event = eventQuery.data;
  const extendedSettings = getExtendedSettings(event.settings);
  const effectivePhase = computeEffectivePhase(extendedSettings);
  const hasGuests =
    (redesignGuestsQuery.data?.length ?? 0) > 0 ||
    event.families.some((f) => f.members.length > 0);

  const steps = [
    {
      to: `/events/${event.id}/setup`,
      label: '1. Setup',
      subtitle: 'Tables & blueprint',
      icon: SlidersHorizontal,
    },
    {
      to: `/events/${event.id}/guests`,
      label: '2. Guests',
      subtitle: 'Families & CSV',
      icon: Users,
    },
    {
      to: `/events/${event.id}/manage`,
      label: '3. Manage',
      subtitle: 'Queue, disputes & groups',
      icon: Inbox,
    },
    {
      to: `/events/${event.id}/plan`,
      label: '4. Plan',
      subtitle: 'Readiness & generate',
      icon: ClipboardList,
    },
  ];

  return (
    <WorkspaceContext.Provider value={contextValue}>
      <div className="mx-auto max-w-6xl px-4 pb-28 pt-6 sm:px-6">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <Link
              to="/events"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 transition hover:text-burgundy-700"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>All events</span>
            </Link>
            <div className="mt-2 flex flex-wrap items-center gap-3">
              <h1 className="text-2xl font-bold tracking-tight text-stone-900">{event.name}</h1>
              <span
                className="rounded-full border border-stone-200 bg-white px-2.5 py-0.5 text-xs font-medium tabular-nums text-stone-600"
                title="Current saved revision"
              >
                Rev {event.revision}
              </span>
            </div>
            {event.date && (
              <p className="mt-1 flex items-center gap-1.5 text-xs text-stone-600">
                <Calendar className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
                <span>{event.date}</span>
              </p>
            )}
          </div>

          {effectivePhase !== 'draft' ? (
            <button
              type="button"
              onClick={() => setQrOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-burgundy-200 bg-burgundy-50 px-3.5 py-2 text-xs font-semibold text-burgundy-800 transition hover:bg-burgundy-100"
            >
              <QrCode className="h-4 w-4" aria-hidden="true" />
              <span>Guest QR &amp; Live View</span>
            </button>
          ) : (
            <span
              className="inline-flex items-center gap-2 rounded-xl border border-stone-200 bg-stone-50 px-3.5 py-2 text-xs font-medium text-stone-500"
              title="Open the event to share the guest QR and link"
            >
              <QrCode className="h-4 w-4" aria-hidden="true" />
              <span>Open event to share guest QR</span>
            </span>
          )}
        </div>

        <PhaseControlPanel
          eventId={event.id}
          settings={extendedSettings}
          hasTables={event.tables.length > 0}
          hasGuests={hasGuests}
          onPhaseChanged={refreshEvent}
        />

        {/* 4-Step Stepper */}
        <nav
          aria-label="Event setup steps"
          className="mt-6 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4"
        >
          {steps.map((step) => {
            const Icon = step.icon;
            return (
              <NavLink
                key={step.to}
                to={step.to}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-2xl border px-4 py-3 transition ${
                    isActive
                      ? 'border-burgundy-700 bg-burgundy-50/70 text-burgundy-900 shadow-xs'
                      : 'border-stone-200 bg-white text-stone-700 hover:border-stone-300 hover:bg-stone-50'
                  }`
                }
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-white shadow-xs">
                  <Icon className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-semibold">{step.label}</p>
                  <p className="text-xs opacity-80">{step.subtitle}</p>
                </div>
              </NavLink>
            );
          })}
        </nav>

        {/* Step Content */}
        <div className="mt-6">
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </div>
      </div>

      {/* Persistent Save Bar for Steps 1 & 2 */}
      {saveBar && (
        <div
          role="region"
          aria-label="Save changes bar"
          className="fixed inset-x-0 bottom-0 z-30 border-t border-stone-200 bg-white/95 backdrop-blur-sm shadow-[0_-4px_20px_rgba(0,0,0,0.06)]"
        >
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
            <div className="flex items-center gap-2.5 text-sm">
              {saveBar.isDirty ? (
                <>
                  <span
                    className="h-2.5 w-2.5 rounded-full bg-amber-500"
                    aria-hidden="true"
                  />
                  <span className="font-medium text-stone-900">Unsaved changes</span>
                  {saveBar.validationSummary && (
                    <span className="text-xs text-red-700">
                      — {saveBar.validationSummary}
                    </span>
                  )}
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                  <span className="text-stone-600">All changes saved</span>
                </>
              )}
            </div>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                disabled={!saveBar.isDirty || saveBar.isSaving}
                onClick={saveBar.onDiscard}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 transition hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Discard
              </button>
              <button
                type="button"
                disabled={!saveBar.isDirty || !saveBar.canSave || saveBar.isSaving}
                onClick={() => void saveBar.onSave()}
                className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saveBar.isSaving ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Save className="h-4 w-4" aria-hidden="true" />
                )}
                <span>{saveBar.isSaving ? 'Saving…' : 'Save'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Unsaved Changes Navigation Guard Modal */}
      <Modal
        open={blocker.state === 'blocked'}
        onClose={() => blocker.reset?.()}
        title="Leave with unsaved changes?"
        description="You have unsaved edits on this step. Leaving now will discard your unsaved changes."
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => blocker.reset?.()}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Stay on page
          </button>
          <button
            type="button"
            onClick={() => {
              saveBar?.onDiscard();
              blocker.proceed?.();
            }}
            className="rounded-xl bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-700"
          >
            Leave without saving
          </button>
        </div>
      </Modal>

      {/* 409 Revision Conflict Dialog */}
      <Modal
        open={conflictState.open}
        onClose={() => setConflictState({ open: false })}
        title="This event changed elsewhere"
        description={
          conflictState.currentRevision !== undefined
            ? `Someone else (or another tab) saved revision ${conflictState.currentRevision} while you were editing revision ${event.revision}. Reload to get the latest version, or keep editing to review your changes first.`
            : 'This event was updated elsewhere while you were editing. Reload to get the latest version, or keep editing to review your changes first.'
        }
      >
        <div className="flex items-start gap-3 rounded-xl bg-amber-50 p-3 text-xs text-amber-950">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <span>
            Reloading replaces your local draft with the latest saved version from the server.
          </span>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setConflictState({ open: false })}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Keep editing
          </button>
          <button
            type="button"
            onClick={() => void handleReloadLatest()}
            className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Reload latest</span>
          </button>
        </div>
      </Modal>
      {/* Guest QR Check-In Modal */}
      <EventQrModal
        open={qrOpen}
        onClose={() => setQrOpen(false)}
        eventId={event.id}
        eventName={event.name}
        families={event.families}
      />
    </WorkspaceContext.Provider>
  );
}
