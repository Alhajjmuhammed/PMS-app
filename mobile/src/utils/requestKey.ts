import * as SecureStore from 'expo-secure-store';
import { msg, t } from '../i18n';

/**
 * Keys that stop a payment, a booking or an order from being recorded twice (same as web/src/lib/requestKey.ts).
 *
 * The key of an entry is kept, also when the app is closed, until the server has given
 * a definite answer. When the connection drops, the button can be pressed again and the
 * server answers with the entry it already has.
 */
const memory = new Map<string, string>();
const storeName = (scope: string) => `request-key.${scope}`;   // letters, digits, . - _ only

const part = () => Math.random().toString(36).slice(2, 12).padEnd(10, '0');
const newKey = () => `${Date.now().toString(36)}-${part()}-${part()}`;

/** The key of the entry being made in `scope` (e.g. "pay.12"); the same until it is cleared. */
export async function requestKey(scope: string): Promise<string> {
  let key = memory.get(scope) ?? (await SecureStore.getItemAsync(storeName(scope)).catch(() => null));
  if (!key) {
    key = newKey();
    await SecureStore.setItemAsync(storeName(scope), key).catch(() => undefined);
  }
  memory.set(scope, key);
  return key;
}

export async function clearRequestKey(scope: string): Promise<void> {
  memory.delete(scope);
  await SecureStore.deleteItemAsync(storeName(scope)).catch(() => undefined);
}

/** The server has decided. No answer, a time-out or a server crash are not definite. */
export function isDefiniteAnswer(error: any): boolean {
  const status = error?.statusCode ?? error?.response?.status;
  return typeof status === 'number' && status >= 400 && status < 500 && status !== 408 && status !== 429;
}

/** Send `call(key)`; the key is dropped only after a definite answer. */
export async function sendOnce<T>(scope: string, call: (key: string) => Promise<T>): Promise<T> {
  const key = await requestKey(scope);
  try {
    const result = await call(key);
    await clearRequestKey(scope);
    return result;
  } catch (error) {
    if (isDefiniteAnswer(error)) await clearRequestKey(scope);
    throw error;
  }
}

/** The list shows the entry of an earlier try whose answer was lost: the next one is new. */
export async function forgetRecordedKey(
  scope: string,
  entries: { idempotency_key?: string | null }[] | undefined,
): Promise<void> {
  const key = await requestKey(scope);
  if (entries?.some((e) => e.idempotency_key === key)) await clearRequestKey(scope);
}

export const NO_ANSWER_TEXT =
  msg('No answer from the server. Press the button again: the entry will not be recorded twice.');

/** What to show when `sendOnce` failed: the refusal of the server, or that pressing again is safe. */
export const sendError = (error: any, fallback: string): string =>
  (isDefiniteAnswer(error) ? error?.message || fallback : t(NO_ANSWER_TEXT));
