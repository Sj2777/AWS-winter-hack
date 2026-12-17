import { http, HttpResponse } from 'msw';
import type {
  ApiSchemas,
  Blueprint,
  ErrorCode,
  Event,
} from '../api/client';
import { getAppConfig, LIMITS } from '../config/env';
import { generateId } from '../utils/ids';
import { computeReadiness } from '../utils/readiness';
import { parseGuestsCsvForPreview } from './csvParser';
import {
  buildPublicEventOverview,
  resolveGuestSeatAssignment,
} from './attendeeDb';
import { solveEventPlan } from './planSolver';
import { mockDb } from './db';

const UPLOAD_MOCK_URL = 'https://uploads.example.test/';

function errorJson(
  status: number,
  code: ErrorCode,
  message: string,
  details: Record<string, unknown> = {},
) {
  return HttpResponse.json({ error: { code, message, details } }, { status });
}

function nowIso(): string {
  return new Date().toISOString();
}

function fileToDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : '');
    reader.onerror = () => resolve('');
    reader.readAsDataURL(file);
  });
}

export function createHandlers(baseUrl = getAppConfig().apiBaseUrl) {
  const api = (path: string) => `${baseUrl}${path}`;

  return [
    http.get(api('/health'), () => {
      return HttpResponse.json({ status: 'ok' });
    }),

    http.get(api('/events'), () => {
      return HttpResponse.json(mockDb.listSummaries());
    }),

    http.post(api('/events'), async ({ request }) => {
      if (mockDb.events.size >= LIMITS.EVENTS_PER_USER) {
        return errorJson(409, 'limit_exceeded', `This user already has ${LIMITS.EVENTS_PER_USER} events.`, {
          limit: 'events_per_user',
          max: LIMITS.EVENTS_PER_USER,
          actual: mockDb.events.size + 1,
        });
      }

      const body = (await request.json()) as ApiSchemas['CreateEventRequest'];
      const name = body.name?.trim();
      if (!name || name.length > LIMITS.MAX_NAME_LENGTH) {
        return errorJson(422, 'validation_error', 'Request validation failed.', {
          fields: [{ path: 'name', message: `Name must be 1–${LIMITS.MAX_NAME_LENGTH} characters.` }],
        });
      }

      const timestamp = nowIso();
      const created: Event = {
        id: generateId('e'),
        name,
        date: body.date ?? null,
        revision: 0,
        createdAt: timestamp,
        updatedAt: timestamp,
        settings: {
          expectedGuests: null,
          defaultSeatsPerTable: 10,
        },
        tables: [],
        blueprint: null,
        families: [],
        constraints: [],
      };
      mockDb.events.set(created.id, created);
      return HttpResponse.json(created, { status: 201 });
    }),

    http.get(api('/events/:id'), ({ params }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      return HttpResponse.json(ev);
    }),

    http.patch(api('/events/:id'), async ({ params, request }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const body = (await request.json()) as ApiSchemas['UpdateEventRequest'];
      if (body.name !== undefined) {
        const trimmed = body.name.trim();
        if (!trimmed || trimmed.length > LIMITS.MAX_NAME_LENGTH) {
          return errorJson(422, 'validation_error', 'Request validation failed.', {
            fields: [{ path: 'name', message: `Name must be 1–${LIMITS.MAX_NAME_LENGTH} characters.` }],
          });
        }
        ev.name = trimmed;
      }
      if (body.date !== undefined) {
        ev.date = body.date;
      }
      ev.updatedAt = nowIso();
      mockDb.events.set(ev.id, ev);
      return HttpResponse.json(ev);
    }),

    http.delete(api('/events/:id'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      if (ev.blueprint) {
        mockDb.blueprintUrls.delete(ev.blueprint.key);
      }
      mockDb.events.delete(id);
      mockDb.latestPlans.delete(id);
      return new HttpResponse(null, { status: 204 });
    }),

    http.put(api('/events/:id/setup'), async ({ params, request }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const ifMatch = request.headers.get('If-Match');
      if (ifMatch === null) {
        return errorJson(428, 'precondition_required', 'If-Match is required.');
      }
      if (Number(ifMatch) !== ev.revision) {
        return errorJson(409, 'revision_conflict', 'The event changed elsewhere.', {
          currentRevision: ev.revision,
        });
      }

      const body = (await request.json()) as ApiSchemas['SaveSetupRequest'];
      if (body.tables.length > LIMITS.TABLES_PER_EVENT) {
        return errorJson(422, 'validation_error', 'Request validation failed.', {
          fields: [
            {
              path: 'tables',
              message: `At most ${LIMITS.TABLES_PER_EVENT} tables are allowed.`,
            },
          ],
        });
      }

      const updated: Event = {
        ...ev,
        settings: body.settings,
        tables: body.tables,
        revision: ev.revision + 1,
        updatedAt: nowIso(),
      };
      mockDb.events.set(updated.id, updated);
      return HttpResponse.json(updated);
    }),

    http.put(api('/events/:id/guests'), async ({ params, request }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const ifMatch = request.headers.get('If-Match');
      if (ifMatch === null) {
        return errorJson(428, 'precondition_required', 'If-Match is required.');
      }
      if (Number(ifMatch) !== ev.revision) {
        return errorJson(409, 'revision_conflict', 'The event changed elsewhere.', {
          currentRevision: ev.revision,
        });
      }

      const body = (await request.json()) as ApiSchemas['SaveGuestsRequest'];
      const totalMembers = body.families.reduce((sum, f) => sum + f.members.length, 0);
      if (totalMembers > LIMITS.MEMBERS_PER_EVENT) {
        return errorJson(409, 'limit_exceeded', `At most ${LIMITS.MEMBERS_PER_EVENT} members allowed.`, {
          limit: 'members_per_event',
          max: LIMITS.MEMBERS_PER_EVENT,
          actual: totalMembers,
        });
      }

      const updated: Event = {
        ...ev,
        families: body.families,
        constraints: body.constraints,
        revision: ev.revision + 1,
        updatedAt: nowIso(),
      };
      mockDb.events.set(updated.id, updated);
      return HttpResponse.json(updated);
    }),

    http.post(api('/events/:id/guests/import-preview'), async ({ params, request }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const body = (await request.json()) as ApiSchemas['ImportPreviewRequest'];
      const byteLength = new Blob([body.csv]).size;
      if (byteLength > LIMITS.MAX_CSV_BYTES) {
        return errorJson(413, 'payload_too_large', 'The CSV exceeds 1 MB.', {
          maxBytes: LIMITS.MAX_CSV_BYTES,
        });
      }

      return HttpResponse.json(parseGuestsCsvForPreview(body.csv));
    }),

    http.post(api('/events/:id/blueprint/upload'), async ({ params, request }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const body = (await request.json()) as ApiSchemas['BlueprintUploadRequest'];
      if (body.sizeBytes > LIMITS.MAX_BLUEPRINT_BYTES) {
        return errorJson(413, 'payload_too_large', 'Blueprint exceeds 5 MB.', {
          maxBytes: LIMITS.MAX_BLUEPRINT_BYTES,
        });
      }

      const sanitized = body.filename.replace(/[^a-zA-Z0-9._-]/g, '_') || 'blueprint.png';
      const key = `blueprints/${id}/${generateId('t', 6)}_${sanitized}`;
      return HttpResponse.json({
        url: UPLOAD_MOCK_URL,
        fields: {
          key,
          policy: 'mock-policy',
          'X-Amz-Signature': 'mock-signature',
        },
        key,
      });
    }),

    http.post(UPLOAD_MOCK_URL, async ({ request }) => {
      const formData = await request.formData();
      const key = String(formData.get('key') ?? '');
      const file = formData.get('file');
      if (key && file instanceof Blob) {
        const dataUrl = await fileToDataUrl(file);
        if (dataUrl) {
          mockDb.blueprintUrls.set(key, dataUrl);
        }
      }
      return new HttpResponse(null, { status: 204 });
    }),

    http.put(api('/events/:id/blueprint'), async ({ params, request }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const body = (await request.json()) as Blueprint;
      if (!body.key.startsWith(`blueprints/${id}/`)) {
        return errorJson(422, 'validation_error', 'Request validation failed.', {
          fields: [{ path: 'key', message: 'Blueprint key does not match this event.' }],
        });
      }

      const updated: Event = {
        ...ev,
        blueprint: body,
        updatedAt: nowIso(),
      };
      mockDb.events.set(id, updated);
      return HttpResponse.json(updated);
    }),

    http.get(api('/events/:id/blueprint'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev || !ev.blueprint) {
        return errorJson(404, 'not_found', 'Blueprint not found.');
      }
      const url =
        mockDb.blueprintUrls.get(ev.blueprint.key) ??
        'https://files.example.test/blueprints/placeholder.png';
      return HttpResponse.json({ url });
    }),

    http.delete(api('/events/:id/blueprint'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      if (ev.blueprint) {
        mockDb.blueprintUrls.delete(ev.blueprint.key);
      }
      mockDb.events.set(id, {
        ...ev,
        blueprint: null,
        updatedAt: nowIso(),
      });
      return new HttpResponse(null, { status: 204 });
    }),

    http.get(api('/events/:id/readiness'), ({ params }) => {
      const ev = mockDb.events.get(String(params.id));
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      return HttpResponse.json(computeReadiness(ev));
    }),

    http.post(api('/events/:id/plans'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      const previous = mockDb.latestPlans.get(id);
      const nextVersion = previous ? previous.version + 1 : 1;
      const plan = solveEventPlan(ev, nextVersion);
      mockDb.latestPlans.set(id, plan);
      return HttpResponse.json(plan);
    }),

    http.get(api('/events/:id/plans/latest'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      const saved = mockDb.latestPlans.get(id) ?? null;
      const plan = saved
        ? { ...saved, stale: saved.basedOnRevision !== ev.revision }
        : null;
      return HttpResponse.json({ plan });
    }),

    http.get(api('/public/events/:id'), ({ params }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');
      return HttpResponse.json(buildPublicEventOverview(ev));
    }),

    http.get(api('/public/events/:id/seat'), ({ params, request }) => {
      const id = String(params.id);
      const ev = mockDb.events.get(id);
      if (!ev) return errorJson(404, 'not_found', 'Event not found.');

      const url = new URL(request.url);
      const memberId = url.searchParams.get('memberId') ?? '';
      const hallId = url.searchParams.get('hallId') ?? 'hall_wedding';
      const assignment = resolveGuestSeatAssignment(ev, memberId, hallId);
      if (!assignment) {
        return errorJson(404, 'not_found', 'Guest assignment not found.');
      }
      return HttpResponse.json(assignment);
    }),
  ];
}

export const handlers = createHandlers();
