import { dateLocale, t } from '../i18n';

/**
 * Business dates ("YYYY-MM-DD") are calendar days in local time.
 * `new Date().toISOString().split('T')[0]` is the UTC day, which is a day off
 * for part of every day outside UTC (e.g. 00:00-05:30 in IST shows yesterday).
 */
export function toLocalDateString(date: Date = hotelTime()): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

/** Local calendar date `days` days before/after `from` (DST-safe, uses calendar arithmetic). */
export function addLocalDays(days: number, from: Date = hotelTime()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);
  return toLocalDateString(d);
}

/** "YYYY-MM-DD" as local midnight; a full timestamp as the hotel's clock (hotelTime). */
export function parseLocalDate(value: string): Date {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return hotelTime(value);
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

/** "2026-11-01" -> "November 2026" ("Novemba 2026"). */
export function monthLabel(value: string): string {
  const d = parseLocalDate(value);
  return `${t(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
    'November', 'December'][d.getMonth()] ?? '')} ${d.getFullYear()}`;
}

/** A date (or, withTime, a moment on the hotel's clock) as people read it: "15 Dec 2026", "15 Des 2026, 20:40". */
export function displayDate(value: string | null | undefined, withTime = false): string {
  const d = value ? parseLocalDate(value) : null;
  if (!d || Number.isNaN(d.getTime())) return '-';
  return d.toLocaleString(dateLocale('en-GB'), {
    day: 'numeric', month: 'short', year: 'numeric', ...(withTime && { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
  });
}
