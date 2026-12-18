import { getAppConfig } from '../config/env';
import type { AttendeeSeatAssignment, PublicEventOverview } from '../types/attendee';

export const attendeeApi = {
  async getPublicEventOverview(eventId: string): Promise<PublicEventOverview> {
    const baseUrl = getAppConfig().apiBaseUrl;
    const response = await fetch(`${baseUrl}/public/events/${encodeURIComponent(eventId)}`);
    if (response.ok) {
      return (await response.json()) as PublicEventOverview;
    }
    if (response.status === 404) {
      throw new Error('Event not found.');
    }
    throw new Error(`Failed to load event (${response.status}).`);
  },

  async lookupGuestSeat(
    eventId: string,
    memberId: string,
    hallId: string,
  ): Promise<AttendeeSeatAssignment | null> {
    const baseUrl = getAppConfig().apiBaseUrl;
    const params = new URLSearchParams({ memberId, hallId });
    const response = await fetch(
      `${baseUrl}/public/events/${encodeURIComponent(eventId)}/seat?${params.toString()}`,
    );
    if (response.ok) {
      return (await response.json()) as AttendeeSeatAssignment;
    }
    if (response.status === 404) {
      return null;
    }
    throw new Error(`Failed to look up seat (${response.status}).`);
  },
};
