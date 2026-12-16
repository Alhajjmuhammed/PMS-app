import { t, tField, tServer } from './i18n';

/**
 * Turn an API error into one message for the person: the server's `detail` /
 * `error`, else the first field error ("email: user with this email already
 * exists."), else a generic text. Texts of the server that sw.json knows are shown in
 * the user's language; the others stay as sent.
 */
export function apiErrorMessage(err: any, fallback = t('Something went wrong. Please try again.')): string {
  const data = err?.response?.data;
  if (!err?.response) {
    // axios ("Network Error", a timeout) or nothing known; anything else is a fault of this page
    return !err?.message || err.isAxiosError || /network|timeout|request failed/i.test(String(err.message))
      ? t('Cannot reach the server. Check your connection and try again.')
      : fallback;
  }
  // Django's words for a row that is not there ("No GroupBooking matches the given query.")
  if (/^No \w+ matches the given query\.$/.test(String(data?.detail ?? ''))) return fallback;
  if (typeof data === 'string' && data && !data.trim().startsWith('<')) return tServer(data);
  if (data && typeof data === 'object') {
    for (const key of ['detail', 'error', 'message']) {
      const v = (data as any)[key];
      if (typeof v === 'string' && v) return tServer(v);
      if (Array.isArray(v) && typeof v[0] === 'string') return tServer(v[0]);
    }
    if (Array.isArray(data.non_field_errors) && data.non_field_errors[0]) return tServer(String(data.non_field_errors[0]));
    const found = fieldError(data);
    if (found) return found;
  }
  if (err.response.status === 403) return t('You do not have permission to do this.');
  return fallback;
}

/** The first "field: reason", also inside a part of the form ({guest: {phone: [...]}}, {rooms: [{}, {adults: [...]}]}). */
function fieldError(data: object): string {
  for (const [field, v] of Object.entries(data)) {
    for (const item of Array.isArray(v) ? v : [v]) {
      if (typeof item === 'string' && item) return field === 'non_field_errors' ? tServer(item) : `${tField(field)}: ${tServer(item)}`;
      const inner = item && typeof item === 'object' ? fieldError(item) : '';
      if (inner) return inner;
    }
  }
  return '';
}

/** Event fired by lib/api.ts for errors every page must show (403 etc.). */
export const API_NOTICE_EVENT = 'pms:api-notice';
/** Fired on a 403 "permission_denied": permissions may have changed, re-read /auth/me. */
export const PERMISSIONS_STALE_EVENT = 'pms:permissions-stale';

export interface ApiNotice {
  message: string;
  status: number;
  permission?: string | null;
}

/** The server refused the X-Property-Id header: that property does not exist (any more). */
export function isBadPropertyError(err: any): boolean {
  return err?.response?.status === 400 && err?.response?.data?.code === 'bad_property';
}

/** A 403 "permission denied" (the caller lacks a permission for this request). */
export function isForbiddenError(err: any): boolean {
  return err?.response?.status === 403;
}
