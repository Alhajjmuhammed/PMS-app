'use client';

/** What the connected restaurants charged to rooms, with totals, a file, and the comparison with the restaurant's own list. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { format, startOfMonth } from 'date-fns';
import { ReceiptPercentIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  EmptyState, LoadingState, PageBody, PageHeader, StatCard, StatGrid, TableCard, btnPrimary, btnSecondary, inputClass,
  labelClass, stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { OrderNumber, RestaurantOrderPanel } from '@/components/billing/RestaurantOrder';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { t, tServer } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';
import { Difference, Statement, restaurantLink } from '@/lib/restaurantLink';

const when = (time: string) => {
  const at = new Date(time);
  return Number.isNaN(at.getTime()) ? '' : showDate(hotelTime(time), true);
};
const moneyOr = (amount: string | null, currency: string) => (amount === null ? t('Not there') : formatMoney(amount, currency));

export default function RestaurantChargesPage() {
  const [days, setDays] = useState({ from: format(startOfMonth(hotelTime()), 'yyyy-MM-dd'), to: format(hotelTime(), 'yyyy-MM-dd') });
  const [link, setLink] = useState('');
  const [data, setData] = useState<Statement | null>(null);
  const [error, setError] = useState('');
  const [found, setFound] = useState<{ name: string; differences: Difference[]; matched: number; error: string }[] | null>(null);
  const [busy, setBusy] = useState('');
  const [order, setOrder] = useState<{ id: number; number: string } | null>(null);

  const closeOrder = useCallback(() => setOrder(null), []);

  const asking = useLatest();
  const load = useCallback(async () => {
    const current = asking();
    setError('');
    setFound(null);
    if (!days.from || !days.to) return;
    try {
      const statement = await restaurantLink.statement({ ...days, link: link || undefined });
      if (current()) setData(statement);
    } catch (err) {
      if (!current()) return;
      setData(null);
      setError(apiErrorMessage(err, t('Could not load the charges.')));
    }
  }, [days, link, asking]);
  useEffect(() => { load(); }, [load]);

  const download = async () => {
    setBusy('file');
    setError('');
    try {
      const url = URL.createObjectURL(await restaurantLink.statementFile({ ...days, link: link || undefined }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `restaurant_charges_${days.from}_${days.to}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError(t('The file could not be made.'));
    } finally {
      setBusy('');
    }
  };

  const asked = (data?.links ?? []).filter((l) => l.connected && (!link || String(l.id) === link));
  const compare = async () => {
    setBusy('compare');
    setFound(null);
    const results = [];
    for (const l of asked) {
      try {
        results.push({ name: l.name, error: '', ...(await restaurantLink.differences(l.id, days.from, days.to)) });
      } catch (err) {
        results.push({ name: l.name, differences: [], matched: 0, error: apiErrorMessage(err, t('The restaurant could not be asked.')) });
      }
    }
    setFound(results);
    setBusy('');
  };

  return (
    <Layout title={t('Restaurant charges')}>
      <PageBody>
        <PageHeader icon={ReceiptPercentIcon} title={t('Restaurant charges')} subtitle={t('Restaurant orders on the bills of hotel guests')}
          actions={data && <>
            <button type="button" onClick={download} disabled={!!busy} className={btnSecondary}>{busy === 'file' ? t('Making the file…') : t('Export CSV')}</button>
            {asked.length > 0 && (
              <button type="button" onClick={compare} disabled={!!busy} className={btnPrimary}>{busy === 'compare' ? t('Checking…') : t('Check differences')}</button>
            )}
          </>} />
        <div className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:grid-cols-3">
          <label className="block"><span className={labelClass}>{t('From')}</span>
            <input type="date" value={days.from} max={days.to} className={inputClass} onChange={(e) => setDays({ ...days, from: e.target.value })} /></label>
          <label className="block"><span className={labelClass}>{t('To')}</span>
            <input type="date" value={days.to} min={days.from} className={inputClass} onChange={(e) => setDays({ ...days, to: e.target.value })} /></label>
          {(data?.links.length ?? 0) > 1 || link ? (
            <label className="col-span-2 block sm:col-span-1"><span className={labelClass}>{t('Restaurant')}</span>
              <select value={link} className={inputClass} onChange={(e) => setLink(e.target.value)}>
                <option value="">{t('All restaurants')}</option>
                {data?.links.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select></label>
          ) : null}
        </div>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {!data && !error && <LoadingState />}

        {found?.map((r, n) => (
          <section key={n} role="status" className={clsx('rounded-2xl border p-4 text-sm',
            r.error || r.differences.length ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-emerald-200 bg-emerald-50 text-emerald-800')}>
            <p className="font-semibold">{r.name}</p>
            {r.error ? <p className="mt-1">{r.error}</p> : r.differences.length === 0
              ? <p className="mt-1">{t('No differences. The same on both sides: {count}.', { count: r.matched })}</p> : <>
                <p className="mt-1">{t('To look at: {count}. The same on both sides: {same}.', { count: r.differences.length, same: r.matched })}</p>
                <ul className="mt-3 divide-y divide-amber-200">
                  {r.differences.map((d) => (
                    <li key={d.key} className="py-2">
                      <p className="font-medium">{[t('Order {number}', { number: d.order_number || d.key }), d.room && t('Room {number}', { number: d.room }), d.guest].filter(Boolean).join(' · ')}</p>
                      <p>{tServer(d.text)}</p>
                      <p className="text-xs">{when(d.at)} · {t('Hotel')}: {moneyOr(d.hotel_amount, d.currency)} · {t('Restaurant')}: {moneyOr(d.restaurant_amount, d.currency)}</p>
                    </li>
                  ))}
                </ul>
              </>}
          </section>
        ))}

        {data && <>
          <StatGrid cols={3}>
            <StatCard label={t('Charged to rooms')} value={formatMoney(data.total, data.currency)} />
            <StatCard label={t('Taken back')} value={formatMoney(data.taken_back, data.currency)} tone="amber" />
            <StatCard label={t('On the bills')} value={formatMoney(data.net_total, data.currency)} tone="brand" hint={t('Not part of the hotel revenue')} />
          </StatGrid>
          {data.other_totals?.map((o) => (
            <p key={o.currency} className="rounded-2xl border border-slate-100 bg-white p-4 text-sm text-slate-700 shadow-sm">
              {t('Before, in {currency}: charged {total}, taken back {back}, on the bills {net}. It is not part of the totals above.', {
                currency: o.currency, total: formatMoney(o.total, o.currency), back: formatMoney(o.taken_back, o.currency), net: formatMoney(o.net_total, o.currency) })}
            </p>
          ))}
          <TableCard>
            {data.charges.length === 0 ? (
              <EmptyState icon={ReceiptPercentIcon} title={t('No restaurant charges on these days')} />
            ) : (
              <table className="w-full text-sm">
                <thead className={stackHead}>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Date')}</th><th className={thClass}>{t('Order')}</th><th className={thClass}>{t('Room and guest')}</th>
                    <th className={thClass}>{t('Bill')}</th><th className={clsx(thClass, 'text-right')}>{t('Amount')}</th><th className={thClass}>{t('Status')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {data.charges.map((c) => (
                    <tr key={c.id} className={clsx(trClass, stackRow)}>
                      <td className={clsx(tdClass, stackCell, 'whitespace-nowrap text-slate-500')}>{when(c.at)}</td>
                      <td className={clsx(tdClass, stackCell)}>
                        <OrderNumber text={c.order_number} number={c.order_number} onOpen={() => setOrder({ id: c.id, number: c.order_number })} />
                        <span className="block text-xs text-slate-500">{c.outlet || c.restaurant}{c.cashier && `, ${c.cashier}`}</span>
                      </td>
                      <td className={clsx(tdClass, stackCell, 'text-slate-700')}>{t('Room {number}', { number: c.room })}, {c.guest}</td>
                      <td className={clsx(tdClass, stackCell)}>
                        {c.folio_id ? <Link href={`/billing/${c.folio_id}`} className="font-medium text-brand-600 hover:underline">{c.folio_number}</Link> : c.folio_number}
                      </td>
                      <td className={clsx(tdClass, stackCell, 'whitespace-nowrap sm:text-right')}>
                        <span className={clsx('font-semibold', c.reversed ? 'text-slate-400 line-through' : 'text-slate-900')}>{formatMoney(c.amount_posted, c.currency_posted)}</span>
                        {c.currency !== c.currency_posted && <span className="block text-xs text-slate-500">{formatMoney(c.amount, c.currency)}{c.rate_text && ` · ${c.rate_text}`}</span>}
                      </td>
                      <td className={clsx(tdClass, stackCell)}>
                        <span className={clsx('rounded-full px-2 py-0.5 text-xs font-bold', c.reversed ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-700')}>
                          {c.reversed ? t('Taken back') : t('On the bill')}
                        </span>
                        {c.reversed && (c.reverse_reason || c.reversed_by) && (
                          <span className="mt-1 block text-xs text-slate-500">{[c.reverse_reason, c.reversed_by].filter(Boolean).join(', ')}</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </TableCard>
        </>}
        {order && <RestaurantOrderPanel chargeId={order.id} number={order.number} onClose={closeOrder} />}
      </PageBody>
    </Layout>
  );
}
