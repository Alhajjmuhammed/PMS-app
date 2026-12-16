'use client';

import { useState } from 'react';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, hotelTime, showDate } from '@/lib/dates';
import { format, subMonths } from 'date-fns';
import clsx from 'clsx';
import { ChartBarIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { RestaurantCard, RestaurantFigures, receivedNote } from '@/components/billing/RestaurantFigures';
import TaxList from '@/components/billing/TaxList';
import { t } from '@/lib/i18n';

interface RevenueDay {
  date: string;
  room_revenue: number;
  fb_revenue: number;
  other_revenue: number;
  total: number;
  money_received: number;
}

export default function BillingReportsPage() {
  const [loading, setLoading] = useState(false);
  const [rows, setRows] = useState<RevenueDay[]>([]);
  const [restaurant, setRestaurant] = useState<RestaurantFigures>({});
  /** The dates of the report on the screen. */
  const [shown, setShown] = useState<{ start: string; end: string } | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subMonths(hotelTime(), 1), 'yyyy-MM-dd'),
    end: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const generate = async () => {
    setLoading(true);
    try {
      const resp = await api.get('/api/v1/reports/revenue/', { params: { start: dates.start, end: dates.end } });
      setShown(dates);
      setRestaurant(resp.data.totals ?? {});
      setRows(resp.data.data ?? resp.data.results ?? resp.data);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to generate report')), false);
    } finally {
      setLoading(false);
    }
  };

  const totals = rows.reduce((acc, r) => ({
    room: acc.room + Number(r.room_revenue),
    fb: acc.fb + Number(r.fb_revenue),
    other: acc.other + Number(r.other_revenue),
    total: acc.total + Number(r.total),
    money_received: acc.money_received + Number(r.money_received),
  }), { room: 0, fb: 0, other: 0, total: 0, money_received: 0 });

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={ChartBarIcon}
          title={t('Revenue Reports')}
          subtitle={t('Daily breakdown by revenue category')}
          crumbs={[{ label: t('Billing'), href: '/billing' }]}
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
              {loading ? t('Loading...') : t('Generate Report')}
            </button>
          </div>
        </div>

        {rows.length > 0 && (
          <StatGrid>
            <StatCard label={t('Room Revenue')} value={formatMoney(totals.room)} tone="brand" />
            <StatCard label={t('F&B Revenue')} value={formatMoney(totals.fb)} tone="amber" />
            <StatCard label={t('Other Revenue')} value={formatMoney(totals.other)} />
            <StatCard label={t('Total Revenue')} value={formatMoney(totals.total)} tone="violet" />
            <RestaurantCard figures={restaurant} />
          </StatGrid>
        )}

        {rows.length > 0 && (
          <TableCard>
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">{t('Daily Breakdown')}</h2>
            </div>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {[t('Date'), t('Room Revenue'), t('F&B Revenue'), t('Other'), t('Total Revenue'), t('Money received')].map(h => (
                    <th key={h} className={thClass}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rows.map((r, i) => (
                  <tr key={i} className={trClass}>
                    <td className={clsx(tdClass, 'text-slate-600 font-medium')}>{showDate(parseLocalDate(r.date))}</td>
                    <td className={clsx(tdClass, 'text-blue-600')}>{formatMoney(r.room_revenue)}</td>
                    <td className={clsx(tdClass, 'text-amber-700')}>{formatMoney(r.fb_revenue)}</td>
                    <td className={clsx(tdClass, 'text-slate-600')}>{formatMoney(r.other_revenue)}</td>
                    <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(r.total)}</td>
                    <td className={clsx(tdClass, 'text-emerald-700')}>{formatMoney(r.money_received)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-slate-200 bg-slate-50/60">
                  <td className={clsx(tdClass, 'font-bold text-slate-700')}>{t('Totals')}</td>
                  <td className={clsx(tdClass, 'font-bold text-blue-600')}>{formatMoney(totals.room)}</td>
                  <td className={clsx(tdClass, 'font-bold text-amber-700')}>{formatMoney(totals.fb)}</td>
                  <td className={clsx(tdClass, 'font-bold text-slate-700')}>{formatMoney(totals.other)}</td>
                  <td className={clsx(tdClass, 'font-bold text-violet-700')}>{formatMoney(totals.total)}</td>
                  <td className={clsx(tdClass, 'font-bold text-emerald-700')}>{formatMoney(totals.money_received)}</td>
                </tr>
              </tfoot>
            </table>
            {receivedNote(restaurant) && <p className="px-5 py-3 text-xs text-slate-500">{t('Money received')}: {receivedNote(restaurant)}</p>}
          </TableCard>
        )}

        {shown && <TaxList start={shown.start} end={shown.end} />}

        {loading && rows.length === 0 && <LoadingState />}

        {rows.length === 0 && !loading && (
          <EmptyState icon={ChartBarIcon} title={t('Select a date range and click Generate Report')} />
        )}

      </div>
    </Layout>
  );
}
