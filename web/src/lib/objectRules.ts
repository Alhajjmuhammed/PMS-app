/**
 * Client copies of the server's per-object rules (backend/api/object_perms.py),
 * so buttons are offered only when the server would accept the action.
 */
import { PermissionCode } from './permissions';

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
  const what = names.length > 1 ? `${names.join(' and ')} lists` : `${names[0]} list`;
  return `You do not have permission to see the ${what}, so nothing can be chosen here. Ask a manager for access.`;
}
