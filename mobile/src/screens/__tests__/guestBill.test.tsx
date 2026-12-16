/** The guest's bill of a folio: what it shows, the order behind a line, printing and sharing. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import FolioDetailScreen from '../billing/FolioDetailScreen';
import { PrintError } from '../../utils/printing';
import { setUserLanguage } from '../../i18n';

const mockApi = { document: jest.fn(), folioPdf: jest.fn(), orderPdf: jest.fn(), restaurantOrder: jest.fn() };
const mockDeliver = jest.fn();
jest.mock('../../services/apiServices', () => ({
  billingApi: {
    folios: { document: (...a: any[]) => mockApi.document(...a) },
    folioPdf: (...a: any[]) => mockApi.folioPdf(...a), orderPdf: (...a: any[]) => mockApi.orderPdf(...a),
    restaurantOrder: (...a: any[]) => mockApi.restaurantOrder(...a),
  },
}));
jest.mock('../../utils/printing', () => ({ PrintError: class extends Error {}, deliver: (...a: any[]) => mockDeliver(...a) }));
jest.mock('@react-navigation/native', () => ({ DefaultTheme: { colors: {} }, useRoute: () => ({ params: { folioId: 3 } }) }));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));

const doc = {
  title: 'Guest bill', number: '', folio_number: 'F-3', currency: 'USD', hotel: { name: 'Coral', address: [] }, bill_to: { name: 'Asha M.', address: [] },
  stay: { rooms: ['205'], check_in: '2026-12-14', check_out: '2026-12-16', confirmation_number: 'C1' },
  lines: [
    { description: 'Room rate for 2026-12-14 - Room 205', quantity: '1', amount: '100.00' },
    { description: 'Restaurant (Mama Lishe), order ORD-7', quantity: '1', amount: '6.14', restaurant_charge: 7, order_number: 'ORD-7' },
  ],
  subtotal: '106.14', taxes: [{ name: 'VAT', rate: '15', taxable: '100.00', amount: '15.00' }], total: '121.14', discount_total: '',
  second: null, paid: '20.00', refunded: '5.00', balance: '101.14',
  payments: [{ date: '2026-12-14 13:00', method: 'Cash', reference: 'R1', amount: '25.00', status: '', counts: true, refund: false, received: null }],
  fiscal_receipts: [], not_fiscal: '',
};
const order = { id: 7, restaurant: 'Mama Lishe', order_number: 'ORD-7', room: '205', guest: '', cashier: '', charged_at: '2026-12-16T13:05:00+03:00', amount: '15340.00',
  currency: 'TZS', tax: '0', amount_posted: '6.14', currency_posted: 'USD', rate_text: '', taken_back: null, missing: 'x', again: false, lines: [], copy: null };

let tree: any;
let client: QueryClient;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 40)); });
const text = () => JSON.stringify(tree.toJSON()).replace(/ /g, ' ');
const open = async () => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  await act(async () => {
    tree = renderer.create(<QueryClientProvider client={client}><PaperProvider><FolioDetailScreen /></PaperProvider></QueryClientProvider>);
  });
  await settle();
};
/** Presses the last control with this text (a window over the bill comes last). */
const press = async (label: string, times = 1) => {
  const found = tree.root.findAll((n: any) => typeof n.props.onPress === 'function' && n.props.children === label);
  await act(async () => { for (let i = 0; i < times; i++) found[found.length - 1].props.onPress(); });
  await settle();
};

beforeEach(() => {
  jest.clearAllMocks();
  mockApi.document.mockResolvedValue({ data: doc });
  mockApi.folioPdf.mockResolvedValue({ data: 'PDF' });
  mockApi.orderPdf.mockResolvedValue({ data: 'COPY' });
  mockApi.restaurantOrder.mockResolvedValue({ data: order });
  mockDeliver.mockResolvedValue(undefined);
});
afterEach(() => { act(() => { tree.unmount(); setUserLanguage('en'); }); client.clear(); });

it('shows the bill in its own currency', async () => {
  await open();
  for (const part of ['F-3', '205', 'USD 100.00', 'VAT 15% on USD 100.00', 'USD 121.14', 'USD 25.00', 'USD -5.00', 'USD 101.14', '14 Dec 2026']) {
    expect(text().replace('-USD 5.00', 'USD -5.00')).toContain(part);
  }
});

it('prints once, also when tapped twice, in the chosen language', async () => {
  await open();
  await press('Kiswahili');
  await press('Print', 2);
  expect(mockApi.folioPdf.mock.calls).toEqual([[3, 'sw']]);
  expect(mockDeliver.mock.calls).toEqual([['print', { data: 'PDF' }]]);
  await press('Share PDF');
  expect(mockDeliver).toHaveBeenLastCalledWith('share', { data: 'PDF' });
});

it('says why it did not print, and works the next time', async () => {
  await open();
  mockApi.folioPdf.mockRejectedValueOnce({ message: 'Cannot reach the server. Check your connection and try again.', code: 'ERR_NETWORK' });
  await press('Print');
  expect(text()).toContain('Cannot reach the server.');
  expect(mockDeliver).not.toHaveBeenCalled();
  mockDeliver.mockRejectedValueOnce(new PrintError('This phone has no app that can take the PDF.'));
  await press('Share PDF');
  expect(text()).toContain('This phone has no app that can take the PDF.');
  await press('Print');
  expect(text()).not.toContain('This phone has no app');
});

it('the order number opens the restaurant order, which prints on receipt paper', async () => {
  await open();
  const line = tree.root.findAll((n: any) => /ORD-7/.test(n.props.accessibilityHint ?? '') && n.props.onPress && typeof n.type !== 'string');
  await act(async () => { line[0].props.onPress(); });
  await settle();
  expect(mockApi.restaurantOrder).toHaveBeenCalledWith(7);
  await press('Receipt, 80 mm');
  await press('Print');
  expect(mockApi.orderPdf.mock.calls).toEqual([[7, 'en', '80mm']]);
  expect(mockDeliver).toHaveBeenCalledWith('print', { data: 'COPY' });
  expect(mockApi.folioPdf).not.toHaveBeenCalled();
});
