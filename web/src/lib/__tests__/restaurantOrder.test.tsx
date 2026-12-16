/** The restaurant order behind a line on a bill: the link, the panel, and the copy on paper. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import OrderCopyPage from '@/app/restaurant-charges/[id]/copy/page';
import { OrderDetails, OrderNumber, RestaurantOrderPanel } from '@/components/billing/RestaurantOrder';
import { setLanguage } from '@/lib/i18n';
import { OrderCopy, RestaurantOrder, restaurantOrder } from '@/lib/restaurantOrder';

jest.mock('next/navigation', () => ({ useParams: () => ({ id: '7' }), useRouter: () => ({ back: jest.fn(), push: jest.fn() }) }));

const copy = (extra: Partial<OrderCopy> = {}): OrderCopy => ({
  currency: 'TZS', taken_at: '2026-12-16T13:05:00+03:00', placed_at: '2026-12-16T12:10:00+03:00', later: false, changed: false, type: 'dine-in', table: 'T4',
  items: [{ name: 'Pilau <b>x</b>', qty: 2, price: '5000.00', amount: '10000.00' }, { name: 'Juice', qty: 1, price: '4000.00', amount: '4000.00' }],
  more: 0, part: { kind: 'whole' }, rest: null, subtotal: '14000.00', discount: '1000.00', service_charge: '0.00', delivery_fee: '0.00',
  tax: '2340.00', total: '15340.00', ...extra,
});
const order = (extra: Partial<RestaurantOrder> = {}): RestaurantOrder => ({
  id: 7, hotel: 'Kibo', restaurant: 'Mama Lishe', order_number: 'ORD-ADAC5D6B', room: '205', guest: 'Asha M.', cashier: 'Neema', folio_id: 3, folio_number: 'F-3',
  charged_at: '2026-12-16T13:05:00+03:00', amount: '15340.00', currency: 'TZS', tax: '2340.00', amount_posted: '15340.00', currency_posted: 'TZS',
  rate_text: '', taken_back: null, copy: copy(), missing: '', again: false, lines: [], ...extra,
});
const shown = (o: RestaurantOrder, lang: 'en' | 'sw' = 'en') => (render(<OrderDetails order={o} lang={lang} />).container.textContent ?? '').replace(/ /g, ' ');

beforeEach(() => window.localStorage.clear());
afterEach(() => { jest.restoreAllMocks(); act(() => setLanguage('en')); });

it('the number in the text opens the order; a line without one stays text', () => {
  const open = jest.fn();
  const { container, rerender } = render(<OrderNumber text="Mgahawa (ORD-A), oda ORD-A" number="ORD-A" onOpen={open} />);
  expect(container.textContent).toBe('Mgahawa (ORD-A), oda ORD-A');
  fireEvent.click(screen.getByRole('button', { name: 'Show order ORD-A' }));
  expect(open).toHaveBeenCalledTimes(1);
  rerender(<OrderNumber text="Minibar" number="" onOpen={open} />);
  expect(screen.queryByRole('button')).toBeNull();
});

it('a whole order: everything on it, and names stay text', () => {
  const text = shown(order());
  for (const part of ['T4', 'Pilau <b>x</b>', '2 × TZS 5,000', 'SubtotalTZS 14,000', 'Discount-TZS 1,000', 'TaxTZS 2,340', 'Order totalTZS 15,340',
    'Charged to room 205TZS 15,340', 'The whole order was charged to this room.']) expect(text).toContain(part);
  expect(text).not.toMatch(/Service charge|Delivery fee|On the hotel bill|taken back/);
});

it('a split says which part, and the shares add up', () => {
  expect(shown(order({ amount: '5113.33', copy: copy({ part: { kind: 'equal', person: 2, people: 3 } }) }))).toContain('share 2 of 3');
  expect(shown(order({ amount: '5000.00', copy: copy({ part: { kind: 'equal_rest', person: 1, people: 2 } }) }))).toContain('What was left to pay of this order was shared equally: this room has share 1 of 2');
  expect(shown(order({ amount: '5000.00', copy: copy({ part: { kind: 'amount' } }) }))).toContain('Only a part of this order');
  const items = shown(order({ amount: '4382.00', copy: copy({ part: { kind: 'items' }, rest: '382.00', items: [copy().items[1]] }) }));
  expect(items).toContain('Only the items of this room are shown');
  expect(items).toContain('Tax, fees, discounts and earlier paymentsTZS 382Charged to room 205TZS 4,382');
  expect(items).toContain('The whole orderSubtotalTZS 14,000');
});

it('taken back, another currency, sent later and changed', () => {
  const text = shown(order({
    taken_back: { at: '2026-12-16T14:00:00+03:00', by: 'Neema', reason: 'Wrong room' }, currency_posted: 'USD', amount_posted: '6.14', rate_text: '1 USD = 2,500 TZS',
    copy: copy({ later: true, changed: true, more: 3 }),
  }));
  for (const part of ['This charge was taken back on', 'Wrong room, Neema', 'Order totalTZS 15,340', 'Charged to room 205TZS 15,340', 'Rate used for this charge1 USD = 2,500 TZSOn the hotel billUSD 6.14', '3 more items are not shown', 'after the charge', 'has changed it']) {
    expect(text).toContain(part);
  }
});

it('a restaurant in dollars, a hotel in shillings', () => {
  const text = shown(order({ amount: '15.34', tax: '2.34', currency: 'USD', amount_posted: '38350.00', currency_posted: 'TZS', rate_text: '1 USD = 2,500 TZS',
    copy: copy({ currency: 'USD', items: [{ name: 'Pilau', qty: 2, price: '6.50', amount: '13.00' }], subtotal: '13.00', discount: '0.00', tax: '2.34', total: '15.34' }) }));
  for (const part of ['2 × USD 6.50USD 13.00', 'Order totalUSD 15.34', 'Charged to room 205USD 15.34', 'On the hotel billTZS 38,350']) expect(text).toContain(part);
  expect(text.match(/TZS/g)).toHaveLength(2);        // the rate and the bill, nothing else
});

it('without a copy: the reason and the items that came with the charge', () => {
  const none = order({ copy: null, missing: 'The restaurant system cannot be reached.', again: true, lines: [{ name: 'Pilau', qty: '2', amount: null }] });
  expect(shown(none)).toContain('The restaurant system cannot be reached. Only the items that came with the charge are known.');
  expect(shown(none, 'sw')).toContain('Zinajulikana bidhaa');
});

it('the panel loads, can ask again, and leads to the copy', async () => {
  const get = jest.spyOn(restaurantOrder, 'get').mockRejectedValueOnce({ response: { status: 500, data: {} } }).mockResolvedValueOnce(order());
  render(<RestaurantOrderPanel chargeId={7} number="ORD-ADAC5D6B" onClose={jest.fn()} />);
  await screen.findByText('The order could not be loaded.');
  expect(screen.queryByText('Print copy')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect((await screen.findByRole('link', { name: 'Print copy' })).getAttribute('href')).toBe('/restaurant-charges/7/copy');
  expect(get).toHaveBeenCalledTimes(2);
});

it('paper: headed as a copy, in the language chosen, in the audit log before it is printed', async () => {
  jest.spyOn(restaurantOrder, 'get').mockResolvedValue(order());
  const log: string[] = [];
  const printed = jest.spyOn(restaurantOrder, 'printed').mockImplementation(async () => { log.push('logged'); return {} as any; });
  window.print = jest.fn(() => { log.push('print'); });
  const { container } = render(<OrderCopyPage />);
  await screen.findByText('COPY');
  expect(container.textContent).toContain('Copy of a restaurant bill charged to room 205');
  expect(container.textContent).toContain('This is not a fiscal receipt.');
  fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'sw' } });
  expect(container.textContent).toContain('NAKALA');
  expect(container.textContent).toContain('Hii si risiti ya EFD.');
  fireEvent.change(screen.getByLabelText('Paper'), { target: { value: '80mm' } });
  expect(container.querySelector('style')?.textContent).toContain('size: 80mm');
  fireEvent.click(screen.getByRole('button', { name: 'Print' }));
  await waitFor(() => expect(log).toEqual(['logged', 'print']));
  printed.mockRejectedValueOnce(new Error('offline'));
  fireEvent.click(screen.getByRole('button', { name: 'Print' }));
  await waitFor(() => expect(printed).toHaveBeenCalledTimes(2));
  expect(window.print).toHaveBeenCalledTimes(1);      // not logged: not printed
});

it('paper of a hotel in Zanzibar names no EFD, in Swahili either', async () => {
  jest.spyOn(restaurantOrder, 'get').mockResolvedValue(order({ not_fiscal: 'This is not a ZRA (VFMS) fiscal receipt.' }));
  const { container } = render(<OrderCopyPage />);
  await screen.findByText('COPY');
  expect(container.textContent!.match(/This is not a ZRA \(VFMS\) fiscal receipt\./g)).toHaveLength(2);
  fireEvent.change(screen.getByLabelText('Language'), { target: { value: 'sw' } });
  expect(container.textContent!.match(/Hii si risiti ya ZRA \(VFMS\)\./g)).toHaveLength(2);
  expect(container.textContent).not.toContain('EFD');
});
