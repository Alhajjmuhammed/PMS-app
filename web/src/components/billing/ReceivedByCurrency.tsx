import { formatMoney } from '@/lib/format';
import type { CurrencyRow } from '@/lib/secondCurrency';
import { tbodyClass, tdClass, thClass, theadRowClass, trClass } from '@/components/ui';
import clsx from 'clsx';
import { t } from '@/lib/i18n';

/**
 * Money received, each currency on its own line as a drawer holds it. Nothing for a
 * hotel that only took its own currency.
 */
export default function ReceivedByCurrency({ rows }: { rows?: CurrencyRow[] | null }) {
  if (!rows || rows.length < 2) return null;
  const own = rows[0].currency;
  const total = rows.reduce((sum, r) => sum + Number(r.base_amount), 0);
  const right = clsx(tdClass, 'text-right whitespace-nowrap');
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
      <div className="px-6 py-4 border-b border-slate-100">
        <h2 className="font-semibold text-slate-800">{t('Money received per currency')}</h2>
        <p className="text-xs text-slate-400 mt-0.5">{t('Refunds are taken off. Each payment counts at the rate it was taken at.')}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className={theadRowClass}>
              <th className={thClass}>{t('Currency')}</th>
              {[t('Cash'), t('Mobile money'), t('Card'), t('Bank'), t('Received'), t('Worth in {currency}', { currency: own })].map((h) => (
                <th key={h} className={clsx(thClass, 'text-right')}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className={tbodyClass}>
            {rows.map((r) => (
              <tr key={r.currency} className={trClass}>
                <td className={clsx(tdClass, 'font-medium text-slate-800')}>{r.currency}</td>
                {[r.cash, r.mobile, r.card, r.bank].map((v, i) => <td key={i} className={right}>{formatMoney(v, r.currency)}</td>)}
                <td className={clsx(right, 'font-semibold text-slate-800')}>{formatMoney(r.amount, r.currency)}</td>
                <td className={right}>{formatMoney(r.base_amount, own)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-200 bg-slate-50/60">
              <td colSpan={6} className={clsx(right, 'font-bold text-slate-700')}>{t('Total')}</td>
              <td className={clsx(right, 'font-bold text-slate-900')}>{formatMoney(total, own)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
