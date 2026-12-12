/**
 * react-query retry rule: retry network errors / timeouts / 5xx (at most twice), never
 * a 4xx. A 403 ("no permission"), 404 or 400 will not change on a retry; retrying only
 * delays the message the user should see.
 */
export function shouldRetryQuery(failureCount: number, error: any): boolean {
  const status = error?.statusCode ?? error?.response?.status;
  if (typeof status === 'number' && status >= 400 && status < 500) return false;
  return failureCount < 2;
}
