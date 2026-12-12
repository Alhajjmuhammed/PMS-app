/**
 * Turn an API error into one message for the person: the server's `detail` /
 * `error`, else the first field error ("email: user with this email already
 * exists."), else a generic text.
 */
export function apiErrorMessage(err: any, fallback = 'Something went wrong. Please try again.'): string {
  const data = err?.response?.data;
  if (!err?.response) {
    return err?.message && !String(err.message).startsWith('Request failed')
      ? String(err.message)
      : 'Cannot reach the server. Check your connection and try again.';
  }
  if (typeof data === 'string' && data && !data.trim().startsWith('<')) return data;
  if (data && typeof data === 'object') {
    for (const key of ['detail', 'error', 'message']) {
      const v = (data as any)[key];
      if (typeof v === 'string' && v) return v;
      if (Array.isArray(v) && typeof v[0] === 'string') return v[0];
    }
    if (Array.isArray(data.non_field_errors) && data.non_field_errors[0]) return String(data.non_field_errors[0]);
    for (const [field, v] of Object.entries(data)) {
      const first = Array.isArray(v) ? v[0] : v;
      if (typeof first === 'string' && first) return `${field.replace(/_/g, ' ')}: ${first}`;
    }
  }
  if (err.response.status === 403) return 'You do not have permission to do this.';
  return fallback;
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
