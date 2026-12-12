'use client';

import { useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate } from '@/lib/dates';
import { format, subMonths } from 'date-fns';
import clsx from 'clsx';
import { ChartBarIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

interface RevenueDay {
  date: string;
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
}

export default function BillingReportsPage() {
  const [loading, setLoading] = useState(false);
  const [rows, setRows] = useState<RevenueDay[]>([]);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subMonths(new Date(), 1), 'yyyy-MM-dd'),
    end: format(new Date(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const generate = async () => {
    setLoading(true);
    try {
      const resp = await api.get('/api/v1/reports/revenue/', { params: { start: dates.start, end: dates.end } });
      setRows(resp.data.data ?? resp.data.results ?? resp.data);
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to generate report'), false);
    } finally {
      setLoading(false);
    }
  };

  const totals = rows.reduce((acc, r) => ({
    room: acc.room + Number(r.room_revenue),
    fb: acc.fb + Number(r.fb_revenue),
    other: acc.other + Number(r.other_revenue),
    total: acc.total + Number(r.total),
  }), { room: 0, fb: 0, other: 0, total: 0 });

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={ChartBarIcon}
          title="Revenue Reports"
          subtitle="Daily breakdown by revenue category"
          crumbs={[{ label: 'Billing', href: '/billing' }]}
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
              {loading ? 'Loading...' : 'Generate Report'}
            </button>
          </div>
        </div>

        {rows.length > 0 && (
          <StatGrid>
            <StatCard label="Room Revenue" value={`$${totals.room.toLocaleString()}`} tone="brand" />
            <StatCard label="F&B Revenue" value={`$${totals.fb.toLocaleString()}`} tone="amber" />
            <StatCard label="Other Revenue" value={`$${totals.other.toLocaleString()}`} />
            <StatCard label="Total Revenue" value={`$${totals.total.toLocaleString()}`} tone="violet" />
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Daily Breakdown</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {['Date', 'Room Revenue', 'F&B Revenue', 'Other', 'Total'].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'text-slate-600 font-medium')}>{format(parseLocalDate(r.date), 'MMM d, yyyy')}</td>
                    <td className={clsx(tdClass, 'text-blue-600')}>${Number(r.room_revenue).toLocaleString()}</td>
                    <td className={clsx(tdClass, 'text-amber-600')}>${Number(r.fb_revenue).toLocaleString()}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>${Number(r.other_revenue).toLocaleString()}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>${Number(r.total).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-slate-200 bg-slate-50/60">
                  <td className={clsx(tdClass, 'font-bold text-slate-700')}>Totals</td>
                  <td className={clsx(tdClass, 'font-bold text-blue-600')}>${totals.room.toLocaleString()}</td>
                  <td className={clsx(tdClass, 'font-bold text-amber-600')}>${totals.fb.toLocaleString()}</td>
                  <td className={clsx(tdClass, 'font-bold text-slate-700')}>${totals.other.toLocaleString()}</td>
                  <td className={clsx(tdClass, 'font-bold text-violet-700')}>${totals.total.toLocaleString()}</td>
                </tr>
              </tfoot>
            </table>
          </TableCard>
        )}

        {loading && rows.length === 0 && <LoadingState />}

        {rows.length === 0 && !loading && (
          <EmptyState icon={ChartBarIcon} title="Select a date range and click Generate Report" />
        )}

      </div>
    </Layout>
  );
}
