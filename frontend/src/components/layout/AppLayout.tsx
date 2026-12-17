import { Link, Outlet, useNavigate } from 'react-router-dom';
import { CalendarHeart, LogIn, LogOut, User } from 'lucide-react';
import { useAppAuth } from '../../auth/authContext';

export function AppLayout() {
  const { mode, isAuthenticated, userEmail, signIn, signOut } = useAppAuth();
  const navigate = useNavigate();

  const handleSignIn = async () => {
    await signIn('/events');
    if (mode !== 'cognito') {
      navigate('/events');
    }
  };

  const handleSignOut = async () => {
    await signOut();
    if (mode !== 'cognito') {
      navigate('/');
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-ivory text-stone-900">
      <header className="sticky top-0 z-30 border-b border-stone-200/80 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-6">
            <Link
              to={isAuthenticated ? '/events' : '/'}
              className="flex items-center gap-2.5 rounded-lg py-1 text-stone-900 transition hover:text-burgundy-700"
            >
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-burgundy-800 text-amber-100 shadow-sm">
                <CalendarHeart className="h-5 w-5" aria-hidden="true" />
              </span>
              <span className="font-semibold tracking-tight">Shaadi Seating Solver</span>
            </Link>

            {isAuthenticated && (
              <nav aria-label="Primary" className="hidden sm:flex sm:items-center sm:gap-1">
                <Link
                  to="/events"
                  className="rounded-lg px-3 py-1.5 text-sm font-medium text-stone-700 transition hover:bg-stone-100 hover:text-stone-900"
                >
                  Events
                </Link>
              </nav>
            )}
          </div>

          <div className="flex items-center gap-3">
            {mode === 'mock' && (
              <span
                className="hidden rounded-full border border-amber-300 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-900 md:inline-flex"
                title="Running with local MSW mock API"
              >
                Mock mode
              </span>
            )}

            {isAuthenticated ? (
              <>
                <div className="flex items-center gap-2 rounded-full border border-stone-200 bg-stone-50 px-3 py-1.5 text-xs font-medium text-stone-700">
                  <User className="h-3.5 w-3.5 text-stone-500" aria-hidden="true" />
                  <span className="max-w-[180px] truncate" title={userEmail ?? undefined}>
                    {userEmail ?? 'Signed in'}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleSignOut()}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3 py-1.5 text-sm font-medium text-stone-700 transition hover:bg-stone-50"
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => void handleSignIn()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-burgundy-700 px-3.5 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-burgundy-800"
              >
                <LogIn className="h-4 w-4" aria-hidden="true" />
                <span>Sign in</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  );
}
