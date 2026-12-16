'use client';

import { useCallback, useEffect, useState } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { currencyChoices, rateUnit, usualSecondCurrency } from '@/lib/format';
import { ConfirmDialog, FormSection, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

interface Rate {
  id: number;
  second_currency: string;
  unit_currency: string;
  rate: string | null;
  text: string;
  set_by: string;
  set_at: string;
}
interface RatePage {
  currency: string;
  current: Rate | null;
  history: (Rate & { before: string })[];
}

/** The server's question before it saves a first rate or one far from the last. */
interface Question {
  code: 'confirm_rate';
  error: string;
  last: string | null;
  usual?: string | null;
  new: string;
  examples: { owed: string; paid: string }[];
}

const shown = (text: string) => (text === 'off' ? t('Own currency only') : text);

/** The second currency the hotel takes payments in, with a rate typed by the hotel. Off until it is set. */
export default function ExchangeRate({ propertyId, canManage }: { propertyId: number; canManage: boolean }) {
  const [page, setPage] = useState<RatePage | null>(null);
  const [form, setForm] = useState<{ second: string; unit: string; rate: string } | null>(null);
  const [confirm, setConfirm] = useState<null | 'off' | Question>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [showAll, setShowAll] = useState(false);
  const url = `/api/v1/properties/${propertyId}/exchange-rate/`;

  const load = useCallback(() => {
    setError('');
    api.get(url).then((r) => setPage(r.data)).catch((err) => setError(apiErrorMessage(err, t('Failed to load the exchange rate'))));
  }, [url]);
  useEffect(load, [load]);

  const own = page?.currency ?? '';
  const current = page?.current ?? null;

  const unitFor = (second: string) => rateUnit(own, second);
  const edit = () => {
    const second = current?.second_currency ?? usualSecondCurrency(own);
    setForm({ second, unit: current?.unit_currency ?? unitFor(second), rate: current?.rate ? String(Number(current.rate)) : '' });
    setError('');
  };

  const post = async (body: Record<string, unknown>) => {
    setSaving(true);
    setError('');
    setConfirm(null);
    try {
      setPage((await api.post(url, body)).data);
      setForm(null);
    } catch (err: any) {
      const data = err?.response?.data;
      // a forgotten zero or a rate typed upside down costs real money
      if (data?.code === 'confirm_rate') setConfirm(data);
      else setError(apiErrorMessage(err, t('Failed to save the exchange rate')));
    } finally {
      setSaving(false);
    }
  };
  const save = (confirmed?: boolean) => form && post({
    second_currency: form.second, unit_currency: form.unit, rate: form.rate, ...(confirmed && { confirm: true }),
  });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    save();
  };

  const question = confirm && confirm !== 'off' ? confirm : null;
  const other = form ? (form.unit === own ? form.second : own) : '';
  const newText = form ? `1 ${form.unit} = ${Number(form.rate).toLocaleString('en-US', { maximumFractionDigits: 6 })} ${other}` : '';
  const history = showAll ? page?.history ?? [] : (page?.history ?? []).slice(0, 5);

  return (
    <div>
      <FormSection title={t('Second Currency')}>
        <p className="text-sm text-slate-600">
          {t('Let guests pay in one more currency, at a rate you set yourself. Prices, bills and reports stay in {own}.', { own: own || t("the hotel's currency") })}
        </p>
        {error && (
          <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">
            {error} {!page && <button type="button" onClick={load} className="font-semibold underline">{t('Try again')}</button>}
          </p>
        )}
        {page && !form && (
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <p className="font-semibold text-slate-800">{current ? current.text : t('Off: payments only in {own}', { own })}</p>
              {current && (
                <p className="text-xs text-slate-400">
                  {current.set_by
                    ? t('Set {date} by {name}', { date: showDate(hotelTime(current.set_at), true), name: current.set_by })
                    : t('Set {date}', { date: showDate(hotelTime(current.set_at), true) })}
                </p>
              )}
            </div>
            {canManage && (
              <div className="flex gap-2">
                {current && <button type="button" onClick={() => setConfirm('off')} disabled={saving} className={btnSecondary}>{t('Turn Off')}</button>}
                <button type="button" onClick={edit} className={btnPrimary}>{current ? t('Change Rate') : t('Set Up')}</button>
              </div>
            )}
          </div>
        )}
        {page && form && (
          <form onSubmit={submit} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className={labelClass} htmlFor="rate-second">{t('Second currency')}</label>
                <select id="rate-second" value={form.second} className={inputClass}
                  onChange={(e) => setForm({ second: e.target.value, unit: unitFor(e.target.value), rate: '' })}>
                  {currencyChoices(current?.second_currency).filter((c) => c !== own)
                    .map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <div>
                <label className={labelClass} htmlFor="rate-unit">{t('One')}</label>
                <select id="rate-unit" value={form.unit} className={inputClass}
                  onChange={(e) => setForm({ ...form, unit: e.target.value, rate: '' })}>
                  {[own, form.second].map((c) => <option key={c} value={c}>1 {c}</option>)}
                </select>
              </div>
              <div>
                <label className={labelClass} htmlFor="rate-value">{t('is worth (in {currency}) *', { currency: other })}</label>
                <input id="rate-value" type="number" min="1" step="0.000001" required value={form.rate} className={inputClass}
                  onChange={(e) => setForm({ ...form, rate: e.target.value })} />
              </div>
            </div>
            {Number(form.rate) > 0 && <p className="text-sm font-semibold text-slate-800">{newText}</p>}
            <p className="text-xs text-slate-500">
              {t('The new rate is used for payments from now on. Payments already taken keep the rate they were taken at.')}
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => { setForm(null); setError(''); }} className={btnSecondary}>{t('Cancel')}</button>
              <button type="submit" disabled={saving} className={btnPrimary}>{saving ? t('Saving…') : t('Save Rate')}</button>
            </div>
          </form>
        )}
        {history.length > 0 && (
          <div>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">{t('History')}</p>
            <ul className="divide-y divide-slate-50 text-sm">
              {history.map((h) => (
                <li key={h.id} className="py-2 flex items-start justify-between gap-3 flex-wrap">
                  <span className="text-slate-700">{shown(h.before)} → <span className="font-medium">{shown(h.text)}</span></span>
                  <span className="text-xs text-slate-400">
                    {showDate(hotelTime(h.set_at), true)}{h.set_by ? ` · ${h.set_by}` : ''}
                  </span>
                </li>
              ))}
            </ul>
            {!showAll && page!.history.length > 5 && (
              <button type="button" onClick={() => setShowAll(true)} className="mt-1 text-xs font-semibold text-brand-600">{t('Show all')}</button>
            )}
          </div>
        )}
      </FormSection>
      <ConfirmDialog
        open={confirm === 'off'} title={t('Turn Off Second Currency')} confirmLabel={t('Turn Off')} danger={false} busy={saving}
        message={t('New payments can then only be taken in {own}. Payments already taken stay as they are.', { own })}
        onConfirm={() => post({ second_currency: '' })} onCancel={() => setConfirm(null)} />
      <ConfirmDialog
        open={!!question} title={t('Check the Rate')} confirmLabel={t('Yes, save this rate')} danger={false} busy={saving}
        message={question && (
          <div className="space-y-2">
            <p>{question.usual
              ? tNodes('{rate} is far from the usual rate (about {usual}). Is it right?', { rate: <span className="font-semibold">{question.new}</span>, usual: question.usual })
              : question.last
              ? tNodes('The new rate is very different: {old} → {new}. Is it right?', { old: question.last, new: <span className="font-semibold">{question.new}</span> })
              : tNodes('New rate: {new}. Is it right?', { new: <span className="font-semibold">{question.new}</span> })}</p>
            {question.examples.map((e) => (
              <p key={e.owed} className="font-semibold text-slate-800">
                {t('A bill of {owed} is paid with {paid}', { owed: e.owed, paid: e.paid })}
              </p>
            ))}
          </div>
        )}
        onConfirm={() => save(true)} onCancel={() => setConfirm(null)} />
    </div>
  );
}
