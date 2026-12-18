import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  ImagePlus,
  Loader2,
  MapPin,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import {
  api,
  ApiError,
  uploadToPresignedPost,
  type Blueprint,
  type Event,
  type Table,
} from '../../api/client';
import { Modal } from '../ui/Modal';
import { useToast } from '../ui/toastContext';
import { LIMITS, TAG_LABELS } from '../../config/env';
import { TableArtwork, weddingTablePosition, WEDDING_HALL_IMAGE } from '../plan/VenueFloorPlan';

interface BlueprintSectionProps {
  eventId: string;
  blueprint: Blueprint | null;
  tables: Table[];
  onChangeTablePosition: (tableId: string, position: { x: number; y: number } | undefined) => void;
}

function clamp01(n: number): number {
  return Math.max(0, Math.min(1, Math.round(n * 1000) / 1000));
}

function getMarkerColors(tags: Table['tags']): string {
  const isWarm = tags.includes('warm');
  const isAcc = tags.includes('accessible');
  if (isWarm && isAcc) {
    return 'bg-burgundy-700 text-white ring-2 ring-amber-300 border-sky-300';
  }
  if (isWarm) {
    return 'bg-amber-600 text-white border-amber-200';
  }
  if (isAcc) {
    return 'bg-sky-700 text-white border-sky-200';
  }
  return 'bg-stone-800 text-white border-white';
}

export function BlueprintSection({
  eventId,
  blueprint,
  tables,
  onChangeTablePosition,
}: BlueprintSectionProps) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);

  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState(false);
  const [removeConfirmOpen, setRemoveConfirmOpen] = useState(false);
  const [draggingTableId, setDraggingTableId] = useState<string | null>(null);
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const didDragMoveRef = useRef(false);

  const blueprintUrlQuery = useQuery({
    queryKey: ['blueprintUrl', eventId, blueprint?.key],
    queryFn: () => api.getBlueprintUrl(eventId),
    enabled: Boolean(blueprint),
    staleTime: 4 * 60 * 1000,
    retry: (failureCount, err) => {
      if (err instanceof ApiError && err.status === 404) return false;
      return failureCount < 2;
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      setUploadError(null);
      setUploadProgress(0);
      const contentType = file.type as Blueprint['contentType'];
      const presigned = await api.createBlueprintUpload(eventId, {
        filename: file.name,
        contentType,
        sizeBytes: file.size,
      });
      await uploadToPresignedPost(presigned, file, (pct) => setUploadProgress(pct));
      const updatedEvent = await api.attachBlueprint(eventId, {
        key: presigned.key,
        filename: file.name,
        contentType,
      });
      return updatedEvent;
    },
    onSuccess: (updatedEvent) => {
      setUploadProgress(null);
      queryClient.setQueryData(['event', eventId], updatedEvent);
      void queryClient.invalidateQueries({ queryKey: ['blueprintUrl', eventId] });
      showToast({ title: 'Blueprint uploaded', variant: 'success' });
    },
    onError: (err) => {
      setUploadProgress(null);
      const msg =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Could not upload blueprint.';
      setUploadError(msg);
      showToast({ title: 'Blueprint upload failed', description: msg, variant: 'error' });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteBlueprint(eventId),
    onSuccess: () => {
      setRemoveConfirmOpen(false);
      queryClient.setQueryData<Event>(['event', eventId], (prev) =>
        prev ? { ...prev, blueprint: null } : prev,
      );
      void queryClient.invalidateQueries({ queryKey: ['event', eventId] });
      void queryClient.removeQueries({ queryKey: ['blueprintUrl', eventId] });
      showToast({ title: 'Blueprint removed', variant: 'info' });
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : 'Could not remove blueprint.';
      showToast({ title: 'Could not remove blueprint', description: msg, variant: 'error' });
    },
  });

  const handleSelectedFile = useCallback(
    (file: File | undefined | null) => {
      if (!file) return;
      setUploadError(null);

      if (
        !LIMITS.ALLOWED_BLUEPRINT_TYPES.includes(
          file.type as (typeof LIMITS.ALLOWED_BLUEPRINT_TYPES)[number],
        )
      ) {
        setUploadError('Please choose a PNG, JPEG, or WebP image.');
        return;
      }

      if (file.size <= 0) {
        setUploadError('Blueprint image cannot be empty.');
        return;
      }

      if (file.size > LIMITS.MAX_BLUEPRINT_BYTES) {
        setUploadError('Blueprint image must be 5 MB or smaller.');
        return;
      }

      uploadMutation.mutate(file);
    },
    [uploadMutation],
  );

  const getNormalizedCoords = useCallback((clientX: number, clientY: number) => {
    const container = canvasRef.current;
    if (!container) return null;
    const rect = container.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    return {
      x: clamp01((clientX - rect.left) / rect.width),
      y: clamp01((clientY - rect.top) / rect.height),
    };
  }, []);

  useEffect(() => {
    if (!draggingTableId) return;

    const handlePointerMove = (e: PointerEvent) => {
      didDragMoveRef.current = true;
      const coords = getNormalizedCoords(e.clientX, e.clientY);
      if (coords) {
        onChangeTablePosition(draggingTableId, coords);
      }
    };

    const handlePointerUp = () => {
      setDraggingTableId(null);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
    };
  }, [draggingTableId, getNormalizedCoords, onChangeTablePosition]);

  const placedTables = tables
    .map((table, index) => ({ table, number: index + 1 }))
    .filter(({ table }) => Boolean(table.position));
  const nextUnplaced = tables.find((t) => !t.position);

  const handleCanvasClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (didDragMoveRef.current) {
      didDragMoveRef.current = false;
      return;
    }
    if (!nextUnplaced) return;
    const coords = getNormalizedCoords(e.clientX, e.clientY);
    if (!coords) return;
    onChangeTablePosition(nextUnplaced.id, coords);
    setSelectedTableId(nextUnplaced.id);
  };

  return (
    <section
      aria-labelledby="blueprint-heading"
      className="rounded-2xl border border-stone-200 bg-white p-6 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 id="blueprint-heading" className="text-base font-semibold text-stone-900">
            Hall blueprint <span className="font-normal text-stone-500">(optional)</span>
          </h2>
          <p className="mt-1 text-sm text-stone-600">
            Upload a floor-plan image (PNG, JPEG, or WebP, up to 5 MB) to preview the hall and
            optionally place numbered table markers.
          </p>
        </div>

        {blueprint && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={uploadMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-stone-700 hover:bg-stone-50"
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Replace image</span>
            </button>
            <button
              type="button"
              onClick={() => setRemoveConfirmOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Remove</span>
            </button>
          </div>
        )}
      </div>

      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="sr-only"
        aria-label="Upload hall blueprint image"
        onChange={(e) => {
          handleSelectedFile(e.target.files?.[0]);
          e.target.value = '';
        }}
      />

      {uploadError && (
        <div
          role="alert"
          className="mt-4 flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800"
        >
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{uploadError}</span>
        </div>
      )}

      {uploadProgress !== null && (
        <div className="mt-4 rounded-xl border border-stone-200 bg-ivory p-4">
          <div className="flex items-center justify-between text-xs font-medium text-stone-700">
            <span className="flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin text-burgundy-700" aria-hidden="true" />
              Uploading blueprint…
            </span>
            <span className="tabular-nums">{uploadProgress}%</span>
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-stone-200">
            <div
              className="h-full rounded-full bg-burgundy-700 transition-all"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        </div>
      )}

      {!blueprint ? (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDraggingFile(true);
          }}
          onDragLeave={() => setIsDraggingFile(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDraggingFile(false);
            handleSelectedFile(e.dataTransfer.files?.[0]);
          }}
          className={`mt-4 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition ${
            isDraggingFile
              ? 'border-burgundy-600 bg-burgundy-50/60'
              : 'border-stone-300 bg-ivory/70 hover:border-stone-400'
          }`}
        >
          <ImagePlus className="h-8 w-8 text-stone-400" aria-hidden="true" />
          <p className="mt-3 text-sm font-medium text-stone-800">
            Drag and drop a hall blueprint here, or browse from your device
          </p>
          <p className="mt-1 text-xs text-stone-500">PNG, JPEG, or WebP · Max 5 MB</p>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={uploadMutation.isPending}
            className="mt-4 inline-flex items-center gap-2 rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-medium text-stone-800 shadow-xs hover:bg-stone-50"
          >
            <Upload className="h-4 w-4" aria-hidden="true" />
            <span>Choose image</span>
          </button>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-ivory px-3.5 py-2.5 text-xs text-stone-700">
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-burgundy-700" aria-hidden="true" />
              <span>
                <strong>{blueprint.filename}</strong> ·{' '}
                {placedTables.length} of {tables.length} tables placed
                {nextUnplaced
                  ? ` — click anywhere on the blueprint to drop ${nextUnplaced.label}.`
                  : tables.length > 0
                    ? ' — all tables placed! Drag markers to adjust.'
                    : ''}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-3 w-3 rounded-full bg-amber-600" aria-hidden="true" />
                {TAG_LABELS.warm}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-3 w-3 rounded-full bg-sky-700" aria-hidden="true" />
                {TAG_LABELS.accessible}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-3 w-3 rounded-full bg-stone-800" aria-hidden="true" />
                Standard
              </span>
            </div>
          </div>

          {blueprintUrlQuery.isLoading ? (
            <div className="flex h-64 items-center justify-center rounded-2xl border border-stone-200 bg-stone-50 text-sm text-stone-600">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
              Loading blueprint preview…
            </div>
          ) : blueprintUrlQuery.isError ? (
            <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center text-sm text-red-800">
              Could not load blueprint preview. Try refreshing the page.
            </div>
          ) : blueprintUrlQuery.data?.url ? (
            <div
              ref={canvasRef}
              onClick={handleCanvasClick}
              role="application"
              aria-label="Interactive hall blueprint for placing table markers"
              className="relative overflow-hidden rounded-2xl border border-stone-300 bg-stone-100 select-none"
              style={{ cursor: nextUnplaced ? 'crosshair' : 'default' }}
            >
              <img
                src={blueprintUrlQuery.data.url}
                alt={`Hall blueprint: ${blueprint.filename}`}
                className="block h-auto w-full object-contain pointer-events-none"
                draggable={false}
              />

              {placedTables.map(({ table, number }) => {
                if (!table.position) return null;
                const isSelected = selectedTableId === table.id;
                return (
                  <div
                    key={table.id}
                    style={{
                      left: `${table.position.x * 100}%`,
                      top: `${table.position.y * 100}%`,
                    }}
                    className="absolute -translate-x-1/2 -translate-y-1/2"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedTableId(table.id);
                    }}
                  >
                    <div className="group relative flex items-center">
                      <button
                        type="button"
                        onPointerDown={(e) => {
                          e.stopPropagation();
                          didDragMoveRef.current = false;
                          setSelectedTableId(table.id);
                          setDraggingTableId(table.id);
                        }}
                        aria-label={`${table.label} marker (${table.seats} seats)`}
                        title={`${table.label} (${table.seats} seats) — drag to move`}
                        className={`flex h-8 w-8 cursor-grab items-center justify-center rounded-full border-2 text-xs font-bold shadow-md transition active:cursor-grabbing ${getMarkerColors(
                          table.tags,
                        )} ${isSelected ? 'scale-110 ring-2 ring-burgundy-700 ring-offset-1' : ''}`}
                      >
                        {number}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onChangeTablePosition(table.id, undefined);
                          if (selectedTableId === table.id) setSelectedTableId(null);
                        }}
                        aria-label={`Unplace ${table.label} from blueprint`}
                        title={`Remove ${table.label} marker`}
                        className="ml-0.5 flex h-5 w-5 items-center justify-center rounded-full border border-stone-300 bg-white text-stone-700 shadow-xs transition hover:bg-red-50 hover:text-red-700"
                      >
                        <X className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      )}

      {!blueprint && (
        <div className="mt-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-stone-900">Wedding hall layout</h3>
              <p className="text-xs text-stone-600">Stage, side rooms and a central entrance. Drag tables to adjust their positions.</p>
            </div>
            <button type="button" disabled={tables.length === 0}
              onClick={() => tables.forEach((table, index) => onChangeTablePosition(table.id, weddingTablePosition(index, tables.length)))}
              className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm font-medium text-stone-800 hover:bg-stone-50 disabled:opacity-50">
              Arrange tables in hall
            </button>
          </div>
          <div ref={canvasRef} className="relative overflow-hidden rounded-xl border border-stone-300">
            <img src={WEDDING_HALL_IMAGE} alt="Wedding hall floor plan" className="block h-auto w-full" />
            {tables.map((table, index) => {
              const pos = table.position ?? weddingTablePosition(index, tables.length);
              return (
                <button key={table.id} type="button" title={`${table.label} — drag to move`}
                  aria-label={`${table.label} marker`}
                  onPointerDown={() => { didDragMoveRef.current = false; setDraggingTableId(table.id); }}
                  style={{ left: `${pos.x * 100}%`, top: `${pos.y * 100}%`, width: `${Math.min(6, 24 / Math.max(4, Math.ceil(tables.length / 6)))}%`, touchAction: 'none' }}
                  className="absolute aspect-square -translate-x-1/2 -translate-y-1/2 cursor-grab rounded-full active:cursor-grabbing">
                  <TableArtwork label={String(index + 1)} selected={draggingTableId === table.id} tags={table.tags} />
                </button>
              );
            })}
          </div>
          <p className="text-xs text-stone-600">Save setup to keep table positions. Arrange tables in hall resets all positions to the reference layout.</p>
        </div>
      )}

      <Modal
        open={removeConfirmOpen}
        onClose={() => setRemoveConfirmOpen(false)}
        title="Remove hall blueprint?"
        description="This deletes the uploaded blueprint image. Your table list and seat counts will stay intact."
      >
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setRemoveConfirmOpen(false)}
            className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-medium text-stone-700 hover:bg-stone-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleteMutation.isPending}
            onClick={() => deleteMutation.mutate()}
            className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-60"
          >
            {deleteMutation.isPending && (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            )}
            <span>Remove blueprint</span>
          </button>
        </div>
      </Modal>
    </section>
  );
}
