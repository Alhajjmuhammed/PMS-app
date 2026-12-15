/**
 * Notification links (`link`, a web-app path such as "/reservations/12") -> the app
 * screen that shows the same record. Only paths the app has a screen for are mapped;
 * the screen still needs the user's permission (canAccessScreen(target.screen)).
 */
export interface LinkTarget {
  /** Bottom tab that holds the screen. */
  tab: string;
  /** Screen inside the tab's stack (the permission rule is the screen's). */
  screen: string;
  params?: Record<string, number>;
}

const DETAIL: Record<string, { tab: string; screen: string; param: string }> = {
  reservations: { tab: 'Reservations', screen: 'ReservationDetail', param: 'id' },
  guests: { tab: 'Guests', screen: 'GuestDetail', param: 'id' },
  rooms: { tab: 'Rooms', screen: 'RoomDetail', param: 'id' },
  housekeeping: { tab: 'Housekeeping', screen: 'HousekeepingTask', param: 'taskId' },
  maintenance: { tab: 'Maintenance', screen: 'MaintenanceRequest', param: 'requestId' },
};

const LIST: Record<string, { tab: string; screen: string }> = {
  reservations: { tab: 'Reservations', screen: 'ReservationList' },
  guests: { tab: 'Guests', screen: 'GuestList' },
  rooms: { tab: 'Rooms', screen: 'RoomList' },
  housekeeping: { tab: 'Housekeeping', screen: 'HousekeepingList' },
  maintenance: { tab: 'Maintenance', screen: 'MaintenanceList' },
  billing: { tab: 'Billing', screen: 'InvoiceList' },
  pos: { tab: 'POS', screen: 'OrderHistory' },
};

/** The app screen for a notification link, or null when the app has none. */
export function notificationTarget(link: string | null | undefined): LinkTarget | null {
  if (!link || typeof link !== 'string') return null;
  // Accept "/x/1", "x/1" and full URLs of the web app
  const path = link.replace(/^[a-z]+:\/\/[^/]+/i, '').split(/[?#]/)[0];
  const parts = path.split('/').filter(Boolean);
  if (parts.length === 1 && LIST[parts[0]]) return { ...LIST[parts[0]] };
  if (parts.length === 2 && DETAIL[parts[0]] && /^\d+$/.test(parts[1])) {
    const d = DETAIL[parts[0]];
    return { tab: d.tab, screen: d.screen, params: { [d.param]: Number(parts[1]) } };
  }
  return null;
}

/**
 * Where a tapped notification leads: the record it is about when the person may open it,
 * else the notification itself, else the list. `own`: the notification as the server
 * answered for the signed-in person; null when the server does not know it for them (it was
 * for somebody who used this phone before); undefined when there was no answer.
 */
export function tapTarget(
  data: { id: number | null; link: string | null },
  own: { id: number; link?: string | null } | null | undefined,
  mayOpen: (screen: string) => boolean,
): LinkTarget {
  const list: LinkTarget = { tab: 'Notifications', screen: 'NotificationList' };
  if (own === null) return list;
  const target = notificationTarget(own ? own.link : data.link);
  if (target && mayOpen(target.tab) && mayOpen(target.screen)) return target;
  return own ? { tab: 'Notifications', screen: 'NotificationDetail', params: { id: own.id } } : list;
}
