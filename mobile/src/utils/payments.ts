/** Payments as the server sends them (billing serializers), and what the payment form needs. */

export const MOBILE_MONEY_METHODS = ['M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA'];

export interface PaymentForm {
  amount: string;
  method: string;
  reference: string;
  companyAccount: number | null;
  /** Second currency the amount was received in ('' = the hotel's own) and the rate shown for it. */
  currency?: string;
  rateId?: number | null;
}

/** The hotel's second currency as the server sends it (null when it takes only its own). */
export interface SecondCurrency {
  currency: string;
  rate_id: number;
  rate: string;
  /** "1 unit_currency = rate". */
  unit_currency: string;
  rate_text: string;
  decimals: number;
  balance?: string;
}

const NO_DECIMALS = ['TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF'];

/** "TZS 250,000", "USD 60.40": an amount with its currency. */
export function moneyIn(amount: any, currency: string): string {
  const value = Number(amount) || 0;
  const [whole, cents] = Math.abs(value).toFixed(NO_DECIMALS.includes(currency) ? 0 : 2).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return `${value < 0 ? '-' : ''}${currency} ${grouped}${cents ? `.${cents}` : ''}`;
}

/** "or TZS 250,000 (1 USD = 2,500 TZS)", null when there is no second currency or nothing to pay. */
export const inSecondCurrency = (second: SecondCurrency | null | undefined): string | null =>
  second && Number(second.balance) > 0 ? `${moneyIn(second.balance, second.currency)} (${second.rate_text})` : null;

/** About what `amount` pays of the bill in the hotel's currency (the server decides). */
export function paysOfBill(amount: string, second: SecondCurrency, due: string): number {
  const received = Number(amount) || 0;
  if (Number(due) > 0 && received === Number(second.balance)) return Number(due);   // exactly the whole bill
  const rate = Number(second.rate);
  const value = second.unit_currency === second.currency ? received * rate : received / rate;
  return Math.round(value * 100) / 100;
}

/** What to change in the form when the rate is another one (or off) since it was opened; null = nothing. */
export function followRate(
  form: PaymentForm, before: SecondCurrency | null | undefined, now: SecondCurrency | null | undefined,
): Partial<PaymentForm> | null {
  if (!form.currency) return null;
  if (now?.currency !== form.currency) return { currency: '', rateId: null, amount: '' };
  if (now.rate_id === form.rateId) return null;
  const full = form.amount !== '' && Number(form.amount) === Number(before?.balance);
  return { rateId: now.rate_id, ...(full ? { amount: String(now.balance) } : {}) };
}

export const needsReference = (method: string): boolean =>
  MOBILE_MONEY_METHODS.includes(method) || method === 'VOUCHER';

export function referenceLabel(method: string): string {
  if (MOBILE_MONEY_METHODS.includes(method)) return 'Transaction reference (from the SMS) *';
  if (method === 'VOUCHER') return 'Voucher number *';
  return 'Reference number (optional)';
}

/** What is wrong with the form, or null. */
export function paymentFormError(form: PaymentForm): string | null {
  if (!(parseFloat(form.amount) > 0)) return 'Please enter a valid payment amount';
  if (form.currency && NO_DECIMALS.includes(form.currency) && !Number.isInteger(parseFloat(form.amount))) {
    return `${form.currency} has no decimals. Enter a whole amount.`;
  }
  if (form.method === 'CITY_LEDGER' && !form.companyAccount) return 'Choose the company that pays later';
  if (needsReference(form.method) && !form.reference.trim()) {
    return form.method === 'VOUCHER' ? 'Enter the voucher number' : 'Enter the transaction reference from the SMS';
  }
  return null;
}

export function paymentBody(form: PaymentForm) {
  return {
    payment_method: form.method,
    amount: parseFloat(form.amount).toFixed(2),
    reference_number: form.reference.trim(),
    ...(form.currency ? { currency: form.currency, rate_id: form.rateId } : {}),
    ...(form.method === 'CITY_LEDGER' ? { company_account: form.companyAccount } : {}),
  };
}

export interface PaymentLine {
  title: string;
  /** counts = money in, back = given back, voided = does not count */
  kind: 'counts' | 'back' | 'voided';
  note: string | null;
  /** What was handed over in another currency, with the rate of the payment. */
  received: string | null;
}

/** How one payment is shown in a list. */
export function paymentLine(payment: any): PaymentLine {
  const label = [payment.method_label || payment.payment_method, payment.company_name].filter(Boolean).join(' · ');
  const refund = payment.refund_of !== null && payment.refund_of !== undefined;
  const title = refund ? `Refund · ${label}` : label;
  const got = payment.received;
  const received = got
    ? `${refund ? 'Given back' : 'Received'} ${moneyIn(got.amount, got.currency)} (${got.rate_text})` : null;
  if (payment.status === 'VOIDED') {
    const by = payment.voided_by_name ? ` by ${payment.voided_by_name}` : '';
    return { title, kind: 'voided', received, note: `Voided${by}: ${payment.void_reason || ''}` };
  }
  if (refund) return { title, kind: 'back', received, note: payment.refund_reason ? `Reason: ${payment.refund_reason}` : null };
  return { title, kind: 'counts', received, note: null };
}
