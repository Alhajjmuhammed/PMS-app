'use client';

/** Payroll lists per month for the hotel and its accountant: on screen, printed or as CSV. */
import { useEffect, useState } from 'react';
import clsx from 'clsx';
import { ArrowLeftIcon, ChartBarIcon, DocumentArrowDownIcon, PrinterIcon } from '@heroicons/react/24/outline';
import { MonthSelect, Notice, PayrollPage, download, useToast } from '@/components/payroll/parts';
import {
  EmptyState, LoadingState, TableCard, Tabs, btnPrimary, btnSecondary, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { msg, t } from '@/lib/i18n';
import { toLocalDateString } from '@/lib/dates';
import { PAYROLL, monthName } from '@/lib/payroll';

interface Report {
  kind: string; title: string; period: string; note: string; currency: string; found: boolean;
  columns: { key: string; label: string; money: boolean }[]; rows: Record<string, string>[]; totals: Record<string, string>;
}
const KINDS = [
  { key: 'summary', label: msg('Summary') }, { key: 'paye', label: msg('PAYE') }, { key: 'nssf', label: msg('NSSF') }, { key: 'sdl', label: msg('SDL') },
  { key: 'wcf', label: msg('WCF') }, { key: 'heslb', label: msg('HESLB') }, { key: 'departments', label: msg('Departments') }, { key: 'year', label: msg('Year to date') },
] as const;
type Kind = (typeof KINDS)[number]['key'];

function ReportTable({ report }: { report: Report }) {
  // whole shillings; the currency is named once, under the table
  const money = (value: string) => Number(value).toLocaleString('en-US', { maximumFractionDigits: 0 });
  return (
    <table className="w-full text-sm print:text-[10px]">
      <thead>
        <tr className={theadRowClass}>
          {report.columns.map((c) => <th key={c.key} className={clsx(thClass, '!px-2.5 print:!px-1.5', c.money && 'text-right')}>{t(c.label)}</th>)}
        </tr>
      </thead>
      <tbody className={tbodyClass}>
        {report.rows.map((row, i) => (
          <tr key={i} className={trClass}>
            {report.columns.map((c) => (
              <td key={c.key} className={clsx(tdClass, '!px-2.5 print:!px-1.5 print:py-1', c.money && 'whitespace-nowrap text-right tabular-nums')}>
                {c.money ? money(row[c.key]) : (c.key === 'name' ? t(row[c.key]) : row[c.key]) || '—'}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr className="border-t border-slate-300 font-semibold">
          {report.columns.map((c, i) => (
            <td key={c.key} className={clsx(tdClass, '!px-2.5 print:!px-1.5', c.money && 'whitespace-nowrap text-right tabular-nums')}>
              {c.money ? money(report.totals[c.key]) : i === 0 ? t('Total') : ''}
            </td>
          ))}
        </tr>
      </tfoot>
    </table>
  );
}

export default function PayrollReportsPage() {
  const { user, actingProperty } = useAuth();
  const [kind, setKind] = useState<Kind>('summary');
  const [month, setMonth] = useState(() => `${toLocalDateString().slice(0, 7)}-01`);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [paper, setPaper] = useState(false);
  const [toast, show] = useToast();

  // Open on the last month that has something to show.
  useEffect(() => {
    api.get(`${PAYROLL}runs/`).then(({ data }) => {
      const last = data.find((r: { status: string }) => ['APPROVED', 'PAID'].includes(r.status));
      if (last) setMonth(last.month);
    }, () => undefined);
  }, []);
  useEffect(() => {
    let current = true;
    setReport(null);
    setError('');
    api.get<Report>(`${PAYROLL}reports/${kind}/`, { params: { month } }).then(
      (r) => { if (current) setReport(r.data); },
      (err) => { if (current) setError(apiErrorMessage(err, t('The list could not be loaded.'))); });
    return () => { current = false; };
  }, [kind, month]);

  const csv = () => download(`${PAYROLL}reports/${kind}/`, { month, file: 'csv' }, `payroll_${kind}_${month.slice(0, 7)}.csv`, 'text/csv')
    .catch((err) => show(apiErrorMessage(err, t('Download failed')), false));
  const period = kind === 'year' ? t('{year}, up to {month}', { year: month.slice(0, 4), month: monthName(month) }) : monthName(month);
  const heading = report && `${t(report.title)} · ${period}`;

  if (paper && report) {
    return (
      <div className="min-h-screen bg-white">
        <style>{'@page { size: A4 landscape; margin: 12mm; }'}</style>
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 print:hidden">
          <button onClick={() => setPaper(false)} className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" />{' '}{t('Back')}</button>
          <button onClick={() => window.print()} className={btnPrimary}><PrinterIcon className="h-4 w-4" />{' '}{t('Print')}</button>
        </div>
        <div className="space-y-3 overflow-x-auto p-4 text-slate-800 print:overflow-visible print:p-0">
          <h1 className="text-lg font-bold">{actingProperty?.name ?? user?.assigned_property?.name}</h1>
          <p className="font-semibold">{heading} · {report.currency}</p>
          <ReportTable report={report} />
          <p className="text-xs text-slate-500">{t(report.note)}</p>
        </div>
      </div>
    );
  }
  return (
    <PayrollPage title={t('Payroll Reports')} subtitle={t('Lists to check and to fill in the official forms from')} toast={toast}
      actions={report?.rows.length ? <>
        <button onClick={csv} className={btnSecondary}><DocumentArrowDownIcon className="h-4 w-4" />{' '}{t('Download CSV')}</button>
        <button onClick={() => setPaper(true)} className={btnSecondary}><PrinterIcon className="h-4 w-4" />{' '}{t('Print')}</button>
      </> : undefined}>
      <Tabs tabs={KINDS.map((k) => ({ key: k.key, label: t(k.label) }))} active={kind} onChange={setKind} />
      <div className="max-w-xs"><MonthSelect id="report-month" value={month} onChange={setMonth} /></div>
      {error && <Notice tone="red">{error}</Notice>}
      {!report && !error && <LoadingState />}
      {report && (
        <>
          <TableCard>
            {report.rows.length ? <ReportTable report={report} /> : (
              <EmptyState icon={ChartBarIcon} title={report.found ? t('Nothing to list here.') : t('No approved pay run in this period.')}
                text={report.found ? undefined : t('Lists show approved and paid months only.')} />
            )}
          </TableCard>
          <p className="text-xs text-slate-500">{t('Amounts in {currency}.', { currency: report.currency })} {t(report.note)}</p>
        </>
      )}
    </PayrollPage>
  );
}
