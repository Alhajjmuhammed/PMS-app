/** Payments as the server sends them (billing serializers), and what the payment form needs. */
import { t } from '../i18n';
import { hasDecimals, money } from './format';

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

/** "or TZS 250,000 (1 USD = 2,500 TZS)", null when there is no second currency or nothing to pay. */
export const inSecondCurrency = (second: SecondCurrency | null | undefined): string | null =>
  second && Number(second.balance) > 0 ? `${money(second.balance, second.currency)} (${second.rate_text})` : null;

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
  if (MOBILE_MONEY_METHODS.includes(method)) return t('Transaction reference (from the SMS) *');
  if (method === 'VOUCHER') return t('Voucher number *');
  return t('Reference number (optional)');
}

/** What is wrong with the form, or null. */
export function paymentFormError(form: PaymentForm): string | null {
  // parseFloat('50,000') is 50: an amount that is not a plain number is never sent
  if (form.amount.trim() && !/^\d*\.?\d*$/.test(form.amount.trim())) {
    return t('Write the amount with digits only, without commas or spaces: 50000');
  }
  if (!(parseFloat(form.amount) > 0)) return t('Please enter a valid payment amount');
  if (form.currency && !hasDecimals(form.currency) && !Number.isInteger(parseFloat(form.amount))) {
    return t('{currency} has no decimals. Enter a whole amount.', { currency: form.currency });
  }
  if (form.method === 'CITY_LEDGER' && !form.companyAccount) return t('Choose the company that pays later');
  if (needsReference(form.method) && !form.reference.trim()) {
    return form.method === 'VOUCHER' ? t('Enter the voucher number') : t('Enter the transaction reference from the SMS');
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
  const label = [t(payment.method_label || payment.payment_method || ''), payment.company_name].filter(Boolean).join(' · ');
  const refund = payment.refund_of !== null && payment.refund_of !== undefined;
  const title = refund ? `${t('Refund')} · ${label}` : label;
  const got = payment.received;
  const received = got
    ? `${refund ? t('Given back') : t('Received')} ${money(Math.abs(Number(got.amount)), got.currency)} (${got.rate_text})` : null;
  if (payment.status === 'VOIDED') {
    const reason = payment.void_reason || '';
    const note = payment.voided_by_name
      ? t('Voided by {name}: {reason}', { name: payment.voided_by_name, reason }) : t('Voided: {reason}', { reason });
    return { title, kind: 'voided', received, note };
  }
  if (refund) return { title, kind: 'back', received, note: payment.refund_reason ? t('Reason: {reason}', { reason: payment.refund_reason }) : null };
  return { title, kind: 'counts', received, note: null };
}
