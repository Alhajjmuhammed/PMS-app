'use client';

/** Restaurant charges of one guest: how much so far, his own limit, or none at all. */
import { useCallback, useEffect, useState } from 'react';
import { FormSection, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { StayCharges, restaurantLink } from '@/lib/restaurantLink';

export default function StayRoomCharges({ reservationId }: { reservationId: number }) {
  const [data, setData] = useState<StayCharges | null>(null);
  const [none, setNone] = useState(false);
  const [limit, setLimit] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);

  const show = useCallback((d: StayCharges) => {
    setData(d);
    setNone(d.no_charges);
    setLimit(d.limit ?? '');
  }, []);
  useEffect(() => {
    let here = true;
    setData(null);
    setMessage(null);
    restaurantLink.stay(reservationId).then((d) => { if (here) show(d); }).catch((err) => {
      if (here && err?.response?.status !== 404) setMessage({ text: apiErrorMessage(err, t('Could not load the restaurant charges.')), ok: false });
    });
    return () => { here = false; };
  }, [reservationId, show]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      show(await restaurantLink.saveStay(reservationId, { no_charges: none, limit: limit.trim() || null }));
      setMessage({ text: t('Saved'), ok: true });
    } catch (err) {
      setMessage({ text: apiErrorMessage(err, t('This was not saved.')), ok: false });
    } finally {
      setSaving(false);
    }
  };

  const note = message && <p role={message.ok ? 'status' : 'alert'} className={message.ok ? 'text-sm text-emerald-700' : 'text-sm text-red-600'}>{message.text}</p>;
  if (!data) return note;
  const money = (value: string) => formatMoney(value, data.currency);
  return (
    <FormSection title={t('Restaurant charges to the room')}>
      <p className="text-sm text-slate-600">
        {tNodes('Charged so far: {amount}.', { amount: <strong>{money(data.charged)}</strong> })}{' '}
        {data.limit_left !== null && !data.no_charges && tNodes('Still possible: {amount}.', { amount: <strong>{money(data.limit_left)}</strong> })}
      </p>
      {!data.enabled && <p className="text-sm text-amber-700">{t('Charging to rooms is switched off for the hotel.')}</p>}
      {data.can_change ? (
        <form onSubmit={save} className="space-y-3">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={none} onChange={(e) => setNone(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-400" />
            {t('No room charges for this guest')}
          </label>
          {!none && (
            <label className="block">
              <span className={labelClass}>{t('Limit for this guest ({currency})', { currency: data.currency })}</span>
              <input inputMode="decimal" value={limit} className={inputClass} onChange={(e) => setLimit(e.target.value)}
                placeholder={data.hotel_limit === null ? t('No limit') : t('Hotel limit: {amount}', { amount: money(data.hotel_limit) })} />
            </label>
          )}
          <button type="submit" disabled={saving} className={btnSecondary}>{saving ? t('Saving…') : t('Save')}</button>
        </form>
      ) : data.no_charges && <p className="text-sm text-slate-600">{t('No room charges for this guest')}</p>}
      {note}
    </FormSection>
  );
}
