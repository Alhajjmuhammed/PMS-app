/** A payment is recorded once, with what its method needs, and shown for what it is. */
import { needsReference, paymentBody, paymentFormError, paymentLine } from '../payments';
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
    expect(paymentLine(payment)).toEqual({ title: 'M-Pesa', kind: 'counts', note: null });
    expect(paymentLine({ ...payment, refund_of: 3, refund_reason: 'Left early' })).toEqual({
      title: 'Refund · M-Pesa', kind: 'back', note: 'Reason: Left early' });
    expect(paymentLine({ ...payment, status: 'VOIDED', voided_by_name: 'Asha', void_reason: 'Twice' })).toEqual({
      title: 'M-Pesa', kind: 'voided', note: 'Voided by Asha: Twice' });
  });
});
