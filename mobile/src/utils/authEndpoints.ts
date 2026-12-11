/**
 * Auth endpoints whose 401 means "wrong password / code / expired MFA session",
 * not "the stored token is no longer valid". Their errors must reach the
 * calling screen instead of logging the user out (which, for MFA, would drop
 * mfaPending and bounce back to Login).
 */
const AUTH_ENDPOINTS = ['/auth/login/', '/auth/mfa/verify/', '/auth/logout/', '/accounts/password-reset/'];

export function isAuthEndpoint(url?: string): boolean {
  if (!url) return false;
  const path = url.split('?')[0];
  return AUTH_ENDPOINTS.some((ep) => path.includes(ep));
}

/** A 401 ends the session only for a request that carried a token and is not an auth endpoint. */
export function shouldHandleUnauthorized(status: number | undefined, url: string | undefined, hadToken: boolean): boolean {
  return status === 401 && hadToken && !isAuthEndpoint(url);
}

/** Status code of an error rejected by the api.ts interceptor (or a raw axios error). */
export function errorStatus(error: any): number | undefined {
  return error?.statusCode ?? error?.response?.status;
}

/**
 * Whether a failed profile check at startup means the stored token is invalid.
 * Only a 401 does; offline / timeout / 5xx must keep the session.
 */
export function isSessionInvalidError(error: any): boolean {
  return errorStatus(error) === 401;
}
