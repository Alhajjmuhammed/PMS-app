/** Lists that hid rows, buttons that sent twice. */
import React from 'react';
import { Alert } from 'react-native';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import GuestListScreen from '../guests/GuestListScreen';
import CreateGuestScreen from '../guests/CreateGuestScreen';
import MaintenanceListScreen from '../maintenance/MaintenanceListScreen';
import PaymentScreen from '../billing/PaymentScreen';
import { setPropertyCurrency } from '../../utils/format';
import HousekeepingListScreen from '../housekeeping/HousekeepingListScreen';

const mockGuests = { list: jest.fn(), create: jest.fn() };
const mockRequests = jest.fn();
const mockTasks = jest.fn();
jest.mock('../../services/apiServices', () => ({
  guestsApi: { list: () => mockGuests.list(), create: (b: any) => mockGuests.create(b) },
  billingApi: {
    paymentOptions: () => Promise.resolve({ data: { currency: 'TZS', amount_due: '40570.00', methods: [] } }),
    folios: { get: () => Promise.resolve({ data: {} }) },
  },
}));
jest.mock('../../utils/requestKey', () => ({ ...jest.requireActual('../../utils/requestKey'), forgetRecordedKey: async () => undefined }));
jest.mock('../../services/api', () => ({
  maintenanceApi: { getRequests: (p: any) => mockRequests(p) },
  housekeepingApi: { getTasks: (p: any) => mockTasks(p) },
}));
jest.mock('@react-navigation/native', () => ({ useIsFocused: () => true, useNavigation: () => ({ navigate: jest.fn() }), useRoute: () => ({ params: { folioId: 1, balance: '40570.00' } }), DefaultTheme: { colors: {} } }));
jest.mock('@expo/vector-icons', () => ({ Ionicons: () => null }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));
jest.mock('../../hooks/usePermissions', () => ({ usePermissions: () => ({ canAccessScreen: () => true, can: () => true }) }));

let tree: any;
let client: QueryClient;
const metrics = { frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } };
const { SafeAreaProvider } = require('react-native-safe-area-context');
const settle = () => act(async () => { await jest.advanceTimersByTimeAsync(400); });
const show = async (node: React.ReactNode) => {
  await act(async () => {
    tree = renderer.create(
      <SafeAreaProvider initialMetrics={metrics}>
        <QueryClientProvider client={client}><PaperProvider>{node}</PaperProvider></QueryClientProvider>
      </SafeAreaProvider>,
    );
  });
  await settle();
};
const texts = (n: any): string[] =>
  (typeof n === 'string' ? [n] : Array.isArray(n) ? n.flatMap(texts) : n?.children ? texts(n.children) : []);
const screenText = () => texts(tree.toJSON()).join('|');
const field = (label: string) => tree.root.findAll((n: any) => n.props?.label === label && n.props.onChangeText)[0];
const type = (label: string, value: string) => act(async () => { field(label).props.onChangeText(value); });

beforeEach(() => {
  jest.useFakeTimers();
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  jest.spyOn(Alert, 'alert').mockImplementation(() => undefined);
});
afterEach(() => { act(() => tree.unmount()); client.clear(); jest.useRealTimers(); jest.clearAllMocks(); });

it('a guest is found by first and last name together', async () => {
  mockGuests.list.mockResolvedValue({ data: [{ id: 1, first_name: 'Asha', last_name: 'Mushi' }, { id: 2, first_name: 'Asha', last_name: 'Juma' }] });
  await show(<GuestListScreen navigation={{ navigate: jest.fn() }} />);
  await act(async () => { tree.root.findAll((n: any) => n.props?.placeholder && n.props.onChangeText)[0].props.onChangeText('asha mushi '); });
  expect(screenText()).toContain('Asha Mushi');
  expect(screenText()).not.toContain('Asha Juma');
});

it('"Open" requests include those given to somebody or put on hold', async () => {
  mockRequests.mockImplementation(({ status }: any) => Promise.resolve({ data: [{ id: status, title: `Work ${status}`, status, priority: 'LOW' }] }));
  await show(<MaintenanceListScreen />);
  ['Work PENDING', 'Work ASSIGNED', 'Work ON_HOLD'].forEach((title) => expect(screenText()).toContain(title));
});

it('a list that is still loading does not say that it is empty', async () => {
  mockRequests.mockReturnValue(new Promise(() => undefined));
  mockTasks.mockReturnValue(new Promise(() => undefined));
  await show(<MaintenanceListScreen />);
  expect(screenText()).not.toContain('No requests found');
  await show(<HousekeepingListScreen />);
  expect(screenText()).not.toContain('No tasks found');
  expect(screenText()).toContain('Loading...');
});

it('a room inspected after the cleaning stays under "Done"', async () => {
  mockTasks.mockImplementation(({ status }: any) => Promise.resolve({ data: [{ id: status, room_number: `R-${status}`, status, task_type: 'CLEANING' }] }));
  await show(<HousekeepingListScreen />);
  await act(async () => { tree.root.findAll((n: any) => Array.isArray(n.props?.buttons))[0].props.onValueChange('COMPLETED'); });
  await settle();
  expect(screenText()).toContain('Room R-INSPECTED');
  expect(screenText()).not.toContain('R-PENDING');
});

it('two quick taps make one guest', async () => {
  mockGuests.create.mockReturnValue(new Promise(() => undefined));
  await show(<CreateGuestScreen navigation={{ goBack: jest.fn() }} />);
  await type('First Name *', 'Asha');
  await type('Last Name *', 'Mushi');
  await type('Email *', 'asha@example.com');
  const save = tree.root.findAll((n: any) => n.props?.mode === 'contained' && typeof n.props.onPress === 'function')[0];
  await act(async () => { save.props.onPress(); save.props.onPress(); });
  await settle();
  expect(mockGuests.create).toHaveBeenCalledTimes(1);
});

it('the balance is filled in as shillings, without cents', async () => {
  setPropertyCurrency('TZS');
  await show(<PaymentScreen />);
  expect(field('Amount').props.value).toBe('40570');
});
