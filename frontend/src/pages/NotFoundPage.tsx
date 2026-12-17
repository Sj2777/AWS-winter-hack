import { Link } from 'react-router-dom';

export function NotFoundPage() {
  return (
    <div className="mx-auto my-20 max-w-md rounded-2xl border border-stone-200 bg-white p-8 text-center shadow-xs">
      <h1 className="text-xl font-bold text-stone-900">Page not found</h1>
      <p className="mt-2 text-sm text-stone-600">
        The page you are looking for does not exist.
      </p>
      <Link
        to="/events"
        className="mt-6 inline-block rounded-xl bg-burgundy-700 px-4 py-2 text-sm font-semibold text-white hover:bg-burgundy-800"
      >
        Go to events
      </Link>
    </div>
  );
}
