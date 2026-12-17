import React, { useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import * as XLSX from 'xlsx';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Upload,
} from 'lucide-react';
import { api, ApiError, type Family, type ImportPreviewResponse } from '../../api/client';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/toastContext';
import { LIMITS } from '../../config/env';
import { downloadGuestsCsvTemplate } from '../../utils/csv';

interface CsvImportTabProps {
  eventId: string;
  existingFamilyCount: number;
  existingMemberCount: number;
  onApplyImport: (families: Family[], mode: 'append' | 'replace') => void;
}

export function CsvImportTab({
  eventId,
  existingFamilyCount,
  existingMemberCount,
  onApplyImport,
}: CsvImportTabProps) {
  const { showToast } = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [csvText, setCsvText] = useState('');
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [importMode, setImportMode] = useState<'append' | 'replace'>('append');
  const [replaceConfirmOpen, setReplaceConfirmOpen] = useState(false);
  const [clientError, setClientError] = useState<string | null>(null);

  const previewMutation = useMutation({
    mutationFn: (csv: string) => api.previewGuestImport(eventId, csv),
    onSuccess: (data) => {
      setClientError(null);
      setPreview(data);
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : 'Could not preview CSV.';
      setClientError(msg);
      showToast({ title: 'CSV preview failed', description: msg, variant: 'error' });
    },
  });

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;

    if (file.size > LIMITS.MAX_CSV_BYTES * 5) {
      setClientError('File exceeds the 5 MB limit.');
      return;
    }

    const lowerName = file.name.toLowerCase();
    let text: string;
    if (lowerName.endsWith('.xlsx') || lowerName.endsWith('.xls')) {
      try {
        const buffer = await file.arrayBuffer();
        const workbook = XLSX.read(buffer, { type: 'array' });
        const firstSheetName = workbook.SheetNames[0];
        if (!firstSheetName) {
          setClientError('Excel workbook has no sheets.');
          return;
        }
        const sheet = workbook.Sheets[firstSheetName]!;
        text = XLSX.utils.sheet_to_csv(sheet);
      } catch {
        setClientError('Could not read Excel file. Please check the file format.');
        return;
      }
    } else {
      if (file.size > LIMITS.MAX_CSV_BYTES) {
        setClientError('CSV file exceeds the 1 MB limit.');
        return;
      }
      text = await file.text();
    }

    setCsvText(text);
    setClientError(null);
    previewMutation.mutate(text);
  };

  const handlePreviewClick = () => {
    if (!csvText.trim()) {
      setClientError('Paste CSV text or upload a .csv file first.');
      return;
    }
    const byteSize = new Blob([csvText]).size;
    if (byteSize > LIMITS.MAX_CSV_BYTES) {
      setClientError('CSV content exceeds the 1 MB limit.');
      return;
    }
    setClientError(null);
    previewMutation.mutate(csvText);
  };

  const parsedMemberCount = preview
    ? preview.families.reduce((sum, f) => sum + f.members.length, 0)
    : 0;
  const hasBlockingErrors = Boolean(preview && preview.errors.length > 0);
  const totalAfterAppend =
    importMode === 'append' ? existingMemberCount + parsedMemberCount : parsedMemberCount;
  const exceedsMemberLimit = totalAfterAppend > LIMITS.MEMBERS_PER_EVENT;
  const canApply =
    Boolean(preview) &&
    !hasBlockingErrors &&
    parsedMemberCount > 0 &&
    !exceedsMemberLimit;

  const commitApply = () => {
    if (!preview || !canApply) return;
    onApplyImport(preview.families, importMode);
    setReplaceConfirmOpen(false);
    setPreview(null);
    setCsvText('');
  };

  const handleApplyClick = () => {
    if (!canApply) return;
    if (importMode === 'replace' && existingFamilyCount > 0) {
      setReplaceConfirmOpen(true);
      return;
    }
    commitApply();
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-stone-900">Import guests from CSV / Excel</h2>
            <p className="mt-1 text-sm text-stone-600">
              Supports{' '}
              <code className="rounded bg-stone-100 px-1.5 py-0.5 text-xs">
                family,name,age,uncertain,wheelchair
              </code>{' '}
              or Excel guest sheets (
              <code className="rounded bg-stone-100 px-1.5 py-0.5 text-xs">
                Full Name, Family Side, Age Group, RSVP Status, Mobility Need
              </code>
              ).
            </p>
          </div>
          <button
            type="button"
            onClick={downloadGuestsCsvTemplate}
            className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            <span>Download CSV template</span>
          </button>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.xlsx,.xls,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
            className="sr-only"
            aria-label="Upload guests CSV or Excel file"
            onChange={(e) => void handleFileChange(e)}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-800 hover:bg-stone-50"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            <span>Upload CSV / Excel</span>
          </button>
          <span className="text-xs text-stone-500">or paste CSV rows below (max 1 MB)</span>
        </div>

        <div className="mt-4">
          <label htmlFor="csv-paste-input" className="block text-xs font-medium text-stone-700">
            CSV content
          </label>
          <textarea
            id="csv-paste-input"
            rows={7}
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            placeholder={`family,name,age,uncertain,wheelchair\nSharma,Ramesh Sharma,72,yes,no\nSharma,Anita Sharma,68,no,no`}
            className="mt-1.5 w-full rounded-xl border border-stone-300 bg-ivory/40 p-3 font-mono text-xs text-stone-900 focus:border-burgundy-700 focus:bg-white"
          />
        </div>

        {clientError && (
          <p role="alert" className="mt-3 text-sm text-red-700">
            {clientError}
          </p>
        )}

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            disabled={previewMutation.isPending}
            onClick={handlePreviewClick}
            className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:opacity-60"
          >
            {previewMutation.isPending ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
            )}
            <span>Preview import</span>
          </button>
        </div>
      </section>

      {preview && (
        <section
          aria-labelledby="import-preview-heading"
          className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs space-y-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 id="import-preview-heading" className="text-base font-semibold text-stone-900">
                Import preview
              </h3>
              <p className="mt-0.5 text-sm text-stone-600 tabular-nums">
                Parsed {preview.families.length} families and {parsedMemberCount} members.
              </p>
            </div>
            {!hasBlockingErrors ? (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                Ready to apply
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-3 py-1 text-xs font-semibold text-red-800">
                <AlertCircle className="h-4 w-4" aria-hidden="true" />
                {preview.errors.length} blocking error(s)
              </span>
            )}
          </div>

          {preview.errors.length > 0 && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-4">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-red-900">
                Errors (fix CSV before applying)
              </h4>
              <ul className="mt-2 space-y-1 text-sm text-red-900">
                {preview.errors.map((err, idx) => (
                  <li key={`${err.row}-${err.column ?? ''}-${idx}`}>
                    <span className="font-semibold">Row {err.row}</span>
                    {err.column ? ` (${err.column})` : ''}: {err.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {preview.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
              <h4 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-amber-900">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                Warnings ({preview.warnings.length})
              </h4>
              <ul className="mt-2 space-y-1 text-sm text-amber-900">
                {preview.warnings.map((warn, idx) => (
                  <li key={`${warn.row}-${warn.column ?? ''}-${idx}`}>
                    <span className="font-semibold">Row {warn.row}</span>
                    {warn.column ? ` (${warn.column})` : ''}: {warn.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {exceedsMemberLimit && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900"
            >
              Applying in <strong>{importMode}</strong> mode would result in {totalAfterAppend}{' '}
              guests, exceeding the {LIMITS.MEMBERS_PER_EVENT} member limit per event.
            </div>
          )}

          {preview.families.length > 0 && (
            <div className="max-h-72 overflow-auto rounded-xl border border-stone-200">
              <table className="min-w-full divide-y divide-stone-200 text-left text-xs">
                <thead className="sticky top-0 bg-stone-50 font-semibold text-stone-700">
                  <tr>
                    <th className="px-3 py-2">Family</th>
                    <th className="px-3 py-2">Member</th>
                    <th className="px-3 py-2">Age</th>
                    <th className="px-3 py-2">Uncertain</th>
                    <th className="px-3 py-2">Wheelchair</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100 bg-white">
                  {preview.families.flatMap((fam) =>
                    fam.members.map((mem) => (
                      <tr key={mem.id}>
                        <td className="px-3 py-2 font-medium text-stone-900">{fam.name}</td>
                        <td className="px-3 py-2 text-stone-800">{mem.name}</td>
                        <td className="px-3 py-2 tabular-nums text-stone-700">{mem.age}</td>
                        <td className="px-3 py-2 text-stone-700">
                          {mem.uncertain ? 'Yes' : 'No'}
                        </td>
                        <td className="px-3 py-2 text-stone-700">
                          {mem.wheelchair ? 'Yes' : 'No'}
                        </td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-4 border-t border-stone-200 pt-4">
            <fieldset className="flex flex-wrap items-center gap-4">
              <legend className="sr-only">How to apply imported families</legend>
              <label className="inline-flex items-center gap-2 text-sm font-medium text-stone-800">
                <input
                  type="radio"
                  name="import-mode"
                  value="append"
                  checked={importMode === 'append'}
                  onChange={() => setImportMode('append')}
                  className="h-4 w-4 text-burgundy-700"
                />
                <span>Append to existing guests</span>
              </label>
              <label className="inline-flex items-center gap-2 text-sm font-medium text-stone-800">
                <input
                  type="radio"
                  name="import-mode"
                  value="replace"
                  checked={importMode === 'replace'}
                  onChange={() => setImportMode('replace')}
                  className="h-4 w-4 text-burgundy-700"
                />
                <span>Replace existing guest list</span>
              </label>
            </fieldset>

            <button
              type="button"
              disabled={!canApply}
              onClick={handleApplyClick}
              className="rounded-xl bg-burgundy-700 px-5 py-2 text-sm font-semibold text-white hover:bg-burgundy-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Apply to draft
            </button>
          </div>
        </section>
      )}

      <Modal
        open={replaceConfirmOpen}
        onClose={() => setReplaceConfirmOpen(false)}
        title="Replace existing guest list?"
        description={`This replaces your current ${existingFamilyCount} families (${existingMemberCount} members) in the local draft with ${preview?.families.length ?? 0} imported families. Remember to click Save afterwards.`}
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setReplaceConfirmOpen(false)}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={commitApply}
            className="rounded-xl bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-700"
          >
            Replace draft guests
          </button>
        </div>
      </Modal>
    </div>
  );
}
