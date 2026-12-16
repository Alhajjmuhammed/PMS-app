'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { moneyOrDash, numberOrDash } from '@/lib/format';
import { useAuth } from '@/contexts/AuthContext';
import { parseLocalDate, hotelTime, showDate } from '@/lib/dates';
import { format, subDays } from 'date-fns';
import clsx from 'clsx';
import { BuildingOfficeIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { t } from '@/lib/i18n';

// adr / revpar are null for users without reports.financial (the server withholds them).
interface OccRow { date: string; occupancy: number | null; adr: number | null; revpar: number | null; rooms_sold: number | null; }
interface OccAverages { occupancy: number | null; adr: number | null; revpar: number | null; }

export default function OccupancyReportPage() {
  const router = useRouter();
  const financial = useAuth().can('reports.financial');
  const [loading, setLoading] = useState(false);
  const [hasGenerated, setHasGenerated] = useState(false);
  const [rows, setRows] = useState<OccRow[]>([]);
  const [averages, setAverages] = useState<OccAverages | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subDays(hotelTime(), 30), 'yyyy-MM-dd'),
    end: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const generate = async () => {
    setLoading(true);
    try {
      const resp = await api.get('/api/v1/reports/occupancy/', {
        params: { start: dates.start, end: dates.end },
      });
      setRows(resp.data.data ?? []);
      setAverages(resp.data.averages ?? null);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to generate occupancy report')), false);
    } finally {
      setLoading(false);
      setHasGenerated(true);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={BuildingOfficeIcon}
          title={t('Occupancy Report')}
          subtitle={financial ? t('Room occupancy, ADR and RevPAR trends') : t('Room occupancy trends')}
          crumbs={[{ label: t('Reports'), href: '/reports' }]}
          actions={
            <button onClick={() => router.push('/reports')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> {t('Back')}
            </button>
          }
        />

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className={labelClass}>{t('From')}</label>
              <input type="date" value={dates.start}
                onChange={e => setDates(d => ({ ...d, start: e.target.value }))}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('To')}</label>
              <input type="date" value={dates.end}
                onChange={e => setDates(d => ({ ...d, end: e.target.value }))}
                className={inputClass} />
            </div>
            <button onClick={generate} disabled={loading} className={btnPrimary}>
              {loading ? t('Loading…') : t('Generate Report')}
            </button>
          </div>
        </div>

        {rows.length > 0 && averages && (
          <StatGrid cols={financial ? 3 : 2}>
            <StatCard label={t('Avg Occupancy')} value={numberOrDash(averages.occupancy, 1, '%')} tone="brand" />
            {financial && <>
              <StatCard label={t('Avg ADR')} value={moneyOrDash(averages.adr)} tone="violet" />
              <StatCard label={t('Avg RevPAR')} value={moneyOrDash(averages.revpar)} tone="green" />
            </>}
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">{t('Daily Trend')}</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {[t('Date'), t('Rooms Sold'), t('Occupancy %'), ...(financial ? ['ADR', 'RevPAR'] : [])].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'font-medium text-slate-700')}>{showDate(parseLocalDate(r.date))}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>{r.rooms_sold ?? '—'}</td>
                    <td className={tdClass}>
                      <span className={clsx('font-semibold', Number(r.occupancy) >= 80 ? 'text-emerald-600' : Number(r.occupancy) >= 50 ? 'text-amber-700' : 'text-red-500')}>
                        {numberOrDash(r.occupancy, 1, '%')}
                      </span>
                    </td>
                    {financial && <>
                      <td className={clsx(tdClass, 'text-violet-600')}>{moneyOrDash(r.adr)}</td>
                      <td className={clsx(tdClass, 'text-emerald-600')}>{moneyOrDash(r.revpar)}</td>
                    </>}
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}

        {loading && rows.length === 0 && <LoadingState />}

        {!loading && rows.length === 0 && (
          <TableCard>
            <EmptyState
              icon={BuildingOfficeIcon}
              title={hasGenerated ? t('No occupancy data for this period') : t('Select a date range and click Generate Report')}
            />
          </TableCard>
        )}

      </div>
    </Layout>
  );
}
