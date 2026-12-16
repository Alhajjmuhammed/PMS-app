'use client';

/** The pay runs of the hotel, one per month. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import clsx from 'clsx';
import { BanknotesIcon, PlusIcon } from '@heroicons/react/24/outline';
import { FormPanel, Notice, PayrollPage, StatusBadge } from '@/components/payroll/parts';
import {
  EmptyState, LoadingState, TableCard, btnPrimary, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t } from '@/lib/i18n';
import { toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { PAYROLL, Run, monthName, sumOf } from '@/lib/payroll';

/** The month after the last run, else this month. */
function nextMonth(runs: Run[]): string {
  if (!runs.length) return `${toLocalDateString().slice(0, 7)}-01`;
  const [y, m] = runs.map((r) => r.month).sort().reverse()[0].split('-').map(Number);
  return m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, '0')}-01`;
}

export default function PayRunsPage() {
  const { can } = usePermissions();
  const router = useRouter();
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState('');
  const [starting, setStarting] = useState(false);

  const load = useCallback(async () => {
    try {
      setRuns((await api.get<Run[]>(`${PAYROLL}runs/`)).data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, t('The pay runs could not be loaded.')));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const start = can('payroll.run') && (
    <button onClick={() => setStarting(true)} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('Start a pay run')}</button>
  );

  return (
    <PayrollPage title={t('Payroll')} subtitle={t('Salaries, deductions and payslips, month by month')} actions={runs?.length ? start : undefined}>
      {error && <Notice tone="red">{error}</Notice>}
      {!runs && !error && <LoadingState />}
      {runs && (
        <TableCard>
          {runs.length === 0 ? (
            <EmptyState icon={BanknotesIcon} title={t('No pay runs yet.')}
              text={t('Add your employees, check the rates, then start the first month.')} action={start} />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Month')}</th>
                  <th className={clsx(thClass, 'max-sm:hidden')}>{t('Status')}</th>
                  <th className={clsx(thClass, 'text-right max-sm:hidden')}>{t('Gross pay')}</th>
                  <th className={clsx(thClass, 'whitespace-nowrap text-right')}>{t('Net pay')}</th>
                  <th className={clsx(thClass, 'text-right max-md:hidden')}>{t('Paid by the employer on top')}</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {runs.map((r) => {
                  const money = (value?: string | number) => (value === undefined || r.status === 'DRAFT' ? '—' : formatMoney(value, r.currency));
                  return (
                    <tr key={r.id} className={trClass}>
                      <td className={tdClass}>
                        <Link href={`/payroll/runs/${r.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{monthName(r.month)}</Link>
                        <p className="mt-1 sm:hidden"><StatusBadge status={r.status} /></p>
                      </td>
                      <td className={clsx(tdClass, 'max-sm:hidden')}><StatusBadge status={r.status} /></td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right max-sm:hidden')}>{money(r.totals.gross)}</td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right font-semibold')}>{money(r.totals.net)}</td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right max-md:hidden')}>
                        {money(sumOf([r.totals.pension_employer, r.totals.sdl, r.totals.wcf, r.totals.health_employer]))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </TableCard>
      )}
      {starting && (
        <FormPanel onClose={() => setStarting(false)} spec={{
          title: t('Start a pay run'), subtitle: t('One pay run per month'), saveLabel: t('Start'),
          intro: <p className="text-sm text-slate-600">{t('Everybody employed in the month is included. You can still change everything until the pay run is approved.')}</p>,
          sections: [{ title: t('Month'), fields: [{ name: 'month', label: t('Month'), type: 'month', required: true }] }],
          initial: { month: nextMonth(runs ?? []) },
          save: async (v) => { router.push(`/payroll/runs/${(await api.post(`${PAYROLL}runs/`, v)).data.id}`); },
        }} />
      )}
    </PayrollPage>
  );
}
