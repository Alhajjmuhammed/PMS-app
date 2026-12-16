/**
 * Mobile fixes (Dec 2026 review): property choice for system admins, 403 /
 * bad_property handling, withheld money figures, CreateReservation rule and
 * params, room choices, local-only logout.
 */
import * as SecureStore from 'expo-secure-store';
import { AxiosError } from 'axios';
import api, { authApi, isBadProperty, isProfileUrl } from '../../services/api';
import { findRoomByNumber, loadRoomChoices } from '../../services/roomChoices';
import { authEvents, throttle } from '../authEvents';
import { getActingPropertyId, setActingPropertyId } from '../actingProperty';
import { canAccessScreen, needsPropertyChoice, ALL_PERMISSIONS } from '../permissions';
import { dashboardSource } from '../dashboard';
import {
  money, moneyOrDash, numberOrDash, propertyCurrency, setPropertyCurrency,
} from '../format';
import { createReservationParams, lookupDeniedText } from '../reservations';

const originalAdapter = (api.defaults as any).adapter;
const fail = (config: any, status: number, data: any = {}) => {
  const response = { status, data, statusText: '', headers: {}, config };
  throw new AxiosError('fail', String(status), config, null, response as any);
};

beforeEach(() => {
  (SecureStore.getItemAsync as jest.Mock).mockResolvedValue('tok');
  (SecureStore.deleteItemAsync as jest.Mock).mockResolvedValue(undefined);
});
afterEach(async () => {
  (api.defaults as any).adapter = originalAdapter;
  authEvents.onForbidden(null);
  authEvents.onPropertyGone(null);
  await setActingPropertyId(null);
  jest.clearAllMocks();
});

describe('M1 system admin must pick a property', () => {
  const root = { is_superuser: true, is_system_admin: true, permissions: [...ALL_PERMISSIONS] };

  it('hotel screens need a property; dashboard, properties, profile do not', () => {
    expect(needsPropertyChoice(root, 'ReservationList')).toBe(true);
    expect(needsPropertyChoice(root, 'Rooms')).toBe(true);
    for (const s of ['Dashboard', 'Properties', 'PropertyList', 'Profile', 'Notifications']) {
      expect(needsPropertyChoice(root, s)).toBe(false);
    }
    expect(needsPropertyChoice({ ...root, acting_property: { id: 2, name: 'H' } }, 'ReservationList')).toBe(false);
    expect(needsPropertyChoice({ role: 'MANAGER', permissions: ['reservations.view'] }, 'ReservationList')).toBe(false);
  });

  it('no dashboard figures until a property is chosen', () => {
    expect(dashboardSource(root)).toBeNull();
    expect(dashboardSource({ ...root, acting_property: { id: 2 } })).toBe('reports');
  });
});

describe('M2 403 and bad_property on any request', () => {
  it('a 403 asks for a permission re-read, except for /auth/me itself', async () => {
    const forbidden = jest.fn();
    authEvents.onForbidden(forbidden);
    (api.defaults as any).adapter = async (config: any) => fail(config, 403, { detail: 'no', code: 'permission_denied' });
    await expect(api.get('/rooms/')).rejects.toBeTruthy();
    expect(forbidden).toHaveBeenCalledTimes(1);
    await expect(api.get('/auth/me/')).rejects.toBeTruthy();
    expect(forbidden).toHaveBeenCalledTimes(1);
    expect(isProfileUrl('/auth/me/')).toBe(true);
    expect(isProfileUrl('/rooms/')).toBe(false);
  });

  it('bad_property on any request forgets the property and tells the app', async () => {
    const gone = jest.fn();
    authEvents.onPropertyGone(gone);
    await setActingPropertyId(9);
    (api.defaults as any).adapter = async (config: any) => fail(config, 400, { detail: 'Unknown property.', code: 'bad_property' });
    await expect(api.get('/reservations/')).rejects.toMatchObject({ statusCode: 400, code: 'bad_property' });
    expect(getActingPropertyId()).toBeNull();
    expect(gone).toHaveBeenCalledTimes(1);
    expect(isBadProperty(400, { code: 'bad_property' })).toBe(true);
    expect(isBadProperty(400, { code: 'invalid' })).toBe(false);
  });

  it('throttle drops calls inside the window', () => {
    let t = 0;
    const fn = jest.fn();
    const th = throttle(fn, 1000, () => t);
    th(); th(); t = 500; th(); t = 1200; th();
    expect(fn).toHaveBeenCalledTimes(2);
  });
});

describe('logout is local only', () => {
  it('there is no server logout call (it would delete the shared token)', () => {
    expect((authApi as any).logout).toBeUndefined();
  });
});

describe('W3 withheld money', () => {
  it('null shows a dash, never 0.00', () => {
    expect(moneyOrDash(null)).toBe('—');
    expect(moneyOrDash(undefined)).toBe('—');
    expect(moneyOrDash('150')).toBe('150.00');
    expect(moneyOrDash(12.345, 0)).toBe('12');
    expect(numberOrDash(null, 1, '%')).toBe('—');
    expect(numberOrDash('55.55', 1, '%')).toBe('55.5%');
  });
});

describe('money', () => {
  afterEach(() => setPropertyCurrency(null));

  it("uses the property's currency; shillings have no decimals", () => {
    setPropertyCurrency('TZS');
    expect(money('150000.00')).toBe('TZS 150,000');
    expect(money(1234567)).toBe('TZS 1,234,567');
    expect(money(-5000)).toBe('-TZS 5,000');
    expect(money(null)).toBe('TZS 0');
    expect(money(0.44)).toBe('TZS 0.44');
    expect(moneyOrDash('99.4')).toBe('TZS 99');
    expect(propertyCurrency()).toBe('TZS');
  });

  it("other currencies keep two decimals; the record's own currency wins", () => {
    setPropertyCurrency('USD');
    expect(money(1234.5)).toBe('USD 1,234.50');
    expect(money(5, 'TZS')).toBe('TZS 5');
    expect(moneyOrDash(1234.5, 0)).toBe('USD 1,235');
  });

  it('no currency known: the plain number', () => {
    expect(money(10)).toBe('10.00');
  });
});

describe('CreateReservation', () => {
  it('needs reservations.create + guests.view + rooms.view', () => {
    expect(canAccessScreen({ role: 'X', permissions: ['reservations.create', 'reservations.view'] }, 'CreateReservation')).toBe(false);
    expect(canAccessScreen({ role: 'X', permissions: ['reservations.create', 'guests.view', 'rooms.view'] }, 'CreateReservation')).toBe(true);
  });

  it('reads guestId / roomId passed from guest / room detail', () => {
    expect(createReservationParams({ guestId: 5 })).toEqual({ guestId: 5, roomId: null });
    expect(createReservationParams({ roomId: '12' })).toEqual({ guestId: null, roomId: 12 });
    expect(createReservationParams(undefined)).toEqual({ guestId: null, roomId: null });
    expect(createReservationParams({ guestId: 'x' })).toEqual({ guestId: null, roomId: null });
  });

  it('a refused lookup says so', () => {
    expect(lookupDeniedText('guests')).toMatch(/permission to see the guests list/);
  });
});

describe('M3 room choices', () => {
  it('uses /rooms/choices/', async () => {
    const urls: string[] = [];
    (api.defaults as any).adapter = async (config: any) => {
      urls.push(config.url);
      return { status: 200, data: [{ id: 3, room_number: '201', floor: 2 }], statusText: '', headers: {}, config };
    };
    const r = await loadRoomChoices(false);
    expect(urls).toEqual(['/rooms/choices/']);
    expect(r.source).toBe('choices');
    expect(findRoomByNumber(r.rooms, ' 201 ')?.id).toBe(3);
    expect(findRoomByNumber(r.rooms, '999')).toBeNull();
  });

  it('404: /rooms/ with rooms.view, else no list', async () => {
    const urls: string[] = [];
    (api.defaults as any).adapter = async (config: any) => {
      urls.push(config.url);
      if (config.url === '/rooms/choices/') fail(config, 404);
      return { status: 200, data: [{ id: 4, room_number: '301' }], statusText: '', headers: {}, config };
    };
    expect((await loadRoomChoices(true)).source).toBe('rooms');
    urls.length = 0;
    expect(await loadRoomChoices(false)).toEqual({ rooms: [], source: 'none' });
    expect(urls).toEqual(['/rooms/choices/']);
  });

  it('a lost connection is not "no list for you"', async () => {
    (api.defaults as any).adapter = async (config: any) => { throw new AxiosError('Network Error', 'ERR_NETWORK', config); };
    await expect(loadRoomChoices(true)).rejects.toBeTruthy();
    (api.defaults as any).adapter = async (config: any) => fail(config, 502);
    await expect(loadRoomChoices(true)).rejects.toBeTruthy();
  });
});
