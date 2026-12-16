/** The order screen on a phone, a list that keeps its rows, and taps on notifications. */
import React from 'react';
import * as RN from 'react-native';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import POSScreen from '../POSScreen';
import ArrivalsScreen from '../frontdesk/ArrivalsScreen';
import NotificationPreferencesScreen from '../notifications/NotificationPreferencesScreen';
import NotificationProvider from '../../components/NotificationProvider';

let mockWidth = 360;
jest.mock('react-native/Libraries/Utilities/useWindowDimensions', () => ({
  __esModule: true, default: () => ({ width: mockWidth, height: 640, scale: 2, fontScale: 1 }),
}));

const mockApi = {
  preferences: jest.fn(), savePreferences: jest.fn(), outlets: jest.fn(), menu: jest.fn(), create: jest.fn(), arrivals: jest.fn(), get: jest.fn(), markRead: jest.fn(),
};
jest.mock('../../services/apiServices', () => ({
  posApi: {
    outlets: { list: () => mockApi.outlets() },
    menu: { get: () => mockApi.menu() },
    orders: { createWithItems: (b: any) => mockApi.create(b) },
  },
  frontdeskApi: { arrivals: () => mockApi.arrivals() },
  notificationsApi: {
    get: (id: number) => mockApi.get(id),
    markRead: (id: number) => mockApi.markRead(id),
    preferences: () => mockApi.preferences(),
    savePreferences: (kinds: any) => mockApi.savePreferences(kinds),
  },
}));
jest.mock('@react-navigation/native', () => ({ useIsFocused: () => true, DefaultTheme: { colors: {} } }));
jest.mock('@expo/vector-icons', () => ({ Ionicons: () => null }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));
jest.mock('../../hooks/usePermissions', () => ({ usePermissions: () => ({ canAccessScreen: () => true }) }));
let mockUser: any = null;
jest.mock('../../contexts/AuthContext', () => ({ useAuth: () => ({ user: mockUser }) }));
const mockOpen = jest.fn();
jest.mock('../../navigation/navigationRef', () => ({ openScreen: (...a: any[]) => mockOpen(...a) }));
const mockPush: any = {};
jest.mock('../../services/notifications', () => ({
  ...['addNotificationReceivedListener', 'addNotificationResponseListener', 'addPushTokenListener', 'pushAvailable',
    'pushPermission', 'registerForPushNotifications', 'rememberAsked', 'takeLaunchNotification', 'wasAsked']
    .reduce((all: any, name) => ({ ...all, [name]: (...a: any[]) => mockPush[name](...a) }), {}),
  pushData: (n: any) => n.data,
}));

let tree: any;
let client: QueryClient;
const metrics = { frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } };
const { SafeAreaProvider } = require('react-native-safe-area-context');
const app = (node: React.ReactNode) => (
  <SafeAreaProvider initialMetrics={metrics}>
    <QueryClientProvider client={client}><PaperProvider>{node}</PaperProvider></QueryClientProvider>
  </SafeAreaProvider>
);
const settle = (ms = 20) => act(async () => { await jest.advanceTimersByTimeAsync(ms); });
const show = async (node: React.ReactNode) => {
  await act(async () => { tree = renderer.create(app(node)); });
  await settle();
};
const texts = (): string => {
  const out: string[] = [];
  const walk = (n: any) => {
    if (n === null || n === undefined) return;
    if (typeof n === 'string') out.push(n);
    else if (Array.isArray(n)) n.forEach(walk);
    else walk(n.children);
  };
  walk(tree.toJSON());
  return out.join('|');
};
const press = async (match: (node: any) => boolean) => {
  const node = tree.root.findAll((n: any) => typeof n.props?.onPress === 'function' && match(n))[0];
  await act(async () => { node.props.onPress(); });
  await settle(400);
};
const label = (text: string) => (n: any) => n.props.accessibilityLabel === text;
const child = (text: string) => (n: any) => n.props.children === text;

beforeEach(() => {
  jest.useFakeTimers();
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 300000, gcTime: Infinity } } });
  mockApi.outlets.mockResolvedValue({ data: [{ id: 1, name: 'Bar' }] });
  mockApi.menu.mockResolvedValue({ data: { categories: [{ id: 1, name: 'Food', items: [{ id: 10, name: 'Ugali', price: '5000.00', category: 1 }] }] } });
  mockApi.create.mockResolvedValue({ data: { order_number: 'O-1', total: '10000' } });
  mockApi.markRead.mockResolvedValue({});
  mockUser = { id: 1 };
  Object.assign(mockPush, {
    addNotificationReceivedListener: jest.fn(() => ({ remove: jest.fn() })),
    addNotificationResponseListener: jest.fn(() => ({ remove: jest.fn() })),
    addPushTokenListener: jest.fn(() => ({ remove: jest.fn() })),
    pushAvailable: jest.fn(() => true),
    pushPermission: jest.fn().mockResolvedValue('granted'),
    registerForPushNotifications: jest.fn().mockResolvedValue(true),
    rememberAsked: jest.fn(),
    takeLaunchNotification: jest.fn().mockResolvedValue(null),
    wasAsked: jest.fn().mockResolvedValue(false),
  });
  mockOpen.mockClear();
});
afterEach(() => {
  act(() => tree.unmount());
  client.clear();
  jest.useRealTimers();
  jest.clearAllMocks();
});

describe('order screen, 360 wide', () => {
  const at = (width: number) => { mockWidth = width; };

  it('one column; the order opens as a sheet and is sent once', async () => {
    at(360);
    await show(<POSScreen />);
    await act(async () => { tree.root.findAll((n: any) => n.props?.style && typeof n.props.onPress === 'function')[0].props.onPress(); });
    await settle();
    expect(tree.root.findByType(RN.FlatList).props.numColumns).toBe(1);
    expect(texts()).not.toContain('Current Order');
    await press(label('Add Ugali'));
    await press(label('Add Ugali'));
    expect(texts()).toContain('Order: 2 items · 10,000.00');
    expect(texts()).not.toContain('Current Order');
    await press((n) => String(n.props.children).startsWith('Order: 2 items'));
    expect(texts()).toContain('Current Order');
    await press(label('One less Ugali'));
    expect(texts()).toContain('1 items');
    jest.spyOn(RN.Alert, 'alert').mockImplementation(() => undefined);
    // no answer: the order stays and is sent again with the same key
    mockApi.create.mockRejectedValueOnce(new Error('Network Error'));
    await press(child('Checkout'));
    expect(texts()).toContain('Current Order');
    expect(RN.Alert.alert).toHaveBeenLastCalledWith('Error', expect.stringContaining('will not be recorded twice'));
    await press(child('Checkout'));
    expect(mockApi.create).toHaveBeenCalledTimes(2);
    const [first, second] = mockApi.create.mock.calls.map(([body]: any[]) => body);
    expect(second).toEqual({ outlet: 1, items: [{ menu_item: 10, quantity: 1 }], idempotency_key: expect.stringMatching(/^[\w-]{8,64}$/) });
    expect(first).toEqual(second);
    expect(texts()).not.toContain('Order: ');
  });

  it('a tablet shows the order beside the menu', async () => {
    at(1024);
    await show(<POSScreen />);
    await act(async () => { tree.root.findAll((n: any) => n.props?.style && typeof n.props.onPress === 'function')[0].props.onPress(); });
    await settle();
    expect(texts()).toContain('Current Order');
  });
});

it('a list reads again by itself and keeps its rows when that fails', async () => {
  const later = (data: any) => () => new Promise((resolve) => { setTimeout(() => resolve({ data }), 15); });
  mockApi.arrivals.mockImplementationOnce(later([{ id: 1, guest_name: 'Asha', confirmation_number: 'C1', status: 'CONFIRMED' }]))
    .mockImplementationOnce(later([{ id: 2, guest_name: 'Juma', confirmation_number: 'C2', status: 'CONFIRMED' }]))
    .mockRejectedValue(new Error('Network Error'));
  await show(<ArrivalsScreen navigation={{ navigate: jest.fn() }} />);
  expect(mockApi.arrivals).toHaveBeenCalledTimes(1);   // the first load is not done twice
  expect(texts()).toContain('Asha');
  await settle(60 * 1000 + 50);
  expect(texts()).toContain('Juma');
  await settle(60 * 1000 + 50);
  expect(mockApi.arrivals).toHaveBeenCalledTimes(3);
  expect(texts()).toContain('Juma');
});

describe('notifications on the phone', () => {
  const tap = async (data: any) => {
    await act(async () => { mockPush.addNotificationResponseListener.mock.calls[0][0]({ notification: { data } }); });
    await settle();
  };

  it('a tap opens the record of the own notification', async () => {
    mockApi.get.mockResolvedValue({ data: { id: 3, link: '/housekeeping/4', is_read: false } });
    await show(<NotificationProvider>{null}</NotificationProvider>);
    await tap({ id: 3, link: '/housekeeping/4' });
    expect(mockOpen).toHaveBeenCalledWith('Notifications', expect.any(String), expect.anything());
    expect(mockApi.markRead).toHaveBeenCalledWith(3);
  });

  it('with the permission the record itself opens; signed out, after the next sign-in', async () => {
    mockUser = null;
    mockApi.get.mockResolvedValue({ data: { id: 3, link: '/housekeeping/4', is_read: true } });
    await show(<NotificationProvider>{null}</NotificationProvider>);
    expect(mockPush.registerForPushNotifications).not.toHaveBeenCalled();
    await tap({ id: 3, link: '/housekeeping/4' });
    expect(mockOpen).not.toHaveBeenCalled();
    mockUser = { id: 1, permissions: ['housekeeping.view', 'housekeeping.work'], modules: ['housekeeping'] };
    await act(async () => { tree.update(app(<NotificationProvider>{null}</NotificationProvider>)); });
    await settle();
    expect(mockOpen).toHaveBeenCalledWith('Housekeeping', 'HousekeepingTask', { taskId: 4 });
  });

  it("another person's notification only opens the own list", async () => {
    mockApi.get.mockRejectedValue({ statusCode: 404 });
    await show(<NotificationProvider>{null}</NotificationProvider>);
    await tap({ id: 3, link: '/reservations/4' });
    expect(mockOpen).toHaveBeenCalledWith('Notifications', 'NotificationList', undefined);
  });

  it('explains first and asks the phone only after "Yes"', async () => {
    mockPush.pushPermission.mockResolvedValue('ask');
    await show(<NotificationProvider>{null}</NotificationProvider>);
    expect(mockPush.registerForPushNotifications.mock.calls[0][0].ask).toBeFalsy();
    expect(texts()).not.toContain('Get notifications on this phone?');
    await settle(5000);
    expect(texts()).toContain('Get notifications on this phone?');
    await press(child('Yes'));
    expect(mockPush.registerForPushNotifications).toHaveBeenLastCalledWith(expect.objectContaining({ ask: true }));
    expect(mockPush.rememberAsked).toHaveBeenCalled();
  });

  it('not for the system admin', async () => {
    mockUser = { id: 9, is_superuser: true, is_system_admin: true };
    await show(<NotificationProvider>{null}</NotificationProvider>);
    expect(mockPush.registerForPushNotifications).not.toHaveBeenCalled();
  });
});

describe('notification preferences', () => {
  const answer = (on: boolean, push = true) => ({
    data: { push_ready: push, phones: 1, kinds: [{ kind: 'NEW_BOOKING', name: 'New booking', description: 'A booking comes in', on }] },
  });
  const isRow = (n: any) => n.props.accessibilityRole === 'switch';
  const isOn = () => tree.root.findAll(isRow)[0].props.accessibilityState.checked;

  it('saves the choice on the server', async () => {
    mockApi.preferences.mockResolvedValue(answer(true));
    mockApi.savePreferences.mockResolvedValue(answer(false));
    await show(<NotificationPreferencesScreen />);
    expect(texts()).toContain('New booking');
    expect(isOn()).toBe(true);
    await press(isRow);
    expect(mockApi.savePreferences).toHaveBeenCalledWith({ NEW_BOOKING: false });
    expect(isOn()).toBe(false);
  });

  it('a choice that was not saved goes back, with the reason', async () => {
    mockApi.preferences.mockResolvedValue(answer(true, false));
    mockApi.savePreferences.mockRejectedValue({ message: 'No connection' });
    await show(<NotificationPreferencesScreen />);
    expect(texts()).toContain('does not send notifications to phones');
    await press(isRow);
    expect(isOn()).toBe(true);
    expect(texts()).toContain('No connection');
  });
});
