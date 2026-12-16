'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import clsx from 'clsx';
import {
  CalendarDaysIcon, PlusIcon, ChevronLeftIcon, ChevronRightIcon, ListBulletIcon,
} from '@heroicons/react/24/outline';
import { PageHeader, Tabs, LoadingState, btnPrimary } from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { usePermissions } from '@/contexts/AuthContext';
import { canCreateReservation } from '@/lib/objectRules';
import { stayOverlaps, toLocalDateString, hotelTime, monthLabel } from '@/lib/dates';
import { format, startOfMonth, endOfMonth, eachDayOfInterval, isSameDay } from 'date-fns';
import { t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

export default function ReservationCalendarPage() {
  const router = useRouter();
  const [currentDate, setCurrentDate] = useState(hotelTime());
  const [reservations, setReservations] = useState<any[]>([]);
  /** Rooms kept for groups and not booked yet, by day. Only extra information: without it the calendar still works. */
  const [kept, setKept] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const { permissions } = usePermissions();
  /** Day ("YYYY-MM-DD") whose whole list is shown. */
  const [openDay, setOpenDay] = useState<string | null>(null);

  useEffect(() => {
    loadReservations();
  }, [currentDate]);

  const asking = useLatest();
  const loadReservations = async () => {
    const current = asking();
    try {
      setLoading(true);
      setError('');
      const start = format(startOfMonth(currentDate), 'yyyy-MM-dd');
      const end = format(endOfMonth(currentDate), 'yyyy-MM-dd');
      
      // Backend treats these two params as "stay overlaps [start, end]".
      const response = await api.get('/api/v1/reservations/', {
        params: { check_in_date__gte: start, check_out_date__lte: end }
      });
      if (!current()) return;
      const all: any[] = response.data.results || response.data || [];
      // Client-side fallback: keep only stays that touch this month, in case
      // the server ignores / interprets the filter differently.
      // A cancelled booking or a no-show takes no room: not in the calendar.
      setReservations(all.filter((r) => !['CANCELLED', 'NO_SHOW'].includes(r.status)
        && stayOverlaps(r.check_in_date, r.check_out_date, start, end)));
      const next = format(new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 1), 'yyyy-MM-dd');
      const days = await api.get('/api/v1/reservations/availability-calendar/', { params: { start_date: start, end_date: next } })
        .then((r) => Object.values(r.data.calendar ?? {}) as any[]).catch(() => []);
      if (!current()) return;
      setKept(Object.fromEntries(days.filter((d) => d.held_for_groups > 0).map((d) => [d.date, d.held_for_groups])));
    } catch (error) {
      if (!current()) return;
      setReservations([]);   // not those of another month
      setError(apiErrorMessage(error, t('Failed to load reservations.')));
    } finally {
      if (current()) setLoading(false);
    }
  };

  const monthStart = startOfMonth(currentDate);
  const monthEnd = endOfMonth(currentDate);
  const daysInMonth = eachDayOfInterval({ start: monthStart, end: monthEnd });

  const getReservationsForDay = (day: Date) => {
    // Compare local calendar dates as "YYYY-MM-DD" strings (new Date('YYYY-MM-DD')
    // is UTC midnight and shifts the stay by a day in some time zones).
    const dayStr = toLocalDateString(day);
    return reservations.filter(res => stayOverlaps(res.check_in_date, res.check_out_date, dayStr, dayStr));
  };

  const previousMonth = () => {
    setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() - 1, 1));
  };

  const nextMonth = () => {
    setCurrentDate(new Date(currentDate.getFullYear(), currentDate.getMonth() + 1, 1));
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={CalendarDaysIcon}
          title={t('Reservation Calendar')}
          subtitle={reservations.length === 1 ? t('{month}: 1 reservation', { month: monthLabel(currentDate) }) : t('{month}: {count} reservations', { month: monthLabel(currentDate), count: reservations.length })}
          crumbs={[{ label: t('Reservations'), href: '/reservations' }]}
          actions={canCreateReservation(permissions) ? (
            <button onClick={() => router.push('/reservations/new')} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> {t('New Reservation')}
            </button>
          ) : undefined}
        />

        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        <Tabs
          active="calendar"
          onChange={(k) => { if (k === 'list') router.push('/reservations'); }}
          tabs={[
            { key: 'list', label: t('List'), icon: ListBulletIcon },
            { key: 'calendar', label: t('Calendar'), icon: CalendarDaysIcon },
          ]}
        />

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex justify-between items-center flex-wrap gap-3">
            <h2 className="text-lg font-bold text-slate-800">
              {monthLabel(currentDate)}
            </h2>
            <div className="flex items-center gap-2">
              <button onClick={previousMonth} title={t('Previous month')}
                className="p-2 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 transition-colors">
                <ChevronLeftIcon className="w-4 h-4" />
              </button>
              <button onClick={() => setCurrentDate(hotelTime())}
                className="px-3 py-1.5 rounded-lg border border-slate-200 text-sm font-semibold text-slate-600 hover:bg-slate-100 transition-colors">
                {t('Today')}
              </button>
              <button onClick={nextMonth} title={t('Next month')}
                className="p-2 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 transition-colors">
                <ChevronRightIcon className="w-4 h-4" />
              </button>
            </div>
          </div>

          {loading ? (
            <LoadingState />
          ) : (
          <div className="p-5 overflow-x-auto">
            <div className="min-w-[640px]">
            {/* Calendar Header */}
            <div className="grid grid-cols-7 gap-2 mb-2">
              {[t('Sun'), t('Mon'), t('Tue'), t('Wed'), t('Thu'), t('Fri'), t('Sat')].map(day => (
                <div key={day} className="text-center text-xs font-semibold text-slate-500 uppercase tracking-wider py-2">
                  {day}
                </div>
              ))}
            </div>

            {/* Calendar Grid */}
            <div className="grid grid-cols-7 gap-2">
              {/* Empty cells for days before month starts */}
              {Array.from({ length: monthStart.getDay() }).map((_, idx) => (
                <div key={`empty-${idx}`} className="min-h-24 bg-slate-50 rounded-xl" />
              ))}

              {/* Days of the month */}
              {daysInMonth.map(day => {
                const dayReservations = getReservationsForDay(day);
                const isToday = isSameDay(day, hotelTime());

                return (
                  <div
                    key={day.toString()}
                    className={clsx('min-h-24 border rounded-xl p-2 transition-colors',
                      isToday ? 'border-brand-400 bg-brand-50' : 'border-slate-100 bg-white hover:bg-slate-50/50')}
                  >
                    <div className={clsx('text-sm font-semibold mb-1', isToday ? 'text-brand-700' : 'text-slate-700')}>
                      {format(day, 'd')}
                    </div>

                    <div className="space-y-1">
                      {kept[toLocalDateString(day)] > 0 && (
                        <button type="button" onClick={() => router.push('/reservations/groups')}
                          className="block w-full text-left text-xs bg-amber-100 text-amber-900 px-1.5 py-0.5 rounded-md hover:bg-amber-200">
                          {t('Kept for groups: {count}', { count: kept[toLocalDateString(day)] })}
                        </button>
                      )}
                      {(openDay === toLocalDateString(day) ? dayReservations : dayReservations.slice(0, 3)).map(res => (
                        <button type="button"
                          key={res.id}
                          onClick={() => router.push(`/reservations/${res.id}`)}
                          className="block w-full text-left text-xs bg-brand-100 text-brand-800 px-1.5 py-0.5 rounded-md hover:bg-brand-200 truncate"
                        >
                          {res.guest?.first_name} - {res.assigned_room_number ?? res.rooms?.[0]?.room_number ?? res.room?.number ?? '—'}
                        </button>
                      ))}
                      {dayReservations.length > 3 && (
                        <button type="button" className="text-xs text-slate-500 hover:text-brand-700"
                          onClick={() => setOpenDay(openDay === toLocalDateString(day) ? null : toLocalDateString(day))}>
                          {openDay === toLocalDateString(day) ? t('Show less') : t('+{count} more', { count: dayReservations.length - 3 })}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
            </div>
          </div>
          )}
        </div>
      </div>
    </Layout>
  );
}
