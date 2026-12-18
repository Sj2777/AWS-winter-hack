import fullEventJson from '../../../contracts/examples/event-full.json';
import { getAppConfig } from '../config/env';
import {
  buildPublicEventOverview,
  resolveGuestSeatAssignment,
} from '../mocks/attendeeDb';
import type { Event } from './client';
import type {
  AttendeeRsvpSubmission,
  AttendeeSeatAssignment,
  PublicEventOverview,
} from '../types/attendee';

const FALLBACK_EVENT = fullEventJson as Event;

export const attendeeApi = {
  async submitRsvp(eventId: string, submission: AttendeeRsvpSubmission): Promise<string> {
    const response = await fetch(
      `${getAppConfig().apiBaseUrl}/public/events/${encodeURIComponent(eventId)}/rsvp`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(submission),
      },
    );
    if (!response.ok) {
      throw new Error('Your RSVP could not be saved. Please try again.');
    }
    const result = (await response.json()) as { memberId: string };
    return result.memberId;
  },
  async getPublicEventOverview(eventId: string): Promise<PublicEventOverview> {
    const baseUrl = getAppConfig().apiBaseUrl;
    try {
      const response = await fetch(`${baseUrl}/public/events/${encodeURIComponent(eventId)}`);
      if (response.ok) {
        return (await response.json()) as PublicEventOverview;
      }
      if (response.status === 404 && getAppConfig().authMode === 'mock') {
        throw new Error('Event not found.');
      }
    } catch (err) {
      if (getAppConfig().useLocalApi) throw err;
      if (getAppConfig().authMode === 'mock' && err instanceof Error && err.message === 'Event not found.') {
        throw err;
      }
    }

    // Fallback for live Cognito mode before backend /public/events is deployed
    return buildPublicEventOverview({
      ...FALLBACK_EVENT,
      id: eventId,
    });
  },

  async lookupGuestSeat(
    eventId: string,
    memberId: string,
    hallId: string,
  ): Promise<AttendeeSeatAssignment | null> {
    const baseUrl = getAppConfig().apiBaseUrl;
    const params = new URLSearchParams({ memberId, hallId });
    try {
      const response = await fetch(
        `${baseUrl}/public/events/${encodeURIComponent(eventId)}/seat?${params.toString()}`,
      );
      if (response.ok) {
        return (await response.json()) as AttendeeSeatAssignment;
      }
      if (response.status === 404 && getAppConfig().authMode === 'mock') {
        return null;
      }
    } catch {
      if (getAppConfig().useLocalApi) return null;
      // fall back below when public backend route is not yet deployed
    }

    return resolveGuestSeatAssignment(
      {
        ...FALLBACK_EVENT,
        id: eventId,
      },
      memberId,
      hallId,
    );
  },
};
