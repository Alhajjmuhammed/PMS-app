'use client';

import { useCallback, useEffect, useState } from 'react';
import { format } from 'date-fns';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { ConfirmDialog, FormSection, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';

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

const CHOICES = ['USD', 'TZS', 'EUR', 'GBP', 'KES', 'UGX', 'RWF', 'BIF', 'ZAR', 'AED', 'CNY', 'INR'];
/** These are the "1" of a rate: "1 USD = 2,500 TZS", not the other way round. */
const STRONG = ['GBP', 'EUR', 'USD'];

const shown = (text: string) => (text === 'off' ? 'Own currency only' : text);

/** The second currency the hotel takes payments in, with a rate typed by the hotel. Off until it is set. */
export default function ExchangeRate({ propertyId, canManage }: { propertyId: number; canManage: boolean }) {
  const [page, setPage] = useState<RatePage | null>(null);
  const [form, setForm] = useState<{ second: string; unit: string; rate: string } | null>(null);
  const [confirm, setConfirm] = useState<null | 'off' | 'big'>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [showAll, setShowAll] = useState(false);
  const url = `/api/v1/properties/${propertyId}/exchange-rate/`;

  const load = useCallback(() => {
    setError('');
    api.get(url).then((r) => setPage(r.data)).catch((err) => setError(apiErrorMessage(err, 'Failed to load the exchange rate')));
  }, [url]);
  useEffect(load, [load]);

  const own = page?.currency ?? '';
  const current = page?.current ?? null;

  const unitFor = (second: string) => {
    const strong = STRONG.find((c) => c === own || c === second);
    return strong ?? own;
  };
  const edit = () => {
    const second = current?.second_currency ?? CHOICES.find((c) => c !== own)!;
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
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to save the exchange rate'));
    } finally {
      setSaving(false);
    }
  };
  const save = () => form && post({ second_currency: form.second, unit_currency: form.unit, rate: form.rate });

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    const old = Number(current?.rate ?? 0);
    const same = current?.second_currency === form.second && current?.unit_currency === form.unit;
    // a forgotten zero costs real money
    if (same && old > 0 && Math.abs(Number(form.rate) / old - 1) > 0.2) setConfirm('big');
    else save();
  };

  const other = form ? (form.unit === own ? form.second : own) : '';
  const newText = form ? `1 ${form.unit} = ${Number(form.rate).toLocaleString('en-US', { maximumFractionDigits: 6 })} ${other}` : '';
  const history = showAll ? page?.history ?? [] : (page?.history ?? []).slice(0, 5);

  return (
    <div>
      <FormSection title="Second Currency">
        <p className="text-sm text-slate-600">
          Let guests pay in one more currency, at a rate you set yourself. Prices, bills and reports stay in {own || 'the hotel\'s currency'}.
        </p>
        {error && (
          <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">
            {error} {!page && <button type="button" onClick={load} className="font-semibold underline">Try again</button>}
          </p>
        )}
        {page && !form && (
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <p className="font-semibold text-slate-800">{current ? current.text : `Off: payments only in ${own}`}</p>
              {current && (
                <p className="text-xs text-slate-400">
                  Set {format(new Date(current.set_at), 'MMM d, yyyy HH:mm')}{current.set_by ? ` by ${current.set_by}` : ''}
                </p>
              )}
            </div>
            {canManage && (
              <div className="flex gap-2">
                {current && <button type="button" onClick={() => setConfirm('off')} disabled={saving} className={btnSecondary}>Turn Off</button>}
                <button type="button" onClick={edit} className={btnPrimary}>{current ? 'Change Rate' : 'Set Up'}</button>
              </div>
            )}
          </div>
        )}
        {page && form && (
          <form onSubmit={submit} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className={labelClass} htmlFor="rate-second">Second currency</label>
                <select id="rate-second" value={form.second} className={inputClass}
                  onChange={(e) => setForm({ second: e.target.value, unit: unitFor(e.target.value), rate: '' })}>
                  {Array.from(new Set([...(current ? [current.second_currency] : []), ...CHOICES])).filter((c) => c !== own)
                    .map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <div>
                <label className={labelClass} htmlFor="rate-unit">One</label>
                <select id="rate-unit" value={form.unit} className={inputClass}
                  onChange={(e) => setForm({ ...form, unit: e.target.value, rate: '' })}>
                  {[own, form.second].map((c) => <option key={c} value={c}>1 {c}</option>)}
                </select>
              </div>
              <div>
                <label className={labelClass} htmlFor="rate-value">is worth (in {other}) *</label>
                <input id="rate-value" type="number" min="1" step="0.000001" required value={form.rate} className={inputClass}
                  onChange={(e) => setForm({ ...form, rate: e.target.value })} />
              </div>
            </div>
            {Number(form.rate) > 0 && <p className="text-sm font-semibold text-slate-800">{newText}</p>}
            <p className="text-xs text-slate-500">
              The new rate is used for payments from now on. Payments already taken keep the rate they were taken at.
            </p>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => { setForm(null); setError(''); }} className={btnSecondary}>Cancel</button>
              <button type="submit" disabled={saving} className={btnPrimary}>{saving ? 'Saving…' : 'Save Rate'}</button>
            </div>
          </form>
        )}
        {history.length > 0 && (
          <div>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">History</p>
            <ul className="divide-y divide-slate-50 text-sm">
              {history.map((h) => (
                <li key={h.id} className="py-2 flex items-start justify-between gap-3 flex-wrap">
                  <span className="text-slate-700">{shown(h.before)} → <span className="font-medium">{shown(h.text)}</span></span>
                  <span className="text-xs text-slate-400">
                    {format(new Date(h.set_at), 'MMM d, yyyy HH:mm')}{h.set_by ? ` · ${h.set_by}` : ''}
                  </span>
                </li>
              ))}
            </ul>
            {!showAll && page!.history.length > 5 && (
              <button type="button" onClick={() => setShowAll(true)} className="mt-1 text-xs font-semibold text-brand-600">Show all</button>
            )}
          </div>
        )}
      </FormSection>
      <ConfirmDialog
        open={confirm === 'off'} title="Turn Off Second Currency" confirmLabel="Turn Off" danger={false} busy={saving}
        message={`New payments can then only be taken in ${own}. Payments already taken stay as they are.`}
        onConfirm={() => post({ second_currency: '' })} onCancel={() => setConfirm(null)} />
      <ConfirmDialog
        open={confirm === 'big'} title="Check the Rate" confirmLabel="Save Rate" danger={false} busy={saving}
        message={<>The new rate is very different: {current?.text} → <span className="font-semibold">{newText}</span>. Is it right?</>}
        onConfirm={save} onCancel={() => setConfirm(null)} />
    </div>
  );
}
