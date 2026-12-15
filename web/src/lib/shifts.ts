import { formatMoney } from './format';
import { t } from './i18n';

/** Cash of one currency in a cashier's drawer; counted and difference only after closing. */
export interface Drawer {
  currency: string;
  opening: string;
  received: string;
  expected: string;
  counted: string | null;
  difference: string | null;
}

export interface Shift {
  id: number;
  user: number;
  user_name: string;
  shift_start: string;
  shift_end: string | null;
  is_open: boolean;
  cash: Drawer[];
  total_card_received: string;
  total_mobile_received: string;
  notes: string;
}

/** 0.30 - 0.10 - 0.20 is nothing, not 0.00000000000000003. */
export const toCents = (value: number): number => Math.round(value * 100) / 100;

/** "TZS 1,000 short", "TZS 500 too much", "OK". */
export function differenceText(value: number, currency: string): string {
  const difference = toCents(value);
  if (difference === 0) return t('OK');
  const amount = formatMoney(Math.abs(difference), currency);
  return difference < 0 ? t('{amount} short', { amount }) : t('{amount} too much', { amount });
}
