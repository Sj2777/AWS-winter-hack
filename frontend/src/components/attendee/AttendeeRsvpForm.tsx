import React, { useState } from 'react';
import {
  ArrowRight,
  Calendar,
  Heart,
  MapPin,
  Plus,
  Sparkles,
  Trash2,
  Users,
} from 'lucide-react';
import type { PublicEventOverview, RsvpMemberDraft, WeddingSide } from '../../types/attendee';
import { generateId } from '../../utils/ids';

interface AttendeeRsvpFormProps {
  overview: PublicEventOverview;
  onContinueToConstraints: (draft: {
    primaryName: string;
    side: WeddingSide;
    relation: string;
    familyName: string;
    members: RsvpMemberDraft[];
  }) => void;
}

const RELATION_OPTIONS = [
  'Immediate Family',
  'Grandparent / Elder',
  'Uncle / Aunt',
  'Cousin',
  'Close Friend',
  'Colleague',
  'Other',
];

export function AttendeeRsvpForm({
  overview,
  onContinueToConstraints,
}: AttendeeRsvpFormProps) {
  const [primaryName, setPrimaryName] = useState('');
  const [primaryAge, setPrimaryAge] = useState('38');
  const [side, setSide] = useState<WeddingSide>('bride');
  const [relation, setRelation] = useState('Immediate Family');
  const [customRelation, setCustomRelation] = useState('');
  const [familyMembers, setFamilyMembers] = useState<RsvpMemberDraft[]>([]);
  const [newMemberName, setNewMemberName] = useState('');
  const [newMemberAge, setNewMemberAge] = useState('30');
  const [newMemberUncertain, setNewMemberUncertain] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAddFamilyMember = () => {
    const trimmed = newMemberName.trim();
    if (!trimmed) {
      setError('Enter the family member’s name before adding.');
      return;
    }
    const parsedAge = Number(newMemberAge);
    if (!Number.isInteger(parsedAge) || parsedAge < 0 || parsedAge > 120) {
      setError('Member age must be between 0 and 120.');
      return;
    }
    setError(null);
    setFamilyMembers((prev) => [
      ...prev,
      {
        id: generateId('m'),
        name: trimmed,
        age: parsedAge,
        uncertain: newMemberUncertain,
        wheelchair: false,
        warmPreferred: parsedAge >= 60,
      },
    ]);
    setNewMemberName('');
    setNewMemberAge('30');
    setNewMemberUncertain(false);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedPrimary = primaryName.trim();
    if (!trimmedPrimary) {
      setError('Please enter your full name to accept the invite.');
      return;
    }
    const parsedPrimaryAge = Number(primaryAge);
    if (!Number.isInteger(parsedPrimaryAge) || parsedPrimaryAge < 0 || parsedPrimaryAge > 120) {
      setError('Please enter a valid age (0–120).');
      return;
    }

    const finalRelation =
      relation === 'Other' ? customRelation.trim() || 'Guest' : relation;
    const surname = trimmedPrimary.split(/\s+/).slice(-1)[0] || trimmedPrimary;

    const primaryMember: RsvpMemberDraft = {
      id: generateId('m'),
      name: trimmedPrimary,
      age: parsedPrimaryAge,
      uncertain: false,
      wheelchair: false,
      warmPreferred: parsedPrimaryAge >= 60,
    };

    setError(null);
    onContinueToConstraints({
      primaryName: trimmedPrimary,
      side,
      relation: finalRelation,
      familyName: `${surname} family`,
      members: [primaryMember, ...familyMembers],
    });
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 sm:py-12">
      <div className="overflow-hidden rounded-3xl border border-stone-200 bg-white shadow-lg">
        <div className="bg-gradient-to-r from-burgundy-800 via-burgundy-700 to-marigold-600 px-6 py-7 text-white sm:px-8">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold">
            <Sparkles className="h-3.5 w-3.5 text-marigold-200" aria-hidden="true" />
            WhatsApp Invite RSVP · Step 1 of 2
          </span>
          <h1 className="mt-3 text-2xl font-bold tracking-tight sm:text-3xl">
            {overview.eventName}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-burgundy-100">
            {overview.eventDate && (
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {overview.eventDate}
              </span>
            )}
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              {overview.venueName}
            </span>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6 p-6 sm:p-8">
          {/* Primary Guest Name & Age */}
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label
                htmlFor="rsvp-primary-name"
                className="block text-sm font-semibold text-stone-900"
              >
                Your full name
              </label>
              <input
                id="rsvp-primary-name"
                type="text"
                value={primaryName}
                onChange={(e) => {
                  setPrimaryName(e.target.value);
                  setError(null);
                }}
                placeholder="e.g., Ramesh Sharma"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 focus:border-burgundy-700"
              />
            </div>

            <div>
              <label
                htmlFor="rsvp-primary-age"
                className="block text-sm font-semibold text-stone-900"
              >
                Your age
              </label>
              <input
                id="rsvp-primary-age"
                type="number"
                min={0}
                max={120}
                value={primaryAge}
                onChange={(e) => setPrimaryAge(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm tabular-nums text-stone-900 focus:border-burgundy-700"
              />
            </div>
          </div>

          {/* Bride vs Bridegroom Side */}
          <fieldset className="space-y-2">
            <legend className="text-sm font-semibold text-stone-900">
              From whose side are you attending?
            </legend>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                aria-pressed={side === 'bride'}
                onClick={() => setSide('bride')}
                className={`flex items-center justify-center gap-2 rounded-xl border px-4 py-3 text-sm font-semibold transition ${
                  side === 'bride'
                    ? 'border-burgundy-700 bg-burgundy-50 text-burgundy-900 ring-2 ring-burgundy-200'
                    : 'border-stone-200 bg-ivory/60 text-stone-700 hover:bg-stone-50'
                }`}
              >
                <Heart className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
                <span>Bride&apos;s side</span>
              </button>

              <button
                type="button"
                aria-pressed={side === 'bridegroom'}
                onClick={() => setSide('bridegroom')}
                className={`flex items-center justify-center gap-2 rounded-xl border px-4 py-3 text-sm font-semibold transition ${
                  side === 'bridegroom'
                    ? 'border-burgundy-700 bg-burgundy-50 text-burgundy-900 ring-2 ring-burgundy-200'
                    : 'border-stone-200 bg-ivory/60 text-stone-700 hover:bg-stone-50'
                }`}
              >
                <Heart className="h-4 w-4 text-amber-600" aria-hidden="true" />
                <span>Bridegroom&apos;s side</span>
              </button>
            </div>
          </fieldset>

          {/* Relation */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="rsvp-relation"
                className="block text-sm font-semibold text-stone-900"
              >
                Relation with {side === 'bride' ? 'Bride' : 'Bridegroom'}
              </label>
              <select
                id="rsvp-relation"
                value={relation}
                onChange={(e) => setRelation(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm text-stone-900 focus:border-burgundy-700"
              >
                {RELATION_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>

            {relation === 'Other' && (
              <div>
                <label
                  htmlFor="rsvp-custom-relation"
                  className="block text-sm font-semibold text-stone-900"
                >
                  Specify relation
                </label>
                <input
                  id="rsvp-custom-relation"
                  type="text"
                  value={customRelation}
                  onChange={(e) => setCustomRelation(e.target.value)}
                  placeholder="e.g., Family neighbour"
                  className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900"
                />
              </div>
            )}
          </div>

          {/* Family Members Coming With Them */}
          <div className="rounded-2xl border border-stone-200 bg-ivory/70 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-stone-900">
                <Users className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
                <span>Who else is coming with you? ({familyMembers.length} added)</span>
              </h2>
            </div>

            {familyMembers.length > 0 && (
              <ul className="space-y-2">
                {familyMembers.map((mem) => (
                  <li
                    key={mem.id}
                    className="flex items-center justify-between rounded-xl border border-stone-200 bg-white px-3.5 py-2 text-sm"
                  >
                    <div>
                      <span className="font-semibold text-stone-900">{mem.name}</span>
                      <span className="ml-2 text-xs text-stone-600 tabular-nums">
                        Age {mem.age}
                        {mem.uncertain ? ' · Tentative' : ''}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setFamilyMembers((prev) => prev.filter((m) => m.id !== mem.id))
                      }
                      aria-label={`Remove ${mem.name}`}
                      className="rounded-lg p-1 text-stone-400 hover:bg-red-50 hover:text-red-700"
                    >
                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="flex flex-wrap items-end gap-2.5 pt-1">
              <div className="min-w-[160px] flex-1">
                <label
                  htmlFor="rsvp-add-member-name"
                  className="block text-xs font-medium text-stone-700"
                >
                  Family member name
                </label>
                <input
                  id="rsvp-add-member-name"
                  type="text"
                  value={newMemberName}
                  onChange={(e) => setNewMemberName(e.target.value)}
                  placeholder="e.g., Anita Sharma"
                  className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900"
                />
              </div>

              <div className="w-20">
                <label
                  htmlFor="rsvp-add-member-age"
                  className="block text-xs font-medium text-stone-700"
                >
                  Age
                </label>
                <input
                  id="rsvp-add-member-age"
                  type="number"
                  min={0}
                  max={120}
                  value={newMemberAge}
                  onChange={(e) => setNewMemberAge(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-2.5 py-2 text-sm tabular-nums text-stone-900"
                />
              </div>

              <label className="inline-flex items-center gap-1.5 py-2 text-xs font-medium text-stone-700">
                <input
                  type="checkbox"
                  checked={newMemberUncertain}
                  onChange={(e) => setNewMemberUncertain(e.target.checked)}
                  className="h-4 w-4 rounded border-stone-300 text-amber-600"
                />
                <span>Uncertain</span>
              </label>

              <button
                type="button"
                onClick={handleAddFamilyMember}
                className="inline-flex items-center gap-1 rounded-lg border border-burgundy-200 bg-burgundy-50 px-3 py-2 text-xs font-semibold text-burgundy-800 hover:bg-burgundy-100"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add member</span>
              </button>
            </div>
          </div>

          {error && (
            <p role="alert" className="text-xs font-medium text-red-700">
              {error}
            </p>
          )}

          <button
            type="submit"
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800"
          >
            <span>Continue to comfort &amp; accessibility</span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </form>
      </div>
    </div>
  );
}
