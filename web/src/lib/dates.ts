import { dateLocale } from './i18n';

/**
 * Business dates (check-in / check-out / audit / scheduled dates) are plain
 * calendar dates "YYYY-MM-DD" in the hotel's local day. `new Date('YYYY-MM-DD')`
 * parses them as UTC midnight, and `toISOString()` formats in UTC, so both are
 * off by one day for part of the day depending on the browser's UTC offset.
 */
const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** "YYYY-MM-DD" as local midnight; a full timestamp as the hotel's clock (hotelTime). */
export function parseLocalDate(value: string): Date {
  const m = DATE_ONLY.exec(value || '');
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return hotelTime(value);
}

/** A Date as "YYYY-MM-DD"; without one, today at the hotel. */
export function toLocalDateString(date: Date = hotelTime()): string {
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

/** Time zone of the property worked on (AuthContext sets it from /auth/me); null: the device's. */
let propertyTimeZone: string | null = null;

export function setPropertyTimeZone(zone: string | null | undefined): void {
  propertyTimeZone = zone || null;
}

/**
 * A moment on the hotel's clock: a Date whose local fields (year ... seconds) are the
 * hotel's wall clock, for format() / toLocaleString(). Only for display and for "today";
 * never send it to the server or compare it with another moment.
 */
export function hotelTime(value: string | number | Date = new Date()): Date {
  const moment = new Date(value);
  if (!propertyTimeZone || Number.isNaN(moment.getTime())) return moment;
  try {
    const parts: Record<string, number> = {};
    for (const p of new Intl.DateTimeFormat('en-US', {
      timeZone: propertyTimeZone, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric',
      hour: 'numeric', minute: 'numeric', second: 'numeric',
    }).formatToParts(moment)) parts[p.type] = Number(p.value);
    return new Date(parts.year, parts.month - 1, parts.day, parts.hour % 24, parts.minute, parts.second);
  } catch {
    return moment;   // a zone this device does not know
  }
}

/** Time zones a property can choose: East Africa first, then every zone; the present one is kept. */
export function timeZoneChoices(current?: string | null): string[] {
  const first = ['Africa/Dar_es_Salaam', 'Africa/Nairobi', 'Africa/Kampala', 'Africa/Kigali', 'UTC'];
  const all = (Intl as any).supportedValuesOf?.('timeZone') as string[] | undefined;
  return [...new Set([...(current ? [current] : []), ...first, ...(all ?? [])])];
}

/** A date on the hotel's clock (parseLocalDate / hotelTime) as people read it: "15 Dec 2026", in Swahili "15 Des 2026". */
export function showDate(date: Date, withTime = false): string {
  if (Number.isNaN(date.getTime())) return '—';
  return date.toLocaleString(dateLocale('en-GB'), { dateStyle: 'medium', ...(withTime && { timeStyle: 'short' }) });
}

/** "December 2026" / "Desemba 2026" */
export const monthLabel = (date: Date): string =>
  date.toLocaleDateString(dateLocale('en-GB'), { month: 'long', year: 'numeric' });
