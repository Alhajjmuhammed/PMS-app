'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { useAuth } from '@/contexts/AuthContext';
import { format, subDays } from 'date-fns';
import {
  ArrowDownTrayIcon,
  ArrowLeftIcon, CurrencyDollarIcon, BuildingOfficeIcon, UsersIcon,
  CalendarDaysIcon,
} from '@heroicons/react/24/outline';
import { PageHeader, Toast, btnPrimary, btnSecondary, labelClass, inputClass } from '@/components/ui';
import { hotelTime } from '@/lib/dates';
import { msg, t, tCode } from '@/lib/i18n';

interface ExportItem {
  id: string;
  title: string;
  description: string;
  endpoint: string;
  /** Permission the endpoint needs. */
  perm: string;
  params: (start: string, end: string) => Record<string, string>;
}

const EXPORTS: ExportItem[] = [
  {
    id: 'revenue',
    title: msg('Revenue Report'),
    description: msg('Daily revenue breakdown by category (CSV)'),
    endpoint: '/api/v1/reports/revenue/',
    perm: 'reports.financial',
    params: (start, end) => ({ start, end }),
  },
  {
    id: 'occupancy',
    title: msg('Occupancy Report'),
    description: msg('Daily occupancy, ADR and RevPAR (CSV)'),
    endpoint: '/api/v1/reports/occupancy/',
    perm: 'reports.view',
    params: (start, end) => ({ start, end }),
  },
  {
    id: 'guests',
    title: msg('Guest Analytics'),
    description: msg('Guest counts and nationality breakdown (CSV)'),
    endpoint: '/api/v1/reports/guests/',
    perm: 'reports.view',
    params: (start, end) => ({ start_date: start, end_date: end }),
  },
  {
    id: 'reservations',
    title: msg('Reservations'),
    description: msg('All reservations for this property (CSV)'),
    endpoint: '/api/v1/reservations/',
    perm: 'reservations.view',
    params: (start, end) => ({ start_date: start, end_date: end }),
  },
];

const ICONS: Record<string, React.ReactNode> = {
  revenue:      <CurrencyDollarIcon className="w-5 h-5 text-violet-600" />,
  occupancy:    <BuildingOfficeIcon  className="w-5 h-5 text-blue-600" />,
  guests:       <UsersIcon           className="w-5 h-5 text-emerald-600" />,
  reservations: <CalendarDaysIcon    className="w-5 h-5 text-amber-600" />,
};

function normaliseForCsv(raw: unknown, itemId: string): unknown[] {
  if (Array.isArray(raw)) return raw;
  if (Array.isArray((raw as any).data)) return (raw as any).data;
  if (Array.isArray((raw as any).results)) return (raw as any).results;
  // Guest report: flatten summary + nationalities + types into labelled rows
  if (itemId === 'guests' && (raw as any).top_nationalities) {
    const d = raw as any;
    return [
      { category: t('Summary'), label: t('Total Guests'),              value: d.total_guests },
      { category: t('Summary'), label: t('New Guests'),                value: d.new_guests },
      { category: t('Summary'), label: t('Returning Guests'),          value: d.returning_guests },
      { category: t('Summary'), label: t('Total Reservations'),        value: d.total_reservations },
      { category: t('Summary'), label: t('Avg Stay Duration (nights)'),value: d.avg_stay_duration },
      ...d.top_nationalities.map((n: any) => ({ category: t('Nationality'), label: n.country || t('Unknown'), value: n.count })),
      ...d.by_type.map((row: any) => ({ category: t('Guest Type'), label: tCode(row.type), value: row.count })),
    ];
  }
  return [raw as Record<string, unknown>];
}

function jsonToCsv(data: unknown): string {
  if (!Array.isArray(data) || data.length === 0) return '';
  const headers = Object.keys(data[0] as object);
  const rows = (data as Record<string, unknown>[]).map(row =>
    headers.map(h => JSON.stringify(row[h] ?? '')).join(',')
  );
  return [headers.join(','), ...rows].join('\n');
}

export default function ExportCenterPage() {
  const router = useRouter();
  const { can } = useAuth();
  const exports = EXPORTS.filter((e) => can(e.perm));
  const [loading, setLoading] = useState<string | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [dates, setDates] = useState({
    start: format(subDays(hotelTime(), 30), 'yyyy-MM-dd'),
    end: format(hotelTime(), 'yyyy-MM-dd'),
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const handleExport = async (item: ExportItem) => {
    setLoading(item.id);
    try {
      const resp = await api.get(item.endpoint, { params: item.params(dates.start, dates.end) });
      const raw = resp.data;
      // Normalise: extract array from known shapes (guest report gets flattened)
      const arr = normaliseForCsv(raw, item.id);
      const csv = jsonToCsv(arr);
      const blob = new Blob([csv], { type: 'text/csv' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${item.id}-${dates.start}-${dates.end}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      showToast(t('{title} exported', { title: t(item.title) }), true);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to export {title}', { title: t(item.title) })), false);
    } finally {
      setLoading(null);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={ArrowDownTrayIcon}
          title={t('Export Center')}
          subtitle={t('Download report data as CSV files')}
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
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {exports.length === 0 && <p className="text-sm text-slate-500">{t('You have no reports to export.')}</p>}
          {exports.map(item => (
            <div key={item.id} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 flex items-center gap-4">
              <div className="w-10 h-10 rounded-xl bg-slate-50 flex items-center justify-center flex-shrink-0">
                {ICONS[item.id]}
              </div>
              <div className="flex-1 min-w-0">
                <p className="font-semibold text-slate-800">{t(item.title)}</p>
                <p className="text-xs text-slate-400 mt-0.5">{t(item.description)}</p>
              </div>
              <button
                onClick={() => handleExport(item)}
                disabled={loading === item.id}
                className={`${btnPrimary} flex-shrink-0`}>
                <ArrowDownTrayIcon className="w-4 h-4" />
                {loading === item.id ? t('Exporting…') : t('Export')}
              </button>
            </div>
          ))}
        </div>

      </div>
    </Layout>
  );
}
