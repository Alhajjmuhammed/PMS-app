/**
 * Money display. Always two decimals (toLocaleString() alone drops cents:
 * 10.5 -> "10.5", 10 -> "10"). If an ISO currency code is supplied (e.g. the
 * property's `currency`) it is used; otherwise the legacy "$" prefix is kept.
 */
export function formatMoney(amount: number | string | null | undefined, currency?: string | null): string {
  const n = typeof amount === 'number' ? amount : parseFloat(String(amount ?? ''));
  const value = Number.isFinite(n) ? n : 0;
  if (currency) {
    try {
      return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency,
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }).format(value);
    } catch {
      // unknown currency code - fall through to the default format
    }
  }
  const abs = Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${value < 0 ? '-' : ''}$${abs}`;
}

/**
 * Human-readable message from a DRF error response body:
 *   {error: "..."} / {detail: "..."} / {amount: ["..."], non_field_errors: ["..."]}
 */
export function apiErrorMessage(data: any, fallback: string): string {
  if (!data) return fallback;
  if (typeof data === 'string') return data.length < 300 ? data : fallback;
  if (typeof data.error === 'string' && data.error) return data.error;
  if (typeof data.detail === 'string' && data.detail) return data.detail;
  if (typeof data === 'object') {
    const fe = fieldErrors(data);
    const parts = Object.entries(fe).map(([field, msg]) =>
      field === 'non_field_errors' ? msg : `${field.replace(/_/g, ' ')}: ${msg}`,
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
    if (Array.isArray(val) && val.length) out[key] = val.map(String).join(' ');
    else if (typeof val === 'string' && val) out[key] = val;
  }
  return out;
}

/**
 * A money figure that may be withheld: the server sends null for revenue /
 * ADR / RevPAR / payments to users without reports.financial. null / undefined
 * / non-numeric -> "—" (never "$0.00", which would look like a real figure).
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
