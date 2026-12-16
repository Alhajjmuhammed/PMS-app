/** Paying in the hotel's second currency. */
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import { paysOfBill, type SecondCurrency } from '../secondCurrency';
import FolioCorrections from '../../components/billing/FolioCorrections';
import PaymentFields, { EMPTY_PAYMENT, paymentBody } from '../../components/billing/PaymentFields';
import ReceivedByCurrency from '../../components/billing/ReceivedByCurrency';
import CurrencyDialog, { currencyQuestion } from '../../app/property/CurrencyDialog';
import ExchangeRate from '../../app/property/ExchangeRate';

const TZS: SecondCurrency = {
  currency: 'TZS', rate_id: 4, rate: '2500.000000', unit_currency: 'USD', rate_text: '1 USD = 2,500 TZS',
  decimals: 0, balance: '250025.00',
};
const method = (value: string, label: string, second = true) => (
  { value, label, available: true, reason: '', reference_required: false, second_currency: second });
const options = (second: SecondCurrency | null) => ({
  folio: 1, balance: '100.01', currency: 'USD', amount_due: '100.01', second_currency: second,
  methods: [method('CASH', 'Cash'), method('VOUCHER', 'Voucher', false)],
  loyalty: { available: false, reason: '', points: 0, point_value: null, max_amount: '0.00' }, company_accounts: [],
});

afterEach(() => jest.restoreAllMocks());

it('shows what an amount pays, in both directions of the rate', () => {
  expect(paysOfBill('250025', TZS, '100.01')).toBe(100.01);
  expect(paysOfBill('125000', TZS, '100.01')).toBe(50);
  const usd = { ...TZS, currency: 'USD', decimals: 2, balance: '60.40' };
  expect(paysOfBill('60.40', usd, '151010')).toBe(151010);   // the whole bill, whatever the rounding
  expect(paysOfBill('10', usd, '151010')).toBe(25000);
});

describe('payment form', () => {
  function Form({ reload = 0 }: { reload?: number }) {
    const [form, setForm] = React.useState(EMPTY_PAYMENT);
    return (
      <>
        <PaymentFields folioId={1} form={form} reload={reload} onChange={(p) => setForm((f) => ({ ...f, ...p }))} />
        <output data-testid="body">{JSON.stringify(paymentBody(form))}</output>
      </>
    );
  }
  const body = () => JSON.parse(screen.getByTestId('body').textContent!);

  it('has no currency choice when the hotel has no second currency', async () => {
    jest.spyOn(api, 'get').mockResolvedValue({ data: options(null) } as any);
    render(<Form />);
    await screen.findByText('Full balance');
    expect(screen.queryByLabelText('Currency received')).toBeNull();
    fireEvent.click(screen.getByText('Full balance'));
    expect(body()).toEqual({ amount: '100.01', payment_method: 'CASH' });
  });

  it('sends the received amount and the rate shown, and follows a changed rate', async () => {
    const get = jest.spyOn(api, 'get').mockResolvedValue({ data: options(TZS) } as any);
    const view = render(<Form />);
    fireEvent.change(await screen.findByLabelText('Currency received'), { target: { value: 'TZS' } });
    fireEvent.click(screen.getByText('Full balance'));
    expect(body()).toEqual({ amount: '250025.00', payment_method: 'CASH', currency: 'TZS', rate_id: 4 });
    expect(screen.getByText(/^Pays .*100\.01.* of the bill at 1 USD = 2,500 TZS/)).toBeTruthy();
    expect((screen.getByLabelText(/Amount received in TZS/) as HTMLInputElement).step).toBe('1');

    // refused: the page asks again and the full amount becomes the new one
    get.mockResolvedValue({ data: options({ ...TZS, rate_id: 5, rate: '2600', balance: '260026.00' }) } as any);
    view.rerender(<Form reload={1} />);
    await waitFor(() => expect(body()).toMatchObject({ amount: '260026.00', rate_id: 5 }));

    // switched off meanwhile
    get.mockResolvedValue({ data: options(null) } as any);
    view.rerender(<Form reload={2} />);
    await waitFor(() => expect(body()).toEqual({ amount: '', payment_method: 'CASH' }));
  });

  it('goes back to the own currency for a method that is not money', async () => {
    jest.spyOn(api, 'get').mockResolvedValue({ data: options(TZS) } as any);
    render(<Form />);
    fireEvent.change(await screen.findByLabelText('Currency received'), { target: { value: 'TZS' } });
    fireEvent.change(screen.getByLabelText('Payment Method'), { target: { value: 'VOUCHER' } });
    expect(screen.queryByLabelText('Currency received')).toBeNull();
    expect(body()).toEqual({ amount: '', payment_method: 'VOUCHER' });
  });
});

it('refunds in the currency that was received', async () => {
  const post = jest.spyOn(api, 'post').mockResolvedValue({ data: {} } as any);
  const payment: any = {
    id: 9, payment_number: 'PAY-9', payment_method: 'CASH', method_label: 'Cash', amount: '100.00', reference: '',
    refundable_amount: '60.00', refundable_received: '150000.00',
    received: { currency: 'TZS', amount: '250000.00', rate: '2500', unit_currency: 'USD', rate_text: '1 USD = 2,500 TZS' },
  };
  render(<FolioCorrections folioId={1} correction={{ kind: 'refund', payment }} onClose={jest.fn()} onDone={jest.fn()} />);
  const amount = screen.getByLabelText(/Amount given back in TZS/) as HTMLInputElement;
  expect([amount.value, amount.max, amount.step]).toEqual(['150000.00', '150000.00', '1']);
  fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'left early' } });
  fireEvent.submit(amount.closest('form')!);
  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(post.mock.calls[0][1]).toMatchObject({ amount: '150000.00', currency: 'TZS', reason: 'left early' });
});

it('warns before a refund that leaves a settled bill owed again', () => {
  const payment = (extra = {}): any => ({
    id: 9, payment_number: 'PAY-9', payment_method: 'CASH', method_label: 'Cash', amount: '100.00', reference: '',
    refundable_amount: '60.00', refundable_received: null, received: null, ...extra,
  });
  const show = (amountDue: string | undefined, amount: string, extra = {}) => {
    const { unmount } = render(<FolioCorrections folioId={1} amountDue={amountDue} correction={{ kind: 'refund', payment: payment(extra) }}
      onClose={jest.fn()} onDone={jest.fn()} />);
    fireEvent.change(screen.getByLabelText(/Amount given back/), { target: { value: amount } });
    const text = screen.queryByRole('alert')?.textContent ?? null;
    unmount();
    return text;
  };
  expect(show('0.00', '60')).toMatch(/guest owes .*60\.00 again/);
  expect(show('-20.00', '50')).toMatch(/guest owes .*30\.00 again/);
  expect(show('-20.00', '20')).toBeNull();   // only what was paid too much
  expect(show('15.00', '20')).toBeNull();    // not settled: nothing is opened again
  expect(show(undefined, '20')).toBeNull();
  expect(show('0.00', '')).toBeNull();
  const received = { currency: 'TZS', amount: '250000.00', rate: '2500', unit_currency: 'USD', rate_text: '1 USD = 2,500 TZS' };
  expect(show('0.00', '75000', { received, refundable_received: '150000.00' })).toMatch(/guest owes .*30\.00 again/);
});

it('shows the money received by method, and what another currency is worth', () => {
  const row = (currency: string, amount: string, base: string) => (
    { currency, cash: amount, card: '0', bank: '0', mobile: '0', amount, base_amount: base });
  const { container, rerender } = render(<ReceivedByCurrency rows={[row('USD', '0.00', '0.00')]} />);
  expect(container.innerHTML).toBe('');
  rerender(<ReceivedByCurrency rows={[row('USD', '100', '100')]} />);
  expect(screen.getByText('Money received')).toBeTruthy();
  expect(screen.queryByText('Worth in USD')).toBeNull();
  rerender(<ReceivedByCurrency rows={[row('USD', '100', '100'), row('TZS', '250000', '100')]} />);
  expect(screen.getByText('Worth in USD')).toBeTruthy();
  expect(screen.getByText(/200\.00/)).toBeTruthy();
});

describe('exchange rate setting', () => {
  const page = (current: any) => ({ data: { currency: 'USD', current, history: [] } } as any);
  const rate = { id: 1, second_currency: 'TZS', unit_currency: 'USD', rate: '2500.000000', text: '1 USD = 2,500 TZS',
    set_by: 'Asha', set_at: '2026-12-01T10:00:00Z' };

  it('is off at first and is set up the right way round', async () => {
    jest.spyOn(api, 'get').mockResolvedValue(page(null));
    const post = jest.spyOn(api, 'post').mockResolvedValue(page(rate));
    render(<ExchangeRate propertyId={3} canManage />);
    fireEvent.click(await screen.findByText('Set Up'));
    fireEvent.change(screen.getByLabelText('Second currency'), { target: { value: 'TZS' } });
    fireEvent.change(screen.getByLabelText(/is worth \(in TZS\)/), { target: { value: '2500' } });
    expect(screen.getByText('1 USD = 2,500 TZS')).toBeTruthy();
    fireEvent.click(screen.getByText('Save Rate'));
    await screen.findByText('Change Rate');
    expect(post).toHaveBeenCalledWith('/api/v1/properties/3/exchange-rate/',
      { second_currency: 'TZS', unit_currency: 'USD', rate: '2500' });
  });

  it('asks again when the server finds the rate strange, and then sends it as meant', async () => {
    jest.spyOn(api, 'get').mockResolvedValue(page(rate));
    const post = jest.spyOn(api, 'post').mockRejectedValueOnce({ response: { status: 409, data: {
      code: 'confirm_rate', error: 'x', reason: 'far_rate', last: '1 USD = 2,500 TZS', new: '1 USD = 250 TZS',
      examples: [{ owed: 'USD 80.00', paid: 'TZS 20,000' }] } } }).mockResolvedValue(page(rate));
    render(<ExchangeRate propertyId={3} canManage />);
    fireEvent.click(await screen.findByText('Change Rate'));
    fireEvent.change(screen.getByLabelText(/is worth/), { target: { value: '250' } });
    fireEvent.click(screen.getByText('Save Rate'));
    expect(await screen.findByText('Check the Rate')).toBeTruthy();
    expect(screen.getByText('A bill of USD 80.00 is paid with TZS 20,000')).toBeTruthy();
    fireEvent.click(screen.getByText('Yes, save this rate'));
    await screen.findByText('Change Rate');
    expect(post).toHaveBeenLastCalledWith('/api/v1/properties/3/exchange-rate/',
      { second_currency: 'TZS', unit_currency: 'USD', rate: '250', confirm: true });
  });

  it('names the usual rate when the first one is far from it', async () => {
    jest.spyOn(api, 'get').mockResolvedValue(page(rate));
    const post = jest.spyOn(api, 'post').mockRejectedValue({ response: { status: 409, data: {
      code: 'confirm_rate', error: 'x', reason: 'unusual_rate', last: null, usual: '1 USD = 2,500 TZS', new: '1 TZS = 2,500 USD',
      examples: [{ owed: 'TZS 90,000', paid: 'USD 225,000,000.00' }] } } });
    render(<ExchangeRate propertyId={3} canManage />);
    fireEvent.click(await screen.findByText('Change Rate'));
    fireEvent.change(screen.getByLabelText(/is worth/), { target: { value: '2500' } });
    fireEvent.click(screen.getByText('Save Rate'));
    expect((await screen.findByText('1 TZS = 2,500 USD')).parentElement!.textContent).toMatch(/about 1 USD = 2,500 TZS/);
    expect(screen.getByText('A bill of TZS 90,000 is paid with USD 225,000,000.00')).toBeTruthy();
    fireEvent.click(screen.getAllByText('Cancel').pop()!);
    expect(post.mock.calls[0][1]).not.toHaveProperty('confirm');
  });

  it('is read only without the permission', async () => {
    jest.spyOn(api, 'get').mockResolvedValue(page(rate));
    render(<ExchangeRate propertyId={3} canManage={false} />);
    await screen.findByText('1 USD = 2,500 TZS');
    expect(screen.queryByText('Change Rate')).toBeNull();
  });
});

it('shows what the amounts would become before a hotel gets another currency', () => {
  const data = { code: 'confirm_currency', from: 'USD', to: 'TZS', counts: { bookings: 3, open_bills: 2, payments: 1 },
    examples: [{ kind: 'room', name: 'Deluxe', before: 'USD 150,000.00', after: 'TZS 150,000' }] };
  expect(currencyQuestion({ response: { data: { code: 'currency_in_use' } } })).toBeNull();
  const go = jest.fn();
  render(<CurrencyDialog question={currencyQuestion({ response: { data } })} busy={false} onConfirm={go} onCancel={jest.fn()} />);
  expect(screen.getByText('Change the currency from USD to TZS?')).toBeTruthy();
  expect(screen.getByText('TZS 150,000')).toBeTruthy();
  expect(screen.getByText(/3 bookings, 2 open bills and 1 payments/)).toBeTruthy();
  fireEvent.click(screen.getByText('Yes, the amounts are in TZS'));
  expect(go).toHaveBeenCalled();
});
