/** Smaller pieces of the Dec 2026 mobile roles audit. */
import { notificationTarget } from '../notificationLinks';
import { shouldRetryQuery } from '../queryRetry';
import { can, canAccessScreen, canDo, effectivePermissions } from '../permissions';

describe('notification links', () => {
  it('maps web paths of records to app screens', () => {
    expect(notificationTarget('/reservations/12')).toEqual({ tab: 'Reservations', screen: 'ReservationDetail', params: { id: 12 } });
    expect(notificationTarget('https://pms.example.com/maintenance/7?x=1')).toEqual(
      { tab: 'Maintenance', screen: 'MaintenanceRequest', params: { requestId: 7 } });
    expect(notificationTarget('/housekeeping/4')).toEqual({ tab: 'Housekeeping', screen: 'HousekeepingTask', params: { taskId: 4 } });
    expect(notificationTarget('/billing')).toEqual({ tab: 'Billing', screen: 'InvoiceList' });
  });

  it('no target for unknown paths or none', () => {
    for (const link of ['', null, undefined, '/roles', '/reservations/new', '/reservations/1/edit', 'javascript:x']) {
      expect(notificationTarget(link as any)).toBeNull();
    }
  });

  it('the target screen still needs the permission', () => {
    const t = notificationTarget('/reservations/3')!;
    const hk = { id: 1, permissions: ['housekeeping.view'] };
    expect(canAccessScreen(hk, t.screen)).toBe(false);
  });
});

describe('query retries', () => {
  it('never retries a 4xx (403 shows at once), retries network / 5xx twice', () => {
    expect(shouldRetryQuery(0, { statusCode: 403 })).toBe(false);
    expect(shouldRetryQuery(0, { response: { status: 404 } })).toBe(false);
    expect(shouldRetryQuery(0, { statusCode: 400 })).toBe(false);
    expect(shouldRetryQuery(0, { statusCode: 503 })).toBe(true);
    expect(shouldRetryQuery(1, { message: 'Network Error' })).toBe(true);
    expect(shouldRetryQuery(2, { message: 'Network Error' })).toBe(false);
  });
});

describe('old-server fallback follows the module switches', () => {
  it('owner / role defaults lose the codes of switched-off modules', () => {
    const owner = { id: 1, role: 'ADMIN', modules: ['rooms', 'reservations', 'guests', 'frontdesk', 'property'] };
    expect(can(owner, 'reservations.create')).toBe(true);
    expect(can(owner, 'pos.view')).toBe(false);
    expect(can(owner, 'billing.view')).toBe(false);
    const desk = { id: 2, role: 'FRONT_DESK', modules: ['rooms', 'reservations', 'guests', 'frontdesk'] };
    expect(can(desk, 'frontdesk.checkin')).toBe(true);
    expect(can(desk, 'billing.view')).toBe(false);
    expect(effectivePermissions({ role: 'ADMIN' }).has('pos.view')).toBe(true);
  });
});

describe('buttons per permission', () => {
  it('check-in / check-out screens need the booking (and the free rooms) too', () => {
    expect(canAccessScreen({ permissions: ['frontdesk.checkin'] }, 'CheckIn')).toBe(false);
    expect(canAccessScreen({ permissions: ['frontdesk.checkin', 'reservations.view', 'rooms.view'] }, 'CheckIn')).toBe(true);
    expect(canAccessScreen({ permissions: ['frontdesk.checkout'] }, 'CheckOut')).toBe(false);
    expect(canAccessScreen({ permissions: ['frontdesk.checkout', 'reservations.view'] }, 'CheckOut')).toBe(true);
  });

  it('unknown actions are denied', () => {
    expect(canDo({ permissions: ['reservations.cancel'] }, 'reservation.cancel')).toBe(true);
    expect(canDo({ permissions: ['reservations.cancel'] }, 'reservation.delete')).toBe(false);
  });
});
