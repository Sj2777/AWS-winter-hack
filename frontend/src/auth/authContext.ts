import { createContext, useContext } from 'react';
import type { AuthMode } from '../config/env';

const RETURN_TO_KEY = 'sss_auth_return_to';

export interface AppAuthState {
  mode: AuthMode;
  isLoading: boolean;
  isSigningOut: boolean;
  isAuthenticated: boolean;
  userEmail: string | null;
  accessToken: string | null;
  error: string | null;
  signIn: (returnTo?: string) => Promise<void>;
  signOut: () => Promise<void>;
}

export const AppAuthContext = createContext<AppAuthState | null>(null);

export function getStoredReturnTo(): string | null {
  try {
    return sessionStorage.getItem(RETURN_TO_KEY);
  } catch {
    return null;
  }
}

export function clearStoredReturnTo(): void {
  try {
    sessionStorage.removeItem(RETURN_TO_KEY);
  } catch {
    // ignore storage errors
  }
}

export function storeReturnTo(path?: string): void {
  if (!path) return;
  try {
    sessionStorage.setItem(RETURN_TO_KEY, path);
  } catch {
    // ignore storage errors
  }
}

export function useAppAuth(): AppAuthState {
  const ctx = useContext(AppAuthContext);
  if (!ctx) {
    throw new Error('useAppAuth must be used within AppAuthProvider');
  }
  return ctx;
}
