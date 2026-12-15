/**
 * Client copies of the server's per-object rules (backend/api/object_perms.py),
 * so buttons are offered only when the server would accept the action.
 */
import { PermissionCode } from './permissions';
import { t } from './i18n';

export interface HkTaskLike {
  assigned_to?: number | null;
  created_by?: number | null;
}

/**
 * May the user start / complete this housekeeping task? Mirrors check_hk_task:
 * housekeeping.work and (housekeeping.supervise, or the task is assigned to /
 * created by the user). Starting may also take an unassigned task.
 */
export function canWorkOnHkTask(
  perms: Set<PermissionCode>,
  userId: number | null | undefined,
  task: HkTaskLike | null | undefined,
  action: 'start' | 'complete',
): boolean {
  if (!task || !perms.has('housekeeping.work')) return false;
  if (perms.has('housekeeping.supervise')) return true;
  const assigned = task.assigned_to ?? null;
  if (userId != null && (assigned === userId || (task.created_by ?? null) === userId)) return true;
  return action === 'start' && assigned === null;
}

/** Reservation statuses the server refuses to cancel (CancelReservationView). */
export const NOT_CANCELLABLE_STATUSES = ['CHECKED_IN', 'CHECKED_OUT', 'NO_SHOW', 'CANCELLED'];

export function canCancelReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('reservations.cancel') && !!status
    && !NOT_CANCELLABLE_STATUSES.includes(String(status).toUpperCase());
}

/** Reservation statuses whose details may no longer be edited. */
export const NOT_EDITABLE_STATUSES = ['CHECKED_OUT', 'NO_SHOW', 'CANCELLED'];

export function canEditReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('reservations.edit') && !!status
    && !NOT_EDITABLE_STATUSES.includes(String(status).toUpperCase());
}

/** The message for lists the server refused (403), e.g. ['guests'] -> "... see the guests list ...". */
export function deniedLookupMessage(names: string[]): string {
  if (!names.length) return '';
  return t('You do not have permission to see these lists: {lists}. Nothing can be chosen here. Ask a manager for access.', {
    lists: names.map((name) => t(name)).join(', '),
  });
}

/** New reservation form: needs the guests and room-type lists too (same as the /reservations/new route). */
export function canCreateReservation(perms: Set<PermissionCode>): boolean {
  return perms.has('reservations.create') && perms.has('guests.view') && perms.has('rooms.view');
}

/** ConfirmReservationView: reservations.edit, status PENDING or WAITLIST. */
export function canConfirmReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('reservations.edit') && ['PENDING', 'WAITLIST'].includes(String(status || '').toUpperCase());
}

/** NoShowView: reservations.cancel, status PENDING or CONFIRMED. */
export function canMarkNoShow(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('reservations.cancel') && ['PENDING', 'CONFIRMED'].includes(String(status || '').toUpperCase());
}

/** ReinstateNoShowView: reservations.reinstate, status NO_SHOW (the server also refuses stays already over). */
export function canReinstateReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('reservations.reinstate') && String(status || '').toUpperCase() === 'NO_SHOW';
}

/** Check-in from the reservation panel (CheckInView: status PENDING or CONFIRMED); picks a room from the room list (rooms.view). */
export function canCheckInReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('frontdesk.checkin') && perms.has('rooms.view')
    && ['PENDING', 'CONFIRMED'].includes(String(status || '').toUpperCase());
}

/** Check-out (ReservationCheckoutView): frontdesk.checkout, status CHECKED_IN. */
export function canCheckOutReservation(perms: Set<PermissionCode>, status: string | null | undefined): boolean {
  return perms.has('frontdesk.checkout') && String(status || '').toUpperCase() === 'CHECKED_IN';
}

export interface MtRequestLike {
  assigned_to?: number | null;
  reported_by?: number | null;
}

/**
 * May the user work on (claim / start / hold / resume / complete) this maintenance
 * request? Mirrors check_mt_request: maintenance.work and (maintenance.supervise, or
 * he reported it / it is assigned to him). An unassigned request (the pool) may be
 * taken: action 'take' (claim / start); other actions need it to be his.
 */
export function canWorkOnMtRequest(
  perms: Set<PermissionCode>,
  userId: number | null | undefined,
  req: MtRequestLike | null | undefined,
  action: 'take' | 'work' = 'work',
): boolean {
  if (!req || !perms.has('maintenance.work')) return false;
  if (perms.has('maintenance.supervise')) return true;
  const assigned = req.assigned_to ?? null;
  if (userId != null && (assigned === userId || (req.reported_by ?? null) === userId)) return true;
  return action === 'take' && assigned === null;
}
