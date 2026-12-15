/**
 * The second currency a hotel takes payments in. Rates, balances and what a payment
 * pays come from the server; here is only what the forms show while somebody types.
 */
export interface SecondCurrency {
  currency: string;
  /** Sent back with the payment, so that an old rate is noticed. */
  rate_id: number;
  rate: string;
  /** "1 unit_currency = rate". */
  unit_currency: string;
  rate_text: string;
  decimals: number;
  balance?: string;
  total?: string;
}

export interface ReceivedMoney {
  currency: string;
  amount: string;
  rate: string;
  unit_currency: string;
  rate_text: string;
}

export interface CurrencyRow {
  currency: string;
  cash: string;
  card: string;
  bank: string;
  mobile: string;
  amount: string;
  base_amount: string;
}

export const stepOf = (second: SecondCurrency): string => (second.decimals === 0 ? '1' : '0.01');

/** Step for giving back money: whole numbers when the currency of the payment has no decimals. */
export const stepFor = (currency: string): string => (NO_DECIMALS.includes(currency) ? '1' : '0.01');
const NO_DECIMALS = ['TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF'];

/** About what `amount` pays of the bill in the hotel's currency (the server decides). */
export function paysOfBill(amount: string, second: SecondCurrency, due: string): number {
  const received = Number(amount);
  if (Number(due) > 0 && received === Number(second.balance)) return Number(due);   // exactly the whole bill
  const rate = Number(second.rate);
  const value = second.unit_currency === second.currency ? received * rate : received / rate;
  return Math.round(value * 100) / 100;
}
