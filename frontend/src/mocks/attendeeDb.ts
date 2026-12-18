import type { Event, Table } from '../api/client';
import type {
  AttendeeRsvpSubmission,
  AttendeeSeatAssignment,
  EventScheduleItem,
  PublicEventOverview,
  VenueHall,
} from '../types/attendee';
import { mockDb } from './db';
import { weddingTablePosition, WEDDING_HALL_IMAGE } from '../components/plan/VenueFloorPlan';

function makeHallSvg(title: string, subtitle: string, accent: string, landmark: string): string {
  return `data:image/svg+xml;utf8,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 720" width="1200" height="720">
      <rect width="1200" height="720" fill="#faf7f2"/>
      <rect x="36" y="36" width="1128" height="648" rx="20" fill="#fffdf9" stroke="#d6cfc4" stroke-width="4"/>
      <rect x="390" y="42" width="420" height="74" rx="10" fill="${accent}" opacity="0.18" stroke="${accent}" stroke-width="2"/>
      <text x="600" y="87" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="bold" fill="#292524">${landmark}</text>
      <rect x="56" y="180" width="48" height="330" rx="8" fill="#fef3c7" stroke="#d97706" stroke-width="2"/>
      <text x="80" y="345" text-anchor="middle" transform="rotate(-90 80 345)" font-family="sans-serif" font-size="15" font-weight="bold" fill="#92400e">WARM HEATERS</text>
      <rect x="1096" y="180" width="48" height="330" rx="8" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"/>
      <text x="1120" y="345" text-anchor="middle" transform="rotate(90 1120 345)" font-family="sans-serif" font-size="15" font-weight="bold" fill="#075985">STEP-FREE AISLE</text>
      <text x="600" y="655" text-anchor="middle" font-family="sans-serif" font-size="18" fill="#78716c">${title} — ${subtitle}</text>
    </svg>`,
  )}`;
}

function withDefaultPositions(tables: Table[], weddingLayout = false): VenueHall['tables'] {
  const cols = Math.max(2, Math.min(4, Math.ceil(Math.sqrt(Math.max(tables.length, 1)))));
  return tables.map((t, index) => {
    const row = Math.floor(index / cols);
    const col = index % cols;
    const defaultPos = {
      x: Math.min(0.82, Math.max(0.18, 0.22 + (col / Math.max(cols - 1, 1)) * 0.56)),
      y: Math.min(0.75, Math.max(0.25, 0.28 + row * 0.22)),
    };
    return {
      id: t.id,
      label: t.label,
      seats: t.seats,
      tags: t.tags,
      position: t.position ?? (weddingLayout ? weddingTablePosition(index, tables.length) : defaultPos),
    };
  });
}

function buildDefaultTablesForHall(prefix: string, count: number, weddingLayout = false): VenueHall['tables'] {
  const coords = [
    { x: 0.28, y: 0.34 },
    { x: 0.5, y: 0.34 },
    { x: 0.72, y: 0.34 },
    { x: 0.28, y: 0.62 },
    { x: 0.5, y: 0.62 },
    { x: 0.72, y: 0.62 },
  ];
  return Array.from({ length: count }, (_, i) => ({
    id: `${prefix}_t${i + 1}`,
    label: `Table ${i + 1}`,
    seats: 10,
    tags: i === 0 ? ['warm'] : i === 1 ? ['accessible'] : [],
    position: weddingLayout ? weddingTablePosition(i, count) : coords[i % coords.length]!,
  }));
}

export function buildVenueHalls(event: Event): VenueHall[] {
  const weddingTables =
    event.tables.length > 0
      ? withDefaultPositions(event.tables, !event.blueprint)
      : buildDefaultTablesForHall('wed', 6, !event.blueprint);

  const customWeddingBlueprint = event.blueprint
    ? mockDb.blueprintUrls.get(event.blueprint.key)
    : undefined;

  return [
    {
      id: 'hall_sangeet',
      name: 'Garden Lawn',
      purpose: 'Sangeet & Mehendi',
      floor: 'West Wing · Ground Level',
      directionsFromEntrance:
        'From the Main Foyer, turn left through the marigold archway into the West Garden Lawn.',
      entrancePoint: { x: 0.14, y: 0.86 },
      blueprintUrl: makeHallSvg(
        'Garden Lawn',
        'Sangeet & Musical Evening',
        '#d97706',
        'SANGEET STAGE & DANCE FLOOR',
      ),
      tables: buildDefaultTablesForHall('san', 6),
    },
    {
      id: 'hall_wedding',
      name: 'Grand Mandap Hall',
      purpose: 'Wedding Ceremony',
      floor: 'Central Atrium · Level 1',
      directionsFromEntrance:
        'Walk straight through the Main Foyer and take the central staircase or lift up to Level 1.',
      entrancePoint: { x: 0.5, y: 0.9 },
      blueprintUrl:
        customWeddingBlueprint ??
        WEDDING_HALL_IMAGE,
      tables: weddingTables,
    },
    {
      id: 'hall_dinner',
      name: 'Royal Banquet Hall',
      purpose: 'Winter Dinner',
      floor: 'East Pavilion · Ground Level',
      directionsFromEntrance:
        'From the Main Foyer, follow the warm lantern corridor to the right into the East Pavilion.',
      entrancePoint: { x: 0.86, y: 0.86 },
      blueprintUrl: makeHallSvg(
        'Royal Banquet Hall',
        'Grand Winter Dinner',
        '#0284c7',
        'LIVE BUFFET & DESSERT PAVILION',
      ),
      tables: buildDefaultTablesForHall('din', 6),
    },
  ];
}

export function buildSchedule(): EventScheduleItem[] {
  return [
    {
      id: 'sch_chai',
      title: 'Welcome Chai & Mehendi',
      timeRange: '11:30 AM – 2:00 PM',
      hallId: 'hall_sangeet',
      description: 'Warm kahwa, winter snacks, and mehendi artists on the Garden Lawn.',
      status: 'completed',
    },
    {
      id: 'sch_sangeet',
      title: 'Sangeet & Family Performances',
      timeRange: '4:30 PM – 6:45 PM',
      hallId: 'hall_sangeet',
      description: 'Family dances and live folk music under the heated garden canopy.',
      status: 'completed',
    },
    {
      id: 'sch_wedding',
      title: 'Baraat & Wedding Ceremony',
      timeRange: '7:00 PM – 9:30 PM',
      hallId: 'hall_wedding',
      description: 'Varmala and pheras in the Grand Mandap Hall. Elders seated near heaters.',
      status: 'live',
    },
    {
      id: 'sch_dinner',
      title: 'Grand Winter Dinner',
      timeRange: '9:30 PM – 11:30 PM',
      hallId: 'hall_dinner',
      description: 'Sit-down family dinner with hot winter delicacies in the Royal Banquet Hall.',
      status: 'upcoming',
    },
  ];
}

export function buildPublicEventOverview(event: Event): PublicEventOverview {
  const halls = buildVenueHalls(event);
  const schedule = buildSchedule();
  const guestDirectory = event.families.flatMap((fam) =>
    fam.members.map((m) => ({
      memberId: m.id,
      name: m.name,
      familyName: fam.name,
    })),
  );

  return {
    eventId: event.id,
    eventName: event.name,
    eventDate: event.date ?? null,
    venueName: 'The Heritage Palace & Gardens',
    halls,
    schedule,
    guestDirectory,
  };
}

export function resolveGuestSeatAssignment(
  event: Event,
  memberId: string,
  targetHallId = 'hall_wedding',
): AttendeeSeatAssignment | null {
  const halls = buildVenueHalls(event);
  const hall = halls.find((h) => h.id === targetHallId) ?? halls[1] ?? halls[0];
  if (!hall || hall.tables.length === 0) return null;

  const allEntries = event.families.flatMap((fam) =>
    fam.members.map((m) => ({ family: fam, member: m })),
  );
  const foundIndex = allEntries.findIndex((e) => e.member.id === memberId);
  if (foundIndex === -1) return null;

  const target = allEntries[foundIndex]!;

  // Assign each member to a suitable table deterministically
  const tableAssignments = new Map<string, Array<{ memberId: string; name: string; familyName: string }>>();
  for (const t of hall.tables) {
    tableAssignments.set(t.id, []);
  }

  const warmTables = hall.tables.filter((t) => t.tags.includes('warm'));
  const accTables = hall.tables.filter((t) => t.tags.includes('accessible'));

  event.families.forEach((fam, famIdx) => {
    const needsAcc = fam.members.some((m) => m.wheelchair);
    const hasSenior = fam.members.some((m) => m.age >= 60);

    let chosenTable = hall.tables[famIdx % hall.tables.length]!;
    if (needsAcc && accTables.length > 0) {
      chosenTable = accTables[famIdx % accTables.length]!;
    } else if (hasSenior && warmTables.length > 0) {
      chosenTable = warmTables[famIdx % warmTables.length]!;
    }

    const bucket = tableAssignments.get(chosenTable.id)!;
    for (const m of fam.members) {
      bucket.push({
        memberId: m.id,
        name: m.name,
        familyName: fam.name,
      });
    }
  });

  let assignedTable = hall.tables[0]!;
  let assignedList: Array<{ memberId: string; name: string; familyName: string }> = [];
  for (const t of hall.tables) {
    const list = tableAssignments.get(t.id) ?? [];
    if (list.some((item) => item.memberId === memberId)) {
      assignedTable = t;
      assignedList = list;
      break;
    }
  }

  const seatIdx = Math.max(
    0,
    assignedList.findIndex((item) => item.memberId === memberId),
  );
  const seatNumber = (seatIdx % assignedTable.seats) + 1;

  const zoneHint =
    assignedTable.position.x < 0.4
      ? 'to the left side of the hall'
      : assignedTable.position.x > 0.6
        ? 'to the right side of the hall'
        : 'towards the centre aisle';
  const depthHint =
    assignedTable.position.y < 0.45 ? 'near the front stage' : 'in the middle-back seating zone';

  const navigationSteps = [
    hall.directionsFromEntrance,
    `Enter ${hall.name} (${hall.floor}) from the main marked entrance.`,
    `Walk ${zoneHint}, ${depthHint} to reach ${assignedTable.label} (Seat ${seatNumber}).`,
  ];

  return {
    memberId: target.member.id,
    memberName: target.member.name,
    familyId: target.family.id,
    familyName: target.family.name,
    age: target.member.age,
    uncertain: target.member.uncertain,
    wheelchair: target.member.wheelchair,
    hallId: hall.id,
    tableId: assignedTable.id,
    tableLabel: assignedTable.label,
    seatNumber,
    tableSeats: assignedTable.seats,
    tableTags: assignedTable.tags,
    tablemates: assignedList.map((item, idx) => ({
      ...item,
      seatNumber: (idx % assignedTable.seats) + 1,
    })),
    navigationSteps,
  };
}

export function resolveRsvpSeatAssignment(
  overview: PublicEventOverview,
  submission: AttendeeRsvpSubmission,
  targetHallId = 'hall_wedding',
): AttendeeSeatAssignment | null {
  const hall =
    overview.halls.find((h) => h.id === targetHallId) ??
    overview.halls[1] ??
    overview.halls[0];
  if (!hall || hall.tables.length === 0) return null;

  const primary = submission.members[0];
  if (!primary) return null;

  const needsAccessible = submission.members.some((m) => m.wheelchair);
  const needsWarm = submission.members.some((m) => m.warmPreferred || m.age >= 60);

  const chosenTable =
    (needsAccessible
      ? hall.tables.find((t) => t.tags.includes('accessible'))
      : undefined) ??
    (needsWarm ? hall.tables.find((t) => t.tags.includes('warm')) : undefined) ??
    hall.tables[0]!;

  const zoneHint =
    chosenTable.position.x < 0.4
      ? 'to the left side of the hall'
      : chosenTable.position.x > 0.6
        ? 'to the right side of the hall'
        : 'towards the centre aisle';
  const depthHint =
    chosenTable.position.y < 0.45 ? 'near the front stage' : 'in the middle-back seating zone';

  const navigationSteps = [
    hall.directionsFromEntrance,
    `Enter ${hall.name} (${hall.floor}) from the main marked entrance.`,
    `Walk ${zoneHint}, ${depthHint} to reach ${chosenTable.label} (Seat 1).`,
  ];

  return {
    memberId: primary.id,
    memberName: primary.name,
    familyId: `f_${primary.id.slice(2)}`,
    familyName: submission.familyName,
    age: primary.age,
    uncertain: primary.uncertain,
    wheelchair: primary.wheelchair,
    hallId: hall.id,
    tableId: chosenTable.id,
    tableLabel: chosenTable.label,
    seatNumber: 1,
    tableSeats: chosenTable.seats,
    tableTags: chosenTable.tags,
    tablemates: submission.members.map((m, idx) => ({
      memberId: m.id,
      name: m.name,
      familyName: submission.familyName,
      seatNumber: (idx % chosenTable.seats) + 1,
    })),
    navigationSteps,
  };
}
