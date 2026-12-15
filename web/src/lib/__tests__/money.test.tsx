/** Money screens: a payment is recorded once, and nobody leaves with an open bill unnoticed. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import { reservationService } from '../services';
import { clearRequestKey, forgetRecordedKey, isDefiniteAnswer, requestKey, sendOnce } from '../requestKey';
import CheckOutPanel from '../../components/billing/CheckOutPanel';
import PaymentFields, { EMPTY_PAYMENT, paymentBody } from '../../components/billing/PaymentFields';
import QuoteBox from '../../components/QuoteBox';

const mockPush = jest.fn();
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: mockPush }) }));
let mockPerms = new Set<string>();
jest.mock('../../contexts/AuthContext', () => ({
  usePermissions: () => ({ can: (p: string) => mockPerms.has(p), permissions: mockPerms }),
}));

const httpError = (status: number, data: any = {}) => ({ response: { status, data } });

afterEach(() => {
  jest.restoreAllMocks();
  sessionStorage.clear();
  mockPush.mockClear();
  clearRequestKey('pay:1');
});

describe('request key', () => {
  it('is kept until a definite answer', async () => {
    const keys: string[] = [];
    const lost = (key: string) => { keys.push(key); return Promise.reject(new Error('Network Error')); };
    await expect(sendOnce('pay:1', lost)).rejects.toThrow();
    await expect(sendOnce('pay:1', (k) => { keys.push(k); return Promise.reject(httpError(502)); })).rejects.toBeTruthy();
    await sendOnce('pay:1', (k) => { keys.push(k); return Promise.resolve('ok'); });
    expect(new Set(keys).size).toBe(1);
    expect(keys[0]).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    await sendOnce('pay:1', (k) => { keys.push(k); return Promise.resolve('ok'); });
    expect(new Set(keys).size).toBe(2);
  });

  it('is dropped when the server refuses', async () => {
    const first = requestKey('pay:1');
    await expect(sendOnce('pay:1', () => Promise.reject(httpError(400)))).rejects.toBeTruthy();
    expect(requestKey('pay:1')).not.toBe(first);
  });

  it('is dropped when the payment of the lost answer is in the list', () => {
    const first = requestKey('pay:1');
    forgetRecordedKey('pay:1', [{ idempotency_key: 'something-else' }, { idempotency_key: null }]);
    expect(requestKey('pay:1')).toBe(first);
    forgetRecordedKey('pay:1', [{ idempotency_key: first }]);
    expect(requestKey('pay:1')).not.toBe(first);
  });

  it('knows what is definite', () => {
    expect([400, 403, 404, 409].every((s) => isDefiniteAnswer(httpError(s)))).toBe(true);
    expect([408, 429, 500, 502, 504].some((s) => isDefiniteAnswer(httpError(s)))).toBe(false);
    expect(isDefiniteAnswer(new Error('Network Error'))).toBe(false);
  });
});

describe('payment form', () => {
  const options = {
    folio: 1, balance: '250000.00',
    methods: [
      { value: 'CASH', label: 'Cash', available: true, reason: '', reference_required: false },
      { value: 'M_PESA', label: 'M-Pesa', available: true, reason: '', reference_required: true },
      { value: 'CITY_LEDGER', label: 'City Ledger', available: true, reason: '', reference_required: false },
      { value: 'LOYALTY', label: 'Loyalty Points', available: false, reason: 'No points', reference_required: false },
    ],
    loyalty: { available: false, reason: 'No points', points: 0, point_value: null, max_amount: '0.00' },
    company_accounts: [{ id: 7, name: 'Acme', owed: '10.00', credit_limit: '100.00', credit_left: '90.00' }],
  };

  function Form() {
    const [form, setForm] = React.useState(EMPTY_PAYMENT);
    return (
      <>
        <PaymentFields folioId={1} form={form} onChange={(p) => setForm((f) => ({ ...f, ...p }))} />
        <output data-testid="body">{JSON.stringify(paymentBody(form))}</output>
      </>
    );
  }
  const body = () => JSON.parse(screen.getByTestId('body').textContent!);

  it('offers only what can be used and asks for what is needed', async () => {
    jest.spyOn(api, 'get').mockResolvedValue({ data: options } as any);
    render(<Form />);
    await screen.findByText('M-Pesa');
    expect(screen.queryByText('Loyalty Points')).toBeNull();

    fireEvent.click(screen.getByText('Full balance'));
    fireEvent.change(screen.getByLabelText('Payment Method'), { target: { value: 'M_PESA' } });
    expect(screen.getByText(/already received/)).toBeTruthy();
    const ref = screen.getByLabelText(/Transaction reference/) as HTMLInputElement;
    expect(ref.required).toBe(true);
    fireEvent.change(ref, { target: { value: ' QX12 ' } });
    expect(body()).toEqual({ amount: '250000.00', payment_method: 'M_PESA', reference_number: 'QX12' });

    fireEvent.change(screen.getByLabelText('Payment Method'), { target: { value: 'CITY_LEDGER' } });
    fireEvent.change(screen.getByLabelText(/Company that pays later/), { target: { value: '7' } });
    expect(body()).toEqual({ amount: '250000.00', payment_method: 'CITY_LEDGER', company_account: 7 });
  });
});

describe('check-out panel', () => {
  const bill = (extra = {}) => ({
    billing: true, amount: '0.00', credit: '0.00', folio_id: 5, folio_number: 'F-5',
    folios: [{ id: 5, folio_number: 'F-5', balance: '0.00' }], unposted_nights: [], open_orders: [],
    open_orders_total: '0.00', can_allow_unpaid: false, ...extra,
  });
  const show = async (b: any) => {
    jest.spyOn(reservationService, 'checkOutBill').mockResolvedValue(b);
    const onDone = jest.fn();
    render(<CheckOutPanel reservationId={3} guestName="Asha" onClose={jest.fn()} onDone={onDone} />);
    await screen.findByText('Still to pay');
    return onDone;
  };
  const button = (name: string) => screen.queryByRole('button', { name });

  it('a paid bill: check out', async () => {
    const onDone = await show(bill());
    const out = jest.spyOn(reservationService, 'checkOut').mockResolvedValue({ warnings: [] });
    fireEvent.click(button('Check Out')!);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(out).toHaveBeenCalledWith(3, {});
  });

  it('front desk with an unpaid bill: no check-out, no payment, no override', async () => {
    mockPerms = new Set(['frontdesk.checkout']);
    await show(bill({ amount: '250000.00' }));
    expect(button('Check Out')).toBeNull();
    expect(button('Take Payment')).toBeNull();
    expect(button('Check Out Unpaid')).toBeNull();
    expect(screen.getByText(/Ask the cashier/)).toBeTruthy();
  });

  it('take payment completes the bill first and opens the payment form', async () => {
    mockPerms = new Set(['frontdesk.checkout', 'billing.payment']);
    await show(bill({ amount: '250000.00' }));
    jest.spyOn(reservationService, 'prepareCheckOut').mockResolvedValue(bill({ folio_id: 5 }));
    fireEvent.click(button('Take Payment')!);
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/billing/5?pay=1'));
  });

  it('a manager must give a reason', async () => {
    mockPerms = new Set(['frontdesk.checkout', 'frontdesk.checkout_unpaid']);
    const onDone = await show(bill({ amount: '250000.00', can_allow_unpaid: true }));
    const out = jest.spyOn(reservationService, 'checkOut').mockResolvedValue({ warnings: [] });
    fireEvent.click(button('Check Out Unpaid')!);
    expect((button('Allow and Check Out') as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Reason *'), { target: { value: 'Pays on Monday' } });
    fireEvent.click(button('Allow and Check Out')!);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(out).toHaveBeenCalledWith(3, { allow_unpaid: true, reason: 'Pays on Monday' });
  });

  it('shows the new amount when the bill grew meanwhile', async () => {
    mockPerms = new Set(['frontdesk.checkout']);
    await show(bill());
    jest.spyOn(reservationService, 'checkOut').mockRejectedValue(
      httpError(409, { error: 'The guest still owes 9.00', amount: '9.00', can_allow_unpaid: false }));
    fireEvent.click(button('Check Out')!);
    await screen.findByText(/still owes 9.00/);
    expect(button('Check Out')).toBeNull();
  });

  const bistro = (extra = {}) => ({ restaurant: 'Bistro', asked: true, currency: 'USD',
    orders: [{ number: 'A-7', total: '12.50', status: 'served' }], pending: [{ amount: '3.00' }], ...extra });

  it('a hotel without a restaurant: nothing about it', async () => {
    await show(bill());
    expect(screen.queryByText(/restaurant/i)).toBeNull();
  });

  it('open restaurant orders must be ticked off, in the currency of the restaurant', async () => {
    const onDone = await show(bill({ restaurants: [bistro()] }));
    expect(screen.getByText('A-7')).toBeTruthy();
    expect(screen.getByText(/USD\s12\.50/)).toBeTruthy();
    expect((button('Check Out') as HTMLButtonElement).disabled).toBe(true);
    const out = jest.spyOn(reservationService, 'checkOut').mockResolvedValue({ warnings: [] });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(button('Check Out')!);
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(out).toHaveBeenCalledWith(3, { restaurant_checked: true });
  });

  it('says it when the restaurant could not be asked', async () => {
    await show(bill({ restaurants: [bistro({ asked: false, orders: [], pending: [] })] }));
    expect(screen.getByText(/Could not check the restaurant/)).toBeTruthy();
  });

  it('asks again when the restaurant opened an order meanwhile', async () => {
    await show(bill());
    jest.spyOn(reservationService, 'checkOut').mockRejectedValue(
      httpError(409, { error: 'The restaurant has open orders.', code: 'RESTAURANT_OPEN', restaurants: [bistro()] }));
    fireEvent.click(button('Check Out')!);
    await screen.findByText('A-7');
    expect((button('Check Out') as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('quote', () => {
  it('shows each price once and ignores an old answer', async () => {
    jest.useFakeTimers();
    const rates = [100, 150, 150].map((rate, i) => ({ date: `2027-01-0${i + 7}`, rate, season: 'Standard' }));
    const quote = jest.spyOn(reservationService, 'quote').mockResolvedValue({
      nights: 3, rate_plan_name: null, daily_rates: rates, subtotal: 400, tax_amount: 72, total_amount: 472 });
    const props = { roomTypeId: '2', checkIn: '2027-01-07', adults: '2', minors: '0' };
    const { rerender } = render(<QuoteBox {...props} checkOut="2027-01-09" />);
    rerender(<QuoteBox {...props} checkOut="2027-01-10" />);
    await act(async () => { jest.advanceTimersByTime(400); });
    jest.useRealTimers();
    expect(quote).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/2 nights/)).toBeTruthy();
    expect(screen.getByText(/472\.00/)).toBeTruthy();
  });
});
