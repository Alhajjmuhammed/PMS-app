'use client';

import { useState } from 'react';
import { PencilSquareIcon, PlusIcon, SunIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  ConfirmDialog, EmptyState, FormSection, SlideOver, SlideOverActions, TableCard, btnPrimary, inputClass, labelClass,
  stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { showDate, toLocalDateString } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { Season, bySeasonRank, days, overlaps } from './shared';

const EMPTY = { name: '', start_date: '', end_date: '', priority: '0', is_active: true };

export default function Seasons({ seasons, onChange, onPrices, say }: {
  seasons: Season[]; onChange: () => Promise<void>; onPrices: (season: number) => void; say: (text: string, ok?: boolean) => void;
}) {
  const [editing, setEditing] = useState<Season | 'new' | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<Season | null>(null);
  const today = toLocalDateString();

  const open = (s: Season | 'new') => {
    setForm(s === 'new' ? EMPTY : { name: s.name, start_date: s.start_date, end_date: s.end_date, priority: String(s.priority), is_active: s.is_active });
    setError('');
    setEditing(s);
  };
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.end_date < form.start_date) { setError(t('The last day is before the first day.')); return; }
    setSaving(true);
    setError('');
    try {
      const body = { ...form, name: form.name.trim(), priority: form.priority || '0' };
      const { data } = editing === 'new' ? await api.post('/api/v1/rates/seasons/', body) : await api.patch(`/api/v1/rates/seasons/${(editing as Season).id}/`, body);
      setEditing(null);
      await onChange();
      say(t('Season saved'));
      if (editing === 'new') onPrices(data.id);   // a season does nothing until it has prices
    } catch (err) {
      setError(apiErrorMessage(err, t('The season was not saved.')));
    } finally {
      setSaving(false);
    }
  };
  const remove = async () => {
    if (!removing) return;
    setSaving(true);
    try {
      await api.delete(`/api/v1/rates/seasons/${removing.id}/`);
      await onChange();
      say(t('{name} deleted', { name: removing.name }));
    } catch (err) {
      say(apiErrorMessage(err, t('The season was not deleted.')), false);
    } finally {
      setSaving(false);
      setRemoving(null);
    }
  };

  /** Which season counts on the days it shares with others. */
  const shared = (s: Season) => overlaps(s, seasons).map((x) => {
    const wins = bySeasonRank(s, x) < 0;
    return <p key={x.id} className="text-xs text-slate-500">{wins ? t('On shared days it counts before {name}.', { name: x.name }) : t('On shared days {name} counts first.', { name: x.name })}</p>;
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-sm text-slate-600">
          {t('A season gives room types other prices between two dates. Where seasons overlap, the one with the higher priority counts. With the same priority, the one that starts later counts.')}
        </p>
        <button type="button" onClick={() => open('new')} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('New season')}</button>
      </div>
      {seasons.length === 0 ? (
        <EmptyState icon={SunIcon} title={t('No seasons yet')} text={t('For example: high season from 15 June to 15 October.')} />
      ) : (
        <TableCard>
          <table className="w-full text-sm">
            <thead className={stackHead}><tr className={theadRowClass}>
              {[t('Season'), t('Days'), t('Priority'), t('Status')].map((h) => <th key={h} className={thClass}>{h}</th>)}
              <th className={`${thClass} !text-right`}>{t('Actions')}</th>
            </tr></thead>
            <tbody className={tbodyClass}>
              {seasons.map((s) => (
                <tr key={s.id} className={`${trClass} ${stackRow}`}>
                  <td className={`${tdClass} ${stackCell}`}><p className="font-semibold text-slate-800">{s.name}</p>{shared(s)}</td>
                  <td className={`${tdClass} ${stackCell} text-slate-600`}>{days(s.start_date, s.end_date, showDate)}</td>
                  <td className={`${tdClass} ${stackCell} text-slate-600`}><span className="sm:hidden">{t('Priority')}: </span>{s.priority}</td>
                  <td className={`${tdClass} ${stackCell}`}>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${!s.is_active || s.end_date < today ? 'bg-slate-100 text-slate-600' : s.start_date <= today ? 'bg-emerald-100 text-emerald-700' : 'bg-brand-100 text-brand-700'}`}>
                      {!s.is_active ? t('Off') : s.end_date < today ? t('Over') : s.start_date <= today ? t('Now') : t('To come')}
                    </span>
                  </td>
                  <td className={`${tdClass} ${stackCell}`}>
                    <div className="flex items-center gap-1 sm:justify-end">
                      <button type="button" onClick={() => onPrices(s.id)} className="mr-1 text-sm font-semibold text-brand-700 hover:underline">{t('Prices')}</button>
                      <button type="button" title={t('Edit')} onClick={() => open(s)} className="rounded-lg p-1.5 text-emerald-600 hover:bg-emerald-50"><PencilSquareIcon className="h-4 w-4" /></button>
                      <button type="button" title={t('Delete')} onClick={() => setRemoving(s)} className="rounded-lg p-1.5 text-red-500 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableCard>
      )}
      <p className="text-sm text-slate-500">{t('Bookings already made keep their price when a season is added, changed or deleted.')}</p>

      <SlideOver open={!!editing} onClose={() => setEditing(null)} icon={SunIcon} title={editing === 'new' ? t('New season') : t('Edit season')}
        onSubmit={save} footer={<SlideOverActions onCancel={() => setEditing(null)} saving={saving} saveLabel={t('Save season')} />}>
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
        <FormSection title={t('Season')}>
          <div>
            <label className={labelClass} htmlFor="season-name">{t('Name *')}</label>
            <input id="season-name" required maxLength={100} value={form.name} placeholder={t('e.g. High season')} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className={labelClass} htmlFor="season-start">{t('First night *')}</label>
              <input id="season-start" type="date" required value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="season-end">{t('Last night *')}</label>
              <input id="season-end" type="date" required min={form.start_date || undefined} value={form.end_date} onChange={(e) => setForm({ ...form, end_date: e.target.value })} className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass} htmlFor="season-priority">{t('Priority')}</label>
            <input id="season-priority" type="number" min={0} max={1000} step={1} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} className={inputClass} />
            <p className="mt-1 text-xs text-slate-500">{t('Only needed when seasons overlap: give Christmas a higher number than the high season around it.')}</p>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />{t('Switched on')}
          </label>
        </FormSection>
      </SlideOver>
      <ConfirmDialog open={!!removing} busy={saving} title={t('Delete season')}
        message={tNodes('Delete {name} and its prices? Bookings already made keep their price.', { name: <strong>{removing?.name}</strong> })}
        onConfirm={remove} onCancel={() => setRemoving(null)} />
    </div>
  );
}
