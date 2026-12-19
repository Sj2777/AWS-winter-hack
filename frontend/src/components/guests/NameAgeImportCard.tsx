import { useRef, useState } from 'react';
import { AlertTriangle, Check, Download, FileSpreadsheet, Loader2, Upload, X } from 'lucide-react';
import { redesignOrganiserApi } from '../../api/client';
import { getFriendlyErrorMessage } from '../../api/errorMapping';
import { downloadCsv } from '../../utils/csv';
import { NAME_AGE_HEADERS, readSpreadsheetFileAsCsv } from '../../utils/excelGuests';

interface NameAgeImportCardProps {
  eventId: string;
  onImported: () => Promise<void> | void;
}

export function NameAgeImportCard({ eventId, onImported }: NameAgeImportCardProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [preview, setPreview] = useState<{
    filename: string;
    csv: string;
    rows: Array<{ name: string; age: number }>;
    warnings: string[];
  } | null>(null);

  const handleDownloadTemplate = () => {
    const csv = `${NAME_AGE_HEADERS.join(',')}\nAarav Sharma,32\nNani Devi,76\n`;
    downloadCsv('guests-name-age-template.csv', csv);
  };

  const handleFileChange = async (file: File | undefined) => {
    if (!file) return;
    setLoading(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const csv = await readSpreadsheetFileAsCsv(file);
      const res = await redesignOrganiserApi.importPreview(eventId, csv);
      setPreview({
        filename: file.name,
        csv,
        rows: Array.isArray(res.rows) ? res.rows : [],
        warnings: Array.isArray(res.warnings) ? res.warnings : [],
      });
    } catch (err) {
      setErrorMsg(getFriendlyErrorMessage(err, 'Could not read spreadsheet.'));
    } finally {
      setLoading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const handleConfirmImport = async () => {
    if (!preview || preview.rows.length === 0) return;
    setCommitting(true);
    setErrorMsg(null);
    try {
      const res = await redesignOrganiserApi.importGuests(eventId, preview.csv, true);
      setStatusMsg(`Imported ${res.imported} guest(s) from ${preview.filename}.`);
      setPreview(null);
      await onImported();
    } catch (err) {
      setErrorMsg(getFriendlyErrorMessage(err));
    } finally {
      setCommitting(false);
    }
  };

  return (
    <section
      aria-labelledby="import-guests-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="import-guests-heading" className="text-base font-semibold text-stone-900">
            Import guests (Name + Age)
          </h2>
          <p className="mt-0.5 text-xs text-stone-600">
            Headers: <span className="font-mono">{NAME_AGE_HEADERS.join(', ')}</span> (.csv, .xlsx,
            .xls)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleDownloadTemplate}
            className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Download template</span>
          </button>

          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-burgundy-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-burgundy-800">
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>Upload CSV / Excel</span>
            <input
              ref={fileRef}
              type="file"
              aria-label="Upload CSV or Excel guest file"
              accept=".csv,.xlsx,.xls,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
              className="sr-only"
              onChange={(e) => void handleFileChange(e.target.files?.[0])}
            />
          </label>
        </div>
      </div>

      {statusMsg && (
        <p role="status" className="mt-3 rounded-xl bg-emerald-50 p-3 text-xs font-medium text-emerald-900">
          {statusMsg}
        </p>
      )}
      {errorMsg && (
        <p role="alert" className="mt-3 rounded-xl bg-red-50 p-3 text-xs font-medium text-red-700">
          {errorMsg}
        </p>
      )}

      {preview && (
        <div className="mt-4 space-y-3 rounded-2xl border border-stone-200 bg-ivory p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-stone-900">
              <FileSpreadsheet className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
              <span>
                {preview.filename} — {preview.rows.length} guest(s) ready
              </span>
            </div>
            <button
              type="button"
              onClick={() => setPreview(null)}
              className="rounded-lg p-1 text-stone-500 hover:bg-stone-200"
              aria-label="Discard preview"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {preview.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <p className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                Warnings ({preview.warnings.length})
              </p>
              <ul className="mt-1 list-disc pl-4">
                {preview.warnings.slice(0, 5).map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="max-h-40 overflow-y-auto rounded-xl border border-stone-200 bg-white">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-stone-200 bg-stone-50 text-stone-600">
                <tr>
                  <th className="px-3 py-1.5 font-semibold">Full Name</th>
                  <th className="px-3 py-1.5 font-semibold">Age</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {preview.rows.slice(0, 20).map((r, idx) => (
                  <tr key={`${r.name}-${idx}`}>
                    <td className="px-3 py-1.5 text-stone-900">{r.name}</td>
                    <td className="px-3 py-1.5 tabular-nums text-stone-600">{r.age}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setPreview(null)}
              className="rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={committing || preview.rows.length === 0}
              onClick={() => void handleConfirmImport()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-4 py-1.5 text-xs font-semibold text-white hover:bg-burgundy-800 disabled:opacity-50"
            >
              {committing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>Confirm import ({preview.rows.length})</span>
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
