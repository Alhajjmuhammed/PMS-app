'use client';

import { useCallback, useEffect, useState } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { FormSection, btnPrimary, inputClass, labelClass } from '@/components/ui';
import { t } from '@/lib/i18n';

const URL = '/api/v1/guests/loyalty/point-value/';

interface PointValue { point_value: string | null; currency: string }

/** What one loyalty point pays of a bill. Shown to people with loyalty.manage. */
export default function LoyaltyPointValue() {
  const [saved, setSaved] = useState<PointValue | null>(null);
  const [value, setValue] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);

  const show = (data: PointValue) => {
    setSaved(data);
    setValue(data.point_value ? String(Number(data.point_value)) : '');
  };

  const load = useCallback(() => {
    setMessage(null);
    api.get<PointValue>(URL).then((r) => show(r.data))
      .catch((err) => setMessage({ text: apiErrorMessage(err, t('Failed to load the value of a loyalty point')), ok: false }));
  }, []);
  useEffect(load, [load]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      const { data } = await api.put<PointValue>(URL, { point_value: value.trim() === '' ? null : value });
      show(data);
      setMessage({ text: data.point_value ? t('Saved. Guests can pay with points.') : t('Saved. Paying with points is off.'), ok: true });
    } catch (err) {
      setMessage({ text: apiErrorMessage(err, t('Failed to save the value of a loyalty point')), ok: false });
    } finally {
      setSaving(false);
    }
  };

  const changed = Number(value || 0) !== Number(saved?.point_value ?? 0);

  return (
    <FormSection title={t('Paying with Loyalty Points')}>
      {message && (
        <p role="status" className={message.ok
          ? 'bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm rounded-lg px-4 py-3'
          : 'bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3'}>
          {message.text} {!saved && <button type="button" onClick={load} className="font-semibold underline">{t('Try again')}</button>}
        </p>
      )}
      {saved && (
        <form onSubmit={save} className="space-y-3">
          <p className="font-semibold text-slate-800">
            {saved.point_value ? t('1 point pays {amount}', { amount: formatMoney(saved.point_value, saved.currency) }) : t('Off: guests cannot pay with points')}
          </p>
          <div>
            <label className={labelClass} htmlFor="point-value">{t('Value of one point ({currency})', { currency: saved.currency })}</label>
            <div className="flex flex-wrap gap-2">
              <input id="point-value" type="number" min="0.01" max="9999999999" step="0.01" value={value}
                placeholder={t('Empty = off')} onChange={(e) => setValue(e.target.value)} className={`${inputClass} !w-40`} />
              <button type="submit" disabled={saving || !changed} className={btnPrimary}>{saving ? t('Saving…') : t('Save Value')}</button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {t('While this is empty, paying a bill with points is off. A new value is used from the next payment on.')}
            </p>
          </div>
        </form>
      )}
    </FormSection>
  );
}
