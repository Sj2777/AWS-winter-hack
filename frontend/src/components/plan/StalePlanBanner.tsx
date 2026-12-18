import { AlertTriangle } from 'lucide-react';
import type { Plan } from '../../api/client';

interface StalePlanBannerProps {
  plan: Plan | null | undefined;
  currentRevision?: number;
}

export function StalePlanBanner({ plan, currentRevision }: StalePlanBannerProps) {
  if (!plan || (!plan.stale && (currentRevision === undefined || plan.basedOnRevision === currentRevision))) {
    return null;
  }

  return (
    <div
      role="status"
      className="flex items-start gap-3 rounded-2xl border border-amber-300 bg-amber-50 p-4 text-amber-950"
    >
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
      <div className="text-sm">
        <p className="font-semibold">Seating plan is out of date</p>
        <p className="mt-0.5 text-xs text-amber-900">
          Plan v{plan.version} was generated from revision {plan.basedOnRevision}
          {currentRevision !== undefined ? `, and this event is now at revision ${currentRevision}` : ''}.
          Regenerate the plan to include your latest changes.
        </p>
      </div>
    </div>
  );
}
