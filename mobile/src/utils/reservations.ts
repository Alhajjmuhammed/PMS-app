/**
 * Reservation helpers (pure; see __tests__/reservations.test.ts).
 */
import { t } from '../i18n';

const toId = (v: any): number | null => {
  const n = typeof v === 'number' ? v : parseInt(String(v ?? ''), 10);
  return Number.isInteger(n) && n > 0 ? n : null;
};

/** CreateReservation route params from guest / room detail: {guestId?, roomId?}. */
export function createReservationParams(params: any): { guestId: number | null; roomId: number | null } {
  return { guestId: toId(params?.guestId), roomId: toId(params?.roomId) };
}

/** Message when a lookup list was refused (403), instead of "nothing found". */
export function lookupDeniedText(what: 'guests' | 'room types'): string {
  return what === 'guests'
    ? t('You do not have permission to see the guests list. Ask a manager for access.')
    : t('You do not have permission to see the room types list. Ask a manager for access.');
}
