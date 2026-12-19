import * as XLSX from 'xlsx';

export const NAME_AGE_HEADERS = ['Full Name', 'Age'] as const;

export const EXTENDED_GUEST_HEADERS = [
  'Guest ID',
  'Full Name',
  'Family Side',
  'Age Group',
  'Gender',
  'RSVP Status',
  'Languages',
  'Community',
  'VIP Tier',
  'Mobility Need',
] as const;

export const AGE_GROUP_TO_AGE: Record<string, number> = {
  infant_toddler: 3,
  infant: 2,
  toddler: 3,
  child: 10,
  teen: 16,
  young_adult: 26,
  adult: 40,
  elder: 65,
  senior_elder: 75,
  senior: 70,
};

export function normalizeHeaderName(raw: string): string {
  return raw.trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');
}

function sheetHasGuestHeaders(sheet: XLSX.WorkSheet): boolean {
  const rows = XLSX.utils.sheet_to_json<unknown[]>(sheet, { header: 1, blankrows: false });
  return rows.slice(0, 10).some((row) => {
    if (!Array.isArray(row)) return false;
    const headers = row.map((cell) => normalizeHeaderName(String(cell ?? '')));
    return (
      headers.includes('full name') ||
      headers.includes('name') ||
      headers.includes('guest id') ||
      (headers.includes('family') && headers.includes('name'))
    );
  });
}

async function readFileAsArrayBuffer(file: File): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === 'function') {
    return file.arrayBuffer();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error ?? new Error('Failed to read file.'));
    reader.readAsArrayBuffer(file);
  });
}

async function readFileAsText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(reader.error ?? new Error('Failed to read file.'));
    reader.readAsText(file);
  });
}

/**
 * Reads a .csv, .xls, or .xlsx File into a normalized CSV string.
 * For Excel workbooks, automatically selects the sheet containing guest headers.
 */
export async function readSpreadsheetFileAsCsv(file: File): Promise<string> {
  const lowerName = file.name.toLowerCase();
  if (lowerName.endsWith('.xlsx') || lowerName.endsWith('.xls')) {
    const buffer = await readFileAsArrayBuffer(file);
    const workbook = XLSX.read(buffer, { type: 'array' });
    if (workbook.SheetNames.length === 0) {
      throw new Error('Excel workbook has no sheets.');
    }
    const matchingSheetName =
      workbook.SheetNames.find((name) => {
        const ws = workbook.Sheets[name];
        return ws ? sheetHasGuestHeaders(ws) : false;
      }) ?? workbook.SheetNames[0]!;
    const sheet = workbook.Sheets[matchingSheetName];
    if (!sheet) {
      throw new Error('Could not read Excel worksheet.');
    }
    return XLSX.utils.sheet_to_csv(sheet);
  }

  return readFileAsText(file);
}
