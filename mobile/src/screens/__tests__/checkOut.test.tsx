/** Check-out warns about what a connected restaurant still has open. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { Alert } from 'react-native';
import { Button, PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import CheckOutScreen from '../frontdesk/CheckOutScreen';
import { setUserLanguage } from '../../i18n';

const mockBill = jest.fn();
const mockCheckOut = jest.fn();
jest.mock('../../services/apiServices', () => ({
  reservationsApi: {
    get: async () => ({ data: { id: 3, status: 'CHECKED_IN', guest_name: 'Ann Lee', total_amount: '10.00' } }),
    checkOutBill: () => mockBill(),
  },
  frontdeskApi: { checkOutReservation: (...a: any[]) => mockCheckOut(...a) },
}));
jest.mock('@react-navigation/native', () => ({ DefaultTheme: { colors: {} }, useFocusEffect: () => undefined }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));
jest.mock('../../hooks/usePermissions', () => ({ usePermissions: () => ({ canAccessScreen: () => true }) }));

const bill = (extra = {}) => ({ data: { billing: true, amount: '0.00', credit: '0.00', folios: [], unposted_nights: [], open_orders: [], ...extra } });
const bistro = { restaurant: 'Bistro', asked: true, currency: 'USD', orders: [{ number: 'A-7', total: '12.50', status: 'served' }], pending: [] };
let tree: any;
let client: QueryClient;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 30)); });
const show = async () => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { gcTime: Infinity } } });
  await act(async () => {
    tree = renderer.create(
      <QueryClientProvider client={client}><PaperProvider>
        <CheckOutScreen route={{ params: { reservationId: 3 } }} navigation={{ goBack: jest.fn(), navigate: jest.fn() }} />
      </PaperProvider></QueryClientProvider>);
  });
  await settle();
};
const text = () => JSON.stringify(tree.toJSON());
const out = () => tree.root.findAllByType(Button).find((b: any) => b.props.children === 'Check Out');
const tick = () => act(async () => {
  tree.root.findAll((n: any) => n.props.label === 'I checked with the restaurant. The guest may leave.')[0].props.onPress();
});

beforeEach(() => {
  mockCheckOut.mockReset().mockResolvedValue({ data: {} });
  jest.spyOn(Alert, 'alert').mockImplementation((_t, _m, buttons: any) => buttons?.[1]?.onPress?.());
});
afterEach(() => {
  act(() => tree.unmount());
  client.clear();
});

it('says nothing without a restaurant', async () => {
  mockBill.mockResolvedValue(bill());
  await show();
  expect(text()).not.toMatch(/restaurant/i);
  await act(async () => { out().props.onPress(); });
  await settle();
  expect(mockCheckOut).toHaveBeenCalledWith(3, { key_cards_returned: 0 });
});

it('needs a tick while the restaurant has open orders', async () => {
  mockBill.mockResolvedValue(bill({ restaurants: [bistro] }));
  await show();
  expect(text()).toContain('A-7');
  expect(text()).toMatch(/USD\s12\.50/);
  expect(out().props.disabled).toBe(true);
  await tick();
  expect(out().props.disabled).toBe(false);
  await act(async () => { out().props.onPress(); });
  await settle();
  expect(mockCheckOut).toHaveBeenCalledWith(3, { key_cards_returned: 0, restaurant_checked: true });
});

it('warns when the restaurant could not be asked, and asks again after a refusal', async () => {
  mockBill.mockResolvedValue(bill({ restaurants: [{ ...bistro, asked: false, orders: [] }] }));
  await show();
  expect(text()).toContain('Could not check the restaurant');
  await tick();
  mockCheckOut.mockRejectedValue(new Error('Open orders'));
  mockBill.mockResolvedValue(bill({ restaurants: [bistro] }));
  await act(async () => { out().props.onPress(); });
  await settle();
  expect(text()).toContain('A-7');
  expect(out().props.disabled).toBe(true);
});

it('in Swahili', async () => {
  setUserLanguage('sw');
  mockBill.mockResolvedValue(bill({ restaurants: [{ ...bistro, asked: false }] }));
  await show();
  setUserLanguage(null);
  for (const words of ['Mgahawa haukuweza kuulizwa.', 'Oda zilizo wazi', 'Nimewasiliana na mgahawa.']) expect(text()).toContain(words);
});
