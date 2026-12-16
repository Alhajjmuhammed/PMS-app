'use client';

/** The rooms a guest was moved from and to. Nothing is shown when there was no move. */
import { useEffect, useState } from 'react';
import api from '@/lib/api';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { t } from '@/lib/i18n';

export interface Move {
  id: number;
  guest_name: string;
  confirmation_number: string;
  reservation: number;
  from_room_number: string;
  to_room_number: string;
  from_room_type: string;
  to_room_type: string;
  move_time: string;
  reason: string;
  moved_by_name: string | null;
  new_price: boolean | null;
  price_before: string | null;
  price_after: string | null;
}

/** What the move did to the price of the nights to come (before tax). */
export function movePrice(move: Move): string {
  if (move.new_price === null || move.price_before === null || move.price_after === null) return t('Price unchanged');
  if (!move.new_price) return t('Agreed price kept');
  return t('Nights to come: {before} → {after}', { before: formatMoney(move.price_before), after: formatMoney(move.price_after) });
}

export default function RoomMoves({ reservationId }: { reservationId: number }) {
  const [moves, setMoves] = useState<Move[]>([]);
  useEffect(() => {
    let here = true;
    setMoves([]);
    api.get('/api/v1/frontdesk/room-moves/', { params: { check_in__reservation: reservationId } })
      .then((r) => { if (here) setMoves(r.data.results ?? r.data); })
      .catch(() => {});   // the booking itself is what the reader came for
    return () => { here = false; };
  }, [reservationId]);
  if (!moves.length) return null;
  return (
    <section>
      <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Room moves')}</p>
      <ul className="divide-y divide-slate-100 rounded-xl bg-slate-50">
        {moves.map((m) => (
          <li key={m.id} className="px-4 py-2.5 text-xs text-slate-500">
            <p className="text-sm font-semibold text-slate-700">{t('Room {from} → room {to}', { from: m.from_room_number, to: m.to_room_number })}</p>
            <p>{showDate(hotelTime(m.move_time), true)}{m.moved_by_name ? ` · ${m.moved_by_name}` : ''}</p>
            <p>{m.reason}</p>
            <p>{movePrice(m)}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
