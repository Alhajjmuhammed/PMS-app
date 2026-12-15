'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { format, subDays } from 'date-fns';
import { UsersIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState, Toast, btnPrimary, btnSecondary,
  labelClass, inputClass,
} from '@/components/ui';
import { hotelTime } from '@/lib/dates';
import { t, tCode } from '@/lib/i18n';

interface GuestData {
  total_guests: number;
  new_guests: number;
  returning_guests: number;
  avg_stay_duration: number;
  total_reservations: number;
  top_nationalities: { country: string; count: number }[];
  by_type: { type: string; count: number }[];
}

export default function GuestReportsPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [hasGenerated, setHasGenerated] = useState(false);
  const [data, setData] = useState<GuestData | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start_date: format(subDays(hotelTime(), 30), 'yyyy-MM-dd'),
    end_date: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const generate = async () => {
    setLoading(true);
    try {
      const resp = await api.get('/api/v1/reports/guests/', {
        params: dates,
      });
      setData(resp.data);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to generate guest report')), false);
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
          icon={UsersIcon}
          title={t('Guest Report')}
          subtitle={t('Guest analytics and stay patterns')}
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
              <input type="date" value={dates.start_date}
                onChange={e => setDates(d => ({ ...d, start_date: e.target.value }))}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('To')}</label>
              <input type="date" value={dates.end_date}
                onChange={e => setDates(d => ({ ...d, end_date: e.target.value }))}
                className={inputClass} />
            </div>
            <button onClick={generate} disabled={loading} className={btnPrimary}>
              {loading ? t('Loading…') : t('Generate Report')}
            </button>
          </div>
        </div>

        {data && (
          <>
            <StatGrid cols={5}>
              <StatCard label={t('Total Guests')} value={data.total_guests} />
              <StatCard label={t('New Guests')} value={data.new_guests} tone="green" />
              <StatCard label={t('Returning')} value={data.returning_guests} tone="brand" />
              <StatCard label={t('Reservations')} value={data.total_reservations} tone="violet" />
              <StatCard label={t('Avg Stay (nights)')} value={Number(data.avg_stay_duration).toFixed(1)} tone="amber" />
            </StatGrid>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">

              {data.top_nationalities.length > 0 && (
                <TableCard>
                  <div className="px-5 py-4 border-b border-slate-100">
                    <h2 className="font-semibold text-slate-800">{t('Top Nationalities')}</h2>
                  </div>
                  <div className="divide-y divide-slate-50">
                    {data.top_nationalities.map((n, i) => (
                      <div key={i} className="flex items-center justify-between px-5 py-3 hover:bg-slate-50/50 transition-colors">
                        <span className="text-sm text-slate-700">{n.country || t('Unknown')}</span>
                        <span className="text-xs font-semibold text-slate-500 bg-slate-100 px-2.5 py-0.5 rounded-full">{n.count}</span>
                      </div>
                    ))}
                  </div>
                </TableCard>
              )}

              {data.by_type.length > 0 && (
                <TableCard>
                  <div className="px-5 py-4 border-b border-slate-100">
                    <h2 className="font-semibold text-slate-800">{t('By Guest Type')}</h2>
                  </div>
                  <div className="divide-y divide-slate-50">
                    {data.by_type.map((row, i) => (
                      <div key={i} className="flex items-center justify-between px-5 py-3 hover:bg-slate-50/50 transition-colors">
                        <span className="text-sm text-slate-700">{tCode(row.type)}</span>
                        <span className="text-xs font-semibold text-slate-500 bg-slate-100 px-2.5 py-0.5 rounded-full">{row.count}</span>
                      </div>
                    ))}
                  </div>
                </TableCard>
              )}

            </div>
          </>
        )}

        {loading && !data && <LoadingState />}

        {!loading && !data && (
          <TableCard>
            <EmptyState
              icon={UsersIcon}
              title={hasGenerated ? t('No guest data for this period') : t('Select a date range and click Generate Report')}
            />
          </TableCard>
        )}

      </div>
    </Layout>
  );
}
