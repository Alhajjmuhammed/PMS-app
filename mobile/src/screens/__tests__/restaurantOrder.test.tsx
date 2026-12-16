/** The restaurant order behind a line of the bill. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import InvoiceDetailScreen from '../billing/InvoiceDetailScreen';
import { setUserLanguage } from '../../i18n';

const mockOrder = jest.fn();
jest.mock('../../services/apiServices', () => ({
  billingApi: {
    getInvoiceDetail: async () => ({ data: { id: 1, invoice_number: 'INV-1', status: 'ISSUED', folio: 3, total: '15340.00' } }),
    folios: { get: async () => ({ data: { id: 3, folio_number: 'F-3', charges: [], payments: [] } }) },
    invoices: { document: async () => ({ data: { currency: 'TZS', hotel: { name: 'Kibo', address: [] }, taxes: [], lines: [
      { description: 'Room night', quantity: '1', amount: '50000.00' },
      { description: 'Restaurant (Mama Lishe), order ORD-7', quantity: '1', amount: '15340.00', restaurant_charge: 7, order_number: 'ORD-7' },
    ] } }) },
    restaurantOrder: (id: number) => mockOrder(id),
  },
}));
jest.mock('@react-navigation/native', () => ({ DefaultTheme: { colors: {} }, useNavigation: () => ({ navigate: jest.fn() }), useRoute: () => ({ params: { invoiceId: 1 } }) }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));
jest.mock('../../hooks/usePermissions', () => ({ usePermissions: () => ({ canDo: () => true, canAccessScreen: () => true }) }));

const order = (extra = {}) => ({ data: {
  id: 7, restaurant: 'Mama Lishe', order_number: 'ORD-7', room: '205', guest: 'Asha M.', cashier: 'Neema', charged_at: '2026-12-16T13:05:00+03:00',
  amount: '4382.00', currency: 'TZS', tax: '0.00', amount_posted: '1.75', currency_posted: 'USD', rate_text: '1 USD = 2,500 TZS', taken_back: null, missing: '', again: false, lines: [],
  copy: { taken_at: null, placed_at: null, later: false, changed: false, type: 'dine-in', table: 'T4', more: 0, part: { kind: 'items' }, rest: '382.00',
    items: [{ name: 'Juice <i>', qty: 2, price: '2000.00', amount: '4000.00' }], subtotal: '14000.00', discount: '1000.00', service_charge: '0.00', delivery_fee: '0.00', tax: '2340.00', total: '15340.00' },
  ...extra,
} });
let tree: any;
let client: QueryClient;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 40)); });
const text = () => JSON.stringify(tree.toJSON()).replace(/ /g, ' ');
const open = async () => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  await act(async () => {
    tree = renderer.create(<QueryClientProvider client={client}><PaperProvider><InvoiceDetailScreen /></PaperProvider></QueryClientProvider>);
  });
  await settle();
  const links = tree.root.findAll((n: any) => n.props.accessibilityRole === 'button' && /ORD-7/.test(n.props.accessibilityHint ?? '') && n.props.onPress && typeof n.type !== 'string');
  await act(async () => { links[0].props.onPress(); });
  await settle();
};
afterEach(() => { act(() => { tree.unmount(); setUserLanguage('en'); }); client.clear(); });

it('opens from the number in the line', async () => {
  mockOrder.mockResolvedValue(order());
  await open();
  expect(mockOrder).toHaveBeenCalledWith(7);
  for (const part of ['T4', 'Juice <i>', 'Only the items of this room are shown', 'TZS 382', 'TZS 4,382', 'USD 1.75', 'TZS 15,340', 'This is not a fiscal receipt.']) {
    expect(text()).toContain(part);
  }
});

it('says why there is no order, in Swahili too', async () => {
  act(() => setUserLanguage('sw'));
  mockOrder.mockResolvedValue(order({ copy: null, again: true, missing: 'The restaurant system cannot be reached.', lines: [{ name: 'Pilau', qty: '2', amount: null }],
    taken_back: { at: '2026-12-16T14:00:00+03:00', by: 'Neema', reason: 'Wrong room' } }));
  await open();
  expect(text()).toContain('Zinajulikana bidhaa zilizokuja na gharama hii tu.');
  expect(text()).toContain('Wrong room, Neema');
  expect(text()).toContain('Jaribu tena');
  expect(text()).not.toContain('cannot be reached');
});

it('in Zanzibar it names no EFD', async () => {
  act(() => setUserLanguage('sw'));
  mockOrder.mockResolvedValue(order({ not_fiscal: 'This is not a ZRA (VFMS) fiscal receipt.' }));
  await open();
  expect(text()).toContain('Hii si risiti ya ZRA (VFMS).');
  expect(text()).not.toContain('EFD');
});
