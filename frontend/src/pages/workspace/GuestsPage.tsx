import { useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Accessibility, Loader2, Plus, Search, Trash2 } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import { GuestConstraintsCard } from '../../components/guests/GuestConstraintsCard';
import { NameAgeImportCard } from '../../components/guests/NameAgeImportCard';
import { useToast } from '../../components/ui/toastContext';
import { LIMITS } from '../../config/env';
import type { FamilySide, Guest, RedesignConstraint } from '../../types/redesign';
import { useWorkspace } from './WorkspaceContext';

export function GuestsPage() {
  const { event, refreshEvent } = useWorkspace();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [newName, setNewName] = useState('');
  const [newAge, setNewAge] = useState('35');
  const [newSide, setNewSide] = useState<FamilySide | ''>('');
  const [newVip, setNewVip] = useState('0');
  const [newWheelchair, setNewWheelchair] = useState(false);

  const guestsQuery = useQuery({
    queryKey: ['redesignOrganiserGuests', event.id],
    queryFn: () => redesignOrganiserApi.listGuests(event.id),
  });

  const clustersQuery = useQuery({
    queryKey: ['redesignOrganiserClusters', event.id],
    queryFn: () => redesignOrganiserApi.listClusters(event.id),
  });

  const clusterNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of clustersQuery.data ?? []) {
      map.set(c.id, c.name);
    }
    return map;
  }, [clustersQuery.data]);

  const refreshAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['redesignOrganiserGuests', event.id] }),
      queryClient.invalidateQueries({ queryKey: ['redesignOrganiserClusters', event.id] }),
      refreshEvent(),
    ]);
  };

  const addMutation = useMutation({
    mutationFn: () =>
      redesignOrganiserApi.createGuest(event.id, {
        name: newName.trim(),
        age: Number(newAge),
        familySide: newSide || null,
        vipTier: Number(newVip),
        wheelchair: newWheelchair,
      }),
    onSuccess: async () => {
      setNewName('');
      setNewAge('35');
      setNewSide('');
      setNewVip('0');
      setNewWheelchair(false);
      await refreshAll();
      showToast({ title: 'Guest added', variant: 'success' });
    },
    onError: (err) => {
      showToast({
        title: 'Could not add guest',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    },
  });

  const patchMutation = useMutation({
    mutationFn: ({ guestId, patch }: { guestId: string; patch: Partial<Guest> }) =>
      redesignOrganiserApi.patchGuest(event.id, guestId, patch),
    onSuccess: async () => {
      await refreshAll();
    },
    onError: (err) => {
      showToast({
        title: 'Update failed',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (guestId: string) => redesignOrganiserApi.deleteGuest(event.id, guestId),
    onSuccess: async () => {
      await refreshAll();
      showToast({ title: 'Guest removed', variant: 'info' });
    },
    onError: (err) => {
      showToast({
        title: 'Could not remove guest',
        description: getFriendlyErrorMessage(err),
        variant: 'error',
      });
    },
  });

  const guests = useMemo(() => guestsQuery.data ?? [], [guestsQuery.data]);
  const filteredGuests = useMemo(() => {
    const q = search.trim().toLowerCase();
    return guests.filter((g) => {
      if (statusFilter === 'claimed' && !g.claimedAt) return false;
      if (statusFilter === 'unclaimed' && g.claimedAt) return false;
      if (
        statusFilter !== 'all' &&
        statusFilter !== 'claimed' &&
        statusFilter !== 'unclaimed' &&
        g.status !== statusFilter
      ) {
        return false;
      }
      if (!q) return true;
      return g.name.toLowerCase().includes(q) || (g.phone ?? '').toLowerCase().includes(q);
    });
  }, [guests, search, statusFilter]);

  const initialConstraints: RedesignConstraint[] = event.constraints.map((c) => ({
    id: c.id,
    type: (c.type as string) === 'feud' ? 'feud' : 'keep_apart',
    memberIds: [c.memberIds[0] ?? '', c.memberIds[1] ?? ''],
  }));

  const handleAddSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    addMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <NameAgeImportCard eventId={event.id} onImported={refreshAll} />

      {/* Add single guest (any phase, including late adds) */}
      <section
        aria-labelledby="add-guest-heading"
        className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
      >
        <h2 id="add-guest-heading" className="text-base font-semibold text-stone-900">
          Add guest
        </h2>
        <form onSubmit={handleAddSubmit} className="mt-3 grid gap-3 sm:grid-cols-6">
          <input
            type="text"
            aria-label="New guest name"
            maxLength={LIMITS.MAX_NAME_LENGTH}
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Full name"
            className="rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 sm:col-span-2"
            required
          />
          <input
            type="number"
            aria-label="New guest age"
            min={LIMITS.MIN_AGE}
            max={LIMITS.MAX_AGE}
            value={newAge}
            onChange={(e) => setNewAge(e.target.value)}
            className="rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900"
            required
          />
          <select
            aria-label="New guest family side"
            value={newSide}
            onChange={(e) => setNewSide(e.target.value as FamilySide | '')}
            className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900"
          >
            <option value="">Side (none)</option>
            <option value="bride">Bride</option>
            <option value="groom">Groom</option>
          </select>
          <select
            aria-label="New guest VIP tier"
            value={newVip}
            onChange={(e) => setNewVip(e.target.value)}
            className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900"
          >
            {[0, 1, 2, 3, 4, 5].map((tier) => (
              <option key={tier} value={tier}>
                VIP {tier}
              </option>
            ))}
          </select>
          <div className="flex items-center justify-between gap-2">
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-stone-700">
              <input
                type="checkbox"
                checked={newWheelchair}
                onChange={(e) => setNewWheelchair(e.target.checked)}
                className="h-4 w-4 rounded border-stone-300"
              />
              <span>WC</span>
            </label>
            <button
              type="submit"
              disabled={addMutation.isPending}
              className="inline-flex items-center gap-1 rounded-xl bg-burgundy-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
            >
              {addMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>Add</span>
            </button>
          </div>
        </form>
      </section>

      {/* Guest Table */}
      <section
        aria-labelledby="guest-table-heading"
        className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="guest-table-heading" className="text-base font-semibold text-stone-900">
            Guest list ({guests.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stone-400"
                aria-hidden="true"
              />
              <input
                type="search"
                aria-label="Search guest table"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name or phone…"
                className="rounded-xl border border-stone-300 py-1.5 pl-8 pr-3 text-xs text-stone-900"
              />
            </div>
            <select
              aria-label="Filter guests"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-xl border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-medium text-stone-700"
            >
              <option value="all">All</option>
              <option value="claimed">Claimed</option>
              <option value="unclaimed">Unclaimed</option>
              <option value="invited">Invited</option>
              <option value="approved">Approved</option>
              <option value="pending">Pending</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
        </div>

        {guestsQuery.isLoading ? (
          <div className="mt-4 flex items-center gap-2 text-sm text-stone-500">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading guests…
          </div>
        ) : filteredGuests.length === 0 ? (
          <p className="mt-4 rounded-xl bg-ivory p-6 text-center text-sm text-stone-600">
            No guests match your filter yet.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-stone-200 text-stone-600">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Name</th>
                  <th className="py-2 pr-3 font-semibold">Age</th>
                  <th className="py-2 pr-3 font-semibold">Status</th>
                  <th className="py-2 pr-3 font-semibold">Claimed</th>
                  <th className="py-2 pr-3 font-semibold">Phone</th>
                  <th className="py-2 pr-3 font-semibold">Group</th>
                  <th className="py-2 pr-3 font-semibold">Tags</th>
                  <th className="py-2 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {filteredGuests.map((g) => (
                  <tr key={g.id} className="hover:bg-ivory/60">
                    <td className="py-2.5 pr-3 font-semibold text-stone-900">{g.name}</td>
                    <td className="py-2.5 pr-3 tabular-nums text-stone-600">{g.age}</td>
                    <td className="py-2.5 pr-3 capitalize text-stone-700">{g.status}</td>
                    <td className="py-2.5 pr-3">
                      {g.claimedAt ? (
                        <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-900">
                          Filled
                        </span>
                      ) : (
                        <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] text-stone-600">
                          Unclaimed
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-stone-600">
                      {g.phone || '—'}
                    </td>
                    <td className="py-2.5 pr-3 text-stone-700">
                      {g.clusterId ? clusterNameById.get(g.clusterId) ?? g.clusterId : '—'}
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          aria-label={`Family side for ${g.name}`}
                          value={g.familySide ?? ''}
                          onChange={(e) =>
                            patchMutation.mutate({
                              guestId: g.id,
                              patch: { familySide: (e.target.value as FamilySide) || null },
                            })
                          }
                          className="rounded-lg border border-stone-200 bg-white px-1.5 py-1 text-[11px]"
                        >
                          <option value="">Side</option>
                          <option value="bride">Bride</option>
                          <option value="groom">Groom</option>
                        </select>
                        <select
                          aria-label={`VIP tier for ${g.name}`}
                          value={g.vipTier}
                          onChange={(e) =>
                            patchMutation.mutate({
                              guestId: g.id,
                              patch: { vipTier: Number(e.target.value) },
                            })
                          }
                          className="rounded-lg border border-stone-200 bg-white px-1.5 py-1 text-[11px]"
                        >
                          {[0, 1, 2, 3, 4, 5].map((tier) => (
                            <option key={tier} value={tier}>
                              VIP {tier}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          aria-label={`Toggle wheelchair for ${g.name}`}
                          aria-pressed={g.wheelchair}
                          onClick={() =>
                            patchMutation.mutate({
                              guestId: g.id,
                              patch: { wheelchair: !g.wheelchair },
                            })
                          }
                          className={`inline-flex items-center gap-1 rounded-lg border px-1.5 py-1 text-[11px] font-medium ${
                            g.wheelchair
                              ? 'border-sky-300 bg-sky-50 text-sky-900'
                              : 'border-stone-200 bg-white text-stone-500'
                          }`}
                        >
                          <Accessibility className="h-3 w-3" aria-hidden="true" />
                        </button>
                      </div>
                    </td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        aria-label={`Delete ${g.name}`}
                        disabled={deleteMutation.isPending}
                        onClick={() => deleteMutation.mutate(g.id)}
                        className="rounded-lg p-1.5 text-stone-400 hover:bg-red-50 hover:text-red-700"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <GuestConstraintsCard
        eventId={event.id}
        guests={guests}
        initialConstraints={initialConstraints}
        onUpdated={refreshAll}
      />
    </div>
  );
}
