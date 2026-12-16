'use client';

import { useState } from 'react';
import { PlusIcon, TrashIcon } from '@heroicons/react/24/outline';
import QuoteBox from '@/components/QuoteBox';
import { inputClass, labelClass } from '@/components/ui';
import type { RoomWanted } from '@/lib/bookings';
import { formatMoney } from '@/lib/format';
import { t } from '@/lib/i18n';

/** One room of a new booking, as typed. */
export interface RoomLine { room_type_id: string; adults: string; children: string; guest_name: string; room_rate: string }

export const EMPTY_ROOM: RoomLine = { room_type_id: '', adults: '1', children: '0', guest_name: '', room_rate: '' };

/** The rooms as the server wants them. */
export const roomsBody = (rooms: RoomLine[]): RoomWanted[] => rooms.map((r) => ({
  room_type_id: Number(r.room_type_id),
  adults: parseInt(r.adults) || 1,
  children: parseInt(r.children) || 0,
  ...(r.guest_name.trim() ? { guest_name: r.guest_name.trim() } : {}),
  ...(r.room_rate ? { room_rate: r.room_rate } : {}),
}));

/**
 * The rooms of a new booking. One room looks as it always did; with more, every room has
 * its own number, guest name and price, and can be taken out again.
 */
export default function RoomLines({ rooms, onChange, roomTypes, checkIn, checkOut, agreedRate, detailed = false }: {
  rooms: RoomLine[];
  onChange: (rooms: RoomLine[]) => void;
  roomTypes: { id: number; name: string; note?: string }[];
  checkIn: string;
  checkOut: string;
  /** The group's price per night: shown instead of the hotel's price. */
  agreedRate?: string;
  /** Show the guest's name and price also for a single room. */
  detailed?: boolean;
}) {
  const change = (i: number, patch: Partial<RoomLine>) => onChange(rooms.map((r, at) => (at === i ? { ...r, ...patch } : r)));
  const many = rooms.length > 1;
  // A single room has no fields for a name and a price: what was typed there for one of
  // several rooms must not stay behind unseen when that room is the last one left.
  const takeOut = (i: number) => {
    const rest = rooms.filter((_, at) => at !== i);
    onChange(rest.length === 1 && !detailed ? rest.map((r) => ({ ...r, guest_name: '', room_rate: '' })) : rest);
  };
  const [totals, setTotals] = useState<Record<number, number | null>>({});
  const prices = rooms.map((_, i) => totals[i] ?? null);
  return (
    <div className="space-y-3">
      {rooms.map((room, i) => (
        <div key={i} className={many ? 'space-y-3 rounded-xl border border-slate-200 p-3' : 'space-y-3'} data-testid="room-line">
          {many && (
            <div className="flex items-center justify-between">
              <p className="text-sm font-semibold text-slate-700">{t('Room {number} of {total}', { number: i + 1, total: rooms.length })}</p>
              <button type="button" onClick={() => takeOut(i)}
                aria-label={t('Take out room {number}', { number: i + 1 })}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600">
                <TrashIcon className="h-4 w-4" />
              </button>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="col-span-2">
              <label className={labelClass} htmlFor={`room-type-${i}`}>{t('Room Type')} <span className="text-red-500">*</span></label>
              <select id={`room-type-${i}`} name="room_type_id" value={room.room_type_id} className={inputClass}
                onChange={(e) => change(i, { room_type_id: e.target.value })}>
                <option value="">{t('— Select room type —')}</option>
                {roomTypes.map((rt) => <option key={rt.id} value={rt.id}>{rt.name}{rt.note ? ` · ${rt.note}` : ''}</option>)}
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor={`adults-${i}`}>{t('Adults')}</label>
              <input id={`adults-${i}`} type="number" name="adults" value={room.adults} min="1" max="10" className={inputClass}
                onChange={(e) => change(i, { adults: e.target.value })} />
            </div>
            <div>
              <label className={labelClass} htmlFor={`children-${i}`}>{t('Children')}</label>
              <input id={`children-${i}`} type="number" name="children" value={room.children} min="0" max="10" className={inputClass}
                onChange={(e) => change(i, { children: e.target.value })} />
            </div>
          </div>
          {(many || detailed) && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className={labelClass} htmlFor={`guest-name-${i}`}>{t('Who sleeps here')} <span className="font-normal text-gray-400">{t('(optional)')}</span></label>
                <input id={`guest-name-${i}`} value={room.guest_name} maxLength={200} className={inputClass}
                  placeholder={t('Same as the guest of the booking')} onChange={(e) => change(i, { guest_name: e.target.value })} />
              </div>
              <div>
                <label className={labelClass} htmlFor={`rate-${i}`}>{t('Agreed price per night')} <span className="font-normal text-gray-400">{t('(optional)')}</span></label>
                <input id={`rate-${i}`} type="number" min="0.01" step="0.01" value={room.room_rate} className={inputClass}
                  placeholder={agreedRate ? t("The group's price") : t("The hotel's price")} onChange={(e) => change(i, { room_rate: e.target.value })} />
              </div>
            </div>
          )}
          <QuoteBox roomTypeId={room.room_type_id} checkIn={checkIn} checkOut={checkOut} adults={room.adults} minors={room.children}
            agreedRate={room.room_rate || agreedRate} onTotal={(total) => setTotals((now) => ({ ...now, [i]: total }))} />
        </div>
      ))}
      {many && prices.every((p) => p !== null) && (
        <div className="flex justify-between gap-4 px-1 text-sm font-bold text-slate-900">
          <span>{t('All {count} rooms, before tax', { count: rooms.length })}</span>
          <span>{formatMoney(prices.reduce((sum: number, p) => sum + (p ?? 0), 0))}</span>
        </div>
      )}
      <button type="button" disabled={rooms.length >= 50}
        onClick={() => onChange([...rooms, { ...(rooms[rooms.length - 1] ?? EMPTY_ROOM), guest_name: '' }])}
        className="inline-flex items-center gap-1.5 rounded-lg border border-brand-200 px-3 py-2 text-sm font-semibold text-brand-600 hover:bg-brand-50 disabled:opacity-50">
        <PlusIcon className="h-4 w-4" /> {t('Add another room')}
      </button>
    </div>
  );
}
