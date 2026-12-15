import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

jest.mock('@/lib/api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
const mockUser = { id: 5 };
let mockCodes = ['cashier.shift'];
jest.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({ user: mockUser }),
  usePermissions: () => ({ can: (c: string) => mockCodes.includes(c) }),
}));

import CashierPage from '@/app/cashier/page';
import LoyaltyPointValue from '@/app/property/LoyaltyPointValue';
import realApi from '@/lib/api';
import { differenceText } from '@/lib/shifts';

const api = realApi as unknown as Record<'get' | 'post' | 'put', jest.Mock>;

const text = () => (document.body.textContent || '').replace(/ /g, ' ');
const drawer = (currency: string, expected: string) => (
  { currency, opening: '0.00', received: expected, expected, counted: null, difference: null });
const shift = (user: number) => ({
  id: 3, user, user_name: 'Asha Juma', shift_start: '2026-12-15T06:00:00Z', shift_end: null, is_open: true,
  cash: [drawer('TZS', '80000.00'), drawer('USD', '45.00')], total_card_received: '0.00', total_mobile_received: '30000.00', notes: '',
});

function serve(current: any, all: any[] = []) {
  api.get.mockImplementation((url: string) => {
    if (url.endsWith('/current/')) return current ? Promise.resolve({ data: current }) : Promise.reject({ response: { status: 404 } });
    if (url.endsWith('/open/')) return Promise.resolve({ data: { currencies: ['TZS', 'USD'] } });
    if (url.endsWith('/3/')) return Promise.resolve({ data: shift(5) });
    return Promise.resolve({ data: { count: all.length, results: all } });
  });
}

beforeEach(() => { jest.clearAllMocks(); mockCodes = ['cashier.shift']; });

it('says how much is missing or too much', () => {
  expect([differenceText(0.1 + 0.2 - 0.3, 'TZS'), differenceText(-1000, 'TZS'), differenceText(0.5, 'USD')].map((t) => t.replace(/ /g, ' ')))
    .toEqual(['OK', 'TZS 1,000 short', 'USD 0.50 too much']);
});

it('opens a shift with the cash of every currency', async () => {
  serve(null);
  api.post.mockResolvedValue({ data: {} });
  render(<CashierPage />);
  expect(await screen.findByText('You have no open shift.')).toBeTruthy();
  fireEvent.click(screen.getByText('Open Shift'));
  fireEvent.change(await screen.findByLabelText(/Cash in TZS/), { target: { value: '50000' } });
  fireEvent.change(screen.getByLabelText(/Cash in USD/), { target: { value: '10' } });
  fireEvent.submit(document.getElementById('slideover-form')!);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/v1/billing/cashier-shifts/open/',
    { opening_balance: '50000', opening_other: { USD: '10' }, notes: '' }));
});

it('shows what must be there, the difference while counting, and asks to explain it', async () => {
  serve(shift(5), [shift(5)]);
  api.post.mockResolvedValue({ data: {} });
  render(<CashierPage />);
  fireEvent.click(await screen.findByText('Count and Close'));
  const tzs = await screen.findByLabelText(/Cash in TZS/);
  expect(text()).toContain('Must be there: TZS 80,000');
  fireEvent.change(tzs, { target: { value: '79000' } });
  fireEvent.change(screen.getByLabelText(/Cash in USD/), { target: { value: '45' } });
  expect(text()).toContain('TZS 1,000 short');
  const note = screen.getByLabelText(/What explains the difference/) as HTMLTextAreaElement;
  expect(note.required).toBe(true);
  fireEvent.change(note, { target: { value: 'Change' } });
  fireEvent.submit(document.getElementById('slideover-form')!);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/v1/billing/cashier-shifts/3/close/',
    { closing_balance: '79000', other_balances: { USD: '45' }, notes: 'Change' }));
});

it("somebody else's shift is closed only with cashier.close_others", async () => {
  serve(null, [shift(9)]);
  const { unmount } = render(<CashierPage />);
  fireEvent.click(await screen.findByText('Asha Juma'));
  expect(await screen.findByText('Not in the Drawer')).toBeTruthy();
  expect(screen.queryByText('Count and Close')).toBeNull();
  unmount();
  mockCodes = ['cashier.shift', 'cashier.close_others'];
  render(<CashierPage />);
  fireEvent.click(await screen.findByText('Asha Juma'));
  expect(await screen.findByText('Count and Close')).toBeTruthy();
});

it('the value of a point: off while empty', async () => {
  api.get.mockResolvedValue({ data: { point_value: null, currency: 'TZS' } });
  api.put.mockResolvedValue({ data: { point_value: '50.00', currency: 'TZS' } });
  render(<LoyaltyPointValue />);
  expect(await screen.findByText('Off: guests cannot pay with points')).toBeTruthy();
  expect(text()).toContain('While this is empty, paying a bill with points is off.');
  fireEvent.change(screen.getByLabelText(/Value of one point/), { target: { value: '50' } });
  fireEvent.click(screen.getByText('Save Value'));
  await waitFor(() => expect(text()).toContain('1 point pays TZS 50'));
  expect(api.put).toHaveBeenCalledWith('/api/v1/guests/loyalty/point-value/', { point_value: '50' });
  api.put.mockResolvedValue({ data: { point_value: null, currency: 'TZS' } });
  fireEvent.change(screen.getByLabelText(/Value of one point/), { target: { value: '' } });
  fireEvent.click(screen.getByText('Save Value'));
  await waitFor(() => expect(api.put).toHaveBeenLastCalledWith('/api/v1/guests/loyalty/point-value/', { point_value: null }));
});
