/**
 * Business dates ("YYYY-MM-DD") are calendar days in local time.
 * `new Date().toISOString().split('T')[0]` is the UTC day, which is a day off
 * for part of every day outside UTC (e.g. 00:00-05:30 in IST shows yesterday).
 */
export function toLocalDateString(date: Date = new Date()): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

/** Local calendar date `days` days before/after `from` (DST-safe, uses calendar arithmetic). */
export function addLocalDays(days: number, from: Date = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
  return toLocalDateString(d);
}

/** Parse "YYYY-MM-DD" as local midnight; anything else falls back to new Date(). */
export function parseLocalDate(value: string): Date {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return new Date(value);
}
