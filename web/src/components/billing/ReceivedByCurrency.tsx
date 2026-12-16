import { formatMoney } from '@/lib/format';
import type { CurrencyRow } from '@/lib/secondCurrency';
import { tbodyClass, tdClass, thClass, theadRowClass, trClass } from '@/components/ui';
import clsx from 'clsx';
import { t } from '@/lib/i18n';

/**
 * Money received by method, each currency on its own line as a drawer holds it. It is no
 * part of the revenue (the charges). Nothing while no money came in.
 */
export default function ReceivedByCurrency({ rows, note }: { rows?: CurrencyRow[] | null; note?: string }) {
  if (!rows?.length || (rows.length === 1 && Number(rows[0].amount) === 0)) return null;
  const several = rows.length > 1;
  const own = rows[0].currency;
  const total = rows.reduce((sum, r) => sum + Number(r.base_amount), 0);
  const right = clsx(tdClass, 'text-right whitespace-nowrap');
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
      <div className="px-6 py-4 border-b border-slate-100">
        <h2 className="font-semibold text-slate-800">{t('Money received')}</h2>
        <p className="text-xs text-slate-400 mt-0.5">{t('Refunds are taken off. Each payment counts at the rate it was taken at.')}{note && ` ${note}.`}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className={theadRowClass}>
              <th className={thClass}>{t('Currency')}</th>
              {[t('Cash'), t('Mobile money'), t('Card'), t('Bank'), t('Received'), ...(several ? [t('Worth in {currency}', { currency: own })] : [])].map((h) => (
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
                {several && <td className={right}>{formatMoney(r.base_amount, own)}</td>}
              </tr>
            ))}
          </tbody>
          {several && <tfoot>
            <tr className="border-t border-slate-200 bg-slate-50/60">
              <td colSpan={6} className={clsx(right, 'font-bold text-slate-700')}>{t('Total')}</td>
              <td className={clsx(right, 'font-bold text-slate-900')}>{formatMoney(total, own)}</td>
            </tr>
          </tfoot>}
        </table>
      </div>
    </div>
  );
}
