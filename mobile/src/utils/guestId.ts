/**
 * Guest ID details (ID type / ID number) are shown only to people with the
 * permission 'guests.documents' (owner decision, Dec 2026). The server leaves them
 * out of every answer for everybody else and ignores them in their edits
 * (backend/api/guest_id.py); the app hides the fields - no empty inputs that look
 * like a missing ID - and never sends them.
 */
import { can, type PermUser } from './permissions';

export const GUEST_ID_PERMISSION = 'guests.documents';
export const GUEST_ID_FIELDS = ['id_type', 'id_number'] as const;

export function canSeeGuestId(user: PermUser | null | undefined): boolean {
  return can(user, GUEST_ID_PERMISSION);
}

/** The payload without the ID fields unless the user may see (and so edit) them. */
export function withoutGuestIdUnlessAllowed<T extends Record<string, any>>(payload: T, allowed: boolean): T {
  if (allowed) return payload;
  const out: Record<string, any> = { ...payload };
  for (const f of GUEST_ID_FIELDS) delete out[f];
  return out as T;
}

/** GuestEditScreen: what Save sends (VIP is stored as a numeric level). */
export function guestEditPayload(
  formData: Record<string, any> & { vip_status: boolean },
  currentVipLevel: unknown,
  allowed: boolean,
): Record<string, any> {
  const { vip_status, ...rest } = formData;
  const level = Number(currentVipLevel ?? 0) || 0;
  return withoutGuestIdUnlessAllowed({ ...rest, vip_level: vip_status ? Math.max(level, 1) : 0 }, allowed);
}
