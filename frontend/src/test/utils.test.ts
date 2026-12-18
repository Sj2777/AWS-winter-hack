import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import fullEventJson from '../../../contracts/examples/event-full.json';
import readinessJson from '../../../contracts/examples/readiness.json';
import { parseGuestsCsvForPreview } from '../mocks/csvParser';
import { readSpreadsheetFileAsCsv } from '../utils/excelGuests';
import { generateId } from '../utils/ids';
import { computeReadiness, type EventLikeForReadiness } from '../utils/readiness';

describe('generateId', () => {
  it('generates valid prefixed IDs matching the contract regex', () => {
    const prefixes = ['e', 't', 'f', 'm', 'c'] as const;
    for (const prefix of prefixes) {
      const id = generateId(prefix);
      expect(id).toMatch(/^[a-z]{1,3}_[A-Za-z0-9]{6,32}$/);
      expect(id.startsWith(`${prefix}_`)).toBe(true);
    }
  });
});

describe('computeReadiness', () => {
  it('matches contracts/examples/readiness.json for event-full.json', () => {
    const result = computeReadiness(fullEventJson as EventLikeForReadiness);
    expect(result).toEqual(readinessJson);
  });

  it('flags errors and warnings accurately', () => {
    const empty = computeReadiness({
      revision: 0,
      settings: { expectedGuests: 10, defaultSeatsPerTable: 10 },
      tables: [],
      families: [],
    });
    expect(empty.ready).toBe(false);
    expect(empty.issues.map((i) => i.code)).toEqual([
      'no_tables',
      'no_guests',
      'expected_guests_mismatch',
    ]);

    const constrained = computeReadiness({
      revision: 1,
      settings: { expectedGuests: null, defaultSeatsPerTable: 10 },
      tables: [{ id: 't_123456', label: 'Table 1', seats: 2, tags: [] }],
      families: [
        {
          id: 'f_123456',
          name: 'Test',
          members: [
            { id: 'm_111111', name: 'Elder', age: 70, uncertain: true, wheelchair: true },
            { id: 'm_222222', name: 'Adult', age: 35, uncertain: false, wheelchair: false },
          ],
        },
      ],
    });
    expect(constrained.ready).toBe(true);
    expect(constrained.issues.map((i) => i.code)).toContain('no_accessible_tables');
    expect(constrained.issues.map((i) => i.code)).toContain('no_warm_tables');
    expect(constrained.issues.map((i) => i.code)).toContain('low_buffer');
  });
});

describe('parseGuestsCsvForPreview', () => {
  it('handles BOM, CRLF, optional wheelchair, blank family, and duplicate warnings', () => {
    const csv =
      '\uFEFFFAMILY,Name,Age,Uncertain\r\n' +
      'Sharma,Ramesh Sharma,72,yes\r\n' +
      'sharma,Ramesh Sharma,72,true\r\n' +
      ',Solo Guest,29,0\r\n';

    const result = parseGuestsCsvForPreview(csv);
    expect(result.errors).toEqual([]);
    expect(result.warnings).toHaveLength(1);
    expect(result.warnings[0]?.row).toBe(3);
    expect(result.families).toHaveLength(2);
    expect(result.families[0]?.name).toBe('Sharma');
    expect(result.families[0]?.members).toHaveLength(2);
    expect(result.families[1]?.name).toBe('Solo Guest');
    expect(result.families[1]?.members[0]?.wheelchair).toBe(false);
  });

  it('supports extended Excel format and up to 10 leading title rows', () => {
    const csv =
      'Shaadi Guest List,,,,\n' +
      'Generated 2026-12-18,,,,\n' +
      'Full Name,Family Side,Age Group,RSVP Status,Mobility Need\n' +
      'Ramesh Sharma,bride,senior,confirmed,none\n' +
      'Anita Sharma,bride,adult,uncertain,wheelchair\n';

    const result = parseGuestsCsvForPreview(csv);
    expect(result.errors).toEqual([]);
    expect(result.families).toHaveLength(1);
    expect(result.families[0]?.name).toBe('Bride · Core');
    expect(result.families[0]?.members.map((m) => m.age)).toEqual([70, 40]);
    expect(result.families[0]?.members.map((m) => m.uncertain)).toEqual([false, true]);
    expect(result.families[0]?.members.map((m) => m.wheelchair)).toEqual([false, true]);
  });
});

describe('readSpreadsheetFileAsCsv', () => {
  it('selects the guest sheet even when 2 title rows precede headers', async () => {
    const wb = XLSX.utils.book_new();
    const summarySheet = XLSX.utils.aoa_to_sheet([['Summary'], ['Total Guests', 2]]);
    const guestsSheet = XLSX.utils.aoa_to_sheet([
      ['Shaadi Guest List'],
      ['Exported Today'],
      ['Full Name', 'Family Side', 'Age Group', 'RSVP Status', 'Mobility Need'],
      ['Ramesh Sharma', 'bride', 'senior', 'confirmed', 'none'],
    ]);
    XLSX.utils.book_append_sheet(wb, summarySheet, 'Summary');
    XLSX.utils.book_append_sheet(wb, guestsSheet, 'Guests');
    const bytes = XLSX.write(wb, { type: 'array', bookType: 'xlsx' }) as ArrayBuffer;
    const file = new File([bytes], 'guests.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    });

    const csv = await readSpreadsheetFileAsCsv(file);
    const parsed = parseGuestsCsvForPreview(csv);
    expect(parsed.errors).toEqual([]);
    expect(parsed.families).toHaveLength(1);
    expect(parsed.families[0]?.members[0]?.name).toBe('Ramesh Sharma');
    expect(parsed.families[0]?.members[0]?.age).toBe(70);
  });
});
