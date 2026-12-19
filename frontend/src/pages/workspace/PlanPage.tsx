import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Accessibility,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Flame,
  Info,
  Loader2,
  Sparkles,
  Users,
} from 'lucide-react';
import { api, ApiError, redesignOrganiserApi, type Plan, type Readiness } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import { PlanActionsPanel } from '../../components/plan/PlanActionsPanel';
import { SeatingMap } from '../../components/plan/SeatingMap';
import { StalePlanBanner } from '../../components/plan/StalePlanBanner';
import { useToast } from '../../components/ui/toastContext';
import { TAG_LABELS } from '../../config/env';
import { computeEffectivePhase, getExtendedSettings } from '../../utils/eventSettings';
import { computeReadiness } from '../../utils/readiness';
import { useWorkspace } from './WorkspaceContext';

type Severity = Readiness['issues'][number]['severity'];

const SEVERITY_META: Record<
  Severity,
  {
    label: string;
    containerClass: string;
    badgeClass: string;
    Icon: typeof AlertCircle;
  }
> = {
  error: {
    label: 'Setup notices',
    containerClass: 'border-red-200 bg-red-50 text-red-950',
    badgeClass: 'bg-red-100 text-red-800',
    Icon: AlertCircle,
  },
  warning: {
    label: 'Warnings',
    containerClass: 'border-amber-200 bg-amber-50 text-amber-950',
    badgeClass: 'bg-amber-100 text-amber-900',
    Icon: AlertTriangle,
  },
  info: {
    label: 'Notes',
    containerClass: 'border-stone-200 bg-stone-50 text-stone-900',
    badgeClass: 'bg-stone-200 text-stone-800',
    Icon: Info,
  },
};

export function PlanPage() {
  const { event, refreshEvent, setSaveBar } = useWorkspace();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [phaseNotice, setPhaseNotice] = useState<string | null>(null);
  const [generateError, setGenerateError] = useState<string | null>(null);

  const extendedSettings = getExtendedSettings(event.settings);
  const effectivePhase = computeEffectivePhase(extendedSettings);
  const canGenerate = effectivePhase === 'frozen' || effectivePhase === 'planned';

  useEffect(() => {
    setSaveBar(null);
  }, [setSaveBar]);

  const readinessQuery = useQuery({
    queryKey: ['readiness', event.id, event.revision],
    queryFn: () => api.getReadiness(event.id),
  });

  const latestPlanQuery = useQuery({
    queryKey: ['latestPlan', event.id, event.revision],
    queryFn: () => api.getLatestPlan(event.id),
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    refetchInterval: 15000,
  });

  const guestsQuery = useQuery({
    queryKey: ['redesign-guests', event.id],
    queryFn: () => redesignOrganiserApi.listGuests(event.id),
  });

  const clustersQuery = useQuery({
    queryKey: ['redesign-clusters', event.id],
    queryFn: () => redesignOrganiserApi.listClusters(event.id),
  });

  const handlePlanUpdated = async (plan: Plan) => {
    queryClient.setQueryData(['latestPlan', event.id, event.revision], { plan });
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['latestPlan', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['readiness', event.id] }),
      refreshEvent(),
    ]);
  };

  const generateMutation = useMutation({
    mutationFn: () => api.generatePlan(event.id),
    onSuccess: async (plan) => {
      setPhaseNotice(null);
      setGenerateError(null);
      await handlePlanUpdated(plan);
      showToast({
        title: `Seating plan v${plan.version} generated`,
        description: plan.stats.notes,
        variant: 'success',
      });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'plan_generation_unavailable') {
        setPhaseNotice('Plan generation arrives in the next phase.');
        return;
      }
      const msg = getFriendlyErrorMessage(err);
      setGenerateError(msg);
      showToast({ title: 'Request failed', description: msg, variant: 'error' });
    },
  });

  const readiness = readinessQuery.data ?? computeReadiness(event);
  const { counts, capacity, issues, ready } = readiness;

  const occupancyPct =
    capacity.seats > 0 ? Math.min(100, Math.round((counts.members / capacity.seats) * 100)) : 0;
  const isOverCapacity = capacity.seats > 0 && counts.members > capacity.seats;

  const groupedIssues: Record<Severity, Readiness['issues']> = {
    error: issues.filter((i) => i.severity === 'error'),
    warning: issues.filter((i) => i.severity === 'warning'),
    info: issues.filter((i) => i.severity === 'info'),
  };

  return (
    <div className="space-y-6">
      <StalePlanBanner plan={latestPlanQuery.data?.plan} currentRevision={event.revision} />

      {/* Readiness Status Banner + Generate Plan CTA */}
      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            {ready ? (
              <CheckCircle2
                className="mt-0.5 h-6 w-6 shrink-0 text-emerald-600"
                aria-hidden="true"
              />
            ) : (
              <AlertCircle
                className="mt-0.5 h-6 w-6 shrink-0 text-amber-600"
                aria-hidden="true"
              />
            )}
            <div>
              <h2 className="text-lg font-semibold text-stone-900">
                {ready ? 'Event is ready for seating' : 'Review seating suggestions'}
              </h2>
              <p className="mt-0.5 text-sm text-stone-600">
                {effectivePhase === 'published'
                  ? 'Plan is published. Use Re-solve with pins or Move guest below for late changes.'
                  : canGenerate
                    ? 'Responses are frozen. Generate a seating plan and review before publishing.'
                    : 'Freeze guest responses above before generating the seating plan.'}
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={generateMutation.isPending || !canGenerate}
            onClick={() => generateMutation.mutate()}
            className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800 disabled:opacity-60"
          >
            {generateMutation.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            )}
            <span>
              {generateMutation.isPending ? 'Generating plan (up to 20s)…' : 'Generate plan'}
            </span>
          </button>
        </div>

        {generateError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs text-red-900"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
            <span>{generateError}</span>
          </div>
        )}

        {phaseNotice && (
          <div
            role="status"
            className="mt-5 flex items-start gap-3 rounded-xl border border-stone-200 bg-ivory p-4 text-stone-800"
          >
            <Info className="mt-0.5 h-5 w-5 shrink-0 text-burgundy-700" aria-hidden="true" />
            <div className="text-sm">
              <p className="font-medium">{phaseNotice}</p>
              <p className="mt-0.5 text-xs text-stone-600">
                Your event setup and guest list are saved and ready for Phase 2.
              </p>
            </div>
          </div>
        )}
      </section>

      {latestPlanQuery.data?.plan && (
        <>
          <SeatingMap
            event={event}
            plan={latestPlanQuery.data.plan}
            guests={guestsQuery.data}
            clusters={clustersQuery.data}
            bufferSeats={extendedSettings.bufferSeats}
          />
          <PlanActionsPanel
            eventId={event.id}
            phase={effectivePhase}
            plan={latestPlanQuery.data.plan}
            guests={guestsQuery.data ?? []}
            tables={event.tables}
            onPlanUpdated={handlePlanUpdated}
          />
        </>
      )}

      {/* Count Cards */}
      <section aria-label="Guest and capacity counts" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-medium text-stone-600">
            <span>Total guests</span>
            <Users className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-bold tabular-nums text-stone-900">{counts.members}</p>
          <p className="mt-1 text-xs text-stone-600 tabular-nums">
            {counts.families} families · {counts.confirmed} confirmed · {counts.uncertain} uncertain
          </p>
        </div>

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-medium text-stone-600">
            <span>Total seats</span>
            <span className="text-[11px] font-semibold text-stone-500">
              {capacity.tables} tables
            </span>
          </div>
          <p className="mt-2 text-2xl font-bold tabular-nums text-stone-900">{capacity.seats}</p>
          <p className="mt-1 text-xs text-stone-600 tabular-nums">
            {capacity.seats - counts.members >= 0
              ? `${capacity.seats - counts.members} spare seat(s)`
              : `${counts.members - capacity.seats} seat(s) short`}
          </p>
        </div>

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-medium text-stone-600">
            <span>Warm capacity</span>
            <Flame className="h-4 w-4 text-amber-600" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-bold tabular-nums text-stone-900">
            {capacity.warmSeats} <span className="text-sm font-normal text-stone-500">seats</span>
          </p>
          <p className="mt-1 text-xs text-stone-600 tabular-nums">
            {capacity.warmTables} warm tables · {counts.seniors} senior guests (60+)
          </p>
        </div>

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between text-xs font-medium text-stone-600">
            <span>Accessible capacity</span>
            <Accessibility className="h-4 w-4 text-sky-700" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-bold tabular-nums text-stone-900">
            {capacity.accessibleSeats}{' '}
            <span className="text-sm font-normal text-stone-500">seats</span>
          </p>
          <p className="mt-1 text-xs text-stone-600 tabular-nums">
            {capacity.accessibleTables} {TAG_LABELS.accessible.toLowerCase()} tables ·{' '}
            {counts.wheelchair} wheelchair guest(s)
          </p>
        </div>
      </section>

      {/* Seat Capacity Bar */}
      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="font-semibold text-stone-900">Seat capacity utilisation</span>
          <span className="tabular-nums text-stone-700">
            {counts.members} / {capacity.seats} seats held ({occupancyPct}%)
          </span>
        </div>
        <div
          className="mt-3 h-3 w-full overflow-hidden rounded-full bg-stone-200"
          role="progressbar"
          aria-valuenow={counts.members}
          aria-valuemin={0}
          aria-valuemax={Math.max(capacity.seats, 1)}
          aria-label="Seats held by guests"
        >
          <div
            className={`h-full rounded-full transition-all ${
              isOverCapacity ? 'bg-red-600' : 'bg-burgundy-700'
            }`}
            style={{ width: `${occupancyPct}%` }}
          />
        </div>
        <p className="mt-2 text-xs text-stone-600">
          Uncertain guests hold a seat in capacity calculations so last-minute confirmations always
          fit.
        </p>
      </section>

      {/* Issues Grouped by Severity */}
      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-base font-semibold text-stone-900">Readiness checks</h3>
          <div className="flex items-center gap-3 text-xs font-medium">
            <Link
              to={`/events/${event.id}/setup`}
              className="text-burgundy-700 hover:underline"
            >
              Edit tables
            </Link>
            <Link
              to={`/events/${event.id}/guests`}
              className="text-burgundy-700 hover:underline"
            >
              Edit guests
            </Link>
            <Link
              to={`/events/${event.id}/manage`}
              className="text-burgundy-700 hover:underline"
            >
              Manage responses
            </Link>
          </div>
        </div>

        {issues.length === 0 ? (
          <div className="flex items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
            <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-700" aria-hidden="true" />
            <span>No issues found. Seat capacity, warm tables, and accessibility look great.</span>
          </div>
        ) : (
          <div className="space-y-4">
            {(['error', 'warning', 'info'] as Severity[]).map((severity) => {
              const list = groupedIssues[severity];
              if (list.length === 0) return null;
              const meta = SEVERITY_META[severity];
              const Icon = meta.Icon;

              return (
                <div key={severity} className="space-y-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${meta.badgeClass}`}
                    >
                      {meta.label} ({list.length})
                    </span>
                  </div>
                  <ul className="space-y-2">
                    {list.map((issue) => (
                      <li
                        key={`${issue.code}-${issue.message}`}
                        className={`flex items-start gap-2.5 rounded-xl border p-3.5 text-sm ${meta.containerClass}`}
                      >
                        <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                        <span>{issue.message}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
