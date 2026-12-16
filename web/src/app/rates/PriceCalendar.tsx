'use client';

/** What a night costs on every day of a month, and which rule gave the price. */
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { CalendarDaysIcon, ChevronLeftIcon, ChevronRightIcon } from '@heroicons/react/24/outline';
import { EmptyState, btnSecondary, inputClass, labelClass } from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { monthLabel, parseLocalDate, showDate, toLocalDateString } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { CalendarDay, Plan, RoomType, WEEKDAYS, money, ruleChange, ruleText, weekdayName } from './shared';

const TONE: Record<string, string> = {
  DATE: 'bg-violet-500', WEEKDAY: 'bg-sky-500', SEASON: 'bg-amber-500', PLAN: 'bg-emerald-500', BASE: 'bg-slate-400',
};

export default function PriceCalendar({ roomTypes, plans, onDay }: {
  roomTypes: RoomType[]; plans: Plan[];
  /** Change the price of this day (people who may). */
  onDay?: (roomType: number, day: string) => void;
}) {
  const today = toLocalDateString();
  const [month, setMonth] = useState(() => { const d = parseLocalDate(today); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [roomType, setRoomType] = useState(String((roomTypes.find((x) => Number(x.base_rate) > 0) ?? roomTypes[0])?.id ?? ''));
  const [plan, setPlan] = useState('');
  const [adults, setAdults] = useState('2');
  const [minors, setMinors] = useState('0');
  const [list, setList] = useState<CalendarDay[] | null>(null);
  const [error, setError] = useState('');

  const first = toLocalDateString(month);
  const last = toLocalDateString(new Date(month.getFullYear(), month.getMonth() + 1, 0));
  const ok = !!roomType && Number(adults) >= 1 && minors !== '';
  useEffect(() => {
    if (!ok) return;
    let here = true;
    setError('');
    api.get('/api/v1/rates/calendar/', {
      params: { room_type: roomType, start_date: first, end_date: last, adults, children: minors, ...(plan ? { rate_plan: plan } : {}) },
    }).then((r) => { if (here) setList(r.data.days); })
      .catch((err) => { if (here) { setList(null); setError(apiErrorMessage(err, t('The prices could not be loaded.'))); } });
    return () => { here = false; };
  }, [ok, roomType, plan, adults, minors, first, last]);

  const go = (n: number) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + n, 1));
  if (!roomTypes.length) return <EmptyState icon={CalendarDaysIcon} title={t('The hotel has no room types yet')} text={t('Make room types on the Rooms page first.')} />;

  const body = (day: CalendarDay) => (
    <>
      <span className={clsx('block text-sm font-semibold', day.closed ? 'text-slate-400 line-through' : 'text-slate-800')}>{day.rate === null ? t('No price') : money(day.rate)}</span>
      {day.closed && <span className="block text-xs font-semibold text-red-600">{t('Closed for sale')}</span>}
      {day.source && (
        <span className="flex items-baseline gap-1.5 text-xs text-slate-500">
          <span className={clsx('h-2 w-2 shrink-0 rounded-full', TONE[day.source])} aria-hidden />
          <span className="min-w-0 break-words">{ruleText(day)}</span>
        </span>
      )}
      {day.rules.map((rule) => <span key={rule.name} className="block text-xs text-slate-500">{ruleChange(rule)}</span>)}
    </>
  );
  const lead = list?.length ? (parseLocalDate(list[0].date).getDay() + 6) % 7 : 0;
  const used = Array.from(new Set((list ?? []).map((d) => d.plan).filter(Boolean))) as string[];

  return (
    <div className="space-y-4">
      <div data-filter className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm lg:grid-cols-4">
        <div className="max-lg:col-span-2">
          <label className={labelClass} htmlFor="cal-type">{t('Room Type')}</label>
          <select id="cal-type" value={roomType} onChange={(e) => setRoomType(e.target.value)} className={inputClass}>
            {roomTypes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
        <div className="max-lg:col-span-2">
          <label className={labelClass} htmlFor="cal-plan">{t('Rate plan')}</label>
          <select id="cal-plan" value={plan} onChange={(e) => setPlan(e.target.value)} className={inputClass}>
            <option value="">{t('The one a new booking gets')}</option>
            {plans.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
        <div>
          <label className={labelClass} htmlFor="cal-adults">{t('Adults')}</label>
          <input id="cal-adults" type="number" min={1} max={50} value={adults} onChange={(e) => setAdults(e.target.value)} className={inputClass} />
        </div>
        <div>
          <label className={labelClass} htmlFor="cal-children">{t('Children')}</label>
          <input id="cal-children" type="number" min={0} max={50} value={minors} onChange={(e) => setMinors(e.target.value)} className={inputClass} />
        </div>
      </div>

      <div className="flex items-center justify-between gap-3">
        <button type="button" onClick={() => go(-1)} aria-label={t('Previous month')} className={btnSecondary}><ChevronLeftIcon className="h-4 w-4" /></button>
        <div className="text-center">
          <h2 className="font-semibold text-slate-800">{monthLabel(month)}</h2>
          <p className="text-xs text-slate-500">{used.length === 1 ? t('One night before tax · plan {plan}', { plan: used[0] }) : t('One night before tax')}</p>
        </div>
        <button type="button" onClick={() => go(1)} aria-label={t('Next month')} className={btnSecondary}><ChevronRightIcon className="h-4 w-4" /></button>
      </div>
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}

      {list && (
        <div className="rounded-2xl border border-slate-100 bg-white shadow-sm">
          <div className="hidden grid-cols-7 border-b border-slate-100 bg-slate-50/60 md:grid">
            {WEEKDAYS.map((d, i) => <div key={d} className="px-3 py-2 text-xs font-semibold uppercase text-slate-500">{weekdayName(i)}</div>)}
          </div>
          <ul className="md:grid md:grid-cols-7">
            {Array.from({ length: lead }).map((_, i) => <li key={`lead-${i}`} className="hidden border-b border-r border-slate-100 bg-slate-50/40 md:block" />)}
            {list.map((day) => {
              const name = showDate(parseLocalDate(day.date));
              const content = (
                <>
                  <span className={clsx('text-xs max-md:w-24 max-md:shrink-0 max-md:pt-0.5 md:mb-1 md:block', day.date === today ? 'font-bold text-brand-700' : 'text-slate-500')}>
                    <span className="md:hidden">{`${weekdayName((parseLocalDate(day.date).getDay() + 6) % 7)} `}</span>{parseLocalDate(day.date).getDate()}
                    {day.date === today && ` · ${t('Today')}`}
                  </span>
                  <span className="block min-w-0 flex-1 md:w-full md:flex-none">{body(day)}</span>
                </>
              );
              const box = 'flex w-full gap-3 px-4 py-2.5 text-left md:flex-col md:justify-start md:gap-0 md:h-full md:min-h-[6rem] md:px-3 md:py-2';
              return (
                <li key={day.date} className={clsx('border-b border-slate-100 md:border-r', day.date < today && clsx('opacity-60', last >= today && 'max-md:hidden'))}>
                  {onDay && day.date >= today
                    ? <button type="button" title={t('Change the price of {day}', { day: name })} onClick={() => onDay(Number(roomType), day.date)} className={clsx(box, 'hover:bg-brand-50')}>{content}</button>
                    : <div className={box}>{content}</div>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <div className="space-y-1 text-sm text-slate-500">
        <p>{t('The first of these that is set counts: the price of the day, of the season, the all-year price of the plan, the price of the room type. A season and the all-year price can have their own weekday prices.')}</p>
        <p>{t('These are the prices for new bookings. Bookings already made keep their price.')}</p>
      </div>
    </div>
  );
}
