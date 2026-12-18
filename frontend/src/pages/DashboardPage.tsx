import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Calendar,
  CalendarPlus,
  Loader2,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
  Upload,
  Users,
  Armchair,
} from 'lucide-react';
import { api, ApiError, type EventSummary } from '../api/client';
import { Modal } from '../components/ui/Modal';
import { useToast } from '../components/ui/toastContext';
import { getAppConfig, LIMITS } from '../config/env';
import { parseGuestsCsvForPreview } from '../mocks/csvParser';
import { readSpreadsheetFileAsCsv } from '../utils/excelGuests';

function formatDate(dateStr: string | null | undefined): string {
  if (!dateStr) return 'Date not set';
  const parsed = new Date(`${dateStr}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return dateStr;
  return parsed.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function formatUpdatedAt(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function DashboardPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [newDate, setNewDate] = useState('');
  const [newGuestCsv, setNewGuestCsv] = useState<string | null>(null);
  const [newGuestSummary, setNewGuestSummary] = useState<string | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);

  const [renameTarget, setRenameTarget] = useState<EventSummary | null>(null);
  const [renameName, setRenameName] = useState('');
  const [renameDate, setRenameDate] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<EventSummary | null>(null);

  const eventsQuery = useQuery({
    queryKey: ['events'],
    queryFn: () => api.listEvents(),
  });

  const createMutation = useMutation({
    mutationFn: async (payload: { name: string; date: string | null; guestCsv: string | null }) => {
      const created = await api.createEvent({ name: payload.name, date: payload.date });
      if (!payload.guestCsv) return created;

      const preview = await api.previewGuestImport(created.id, payload.guestCsv);
      if (preview.errors.length > 0) {
        throw new Error(preview.errors[0]?.message ?? 'Guest sheet has validation errors.');
      }
      if (preview.families.length > 0) {
        return api.saveGuests(created.id, created.revision, {
          families: preview.families,
          constraints: [],
        });
      }
      return created;
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ['events'] });
      queryClient.setQueryData(['event', created.id], created);
      setCreateOpen(false);
      setNewName('');
      setNewDate('');
      setNewGuestCsv(null);
      setNewGuestSummary(null);
      setCreateError(null);
      showToast({ title: 'Event created', description: created.name, variant: 'success' });
      navigate(`/events/${created.id}/setup`);
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError || err instanceof Error ? err.message : 'Could not create event.';
      setCreateError(msg);
      showToast({ title: 'Could not create event', description: msg, variant: 'error' });
    },
  });

  const renameMutation = useMutation({
    mutationFn: ({ id, name, date }: { id: string; name: string; date: string | null }) =>
      api.updateEvent(id, { name, date }),
    onSuccess: (updated) => {
      void queryClient.invalidateQueries({ queryKey: ['events'] });
      queryClient.setQueryData(['event', updated.id], updated);
      setRenameTarget(null);
      setRenameError(null);
      showToast({ title: 'Event updated', variant: 'success' });
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : 'Could not update event.';
      setRenameError(msg);
      showToast({ title: 'Could not update event', description: msg, variant: 'error' });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteEvent(id),
    onSuccess: (_data, id) => {
      void queryClient.invalidateQueries({ queryKey: ['events'] });
      queryClient.removeQueries({ queryKey: ['event', id] });
      setDeleteTarget(null);
      showToast({ title: 'Event deleted', variant: 'info' });
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : 'Could not delete event.';
      showToast({ title: 'Could not delete event', description: msg, variant: 'error' });
    },
  });

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newName.trim();
    if (!trimmed) {
      setCreateError('Event name is required.');
      return;
    }
    if (trimmed.length > LIMITS.MAX_NAME_LENGTH) {
      setCreateError(`Event name must be ${LIMITS.MAX_NAME_LENGTH} characters or fewer.`);
      return;
    }
    setCreateError(null);
    createMutation.mutate({
      name: trimmed,
      date: newDate ? newDate : null,
      guestCsv: newGuestCsv,
    });
  };

  const handleCreateFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const csv = await readSpreadsheetFileAsCsv(file);
      if (getAppConfig().authMode === 'mock') {
        const preview = parseGuestsCsvForPreview(csv);
        if (preview.errors.length > 0) {
          setCreateError(preview.errors[0]?.message ?? 'Invalid guest file.');
          setNewGuestCsv(null);
          setNewGuestSummary(null);
          return;
        }
        const memberCount = preview.families.reduce((sum, f) => sum + f.members.length, 0);
        setNewGuestSummary(
          `${file.name} (${memberCount} guests, ${preview.families.length} families)`,
        );
      } else {
        setNewGuestSummary(`${file.name} (ready to import on create)`);
      }
      setCreateError(null);
      setNewGuestCsv(csv);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'Could not read Excel/CSV file.');
      setNewGuestCsv(null);
      setNewGuestSummary(null);
    }
  };

  const openRename = (ev: EventSummary) => {
    setRenameTarget(ev);
    setRenameName(ev.name);
    setRenameDate(ev.date ?? '');
    setRenameError(null);
  };

  const handleRenameSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameTarget) return;
    const trimmed = renameName.trim();
    if (!trimmed) {
      setRenameError('Event name is required.');
      return;
    }
    if (trimmed.length > LIMITS.MAX_NAME_LENGTH) {
      setRenameError(`Event name must be ${LIMITS.MAX_NAME_LENGTH} characters or fewer.`);
      return;
    }
    setRenameError(null);
    renameMutation.mutate({
      id: renameTarget.id,
      name: trimmed,
      date: renameDate ? renameDate : null,
    });
  };

  const events = eventsQuery.data ?? [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">Your events</h1>
          <p className="mt-1 text-sm text-stone-600">
            Select a wedding event to configure tables, guests, and seating readiness.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setCreateError(null);
            setNewName('');
            setNewDate('');
            setCreateOpen(true);
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Create event</span>
        </button>
      </div>

      {eventsQuery.isLoading ? (
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="h-44 animate-pulse rounded-2xl border border-stone-200 bg-white p-5"
            >
              <div className="h-5 w-2/3 rounded bg-stone-200" />
              <div className="mt-3 h-4 w-1/3 rounded bg-stone-100" />
              <div className="mt-10 h-8 w-full rounded bg-stone-100" />
            </div>
          ))}
        </div>
      ) : eventsQuery.isError ? (
        <div className="mt-8 rounded-2xl border border-red-200 bg-white p-8 text-center">
          <AlertCircle className="mx-auto h-8 w-8 text-red-600" aria-hidden="true" />
          <h2 className="mt-3 text-base font-semibold text-stone-900">
            Could not load your events
          </h2>
          <p className="mt-1 text-sm text-stone-600">
            {eventsQuery.error instanceof Error
              ? eventsQuery.error.message
              : 'Please check your connection and try again.'}
          </p>
          <button
            type="button"
            onClick={() => void eventsQuery.refetch()}
            className="mt-4 inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </div>
      ) : events.length === 0 ? (
        <div className="mt-10 rounded-3xl border border-dashed border-stone-300 bg-white px-6 py-16 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-burgundy-50 text-burgundy-700">
            <CalendarPlus className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="mt-4 text-lg font-semibold text-stone-900">
            No events yet — create your first event
          </h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-stone-600">
            Start by naming your wedding event and optionally setting its date. You can set up
            tables and import your guest list next.
          </p>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="mt-6 inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Create first event</span>
          </button>
        </div>
      ) : (
        <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {events.map((ev) => (
            <article
              key={ev.id}
              className="group flex flex-col justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-xs transition hover:border-burgundy-200 hover:shadow-md"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <Link
                    to={`/events/${ev.id}/setup`}
                    className="text-lg font-semibold text-stone-900 transition hover:text-burgundy-700"
                  >
                    {ev.name}
                  </Link>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => openRename(ev)}
                      className="rounded-lg p-1.5 text-stone-500 transition hover:bg-stone-100 hover:text-stone-900"
                      aria-label={`Edit details for ${ev.name}`}
                      title="Rename or change date"
                    >
                      <Pencil className="h-4 w-4" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(ev)}
                      className="rounded-lg p-1.5 text-stone-500 transition hover:bg-red-50 hover:text-red-700"
                      aria-label={`Delete ${ev.name}`}
                      title="Delete event"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>
                </div>

                <div className="mt-2 flex items-center gap-1.5 text-xs text-stone-600">
                  <Calendar className="h-3.5 w-3.5 text-stone-400" aria-hidden="true" />
                  <span>{formatDate(ev.date)}</span>
                </div>

                <div className="mt-5 grid grid-cols-2 gap-3 rounded-xl bg-ivory p-3">
                  <div className="flex items-center gap-2">
                    <Users className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
                    <div>
                      <p className="text-sm font-semibold tabular-nums text-stone-900">
                        {ev.memberCount}
                      </p>
                      <p className="text-[11px] text-stone-600">Guests</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Armchair className="h-4 w-4 text-amber-700" aria-hidden="true" />
                    <div>
                      <p className="text-sm font-semibold tabular-nums text-stone-900">
                        {ev.tableCount}
                      </p>
                      <p className="text-[11px] text-stone-600">Tables</p>
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-5 flex items-center justify-between border-t border-stone-100 pt-3">
                <span className="text-xs text-stone-500">
                  Updated {formatUpdatedAt(ev.updatedAt)}
                </span>
                <Link
                  to={`/events/${ev.id}/setup`}
                  className="text-xs font-semibold text-burgundy-700 hover:text-burgundy-800"
                >
                  Open workspace →
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Create Event Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create event"
        description="Name your wedding event. You can rename it or adjust the date later."
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          <div>
            <label htmlFor="create-event-name" className="block text-sm font-medium text-stone-800">
              Event name
            </label>
            <input
              id="create-event-name"
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              maxLength={LIMITS.MAX_NAME_LENGTH}
              placeholder="e.g., Sharma–Verma Wedding"
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
              required
            />
          </div>

          <div>
            <label htmlFor="create-event-date" className="block text-sm font-medium text-stone-800">
              Event date <span className="font-normal text-stone-500">(optional)</span>
            </label>
            <input
              id="create-event-date"
              type="date"
              value={newDate}
              onChange={(e) => setNewDate(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
            />
          </div>

          <div>
            <label
              htmlFor="create-event-excel"
              className="block text-sm font-medium text-stone-800"
            >
              Guest Excel / CSV <span className="font-normal text-stone-500">(optional)</span>
            </label>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <label
                htmlFor="create-event-excel"
                className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-800 hover:bg-stone-50"
              >
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Upload Excel / CSV</span>
              </label>
              <input
                id="create-event-excel"
                type="file"
                accept=".xlsx,.xls,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
                className="sr-only"
                onChange={(e) => void handleCreateFileChange(e)}
              />
              {newGuestSummary && (
                <span className="text-xs font-medium text-emerald-800">{newGuestSummary}</span>
              )}
            </div>
          </div>

          {createError && (
            <p role="alert" className="text-sm text-red-700">
              {createError}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-60"
            >
              {createMutation.isPending && (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              )}
              <span>Create event</span>
            </button>
          </div>
        </form>
      </Modal>

      {/* Rename Event Modal */}
      <Modal
        open={Boolean(renameTarget)}
        onClose={() => setRenameTarget(null)}
        title="Edit event details"
      >
        <form onSubmit={handleRenameSubmit} className="space-y-4">
          <div>
            <label htmlFor="rename-event-name" className="block text-sm font-medium text-stone-800">
              Event name
            </label>
            <input
              id="rename-event-name"
              type="text"
              value={renameName}
              onChange={(e) => setRenameName(e.target.value)}
              maxLength={LIMITS.MAX_NAME_LENGTH}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
              required
            />
          </div>

          <div>
            <label htmlFor="rename-event-date" className="block text-sm font-medium text-stone-800">
              Event date <span className="font-normal text-stone-500">(optional)</span>
            </label>
            <input
              id="rename-event-date"
              type="date"
              value={renameDate}
              onChange={(e) => setRenameDate(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
            />
          </div>

          {renameError && (
            <p role="alert" className="text-sm text-red-700">
              {renameError}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setRenameTarget(null)}
              className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={renameMutation.isPending}
              className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-60"
            >
              {renameMutation.isPending && (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              )}
              <span>Save changes</span>
            </button>
          </div>
        </form>
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Delete event?"
        description={
          deleteTarget
            ? `This permanently deletes "${deleteTarget.name}" along with its tables, guest list, and blueprint.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setDeleteTarget(null)}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
            className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60"
          >
            {deleteMutation.isPending && (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            )}
            <span>Delete event</span>
          </button>
        </div>
      </Modal>
    </div>
  );
}
