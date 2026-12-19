import type { RedesignErrorCode } from '../types/redesign';

export const REDESIGN_ERROR_MESSAGES: Record<RedesignErrorCode, string> = {
  phase_closed: 'Responses are locked for this phase of the event.',
  phase_published: 'Seating is already published. Use move or re-solve instead.',
  already_claimed: 'This name has already been filled. Log in with your PIN or report it.',
  not_claimed: 'This name has not been filled yet.',
  invalid_pin: 'Incorrect 4-digit PIN. Please try again.',
  pin_locked: 'Too many wrong PIN attempts. Please wait 15 minutes and try again.',
  guest_token_required: 'Your guest session expired. Please log in with your PIN.',
  already_in_cluster: 'Leave your current group before creating a new one.',
  member_of_other_cluster:
    'This person was already added to another group. Ask that group owner to remove them first.',
  cluster_full: 'This group has reached the maximum number of people.',
  cluster_closed: 'This group is closed to new members.',
  not_cluster_owner: 'Only the group creator can perform this action.',
  not_cluster_member: 'You are not a member of this group.',
  not_invitee: 'Only the invited guest can respond to this invite.',
  name_on_list: 'This name is already on the guest list. Claim it directly instead.',
  sponsor_limit_reached: 'You have reached the maximum number of plus-ones allowed.',
  not_published: 'Seating has not been published yet.',
  over_capacity: 'Invited and approved guests exceed available seats (excluding buffer).',
  validation_error: 'Please check the highlighted fields and try again.',
  conflict: 'Someone else updated this record. Refresh and try again.',
  not_found: 'We could not find what you requested.',
  unauthorized: 'Please sign in to continue.',
  forbidden: 'You do not have permission to do that.',
  limit_exceeded: 'Event limit reached.',
};

export function mapErrorCodeToMessage(code: string | undefined, fallback?: string): string {
  if (code && code in REDESIGN_ERROR_MESSAGES) {
    return REDESIGN_ERROR_MESSAGES[code as RedesignErrorCode];
  }
  return fallback || 'Something went wrong. Please try again.';
}

export class RedesignApiError extends Error {
  readonly status: number;
  readonly code: RedesignErrorCode | 'network_error' | 'unknown_error';
  readonly details: Record<string, unknown>;
  readonly userMessage: string;

  constructor(
    status: number,
    code: RedesignErrorCode | 'network_error' | 'unknown_error',
    message: string,
    details: Record<string, unknown> = {},
    overrideUserMessage?: string,
  ) {
    super(message);
    this.name = 'RedesignApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.userMessage = overrideUserMessage ?? mapErrorCodeToMessage(code, message);
  }
}

export function parseRedesignErrorResponse(status: number, body: unknown): RedesignApiError {
  if (
    body &&
    typeof body === 'object' &&
    'error' in body &&
    body.error &&
    typeof body.error === 'object'
  ) {
    const err = body.error as {
      code?: RedesignErrorCode;
      message?: string;
      details?: Record<string, unknown>;
    };
    const code = err.code ?? 'unknown_error';
    const message = err.message ?? `Request failed (${status})`;
    const details = err.details ?? {};
    const apiErr = new RedesignApiError(status, code, message, details);
    if (code === 'validation_error' && err.message) {
      const fields = Array.isArray(details.fields)
        ? (details.fields as Array<{ path?: string; message?: string }>)
        : [];
      const fieldMsg = fields.find((f) => f?.message)?.message;
      const specific =
        err.message === 'Request validation failed.' && fieldMsg ? fieldMsg : err.message;
      return new RedesignApiError(status, code, specific, details, specific);
    }
    return apiErr;
  }
  return new RedesignApiError(status, 'unknown_error', `Request failed with status ${status}`);
}

export function getFriendlyErrorMessage(err: unknown, fallback = 'Request failed.'): string {
  if (err instanceof RedesignApiError) return err.userMessage;
  if (err instanceof Error) return err.message || fallback;
  return fallback;
}
