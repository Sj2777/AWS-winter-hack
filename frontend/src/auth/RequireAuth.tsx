import { useEffect } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { useAppAuth } from './authContext';

export function RequireAuth() {
  const { mode, isLoading, isSigningOut, isAuthenticated, signIn } = useAppAuth();
  const location = useLocation();
  const returnTo = `${location.pathname}${location.search}`;

  useEffect(() => {
    if (mode === 'cognito' && !isLoading && !isSigningOut && !isAuthenticated) {
      void signIn(returnTo);
    }
  }, [mode, isLoading, isSigningOut, isAuthenticated, returnTo, signIn]);

  if (isLoading) {
    return (
      <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-stone-700">
        <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
        <p className="text-sm font-medium">Checking session…</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    if (mode === 'cognito') {
      return (
        <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-stone-700">
          <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
          <p className="text-sm font-medium">
            {isSigningOut ? 'Signing out…' : 'Redirecting to sign in…'}
          </p>
        </div>
      );
    }
    return <Navigate to="/" replace state={{ returnTo }} />;
  }

  return <Outlet />;
}
