'use client';

/** Prices per room type of one plan, for one season or all year. */
import { useCallback, useEffect, useState } from 'react';
import { PencilSquareIcon, PlusIcon, TagIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  ConfirmDialog, EmptyState, FormSection, LoadingState, SlideOver, SlideOverActions, TableCard, btnPrimary, inputClass, labelClass,
  stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { showDate } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { Plan, RoomRate, RoomType, Season, WEEKDAYS, days, money, plain, weekdayName } from './shared';

type Field = 'single_rate' | 'double_rate' | 'extra_adult' | 'extra_child' | `${(typeof WEEKDAYS)[number]}_rate`;
const WEEK = WEEKDAYS.map((d) => `${d}_rate` as const);
const FIELDS: Field[] = ['single_rate', 'double_rate', 'extra_adult', 'extra_child', ...WEEK];
type Form = Record<Field, string>;
const EMPTY = Object.fromEntries(FIELDS.map((f) => [f, ''])) as Form;

export default function SeasonPrices({ plans, roomTypes, seasons, season, onSeason, onNewPlan, currency, step, say }: {
  plans: Plan[]; roomTypes: RoomType[]; seasons: Season[];
  /** '' = all year. */
  season: string; onSeason: (season: string) => void; onNewPlan: () => void;
  currency: string; step: string; say: (text: string, ok?: boolean) => void;
}) {
  const [plan, setPlan] = useState(String((plans.find((x) => x.is_active !== false && x.room_rates_count) ?? plans[0])?.id ?? ''));
  const [rates, setRates] = useState<RoomRate[] | null>(null);
  const [editing, setEditing] = useState<{ type: RoomType; row: RoomRate | null } | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [weekly, setWeekly] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<{ type: RoomType; row: RoomRate } | null>(null);

  const load = useCallback(async () => {
    if (!plan) return;
    try {
      const { data } = await api.get('/api/v1/rates/room-rates/', { params: { rate_plan: plan, page_size: 1000 } });
      setRates(data.results ?? data);
    } catch (err) {
      setRates((now) => now ?? []);
      say(apiErrorMessage(err, t('The prices could not be loaded.')), false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan]);
  useEffect(() => { setRates(null); load(); }, [load]);

  if (!plans.length) {
    return <EmptyState icon={TagIcon} title={t('Make a rate plan first')} text={t('Until then every night costs the price of the room type.')}
      action={<button type="button" onClick={onNewPlan} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('New Rate Plan')}</button>} />;
  }
  const chosen = seasons.find((s) => String(s.id) === season) ?? null;
  const rowOf = (type: RoomType, of: number | null) => rates?.find((r) => r.room_type === type.id && r.season === of) ?? null;

  const open = (type: RoomType, row: RoomRate | null) => {
    setForm(row ? Object.fromEntries(FIELDS.map((f) => [f, plain((row as any)[f])])) as Form : EMPTY);
    setWeekly(!!row && WEEK.some((f) => (row as any)[f] !== null));
    setError('');
    setEditing({ type, row });
  };
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSaving(true);
    setError('');
    const body = {
      rate_plan: Number(plan), room_type: editing.type.id, season: chosen?.id ?? null, is_active: true,
      single_rate: form.single_rate, double_rate: form.double_rate, extra_adult: form.extra_adult || '0', extra_child: form.extra_child || '0',
      ...Object.fromEntries(WEEK.map((f) => [f, weekly && form[f] !== '' ? form[f] : null])),
    };
    try {
      await (editing.row ? api.patch(`/api/v1/rates/room-rates/${editing.row.id}/`, body) : api.post('/api/v1/rates/room-rates/', body));
      setEditing(null);
      say(t('Price saved. It counts for new bookings.'));
      await load();
    } catch (err) {
      setError(apiErrorMessage(err, t('The price was not saved.')));
    } finally {
      setSaving(false);
    }
  };
  const remove = async () => {
    if (!removing) return;
    setSaving(true);
    try {
      await api.delete(`/api/v1/rates/room-rates/${removing.row.id}/`);
      say(t('Price deleted'));
      await load();
    } catch (err) {
      say(apiErrorMessage(err, t('The price was not deleted.')), false);
    } finally {
      setSaving(false);
      setRemoving(null);
    }
  };

  const amount = (f: Field, label: string, required = false, hint?: string) => (
    <div key={f}>
      <label className={labelClass} htmlFor={`rate-${f}`}>{label}</label>
      <input id={`rate-${f}`} type="number" min={0} max={99999999} step={step} required={required} value={form[f]} placeholder={hint}
        onChange={(e) => setForm({ ...form, [f]: e.target.value })} className={inputClass} />
    </div>
  );
  /** What counts while this room type has no own price here. */
  const instead = (type: RoomType) => {
    const all = chosen && rowOf(type, null);
    return all ? t('No own price: the all-year price counts ({amount}).', { amount: money(all.double_rate) })
      : Number(type.base_rate) > 0 ? t('No own price: the price of the room type counts ({amount}).', { amount: money(type.base_rate!) })
        : t('No price at all: this room type cannot be booked.');
  };

  return (
    <div className="space-y-4">
      <div data-filter className="grid gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:grid-cols-2">
        <div>
          <label className={labelClass} htmlFor="prices-plan">{t('Rate plan')}</label>
          <select id="prices-plan" value={plan} onChange={(e) => setPlan(e.target.value)} className={inputClass}>
            {plans.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </div>
        <div>
          <label className={labelClass} htmlFor="prices-season">{t('Season')}</label>
          <select id="prices-season" value={chosen ? season : ''} onChange={(e) => onSeason(e.target.value)} className={inputClass}>
            <option value="">{t('All year (outside the seasons)')}</option>
            {seasons.map((x) => <option key={x.id} value={x.id}>{x.name}{x.is_active ? '' : ` (${t('Off')})`}</option>)}
          </select>
          {chosen && <p className="mt-1 text-xs text-slate-500">{days(chosen.start_date, chosen.end_date, showDate)}</p>}
        </div>
      </div>
      {!rates ? <LoadingState /> : (
        <TableCard>
          <table className="w-full text-sm">
            <thead className={stackHead}><tr className={theadRowClass}>
              {[t('Room Type'), t('1 guest'), t('2 guests'), t('Extra guests'), t('Weekday prices')].map((h) => <th key={h} className={thClass}>{h}</th>)}
              <th className={`${thClass} !text-right`}>{t('Actions')}</th>
            </tr></thead>
            <tbody className={tbodyClass}>
              {roomTypes.map((type) => {
                const row = rowOf(type, chosen?.id ?? null);
                const week = row ? WEEK.flatMap((f, i) => (row[f] !== null ? [`${weekdayName(i)} ${money(row[f])}`] : [])) : [];
                return (
                  <tr key={type.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} font-semibold text-slate-800`}>{type.name}</td>
                    {row ? <>
                      <td className={`${tdClass} ${stackCell} text-slate-700`}><span className="sm:hidden">{t('1 guest')}: </span>{money(row.single_rate)}</td>
                      <td className={`${tdClass} ${stackCell} text-slate-700`}><span className="sm:hidden">{t('2 guests')}: </span>{money(row.double_rate)}</td>
                      <td className={`${tdClass} ${stackCell} text-xs text-slate-600`}>
                        {Number(row.extra_adult) > 0 && <p>{t('adult +{amount}', { amount: money(row.extra_adult) })}</p>}
                        {Number(row.extra_child) > 0 && <p>{t('child +{amount}', { amount: money(row.extra_child) })}</p>}
                        {!(Number(row.extra_adult) > 0) && !(Number(row.extra_child) > 0) && <span className="max-sm:hidden">—</span>}
                      </td>
                      <td className={`${tdClass} ${stackCell} text-xs text-slate-600`}>{week.length ? week.map((w) => <p key={w}>{w}</p>) : <span className="max-sm:hidden">—</span>}</td>
                    </> : <td colSpan={4} className={`${tdClass} ${stackCell} text-slate-500`}>{instead(type)}</td>}
                    <td className={`${tdClass} ${stackCell}`}>
                      <div className="flex gap-1 sm:justify-end">
                        {row ? <>
                          <button type="button" title={t('Edit')} onClick={() => open(type, row)} className="rounded-lg p-1.5 text-emerald-600 hover:bg-emerald-50"><PencilSquareIcon className="h-4 w-4" /></button>
                          <button type="button" title={t('Delete')} onClick={() => setRemoving({ type, row })} className="rounded-lg p-1.5 text-red-500 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                        </> : <button type="button" onClick={() => open(type, null)} className="text-sm font-semibold text-brand-700 hover:underline">{t('Set a price')}</button>}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </TableCard>
      )}
      <p className="text-sm text-slate-500">{t('Prices are for one night before tax. A change counts for new bookings; bookings already made keep their price.')}</p>

      <SlideOver open={!!editing} onClose={() => setEditing(null)} icon={TagIcon} title={editing?.type.name ?? ''}
        subtitle={`${plans.find((x) => String(x.id) === plan)?.name ?? ''} · ${chosen?.name ?? t('All year')}`}
        onSubmit={save} footer={<SlideOverActions onCancel={() => setEditing(null)} saving={saving} saveLabel={t('Save price')} />}>
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
        <FormSection title={t('One night before tax ({currency})', { currency })}>
          <div className="grid grid-cols-2 items-end gap-3">
            {amount('single_rate', t('1 guest *'), true)}
            {amount('double_rate', t('2 guests *'), true)}
            {amount('extra_adult', t('Each adult more'), false, '0')}
            {amount('extra_child', t('Each child'), false, '0')}
          </div>
        </FormSection>
        <label className="flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-700">
          <input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} />{t('Other prices on some weekdays')}
        </label>
        {weekly && (
          <FormSection title={t('Weekday prices')}>
            <div className="grid grid-cols-2 items-end gap-3">
              {WEEK.map((f, i) => amount(f, weekdayName(i, 'long'), false, t('as above')))}
            </div>
            <p className="text-xs text-slate-500">{t('A weekday price is for 1 or 2 guests alike. It is the night that starts on that day.')}</p>
          </FormSection>
        )}
      </SlideOver>
      <ConfirmDialog open={!!removing} busy={saving} title={t('Delete price')}
        message={tNodes('Delete this price of {name}? Bookings already made keep their price.', { name: <strong>{removing?.type.name}</strong> })}
        onConfirm={remove} onCancel={() => setRemoving(null)} />
    </div>
  );
}
