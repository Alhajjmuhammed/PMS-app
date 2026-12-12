'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate } from '@/lib/dates';
import { format, subDays } from 'date-fns';
import clsx from 'clsx';
import { BuildingOfficeIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

interface OccRow { date: string; occupancy: number; adr: number; revpar: number; rooms_sold: number; }
interface OccAverages { occupancy: number; adr: number; revpar: number; }

export default function OccupancyReportPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [hasGenerated, setHasGenerated] = useState(false);
  const [rows, setRows] = useState<OccRow[]>([]);
  const [averages, setAverages] = useState<OccAverages | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subDays(new Date(), 30), 'yyyy-MM-dd'),
    end: format(new Date(), 'yyyy-MM-dd'),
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
      showToast(apiErrorMessage(err, 'Failed to generate occupancy report'), false);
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
          title="Occupancy Report"
          subtitle="Room occupancy, ADR and RevPAR trends"
          crumbs={[{ label: 'Reports', href: '/reports' }]}
          actions={
            <button onClick={() => router.push('/reports')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> Back
            </button>
          }
        />

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="flex flex-wrap gap-3 items-end">
            <div>
              <label className={labelClass}>From</label>
              <input type="date" value={dates.start}
                onChange={e => setDates(d => ({ ...d, start: e.target.value }))}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>To</label>
              <input type="date" value={dates.end}
                onChange={e => setDates(d => ({ ...d, end: e.target.value }))}
                className={inputClass} />
            </div>
            <button onClick={generate} disabled={loading} className={btnPrimary}>
              {loading ? 'Loading…' : 'Generate Report'}
            </button>
          </div>
        </div>

        {rows.length > 0 && averages && (
          <StatGrid cols={3}>
            <StatCard label="Avg Occupancy" value={`${Number(averages.occupancy).toFixed(1)}%`} tone="brand" />
            <StatCard label="Avg ADR" value={`$${Number(averages.adr).toLocaleString()}`} tone="violet" />
            <StatCard label="Avg RevPAR" value={`$${Number(averages.revpar).toLocaleString()}`} tone="green" />
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Daily Trend</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {['Date', 'Rooms Sold', 'Occupancy %', 'ADR', 'RevPAR'].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'font-medium text-slate-700')}>{format(parseLocalDate(r.date), 'MMM d, yyyy')}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>{r.rooms_sold}</td>
                    <td className={tdClass}>
                      <span className={clsx('font-semibold', Number(r.occupancy) >= 80 ? 'text-emerald-600' : Number(r.occupancy) >= 50 ? 'text-amber-600' : 'text-red-500')}>
                        {Number(r.occupancy).toFixed(1)}%
                      </span>
                    </td>
                    <td className={clsx(tdClass, 'text-violet-600')}>${Number(r.adr).toLocaleString()}</td>
                    <td className={clsx(tdClass, 'text-emerald-600')}>${Number(r.revpar).toLocaleString()}</td>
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
              title={hasGenerated ? 'No occupancy data for this period' : 'Select a date range and click Generate Report'}
            />
          </TableCard>
        )}

      </div>
    </Layout>
  );
}
