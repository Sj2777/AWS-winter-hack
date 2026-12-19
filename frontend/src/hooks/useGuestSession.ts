import { useCallback, useEffect, useState } from 'react';
import { redesignGuestApi } from '../api/attendeeApi';
import { RedesignApiError } from '../api/errorMapping';

const STORAGE_PREFIX = 'shaadi.guestToken.';

export function getGuestTokenStorageKey(eventId: string): string {
  return `${STORAGE_PREFIX}${eventId}`;
}

export function readStoredGuestToken(eventId: string): string | null {
  if (!eventId) return null;
  try {
    return window.localStorage.getItem(getGuestTokenStorageKey(eventId));
  } catch {
    return null;
  }
}

export function writeStoredGuestToken(eventId: string, token: string): void {
  if (!eventId) return;
  try {
    window.localStorage.setItem(getGuestTokenStorageKey(eventId), token);
  } catch {
    // Ignore storage quota/security errors; in-memory state still works for the tab.
  }
}

export function clearStoredGuestToken(eventId: string): void {
  if (!eventId) return;
  try {
    window.localStorage.removeItem(getGuestTokenStorageKey(eventId));
  } catch {
    // Ignore storage errors.
  }
}

export interface UseGuestSessionResult {
  token: string | null;
  isAuthenticated: boolean;
  saveToken: (nextToken: string) => void;
  login: (guestId: string, pin: string) => Promise<string>;
  logout: () => void;
  handleAuthError: (err: unknown) => boolean;
}

export function useGuestSession(
  eventId: string,
  onRequireLogin?: () => void,
): UseGuestSessionResult {
  const [token, setToken] = useState<string | null>(() => readStoredGuestToken(eventId));

  useEffect(() => {
    setToken(readStoredGuestToken(eventId));
  }, [eventId]);

  const saveToken = useCallback(
    (nextToken: string) => {
      writeStoredGuestToken(eventId, nextToken);
      setToken(nextToken);
    },
    [eventId],
  );

  const logout = useCallback(() => {
    clearStoredGuestToken(eventId);
    setToken(null);
  }, [eventId]);

  const login = useCallback(
    async (guestId: string, pin: string) => {
      const res = await redesignGuestApi.loginWithPin(eventId, guestId, pin);
      saveToken(res.guestToken);
      return res.guestToken;
    },
    [eventId, saveToken],
  );

  const handleAuthError = useCallback(
    (err: unknown): boolean => {
      if (
        err instanceof RedesignApiError &&
        (err.status === 401 || err.code === 'guest_token_required')
      ) {
        logout();
        onRequireLogin?.();
        return true;
      }
      return false;
    },
    [logout, onRequireLogin],
  );

  return {
    token,
    isAuthenticated: Boolean(token),
    saveToken,
    login,
    logout,
    handleAuthError,
  };
}
