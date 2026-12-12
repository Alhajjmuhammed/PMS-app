/**
 * Simple event emitter for auth-related events.
 * Allows api.ts (outside React tree) to signal the AuthProvider:
 *   unauthorized  - the token is gone: log out
 *   forbidden     - a request got 403: permissions may have changed, re-read /auth/me
 *   propertyGone  - the chosen property (X-Property-Id) no longer exists (400 bad_property)
 */

type Listener = () => void;

let unauthorizedListener: Listener | null = null;
let forbiddenListener: Listener | null = null;
let propertyGoneListener: Listener | null = null;

export const authEvents = {
  onUnauthorized(listener: Listener) {
    unauthorizedListener = listener;
  },
  emitUnauthorized() {
    if (unauthorizedListener) {
      unauthorizedListener();
    }
  },
  onForbidden(listener: Listener | null) {
    forbiddenListener = listener;
  },
  emitForbidden() {
    if (forbiddenListener) forbiddenListener();
  },
  onPropertyGone(listener: Listener | null) {
    propertyGoneListener = listener;
  },
  emitPropertyGone() {
    if (propertyGoneListener) propertyGoneListener();
  },
};

/**
 * Throttle: run fn at most once per `ms` (calls in between are dropped).
 * Used for re-reading /auth/me after a 403 (several failing requests at once
 * must not each trigger a reload).
 */
export function throttle(fn: () => void, ms: number, now: () => number = Date.now): () => void {
  let last = -Infinity;
  return () => {
    const t = now();
    if (t - last < ms) return;
    last = t;
    fn();
  };
}
