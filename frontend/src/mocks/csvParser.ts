import type { Family, ImportIssue, ImportPreviewResponse } from '../api/client';
import { LIMITS } from '../config/env';
import { generateId } from '../utils/ids';

const TRUE_VALUES = new Set(['yes', 'true', 'y', '1']);
const FALSE_VALUES = new Set(['no', 'false', 'n', '0', '']);

function parseCsvRows(text: string): string[][] {
  const cleaned = text.replace(/^\uFEFF/, '');
  const rows: string[][] = [];
  let row: string[] = [];
  let field = '';
  let inQuotes = false;

  for (let i = 0; i < cleaned.length; i++) {
    const ch = cleaned[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (cleaned[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(field);
      field = '';
    } else if (ch === '\r') {
      if (cleaned[i + 1] === '\n') {
        i++;
      }
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else if (ch === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else {
      field += ch;
    }
  }

  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }

  return rows.filter((r) => !(r.length === 1 && r[0]?.trim() === ''));
}

function parseBool(raw: string): boolean | null {
  const norm = raw.trim().toLowerCase();
  if (TRUE_VALUES.has(norm)) return true;
  if (FALSE_VALUES.has(norm)) return false;
  return null;
}

export function parseGuestsCsvForPreview(csvText: string): ImportPreviewResponse {
  const rows = parseCsvRows(csvText);
  const errors: ImportIssue[] = [];
  const warnings: ImportIssue[] = [];

  if (rows.length === 0) {
    return {
      families: [],
      errors: [{ row: 1, column: 'family', message: 'CSV is empty; header row is required.' }],
      warnings: [],
    };
  }

  const header = rows[0]!.map((h) => h.trim().toLowerCase());
  const required = ['family', 'name', 'age', 'uncertain'];
  const missingCols = required.filter((col) => !header.includes(col));
  if (missingCols.length > 0) {
    return {
      families: [],
      errors: [
        {
          row: 1,
          column: missingCols[0],
          message: `Missing required column(s): ${missingCols.join(', ')}.`,
        },
      ],
      warnings: [],
    };
  }

  const idx = {
    family: header.indexOf('family'),
    name: header.indexOf('name'),
    age: header.indexOf('age'),
    uncertain: header.indexOf('uncertain'),
    wheelchair: header.indexOf('wheelchair'),
  };

  const familiesMap = new Map<string, Family>();
  const seenInFamily = new Map<string, Set<string>>();
  let totalMembers = 0;

  for (let i = 1; i < rows.length; i++) {
    const rowNumber = i + 1;
    const rawRow = rows[i]!;
    const cell = (colIndex: number) => (colIndex >= 0 ? (rawRow[colIndex] ?? '').trim() : '');

    const rawFamily = cell(idx.family);
    const name = cell(idx.name);
    const ageStr = cell(idx.age);
    const uncertainStr = cell(idx.uncertain);
    const wheelchairStr = cell(idx.wheelchair);

    let rowHasError = false;

    if (!name) {
      errors.push({ row: rowNumber, column: 'name', message: 'Name is required.' });
      rowHasError = true;
    } else if (name.length > LIMITS.MAX_NAME_LENGTH) {
      errors.push({
        row: rowNumber,
        column: 'name',
        message: `Name exceeds ${LIMITS.MAX_NAME_LENGTH} characters.`,
      });
      rowHasError = true;
    }

    const parsedAge = /^-?\d+$/.test(ageStr) ? Number(ageStr) : NaN;
    if (!Number.isInteger(parsedAge) || parsedAge < LIMITS.MIN_AGE || parsedAge > LIMITS.MAX_AGE) {
      errors.push({
        row: rowNumber,
        column: 'age',
        message: `Age must be an integer between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`,
      });
      rowHasError = true;
    }

    const uncertain = parseBool(uncertainStr);
    if (uncertain === null) {
      errors.push({
        row: rowNumber,
        column: 'uncertain',
        message: `Invalid boolean value "${uncertainStr}".`,
      });
      rowHasError = true;
    }

    const wheelchair = idx.wheelchair >= 0 ? parseBool(wheelchairStr) : false;
    if (wheelchair === null) {
      errors.push({
        row: rowNumber,
        column: 'wheelchair',
        message: `Invalid boolean value "${wheelchairStr}".`,
      });
      rowHasError = true;
    }

    const familyDisplayName = rawFamily || name;
    if (familyDisplayName.length > LIMITS.MAX_NAME_LENGTH) {
      errors.push({
        row: rowNumber,
        column: 'family',
        message: `Family name exceeds ${LIMITS.MAX_NAME_LENGTH} characters.`,
      });
      rowHasError = true;
    }

    if (rowHasError) continue;

    if (totalMembers >= LIMITS.MEMBERS_PER_EVENT) {
      errors.push({
        row: rowNumber,
        column: 'name',
        message: `Import exceeds the limit of ${LIMITS.MEMBERS_PER_EVENT} members per event.`,
      });
      continue;
    }

    const familyKey = rawFamily ? rawFamily.toLowerCase() : `solo:${rowNumber}:${name.toLowerCase()}`;
    let family = familiesMap.get(familyKey);
    if (!family) {
      family = {
        id: generateId('f'),
        name: familyDisplayName,
        members: [],
      };
      familiesMap.set(familyKey, family);
      seenInFamily.set(familyKey, new Set());
    }

    if (family.members.length >= LIMITS.MEMBERS_PER_FAMILY) {
      errors.push({
        row: rowNumber,
        column: 'family',
        message: `Family "${family.name}" exceeds ${LIMITS.MEMBERS_PER_FAMILY} members.`,
      });
      continue;
    }

    const dupKey = `${name.toLowerCase()}::${parsedAge}`;
    const familySeen = seenInFamily.get(familyKey)!;
    if (familySeen.has(dupKey)) {
      warnings.push({
        row: rowNumber,
        column: 'name',
        message: 'Duplicate name and age within the family.',
      });
    } else {
      familySeen.add(dupKey);
    }

    family.members.push({
      id: generateId('m'),
      name,
      age: parsedAge,
      uncertain: uncertain!,
      wheelchair: wheelchair!,
    });
    totalMembers++;
  }

  return {
    families: Array.from(familiesMap.values()),
    errors,
    warnings,
  };
}
