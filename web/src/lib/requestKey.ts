import { apiErrorMessage } from './apiErrors';
import { msg, t } from './i18n';

/**
 * Keys that stop a payment, a booking, an order or a salary advance from being recorded twice.
 *
 * Every form that makes such an entry sends an `idempotency_key`. The key is kept (also over a
 * reload of the page) until the server has given a definite answer: when the connection
 * drops, "Record" can be pressed again and the server answers with the entry it already
 * has instead of recording a second one.
 */
const PREFIX = 'pms:request-key:';
const memory = new Map<string, string>();   // when sessionStorage is not available

function newKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  // plain http: randomUUID does not exist there
  const part = () => Math.random().toString(36).slice(2, 12).padEnd(10, '0');
  return `${Date.now().toString(36)}-${part()}-${part()}`;
}

/** The key of the entry being made in `scope` (e.g. "pay:12"); the same until it is cleared. */
export function requestKey(scope: string): string {
  let key = memory.get(scope) ?? null;
  try { key = sessionStorage.getItem(PREFIX + scope) ?? key; } catch {}
  if (!key) {
    key = newKey();
    memory.set(scope, key);
    try { sessionStorage.setItem(PREFIX + scope, key); } catch {}
  }
  return key;
}

export function clearRequestKey(scope: string): void {
  memory.delete(scope);
  try { sessionStorage.removeItem(PREFIX + scope); } catch {}
}

/** The server has decided (recorded or refused). No answer, a time-out or a server crash are not definite. */
export function isDefiniteAnswer(err: any): boolean {
  const status = err?.response?.status;
  return typeof status === 'number' && status >= 400 && status < 500 && status !== 408 && status !== 429;
}

/** Send `call(key)`; the key is dropped only after a definite answer. */
export async function sendOnce<T>(scope: string, call: (key: string) => Promise<T>): Promise<T> {
  try {
    const result = await call(requestKey(scope));
    clearRequestKey(scope);
    return result;
  } catch (err) {
    if (isDefiniteAnswer(err)) clearRequestKey(scope);
    throw err;
  }
}

/**
 * The list shows the entry of an earlier try whose answer was lost: the next entry is a
 * new one and must get a new key.
 */
export function forgetRecordedKey(scope: string, entries: { idempotency_key?: string | null }[] | undefined): void {
  if (entries?.some((e) => e.idempotency_key && e.idempotency_key === requestKey(scope))) clearRequestKey(scope);
}

/** Message after a lost answer: pressing again is safe. */
export const NO_ANSWER_TEXT = msg('No answer from the server. Press the button again: the entry will not be recorded twice.');

/** What to show when `sendOnce` failed: the refusal of the server, or that pressing again is safe. */
export const sendError = (err: any, fallback?: string): string =>
  (isDefiniteAnswer(err) ? apiErrorMessage(err, fallback) : t(NO_ANSWER_TEXT));
