import type { TabName } from '../utils/permissions';

/** Narrowest tab whose name can still be read. */
const MIN_TAB_WIDTH = 72;

/** Tabs with a button in the bar, and the rest, which are listed under "More". */
export function splitTabs(tabs: TabName[], width: number): { shown: TabName[]; more: TabName[] } {
  const room = Math.max(4, Math.floor(width / MIN_TAB_WIDTH));
  if (tabs.length <= room) return { shown: tabs, more: [] };
  return { shown: tabs.slice(0, room - 1), more: tabs.slice(room - 1) };
}
