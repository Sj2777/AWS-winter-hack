import React, { useState } from 'react';
import {
  Accessibility,
  ChevronDown,
  ChevronRight,
  Clock,
  Plus,
  Trash2,
  UserPlus,
} from 'lucide-react';
import type { Family, Member } from '../../api/client';
import { LIMITS } from '../../config/env';
import { generateId } from '../../utils/ids';

interface FamilyCardProps {
  family: Family;
  isExpanded: boolean;
  totalEventMembers: number;
  onToggleExpand: (familyId: string) => void;
  onRenameFamily: (familyId: string, name: string) => void;
  onRequestDeleteFamily: (family: Family) => void;
  onAddMember: (familyId: string, member: Member) => void;
  onUpdateMember: (familyId: string, member: Member) => void;
  onDeleteMember: (familyId: string, memberId: string) => void;
  familyOptions: { id: string; name: string }[];
  onMoveMember: (familyId: string, memberId: string, targetId: string) => void;
}

export const FamilyCard = React.memo(function FamilyCard({
  family,
  isExpanded,
  totalEventMembers,
  onToggleExpand,
  onRenameFamily,
  onRequestDeleteFamily,
  onAddMember,
  onUpdateMember,
  onDeleteMember,
  familyOptions,
  onMoveMember,
}: FamilyCardProps) {
  const [newName, setNewName] = useState('');
  const [newAge, setNewAge] = useState('35');
  const [newUncertain, setNewUncertain] = useState(false);
  const [newWheelchair, setNewWheelchair] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);

  const confirmedCount = family.members.filter((m) => !m.uncertain).length;
  const uncertainCount = family.members.length - confirmedCount;
  const wheelchairCount = family.members.filter((m) => m.wheelchair).length;
  const atFamilyLimit = family.members.length >= LIMITS.MEMBERS_PER_FAMILY;
  const atEventLimit = totalEventMembers >= LIMITS.MEMBERS_PER_EVENT;

  const handleAddMemberSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedName = newName.trim();
    if (!trimmedName) {
      setAddError('Member name is required.');
      return;
    }
    if (trimmedName.length > LIMITS.MAX_NAME_LENGTH) {
      setAddError(`Name must be ${LIMITS.MAX_NAME_LENGTH} characters or fewer.`);
      return;
    }
    const parsedAge = Number(newAge);
    if (
      !Number.isInteger(parsedAge) ||
      parsedAge < LIMITS.MIN_AGE ||
      parsedAge > LIMITS.MAX_AGE
    ) {
      setAddError(`Age must be an integer between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`);
      return;
    }
    if (atFamilyLimit) {
      setAddError(`A family can have at most ${LIMITS.MEMBERS_PER_FAMILY} members.`);
      return;
    }
    if (atEventLimit) {
      setAddError(`An event can have at most ${LIMITS.MEMBERS_PER_EVENT} members.`);
      return;
    }

    setAddError(null);
    onAddMember(family.id, {
      id: generateId('m'),
      name: trimmedName,
      age: parsedAge,
      uncertain: newUncertain,
      wheelchair: newWheelchair,
    });
    setNewName('');
    setNewAge('35');
    setNewUncertain(false);
    setNewWheelchair(false);
  };

  return (
    <article className="rounded-2xl border border-stone-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <button
            type="button"
            onClick={() => onToggleExpand(family.id)}
            aria-expanded={isExpanded}
            aria-label={`${isExpanded ? 'Collapse' : 'Expand'} ${family.name || 'family'}`}
            className="rounded-lg p-1 text-stone-500 hover:bg-stone-100 hover:text-stone-900"
          >
            {isExpanded ? (
              <ChevronDown className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <label htmlFor={`family-name-${family.id}`} className="sr-only">
            Family name
          </label>
          <input
            id={`family-name-${family.id}`}
            type="text"
            value={family.name}
            maxLength={LIMITS.MAX_NAME_LENGTH}
            onChange={(e) => onRenameFamily(family.id, e.target.value)}
            className="min-w-0 flex-1 max-w-xs rounded-lg border border-transparent bg-transparent px-2 py-1 text-sm font-semibold text-stone-900 transition hover:border-stone-300 focus:border-burgundy-700 focus:bg-white"
            placeholder="Family name"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-medium tabular-nums text-stone-700">
            {family.members.length} {family.members.length === 1 ? 'member' : 'members'}
          </span>
          {uncertainCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium tabular-nums text-amber-900">
              <Clock className="h-3 w-3" aria-hidden="true" />
              {uncertainCount} uncertain
            </span>
          )}
          {wheelchairCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-medium tabular-nums text-sky-900">
              <Accessibility className="h-3 w-3" aria-hidden="true" />
              {wheelchairCount}
            </span>
          )}
          <button
            type="button"
            onClick={() => onToggleExpand(family.id)}
            className="inline-flex items-center gap-1 rounded-lg border border-stone-200 px-2.5 py-1 text-xs font-medium text-stone-700 hover:bg-stone-50"
          >
            <UserPlus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isExpanded ? 'Hide members' : 'Add / Edit'}</span>
          </button>
          <button
            type="button"
            onClick={() => onRequestDeleteFamily(family)}
            aria-label={`Delete family ${family.name}`}
            className="rounded-lg p-1.5 text-stone-400 transition hover:bg-red-50 hover:text-red-700"
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </div>

      {isExpanded && (
        <div className="border-t border-stone-100 bg-ivory/50 px-4 py-4 space-y-4">
          {family.members.length === 0 ? (
            <p className="text-xs text-stone-600">
              No members in this family yet. Add one below.
            </p>
          ) : (
            <div className="space-y-2">
              {family.members.map((member) => {
                const nameInvalid =
                  !member.name.trim() || member.name.trim().length > LIMITS.MAX_NAME_LENGTH;
                const ageInvalid =
                  !Number.isInteger(member.age) ||
                  member.age < LIMITS.MIN_AGE ||
                  member.age > LIMITS.MAX_AGE;

                return (
                  <div
                    key={member.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stone-200 bg-white p-2.5"
                  >
                    <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[220px]">
                      <div className="flex-1 min-w-[160px]">
                        <label htmlFor={`member-name-${member.id}`} className="sr-only">
                          Member name
                        </label>
                        <input
                          id={`member-name-${member.id}`}
                          type="text"
                          value={member.name}
                          maxLength={LIMITS.MAX_NAME_LENGTH}
                          onChange={(e) =>
                            onUpdateMember(family.id, { ...member, name: e.target.value })
                          }
                          aria-invalid={nameInvalid}
                          className={`w-full rounded-lg border px-2.5 py-1.5 text-sm text-stone-900 ${
                            nameInvalid ? 'border-red-400 bg-red-50/40' : 'border-stone-300'
                          }`}
                          placeholder="Full name"
                        />
                      </div>

                      <div className="flex items-center gap-1.5">
                        <label
                          htmlFor={`member-age-${member.id}`}
                          className="text-xs text-stone-600"
                        >
                          Age
                        </label>
                        <input
                          id={`member-age-${member.id}`}
                          type="number"
                          min={LIMITS.MIN_AGE}
                          max={LIMITS.MAX_AGE}
                          value={member.age}
                          onChange={(e) =>
                            onUpdateMember(family.id, {
                              ...member,
                              age: Number(e.target.value),
                            })
                          }
                          aria-invalid={ageInvalid}
                          className={`w-16 rounded-lg border px-2 py-1.5 text-sm tabular-nums text-stone-900 ${
                            ageInvalid ? 'border-red-400 bg-red-50/40' : 'border-stone-300'
                          }`}
                        />
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-4">
                      <label className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-700">
                        <input
                          type="checkbox"
                          checked={member.uncertain}
                          onChange={(e) =>
                            onUpdateMember(family.id, {
                              ...member,
                              uncertain: e.target.checked,
                            })
                          }
                          className="h-4 w-4 rounded border-stone-300 text-amber-600"
                        />
                        <span>Uncertain</span>
                      </label>

                      <label className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-700">
                        <input
                          type="checkbox"
                          checked={member.wheelchair}
                          onChange={(e) =>
                            onUpdateMember(family.id, {
                              ...member,
                              wheelchair: e.target.checked,
                            })
                          }
                          className="h-4 w-4 rounded border-stone-300 text-sky-700"
                        />
                        <span>Wheelchair</span>
                      </label>

                      <button
                        type="button"
                        onClick={() => onDeleteMember(family.id, member.id)}
                        aria-label={`Remove ${member.name || 'member'}`}
                        className="rounded-lg p-1.5 text-stone-400 hover:bg-red-50 hover:text-red-700"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                    <div className="grid w-full gap-2 border-t border-stone-100 pt-2 sm:grid-cols-2 lg:grid-cols-4">
                      <label className="text-xs text-stone-600">
                        Community
                        <input value={member.community ?? ''} maxLength={80}
                          onChange={(e) => onUpdateMember(family.id, { ...member, community: e.target.value || undefined })}
                          className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm text-stone-900" />
                      </label>
                      <label className="text-xs text-stone-600">
                        Languages (comma separated)
                        <input defaultValue={(member.languages ?? []).join(', ')}
                          onBlur={(e) => onUpdateMember(family.id, { ...member, languages: e.target.value.split(',').map((s) => s.trim()).filter(Boolean).slice(0, 20) })}
                          className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm text-stone-900" />
                      </label>
                      <label className="text-xs text-stone-600">
                        Relationship
                        <input value={member.relation ?? ''} maxLength={80} placeholder="e.g. cousin"
                          onChange={(e) => onUpdateMember(family.id, { ...member, relation: e.target.value || undefined })}
                          className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm text-stone-900" />
                      </label>
                      <label className="text-xs text-stone-600">
                        Gender (optional)
                        <select value={member.gender ?? ''}
                          onChange={(e) => onUpdateMember(family.id, { ...member, gender: (e.target.value || undefined) as Member['gender'] })}
                          className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm text-stone-900">
                          <option value="">Unspecified</option><option value="female">Female</option>
                          <option value="male">Male</option><option value="other">Other</option>
                        </select>
                      </label>
                      <label className="text-xs text-stone-600">
                        Wedding side
                        <select value={member.familySide ?? ''}
                          onChange={(e) => onUpdateMember(family.id, { ...member, familySide: (e.target.value || undefined) as Member['familySide'] })}
                          className="mt-1 block w-full rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm">
                          <option value="">Unspecified</option><option value="bride">Bride</option><option value="groom">Groom</option>
                        </select>
                      </label>
                      <label className="inline-flex items-center gap-2 text-xs font-medium text-stone-700 sm:col-span-2">
                        <input type="checkbox" checked={(member.traits ?? []).includes('keep_away_from_women') || (member.traits ?? []).includes('womenizer')}
                          onChange={(e) => {
                            const traits = (member.traits ?? []).filter((t) => !['keep_away_from_women', 'womenizer', 'womanizer'].includes(t.toLowerCase()));
                            onUpdateMember(family.id, { ...member, traits: e.target.checked ? [...traits, 'keep_away_from_women'] : traits });
                          }} />
                        Keep away from women at this and neighboring tables
                      </label>
                      {familyOptions.length > 1 && (
                        <label className="text-xs text-stone-600">
                          Move to family
                          <select value="" onChange={(e) => onMoveMember(family.id, member.id, e.target.value)}
                            className="mt-1 block w-full rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm">
                            <option value="">Select family</option>
                            {familyOptions.filter((f) => f.id !== family.id).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                          </select>
                        </label>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Add member inline form */}
          <form
            onSubmit={handleAddMemberSubmit}
            className="rounded-xl border border-dashed border-stone-300 bg-white p-3"
          >
            <p className="text-xs font-semibold text-stone-700">Add member to {family.name}</p>
            <div className="mt-2 flex flex-wrap items-end gap-2.5">
              <div className="flex-1 min-w-[160px]">
                <label
                  htmlFor={`new-member-name-${family.id}`}
                  className="block text-[11px] font-medium text-stone-600"
                >
                  Name
                </label>
                <input
                  id={`new-member-name-${family.id}`}
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  maxLength={LIMITS.MAX_NAME_LENGTH}
                  placeholder="Guest name"
                  className="mt-1 w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-sm text-stone-900"
                />
              </div>

              <div className="w-20">
                <label
                  htmlFor={`new-member-age-${family.id}`}
                  className="block text-[11px] font-medium text-stone-600"
                >
                  Age
                </label>
                <input
                  id={`new-member-age-${family.id}`}
                  type="number"
                  min={LIMITS.MIN_AGE}
                  max={LIMITS.MAX_AGE}
                  value={newAge}
                  onChange={(e) => setNewAge(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-stone-300 px-2 py-1.5 text-sm tabular-nums text-stone-900"
                />
              </div>

              <label className="inline-flex items-center gap-1.5 py-1.5 text-xs font-medium text-stone-700">
                <input
                  type="checkbox"
                  checked={newUncertain}
                  onChange={(e) => setNewUncertain(e.target.checked)}
                  className="h-4 w-4 rounded border-stone-300 text-amber-600"
                />
                <span>Uncertain</span>
              </label>

              <label className="inline-flex items-center gap-1.5 py-1.5 text-xs font-medium text-stone-700">
                <input
                  type="checkbox"
                  checked={newWheelchair}
                  onChange={(e) => setNewWheelchair(e.target.checked)}
                  className="h-4 w-4 rounded border-stone-300 text-sky-700"
                />
                <span>Wheelchair</span>
              </label>

              <button
                type="submit"
                disabled={atFamilyLimit || atEventLimit}
                className="inline-flex items-center gap-1.5 rounded-lg bg-burgundy-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add member</span>
              </button>
            </div>
            {addError && (
              <p role="alert" className="mt-2 text-xs text-red-700">
                {addError}
              </p>
            )}
          </form>
        </div>
      )}
    </article>
  );
});
