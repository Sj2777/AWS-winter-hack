export type ScheduleItemStatus = 'completed' | 'live' | 'upcoming';

export interface VenueHall {
  id: string;
  name: string;
  purpose: string;
  floor: string;
  directionsFromEntrance: string;
  entrancePoint: { x: number; y: number };
  blueprintUrl: string;
  tables: Array<{
    id: string;
    label: string;
    seats: number;
    tags: Array<'warm' | 'accessible'>;
    position: { x: number; y: number };
  }>;
}

export interface EventScheduleItem {
  id: string;
  title: string;
  timeRange: string;
  hallId: string;
  description: string;
  status: ScheduleItemStatus;
}

export interface AttendeeSeatAssignment {
  memberId: string;
  memberName: string;
  familyId: string;
  familyName: string;
  age: number;
  uncertain: boolean;
  wheelchair: boolean;
  hallId: string;
  tableId: string;
  tableLabel: string;
  seatNumber: number;
  tableSeats: number;
  tableTags: Array<'warm' | 'accessible'>;
  tablemates: Array<{
    memberId: string;
    name: string;
    familyName: string;
    seatNumber: number;
  }>;
  navigationSteps: string[];
}

export interface PublicEventOverview {
  eventId: string;
  eventName: string;
  eventDate: string | null;
  venueName: string;
  halls: VenueHall[];
  schedule: EventScheduleItem[];
  guestDirectory: Array<{
    memberId: string;
    name: string;
    familyName: string;
  }>;
}

export type WeddingSide = 'bride' | 'bridegroom';

export interface RsvpMemberDraft {
  id: string;
  name: string;
  age: number;
  uncertain: boolean;
  wheelchair: boolean;
  warmPreferred: boolean;
}

export interface AttendeeRsvpSubmission {
  primaryName: string;
  side: WeddingSide;
  relation: string;
  familyName: string;
  members: RsvpMemberDraft[];
  specialNote: string;
}
