'use client';

/** Single days: an own price, or closed for sale. */
import { useCallback, useEffect, useState } from 'react';
import clsx from 'clsx';
import { CalendarIcon, PlusIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  ConfirmDialog, EmptyState, FormSection, LoadingState, SlideOver, SlideOverActions, TableCard, btnPrimary, inputClass, labelClass,
  stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { showDate, toLocalDateString } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { DateRate, DayGroup, Plan, RoomType, WEEKDAYS, days, groupDays, money, weekdayName } from './shared';

const RANGE = '/api/v1/rates/date-rates/range/';
const EMPTY = { types: [] as number[], plan: '', from: '', to: '', weekdays: [] as number[], what: 'price' as 'price' | 'closed', rate: '' };

export default function DayPrices({ plans, roomTypes, start, onStarted, currency, step, say }: {
  plans: Plan[]; roomTypes: RoomType[];
  /** A day clicked in the calendar: opens the form for it. */
  start: { type: number; day: string } | null; onStarted: () => void;
  currency: string; step: string; say: (text: string, ok?: boolean) => void;
}) {
  const [list, setList] = useState<DateRate[] | null>(null);
  const [form, setForm] = useState<typeof EMPTY | null>(null);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<DayGroup | null>(null);
  const today = toLocalDateString();

  const load = useCallback(async () => {
    try {
      const { data } = await api.get('/api/v1/rates/date-rates/', { params: { start_date: today, page_size: 1000 } });
      setList(data.results ?? data);
    } catch (err) {
      setList((now) => now ?? []);
      say(apiErrorMessage(err, t('The days could not be loaded.')), false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [today]);
  useEffect(() => { load(); }, [load]);
  const open = (extra: Partial<typeof EMPTY> = {}) => { setForm({ ...EMPTY, types: roomTypes.length === 1 ? [roomTypes[0].id] : [], ...extra }); setError(''); };
  useEffect(() => {
    if (!start) return;
    open({ types: [start.type], from: start.day, to: start.day });
    onStarted();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start]);

  const toggle = (all: number[], x: number) => (all.includes(x) ? all.filter((y) => y !== x) : [...all, x]);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    if (!form.types.length) { setError(t('Choose at least one room type.')); return; }
    if (form.to < form.from) { setError(t('The last day is before the first day.')); return; }
    setSaving(true);
    setError('');
    try {
      const { data } = await api.post(RANGE, {
        room_types: form.types, rate_plan: form.plan ? Number(form.plan) : null, start_date: form.from, end_date: form.to, weekdays: form.weekdays,
        rate: form.what === 'price' ? form.rate : null, is_closed: form.what === 'closed',
      });
      if (!data.days) { setError(t('None of the chosen weekdays is between these dates.')); return; }
      setForm(null);
      say(form.what === 'closed' ? t('Closed for sale') : t('Price saved. It counts for new bookings.'));
      await load();
    } catch (err) {
      setError(apiErrorMessage(err, t('This was not saved.')));
    } finally {
      setSaving(false);
    }
  };
  const remove = async () => {
    if (!removing) return;
    setSaving(true);
    try {
      await api.post(RANGE, { room_types: [removing.room_type], rate_plan: removing.rate_plan, start_date: removing.from, end_date: removing.to, clear: true });
      say(t('The usual price counts again.'));
      await load();
    } catch (err) {
      say(apiErrorMessage(err, t('This was not saved.')), false);
    } finally {
      setSaving(false);
      setRemoving(null);
    }
  };
  const groups = groupDays(list ?? []);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-sm text-slate-600">{t('Give single days their own price, for example New Year, or close a room type for sale. This counts before every season and weekday price.')}</p>
        <button type="button" onClick={() => open()} disabled={!roomTypes.length} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('Set days')}</button>
      </div>
      {!list ? <LoadingState /> : groups.length === 0 ? (
        <EmptyState icon={CalendarIcon} title={t('No days with their own price')} text={t('From today on every day has its usual price and is open for sale.')} />
      ) : (
        <TableCard>
          <table className="w-full text-sm">
            <thead className={stackHead}><tr className={theadRowClass}>
              {[t('Room Type'), t('Days'), t('Price'), t('Rate plan')].map((h) => <th key={h} className={thClass}>{h}</th>)}
              <th className={`${thClass} !text-right`}>{t('Actions')}</th>
            </tr></thead>
            <tbody className={tbodyClass}>
              {groups.map((g) => (
                <tr key={g.key} className={`${trClass} ${stackRow}`}>
                  <td className={`${tdClass} ${stackCell} font-semibold text-slate-800`}>{g.room_type_name}</td>
                  <td className={`${tdClass} ${stackCell} text-slate-600`}>{days(g.from, g.to, showDate)}</td>
                  <td className={`${tdClass} ${stackCell}`}>
                    {g.rate !== null && <span className="font-semibold text-slate-800">{money(g.rate)}</span>}{' '}
                    {g.is_closed && <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-semibold text-red-700">{t('Closed for sale')}</span>}
                  </td>
                  <td className={`${tdClass} ${stackCell} text-xs text-slate-500`}>{g.rate_plan_name ?? t('All plans')}</td>
                  <td className={`${tdClass} ${stackCell} sm:text-right`}>
                    <button type="button" title={t('Back to the usual price')} onClick={() => setRemoving(g)} className="rounded-lg p-1.5 text-red-500 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableCard>
      )}

      <SlideOver open={!!form} onClose={() => setForm(null)} icon={CalendarIcon} title={t('Set days')} onSubmit={save}
        footer={<SlideOverActions onCancel={() => setForm(null)} saving={saving} saveLabel={t('Save days')} />}>
        {form && <>
          {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
          <FormSection title={t('Which days')}>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className={labelClass} htmlFor="days-from">{t('First night *')}</label>
                <input id="days-from" type="date" required min={today} value={form.from} className={inputClass}
                  onChange={(e) => setForm({ ...form, from: e.target.value, to: form.to < e.target.value ? e.target.value : form.to })} />
              </div>
              <div>
                <label className={labelClass} htmlFor="days-to">{t('Last night *')}</label>
                <input id="days-to" type="date" required min={form.from || today} value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })} className={inputClass} />
              </div>
            </div>
            {form.to > form.from && (
              <div>
                <p className={labelClass}>{t('Only on these weekdays (none = every day)')}</p>
                <div className="flex flex-wrap gap-1.5">
                  {WEEKDAYS.map((d, i) => (
                    <button key={d} type="button" aria-pressed={form.weekdays.includes(i)} onClick={() => setForm({ ...form, weekdays: toggle(form.weekdays, i) })}
                      className={clsx('rounded-full border px-3 py-1.5 text-xs font-semibold', form.weekdays.includes(i) ? 'border-brand-600 bg-brand-600 text-white' : 'border-slate-200 text-slate-600 hover:bg-slate-50')}>
                      {weekdayName(i)}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </FormSection>
          <FormSection title={t('Room types')}>
            <div className="space-y-1.5">
              {roomTypes.map((x) => (
                <label key={x.id} className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={form.types.includes(x.id)} onChange={() => setForm({ ...form, types: toggle(form.types, x.id) })} />{x.name}
                </label>
              ))}
            </div>
            {plans.length > 0 && (
              <div>
                <label className={labelClass} htmlFor="days-plan">{t('Rate plan')}</label>
                <select id="days-plan" value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })} className={inputClass}>
                  <option value="">{t('All plans')}</option>
                  {plans.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </select>
              </div>
            )}
          </FormSection>
          <FormSection title={t('What changes')}>
            <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
              <input type="radio" name="days-what" checked={form.what === 'price'} onChange={() => setForm({ ...form, what: 'price' })} />{t('These days have their own price')}
            </label>
            {form.what === 'price' && (
              <div>
                <label className={labelClass} htmlFor="days-rate">{t('One night before tax ({currency})', { currency })}</label>
                <input id="days-rate" type="number" required min={0} max={99999999} step={step} value={form.rate} onChange={(e) => setForm({ ...form, rate: e.target.value })} className={inputClass} />
                <p className="mt-1 text-xs text-slate-500">{t('For 1 or 2 guests. What the plan asks for more guests is added.')}</p>
              </div>
            )}
            <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
              <input type="radio" name="days-what" checked={form.what === 'closed'} onChange={() => setForm({ ...form, what: 'closed' })} />{t('Closed for sale: no new booking can include these nights')}
            </label>
            <p className="text-xs text-slate-500">{t('Replaces what was set for these days before. Bookings already made stay as they are.')}</p>
          </FormSection>
        </>}
      </SlideOver>
      <ConfirmDialog open={!!removing} busy={saving} title={t('Back to the usual price?')} confirmLabel={t('Yes')}
        message={tNodes('{days}: the season, weekday or all-year price counts again, and the days are open for sale.', { days: <strong>{removing && days(removing.from, removing.to, showDate)}</strong> })}
        onConfirm={remove} onCancel={() => setRemoving(null)} />
    </div>
  );
}
