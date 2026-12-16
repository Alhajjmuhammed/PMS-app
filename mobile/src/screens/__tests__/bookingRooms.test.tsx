/** Rooms that were booked together: the code in the list, the other rooms on the reservation. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import ReservationDetailScreen from '../reservations/ReservationDetailScreen';
import ReservationListScreen from '../reservations/ReservationListScreen';

const row = (id: number, booking: any) => ({
  id, confirmation_number: `R-${id}`, status: 'CONFIRMED', guest: { first_name: 'Asha', last_name: `No${id}` },
  check_in_date: '2027-01-05', check_out_date: '2027-01-07', nights: 2, adults: 1, children: 0, total_amount: '100.00', booking,
});
const together = { id: 4, code: 'BK-7K3F9Q', rooms: 2 };
const mockGet = jest.fn();
const mockBooking = jest.fn();
jest.mock('../../services/apiServices', () => ({
  reservationsApi: { get: (id: number) => mockGet(id), booking: (id: number) => mockBooking(id), list: () => mockGet('list') },
}));
jest.mock('@react-navigation/native', () => ({ useIsFocused: () => true, DefaultTheme: { colors: {} } }));
jest.mock('@expo/vector-icons', () => ({ Ionicons: () => null }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));
jest.mock('../../hooks/usePermissions', () => ({ usePermissions: () => ({ canAccessScreen: () => true, can: () => true, canDo: () => true }) }));

const { SafeAreaProvider } = require('react-native-safe-area-context');
const metrics = { frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } };
let tree: any;
let client: QueryClient;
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

beforeEach(() => {
  jest.useFakeTimers();
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
});
afterEach(() => { act(() => tree.unmount()); client.clear(); jest.useRealTimers(); jest.clearAllMocks(); });

it('a reservation shows the other rooms of its booking, and opens them', async () => {
  mockGet.mockResolvedValue({ data: row(1, together) });
  mockBooking.mockResolvedValue({ data: { id: 4, code: 'BK-7K3F9Q', rooms: [
    { id: 1, status: 'CONFIRMED', guest: { id: 1, name: 'Asha No1' }, room_type_name: 'Standard', room_number: null },
    { id: 2, status: 'CHECKED_IN', guest: { id: 2, name: 'Juma Ali' }, room_type_name: 'Deluxe', room_number: '204' },
  ] } });
  const navigation = { push: jest.fn(), navigate: jest.fn() };
  await show(<ReservationDetailScreen route={{ params: { id: 1 } }} navigation={navigation} />);
  expect(mockBooking).toHaveBeenCalledWith(4);
  expect(screenText()).toContain('Booking BK-7K3F9Q, 2 rooms');
  expect(screenText()).toContain('Room 204 · Deluxe');
  expect(screenText().split('Asha No1')).toHaveLength(2);   // itself is not listed as another room
  const room = tree.root.findAll((n: any) => n.props?.accessibilityRole === 'button' && typeof n.props.onPress === 'function'
    && n.findAll((x: any) => x.props?.children === 'Juma Ali').length > 0)[0];
  await act(async () => { room.props.onPress(); });
  expect(navigation.push).toHaveBeenCalledWith('ReservationDetail', { id: 2 });
});

it('a booking of one room asks for nothing more', async () => {
  mockGet.mockResolvedValue({ data: row(1, null) });
  await show(<ReservationDetailScreen route={{ params: { id: 1 } }} navigation={{}} />);
  expect(mockBooking).not.toHaveBeenCalled();
  expect(screenText()).not.toContain('BK-');
});

it('the list shows the code and finds both rooms by it', async () => {
  mockGet.mockResolvedValue({ data: [row(1, together), row(2, together), row(3, null)] });
  await show(<ReservationListScreen navigation={{ navigate: jest.fn() }} />);
  await act(async () => { tree.root.findAll((n: any) => n.props?.placeholder && n.props.onChangeText)[0].props.onChangeText('bk-7k'); });
  expect(screenText()).toContain('#|R-1');
  expect(screenText()).toContain('#|R-2');
  expect(screenText()).not.toContain('R-3');
});
