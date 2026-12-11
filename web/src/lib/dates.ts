/**
 * Business dates (check-in / check-out / audit / scheduled dates) are plain
 * calendar dates "YYYY-MM-DD" in the hotel's local day. `new Date('YYYY-MM-DD')`
 * parses them as UTC midnight, and `toISOString()` formats in UTC, so both are
 * off by one day for part of the day depending on the browser's UTC offset.
 */
const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** Parse "YYYY-MM-DD" as local midnight; anything else falls back to new Date(). */
export function parseLocalDate(value: string): Date {
  const m = DATE_ONLY.exec(value || '');
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return new Date(value);
}

/** Format a Date as the local calendar date "YYYY-MM-DD". */
export function toLocalDateString(date: Date = new Date()): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

/**
 * Whether the stay [checkIn, checkOut] (both "YYYY-MM-DD", inclusive) overlaps
 * [start, end]. Plain string comparison is exact for ISO calendar dates.
 */
export function stayOverlaps(checkIn: string, checkOut: string, start: string, end: string): boolean {
  if (!checkIn || !checkOut) return false;
  return checkIn.slice(0, 10) <= end && checkOut.slice(0, 10) >= start;
}
