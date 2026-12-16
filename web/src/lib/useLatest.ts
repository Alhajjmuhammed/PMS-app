import { useCallback, useRef } from 'react';

/**
 * A list is asked for again with every filter, date and page. On a slow line the answer to
 * the first question can come after the one to the last: only the last one may be shown.
 *
 *   const asking = useLatest();
 *   const current = asking();          // before the request
 *   if (!current()) return;            // after it
 */
export function useLatest(): () => () => boolean {
  const count = useRef(0);
  return useCallback(() => {
    const mine = count.current += 1;
    return () => mine === count.current;
  }, []);
}
