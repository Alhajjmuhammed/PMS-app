import { t, tServer } from './i18n';

/** Currencies a property can choose from (any other ISO code it already has is kept). */
export const CURRENCIES = [
  'TZS', 'KES', 'UGX', 'RWF', 'BIF', 'ZAR', 'USD', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'SGD', 'AED', 'SAR', 'MYR',
];

/** The currency choices for a property, its present currency included. */
export function currencyChoices(current?: string | null): string[] {
  return current && !CURRENCIES.includes(current) ? [current, ...CURRENCIES] : CURRENCIES;
}

/** The "1" of an exchange rate: "1 USD = 2,500 TZS", not the other way round. */
export const rateUnit = (own: string, second: string): string =>
  ['GBP', 'EUR', 'USD'].find((c) => c === own || c === second) ?? own;

/** The second currency a hotel most likely takes besides its own. */
export const usualSecondCurrency = (own: string): string => (own === 'USD' ? 'TZS' : 'USD');

/** Currencies shown without decimals (same list as backend/apps/core/money.py). */
const NO_DECIMALS = new Set(['TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF']);

/** Whether amounts of this currency have cents. */
export const hasDecimals = (currency: string): boolean => !NO_DECIMALS.has(currency);

/**
 * Currency of the property the signed-in user works on. Set by AuthContext from
 * /auth/me; null while a system admin works on no property in particular.
 */
let propertyCurrency: string | null = null;

export function setPropertyCurrency(currency: string | null | undefined): void {
  propertyCurrency = currency || null;
}

/**
 * Money display: "TZS 150,000", "USD 10.50". The currency is the record's own when
 * given, else the property's; with neither, the plain number (never a guessed "$").
 * Only the display is rounded. The space is a no-break space, so narrow table cells
 * do not split the code from the amount.
 */
export function formatMoney(amount: number | string | null | undefined, currency?: string | null): string {
  const n = typeof amount === 'number' ? amount : parseFloat(String(amount ?? ''));
  const value = Number.isFinite(n) ? n : 0;
  const code = (currency || propertyCurrency || '').toUpperCase();
  // A remainder below one shilling is written out: "TZS 0.44" still owed is not "TZS 0".
  const digits = NO_DECIMALS.has(code) && !(value !== 0 && Math.abs(value) < 1) ? 0 : 2;
  const abs = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  const sign = value < 0 && /[1-9]/.test(abs) ? '-' : '';
  return `${sign}${code ? `${code}\u00a0` : ''}${abs}`;
}

/**
 * Human-readable message from a DRF error response body:
 *   {error: "..."} / {detail: "..."} / {amount: ["..."], non_field_errors: ["..."]}
 */
export function apiErrorMessage(data: any, fallback: string): string {
  if (!data) return fallback;
  if (typeof data === 'string') return data.length < 300 ? tServer(data) : fallback;
  if (typeof data.error === 'string' && data.error) return tServer(data.error);
  if (typeof data.detail === 'string' && data.detail) return tServer(data.detail);
  if (typeof data === 'object') {
    const fe = fieldErrors(data);
    const parts = Object.entries(fe).map(([field, msg]) =>
      field === 'non_field_errors' ? msg : `${t(field.replace(/_/g, ' '))}: ${msg}`,
    );
    if (parts.length) return parts.join(' · ');
  }
  return fallback;
}

/** Per-field messages from a DRF validation error body ({field: [msg, ...]}). */
export function fieldErrors(data: any): Record<string, string> {
  const out: Record<string, string> = {};
  if (!data || typeof data !== 'object' || Array.isArray(data)) return out;
  for (const [key, val] of Object.entries(data)) {
    if (key === 'error' || key === 'detail') continue;
    if (Array.isArray(val) && val.length) out[key] = val.map((v) => tServer(String(v))).join(' ');
    else if (typeof val === 'string' && val) out[key] = tServer(val);
  }
  return out;
}

/**
 * A money figure that may be withheld: the server sends null for revenue /
 * ADR / RevPAR / payments to users without reports.financial. null / undefined
 * / non-numeric -> "—" (never "0.00", which would look like a real figure).
 */
export function moneyOrDash(amount: number | string | null | undefined, currency?: string | null): string {
  if (amount === null || amount === undefined || amount === '') return '—';
  const n = typeof amount === 'number' ? amount : parseFloat(String(amount));
  return Number.isFinite(n) ? formatMoney(n, currency) : '—';
}

/** A number that may be null -> "—"; otherwise rounded to `digits` decimals (+ suffix). */
export function numberOrDash(value: number | string | null | undefined, digits = 0, suffix = ''): string {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'number' ? value : parseFloat(String(value));
  return Number.isFinite(n) ? `${n.toFixed(digits)}${suffix}` : '—';
}
