/** Whether the last request got an answer from the server (api.ts); shown by components/ConnectionBar.tsx. */
import { useSyncExternalStore } from 'react';

let reachable = true;
const listeners = new Set<() => void>();

export function setReachable(value: boolean): void {
  if (value === reachable) return;
  reachable = value;
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => { listeners.delete(l); };
};
const read = () => reachable;

export const useReachable = (): boolean => useSyncExternalStore(subscribe, read, read);

/** No answer at all, or only one of the proxy in front of a server that is down. */
export const isUnreachable = (status: number | undefined): boolean =>
  status === undefined || (status >= 502 && status <= 504);
