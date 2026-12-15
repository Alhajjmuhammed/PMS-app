/** Payments as the server sends them (billing serializers), and what the payment form needs. */

export const MOBILE_MONEY_METHODS = ['M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA'];

export interface PaymentForm {
  amount: string;
  method: string;
  reference: string;
  companyAccount: number | null;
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
    ...(form.method === 'CITY_LEDGER' ? { company_account: form.companyAccount } : {}),
  };
}

export interface PaymentLine {
  title: string;
  /** counts = money in, back = given back, voided = does not count */
  kind: 'counts' | 'back' | 'voided';
  note: string | null;
}

/** How one payment is shown in a list. */
export function paymentLine(payment: any): PaymentLine {
  const label = [payment.method_label || payment.payment_method, payment.company_name].filter(Boolean).join(' · ');
  const refund = payment.refund_of !== null && payment.refund_of !== undefined;
  const title = refund ? `Refund · ${label}` : label;
  if (payment.status === 'VOIDED') {
    const by = payment.voided_by_name ? ` by ${payment.voided_by_name}` : '';
    return { title, kind: 'voided', note: `Voided${by}: ${payment.void_reason || ''}` };
  }
  if (refund) return { title, kind: 'back', note: payment.refund_reason ? `Reason: ${payment.refund_reason}` : null };
  return { title, kind: 'counts', note: null };
}
