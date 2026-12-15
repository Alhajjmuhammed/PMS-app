/**
 * Helpers for reading API values safely.
 * Money fields arrive from the backend as strings (e.g. "150.00") and some
 * names live on nested objects, so screens should go through these.
 */

import { t } from '../i18n';

export const toNumber = (value: any): number => {
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? n : 0;
};

/** Currencies shown without decimals (same list as backend/apps/core/money.py). */
const NO_DECIMALS = ['TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF'];

/** Whether amounts of this currency have cents. */
export const hasDecimals = (currency: string): boolean => !NO_DECIMALS.includes(currency);

let currentCurrency = '';

/** Set by AuthContext from the profile: the currency of the property worked on. */
export const setPropertyCurrency = (currency?: string | null) => { currentCurrency = currency || ''; };

/** ISO code of the property's currency ('' when none is known). */
export const propertyCurrency = (): string => currentCurrency;

/**
 * An amount with its currency: "TZS 150,000", "USD 10.50". The record's own currency
 * when given, else the property's; with neither, the plain number (never a guessed "$").
 * Do not put a currency sign in front of it.
 */
export const money = (value: any, currency?: string | null, digits?: number): string => {
  const n = toNumber(value);
  const code = (currency || currentCurrency).toUpperCase();
  // A remainder below one shilling is written out: "TZS 0.44" still owed is not "TZS 0".
  const small = n !== 0 && Math.abs(n) < 1;
  const places = NO_DECIMALS.includes(code) ? (small ? 2 : 0) : digits ?? 2;
  const [whole, cents] = Math.abs(n).toFixed(places).split('.');
  const abs = whole.replace(/\B(?=(\d{3})+$)/g, ',') + (cents ? `.${cents}` : '');
  const sign = n < 0 && /[1-9]/.test(abs) ? '-' : '';
  return `${sign}${code ? `${code} ` : ''}${abs}`;
};

/** Guest name for a reservation (nested `guest` object) or any record with name fields. */
export const guestName = (record: any): string => {
  if (!record) return t('Guest');
  if (typeof record.guest_name === 'string' && record.guest_name) return record.guest_name;
  const g = record.guest && typeof record.guest === 'object' ? record.guest : record;
  const name = [g.first_name, g.last_name].filter(Boolean).join(' ').trim();
  return name || g.full_name || t('Guest');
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
 * reports.financial): null / undefined / non-numeric -> "—", else "TZS 12,500".
 */
export const moneyOrDash = (value: any, digits?: number): string => {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? money(n, null, digits) : '—';
};

/** A number that may be null -> "—", else rounded to `digits` (+ suffix). */
export const numberOrDash = (value: any, digits = 0, suffix = ''): string => {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : parseFloat(value);
  return Number.isFinite(n) ? `${n.toFixed(digits)}${suffix}` : '—';
};
