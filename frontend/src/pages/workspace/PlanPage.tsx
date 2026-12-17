import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Accessibility,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Flame,
  Info,
  Loader2,
  RotateCcw,
  Sparkles,
  Users,
} from 'lucide-react';
import { api, ApiError, type Readiness } from '../../api/client';
import { SeatingMap } from '../../components/plan/SeatingMap';
import { StalePlanBanner } from '../../components/plan/StalePlanBanner';
import { useToast } from '../../components/ui/toastContext';
import { getAppConfig, TAG_LABELS } from '../../config/env';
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
    label: 'Blocking issues',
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
  const { event, setSaveBar } = useWorkspace();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const [phaseNotice, setPhaseNotice] = useState<string | null>(null);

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
  });

  const generateMutation = useMutation({
    mutationFn: () => api.generatePlan(event.id),
    onSuccess: (plan) => {
      setPhaseNotice(null);
      queryClient.setQueryData(['latestPlan', event.id, event.revision], { plan });
      void queryClient.invalidateQueries({ queryKey: ['latestPlan', event.id] });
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
      const msg = err instanceof ApiError ? err.message : 'Could not request plan generation.';
      showToast({ title: 'Request failed', description: msg, variant: 'error' });
    },
  });

  if (readinessQuery.isLoading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-32 animate-pulse rounded-2xl bg-white" />
        <div className="h-56 animate-pulse rounded-2xl bg-white" />
      </div>
    );
  }

  if (readinessQuery.isError || !readinessQuery.data) {
    return (
      <div className="rounded-2xl border border-red-200 bg-white p-8 text-center">
        <AlertCircle className="mx-auto h-8 w-8 text-red-600" aria-hidden="true" />
        <h2 className="mt-3 text-base font-semibold text-stone-900">
          Could not load readiness summary
        </h2>
        <p className="mt-1 text-sm text-stone-600">
          {readinessQuery.error instanceof Error
            ? readinessQuery.error.message
            : 'Please try again.'}
        </p>
        <button
          type="button"
          onClick={() => void readinessQuery.refetch()}
          className="mt-4 inline-flex items-center gap-2 rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
        >
          <RotateCcw className="h-4 w-4" aria-hidden="true" />
          <span>Retry</span>
        </button>
      </div>
    );
  }

  const readiness = readinessQuery.data;
  const { counts, capacity, issues, ready } = readiness;
  const backendOrigin = getAppConfig().apiBaseUrl.replace(/\/api\/v1$/, '');
  const chartUrl = `${backendOrigin}/chart/${event.id}`;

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
                className="mt-0.5 h-6 w-6 shrink-0 text-red-600"
                aria-hidden="true"
              />
            )}
            <div>
              <h2 className="text-lg font-semibold text-stone-900">
                {ready ? 'Event is ready for seating' : 'Attention needed before seating'}
              </h2>
              <p className="mt-0.5 text-sm text-stone-600">
                {ready
                  ? 'All required table and guest inputs are valid.'
                  : 'Resolve the blocking issues below in Setup or Guests.'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <a
              href={chartUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold text-stone-800 shadow-xs transition hover:bg-stone-50"
            >
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
              <span>Analyse</span>
            </a>

            <button
              type="button"
              disabled={generateMutation.isPending}
              onClick={() => generateMutation.mutate()}
              className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800 disabled:opacity-60"
            >
              {generateMutation.isPending ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Generate plan</span>
            </button>
          </div>
        </div>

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
        <SeatingMap event={event} plan={latestPlanQuery.data.plan} />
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
