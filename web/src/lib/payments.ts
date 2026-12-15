import { msg, t } from './i18n';
import type { ReceivedMoney, SecondCurrency } from './secondCurrency';

/** Payment methods and what a folio can be paid with. The list itself comes from the server. */
export interface PaymentMethodOption {
  value: string;
  label: string;
  available: boolean;
  reason: string;
  reference_required: boolean;
  /** May be received in the hotel's second currency. */
  second_currency?: boolean;
}

export interface PaymentOptions {
  folio: number;
  balance: string;
  currency?: string;
  /** The balance without a leftover too small to pay (TZS 0.44). */
  amount_due?: string;
  second_currency?: SecondCurrency | null;
  methods: PaymentMethodOption[];
  loyalty: { available: boolean; reason: string; points: number; point_value: string | null; max_amount: string };
  company_accounts: { id: number; name: string; owed: string; credit_limit: string | null; credit_left: string | null }[];
}

export interface FolioPayment {
  id: number;
  payment_number: string;
  payment_method: string;
  method_label: string;
  amount: string;
  status: string;
  reference: string;
  card_last_four: string;
  payment_date: string;
  received_by_name: string;
  company_name: string;
  loyalty_points: number;
  refund_of: number | null;
  refund_reason: string;
  refundable_amount: string;
  /** What was handed over, when that was not the hotel's own currency. */
  received?: ReceivedMoney | null;
  refundable_received?: string | null;
  voided_at: string | null;
  voided_by_name: string;
  void_reason: string;
  idempotency_key?: string | null;
}

export interface FolioDiscount {
  id: number;
  discount_type: 'PERCENT' | 'AMOUNT';
  value: string;
  amount: string;
  tax_amount: string;
  reason: string;
  created_by_name: string;
  created_at: string;
  cancelled_at: string | null;
  cancelled_by_name: string;
  cancel_reason: string;
  idempotency_key?: string | null;
}

export const CARD_METHODS = ['CREDIT_CARD', 'DEBIT_CARD'];
export const MOBILE_MONEY_METHODS = ['M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA'];
/** No money changes hands: they cannot be used to give money back. */
export const NOT_MONEY = ['CITY_LEDGER', 'VOUCHER', 'LOYALTY'];

/** For money received or given back without a folio (a company pays its account, a refund). */
export const MONEY_METHODS: { value: string; label: string }[] = [
  { value: 'CASH', label: msg('Cash') },
  { value: 'M_PESA', label: msg('M-Pesa') },
  { value: 'TIGO_PESA', label: msg('Mixx by Yas (Tigo Pesa)') },
  { value: 'AIRTEL_MONEY', label: msg('Airtel Money') },
  { value: 'HALOPESA', label: msg('HaloPesa') },
  { value: 'BANK_TRANSFER', label: msg('Bank Transfer') },
  { value: 'CREDIT_CARD', label: msg('Credit Card') },
  { value: 'DEBIT_CARD', label: msg('Debit Card') },
];

export const needsReference = (method: string) => MOBILE_MONEY_METHODS.includes(method) || method === 'VOUCHER';

export function referenceLabel(method: string): string {
  if (MOBILE_MONEY_METHODS.includes(method)) return t('Transaction reference (from the SMS)');
  if (method === 'VOUCHER') return t('Voucher number');
  return t('Reference number');
}

/** Payments count while they are completed; voided ones are only shown. */
export const isVoided = (p: { status: string }) => p.status === 'VOIDED';
export const isRefund = (p: { refund_of: number | null }) => p.refund_of != null;
