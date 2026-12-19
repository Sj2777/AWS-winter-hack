import type { Event, Settings } from '../api/client';
import { LIMITS } from '../config/env';
import type { EventPhase, ExtendedEventSettings } from '../types/redesign';

export function getExtendedSettings(settings: Settings): ExtendedEventSettings {
  const raw = settings as Settings & Partial<ExtendedEventSettings>;
  return {
    expectedGuests: settings.expectedGuests ?? null,
    defaultSeatsPerTable: settings.defaultSeatsPerTable,
    bufferSeats: typeof raw.bufferSeats === 'number' ? raw.bufferSeats : LIMITS.DEFAULT_BUFFER_SEATS,
    sponsorLimit:
      typeof raw.sponsorLimit === 'number' ? raw.sponsorLimit : LIMITS.DEFAULT_SPONSOR_LIMIT,
    maxClusterSize:
      typeof raw.maxClusterSize === 'number'
        ? raw.maxClusterSize
        : LIMITS.DEFAULT_MAX_CLUSTER_SIZE,
    deadline: typeof raw.deadline === 'string' ? raw.deadline : null,
    phase: (raw.phase as EventPhase | undefined) ?? 'draft',
  };
}

export function computeEffectivePhase(
  settings: ExtendedEventSettings,
  now = new Date(),
): EventPhase {
  if (settings.phase === 'collecting' && settings.deadline && now >= new Date(settings.deadline)) {
    return 'frozen';
  }
  return settings.phase;
}

export function formatDeadlineCountdown(deadline: string | null, now = new Date()): string | null {
  if (!deadline) return null;
  const target = new Date(deadline);
  if (Number.isNaN(target.getTime())) return null;
  const diffMs = target.getTime() - now.getTime();
  if (diffMs <= 0) return 'Deadline passed';
  const totalMins = Math.floor(diffMs / 60_000);
  const days = Math.floor(totalMins / (60 * 24));
  const hours = Math.floor((totalMins % (60 * 24)) / 60);
  const mins = totalMins % 60;
  if (days > 0) return `${days}d ${hours}h left`;
  if (hours > 0) return `${hours}h ${mins}m left`;
  return `${Math.max(1, mins)}m left`;
}

export function getEventPhaseFromEvent(event: Event): EventPhase {
  return computeEffectivePhase(getExtendedSettings(event.settings));
}
