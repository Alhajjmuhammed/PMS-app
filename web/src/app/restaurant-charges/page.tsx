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
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { Difference, Statement, restaurantLink } from '@/lib/restaurantLink';

const when = (time: string) => {
  const at = new Date(time);
  return Number.isNaN(at.getTime()) ? '' : format(hotelTime(time), 'dd MMM yyyy, HH:mm');
};
const moneyOr = (amount: string | null, currency: string) => (amount === null ? 'Not there' : formatMoney(amount, currency));

export default function RestaurantChargesPage() {
  const [days, setDays] = useState({ from: format(startOfMonth(hotelTime()), 'yyyy-MM-dd'), to: format(hotelTime(), 'yyyy-MM-dd') });
  const [link, setLink] = useState('');
  const [data, setData] = useState<Statement | null>(null);
  const [error, setError] = useState('');
  const [found, setFound] = useState<{ name: string; differences: Difference[]; matched: number; error: string }[] | null>(null);
  const [busy, setBusy] = useState('');

  const load = useCallback(async () => {
    setError('');
    setFound(null);
    if (!days.from || !days.to) return;
    try {
      setData(await restaurantLink.statement({ ...days, link: link || undefined }));
    } catch (err) {
      setData(null);
      setError(apiErrorMessage(err, 'Could not load the charges.'));
    }
  }, [days, link]);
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
      setError('The file could not be made.');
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
        results.push({ name: l.name, differences: [], matched: 0, error: apiErrorMessage(err, 'The restaurant could not be asked.') });
      }
    }
    setFound(results);
    setBusy('');
  };

  return (
    <Layout title="Restaurant charges">
      <PageBody>
        <PageHeader icon={ReceiptPercentIcon} title="Restaurant charges" subtitle="Restaurant orders on the bills of hotel guests"
          actions={data && <>
            <button type="button" onClick={download} disabled={!!busy} className={btnSecondary}>{busy === 'file' ? 'Making the file…' : 'Export CSV'}</button>
            {asked.length > 0 && (
              <button type="button" onClick={compare} disabled={!!busy} className={btnPrimary}>{busy === 'compare' ? 'Checking…' : 'Check differences'}</button>
            )}
          </>} />
        <div className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:grid-cols-3">
          <label className="block"><span className={labelClass}>From</span>
            <input type="date" value={days.from} max={days.to} className={inputClass} onChange={(e) => setDays({ ...days, from: e.target.value })} /></label>
          <label className="block"><span className={labelClass}>To</span>
            <input type="date" value={days.to} min={days.from} className={inputClass} onChange={(e) => setDays({ ...days, to: e.target.value })} /></label>
          {(data?.links.length ?? 0) > 1 || link ? (
            <label className="col-span-2 block sm:col-span-1"><span className={labelClass}>Restaurant</span>
              <select value={link} className={inputClass} onChange={(e) => setLink(e.target.value)}>
                <option value="">All restaurants</option>
                {data?.links.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select></label>
          ) : null}
        </div>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {!data && !error && <LoadingState />}

        {found?.map((r) => (
          <section key={r.name} role="status" className={clsx('rounded-2xl border p-4 text-sm',
            r.error || r.differences.length ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-emerald-200 bg-emerald-50 text-emerald-800')}>
            <p className="font-semibold">{r.name}</p>
            {r.error ? <p className="mt-1">{r.error}</p> : r.differences.length === 0
              ? <p className="mt-1">No differences. {r.matched} {r.matched === 1 ? 'charge is' : 'charges are'} the same on both sides.</p> : <>
                <p className="mt-1">{r.differences.length} to look at, {r.matched} the same on both sides.</p>
                <ul className="mt-3 divide-y divide-amber-200">
                  {r.differences.map((d) => (
                    <li key={d.key} className="py-2">
                      <p className="font-medium">Order {d.order_number || d.key}{d.room && `, room ${d.room}`}{d.guest && `, ${d.guest}`}</p>
                      <p>{d.text}</p>
                      <p className="text-xs">{when(d.at)} · Hotel: {moneyOr(d.hotel_amount, d.currency)} · Restaurant: {moneyOr(d.restaurant_amount, d.currency)}</p>
                    </li>
                  ))}
                </ul>
              </>}
          </section>
        ))}

        {data && <>
          <StatGrid cols={3}>
            <StatCard label="Charged" value={formatMoney(data.total, data.currency)} />
            <StatCard label="Taken back" value={formatMoney(data.taken_back, data.currency)} tone="amber" />
            <StatCard label="On the bills" value={formatMoney(data.net_total, data.currency)} tone="brand" hint="Not revenue of the hotel" />
          </StatGrid>
          <TableCard>
            {data.charges.length === 0 ? (
              <EmptyState icon={ReceiptPercentIcon} title="No restaurant charges on these days" />
            ) : (
              <table className="w-full text-sm">
                <thead className={stackHead}>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Date</th><th className={thClass}>Order</th><th className={thClass}>Room and guest</th>
                    <th className={thClass}>Bill</th><th className={clsx(thClass, 'text-right')}>Amount</th><th className={thClass}>State</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {data.charges.map((c) => (
                    <tr key={c.id} className={clsx(trClass, stackRow)}>
                      <td className={clsx(tdClass, stackCell, 'whitespace-nowrap text-slate-500')}>{when(c.at)}</td>
                      <td className={clsx(tdClass, stackCell)}>
                        <span className="block break-words font-medium text-slate-800">{c.order_number}</span>
                        <span className="block text-xs text-slate-500">{c.outlet || c.restaurant}{c.cashier && `, ${c.cashier}`}</span>
                      </td>
                      <td className={clsx(tdClass, stackCell, 'text-slate-700')}>Room {c.room}, {c.guest}</td>
                      <td className={clsx(tdClass, stackCell)}>
                        {c.folio_id ? <Link href={`/billing/${c.folio_id}`} className="font-medium text-brand-600 hover:underline">{c.folio_number}</Link> : c.folio_number}
                      </td>
                      <td className={clsx(tdClass, stackCell, 'whitespace-nowrap sm:text-right')}>
                        <span className={clsx('font-semibold', c.reversed ? 'text-slate-400 line-through' : 'text-slate-900')}>{formatMoney(c.amount_posted, c.currency_posted)}</span>
                        {c.currency !== c.currency_posted && <span className="block text-xs text-slate-500">{formatMoney(c.amount, c.currency)}</span>}
                      </td>
                      <td className={clsx(tdClass, stackCell)}>
                        <span className={clsx('rounded-full px-2 py-0.5 text-xs font-bold', c.reversed ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-700')}>
                          {c.reversed ? 'Taken back' : 'On the bill'}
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
      </PageBody>
    </Layout>
  );
}
