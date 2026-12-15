'use client';

/** Restaurant charges of one guest: how much so far, his own limit, or none at all. */
import { useCallback, useEffect, useState } from 'react';
import { FormSection, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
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
      if (here && err?.response?.status !== 404) setMessage({ text: apiErrorMessage(err, 'Could not load the restaurant charges.'), ok: false });
    });
    return () => { here = false; };
  }, [reservationId, show]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      show(await restaurantLink.saveStay(reservationId, { no_charges: none, limit: limit.trim() || null }));
      setMessage({ text: 'Saved', ok: true });
    } catch (err) {
      setMessage({ text: apiErrorMessage(err, 'This was not saved.'), ok: false });
    } finally {
      setSaving(false);
    }
  };

  const note = message && <p role={message.ok ? 'status' : 'alert'} className={message.ok ? 'text-sm text-emerald-700' : 'text-sm text-red-600'}>{message.text}</p>;
  if (!data) return note;
  const money = (value: string) => formatMoney(value, data.currency);
  return (
    <FormSection title="Restaurant charges to the room">
      <p className="text-sm text-slate-600">
        Charged so far: <strong>{money(data.charged)}</strong>
        {data.limit_left !== null && !data.no_charges && <>. Still possible: <strong>{money(data.limit_left)}</strong></>}
      </p>
      {!data.enabled && <p className="text-sm text-amber-700">Charging to rooms is switched off for the hotel.</p>}
      {data.can_change ? (
        <form onSubmit={save} className="space-y-3">
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={none} onChange={(e) => setNone(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-400" />
            No room charges for this guest
          </label>
          {!none && (
            <label className="block">
              <span className={labelClass}>Limit for this guest ({data.currency})</span>
              <input inputMode="decimal" value={limit} className={inputClass} onChange={(e) => setLimit(e.target.value)}
                placeholder={data.hotel_limit === null ? 'No limit' : `Hotel limit: ${money(data.hotel_limit)}`} />
            </label>
          )}
          <button type="submit" disabled={saving} className={btnSecondary}>{saving ? 'Saving…' : 'Save'}</button>
        </form>
      ) : data.no_charges && <p className="text-sm text-slate-600">No room charges for this guest.</p>}
      {note}
    </FormSection>
  );
}
