/** Phone notifications: registered for the right person, quiet without the owner's project id. */
const ID = '12345678-1234-4234-8234-123456789abc';

const mockConstants: any = {};
jest.mock('expo-constants', () => ({ __esModule: true, default: mockConstants }));
const mockPush: any = {};
jest.mock('expo-notifications', () => mockPush);
const mockApi = { post: jest.fn() };
jest.mock('../api', () => ({ __esModule: true, default: mockApi }));
const mockDelete = jest.fn();
jest.mock('axios', () => ({ __esModule: true, default: { delete: (...args: any[]) => mockDelete(...args) } }));
const mockStore: Record<string, string> = {};
jest.mock('expo-secure-store', () => ({
  getItemAsync: jest.fn(async (k: string) => mockStore[k] ?? null),
  setItemAsync: jest.fn(async (k: string, v: string) => { mockStore[k] = v; }),
  deleteItemAsync: jest.fn(async (k: string) => { delete mockStore[k]; }),
}));

const load = (): typeof import('../notifications') => {
  let mod: any;
  jest.isolateModules(() => { mod = require('../notifications'); });
  return mod;
};

beforeEach(() => {
  jest.spyOn(console, 'log').mockImplementation(() => undefined);
  Object.keys(mockStore).forEach((k) => delete mockStore[k]);
  Object.keys(mockConstants).forEach((k) => delete mockConstants[k]);
  mockConstants.expoConfig = { extra: { eas: { projectId: ID } } };
  Object.assign(mockPush, {
    setNotificationHandler: jest.fn(),
    setNotificationChannelAsync: jest.fn().mockResolvedValue(null),
    getPermissionsAsync: jest.fn().mockResolvedValue({ status: 'granted' }),
    requestPermissionsAsync: jest.fn().mockResolvedValue({ status: 'granted' }),
    getExpoPushTokenAsync: jest.fn().mockResolvedValue({ data: 'ExponentPushToken[a]' }),
    unregisterForNotificationsAsync: jest.fn().mockResolvedValue(undefined),
    dismissAllNotificationsAsync: jest.fn().mockResolvedValue(undefined),
  });
  mockApi.post.mockReset().mockResolvedValue({});
  mockDelete.mockReset().mockResolvedValue({});
});
afterEach(() => jest.restoreAllMocks());

it.each([undefined, '', 'your-project-id', 'PUT-THE-EXPO-PROJECT-ID-HERE', 5])('project id %p is not set up: nothing happens', async (id) => {
  mockConstants.expoConfig = { extra: { eas: { projectId: id } } };
  const push = load();
  expect(push.pushProjectId()).toBeNull();
  expect(await push.pushPermission()).toBe('unavailable');
  expect(await push.registerForPushNotifications({ ask: true })).toBe(false);
  expect(mockPush.requestPermissionsAsync).not.toHaveBeenCalled();
  expect(mockPush.getExpoPushTokenAsync).not.toHaveBeenCalled();
  expect(mockApi.post).not.toHaveBeenCalled();
});

it('Expo Go: nothing happens', async () => {
  mockConstants.appOwnership = 'expo';
  const push = load();
  expect(push.pushAvailable()).toBe(false);
  expect(await push.registerForPushNotifications()).toBe(false);
  push.addNotificationReceivedListener(jest.fn()).remove();
  await push.unregisterFromPushNotifications('t');
});

it('registers with the project id of the app config', async () => {
  expect(await load().registerForPushNotifications()).toBe(true);
  expect(mockPush.getExpoPushTokenAsync).toHaveBeenCalledWith({ projectId: ID });
  expect(mockApi.post).toHaveBeenCalledWith('/notifications/register-device/', { token: 'ExponentPushToken[a]', platform: 'IOS' });
});

it('does not ask for the permission by itself', async () => {
  mockPush.getPermissionsAsync.mockResolvedValue({ status: 'undetermined', canAskAgain: true });
  const push = load();
  expect(await push.pushPermission()).toBe('ask');
  expect(await push.registerForPushNotifications()).toBe(false);
  expect(mockPush.requestPermissionsAsync).not.toHaveBeenCalled();
  expect(await push.registerForPushNotifications({ ask: true })).toBe(true);
  mockPush.getPermissionsAsync.mockResolvedValue({ status: 'denied', canAskAgain: false });
  expect(await push.pushPermission()).toBe('blocked');
});

it('a failure is quiet', async () => {
  mockPush.getExpoPushTokenAsync.mockRejectedValue(new Error('no Google services'));
  expect(await load().registerForPushNotifications()).toBe(false);
});

it('does not register for somebody who signed out meanwhile', async () => {
  expect(await load().registerForPushNotifications({ stillSignedIn: () => false })).toBe(false);
  expect(mockApi.post).not.toHaveBeenCalled();
});

describe('sign-out', () => {
  it('tells the server with the token of the session that ends', async () => {
    const push = load();
    await push.registerForPushNotifications();
    await push.unregisterFromPushNotifications('old-session');
    const [url, options] = mockDelete.mock.calls[0];
    expect(url).toMatch(/\/notifications\/register-device\/$/);
    expect(options.data).toEqual({ token: 'ExponentPushToken[a]' });
    expect(options.headers.Authorization).toBe('Token old-session');
    expect(mockPush.unregisterForNotificationsAsync).not.toHaveBeenCalled();
    expect(mockPush.dismissAllNotificationsAsync).toHaveBeenCalled();
    await push.unregisterFromPushNotifications('old-session');
    expect(mockDelete).toHaveBeenCalledTimes(1);
  });

  it.each([['no connection', 'old'], ['session already over', null]])('%s: the phone drops its address', async (_why, auth) => {
    mockDelete.mockRejectedValue(new Error('Network Error'));
    const push = load();
    await push.registerForPushNotifications();
    await push.unregisterFromPushNotifications(auth);
    expect(mockPush.unregisterForNotificationsAsync).toHaveBeenCalledTimes(1);
  });

  it('is finished before the next person is registered', async () => {
    const order: string[] = [];
    mockDelete.mockImplementation(async () => { await new Promise((r) => setTimeout(r, 20)); order.push('forget'); });
    mockApi.post.mockImplementation(async () => { order.push('register'); });
    const push = load();
    await push.registerForPushNotifications();
    push.unregisterFromPushNotifications('a');
    await push.registerForPushNotifications();
    expect(order).toEqual(['register', 'forget', 'register']);
  });
});

it('takes only what fits from a notification', () => {
  const push = load();
  const note = (data: any) => ({ request: { content: { data } } });
  expect(push.pushData(note({ notification_id: 5, link: '/reservations/1' }))).toEqual({ id: 5, link: '/reservations/1' });
  expect(push.pushData(note({ notification_id: 'x', link: { a: 1 } }))).toEqual({ id: null, link: null });
  expect(push.pushData(undefined)).toEqual({ id: null, link: null });
});
