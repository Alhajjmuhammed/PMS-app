/**
 * Reservation helpers (pure; see __tests__/reservations.test.ts).
 */

const toId = (v: any): number | null => {
  const n = typeof v === 'number' ? v : parseInt(String(v ?? ''), 10);
  return Number.isInteger(n) && n > 0 ? n : null;
};

/** CreateReservation route params from guest / room detail: {guestId?, roomId?}. */
export function createReservationParams(params: any): { guestId: number | null; roomId: number | null } {
  return { guestId: toId(params?.guestId), roomId: toId(params?.roomId) };
}

/** Message when a lookup list was refused (403), instead of "nothing found". */
export function lookupDeniedText(what: string): string {
  return `You do not have permission to see the ${what} list. Ask a manager for access.`;
}
