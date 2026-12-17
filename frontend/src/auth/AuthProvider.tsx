import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AuthProvider as OidcAuthProvider, useAuth as useOidcAuth } from 'react-oidc-context';
import { WebStorageStateStore } from 'oidc-client-ts';
import { configureApiClient } from '../api/client';
import { getAppConfig } from '../config/env';
import { AppAuthContext, storeReturnTo, type AppAuthState } from './authContext';

const MOCK_AUTH_KEY = 'sss_mock_signed_in';
const MOCK_USER_EMAIL = 'planner@shaadiseating.test';

function MockAuthBridge({
  mode,
  children,
}: {
  mode: 'mock' | 'dev';
  children: React.ReactNode;
}) {
  const [signedIn, setSignedIn] = useState<boolean>(() => {
    try {
      const saved = sessionStorage.getItem(MOCK_AUTH_KEY);
      return saved === null ? true : saved === 'true';
    } catch {
      return true;
    }
  });

  const tokenRef = useRef<string | null>(signedIn ? 'mock-access-token' : null);
  tokenRef.current = signedIn ? 'mock-access-token' : null;

  const signIn = useCallback(async (returnTo?: string) => {
    storeReturnTo(returnTo);
    setSignedIn(true);
    try {
      sessionStorage.setItem(MOCK_AUTH_KEY, 'true');
    } catch {
      // ignore
    }
  }, []);

  const signOut = useCallback(async () => {
    setSignedIn(false);
    try {
      sessionStorage.setItem(MOCK_AUTH_KEY, 'false');
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    configureApiClient({
      getAccessToken: () => tokenRef.current,
      onUnauthorized: () => {
        setSignedIn(false);
      },
    });
  }, []);

  const value = useMemo<AppAuthState>(
    () => ({
      mode,
      isLoading: false,
      isAuthenticated: signedIn,
      userEmail: signedIn ? MOCK_USER_EMAIL : null,
      accessToken: signedIn ? 'mock-access-token' : null,
      error: null,
      signIn,
      signOut,
    }),
    [signedIn, signIn, signOut],
  );

  return <AppAuthContext.Provider value={value}>{children}</AppAuthContext.Provider>;
}

function CognitoAuthBridge({ children }: { children: React.ReactNode }) {
  const oidc = useOidcAuth();
  const config = getAppConfig();
  const tokenRef = useRef<string | null>(oidc.user?.access_token ?? null);
  tokenRef.current = oidc.user?.access_token ?? null;

  const signIn = useCallback(
    async (returnTo?: string) => {
      storeReturnTo(returnTo);
      await oidc.signinRedirect({
        state: returnTo ? { returnTo } : undefined,
      });
    },
    [oidc],
  );

  const signOut = useCallback(async () => {
    await oidc.removeUser();
    if (config.cognitoDomain && config.cognitoClientId) {
      const domain = config.cognitoDomain.replace(/\/+$/, '');
      const logoutUri = encodeURIComponent(window.location.origin);
      window.location.assign(
        `${domain}/logout?client_id=${encodeURIComponent(config.cognitoClientId)}&logout_uri=${logoutUri}`,
      );
      return;
    }
    await oidc.signoutRedirect();
  }, [oidc, config.cognitoClientId, config.cognitoDomain]);

  useEffect(() => {
    configureApiClient({
      getAccessToken: () => tokenRef.current,
      onUnauthorized: () => {
        void oidc.signinRedirect();
      },
    });
  }, [oidc]);

  const emailFromProfile =
    typeof oidc.user?.profile?.email === 'string'
      ? oidc.user.profile.email
      : typeof oidc.user?.profile?.['cognito:username'] === 'string'
        ? String(oidc.user.profile['cognito:username'])
        : null;

  const value = useMemo<AppAuthState>(
    () => ({
      mode: 'cognito',
      isLoading: oidc.isLoading,
      isAuthenticated: oidc.isAuthenticated,
      userEmail: emailFromProfile,
      accessToken: oidc.user?.access_token ?? null,
      error: oidc.error?.message ?? null,
      signIn,
      signOut,
    }),
    [
      oidc.isLoading,
      oidc.isAuthenticated,
      oidc.user?.access_token,
      oidc.error?.message,
      emailFromProfile,
      signIn,
      signOut,
    ],
  );

  return <AppAuthContext.Provider value={value}>{children}</AppAuthContext.Provider>;
}

export function AppAuthProvider({ children }: { children: React.ReactNode }) {
  const config = getAppConfig();

  if (config.authMode === 'cognito') {
    const redirectUri = `${window.location.origin}/auth/callback`;
    return (
      <OidcAuthProvider
        authority={config.cognitoAuthority}
        client_id={config.cognitoClientId}
        redirect_uri={redirectUri}
        post_logout_redirect_uri={window.location.origin}
        response_type="code"
        scope="openid email profile"
        automaticSilentRenew
        userStore={new WebStorageStateStore({ store: window.sessionStorage })}
      >
        <CognitoAuthBridge>{children}</CognitoAuthBridge>
      </OidcAuthProvider>
    );
  }

  return <MockAuthBridge mode={config.authMode}>{children}</MockAuthBridge>;
}
