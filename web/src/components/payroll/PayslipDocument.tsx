'use client';

/**
 * A payslip as printed, from the same document the PDF is made of
 * (backend/apps/payroll/documents.py). `lang` is chosen when printing.
 */
import { ReactNode } from 'react';
import { formatMoney } from '@/lib/format';
import { Language, translate } from '@/lib/i18n';

interface Line { label: string; name: string; note: string; values: Record<string, string>; amount: string }
export interface PayslipDoc {
  id: number; run: number; status: string; final: boolean; year: number; month: string; currency: string;
  hotel: { name: string; address: string[]; phone?: string; email?: string; tin?: string };
  /** What the numbers are called where the pay run was made for; missing on old servers. */
  labels?: { tin: string; pension: string; student_loan: string };
  employee: {
    name: string; number: string; job_title: string; department: string; tin: string; nssf_number: string; student_loan_number: string;
  };
  pay_method: string; account: string;
  /** What was agreed in another currency, what it became, and the rate(s); missing on old servers. */
  agreed?: {
    label: string; name: string; per: string; note: string; values: Record<string, string>; currency: string; amount: string; shillings: string;
  }[];
  rates?: string[];
  earnings: Line[]; deductions: Line[]; employer: Line[];
  gross: string; taxable: string; total_deductions: string; net: string; paid_on: string; reference: string;
}

function Fact({ label, value }: { label: string; value?: ReactNode }) {
  return value ? <p className="[overflow-wrap:anywhere]"><span className="font-semibold">{label}</span> {value}</p> : null;
}

const num = 'whitespace-nowrap py-1.5 pl-3 text-right align-top tabular-nums';

export default function PayslipDocument({ doc, lang }: { doc: PayslipDoc; lang: Language }) {
  const tr = (text: string, params?: Record<string, unknown>) => translate(lang, text, params);
  const money = (value: string) => formatMoney(value, doc.currency);
  const { hotel, employee: who } = doc;
  const called = doc.labels ?? { tin: 'TIN:', pension: 'NSSF no.:', student_loan: 'HESLB no.:' };

  const table = (title: string, lines: Line[], total?: [string, string], hint?: string) => (
    <section className="mt-5 [break-inside:avoid]">
      <table className="w-full border-collapse">
        <thead><tr className="border-b border-slate-400 bg-slate-100 text-left"><th colSpan={2} className="px-2 py-1.5 font-semibold">{title}</th></tr></thead>
        <tbody>
          {lines.map((x, i) => (
            <tr key={i} className="border-b border-slate-200">
              <td className="px-2 py-1.5 [overflow-wrap:anywhere]">
                {[x.label && tr(x.label), x.name].filter(Boolean).join(' · ')}
                {x.note && <span className="block text-xs text-slate-500">{tr(x.note, x.values)}</span>}
              </td>
              <td className={`${num} pr-2`}>{money(x.amount)}</td>
            </tr>
          ))}
          {total && <tr className="font-bold"><td className="px-2 py-1.5">{total[0]}</td><td className={`${num} pr-2`}>{money(total[1])}</td></tr>}
        </tbody>
      </table>
      {hint && <p className="px-2 pt-1 text-xs text-slate-500">{hint}</p>}
    </section>
  );

  return (
    <article lang={lang} className="mx-auto max-w-[210mm] bg-white p-4 text-[13px] leading-5 text-slate-800 sm:p-8 print:max-w-none print:p-0">
      <header className="flex items-start justify-between gap-6">
        <div className="min-w-0">
          <h1 className="text-xl font-bold text-slate-900">{hotel.name}</h1>
          {hotel.address.map((line) => <p key={line}>{line}</p>)}
          <Fact label={tr('Phone:')} value={hotel.phone} />
          <Fact label={tr('Email:')} value={hotel.email} />
          <Fact label={tr(called.tin)} value={hotel.tin} />
        </div>
        <div className="text-right">
          <p className="text-xl font-bold uppercase text-slate-900">{tr('Payslip')}</p>
          <Fact label={tr('Month:')} value={`${tr(doc.month)} ${doc.year}`} />
        </div>
      </header>
      {!doc.final && <p className="mt-4 border border-amber-400 px-3 py-2 font-semibold text-amber-800">{tr('Draft')}: {tr('This pay is not approved yet.')}</p>}
      <section className="mt-6 grid gap-4 sm:grid-cols-2 print:grid-cols-2">
        <div>
          <p className="text-xs text-slate-500">{tr('Employee')}</p>
          <p className="font-semibold">{who.name}</p>
          <Fact label={tr('Staff no.:')} value={who.number} />
          <Fact label={tr('Job:')} value={who.job_title} />
          <Fact label={tr('Department:')} value={who.department} />
        </div>
        <div>
          <Fact label={tr(called.tin)} value={who.tin} />
          <Fact label={tr(called.pension)} value={who.nssf_number} />
          <Fact label={tr(called.student_loan)} value={who.student_loan_number} />
          <Fact label={tr('Paid by:')} value={[tr(doc.pay_method), doc.account].filter(Boolean).join(' · ')} />
          <Fact label={tr('Paid on:')} value={doc.paid_on} />
          <Fact label={tr('Reference:')} value={doc.reference} />
        </div>
      </section>
      {!!doc.agreed?.length && (
        <section className="mt-5 [break-inside:avoid]">
          <table className="w-full border-collapse">
            <thead><tr className="border-b border-slate-400 bg-slate-100 text-left"><th colSpan={2} className="px-2 py-1.5 font-semibold">{tr('Agreed in another currency')}</th></tr></thead>
            <tbody>
              {doc.agreed.map((x, i) => (
                <tr key={i} className="border-b border-slate-200">
                  <td className="px-2 py-1.5 [overflow-wrap:anywhere]">
                    {[x.label && tr(x.label), x.name, x.per && tr(x.per)].filter(Boolean).join(' · ')}
                    {x.note && <span className="block text-xs text-slate-500">{tr(x.note, x.values)}</span>}
                  </td>
                  <td className="py-1.5 pl-3 pr-2 text-right align-top tabular-nums">
                    <span className="inline-block whitespace-nowrap">{formatMoney(x.amount, x.currency)}</span>{' '}
                    <span className="inline-block whitespace-nowrap">= {money(x.shillings)}</span>
                  </td>
                </tr>
              ))}
              <tr><td colSpan={2} className="px-2 py-1.5">{tr('Exchange rate:')} {doc.rates?.join('; ')}</td></tr>
            </tbody>
          </table>
        </section>
      )}
      {table(tr('Earnings'), doc.earnings, [tr('Gross pay'), doc.gross])}
      {table(tr('Deductions'), doc.deductions, [tr('Total deductions'), doc.total_deductions])}
      <div className="mt-4 flex items-center justify-between gap-4 border border-slate-400 bg-slate-100 px-3 py-2 text-lg font-bold [break-inside:avoid]">
        <span>{tr('Net pay')}</span><span className="whitespace-nowrap">{money(doc.net)}</span>
      </div>
      <p className="mt-1 text-xs text-slate-500">{tr('Taxable pay')} {money(doc.taxable)}</p>
      {table(tr('Paid by the employer'), doc.employer, undefined, tr('Not taken from the pay.'))}
      <p className="mt-10">{tr('Received by')} <span className="inline-block w-56 border-b border-slate-400" /></p>
    </article>
  );
}
