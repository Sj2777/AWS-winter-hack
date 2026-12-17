import emptyEventJson from '../../../contracts/examples/event.json';
import fullEventJson from '../../../contracts/examples/event-full.json';
import sampleEvent4Csv from '../../../data/sample_event_4_guests.csv?raw';
import type { Event, EventSummary, Plan, Table } from '../api/client';
import { parseGuestsCsvForPreview } from './csvParser';

const SAMPLE_HALL_BLUEPRINT_SVG = `data:image/svg+xml;utf8,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 750" width="1200" height="750">
    <rect width="1200" height="750" fill="#faf7f2"/>
    <rect x="40" y="40" width="1120" height="670" rx="16" fill="#fffdf9" stroke="#d6cfc4" stroke-width="4"/>
    <rect x="420" y="40" width="360" height="70" fill="#fef3c7" stroke="#d97706" stroke-width="2"/>
    <text x="600" y="82" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="bold" fill="#92400e">STAGE / MANDAP</text>
    <rect x="55" y="180" width="44" height="360" rx="8" fill="#fee2e2" stroke="#dc2626" stroke-width="2"/>
    <text x="77" y="360" text-anchor="middle" transform="rotate(-90 77 360)" font-family="sans-serif" font-size="16" font-weight="bold" fill="#991b1b">WARM HEATERS</text>
    <rect x="1085" y="210" width="75" height="300" rx="8" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"/>
    <text x="1122" y="360" text-anchor="middle" transform="rotate(90 1122 360)" font-family="sans-serif" font-size="16" font-weight="bold" fill="#075985">STEP-FREE ENTRY</text>
    <text x="600" y="675" text-anchor="middle" font-family="sans-serif" font-size="18" fill="#78716c">Main Winter Banquet Hall (Mock Blueprint)</text>
  </svg>`,
)}`;

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

class MockDatabase {
  events = new Map<string, Event>();
  blueprintUrls = new Map<string, string>();
  latestPlans = new Map<string, Plan | null>();

  constructor() {
    this.reset();
  }

  reset(seedEmpty = false): void {
    this.events.clear();
    this.blueprintUrls.clear();
    this.latestPlans.clear();

    if (seedEmpty) return;

    const emptyEvent = clone(emptyEventJson as Event);
    const fullEvent = clone(fullEventJson as Event);

    this.events.set(emptyEvent.id, emptyEvent);
    this.events.set(fullEvent.id, fullEvent);
    if (fullEvent.blueprint) {
      this.blueprintUrls.set(fullEvent.blueprint.key, SAMPLE_HALL_BLUEPRINT_SVG);
    }

    const parsedSample4 = parseGuestsCsvForPreview(sampleEvent4Csv);
    const sample4Tables: Table[] = Array.from({ length: 28 }, (_, i) => {
      const idx = i + 1;
      const tags: Array<'warm' | 'accessible'> =
        idx <= 8 ? ['warm'] : idx <= 12 ? ['accessible'] : [];
      return {
        id: `t_s4${String(idx).padStart(4, '0')}`,
        label: `T${String(idx).padStart(2, '0')}`,
        seats: 10,
        tags,
      };
    });
    const nowIso = new Date().toISOString();
    const sample4Event: Event = {
      id: 'e_sample4',
      name: 'Sample Event 4',
      date: '2026-12-20',
      revision: 1,
      createdAt: nowIso,
      updatedAt: nowIso,
      settings: { expectedGuests: 250, defaultSeatsPerTable: 10 },
      tables: sample4Tables,
      blueprint: null,
      families: parsedSample4.families,
      constraints: [],
    };
    this.events.set(sample4Event.id, sample4Event);
  }

  listSummaries(): EventSummary[] {
    return Array.from(this.events.values())
      .map((ev) => ({
        id: ev.id,
        name: ev.name,
        date: ev.date ?? null,
        updatedAt: ev.updatedAt,
        memberCount: ev.families.reduce((sum, f) => sum + f.members.length, 0),
        tableCount: ev.tables.length,
      }))
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  }
}

export const mockDb = new MockDatabase();
