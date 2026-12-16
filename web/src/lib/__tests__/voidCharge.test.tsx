/** The bill: a wrong charge is crossed out with its reason, and who may take one back. */
import React from 'react';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
jest.mock('next/navigation', () => ({
  useParams: () => ({ id: '3' }), usePathname: () => '/', useRouter: () => ({ push: jest.fn() }), useSearchParams: () => new URLSearchParams(),
}));
let mockCodes: string[] = [];
jest.mock('@/contexts/AuthContext', () => ({ usePermissions: () => ({ can: (c: string) => mockCodes.includes(c), canAny: () => false }) }));

import FolioPage from '@/app/billing/[id]/page';
import realApi from '@/lib/api';

const api = realApi as unknown as Record<'get' | 'post', jest.Mock>;
const line = (id: number, description: string, amount: string, extra = {}) => ({
  id, charge_code_name: description, description, quantity: '1.00', unit_price: amount, amount, tax_amount: '0.00',
  charge_date: '2026-12-01', discount: null, void_of: null, voided: null, ...extra,
});
const folio = (charges: any[], extra = {}) => ({
  id: 3, folio_number: 'F-3', folio_type: 'GUEST', status: 'OPEN', guest_name: 'Asha', room_number: '101', total_charges: '0.00',
  total_taxes: '0.00', total_payments: '0.00', balance: '0.00', amount_due: '0.00', second_currency: null, open_date: '2026-12-01',
  close_date: null, charges, payments: [], discounts: [], left_unpaid: null, ...extra,
});
const voidButtons = () => screen.queryAllByRole('button', { name: /^Void / }).map((b) => b.getAttribute('aria-label'));
const show = async (data: any) => {
  api.get.mockImplementation((url: string) => Promise.resolve({ data: url.endsWith('/folios/3/') ? data : [] }));
  render(<FolioPage />);
  await screen.findByText('Laundry');
};
const mixed = [
  line(1, 'Laundry', '9000.00'),
  line(2, 'Minibar', '5000.00', { voided: { reason: 'wrong room', by: 'Neema Ally', date: '2026-12-02' } }),
  line(3, 'Voided: Minibar', '-5000.00', { void_of: 2 }),
  line(4, 'Discount on room', '-100.00', { discount: 8 }),
  line(5, 'Restaurant, order 7', '7000.00', { restaurant: { note: 'Tax included, charged by the restaurant.', taken_back: false, reason: '' } }),
];
beforeEach(() => { jest.clearAllMocks(); mockCodes = ['billing.view', 'billing.void']; });

it('only a charge of the hotel that still counts can be voided', async () => {
  await show(folio(mixed));
  expect(voidButtons()).toEqual(['Void Laundry']);
  expect(screen.getByText('Minibar').className).toContain('line-through');
  expect(screen.getByText('Voided by Neema Ally: wrong room')).toBeTruthy();
  expect(screen.getByText('Voided: Minibar').className).not.toContain('line-through');
});

it('not on a closed bill, and not without the permission', async () => {
  await show(folio(mixed, { status: 'CLOSED' }));
  expect(voidButtons()).toEqual([]);
  cleanup();
  mockCodes = ['billing.view', 'billing.charge', 'billing.discount'];
  await show(folio(mixed));
  expect(voidButtons()).toEqual([]);
});

it('asks for a reason and shows the refusal of the server', async () => {
  await show(folio(mixed));
  fireEvent.click(screen.getByRole('button', { name: 'Void Laundry' }));
  const form = document.querySelector('form')!;
  expect(within(form).getByText(/second line of today/)).toBeTruthy();
  expect(within(form).getByText('Laundry')).toBeTruthy();
  const reason = within(form).getByLabelText(/Reason/) as HTMLTextAreaElement;
  expect(reason.required).toBe(true);
  fireEvent.change(reason, { target: { value: 'typed twice' } });
  api.post.mockRejectedValueOnce({ response: { status: 409, data: { error: 'This charge is already voided.' } } });
  fireEvent.submit(form);
  await screen.findByText('This charge is already voided.');
  api.post.mockResolvedValueOnce({ data: folio(mixed) });
  fireEvent.submit(form);
  await screen.findByText('Charge voided');
  await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/api/v1/billing/charges/1/void/', { reason: 'typed twice' }));
});
