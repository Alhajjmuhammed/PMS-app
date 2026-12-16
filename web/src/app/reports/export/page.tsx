'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { downloadCsv } from '@/lib/csv';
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
    description: msg('Every reservation with a stay in these dates, also when it began before or ends after them (CSV)'),
    endpoint: '/api/v1/reservations/',
    perm: 'reservations.view',
    // The server reads these two as "the stay touches [start, end]" (the calendar uses them too).
    params: (start, end) => ({ check_in_date__gte: start, check_out_date__lte: end }),
  },
];

const ICONS: Record<string, React.ReactNode> = {
  revenue:      <CurrencyDollarIcon className="w-5 h-5 text-violet-600" />,
  occupancy:    <BuildingOfficeIcon  className="w-5 h-5 text-blue-600" />,
  guests:       <UsersIcon           className="w-5 h-5 text-emerald-600" />,
  reservations: <CalendarDaysIcon    className="w-5 h-5 text-amber-700" />,
};

type Column = [header: string, value: (row: any) => unknown];

/** The rows of an answer and what each file shows of them: one value per column, no nested records. */
function tableOf(id: string, raw: any): { columns: Column[]; rows: any[] } {
  switch (id) {
    case 'revenue':
      return {
        columns: [
          [t('Date'), (r) => r.date], [t('Room Revenue'), (r) => r.room_revenue], [t('F&B Revenue'), (r) => r.fb_revenue],
          [t('Other Revenue'), (r) => r.other_revenue], [t('Total Revenue'), (r) => r.total],
        ],
        rows: raw.data,
      };
    case 'occupancy':
      return {
        columns: [
          [t('Date'), (r) => r.date], [t('Rooms Sold'), (r) => r.rooms_sold], [t('Occupancy %'), (r) => r.occupancy],
          ['ADR', (r) => r.adr], ['RevPAR', (r) => r.revpar],
        ],
        rows: raw.data,
      };
    case 'guests':
      return {
        columns: [[t('Category'), (r) => r[0]], [t('Name'), (r) => r[1]], [t('Total'), (r) => r[2]]],
        rows: [
          [t('Summary'), t('Total Guests'), raw.total_guests],
          [t('Summary'), t('New Guests'), raw.new_guests],
          [t('Summary'), t('Returning Guests'), raw.returning_guests],
          [t('Summary'), t('Total Reservations'), raw.total_reservations],
          [t('Summary'), t('Avg Stay Duration (nights)'), raw.avg_stay_duration],
          ...raw.top_nationalities.map((n: any) => [t('Nationality'), n.country || t('Unknown'), n.count]),
          ...raw.by_type.map((row: any) => [t('Guest Type'), tCode(row.type), row.count]),
        ],
      };
    default:
      return {
        columns: [
          [t('Confirmation #'), (r) => r.confirmation_number],
          [t('Booking code'), (r) => r.booking?.code],
          [t('Guest'), (r) => `${r.guest?.first_name ?? ''} ${r.guest?.last_name ?? ''}`.trim()],
          [t('Phone'), (r) => r.guest?.phone],
          [t('Email'), (r) => r.guest?.email],
          [t('Nationality'), (r) => r.guest?.nationality],
          [t('Room Type'), (r) => r.rooms?.map((x: any) => x.room_type_name).filter(Boolean).join(', ')],
          [t('Room #'), (r) => r.assigned_room_number ?? r.rooms?.map((x: any) => x.room_number).filter(Boolean).join(', ')],
          [t('Check-in'), (r) => r.check_in_date],
          [t('Check-out'), (r) => r.check_out_date],
          [t('Nights'), (r) => r.nights],
          [t('Adults'), (r) => r.adults],
          [t('Children'), (r) => r.children],
          [t('Status'), (r) => tCode(r.status)],
          [t('Booking Source'), (r) => r.channel_name || tCode(r.source)],
          [t('Reference'), (r) => r.external_id],
          [t('Total'), (r) => r.total_amount],
          [t('Special Requests'), (r) => r.special_requests],
          [t('Booked on'), (r) => format(hotelTime(r.created_at), 'yyyy-MM-dd HH:mm')],
        ],
        rows: raw.results ?? raw,
      };
  }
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
      const { columns, rows } = tableOf(item.id, resp.data);
      if (rows.length === 0) {
        showToast(t('Nothing to export for these dates'), false);
        return;
      }
      downloadCsv(`${item.id}-${dates.start}-${dates.end}.csv`, columns.map(([header]) => header),
        rows.map((row) => columns.map(([, value]) => value(row))));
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
