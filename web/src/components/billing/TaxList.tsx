'use client';

import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { DocumentArrowDownIcon } from '@heroicons/react/24/outline';
import { download } from '@/components/payroll/parts';
import { TableCard, btnSecondary, tbodyClass, tdClass, thClass, theadRowClass, trClass } from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { t } from '@/lib/i18n';

interface Answer {
  currency: string; charges_total: string; tax_total: string;
  results: { name: string; rate: string | null; taxable: string; amount: string; guest_nights: string }[];
}
const URL = '/api/v1/billing/tax-list/';

/** What was charged of each tax between two days, to check the tax returns against. Nothing without a tax. */
export default function TaxList({ start, end }: { start: string; end: string }) {
  const [data, setData] = useState<Answer | null>(null);
  const [error, setError] = useState('');
  const params = { start_date: start, end_date: end };

  useEffect(() => {
    let current = true;
    setData(null);
    setError('');
    api.get<Answer>(URL, { params: { start_date: start, end_date: end } }).then(
      (r) => { if (current) setData(r.data); },
      (err) => { if (current) setError(apiErrorMessage(err, t('The taxes could not be loaded.'))); });
    return () => { current = false; };
  }, [start, end]);

  const csv = () => download(URL, { ...params, file: 'csv' }, `taxes_${start}_${end}.csv`, 'text/csv')
    .catch((err) => setError(apiErrorMessage(err, t('Download failed'))));

  if (error) return <p className="text-sm text-red-700">{error}</p>;
  if (!data?.results?.length) return null;
  return (
    <TableCard>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <div className="min-w-0 flex-1 basis-56">
          <h2 className="font-semibold text-slate-800">{t('Taxes charged')}</h2>
          <p className="text-xs text-slate-500">{t('By the day of the charge, less discounts and cancelled charges. A working list, not a tax return.')}</p>
        </div>
        <button onClick={csv} className={btnSecondary}><DocumentArrowDownIcon className="h-4 w-4" />{' '}{t('Download CSV')}</button>
      </div>
      <table className="w-full text-sm">
        <thead>
          <tr className={theadRowClass}>
            <th className={thClass}>{t('Tax')}</th>
            <th className={clsx(thClass, 'text-right max-sm:hidden')}>{t('Worked out on')}</th>
            <th className={clsx(thClass, 'text-right')}>{t('Tax charged')}</th>
          </tr>
        </thead>
        <tbody className={tbodyClass}>
          {data.results.map((r) => {
            const on = r.guest_nights ? t('{count} guest nights', { count: r.guest_nights }) : formatMoney(r.taxable, data.currency);
            return (
              <tr key={`${r.name}/${r.rate}`} className={trClass}>
                <td className={tdClass}>{t(r.name)}{r.rate && ` ${r.rate}%`}<span className="block text-xs text-slate-500 sm:hidden">{on}</span></td>
                <td className={clsx(tdClass, 'whitespace-nowrap text-right max-sm:hidden')}>{on}</td>
                <td className={clsx(tdClass, 'whitespace-nowrap text-right font-semibold')}>{formatMoney(r.amount, data.currency)}</td>
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr className="border-t border-slate-200 bg-slate-50/60 font-bold">
            <td className={tdClass}>{t('Total')}</td>
            <td className="max-sm:hidden" />
            <td className={clsx(tdClass, 'whitespace-nowrap text-right')}>{formatMoney(data.tax_total, data.currency)}</td>
          </tr>
        </tfoot>
      </table>
    </TableCard>
  );
}
