import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  Plus,
  Search,
  Users,
} from 'lucide-react';
import { api, ApiError, type Constraint, type Family, type Member } from '../../api/client';
import { CsvImportTab } from '../../components/guests/CsvImportTab';
import { FamilyCard } from '../../components/guests/FamilyCard';
import { Modal } from '../../components/ui/Modal';
import { useToast } from '../../components/ui/toastContext';
import { LIMITS } from '../../config/env';
import { useStepDraft } from '../../hooks/useStepDraft';
import { generateId } from '../../utils/ids';
import { useWorkspace } from './WorkspaceContext';

interface GuestsDraft {
  families: Family[];
  constraints: Constraint[];
}

export function GuestsPage() {
  const { event, setSaveBar, notifyRevisionConflict } = useWorkspace();
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const serverGuests = useMemo<GuestsDraft>(
    () => ({
      families: event.families,
      constraints: event.constraints,
    }),
    [event.families, event.constraints],
  );

  const { draft, setDraft, isDirty, discard, resetTo } = useStepDraft(
    serverGuests,
    event.revision,
  );

  const [activeTab, setActiveTab] = useState<'manual' | 'csv'>('manual');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
  const [newFamilyName, setNewFamilyName] = useState('');
  const [newFamilyError, setNewFamilyError] = useState<string | null>(null);
  const [deleteFamilyTarget, setDeleteFamilyTarget] = useState<Family | null>(null);
  const [separateFirst, setSeparateFirst] = useState('');
  const [separateSecond, setSeparateSecond] = useState('');

  const totals = useMemo(() => {
    let members = 0;
    let uncertain = 0;
    for (const family of draft.families) {
      members += family.members.length;
      for (const m of family.members) {
        if (m.uncertain) uncertain++;
      }
    }
    return {
      families: draft.families.length,
      members,
      confirmed: members - uncertain,
      uncertain,
    };
  }, [draft.families]);

  const validation = useMemo(() => {
    const errors: string[] = [];

    if (totals.members > LIMITS.MEMBERS_PER_EVENT) {
      errors.push(
        `Guest list has ${totals.members} members, exceeding the ${LIMITS.MEMBERS_PER_EVENT} limit.`,
      );
    }

    for (const family of draft.families) {
      const fName = family.name.trim();
      if (!fName || fName.length > LIMITS.MAX_NAME_LENGTH) {
        errors.push(`Every family needs a name (1–${LIMITS.MAX_NAME_LENGTH} characters).`);
        break;
      }
      if (family.members.length > LIMITS.MEMBERS_PER_FAMILY) {
        errors.push(
          `Family "${family.name}" has ${family.members.length} members (max ${LIMITS.MEMBERS_PER_FAMILY}).`,
        );
        break;
      }
      for (const member of family.members) {
        const mName = member.name.trim();
        if (!mName || mName.length > LIMITS.MAX_NAME_LENGTH) {
          errors.push(`Every member in "${family.name}" needs a valid name.`);
          break;
        }
        if (
          !Number.isInteger(member.age) ||
          member.age < LIMITS.MIN_AGE ||
          member.age > LIMITS.MAX_AGE
        ) {
          errors.push(
            `Member "${member.name}" needs an age between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`,
          );
          break;
        }
      }
    }

    return {
      errors,
      isValid: errors.length === 0,
    };
  }, [draft.families, totals.members]);

  const saveMutation = useMutation({
    mutationFn: () => {
      const cleanedFamilies = draft.families.map((f) => ({
        ...f,
        name: f.name.trim(),
        members: f.members.map((m) => ({
          ...m,
          name: m.name.trim(),
        })),
      }));
      const memberIds = new Set(
        cleanedFamilies.flatMap((f) => f.members.map((m) => m.id)),
      );
      const validConstraints = draft.constraints.filter((c) =>
        c.memberIds.every((id) => memberIds.has(id)),
      );
      return api.saveGuests(event.id, event.revision, {
        families: cleanedFamilies,
        constraints: validConstraints,
      });
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(['event', event.id], updated);
      void queryClient.invalidateQueries({ queryKey: ['events'] });
      void queryClient.invalidateQueries({ queryKey: ['readiness', event.id] });
      resetTo(
        {
          families: updated.families,
          constraints: updated.constraints,
        },
        updated.revision,
      );
      showToast({ title: 'Guests saved', variant: 'success' });
    },
    onError: (err) => {
      if (err instanceof ApiError && err.code === 'revision_conflict') {
        notifyRevisionConflict(err.currentRevision);
        return;
      }
      const msg = err instanceof ApiError ? err.message : 'Could not save guests.';
      showToast({ title: 'Save failed', description: msg, variant: 'error' });
    },
  });

  const { mutate: saveGuestsMutate, isPending: isSavingGuests } = saveMutation;
  const firstValidationError = validation.errors[0] ?? null;

  const handleSave = useCallback(() => {
    if (!validation.isValid) return;
    saveGuestsMutate();
  }, [validation.isValid, saveGuestsMutate]);

  const handleDiscard = useCallback(() => {
    discard();
    setExpandedIds(new Set());
  }, [discard]);

  useEffect(() => {
    setSaveBar({
      isDirty,
      isSaving: isSavingGuests,
      canSave: validation.isValid,
      validationSummary: firstValidationError,
      onSave: handleSave,
      onDiscard: handleDiscard,
    });
  }, [
    setSaveBar,
    isDirty,
    isSavingGuests,
    validation.isValid,
    firstValidationError,
    handleSave,
    handleDiscard,
  ]);

  useEffect(() => () => setSaveBar(null), [setSaveBar]);

  const handleAddFamily = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newFamilyName.trim();
    if (!trimmed) {
      setNewFamilyError('Family name is required.');
      return;
    }
    if (trimmed.length > LIMITS.MAX_NAME_LENGTH) {
      setNewFamilyError(`Family name must be ${LIMITS.MAX_NAME_LENGTH} characters or fewer.`);
      return;
    }
    setNewFamilyError(null);
    const id = generateId('f');
    setDraft((prev) => ({
      ...prev,
      families: [{ id, name: trimmed, members: [] }, ...prev.families],
    }));
    setExpandedIds((prev) => new Set(prev).add(id));
    setNewFamilyName('');
  };

  const handleToggleExpand = useCallback((familyId: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(familyId)) next.delete(familyId);
      else next.add(familyId);
      return next;
    });
  }, []);

  const handleRenameFamily = useCallback(
    (familyId: string, name: string) => {
      setDraft((prev) => ({
        ...prev,
        families: prev.families.map((f) => (f.id === familyId ? { ...f, name } : f)),
      }));
    },
    [setDraft],
  );

  const handleRequestDeleteFamily = useCallback((family: Family) => {
    setDeleteFamilyTarget(family);
  }, []);

  const confirmDeleteFamily = () => {
    if (!deleteFamilyTarget) return;
    setDraft((prev) => ({
      ...prev,
      families: prev.families.filter((f) => f.id !== deleteFamilyTarget.id),
    }));
    setExpandedIds((prev) => {
      const next = new Set(prev);
      next.delete(deleteFamilyTarget.id);
      return next;
    });
    setDeleteFamilyTarget(null);
  };

  const handleAddMember = useCallback(
    (familyId: string, member: Member) => {
      setDraft((prev) => ({
        ...prev,
        families: prev.families.map((f) =>
          f.id === familyId ? { ...f, members: [...f.members, member] } : f,
        ),
      }));
    },
    [setDraft],
  );

  const handleUpdateMember = useCallback(
    (familyId: string, updatedMember: Member) => {
      setDraft((prev) => ({
        ...prev,
        families: prev.families.map((f) =>
          f.id === familyId
            ? {
                ...f,
                members: f.members.map((m) => (m.id === updatedMember.id ? updatedMember : m)),
              }
            : f,
        ),
      }));
    },
    [setDraft],
  );

  const handleDeleteMember = useCallback(
    (familyId: string, memberId: string) => {
      setDraft((prev) => ({
        ...prev,
        families: prev.families.map((f) =>
          f.id === familyId
            ? { ...f, members: f.members.filter((m) => m.id !== memberId) }
            : f,
        ),
      }));
    },
    [setDraft],
  );

  const handleMoveMember = useCallback((familyId: string, memberId: string, targetId: string) => {
    if (!targetId || familyId === targetId) return;
    setDraft((prev) => {
      const source = prev.families.find((f) => f.id === familyId);
      const target = prev.families.find((f) => f.id === targetId);
      const member = source?.members.find((m) => m.id === memberId);
      if (!member || !target || target.members.length >= LIMITS.MEMBERS_PER_FAMILY) return prev;
      return { ...prev, families: prev.families.map((f) =>
        f.id === familyId ? { ...f, members: f.members.filter((m) => m.id !== memberId) }
          : f.id === targetId ? { ...f, members: [...f.members, member] } : f,
      ) };
    });
  }, [setDraft]);

  const handleApplyCsvImport = (importedFamilies: Family[], mode: 'append' | 'replace') => {
    setDraft((prev) => ({
      ...prev,
      families:
        mode === 'replace' ? importedFamilies : [...prev.families, ...importedFamilies],
      constraints: mode === 'replace' ? [] : prev.constraints,
    }));
    setActiveTab('manual');
    const addedMembers = importedFamilies.reduce((sum, f) => sum + f.members.length, 0);
    showToast({
      title: `Imported ${addedMembers} guests into draft`,
      description: 'Review your families and click Save to persist changes.',
      variant: 'info',
    });
  };

  const normalizedQuery = searchQuery.trim().toLowerCase();
  const filteredFamilies = useMemo(() => {
    if (!normalizedQuery) return draft.families;
    return draft.families.filter(
      (f) =>
        f.name.toLowerCase().includes(normalizedQuery) ||
        f.members.some((m) => m.name.toLowerCase().includes(normalizedQuery)),
    );
  }, [draft.families, normalizedQuery]);

  return (
    <div className="space-y-6">
      {/* Sticky Totals Bar */}
      <div className="sticky top-16 z-20 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-stone-200 bg-white/95 px-5 py-3.5 shadow-xs backdrop-blur-sm">
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
            <span className="font-semibold tabular-nums text-stone-900">
              {totals.members} total
            </span>
            <span className="text-xs text-stone-500">({totals.families} families)</span>
          </div>
          <span className="hidden h-4 w-px bg-stone-200 sm:inline-block" aria-hidden="true" />
          <div className="flex items-center gap-1.5 text-emerald-800">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            <span className="font-medium tabular-nums">{totals.confirmed} confirmed</span>
          </div>
          <div className="flex items-center gap-1.5 text-amber-900">
            <Clock className="h-4 w-4" aria-hidden="true" />
            <span className="font-medium tabular-nums">{totals.uncertain} uncertain</span>
          </div>
        </div>

        {/* Manual vs CSV Tabs */}
        <div role="tablist" aria-label="Guest entry mode" className="flex rounded-xl bg-stone-100 p-1">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'manual'}
            onClick={() => setActiveTab('manual')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === 'manual'
                ? 'bg-white text-stone-900 shadow-xs'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            <Users className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Manual entry</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'csv'}
            onClick={() => setActiveTab('csv')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              activeTab === 'csv'
                ? 'bg-white text-stone-900 shadow-xs'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Import CSV</span>
          </button>
        </div>
      </div>

      {validation.errors.length > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-900"
        >
          <ul className="list-disc pl-5 space-y-0.5">
            {validation.errors.map((err) => (
              <li key={err}>{err}</li>
            ))}
          </ul>
        </div>
      )}

      {activeTab === 'csv' ? (
        <CsvImportTab
          eventId={event.id}
          existingFamilyCount={draft.families.length}
          existingMemberCount={totals.members}
          onApplyImport={handleApplyCsvImport}
        />
      ) : (
        <div className="space-y-5">
          {/* Add Family + Search Bar */}
          <div className="grid gap-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-xs md:grid-cols-2">
            <form onSubmit={handleAddFamily} className="space-y-1.5">
              <label htmlFor="add-family-name" className="block text-xs font-semibold text-stone-700">
                Add family
              </label>
              <div className="flex gap-2">
                <input
                  id="add-family-name"
                  type="text"
                  value={newFamilyName}
                  onChange={(e) => setNewFamilyName(e.target.value)}
                  maxLength={LIMITS.MAX_NAME_LENGTH}
                  placeholder="e.g., Sharma family"
                  className="flex-1 rounded-xl border border-stone-300 px-3 py-2 text-sm text-stone-900 focus:border-burgundy-700"
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Add family</span>
                </button>
              </div>
              {newFamilyError && (
                <p role="alert" className="text-xs text-red-700">
                  {newFamilyError}
                </p>
              )}
            </form>

            <div className="space-y-1.5">
              <label htmlFor="guest-search" className="block text-xs font-semibold text-stone-700">
                Search families or guests
              </label>
              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <Search
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400"
                    aria-hidden="true"
                  />
                  <input
                    id="guest-search"
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Filter by family or guest name…"
                    className="w-full rounded-xl border border-stone-300 py-2 pl-9 pr-3 text-sm text-stone-900 focus:border-burgundy-700"
                  />
                </div>
                {draft.families.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      if (expandedIds.size > 0) {
                        setExpandedIds(new Set());
                      } else {
                        setExpandedIds(new Set(filteredFamilies.map((f) => f.id)));
                      }
                    }}
                    className="shrink-0 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-medium text-stone-700 hover:bg-stone-50"
                  >
                    {expandedIds.size > 0 ? 'Collapse all' : 'Expand all'}
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Families List */}
          {draft.families.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-stone-300 bg-white px-6 py-12 text-center">
              <Users className="mx-auto h-8 w-8 text-stone-400" aria-hidden="true" />
              <p className="mt-3 text-sm font-semibold text-stone-900">No guests added yet</p>
              <p className="mt-1 text-xs text-stone-600">
                Add a family above, or switch to the <strong>Import CSV</strong> tab to upload a
                guest list.
              </p>
            </div>
          ) : filteredFamilies.length === 0 ? (
            <div className="rounded-2xl border border-stone-200 bg-white px-6 py-10 text-center">
              <p className="text-sm font-medium text-stone-800">
                No families or members match &ldquo;{searchQuery}&rdquo;.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {filteredFamilies.map((family) => (
                <FamilyCard
                  key={family.id}
                  family={family}
                  isExpanded={
                    expandedIds.has(family.id) ||
                    (normalizedQuery.length >= 2 && filteredFamilies.length <= 15)
                  }
                  totalEventMembers={totals.members}
                  onToggleExpand={handleToggleExpand}
                  onRenameFamily={handleRenameFamily}
                  onRequestDeleteFamily={handleRequestDeleteFamily}
                  onAddMember={handleAddMember}
                  onUpdateMember={handleUpdateMember}
                  onDeleteMember={handleDeleteMember}
                  familyOptions={draft.families.filter((f) => f.members.length < LIMITS.MEMBERS_PER_FAMILY || f.id === family.id)}
                  onMoveMember={handleMoveMember}
                />
              ))}
            </div>
          )}
        </div>
      )}

      <section className="rounded-2xl border border-stone-200 bg-white p-5 space-y-3">
        <h2 className="text-base font-semibold text-stone-900">Seating separation</h2>
        <p className="text-sm text-stone-600">Choose two guests who must sit at different tables. The solver also prefers more distance between them.</p>
        <div className="flex flex-wrap items-end gap-3">
          {([['First guest', separateFirst, setSeparateFirst], ['Second guest', separateSecond, setSeparateSecond]] as const).map(([label, value, onChange]) => (
            <label key={label} className="min-w-40 flex-1 text-xs font-medium text-stone-700">
              {label}
              <select value={value} onChange={(e) => onChange(e.target.value)} className="mt-1 block w-full rounded-lg border border-stone-300 bg-white px-2 py-2 text-sm">
                <option value="">Select guest</option>
                {draft.families.flatMap((family) => family.members.map((member) => (
                  <option key={member.id} value={member.id}>{member.name} · {family.name}</option>
                )))}
              </select>
            </label>
          ))}
          <button type="button" disabled={!separateFirst || !separateSecond || separateFirst === separateSecond}
            onClick={() => {
              if (draft.constraints.some((c) => c.memberIds.includes(separateFirst) && c.memberIds.includes(separateSecond))) return;
              setDraft((prev) => ({ ...prev, constraints: [...prev.constraints, { id: generateId('c'), type: 'keep_apart', memberIds: [separateFirst, separateSecond] }] }));
              setSeparateFirst('');
              setSeparateSecond('');
            }} className="rounded-lg bg-burgundy-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50">Add separation</button>
        </div>
        {draft.constraints.map((constraint) => {
          const names = constraint.memberIds.map((id) => draft.families.flatMap((f) => f.members).find((m) => m.id === id)?.name ?? id);
          return <div key={constraint.id} className="flex items-center justify-between gap-2 rounded-lg bg-stone-50 px-3 py-2 text-sm text-stone-700">
            <span>{names.join(' / ')}</span>
            <button type="button" onClick={() => setDraft((prev) => ({ ...prev, constraints: prev.constraints.filter((c) => c.id !== constraint.id) }))} className="text-xs font-semibold text-red-700">Remove</button>
          </div>;
        })}
      </section>

      {/* Delete Family Confirmation */}
      <Modal
        open={Boolean(deleteFamilyTarget)}
        onClose={() => setDeleteFamilyTarget(null)}
        title="Delete family?"
        description={
          deleteFamilyTarget
            ? `This removes "${deleteFamilyTarget.name}" and its ${deleteFamilyTarget.members.length} member(s) from your draft.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setDeleteFamilyTarget(null)}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={confirmDeleteFamily}
            className="rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700"
          >
            Delete family
          </button>
        </div>
      </Modal>
    </div>
  );
}
