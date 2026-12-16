/** A payment is recorded once, with what its method needs, and shown for what it is. */
import {
  followRate, inSecondCurrency, needsReference, paymentBody, paymentFormError, paymentLine, paysOfBill,
} from '../payments';
import { money } from '../format';
import { clearRequestKey, forgetRecordedKey, isDefiniteAnswer, requestKey, sendOnce } from '../requestKey';

const mockStore = new Map<string, string>();
jest.mock('expo-secure-store', () => ({
  getItemAsync: async (k: string) => mockStore.get(k) ?? null,
  setItemAsync: async (k: string, v: string) => { mockStore.set(k, v); },
  deleteItemAsync: async (k: string) => { mockStore.delete(k); },
}));

const form = { amount: '250000', method: 'CASH', reference: '', companyAccount: null };

describe('request key', () => {
  beforeEach(() => clearRequestKey('pay.1'));

  it('stays the same until a definite answer, also after a restart', async () => {
    const keys: string[] = [];
    const send = (result: Promise<any>) => sendOnce('pay.1', (k) => { keys.push(k); return result; });
    await expect(send(Promise.reject({ message: 'Network Error' }))).rejects.toBeTruthy();
    expect(mockStore.get('request-key.pay.1')).toBe(keys[0]);   // what a restarted app reads
    await expect(send(Promise.reject({ statusCode: 504 }))).rejects.toBeTruthy();
    await send(Promise.resolve('ok'));
    expect(new Set(keys).size).toBe(1);
    expect(keys[0]).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    await send(Promise.resolve('ok'));
    expect(new Set(keys).size).toBe(2);
  });

  it('is dropped after a refusal or when the list shows the payment', async () => {
    const first = await requestKey('pay.1');
    await expect(sendOnce('pay.1', () => Promise.reject({ statusCode: 400 }))).rejects.toBeTruthy();
    const second = await requestKey('pay.1');
    expect(second).not.toBe(first);
    await forgetRecordedKey('pay.1', [{ idempotency_key: 'other' }]);
    expect(await requestKey('pay.1')).toBe(second);
    await forgetRecordedKey('pay.1', [{ idempotency_key: second }]);
    expect(await requestKey('pay.1')).not.toBe(second);
  });

  it('knows what is definite', () => {
    expect(isDefiniteAnswer({ statusCode: 409 })).toBe(true);
    expect(isDefiniteAnswer({ statusCode: 500 })).toBe(false);
    expect(isDefiniteAnswer({ message: 'timeout' })).toBe(false);
  });
});

describe('payment form', () => {
  it('asks for the reference of mobile money and vouchers', () => {
    expect(paymentFormError(form)).toBeNull();
    for (const method of ['M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA', 'VOUCHER']) {
      expect(needsReference(method)).toBe(true);
      expect(paymentFormError({ ...form, method })).toBeTruthy();
      expect(paymentFormError({ ...form, method, reference: ' QX1 ' })).toBeNull();
    }
    expect(paymentFormError({ ...form, amount: '0' })).toBeTruthy();
  });

  it('names the company only for a bill left to a company', () => {
    expect(paymentFormError({ ...form, method: 'CITY_LEDGER' })).toBeTruthy();
    expect(paymentBody({ ...form, method: 'CITY_LEDGER', companyAccount: 7 })).toEqual({
      payment_method: 'CITY_LEDGER', amount: '250000.00', reference_number: '', company_account: 7 });
    expect(paymentBody({ ...form, companyAccount: 7 })).not.toHaveProperty('company_account');
  });
});

describe('payment list', () => {
  const payment = { method_label: 'M-Pesa', status: 'COMPLETED', refund_of: null };
  it('tells payments, refunds and voided payments apart', () => {
    expect(paymentLine(payment)).toEqual({ title: 'M-Pesa', kind: 'counts', received: null, note: null });
    expect(paymentLine({ ...payment, refund_of: 3, refund_reason: 'Left early' })).toEqual({
      title: 'Refund · M-Pesa', kind: 'back', received: null, note: 'Reason: Left early' });
    expect(paymentLine({ ...payment, status: 'VOIDED', voided_by_name: 'Asha', void_reason: 'Twice' })).toEqual({
      title: 'M-Pesa', kind: 'voided', received: null, note: 'Voided by Asha: Twice' });
  });
});

describe('second currency', () => {
  const tzs = { currency: 'TZS', rate_id: 4, rate: '2500.000000', unit_currency: 'USD', rate_text: '1 USD = 2,500 TZS',
    decimals: 0, balance: '250025.00' };
  const usd = { ...tzs, currency: 'USD', decimals: 2, balance: '60.40' };
  const paying = { ...form, amount: '250025.00', currency: 'TZS', rateId: 4 };

  it('writes amounts with their currency', () => {
    expect(money('1250025.00', 'TZS')).toBe('TZS 1,250,025');
    expect(money('-60.4', 'USD')).toBe('-USD 60.40');
    expect(inSecondCurrency(tzs)).toBe('TZS 250,025 (1 USD = 2,500 TZS)');
    expect(inSecondCurrency(null)).toBeNull();
    expect(inSecondCurrency({ ...tzs, balance: '0.00' })).toBeNull();
  });

  it('shows what an amount pays', () => {
    expect(paysOfBill('250025', tzs, '100.01')).toBe(100.01);
    expect(paysOfBill('125000', tzs, '100.01')).toBe(50);
    expect(paysOfBill('60.40', usd, '151010')).toBe(151010);
    expect(paysOfBill('10', usd, '151010')).toBe(25000);
  });

  it('sends the currency and the rate only when it was chosen', () => {
    expect(paymentBody(paying)).toMatchObject({ amount: '250025.00', currency: 'TZS', rate_id: 4 });
    expect(paymentBody({ ...form, currency: '', rateId: null })).not.toHaveProperty('currency');
    expect(paymentFormError(paying)).toBeNull();
    expect(paymentFormError({ ...paying, amount: '1000.5' })).toMatch(/no decimals/);
  });

  it('follows a rate that changed while the form was open', () => {
    const now = { ...tzs, rate_id: 5, balance: '260026.00' };
    expect(followRate(paying, tzs, tzs)).toBeNull();
    expect(followRate(form, tzs, now)).toBeNull();
    expect(followRate(paying, tzs, now)).toEqual({ rateId: 5, amount: '260026.00' });
    expect(followRate({ ...paying, amount: '1000' }, tzs, now)).toEqual({ rateId: 5 });
    expect(followRate(paying, tzs, null)).toEqual({ currency: '', rateId: null, amount: '' });
  });

  it('shows what was handed over', () => {
    const payment = { method_label: 'Cash', status: 'COMPLETED', refund_of: null,
      received: { currency: 'TZS', amount: '250000.00', rate_text: '1 USD = 2,500 TZS' } };
    expect(paymentLine(payment).received).toBe('Received TZS 250,000 (1 USD = 2,500 TZS)');
    expect(paymentLine({ ...payment, refund_of: 1, received: { ...payment.received, amount: '-5000.00' } }).received)
      .toBe('Given back TZS 5,000 (1 USD = 2,500 TZS)');
  });
});

it('an amount with commas or spaces is refused, never cut off at the comma', () => {
  for (const amount of ['50,000', '50 000', '1.000.000', '50000/=']) {
    expect(paymentFormError({ ...form, amount })).toContain('digits only');
  }
  for (const amount of ['50000', ' 50000 ', '10.50', '.5']) expect(paymentFormError({ ...form, amount })).toBeNull();
});
