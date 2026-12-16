'use client';

/** Paid folios without a TRA receipt recorded, by the date of their last payment. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { ArrowLeftIcon, CheckCircleIcon, ReceiptPercentIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  EmptyState, LoadingState, PageBody, PageHeader, StatCard, StatGrid, TableCard, btnSecondary, inputClass, labelClass,
  tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { t, tCode } from '@/lib/i18n';

interface Row {
  id: number;
  folio_number: string;
  status: string;
  guest_name: string;
  room_number: string;
  invoice_number: string;
  total_payments: string;
  paid_on: string;
}
interface Missing { count: number; results: Row[]; start_date: string; end_date: string; total_paid: string }

const PAGE_SIZE = 50;

export default function MissingFiscalReceiptsPage() {
  // Empty until the server answers with the dates it used (this month, in the hotel's time).
  const [dates, setDates] = useState({ start_date: '', end_date: '' });
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Missing | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (range: typeof dates, wanted: number) => {
    setLoading(true);
    try {
      const resp = await api.get<Missing>('/api/v1/billing/fiscal-receipts/missing/', {
        params: { ...range, page: wanted, page_size: PAGE_SIZE },
      });
      setData(resp.data);
      setDates({ start_date: resp.data.start_date, end_date: resp.data.end_date });
      setPage(wanted);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to load the list')));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load({ start_date: '', end_date: '' }, 1); }, [load]);

  const pages = Math.max(1, Math.ceil((data?.count ?? 0) / PAGE_SIZE));

  return (
    <Layout>
      <PageBody>
        <PageHeader
          icon={ReceiptPercentIcon}
          title={t('Missing TRA Receipts')}
          subtitle={t('Fully paid folios with no TRA receipt recorded, by the date of the last payment')}
          crumbs={[{ label: t('Billing'), href: '/billing' }]}
          actions={<Link href="/billing" className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" />{' '}{t('Back')}</Link>}
        />

        <form data-filter onSubmit={(e) => { e.preventDefault(); load(dates, 1); }} className="flex flex-wrap items-end gap-3">
          {(['start_date', 'end_date'] as const).map((key) => (
            <div key={key}>
              <label htmlFor={key} className={labelClass}>{key === 'start_date' ? t('From') : t('To')}</label>
              <input id={key} type="date" required value={dates[key]} className={inputClass}
                onChange={(e) => setDates((d) => ({ ...d, [key]: e.target.value }))} />
            </div>
          ))}
          <button type="submit" className={btnSecondary}>{t('Show')}</button>
        </form>

        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {loading ? <LoadingState /> : data && !error && (
          <>
            <StatGrid cols={2}>
              <StatCard label={t('Folios')} value={data.count} tone={data.count ? 'amber' : 'green'} />
              <StatCard label={t('Amount paid')} value={formatMoney(data.total_paid)} />
            </StatGrid>
            {data.results.length === 0 ? (
              <EmptyState icon={CheckCircleIcon} title={t('Every folio paid in these dates has a TRA receipt recorded.')} />
            ) : (
              <TableCard>
                <table className="w-full text-sm">
                  <thead>
                    <tr className={theadRowClass}>
                      {[t('Paid on'), t('Folio #'), t('Invoice #'), t('Guest'), t('Room'), t('Status'), t('Paid')].map((h, i, all) => (
                        <th key={h} className={clsx(thClass, i === all.length - 1 && 'text-right')}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className={tbodyClass}>
                    {data.results.map((f) => (
                      <tr key={f.id} className={trClass}>
                        <td className={clsx(tdClass, 'text-slate-500')}>{f.paid_on}</td>
                        <td className={tdClass}>
                          <Link href={`/billing/${f.id}`} className="font-mono text-xs font-semibold text-brand-700 hover:underline">
                            {f.folio_number}
                          </Link>
                        </td>
                        <td className={clsx(tdClass, 'text-xs text-slate-500')}>{f.invoice_number || '—'}</td>
                        <td className={clsx(tdClass, 'font-medium text-slate-800')}>{f.guest_name}</td>
                        <td className={clsx(tdClass, 'text-slate-500')}>{f.room_number || '—'}</td>
                        <td className={clsx(tdClass, 'text-xs text-slate-500')}>{tCode(f.status)}</td>
                        <td className={clsx(tdClass, 'text-right font-semibold text-slate-800')}>{formatMoney(f.total_payments)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableCard>
            )}
            {pages > 1 && (
              <div className="flex items-center justify-end gap-3 text-sm text-slate-500">
                <button type="button" disabled={page <= 1} onClick={() => load(dates, page - 1)} className={btnSecondary}>{t('Previous')}</button>
                {t('Page {page} of {pages}', { page, pages })}
                <button type="button" disabled={page >= pages} onClick={() => load(dates, page + 1)} className={btnSecondary}>{t('Next')}</button>
              </div>
            )}
          </>
        )}
      </PageBody>
    </Layout>
  );
}
