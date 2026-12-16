'use client';

/** Move a guest who is in the house to another room: the free rooms, and what it costs. */
import { useCallback, useEffect, useState } from 'react';
import { ArrowsRightLeftIcon } from '@heroicons/react/24/outline';
import {
  DetailSection, FormSection, LoadingState, SlideOver, SlideOverActions, inputClass, labelClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { t } from '@/lib/i18n';
import { sendError, sendOnce } from '@/lib/requestKey';

interface Total { total: string; total_with_tax: string }
export interface MoveChoices {
  check_in_id: number;
  reservation_id: number;
  guest_name: string;
  confirmation_number: string;
  check_out_date: string;
  room: { id: number; room_number: string; room_type_name: string };
  currency: string;
  guests: number;
  /** The nights that are not on the bill yet. */
  nights: { date: string; rate: string }[];
  price_now: Total | null;
  types: { id: number; name: string; max_occupancy: number; sold_out: boolean; new_price: Total | null; no_price: string }[];
  rooms: { id: number; room_number: string; room_type: number; room_type_name: string; clean: boolean }[];
}

const URL = '/api/v1/frontdesk/room-move/';
const note = 'rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800';

/** `of`: the booking, or the room the guest is in now. */
export default function RoomMovePanel({ of, onClose, onMoved }: {
  of: { reservation: number } | { room: number };
  onClose: () => void;
  onMoved: (message: string) => void;
}) {
  const [data, setData] = useState<MoveChoices | null>(null);
  const [error, setError] = useState('');
  const [roomId, setRoomId] = useState('');
  const [newPrice, setNewPrice] = useState<boolean | null>(null);
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const params = JSON.stringify(of);

  const load = useCallback(async () => {
    try {
      const { data: found } = await api.get<MoveChoices>(URL, { params: JSON.parse(params) });
      setData(found);
      setRoomId((now) => (found.rooms.some((r) => String(r.id) === now) ? now : ''));
    } catch (err) {
      setError(apiErrorMessage(err, t('The free rooms could not be loaded.')));
    }
  }, [params]);
  useEffect(() => { load(); }, [load]);

  const room = data?.rooms.find((r) => String(r.id) === roomId);
  const type = data?.types.find((x) => x.id === room?.room_type);
  const money = (amount: string | number) => formatMoney(amount, data?.currency);
  const now = data?.price_now ?? null;
  // Another price for the nights to come: the desk decides. The same price is no question.
  const other = type?.new_price && now && type.new_price.total !== now.total ? type.new_price : null;
  const nights = data?.nights.length ?? 0;
  const step = other && now ? Number(other.total_with_tax) - Number(now.total_with_tax) : 0;

  const move = async () => {
    if (!data || !room) return;
    if (!reason.trim()) { setError(t('Write why the guest moves.')); return; }
    if (other && newPrice === null) { setError(t('Choose the price for the nights to come.')); return; }
    setSaving(true);
    setError('');
    const take = !!other && newPrice === true;
    try {
      const made = await sendOnce(`room-move:${data.check_in_id}`, (key) => api.post(URL, {
        check_in_id: data.check_in_id, new_room_id: room.id, reason: reason.trim(), new_price: take,
        ...(take ? { expected_total: other.total } : {}), sold_out_ok: !!type?.sold_out, idempotency_key: key,
      }));
      onMoved(t('{guest} is now in room {number}. Room {old} is marked dirty.', {
        guest: data.guest_name, number: made.data.room_number, old: data.room.room_number,
      }));
    } catch (err) {
      setError(sendError(err, t('The guest was not moved.')));
      load();   // the room may be taken by now, or the price is another one
    } finally {
      setSaving(false);
    }
  };

  const byType = (data?.types ?? []).map((x) => ({ ...x, rooms: data!.rooms.filter((r) => r.room_type === x.id) }));

  return (
    <SlideOver
      open
      onClose={onClose}
      icon={ArrowsRightLeftIcon}
      title={t('Move to another room')}
      subtitle={data ? `${data.guest_name} · ${data.confirmation_number}` : undefined}
      footer={<SlideOverActions onCancel={onClose} saving={saving} onSave={move} disabled={!room}
        saveLabel={t('Move guest')} savingLabel={t('Moving…')} />}
    >
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
      {!data && !error && <LoadingState />}
      {data && <>
        <DetailSection title={t('Now')} rows={[
          [t('Room'), `${data.room.room_number} · ${data.room.room_type_name}`],
          [t('Stays until'), showDate(parseLocalDate(data.check_out_date))],
          [t('Guests'), data.guests],
        ]} />

        <FormSection title={t('New room')}>
          {data.rooms.length === 0 ? (
            <p className={note}>{t('No other room is free until the guest leaves.')}</p>
          ) : (
            <div>
              <label className={labelClass} htmlFor="move-room">{t('Free rooms')}</label>
              <select id="move-room" value={roomId} className={inputClass}
                onChange={(e) => { setRoomId(e.target.value); setNewPrice(null); setError(''); }}>
                <option value="">{t('— Select a room —')}</option>
                {byType.map((x) => (
                  <optgroup key={x.id} label={x.name}>
                    {x.rooms.map((r) => (
                      <option key={r.id} value={r.id}>{r.clean ? r.room_number : t('{number} (not clean yet)', { number: r.room_number })}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
          )}
          {room && !room.clean && <p className={note}>{t('This room is not clean yet. Ask housekeeping before the guest goes in.')}</p>}
          {type && type.max_occupancy < data.guests && (
            <p className={note}>{t('This room is for {count} guests.', { count: type.max_occupancy })}</p>
          )}
          {type?.sold_out && (
            <p className={note}>{t('All rooms of the type {type} are sold for some of the coming nights. If you use one, another booking may have no room.', { type: type.name })}</p>
          )}
        </FormSection>

        {room && (
          <FormSection title={t('Price')}>
            {other && now ? (
              <fieldset className="space-y-2">
                <legend className="mb-2 text-sm text-slate-600">
                  {nights === 1 ? t('1 night is still to come. Which price?') : t('{count} nights are still to come. Which price?', { count: nights })}
                </legend>
                {([[false, t('Keep the agreed price'), now], [true, t('Price of the new room'), other]] as const).map(([value, label, total]) => (
                  <label key={label} className={`flex cursor-pointer items-start gap-3 rounded-xl border px-4 py-3 ${newPrice === value ? 'border-brand-500 bg-brand-50' : 'border-slate-200'}`}>
                    <input type="radio" name="move-price" className="mt-1" checked={newPrice === value} onChange={() => { setNewPrice(value); setError(''); }} />
                    <span className="min-w-0 text-sm">
                      <span className="block font-semibold text-slate-800">{label}</span>
                      <span className="block text-slate-600">{t('{amount} with tax', { amount: money(total.total_with_tax) })}</span>
                      {value && (
                        <span className="block text-slate-600">
                          {step > 0 ? t('{amount} more than now', { amount: money(step) }) : t('{amount} less than now', { amount: money(-step) })}
                        </span>
                      )}
                    </span>
                  </label>
                ))}
              </fieldset>
            ) : (
              <p className="text-sm text-slate-600">
                {now && nights > 0 ? t('The price stays the same: {amount} with tax for the nights to come.', { amount: money(now.total_with_tax) })
                  : t('All nights are already on the bill. Nothing changes in the price.')}
                {type?.no_price && ` ${t('The hotel has no price for this room type.')}`}
              </p>
            )}
          </FormSection>
        )}

        {room && (
          <FormSection title={t('Reason')}>
            <div>
              <label className={labelClass} htmlFor="move-reason">{t('Why does the guest move? *')}</label>
              <input id="move-reason" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)}
                placeholder={t('e.g. Air conditioner broken')} className={inputClass} />
            </div>
            <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
              <li>{t('Room {number} is marked dirty and housekeeping gets a cleaning task.', { number: data.room.room_number })}</li>
              <li>{t('The bill and the open restaurant orders stay with the guest.')}</li>
              <li>{t('Nights already on the bill keep their price.')}</li>
            </ul>
          </FormSection>
        )}
      </>}
    </SlideOver>
  );
}
