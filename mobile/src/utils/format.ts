/**
 * Helpers for reading API values safely.
 * Money fields arrive from the backend as strings (e.g. "150.00") and some
 * names live on nested objects, so screens should go through these.
 */

export const toNumber = (value: any): number => {
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? n : 0;
};

export const money = (value: any): string => toNumber(value).toFixed(2);

/** Guest name for a reservation (nested `guest` object) or any record with name fields. */
export const guestName = (record: any): string => {
  if (!record) return 'Guest';
  if (typeof record.guest_name === 'string' && record.guest_name) return record.guest_name;
  const g = record.guest && typeof record.guest === 'object' ? record.guest : record;
  const name = [g.first_name, g.last_name].filter(Boolean).join(' ').trim();
  return name || g.full_name || 'Guest';
};

/** First room line of a reservation. */
const firstRoom = (res: any) => (Array.isArray(res?.rooms) && res.rooms.length ? res.rooms[0] : null);

export const roomTypeName = (res: any): string | null =>
  res?.room_type_name || firstRoom(res)?.room_type_name || null;

export const roomNumber = (res: any): string | null =>
  res?.assigned_room_number || res?.room_number || firstRoom(res)?.room_number || null;

/** Room type id of a reservation's first room line (used to pick a room at check-in). */
export const roomTypeId = (res: any): number | null =>
  firstRoom(res)?.room_type ?? res?.room_type ?? null;

/**
 * A money figure the server may withhold (null for users without
 * reports.financial): null / undefined / non-numeric -> "—", else "$12.50".
 */
export const moneyOrDash = (value: any, digits = 2): string => {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? `$${n.toFixed(digits)}` : '—';
};

/** A number that may be null -> "—", else rounded to `digits` (+ suffix). */
export const numberOrDash = (value: any, digits = 0, suffix = ''): string => {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? `${n.toFixed(digits)}${suffix}` : '—';
};
