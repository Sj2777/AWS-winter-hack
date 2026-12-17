import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Accessibility, ArrowRight, Flame, ShieldCheck, Users } from 'lucide-react';
import { useAppAuth } from '../auth/authContext';
import { EventCodeForm } from '../components/attendee/EventCodeForm';

export function LandingPage() {
  const { mode, isAuthenticated, signIn } = useAppAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const returnTo =
    (location.state as { returnTo?: string } | null)?.returnTo || '/events';

  const handleSignIn = async () => {
    await signIn(returnTo);
    if (mode !== 'cognito') {
      navigate(returnTo, { replace: true });
    }
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-12 sm:px-6 sm:py-20">
      <div className="rounded-3xl border border-stone-200/80 bg-white p-8 shadow-sm sm:p-12">
        <div className="max-w-2xl">
          <span className="inline-flex items-center rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold uppercase tracking-wide text-amber-900">
            Winter Wedding Seating Planner
          </span>
          <h1 className="mt-4 text-3xl font-bold tracking-tight text-stone-900 sm:text-4xl">
            Thoughtful seating for 400+ wedding guests, without spreadsheet chaos.
          </h1>
          <p className="mt-4 text-base leading-relaxed text-stone-600">
            Organise your venue tables, mark warm draught-free spots for elders and step-free
            accessible tables, import family guest lists with uncertain RSVPs, and check
            readiness before generating a plan.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            {isAuthenticated ? (
              <Link
                to="/events"
                className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800"
              >
                <span>Open your events</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => void handleSignIn()}
                className="inline-flex items-center gap-2 rounded-xl bg-burgundy-700 px-5 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-burgundy-800"
              >
                <span>Sign in / Register</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="mt-6 rounded-2xl border border-stone-200 bg-ivory p-4">
            <EventCodeForm compact />
          </div>
        </div>

        <div className="mt-12 grid gap-5 border-t border-stone-200 pt-8 sm:grid-cols-3">
          <div className="rounded-2xl bg-ivory p-5">
            <Flame className="h-5 w-5 text-amber-700" aria-hidden="true" />
            <h2 className="mt-3 text-sm font-semibold text-stone-900">
              Warm table (away from draught)
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-stone-600">
              Tag cosy tables near heaters or away from winter doors so grandparents stay
              comfortable.
            </p>
          </div>
          <div className="rounded-2xl bg-ivory p-5">
            <Accessibility className="h-5 w-5 text-sky-700" aria-hidden="true" />
            <h2 className="mt-3 text-sm font-semibold text-stone-900">Wheelchair accessible</h2>
            <p className="mt-1 text-xs leading-relaxed text-stone-600">
              Reserve step-free tables and track guests who need wheelchair access alongside an
              optional hall blueprint.
            </p>
          </div>
          <div className="rounded-2xl bg-ivory p-5">
            <Users className="h-5 w-5 text-burgundy-700" aria-hidden="true" />
            <h2 className="mt-3 text-sm font-semibold text-stone-900">
              Families &amp; uncertain RSVPs
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-stone-600">
              Enter families manually or import a CSV with row-by-row validation; uncertain guests
              hold seats accurately.
            </p>
          </div>
        </div>

        <div className="mt-6 flex items-center gap-2 text-xs text-stone-500">
          <ShieldCheck className="h-4 w-4 text-emerald-700" aria-hidden="true" />
          <span>Explicit saves with conflict protection keep multi-tab edits safe.</span>
        </div>
      </div>
    </div>
  );
}
