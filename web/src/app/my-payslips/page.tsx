'use client';

/** The signed-in person's own payslips, once they are paid. */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { DocumentTextIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  EmptyState, LoadingState, PageBody, PageHeader, TableCard, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t } from '@/lib/i18n';
import { parseLocalDate, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { PAYROLL, monthName } from '@/lib/payroll';

interface Mine { id: number; month: string; gross: string; net: string; currency: string; paid_on: string }

export default function MyPayslipsPage() {
  const [rows, setRows] = useState<Mine[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    api.get<Mine[]>(`${PAYROLL}my-payslips/`).then((r) => setRows(r.data), (err) => setError(apiErrorMessage(err, t('Your payslips could not be loaded.'))));
  }, []);

  return (
    <Layout>
      <PageBody>
        <PageHeader icon={DocumentTextIcon} title={t('My Payslips')} subtitle={t('Only you and those who prepare the payroll see them')} />
        {error && <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
        {!rows && !error && <LoadingState />}
        {rows && (
          <TableCard>
            {rows.length === 0 ? (
              <EmptyState icon={DocumentTextIcon} title={t('No payslips yet.')} text={t('A payslip appears here when the month is paid.')} />
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Month')}</th>
                    <th className={`${thClass} max-sm:hidden`}>{t('Paid on')}</th>
                    <th className={`${thClass} text-right max-sm:hidden`}>{t('Gross pay')}</th>
                    <th className={`${thClass} text-right`}>{t('Net pay')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {rows.map((r) => (
                    <tr key={r.id} className={trClass}>
                      <td className={tdClass}>
                        <Link href={`/my-payslips/${r.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{monthName(r.month)}</Link>
                      </td>
                      <td className={`${tdClass} max-sm:hidden`}>{r.paid_on ? showDate(parseLocalDate(r.paid_on)) : '—'}</td>
                      <td className={`${tdClass} whitespace-nowrap text-right max-sm:hidden`}>{formatMoney(r.gross, r.currency)}</td>
                      <td className={`${tdClass} whitespace-nowrap text-right font-semibold`}>{formatMoney(r.net, r.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </TableCard>
        )}
      </PageBody>
    </Layout>
  );
}
