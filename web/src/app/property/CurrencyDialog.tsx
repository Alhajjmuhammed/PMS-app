'use client';

import { ConfirmDialog } from '@/components/ui';
import { t } from '@/lib/i18n';

/** The server's question before it gives the amounts of a hotel another currency. */
export interface CurrencyQuestion {
  code: 'confirm_currency';
  from: string;
  to: string;
  examples: { kind: 'room' | 'limit' | 'bill' | 'payment'; name: string; before: string; after: string }[];
  counts: { bookings: number; open_bills: number; payments: number };
}

/** The question in a failed save, null for any other error. */
export const currencyQuestion = (err: any): CurrencyQuestion | null =>
  (err?.response?.data?.code === 'confirm_currency' ? err.response.data : null);

/** Nothing is converted when a hotel's currency changes: shows what its own amounts would become. */
export default function CurrencyDialog({ question, busy, onConfirm, onCancel }: {
  question: CurrencyQuestion | null;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!question) return null;
  const { from, to, examples, counts } = question;
  const what = { room: t('Room'), limit: t('Limit of restaurant charges for a room'), bill: t('Bill'), payment: t('Payment') };
  return (
    <ConfirmDialog
      open title={t('Change the currency from {from} to {to}?', { from, to })} danger={false} busy={busy}
      confirmLabel={t('Yes, the amounts are in {to}', { to })} onConfirm={onConfirm} onCancel={onCancel}
      message={(
        <div className="space-y-3">
          <p>{t('Amounts are NOT converted. Each one keeps its number and only gets the other currency:')}</p>
          <ul className="text-left space-y-1">
            {examples.map((e) => (
              <li key={e.kind + e.name}>
                <span className="block text-xs text-slate-400">{what[e.kind]} {e.name}</span>
                <span className="text-slate-700">{e.before} → <span className="font-semibold">{e.after}</span></span>
              </li>
            ))}
          </ul>
          <p>{t('This changes {bookings} bookings, {bills} open bills and {payments} payments. An exchange rate is turned off.', {
            bookings: counts.bookings, bills: counts.open_bills, payments: counts.payments,
          })}</p>
          <p className="font-semibold text-slate-700">{t('Go on only if the prices were in {to} all along.', { to })}</p>
        </div>
      )} />
  );
}
