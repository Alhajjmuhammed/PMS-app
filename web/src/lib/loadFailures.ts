/**
 * Which data of the open page could not be loaded (no connection, or the server is down).
 * A toast is gone after seconds, and a page without its data then looks like a hotel without
 * reservations. So components/LoadFailed.tsx says it for as long as it is true, and
 * EmptyState (ui.tsx) does not call a failed list empty. Filled by lib/api.ts.
 */
import { useSyncExternalStore } from 'react';

const failed = new Set<string>();
const listeners = new Set<() => void>();
let page = '';
let tries = 0;

const changed = () => listeners.forEach((l) => l());
const here = () => (typeof window === 'undefined' ? '' : window.location.pathname);
const keyOf = (url?: string) => (url ?? '').split('?')[0];
// Asked again by themselves, in the background: nothing on the page depends on them.
const BACKGROUND = /auth\/me|notifications\/(unread|summary|$)/;

function samePage(): void {
  if (page !== here()) { page = here(); failed.clear(); }
}

/** `from`: the page that asked (an answer that comes after the person has left is not about this page). */
export function loadFailed(url: string | undefined, from: string | undefined): void {
  if (from !== here() || BACKGROUND.test(keyOf(url))) return;
  samePage();
  if (failed.has(keyOf(url))) return;
  failed.add(keyOf(url));
  changed();
}

export function loadWorked(url: string | undefined): void {
  if (failed.delete(keyOf(url))) changed();
}

/** Loads the page again (RouteGuard mounts it anew), without leaving it when there is no connection. */
export function loadAgain(): void {
  failed.clear();
  tries += 1;
  changed();
}

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export const useLoadFailed = (): boolean => useSyncExternalStore(subscribe, () => failed.size > 0 && page === here(), () => false);
export const useLoadTries = (): number => useSyncExternalStore(subscribe, () => tries, () => 0);
