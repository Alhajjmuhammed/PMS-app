/**
 * Frontend fixes (Dec 2026 review): object rules, room choices, money nulls,
 * night-audit / route rules, user management mirror, user move payload.
 */
import { AxiosError } from 'axios';
import api from '../api';
import { setActingProperty } from '../actingProperty';
import { canCancelReservation, canEditReservation, canWorkOnHkTask, deniedLookupMessage } from '../objectRules';
import { loadRoomChoices, roomChoiceLabel, ROOM_CHOICES_URL } from '../roomChoices';
import { moneyOrDash, numberOrDash } from '../format';
import { decideRoute } from '../routes';
import { expand, ROLE_DEFAULTS, ALL_CODES } from '../permissions';
import { mayManageUser, targetPermissions } from '../roleGrid';
import { userEditPlan } from '../userForm';
import { isBadPropertyError } from '../apiErrors';

const client: any = (api as any).client;
const originalAdapter = client.defaults.adapter;
afterEach(() => {
  client.defaults.adapter = originalAdapter;
  localStorage.clear();
});

function fail(config: any, status: number, data: any = {}) {
  const response = { status, data, statusText: '', headers: {}, config };
  throw new AxiosError('fail', String(status), config, null, response as any);
}

describe('W1 housekeeping task rule (check_hk_task)', () => {
  const worker = new Set(['housekeeping.view', 'housekeeping.work']);
  const supervisor = new Set([...worker, 'housekeeping.supervise']);

  it('worker: own or created tasks; start also unassigned; never others', () => {
    expect(canWorkOnHkTask(worker, 5, { assigned_to: 5 }, 'complete')).toBe(true);
    expect(canWorkOnHkTask(worker, 5, { assigned_to: 9, created_by: 5 }, 'complete')).toBe(true);
    expect(canWorkOnHkTask(worker, 5, { assigned_to: 9, created_by: 1 }, 'complete')).toBe(false);
    expect(canWorkOnHkTask(worker, 5, { assigned_to: 9, created_by: 1 }, 'start')).toBe(false);
    expect(canWorkOnHkTask(worker, 5, { assigned_to: null }, 'start')).toBe(true);
    expect(canWorkOnHkTask(worker, 5, { assigned_to: null }, 'complete')).toBe(false);
  });

  it('supervisor: every task; nobody without housekeeping.work', () => {
    expect(canWorkOnHkTask(supervisor, 5, { assigned_to: 9 }, 'complete')).toBe(true);
    expect(canWorkOnHkTask(new Set(['housekeeping.view']), 5, { assigned_to: 5 }, 'start')).toBe(false);
  });
});

describe('W7 / W9 reservation actions', () => {
  const p = new Set(['reservations.cancel', 'reservations.edit']);
  it('no Cancel once checked in (the server refuses)', () => {
    expect(canCancelReservation(p, 'CONFIRMED')).toBe(true);
    expect(canCancelReservation(p, 'PENDING')).toBe(true);
    for (const st of ['CHECKED_IN', 'CHECKED_OUT', 'NO_SHOW', 'CANCELLED']) expect(canCancelReservation(p, st)).toBe(false);
    expect(canCancelReservation(new Set(), 'CONFIRMED')).toBe(false);
  });
  it('Edit for reservations.edit on open reservations', () => {
    expect(canEditReservation(p, 'CHECKED_IN')).toBe(true);
    expect(canEditReservation(p, 'CANCELLED')).toBe(false);
    expect(canEditReservation(new Set(['reservations.view']), 'CONFIRMED')).toBe(false);
  });
  it('names refused lookups', () => {
    expect(deniedLookupMessage(['guests'])).toMatch(/permission to see these lists: guests\./);
    expect(deniedLookupMessage([])).toBe('');
  });
});

describe('W2 room choices', () => {
  it('uses /rooms/choices/ when the server has it', async () => {
    localStorage.setItem('access_token', 't');
    const urls: string[] = [];
    client.defaults.adapter = async (config: any) => {
      urls.push(config.url);
      return { status: 200, data: [{ id: 1, room_number: '101', floor: 1, room_type: 'Deluxe' }], statusText: '', headers: {}, config };
    };
    const r = await loadRoomChoices(false);
    expect(urls).toEqual([ROOM_CHOICES_URL]);
    expect(r.source).toBe('choices');
    expect(roomChoiceLabel(r.rooms[0])).toBe('101 · Floor 1 · Deluxe');
  });

  it('falls back to /rooms/ on 404 for rooms.view holders only', async () => {
    localStorage.setItem('access_token', 't');
    const urls: string[] = [];
    client.defaults.adapter = async (config: any) => {
      urls.push(config.url);
      if (config.url === ROOM_CHOICES_URL) fail(config, 404);
      return { status: 200, data: { results: [{ id: 2, room_number: '102' }], next: null }, statusText: '', headers: {}, config };
    };
    const withView = await loadRoomChoices(true);
    expect(withView).toEqual({ rooms: [{ id: 2, room_number: '102', floor: undefined, room_type: undefined }], source: 'rooms' });
    urls.length = 0;
    const without = await loadRoomChoices(false);
    expect(urls).toEqual([ROOM_CHOICES_URL]);
    expect(without).toEqual({ rooms: [], source: 'none' });
  });

  it('a 403 gives no list and no toast', async () => {
    localStorage.setItem('access_token', 't');
    client.defaults.adapter = async (config: any) => fail(config, 403, { detail: 'no', code: 'permission_denied' });
    const seen: any[] = [];
    const onNotice = (e: Event) => seen.push((e as CustomEvent).detail);
    window.addEventListener('pms:api-notice', onNotice);
    const r = await loadRoomChoices(true);
    window.removeEventListener('pms:api-notice', onNotice);
    expect(r.source).toBe('none');
    expect(seen).toEqual([]);
  });
});

describe('W3 withheld money figures', () => {
  it('null / undefined show a dash, numbers are formatted', () => {
    expect(moneyOrDash(null)).toBe('—');
    expect(moneyOrDash(undefined)).toBe('—');
    expect(moneyOrDash('12.5')).toBe('12.50');
    expect(moneyOrDash(0)).toBe('0.00');
    expect(numberOrDash(null, 1, '%')).toBe('—');
    expect(numberOrDash(72.345, 1, '%')).toBe('72.3%');
  });
});

describe('W4 bad_property', () => {
  it('is recognised and clears the stored property', async () => {
    localStorage.setItem('access_token', 't');
    setActingProperty({ id: 9, name: 'Gone' });
    client.defaults.adapter = async (config: any) => fail(config, 400, { detail: 'Unknown property.', code: 'bad_property' });
    let err: any;
    await api.get('/api/v1/auth/me/').catch((e) => { err = e; });
    expect(isBadPropertyError(err)).toBe(true);
    expect(localStorage.getItem('acting_property')).toBeNull();
    expect(localStorage.getItem('access_token')).toBe('t');
  });
});

describe('W10 route rules (all-of)', () => {
  const user = { is_superuser: false };
  it('/reservations/new needs reservations.create, guests.view and rooms.view', () => {
    expect(decideRoute('/reservations/new', user, new Set(['reservations.create', 'reservations.view']))).toBe('deny');
    expect(decideRoute('/reservations/new', user, new Set(['reservations.create', 'guests.view', 'rooms.view']))).toBe('allow');
  });
  it('/checkin needs the page it redirects to', () => {
    expect(decideRoute('/checkin', user, new Set(['frontdesk.checkin', 'frontdesk.view']))).toBe('deny');
    expect(decideRoute('/checkin', user, new Set(['frontdesk.checkin', 'reservations.view']))).toBe('allow');
  });
});

describe('W5 may_manage_user mirror', () => {
  const sets = Object.entries(ROLE_DEFAULTS).map(([code, codes]) => ({ code, permissions: Array.from(expand(codes)) }));
  const ctx = (perms: string[], extra: Partial<{ systemAdmin: boolean; propertyAdmin: boolean }> = {}) => ({
    selfId: 1, systemAdmin: false, propertyAdmin: false, permissions: expand(perms), ...extra,
  });
  const fd = { id: 2, role: 'FRONT_DESK' };
  const manager = { id: 3, role: 'MANAGER' };
  const owner = { id: 4, role: 'ADMIN' };

  it('never oneself, never an owner unless system admin', () => {
    expect(mayManageUser({ id: 1, role: 'FRONT_DESK' }, [], ctx(ALL_CODES, { propertyAdmin: true }))).toBe(false);
    expect(mayManageUser(owner, null, ctx(ALL_CODES, { propertyAdmin: true }))).toBe(false);
    expect(mayManageUser(owner, null, ctx(ALL_CODES, { systemAdmin: true }))).toBe(true);
  });

  it('owner manages managers; a delegate only weaker staff who do not manage people', () => {
    expect(mayManageUser(manager, targetPermissions(manager, sets, []), ctx(ALL_CODES, { propertyAdmin: true }))).toBe(true);
    const delegate = ctx([...ROLE_DEFAULTS.FRONT_DESK, 'users.manage']);
    expect(mayManageUser(fd, targetPermissions(fd, sets, []), delegate)).toBe(true);
    expect(mayManageUser(manager, targetPermissions(manager, sets, []), delegate)).toBe(false);
    const hk = { id: 5, role: 'HOUSEKEEPING' };
    expect(mayManageUser(hk, targetPermissions(hk, sets, []), delegate)).toBe(false);
  });

  it('uses the property saved set / custom role when known', () => {
    const delegate = ctx([...ROLE_DEFAULTS.FRONT_DESK, 'users.manage']);
    const saved = [{ code: 'HOUSEKEEPING', permissions: ['rooms.view'] }];
    expect(mayManageUser({ id: 5, role: 'HOUSEKEEPING' }, targetPermissions({ id: 5, role: 'HOUSEKEEPING' }, saved, []), delegate)).toBe(true);
    const cr = { id: 6, role: 'FRONT_DESK', custom_role: 77 };
    expect(targetPermissions(cr, sets, [{ id: 77, effective_permissions: ['users.manage', 'users.view'] }])).toEqual(['users.manage', 'users.view']);
    expect(mayManageUser(cr, ['users.manage', 'users.view'], delegate)).toBe(false);
    expect(mayManageUser(cr, null, delegate)).toBe(false);
  });

  it('nobody without users.manage / roles.manage', () => {
    expect(mayManageUser(fd, [], ctx(['users.view']))).toBe(false);
  });
});

describe('W6 moving a user to another property', () => {
  const before = {
    email: 'a@b.c', first_name: 'A', last_name: 'B', phone: '', role: 'FRONT_DESK', is_active: true,
    assigned_property: 1, custom_role: 12,
  };
  const form = {
    email: 'a@b.c', first_name: 'A', last_name: 'B', phone: '', role: 'FRONT_DESK', is_active: true,
    password: '', assigned_property: 1 as string | number, custom_role: 12 as string | number,
  };

  it('sends custom_role: null with the property change and no separate assignment', () => {
    const plan = userEditPlan(before, { ...form, assigned_property: 2 }, { systemAdmin: true, canUseCustomRoles: true });
    expect(plan.patch).toEqual({ assigned_property: 2, custom_role: null });
    expect(plan.assignCustomRole).toBeUndefined();
  });

  it('same property: changes the custom role through the assignment endpoint', () => {
    const plan = userEditPlan(before, { ...form, custom_role: '' }, { systemAdmin: true, canUseCustomRoles: true });
    expect(plan.patch).toEqual({});
    expect(plan.assignCustomRole).toBeNull();
  });
});
