'use client';

/** The order behind a restaurant line on a bill: its number as a link, the panel, and the copy on paper. */
import { ReactNode, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { PrinterIcon, ReceiptPercentIcon } from '@heroicons/react/24/outline';
import { SlideOver, btnPrimary, btnSecondary } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { Language, getLanguage, msg, t, tServer, translate } from '@/lib/i18n';
import { RestaurantOrder, restaurantOrder } from '@/lib/restaurantOrder';

/** `text` with the order number in it as a button; `text` as it is without a known order. */
export function OrderNumber({ text, number, onOpen }: { text: string; number?: string; onOpen: () => void }) {
  if (!number) return <>{text}</>;
  const at = text.lastIndexOf(number);
  return (
    <>
      {at < 0 ? `${text} ` : text.slice(0, at)}
      <button type="button" onClick={onOpen} aria-label={t('Show order {number}', { number })}
        className="break-all text-left font-semibold text-brand-600 underline underline-offset-2 hover:text-brand-700">{number}</button>
      {at < 0 ? '' : text.slice(at + number.length)}
    </>
  );
}

const PART = {
  whole: msg('The whole order was charged to this room.'),
  items: msg('The bill was split by items. Only the items of this room are shown.'),
  equal: msg('The bill was shared equally: this room has share {person} of {people}. The items are those of the whole order.'),
  equal_rest: msg('What was left to pay of this order was shared equally: this room has share {person} of {people}. The items are those of the whole order.'),
  amount: msg('Only a part of this order was charged to this room. The items are those of the whole order.'),
};
const TYPES: Record<string, string> = { delivery: msg('Delivery'), pickup: msg('Pick up') };

/**
 * The order itself, on the screen and on paper. `lang`: the language of the paper. `narrow`: an 80 mm receipt.
 */
export function OrderDetails({ order, lang = getLanguage(), narrow = false }: { order: RestaurantOrder; lang?: Language; narrow?: boolean }) {
  const tr = (text: string, params?: Record<string, unknown>) => translate(lang, text, params);
  const { copy } = order;
  const other = order.currency !== order.currency_posted;
  // Everything of the restaurant is in its own currency; only the line of the hotel bill is in the hotel's
  const money = (value: string | null) => (value === null ? '' : formatMoney(value, order.currency));
  const when = (time: string | null) => (time ? showDate(hotelTime(time), true) : '');
  const facts: [string, ReactNode][] = [
    [tr('Restaurant'), order.restaurant],
    [tr('Order'), order.order_number],
    [tr('Ordered'), when(copy?.placed_at ?? null)],
    [tr('Table'), copy?.table || (copy && TYPES[copy.type] ? tr(TYPES[copy.type]) : '')],
    [tr('Charged to the room'), when(order.charged_at)],
    [tr('Room and guest'), [tr('Room {number}', { number: order.room }), order.guest].filter(Boolean).join(', ')],
    [tr('Bill'), order.folio_number],
    [tr('Cashier'), order.cashier],
  ];
  const figures: [string, string][] = copy ? [
    [tr('Subtotal'), copy.subtotal], [tr('Discount'), `-${copy.discount}`], [tr('Service charge'), copy.service_charge],
    [tr('Delivery fee'), copy.delivery_fee], [tr('Tax'), copy.tax], [tr('Order total'), copy.total],
  ] : [];
  const items = copy ? copy.items.map((x) => ({ ...x, qty: String(x.qty) })) : order.lines.map((x) => ({ ...x, price: '' }));
  const byItems = copy?.part.kind === 'items';
  const line = 'flex justify-between gap-3';
  const value = 'whitespace-nowrap text-right tabular-nums';
  const orderFigures = figures.filter(([, v], i) => Number(v) !== 0 || i === 0 || i === figures.length - 1).map(([name, v], i, all) => (
    <div key={name} className={clsx(line, i === all.length - 1 && 'font-semibold')}>
      <dt>{name}</dt><dd className={value}>{money(v)}</dd>
    </div>
  ));

  return (
    <div className={clsx('space-y-3 text-slate-800', narrow ? 'text-[12px] leading-4' : 'text-sm')}>
      {order.taken_back && (
        <p role="status" className="rounded-lg border-2 border-amber-500 px-3 py-2 font-semibold text-amber-900 print:border-black print:text-black">
          {tr('This charge was taken back on {date}. The guest does not pay it.', { date: when(order.taken_back.at) })}
          {(order.taken_back.reason || order.taken_back.by) && (
            <span className="block font-normal">{[order.taken_back.reason, order.taken_back.by].filter(Boolean).join(', ')}</span>
          )}
        </p>
      )}
      <dl className="space-y-1">
        {facts.filter(([, v]) => v).map(([name, v]) => (
          <div key={name} className={line}><dt className="text-slate-500 print:text-black">{name}</dt><dd className="min-w-0 break-words text-right font-medium">{v}</dd></div>
        ))}
      </dl>
      {copy && <p className="text-slate-600 print:text-black">{tr(PART[copy.part.kind], copy.part)}</p>}
      {!copy && <p className="text-amber-800 print:text-black">{lang === getLanguage() ? tServer(order.missing) : tr(order.missing)} {items.length > 0 && tr('Only the items that came with the charge are known.')}</p>}
      {items.length > 0 && (
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-y border-slate-400">
              <th className="py-1.5 font-semibold">{tr('Item ordered')}</th><th className="py-1.5 text-right font-semibold">{tr('Amount')}</th>
            </tr>
          </thead>
          <tbody>
            {items.map((x, i) => (
              <tr key={i} className="border-b border-slate-200 align-top [break-inside:avoid]">
                <td className="py-1.5 pr-3 [overflow-wrap:anywhere]">{x.name}
                  <span className="block text-xs text-slate-500 print:text-black">{x.price ? `${x.qty} × ${money(x.price)}` : `× ${x.qty}`}</span>
                </td>
                <td className={clsx('py-1.5', value)}>{money(x.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!!copy?.more && <p>{tr('{count} more items are not shown.', { count: copy.more })}</p>}
      {copy && !byItems && <dl className="space-y-1">{orderFigures}</dl>}
      <dl className="space-y-1 border-y-2 border-slate-800 py-2 [break-inside:avoid]">
        {byItems && copy.rest !== null && Number(copy.rest) !== 0 && (
          <div className={line}><dt>{tr('Tax, fees, discounts and earlier payments')}</dt><dd className={value}>{money(copy.rest)}</dd></div>
        )}
        <div className={clsx(line, other ? 'font-semibold' : 'font-bold', !narrow && !other && 'text-base')}>
          <dt>{tr('Charged to room {number}', { number: order.room })}</dt><dd className={value}>{money(order.amount)}</dd>
        </div>
        {Number(order.tax) > 0 && <div className={line}><dt>{tr('Tax in this amount')}</dt><dd className={value}>{money(order.tax)}</dd></div>}
        {other && <>
          <div className={line}><dt>{tr('Rate used for this charge')}</dt><dd className={value}>{order.rate_text}</dd></div>
          <div className={clsx(line, 'font-bold', !narrow && 'text-base')}><dt>{tr('On the hotel bill')}</dt><dd className={value}>{formatMoney(order.amount_posted, order.currency_posted)}</dd></div>
        </>}
      </dl>
      {copy && byItems && (
        <section className="[break-inside:avoid]">
          <h3 className="mb-1 font-semibold">{tr('The whole order')}</h3>
          <dl className="space-y-1 text-slate-600 print:text-black">{orderFigures}</dl>
        </section>
      )}
      {copy?.later && (
        <p className={copy.changed ? 'font-semibold text-amber-800 print:text-black' : 'text-slate-600 print:text-black'}>
          {tr('The restaurant sent this order on {date}, after the charge. It is the order as it was then.', { date: when(copy.taken_at) })}
          {copy.changed && ` ${tr('The restaurant has changed it since the charge.')}`}
        </p>
      )}
    </div>
  );
}

export function RestaurantOrderPanel({ chargeId, number, onClose }: { chargeId: number; number: string; onClose: () => void }) {
  const [order, setOrder] = useState<RestaurantOrder | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setOrder(null);
    setError('');
    try {
      setOrder(await restaurantOrder.get(chargeId));
    } catch (err) {
      setError(apiErrorMessage(err, t('The order could not be loaded.')));
    }
  }, [chargeId]);
  useEffect(() => { load(); }, [load]);

  return (
    <SlideOver open onClose={onClose} icon={ReceiptPercentIcon} title={t('Restaurant order')} subtitle={number}
      footer={<>
        <button type="button" onClick={onClose} className={btnSecondary}>{t('Close')}</button>
        {order && <Link href={`/restaurant-charges/${chargeId}/copy`} className={btnPrimary}><PrinterIcon className="h-4 w-4" />{' '}{t('Print copy')}</Link>}
      </>}>
      {error && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
      {!order && !error && <p role="status" className="text-sm text-slate-500">{t('Loading the order…')}</p>}
      {order && <OrderDetails order={order} />}
      {(error || order?.again) && <button type="button" onClick={load} className={btnSecondary}>{t('Try again')}</button>}
    </SlideOver>
  );
}
