import type { Family, ImportIssue, ImportPreviewResponse } from '../api/client';
import { LIMITS } from '../config/env';
import { AGE_GROUP_TO_AGE, normalizeHeaderName } from '../utils/excelGuests';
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

function parseAgeOrGroup(ageStr: string, ageGroupStr: string): number | null {
  if (ageStr) {
    const parsed = /^-?\d+$/.test(ageStr) ? Number(ageStr) : NaN;
    if (Number.isInteger(parsed) && parsed >= LIMITS.MIN_AGE && parsed <= LIMITS.MAX_AGE) {
      return parsed;
    }
    return null;
  }
  const normalized = ageGroupStr.trim().toLowerCase().replace(/[\s-]+/g, '_');
  if (!normalized) return 35;
  if (normalized in AGE_GROUP_TO_AGE) return AGE_GROUP_TO_AGE[normalized]!;
  if (/^-?\d+$/.test(normalized)) {
    const n = Number(normalized);
    if (n >= LIMITS.MIN_AGE && n <= LIMITS.MAX_AGE) return n;
  }
  return null;
}

function parseRsvpUncertain(uncertainStr: string, rsvpStr: string): boolean | null {
  if (uncertainStr) return parseBool(uncertainStr);
  const norm = rsvpStr.trim().toLowerCase();
  if (!norm || norm === 'confirmed' || norm === 'yes' || norm === 'attending') return false;
  if (norm === 'uncertain' || norm === 'pending' || norm === 'maybe' || norm === 'tentative') {
    return true;
  }
  return false;
}

function parseMobilityWheelchair(wheelchairStr: string, mobilityStr: string): boolean | null {
  if (wheelchairStr) return parseBool(wheelchairStr);
  const norm = mobilityStr.trim().toLowerCase();
  if (!norm || norm === 'none' || norm === 'no' || norm === 'false') return false;
  return true;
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

  let headerRowIdx = 0;
  let header = rows[0]!.map((h) => normalizeHeaderName(h));
  let isClassicFormat = false;
  let isExtendedFormat = false;

  const scanLimit = Math.min(rows.length, 10);
  for (let r = 0; r < scanLimit; r++) {
    const cand = rows[r]!.map((h) => normalizeHeaderName(h));
    const candClassic =
      cand.includes('family') &&
      cand.includes('name') &&
      cand.includes('age') &&
      cand.includes('uncertain');
    const candExtended = cand.includes('full name') || cand.includes('guest id');
    if (candClassic || candExtended) {
      headerRowIdx = r;
      header = cand;
      isClassicFormat = candClassic;
      isExtendedFormat = candExtended;
      break;
    }
  }

  if (!isClassicFormat && !isExtendedFormat) {
    const required = ['family', 'name', 'age', 'uncertain'];
    const missingCols = required.filter((col) => !header.includes(col));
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
    name: header.indexOf('name') >= 0 ? header.indexOf('name') : header.indexOf('full name'),
    age: header.indexOf('age'),
    ageGroup: header.indexOf('age group'),
    uncertain: header.indexOf('uncertain'),
    rsvpStatus: header.indexOf('rsvp status'),
    wheelchair: header.indexOf('wheelchair'),
    mobilityNeed: header.indexOf('mobility need'),
    familySide: header.indexOf('family side'),
    community: header.indexOf('community'),
    gender: header.indexOf('gender'),
    languages: header.indexOf('languages') >= 0 ? header.indexOf('languages') : header.indexOf('language'),
    relation: header.indexOf('relation') >= 0 ? header.indexOf('relation') : header.indexOf('relationship'),
    traits: header.indexOf('traits') >= 0 ? header.indexOf('traits') : header.indexOf('tags'),
    womenizer: header.indexOf('womenizer') >= 0 ? header.indexOf('womenizer') : header.indexOf('womanizer'),
    cousin: header.indexOf('cousin'),
  };

  const familiesMap = new Map<string, Family>();
  const seenInFamily = new Map<string, Set<string>>();
  let totalMembers = 0;

  for (let i = headerRowIdx + 1; i < rows.length; i++) {
    const rowNumber = i + 1;
    const rawRow = rows[i]!;
    const cell = (colIndex: number) => (colIndex >= 0 ? (rawRow[colIndex] ?? '').trim() : '');

    const rawFamily = cell(idx.family);
    const name = cell(idx.name);
    const ageStr = cell(idx.age);
    const ageGroupStr = cell(idx.ageGroup);
    const uncertainStr = cell(idx.uncertain);
    const rsvpStr = cell(idx.rsvpStatus);
    const wheelchairStr = cell(idx.wheelchair);
    const mobilityStr = cell(idx.mobilityNeed);
    const familySide = cell(idx.familySide);
    const community = cell(idx.community);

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

    const parsedAge = parseAgeOrGroup(ageStr, ageGroupStr);
    if (parsedAge === null) {
      errors.push({
        row: rowNumber,
        column: idx.age >= 0 ? 'age' : 'age group',
        message: `Age must be an integer between ${LIMITS.MIN_AGE} and ${LIMITS.MAX_AGE}.`,
      });
      rowHasError = true;
    }

    const uncertain = parseRsvpUncertain(uncertainStr, rsvpStr);
    if (uncertain === null) {
      errors.push({
        row: rowNumber,
        column: 'uncertain',
        message: `Invalid boolean value "${uncertainStr}".`,
      });
      rowHasError = true;
    }

    const wheelchair = parseMobilityWheelchair(wheelchairStr, mobilityStr);
    if (wheelchair === null) {
      errors.push({
        row: rowNumber,
        column: 'wheelchair',
        message: `Invalid boolean value "${wheelchairStr}".`,
      });
      rowHasError = true;
    }

    const baseFamilyName = rawFamily || name;
    if (baseFamilyName.length > LIMITS.MAX_NAME_LENGTH) {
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

    const familyKey = rawFamily
      ? rawFamily.toLowerCase()
      : `solo:${rowNumber}:${name.toLowerCase()}`;
    const familyDisplayName = baseFamilyName;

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
      age: parsedAge!,
      uncertain: uncertain!,
      wheelchair: wheelchair!,
      ...(community ? { community } : {}),
      ...(['bride', 'groom'].includes(familySide.toLowerCase()) ? { familySide: familySide.toLowerCase() as 'bride' | 'groom' } : {}),
      ...(['female', 'f', 'woman', 'girl'].includes(cell(idx.gender).toLowerCase()) ? { gender: 'female' as const }
        : ['male', 'm', 'man', 'boy'].includes(cell(idx.gender).toLowerCase()) ? { gender: 'male' as const }
          : ['other', 'nonbinary', 'non-binary', 'nb'].includes(cell(idx.gender).toLowerCase()) ? { gender: 'other' as const } : {}),
      ...(cell(idx.languages) ? { languages: cell(idx.languages).split(/[,;/|]+/).map((s) => s.trim()).filter(Boolean).slice(0, 20) } : {}),
      ...(cell(idx.relation) || ['true', 'yes', '1'].includes(cell(idx.cousin).toLowerCase())
        ? { relation: cell(idx.relation) || 'cousin' } : {}),
      traits: [
        ...cell(idx.traits).split(/[,;/|]+/).map((s) => s.trim().toLowerCase()).filter(Boolean),
        ...(['true', 'yes', '1'].includes(cell(idx.womenizer).toLowerCase()) ? ['womenizer'] : []),
      ].slice(0, 20),
    });
    totalMembers++;
  }

  return {
    families: Array.from(familiesMap.values()),
    errors,
    warnings,
  };
}
