import { LIMITS } from '../config/env';

export type ReadinessSeverity = 'error' | 'warning' | 'info';
export type ReadinessIssueCode =
  | 'no_tables'
  | 'no_guests'
  | 'over_capacity'
  | 'expected_guests_mismatch'
  | 'no_accessible_tables'
  | 'no_warm_tables'
  | 'few_warm_seats'
  | 'low_buffer';

export interface EventLikeForReadiness {
  revision: number;
  settings: {
    expectedGuests: number | null;
    defaultSeatsPerTable: number;
  };
  tables: Array<{
    id: string;
    label: string;
    seats: number;
    tags: Array<'warm' | 'accessible'>;
  }>;
  families: Array<{
    id: string;
    name: string;
    members: Array<{
      id: string;
      name: string;
      age: number;
      uncertain: boolean;
      wheelchair: boolean;
    }>;
  }>;
}

export interface ReadinessResult {
  revision: number;
  counts: {
    families: number;
    members: number;
    confirmed: number;
    uncertain: number;
    seniors: number;
    wheelchair: number;
  };
  capacity: {
    tables: number;
    seats: number;
    warmTables: number;
    warmSeats: number;
    accessibleTables: number;
    accessibleSeats: number;
  };
  issues: Array<{
    severity: ReadinessSeverity;
    code: ReadinessIssueCode;
    message: string;
  }>;
  ready: boolean;
}

export function computeReadiness(event: EventLikeForReadiness): ReadinessResult {
  const members = event.families.flatMap((f) => f.members);
  const confirmed = members.filter((m) => !m.uncertain).length;
  const uncertain = members.filter((m) => m.uncertain).length;
  const seniors = members.filter((m) => m.age >= LIMITS.SENIOR_AGE).length;
  const wheelchair = members.filter((m) => m.wheelchair).length;

  const tablesCount = event.tables.length;
  const seats = event.tables.reduce((sum, t) => sum + t.seats, 0);
  const warmTablesList = event.tables.filter((t) => t.tags.includes('warm'));
  const accessibleTablesList = event.tables.filter((t) => t.tags.includes('accessible'));

  const warmTables = warmTablesList.length;
  const warmSeats = warmTablesList.reduce((sum, t) => sum + t.seats, 0);
  const accessibleTables = accessibleTablesList.length;
  const accessibleSeats = accessibleTablesList.reduce((sum, t) => sum + t.seats, 0);

  const issues: ReadinessResult['issues'] = [];

  if (tablesCount === 0) {
    issues.push({
      severity: 'error',
      code: 'no_tables',
      message: 'No tables configured yet. Add at least one table in Step 1 (Setup).',
    });
  }

  if (members.length === 0) {
    issues.push({
      severity: 'error',
      code: 'no_guests',
      message: 'No guests added yet. Add families and members in Step 2 (Guests).',
    });
  }

  if (tablesCount > 0 && members.length > seats) {
    issues.push({
      severity: 'error',
      code: 'over_capacity',
      message: `${members.length} guests (including uncertain guests holding seats) exceed the ${seats} available seats.`,
    });
  }

  if (
    event.settings.expectedGuests !== null &&
    event.settings.expectedGuests !== members.length
  ) {
    issues.push({
      severity: 'warning',
      code: 'expected_guests_mismatch',
      message: `Guest list has ${members.length} members, which differs from the expected ${event.settings.expectedGuests} guests.`,
    });
  }

  if (wheelchair > 0 && accessibleTables === 0) {
    issues.push({
      severity: 'warning',
      code: 'no_accessible_tables',
      message: `${wheelchair} guest(s) require wheelchair access, but no tables are marked accessible. They can still be seated. Confirm access arrangements.`,
    });
  }

  if (seniors > 0 && warmTables === 0) {
    issues.push({
      severity: 'info',
      code: 'no_warm_tables',
      message: `${seniors} senior guest(s) prefer warm tables, but none are marked warm.`,
    });
  }

  if (seniors > warmSeats && warmTables > 0) {
    issues.push({
      severity: 'info',
      code: 'few_warm_seats',
      message: `${seniors} seniors exceed the ${warmSeats} warm seats. Some may use other tables.`,
    });
  }

  if (wheelchair > accessibleSeats && accessibleTables > 0) {
    issues.push({ severity: 'warning', code: 'no_accessible_tables',
      message: `${wheelchair} guests require access, but accessible tables have only ${accessibleSeats} seats. Other tables may be used.` });
  }

  if (tablesCount > 0 && seats >= members.length && seats > 0) {
    const freeSeats = seats - members.length;
    if (freeSeats * 100 < LIMITS.LOW_BUFFER_PCT * seats) {
      issues.push({
        severity: 'info',
        code: 'low_buffer',
        message: `Only ${freeSeats} spare seat(s) left (below the ${LIMITS.LOW_BUFFER_PCT}% comfort buffer).`,
      });
    }
  }

  const ready = !issues.some((issue) => issue.severity === 'error');

  return {
    revision: event.revision,
    counts: {
      families: event.families.length,
      members: members.length,
      confirmed,
      uncertain,
      seniors,
      wheelchair,
    },
    capacity: {
      tables: tablesCount,
      seats,
      warmTables,
      warmSeats,
      accessibleTables,
      accessibleSeats,
    },
    issues,
    ready,
  };
}
