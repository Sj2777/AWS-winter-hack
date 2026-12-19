import createClient, { type Middleware } from 'openapi-fetch';
import type { components, paths } from './schema';
import { getAppConfig } from '../config/env';
import type {
  ClusterWithMembers,
  Dispute,
  EventPhase,
  ExtendedEventSettings,
  FamilySide,
  Guest,
  MovePlanResponse,
  PhaseAction,
  QueueDecideResponse,
  QueueGroup,
  RedesignConstraint,
  ResponsesSummary,
} from '../types/redesign';
import { parseRedesignErrorResponse, RedesignApiError } from './errorMapping';

export type ApiSchemas = components['schemas'];
export type Event = ApiSchemas['Event'];
export type EventSummary = ApiSchemas['EventSummary'];
export type Table = ApiSchemas['Table'];
export type Settings = ApiSchemas['Settings'];
export type Family = ApiSchemas['Family'];
export type Member = ApiSchemas['Member'];
export type Constraint = ApiSchemas['Constraint'];
export type Blueprint = ApiSchemas['Blueprint'];
export type BlueprintUploadResponse = ApiSchemas['BlueprintUploadResponse'];
export type BlueprintUrlResponse = ApiSchemas['BlueprintUrlResponse'];
export type ImportPreviewResponse = ApiSchemas['ImportPreviewResponse'];
export type ImportIssue = ApiSchemas['ImportIssue'];
export type Readiness = ApiSchemas['Readiness'];
export type Plan = ApiSchemas['Plan'];
export type LatestPlanResponse = ApiSchemas['LatestPlanResponse'];
export type ErrorResponse = ApiSchemas['ErrorResponse'];
export type ErrorCode = ErrorResponse['error']['code'];

export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode | 'network_error' | 'unknown_error';
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: ErrorCode | 'network_error' | 'unknown_error',
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get currentRevision(): number | undefined {
    const rev = this.details.currentRevision;
    return typeof rev === 'number' ? rev : undefined;
  }
}

export interface ApiClientDeps {
  getAccessToken: () => string | null | Promise<string | null>;
  onUnauthorized?: () => void;
}

let deps: ApiClientDeps = {
  getAccessToken: () => null,
};

export function configureApiClient(nextDeps: ApiClientDeps): void {
  deps = nextDeps;
}

function parseApiError(status: number, errorBody: unknown): ApiError {
  if (
    errorBody &&
    typeof errorBody === 'object' &&
    'error' in errorBody &&
    errorBody.error &&
    typeof errorBody.error === 'object'
  ) {
    const err = errorBody.error as {
      code?: ErrorCode;
      message?: string;
      details?: Record<string, unknown>;
    };
    return new ApiError(
      status,
      err.code ?? 'unknown_error',
      err.message ?? `Request failed (${status})`,
      err.details ?? {},
    );
  }
  return new ApiError(status, 'unknown_error', `Request failed with status ${status}`);
}

export function createApiClient(baseUrl = getAppConfig().apiBaseUrl) {
  const client = createClient<paths>({
    baseUrl,
    fetch: (input: Request) => globalThis.fetch(input),
  });

  const authMiddleware: Middleware = {
    async onRequest({ request }) {
      if (getAppConfig().useLocalApi) {
        request.headers.set('X-Dev-User', 'planner@shaadiseating.test');
      }
      const token = await deps.getAccessToken();
      if (token) {
        request.headers.set('Authorization', `Bearer ${token}`);
      }
      return request;
    },
    async onResponse({ response }) {
      if (response.status === 401) {
        deps.onUnauthorized?.();
      }
      return response;
    },
  };

  client.use(authMiddleware);
  return client;
}

export const apiClient = createApiClient();

function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw parseApiError(result.response.status, result.error);
  }
  return result.data as T;
}

export const api = {
  async listEvents(): Promise<EventSummary[]> {
    const res = await apiClient.GET('/events');
    return unwrap(res);
  },

  async createEvent(body: ApiSchemas['CreateEventRequest']): Promise<Event> {
    const res = await apiClient.POST('/events', { body });
    return unwrap(res);
  },

  async getEvent(id: string): Promise<Event> {
    const res = await apiClient.GET('/events/{id}', {
      params: { path: { id } },
    });
    return unwrap(res);
  },

  async updateEvent(id: string, body: ApiSchemas['UpdateEventRequest']): Promise<Event> {
    const res = await apiClient.PATCH('/events/{id}', {
      params: { path: { id } },
      body,
    });
    return unwrap(res);
  },

  async deleteEvent(id: string): Promise<void> {
    const res = await apiClient.DELETE('/events/{id}', {
      params: { path: { id } },
    });
    if (!res.response.ok) {
      throw parseApiError(res.response.status, res.error);
    }
  },

  async saveSetup(
    id: string,
    revision: number,
    body: ApiSchemas['SaveSetupRequest'],
  ): Promise<Event> {
    const res = await apiClient.PUT('/events/{id}/setup', {
      params: {
        path: { id },
        header: { 'If-Match': String(revision) },
      },
      body,
    });
    return unwrap(res);
  },

  async saveGuests(
    id: string,
    revision: number,
    body: ApiSchemas['SaveGuestsRequest'],
  ): Promise<Event> {
    const res = await apiClient.PUT('/events/{id}/guests', {
      params: {
        path: { id },
        header: { 'If-Match': String(revision) },
      },
      body,
    });
    return unwrap(res);
  },

  async previewGuestImport(id: string, csv: string): Promise<ImportPreviewResponse> {
    const res = await apiClient.POST('/events/{id}/guests/import-preview', {
      params: { path: { id } },
      body: { csv },
    });
    const preview = unwrap(res);
    // Older servers and the existing CSV editor still use family-shaped previews.
    if ('families' in preview) return preview as ImportPreviewResponse;
    return {
      families: preview.guests.map((guest) => ({
        id: `f_${guest.id.slice(2)}`,
        name: guest.name,
        members: [
          {
            id: `m_${guest.id.slice(2)}`,
            name: guest.name,
            age: guest.age,
            uncertain: guest.status === 'pending',
            wheelchair: guest.wheelchair,
          },
        ],
      })),
      errors: preview.errors,
      warnings: preview.warnings,
    };
  },

  async createBlueprintUpload(
    id: string,
    body: ApiSchemas['BlueprintUploadRequest'],
  ): Promise<BlueprintUploadResponse> {
    const res = await apiClient.POST('/events/{id}/blueprint/upload', {
      params: { path: { id } },
      body,
    });
    return unwrap(res);
  },

  async attachBlueprint(id: string, body: Blueprint): Promise<Event> {
    const res = await apiClient.PUT('/events/{id}/blueprint', {
      params: { path: { id } },
      body,
    });
    return unwrap(res);
  },

  async getBlueprintUrl(id: string): Promise<BlueprintUrlResponse> {
    const res = await apiClient.GET('/events/{id}/blueprint', {
      params: { path: { id } },
    });
    return unwrap(res);
  },

  async deleteBlueprint(id: string): Promise<void> {
    const res = await apiClient.DELETE('/events/{id}/blueprint', {
      params: { path: { id } },
    });
    if (!res.response.ok) {
      throw parseApiError(res.response.status, res.error);
    }
  },

  async getReadiness(id: string): Promise<Readiness> {
    const res = await apiClient.GET('/events/{id}/readiness', {
      params: { path: { id } },
    });
    return unwrap(res);
  },

  async generatePlan(id: string): Promise<Plan> {
    const res = await apiClient.POST('/events/{id}/plans', {
      params: { path: { id } },
    });
    const payload = (res as { data?: Plan }).data;
    if (!res.response.ok || !payload) {
      throw parseApiError(res.response.status, res.error);
    }
    return payload;
  },

  async getLatestPlan(id: string): Promise<LatestPlanResponse> {
    const res = await apiClient.GET('/events/{id}/plans/latest', {
      params: { path: { id } },
    });
    return unwrap(res);
  },
};

export function uploadToPresignedPost(
  upload: BlueprintUploadResponse,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    Object.entries(upload.fields).forEach(([key, val]) => {
      formData.append(key, val);
    });
    formData.append('file', file);

    const xhr = new XMLHttpRequest();
    xhr.open('POST', upload.url, true);

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(100);
        resolve();
      } else if (xhr.status === 400) {
        reject(
          new Error(
            'Upload rejected by storage (file exceeds 5 MB or upload link expired). Please try again.',
          ),
        );
      } else if (xhr.status === 403) {
        reject(
          new Error(
            'Upload rejected by storage (unsupported file type or expired upload signature).',
          ),
        );
      } else {
        reject(new Error(`Upload failed with status ${xhr.status}`));
      }
    };

    xhr.onerror = () => {
      reject(new Error('Network error while uploading blueprint.'));
    };

    xhr.send(formData);
  });
}

async function organiserRequest<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
    body?: unknown;
    headers?: Record<string, string>;
  } = {},
): Promise<T> {
  const { method = 'GET', body, headers: extraHeaders = {} } = options;
  const headers: Record<string, string> = { ...extraHeaders };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const token = await deps.getAccessToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${getAppConfig().apiBaseUrl}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new RedesignApiError(0, 'network_error', 'Network error. Please check your connection.');
  }

  if (response.status === 401) {
    deps.onUnauthorized?.();
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    throw parseRedesignErrorResponse(response.status, payload);
  }
  return payload as T;
}

export const redesignOrganiserApi = {
  updateSetup(
    eventId: string,
    body: { settings: ExtendedEventSettings; tables: Table[] },
    ifMatchRevision: number,
  ): Promise<Event> {
    return organiserRequest<Event>(`/events/${encodeURIComponent(eventId)}/setup`, {
      method: 'PUT',
      headers: { 'If-Match': String(ifMatchRevision) },
      body,
    });
  },

  transitionPhase(
    eventId: string,
    body: { action: PhaseAction; deadline?: string },
  ): Promise<{ phase: EventPhase; settings: ExtendedEventSettings }> {
    return organiserRequest<{ phase: EventPhase; settings: ExtendedEventSettings }>(
      `/events/${encodeURIComponent(eventId)}/phase`,
      { method: 'POST', body },
    );
  },

  async importPreview(
    eventId: string,
    csv: string,
  ): Promise<{ rows: Array<{ name: string; age: number }>; warnings: string[] }> {
    const res = await organiserRequest<{
      rows: Array<{ name: string; age: number }>;
      warnings?: Array<string | { message: string }>;
    }>(`/events/${encodeURIComponent(eventId)}/guests/import-preview`, {
      method: 'POST',
      body: { csv },
    });
    return {
      rows: Array.isArray(res.rows) ? res.rows : [],
      warnings: Array.isArray(res.warnings)
        ? res.warnings.map((w) => (typeof w === 'string' ? w : w.message))
        : [],
    };
  },

  importGuests(
    eventId: string,
    csv: string,
    replace = true,
  ): Promise<{ imported: number }> {
    return organiserRequest(`/events/${encodeURIComponent(eventId)}/guests/import`, {
      method: 'POST',
      body: { csv, replace },
    });
  },

  listGuests(eventId: string): Promise<Guest[]> {
    return organiserRequest<Guest[]>(`/events/${encodeURIComponent(eventId)}/guests`);
  },

  createGuest(
    eventId: string,
    body: {
      name: string;
      age: number;
      familySide?: FamilySide | null;
      vipTier?: number;
      wheelchair?: boolean;
    },
  ): Promise<Guest> {
    return organiserRequest<Guest>(`/events/${encodeURIComponent(eventId)}/guests`, {
      method: 'POST',
      body,
    });
  },

  patchGuest(
    eventId: string,
    guestId: string,
    body: Partial<{
      name: string;
      age: number;
      familySide: FamilySide | null;
      vipTier: number;
      wheelchair: boolean;
    }>,
  ): Promise<Guest> {
    return organiserRequest<Guest>(
      `/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestId)}`,
      { method: 'PATCH', body },
    );
  },

  deleteGuest(eventId: string, guestId: string): Promise<void> {
    return organiserRequest<void>(
      `/events/${encodeURIComponent(eventId)}/guests/${encodeURIComponent(guestId)}`,
      { method: 'DELETE' },
    );
  },

  getResponses(eventId: string): Promise<ResponsesSummary> {
    return organiserRequest<ResponsesSummary>(`/events/${encodeURIComponent(eventId)}/responses`);
  },

  listDisputes(eventId: string): Promise<Dispute[]> {
    return organiserRequest<Dispute[]>(`/events/${encodeURIComponent(eventId)}/disputes`);
  },

  resolveDispute(
    eventId: string,
    disputeId: string,
    winner: 'incumbent' | 'claimant',
  ): Promise<Dispute> {
    return organiserRequest<Dispute>(
      `/events/${encodeURIComponent(eventId)}/disputes/${encodeURIComponent(disputeId)}/resolve`,
      { method: 'POST', body: { winner } },
    );
  },

  getQueue(eventId: string): Promise<QueueGroup[]> {
    return organiserRequest<QueueGroup[]>(`/events/${encodeURIComponent(eventId)}/queue`);
  },

  decideQueue(
    eventId: string,
    guestIds: string[],
    decision: 'approve' | 'reject',
  ): Promise<QueueDecideResponse> {
    return organiserRequest<QueueDecideResponse>(`/events/${encodeURIComponent(eventId)}/queue/decide`, {
      method: 'POST',
      body: { guestIds, decision },
    });
  },

  listClusters(eventId: string): Promise<ClusterWithMembers[]> {
    return organiserRequest<ClusterWithMembers[]>(`/events/${encodeURIComponent(eventId)}/clusters`);
  },

  patchCluster(
    eventId: string,
    clusterId: string,
    body: { closed?: boolean; pinnedTableId?: string | null },
  ): Promise<ClusterWithMembers> {
    return organiserRequest<ClusterWithMembers>(
      `/events/${encodeURIComponent(eventId)}/clusters/${encodeURIComponent(clusterId)}`,
      { method: 'PATCH', body },
    );
  },

  replaceConstraints(
    eventId: string,
    constraints: RedesignConstraint[],
  ): Promise<RedesignConstraint[]> {
    return organiserRequest<RedesignConstraint[]>(
      `/events/${encodeURIComponent(eventId)}/constraints`,
      { method: 'PUT', body: { constraints } },
    );
  },

  resolvePlan(
    eventId: string,
    body: { release?: string[]; pinAll?: boolean },
  ): Promise<Plan> {
    return organiserRequest<Plan>(`/events/${encodeURIComponent(eventId)}/plans/resolve`, {
      method: 'POST',
      body,
    });
  },

  movePlanGuest(
    eventId: string,
    body: { guestId: string; tableId: string },
  ): Promise<MovePlanResponse> {
    return organiserRequest<MovePlanResponse>(`/events/${encodeURIComponent(eventId)}/plan/move`, {
      method: 'POST',
      body,
    });
  },

  publishPlan(eventId: string): Promise<Plan> {
    return organiserRequest<Plan>(`/events/${encodeURIComponent(eventId)}/publish`, {
      method: 'POST',
    });
  },
};
