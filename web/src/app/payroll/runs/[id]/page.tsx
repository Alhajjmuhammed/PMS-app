'use client';

/** One pay run: type what changed this month, calculate, check, approve, pay. */
import { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { format } from 'date-fns';
import clsx from 'clsx';
import { BanknotesIcon, CalculatorIcon, CheckIcon, DocumentArrowDownIcon, ExclamationTriangleIcon } from '@heroicons/react/24/outline';
import RunInputs, { Key, Typed, rowsOf, typedOf } from '@/components/payroll/RunInputs';
import { FormPanel, FormSpec, Notice, PayrollPage, StatusBadge, download, useToast } from '@/components/payroll/parts';
import {
  ConfirmDialog, EmptyState, LoadingState, SlideOver, StatCard, StatGrid, TableCard, btnPrimary, btnSecondary, tbodyClass,
  tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { Figures, PAYROLL, Payment, RunFile, fill, monthName, sumOf } from '@/lib/payroll';

const DID: Record<string, string> = {
  CREATED: 'Started', CALCULATED: 'Calculated', APPROVED: 'Approved', PAID: 'Marked as paid', REOPENED: 'Reopened',
};
const when = (value: string) => format(hotelTime(value), 'MMM d, yyyy HH:mm');
const COLUMNS: { key: keyof Figures; label: string; from?: string }[] = [
  { key: 'gross', label: 'Gross pay', from: 'max-sm:hidden' }, { key: 'pension_employee', label: 'NSSF', from: 'max-lg:hidden' },
  { key: 'paye', label: 'PAYE', from: 'max-md:hidden' }, { key: 'student_loan', label: 'HESLB', from: 'max-xl:hidden' },
  { key: 'advances', label: 'Advances', from: 'max-xl:hidden' }, { key: 'other_deductions', label: 'Other', from: 'max-xl:hidden' },
  { key: 'total_deductions', label: 'Deductions', from: 'max-md:hidden' }, { key: 'net', label: 'Net pay' },
];

function Card({ title, text, actions, children }: { title: string; text?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-100 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          {text && <p className="text-xs text-slate-500">{text}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

export default function PayRunPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { can } = usePermissions();
  const url = `${PAYROLL}runs/${id}/`;
  const [run, setRun] = useState<RunFile | null>(null);
  const [typed, setTyped] = useState<Typed>({});
  const [dirty, setDirty] = useState(false);
  const [multiplier, setMultiplier] = useState('1.5');
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const busy = useRef(false);
  const [asking, setAsking] = useState<'approve' | 'delete' | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [payments, setPayments] = useState<Payment[] | null>(null);
  const [toast, show] = useToast();

  const use = useCallback((data: RunFile) => {
    setRun(data);
    setTyped(typedOf(data));
    setDirty(false);
  }, []);

  useEffect(() => {
    Promise.all([api.get<RunFile>(url), api.get(`${PAYROLL}settings/`)]).then(([r, s]) => {
      use(r.data);
      setMultiplier(s.data.overtime_multiplier);
    }, (err) => setError(apiErrorMessage(err, 'The pay run could not be loaded.')));
  }, [url, use]);

  /** One step at a time; a refusal shows the message and the run as it is now. */
  const step = async (work: () => Promise<void>, text: string) => {
    if (busy.current) return;
    busy.current = true;
    setWorking(true);
    try {
      await work();
      if (text) show(text);
    } catch (err) {
      show(apiErrorMessage(err, 'This did not work. Please try again.'), false);
      if ((err as any)?.response?.status === 409) await api.get<RunFile>(url).then((r) => use(r.data), () => undefined);
    } finally {
      busy.current = false;
      setWorking(false);
      setAsking(null);
    }
  };
  const saveTyped = async () => { use((await api.put(`${url}inputs/`, { rows: rowsOf(typed) })).data); };

  if (!run) {
    return (
      <PayrollPage title="Pay run" subtitle="Salaries of one month">
        {error ? <Notice tone="red">{error}</Notice> : <LoadingState />}
      </PayrollPage>
    );
  }

  const title = monthName(run.month);
  const open = run.status === 'DRAFT' || run.status === 'CALCULATED';
  const done = run.status !== 'DRAFT';
  const money = (value: string | number | undefined) => formatMoney(value ?? 0, run.currency);
  const bare = (value: string | undefined) => Number(value ?? 0).toLocaleString('en-US', { maximumFractionDigits: 0 });
  const employees = `${run.slips.length} employee${run.slips.length === 1 ? '' : 's'}`;
  const stops = run.slips.filter((s) => s.warnings.some((w) => w.level === 'stop'));
  const checks = run.slips.filter((s) => s.warnings.length > 0);
  const ready = run.status === 'CALCULATED' && !dirty && !run.outdated && !run.blockers.length && !stops.length;

  const calculate = () => step(async () => {
    if (dirty) await saveTyped();
    use((await api.post(`${url}calculate/`)).data);
  }, 'Calculated. Check the figures below.');
  const approve = () => step(async () => { use((await api.post(`${url}approve/`)).data); }, 'Approved. The figures are now fixed.');
  const remove = () => step(async () => { await api.delete(url); router.push('/payroll'); }, '');
  const showPayments = () => step(async () => { setPayments((await api.get(`${url}payments/`)).data.results); }, '');
  const csv = () => step(() => download(`${url}payments/`, { file: 'csv' }, `payments_${run.month.slice(0, 7)}.csv`, 'text/csv'), '');

  const shareService = () => setForm({
    title: 'Share the service charge', subtitle: title, saveLabel: 'Share',
    intro: <p className="text-sm text-slate-600">The amount is split over everybody in this pay run by the days employed this month. It replaces the service charge typed before; you can change each person afterwards.</p>,
    sections: [{ title: 'Service charge', fields: [{ name: 'total', label: `Amount to share, in ${run.currency}`, type: 'amount', required: true }] }],
    initial: { total: '' },
    save: async (v) => {
      if (dirty) await saveTyped();
      use((await api.post(`${url}service-charge/`, v)).data);
      show('Shared. Calculate again to see the new pay.');
    },
  });
  const markPaid = () => {
    setPayments(null);
    setForm({
      title: 'Mark as paid', subtitle: `${title} · ${money(run.totals.net)}`, saveLabel: 'Mark as paid',
      intro: <Notice>This does not move any money. Pay the salaries at your bank or mobile money company first, then record it here. After this the pay run cannot be reopened.</Notice>,
      sections: [{
        title: 'Payment',
        fields: [
          { name: 'method', label: 'Paid through', required: true, max: 50, hint: 'For example the bank, mobile money or cash.' },
          { name: 'reference', label: 'Reference', max: 100 },
          { name: 'paid_on', label: 'Paid on', type: 'date', required: true },
        ],
      }],
      initial: { method: '', reference: '', paid_on: toLocalDateString() },
      save: async (v) => { use((await api.post(`${url}paid/`, v)).data); show('Marked as paid'); },
    });
  };
  const reopen = () => setForm({
    title: 'Reopen this pay run', subtitle: title, saveLabel: 'Reopen',
    intro: <p className="text-sm text-slate-600">The approval is taken back, advance instalments of this month are put back, and the figures can change again. This stays in the history.</p>,
    sections: [{ title: 'Reason', fields: [{ name: 'reason', label: 'Why is it reopened?', required: true, max: 300 }] }],
    initial: { reason: '' },
    save: async (v) => { use((await api.post(`${url}reopen/`, v)).data); show('Reopened'); },
  });

  return (
    <PayrollPage title={title} toast={toast}
      subtitle={<span className="inline-flex flex-wrap items-center gap-2"><StatusBadge status={run.status} />
        {run.status === 'PAID' ? `Paid on ${run.paid_on ?? ''} · ${run.paid_method}${run.paid_reference ? ` · ${run.paid_reference}` : ''}`
          : run.status === 'APPROVED' ? `Approved by ${run.approved_by_name}, not paid yet` : 'Not approved yet'}</span>}
      actions={<>
        {open && can('payroll.run') && (
          <button onClick={() => setAsking('delete')} disabled={working} className={clsx(btnSecondary, '!text-red-600')}>Delete</button>
        )}
        {run.may_reopen && <button onClick={reopen} disabled={working} className={btnSecondary}>Reopen</button>}
        {open && can('payroll.run') && run.people.length > 0 && (
          <button onClick={calculate} disabled={working} className={ready ? btnSecondary : btnPrimary}>
            <CalculatorIcon className="h-4 w-4" /> {done ? 'Calculate again' : 'Calculate'}
          </button>
        )}
        {ready && can('payroll.approve') && (
          <button onClick={() => setAsking('approve')} disabled={working} className={btnPrimary}><CheckIcon className="h-4 w-4" /> Approve</button>
        )}
        {!open && can('payroll.pay') && (
          <button onClick={showPayments} disabled={working} className={btnSecondary}><DocumentArrowDownIcon className="h-4 w-4" /> Payment list</button>
        )}
        {run.status === 'APPROVED' && can('payroll.pay') && (
          <button onClick={markPaid} disabled={working} className={btnPrimary}><BanknotesIcon className="h-4 w-4" /> Mark as paid</button>
        )}
      </>}>

      {run.blockers.map((text) => (
        <Notice key={text}>{text} <Link href="/payroll/rates" className="font-semibold underline">Open the rates</Link></Notice>
      ))}
      {run.status === 'CALCULATED' && (run.outdated || dirty) && (
        <Notice>Something changed after the calculation. Calculate again before this pay run is approved.</Notice>
      )}
      {open && checks.length > 0 && (
        <Notice tone={stops.length ? 'red' : 'amber'}>
          <p className="flex items-center gap-2 font-semibold">
            <ExclamationTriangleIcon className="h-4 w-4 flex-shrink-0" />
            {stops.length ? 'Correct these before the approval' : 'Please check'}
          </p>
          <ul className="mt-1 space-y-0.5">
            {checks.flatMap((s) => s.warnings.map((w, i) => (
              <li key={`${s.id}-${i}`}><b>{s.name}:</b> {fill(w.text, w.values)}</li>
            )))}
          </ul>
        </Notice>
      )}

      {done && (
        <StatGrid>
          <StatCard label="Net pay" value={money(run.totals.net)} tone="brand" hint={employees} />
          <StatCard label="Gross pay" value={money(run.totals.gross)} />
          <StatCard label="Deductions" value={money(run.totals.total_deductions)} />
          <StatCard label="Paid by the employer" value={money(sumOf([run.totals.pension_employer, run.totals.sdl, run.totals.wcf]))}
            hint="On top of the gross pay" />
        </StatGrid>
      )}

      {run.people.length === 0 && open && (
        <TableCard>
          <EmptyState icon={BanknotesIcon} title="Nobody is employed in this month."
            action={<Link href="/payroll/employees" className={btnPrimary}>Open the employees</Link>} />
        </TableCard>
      )}
      {run.people.length > 0 && (
        <Card title="This month" text="Type only what applies. Salaries, allowances and advances are added by themselves."
          actions={can('payroll.run') && <>
            <button onClick={shareService} disabled={working} className={btnSecondary}>Share service charge</button>
            <button onClick={() => step(saveTyped, 'Saved')} disabled={working || !dirty} className={btnSecondary}>Save</button>
          </>}>
          <RunInputs run={run} typed={typed} multiplier={multiplier} disabled={!can('payroll.run') || working}
            onChange={(employee, key: Key, value) => {
              setTyped((t) => ({ ...t, [employee]: { ...t[employee], [key]: value } }));
              setDirty(true);
            }} />
        </Card>
      )}

      {run.slips.length > 0 && (
        <Card title="Payslips" text={`Amounts in ${run.currency}. Open a name to see, print or download the payslip.`}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>Employee</th>
                  {COLUMNS.map((c) => <th key={c.key} className={clsx(thClass, 'text-right', c.from)}>{c.label}</th>)}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {run.slips.map((s) => (
                  <tr key={s.id} className={trClass}>
                    <td className={tdClass}>
                      <Link href={`/payroll/payslips/${s.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{s.name}</Link>
                      <p className="text-xs text-slate-400">{[s.number, s.department].filter(Boolean).join(' · ')}</p>
                    </td>
                    {COLUMNS.map((c) => (
                      <td key={c.key} className={clsx(tdClass, 'whitespace-nowrap text-right', c.from, c.key === 'net' && 'font-semibold')}>{bare(s[c.key])}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-slate-200 font-semibold">
                  <td className={tdClass}>Total</td>
                  {COLUMNS.map((c) => <td key={c.key} className={clsx(tdClass, 'whitespace-nowrap text-right', c.from)}>{bare(run.totals[c.key])}</td>)}
                </tr>
              </tfoot>
            </table>
          </div>
        </Card>
      )}

      {done && (
        <Card title="Paid by the employer" text="Not taken from the employees' pay.">
          <dl className="space-y-1 px-4 py-3 text-sm text-slate-600">
            {([['NSSF', run.totals.pension_employer], ['SDL', run.totals.sdl], ['WCF', run.totals.wcf]] as [string, string][]).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3">
                <dt>{k}{k === 'SDL' && !run.sdl_applies && ' (does not apply)'}</dt><dd className="font-semibold">{money(v)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}

      <Card title="History">
        <ul className="divide-y divide-slate-50 text-sm">
          {run.events.map((e, i) => (
            <li key={i} className="flex flex-wrap justify-between gap-x-4 px-4 py-2">
              <span className="text-slate-700">{DID[e.action] ?? e.action} by {e.by_name || 'somebody'}{e.reason && `: ${e.reason}`}</span>
              <span className="text-xs text-slate-400">{when(e.at)}</span>
            </li>
          ))}
        </ul>
      </Card>

      <SlideOver open={!!payments} onClose={() => setPayments(null)} icon={BanknotesIcon} wide title="Payment list"
        subtitle={`${title} · ${money(run.totals.net)}`}
        footer={<>
          <button onClick={csv} disabled={working} className={btnSecondary}><DocumentArrowDownIcon className="h-4 w-4" /> Download CSV</button>
          {run.status === 'APPROVED' && <button onClick={markPaid} className={btnPrimary}>Mark as paid</button>}
        </>}>
        <Notice>
          This list does not move any money. Use it to pay at your bank or mobile money company. Upload the file as it was
          downloaded: a spreadsheet can drop the first zero of an account number when it saves the file again.
        </Notice>
        <div className="divide-y divide-slate-100 rounded-xl bg-slate-50 text-sm">
          {payments?.map((p) => (
            <div key={`${p.number}-${p.name}`} className="flex justify-between gap-4 px-4 py-2.5">
              <div className="min-w-0">
                <p className="break-words font-semibold text-slate-800">{p.name}</p>
                <p className="break-words text-xs text-slate-500">
                  {[p.method, p.bank_name, p.account || (p.method === 'Cash' ? '' : 'no account entered')].filter(Boolean).join(' · ')}
                </p>
              </div>
              <span className="whitespace-nowrap font-semibold">{money(p.amount)}</span>
            </div>
          ))}
        </div>
      </SlideOver>
      {form && <FormPanel spec={form} onClose={() => setForm(null)} />}
      <ConfirmDialog open={asking === 'approve'} danger={false} title={`Approve ${title}?`} confirmLabel="Approve" busy={working}
        message={`${employees}, net pay ${money(run.totals.net)}. After the approval the figures are fixed.`}
        onConfirm={approve} onCancel={() => setAsking(null)} />
      <ConfirmDialog open={asking === 'delete'} title={`Delete the pay run of ${title}?`} busy={working}
        message="What was typed and calculated for this month is lost. Employees and salaries stay." onConfirm={remove} onCancel={() => setAsking(null)} />
    </PayrollPage>
  );
}
