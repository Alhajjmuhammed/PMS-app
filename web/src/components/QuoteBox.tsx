'use client';

import { useEffect, useState } from 'react';
import { format, parseISO } from 'date-fns';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { reservationService, type Quote } from '@/lib/services';

interface Group { from: string; to: string; rate: number; nights: number }

/** Nights at the same price in a row are shown as one line. */
function groupNights(rates: Quote['daily_rates']): Group[] {
  const groups: Group[] = [];
  for (const { date, rate } of rates) {
    const last = groups[groups.length - 1];
    if (last && last.rate === rate) {
      last.to = date;
      last.nights += 1;
    } else {
      groups.push({ from: date, to: date, rate, nights: 1 });
    }
  }
  return groups;
}

const day = (d: string) => format(parseISO(d), 'EEE dd MMM');

/** Price of the stay being booked, night by night: what the booking will get. */
export default function QuoteBox({ roomTypeId, checkIn, checkOut, adults, minors }: {
  roomTypeId: string; checkIn: string; checkOut: string; adults: string; minors: string;
}) {
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState('');
  const ready = !!roomTypeId && !!checkIn && !!checkOut && checkOut > checkIn;

  useEffect(() => {
    setQuote(null);
    setError('');
    if (!ready) return;
    let stale = false;   // the form changed again: ignore the old answer
    const timer = setTimeout(() => {
      reservationService.quote({
        room_type_id: Number(roomTypeId), check_in_date: checkIn, check_out_date: checkOut,
        adults: parseInt(adults) || 1, children: parseInt(minors) || 0,
      })
        .then((q) => { if (!stale) setQuote(q); })
        .catch((err) => { if (!stale) setError(apiErrorMessage(err, 'No price for this stay')); });
    }, 300);
    return () => { stale = true; clearTimeout(timer); };
  }, [ready, roomTypeId, checkIn, checkOut, adults, minors]);

  if (!ready) return null;
  if (error) return <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-4 py-3">{error}</p>;
  if (!quote) return <p className="text-sm text-slate-500">Working out the price…</p>;

  return (
    <div className="bg-brand-50 rounded-xl px-4 py-3 text-sm text-slate-600 space-y-1">
      {groupNights(quote.daily_rates).map((g) => (
        <div key={g.from} className="flex justify-between gap-4">
          <span>{g.nights > 1 ? `${day(g.from)} – ${day(g.to)} · ${g.nights} nights` : day(g.from)}</span>
          <span>{formatMoney(g.rate)}{g.nights > 1 ? ' / night' : ''}</span>
        </div>
      ))}
      <div className="flex justify-between gap-4 border-t border-brand-100 pt-1 font-semibold text-slate-800">
        <span>Room total</span><span>{formatMoney(quote.subtotal)}</span>
      </div>
      {quote.tax_amount > 0 && (
        <div className="flex justify-between gap-4">
          <span>With tax</span><span>{formatMoney(quote.total_amount)}</span>
        </div>
      )}
    </div>
  );
}
