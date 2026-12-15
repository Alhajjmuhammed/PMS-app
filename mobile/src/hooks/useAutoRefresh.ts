/**
 * Keeps a list up to date: reads it again when the screen is opened or the app comes back
 * to the front, every now and then while it stays visible, and when it is pulled down.
 *
 *   const { refreshing, onRefresh } = useAutoRefresh([refetch]);
 *   <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
 *
 * Nothing is asked while the screen or the app is in the background, never two requests at
 * the same time, and less often while the server does not answer. The old list stays on the
 * screen meanwhile (`refreshing` is only true after a pull), so nothing flickers.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useIsFocused } from '@react-navigation/native';

/** `refetch` of a useQuery; a falsy entry is skipped (a query the person may not read). */
type Refetch = ((options?: { cancelRefetch?: boolean }) => Promise<{ isError?: boolean } | unknown>) | false | null | undefined;

export const POLL_MS = 60 * 1000;
/** Going back and forth between screens does not ask more often than this. */
export const MIN_GAP_MS = 5 * 1000;
export const MAX_WAIT_MS = 10 * 60 * 1000;

export function useAutoRefresh(refetches: Refetch[], { interval = POLL_MS } = {}) {
  const focused = useIsFocused();
  const [active, setActive] = useState(AppState.currentState !== 'background');
  const [refreshing, setRefreshing] = useState(false);
  const latest = useRef(refetches);
  latest.current = refetches;
  const alive = useRef(true);
  const running = useRef<Promise<boolean> | null>(null);
  const lastAt = useRef(0);

  useEffect(() => {
    alive.current = true;
    // ('inactive' is iOS showing a system sheet on top: the screen is still visible)
    const sub = AppState.addEventListener('change', (state) => setActive(state !== 'background'));
    return () => {
      alive.current = false;
      sub.remove();
    };
  }, []);

  /** Read everything once; calls at the same time share one round. Resolves to "it worked". */
  const run = useCallback((): Promise<boolean> => {
    if (!running.current) {
      running.current = Promise.all(latest.current.map((refetch) => (
        // cancelRefetch: false joins a request that is already on its way (first load)
        refetch ? refetch({ cancelRefetch: false }) : undefined
      ))).then(
        (results) => !results.some((r: any) => r?.isError),
        () => false,
      ).then((ok) => {
        running.current = null;
        lastAt.current = Date.now();
        return ok;
      });
    }
    return running.current;
  }, []);

  const visible = focused && active;
  useEffect(() => {
    if (!visible) return undefined;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let wait = interval;
    const round = async () => {
      const ok = await run();
      if (stopped) return;
      wait = ok ? interval : Math.min(wait * 2, MAX_WAIT_MS);
      timer = setTimeout(round, wait);
    };
    timer = setTimeout(round, Math.max(0, lastAt.current + MIN_GAP_MS - Date.now()));
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [visible, interval, run]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    // a round that began before the pull may carry older data: ask again after it
    if (running.current) await running.current;
    await run();
    if (alive.current) setRefreshing(false);
  }, [run]);

  return { refreshing, onRefresh };
}
