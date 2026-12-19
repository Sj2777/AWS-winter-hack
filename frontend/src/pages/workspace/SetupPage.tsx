import { useCallback, useEffect, useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Accessibility, Flame, MapPinOff, Plus, Trash2 } from 'lucide-react';
import { api, ApiError, type Settings, type Table } from '../../api/client';
import { BlueprintSection } from '../../components/setup/BlueprintSection';
import { Modal } from '../../components/ui/Modal';
import { useToast } from '../../components/ui/toastContext';
import { LIMITS, TAG_LABELS } from '../../config/env';
import { useStepDraft } from '../../hooks/useStepDraft';
import type { ExtendedEventSettings } from '../../types/redesign';
import { getExtendedSettings } from '../../utils/eventSettings';
import { useWorkspace } from './WorkspaceContext';
import { generateId } from '../../utils/ids';

interface SetupDraft {
  settings: ExtendedEventSettings;
  tables: Table[];
}

function toDatetimeLocalValue(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function isCustomTable(table: Table, index: number, defaultSeats: number): boolean {
  return (
    table.label !== `Table ${index + 1}` ||
    table.seats !== defaultSeats ||
    table.tags.length > 0 ||
    Boolean(table.position)
  );
}

export function SetupPage() {
  const { event, setSaveBar, notifyRevisionConflict } = useWorkspace();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const serverSetup = useMemo<SetupDraft>(
    () => ({
      settings: getExtendedSettings(event.settings),
      tables: event.tables,
    }),
    [event.settings, event.tables],
  );

  const { draft, setDraft, isDirty, discard, resetTo } = useStepDraft(
    serverSetup,
    event.revision,
  );

  const [tableCountInput, setTableCountInput] = useState<string>(String(draft.tables.length));
  const [pendingTableCount, setPendingTableCount] = useState<number | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [bulkSeatsInput, setBulkSeatsInput] = useState<string>(
    String(draft.settings.defaultSeatsPerTable),
  );

  useEffect(() => {
    setTableCountInput(String(draft.tables.length));
  }, [draft.tables.length]);

  useEffect(() => {
    setBulkSeatsInput(String(draft.settings.defaultSeatsPerTable));
  }, [draft.settings.defaultSeatsPerTable]);

  // Validation
  const validationErrors = useMemo(() => {
    const errors: string[] = [];
    const tableFieldErrors = new Map<string, string>();

    if (
      draft.settings.expectedGuests !== null &&
      (!Number.isInteger(draft.settings.expectedGuests) ||
        draft.settings.expectedGuests < 0 ||
        draft.settings.expectedGuests > LIMITS.MAX_EXPECTED_GUESTS)
    ) {
      errors.push(`Expected guests must be between 0 and ${LIMITS.MAX_EXPECTED_GUESTS}.`);
    }

    if (
      !Number.isInteger(draft.settings.defaultSeatsPerTable) ||
      draft.settings.defaultSeatsPerTable < LIMITS.MIN_SEATS_PER_TABLE ||
      draft.settings.defaultSeatsPerTable > LIMITS.MAX_SEATS_PER_TABLE
    ) {
      errors.push(
        `Default seats per table must be between ${LIMITS.MIN_SEATS_PER_TABLE} and ${LIMITS.MAX_SEATS_PER_TABLE}.`,
      );
    }

    if (draft.tables.length > LIMITS.TABLES_PER_EVENT) {
      errors.push(`Maximum ${LIMITS.TABLES_PER_EVENT} tables allowed per event.`);
    }

    for (const table of draft.tables) {
      const trimmedLabel = table.label.trim();
      if (!trimmedLabel) {
        tableFieldErrors.set(table.id, 'Table label is required.');
      } else if (trimmedLabel.length > LIMITS.MAX_TABLE_LABEL_LENGTH) {
        tableFieldErrors.set(
          table.id,
          `Label must be at most ${LIMITS.MAX_TABLE_LABEL_LENGTH} characters.`,
        );
      } else if (
        !Number.isInteger(table.seats) ||
        table.seats < LIMITS.MIN_SEATS_PER_TABLE ||
        table.seats > LIMITS.MAX_SEATS_PER_TABLE
      ) {
        tableFieldErrors.set(
          table.id,
          `Seats must be ${LIMITS.MIN_SEATS_PER_TABLE}–${LIMITS.MAX_SEATS_PER_TABLE}.`,
        );
      }
    }

    if (tableFieldErrors.size > 0) {
      errors.push(`${tableFieldErrors.size} table row(s) have invalid values.`);
    }

    return {
      errors,
      tableFieldErrors,
      isValid: errors.length === 0,
    };
  }, [draft]);

  const saveMutation = useMutation({
    mutationFn: () =>
      api.saveSetup(event.id, event.revision, {
        settings: draft.settings as unknown as Settings,
        tables: draft.tables.map((t) => ({
          ...t,
          label: t.label.trim(),
        })),
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['event', event.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['events'] });
      void queryClient.invalidateQueries({ queryKey: ['readiness', event.id] });
      resetTo(
        {
          settings: getExtendedSettings(updated.settings),
          tables: updated.tables,
        },
        updated.revision,
      );
      showToast({ title: 'Setup saved', variant: 'success' });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'revision_conflict') {
        notifyRevisionConflict(err.currentRevision);
        return;
      }
      const msg = err instanceof ApiError ? err.message : 'Could not save setup.';
      showToast({ title: 'Save failed', description: msg, variant: 'error' });
    },
  });

  const { mutate: saveSetupMutate, isPending: isSavingSetup } = saveMutation;
  const firstValidationError = validationErrors.errors[0] ?? null;

  const handleSave = useCallback(() => {
    if (!validationErrors.isValid) return;
    saveSetupMutate();
  }, [validationErrors.isValid, saveSetupMutate]);

  const handleDiscard = useCallback(() => {
    discard();
    setSelectedIds(new Set());
  }, [discard]);

  useEffect(() => {
    setSaveBar({
      isDirty,
      isSaving: isSavingSetup,
      canSave: validationErrors.isValid,
      validationSummary: firstValidationError,
      onSave: handleSave,
      onDiscard: handleDiscard,
    });
  }, [
    setSaveBar,
    isDirty,
    isSavingSetup,
    validationErrors.isValid,
    firstValidationError,
    handleSave,
    handleDiscard,
  ]);

  useEffect(() => () => setSaveBar(null), [setSaveBar]);

  const applyTableCount = useCallback((nextCount: number) => {
    const clamped = Math.max(0, Math.min(LIMITS.TABLES_PER_EVENT, nextCount));
    setDraft((prev) => {
      if (clamped === prev.tables.length) return prev;
      if (clamped < prev.tables.length) {
        const kept = prev.tables.slice(0, clamped);
        return { ...prev, tables: kept };
      }
      const added: Table[] = [];
      for (let i = prev.tables.length; i < clamped; i++) {
        added.push({
          id: generateId('t'),
          label: `Table ${i + 1}`,
          seats: prev.settings.defaultSeatsPerTable,
          tags: [],
        });
      }
      return {
        ...prev,
        tables: [...prev.tables, ...added],
      };
    });
    setPendingTableCount(null);
    setTableCountInput(String(clamped));
  }, [setDraft]);

  const handleTableCountBlurOrApply = (rawValue: string) => {
    const parsed = Number(rawValue);
    if (!Number.isInteger(parsed) || parsed < 0 || parsed > LIMITS.TABLES_PER_EVENT) {
      setTableCountInput(String(draft.tables.length));
      return;
    }
    if (parsed < draft.tables.length) {
      setPendingTableCount(parsed);
      return;
    }
    applyTableCount(parsed);
  };

  const toggleTag = (tableId: string, tag: 'warm' | 'accessible') => {
    setDraft((prev) => ({
      ...prev,
      tables: prev.tables.map((t) => {
        if (t.id !== tableId) return t;
        const hasTag = t.tags.includes(tag);
        return {
          ...t,
          tags: hasTag ? t.tags.filter((x) => x !== tag) : [...t.tags, tag],
        };
      }),
    }));
  };

  const updateTableField = <K extends keyof Table>(tableId: string, key: K, value: Table[K]) => {
    setDraft((prev) => ({
      ...prev,
      tables: prev.tables.map((t) => (t.id === tableId ? { ...t, [key]: value } : t)),
    }));
  };

  const handleChangeTablePosition = useCallback(
    (tableId: string, position: { x: number; y: number } | undefined) => {
      setDraft((prev) => ({
        ...prev,
        tables: prev.tables.map((t) => {
          if (t.id !== tableId) return t;
          if (!position) {
            const { position: _removed, ...rest } = t;
            return rest;
          }
          return { ...t, position };
        }),
      }));
    },
    [setDraft],
  );

  const handleSetSeatsForAll = () => {
    const parsed = Number(bulkSeatsInput);
    if (
      !Number.isInteger(parsed) ||
      parsed < LIMITS.MIN_SEATS_PER_TABLE ||
      parsed > LIMITS.MAX_SEATS_PER_TABLE
    ) {
      showToast({
        title: 'Invalid seat count',
        description: `Enter a number from ${LIMITS.MIN_SEATS_PER_TABLE} to ${LIMITS.MAX_SEATS_PER_TABLE}.`,
        variant: 'error',
      });
      return;
    }
    setDraft((prev) => ({
      ...prev,
      tables: prev.tables.map((t) => ({ ...t, seats: parsed })),
    }));
  };

  const handleMarkSelectedWarm = () => {
    if (selectedIds.size === 0) return;
    setDraft((prev) => ({
      ...prev,
      tables: prev.tables.map((t) =>
        selectedIds.has(t.id) && !t.tags.includes('warm')
          ? { ...t, tags: [...t.tags, 'warm'] }
          : t,
      ),
    }));
  };

  const handleToggleSelectAll = () => {
    if (selectedIds.size === draft.tables.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(draft.tables.map((t) => t.id)));
    }
  };

  const totalSeats = draft.tables.reduce((sum, t) => sum + (Number.isFinite(t.seats) ? t.seats : 0), 0);
  const warmTables = draft.tables.filter((t) => t.tags.includes('warm')).length;
  const accessibleTables = draft.tables.filter((t) => t.tags.includes('accessible')).length;

  const removedTablesPreview =
    pendingTableCount !== null ? draft.tables.slice(pendingTableCount) : [];
  const customRemovedCount = removedTablesPreview.filter((t, i) =>
    isCustomTable(t, (pendingTableCount ?? 0) + i, draft.settings.defaultSeatsPerTable),
  ).length;

  return (
    <div className="space-y-6">
      {/* Venue Settings */}
      <section
        aria-labelledby="setup-settings-heading"
        className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 id="setup-settings-heading" className="text-base font-semibold text-stone-900">
              Hall &amp; table settings
            </h2>
            <p className="mt-1 text-sm text-stone-600">
              Configure your table count, default seats per table, and optional expected guest
              target.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs font-medium text-stone-700">
            <span className="rounded-lg bg-ivory px-3 py-1.5 tabular-nums">
              {draft.tables.length} tables · {totalSeats} seats
            </span>
            <span className="rounded-lg bg-amber-50 px-3 py-1.5 tabular-nums text-amber-900">
              {warmTables} warm
            </span>
            <span className="rounded-lg bg-sky-50 px-3 py-1.5 tabular-nums text-sky-900">
              {accessibleTables} accessible
            </span>
          </div>
        </div>

        <div className="mt-5 grid gap-5 sm:grid-cols-3">
          <div>
            <label htmlFor="expected-guests" className="block text-sm font-medium text-stone-800">
              Expected guests <span className="font-normal text-stone-500">(optional)</span>
            </label>
            <input
              id="expected-guests"
              type="number"
              min={0}
              max={LIMITS.MAX_EXPECTED_GUESTS}
              value={draft.settings.expectedGuests ?? ''}
              onChange={(e) => {
                const val = e.target.value;
                setDraft((prev) => ({
                  ...prev,
                  settings: {
                    ...prev.settings,
                    expectedGuests: val === '' ? null : Number(val),
                  },
                }));
              }}
              placeholder="e.g., 400"
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
            />
          </div>

          <div>
            <label htmlFor="table-count" className="block text-sm font-medium text-stone-800">
              Number of tables
            </label>
            <div className="mt-1.5 flex gap-2">
              <input
                id="table-count"
                type="number"
                min={0}
                max={LIMITS.TABLES_PER_EVENT}
                value={tableCountInput}
                onChange={(e) => setTableCountInput(e.target.value)}
                onBlur={(e) => handleTableCountBlurOrApply(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleTableCountBlurOrApply(tableCountInput);
                  }
                }}
                className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
              />
              <button
                type="button"
                onClick={() => handleTableCountBlurOrApply(tableCountInput)}
                className="shrink-0 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-medium text-stone-700 hover:bg-stone-50"
              >
                Apply
              </button>
            </div>
            <p className="mt-1 text-xs text-stone-500">Up to {LIMITS.TABLES_PER_EVENT} tables</p>
          </div>

          <div>
            <label htmlFor="default-seats" className="block text-sm font-medium text-stone-800">
              Default seats per table
            </label>
            <input
              id="default-seats"
              type="number"
              min={LIMITS.MIN_SEATS_PER_TABLE}
              max={LIMITS.MAX_SEATS_PER_TABLE}
              value={draft.settings.defaultSeatsPerTable}
              onChange={(e) => {
                const val = Number(e.target.value);
                setDraft((prev) => ({
                  ...prev,
                  settings: {
                    ...prev.settings,
                    defaultSeatsPerTable: Number.isNaN(val) ? 1 : val,
                  },
                }));
              }}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
            />
            <p className="mt-1 text-xs text-stone-500">
              {LIMITS.MIN_SEATS_PER_TABLE}–{LIMITS.MAX_SEATS_PER_TABLE} seats
            </p>
          </div>
        </div>

        <div className="mt-5 grid gap-5 border-t border-stone-100 pt-5 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label htmlFor="buffer-seats" className="block text-sm font-medium text-stone-800">
              Buffer seats
            </label>
            <input
              id="buffer-seats"
              type="number"
              min={0}
              max={totalSeats || 500}
              value={draft.settings.bufferSeats}
              onChange={(e) => {
                const val = Math.max(0, Number(e.target.value) || 0);
                setDraft((prev) => ({
                  ...prev,
                  settings: { ...prev.settings, bufferSeats: val },
                }));
              }}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
            />
            <p className="mt-1 text-xs text-stone-500">Held for pending walk-ins</p>
          </div>

          <div>
            <label htmlFor="sponsor-limit" className="block text-sm font-medium text-stone-800">
              Plus-one limit
            </label>
            <input
              id="sponsor-limit"
              type="number"
              min={0}
              max={10}
              value={draft.settings.sponsorLimit}
              onChange={(e) => {
                const val = Math.max(0, Math.min(10, Number(e.target.value) || 0));
                setDraft((prev) => ({
                  ...prev,
                  settings: { ...prev.settings, sponsorLimit: val },
                }));
              }}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
            />
            <p className="mt-1 text-xs text-stone-500">Per claimed guest</p>
          </div>

          <div>
            <label htmlFor="max-cluster-size" className="block text-sm font-medium text-stone-800">
              Max group size
            </label>
            <input
              id="max-cluster-size"
              type="number"
              min={1}
              max={30}
              value={draft.settings.maxClusterSize}
              onChange={(e) => {
                const val = Math.max(1, Math.min(30, Number(e.target.value) || 1));
                setDraft((prev) => ({
                  ...prev,
                  settings: { ...prev.settings, maxClusterSize: val },
                }));
              }}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
            />
            <p className="mt-1 text-xs text-stone-500">Max people per seating group</p>
          </div>

          <div>
            <label htmlFor="response-deadline" className="block text-sm font-medium text-stone-800">
              Response deadline
            </label>
            <input
              id="response-deadline"
              type="datetime-local"
              value={toDatetimeLocalValue(draft.settings.deadline)}
              onChange={(e) => {
                const val = e.target.value;
                setDraft((prev) => ({
                  ...prev,
                  settings: {
                    ...prev.settings,
                    deadline: val ? new Date(val).toISOString() : null,
                  },
                }));
              }}
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
            />
            <p className="mt-1 text-xs text-stone-500">
              Timezone: {Intl.DateTimeFormat().resolvedOptions().timeZone || 'Local'}
            </p>
          </div>
        </div>

        {validationErrors.errors.length > 0 && (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800"
          >
            <ul className="list-disc pl-5 space-y-0.5">
              {validationErrors.errors.map((err) => (
                <li key={err}>{err}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Tables List & Bulk Actions */}
      <section
        aria-labelledby="tables-list-heading"
        className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 id="tables-list-heading" className="text-base font-semibold text-stone-900">
              Tables ({draft.tables.length})
            </h2>
            <p className="mt-1 text-sm text-stone-600">
              Tag tables that sit away from cold draughts or offer step-free wheelchair access.
            </p>
          </div>

          <button
            type="button"
            disabled={draft.tables.length >= LIMITS.TABLES_PER_EVENT}
            onClick={() => applyTableCount(draft.tables.length + 1)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-burgundy-200 bg-burgundy-50 px-3.5 py-2 text-sm font-semibold text-burgundy-800 hover:bg-burgundy-100 disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Add table</span>
          </button>
        </div>

        {draft.tables.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stone-200 bg-ivory p-3">
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-2 rounded-lg px-2 py-1 text-xs font-medium text-stone-700">
                <input
                  type="checkbox"
                  checked={
                    draft.tables.length > 0 && selectedIds.size === draft.tables.length
                  }
                  onChange={handleToggleSelectAll}
                  className="h-4 w-4 rounded border-stone-300 text-burgundy-700"
                />
                <span>
                  Select all ({selectedIds.size}/{draft.tables.length})
                </span>
              </label>

              <button
                type="button"
                disabled={selectedIds.size === 0}
                onClick={handleMarkSelectedWarm}
                className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Flame className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Mark selected as warm</span>
              </button>
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="bulk-seats-input" className="text-xs font-medium text-stone-700">
                Set seats for all:
              </label>
              <input
                id="bulk-seats-input"
                type="number"
                min={LIMITS.MIN_SEATS_PER_TABLE}
                max={LIMITS.MAX_SEATS_PER_TABLE}
                value={bulkSeatsInput}
                onChange={(e) => setBulkSeatsInput(e.target.value)}
                className="w-16 rounded-lg border border-stone-300 bg-white px-2 py-1 text-xs tabular-nums text-stone-900"
              />
              <button
                type="button"
                onClick={handleSetSeatsForAll}
                className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
              >
                Apply to all
              </button>
            </div>
          </div>
        )}

        {draft.tables.length === 0 ? (
          <div className="mt-5 rounded-2xl border border-dashed border-stone-300 bg-ivory/60 px-6 py-10 text-center">
            <p className="text-sm font-medium text-stone-800">No tables configured yet.</p>
            <p className="mt-1 text-xs text-stone-600">
              Set the number of tables above or click &ldquo;Add table&rdquo; to begin.
            </p>
          </div>
        ) : (
          <div className="mt-4 divide-y divide-stone-100 rounded-2xl border border-stone-200">
            {draft.tables.map((table, index) => {
              const rowError = validationErrors.tableFieldErrors.get(table.id);
              const isWarm = table.tags.includes('warm');
              const isAccessible = table.tags.includes('accessible');

              return (
                <div
                  key={table.id}
                  className="flex flex-wrap items-center justify-between gap-3 p-3.5 sm:px-4"
                >
                  <div className="flex flex-wrap items-center gap-3">
                    <input
                      type="checkbox"
                      checked={selectedIds.has(table.id)}
                      onChange={(e) => {
                        setSelectedIds((prev) => {
                          const next = new Set(prev);
                          if (e.target.checked) next.add(table.id);
                          else next.delete(table.id);
                          return next;
                        });
                      }}
                      aria-label={`Select ${table.label || `Table ${index + 1}`}`}
                      className="h-4 w-4 rounded border-stone-300 text-burgundy-700"
                    />
                    <span className="w-7 text-xs font-semibold tabular-nums text-stone-500">
                      #{index + 1}
                    </span>

                    <div>
                      <label htmlFor={`table-label-${table.id}`} className="sr-only">
                        Table {index + 1} label
                      </label>
                      <input
                        id={`table-label-${table.id}`}
                        type="text"
                        value={table.label}
                        maxLength={LIMITS.MAX_TABLE_LABEL_LENGTH}
                        onChange={(e) => updateTableField(table.id, 'label', e.target.value)}
                        className="w-40 rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm font-medium text-stone-900 focus:border-burgundy-700"
                        placeholder="Table label"
                      />
                    </div>

                    <div className="flex items-center gap-1.5">
                      <label
                        htmlFor={`table-seats-${table.id}`}
                        className="text-xs text-stone-600"
                      >
                        Seats
                      </label>
                      <input
                        id={`table-seats-${table.id}`}
                        type="number"
                        min={LIMITS.MIN_SEATS_PER_TABLE}
                        max={LIMITS.MAX_SEATS_PER_TABLE}
                        value={table.seats}
                        onChange={(e) =>
                          updateTableField(table.id, 'seats', Number(e.target.value))
                        }
                        className="w-16 rounded-lg border border-stone-300 px-2 py-1.5 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      aria-pressed={isWarm}
                      onClick={() => toggleTag(table.id, 'warm')}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                        isWarm
                          ? 'border-amber-400 bg-amber-100 text-amber-950'
                          : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50'
                      }`}
                    >
                      <Flame className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{TAG_LABELS.warm}</span>
                    </button>

                    <button
                      type="button"
                      aria-pressed={isAccessible}
                      onClick={() => toggleTag(table.id, 'accessible')}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                        isAccessible
                          ? 'border-sky-400 bg-sky-100 text-sky-950'
                          : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50'
                      }`}
                    >
                      <Accessibility className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{TAG_LABELS.accessible}</span>
                    </button>

                    {table.position && (
                      <button
                        type="button"
                        onClick={() => handleChangeTablePosition(table.id, undefined)}
                        className="inline-flex items-center gap-1 rounded-lg border border-stone-200 px-2 py-1 text-xs text-stone-600 hover:bg-stone-50"
                        title="Unplace marker from blueprint"
                      >
                        <MapPinOff className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Unplace</span>
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() =>
                        setDraft((prev) => ({
                          ...prev,
                          tables: prev.tables.filter((t) => t.id !== table.id),
                        }))
                      }
                      aria-label={`Remove ${table.label || `Table ${index + 1}`}`}
                      className="rounded-lg p-1.5 text-stone-400 transition hover:bg-red-50 hover:text-red-700"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </div>

                  {rowError && (
                    <p className="w-full text-xs font-medium text-red-700">{rowError}</p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Blueprint Upload & Placement */}
      <BlueprintSection
        eventId={event.id}
        blueprint={event.blueprint ?? null}
        tables={draft.tables}
        onChangeTablePosition={handleChangeTablePosition}
      />

      {/* Confirm Reducing Table Count */}
      <Modal
        open={pendingTableCount !== null}
        onClose={() => {
          setPendingTableCount(null);
          setTableCountInput(String(draft.tables.length));
        }}
        title="Remove tables?"
        description={
          pendingTableCount !== null
            ? `Reducing the table count from ${draft.tables.length} to ${pendingTableCount} will remove ${
                draft.tables.length - pendingTableCount
              } table(s)${
                customRemovedCount > 0
                  ? ` (${customRemovedCount} with custom labels, seat counts, tags, or blueprint positions)`
                  : ''
              }.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => {
              setPendingTableCount(null);
              setTableCountInput(String(draft.tables.length));
            }}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => pendingTableCount !== null && applyTableCount(pendingTableCount)}
            className="rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700"
          >
            Remove tables
          </button>
        </div>
      </Modal>
    </div>
  );
}
