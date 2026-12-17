import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { clearStoredReturnTo, getStoredReturnTo, useAppAuth } from '../auth/authContext';

export function AuthCallbackPage() {
  const { isLoading, isAuthenticated, error, signIn } = useAppAuth();
  const navigate = useNavigate();

  useEffect(() => {
    if (!isLoading && isAuthenticated) {
      const returnTo = getStoredReturnTo() || '/events';
      clearStoredReturnTo();
      navigate(returnTo, { replace: true });
    }
  }, [isLoading, isAuthenticated, navigate]);

  if (error) {
    return (
      <div className="mx-auto my-16 max-w-md rounded-2xl border border-red-200 bg-white p-6 text-center shadow-sm">
        <h1 className="text-lg font-semibold text-stone-900">Sign-in could not complete</h1>
        <p className="mt-2 text-sm text-stone-600">{error}</p>
        <button
          type="button"
          onClick={() => void signIn('/events')}
          className="mt-5 rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-medium text-white hover:bg-burgundy-800"
        >
          Try signing in again
        </button>
      </div>
    );
  }

  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-stone-700">
      <Loader2 className="h-7 w-7 animate-spin text-burgundy-700" aria-hidden="true" />
      <p className="text-sm font-medium">Completing sign-in…</p>
    </div>
  );
}
