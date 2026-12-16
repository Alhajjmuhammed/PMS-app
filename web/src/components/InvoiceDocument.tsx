'use client';

/**
 * The guest's bill / invoice as printed. Everything comes from the server's document
 * (backend/apps/billing/documents.py), the same one the PDF is made from; details the
 * hotel has not filled in are left out.
 */
import { ReactNode } from 'react';
import { formatMoney } from '@/lib/format';
import { Language, translate } from '@/lib/i18n';

export interface BillDocument {
  title: string;
  number: string;
  invoice_id: number | null;
  status: string;
  date: string;
  due_date: string;
  folio_id: number;
  folio_number: string;
  currency: string;
  hotel: {
    name: string; address: string[]; phone?: string; email?: string; website?: string; tin?: string; vrn?: string;
    /** Zanzibar, when the hotel has typed one. */
    zra_number?: string;
  };
  /** What the numbers are called where the hotel is; missing on old servers. */
  labels?: { tin: string; vrn: string };
  bill_to: { name: string; address: string[]; tin?: string; guest?: string };
  stay: { rooms: string[]; check_in: string; check_out: string; confirmation_number: string } | null;
  lines: { date: string; description: string; quantity: string; unit_price: string; amount: string; note?: string;
    /** the description of a restaurant line as a text with its values, for the language of the bill */
    words?: { text: string; values: Record<string, string> } }[];
  /** Charges before discounts and the discounts (below zero); '' without a discount. */
  charges_total: string;
  discount_total: string;
  subtotal: string;
  taxes: { name: string; rate: string | null; taxable: string; amount: string;
    /** A tax per person: how many guest nights at which amount. */
    detail?: { text: string; values: Record<string, string> } }[];
  tax_total: string;
  total: string;
  /** The same amounts in the second currency the hotel takes; null without one. */
  second: { currency: string; rate_text: string; total: string; balance: string } | null;
  payments: {
    date: string; method: string; reference: string; amount: string; status: string;
    /** Part of what was paid (not a voided payment). */
    counts: boolean;
    refund: boolean;
    /** What was handed over or given back, when that was another currency. */
    received: { currency: string; amount: string; rate_text: string } | null;
  }[];
  /** Received minus given back. */
  paid: string;
  refunded: string;
  balance: string;
  invoiced_total: string;
  fiscal_receipts: { number: string; code: string; date: string; url: string; label?: string }[];
  /** Who gives the fiscal receipt of the restaurant's charges; only on a bill that has some. */
  restaurant_receipt?: string;
  /** "This is not a fiscal receipt." until a fiscal receipt is recorded. */
  not_fiscal: string;
}

function Fact({ label, value }: { label: string; value?: ReactNode }) {
  if (!value) return null;
  return <p><span className="font-semibold">{label}</span> {value}</p>;
}

const th = 'py-2 font-semibold';
const num = 'text-right whitespace-nowrap tabular-nums';
/** Left out on a phone screen, where the quantity and the amount say enough; the paper has it. */
const wide = 'max-sm:hidden print:table-cell';

/** `lang` is the guest's language, chosen when printing - not the one the user works in. */
export default function InvoiceDocument({ doc, lang = 'en' }: { doc: BillDocument; lang?: Language }) {
  const tr = (text: string, params?: Record<string, unknown>) => translate(lang, text, params);
  const money = (value: string) => formatMoney(value, doc.currency);
  const { hotel, bill_to: to, stay } = doc;
  const { second } = doc;
  const called = doc.labels ?? { tin: 'TIN:', vrn: 'VRN:' };
  const balance = Number(doc.balance);
  const inSecond = (value: string) => formatMoney(Math.abs(Number(value)), second?.currency);
  const totals: [string, string, boolean][] = [
    ...(doc.discount_total ? [
      [tr('Charges'), money(doc.charges_total), false], [tr('Discount'), money(doc.discount_total), false],
    ] as [string, string, boolean][] : []),
    [tr('Subtotal'), money(doc.subtotal), false],
    ...doc.taxes.map((x): [string, string, boolean] => [
      x.detail ? `${tr(x.name)}: ${tr(x.detail.text, x.detail.values)}`
        : tr('{name} on {amount}', { name: `${tr(x.name)}${x.rate ? ` ${x.rate}%` : ''}`, amount: money(x.taxable) }), money(x.amount), false]),
    ...(doc.taxes.length > 1 ? [[tr('Total tax'), money(doc.tax_total), false] as [string, string, boolean]] : []),
    [tr('Total'), money(doc.total), true],
    ...(second ? [[tr('Total in {currency} ({rate})', { currency: second.currency, rate: second.rate_text }), inSecond(second.total), false] as [string, string, boolean]] : []),
    [tr('Paid'), money(String(Number(doc.paid) + Number(doc.refunded || 0))), false],
    ...(doc.refunded ? [[tr('Refunded'), money(String(-Number(doc.refunded))), false] as [string, string, boolean]] : []),
    [tr(balance < 0 ? 'The hotel owes the guest' : 'Balance due'), money(String(Math.abs(balance))), true],
    ...(second && balance !== 0 ? [[tr('In {currency}', { currency: second.currency }), inSecond(second.balance), false] as [string, string, boolean]] : []),
  ];

  return (
    <article lang={lang} className="mx-auto max-w-[210mm] bg-white p-4 text-[13px] leading-5 text-slate-800 sm:p-8 print:max-w-none print:p-0">
      <header className="flex items-start justify-between gap-6">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{hotel.name}</h1>
          {hotel.address.map((line) => <p key={line}>{line}</p>)}
          <Fact label={tr('Phone:')} value={hotel.phone} />
          <Fact label={tr('Email:')} value={hotel.email} />
          <Fact label={tr('Website:')} value={hotel.website} />
          <Fact label={tr(called.tin)} value={hotel.tin} />
          <Fact label={tr(called.vrn)} value={hotel.vrn} />
          <Fact label={tr('ZRA no.:')} value={hotel.zra_number} />
        </div>
        <div className="text-right">
          <p className="text-xl font-bold uppercase text-slate-900">{tr(doc.title)}</p>
          <Fact label={tr('{title} no.:', { title: tr(doc.title) })} value={doc.number} />
          <Fact label={tr('Date:')} value={doc.date} />
          <Fact label={tr('Due date:')} value={doc.due_date} />
          <Fact label={tr('Folio:')} value={doc.folio_number} />
        </div>
      </header>

      <section className="mt-6 flex items-start justify-between gap-6">
        <div>
          <p className="text-xs text-slate-500">{tr('Bill to')}</p>
          <p className="font-semibold">{to.name}</p>
          {to.address.map((line) => <p key={line}>{line}</p>)}
          <Fact label={tr(called.tin)} value={to.tin} />
          <Fact label={tr('Guest:')} value={to.guest} />
        </div>
        {stay && (
          <div className="text-right">
            <p className="text-xs text-slate-500">{tr('Stay')}</p>
            <Fact label={tr('Room:')} value={stay.rooms.join(', ')} />
            <Fact label={tr('Check-in:')} value={stay.check_in} />
            <Fact label={tr('Check-out:')} value={stay.check_out} />
            <Fact label={tr('Booking:')} value={stay.confirmation_number} />
          </div>
        )}
      </section>

      <table className="mt-6 w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-400">
            <th className={`${th} pr-3`}>{tr('Date')}</th>
            <th className={th}>{tr('Description')}</th>
            <th className={`${th} ${num} px-3`}>{tr('Qty')}</th>
            <th className={`${th} ${num} ${wide} px-3`}>{tr('Unit price')}</th>
            <th className={`${th} ${num}`}>{tr('Amount')}</th>
          </tr>
        </thead>
        <tbody>
          {doc.lines.map((line, i) => (
            <tr key={i} className="border-b border-slate-200 align-top [break-inside:avoid]">
              <td className="whitespace-nowrap py-1.5 pr-3">{line.date}</td>
              <td className="py-1.5">
                {line.words ? tr(line.words.text, line.words.values) : line.description}
                {line.note && <span className="block text-xs text-slate-500">{tr(line.note)}</span>}
              </td>
              <td className={`py-1.5 px-3 ${num}`}>{line.quantity}</td>
              <td className={`py-1.5 px-3 ${num} ${wide}`}>{money(line.unit_price)}</td>
              <td className={`py-1.5 ${num}`}>{money(line.amount)}</td>
            </tr>
          ))}
          {doc.lines.length === 0 && <tr><td colSpan={5} className="py-3 text-slate-500">{tr('No charges')}</td></tr>}
        </tbody>
      </table>

      <table className="ml-auto mt-3 [break-inside:avoid]">
        <tbody>
          {totals.map(([label, value, strong]) => (
            <tr key={label} className={strong ? 'border-t border-slate-400 font-bold' : ''}>
              <td className="py-1 pr-6 text-right">{label}</td>
              <td className={`py-1 ${num}`}>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {doc.payments.length > 0 && (
        <section className="mt-5 [break-inside:avoid]">
          <p className="font-semibold">{tr('Payments')}</p>
          <table className="mt-1 w-full">
            <tbody>
              {doc.payments.map((p, i) => (
                <tr key={i} className="border-b border-slate-200">
                  <td className="py-1 pr-3 align-top sm:whitespace-nowrap">{p.date}</td>
                  <td className="py-1 pr-3 align-top">
                    {p.refund && `${tr('Refund')} · `}{p.method.split(' · ').map((x) => tr(x)).join(' · ')}{p.status && ` (${tr(p.status)})`}
                    {p.received && (
                      <span className="block text-xs text-slate-500">
                        {tr(p.refund ? 'Given back {amount} ({rate})' : 'Received {amount} ({rate})', {
                          amount: formatMoney(Math.abs(Number(p.received.amount)), p.received.currency), rate: p.received.rate_text,
                        })}
                      </span>
                    )}
                  </td>
                  <td className="py-1 pr-3 align-top [overflow-wrap:anywhere]">{p.reference}</td>
                  <td className={`py-1 align-top ${num} ${p.counts ? '' : 'text-slate-400 line-through'}`}>{money(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="mt-5 [break-inside:avoid]">
        {doc.fiscal_receipts.map((r) => (
          <div key={`${r.number}/${r.code}`}>
            <p>
              <b>{tr(r.label ?? 'TRA receipt no.:')}</b> {r.number} <b className="ml-3">{tr('Verification code:')}</b> {r.code}{' '}
              <b className="ml-3">{tr('Date:')}</b> {r.date}
            </p>
            {r.url && <p className="break-all text-xs text-slate-600">{r.url}</p>}
          </div>
        ))}
        {doc.restaurant_receipt && <p className="text-xs text-slate-600">{tr(doc.restaurant_receipt)}</p>}
        {doc.not_fiscal && <p className="font-semibold">{tr(doc.not_fiscal)}</p>}
      </section>

      {doc.invoiced_total && (
        <p className="mt-4 text-xs text-slate-600">
          {tr('This invoice was made for {amount}. The bill has changed since; the amounts above are the current ones.', { amount: money(doc.invoiced_total) })}
        </p>
      )}
    </article>
  );
}
