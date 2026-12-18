import type { ReactNode } from 'react';

export const WEDDING_HALL_IMAGE = '/wedding-hall.svg';

export function weddingTablePosition(index: number, count: number): { x: number; y: number } {
  const columns = [405, 519, 634, 907, 1022, 1134];
  const rows = Math.max(4, Math.ceil(count / columns.length));
  return {
    x: columns[index % columns.length]! / 1536,
    y: (369 + Math.floor(index / columns.length) * (322 / (rows - 1))) / 1024,
  };
}

export function VenueFloorPlan({ children }: { children: ReactNode }) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-stone-300 bg-stone-50">
      <img src={WEDDING_HALL_IMAGE} alt="Wedding hall floor plan with stage, side rooms and central entrance" className="block h-auto w-full" />
      {children}
    </div>
  );
}

export function TableArtwork({ label, selected = false, tags = [] }: { label: string; selected?: boolean; tags?: string[] }) {
  const outline = tags.includes('warm') ? '#b45309' : tags.includes('accessible') ? '#0369a1' : '#8b6d55';
  return (
    <svg viewBox="0 0 90 90" className="block h-full w-full" aria-hidden="true">
      {Array.from({ length: 8 }, (_, i) => (
        <rect key={i} x="38" y="2" width="14" height="15" rx="3" transform={`rotate(${i * 45} 45 45)`} fill="#dbb99c" stroke="#8b6d55" strokeWidth="1.4" />
      ))}
      <circle cx="45" cy="45" r="30" fill={selected ? '#8d2442' : '#f6e8da'} stroke={outline} strokeWidth="3" />
      <text x="45" y="49" textAnchor="middle" fontSize="15" fontWeight="bold" fontFamily="sans-serif" fill={selected ? '#fff' : '#493e35'}>{label}</text>
    </svg>
  );
}
