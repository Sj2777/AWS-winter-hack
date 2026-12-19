import { useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, Loader2, RefreshCw } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import { ClustersPanel } from '../../components/workspace/ClustersPanel';
import { DisputesPanel } from '../../components/workspace/DisputesPanel';
import { QueuePanel } from '../../components/workspace/QueuePanel';
import { ResponsesPanel } from '../../components/workspace/ResponsesPanel';
import { useWorkspace } from './WorkspaceContext';

export function OrganiserManagePage() {
  const { event, refreshEvent } = useWorkspace();
  const queryClient = useQueryClient();

  const responsesQuery = useQuery({
    queryKey: ['redesign-responses', event.id],
    queryFn: () => redesignOrganiserApi.getResponses(event.id),
  });

  const guestsQuery = useQuery({
    queryKey: ['redesign-guests', event.id],
    queryFn: () => redesignOrganiserApi.listGuests(event.id),
  });

  const queueQuery = useQuery({
    queryKey: ['redesign-queue', event.id],
    queryFn: () => redesignOrganiserApi.getQueue(event.id),
  });

  const disputesQuery = useQuery({
    queryKey: ['redesign-disputes', event.id],
    queryFn: () => redesignOrganiserApi.listDisputes(event.id),
  });

  const clustersQuery = useQuery({
    queryKey: ['redesign-clusters', event.id],
    queryFn: () => redesignOrganiserApi.listClusters(event.id),
  });

  const refreshAll = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['redesign-responses', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['redesign-guests', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['redesign-queue', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['redesign-disputes', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['redesign-clusters', event.id] }),
      refreshEvent(),
    ]);
  }, [event.id, queryClient, refreshEvent]);

  const isLoading =
    responsesQuery.isLoading ||
    guestsQuery.isLoading ||
    queueQuery.isLoading ||
    disputesQuery.isLoading ||
    clustersQuery.isLoading;

  const firstError =
    responsesQuery.error ||
    guestsQuery.error ||
    queueQuery.error ||
    disputesQuery.error ||
    clustersQuery.error;

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-stone-200 bg-white py-16 text-sm text-stone-500">
        <Loader2 className="h-4 w-4 animate-spin text-burgundy-700" aria-hidden="true" />
        <span>Loading responses, approvals, and groups…</span>
      </div>
    );
  }

  if (firstError) {
    return (
      <div className="flex flex-col items-start justify-between gap-3 rounded-2xl border border-red-200 bg-red-50/70 p-5 sm:flex-row sm:items-center">
        <div className="flex items-start gap-2.5 text-sm text-red-900">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
          <div>
            <p className="font-semibold">Could not load management data</p>
            <p className="mt-0.5 text-xs text-red-700">{getFriendlyErrorMessage(firstError)}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            void refreshAll();
          }}
          className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-50"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  const summary = responsesQuery.data ?? {
    total: 0,
    claimed: 0,
    unclaimed: 0,
    inCluster: 0,
    unclustered: 0,
    pendingQueue: 0,
    openDisputes: 0,
  };
  const unclaimedGuests = (guestsQuery.data ?? []).filter((g) => !g.claimedAt);
  const queueGroups = queueQuery.data ?? [];
  const disputes = disputesQuery.data ?? [];
  const clusters = clustersQuery.data ?? [];

  return (
    <div className="space-y-6">
      <ResponsesPanel
        eventId={event.id}
        eventName={event.name}
        summary={summary}
        unclaimedGuests={unclaimedGuests}
      />
      <QueuePanel eventId={event.id} groups={queueGroups} onUpdated={refreshAll} />
      <DisputesPanel eventId={event.id} disputes={disputes} onUpdated={refreshAll} />
      <ClustersPanel
        eventId={event.id}
        clusters={clusters}
        tables={event.tables}
        onUpdated={refreshAll}
      />
    </div>
  );
}
