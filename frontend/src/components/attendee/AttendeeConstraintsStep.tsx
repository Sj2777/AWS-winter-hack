import React, { useState } from 'react';
import { Accessibility, ArrowLeft, CheckCircle2, Flame } from 'lucide-react';
import type { AttendeeRsvpSubmission, RsvpMemberDraft } from '../../types/attendee';

interface AttendeeConstraintsStepProps {
  eventName: string;
  rsvpDraft: Omit<AttendeeRsvpSubmission, 'specialNote'>;
  onBack: () => void;
  onSubmitRsvp: (submission: AttendeeRsvpSubmission) => void;
  saving?: boolean;
  saveError?: string | null;
}

export function AttendeeConstraintsStep({
  eventName,
  rsvpDraft,
  onBack,
  onSubmitRsvp,
  saving = false,
  saveError,
}: AttendeeConstraintsStepProps) {
  const [members, setMembers] = useState<RsvpMemberDraft[]>(rsvpDraft.members);
  const [specialNote, setSpecialNote] = useState('');

  const toggleMemberFlag = (
    memberId: string,
    field: 'wheelchair' | 'warmPreferred',
    value: boolean,
  ) => {
    setMembers((prev) =>
      prev.map((m) => (m.id === memberId ? { ...m, [field]: value } : m)),
    );
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSubmitRsvp({
      ...rsvpDraft,
      members,
      specialNote: specialNote.trim(),
    });
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-8 sm:py-12">
      <div className="overflow-hidden rounded-3xl border border-stone-200 bg-white shadow-lg">
        <div className="border-b border-stone-200 bg-ivory px-6 py-5 sm:px-8">
          <span className="text-xs font-semibold uppercase tracking-wide text-burgundy-700">
            Step 2 of 2 · Seating Constraints &amp; Comfort
          </span>
          <h1 className="mt-1 text-2xl font-bold text-stone-900">{eventName}</h1>
          <p className="mt-1 text-xs text-stone-600">
            {rsvpDraft.primaryName} ·{' '}
            {rsvpDraft.side === 'bride' ? "Bride's side" : "Bridegroom's side"} ({rsvpDraft.relation}
            ) · {members.length} {members.length === 1 ? 'guest' : 'guests'}
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6 p-6 sm:p-8">
          <div>
            <h2 className="text-sm font-semibold text-stone-900">
              Does anyone in your family need special seating?
            </h2>
            <p className="mt-0.5 text-xs text-stone-600">
              We use these preferences to assign step-free accessible tables or warm tables away
              from winter draughts.
            </p>

            <ul className="mt-4 space-y-3">
              {members.map((member) => (
                <li
                  key={member.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-stone-200 bg-ivory/50 p-3.5"
                >
                  <div>
                    <p className="text-sm font-semibold text-stone-900">{member.name}</p>
                    <p className="text-xs text-stone-600 tabular-nums">Age {member.age}</p>
                  </div>

                  <div className="flex flex-wrap items-center gap-4">
                    <label className="inline-flex items-center gap-2 text-xs font-medium text-stone-800">
                      <input
                        type="checkbox"
                        checked={member.wheelchair}
                        onChange={(e) =>
                          toggleMemberFlag(member.id, 'wheelchair', e.target.checked)
                        }
                        className="h-4 w-4 rounded border-stone-300 text-sky-700"
                      />
                      <Accessibility className="h-4 w-4 text-sky-700" aria-hidden="true" />
                      <span>Wheelchair access</span>
                    </label>

                    <label className="inline-flex items-center gap-2 text-xs font-medium text-stone-800">
                      <input
                        type="checkbox"
                        checked={member.warmPreferred}
                        onChange={(e) =>
                          toggleMemberFlag(member.id, 'warmPreferred', e.target.checked)
                        }
                        className="h-4 w-4 rounded border-stone-300 text-amber-600"
                      />
                      <Flame className="h-4 w-4 text-amber-600" aria-hidden="true" />
                      <span>Warm table (away from draught)</span>
                    </label>
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <label
              htmlFor="rsvp-special-note"
              className="block text-sm font-semibold text-stone-900"
            >
              Any other seating note <span className="font-normal text-stone-500">(optional)</span>
            </label>
            <textarea
              id="rsvp-special-note"
              rows={2}
              value={specialNote}
              onChange={(e) => setSpecialNote(e.target.value)}
              placeholder="e.g., Would love to sit near the stage or with another family"
              className="mt-1.5 w-full rounded-xl border border-stone-300 p-3 text-sm text-stone-900 focus:border-burgundy-700"
            />
          </div>

          {saveError && <p role="alert" className="text-sm text-red-700">{saveError}</p>}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <button
              type="button"
              onClick={onBack}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 px-4 py-2.5 text-sm font-medium text-stone-700 hover:bg-stone-50"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              <span>Back</span>
            </button>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-burgundy-800"
            >
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              <span>{saving ? 'Saving RSVP…' : 'Confirm RSVP'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
